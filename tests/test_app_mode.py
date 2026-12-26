"""The studio in the Mac app (AVATAR_APP=1): the features the app leaves out (연기: 액팅 · 채팅, 출시: 점검 · 패키지, 모아보기,
the 점검 of the 모션 tab) answer 404 and nothing else changes; without AVATAR_APP the studio is as it was. The app's server
is a process of its own (the variable is read when the module is imported); the studio without it is the in-process
server of test_motion_create_server. The page's side is tests/test_viewer.py's (tests/viewer_app_mode.js)."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import studio_server  # noqa: E402
from test_motion_create_server import server  # noqa: E402,F401  (the studio without the app mode, in this process)

VERSION = "20261124-abc1234"
REFUSAL = {"error": "앱에 없는 기능입니다"}
# each is an endpoint of a left-out feature that answers something else (400, 200) outside the app
BLOCKED = [("POST", "/api/acting"), ("POST", "/api/acting/write"), ("POST", "/api/chat"), ("POST", "/api/chat/prepare"),
           ("GET", "/api/chat/options"), ("POST", "/api/checks"), ("POST", "/api/check-runs"), ("GET", "/api/check-runs"),
           ("PUT", "/api/check-ignores"), ("GET", "/api/engine-package"), ("POST", "/api/engine-package"),
           ("POST", "/api/lab/joints/package"), ("GET", "/lab/joints/")]
# the same features' other calls (a run, a kept run, a picture, a model's address), which answer 404 or do harm outside
# the app (a kept run removed), so the studio without the app mode is not asked them
ALSO_BLOCKED = [("POST", "/api/check-ignores"), ("GET", "/api/models"), ("GET", "/api/check-runs/2026-11-24_01"),
                ("PUT", "/api/check-runs/2026-11-24_01/keep"), ("DELETE", "/api/check-runs/2026-11-24_01/keep"),
                ("DELETE", "/api/check-kept"), ("GET", "/check-runs/2026-11-24_01/images/1.png"),
                ("GET", "/lab/joints"), ("GET", "/lab/joints/?embed"), ("GET", "/api/acting/write"),
                ("GET", "/api/chat?x=1"), ("GET", "/api/outfit-drafts"), ("POST", "/api/outfit-drafts"),
                ("GET", "/api/outfit-drafts/top901"), ("POST", "/api/outfit-drafts/again"), ("POST", "/api/outfit-drafts/parts"),
                ("POST", "/api/outfit-drafts/confirm"), ("POST", "/api/outfit-drafts/adopt"), ("POST", "/api/outfit-drafts/trash")]
# what the tabs that stay call (the page's fetchJson of 편집 · 세트 · 아바타 with 모션 만들기 · 헤어 · 악세사리 · 바디템 with the
# item editor · 리깅 · 히스토리, the 카탈로그 menu and 설정): GETs answer 200, the POSTs are asked with nothing to do
# (a refusal of 400 is an answer of the studio, 404 is the app's)
KEPT_GETS = ["/app-mode.js", "/viewer.html", "/api/catalogs", "/api/manifest", "/api/sets", "/api/motion-types",
             "/api/rig/options", "/api/jobs", "/api/motion-ai/settings", "/api/motion-drafts", "/api/item-drafts",
             "/api/rig-test/hips", "/api/outfit-drafts/items", "/api/outfit-drafts/top001", "/rig_test/index.html?draft=top001"]
KEPT_POSTS = ["/api/rig", "/api/outfit-drafts/note", "/api/rig/package", "/api/timing", "/api/export/lottie", "/api/motion-create/preview",
              "/api/motion-create/face", "/api/motion-create/base-marks", "/api/motion-create/import",
              "/api/motion-create/revert", "/api/motion-create/export-gif", "/api/user-motions", "/api/export/reveal",
              "/api/export/work", "/api/item-motion/item", "/api/item-motion/preview", "/api/item-motion/save", "/api/catalogs/load",
              "/api/catalogs/switch", "/api/catalogs/delete", "/api/motion-ai/settings"]


class Studio:
    def __init__(self, base):
        self.base = base

    def call(self, method, path, body=None):
        """(status, content type, cache control, body bytes) of a request (a JSON body when there is one)."""
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data is not None else {})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, r.headers.get("Content-Type"), r.headers.get("Cache-Control"), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type"), e.headers.get("Cache-Control"), e.read()

    def status(self, method, path, body=None):
        return self.call(method, path, body)[0]


@pytest.fixture(scope="module")
def app_server(tmp_path_factory):
    """tools/studio_server.py started with AVATAR_APP=1 and APP_VERSION, every file it writes in a folder of the test's own."""
    folder = tmp_path_factory.mktemp("app")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "AVATAR_APP": "1", "APP_VERSION": VERSION, "AVATAR_MOTION_DRAFTS_DIR": str(folder / "drafts"),
           "AVATAR_ITEM_DRAFTS_DIR": str(folder / "item_drafts"), "AVATAR_TIMING_LOG": str(folder / "timing.jsonl"),
           "AVATAR_REVEAL_LOG": os.devnull, "AVATAR_OUTPUT_DIR": str(folder / "exports")}
    proc = subprocess.Popen([sys.executable, str(ROOT / "tools" / "studio_server.py"), "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    studio = Studio(f"http://127.0.0.1:{port}")
    deadline = time.time() + 30
    while True:
        try:
            studio.call("GET", "/api/catalogs")
            break
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            if time.time() > deadline or proc.poll() is not None:
                proc.terminate()
                raise RuntimeError("studio_server.py did not come up in time")
            time.sleep(0.1)
    try:
        yield studio
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def test_the_left_out_features_answer_404_in_the_app(app_server):
    for method, path in BLOCKED + ALSO_BLOCKED:
        body = {} if method in ("POST", "PUT") else None
        status, kind, _, raw = app_server.call(method, path, body)
        assert status == 404, (method, path, status)
        assert json.loads(raw) == REFUSAL and kind.startswith("application/json"), (method, path, raw)


def test_without_a_data_folder_the_app_shows_the_outfits_values_and_saves_none(app_server):
    """리깅 테스트's 엉덩이 폭 are in a git file, in the app's bundle: never written there (with its data folder:
    test_app_like_run.py)."""
    status, _, _, raw = app_server.call("GET", "/api/rig-test/hips")
    assert status == 200 and json.loads(raw)["canSave"] is False
    status, _, _, raw = app_server.call("PUT", "/api/rig-test/hips", {"item": "bottom/bottom024", "mode": "orig"})
    assert (status, json.loads(raw)) == (404, REFUSAL)
    # (each top's 맞춤 the same: tools/pose_rig_lab/top_fits.json)
    status, _, _, raw = app_server.call("GET", "/api/rig-test/top-fits")
    assert status == 200 and json.loads(raw)["canSave"] is False
    status, _, _, raw = app_server.call("PUT", "/api/rig-test/top-fits", {"item": "top/top009", "fit": {"length": "tuck"}})
    assert (status, json.loads(raw)) == (404, REFUSAL)


def test_jobs_of_left_out_features_are_refused_in_the_app(app_server):
    # (the kinds of job the 점검 · 패키지 tabs queue: studio_server.APP_LEFT_OUT_ACTIONS, as the worker names them)
    for action in ("check", "checkall", "package"):
        status, _, _, raw = app_server.call("POST", "/api/jobs", {"action": action})
        assert (status, json.loads(raw)) == (404, REFUSAL), action
    # the jobs that stay are asked as before: no 404 (a request with nothing to make is a 400, an unknown kind too)
    for action in ("generate", "delete", "bogus"):
        assert app_server.status("POST", "/api/jobs", {"action": action}) == 400, action


def test_the_kept_features_answer_in_the_app(app_server):
    for path in KEPT_GETS:
        assert app_server.status("GET", path) == 200, path
    for path in KEPT_POSTS:
        assert app_server.status("POST", path, {}) not in (404, 415, 500), path
    assert app_server.status("POST", "/api/export/work", {}) == 200  # (a zip of what there is, in the test's export folder)
    assert app_server.status("POST", "/api/rig", {}) == 400


def test_app_mode_js(app_server, server):  # noqa: F811
    status, kind, cache, raw = app_server.call("GET", "/app-mode.js")
    assert status == 200 and kind.startswith("text/javascript") and cache == "no-store", (status, kind, cache)
    assert raw.decode() == f'window.AVATAR_APP = {{"version": "{VERSION}"}};\nwindow.AVATAR_ENGINE_BUILD = false;\n'
    status, kind, _, raw = Studio(server.base).call("GET", "/app-mode.js")  # (the studio without the app mode)
    assert status == 200 and kind.startswith("text/javascript"), (status, kind)
    assert raw.decode() == "window.AVATAR_APP = null;\nwindow.AVATAR_ENGINE_BUILD = false;\n"


def test_the_engine_build_is_off_unless_asked_for(server, monkeypatch):  # noqa: F811
    """Without AVATAR_ENGINE_BUILD=1 the page hides the 릴리즈 tab's 엔진 빌드 and the server refuses it (GET and POST);
    with it (./studio.sh --engine-build) both are there; in the app it stays off whatever the variable says."""
    studio = Studio(server.base)
    for method, body in (("GET", None), ("POST", {"platforms": ["ios"], "model": False})):
        status, _, _, raw = studio.call(method, "/api/engine-package", body)
        assert status == 404 and json.loads(raw)["error"] == studio_server.ENGINE_BUILD_OFF, (method, status, raw)
    monkeypatch.setattr(studio_server, "ENGINE_BUILD", True)
    assert studio_server.app_mode_script().decode().endswith("window.AVATAR_ENGINE_BUILD = true;\n")
    status, _, _, raw = studio.call("GET", "/api/engine-package")
    assert status == 200 and "platforms" in json.loads(raw), raw
    # the rule, as the module reads it when it is imported (a server process): asked for and not the app
    for app, asked, on in (("", "1", True), ("", "", False), ("1", "1", False)):
        env = {**os.environ, "AVATAR_APP": app, "AVATAR_ENGINE_BUILD": asked}
        said = subprocess.run([sys.executable, "-c", "import studio_server; print(studio_server.ENGINE_BUILD)"],
                              cwd=ROOT / "tools", env=env, capture_output=True, text=True, check=True).stdout.strip()
        assert said == str(on), (app, asked, said)


def test_without_app_mode_nothing_is_blocked(server, monkeypatch):  # noqa: F811
    monkeypatch.setattr(studio_server, "APP_MODE", False)
    monkeypatch.setattr(studio_server, "ENGINE_BUILD", True)  # (the 엔진 빌드 asked for: it has its own switch, below)
    studio = Studio(server.base)
    for method, path in BLOCKED:  # (no body: a POST with one would start a real 점검 or a package build in this process's worker)
        assert studio.status(method, path) != 404, (method, path)
    for method, path in BLOCKED + ALSO_BLOCKED:
        assert studio_server.app_blocked(method, path) is False, (method, path)
    # (a job of any kind is refused or taken as it was: 400 for the kind the queue never takes from the page)
    assert studio.status("POST", "/api/jobs", {"action": "check"}) == 400


def test_app_blocked_is_decided_by_the_path_in_the_app(monkeypatch):
    monkeypatch.setattr(studio_server, "APP_MODE", True)
    for method, path in BLOCKED + ALSO_BLOCKED:
        assert studio_server.app_blocked(method, path) is True, (method, path)
    # (a path that only starts with a left-out one's name is not that feature's)
    for path in KEPT_GETS + KEPT_POSTS + ["/api/jobs/abc123", "/api/rig/channels", "/api/check", "/api/acting-x",
                                          "/api/chatty", "/labs/joints/", "/check-runsx"]:
        assert studio_server.app_blocked("GET", path) is False, path


def test_app_mode_is_set_by_the_environment_when_the_server_is_imported():
    def imported(**env):
        got = {k: v for k, v in os.environ.items() if k not in ("AVATAR_APP", "APP_VERSION")}
        got.update(env, PYTHONPATH=str(ROOT / "tools"))
        out = subprocess.run([sys.executable, "-c", "import studio_server as s; print(s.APP_MODE, repr(s.APP_VERSION))"],
                             cwd=ROOT, env=got, capture_output=True, text=True, check=True)
        return out.stdout.split()
    assert imported(AVATAR_APP="1", APP_VERSION="x1") == ["True", "'x1'"]
    assert imported(AVATAR_APP="1") == ["True", "''"]
    assert imported() == ["False", "''"]
    assert imported(AVATAR_APP="0")[0] == "False" and imported(AVATAR_APP="")[0] == "False"


def test_the_app_takes_its_saved_settings_from_the_data_folder_and_a_checkout_does_not(tmp_path, monkeypatch):
    """The app has no ./studio.sh: its server sets the settings screen's names and the catalog download address from
    the data folder's .env.local as it starts (the environment's own win). A checkout (no AVATAR_DATA_DIR) reads nothing."""
    import local_settings
    assert studio_server.APP_ENV_NAMES == (*studio_server.SETTING_NAMES.values(), "AVATAR_ASSET_BASE_URL")
    env = tmp_path / ".env.local"
    env.write_text("MOTION_AI=claude-code\nANTHROPIC_API_KEY=sk-ant-saved-0123456789\nMOTION_AI_EFFORT=low\n"
                   "AVATAR_ASSET_BASE_URL=https://cdn.example.com\nACTING_MODEL=a.gguf\nAVATAR_SETS_DIR=/elsewhere\n")
    monkeypatch.setattr(local_settings, "ENV_FILE", env)
    for name in (*studio_server.APP_ENV_NAMES, "ACTING_MODEL", "AVATAR_SETS_DIR", "AVATAR_DATA_DIR"):
        monkeypatch.setenv(name, "")  # (set first, so that what the load sets is taken away after the test)
        monkeypatch.delenv(name)
    assert studio_server.load_app_settings() == [] and "MOTION_AI" not in os.environ  # (a checkout)
    monkeypatch.setenv("AVATAR_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MOTION_AI_EFFORT", "max")
    assert studio_server.load_app_settings() == ["MOTION_AI", "ANTHROPIC_API_KEY", "AVATAR_ASSET_BASE_URL"]
    assert os.environ["MOTION_AI"] == "claude-code" and os.environ["MOTION_AI_EFFORT"] == "max"
    assert local_settings.ai_settings()["keySet"] is True
    assert os.environ["AVATAR_ASSET_BASE_URL"] == "https://cdn.example.com"
    assert "ACTING_MODEL" not in os.environ and "AVATAR_SETS_DIR" not in os.environ
