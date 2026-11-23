"""The studio server's catalogs (tools/studio_server.py's /api/catalogs*): the versions listed, a master catalog loaded
as a job, a switch that writes current and restarts the server, a version deleted; with no catalog, the APIs that need
one answer 409 and the page gets an empty viewer data; this Mac's work of before versions moved once
(catalog_store.migrate_legacy). A real server in this process (test_motion_create_server's), no network: the download
is the fixture's files (test_catalog_store.fake_fetch)."""
import http.client
import json
import time
import urllib.error
import urllib.request

import pytest

import catalog_art
import catalog_store
from test_catalog_store import fake_fetch, master_of_fixture
from test_motion_create_server import _raw, _worker, server, studio_server  # noqa: F401  (the fixture and its workers)

POSTS = ("/api/catalogs/load", "/api/catalogs/switch", "/api/catalogs/delete")


@pytest.fixture
def catalogs(server, tmp_path, monkeypatch):  # noqa: F811
    """An empty catalogs folder of the test's own, no AVATAR_CATALOG_DIR over it, the fixture's files as the download,
    and studio_server.restart recorded (never run)."""
    folder = tmp_path / "catalogs"
    monkeypatch.delenv("AVATAR_CATALOG_DIR", raising=False)
    monkeypatch.setenv("AVATAR_CATALOGS_DIR", str(folder))
    monkeypatch.setattr(catalog_store.fetch_catalog, "load_env", lambda *args, **kwargs: None)
    monkeypatch.delenv("AVATAR_ASSET_BASE_URL", raising=False)
    monkeypatch.setattr(catalog_store, "default_fetch", fake_fetch)
    restarts = []
    monkeypatch.setattr(studio_server, "restart", lambda *args, **kwargs: restarts.append(args))
    return folder, restarts


def _post(server, path, body, headers=None):  # noqa: F811
    return _raw(server, "POST", path, json.dumps(body).encode(), {"Content-Type": "application/json", **(headers or {})})


def _get_text(server, path):  # noqa: F811
    """(status, content type, cache control, body text) of a GET."""
    try:
        with urllib.request.urlopen(server.base + path, timeout=60) as r:
            return r.status, r.headers.get("Content-Type"), r.headers.get("Cache-Control"), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type"), e.headers.get("Cache-Control"), e.read().decode()


def _said_length(server, path, length):  # noqa: F811
    """(status, answer) of a JSON POST that says it carries `length` bytes (none are sent: the server answers first)."""
    host, port = server.base.rsplit("//", 1)[1].split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=60)
    try:
        conn.putrequest("POST", path)
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(length))
        conn.endheaders()
        answer = conn.getresponse()
        return answer.status, json.loads(answer.read())
    finally:
        conn.close()


def _going(monkeypatch, action, state):
    """A job in studio_server.jobs that no worker runs (not put in a queue)."""
    monkeypatch.setitem(studio_server.jobs, "busy", {"id": "busy", "label": "x", "action": action, "state": state,
                                                     "created": 0, "items": [], "motions": None, "force": False,
                                                     "done": 0, "total": 0, "message": "", "log": [], "failures": []})


def test_catalogs_are_listed_and_loaded(server, catalogs):  # noqa: F811
    folder, _ = catalogs
    assert server.get("/api/catalogs") == {"current": None, "versions": []}
    master = master_of_fixture()
    status, out = _post(server, "/api/catalogs/load", {"master": master})
    assert status == 202 and set(out) == {"job"}, (status, out)
    job = server.wait(out["job"])
    assert job["state"] == "done", job
    assert job["result"] == {"name": "0.52.5", "diff": None}  # (the first version has none to compare with)
    assert job["action"] == "catalog" and job["label"] == "카탈로그 불러오기: 0.52.5"
    assert job["message"] == "카탈로그 불러오기 완료"
    assert any(line.startswith("에셋 ") for line in job["log"])
    assert "master" not in json.dumps(job, ensure_ascii=False)  # (the master stays out of the job shown to the page)
    listed = server.get("/api/catalogs")
    assert listed["current"] is None  # (loading never switches)
    assert [v["name"] for v in listed["versions"]] == ["0.52.5"]
    assert not (folder / "current").exists()
    assert _post(server, "/api/catalogs/load", {"master": master}) == (200, {"same": "0.52.5"})


def test_a_load_after_another_reports_the_counts_of_its_diff(server, catalogs):  # noqa: F811
    catalog_store.load_master(master_of_fixture())
    catalog_store.set_current("0.52.5")
    master = master_of_fixture()
    master["version"] = "0.53.0"
    del master["slots"]["bditem"]["items"][0]
    status, out = _post(server, "/api/catalogs/load", {"master": master})
    assert status == 202, (status, out)
    job = server.wait(out["job"])
    assert job["state"] == "done", job
    assert job["result"] == {"name": "0.53.0", "diff": {"from": "0.52.5", "added": 0, "removed": 1, "changed": 0,
                                                        "carried": 0, "sameBase": True}}


def test_a_load_job_says_its_step_after_the_assets_without_a_count(catalogs):  # noqa: F811
    """The page shows 「에셋 n/n」 while a job has a total and the job's message when it has none: the step after the
    assets is said with no total (progress(0, 0, text))."""
    catalog_store.load_master(master_of_fixture())
    catalog_store.set_current("0.52.5")
    master = master_of_fixture()
    master["version"] = "0.53.0"
    calls = []
    studio_server.create_inputs["said"] = {"master": master}
    result = studio_server.run_catalog({"id": "said"}, lambda *args: calls.append(args))
    assert result["name"] == "0.53.0"
    assert calls[0][2].startswith("에셋 ") and calls[0][1] > 0  # (the assets: done, total, text)
    assert calls[-1] == (0, 0, "그림을 비교하고 모션 조각을 가져오는 중")


def test_the_carried_count_of_a_load_is_of_items_only(catalogs):  # noqa: F811
    """meta.json lists the base body's fragments among the carried keys; the count the page asks about is of items."""
    folder, _ = catalogs
    (folder / "0.53.0").mkdir(parents=True)
    diff = {"from": "0.52.5", "added": [], "removed": ["hair/hair001"], "changed": [],
            "carried": [catalog_art.BASE_KEY, "top/top001"], "sameBase": True}
    (folder / "0.53.0" / "meta.json").write_text(json.dumps({"diff": diff}))
    assert studio_server.loaded_diff("0.53.0") == {"from": "0.52.5", "added": 0, "removed": 1, "changed": 0,
                                                   "carried": 1, "sameBase": True}
    diff["carried"] = [catalog_art.BASE_KEY]  # (only the base body: no item carried)
    (folder / "0.53.0" / "meta.json").write_text(json.dumps({"diff": diff}))
    assert studio_server.loaded_diff("0.53.0")["carried"] == 0


def test_a_wrong_master_is_refused_before_a_job(server, catalogs):  # noqa: F811
    jobs_before = len(server.get("/api/jobs"))
    for body in ({"master": {"version": "1", "slots": {}}}, {"master": []}, {"nothing": 1}, []):
        status, out = _post(server, "/api/catalogs/load", body)
        assert status == 400 and out["error"], (body, status, out)
    status, out = _said_length(server, "/api/catalogs/load", catalog_store.MAX_MASTER_BYTES + 2000)
    assert status == 400 and "너무 큽니다" in out["error"], (status, out)
    assert len(server.get("/api/jobs")) == jobs_before
    assert catalog_store.versions() == []


def test_a_load_that_fails_says_why_and_leaves_nothing(server, catalogs):  # noqa: F811
    folder, _ = catalogs
    status, out = _post(server, "/api/catalogs/load", {"master": {"version": "9.9", "slots": {"x": "bad"}, "tabs": []}})
    assert status == 202, (status, out)
    job = server.wait(out["job"])
    assert job["state"] == "failed"
    assert job["message"].startswith("실패: 카탈로그를 불러오지 못했습니다: "), job["message"]
    assert catalog_store.versions() == [] and sorted(p.name for p in folder.iterdir()) == []


def test_a_second_load_waits_for_the_first(server, catalogs, monkeypatch):  # noqa: F811
    _going(monkeypatch, "catalog", "running")
    status, out = _post(server, "/api/catalogs/load", {"master": master_of_fixture()})
    assert status == 409 and "이미 카탈로그를 불러오고 있습니다" in out["error"], (status, out)


def test_a_switch_writes_current_and_restarts(server, catalogs):  # noqa: F811
    folder, restarts = catalogs
    catalog_store.load_master(master_of_fixture())
    assert _post(server, "/api/catalogs/switch", {"name": "0.52.5"}) == (200, {"restarting": True})
    assert (folder / "current").read_text().strip() == "0.52.5"
    assert len(restarts) == 1
    assert server.get("/api/catalogs")["current"] == "0.52.5"


def _unset_after(monkeypatch, *names):
    """Each variable put back as it was after the test, whatever the code under test sets."""
    for name in names:
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)


def test_the_switch_takes_the_servers_pin_off_before_it_runs_again(server, catalogs, monkeypatch):  # noqa: F811
    folder, _ = catalogs
    asked = []
    monkeypatch.setattr(studio_server, "restart", lambda *args, **kwargs: asked.append(kwargs))
    catalog_store.load_master(master_of_fixture())
    assert _post(server, "/api/catalogs/switch", {"name": "0.52.5"}) == (200, {"restarting": True})
    assert asked == [{"unpin": True}]


def test_a_switch_from_the_terminal_waits_for_the_servers_restart(server, catalogs, monkeypatch):  # noqa: F811
    """A server pinned to its version as it started (main: catalog_store.pin) goes on with it when a terminal switches
    (catalog_store.py use, fetch_catalog.sh): /api/catalogs names it, its catalog's files are served, it cannot be
    deleted, nor the one current names now (the next start's)."""
    folder, _ = catalogs
    catalog_store.load_master(master_of_fixture())
    catalog_store.load_master({**master_of_fixture(), "version": "0.53.0"})
    for name in ("0.52.5", "0.53.0"):
        (folder / name / "viewer-data.js").write_text(f"window.AVATAR_CATALOG = {{}}; // {name}\n")
    catalog_store.set_current("0.52.5")
    _unset_after(monkeypatch, catalog_store.PINNED)
    assert catalog_store.pin() is True
    catalog_store.set_current("0.53.0")  # (from a terminal, the server running)
    assert server.get("/api/catalogs")["current"] == "0.52.5"
    assert _get_text(server, "/viewer-data.js")[3].strip().endswith("// 0.52.5")
    status, out = _post(server, "/api/catalogs/delete", {"name": "0.52.5"})
    assert status == 400 and "지금 쓰는 카탈로그" in out["error"], (status, out)
    status, out = _post(server, "/api/catalogs/delete", {"name": "0.53.0"})
    assert status == 400 and "다음에 켤 때 쓸 카탈로그" in out["error"], (status, out)
    assert (folder / "0.52.5" / "meta.json").is_file() and (folder / "0.53.0" / "meta.json").is_file()


def test_switch_and_delete_wait_for_jobs(server, catalogs, monkeypatch):  # noqa: F811
    folder, restarts = catalogs
    catalog_store.load_master(master_of_fixture())
    catalog_store.load_master({**master_of_fixture(), "version": "0.53.0"})
    catalog_store.set_current("0.52.5")
    for action, state in (("generate", "queued"), ("checkall", "running"), ("create", "running"), ("plan", "queued")):
        _going(monkeypatch, action, state)
        for path, name in (("/api/catalogs/switch", "0.53.0"), ("/api/catalogs/delete", "0.53.0")):
            status, out = _post(server, path, {"name": name})
            assert status == 409 and out["error"] == "작업이 끝나면 바꿀 수 있습니다", (action, path, status, out)
    assert (folder / "current").read_text().strip() == "0.52.5"
    assert (folder / "0.53.0" / "meta.json").is_file() and restarts == []
    _going(monkeypatch, "generate", "done")  # (a job done holds nothing)
    status, out = _post(server, "/api/catalogs/delete", {"name": "0.53.0"})
    assert status == 200 and [v["name"] for v in out["versions"]] == ["0.52.5"], (status, out)
    assert not (folder / "0.53.0").exists()


def test_names_outside_the_list_are_refused(server, catalogs):  # noqa: F811
    folder, restarts = catalogs
    catalog_store.load_master(master_of_fixture())
    catalog_store.set_current("0.52.5")
    (folder / "outside").mkdir()
    for path, body in (("/api/catalogs/switch", {"name": "../x"}), ("/api/catalogs/switch", {"name": "outside"}),
                       ("/api/catalogs/switch", {"name": "current"}), ("/api/catalogs/switch", {}),
                       ("/api/catalogs/delete", {"name": "nope"}), ("/api/catalogs/delete", {"name": "../outside"}),
                       ("/api/catalogs/delete", {"name": 3})):
        status, out = _post(server, path, body)
        assert status == 400 and out["error"], (path, body, status, out)
    status, out = _post(server, "/api/catalogs/delete", {"name": "0.52.5"})
    assert status == 400 and "지금 쓰는 카탈로그" in out["error"], (status, out)
    assert (folder / "0.52.5" / "meta.json").is_file() and (folder / "outside").is_dir()
    assert (folder / "current").read_text().strip() == "0.52.5" and restarts == []


def test_no_catalog_answers_409_and_an_empty_viewer_data(server, catalogs):  # noqa: F811
    status, out = _post(server, "/api/item-motion/item", {"item": "hair017"})
    assert status == 409 and out == {"error": "카탈로그를 먼저 불러오세요", "noCatalog": True}, (status, out)
    status, out = _post(server, "/api/rig", {"selection": {}})
    assert status == 409 and out["noCatalog"] is True, (status, out)
    status, out = _raw(server, "GET", "/api/manifest")
    assert status == 409 and out["noCatalog"] is True, (status, out)
    status, kind, cache, text = _get_text(server, "/viewer-data.js")
    assert status == 200 and "javascript" in kind and cache == "no-store"
    assert text.strip() == "window.AVATAR_CATALOG = null; window.AVATAR_FILES = {}; window.AVATAR_THUMBS = {};"
    assert _get_text(server, "/assets/base/body.7c1edc1c.svg")[0] == 404
    assert server.get("/api/catalogs") == {"current": None, "versions": []}


def test_the_catalog_endpoints_refuse_other_sites(server, catalogs):  # noqa: F811
    folder, restarts = catalogs
    for path in POSTS:
        body = {"master": master_of_fixture()} if path.endswith("load") else {"name": "0.52.5"}
        status, out = _post(server, path, body, {"Origin": "http://evil.example"})
        assert status == 403 and "다른 사이트" in out["error"], (path, status, out)
        status, out = _raw(server, "POST", path, json.dumps(body).encode(), {"Content-Type": "text/plain"})
        assert status == 415, (path, status, out)
    assert not folder.exists() and restarts == []


def test_main_moves_the_old_work_then_runs_itself_again(monkeypatch):
    """main(): an earlier studio server on the port stopped first (it may still be writing its work or loading), then
    what a cut-off load left is cleared and the old layout moved before the port is taken; after a move it runs itself
    again (restart with no server) so every module's paths are read anew."""
    calls = []
    monkeypatch.setattr(studio_server.sys, "argv", ["studio_server.py", "--port", "8799"])
    monkeypatch.setattr(studio_server, "stop_earlier", lambda port: calls.append(("stop", port)))
    monkeypatch.setattr(catalog_store, "clear_incoming", lambda: calls.append("clear") or 0)
    monkeypatch.setattr(catalog_store, "migrate_legacy", lambda: calls.append("migrate") or "0.52.5")
    monkeypatch.setattr(studio_server, "restart", lambda *args: calls.append(("restart", args)))
    monkeypatch.setattr(studio_server, "bind", lambda *args, **kwargs: calls.append("bind"))
    studio_server.main()
    assert calls == [("stop", 8799), "clear", "migrate", ("restart", ())]


class _Bound(Exception):
    """main got to taking the port (bind stubbed: no server, no workers started)."""


def _main_recorded(monkeypatch, calls):
    monkeypatch.setattr(studio_server.sys, "argv", ["studio_server.py", "--port", "8799"])
    monkeypatch.setattr(studio_server, "stop_earlier", lambda port: calls.append("stop"))
    monkeypatch.setattr(catalog_store, "clear_incoming", lambda: calls.append("clear") or 0)
    monkeypatch.setattr(catalog_store, "migrate_legacy", lambda: calls.append("migrate") or None)
    monkeypatch.setattr(studio_server, "restart", lambda *args, **kwargs: calls.append(("restart", args, kwargs)))

    def bind(*args, **kwargs):
        calls.append("bind")
        raise _Bound()

    monkeypatch.setattr(studio_server, "bind", bind)


@pytest.mark.parametrize("loaded", [True, False])
def test_main_pins_the_version_in_use_then_runs_itself_again(monkeypatch, tmp_path, loaded):
    """main(): after the move, the version in use (or none) pinned for the server's life (catalog_store.pin) and the
    server run again (restart, the pin kept) so every module's paths and every job read that one; run again, pinned
    already, it takes the port."""
    folder = tmp_path / "catalogs"
    monkeypatch.delenv("AVATAR_CATALOG_DIR", raising=False)
    monkeypatch.setenv("AVATAR_CATALOGS_DIR", str(folder))
    _unset_after(monkeypatch, catalog_store.PINNED)
    if loaded:
        (folder / "0.53.0").mkdir(parents=True)
        (folder / "0.53.0" / "meta.json").write_text("{}")
        catalog_store.set_current("0.53.0")
    calls = []
    _main_recorded(monkeypatch, calls)
    studio_server.main()
    assert calls == ["stop", "clear", "migrate", ("restart", (), {})]
    assert studio_server.os.environ[catalog_store.PINNED] == "1"
    assert studio_server.os.environ.get("AVATAR_CATALOG_DIR") == (str(folder / "0.53.0") if loaded else None)
    calls.clear()
    with pytest.raises(_Bound):
        studio_server.main()
    assert calls == ["stop", "clear", "migrate", "bind"]


def test_main_keeps_a_catalog_folder_given(monkeypatch, tmp_path):
    """An AVATAR_CATALOG_DIR given (the tests, a studio on one folder) is used as it is: no pin, no run again."""
    _unset_after(monkeypatch, catalog_store.PINNED)
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(tmp_path))
    calls = []
    _main_recorded(monkeypatch, calls)
    with pytest.raises(_Bound):
        studio_server.main()
    assert calls == ["stop", "clear", "migrate", "bind"]
    assert catalog_store.PINNED not in studio_server.os.environ


def test_an_earlier_studio_server_is_stopped_and_another_program_left_alone(monkeypatch):
    killed, held = [], [[41]]
    monkeypatch.setattr(studio_server, "listeners", lambda port: held[0])
    monkeypatch.setattr(studio_server.os, "kill", lambda pid, sig: (killed.append(pid), held.__setitem__(0, [])))
    monkeypatch.setattr(studio_server, "is_studio_server", lambda pid: True)
    studio_server.stop_earlier(8799)
    assert killed == [41]
    studio_server.stop_earlier(8799)  # (none there: nothing to stop)
    assert killed == [41]
    held[0] = [42]
    monkeypatch.setattr(studio_server, "is_studio_server", lambda pid: False)
    with pytest.raises(SystemExit, match="port 8799 is in use by another program"):
        studio_server.stop_earlier(8799)
    assert killed == [41]


def test_a_restart_stops_the_server_then_runs_itself_again(monkeypatch):
    """restart(server): from a thread (the answer goes first), the server stopped and its port let go, then the same
    python with the same arguments; restart() with no server: at once."""
    calls = []

    class Server:
        def shutdown(self):
            calls.append("shutdown")

        def server_close(self):
            calls.append("close")

    monkeypatch.setattr(studio_server, "RESTART_DELAY", 0)
    monkeypatch.setattr(studio_server.sys, "argv", ["tools/studio_server.py", "--port", "9000"])
    monkeypatch.setattr(studio_server.os, "execv", lambda path, args: calls.append(("execv", path, args)))
    python = studio_server.sys.executable
    run = ("execv", python, [python, "tools/studio_server.py", "--port", "9000"])
    studio_server.restart(Server())
    deadline = time.time() + 10
    while len(calls) < 3 and time.time() < deadline:
        time.sleep(0.01)
    assert calls == ["shutdown", "close", run]
    calls.clear()
    studio_server.restart()
    assert calls == [run]


def test_a_restart_for_a_switch_takes_the_pin_off_first(monkeypatch, tmp_path):
    """restart(unpin=True) (the switch): the server's own pin (AVATAR_CATALOG_DIR with AVATAR_CATALOG_PINNED) is off as
    it runs itself again, which then pins the version current names; restart() (main, after pinning) keeps it; an
    AVATAR_CATALOG_DIR given from outside (no PINNED) is kept either way."""
    seen = []
    monkeypatch.setattr(studio_server.os, "execv", lambda path, args: seen.append(
        (studio_server.os.environ.get("AVATAR_CATALOG_DIR"), studio_server.os.environ.get(catalog_store.PINNED))))
    pinned = str(tmp_path / "0.52.5")
    monkeypatch.setenv("AVATAR_CATALOG_DIR", pinned)
    monkeypatch.setenv(catalog_store.PINNED, "1")
    studio_server.restart()
    studio_server.restart(unpin=True)
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(tmp_path / "given"))
    studio_server.restart(unpin=True)
    assert seen == [(pinned, "1"), (None, None), (str(tmp_path / "given"), None)]


def test_a_restart_asked_by_a_request_outlives_the_server(monkeypatch):
    """The switch's request is answered on a daemon thread (the server's handlers): the restart's thread is not one
    (it would take that from the thread starting it), or the process ends as serve_forever returns, before it runs
    itself again: the switch then stopped the studio."""
    import threading
    real, started = threading.Thread, []
    monkeypatch.setattr(studio_server.threading, "Thread",
                        lambda *args, **kwargs: started.append(real(*args, **kwargs)) or started[-1])
    monkeypatch.setattr(studio_server, "RESTART_DELAY", 0)
    monkeypatch.setattr(studio_server.os, "execv", lambda path, args: None)

    class Server:
        def shutdown(self):
            pass

        def server_close(self):
            pass

    handler = real(target=studio_server.restart, args=(Server(),), daemon=True)
    handler.start()
    handler.join(10)
    assert len(started) == 1 and started[0].daemon is False
    started[0].join(10)


# ---- this Mac's work of before versions, moved once ----

@pytest.fixture
def legacy(tmp_path, monkeypatch):
    """A repository of the test's own: ROOT, SEED and FIXTURE in tmp, catalogs/ under it."""
    root = tmp_path / "repo"
    fixture = root / "tests" / "fixtures" / "catalog"
    (fixture / "assets" / "base").mkdir(parents=True)
    master = {"version": "0.52.5", "slots": {"hair": {"items": [{"id": "a"}, {"id": "b"}]}, "top": {"items": []}},
              "tabs": []}
    (fixture / "catalog.json").write_text(json.dumps(master))
    (fixture / "viewer-data.js").write_text("window.AVATAR_CATALOG = {};")
    (fixture / "assets" / "base" / "body.svg").write_text("<svg/>")
    seed = root / "catalog"
    seed.mkdir()
    (seed / "accessory_parts.json").write_text('{"item": 1}')
    (seed / "hair_motion.json").write_text('{"hair": 2}')
    monkeypatch.setattr(catalog_store, "ROOT", root)
    monkeypatch.setattr(catalog_store, "SEED", seed)
    monkeypatch.setattr(catalog_store, "FIXTURE", fixture)
    monkeypatch.delenv("AVATAR_CATALOG_DIR", raising=False)
    monkeypatch.delenv("AVATAR_CATALOGS_DIR", raising=False)
    return root, master


def test_the_fixture_constant_is_the_tests_catalog():
    assert catalog_store.FIXTURE == catalog_store.ROOT / "tests" / "fixtures" / "catalog"


def test_legacy_work_moves_once(legacy):
    root, master = legacy
    (root / "catalog" / "rigged").mkdir()
    (root / "catalog" / "rigged" / "x").write_text("rigged")
    (root / "build" / "check_runs").mkdir(parents=True)
    (root / "build" / "check_runs" / "r").write_text("run")
    (root / "check_kept" / "k").mkdir(parents=True)
    assert catalog_store.migrate_legacy() == "0.52.5"
    version = root / "catalogs" / "0.52.5"
    assert (version / "rigged" / "x").read_text() == "rigged"
    assert (version / "check_runs" / "r").read_text() == "run"
    assert (version / "check_kept" / "k").is_dir()
    assert not (version / "check_cache").exists() and not (version / "check_store").exists()  # (none to move)
    assert not (root / "catalog" / "rigged").exists() and not (root / "build" / "check_runs").exists()
    assert not (root / "check_kept").exists()
    assert (version / "catalog.json").read_text() == json.dumps(master)
    assert (version / "assets" / "base" / "body.svg").is_file() and (version / "viewer-data.js").is_file()
    assert (version / "accessory_parts.json").read_text() == '{"item": 1}'
    assert (version / "hair_motion.json").read_text() == '{"hair": 2}'
    meta = json.loads((version / "meta.json").read_text())
    assert (meta["version"], meta["name"], meta["from"], meta["items"], meta["slots"]) == ("0.52.5", "0.52.5", None, 2, 2)
    assert meta["legacy"] is True
    assert meta["sourceSha"] == catalog_store.source_sha(master) and isinstance(meta["loadedAt"], float)
    assert (root / "catalogs" / "current").read_text().strip() == "0.52.5"
    assert catalog_store.active_name() == "0.52.5"
    assert catalog_store.migrate_legacy() is None
    assert sorted(p.name for p in (root / "catalogs").iterdir()) == ["0.52.5", "current"]


def test_nothing_moves_without_old_work_or_with_a_catalog_given(legacy, monkeypatch):
    root, _ = legacy
    assert catalog_store.migrate_legacy() is None  # (no catalog/rigged: nothing of before)
    assert not (root / "catalogs").exists()
    (root / "catalog" / "rigged").mkdir()
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(root / "elsewhere"))
    assert catalog_store.migrate_legacy() is None  # (a catalog given: the tests, a tool run on one catalog)
    monkeypatch.delenv("AVATAR_CATALOG_DIR")
    (root / "catalogs" / "0.53.0").mkdir(parents=True)
    (root / "catalogs" / "0.53.0" / "meta.json").write_text("{}")
    assert catalog_store.migrate_legacy() is None  # (a version loaded already)
    assert (root / "catalog" / "rigged").is_dir() and not (root / "catalogs" / "0.52.5").exists()


def test_nothing_moves_with_a_catalogs_folder_given(legacy, monkeypatch):
    """AVATAR_CATALOGS_DIR (the tests: a studio server started on a catalogs folder of their own) never takes this
    checkout's work into that folder."""
    root, _ = legacy
    (root / "catalog" / "rigged").mkdir()
    (root / "catalog" / "rigged" / "x").write_text("rigged")
    monkeypatch.setenv("AVATAR_CATALOGS_DIR", str(root / "elsewhere"))
    assert catalog_store.migrate_legacy() is None
    assert (root / "catalog" / "rigged" / "x").is_file() and not (root / "elsewhere").exists()


def test_a_move_that_failed_is_taken_up_on_the_next_call(legacy, monkeypatch):
    """The version is in use as soon as it is made: a move failing midway (a permission, a clash) leaves a catalog to
    work on, and the next call moves what is left."""
    root, _ = legacy
    (root / "catalog" / "rigged").mkdir()
    (root / "catalog" / "rigged" / "x").write_text("rigged")
    (root / "build" / "check_runs").mkdir(parents=True)
    (root / "build" / "check_runs" / "r").write_text("run")
    (root / "check_kept" / "k").mkdir(parents=True)
    real, seen = catalog_store.shutil.move, []

    def failing_second(source, dest):
        seen.append(source)
        if len(seen) == 2:
            raise PermissionError(f"cannot move {source}")
        return real(source, dest)

    monkeypatch.setattr(catalog_store.shutil, "move", failing_second)
    with pytest.raises(PermissionError):
        catalog_store.migrate_legacy()
    version = root / "catalogs" / "0.52.5"
    assert (root / "catalogs" / "current").read_text().strip() == "0.52.5"
    assert catalog_store.active_name() == "0.52.5"
    assert (version / "rigged" / "x").is_file()
    assert (root / "build" / "check_runs" / "r").is_file() and (root / "check_kept" / "k").is_dir()

    monkeypatch.setattr(catalog_store.shutil, "move", real)
    assert catalog_store.migrate_legacy() == "0.52.5"
    assert (version / "check_runs" / "r").read_text() == "run" and (version / "check_kept" / "k").is_dir()
    assert not (root / "build" / "check_runs").exists() and not (root / "check_kept").exists()
    assert catalog_store.migrate_legacy() is None


def test_a_work_whose_place_is_taken_is_left_where_it_was(legacy, capsys):
    root, _ = legacy
    (root / "catalog" / "rigged").mkdir()
    (root / "catalog" / "rigged" / "x").write_text("rigged")
    assert catalog_store.migrate_legacy() == "0.52.5"
    version = root / "catalogs" / "0.52.5"
    (root / "catalog" / "rigged").mkdir()  # (the old place again, and another place filled)
    (root / "catalog" / "rigged" / "y").write_text("new")
    (root / "check_kept").mkdir()
    (root / "check_kept" / "k").write_text("kept")
    capsys.readouterr()
    assert catalog_store.migrate_legacy() == "0.52.5"  # (check_kept moved; rigged left)
    assert (version / "rigged" / "x").read_text() == "rigged" and not (version / "rigged" / "y").exists()
    assert (root / "catalog" / "rigged" / "y").read_text() == "new"
    assert (version / "check_kept" / "k").read_text() == "kept"
    err = capsys.readouterr().err
    assert str(root / "catalog" / "rigged") in err and str(version / "rigged") in err
    assert catalog_store.migrate_legacy() is None  # (nothing more to move: no restart over and over)
    assert (root / "catalog" / "rigged" / "y").is_file()


def test_a_first_catalog_loaded_as_0_52_5_is_not_taken_for_the_moved_one(legacy):
    """A master 0.52.5 loaded first is from null too, but has no "legacy": old work is not moved into it."""
    root, _ = legacy
    folder = root / "catalogs" / "0.52.5"
    folder.mkdir(parents=True)
    (folder / "meta.json").write_text(json.dumps({"version": "0.52.5", "from": None}))
    (root / "build" / "check_runs").mkdir(parents=True)
    (root / "catalog" / "rigged").mkdir()
    assert catalog_store.migrate_legacy() is None
    assert (root / "build" / "check_runs").is_dir() and not (folder / "check_runs").exists()
