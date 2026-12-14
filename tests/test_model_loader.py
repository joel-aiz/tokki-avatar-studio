"""엔진 불러오기 (tools/model_loader.py, POST /api/models/acting): the acting model loaded from the studio on a
llama-server it starts. A stand-in server (FAKE: answers /health and /props as llama-server does) on a free port."""
import json
import os
import socket
import stat
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import model_loader as ml  # noqa: E402
from test_motion_create_server import _raw, _worker, server, studio_server  # noqa: E402,F401  (the fixture)

FAKE = """#!{python}
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
args = sys.argv[1:]
if {fail}:
    print("error: unable to load model", flush=True)
    sys.exit(1)
model, port = args[args.index("-m") + 1], int(args[args.index("--port") + 1])
lora = args[args.index("--lora") + 1] if "--lora" in args else None
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = {{"/health": {{"status": "ok"}}, "/props": {{"model_path": model}},
                "/lora-adapters": [{{"path": lora, "scale": 1.0}}] if lora else []}}.get(self.path)
        self.send_response(200 if body is not None else 404)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())
    def log_message(self, *a):
        pass
HTTPServer(("127.0.0.1", port), H).serve_forever()
"""


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def gguf(path, size=ml.MIN_BYTES + 10):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(size)  # (sparse: no 1 MB written)
    return path


@pytest.fixture
def loader(tmp_path, monkeypatch):
    """model_loader on a free port with the stand-in server, MODEL_PATH a folder of its own, the environment put back."""
    saved = dict(os.environ)
    port = free_port()
    monkeypatch.setattr(ml, "PORT", port)
    monkeypatch.setattr(ml, "URL", f"http://127.0.0.1:{port}")
    monkeypatch.setattr(ml, "LOG", tmp_path / "llama.log")
    monkeypatch.setattr(ml, "WAIT", 20.0)
    for key in ("ACTING_URL", "ACTING_FORMAT", ml.PID_ENV, "LLAMA_SERVER"):
        os.environ.pop(key, None)
    os.environ[ml.ASKED_ENV] = ""
    os.environ["MODEL_PATH"] = str(tmp_path / "tokki-models")

    def fake(fail=False):
        script = tmp_path / ("llama-fail" if fail else "llama-server")
        script.write_text(FAKE.format(python=sys.executable, fail=fail))
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        os.environ["LLAMA_SERVER"] = str(script)
    fake()
    ml.state.clear()
    ml.state.update(state="idle")
    try:
        yield fake
    finally:
        ml.stop()
        ml.state.clear()
        ml.state.update(state="idle")
        os.environ.clear()
        os.environ.update(saved)


def wait_done(timeout=20):
    end = time.time() + timeout
    while time.time() < end and ml.info()["state"] == "loading":
        time.sleep(0.1)
    return ml.info()


def test_a_name_is_looked_for_where_studio_sh_looks_and_a_path_is_that_file(loader, tmp_path):
    mp = tmp_path / "tokki-models"
    base = gguf(mp / "output" / "gemma4-e2b-Q6_K-p4-v82k.gguf")
    lora = gguf(mp / "output" / "lora" / "acting-gemma-c3e2-f16.gguf")
    assert ml.resolve("gemma4-e2b-Q6_K-p4-v82k") == base.resolve()
    assert ml.resolve("acting-gemma-c3e2-f16.gguf") == lora.resolve()
    assert ml.resolve(str(base)) == base.resolve()
    with pytest.raises(ValueError, match="파일이 없습니다"):
        ml.resolve("nothing-here")
    with pytest.raises(ValueError, match="LFS"):
        ml.resolve(str(gguf(tmp_path / "pointer.gguf", 130)))
    other = tmp_path / "notes.txt"
    other.write_text("x")
    with pytest.raises(ValueError, match=".gguf"):
        ml.resolve(str(other))
    with pytest.raises(ValueError):
        ml.resolve("a\nb")
    found = {f["name"]: f["adapter"] for f in ml.found()}
    assert found == {"gemma4-e2b-Q6_K-p4-v82k.gguf": False, "acting-gemma-c3e2-f16.gguf": True}


def test_the_answer_format_comes_from_the_names_as_studio_sh_says():
    assert ml.format_of("/m/qwen-acting-v2-Q4.gguf") == "v2"
    assert ml.format_of("/m/gemma4-e2b-Q6_K-p4-v82k.gguf", "/m/lora/acting-gemma-c3e2-f16.gguf") == "v6"
    assert ml.format_of("/m/gemma4-e2b-acting-c3-Q6_K.gguf") == "v6"
    assert ml.format_of("/m/qwen-acting-v5-Q4_K_M.gguf") == "v4"


def test_a_model_is_loaded_acted_with_replaced_and_stopped(loader, tmp_path):
    base = gguf(tmp_path / "m" / "gemma4-e2b-Q6_K-p4-v82k.gguf")
    lora = gguf(tmp_path / "m" / "acting-gemma-c3e2-f16.gguf")
    going = ml.load({"model": str(base), "adapter": str(lora)})
    assert going["state"] == "loading" and going["model"] == str(base.resolve())
    with pytest.raises(ml.Busy):  # (one at a time)
        ml.load({"model": str(base)})
    done = wait_done()
    assert done["state"] == "idle" and done["owned"], done
    assert os.environ["ACTING_URL"] == ml.URL and os.environ["ACTING_FORMAT"] == "v6"
    first = ml.owned_pid()
    # one loaded here is replaced: the first server stopped, the new one acting
    other = gguf(tmp_path / "m" / "qwen-acting-v5-Q4_K_M.gguf")
    ml.load({"model": str(other)})
    assert wait_done()["owned"] and ml.owned_pid() != first and os.environ["ACTING_FORMAT"] == "v4"
    with pytest.raises(OSError):
        os.kill(first, 0)
    ml.stop()
    assert "ACTING_URL" not in os.environ and ml.owned_pid() is None


def test_a_model_that_does_not_load_says_why(loader, tmp_path):
    loader(fail=True)
    ml.load({"model": str(gguf(tmp_path / "m" / "broken.gguf"))})
    done = wait_done()
    assert done["state"] == "failed" and "unable to load model" in done["message"]
    assert "ACTING_URL" not in os.environ


def test_a_model_the_studio_was_started_with_is_not_replaced(loader, tmp_path):
    os.environ["ACTING_URL"] = "http://127.0.0.1:9"  # (a server of one's own: studio.sh ACTING_URL)
    with pytest.raises(ml.Busy, match="ACTING_URL"):
        ml.load({"model": str(gguf(tmp_path / "m" / "a.gguf"))})
    assert ml.info()["owned"] is False


def test_the_studio_loads_from_its_own_page_only(loader, server, tmp_path):  # noqa: F811
    """POST /api/models/acting starts a program: JSON from this server's page only; a file not there is a 400; GET
    /api/models says how the load goes."""
    path = "/api/models/acting"
    body = json.dumps({"model": str(gguf(tmp_path / "m" / "a.gguf"))}).encode()
    status, out = _raw(server, "POST", path, body, {"Content-Type": "application/json", "Origin": "http://evil.example"})
    assert status == 403
    status, out = _raw(server, "POST", path, body, {"Content-Type": "text/plain"})
    assert status == 415
    status, out = _raw(server, "POST", path, json.dumps({"model": "/no/such.gguf"}).encode(),
                       {"Content-Type": "application/json"})
    assert status == 400 and "파일이 없습니다" in out["error"]
    status, out = _raw(server, "POST", path, body, {"Content-Type": "application/json"})
    assert status == 202 and out["state"] == "loading"
    assert wait_done()["state"] == "idle"
    models = server.get("/api/models")
    assert models["acting"]["state"] == "on" and models["load"]["owned"] is True
    assert models["acting"]["name"] == "a.gguf"


CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


@pytest.mark.skipif(not CHROME.exists(), reason="needs Chrome and node")
def test_the_acting_tab_loads_an_engine_and_it_stops_with_the_studio(loader, tmp_path):
    """No acting model: the 액팅 tab offers 엔진 불러오기 and the files found; the one picked loads and the model line
    names it, 「다른 엔진 불러오기」 offered for it. The studio stopped (SIGTERM), the server it started stops too."""
    import subprocess
    import urllib.request
    from test_viewer import run_server
    mp = tmp_path / "tokki-models"
    gguf(mp / "output" / "base-model.gguf")
    gguf(mp / "output" / "lora" / "acting-gemma-c3e2-f16.gguf")
    env = {"ACTING_URL": "", "ACTING_FORMAT": "", "AVATAR_ACTING_PORT": str(ml.PORT), ml.ASKED_ENV: ""}
    for url in run_server(tmp_path / "rigged", env):
        out = subprocess.run(["node", str(ROOT / "tests" / "viewer_engine_load.js"), url], check=True,
                             capture_output=True, text=True, cwd=ROOT, timeout=300).stdout
        shown = json.loads(out)
        break
    assert shown["errors"] == []
    assert "연기 엔진이 없습니다" in shown["before"] and "엔진 불러오기" in shown["before"]
    assert shown["offered"] == ["base-model.gguf"] and shown["adapters"] == ["acting-gemma-c3e2-f16.gguf"]
    assert "연기 분류: base-model.gguf" in shown["line"] and "v4 형식" in shown["line"]
    assert "다른 엔진 불러오기" in shown["after"]
    time.sleep(1)
    with pytest.raises(OSError):  # (stopped with the studio)
        urllib.request.urlopen(f"{ml.URL}/health", timeout=1)
