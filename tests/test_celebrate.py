"""축하 · 만세 (motions.celebrate): confetti falls around a cheering avatar, and the acting celebrates with it."""
import numpy as np

import acting
import motion_types
import motions
from auto_rig import build_rig
from catalog_model import Catalog
from catalog_rig import EFFECT_BANDS
from catalog_scene import REFERENCE_SELECTION, build_scene
from generated import CONFETTI_COUNT, confetti_layout

PIECES = [f"confetti{i:02d}" for i in range(CONFETTI_COUNT)]


def test_the_confetti_bursts_out_falls_and_is_gone_by_the_end():
    m = motions.celebrate()
    for pid in PIECES:
        shown = [f for f in range(m.frames + 1) if float(m.opacity[pid].value(f)) > 0]
        assert shown and shown[0] >= 4 and shown[-1] < m.frames  # none at the rest frames
        # never half see-through (rlottie dims the whole picture a little for each see-through layer)
        assert {float(m.opacity[pid].value(f)) for f in range(m.frames + 1)} == {0.0, 100.0}
        sizes = [float(np.asarray(m.bones[pid].scale.value(f))[1]) for f in shown]
        assert sizes[-1] < 25 and max(sizes) == 100  # it shrinks away instead
        bone = m.bones[pid]
        for f in (0, m.frames):  # at rest while hidden: the motion starts and ends at rest
            assert list(bone.translate.value(f)) == [0, 0] and float(bone.rotate.value(f)) == 0
            assert list(bone.scale.value(f)) == [100, 100]
        first, last = bone.translate.value(shown[0] + 4), bone.translate.value(shown[-1] - 6)
        assert last[1] - first[1] > 150  # it falls a good way down


def test_the_confetti_spreads_over_the_picture_and_misses_the_face():
    xs, ys = zip(*(confetti_layout(i)[:2] for i in range(CONFETTI_COUNT)))
    for lo, hi in ((0.0, 0.35), (0.35, 0.65), (0.65, 1.0)):  # no empty third, across and down
        assert any(lo <= x < hi for x in xs)
    assert len({round(y, 1) for y in ys}) >= 5
    for i in range(CONFETTI_COUNT):  # the ones over the middle (the face) fall behind the avatar
        x, _, _, _, front = confetti_layout(i)
        assert front == (not 0.3 < x < 0.7)
        assert EFFECT_BANDS[PIECES[i]] == (1000 if front else -1)


def test_the_confetti_hangs_from_the_picture_not_the_head(tmp_path):
    rig, _ = build_rig(build_scene(REFERENCE_SELECTION, tmp_path, Catalog(), bake_colors=False))
    names = [p["name"] for p in rig.parts]
    for i, pid in enumerate(PIECES):
        assert rig.bones[pid].parent is None  # the body's hops do not carry it
        if confetti_layout(i)[4]:
            assert names.index(pid) < names.index("face")
        else:
            assert names.index(pid) > names.index("face")


def test_the_cheer_stays_in_the_arm_range_and_ends_at_rest():
    m = motions.celebrate()
    for side in ("L", "R"):
        up = [abs(float(m.bones[f"upperarm_{side}"].rotate.value(f))) for f in range(m.frames + 1)]
        assert max(up) <= 8  # the upper arms barely move (the guide's range)
    right = [float(m.bones["forearm_R"].rotate.value(f)) for f in range(m.frames + 1)]
    left = [float(m.bones["forearm_L"].rotate.value(f)) for f in range(m.frames + 1)]
    assert -150 <= min(right) and max(left) <= 52 and min(right) < -120 and max(left) > 40
    for bone, bm in m.bones.items():  # the last frame is the first: it loops and joins any other motion
        for track in (bm.translate, bm.rotate, bm.scale):
            if track:
                assert np.allclose(track.value(0), track.value(m.frames)), bone
    tub = motion_types.variant(m, "tub")
    assert not [b for b in tub.bones if b.startswith(("forearm", "upperarm", "thigh", "shin"))]
    assert all(pid in tub.bones for pid in PIECES)  # the confetti falls for a special item too


def test_the_acting_celebrates_a_congratulation_with_confetti():
    """"축하해" throws the arms up under the confetti; the face stays glad while they are up, even if the next
    line is calm, and everything is at rest again at the end."""
    script = {"lines": [{"speaker": "user", "text": "오늘 내 생일이야!"},
                        {"speaker": "bot", "text": "우와, 생일 축하해!"},
                        {"speaker": "bot", "text": "오늘은 네가 주인공이야."}]}
    motion, perf = acting.performance_motion(script)
    assert [n for _, n in perf.gestures] == ["celebrate"]
    start = perf.gestures[0][0]
    k = int(round((start + 1.0) * acting.FPS))
    assert sum(float(motion.opacity[p].value(k)) > 0 for p in PIECES) > CONFETTI_COUNT // 2
    for f in (0, motion.frames):
        assert all(float(motion.opacity[p].value(f)) == 0 for p in PIECES)
    calm_line = next(b for b in perf.beats if b.text.startswith("오늘은"))
    assert calm_line.start < start + 2.4  # the calm line starts while the arms are still up...
    assert perf.pose(calm_line.start + 0.3).get("expr:joy", 0) >= 0.25  # ...and the face is still glad
    bodies = perf.bodies()
    rest = lambda b: all(abs(x) < 1e-6 for x in b[0]) and abs(b[1]) < 1e-6 and all(abs(x - 100) < 0.05 for x in b[2])
    assert all(rest(b) for k in (0, len(bodies) - 1) for n, b in bodies[k].items() if n != acting.OPACITY)


def test_a_tag_or_a_cheer_asks_for_it():
    for text in ("[축하] 잘했어!", "만세!"):
        perf = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
        assert [n for _, n in perf.gestures] == ["celebrate"], text
