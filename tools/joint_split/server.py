"""Serves 모아보기 (page.html) and makes the rig package of any selection on the spot.

  .venv/bin/python tools/joint_split/server.py [--port 8777]   ->  http://127.0.0.1:8777/

  GET  /                  the page
  GET  /viewer-data.js    the studio's catalog (the random pick follows its slots and rules)
  GET  /sets              [{"id", "name", "selection"}]: the saved sets
  POST /package           {"selection"} -> the package (export.package), or {"error"}
"""
import argparse
import json
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import export  # noqa: E402
import catalog_store  # noqa: E402  (pipeline/ is on the path: export put it there)
from export import ROOT, Catalog, catalog_rig  # noqa: E402

PORT = 8777
lock = threading.Lock()
state = {"catalog": None, "rigs": {}, "head_box": None}


def make(selection):
    if not isinstance(selection, dict) or not all(isinstance(k, str) and (v is None or isinstance(v, str))
                                                  for k, v in selection.items()):
        raise ValueError("selection must be {slot: item id or null}")
    with lock:
        if state["catalog"] is None:
            state["catalog"] = Catalog()
            state["head_box"] = catalog_rig.reference_head_box(state["catalog"])
        return export.package(state["catalog"], selection, state["rigs"], state["head_box"])


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            return self.send(200, (HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/viewer-data.js":  # (the version in use's: none loaded, or not built, is not found)
            try:
                data = catalog_store.viewer_data().read_bytes()
            except (catalog_store.NoCatalog, OSError):
                return self.send(404, {"error": "not found"})
            return self.send(200, data, "text/javascript; charset=utf-8")
        if path == "/sets":
            out = []
            for f in sorted((ROOT / "sets").glob("*.json"), key=lambda f: f.stat().st_mtime):
                d = json.loads(f.read_text())
                out.append({"id": f.stem, "name": d.get("name", f.stem), "selection": d.get("selection", {})})
            return self.send(200, out)
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/package":
            return self.send(404, {"error": "not found"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            self.send(200, make(body.get("selection")))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.send(200, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, fmt, *args):
        pass


def serve(port=PORT):
    """A server on the port (0: any free one), running in a thread: (server, its port)."""
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args()
    print(f"모아보기: http://127.0.0.1:{args.port}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
