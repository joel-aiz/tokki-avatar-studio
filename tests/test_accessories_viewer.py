import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

import catalog_rig
from test_viewer import CHROME, lottie_web_frames, run_server

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
ACC = {"faceexpression": "faceexpression001-01", "headwear": "headwear030", "bditem": "backitem009",
       "bddeco": "item007"}
FADING = {"faceexpression": "faceexpression001-01", "bditem": "backitem004", "bddeco": "item001"}  # ripples fade
CLOUD = {"faceexpression": "faceexpression001-01", "headitem": "headitem012", "bddeco": "Item030",
         "bditem": "backitem019"}  # raindrops fade, the fan waves, the tail sways (baked)


@pytest.fixture(scope="module")
def acc_server(tmp_path_factory, catalog):
    root = tmp_path_factory.mktemp("acc")
    old = catalog_rig.RIGGED
    catalog_rig.RIGGED = root / "rigged"
    items = sorted(set(catalog.selected_items(ACC)) | set(catalog.selected_items(FADING))
                   | set(catalog.selected_items(CLOUD)))
    _, failures = catalog_rig.generate(items, ["wave"], catalog=catalog)
    assert not failures
    yield from run_server(root / "rigged")
    catalog_rig.RIGGED = old


@pytest.mark.parametrize("selection", [ACC, FADING, CLOUD], ids=["moving", "fading", "cloud"])
def test_viewer_moves_accessories_like_python(acc_server, catalog, tmp_path, selection):
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_compose.js"), acc_server, json.dumps(selection), "wave"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    viewer = json.loads(out)
    assert viewer["missing"] == []
    python, _ = catalog_rig.compose(catalog, selection, "wave")
    frames = [0, 4, 8, 22]
    (tmp_path / "v").mkdir()
    (tmp_path / "p").mkdir()
    for a, b in zip(lottie_web_frames(viewer["data"], frames, tmp_path / "v"),
                    lottie_web_frames(python, frames, tmp_path / "p")):
        diff = np.abs(a - b)
        assert diff.max() <= 2 and (diff > 0).mean() < 0.001
