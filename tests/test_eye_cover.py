import json

import catalog_rig
import catalog_store

EXPECTED = {f"faceitem{n:03d}" for n in (4, 5, 12, 15, 16, 17, 18, 19)}


def test_eye_covering_face_items(catalog, item_rigs):
    items = [i["id"] for i in json.loads(catalog_store.catalog_json().read_text())
             ["slots"]["faceitem"]["items"]]
    got = {item for item in items if catalog_rig.covers_eyes(item_rigs("faceitem", item)[0], "faceitem", item)}
    assert got == EXPECTED
