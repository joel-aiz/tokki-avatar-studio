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
                   "hold": None, "open": False}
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
    d = {"gaze": {"to": ["other", "up"], "natural": False}}
    assert span({**d, "hold": "until released"}) == span(d)
