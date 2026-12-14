"""The acting model loaded from the studio (액팅 · 채팅 tabs, 「엔진 불러오기」): a GGUF file (and a LoRA adapter, if
any) started on a llama-server while the studio runs, as ./studio.sh --model=... --adapter=... starts it before.

- The model and the adapter are a path (absolute, or from this repository) or a name looked for where studio.sh's
  find_gguf looks (MODEL_PATH/output, output/lora, build/models, MODEL_PATH/base/models); ".gguf" may be left out.
- The server: LLAMA_SERVER, else llama-server on the PATH, else MODEL_PATH/llama.cpp/build/bin/llama-server, on PORT
  (studio.sh's), its log build/llama-<port>.log. Loaded (it answers /health), ACTING_URL and ACTING_FORMAT are set in
  this process's environment: chat_classify reads them for each message.
- The answer format from the files' names as studio.sh says it (format_of), unless ACTING_FORMAT was set when the
  studio started without a model (.env.local): then that.
- Only a server started here is stopped or replaced here (its pid in AVATAR_ACTING_PID: kept when the studio runs
  itself again, os.execv). A model the studio was started with (studio.sh: ACTING_URL), or another program on the
  port, is left as it is: loading is refused (Busy). On the port already, the same files: taken as they are.
- It stops when the studio does (atexit; studio_server turns SIGTERM into an exit for it).
"""
import atexit
import json
import os
import shutil
import signal
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("AVATAR_ACTING_PORT") or 8092)  # (studio.sh's; tests set another)
URL = f"http://127.0.0.1:{PORT}"
LOG = ROOT / "build" / f"llama-{PORT}.log"
MIN_BYTES = 1_000_000  # less: a Git LFS pointer, not the model
WAIT = 180.0           # s a model may take to load
PID_ENV = "AVATAR_ACTING_PID"
ASKED_ENV = "AVATAR_ASKED_FORMAT"  # the ACTING_FORMAT .env.local asked for (kept across a restart)
FOUND_MAX = 60

# (read once, before a load here sets ACTING_FORMAT itself: a restart finds it kept in ASKED_ENV)
if ASKED_ENV not in os.environ:
    os.environ[ASKED_ENV] = "" if os.environ.get("ACTING_URL") else os.environ.get("ACTING_FORMAT", "")


class Busy(Exception):
    """A load refused for what runs now (409): another load going, a model the studio did not start."""


lock = threading.Lock()
state = {"state": "idle"}  # "loading" {model, adapter, started} | "failed" {model, adapter, message} | "idle"
_proc = None


def model_path():
    return Path(os.environ.get("MODEL_PATH") or ROOT.parent / "tokki-models")


def places():
    """Where a name is looked for, as studio.sh's find_gguf, in order."""
    mp = model_path()
    return [mp / "output", mp / "output" / "lora", ROOT / "build" / "models", mp / "base" / "models"]


def llama_server():
    """The llama-server to start, or None."""
    for p in (os.environ.get("LLAMA_SERVER"), shutil.which("llama-server"),
              str(model_path() / "llama.cpp" / "build" / "bin" / "llama-server")):
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def format_of(model, adapter=""):
    """The acting model's answer format from its files' names (studio.sh): v2, v6 (tokki-models gemma-c*), else v4."""
    names = f"{Path(model).name} {Path(adapter).name if adapter else ''}"
    if "acting-v2" in names:
        return "v2"
    import re
    if re.search(r"acting-c\d|acting-gemma-c\d", names):
        return "v6"
    return "v4"


def resolve(text, what="모델"):
    """The file a model or adapter field names (ValueError with the reason in Korean)."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{what} 파일을 고르거나 경로를 적어 주세요")
    text = text.strip()
    if any(c in text for c in "\n\r\0") or len(text) > 1000:
        raise ValueError(f"{what} 경로에 쓸 수 없는 글자가 있습니다")
    text = os.path.expanduser(text)
    if "/" in text:  # a path: that file only (as studio.sh)
        base = Path(text) if Path(text).is_absolute() else ROOT / text
        tries = [base, base.with_name(base.name + ".gguf")]
    else:
        tries = [d / n for d in [ROOT, *places()] for n in (text, text + ".gguf")]
    file = next((t for t in tries if t.is_file()), None)
    if file is None:
        raise ValueError(f"{what} 파일이 없습니다: {text}")
    if file.suffix != ".gguf":
        raise ValueError(f"{what}은 .gguf 파일이어야 합니다: {file.name}")
    if file.stat().st_size < MIN_BYTES:
        raise ValueError(f"{file.name}은 Git LFS 포인터입니다. {model_path()}에서 git lfs pull을 먼저 합니다")
    return file.resolve()


def found():
    """[{"name", "path", "adapter", "size"}] the GGUF files where names are looked for (an adapter: in output/lora or
    named so), for the page to offer."""
    out, seen = [], set()
    for d in places():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.gguf")):
            try:
                size = f.stat().st_size
            except OSError:
                continue
            if size < MIN_BYTES or f.resolve() in seen:
                continue
            seen.add(f.resolve())
            adapter = d.name == "lora" or "lora" in f.name.lower() or "adapter" in f.name.lower()
            out.append({"name": f.name, "path": str(f), "adapter": adapter, "size": size})
    return out[:FOUND_MAX]


def _get(path, timeout=1.5):
    with urllib.request.urlopen(URL + path, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def answers():
    try:
        _get("/health")
        return True
    except (OSError, ValueError):
        return False


def _loaded():
    """(model path, [adapter paths]) the server on PORT has, or None when it does not say."""
    try:
        model = _get("/props").get("model_path") or ""
    except (OSError, ValueError):
        return None
    try:
        loras = [a.get("path", "") for a in _get("/lora-adapters") if a.get("scale", 1)]
    except (OSError, ValueError, AttributeError):
        loras = []
    return model, loras


def _same(a, b):
    return os.path.realpath(a) == os.path.realpath(b)


def owned_pid():
    """The pid of the server this studio started, while it runs, or None."""
    try:
        pid = int(os.environ.get(PID_ENV) or 0)
    except ValueError:
        return None
    if not pid:
        return None
    try:
        os.kill(pid, 0)
    except OSError:
        os.environ.pop(PID_ENV, None)
        return None
    return pid


def stop():
    """The server this studio started stopped (and ACTING_URL with it)."""
    global _proc
    pid = owned_pid()
    if not pid and _proc is not None and _proc.poll() is None:  # (started here, its pid no longer in the environment)
        pid = _proc.pid
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
            for _ in range(50):
                os.kill(pid, 0)
                if _proc is not None and _proc.poll() is not None:
                    break
                time.sleep(0.1)
        except OSError:
            pass
        os.environ.pop(PID_ENV, None)
        if os.environ.get("ACTING_URL") == URL:
            os.environ.pop("ACTING_URL", None)
    _proc = None


atexit.register(stop)


def info():
    """{"state", "model"?, "adapter"?, "message"?, "owned": a server this studio started is the one acting,
    "server": whether a llama-server was found, "found": found()}."""
    with lock:
        now = dict(state)
    return {**now, "owned": bool(owned_pid()) and os.environ.get("ACTING_URL") == URL,
            "server": llama_server() is not None, "found": found()}


def load(body):
    """Start loading {"model", "adapter"?}: (the state, as info's) once it is going; ValueError for a request that is
    not one, Busy when this studio cannot load now."""
    if not isinstance(body, dict):
        raise ValueError("요청 형식이 틀렸습니다")
    model = resolve(body.get("model"), "모델")
    adapter = resolve(body["adapter"], "어댑터") if (body.get("adapter") or "").strip() else None
    with lock:
        if state["state"] == "loading":
            raise Busy("엔진을 불러오는 중입니다. 끝난 뒤에 다시 해 주세요")
        mine = owned_pid()
        url = os.environ.get("ACTING_URL")
        if url and url != URL and not mine:
            raise Busy("스튜디오를 켤 때 정한 연기 모델 서버(ACTING_URL)를 쓰고 있습니다. 바꾸려면 스튜디오를 다시 켭니다")
        if not mine and answers():
            have = _loaded()
            if have and _same(have[0], model) and sorted(map(os.path.realpath, have[1])) == \
                    sorted([os.path.realpath(adapter)] if adapter else []):
                _use(model, adapter)  # (already there: taken as it is)
                state.clear()
                state.update(state="idle")
                return dict(state)
            if url == URL:
                raise Busy("스튜디오를 켤 때 띄운 연기 모델입니다. 바꾸려면 ./studio.sh --model=... 로 다시 켭니다")
            raise Busy(f"포트 {PORT}에서 다른 프로그램이 응답합니다. 그 서버를 끄고 다시 해 주세요 (lsof -ti :{PORT})")
        llama = llama_server()
        if llama is None:
            raise ValueError("llama-server가 없습니다. .env.local의 LLAMA_SERVER나 MODEL_PATH를 정하거나 PATH에 둡니다")
        stop()
        state.clear()
        state.update(state="loading", model=str(model), adapter=str(adapter or ""), started=time.time())
    threading.Thread(target=_start, args=(llama, model, adapter), daemon=True).start()
    return dict(state)


def _use(model, adapter):
    os.environ["ACTING_URL"] = URL
    os.environ["ACTING_FORMAT"] = os.environ.get(ASKED_ENV) or format_of(str(model), str(adapter or ""))


def _start(llama, model, adapter):
    """The server started and waited for: loaded, the studio acts with it; else the state says why."""
    global _proc
    LOG.parent.mkdir(parents=True, exist_ok=True)
    # (the same flags as studio.sh: -c 4096, a context two servers fit in the GPU's memory with)
    cmd = [llama, "-m", str(model), *(["--lora", str(adapter)] if adapter else []), "--reasoning", "off",
           "-c", "4096", "-np", "1", "-ngl", "99", "--host", "127.0.0.1", "--port", str(PORT)]
    try:
        with open(LOG, "w") as log:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    except OSError as e:
        return _failed(model, adapter, f"llama-server를 실행하지 못했습니다: {e.strerror or e}")
    _proc = proc
    os.environ[PID_ENV] = str(proc.pid)
    end = time.time() + WAIT
    while time.time() < end:
        if proc.poll() is not None:
            return _failed(model, adapter, f"llama-server가 멈췄습니다: {_last_line()}")
        if answers():
            with lock:
                _use(model, adapter)
                state.clear()
                state.update(state="idle")
            return None
        time.sleep(0.5)
    stop()
    return _failed(model, adapter, f"{int(WAIT)}초 안에 불러오지 못했습니다: {_last_line()}")


def _last_line():
    try:
        lines = [x for x in LOG.read_text(errors="replace").splitlines() if x.strip()]
    except OSError:
        return "로그 없음"
    return (lines[-1][:200] if lines else "로그 없음") + f" (build/{LOG.name})"


def _failed(model, adapter, message):
    with lock:
        state.clear()
        state.update(state="failed", model=str(model), adapter=str(adapter or ""), message=message)
