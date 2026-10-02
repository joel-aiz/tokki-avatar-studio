"""Where the arms and legs of the body and of an outfit are: regions drawn as polygons.

An outfit is cut into pieces at these borders (splitting.py) and each piece moves with one
limb, so a shirt's side seam stays on the torso while its sleeve swings with the arm.

- An arm reaches from its shoulder down to below its hand, on the arm's side of the seam
  between arm and torso, and no farther from the arm's centerline than the arm's radius and
  the SLEEVE_MARGIN a sleeve may puff out: a loose side seam or a skirt next to the hand
  stays on the torso. The seam runs from the shoulder pivot down to the inner armpit (as the
  body's labels always did), then down the gap between arm and torso: the outfit's own gap
  where it has one near the body's, else the middle of the body's. An outfit's arm ends at
  its cuff (sleeve_end): a sleeve wraps the arm's outer edge too, where a loose body panel
  lying over the arm's inner edge does not; below the cuff (and on a sleeveless top) it is torso.
  Outward, away from the torso, nothing else is in the way: an outfit's arm reaches as far out as
  its sleeve does (a sleeve puffed wider than SLEEVE_MARGIN, measured row by row along the arm).
- A leg is below the crotch, on its side of the line drawn between the legs. Only an outfit
  drawn with the legs apart (trousers, socks, shoes, the body) is cut there (has_legs); a
  skirt stays on the torso.
Everything else is torso.
"""
import numpy as np
from scipy import ndimage

TORSO, ARM_L, ARM_R, LEG_L, LEG_R, SKIRT = 1, 2, 3, 4, 5, 6  # SKIRT: across the legs, flaring with them
SLEEVE_MARGIN = 0.6    # arm radii past the arm's own edge a sleeve may reach
OWN_GAP_REACH = 1.0    # arm radii around the body's gap where the outfit's own gap is looked for
FAR = 10_000.0         # "off the canvas" for polygon corners
CUFF_SAMPLE = 0.7      # arm radii out from the centerline where a sleeve is looked for
GLOVE_MARGIN = 2.0     # px above where the outfit wraps the arm again that its glove zone starts (glove_zones)
CUFF_MARGIN = 0.3     # arm radii past the cuff that still belong to the arm (the cuff's own edge)
NO_ARMS = {"bottom", "socks", "shoes"}           # slots that never follow the arms
ALWAYS_LEGS = {"socks", "shoes"}                 # drawn one per leg
# an outfit drawn with more points than this is not moved with the legs: every point of a piece that bends is written
# again each other frame, and a knit skirt of 15,000 points (bottom012) made one motion's file 17 MB. It stays as
# drawn, and the avatar wearing it keeps its legs still (motion_types.LEGFIX). The other outfits have 350 at the most
HEAVY_POINTS = 2000
HEAVY_SLOTS = ("bottom", "socks", "shoes")       # the slots it is measured in: the ones going with the legs alone


def row_runs(row):
    padded = np.concatenate([[False], row, [False]])
    d = np.diff(padded.astype(np.int8))
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0] - 1))


def body_gaps(body_mask, geo):
    """{side: (ys, x)}: the middle of the gap between each arm and the torso, per row from the
    armpit down to the bottom of the hands (a straight fit through the rows that show it)."""
    rows = [(y, row_runs(body_mask[y])) for y in range(geo["armpit_y"], geo["arm_bottom_y"])]
    rows = [(y, r) for y, r in rows if len(r) == 3]
    ys = np.array([y for y, _ in rows], float)
    out = {}
    for side, (a, b) in (("L", (0, 1)), ("R", (1, 2))):
        mid = [(r[a][1] + r[b][0]) / 2 for _, r in rows]
        fit = np.polyfit(ys, mid, 1)
        all_ys = np.arange(geo["armpit_y"], geo["arm_bottom_y"] + 1, dtype=float)
        out[side] = (all_ys, np.polyval(fit, all_ys))
    return out


def own_gaps(gaps, outfit_mask, geo):
    """The body's gaps moved to the outfit's own gap between sleeve and body where the outfit
    shows one near it (a run of background in the row), smoothed over the rows. A line drawn
    between sleeve and body counts as a gap: leave it out of outfit_mask (splitting.line_mask)."""
    if outfit_mask is None or not outfit_mask.any():
        return gaps
    out = {}
    for side, (ys, xs) in gaps.items():
        reach = OWN_GAP_REACH * geo["arms"][side]["radius"]
        found = np.full(len(ys), np.nan)
        for i, (y, x) in enumerate(zip(ys.astype(int), xs)):
            if not 0 <= y < outfit_mask.shape[0]:
                continue
            lo, hi = int(max(x - reach, 0)), int(min(x + reach, outfit_mask.shape[1] - 1))
            row = outfit_mask[y, lo:hi + 1]
            if row.all() or not row.any():
                continue  # the outfit covers the gap here, or is not here at all: the body decides
            runs = row_runs(~row)
            holes = [(a + lo, b + lo) for a, b in runs if a > 0 and b < len(row) - 1]
            # nothing on the torso's side (a sleeve hanging below the body's hem): the whole
            # sleeve is arm, the seam just past its inner edge
            open_l = [a + lo for a, b in runs if b == len(row) - 1 and a > 0]  # the torso is to the right
            open_r = [b + lo for a, b in runs if a == 0 and b < len(row) - 1]  # the torso is to the left
            if holes:  # a gap inside the outfit's own row near the body's gap
                a, b = min(holes, key=lambda h: abs((h[0] + h[1]) / 2 - x))
                found[i] = (a + b) / 2
            elif side == "L" and open_l and open_l[0] > x:
                found[i] = open_l[0] + 0.5
            elif side == "R" and open_r and open_r[0] < x:
                found[i] = open_r[0] - 0.5
        if np.isfinite(found).sum() >= 3:
            filled = np.where(np.isfinite(found), found, xs)
            # a smooth seam, not a pixel staircase: where the outfit shows its gap, through the rows
            # that show it (outliers out); past them the body's gap, eased in from the last one
            at = np.flatnonzero(np.isfinite(found))
            seen = ndimage.median_filter(found[at], size=3, mode="nearest")
            inside = np.interp(ys, ys[at], seen)
            ease = np.where(ys < ys[at[0]], np.exp(-(ys[at[0]] - ys) / 8.0),
                            np.where(ys > ys[at[-1]], np.exp(-(ys - ys[at[-1]]) / 8.0), 1.0))
            first, last = seen[0] - xs[at[0]], seen[-1] - xs[at[-1]]
            offset = np.where(ys < ys[at[0]], first, last)
            xs = np.where((ys >= ys[at[0]]) & (ys <= ys[at[-1]]), inside, xs + offset * ease)
        out[side] = (ys, xs)
    return out


def _capsule(a, b, r, n=16):
    """Polygon of all points within r of the segment a-b."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    ang = np.arctan2(*(b - a)[::-1])
    cap = lambda c, start: [c + r * np.array([np.cos(t), np.sin(t)]) for t in np.linspace(start, start + np.pi, n)]  # noqa: E731
    return np.array(cap(b, ang - np.pi / 2) + cap(a, ang + np.pi / 2))


def sleeve_end(arm, outward, mask, steps=60):
    """How far down the arm (param 0 shoulder .. 1 hand) the outfit wraps the arm's outer edge:
    the sleeve's cuff. 0: no sleeve. mask None: the whole arm (the body).
    Below a gap of bare arm the outfit wraps the arm again only where it covers both its edges (a long glove under
    a short puffed sleeve, setup010~014: the glove was left at the hip, the arm moving out of it); a skirt behind
    the hand covers its inner edge only."""
    if mask is None:
        return 1.0
    sh, hand = np.asarray(arm["shoulder"], float), np.asarray(arm["hand"], float)
    axis = hand - sh
    normal = np.array([axis[1], -axis[0]]) / np.linalg.norm(axis)
    if normal[0] * outward < 0:
        normal = -normal
    H, W = mask.shape

    def covered(p):
        x, y = p
        return 0 <= int(y) < H and 0 <= int(x) < W and bool(mask[int(y), int(x)])

    return _sleeve_runs(arm, normal, covered, steps)[0]


def _sleeve_runs(arm, normal, covered, steps=60):
    """(sleeve_end, where the outfit wraps the arm again below a gap of bare arm or None): see sleeve_end."""
    sh, hand = np.asarray(arm["shoulder"], float), np.asarray(arm["hand"], float)
    axis = hand - sh
    end, started, gap, again = 0.0, False, False, None
    for t in np.linspace(0.05, 1.0, steps):
        center = sh + t * axis
        outer = covered(center + normal * CUFF_SAMPLE * arm["radius"])
        if gap and outer and again is None:
            again = t  # (a band at the glove's top wraps the outer edge first)
        if outer and (not gap or covered(center - normal * CUFF_SAMPLE * arm["radius"])):
            end, started = t, True
        elif started:
            gap = True
        if gap and not outer and end < (again or 0):
            again = None  # an outer edge only, then bare again: not a glove's top
    return end, (again if again is not None and end >= again else None)


def glove_zones(geo, mask, steps=60):
    """{ARM_L / ARM_R: polygon} of the arms' part below a gap of bare arm where the outfit wraps the arm again (a
    long glove under a short puffed sleeve): the canvas past a line across the arm there, GLOVE_MARGIN px above.
    In it an outline lying mostly on the arm goes with the arm whole (the glove, the band at its top: cut at the
    seam, half of the band stayed on the body), and a path lying mostly on the torso is not cut (a skirt under
    the glove at the hip: a notch of it went with the arm)."""
    out = {}
    H, W = mask.shape

    def covered(p):
        x, y = p
        return 0 <= int(y) < H and 0 <= int(x) < W and bool(mask[int(y), int(x)])

    for side, label, outward in (("L", ARM_L, -1.0), ("R", ARM_R, 1.0)):
        arm = geo["arms"][side]
        sh, hand = np.asarray(arm["shoulder"], float), np.asarray(arm["hand"], float)
        axis = hand - sh
        normal = np.array([axis[1], -axis[0]]) / np.linalg.norm(axis)
        if normal[0] * outward < 0:
            normal = -normal
        _, again = _sleeve_runs(arm, normal, covered, steps)
        if again is None:
            continue
        along = axis / np.linalg.norm(axis)
        across = np.array([-along[1], along[0]])
        start = sh + again * axis - along * GLOVE_MARGIN
        past = np.array([start + FAR * across, start - FAR * across,
                         start - FAR * across + FAR * along, start + FAR * across + FAR * along])
        # as wide as the arm (not its seam: the band at a glove's top lies over it, half of it on the body's side)
        capsule = _capsule(sh, hand, arm["radius"] * (1 + SLEEVE_MARGIN))
        zone = _clip_convex(capsule, past)
        if len(zone) < 3:
            zone = _clip_convex(capsule, past[::-1])  # (the clip keeps the left of each edge)
        out[label] = [tuple(p) for p in zone]
    return out


SEAM_EASE = 6     # rows each way a seam's x is averaged over (_eased)
SEAM_STEP = 1.5   # px: rows further off than this are another stretch of the seam, not averaged in


def _eased(xs):
    """The seam's x per row, a pixel's steps eased out: each row the mean of the rows near it (SEAM_EASE each way)
    that lie within SEAM_STEP px of it. A slanting seam (a coat's side under the sleeve) is whole pixels row by row,
    a stair of 1 px steps; the torso piece cut along it showed them once the arm lifted. A real jump stays."""
    xs = np.asarray(xs, float)
    out = xs.copy()
    for i in range(len(xs)):
        near = xs[max(0, i - SEAM_EASE):i + SEAM_EASE + 1]
        out[i] = near[np.abs(near - xs[i]) <= SEAM_STEP].mean()
    return out


def arm_polygons(geo, gaps, mask=None):
    """{ARM_L: (side polygon, reach polygon), ARM_R: ...}: the arm is inside both. mask: the
    outfit's own (its arm ends at its cuff, sleeve_end); None: the body's whole arm."""
    out = {}
    for side, label, outward in (("L", ARM_L, -1.0), ("R", ARM_R, 1.0)):
        arm = geo["arms"][side]
        end = sleeve_end(arm, outward, mask)
        if end <= 0:
            continue  # sleeveless
        sx, sy = arm["shoulder"]
        ys, xs = gaps[side]
        xs = _eased(xs)
        ax, ay = xs[0], ys[0]  # inner armpit: the seam starts up at the shoulder pivot
        seam = [(sx, sy)] + [(x, y) for x, y in zip(xs, ys)]
        bottom = ys[-1] + arm["radius"]
        seam.append((xs[-1], bottom))
        far = outward * FAR
        side_poly = np.array([(far, sy)] + seam + [(far, bottom)])
        sh, hand = np.asarray(arm["shoulder"], float), np.asarray(arm["hand"], float)
        cuff = sh + (hand - sh) * min(end + CUFF_MARGIN * arm["radius"] / np.linalg.norm(hand - sh), 1.0)
        if mask is not None:  # as wide outward as the sleeve is drawn
            reach = _sleeve_band(arm, outward, mask, end)
        else:
            reach = _capsule(sh, hand, arm["radius"] * (1 + SLEEVE_MARGIN))
        if mask is None and end < 1.0:  # cut square at the cuff, not rounded past it
            axis = (hand - sh) / np.linalg.norm(hand - sh)
            normal = np.array([-axis[1], axis[0]])
            back = sh - axis * FAR
            reach_limit = np.array([back + normal * FAR, cuff + normal * FAR, cuff - normal * FAR, back - normal * FAR])
            reach = _clip_convex(reach, reach_limit)
        out[label] = (side_poly, reach)
    return out


def _sleeve_band(arm, outward, mask, end, steps=48):
    """The arm's reach for an outfit: a band along the arm from above the shoulder to the cuff
    (end: sleeve_end; a full sleeve reaches past the hand), SLEEVE_MARGIN wide on the torso's side
    and on the outer side as wide as the outfit's own run outward from the arm's centerline."""
    sh, hand = np.asarray(arm["shoulder"], float), np.asarray(arm["hand"], float)
    length = np.linalg.norm(hand - sh)
    axis = (hand - sh) / length
    normal = np.array([axis[1], -axis[0]])
    if normal[0] * outward < 0:
        normal = -normal
    r, base = arm["radius"], arm["radius"] * (1 + SLEEVE_MARGIN)
    t0 = -base / length
    t1 = 1 + base / length if end >= 1.0 else end + CUFF_MARGIN * r / length
    H, W = mask.shape
    outer, inner = [], []
    for t in np.linspace(t0, t1, steps):
        c = sh + t * (hand - sh)
        reach = base
        for d in np.arange(0, 6 * r, 0.5):  # the sleeve's own run outward from the centerline
            x, y = c + normal * d
            if not (0 <= int(y) < H and 0 <= int(x) < W and mask[int(y), int(x)]):
                reach = max(reach, d + 1.0) if d > 0 else reach
                break
        outer.append(c + normal * reach)
        inner.append(c - normal * base)
    return np.array(outer + inner[::-1])


def _clip_convex(poly, clip):
    """Sutherland-Hodgman: the polygon cut to the inside of a convex polygon (both as (N, 2))."""
    def inside(p, a, b):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= 0

    orient = np.sign(sum((q[0] - p[0]) * (q[1] + p[1]) for p, q in zip(clip, np.roll(clip, -1, axis=0))))
    if orient > 0:  # make the clip polygon's inside the left of its edges
        clip = clip[::-1]
    out = list(poly)
    for a, b in zip(clip, np.roll(clip, -1, axis=0)):
        if not out:
            break
        src, out = out, []
        for p, q in zip(src, src[1:] + src[:1]):
            pin, qin = inside(p, a, b), inside(q, a, b)
            if pin:
                out.append(p)
            if pin != qin:
                d = np.asarray(q) - np.asarray(p)
                e = b - a
                t = ((a[0] - p[0]) * e[1] - (a[1] - p[1]) * e[0]) / (d[0] * e[1] - d[1] * e[0])
                out.append(np.asarray(p) + t * d)
    return np.array(out)


def leg_polygons(geo):
    """{LEG_L: polygon, LEG_R: polygon}: below the crotch, each side of the line between the legs."""
    x, y = geo["leg_split_x"], geo["crotch_y"]
    return {LEG_L: np.array([(-FAR, y), (x, y), (x, FAR), (-FAR, FAR)]),
            LEG_R: np.array([(x, y), (FAR, y), (FAR, FAR), (x, FAR)])}


def has_legs(slot, paths_canvas, mask, geo):
    """Is the outfit drawn with the legs apart below the crotch (trousers), not across them (a
    skirt)? Socks and shoes always are. Else: a thin line drawn along the leg split, or no
    outfit on the split for most of the rows it covers below the crotch."""
    if slot in ALWAYS_LEGS:
        return True
    x, crotch = geo["leg_split_x"], geo["crotch_y"]
    for sub in paths_canvas:  # a divider line like the body's
        (x0, y0), (x1, y1) = sub.min(axis=0), sub.max(axis=0)
        if x1 - x0 <= 4 and abs((x0 + x1) / 2 - x) <= 3 and y1 > crotch + 10:
            return True
    if mask is None:
        return False
    # only across the legs: a long sleeve hangs below the crotch too
    reach = 2 * max(leg["radius"] for leg in geo["legs"].values())
    lo, hi = int(max(x - reach, 0)), int(min(x + reach, mask.shape[1] - 1))
    rows = [y for y in range(int(crotch) + 2, mask.shape[0]) if mask[y, lo:hi + 1].any()]
    if not rows:
        return False
    xi = int(round(x))
    split_open = [not mask[y, max(xi - 1, 0):xi + 2].all() for y in rows]
    return float(np.mean(split_open)) > 0.5


def region_map(shape, geo, arm_polys=None, legs=False):
    """Label map over the canvas (TORSO / ARM_* / LEG_*) from the region polygons: arms win
    over legs (a hand hangs beside the hip)."""
    import cv2
    H, W = shape
    labels = np.full((H, W), TORSO, np.int8)

    def fill(poly):
        m = np.zeros((H, W), np.uint8)
        cv2.fillPoly(m, [np.round(np.clip(poly, -4 * W, 4 * W)).astype(np.int32)], 1)
        return m.astype(bool)

    if legs:
        for label, poly in leg_polygons(geo).items():
            labels[fill(poly)] = label
    for label, (side_poly, reach) in (arm_polys or {}).items():
        labels[fill(side_poly) & fill(reach)] = label
    return labels


def label_points(label_map, pts):
    H, W = label_map.shape
    xi = np.clip(np.round(pts[:, 0]).astype(int), 0, W - 1)
    yi = np.clip(np.round(pts[:, 1]).astype(int), 0, H - 1)
    return label_map[yi, xi]
