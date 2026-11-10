import copy
import json

import numpy as np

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
