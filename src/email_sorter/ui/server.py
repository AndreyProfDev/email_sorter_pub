"""A local HTTP server for the rules editor: a JSON API over the edit operations plus the page."""

import io
import ipaddress
import json
import logging
import socket
from email.message import Message
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any, override
from urllib.parse import urlsplit

from pydantic import ValidationError
from ruamel.yaml.comments import CommentedMap

from email_sorter.errors import ConfigError
from email_sorter.rules import edit
from email_sorter.rules.edit_ops import OpRequest

logger = logging.getLogger(__name__)

IDLE_TIMEOUT_S = 5.0
MAX_BODY = 1 << 20
# Header names are looked up case-insensitively, so their spelling is not worth a test.
HOST = "Host"
ORIGIN = "Origin"
CONTENT_LENGTH = "Content-Length"
SECURITY_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Content-Security-Policy", "frame-ancestors 'none'"),
)


class BadRequest(Exception):  # noqa: N818 - the name is the issue's
    """A request refused before it reaches the API, with the HTTP status to answer."""

    def __init__(self, status: int, message: str) -> None:
        """Keep the status and the message the client is told."""
        super().__init__(message)
        self.status = status
        self.message = message


def host_problem(host: str | None) -> str | None:
    """Return why a Host header is not this machine's loopback, or None when it is.

    A page on another name that rebinds to 127.0.0.1 still sends its own name here.
    """
    if host is None:
        return "missing Host header"
    return None if _is_loopback(host) else f"Host {host} is not loopback"


def _is_loopback(host: str) -> bool:
    """Return whether a Host header value names localhost or a loopback address."""
    try:
        name = urlsplit(f"//{host}").hostname
        return name == "localhost" or (name is not None and ipaddress.ip_address(name).is_loopback)
    except ValueError:  # neither a name nor an address: refused like any other host
        return False


def post_problem(headers: Message, host: str | None) -> str | None:
    """Return why a POST is not from this page, or None when it is.

    The JSON type makes a cross-origin fetch send a preflight, which the server never allows.
    """
    if headers.get_content_type() != "application/json":
        return "Content-Type must be application/json"
    origin = headers.get(ORIGIN)
    if origin is not None and origin != f"http://{host}":
        return f"Origin {origin} does not match Host"
    return None


def body_length(headers: Message) -> int:
    """Return the declared body size; raise BadRequest when it is missing, bad or too large."""
    problem = "Content-Length is missing or not a number"
    declared = headers.get(CONTENT_LENGTH)
    if declared is None:
        raise BadRequest(400, problem)
    try:
        length = int(declared)
    except ValueError:
        raise BadRequest(400, problem) from None
    if length < 0:
        raise BadRequest(400, "Content-Length is negative")
    if length > MAX_BODY:
        raise BadRequest(413, f"body is over {MAX_BODY} bytes")
    return length


def cache_control(path: str) -> str:
    """Return the Cache-Control value for a request path: hashed assets forever, the rest never."""
    if path.startswith("/assets/"):
        return "public, max-age=31536000, immutable"
    return "no-cache"


def handle_api(
    rules_file: Path, method: str, path: str, raw: bytes
) -> tuple[int, dict[str, object]]:
    """Answer one API request with a status and a JSON body."""
    try:
        if method == "GET" and path == "/api/rules":
            return _get_rules(rules_file)
        if method == "POST" and path == "/api/ops":
            return _post_ops(rules_file, raw)
    except Exception:
        logger.exception("api request failed: %s %s", method, path)
        return 500, {"error": "internal error"}
    return 404, {"error": f"not found: {path}"}


def _get_rules(rules_file: Path) -> tuple[int, dict[str, object]]:
    try:
        doc, version = edit.read(rules_file)
    except ConfigError as err:
        return 400, {"error": str(err)}
    return 200, {"version": version, "tree": edit.to_tree(doc)}


def _post_ops(rules_file: Path, raw: bytes) -> tuple[int, dict[str, object]]:
    try:
        doc, saved = _apply(rules_file, OpRequest.model_validate_json(raw))
    except edit.VersionConflict:
        return _conflict(rules_file)
    except (ValidationError, ConfigError) as err:
        return 400, {"error": str(err)}
    return 200, {"version": saved, "tree": edit.to_tree(doc)}


def _apply(rules_file: Path, request: OpRequest) -> tuple[CommentedMap, str]:
    """Apply a request to the file as it is now; a version that differs is a conflict."""
    doc, version = edit.read(rules_file)
    if version != request.version:
        raise edit.VersionConflict
    edit.apply(doc, request.op)
    return doc, edit.save(rules_file, doc, request.version)


def _conflict(rules_file: Path) -> tuple[int, dict[str, object]]:
    """Return 409 with the file as it is now, so the page can show it."""
    doc, version = edit.read(rules_file)
    error = "the rules file changed; reload"
    return 409, {"error": error, "version": version, "tree": edit.to_tree(doc)}


class Handler(SimpleHTTPRequestHandler):
    """Serve `/api/*` and, for everything else, the files of the static directory."""

    def __init__(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
        server: HTTPServer,
        *,
        rules_file: Path,
        timeout: float,
        directory: str,
    ) -> None:
        """Set the rules file and idle timeout first: the base class handles the request here."""
        self.rules_file = rules_file
        self.idle_timeout = timeout
        super().__init__(request, client_address, server, directory=directory)

    @override
    def setup(self) -> None:
        self.request.settimeout(self.idle_timeout)
        super().setup()

    @override
    def parse_request(self) -> bool:
        return super().parse_request() and self.host_allowed()

    def host_allowed(self) -> bool:
        """Answer 403 and return False when the Host header is not loopback."""
        problem = host_problem(self.headers.get(HOST))
        if problem is not None:
            self.send_json(403, {"error": problem})
        return problem is None

    def send_json(self, status: int, body: dict[str, object]) -> None:
        """Write a JSON response."""
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    @override
    def end_headers(self) -> None:
        for name, value in SECURITY_HEADERS:
            self.send_header(name, value)
        self.send_header("Cache-Control", cache_control(getattr(self, "path", "")))
        super().end_headers()

    @override
    def do_GET(self) -> None:
        if self.path.startswith("/api/"):
            self.api("GET", b"")
        else:
            super().do_GET()

    def do_POST(self) -> None:
        """Run an API operation posted as JSON."""
        problem = post_problem(self.headers, self.headers.get(HOST))
        if problem is not None:
            self.send_json(403, {"error": problem})
            return
        try:
            raw = self.rfile.read(body_length(self.headers))
        except BadRequest as err:
            self.send_json(err.status, {"error": err.message})
            return
        self.api("POST", raw)

    def api(self, method: str, raw: bytes) -> None:
        """Answer the request from `handle_api`."""
        status, body = handle_api(self.rules_file, method, self.path, raw)
        self.send_json(status, body)

    @override
    def list_directory(self, path: Any) -> io.BytesIO | None:
        self.send_error(404, "not found")

    @override
    def log_message(self, format: str, *args: Any) -> None:
        logger.info(format, *args)


def make_server(
    rules_file: Path, static_dir: Path, host: str, port: int, *, timeout: float = IDLE_TIMEOUT_S
) -> HTTPServer:
    """Return a server bound to `host:port` for the rules file and the page in `static_dir`."""
    if not (static_dir / "index.html").is_file():
        msg = f"{static_dir}: no index.html; run make ui-build"
        raise ConfigError(msg)
    handler = partial(Handler, rules_file=rules_file, timeout=timeout, directory=str(static_dir))
    return HTTPServer((host, port), handler)
