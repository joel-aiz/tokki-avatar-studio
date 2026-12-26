"""인상 2 (faceexpression002): lids and brows drawn in the face, a curved mouth without teeth."""
import numpy as np
import pytest

import catalog_rig
import motions as motion_defs
from generated import BROW_SHAPES, LID_RADIUS, eye_outlines, profile
from morph import MouthFrame, morph_keys, subdivided_rest
from svg_to_lottie import load_svg_paths

FACE2 = ("faceexpression", "faceexpression002-01")
FACE1 = ("faceexpression", "faceexpression001-01")


def parts_of(rig):
    return {p["name"]: p for p in rig.parts}


def test_the_drawn_lids_give_way_to_lids_that_move(item_rigs):
    _, rig, _, owned = item_rigs(*FACE2)
    parts = parts_of(rig)
    assert "eyelid" not in parts and "eyelid" not in owned  # replaced, not drawn twice
    assert not parts["lids"].get("hidden") and "lids" in rig.fixed_opacity  # always shown
    assert "open" in rig.morph_targets["lids"] and "closed" in rig.morph_targets["lids"]


def test_the_lids_start_where_the_drawn_ones_are(item_rigs):
    from generated import art_lid_rest
    scene, rig, _, _ = item_rigs(*FACE2)
    scene_parts = {p["name"]: p for p in scene["parts"]}
    outer, inner = art_lid_rest(scene_parts["eye"], scene_parts["eyelid"])
    assert abs(outer) < 0.1 and abs(inner) < 0.1  # about the middle of the eyes


def test_lids_fit_inside_the_eyes(item_rigs):
    _, rig, _, _ = item_rigs(*FACE2)
    parts = parts_of(rig)
    outlines = eye_outlines(parts["eye"])
    rest, closed = rig.morph_targets["lids"]["closed"]
    for eye, lid in zip(outlines, closed[0]):
        # within the eye grown by LID_RADIUS (a hair larger, to cover its edge), not a circle around it
        c = (eye.min(axis=0) + eye.max(axis=0)) / 2
        grown = c + LID_RADIUS * (eye - c)
        pts = lid[:, 0]
        top, bottom = profile(grown, pts[:, 0])
        assert np.all(pts[:, 1] >= top - 0.3) and np.all(pts[:, 1] <= bottom + 0.3)
        assert np.all(pts[:, 0] >= grown[:, 0].min() - 0.3) and np.all(pts[:, 0] <= grown[:, 0].max() + 0.3)


def test_the_motions_opacity_does_not_hide_the_lids(item_rigs):
    _, rig, _, _ = item_rigs(*FACE2)
    angry = motion_defs.angry()
    assert "lids" in angry.opacity and rig.opacity(angry, "lids") is None
    assert rig.opacity(angry, "anger") is not None


def test_brows_morph_by_look(item_rigs):
    _, rig, _, _ = item_rigs(*FACE2)
    targets = rig.morph_targets["brows"]
    # the looks, and the one-sided ones the face channels turn (auto_rig.SIDE_TARGETS)
    assert set(targets) == set(BROW_SHAPES) | {f"{n}_{s}" for n in ("raise", "sad") for s in "LR"}
    rest, angry = targets["angry"]
    (left, right), (left_t, right_t) = sorted(rest[0], key=lambda s: s[:, 0, 0].mean()), \
        sorted(angry[0], key=lambda s: s[:, 0, 0].mean())
    # a V: each brow's inner end (toward the other) is lower than its outer end
    assert left_t[np.argmax(left_t[:, 0, 0]), 0, 1] > left_t[np.argmin(left_t[:, 0, 0]), 0, 1]
    assert right_t[np.argmin(right_t[:, 0, 0]), 0, 1] > right_t[np.argmax(right_t[:, 0, 0]), 0, 1]
    assert morph_keys(rig, motion_defs.angry(), "brows")  # the motion moves them


def test_a_face_without_teeth_gets_teeth_that_open_with_the_mouth(item_rigs):
    _, rig, _, _ = item_rigs(*FACE2)
    assert rig.morph_follow["teeth"] == "mouth"
    times, _, shapes = morph_keys(rig, motion_defs.smile(), "teeth")
    height = lambda shape: np.ptp(np.concatenate([s[:, 0, 1] for p in shape for s in p]))  # noqa: E731
    assert height(shapes[times.index(10)]) > 5 * height(shapes[0])  # a speck at rest, teeth once open


def test_the_teeth_are_as_big_as_the_drawn_angry_face_s(item_rigs):
    """faceexpression002-05 bares two teeth about half the mouth wide; a yawn shows none (002-06)."""
    _, rig, _, _ = item_rigs(*FACE2)
    box = lambda shape: np.ptp(np.concatenate([s.reshape(-1, 2) for p in shape for s in p]), axis=0)  # noqa: E731
    teeth, mouth = rig.morph_targets["teeth"], rig.morph_targets["mouth"]
    (tw, th), (mw, mh) = box(teeth["grimace"][1]), box(mouth["grimace"][1])
    assert tw > 0.45 * mw and th > 0.3 * mh
    assert box(teeth["smile"][1])[0] < 1.2 * tw  # a wider mouth: teeth about as wide
    assert box(teeth["yawn"][1])[1] < 0.1 * th


def test_motions_size_the_made_teeth_apart_from_the_mouth(item_rigs):
    """A light smile (wave, shy) shows no made teeth; nervous bares them bigger than its opening would."""
    _, rig, _, _ = item_rigs(*FACE2)
    height = lambda shape: np.ptp(np.concatenate([s[:, 0, 1] for p in shape for s in p]))  # noqa: E731
    for motion in (motion_defs.wave(), motion_defs.shy()):
        times, _, shapes = morph_keys(rig, motion, "teeth")
        assert max(height(s) for s in shapes) == pytest.approx(height(shapes[0]))
    nervous = motion_defs.nervous()
    times, _, shapes = morph_keys(rig, nervous, "teeth")
    grimace = rig.morph_targets["teeth"]["grimace"][1]
    assert height(shapes[times.index(20)]) > 0.8 * height(grimace)
    _, face1, _, _ = item_rigs(*FACE1)
    assert morph_keys(face1, nervous, "teeth") is None  # drawn teeth ignore the tracks


def test_face1_keeps_its_drawn_teeth_and_has_no_brows(item_rigs):
    _, rig, _, _ = item_rigs(*FACE1)
    assert "teeth" not in rig.morph_follow and "brows" not in rig.morph_targets
    assert not rig.fixed_opacity


def test_a_flat_mouth_bar_reads_as_itself():
    rest, (x0, y0, x1, y1) = subdivided_rest(load_svg_paths(catalog_rig.ROOT / "parts" / "mouth.svg"))
    f = MouthFrame(rest)
    assert f.y0 == pytest.approx(y0, abs=0.3) and f.y0 + f.h == pytest.approx(y1, abs=0.3)


def test_the_curved_mouth_is_read_along_its_curve(item_rigs):
    scene, _, _, _ = item_rigs(*FACE2)
    mouth = next(p for p in scene["parts"] if p["name"] == "mouth")
    f = MouthFrame(subdivided_rest(load_svg_paths(catalog_rig.ROOT / mouth["svg"]))[0])
    mid = (f.top + f.bottom) / 2
    assert mid[len(mid) // 2] - min(mid[0], mid[-1]) > 2  # a smile: the middle lower than the ends
    assert 3 < f.h < 8  # the line's thickness, not the curve's height


def test_face2_items_can_be_rigged(tmp_path, monkeypatch, catalog):
    monkeypatch.setattr(catalog_rig, "RIGGED", tmp_path / "rigged")
    _, failures = catalog_rig.generate([FACE2], ["idle"], catalog=catalog)
    assert not failures



FACE4 = ("faceexpression", "faceexpression004-01")


@pytest.mark.parametrize("face", [FACE1, FACE2, FACE4])
def test_crying_eyes_are_as_the_faces_draw_them(item_rigs, face):
    """faceexpression001/002/004-04: open eyes (no lids), grown pupils that shine, water in the
    bottom third of the eyes that rises and sinks, capsule tears under the eyes' middles."""
    _, rig, _, _ = item_rigs(*face)
    parts = parts_of(rig)
    cry = motion_defs.cry()
    assert set(cry.morphs["lids"]) == {"open"}  # no lids come down; drawn ones lift
    rest, grown = rig.morph_targets["eye_pupil"]["teary"]
    width = lambda shape: np.ptp(np.concatenate([s[:, 0, 0] for p in shape for s in p[:1]]))  # noqa: E731
    assert width(grown) > 1.4 * width(rest)
    assert rig.opacity(cry, "eye_shine") is not None and parts["eye_shine"]["bone"] == "pupils"
    assert "twinkle" in rig.morph_targets["eye_shine"] and "empty" in rig.morph_targets["welling"]
    left_eye = sorted(eye_outlines(parts["eye"]), key=lambda o: o[:, 0].mean())[0]
    tear = rig.bones["tear_l1"].pivot
    assert abs(tear[0] - (left_eye[:, 0].min() + left_eye[:, 0].max()) / 2) < 1  # under the eye's middle
    assert 0 < tear[1] - left_eye[:, 1].max() < 10  # right under the eye
    falls = [float(cry.bones["tear_r1"].translate.value(t)[1]) for t in range(cry.frames)]
    assert 65 < max(falls) < 75 and falls[0] == falls[-1] == 0


@pytest.mark.parametrize("face, shuts", [(FACE1, True), (FACE2, False), (FACE4, True)])
def test_the_crying_mouth_follows_the_drawn_mouth(item_rigs, face, shuts):
    """A mouth with front teeth drawn (인상 1, 4) shuts in a frown over its hidden teeth; a curved one opens."""
    _, rig, _, _ = item_rigs(*face)
    cry = motion_defs.cry()
    targets = rig.morph_targets["mouth"]
    assert (targets["cry"] is targets["frown"]) == shuts
    assert ("cry_mouth" in rig.color_roles) != shuts  # only an opening mouth darkens inside
    teeth_hide = rig.opacity(cry, "teeth")
    assert (teeth_hide is not None and float(teeth_hide.value(60)) == 0) == shuts


def test_lids_held_open_are_let_go_while_a_blink_shuts():
    """인상 2's drawn lids, lifted for a look, stayed lifted through the blink: the eyes stopped half way."""
    both = []
    for make in motion_defs.ALL:
        m = make()
        lids = m.morphs.get("lids", {})
        if {"open", "closed"} <= set(lids):
            both.append(m.name)
            for f in range(m.frames + 1):
                assert float(lids["closed"].value(f)) < 1 or float(lids["open"].value(f)) == 0, (m.name, f)
    assert {"curious", "think", "doubt", "realize", "ponder"} <= set(both)
