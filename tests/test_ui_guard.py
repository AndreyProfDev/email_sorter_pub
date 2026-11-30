import json
import socket
import time
from email.message import Message
from pathlib import Path

import pytest
from ui_helpers import ADD, RULES, get_rules, make_static, post_op, raw_exchange, request, serving

from email_sorter.ui.server import (
    MAX_BODY,
    BadRequest,
    Handler,
    body_length,
    cache_control,
    host_problem,
    make_server,
    post_problem,
)


def message(**headers: str) -> Message:
    msg = Message()
    for name, value in headers.items():
        msg[name.replace("_", "-")] = value
    return msg


@pytest.mark.parametrize(
    "host", ["localhost", "localhost:8765", "127.0.0.1:8765", "127.9.9.9", "[::1]:8765", "[::1]"]
)
def test_loopback_hosts_pass(host: str) -> None:
    assert host_problem(host) is None


@pytest.mark.parametrize(
    "host",
    [None, "evil.example:8765", "10.0.0.1", "[2001:db8::1]:80", "[bad", "", "localhost.evil"],
)
def test_other_hosts_are_refused(host: str | None) -> None:
    assert host_problem(host) is not None


def test_a_post_needs_the_json_type_and_a_matching_origin() -> None:
    assert post_problem(message(Content_Type="application/json"), "h:1") is None
    assert post_problem(message(Content_Type="application/json; charset=utf-8"), "h:1") is None
    assert post_problem(message(Content_Type="text/plain"), "h:1") is not None
    assert post_problem(message(), "h:1") is not None
    json_type = {"Content_Type": "application/json"}
    assert post_problem(message(Origin="http://h:1", **json_type), "h:1") is None
    assert post_problem(message(Origin="http://evil.example", **json_type), "h:1") is not None


def test_body_length_reads_the_declared_size() -> None:
    assert body_length(message(Content_Length="12")) == 12
    assert body_length(message(Content_Length="0")) == 0
    assert body_length(message(Content_Length=str(MAX_BODY))) == MAX_BODY


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({}, 400),
        ({"Content_Length": "x"}, 400),
        ({"Content_Length": "-1"}, 400),
        ({"Content_Length": str(MAX_BODY + 1)}, 413),
    ],
)
def test_body_length_refuses_a_missing_bad_or_large_size(
    headers: dict[str, str], status: int
) -> None:
    with pytest.raises(BadRequest) as raised:
        body_length(message(**headers))
    assert raised.value.status == status
    assert raised.value.message


def test_only_hashed_assets_are_cached_forever() -> None:
    assert cache_control("/assets/index-abc.js") == "public, max-age=31536000, immutable"
    assert cache_control("/") == "no-cache"
    assert cache_control("/assetsx") == "no-cache"
    assert cache_control("") == "no-cache"


def test_a_foreign_host_is_403_on_every_method(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        for method, path in [("GET", "/api/rules"), ("GET", "/"), ("HEAD", "/")]:
            status, _, _ = request(port, method, path, headers={"Host": "evil.example:8765"})
            assert status == 403
        status, _, body = request(port, "GET", "/api/rules", headers={"Host": "evil.example"})
        assert b"not loopback" in body
        sent = {"Content-Type": "application/json", "Host": "evil.example:8765"}
        assert request(port, "POST", "/api/ops", b"{}", sent)[0] == 403


def test_a_foreign_origin_or_type_is_403_and_changes_nothing(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        version = str(get_rules(port)[1]["version"])
        status, _ = post_op(port, version, ADD, {"Origin": "http://evil.example"})
        assert status == 403
        body = b"{}"
        assert request(port, "POST", "/api/ops", body, {"Content-Type": "text/plain"})[0] == 403
        own = {"Origin": f"http://127.0.0.1:{port}"}
        assert post_op(port, version, ADD, own)[0] == 200
    assert (tmp_path / "rules.yaml").read_text() != RULES


def test_a_declared_body_over_the_limit_is_413_without_waiting_for_it(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        headers = {"Content-Type": "application/json", "Content-Length": "2097152"}
        assert request(port, "POST", "/api/ops", None, headers)[0] == 413
        assert (
            request(port, "POST", "/api/ops", None, {"Content-Type": "application/json"})[0] == 400
        )


def test_the_refusals_carry_their_exact_messages() -> None:
    assert str(BadRequest(400, "why")) == "why"
    assert host_problem(None) == "missing Host header"
    assert host_problem("evil.example") == "Host evil.example is not loopback"
    assert post_problem(message(), "h:1") == "Content-Type must be application/json"
    json_type = {"Content_Type": "application/json"}
    assert (
        post_problem(message(Origin="http://evil.example", **json_type), "h:1")
        == "Origin http://evil.example does not match Host"
    )
    refusals = {
        "": "Content-Length is missing or not a number",
        "x": "Content-Length is missing or not a number",
        "-1": "Content-Length is negative",
    }
    for value, text in refusals.items():
        headers = message(Content_Length=value) if value else message()
        with pytest.raises(BadRequest) as raised:
            body_length(headers)
        assert raised.value.message == text


def test_a_refusal_answers_with_json_naming_the_reason(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        evil = {"Host": "evil.example:8765"}
        answer = request(port, "GET", "/api/rules", headers=evil)
        assert json.loads(answer[2]) == {"error": "Host evil.example:8765 is not loopback"}
        sent = {"Content-Type": "application/json", "Origin": "http://evil.example"}
        answer = request(port, "POST", "/api/ops", b"{}", sent)
        assert json.loads(answer[2]) == {"error": "Origin http://evil.example does not match Host"}
        head, body = raw_exchange(
            port,
            b"POST /api/ops HTTP/1.0\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n\r\n",
        )
        assert head[0].startswith(b"HTTP/1.0 400")
        assert json.loads(body) == {"error": "Content-Length is missing or not a number"}
        huge = {"Content-Type": "application/json", "Content-Length": str(MAX_BODY + 1)}
        answer = request(port, "POST", "/api/ops", None, huge)
        assert (answer[0], json.loads(answer[2])) == (
            413,
            {"error": f"body is over {MAX_BODY} bytes"},
        )
        negative = {"Content-Type": "application/json", "Content-Length": "-1"}
        answer = request(port, "POST", "/api/ops", None, negative)
        assert (answer[0], json.loads(answer[2])) == (400, {"error": "Content-Length is negative"})


def test_a_request_without_a_host_header_is_403(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        head, body = raw_exchange(port, b"GET /api/rules HTTP/1.0\r\n\r\n")
    assert head[0].startswith(b"HTTP/1.0 403")
    assert json.loads(body) == {"error": "missing Host header"}


def test_json_answers_name_their_type_and_length_on_the_wire(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        for raw in (
            b"GET /api/rules HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n",
            b"GET /api/rules HTTP/1.0\r\nHost: evil.example\r\n\r\n",
        ):
            head, body = raw_exchange(port, raw)
            assert b"Content-Type: application/json" in head
            assert f"Content-Length: {len(body)}".encode() in head


def test_a_handler_keeps_the_client_address_and_server_it_was_given(tmp_path: Path) -> None:
    server = make_server(tmp_path / "rules.yaml", make_static(tmp_path), "127.0.0.1", 0)
    ours, theirs = socket.socketpair()
    theirs.close()
    try:
        handler = Handler(
            ours,
            ("10.1.2.3", 4567),
            server,
            rules_file=tmp_path / "rules.yaml",
            timeout=1.0,
            directory=str(tmp_path),
        )
        assert handler.client_address == ("10.1.2.3", 4567)
        assert handler.server is server
    finally:
        ours.close()
        server.server_close()


def test_an_idle_connection_does_not_block_the_next_request(tmp_path: Path) -> None:
    with serving(tmp_path) as port, socket.create_connection(("127.0.0.1", port)):
        start = time.monotonic()
        assert request(port, "GET", "/api/rules")[0] == 200
        assert time.monotonic() - start < 1
