import motions as motion_defs
from auto_rig import build_rig
from catalog_model import Catalog
from catalog_scene import REFERENCE_SELECTION, build_scene
from export_lottie import export_lottie
import fragments
from fragments import REST
from motions import MOUTH_INNER
from rig_model import BoneMotion, Motion, Track

FACE_SPANS = {
    "idle": None, "talk": (4, 83), "wave": (12, 48), "sway": (12, 48), "smile": (10, 50), "hop": (8, 46), "angry": (8, 50),
    "cry": (8, 110), "tired": (10, 80), "nervous": (8, 50), "scared": (6, 50), "surprised": (4, 46),
    "think": (10, 78), "wink": (6, 46), "shy": (8, 50), "love": (6, 50), "bored": (10, 80),
    "dizzy": (6, 84), "sulky": (10, 78), "tease": (8, 50), "celebrate": (8, 76),
    "touched": (10, 78), "doubt": (10, 78), "unamused": (6, 80), "disgust": (6, 46), "curious": (6, 48),
    "awkward": (6, 50), "relief": (8, 80), "realize": (8, 48), "nod": (6, 44), "shake": (4, 44), "expect": (6, 46),
    "look_around": (8, 104), "sorry": (8, 76), "listen": (4, 112), "ponder": (8, 104), "thanks": (8, 76),
}


def test_face_spans_match_the_spec():
    assert {m.name: m.face_span for m in (make() for make in motion_defs.ALL)} == FACE_SPANS


def test_motion_hash_is_stable_and_follows_edits():
    a, b = motion_defs.smile(), motion_defs.smile()
    assert fragments.motion_hash(a) == fragments.motion_hash(b)
    b.bones["head"].rotate.keys[1] = (b.bones["head"].rotate.keys[1][0], 9.0)
    assert fragments.motion_hash(a) != fragments.motion_hash(b)


def test_face_span_does_not_change_the_hash():
    a, b = motion_defs.smile(), motion_defs.smile()
    b.face_span = (1, 2)
    assert fragments.motion_hash(a) == fragments.motion_hash(b)


def test_bone_layers_from_tracks_equal_the_exported_bones(tmp_path):
    rig, canvas = build_rig(build_scene(REFERENCE_SELECTION, tmp_path, Catalog(), bake_colors=False))
    names = list(rig.bones)
    for make in (motion_defs.wave, motion_defs.dizzy, motion_defs.surprised):
        motion = make()
        exported = {l["nm"]: l for l in export_lottie(rig, motion, canvas, only=set())["layers"] if l["ty"] == 3}
        tracks = fragments.motion_tracks(motion)
        for i, name in enumerate(names):
            bone = rig.bones[name]
            parent = names.index(bone.parent) + 1000 if bone.parent else None
            built = fragments.bone_layer(name, list(bone.pivot), 1000 + i, parent, tracks)
            assert built == exported[f"bone:{name}"], (motion.name, name)


def static_of(rig, canvas, owned, slot, item):
    lottie = export_lottie(rig, REST, canvas, only=set(owned))
    return fragments.item_fragment(rig, lottie, owned, {"slot": slot, "item": item, "motion": "static"})


def changed(item_rigs, slot, item, motion):
    _, rig, canvas, owned = item_rigs(slot, item)
    return fragments.motion_layers(rig, motion, owned, static_of(rig, canvas, owned, slot, item))


def test_hair_never_needs_a_motion_fragment(item_rigs):
    for make in motion_defs.ALL:
        assert changed(item_rigs, "hair", "hair001", make()) == set()


def test_top_needs_one_only_when_the_arms_move(item_rigs):
    assert changed(item_rigs, "top", "top002", motion_defs.smile()) == set()
    assert changed(item_rigs, "top", "top002", motion_defs.wave()) != set()


def test_special_items_are_one_rigid_piece_on_root(item_rigs):
    # a special item replaces the body: not split per hand, not bent by the base body's arms
    for item in ("spitem001", "spitem002", "spitem003"):
        _, rig, _, owned = item_rigs("spitem", item)
        body = [n for n in owned if not n.endswith("_tail") and "~" not in n]
        assert [rig.report[n] for n in body] == [{"role": "prop", "bone": "root"}], item
        assert changed(item_rigs, "spitem", item, motion_defs.wave()) == set(), item


def test_only_the_cat_has_paws_and_legs_of_its_own(item_rigs):
    # catalog/special_limbs.json: spitem003's paws and legs cut from its drawing, each rigid on a bone of its own
    _, rig, _, owned = item_rigs("spitem", "spitem003")
    limbs = {n: rig.report[n]["bone"] for n in owned if "~" in n}
    assert limbs == {f"back_spitem~{l}": f"cat_{l}" for l in ("arm_R", "arm_L", "leg_L", "leg_R")}
    assert all(rig.bones[b].parent == "root" for b in limbs.values())
    order = [p["name"] for p in rig.parts]
    assert all(order.index(n) == order.index("back_spitem") + 1 + i for i, n in enumerate(limbs))  # behind the body
    for item in ("spitem001", "spitem002"):
        _, rig, _, owned = item_rigs("spitem", item)
        assert not [n for n in owned if "~" in n] and not [b for b in rig.bones if b.startswith("cat_")], item
    _, rig, _, _ = item_rigs("top", "top002")
    assert not [b for b in rig.bones if b.startswith("cat_")]


def test_a_special_items_tail_rides_on_its_own_bone(item_rigs):
    _, rig, _, owned = item_rigs("spitem", "spitem003")
    assert rig.report["back_spitem_tail"] == {"role": "tail_rigid", "bone": "tail0"}
    assert rig.bones["tail0"].parent == "root"
    assert rig.report["back_spitem"] == {"role": "prop", "bone": "root"}
    # the tail turns around where it leaves the body: its upper end, inside the cat's body
    import numpy as np
    from raster import part_mask
    parts = {p["name"]: p for p in rig.parts}
    tail = part_mask(parts["back_spitem_tail"], [545, 763])
    body = part_mask(parts["back_spitem"], [545, 763])
    ys, xs = np.nonzero(tail)
    x, y = (int(round(v)) for v in rig.bones["tail0"].pivot)
    assert body[y, x] and y - ys.min() < 15 and xs.min() <= x <= xs.max(), (x, y)
    for make in (motion_defs.wave, motion_defs.idle):  # rigid: it only follows its bone
        assert changed(item_rigs, "spitem", "spitem003", make()) == set()


def test_a_constant_nonrest_bone_pose_still_needs_a_motion_fragment(item_rigs):
    # forearm held at a constant 30 degree bend (no keyframe change): differs from rest,
    # so the skinned top still needs its own motion fragment for it (not just a moving pose).
    motion = Motion("constant_bend", 30, 10, bones={
        "forearm_R": BoneMotion(rotate=Track([(0, 30), (10, 30)]))})
    assert changed(item_rigs, "top", "top002", motion) != set()


def test_a_constant_zero_tint_does_not_need_a_motion_fragment(item_rigs):
    # the tint amount never leaves 0 (rest): no fill ever differs, so no fragment is needed.
    motion = Motion("no_tint", 30, 10, tints={"mouth": (MOUTH_INNER, Track([(0, 0.0), (10, 0.0)]))})
    assert "mouth" not in changed(item_rigs, "faceexpression", "faceexpression001-01", motion)


def test_face_changes_only_its_expressive_layers(item_rigs):
    names = changed(item_rigs, "faceexpression", "faceexpression001-01", motion_defs.smile())
    assert "mouth" in names
    assert "nose" not in names


def test_item_fragment_names_parent_bones_and_orders_layers(item_rigs):
    _, rig, canvas, owned = item_rigs("hair", "hair001")
    frag = static_of(rig, canvas, owned, "hair", "hair001")
    assert frag["layers"] and all("parent" not in l and "ind" not in l for l in frag["layers"])
    for layer in frag["layers"]:
        name = layer["parentBone"]
        while name:  # the whole chain is defined
            assert name in frag["bones"]
            name = frag["bones"][name]["parent"]
    orders = [m["order"] for m in frag["meta"]["layers"]]
    assert orders == sorted(orders)


def opacity_keys(prop):
    return [(k["t"], k["s"][0]) for k in prop["k"]]


def test_eye_cover_fade():
    assert fragments.eye_cover_opacity(None, 90) is None
    assert fragments.eye_cover_opacity((0, 90), 90) == {"a": 0, "k": 10}
    assert opacity_keys(fragments.eye_cover_opacity((8, 50), 60)) == [
        (0, 100), (2, 100), (8, 10), (50, 10), (56, 100), (60, 100)]
    # a span starting within the fade: it fades from frame 0
    assert opacity_keys(fragments.eye_cover_opacity((4, 46), 60)) == [
        (0, 100), (4, 10), (46, 10), (52, 100), (60, 100)]
    # a span ending within the fade at the end: back to 100 by the last frame
    assert opacity_keys(fragments.eye_cover_opacity((6, 84), 90)) == [
        (0, 100), (6, 10), (84, 10), (90, 100)]


def test_compose_dims_only_eye_covering_items():
    tracks = {"fr": 30, "op": 60, "bones": {}}
    frag = {"meta": {"layers": [{"nm": "a", "layerKey": "faceitem", "band": 810, "order": 0}]},
            "bones": {"head": {"pivot": [0, 0], "parent": None}},
            "layers": [{"ty": 4, "nm": "a", "parentBone": "head", "ks": {"o": {"a": 0, "k": 100}}, "shapes": []}]}
    fade = fragments.eye_cover_opacity((8, 50), 60)
    item = {"slot": "faceitem", "item": "x", "static": frag, "motion": None, "visible": {"faceitem"},
            "effects": True}
    dimmed, _ = fragments.compose_layers(tracks, [{**item, "coversEyes": True}], fade)
    plain, _ = fragments.compose_layers(tracks, [{**item, "coversEyes": False}], fade)
    assert dimmed[0]["ks"]["o"] == fade
    assert plain[0]["ks"]["o"] == {"a": 0, "k": 100}


def test_compose_dims_a_face_item_that_leaves_the_eyes_less():
    """The rule: a face item that covers much of the face goes to 10% while the face says something, the others
    (glasses) to 30%; an item of another slot stays as it is."""
    assert (fragments.EYE_COVER_FADE["opacity"], fragments.FACE_ITEM_FADE["opacity"]) == (10, 30)
    tracks = {"fr": 30, "op": 60, "bones": {}}
    frag = {"meta": {"layers": [{"nm": "a", "layerKey": "faceitem", "band": 810, "order": 0}]},
            "bones": {"head": {"pivot": [0, 0], "parent": None}},
            "layers": [{"ty": 4, "nm": "a", "parentBone": "head", "ks": {"o": {"a": 0, "k": 100}}, "shapes": []}]}
    over = fragments.eye_cover_opacity((8, 50), 60)
    less = fragments.eye_cover_opacity((8, 50), 60, fragments.FACE_ITEM_FADE)
    assert opacity_keys(less) == [(0, 100), (2, 100), (8, 30), (50, 30), (56, 100), (60, 100)]
    item = {"slot": "faceitem", "item": "x", "static": frag, "motion": None, "visible": {"faceitem"}, "effects": True}
    shown = lambda **flags: fragments.compose_layers(tracks, [{**item, **flags}], over, less)[0][0]["ks"]["o"]  # noqa: E731
    assert shown(coversEyes=True, faceItem=True) == over
    assert shown(coversEyes=False, faceItem=True) == less
    assert shown(coversEyes=False, faceItem=False) == {"a": 0, "k": 100}
    # a motion with no expression (idle): neither is dimmed
    assert fragments.compose_layers(tracks, [{**item, "faceItem": True}], None, None)[0][0]["ks"]["o"] == {"a": 0, "k": 100}



def test_cheeks_blush_only_with_the_flush():
    shown = {m.name for m in (make() for make in motion_defs.ALL) if "flush" in m.opacity}
    assert {"nervous", "shy", "love", "tease"} <= shown
    assert not any("blush_lines" in make().opacity for make in motion_defs.ALL)


def test_a_faint_item_still_has_a_shape(item_rigs):
    # facedeco012's freckles are drawn at 30% opacity: under the usual 50% cut its shape was
    # empty and rigging failed; a faint part is measured by whatever it draws
    _, rig, _, owned = item_rigs("facedeco", "facedeco012")
    x, y = rig.bones["cheeks"].pivot
    assert 150 < x < 400 and 290 < y < 360, (x, y)  # between the cheeks, where the freckles are


ACCESSORIES = {
    ("bditem", "backitem004"): ("root", ["flap_L", "flap_R"]),
    ("bditem", "backitem009"): ("root", ["flap_L", "flap_R"]),
    ("bditem", "backitem010"): ("root", ["flap_L", "flap_R"]),
    **{("headwear", f"headwear{n:03d}"): ("head", ["ear_L", "ear_R"]) for n in range(29, 39)},
    ("bddeco", "item005"): ("prop", list(__import__("accessories").PULSE_KINDS)), ("bddeco", "item006"): ("prop", ["flash"]),
    ("bddeco", "item007"): ("prop", ["flicker"]), ("bddeco", "item022"): ("prop", ["swing", *__import__("accessories").SPARKLE_KINDS]),
    ("bddeco", "item017"): ("prop", ["whirl"]), ("bddeco", "item001"): ("prop", ["ripple_1", "ripple_2"]),
    ("bddeco", "item021"): ("prop_R", ["tap"]),
    **{("bddeco", f"item0{n}"): ("prop", list(__import__("accessories").BUBBLE_KINDS)) for n in (24, 25, 26, 27)},
    ("bddeco", "item020"): ("prop", ["shake"]), ("bditem", "backitem007"): ("root", ["billow"]),
    ("bditem", "backitem011"): ("root", ["slosh"]),
    ("bditem", "backitem003"): ("root", list(__import__("accessories").FLAME_KINDS)),
    ("headwear", "headwear015"): ("head", ["sniff"]),
    ("headwear", "headwear007"): ("head", ["antenna_L", "antenna_R", "signal_L_1", "signal_L_2",
                                           "signal_R_1", "signal_R_2", "screen_1"]),
    # face items go where the eyes go when the head turns (auto_rig.FEATURES_BONE)
    ("faceitem", "faceitem012"): ("features", ["glint_1"]),
    ("faceitem", "faceitem015"): ("features", list(__import__("accessories").POWER_KINDS)),
    ("headitem", "headitem003"): ("headitem", ["float"]),
    ("headitem", "headitem014"): ("headitem", list(__import__("accessories").TWINKLE_KINDS)),
    ("headitem", "headitem008"): ("headitem", list(__import__("accessories").RAIN_KINDS)),
    ("headitem", "headitem010"): ("headitem", ["sway"]), ("headitem", "headitem012"): ("headitem", ["float", *__import__("accessories").DRIP_KINDS]),
    ("headwear", "headwear002"): ("head", ["buzz_1", "buzz_2"]), ("headwear", "headwear006"): ("head", ["steam_1", "steam_2"]),
    ("bditem", "backitem014"): ("root", ["wiggle"]), ("bddeco", "Item033"): ("prop", ["jelly"]),
    ("bddeco", "item023"): ("prop", ["spin"]), ("bddeco", "item012"): ("prop", list(__import__("accessories").SPARKLE_KINDS)),
    ("bddeco", "item010"): ("prop", ["flicker"]),
    ("bddeco", "Item030"): ("prop", ["fan"]), ("bditem", "backitem006"): ("root", ["wiggle"]),
}


def test_a_back_item_bends_only_when_it_is_a_tail(item_rigs):
    """A back item drawn behind the body is a tail (bending with the motions' tail tracks) only with the
    tailsway setting; a popsicle, a fan or a sword on the back is one hard piece on root (it wobbled)."""
    import accessories
    swaying = {i for i, spec in accessories.load().items() if "tailsway" in spec}
    for item in ("backitem008", "backitem001", "backitem005", "backitem013", "backitem002", "backitem018"):
        _, rig, _, owned = item_rigs("bditem", item)
        roles = {(p["role"], p["bone"]) for p in rig.parts if p["name"] in owned}
        assert roles == ({("appendage", "root")} if item in swaying else {("prop", "root")}), (item, roles)


def test_accessory_parts_ride_on_their_own_bones(item_rigs):
    import accessories
    for (slot, item), (parent, kinds) in ACCESSORIES.items():
        _, rig, _, owned = item_rigs(slot, item)
        riding = {rig.report[n]["bone"] for n in owned if rig.report[n]["role"] == "accessory"}
        assert riding == {f"acc_{k}" for k in kinds}, item
        for k in kinds:
            want = "acc_swing" if item == "item022" and k.startswith("sparkle") else \
                "acc_float" if k.startswith("drip") else \
                f"acc_antenna_{k.split('_')[1]}" if k.startswith("signal") else parent  # shapes drawn around a kind ride on it
            assert rig.bones[f"acc_{k}"].parent.startswith(want), (item, k, rig.bones[f"acc_{k}"].parent)
        moving = {n for n in owned if rig.report[n]["role"] == "accessory"
                  and not str(rig.opacity_alias.get(n, "")).startswith("held_")}  # (a held item goes: auto_rig.held_items)
        assert changed(item_rigs, slot, item, motion_defs.wave()) & moving == set(), item  # one piece each: no fragments


def test_accessory_pivots_follow_the_kind(item_rigs):
    import numpy as np
    from raster import part_mask
    _, rig, _, owned = item_rigs("bditem", "backitem009")
    parts = {p["name"]: p for p in rig.parts}
    left = part_mask(parts["back_bditem_flap_L"], [545, 763])
    ys, xs = np.nonzero(left)
    x, y = rig.bones["acc_flap_L"].pivot
    assert abs(x - xs.max()) < 1.5 and ys.min() < y < ys.max()  # the left wing turns at its inner (right) end (±an edge pixel)
    _, rig, _, owned = item_rigs("bddeco", "item022")
    assert rig.bones["acc_swing"].pivot == rig.bones["prop_L"].pivot  # the wand swings from the hand holding it
    _, rig, _, owned = item_rigs("bddeco", "item005")
    centers = [rig.bones[f"acc_{k}"].pivot for k in __import__("accessories").PULSE_KINDS]
    ys = [y for _, y in centers]
    assert all(abs(x - 131) < 1.5 for x, _ in centers) and max(ys) - min(ys) < 1.5  # the rings share a center
    _, rig, _, owned = item_rigs("bddeco", "item021")
    assert rig.bones["acc_tap"].pivot == rig.bones["prop_R"].pivot  # the bat is held at its handle (right hand)
    _, rig, _, owned = item_rigs("headwear", "headwear030")
    parts = {p["name"]: p for p in rig.parts}
    ear = np.logical_or.reduce([part_mask(parts[n], [545, 763]) for n in owned if n.startswith("hood_ear_L")])
    ys, xs = np.nonzero(ear)
    assert abs(rig.bones["acc_ear_L"].pivot[1] - ys.max()) < 1.5  # the ear turns at its bottom


def test_a_held_item_is_one_piece(item_rigs):
    # the back half of a stick is drawn behind the body: it must ride the hand, not bend like a tail
    for item in ("item023", "item018"):
        _, rig, _, owned = item_rigs("bddeco", item)
        # (but its copies riding the screen-left forearm in front of the body: auto_rig.arm_front_copies)
        own = [n for n in owned if rig.report[n]["role"] not in ("accessory", "arm_front")]
        assert {rig.report[n]["role"] for n in own} == {"prop"}, item
        bones = {rig.report[n]["bone"] for n in own}
        assert len(bones) == 1 and next(iter(bones)).startswith("prop_"), (item, bones)
    _, rig, _, owned = item_rigs("bddeco", "item023")
    stick = next(rig.report[n]["bone"] for n in owned if rig.report[n]["role"] == "prop")
    assert rig.bones["acc_spin"].parent == stick  # the candy turns on the stick's bone


def test_a_held_item_keeps_the_parts_skinned_to_the_body(item_rigs):
    # the mouse doll's left half lies over the body (an outfit, skinned to it): the held-item rule
    # leaves it so, and does not report it on the other hand's prop bone
    _, rig, _, owned = item_rigs("bddeco", "Item031")
    assert "front_bddeco_L" in rig.skins
    assert rig.report["front_bddeco_L"] == {"role": "outfit", "bone": "root"}


def test_gloves_still_get_a_bone_per_hand(item_rigs):
    _, rig, _, owned = item_rigs("bddeco", "item019")  # claw gloves: a paw on each hand
    assert {rig.report[n]["bone"] for n in owned} == {"prop_L", "prop_R"}


def test_the_fan_rocks_from_the_hand_holding_it(item_rigs):
    _, rig, _, owned = item_rigs("bddeco", "Item030")
    assert {rig.report[n]["bone"] for n in owned} == {"acc_fan"}  # the handle's back half too
    parent = rig.bones["acc_fan"].parent
    assert parent.startswith("prop_") and rig.bones["acc_fan"].pivot == rig.bones[parent].pivot


def test_back_items_hang_their_accessories_on_root(item_rigs):
    _, rig, _, owned = item_rigs("bditem", "backitem006")
    assert {rig.report[n]["bone"] for n in owned} == {"acc_wiggle"}  # the knot in front too
    assert rig.bones["acc_wiggle"].parent == "root"


def test_the_cape_billows_from_its_top_and_no_longer_bends(item_rigs):
    import numpy as np
    from raster import part_mask
    _, rig, _, owned = item_rigs("bditem", "backitem007")
    assert {rig.report[n]["role"] for n in owned} == {"accessory"}  # not a tail: its top used to wag
    parts = {p["name"]: p for p in rig.parts}
    ys, xs = np.nonzero(np.logical_or.reduce([part_mask(parts[n], [545, 763]) for n in owned]))
    x, y = rig.bones["acc_billow"].pivot
    assert abs(y - ys.min()) < 1.5 and abs(x - (xs.min() + xs.max()) / 2) < 1.5
    _, rig, _, owned = item_rigs("bddeco", "item020")
    assert rig.bones["acc_shake"].pivot == rig.bones[rig.bones["acc_shake"].parent].pivot  # from the hand


def test_the_bottle_holds_still_while_its_water_sloshes(item_rigs):
    import numpy as np
    from raster import part_mask
    _, rig, _, owned = item_rigs("bditem", "backitem011")
    glass = [n for n in owned if rig.report[n]["role"] != "accessory"]
    assert glass and {(rig.report[n]["role"], rig.report[n]["bone"]) for n in glass} == {("prop", "root")}  # no tail
    parts = {p["name"]: p for p in rig.parts}
    water = [n for n in owned if rig.report[n]["role"] == "accessory"]
    ys, xs = np.nonzero(np.logical_or.reduce([part_mask(parts[n], [545, 763]) for n in water]))
    x, y = rig.bones["acc_slosh"].pivot
    assert abs(x - (xs.min() + xs.max()) / 2) < 1.5 and abs(y - (ys.max() - (xs.max() - xs.min()) / 2)) < 1.5


def test_the_flame_grows_out_of_the_rockets_nozzle(item_rigs):
    import numpy as np
    from scipy import ndimage
    import accessories
    from raster import part_mask
    _, rig, _, owned = item_rigs("bditem", "backitem003")
    parts = {p["name"]: p for p in rig.parts}
    body = [n for n in owned if rig.report[n]["role"] != "accessory"]
    assert {(rig.report[n]["role"], rig.report[n]["bone"]) for n in body} == {("prop", "root")}  # no tail bending
    near_body = ndimage.distance_transform_edt(~np.logical_or.reduce([part_mask(parts[n], [545, 763]) for n in body]))
    for k in accessories.FLAME_KINDS:
        x, y = rig.bones[f"acc_{k}"].pivot
        assert near_body[int(round(y)), int(round(x))] < 3, k  # it grows from where it meets the rocket


def test_the_tv_antennas_turn_at_their_foot(item_rigs):
    _, rig, _, owned = item_rigs("headwear", "headwear007")
    (lx, ly), (rx, ry) = rig.bones["acc_antenna_L"].pivot, rig.bones["acc_antenna_R"].pivot
    assert abs(lx - rx) < 4 and abs(ly - ry) < 1.5  # both rods turn where the V meets
    still = {rig.report[n]["bone"] for n in owned if rig.report[n]["role"] != "accessory"}
    assert still == {"head"}  # the set and the dome under the rods keep still on the head


def test_rain_is_seen_falling_onto_the_umbrella(item_rigs):
    import re
    import accessories
    from catalog_scene import ROOT
    scene, rig, _, owned = item_rigs("headitem", "headitem008")
    drops = [p for p in scene["parts"] if p["name"].startswith("headitem_rain_")]
    assert len(drops) == accessories.RAINDROPS
    for p in drops:
        svg = (ROOT / p["svg"]).read_text()
        _, y0, _, _ = accessories._bbox([{"d": d} for d in re.findall(r' d="([^"]+)"', svg)])
        assert y0 >= 0, p["name"]  # starts inside the picture (the umbrella's top is near the canvas's)
        strokes = set(re.findall(r'stroke="([^"]+)"', svg))
        assert "#FFFFFF" in strokes and len(strokes) == 2, strokes  # a light core in a blue edge: seen on any background


def test_swaying_tails_are_still_bending_tails(item_rigs):
    for item in ("backitem002", "backitem018", "backitem019", "backitem020", "backitem021"):
        _, rig, _, owned = item_rigs("bditem", item)
        assert {rig.report[n]["role"] for n in owned} == {"appendage"}, item  # no accessory part split off


def test_the_sway_changes_the_baked_tail(item_rigs):
    import json
    import accessories
    from export_lottie import export_lottie
    _, rig, canvas, owned = item_rigs("bditem", "backitem019")
    m = motion_defs.idle()
    plain = export_lottie(rig, m, canvas, 2, only=set(owned))
    swayed = export_lottie(rig, accessories.with_tail_sway(m), canvas, 2, only=set(owned))
    assert json.dumps(plain["layers"]) != json.dumps(swayed["layers"])
