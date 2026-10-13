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
