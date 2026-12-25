"""The parts v2 converters (tools/pose_rig_lab/parts_v2.py, parts_v2_legs.py) on outfits they once drew wrong, read off
the pieces they make (no page): each a rule the fix keeps, checked on the outfit it was found on.

- a bottom's pelvis round (BRIEF) shows what its thighs show under it: the pelvis's stripes were carried down over the
  legs', a U across the crotch (bottom018, 033), and a see-through check laid twice there (bottom025, 013);
- the hips' sides show the pelvis's pattern down to the crotch (bottom033's stripes, a line of a leg's region);
- what is drawn under a leg's base is its base's layer, under it (bottom013's lace below its hem);
- a sleeve's colour over its base covers it across the forearm (top013: the base's fill showed past it, a pink tab);
- the torso is the shirt's whole body, its region below the waist too (top015: its side read off the shirt under it).
"""
import math
import sys
from pathlib import Path

import numpy as np
import pathops
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "pose_rig_lab"), str(ROOT / "pipeline")]
import parts_v2 as pv  # noqa: E402
import parts_v2_legs as pl  # noqa: E402
import splitting  # noqa: E402
from catalog_model import Catalog  # noqa: E402

U = pathops.PathOp.UNION


@pytest.fixture(scope="module")
def made():
    cat = pv.WithSetups()  # (a setup's own v2 drawing: with the plain catalog it has no pieces, and a check on it passed empty)
    head_box = pv.catalog_rig.reference_head_box(cat)
    lab = pl.lab_legs()
    cache = {}

    def get(key):
        if key not in cache:
            slot, name = key.split("/")
            cache[key] = pl.convert(cat, head_box, slot, name, lab) if slot == "bottom" else pv.convert(cat, head_box, slot, name)
        return cache[key]
    return get


def shape(d):
    return splitting._to_pathops(d, None, (0, 0))


def union(pieces):
    out = pathops.Path()
    for p in pieces:
        out = pv.op(out, shape(p["d"]), U)
    return out


def colour_at(item, bone, x, y, shapes):
    """The colour a bone's pieces paint at (x, y) as the page lays them (its base first, then its pattern), over
    white; None where none paints."""
    ps = [p for p in item["pieces"] if p["bone"] == bone and not p.get("near") and not p.get("seam")]
    c, hit = np.array([255.0, 255.0, 255.0]), False
    for p in [p for p in ps if p.get("base")] + [p for p in ps if not p.get("base")]:
        if shapes[id(p)].contains((x, y)):
            f = {"white": "#ffffff", "black": "#000000"}.get(p.get("fill", "#000"), p.get("fill", "#000"))
            a = float(p.get("fill-opacity", 1)) * float(p.get("opacity", 1))
            c = np.array([int(f[k:k + 2], 16) for k in (1, 3, 5)], float) * a + c * (1 - a)
            hit = True
    return c if hit else None


@pytest.mark.parametrize("mode", [None, "half", "orig"])
def test_the_bare_leg_goes_into_the_shoe(mode):
    """The skin legs end within the lab's shoes' tops: the right one stood 0.45 out past its shoe, a corner of skin."""
    cat, lab = Catalog(), pl.lab_legs()
    legs = pl.convert(cat, pv.catalog_rig.reference_head_box(cat), "base", "-", lab, mode)
    for sd in "LR":
        x0, x1 = pl.row(union([p for p in legs["pieces"] if p["bone"] == "calf" + sd and not p.get("seam") and not p.get("near")]), lab[sd]["shoe"])
        a, b = lab[sd]["mouth"]
        assert a <= x0 and x1 <= b, (sd, x0, x1, a, b)


@pytest.mark.parametrize("item", ["bottom/bottom018", "bottom/bottom033", "bottom/bottom025", "bottom/bottom013"])
def test_the_pelvis_round_shows_what_the_thighs_show_under_it(made, item):
    b = made(item)
    shapes = {id(p): shape(p["d"]) for p in b["pieces"]}
    yc, line = b["crotch"], b["brief"]
    cx = (line[0][0] + line[-1][0]) / 2
    bad, n = [], 0
    for x in np.arange(cx - 9, cx + 9, 0.25):
        if abs(x - cx) < 1.2:  # (the legs apart there)
            continue
        y_line = np.interp(x, [q[0] for q in line], [q[1] for q in line])
        for y in np.arange(yc - 3 + 0.07, y_line - 0.2, 0.2):  # (off the pieces' edges, on rows of their own)
            a = colour_at(b, "pelvis", x, y, shapes)
            t = colour_at(b, "thigh" + ("L" if x < cx else "R"), x, y, shapes)
            if a is None or t is None:
                continue
            n += 1
            if np.abs(a - t).max() > 8:
                bad.append((round(float(x), 2), round(float(y), 2)))
    assert n > 200 and not bad, (n, bad[:10])


def test_the_hips_sides_show_the_pelvis_pattern_down_to_the_crotch(made):
    b = made("bottom/bottom033")
    yc, line = b["crotch"], b["brief"]
    band = splitting._polygon([(line[0][0] - 6, yc - 3), (line[0][0], yc - 3), (line[0][0], yc - 0.3), (line[0][0] - 6, yc - 0.3)])
    white = union([p for p in b["pieces"] if p["bone"] == "thighL" and p.get("fill") == "white"])
    base = union([p for p in b["pieces"] if p["bone"] == "thighL" and p.get("base")])
    shown = abs(pv.op(base, band, pathops.PathOp.INTERSECTION).area)
    assert shown > 1 and abs(pv.op(white, band, pathops.PathOp.INTERSECTION).area) > 0.15 * shown


def test_what_is_drawn_under_a_legs_base_stays_under_it_showing_below_the_hem(made):
    b = made("bottom/bottom013")
    for sd in "LR":
        lace = [p for p in b["pieces"] if p["bone"] == "thigh" + sd and p.get("fill") == "#F9F2ED"]
        base = [p for p in b["pieces"] if p["bone"] == "thigh" + sd and p.get("base") and not p.get("under") and not p.get("ext")]
        assert lace and all(p.get("base") and p.get("under") for p in lace), lace
        k = b["pieces"].index
        assert all(k(p) < k(base[0]) for p in lace)  # (drawn first: under it)
        assert union(lace).bounds[3] > union(base).bounds[3] + 0.5  # (its scallops below the hem)


def test_a_sleeves_colour_over_its_base_covers_it_across_the_forearm(made):
    t = made("top/top013")
    for bone, cover in (("foreL", "Subtract_3"), ("foreR", "Subtract_4")):
        base = union([p for p in t["pieces"] if p["bone"] == bone and p.get("base")])
        over = union([p for p in t["pieces"] if p["bone"] == bone and p.get("data-color") == cover])
        assert over.bounds[0] <= base.bounds[0] + 0.05 and over.bounds[2] >= base.bounds[2] - 0.05, (bone, base.bounds, over.bounds)


def test_the_torso_is_the_shirts_whole_body_its_side_straight(made):
    t = made("top/top015")
    tee = union([p for p in t["pieces"] if p["bone"] == "torso" and p.get("data-color") == "Subtract_2"])
    rows = [(y, pv.row_xs(tee, y)) for y in np.arange(150, 186, 0.5)]
    xs = np.array([[y, r[r < 100].min()] for y, r in rows if len(r[r < 100])])
    fit = np.polyfit(xs[:, 0], xs[:, 1], 1)
    assert np.abs(xs[:, 1] - np.polyval(fit, xs[:, 0])).max() < 0.05  # (stepped out 0.5 under the sleeve's hem)


@pytest.mark.parametrize("item", ["bottom/bottom025", "bottom/bottom026", "bottom/bottom008"])
def test_a_see_through_pattern_is_not_hidden_under_the_calfs_base_at_the_knee(made, item):
    """The calf is drawn after its thigh, its base reaching over the thigh's (KNEE_OVER): what of the thigh's
    see-through pattern it hides there, the calf's half of the same paint lays again (else a band of the base across
    the knee: bottom025's checks, 026's stripes, 008's pocket line)."""
    b = made(item)
    paint = lambda p: tuple(p.get(k) for k in ("fill", "fill-opacity", "opacity"))  # noqa: E731
    for sd in "LR":
        calf_base = union([p for p in b["pieces"] if p["bone"] == "calf" + sd and p.get("base") and not p.get("under")])
        see = [p for p in b["pieces"] if p["bone"] == "thigh" + sd and not p.get("base") and not p.get("seam")
               and (p.get("fill-opacity") or p.get("opacity"))]
        assert see
        for kind in {paint(p) for p in see}:
            hidden = pv.op(union([p for p in see if paint(p) == kind]), calf_base, pathops.PathOp.INTERSECTION)
            calf = union([p for p in b["pieces"] if p["bone"] == "calf" + sd and not p.get("base") and paint(p) == kind])
            left = abs(pv.op(hidden, calf, pathops.PathOp.DIFFERENCE).area)
            assert left < 0.01, (sd, kind, left)


def test_a_small_motif_keeps_its_shape_on_the_widened_cloth(made):
    """bottom021's dots (each a drawn piece, whole, inside the skirt) stay round, not ovals 1.5 times wider than high
    as the skirt widens; the half dots on its edges go on with the edge."""
    b = made("bottom/bottom021")
    skirt = union([p for p in b["pieces"] if p.get("fill") != "white"])
    dots = [shape(p["d"]).bounds for p in b["pieces"] if p.get("fill") == "white"]
    box = lambda d: splitting._polygon([(d[0] - 0.3, d[1] - 0.3), (d[2] + 0.3, d[1] - 0.3), (d[2] + 0.3, d[3] + 0.3), (d[0] - 0.3, d[3] + 0.3)])  # noqa: E731
    inner = [d for d in dots if abs(pv.op(box(d), skirt, pathops.PathOp.DIFFERENCE).area) < 1e-3]
    assert len(inner) >= 9, dots
    assert all(abs((d[2] - d[0]) / (d[3] - d[1]) - 1) < 0.08 for d in inner), inner


def test_the_pelvis_widening_runs_on_under_the_crotch_as_steep_as_it_ends():
    """pelvis_warp's widening goes on under the crotch as steep as it ends there (the legs ease in from it: blended):
    held at its end, a stripe over the crotch turned there in a corner, the more the further out (bottom033, 034).
    A skirt's is held (it widens the skirt down to its hem)."""
    mp = {"yc": 10.0, "S": 1.5, "sy": 1.0, "g1": 0.0}
    sides = {"L": (-5.0, 0.2), "R": (5.0, -0.2)}
    on = pl.pelvis_warp({"L": mp, "R": mp}, 0.0, 0.0, 0.0, sides, on=True)
    held = pl.pelvis_warp({"L": mp, "R": mp}, 0.0, 0.0, 0.0, sides)
    e = 1e-3
    for x in (-4.0, -2.0, 3.0):
        up = (on((x, 10.0))[0] - on((x, 10.0 - e))[0]) / e
        assert abs((on((x, 10.0 + e))[0] - on((x, 10.0))[0]) / e - up) < 1e-2, x
        assert abs(held((x, 10.0 + e))[0] - held((x, 10.0))[0]) < 1e-9  # (a skirt's, held at S)
        assert abs(on((x, 10.0))[0] - held((x, 10.0))[0]) < 1e-9


def test_a_legs_inside_is_read_on_down_under_the_crotch(made):
    """The rows the page lays a pattern by keep each leg's inside under the crotch (bottom029: pathops lost the
    thigh's base in its union with the extension up under the pelvis, and the orange hem band slanted across the leg)."""
    b = made("bottom/bottom029")
    for sd in "LR":
        below = [r for r in b["stripeRows"][sd] if r[0] > b["crotch"] + 0.25]
        assert below and all(r[1] is not None for r in below), (sd, below[:3])


def test_a_check_line_down_the_middle_of_a_skirt_is_kept_whole(made):
    """bottom028's yellow check line down the middle is not the line between two legs: it is a skirt (item_types.json),
    all of it on the pelvis, the line in one."""
    b = made("bottom/bottom028")
    assert b.get("skirt") and {p["bone"] for p in b["pieces"]} == {"pelvis"}
    checks = [shape(p["d"]) for p in b["pieces"] if p.get("fill") == "#FFE735"]
    assert any(q.contains((pl.lab_legs()["cx"], 185.0)) for q in checks) and not any(p.get("side") for p in b["pieces"])


def test_bottom006_ends_in_the_hem_the_designer_drew(made):
    """bottom006's calf from a little under the knee is the lab's own trousers' (the designer's drawing of it), and the
    shoe shows from its hem's arch: as converted, its slanted hem stood off every shoe."""
    b, lab = made("bottom/bottom006"), pl.lab_legs()
    for sd in "LR":
        calf = next(pv.splitting._to_pathops(p["d"], None, (0, 0)) for p in b["pieces"] if p["bone"] == "calf" + sd and p.get("base"))
        for y in (223.0, 226.0, 229.0):
            assert pl.row(calf, y) == pytest.approx(pl.row(lab[sd]["calf"], y), abs=0.05), (sd, y)
        assert 226.5 < b["hem"][sd] + pl.SKIN_UNDER < 227.4 and b["noSkin"], b["hem"]


BOTTOMS = [f"bottom/bottom{i:03d}" for i in range(1, 35) if i != 12]
TOPS = [f"top/top{i:03d}" for i in range(1, 35)]


def _doubled(pieces):
    """Each see-through paint's area laid twice (two of its pieces over each other) as a share of its area."""
    out = {}
    for k in {p["paint"] for p in pieces}:
        ps = [p["shape"] for p in pieces if p["paint"] == k]
        whole, twice = pathops.Path(), pathops.Path()
        for q in ps:
            twice = pv.op(twice, pv.op(whole, q, pathops.PathOp.INTERSECTION), U)
            whole = pv.op(whole, q, U)
        out[k] = abs(twice.area) / max(abs(whole.area), 1e-9)
    return out


@pytest.mark.parametrize("item", BOTTOMS + TOPS)
def test_a_see_through_paint_is_not_laid_twice_more_than_drawn(made, item):
    """A see-through paint is laid twice (two pieces over each other: darker) no more than the drawing lays it twice
    (a plaid's crossings, drawn so): more, it showed a band or a square (bottom025's checks over the crotch, bottom028's
    middle line, top031's band by the armpit). Per bone, as the page draws each bone's pieces apart."""
    b = made(item)
    cat = Catalog()
    _, rig, _, owned = pv.catalog_rig.item_rig(cat, *item.split("/"), pv.catalog_rig.reference_head_box(cat))
    see = lambda paint: float(paint.get("fill-opacity", 1)) * float(paint.get("opacity", 1)) < 1  # noqa: E731
    key = lambda paint: (paint.get("fill"), paint.get("fill-opacity"), paint.get("opacity"))  # noqa: E731
    drawn = _doubled([{"paint": key(paint), "shape": pl.to_lab(s_)} for s_, paint, _, _ in pv.drawn_paths(rig, owned) if see(paint)])
    bad = {}
    for bone in {p["bone"] for p in b["pieces"]}:
        got = _doubled([{"paint": key(p), "shape": shape(p["d"])} for p in b["pieces"] if p["bone"] == bone
                        and not p.get("near") and not p.get("seam") and not p.get("frontLine") and not p.get("capPast") and see(p)])
        for k, v in got.items():
            if v > drawn.get(k, 0) + 0.02:
                bad[(bone, k)] = (round(v, 3), round(drawn.get(k, 0), 3))
    assert not bad, bad


def test_a_sleeves_check_is_not_copied_across_into_its_strip_to_the_shoulder(made):
    """top032's sleeve check carried into the strip up to the shoulder only as far as it meets the strip's edge (a line
    across the arm goes on): the whole check carried across in steps was a comb of copies of its lines by the armpit,
    the upper arm's blue a fifth more than the sleeve's as drawn (0.19 of the sleeve, drawn 0.14)."""
    t = made("top/top032")
    for bone in ("upperL", "upperR"):
        blue = union([p for p in t["pieces"] if p["bone"] == bone and p.get("fill") == "#4373F6"])
        cloth = union([p for p in t["pieces"] if p["bone"] == bone and p.get("fill") == "#444444"])
        assert abs(blue.area) / abs(cloth.area) < 0.165, (bone, abs(blue.area) / abs(cloth.area))


def test_a_checks_line_along_the_arm_is_not_copied_across_it(made):
    """top032's line along the arm, met at the end of the strip up to the shoulder, was carried across the arm: a short
    stray line on the right sleeve (0.2 thick; the check's own are 0.5)."""
    for p in made("top/top032")["pieces"]:
        if p["bone"] in ("upperL", "upperR") and p.get("fill") == "#4373F6":
            for c in shape(p["d"]).contours:
                x0, y0, x1, y1 = c.bounds
                assert not (x1 - x0 > 2 and y1 - y0 < 0.4), (p["bone"], c.bounds)


@pytest.mark.parametrize("item", ["top/top007", "top/top022", "top/top023", "top/top030", "top/setup030", "top/setup031", "top/setup032"])
def test_no_hems_corner_is_left_on_a_torsos_side(made, item):
    """A short sleeve's hem's corner left on the torso by the studio's cut: a step in the side with the arm raised
    (setup030~032: the drawing's own corner where the sleeve leaves the side)."""
    cloth = union([p for p in made(item)["pieces"] if p["bone"] == "torso" and not p.get("fill-opacity")])
    assert cloth.area
    row = lambda y: pv.op(cloth, splitting._polygon([(60, y - .02), (140, y - .02), (140, y + .02), (60, y + .02)]), pathops.PathOp.INTERSECTION).bounds  # noqa: E731
    for y in np.arange(158, 172, 0.1):
        (l0, _, r0, _), (l1, _, r1, _), (l2, _, r2, _) = row(y - 0.8), row(y), row(y + 0.8)
        assert (l0 + l2) / 2 - l1 < 0.15 and r1 - (r0 + r2) / 2 < 0.15, (item, round(y, 1))


@pytest.mark.parametrize("item", ["top/setup045", "top/setup049"])
def test_a_short_sleeves_trim_leaves_the_gloves(made, item):
    """The two gloves are drawn alike (the short sleeve's trim, run on down to the hand, cut the left one's inner side)."""
    left, right = (abs(union([p for p in made(item)["pieces"] if p["bone"] == "fore" + sd]).area) for sd in "LR")
    assert abs(left - right) / right < 0.01, (left, right)


@pytest.mark.parametrize("item", [f"top/setup{n:03d}" for n in range(19, 24)])
def test_an_overalls_gloves_cover_the_hand(made, item):
    """The gloves of setup019~023, as wide as drawn (10.5), let the hand's skin show along their outer edge."""
    for sd in "LR":
        glove = max((shape(p["d"]).bounds for p in made(item)["pieces"] if p["bone"] == "fore" + sd), key=lambda b: b[3])
        assert glove[2] - glove[0] > 11, (sd, glove)


def test_a_sleeveless_tops_edge_past_its_side_is_not_put_on_the_arm(made):
    """top029 (sleeveless): nothing on the arms (its edge past the side's line, a sliver, stood up off the shoulder
    turning with the arm); top026's sleeves, drawn on the torso, go with the arms still."""
    assert not [p for p in made("top/top029")["pieces"] if p["bone"] != "torso"]
    assert {p["bone"] for p in made("top/top026")["pieces"]} >= {"upperL", "upperR"}


def test_a_very_short_sleeve_covers_the_arm_across_down_to_its_hem(made):
    """top026's sleeve, drawn to the armpit only, covers the arm's inner half too (its corner stood up on an arm raised,
    the skin under it), its hem's ends told to the page; no other top's sleeve is taken for one."""
    it = made("top/top026")
    for sd, way in (("L", 1), ("R", -1)):
        out, inn = it["sleeveHem"][sd]["out"], it["sleeveHem"][sd]["in"]
        xs = [q[0] for p in it["pieces"] if p["bone"] == "upper" + sd for _, qs in splitting._to_pathops(p["d"], None, (0, 0)) for q in qs]
        assert (inn[0] - out[0]) * way > 1.9 * pv.lab_skin_half(), (sd, out, inn)
        assert abs((max(xs) if sd == "L" else min(xs)) - inn[0]) < 0.6, (sd, inn, min(xs), max(xs))
    assert not any("sleeveHem" in made(t) for t in ("top/top011", "top/top022", "top/top029"))


@pytest.mark.parametrize("item", ["top/top014", "top/top029"])
def test_a_side_widening_up_to_the_shoulder_stays_and_reaches_the_arms_top(made, item):
    """The torso wider at the shoulder than at the armpit, as drawn (dropped as slivers, the side ran straight), and
    raised onto the rig's arm (142.6 as drawn: it looked slipped down off the shoulder)."""
    body = pv.splitting._to_pathops(max((p["d"] for p in made(item)["pieces"] if p["bone"] == "torso" and p.get("fill") == "#77D75F"),
                                        key=len), None, (0, 0))
    wide = lambda y: np.ptp(pv.row_xs(body, y))
    assert wide(145.0) > wide(158.0) + 1.5, (wide(145.0), wide(158.0))
    assert 141.2 < body.bounds[1] < 141.8, body.bounds
    for sd, way in (("L", -1), ("R", 1)):  # (the armhole's line leaning out going up: the page runs the cloth on along it)
        f = made(item)["flare"][sd]
        assert f["corner"][1] < f["below"][1] and (f["corner"][0] - f["below"][0]) * way > 0 and f["paint"]["fill"] == "#77D75F", f


@pytest.mark.parametrize("item", TOPS)
def test_a_see_through_line_past_the_torso_is_not_left_on_it(made, item):
    """A see-through paint of the torso's lies over the torso's own cloth: a part of it past that cloth over an arm's
    (top018's line down the sleeve's inner edge) is left out. Left on the torso, the arm moved off, it was a grey
    line over the backdrop by the side. Not at the shoulder's top, where a collar's line ends on the shoulder carried
    with the arm (top006's) and stays whole with the collar."""
    t = made(item)
    see = lambda p: float(p.get("fill-opacity", 1)) * float(p.get("opacity", 1)) < 1  # noqa: E731
    cloth = union([p for p in t["pieces"] if p["bone"] == "torso" and not see(p)])
    arms = union([p for p in t["pieces"] if p["bone"] != "torso" and not see(p)])
    for p in t["pieces"]:
        if p["bone"] == "torso" and see(p) and not p.get("frontLine"):
            out = pv.op(pv.op(shape(p["d"]), cloth, pathops.PathOp.DIFFERENCE), arms, pathops.PathOp.INTERSECTION)
            side = sum(abs(c.area) for c in pv.contours_of(out) if c.bounds[3] > cloth.bounds[1] + 6)
            assert side < 0.2, (p.get("data-color"), side)


def test_sleeves_partly_under_the_body_are_measured_alike_and_carry_no_broken_line(made):
    """top018's sleeves, their inner edges hidden by the body, were measured narrower than the arm and off its way, the
    left worse: widened unlike, the hands off their middles. No bit of the body's lines on them either (the shoulder's
    slant is the body's: a seam), and no hollow between the shoulder's round and the sleeve."""
    t = made("top/top018")
    L, R = t["sleeves"]["L"], t["sleeves"]["R"]
    assert min(L["narrowest"], R["narrowest"]) >= pv.lab_skin_half() and abs(L["narrowest"] - R["narrowest"]) < 0.1
    assert abs(L["foreDir"] + R["foreDir"] - 180) < 0.5
    assert not [p for p in t["pieces"] if p["bone"] != "torso" and p.get("fill") == "black"]
    for sd, way in (("L", 1), ("R", -1)):
        up = union([p for p in t["pieces"] if p["bone"] == "upper" + sd])
        ys = np.arange(up.bounds[1] + 1, up.bounds[1] + 9, 0.5)
        xs = np.array([(min if sd == "L" else max)(q[0] for _, qs in pv.op(up, splitting._polygon(
            [(0, y - 0.02), (200, y - 0.02), (200, y + 0.02), (0, y + 0.02)]), pathops.PathOp.INTERSECTION) for q in qs) for y in ys]) * way
        assert np.diff(xs, 2).min() > -0.12, (sd, np.diff(xs, 2).min())  # (convex: no notch)
    # the body's own skin arm, a hair under the arm's width by the measure, keeps its round shoulder as it is
    cat = pv.Catalog()
    skin = pv.body_skin(cat, pv.catalog_rig.reference_head_box(cat))
    for p in skin["pieces"]:
        if p.get("part") == "shoulder":
            assert len(p["d"]) < 700, len(p["d"])  # (filled, its curves went to hundreds of short straight lines)


def test_an_off_shoulder_bands_top_is_one_straight_line_on_the_arms(made):
    """top017's band runs straight from sleeve to sleeve, off the shoulders: its part on each arm has nothing over the
    drawn line (the round shoulder other shirts are given stood over it in a lump) and no teeth at its inner end."""
    t = made("top/top017")
    top = lambda x: 150.996 + (149.038 - 150.996) * (x - 80.904) / (117.955 - 80.904)  # noqa: E731  (as drawn)
    for sd, inner in (("L", 92.6), ("R", 107.3)):
        ups = [p for p in t["pieces"] if p["bone"] == "upper" + sd]
        assert sorted(p["fill"] for p in ups if p.get("band")) == ["#87BFFF", "black"]  # (the band and the line under it)
        up = union([p for p in ups if p["fill"] != "black"])
        over = splitting._polygon([(60, 100), (140, 100), (140, top(140) - 0.05), (60, top(60) - 0.05)])
        assert abs(pv.op(up, over, pathops.PathOp.INTERSECTION).area) < 0.01, sd
        ends = []
        for y in np.arange(top(inner) + 1.2, 160, 0.5):
            row = pv.op(up, splitting._polygon([(0, y - 0.15), (200, y - 0.15), (200, y + 0.15), (0, y + 0.15)]), pathops.PathOp.INTERSECTION).bounds
            ends.append(row[2] if sd == "L" else -row[0])
        assert np.diff(ends).max() < 0.05 and np.diff(ends, 2).max() < 0.1, (sd, ends)  # (in one straight run, no tooth)


def test_a_bent_elbows_round_takes_the_colour_drawn_over_the_whole_sleeve(made):
    """The page rounds a bent elbow's outside in the sleeve's paint by the elbow: a colour drawn over all of the sleeve
    there (top013's cream over pink, top021's grey over dark), not the base's under it (a crescent of it). A sleeve of
    its base's colour alone, none (top001)."""
    assert made("top/top013")["sleeves"]["L"]["paint"]["fill"] == "#F9F2ED"
    assert made("top/top021")["sleeves"]["R"]["paint"]["fill"] == "#878E95"
    assert "paint" not in made("top/top001")["sleeves"]["L"]


def test_a_patterns_cap_past_the_elbow_reaches_back_over_its_own_half(made):
    """A pattern's cap past the elbow's cut starts a little back over its own half (CAP_OVER): met at the cut, the
    base under the pattern showed between them, a line across the elbow (top021)."""
    t = made("top/top021")
    deco = [p for p in t["pieces"] if p["bone"] == "upperL" and p.get("fill") == "#878E95"]
    plain = union([p for p in deco if not p.get("capPast")])
    cap = union([p for p in deco if p.get("capPast")])
    assert abs(pv.op(plain, cap, pathops.PathOp.INTERSECTION).area) > 0.5


def test_a_shoulders_round_stands_no_higher_than_the_shirt(made):
    """The round at the shoulder of a sleeve's base goes no higher than the shirt's highest point: an off-shoulder
    top's band had a bump on each shoulder over its straight top, at rest too (top017)."""
    t = made("top/top017")
    cat = Catalog()
    _, rig, _, owned = pv.catalog_rig.item_rig(cat, "top", "top017", pv.catalog_rig.reference_head_box(cat))
    top = pv.lab((0, min(s.bounds[1] for s, _, _, _ in pv.drawn_paths(rig, owned))))[1]
    for bone in ("upperL", "upperR"):
        assert union([p for p in t["pieces"] if p["bone"] == bone]).bounds[1] >= top - 0.05, bone


def test_the_bodys_skin_torso_and_shoulders_are_made_for_under_a_top():
    """The base body's skin torso and shoulders (kind "skin", base/body) for the page to lay under a v2 top: the lab's
    body has none, a crop or sleeveless top floated on the backdrop (top033, top019). Its torso down to BODY_WAIST,
    under the trousers' top."""
    cat = Catalog()
    b = pv.body_skin(cat, pv.catalog_rig.reference_head_box(cat))
    assert b["id"] == "base/body" and b["kind"] == "skin"
    bones = sorted(p["bone"] for p in b["pieces"])
    assert bones == ["torso", "upperL", "upperR"]
    torso = shape(next(p for p in b["pieces"] if p["bone"] == "torso")["d"])
    assert torso.bounds[3] <= pv.BODY_WAIST + 1e-3 and torso.bounds[1] < 145


def test_the_torsos_shape_is_its_cloth_not_a_see_through_line_past_its_side():
    """The torso's shape (its side, read for the notch under the armpit) is its cloth: top018's see-through line down
    the sleeve's inner edge, drawn on the torso past its side, put the side out there, and the notch was not filled
    (a step at the side under the armpit raised)."""
    cat = Catalog()
    _, rig, _, owned = pv.catalog_rig.item_rig(cat, "top", "top018", pv.catalog_rig.reference_head_box(cat))
    cloth = pv.torso_shape(rig, owned)
    lines = [s for s, paint, r, _ in pv.drawn_paths(rig, owned)
             if r == pv.TORSO and float(paint.get("fill-opacity", 1)) < 1]
    past = sum(abs(pv.op(s, cloth, pathops.PathOp.DIFFERENCE).area) for s in lines)
    assert past > 20  # the line lies past the cloth's side: the side is the cloth's, not the line's


def test_the_step_where_a_sweaters_long_crease_ends_is_found_on_its_side():
    """The side out along the sleeve down to the crease's end, then in at once (top035-037, not in this catalog); a
    side straight down has none."""
    ay = 100.0
    stepped = splitting._polygon([(20, 80), (80, 80), (84, 121), (82.5, 121.2), (83, 160), (20, 160)])
    got = pv.side_step(stepped, 50.0, 1, ay)
    assert got is not None and 121 < got < 124, got
    assert pv.side_step(stepped, 50.0, -1, ay) is None


@pytest.mark.parametrize("item", ["top/top010", "top/top016"])
def test_a_collar_out_to_the_shoulder_keeps_its_tips(made, item):
    """Its end past the shoulder's cut was taken off, the tip upright; whole, both reach as far from the middle."""
    xs = np.concatenate([pv.row_xs(shape(p["d"]), y) for p in made(item)["pieces"] if p["bone"] == "torso" and p["fill"] == "#F8F8F8"
                         for y in np.arange(142.9, 143.3, 0.1)])
    assert xs.min() < 90.65, (xs.min(), xs.max())


def test_a_line_drawn_along_a_sleeves_inner_edge_is_not_left_in_the_sleeve(made):
    """The armpit's line drawn in one path with the cuff's (top011: an L in the sleeve with the arm out) is left out, the
    cuff's line kept; a collar's crease on the slant is no such line (top002)."""
    for bone in ("upperL", "upperR"):
        b = union([p for p in made("top/top011")["pieces"] if p["bone"] == bone and p.get("data-color") == "Union"]).bounds
        assert b[2] - b[0] > 7 and b[3] - b[1] < 3, (bone, b)  # (it was 8.5 tall)
    L = pv.splitting._polygon([(300, 400), (301.4, 400), (301.4, 420), (330, 415), (330, 416.4), (301.4, 421.4), (301.4, 425), (300, 425)])
    b = pv.without_side_leg(L, 272.0).bounds
    assert b[3] - b[1] < 8 and b[2] > 329, b  # (the leg 25 tall gone, the cuff's line whole)
    crease = pv.splitting._polygon([(300, 400), (302, 400), (322, 412), (320, 412)])
    assert pv.without_side_leg(crease, 272.0) is crease


def test_a_raglans_shoulder_lies_over_the_sleeve_down_to_its_drawn_seam(made):
    """top013's pink shoulder meets its cream sleeve in a slanted seam: the sleeve's base is the cream (the pink under it
    showed as a hairline along its edges), the pink over it (seam), and the seam's ends are the drawing's, from the
    shoulder's outside in and down to the armpit. A sleeve with no such seam is left alone (top001)."""
    t = made("top/top013")
    for sd, way in (("L", 1), ("R", -1)):
        base = {p["bone"]: p["fill"] for p in t["pieces"] if p.get("base") and p["bone"].endswith(sd)}
        assert base == {"upper" + sd: "#F9F2ED", "fore" + sd: "#F9F2ED"}, base
        assert [p["fill"] for p in t["pieces"] if p.get("seam") and p["bone"] == "upper" + sd] == ["#FF6FD7"]
        out, pit = t["seams"][sd]["out"], t["seams"][sd]["pit"]
        slant = math.degrees(math.atan2((pit[0] - out[0]) * way, pit[1] - out[1]))
        assert 33 < slant < 39, (sd, slant)  # (from upright)
    assert "seams" not in made("top/top001")


def test_a_stripe_cut_with_the_shoulder_reaches_the_sleeves_edges(made):
    """top020's white stripe across the shoulder's cut: its piece there covers the sleeve's base from side to side over
    its own rows, down to the stripe's next piece. Short of the edge by the armpit, a raised arm showed a scrap of blue."""
    t = made("top/top020")
    for bone in ("upperL", "upperR"):
        ps = [p for p in t["pieces"] if p["bone"] == bone]
        base, stripe = next(p for p in ps if p.get("base")), next(p for p in ps if p.get("part") == "shoulder" and p["fill"] == "white")
        y0, y1 = union([stripe]).bounds[1], min(union([p]).bounds[1] for p in ps if p["fill"] == "white" and not p.get("part"))
        rows = pv.splitting._polygon([(0, y0), (200, y0), (200, y1), (0, y1)])
        bare = pv.op(pv.op(union([base]), rows, pathops.PathOp.INTERSECTION), union([stripe]), pathops.PathOp.DIFFERENCE)
        assert abs(bare.area) < 0.05, (bone, bare.area)


def test_a_side_line_down_to_the_hem_is_not_left_on_the_bodys_edge(made):
    """top034's side line runs on round the ribbed hem's corner: only the sleeve's edge there, it stood on the body's
    edge with the arms out. Its line ends over the corner, the body narrows to the rib with no step or spur past the hem.
    top016's turns in as the waistband's line, and stays."""
    t = made("top/top034")
    lines = [shape(p["d"]).bounds for p in t["pieces"] if p.get("outline")]
    assert len(lines) == 2 and all(183 < b[3] < 184.2 for b in lines), lines
    body = union([p for p in t["pieces"] if p["bone"] == "torso" and not p.get("outline")])
    assert body.bounds[3] < 187.7, body.bounds  # (a spur down to 187.95)
    rows = [pv.row_xs(body, y) for y in np.arange(183.0, 187.5, 0.1)]
    for side in (np.array([r.min() for r in rows]), -np.array([r.max() for r in rows])):
        assert 1 < side[-1] - side[0] < 1.4 and np.diff(side).min() > -0.03, side  # (in to the rib, never back out)
    assert max(shape(p["d"]).bounds[3] for p in made("top/top016")["pieces"] if p.get("outline")) > 182


@pytest.mark.parametrize("item", ["top005", "top010", "top011", "top015", "top022", "top024", "top025", "top027", "top030"])
def test_the_drawings_short_line_by_the_armpit_is_read_on_both_sides(made, item):
    """Where it is drawn, by the armpit, and nothing of it left among the torso's pieces (the page draws it, by the arm)."""
    got = made(f"top/{item}")
    assert sorted(got["creases"]) == ["L", "R"]
    for sd, ((xa, ya), (xb, yb)) in got["creases"].items():
        assert 88 < min(xa, xb) and max(xa, xb) < 112 and (xa < 100) == (sd == "L")
        assert 3 < yb - ya < 14 and 153 < ya < 162
        box = splitting._polygon([(min(xa, xb) - 0.3, ya), (max(xa, xb) + 0.3, ya), (max(xa, xb) + 0.3, yb), (min(xa, xb) - 0.3, yb)])
        for p in got["pieces"]:
            if p["bone"] == "torso" and p.get("fill-opacity"):
                assert splitting._empty(pv.op(shape(p["d"]), box, pathops.PathOp.INTERSECTION))


@pytest.mark.parametrize("item", ["top001", "top006", "top008", "top012", "top016", "top018", "top020", "top032", "top034"])
def test_a_top_with_no_such_line_or_a_long_side_line_gets_none(made, item):
    assert "creases" not in made(f"top/{item}")


def test_a_body_drawn_over_its_sleeves_keeps_its_own_outline(made):
    """top018's body is outlined by the slant from the shoulder and the side's line it runs down to, its sleeves behind:
    the cloth reaches that line's outer edge from the armpit to the hem (cut along the sleeve as the studio's, it stood
    in by up to 1.7), the line whole on it, and the slant a seam with its line for the page, met with the side's."""
    t = made("top/top018")
    see = lambda p: float(p.get("fill-opacity", 1)) < 1  # noqa: E731
    cloth = union([p for p in t["pieces"] if p["bone"] == "torso" and not see(p)])
    sides = [p for p in t["pieces"] if p["bone"] == "torso" and see(p) and (b := shape(p["d"]).bounds)[3] - b[1] > 25 and b[2] - b[0] < 3]
    assert len(sides) == 2
    assert abs(pv.op(union(sides), cloth, pathops.PathOp.DIFFERENCE).area) < 0.05  # (none of it over the backdrop)
    for y in (160, 168, 176, 181):
        xs, ln = pv.row_xs(cloth, y), pv.row_xs(union(sides), y)
        assert abs(xs.min() - ln.min()) < 0.03 and abs(xs.max() - ln.max()) < 0.03, (y, xs, ln)
    for sd, way in (("L", 1), ("R", -1)):
        out, pit, line = (t["seams"][sd][k] for k in ("out", "pit", "line"))
        slant = math.degrees(math.atan2((pit[0] - out[0]) * way, pit[1] - out[1]))
        assert 34 < slant < 39 and line["fill-opacity"] == "0.15", (sd, slant)  # (from upright)
        ln = pv.row_xs(union(sides), pit[1])
        assert min(abs(ln - pit[0])) < 0.3, (sd, pit, ln)
    assert "line" not in made("top/top013")["seams"]["L"]


def test_the_ribbed_hems_side_is_its_line(made):
    """top016: down its ribbed hem the body ends at the drawn side line's outer edge, both sides; as the studio cut it,
    it stood up to 0.4 past the line, a strip of cloth outside the outline."""
    ps = [p for p in made("top/top016")["pieces"] if p["bone"] == "torso"]
    lines, body = union([p for p in ps if p.get("outline")]), max((shape(p["d"]) for p in ps if "fill-opacity" not in p), key=lambda s: abs(s.area))
    for y in np.arange(176.5, 181.5, 0.5):
        a, b = pv.row_xs(body, y), pv.row_xs(lines, y)
        assert abs(a.min() - b.min()) < 0.05 and abs(a.max() - b.max()) < 0.05, (y, a.min() - b.min(), a.max() - b.max())
