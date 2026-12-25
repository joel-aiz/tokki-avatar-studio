"""Parts v2 from an outfit drawn for the studio (docs/parts-v2.md): the studio's own cut into regions (regions.py,
splitting.py: torso, arm L, arm R), each arm cut again at its elbow into an upper and a fore piece, and each piece
drawn on past its joints as a round cap half the sleeve wide (a bent elbow or a turned shoulder shows no gap).

The pieces stay where the studio draws them (in the lab's units: the studio canvas × 0.3665, as the studio face is
put on the lab), with the studio's arm joints, so the lab page lays each piece on its bone at its rest pose
(page.html: v2Pieces). Paint is kept as drawn, and a path the catalog recolors keeps its data-color.

    AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python tools/pose_rig_lab/parts_v2.py out.json top/top001 ...
"""
import dataclasses
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pathops

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline"))
import catalog_rig  # noqa: E402
import splitting  # noqa: E402
from catalog_model import Catalog, Layer  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
BOTTOMS_V2 = Path(__file__).parent / "bottoms_v2"
SETUPS_V2 = Path(__file__).parent / "setups_v2"
LAB = (0.3665, 0.1116, 0.0956)  # studio canvas -> lab: scale, x, y (the studio face's xform, studio_motions.py)
FAR = 400.0                      # canvas px: "off the arm" for the half planes cutting at the elbow
CIRCLE_K = 0.5522847  # a quarter circle's Bezier handles, × the radius
TORSO, ARM_L, ARM_R = "1", "2", "3"
SKIRT = "6"  # regions.SKIRT: an outfit's paint below the waist


def lab(p):
    return [round(float(p[0]) * LAB[0] + LAB[1], 3), round(float(p[1]) * LAB[0] + LAB[2], 3)]


def circle(c, r):
    """A round circle: four Bezier quarters. A 24-sided polygon stood for it, and an elbow bent past its cut showed
    the polygon's corners round it, 15° each (the outline check: 각진 곡선)."""
    k = r * CIRCLE_K
    x, y = float(c[0]), float(c[1])
    p = pathops.Path()
    p.moveTo(x + r, y)
    p.cubicTo(x + r, y + k, x + k, y + r, x, y + r)
    p.cubicTo(x - k, y + r, x - r, y + k, x - r, y)
    p.cubicTo(x - r, y - k, x - k, y - r, x, y - r)
    p.cubicTo(x + k, y - r, x + r, y - k, x + r, y)
    p.close()
    return p


def half_plane(point, axis, side):
    """The side (+1 toward the hand, -1 toward the shoulder) of the line through point across the axis."""
    n = np.array([-axis[1], axis[0]])
    a, b = point + n * FAR, point - n * FAR
    return splitting._polygon([a, b, b + axis * FAR * side, a + axis * FAR * side])


def op(a, b, kind):
    return pathops.op(a, b, kind)


def span_across(piece, point, axis):
    """(middle, half width) of the piece across the axis at point: its width where it is cut there."""
    n = np.array([-axis[1], axis[0]])
    band = op(piece, splitting._polygon([point + n * FAR + axis * 0.4, point - n * FAR + axis * 0.4,
                                         point - n * FAR - axis * 0.4, point + n * FAR - axis * 0.4]),
              pathops.PathOp.INTERSECTION)
    pts = np.array([q for _, qs in band for q in qs], float)
    if not len(pts):
        return None
    t = (pts - point) @ n
    return point + n * (t.max() + t.min()) / 2, (t.max() - t.min()) / 2


def torso_shape(rig, owned):
    """The item's torso pieces (region 1, and the shirt's paint below the waist: region 6) as one shape (canvas px).
    (A long tee's body is region 6 down from the waist (top015): read without it, the torso was the shirt worn under
    it, and its side's line and fills were that shirt's.)"""
    out = pathops.Path()
    for part in rig.parts:
        if part["name"] in owned and "~" not in part["name"]:
            for el in ET.parse(ROOT / part["svg"]).getroot().iter(f"{NS}path"):
                # (not a see-through paint: a line down the sleeve's inner edge drawn on the torso, past its side,
                # top018's, put the side out there and the notch under the armpit was not filled)
                see = float(el.get("fill-opacity") or 1) * float(el.get("opacity") or 1) < 1
                if el.get("data-region") in (TORSO, SKIRT) and el.get("fill") not in (None, "none") and not see:
                    sh = splitting._to_pathops(el.get("d"), el.get("fill-rule"), (0, 0))
                    if el.get("data-cut") != "line" and is_tip(sh):
                        # (nor a sleeve's stripe's tip the studio left on the torso, past its side: it put the side out
                        # there, and the side's line under the armpit was not read, top008. Left out of the pieces too)
                        continue
                    out = op(out, sh, pathops.PathOp.UNION)
    return out


def lab_skin_half():
    """Half the lab's skin forearm's width (lab px), as the page reads it (armAxis: across its two longest straight
    edges): the skin upper arm under a short sleeve is as wide, on the joints' line (skinUpper, v2Placed)."""
    root = ET.parse(Path(__file__).resolve().parent / "poses" / "베이직.svg").getroot()
    el = next(e for e in root.iter(f"{NS}path") if e.get("id") == "body")
    segs, prev = [], None
    for verb, pts in splitting._to_pathops(el.get("d"), None, (0, 0)):
        if verb == pathops.PathVerb.LINE and prev is not None:
            segs.append((np.array(prev, float), np.array(pts[0], float)))
        prev = pts[-1] if pts else prev
    a, b = sorted(segs, key=lambda q: -np.linalg.norm(q[1] - q[0]))[:2]
    u0, u1 = [(q[1] - q[0]) / np.linalg.norm(q[1] - q[0]) for q in (a, b)]
    u1 = u1 if u0 @ u1 > 0 else -u1
    d = (u0 + u1) / np.linalg.norm(u0 + u1)
    across = lambda q: -q[0] * d[1] + q[1] * d[0]  # noqa: E731
    return abs(across(a[0]) - across(b[0])) / 2


def paint_key(p):
    return (p.get("fill"), p.get("fill-opacity"), p.get("opacity"))


def body_piece(pieces):
    """The torso's largest opaque piece: its own face."""
    return max((p for p in pieces if p["bone"] == "torso" and not p.get("_line")), key=lambda p: abs(p["d"].area), default=None)


def is_tip(shape):
    """A piece this thin (area / height under TIP_THIN canvas px) and TIP_LONG times as long: a stripe's tip."""
    if splitting._empty(shape):
        return False
    b = shape.bounds
    thin = abs(shape.area) / max(b[3] - b[1], 1e-6)
    return thin < TIP_THIN and b[3] - b[1] > TIP_LONG * thin


COLLAR_DOWN = 3.0  # canvas px below the torso's top where the neck's sides are read
PIT_DOWN = 3.0     # canvas px below the armpit where the torso's side is read
SIDE_FIT = 25.0    # canvas px below the armpit of the second row read: the side's slope, carried up to the shoulder
FILL_OVER = 0.3    # canvas px the notch's fill reaches over the side it fills
KEEP_GAP = 1.0     # canvas px: a shoulder's cut leaning in stops this short of a piece drawn on the torso (shoulder_cuts)
KEEP_UP = 30.0     # canvas px over the armpit at least: such a cut turns straight up there (under the arm) or not at all
KEEP_SHARE = 0.3   # ... a piece under this share of the torso's largest (a collar, a line), not one that is the torso
SEAM_DEPTH = 1.5   # canvas px in from the side: the notch under the armpit filled within it (convert: side seams)
SEAM_FIT_FROM = 6.0  # canvas px under the armpit: the side's own line read from here down
SEAM_BLEND = 12.0  # canvas px under the armpit at least: the curve from the cut to the side's line this long
SEAM_BUMP = 1.0    # canvas px: a side off its line by more between the armpit and there is left as drawn
SIDE_INSET = 0.8   # canvas px: the side under the armpit this far inside its line below (the studio's cut along the
#                    sleeve, top011): set in; the line fitted below it carried up instead, the notch filled (side_fills)


SIDE_LINE_WIDE = 3.0   # canvas px: a see-through line on the torso no wider than this ...
SIDE_LINE_LONG = 8.0   # ... at least this long ...
SIDE_LINE_DOWN = 30.0  # ... from above the armpit down to no lower than this under it ...
BAND_ACROSS = 0.8   # a torso's paint across this much of its face's width ...
BAND_THIN = 0.3     # ... and no taller than this of its width: a stripe across the body
SIDE_FILL_PAD = 1.5  # canvas px past a band's top and bottom: the face's side read straight across (its notch by the
#                     band's corner showed past it, a step, top024's right)
SIDE_FILL_IN = 3.0  # canvas px in from the side: the face filled out to it under a band
SIDE_UP_ROWS = 20   # rows of the face's side below a band fitted, carried up across it
PAST_SIDE_STEP = 0.25  # canvas px: the torso's face's side read this often down from the armpit (paint past it cut)
SIDE_LINE_REACH = 0.6  # canvas px: a stripe ending this near such a line is carried on out to the side under it
SIDE_LINE_NEAR = 1.5   # ... its outer edge this near the torso's side: the sleeve's inner edge drawn on the body
LEG_STEP = 0.1        # canvas px: rows read down a side's line drawn in one path with others (body_lines) ...
LEG_WIDE = 0.4        # ... as wide as a line, this near
LEG_FILL = 12.0       # canvas px in from it: the cloth filled out to it (the studio cut the torso along the sleeve)
OUTLINE_NEAR = 1.5  # canvas px: a drawn line whose outer edge is this near the torso's side, row by row, outlines it
OUTLINE_MIN = 20.0  # canvas px: ... for this long at least (below the armpit)
OUTLINE_TOL = 0.6   # canvas px: the outline's straight part: rows within this of the line fitted to it
OUTLINE_END = 0.1   # canvas px: ... its last row this near it
OUTLINE_INSET = -0.3  # canvas px: the paint cut this far inside the outline's outer edge: past it as drawn (0.2-0.4px, top016).
#                     The line is 15% black: cut inside it, its outer half lay on the background and the edge showed no line
CORNER_STEP = 0.1   # canvas px: rows read down the outline's round corner
OUTLINE_STRIP = 3.0  # canvas px each way of an outline's edge: the part of it the page shows only over the arms
CREASE_FROM, CREASE_TO = 20.0, 40.0  # canvas px from the torso's middle: where armpit_creases looks
RAGLAN_LONG = 8.0     # canvas px down and in at least: a sleeve's seam on the slant, from the shoulder's outside to the armpit
RAGLAN_NEAR = 1.0     # canvas px: straight there (its middle this near the line between its ends)
RAGLAN_CUFF = 1.0     # canvas px: what the sleeve's colour leaves of its base (the cuff), no thinner than this
STRIPE_GAP = 5.0      # canvas px: a stripe at the shoulder this near the sleeve's edge goes on to it (stripe_shoulders)
LEG_SLANT = 0.3       # a side leg is this near upright (x for each y; without_side_leg)
LEG_PAST = 0.2        # canvas px past a side leg's width cut with it (without_side_leg)
LINE_HALF = 0.7      # canvas px: half the outfits' lines' width (1.36-1.4)
CORNER_IN = 6.0      # canvas px in from the outline's edge: its corner at the hem, painted under


def row_xs(shape, y):
    band = op(shape, splitting._polygon([(-FAR, y - 0.05), (FAR * 2, y - 0.05), (FAR * 2, y + 0.05), (-FAR, y + 0.05)]),
              pathops.PathOp.INTERSECTION)
    return np.array([q[0] for _, qs in band for q in qs], float)


def band_top(outline, joints):
    """(slope, height) of the top of a shirt drawn as one straight line from sleeve to sleeve, past both shoulder joints
    (an off-shoulder band, top017), else None."""
    x0, x1 = sorted(float(j[0]) for j in joints)
    xs = np.linspace(x0 - BAND_PAST / LAB[0], x1 + BAND_PAST / LAB[0], 25)
    ys = []
    for x in xs:
        col = op(outline, splitting._polygon([(x - 0.15, -FAR), (x + 0.15, -FAR), (x + 0.15, FAR * 2), (x - 0.15, FAR * 2)]), pathops.PathOp.INTERSECTION)
        if splitting._empty(col):
            return None
        ys.append(col.bounds[1])
    k = np.polyfit(xs, ys, 1)
    return k if np.abs(np.polyval(k, xs) - ys).max() * LAB[0] < 0.1 else None


def flat_points(shape):
    """A shape's outline as points, its curves in short steps."""
    out, cur = [], None
    for name, q in shape.segments:
        if name in ("moveTo", "lineTo"):
            out.append(tuple(q[0]))
        elif name == "qCurveTo":
            q = [np.array(z, float) for z in q]
            for i, c in enumerate(q[:-1]):
                e = q[-1] if i == len(q) - 2 else (c + q[i + 1]) / 2
                out += [tuple((1 - t) ** 2 * cur + 2 * t * (1 - t) * c + t * t * e) for t in np.linspace(0.1, 1, 10)]
                cur = e
        elif name == "curveTo":
            a, b, c, d = cur, *(np.array(z, float) for z in q)
            out += [tuple((1 - t) ** 3 * a + 3 * t * (1 - t) ** 2 * b + 3 * t * t * (1 - t) * c + t ** 3 * d) for t in np.linspace(0.1, 1, 10)]
        if q:
            cur = np.array(q[-1], float)
    return out


def convex(points):
    pts, hull = sorted({(float(x), float(y)) for x, y in points}), []
    for seq in (pts, pts[::-1]):
        side = []
        for q in seq:
            while len(side) > 1 and ((side[-1][0] - side[-2][0]) * (q[1] - side[-1][1])
                                     - (side[-1][1] - side[-2][1]) * (q[0] - side[-1][0])) <= 0:
                side.pop()
            side.append(q)
        hull += side[:-1]
    return splitting._polygon(hull)


def band_on_arm(cloths, hem, top, x_in, sd, strip):
    """An off-shoulder band's part on an arm, redrawn as one plain piece on its cloths (the sleeve's base, the
    shoulder's piece): its top the drawn straight line, down to its hem's line, its inner end one small round corner.
    The round shoulder other shirts are given stood over the line in a lump, its inner end in teeth (top017). It is the
    shoulder's piece; the sleeve's base keeps only the sleeve, its own width up under the band: the page lays the band
    with the torso while the arm hangs as drawn (page.html bandLaid)."""
    way, r = (1 if sd == "L" else -1), 1.0 / LAB[0]
    half = lambda k, up: splitting._polygon([(-FAR, k(-FAR)), (FAR * 2, k(FAR * 2)), (FAR * 2, up), (-FAR, up)])  # noqa: E731
    line = lambda x: float(np.polyval(top, x))  # noqa: E731
    xs = np.linspace(hem.bounds[0], hem.bounds[2], 9)[1:-1]
    ys = [op(hem, splitting._polygon([(x - 0.1, -FAR), (x + 0.1, -FAR), (x + 0.1, FAR * 2), (x - 0.1, FAR * 2)]), pathops.PathOp.INTERSECTION).bounds[1] for x in xs]
    low = np.polyfit(xs, ys, 1)
    base, shoulder = sorted(cloths, key=lambda p: not p.get("base"))
    band = op(op(cloths[0]["d"], cloths[1]["d"], pathops.PathOp.UNION), half(lambda x: float(np.polyval(low, x)), -FAR), pathops.PathOp.INTERSECTION)
    band = op(band, half(line, FAR * 2), pathops.PathOp.INTERSECTION)
    c = np.array([x_in - way * r, line(x_in - way * r) + r])
    pts = [q for q in flat_points(band) if (x_in - q[0]) * way > 0 or q[1] > c[1]]
    pts += [(c[0] + way * r * np.sin(t), c[1] - r * np.cos(t)) for t in np.linspace(0, np.pi / 2, 12)]
    shoulder["d"], shoulder["band"] = convex(pts), True
    over = half(lambda x: float(np.polyval(low, x)), -FAR)
    under = op(op(strip, over, pathops.PathOp.INTERSECTION), half(lambda x: line(x) + BAND_UNDER / LAB[0], FAR * 2), pathops.PathOp.INTERSECTION)
    base["d"] = op(op(base["d"], over, pathops.PathOp.DIFFERENCE), under, pathops.PathOp.UNION)


def shoulder_filled(shoulder, base, sd, y1):
    """The shoulder's piece with the hollow between its round and the sleeve's filled down to y1 (the outer side's convex
    hull): the two rounds met in a notch, a lump on the shoulder with the arm down (top018)."""
    way = 1 if sd == "L" else -1
    both = op(shoulder, base, pathops.PathOp.UNION)
    hull = []
    for y in np.arange(shoulder.bounds[1] + 0.1, y1, 0.25):
        xs = row_xs(both, float(y))
        if not len(xs):
            continue
        p = np.array([xs.min() if sd == "L" else xs.max(), y])
        turn = lambda u, v: (u[0] * v[1] - u[1] * v[0]) * way  # noqa: E731
        while len(hull) > 1 and turn(hull[-1] - hull[-2], p - hull[-1]) >= 0:
            hull.pop()
        hull.append(p)
    if len(hull) < 2:
        return shoulder
    inner = shoulder.bounds[2] if sd == "L" else shoulder.bounds[0]
    x_in = float(min(max(p[0] * way for p in hull) + 1.0, inner * way) * way)
    fill = splitting._polygon([tuple(map(float, p)) for p in hull] + [(x_in, float(hull[-1][1])), (x_in, float(hull[0][1]))])
    return op(shoulder, fill, pathops.PathOp.UNION)


def without_side_leg(line, torso_x):
    """A line on a sleeve less its leg along the sleeve's inner edge (the armpit's line and the cuff's drawn as one path,
    top011: the body's side with the arm down, an L in the sleeve with the arm out), the cuff's line's end round there."""
    x0, y0, x1, y1 = line.bounds
    left = (x0 + x1) / 2 < torso_x  # (the inner edge: this sleeve's right)
    if y1 - y0 < SIDE_LINE_LONG or x1 - x0 < SIDE_LINE_LONG:
        return line
    ys, xs = [], []
    for y in np.arange(y0 + 0.5, y1 - 0.5 + 1e-6, 0.5):
        row = row_xs(line, y)
        if len(row):
            ys.append(y)
            xs.append(row.max() if left else row.min())
    k = np.polyfit(ys, xs, 1) if len(ys) > 5 else None
    if k is None or abs(k[0]) > LEG_SLANT or np.abs(np.polyval(k, ys) - xs).max() > LINE_HALF:
        return line  # (no straight leg all down its inner end; a crease on the slant, top002's collar, is none)
    sg = -1 if left else 1  # (out along the sleeve from the leg)
    e0, e1 = (float(np.polyval(k, y)) for y in (y0 - 1, y1 + 1))
    w = 2 * LINE_HALF + LEG_PAST
    leg = splitting._polygon([(e0 - sg * 2, y0 - 1), (e0 + sg * w, y0 - 1), (e1 + sg * w, y1 + 1), (e1 - sg * 2, y1 + 1)])
    rest = op(line, leg, pathops.PathOp.DIFFERENCE)
    if splitting._empty(rest) or rest.bounds[2] - rest.bounds[0] < SIDE_LINE_LONG:
        return line
    at = rest.bounds[2] if left else rest.bounds[0]  # the cuff's line's cut end: round, as its other
    row = [q[1] for _, qs in op(rest, splitting._polygon([(at - 0.3, y0 - 1), (at + 0.3, y0 - 1), (at + 0.3, y1 + 1), (at - 0.3, y1 + 1)]),
                                pathops.PathOp.INTERSECTION) for q in qs]
    return op(rest, circle((at, (min(row) + max(row)) / 2), (max(row) - min(row)) / 2), pathops.PathOp.UNION)


def raglan_seam(cover, torso_x, armpit_y):
    """(outer end, armpit's end) of a sleeve's colour's slanted straight top edge, from its highest point in and down to
    its innermost over the armpit's row (top013's cream under the pink shoulder), or None."""
    pts = [np.array(q, float) for _, qs in cover for q in qs]
    out, pit = min(pts, key=lambda q: q[1]), min((q for q in pts if q[1] <= armpit_y), key=lambda q: abs(q[0] - torso_x), default=None)
    if pit is None:
        return None
    way = pit - out
    if way[1] < RAGLAN_LONG or abs(way[0]) < RAGLAN_LONG or way[0] * (torso_x - out[0]) < 0:
        return None
    n = np.array([-way[1], way[0]]) / np.linalg.norm(way)
    on = [not splitting._empty(op(cover, circle((out + pit) / 2 + n * k, 0.3), pathops.PathOp.INTERSECTION))
          for k in (-RAGLAN_NEAR, RAGLAN_NEAR)]
    return (out, pit) if on[0] != on[1] else None  # (the colour on one side of it only: it is its edge)


def lay_raglan(pieces, sd, drawn, torso_x, armpit_y):
    """A sleeve in a colour of its own over its base, met with the shoulder's in a slanted seam: the sleeve's base in that
    colour, and the shoulder's colour over it (flag seam: the page shows it from the seam in, rigSvg). Drawn the other
    way round, as the studio's, the colour stopped short of the seam (a step in it) and the base showed as a hairline
    all along the sleeve's edges and across the elbow. Returns the seam's ends in the lab's space, or None."""
    up, fore = "upper" + sd, "fore" + sd
    solid = lambda p: not p.get("_line") and float(p.get("fill-opacity", 1)) * float(p.get("opacity", 1)) >= 1  # noqa: E731
    base = {p["bone"]: p for p in pieces if p.get("base") and p["bone"] in (up, fore)}
    if len(base) < 2:
        return None
    look = lambda p: {k: p.get(k) for k in ("fill", "data-color")}  # noqa: E731
    for q in [p for p in pieces if p["bone"] == up and solid(p) and not p.get("base") and not p.get("part") and not p.get("capPast")]:
        if q["fill"] == base[up]["fill"]:
            continue
        cover = pathops.Path()
        for s_, paint_, _, _ in drawn:
            if look(paint_) == look(q):
                cover = op(cover, s_, pathops.PathOp.UNION)
        seam = raglan_seam(cover, torso_x, armpit_y)
        # (its caps past the elbow's cut stay: they cover the elbow bent far, skin showed there, 동작03)
        own = [p for p in pieces if p["bone"] in (up, fore) and solid(p) and look(p) == look(q) and not p.get("capPast")]
        low = next((p for p in own if p["bone"] == fore), None)
        if seam is None or low is None:
            continue
        top = [p for p in pieces if p["bone"] == up and p.get("part") == "shoulder" and solid(p)]
        whole = base[up]["d"]
        for p in top:
            whole = op(whole, p["d"], pathops.PathOp.UNION)
        cuff = [c for c in contours_of(op(base[fore]["d"], low["d"], pathops.PathOp.DIFFERENCE))
                if abs(c.area) > RAGLAN_CUFF * max(c.bounds[2] - c.bounds[0], c.bounds[3] - c.bounds[1])]
        old = {k: v for k, v in base[up].items() if k not in ("base", "d")}
        for bone, over in ((up, [{**old, "d": whole, "seam": True}]), (fore, [{**old, "bone": fore, "d": c} for c in cuff])):
            at = next(i for i, p in enumerate(pieces) if p is base[bone])
            pieces[at + 1:at + 1] = over
            base[bone].update(look(q))
        base[up]["d"] = whole
        pieces[:] = [p for p in pieces if not any(p is o for o in own + top)]
        out, pit = seam
        return {"out": lab(out), "pit": lab(pit)}
    return None


def stripe_shoulders(pieces):
    """A stripe across the sleeve cut with the shoulder (part shoulder), its piece there carried on across its own rows to
    the sleeve's edges, up to STRIPE_GAP: the shoulder's cut left it short by the armpit, and the arm raised showed the base
    there, a scrap of the stripe above (top020's blue, 동작03)."""
    for sd in "LR":
        base = next((p for p in pieces if p.get("base") and p["bone"] == "upper" + sd), None)
        if base is None:
            continue
        for p in pieces:
            if (p["bone"] != base["bone"] or p.get("part") != "shoulder" or p.get("_line") or p["fill"] == base["fill"]
                    or float(p.get("fill-opacity", 1)) * float(p.get("opacity", 1)) < 1):
                continue
            below = [q for q in pieces if q["bone"] == p["bone"] and not q.get("part") and not q.get("capPast") and not q.get("base")
                     and q.get("fill") == p["fill"] and q.get("data-color") == p.get("data-color")]
            x0, y0, x1, y1 = p["d"].bounds
            y1 = min([y1] + [q["d"].bounds[1] for q in below if y0 < q["d"].bounds[1] < y1])
            rows = splitting._polygon([(x0 - STRIPE_GAP, y0), (x1 + STRIPE_GAP, y0), (x1 + STRIPE_GAP, y1 + 0.1), (x0 - STRIPE_GAP, y1 + 0.1)])
            band = op(base["d"], rows, pathops.PathOp.INTERSECTION)
            mid = op(p["d"], rows, pathops.PathOp.INTERSECTION)
            if below and not splitting._empty(band) and abs(mid.area) > 0.75 * abs(band.area):  # (all across it: a stripe)
                p["d"] = op(p["d"], band, pathops.PathOp.UNION)


def side_outlines(geo, torso, lines):
    """{side: (a, b, y0, y1)}: a line drawn along the torso's side as its outline (top016's side seams, drawn on the
    shirt's edge), its outer edge x = a·y + b straight from y0 down to y1. The torso's side is then that line: the
    shirt's paint outside it (under the sleeve at rest, the studio's armpit fill) showed past the line with the arm
    raised (베이직), the line set in from the shirt's edge."""
    pts = np.array([q for _, qs in torso for q in qs], float)
    if not len(pts) or splitting._empty(lines):
        return {}
    mid, ay = geo["torso_x"], float(geo["armpit_y"])
    ys = np.arange(ay, pts[:, 1].max(), 1.0)
    out = {}
    for side, sign in (("L", -1), ("R", 1)):
        edge = lambda a: (a.max() if sign > 0 else a.min()) if len(a) else np.nan  # noqa: E731
        rows = []
        for y in ys:
            t, ln = row_xs(torso, y), row_xs(lines, y)
            rows.append((edge(t[(t - mid) * sign > 0]), edge(ln[(ln - mid) * sign > 0])))
        rows = np.array(rows)
        near = np.abs(rows[:, 0] - rows[:, 1]) <= OUTLINE_NEAR
        best, start = (0, 0), None
        for k, ok in enumerate(list(near) + [False]):
            if ok and start is None:
                start = k
            elif not ok and start is not None:
                best = max(best, (k - start, start))
                start = None
        n, k0 = best
        # its straight part from the top down: on the side a seam and the waistband's own below it, a step apart
        # (top016's right side), read as one leaned the seam
        m = 2
        while m < n:
            a, b = np.polyfit(ys[k0:k0 + m + 1], rows[k0:k0 + m + 1, 1], 1)
            if np.abs(rows[k0:k0 + m + 1, 1] - (a * ys[k0:k0 + m + 1] + b)).max() > OUTLINE_TOL:
                break
            m += 1
        if m < OUTLINE_MIN:
            continue
        # on up and down while the line goes on straight (up past the armpit to where it starts, down to its corner)
        y0, y1 = ys[k0], ys[k0 + m - 1]
        a, b = np.polyfit(ys[k0:k0 + m], rows[k0:k0 + m, 1], 1)
        for step in (-1.0, 1.0):
            y = y0 - 1 if step < 0 else y1 + 1
            while True:
                ln = row_xs(lines, y)
                x = edge(ln[(ln - mid) * sign > 0])
                if np.isnan(x) or abs(x - (a * y + b)) > OUTLINE_TOL:
                    break
                y0, y1 = (y, y1) if step < 0 else (y0, y)
                y += step
        # its bottom back to where the line still runs on the straight (OUTLINE_END): where it had begun to round
        # the corner, the corner's cut below started that much in, a step in the side
        while y1 > y0:
            ln = row_xs(lines, y1)
            x = edge(ln[(ln - mid) * sign > 0])
            if not np.isnan(x) and abs(x - (a * y1 + b)) <= OUTLINE_END:
                break
            y1 -= 1.0
        # and round its corner at the hem: the paint's corner there was squarer than the line's, and showed past it
        # (1.6px, the arms raised). Row by row while the paint lies outside the line
        corner, y = [], y1 + CORNER_STEP
        while y < y1 + OUTLINE_MIN:
            t, ln = row_xs(torso, y), row_xs(lines, y)
            t, x = edge(t[(t - mid) * sign > 0]), edge(ln[(ln - mid) * sign > 0])
            if np.isnan(t) or np.isnan(x) or (t - x) * sign <= 0.05:
                break
            corner.append((float(x), float(y)))
            y += CORNER_STEP
        out[side] = (float(a), float(b), float(y0), float(y1), corner)
    return out


SIDE_HEM = 4.0    # canvas px over the torso's lowest point: the hem's corner, not read as the side
SIDE_RUN = 20.0   # canvas px at least of a straight side, for it to be the side's own line


def side_line(torso, mid, sign, y0, y1):
    """(c1, c0): the torso's side x = c1·y + c0 fitted to its thin rows from y0 to y1, the rows off it by more than
    EDGE_TOL dropped and the rest fitted again; None if fewer than half the rows are left."""
    rows = []
    for y in np.arange(y0, y1 + 0.01, 1.0):
        xs = row_xs(torso, y)
        xs = xs[(xs - mid) * sign > 0]
        if len(xs):
            rows.append((y, float(xs.max() if sign > 0 else xs.min())))
    if len(rows) < 4:
        return None
    yy, xx = np.array(rows).T
    keep = np.ones(len(yy), bool)
    for _ in range(3):
        c = np.polyfit(yy[keep], xx[keep], 1)
        keep = np.abs(xx - np.polyval(c, yy)) <= EDGE_TOL
        if keep.sum() < len(yy) / 2:
            return None
    return tuple(np.polyfit(yy[keep], xx[keep], 1))


def side_step(torso, mid, sign, ay):
    """The row just under a step in the torso's side below the armpit, where a sweater's crease ends (the studio's cut
    along the sleeve down to it, the shirt's own side under it: top035-037), or None. The lowest one."""
    out, last = None, None
    for y in np.arange(ay + PIT_DOWN, ay + SIDE_LINE_DOWN + SIDE_LINE_LONG, 0.5):
        xs = row_xs(torso, y)
        xs = xs[(xs - mid) * sign > 0]
        x = float(xs.max() if sign > 0 else xs.min()) if len(xs) else None
        if x is not None and last is not None and (last - x) * sign > LINE_HALF:
            out = float(y) + 1.0
        last = x
    return out


def straight_side_top(side_x, ay, bottom):
    """The top row of the torso's side's straight run down to the hem (rows within EDGE_TOL of the line fitted to them,
    read up from SIDE_HEM over the bottom), or None if it is shorter than SIDE_RUN."""
    ys = np.arange(bottom - SIDE_HEM, ay + PIT_DOWN, -1.0)
    rows = [(y, side_x(y)) for y in ys]
    top = None
    for k in range(2, len(rows) + 1):
        part = [(y, x) for y, x in rows[:k] if x is not None]
        if len(part) < k:
            break
        yy, xx = np.array(part).T
        c = np.polyfit(yy, xx, 1)
        if np.abs(xx - np.polyval(c, yy)).max() > EDGE_TOL:
            break
        top = float(yy[-1])
    if top is None or bottom - SIDE_HEM - top < SIDE_RUN:
        return None
    return top


def shoulder_cuts(geo, torso, outlines=None, fills=None, set_in=("L", "R"), seams=None, keep=None):
    """({side: the shoulder's part of the torso}, {side: (outside the side below the armpit, for all the torso's
    paint or only its webs)}): outward of the seam from the armpit (the torso's own side there)
    straight up the side to the shoulder's height, then in to the neck's side; above the armpit. fills (a dict):
    {side: (the notch between a side set in under the armpit and its line, the row it ends at)} put in it; only the
    sides in set_in are read so (convert: those with a piece to fill it). keep: the small pieces drawn on the torso
    (a collar, its lines) a cut leaning in on a top with no neck at its top stops short of."""
    pts = np.array([q for _, qs in torso for q in qs], float)
    if not len(pts):
        return {}, {}
    y = pts[:, 1].min() + COLLAR_DOWN
    band = op(torso, splitting._polygon([(-FAR, y - 0.5), (FAR * 2, y - 0.5), (FAR * 2, y + 0.5), (-FAR, y + 0.5)]),
              pathops.PathOp.INTERSECTION)
    row = np.array([q for _, qs in band for q in qs], float)
    mid = geo["torso_x"]
    neck_open = not band.contains((mid, y))
    cuts, below = {}, {}
    for side, sign in (("L", -1), ("R", 1)):
        near = row[(row[:, 0] - mid) * sign > 0, 0] if len(row) else []
        if not len(near):
            continue
        neck = np.array([near.min() if sign > 0 else near.max(), y])  # the neck's side: the shoulder's inner end
        # the armpit: the torso piece's own side just below the armpit (the shirt's side seam). The body's arm edge
        # there lay inside it, and the torso's side stepped out under the cut
        ay = float(geo["armpit_y"])

        def side_x(row_y):
            band = op(torso, splitting._polygon([(-FAR, row_y - 0.5), (FAR * 2, row_y - 0.5),
                                                 (FAR * 2, row_y + 0.5), (-FAR, row_y + 0.5)]), pathops.PathOp.INTERSECTION)
            xs = np.array([q[0] for _, qs in band for q in qs], float)
            xs = xs[(xs - mid) * sign > 0]
            return (xs.max() if sign > 0 else xs.min()) if len(xs) else None

        pit_x = side_x(ay + PIT_DOWN)
        if pit_x is None:
            pit_x = float(np.polyval(geo["inner_edges"][side], ay))
        pit = np.array([pit_x, ay])
        # the side seam goes on straight up past the shoulder: the torso keeps its top between its sides, the arm
        # takes the round shoulder outside them. Cut in to the neck (straight from the armpit, or from the shoulder's
        # height), the torso narrowed upward and its top corners showed cut off under the arms raised (베이직)
        # The side's own line, carried on up to the torso's top (x per px up: from the row below to the armpit). Its
        # sign once flipped carried the seam up leaning the other way, and the side bent in at the armpit (a ">"
        # under the arm, 베이직); and leaning in past the neck was judged FAR up, where any lean in passes it
        lower = side_x(ay + SIDE_FIT)
        slope = (pit_x - lower) / (SIDE_FIT - PIT_DOWN) if lower is not None else 0.0
        # set in under the armpit (the studio cut the torso along the sleeve there and the side stepped out below
        # it: a notch in the side with the arm out, top011): the line through the rows below, from SIDE_FIT/2 down,
        # carried up to the armpit, and the notch between it and the side filled
        mid_y = ay + SIDE_FIT / 2
        # (read where the side runs straight on down to the hem: top015's tee had its side under the short sleeve cut
        # along the sleeve down to its hem, and the line read inside that cut left the side stepped in and out under the
        # arm turned out. Only a straight run that starts below the rows read so moves them)
        run_top = straight_side_top(side_x, ay, pts[:, 1].max())
        if run_top is not None and run_top > ay + SIDE_FIT:
            mid_y = run_top + SIDE_FIT / 2
            lower = side_x(run_top + SIDE_FIT)
        upper_x = side_x(mid_y)
        set_line = None
        if side in set_in and lower is not None and upper_x is not None:
            k = (upper_x - lower) / (SIDE_FIT / 2)  # x per px up
            rows = [(y_, side_x(y_)) for y_ in np.arange(ay + PIT_DOWN, mid_y, 1.0)]
            inset = [((x_ - (upper_x + k * (mid_y - y_))) * sign * -1) for y_, x_ in rows if x_ is not None]
            if inset and max(inset) > SIDE_INSET:
                set_line = (upper_x, k, max(inset))
        top_y = pts[:, 1].min() - 1.0
        line = (outlines or {}).get(side)
        if line:  # the side is its outline: its outer edge (a hair inside, under the line), straight on up
            a, b, _, y1, corner = line
            b -= sign * OUTLINE_INSET
            corner = [(x - sign * OUTLINE_INSET, y) for x, y in corner]
            pit = np.array([a * ay + b, ay])
            slope = -a
        top = np.array([pit[0] + slope * (ay - top_y), top_y])
        bend = None
        if (top[0] - neck[0]) * sign < 0 and not neck_open:
            # a top drawn flat across with no neck in it (top006, top012): its outer end there was read as the neck,
            # any lean in passed it and the cut went straight up, the side turned at the armpit from that to its own
            # lean below (5°). The side's line on up instead, to where it comes within KEEP_GAP of a piece drawn on
            # the torso (a collar, its lines: on the arm they turned with it, top010's, top018's), then straight up
            # (the turn high on the shoulder, under the arm; lower than KEEP_UP over the armpit, where a raised arm
            # shows it, the cut straight up as before)
            if (top[0] - pit[0]) * sign < 0:
                bend = pit
                for y_ in np.arange(ay, top_y, -0.5):
                    x_ = pit[0] + slope * (ay - y_)
                    xs = row_xs(keep, y_) if keep is not None else np.array([])
                    xs = xs[(xs - mid) * sign > 0]
                    if len(xs) and ((xs.min() if sign < 0 else xs.max()) - x_) * sign > -KEEP_GAP:
                        break
                    bend = np.array([x_, y_])
            if bend is not None and ay - bend[1] >= KEEP_UP:
                top = np.array([bend[0], top_y])
            else:
                bend = None
                top = np.array([pit[0], top_y])
        elif (top[0] - neck[0]) * sign < 0:  # a side leaning in past the neck: straight up
            top = np.array([pit[0], top_y])
        if seams is not None and not line and not set_line:
            seams[side] = (pit, slope, top if bend is None else bend)
        cuts[side] = splitting._polygon([pit, *([] if bend is None else [bend]), top, (top[0], top_y - FAR),
                                         (top[0] + sign * FAR, top_y - FAR), (pit[0] + sign * FAR, ay)])
        if set_line and fills is not None:
            upper_x, k, deepest = set_line
            # only the notch: from the line in as far as the side is set in, less the torso there (to the middle,
            # it was laid over the pieces inside it: a bar across the shirt, top011's dark front)
            # and on up the line past the armpit to the torso's top: the shoulder's cut takes what is outside the
            # line there, and the torso's side set in above the armpit showed a step at it (top011)
            w, top_y = -sign * (deepest + 0.5), pts[:, 1].min() - 1.0
            top_x = upper_x + k * (mid_y - top_y)
            # inside, at least to the shoulder's cut (from the side as it was, leaning in going up) and a hair past it:
            # a band only as wide as the notch left a slit between it and the cut above the armpit (top011, 베이직)
            inner = lambda x0, x1: max(x0, x1) if sign < 0 else min(x0, x1)
            cut_top = top[0] - sign * FILL_OVER
            band = splitting._polygon([(top_x, top_y), (upper_x, mid_y), (upper_x + w, mid_y),
                                       (inner(upper_x + k * (mid_y - ay) + w, pit[0] - sign * FILL_OVER), ay),
                                       (inner(top_x + w, cut_top), top_y)])
            # (above the armpit only within the torso as drawn,
            # not up past its shoulder: from the row up where the drawn torso's side reaches the line, where the
            # studio's cut along the sleeve comes down in to the armpit. Only from the armpit, a dent was left above it)
            line_x = lambda y_: upper_x + k * (mid_y - y_)
            reach = ay
            for y_ in np.arange(ay, top_y, -1.0):
                x_ = side_x(y_)
                if x_ is not None and (x_ - line_x(y_)) * sign >= 0:
                    break
                reach = y_ - 1.0
            # the band whole, put on the piece that is the side: less what the torso keeps, a slit showed where another
            # piece (the armpit's web, trimmed at the side) had kept it
            notch = op(band, op(torso, splitting._polygon([(-FAR, reach), (FAR * 2, reach), (FAR * 2, FAR * 2), (-FAR, FAR * 2)]),
                                 pathops.PathOp.UNION), pathops.PathOp.INTERSECTION)
            # a hair over the side it fills (FILL_OVER): edge to edge, a hairline gap showed between them (top008)
            over = notch.transform()
            over.stroke(FILL_OVER * 2, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
            over.convertConicsToQuads()
            fills[side] = (op(op(notch, over, pathops.PathOp.UNION), band, pathops.PathOp.INTERSECTION), mid_y)
        # and on down past the armpit: what of the torso's webs lies outside it there (top016's ran down the side and
        # stuck out of it in ticks) is dropped. Above the armpit they fill its notch (top001). With an outline, all
        # the torso's paint outside it goes, down to the outline's corner at the hem
        if line:
            run = [pit, (a * y1 + b, y1), *corner]
            foot = run[-1]
            below[side] = (splitting._polygon([*run, (foot[0] + sign * FAR, foot[1]), (pit[0] + sign * FAR, ay)]), True)
        else:
            foot = np.array([pit[0] - slope * FAR, ay + FAR])
            below[side] = (splitting._polygon([pit, foot, (foot[0] + sign * FAR, foot[1]), (pit[0] + sign * FAR, ay)]), False)
    return cuts, below


EDGE_TOL = 0.3     # canvas px: a sleeve's edge is straight while its rows stay this near the line fitted to them
EDGE_STEP = 0.05   # share of the upper arm between the rows read across the sleeve
EDGE_MIN = 5       # rows at least of a straight edge
CUT_PAST = 0.5     # canvas px past a sleeve's edge: the torso there, the edge is the studio's cut along it
COVER_SHARE = 0.9  # a sleeve's paint over this much of its base is the sleeve's colour (its fill as the base's)
UPPER_PAST = 1.3   # share of the upper arm, from the elbow, the cut past the sleeve's inner edge runs up to


def upper_edges(base, e, s, h, n, torso=None):
    """(lo, hi): the sleeve's two edges as lines d = c0 + c1·t across the arm (n) over t from the elbow (0) to the
    shoulder joint (1, the hand at minus the forearm's length), each fitted to the longest stretch of it that runs
    straight, down the whole sleeve: the upper sleeve's inner edge is often not its own (top016's hugs the body's side,
    the rest of it hidden under the body; the studio cut it in to the armpit). None if an edge has no straight stretch."""
    ts, rows = edge_rows(base, e, s, h, n, torso)
    out, ends = [], []
    for k in (0, 1):
        best = straight_run(ts, rows[:, k])
        if best is None:
            return None
        out.append(best[2])
        ends.append(best[3])
    return tuple(out), ends


def straight_run(ts, d_all):
    """(rows, first, (c0, c1), last t) of the longest stretch of an edge's rows that runs straight (within EDGE_TOL of
    the line fitted to it, EDGE_MIN rows at least), or None."""
    best = None
    for i in range(len(ts)):
        for j in range(i + EDGE_MIN, len(ts) + 1):
            d = d_all[i:j]
            if np.isnan(d).any():
                break
            c = np.polyfit(ts[i:j], d, 1)
            if np.abs(d - np.polyval(c, ts[i:j])).max() > EDGE_TOL:
                break
            if best is None or j - i > best[0]:
                best = (j - i, i, (float(c[1]), float(c[0])), float(ts[j - 1]))
    return best


def edge_rows(base, e, s, h, n, torso=None):
    """(ts, rows): the sleeve's two edges (lo, hi) across the arm (n) every EDGE_STEP of the upper arm from the hand
    (t minus the forearm's length) to the shoulder joint (t 1); NaN where it has none, or where the torso lies just
    past it (the studio's cut along the torso, not the sleeve's own edge)."""
    reach = np.linalg.norm(h - e) / np.linalg.norm(s - e)
    ts, rows = np.arange(-reach + EDGE_STEP, 1.0, EDGE_STEP), []
    axis = (e - s) / np.linalg.norm(e - s)
    for t in ts:
        p = e + (s - e) * t
        band = op(base, splitting._polygon([p + n * FAR + axis * 0.2, p - n * FAR + axis * 0.2,
                                            p - n * FAR - axis * 0.2, p + n * FAR - axis * 0.2]), pathops.PathOp.INTERSECTION)
        pts = np.array([q for _, qs in band for q in qs], float)
        lo, hi = (((pts - p) @ n).min(), ((pts - p) @ n).max()) if len(pts) else (np.nan, np.nan)
        # an edge the studio cut along the torso (the torso just past it) is not the sleeve's: top016's inner edge
        # followed the body's side and its hem band's step, the sleeve's own edge showing only below that, by the cuff
        if torso is not None:
            lo = np.nan if torso.contains(tuple(p + n * (lo - CUT_PAST))) else lo
            hi = np.nan if torso.contains(tuple(p + n * (hi + CUT_PAST))) else hi
        rows.append((lo, hi))
    return ts, np.array(rows)


def sleeve_line(fore, e, h, axis, n=5):
    """The forearm sleeve's own axis (degrees) and narrowest half width (lab px): its middles across the arm along
    the middle of the forearm (a sleeve drawn tapering or a little off the arm's joints). The upper arm's piece is
    not measured: its inner edge is the seam to the torso (regions.py), not the sleeve's."""
    if splitting._empty(fore):
        return {}
    spans = [sp for sp in (span_across(fore, e + (h - e) * t, axis) for t in np.linspace(0.2, 0.8, n)) if sp]
    if len(spans) < 2:
        return {}
    mids = np.array([m for m, _ in spans]) * LAB[0]
    d = mids[-1] - mids[0]
    return {"foreDir": float(np.degrees(np.arctan2(d[1], d[0]))), "narrowest": float(min(r for _, r in spans) * LAB[0])}


HEM_READ = 6.0  # lab: the hem's side corner is looked for this far up from the torso's lowest point


def lab_d(path, to=None):
    """A pathops path as SVG path data in the lab's units (to: from what units, the studio canvas's)."""
    out = []
    for verb, pts in path:
        pts = [(to or lab)(p) for p in pts]
        out.append({pathops.PathVerb.MOVE: "M", pathops.PathVerb.LINE: "L", pathops.PathVerb.CUBIC: "C",
                    pathops.PathVerb.QUAD: "Q", pathops.PathVerb.CLOSE: "Z"}[verb] +
                   " ".join("%g %g" % tuple(p) for p in pts))
    return "".join(out)


LINE_NEAR = 4.0    # canvas px: a drawn line this near the torso (a seam along its side) goes whole with the torso
SWEEP_STEP = 2.0   # canvas px: a sleeve's pattern carried across the arm in steps this long (into its strip to the shoulder)
ELBOW_COVER = 0.95  # share of the sleeve by the elbow a paint over it covers to be the elbow's round's paint
CAP_OVER = 0.8    # canvas px a pattern's cap past the elbow's cut reaches back over its own half
SLEEVE_FIT_TOL = 0.5  # canvas px: a short sleeve's inner edge this much farther out at the cuff than it need be is pulled in
OVER_ACROSS = 1.0  # canvas px: a short sleeve over a long one reaches at its cuff this near the long one's edges or past
TIP_THIN = 2.0    # canvas px: a torso piece this narrow (area / height) ...
TIP_LONG = 3.0    # ... and this many times as long as it is wide, touching a sleeve, is a sleeve's stripe's tip
TIP_NEAR = 0.5    # canvas px: touching a sleeve, this near its edge
BAND_UNDER = 6.0  # px under an off-shoulder band's top the sleeve runs up behind it (2.5: its corner stood over the band with the arms at 대기)
BAND_PAST, BAND_IN = 4.0, 0.75  # px an off-shoulder band's straight top runs past the shoulder joints; its end past the sleeve's inner edge
SHOULDER_FILL = 5.5  # canvas px under the shoulder joint the hollow between the shoulder's round and the sleeve's is filled down to
FLARE_TALL = 10.0  # canvas px: that part this tall and at the torso's very side is its side widening up to the shoulder: kept
FLARE_BELOW = 4.0  # lab px under the shoulder's corner the armhole's way is read at
SHOULDER_LIFT, LIFT_FULL, LIFT_FROM = 1.1, 145.0, 156.0  # lab px: a widened shoulder up onto the rig's arm (its top ~2px over the drawing's), whole above LIFT_FULL, nothing under LIFT_FROM (the armpit)
SLIVER = 4.0      # canvas px: the torso's part past the side's line this narrow (area / height), no sleeve on it, stays
CRUMB = 0.5       # canvas px²: a separate bit of the torso's paint this small, down to the armpit, is left out
HEM_TIP = 1.0     # canvas px: thinner than this it is a hem's corner left on the torso's side (hem_tips)
BAND_TURN = 25.0   # degrees: a sleeve's stripe whose lines lie within this of square across the arm is carried on along them
STRIPE_FULL = 0.9   # of a stripe's span by the strip its own paint: carried on straight between its edges
BAND_SAMPLES = 9    # points read along each of a pattern's segments, for whether it passes by the strip
BAND_NEAR = 4.0    # canvas px: its lines read this near the strip
PATCHED = {"setup037", "setup040"}  # their sleeves' marks are patches, ending where drawn: not carried on to the sleeve's inner edge as a stripe is
STRIPE_TO_EDGE = 3.0  # canvas px: a long sleeve's stripe carried on over its own paint this near its inner edge
SWEEP_EDGE = 0.6   # canvas px: the slice of a sleeve's pattern along the strip's edge that is carried across into it
FRONT_LINE_WIDTH = 0.35  # canvas px: a forearm's outline come in front, as the page's BEHIND_LINE_WIDTH (the studio's copies' 1.4 looked thick, 2026-12-24)
FRONT_LINE_ELBOW = 2.8   # canvas px: none this near past the elbow's round
FRONT_LINE_ALPHA = 0.15  # black over the color, like the outfits' own lines (auto_rig.ARM_FRONT_LINE_ALPHA)


def band_segments(shape, near, cut):
    """A pattern's own outline's segments that pass through near but not cut (each read at a few points along it: a
    stripe's long edge passes the strip by its end, its middle far off). The clipped shape's outline is not read: its
    edges along near's are no lines of the pattern's."""
    segs = []
    for c in shape.contours:
        pts = [np.array(q, float) for _, qs in c for q in qs]
        for p0, p1 in zip(pts, pts[1:] + pts[:1]):
            if float(np.linalg.norm(p1 - p0)) < 1e-6:
                continue
            if any(near.contains(tuple(q)) and not cut.contains(tuple(q))
                   for q in (p0 + (p1 - p0) * f for f in np.linspace(0.0, 1.0, BAND_SAMPLES))):
                segs.append((p0, p1))
    return segs


def band_dir(shape, across, near, cut):
    """The direction of a pattern's lines by the strip (near: round its edge there; cut: the edge itself), when they
    lie within BAND_TURN of across (a stripe across the arm, a colour's edge across it), else across. Read off the
    pattern's outline there: each segment's direction weighted by its length, but those along the arm (the sleeve's
    edges, the cut's)."""
    acc, ax = np.zeros(2), np.array([across[1], -across[0]])
    for p0, p1 in band_segments(shape, near, cut):
        v = p1 - p0
        L = float(np.linalg.norm(v))
        if abs(float(v @ ax)) / L > np.sin(np.radians(BAND_TURN)):
            continue
        acc += (v if v @ across >= 0 else -v)
    L = float(np.linalg.norm(acc))
    return acc / L if L > 1e-6 else across


def band_span(shape, d, near, cut):
    """A stripe's two long edges by the strip, as (lo, hi) across d (each point's projection on d turned 90°): its
    outline's segments there within BAND_TURN of d, as band_dir reads them. None when it has none."""
    m, us = np.array([-d[1], d[0]]), []
    for p0, p1 in band_segments(shape, near, cut):
        v = p1 - p0
        if abs(float(v @ m)) / float(np.linalg.norm(v)) <= np.sin(np.radians(BAND_TURN)):
            us += [float(p0 @ m), float(p1 @ m)]
    return (min(us), max(us)) if us else None


def hem_tips(torso, armpit_y):
    """The torso's thin points standing out from its sides by a short sleeve's hem: the studio's cut along the sleeve
    left the hem's corner on the torso (a step in the side with the arm raised, top022; read as the side, top007)."""
    def rim(shape):  # (its outline, HEM_TIP wide)
        ring = shape.transform()
        ring.stroke(HEM_TIP, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
        ring.convertConicsToQuads()
        return ring
    inner = op(torso, rim(torso), pathops.PathOp.DIFFERENCE)
    whole = op(inner, rim(inner), pathops.PathOp.UNION)
    out = pathops.Path()
    for c in op(torso, whole, pathops.PathOp.DIFFERENCE).contours:
        x0, y0, x1, y1 = c.bounds
        if x1 - x0 > HEM_TIP and y1 - y0 < HEM_TIP * 8 and armpit_y - 5 < y0 and y1 < armpit_y + 40:
            out = op(out, c, pathops.PathOp.UNION)
    return out


def contours_of(shape):
    """A shape's separate parts: its contours, a hole kept with the contour around it."""
    parts = []
    for c in sorted(shape.contours, key=lambda c: -abs(c.area)):
        x, y = next(iter(c.points), (None, None))
        for k, p in enumerate(parts):
            if x is not None and p.contains((x, y)):
                parts[k] = op(p, c, pathops.PathOp.XOR)
                break
        else:
            parts.append(c)
    return parts


def drawn_paths(rig, owned):
    """Each path of the item as drawn, in order: (shape, paint, region, cut). An outline only (a crease line drawn as a
    stroke) is its stroke's own shape, a line; the arm's webs go (a v2 arm turns)."""
    for part in rig.parts:
        if part["name"] not in owned or "~" in part["name"]:  # the studio's front copies: v2 has none
            continue
        for el in ET.parse(ROOT / part["svg"]).getroot().iter(f"{NS}path"):
            region, cut = el.get("data-region"), el.get("data-cut")
            # webs stretch a sleeve to the torso: a v2 arm turns, so the arm's webs go, and the torso's own (region
            # "web", the studio's fill under the armpit) too: kept, their round stood out past the shoulder's cut, a
            # step at the armpit (top001), and they were pieces a designer could not tell from the drawing's. The side
            # under the armpit drawn straight on instead (convert: side seams)
            if cut == "web" or region == "web":
                continue
            shape = splitting._to_pathops(el.get("d"), el.get("fill-rule"), (0, 0))
            if el.get("fill") in (None, "none"):
                if el.get("stroke") in (None, "none"):
                    continue
                # a stroke only (top005's creases under the arms, data-region "vertex"): once dropped, now its shape
                round_ = el.get("stroke-linecap") == "round"
                shape.stroke(float(el.get("stroke-width", "1")),
                             pathops.LineCap.ROUND_CAP if round_ else pathops.LineCap.BUTT_CAP,
                             pathops.LineJoin.ROUND_JOIN if el.get("stroke-linejoin", "round") == "round" else pathops.LineJoin.MITER_JOIN, 4)
                shape.convertConicsToQuads()
                paint = {"fill": el.get("stroke")}
                alpha = el.get("stroke-opacity") or el.get("opacity")
                if alpha:
                    paint["fill-opacity"] = alpha
                if el.get("data-color"):
                    paint["data-color"] = el.get("data-color")
                yield shape, paint, region, "stroke"
                continue
            yield shape, {k: el.get(k) for k in ("fill", "fill-opacity", "opacity", "data-color") if el.get(k)}, region, cut


def shoulder_up(d):
    """A torso piece (lab path, absolute M L C Q Z) with its shoulders SHOULDER_LIFT up, less toward the armpits."""
    num = r"(-?\d*\.?\d+(?:e-?\d+)?)"
    return re.sub(num + r"[ ,]+" + num, lambda m: "%s %.3f" % (m[1], float(m[2]) - SHOULDER_LIFT * min(
        1.0, max(0.0, (LIFT_FROM - float(m[2])) / (LIFT_FROM - LIFT_FULL)))), d)


def armhole_lines(piece):
    """Each side's armhole by the shoulder: its outermost point near the top, the edge FLARE_BELOW under it, and the
    cloth's paint (the page runs the cloth on up that line over the arm: rigSvg flareOn)."""
    body, out = splitting._to_pathops(piece["d"], None, (0, 0)), {}
    for sd, way in (("L", 1), ("R", -1)):
        def edge(y):
            xs = row_xs(body, y)
            return float(xs.min() if sd == "L" else xs.max())
        y = float(min(np.arange(body.bounds[1] + 0.3, body.bounds[1] + 6, 0.1), key=lambda y_: edge(y_) * way))
        out[sd] = {"corner": [round(edge(y), 3), round(y, 3)], "below": [round(edge(y + FLARE_BELOW), 3), round(y + FLARE_BELOW, 3)],
                   "paint": {k: piece[k] for k in ("fill", "data-color") if k in piece}}
    return out


def short_sleeve(piece, sd, shoulder, elbow):
    """A very short sleeve drawn on the torso (top026; lab units): its cloth on over the arm's inner half down to its
    drawn hem's line, and that hem's two ends over the arm (the page runs it on down an arm raised: rigSvg hemDown).
    As drawn it stopped at the armpit: on an arm raised its corner stood up and the skin showed under it."""
    O, half = pathops.PathOp, lab_skin_half()
    cloth = splitting._to_pathops(piece["d"], None, (0, 0))
    pts = [q for _, qs in cloth for q in qs]
    way = 1 if sd == "L" else -1
    a, b = np.array(min(pts, key=lambda q: q[0] * way)), np.array(max(pts, key=lambda q: q[1]))  # the hem: outer end, armpit
    s, e = np.array(shoulder), np.array(elbow)
    u = (e - s) / np.hypot(*(e - s))
    n = np.array([-u[1], u[0]])
    n = n if n[0] * way > 0 else -n  # toward the body
    h = (b - a) / np.hypot(*(b - a))
    up = np.array([h[1], -h[0]]) * (1 if -h[0] < 0 else -1)
    quad = lambda *q: splitting._polygon([tuple(v) for v in q])
    arm = op(quad(s + n * half, s + n * half + u * 20, s - n * half + u * 20, s - n * half), circle(tuple(s), half), O.UNION)
    inner = op(arm, quad(s - u * 20, s + u * 30, s + u * 30 + n * 20, s - u * 20 + n * 20), O.INTERSECTION)
    inner = op(inner, quad(a - h * 40, a + h * 60, a + h * 60 + up * 60, a - h * 40 + up * 60), O.INTERSECTION)
    end = a + h * np.linalg.solve(np.array([h, -u]).T, s + n * half - a)[0]
    return ({**piece, "d": lab_d(op(cloth, inner, O.UNION), to=lambda q: q)},
            {"out": [round(float(v), 3) for v in a], "in": [round(float(v), 3) for v in end],
             "paint": {k: piece[k] for k in ("fill", "data-color") if k in piece}})


def body_lines(shape, sd, torso_x, armpit_y):
    """The body's own outline over the sleeve drawn in one path with its other lines (top018: the shoulder's slant and
    the side's line it runs down to, with the zip, the pockets and the hem's seam): the side's middle line
    x = a·y + b with the rows it runs between, the slant's outer end and where it meets the side (the middles of the
    lines), and the path without them; or None."""
    sign, I = (-1 if sd == "L" else 1), pathops.PathOp.INTERSECTION
    rows = []
    for y in np.arange(armpit_y, shape.bounds[3], LEG_STEP):
        band = op(shape, splitting._polygon([(-FAR, y - 0.05), (FAR * 2, y - 0.05), (FAR * 2, y + 0.05), (-FAR, y + 0.05)]), I)
        x0, _, x1, _ = max((c.bounds for c in band.contours), key=lambda b: sign * (b[0] + b[2]), default=(torso_x, 0, torso_x, 0))
        if abs(x1 - x0 - 2 * LINE_HALF) < LEG_WIDE and ((x0 + x1) / 2 - torso_x) * sign > SIDE_LINE_LONG:
            rows.append((y, (x0 + x1) / 2))
    if len(rows) * LEG_STEP < OUTLINE_MIN:
        return None
    ys, mids = np.array(rows).T
    a, b = np.polyfit(ys, mids, 1)
    if np.abs(mids - (a * ys + b)).max() > OUTLINE_TOL:
        return None
    y0 = armpit_y
    while shape.contains((a * (y0 - LEG_STEP) + b, y0 - LEG_STEP)):
        y0 -= LEG_STEP

    def past(k):  # all outside the side's line, from k across its middle
        return splitting._polygon([(a * -FAR + b + k, -FAR), (a * FAR * 3 + b + k, FAR * 3), (torso_x + sign * FAR * 2, FAR * 3), (torso_x + sign * FAR * 2, -FAR)])
    slant = max(contours_of(op(shape, past(sign * (LINE_HALF + 0.1)), I)), key=lambda c: abs(c.area), default=None)
    if slant is None:
        return None
    x0, top, x1, low = slant.bounds
    if low - top < RAGLAN_LONG or x1 - x0 < RAGLAN_LONG:
        return None
    out = np.array([x0 + LINE_HALF if sign < 0 else x1 - LINE_HALF, top + LINE_HALF])
    foot = np.mean([q for _, qs in slant for q in qs if abs(q[0] - (x1 if sign < 0 else x0)) < 0.2], axis=0)
    way = foot - out
    pit = out + way * (a * out[1] + b - out[0]) / (way[0] - a * way[1])  # (on to the side's middle)
    return {"line": (float(a), float(b)), "y0": float(y0) + LINE_HALF, "y1": float(ys[-1]), "out": out, "pit": pit,
            "rest": op(shape, past(-sign * LINE_HALF), pathops.PathOp.DIFFERENCE)}


def armpit_creases(drawn, torso_x, armpit_y):
    """{side: [(x, y) top, (x, y) bottom]}: the drawing's short see-through line where the sleeve meets the body, from
    over the armpit to no lower than SIDE_LINE_DOWN under it (its middle); the long side lines are outlines."""
    see = pathops.Path()
    for s, p, _, _ in drawn:
        if float(p.get("fill-opacity", 1)) * float(p.get("opacity", 1)) < 1:
            see = op(see, s, pathops.PathOp.UNION)
    out = {}
    for sd, sg in (("L", -1), ("R", 1)):
        rows = []
        for y in np.arange(armpit_y - SIDE_LINE_DOWN, armpit_y + SIDE_LINE_DOWN + SIDE_LINE_LONG, 0.5):
            band = op(see, splitting._polygon([(-FAR, y - 0.05), (FAR * 2, y - 0.05), (FAR * 2, y + 0.05), (-FAR, y + 0.05)]), pathops.PathOp.INTERSECTION)
            xs = [(c.bounds[0] + c.bounds[2]) / 2 for c in band.contours if abs(c.bounds[2] - c.bounds[0] - 2 * LINE_HALF) < LEG_WIDE]
            xs = [x for x in xs if CREASE_FROM < (x - torso_x) * sg < CREASE_TO]
            if xs:
                rows.append((float(y), max(xs, key=lambda x: x * sg)))
        if len(rows) < 2 * SIDE_LINE_LONG or rows[0][0] > armpit_y or rows[-1][0] > armpit_y + SIDE_LINE_DOWN:
            continue
        ys, xs = np.array(rows).T
        k = np.polyfit(ys, xs, 1)
        good = np.abs(np.polyval(k, ys) - xs) < LINE_HALF
        if good.mean() < 0.9:
            continue
        k, ys = np.polyfit(ys[good], xs[good], 1), ys[good]
        out[sd] = [(float(np.polyval(k, y)), float(y)) for y in (ys[0], ys[-1])]
    return out


def convert(cat, head_box, slot, item):
    _, rig, _, owned = catalog_rig.item_rig(cat, slot, item, head_box)
    arms = rig.geometry["arms"]
    drawn = list(drawn_paths(rig, owned))
    skin_half = lab_skin_half()
    torso = torso_shape(rig, owned)
    # the shoulders go with the arms (a raglan seam from the neck down to the armpit, as the sample's shirt): left on
    # the torso, a set-in shoulder stayed put as a lump over the arm turning out
    lines = pathops.Path()
    for s_, _, _, c in drawn:
        if c == "line":
            lines = op(lines, s_, pathops.PathOp.UNION)
    outlines = side_outlines(rig.geometry, torso, lines)
    # the body drawn over its sleeves, outlined in one path with its other lines (body_lines, top018): the cloth the
    # studio cut along the sleeve filled out to the line's outer edge, the line a piece of its own on it in every pose,
    # and the slant a seam held to the torso (the page's seamed, as top013's)
    body_edge = {}
    for i, (s_, paint_, region, c) in enumerate(drawn):
        if region != TORSO or c in ("line", "stroke") or float(paint_.get("fill-opacity", 1)) * float(paint_.get("opacity", 1)) >= 1:
            continue
        found = {}
        for sd in "LR":
            if (e_ := body_lines(s_, sd, rig.geometry["torso_x"], float(rig.geometry["armpit_y"]))) is not None:
                found[sd], s_ = e_, e_["rest"]
        if len(found) < 2:
            continue
        drawn[i] = (s_, paint_, region, c)
        face = max((k for k, (_, p, r, _) in enumerate(drawn) if r == TORSO and float(p.get("fill-opacity", 1)) >= 1),
                   key=lambda k: abs(drawn[k][0].area))
        hem = drawn[face][0].bounds[3]
        for sd, e_ in found.items():
            (a_, b_), way, h = e_["line"], 1 if sd == "L" else -1, LINE_HALF
            at = lambda y, k: (a_ * y + b_ + way * k, y)  # noqa: E731,B023
            y0_, y1_, turn = e_["y0"], e_["y1"], hem - 2 * h  # (round the hem's corner, as drawn)
            up = float(e_["out"][1])  # (the line, and cloth under it, on up past the slant: the page ends it where they meet)
            fill = splitting._polygon([at(up, -h), at(turn, -h), at(turn, h), (at(turn, h)[0], hem), (at(turn, LEG_FILL)[0], hem), at(up, LEG_FILL)])
            fill = op(fill, circle(at(turn, h), 2 * h), pathops.PathOp.UNION)
            torso = op(torso, fill, pathops.PathOp.UNION)
            drawn[face] = (op(drawn[face][0], fill, pathops.PathOp.UNION), *drawn[face][1:])
            ln = op(splitting._polygon([at(up, -h), at(y1_, -h), at(y1_, h), at(up, h)]), circle(at(y1_, 0), h), pathops.PathOp.UNION)
            drawn.append((ln, {**paint_, "edge": sd}, TORSO, "line"))
            outlines[sd] = (a_, b_ - way * (h + OUTLINE_INSET), y0_, turn, [])
            body_edge[sd] = {"out": lab(e_["out"]), "pit": lab(e_["pit"]), "low": lab(at(y1_, 0)), "line": {"half": round(h * LAB[0], 3), **paint_}}
        break

    def row_x(shape, y_, sd):
        band = op(shape, splitting._polygon([(-FAR, y_ - 0.5), (FAR * 2, y_ - 0.5), (FAR * 2, y_ + 0.5), (-FAR, y_ + 0.5)]),
                  pathops.PathOp.INTERSECTION)
        xs = [q[0] for _, qs in band for q in qs]
        return (min(xs) if sd == "L" else max(xs)) if xs else None

    def outermost(shape, sd, y_):  # the piece that is the torso's side at that row
        x_, t_ = row_x(shape, y_, sd), row_x(torso, y_, sd)
        return x_ is not None and t_ is not None and abs(x_ - t_) < 0.5

    tips = hem_tips(torso, float(rig.geometry["armpit_y"]))
    if not splitting._empty(tips):
        torso = op(torso, tips, pathops.PathOp.DIFFERENCE)
        drawn = [(sh if region in (ARM_L, ARM_R) or cut in ("line", "stroke") else op(sh, tips, pathops.PathOp.DIFFERENCE), paint, region, cut)
                 for sh, paint, region, cut in drawn]
    fills, flared = {}, None
    # (the small pieces on the torso a cut leaning in stops short of: shoulder_cuts)
    big = max([abs(sh.area) for sh, _, region, _ in drawn if region not in (ARM_L, ARM_R)] or [0.0])
    keep = None
    for sh, _, region, _ in drawn:
        if region not in (ARM_L, ARM_R) and abs(sh.area) < KEEP_SHARE * big:
            keep = sh if keep is None else op(keep, sh, pathops.PathOp.UNION)
    cuts, below = shoulder_cuts(rig.geometry, torso, outlines, fills, keep=keep)
    # a side set in with no piece that is the side all the way down from the armpit to fill it (a drawn line or stripes
    # along it, top008): read as before (its line moved alone bent the shoulder's cut there)
    ay_ = float(rig.geometry["armpit_y"])
    filled = {sd for sd, (_, y_) in fills.items() if any(c not in ("line", "stroke") and
              all(outermost(shape, sd, r_) for r_ in np.arange(ay_ + PIT_DOWN, y_ + 0.01, 1.0))
              for shape, _, region, c in drawn if region not in (ARM_L, ARM_R))}
    mid_x = rig.geometry["torso_x"]
    # (a long sleeve's crease only: a short one's ends by its hem, SEAM_BLEND under the armpit at most, top022)
    stepped = {sd: side_step(torso, mid_x, -1 if sd == "L" else 1, ay_)
               for sd, c_ in armpit_creases(drawn, mid_x, ay_).items() if c_[1][1] > ay_ + SEAM_BLEND}
    stepped = {sd: y_ for sd, y_ in stepped.items() if y_}
    filled -= set(stepped)
    if filled != set(fills):
        fills = {}
        cuts, below = shoulder_cuts(rig.geometry, torso, outlines, fills, filled, keep=keep)
    # side seams: with the studio's armpit fills not drawn (drawn_paths), each side from the shoulder's cut (where it
    # was: moved, the torso's paint on the arm changed and the rest pose with it, top007's raglan seam) on down to the
    # side as drawn SEAM_BLEND under the armpit: the notch inside that filled, a bump past it trimmed. Below, as drawn
    seams = {}
    # (only an outfit the studio drew such a fill for: what replaces it. A sleeveless top's side, top026's, as before)
    had_web = any(el.get("data-region") == "web" for part in rig.parts if part["name"] in owned and "~" not in part["name"]
                  for el in ET.parse(ROOT / part["svg"]).getroot().iter(f"{NS}path"))
    if had_web:
        shoulder_cuts(rig.geometry, torso, outlines, {}, set(fills), seams, keep)
    for sd, (pit, slope, top) in seams.items():
        if sd in fills:
            continue
        sign = -1 if sd == "L" else 1
        step = stepped.get(sd)
        fit = side_line(torso, mid_x, sign, *((step, step + SEAM_BLEND) if step else (ay_ + SEAM_FIT_FROM, ay_ + SIDE_FIT)))
        if fit is None:
            continue

        def dev(y_, x_of):  # the side off a line there (+ out), or None
            xs = row_xs(torso, y_)
            xs = xs[(xs - mid_x) * sign > 0]
            return (float(xs.max() if sign > 0 else xs.min()) - x_of(y_)) * sign if len(xs) else None
        fit_x = lambda y_: float(np.polyval(fit, y_))
        cut_x = lambda y_: float(pit[0] + slope * (ay_ - y_))
        # down to where the side is on its own line again (a short sleeve's side set out under it for a few px)
        rows_ = [(y_, dev(y_, fit_x)) for y_ in np.arange(ay_ + 0.5, ay_ + SIDE_FIT / 2 + 0.01, 0.5)]
        y_lo = step or ay_ + SEAM_FIT_FROM
        for y_, d_ in rows_:
            if not step and d_ is not None and abs(d_) > EDGE_TOL:
                y_lo = max(y_lo, y_ + 1.0)
        # the side from the cut on to its own line a smooth curve (on each line's slope at its ends): a straight piece
        # between them turned 2-3° at each end, a kink the outline check finds (top009, top018)
        y_lo = max(y_lo, ay_ + SEAM_BLEND)
        # (onto the side as drawn there, on its slope there: onto the fitted line, a drawn side off it by a little turned
        # where the curve met it, top007. Leaving the cut on the side's own slope: the turn from the cut's slope stays
        # a corner at the armpit, as before; turned along the curve, it read as a bent side there, top009)
        side_at = lambda y_: fit_x(y_) + sign * (dev(y_, fit_x) or 0.0)
        lo = np.array([side_at(y_lo), y_lo])
        h_, m0, m1 = y_lo - ay_, float(fit[0]), float(fit[0]) if step else (side_at(y_lo + 1.5) - side_at(y_lo - 1.5)) / 3.0

        def seg_x(y_):
            t = (y_ - ay_) / h_
            return float((2 * t ** 3 - 3 * t ** 2 + 1) * pit[0] + (t ** 3 - 2 * t ** 2 + t) * h_ * m0 +
                         (-2 * t ** 3 + 3 * t ** 2) * lo[0] + (t ** 3 - t ** 2) * h_ * m1)
        # (the long one's points over a lab unit apart: the page puts none of its own between nearer ones, v2HemPieces, and
        # the side stood out in a tick there)
        curve = [(seg_x(y_), y_) for y_ in np.linspace(ay_, y_lo, 8 if step else 25)]
        if max([d_ for y_ in np.arange(ay_ + 0.5, y_lo + 0.01, 0.5) if (d_ := dev(y_, seg_x)) is not None] or [0]) > SEAM_BUMP * (2 if step else 1):
            continue
        trim = splitting._polygon([*curve, (lo[0] + sign * FAR, y_lo), (pit[0] + sign * FAR, ay_)])
        # (not past a line drawn along the side: a line is never cut along its length, and left whole it stood out
        # past the side, a grey streak: top025's seam under the short sleeve. That side as before)
        # (but one that is the crease by the armpit is taken off the torso and drawn by the page: armpit_creases, the
        # sweaters' long ones, top035: left as cut along the sleeve, the side stepped at the crease's end)
        if any(c_ in ("line", "stroke") and abs(op(s_, trim, pathops.PathOp.INTERSECTION).area) > 0.2 * abs(s_.area)
               for s_, _, _, c_ in drawn) and sd not in armpit_creases(drawn, mid_x, ay_):
            continue
        below[sd] = (trim, True)
        # the notch filled up as far as the torso's paint is near the cut (a slit between the side and the shoulder's
        # piece, top001, the studio's fill had covered it); not up a row with none within SEAM_DEPTH of the cut (a
        # raglan's seam turning in: a strip of the shirt stood under the raised sleeve, top023)
        reach = ay_
        for y_ in np.arange(ay_, top[1], -0.25):
            x_ = cut_x(y_)
            strip = splitting._polygon([(x_ - sign * SEAM_DEPTH, y_ - 0.05), (x_, y_ - 0.05), (x_, y_ + 0.05),
                                        (x_ - sign * SEAM_DEPTH, y_ + 0.05)])
            painted = abs(op(strip, torso, pathops.PathOp.INTERSECTION).area) / (SEAM_DEPTH * 0.1)
            if painted < 0.05:
                break
            reach = y_
        up_ = np.array([cut_x(reach), reach])
        band = splitting._polygon([up_, *curve, *[(x_ - sign * SEAM_DEPTH, y_) for x_, y_ in reversed(curve)],
                                   (up_[0] - sign * SEAM_DEPTH, reach)])
        notch = op(band, torso, pathops.PathOp.DIFFERENCE)
        if splitting._empty(notch):
            continue
        over = notch.transform()
        over.stroke(FILL_OVER * 2, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
        over.convertConicsToQuads()
        fills[sd] = (op(op(notch, over, pathops.PathOp.UNION), band, pathops.PathOp.INTERSECTION), y_lo)
    kept = torso
    for c in cuts.values():
        kept = op(kept, c, pathops.PathOp.DIFFERENCE)
    near = kept.transform()
    near.stroke(LINE_NEAR * 2, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    near.convertConicsToQuads()
    near = op(near, kept, pathops.PathOp.UNION)

    outline = pathops.Path()  # all the shirt draws
    for s_, _, _, _ in drawn:
        outline = op(outline, s_, pathops.PathOp.UNION)
    under_top = half_plane(np.array([0.0, outline.bounds[1]]), np.array([0.0, 1.0]), 1)  # below the shirt's highest point
    # each sleeve (its base: the region's piece, data-cut "piece") cut at the elbow, with what it is drawn on with: a
    # round cap at the elbow, its width at the elbow carried up to the shoulder joint, a round cap at the shoulder
    sleeve, sleeves = {}, {}
    for side, region in (("L", ARM_L), ("R", ARM_R)):
        own = [(s, c) for s, _, r, c in drawn if r == region and c != "line"]
        base = next((s for s, c in own if c == "piece"), max((s for s, _ in own), key=lambda s: abs(s.area), default=None))
        if base is None:
            continue
        a = arms[side]
        s, e, h = (np.asarray(a[k], float) for k in ("shoulder", "elbow", "hand"))
        axis = (h - s) / np.linalg.norm(h - s)
        up_half, fore_half = half_plane(e, axis, -1), half_plane(e, axis, 1)
        at_elbow = span_across(base, e, axis)
        sl = {"e": e, "s": s, "h": h, "axis": axis, "up": up_half, "fore": fore_half, "base": base, "cap": None, "strip": None}
        if at_elbow:
            sl["cap"] = circle(*at_elbow)
            sleeves[side] = {"middle": lab(at_elbow[0]), "half": at_elbow[1] * LAB[0],
                             **sleeve_line(op(base, fore_half, pathops.PathOp.INTERSECTION), e, h, axis)}
            # the sleeve whole up to the shoulder: its width at the elbow carried up the arm. The studio's cut
            # (regions.py) leaves the sleeve's inner top on the torso, down from the shoulder to the armpit, and an
            # arm raised showed a notch under it. At rest this lies under the torso, drawn over the arm
            mid_e, half_e = at_elbow
            n = np.array([-axis[1], axis[0]])
            reach = mid_e - axis * np.linalg.norm(e - s)  # to the shoulder joint: higher showed over the shoulder
            sl["strip"] = splitting._polygon([mid_e + n * half_e, mid_e - n * half_e, reach - n * half_e, reach + n * half_e])
            sl["half"], sl["mid"] = half_e, mid_e
            edges = upper_edges(base, e, s, h, n, torso)
            if edges:
                # the strip along the sleeve's own edges, carried on straight to the shoulder joint: at the elbow's
                # width it met the drawn sleeve (0.6px wider up the arm, top001) in a kink and a step under the arm
                # raised (베이직). And nothing of the upper arm past its inner edge: the shoulder's part of the torso
                # stuck out under the arm by the armpit. One straight line under the sleeve, cuff to body
                (lo, hi), ends = edges
                P = lambda t, d: e + (s - e) * t + n * (d[0] + d[1] * t)  # noqa: E731
                sl["strip"] = splitting._polygon([P(0, hi), P(0, lo), P(1, lo), P(1, hi)])
                # those edges for the page's round at a bent elbow (elbowFillet): each through the elbow's cut (t 0),
                # up to the shoulder (t 1) and down to the hand (t -1)
                for key, k in (("edgeLo", lo), ("edgeHi", hi)):
                    sleeves[side][key] = [lab(P(0, k)), lab(P(1, k)), lab(P(-1, k))]
                if sleeves[side].get("narrowest", FAR) < skin_half - 0.1:  # (the skin arm itself measures a hair under)
                    # narrower than the arm: measured where the body hides its inner edge. Its axis and half width by
                    # its two edges' lines instead: laid 4° off and widened 29% on the left, 11% on the right, the
                    # sleeves were unlike and the hands off their middles (top018)
                    q0, q1 = (np.array(sleeves[side][key]) for key in ("edgeLo", "edgeHi"))
                    d_ = (q0[2] + q1[2] - q0[0] - q1[0]) / 2
                    n_ = np.array([-d_[1], d_[0]]) / np.hypot(*d_)
                    sleeves[side]["foreDir"] = float(np.degrees(np.arctan2(d_[1], d_[0])))
                    sleeves[side]["narrowest"] = float(min(abs((q0[i] - q1[i]) @ n_) for i in (0, 2)) / 2)
                    sl["hidden"] = True
                body_side = n @ (np.array([rig.geometry["torso_x"], e[1]]) - e) > 0
                inner, sign = (hi, 1) if body_side else (lo, -1)
                a, b = P(0, inner), P(UPPER_PAST, inner)
                sl["past"] = splitting._polygon([a, b, b + n * sign * FAR, a + n * sign * FAR])
                # and the forearm's sleeve between them from where an edge stops running straight down to the elbow:
                # the studio's cut took a little off its inner edge by the elbow (top016), a notch under the arm
                t_end = min(ends)
                if t_end < 0:
                    sl["fore_fill"] = splitting._polygon([P(t_end, hi), P(t_end, lo), P(0, lo), P(0, hi)])
                    # there the sleeve is the fill alone: the studio's cut along the body stood out of it too (top016's
                    # step at the hem band's top, a tooth under the forearm raised)
                    a0, a1 = e + (s - e) * t_end, e
                    sl["fore_slab"] = splitting._polygon([a0 + n * FAR, a0 - n * FAR, a1 - n * FAR, a1 + n * FAR])
                elif t_end > 0:
                    # both edges straight on up the upper arm: the upper sleeve that far is the strip alone. Drawn a
                    # hair past the lines there, its corner at the elbow's cut met the bent elbow's round (touching
                    # the lines) in a kink (top001, 동작01)
                    a0, a1 = e, e + (s - e) * min(t_end, 1.0)
                    sl["upper_slab"] = splitting._polygon([a0 + n * FAR, a0 - n * FAR, a1 - n * FAR, a1 + n * FAR])
                # the shoulder's round between the lines, as wide as they are apart: from the sleeve drawn, it met
                # them in a kink under the arm raised (동작03)
                t1 = 1.0 - 1.0 / np.linalg.norm(s - e)
                mid = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2)
                # (its radius square to them: across the arm, as they slant, it stood past them by the joint)
                c = P(t1, mid)
                off = lambda a, b: abs((b - a) @ np.array([-(c - a)[1], (c - a)[0]])) / np.linalg.norm(b - a)  # noqa: E731
                sl["shoulder"] = (c, min(off(P(0, k), P(1, k)) for k in (lo, hi)))
        else:
            # a sleeve ending above the elbow (a short sleeve): drawn on straight to the shoulder joint as a long one's
            # strip is, along its outer edge and its own inner edge, or (that hidden under the body but a hair by the
            # cuff) a line as the outer edge slants from the cuff's inner corner. As drawn, the studio's cut along the
            # body was its inner edge, and met the sleeve's own by the cuff in a kink, a knob at the cuff under the arm
            # raised (top022, top030) and a step under it (top010)
            n = np.array([-axis[1], axis[0]])
            ts, rows = edge_rows(base, e, s, h, n, torso)
            raw = edge_rows(base, e, s, h, n)[1]
            k_in = 1 if n @ (np.array([rig.geometry["torso_x"], e[1]]) - e) > 0 else 0
            out_run = straight_run(ts, rows[:, 1 - k_in])
            have = [np.flatnonzero(~np.isnan(raw[:, k])) for k in (0, 1)]
            if out_run is not None and all(len(x) for x in have):
                c_out = out_run[2]
                in_run = straight_run(ts, rows[:, k_in])
                if in_run is not None:
                    c_in = in_run[2]
                else:
                    i0 = have[k_in][0]
                    c_in = (float(raw[i0, k_in] - c_out[1] * ts[i0]), c_out[1])
                # its inner edge no farther out at the cuff than its outer edge or the skin arm's (as the page lays it:
                # on the joints' line, SLEEVE_OVER past it each side): drawn flaring out to the body, the sleeve stood
                # off the arm under it, its lower side bigger (top003, top027). Pulled in on a line along the outer edge,
                # every paint of the sleeve cut there (sl["trim"])
                i0_ = have[k_in][0]
                at_cuff = lambda c_: abs(c_[0] + c_[1] * ts[i0_])  # noqa: E731
                reach_ = max(at_cuff(c_out), skin_half / LAB[0])
                if at_cuff(c_in) > reach_ + SLEEVE_FIT_TOL:
                    sg = np.sign(c_in[0] + c_in[1] * ts[i0_])
                    c_in = (float(sg * reach_ - c_out[1] * ts[i0_]), c_out[1])
                    P_ = lambda t, d: e + (s - e) * t + n * (d[0] + d[1] * t)  # noqa: E731
                    # (down to the elbow: on to the hand it cut a glove's inner side too, setup045, setup049)
                    a_, b_ = P_(0.0, c_in), P_(2.0, c_in)
                    sl["trim"] = splitting._polygon([a_, b_, b_ + n * sg * FAR, a_ + n * sg * FAR])
                    base = op(base, sl["trim"], pathops.PathOp.DIFFERENCE)
                    sl["base"] = base
                    raw = edge_rows(base, e, s, h, n)[1]
                    have = [np.flatnonzero(~np.isnan(raw[:, k])) for k in (0, 1)]
                lo, hi = (c_in, c_out) if k_in == 0 else (c_out, c_in)
                P = lambda t, d: e + (s - e) * t + n * (d[0] + d[1] * t)  # noqa: E731
                # (from the cuff's lower corner, cut along the line through its two corners: its hem as drawn. From above
                # both, the drawn inner edge between met it in a tooth, top030)
                t0 = min(ts[x[0]] for x in have)
                corner = [P(ts[x[0]], (float(raw[x[0], k]), 0.0)) for k, x in enumerate(have)]
                if t0 < 1.0:
                    # (each edge's line met with the line through the cuff's corners)
                    hem_d = corner[1] - corner[0]

                    def on_hem(d):
                        A = np.column_stack([(s - e) + n * d[1], -hem_d])
                        t_, _ = np.linalg.solve(A, corner[0] - e - n * d[0])
                        return P(t_, d)
                    # (up to the shoulder's round's middle: on to the joint, its corner stood a hair out of the round,
                    # a kink under the arm raised high, 동작03)
                    t1 = 1.0 - 1.0 / np.linalg.norm(s - e)
                    sl["strip"] = splitting._polygon([on_hem(hi), on_hem(lo), P(t1, lo), P(t1, hi)])
                    sl["half"] = abs((hi[0] + hi[1] * t0) - (lo[0] + lo[1] * t0)) / 2  # (a pattern swept across it)
                    sign = 1 if k_in == 1 else -1
                    a_, b_ = P(t0, c_in), P(UPPER_PAST, c_in)
                    sl["past"] = splitting._polygon([a_, b_, b_ + n * sign * FAR, a_ + n * sign * FAR])
                    c = P(t1, ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2))
                    off = lambda a, b: abs((b - a) @ np.array([-(c - a)[1], (c - a)[0]])) / np.linalg.norm(b - a)  # noqa: E731
                    sl["shoulder"] = (c, min(off(P(0, k), P(1, k)) for k in (lo, hi)))
        rim = base.transform()  # (the sleeve's edge, TIP_NEAR each way: a stripe's tip on the torso touches it)
        rim.stroke(TIP_NEAR * 2, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
        rim.convertConicsToQuads()
        sl["rim"] = rim
        sleeve[side] = sl
        if sl["cap"] is not None and side in sleeves:
            # the elbow's round (the page's, at a bent elbow) in the paint the sleeve shows there: the last drawn
            # opaque paint over all of the sleeve by the elbow. In the base's, a colour drawn over the whole sleeve
            # left a crescent of the base's at the elbow bent (top021's dark under grey, top013's pink under cream)
            by = op(base, sl["cap"], pathops.PathOp.INTERSECTION)
            for s_, paint_, r_, c_ in drawn:
                if r_ != region or c_ == "line" or s_ is base or float(paint_.get("fill-opacity", 1)) * float(paint_.get("opacity", 1)) < 1:
                    continue
                if abs(op(s_, by, pathops.PathOp.INTERSECTION).area) >= ELBOW_COVER * abs(by.area):
                    sleeves[side]["paint"] = {k: v for k, v in paint_.items() if k in ("fill", "data-color")}

    def arm_piece(sd, shape, is_base, cover=False):
        """{half: shape} of a sleeve's path: cut at the elbow ("upper", "fore"), the base drawn on with its strip,
        and each half's round cap past the cut ("upperCap", "foreCap"; the base plain, a pattern carried on as drawn
        there, swept across the arm into the strip). The page lays a cap past the cut as the other half is laid
        (v2Placed): the forearm's sleeve is stretched to this body's forearm from the elbow, and a straight arm's
        stripes in the cap over it missed the forearm's (top005, 베이직). Mirrored across the cut, they made a V."""
        sl = sleeve[sd]
        I, U = pathops.PathOp.INTERSECTION, pathops.PathOp.UNION
        if sl.get("trim") is not None:
            shape = op(shape, sl["trim"], pathops.PathOp.DIFFERENCE)
        upper, fore = op(shape, sl["up"], I), op(shape, sl["fore"], I)
        cap, upper_cap, fore_cap = sl["cap"], pathops.Path(), pathops.Path()
        if is_base:
            if sl.get("fore_fill") is not None and not splitting._empty(fore):
                fore = op(op(fore, sl["fore_slab"], pathops.PathOp.DIFFERENCE), sl["fore_fill"], U)
            # no round at the elbow: the page fills a bent elbow's outside with a round touching both halves' edges
            # (rigSvg, elbowFillet). A circle on the elbow met edges not as wide as it, nor parallel to the arm, in a
            # kink (7°) or a tooth, or left the cut's corner out bent far (top016)
            if sl["strip"] is not None and not splitting._empty(upper):
                if sl.get("upper_slab") is not None:
                    upper = op(upper, sl["upper_slab"], pathops.PathOp.DIFFERENCE)
                upper = op(upper, sl["strip"], U)
            if not splitting._empty(upper):
                top = sl.get("shoulder") or span_across(upper, sl["s"] + sl["axis"] * 1.0, sl["axis"])
                if top:  # the shoulder: round under the torso, so the arm turning out shows no corner
                    # (not above the shirt's highest point: an off-shoulder top's band had a bump on each shoulder
                    # standing up over its straight top, at rest too (top017). Cut to what the shirt draws, a raised
                    # arm's shoulder showed a notch past its slope (top018))
                    upper = op(upper, op(circle(top[0], top[1]), under_top, I), U)
            return {"upper": upper, "fore": fore}
        if cover and sl.get("fore_fill") is not None and not splitting._empty(fore):
            # a paint over the whole sleeve (its colour drawn over the base: top013's cream) takes the base's fill along
            # the forearm's inner edge too: else the base's fill showed past it, a pink tab off the forearm (기본 대기)
            fore = op(op(fore, sl["fore_slab"], pathops.PathOp.DIFFERENCE), sl["fore_fill"], U)
        if not cover and cap is not None and sl["strip"] is not None and not splitting._empty(upper):
            # a short sleeve drawn over a long one (top015's purple over its grey): drawn on with the long one's strip
            # from its own cuff up. The long one's strip, straight up to the shoulder, stood out under it by the armpit
            e, s_, h, ax = sl["e"], sl["s"], sl["h"], sl["axis"]
            n = np.array([-ax[1], ax[0]])
            ts, raw = edge_rows(shape, e, s_, h, n)
            have = [np.flatnonzero(~np.isnan(raw[:, k])) for k in (0, 1)]
            if all(len(x) for x in have) and min(ts[x[0]] for x in have) > 0 and all(ts[x[-1]] >= 1.0 - 2 * EDGE_STEP for x in have):
                i0 = max(x[0] for x in have)
                b_raw = edge_rows(sl["base"], e, s_, h, n)[1][i0]
                if raw[i0, 0] <= b_raw[0] + OVER_ACROSS and raw[i0, 1] >= b_raw[1] - OVER_ACROSS:  # (all across it there)
                    P_ = lambda t, d: e + (s_ - e) * t + n * d  # noqa: E731
                    c0, c1 = (P_(ts[x[0]], raw[x[0], k]) for k, x in enumerate(have))
                    hd = (c1 - c0) / np.linalg.norm(c1 - c0)
                    up_ = np.array([-hd[1], hd[0]])
                    up_ = up_ if up_ @ (s_ - e) > 0 else -up_
                    above = splitting._polygon([c0 - hd * FAR, c1 + hd * FAR, c1 + hd * FAR + up_ * FAR, c0 - hd * FAR + up_ * FAR])
                    upper = op(upper, op(sl["strip"], above, I), U)
        if cover and cap is None and sl["strip"] is not None and not splitting._empty(upper):
            # a short sleeve's paint over all of it drawn on with its strip too: the base under it (top023's yellow
            # under its blue) showed past it, a wedge under the arm raised. And with the base's round at the shoulder
            # (without, the strip's end met the base's round in a kink, 동작03)
            upper = op(upper, sl["strip"], U)
            if sl.get("shoulder"):
                upper = op(upper, op(circle(*sl["shoulder"]), under_top, I), U)
        if cap is not None:  # a stripe across the elbow: plain in the caps it broke off at the cut (top005)
            # (each from CAP_OVER back over its own half: met at the cut, the base under it showed through between
            # them, a line across the elbow (top021's dark under its grey))
            e, ax = sl["e"], sl["axis"]
            upper_cap = op(shape, op(cap, half_plane(e - ax * CAP_OVER, ax, 1), I), I)
            fore_cap = op(shape, op(cap, half_plane(e + ax * CAP_OVER, ax, -1), I), I)
        if sl["strip"] is not None and cap is not None and not splitting._empty(upper) and (is_base or item not in PATCHED):
            # the strip up to the shoulder past where the sleeve is drawn: the pattern carried across the arm into it
            # (a long sleeve's. A short sleeve's strip lies by its drawn edges, under the body but by the cuff: its cuff
            # line carried across there, a dark tab at the cuff's inner corner (top011))
            extra = op(sl["strip"], op(sl["base"], sl["up"], I), pathops.PathOp.DIFFERENCE)
            if not splitting._empty(extra):
                n = np.array([-sl["axis"][1], sl["axis"][0]])
                # (only what the sleeve shows along the strip's edge, SWEEP_EDGE wide: a stripe across the arm goes on
                # into it, a line along the arm (a check's) is not copied across. The whole pattern carried across in
                # steps put a comb of copies of a check's lines by the armpit (top032))
                rim = extra.transform()
                rim.stroke(SWEEP_EDGE * 2, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, 4)
                rim.convertConicsToQuads()
                # (into the base's round at the shoulder too: cut at the strip's end, a stripe carried on to the
                # armpit ended there in a round notch, top008's)
                reach_in = extra
                if sl.get("shoulder"):
                    reach_in = op(op(extra, op(circle(*sl["shoulder"]), under_top, I), U),
                                  op(sl["base"], sl["up"], I), pathops.PathOp.DIFFERENCE)
                reach_edge = reach_in
                if sl.get("past") is not None:
                    # (and on over the sleeve's own paint up to its inner edge, STRIPE_TO_EDGE in from it: the stripe's
                    # end past it left on the torso (left out, is_tip), the stripe stopped short of the edge, a wedge of
                    # the base under the armpit and its corner a tab, top008's)
                    edge_in = sl["past"].transform()
                    edge_in.stroke(STRIPE_TO_EDGE * 2, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, 4)
                    edge_in.convertConicsToQuads()
                    reach_edge = op(reach_in, op(op(edge_in, sl["strip"], I), sl["past"], pathops.PathOp.DIFFERENCE), U)
                near_rim = extra.transform()
                near_rim.stroke(BAND_NEAR * 2, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, 4)
                near_rim.convertConicsToQuads()
                # each stripe carried on along its own lines, not square across the arm: a stripe drawn slanted met its
                # carried part in a bend by the armpit (top021's, top031's band)
                for band in contours_of(upper):
                    edge = op(band, rim, I)
                    # (not a slice along the strip's end, a line along the arm met there: carried across, a line of its own, top032)
                    for c in contours_of(edge):
                        at = np.array([q for _, qs in c for q in qs])
                        if np.ptp(at @ sl["axis"]) < SWEEP_EDGE * 1.5 < np.ptp(at @ n):
                            edge = op(edge, c, pathops.PathOp.DIFFERENCE)
                    if splitting._empty(edge):
                        continue
                    d = band_dir(band, n, near_rim, rim)
                    reach = 2 * sl["half"] / max(abs(float(d @ n)), 0.5)
                    span_ = band_span(band, d, near_rim, rim) if d is not n else None
                    if span_ is not None:
                        # (between its own two edges, straight on: copies of its slice by the edge carried its end's
                        # shape on, a tab over the edge and a saw along the other, top008's)
                        m_ = np.array([-d[1], d[0]])
                        t0 = float(np.mean([q for c_ in edge.contours for _, qs in c_ for q in qs], axis=0) @ d)
                        P_ = lambda t, u: d * t + m_ * u  # noqa: E731
                        run = splitting._polygon([P_(t0 - reach, span_[0]), P_(t0 + reach, span_[0]),
                                                  P_(t0 + reach, span_[1]), P_(t0 - reach, span_[1])])
                        # (only a stripe: between its edges by the strip, as far along as it is drawn there, all its own
                        # paint. A check's lines across the arm read as one span from its first to its last, the
                        # sleeve's edge painted along, top032)
                        ts_ = [float(q @ d) for a_, b_ in band_segments(band, near_rim, rim) for q in (a_, b_)]
                        own = splitting._polygon([P_(min(ts_), span_[0]), P_(max(ts_), span_[0]),
                                                  P_(max(ts_), span_[1]), P_(min(ts_), span_[1])])
                        by_ = op(op(own, near_rim, I), rim, pathops.PathOp.DIFFERENCE)
                        if abs(by_.area) > 1e-3 and abs(op(band, by_, I).area) >= STRIPE_FULL * abs(by_.area):
                            upper = op(upper, op(run, reach_edge, I), U)
                            continue
                    swept = edge.transform()
                    for t in np.arange(-reach, reach + SWEEP_EDGE / 2, SWEEP_EDGE / 2):
                        try:  # (a step skiaops cannot join: the next ones cover it, SWEEP_EDGE / 2 apart)
                            swept = op(swept, edge.transform(1, 0, 0, 1, *(d * t)), U)
                        except pathops.PathOpsError:
                            continue
                    upper = op(upper, op(swept, reach_in, I), U)
        return {"upper": upper, "fore": fore, "upperCap": upper_cap, "foreCap": fore_cap}

    def side_of(shape):
        b = shape.bounds
        return "L" if (b[0] + b[2]) / 2 < rig.geometry["torso_x"] else "R"

    # all of the torso and below it: a notch's fill goes no higher than the torso's top edge (an off-shoulder band's
    # slanted top, top017: the fill's level top stood a step over it)
    under_torso = torso.transform()
    for k in range(1, 60):
        under_torso = op(under_torso, torso.transform(1, 0, 0, 1, 0, 2.0 * k), pathops.PathOp.UNION)

    def torso_hull(sd, y_):  # (the notch only down to that row)
        return op(splitting._polygon([(-FAR, -FAR), (FAR * 2, -FAR), (FAR * 2, y_ + 0.5), (-FAR, y_ + 0.5)]), under_torso,
                  pathops.PathOp.INTERSECTION)

    pieces = []
    for shape, paint, region, cut in drawn:
        if cut in ("line", "stroke"):
            # a drawn line is never cut along its length (docs/outfit-regions.md): each line goes whole, with the
            # torso if it lies mostly on it or along its side (top016's seams: the studio gave the left one to the arm,
            # and it hung off the sleeve turning), else with its arm's half it lies more on
            for c in contours_of(shape):
                if abs(op(c, near, pathops.PathOp.INTERSECTION).area) >= abs(c.area) / 2 or side_of(c) not in sleeve:
                    pieces.append({"bone": "torso", "d": c, **paint, "_line": cut})
                    continue
                sd = side_of(c)
                sl = sleeve[sd]
                on_up = abs(op(c, sl["up"], pathops.PathOp.INTERSECTION).area)
                pieces.append({"bone": ("upper" if on_up >= abs(c.area) / 2 else "fore") + sd, "d": c, **paint, "_line": cut})
            continue
        if region not in (ARM_L, ARM_R):
            # a sleeve's stripe's tip the studio left on the torso, past the sleeve's inner edge (a sliver along it,
            # touching the sleeve): left out. On the torso, it stood alone by the armpit, a white tick, the sleeve gone
            # with the arm (top008, top020)
            if cut != "line" and is_tip(shape):
                if any(
                        not splitting._empty(op(shape, sl_["rim"], pathops.PathOp.INTERSECTION)) for sl_ in sleeve.values()):
                    continue
            # a side set in under the armpit: its notch filled with the piece that is the side below it (side_fills),
            # put on what the torso keeps after the shoulder's cut (the cut stays where it was: from the side moved
            # out, the shoulder's piece that closed the armpit's corner went, and the backdrop showed up into it)
            # (only a piece that is the side all the way down from the armpit: a side with a drawn line or stripes
            # along it, top008's, was cut across by the fill)
            ay_ = float(rig.geometry["armpit_y"])
            to_fill = [op(fill, torso_hull(sd, y_), pathops.PathOp.INTERSECTION) for sd, (fill, y_) in fills.items()
                       if all(outermost(shape, sd, r_) for r_ in np.arange(ay_ + PIT_DOWN, y_ + 0.01, 1.0))]
            for b, every in below.values():
                if every:
                    shape = op(shape, b, pathops.PathOp.DIFFERENCE)
            # what each piece is, for the page's 조각 card (parts_edit.js kindOf; the drawing reads none of it): the
            # torso's own face's shoulder gone with the arm ("shoulder"; a pattern over the shoulder stays a pattern)
            shoulder = {"part": "shoulder"} if cut == "piece" else {}
            for sd, cut_ in cuts.items():
                sh = op(shape, cut_, pathops.PathOp.INTERSECTION)
                if (sd not in sleeve or not shoulder) and not splitting._empty(sh) and \
                        abs(sh.area) / max(sh.bounds[3] - sh.bounds[1], 1e-6) < SLIVER:
                    # (a sleeveless top's edge past the side's line, no sleeve on it: left out, the side straight. On the
                    # arm it stood up off the shoulder as a sliver (top029); kept on the torso, its side as drawn met the
                    # hem's bend in a step under the armpit (동작02). A sleeve drawn on the torso (top026's) goes.
                    # Over a sleeve, a face's edge on the body past the line (a raglan's cream front, top004, top007):
                    # on the arm, a white line under the sleeve)
                    # The torso's own side widening up to the shoulder (a vest's, top014, top029): the torso's, as drawn
                    # (a face from over the shoulder to under the armpit: a collar's band, top035, or a pattern across the
                    # chest, top036, out to the side was taken for it)
                    sb, tb = sh.bounds, shape.bounds
                    face = tb[1] < float(arms[sd]["shoulder"][1]) and tb[3] > ay_
                    if face and sb[3] - sb[1] > FLARE_TALL and (sb[0] - tb[0] < 0.1 if sd == "L" else tb[2] - sb[2] < 0.1):
                        flared = paint
                        continue
                    if tb[3] < float(arms[sd]["shoulder"][1]) and tb[1] - torso.bounds[1] < COLLAR_DOWN:
                        continue  # (a collar's band on to the shoulder's edge: whole, as drawn; cut, it ended upright, top035)
                    shape = op(shape, cut_, pathops.PathOp.DIFFERENCE)
                    continue
                if not splitting._empty(sh):
                    pieces.append({"bone": "upper" + sd, "d": sh, **paint, **shoulder, **({} if sd in sleeve else {"_short": True})})
                shape = op(shape, cut_, pathops.PathOp.DIFFERENCE)
            for f_ in to_fill:
                shape = op(shape, f_, pathops.PathOp.UNION)
            if float(paint.get("fill-opacity", 1)) * float(paint.get("opacity", 1)) == 1:
                for c in shape.contours:  # (a crumb the cuts left by the shoulder: a white tick on top004's)
                    if abs(c.area) < CRUMB and c.bounds[1] < ay_ + 10 and len(list(shape.contours)) > 1:
                        shape = op(shape, c, pathops.PathOp.DIFFERENCE)
            if not splitting._empty(shape):
                pieces.append({"bone": "torso", "d": shape, **paint})
            continue
        sd = "L" if region == ARM_L else "R"
        if sd not in sleeve:
            continue
        is_base = shape is sleeve[sd]["base"]
        if not is_base and float(paint.get("fill-opacity", 1)) * float(paint.get("opacity", 1)) < 1:
            shape = without_side_leg(shape, rig.geometry["torso_x"])
        base_ = sleeve[sd]["base"]
        cover = not is_base and abs(op(shape, base_, pathops.PathOp.INTERSECTION).area) >= COVER_SHARE * abs(base_.area)
        for half, part in arm_piece(sd, shape, is_base, cover).items():
            if not splitting._empty(part):
                # the base marked: the page keeps the patterns' caps past the elbow's cut on it (elbowFillet)
                flag = {"capPast": True} if half.endswith("Cap") else {"base": True} if is_base else {}
                pieces.append({"bone": half.replace("Cap", "") + sd, "d": part, **paint, **flag})
        if is_base and not splitting._empty(fore_part := arm_piece(sd, shape, True)["fore"]):
            # the forearm sleeve's outline, as the studio's front copies' (auto_rig.ARM_FRONT_LINE): the page draws it
            # behind the forearm come in front. Not round the elbow's cap: it showed a circle drawn on the elbow
            ring = fore_part.transform()
            ring.stroke(FRONT_LINE_WIDTH * 2, pathops.LineCap.BUTT_CAP, pathops.LineJoin.ROUND_JOIN, 4)
            ring.convertConicsToQuads()
            sl = sleeve[sd]
            if "mid" in sl:  # (a wristband or a glove alone has no elbow: setup050)
                ring = op(ring, circle(sl["mid"], sl["half"] + FRONT_LINE_ELBOW), pathops.PathOp.DIFFERENCE)
            pieces.append({"bone": "fore" + sd, "d": ring, "fill": "#000", "fill-opacity": str(FRONT_LINE_ALPHA),
                           "frontLine": True, "_line": "front"})
    # a see-through paint of the torso's lying past the torso's cloth over an arm's (a line down the sleeve's inner
    # edge drawn on the torso, top018's): left out. Left on the torso, the arm moved off, it was a grey line over the
    # backdrop by the side; gone with the arm, broken bits of a line over the sleeve
    see = lambda p: float(p.get("fill-opacity", 1)) * float(p.get("opacity", 1)) < 1  # noqa: E731
    cloth = {}
    for p in pieces:
        if not see(p) and not p.get("_line"):
            cloth[p["bone"]] = op(cloth.get(p["bone"], pathops.Path()), p["d"], pathops.PathOp.UNION)
    # (a drawn line's end too, of a line across the body: top018's pocket line reached the side's line over the
    # sleeve, past the torso's side once that was read off its cloth, and stood out past the side with the arm raised.
    # A line down the side is the side's outline, shown over the arms as it lies (outlineStrips), and a collar's line
    # at the shoulder's top (SHOULDER_TOP), out to the shoulder carried with the arm (top006's, 011's), stays whole)
    low = torso.bounds[1] + SHOULDER_TOP
    across = lambda b: b[2] - b[0] > b[3] - b[1] and b[1] > low  # noqa: E731
    for p in [p for p in pieces if p["bone"] == "torso" and see(p) and (not p.get("_line") or across(p["d"].bounds))]:
        out = op(p["d"], cloth.get("torso", pathops.Path()), pathops.PathOp.DIFFERENCE)
        for bone in ("upperL", "upperR", "foreL", "foreR"):
            on = op(out, cloth.get(bone, pathops.Path()), pathops.PathOp.INTERSECTION)
            if splitting._empty(on) or abs(on.area) < 1e-3:
                continue
            p["d"] = op(p["d"], on, pathops.PathOp.DIFFERENCE)
            out = op(out, on, pathops.PathOp.DIFFERENCE)
    # a see-through paint of the torso's carried on to the arm with the shoulder less what the sleeve's own of that paint
    # lays there: laid twice, it showed darker, a wedge by the armpit (top031's band)
    paint_of = lambda p: (p.get("fill"), p.get("fill-opacity"), p.get("opacity"))  # noqa: E731
    for p in pieces:
        if p["bone"].startswith("upper") and p.get("part") == "shoulder" and see(p) and not p.get("_line"):
            for q in pieces:
                if q is not p and q["bone"] == p["bone"] and not q.get("part") and paint_of(q) == paint_of(p):
                    p["d"] = op(p["d"], q["d"], pathops.PathOp.DIFFERENCE)
    for sd in [sd for sd in sleeve if sleeve[sd].get("hidden")]:
        parts = [p for p in pieces if p["bone"] == "upper" + sd and p.get("part") == "shoulder"]
        base_ = next(p["d"] for p in pieces if p["bone"] == "upper" + sd and p.get("base"))
        for p in parts:
            if not see(p):
                p["d"] = shoulder_filled(p["d"], base_, sd, float(sleeve[sd]["s"][1]) + SHOULDER_FILL)
    for p in pieces:  # nothing of the upper arm past the sleeve's inner edge (above)
        sd = p["bone"][-1]
        if p["bone"].startswith("upper") and not p.get("_line") and sleeve.get(sd, {}).get("past") is not None:
            p["d"] = op(p["d"], sleeve[sd]["past"], pathops.PathOp.DIFFERENCE)
    top_ = band_top(outline, [sl["s"] for sl in sleeve.values()]) if len(sleeve) == 2 else None
    for sd in sleeve if top_ is not None else ():
        ups = [p for p in pieces if p["bone"] == "upper" + sd]
        cloths = [p for p in ups if p.get("base") or (p.get("part") == "shoulder" and not see(p))]
        hem = next((p for p in ups if see(p) and not splitting._empty(p["d"])), None)
        if hem is not None and len(cloths) == 2:
            inner = sleeves[sd]["edgeHi" if sd == "R" else "edgeLo"][1][0]  # (lab px: the sleeve's inner edge at the joint)
            x_lab = inner + (BAND_IN if sd == "L" else -BAND_IN)
            x0_ = lab((0.0, 0.0))[0]
            band_on_arm(cloths, hem["d"], top_, (x_lab - x0_) / LAB[0], sd, sleeve[sd]["strip"])
            hem["band"] = True
    # a see-through line on the torso by its side under the armpit, short of the hem (the sleeve's inner edge drawn on
    # the body, top022's, top010's): left out. The torso's side is plain, as the drawing's bodies are; left on, it
    # stood by the side with the arm moved off, cut lengthwise by the side (동작02)
    ay_ = float(rig.geometry["armpit_y"])
    gone_lines = []
    for p in [p for p in pieces if p["bone"] == "torso" and see(p) and not p.get("outline")]:
        b_ = p["d"].bounds
        if b_[2] - b_[0] > SIDE_LINE_WIDE or b_[3] - b_[1] < SIDE_LINE_LONG or b_[3] > ay_ + SIDE_LINE_DOWN or b_[1] > ay_:
            continue
        mid_y = (b_[1] + b_[3]) / 2
        xs = row_xs(kept, mid_y)  # (the torso less the shoulders gone with the arms: its side there)
        if len(xs) and min(abs(xs.min() - b_[0]), abs(xs.max() - b_[2])) <= SIDE_LINE_NEAR:
            gone_lines.append((p["d"], -1 if abs(xs.min() - b_[0]) <= abs(xs.max() - b_[2]) else 1))
            p["d"] = pathops.Path()
    # (a stripe drawn up to the line, under it the body's paint: carried on out to the side, as the drawing's stripes
    # run to the body's edge. Ended at the line's inner edge, a sliver of the body's colour stood between, top024)
    face = body_piece(pieces)
    for line_, out_ in gone_lines:
        near_ = line_.transform()
        near_.stroke(SIDE_LINE_REACH * 2, pathops.LineCap.BUTT_CAP, pathops.LineJoin.MITER_JOIN, 4)
        near_.convertConicsToQuads()
        span = op(near_, line_, pathops.PathOp.UNION)
        for q in pieces:
            if q["bone"] != "torso" or q is face or q.get("_line") or see(q):
                continue
            edge_ = op(q["d"], near_, pathops.PathOp.INTERSECTION)
            if splitting._empty(edge_):
                continue
            swept = edge_.transform()
            b_ = span.bounds
            for dx in np.arange(0.0, b_[2] - b_[0] + SIDE_LINE_REACH, 0.2):
                swept = op(swept, edge_.transform(1, 0, 0, 1, out_ * dx, 0), pathops.PathOp.UNION)
            q["d"] = op(q["d"], op(op(swept, span, pathops.PathOp.INTERSECTION), face["d"], pathops.PathOp.INTERSECTION),
                        pathops.PathOp.UNION)
    # and no stripe of the torso's past its face's side under the armpit (its end past the side moved in by the side
    # seams, top024's right: a white tab past the body). Row by row where the face is: a hem band below it as drawn.
    # Only a band across the body (is_band: one piece of it across most of the torso's width on its middle row): an open
    # jacket's front is no face's pattern (top011), nor its two pockets in one path (top013)
    def is_band(sh):
        b_ = sh.bounds
        if b_[3] - b_[1] > BAND_THIN * (b_[2] - b_[0]):
            return False
        mid_ = (b_[1] + b_[3]) / 2  # (one piece of it across its middle row: two pockets in one path are no band)
        row_ = splitting._polygon([(-FAR, mid_ - 0.25), (FAR * 2, mid_ - 0.25), (FAR * 2, mid_ + 0.25), (-FAR, mid_ + 0.25)])
        body_ = op(kept, row_, pathops.PathOp.INTERSECTION)
        if splitting._empty(body_):
            return False
        across = max((c.bounds[2] - c.bounds[0] for c in contours_of(op(sh, row_, pathops.PathOp.INTERSECTION))), default=0)
        return across >= BAND_ACROSS * (body_.bounds[2] - body_.bounds[0])
    if face is not None:
        fb = face["d"].bounds
        bands = [q for q in pieces if q["bone"] == "torso" and q is not face and not q.get("_line") and not see(q)
                 and is_band(q["d"])]
        # (the face's side read off the rows no band lies on, straight on across those: under a stripe the face is
        # drawn narrower, hidden, and cut to it the stripe's end bit in, top024's right)
        under = [(q["d"].bounds[1] - SIDE_FILL_PAD, q["d"].bounds[3] + SIDE_FILL_PAD) for q in bands]

        def side_edge(sg):  # the face's side from the armpit's row down, [(x, y)], or None
            pts_ = []
            for y_ in np.arange(ay_, fb[3] + 0.01, PAST_SIDE_STEP):
                if any(a_ <= y_ <= b_ for a_, b_ in under):
                    continue
                xs_ = row_xs(face["d"], y_)
                xs_ = xs_[(xs_ - rig.geometry["torso_x"]) * sg > 0]
                if len(xs_):
                    pts_.append((float(xs_.max() if sg > 0 else xs_.min()), float(y_)))
            if len(pts_) < 2:
                return None
            # (a band down from the armpit's row: the side there carried straight up from below it)
            top_ = max(ay_, min([a_ for a_, b_ in under if b_ >= pts_[0][1] - PAST_SIDE_STEP * 2] + [pts_[0][1]]))
            if top_ < pts_[0][1]:
                k_ = np.polyfit([q[1] for q in pts_[:SIDE_UP_ROWS]], [q[0] for q in pts_[:SIDE_UP_ROWS]], 1)
                pts_.insert(0, (float(np.polyval(k_, top_)), float(top_)))
            return pts_
        edges_ = {sg: side_edge(sg) for sg in (-1, 1)}
        for sg, pts_ in edges_.items():
            if pts_ is None:
                continue
            outside = splitting._polygon([*pts_, (pts_[-1][0] + sg * FAR, pts_[-1][1]), (pts_[0][0] + sg * FAR, pts_[0][1])])
            for q in bands:
                q["d"] = op(q["d"], outside, pathops.PathOp.DIFFERENCE)
            # (the face too across a band's rows: a tip of it by the band's corner stood past the side, top024's)
            for a_, b_ in under:
                rows_ = splitting._polygon([(-FAR, a_), (FAR * 2, a_), (FAR * 2, b_), (-FAR, b_)])
                face["d"] = op(face["d"], op(outside, rows_, pathops.PathOp.INTERSECTION), pathops.PathOp.DIFFERENCE)
        # (above the armpit's row a band no farther out than the face: its corner stood out of the armpit's corner,
        # top024's right. The torso's shape there is the band's own end)
        above_ = splitting._polygon([(-FAR, -FAR), (FAR * 2, -FAR), (FAR * 2, ay_), (-FAR, ay_)])
        for q in bands:
            q["d"] = op(q["d"], op(above_, face["d"], pathops.PathOp.DIFFERENCE), pathops.PathOp.DIFFERENCE)
        # (and the face out to that line under them: nothing of the backdrop between a stripe and the body. Only a
        # strip in from the side, SIDE_FILL_IN: an open front's gap is no notch, top013)
        for sg, pts_ in edges_.items():
            if pts_ is None:
                continue
            inside = splitting._polygon([*pts_, *[(x_ - sg * SIDE_FILL_IN, y_) for x_, y_ in reversed(pts_)]])
            # (a band ending short of that line, its corner drawn round, carried on across to it: the face filled
            # there showed under its corner, a step, top024's left)
            in_kept = op(inside, op(kept, face["d"], pathops.PathOp.UNION), pathops.PathOp.INTERSECTION)
            for q in bands:
                edge_ = op(q["d"], inside, pathops.PathOp.INTERSECTION)
                if splitting._empty(edge_):
                    continue
                swept = edge_.transform()
                for dx in np.arange(0.2, SIDE_FILL_IN + 0.2, 0.2):
                    swept = op(swept, edge_.transform(1, 0, 0, 1, sg * dx, 0), pathops.PathOp.UNION)
                q["d"] = op(q["d"], op(swept, in_kept, pathops.PathOp.INTERSECTION), pathops.PathOp.UNION)
            for a_, b_ in under:
                rows_ = splitting._polygon([(-FAR, a_), (FAR * 2, a_), (FAR * 2, b_), (-FAR, b_)])
                face["d"] = op(face["d"], op(op(inside, rows_, pathops.PathOp.INTERSECTION),
                                             op(kept, rows_, pathops.PathOp.INTERSECTION), pathops.PathOp.INTERSECTION),
                               pathops.PathOp.UNION)
    # and a sleeve's paint left on the torso as a sliver by its side (the shoulder's cut through the sleeve's colour
    # drawn over the body's, top023's blue): left out, the side the body's own colour
    arm_paints = {paint_key(p) for p in pieces if p["bone"].startswith("upper") and not p.get("_line")}
    for p in [p for p in pieces if p["bone"] == "torso" and not p.get("_line") and not see(p) and paint_key(p) in arm_paints]:
        if p is body_piece(pieces) or not is_tip(p["d"]):
            continue
        b_ = p["d"].bounds
        xs = row_xs(kept, (b_[1] + b_[3]) / 2)
        if len(xs) and min(abs(xs.min() - b_[0]), abs(xs.max() - b_[2])) <= SIDE_LINE_NEAR:
            p["d"] = pathops.Path()
    # each side's outline is the line where the sleeve lies under the body: the page shows it only over the arms
    # (outlineStrips: along each outline's straight run, the line's width and OUTLINE_STRIP more each way). With the
    # arms raised (베이직) it stood alone down the body's side; the hem's corner and line stay as drawn
    strips = []
    body = max((p for p in pieces if p["bone"] == "torso" and not p.get("_line")), key=lambda p: abs(p["d"].area), default=None)
    for side, (a, b, y0, y1, _) in outlines.items():
        if side in body_edge:  # (the body's own outline: in every pose)
            continue
        inward = 1 if side == "L" else -1
        ys = np.array([y0 - OUTLINE_STRIP, y1])
        xs = a * ys + b
        strip = splitting._polygon([(xs[0] - OUTLINE_STRIP, ys[0]), (xs[0] + OUTLINE_STRIP, ys[0]),
                                    (xs[1] + OUTLINE_STRIP, ys[1]), (xs[1] - OUTLINE_STRIP, ys[1])])
        # the line left below it (the hem's corner) ends round there, as the drawing's lines do: cut level, it
        # ended square
        # a line going on down the side to the hem and nowhere else (top034's, round the ribbed hem; top016's turns in as
        # the waistband's line): the sleeve's edge there too, no line of the body's: left out, and the body's side along it
        low = op(lines, splitting._polygon([(xs[1] - inward * OUTLINE_STRIP, y1), (rig.geometry["torso_x"], y1), (rig.geometry["torso_x"], y1 + FAR),
                                            (xs[1] - inward * OUTLINE_STRIP, y1 + FAR)]), pathops.PathOp.INTERSECTION)
        lb = None if splitting._empty(low) else low.bounds
        alone = lb and lb[2] - lb[0] <= CORNER_IN
        # (top016's too, down the ribbed hem's side: the studio's cut stood past the line there, 2026-12-24. Its lines stay)
        if body is not None and lb and (alone or down_to_hem(low, body["d"], y1, lb[3], xs[1], inward)):
            at = lambda y: row_xs(low, y)  # noqa: E731
            rows = np.arange(y1 + CORNER_STEP, lb[3] - LINE_HALF, CORNER_STEP)
            # (as far past the line's outer edge as the side comes down to it: no step there)
            t = row_xs(body["d"], y1 - CORNER_STEP)
            past = float(t.min() if inward > 0 else t.max()) - (a * (y1 - CORNER_STEP) + b)
            edge = [(float(at(y).min() if inward > 0 else at(y).max()) + (past if alone else 0), float(y)) for y in rows]
            x_in = xs[1] + inward * CORNER_IN
            hem = max(q[1] for _, qs in op(body["d"], splitting._polygon([(x_in, y1), (x_in + inward, y1), (x_in + inward, y1 + FAR), (x_in, y1 + FAR)]),
                                           pathops.PathOp.INTERSECTION) for q in qs)
            box = splitting._polygon([(xs[1] - inward * FAR, y1), (x_in, y1), (x_in, y1 + FAR), (xs[1] - inward * FAR, y1 + FAR)])
            side_ = splitting._polygon([(xs[1] + past, y1), *edge, (edge[-1][0], hem), (x_in, hem), (x_in, y1)])
            body["d"] = op(op(body["d"], box, pathops.PathOp.DIFFERENCE), side_, pathops.PathOp.UNION)
            if alone:
                for p in pieces:
                    if p["bone"] == "torso" and p.get("_line") == "line":
                        p["d"] = op(p["d"], box, pathops.PathOp.DIFFERENCE)
                strips.append(strip)
                continue
        strips.append(op(strip, circle((xs[1] + inward * LINE_HALF, y1), LINE_HALF), pathops.PathOp.DIFFERENCE))
        # and the body's paint under the corner's line: past the rows cut round it (side_outlines), the line's outer
        # half lay on the background, a dark rim round the corner with the arms raised
        if body is not None:
            corner = splitting._polygon([(xs[1] - inward * OUTLINE_STRIP, y1), (xs[1] + inward * CORNER_IN, y1),
                                         (xs[1] + inward * CORNER_IN, y1 + OUTLINE_MIN), (xs[1] - inward * OUTLINE_STRIP, y1 + OUTLINE_MIN)])
            body["d"] = op(body["d"], op(lines, corner, pathops.PathOp.INTERSECTION), pathops.PathOp.UNION)
    for p in pieces:
        if p["bone"] == "torso" and p.get("_line") == "line" and any(
                not splitting._empty(op(p["d"], st, pathops.PathOp.INTERSECTION)) for st in strips):
            p["outline"] = True
    creases = {} if strips or body_edge else armpit_creases(drawn, rig.geometry["torso_x"], float(rig.geometry["armpit_y"]))
    for sd, ((xa, ya), (xb, yb)) in creases.items():  # (what the cuts left of it out: drawn by the page, whole)
        near_ = splitting._polygon([(xa - 2, ya - 2), (xa + 2, ya - 2), (xb + 2, yb + 2), (xb - 2, yb + 2)])
        for p in pieces:
            if p["bone"] == "torso" and see(p):
                p["d"] = op(p["d"], near_, pathops.PathOp.DIFFERENCE)
    # a crease drawn as a stroke (top005's under the arms) stays on the paint of its bone: where it ran past the torso
    # (under the sleeve at rest) it showed as a dark streak floating beside the body with the arms raised
    paint_of = {}
    for p in pieces:
        if not p.get("_line"):
            paint_of[p["bone"]] = op(paint_of.get(p["bone"], pathops.Path()), p["d"], pathops.PathOp.UNION)
    for p in pieces:
        if p.pop("_line", None) == "stroke":
            p["d"] = op(p["d"], paint_of.get(p["bone"], pathops.Path()), pathops.PathOp.INTERSECTION)
    stripe_shoulders(pieces)
    seams = {sd: s_ for sd in "LR"
             if (s_ := body_edge.get(sd) or lay_raglan(pieces, sd, drawn, rig.geometry["torso_x"], float(rig.geometry["armpit_y"])))}
    pieces = [{**p, "d": lab_d(p["d"])} for p in pieces if not splitting._empty(p["d"])]
    if flared:
        pieces = [{**p, "d": shoulder_up(p["d"])} if p["bone"] == "torso" else p for p in pieces]
        flare = armhole_lines(max((p for p in pieces if p["bone"] == "torso" and p["fill"] == flared["fill"]), key=lambda p: len(p["d"])))
    hems = {}
    for i, p in enumerate(pieces):
        if p.pop("_short", None):
            sd = p["bone"][-1]
            pieces[i], hems[sd] = short_sleeve(p, sd, lab(arms[sd]["shoulder"]), lab(arms[sd]["elbow"]))
    # the hem's side corners at rest (its widest row in the torso's lowest HEM_READ): where a bottom under it meets it
    body = pathops.Path()
    for p in pieces:
        if p["bone"] == "torso":
            body = op(body, splitting._to_pathops(p["d"], None, (0, 0)), pathops.PathOp.UNION)
    hem_side = None
    if not splitting._empty(body):
        b = body.bounds
        best = None
        for y in np.arange(b[3] - HEM_READ, b[3], 0.1):
            xs = row_xs(body, float(y))
            if len(xs) and (best is None or xs.max() - xs.min() > best[2] - best[1] + 1e-6):
                best = (float(y), float(xs.min()), float(xs.max()))
        if best:
            hem_side = [round(v, 3) for v in best]
    return {"id": f"{slot}/{item}", "hemSide": hem_side,
            "outlineStrips": [lab_d(st) for st in strips],
            "joints": {side: {k: lab(arms[side][k]) for k in ("shoulder", "elbow", "hand")} for side in "LR"},
            # each sleeve's middle across the elbow, its own axes (degrees) and narrowest half width: the page lays the
            # sleeve along the rig's arm and widens it to cover the skin arm
            "sleeves": {side: {k: (round(float(v), 3) if not isinstance(v, (list, dict)) else v) for k, v in sl.items()}
                        for side, sl in sleeves.items()},
            **({"seams": seams} if seams else {}),
            **({"creases": {sd: [lab(q) for q in c] for sd, c in creases.items()}} if creases else {}),
            **({"flare": flare} if flared else {}),
            **({"sleeveHem": hems} if hems else {}),
            "pieces": pieces}


BODY_WAIST = 177.6  # lab: the base body's skin torso drawn down to here (a hair under the lab's trousers' top)
SHOULDER_TOP = 16.0  # canvas px below the torso's top: a line across there is a collar's, whole with the torso


def down_to_hem(low, body, y0, y1, x, inward):
    """Whether the lines `low` go on down the body's side from (x, y0) to its hem, within CORNER_IN of it at every row."""
    if y1 < body.bounds[3] - 1:
        return False
    rows = [row_xs(low, y) for y in np.arange(y0 + CORNER_STEP, y1 - LINE_HALF, CORNER_STEP)]
    return all(len(r) and ((r.min() if inward > 0 else r.max()) - x) * inward < CORNER_IN for r in rows)


def body_skin(cat, head_box):
    """The base body's skin torso and shoulders, as a top on the lab's body (kind "skin"): the page lays it under a v2
    top (the lab's body has none of its own, the sample's shirt stood in for it: a crop or sleeveless top floated on
    the backdrop, top033, top019). Down to BODY_WAIST, under the trousers' top: lower, it stood out past the hips as
    the pelvis turned."""
    it = convert(cat, head_box, "base", "-")
    cut = splitting._polygon([(-1e3, -1e3), (1e3, -1e3), (1e3, BODY_WAIST), (-1e3, BODY_WAIST)])
    keep = []
    for p in it["pieces"]:
        if p.get("data-color") != "body":
            continue
        if p["bone"] == "torso":
            d = op(splitting._to_pathops(p["d"], None, (0, 0)), cut, pathops.PathOp.INTERSECTION)
            box = d.bounds if not splitting._empty(d) else None
            if box and box[1] < BODY_WAIST - 20:  # (the chest down: not a leg's top)
                keep.append({**p, "d": lab_d(d, lambda q: [round(float(q[0]), 3), round(float(q[1]), 3)])})
        elif p["bone"].startswith("upper") and p.get("part") == "shoulder":
            keep.append(p)
    return {**it, "id": "base/body", "kind": "skin", "pieces": keep}


class WithSetups(Catalog):
    """The catalog, and a one-piece outfit's top and bottom as a top and a bottom of its id (setups_v2/<id>.svg: the
    outfit's drawing in two at the waist), cut, turned and joined as any other."""

    def item_layers(self, slot, item_id):
        if slot == "bottom" and (BOTTOMS_V2 / f"{item_id}.svg").exists():  # (drawn again with fewer points)
            return [dataclasses.replace(x, svg=BOTTOMS_V2 / f"{item_id}.svg") for x in super().item_layers(slot, item_id)]
        if slot not in ("top", "bottom") or not item_id.startswith("setup"):
            return super().item_layers(slot, item_id)
        group = re.search(rf'<g id="{slot}">.*?</g>', (SETUPS_V2 / f"{item_id}.svg").read_text(), re.S).group(0)
        svg = catalog_rig.WORK / "setups_v2" / f"{item_id}_{slot}.svg"
        svg.parent.mkdir(parents=True, exist_ok=True)
        svg.write_text(f'<svg width="200" height="280" viewBox="0 0 200 280" fill="none" xmlns="http://www.w3.org/2000/svg">{group}</svg>')
        return [Layer(slot, slot, item_id, svg, None, self.bands.get(slot, 0))]


def main(out, keys):
    cat = WithSetups()
    head_box = catalog_rig.reference_head_box(cat)
    items = [convert(cat, head_box, *k.split("/", 1)) for k in keys if not k.startswith("bottom/")]
    if items:  # the body's skin torso to show round a crop or sleeveless top
        items += [body_skin(cat, head_box)]
    bottoms = [k for k in keys if k.startswith("bottom/")]
    if bottoms:  # a bottom on the lab's legs (parts_v2_legs.py), and the body's skin legs to show below shorts
        import parts_v2_legs
        lab = parts_v2_legs.lab_legs()
        for mode in (None, *parts_v2_legs.SPREADS):  # each hip width the page compares (엉덩이 폭)
            items += [parts_v2_legs.convert(cat, head_box, "base", "-", lab, mode)]
            items += [parts_v2_legs.convert(cat, head_box, *k.split("/", 1), lab, mode) for k in bottoms]
    Path(out).write_text(json.dumps(items, ensure_ascii=False))
    for it in items:
        print(it["id"], {b: sum(p["bone"] == b for p in it["pieces"]) for b in sorted({p["bone"] for p in it["pieces"]})})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
