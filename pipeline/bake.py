"""Bake skinned parts: per-path keyframed bezier points (in the skin's base-bone space).

Pipeline per path
  1. subdivide segments that skinning would bend (error-driven, see pieces_for)
  2. deform every BAKE_STEP frames
  3. drop keyframes that linear interpolation of their neighbours reproduces
     (players interpolate shape keyframes linearly: Lottie with linear easing,
     SMIL with calcMode="linear")
"""
import numpy as np

from svg_to_lottie import bezier_points, cubic_at, split_at, split_n, subdivide

STATIC_TOLERANCE = 0.01  # px; below this a path is exported static
SHAPE_TOLERANCE = 1.0    # px; allowed error of a deformed segment vs true deformation
KEY_TOLERANCE = 0.25     # px; allowed error when dropping a keyframe
MAX_PIECES = 32
PROBE_EVERY = 6          # frames between error probes
SAMPLE_T = np.linspace(0, 1, 9)
HINGE_SAMPLES = 129      # weight samples per segment when looking for hinges
HINGE_LEVELS = (0.01, 0.99)  # a weight transition starts/ends at these levels
HINGE_MAX_SPAN = 0.25        # cut only transitions narrower than this (segment param)


def bake_frames(motion, step):
    return list(range(0, motion.frames, step)) + [motion.frames]


def pieces_for(skin, context, rig, motion):
    """Split a segment only as much as skinning needs; returns split parameters.

    1. Hinges: cut where a bone's weight transition starts and ends along the
       segment (e.g. the narrow elbow blend), so each outer piece moves rigidly
       with its bone and only the short transition piece may need more splits.
    2. Between hinges, deforming just the control points is exact for a rigid
       move; elsewhere compare (a) points sampled on the rest curve and deformed
       individually with (b) the curve rebuilt from deformed control points, over
       several probe frames, and split evenly until the error is below
       SHAPE_TOLERANCE.
    """
    probes = tuple(range(0, motion.frames + 1, PROBE_EVERY))

    def error(curve):  # (every probe frame at once: frames x points)
        ctrl = np.array(curve)
        samples = cubic_at(curve, SAMPLE_T)
        truth = skin.deform_frames(rig, motion, probes, samples, **context)
        moved = skin.deform_frames(rig, motion, probes, ctrl, **context)
        approx = cubic_at(tuple(moved[:, k:k + 1] for k in range(4)), SAMPLE_T)
        return max(0.0, float(np.linalg.norm(truth - approx, axis=2).max()))

    def hinges(curve):
        """Parameters where some bone's weight leaves 0 or reaches 1 (levels
        HINGE_LEVELS): cutting there leaves pieces that each follow a fixed set
        of weights (rigid, no further splits) plus short transition pieces."""
        ts = np.linspace(0, 1, HINGE_SAMPLES)
        weights = skin.weight_fn(cubic_at(curve, ts), **context)
        found = []
        for bone, w in weights.items():
            w = np.broadcast_to(w, ts.shape)
            crossings = {}  # level -> [t]
            for level in HINGE_LEVELS:
                crossings[level] = []
                above = w > level
                for i in np.flatnonzero(above[1:] != above[:-1]):
                    lo, hi = ts[i], ts[i + 1]
                    for _ in range(20):  # bisection on the level crossing
                        t = (lo + hi) / 2
                        wt = float(np.broadcast_to(skin.weight_fn(cubic_at(curve, [t]), **context)[bone], (1,))[0])
                        if (wt > level) == above[i]:
                            lo = t
                        else:
                            hi = t
                    crossings[level].append((lo + hi) / 2)
            # only narrow transitions (a hinge like the elbow); wide gradual ones
            # (the tail) bend smoothly and are handled by the error-based splits
            low, high = crossings[HINGE_LEVELS[0]], crossings[HINGE_LEVELS[1]]
            for t in low:
                if any(abs(t - u) <= HINGE_MAX_SPAN for u in high):
                    found.append(t)
            for u in high:
                if any(abs(u - t) <= HINGE_MAX_SPAN for t in low):
                    found.append(u)
        found = sorted(t for t in found if 1e-3 < t < 1 - 1e-3)
        return [t for i, t in enumerate(found) if i == 0 or t - found[i - 1] > 1e-3]

    def fn(curve):
        if error(curve) <= SHAPE_TOLERANCE:
            return []  # this motion barely bends it (e.g. idle's 2 deg arm sway)
        cuts = hinges(curve)
        bounds = [0.0] + cuts + [1.0]
        ts = []
        for (a, b), piece in zip(zip(bounds, bounds[1:]), split_at(curve, cuts)):
            for n in range(1, MAX_PIECES + 1):
                if all(error(q) <= SHAPE_TOLERANCE for q in split_n(piece, n)):
                    break
            ts += [a + (b - a) * j / n for j in range(1, n)]
            if b < 1.0:
                ts.append(b)
        return sorted(ts)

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

    # the error of taking each kept key away, the first and the last aside (errors[i]: of keep[i + 1]). Taking one
    # away changes its two neighbours' alone, so only those are measured again (all of them each time was most of a
    # long motion's bake)
    errors = [removal_error(pos) for pos in range(1, len(keep) - 1)]
    while len(keep) > 2:
        err, pos = min((e, i + 1) for i, e in enumerate(errors))  # the least error, the earliest of equals
        if err > tol:
            break
        keep.pop(pos)
        errors.pop(pos - 1)
        for p in (pos - 1, pos):
            if 1 <= p < len(keep) - 1:
                errors[p - 1] = removal_error(p)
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
        context = skin.context_for(np.concatenate([s[:, 0] for s in original]), p["attrs"])
        split = pieces_for(skin, context, rig, motion)
        rest = [subdivide(s, b["closed"], split) for s, b in zip(original, p["subpaths"])]
        flat = np.concatenate([s.reshape(-1, 2) for s in rest])
        per_frame = list(skin.deform_frames(rig, motion, tuple(frames), flat, **context))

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
