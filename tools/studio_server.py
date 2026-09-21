"""Local server for the Avatar Studio: serves catalog/ and runs rigging jobs.

usage: .venv/bin/python tools/studio_server.py [--port 8765]
then open http://127.0.0.1:8765/viewer.html

The viewer's 모션 tab needs it: a page opened from file:// can neither run
the rigging pipeline nor load the rigged fragments. Listens on 127.0.0.1 only.

API (JSON)
  GET  /api/manifest          the rigged store (format 4): motions (hash, face span), items
                              (+ "ready": the motions each item has up to date) (+ "motionsNow")
  POST /api/jobs              {"selection": {...}} or {"items": [["slot","item"], ...]},
                              optional "action": "generate" (default) | "delete",
                              "motions": [...] (default all; required for delete),
                              "force": bool (make existing motions again: overwrite), "label": "..."
                              -> {"id": ...}; jobs run one at a time, in order, so a
                              delete never races a generation on the manifest
  GET  /api/jobs              recent jobs
  GET  /api/jobs/<id>         {"state": queued|running|done|failed, "done", "total", "message", "log", "failures"}
"""
import argparse
import json
import queue
import subprocess
import sys
import threading
import time
import traceback
import uuid
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import catalog_rig  # noqa: E402
from catalog_model import Catalog  # noqa: E402

CATALOG_DIR = ROOT / "catalog"
PIPELINE_DIR = ROOT / "pipeline"
MAX_BODY = 1 << 20
LOG_LINES = 200

jobs = {}                 # id -> job dict
job_order = []            # ids, oldest first
work = queue.Queue()
lock = threading.Lock()

store_info_lock = threading.Lock()
_store_info_cache = {"mtime": None, "data": None}


def pipeline_mtime():
    """Max mtime of pipeline/*.py: changes whenever a rig or motion edit is saved."""
    return max((p.stat().st_mtime for p in PIPELINE_DIR.glob("*.py")), default=0.0)


def get_store_info(run=subprocess.run, mtime_fn=pipeline_mtime):
    """catalog_rig.store_info(), from a fresh subprocess (pipeline/catalog_rig.py --store-info),
    so edits to the rig or the motions apply without restarting the server. Cached until a
    pipeline file's mtime changes, so a repeated /api/manifest does not re-run the pipeline."""
    mtime = mtime_fn()
    with store_info_lock:
        if _store_info_cache["data"] is not None and _store_info_cache["mtime"] == mtime:
            return _store_info_cache["data"]
    proc = run([sys.executable, str(ROOT / "pipeline" / "catalog_rig.py"), "--store-info"],
               cwd=str(ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or "").strip()
        raise RuntimeError(err.splitlines()[-1] if err else f"exit {proc.returncode}")
    data = json.loads(proc.stdout)
    with store_info_lock:
        _store_info_cache["mtime"] = mtime
        _store_info_cache["data"] = data
    return data


def new_job(items, motions, force, label, action="generate"):
    job = {"id": uuid.uuid4().hex[:12], "label": label, "action": action, "state": "queued", "created": time.time(),
           "items": [list(i) for i in items], "motions": motions, "force": force,
           "done": 0, "total": 0, "message": "대기 중", "log": [], "failures": []}
    with lock:
        jobs[job["id"]] = job
        job_order.append(job["id"])
        while len(job_order) > 50:
            jobs.pop(job_order.pop(0), None)
    work.put(job["id"])
    return job


def worker():
    while True:
        job_id = work.get()
        job = jobs.get(job_id)
        if not job:
            continue
        job.update(state="running", started=time.time(), message="시작")

        def progress(done, total, message):
            job.update(done=done, total=total, message=message)
            job["log"] = (job["log"] + [message])[-LOG_LINES:]

        try:
            if job["action"] == "delete":
                removed = catalog_rig.delete([tuple(i) for i in job["items"]], job["motions"], progress)
                job.update(state="done", finished=time.time(), message=f"삭제 완료 (파일 {removed}개)")
                continue
            failures = run_generate(job, progress)
            job["failures"] = failures
            job.update(state="done", finished=time.time(),
                       message="완료" if not failures else f"완료 (실패 {len(failures)}개)")
        except Exception as e:  # noqa: BLE001 - report to the page
            job.update(state="failed", finished=time.time(), message=f"실패: {e}")
            job["log"].append(traceback.format_exc(limit=5))


def run_generate(job, progress):
    """Rig the job's items in a fresh Python process (pipeline/catalog_rig.py), so a
    job always runs the pipeline code on disk: edits to the rig or the motions apply
    without restarting the server. Progress comes back as JSON lines."""
    cmd = [sys.executable, str(ROOT / "pipeline" / "catalog_rig.py"), "--progress-json",
           "--items", *[f"{slot}/{item}" for slot, item in job["items"]]]
    if job["motions"]:
        cmd += ["--motions", *job["motions"]]
    if job["force"]:
        cmd.append("--force")
    failures = []
    proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for line in proc.stdout:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        progress(msg["done"], msg["total"], msg["message"])
        item, sep, error = msg["message"].partition(" failed: ")
        if sep:
            failures.append({"item": item, "error": error})
    err = proc.stderr.read()
    if proc.wait() not in (0, 1):  # 1: some items failed (listed above)
        raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else f"exit {proc.returncode}")
    return failures


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(CATALOG_DIR), **kwargs)

    def log_message(self, fmt, *args):  # quiet: only API errors are printed
        pass

    def translate_path(self, path):
        # /rigged/... comes from the store catalog_rig writes (AVATAR_RIGGED_DIR can move it)
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean.startswith("/rigged/"):
            rel = Path(clean[len("/rigged/"):])
            if ".." in rel.parts:
                return str(catalog_rig.RIGGED / "__invalid__")
            return str(catalog_rig.RIGGED / rel)
        return super().translate_path(path)

    def end_headers(self):
        if self.path.startswith("/rigged/") or self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, data, status=HTTPStatus.OK):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/manifest":
            manifest = catalog_rig.load_manifest()
            manifest.update(get_store_info())  # the motions as they are now (a fresh subprocess):
            for key, entry in manifest["items"].items():  # stale fragments show, even after edits
                entry["ready"] = catalog_rig.ready_motions(manifest, key)
            manifest["motionsNow"] = list(manifest["motions"])
            return self.send_json(manifest)
        if path == "/api/jobs":
            with lock:
                listed = [summary(jobs[i]) for i in reversed(job_order) if i in jobs]
            return self.send_json(listed)
        if path.startswith("/api/jobs/"):
            job = jobs.get(path.rsplit("/", 1)[-1])
            return self.send_json(job) if job else self.send_json({"error": "no such job"}, HTTPStatus.NOT_FOUND)
        if path.startswith("/api/"):
            return self.send_json({"error": "unknown endpoint"}, HTTPStatus.NOT_FOUND)
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/jobs":
            return self.send_json({"error": "unknown endpoint"}, HTTPStatus.NOT_FOUND)
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            return self.send_json({"error": "body required (at most 1 MB)"}, HTTPStatus.BAD_REQUEST)
        try:
            body = json.loads(self.rfile.read(length))
            items, motions = validate(body)
        except (ValueError, TypeError, json.JSONDecodeError) as e:
            return self.send_json({"error": str(e)}, HTTPStatus.BAD_REQUEST)
        action = body.get("action", "generate")
        if action not in ("generate", "delete"):
            return self.send_json({"error": 'action must be "generate" or "delete"'}, HTTPStatus.BAD_REQUEST)
        if action == "delete" and not motions:
            return self.send_json({"error": "delete needs motions"}, HTTPStatus.BAD_REQUEST)
        job = new_job(items, motions, bool(body.get("force")), str(body.get("label") or "")[:80], action)
        return self.send_json(summary(job), HTTPStatus.ACCEPTED)


def validate(body):
    """(items, motions) from a job request; only known slots, items and motions pass."""
    if not isinstance(body, dict):
        raise ValueError("JSON object expected")
    catalog = Catalog()
    if isinstance(body.get("selection"), dict):
        selection = {str(k): (None if v is None else str(v)) for k, v in body["selection"].items()}
        items = catalog.selected_items(selection)
    elif isinstance(body.get("items"), list):
        items = []
        for entry in body["items"]:
            slot, item = (str(x) for x in entry)
            if slot != "base" and not catalog.item(slot, item):
                raise ValueError(f"unknown item {slot}/{item}")
            items.append((slot, item))
    else:
        raise ValueError('"selection" or "items" required')
    known = set(catalog_rig.all_motions())
    motions = body.get("motions")
    if motions is not None:
        if not isinstance(motions, list) or not set(map(str, motions)) <= known:
            raise ValueError(f"motions must be a subset of {sorted(known)}")
        motions = [str(m) for m in motions]
    return items, motions


def summary(job):
    return {k: job[k] for k in ("id", "label", "action", "state", "done", "total", "message", "created")}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    threading.Thread(target=worker, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Avatar Studio: http://127.0.0.1:{args.port}/viewer.html  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
