"""Parts v2 for the legs (docs/parts-v2.md): a studio bottom (trousers, shorts) and the base body's skin legs, cut on
the lab body's bones: the pelvis (the bottom's region 1), each leg's thigh and calf (regions 4 and 5, cut at the knee).

The lab's legs are not the studio's: its hips are farther apart (±8.5 from the middle, the studio's ±5.6) and its
trousers wide. So each leg is laid on the lab's leg by an affine map: the studio's crotch on the lab's (they are at one
height), its knee on the lab's knee, its sole on the lab's shoe, and widened across by S (the lab's hip over the
studio's, ~1.5: the legs still meet in the middle, as drawn). The pelvis goes from as drawn at its top (the waist, under
the shirt) to S wide at the crotch, eased so its sides run on into the legs' without a corner (pelvis_warp).

Everything is written in the lab's rest coordinates (기본 대기: the legs as in 베이직); the page puts each piece on its
bone. The skin legs go under a v2 bottom: below shorts they show.
"""
import contextlib
import json
import math
import sys
from pathlib import Path
from unittest import mock

import numpy as np
import pathops

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import parts_v2 as pv  # noqa: E402
import regions  # noqa: E402  (on parts_v2's path)
import splitting  # noqa: E402
from solve import solve  # noqa: E402

TORSO, LEG_L, LEG_R, SKIRT = "1", "4", "5", "6"
ITEM_TYPES = json.loads((Path(__file__).parent / "item_types.json").read_text())
SKIRTS = {i for t in ITEM_TYPES["bottom"] if t.get("skirt") for i in t["items"]}
WARP_STEP = 1.0   # lab: a warped outline's pieces at most this long (the warp bends straight lines a little)
KNEE_OVER = 0.5  # studio px a bottom's thigh and calf reach past the knee's cut, over the other
EDGE_ROWS = (0.5, 2.5)  # lab from the knee: the rows a leg's two edges are read through, each way (the knee's round;
# 1 and 6: the warped edges curve a little, and the round on lines read that far stood off them, kinks 3-6°)
SKIN_UNDER = 5.0  # lab: the skin leg reaches this far up under the bottom's lowest point (it shows below the hem only;
# up to the crotch, its top corner showed between the trousers' thighs)
MOTIF = 4.5      # lab: a pattern's drawn piece this small, whole and inside the bottom, a motif kept its shape (motif)
MOTIF_IN = 0.3   # lab: how far inside the bottom's other pieces a motif lies, all round
SEAM_WIDE = 1.0   # lab: a line across the middle this narrow (and longer down) is the seam between the legs, left out
SEAM_NEAR = 0.6   # lab: the seam's half on a leg shows only this near the other leg (over the background, a dark rim)
SHOE_IN = 2.0     # lab: the skin leg reaches this far into the lab's shoe
HIP_ROUND = 0.6  # the hip's flare: 0 starts flat at the waist (a hip like a shoulder), 1 at once (pelvis_warp).
# (1 stood the shorts' waist corner out in a point, 34°)
SKIN_S = 1.0  # the skin legs across: as drawn (widened by the hips' S like the bottom, ~1.5, they stood as thick as the
# lab's trousers' legs below shorts, 18 for the studio's 12)
LAB_WAIST = 176.6  # lab: the top of the lab's own trousers (its pelvis piece): the skin's hips are warped from here
# the crotch as the lab's own trousers part (parts_v2_template.svg): the legs apart by a slot, its top the pelvis's
# round bottom. Each leg's inside cut back this far (lab), at the crotch and at the knee (on down the calf as at the
# knee): the sample's slot is 1.25 at the crotch and 0.6 wider than the studio's legs at the knee. (As drawn, the
# studio's legs met in a point at the crotch and parted in a sharp V, the legs spread or not)
CROTCH_GAP = (0.6, 0.3)
# the pelvis's bottom from the middle out (lab, from the crotch): the sample's (its Union_4), a cubic from the
# middle to its side, then up its side. Out past it the thighs, carried up under the pelvis, show (as the sample's)
BRIEF = ((0.0, 0.738), (5.171, 0.738), (9.362, -1.443), (9.362, -3.229))
HIP_BLEND = 6.0  # lab under the crotch over which a bottom's leg goes over from the pelvis's warp to its own (blended)
BRIEF_REACH = 1.0  # lab: how far the pelvis's base is carried down to reach the round (it ends 0.4 over its middle)
# a bottom the designer drew anew as the lab's own trousers: its calf from this far under the knee down is the lab's (as
# converted, its slanted hem stood off every shoe)
LAB_HEM = {"bottom/bottom006": 6.0}
LAB_HEM_EASE = 8.0  # lab: over this the lab's calf eases from the bottom's own width there to its own
I, U, D = pathops.PathOp.INTERSECTION, pathops.PathOp.UNION, pathops.PathOp.DIFFERENCE


def empty(path):
    """Nothing drawn (by area: the seam's halves are 0.2 wide, splitting._empty's least)"""
    return abs(path.area) < 1e-3


def lab_legs():
    """The lab body's legs at rest: {"cx", "L"/"R": {"hip", "knee", "sole"}} (the joints' pivots, the sole: under the
    middle of the trousers' calf, at the shoe's bottom)."""
    rig = solve(str(HERE / "poses" / "베이직.svg"), [])
    els = {e["id"]: e["markup"] for e in rig["elements"]}

    def shape(pid):
        import re
        d = re.search(r' d="([^"]*)"', els[pid]).group(1)
        return splitting._to_pathops(d, None, (0, 0))

    def bounds(pid):
        return shape(pid).bounds

    out = {"cx": rig["pivots"]["torso"][0]}
    for sd in "LR":
        parts = rig["bones"]["calf" + sd]["parts"]
        bs = {pid: bounds(pid) for pid in parts}
        leg = min(parts, key=lambda pid: bs[pid][3])
        shoe = max(parts, key=lambda pid: bs[pid][3])
        out[sd] = {"hip": np.array(rig["pivots"]["thigh" + sd], float), "knee": np.array(rig["pivots"]["calf" + sd], float),
                   "sole": np.array([(bs[leg][0] + bs[leg][2]) / 2, bs[shoe][3]]), "shoe": bs[shoe][1], "calf": shape(leg),
                   "mouth": row(shape(shoe), bs[shoe][1] + 0.1)}
    return out


def to_lab(shape):
    return shape.transform(pv.LAB[0], 0, 0, pv.LAB[0], pv.LAB[1], pv.LAB[2])


def affine(a, c, e, d, f):
    """x' = a x + c y + e, y' = d y + f (as pathops' transform: a b c d e f)."""
    return (a, 0.0, c, d, e, f)


SPREADS = {"half": 0.5, "orig": 0.0}  # the lab page's hip widths to compare (엉덩이 폭): the widening S - 1 halved, none


def leg_maps(geo, lab, spread=None):
    """{side: (S, thigh map, calf map, crotch y, studio hip, studio knee)} in lab units.
    spread: the share of the hips' widening kept (SPREADS; None: all). Less, the leg is narrower and its middle at the
    crotch where its own hip is (the legs meet in the middle), straight from there down to the lab's sole."""
    cs = pv.lab((geo["torso_x"], 0))[0]
    out = {}
    for sd in "LR":
        g = geo["legs"][sd]
        hs, ks, fs = (np.array(pv.lab(g[k]), float) for k in ("hip", "knee", "foot"))
        H, K, F = lab[sd]["hip"], lab[sd]["knee"], lab[sd]["sole"]
        S = (H[0] - lab["cx"]) / (hs[0] - cs)
        yc = hs[1]
        if spread is not None:
            S = 1 + spread * (S - 1)
            H = np.array([lab["cx"] + S * (hs[0] - cs), H[1]])
        sy = (K[1] - yc) / (ks[1] - hs[1])
        g1 = (K[0] - H[0]) / (K[1] - yc)
        thigh = affine(S, g1 * sy, H[0] - S * hs[0] - g1 * sy * hs[1], sy, yc - sy * hs[1])
        sc = (F[1] - K[1]) / (fs[1] - ks[1])
        g2 = (F[0] - K[0]) / (F[1] - K[1])
        calf = affine(S, g2 * sc, K[0] - S * ks[0] - g2 * sc * ks[1], sc, K[1] - sc * ks[1])
        # the whole leg stretched down by one scale (leg_warp), the crotch on the crotch and the sole on the lab's
        # sole, and across by S about a middle line through the lab's hip, knee and sole: each half's edges straight,
        # so the knee's round (elbowFillet, on lines) meets them. The studio's knee is not drawn on its trousers, so
        # the cut is the lab's knee. (Its knee on the lab's knee, the thigh shortened and the calf stretched, met at
        # the knee in a corner (2.3°); one smooth warp through the three bent the edges, and the round on lines read
        # by the knee stood off them farther up, kinks 3-6°)
        sy = (F[1] - yc) / (fs[1] - yc)
        out[sd] = {"S": S, "thigh": thigh, "calf": calf, "yc": yc, "hs": hs, "sy": sy, "H": H, "K": K, "F": F,
                   "straight": spread is not None,
                   "ks": np.array([hs[0], yc + (K[1] - yc) / sy]),  # the knee's cut, in the studio's
                   "g1": float(((F[0] - H[0]) / (F[1] - yc)) if spread is not None else (K[0] - H[0]) / (K[1] - yc))}  # the leg's lean at the crotch (pelvis_warp)
    return out, cs


def leg_warp(mp):
    """A leg's point (lab units, as the studio draws it) where it lies on the lab's leg."""
    S, x0, yc, sy, H, K, F = mp["S"], mp["hs"][0], mp["yc"], mp["sy"], mp["H"], mp["K"], mp["F"]

    def f(p):
        y = yc + sy * (p[1] - yc)
        if mp.get("straight"):  # (bent at the knee, its edges kinked there: 2-6°)
            return (H[0] + (F[0] - H[0]) * (y - yc) / (F[1] - yc) + S * (p[0] - x0), y)
        a, b = (H, K) if y < K[1] else (K, F)
        mid = a[0] + (b[0] - a[0]) * (y - yc if a is H else y - K[1]) / (b[1] - (yc if a is H else K[1]))
        return (mid + S * (p[0] - x0), y)
    return f


def blended(leg, pelvis, yc, band):
    """leg_warp eased in from pelvis_warp over band (lab) under the crotch: the two put the crotch's row on the
    same place but lean a stripe differently there, and met there a stripe bent in a corner (bottom024 at rest).
    Over the crotch it is the pelvis's, so a thigh carried up under the pelvis lies as the pelvis there."""
    def f(p):
        t = min(1.0, max(0.0, (p[1] - yc) / band))
        if t >= 1.0:
            return leg(p)
        a = pelvis(p)
        if t <= 0.0:
            return a
        b, e = leg(p), t * t * (3 - 2 * t)
        return (a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e)
    return f


def studio_y(mp, y_lab):
    """The studio's height a lab height on the leg comes from (leg_warp's down, turned back)."""
    return mp["yc"] + (y_lab - mp["yc"]) / mp["sy"]


def apply(m, p):
    return np.array([m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5]])


def warp_path(path, f):
    """The path with every point moved by f, its pieces cut WARP_STEP long first (each a cubic, its handles moved
    too): a smooth warp keeps it smooth."""
    out = pathops.Path()
    cur = start = None

    def cubic(p0, p1, p2, p3):
        n = max(1, math.ceil((np.linalg.norm(p1 - p0) + np.linalg.norm(p2 - p1) + np.linalg.norm(p3 - p2)) / WARP_STEP))
        q = [p0, p1, p2, p3]
        for k in range(n, 0, -1):  # cut off 1/k of what is left each time
            t = 1.0 / k
            a, b, c = (q[0] + (q[1] - q[0]) * t, q[1] + (q[2] - q[1]) * t, q[2] + (q[3] - q[2]) * t)
            ab, bc = a + (b - a) * t, b + (c - b) * t
            m = ab + (bc - ab) * t
            out.cubicTo(*f(a), *f(ab), *f(m))
            q = [m, bc, c, q[3]]

    for verb, pts in path:
        pts = [np.array(p, float) for p in pts]
        if verb == pathops.PathVerb.MOVE:
            cur = start = pts[0]
            out.moveTo(*f(cur))
        elif verb == pathops.PathVerb.LINE:
            p1 = pts[0]
            cubic(cur, cur + (p1 - cur) / 3, cur + (p1 - cur) * 2 / 3, p1)
            cur = p1
        elif verb == pathops.PathVerb.QUAD:
            c, p1 = pts
            cubic(cur, cur + (c - cur) * 2 / 3, p1 + (c - p1) * 2 / 3, p1)
            cur = p1
        elif verb == pathops.PathVerb.CUBIC:
            cubic(cur, *pts)
            cur = pts[2]
        elif verb == pathops.PathVerb.CLOSE:
            if np.linalg.norm(cur - start) > 1e-9:
                cubic(cur, cur + (start - cur) / 3, cur + (start - cur) * 2 / 3, start)
            out.close()
            cur = start
    return out


def pelvis_warp(maps, cs, cl, y0, sides, on=False):
    """x' = cl + (x - cs)·s(y): s 1 at y0 (the waist) to its side's S at the crotch (as the leg there: the pelvis's
    bottom meets the leg's top), flat at the waist, and at the crotch as steep as the leg's side runs on below it and
    not bending.
    sides: {side: (the pelvis's side x at the crotch, the drawn side's lean dx/dy there)}. The legs are shortened (sy)
    as well as widened: matched on the lean alone, the hip's side met the leg's in a corner (17°).
    on: under the crotch s goes on as steep as it ends there (the legs ease in from it there: blended). Held at S,
    a stripe over the crotch turned there in a corner, the more the further out (bottom033, 034). A skirt's (on
    False) is held: it widens the skirt down to its hem."""
    yc = maps["L"]["yc"]
    ease = {}
    for sd, (xe, lean) in sides.items():
        mp = maps[sd]
        S, sy = mp["S"], mp["sy"]
        # the leg's side below the crotch, dx'/dy': its centre's lean and the drawn lean widened and shortened
        want = mp["g1"] + S * lean / sy
        # the pelvis's at the crotch: S·lean + (xe - cs)·s'
        ds = (want - S * lean) / (xe - cs) if abs(xe - cs) > 1e-6 else 0.0
        m = max(0.0, min(3.0, ds * (yc - y0) / (S - 1))) if S != 1 and yc > y0 else 0.0
        ease[sd] = (S, m)

    def s(x, y):
        S, m = ease["L" if x < cs else "R"]
        if on and yc > y0 and y > yc:
            return S + (S - 1) * m * (y - yc) / (yc - y0)
        t = min(1.0, max(0.0, (y - y0) / (yc - y0))) if yc > y0 else 1.0
        # (a quartic: no bend left at the crotch. A cubic turned back from the hip's flare to the leg's lean all in
        # the last px over the crotch, a corner there: 7°)
        flat = (3 - 2 * m) * t ** 4 + (5 * m - 8) * t ** 3 + (6 - 3 * m) * t ** 2
        # (a cubic as wide from the waist down: it ends at the crotch as the quartic (slope m, no bend), and starts
        # going out at once, 3 - 2m, a round hip. The quartic alone stood straight down from the waist's corner and
        # went out below it, a hip like a shoulder)
        round_ = (3 - 2 * m) * t + 3 * (m - 1) * t ** 2 + (1 - m) * t ** 3
        return 1 + (S - 1) * ((1 - HIP_ROUND) * flat + HIP_ROUND * round_)

    return lambda p: (cl + (p[0] - cs) * s(p[0], p[1]), p[1])


def brief(cx, yc):
    """What of the pelvis is kept: all above its round bottom (BRIEF, both ways from the middle)."""
    (_, y0), (a1, b1), (a2, b2), (a3, b3) = BRIEF
    p = pathops.Path()
    p.moveTo(cx - pv.FAR, yc - pv.FAR)
    p.lineTo(cx + pv.FAR, yc - pv.FAR)
    p.lineTo(cx + pv.FAR, yc + b3)
    p.lineTo(cx + a3, yc + b3)
    p.cubicTo(cx + a2, yc + b2, cx + a1, yc + b1, cx, yc + y0)
    p.cubicTo(cx - a1, yc + b1, cx - a2, yc + b2, cx - a3, yc + b3)
    p.lineTo(cx - pv.FAR, yc + b3)
    p.close()
    return p


def brief_line(cx, yc, n=12):
    """brief()'s round as points from its left end to its right (each half's cubic at n + 1 points)."""
    (_, y0), (a1, b1), (a2, b2), (a3, b3) = BRIEF
    half = []
    for k in range(n + 1):
        t = k / n
        u = 1 - t
        x = 3 * u * u * t * a1 + 3 * u * t * t * a2 + t ** 3 * a3
        y = u ** 3 * y0 + 3 * u * u * t * b1 + 3 * u * t * t * b2 + t ** 3 * b3
        half.append((x, y))
    pts = [(cx - x, yc + y) for x, y in reversed(half[1:])] + [(cx + x, yc + y) for x, y in half]
    return [[round(float(x), 3), round(float(y), 3)] for x, y in pts]


STRIPE_ROW = 0.5  # lab: the rows the page lays a bottom's pattern across by (stripe_rows_of)


def stripe_rows_of(pieces):
    """A bottom with a pattern (any piece but its base's and the seam's): each side's [y, inner x, outer x] every
    STRIPE_ROW down the bottom as drawn at rest, the outer its outline's (the pelvis's and the leg's base), the inner
    its leg's inside (the thigh carried up under the pelvis as well; None over it). The page lays the pattern across
    the leg between the two as worn, each point as far across as at rest (pelvisMove's stripes): its stripes as wide
    and as far apart as the leg is across, wherever it bends. None without a pattern."""
    if not any(not p.get("base") and not p.get("seam") and not p.get("near") for p in pieces):
        return None
    out = {}
    for sd in "LR":
        # (each piece's own row, the widest of them: pathops's union lost a thigh's base under its extension up
        # under the pelvis where their edges all but met (bottom029), and the leg's inside was gone below the crotch)
        whole = [p["d"] for p in pieces if p.get("base") and not p.get("seam") and not p.get("under")
                 and (p["bone"] == "pelvis" or p["bone"] in ("thigh" + sd, "calf" + sd)) and not empty(p["d"])]
        leg_ = [p["d"] for p in pieces if p.get("base") and not p.get("seam") and not p.get("under")
                and p["bone"] in ("thigh" + sd, "calf" + sd) and not empty(p["d"])]
        if not whole:
            return None
        top, bottom = min(q.bounds[1] for q in whole), max(q.bounds[3] for q in whole)

        def widest(shapes, y):
            got = [r_ for r_ in (row(q, y) for q in shapes) if r_]
            return (min(r_[0] for r_ in got), max(r_[1] for r_ in got)) if got else None
        rows = []
        for y in np.arange(math.floor(top / STRIPE_ROW) * STRIPE_ROW, bottom + STRIPE_ROW, STRIPE_ROW):
            ra, rl = widest(whole, float(y)), widest(leg_, float(y))
            if not ra:
                continue
            xout = ra[0] if sd == "L" else ra[1]  # (whole: the pelvis and this side's leg only)
            xin = (rl[1] if sd == "L" else rl[0]) if rl else None
            rows.append([round(float(y), 3), None if xin is None else round(float(xin), 3), round(float(xout), 3)])
        out[sd] = rows
    return out


def apart(leg_, sd, yc, knee_y, top):
    """What of a leg is kept: all out from its inside (as drawn, at rest) cut back by CROTCH_GAP, the inside read
    down the leg row by row and carried on straight up from the crotch to top (the thigh carried up under the pelvis)."""
    j, k = (1, -1) if sd == "L" else (0, 1)
    b = leg_.bounds
    ys = [y for y in np.arange(yc + 0.25, b[3], 0.25)]
    pts = []
    for y in ys:
        r_ = row(leg_, float(y))
        if r_:
            g = CROTCH_GAP[0] + (CROTCH_GAP[1] - CROTCH_GAP[0]) * min(1.0, (y - yc) / (knee_y - yc))
            pts.append((r_[j] + k * g, float(y)))
    if len(pts) < 16:
        return None
    (xa, ya), (xb, yb) = pts[0], pts[15]
    up = (xa + (xb - xa) * (top - ya) / (yb - ya), top)
    far = b[0] - pv.FAR if sd == "L" else b[2] + pv.FAR
    return splitting._polygon([(far, top), up, *pts, (pts[-1][0], b[3] + pv.FAR), (far, b[3] + pv.FAR)])


def dark(fill):
    """Is a fill black or nearly (a seam's, a fold's line)?"""
    f = {"black": "#000000"}.get((fill or "").strip().lower(), (fill or "").strip().lower())
    if not f.startswith("#") or len(f) not in (4, 7):
        return False
    if len(f) == 4:
        f = "#" + "".join(c * 2 for c in f[1:])
    return max(int(f[k:k + 2], 16) for k in (1, 3, 5)) <= 0x40


def row(shape, y):
    xs = pv.row_xs(shape, y)
    return (xs.min(), xs.max()) if len(xs) else None


def d_of(path):
    out = []
    for verb, pts in path:
        out.append({pathops.PathVerb.MOVE: "M", pathops.PathVerb.LINE: "L", pathops.PathVerb.CUBIC: "C",
                    pathops.PathVerb.QUAD: "Q", pathops.PathVerb.CLOSE: "Z"}[verb] +
                   " ".join("%g %g" % (round(p[0], 3), round(p[1], 3)) for p in pts))
    return "".join(out)


def convert(cat, head_box, slot, item, lab, mode=None):
    """A bottom (or the base body's legs: slot "base") as parts v2 on the lab's legs. mode: a key of SPREADS (its id
    then ends #mode)."""
    # a skirt by its type (item_types.json): its middle pleat or check line is read as the line between two legs
    with mock.patch.object(regions, "has_legs", lambda *_: False) if item in SKIRTS else contextlib.nullcontext():
        _, rig, _, owned = pv.catalog_rig.item_rig(cat, slot, item, head_box)
    geo = rig.geometry
    maps, cs = leg_maps(geo, lab, SPREADS.get(mode))
    if slot == "base":
        for mp in maps.values():
            mp["S"] = SKIN_S
    cl = lab["cx"]
    drawn = [(to_lab(s), paint, region, cut) for s, paint, region, cut in pv.drawn_paths(rig, owned)
             if region in (TORSO, LEG_L, LEG_R, SKIRT)]
    # a skirt (no leg of its own, or its hem across the legs: regions.SKIRT): all of it on the pelvis, the legs turning
    # under it only as far as the page's 다리 허용 범위 lets them (each skirt's own, the designer's: item_rules.json)
    skirt = slot != "base" and (any(r == SKIRT for _, _, r, _ in drawn) or not any(r in (LEG_L, LEG_R) for _, _, r, _ in drawn))
    if skirt:
        drawn = [(s, paint, TORSO, cut) for s, paint, _, cut in drawn]
    yc = maps["L"]["yc"]
    pelvis = pathops.Path()
    for s, _, r, cut in drawn:
        if r == TORSO and cut == "piece":
            pelvis = pv.op(pelvis, s, U)
    pelvis_base = next((s for s, _, r, cut in drawn if r == TORSO and cut == "piece"), None)  # (its base: the first)
    legs_only = slot == "base"  # the body: its torso is not drawn here, only its hips to hide the thighs' tops under
    top = pelvis.bounds[1] if not splitting._empty(pelvis) else LAB_WAIST
    y0 = LAB_WAIST if legs_only else top
    # each side of the pelvis at the crotch, and how the drawn side leans there (read down the leg just below it)
    sides = {}
    for sd, r in (("L", LEG_L), ("R", LEG_R)):
        leg_ = next((q for q, _, rr, c in drawn if rr == r and c == "piece"), None)
        xs = row(pelvis, yc - 0.3) if not splitting._empty(pelvis) else None
        r0, r1 = (row(leg_, yc + k) if leg_ is not None else None for k in (0.3, 2.3))
        j = 0 if sd == "L" else 1
        if r0 and r1:
            sides[sd] = (xs[j] if xs else r0[j], (r1[j] - r0[j]) / 2.0)
        else:
            sides[sd] = (xs[j] if xs else cs, 0.0)
    warp = pelvis_warp(maps, cs, cl, y0, sides, on=not skirt)
    # each leg's warp: a bottom's eased in from the pelvis's under the crotch (blended); the skin's its own
    lw = (lambda sd: leg_warp(maps[sd])) if legs_only or splitting._empty(pelvis) else \
        (lambda sd: blended(leg_warp(maps[sd]), warp, yc, HIP_BLEND))
    hips = warp_path(pv.op(pelvis, splitting._polygon([(-pv.FAR, y0), (pv.FAR, y0), (pv.FAR, yc + 1), (-pv.FAR, yc + 1)]), I), warp) \
        if not splitting._empty(pelvis) else pathops.Path()

    above = lambda y: splitting._polygon([(-pv.FAR, -pv.FAR), (pv.FAR, -pv.FAR), (pv.FAR, y), (-pv.FAR, y)])  # noqa: E731
    below = lambda y: splitting._polygon([(-pv.FAR, y), (pv.FAR, y), (pv.FAR, pv.FAR), (-pv.FAR, pv.FAR)])  # noqa: E731
    left = splitting._polygon([(-pv.FAR, -pv.FAR), (cs, -pv.FAR), (cs, pv.FAR), (-pv.FAR, pv.FAR)])
    # what the small motifs (dots, buttons) lie on: the bottom's other pieces
    body = pathops.Path()
    for s_, _, _, _ in drawn:
        b_ = s_.bounds
        if max(b_[2] - b_[0], b_[3] - b_[1]) > MOTIF:
            body = pv.op(body, s_, U)

    def motif(s, f):
        """A small motif (a dot, a button: a drawn piece whole, not cut by the studio's regions, at most MOTIF across and
        MOTIF_IN inside the bottom's other pieces) moved by f as one: its middle where f puts it, its shape as drawn,
        as large as f widens the cloth there (its area's). Warped as the cloth is, a dot came out an oval 1.5 times
        wider than high (bottom021). None for any other piece."""
        b_ = s.bounds
        if max(b_[2] - b_[0], b_[3] - b_[1]) > MOTIF:
            return None
        ring = splitting._polygon([(b_[0] - MOTIF_IN, b_[1] - MOTIF_IN), (b_[2] + MOTIF_IN, b_[1] - MOTIF_IN),
                                   (b_[2] + MOTIF_IN, b_[3] + MOTIF_IN), (b_[0] - MOTIF_IN, b_[3] + MOTIF_IN)])
        if abs(pv.op(ring, body, D).area) > 1e-3:
            return None
        c, e = np.array([(b_[0] + b_[2]) / 2, (b_[1] + b_[3]) / 2]), 0.25
        dx = (np.array(f(c + (e, 0))) - np.array(f(c - (e, 0)))) / (2 * e)
        dy = (np.array(f(c + (0, e))) - np.array(f(c - (0, e)))) / (2 * e)
        k, at = math.sqrt(abs(dx[0] * dy[1] - dx[1] * dy[0])), np.array(f(c))
        return warp_path(s, lambda q: at + (np.array(q) - c) * k)

    def middle_line(s):
        """A narrow line down the middle (SEAM_WIDE across, longer down) of a bottom with legs."""
        b_ = s.bounds
        return not legs_only and not skirt and b_[0] < cs < b_[2] and b_[2] - b_[0] <= SEAM_WIDE < b_[3] - b_[1]

    def seam_line(s, paint):
        # (a dark one: the seam is drawn black, 10-15% (every bottom's). bottom028's check line down the middle, of its
        # checks' yellow, was left out as one)
        return middle_line(s) and dark(paint.get("fill"))

    pieces, base = [], {}
    for s, paint, r, cut in drawn:
        if r in (LEG_L, LEG_R) and cut == "piece":
            sd = "L" if r == LEG_L else "R"
            if sd not in base:
                base[sd] = (s, paint)

    def leg(sd, s, paint, extra=None):
        mp = maps[sd]
        if legs_only and not (extra or {}).get("seam"):
            # the skin's foot, widened, stood out beside the lab's shoe and below the trousers' hem: the leg goes on
            # straight down from its ankle (its narrowest row over the foot) into the shoe instead
            g = geo["legs"][sd]
            ks_, fs_ = pv.lab(g["knee"])[1], pv.lab(g["foot"])[1]
            rows_ = [(y, row(s, y)) for y in np.arange((ks_ + fs_) / 2, fs_, 0.25)]
            rows_ = [(y, r_) for y, r_ in rows_ if r_]
            if rows_:
                ya, (xa0, xa1) = min(rows_, key=lambda q: q[1][1] - q[1][0])
                s = pv.op(pv.op(s, above(ya), I), splitting._polygon([(xa0, ya - 0.1), (xa1, ya - 0.1), (xa1, ya + 40), (xa0, ya + 40)]), U)
        # a bottom's thigh and calf each reach KNEE_OVER past the knee's cut, over or under the other: the page bends the
        # two alike round the knee, and only meeting, the background showed through their edges' soft pixels, a hairline
        # across the knee. Their pattern twice as far, over the base's edge (else its soft pixels showed green across
        # the yellow stripes of the half under it: either half may be drawn over the other). Not a see-through line
        # (the seam): doubled, darker
        thin = legs_only or paint.get("opacity") or paint.get("fill-opacity")
        over = 0 if thin else KNEE_OVER * (1 if (extra or {}).get("base") else 2)
        th = warp_path(pv.op(s, above(mp["ks"][1] + over), I), lw(sd))
        cf = warp_path(pv.op(s, below(mp["ks"][1] - over), I), lw(sd))
        if thin and not legs_only:
            # a see-through pattern's calf half up under the calf's base as far as that reaches over the thigh
            # (KNEE_OVER): the calf is drawn after its thigh, so there its base hid the thigh's half and nothing of the
            # pattern showed, a band of the base across the knee (bottom025, 026). The thigh's half there hidden,
            # it is not laid twice
            cf = warp_path(pv.op(s, below(mp["ks"][1] - KNEE_OVER), I), lw(sd))
        if legs_only:  # into the lab's shoe only
            cf = pv.op(cf, above(lab[sd]["shoe"] + SHOE_IN), I)
            # and in the middle of its mouth, leant to it more and more from the knee (by a short leg's hem as it was): the right leg stood 0.45 out past the
            # shoe's top (the left 0.17), a corner of skin beside it
            at, ky, sy = row(cf, lab[sd]["shoe"]), lab[sd]["knee"][1], lab[sd]["shoe"]
            if at:
                lean = (sum(lab[sd]["mouth"]) - sum(at)) / 2
                cf = warp_path(cf, lambda q: (q[0] + lean * max(0.0, (q[1] - ky) / (sy - ky)) ** 2, q[1]))
        for bone, part in (("thigh" + sd, th), ("calf" + sd, cf)):
            if not empty(part):
                pieces.append({"bone": bone, "d": part, **paint, **(extra or {})})

    # what is drawn under a leg's base (before it): its base's layer too, under it (the page draws a bottom's pattern over
    # its base and only on it: bottom013's lace under its hem, showing below it, was hidden, cut to the base). Not the
    # leg's own (the knee's, the inside's) read off its base: "under"
    first_base = min((k for k, (s, _, r, cut) in enumerate(drawn) if r in (LEG_L, LEG_R) and cut == "piece"), default=None)
    for k_drawn, (s, paint, r, cut) in enumerate(drawn):
        under = None if legs_only or skirt or first_base is None or k_drawn >= first_base else {"base": True, "under": True}
        # (a line drawn on the pelvis down past the crotch, a stripe down the side (bottom007): on to the legs below it as
        # the legs' lines go. On the pelvis whole, the pelvis's round bottom cut it off over the thighs)
        if r == TORSO and (legs_only or skirt or cut == "piece" or s.bounds[3] <= yc):
            if legs_only:
                continue
            whole = motif(s, warp) if cut is None and s is not pelvis_base else None
            pieces.append({"bone": "pelvis", "d": whole if whole is not None else warp_path(s, warp), **paint,
                           **({"base": True} if s is pelvis_base else {})})
            continue
        if cut != "piece":
            # a line down between the legs (the seam, across the middle): a bottom's is left out (the designer's call,
            # 2026-12-15: the legs part there, and its stub over the crotch only marked the slot). Other lines (a
            # pocket's, bottom004) and the skin's: over the crotch with the pelvis, below it each half on its own leg
            # (narrow and down: a line across the middle otherwise, a check's or a cuff's, is cut in two at the middle)
            if seam_line(s, paint):
                continue
            up = pv.op(s, above(yc), I)
            if not empty(up) and not legs_only and middle_line(s):
                # (a line down the middle in two over the crotch too, each half laid by its own leg (side): whole, the
                # page laid its points by the leg on their side, and with the legs apart it spread across the crotch
                # between them, a fan of it (bottom028's check line, 동작02·04))
                for sd, half in (("L", pv.op(up, left, I)), ("R", pv.op(up, left, D))):
                    if not empty(half):
                        pieces.append({"bone": "pelvis", "d": warp_path(half, warp), **paint, "side": sd})
            elif not empty(up) and not legs_only:
                pieces.append({"bone": "pelvis", "d": warp_path(up, warp), **paint})
            low = pv.op(s, below(yc), I)
            for sd, half in (("L", pv.op(low, left, I)), ("R", pv.op(low, left, D))):
                if not empty(half):
                    # (a bottom's lines are its pattern, each on its leg's whole: as the seam's halves they showed only
                    # near the other leg, so a pocket's, a pleat's or a stripe down the leg was gone below the crotch)
                    leg(sd, half, paint, {"seam": True} if legs_only else under)
            continue
        sd = "L" if r == LEG_L else "R"
        ks = maps[sd]["ks"][1]
        whole = motif(s, lw(sd)) if cut is None and not under and not (s.bounds[1] < ks < s.bounds[3]) else None
        if whole is not None:  # (one on the thigh or the calf: not across the knee)
            pieces.append({"bone": ("thigh" if s.bounds[3] <= ks else "calf") + sd, "d": whole, **paint})
            continue
        leg(sd, s, paint, {"base": True} if base.get(sd, (None,))[0] is s else under)

    for sd, (s, paint) in base.items():
        mp = maps[sd]
        # the thigh carried up from the crotch to its joint, under the pelvis (drawn over the thighs): a thigh turned
        # shows no corner of its top. Kept inside the hips as warped, so the rest is as drawn; out past the pelvis's
        # round bottom (BRIEF) it shows, as the sample's thighs do up its sides
        # (not the skin's: it shows below shorts only, and its hips, wider than the bottom's, showed past them)
        xr = row(s, yc + 0.3)
        if xr and not legs_only and not splitting._empty(hips):
            jy = studio_y(mp, lab[sd]["hip"][1])  # the joint's height, in the studio's
            # (the whole hip, out to the hips' side: the page moves its points as the pelvis's there (pelvisMove).
            # Its inner half only was carried up while the pelvis went down to the crotch all across)
            x0_, x1_ = (xr[0] - pv.FAR, xr[1]) if sd == "L" else (xr[0], xr[1] + pv.FAR)
            up = warp_path(splitting._polygon([(x0_, jy), (x1_, jy), (x1_, yc + 0.3), (x0_, yc + 0.3)]), lw(sd))
            ext = pv.op(up, hips, I)
            if not splitting._empty(ext):
                pieces.append({"bone": "thigh" + sd, "d": ext, **paint, "base": True, "ext": True})
                # and the pelvis's pattern over it, as the pelvis draws it there: beside the pelvis's round bottom the
                # extension shows, and in the base's colour alone it was a band across the hip that cut the stripes
                # (bottom024: each outer yellow stripe stopped under the waist and began again on the thigh)
                # (less what the thigh paints there in a see-through paint of its own: the drawn pelvis reaches 0.37
                # under the crotch, over the thigh's top, and laid twice there it was a darker wedge (bottom025's checks))
                # (the pelvis's pieces as made above: a line down the leg is on it over the crotch too (bottom033's
                # stripes); read from the studio's torso pieces only, the hips' sides showed no stripes from the round's
                # end down to the crotch)
                for q_ in [q for q in pieces if q["bone"] == "pelvis" and not q.get("base")]:
                    paint_ = {k: v for k, v in q_.items() if k not in ("bone", "d")}
                    over_ = pv.op(q_["d"], ext, I)
                    if paint_.get("opacity") or paint_.get("fill-opacity"):
                        for q in pieces:
                            if q["bone"] == "thigh" + sd and not q.get("ext") and \
                                    all(q.get(k) == v for k, v in paint_.items()) and \
                                    all(paint_.get(k) == q[k] for k in q if k not in ("bone", "d", "base", "seam")):
                                over_ = pv.op(over_, q["d"], D)
                    if not empty(over_):
                        pieces.append({"bone": "thigh" + sd, "d": over_, **paint_, "ext": True})
    if not legs_only and not skirt:
        # the legs apart at the crotch (CROTCH_GAP) and the pelvis's bottom round (BRIEF), as the sample's
        for sd in base:
            own = pathops.Path()
            for p in pieces:
                if p["bone"] in ("thigh" + sd, "calf" + sd) and p.get("base") and not p.get("seam") and not p.get("ext") \
                        and not p.get("under"):
                    own = pv.op(own, p["d"], U)
            keep = apart(own, sd, yc, lab[sd]["knee"][1], y0 - 5) if not empty(own) else None
            if keep is not None:
                for p in pieces:
                    if p["bone"] in ("thigh" + sd, "calf" + sd):
                        p["d"] = pv.op(p["d"], keep, I)
        # (the drawn pelvis ends flat 0.4 over the round's middle: cut by it alone, the crotch's top ran flat in the
        # middle and round at its sides, a step where they met. Its base is carried down to it (BRIEF_REACH: plain, it
        # fills the middle, where the legs drew nothing over the crotch), and over the base the round shows what the
        # legs draw there, warped as the legs are (blended), so the pattern there is the legs' and meets the thighs'. Each pelvis piece carried down instead, a stripe across the hips ran on down
        # over the legs' next one, a U of it over the crotch (bottom018, 033))
        cut = brief(cl, yc)
        down = pv.op(cut, below(yc - 1), I)
        for p in pieces:
            if p["bone"] == "pelvis":
                if p.get("base"):
                    p["d"] = pv.op(p["d"], pv.op(p["d"].transform(1, 0, 0, 1, 0, BRIEF_REACH), down, I), U)
                p["d"] = pv.op(p["d"], cut, I)
        fill = []
        for s, paint, r, cut_ in drawn:
            if (r in (LEG_L, LEG_R) and cut_ == "piece") or (cut_ != "piece" and s.bounds[3] > yc and not seam_line(s, paint)):
                # (each side warped as its leg is, the thighs' own warp there (blended), so it meets what the thigh shows
                # below the round. The legs' pieces as drawn, so only where the legs drew: the drawn pelvis's base
                # reaches 0.34 under its pattern there (bottom033's stripes), the stripes' ends were left bare)
                low = pv.op(s, below(yc - 2), I)
                # (a line down the middle in two whatever leg's region it was drawn in: as its halves over the crotch)
                halves = {"L": low} if r == LEG_L and not middle_line(s) else {"R": low} if r == LEG_R and not middle_line(s) \
                    else {"L": pv.op(low, left, I), "R": pv.op(low, left, D)}
                for sd, half in halves.items():
                    part = pv.op(warp_path(half, lw(sd)), cut, I) if not empty(half) else None
                    if part is not None and not empty(part):
                        fill.append({"bone": "pelvis", "d": part, **paint, "_sd": sd})
        # each joined to the pelvis's piece of its paint (one shape: only meeting, the base showed between their soft
        # pixels, a line across the crotch (bottom033's stripes), and a see-through one laid twice where they overlapped
        # (bottom025)); one the pelvis has none of goes over its base, under its pattern (a line drawn on across the
        # crotch, bottom015's cords, runs on over it: over all of the pelvis, the legs' base cut the cords' ends off)
        key = lambda p: tuple(sorted((k, v) for k, v in p.items() if k not in ("bone", "d", "base", "side", "_sd")))  # noqa: E731
        at = next((k for k, p in enumerate(pieces) if p["bone"] == "pelvis" and p.get("base")), None)
        for f in fill:
            sd_ = f.pop("_sd")  # (a half laid by its side's leg takes that side's only)
            same = sorted([p for p in pieces if p["bone"] == "pelvis" and key(p) == key(f) and p.get("side", sd_) == sd_],
                          key=lambda p: p.get("side") != sd_)
            if same:
                # (less what those already paint: the drawn pelvis reaches 0.37 under the crotch, over the legs' tops,
                # and a see-through paint laid twice there was a band across (bottom013's star, bottom025's checks))
                for p in same:
                    f["d"] = pv.op(f["d"], p["d"], D)
                same[0]["d"] = pv.op(same[0]["d"], f["d"], U)
            elif at is not None:
                at += 1
                pieces.insert(at, f)
        pieces = [p for p in pieces if not empty(p["d"])]

    lab_hem = LAB_HEM.get(f"{slot}/{item}")
    if lab_hem:
        for sd in base:
            y1, calf = lab[sd]["knee"][1] + lab_hem, lab[sd]["calf"]
            own = [p for p in pieces if p["bone"] == "calf" + sd]
            (a0, a1), (b0, b1) = row(own[0]["d"], y1), row(calf, y1)

            def ease(q):
                k = max(0.0, 1 - max(0.0, q[1] - y1) / LAB_HEM_EASE) ** 2
                return q[0] + k * (a0 - b0 + (a1 - a0 - b1 + b0) * (q[0] - b0) / (b1 - b0)), q[1]
            own[0]["d"] = pv.op(pv.op(own[0]["d"], above(y1), I), warp_path(pv.op(calf, below(y1 - 0.05), I), ease), U)
            pieces = [p for p in pieces if p not in own[1:]]

    knees = {}
    for sd, (s, paint) in base.items():
        mp = maps[sd]
        # the knee's round (the page's elbowFillet): the leg's two edges through the knee, each half's
        K = lab[sd]["knee"]
        th = [p["d"] for p in pieces if p["bone"] == "thigh" + sd and p.get("base") and not p.get("seam") and not p.get("under")]
        cf = [p["d"] for p in pieces if p["bone"] == "calf" + sd and p.get("base") and not p.get("seam") and not p.get("under")]
        if not th or not cf:
            continue
        th_s, cf_s = th[0], cf[0]
        rows_t = [row(th_s, K[1] - k) for k in EDGE_ROWS]
        rows_c = [row(cf_s, K[1] + k) for k in EDGE_ROWS]
        if None in rows_t or None in rows_c:
            continue
        lines = []
        for j in (0, 1):
            def at(rows, ys, y):
                (x0, x1), (y0_, y1_) = (rows[0][j], rows[1][j]), ys
                return [x0 + (x1 - x0) * (y - y0_) / (y1_ - y0_), y]
            yt = (K[1] - EDGE_ROWS[0], K[1] - EDGE_ROWS[1])
            yf = (K[1] + EDGE_ROWS[0], K[1] + EDGE_ROWS[1])
            lines.append({"u0": at(rows_t, yt, K[1]), "u1": at(rows_t, yt, K[1] - 6),
                          "f0": at(rows_c, yf, K[1]), "f1": at(rows_c, yf, K[1] + 6)})
        knees[sd] = {"half": (rows_t[0][1] - rows_t[0][0]) / 2, "lines": lines,
                     "paint": {k: v for k, v in paint.items() if k in ("fill", "fill-opacity", "opacity", "data-color")}}
    # where the skin shows from (each side's lowest point less SKIN_UNDER), and each leg near itself (the other
    # leg's seam half shows there)
    hem, near = {}, []
    for sd in "LR":
        own = [p["d"] for p in pieces if p["bone"] in ("thigh" + sd, "calf" + sd) and not p.get("seam")]
        if own:
            low = max(q.bounds[3] for q in own)
            if lab_hem:  # (its hem arches over the shoe: the arch's top, the shoe drawn from there)
                calf = next(p["d"] for p in pieces if p["bone"] == "calf" + sd)
                x = sum(row(calf, lab[sd]["knee"][1] + lab_hem)) / 2
                low = pv.op(calf, splitting._polygon([(x - 0.1, -pv.FAR), (x + 0.1, -pv.FAR), (x + 0.1, pv.FAR), (x - 0.1, pv.FAR)]), I).bounds[3] - 0.3  # (a hair under the trousers)
            hem[sd] = round(low - SKIN_UNDER, 3)
        for bone in ("thigh" + sd, "calf" + sd):
            body = pathops.Path()
            for p in pieces:
                if p["bone"] == bone and not p.get("seam"):
                    body = pv.op(body, p["d"], U)
            if empty(body):
                continue
            ring = body.transform()
            ring.stroke(SEAM_NEAR * 2, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
            ring.convertConicsToQuads()
            near.append({"bone": bone, "d": pv.op(ring, body, U), "near": True})
    stripe_rows = None if legs_only or skirt else stripe_rows_of(pieces)
    pieces += near
    rows_ = []
    if not legs_only and not skirt and not splitting._empty(hips):  # the pelvis across, down to the crotch (the page's 맞닿는 곳 맞춤)
        for y in np.arange(math.ceil(hips.bounds[1] * 2) / 2, yc, 0.5):
            r_ = row(hips, float(y))
            if r_:
                rows_.append([round(float(y), 3), round(float(r_[0]), 3), round(float(r_[1]), 3)])
    return {"id": (f"{slot}/{item}" if slot != "base" else "base/legs") + (f"#{mode}" if mode else ""),
            "kind": "legs" if legs_only else "bottom", **({"skirt": True} if skirt else {}), **({"noSkin": True} if lab_hem else {}), "hem": hem, "crotch": round(float(yc), 3), "pelvisRows": rows_,
            # the pelvis's round bottom (BRIEF) as [x, y] from left to right: the page's thighs go with the pelvis
            # there, so the stripes run on across it (pelvisMove)
            **({} if legs_only or skirt else {"brief": brief_line(cl, yc)}),
            **({"stripeRows": stripe_rows} if stripe_rows else {}),
            # the pelvis's half width at the crotch as worn (the page bends it toward the thighs out to there)
            "half": round(float((row(hips, yc - 0.3)[1] - row(hips, yc - 0.3)[0]) / 2), 3) if not legs_only and row(hips, yc - 0.3) else None,
            "knees": {sd: {**k, "lines": [{q: [round(float(v), 3) for v in p] for q, p in ln.items()} for ln in k["lines"]],
                           "half": round(float(k["half"]), 3)} for sd, k in knees.items()},
            "pieces": [{**p, "d": d_of(p["d"])} for p in pieces if not empty(p["d"])]}
