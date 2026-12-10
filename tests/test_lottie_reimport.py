"""Lottie 다시 가져오기 (pipeline/lottie_reimport.py): an exported motion Lottie edited in After Effects read back into a
motion. What was not edited stays as it was; what was edited is read from its keys; what cannot be read is said."""
import copy

import pytest

import export_lottie
import lottie_reimport
from lottie_reimport import Unreadable
from rig_model import LINEAR, Track


# ---------------------------------------------------------------- Task 2: a property's keys
def prop_of(track, dims=1):
    if dims == 1:
        return export_lottie.track_prop(track, 1, lambda v: [v], 0)
    return export_lottie.track_prop(track, 3, lambda v: [v[0], v[1], 0], [0, 0, 0])


def test_a_track_written_by_export_lottie_reads_back_as_the_same_track():
    t = Track([(0, 0.0), (6, 12.0), (20, 0.0)], [(0.3, 0, 0.7, 1), (0.42, 0, 0.58, 1)])
    notes = []
    got = lottie_reimport.read_prop(prop_of(t), 1, notes)
    assert got.keys == t.keys and got.eases == t.eases and notes == []


def test_a_two_dimensional_track_reads_back_as_pairs():
    t = Track([(0, [0.0, 0.0]), (10, [3.0, -4.0])], [(0.3, 0, 0.7, 1)])
    got = lottie_reimport.read_prop(prop_of(t, 2), 2, [])
    assert got.keys == t.keys and got.eases == t.eases


def test_a_static_property_reads_as_its_value():
    assert lottie_reimport.read_prop({"a": 0, "k": 15}, 1, []) == 15
    assert lottie_reimport.read_prop({"a": 0, "k": [15]}, 1, []) == 15
    assert lottie_reimport.read_prop({"a": 0, "k": [1, 2, 0]}, 2, []) == [1, 2]


def test_scalar_and_per_dimension_eases_read_the_same():
    a = {"a": 1, "k": [{"t": 0, "s": [0], "o": {"x": 0.3, "y": 0}, "i": {"x": 0.7, "y": 1}}, {"t": 10, "s": [5]}]}
    b = {"a": 1, "k": [{"t": 0, "s": [0], "o": {"x": [0.3], "y": [0]}, "i": {"x": [0.7], "y": [1]}},
                       {"t": 10, "s": [5]}]}
    notes = []
    assert lottie_reimport.read_prop(a, 1, notes).eases == lottie_reimport.read_prop(b, 1, notes).eases == [(0.3, 0, 0.7, 1)]
    assert notes == []


def test_unlike_per_dimension_eases_take_the_first_and_say_so():
    p = {"a": 1, "k": [{"t": 0, "s": [0, 0, 0], "o": {"x": [0.3, 0.1, 0.3], "y": [0, 0, 0]},
                        "i": {"x": [0.7, 0.7, 0.7], "y": [1, 1, 1]}}, {"t": 10, "s": [5, 5, 0]}]}
    notes = []
    got = lottie_reimport.read_prop(p, 2, notes)
    assert got.eases == [(0.3, 0, 0.7, 1)] and notes == ["차원별 이징을 하나로 맞춤"]
    lottie_reimport.read_prop(p, 2, notes)
    assert notes == ["차원별 이징을 하나로 맞춤"]   # (said once)


def test_a_hold_key_holds_until_the_next():
    p = {"a": 1, "k": [{"t": 0, "s": [0], "h": 1}, {"t": 10, "s": [8], "o": {"x": 0.3, "y": 0}, "i": {"x": 0.7, "y": 1}},
                       {"t": 20, "s": [0]}]}
    got = lottie_reimport.read_prop(p, 1, [])
    assert [float(got.value(f)) for f in range(0, 10)] == [0.0] * 10
    assert float(got.value(10)) == 8.0 and float(got.value(20)) == 0.0
    assert got.eases[-1] == (0.3, 0, 0.7, 1)


def test_spatial_tangents_are_dropped_and_said():
    p = {"a": 1, "k": [{"t": 0, "s": [0, 0, 0], "o": {"x": 0.3, "y": 0}, "i": {"x": 0.7, "y": 1},
                        "to": [5, 0, 0], "ti": [-5, 0, 0]}, {"t": 10, "s": [10, 0, 0]}]}
    notes = []
    got = lottie_reimport.read_prop(p, 2, notes)
    assert got.keys == [(0, [0, 0]), (10, [10, 0])] and notes == ["위치 곡선은 직선으로 읽음"]


def test_zero_spatial_tangents_are_not_said():
    p = {"a": 1, "k": [{"t": 0, "s": [0, 0, 0], "o": {"x": 0.3, "y": 0}, "i": {"x": 0.7, "y": 1},
                        "to": [0, 0, 0], "ti": [0, 0, 0]}, {"t": 10, "s": [10, 0, 0]}]}
    notes = []
    lottie_reimport.read_prop(p, 2, notes)
    assert notes == []


def test_an_old_style_last_key_takes_the_previous_end():
    p = {"a": 1, "k": [{"t": 0, "s": [0], "e": [5], "o": {"x": 0.3, "y": 0}, "i": {"x": 0.7, "y": 1}}, {"t": 10}]}
    got = lottie_reimport.read_prop(p, 1, [])
    assert got.keys == [(0, 0), (10, 5)]


@pytest.mark.parametrize("bad", [
    {"a": 1, "k": [{"t": 5, "s": [1]}, {"t": 2, "s": [2]}]},          # out of order
    {"a": 1, "k": [{"t": 2, "s": [1]}, {"t": 2, "s": [2]}]},          # the same time twice
    {"a": 1, "k": [{"t": -1, "s": [1]}]},                             # before 0
    {"a": 1, "k": [{"t": 0, "s": ["NaN"]}]},                          # no number
    {"a": 1, "k": [{"t": 0, "s": [float("inf")]}]},
    {"a": 1, "k": [{"t": 0, "s": [1e9]}]},                            # past VALUE_MAX
    {"a": 1, "k": [{"t": i, "s": [0]} for i in range(lottie_reimport.MAX_KEYS + 1)]},
    {"a": 1, "k": []}, {"a": 1, "k": 3}, {"a": 0, "k": "x"}, "x", None, {"k": [1]},
    {"a": 1, "k": [{"t": 0, "s": [0], "o": {"x": 0.3, "y": 99}, "i": {"x": 0.7, "y": 1}}, {"t": 10, "s": [1]}]},
    {"a": 1, "k": [{"t": 0, "s": [0], "o": {"x": 0.3}, "i": {"x": 0.7, "y": 1}}, {"t": 10, "s": [1]}]},
    {"a": 1, "k": [{"t": 0}, {"t": 10, "s": [1]}]},
    {"a": 1, "k": [{"t": True, "s": [0]}]},
])
def test_a_property_that_is_not_one_is_unreadable(bad):
    with pytest.raises(Unreadable):
        lottie_reimport.read_prop(copy.deepcopy(bad), 1, [])


def test_an_ease_x_past_0_to_1_is_kept_in_it():
    p = {"a": 1, "k": [{"t": 0, "s": [0], "o": {"x": 1.2, "y": 0}, "i": {"x": -0.1, "y": 1}}, {"t": 10, "s": [1]}]}
    assert lottie_reimport.read_prop(p, 1, []).eases == [(1.0, 0, 0.0, 1)]


def test_the_message_of_an_unreadable_property_has_none_of_its_words():
    with pytest.raises(Unreadable) as e:
        lottie_reimport.read_prop({"a": 1, "k": [{"t": 0, "s": ["SECRET_TEXT"]}]}, 1, [])
    assert "SECRET_TEXT" not in str(e.value)


def test_linear_is_a_plain_ease():
    assert LINEAR == (0.0, 0.0, 1.0, 1.0)
