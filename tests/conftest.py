import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))


@pytest.fixture(scope="session")
def catalog():
    from catalog_model import Catalog
    return Catalog()


@pytest.fixture(scope="session")
def head_box(catalog):
    import catalog_rig
    return catalog_rig.reference_head_box(catalog)


@pytest.fixture(scope="session")
def item_rigs(catalog, head_box):
    """(slot, item) -> (scene, rig, canvas, owned), built once per test run."""
    import catalog_rig
    cache = {}

    def get(slot, item):
        if (slot, item) not in cache:
            cache[(slot, item)] = catalog_rig.item_rig(catalog, slot, item, head_box)
        return cache[(slot, item)]
    return get


@pytest.fixture(autouse=True, scope="session")
def isolated_studio_files(tmp_path_factory):
    """Studio servers started by tests never touch the studio's own saved sets (sets/)."""
    os.environ["AVATAR_SETS_DIR"] = str(tmp_path_factory.mktemp("sets"))
    yield
