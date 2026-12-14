"""Hair that bends at its ends (pipeline/hair_motion.py): the roots stay on the head, the ends follow the head a beat
late and settle, and a gust of wind blows once a motion; each hair's settings in catalog/hair_motion.json (a copy of
the tests' own here)."""
import json
import math
import os
import time

import numpy as np
import pytest

import hair_motion
import motions as motion_defs
from rig_model import BoneMotion, Motion, Track
from svg_to_lottie import bezier_points, load_svg_paths

ROOT = hair_motion.ROOT
MOTIONS = {m.name: m for m in (make() for make in motion_defs.ALL)}
OFF = {"front": {"follow": "off", "wind": None}, "back": {"follow": "off", "wind": None}}


@pytest.fixture
def hairs(tmp_path, monkeypatch):
    path = tmp_path / "hair_motion.json"
    path.write_text("{}\n")
    monkeypatch.setattr(hair_motion, "HAIR_MOTION", path)
    monkeypatch.setitem(os.environ, "AVATAR_HAIR_MOTION", str(path))
    return path


def part_points(part):
    """The rest points (vertices) of a rig part, canvas px, as the rig draws them."""
    paths = load_svg_paths(ROOT / part["svg"])
    return np.concatenate([bezier_points(s)[:, 0] for p in paths for s in p["subpaths"]]) + [part["x"], part["y"]]


def all_points(part):
    """Every point of a part (vertices and handles), canvas px, per path: [(N, 2)]."""
    return [np.concatenate([bezier_points(s).reshape(-1, 2) for s in p["subpaths"]]) + [part["x"], part["y"]]
            for p in load_svg_paths(ROOT / part["svg"])]


def bent(rig, motion, name):
    """[(frames + 1, N, 2) per path] of a part's points over the motion, as its skin bends them."""
    part = next(p for p in rig.parts if p["name"] == name)
    skin = rig.skins[name]
    frames = tuple(range(motion.frames + 1))
    return [skin.deform_frames(rig, motion, frames, pts) for pts in all_points(part)], all_points(part)


# ---------------------------------------------------------------- settings
def test_settings_default_and_fill(hairs):
    assert hair_motion.settings_for("hair017") == hair_motion.DEFAULT
    hair_motion.save_settings("hair017", {"back": {"follow": "strong"}})
    got = hair_motion.settings_for("hair017")
    assert got["back"] == {"follow": "strong", "wind": None} and got["front"] == hair_motion.DEFAULT["front"]
    assert json.loads(hairs.read_text()) == {"hair017": got}
    hair_motion.save_settings("hair017", hair_motion.DEFAULT)
    assert hair_motion.load() == {}
    got["back"]["follow"] = "weak"  # (a copy: what load gives is not changed by its caller)
    assert hair_motion.settings_for("hair017") == hair_motion.DEFAULT


def test_overridden_settings_win_inside_the_block_only(hairs):
    with hair_motion.overridden({"hair017": {"front": {"wind": "weak"}}}):
        assert hair_motion.settings_for("hair017")["front"] == {"follow": "normal", "wind": "weak"}
    assert hair_motion.settings_for("hair017") == hair_motion.DEFAULT


def test_wrong_settings_are_named(catalog):
    for bad in ({"side": {}}, {"front": {"follow": "big"}}, {"front": {"wind": "off"}}, {"front": {"speed": 1}},
                {"front": []}, []):
        with pytest.raises(ValueError):
            hair_motion.clean_settings(bad)
    errors = hair_motion.errors({"top005": {}, "hair017": {"front": {"follow": "big"}}, "hair014": {}}, catalog)
    assert len(errors) == 2 and any("top005" in e for e in errors) and any("hair017" in e for e in errors), errors


def test_the_studio_hair_settings_have_no_errors(catalog):
    """catalog/hair_motion.json as the studio keeps it: a value a hand mistyped would only make the hair move as by
    default, unseen (settings_for)."""
    assert hair_motion.errors(hair_motion.load(hair_motion.HAIR_MOTION), catalog) == []


def test_the_fragment_tag_changes_with_the_settings_and_version(monkeypatch):
    a = hair_motion.fragment_tag(hair_motion.DEFAULT)
    assert a == hair_motion.fragment_tag({})  # (the defaults filled in)
    assert a != hair_motion.fragment_tag({"back": {"wind": "weak"}})
    monkeypatch.setattr(hair_motion, "VERSION", hair_motion.VERSION + 1)
    assert a != hair_motion.fragment_tag(hair_motion.DEFAULT)


# ---------------------------------------------------------------- where it bends
def test_the_face_box_is_the_sample_faces(item_rigs):
    _, rig, _, _ = item_rigs("hair", "hair017")
    face = part_points(next(p for p in rig.parts if p["name"] == "face"))
    assert np.allclose([*face.min(0), *face.max(0)], hair_motion.FACE_BOX, atol=1.0)


def test_spans_read_from_the_catalog_match_the_rigs(catalog, item_rigs):
    for item in ("hair017", "hair014", "hair035"):
        _, rig, _, _ = item_rigs("hair", item)
        read = hair_motion.catalog_points(catalog, item)
        for part in rig.parts:
            if part["name"] not in ("front_hair", "core_hair", "back_hair"):
                continue
            a, b = hair_motion.span(part["name"], read[part["name"]]), hair_motion.span(part["name"], part_points(part))
            assert (a is None) == (b is None), (item, part["name"])
            if a:
                assert all(abs(a[k] - b[k]) <= 0.5 for k in a), (item, part["name"], a, b)


def test_short_hair_has_nothing_to_bend(catalog):
    assert hair_motion.parts_of(hair_motion.catalog_points(catalog, "hair005")) == {}
    long = hair_motion.parts_of(hair_motion.catalog_points(catalog, "hair017"))
    assert long["back"] == ["back_hair"] and "front_hair" in long["front"]


def test_the_moving_hairs_are_those_that_bend_and_are_not_turned_off(catalog, hairs):
    """The studio's 「모션」 badge on a hair (catalog_rig.store_info "hairMotion"): a hair too short to bend, or with
    every part it bends turned off, does not move; the others with their parts that move and how."""
    got = hair_motion.moving_hairs(catalog)
    assert got["hair017"] == hair_motion.DEFAULT
    assert "hair005" not in got and "hair012" not in got  # (too short to bend)
    assert len(got) == 35, sorted(got)
    hair_motion.save_settings("hair017", {"front": {"follow": "off"}, "back": {"follow": "strong", "wind": "weak"}})
    assert hair_motion.moving_hairs(catalog)["hair017"] == {"back": {"follow": "strong", "wind": "weak"}}
    hair_motion.save_settings("hair017", OFF)
    assert "hair017" not in hair_motion.moving_hairs(catalog)


# ---------------------------------------------------------------- how it moves
def test_roots_stay_and_ends_rest_at_both_ends(item_rigs):
    _, rig, _, owned = item_rigs("hair", "hair017")
    tease = MOTIONS["tease"]
    got_rig, got = hair_motion.with_hair(rig, owned, tease, hair_motion.DEFAULT)
    moved = 0.0
    for name in ("front_hair", "back_hair"):
        root = got_rig.bones[f"{name}_mid"].pivot[1]
        for frames, rest in zip(*bent(got_rig, got, name)):
            still = rest[:, 1] < root
            assert np.abs(frames[:, still] - rest[still]).max(initial=0) < 1e-6, name
            assert np.abs(frames[0] - rest).max() < 1e-6 and np.abs(frames[-1] - rest).max() < 1e-6, name
            moved = max(moved, float(np.abs(frames - rest).max()))
    assert moved > 2, moved


def test_the_given_rig_and_motion_are_not_changed(item_rigs):
    _, rig, _, owned = item_rigs("hair", "hair017")
    tease = MOTIONS["tease"]
    bones, skins, tracks = dict(rig.bones), dict(rig.skins), dict(tease.bones)
    got_rig, got = hair_motion.with_hair(rig, owned, tease, hair_motion.DEFAULT)
    assert got_rig is not rig and got is not tease and "front_hair_mid" in got_rig.bones
    assert rig.bones == bones and rig.skins == skins and tease.bones == tracks
    assert hair_motion.with_hair(rig, owned, tease, OFF) == (rig, tease)
    assert hair_motion.moves(hair_motion.DEFAULT) and not hair_motion.moves(OFF)


def tip_lag(rig, owned, motion, settings, name="back_hair"):
    _, got = hair_motion.with_hair(rig, owned, motion, settings)
    mid, tip = got.bones[f"{name}_mid"].translate, got.bones[f"{name}_tip"].translate
    return np.array([mid.value(f) + tip.value(f) for f in range(motion.frames + 1)])


def test_strength_scales_the_follow(item_rigs):
    _, rig, _, owned = item_rigs("hair", "hair017")
    most = [float(np.abs(tip_lag(rig, owned, MOTIONS["tease"], {"back": {"follow": s}})).max())
            for s in ("weak", "normal", "strong")]
    assert most[0] < most[1] < most[2], most


def test_wind_blows_once_and_rests(item_rigs):
    _, rig, _, owned = item_rigs("hair", "hair017")
    idle = MOTIONS["idle"]
    t = idle.frames
    most = []
    for s in ("weak", "normal", "strong"):
        lag = tip_lag(rig, owned, idle, {"front": {"follow": "off"}, "back": {"follow": "off", "wind": s}})
        assert np.abs(lag[: int(0.1 * t)]).max() == 0 and np.abs(lag[math.ceil(0.9 * t) + 5:]).max() == 0, s
        assert lag[t // 2, 0] > 0, s  # (blown to the screen's right)
        most.append(float(np.abs(lag).max()))
    assert most[0] < most[1] < most[2], most


def test_every_path_of_a_many_pieced_hair_bends_alike(item_rigs):
    for item, name in (("hair034", "front_hair"), ("hair014", "back_hair")):
        _, rig, _, owned = item_rigs("hair", item)
        got_rig, got = hair_motion.with_hair(rig, owned, MOTIONS["tease"], hair_motion.DEFAULT)
        root = got_rig.bones[f"{name}_mid"].pivot[1]
        paths = list(zip(*bent(got_rig, got, name)))
        assert len(paths) > 1, item
        for frames, rest in paths:
            if (rest[:, 1] > root + 5).any():
                assert np.abs(frames - rest).max() > 0.05, (item, name)


def test_a_long_motion_is_followed_quickly(item_rigs):
    _, rig, _, owned = item_rigs("hair", "hair017")
    long = Motion("long", 30, 1800, bones={"head": BoneMotion(rotate=Track.sampled(lambda f: 5 * math.sin(f / 9), 1800, 2))})
    started = time.perf_counter()
    _, got = hair_motion.with_hair(rig, owned, long, hair_motion.DEFAULT)
    assert time.perf_counter() - started < 1.5
    assert "back_hair_tip" in got.bones


def test_a_long_motion_bakes_quickly(item_rigs):
    """An acted script runs thousands of frames and live_compose bakes the hair for it each time: bending it and
    exporting its layers grows with the length, not its square (a hair track's value is found at once)."""
    from catalog_rig import BAKE_STEP
    from export_lottie import export_lottie
    _, rig, canvas, owned = item_rigs("hair", "hair017")
    n = 2820
    long = Motion("long", 30, n, bones={
        "head": BoneMotion(rotate=Track.sampled(lambda f: 5 * math.sin(f / 9), n, 2)),
        "root": BoneMotion(translate=Track.sampled(lambda f: [0, 3 * math.sin(f / 13)], n, 2))})
    started = time.perf_counter()
    got_rig, got = hair_motion.with_hair(rig, owned, long, hair_motion.DEFAULT)
    export_lottie(got_rig, got, canvas, BAKE_STEP, only=set(owned))
    assert time.perf_counter() - started < 1.5  # (2.2 s when each frame looked its keys up from the first)
    tip = got.bones["back_hair_tip"].translate
    assert np.allclose(tip.value(7.5), (np.asarray(tip.value(7)) + np.asarray(tip.value(8))) / 2)


def test_a_long_motion_has_one_gust_at_its_start(item_rigs):
    """The gust is a move done once (the accessory guide: once a motion, within a few seconds): in a motion longer
    than WIND_MOST frames it blows over the first WIND_MOST, as in a motion that long, and the rest is still."""
    _, rig, _, owned = item_rigs("hair", "hair017")
    wind = {"front": {"follow": "off"}, "back": {"follow": "off", "wind": "normal"}}
    most = hair_motion.WIND_MOST
    long = tip_lag(rig, owned, Motion("long", 30, 2820), wind)
    short = tip_lag(rig, owned, Motion("short", 30, most), wind)
    assert np.allclose(long[:most + 1], short)
    assert np.abs(long[most:]).max() == 0
    assert long[most // 2, 0] > 0


# ---------------------------------------------------------------- acting: no wind
def hair_tracks(motion):
    return {n: [tuple(map(float, v)) for _, v in bm.translate.keys] for n, bm in motion.bones.items()
            if n.endswith(("_mid", "_tip"))}


def test_acting_has_no_wind(item_rigs):
    _, rig, _, owned = item_rigs("hair", "hair001")
    windy = {"front": {"follow": "normal", "wind": "strong"}, "back": {"follow": "normal", "wind": "strong"}}
    still = {"front": {"follow": "normal", "wind": None}, "back": {"follow": "normal", "wind": None}}
    _, without = hair_motion.with_hair(rig, owned, MOTIONS["smile"], windy, wind=False)
    _, calm = hair_motion.with_hair(rig, owned, MOTIONS["smile"], still)
    _, blown = hair_motion.with_hair(rig, owned, MOTIONS["smile"], windy)
    assert hair_tracks(without) and hair_tracks(without) == hair_tracks(calm)
    assert hair_tracks(blown) != hair_tracks(calm)


def test_wind_alone_does_not_bend_while_acting(item_rigs):
    _, rig, _, owned = item_rigs("hair", "hair001")
    wind_only = {"front": {"follow": "off", "wind": "normal"}, "back": {"follow": "off", "wind": "normal"}}
    got_rig, got = hair_motion.with_hair(rig, owned, MOTIONS["smile"], wind_only, wind=False)
    assert got_rig is rig and got is MOTIONS["smile"]
    assert hair_motion.chains_of(rig, owned, wind_only, wind=False) == []
    assert len(hair_motion.chains_of(rig, owned, wind_only)) == 3


def test_live_compose_acting_turns_the_wind_off(monkeypatch, catalog, head_box, tmp_path):
    import catalog_rig
    seen = []
    real = hair_motion.with_hair

    def spy(*a, **k):
        seen.append(k.get("wind", True))
        return real(*a, **k)
    monkeypatch.setattr(hair_motion, "with_hair", spy)
    # (only the hair's own fragment is made: its stored static stands in, nothing is drawn or stacked)
    static = tmp_path / "static.json"
    static.write_text("{}")
    monkeypatch.setattr(catalog_rig, "static_path", lambda *src: static)
    monkeypatch.setattr(catalog_rig, "motion_layers", lambda *a: set())
    monkeypatch.setattr(catalog_rig, "_stack", lambda catalog, sel, tracks, fragments, *a: (fragments(("hair", "hair001"), {}), []))
    sel = {"hair": "hair001"}
    rest = Motion("rest", 30, 2)
    catalog_rig.live_compose(catalog, sel, rest, head_box, {}, only=("hair", "hair001"), acting=True)
    catalog_rig.live_compose(catalog, sel, rest, head_box, {}, only=("hair", "hair001"))
    assert seen == [False, True]
