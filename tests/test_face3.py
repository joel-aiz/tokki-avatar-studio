"""인상 3 (faceexpression003): pupils only (black dots, no eye whites), a mouth drawn as a plain line."""
import numpy as np

import catalog_rig
import motions as motion_defs
from generated import PUPIL_EYE_SCALE, eye_circles
from morph import MouthFrame, morph_keys, subdivided_rest
from svg_to_lottie import load_svg_paths

FACE3 = ("faceexpression", "faceexpression003-01")
FACE1 = ("faceexpression", "faceexpression001-01")


def parts_of(rig):
    return {p["name"]: p for p in rig.parts}


def test_the_line_mouth_becomes_a_bar_the_shapes_can_open(item_rigs):
    _, rig, _, _ = item_rigs(*FACE3)
    mouth = parts_of(rig)["mouth"]
    paths = load_svg_paths(catalog_rig.ROOT / mouth["svg"])
    assert all(p["fill"] is not None for p in paths)  # filled, where the stroke painted
    f = MouthFrame(subdivided_rest(paths)[0])
    assert 4 < f.h < 7  # the stroke's width (2 px on the 200 px face, 2.725x)
    assert rig.color_roles["mouth"].startswith("#")  # a color the motions can darken
    times, _, shapes = morph_keys(rig, motion_defs.smile(), "mouth")
    height = lambda shape: np.ptp(np.concatenate([s[:, 0, 1] for p in shape for s in p]))  # noqa: E731
    assert height(shapes[times.index(10)]) > 3 * height(shapes[0])  # it opens


def test_effects_are_made_around_eyes_that_are_not_drawn(item_rigs):
    scene, rig, _, _ = item_rigs(*FACE3)
    parts = parts_of(rig)
    assert "eye" not in parts
    for name in ("eye_arcs", "lids", "dark_circles", "pupil_tear_L", "sweat", "anger", "spiral_L", "heart_eyes",
                 "wink_lid", "wink_arc", "drool", "sigh"):
        assert name in parts, name
    assert "welling" not in parts  # no eye white for the water to fill


def test_the_line_mouth_opens_without_teeth(item_rigs):
    _, rig, _, _ = item_rigs(*FACE3)
    assert "teeth" not in parts_of(rig) and "teeth" not in rig.morph_follow  # drawn without teeth
    assert "tongue" in parts_of(rig)


def test_the_marks_are_sized_like_on_a_face_with_eye_whites(item_rigs):
    _, rig1, _, _ = item_rigs(*FACE1)
    _, rig3, _, _ = item_rigs(*FACE3)
    r1 = np.mean([r for _, r in eye_circles(parts_of(rig1)["eye"])])
    r3 = PUPIL_EYE_SCALE * np.mean([r for _, r in eye_circles(parts_of(rig3)["eye_pupil"])])
    assert abs(r3 / r1 - 1) < 0.1


def test_a_blink_squashes_the_dots(item_rigs):
    _, rig, _, _ = item_rigs(*FACE3)
    times, _, shapes = morph_keys(rig, motion_defs.idle(), "eye_pupil")
    tall = lambda shape: np.ptp(shape[0][0][:, 0, 1])  # noqa: E731 - the screen-left dot
    wide = lambda shape: np.ptp(shape[0][0][:, 0, 0])  # noqa: E731
    shut = shapes[times.index(63)]  # blink(m, 59): shut at 63
    assert tall(shut) < 0.25 * tall(shapes[0]) and wide(shut) > wide(shapes[0])  # a dash


def test_drawn_eyes_keep_their_pupils_through_a_blink(item_rigs):
    _, rig, _, _ = item_rigs(*FACE1)
    rest, closed = rig.morph_targets["eye_pupil"]["closed"]
    assert all(np.allclose(a, b) for pa, pb in zip(rest, closed) for a, b in zip(pa, pb))


def test_the_skin_lids_cut_the_dots_and_follow_them(catalog, head_box):
    # rigged here: generated parts are written to one shared file per name (build/generated), so read
    # it before another rig overwrites it
    _, rig, _, _ = catalog_rig.item_rig(catalog, *FACE3, head_box)
    lids = parts_of(rig)["lids"]
    assert lids["bone"] == "pupils"  # the cut moves where the dots look
    assert 'data-color="face"' in (catalog_rig.ROOT / lids["svg"]).read_text()  # skin, not the eyelid color
    rest, closed = rig.morph_targets["lids"]["closed"]  # a blink squashes the dots instead
    assert all(np.allclose(a, b) for pa, pb in zip(rest, closed) for a, b in zip(pa, pb))
    rest, heavy = rig.morph_targets["lids"]["heavy"]  # bored: sunk over most of each dot
    assert not all(np.allclose(a, b) for pa, pb in zip(rest, heavy) for a, b in zip(pa, pb))


def test_face3_items_can_be_rigged(tmp_path, monkeypatch, catalog):
    monkeypatch.setattr(catalog_rig, "RIGGED", tmp_path / "rigged")
    _, failures = catalog_rig.generate([FACE3], ["idle", "smile"], catalog=catalog)
    assert not failures


def test_angry_and_crying_eyes_are_drawn_like_the_face_s_own(item_rigs):
    """faceexpression003-05 glares with yellow eyes under a lid line; 003-04 cries with big shining dots."""
    _, rig, _, _ = item_rigs(*FACE3)
    parts = parts_of(rig)
    for name in ("pupil_glare", "pupil_shine"):
        assert parts[name]["bone"] == "pupils" and parts[name]["hidden"]
    order = [p["name"] for p in rig.parts]
    assert order.index("pupil_glare") < order.index("lids")  # in front of the lids that cut the dots
    assert rig.opacity(motion_defs.angry(), "pupil_glare") is not None
    cry = motion_defs.cry()
    assert rig.opacity(cry, "pupil_shine") is not None
    rest, grown = rig.morph_targets["eye_pupil"]["teary"]
    width = lambda shape: np.ptp(shape[0][0][:, 0, 0])  # noqa: E731
    assert width(grown) > 1.3 * width(rest)
    lids = rig.morph_targets["lids"]["cry"]
    assert np.allclose(lids[0][0][0], lids[1][0][0])  # no sad lids cut the growing dots


def test_other_faces_cry_and_glare_as_before(item_rigs):
    _, rig, _, _ = item_rigs(*FACE1)
    assert "pupil_glare" not in parts_of(rig) and "pupil_shine" not in parts_of(rig)
    rest, grown = rig.morph_targets["eye_pupil"]["teary"]
    assert np.allclose(rest[0][0], grown[0][0])
    sad, cry = rig.morph_targets["lids"]["sad"][1], rig.morph_targets["lids"]["cry"][1]
    assert np.allclose(sad[0][0], cry[0][0])


def test_face3_cries_drops_that_hang_from_its_dots(item_rigs):
    """faceexpression003-04: a big drop on a tail and a small one hang under the dots and fall
    (the tail draws back), instead of 인상 1's capsules."""
    _, rig, _, _ = item_rigs(*FACE3)
    parts = parts_of(rig)
    assert "tear_l1" not in parts
    cry = motion_defs.cry()
    for name in ("pupil_tear_L", "pupil_tear_L_neck", "pupil_tear_R", "pupil_tear_R_neck"):
        assert rig.bones[name].parent == "pupils"  # they go where the dots look
        assert rig.opacity(cry, name) is not None and name in cry.bones
    for name in ("pupil_tear_L", "pupil_tear_R"):
        falls = [float(cry.bones[name].translate.value(t)[1]) for t in range(cry.frames)]
        assert max(falls) > 50 and falls[0] == falls[-1] == 0  # each drop falls, then is gone
    assert cry.bones["pupil_tear_L_neck"].scale.value(47)[1] < 20  # the tail drew back as the drop fell
    left, right = (parts[n] for n in ("pupil_tear_L", "pupil_tear_R"))
    dots = [c for c, _ in eye_circles(parts["eye_pupil"])]
    mid = (dots[0][0] + dots[1][0]) / 2 + parts["eye_pupil"]["x"]
    assert abs((left["pivot"][0] - mid) + (right["pivot"][0] - mid)) < 1  # mirror images, out at the outer corners
    assert abs(left["pivot"][1] - right["pivot"][1]) < 1
    _, face1, _, _ = item_rigs(*FACE1)
    assert "tear_l1" in parts_of(face1) and "pupil_tear_L" not in parts_of(face1)
