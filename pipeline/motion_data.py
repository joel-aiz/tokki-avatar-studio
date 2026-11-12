"""A Motion as plain JSON, and back.

The studio keeps a base motion's original tracks as JSON next to the edits made on top of it, so
the round trip must not change a single frame. Track keys are [[frame, value]] (value a number or a
list of numbers) and eases are [[x1, y1, x2, y2]], one per segment. A BoneMotion keeps only the
tracks it has (translate / rotate / scale); tints are {role: [color, track]}.
"""
import copy
import re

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


# What a motion handed in as plain data may hold (check_motion_data). The names are those the studio's own motions use.
NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")        # a motion's name (studio_server.MOTION_NAME is the same)
PART_NAME = re.compile(r"[A-Za-z0-9_]{1,64}")    # a bone's, a part's, a morph target's, a color role's
HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")       # a tint
FPS_MAX = 240
VALUE_MAX = 1e6      # a key's number (the studio's own motions stay under 1,000) and an ease's y (they stay in 0..1)
EASE_Y_MAX = 10
CHECK_FRAMES_MAX = 500


def _number(x):
    """Whether x is a number JSON gives that is finite and not absurd (abs() of a NaN is not under the limit; nor is a
    number too big for a float: a comparison does not convert it)."""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) <= VALUE_MAX


def check_motion_data(d, frames_max=None):
    """Nothing, or ValueError (Korean, a fixed sentence: what `d` holds is never in it) unless `d` is a motion as
    motion_to_data writes it and motion_from_data can read, in the ranges the studio's own motions keep to:
    a name of NAME; frames an int of 1..frames_max (any when None) and fps a number of 0..FPS_MAX; every bone, part,
    morph target and color role a PART_NAME; every track keys of [frame, value] (a frame of 0..frames; a value a
    number, or two for a bone's translate and scale) and one ease of four numbers (x in 0..1) for each segment between
    them; every tint a HEX_COLOR; face_span none or [on, off] ints of 0..frames; check_frames none or ints of 0..frames.
    The "graphics" are not looked at (user_motions._check_graphics)."""
    if not isinstance(d, dict):
        raise ValueError("모션 데이터가 객체가 아닙니다")
    if any(k not in d for k in ("name", "fps", "frames", "bones", "morphs", "opacity", "tints", "face_span",
                                "check_frames")):
        raise ValueError("모션 데이터에 빠진 칸이 있습니다")
    if not isinstance(d["name"], str) or not NAME.fullmatch(d["name"]):
        raise ValueError("모션 이름이 맞지 않습니다")
    frames, fps = d["frames"], d["fps"]
    if type(frames) is not int or not 1 <= frames <= (frames_max if frames_max is not None else frames) \
            or not _number(fps) or not 0 < fps <= FPS_MAX:
        raise ValueError("프레임 수나 초당 프레임이 맞지 않습니다")

    def named(name):
        if not isinstance(name, str) or not PART_NAME.fullmatch(name):
            raise ValueError("뼈 · 부위 · 효과 · 색의 이름이 맞지 않습니다")

    def track(t, pair):
        keys, eases = (t.get("keys"), t.get("eases")) if isinstance(t, dict) else (None, None)
        if not isinstance(keys, list) or not keys or not isinstance(eases, list) or len(eases) != len(keys) - 1:
            raise ValueError("트랙의 키나 이징의 모양이 맞지 않습니다")
        for key in keys:   # (their order is not looked at: some of the studio's own motions have keys out of order)
            if not isinstance(key, list) or len(key) != 2 or not _number(key[0]) or not 0 <= key[0] <= frames:
                raise ValueError("트랙의 키의 프레임이 맞지 않습니다")
            value = key[1]
            if not (isinstance(value, list) and len(value) == 2 and all(_number(x) for x in value) if pair
                    else _number(value)):
                raise ValueError("트랙의 키의 값이 맞지 않습니다")
        for ease in eases:
            if not isinstance(ease, list) or len(ease) != 4 or not all(_number(x) for x in ease) \
                    or not 0 <= ease[0] <= 1 or not 0 <= ease[2] <= 1 or abs(ease[1]) > EASE_Y_MAX \
                    or abs(ease[3]) > EASE_Y_MAX:
                raise ValueError("트랙의 이징이 맞지 않습니다")

    for table in ("bones", "morphs", "opacity", "tints"):
        if not isinstance(d[table], dict):
            raise ValueError("모션 데이터의 모양이 맞지 않습니다")
    for bone, tracks in d["bones"].items():
        named(bone)
        if not isinstance(tracks, dict) or not set(tracks) <= set(BONE_TRACKS):
            raise ValueError("뼈의 트랙 종류가 맞지 않습니다")
        for kind, t in tracks.items():
            track(t, kind != "rotate")
    for part, targets in d["morphs"].items():
        named(part)
        if not isinstance(targets, dict):
            raise ValueError("모션 데이터의 모양이 맞지 않습니다")
        for target, t in targets.items():
            named(target)
            track(t, False)
    for part, t in d["opacity"].items():
        named(part)
        track(t, False)
    for role, tint in d["tints"].items():
        named(role)
        if not isinstance(tint, list) or len(tint) != 2 or not isinstance(tint[0], str) \
                or not HEX_COLOR.fullmatch(tint[0]):
            raise ValueError("색이 맞지 않습니다")
        track(tint[1], False)
    span, checked = d["face_span"], d["check_frames"]
    if span is not None and not (isinstance(span, list) and len(span) == 2 and all(type(x) is int for x in span)
                                 and 0 <= span[0] <= span[1] <= frames):
        raise ValueError("표정 구간이 맞지 않습니다")
    if checked is not None and not (isinstance(checked, list) and len(checked) <= CHECK_FRAMES_MAX
                                    and all(type(x) is int and 0 <= x <= frames for x in checked)):
        raise ValueError("점검 프레임이 맞지 않습니다")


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
