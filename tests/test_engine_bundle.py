import json

import pytest

import catalog_rig
import engine_bundle
from catalog_model import Catalog

BASIC = {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"}


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    cat = Catalog()
    out = tmp_path_factory.mktemp("bundle")
    keys = [f"{s}/{i}" for s, i in cat.selected_items(BASIC)]
    manifest = engine_bundle.write_bundle(cat, keys, out)
    return cat, out, manifest


def test_the_bundle_has_a_file_per_item_and_the_shared_data(bundle):
    cat, out, manifest = bundle
    assert manifest["formatVersion"] == engine_bundle.FORMAT_VERSION == 2
    for key in ("base/-", "faceexpression/faceexpression001-01", "hair/hair001", "top/top003", "bottom/bottom001"):
        source = manifest["aliases"].get(key, key)
        entry = manifest["items"][source]
        pack = json.loads((out / entry["file"]).read_text())
        assert f"{pack['slot']}/{pack['item']}" == source and pack["layers"] and pack["bones"]
    shared = json.loads((out / "shared.json").read_text())
    assert shared["canvas"] == list(catalog_rig.CANVAS) and "tables" not in shared
    assert shared["face"]["lookHead"] == [0.6, 0.8] and "joy" in shared["face"]["expressions"]
    assert shared["faceSlot"] == "faceexpression" and shared["heavySlots"] == ["bottom", "socks", "shoes"]
    assert json.loads((out / "catalog.json").read_text())["slots"].keys() == cat.raw["slots"].keys()


def test_an_item_keeps_its_color_ids_and_the_face_its_roles_and_arm(bundle):
    _, out, manifest = bundle
    face = json.loads((out / manifest["items"][manifest["aliases"].get(
        "faceexpression/faceexpression001-01", "faceexpression/faceexpression001-01")]["file"]).read_text())
    assert face["roles"] and set(face["arms"]) >= {"shoulder", "elbow", "hand", "heartReach", "heartHeld", "heartRaised"}
    top = json.loads((out / manifest["items"]["top/top003"]["file"]).read_text())
    paths = [p for l in top["layers"] for p in l["paths"]]
    assert any(p.get("colorId") for p in paths)  # (painted at assembly, not baked)
    assert any(l.get("skinned") for l in top["layers"])  # (the sleeves bend with the arms)


def test_the_python_assembly_stacks_what_the_catalog_shows(bundle):
    cat, out, _ = bundle
    manifest, shared, packs = engine_bundle.load_bundle(out)
    pkg = engine_bundle.assemble(cat, manifest, shared, packs, BASIC)
    shown = {(l.slot, l.item, l.layer_key) for l in cat.layers(BASIC)}
    for l in pkg["layers"]:
        it = pkg["items"][l["itemIndex"]]
        assert l["layerKey"] == "effect" or (it["slot"], it["item"], l["layerKey"]) in shown
    bands = [l["band"] for l in pkg["layers"]]
    assert bands == sorted(bands, reverse=True)  # front to back
    assert pkg["missing"] == [] and pkg["motionType"] == "human" and pkg["format"] == 1
    colors = cat.colors(BASIC)
    painted = [p for l in pkg["layers"] for p in l["paths"] if p.get("colorId") in colors and p.get("fill") is not None]
    assert painted and all(p["fill"] == [round(int(colors[p["colorId"]][i:i + 2], 16) / 255, 4) for i in (1, 3, 5)]
                           for p in painted)


def test_an_item_not_in_the_bundle_is_missing_and_the_rest_drawn(bundle):
    cat, out, _ = bundle
    manifest, shared, packs = engine_bundle.load_bundle(out)
    pkg = engine_bundle.assemble(cat, manifest, shared, packs, {**BASIC, "headwear": "headwear015"})
    assert pkg["missing"] == ["headwear/headwear015"] and pkg["layers"]


def test_every_item_of_the_catalog_is_named_for_the_whole_export():
    cat = Catalog()
    keys = engine_bundle.all_keys(cat)
    assert keys[0] == "base/-" and len(keys) == len(set(keys))
    assert {"top/top003", "faceexpression/faceexpression001-01", "spitem/spitem003"} <= set(keys)
    assert not any(k.startswith(("emoji/", "background_palette/")) for k in keys)  # (not drawn items)
    assert len(keys) == 1 + sum(len(spec["items"]) for slot, spec in cat.slots.items()
                                if cat.kind(slot) == "asset" and slot != "emoji")


def test_an_item_that_cannot_be_rigged_is_reported_and_the_rest_written(tmp_path, monkeypatch):
    cat = Catalog()
    rigged = engine_bundle.item_pack
    def pack(catalog, slot, item, head_box):
        if item == "hair001":
            raise ValueError("no such drawing")
        return rigged(catalog, slot, item, head_box)
    monkeypatch.setattr(engine_bundle, "item_pack", pack)
    failed = []
    manifest = engine_bundle.write_bundle(cat, ["base/-", "hair/hair001", "bottom/bottom001"], tmp_path, failed=failed)
    assert [k for k, _ in failed] == ["hair/hair001"] and "no such drawing" in failed[0][1]
    assert set(manifest["items"]) == {"base/-", "bottom/bottom001"}
    with pytest.raises(ValueError):  # (without a list to report to, the export stops)
        engine_bundle.write_bundle(cat, ["hair/hair001"], tmp_path / "strict")


def test_the_test_combinations_include_a_face_coloring_sharing_its_rig():
    cat = Catalog()
    combos = engine_bundle.fixture_combos(cat)
    assert set(combos) == {"basic", "coat", "gloves", "sleeveless", "coloring"}
    face = combos["coloring"]["faceexpression"]
    assert face != combos["basic"]["faceexpression"]
    assert catalog_rig.shared_rigs(cat)[f"faceexpression/{face}"] == f"faceexpression/{combos['basic']['faceexpression']}"


def test_the_fixtures_keep_the_prototypes_tables_beside_the_bundle(tmp_path):
    cat = Catalog()
    engine_bundle.write_fixtures(cat, tmp_path)
    tables = json.loads((tmp_path / "tables.json").read_text())
    assert "expr:joy" in tables["keys"] and "tables" not in json.loads((tmp_path / "bundle/shared.json").read_text())


def test_the_face_data_names_every_channel_and_expression():
    import expressions
    import face_channels
    data = engine_bundle.face_data()
    json.dumps(data)  # (no numpy value left)
    assert {c["name"] for c in data["channels"]} == set(face_channels.BY_NAME)
    assert set(data["expressions"]) == set(expressions.EXPRESSIONS) - {"neutral"}
    assert data["expressions"]["joy"]["weight"] == 0.8
    assert data["regions"]["brow_raise"] == "brows" and "eyes" not in data["regions"].values()
    assert data["regions"]["flush"] == "cheeks" and data["regions"]["head"] == "head"


def test_the_face_cases_are_the_rules_answers():
    import face_channels
    cases = engine_bundle.face_cases()
    assert len(cases) >= 300
    for case in cases:
        assert case["controls"] == engine_bundle._engine_controls(face_channels.controls(case["pose"]))
    assert any("@" in k for c in cases for k in c["pose"]) and any("asym" in c["pose"] for c in cases)
    assert cases == engine_bundle.face_cases()


def test_every_constant_the_face_rules_read_is_in_the_face_data():
    import inspect
    import re
    import face_channels
    covered = {"ANGER_RED": "angerRed", "ASYM": "asym", "BLINK_SHAPES": "blinkShapes", "BROW_LIDS": "browLids",
               "BROW_ON_LIDS": "browOnLids", "BROW_TARGETS": "browTargets", "BY_NAME": "channels",
               "CHANNELS": "channels", "CHEEK_RAISE": "cheekRaise", "EXPR": "expressions", "EXPR_BROWS": "exprBrows",
               "EXPR_BROW_SHOW": "exprBrowShow", "EXPR_RIDGE": "exprRidge", "EYES_WIDE": "eyesWide", "GAZE": "gaze",
               "HEAD_NOD": "headNod", "HEAD_PITCH": "headPitch", "HEAD_TILT": "headTilt", "HEAD_TURN": "headTurn",
               "LID_FLOOR": "lidFloor", "LID_REST": "lidRest", "LID_SHAPES": "lidShapes", "LID_TARGETS": "lidTargets",
               "MOUTH_INNER": "mouthInner", "MOUTH_MAX": "mouthMax", "MOUTH_OPENING": "mouthOpening",
               "MOUTH_TARGETS": "mouthTargets", "OPEN_SHAPES": "openShapes", "REGIONS": "regions",
               "SHUT_SHAPES": "shutShapes", "SPOKEN": "spoken", "TEETH_HIDE": "teethHide"}
    source = inspect.getsource(face_channels.controls) + inspect.getsource(face_channels.limit_lids)
    read = {n for n in re.findall(r"\b[A-Z][A-Z_0-9]+\b", source) if hasattr(face_channels, n)}
    assert read <= set(covered), f"not exported yet: {sorted(read - set(covered))}"
    data = engine_bundle.face_data()
    assert all(key in data for key in covered.values())
