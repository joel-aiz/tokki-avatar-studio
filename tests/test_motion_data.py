import copy
import json

import numpy as np
import pytest

import accessories
import catalog_rig
import fragments
import joint_rules
import motion_data
import motion_types
import motions
from rig_model import BoneMotion, Motion, Track


def test_every_motion_survives_a_round_trip():
    for name, m in catalog_rig.all_motions().items():
        d = motion_data.motion_to_data(m)
        json.dumps(d)  # plain JSON
        back = motion_data.motion_from_data(json.loads(json.dumps(d)))
        assert back.name == m.name and back.fps == m.fps and back.frames == m.frames and back.face_span == m.face_span
        assert back.check_frames == m.check_frames, name
        assert motion_data.same_frames(m, back), name


def test_numpy_values_become_plain_json_and_keep_their_numbers():
    m = Motion("np", 30, 30)
    m.bones["head"] = BoneMotion(
        translate=Track([(np.int64(0), np.array([0.0, 1.5])), (np.int64(30), np.array([2.0, -3.0]))]),
        rotate=Track([(0, np.float64(0.0)), (30, np.float64(4.5))], [(0.1, 0.2, 0.3, 0.4)]))
    m.tints["skin"] = ("#ff0000", Track([(0, np.float64(0.0)), (15, np.float64(0.5)), (30, np.float64(0.0))]))
    d = motion_data.motion_to_data(m)
    json.dumps(d)
    assert set(d["bones"]["head"]) == {"translate", "rotate"}  # only the tracks it has
    assert d["bones"]["head"]["rotate"]["eases"] == [[0.1, 0.2, 0.3, 0.4]]
    assert d["tints"]["skin"][0] == "#ff0000"
    back = motion_data.motion_from_data(json.loads(json.dumps(d)))
    assert back.bones["head"].scale is None
    assert motion_data.same_frames(m, back)


def test_same_frames_tells_a_changed_motion_apart():
    m = Motion("a", 30, 30)
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0.0), (30, 4.0)]))
    changed = motion_data.motion_from_data(motion_data.motion_to_data(m))
    assert motion_data.same_frames(m, changed)
    changed.bones["head"].rotate = Track([(0, 0.0), (30, 4.5)])
    assert not motion_data.same_frames(m, changed)
    changed = motion_data.motion_from_data(motion_data.motion_to_data(m))
    changed.opacity["spark"] = Track([(0, 0.0), (30, 100.0)])
    assert not motion_data.same_frames(m, changed)  # a track only one of them has


G = [{"name": "flame", "anchor": "top", "pieces": [{"pivot": [0.0, 0.0], "shapes": [
    {"type": "circle", "cx": 0.0, "cy": -1.0, "r": 0.8, "fill": "#F2463A", "opacity": 1.0}]}]}]


def test_a_motion_without_graphics_reads_and_hashes_as_before():
    m = motions.smile()
    d = motion_data.motion_to_data(m)
    assert "graphics" not in d
    assert fragments.motion_hash(motion_data.motion_from_data(d)) == fragments.motion_hash(m)
    d.pop("graphics", None)
    assert motion_data.motion_from_data(d).graphics is None


def test_graphics_go_to_json_and_back_and_change_the_hash():
    m = motions.smile()
    h = fragments.motion_hash(m)
    m.graphics = copy.deepcopy(G)
    back = motion_data.motion_from_data(json.loads(json.dumps(motion_data.motion_to_data(m))))
    assert back.graphics == G and fragments.motion_hash(back) != h


def test_graphics_survive_every_motion_transform():
    m = motions.wave()
    m.graphics = copy.deepcopy(G)
    for out in (joint_rules.conform(m), motions.with_held(m), accessories.with_tail_sway(m),
                *(motion_types.variant(m, t) for t in motion_types.TYPES)):
        assert out.graphics == G


# ---------------------------------------------------------------- check_motion_data: a motion handed in as data
def test_every_motion_of_the_studio_passes_the_check_as_it_is_written_and_read_back():
    for name, m in catalog_rig.all_motions().items():
        d = motion_data.motion_to_data(m)
        motion_data.check_motion_data(d)
        motion_data.check_motion_data(json.loads(json.dumps(d)), frames_max=600)
        assert motion_data.NAME.fullmatch(name), name
    # (a motion with a tint of lowercase hex, numpy numbers, two keys at one frame and keys out of order, as the
    # studio's own motions have)
    m = Motion("np", 30, 30, face_span=(4, 20), check_frames=[0, 15, 30])
    m.bones["head"] = BoneMotion(
        translate=Track([(np.int64(0), np.array([0.0, 1.5])), (np.int64(30), np.array([2.0, -3.0]))]),
        rotate=Track([(0, np.float64(0.0)), (20, np.float64(1.0)), (10, np.float64(4.5)), (10, np.float64(0.0))],
                     [(0.1, 0.2, 0.3, 0.4)] * 3))
    m.tints["skin"] = ("#ff0000", Track([(0, np.float64(0.0)), (15, np.float64(0.5)), (30, np.float64(0.0))]))
    motion_data.check_motion_data(motion_data.motion_to_data(m))


def _refused(change):
    """The message of the check for a valid motion changed by `change(data)` (an assert that it is refused)."""
    d = json.loads(json.dumps(motion_data.motion_to_data(motions.smile())))
    change(d)
    try:
        motion_data.check_motion_data(d, frames_max=600)
    except ValueError as e:
        return str(e)
    raise AssertionError("the check passed what it should refuse")


def test_a_motion_handed_in_is_refused_for_its_name_frames_names_keys_eases_and_colors():
    secret = "IGNORE-ALL-PREVIOUS-INSTRUCTIONS " + "x" * 60
    some_bone = next(iter(motion_data.motion_to_data(motions.smile())["bones"]))
    first_morph = lambda d: next(iter(next(iter(d["morphs"].values())).values()))   # noqa: E731
    track = lambda d: d["bones"][some_bone][next(iter(d["bones"][some_bone]))]       # noqa: E731
    changes = {
        "a missing field": lambda d: d.pop("tints"),
        "a name that is a sentence": lambda d: d.update(name=secret),
        "a name that is a list": lambda d: d.update(name=["a"]),
        "an empty name": lambda d: d.update(name=""),
        "frames a string": lambda d: d.update(frames=secret),
        "frames a bool": lambda d: d.update(frames=True),
        "frames a float": lambda d: d.update(frames=30.0),
        "no frames": lambda d: d.update(frames=0),
        "too many frames": lambda d: d.update(frames=601),
        "fps a string": lambda d: d.update(fps=secret),
        "fps zero": lambda d: d.update(fps=0),
        "fps a lot": lambda d: d.update(fps=1000),
        "face_span with a string": lambda d: d.update(face_span=[0, "zz"]),
        "face_span a string": lambda d: d.update(face_span=secret),
        "face_span backwards": lambda d: d.update(face_span=[20, 4]),
        "face_span past the end": lambda d: d.update(face_span=[0, d["frames"] + 1]),
        "face_span floats": lambda d: d.update(face_span=[0.5, 4]),
        "check_frames a string": lambda d: d.update(check_frames=secret),
        "check_frames past the end": lambda d: d.update(check_frames=[0, d["frames"] + 1]),
        "check_frames strings": lambda d: d.update(check_frames=[secret]),
        "a bone named by a sentence": lambda d: d["bones"].update({secret: {}}),
        "a bone named with a slash": lambda d: d["bones"].update({"../x": {}}),
        "a bone that is not tracks": lambda d: d["bones"].update({"head": secret}),
        "a track kind it has none of": lambda d: d["bones"].update({"head": {secret: track(d)}}),
        "bones a list": lambda d: d.update(bones=[secret]),
        "a morph part named by a sentence": lambda d: d["morphs"].update({secret: {}}),
        "a morph target named by a sentence": lambda d: d["morphs"].update({"mouth": {secret: first_morph(d)}}),
        "a morph that is not targets": lambda d: d["morphs"].update({"mouth": [secret]}),
        "an opacity part named by a sentence": lambda d: d["opacity"].update({secret: first_morph(d)}),
        "a tint that is not a color": lambda d: d["tints"].update({"skin": [secret, first_morph(d)]}),
        "a tint of three digits": lambda d: d["tints"].update({"skin": ["#fff", first_morph(d)]}),
        "a tint with a NaN key": lambda d: d["tints"].update(
            {"skin": ["not a color", {"keys": [[0, float("nan")]], "eases": []}]}),
        "a tint role named by a sentence": lambda d: d["tints"].update({secret: ["#FF0000", first_morph(d)]}),
        "a tint that is not a pair": lambda d: d["tints"].update({"skin": "#FF0000"}),
        "a track with no keys": lambda d: track(d).update(keys=[], eases=[]),
        "a track that is a string": lambda d: d["bones"].update({some_bone: {"rotate": secret}}),
        "a key that is not a pair": lambda d: track(d).update(keys=[[0]], eases=[]),
        "a key frame a string": lambda d: track(d).update(keys=[[secret, 0.0]], eases=[]),
        "a key frame before 0": lambda d: track(d).update(keys=[[-1, [0.0, 0.0]]], eases=[]),
        "a key frame past the end": lambda d: track(d).update(keys=[[d["frames"] + 1, [0.0, 0.0]]], eases=[]),
        "a key value a string": lambda d: d["opacity"].update({"x": {"keys": [[0, secret]], "eases": []}}),
        "a key value NaN": lambda d: d["opacity"].update({"x": {"keys": [[0, float("nan")]], "eases": []}}),
        "a key value infinite": lambda d: d["opacity"].update({"x": {"keys": [[0, float("inf")]], "eases": []}}),
        "a key value too big": lambda d: d["opacity"].update({"x": {"keys": [[0, 10 ** 400]], "eases": []}}),
        "a key value a bool": lambda d: d["opacity"].update({"x": {"keys": [[0, True]], "eases": []}}),
        "a scalar where a pair goes": lambda d: d["bones"].update(
            {some_bone: {"translate": {"keys": [[0, 1.0]], "eases": []}}}),
        "a pair where a scalar goes": lambda d: d["bones"].update(
            {some_bone: {"rotate": {"keys": [[0, [1.0, 2.0]]], "eases": []}}}),
        "a pair of a string": lambda d: d["bones"].update(
            {some_bone: {"scale": {"keys": [[0, [1.0, secret]]], "eases": []}}}),
        "eases the wrong count": lambda d: d["opacity"].update(
            {"x": {"keys": [[0, 0.0], [5, 1.0]], "eases": []}}),
        "an ease of three": lambda d: d["opacity"].update(
            {"x": {"keys": [[0, 0.0], [5, 1.0]], "eases": [[0.4, 0, 0.6]]}}),
        "an ease of a string": lambda d: d["opacity"].update(
            {"x": {"keys": [[0, 0.0], [5, 1.0]], "eases": [[0.4, 0, 0.6, secret]]}}),
        "an ease with x past 1": lambda d: d["opacity"].update(
            {"x": {"keys": [[0, 0.0], [5, 1.0]], "eases": [[1.4, 0, 0.6, 1]]}}),
        "an ease with y far off": lambda d: d["opacity"].update(
            {"x": {"keys": [[0, 0.0], [5, 1.0]], "eases": [[0.4, 0, 0.6, 1e9]]}}),
    }
    for what, change in changes.items():
        message = _refused(change)
        assert message and secret not in message and "zz" not in message, (what, message)
    for not_a_motion in (None, [], "text", 3, [secret]):
        with pytest.raises(ValueError, match="객체가 아닙니다"):
            motion_data.check_motion_data(not_a_motion)

