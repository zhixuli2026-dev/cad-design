"""Optional real SDK, loopback SSE, no online service or external credential."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest.importorskip("deepseek_harness")


def test_harness_isolated_single_request(tmp_path, monkeypatch):
    from server.harness_task import run

    for name in ("DEEPSEEK_API_KEY", "CAD_PG_DSN", "CAD_S3_SECRET", "CAD_S3_KEY", "CAD_S3_URL"):
        monkeypatch.delenv(name, raising=False)
    received = []

    class Reply(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, req))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            message = {
                "id": "m1",
                "type": "message",
                "model": "deepseek-flash",
                "role": "assistant",
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 0},
            }
            events = [
                {"type": "message_start", "message": message},
                {
                    "type": "content_block_start",
                    "index": 0,
                    "content_block": {"type": "text", "text": ""},
                },
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": '{"action":"preview","mm":8}'},
                },
                {"type": "content_block_stop", "index": 0},
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                    "usage": {"output_tokens": 12},
                },
                {"type": "message_stop"},
            ]
            for ev in events:
                self.wfile.write(
                    ("event: " + ev["type"] + "\ndata: " + json.dumps(ev) + "\n\n").encode()
                )
            self.wfile.flush()

    with ThreadingHTTPServer(("127.0.0.1", 0), Reply) as service:
        threading.Thread(target=service.serve_forever, daemon=True).start()
        try:
            result = run(
                tmp_path,
                endpoint=f"http://127.0.0.1:{service.server_port}/anthropic",
                token="offline-fixture",
                instruction="加厚到8mm，安装面不动",
            )
        finally:
            service.shutdown()
    assert result == {"action": "preview", "mm": 8}
    assert len(received) == 1
    path, req = received[0]
    assert path == "/anthropic/v1/messages"
    assert not req.get("tools")
    assert "加厚到8mm" in json.dumps(req, ensure_ascii=False)
    assert str(tmp_path) not in json.dumps(req, ensure_ascii=False)
