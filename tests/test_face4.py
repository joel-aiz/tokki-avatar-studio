"""인상 4 (faceexpression004): tall eyes under drawn lids whose edge arches up, a bar mouth with buck teeth."""
import numpy as np

import catalog_rig
import motions as motion_defs
from generated import art_lid_arch, art_lid_rest, eye_circles, eye_fit_circles, eye_outlines, profile
from morph import morph_keys

FACE4 = ("faceexpression", "faceexpression004-01")


def parts_of(rig):
    return {p["name"]: p for p in rig.parts}


def scene_parts(scene):
    return {p["name"]: p for p in scene["parts"]}


def test_the_drawn_lids_arch_and_the_generated_ones_keep_it(item_rigs):
    scene, rig, _, owned = item_rigs(*FACE4)
    sp = scene_parts(scene)
    assert art_lid_arch(sp["eye"], sp["eyelid"]) > 0.1  # the edge's middle rises
    outer, inner = art_lid_rest(sp["eye"], sp["eyelid"])
    assert -0.3 < outer < 0 and -0.3 < inner < 0.1  # a little above the middle of the tall eyes
    parts = parts_of(rig)
    assert "eyelid" not in parts and "eyelid" not in owned and "lids" in rig.fixed_opacity
    # the lids at rest: the middle of each edge is higher than its ends, as drawn
    rest = rig.morph_targets["lids"]["closed"][0][0]
    for lid, outline in zip(rest, eye_outlines(parts["eye"])):
        pts = lid[:, 0]
        n = len(pts) // 2
        edge = pts[n:][::-1]  # the bottom edge, left to right
        middle = edge[np.argmin(np.abs(edge[:, 0] - outline[:, 0].mean()))]
        assert middle[1] < min(edge[2, 1], edge[-3, 1]) - 1


def test_a_shut_lid_covers_the_whole_eye(item_rigs):
    _, rig, _, _ = item_rigs(*FACE4)
    parts = parts_of(rig)
    _, closed = rig.morph_targets["lids"]["closed"]
    for lid, outline in zip(closed[0], eye_outlines(parts["eye"])):
        pts = lid[:, 0]
        edge = pts[len(pts) // 2:]
        edge = edge[(edge[:, 0] > outline[:, 0].min() + 1) & (edge[:, 0] < outline[:, 0].max() - 1)]  # over the eye
        _, bottom = profile(outline, edge[:, 0])
        assert np.all(edge[:, 1] >= bottom - 0.5)  # no slit left at the bottom


def test_effects_inside_the_eyes_fit_the_tall_eyes(item_rigs):
    scene, _, _, _ = item_rigs(*FACE4)
    eye = scene_parts(scene)["eye"]
    tall, fit = eye_circles(eye)[0][1], eye_fit_circles(eye)[0][1]
    assert fit < 0.85 * tall  # spirals and hearts are sized by the narrower half


def test_the_buck_teeth_stay_drawn(item_rigs):
    _, rig, _, _ = item_rigs(*FACE4)
    parts = parts_of(rig)
    assert parts["teeth"]["role"] == "head" and "teeth" not in rig.morph_follow  # the drawn teeth, as on 인상 1
    assert morph_keys(rig, motion_defs.smile(), "mouth")


def test_face4_items_can_be_rigged(tmp_path, monkeypatch, catalog):
    monkeypatch.setattr(catalog_rig, "RIGGED", tmp_path / "rigged")
    _, failures = catalog_rig.generate([FACE4], ["idle", "angry"], catalog=catalog)
    assert not failures
