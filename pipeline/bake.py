"""Bake skinned parts: per-path keyframed bezier points (in the skin's base-bone space).

Pipeline per path
  1. subdivide segments that skinning would bend (error-driven, see pieces_for)
  2. deform every BAKE_STEP frames
  3. drop keyframes that linear interpolation of their neighbours reproduces
     (players interpolate shape keyframes linearly: Lottie with linear easing,
     SMIL with calcMode="linear")
"""
import numpy as np

from svg_to_lottie import bezier_points, cubic_at, split_n, subdivide

STATIC_TOLERANCE = 0.01  # px; below this a path is exported static
SHAPE_TOLERANCE = 1.0    # px; allowed error of a deformed segment vs true deformation
KEY_TOLERANCE = 0.25     # px; allowed error when dropping a keyframe
MAX_PIECES = 32
PROBE_EVERY = 6          # frames between error probes
SAMPLE_T = np.linspace(0, 1, 9)


def bake_frames(motion, step):
    return list(range(0, motion.frames, step)) + [motion.frames]


def pieces_for(skin, context, rig, motion):
    """Split a segment only as much as skinning needs.

    Deforming just a segment's control points is exact for a rigid move, but a
    straight edge crossing the elbow would not bend at all. For each segment,
    compare (a) points sampled on the rest curve and deformed individually with
    (b) the curve rebuilt from deformed control points, over several probe
    frames; split into more pieces until the error is below SHAPE_TOLERANCE.
    """
    probes = list(range(0, motion.frames + 1, PROBE_EVERY))

    def error(curve):
        ctrl = np.array(curve)
        samples = cubic_at(curve, SAMPLE_T)
        worst = 0.0
        for f in probes:
            truth = skin.deform(rig, motion, f, samples, **context)
            approx = cubic_at(tuple(skin.deform(rig, motion, f, ctrl, **context)), SAMPLE_T)
            worst = max(worst, float(np.linalg.norm(truth - approx, axis=1).max()))
        return worst

    def fn(curve):
        for n in range(1, MAX_PIECES + 1):
            if all(error(piece) <= SHAPE_TOLERANCE for piece in split_n(curve, n)):
                return n
        return MAX_PIECES

    return fn


def reduce_keys(times, values, tol=KEY_TOLERANCE):
    """Greedy keyframe reduction. values: list of flat (N,2) arrays. Returns kept indices."""
    keep = list(range(len(times)))

    def removal_error(pos):
        p, n = keep[pos - 1], keep[pos + 1]
        worst = 0.0
        for j in range(p + 1, n):
            u = (times[j] - times[p]) / (times[n] - times[p])
            lerp = values[p] + u * (values[n] - values[p])
            worst = max(worst, float(np.linalg.norm(values[j] - lerp, axis=1).max()))
        return worst

    while len(keep) > 2:
        errors = [(removal_error(pos), pos) for pos in range(1, len(keep) - 1)]
        err, pos = min(errors)
        if err > tol:
            break
        keep.pop(pos)
    return keep


def bake_part(rig, motion, part, paths, step):
    """Returns (baked, is_static).

    baked[path] = {"static": bool, "frames": [t...], "subs": [[(N,3,2) per frame] per subpath]}
    Static paths keep their original vertices and a single frame.
    """
    skin = rig.skins[part["name"]]
    offset = np.array([part["x"], part["y"]])
    frames = bake_frames(motion, step)

    baked, any_motion = [], False
    for p in paths:
        original = [bezier_points(b) + offset for b in p["subpaths"]]
        context = skin.context_for(np.concatenate([s[:, 0] for s in original]))
        split = pieces_for(skin, context, rig, motion)
        rest = [subdivide(s, b["closed"], split) for s, b in zip(original, p["subpaths"])]
        flat = np.concatenate([s.reshape(-1, 2) for s in rest])
        per_frame = [skin.deform(rig, motion, f, flat, **context) for f in frames]

        if max(np.abs(pf - flat).max() for pf in per_frame) < STATIC_TOLERANCE:
            baked.append({"static": True, "frames": [0], "subs": [[s] for s in original]})
            continue
        any_motion = True

        kept = reduce_keys(frames, per_frame)
        subs, cursor = [], 0
        for s in rest:
            n = s.shape[0] * 3
            subs.append([per_frame[k][cursor:cursor + n].reshape(s.shape) for k in kept])
            cursor += n
        baked.append({"static": False, "frames": [frames[k] for k in kept], "subs": subs})
    return baked, not any_motion
