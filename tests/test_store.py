import json
import math
import time

import pytest

import catalog_rig
import motions as motion_defs


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog_rig, "RIGGED", tmp_path / "rigged")
    return tmp_path / "rigged"


def entry(key):
    return catalog_rig.load_manifest()["items"][key]


def test_hair_gets_motion_files_where_the_head_moves(store, catalog):
    # (hair_motion: its ends follow the head, so a motion that moves the head has a fragment of the hair's own)
    catalog_rig.generate([("hair", "hair001")], ["smile", "wave"], catalog=catalog)
    assert (store / "hair" / "hair001" / "static.json").exists()
    assert (store / "hair" / "hair001" / "smile.json").exists() and (store / "hair" / "hair001" / "wave.json").exists()
    e = entry("hair/hair001")
    assert e["motions"]["smile"]["own"] is True and e["motions"]["wave"]["own"] is True
    assert (store / "_tracks" / "smile.json").exists()
    assert set(catalog_rig.ready_motions(catalog_rig.load_manifest(), "hair/hair001")) == {"smile", "wave"}


@pytest.fixture
def hair_settings(tmp_path, monkeypatch):
    """catalog/hair_motion.json of the test's own (empty: every hair as by default)."""
    import os
    import hair_motion
    path = tmp_path / "hair_motion.json"
    path.write_text("{}\n")
    monkeypatch.setattr(hair_motion, "HAIR_MOTION", path)
    monkeypatch.setitem(os.environ, "AVATAR_HAIR_MOTION", str(path))
    return path


def keyframed(layer):
    """Does a composed shape layer draw a path whose shape changes over the frames?"""
    def walk(x):
        if isinstance(x, dict):
            if x.get("ty") == "sh" and x.get("ks", {}).get("a") == 1:
                return True
            return any(walk(v) for v in x.values())
        return isinstance(x, list) and any(walk(v) for v in x)
    return walk(layer.get("shapes", []))


HAIR_OFF = {"front": {"follow": "off"}, "back": {"follow": "off"}}


def test_a_hair_fragment_is_stale_when_its_settings_change(store, catalog, hair_settings):
    import hair_motion
    catalog_rig.generate([("hair", "hair001"), ("top", "top002")], ["smile"], catalog=catalog)
    manifest = catalog_rig.load_manifest()
    assert catalog_rig.is_current(manifest, "hair/hair001", "smile")
    plain = manifest["motions"]["smile"]["motionHash"]
    assert catalog_rig.wanted_hash(manifest, "hair/hair001", "smile") != plain
    hair_motion.save_settings("hair001", {"back": {"follow": "strong"}})
    manifest.update(catalog_rig.store_info())
    assert manifest["hairSettings"] == {"hair001": hair_motion.settings_for("hair001")}
    assert manifest["hairVersion"] == hair_motion.VERSION
    assert not catalog_rig.is_current(manifest, "hair/hair001", "smile")
    assert catalog_rig.is_current(manifest, "top/top002", "smile")
    assert catalog_rig.wanted_hash(manifest, "top/top002", "smile") == plain


def test_hair_follows_in_a_live_compose_before_it_is_made_again(store, catalog, head_box, hair_settings):
    import hair_motion
    with hair_motion.overridden({"hair001": HAIR_OFF}):
        catalog_rig.generate([("hair", "hair001")], ["tease"], catalog=catalog)
    assert entry("hair/hair001")["motions"]["tease"]["own"] is False
    tease = catalog_rig.all_motions()["tease"]
    lottie, missing = catalog_rig.live_compose(catalog, {"hair": "hair001", "faceexpression": "faceexpression001-01"},
                                               tease, head_box, {}, only=("hair", "hair001"))
    assert missing == []
    front = next(l for l in lottie["layers"] if l.get("nm") == "front_hair")
    assert keyframed(front)


def test_the_hair_under_a_hat_bends_by_the_front_settings(store, catalog, head_box, hair_settings):
    import hair_motion
    catalog_rig.generate([("hair", "hair017")], ["tease"], catalog=catalog)
    tease = catalog_rig.all_motions()["tease"]
    selection = {"hair": "hair017", "headwear": "headwear004", "faceexpression": "faceexpression001-01"}
    lottie, missing = catalog_rig.hair_preview(catalog, selection, "hair017", hair_motion.DEFAULT, tease, head_box, {},
                                               alone=True)
    names = [l.get("nm") for l in lottie["layers"] if l.get("ty") == 4]
    assert missing == [] and "core_hair" in names and "front_hair" not in names, names
    assert set(names) <= {"front_hair", "core_hair", "back_hair"}, names
    assert keyframed(next(l for l in lottie["layers"] if l.get("nm") == "core_hair"))
    off = {"front": {"follow": "off"}, "back": {"follow": "normal"}}
    lottie, _ = catalog_rig.hair_preview(catalog, selection, "hair017", off, tease, head_box, {}, alone=True)
    assert not keyframed(next(l for l in lottie["layers"] if l.get("nm") == "core_hair"))


def test_a_hair_preview_alone_has_only_the_hair(store, catalog, head_box, hair_settings):
    import hair_motion
    catalog_rig.generate([("hair", "hair017")], ["tease"], catalog=catalog)
    tease = catalog_rig.all_motions()["tease"]
    lottie, missing = catalog_rig.hair_preview(catalog, {"hair": "hair017", "faceexpression": "faceexpression001-01"},
                                               "hair017", hair_motion.DEFAULT, tease, head_box, {}, alone=True)
    names = {l.get("nm") for l in lottie["layers"] if l.get("ty") == 4}
    assert missing == [] and names and names <= {"front_hair", "core_hair", "back_hair"}, names


def test_top_gets_a_motion_file_only_where_the_arms_move(store, catalog):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    e = entry("top/top002")
    assert e["motions"]["smile"]["own"] is False
    assert e["motions"]["wave"]["own"] is True
    assert (store / "top" / "top002" / "wave.json").exists()


def test_a_changed_motion_makes_only_that_motion_stale(store, catalog, monkeypatch):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    before = entry("top/top002")

    def edited_wave(fps=30, frames=60):
        m = motion_defs.wave(fps, frames)
        m.bones["head"].rotate.keys[1] = (m.bones["head"].rotate.keys[1][0], -9.0)
        return m
    real = catalog_rig.all_motions
    monkeypatch.setattr(catalog_rig, "all_motions", lambda: {**real(), "wave": edited_wave()})

    manifest = catalog_rig.load_manifest()
    manifest.update(catalog_rig.store_info())
    assert catalog_rig.is_current(manifest, "top/top002", "smile")
    assert not catalog_rig.is_current(manifest, "top/top002", "wave")

    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    after = entry("top/top002")
    assert after["static"] == before["static"]
    assert after["motions"]["smile"] == before["motions"]["smile"]
    assert after["motions"]["wave"]["motionHash"] != before["motions"]["wave"]["motionHash"]


def test_delete_removes_the_item_when_no_motion_is_left(store, catalog):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    catalog_rig.delete([("top", "top002")], ["smile", "wave"])
    assert "top/top002" not in catalog_rig.load_manifest()["items"]
    assert not (store / "top" / "top002").exists()


def test_force_regenerating_picked_motions_keeps_the_others(store, catalog):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    before = entry("top/top002")
    time.sleep(1.1)  # so a remade motion's "at" timestamp (second precision) is guaranteed to differ

    catalog_rig.generate([("top", "top002")], ["smile"], force=True, catalog=catalog)
    manifest = catalog_rig.load_manifest()
    after = manifest["items"]["top/top002"]
    assert set(after["motions"]) == {"smile", "wave"}
    assert catalog_rig.is_current(manifest, "top/top002", "smile")
    assert catalog_rig.is_current(manifest, "top/top002", "wave")
    assert after["motions"]["wave"]["at"] != before["motions"]["wave"]["at"]  # remade, not just kept


def test_unknown_motion_names_fail_before_any_item_work(store, catalog):
    with pytest.raises(ValueError, match="unknown motions"):
        catalog_rig.generate([("hair", "hair001")], ["not_a_real_motion"], catalog=catalog)
    assert catalog_rig.load_manifest()["items"] == {}  # rejected up front: no item was touched


def test_an_item_with_an_error_is_not_current():
    manifest = {"motions": {"smile": {"motionHash": "h"}},
                "items": {"top/top002": {"static": "t", "error": "boom",
                                         "motions": {"smile": {"motionHash": "h"}}}}}
    assert not catalog_rig.is_current(manifest, "top/top002", "smile")


def test_a_missing_static_file_is_regenerated_without_force(store, catalog):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    catalog_rig.static_path("top", "top002").unlink()

    manifest, failures = catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    assert failures == []
    assert catalog_rig.static_path("top", "top002").exists()
    assert "error" not in entry("top/top002")


def test_an_old_store_is_reset(store, catalog):
    (store / "hair" / "hair001").mkdir(parents=True)
    (store / "hair" / "hair001" / "idle.json").write_text("{}")
    (store / "manifest.json").write_text(json.dumps({"format": 3, "items": {"hair/hair001": {"motions": {"idle": "x"}}}}))
    manifest = catalog_rig.load_manifest()
    assert manifest["items"] == {} and manifest["previousFormat"] == 3
    catalog_rig.generate([("shoes", "shoes001")], ["idle"], catalog=catalog)
    assert not (store / "hair").exists()
    assert "previousFormat" not in catalog_rig.load_manifest()


SP = {"faceexpression": "faceexpression001-01", "spitem": "spitem003"}


def test_type_tracks_are_written_with_their_hashes(store, catalog):
    catalog_rig.generate([("hair", "hair001")], ["wave"], catalog=catalog)
    info = catalog_rig.load_manifest()["motions"]["wave"]
    for t in ("tub", "animal"):
        data = json.loads((store / "_tracks" / f"wave@{t}.json").read_text())
        assert data["motionHash"] == info["variants"][t]
        assert "forearm_R" not in data["bones"] and "root" in data["bones"]


def test_a_special_item_combination_moves_by_its_type(store, catalog):
    catalog_rig.generate(catalog.selected_items(SP), ["wave"], catalog=catalog)
    human, _ = catalog_rig.compose(catalog, {"faceexpression": "faceexpression001-01"}, "wave")
    cat, missing = catalog_rig.compose(catalog, SP, "wave")
    assert not missing
    turning = lambda lottie, bone: [l for l in lottie["layers"]  # noqa: E731
                                    if l["ty"] == 3 and l["nm"] == f"bone:{bone}" and l["ks"]["r"].get("a")]
    assert turning(cat, "root") and not turning(human, "root")  # the tub/animal wave sways the whole body
    assert not turning(cat, "forearm_R")  # no arm swings on a special item


ACC = {"faceexpression": "faceexpression001-01", "headwear": "headwear030", "bditem": "backitem009",
       "bddeco": "item007"}


def test_accessory_tracks_are_stored_apart_and_fill_the_acc_bones(store, catalog, monkeypatch):
    catalog_rig.generate(catalog.selected_items(ACC), ["wave"], catalog=catalog)
    manifest = catalog_rig.load_manifest()
    data = json.loads((store / "_tracks" / "_accessory.json").read_text())
    assert data["motionHash"] == manifest["accessoryHash"]
    assert manifest["accessories"]["headwear030"] == ["ear_L", "ear_R"]  # the studio marks these items
    lottie, missing = catalog_rig.compose(catalog, ACC, "wave")
    assert not missing

    def bone(lottie, nm):
        return next(l for l in lottie["layers"] if l["ty"] == 3 and l["nm"] == f"bone:{nm}")
    for nm in ("acc_flap_L", "acc_ear_R", "acc_flicker"):
        ks = bone(lottie, nm)["ks"]
        assert ks["r"].get("a") or ks["s"].get("a"), nm  # moving
    # a motion that moves an acc_* bone itself wins over the secondary motion
    real = catalog_rig.all_motions

    def with_ears():
        ms = real()
        from rig_model import BoneMotion, Track
        ms["wave"].bones["acc_ear_L"] = BoneMotion(rotate=Track([(0, 20), (60, 20)]))
        return ms
    monkeypatch.setattr(catalog_rig, "all_motions", with_ears)
    catalog_rig.write_tracks(catalog_rig.all_motions())
    lottie, _ = catalog_rig.compose(catalog, ACC, "wave")
    assert bone(lottie, "acc_ear_L")["ks"]["r"] == {"a": 0, "k": 20}


def test_a_motion_made_on_the_spot_has_the_secondary_motions_to_its_end(store, catalog):
    """An acted line or a chat is as long as it is said, not 4 s (the longest stored motion, the stored secondary
    motions' length): the wings still flap, the candle still flickers at its end."""
    catalog_rig.generate(catalog.selected_items(ACC), ["idle"], catalog=catalog)
    long = motion_defs.idle(frames=317)  # 10.6 s: no multiple of the secondary motions' period
    lottie, missing = catalog_rig.live_compose(catalog, ACC, long, catalog_rig.reference_head_box(catalog), {})
    assert not missing and lottie["op"] == 317

    def keys(nm, prop):
        layer = next(l for l in lottie["layers"] if l["ty"] == 3 and l["nm"] == f"bone:{nm}")
        return [k["t"] for k in layer["ks"][prop]["k"]] if layer["ks"][prop].get("a") else []
    for nm, prop in (("acc_flap_L", "r"), ("acc_flicker", "s")):
        times = keys(nm, prop)
        assert max(times) >= 317 and sum(200 < t < 317 for t in times) > 10, nm  # moving to the end
    # only the kinds the avatar's items have are made (every kind's over a long chat took most of a second)
    acc = catalog_rig.live_accessory_tracks(317, [i for _, i in catalog.selected_items(ACC)])
    assert {"acc_flap_L", "acc_ear_R", "acc_flicker"} <= set(acc["bones"]) and "acc_spin" not in acc["bones"]
    assert catalog_rig.live_accessory_tracks(317, ["hair001"]) == {}


def test_a_swaying_tail_is_made_from_the_sway_too(store, catalog):
    catalog_rig.generate([("bditem", "backitem019"), ("bditem", "backitem001")], ["idle"], catalog=catalog)
    manifest = catalog_rig.load_manifest()
    motion = manifest["motions"]["idle"]["motionHash"]
    assert entry("bditem/backitem019")["motions"]["idle"]["motionHash"] == f"{motion}+{manifest['tailSwayHash']}"
    assert entry("bditem/backitem001")["motions"]["idle"]["motionHash"] == motion
    assert catalog_rig.is_current(manifest, "bditem/backitem019", "idle")


def test_a_changed_sway_makes_only_the_swaying_tails_stale(store, catalog):
    catalog_rig.generate([("bditem", "backitem019"), ("bditem", "backitem001")], ["idle"], catalog=catalog)
    manifest = catalog_rig.load_manifest()
    manifest["tailSwayHash"] = "changed"
    assert not catalog_rig.is_current(manifest, "bditem/backitem019", "idle")
    assert catalog_rig.is_current(manifest, "bditem/backitem001", "idle")


def test_the_sway_is_baked_into_swaying_tails(store, catalog, monkeypatch):
    seen = {}
    real = catalog_rig.export_lottie

    def spy(rig, motion, *args, **kwargs):
        seen[motion.name] = motion
        return real(rig, motion, *args, **kwargs)
    monkeypatch.setattr(catalog_rig, "export_lottie", spy)
    catalog_rig.generate([("bditem", "backitem019")], ["idle"], catalog=catalog)
    idle = motion_defs.idle()
    baked = float(seen["idle"].bones["tail0"].rotate.value(7))
    assert baked == pytest.approx(float(idle.bones["tail0"].rotate.value(7)) + 3 * math.sin(2 * math.pi * 7 / 30),
                                  abs=1e-6)


def test_a_faces_colorings_share_one_rig(catalog):
    shared = catalog_rig.shared_rigs(catalog)
    for face in ("001", "002", "003", "004"):
        assert shared[f"faceexpression/faceexpression{face}-02"] == f"faceexpression/faceexpression{face}-01"
        assert shared[f"faceexpression/faceexpression{face}-06"] == f"faceexpression/faceexpression{face}-01"
        assert f"faceexpression/faceexpression{face}-01" not in shared
    assert "hair/hair001" not in shared


def test_another_coloring_of_a_rigged_face_needs_no_rigging(store, catalog):
    catalog_rig.generate([("faceexpression", "faceexpression001-03")], ["smile"], catalog=catalog)
    assert (store / "faceexpression" / "faceexpression001-01" / "static.json").exists()
    assert not (store / "faceexpression" / "faceexpression001-03").exists()

    _, failures = catalog_rig.generate([("faceexpression", "faceexpression001-05")], ["smile"], catalog=catalog)
    assert not failures and not (store / "faceexpression" / "faceexpression001-05").exists()
    lottie, missing = catalog_rig.compose(catalog, {"faceexpression": "faceexpression001-05"}, "smile")
    assert lottie is not None and "faceexpression/faceexpression001-05" not in missing


def test_the_reference_scene_is_not_written_where_others_write(catalog, head_box, monkeypatch, tmp_path):
    """The studio, the checks and other tests ask for the head box at the same moment: in one shared folder a call took
    away the files another was reading."""
    monkeypatch.setattr(catalog_rig, "WORK", tmp_path)
    assert catalog_rig.reference_head_box(catalog) == head_box
    assert not list(tmp_path.iterdir())
