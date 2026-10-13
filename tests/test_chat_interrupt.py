import numpy as np
import pytest

import acting
import chat_interrupt
from chat_interrupt import frames_of, interrupted, mix, rest_opacity

# "me" waves at 3.8 s; "other" waves at 0.9 s and has heart eyes from 6.7 to 8.3 s (the first test checks it)
CHAT = {"lines": [{"who": "other", "text": "안녕! 오늘 뭐 했어?"},
                  {"who": "me", "text": "[손흔들기] 시험 끝났어! 너무 신나!", "emotion": "joy", "intensity": 0.9},
                  {"who": "other", "text": "진짜 사랑해!", "emotion": "love", "intensity": 1.0}],
        "rate": None, "at_once": False}
FPS = acting.FPS
N = round(acting.INTERRUPT_BLEND * FPS)  # frames of the blend


@pytest.fixture(scope="module")
def whole():
    return acting.chat_motions(CHAT)


def flat(frame):
    """A frame's values as {name: number}."""
    out = {}
    for bone, move in frame["bones"].items():
        for key, v in move.items():
            for i, x in enumerate(np.atleast_1d(v)):
                out[f"bone {bone}.{key}{i}"] = float(x)
    for part, targets in frame["morphs"].items():
        out.update({f"shape {part}.{t}": w for t, w in targets.items()})
    out.update({f"opacity {p}": o for p, o in frame["opacity"].items()})
    out.update({f"tint {r}": amount for r, (_, amount) in frame["tints"].items()})
    return out


def apart(a, b):
    """The largest difference between two frames' values, a value one of them lacks at its rest."""
    x, y = flat(a), flat(b)
    rest = lambda name: (100.0 if ".scale" in name else rest_opacity(name[8:]) if name.startswith("opacity ") else 0.0)
    return max((abs(x.get(n, rest(n)) - y.get(n, rest(n))) for n in x.keys() | y.keys()), default=0.0)


def test_the_chat_has_what_the_moments_below_need(whole):
    assert [g for _, g in whole["me"][1].gestures] == ["wave"]
    assert any(name == "heart_eyes" and start < 7.5 < end for start, end, name in whole["other"][1].effects)
    assert whole["me"][1].lines[1]["t0"] < 4.5 < whole["me"][1].lines[1]["t1"]


def test_a_mix_is_its_first_frame_at_0_and_its_second_at_1(whole):
    a, b = frames_of(whole["other"][0], [30, 220])
    assert apart(mix(a, b, 0.0), a) < 1e-9 and apart(mix(a, b, 1.0), b) < 1e-9
    half = mix(a, b, 0.5)
    assert apart(half, a) > 1e-3 and apart(half, b) > 1e-3
    name = next(n for n in flat(a) if n in flat(b) and abs(flat(a)[n] - flat(b)[n]) > 1e-3)
    assert flat(half)[name] == pytest.approx((flat(a)[name] + flat(b)[name]) / 2, abs=1e-9)


def test_a_value_one_frame_lacks_is_mixed_with_its_rest():
    no_move = {"translate": (0.0, 0.0), "rotate": 0.0, "scale": (100.0, 100.0)}
    a = {"bones": {"arm": {**no_move, "rotate": 40.0}}, "morphs": {"mouth": {"open": 0.8}},
         "opacity": {"heart_eyes": 100.0, "eye_pupil": 0.0, "held_R": 0.0}, "tints": {"mouth": ("#ff0000", 0.6)}}
    b = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    got = mix(a, b, 0.5)
    assert float(got["bones"]["arm"]["rotate"]) == pytest.approx(20.0)
    assert [float(v) for v in got["bones"]["arm"]["scale"]] == [100.0, 100.0]
    assert got["morphs"]["mouth"]["open"] == pytest.approx(0.4)
    assert got["opacity"]["heart_eyes"] == pytest.approx(50.0)   # (an effect's part rests hidden)
    assert got["opacity"]["eye_pupil"] == pytest.approx(50.0)    # (the pupils rest shown)
    assert got["opacity"]["held_R"] == pytest.approx(50.0)       # (what the hand holds rests shown)
    assert got["tints"]["mouth"] == ("#ff0000", pytest.approx(0.3))


@pytest.mark.parametrize("at", [1.6, 4.5, 7.5])  # a gesture's raised arm, a line being said, an eye effect on
def test_an_interrupted_chat_is_the_chat_then_a_blend_then_waiting(whole, at):
    cut = round(at * FPS)
    got = interrupted(CHAT, at)
    for who in acting.CHAT_SIDES:
        motion, perf = got[who]
        assert motion.frames == cut + round((acting.INTERRUPT_BLEND + chat_interrupt.IDLE) * FPS)
        assert [l["t0"] for l in perf.lines] == [l["t0"] for l in whole[who][1].lines]  # (the lines keep their times)
        # up to the interrupt: the chat as it was
        acted = frames_of(whole[who][0], range(cut + 1))
        for f, (want, have) in enumerate(zip(acted, frames_of(motion, range(cut + 1)))):
            assert apart(want, have) < 1e-9, f"{who} frame {f} is not the chat's"
        # the blend: no step larger than the steps of what is blended and the blend's own share of their distance
        frames = frames_of(motion, range(cut, cut + N + 1))
        old = frames_of(whole[who][0], range(cut, cut + N + 1))
        rest = frames_of(motion, range(cut + N, cut + 2 * N + 1))
        far = max(apart(o, frames[-1]) for o in old)
        step = max([apart(x, y) for x, y in zip(old, old[1:])] + [apart(x, y) for x, y in zip(rest, rest[1:])])
        for j, (x, y) in enumerate(zip(frames, frames[1:])):
            assert apart(x, y) <= step + 2 * far / N + 1e-6, f"{who} jumps by {apart(x, y):.2f} at frame {cut + j + 1}"
        # after it: waiting (the mouth shut, no effect shown)
        last = flat(frames_of(motion, [motion.frames])[0])
        assert all(abs(v) < 1e-6 for n, v in last.items() if n.startswith("shape mouth")), "the mouth is not at rest"
        assert last.get("opacity heart_eyes", 0.0) == pytest.approx(0.0)


def test_the_blend_starts_from_the_frame_on_screen_and_ends_on_the_waiting_motion(whole):
    at, who = 4.5, "me"
    cut = round(at * FPS)
    motion, _ = interrupted(CHAT, at)[who]
    waiting = acting._motion(acting.perform({**acting.chat_script({**CHAT, "lines": []}, who),
                                             "until": acting.INTERRUPT_BLEND + chat_interrupt.IDLE}),
                             "waiting", FPS, "human")
    assert apart(frames_of(motion, [cut])[0], frames_of(whole[who][0], [cut])[0]) < 1e-9
    for j in (N, N + 10, round(chat_interrupt.IDLE * FPS)):
        assert apart(frames_of(motion, [cut + j])[0], frames_of(waiting, [j])[0]) < 1e-9, f"frame {j} after the cut"


def test_an_interrupt_near_the_end_holds_the_last_frame(whole):
    """Interrupted after the last line, the blend reads past the chat's own end."""
    duration = whole["me"][1].duration
    got = interrupted(CHAT, duration - 0.1)
    assert got["me"][0].frames == round((duration - 0.1) * FPS) + round((acting.INTERRUPT_BLEND + chat_interrupt.IDLE) * FPS)
    assert got["me"][0].frames == got["other"][0].frames


def test_what_the_hand_holds_comes_back_over_the_blend():
    """A gesture hides what the hand holds (held_R at 0); interrupted there it comes back over the blend, not in one
    frame."""
    hidden = {"bones": {}, "morphs": {}, "opacity": {"held_R": 0.0}, "tints": {}}
    waiting = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    shown = [mix(hidden, waiting, j / N)["opacity"]["held_R"] for j in range(N + 1)]
    assert shown[0] == 0.0 and shown[-1] == 100.0
    assert max(b - a for a, b in zip(shown, shown[1:])) == pytest.approx(100.0 / N)


@pytest.mark.parametrize("at", [-0.1, 1e6, float("nan")])
def test_an_interrupt_outside_the_chat_is_refused(at):
    with pytest.raises(ValueError):
        interrupted(CHAT, at)
