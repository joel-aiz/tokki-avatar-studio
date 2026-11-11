import json
from pathlib import Path

import catalog_rig
import motion_edit
import motion_style
import motions
import rig_pose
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


def _calm(r, name="u_probe"):  # a motion with its face in and out as slowly as the slowest motion's, nothing else
    return Motion(name, 30, 60, face_span=(r["in"], 60 - r["out"]))


def test_a_bone_that_snaps_in_one_frame_is_warned_though_it_goes_no_further_than_the_motions_do():
    r = motion_style.style_ranges()
    for bone, deg in (("forearm_R", 150), ("head", 7)):  # (within the most each turns in any motion: 160, 7)
        assert deg <= r["turn"][bone]
        m = _calm(r)
        m.bones[bone] = BoneMotion(rotate=Track([(0, 0), (30, 0), (31, deg), (60, 0)], [LINEAR] * 3))
        w = motion_style.style_warnings(m, r)
        assert len(w) == 1 and bone in w[0] and "너무 빨리" in w[0], w
    m = _calm(r)  # and a move: 25 px in a frame, where the root goes 30 px at most from rest and 10 px in a frame
    m.bones["root"] = BoneMotion(translate=Track([(0, [0, 0]), (30, [0, 0]), (31, [0, 25]), (60, [0, 0])], [LINEAR] * 3))
    w = motion_style.style_warnings(m, r)
    assert len(w) == 1 and "root" in w[0] and "너무 빨리" in w[0], w


def test_a_bone_steps_as_fast_as_the_other_side_of_it_does():
    r = motion_style.style_ranges()
    assert r["turn_step"]["forearm_L"] == r["turn_step"]["forearm_R"]
    m = _calm(r)
    m.bones["forearm_L"] = BoneMotion(rotate=Track([(0, 0), (30, 0), (31, r["turn_step"]["forearm_R"]), (60, 0)],
                                                   [LINEAR] * 3))
    assert motion_style.style_warnings(m, r) == []


def test_a_mouth_shape_cut_in_one_frame_is_warned_unless_it_yields_to_an_open_one():
    r = motion_style.style_ranges()
    assert r["weight_step"]["mouth"]["flat"] < 1.0  # (the disgust's flat mouth giving way to its open one is no cut)
    m = _calm(r)
    m.morphs["mouth"] = {"flat": Track([(0, 0), (30, 0), (31, 1), (60, 0)], [LINEAR] * 3)}
    w = motion_style.style_warnings(m, r)
    assert len(w) == 1 and "급변" in w[0] and "flat" in w[0], w
    # the same shape going the other way, as an open one comes up in that frame: a yield
    m.morphs["mouth"] = {"flat": Track([(0, 0), (20, 1), (30, 1), (31, 0), (60, 0)], [LINEAR] * 4),
                         "open": Track([(0, 0), (30, 0), (31, 0.2), (60, 0)], [LINEAR] * 3)}
    assert motion_style.style_warnings(m, r) == []
    # but only an open shape is yielded to: a shut shape giving way to another shut one is still a cut
    m.morphs["mouth"] = {"flat": Track([(0, 0), (20, 1), (30, 1), (31, 0), (60, 0)], [LINEAR] * 4),
                         "frown": Track([(0, 0), (30, 0), (31, 0.2), (60, 0)], [LINEAR] * 3)}
    assert any("flat" in x for x in motion_style.style_warnings(m, r))


def test_a_part_popping_in_one_frame_is_warned_unless_it_is_a_mark():
    r = motion_style.style_ranges()
    pop = Track([(0, 0), (30, 0), (31, 100), (60, 0)], [LINEAR] * 3)
    for part in ("dark_circles", "fear_shade"):
        m = _calm(r)
        m.opacity[part] = pop
        w = motion_style.style_warnings(m, r)
        assert len(w) == 1 and "급변" in w[0] and part in w[0], w
    m = _calm(r)
    m.opacity["exclaim"] = pop  # a mark pops in on purpose
    assert motion_style.style_warnings(m, r) == []


def test_a_mark_popping_in_is_no_warning():  # its bone goes from rest to its place while the mark is still hidden
    for name in rig_pose.MARK_CLIPS:
        edit, _ = motion_edit.clean_edit({"frames": 90, "face_span": [10, 82], "keys": [],
                                          "marks": [{"name": name, "frame": 20}]}, None)
        assert motion_style.style_warnings(motion_edit.build(edit, None, "u_mark")) == [], name


def test_a_drawn_graphic_s_quick_entrance_is_no_jump():
    """A new graphic popping in over SHOW_FRAMES (2), as the prompt allows: its pieces (g_pop_0) are left to cleaning
    and the new-graphic warnings, not warned by the opacity check with their inner names."""
    def key(f, scale, show, ease):
        return {"frame": f, "x": 0, "y": 0, "rotate": 0, "scale": scale, "show": show, "ease": ease}
    pop = {"name": "pop", "anchor": "top", "pieces": [{"pivot": [0, 0], "shapes": [
        {"type": "circle", "cx": 0, "cy": -1, "r": 0.5, "fill": "#F2463A"}],
        "keys": [key(0, 40, 0, "inout"), key(20, 40, 0, "inout"), key(22, 100, 100, "out"), key(40, 100, 100, "linear"),
                 key(42, 40, 0, "in"), key(60, 40, 0, "inout")]}]}
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [8, 50], "keys": [], "graphics": [pop]}, None)
    assert fixes == []
    m = motion_edit.build(edit, None, "u_pop")
    assert max(abs(float(m.opacity["g_pop_0"].value(f + 1)) - float(m.opacity["g_pop_0"].value(f)))
               for f in range(60)) > 50  # (a step the opacity check would warn of)
    assert motion_style.style_warnings(m) == []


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
