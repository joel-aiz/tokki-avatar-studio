"""The actor (pipeline/acting.py): a script -> face channel curves."""
import json
from pathlib import Path

import pytest

import acting
import face_channels as fc

SAMPLES = json.loads((Path(__file__).resolve().parent.parent / "catalog" / "acting_samples.json").read_text())["samples"]


def test_hangul_syllables_split_into_their_letters():
    assert acting.jamo("밥") == ("ㅂ", "ㅏ", "ㅂ")
    assert acting.jamo("요") == ("ㅇ", "ㅛ", "")
    assert acting.jamo("a") is None


def test_the_rules_read_the_feeling_of_a_sentence():
    assert max(acting.classify("정말 축하해!")[0], key=lambda e: acting.classify("정말 축하해!")[0][e]) == "joy"
    assert "sad" in acting.classify("너무 속상해ㅠㅠ")[0]
    assert acting.classify("내일 뭐 해?")[0] == {"curious": 1.0}
    assert "think" in acting.classify("음… 글쎄")[0]


def test_tags_set_the_acting_and_are_not_spoken():
    s = acting.parse_line("[슬픔 0.5] 미안해. 내가 깜빡했어.")
    assert [x.text for x in s] == ["미안해", "내가 깜빡했어"]
    assert all(x.emotion == {"sad": 1.0} and x.intensity == 0.5 for x in s)


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: s["id"])
def test_a_performance_starts_and_ends_on_the_rest_face(sample):
    perf = acting.perform(sample)
    for t in (0.0, perf.duration):
        pose = perf.pose(t)
        assert all(abs(v) < 0.1 for v in pose.values()), (t, {k: v for k, v in pose.items() if abs(v) >= 0.1})
    for pose in perf.poses()[::5]:
        fc.controls(pose)  # every pose is one the face can take


def test_the_same_script_acts_the_same():
    a, b = acting.perform(SAMPLES[0]), acting.perform(SAMPLES[0])
    assert a.poses() == b.poses()


def test_the_mouth_moves_only_while_speaking_and_the_eyes_come_back_to_the_listener():
    perf = acting.perform(SAMPLES[0])
    mouth = lambda t: sum(perf.layers["mouth"].value(ch, t) for ch in acting.MOUTH_CHANNELS)  # speech only
    for beat in perf.beats:
        middle = (beat.start + beat.end) / 2
        if beat.speaker == "user":
            assert mouth(middle) < 0.05  # listening, mouth shut
    spoken = [b for b in perf.beats if b.speaker == "bot"]
    assert max(mouth(b.start + k * 0.05) for b in spoken for k in range(10)) > 0.4
    last = spoken[-1]
    assert abs(perf.pose(last.end + 0.3).get("gaze_x", 0)) < 0.15  # handing the turn back: eyes on the listener


def test_a_performance_is_a_motion(item_rigs):
    motion, perf = acting.performance_motion(SAMPLES[2])
    assert motion.frames == round(perf.duration * acting.FPS)
    assert "mouth" in motion.morphs and "pupils" in motion.bones


def test_direction_tags_wink_nod_and_look():
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "비밀이야. [윙크]"},
                                     {"speaker": "bot", "text": "[시선:아래] 사실은 조금 부끄러워."}]})
    first, second = perf.beats
    wink = perf.pose(first.end + 0.25)
    assert wink.get("wink", 0) > 0.9 and not wink.get("blink_L") and not wink.get("blink_R")
    mid = (second.start + second.end) / 2
    assert perf.layers["look"].value("gaze_y", mid) > 0.6
    assert perf.pose(mid)["lid_heavy"] > 0.1  # the lids come down with the look down


def test_the_head_follows_the_eyes_a_moment_later():
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[시선:옆] 저기 좀 봐."}]})
    beat = perf.beats[0]
    assert perf.pose(beat.start + 0.3)["head_turn"] > 0.15
    assert abs(perf.pose(beat.start - 0.3).get("head_turn", 0)) < 0.05


@pytest.mark.parametrize("part, name", [("lids", "closed"), ("mouth", "smile")])
def test_a_one_sided_target_moves_its_side_only(item_rigs, part, name):
    """_L (screen left) keeps the target's offsets on the left and none on the right; _L and _R add up to it."""
    import numpy as np
    _, rig, _, _ = item_rigs("faceexpression", "faceexpression001-01")
    rest, both = rig.morph_targets[part][name]
    left, right = rig.morph_targets[part][f"{name}_L"][1], rig.morph_targets[part][f"{name}_R"][1]
    xs = np.concatenate([r[..., 0].ravel() for p in rest for r in p])
    mid, reach = (xs.min() + xs.max()) / 2, (xs.max() - xs.min()) / 2
    for rp, bp, lp, qp in zip(rest, both, left, right):
        for r, b, l, q in zip(rp, bp, lp, qp):
            assert np.allclose((l - r) + (q - r), b - r)
            far_right = r[..., 0] > mid + 0.7 * reach
            assert np.allclose(l[far_right], r[far_right])


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: s["id"])
def test_the_mouth_stays_a_drawable_shape(sample):
    """A smile and a spoken vowel together never push the mouth past its shapes (their weights add up to
    1 at most: more stretched the lips and pushed the tongue out), and the drawn teeth are there or not:
    half see-through only while they go (2 frames at most, as a motion's fade_out takes 4)."""
    run = 0
    for pose in acting.perform(sample).poses():
        c = fc.controls(pose)
        assert sum(c.morphs.get("mouth", {}).values()) <= fc.MOUTH_MAX + 1e-9
        teeth = c.opacity["drawn_teeth"]
        run = run + 1 if 5 < teeth < 95 else 0
        assert run <= 2, teeth
