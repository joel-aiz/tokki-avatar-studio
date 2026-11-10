import sys
from pathlib import Path

import numpy as np
import pytest

import motion_graphics

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

FACES = [("faceexpression", f"faceexpression00{i}-01") for i in (1, 2, 3, 4)]


@pytest.mark.parametrize("src", FACES)
def test_the_anchors_sit_alike_on_every_face(item_rigs, src):
    _, rig, _, _ = item_rigs(*src)
    g = rig.geometry["marks"]
    r = g["r"]
    at = lambda k: np.array(g[k]) / r  # noqa: E731
    assert at("top")[1] < at("forehead")[1] < at("cheek_L")[1]
    assert at("cheek_L")[0] < at("forehead")[0] < at("cheek_R")[0]
    assert abs(at("cheek_L")[1] - at("cheek_R")[1]) < 0.2
    assert set(g) == {"r", *motion_graphics.ANCHORS}


def test_the_rig_s_parts_and_bones_are_as_before(item_rigs):
    _, rig, _, _ = item_rigs(*FACES[0])
    assert not any(p["name"].startswith("g_") for p in rig.parts) and not any(b.startswith("g_") for b in rig.bones)


def test_the_reference_file_is_what_the_tool_measures_now(item_rigs):
    from motion_graphics_reference import measure  # the tool's function: the content, no file written
    assert measure(item_rigs) == motion_graphics.reference()


def test_the_reference_marks_are_in_the_shape_format():
    ref = motion_graphics.reference()
    assert set(ref["marks"]) == set(motion_graphics.REFERENCE_MARKS)
    for mark in ref["marks"].values():
        assert mark["anchor"] in motion_graphics.ANCHORS and mark["shapes"]
        for s in mark["shapes"]:
            assert s["type"] == "path" and set(s["d"]) <= set("MLCZ0123456789.- ")
            assert ("fill" in s) != ("stroke" in s) and ("width" in s) == ("stroke" in s)
            assert 0.3 <= s.get("opacity", 1) <= 1
    lo, hi = ref["strokes"]
    assert 0 < lo <= hi and ref["markMax"] > 0 and ref["speed"] > 0
