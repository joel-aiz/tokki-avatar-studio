"""Morph targets (blend shapes) for parts whose outline changes shape, e.g. a mouth
opening. A target has the same vertex structure as the rest shape, so players
interpolate between keyframed shapes on their own (no per-frame bake).

Coordinates are part-local (the part's layer keeps its position and bone).
"""
import numpy as np

from rig_model import EASE_IN_OUT
from svg_to_lottie import bezier_points, subdivide

MOUTH_PIECE_LEN = 3.0  # px; the flat mouth edges are split so they can curve


def subdivided_rest(paths):
    """Rest points with short segments (so flat edges can curve) and their bbox."""
    rest = []
    for p in paths:
        subs = []
        for b in p["subpaths"]:
            subs.append(subdivide(bezier_points(b), b["closed"], lambda c: np.ceil(
                sum(np.linalg.norm(c[i + 1] - c[i]) for i in range(3)) / MOUTH_PIECE_LEN)))
        rest.append(subs)
    allv = np.concatenate([s.reshape(-1, 2) for p in rest for s in p])
    return rest, (*allv.min(axis=0), *allv.max(axis=0))


def mouth_bend_target(paths, bend=7.0, width_scale=0.85):
    """Closed mouth arched like an upside-down U: corners drop by `bend` px
    (parabolic in x), the bar keeps its thickness. Used for frowns."""
    rest, (x0, y0, x1, y1) = subdivided_rest(paths)
    cx, hw = (x0 + x1) / 2, (x1 - x0) / 2

    def field(q):
        u = (q[:, 0] - cx) / hw
        return np.stack([cx + (q[:, 0] - cx) * width_scale, q[:, 1] + bend * u * u], axis=1)

    target = [[field(s.reshape(-1, 2)).reshape(s.shape) for s in p] for p in rest]
    return rest, target


class MouthShape:
    """An open (or bent) mouth as a map of the flat rest bar. A rest point at
    relative x u (-1..1) and relative height v (0 top edge, 1 bottom edge) goes
    to a point between the shape's top and bottom edges:

      width      x scale, from width_top (v=0) to width_bottom (v=1)
      top edge   y0 + top_curve*u^2 - top_arch*round(u) + tilt*u
      bottom     y0 + h + depth*round(u) - bottom_bump*(1-u^2) + bottom_curve*u^2 + tilt*u
      round(u)   sqrt(1 - (corner*u)^2): 1 = half-ellipse bottom, lower = flatter

    top_curve > 0 drops the corners (a frown), < 0 lifts them (a grin);
    top_arch lifts the middle of the top edge (an oval); bottom_bump raises the
    middle of the bottom edge (a grimace); tilt makes it lopsided (px at u=1).
    depth 0 keeps the bar's thickness. `tongue` is the tongue's height as a
    fraction of the opening (0: no tongue shows)."""

    def __init__(self, width_top=1.0, width_bottom=None, depth=0.0, corner=0.9, top_curve=0.0, top_arch=0.0,
                 bottom_bump=0.0, bottom_curve=0.0, tilt=0.0, tongue=0.0):
        self.wt, self.wb = width_top, width_top if width_bottom is None else width_bottom
        self.depth, self.corner, self.tongue = depth, corner, tongue
        self.top_curve, self.top_arch, self.bottom_bump = top_curve, top_arch, bottom_bump
        self.bottom_curve, self.tilt = bottom_curve, tilt

    def edges(self, u, y0, h):
        rnd = np.sqrt(np.clip(1 - (self.corner * u) ** 2, 0, None))
        top = y0 + self.top_curve * u * u - self.top_arch * rnd + self.tilt * u
        bottom = (y0 + h + self.depth * rnd - self.bottom_bump * (1 - u * u) + self.bottom_curve * u * u
                  + self.tilt * u)
        return top, bottom


def mouth_bbox(paths):
    return subdivided_rest(paths)[1]


def mouth_shape_target(paths, shape):
    """(rest, target) for a MouthShape: per path, per subpath (N, 3, 2) arrays."""
    rest, (x0, y0, x1, y1) = subdivided_rest(paths)
    cx, hw, h = (x0 + x1) / 2, (x1 - x0) / 2, max(y1 - y0, 1e-6)

    def field(q):
        u = np.clip((q[:, 0] - cx) / hw, -1, 1)
        v = np.clip((q[:, 1] - y0) / h, 0, 1)
        x = cx + (q[:, 0] - cx) * (shape.wt + v * (shape.wb - shape.wt))
        top, bottom = shape.edges(u, y0, h)
        return np.stack([x, top + v * (bottom - top)], axis=1)

    return rest, [[field(s.reshape(-1, 2)).reshape(s.shape) for s in p] for p in rest]


TONGUE_SPAN, TONGUE_POINTS = 0.72, 14  # tongue width (fraction of the mouth bottom), points per edge


def tongue_d(points):
    """Closed polygon path for the tongue (straight segments)."""
    return "M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in points) + "Z"


def tongue_points(paths, shape):
    """Tongue outline for a mouth shape: a dome lying on the mouth's bottom edge,
    `shape.tongue` of the opening tall. Every shape gives the same number of
    points, so they blend; shapes without a tongue give the rest (a speck at
    the middle of the bar's bottom edge)."""
    x0, y0, x1, y1 = mouth_bbox(paths)
    cx, hw, h = (x0 + x1) / 2, (x1 - x0) / 2, y1 - y0
    us = np.linspace(-TONGUE_SPAN, TONGUE_SPAN, TONGUE_POINTS)
    if shape is None or shape.tongue <= 0:
        speck = np.linspace(-0.05, 0.05, TONGUE_POINTS)
        return [(cx + s, y1 - 0.02) for s in speck] + [(cx + s, y1 - 0.04) for s in speck[::-1]]
    top0, bottom0 = shape.edges(np.array(0.0), y0, h)
    height = shape.tongue * float(bottom0 - top0)
    _, bottom = shape.edges(us, y0, h)
    xs = cx + us * hw * shape.wb
    lower = [(x, y - 0.6) for x, y in zip(xs, bottom)]
    dome = np.sqrt(np.clip(1 - (us / TONGUE_SPAN) ** 2, 0, None))
    # a minimum thickness at the ends: a zero-length edge would be dropped by the
    # path parser and the shapes would no longer have the same points
    upper = [(x, y - 0.6 - max(height * d, 0.3)) for x, y, d in zip(xs, bottom, dome)]
    return lower + upper[::-1]


def blend(rest, target, w):
    return [[r + w * (t - r) for r, t in zip(rp, tp)] for rp, tp in zip(rest, target)]


def morph_keys(rig, motion, part_name):
    """Keyframes for a morphing part: (times, eases, shapes per key) or None.

    shapes[k][path][sub] = (N, 3, 2). Several targets add up (each moves the
    rest shape by weight * its offset); their tracks are keyed at the union of
    their key times. A segment keeps the tracks' ease when they agree on it,
    else it eases in and out — so tracks meant to move together should share
    key times.
    """
    # a follower part (e.g. the tongue) morphs with the tracks of its leader (the mouth)
    tracks = motion.morphs.get(part_name) or motion.morphs.get(rig.morph_follow.get(part_name))
    if not tracks:
        return None
    targets = rig.morph_targets[part_name]
    items = [(targets[name], track) for name, track in tracks.items()]
    rest = items[0][0][0]
    times = sorted({t for _, track in items for t, _ in track.keys})
    eases = []
    for t0, t1 in zip(times, times[1:]):
        seg = {track.eases[next(i for i, (k, _) in enumerate(track.keys[1:]) if k >= t1)]
               for _, track in items if track.keys[0][0] < t1 <= track.keys[-1][0]}
        eases.append(seg.pop() if len(seg) == 1 else EASE_IN_OUT)
    shapes = []
    for t in times:
        shape = [[r.copy() for r in rp] for rp in rest]
        for (_, target), track in items:
            w = float(track.value(t))
            for sp, rp, tp in zip(shape, rest, target):
                for s, r, tt in zip(sp, rp, tp):
                    s += w * (tt - r)
        shapes.append(shape)
    return times, eases, shapes


def scale_each_target(paths, k):
    """Scale every subpath about its own center by k (e.g. each pupil in place).
    Scaling the whole part with a bone would pull both pupils toward their
    common center, out of the eye whites."""
    rest = [[bezier_points(b) for b in p["subpaths"]] for p in paths]
    target = []
    for p in rest:
        subs = []
        for s in p:
            v = s[:, 0]
            c = (v.min(axis=0) + v.max(axis=0)) / 2
            subs.append(c + k * (s - c))
        target.append(subs)
    return rest, target
