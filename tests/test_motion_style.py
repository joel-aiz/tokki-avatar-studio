import json
from pathlib import Path

import catalog_rig
import motion_edit
import motion_style
import motions
from rig_model import LINEAR, BoneMotion, Motion, Track

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "catalog" / "motion_create_examples.json"


def test_the_existing_motions_raise_no_warning():
    ranges = motion_style.style_ranges()
    for make in motions.ALL:
        assert motion_style.style_warnings(make(), ranges) == [], make.__name__


def test_a_jump_and_an_oversized_turn_are_warned():
    r = motion_style.style_ranges()
    on, off = r["in"] - 1, r["out"] - 1  # one frame quicker in and out than the quickest motion there is
    assert on > 0 and off > 0, "an existing motion with no frames in or out: drop the 들어감/돌아옴 part of this test"
    m = Motion("u_jumpy", 30, 60, face_span=(on, 60 - off))
    m.morphs["mouth"] = {"smile": Track([(0, 0), (30, 0), (31, 1), (60, 0)], [LINEAR] * 3)}
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (30, 80), (60, 0)]))
    w = " ".join(motion_style.style_warnings(m))
    assert "급변" in w and "head" in w and "들어감" in w and "돌아옴" in w


def test_an_oversized_move_is_warned_by_its_bone():
    r = motion_style.style_ranges()
    m = Motion("u_far", 30, 60, face_span=(r["in"], 60 - r["out"]))
    m.bones["root"] = BoneMotion(translate=Track([(0, [0, 0]), (30, [0, r["move"]["root"] * 2]), (60, [0, 0])]))
    w = motion_style.style_warnings(m)
    assert len(w) == 1 and "root" in w[0], w


def test_a_motion_inside_the_style_is_not_warned():
    r = motion_style.style_ranges()
    m = Motion("u_calm", 30, 60, face_span=(r["in"], 60 - r["out"]))
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (30, r["turn"]["head"]), (60, 0)]))
    m.morphs["mouth"] = {"smile": Track([(0, 0), (30, 1), (60, 0)])}  # (a slow smile: 1/30 a frame)
    assert motion_style.style_warnings(m, r) == []


def test_a_bone_shares_its_range_with_its_other_side():  # a left hand under the chin turns as far as the right one
    r = motion_style.style_ranges()
    assert r["turn"]["forearm_L"] == r["turn"]["forearm_R"]
    m = Motion("u_left", 30, 60, face_span=(r["in"], 60 - r["out"]))
    m.bones["forearm_L"] = BoneMotion(rotate=Track([(0, 0), (30, r["turn"]["forearm_R"]), (60, 0)]))
    assert motion_style.style_warnings(m, r) == []


def test_the_eyes_swapping_to_arcs_is_no_jump():  # eye_smile past half: the face rules switch the eyes in one frame
    edit, _ = motion_edit.clean_edit({"frames": 90, "face_span": [10, 82], "keys": [
        {"frame": 10, "pose": {}}, {"frame": 40, "pose": {"eye_smile": 0.8}}, {"frame": 70, "pose": {"eye_smile": 0.8}},
        {"frame": 82, "pose": {}}]}, None)
    assert motion_style.style_warnings(motion_edit.build(edit, None, "u_arcs")) == []


def test_the_ranges_are_computed_once():
    assert motion_style.style_ranges() is motion_style.style_ranges()


def test_the_examples_raise_no_warning():  # they are the AI's few-shot examples: they must sit inside the style
    for ex in json.loads(EXAMPLES.read_text())["examples"]:
        base = catalog_rig.all_motions()[ex["base"]] if ex.get("base") else None
        edit, _ = motion_edit.clean_edit(ex["edit"], base)
        m = motion_edit.build(edit, base, "u_" + ex["id"])
        assert motion_style.style_warnings(m) == [], ex["id"]
