"""The parts v2 converters (tools/pose_rig_lab/parts_v2.py, parts_v2_legs.py) on outfits they once drew wrong, read off
the pieces they make (no page): each a rule the fix keeps, checked on the outfit it was found on.

- a bottom's pelvis round (BRIEF) shows what its thighs show under it: the pelvis's stripes were carried down over the
  legs', a U across the crotch (bottom018, 033), and a see-through check laid twice there (bottom025, 013);
- the hips' sides show the pelvis's pattern down to the crotch (bottom033's stripes, a line of a leg's region);
- what is drawn under a leg's base is its base's layer, under it (bottom013's lace below its hem).
"""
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
    cat = Catalog()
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


def test_a_check_line_down_the_middle_is_kept_in_halves_laid_by_each_leg(made):
    """bottom028's yellow check line down the middle is not the seam (a dark line, left out): it is kept, in two over
    the crotch, each half laid by its own leg (side), so with the legs apart it parts with them, not a fan across."""
    b = made("bottom/bottom028")
    halves = {p.get("side") for p in b["pieces"] if p["bone"] == "pelvis" and p.get("fill") == "#FFE735"
              and shape(p["d"]).bounds[2] - shape(p["d"]).bounds[0] < 1.5}
    assert {"L", "R"} <= halves, halves


BOTTOMS = [f"bottom/bottom{i:03d}" for i in range(1, 35) if i != 12]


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


@pytest.mark.parametrize("item", BOTTOMS)
def test_a_see_through_paint_is_not_laid_twice_more_than_drawn(made, item):
    """A see-through paint is laid twice (two pieces over each other: darker) no more than the drawing lays it twice
    (a plaid's crossings, drawn so): more, it showed a band or a square (bottom025's checks over the crotch, bottom028's
    middle line). Per bone, as the page draws each bone's pieces apart."""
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
