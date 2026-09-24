"""Arm / leg / torso regions of the body and the outfits (auto_rig.analyze_body, regions.py)."""
import numpy as np

BOTTOM = ("bottom", "bottom001")


def test_the_legs_part_at_the_line_drawn_between_them(item_rigs):
    _, rig, _, _ = item_rigs(*BOTTOM)
    geo = rig.geometry
    assert abs(geo["leg_split_x"] - 272.5) < 1 and abs(geo["crotch_y"] - 517) < 1  # the body's divider line
    for side in ("L", "R"):
        hip, knee = rig.bones[f"thigh_{side}"], rig.bones[f"shin_{side}"]
        assert hip.parent == "root" and knee.parent == f"thigh_{side}"
        assert hip.pivot[1] == geo["crotch_y"] < knee.pivot[1] < geo["bottom_y"]
    assert rig.bones["thigh_L"].pivot[0] < geo["leg_split_x"] < rig.bones["thigh_R"].pivot[0]
