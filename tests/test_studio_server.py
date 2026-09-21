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
