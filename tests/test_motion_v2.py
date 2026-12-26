"""파츠 v2 motions made by words (pipeline/motion_v2.py): the answer held to the rig, kept apart from v1's, and the page's
way through it (the fake connection: no AI)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "pipeline")]
import motion_v2  # noqa: E402
import user_motions  # noqa: E402
from test_motion_create_server import _raw, server  # noqa: E402,F401  (the studio in this process, MOTION_AI=fake)


def raw(tracks, **more):
    return {"label": "시험", "about": "", "cannot": "", "frames": 60, "face": "", "over": "", **more,
            "tracks": [{"channel": c, "keys": [{"f": f, "v": v} for f, v in keys]} for c, keys in tracks.items()]}


def test_an_answer_is_held_to_what_the_rig_can_show():
    got, fixes = motion_v2.clean_motion(raw({"elbowR": [(5, 900), (6, -900), (70, 40)], "head": [(0, 5), (60, 5)]}, face="tired"))
    assert got["frames"] == 90 and any("90프레임" in f for f in fixes)  # (as long as its face)
    for channel, keys in got["tracks"].items():
        lo, hi, most, _ = motion_v2.CHANNELS[channel]
        assert keys[0] == [0, 0] and keys[-1] == [90, 0] and all(lo <= v <= hi for _, v in keys)
        assert all(abs(b[1] - a[1]) <= most * (b[0] - a[0]) + 0.01 for a, b in zip(keys, keys[1:])), (channel, keys)
    assert sum("elbowR" in f for f in fixes) == 2, fixes  # (the range, the speed)
    assert motion_v2.clean_motion(got) == (got, [])  # (what is kept reads back the same)


@pytest.mark.parametrize("bad", [
    None, [], {"frames": "60"}, raw({}), raw({"wing": [(0, 1)]}), raw({"head": [(3, 5)]}, face="../x"),
    raw({"head": [(3, float("nan"))]}), raw({"head": [(f, f % 9) for f in range(60)] * 2 + [(f, 1) for f in range(100, 200)]}, frames=240),
    {**raw({}), "tracks": {"head": "x"}}])
def test_what_is_no_motion_is_refused(bad):
    with pytest.raises(ValueError):
        motion_v2.clean_motion(bad)


def test_the_examples_and_the_faces_are_the_rigs_own():
    page = json.loads((ROOT / "catalog" / "motion_layers.json").read_text())["motions"]
    assert set(motion_v2.faces()) == set(page) and "wave" in page
    text = motion_v2.system_text()
    assert all(f"- {c}:" in text for c in motion_v2.CHANNELS) and motion_v2.POSES in text


def test_a_motion_is_made_changed_saved_and_kept_apart(server, tmp_path):  # noqa: F811
    assert server.get("/api/motion-v2") == []
    server.post("/api/motion-v2/create", {"request": " "}, expect=400)
    server.post("/api/motion-v2/create", {"request": "더 크게", "previous": {"frames": 60, "tracks": {"wing": []}}}, expect=400)
    first = server.wait(server.post("/api/motion-v2/create", {"request": "손 흔들어 줘"}, expect=202)["id"])["result"]
    again = server.wait(server.post("/api/motion-v2/create", {"request": "덜", "previous": first["motion"]}, expect=202)["id"])["result"]
    assert max(v for _, v in first["motion"]["tracks"]["elbowR"]) > max(v for _, v in again["motion"]["tracks"]["elbowR"])
    server.post("/api/motion-v2/save", {"motion": first["motion"], "label": " "}, expect=400)
    kept = server.post("/api/motion-v2/save", {"motion": first["motion"], "label": "인사", "request": "손 흔들어 줘"})
    (listed,) = server.get("/api/motion-v2")
    assert listed == kept and motion_v2.NAME.fullmatch(kept["name"]) and kept["label"] == "인사"
    assert (tmp_path / "user_motions" / "v2" / f"{kept['name']}.json").is_file()
    assert not user_motions.load_all()  # (v1's list has none of it)
    (tmp_path / "user_motions" / "v2" / "m2_00000000.json").write_text("{")  # (one that cannot be read: skipped)
    assert server.get("/api/motion-v2") == [kept]


def test_a_kept_motion_is_saved_over_trashed_and_put_back(server):  # noqa: F811
    motion = motion_v2.clean_motion(motion_v2.fake_motion("", None))[0]
    post = lambda body, **k: server.post("/api/motion-v2/trash", body, **k)  # noqa: E731
    one = server.post("/api/motion-v2/save", {"motion": motion, "label": "하나", "request": ""})
    two = server.post("/api/motion-v2/save", {"motion": {**motion, "frames": 80}, "label": "둘", "request": "길게", "name": one["name"]})
    assert two["name"] == one["name"] and two["created"] == one["created"] and server.get("/api/motion-v2") == [two]
    (old,) = server.get("/api/motion-v2/trash")
    assert old["label"] == "하나"  # (what was saved over is not lost)
    got = post({"do": "restore", "id": old["id"]})
    assert sorted(m["label"] for m in got["motions"]) == ["둘", "하나"] and len({m["name"] for m in got["motions"]}) == 2 and got["trash"] == []
    got = post({"do": "trash", "name": two["name"]})
    assert [m["label"] for m in got["motions"]] == ["하나"] and [t["label"] for t in got["trash"]] == ["둘"]
    assert two in post({"do": "restore", "id": got["trash"][0]["id"]})["motions"]  # (its own name again)
    gone = post({"do": "trash", "name": two["name"]})["trash"][0]["id"]
    assert post({"do": "purge", "id": gone})["trash"] == []
    for bad in ({"do": "purge", "id": gone}, {"do": "trash", "name": "../m2_00000000"}, {"do": "restore", "id": "../x"}, {"do": "trash", "name": "wave"}, {"do": "x"}, []):
        post(bad, expect=400)
    server.post("/api/motion-v2/save", {"motion": motion, "label": "셋", "request": "", "name": "m2_00000000"}, expect=400)


def test_the_page_makes_plays_and_saves_one(server):  # noqa: F811
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_motion_v2.js"), f"{server.base}/rig_test/index.html?view=motions"],
                          capture_output=True, text=True, cwd=ROOT, timeout=120)
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    assert got["errors"] == [], got
    assert got["draft"] == {"playing": "draft", "group": False, "face": "smile", "kept": True, "again": True}, got
    assert got["reloaded"]["about"] and got["reloaded"]["playing"] == "draft", got  # (not lost with the page: it was paid for)
    assert got["saved"]["first"] == "<b>인사</b>" and got["saved"]["group"] == "내가 만든 모션" and not got["saved"]["kept"], got
    assert got["saved"]["bold"] == 0 and got["saved"]["playing"].startswith("m2_"), got  # (the name shown as text)
    assert got["feet"] == [246, 258] and got["rest"] is True, got
    assert got["worn"] == [[k, True, True, 0, True] for k in ("squat", "jump_squat", "lunge", "disco", "dance_combo", "hi_step", "knee_dance")], got
    assert got["face"] == [30, 60], got  # (a 60-frame face over 120 frames: as long as the motion)
    assert got["code"] == [True, True] and got["edit"] == {"title": "「<b>인사</b>」 고치기", "save": "덮어쓰기", "name": "<b>인사</b>"}, got
    assert got["over"] == {"cards": 1, "trash": "휴지통 1", "less": True}, got
    assert got["binned"] == {"cards": 0, "trash": "휴지통 2", "playing": "st_idle"} and got["back"] == {"cards": 1, "trash": "휴지통 1"}, got
    assert got["after"] == 1, got  # (there again once the page is opened anew)
    assert got["elbows"] == [], "an elbow turns over 50 degrees in one frame"
    assert got["sways"] == [True], "a swaying figure's feet leave the floor"
