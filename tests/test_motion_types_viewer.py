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


HEAVY = {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom012",
         "shoes": "shoes005"}


@pytest.fixture(scope="module")
def heavy_server(tmp_path_factory, catalog):
    root = tmp_path_factory.mktemp("heavy")
    old = catalog_rig.RIGGED
    catalog_rig.RIGGED = root / "rigged"
    _, failures = catalog_rig.generate(catalog.selected_items(HEAVY), ["hop"], catalog=catalog)
    assert not failures
    yield from run_server(root / "rigged", {})
    catalog_rig.RIGGED = old


def test_an_outfit_of_too_many_points_hops_with_its_legs_still_and_the_player_says_what_it_costs(heavy_server, catalog,
                                                                                                tmp_path):
    """bottom012 (15,000 points): the viewer stacks the legfix version as Python does (the body's and the shoes' own
    fragments of it), the 모션 tab names the type, and the chips under the player say the motion's size, layers,
    frames, points and keyed paths: under 1.5 MB, where the skirt flaring with the legs made it 8 MB."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_compose.js"), heavy_server, json.dumps(HEAVY), "hop"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    viewer = json.loads(out)
    python, missing = catalog_rig.compose(catalog, HEAVY, "hop")
    assert viewer["missing"] == [] and missing == [] and len(json.dumps(python, separators=(",", ":"))) < 1.5e6
    (tmp_path / "v").mkdir()
    (tmp_path / "p").mkdir()
    for a, b in zip(lottie_web_frames(viewer["data"], [0, 16, 24], tmp_path / "v"),
                    lottie_web_frames(python, [0, 16, 24], tmp_path / "p")):
        diff = np.abs(a - b)
        assert diff.max() <= 2 and (diff > 0).mean() < 0.001
    shot = Path(__import__("os").environ.get("AVATAR_PERF_SHOT") or tmp_path / "perf.png")
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_motion_perf.js"), heavy_server, json.dumps(HEAVY), "hop",
                          str(shot)], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["type"] == "legfix"
    texts = [c["text"] for c in shown["chips"]]
    assert [t.split(" ")[0] for t in texts[:5]] == ["용량", "레이어", "프레임", "꼭짓점", "움직이는"], texts
    assert texts[2].startswith("프레임 60") and "다리 고정" in texts[-1]
    assert shown["chips"][3]["level"] == "st-error"  # (15,000 points drawn every frame: said in red)
