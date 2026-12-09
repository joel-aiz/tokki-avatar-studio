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


KINDS = ("bone", "shape", "opacity", "tint")


def apart_by(a, b):
    """{kind: the largest difference between two frames' values of that kind} (bones in px, degrees and %; shapes and
    tints 0..1; opacity 0..100: one number for all of them hides a mouth shutting in a frame under an arm's move)."""
    x, y = flat(a), flat(b)
    rest = lambda name: (100.0 if ".scale" in name else rest_opacity(name[8:]) if name.startswith("opacity ") else 0.0)
    return {kind: max((abs(x.get(n, rest(n)) - y.get(n, rest(n))) for n in x.keys() | y.keys() if n.startswith(kind)),
                      default=0.0) for kind in KINDS}


def waiting_of(who, blend=acting.INTERRUPT_BLEND):
    """The motion of a chat with no lines, as long as the blend and the waiting shown after it."""
    quiet = acting.perform({**acting.chat_script({**CHAT, "lines": []}, who), "until": blend + chat_interrupt.IDLE})
    return acting._motion(quiet, "waiting", FPS, "human")


def test_the_chat_has_what_the_moments_below_need(whole):
    arms = max(abs(float(move["rotate"])) for bone, move in frames_of(whole["other"][0], [round(1.6 * FPS)])[0]["bones"].items()
               if "arm" in bone)
    assert arms > 10, f"at 1.6 s no arm of the other avatar is raised ({arms:.1f} degrees)"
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
        # the blend: of each kind of value, no step larger than the steps of the two motions blended and the blend's
        # own share of how far apart they are
        frames = frames_of(motion, range(cut, cut + N + 1))
        old = frames_of(whole[who][0], range(cut, cut + N + 1))
        rest = frames_of(waiting_of(who), range(N + 1))
        for kind in KINDS:
            far = max(apart_by(o, r)[kind] for o, r in zip(old, rest))
            step = max(apart_by(x, y)[kind] for seq in (old, rest) for x, y in zip(seq, seq[1:]))
            for j, (x, y) in enumerate(zip(frames, frames[1:])):
                jump = apart_by(x, y)[kind]
                assert jump <= step + far / N + 1e-6, f"{who}: a {kind} jumps by {jump:.3f} at frame {cut + j + 1}"
        # after it: waiting (the mouth shut, no effect shown)
        last = flat(frames_of(motion, [motion.frames])[0])
        assert all(abs(v) < 1e-6 for n, v in last.items() if n.startswith("shape mouth")), "the mouth is not at rest"
        assert last.get("opacity heart_eyes", 0.0) == pytest.approx(0.0)


@pytest.mark.parametrize("at", [1.6, 4.5, 7.5])
def test_through_the_blend_the_acting_goes_on_and_fades(whole, at):
    """Every frame of the blend is the chat's own frame of that moment (the acting goes on: it is not held where it
    was cut) mixed with the waiting's, the waiting's share growing in a straight line; eyes of another shape at the cut
    and after the blend (the hearts at 7.5 s) are covered by a blink over that mix (chat_interrupt.covered)."""
    cut = round(at * FPS)
    got = interrupted(CHAT, at)
    covers = set()
    for who in acting.CHAT_SIDES:
        going_on = frames_of(whole[who][0], range(cut, cut + N + 1))
        waiting = frames_of(waiting_of(who), range(N + 1))
        blended = frames_of(got[who][0], range(cut, cut + N + 1))
        cover = chat_interrupt.eyes_differ(going_on[0], waiting[N])
        covers |= {who} if cover else set()
        for j in range(1, N):
            want = mix(going_on[j], waiting[j], j / N)
            want = chat_interrupt.covered(want, going_on[j], waiting[j], j / N, acting.INTERRUPT_BLEND) if cover else want
            assert apart(blended[j], want) < 1e-9, f"{who}: frame {j} of the blend"
    assert covers == ({"other"} if at == 7.5 else set())
    # (and the acting does move through the blend: held at the cut it would be another motion)
    said = frames_of(whole["me"][0], range(round(4.5 * FPS), round(4.5 * FPS) + N + 1))
    assert max(apart_by(said[0], f)["shape"] for f in said) > 0.1, "the mouth does not move over the blend at 4.5 s"


def test_the_blend_starts_from_the_frame_on_screen_and_ends_on_the_waiting_motion(whole):
    at, who = 4.5, "me"
    cut = round(at * FPS)
    motion, _ = interrupted(CHAT, at)[who]
    waiting = waiting_of(who)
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


def test_only_the_moments_around_the_cut_are_made(whole):
    """With a lead the motion begins that long before the cut (the studio bakes only what it shows: a second of the
    acting, the blend, the waiting: the wait for it does not grow with the chat), and is the whole one's from there."""
    at = 4.5
    start = chat_interrupt.clip_start(at, 1.0, FPS)
    assert start == round(at * FPS) - FPS
    full, clip = interrupted(CHAT, at), interrupted(CHAT, at, lead=1.0)
    for who in acting.CHAT_SIDES:
        assert clip[who][0].frames == full[who][0].frames - start == FPS + round((acting.INTERRUPT_BLEND + chat_interrupt.IDLE) * FPS)
        for f in (0, FPS - 1, FPS, FPS + N // 2, FPS + N, clip[who][0].frames):
            assert apart(frames_of(clip[who][0], [f])[0], frames_of(full[who][0], [start + f])[0]) < 1e-9, f"{who} frame {f}"
    # (a cut sooner than the lead: from the chat's start)
    assert chat_interrupt.clip_start(0.5, 1.0, FPS) == 0 and chat_interrupt.clip_start(0.5, None, FPS) == 0
    assert interrupted(CHAT, 0.5, lead=1.0)["me"][0].frames == interrupted(CHAT, 0.5)["me"][0].frames


@pytest.mark.parametrize("blend", [0.2, 0.6])
def test_the_blend_can_be_tried_at_another_length(whole, blend):
    at, n = 4.5, round(blend * FPS)
    cut = round(at * FPS)
    for who, (motion, _) in interrupted(CHAT, at, blend=blend).items():
        assert motion.frames == cut + round((blend + chat_interrupt.IDLE) * FPS)
        going_on = frames_of(whole[who][0], range(cut, cut + n + 1))
        waiting = frames_of(waiting_of(who, blend), range(n + 1))
        blended = frames_of(motion, range(cut, cut + n + 1))
        for j in range(1, n):
            assert apart(blended[j], mix(going_on[j], waiting[j], j / n)) < 1e-9, f"{who}: frame {j} of {n}"
        assert apart(blended[n], waiting[n]) < 1e-9


@pytest.mark.parametrize("blend", [0, -0.2, 10.5, float("nan"), "0.4", True])
def test_a_blend_that_is_no_length_is_refused(blend):
    with pytest.raises(ValueError):
        interrupted(CHAT, 4.5, blend=blend)


def test_a_chat_already_acted_is_not_acted_again(whole, monkeypatch):
    """The studio's server keeps the chat it acted last: an interrupt of it makes only the waiting and the mix."""
    want = interrupted(CHAT, 4.5)
    monkeypatch.setattr(acting, "chat_motions", lambda *a, **k: pytest.fail("the chat was acted again"))
    got = interrupted(CHAT, 4.5, acted=whole)
    for who in acting.CHAT_SIDES:
        assert got[who][0].frames == want[who][0].frames
        for f in (0, 100, round(4.5 * FPS) + 5, want[who][0].frames):
            assert apart(frames_of(got[who][0], [f])[0], frames_of(want[who][0], [f])[0]) < 1e-9


def shut_of(frame):
    """How far a frame's lids are shut (0..1: a blink's half counts half, as face_channels.limit_lids)."""
    lids = frame["morphs"].get("lids", {})
    return min(1.0, lids.get("closed", 0.0) + 0.5 * lids.get("half", 0.0))


def test_eyes_of_another_shape_blink_over_the_blend(whole):
    """Interrupted while the hearts are on (7.5 s), the other avatar's eyes never show hearts and pupils at once
    (mixed, both showed at half): the lids shut, the eyes change while they are shut, and the lids open
    (acting.SWAP_BLINK, at the middle of the blend). The blend's first and last frames have no blink of it."""
    cut = round(7.5 * FPS)
    motion, _ = interrupted(CHAT, 7.5)["other"]
    frames = frames_of(motion, range(cut, cut + N + 1))
    shut = [shut_of(f) for f in frames]
    assert max(shut) == pytest.approx(1.0)
    assert shut[0] == 0.0 and shut[-1] == 0.0
    for j, (f, s) in enumerate(zip(frames, shut)):
        hearts, pupils = f["opacity"].get("heart_eyes", 0.0), f["opacity"].get("eye_pupil", 100.0)
        assert min(hearts, pupils) < 1.0 or s > 0.99, f"frame {j}: hearts {hearts:.0f} and pupils {pupils:.0f} with the lids {s:.2f} shut"


def test_only_eyes_of_another_shape_blink():
    """Two frames with the eyes alike (open, a little narrowed in one) mix as they did; ^ ^ arcs against open eyes,
    or hearts against pupils, do not."""
    open_eyes = {"bones": {}, "morphs": {"lids": {"heavy": 0.3}}, "opacity": {"lids": 100.0}, "tints": {}}
    rest = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    arcs = {"bones": {}, "morphs": {}, "opacity": {"eye": 0.0, "eye_pupil": 0.0, "eye_arcs": 100.0}, "tints": {}}
    hearts = {"bones": {}, "morphs": {}, "opacity": {"eye_pupil": 0.0, "heart_eyes": 100.0}, "tints": {}}
    assert not chat_interrupt.eyes_differ(open_eyes, rest)
    assert chat_interrupt.eyes_differ(arcs, rest) and chat_interrupt.eyes_differ(rest, arcs)
    assert chat_interrupt.eyes_differ(hearts, rest)


def test_the_cover_blink_is_the_engines():
    """Hearts going to pupils over a 0.4 s blend, at moments of it: the same numbers as the engine's
    (engine/core/src/controls.rs: the_cover_blink_is_the_studios)."""
    hearts = {"bones": {}, "morphs": {"lids": {"heavy": 0.4}}, "opacity": {"eye_pupil": 0.0, "heart_eyes": 100.0}, "tints": {}}
    rest = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    at = lambda k: chat_interrupt.covered(mix(hearts, rest, k), hearts, rest, k, 0.4)
    # a quarter in: the blink has begun (3/8 shut), the eyes are still the hearts, the held lids going up
    q = at(0.25)
    assert q["morphs"]["lids"]["half"] == pytest.approx(0.75) and q["morphs"]["lids"]["closed"] == pytest.approx(0.0)
    assert q["morphs"]["lids"]["heavy"] == pytest.approx(0.4 * 0.625) and q["opacity"]["lids"] == pytest.approx(100.0)
    assert q["opacity"]["heart_eyes"] == pytest.approx(100.0) and q["opacity"]["eye_pupil"] == pytest.approx(0.0)
    # the middle: shut, half way from the hearts to the pupils
    h = at(0.5)
    assert h["morphs"]["lids"]["closed"] == pytest.approx(1.0) and h["morphs"]["lids"]["half"] == pytest.approx(0.0)
    assert h["opacity"]["heart_eyes"] == pytest.approx(50.0) and h["opacity"]["eye_pupil"] == pytest.approx(50.0)
    # three quarters: the pupils, the lids opening (3/8 shut)
    t = at(0.75)
    assert t["morphs"]["lids"]["half"] == pytest.approx(0.75) and t["opacity"]["eye_pupil"] == pytest.approx(100.0)
    assert t["opacity"]["heart_eyes"] == pytest.approx(0.0)
    # before and after the blink (it is 0.3 s of the 0.4): the hearts, then the pupils, as they are
    assert at(0.1)["opacity"]["heart_eyes"] == pytest.approx(100.0) and "half" not in at(0.1)["morphs"]["lids"]
    assert at(0.9)["opacity"]["eye_pupil"] == pytest.approx(100.0) and "half" not in at(0.9)["morphs"].get("lids", {})


def test_arcs_turn_into_open_eyes_at_once_in_the_middle():
    """^ ^ arcs going to open eyes over a 0.4 s blend: the eyes are the arcs, as they are, up to the middle of the blend
    and the open eyes from it, changed in one frame (blinked over, the lids stayed down too long; flattened and narrowed
    on the way, it still read as a blink). No lid comes down, nothing flattens. The same numbers as the engine's
    (engine/core/src/controls.rs: arcs_turn_into_open_eyes_as_the_studios)."""
    no_move = {"translate": (0.0, 0.0), "rotate": 0.0, "scale": (100.0, 100.0)}
    arcs = {"bones": {"eyes": {**no_move, "scale": (100.0, 10.0)}, "eye_arcs": {**no_move, "scale": (100.0, 100.0)}},
            "morphs": {"lids": {"open": 1.0}}, "opacity": {"eye": 0.0, "eye_pupil": 0.0, "eye_arcs": 100.0}, "tints": {}}
    rest = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    assert chat_interrupt.arcs_differ(arcs, rest) and not chat_interrupt.arcs_differ(rest, rest)
    at = lambda k: chat_interrupt.covered(mix(arcs, rest, k), arcs, rest, k, 0.4, None, True)
    for k in (0.1, 0.25, 0.49):
        f = at(k)
        assert f["opacity"]["eye_arcs"] == 100.0 and f["opacity"]["eye"] == 0.0 and f["opacity"]["eye_pupil"] == 0.0, k
        assert float(f["bones"]["eye_arcs"]["scale"][1]) == 100.0 and float(f["bones"]["eyes"]["scale"][1]) == 10.0, k
        assert f["morphs"]["lids"] == {"open": 1.0}, k
    for k in (0.5, 0.75, 0.9):
        f = at(k)
        assert f["opacity"]["eye_arcs"] == 0.0 and f["opacity"]["eye"] == 100.0 and f["opacity"]["eye_pupil"] == 100.0, k
        assert float(f["bones"]["eyes"]["scale"][1]) == 100.0 and f["morphs"]["lids"] == {"open": 0.0}, k
        assert "lower_lids" not in f["morphs"], k


def test_a_blink_of_the_eyes_after_joins_the_cover_blink():
    """The eyes taken over to blink by themselves soon after the cover blink has shut them (a feeling changing: the
    smile cut and the acting taken up blinked twice): the lids stay shut until that blink is at its deepest and open
    with it, one blink. Its deepest moment is looked for a frame at a time from where the cover blink would open, up to
    a blink after it ends; a blink shallower than half is not one. The same numbers as the engine's
    (engine/core/src/controls.rs: the_cover_blink_waits_for_the_next_blink)."""
    peak = lambda t: max(0.0, 1 - abs(t - 0.32) / 0.1)  # (a blink deepest 0.32 s after the blend's start)
    hold = chat_interrupt.blink_hold(peak, 0.4, 30)
    assert hold == pytest.approx(0.05 + 0.3 * 5 / 9 + 3 / 30)  # (the frame of it nearest its deepest)
    assert chat_interrupt.blink_hold(lambda t: 0.0, 0.4, 30) is None
    assert chat_interrupt.blink_hold(lambda t: 0.4 * peak(t), 0.4, 30) is None  # (shallow: not a blink)
    arcs = {"bones": {}, "morphs": {}, "opacity": {"eye": 0.0, "eye_pupil": 0.0, "eye_arcs": 100.0}, "tints": {}}
    rest = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    at = lambda k: chat_interrupt.covered(mix(arcs, rest, k), arcs, rest, k, 0.4, hold)
    # where the cover blink would be opening the lids stay shut, on the eyes after...
    w = at(0.75)
    assert w["morphs"]["lids"]["closed"] == pytest.approx(1.0) and w["opacity"]["eye"] == pytest.approx(100.0)
    # ...and from the next blink's deepest moment on, the lids are that blink's (the eyes after's own)
    assert "half" not in at(0.8)["morphs"].get("lids", {}) and "closed" not in at(0.8)["morphs"].get("lids", {})
