import re

import numpy as np
import pytest

import accessories as acc

PATH = lambda ids, d: {"d": d, "ids": ids, "element_id": ids[-1], "fill": "#000"}  # noqa: E731


def test_the_studio_config_has_no_errors(catalog):
    config = acc.load()
    assert len(config) == 58
    assert "headwear010" not in config  # the pom-pom hat keeps still
    assert acc.errors(config, catalog) == []


def test_errors_catch_bad_entries(catalog):
    bad = {"nope001": {"spin": {"ids": ["x"]}},
           "item007": {"wobble": {"ids": ["Group 1410081784"]}},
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
    assert acc.pivot("billow", mask) == (14.5, 5.0)  # a cape hangs from the middle of its top
    assert acc.pivot("slosh", mask) == (14.5, 9.5)  # water in a round flask: the circle its bottom is an arc of
    assert acc.pivot("antenna_L", mask) == (19.0, 14.0)  # a rod turns at its foot, where the V meets
    assert acc.pivot("antenna_R", mask) == (10.0, 14.0)


ONCE = {"ear_L", "ear_R", *acc.FLAME_KINDS, *acc.STEAM_KINDS, *acc.SCREEN_KINDS}  # once per motion (done by frame 60), not every 30
STREAM = set(acc.BUBBLE_KINDS + acc.RAIN_KINDS)  # a steady stream: some are on their way at frame 0
HIDDEN_AT_0 = set(acc.GLINT_KINDS)  # out of sight at frame 0 (opacity 0): where it waits does not matter


def test_tracks_loop_every_30_frames_and_start_at_rest():
    m = acc.accessory_motion(120)
    assert set(m.bones) == {f"acc_{k}" for k in acc.KINDS}
    for name, bm in m.bones.items():
        kind = name.removeprefix("acc_")
        # at rest: sparkles and claw marks are not there, ripples are small and clear (their opacity is 0)
        rest_scale = [0, 0] if kind in acc.SPARKLE_KINDS + acc.FLAME_KINDS else \
            [40, 40] if kind in acc.RIPPLE_KINDS else [100, 100]
        for prop, rest in (("rotate", 0), ("scale", rest_scale), ("translate", [0, 0])):
            track = getattr(bm, prop)
            if track is None:
                continue
            if kind not in STREAM | HIDDEN_AT_0:
                assert np.allclose(track.value(0), rest), (name, prop)
            for t in (30, 60, 90, 120) if kind not in ONCE else (60, 90, 120):
                if kind in ONCE:
                    assert np.allclose(track.value(t), rest), (name, t)  # back at rest after its one move
                    continue
                same = (track.value(t) - track.value(0) + 180) % 360 - 180 if prop == "rotate" else track.value(t) - track.value(0)
                assert np.allclose(same, 0), (name, prop, t)  # a whole turn is the same pose
    assert not np.allclose(m.bones["acc_flap_L"].rotate.value(7.5), 0)  # it moves in between
    for name, track in m.opacity.items():
        at0 = track.value(0)
        kind = name.removeprefix("acc_")
        assert (kind in STREAM or at0 == 0) and all(
            np.isclose(track.value(t), at0) for t in ((60, 90, 120) if kind in ONCE else (30, 60, 90, 120))), name
    shown = [[t for t in range(60) if m.opacity[f"acc_{k}"].value(t) > 0] for k in acc.POWER_KINDS]
    assert all(a[-1] < b[0] for a, b in zip(shown, shown[1:])) and not any(t > 45 for ts in shown for t in ts)
    left, right = (max(range(60), key=lambda t: abs(m.bones[f"acc_ear_{s}"].rotate.value(t))) for s in "LR")
    assert left < right  # one ear, then the other
    assert max(m.opacity["acc_ripple_1"].value(t) for t in range(15)) > 0
    peaks = [max(range(30), key=lambda t: m.bones[f"acc_{k}"].scale.value(t)[0]) for k in acc.SPARKLE_KINDS]
    assert peaks == sorted(peaks) and len(set(peaks)) == acc.SPARKLES  # the sparkles take turns


def test_sparkles_are_drawn_around_the_far_end_from_the_hand():
    stick = PATH(["wand", "stick"], "M100 500L200 540L204 530L104 490Z")  # the far end is at x ~ 100
    rules = {"swing": {"ids": ["wand"]}, "sparkle": {"around": "swing", "layer": "front"}}
    out = acc.split([stick], rules, "front", hands={"L": (210, 540), "R": (400, 540)})
    assert [(n, k) for n, k, _ in out] == [("front_swing", "swing")] + [
        (f"front_{k}", k) for k in acc.SPARKLE_KINDS]
    for _, _, (star,) in out[1:]:
        xs = [float(v) for v in re.findall(r"[ML]([\d.]+) ", star["d"])]
        assert max(xs) < 150  # around the far end, not the hand
    assert acc.split([stick], rules, "back", hands={"L": (210, 540)}) == [("back_swing", "swing", [stick])]  # no sparkles


def test_removed_kinds_are_gone():
    assert "spin_y" not in acc.KINDS and "scratch_1" not in acc.KINDS
    assert "scratch" not in acc.GENERATED and "scratch" not in acc.GENERATORS


def test_stars_turn_only_a_little():
    m = acc.accessory_motion(30)
    for k in acc.TWINKLE_KINDS:
        turn = max(abs(float(m.bones[f"acc_{k}"].rotate.value(t))) for t in range(31))
        assert turn == pytest.approx(acc.TWINKLE_TURN) and acc.TWINKLE_TURN == 3


def test_the_glint_sweeps_slowly_one_way_and_comes_back_unseen():
    m = acc.accessory_motion(30)
    x = [float(m.bones["acc_glint_1"].translate.value(t)[0]) for t in range(31)]
    o = [float(m.opacity["acc_glint_1"].value(t)) for t in range(31)]
    assert x[:25] == sorted(x[:25])  # one way over 24 frames
    assert x[0] == pytest.approx(-acc.GLINT_TRAVEL) and x[24] == pytest.approx(acc.GLINT_TRAVEL)
    assert o[12] == 100 and all(v == 0 for v in o[24:])  # seen on the way, not on the way back


def test_bubbles_come_in_bursts():
    m = acc.accessory_motion(30)
    seen = [t for t in range(30) if any(m.opacity[f"acc_{k}"].value(t) > 0 for k in acc.BUBBLE_KINDS)]
    assert seen[0] <= 1 and max(seen) <= 23  # a burst, then a rest until the next period


def test_raindrops_are_drawn_under_the_cloud():
    cloud = PATH(["cloud"], "M100 100L200 100L200 140L100 140Z")
    rules = {"float": {"ids": ["cloud"]}, "drip": {"around": "float", "layer": "headitem"}}
    out = acc.split([cloud], rules, "headitem", hands={"L": (0, 0)})
    assert [n for n, _, _ in out] == ["headitem_float"] + [f"headitem_{k}" for k in acc.DRIP_KINDS]
    for _, _, (drop,) in out[1:]:
        x0, y0, x1, y1 = acc._bbox([drop])
        assert 100 < x0 and x1 < 200 and y0 >= 140  # under the cloud, within its width


def test_the_cloud_drips_a_few_then_rests():
    m = acc.accessory_motion(30)
    shown = [[t for t in range(30) if m.opacity[f"acc_{k}"].value(t) > 0] for k in acc.DRIP_KINDS]
    assert [ts[0] for ts in shown] == sorted(ts[0] for ts in shown)  # one after another
    assert max(t for ts in shown for t in ts) <= 22  # then none to the period's end
    y = [float(m.bones["acc_drip_1"].translate.value(t)[1]) for t in range(14)]
    assert y == sorted(y) and y[-1] > 20  # falling


def test_the_fan_rocks_a_little():
    m = acc.accessory_motion(30)
    assert max(abs(float(m.bones["acc_fan"].rotate.value(t))) for t in range(31)) == pytest.approx(5, abs=0.05)
    assert acc.PIVOTS["fan"] == "parent"  # from the hand holding it


def test_rings_pulse_outward_in_turn():
    m = acc.accessory_motion(30)
    size = {k: [float(m.bones[f"acc_{k}"].scale.value(t)[0]) for t in range(31)] for k in acc.PULSE_KINDS}
    peaks = [max(range(31), key=lambda t: size[k][t]) for k in acc.PULSE_KINDS]
    assert peaks == sorted(peaks) and len(set(peaks)) == len(peaks)  # inner ring first, outward
    assert all(max(s) == pytest.approx(108, abs=0.1) and min(s) == pytest.approx(100) for s in size.values())
    assert all(abs(a - b) < 3 for s in size.values() for a, b in zip(s, s[1:]))  # gently, no jumps


def test_the_sword_shakes_up_and_down_twice_smoothly():
    m = acc.accessory_motion(30)
    turn = [float(m.bones["acc_shake"].rotate.value(t / 2)) for t in range(61)]
    assert max(turn) == pytest.approx(8, abs=0.1) and min(turn) == pytest.approx(-8, abs=0.1)
    ups = sum(1 for a, b, c in zip(turn, turn[1:], turn[2:]) if b > a and b >= c)
    assert ups == 2  # twice a second, never still
    assert acc.PIVOTS["shake"] == "parent"


def test_the_cape_billows():
    m = acc.accessory_motion(30)
    s = [m.bones["acc_billow"].scale.value(t) for t in range(31)]
    assert max(v[0] for v in s) == pytest.approx(103, abs=0.1) and min(v[1] for v in s) == pytest.approx(98.5, abs=0.1)
    assert all((v[0] - 100) * (v[1] - 100) <= 0 for v in s)  # wider as it gets shorter: filled by the wind
    widths = [float(v[0]) for v in s]
    peaks = sum(1 for a, b, c in zip(widths, widths[1:], widths[2:]) if b > a and b >= c)
    assert peaks == 1  # very slowly: once a second, the slowest that loops in every motion


def test_the_water_sloshes_gently():
    m = acc.accessory_motion(30)
    turn = [float(m.bones["acc_slosh"].rotate.value(t)) for t in range(31)]
    assert 3.5 < max(map(abs, turn)) < 5.5  # a slight tilt of the surface
    assert all(abs(a - b) < 1.5 for a, b in zip(turn, turn[1:]))
    assert turn[0] == pytest.approx(0) and turn[30] == pytest.approx(0, abs=1e-9)


def test_the_rocket_fires_once_then_goes_out():
    m = acc.accessory_motion(120)
    for k in acc.FLAME_KINDS:
        size = [float(m.bones[f"acc_{k}"].scale.value(t)[1]) for t in range(121)]
        assert size[0] == 0 and max(size[:8]) >= 100  # lit at once
        burning = size[6:24]
        assert min(burning) > 80 and len({round(s) for s in burning}) > 3  # flickering while it burns
        assert all(s == 0 for s in size[34:])  # out, until the motion starts again


def test_the_flame_is_drawn_out_of_the_far_end_from_the_nose():
    body = PATH(["rocket", "body"], "M0 40L100 40L100 60L0 60Z")  # nose on the left: fires to the right
    nose = PATH(["rocket", "nose"], "M0 40L10 40L10 60L0 60Z")
    rules = {"flame": {"layer": "back", "of": ["body"], "from": ["nose"]}}
    out = acc.split([body, nose], rules, "back", hands={"L": (0, 0)})
    flames = [ps for n, k, ps in out if k in acc.FLAME_KINDS]
    assert len(flames) == len(acc.FLAME_KINDS)
    for ps in flames:
        x0, y0, x1, y1 = acc._bbox(ps)
        assert 95 <= x0 <= 100 and x1 > 115 and abs((y0 + y1) / 2 - 50) < 1  # from the tail's middle, outward


def test_one_shape_is_cut_in_the_middle_for_each_side():
    v = PATH(["hat", "v"], "M0 0L10 0L50 40L90 0L100 0L50 50Z")  # two rods joined at the foot
    rules = {"antenna_L": {"ids": ["v"], "side": "L", "cut": True},
             "antenna_R": {"ids": ["v"], "side": "R", "cut": True}}
    out = {k: ps for _, k, ps in acc.split([v], rules, "hood", mid_x=50)}
    assert set(out) == {"antenna_L", "antenna_R"}  # nothing left over
    lx0, ly0, lx1, ly1 = acc._bbox(out["antenna_L"])
    rx0, ry0, rx1, ry1 = acc._bbox(out["antenna_R"])
    assert (lx0, lx1, rx0, rx1, ly1, ry1) == pytest.approx((0, 50, 50, 100, 50, 50))
    assert acc.split([v], {"antenna_L": {"ids": ["v"], "side": "L"}}, "hood", mid_x=50)[0][1] is None  # no cut: whole


def test_the_right_antenna_closes_in_step_by_step_like_a_machine():
    m = acc.accessory_motion(30)
    assert m.bones["acc_antenna_L"].rotate is None  # the left rod stays put
    turn = [-float(m.bones["acc_antenna_R"].rotate.value(t)) for t in range(31)]  # in: counterclockwise
    steps = [b - a for a, b in zip(turn, turn[1:])]
    assert sum(1 for s in steps if s == 0) >= 12  # it stops and holds between moves
    assert len({round(v, 3) for v in turn if v > 0}) >= 2 and max(turn) == pytest.approx(12)  # in two clicks
    moving = [abs(s) for s in steps if s]
    assert max(moving) - min(moving) < 1.5  # at an even speed: no easing in or out


def test_signal_arcs_are_drawn_at_each_antenna_tip():
    v = PATH(["hat", "v"], "M0 0L10 0L50 40L90 0L100 0L50 50Z")
    dome = PATH(["hat", "dome"], "M40 45L60 45L60 52L40 52Z")
    rules = {"antenna_L": {"ids": ["v"], "side": "L", "cut": True},
             "antenna_R": {"ids": ["v"], "side": "R", "cut": True},
             "signal_L": {"around": "antenna_L", "layer": "hood", "from": ["dome"]},
             "signal_R": {"around": "antenna_R", "layer": "hood", "from": ["dome"]}}
    out = {k: ps for _, k, ps in acc.split([v, dome], rules, "hood", mid_x=50, hands={"L": (0, 0)})}
    for side, tip in (("L", (5, 0)), ("R", (95, 0))):
        for k in (f"signal_{side}_1", f"signal_{side}_2"):
            x0, y0, x1, y1 = acc._bbox(out[k])
            assert np.hypot((x0 + x1) / 2 - tip[0], (y0 + y1) / 2 - tip[1]) < 25, k  # at the tip, off the rod


def test_signals_blink_while_the_antennas_hold():
    m = acc.accessory_motion(30)
    for side in "LR":
        inner = [float(m.opacity[f"acc_signal_{side}_1"].value(t)) for t in range(31)]
        outer = [float(m.opacity[f"acc_signal_{side}_2"].value(t)) for t in range(31)]
        turn = [float(m.bones["acc_antenna_R"].rotate.value(t)) for t in range(31)]  # the rod being tuned
        assert inner[0] == outer[0] == 0 and inner.index(100) < outer.index(100)  # inner first, then outer
        assert all(turn[t] == turn[t + 1] for t in range(30) if outer[t] == 100)  # received while held still


def test_a_dark_band_rolls_slowly_up_the_screen_now_and_then():
    m = acc.accessory_motion(120)
    y = [float(m.bones["acc_screen_1"].translate.value(t)[1]) for t in range(121)]
    seen = [t for t in range(121) if m.opacity["acc_screen_1"].value(t) > 0]
    assert seen == list(range(seen[0], seen[-1] + 1)) and seen[-1] < 60  # once a motion, over within the shortest
    assert seen[-1] - seen[0] >= 40  # slowly
    up = [y[t] for t in seen]
    assert up == sorted(up, reverse=True) and up[0] - up[-1] > 0.8 * acc.SCREEN_ROLL  # upward, across the screen


def test_the_rolling_band_is_drawn_across_the_bottom_of_the_screen():
    screen = PATH(["tv", "screen"], "M10 10L290 10L290 250L10 250Z")  # a screen as tall as the TV hat's
    out = acc.split([screen], {"screen": {"layer": "hood", "of": ["screen"]}}, "hood", hands={"L": (0, 0)})
    (band,) = [ps for _, k, ps in out if k == "screen_1"]
    x0, y0, x1, y1 = acc._bbox(band)
    assert 10 < x0 < 30 and 270 < x1 < 290  # the screen's width, clear of its corners
    assert y1 < 250 and y0 - acc.SCREEN_ROLL > 10  # starts inside at the bottom, ends inside at the top
    assert {p["fill"] for p in band} == {"#000000"}


def test_steam_rises_slowly_once_a_motion():
    m = acc.accessory_motion(120)
    starts = []
    for k in acc.STEAM_KINDS:
        seen = [t for t in range(121) if m.opacity[f"acc_{k}"].value(t) > 0]
        assert seen and seen == list(range(seen[0], seen[-1] + 1)), k  # one puff, not a stream
        assert seen[-1] - seen[0] >= 36 and seen[-1] < 60, k  # slowly, and gone within the shortest motion
        starts.append(seen[0])
    assert starts == sorted(starts) and starts[0] < starts[1]  # one after the other


def test_the_nose_sniffs_twice_then_rests():
    m = acc.accessory_motion(30)
    width = [float(m.bones["acc_sniff"].scale.value(t)[0]) for t in range(31)]
    height = [float(m.bones["acc_sniff"].scale.value(t)[1]) for t in range(31)]
    peaks = [t for t in range(1, 30) if width[t] > width[t - 1] and width[t] >= width[t + 1]]
    assert len(peaks) == 2 and 6 <= peaks[1] - peaks[0] <= 12  # two sniffs, unhurried
    start = next(t for t in range(30) if width[t] > 100)
    assert peaks[0] - start >= 2  # each swells over a few frames, not in a blink
    assert all(w == pytest.approx(100) for w in width[peaks[1] + 4:])  # then still for the rest of the second
    assert max(width) >= 115 and min(height) <= 90  # flaring clearly wider, flatter
    lift = [float(m.bones["acc_sniff"].translate.value(t)[1]) for t in range(31)]
    assert min(lift) < -2 and lift[0] == 0  # the nose lifts a little as it sniffs


def test_tail_sway_is_added_to_the_motions_tail_bend():
    import motions as motion_defs
    m = motion_defs.idle()
    before = [float(m.bones["tail0"].rotate.value(t)) for t in range(0, 91, 5)]
    swayed = acc.with_tail_sway(m)
    sway = acc.tail_sway(m.frames)
    for bone in ("tail0", "tail1"):
        for t in (0, 7, 22, 45):
            assert float(swayed.bones[bone].rotate.value(t)) == pytest.approx(
                float(m.bones[bone].rotate.value(t)) + float(sway[bone].value(t)), abs=1e-6), (bone, t)
    assert swayed.bones["head"] is m.bones["head"]  # the rest as it was
    assert [float(m.bones["tail0"].rotate.value(t)) for t in range(0, 91, 5)] == before  # the motion untouched
    assert max(abs(float(sway["tail0"].value(t))) for t in range(31)) == pytest.approx(3, abs=0.05)
    assert max(abs(float(sway["tail1"].value(t))) for t in range(31)) == pytest.approx(5, abs=0.05)
    for bone, track in sway.items():
        assert float(track.value(0)) == pytest.approx(float(track.value(90))), bone  # loops


def test_tail_sway_takes_no_settings_and_is_for_back_items(catalog):
    assert acc.errors({"backitem019": {"tailsway": {}}}, catalog) == []
    bad = {"backitem019": {"tailsway": {"ids": ["x"]}}, "headitem012": {"tailsway": {}}}
    assert len(acc.errors(bad, catalog)) == 2


def test_split_leaves_a_tail_sway_item_whole():
    ps = [PATH(["tail"], "M0 0L1 1")]
    assert acc.split(ps, {"tailsway": {}}, "back_bditem") == [("back_bditem", None, ps)]


def test_the_ears_say_a_few_feelings_a_little():
    """The feelings move an animal hood's ears their own way (motions.ears) in place of the flick; idle, talk,
    wave, wink, tease, nod, shake and look_around leave them to it. A help to the face: small, at rest at both ends."""
    import motions as motion_defs
    own = {}
    for make in motion_defs.ALL:
        m = make()
        for bone in ("acc_ear_L", "acc_ear_R"):
            bm = m.bones.get(bone)
            if bm is None:
                continue
            own.setdefault(m.name, set()).add(bone)
            for f in (0, m.frames):
                assert (bm.rotate is None or abs(float(bm.rotate.value(f))) < 0.01) and \
                    (bm.scale is None or list(bm.scale.value(f)) == [100, 100]), (m.name, bone, f)
            for f in range(m.frames + 1):
                assert bm.rotate is None or abs(float(bm.rotate.value(f))) <= 15.01, (m.name, bone, f)
                assert bm.scale is None or 90 <= float(bm.scale.value(f)[1]) <= 115, (m.name, bone, f)
    plain = {"idle", "talk", "wave", "sway", "wink", "tease", "nod", "shake", "look_around", "listen", "awkward"}
    assert own == {m.name: {"acc_ear_L", "acc_ear_R"} for m in (make() for make in motion_defs.ALL)
                   if m.name not in plain}


# ---------------------------------------------------------------- an item's own moves (the studio's 아이템 tab)
WING = {"u_backitem004_1": {"ids": ["Union"], "side": "L",
                            "move": {"type": "swing", "amount": 8, "from": 0, "to": 20, "pivot": "right"}}}


def test_an_items_own_move_is_cleaned_within_its_limits():
    fixes = []
    got = acc.clean_move({"type": "swing", "amount": 40, "from": -3, "to": 50, "count": 9}, fixes)
    assert got == {"type": "swing", "amount": 15, "from": 0, "to": 30, "count": 1, "once": False, "pivot": "bottom",
                   "reverse": False}
    assert len(fixes) == 5  # (the count cut to 3, then to the one time of 20 frames a swing has room for)
    fixes = []
    assert acc.clean_move({"type": "float", "from": 10, "to": 12, "count": 2, "once": True}, fixes) == \
        {"type": "float", "amount": 5, "from": 10, "to": 20, "count": 1, "once": True, "pivot": "center", "reverse": False}
    assert len(fixes) == 2  # (the end pulled out to the type's span, then the count it leaves room for)
    for bad in ("swing", {"type": "spin"}, {"type": "swing", "amount": "8"}, {"type": "swing", "from": 1.5},
                {"type": "swing", "pivot": "middle"}, {"type": "swing", "speed": 2}, {"type": "swing", "once": 1},
                {"type": "swing", "reverse": "yes"}):
        with pytest.raises(ValueError):
            acc.clean_move(bad, [])
    fixes = []
    got = acc.clean_move(got, fixes)
    assert fixes == [] and acc.clean_move(got, []) == got  # (cleaned again: as it was)


@pytest.mark.parametrize("kind", list(acc.MOVES))
@pytest.mark.parametrize("once", [False, True])
def test_an_items_own_move_starts_and_ends_at_rest_and_stays_within_its_span(kind, once):
    span = acc.MOVES[kind]["span"]
    to = min(4 + 2 * span, 26 if not once else 60)
    move = acc.clean_move({"type": kind, "from": 4, "to": to, "count": 2, "once": once}, [])
    assert move["count"] == (to - 4) // span
    values = [acc.move_value(move, t) for t in range(0, 121)]
    assert values[0] == 0 and values[4] == 0 and values[to] == pytest.approx(0, abs=1e-9)
    assert all(v == 0 for v in values[to + 1:30]) and max(abs(v) for v in values[4:to + 1]) > 0.9
    if once:
        assert all(v == 0 for v in values[to + 1:])
    else:
        assert values[30:60] == values[0:30]
    # each time eased in and out: no frame moves it more than about a third of its way
    assert max(abs(b - a) for a, b in zip(values, values[1:])) < 0.4


def test_an_items_own_kind_moves_its_parts_as_its_settings_say(catalog):
    with acc.overridden({"backitem004": WING}):
        assert acc.load()["backitem004"] == WING and acc.errors({"backitem004": WING}, catalog) == []
        bones = acc.tracks(acc.PERIOD)
        assert acc.pivot_rule("u_backitem004_1") == "right"
        turn = bones["acc_u_backitem004_1"].rotate
        assert turn.value(0) == 0 and turn.value(acc.PERIOD) == pytest.approx(0, abs=1e-9)
        assert max(abs(float(turn.value(t))) for t in range(31)) == pytest.approx(8, abs=0.1)
        assert "acc_u_backitem004_1" not in acc.opacity(acc.PERIOD)
        assert "u_backitem004_1" not in acc.once_kinds()
    flipped = {k: {**r, "move": {**r["move"], "reverse": True}} for k, r in WING.items()}
    with acc.overridden({"backitem004": flipped}):  # (the other way: a pair's other side)
        other = acc.tracks(acc.PERIOD)["acc_u_backitem004_1"].rotate
        assert all(float(other.value(t)) == pytest.approx(-float(turn.value(t))) for t in range(31))
    assert "backitem004" not in acc.load() or acc.load()["backitem004"] != WING  # (the block over: the file's)
    blink = {"u_backitem004_1": {"ids": ["Union"], "move": {"type": "blink", "amount": 50, "once": True}}}
    with acc.overridden({"backitem004": blink}):
        assert "u_backitem004_1" in acc.once_kinds()
        fade = acc.opacity(acc.ONCE_FRAMES)["acc_u_backitem004_1"]
        assert fade.value(0) == 100 and min(float(fade.value(t)) for t in range(61)) == pytest.approx(50, abs=0.1)
    with acc.overridden({"backitem004": {}}):
        assert "backitem004" not in acc.load()


def test_an_items_own_kind_is_checked(catalog):
    bad = {"backitem004": {"u_backitem009_1": {"ids": ["Union"], "move": {"type": "swing"}},
                           "u_backitem004_2": {"ids": ["Union"], "move": {"type": "swing", "amount": 99}},
                           "u_backitem004_3": {"ids": ["Union"], "move": {"type": "spin"}},
                           "u_backitem004_4": {"ids": ["Nope"], "move": {"type": "swing"}}}}
    assert len(acc.errors(bad, catalog)) == 4
