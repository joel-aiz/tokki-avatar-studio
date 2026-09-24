"""Where the arms and legs of the body and of an outfit are: regions drawn as polygons.

An outfit is cut into pieces at these borders (splitting.py) and each piece moves with one
limb, so a shirt's side seam stays on the torso while its sleeve swings with the arm.

- An arm reaches from its shoulder down to below its hand, on the arm's side of the seam
  between arm and torso, and no farther from the arm's centerline than the arm's radius and
  the SLEEVE_MARGIN a sleeve may puff out: a loose side seam or a skirt next to the hand
  stays on the torso. The seam runs from the shoulder pivot down to the inner armpit (as the
  body's labels always did), then down the gap between arm and torso: the outfit's own gap
  where it has one near the body's, else the middle of the body's.
- A leg is below the crotch, on its side of the line drawn between the legs. Only an outfit
  drawn with the legs apart (trousers, socks, shoes, the body) is cut there (has_legs); a
  skirt stays on the torso.
Everything else is torso.
"""
import numpy as np
from scipy import ndimage

TORSO, ARM_L, ARM_R, LEG_L, LEG_R = 1, 2, 3, 4, 5
SLEEVE_MARGIN = 0.6    # arm radii past the arm's own edge a sleeve may reach
OWN_GAP_REACH = 1.0    # arm radii around the body's gap where the outfit's own gap is looked for
FAR = 10_000.0         # "off the canvas" for polygon corners
NO_ARMS = {"bottom", "socks", "shoes"}           # slots that never follow the arms
ALWAYS_LEGS = {"socks", "shoes"}                 # drawn one per leg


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
    shows one near it (a run of background in the row), smoothed over the rows."""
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
            holes = [(a + lo, b + lo) for a, b in row_runs(~row) if a > 0 and b < len(row) - 1]
            if holes:  # a gap inside the outfit's own row near the body's gap
                a, b = min(holes, key=lambda h: abs((h[0] + h[1]) / 2 - x))
                found[i] = (a + b) / 2
        if np.isfinite(found).sum() >= 3:
            filled = np.where(np.isfinite(found), found, xs)
            xs = ndimage.median_filter(filled, size=5, mode="nearest")
        out[side] = (ys, xs)
    return out


def _capsule(a, b, r, n=16):
    """Polygon of all points within r of the segment a-b."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    ang = np.arctan2(*(b - a)[::-1])
    cap = lambda c, start: [c + r * np.array([np.cos(t), np.sin(t)]) for t in np.linspace(start, start + np.pi, n)]  # noqa: E731
    return np.array(cap(b, ang - np.pi / 2) + cap(a, ang + np.pi / 2))


def arm_polygons(geo, gaps):
    """{ARM_L: (side polygon, reach polygon), ARM_R: ...}: the arm is inside both."""
    out = {}
    for side, label, outward in (("L", ARM_L, -1.0), ("R", ARM_R, 1.0)):
        arm = geo["arms"][side]
        sx, sy = arm["shoulder"]
        ys, xs = gaps[side]
        ax, ay = xs[0], ys[0]  # inner armpit: the seam starts up at the shoulder pivot
        seam = [(sx, sy)] + [(x, y) for x, y in zip(xs, ys)]
        bottom = ys[-1] + arm["radius"]
        seam.append((xs[-1], bottom))
        far = outward * FAR
        side_poly = np.array([(far, sy)] + seam + [(far, bottom)])
        reach = _capsule(arm["shoulder"], arm["hand"], arm["radius"] * (1 + SLEEVE_MARGIN))
        out[label] = (side_poly, reach)
    return out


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
