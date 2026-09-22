import numpy as np

import accessories as acc

PATH = lambda ids, d: {"d": d, "ids": ids, "element_id": ids[-1], "fill": "#000"}  # noqa: E731


def test_the_studio_config_has_no_errors(catalog):
    config = acc.load()
    assert len(config) == 18
    assert acc.errors(config, catalog) == []


def test_errors_catch_bad_entries(catalog):
    bad = {"nope001": {"spin": {"ids": ["x"]}},
           "item007": {"wiggle": {"ids": ["Group 1410081784"]}},
           "item010": {"flicker": {"ids": ["No Such Id"]}},
           "backitem004": {"flap_L": {"ids": ["Union"], "side": "middle"}}}
    assert len(acc.errors(bad, catalog)) == 4


def test_split_keeps_order_and_splits_sides():
    p1 = PATH(["item", "a"], "M0 0L1 1")
    p2 = PATH(["item", "b"], "M300 0L301 1M100 0L101 1")  # right subpath, then left
    p3 = PATH(["item", "c"], "M5 5L6 6")
    rules = {"ear_L": {"ids": ["b"], "side": "L"}, "spin": {"ids": ["a"]}}
    out = acc.split([p1, p2, p3], rules, "hood")
    assert [(n, k, [q["d"] for q in ps]) for n, k, ps in out] == [
        ("hood_spin", "spin", ["M0 0L1 1"]),
        ("hood_ear_L", "ear_L", ["M100 0L101 1"]),
        ("hood", None, ["M300 0L301 1", "M5 5L6 6"])]


def test_split_numbers_parts_that_come_back():
    ps = [PATH(["i", "a"], "M0 0L1 1"), PATH(["i", "x"], "M0 0L1 1"), PATH(["i", "a"], "M0 0L1 1")]
    names = [n for n, _, _ in acc.split(ps, {"spin": {"ids": ["a"]}}, "k")]
    assert names == ["k_spin", "k", "k_spin_2"]


def test_split_honours_layer():
    ps = [PATH(["i", "a"], "M0 0L1 1")]
    assert acc.split(ps, {"spin": {"ids": ["a"], "layer": "front"}}, "back") == [("back", None, ps)]


def test_pivots():
    mask = np.zeros((20, 30), bool)
    mask[5:15, 10:20] = True  # x 10..19, y 5..14
    assert acc.pivot("flap_L", mask) == (19.0, 9.5)
    assert acc.pivot("flap_R", mask) == (10.0, 9.5)
    assert acc.pivot("ear_L", mask) == (14.5, 14.0)
    assert acc.pivot("spin", mask) == (14.5, 9.5)


def test_tracks_loop_every_30_frames_and_start_at_rest():
    m = acc.accessory_motion(120)
    assert set(m.bones) == {f"acc_{k}" for k in acc.KINDS}
    for name, bm in m.bones.items():
        for prop, rest in (("rotate", 0), ("scale", [100, 100])):
            track = getattr(bm, prop)
            if track is None:
                continue
            assert np.allclose(track.value(0), rest), (name, prop)
            for t in (30, 60, 90, 120):
                same = (track.value(t) - track.value(0) + 180) % 360 - 180 if prop == "rotate" else track.value(t) - track.value(0)
                assert np.allclose(same, 0), (name, prop, t)  # a whole turn is the same pose
    assert not np.allclose(m.bones["acc_flap_L"].rotate.value(7.5), 0)  # it moves in between
