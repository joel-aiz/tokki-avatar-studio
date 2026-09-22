import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import catalog_rig
import studio_server

ROOT = Path(__file__).resolve().parent.parent


def test_store_info_cli_matches_in_process_store_info():
    """pipeline/catalog_rig.py --store-info prints exactly what store_info() returns in-process
    (a JSON round trip), with no --set/--items/--reference required."""
    proc = subprocess.run([sys.executable, str(ROOT / "pipeline" / "catalog_rig.py"), "--store-info"],
                          cwd=ROOT, capture_output=True, text=True, check=True)
    from_cli = json.loads(proc.stdout)
    assert from_cli == json.loads(json.dumps(catalog_rig.store_info()))


def test_get_store_info_caches_until_pipeline_mtime_changes():
    """The server's helper only re-runs the subprocess when the pipeline's mtime changes,
    so a plain /api/manifest poll does not re-run the pipeline each time."""
    studio_server._store_info_cache["mtime"] = None
    studio_server._store_info_cache["data"] = None
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"format": 4, "motions": {}}), stderr="")

    mtimes = iter([1.0, 1.0, 2.0])
    fake_mtime = lambda: next(mtimes)  # noqa: E731

    info1 = studio_server.get_store_info(run=fake_run, mtime_fn=fake_mtime)
    info2 = studio_server.get_store_info(run=fake_run, mtime_fn=fake_mtime)
    assert info1 == info2 == {"format": 4, "motions": {}}
    assert len(calls) == 1  # same mtime both times: the subprocess ran once

    info3 = studio_server.get_store_info(run=fake_run, mtime_fn=fake_mtime)
    assert info3 == {"format": 4, "motions": {}}
    assert len(calls) == 2  # mtime moved on: a rerun


def test_get_store_info_propagates_subprocess_failure():
    studio_server._store_info_cache["mtime"] = None
    studio_server._store_info_cache["data"] = None

    def failing_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom\ntraceback\nValueError: boom")

    try:
        studio_server.get_store_info(run=failing_run, mtime_fn=lambda: 1.0)
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "boom" in str(e)


def test_sets_are_one_file_each_in_the_sets_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_server, "SETS_DIR", tmp_path / "sets")
    assert studio_server.list_sets() == []
    a = {"id": "a1", "name": "첫 세트", "createdAt": 2, "catalogVersion": "0.52.5",
         "selection": {"hair": "hair001", "spitem": None}}
    assert studio_server.save_set("a1", a) == a
    studio_server.save_set("b2", {**a, "id": "b2", "name": "둘째", "createdAt": 1})
    assert json.loads((tmp_path / "sets" / "a1.json").read_text()) == a
    assert [s["id"] for s in studio_server.list_sets()] == ["b2", "a1"]  # oldest first
    studio_server.save_set("a1", {**a, "name": "이름 바꿈"})
    assert studio_server.list_sets()[1]["name"] == "이름 바꿈"
    assert studio_server.delete_set("a1") is True and studio_server.delete_set("a1") is False
    assert [s["id"] for s in studio_server.list_sets()] == ["b2"]


def test_sets_reject_bad_ids_and_selections(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_server, "SETS_DIR", tmp_path / "sets")
    good = {"name": "x", "createdAt": 1, "selection": {"hair": "hair001"}}
    for bad_id in ("../evil", "a/b", "", "x" * 65):
        try:
            studio_server.save_set(bad_id, good)
            assert False, bad_id
        except ValueError:
            pass
    for bad in ({"selection": ["hair001"]}, {"selection": {"hair": 3}}, "not an object"):
        try:
            studio_server.save_set("ok", bad)
            assert False, bad
        except ValueError:
            pass
    assert not (tmp_path / "sets").exists() or not list((tmp_path / "sets").iterdir())
    # a broken file on disk is skipped, not fatal
    (tmp_path / "sets").mkdir(exist_ok=True)
    (tmp_path / "sets" / "broken.json").write_text("{nope")
    assert studio_server.list_sets() == []



def test_motion_type_api_validates_and_writes(tmp_path, monkeypatch):
    import motion_types
    path = tmp_path / "motion_types.json"
    monkeypatch.setattr(motion_types, "MOTION_TYPES", path)
    info = studio_server.motion_types_info()
    assert info["types"] == {"human": "사람", "tub": "통형", "animal": "동물형"} and info["default"] == "tub"
    assert studio_server.save_motion_type("spitem003", {"type": "animal"})[0] == 200
    assert motion_types.load(path) == {"spitem003": "animal"}
    assert studio_server.save_motion_type("spitem003", {"type": "human"})[0] == 400
    assert studio_server.save_motion_type("hair001", {"type": "tub"})[0] == 404
    assert studio_server.save_motion_type("spitem001", "tub")[0] == 400
    assert studio_server.motion_types_info()["assigned"] == {"spitem003": "animal"}
