import json

import numpy as np

import catalog_rig
import motion_data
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
