"""The outline check (tools/pose_rig_lab/outline_check.py) on drawn shapes it must read right: a smooth circle and
a clean rectangle are clean, a polygon standing for a circle is a faceted curve, a small kink in a straight side and
a hairline gap between two pieces are found."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "pose_rig_lab"))
import outline_check as oc  # noqa: E402

BOX = (0, 0, 40, 40)


def check(inner):
    mask = oc.render(inner.replace("<path", '<path fill="#fff"'), BOX, oc.SCALE)
    return oc.check(mask, None, BOX, oc.SCALE)


def kinds(res):
    return sorted(f["kind"] for f in res["found"])


def test_a_circle_and_a_rectangle_are_clean():
    assert kinds(check('<circle cx="20" cy="20" r="8" fill="#fff"/>')) == []
    assert kinds(check('<path d="M10 8H30V32H10Z"/>')) == []


def test_a_polygon_drawn_for_a_circle_is_a_faceted_curve():
    a = 2 * np.pi * np.arange(24) / 24
    d = "M" + "L".join(f"{20 + 8 * np.cos(t):.3f} {20 + 8 * np.sin(t):.3f}" for t in a) + "Z"
    assert "각진 곡선" in kinds(check(f'<path d="{d}"/>'))


def test_a_kink_in_a_straight_side_is_found():
    res = check('<path d="M10 8H30L30.6 20L30 32H10Z"/>')
    kink = [f for f in res["found"] if f["kind"] == "꺾임"]
    assert kink and abs(kink[0]["at"][1] - 20) < 0.5


def test_a_hairline_gap_between_two_pieces_is_found():
    assert "틈" in kinds(check('<path d="M10 8H30V20H10Z"/><path d="M10 20.05H30V32H10Z"/><path d="M10 19H14V22H10Z"/>'
                               '<path d="M26 19H30V22H26Z"/>'))
