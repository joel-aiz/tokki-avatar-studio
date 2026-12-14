"""Lottie 다시 가져오기 (pipeline/lottie_reimport.py): an exported motion Lottie edited in After Effects read back into a
motion. What was not edited stays as it was; what was edited is read from its keys; what cannot be read is said."""
import copy

import pytest

import catalog_rig
import export_lottie
import lottie_reimport
from lottie_reimport import Unreadable
from reimport_store import REIMPORT_SELECTIONS, small_store  # noqa: F401
from rig_model import LINEAR, Bone, BoneMotion, Motion, Track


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


# ---------------------------------------------------------------- Task 3: the bones' copies
def bone_layer(name, pivot=(100, 200), bm=None, frames=30, ind=1, parent=None):
    return export_lottie.bone_layer(Bone(name, pivot), Motion("m", 30, frames, bones={name: bm} if bm else {}),
                                    ind, parent, frames)


def nod(amount=10.0):
    return BoneMotion(rotate=Track([(0, 0.0), (10, amount), (30, 0.0)], [(0.3, 0, 0.7, 1), (0.42, 0, 0.58, 1)]))


def lottie_of(*layers, op=30):
    return {"fr": 30, "op": op, "ip": 0, "w": 400, "h": 400, "layers": list(layers)}


def refs_of(lottie):
    """The references of an untouched Lottie: each bone's first copy."""
    return {b: [("human", c[0])] for b, c in lottie_reimport.bone_copies(lottie, []).items()}


def test_a_bone_layer_reads_back_its_motion():
    bm = BoneMotion(translate=Track([(0, [0.0, 0.0]), (12, [3.0, -2.0])], [(0.3, 0, 0.7, 1)]),
                    rotate=nod().rotate, scale=Track([(0, [100.0, 100.0]), (12, [110.0, 95.0])], [(0.3, 0, 0.7, 1)]))
    [got] = lottie_reimport.bone_copies(lottie_of(bone_layer("head", bm=bm)), [])["head"]
    for kind in ("translate", "rotate", "scale"):
        assert getattr(got, kind).keys == getattr(bm, kind).keys and getattr(got, kind).eases == getattr(bm, kind).eases


def test_a_bone_at_rest_reads_as_no_tracks():
    [got] = lottie_reimport.bone_copies(lottie_of(bone_layer("head")), [])["head"]
    assert got == BoneMotion()


def test_a_constant_pose_reads_as_a_one_key_track():
    p = bone_layer("head")
    p["ks"]["r"] = {"a": 0, "k": 7}
    [got] = lottie_reimport.bone_copies(lottie_of(p), [])["head"]
    assert got.rotate.keys == [(0, 7)] and got.translate is None


def test_a_copy_with_a_moving_anchor_or_split_position_is_left_and_said():
    a, b = bone_layer("head"), bone_layer("head", ind=2)
    a["ks"]["a"] = {"a": 1, "k": [{"t": 0, "s": [0, 0, 0]}, {"t": 10, "s": [5, 0, 0]}]}
    b["ks"]["p"] = {"s": True, "x": {"a": 0, "k": 100}, "y": {"a": 0, "k": 200}}
    notes = []
    assert lottie_reimport.bone_copies(lottie_of(a, b), notes) == {"head": []}
    assert notes == ["head: 기준점이 움직이거나 위치를 x·y로 나눈 사본은 읽지 않았습니다"]


def test_layers_that_are_no_bones_and_bad_names_are_not_bones():
    shape = {"ty": 4, "nm": "bone:head", "ks": {}}
    odd = bone_layer("head")
    odd["nm"] = "bone:<script>"
    assert lottie_reimport.bone_copies(lottie_of(shape, odd), []) == {}


def test_an_untouched_lottie_edits_no_bone():
    lottie = lottie_of(bone_layer("head", bm=nod()), bone_layer("head", bm=nod(), ind=2))
    got = lottie_reimport.decide_bones(lottie_reimport.bone_copies(lottie, []), refs_of(lottie))
    assert got == ({}, [], [])


def test_rounded_numbers_are_not_an_edit():
    lottie = lottie_of(bone_layer("head", bm=nod(10.123456)))
    edited = copy.deepcopy(lottie)
    for k in edited["layers"][0]["ks"]["r"]["k"]:
        k["s"] = [round(k["s"][0], 3)]
        for h in ("o", "i"):
            if h in k:
                k[h] = {a: [round(x, 3) for x in k[h][a]] for a in ("x", "y")}
    got = lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs_of(lottie))
    assert got == ({}, [], [])


def edited_copy(lottie, n, amount=25.0):
    out = copy.deepcopy(lottie)
    heads = [l for l in out["layers"] if l["nm"] == "bone:head"]
    heads[n]["ks"]["r"] = bone_layer("head", bm=nod(amount))["ks"]["r"]
    return out


def three_heads():
    return lottie_of(*(bone_layer("head", bm=nod(), ind=i + 1) for i in range(3)))


def test_one_copy_edited_goes_to_every_item_and_is_said():
    lottie = three_heads()
    bones, skipped, notes = lottie_reimport.decide_bones(
        lottie_reimport.bone_copies(edited_copy(lottie, 1), []), refs_of(lottie))
    assert set(bones) == {"head"} and set(bones["head"]) == {"rotate"}
    assert bones["head"]["rotate"].keys == nod(25.0).rotate.keys
    assert skipped == [] and notes == ["head: 사본 3개 중 1개만 고쳐져 모든 아이템에 맞췄습니다"]


def test_every_copy_edited_alike_is_taken_without_a_note():
    lottie = three_heads()
    edited = edited_copy(edited_copy(edited_copy(lottie, 0), 1), 2)
    bones, skipped, notes = lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs_of(lottie))
    assert set(bones) == {"head"} and skipped == [] and notes == []


def test_copies_edited_unlike_leave_the_bone_and_say_why():
    lottie = three_heads()
    edited = edited_copy(edited_copy(lottie, 0, 25.0), 2, 40.0)
    bones, skipped, notes = lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs_of(lottie))
    assert bones == {} and skipped == ["head: 아이템마다 다르게 고쳐져 가져오지 않았습니다"]


@pytest.mark.parametrize("name", ["acc_flap_L", "hair001_back_mid", "hair001_back_tip", "g_star_0"])
def test_an_accessory_hair_or_graphic_bone_edited_is_not_taken(name):
    lottie = lottie_of(bone_layer(name))
    edited = lottie_of(bone_layer(name, bm=nod()))
    bones, skipped, _ = lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs_of(lottie))
    assert bones == {} and skipped == [f"{name}: 보조 모션·헤어·그림의 뼈라 반영하지 않았습니다"]


def test_a_combination_with_one_copy_of_a_bone_reads_it():
    lottie = lottie_of(bone_layer("head", bm=nod()))
    bones, skipped, notes = lottie_reimport.decide_bones(
        lottie_reimport.bone_copies(edited_copy(lottie, 0), []), refs_of(lottie))
    assert set(bones) == {"head"} and notes == [] and skipped == []


def test_a_bone_not_in_the_original_is_not_taken():
    lottie = lottie_of(bone_layer("head"))
    edited = lottie_of(bone_layer("head"), bone_layer("tail9", bm=nod(), ind=2))
    bones, skipped, _ = lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs_of(lottie))
    assert bones == {} and skipped == ["tail9: 원래 없는 뼈라 읽지 않았습니다"]


def test_an_old_file_counts_a_variants_bone_as_untouched():
    """No avatar known: a copy that is the human motion or any type's version is untouched."""
    human, tub = nod(10.0), nod(0.0)
    edited = lottie_of(bone_layer("upperarm_L", bm=human), bone_layer("upperarm_L", bm=tub, ind=2))
    refs = {"upperarm_L": [("human", human), ("tub", tub)]}
    assert lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs, motion_type=None) == ({}, [], [])


def test_an_old_file_leaves_an_edited_bone_the_types_move_unlike():
    human, tub = nod(10.0), nod(0.0)
    edited = lottie_of(bone_layer("upperarm_L", bm=nod(30.0)))
    refs = {"upperarm_L": [("human", human), ("tub", tub)]}
    bones, skipped, _ = lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs, motion_type=None)
    assert bones == {} and skipped == ["upperarm_L: 모션 타입마다 다른 뼈라 조합 정보가 없는 파일에서는 읽지 않았습니다"]


def test_a_typed_avatars_bone_its_type_changes_is_not_taken():
    human, tub = nod(10.0), nod(0.0)
    edited = lottie_of(bone_layer("upperarm_L", bm=nod(30.0)), bone_layer("head", bm=nod(5.0), ind=2))
    refs = {"upperarm_L": [("tub", tub), ("human", human)], "head": [("tub", nod()), ("human", nod())]}
    bones, skipped, _ = lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs, motion_type="tub")
    assert set(bones) == {"head"} and skipped == ["upperarm_L: 모션 타입 tub으로 내보낸 파일이라 읽지 않았습니다"]


def test_the_composed_original_has_one_value_per_bone_and_edits_nothing(small_store, catalog):
    lottie, _ = catalog_rig.compose(catalog, REIMPORT_SELECTIONS["reference"], "cry")
    copies = lottie_reimport.bone_copies(lottie, [])
    assert any(len(c) > 1 for c in copies.values())
    assert lottie_reimport.decide_bones(copies, refs_of(lottie)) == ({}, [], [])


def test_a_composed_lotties_head_edited_on_one_item_moves_every_item(small_store, catalog):
    lottie, _ = catalog_rig.compose(catalog, REIMPORT_SELECTIONS["reference"], "cry")
    n = sum(l["nm"] == "bone:head" for l in lottie["layers"])
    bones, skipped, notes = lottie_reimport.decide_bones(
        lottie_reimport.bone_copies(edited_copy(lottie, 0), []), refs_of(lottie))
    assert set(bones) == {"head"} and skipped == []
    assert notes == ([f"head: 사본 {n}개 중 1개만 고쳐져 모든 아이템에 맞췄습니다"] if n > 1 else [])


# ---------------------------------------------------------------- Task 4: the parts' layers
OUTFIT = REIMPORT_SELECTIONS["outfit"]


@pytest.fixture(scope="module")
def outfit_cry(small_store, catalog, head_box):
    """(the composed Lottie of the outfit avatar's cry, the motion, the items' rigs)."""
    lottie, missing = catalog_rig.compose(catalog, OUTFIT, "cry")
    assert not missing
    shared = catalog_rig.shared_rigs(catalog)
    rigs = [catalog_rig.item_rig(catalog, *catalog_rig.rig_source(shared, s, i), head_box)[1]
            for s, i in catalog.selected_items(OUTFIT)]
    return lottie, catalog_rig.all_motions()["cry"], rigs


def part_layer(lottie, nm):
    return next(l for l in lottie["layers"] if l.get("ty") != 3 and l["nm"] == nm)


def diff(outfit_cry, edit):
    original, motion, rigs = outfit_cry
    edited = copy.deepcopy(original)
    edit(edited)
    return lottie_reimport.diff_parts(original, edited, motion, rigs)


def test_an_untouched_lottie_differs_in_no_part(outfit_cry):
    d = diff(outfit_cry, lambda l: None)
    assert (d.opacity, d.tint_layers, d.morph_layers, d.skipped, d.notes) == ({}, {}, {}, [], [])


def test_layers_renumbered_and_reordered_are_the_same(outfit_cry):
    def renumber(l):
        for layer in l["layers"]:
            layer["ind"] += 500
            if "parent" in layer:
                layer["parent"] += 500
        l["layers"].reverse()
    d = diff(outfit_cry, renumber)
    assert (d.opacity, d.morph_layers, d.skipped, d.notes) == ({}, {}, [], [])


def test_after_effects_metadata_is_not_an_edit(outfit_cry):
    def tag(l):
        for layer in l["layers"]:
            layer["mn"] = "ADBE Vector Layer"
            for shape in layer.get("shapes", []):
                shape["mn"], shape["ix"], shape["np"] = "ADBE Vector Group", 1, 3
    d = diff(outfit_cry, tag)
    assert (d.opacity, d.morph_layers, d.skipped) == ({}, {}, [])


def test_a_new_layer_is_left_for_the_next_stage(outfit_cry):
    def add(l):
        new = copy.deepcopy(part_layer(l, "nose"))
        new["nm"], new["ind"] = "star", 9999
        l["layers"].insert(0, new)
    assert diff(outfit_cry, add).skipped == ["새 그림 레이어는 다음 단계(그림 가져오기)에서 받습니다 (1개)"]


def test_a_layer_taken_away_is_left_as_it_was_and_said(outfit_cry):
    d = diff(outfit_cry, lambda l: l["layers"].remove(part_layer(l, "nose")))
    assert d.skipped == [] and d.notes == ["빠진 레이어 1개는 원래대로 둡니다"]


def fade_in(l, nm):
    part_layer(l, nm)["ks"]["o"] = {"a": 1, "k": [{"t": 0, "s": [0], "o": {"x": [0.3], "y": [0]},
                                                    "i": {"x": [0.7], "y": [1]}}, {"t": 12, "s": [100]}]}


def test_a_parts_motion_opacity_edited_is_read(outfit_cry):
    d = diff(outfit_cry, lambda l: fade_in(l, "eye_shine"))
    assert set(d.opacity) == {"eye_shine"} and d.opacity["eye_shine"].keys == [(0, 0), (12, 100)] and d.skipped == []


def test_a_part_at_full_opacity_edited_is_read(outfit_cry):
    d = diff(outfit_cry, lambda l: fade_in(l, "nose"))
    assert set(d.opacity) == {"nose"} and d.skipped == []


def test_a_faded_face_items_opacity_edited_is_not_read(outfit_cry):
    d = diff(outfit_cry, lambda l: fade_in(l, "faceitem"))
    assert d.opacity == {} and d.skipped == ["faceitem: 흐림이 걸린 레이어의 불투명도라 반영하지 않았습니다"]


def test_a_layers_own_place_edited_is_not_read(outfit_cry):
    def move(l):
        part_layer(l, "nose")["ks"]["p"] = {"a": 0, "k": [5, 5, 0]}
    assert diff(outfit_cry, move).skipped == ["nose: 레이어 자체의 위치·회전·크기는 반영하지 않았습니다 (뼈를 고쳐 주세요)"]


def first_path(layer):
    def walk(items):
        for it in items:
            if it.get("ty") == "gr":
                got = walk(it["it"])
                if got:
                    return got
            elif it.get("ty") == "sh":
                return it
    return walk(layer["shapes"])


def nudge(layer):
    ks = first_path(layer)["ks"]
    keys = ks["k"] if ks["a"] == 1 else None
    shape = keys[0]["s"][0] if keys else ks["k"]
    shape["v"][0] = [shape["v"][0][0] + 3, shape["v"][0][1]]


def test_a_morphing_mouth_edited_goes_to_the_shape_fit(outfit_cry):
    d = diff(outfit_cry, lambda l: nudge(part_layer(l, "mouth")))
    assert set(d.morph_layers) == {"mouth"} and d.skipped == []


@pytest.mark.parametrize("nm", ["front_hair", "tongue", "top"])
def test_a_bent_followed_or_static_path_edited_is_not_read(outfit_cry, nm):
    d = diff(outfit_cry, lambda l: nudge(part_layer(l, nm)))
    assert d.morph_layers == {} and d.skipped == [f"{nm}: 뼈에서 다시 계산되거나 움직이지 않는 모양이라 반영하지 않았습니다"]


def test_a_shape_whose_structure_changed_is_not_read(outfit_cry):
    def drop(l):
        layer = part_layer(l, "mouth")
        layer["shapes"] = layer["shapes"][:-1] if len(layer["shapes"]) > 1 else []
    d = diff(outfit_cry, drop)
    assert d.morph_layers == {} and d.skipped == ["mouth: 모양의 구조가 바뀌어 반영하지 않았습니다"]


# ---------------------------------------------------------------- Task 5: face shapes and colours
import re  # noqa: E402

import numpy as np  # noqa: E402

from rig_model import tint_keys  # noqa: E402
from svg_to_lottie import points_to_lottie  # noqa: E402


def mouth_rig(outfit_cry):
    return next(r for r in outfit_cry[2] if "mouth" in r.morph_targets)


def redrawn(layer, shape_at):
    """The layer with every key of its paths drawn as shape_at(t) ([path][sub] arrays)."""
    layer = copy.deepcopy(layer)

    def walk(items, idx):
        for it in items:
            if it.get("ty") == "gr":
                m = re.search(r"_path(\d+)", it.get("nm", ""))
                walk(it["it"], int(m.group(1)) if m else idx)
            elif it.get("ty") == "sh":
                sub = int(re.search(r"_sub(\d+)", it["nm"]).group(1))
                closed = (it["ks"]["k"][0]["s"][0] if it["ks"]["a"] else it["ks"]["k"])["c"]
                if it["ks"]["a"]:
                    for k in it["ks"]["k"]:
                        k["s"] = [points_to_lottie(shape_at(k["t"])[idx][sub], closed)]
                else:
                    it["ks"]["k"] = points_to_lottie(shape_at(0)[idx][sub], closed)
    walk(layer["shapes"], None)
    return layer


def blend(targets, weights):
    rest = next(iter(targets.values()))[0]
    out = [[r.copy() for r in rp] for rp in rest]
    for name, w in weights.items():
        for sp, rp, tp in zip(out, rest, targets[name][1]):
            for s_, r, t in zip(sp, rp, tp):
                s_ += w * (t - r)
    return out


def test_a_target_shape_fits_as_weight_one(outfit_cry):
    rig = mouth_rig(outfit_cry)
    targets = rig.morph_targets["mouth"]
    name = next(iter(targets))
    layer = redrawn(part_layer(outfit_cry[0], "mouth"), lambda t: blend(targets, {name: 1.0}))
    tracks, worst, problem = lottie_reimport.fit_morph(rig, "mouth", layer, [])
    assert problem is None and set(tracks) == {name}
    assert all(abs(v - 1.0) < 0.02 for _, v in tracks[name].keys) and worst < lottie_reimport.MORPH_WARN_PX


def test_halfway_between_two_targets_fits_without_a_warning(outfit_cry):
    rig = next(r for r in outfit_cry[2] if len(r.morph_targets.get("welling", {})) >= 2)
    targets = rig.morph_targets["welling"]
    a, b = list(targets)[:2]
    layer = redrawn(part_layer(outfit_cry[0], "welling"), lambda t: blend(targets, {a: 0.5, b: 0.5}))
    tracks, worst, problem = lottie_reimport.fit_morph(rig, "welling", layer, [])
    assert problem is None and worst < lottie_reimport.MORPH_WARN_PX
    got = {n: tracks[n].keys[0][1] for n in tracks}
    assert all(abs(got.get(n, 0) - w) < 0.05 for n, w in {a: 0.5, b: 0.5}.items())


def test_a_shape_far_from_every_target_is_worse_than_the_warning(outfit_cry):
    rig = mouth_rig(outfit_cry)
    targets = rig.morph_targets["mouth"]
    rng = np.random.default_rng(0)

    def far(t):
        return [[s_ + rng.normal(0, 8, s_.shape) for s_ in sp] for sp in blend(targets, {})]
    _, worst, problem = lottie_reimport.fit_morph(rig, "mouth", redrawn(part_layer(outfit_cry[0], "mouth"), far), [])
    assert problem is None and worst > lottie_reimport.MORPH_WARN_PX


def test_a_shape_of_another_point_count_is_a_problem(outfit_cry):
    rig = mouth_rig(outfit_cry)
    layer = copy.deepcopy(part_layer(outfit_cry[0], "mouth"))
    ks = first_path(layer)["ks"]
    for shape in ([k["s"][0] for k in ks["k"]] if ks["a"] else [ks["k"]]):   # (a point added or taken: v, i and o)
        for h in ("v", "i", "o"):
            shape[h].pop()
    _, _, problem = lottie_reimport.fit_morph(rig, "mouth", layer, [])
    assert problem == "mouth: 점 개수가 달라 얼굴 모양을 읽지 못했습니다"


def fill_layer(colors, times=(0, 10, 20)):
    keys = []
    for n, (t, c) in enumerate(zip(times, colors)):
        k = {"t": t, "s": [round(float(v), 4) for v in c] + [1]}
        if n < len(times) - 1:
            k["o"], k["i"] = {"x": [0.3], "y": [0]}, {"x": [0.7], "y": [1]}
        keys.append(k)
    return {"ty": 4, "nm": "mouth", "shapes": [{"ty": "gr", "it": [{"ty": "fl", "c": {"a": 1, "k": keys},
                                                                       "o": {"a": 0, "k": 100}}]}]}


def test_tint_keys_written_by_apply_tints_read_back():
    track = Track([(0, 0.0), (10, 0.8), (20, 0.0)], [(0.3, 0, 0.7, 1)] * 2)
    colors = [c for _, c in tint_keys("#F2C9A0", "#A31E2B", track)]
    got = lottie_reimport.fit_tint("#F2C9A0", "#A31E2B", fill_layer(colors), [])
    assert [t for t, _ in got.keys] == [0, 10, 20]
    assert all(abs(v - w) < 1e-3 for (_, v), (_, w) in zip(got.keys, track.keys))
    assert got.eases == [(0.3, 0, 0.7, 1)] * 2


def test_a_colour_off_the_tint_line_is_none():
    colors = [[0.95, 0.79, 0.63], [0.1, 0.9, 0.1], [0.95, 0.79, 0.63]]
    assert lottie_reimport.fit_tint("#F2C9A0", "#A31E2B", fill_layer(colors), []) is None


def test_the_role_of_a_tinted_fill_is_found_from_the_original():
    track = Track([(0, 0.0), (10, 0.8), (20, 0.0)], [(0.3, 0, 0.7, 1)] * 2)
    original = fill_layer([c for _, c in tint_keys("#F2C9A0", "#A31E2B", track)])

    class FakeRig:
        color_roles = {"cry_mouth": "#F2C9A0", "skin": "#FFFFFF"}
    motion = Motion("m", 30, 20, tints={"cry_mouth": ("#A31E2B", track)})
    stronger = Track([(0, 0.0), (10, 1.0), (20, 0.0)], [(0.3, 0, 0.7, 1)] * 2)
    edited = fill_layer([c for _, c in tint_keys("#F2C9A0", "#A31E2B", stronger)])
    role, (hex_, got), problem = lottie_reimport.tint_of(motion, [FakeRig()], "mouth", original, edited, [])
    assert problem is None and role == "cry_mouth" and hex_ == "#A31E2B"
    assert abs(got.keys[1][1] - 1.0) < 1e-3


def test_a_fill_that_was_not_tinted_is_a_problem():
    original = fill_layer([[0.5, 0.5, 0.5]] * 3)

    class FakeRig:
        color_roles = {"cry_mouth": "#F2C9A0"}
    edited = fill_layer([[0.5, 0.5, 0.5], [0.9, 0.1, 0.1], [0.5, 0.5, 0.5]])
    _, _, problem = lottie_reimport.tint_of(Motion("m", 30, 20), [FakeRig()], "mouth", original, edited, [])
    assert problem == "mouth: 원래 색이 바뀌지 않던 곳이라 반영하지 않았습니다"


# ---------------------------------------------------------------- Task 6: the motion
import motion_data  # noqa: E402


def composed(catalog, head_box, set_name, motion_name):
    sel = REIMPORT_SELECTIONS[set_name]
    lottie, missing = catalog_rig.compose(catalog, sel, motion_name)
    assert not missing
    shared = catalog_rig.shared_rigs(catalog)
    rigs = [catalog_rig.item_rig(catalog, *catalog_rig.rig_source(shared, s_, i), head_box)[1]
            for s_, i in catalog.selected_items(sel)]
    return lottie, catalog_rig.all_motions()[motion_name], rigs


def data(m):
    return motion_data.motion_to_data(m)


@pytest.mark.parametrize("motion_name", ["cry", "wave", "hop"])
@pytest.mark.parametrize("set_name", ["reference", "outfit"])
def test_an_untouched_lottie_gives_back_the_same_motion(small_store, catalog, head_box, set_name, motion_name):
    lottie, motion, rigs = composed(catalog, head_box, set_name, motion_name)
    r = lottie_reimport.reimport(copy.deepcopy(lottie), motion, lottie, rigs)
    assert not r.changed and data(r.motion) == data(motion) and r.skipped == [] and r.fixes == []


@pytest.mark.parametrize("motion_name", ["cry", "wave", "hop"])
def test_an_untouched_old_file_gives_back_the_same_motion(small_store, catalog, head_box, motion_name):
    lottie, motion, _ = composed(catalog, head_box, "outfit", motion_name)
    r = lottie_reimport.reimport(lottie, motion)
    assert not r.changed and data(r.motion) == data(motion) and r.fixes == []
    assert r.skipped == [lottie_reimport.OLD_FILE]


def test_an_old_file_reads_bones_only_and_says_so(small_store, catalog, head_box):
    lottie, motion, _ = composed(catalog, head_box, "outfit", "cry")
    edited = edited_copy(lottie, 0)
    fade_in(edited, "eye_shine")
    r = lottie_reimport.reimport(edited, motion)
    assert r.changed and r.read == {"bones": 1, "morphs": 0, "opacity": 0, "tints": 0}
    assert r.motion.bones["head"].rotate.keys == nod(25.0).rotate.keys and r.motion.opacity == motion.opacity
    assert r.skipped == [lottie_reimport.OLD_FILE]


def test_an_edited_head_and_opacity_become_the_motion_and_the_rest_stays(small_store, catalog, head_box):
    lottie, motion, rigs = composed(catalog, head_box, "outfit", "cry")
    edited = edited_copy(lottie, 0)
    fade_in(edited, "eye_shine")
    r = lottie_reimport.reimport(edited, motion, lottie, rigs)
    assert r.changed and r.read == {"bones": 1, "morphs": 0, "opacity": 1, "tints": 0}
    assert r.motion.bones["head"].rotate.keys == nod(25.0).rotate.keys
    assert r.motion.opacity["eye_shine"].keys == [(0, 0), (12, 100)]
    before, after = data(motion), data(r.motion)
    for table in ("morphs", "tints"):
        assert after[table] == before[table]
    assert {b: t for b, t in after["bones"].items() if b != "head"} == \
        {b: t for b, t in before["bones"].items() if b != "head"}


def test_a_longer_op_keeps_the_untouched_tracks(small_store, catalog, head_box):
    lottie, motion, rigs = composed(catalog, head_box, "outfit", "wave")
    edited = edited_copy(lottie, 0)
    longer = min(motion.frames + 20, lottie_reimport.FRAMES_MAX)
    assert longer > motion.frames
    edited["op"] = longer
    r = lottie_reimport.reimport(edited, motion, lottie, rigs)
    assert r.motion.frames == longer
    assert data(r.motion)["morphs"] == data(motion)["morphs"]


def test_a_shorter_op_cuts_every_track_at_its_end_and_says_so(small_store, catalog, head_box):
    lottie, motion, rigs = composed(catalog, head_box, "outfit", "cry")
    edited = copy.deepcopy(lottie)
    edited["op"] = motion.frames - 10
    r = lottie_reimport.reimport(edited, motion, lottie, rigs)
    assert r.changed and r.motion.frames == motion.frames - 10
    motion_data.check_motion_data(data(r.motion), 120)
    assert any(f.startswith("길이를 줄여") for f in r.fixes)


def test_a_rotation_past_the_joint_range_is_cut_and_said(small_store, catalog, head_box):
    lottie, motion, rigs = composed(catalog, head_box, "outfit", "wave")
    edited = copy.deepcopy(lottie)
    for layer in edited["layers"]:
        if layer["nm"] == "bone:forearm_L":
            layer["ks"]["r"] = bone_layer("forearm_L", bm=nod(200.0))["ks"]["r"]
    r = lottie_reimport.reimport(edited, motion, lottie, rigs)
    lo, hi = lottie_reimport.joint_rules.limit("forearm_L")
    assert max(v for _, v in r.motion.bones["forearm_L"].rotate.keys) == hi
    assert "forearm_L: 관절 범위에 맞춰 1개 키를 잘랐습니다" in r.fixes


def test_an_edited_mouth_not_at_rest_at_the_ends_is_rested_and_said(small_store, catalog, head_box):
    lottie, motion, rigs = composed(catalog, head_box, "outfit", "cry")
    rig = next(r_ for r_ in rigs if "mouth" in r_.morph_targets)
    targets = rig.morph_targets["mouth"]
    name = next(iter(targets))
    edited = copy.deepcopy(lottie)
    i = edited["layers"].index(part_layer(edited, "mouth"))
    edited["layers"][i] = redrawn(part_layer(lottie, "mouth"), lambda t: blend(targets, {name: 1.0}))
    r = lottie_reimport.reimport(edited, motion, lottie, rigs)
    track = r.motion.morphs["mouth"][name]
    assert float(track.value(0)) == 0 and float(track.value(r.motion.frames)) == 0
    assert "mouth: 처음·끝을 쉬는 얼굴로 맞췄습니다" in r.fixes
    on, off = r.motion.face_span
    assert 0 < on and off < r.motion.frames


def test_another_frame_rate_and_too_long_are_refused(small_store, catalog, head_box):
    lottie, motion, rigs = composed(catalog, head_box, "outfit", "cry")
    with pytest.raises(Unreadable, match="프레임 속도"):
        lottie_reimport.reimport({**lottie, "fr": 24}, motion, lottie, rigs)
    with pytest.raises(Unreadable, match="길이"):
        lottie_reimport.reimport({**lottie, "op": 121}, motion, lottie, rigs)
    with pytest.raises(Unreadable, match="길이"):
        lottie_reimport.reimport({**lottie, "op": 0}, motion, lottie, rigs)


def test_an_unmarked_lottie_reads_its_bones_absolutely():
    lottie = lottie_of(bone_layer("head", bm=nod(12.0)), bone_layer("head", bm=nod(12.0), ind=2),
                       bone_layer("neck", bm=nod(3.0), ind=3), bone_layer("neck", bm=nod(9.0), ind=4))
    r = lottie_reimport.reimport_unmarked(lottie)
    assert set(r.motion.bones) == {"head"} and r.motion.fps == 30 and r.motion.frames == 30
    assert r.skipped == ["neck: 아이템마다 다르게 고쳐져 가져오지 않았습니다", lottie_reimport.UNMARKED]
    with pytest.raises(Unreadable):
        lottie_reimport.reimport_unmarked({**lottie, "fr": 24})


# ---------------------------------------------------------------- final review fixes
def linear_as_after_effects(prop):
    """A property with its linear eases written as bodymovin writes them (0.167 / 0.833: the same straight line)."""
    for k in prop["k"]:
        if "o" in k and _handles(k) == (0.0, 0.0, 1.0, 1.0):
            k["o"], k["i"] = {"x": [0.167], "y": [0.167]}, {"x": [0.833], "y": [0.833]}
    return prop


def _handles(k):
    first = lambda v: v[0] if isinstance(v, list) else v  # noqa: E731
    return (first(k["o"]["x"]), first(k["o"]["y"]), first(k["i"]["x"]), first(k["i"]["y"]))


def test_linear_eases_written_by_after_effects_are_not_an_edit():
    bm = BoneMotion(rotate=Track([(0, 0.0), (10, 20.0), (30, 0.0)], [LINEAR, LINEAR]))
    lottie = lottie_of(bone_layer("head", bm=bm))
    edited = copy.deepcopy(lottie)
    linear_as_after_effects(edited["layers"][0]["ks"]["r"])
    assert lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs_of(lottie)) == ({}, [], [])
    assert lottie_reimport.same_prop(lottie["layers"][0]["ks"]["r"], edited["layers"][0]["ks"]["r"])


def test_a_flat_stretchs_ease_rewritten_is_not_an_edit():
    bm = BoneMotion(rotate=Track([(0, 0.0), (10, 20.0), (20, 20.0), (30, 0.0)], [LINEAR, (0.3, 0, 0.7, 1), LINEAR]))
    lottie = lottie_of(bone_layer("head", bm=bm))
    edited = copy.deepcopy(lottie)
    edited["layers"][0]["ks"]["r"]["k"][1]["o"] = {"x": [0.9], "y": [0.1]}
    assert lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs_of(lottie)) == ({}, [], [])
    assert lottie_reimport.same_prop(lottie["layers"][0]["ks"]["r"], edited["layers"][0]["ks"]["r"])


def test_another_curve_is_still_an_edit():
    bm = BoneMotion(rotate=Track([(0, 0.0), (10, 20.0)], [LINEAR]))
    lottie = lottie_of(bone_layer("head", bm=bm))
    edited = copy.deepcopy(lottie)
    edited["layers"][0]["ks"]["r"]["k"][0]["o"] = {"x": [0.9], "y": [0.0]}
    bones, _, _ = lottie_reimport.decide_bones(lottie_reimport.bone_copies(edited, []), refs_of(lottie))
    assert set(bones) == {"head"}


def test_resting_a_face_keeps_each_stretchs_own_ease():
    A, B, C, D = (0.1, 0, 0.9, 1), (0.2, 0, 0.8, 1), (0.3, 0, 0.7, 1), (0.4, 0, 0.6, 1)
    t = Track([(0, 1.0), (10, 1.0), (20, 0.5), (30, 1.0), (60, 1.0)], [A, B, C, D])
    got = lottie_reimport._face_rested(t, 60, 4, 54)
    assert [k for k, _ in got.keys] == [0, 4, 10, 20, 30, 54, 60]
    assert got.eases[2:4] == [B, C]


def test_a_tint_recoloured_for_the_avatars_palette_is_read():
    """The original's fill keys are the role's colour shifted to the avatar's palette (catalog_rig.recolor_shapes)."""
    track = Track([(0, 0.0), (10, 0.8), (20, 0.0)], [(0.3, 0, 0.7, 1)] * 2)
    shift = np.array([-0.2, -0.1, 0.05])
    original = fill_layer([c + shift for _, c in tint_keys("#F2C9A0", "#A31E2B", track)])
    stronger = Track([(0, 0.0), (10, 1.0), (20, 0.0)], [(0.3, 0, 0.7, 1)] * 2)
    edited = fill_layer([c + shift for _, c in tint_keys("#F2C9A0", "#A31E2B", stronger)])

    class FakeRig:
        color_roles = {"cry_mouth": "#F2C9A0"}
    motion = Motion("m", 30, 20, tints={"cry_mouth": ("#A31E2B", track)})
    role, (hex_, got), problem = lottie_reimport.tint_of(motion, [FakeRig()], "mouth", original, edited, [])
    assert problem is None and role == "cry_mouth" and hex_ == "#A31E2B"
    assert abs(got.keys[1][1] - 1.0) < 2e-3


def test_a_shorter_op_rests_the_face_and_the_bones_at_the_end(small_store, catalog, head_box):
    lottie, motion, rigs = composed(catalog, head_box, "outfit", "cry")
    edited = copy.deepcopy(lottie)
    edited["op"] = 60
    r = lottie_reimport.reimport(edited, motion, lottie, rigs)
    m = r.motion
    for part, targets in m.morphs.items():
        for name, t in targets.items():
            assert abs(float(t.value(60)) - float(t.value(0))) < 1e-6, (part, name)   # (frame 0 is the rest)
    for bone, bm in m.bones.items():
        for kind in ("translate", "rotate", "scale"):
            t = getattr(bm, kind)
            if t is not None:
                assert np.allclose(t.value(60), t.value(0)), (bone, kind)
    assert any(f.startswith("길이를 줄여") for f in r.fixes)


def test_an_unmarked_lottie_says_a_bone_moved_on_some_copies_only():
    lottie = lottie_of(bone_layer("head", bm=nod(12.0)), bone_layer("head", ind=2))
    r = lottie_reimport.reimport_unmarked(lottie)
    assert r.motion.bones == {} and r.skipped == ["head: 아이템마다 다르게 움직여 가져오지 않았습니다",
                                                   lottie_reimport.UNMARKED]


def test_a_role_edited_two_ways_takes_the_first_and_says_so(small_store, catalog, head_box, monkeypatch):
    lottie, motion, rigs = composed(catalog, head_box, "outfit", "cry")
    calls = iter([("cry_mouth", ("#A31E2B", Track([(0, 0.0)], []))), ("cry_mouth", ("#A31E2B", Track([(0, 1.0)], [])))])
    monkeypatch.setattr(lottie_reimport, "tint_of", lambda *a: (*next(calls), None))
    monkeypatch.setattr(lottie_reimport, "diff_parts", lambda *a: lottie_reimport.PartDiff(
        tint_layers={"a": (None, None), "b": (None, None)}))
    r = lottie_reimport.reimport(copy.deepcopy(lottie), motion, lottie, rigs)
    assert r.motion.tints["cry_mouth"][1].keys == [(0, 0.0)]
    assert "b: 같은 색을 다른 곳에서 다르게 고쳐 첫 번째만 반영했습니다" in r.skipped
