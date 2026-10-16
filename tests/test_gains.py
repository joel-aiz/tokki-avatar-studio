"""Larger looks and larger moves of the head, to compare in the studio (pipeline/acting.py: clean_gains, a script's
"gains"). None by default: the acting is as it was."""
import pytest

import acting

CHAT = {"lines": [{"who": "other", "text": "안녕! 오늘 뭐 했어? 나는 하루 종일 시험 공부를 했어."},
                  {"who": "me", "text": "응, 나도 그랬어. 정말 힘들었어."}], "rate": None, "at_once": False}
FPS = acting.FPS
HEAD = ("head_turn", "head_tilt", "head_nod", "head_pitch")


def acted(who="me", gains=None, lines=None):
    chat = {**CHAT, **({"lines": lines} if lines else {}), **({"gains": gains} if gains is not None else {})}
    return acting.perform(acting.chat_script(chat, who))


def frames(perf):
    return [perf.pose(k / FPS) for k in range(int(perf.duration * FPS) + 1)]


def test_no_gains_is_the_acting_as_it_was():
    plain = frames(acted())
    for gains in ({}, {"gaze": 1.0, "head": 1.0, "follow": list(acting.HEAD_FOLLOW)}):
        assert frames(acted(gains=gains)) == plain
    assert acting.clean_gains(None) is None and acting.clean_gains({}) is None


def test_a_larger_look_moves_the_eyes_farther_and_the_head_after_them():
    plain, wide = acted(), acted(gains={"gaze": 2.0})
    heard = next(l for l in plain.lines if l["speaker"] == "user")  # (me listens: the eyes on the other avatar)
    t = (heard["t0"] + heard["t1"]) / 2
    looked = lambda p: p.layers["look"].value("gaze_x", t)  # noqa: E731
    darts = plain.layers["saccade"].value("gaze_x", t) + plain.layers["gaze"].value("gaze_x", t)
    assert abs(looked(plain)) == pytest.approx(acting.CHAT_LOOK * acting.GAZE_GAIN)  # (a small look: GAZE_GAIN)
    assert wide.pose(t)["gaze_x"] - darts == pytest.approx(2.0 * looked(plain), abs=1e-6)  # (the small darts as they were)
    assert wide.pose(t)["gaze_x"] - plain.pose(t)["gaze_x"] == pytest.approx(looked(plain), abs=1e-6)
    # the head follows the eyes it sees: twice the look, twice the turn it adds
    turn = lambda p: p.pose(t).get("head_turn", 0.0) - p.layers["head"].value("head_turn", t)  # noqa: E731
    assert turn(wide) - turn(plain) == pytest.approx(acting.HEAD_FOLLOW[0] * looked(plain), abs=0.01)


def test_the_head_follows_the_eyes_as_far_as_it_is_told():
    """As far as it is told (here as it was before the rig tab's: 0.35, 0.25), over the eyes of a moment (FOLLOW_*)."""
    plain, near = acted(), acted(gains={"follow": [0.35, 0.25]})
    heard = next(l for l in plain.lines if l["speaker"] == "user")
    t = (heard["t0"] + heard["t1"]) / 2
    gx = sum(sum(plain.layers[n].value("gaze_x", t - acting.GAZE_FOLLOW_LAG - j * acting.FOLLOW_STEP)
                 for n in ("gaze", "look"))  # (not the small darts)
             for j in range(acting.FOLLOW_SAMPLES)) / acting.FOLLOW_SAMPLES
    assert near.pose(t)["head_turn"] - plain.pose(t)["head_turn"] == pytest.approx((0.35 - acting.HEAD_FOLLOW[0]) * gx, abs=1e-6)
    assert near.pose(t)["gaze_x"] == plain.pose(t)["gaze_x"]  # (the eyes as they were)


def test_a_larger_head_makes_its_own_moves_larger():
    plain, big = acted(), acted(gains={"head": 1.5})
    most = lambda p, ch: max(abs(p.layers["head"].value(ch, k / FPS)) for k in range(int(p.duration * FPS) + 1))  # noqa: E731
    moved = [ch for ch in HEAD if most(plain, ch) > 0.05]
    assert "head_pitch" in moved and "head_tilt" in moved  # (a listener nods and tilts its head)
    for k in range(int(plain.duration * FPS) + 1):
        t = k / FPS
        for ch in HEAD:
            own = plain.layers["head"].value(ch, t)
            assert big.pose(t).get(ch, 0.0) - plain.pose(t).get(ch, 0.0) == pytest.approx(0.5 * own, abs=1e-6), (ch, t)
    assert all(big.pose(t / FPS).get("gaze_x", 0.0) == plain.pose(t / FPS).get("gaze_x", 0.0) for t in range(0, 60, 7))


def test_a_direction_is_made_larger_too():
    lines = CHAT["lines"] + [{"who": "me", "direct": {"gaze": {"to": ["left"], "each": 2.0, "natural": False}, "head": ["tilt_right"]}}]
    plain, big = acted(lines=lines), acted(gains={"gaze": 1.5, "head": 2.0}, lines=lines)
    line = next(l for l in plain.lines if l.get("direct"))
    t = line["t0"] + 1.2
    assert big.pose(t)["gaze_x"] - plain.pose(t)["gaze_x"] == pytest.approx(0.5 * -0.7, abs=1e-6)
    assert big.pose(t)["head_tilt"] - plain.pose(t)["head_tilt"] == pytest.approx(acting.DIRECT_TILT, abs=0.02)


@pytest.mark.parametrize("bad", ["big", [], {"gaze": 0.5}, {"gaze": 3.5}, {"head": "2"}, {"head": True}, {"head": float("nan")},
                                 {"follow": 0.5}, {"follow": [0.5]}, {"follow": [0.5, 1.2]}, {"follow": [-0.1, 0.5]},
                                 {"eyes": 2}, {"gaze": 10 ** 400}])
def test_what_is_no_gain_is_refused(bad):
    with pytest.raises(ValueError):
        acting.clean_gains(bad)


def test_gains_are_read_cleaned():
    assert acting.clean_gains({"gaze": 2, "head": 1.5, "follow": [0.35, 0.25]}) == {"gaze": 2.0, "head": 1.5, "follow": (0.35, 0.25)}
    assert acting.clean_gains({"gaze": 1, "head": 1.0}) is None  # (all as they are: none)
    with pytest.raises(ValueError):
        acted(gains={"gaze": 9})
