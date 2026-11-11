"""A Motion as plain JSON, and back.

The studio keeps a base motion's original tracks as JSON next to the edits made on top of it, so
the round trip must not change a single frame. Track keys are [[frame, value]] (value a number or a
list of numbers) and eases are [[x1, y1, x2, y2]], one per segment. A BoneMotion keeps only the
tracks it has (translate / rotate / scale); tints are {role: [color, track]}.
"""
import copy

import numpy as np

from rig_model import BoneMotion, Motion, Track

BONE_TRACKS = ("translate", "rotate", "scale")


def _plain(v):
    """A number or list of numbers as JSON takes it (numpy scalars and arrays become float / list)."""
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.floating):
        return float(v)
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def track_to_data(t):
    return {"keys": [[_plain(f), _plain(v)] for f, v in t.keys],
            "eases": [[float(x) for x in e] for e in t.eases]}


def track_from_data(d):
    return Track([(f, v) for f, v in d["keys"]], [tuple(e) for e in d["eases"]])


def motion_to_data(m):
    data = {
        "name": m.name, "fps": m.fps, "frames": m.frames,
        "bones": {b: {k: track_to_data(getattr(bm, k)) for k in BONE_TRACKS if getattr(bm, k) is not None}
                  for b, bm in m.bones.items()},
        "morphs": {part: {target: track_to_data(t) for target, t in targets.items()}
                   for part, targets in m.morphs.items()},
        "opacity": {part: track_to_data(t) for part, t in m.opacity.items()},
        "tints": {role: [color, track_to_data(t)] for role, (color, t) in m.tints.items()},
        "face_span": list(m.face_span) if m.face_span is not None else None,
        "check_frames": [_plain(f) for f in m.check_frames] if m.check_frames is not None else None,
    }
    if m.graphics:  # (no key without: a motion with none is the JSON it always was)
        data["graphics"] = copy.deepcopy(m.graphics)
    return data


def motion_from_data(d):
    return Motion(
        name=d["name"], fps=d["fps"], frames=d["frames"],
        bones={b: BoneMotion(**{k: track_from_data(t) for k, t in tracks.items()})
               for b, tracks in d["bones"].items()},
        morphs={part: {target: track_from_data(t) for target, t in targets.items()}
                for part, targets in d["morphs"].items()},
        opacity={part: track_from_data(t) for part, t in d["opacity"].items()},
        tints={role: (color, track_from_data(t)) for role, (color, t) in d["tints"].items()},
        face_span=tuple(d["face_span"]) if d["face_span"] is not None else None,
        check_frames=list(d["check_frames"]) if d["check_frames"] is not None else None,
        graphics=copy.deepcopy(d["graphics"]) if d.get("graphics") else None)


def _tracks(m):
    """Every track of a motion by a key that names it: ("bone", name, kind), ("morph", part, target),
    ("opacity", part), ("tint", role)."""
    out = {}
    for b, bm in m.bones.items():
        for k in BONE_TRACKS:
            if getattr(bm, k) is not None:
                out[("bone", b, k)] = getattr(bm, k)
    for part, targets in m.morphs.items():
        for target, t in targets.items():
            out[("morph", part, target)] = t
    for part, t in m.opacity.items():
        out[("opacity", part)] = t
    for role, (_, t) in m.tints.items():
        out[("tint", role)] = t
    return out


def same_frames(a, b, tol=1e-6):
    """Whether two motions give the same value on every track at every frame 0..frames (a track
    one of them lacks, another tint color, or another length or fps makes them differ)."""
    if (a.fps, a.frames) != (b.fps, b.frames):
        return False
    ta, tb = _tracks(a), _tracks(b)
    if ta.keys() != tb.keys():
        return False
    if {r: c for r, (c, _) in a.tints.items()} != {r: c for r, (c, _) in b.tints.items()}:
        return False
    for key, track in ta.items():
        other = tb[key]
        for f in range(a.frames + 1):
            x, y = track.value(f), other.value(f)
            if x.shape != y.shape or not np.allclose(x, y, rtol=0, atol=tol):
                return False
    return True
