"""A small store of rigged pieces for the Lottie reimport tests (lottie_reimport.py, studio_server's
/api/motion-reimport/*): two avatars and a few motions only, so the modules that use it do not rig every motion
(test_equivalence's `store` does)."""
import pytest

import catalog_rig
from test_equivalence import SELECTIONS

REIMPORT_SELECTIONS = {"reference": SELECTIONS["reference"], "outfit": SELECTIONS["outfit"]}
REIMPORT_MOTIONS = ["cry", "wave", "hop"]


@pytest.fixture(scope="module")
def small_store(tmp_path_factory, catalog):
    import accessories
    path = tmp_path_factory.mktemp("rigged")
    old, old_acc, old_work = catalog_rig.RIGGED, accessories.ACCESSORY_PARTS, catalog_rig.WORK
    catalog_rig.RIGGED = path
    catalog_rig.WORK = tmp_path_factory.mktemp("work")
    accessories.ACCESSORY_PARTS = path / "no_accessory_parts.json"
    items = []
    for selection in REIMPORT_SELECTIONS.values():
        items += catalog.selected_items(selection)
    _, failures = catalog_rig.generate(items, REIMPORT_MOTIONS, catalog=catalog)
    assert not failures
    yield path
    catalog_rig.RIGGED, accessories.ACCESSORY_PARTS, catalog_rig.WORK = old, old_acc, old_work
