"""A chat's acting interrupted: both avatars go over from what they were acting to waiting (the studio's 채팅 「중단」).

The engine does this as it plays: Chat::interrupt puts the lines away, the plans asked for next open on the rest face,
and AvatarEngine::play_blended mixes the old plan's controls into the new one's (engine/core/src/controls.rs: mix).
The studio plays baked animations, so the same is made here frame by frame: the chat's motion up to `at`, then that
motion (going on) mixed into the motion of a chat with no lines over acting.INTERRUPT_BLEND s, then the waiting.

Not the engine's numbers to the last digit: the eyes' rhythm of the waiting differs (the engine's live rules seed it
anew), and the mix is made at 30 frames a second, not at every drawn moment.
"""
import math

import numpy as np

import acting
import face_channels
from rig_model import LINEAR, BoneMotion, Motion, Track

IDLE = 3.0  # s of waiting shown after the blend
LEAD = 1.0  # s of the acting the studio shows before the cut (it bakes only the moments around it)
MAX_BLEND = 10.0  # s: the longest blend the engine takes (engine/core/src/engine.rs)
NO_MOVE = {"translate": (0.0, 0.0), "rotate": 0.0, "scale": (100.0, 100.0)}


def rest_opacity(part):
    """A part's opacity where a motion says nothing of it: what the hands hold is drawn whole (the engine's
    Shared::rest_opacity), the rest as the face rules have it."""
    import motions
    held = (motions.HELD_R, motions.HELD_LR, motions.HELD_L, motions.HELD_ALL)
    return 100.0 if part in held else float(face_channels.rest_opacity(part))


def _reader(track):
    """frame -> the track's value there: its key at that frame when it has one (an acted motion has a key a frame:
    read off the curve, a frame took as long as the track has keys), else off the curve."""
    at = {int(t): v for t, v in track.keys if float(t).is_integer()}
    return lambda f: at[f] if f in at else track.value(f)


def frames_of(motion, frames):
    """The motion at these frames (numbers; past its end: its last), each as plain values: {"bones": {bone:
    {"translate", "rotate", "scale"}}, "morphs": {part: {target: weight}}, "opacity": {part: 0..100}, "tints": {role:
    (color, amount)}}."""
    bones = {b: {k: (None if getattr(m, k) is None else _reader(getattr(m, k))) for k in NO_MOVE}
             for b, m in motion.bones.items()}
    morphs = {p: {t: _reader(track) for t, track in targets.items()} for p, targets in motion.morphs.items()}
    opacity = {p: _reader(track) for p, track in motion.opacity.items()}
    tints = {r: (color, _reader(track)) for r, (color, track) in motion.tints.items()}
    out = []
    for f in frames:
        f = max(0, min(int(f), motion.frames))
        out.append({
            "bones": {b: {k: (NO_MOVE[k] if read is None else read(f)) for k, read in moves.items()}
                      for b, moves in bones.items()},
            "morphs": {p: {t: float(read(f)) for t, read in targets.items()} for p, targets in morphs.items()},
            "opacity": {p: float(read(f)) for p, read in opacity.items()},
            "tints": {r: (color, float(read(f))) for r, (color, read) in tints.items()},
        })
    return out


def _lerp(x, y, k):
    x, y = np.asarray(x, float), np.asarray(y, float)
    return x + (y - x) * k


def mix(a, b, k):
    """Two frames (frames_of) mixed in a straight line: a at k = 0, b at k = 1 (the engine's controls::mix). What only
    one of them has is mixed with its rest: a bone that does not move, a shape at 0, the part's rest opacity, a tint of
    amount 0 (its color: b's when it has the tint, else a's)."""
    out = {"bones": {}, "morphs": {}, "opacity": {}, "tints": {}}
    for bone in a["bones"].keys() | b["bones"].keys():
        x, y = a["bones"].get(bone, NO_MOVE), b["bones"].get(bone, NO_MOVE)
        out["bones"][bone] = {key: _lerp(x[key], y[key], k) for key in NO_MOVE}
    for part in a["morphs"].keys() | b["morphs"].keys():
        xs, ys = a["morphs"].get(part, {}), b["morphs"].get(part, {})
        out["morphs"][part] = {t: float(_lerp(xs.get(t, 0.0), ys.get(t, 0.0), k)) for t in xs.keys() | ys.keys()}
    for part in a["opacity"].keys() | b["opacity"].keys():
        rest = rest_opacity(part)
        out["opacity"][part] = float(_lerp(a["opacity"].get(part, rest), b["opacity"].get(part, rest), k))
    for role in a["tints"].keys() | b["tints"].keys():
        x, y = a["tints"].get(role), b["tints"].get(role)
        out["tints"][role] = ((y or x)[0], float(_lerp(x[1] if x else 0.0, y[1] if y else 0.0, k)))
    return out


def eyes_differ(a, b):
    """Whether two frames show the eyes in another shape: a part of acting.SWAP_EYE_SHAPES shown at least half more in
    one than in the other (a part a frame says nothing of at its rest) (the engine's controls::eyes_differ)."""
    get = lambda f, p: f["opacity"].get(p, rest_opacity(p))
    return any(abs(get(a, p) - get(b, p)) >= 50 for p in acting.SWAP_EYE_SHAPES)


def arcs_differ(a, b):
    """Whether one of two frames shows the ^ ^ arcs and the other not (at least half apart): such eyes change in one
    frame, not under a blink (covered)."""
    get = lambda f: f["opacity"].get("eye_arcs", rest_opacity("eye_arcs"))
    return abs(get(a) - get(b)) >= 50


def shut_of(frame):
    """How far a frame's lids are shut (0..1: a blink's half counts half, as face_channels.limit_lids)."""
    lids = frame["morphs"].get("lids", {})
    return min(1.0, lids.get("closed", 0.0) + 0.5 * lids.get("half", 0.0))


# a blink's beats (motions.blink: 4 frames down, 1 shut, 4 up) as shares of it
BLINK_DOWN, BLINK_SHUT = 4 / 9, 1 / 9


def swap_blink(k, blend):
    """(shut, w) at k (0..1) of a blend `blend` s long: how far the lids are shut (0..1) by the blink at its middle
    (acting.SWAP_BLINK s, no longer than the blend), and how far the eyes are the second frame's (0 before the lids
    are shut, 1 after: they change while the lids stay shut)."""
    span = min(acting.SWAP_BLINK, blend)
    u = (k * blend - (blend - span) / 2) / span
    clamp = lambda x: min(1.0, max(0.0, x))
    if u < BLINK_DOWN:
        shut = clamp(u / BLINK_DOWN)
    elif u < BLINK_DOWN + BLINK_SHUT:
        shut = 1.0
    else:
        shut = clamp((1 - u) / BLINK_DOWN)
    return shut, clamp((u - BLINK_DOWN) / BLINK_SHUT)


def blink_hold(shut_at, blend, fps):
    """When the eyes after a cover blink blink by themselves soon after it has shut them (a feeling changing), the moment
    (s from the blend's start) that blink is deepest: the cover blink keeps the lids shut until then and that blink opens
    them (two blinks in a row read as one too many). None: no such blink. shut_at(t): how far the lids of the eyes after,
    alone, are shut t s after the blend's start. Looked for a frame (1/fps s) at a time from where the cover blink would
    open the lids to a blink (SWAP_BLINK) after it ends: the first frame at least half shut and not less shut than the
    next (the engine's controls::blink_hold)."""
    span = min(acting.SWAP_BLINK, blend)
    start = (blend - span) / 2
    t, end = start + span * (BLINK_DOWN + BLINK_SHUT), start + span + acting.SWAP_BLINK
    while t <= end + 1e-9:
        here = shut_at(t)
        if here >= 0.5 and here >= shut_at(t + 1 / fps):
            return t
        t += 1 / fps
    return None


def covered(out, a, b, k, blend, hold=None, arcs=False):
    """A mix (`out`, of a and b at k) with eyes of another shape covered by a blink (acting.SWAP_BLINK): the eyes'
    parts and bones (acting.SWAP_EYE_PARTS, SWAP_EYE_BONES) are a's until the lids are shut, change while they stay
    shut and are b's after; the lids come down over them as a blink does (face_channels: rest -> half -> closed, the
    lids held by the feeling going up as they shut) (the engine's controls::cover). hold (blink_hold): the lids stay
    shut from where they would open until then, and are b's own after it.

    arcs (arcs_differ): the eyes are a's up to the middle of the blend and b's from it, changed in one frame, with no
    blink (the lids stayed down too long; flattening the arcs and narrowing the eyes on the way still read as a blink).
    `out` is changed and given back."""
    shut, w = (0.0, float(k >= 0.5)) if arcs else swap_blink(k, blend)
    if hold is not None and w >= 1 and not arcs:
        shut = 1.0 if k * blend < hold else 0.0
    lerp = lambda x, y: x + (y - x) * w
    for part in acting.SWAP_EYE_PARTS:
        if part in a["opacity"] or part in b["opacity"]:
            rest = rest_opacity(part)
            out["opacity"][part] = float(lerp(a["opacity"].get(part, rest), b["opacity"].get(part, rest)))
        if part in a["morphs"] or part in b["morphs"]:
            xs, ys = a["morphs"].get(part, {}), b["morphs"].get(part, {})
            out["morphs"][part] = {t: float(lerp(xs.get(t, 0.0), ys.get(t, 0.0))) for t in xs.keys() | ys.keys()}
    for bone in acting.SWAP_EYE_BONES:
        if bone in a["bones"] or bone in b["bones"]:
            x, y = a["bones"].get(bone, NO_MOVE), b["bones"].get(bone, NO_MOVE)
            out["bones"][bone] = {key: _lerp(x[key], y[key], w) for key in NO_MOVE}
    if shut:
        half, closed = (2 * shut, 0.0) if shut <= 0.5 else (2 - 2 * shut, 2 * shut - 1)
        lids = out["morphs"].setdefault("lids", {})
        for t in lids:
            if t not in ("open", "half", "closed"):
                lids[t] *= 1 - shut
        for part in ("lids", "eye_pupil"):
            shapes = out["morphs"].setdefault(part, {})
            shapes["half"] = max(shapes.get("half", 0.0), half)
            shapes["closed"] = max(shapes.get("closed", 0.0), closed)
        out["opacity"]["lids"] = 100.0
    return out


def motion_of(frames, name, fps):
    """A Motion whose frame k is frames[k] (a key a frame, linear between: as face_channels.pose_motion's)."""
    m = Motion(name, fps, max(len(frames) - 1, 1))
    keys = lambda values: Track(list(enumerate(values)) + ([(1, values[0])] if len(values) == 1 else []),
                                [LINEAR] * max(len(values) - 1, 1))
    for bone in sorted({b for f in frames for b in f["bones"]}):
        got = [f["bones"].get(bone, NO_MOVE) for f in frames]
        m.bones[bone] = BoneMotion(translate=keys([[float(v) for v in g["translate"]] for g in got]),
                                   rotate=keys([float(g["rotate"]) for g in got]),
                                   scale=keys([[float(v) for v in g["scale"]] for g in got]))
    for part in sorted({p for f in frames for p in f["morphs"]}):
        targets = sorted({t for f in frames for t in f["morphs"].get(part, {})})
        m.morphs[part] = {t: keys([f["morphs"].get(part, {}).get(t, 0.0) for f in frames]) for t in targets}
    for part in sorted({p for f in frames for p in f["opacity"]}):
        m.opacity[part] = keys([f["opacity"].get(part, rest_opacity(part)) for f in frames])
    for role in sorted({r for f in frames for r in f["tints"]}):
        color = next(f["tints"][role][0] for f in frames if role in f["tints"])
        m.tints[role] = (color, keys([f["tints"].get(role, (color, 0.0))[1] for f in frames]))
    m.face_span = (0, m.frames)
    return m


def clip_start(at, lead, fps=acting.FPS):
    """The first frame of the motion of a chat interrupted `at` s in that begins `lead` s before the cut (None: the
    chat's own first)."""
    return 0 if lead is None else max(0, round(at * fps) - round(lead * fps))


def interrupted(chat, at, idle=IDLE, fps=acting.FPS, motion_types=None, blend=None, lead=None, acted=None):
    """{who: (Motion, Performance)} of both avatars of a chat (acting.chat_motions) interrupted `at` s in: the chat's
    motion up to there, that motion (it goes on) mixed into waiting over `blend` s (None: acting.INTERRUPT_BLEND; the
    studio tries others; eyes of another shape at the cut and after it are covered by a blink), then `idle` s of waiting. The waiting is a chat with no lines, its 0 at `at` (the engine's
    plans after Chat::interrupt open there). The Performance is the whole chat's: its lines keep their times.

    lead: the motion begins this long before the cut (its frame 0 is the chat's frame clip_start), not at the chat's
    start. acted: the chat's motions when they are made already (acting.chat_motions of the same chat).
    ValueError: `at` outside the chat, a blend that is not above 0 and up to MAX_BLEND s."""
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    blend = acting.INTERRUPT_BLEND if blend is None else blend
    if not (number(blend) and 0 < blend <= MAX_BLEND):
        raise ValueError(f"interruptBlend: above 0, up to {MAX_BLEND:g} s")
    acted = acted or acting.chat_motions(chat, fps, motion_types)
    duration = max(perf.duration for _, perf in acted.values())
    if not (number(at) and 0 <= at <= duration):
        raise ValueError(f"interruptAt: a time of the chat (0 to {duration:.2f} s)")
    cut, n, tail = round(at * fps), max(1, round(blend * fps)), round((blend + idle) * fps)
    start = clip_start(at, lead, fps)
    out = {}
    for who, (motion, perf) in acted.items():
        mtype = (motion_types or {}).get(who, "human")
        quiet = acting.perform({**acting.chat_script({**chat, "lines": []}, who), "until": blend + idle})
        waiting = frames_of(acting._motion(quiet, f"chat_{who}_waiting", fps, mtype), range(tail + 1))
        going_on = frames_of(motion, range(start, cut + tail + 1))  # (its frame k is the chat's start + k)
        frames = going_on[:cut - start + 1]
        cover = eyes_differ(going_on[cut - start], waiting[n])  # (the eyes on the screen at the cut, those after the blend)
        arcs = cover and arcs_differ(going_on[cut - start], waiting[n])
        hold = blink_hold(lambda t: shut_of(waiting[min(round(t * fps), tail)]), blend, fps) if cover and not arcs else None
        for j in range(1, n):
            x, y = going_on[cut - start + j], waiting[j]
            frames.append(covered(mix(x, y, j / n), x, y, j / n, blend, hold, arcs) if cover else mix(x, y, j / n))
        frames += waiting[n:]
        out[who] = (motion_of(frames, motion.name, fps), perf)
    return out
