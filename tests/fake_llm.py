"""A stand-in llama-server for the on-device models: the writer (dialogue_writer: a "dialogue" schema) gets WRITTEN,
the classifier (chat_classify: a "unified" schema) LABEL. Records the requests."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

WRITTEN = {"lines": [{"speaker": "user", "text": "나 오늘 상 받았어!"},
                     {"speaker": "user", "text": "선생님이 칭찬해 주셨어 😊"},  # a turn lost, an emoji: fixed after
                     {"speaker": "bot", "text": "我很高兴"},  # another language: dropped
                     {"speaker": "bot", "text": "우와, 축하해! 정말 대단하다."}]}
LABEL = {"emotion": "joy", "intensity": 3, "motion": "laugh", "category": "none", "severity": 0}


def start():
    """(url, requests seen, stop)"""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            name = body.get("response_format", {}).get("json_schema", {}).get("name")
            content = json.dumps(WRITTEN if name == "dialogue" else LABEL, ensure_ascii=False)
            out = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_port}", seen, httpd.shutdown
