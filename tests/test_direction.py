"""A direction: what an app has an avatar act without a message, a feeling and where to look put together
(pipeline/acting.py: clean_direction, direction_span, perform)."""
import pytest

import acting
from acting import clean_direction


def test_a_direction_is_read_with_what_it_leaves_out_filled_in():
    got = clean_direction({"feel": {"name": "curious"}, "gaze": {"to": ["up", [0.4, -0.2], "other"]}})
    assert got == {"feel": ("curious", acting.DIRECT_LEVEL), "parts": {},
                   "gaze": {"to": ["up", (0.4, -0.2), "other"], "each": acting.DIRECT_EACH, "order": "listed",
                            "natural": True, "repeat": False},
                   "head": None, "hold": None, "open": False}
    whole = clean_direction({"feel": {"name": "joy", "level": 0.9},
                             "parts": {"gesture": "none", "mark": "question", "effects": ["heart_eyes"]},
                             "gaze": {"to": ["left"], "each": 2, "order": "random", "natural": False, "repeat": True},
                             "hold": 3})
    assert whole["feel"] == ("joy", 0.9) and whole["hold"] == 3.0 and not whole["open"]
    assert whole["parts"] == {"gesture": "none", "mark": "question", "effects": ["heart_eyes"]}
    assert whole["gaze"] == {"to": ["left"], "each": 2.0, "order": "random", "natural": False, "repeat": True}
    held = clean_direction({"gaze": {"to": ["other"]}, "hold": "until released"})
    assert held["feel"] is None and held["hold"] is None and held["open"]


def test_the_nine_directions_are_named():
    assert set(acting.DIRECT_LOOKS) == {"front", "up", "down", "left", "right", "up_left", "up_right", "down_left",
                                        "down_right"}
    assert acting.DIRECT_LOOKS["front"] == (0.0, 0.0) and acting.DIRECT_LOOKS["up"] == (0.0, -0.7)
    assert acting.DIRECT_LOOKS["down_left"] == (-0.5, 0.5)
    for name, (x, y) in acting.DIRECT_LOOKS.items():
        assert ("left" in name) == (x < 0) and ("right" in name) == (x > 0)
        assert ("up" in name) == (y < 0) and ("down" in name) == (y > 0)


@pytest.mark.parametrize("bad", [
    None, "wave", [], {},                                                   # not a direction, or an empty one
    {"hold": 2},                                                            # neither a feeling nor a gaze
    {"feel": {"name": "curious"}, "sound": "ding"},                         # a member it does not know
    {"feel": "curious"}, {"feel": {"name": "nowhere"}}, {"feel": {"name": "neutral"}},
    {"feel": {"name": "joy", "level": 1.5}}, {"feel": {"name": "joy", "level": True}},
    {"feel": {"name": "joy", "strength": 1}},
    {"parts": {"gesture": "none"}, "gaze": {"to": ["up"]}},                 # parts of no feeling
    {"feel": {"name": "joy"}, "parts": {"gesture": "moonwalk"}},
    {"feel": {"name": "joy"}, "parts": {"mark": "star"}},
    {"feel": {"name": "joy"}, "parts": {"effects": "heart_eyes"}},
    {"feel": {"name": "joy"}, "parts": {"effects": ["rainbow"]}},
    {"feel": {"name": "joy"}, "parts": {"effects": ["heart_eyes", "spiral_eyes"]}},  # two that take the eyes' place
    {"feel": {"name": "joy"}, "parts": {"legs": 1}},
    {"gaze": {"to": []}}, {"gaze": {"to": "up"}}, {"gaze": {"to": ["sideways"]}},
    {"gaze": {"to": [[2, 0]]}}, {"gaze": {"to": [[0.1]]}}, {"gaze": {"to": [[0.1, float("nan")]]}},
    {"gaze": {"to": ["up"] * 13}},
    {"gaze": {"to": ["up"], "each": 0.1}}, {"gaze": {"to": ["up"], "each": 61}},
    {"gaze": {"to": ["up"], "order": "backwards"}}, {"gaze": {"to": ["up"], "natural": "yes"}},
    {"gaze": {"to": ["up"], "repeat": 1}}, {"gaze": {"to": ["up"], "speed": 2}},
    {"gaze": {"to": ["up"]}, "hold": 0.1}, {"gaze": {"to": ["up"]}, "hold": 601}, {"gaze": {"to": ["up"]}, "hold": "forever"},
])
def test_what_is_not_a_direction_is_refused(bad):
    with pytest.raises(ValueError):
        clean_direction(bad)


def test_a_refusal_does_not_repeat_what_was_given():
    with pytest.raises(ValueError) as e:
        clean_direction({"feel": {"name": "비밀번호는 1234"}})
    assert "1234" not in str(e.value) and "비밀" not in str(e.value)


# ---------------------------------------------------------------- when it is acted
from acting import direction_span  # noqa: E402

GAP = acting.DIRECT_SHIFT


def span(d, t=2.0, line_no=3, toward=None):
    return direction_span(clean_direction(d), t, line_no, toward)


def test_a_feeling_alone_is_held_as_an_emoji_is():
    got = span({"feel": {"name": "joy"}})
    assert got["on"] == pytest.approx(2.0 + acting.EASE_IN) and got["stops"] == []
    assert got["stop"] == pytest.approx(got["on"] + acting.EMOJI_HOLD)
    assert got["end"] == pytest.approx(got["stop"] + acting.EASE_IN)
    assert span({"feel": {"name": "joy"}, "hold": 4})["stop"] == pytest.approx(2.0 + acting.EASE_IN + 4)


def test_the_places_are_looked_at_in_the_order_listed():
    got = span({"gaze": {"to": ["up", [0.4, -0.2], "other"], "each": 1.0, "natural": False}}, toward=-0.35)
    assert got["on"] is None
    assert [(x, y) for x, y, _, _ in got["stops"]] == [(0.0, -0.7), (0.4, -0.2), (-0.35, 0.0)]
    arrive = [a for _, _, a, _ in got["stops"]]
    leave = [b for _, _, _, b in got["stops"]]
    assert arrive == pytest.approx([2.0 + GAP, 2.0 + 2 * GAP + 1.0, 2.0 + 3 * GAP + 2.0])
    assert [b - a for a, b in zip(arrive, leave)] == pytest.approx([1.0, 1.0, 1.0])
    assert got["stop"] == pytest.approx(leave[-1]) and got["end"] == pytest.approx(got["stop"] + GAP)
    # (the other avatar is nowhere when the script has no "toward": the front)
    assert span({"gaze": {"to": ["other"]}})["stops"][0][:2] == (0.0, 0.0)


def test_both_avatars_time_a_direction_the_same():
    d = {"feel": {"name": "think"}, "gaze": {"to": ["up", "other", "left", "down"], "order": "random", "repeat": True},
         "hold": 9}
    mine, others = span(d, toward=-0.35), span(d, toward=0.35)
    assert [s[2:] for s in mine["stops"]] == [s[2:] for s in others["stops"]]
    assert (mine["on"], mine["stop"], mine["end"]) == (others["on"], others["stop"], others["end"])
    assert span(d) == span(d), "the same direction at the same place is timed anew"


def test_natural_stays_vary_and_plain_ones_do_not():
    d = {"gaze": {"to": ["up", "left", "right", "down", "up_left", "down_right"], "each": 2.0}}
    stays = [b - a for _, _, a, b in span({**d, "gaze": {**d["gaze"], "natural": True}})["stops"]]
    lo, hi = acting.DIRECT_VARY
    assert all(2.0 * lo - 1e-9 <= s <= 2.0 * hi + 1e-9 for s in stays) and max(stays) - min(stays) > 0.2
    assert [b - a for _, _, a, b in span({**d, "gaze": {**d["gaze"], "natural": False}})["stops"]] == pytest.approx([2.0] * 6)


def test_a_random_order_looks_at_every_place_once_a_round():
    names = ["up", "left", "right", "down", "up_left"]
    d = {"gaze": {"to": names, "each": 0.5, "order": "random", "natural": False}}
    seen = [(x, y) for x, y, _, _ in span(d)["stops"]]
    assert sorted(seen) == sorted(acting.DIRECT_LOOKS[n] for n in names)
    orders = {tuple((x, y) for x, y, _, _ in span(d, line_no=n)["stops"]) for n in range(8)}
    assert len(orders) > 1, "every direction is looked through in the same order"
    # again and again: a round after a round, the place just left never the next one
    again = span({"gaze": {**d["gaze"], "repeat": True}, "hold": 30})["stops"]
    assert len(again) > 2 * len(names)
    assert all(a[:2] != b[:2] for a, b in zip(again, again[1:]))


def test_the_gaze_lasts_as_long_as_the_hold():
    d = {"gaze": {"to": ["up", "left"], "each": 1.0, "natural": False}}
    short = span({**d, "hold": 1.6})  # cut off in the second stay
    assert len(short["stops"]) == 2 and short["stop"] == pytest.approx(2.0 + 1.6)
    assert short["stops"][-1][3] == pytest.approx(short["stop"])
    long = span({**d, "hold": 6.0})   # no repeat: both looked at once, then the front till the hold is over
    assert len(long["stops"]) == 2 and long["stop"] == pytest.approx(8.0) and long["stops"][-1][3] < 5.0
    again = span({"gaze": {**d["gaze"], "repeat": True}, "hold": 6.0})
    assert len(again["stops"]) == 5 and again["stops"][-1][3] == pytest.approx(8.0)
    # a feeling with a gaze: held for the longer of the two
    both = span({"feel": {"name": "joy"}, **d})
    assert both["stop"] == pytest.approx(2.0 + 2 * (GAP + 1.0)) and both["end"] == pytest.approx(both["stop"] + acting.EASE_IN)


def test_the_same_place_twice_is_one_long_stay():
    """A place listed twice in a row is stayed on for both, the eyes not leaving it between."""
    got = span({"gaze": {"to": ["up", "up", "left"], "each": 1.0, "natural": False}})
    assert [s[:2] for s in got["stops"]] == [(0.0, -0.7), (0.0, -0.7), (-0.7, 0.0)]
    assert got["stops"][1][2] == pytest.approx(got["stops"][0][3])  # (no move between them: it arrives as it leaves)


def test_a_hold_with_no_end_is_in_a_script_as_none_given():
    d = {"gaze": {"to": ["other", "up", "left"]}}  # (natural: its stays are drawn the same too)
    assert span({**d, "hold": "until released"}) == span(d)


# ---------------------------------------------------------------- acted
import face_channels as fc  # noqa: E402

FPS = acting.FPS
HELLO = {"who": "other", "text": "안녕! 오늘 뭐 했어?"}
BYE = {"who": "other", "text": "그래, 내일 봐."}


def acted(lines, who="me"):
    """The plan of one avatar of a chat of these lines."""
    return acting.perform(acting.chat_script({"lines": lines, "rate": None, "at_once": False}, who))


def told(perf, n=0):
    """The n-th direction of a plan, as its lines tell it."""
    return [l for l in perf.lines if l.get("direct")][n]


def feels(perf, t):
    """{feeling: how much of it is on the face at t}."""
    return {ch[len(fc.EXPR):]: v for ch, v in perf.pose(t).items() if ch.startswith(fc.EXPR) and "@" not in ch and abs(v) > 1e-6}


def faces_of(feeling, level):
    """{expression: how much} a feeling at a level puts on the face."""
    return {ch[len(fc.EXPR):]: v for ch, v in acting.blend({feeling: 1.0}, level).items() if ch.startswith(fc.EXPR)}


def mouth(perf, t):
    return sum(abs(v) for ch, v in perf.pose(t).items() if ch.startswith("mouth_"))


def looked(perf, t):
    """Where a direction has the eyes at t (the layer it lays: the small darts are another's)."""
    return tuple(perf.layers["look"].value(ch, t) for ch in ("gaze_x", "gaze_y"))


def blinks(perf):
    """s each blink shuts at."""
    keys = sorted(perf.layers["blink"].keys.get("blink", []))
    return [t for (t, v), (_, was) in zip(keys[1:], keys) if v >= 1.0 > was]


def test_a_feeling_comes_on_is_held_and_goes_back_to_rest():
    d = {"feel": {"name": "curious", "level": 0.8}, "hold": 2.0}
    perf = acted([HELLO, {"who": "me", "direct": d}, BYE])
    line = told(perf)
    on, stop, end = line["t0"] + acting.EASE_IN, line["t0"] + acting.EASE_IN + 2.0, line["t1"]
    assert line["speaker"] == "bot" and line["text"] == "" and line["chars"] == [] and end == pytest.approx(stop + acting.EASE_IN)
    want = faces_of("curious", 0.8)
    top = max(want, key=want.get)
    assert feels(perf, on).get(top, 0) == pytest.approx(want[top], abs=0.02)
    assert feels(perf, (on + stop) / 2).get(top, 0) > 0.5 * want[top]
    assert feels(perf, end + 0.05).get(top, 0) < 0.02, "the face is not back at rest"
    assert max(mouth(perf, line["t0"] + k / FPS) for k in range(int((end - line["t0"]) * FPS))) < 1e-6, "the mouth moves"
    assert [m for _, m in perf.marks] == ["question"]  # (the feeling's own mark, its level over MARK_FROM)
    # the next message is said after the direction is over
    after = next(l for l in perf.lines if l["text"].startswith("그래"))
    assert after["t0"] >= end


def test_the_other_avatar_waits_and_both_plans_are_as_long():
    d = {"feel": {"name": "angry", "level": 0.9}, "gaze": {"to": ["up", "left"]}}
    lines = [HELLO, {"who": "me", "direct": d}, BYE]
    mine, others = acted(lines, "me"), acted(lines, "other")
    a, b = told(mine), told(others)
    assert (a["t0"], a["t1"]) == (b["t0"], b["t1"]) and a["speaker"] == "bot" and b["speaker"] == "user"
    assert [(l["t0"], l.get("t1")) for l in mine.lines] == [(l["t0"], l.get("t1")) for l in others.lines]
    mid = (a["t0"] + a["t1"]) / 2
    # (the other avatar may still wear the face of its own last line: it is the direction's feeling that it has not)
    angry = faces_of("angry", 0.9)
    top = max(angry, key=angry.get)
    assert feels(mine, mid).get(top, 0) > 0.1
    assert all(feels(others, mid).get(ch, 0) < 0.02 for ch in angry), "the other avatar wears the direction's feeling"
    assert looked(others, mid) == (0.0, 0.0), "the other avatar looks where the direction says"
    assert all(not a["t0"] <= at <= a["t1"] for at, _ in others.gestures)
    motions = acting.chat_motions({"lines": lines, "rate": None, "at_once": False})
    assert motions["me"][0].frames == motions["other"][0].frames


def test_the_parts_take_the_place_of_the_feelings_own():
    base = {"feel": {"name": "think", "level": 0.9}}  # (its own: the think gesture and a question mark)
    own = acted([HELLO, {"who": "me", "direct": base}])
    assert [g for _, g in own.gestures] == ["think"] and [m for _, m in own.marks] == ["question"]
    none = acted([HELLO, {"who": "me", "direct": {**base, "parts": {"gesture": "none", "mark": "none"}}}])
    assert none.gestures == [] and none.marks == []
    other = acted([HELLO, {"who": "me", "direct": {**base, "parts": {"gesture": "wave", "mark": "exclaim"}}}])
    assert [g for _, g in other.gestures] == ["wave"] and [m for _, m in other.marks] == ["exclaim"]
    # a mild feeling makes neither on its own; a part named is made whatever the level
    mild = {"feel": {"name": "think", "level": 0.3}}
    quiet = acted([HELLO, {"who": "me", "direct": mild}])
    assert quiet.gestures == [] and quiet.marks == []
    named = acted([HELLO, {"who": "me", "direct": {**mild, "parts": {"gesture": "think", "mark": "question"}}}])
    assert [g for _, g in named.gestures] == ["think"] and [m for _, m in named.marks] == ["question"]
    # effects: the feeling's own from its level, or the ones named, for as long as it is held
    love = acted([HELLO, {"who": "me", "direct": {"feel": {"name": "love", "level": 1.0}, "hold": 2.0}}])
    line = told(love)
    assert [(n, a <= line["t0"] + acting.EASE_IN, b >= line["t1"] - acting.EASE_IN) for a, b, n in love.effects] == [("heart_eyes", True, True)]
    assert acted([HELLO, {"who": "me", "direct": {"feel": {"name": "love", "level": 1.0}, "parts": {"effects": []}}}]).effects == []


def test_the_eyes_go_where_they_are_told():
    d = {"gaze": {"to": ["up", [0.4, -0.2], "other"], "each": 1.0, "natural": False}}
    perf = acted([HELLO, {"who": "me", "direct": d}, BYE])
    line = told(perf)
    stops = direction_span(clean_direction(d), line["t0"], line["line"], acting.CHAT_SIDES["me"] * acting.CHAT_LOOK)["stops"]
    assert [s[:2] for s in stops] == [(0.0, -0.7), (0.4, -0.2), (-acting.CHAT_LOOK, 0.0)]
    for x, y, arrive, leave in stops:
        for t in (arrive, (arrive + leave) / 2, leave):
            assert looked(perf, t) == pytest.approx((x, y), abs=1e-6)
    assert looked(perf, line["t0"]) == pytest.approx((0, 0)) and looked(perf, line["t1"]) == pytest.approx((0, 0), abs=1e-6)
    # never in one frame: no step of the look larger than a frame's share of the farthest move
    far = max(abs(a[i] - b[i]) for a, b in zip([(0, 0, 0, 0)] + stops, stops + [(0, 0, 0, 0)]) for i in (0, 1))
    frames = [looked(perf, line["t0"] + k / FPS) for k in range(int((line["t1"] - line["t0"]) * FPS) + 2)]
    step = max(abs(a[i] - b[i]) for a, b in zip(frames, frames[1:]) for i in (0, 1))
    assert step <= 2.0 * far / (acting.DIRECT_SHIFT * FPS), f"the eyes move {step:.3f} in a frame"
    # the head goes after the eyes (the actor's rule for every look), and the other avatar looks the other way
    at = (stops[1][2] + stops[1][3]) / 2
    assert perf.pose(at).get("head_turn", 0.0) == pytest.approx(acting.HEAD_FOLLOW[0] * 0.4, abs=0.05)
    theirs = acted([HELLO, {"who": "other", "direct": d}, BYE], "other")
    assert looked(theirs, (stops[2][2] + stops[2][3]) / 2)[0] == pytest.approx(acting.CHAT_LOOK)


def test_a_natural_gaze_blinks_as_it_moves_far():
    """A far move of a natural gaze asks for a blink, as any big shift of the gaze does: it is there unless the
    avatar blinked within the 0.8 s before (the actor's rule: not twice so soon). A gaze as given asks for none: the
    blinks over it are the ones the avatar's own rhythm had anyway."""
    lines = lambda natural: [HELLO, {"who": "me", "direct": {"gaze": {"to": ["left", "right"], "each": 1.5,  # noqa: E731
                                                                      "natural": natural}}}]
    natural, plain = acted(lines(True)), acted(lines(False))
    line = told(natural)
    stops = direction_span(clean_direction(line["direction"]), line["t0"], line["line"])["stops"]
    moves = [line["t0"], stops[0][3], stops[1][3]]  # to the left, across to the right, back to the front
    had = blinks(natural)
    with_it = [m for m in moves if any(0.0 <= b - m <= 0.35 for b in had)]
    for m in moves:  # with it, or one just before
        assert m in with_it or any(0.0 < m + 0.1 - b < 0.8 for b in had), f"no blink at the move at {m:.2f}: {had}"
    assert with_it, f"no move of the gaze blinks: moves {moves}, blinks {had}"
    # the blinks the plain gaze does not have are those moves' (its own rhythm's are in both, up to where they meet)
    own = blinks(plain)
    new = [b for b in had if line["t0"] <= b <= line["t1"] and not any(abs(b - o) < 1e-6 for o in own)]
    assert new and all(any(0.0 <= b - m <= 0.35 for m in moves) for b in new), f"blinks of no move: {new}"
    there = told(plain)
    assert not [b for b in own if there["t0"] <= b <= there["t1"] and not any(abs(b - h) < 1e-6 for h in had)
                and any(0.15 <= b - m <= 0.21 for m in (there["t0"], there["t0"] + 1.75, there["t0"] + 3.5))], \
        "the gaze as given blinks with its moves"


def test_a_direction_changes_no_mood_and_nothing_before_it():
    lines = [HELLO, {"who": "me", "text": "시험 봤어. 망한 것 같아…", "emotion": "sad", "intensity": 0.8}, BYE]
    with_d = lines[:2] + [{"who": "me", "direct": {"feel": {"name": "joy", "level": 1.0}}}] + lines[2:]
    who_of = lambda line: line.get("who")  # noqa: E731
    plain, moody = acting.with_moods(lines, who_of), acting.with_moods(with_d, who_of)
    assert (moody[3]["mood"], moody[3]["moods"], moody[3]["asked"]) == (plain[2]["mood"], plain[2]["moods"], plain[2]["asked"])
    # the acting before it: the same chat with the direction after its last message is that chat up to there (but
    # for its last second: a chat that ends goes to rest, and blinks give way to one that comes within 0.8 s)
    said = lines[:2]
    for who in ("me", "other"):
        a, b = acted(said, who), acted(said + [with_d[2]], who)
        until = told(b)["t0"] - 1.0
        for k in range(int(until * FPS)):
            pa, pb = a.pose(k / FPS), b.pose(k / FPS)
            assert all(abs(pa.get(ch, 0.0) - pb.get(ch, 0.0)) < 1e-9 for ch in pa.keys() | pb.keys()), f"{who}: frame {k} changed"


def test_two_directions_in_a_row_each_come_from_rest():
    """A direction right after another: its face comes in once the first is back at rest."""
    perf = acted([HELLO, {"who": "me", "direct": {"feel": {"name": "joy", "level": 0.9}}},
                  {"who": "me", "direct": {"feel": {"name": "sad", "level": 0.9}}}])
    first, second = told(perf, 0), told(perf, 1)
    assert second["t0"] >= first["t1"]
    between = feels(perf, (first["t1"] + second["t0"]) / 2)
    assert all(v < 0.05 for v in between.values()), between
    frames = [perf.pose(first["t0"] + k / FPS) for k in range(int((second["t1"] - first["t0"]) * FPS) + 1)]
    step = max(abs(a.get(ch, 0.0) - b.get(ch, 0.0)) for a, b in zip(frames, frames[1:]) for ch in a.keys() | b.keys()
               if ch.startswith(fc.EXPR) and "@" not in ch)
    assert step < 0.2, f"a feeling changes by {step:.2f} in a frame"


def test_a_gesture_is_not_made_over_one_still_playing():
    """The actor's rule for gestures holds: the same gesture is not made again while one plays."""
    wave = {"feel": {"name": "joy", "level": 0.9}, "parts": {"gesture": "wave"}, "hold": 0.5}
    perf = acted([HELLO, {"who": "me", "direct": wave}, {"who": "me", "direct": wave}])
    length = acting.gesture_motion("wave").frames / FPS
    starts = [at for at, g in perf.gestures if g == "wave"]
    assert len(starts) >= 1 and all(b - a >= length for a, b in zip(starts, starts[1:])), starts


def test_a_direction_first_in_the_chat_starts_from_rest():
    """A chat that opens with a direction."""
    perf = acted([{"who": "me", "direct": {"feel": {"name": "surprise", "level": 0.9}, "gaze": {"to": ["up"]}}}, HELLO])
    assert not feels(perf, 0.0) and looked(perf, 0.0) == (0.0, 0.0) and told(perf)["t0"] > 0
    acting.chat_motions({"lines": [{"who": "me", "direct": {"gaze": {"to": ["left"]}}}], "rate": None, "at_once": False})


def test_a_script_of_one_avatar_takes_a_direction_too():
    perf = acting.perform({"lines": [{"speaker": "bot", "direct": {"feel": {"name": "think", "level": 0.8},
                                                                    "gaze": {"to": ["up", "other"], "natural": False}}}]})
    line = told(perf)
    assert line["speaker"] == "bot" and [g for _, g in perf.gestures] == ["think"]
    # (no other avatar to look at: the front)
    assert looked(perf, line["t0"] + acting.DIRECT_SHIFT + 0.5) == pytest.approx((0.0, -0.7), abs=1e-6)
    assert looked(perf, line["t0"] + 2 * acting.DIRECT_SHIFT + 1.5) == pytest.approx((0.0, 0.0), abs=1e-6)


def test_a_line_that_is_no_direction_is_refused():
    with pytest.raises(ValueError):
        acted([HELLO, {"who": "me", "direct": {"feel": {"name": "nowhere"}}}])


# ---------------------------------------------------------------- what the review found
SAID_AFTER = ["시험 망했어. 진짜 속상해.", "나 오늘 너무 힘들었어.", "아니야, 괜찮아.", "하… 그냥 좀 우울해.", "오늘은 그냥 집에 갈래.",
              "비가 와서 그런가 봐.", "미안, 내가 잘못했어.", "그래도 고마워."]


@pytest.mark.parametrize("text", SAID_AFTER)
def test_a_message_its_avatar_says_right_after_a_direction_keeps_its_face(text):
    """The avatar that was directed says a message next: the message's face comes in from the rest face the
    direction went back to, and stays (its first key lay before the direction's rest and was wiped: half the lines
    were said with no face, after one frame of it)."""
    sad = {"who": "me", "text": text, "emotion": "sad", "intensity": 0.8}
    perf = acted([HELLO, {"who": "me", "direct": {"feel": {"name": "joy", "level": 0.9}}}, sad])
    line, said = told(perf), next(l for l in perf.lines if l["speaker"] == "bot" and not l.get("direct"))
    want = faces_of("sad", 0.8)
    top = max(want, key=want.get)
    mid = (said["t0"] + said["ends"][-1]) / 2
    assert feels(perf, mid).get(top, 0) > 0.5 * want[top], f"said with {feels(perf, mid)}"
    frames = [perf.pose(line["t0"] + k / FPS) for k in range(int((said["t1"] - line["t0"]) * FPS) + 1)]
    step = max(abs(a.get(ch, 0.0) - b.get(ch, 0.0)) for a, b in zip(frames, frames[1:]) for ch in a.keys() | b.keys()
               if ch.startswith(fc.EXPR) and "@" not in ch)
    assert step < 0.2, f"a feeling changes by {step:.2f} in a frame"
    # (room for that face to come in from rest: the words start its lead and its ease after the direction is over)
    assert said["t0"] >= line["t1"] + acting.LEAD + acting.EASE_IN


def test_a_feelings_own_gesture_rests_as_a_sentences_does():
    """The gesture a feeling makes of itself is the one a sentence of that feeling makes: not the same again within
    GESTURE_REST s, a flinch a small one when the feeling is a little weaker, none for joy (its hop was rated awkward)
    and none for a surprise below 1.0 (the face alone). One named in the direction is made as asked."""
    think = {"feel": {"name": "think", "level": 0.9}, "hold": 3.0}
    own = acted([HELLO] + [{"who": "me", "direct": think}] * 3)
    assert [g for _, g in own.gestures] == ["think"], own.gestures
    assert told(own, 2)["t0"] - own.gestures[0][0] < acting.GESTURE_REST  # (they were all within the rest)
    named = acted([HELLO] + [{"who": "me", "direct": {**think, "parts": {"gesture": "think"}}}] * 3)
    assert [g for _, g in named.gestures] == ["think"] * 3
    assert acted([HELLO, {"who": "me", "direct": {"feel": {"name": "joy", "level": 1.0}}}]).gestures == []
    hop = acted([HELLO, {"who": "me", "direct": {"feel": {"name": "joy", "level": 1.0}, "parts": {"gesture": "hop"}}}])
    assert [g for _, g in hop.gestures] == ["hop"]  # (named: as asked)
    flinch = acted([HELLO, {"who": "me", "direct": {"feel": {"name": "fear", "level": 0.6}}}])
    assert [g for _, g in flinch.gestures] == ["scared"] and flinch.gesture_sizes == {0: acting.GESTURE_SMALL_SIZE}
    assert acted([HELLO, {"who": "me", "direct": {"feel": {"name": "surprise", "level": 0.6}}}]).gestures == []
    start = acted([HELLO, {"who": "me", "direct": {"feel": {"name": "surprise", "level": 1.0}}}])
    assert [g for _, g in start.gestures] == ["surprised"] and not start.gesture_sizes


def test_a_gesture_that_takes_the_eyes_place_keeps_its_face_till_it_is_gone():
    """Dizzy: spirals in place of the pupils. The direction's face stays with them (the lids of the rest face came
    down over the spirals), so it is held as long as they show, whatever its own hold."""
    for d in ({"feel": {"name": "dizzy", "level": 0.9}}, {"feel": {"name": "dizzy", "level": 0.9}, "hold": 0.5}):
        perf = acted([HELLO, {"who": "me", "direct": d}, BYE])
        line = told(perf)
        (start, name), = perf.gestures
        assert name == "dizzy"
        gone = start + acting.gesture_motion("dizzy").face_span[1] / FPS + 0.1  # (the spirals off)
        want = faces_of("dizzy", 0.9)
        top = max(want, key=want.get)
        assert feels(perf, gone).get(top, 0) > 0.5 * want[top], "the face is gone before the spirals"
        assert line["t1"] >= gone + acting.EASE_IN - 1e-6
        assert acted([HELLO, {"who": "me", "direct": d}, BYE], "other").lines[1]["t1"] == line["t1"]


def test_a_look_around_starts_from_the_rest_face():
    """A direction of a gaze alone, after a message its avatar said with a feeling: the face goes to rest as the eyes
    go (an engine takes a direction while its avatars wait: at rest), and nothing changes before the direction."""
    sad = {"who": "me", "text": "시험 망했어. 진짜 속상해.", "emotion": "sad", "intensity": 0.9}
    look = {"who": "me", "direct": {"gaze": {"to": ["up", "left", "right"]}}}
    perf, before = acted([sad, look]), acted([sad])
    line = told(perf)
    top = max(faces_of("sad", 0.9), key=faces_of("sad", 0.9).get)
    assert feels(perf, line["t0"] - 0.05).get(top, 0) > 0.3, "the test's message is not said sadly"
    assert feels(perf, line["t0"] + acting.EASE_IN + 0.05).get(top, 0) < 0.05, "the eyes look around over a sad face"
    for k in range(int((line["t0"] - 1.0) * FPS)):
        pa, pb = before.pose(k / FPS), perf.pose(k / FPS)
        assert all(abs(pa.get(ch, 0.0) - pb.get(ch, 0.0)) < 1e-9 for ch in pa.keys() | pb.keys()), f"frame {k} changed"


def test_a_direction_to_an_avatar_that_says_nothing_changes_nothing_before_it():
    """An avatar that only listens is directed (the other one typing, say): how it listened before is as it was (the
    moods counted it among the speakers from the chat's first line on, and its listening changed)."""
    said = [{"who": "me", "text": "시험 망했어. 진짜 속상해.", "emotion": "sad", "intensity": 0.9},
            {"who": "me", "text": "그래도 다음엔 잘 볼 거야!", "emotion": "joy", "intensity": 0.8}]
    directed = said + [{"who": "other", "direct": {"feel": {"name": "curious", "level": 0.8}, "gaze": {"to": ["other"]}}}]
    who_of = lambda line: line.get("who")  # noqa: E731
    assert [(l["mood"], l["moods"]) for l in acting.with_moods(directed, who_of)[:2]] == \
        [(l["mood"], l["moods"]) for l in acting.with_moods(said, who_of)]
    for who in ("me", "other"):
        a, b = acted(said, who), acted(directed, who)
        until = told(b)["t0"] - 1.0
        for name in ("body",):  # (the breath and the lean too: bones, not face channels)
            for ch in a.layers[name].channels() | b.layers[name].channels():
                for k in range(int(until * FPS)):
                    assert abs(a.layers[name].value(ch, k / FPS) - b.layers[name].value(ch, k / FPS)) < 1e-9, f"{who}: {ch} at frame {k}"
        for k in range(int(until * FPS)):
            pa, pb = a.pose(k / FPS), b.pose(k / FPS)
            assert all(abs(pa.get(ch, 0.0) - pb.get(ch, 0.0)) < 1e-9 for ch in pa.keys() | pb.keys()), f"{who}: frame {k} changed"


@pytest.mark.parametrize("bad", [{"feel": {"name": "joy", "level": 10 ** 400}}, {"gaze": {"to": [[10 ** 400, 0]]}},
                                 {"gaze": {"to": ["up"], "each": 10 ** 400}}, {"gaze": {"to": ["up"]}, "hold": 10 ** 400}])
def test_a_number_no_float_holds_is_refused_as_any_other(bad):
    with pytest.raises(ValueError):
        clean_direction(bad)


# ---------------------------------------------------------------- the head
def test_a_direction_may_move_the_head_alone():
    got = clean_direction({"head": ["tilt", "nod"]})
    assert got["head"] == ["tilt", "nod"] and got["feel"] is None and got["gaze"] is None
    assert set(acting.DIRECT_HEADS) == {"nod", "shake", "bow", "tilt", "tilt_left", "tilt_right"}
    for bad in ({"head": []}, {"head": "nod"}, {"head": ["spin"]}, {"head": [1]}, {"head": ["nod"] * 7}):
        with pytest.raises(ValueError):
            clean_direction(bad)


def test_the_heads_moves_are_made_one_after_another_and_the_direction_lasts_for_them():
    got = span({"head": ["nod", "shake", "tilt_left", "bow"]})
    kinds = [(kind, side) for kind, side, _ in got["head"]]
    assert kinds == [("nod", 0), ("shake", 0), ("tilt", -1), ("bow", 0)]
    starts = [at for _, _, at in got["head"]]
    lengths = [acting.DIRECT_HEAD_LENGTHS[k] for k, _ in kinds]
    assert starts[0] == 2.0
    assert [b - a for a, b in zip(starts, starts[1:])] == pytest.approx([l + acting.DIRECT_HEAD_GAP for l in lengths[:-1]])
    assert got["stop"] == pytest.approx(starts[-1] + lengths[-1]) and got["on"] is None and got["stops"] == []
    # with a gaze or a feeling: held for the longest of them
    assert span({"head": ["nod"], "gaze": {"to": ["up", "left", "right"], "natural": False}})["stop"] == pytest.approx(2.0 + 3 * 1.25)
    assert span({"head": ["shake", "shake"], "feel": {"name": "joy"}})["stop"] == pytest.approx(2.0 + 2 * 1.45 + acting.DIRECT_HEAD_GAP)
    # a tilt with no side given: to a side drawn from the direction and its line (the same for both avatars)
    sides = {span({"head": ["tilt"]}, line_no=n)["head"][0][1] for n in range(12)}
    assert sides == {-1, 1} and span({"head": ["tilt"]}, toward=0.35) == span({"head": ["tilt"]}, toward=-0.35)
    assert span({"head": ["tilt_right"]})["head"][0][:2] == ("tilt", 1)
    assert span({"gaze": {"to": ["up"]}})["head"] == []


def test_the_presets_are_directions_of_the_eyes_and_the_head():
    """catalog/direction_presets.json: what an avatar does while it waits (idle) and at an event of the app's screen
    (event). Each is a direction the actor takes. One done while waiting wears no feeling (a feeling is acted from a
    message); an event that wants a clear move (a message not sent, an answer waited for) may wear one with an emotion
    motion played whole."""
    presets = acting.DIRECT_PRESETS
    ids = [p["id"] for p in presets]
    assert len(ids) == len(set(ids)) and all(p["label"] for p in presets)
    assert {p["group"] for p in presets} == {"idle", "event", "motion"}
    assert sum(p["group"] == "idle" for p in presets) >= 12, "few things to do while waiting"
    for p in presets:
        clean = clean_direction(p["direct"])
        if p["group"] == "idle":
            assert clean["feel"] is None and not clean["parts"], f"{p['id']} wears a feeling"
        assert p["id"].startswith(p["group"] + "_")
        acted([HELLO, {"who": "me", "direct": p["direct"]}, BYE])  # (and is acted)
    # the motion tab's expressions, each alone: every emotion motion a direction may play has one, which plays it
    motion = {p["id"]: p["direct"] for p in presets if p["group"] == "motion"}
    assert {d["parts"]["gesture"] for d in motion.values() if "parts" in d} == set(acting.DIRECT_GESTURES)
    for id_, direct in motion.items():
        if "parts" in direct:
            perf = acted([HELLO, {"who": "me", "direct": direct}, BYE])
            assert [name for _, name in perf.gestures] == [direct["parts"]["gesture"]], id_
    # (the events made clear by a motion: each plays its motion)
    for id_ in ("event_send_failed", "event_waiting_reply"):
        direct = next(p["direct"] for p in presets if p["id"] == id_)
        perf = acted([HELLO, {"who": "me", "direct": direct}, BYE])
        assert [name for _, name in perf.gestures] == [direct["parts"]["gesture"]], id_
    # while it waits an avatar is not held without end: only an event may be held till it is released
    assert not [p["id"] for p in presets if p["group"] == "idle" and clean_direction(p["direct"])["open"]]
    # an idle one is short: a few seconds, so that a message that comes is not kept waiting behind a long look
    for p in presets:
        if p["group"] == "idle":
            length = span(p["direct"])["end"] - 2.0
            assert 0.8 <= length <= 5.0, f"{p['id']} lasts {length:.1f} s"


def test_the_head_moves_as_the_actors_own_nod_shake_bow_and_tilt():
    perf = acted([HELLO, {"who": "me", "direct": {"head": ["nod", "shake", "tilt_right", "bow"]}}, BYE])
    line = told(perf)
    moves = direction_span(clean_direction(line["direction"]), line["t0"], line["line"])["head"]
    head = perf.layers["head"]
    (_, _, nod), (_, _, shake), (_, _, tilt), (_, _, bow) = moves
    peak = lambda track: max(track, key=lambda kv: abs(kv[1]))  # noqa: E731
    dt, v = peak(acting.NOD)
    # (the head bowed: head_pitch, NOD_GAIN; the listening before may add to it, never less)
    assert head.value("head_pitch", nod + dt) >= v * acting.NOD_GAIN - 1e-6
    dt, v = peak(acting.SHAKE)
    assert head.value("head_turn", shake + dt) == pytest.approx(v, abs=1e-6)
    assert head.value("head_tilt", tilt + 0.35 + acting.DIRECT_TILT_HOLD / 2) == pytest.approx(acting.DIRECT_TILT, abs=1e-6)
    dt, v = peak(acting.BOW)
    assert head.value("head_pitch", bow + dt) == pytest.approx(v, abs=1e-6)
    # ...at rest again when it is over, the mouth still, the other avatar's head as it was
    for ch in ("head_nod", "head_turn", "head_tilt", "head_pitch"):
        assert abs(head.value(ch, line["t1"])) < 1e-6, ch
    assert max(mouth(perf, line["t0"] + k / FPS) for k in range(int((line["t1"] - line["t0"]) * FPS))) < 1e-6
    others = acted([HELLO, {"who": "me", "direct": {"head": ["nod", "shake", "tilt_right", "bow"]}}, BYE], "other")
    mid = (line["t0"] + line["t1"]) / 2
    assert all(abs(others.layers["head"].value(ch, mid)) < 1e-6 for ch in ("head_turn", "head_pitch"))
    assert told(others)["t1"] == line["t1"]
    # never in a frame
    frames = [perf.pose(line["t0"] + k / FPS) for k in range(int((line["t1"] - line["t0"]) * FPS) + 1)]
    step = max(abs(a.get(ch, 0.0) - b.get(ch, 0.0)) for a, b in zip(frames, frames[1:]) for ch in ("head_nod", "head_turn", "head_tilt", "head_pitch"))
    assert step < 0.25, f"the head moves {step:.2f} in a frame"
