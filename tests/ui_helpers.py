import http.client
import json
import socket
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

from email_sorter.ui.server import make_server

RULES = (
    "# head\n"
    "News:\n"
    "  - id: 1\n"
    "    from:\n"
    '      ends_with: ["@x.com"]\n'
    "  - id: 2\n"
    "    subject:\n"
    "      in: [Hi]\n"
    "Work:\n"
    "  - id: 3\n"
    "    to:\n"
    "      in: [me@x.com]\n"
)
ADD = {
    "type": "add_rule",
    "folder_path": ["News"],
    "predicates": {"body": {"contains": ["deal"]}},
}


def make_static(tmp_path: Path) -> Path:
    """Create `static/` with a page and one asset, and a secret file beside it."""
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<h1>stub</h1>")
    (static / "assets" / "index-abc.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("secret")
    return static


@contextmanager
def serving(tmp_path: Path, text: str = RULES) -> Generator[int]:
    """Serve a rules file written from `text` on a free port and yield the port."""
    (tmp_path / "rules.yaml").write_text(text)
    server = make_server(
        tmp_path / "rules.yaml", make_static(tmp_path), "127.0.0.1", 0, timeout=0.2
    )
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def request(
    port: int,
    method: str,
    path: str,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, http.client.HTTPMessage, bytes]:
    """Send one request and return the status, headers and body."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        return response.status, response.headers, response.read()
    finally:
        conn.close()


def raw_exchange(port: int, data: bytes) -> tuple[list[bytes], bytes]:
    """Send raw bytes and return the response's header lines (exact case) and its body."""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(data)
        raw = sock.makefile("rb").read()
    head, _, body = raw.partition(b"\r\n\r\n")
    return head.split(b"\r\n"), body


def post_op(
    port: int, version: str, op: Mapping[str, object], headers: dict[str, str] | None = None
) -> tuple[int, dict[str, object]]:
    """Post one operation as JSON and return the status and the decoded body."""
    body = json.dumps({"version": version, "op": op}).encode()
    sent = {"Content-Type": "application/json", **(headers or {})}
    status, _, data = request(port, "POST", "/api/ops", body, sent)
    return status, json.loads(data)


def get_rules(port: int) -> tuple[int, dict[str, object]]:
    """Fetch `/api/rules` and return the status and the decoded body."""
    status, _, data = request(port, "GET", "/api/rules")
    return status, json.loads(data)
