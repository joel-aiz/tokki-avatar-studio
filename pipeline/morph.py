"""Morph targets (blend shapes) for parts whose outline changes shape, e.g. a mouth
opening. A target has the same vertex structure as the rest shape, so players
interpolate between keyframed shapes on their own (no per-frame bake).

Coordinates are part-local (the part's layer keeps its position and bone).
"""
import numpy as np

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


def mouth_open_target(paths, width_scale=1.0, depth=36.0, corner=0.92, top_arch=0.0, tilt=0.0, wave=(0.0, 0)):
    """Rest shape + an open, round mouth for a flat mouth bar.

    The bottom edge becomes a half-ellipse: a point at relative height v (0 top,
    1 bottom) and relative x u (-1..1) moves to y = v * depth * sqrt(1 - (corner*u)^2).
    The top edge stays flat under the upper teeth, unless top_arch > 0 lifts its
    middle by that many px (an oval, for a wailing mouth with the teeth hidden).
    The bottom edge can also slant (tilt px: the screen-right corner rises) and
    wobble (wave = (amplitude px, half-waves across the mouth)) for a crooked,
    uneasy mouth. Returns (rest, target): per path, per subpath (N, 3, 2) arrays.
    """
    rest, (x0, y0, x1, y1) = subdivided_rest(paths)
    cx, hw, h = (x0 + x1) / 2, (x1 - x0) / 2, max(y1 - y0, 1e-6)

    def field(q):
        u = np.clip((q[:, 0] - cx) / hw, -1, 1)
        v = np.clip((q[:, 1] - y0) / h, 0, 1)
        x = cx + (q[:, 0] - cx) * width_scale
        roundness = np.sqrt(np.clip(1 - (corner * u) ** 2, 0, None))
        y = y0 + v * depth * roundness - (1 - v) * top_arch * roundness
        y += v * roundness * (wave[0] * np.sin(wave[1] * np.pi * (u + 1) / 2) - tilt * u)
        return np.stack([x, y], axis=1)

    target = [[field(s.reshape(-1, 2)).reshape(s.shape) for s in p] for p in rest]
    return rest, target


def blend(rest, target, w):
    return [[r + w * (t - r) for r, t in zip(rp, tp)] for rp, tp in zip(rest, target)]


def morph_keys(rig, motion, part_name):
    """Keyframes for a morphing part: (times, eases, shapes per key) or None.

    shapes[k][path][sub] = (N, 3, 2). Only one target per part is supported.
    """
    tracks = motion.morphs.get(part_name)
    if not tracks:
        return None
    (target_name, track), = tracks.items()
    rest, target = rig.morph_targets[part_name][target_name]
    times = [t for t, _ in track.keys]
    shapes = [blend(rest, target, float(w)) for _, w in track.keys]
    return times, track.eases, shapes


def mouth_arch_target(paths, width_scale=0.7, depth=30.0, arch=10.0):
    """Tall shocked mouth: round arched top, straight sides, flat bottom.
    The bottom edge drops `depth` px uniformly; the top edge rises by up to
    `arch` px in the middle (semicircle-like), so the sides stay nearly straight."""
    rest, (x0, y0, x1, y1) = subdivided_rest(paths)
    cx, hw, h = (x0 + x1) / 2, (x1 - x0) / 2, max(y1 - y0, 1e-6)

    def field(q):
        u = np.clip((q[:, 0] - cx) / hw, -1, 1)
        v = np.clip((q[:, 1] - y0) / h, 0, 1)
        x = cx + (q[:, 0] - cx) * width_scale
        y = y0 + v * depth - (1 - v) * arch * np.sqrt(np.clip(1 - 0.95 * u * u, 0, None))
        return np.stack([x, y], axis=1)

    target = [[field(s.reshape(-1, 2)).reshape(s.shape) for s in p] for p in rest]
    return rest, target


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
