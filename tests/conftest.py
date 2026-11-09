import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
# the checks look at every animation in the tests (pipeline/checks.py keeps what it found otherwise: a test that
# changes a limit or draws on a store of its own must not meet what another run kept)
os.environ.setdefault("AVATAR_CHECK_CACHE", "off")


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
    """Tests and the studio servers they start never touch the studio's own files."""
    os.environ["AVATAR_SETS_DIR"] = str(tmp_path_factory.mktemp("sets"))
    # nor catalog/motion_types.json: an empty assignment file of their own
    import motion_types
    path = tmp_path_factory.mktemp("mtypes") / "motion_types.json"
    os.environ["AVATAR_MOTION_TYPES"] = str(path)
    motion_types.MOTION_TYPES = path
    # nor the motions designers made on this Mac (user_motions/): the studio's lists have the code's motions only
    import user_motions
    folder = tmp_path_factory.mktemp("user_motions")
    os.environ["AVATAR_USER_MOTIONS_DIR"] = str(folder)
    user_motions.USER_MOTIONS_DIR = folder
    yield
