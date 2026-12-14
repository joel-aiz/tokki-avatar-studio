"""The joints' ranges live in catalog/joint_rules.json: read as joint_rules is imported, set from the 리깅 tab's 각도 룰
(POST api/joint-rules: checked, written, the server run again)."""
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "tools")]
import joint_rules  # noqa: E402


def test_the_file_holds_the_rules_the_module_reads():
    elbow, out, inward, knee = joint_rules._read()
    assert elbow == joint_rules.ELBOW and (out, inward, knee) == (joint_rules.HIP_OUT, joint_rules.HIP_IN, joint_rules.KNEE)
    assert joint_rules.editable() == {"foldL": 160, "raiseL": 150, "raiseR": 150, "foldR": 160, "hipOut": 20, "hipIn": 10,
                                      "knee": 30}


def test_rules_out_of_range_or_missing_are_refused():
    good = {k: int(v) for k, v in joint_rules.editable().items()}
    assert joint_rules.clean_rules(good) == good
    for bad in ({**good, "knee": 91}, {**good, "hipIn": -1}, {**good, "foldL": 10.5}, {**good, "knee": True},
                {**good, "knee": "30"}, {k: v for k, v in good.items() if k != "knee"}, {**good, "shoulder": 3}, []):
        with pytest.raises(ValueError):
            joint_rules.clean_rules(bad)


def test_saving_writes_the_rules_and_keeps_the_note(tmp_path):
    path = tmp_path / "joint_rules.json"
    shutil.copy(joint_rules.RULES_FILE, path)
    rules = {**{k: int(v) for k, v in joint_rules.editable().items()}, "foldR": 100, "knee": 25}
    joint_rules.save_rules(rules, path)
    data = json.loads(path.read_text())
    assert data["about"].startswith("How far") and data["elbow"]["R"] == [-150.0, 100.0] and data["knee"] == 25.0
    elbow, _, _, knee = joint_rules._read(path)
    assert elbow["R"] == (-150.0, 100.0) and elbow["L"] == joint_rules.ELBOW["L"] and knee == 25.0
    assert not list(tmp_path.glob("*.tmp"))


def test_the_engine_references_name_the_rules_file():
    import engine_bundle
    assert "catalog/joint_rules.json" in engine_bundle.SOURCES_BESIDE


def _post(base, path, body):
    import urllib.error
    import urllib.request
    req = urllib.request.Request(base + path, json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Origin": base})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _get(base, path):
    import urllib.request
    with urllib.request.urlopen(base + path, timeout=5) as r:
        return json.loads(r.read())


def test_the_endpoint_checks_saves_and_the_server_reads_them_again(tmp_path):
    import time
    import studio_server
    from test_viewer import run_server
    assert "/api/joint-rules" in studio_server.MOTION_POSTS and "/api/joint-rules" in studio_server.APP_LEFT_OUT
    path = tmp_path / "joint_rules.json"
    shutil.copy(joint_rules.RULES_FILE, path)
    for url in run_server(tmp_path / "rigged", {"AVATAR_JOINT_RULES": str(path)}):
        base = url.rsplit("/", 1)[0]
        assert _post(base, "/api/joint-rules", {"knee": 300})[0] == 400
        assert json.loads(path.read_text()) == json.loads(joint_rules.RULES_FILE.read_text())  # (nothing written)
        rules = {**{k: int(v) for k, v in joint_rules.editable().items()}, "knee": 25, "foldR": 100}
        status, answer = _post(base, "/api/joint-rules", rules)
        assert status == 200 and answer["restarting"] and answer["rules"] == rules, answer
        assert json.loads(path.read_text())["knee"] == 25.0
        deadline, joints = time.time() + 30, None
        while time.time() < deadline:  # (the server runs itself again and reads the file anew)
            time.sleep(0.3)
            try:
                joints = _get(base, "/api/rig/options")["joints"]
            except OSError:
                continue
            if joints["knee"]["L"][1] == 25.0:
                break
        assert joints["knee"]["L"][1] == 25.0 and joints["elbow"]["R"][1] == 100.0, joints
        break
