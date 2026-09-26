"""Face channels (pipeline/face_channels.py): the face as dials an actor turns."""
import json

import numpy as np
import pytest

import face_channels as fc
from export_lottie import export_lottie

FACE = ("faceexpression", "faceexpression001-01")


def test_the_rest_pose_sets_nothing():
    c = fc.controls({})
    assert all(not targets for targets in c.morphs.values())
    for b in c.bones.values():
        assert b == {"translate": [0.0, 0.0], "rotate": 0.0, "scale": [100.0, 100.0]}
    assert not c.tints
    assert {p: v for p, v in c.opacity.items() if v != (100 if p in fc.VISIBLE_AT_REST else 0)} == {}


@pytest.mark.parametrize("channel", fc.CHANNELS, ids=lambda c: c.name)
def test_every_channel_moves_the_face_at_its_ends(channel):
    for v in {channel.lo, channel.hi} - {0.0}:
        # asym leans what is there (a smile, the brows): at rest there is nothing to lean
        c = fc.controls({channel.name: v, **({"smile": 0.5} if channel.name == "asym" else {})})
        if channel.name == "asym":
            c.morphs["mouth"].pop("smile")
        moved = (any(w for t in c.morphs.values() for w in t.values()) or c.tints
                 or any(b != {"translate": [0.0, 0.0], "rotate": 0.0, "scale": [100.0, 100.0]} for b in c.bones.values())
                 or any(o != (100 if p in fc.VISIBLE_AT_REST else 0) for p, o in c.opacity.items()))
        assert moved, (channel.name, v)


def test_values_are_clamped_and_unknown_channels_refused():
    assert fc.controls({"gaze_x": 5}).bones["pupils"]["translate"][0] == fc.GAZE[0]
    with pytest.raises(AssertionError):
        fc.controls({"no_such_channel": 1})


def test_a_blink_passes_half_closed_on_its_way(item_rigs):
    half = fc.controls({"blink": 0.5}).morphs["lids"]
    shut = fc.controls({"blink": 1}).morphs["lids"]
    assert half == {"half": 1.0} and shut == {"closed": 1.0}


def test_poses_render_as_frames_and_the_rest_pose_is_the_rest_face(item_rigs):
    from rlottie_python import LottieAnimation
    _, rig, canvas, _ = item_rigs(*FACE)
    motion = fc.pose_motion([{}, {"gaze_x": 1, "smile": 1, "brow_raise": 1}, {}])
    anim = LottieAnimation.from_data(json.dumps(export_lottie(rig, motion, canvas, 2)))
    frames = [np.asarray(anim.render_pillow_frame(frame_num=k).convert("RGBA"), dtype=np.int16) for k in range(3)]
    assert np.abs(frames[0] - frames[2]).max() == 0
    assert (np.abs(frames[0] - frames[1]).max(axis=2) > 40).sum() > 50  # the pupils and the mouth moved
