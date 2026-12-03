"""Lottie release (pipeline/lottie_release.py): which motions can be released (the verdict comes from the motion's
definition alone, motions.ALL, never from the fragments a Mac happens to have made), and the parts of an item: one
Lottie per catalog layer, made from the stored pieces, that stack into what the studio's merged Lottie draws; and the
release folder: those parts as dotLottie files and the list (release.json) the service reads."""
import base64
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from rlottie_python import LottieAnimation

import catalog_rig
import lottie_release as release
import motion_types
import motions
import user_motions
from rig_model import Motion, Track
from test_equivalence import SELECTIONS, store  # noqa: F401 - the generated store fixture
from test_viewer import CHROME

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "tools"))  # (last, as pipeline/catalog_store.py puts it: a module of tools/ never shadows the pipeline's)
import build_catalog_viewer  # noqa: E402
needs_chrome = pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
ARM_FRONT_MOTIONS = {"think", "thanks"}


def code_names():
    return {make().name for make in motions.ALL}


def designers_motion(name="u_x"):
    return Motion(name, 30, 30)


def test_the_code_motions_that_bring_an_arm_in_front_are_blocked():
    for name in sorted(ARM_FRONT_MOTIONS):
        got = release.motion_status(name)
        assert got == {"motion": name, "status": "blocked", "reason": release.BLOCKED_ARM_FRONT}
    assert release.BLOCKED_ARM_FRONT == "몸 앞으로 오는 팔"


def test_every_other_code_motion_is_ok():
    others = code_names() - ARM_FRONT_MOTIONS
    assert ARM_FRONT_MOTIONS <= code_names() and others  # (not an empty loop)
    for name in sorted(others):
        assert release.motion_status(name) == {"motion": name, "status": "ok", "reason": None}, name


def test_any_track_of_the_arm_in_front_blocks_a_code_motion():
    """The verdict is the definition's opacity tracks against motions.ARM_FRONT_TRACKS: the copies, their outline
    and their edge, of either arm, each alone."""
    tracks = {n for names in motions.ARM_FRONT_TRACKS.values() for n in names}
    assert len(tracks) == 6
    for track in sorted(tracks):
        made = {"smile": Motion("smile", 30, 30, opacity={track: Track([(0, 0), (30, 0)])})}
        got = release.motion_status("smile", made)
        assert (got["status"], got["reason"]) == ("blocked", release.BLOCKED_ARM_FRONT), track
    made = {"smile": Motion("smile", 30, 30, opacity={"eye": Track([(0, 100), (30, 100)])})}
    assert release.motion_status("smile", made)["status"] == "ok"


def test_a_designers_motion_is_unsupported():
    got = release.motion_status("u_x", {"u_x": designers_motion()})
    assert got == {"motion": "u_x", "status": "unsupported", "reason": release.UNSUPPORTED_USER_MOTION}
    assert release.UNSUPPORTED_USER_MOTION == "디자이너가 만든 모션은 아직 릴리즈할 수 없습니다"
    # not a code motion, whatever it is called: also not released
    got = release.motion_status("pose", {"pose": Motion("pose", 30, 30)})
    assert got["status"] == "unsupported" and got["reason"] == release.UNSUPPORTED_USER_MOTION


def test_an_unknown_motion_is_a_value_error():
    with pytest.raises(ValueError):
        release.motion_status("no_such_motion")
    with pytest.raises(ValueError):
        release.motion_status("u_x", {"smile": Motion("smile", 30, 30)})


def test_check_motions_keeps_the_order_and_groups(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    user_motions.save("u_x", "엑스", "동작", designers_motion(), {}, "", None)
    assert "u_x" in catalog_rig.all_motions()
    got = release.check_motions(["smile", "think", "u_x", "wave"])
    assert got == {"ok": ["smile", "wave"],
                   "blocked": [{"motion": "think", "reason": release.BLOCKED_ARM_FRONT}],
                   "unsupported": [{"motion": "u_x", "reason": release.UNSUPPORTED_USER_MOTION}]}
    assert release.check_motions(["thanks", "wave", "think"])["blocked"] == [
        {"motion": "thanks", "reason": release.BLOCKED_ARM_FRONT},
        {"motion": "think", "reason": release.BLOCKED_ARM_FRONT}]
    assert release.check_motions([]) == {"ok": [], "blocked": [], "unsupported": []}
    with pytest.raises(ValueError):
        release.check_motions(["smile", "no_such_motion"])


def test_the_release_format_is_one():
    assert release.RELEASE_FORMAT == 1


# ---------------------------------------------------------------- the parts of an item (item_parts)
PART_SETS = ("outfit", "face2")
PART_MOTIONS = ["smile", "wave", "angry", "sulky", "scared", "celebrate"]
FACE = catalog_rig.FACE_SLOT


def merged_meta(catalog, manifest, slot, item, motion):
    """{nm: meta} of the item's stored pieces for the motion, as compose_layers reads them (static, then the motion's)."""
    src = catalog_rig.rig_source(catalog_rig.shared_rigs(catalog), slot, item)
    entry = manifest["items"]["/".join(src)]
    name, own = catalog_rig.type_fragment(entry, src, motion, "human")
    meta = {m["nm"]: m for m in json.loads(catalog_rig.static_path(*src).read_text())["meta"]["layers"]}
    if own:
        meta.update({m["nm"]: m for m in json.loads(catalog_rig.fragment_path(*src, name).read_text())["meta"]["layers"]})
    return meta


def drawn(lottie):
    return [l for l in lottie["layers"] if l.get("ty") != 3]


def groups_of(items):
    for it in items:
        if it.get("ty") == "gr":
            yield it
            yield from groups_of(it.get("it", []))


def render(lottie, frames):
    anim = LottieAnimation.from_data(json.dumps(lottie, separators=(",", ":")))
    return {f: np.asarray(anim.render_pillow_frame(frame_num=f), dtype=np.float32) for f in frames}


def shown_parts(catalog, manifest, selection, motion):
    """The parts the selection shows, bottom to top: as compose_layers stacks the items (by band; of equal bands the
    item worn first, and in an item the part drawn first, on top), every item's as the combination's motion type moves it."""
    visible = {(l.slot, l.item, l.layer_key) for l in catalog.layers(selection)}
    face = catalog.selected(FACE, selection)
    stack = []
    worn = catalog.selected_items(selection)
    ctype = release.combination_type([release.item_type(catalog, s, i) for s, i in worn])  # (the type the combination moves by)
    for slot, item in worn:
        got = release.item_parts(catalog, manifest, slot, item, motion, None if ctype == "human" else ctype)
        assert [p.band for p in got] == sorted(p.band for p in got)  # (bottom to top)
        for part in reversed(got):  # (top first)
            if part.kind == "effect":
                if slot == FACE and item != face:
                    continue
            elif (slot, item, part.layer_key) not in visible:
                continue
            stack.append((part.band, len(stack), part))
    return [s[2] for s in reversed(sorted(stack, key=lambda s: (-s[0], s[1])))]


def assert_stacks_like_the_merged_lottie(catalog, selection, motion, label):
    manifest = catalog_rig.load_manifest()
    merged, missing = catalog_rig.compose(catalog, selection, motion, manifest)
    assert merged is not None and not missing
    parts = shown_parts(catalog, manifest, selection, motion)
    assert sum(len(drawn(p.lottie)) for p in parts) == len(drawn(merged))  # every drawn layer once
    frames = (0, manifest["motions"][motion]["frames"] // 2)
    want = render(merged, frames)
    got = [render(p.lottie, frames) for p in parts]
    for f in frames:
        out = None
        for one in got:  # bottom to top, premultiplied "over"
            top = one[f]
            out = top if out is None else top + out * (1.0 - top[..., 3:4] / 255.0)
        diff = np.abs(want[f] - out).max(axis=2)
        assert diff.max() <= 20 and (diff > 8).mean() <= 0.03, (label, motion, f, float(diff.max()),
                                                                 float((diff > 8).mean()))


@pytest.mark.parametrize("motion", PART_MOTIONS)
@pytest.mark.parametrize("set_name", PART_SETS)
def test_item_parts_stack_like_the_merged_lottie(store, catalog, set_name, motion):
    assert_stacks_like_the_merged_lottie(catalog, SELECTIONS[set_name], motion, set_name)


# an item of each motion type a release has (the tests' catalog: spitem001 a tub, spitem003 the cat, setup036 an animal suit,
# bottom012 a knit skirt of too many points for the legs to move it), and the motions their pieces are made for
TYPED_ITEMS = {"tub": ("spitem", "spitem001"), "cat": ("spitem", "spitem003"), "suit": ("setup", "setup036"),
               "legfix": ("bottom", "bottom012")}
TYPED_MOTIONS = ["smile", "wave", "celebrate"]


@pytest.fixture(scope="module", autouse=True)
def cat_assigned():
    """spitem003 moves as the cat, as the repository's catalog/motion_types.json says (the session's own assignment file is
    empty: a special item without a type is a tub). Put back as it was after the module."""
    path = motion_types.MOTION_TYPES
    before = path.read_text() if path.exists() else None
    motion_types.save({**motion_types.load(), "spitem003": "cat"})
    yield
    if before is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(before)


@pytest.fixture(scope="module")
def typed_store(store, catalog):
    """The store of the module with the pieces of the four typed items made (for TYPED_MOTIONS)."""
    _, failures = catalog_rig.generate(list(TYPED_ITEMS.values()), TYPED_MOTIONS, catalog=catalog)
    assert not failures
    return store


def typed_selection(kind):
    """The outfit set wearing the typed item of the kind (in place of what it wears in the item's slot)."""
    slot, item = TYPED_ITEMS[kind]
    return {**SELECTIONS["outfit"], slot: item}


def test_the_typed_items_bring_the_motion_types_the_tests_name(catalog):
    for kind, (slot, item) in TYPED_ITEMS.items():
        assert release.item_type(catalog, slot, item) == kind, (slot, item)
    for slot, item in (("hair", "hair001"), ("top", "top002"), ("base", "-"), ("bddeco", "item002")):
        assert release.item_type(catalog, slot, item) == "human", (slot, item)


def test_the_priority_of_the_types_is_the_pipelines_choice_of_a_combinations_type(catalog):
    assert release.TYPE_PRIORITY == ("tub", "animal", "cat", "suit", "legfix")
    assert set(release.TYPE_PRIORITY) == set(motion_types.TYPES) - {"human"}
    assert release.combination_type([]) == "human" and release.combination_type(["human", "human"]) == "human"
    kinds = list(TYPED_ITEMS)
    seen = set()
    for mask in range(1 << len(kinds)):
        worn = [kinds[i] for i in range(len(kinds)) if mask >> i & 1]
        if {"tub", "cat"} <= set(worn):
            continue  # (one special item at a time: the slot holds one)
        selection = dict(SELECTIONS["outfit"])
        for kind in worn:
            slot, item = TYPED_ITEMS[kind]
            selection[slot] = item
        want = motion_types.type_of_selection(catalog, selection)[0]
        got = release.combination_type([release.item_type(catalog, s, i) for s, i in catalog.selected_items(selection)])
        assert got == want, worn
        seen.add(got)
    assert seen == {"human", *TYPED_ITEMS}  # (every type wins somewhere)


@pytest.mark.parametrize("motion", TYPED_MOTIONS)
@pytest.mark.parametrize("kind", list(TYPED_ITEMS))
def test_a_combination_wearing_a_typed_item_stacks_like_the_merged_lottie(typed_store, catalog, kind, motion):
    """Every item's parts as the combination's type moves it (not as the person moves it) stack into the merged Lottie."""
    assert_stacks_like_the_merged_lottie(catalog, typed_selection(kind), motion, kind)


def test_the_parts_of_a_person_item_are_not_the_parts_it_has_in_a_typed_combination(typed_store, catalog):
    """Why the list holds the type's parts beside the item's own: wave turns the arms, so what hangs from them moves as a
    person's in one and stays with the body in the others."""
    manifest = catalog_rig.load_manifest()
    for kind in ("tub", "suit"):
        differs = []
        for slot, item in catalog.selected_items(SELECTIONS["outfit"]):
            own = release.item_parts(catalog, manifest, slot, item, "wave")
            typed = release.item_parts(catalog, manifest, slot, item, "wave", kind)
            assert [(p.layer_key, p.band) for p in own] == [(p.layer_key, p.band) for p in typed] or kind == "suit"
            if [p.lottie for p in own] != [p.lottie for p in typed]:
                differs.append((slot, item))
        assert differs, kind


def test_hair028_is_three_parts_front_core_back(store, catalog):
    parts = release.item_parts(catalog, catalog_rig.load_manifest(), "hair", "hair028", "smile")
    assert {p.layer_key for p in parts} == {"front_hair", "core_hair", "back_hair"}
    assert len(parts) == 3
    core = next(p for p in parts if p.layer_key == "core_hair")
    assert core.visible_when == {"anySelectedHasTag": ["covers:front_hair"]}
    for p in parts:
        assert p.kind == "layer" and p.slot == "hair" and p.item == "hair028"
        if p.layer_key != "core_hair":  # the declared one, or the catalog's default for the key
            declared = next(l.get("visibleWhen") for l in catalog.item("hair", "hair028")["layers"]
                            if l["layerKey"] == p.layer_key)
            assert p.visible_when == (declared or catalog.visibility_defaults.get(p.layer_key))


def test_effects_at_the_face_band_join_the_face_part_and_the_others_stay_separate(store, catalog):
    manifest = catalog_rig.load_manifest()
    face = SELECTIONS["outfit"]["faceexpression"]
    meta = merged_meta(catalog, manifest, FACE, face, "celebrate")
    effect_bands = {m["band"] for m in meta.values() if m["layerKey"] == "effect"}
    groups = {(m["layerKey"], m["band"]) for m in meta.values() if m["layerKey"] != "effect"}
    joined = {b for b in effect_bands if sum(g[1] == b for g in groups) == 1}
    alone = effect_bands - joined
    assert joined and len(alone) > 1  # (the case is there)
    parts = release.item_parts(catalog, manifest, FACE, face, "celebrate")
    effects = [p for p in parts if p.kind == "effect"]
    assert {p.band for p in effects} == alone and len(effects) == len(alone)
    assert all(p.layer_key == "effect" and p.visible_when is None for p in effects)
    face_part = next(p for p in parts if p.layer_key == "faceexpression")
    assert face_part.kind == "layer" and face_part.band in joined
    names = {l["nm"] for l in drawn(face_part.lottie)}
    assert {nm for nm, m in meta.items() if m["layerKey"] == "effect" and m["band"] == face_part.band} <= names
    # every effect layer is in exactly one part
    effect_names = {nm for nm, m in meta.items() if m["layerKey"] == "effect"}
    seen = [l["nm"] for p in parts for l in drawn(p.lottie) if l["nm"] in effect_names]
    assert sorted(seen) == sorted(effect_names)
    # bottom to top
    assert [p.band for p in parts] == sorted(p.band for p in parts)


def test_a_held_item_keeps_the_band_of_its_pieces(store, catalog):
    """A part's band is the one written in the pieces, not the catalog's band of its key: what a hand holds is put
    over the arm in the pieces of a motion that brings the arm in front (think: a blocked motion, used here only for
    the band its pieces have; in the tests' store celebrate keeps the held item at its catalog band)."""
    manifest = catalog_rig.load_manifest()
    item = SELECTIONS["outfit"]["bddeco"]
    for motion in ("celebrate", "think"):
        meta = merged_meta(catalog, manifest, "bddeco", item, motion)
        parts = release.item_parts(catalog, manifest, "bddeco", item, motion)
        assert {(p.layer_key, p.band) for p in parts} == {(m["layerKey"], m["band"]) for m in meta.values()}, motion
        for p in parts:
            assert p.z == round(p.band * 10) and isinstance(p.z, int)
    moved = [p for p in parts if p.band != catalog.bands[p.layer_key]]
    assert moved and all(p.z == round(p.band * 10) for p in moved)  # (the case is there)


def test_color_groups_are_named_by_part_id_and_the_default_colors_are_baked(store, catalog):
    manifest = catalog_rig.load_manifest()
    colors = catalog.colors({})
    names = set()
    for set_name in PART_SETS:
        for slot, item in catalog.selected_items(SELECTIONS[set_name]):
            for part in release.item_parts(catalog, manifest, slot, item, "smile"):
                for layer in drawn(part.lottie):
                    for group in groups_of(layer.get("shapes", [])):
                        assert "#c:" not in group.get("nm", ""), (slot, item, group["nm"])
                        names.add(group.get("nm"))
                        if group.get("nm") in colors:
                            hex_ = colors[group["nm"]]
                            rgb = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
                            for fill in (x for x in group["it"] if x.get("ty") == "fl" and not x["c"].get("a")):
                                assert fill["c"]["k"][:3] == pytest.approx(rgb), (slot, item, group["nm"])
    assert names & set(catalog.bindings) & set(colors)


def test_a_part_carries_only_the_bones_it_hangs_from(store, catalog):
    manifest = catalog_rig.load_manifest()
    for slot, item in catalog.selected_items(SELECTIONS["outfit"]):
        for part in release.item_parts(catalog, manifest, slot, item, "wave"):
            bones = {l["ind"]: l for l in part.lottie["layers"] if l.get("ty") == 3}
            need = set()
            for layer in drawn(part.lottie):
                p = layer.get("parent")
                while p is not None:
                    assert p in bones, (slot, item, part.layer_key, p)
                    need.add(p)
                    p = bones[p].get("parent")
            assert set(bones) == need, (slot, item, part.layer_key)
            assert set(part.lottie) == {"v", "fr", "ip", "op", "w", "h", "ddd", "nm", "assets", "layers"}
            assert (part.lottie["w"], part.lottie["h"]) == catalog_rig.CANVAS


def test_stale_pieces_raise(store, catalog):
    manifest = catalog_rig.load_manifest()
    stale = copy.deepcopy(manifest)
    stale["items"]["hair/hair001"]["motions"]["smile"]["motionHash"] = "not-the-motion"
    with pytest.raises(release.StalePieces) as got:
        release.item_parts(catalog, stale, "hair", "hair001", "smile")
    assert (got.value.slot, got.value.item, got.value.motion) == ("hair", "hair001", "smile")
    gone = copy.deepcopy(manifest)
    del gone["items"]["hair/hair001"]
    with pytest.raises(release.StalePieces):
        release.item_parts(catalog, gone, "hair", "hair001", "smile")
    assert release.item_parts(catalog, manifest, "hair", "hair001", "smile")  # (the real one is current)


def with_doubled_layer(catalog, slot, item):
    """A copy of the catalog in which the item has two catalog layers of one layerKey (the one it has first), and the copy."""
    doubled = copy.deepcopy(catalog)
    layers = doubled.item(slot, item)["layers"]
    layers.append(copy.deepcopy(next(l for l in layers if (l.get("assets") or {}).get("svg"))))
    return doubled


def test_item_supported_refuses_only_the_emoji_the_palettes_and_doubled_layers(catalog):
    emoji = catalog.slots["emoji"]["items"][0]["id"]
    palette = catalog.slots["hair_palette"]["items"][0]["id"]
    for slot, item in (("emoji", emoji), ("hair_palette", palette)):
        ok, why = release.item_supported(catalog, slot, item)
        assert ok is False and isinstance(why, str) and why, (slot, item)
    assert release.item_supported(catalog, "emoji", emoji)[1] == release.UNSUPPORTED_SLOT
    assert release.item_supported(catalog, "hair_palette", palette)[1] == release.UNSUPPORTED_SLOT
    doubled = copy.deepcopy(catalog)
    layers = doubled.item("hair", "hair001")["layers"]
    layers.append(copy.deepcopy(next(l for l in layers if l["layerKey"] == "front_hair")))
    assert release.item_supported(doubled, "hair", "hair001") == (False, release.UNSUPPORTED_DUPLICATE_LAYERS)
    assert release.item_supported(catalog, "hair", "hair001") == (True, None)
    assert release.item_supported(catalog, "top", "top002") == (True, None)
    assert release.item_supported(catalog, "hair", "hair028") == (True, None)  # (two front_hair before the fixes)
    assert release.item_supported(catalog, "base", "-") == (True, None)
    # an item of another motion type is released: a special item, an animal suit, an outfit of too many points
    for slot, item in TYPED_ITEMS.values():
        assert release.item_supported(catalog, slot, item) == (True, None), (slot, item)


# ---------------------------------------------------------------- the release folder (build_release)
def zip_names_and_manifest(path):
    with zipfile.ZipFile(path) as z:
        return z.namelist(), json.loads(z.read("manifest.json"))


def animation_of(path):
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read("manifest.json"))
        return json.loads(z.read(f"animations/{manifest['animations'][0]['id']}.json"))


def listing_of(out_dir):
    return json.loads((out_dir / "release.json").read_text(encoding="utf-8"))


def listed_files(listing):
    return [part["file"] for it in listing["items"] for parts in it["parts"].values() for part in parts]


def entry_of(listing, slot, item):
    return next(it for it in listing["items"] if (it["slot"], it["item"]) == (slot, item))


def band_text(band):
    return (str(int(band)) if float(band).is_integer() else str(float(band))).replace(".", "_")


def page_files(motions):
    """The files of the page in a release folder (besides the list, the parts and the thumbnails): the page, its scripts and
    its data, a parts file a motion."""
    return {"index.html", "viewer.js", "avatar-core.js", "vendor/lottie.min.js", "data/catalog.js", "data/release.js",
            *(f"data/parts-{m}.js" for m in motions)}


def test_write_dotlottie_has_the_v1_structure(tmp_path):
    lottie = {"v": "5.7.0", "fr": 30, "ip": 0, "op": 30, "w": 545, "h": 763, "ddd": 0,
              "nm": "hair.hair001.front_hair.585", "assets": [], "layers": [{"ty": 3, "ind": 1, "nm": "bone"}]}
    path = tmp_path / "made" / "front_hair.lottie"  # (the folder is made)
    size = release.write_dotlottie(path, lottie)
    anim_id = release.animation_id(lottie["nm"])
    assert anim_id == "hair_hair001_front_hair_585"
    assert size == path.stat().st_size
    with zipfile.ZipFile(path) as z:
        assert z.namelist() == ["manifest.json", f"animations/{anim_id}.json"]
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["version"] == "1"
        assert manifest["animations"] == [{"id": anim_id, "playMode": "normal"}]
        assert manifest["generator"] and manifest["author"]
        assert json.loads(z.read(f"animations/{anim_id}.json")) == lottie
    assert [p.name for p in path.parent.iterdir()] == ["front_hair.lottie"]  # (no temp file left)
    first = path.read_bytes()
    release.write_dotlottie(path, lottie)  # (the same input, the same bytes: no clock in the file)
    assert path.read_bytes() == first


def test_an_animation_id_is_a_safe_name():
    for nm in ("hair.hair001.front_hair.585", "base.-.body.135", "a b/../é.x", "", None):
        assert re.fullmatch(r"[A-Za-z0-9_-]+", release.animation_id(nm)), nm
    assert release.animation_id("base.-.body.135") == "base_-_body_135"


def test_write_dotlottie_leaves_nothing_when_it_cannot_write(tmp_path):
    (tmp_path / "file").write_text("x")
    with pytest.raises(OSError):
        release.write_dotlottie(tmp_path / "file" / "a.lottie", {"nm": "a"})
    assert [p.name for p in tmp_path.iterdir()] == ["file"]


def outfit_items(catalog):
    return catalog.selected_items(SELECTIONS["outfit"])


def test_build_release_writes_files_and_a_list(store, catalog, tmp_path):
    manifest = catalog_rig.load_manifest()
    items = outfit_items(catalog)
    summary = release.build_release(catalog, ["smile", "celebrate"], tmp_path, items=items)
    listing = listing_of(tmp_path)
    assert listing["format"] == release.RELEASE_FORMAT
    assert listing["catalogVersion"] == catalog.version
    datetime.fromisoformat(listing["builtAt"])
    assert [m["name"] for m in listing["motions"]] == ["smile", "celebrate"]
    for m in listing["motions"]:
        want = manifest["motions"][m["name"]]
        assert (m["frames"], m["fps"], m["hash"]) == (want["frames"], want["fps"], want["motionHash"])
        assert m["hairVersion"] == manifest["hairVersion"] and m["hairSettings"] == manifest["hairSettings"]
    assert [(it["slot"], it["item"]) for it in listing["items"]] == [release._face_target(catalog, *i) for i in items]  # (a face: its group)
    parts = 0
    for it in listing["items"]:
        assert (it["status"], it["reason"], it["marks"]) == ("ok", None, []), it["item"]
        assert list(it["parts"]) == ["smile", "celebrate"]
        for motion, plist in it["parts"].items():
            assert [p["band"] for p in plist] == sorted(p["band"] for p in plist)  # (bottom to top, the tie-break)
            counts = {}
            for p in plist:
                counts[p["layerKey"]] = counts.get(p["layerKey"], 0) + 1
            for p in plist:
                parts += 1
                assert set(p) == {"layerKey", "band", "z", "kind", "visibleWhen", "file", "bytes"}
                assert p["z"] == round(p["band"] * 10) and isinstance(p["z"], int)
                if p["kind"] == "effect":
                    assert p["layerKey"] == "effect" and p["visibleWhen"] is None
                else:
                    declared = next((l.get("visibleWhen") for l in (catalog.raw["base"]["layers"] if it["slot"] == "base"
                                                                    else catalog.item(it["slot"], it.get("source", it["item"]))["layers"])
                                     if l["layerKey"] == p["layerKey"]), None)
                    assert p["visibleWhen"] == (declared or catalog.visibility_defaults.get(p["layerKey"]))
                name = p["layerKey"] if counts[p["layerKey"]] == 1 else f"{p['layerKey']}.{band_text(p['band'])}"
                assert p["file"] == f"lottie/{motion}/{it['slot']}/{it.get('ids', {}).get(motion, it['item'])}/{name}.lottie"
                # the size of the .lottie file as it is on disk (what the service downloads), an int
                assert isinstance(p["bytes"], int) and p["bytes"] == (tmp_path / p["file"]).stat().st_size > 0
    assert all(it["motionType"] == "human" and "variants" not in it for it in listing["items"])  # (no item of another type: no version)
    assert listing["typePriority"] == list(release.TYPE_PRIORITY)
    files = listed_files(listing)
    assert len(set(files)) == len(files) == parts
    assert all((tmp_path / f).is_file() for f in files)
    found = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()}
    assert found - {f for f in found if f.startswith("thumbs/")} == set(files) | {"release.json"} | page_files(["smile", "celebrate"])
    for f in files:
        names, manifest_json = zip_names_and_manifest(tmp_path / f)
        anim_id = manifest_json["animations"][0]["id"]
        assert names == ["manifest.json", f"animations/{anim_id}.json"]
        assert manifest_json["version"] == "1"
    effects = [p for it in listing["items"] for p in it["parts"]["celebrate"] if p["kind"] == "effect"]
    assert len(effects) > 1 and all(re.search(r"effect\.-?\d+(_\d+)?\.lottie$", p["file"]) for p in effects)
    assert summary == {"motions": ["smile", "celebrate"], "items": len(items), "parts": parts,
                       "bytes": sum((tmp_path / f).stat().st_size for f in files), "unsupported": [], "failed": []}


def face_groups(catalog):
    """[(group, the item its face is made of)] of the catalog's faces: the group's defaultItemId, else its first item."""
    slot = catalog.slots["faceexpression"]
    ids = [i["id"] for i in slot["items"]]
    return [(g, spec["defaultItemId"] if spec.get("defaultItemId") in ids
             else next(i["id"] for i in slot["items"] if i.get("group") == g)) for g, spec in slot["itemGroups"].items()]


def test_a_release_looks_at_one_face_a_group(catalog):
    faces = [item for slot, item in release._targets(catalog) if slot == "faceexpression"]
    assert faces == [g for g, _ in face_groups(catalog)] and len(faces) == 4


def test_a_face_is_one_item_a_group_with_an_id_a_motion(store, catalog, tmp_path):
    """The faces of a group look alike (one drawing, the motion acts the expression): the list has one item for the group, made
    of its default item, and its id in a motion is <group>-<motion>. Faces passed by their catalog ids are their group."""
    manifest = catalog_rig.load_manifest()
    face = SELECTIONS["outfit"]["faceexpression"]
    group = catalog.item("faceexpression", face)["group"]
    source = dict(face_groups(catalog))[group]
    sibling = next(i["id"] for i in catalog.slots["faceexpression"]["items"] if i["group"] == group and i["id"] != face)
    items = outfit_items(catalog) + [("faceexpression", sibling)]
    release.build_release(catalog, ["smile", "celebrate"], tmp_path, items=items)
    listing = listing_of(tmp_path)
    faces = [it for it in listing["items"] if it["slot"] == "faceexpression"]
    assert [(it["item"], it["group"], it["source"]) for it in faces] == [(group, group, source)]
    rec = faces[0]
    assert rec["ids"] == {"smile": f"{group}-smile", "celebrate": f"{group}-celebrate"}
    for motion in ("smile", "celebrate"):
        made = release.item_parts(catalog, manifest, "faceexpression", source, motion)
        assert [p["layerKey"] for p in rec["parts"][motion]] == [p.layer_key for p in made]
        data = parts_of(tmp_path, motion)
        for entry, part in zip(rec["parts"][motion], made):
            assert entry["file"].startswith(f"lottie/{motion}/faceexpression/{group}-{motion}/")
            assert animation_of(tmp_path / entry["file"]) == part.lottie
            assert data[part_key("faceexpression", f"{group}-{motion}", entry["file"])] == part.lottie
    assert not any(it["slot"] == "faceexpression" and it["item"] in (face, sibling) for it in listing["items"])


def test_a_motion_name_with_a_dash_is_refused_before_writing(store, catalog, tmp_path, monkeypatch):
    """A face's id is <group>-<motion> and the service reads the group before the last "-": a motion named with one would not be."""
    monkeypatch.setattr(release, "check_motions", lambda names: {"ok": list(names), "blocked": {}, "unsupported": {}, "unknown": []})
    monkeypatch.setattr(release, "refusal", lambda names, verdict: "")
    with pytest.raises(ValueError, match="얼굴 id"):
        release.build_release(catalog, ["smile-2"], tmp_path / "out", items=outfit_items(catalog))
    assert not (tmp_path / "out").exists()


def test_a_written_file_is_the_part(store, catalog, tmp_path):
    release.build_release(catalog, ["smile"], tmp_path, items=[("hair", "hair001")])
    parts = release.item_parts(catalog, catalog_rig.load_manifest(), "hair", "hair001", "smile")
    got = listing_of(tmp_path)["items"][0]["parts"]["smile"]
    assert [(p["layerKey"], p["band"]) for p in got] == [(p.layer_key, p.band) for p in parts]
    for entry, part in zip(got, parts):
        assert animation_of(tmp_path / entry["file"]) == json.loads(json.dumps(part.lottie))
        assert animation_of(tmp_path / entry["file"])["op"] == catalog_rig.load_manifest()["motions"]["smile"]["frames"]


def test_build_release_lists_the_types_and_the_parts_of_each_type(typed_store, catalog, tmp_path):
    typed = list(TYPED_ITEMS.values())
    summary = release.build_release(catalog, ["wave"], tmp_path, items=outfit_items(catalog) + typed)
    listing = listing_of(tmp_path)
    assert listing["typePriority"] == ["tub", "animal", "cat", "suit", "legfix"]
    assert listing["typeLabels"] == {t: motion_types.TYPES[t] for t in listing["typePriority"]}
    assert summary["unsupported"] == [] and summary["failed"] == []
    got = {(it["slot"], it["item"]): it for it in listing["items"]}
    manifest = catalog_rig.load_manifest()
    for kind, (slot, item) in TYPED_ITEMS.items():  # (its own parts: as its own type moves it)
        assert got[(slot, item)]["motionType"] == kind and got[(slot, item)]["status"] == "ok"
        want = release.item_parts(catalog, manifest, slot, item, "wave")
        assert [(p["layerKey"], p["band"]) for p in got[(slot, item)]["parts"]["wave"]] == [(p.layer_key, p.band) for p in want]
    assert {it["motionType"] for key, it in got.items() if key not in typed} == {"human"}
    seen = set()
    for (slot, item), it in got.items():
        versions = (it.get("variants") or {}).get("wave", {})
        # a combination moves by the first type of the priority: an item has versions for the types that come before its own
        assert set(versions) <= {t for t in TYPED_ITEMS if release.rank_of(t) < release.rank_of(it["motionType"])}, (slot, item)
        own_files = {p["file"] for p in it["parts"]["wave"]}
        for vtype, plist in versions.items():
            seen.add(vtype)
            want = release.item_parts(catalog, manifest, slot, it.get("source", item), "wave", vtype)
            assert [(p["layerKey"], p["band"]) for p in plist] == [(p.layer_key, p.band) for p in want], (slot, item, vtype)
            for entry, part in zip(plist, want):
                assert animation_of(tmp_path / entry["file"]) == json.loads(json.dumps(part.lottie)), (slot, item, vtype)
            assert any(e["file"] not in own_files for e in plist), (slot, item, vtype)  # (else there is no version)
    assert "variants" not in got[("spitem", "spitem001")]  # (a tub's combinations all move as a tub)
    assert {"tub", "suit"} <= seen
    # one file for one Lottie: the same part of the same item is not written twice, for the person's and for the types'
    files, groups = set(), {}
    for it, entry in listed_parts(listing, "wave"):
        files.add(entry["file"])
        groups.setdefault((it["slot"], it["item"], entry["layerKey"], entry["band"]), set()).add(entry["file"])
    for key, names in groups.items():
        lotties = [json.dumps(animation_of(tmp_path / f), sort_keys=True) for f in sorted(names)]
        assert len(set(lotties)) == len(lotties), key
    found = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file() and p.relative_to(tmp_path).parts[0] == "lottie"}
    assert found == files
    assert summary["parts"] == len(files) and summary["bytes"] == sum((tmp_path / f).stat().st_size for f in files)
    for it, entry in listed_parts(listing, "wave"):
        assert entry["bytes"] == (tmp_path / entry["file"]).stat().st_size


def test_a_type_that_cannot_be_made_is_null_in_the_list_and_reported(typed_store, catalog, tmp_path, monkeypatch):
    real = release.item_parts

    def parts(catalog_, manifest_, slot, item, motion, motion_type=None):
        if (slot, item, motion_type) == ("top", "top002", "suit"):
            raise release.StalePieces(slot, item, motion)
        return real(catalog_, manifest_, slot, item, motion, motion_type)
    monkeypatch.setattr(release, "item_parts", parts)
    summary = release.build_release(catalog, ["wave"], tmp_path, items=[("base", "-"), ("top", "top002"), TYPED_ITEMS["suit"]])
    listing = listing_of(tmp_path)
    top = entry_of(listing, "top", "top002")
    assert top["status"] == "ok" and top["parts"]["wave"] and top["variants"]["wave"] == {"suit": None}
    assert [(f["slot"], f["item"], f["motion"]) for f in summary["failed"]] == [("top", "top002", "wave")]
    assert summary["failed"][0]["error"].startswith("suit: ")
    assert entry_of(listing, "base", "-")["status"] == "ok"


def test_a_blocked_or_unsupported_motion_stops_before_writing(catalog, tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "user")
    user_motions.save("u_x", "엑스", "동작", designers_motion(), {}, "", None)
    items = [("base", "-")]
    out = tmp_path / "out"
    with pytest.raises(ValueError) as got:
        release.build_release(catalog, ["smile", "think"], out, items=items)
    lines = str(got.value).splitlines()
    assert f"think: {release.BLOCKED_ARM_FRONT}" in lines and not any(l.startswith("smile") for l in lines)
    with pytest.raises(ValueError) as got:
        release.build_release(catalog, ["u_x"], out, items=items)
    assert f"u_x: {release.UNSUPPORTED_USER_MOTION}" in str(got.value).splitlines()
    with pytest.raises(ValueError) as got:  # one line per refused motion, in the order given
        release.build_release(catalog, ["u_x", "smile", "thanks", "think"], out, items=items)
    assert str(got.value).splitlines()[1:] == [  # (a first line says what is wrong)
        f"u_x: {release.UNSUPPORTED_USER_MOTION}", f"thanks: {release.BLOCKED_ARM_FRONT}",
        f"think: {release.BLOCKED_ARM_FRONT}"]
    for motions in ([], ["no_such_motion"]):
        with pytest.raises(ValueError):
            release.build_release(catalog, motions, out, items=items)
    assert not out.exists()  # (not even the folder)


def test_the_refusal_text_has_one_line_per_motion_with_its_reason(catalog, tmp_path, monkeypatch):
    """The text of a release refused for its motions (build_release's ValueError, the server's 400): a heading line, then a
    line "<motion>: <reason>" for each motion that cannot be released, in the order given; None when none is refused."""
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    user_motions.save("u_x", "엑스", "동작", designers_motion(), {}, "", None)
    names = ["u_x", "smile", "thanks", "think"]
    assert release.refusal(names, release.check_motions(names)) == (
        "릴리즈할 수 없는 모션이 있습니다:\n"
        "u_x: 디자이너가 만든 모션은 아직 릴리즈할 수 없습니다\n"
        "thanks: 몸 앞으로 오는 팔\n"
        "think: 몸 앞으로 오는 팔")
    assert release.refusal(["smile", "wave"], release.check_motions(["smile", "wave"])) is None
    with pytest.raises(ValueError) as got:  # (build_release says it in the same words)
        release.build_release(catalog, names, tmp_path / "out", items=[("base", "-")])
    assert str(got.value) == release.refusal(names, release.check_motions(names))


def test_a_mismatch_between_the_check_and_the_pieces_stops_the_release(store, catalog, tmp_path, monkeypatch):
    manifest = catalog_rig.load_manifest()
    items = outfit_items(catalog)
    shifted = [(slot, item) for slot, item in items for p in release.item_parts(catalog, manifest, slot, item, "think")
               if p.layer_key in ("top", "setup", "body", "bottom") and p.band != catalog.bands[p.layer_key]]
    assert shifted  # (the case is there: think's pieces hold an arm's copies)
    monkeypatch.setattr(release, "motion_status", lambda name, motions=None: {"motion": name, "status": "ok", "reason": None})
    out = tmp_path / "out"
    with pytest.raises(release.ReleaseMismatch) as got:
        release.build_release(catalog, ["think"], out, items=items)
    assert "think" in str(got.value) and "/".join(shifted[0]) in str(got.value)
    assert not (out / "release.json").exists() and not list(out.rglob("*.tmp"))


def test_stale_and_missing_items_are_listed_and_the_rest_go_on(store, catalog, tmp_path):
    manifest = copy.deepcopy(catalog_rig.load_manifest())
    manifest["items"]["hair/hair001"]["motions"]["smile"]["motionHash"] = "not-the-motion"  # smile is stale
    shared = catalog_rig.shared_rigs(catalog)
    nothing = next(i["id"] for i in catalog.slots["hair"]["items"]
                   if "/".join(catalog_rig.rig_source(shared, "hair", i["id"])) not in manifest["items"])  # no pieces
    items = [("hair", "hair001"), ("hair", nothing), ("base", "-"), ("top", "top002")]
    summary = release.build_release(catalog, ["smile", "celebrate"], tmp_path, items=items, manifest=manifest)
    listing = listing_of(tmp_path)
    got = {(it["slot"], it["item"]): it for it in listing["items"]}
    assert [(it["slot"], it["item"]) for it in listing["items"]] == items  # (the order given)
    assert got[("hair", "hair001")]["status"] == "stale" and list(got[("hair", "hair001")]["parts"]) == ["celebrate"]
    assert got[("hair", nothing)]["status"] == "stale" and got[("hair", nothing)]["parts"] == {}
    assert got[("hair", nothing)]["reason"] and got[("hair", "hair001")]["reason"]
    for ok in (("base", "-"), ("top", "top002")):
        assert got[ok]["status"] == "ok" and got[ok]["reason"] is None and list(got[ok]["parts"]) == ["smile", "celebrate"]
    assert [(f["slot"], f["item"], f["motion"]) for f in summary["failed"]] == [
        ("hair", "hair001", "smile"), ("hair", nothing, "smile"), ("hair", nothing, "celebrate")]
    assert all(f["error"] and set(f) == {"slot", "item", "motion", "error"} for f in summary["failed"])
    assert not (tmp_path / "lottie" / "smile" / "hair" / nothing).exists()  # (nothing written for what failed)
    assert summary["items"] == 3  # (the items with files)
    assert summary["parts"] == len(listed_files(listing)) and all((tmp_path / f).is_file() for f in listed_files(listing))


def test_a_failure_beats_stale_and_ok_in_the_item_status(store, catalog, tmp_path, monkeypatch):
    manifest = copy.deepcopy(catalog_rig.load_manifest())
    manifest["items"]["top/top002"]["motions"]["celebrate"]["motionHash"] = "not-the-motion"  # celebrate is stale
    real = release.item_parts

    def parts(catalog_, manifest_, slot, item, motion):
        if (slot, item, motion) == ("top", "top002", "smile"):
            raise RuntimeError("boom")
        return real(catalog_, manifest_, slot, item, motion)
    monkeypatch.setattr(release, "item_parts", parts)
    summary = release.build_release(catalog, ["smile", "celebrate", "wave"], tmp_path,
                                    items=[("base", "-"), ("top", "top002")], manifest=manifest)
    top = entry_of(listing_of(tmp_path), "top", "top002")
    assert top["status"] == "failed" and list(top["parts"]) == ["wave"] and "boom" in top["reason"]
    assert [(f["motion"], "boom" in f["error"]) for f in summary["failed"]] == [("smile", True), ("celebrate", False)]
    assert entry_of(listing_of(tmp_path), "base", "-")["status"] == "ok"


def test_unsupported_items_are_listed_with_their_reason(store, catalog, tmp_path):
    """What is refused now: an item with two catalog layers of one layerKey. (The special items, the suits and the outfits of
    too many points are released: test_build_release_lists_the_types_and_the_parts_of_each_type.)"""
    doubled = with_doubled_layer(catalog, "hair", "hair001")
    targets, unsupported = release.release_items(doubled), release.unsupported_items(doubled)
    assert unsupported == [{"slot": "hair", "item": "hair001", "reason": release.UNSUPPORTED_DUPLICATE_LAYERS}]
    assert release.unsupported_items(catalog) == []
    assert targets[0] == ("base", "-") and ("hair", "hair028") in targets and ("top", "top002") in targets
    assert ("hair", "hair001") not in targets
    sources = dict(face_groups(catalog)).values()  # (the faces: the one each group is made of, what the pieces are made for)
    asset_items = [(slot, i["id"]) for slot, spec in catalog.slots.items() if catalog.kind(slot) == "asset" and slot != "emoji"
                   for i in spec["items"] if slot != "faceexpression" or i["id"] in sources]
    assert sorted(release.release_items(catalog)) == sorted(asset_items + [("base", "-")])  # (no emoji, no palette)
    assert all(release.item_supported(doubled, *t) == (True, None) for t in targets)
    out = tmp_path / "out"
    summary = release.build_release(doubled, ["smile"], out, items=[("base", "-"), ("hair", "hair001")])
    assert summary["unsupported"] == [{"slot": "hair", "item": "hair001", "reason": release.UNSUPPORTED_DUPLICATE_LAYERS}]
    assert summary["failed"] == [] and summary["items"] == 1
    entry = entry_of(listing_of(out), "hair", "hair001")
    assert (entry["status"], entry["reason"], entry["parts"], entry["marks"]) == (
        "unsupported", release.UNSUPPORTED_DUPLICATE_LAYERS, {}, [])
    assert not (out / "lottie" / "smile" / "hair" / "hair001").exists()
    assert entry_of(listing_of(out), "base", "-")["status"] == "ok"


def test_marks_from_the_caller_are_written_to_the_list(store, catalog, tmp_path):
    marks = {"hair/hair001": ["신규"], "top/top002": ["다시 맞춰야 함"], "shoes/not_in_the_release": ["신규"]}
    release.build_release(catalog, ["smile"], tmp_path, items=[("base", "-"), ("hair", "hair001"), ("top", "top002")],
                          marks=marks)
    listing = listing_of(tmp_path)
    assert entry_of(listing, "hair", "hair001")["marks"] == ["신규"]
    assert entry_of(listing, "top", "top002")["marks"] == ["다시 맞춰야 함"]
    assert entry_of(listing, "base", "-")["marks"] == []
    assert len(listing["items"]) == 3
    assert marks["hair/hair001"] == ["신규"]  # (the caller's own lists are not changed)


def test_a_face_group_carries_the_marks_of_all_its_members(store, catalog, tmp_path):
    group, _ = face_groups(catalog)[0]
    marks = {f"faceexpression/{group}-03": ["신규"], f"faceexpression/{group}-05": ["다시 맞춰야 함", "신규"]}
    release.build_release(catalog, ["smile"], tmp_path, items=[("base", "-"), ("faceexpression", f"{group}-01")],
                          marks=marks)
    assert entry_of(listing_of(tmp_path), "faceexpression", group)["marks"] == ["신규", "다시 맞춰야 함"]


def test_progress_counts_the_items(store, catalog, tmp_path):
    seen = []
    items = [("base", "-"), ("hair", "hair001"), ("top", "top002")]
    release.build_release(catalog, ["smile", "wave"], tmp_path, items=items, progress=lambda *a: seen.append(a))
    assert [(d, t) for d, t, _ in seen] == [(0, 3), (1, 3), (2, 3), (3, 3)]
    assert all(isinstance(m, str) and m for _, _, m in seen)


def test_an_item_that_is_not_in_the_catalog_is_a_value_error_before_writing(store, catalog, tmp_path):
    out = tmp_path / "out"
    with pytest.raises(ValueError):
        release.build_release(catalog, ["smile"], out, items=[("hair", "no_such_hair")])
    assert not out.exists()


def test_a_motion_the_store_has_not_made_is_a_value_error_before_writing(catalog, tmp_path):
    out = tmp_path / "out"
    with pytest.raises(ValueError):
        release.build_release(catalog, ["smile"], out, items=[("base", "-")],
                              manifest={"format": catalog_rig.FORMAT, "items": {}})
    assert not out.exists()


@pytest.mark.parametrize("how", ["read_only_folder", "a_file_in_the_way", "the_list_cannot_be_written"])
def test_an_unwritable_output_folder_is_a_korean_error_and_leaves_no_list(store, catalog, tmp_path, how):
    out = tmp_path / "out"
    if how == "read_only_folder":
        if os.geteuid() == 0:
            pytest.skip("root writes to a read-only folder")
        out.mkdir()
        out.chmod(0o500)
    elif how == "a_file_in_the_way":
        out.write_text("not a folder")
    else:
        out.mkdir()
        (out / "release.json.tmp").mkdir()  # (the list's temporary name is taken: a folder that already has a release.json is refused)
    try:
        with pytest.raises(ValueError) as got:
            release.build_release(catalog, ["smile"], out, items=[("base", "-"), ("hair", "hair001")])
    finally:
        if out.is_dir():
            out.chmod(0o700)
    assert re.search(r"[가-힣]", str(got.value))
    if how == "the_list_cannot_be_written":
        assert "release.json" in str(got.value)  # (it got as far as the list: the parts were written, the list was not)
    assert not out.is_file() or out.read_text() == "not a folder"  # (what was in the way is left as it was)
    assert not (out / "release.json").is_file()
    assert not [p for p in (out.rglob("*.tmp") if out.is_dir() else []) if p.is_file()]


def test_without_items_a_release_goes_over_every_item_of_the_catalog(store, catalog, tmp_path):
    doubled = with_doubled_layer(catalog, "hair", "hair001")  # (the one item a release refuses)
    summary = release.build_release(doubled, ["smile"], tmp_path)
    listing = listing_of(tmp_path)
    unsupported = {(u["slot"], u["item"]) for u in release.unsupported_items(doubled)}
    wanted = [release._face_target(doubled, *i) for i in release.release_items(doubled)] + sorted(unsupported)  # (a face: its group)
    assert sorted((it["slot"], it["item"]) for it in listing["items"]) == sorted(wanted)
    assert unsupported and {(u["slot"], u["item"]) for u in summary["unsupported"]} == unsupported
    by_status = {}
    for it in listing["items"]:
        by_status.setdefault(it["status"], []).append((it["slot"], it["item"]))
        assert (it["status"] == "unsupported") == ((it["slot"], it["item"]) in unsupported)
        assert bool(it["parts"]) == (it["status"] == "ok"), it  # (one motion: files only for an item that is made)
    assert set(by_status) == {"ok", "stale", "unsupported"} and ("base", "-") in by_status["ok"]
    assert {(f["slot"], f["item"]) for f in summary["failed"]} == set(by_status["stale"])


def snapshot_of(folder):
    """{relative path: bytes (None for a folder)} of everything under the folder."""
    return {p.relative_to(folder).as_posix(): (p.read_bytes() if p.is_file() else None) for p in sorted(folder.rglob("*"))}


def test_a_folder_that_already_has_a_list_is_refused_and_left_untouched(store, catalog, tmp_path):
    out = tmp_path / "out"
    old_part = out / "lottie" / "smile" / "base" / "-" / "body.lottie"
    old_part.parent.mkdir(parents=True)
    old_part.write_bytes(b"an earlier part")
    (out / "release.json").write_text('{"format": 1, "an": "earlier list"}')
    (out / "notes.txt").write_text("not ours")
    before = snapshot_of(out)
    with pytest.raises(ValueError) as got:
        release.build_release(catalog, ["smile"], out, items=[("base", "-"), ("hair", "hair001")])
    assert re.search(r"[가-힣]", str(got.value)) and "release.json" in str(got.value)  # (says why: a new folder is needed)
    assert snapshot_of(out) == before  # (no file or folder made, none changed or deleted)
    assert (out / "release.json").read_bytes() == b'{"format": 1, "an": "earlier list"}'
    with pytest.raises(ValueError) as got:  # a motion that cannot be released keeps its own error
        release.build_release(catalog, ["think"], out, items=[("base", "-")])
    assert release.BLOCKED_ARM_FRONT in str(got.value) and "release.json" not in str(got.value)
    assert snapshot_of(out) == before
    (out / "release.json").unlink()  # (a folder without a list, even one with files in it, is built into)
    release.build_release(catalog, ["smile"], out, items=[("base", "-")])
    assert (out / "release.json").is_file() and (out / "notes.txt").read_text() == "not ours"


# ---------------------------------------------------------------- the page in the folder (catalog/release/, built in)
# the sha256 of the viewer-data.js that tools/build_catalog_viewer.py wrote from tests/fixtures/catalog (the corrections of
# catalog/fixes.json applied), recorded before viewer_data_text was taken out of build()
VIEWER_DATA_SHA256 = "8671602ba42781883fe7937eebca567e3b1ac5b6534d7ea6ecbeaff0458e4e4f"
FIXTURE_CATALOG = ROOT / "tests" / "fixtures" / "catalog"
RECORDED_CORE = ROOT / "tests" / "fixtures" / "viewer_core_expected.json"  # what the studio's resolveAvatar said, per SELECTIONS entry


def test_build_catalog_viewer_still_writes_the_same_bytes(tmp_path):
    base = tmp_path / "catalog"
    shutil.copytree(FIXTURE_CATALOG, base, ignore=shutil.ignore_patterns("viewer-data.js"))  # (a copy: never into the fixture)
    fixes = ROOT / "catalog" / "fixes.json"
    result = build_catalog_viewer.build(base, fixes, None)
    written = (base / "viewer-data.js").read_bytes()
    assert hashlib.sha256(written).hexdigest() == VIEWER_DATA_SHA256
    assert result["version"] == "0.52.5" and result["files"] and result["dropped"] == []
    text = build_catalog_viewer.viewer_data_text(base, fixes)  # (the text build() writes)
    assert text.encode("utf-8") == written
    assert (FIXTURE_CATALOG / "viewer-data.js").read_bytes() == written  # (the fixture's own is the same file)


STALE_ITEM = ("headitem", "headitem003")


@pytest.fixture(scope="module")
def page_release(typed_store, catalog, tmp_path_factory):
    """A release folder (celebrate and smile) of the outfit's items and these: hair028 (a rule of a test locks it), setup001
    (worn instead of the top, the bottom, the shoes and the socks), the four typed items, a hair with two catalog layers of
    one layerKey (unsupported: the catalog it is built from has the doubled layer) and STALE_ITEM (its smile pieces are not
    current: it has the celebrate parts and is listed "stale"). -> (folder, the unsupported hair's id)."""
    used = {"hair001", "hair028"}
    hair = next(i["id"] for i in catalog.slots["hair"]["items"]
                if i["id"] not in used and any((l.get("assets") or {}).get("svg") for l in i["layers"]))
    doubled = with_doubled_layer(catalog, "hair", hair)
    manifest = copy.deepcopy(catalog_rig.load_manifest())
    manifest["items"]["/".join(STALE_ITEM)]["motions"]["smile"]["motionHash"] = "not-the-motion"
    out = tmp_path_factory.mktemp("page_release")
    summary = release.build_release(doubled, ["celebrate", "smile"], out, manifest=manifest, items=outfit_items(catalog) + [
        ("hair", "hair028"), ("setup", "setup001"), *TYPED_ITEMS.values(), ("hair", hair), STALE_ITEM])
    assert [(f["slot"], f["item"], f["motion"]) for f in summary["failed"]] == [(*STALE_ITEM, "smile")]
    assert [u["item"] for u in summary["unsupported"]] == [hair]
    return out, hair


def open_page(folder, selection, motion, clicks=()):
    """What the release folder's page shows on the selection and the motion (tests/viewer_release_page.js), after the buttons
    clicked ([slot, item] each; item None: the slot's 없음). The selection is a dict (the address holds it), None (no selection in
    the address) or a string, which is the address's selection as it is (the harness: "raw:...")."""
    given = "" if selection is None else selection if isinstance(selection, str) else json.dumps(selection)  # (None: the page's default)
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_release_page.js"), str(folder), given, motion,
                          json.dumps(list(clicks))], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    return json.loads(out)


def part_key(slot, item, file):
    """The data-part of a part of the page, and its key in data/parts-<motion>.js: <slot>/<item>/<the file's name without .lottie>."""
    return f"{slot}/{item}/{Path(file).stem}"


def parts_of(folder, motion):
    """{key: Lottie} of data/parts-<motion>.js."""
    text = (folder / "data" / f"parts-{motion}.js").read_text(encoding="utf-8")
    head = f"window.PARTS = window.PARTS || {{}};\nwindow.PARTS[{json.dumps(motion)}] = "
    assert text.startswith(head) and text.endswith(";\n")
    return json.loads(text[len(head):-2])


def global_of(folder, name, line):
    """The value of a global data/catalog.js sets on its line (the lines: a comment, AVATAR_CATALOG, AVATAR_THUMBS, AVATAR_FILES)."""
    prefix = f"window.{name} = "
    got = (folder / "data" / "catalog.js").read_text(encoding="utf-8").split("\n")[line]
    assert got.startswith(prefix) and got.endswith(";"), name
    return json.loads(got[len(prefix):-1])


def listed_name(record, motion):
    """The name an item's parts have in the motion's folder and page key: a face group's id in the motion, else the item."""
    return record.get("ids", {}).get(motion, record["item"])


def listed_parts(listing, motion):
    """Every part of every item in the motion, the type versions' too: [(item's record, the part's entry)]."""
    out = []
    for it in listing["items"]:
        out += [(it, p) for p in it["parts"].get(motion, [])]
        for plist in (it.get("variants", {}).get(motion) or {}).values():
            out += [(it, p) for p in plist or []]
    return out


def test_the_folder_holds_the_page_and_the_data_it_reads(page_release, catalog):
    out, _ = page_release
    listing = listing_of(out)
    others = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p.relative_to(out).parts[0] not in ("lottie", "thumbs")}
    assert others == {"release.json"} | page_files(["celebrate", "smile"])
    for name, source in (("index.html", "release/index.html"), ("viewer.js", "release/viewer.js"),
                         ("vendor/lottie.min.js", "vendor/lottie.min.js")):
        assert (out / name).read_bytes() == (ROOT / "catalog" / source).read_bytes(), name
    # the list, as the page reads it
    text = (out / "data" / "release.js").read_text(encoding="utf-8")
    assert text.startswith("window.RELEASE = ") and text.endswith(";\n")
    assert json.loads(text[len("window.RELEASE = "):-2]) == listing
    # the parts, a file a motion: the Lottie of every listed part, under <slot>/<item>/<file stem>
    for motion in ("celebrate", "smile"):
        listed = {part_key(it["slot"], listed_name(it, motion), p["file"]): p["file"] for it, p in listed_parts(listing, motion)}
        got = parts_of(out, motion)
        assert got.keys() == listed.keys() and len(listed) > 12
        for key, file in listed.items():
            assert got[key] == animation_of(out / file), key
    # the catalog: what the studio reads of it (the corrections applied), and the thumbnails of the items the list has
    data = global_of(out, "AVATAR_CATALOG", 1)
    assert data["version"] == catalog.version and set(data["slots"]) == set(catalog.slots)
    assert data["rules"] == catalog.raw["rules"] and data["layerBands"] == catalog.bands
    layers = next(i for i in data["slots"]["hair"]["items"] if i["id"] == "hair028")["layers"]
    assert sorted(l["layerKey"] for l in layers) == ["back_hair", "core_hair", "front_hair"]  # (hair028's second front_hair, fixed)
    assert global_of(out, "AVATAR_FILES", 3) == {}
    thumbs = global_of(out, "AVATAR_THUMBS", 2)
    listed_items = {f"{it['slot']}/{it.get('source', it['item'])}" for it in listing["items"]}  # (a face group: its source's picture)
    assert thumbs and set(thumbs) <= listed_items and "spitem/spitem001" in listed_items
    for key, rel in thumbs.items():
        assert re.fullmatch(r"thumbs/[A-Za-z0-9_./-]+\.png", rel) and not rel.startswith("/"), rel
        slot, item = key.split("/")
        pngs = [catalog.dir / l["assets"]["png"] for l in catalog.item(slot, item)["layers"] if (l.get("assets") or {}).get("png")]
        assert (out / rel).read_bytes() in [p.read_bytes() for p in pngs], key  # (the item's own picture, copied)
    assert {f"thumbs/{p.relative_to(out / 'thumbs').as_posix()}" for p in (out / "thumbs").rglob("*") if p.is_file()} == set(thumbs.values())


def test_the_built_folders_core_is_the_studios_file(page_release):
    out, _ = page_release
    assert (out / "avatar-core.js").read_bytes() == (ROOT / "catalog" / "studio" / "avatar-core.js").read_bytes()


def test_a_parts_file_is_a_whole_object_whatever_the_parts_come_in(tmp_path):
    """data/parts-<motion>.js is written a few parts at a time: no comma before the first part (an item with none comes first
    too), a comma between the rest, and an object nothing was put in is an empty one."""
    path = tmp_path / "parts-wave.js"
    out = release._PartsFile(path, "wave")
    out.add([])  # (an item that has no parts for the motion)
    out.add([("base/-/body", {"layers": [1]}), ("hair/hair001/back_hair", {"layers": []})])
    out.add([])
    out.add([("top/top002/top", {"nm": "é"})])
    out.finish()
    head = 'window.PARTS = window.PARTS || {};\nwindow.PARTS["wave"] = '
    text = path.read_text(encoding="utf-8")
    assert text.startswith(head) and text.endswith(";\n")
    assert json.loads(text[len(head):-2]) == {"base/-/body": {"layers": [1]}, "hair/hair001/back_hair": {"layers": []},
                                              "top/top002/top": {"nm": "é"}}
    empty = release._PartsFile(tmp_path / "parts-none.js", "none")
    empty.add([])
    empty.finish()
    assert (tmp_path / "parts-none.js").read_text(encoding="utf-8") == head.replace("wave", "none") + "{};\n"


def test_a_missing_page_file_stops_the_release_before_anything_is_written(catalog, tmp_path, monkeypatch):
    monkeypatch.setitem(release.PAGE_SOURCES, "viewer.js", tmp_path / "no_such_viewer.js")
    out = tmp_path / "out"
    with pytest.raises(ValueError) as got:
        release.build_release(catalog, ["smile"], out, items=[("base", "-")])
    assert re.search(r"[가-힣]", str(got.value)) and "no_such_viewer.js" in str(got.value)
    assert not out.exists()


def test_a_page_file_that_cannot_be_written_stops_the_release_before_the_list(store, catalog, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "thumbs").write_text("a file where the thumbnails go")
    with pytest.raises(ValueError) as got:
        release.build_release(catalog, ["smile"], out, items=[("base", "-"), ("hair", "hair001")])
    assert re.search(r"[가-힣]", str(got.value)) and "thumbs" in str(got.value)
    assert not (out / "release.json").exists() and not list(out.rglob("*.tmp"))  # (the list is written last, after the page)
    assert (out / "thumbs").read_text() == "a file where the thumbnails go"


@needs_chrome
def test_the_release_folder_opens_without_a_server_and_stacks_the_parts_by_band(page_release, catalog):
    out, _ = page_release
    listing = listing_of(out)
    shown = open_page(out, SELECTIONS["outfit"], "celebrate")
    assert shown["errors"] == [] and shown["externalRequests"] == 0
    # (what the studio's resolveAvatar says the selection shows: recorded before the core moved out of avatar.js)
    recorded = json.loads(RECORDED_CORE.read_text())["selections"]["outfit"]["resolved"]["parts"]
    wanted = {(p["slotKey"], p["itemId"], p["layerKey"]) for p in recorded}
    face = SELECTIONS["outfit"]["faceexpression"]
    expected, where = [], {}
    for it in listing["items"]:
        for p in it["parts"].get("celebrate", []):
            key = part_key(it["slot"], listed_name(it, "celebrate"), p["file"])
            source = it.get("source", it["item"])  # (a face group: the catalog face it is made of)
            where[key] = (it["slot"], source, p["layerKey"], p["band"])
            if it["status"] == "ok" and ((it["slot"], source, p["layerKey"]) in wanted
                                         or (p["kind"] == "effect" and (it["slot"], source) == (FACE, face))):
                expected.append((p["band"], key))
    assert shown["layers"] == [key for _, key in sorted(expected, key=lambda e: e[0])]  # (by band; equal ones in the list's order)
    bands = [where[key][3] for key in shown["layers"]]
    assert bands == sorted(bands) and len(set(shown["layers"])) == len(shown["layers"]) > 12
    effects = [key for key in shown["layers"] if where[key][2] == "effect"]
    face_name = listed_name(entry_of(listing, FACE, catalog.item(FACE, face)["group"]), "celebrate")
    assert face_name == f"{catalog.item(FACE, face)['group']}-celebrate"
    assert len(effects) > 1 and all(key.startswith(f"{FACE}/{face_name}/effect.") for key in effects)  # (the face's effects, parts of their own)
    # the same parts the stack of the pieces says (the Python twin of the studio's rules)
    manifest = catalog_rig.load_manifest()
    assert {where[key] for key in shown["layers"]} == {(p.slot, p.item, p.layer_key, p.band)
                                                       for p in shown_parts(catalog, manifest, SELECTIONS["outfit"], "celebrate")}
    # the header: the catalog version, when the release was made, the motion's hash
    celebrate = next(m for m in listing["motions"] if m["name"] == "celebrate")
    assert shown["motion"] == "celebrate"
    for text in (listing["catalogVersion"], listing["builtAt"], celebrate["hash"]):
        assert text in shown["info"], text
    # only the slots that are not required can be emptied
    slots = {it["slot"] for it in listing["items"] if it["slot"] != "base"}
    assert set(shown["noneSlots"]) == {s for s in slots if not catalog.slots[s].get("required")} and "hair" not in shown["noneSlots"]


@needs_chrome
def test_the_page_disables_unsupported_items(page_release, catalog):
    out, hair = page_release
    entry = entry_of(listing_of(out), "hair", hair)
    assert (entry["status"], entry["reason"]) == ("unsupported", release.UNSUPPORTED_DUPLICATE_LAYERS)
    shown = open_page(out, SELECTIONS["outfit"], "celebrate")
    assert shown["errors"] == []
    assert f"hair/{hair}" in shown["disabledItems"]
    assert release.UNSUPPORTED_DUPLICATE_LAYERS in shown["disabledTitles"][f"hair/{hair}"]  # (the title says why)
    for slot, item in outfit_items(catalog) + list(TYPED_ITEMS.values()):  # (what is worn, and made, can be picked)
        assert f"{slot}/{item}" not in shown["disabledItems"]
    # an address that names it does not draw it
    named = open_page(out, {**SELECTIONS["outfit"], "hair": hair}, "celebrate")
    assert named["errors"] == [] and not [k for k in named["layers"] if k.startswith(f"hair/{hair}/")]
    assert named["layers"], "the rest is drawn"


@needs_chrome
def test_the_page_does_not_draw_or_offer_an_item_that_is_stale(page_release):
    out, _ = page_release
    entry = entry_of(listing_of(out), *STALE_ITEM)
    assert entry["status"] == "stale" and list(entry["parts"]) == ["celebrate"]  # (it has parts for one of the two motions)
    key = "/".join(STALE_ITEM)
    shown = open_page(out, {**SELECTIONS["outfit"], STALE_ITEM[0]: STALE_ITEM[1]}, "celebrate")
    assert shown["errors"] == [] and key in shown["disabledItems"] and "낡" in shown["disabledTitles"][key]
    assert not [k for k in shown["layers"] if k.startswith(f"{key}/")] and shown["layers"]  # (its celebrate parts are not drawn)
    assert STALE_ITEM[0] in shown["noneSlots"]  # (the slot is there: the other of its items could be picked)


@needs_chrome
def test_the_page_greys_an_item_locked_by_a_rule(page_release, tmp_path):
    out, _ = page_release
    folder = tmp_path / "release"
    shutil.copytree(out, folder)
    # the catalog's own rules lock no item by a rule of their own that these folders reach (the studio's baseline never
    # exercised disableState): two of the test's, in the folder's data/catalog.js
    path, data = folder / "data" / "catalog.js", global_of(folder, "AVATAR_CATALOG", 1)
    lock = lambda rule_id, tag, slot, item: {"id": rule_id, "type": "MUTEX_TAG", "enabled": True, "priority": 1,  # noqa: E731
                                             "when": {"anySelectedHasTag": [tag]}, "then": {"disable": [{"slot": slot, "items": [item]}]}}
    data["rules"] += [lock("test_partial_locks_a_hair", "partial_outfit", "hair", "hair028"),
                      lock("test_setup_locks_a_top", "is_setup", "top", "top002")]
    lines = path.read_text(encoding="utf-8").split("\n")
    lines[1] = f"window.AVATAR_CATALOG = {json.dumps(data, ensure_ascii=False, separators=(',', ':'))};"
    path.write_text("\n".join(lines), encoding="utf-8")
    shown = open_page(folder, SELECTIONS["outfit"], "celebrate")  # (a top is worn: the first rule fires)
    assert shown["errors"] == []
    assert "hair/hair028" in shown["disabledItems"] and "규칙" in shown["disabledTitles"]["hair/hair028"]
    assert "hair/hair001" not in shown["disabledItems"] and "top/top002" not in shown["disabledItems"]
    shown = open_page(folder, SELECTIONS["outfit"], "celebrate", [["setup", "setup001"]])  # (a setup is worn: the second fires)
    assert "top/top002" in shown["disabledItems"] and "규칙" in shown["disabledTitles"]["top/top002"]
    assert "setup/setup001" not in shown["disabledItems"]


@needs_chrome
def test_picking_an_item_applies_the_rules_and_draws_what_the_studio_draws(page_release):
    out, _ = page_release
    partial = ("top/top002/", "bottom/bottom001/", "shoes/shoes001/", "socks/socks004/")
    shown = open_page(out, SELECTIONS["outfit"], "celebrate", [["setup", "setup001"]])  # (a setup takes the partial outfit off)
    assert shown["errors"] == []
    assert any(k.startswith("setup/setup001/") for k in shown["layers"])
    assert not [k for k in shown["layers"] if k.startswith(partial)]
    shown = open_page(out, SELECTIONS["outfit"], "celebrate", [["setup", "setup001"], ["top", "top002"]])  # (and a top, the setup)
    assert not [k for k in shown["layers"] if k.startswith("setup/")]
    assert any(k.startswith("top/top002/") for k in shown["layers"])
    shown = open_page(out, SELECTIONS["outfit"], "celebrate", [["facedeco", None]])  # (an emptied slot draws nothing)
    assert not [k for k in shown["layers"] if k.startswith("facedeco/")] and shown["errors"] == []
    shown = open_page(out, SELECTIONS["outfit"], "smile")  # (another motion: its own parts)
    assert shown["motion"] == "smile" and shown["errors"] == [] and shown["externalRequests"] == 0
    assert any(k.startswith("top/top002/") for k in shown["layers"])


def base64url(text):
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


@needs_chrome
def test_a_bad_address_does_not_break_the_page(page_release):
    """An address that is not a selection (or not an address) never blanks the page: what cannot be read is the page's default
    selection, a selection with parts that are not the catalog's keeps the rest (the studio's sanitizeSelection, in the
    shared core), a motion that was not released is the first released one."""
    out, _ = page_release
    first = listing_of(out)["motions"][0]["name"]
    default = open_page(out, None, first)
    assert default["errors"] == [] and default["layers"] and default["motion"] == first
    unreadable = {
        "not base64": "raw:!!!not-base64!!!",
        "base64 of what is no JSON": "raw:" + base64url("this is not JSON"),
        "a JSON array": json.dumps(["hair", "hair001"]),
        "a JSON string": json.dumps("hair001"),
        "a JSON number": "5",
        "a JSON null": "null",
        "constructor": json.dumps({"constructor": "x"}),  # (names Object.prototype has: not slots of the catalog)
        "__proto__": '{"__proto__": {"a": 1}}',
        "toString": json.dumps({"toString": "x"}),
        "hasOwnProperty": json.dumps({"hasOwnProperty": None}),
        "an unknown slot and an unknown item": json.dumps({"no_such_slot": "x", "hair": "no_such_hair"}),
        "the hash itself empty": "raw:",
    }
    for name, given in unreadable.items():
        shown = open_page(out, given, first)
        assert shown["errors"] == [] and shown["externalRequests"] == 0, name
        assert shown["layers"] == default["layers"] and shown["motion"] == first, name  # (the default selection)
    # a real slot with an unknown item: the slot is the default's, the rest of the selection is kept
    kept = open_page(out, {"hair": "hair999", "top": "top002", "constructor": "x"}, first)
    want = open_page(out, {"top": "top002"}, first)
    assert kept["errors"] == [] and kept["layers"] == want["layers"] and kept["layers"] != default["layers"]
    assert any(k.startswith("top/top002/") for k in kept["layers"]) and any(k.startswith("hair/hair001/") for k in kept["layers"])
    # a motion that is not in the release: the first one
    other = open_page(out, None, "no_such_motion")
    assert other["errors"] == [] and other["motion"] == first and other["layers"] == default["layers"]


# ---------------------------------------------------------------- the sizes the page shows
SIZE_TEXT = re.compile(r"(\d+(?:\.\d+)?) (B|KB|MB)\b")


def size_matches(text, size):
    """Whether a size the page shows (「12.3 KB」: decimal units, as Finder counts, one decimal for KB and two for MB) is the
    byte count `size` to the digit it shows."""
    got = SIZE_TEXT.search(text)
    if not got:
        return False
    unit, half = {"B": (1, 0), "KB": (1000, 50), "MB": (1_000_000, 5000)}[got.group(2)]
    return abs(float(got.group(1)) * unit - size) <= half + 1e-6


@needs_chrome
def test_the_face_picker_lists_one_button_an_impression_and_draws_its_face(page_release, catalog):
    """The faces are one a group: the picker has a button for each group the list has (its source face, named 인상 N), and the
    face drawn is the group's, named <group>-<motion>, whichever face of the group the address holds."""
    out, _ = page_release
    listing = listing_of(out)
    face = SELECTIONS["outfit"]["faceexpression"]
    group = catalog.item(FACE, face)["group"]
    sibling = next(i["id"] for i in catalog.slots[FACE]["items"] if i["group"] == group and i["id"] != face)
    faces = [it for it in listing["items"] if it["slot"] == FACE]
    labels = {g: spec["label"] for g, spec in catalog.slots[FACE]["itemGroups"].items()}
    for selection in (SELECTIONS["outfit"], {**SELECTIONS["outfit"], FACE: sibling}):
        shown = open_page(out, selection, "celebrate")
        assert shown["errors"] == []
        buttons = {k: v for k, v in shown["itemNames"].items() if k.startswith(f"{FACE}/")}
        assert buttons == {f"{FACE}/{it['source']}": labels[it["group"]] for it in faces}
        assert shown["selectedItems"][FACE] == f"{FACE}/{face}"  # (the group's button, whichever face of it is worn)
        assert any(key.startswith(f"{FACE}/{group}-celebrate/") for key in shown["layers"])


@needs_chrome
def test_the_page_lists_the_layers_of_the_combination_with_the_size_of_each_and_the_total(page_release):
    out, _ = page_release
    listing = listing_of(out)
    for motion in ("celebrate", "smile"):
        shown = open_page(out, SELECTIONS["outfit"], motion)
        assert shown["errors"] == [], motion
        parts = {part_key(it["slot"], listed_name(it, motion), p["file"]): p
                 for it in listing["items"] for p in it["parts"].get(motion, [])}
        rows = shown["layerRows"]
        assert rows and [r["part"] for r in rows] == list(reversed(shown["layers"])), motion  # (the top layer first)
        for r in rows:  # (layer, item, band, size)
            part = parts[r["part"]]
            assert r["cells"][0] == part["layerKey"] and r["cells"][2] == f"{part['band']:g}", r
            assert int(r["bytes"]) == part["bytes"] and size_matches(r["cells"][3], part["bytes"]), r
        total = sum(parts[key]["bytes"] for key in shown["layers"])
        summary = shown["layerSummary"]
        assert (summary["count"], int(summary["total"])) == (str(len(rows)), total), summary
        assert f"{len(rows)}개" in summary["text"] and size_matches(summary["text"], total), summary
    # a pick changes the list and the total
    first = open_page(out, SELECTIONS["outfit"], "celebrate")
    picked = open_page(out, SELECTIONS["outfit"], "celebrate", [["setup", "setup001"]])
    assert [r["part"] for r in picked["layerRows"]] == list(reversed(picked["layers"]))
    assert picked["layerRows"] != first["layerRows"] and picked["layerSummary"]["total"] != first["layerSummary"]["total"]
    # nothing is a number to make up for: every size on the page is a part's bytes (an emptied slot has no rows)
    emptied = open_page(out, SELECTIONS["outfit"], "celebrate", [["facedeco", None]])
    assert not [r for r in emptied["layerRows"] if r["part"].startswith("facedeco/")] and emptied["errors"] == []


@needs_chrome
def test_an_item_button_shows_the_size_of_its_parts_and_its_title_lists_them(page_release):
    out, _ = page_release
    listing = listing_of(out)
    for motion in ("celebrate", "smile"):
        shown = open_page(out, SELECTIONS["outfit"], motion)
        assert shown["errors"] == []
        sizes, titles = shown["itemSizes"], shown["itemTitles"]
        assert sizes
        for it in listing["items"]:
            key = f"{it['slot']}/{it.get('source', it['item'])}"  # (a face group's button is its source face)
            if key not in sizes:  # (the base has no button)
                continue
            parts = it["parts"].get(motion, []) if it["status"] == "ok" else []
            if not parts:
                assert sizes[key] == "", (motion, key)  # (an item the page does not draw shows no size)
                continue
            assert size_matches(sizes[key], sum(p["bytes"] for p in parts)), (motion, key, sizes[key])
            if key in shown["disabledItems"]:
                continue  # (the title of a locked item is the rule's words)
            lines = titles[key].split("\n")
            assert lines[0] == listed_name(it, motion) and len(lines) == len(parts) + 1, (motion, key, titles[key])
            for line, part in zip(lines[1:], parts):  # (a line for each part, in the list's order)
                assert line.startswith(part["layerKey"]) and size_matches(line, part["bytes"]), (motion, key, line)


@needs_chrome
def test_a_folder_made_before_the_sizes_were_listed_shows_no_size_and_says_so(page_release, tmp_path):
    out, _ = page_release
    folder = tmp_path / "release"
    shutil.copytree(out, folder)
    path, head = folder / "data" / "release.js", "window.RELEASE = "
    text = path.read_text(encoding="utf-8")
    assert text.startswith(head) and text.endswith(";\n")
    listing = json.loads(text[len(head):-2])
    for it in listing["items"]:
        for plist in it["parts"].values():
            for p in plist:
                del p["bytes"]
    path.write_text(head + json.dumps(listing, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    shown = open_page(folder, SELECTIONS["outfit"], "celebrate")
    assert shown["errors"] == [] and shown["layers"]
    assert [r["cells"][3] for r in shown["layerRows"]] == ["—"] * len(shown["layerRows"])
    assert shown["layerSummary"]["total"] is None and "용량 정보 없음" in shown["layerSummary"]["text"]
    assert set(shown["itemSizes"].values()) == {""}
    assert [r["part"] for r in shown["layerRows"]] == list(reversed(shown["layers"]))  # (the layers are listed all the same)


@needs_chrome
@pytest.mark.parametrize("motion", ["celebrate", "smile"])
def test_the_page_draws_a_typed_combination_with_the_parts_of_its_type(page_release, catalog, motion):
    out, _ = page_release
    listing = listing_of(out)
    manifest = catalog_rig.load_manifest()
    records = {(it["slot"], it.get("source", it["item"])): it for it in listing["items"]}
    sizes = {part_key(it["slot"], listed_name(it, motion), p["file"]): p["bytes"] for it, p in listed_parts(listing, motion)}
    for kind in TYPED_ITEMS:
        selection = typed_selection(kind)
        shown = open_page(out, selection, motion)
        assert shown["errors"] == [] and shown["externalRequests"] == 0, (kind, motion)
        assert shown["layerSummary"]["type"] == kind and shown["note"] == "", (kind, motion)
        want = []
        for p in shown_parts(catalog, manifest, selection, motion):  # (the Python twin: the list's parts of the type)
            it = records[(p.slot, p.item)]
            plist = ((it.get("variants") or {}).get(motion) or {}).get(kind) or it["parts"][motion]
            entry = next(e for e in plist if (e["layerKey"], e["band"]) == (p.layer_key, p.band))
            want.append(part_key(p.slot, listed_name(it, motion), entry["file"]))
        assert sorted(shown["layers"]) == sorted(want), (kind, motion)
        assert int(shown["layerSummary"]["total"]) == sum(sizes[k] for k in shown["layers"]), (kind, motion)  # (the types' sizes)
        if motion == "celebrate" and kind != "legfix":  # (the arms turn: what hangs from them is not the person's)
            assert [k for k in shown["layers"] if "@" in k], kind


@needs_chrome
def test_the_page_moves_a_combination_by_the_first_type_of_the_priority(page_release):
    out, _ = page_release
    plain = open_page(out, SELECTIONS["outfit"], "celebrate")
    assert plain["layerSummary"]["type"] == "human" and not [k for k in plain["layers"] if "@" in k]
    assert "모션 타입" not in plain["layerSummary"]["text"]
    suit_and_legs = open_page(out, {**SELECTIONS["outfit"], "setup": "setup036", "bottom": "bottom012"}, "celebrate")
    assert suit_and_legs["layerSummary"]["type"] == "suit"
    everything = open_page(out, {**typed_selection("tub"), "setup": "setup036", "bottom": "bottom012"}, "celebrate")
    assert everything["layerSummary"]["type"] == "tub"
    # picking a special item changes the type (the studio's rules may take other items off as it is worn: they stay off), and
    # taking it off puts the person's parts back
    worn = open_page(out, SELECTIONS["outfit"], "celebrate", [["spitem", "spitem001"]])
    assert worn["errors"] == [] and worn["layerSummary"]["type"] == "tub" and worn["layers"] != plain["layers"]
    assert "모션 타입 통형" in worn["layerSummary"]["text"]
    off = open_page(out, SELECTIONS["outfit"], "celebrate", [["spitem", "spitem001"], ["spitem", None]])
    assert off["errors"] == [] and off["layerSummary"]["type"] == "human" and off["layers"]
    assert not [k for k in off["layers"] if "@" in k or k.startswith("spitem/")]


@needs_chrome
def test_a_typed_items_button_says_its_motion_type(page_release):
    out, _ = page_release
    listing = listing_of(out)
    shown = open_page(out, SELECTIONS["outfit"], "celebrate")
    for kind, (slot, item) in TYPED_ITEMS.items():
        assert shown["badges"][f"{slot}/{item}"] == [listing["typeLabels"][kind]], kind
    labelled = {k for k, v in shown["badges"].items() if set(v) & set(listing["typeLabels"].values())}
    assert labelled == {f"{s}/{i}" for s, i in TYPED_ITEMS.values()}


def release_js_listing(folder):
    path, head = folder / "data" / "release.js", "window.RELEASE = "
    text = path.read_text(encoding="utf-8")
    assert text.startswith(head) and text.endswith(";\n")
    return path, head, json.loads(text[len(head):-2])


def write_release_js(path, head, listing):
    path.write_text(head + json.dumps(listing, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")


@needs_chrome
def test_a_type_the_list_could_not_make_is_not_drawn_and_the_page_says_so(page_release, tmp_path):
    out, _ = page_release
    folder = tmp_path / "release"
    shutil.copytree(out, folder)
    path, head, listing = release_js_listing(folder)
    held = SELECTIONS["outfit"]["bddeco"]
    target = next(it for it in listing["items"] if (it["slot"], it["item"]) == ("bddeco", held))
    target.setdefault("variants", {}).setdefault("celebrate", {})["tub"] = None
    write_release_js(path, head, listing)
    shown = open_page(folder, typed_selection("tub"), "celebrate")
    assert shown["errors"] == [] and shown["layers"]
    assert f"bddeco/{held}" in shown["note"] and "만들지 못했습니다" in shown["note"]
    assert not [k for k in shown["layers"] if k.startswith(f"bddeco/{held}/")]


@needs_chrome
def test_a_folder_made_before_the_types_were_listed_draws_every_item_as_a_persons(page_release, tmp_path):
    out, _ = page_release
    folder = tmp_path / "release"
    shutil.copytree(out, folder)
    path, head, listing = release_js_listing(folder)
    for key in ("typePriority", "typeLabels"):
        del listing[key]
    for it in listing["items"]:
        del it["motionType"]
        it.pop("variants", None)
    write_release_js(path, head, listing)
    shown = open_page(folder, typed_selection("tub"), "celebrate")
    assert shown["errors"] == [] and shown["layers"] and shown["layerSummary"]["type"] == "human"
    assert not [k for k in shown["layers"] if "@" in k]
