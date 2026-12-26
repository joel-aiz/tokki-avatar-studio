"""The studio as the Mac app runs it: a copy of the sources nobody may write in, the data folder and the export folder under
paths with a space and Korean in them, no `node` on PATH, and nothing in the environment that points a folder somewhere
else (every AVATAR_* variable the tests set is taken out: the data folder is the one place the studio writes).

One run through what the app's tabs do (a catalog loaded, items made, an accessory's and a hair's motion saved, a motion type
and a set saved, a Lottie exported and handed back in, the AI settings saved, a plan and a motion asked of the AI as the
tests do: MOTION_AI=fake, another catalog version loaded and switched to), then: every request worked, the server's log has no
refusal to write, the copy of the sources is as it was (files and contents), each thing the studio wrote is in the data
folder or the export folder (several of the writes are caught and shrugged off by the studio when they fail, so the files
are looked for, not only the answers), and the API key given is in .env.local alone.

The sources are what git keeps (`git ls-files`, as the working tree has them): a new file the test needs must be added to git."""
import base64
import hashlib
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from test_catalog_store import master_of_fixture

ROOT = Path(__file__).resolve().parent.parent
KEY = "sk-ant-api03-LIKE-THE-APP-0123456789-abcdefghij"  # (a key that is none: the settings take any)
WING = {"u_backitem004_1": {"ids": ["Union"], "side": "L",
                            "move": {"type": "swing", "amount": 8, "from": 0, "to": 20, "pivot": "right"}}}
FACE = "faceexpression002-01"
LIMIT = 900  # s any one wait may take (a generate job; the studio running itself again)


def copy_sources(dest):
    """What git keeps, as the files are in the working tree now (a file listed and gone is left out), into dest."""
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout
    for raw in listed.split(b"\0"):
        if not raw:
            continue
        rel = Path(os.fsdecode(raw))
        if not (ROOT / rel).is_file():
            continue
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dest / rel)


def chmod(folder, mode):
    subprocess.run(["chmod", "-R", mode, str(folder)], check=True)


def snapshot(folder):
    """{path in the folder: sha1 of its content, None for a folder}: what a write there would change."""
    return {path.relative_to(folder).as_posix(): None if path.is_dir() else hashlib.sha1(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*"))}


def path_without_node():
    """PATH as it is with the folders that have a `node` taken out (the app's Mac has none), the system's four kept."""
    kept = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d and not (Path(d) / "node").exists()]
    kept += [d for d in ("/usr/bin", "/bin", "/usr/sbin", "/sbin") if d not in kept]
    path = os.pathsep.join(kept)
    assert shutil.which("node", path=path) is None
    return path


def app_env(data, exports, home, scratch):
    """The environment of the app's server: what the app sets (AVATAR_APP, AVATAR_DATA_DIR, AVATAR_OUTPUT_DIR,
    PYTHONDONTWRITEBYTECODE), the AI answering with its examples, a home and a temporary folder of the test's own to see
    whether anything is written there; no other AVATAR_*, MOTION_AI* or ANTHROPIC_* of this Mac or of the tests."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("AVATAR_", "MOTION_AI", "ANTHROPIC_", "APP_VERSION"))}
    env.update(PATH=path_without_node(), HOME=str(home), TMPDIR=str(scratch), AVATAR_APP="1", AVATAR_DATA_DIR=str(data),
               AVATAR_OUTPUT_DIR=str(exports), PYTHONDONTWRITEBYTECODE="1", MOTION_AI="fake")
    return env


class App:
    """The server started as the app starts it, and a client of it that keeps every answer it was given."""

    def __init__(self, src, env, log_path):
        self.src, self.env, self.log_path = src, env, log_path
        self.answers = []  # every response body (text), to look for what must not be in them
        self.proc = self.log = None
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"

    def start(self):
        self.log = open(self.log_path, "ab")  # (a start again adds to the same log, as the app's server.log)
        self.proc = subprocess.Popen([sys.executable, str(self.src / "tools" / "studio_server.py"), "--port", str(self.port)],
                                     cwd=self.src, env=self.env, stdout=self.log, stderr=subprocess.STDOUT)
        self.wait_for(lambda: self.get("/api/catalogs"), "the studio server")

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if self.log is not None:
            self.log.close()

    def wait_for(self, ask, what, limit=120):
        """ask() -> a truthy answer, as soon as it gives one (a refused connection while the server starts is no answer)."""
        deadline = time.time() + limit
        while True:
            try:
                got = ask()
                if got:
                    return got
            except (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException):
                pass
            assert self.proc.poll() is None, f"{what}: the server ended ({self.proc.returncode})"
            assert time.time() < deadline, f"{what}: not there after {limit} s"
            time.sleep(0.3)

    def call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data is not None else {})
        try:
            with urllib.request.urlopen(req, timeout=LIMIT) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        self.answers.append(raw.decode("utf-8", "replace"))
        return status, raw

    def ask(self, method, path, body=None, expect=(200, 202)):
        status, raw = self.call(method, path, body)
        assert status in expect, (method, path, status, raw[:600])
        return json.loads(raw) if raw else None

    def get(self, path):
        return self.ask("GET", path)

    def post(self, path, body):
        return self.ask("POST", path, body)

    def wait_job(self, job_id):
        """The job followed to its end; it must be done, with nothing failed in it."""
        def ended():
            job = self.get(f"/api/jobs/{job_id}")
            return job if job["state"] not in ("queued", "running") else None
        done = self.wait_for(ended, f"job {job_id}", LIMIT)
        assert done["state"] == "done", (done["message"], done.get("log", [])[-3:])
        assert not done.get("failures"), done["failures"]
        return done


def keys_in(folder):
    """The files under folder that hold the API key."""
    needle = KEY.encode()
    return [path.relative_to(folder).as_posix() for path in sorted(folder.rglob("*"))
            if path.is_file() and needle in path.read_bytes()]


def test_the_app_runs_from_a_read_only_copy_and_writes_only_to_its_folders(tmp_path):
    # the app's bundle has a space in its path; the data and the export folders are the user's (a space, Korean)
    src = tmp_path / "Avatar Studio.app" / "Contents" / "Resources" / "src"
    data = tmp_path / "Application Support" / "아바타 스튜디오"
    exports = tmp_path / "Exports 폴더"
    logs = tmp_path / "Logs"
    home, scratch = tmp_path / "home", tmp_path / "scratch"
    for folder in (src, data, exports, logs, home, scratch):
        folder.mkdir(parents=True)
    copy_sources(src)
    before = snapshot(src)
    assert "tools/studio_server.py" in before and "tests/fixtures/catalog/catalog.json" in before
    env = app_env(data, exports, home, scratch)
    env["AVATAR_CATALOG_FETCH_FROM"] = str(src / "tests" / "fixtures" / "catalog")  # (the load without the network)
    app = App(src, env, logs / "server.log")
    chmod(src, "a-w")
    failed = True
    try:
        # the catalog in the data folder, loaded as the app's first start does it: its own Python, the copy's sources
        master = master_of_fixture()
        master_path = tmp_path / "마스터 카탈로그.json"
        master_path.write_text(json.dumps(master, ensure_ascii=False))
        loaded = subprocess.run([sys.executable, str(src / "pipeline" / "catalog_store.py"), "load", str(master_path), "--use"],
                                cwd=src, env=env, capture_output=True, text=True)
        assert loaded.returncode == 0, loaded.stdout + loaded.stderr
        first = master["version"]
        assert (data / "catalogs" / "current").is_file() and (data / "catalogs" / first).is_dir()

        app.start()
        assert app.get("/api/catalogs")["current"] == first
        assert app.call("POST", "/api/acting", {})[0] == 404  # (the app's: AVATAR_APP reached the server)
        assert app.get("/api/manifest")["catalog"]["name"] == first

        # two items, one motion, to the end
        made = app.post("/api/jobs", {"items": [["headitem", "headitem001"], ["faceitem", "faceitem001"]],
                                      "motions": ["idle"], "label": "앱처럼 돌리는 시험"})
        app.wait_job(made["id"])
        # an item's own motion saved: the settings written, the item rigged again for every motion
        saved = app.post("/api/item-motion/save", {"item": "backitem004", "rules": WING})
        assert saved["rules"]
        app.wait_job(saved["job"]["id"])
        assert "backitem004" in app.get("/api/manifest")["accessories"]
        assert json.loads((data / "catalogs" / first / "accessory_parts.json").read_text())["backitem004"] == saved["rules"]

        # the item previewed on the avatar's face (what the item editor does before a save: its pieces are made in build/)
        preview = app.post("/api/item-motion/preview", {"item": "backitem004", "rules": WING, "alone": True,
                                                        "selection": {"faceexpression": FACE, "hair": "hair003"}})
        assert preview["lottie"]["layers"] and (data / "build" / "item_motion_preview").exists()
        # a hair's bending asked of the AI (its examples), looked at and saved; an item's version is kept for each
        job = app.post("/api/item-motion/plan", {"item": "hair017", "request": "뒷머리를 크게"})
        planned = app.wait_job(job["id"])["result"]
        assert (data / "build" / "item_drafts" / f"{planned['draftId']}.json").is_file()
        hair = app.post("/api/item-motion/save", {"item": "hair017", "settings": {
            "front": {"follow": "strong", "wind": None}, "back": {"follow": "strong", "wind": "weak"}}})
        app.wait_job(hair["job"]["id"])
        assert "hair017" in json.loads((data / "catalogs" / first / "hair_motion.json").read_text())
        # a special item's motion type: a setting of the repository's, saved in the data folder
        assert app.ask("PUT", "/api/motion-types/spitem001", {"type": "animal"})["assigned"]["spitem001"] == "animal"
        assert json.loads((data / "catalog" / "motion_types.json").read_text())["spitem001"] == "animal"

        # an outfit's 의상 조정 and pieces: over the bundle's, item by item, in the data folder; taken out as work
        fits = app.get("/api/rig-test/top-fits")
        assert fits["canSave"] is True and fits["saved"]["top/top009"]["length"] == "normal"
        app.ask("PUT", "/api/rig-test/top-fits", {"item": "top/top009", "fit": {}})
        app.ask("PUT", "/api/rig-test/top-fits", {"item": "top/top001", "fit": {"length": "tuck"}})
        app.ask("PUT", "/api/rig-test/hips", {"item": "bottom/bottom001", "mode": "orig"})
        app.ask("PUT", "/api/rig-test/item-rules", {"item": "bottom/bottom014", "rules": {"thighL": [-2, 2]}})
        piece = {"3": {"from": "0123abcd", "paths": [{"d": "M0 0L9 0L9 9Z", "fill": "#112233"}]}}
        app.ask("PUT", "/api/rig-test/parts", {"item": "top/top001", "pieces": piece})
        now = app.get("/api/rig-test/top-fits")["saved"]
        assert "top/top009" not in now and now["top/top001"] == {"length": "tuck"} and now["top/top015"] == fits["saved"]["top/top015"]
        assert app.get("/api/rig-test/parts") == {"saved": {"top/top001": piece}, "canSave": True, "canCheck": False}
        values = {"top_fits": {"top/top001": {"length": "tuck"}, "top/top009": None}, "hip_widths": {"bottom/bottom001": "orig"},
                  "item_rules": {"bottom/bottom014": {"thighL": [-2, 2]}}, "part_overrides": {"top/top001": piece}}
        assert json.loads((data / "outfit_values.json").read_text()) == values
        work = app.post("/api/export/work", {"groups": ["outfits"]})
        zipped = exports / work["path"].split("/")[-1]
        with zipfile.ZipFile(zipped) as z:
            assert json.loads(z.read("outfits/outfit_values.json")) == values
        # taken in again: what is back to the default here comes in, the rest is the same
        app.ask("PUT", "/api/rig-test/top-fits", {"item": "top/top001", "fit": {}})
        app.ask("PUT", "/api/rig-test/top-fits", {"item": "top/top009", "fit": fits["saved"]["top/top009"]})
        assert "top_fits" not in json.loads((data / "outfit_values.json").read_text())  # (as the bundle's: none of its own)
        body = {"zip": base64.b64encode(zipped.read_bytes()).decode()}
        states = {e["key"]: e["state"] for e in app.post("/api/import/work/check", body)["entries"]}
        assert states == {"outfit/top_fits/top/top001": "new", "outfit/top_fits/top/top009": "differs", "outfit/hip_widths/bottom/bottom001": "same",
                          "outfit/item_rules/bottom/bottom014": "same", "outfit/part_overrides/top/top001": "same"}
        assert app.post("/api/import/work", {**body, "take": ["outfit/top_fits/top/top009"]})["added"]["outfit"] == 2
        assert json.loads((data / "outfit_values.json").read_text()) == values
        zipped.unlink()

        # a set
        selection = {"faceexpression": FACE, "hair": "hair003"}
        app.ask("PUT", "/api/sets/app-like-1", {"name": "세트 하나", "catalogVersion": first, "selection": selection})
        assert [s["id"] for s in app.get("/api/sets")["sets"]] == ["app-like-1"]

        # a Lottie, exported: the pose played on that avatar, written under the export folder
        rig = app.post("/api/rig", {"selection": selection, "mode": "play"})
        assert rig["lottie"]["layers"], rig["missing"]
        out = app.post("/api/export/lottie", {"motion": "app_like_pose", "lottie": rig["lottie"]})
        assert out["folderName"] in os.listdir(exports) and (exports / out["folderName"] / "app_like_pose.json").is_file()

        gif = app.post("/api/motion-create/export-gif", {"motion": "app_like_pose", "lottie": rig["lottie"],
                                                         "folder": out["folderName"]})
        assert (exports / out["folderName"] / "app_like_pose.gif").is_file() and gif["frames"] > 1

        # the AI settings: the key goes to .env.local and is never answered
        settings = app.post("/api/motion-ai/settings", {"apiKey": KEY, "mode": "fake", "effort": "low"})
        assert settings["keySet"] is True and KEY not in json.dumps(settings)
        assert f"ANTHROPIC_API_KEY={KEY}" in (data / ".env.local").read_text().splitlines()
        assert app.get("/api/motion-ai/settings")["keySet"] is True  # (read again: the key is not in this answer either)
        # the app quit and opened again: the settings saved are read from the data folder's .env.local (the app sets no
        # MOTION_AI: the test's own is not given to this start, the AI's examples are asked for by the saved mode)
        app.stop()
        app.env = {k: v for k, v in env.items() if k != "MOTION_AI"}
        app.start()
        again = app.get("/api/motion-ai/settings")
        assert (again["keySet"], again["mode"], again["effort"]) == (True, "fake", "low") and KEY not in json.dumps(again)

        # a motion with a new graphic asked for (the AI's examples), played on the avatar (the graphic's picture is written
        # in build/), kept as the studio's own motion
        job = app.post("/api/motion-create", {"request": "화남을 진행하면서 머리 이마 위로 불꽃이 위로 로켓처럼 폭팔하는 모션",
                                              "base": "angry", "style": "new"})
        made = app.wait_job(job["id"])["result"]
        draft = made["draftId"]
        assert made["graphics"] and (data / "build" / "motion_drafts" / f"{draft}.json").is_file()
        played = app.post("/api/motion-create/preview", {"draftId": draft, "selection": selection})
        assert played["lottie"]["layers"] and list((data / "build" / "motion_graphics").glob("*.svg"))
        app.post("/api/user-motions", {"action": "save", "draftId": draft, "name": "u_app_like", "label": "앱 시험",
                                       "kind": "동작"})
        assert (data / "user_motions" / "u_app_like.json").is_file()
        assert "u_app_like" in app.get("/api/manifest")["motions"]
        # a Lottie that carries a draft's motion handed back in: the base kept for the maker (build/motion_imports)
        kept = app.post("/api/export/lottie", {"motion": "draft_v1", "draftId": draft, "lottie": played["lottie"],
                                               "folder": out["folderName"]})
        handed_in = json.loads((exports / kept["folderName"] / "draft_v1.json").read_text())
        imported = app.post("/api/motion-create/import", {"lottie": handed_in})
        assert imported["base"].startswith("import:") and any((data / "build" / "motion_imports").glob("*.json"))
        # the motion deleted: its file goes to the trash in the data folder
        deleted = app.post("/api/user-motions", {"action": "delete", "name": "u_app_like"})
        if deleted["job"]:
            app.wait_job(deleted["job"]["id"])
        assert (data / "user_motions" / ".trash").is_dir() and not (data / "user_motions" / "u_app_like.json").exists()

        # the same catalog loaded as another version (a master that differs) and switched to: the server runs itself again
        again = {**master, "version": f"{first}-app"}
        job = app.post("/api/catalogs/load", {"master": again})
        second = app.wait_job(job["job"])["result"]["name"]
        assert second != first and (data / "catalogs" / second / "meta.json").is_file()
        assert app.post("/api/catalogs/switch", {"name": second}) == {"restarting": True}
        app.wait_for(lambda: app.get("/api/catalogs")["current"] == second, "the studio on the other version")
        assert (data / "catalogs" / "current").read_text().strip() == second
        app.ask("PUT", "/api/sets/app-like-2", {"name": "세트 둘", "catalogVersion": second, "selection": selection})
        assert [s["id"] for s in app.get("/api/sets")["sets"]] == ["app-like-1", "app-like-2"]
        assert app.get("/api/manifest")["catalog"]["name"] == second
        failed = False
    finally:
        app.stop()
        chmod(src, "u+w")
        if failed:
            print((logs / "server.log").read_text(errors="replace")[-4000:])

    # what the run left
    log = (logs / "server.log").read_text(errors="replace")
    for word in ("PermissionError", "Read-only", "Errno 13", "Errno 30", "Traceback"):
        assert word not in log, (word, log[-2000:])
    assert log.count("다시 시작합니다") >= 2  # (the first start pins the catalog and runs again; the switch runs it again)
    assert snapshot(src) == before  # (the sources: the same files with the same contents, nothing new in them)
    for name in ("catalogs", "build", "sets", "user_motions", ".env.local", "catalog", "build/studio_timing.jsonl"):
        assert (data / name).exists(), (name, sorted(os.listdir(data)))
    assert [name for name in os.listdir(exports)] == [out["folderName"]]
    assert keys_in(data) == [".env.local"] and keys_in(exports) == [] and KEY not in log
    assert not any(KEY in text for text in app.answers)
    assert os.listdir(home) == [] and os.listdir(scratch) == []  # (nothing in the home folder nor the temporary one)
