import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

import catalog_rig
import motion_types
from test_viewer import CHROME, lottie_web_frames, run_server

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
SP = {"faceexpression": "faceexpression001-01", "spitem": "spitem003"}


@pytest.fixture(scope="module")
def type_store(tmp_path_factory, catalog):
    root = tmp_path_factory.mktemp("mtypes")
    old = catalog_rig.RIGGED, motion_types.MOTION_TYPES
    catalog_rig.RIGGED, motion_types.MOTION_TYPES = root / "rigged", root / "motion_types.json"
    motion_types.save({"spitem003": "animal"})
    _, failures = catalog_rig.generate(catalog.selected_items(SP), ["wave", "idle"], catalog=catalog)
    assert not failures
    yield root
    catalog_rig.RIGGED, motion_types.MOTION_TYPES = old


@pytest.fixture(scope="module")
def type_server(type_store):
    yield from run_server(type_store / "rigged", {"AVATAR_MOTION_TYPES": str(type_store / "motion_types.json")})


def test_viewer_moves_a_special_item_by_its_type_like_python(type_server, catalog, tmp_path):
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_compose.js"), type_server, json.dumps(SP), "wave"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    viewer = json.loads(out)
    assert viewer["missing"] == []
    python, missing = catalog_rig.compose(catalog, SP, "wave")
    assert missing == []
    (tmp_path / "v").mkdir()
    (tmp_path / "p").mkdir()
    for a, b in zip(lottie_web_frames(viewer["data"], [0, 12, 30, 45], tmp_path / "v"),
                    lottie_web_frames(python, [0, 12, 30, 45], tmp_path / "p")):
        diff = np.abs(a - b)
        assert diff.max() <= 2 and (diff > 0).mean() < 0.001


def test_motion_tab_picks_the_type(type_server, type_store):
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_motion_type.js"), type_server, json.dumps(SP), "tub"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["before"] == "animal" and shown["after"] == "tub"
    assert "spitem003" in shown["note"] and shown["badge"]  # the wave card says it is a type version
    assert motion_types.load(type_store / "motion_types.json") == {"spitem003": "tub"}
