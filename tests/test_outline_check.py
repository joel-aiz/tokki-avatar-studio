"""The outline check (tools/pose_rig_lab/outline_check.py) on drawn shapes it must read right: a smooth circle and
a clean rectangle are clean, a polygon standing for a circle is a faceted curve, a small kink in a straight side and
a hairline gap between two pieces are found."""
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "pose_rig_lab"))
import outline_check as oc  # noqa: E402

BOX = (0, 0, 40, 40)
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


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


def shirt(boundary):
    """The figures of a pose (as outline_poses.js keeps them) of a two-paint shirt whose paints meet along boundary
    (an SVG path's points, top to bottom)."""
    left = f'<path d="M10 8L{boundary}L10 32Z" fill="#f00"/>'
    right = f'<path d="M30 8L{boundary}L30 32Z" fill="#00f"/>'
    whole = '<path d="M10 8H30V32H10Z" fill="#fff"/>'
    return {"drawn": left + right, "visible": whole, "alone": whole, "bones": whole.replace("#fff", "#323232"),
            "torso": f'<g data-v2="torso">{left}{right}</g>', "torsoM": [1, 0, 0, 1, 0, 0]}


def inner(figs, rest):
    return [f for f in oc.check_pose(figs, rest)[0]["found"] if f["kind"] == "안쪽 꺾임"]


def test_a_line_inside_the_shirt_kinked_only_in_a_pose_is_found():
    rest = shirt("20 8L20 32")
    kinked = shirt("20 8L20.6 20L20 32")
    found = inner(kinked, rest)
    assert found and abs(found[0]["at"][1] - 20) < 0.5
    assert inner(shirt("20 8L20 32"), rest) == []
    # drawn so at rest too: not a problem
    assert inner(kinked, shirt("20 8L20.6 20L20 32")) == []



def test_a_drawn_corner_turned_with_the_torso_is_not_a_kink():
    # the same shirt turned 10° as a whole (the torso's matrix): its drawn corner reads a little apart in the turned
    # raster, but the two pictures are the same (top022 동작06)
    rest = shirt("20 8L20 20L26 32")
    c, sn = np.cos(np.radians(10)), np.sin(np.radians(10))
    m = [c, sn, -sn, c, 20 - c * 20 + sn * 20, 20 - sn * 20 - c * 20]
    g = lambda x: f'<g transform="matrix({" ".join(map(str, m))})">{x}</g>'
    turned = {k: g(v) for k, v in rest.items() if k != "torsoM"} | {"torsoM": m}
    assert inner(turned, rest) == []
    assert [round(f["at"][1]) for f in inner(shirt("20 8L20.6 20L20 32"), shirt("20 8L20 32"))] == [20]  # (one drawn otherwise: found)


def test_the_hem_bend_is_undone_where_the_page_bends_it():
    # v2Torso: down from Y0 a point goes over to the pelvis by a share growing evenly with its height
    rot = lambda a, c: [np.cos(a), np.sin(a), -np.sin(a), np.cos(a), c[0] - np.cos(a) * c[0] + np.sin(a) * c[1],
                        c[1] - np.sin(a) * c[0] - np.cos(a) * c[1]]
    T, P = rot(0.05, (100, 170)), rot(-0.1, (100, 180))
    bend = {"Y0": 160.0, "hem": 185.0, "torso": T, "pelvis": P}
    by = lambda m, q: np.array([m[0] * q[0] + m[2] * q[1] + m[4], m[1] * q[0] + m[3] * q[1] + m[5]])

    def forward(r):
        if r[1] <= 160:
            return by(T, r)
        if r[1] >= 185:
            return by(P, r)
        u = (r[1] - 160) / 25
        return by(T, r) + u * (by(P, [r[0], 185]) - by(T, [r[0], 185]))
    drawn = np.array([[95.0, 150.0], [104.0, 168.0], [90.0, 184.0], [101.0, 190.0]])
    back = oc.undo_bend({"torsoM": T, "bend": bend}, np.array([forward(r) for r in drawn]))
    assert np.abs(back - drawn).max() < 1e-3


BODY = '<path d="M60 60H140V200H60Z" fill="#3366cc"/>'
STRIPE = '<path d="M60 {y}H140V{y2}H60Z" fill="#ffcc00"/>'


def test_a_pattern_the_outfit_lost_is_found_and_a_moved_one_is_not():
    """무늬 빠짐: a paint of the asset the outfit keeps under half its share of is found (its colour, where it was);
    a stripe moved a little, or the outfit drawn wider, is no loss."""
    orig = BODY + STRIPE.format(y=120, y2=126)
    lost = oc.pattern_lost(orig, BODY)
    assert [f["kind"] for f in lost] == ["무늬 빠짐"] and lost[0]["colour"] == "#ffcc00", lost
    assert abs(lost[0]["at"][1] - 123) < 0.5 and lost[0]["share"][1] == 0
    assert oc.pattern_lost(orig, BODY + STRIPE.format(y=121, y2=127)) == []
    wide = '<path d="M40 60H160V200H40Z" fill="#3366cc"/><path d="M40 120H160V126H40Z" fill="#ffcc00"/>'
    assert oc.pattern_lost(orig, wide) == []


def test_a_bottoms_seam_left_out_is_no_loss():
    """The seam down a bottom's middle, left out of v2 by design, is not 무늬 빠짐; the same line off the middle is."""
    seam = '<path d="M99.4 120H100.6V200H99.4Z" fill="#203060"/>'
    assert oc.pattern_lost(BODY + seam, BODY, seam_x=100.0) == []
    assert [f["kind"] for f in oc.pattern_lost(BODY + seam.replace("99.4", "79.4").replace("100.6", "80.6"), BODY,
                                                seam_x=100.0)] == ["무늬 빠짐"]


SKIN = "#F39F8D"


def test_the_body_skin_showing_as_a_sliver_past_the_cloth_is_found():
    """피부 비침: the body's skin under a top (page.html bodySkin) seen as a hairline or sliver past the cloth's edge is
    found; skin shown wide (a crop top's belly), a sliver beside the arm's skin (one skin with it) and the neck's are not."""
    def drawn(skin, cloth, arm=""):
        return f'<g data-skin="body">{skin}</g>{arm}<path d="{cloth}" fill="#9A9FA4"/>'
    cloth = "M80 140H120V190H80Z"
    sliver = f'<path d="M78.8 150H80V170H78.8Z" fill="{SKIN}"/>'  # (1.2 wide, 20 long, by the cloth's left side)
    found = oc.skin_show(drawn(sliver, cloth))
    assert [f["kind"] for f in found] == ["피부 비침"] and abs(found[0]["at"][0] - 79.4) < 0.3 and found[0]["length"] >= 19, found
    belly = f'<path d="M80 180H120V200H80Z" fill="{SKIN}"/>'  # (20 high below the cloth's hem: shown wide)
    assert oc.skin_show(drawn(belly, "M80 140H120V180H80Z")) == []
    arm = f'<path d="M70 150H78.8V170H70Z" fill="#F39F8E"/>'  # (the arm's skin next to the sliver)
    assert oc.skin_show(drawn(sliver, cloth, arm)) == []
    neck = f'<path d="M99 128H101V140H99Z" fill="{SKIN}"/>'  # (a thin skin above the cloth, round the neck)
    assert oc.skin_show(drawn(neck, cloth)) == []
    assert oc.skin_show(f'<path d="{cloth}" fill="#9A9FA4"/>') == []  # (no skin drawn)


def test_a_slit_through_a_bare_leg_is_found():
    """맨다리 틈: a thin notch into a skin leg (its thigh and calf apart at the knee's edge) is found; one in the
    trousers' paint, a wide one and a leg whole are not."""
    thigh, calf = "M90 180H100V200H90Z", "M90 200.6H100V220H90Z"
    leg = lambda paint, d2=calf: f'<path d="{thigh}" fill="{paint}"/><path d="{d2}" fill="{paint}"/><path d="M93 199H100V202H93Z" fill="{paint}"/>'
    found = oc.leg_slits(leg(SKIN))  # (a slit 0.6 wide from the left edge, 3 long)
    assert [f["kind"] for f in found] == ["맨다리 틈"] and abs(found[0]["at"][0] - 91.5) < 0.6 and found[0]["length"] >= 2.5, found
    assert oc.leg_slits(leg("#333333")) == []
    assert oc.leg_slits(leg(SKIN, "M90 203H100V220H90Z").replace("M93 199H100V202H93Z", "M95 199H100V204H95Z")) == []  # (3 wide)
    assert oc.leg_slits(f'<path d="M90 180H100V220H90Z" fill="{SKIN}"/>') == []


def test_the_torso_edge_filter_drawn_here_is_the_filter_resvg_draws():
    """page.html behindLine's filter (the torso grown less itself, black 15%) as flat_edge draws it with OpenCV: as
    resvg draws the filter itself (that took minutes a pose at the check's 40×), a line only round the torso."""
    import cv2
    import resvg_py
    filt = ('<defs><filter id="v2-edge-1-dx" filterUnits="userSpaceOnUse" primitiveUnits="userSpaceOnUse" x="0" y="0" '
            'width="40" height="40"><feMorphology in="SourceAlpha" operator="dilate" radius="0.5" result="grown"/>'
            '<feComposite in="grown" in2="SourceAlpha" operator="out" result="ring"/><feFlood flood-color="#000" '
            'flood-opacity="0.15"/><feComposite in2="ring" operator="in"/></filter></defs>')
    torso = '<g id="v2-body-dx"><path d="M12 8H28V32H12Z" fill="#9A9FA4"/><path d="M14 20H26" fill="#000" fill-opacity="0.15"/></g>'
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="320" viewBox="0 0 40 40">{filt}'
           f'<rect x="0" y="0" width="40" height="40" fill="#fff"/><use href="#v2-body-dx" filter="url(#v2-edge-1-dx)"/>{torso}</svg>')
    here = cv2.imdecode(np.frombuffer(oc.svg_png(svg), np.uint8), cv2.IMREAD_UNCHANGED).astype(int)
    there = cv2.imdecode(np.frombuffer(bytes(resvg_py.svg_to_bytes(svg_string=svg)), np.uint8), cv2.IMREAD_UNCHANGED).astype(int)
    assert "<filter" not in oc.flat_edge(svg)
    off = (np.abs(here - there).max(axis=2) > 24).astype(np.uint8)
    assert off.sum() < 400  # (resvg grows a pixel more to the right and down: its rounding)
    assert cv2.erode(off, np.ones((2, 2), np.uint8)).sum() == 0  # a pixel off along the line's edge at most
    ring = here[..., 0] < 250  # (the line: 15% black on white, 217)
    ring[8 * 8:32 * 8, 12 * 8:28 * 8] = False
    assert ring.any() and ring[:8 * 6, :].sum() == 0  # round the torso only: none farther than its 0.5 off


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
@pytest.mark.parametrize("item,down", [("top/top015", 2), ("top/top010", 0), ("top/top005", 0)])
def test_the_drawings_armpit_line_shows_with_the_arms_down_only(item, down):
    """page.html creased: over both sleeves hanging, none with the arms out; on a sleeve of the body's colour under it the torso's
    edge line in its place (behindLine, from the line's top); and no gap of the outfit's to the check."""
    poses = oc.poses_of(oc.DEFAULT_PAGE, item)
    lines = {p: f["drawn"].count('data-v2="crease"') for p, f in poses.items()}
    assert (lines["대기"], lines["베이직"], lines["뒷짐"]) == (down, 0, down)
    assert lines["팔짱"] == 2  # (an arm in front: the line itself)
    if not down:
        assert "v2-behind-half-" in poses["대기"]["drawn"] and "v2-behind-half-" in poses["뒷짐"]["drawn"]
    for pose in ("대기", "뒷짐"):
        box = oc.bbox(poses[pose]["alone"])
        got = oc.check(oc.render(poses[pose]["visible"], box, oc.SCALE), oc.render(poses[pose]["alone"], box, oc.SCALE), box, oc.SCALE)
        assert "틈" not in kinds(got), got["found"]


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
@pytest.mark.parametrize("item", ["bottom/bottom001", "bottom/bottom022"])
def test_shorts_hem_stays_on_the_leg_lifted_out(item):
    """page.html hipFill and pelvisMove: the hem's outer corner lies on the bent leg, not off it turned up (동작02)."""
    pose, box = oc.poses_of(oc.DEFAULT_PAGE, item)["동작02"], (90, 172, 50, 38)
    cloth = oc.render(pose["alone"], box, 10)
    skin = (np.abs(oc.render_color(pose["drawn"], box, 10).astype(int)[..., ::-1] - (0xF3, 0x9F, 0x8D)).max(axis=2) < 12)
    ys, xs = np.nonzero(cloth > 128)
    corner = xs.argmax()  # the cloth's outermost point: its hem's corner
    sy, sx = np.nonzero(skin)
    assert np.hypot(sx - xs[corner], sy - ys[corner]).min() < 10  # within 1px of the skin (it stood 4px off)


def drawn(item, pose, box, *colours):
    """The pose as drawn, 10 pixels a px, and where it is each of the colours (r, g, b)."""
    img = oc.render_color(oc.poses_of(oc.DEFAULT_PAGE, item)[pose]["drawn"], box, 10).astype(int)[..., ::-1]
    return [np.abs(img - c).max(axis=2) < 12 for c in colours]


def runs(row):
    return np.flatnonzero(np.diff(np.concatenate([[0], row.astype(int), [0]])) == 1)


def test_stripes_down_the_standing_leg_do_not_step_by_the_crotch():
    """page.html stripeMove: with the other knee lifted (동작01) they stepped 0.8px where the thigh's inside began."""
    yellow, = drawn("bottom/bottom024", "동작01", (75, 181, 26, 16), (0xFF, 0xE7, 0x35))
    starts = [runs(r) for r in yellow]
    assert max(np.abs(a - b).max() for a, b in zip(starts, starts[1:]) if len(a) == len(b) and len(a)) <= 3


def test_no_line_of_the_base_across_a_see_through_stripe_at_the_knee():
    """page.html v2Thigh: the thigh's base lay 0.5px over the calf's pattern."""
    import cv2
    dark, = drawn("bottom/bottom026", "동작03", (60, 175, 90, 70), (0xAD, 0x50, 0xE8))
    area = cv2.connectedComponentsWithStats(dark.astype(np.uint8))[2][1:, cv2.CC_STAT_AREA] / 100
    assert not [a for a in area if 1 < a < 15]  # px2: a stripe's gap is 60 and more, the line was 9


def test_a_band_across_the_hips_goes_on_over_the_crotch():
    """page.html stripeMove's band: with the legs apart (동작04) the cloth under it shows all along the crotch."""
    cream, blue = drawn("bottom/bottom018", "동작04", (90, 185, 20, 30), (0xF5, 0xF1, 0xE2), (0x6C, 0xAA, 0xF0))
    middle = np.flatnonzero((cream | blue)[:, 100])
    assert blue[middle[-1] - 4, 100] and cream[:, 100].any()


def test_stripes_fill_the_cloth_opened_between_the_legs():
    """page.html goreOf: bottom033's middle was bare with the legs apart (동작04)."""
    white, blue = drawn("bottom/bottom033", "동작04", (94, 185, 12, 30), (255, 255, 255), (0x6C, 0xAA, 0xF0))
    low = np.flatnonzero(blue[:, 60])[-1]
    assert np.diff(runs(white[low - 10])).max() < 40  # 10 a px: the stripes 2.6px apart, the bare middle 7px


def test_a_lifted_knees_pocket_line_is_not_on_the_bare_leg():
    """page.html v2Thigh: laid apart from its base, bottom008's pocket line lay over the skin (동작01)."""
    over, = drawn("bottom/bottom008", "동작01", (90, 160, 40, 60), tuple(round(c * 0.85) for c in (0xF3, 0x9F, 0x8D)))
    assert over.sum() < 100  # (the skin's soft edges: 21; the line: 1303)


def left_edge(item, pose):
    """The leftmost x of the outfit alone at a row y of the pose."""
    alone = oc.render(oc.poses_of(oc.DEFAULT_PAGE, item)[pose]["alone"], (40, 160, 120, 90), 10) > 128
    return lambda y: np.flatnonzero(alone[round((y - 160) * 10)])[0] / 10 + 40


def test_trousers_outer_line_has_no_hollow_under_the_waist():
    """page.html hipFill: bottom002's side from the waist to the knee, the standing leg of 동작02 too, does not go in."""
    x = left_edge("bottom/bottom002", "동작02")
    hollow = max(x(y) - np.interp(y, [184, 206], [x(184), x(206)]) for y in range(185, 206))
    assert hollow < 0.25  # px (0.07; filled 70% and not smoothed 0.48)


def test_both_knees_bent_out_turn_at_a_corner():
    """page.html pelvisMove's corner: in 동작04 the shin goes straight down from the knee, as the sample's."""
    x = left_edge("bottom/bottom002", "동작04")
    assert 2 < x(208) - x(224) < 4  # px (2.8; bent round an arc 6.5, turned whole 1.5: too sharp)


@pytest.mark.parametrize("item", ["bottom/bottom002", "bottom/bottom024", "bottom/bottom033"])
def test_a_folded_knee_leaves_no_thorns_between_the_thigh_and_the_calf(item):
    """page.html pelvisMove's over: sitting cross-legged the thigh and the calf meet in one clean corner, no slits, no holes."""
    import cv2
    bare = (oc.render(oc.poses_of(oc.DEFAULT_PAGE, item)["양반다리"]["alone"], (70, 205, 60, 18), 10) <= 128).astype(np.uint8)
    thin = bare - cv2.morphologyEx(bare, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    assert thin[50:].sum() / 100 < 1  # px2 thinner than 0.9px (0.5; pressed to one point 2.6)


@pytest.mark.parametrize("item", ["bottom/bottom013", "bottom/bottom016"])
def test_a_folded_bare_leg_has_no_slit_by_the_shorts_hem(item):
    """page.html pelvisMove's met: the skin of the thigh and of the calf meet in one corner (양반다리)."""
    import cv2
    bare = drawn(item, "양반다리", (78, 209, 44, 12), (0x61, 0x61, 0x61))[0].astype(np.uint8)
    thin = bare - cv2.morphologyEx(bare, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    assert bare.any() and thin.sum() / 100 < 1.7  # px2 thinner than 0.9px (1.1 and 1.3; with the slit 2.1 and 2.5)


def test_a_folded_knees_stripes_run_on_round_it():
    """page.html pelvisMove's met: bottom033's white lines were broken off by the inside of the knee (양반다리)."""
    import cv2
    white, = drawn("bottom/bottom033", "양반다리", (74, 210, 14, 12), (255, 255, 255))
    area = cv2.connectedComponentsWithStats(white.astype(np.uint8))[2][1:, cv2.CC_STAT_AREA] / 100
    assert len(area[area > 0.05]) == 8  # (9 with one broken off)


def test_a_hem_by_a_folded_knee_runs_on_from_the_thighs_inside():
    """page.html hipFill: bottom008's inside went up and down between the thigh and its hem's corner (양반다리)."""
    cloth = oc.render(oc.poses_of(oc.DEFAULT_PAGE, "bottom/bottom008")["양반다리"]["alone"], (86, 205, 8, 14), 10) > 128
    low = np.array([np.flatnonzero(c)[-1] for c in cloth.T]) / 10
    assert (low - np.minimum.accumulate(low)).max() < 0.4  # px it comes down again, on its way up to the middle (0.8)
