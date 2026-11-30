"""A stand-in bridge process: `fake_bridge.py <mode>` answers JSON-RPC lines on stdin."""

import json
import sys
import time
from pathlib import Path


def _reply(request_id: object, result: object, *, ending: str = "\n") -> str:
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}) + ending


def _send(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def main(mode: str) -> None:
    for line in sys.stdin:
        request_id = json.loads(line)["id"]
        if mode == "eof":
            return
        if mode == "late":
            time.sleep(1)
            _send(_reply(request_id, {"pong": True}))
        elif mode == "split":
            text = _reply(request_id, {"pong": True})
            _send(text[:10])
            time.sleep(0.05)
            _send(text[10:])
        elif mode == "crlf":
            _send(_reply(request_id, {"pong": True}, ending="\r\n"))
        elif mode == "cwd":
            _send(_reply(request_id, str(Path.cwd())))
        else:
            _send(_reply(request_id, {"pong": True}))
            if mode == "exit-after-first":
                return
    if mode == "ignore-eof":
        time.sleep(60)


main(sys.argv[1])
