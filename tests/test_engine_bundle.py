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


def test_the_bundle_has_a_file_per_item_and_the_shared_tables(bundle):
    cat, out, manifest = bundle
    assert manifest["formatVersion"] == engine_bundle.FORMAT_VERSION == 1
    for key in ("base/-", "faceexpression/faceexpression001-01", "hair/hair001", "top/top003", "bottom/bottom001"):
        source = manifest["aliases"].get(key, key)
        entry = manifest["items"][source]
        pack = json.loads((out / entry["file"]).read_text())
        assert f"{pack['slot']}/{pack['item']}" == source and pack["layers"] and pack["bones"]
    shared = json.loads((out / "shared.json").read_text())
    assert shared["canvas"] == list(catalog_rig.CANVAS) and "expr:joy" in shared["tables"]["keys"]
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
