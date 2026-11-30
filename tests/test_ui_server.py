import json
import logging
import socket
from collections.abc import Mapping
from pathlib import Path

import pytest
from ui_helpers import ADD, RULES, get_rules, post_op, request, serving

from email_sorter.errors import ConfigError
from email_sorter.rules import file_version
from email_sorter.rules.edit import read, to_tree
from email_sorter.ui.server import make_server

SECURITY = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
}


def test_the_page_is_served_uncached_and_assets_immutable(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        status, headers, body = request(port, "GET", "/")
        assert (status, body) == (200, b"<h1>stub</h1>")
        assert headers["Content-Type"].startswith("text/html")
        assert headers["Cache-Control"] == "no-cache"
        status, headers, body = request(port, "GET", "/assets/index-abc.js")
        assert (status, body) == (200, b"console.log(1)")
        assert "javascript" in headers["Content-Type"]
        assert headers["Cache-Control"] == "public, max-age=31536000, immutable"


@pytest.mark.parametrize("path", ["/assets/..%2F..%2Fsecret.txt", "/assets/nope.js", "/assets/"])
def test_files_outside_the_page_are_not_found(tmp_path: Path, path: str) -> None:
    with serving(tmp_path) as port:
        assert request(port, "GET", path)[0] == 404


def test_a_directory_without_index_html_is_refused_before_binding(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"no index\.html"):
        make_server(tmp_path / "rules.yaml", tmp_path, "127.0.0.1", 0)


def test_every_response_carries_the_security_headers(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        answers = [
            request(port, "GET", "/"),
            request(port, "GET", "/nope"),
            request(port, "GET", "/api/rules"),
            request(port, "PUT", "/api/rules"),
        ]
        assert [status for status, _, _ in answers] == [200, 404, 200, 501]
        for _, headers, _ in answers:
            assert {name: headers[name] for name in SECURITY} == SECURITY
        with socket.create_connection(("127.0.0.1", port), timeout=2) as sock:
            sock.sendall(b"GET / x HTTP/1.1\r\n\r\n")
            raw = sock.makefile("rb").read()
        assert raw.startswith(b"HTTP/1.0 400")
        for name, value in SECURITY.items():
            assert f"{name}: {value}".encode() in raw


def test_get_rules_returns_the_tree_and_the_version_of_the_bytes(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        status, body = get_rules(port)
    assert status == 200
    assert body["version"] == file_version(RULES.encode())
    assert body["tree"] == to_tree(read(tmp_path / "rules.yaml")[0])


def test_get_rules_on_a_broken_file_is_a_400_with_the_line(tmp_path: Path) -> None:
    broken = RULES.replace('["@x.com"]', "['(']").replace("ends_with", "regex")
    with serving(tmp_path, broken) as port:
        status, body = get_rules(port)
    assert status == 400
    assert "rules.yaml:5" in str(body["error"])


OPS = [
    ADD,
    {"type": "update_rule", "id": 1, "predicates": {"to": {"in": ["a@b.com"]}}},
    {"type": "delete_rule", "id": 1},
    {"type": "move_rule", "id": 1, "direction": "down"},
    {"type": "rename_folder", "folder_path": ["News"], "new_name": "Mail"},
    {"type": "delete_folder", "folder_path": ["Work"]},
]


@pytest.mark.parametrize("op", OPS, ids=[str(op["type"]) for op in OPS])
def test_each_operation_changes_the_file_and_returns_the_new_tree(
    tmp_path: Path, op: Mapping[str, object]
) -> None:
    with serving(tmp_path) as port:
        version = str(get_rules(port)[1]["version"])
        status, body = post_op(port, version, op)
    text = (tmp_path / "rules.yaml").read_text()
    assert status == 200
    assert text != RULES
    assert body["version"] == file_version(text.encode())
    assert body["tree"] == to_tree(read(tmp_path / "rules.yaml")[0])


def test_a_stale_version_is_a_409_with_the_current_tree(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        status, body = post_op(port, "stale", ADD)
        assert status == 409
        assert body["error"] == "the rules file changed; reload"
        assert body["version"] == file_version(RULES.encode())
        assert body["tree"] == to_tree(read(tmp_path / "rules.yaml")[0])
        status, body = post_op(port, "stale", {"type": "delete_rule", "id": 99})
        assert status == 409
    assert (tmp_path / "rules.yaml").read_text() == RULES


def test_a_conflict_on_a_file_broken_by_hand_is_a_400(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        version = str(get_rules(port)[1]["version"])
        (tmp_path / "rules.yaml").write_text("News: []\n")
        assert post_op(port, version, ADD)[0] == 400
        assert post_op(port, "stale", ADD)[0] == 400


def test_a_bad_regex_is_a_400_naming_a_line_and_leaves_the_file(tmp_path: Path) -> None:
    op = {**ADD, "predicates": {"body": {"regex": ["("]}}}
    with serving(tmp_path) as port:
        version = str(get_rules(port)[1]["version"])
        status, body = post_op(port, version, op)
    assert status == 400
    assert "rules.yaml:11" in str(body["error"])
    assert (tmp_path / "rules.yaml").read_text() == RULES


def test_an_operation_that_does_not_apply_is_a_400(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        version = str(get_rules(port)[1]["version"])
        status, body = post_op(port, version, {"type": "move_rule", "id": 1, "direction": "up"})
    assert status == 400
    assert body["error"] == "rule 1 is already the first"


def test_a_body_that_is_not_json_is_a_400(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        status, _, _ = request(
            port, "POST", "/api/ops", b"nope", {"Content-Type": "application/json"}
        )
    assert status == 400


def test_a_write_that_fails_is_a_500_and_the_server_goes_on(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with serving(tmp_path) as port:
        version = str(get_rules(port)[1]["version"])
        tmp_path.chmod(0o500)
        try:
            status, body = post_op(port, version, ADD)
        finally:
            tmp_path.chmod(0o700)
        assert status == 500
        assert body == {"error": "internal error"}
        assert get_rules(port)[0] == 200
    failures = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert failures == ["api request failed: POST /api/ops"]


def test_other_api_paths_and_post_paths_are_404(tmp_path: Path) -> None:
    with serving(tmp_path) as port:
        status, _, body = request(port, "GET", "/api/nope")
        assert (status, json.loads(body)) == (404, {"error": "not found: /api/nope"})
        assert request(port, "GET", "/api/ops")[0] == 404
        headers = {"Content-Type": "application/json", "Content-Length": "0"}
        assert request(port, "POST", "/nope", b"", headers)[0] == 404
        assert request(port, "POST", "/api/rules", b"", headers)[0] == 404
