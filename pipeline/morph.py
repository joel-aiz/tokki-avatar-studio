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


MOUTH_REF_WIDTH = 46.3  # px: the faceexpression001 mouth bar; a narrower mouth opens as wide as it


class MouthFrame:
    """A mouth seen as a flat bar: (u, v) of each rest point, u -1..1 across, v 0..1 from the
    top edge to the bottom one at its x. A flat bar (faceexpression001) is itself; a curved
    mouth (faceexpression002's smile line) is read along its curve, so shapes map it as if flat.
    y0, h: the flat bar's top and thickness."""

    def __init__(self, rest):
        allv = np.concatenate([s.reshape(-1, 2) for p in rest for s in p])
        x0, _, x1, _ = (*allv.min(axis=0), *allv.max(axis=0))
        self.cx, self.hw = (x0 + x1) / 2, max((x1 - x0) / 2, 1e-6)
        outline = np.concatenate([s[:, 0] for p in rest for s in p])  # one closed shape (the lip line)
        xs = np.linspace(x0, x1, 61)
        a, b = outline, np.roll(outline, -1, axis=0)
        top, bottom = [], []
        for x in xs:
            lo, hi = np.minimum(a[:, 0], b[:, 0]), np.maximum(a[:, 0], b[:, 0])
            hit = (lo <= x + 1e-9) & (x - 1e-9 <= hi) & (hi > lo)
            t = (x - a[hit, 0]) / (b[hit, 0] - a[hit, 0])
            ys = a[hit, 1] + t * (b[hit, 1] - a[hit, 1])
            top.append(ys.min() if len(ys) else np.nan)
            bottom.append(ys.max() if len(ys) else np.nan)
        top, bottom = np.array(top), np.array(bottom)
        ok = ~np.isnan(top)
        self.xs, self.top, self.bottom = xs[ok], top[ok], bottom[ok]
        thick = self.bottom - self.top
        middle = np.abs(self.xs - self.cx) <= 0.6 * self.hw
        self.h = float(np.median(thick[middle])) if middle.any() else float(thick.max())
        self.y0 = float(np.mean(((self.top + self.bottom) / 2)[middle])) - self.h / 2 if middle.any() \
            else float(self.top.min())
        self.width = 2 * self.hw

    def uv(self, q):
        """v from the mouth's middle line at x and its thickness h (not the thickness at x): a flat
        bar reads as before, round ends included, and a curved one is straightened."""
        u = np.clip((q[:, 0] - self.cx) / self.hw, -1, 1)
        mid = np.interp(q[:, 0], self.xs, (self.top + self.bottom) / 2)
        v = np.clip((q[:, 1] - (mid - self.h / 2)) / self.h, 0, 1)
        return u, v

    def sized(self, shape):
        """The shape, as wide on a narrow mouth as on the reference bar when it opens."""
        k = min(max(MOUTH_REF_WIDTH / self.width, 1.0), 1.35) if shape.depth > 0 else 1.0
        if k == 1.0:
            return shape
        out = MouthShape.__new__(MouthShape)
        out.__dict__.update(shape.__dict__, wt=shape.wt * k, wb=shape.wb * k)
        return out


def mouth_bend_target(paths, bend=7.0, width_scale=0.85):
    """Closed mouth arched like an upside-down U: corners drop by `bend` px
    (parabolic in x), the bar keeps its thickness. Used for frowns."""
    rest, _ = subdivided_rest(paths)
    f = MouthFrame(rest)

    def field(q):
        u, v = f.uv(q)
        return np.stack([f.cx + (q[:, 0] - f.cx) * width_scale, f.y0 + v * f.h + bend * u * u], axis=1)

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
    fraction of the opening (0: no tongue shows); `teeth` scales the upper teeth made for a
    face drawn without them (teeth_points; 0: none show, as in a yawn)."""

    def __init__(self, width_top=1.0, width_bottom=None, depth=0.0, corner=0.9, top_curve=0.0, top_arch=0.0,
                 bottom_bump=0.0, bottom_curve=0.0, tilt=0.0, tongue=0.0, teeth=1.0):
        self.wt, self.wb = width_top, width_top if width_bottom is None else width_bottom
        self.depth, self.corner, self.tongue, self.teeth = depth, corner, tongue, teeth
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
    rest, _ = subdivided_rest(paths)
    f = MouthFrame(rest)
    shape = f.sized(shape)

    def field(q):
        u, v = f.uv(q)
        x = f.cx + u * f.hw * (shape.wt + v * (shape.wb - shape.wt))
        top, bottom = shape.edges(u, f.y0, f.h)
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
    f = MouthFrame(subdivided_rest(paths)[0])
    cx, hw, y0, h = f.cx, f.hw, f.y0, f.h
    y1 = y0 + h
    us = np.linspace(-TONGUE_SPAN, TONGUE_SPAN, TONGUE_POINTS)
    if shape is None or shape.tongue <= 0:
        speck = np.linspace(-0.05, 0.05, TONGUE_POINTS)
        return [(cx + s, y1 - 0.02) for s in speck] + [(cx + s, y1 - 0.04) for s in speck[::-1]]
    shape = f.sized(shape)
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


TONGUE_OUT = (0.62, 0.95)  # the stuck-out tongue's half width and length below the lips, x the mouth's half width


def tongue_out_points(paths):
    """The tongue stuck out ("메롱"): a round-tipped tongue hanging over the middle of the lower lip, its
    root tucked into the mouth. Same points as tongue_points, so it blends with every mouth shape."""
    f = MouthFrame(subdivided_rest(paths)[0])
    us = np.linspace(-TONGUE_SPAN, TONGUE_SPAN, TONGUE_POINTS)
    half, length = TONGUE_OUT[0] * f.hw, TONGUE_OUT[1] * f.hw
    y1 = f.y0 + f.h
    xs = f.cx + us / TONGUE_SPAN * half
    tip = np.sqrt(np.clip(1 - (us / TONGUE_SPAN) ** 2, 0, None))
    lower = [(x, y1 + 0.35 * length + 0.65 * length * t) for x, t in zip(xs, tip)]  # straight sides, round tip
    upper = [(x, y1 - 0.8) for x in xs]  # the root, just inside the lips
    return lower + upper[::-1]


# the upper teeth: half width (fraction of the mouth top, for a mouth opened at most TEETH_WIDE of
# the rest width: a wider shape keeps the teeth as wide), points per edge, height (fraction of
# the opening). About as big as in faceexpression002-05's angry mouth
TEETH_SPAN, TEETH_WIDE, TEETH_POINTS, TEETH_TALL = 0.6, 0.9, 13, 0.7


def teeth_points(paths, shape):
    """Upper teeth for a face drawn without them: two teeth hanging from the middle of the open
    mouth's top edge, each about as tall as it is wide (at most 70% of the opening: they may hide
    the top of the tongue), with round bottom corners, times the shape's `teeth`. Every shape
    gives the same points; a closed shape (or one without teeth) gives a speck under the middle
    of the bar's top edge."""
    f = MouthFrame(subdivided_rest(paths)[0])
    if shape is None or shape.depth <= 0 or shape.teeth <= 0:
        speck = np.linspace(-0.05, 0.05, TEETH_POINTS)
        return [(f.cx + s, f.y0 + 0.02) for s in speck] + [(f.cx + s, f.y0 + 0.04) for s in speck[::-1]]
    span = TEETH_SPAN * min(1.0, TEETH_WIDE / shape.wt)  # before sizing: a narrow mouth's teeth widen with it
    shape = f.sized(shape)
    us = np.linspace(-span, span, TEETH_POINTS)
    top, _ = shape.edges(us, f.y0, f.h)
    mid_top, mid_bottom = shape.edges(np.array(0.0), f.y0, f.h)
    tooth = span * f.hw * shape.wt  # one tooth's width
    tall = shape.teeth * min(TEETH_TALL * float(mid_bottom - mid_top), 0.95 * tooth)
    xs = f.cx + us * f.hw * shape.wt
    upper = [(x, y - 0.4) for x, y in zip(xs, top)]  # a hair into the lip: no gap
    # two teeth side by side, flat-sided with round bottom corners (a superellipse per tooth)
    k = np.abs(us) / span  # 0 middle .. 1 ends
    lobe = np.clip(1 - np.abs(2 * k - 1) ** 2.5, 0, None) ** (1 / 2.5)
    lower = [(x, y + max(tall * (0.3 + 0.7 * l), 0.3)) for x, y, l in zip(xs, top, lobe)]
    return upper + lower[::-1]


def side_target(rest, target, side, soft):
    """The target on one side only ("L": screen left, "R": screen right) of the part's middle: each
    point keeps its offset by how far it is on that side, handed over across `soft` x the part's width
    (small for parts in two pieces, the eyes; wide for one piece, the mouth, so it bends smoothly)."""
    xs = np.concatenate([s[..., 0].ravel() for p in rest for s in p])
    x0, x1 = xs.min(), xs.max()
    cx, half = (x0 + x1) / 2, max(soft * (x1 - x0) / 2, 1e-6)
    out = []
    for rp, tp in zip(rest, target):
        subs = []
        for r, t in zip(rp, tp):
            u = np.clip((r[..., 0] - cx) / half * 0.5 + 0.5, 0, 1)
            w = u * u * (3 - 2 * u)  # 0 on the left .. 1 on the right
            w = 1 - w if side == "L" else w
            subs.append(r + (t - r) * w[..., None])
        out.append(subs)
    return rest, out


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
    if not tracks or part_name not in rig.morph_targets:  # e.g. drawn teeth: the made teeth's tracks
        return None
    targets = rig.morph_targets[part_name]
    # a look a face has no target for changes nothing there (the brows' looks on 인상 1's lids only)
    items = [(targets[name], track) for name, track in tracks.items() if name in targets]
    if not items:
        return None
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
    """Scale every subpath about its own center by k, or (kx, ky) (e.g. each pupil in place).
    Scaling the whole part with a bone would pull both pupils toward their
    common center, out of the eye whites."""
    rest = [[bezier_points(b) for b in p["subpaths"]] for p in paths]
    target = []
    for p in rest:
        subs = []
        for s in p:
            v = s[:, 0]
            c = (v.min(axis=0) + v.max(axis=0)) / 2
            subs.append(c + np.broadcast_to(np.asarray(k, float), (2,)) * (s - c))
        target.append(subs)
    return rest, target


EAR_OUT_TOL = 0.01  # an anchor this far outside the head's oval (in its radii, squared) is the ear's


def split_ear(paths):
    """The ear drawn into the face outline (the base face: its screen-right ear) taken out of it, so it can move
    behind the face as the other ear does (a turning or bowing head): (the outline with the ear laid onto the
    head's oval, as [[per vertex [point, in, out]]] per path and subpath; the ear's circle (cx, cy, radius)), or
    None when nothing bulges. The oval: the outline's top and bottom (its x at the top) and its left side, which
    has no ear. The ear: the circle through the bulging vertices and the two on the oval they run between, fitted
    (the base face's: 30 px about (381.5, 299.8)); the oval and the circle together are the outline as drawn.
    Morphing the outline's ear in and out instead (ear_in, ear_out, ear_up) kinked the joins as it moved."""
    rest = [[bezier_points(b) for b in p["subpaths"]] for p in paths]  # per vertex [point, in, out]
    allv = np.concatenate([s[:, 0] for p in rest for s in p])
    top, bottom = allv[allv[:, 1].argmin()], allv[allv[:, 1].argmax()]
    cx, cy = top[0], (top[1] + bottom[1]) / 2
    rx, ry = cx - allv[:, 0].min(), (bottom[1] - top[1]) / 2
    angle = lambda q: np.arctan2((q[1] - cy) / ry, (q[0] - cx) / rx)
    on_oval = lambda t: np.array([cx + rx * np.cos(t), cy + ry * np.sin(t)])
    tangent = lambda t: np.array([-rx * np.sin(t), ry * np.cos(t)])
    out = lambda q: q[0] > cx and ((q[0] - cx) / rx) ** 2 + ((q[1] - cy) / ry) ** 2 > 1 + EAR_OUT_TOL
    oval, ear = [], None
    for p in rest:
        subs = []
        for s in p:
            t = s.copy()
            n = len(s)
            outside = [out(v) for v in s[:, 0]]
            if any(outside) and not all(outside):
                # the bulging vertices between the two on the oval around them (it may wrap past the start)
                a = next(i for i in range(n) if not outside[i] and outside[(i + 1) % n])
                run = [(a + 1) % n]
                while outside[(run[-1] + 1) % n]:
                    run.append((run[-1] + 1) % n)
                b = (run[-1] + 1) % n
                t0, t1 = angle(s[a, 0]), angle(s[b, 0])
                t1 = t0 + (t1 - t0 + np.pi) % (2 * np.pi) - np.pi  # the short way round
                ts = np.linspace(t0, t1, len(run) + 2)
                k = 4 / 3 * np.tan((ts[1] - ts[0]) / 4)  # handles of cubics along arcs of the oval
                for i, u in zip(run, ts[1:-1]):
                    q = on_oval(u)
                    t[i] = [q, q - k * tangent(u), q + k * tangent(u)]
                t[a, 2] = s[a, 0] + k * tangent(t0)  # the two ends stay where they are drawn
                t[b, 1] = s[b, 0] - k * tangent(t1)
                ring = s[[a] + run + [b], 0]  # least squares circle: x^2 + y^2 + D x + E y + F = 0
                A = np.c_[ring, np.ones(len(ring))]
                D, E, F = np.linalg.lstsq(A, -(ring ** 2).sum(axis=1), rcond=None)[0]
                ear = (-D / 2, -E / 2, float(np.sqrt(D * D / 4 + E * E / 4 - F)))
            subs.append(t)
        oval.append(subs)
    return (oval, ear) if ear else None


def points_d(subpaths):
    """SVG path data of closed subpaths given per vertex [point, in, out] (bezier_points)."""
    d = ""
    for s in subpaths:
        d += f"M{s[0, 0, 0]:.3f} {s[0, 0, 1]:.3f}"
        for i in range(len(s)):
            j = (i + 1) % len(s)
            d += (f"C{s[i, 2, 0]:.3f} {s[i, 2, 1]:.3f} {s[j, 1, 0]:.3f} {s[j, 1, 1]:.3f} "
                  f"{s[j, 0, 0]:.3f} {s[j, 0, 1]:.3f}")
        d += "Z"
    return d
