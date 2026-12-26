"""Motion definitions in terms of bone names only (no output format here)."""
import joint_rules
import math

import numpy as np

from generated import CONFETTI_COUNT, confetti_layout
from rig_model import EASE_IN_OUT as EASE, LINEAR, BoneMotion, Motion, Track

TAIL_SAMPLE_STEP = 2
ANGER_RED = "#FF3B2F"
MOUTH_INNER = "#A31E2B"  # the inside of an open mouth (reference: darker than the lips)
CLOSED_SHAPES = {"frown", "bored", "smirk", "flat"}  # mouth shapes that stay shut


def mouth(m, **tracks):
    """Mouth shape tracks (the tongue follows them). The inside darkens as the
    mouth opens, so an open mouth reads as a dark hole with a lighter tongue."""
    m.morphs["mouth"] = tracks
    opening = [t for name, t in tracks.items() if name not in CLOSED_SHAPES]
    if opening:
        times = sorted({k for t in opening for k, _ in t.keys})
        amount = [(k, 0.55 * min(1.0, sum(float(t.value(k)) for t in opening))) for k in times]
        m.tints["mouth"] = (MOUTH_INNER, Track(amount, [LINEAR] * (len(amount) - 1)))


def made_teeth(m, frames, **tracks):
    """The upper teeth made for a face drawn without them (faceexpression002) take these mouth
    shape tracks instead of the mouth's: a heavier weight shows them bigger, none hides them
    (a small smile or "e" would show a sliver of teeth). Drawn teeth ignore them."""
    m.morphs["teeth"] = tracks or {"smile": Track([(0, 0), (frames, 0)])}


def brows(m, tracks):
    """{look: Track} of drawn eyebrows (faceexpression002; generated.BROW_SHAPES: raise, low, angry,
    sad, quirk, wink). A face without eyebrows has no part for them and ignores them."""
    m.morphs["brows"] = tracks


def lids_open(m, track):
    """Lift the eyelids off the eyes: a face whose lids are drawn half over its eyes
    (faceexpression002) opens them wide; on a face whose lids are up at rest it changes nothing."""
    m.morphs.setdefault("lids", {})["open"] = track


def _let_go(track, start, down, up, end):
    """`track`, held at one value over start..end, at 0 from `down` to `up`."""
    held = float(track.value(start))
    assert all(float(track.value(f)) == held for f in range(start, end + 1)), "a blink while the lids still lift"
    i = sum(t <= start for t, _ in track.keys)  # the keys before the blink
    keys = [(start, held), (down, 0), (up, 0), (end, held)]
    return Track(track.keys[:i] + keys + track.keys[i:],
                 track.eases[:i - 1] + [LINEAR] * 5 + track.eases[i:])


def blink(m, at, frames, shut=1):
    """A blink as in faceexpression001-01: the eyelids come down over the eyes with a
    straight edge (rest -> half -> closed) and go back up. Uses the lids part. `shut`: frames the eyes stay
    closed (a longer one: eyes closed softly with a nod). `at`: a frame, or several (called once per blink,
    the last call replaced the ones before). Call it after lids_open: lids held lifted off the eyes are let go
    while these shut (인상 2's stopped half way, the eyes never closed)."""
    lin = lambda keys: Track(keys, [LINEAR] * (len(keys) - 1))
    tracks = m.morphs.setdefault("lids", {})
    half, closed = [(0, 0)], [(0, 0)]
    lifted = tracks.get("open")
    for at in sorted(at if isinstance(at, (list, tuple)) else [at]):
        up = at + 4 + shut  # the lids start back up
        half += [(at, 0), (at + 2, 1), (at + 4, 0), (up, 0), (up + 2, 1), (up + 4, 0)]
        closed += [(at + 2, 0), (at + 4, 1), (up, 1), (up + 2, 0)]
        if lifted:
            lifted = _let_go(lifted, at + 2, at + 4, up, up + 2)
    tracks["half"] = lin(half + [(frames, 0)])
    tracks["closed"] = lin(closed + [(frames, 0)])
    if lifted:
        tracks["open"] = lifted
    m.opacity.setdefault("lids", show(1, frames - 1, frames))
    # a face drawn with pupils only (인상 3) has no lids to bring down: its dots squash into dashes
    # at the same beats (a face with drawn eyes keeps its pupils as they are under the lids)
    m.morphs.setdefault("eye_pupil", {}).update(half=tracks["half"], closed=tracks["closed"])


# a turned head (auto_rig.FEATURES_BONE), px at a full turn toward the side turned to (-: the other way), by
# how far out of the face each lies: the head a little, what is on the face more, the nose (standing out)
# most; the ears and the back hair (behind) the other way, both ears sliding behind the face and out (the one
# drawn into the face outline is taken out of it: auto_rig.split_face_ear). The actor's head_turn channel
# (face_channels) and the motions (turn) move it alike
HEAD_TURN = {"head": 2.0, "features": 6.0, "nose": 3.0, "ears": -7.0, "back_hair": -5.0}  # each on its parent


# a head bowing forward (nodding), px down at a full bow, the same way: what is on the face goes down in the
# outline, the nose further; the ears and the back hair, behind, rise. Moving the whole head down alone read as
# the head sliding
HEAD_PITCH = {"head": 2.0, "features": 4.0, "nose": 2.0, "back_hair": -5.0}  # each on its parent
# the ears rise by their bottom only (EARS_RISE px at a full bow), their top staying where the hair meets it: moved up
# whole, the ear's tip stepped out of the hair's outline and at a deeper bow (thanks, sorry) slid under it, cut flat.
# EAR_HEIGHT: the ears' height, the same on every face (their bone's pivot at its middle). No further than at the
# nod's big bow (NOD_PITCH)
EARS_RISE = 5.0
EAR_HEIGHT = 59.0
EARS_PITCH_MAX = 1.5


def ears_pitch(v):
    """(translate y, scale y %) of the ears at a bow of `v` (HEAD_PITCH's): the bottom up EARS_RISE * v, the top
    kept (a scale about the pivot at their middle, moved back up by half of what it takes from the top)."""
    rise = EARS_RISE * min(v, EARS_PITCH_MAX)
    return -rise / 2, 100 * (1 - rise / EAR_HEIGHT)


# where the face looks (x +: screen right, y +: down), each as far as the others: up, down, the sides and the
# four diagonals between them. The eyes go all the way (face_channels.GAZE), the head only part (LOOK_HEAD:
# head_turn per x, head_pitch per y) and a little after them (LOOK_LAG): a head that turned as far as the eyes
# looked stiff, one that kept still looked like eyes rolling
D = 0.7071
LOOK_DIRECTIONS = {"정면": (0, 0), "위": (0, -1), "아래": (0, 1), "왼쪽": (-1, 0), "오른쪽": (1, 0),
                   "왼쪽위": (-D, -D), "오른쪽위": (D, -D), "왼쪽아래": (-D, D), "오른쪽아래": (D, D)}
LOOK_HEAD = (0.6, 0.8)
LOOK_LAG = 3  # frames the head starts after the eyes


def slide(m, track, table, axis):
    """Slide the bones of `table` (HEAD_TURN, HEAD_PITCH) along `axis` (0: x, 1: y) by a Track of the value:
    on top of what the motion moves them by already, sampled every TAIL_SAMPLE_STEP frames when it does."""
    for bone, px in table.items():
        bm = m.bones.setdefault(bone, BoneMotion())
        move = lambda v, px=px: [px * v, 0.0] if axis == 0 else [0.0, px * v]
        moved = bm.translate
        if moved is None:
            bm.translate = Track([(t, move(v)) for t, v in track.keys], track.eases)
        else:
            bm.translate = Track.sampled(lambda f, moved=moved, move=move: moved.value(f) +
                                         np.array(move(float(track.value(f)))), m.frames, TAIL_SAMPLE_STEP)


def turn(m, track):
    """Turn the head by a Track of the head_turn value (-1..1, +: toward screen right): the face slides along
    (HEAD_TURN)."""
    slide(m, track, HEAD_TURN, 0)


def pitch(m, track):
    """Bow the head forward by a Track (0..1, a nod; -: the chin up): the face slides down in its outline, the back
    hair up (HEAD_PITCH), the ears' bottom up (ears_pitch)."""
    slide(m, track, HEAD_PITCH, 1)
    capped = Track([(t, min(v, EARS_PITCH_MAX)) for t, v in track.keys], track.eases)
    slide(m, capped, {"ears": -EARS_RISE / 2}, 1)
    bm = m.bones.setdefault("ears", BoneMotion())
    bm.scale = Track([(t, [100.0, ears_pitch(v)[1]]) for t, v in capped.keys], capped.eases)


# Breathing grows the body taller about its feet; the head, far up the body, rode it the most (the eyes 5 px, as
# far as a look up) and with the head's looks on top the face swam (dizzying). The head keeps only a fifth of it:
# the rest is taken back (moved back down, its height scaled back: it inherits the body's). The breath shows in the
# arms instead, swinging out a little (the big head hides the shoulders). BODY_TO_HEAD: the root's pivot (the
# feet) to the head's (the chin), the same on every avatar (the base body and face: auto_rig)
HEAD_BREATH = 0.2
BODY_TO_HEAD = 256.0
# degrees the upper arms and the forearms swing out at a breath of BREATH_REF (the upper arm's: all a shoulder
# turns, joint_rules.SHOULDER_SWAY)
BREATH_ARMS = (joint_rules.SHOULDER_SWAY, 2.0)
BREATH_REF = 1.5           # % (motions.idle's breath)


def breath_head(grow):
    """(translate y, scale y %) of the head that take back all but HEAD_BREATH of a breath growing the body
    `grow` % taller (the head's pivot lifted BODY_TO_HEAD * grow, in the grown body's space)."""
    s = grow / 100
    return (1 - HEAD_BREATH) * BODY_TO_HEAD * s / (1 + s), 100 / (1 + (1 - HEAD_BREATH) * s)


def breath_arms(grow):
    """{bone: rotate} of the arms swinging out with a breath growing the body `grow` % (L, screen left, turns
    clockwise to go out)."""
    up, fore = (a * grow / BREATH_REF for a in BREATH_ARMS)
    return {"upperarm_L": up, "upperarm_R": -up, "forearm_L": fore, "forearm_R": -fore}


def breathe(m, depth=BREATH_REF, breaths=1):
    """Breathing on top of what the motion moves (a held face that stays still is frozen, and a blink in it looked
    like a flicker to the 점검): `breaths` breaths over the motion growing the body `depth` % at the top, rest to
    rest; the head keeping only a little of it (breath_head), the arms swinging out with it (breath_arms)."""
    grow = lambda f: depth * (1 - math.cos(2 * math.pi * breaths * f / m.frames)) / 2
    zero = lambda: np.zeros(2)

    def add(bone, kind, fn):
        bm = m.bones.setdefault(bone, BoneMotion())
        had = getattr(bm, kind)
        base = (lambda f: had.value(f)) if had else (lambda f: 0.0 if kind == "rotate" else
                                                      (np.array([100.0, 100.0]) if kind == "scale" else zero()))
        setattr(bm, kind, Track.sampled(lambda f: fn(f, base(f)), m.frames, TAIL_SAMPLE_STEP))
    add("root", "scale", lambda f, b: np.asarray(b) * [1.0, 1 + grow(f) / 100])
    add("head", "translate", lambda f, b: np.asarray(b) + [0.0, breath_head(grow(f))[0]])
    add("head", "scale", lambda f, b: np.asarray(b) * [1.0, breath_head(grow(f))[1] / 100])
    for bone in ("upperarm_L", "upperarm_R", "forearm_L", "forearm_R"):
        add(bone, "rotate", lambda f, b, bone=bone: float(b) + breath_arms(grow(f))[bone])


def idle(fps=30, frames=90):
    """3 s loop. Frame 0 is the rest pose."""

    def tail0(f):
        return 6 * math.sin(2 * math.pi * f / frames)

    def tail1(f):
        # peaks at 120 deg instead of 90 (lags behind tail0) and is 0 at frame 0
        p = 2 * math.pi * f / frames
        return 12 * (math.sin(p) - 0.5 * math.sin(2 * p)) / 1.299

    m = Motion("idle", fps, frames)
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (45, [100, 100 + BREATH_REF]), (90, [100, 100])]))
    held_y, held_s = breath_head(BREATH_REF)  # the head keeps only a little of the breath
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (23, 2.5), (45, 0), (68, -2.5), (90, 0)]),
                                 translate=Track([(0, [0, 0]), (45, [0, held_y]), (90, [0, 0])]),
                                 scale=Track([(0, [100, 100]), (45, [100, held_s]), (90, [100, 100])]))
    blink(m, 59, frames)
    brows(m, {"raise": Track([(0, 0), (15, 0), (30, 0.25), (48, 0), (frames, 0)])})  # a little lift with the tilt
    m.bones["headitem"] = BoneMotion(translate=Track([(0, [0, 0]), (45, [0, -4]), (90, [0, 0])]))
    m.bones["prop_L"] = BoneMotion(rotate=Track([(0, 0), (30, -3), (60, 2), (90, 0)]))
    m.bones["tail0"] = BoneMotion(rotate=Track.sampled(tail0, frames, TAIL_SAMPLE_STEP))
    m.bones["tail1"] = BoneMotion(rotate=Track.sampled(tail1, frames, TAIL_SAMPLE_STEP))
    # arms swing slightly outward with the breath (L = screen left, which rotates clockwise to go out)
    m.bones["upperarm_L"] = BoneMotion(rotate=Track([(0, 0), (45, 2.5), (90, 0)]))
    m.bones["upperarm_R"] = BoneMotion(rotate=Track([(0, 0), (45, -2.5), (90, 0)]))
    m.bones["forearm_L"] = BoneMotion(rotate=Track([(0, 0), (45, 2), (90, 0)]))
    m.bones["forearm_R"] = BoneMotion(rotate=Track([(0, 0), (45, -2), (90, 0)]))
    m.check_frames = [0, 15, 30, 45, 62, 75]
    return m


def talk(fps=30, frames=90):
    """3 s loop of speech: the mouth opens and closes in syllables with two short
    pauses, the head nods lightly with the phrases, one blink.

    Each syllable is a mouth shape mixed from three targets: "a" (open: flat top
    under the upper teeth, round bottom, tongue), "oh" (round, just wide enough
    for the teeth) and "e" (wide and shallow). The inside darkens with the opening.
    """
    m = Motion("talk", fps, frames)
    # (frame, a, o, e): phrase 1, pause, phrase 2, pause, phrase 3
    syllables = [(0, 0, 0, 0), (4, 0.75, 0, 0), (8, 0.15, 0, 0.7), (11, 0, 0.9, 0), (15, 0.2, 0, 0),
                 (18, 0.7, 0, 0.2), (22, 0, 0, 0), (30, 0, 0, 0),
                 (34, 0.2, 0, 0.8), (38, 0.35, 0, 0), (41, 0, 0.8, 0), (45, 0.1, 0, 0), (48, 0.85, 0, 0),
                 (52, 0.1, 0, 0.7), (56, 0, 0.7, 0), (60, 0, 0, 0), (66, 0, 0, 0),
                 (70, 0.7, 0, 0), (74, 0.1, 0, 0.7), (78, 0, 0.85, 0), (83, 0.3, 0, 0), (90, 0, 0, 0)]
    mouth(m, **{name: Track([(s[0], s[i]) for s in syllables]) for i, name in ((1, "open"), (2, "oh"), (3, "e"))})
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (11, -1.5), (22, 0.5), (34, -1), (48, 1.5),
                                               (60, 0), (72, -1.5), (90, 0)]))
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (45, [100, 101]), (90, [100, 100])]))
    blink(m, 25, frames)
    # the brows lift on the stressed syllables of each phrase
    brows(m, {"raise": Track([(0, 0), (4, 0.4), (15, 0.1), (22, 0), (34, 0.3), (48, 0.55), (60, 0.1),
                              (70, 0.4), (83, 0.1), (90, 0)])})
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (30, 4), (60, -4), (90, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (40, 7), (70, -7), (90, 0)]))
    m.check_frames = [0, 11, 29, 48, 56, 78]
    m.face_span = (4, 83)  # the first and the last syllable (the whole motion: glasses were dim from frame 0, a jump)
    return m


def smile(fps=30, frames=60):
    """2 s loop: from the rest face into a big grin and back.

    Grin: mouth morphs to a wide open smile, the eyes close like a blink and turn
    into "^ ^" arcs, cheeks rise, the head tilts, the body bounces twice as in a
    giggle, the tail wags fast.
    """
    m = Motion("smile", fps, frames)
    on, off = 10, 50  # expression fully on between these frames
    mouth(m, smile=Track([(0, 0), (on, 1), (off, 1), (frames, 0)]))
    arc_eyes(m, 6, on, off, frames)
    m.bones["cheeks"] = BoneMotion(
        translate=Track([(0, [0, 0]), (on, [0, -4]), (off, [0, -4]), (frames, [0, 0])]),
        scale=Track([(0, [100, 100]), (on, [112, 112]), (off, [112, 112]), (frames, [100, 100])]))
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (on, 4), (30, 3), (off, 4), (frames, 0)]))
    brows(m, {"raise": hold(on, off, frames, 0.6, 0)})  # up with delight
    # giggle: two quick bounces while the grin is held
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (on, [100, 100]), (17, [101, 98.5]),
                                              (24, [100, 101]), (31, [101, 98.5]), (38, [100, 101]),
                                              (off, [100, 100]), (frames, [100, 100])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (8, 7), (16, -5), (24, 7), (32, -5),
                                               (40, 7), (48, -5), (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (11, 12), (19, -9), (27, 12), (35, -9),
                                               (43, 12), (51, -9), (frames, 0)]))
    ears(m, "perk", frames, at=(17, 31))  # with the giggle's bounces
    m.check_frames = [0, 4, 7, 10, 30, 52]
    m.face_span = (on, off)
    return m


def arc_eyes(m, closed, on, reopen, frames):
    """Laughing "^ ^" eyes (smile, hop, celebrate): the eyes shut like a blink (2 -> `closed`) and turn into
    arcs that grow in by `on`; at `reopen` the same backward. Drawn lids lift away first (no sliver left)."""
    m.bones["eyes"] = BoneMotion(scale=Track([(0, [100, 100]), (2, [100, 100]), (closed, [100, 10]),
                                              (reopen, [100, 10]), (reopen + 4, [100, 100]), (frames, [100, 100])]))
    visible = Track([(0, 100), (closed - 1, 100), (closed, 0), (reopen, 0), (reopen + 1, 100), (frames, 100)],
                    [LINEAR] * 5)
    m.opacity["eye"] = m.opacity["eye_pupil"] = visible
    m.opacity["eye_arcs"] = Track([(0, 0), (closed - 1, 0), (closed, 100), (reopen, 100), (reopen + 1, 0),
                                   (frames, 0)], [LINEAR] * 5)
    m.bones["eye_arcs"] = BoneMotion(scale=Track([(0, [100, 30]), (closed - 1, [100, 30]), (on - 1, [100, 100]),
                                                  (reopen - 1, [100, 100]), (reopen + 1, [100, 30]),
                                                  (frames, [100, 30])]))
    lids_open(m, Track([(0, 0), (closed, 1), (reopen, 1), (reopen + 4, 0), (frames, 0)]))


def wave(fps=30, frames=60):
    """2 s loop: the free (screen-right) arm stays down, only the forearm comes up
    at the elbow and waves, then goes back down; the mouth curves into a light smile.

    Rotation is clockwise-positive with y down; the right arm hangs along +y, so
    swinging it up and out to the right is a negative rotation.
    """
    m = Motion("wave", fps, frames)
    up, hold_end = 12, 48
    raised = -140  # forearm angle while waving; the upper arm does not move at all,
    # so nothing at the shoulder/armpit deforms
    fk = [(0, 0), (up, raised)]
    for i, t in enumerate(range(up + 6, hold_end, 6)):
        fk.append((t, raised + 20 if i % 2 == 0 else raised - 10))
    fk += [(hold_end, raised), (frames, 0)]
    m.bones["forearm_R"] = BoneMotion(rotate=Track(fk))
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (up, -4), (hold_end, -4), (frames, 0)]))
    mouth(m, smile=hold(up, hold_end, frames, 0.3, 0))  # a light, friendly smile while waving
    made_teeth(m, frames)  # too little opening for teeth to read: none
    lids_open(m, hold(up, hold_end, frames, 0.5, 0))  # bright, open eyes
    brows(m, {"raise": hold(up, hold_end, frames, 0.5, 0)})
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (15, 8), (30, -6), (45, 8), (60, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (20, 14), (35, -10), (50, 12), (60, 0)]))
    m.check_frames = [0, 6, 12, 18, 24, 30, 48, 54]
    m.face_span = (up, hold_end)
    return m


def sway_steps(frames, step=12, end=48):
    """살랑살랑, the body's part: the root leaning from side to side on its feet, stepping lightly. Each lean takes
    `step` frames, a small lift on the way over and a soft landing. (Leans every 6 frames, 14 degrees each, were
    tried: after the light first step the body shook.)"""
    lean, lifts = 6, (-8, -5, -5, -3)  # degrees to a side; px the body lifts on each step (the last one back to rest)
    turns = [(0, 0)] + [(t, lean if i % 2 == 0 else -lean) for i, t in enumerate(range(step, end, step))]
    lift, squash = [(0, [0, 0])], [(0, [100, 100])]
    for i, t in enumerate(range(0, end, step)):
        lift += [(t + step // 2, [0, lifts[i]]), (t + step, [0, 0])]
        land = 2 if i == 0 else 1  # % the body gives on landing
        squash += [(t + step, [100 + land, 100 - land]), (t + step + 4, [100, 100])]
    return BoneMotion(rotate=Track(turns + [(end, 0), (frames, 0)]), translate=Track(lift + [(frames, [0, 0])]),
                      scale=Track(squash + [(frames, [100, 100])]))


def sway(fps=30, frames=60):
    """살랑살랑, 2 s: the wave without the arm. The body sways from side to side stepping lightly (sway_steps), the
    head tilted and the tail swinging as in the wave, with its light smile. Any avatar can do it: a motion of its
    own, the 리깅 tab's 몸짓, and what a wave is on an avatar whose arms do not move (motion_types.wave: a special
    item, an animal suit)."""
    m = wave(fps, frames)
    m.name = "sway"
    del m.bones["forearm_R"]
    m.bones["root"] = sway_steps(frames)
    m.check_frames = [0, 6, 12, 18, 24, 30, 36, 42, 48]  # each lift and each landing
    return m


# ---------------------------------------------------------------- expressions
# Each expression is a loop that starts and ends on the rest face (frame 0 == avatar.png):
# ease in by `on`, hold, ease out after `off`.

def hold(on, off, frames, value, rest):
    """rest -> value (by on) -> value (until off) -> rest (at frames)."""
    return Track([(0, rest), (on, value), (off, value), (frames, rest)])


def show(on, off, frames):
    """Opacity of a hidden (generated) part: visible from `on` through `off`."""
    return Track([(0, 0), (on - 1, 0), (on, 100), (off, 100), (off + 1, 0), (frames, 0)], [LINEAR] * 5)


def fade_out(start, end, frames, fade=4):
    """Opacity of a normally visible part: fades out from `start`, back in by `end`.
    Used to hide the upper teeth while the mouth is a frown (the teeth would cut
    the arched mouth into two red corners)."""
    return Track([(0, 100), (start, 100), (start + fade, 0), (end - fade, 0), (end, 100), (frames, 100)],
                 [LINEAR] * 5)


def fade(on, off, frames, fade_len=5, peak=100):
    """Opacity of a hidden (generated) part: fades in from `on`, out after `off`."""
    return Track([(0, 0), (on, 0), (on + fade_len, peak), (off, peak), (off + fade_len, 0), (frames, 0)],
                 [LINEAR] * 5)


def pop(on, off, frames, overshoot=125, small=20):
    """Uniform scale of a comic mark: pops up with an overshoot, shrinks away after `off`."""
    return Track([(0, [small, small]), (on, [small, small]), (on + 3, [overshoot, overshoot]),
                  (on + 6, [92, 92]), (on + 8, [100, 100]), (off, [100, 100]), (off + 4, [small, small]),
                  (frames, [small, small])], [LINEAR, EASE, EASE, EASE, EASE, EASE, LINEAR])


def wiggle(start, end, frames, amp, step=2):
    """Rotation flipping between -amp and +amp every `step` frames."""
    keys = [(0, 0), (start, 0)]
    sign = 1
    for t in range(start + step, end, step):
        keys.append((t, sign * amp))
        sign = -sign
    keys += [(end, 0), (frames, 0)]
    return Track(keys, [LINEAR] * (len(keys) - 1))


def slide_drop(part_bone, m, on, frames, dist=8, until=55):
    """A sweat drop part shows from `on` and slides down `dist` px."""
    m.opacity[part_bone] = show(on, until, frames)
    m.bones[part_bone] = BoneMotion(translate=Track([(0, [0, 0]), (on, [0, 0]), (until - 5, [0, dist]),
                                                     (until + 1, [0, dist]), (until + 2, [0, 0]), (frames, [0, 0])],
                                                    [LINEAR] * 5))


def jitter(start, end, frames, amp, step=2):
    """Trembling: root translate flipping between -amp and +amp every `step` frames."""
    keys = [(0, [0, 0]), (start, [0, 0])]
    sign = 1
    for t in range(start + step, end, step):
        keys.append((t, [sign * amp, 0]))
        sign = -sign
    keys += [(end, [0, 0]), (frames, [0, 0])]
    return Track(keys, [LINEAR] * (len(keys) - 1))


EARS = (("acc_ear_L", -1), ("acc_ear_R", 1))  # an animal hood's ears (accessories: ear_L/R, turning round their
                                             # base) and which way is out
EAR_LAG = 1         # frames the right ear follows the left
EAR_DROOP = 15.0    # degrees the ears hang out when sad (less when tired, bored, sulky, shy: `amount`)
EAR_FLAT = 13.0     # degrees they lie out when afraid, trembling EAR_TREMBLE either way
EAR_TREMBLE = 1.5
EAR_PRESS = 94.0    # % tall they are pressed flat when afraid (hanging out alone it read as sad)
EAR_PIN = 12.0      # degrees they snap back out and stay stiff when angry (the body's trembling shakes them)
EAR_TILT = 10.0     # degrees one ear tilts out when wondering
EAR_WOBBLE = 8.0    # degrees they flop either way, out of step, when dizzy


def ears(m, mood, frames, at=(), amount=None):
    """An animal hood's ears saying the feeling a little, a help to the face, in place of the accessories' flick
    (the motion's own acc_ear tracks win over it). `at`: the frames the mood keys on (on, off for the held ones).
      perk    stretch up and back at each frame of `at` (glad: with the body's bounces)
      spring  up at once at on, held a little up, down by off (surprise)
      droop   out and down slowly from on, held, back by off (sad; `amount` degrees)
      flat    laid out and pressed from on, trembling a little, back by off (afraid; `amount` degrees)
      pin     snapped out at on and held stiff, back by off (angry)
      tilt    the left ear alone out, slowly, held, back by off (wondering)
      wobble  flopping either way out of step from on, fading back by off (dizzy)"""
    snap = (0.2, 0.0, 0.2, 1.0)
    for i, (bone, out) in enumerate(EARS):
        lag = EAR_LAG * i
        if mood == "perk":
            keys = [(0, [100, 100])]
            for t in at:
                keys += [(t + lag - 5, [100, 100]), (t + lag, [97, 109]), (t + lag + 6, [100, 100])]
            keys.append((frames, [100, 100]))
            m.bones[bone] = BoneMotion(scale=Track(keys))
            continue
        on, off = at
        if mood == "spring":
            keys = [(0, [100, 100]), (on + lag, [100, 100]), (on + lag + 3, [95, 114]), (on + lag + 9, [98, 106]),
                    (off - 6, [98, 106]), (off + 2, [100, 100]), (frames, [100, 100])]
            m.bones[bone] = BoneMotion(scale=Track(keys, [EASE, snap] + [EASE] * 4))
        elif mood in ("droop", "tilt"):
            if mood == "tilt" and i:  # the right ear still (not flicking either)
                m.bones[bone] = BoneMotion(rotate=Track([(0, 0), (frames, 0)]))
                continue
            a = out * (amount or (EAR_DROOP if mood == "droop" else EAR_TILT))
            m.bones[bone] = BoneMotion(rotate=Track([(0, 0), (on + lag, 0), (on + lag + 14, a), (off - 6, a),
                                                     (off + 6, 0), (frames, 0)]))
        elif mood == "flat":
            a = amount or EAR_FLAT
            press = 100 - (100 - EAR_PRESS) * a / EAR_FLAT
            keys = [(0, 0), (on + lag, 0), (on + lag + 6, out * a)]
            sign = 1
            for t in range(on + lag + 8, off - 6, 2):
                keys.append((t, out * (a + sign * EAR_TREMBLE)))
                sign = -sign
            keys += [(off - 4, out * a), (off + 6, 0), (frames, 0)]
            m.bones[bone] = BoneMotion(rotate=Track(keys, [EASE, EASE] + [LINEAR] * (len(keys) - 6) + [EASE] * 3),
                                       scale=Track([(0, [100, 100]), (on + lag, [100, 100]),
                                                    (on + lag + 6, [100, press]), (off - 4, [100, press]),
                                                    (off + 6, [100, 100]), (frames, [100, 100])]))
        elif mood == "pin":
            m.bones[bone] = BoneMotion(rotate=Track([(0, 0), (on + lag, 0), (on + lag + 4, out * EAR_PIN),
                                                     (off - 4, out * EAR_PIN), (off + 6, 0), (frames, 0)],
                                                    [EASE, snap, EASE, EASE, EASE]))
        elif mood == "wobble":
            def flop(t, on=on, off=off, phase=math.pi * i):
                env = min(1.0, max(0.0, (t - on) / 10), max(0.0, (off - t) / 10))
                return EAR_WOBBLE * env * math.sin(2 * math.pi * (t - on) / 30 + phase)
            m.bones[bone] = BoneMotion(rotate=Track.sampled(flop, frames, 2))


def angry(fps=30, frames=60):
    """Lids slant down toward the nose, small pupils, frown, flushed cheeks,
    trembling with rage, hammer raised, tail stiff and up."""
    m = Motion("angry", fps, frames)
    on, off = 8, 50
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"angry": hold(on, off, frames, 1, 0)}
    # bared teeth in an open grimace, trembling
    grit = [(0, 0), (on, 1)] + [(t, 0.85 if i % 2 == 0 else 1) for i, t in enumerate(range(on + 6, off - 2, 6))]
    mouth(m, grimace=Track(grit + [(off, 1), (frames, 0)]))
    m.morphs["eye_pupil"] = {"small": hold(on, off, frames, 0.36, 0)}  # ~80% size
    m.opacity["pupil_glare"] = fade(on - 4, off, frames, fade_len=4)  # 인상 3: yellow eyes under a lid line
    m.bones["cheeks"] = BoneMotion(scale=hold(on, off, frames, [122, 122], [100, 100]))
    brows(m, {"angry": hold(on, off, frames, 1, 0)})  # a V
    # the face flushes red (eyelid plates share the skin color, so they follow)
    m.tints["skin"] = (ANGER_RED, hold(on, off, frames, 0.35, 0))
    m.tints["skin_shade"] = (ANGER_RED, hold(on, off, frames, 0.3, 0))
    m.bones["head"] = BoneMotion(rotate=hold(on, off, frames, -2, 0))
    m.bones["root"] = BoneMotion(translate=jitter(on + 4, off - 4, frames, 1.2))
    m.bones["forearm_L"] = BoneMotion(rotate=Track([(0, 0), (on, 50), (20, 42), (28, 52), (36, 42),
                                                    (off, 50), (frames, 0)]))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, -14, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, -10, 0))
    # the popping vein pops up above the head and throbs
    m.opacity["anger"] = show(on, off + 3, frames)
    throb = [(0, [20, 20]), (on, [20, 20]), (on + 3, [130, 130]), (on + 6, [95, 95])]
    for t in range(on + 10, off - 3, 6):
        throb += [(t, [100, 100]), (t + 2, [120, 120])]
    throb += [(off, [100, 100]), (off + 4, [20, 20]), (frames, [20, 20])]
    m.bones["anger"] = BoneMotion(scale=Track(throb))
    ears(m, "pin", frames, at=(on, off))
    m.check_frames = [0, 5, 10, 30, 55]
    m.face_span = (on, off)
    return m


# 인상 3's tears, timed as faceexpression003-04's animation plays them (60 fps there): each wells out
# in 5 frames and at once runs down PUPIL_TEAR_FALL px (4.5 grown-dot radii) in 16, slowly at
# first and faster toward the end: (frame after welling, share of the way)
PUPIL_TEAR_WELL, PUPIL_TEAR_FALL = 5, 65
PUPIL_TEAR_RUN = ((0, 0.0), (3, 0.07), (7, 0.18), (12, 0.5), (16, 1.0))


def pupil_tears(m, part, starts, frames, neck=False):
    """Tears as faceexpression003-04 plays them (part and bone share the name, pivot where the tear
    hangs from the eye), one per start: the drop swells out of the eye, overshooting a little, and
    runs straight down without waiting (PUPIL_TEAR_RUN), stretching a little, gone at the bottom.
    neck: the tail it hangs on ("<part>_neck") grows with it and draws back as it runs off."""
    run_end = PUPIL_TEAR_WELL + PUPIL_TEAR_RUN[-1][0]
    opacity, scale, move, stem = [(0, 0)], [(0, [10, 10])], [(0, [0, 0])], [(0, [10, 10])]

    def add(keys, new):  # a tear may start right where the last one is gone
        keys += [(t, v) for t, v in new if t > keys[-1][0]]

    for start in starts:
        go, gone = start + PUPIL_TEAR_WELL, start + run_end
        add(opacity, [(start - 1, 0), (start, 100), (gone - 3, 100), (gone, 0)])
        add(scale, [(start, [10, 10]), (go, [104, 106]), (go + 3, [100, 100]), (gone, [92, 116])])
        add(move, [(start, [0, 0])] + [(go + t, [0, PUPIL_TEAR_FALL * k]) for t, k in PUPIL_TEAR_RUN])
        add(stem, [(start, [10, 10]), (go, [100, 100]), (go + 5, [10, 10])])
    add(move, [(move[-1][0] + 1, [0, 0])])  # back in place once the last one is gone
    m.opacity[part] = Track(opacity + [(frames, 0)], [LINEAR] * len(opacity))
    m.bones[part] = BoneMotion(scale=Track(scale + [(frames, [10, 10])], [LINEAR] * len(scale)),
                               translate=Track(move + [(frames, [0, 0])], [LINEAR] * len(move)))
    if neck:
        m.opacity[f"{part}_neck"] = Track(opacity + [(frames, 0)], [LINEAR] * len(opacity))
        m.bones[f"{part}_neck"] = BoneMotion(scale=Track(stem + [(frames, [10, 10])]))


# a tear as faceexpression001/002/004-04's animation plays it (60 fps there; px for the studio eye,
# about 24.5 px half wide): per frame from its start, how far it has fallen and how long it is
# (scale-y of the capsule), speeding up, gone past the cheek after TEAR_GONE frames
TEAR_RUN = [0, 1, 4.7, 9.3, 15.7, 23, 31.4, 40.7, 50, 60, 69.3]
TEAR_LENGTH = [100, 123, 131, 146, 154, 162, 169, 177]
TEAR_GONE = 11


def teardrop(m, part, starts, frames):
    """Tears as faceexpression001/002/004-04 play them (part and bone share the name, pivot at the
    top of the capsule), one per start: a capsule of water shows right under the eye and at once
    runs down, speeding up and lengthening (TEAR_RUN, TEAR_LENGTH), and is gone past the cheek."""
    opacity, scale, move = [(0, 0)], [(0, [100, 100])], [(0, [0, 0])]
    for start in starts:
        opacity += [(start - 1, 0), (start, 100), (start + TEAR_GONE - 2, 100), (start + TEAR_GONE, 0)]
        scale += [(start + t, [100, v]) for t, v in enumerate(TEAR_LENGTH)] + [(start + TEAR_GONE, [100, 100])]
        move += [(start + t, [0, v]) for t, v in enumerate(TEAR_RUN)] + [(start + TEAR_GONE, [0, 0])]
    m.opacity[part] = Track(opacity + [(frames, 0)], [LINEAR] * len(opacity))
    m.bones[part] = BoneMotion(scale=Track(scale + [(frames, [100, 100])], [LINEAR] * len(scale)),
                               translate=Track(move + [(frames, [0, 0])], [LINEAR] * len(move)))


def twinkle(frames, start, end, period=8):
    """Weight of a "twinkle" target: the shine shrinks and swells every `period` frames."""
    keys = [(0, 0)] + [(t, 1 if i % 2 == 0 else 0) for i, t in enumerate(range(start, end, period // 2))]
    keys += [(frames, 0)]
    return Track(keys)


def cry(fps=30, frames=120):
    """4 s of crying, as faceexpression001-04 to 004-04 are drawn and animated: the eyes open (no
    lids; drawn lids lift away), the pupils grow and shine with two twinkling white spots, clear
    blue water rises in the bottom of the eyes and ripples, capsule tears run down from under
    them in turn (the right eye first), the mouth frowns and trembles (a mouth with front teeth
    drawn shuts over them; a curved or line mouth opens), sobbing, tail droops. 인상 3 cries
    with its own drawn drops (pupil_tears)."""
    m = Motion("cry", fps, frames)
    on, off = 8, 110
    lids_open(m, hold(on, off, frames, 1, 0))  # drawn lids lift away: wide, brimming eyes
    brows(m, {"sad": hold(on, off, frames, 1, 0)})
    # the pupils grow at once and shine (the animations: in 5 frames, out in the last 6)
    grown = Track([(0, 0), (5, 1), (frames - 6, 1), (frames, 0)])
    m.morphs["eye_pupil"] = {"teary": grown}
    for shine in ("eye_shine", "pupil_shine"):
        m.opacity[shine] = Track([(0, 0), (5, 100), (frames - 6, 100), (frames, 0)], [LINEAR] * 3)
        m.morphs[shine] = {"twinkle": twinkle(frames, 5, frames - 6)}
    # the mouth frowns (a drawn-teeth mouth shuts over its teeth), eases flat on a sob, frowns again
    wail = [(0, 0), (on, 1), (26, 1), (30, 0.3), (38, 0.3), (42, 1), (68, 1), (72, 0.3), (80, 0.3), (84, 1),
            (off, 1), (frames, 0)]
    m.morphs["mouth"] = {"cry": Track(wail)}
    m.tints["cry_mouth"] = (MOUTH_INNER, Track([(t, 0.55 * w) for t, w in wail], [LINEAR] * (len(wail) - 1)))
    m.opacity["drawn_teeth"] = fade_out(on - 6, off + 6, frames)
    # the water rises into the bottom of the eyes, ripples, and sinks away at the end
    m.opacity["welling"] = show(1, frames - 1, frames)
    rise, sink = 12, off - 6
    steps = [(0, 0)] + [(tt, (i + 1) % 4) for i, tt in enumerate(range(rise + 6, sink, 6))]
    steps += [(steps[-1][0] + 6, 0), (frames, 0)] if steps[-1][0] + 6 < frames else [(frames, 0)]
    m.morphs["welling"] = {f"flow{k}": Track([(tt, 1 if ph == k else 0) for tt, ph in steps], [LINEAR] * (len(steps) - 1))
                           for k in (1, 2, 3)}
    m.morphs["welling"]["empty"] = Track([(0, 1), (2, 1), (rise, 0), (sink, 0), (sink + 9, 1), (frames, 1)])
    # tears in turn, right eye first, at the animations' pace (about every 13 frames)
    for part, starts in (("tear_r1", [12, 62]), ("tear_l1", [29, 79]), ("tear_r2", [38, 88]), ("tear_l2", [50, 100])):
        teardrop(m, part, starts, frames)
    # 인상 3 (faceexpression003-04): drops well out under the dots instead and run down at once,
    # one after another in turn, each out from the eye's outer corner on a tail
    pupil_tears(m, "pupil_tear_L", [12, 34, 56, 78], frames, neck=True)
    pupil_tears(m, "pupil_tear_R", [23, 45, 67, 89], frames, neck=True)
    sob = [(0, [100, 100]), (on, [100, 100])]
    for t in range(on + 6, off - 4, 10):
        sob += [(t, [100, 98.5]), (t + 4, [100, 100])]
    sob += [(off, [100, 100]), (frames, [100, 100])]
    m.bones["root"] = BoneMotion(scale=Track(sob))
    m.bones["head"] = BoneMotion(translate=hold(on, off, frames, [0, 3], [0, 0]))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 10, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 12, 0))
    ears(m, "droop", frames, at=(on, off))
    m.check_frames = [0, 12, 20, 30, 40, 50, 62, 76, 100, 116]
    m.face_span = (on, off)
    return m


def tired(fps=30, frames=90):
    """3 s: droopy half-closed lids, dozes off (lids almost shut, head sinks,
    mouth sags open), jerks awake, back to droopy, then recovers."""
    m = Motion("tired", fps, frames)
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.opacity["dark_circles"] = Track([(0, 0), (2, 0), (12, 100), (80, 100), (88, 0), (frames, 0)])
    # "tired" is the almost-shut lid: ~0.45 is droopy half-closed, 1.0 is dozing
    m.morphs["lids"] = {"tired": Track([(0, 0), (10, 0.45), (28, 0.45), (46, 1.0), (50, 1.0), (53, 0.35),
                                        (56, 0.45), (80, 0.45), (88, 0), (frames, 0)])}
    # a small tired "o" that sags open while dozing (reference "tired")
    mouth(m, yawn=Track([(0, 0), (10, 0.35), (28, 0.35), (46, 1.0), (50, 1.0), (53, 0.2), (56, 0.35), (80, 0.35),
                         (88, 0), (frames, 0)]))
    m.bones["head"] = BoneMotion(
        rotate=Track([(0, 0), (10, 0), (28, 2), (46, 6), (50, 6), (53, -1), (58, 0), (frames, 0)]),
        translate=Track([(0, [0, 0]), (28, [0, 0]), (46, [0, 5]), (50, [0, 5]), (53, [0, -1]),
                         (58, [0, 0]), (frames, [0, 0])]))
    m.bones["root"] = BoneMotion(scale=hold(10, 80, frames, [100, 99], [100, 100]))
    # heavy brows sinking with the lids; they jump up as she jerks awake
    brows(m, {"low": Track([(0, 0), (10, 0.7), (28, 0.7), (46, 1), (50, 1), (53, 0), (58, 0.7), (80, 0.7),
                            (88, 0), (frames, 0)]),
              "raise": Track([(0, 0), (50, 0), (53, 0.8), (58, 0), (frames, 0)])})
    m.bones["tail0"] = BoneMotion(rotate=hold(10, 80, frames, 8, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(10, 80, frames, 10, 0))
    # "zZ" drifts up while dozing and vanishes on the jerk awake; a fainter one
    # rises again while she is droopy
    lin = lambda keys: Track(keys, [LINEAR] * (len(keys) - 1))
    m.opacity["zzz"] = lin([(0, 0), (24, 0), (30, 100), (50, 100), (53, 0), (62, 0), (68, 75), (80, 75),
                            (86, 0), (frames, 0)])
    m.bones["zzz"] = BoneMotion(
        translate=lin([(0, [0, 6]), (24, [0, 6]), (52, [4, -10]), (53, [0, 6]), (62, [0, 6]), (86, [3, -8]),
                       (frames, [0, 6])]),
        scale=lin([(0, [80, 80]), (24, [80, 80]), (52, [110, 110]), (53, [80, 80]), (62, [80, 80]),
                   (86, [105, 105]), (frames, [80, 80])]),
        rotate=Track([(0, 0), (30, -5), (40, 5), (50, -3), (53, 0), (70, 4), (80, -4), (frames, 0)]))
    # once the mouth has sagged open, drool slowly dribbles from the lower lip; snaps back on waking
    # (gone as the mouth starts to shut at 50)
    m.opacity["drool"] = show(40, 49, frames)
    m.bones["drool"] = BoneMotion(
        scale=Track([(0, [100, 1]), (40, [100, 1]), (48, [100, 100]), (49, [100, 103]), (50, [100, 1]),
                     (frames, [100, 1])], [LINEAR, (0.3, 0.3, 0.6, 1.0), EASE, LINEAR, LINEAR]),
        rotate=Track([(0, 0), (40, 0), (45, 2), (49, -1.5), (50, 0), (frames, 0)]))
    ears(m, "droop", frames, at=(10, 80), amount=10)  # heavy, less than sad
    m.check_frames = [0, 10, 30, 44, 50, 55, 72, 85]
    m.face_span = (10, 80)
    return m


def nervous(fps=30, frames=60):
    """Worried lids, a sweat drop slides down, eyes dart left and right, a
    wobbling open grimace, slight trembling, tail tucked in."""
    m = Motion("nervous", fps, frames)
    on, off = 8, 50
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"sad": hold(on, off, frames, 0.4, 0)}
    lids_open(m, hold(on, off, frames, 0.6, 0))  # worried, wide eyes on a face with drawn lids
    brows(m, {"sad": hold(on, off, frames, 0.9, 0)})
    m.bones["sweat"] = BoneMotion(translate=Track([(0, [0, 0]), (6, [0, 0]), (50, [0, 8]), (56, [0, 8]),
                                                   (57, [0, 0]), (frames, [0, 0])], [LINEAR] * 5))
    m.bones["pupils"] = BoneMotion(translate=Track([(0, [0, 0]), (on, [0, 0]), (11, [-5, 0]), (19, [-5, 0]),
                                                    (22, [5, 0]), (30, [5, 0]), (33, [-5, 0]), (41, [-5, 0]),
                                                    (44, [3, 0]), (off, [0, 0]), (frames, [0, 0])]))
    # flustered: a wobbling open grimace (reference "flustered")
    wobble = [(0, 0), (on, 0.6), (14, 0.4), (20, 0.6), (26, 0.4), (32, 0.6), (38, 0.4), (44, 0.6), (off, 0.5),
              (58, 0), (frames, 0)]
    mouth(m, grimace=Track(wobble))
    made_teeth(m, frames, grimace=Track([(t, min(1.0, 1.5 * w)) for t, w in wobble]))  # teeth bared bigger
    m.bones["root"] = BoneMotion(translate=jitter(on, off, frames, 0.8))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 12, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 15, 0))
    # flustered: more sweat, the cheeks go pink (the tension strokes over the head were taken out: only the sweat)
    slide_drop("sweat_drops", m, 12, frames, dist=6)
    for part, at in (("sweat", 6), ("sweat_drops", 12)):  # the drops fade away over 4 frames (all three gone at
        m.opacity[part] = Track([(0, 0), (at - 1, 0), (at, 100), (52, 100), (56, 0), (frames, 0)],  # once at 56:
                                [LINEAR] * 5)                                                       # a jump)
    m.opacity["flush"] = fade(on - 2, off, frames, fade_len=8, peak=70)
    m.bones["cheeks"] = BoneMotion(scale=hold(on, off, frames, [110, 110], [100, 100]))
    ears(m, "flat", frames, at=(on, off), amount=7)  # uneasy: a little laid back, trembling
    m.check_frames = [0, 8, 15, 25, 35, 52]
    m.face_span = (on, off)
    return m


def scared(fps=30, frames=60):
    """Eyes wide with tiny pupils, a wide open scream, a sweat drop, fast
    trembling, head pulls back, the halo jumps, tail tucked, free arm raised."""
    m = Motion("scared", fps, frames)
    on, off = 6, 50
    # fear drains the color from the upper face, fading out by the eyes
    m.opacity["fear_shade"] = fade(on, off, frames, fade_len=6)
    m.bones["eyes"] = BoneMotion(scale=hold(on, off, frames, [112, 118], [100, 100]))
    m.morphs["eye_pupil"] = {"small": hold(on, off, frames, 1, 0)}
    lids_open(m, hold(on - 2, off, frames, 1, 0))  # eyes wide open (drawn lids lifted)
    brows(m, {"sad": hold(on, off, frames, 0.8, 0), "raise": hold(on, off, frames, 0.6, 0)})
    mouth(m, scream=hold(on, off, frames, 1, 0))
    m.opacity["sweat"] = show(6, 55, frames)
    m.bones["sweat"] = BoneMotion(translate=Track([(0, [0, 0]), (6, [0, 0]), (50, [0, 8]), (56, [0, 8]),
                                                   (57, [0, 0]), (frames, [0, 0])], [LINEAR] * 5))
    m.bones["root"] = BoneMotion(translate=jitter(on + 2, off, frames, 1.5))
    m.bones["head"] = BoneMotion(rotate=hold(on, off, frames, -3, 0), translate=hold(on, off, frames, [0, -2], [0, 0]))
    m.bones["headitem"] = BoneMotion(translate=Track([(0, [0, 0]), (4, [0, -14]), (10, [0, -2]),
                                                      (off, [0, -2]), (58, [0, 0]), (frames, [0, 0])]))
    m.bones["forearm_R"] = BoneMotion(rotate=hold(on, off, frames, -50, 0))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 20, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 18, 0))
    # gloom lines running down the face, cold sweat (the lightning squiggle outside the head was taken out)
    m.opacity["gloom"] = show(on, off + 6, frames)
    m.bones["gloom"] = BoneMotion(scale=Track([(0, [100, 1]), (on, [100, 1]), (on + 8, [100, 100]),
                                               (off, [100, 100]), (off + 6, [100, 1]), (frames, [100, 1])]))
    slide_drop("cold_sweat", m, on + 6, frames)
    ears(m, "flat", frames, at=(on, off))
    m.check_frames = [0, 4, 10, 30, 52]
    m.face_span = (on, off)
    return m


def surprised(fps=30, frames=60):
    """Sudden shock: the mouth snaps into a small dark "o" (reference
    "surprised"), wide eyes with tiny pupils that quiver, then stare, a
    jump, halo pops up, both forearms fly up, tail bristles.

    The mouth switches crisply in `switch` frames; the teeth are cut (no fades)."""
    m = Motion("surprised", fps, frames)
    on, off, switch = 4, 46, 3
    shut = off + switch
    cut = [LINEAR] * 5
    mouth_keys = [(0, 0), (1, 0), (1 + switch, 1), (off, 1), (shut, 0), (frames, 0)]
    mouth(m, o=Track(mouth_keys, cut))
    m.opacity["teeth"] = Track([(0, 100), (1, 100), (2, 0), (shut - 1, 0), (shut, 100), (frames, 100)], cut)
    # the eyes fly wide open with a small overshoot and stay still (moving the whole
    # eye would slide it over the face)
    m.bones["eyes"] = BoneMotion(
        scale=Track([(0, [100, 100]), (on, [122, 116]), (on + 3, [116, 110]), (on + 5, [118, 112]),
                     (off, [118, 112]), (frames, [100, 100])],
                    [(0.2, 0.0, 0.2, 1.0), EASE, EASE, EASE, EASE]))
    m.morphs["eye_pupil"] = {"small": hold(on, off, frames, 0.82, 0)}  # ~55% size
    # drawn lids fly up with the eyes and the brows shoot up, overshooting a little
    jolt = [(0.2, 0.0, 0.2, 1.0), EASE, EASE, EASE]
    lids_open(m, Track([(0, 0), (on, 1), (off, 1), (frames, 0)], jolt[:1] + jolt[2:]))
    brows(m, {"raise": Track([(0, 0), (on, 1.15), (on + 4, 1), (off, 1), (frames, 0)], jolt)})
    # the shrunken pupils quiver with the shock, the quiver dying out; then they stare straight ahead
    quiver = [(on + 1 + 2 * i, [a, -0.3 * a]) for i, a in enumerate((1.4, -1.2, 1.0, -0.8, 0.6, -0.4))]
    keys = [(0, [0, 0]), (on, [0, 0])] + quiver + [(on + 13, [0, 0]), (frames, [0, 0])]
    m.bones["pupils"] = BoneMotion(translate=Track(keys, [LINEAR] * (len(keys) - 1)))
    snap = (0.2, 0.0, 0.2, 1.0)  # fast start, soft landing
    # jump: up fast, land, settle
    m.bones["root"] = BoneMotion(translate=Track([(0, [0, 0]), (4, [0, -10]), (9, [0, 0]), (frames, [0, 0])],
                                                 [snap, (0.5, 0.0, 1.0, 1.0), EASE]))
    m.bones["headitem"] = BoneMotion(translate=Track([(0, [0, 0]), (5, [0, -18]), (12, [0, -3]),
                                                      (off, [0, -3]), (frames, [0, 0])]))
    m.bones["head"] = BoneMotion(rotate=hold(on, off, frames, -3, 0))
    m.bones["forearm_R"] = BoneMotion(rotate=Track([(0, 0), (on, -70), (off, -70), (frames, 0)], [snap, EASE, EASE]))
    m.bones["forearm_L"] = BoneMotion(rotate=Track([(0, 0), (on, 35), (off, 35), (frames, 0)], [snap, EASE, EASE]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (on, -16), (off, -16), (frames, 0)], [snap, EASE, EASE]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (on + 2, -14), (off, -14), (frames, 0)], [snap, EASE, EASE]))
    ears(m, "spring", frames, at=(on, off))  # up with the jump
    # "!" pops up beside the head, wobbles, and shrinks away with the mouth
    m.opacity["exclaim"] = show(2, off + 3, frames)
    m.bones["exclaim"] = BoneMotion(scale=pop(2, off, frames, overshoot=135),
                                    rotate=Track([(0, 0), (10, 0), (13, -8), (16, 6), (19, -3), (22, 0), (frames, 0)]))
    m.check_frames = [0, 2, 3, 5, 20, 21, 47, 48, 55]
    m.face_span = (on, off)
    return m


THINK_ARM = (0, 160)  # degrees the screen-right upper arm swings in and the forearm folds: the hand under the chin,
# in front of the neck. The upper arm stays, as the thanks' (swung in 20 its edge over a sleeveless top showed cut in a
# step; 35-60 to reach the chin itself, the shoulder broke open at its outside); folded further (170) the hand stands
# up by the shoulder, away from the chin
ARM_FRONT_TRACK = "arm_front_R"  # auto_rig.ARM_FRONT_TRACK: shows the arm's copies drawn in front of the body
ARM_FRONT_LINE_TRACK = "arm_front_line_R"  # auto_rig.ARM_FRONT_LINE_TRACK: their outline (over a top of the
# sleeve's color the arm showed no shape); shown once the hand has left its place, not at rest (a line popping up
# around the still arm) and gone before it is back
ARM_FRONT_EDGE_TRACK = "arm_front_edge_R"  # auto_rig.ARM_FRONT_EDGE_TRACK
# per arm (copies, outline, edge): auto_rig.ARM_FRONT_TRACKS. The screen-left arm's copies lie under the right's
ARM_FRONT_TRACKS = {"R": (ARM_FRONT_TRACK, ARM_FRONT_LINE_TRACK, ARM_FRONT_EDGE_TRACK),
                    "L": ("arm_front_L", "arm_front_line_L", "arm_front_edge_L")}
THINK_LINE = 5 # frames past the arm starting to move / before it is back the outline shows / goes
THINK_TURN = (0.6, -0.2)  # head_turn (turn) toward the hand while pondering, and away as the eyes wander


def think(fps=30, frames=90):
    """3 s of pondering, the chin on the hand: the free (screen-right) hand comes up just under the chin and the
    head tilts and rests on it, the body leans a little, the eyes look up and wander, a "?" pops up and sways, the
    mouth is pushed to one side in a small pout, one blink.

    The arm swings in across the body (THINK_ARM): drawn behind the body, it went behind it (the arm looked folded
    behind the back), so its copies drawn in front are shown meanwhile (ARM_FRONT_TRACK). Swinging in, no armpit
    opens (turning the upper arm out does: the 8 degree limit); but swung in 35-60 degrees (the hand right on the
    chin) the shoulder broke open at its outside, and at 20 a sleeveless top's edge showed cut in a step, so it stays
    and only the forearm folds, the head leaning down onto the hand. A tub or animal type has no
    arms: it leans and tilts."""
    m = Motion("think", fps, frames)
    on, off = 10, 78
    # the hand up to the chin: the forearm folds (the upper arm stays, THINK_ARM); drawn in front of the body and the
    # face meanwhile (the arm's copies, auto_rig.arm_front_copies)
    up, forearm = THINK_ARM
    m.bones["upperarm_R"] = BoneMotion(rotate=Track([(0, 0), (3, 0), (on + 4, up), (off - 4, up), (frames - 2, 0),
                                                     (frames, 0)]))
    m.bones["forearm_R"] = BoneMotion(rotate=Track([(0, 0), (on, forearm), (off, forearm), (frames, 0)]))
    m.opacity[ARM_FRONT_TRACK] = show(1, frames - 1, frames)
    m.opacity[ARM_FRONT_LINE_TRACK] = show(THINK_LINE, frames - THINK_LINE, frames)
    # a sleeveless top's edge over the arm, on the arm only while it has hardly left its place (as it lies at rest)
    m.opacity[ARM_FRONT_EDGE_TRACK] = Track([(0, 0), (1, 100), (THINK_LINE - 1, 100), (THINK_LINE, 0),
                                             (frames - THINK_LINE, 0), (frames - THINK_LINE + 1, 100),
                                             (frames - 1, 100), (frames, 0)], [LINEAR] * 7)
    m.bones["root"] = BoneMotion(rotate=Track([(0, 0), (on, 1.5), (40, 1), (60, 2), (off, 1.5), (frames, 0)]),
                                 scale=Track([(0, [100, 100]), (45, [100, 101]), (90, [100, 100])]))
    # the head tilts and rests on the hand
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (on, 5), (40, 4), (60, 6), (off, 5), (frames, 0)]),
                                 translate=hold(on + 4, off - 2, frames, [1, 8], [0, 0]))
    # look up-right, wander up-left, back up-right; the head turns after the eyes a few frames later (toward the
    # hand it leans on, a little the other way as they wander), blinking as it turns back
    m.bones["pupils"] = BoneMotion(translate=Track([(0, [0, 0]), (on, [5, -4]), (34, [5, -4]), (40, [-4, -5]),
                                                    (58, [-4, -5]), (63, [4, -4]), (off, [4, -4]),
                                                    (frames, [0, 0])]))
    toward, away = THINK_TURN
    turn(m, Track([(0, 0), (3, 0), (14, toward), (40, toward), (50, away), (63, away), (70, toward), (off, toward),
                   (frames - 2, 0), (frames, 0)]))
    lids_open(m, hold(on, off, frames, 0.5, 0))  # drawn lids lift so the eyes can look up
    blink(m, 42, frames)
    brows(m, {"quirk": hold(on, off, frames, 1, 0)})  # one brow cocked
    m.opacity["teeth"] = fade_out(on - 6, off + 6, frames)
    mouth(m, frown=hold(on, off, frames, 0.35, 0))
    m.bones["mouth"] = BoneMotion(translate=hold(on, off, frames, [6, 0], [0, 0]))
    m.opacity["question"] = show(on + 2, off + 3, frames)
    m.bones["question"] = BoneMotion(
        scale=pop(on + 2, off, frames),
        rotate=Track([(0, 0), (on + 10, 0), (32, -7), (50, 6), (68, -5), (off, 0), (frames, 0)]),
        translate=Track([(0, [0, 0]), (on + 10, [0, 0]), (32, [0, -3]), (50, [0, 2]), (68, [0, -3]),
                         (off, [0, 0]), (frames, [0, 0])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (30, 5), (60, -3), (90, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (40, 8), (70, -6), (90, 0)]))
    ears(m, "tilt", frames, at=(on, off))  # wondering
    m.check_frames = [0, 5, 14, 30, 45, 60, 85]
    m.face_span = (on, off)
    return m


def envelope(on, off, ramp=8):
    """0 before `on`, eases up to 1 over `ramp` frames, back down to 0 by `off`."""
    def env(t):
        if t <= on or t >= off:
            return 0.0
        k = min((t - on) / ramp, (off - t) / ramp, 1.0)
        return k * k * (3 - 2 * k)
    return env


WINK_FLING = (14.0, -9.0)  # px the wink's star flies off outward (screen right) and up from the eye's corner
WINK_STAR_LIFE = 18       # frames it is out, from the eye shutting
FLING = (0.2, 0.6, 0.4, 1.0)  # off fast, slowing down


def wink_star(m, at, frames):
    """The wink's star (generated.wink_star_part): pops out by the eye's outer corner as it shuts at `at`, flies off
    outward and up, slowing, turning a little, and shrinks away; back in place, hidden, for the rest pose."""
    gone = at + WINK_STAR_LIFE
    m.opacity["wink_star"] = show(at, gone, frames)
    m.bones["wink_star"] = BoneMotion(
        scale=Track([(0, [20, 20]), (at, [20, 20]), (at + 3, [125, 125]), (at + 6, [100, 100]),
                     (gone - 6, [100, 100]), (gone, [20, 20]), (frames, [20, 20])],
                    [LINEAR, EASE, EASE, LINEAR, EASE, LINEAR]),
        translate=Track([(0, [0, 0]), (at, [0, 0]), (gone, list(WINK_FLING)), (gone + 1, [0, 0]), (frames, [0, 0])],
                        [LINEAR, FLING, LINEAR, LINEAR]),
        rotate=Track([(0, 0), (at, 0), (gone, 25), (gone + 1, 0), (frames, 0)], [LINEAR, FLING, LINEAR, LINEAR]))


def wink(fps=30, frames=60):
    """2 s (reference "wink"): the screen-right eye shuts into a "^" over a grin, a small star pops out by it and
    flies off (wink_star), the head tilts toward the wink, cheeks lift."""
    m = Motion("wink", fps, frames)
    on, off = 6, 46
    # the right eye shuts under a skin-colored lid (no eyelid shows), leaving the "^"
    m.opacity["wink_lid"] = show(1, frames - 2, frames)
    m.morphs["wink_lid"] = {"wink": Track([(0, 0), (2, 0), (on, 1), (off, 1), (off + 4, 0), (frames, 0)])}
    m.opacity["wink_arc"] = show(on - 1, off + 1, frames)
    mouth(m, smile=hold(on + 2, off, frames, 0.85, 0))
    lids_open(m, hold(on, off, frames, 0.5, 0))  # the open eye brightens
    brows(m, {"wink": hold(on, off, frames, 1, 0)})
    m.bones["head"] = BoneMotion(rotate=hold(on, off, frames, 6, 0))
    m.bones["cheeks"] = BoneMotion(translate=hold(on, off, frames, [0, -3], [0, 0]),
                                   scale=hold(on, off, frames, [110, 110], [100, 100]))
    wink_star(m, on, frames)
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (on, [101, 98.5]), (on + 5, [100, 100.5]),
                                              (on + 9, [100, 100]), (frames, [100, 100])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (10, 8), (20, -5), (30, 8), (40, -5), (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (13, 12), (23, -8), (33, 12), (43, -8), (frames, 0)]))
    m.check_frames = [0, 3, 8, 20, 40, 52]
    m.face_span = (on, off)
    return m


HOP_HEIGHT = 30   # px the body leaves the ground at the top of the hop
HOP_SPREAD = 16   # degrees each leg swings out in the air
HOP_CROUCH = 9    # px the body sinks as the knees bend (the legs shortened by LEGS_BENT)
LEGS_BENT = ([100, 94], [100, 92])  # thigh, shin scale of bent knees (seen from the front: shorter)
CHEER_FOREARM = (45, -70)  # degrees each forearm comes up (screen left, right): as far as angry and surprised


def hop(fps=30, frames=60):
    """2 s of joy with the whole body: the knees bend, then one hop straight up with the legs
    swinging out and both forearms thrown up at the elbows in a cheer (the upper arms stay still),
    a landing that squashes and bounces once; the face grins with "^ ^" eyes (no star: the body says it).

    The legs only swing sideways and bend (a front view shows those); the feet keep their drawn
    angle. Crouching shortens the legs, so the body sinks by as much to keep the feet on the ground."""
    m = Motion("hop", fps, frames)
    on, off = 8, 46
    crouch, up, top, land, bounce, settle = 7, 11, 17, 24, 29, 34
    snap, drop = (0.2, 0.0, 0.2, 1.0), (0.5, 0.0, 1.0, 1.0)  # fast start, soft top; falling faster
    # the body: sink, spring up, fall, land squashed, bounce once, settle
    m.bones["root"] = BoneMotion(
        translate=Track([(0, [0, 0]), (crouch, [0, HOP_CROUCH]), (up, [0, -6]), (top, [0, -HOP_HEIGHT]),
                         (land, [0, HOP_CROUCH / 2]), (bounce, [0, -3]), (settle, [0, 0]), (frames, [0, 0])],
                        [EASE, snap, (0.2, 0.6, 0.4, 1.0), drop, EASE, EASE, EASE]),
        scale=Track([(0, [100, 100]), (crouch, [102, 97]), (up, [97, 104]), (top, [100, 100]),
                     (land, [105, 94]), (bounce, [99, 102]), (settle, [100, 100]), (frames, [100, 100])]))
    # the legs: bent in the crouch and on landing, swung out and a little bent in the air
    for side, out in (("L", 1), ("R", -1)):
        m.bones[f"thigh_{side}"] = BoneMotion(
            rotate=Track([(0, 0), (crouch, 0), (up, out * 6), (top, out * HOP_SPREAD), (land - 2, out * 3),
                          (land, 0), (frames, 0)]),
            scale=Track([(0, [100, 100]), (crouch, LEGS_BENT[0]), (up, [100, 100]), (top, [100, 97]),
                         (land - 1, [100, 100]), (land, [100, 97]), (settle, [100, 100]), (frames, [100, 100])]))
        m.bones[f"shin_{side}"] = BoneMotion(
            rotate=Track([(0, 0), (up, 0), (top, -out * 8), (land - 2, 0), (frames, 0)]),  # the feet tuck in
            scale=Track([(0, [100, 100]), (crouch, LEGS_BENT[1]), (up, [100, 100]), (top, [100, 94]),
                         (land - 1, [100, 100]), (land, [100, 95]), (settle, [100, 100]), (frames, [100, 100])]))
    # a cheer: the forearms fly up at the elbows as the body springs (the upper arms stay: turning them
    # at the shoulder opens the armpit of every sleeve), within the range the other motions use
    m.bones["forearm_L"] = BoneMotion(rotate=Track([(0, 0), (crouch, 0), (up + 3, CHEER_FOREARM[0]),
                                                    (off - 6, CHEER_FOREARM[0] - 5), (frames, 0)], [EASE, snap, EASE, EASE]))
    m.bones["forearm_R"] = BoneMotion(rotate=Track([(0, 0), (crouch, 0), (up + 3, CHEER_FOREARM[1]),
                                                    (off - 6, CHEER_FOREARM[1] + 5), (frames, 0)], [EASE, snap, EASE, EASE]))
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (crouch, 0), (top, -4), (land, 2), (off, 0), (frames, 0)]))
    # the face: a grin with "^ ^" eyes (as smile)
    mouth(m, smile=hold(on, off, frames, 1, 0))
    arc_eyes(m, 5, on, off, frames)
    brows(m, {"raise": hold(on, off, frames, 0.8, 0)})
    m.bones["cheeks"] = BoneMotion(translate=hold(on, off, frames, [0, -4], [0, 0]),
                                   scale=hold(on, off, frames, [112, 112], [100, 100]))
    m.bones["headitem"] = BoneMotion(translate=Track([(0, [0, 0]), (top, [0, -5]), (land + 2, [0, 2]),
                                                      (settle, [0, 0]), (frames, [0, 0])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (10, 9), (18, -7), (26, 9), (34, -6), (42, 5), (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (13, 13), (21, -10), (29, 12), (37, -8), (45, 6), (frames, 0)]))
    ears(m, "perk", frames, at=(11, 29))  # with the take-off and the rebound
    m.check_frames = [0, 5, 7, 11, 17, 24, 29, 40, 55]
    m.face_span = (on, off)
    return m


SHY_HEAD = (0.8, -0.3, -3)  # pitch, turn (toward the screen-left the eyes glance down to), tilt degrees


def shy(fps=30, frames=60):
    """2 s (reference "shy"): eyes glance down and away, the head ducks and
    tilts, cheeks flush pink and swell, three short strokes
    flutter beside the head, a small closed smile, a bashful sway."""
    m = Motion("shy", fps, frames)
    on, off = 8, 50
    # eyes down and away, one glance across to the other side, then back
    m.bones["pupils"] = BoneMotion(translate=Track([(0, [0, 0]), (on, [-4, 3]), (18, [-4, 3]), (22, [5, 2]),
                                                    (30, [5, 2]), (34, [-4, 3]), (off, [-4, 3]), (frames, [0, 0])]))
    blink(m, 40, frames)
    brows(m, {"sad": hold(on, off, frames, 0.5, 0)})  # bashful
    # the head ducks (bows: pitch) and turns a little toward where the eyes hide, tilted less than before (moving it
    # down 2 px and tilting 6 degrees read as the head sliding; SHY_HEAD)
    duck, away, tilt = SHY_HEAD
    pitch(m, hold(on, off, frames, duck, 0))
    turn(m, hold(on, off, frames, away, 0))
    m.bones["head"].rotate = hold(on, off, frames, tilt, 0)
    m.bones["cheeks"] = BoneMotion(scale=hold(on, off, frames, [120, 120], [100, 100]))
    m.opacity["flush"] = fade(on - 2, off, frames, fade_len=8)  # the cheeks go pink
    # (the tension strokes over the head were taken out)
    mouth(m, e=hold(on, off, frames, 0.25, 0))
    made_teeth(m, frames)  # a small smile: no teeth
    m.bones["root"] = BoneMotion(rotate=Track([(0, 0), (on, 0), (20, 1.5), (32, -1.5), (44, 1.5), (off + 4, 0),
                                               (frames, 0)]))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 10, 0))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (on, 12), (26, 4), (off, 12), (frames, 0)]))
    ears(m, "droop", frames, at=(on, off), amount=7)  # bashful: a little down
    m.check_frames = [0, 8, 20, 32, 44, 55]
    m.face_span = (on, off)
    return m


def love(fps=30, frames=60):
    """2 s (reference "in love"): the pupils turn into pink hearts that beat
    with a bounce (swell past full size, dip, settle) while two faint
    afterimages ripple out from them like waves, a big smile, pink flushed
    cheeks, the head sways dreamily, tail wags."""
    m = Motion("love", fps, frames)
    on, off, every = 6, 50, 10
    m.opacity["eye_pupil"] = Track([(0, 100), (on - 1, 100), (on, 0), (off, 0), (off + 1, 100), (frames, 100)],
                                   [LINEAR] * 5)
    m.opacity["heart_eyes"] = show(on, off, frames)
    beats = list(range(on + 2, off - 11, every))
    # bounce: past full size, a dip below rest, a smaller rebound, settle
    beat = [(0, 0), (on, 0)]
    for t in beats:
        beat += [(t, 0), (t + 2, 1), (t + 4, -0.15), (t + 6, 0.35), (t + 8, 0)]
    beat += [(off, 0), (frames, 0)]
    m.morphs["heart_eyes"] = {"beat": Track(beat)}
    # afterimages: each beat sends a wave out, the second one a moment later
    lin = lambda keys: Track(keys, [LINEAR] * (len(keys) - 1))
    for pid, delay, peak in (("heart_echo1", 1, 100), ("heart_echo2", 3, 85)):
        grow, fade_keys = [(0, 0)], [(0, 0)]
        for t in beats:
            t0 = t + delay
            grow += [(t0, 0), (t0 + 8, 1), (t0 + 9, 0)]
            fade_keys += [(t0 - 1, 0), (t0, peak), (t0 + 8, 0)]
        grow.append((frames, 0))
        fade_keys.append((frames, 0))
        m.morphs[pid] = {"beat": Track(grow, [LINEAR] + [(0.2, 0.6, 0.4, 1.0), LINEAR, LINEAR] * len(beats))}
        m.opacity[pid] = lin(fade_keys)
    mouth(m, smile=hold(on, off, frames, 1, 0))
    lids_open(m, hold(on, off, frames, 0.7, 0))  # the heart eyes show whole
    brows(m, {"raise": hold(on, off, frames, 0.5, 0), "sad": hold(on, off, frames, 0.3, 0)})  # dreamy
    m.bones["cheeks"] = BoneMotion(translate=hold(on, off, frames, [0, -3], [0, 0]),
                                   scale=hold(on, off, frames, [115, 115], [100, 100]))
    m.opacity["flush"] = fade(on - 2, off, frames, fade_len=8)  # the cheeks go pink
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (on, 4), (20, -3), (34, 4), (46, -2), (off + 4, 0),
                                               (frames, 0)]))
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (on, [100, 100]), (14, [100.5, 99]),
                                              (22, [100, 100.8]), (30, [100.5, 99]), (38, [100, 100.8]),
                                              (off, [100, 100]), (frames, [100, 100])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (8, 8), (16, -6), (24, 8), (32, -6), (40, 8), (48, -6),
                                               (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (11, 12), (19, -9), (27, 12), (35, -9), (43, 12),
                                               (51, -9), (frames, 0)]))
    ears(m, "perk", frames, at=(14, 30))  # with the heart beating
    m.check_frames = [0, 8, 10, 12, 14, 16, 30, 55]
    m.face_span = (on, off)
    return m


def bored(fps=30, frames=90):
    """3 s (reference "bored"): flat half-closed lids, the eyes drift lazily
    from side to side, a flat "∩" mouth, the head leans and sinks, a long sigh
    in the shoulders, the lids sink slowly and lift at the end, a light-gray swirl turns beside the head."""
    m = Motion("bored", fps, frames)
    on, off = 10, 80
    m.opacity["lids"] = show(2, frames - 3, frames)
    # half-closed lids that keep sinking, slowly, almost shut (handed over to "heavy":
    # adding both would overshoot); at the end they lift back up
    sink, low, lift = 18, 72, 80
    m.morphs["lids"] = {"bored": Track([(0, 0), (on, 1), (sink, 1), (low, 0.3), (lift, 1), (frames, 0)],
                                       [EASE, LINEAR, (0.4, 0.0, 0.6, 1.0), EASE, EASE]),
                        "heavy": Track([(0, 0), (sink, 0), (low, 0.7), (lift, 0), (frames, 0)],
                                        [LINEAR, (0.4, 0.0, 0.6, 1.0), EASE, EASE])}
    m.bones["pupils"] = BoneMotion(translate=Track([(0, [0, 0]), (on, [-5, 2]), (38, [-5, 2]), (50, [4, 2]),
                                                    (off, [4, 2]), (frames, [0, 0])]))
    mouth(m, bored=hold(on, off, frames, 1, 0))
    brows(m, {"low": hold(on, off, frames, 0.7, 0)})
    m.bones["head"] = BoneMotion(rotate=hold(on, off, frames, 5, 0), translate=hold(on, off, frames, [0, 3], [0, 0]))
    # sigh: breathe in, then a long breath out
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (20, [100, 100]), (32, [100, 101.5]),
                                              (52, [100, 98.8]), (off, [100, 99.5]), (frames, [100, 100])]))
    m.bones["upperarm_L"] = BoneMotion(rotate=Track([(0, 0), (32, -1.5), (52, 1.5), (frames, 0)]))
    m.bones["upperarm_R"] = BoneMotion(rotate=Track([(0, 0), (32, 1.5), (52, -1.5), (frames, 0)]))
    m.opacity["swirl"] = fade(on, off, frames, fade_len=6)
    m.bones["swirl"] = BoneMotion(scale=pop(on, off, frames, overshoot=115),
                                  rotate=Track([(0, 0), (on, 0), (off + 4, -300), (off + 5, 0), (frames, 0)],
                                               [LINEAR] * 4))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 8, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 12, 0))
    ears(m, "droop", frames, at=(on, off), amount=8)
    m.check_frames = [0, 12, 30, 45, 61, 75]
    m.face_span = (on, off)
    return m


def dizzy(fps=30, frames=90):
    """3 s (reference "dizzy"): the pupils give way to spinning spirals, two
    stars circle the head top, the halo tips, the head and body wobble in
    circles, a lopsided open mouth."""
    m = Motion("dizzy", fps, frames)
    on, off, lap = 6, 84, 45  # frames per turn of the stars / wobble
    env = envelope(on, off)
    m.opacity["eye_pupil"] = Track([(0, 100), (on - 1, 100), (on, 0), (off, 0), (off + 1, 100), (frames, 100)],
                                   [LINEAR] * 5)
    for side in ("spiral_L", "spiral_R"):
        m.opacity[side] = show(on, off, frames)
        m.bones[side] = BoneMotion(rotate=Track([(0, 0), (on, 0), (off, 720), (off + 1, 0), (frames, 0)],
                                                [LINEAR] * 4))
    wave_at = lambda t, phase=0.0: math.sin(2 * math.pi * t / lap + phase)
    for name, phase in (("star_a", 0.0), ("star_b", math.pi)):
        m.opacity[name] = fade(on, off - 6, frames, fade_len=6)
        # an ellipse around the head top: big in front (bottom of the ellipse), small behind
        m.bones[name] = BoneMotion(
            translate=Track.sampled(lambda t, p=phase: [78 * math.cos(2 * math.pi * t / lap + p),
                                                        16 * math.sin(2 * math.pi * t / lap + p)], frames, 2),
            scale=Track.sampled(lambda t, p=phase: [100 + 25 * math.sin(2 * math.pi * t / lap + p)] * 2, frames, 2))
    m.bones["head"] = BoneMotion(
        rotate=Track.sampled(lambda t: 5 * env(t) * wave_at(t), frames, 2),
        translate=Track.sampled(lambda t: [2.5 * env(t) * wave_at(t, math.pi / 2),
                                           1.5 * env(t) * wave_at(t)], frames, 2))
    m.bones["headitem"] = BoneMotion(rotate=Track.sampled(lambda t: -10 * env(t) * wave_at(t, 1.0), frames, 2))
    m.bones["root"] = BoneMotion(rotate=Track.sampled(lambda t: 1.8 * env(t) * wave_at(t, 0.6), frames, 2))
    flutter = [(0, 0), (on, 1)] + [(t, 0.8 if i % 2 == 0 else 1) for i, t in enumerate(range(on + 8, off, 7))]
    mouth(m, wobble=Track(flutter + [(off, 1), (frames, 0)]))
    # dazed: the drawn lids lift all the way (round eyes, the spirals whole), worried brows
    # see-sawing with the wobble (quirk one way, then the other)
    # up by the time the spirals show (on), down only after they are gone (off)
    lids_open(m, hold(on, off, frames, 1, 0))
    brows(m, {"sad": Track.sampled(lambda t: 0.5 * env(t), frames, 2),
              "quirk": Track.sampled(lambda t: 0.5 * env(t) * wave_at(t, 1.0), frames, 2)})
    m.bones["tail0"] = BoneMotion(rotate=Track.sampled(lambda t: 8 * env(t) * wave_at(t, 2.0), frames, 2))
    m.bones["tail1"] = BoneMotion(rotate=Track.sampled(lambda t: 10 * env(t) * wave_at(t, 2.6), frames, 2))
    ears(m, "wobble", frames, at=(6, 84))
    m.check_frames = [0, 8, 20, 34, 50, 70, 88]
    m.face_span = (on, off)
    return m


def sulky(fps=30, frames=90):
    """3 s of sulking (reference: a heavy-lidded frown):
    heavy half-closed lids with the inner corners a little low, a small closed
    "∩" pout, the eyes cast down and shifting from side to side as if avoiding a
    look, the head tilts and sinks; at the end the eyes stay open and come back
    to stare at the middle of the screen for a moment, then a sigh with a puff
    of breath from the mouth, and back to rest, tail down."""
    m = Motion("sulky", fps, frames)
    on, off = 10, 78
    stare, sigh = 52, 64  # the gaze reaches the middle / the sigh starts
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"sulky": hold(on, off, frames, 1, 0)}  # heavy lids throughout, never shut
    # a grumpy knit, easing a little for the stare, then lower with the sigh
    brows(m, {"angry": Track([(0, 0), (on, 0.5), (48, 0.5), (stare, 0.3), (off, 0.3), (frames, 0)]),
              "low": Track([(0, 0), (on, 0.5), (sigh, 0.5), (sigh + 10, 0.9), (off, 0.8), (frames, 0)])})
    # eyes cast down, avoiding: the gaze shifts from one side to the other and back
    # (quick moves, short holds), then comes to the middle of the screen and stares
    left, right = [-5, 5], [5, 5]
    m.bones["pupils"] = BoneMotion(translate=Track(
        [(0, [0, 0]), (on, left), (20, left), (24, right), (30, right), (34, left), (40, left), (44, right),
         (48, right), (stare, [0, 0]), (frames, [0, 0])]))
    # a small closed pout (no teeth), pushed a little to the side
    m.opacity["teeth"] = fade_out(on - 6, off + 6, frames)
    mouth(m, frown=hold(on, off, frames, 0.85, 0))
    m.bones["mouth"] = BoneMotion(translate=hold(on, off, frames, [-3, 1], [0, 0]))
    # the head tilts and sinks; it straightens a little for the stare and sinks
    # further with the breath out
    m.bones["head"] = BoneMotion(
        rotate=Track([(0, 0), (on, 5), (48, 5), (stare, 3), (off, 3), (frames, 0)]),
        translate=Track([(0, [0, 0]), (on, [0, 3]), (sigh + 2, [0, 3]), (sigh + 10, [0, 5]), (off, [0, 4]),
                         (frames, [0, 0])]))
    # the sigh after the stare: breathe in, then out through the pout, a puff of
    # breath blowing out of the mouth, drifting down and fading
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (sigh - 4, [100, 100]), (sigh + 2, [100, 101.2]),
                                              (sigh + 12, [100, 98.8]), (frames, [100, 100])]))
    puff = sigh + 2
    m.opacity["sigh"] = Track([(0, 0), (puff, 0), (puff + 2, 100), (puff + 10, 90), (puff + 18, 0), (frames, 0)],
                              [LINEAR] * 5)
    m.bones["sigh"] = BoneMotion(
        scale=Track([(0, [30, 30]), (puff, [30, 30]), (puff + 6, [100, 100]), (puff + 18, [125, 125]),
                     (puff + 19, [30, 30]), (frames, [30, 30])], [LINEAR, (0.2, 0.6, 0.4, 1.0), EASE, LINEAR, LINEAR]),
        translate=Track([(0, [0, 0]), (puff, [0, 0]), (puff + 18, [-6, 18]), (puff + 19, [0, 0]), (frames, [0, 0])],
                        [LINEAR, (0.2, 0.6, 0.4, 1.0), LINEAR, LINEAR]))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 10, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 12, 0))
    ears(m, "droop", frames, at=(on, off), amount=12)
    m.check_frames = [0, 12, 26, 42, 56, 70, 85]
    m.face_span = (on, off)
    return m


def tease(fps=30, frames=60):
    """2 s of teasing (reference: smug half-lidded eyes, blushing): lazy
    half-closed lids, a sneer from the start (one corner of the mouth creeps
    up), back to the normal mouth at the end, pink flushed
    cheeks, the head tilts and bobs from side to side ("nyah nyah"), tail wags."""
    m = Motion("tease", fps, frames)
    on, off = 8, 50
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"bored": hold(on, off, frames, 0.85, 0)}
    # a smug cocked brow, up with the sneer
    brows(m, {"quirk": Track([(0, 0), (3, 0), (on + 10, 1), (off, 1), (off + 6, 0), (frames, 0)],
                             [LINEAR, (0.35, 0.0, 0.25, 1.0), EASE, EASE, LINEAR])})
    m.bones["pupils"] = BoneMotion(translate=hold(on, off, frames, [0, -2], [0, 0]))
    m.opacity["teeth"] = fade_out(on - 5, off + 5, frames)
    # a sneer from the start: one corner of the mouth creeps up slowly, is held,
    # and eases back to the normal mouth at the end
    mouth(m, smirk=Track([(0, 0), (3, 0), (on + 10, 1), (off, 1), (off + 6, 0), (frames, 0)],
                         [LINEAR, (0.35, 0.0, 0.25, 1.0), EASE, EASE, LINEAR]))
    m.opacity["flush"] = fade(on - 2, off, frames, fade_len=8, peak=70)
    m.bones["cheeks"] = BoneMotion(scale=hold(on, off, frames, [110, 110], [100, 100]))
    # "nyah nyah": the head tilts and bobs from side to side
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (on, 6), (18, -4), (28, 6), (38, -4), (off, 5),
                                               (frames, 0)]))
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (on, [100, 100]), (13, [100.5, 99]), (18, [100, 100.8]),
                                              (23, [100.5, 99]), (28, [100, 100.8]), (off, [100, 100]),
                                              (frames, [100, 100])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (8, 8), (16, -6), (24, 8), (32, -6), (40, 8), (48, -6),
                                               (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (11, 12), (19, -9), (27, 12), (35, -9), (43, 12),
                                               (51, -9), (frames, 0)]))
    m.check_frames = [0, 8, 12, 20, 30, 45, 55]
    m.face_span = (on, off)
    return m


SHINE_FADE = 4


def shine(m, on, off, frames, grow=None):
    """Shining eyes (cry's two twinkling white spots on the pupils), from `on` to `off`, fading in and out over
    SHINE_FADE frames (switched in a frame they blinked); the pupils grow by the "teary" target to `grow` (None:
    as they are)."""
    for part in ("eye_shine", "pupil_shine"):
        m.opacity[part] = Track([(0, 0), (on - SHINE_FADE, 0), (on, 100), (off, 100), (off + SHINE_FADE, 0),
                                 (frames, 0)], [LINEAR] * 5)
        m.morphs[part] = {"twinkle": twinkle(frames, on, off)}
    if grow:
        m.morphs.setdefault("eye_pupil", {})["teary"] = hold(on, off, frames, grow, 0)


def touched(fps=30, frames=90):
    """3 s of being moved: the eyes brim (cry's water rising in them, no tears running: that is sadness) and
    shine, the pupils grow moist, a small closed smile, the cheeks lift, the inner brows go up; a slow blink
    with a small nod, the head tilted a little, a soft breath."""
    m = Motion("touched", fps, frames)
    on, off = 10, 78
    brows(m, {"sad": hold(on, off, frames, 0.6, 0), "raise": hold(on, off, frames, 0.3, 0)})
    shine(m, on - 4, off, frames, grow=0.8)
    # the water rises into the bottom of the eyes, ripples slowly, and sinks away
    m.opacity["welling"] = show(1, frames - 1, frames)
    rise, sink = on + 8, off - 4
    steps = [(0, 0)] + [(t, (i + 1) % 4) for i, t in enumerate(range(rise + 8, sink, 8))]
    steps += [(steps[-1][0] + 8, 0), (frames, 0)]
    m.morphs["welling"] = {f"flow{k}": Track([(t, 1 if ph == k else 0) for t, ph in steps], [LINEAR] * (len(steps) - 1))
                           for k in (1, 2, 3)}
    m.morphs["welling"]["empty"] = Track([(0, 1), (on, 1), (rise, 0), (sink, 0), (sink + 10, 1), (frames, 1)])
    mouth(m, smile=hold(on, off, frames, 0.3, 0))
    made_teeth(m, frames)  # a small smile: no teeth
    m.bones["cheeks"] = BoneMotion(translate=hold(on, off, frames, [0, -2], [0, 0]),
                                   scale=hold(on, off, frames, [108, 108], [100, 100]))
    m.opacity["flush"] = fade(on, off, frames, fade_len=10, peak=50)
    # a slow blink with a small nod: overcome for a moment
    nod = 44
    blink(m, nod, frames, shut=4)
    m.bones["head"] = BoneMotion(rotate=hold(on, off, frames, 3, 0),
                                 translate=Track([(0, [0, 0]), (nod, [0, 0]), (nod + 5, [0, 3]), (nod + 14, [0, 0]),
                                                  (frames, [0, 0])]))
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (on, [100, 100]), (30, [100, 101.2]),
                                              (nod + 4, [100, 99.4]), (60, [100, 100.6]), (frames, [100, 100])]))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 6, 0))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (on, 8), (45, 3), (off, 8), (frames, 0)]))
    ears(m, "droop", frames, at=(on, off), amount=7)  # softened: a little down
    m.check_frames = [0, 10, 25, 46, 50, 60, 84]
    m.face_span = (on, off)
    return m


DOUBT_TURN = (-0.3, 0.2)  # head_turn: away, eyeing the screen sideways, then slowly the other way
DOUBT_LIDS = 0.45         # the "heavy" lids narrowing the eyes


def doubt(fps=30, frames=90):
    """3 s of doubt: the lids narrow, the head turns a little away while the eyes stay on the screen (a side
    glance), the lips pressed, one brow cocked; the head turns slowly the other way, blinking as it turns,
    and eyes the screen again from there."""
    m = Motion("doubt", fps, frames)
    on, off = 10, 78
    away, back = DOUBT_TURN
    wink = 48  # the blink, as the head turns over
    m.opacity["lids"] = show(2, frames - 3, frames)
    # narrowed, the pupils still showing (at 0.7 인상 1 looked asleep); let go for the blink, which comes down
    # from rest: on top of them the lids went past the eyes
    narrow = DOUBT_LIDS
    m.morphs["lids"] = {"heavy": Track([(0, 0), (on, narrow), (wink - 1, narrow), (wink + 2, 0), (wink + 7, 0),
                                        (wink + 11, narrow), (off, narrow), (frames, 0)])}
    lids_open(m, hold(on, off, frames, 0.5, 0))  # drawn lids (인상 2), half down at rest, first lift: else shut
    brows(m, {"quirk": hold(on, off, frames, 1, 0)})
    turn(m, Track([(0, 0), (4, 0), (16, away), (44, away), (58, back), (off, back), (frames - 2, 0), (frames, 0)]))
    # the pupils keep to the screen, against the turn: to the right while the head is turned left, and over
    m.bones["pupils"] = BoneMotion(translate=Track([(0, [0, 0]), (on, [4, 0]), (44, [4, 0]), (54, [-4, 0]),
                                                    (off, [-4, 0]), (frames, [0, 0])]))
    blink(m, wink, frames)
    m.opacity["teeth"] = fade_out(on - 6, off + 6, frames)
    mouth(m, press=hold(on, off, frames, 0.8, 0))
    m.bones["head"].rotate = Track([(0, 0), (on, -2), (44, -2), (58, 1.5), (off, 1.5), (frames, 0)])
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (on, 5), (44, 5), (58, -4), (off, -4), (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (on, 8), (44, 8), (58, -6), (off, -6), (frames, 0)]))
    ears(m, "tilt", frames, at=(on, off))
    m.check_frames = [0, 10, 30, 48, 52, 66, 84]
    m.face_span = (on, off)
    return m


UNAMUSED_TURN = -0.2  # head_turn: a little away, held (no turning back and forth: that read as doubt)
UNAMUSED_LOOK = 3     # px the pupils go against the turn: the eyes held steady on the one talking
UNAMUSED_BUBBLE = (18, 72)  # the thought bubble swells in / is gone
UNAMUSED_DOTS = (26, 32, 38)  # each dot of the "..." comes


def unamused(fps=30, frames=90):
    """3 s of "unbelievable" (😑): one after another, not all at once: the eyes settle on the screen, the lids come
    down slowly half way with a straight edge (drawn arched lids, 인상 2 and 4, straighten: "flat"), the brows go
    low and the lips into a straight line, and the head follows late, a little away and tilted, while the eyes stay
    still on the one talking (a steady stare, not a side glance going back and forth: that is doubt's). One slow
    blink, then a breath in and out: the body sinks and the head drops a little with it. Over the head a white
    thought bubble swells in and "..." comes out dot by dot, gone with the breath out."""
    m = Motion("unamused", fps, frames)
    on, off = 6, 80  # the face starts / is back from
    settle = 18      # the lids and the head are all the way there
    wink = 44        # the slow blink, once the "..." is out, before the sigh
    m.opacity["lids"] = show(2, frames - 3, frames)
    # slowly down; let go for the blink, which comes down from rest (on top of them the lids went past the eyes)
    m.morphs["lids"] = {"flat": Track([(0, 0), (on, 0), (settle, 1), (wink - 1, 1), (wink + 2, 0), (wink + 9, 0),
                                       (wink + 14, 1), (off - 8, 1), (off + 4, 0), (frames, 0)])}
    blink(m, wink, frames, shut=3)
    brows(m, {"low": Track([(0, 0), (on + 2, 0), (settle - 2, 0.8), (off - 6, 0.8), (off + 2, 0), (frames, 0)])})
    m.opacity["teeth"] = fade_out(on, off + 4, frames)
    mouth(m, flat=Track([(0, 0), (on + 2, 0), (on + 10, 1), (off - 6, 1), (off + 2, 0), (frames, 0)]))
    # the eyes first: they hold on the screen as the head turns away under them
    look = Track([(0, [0, 0]), (on, [0, 0]), (settle + 4, [UNAMUSED_LOOK, 0]), (off - 4, [UNAMUSED_LOOK, 0]),
                  (off + 6, [0, 0]), (frames, [0, 0])])
    m.bones["pupils"] = BoneMotion(translate=look)
    turn(m, Track([(0, 0), (on + 4, 0), (settle + 6, UNAMUSED_TURN), (off - 4, UNAMUSED_TURN), (off + 6, 0),
                   (frames, 0)]))
    m.bones["head"].rotate = Track([(0, 0), (on + 4, 0), (settle + 6, -2), (off - 4, -2), (off + 6, 0), (frames, 0)])
    # a breath in, then out: the body sinks a little (as bored's sigh, smaller) and the head drops with it
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (48, [100, 100]), (56, [100, 101.2]),
                                              (70, [100, 99.2]), (off, [100, 99.6]), (frames, [100, 100])]))
    pitch(m, Track([(0, 0), (56, 0), (70, 0.35), (off, 0.2), (frames, 0)]))
    # a thought bubble swells in over the head (softly: a solid shape popping past full size flickers), "..." comes
    # dot by dot, and it all shrinks away as the breath goes out
    bubble, gone = UNAMUSED_BUBBLE
    swell = lambda at, grow: Track([(0, [20, 20]), (at, [20, 20]), (at + grow, [100, 100]), (gone - 4, [100, 100]),
                                    (gone, [20, 20]), (frames, [20, 20])], [LINEAR, EASE, LINEAR, EASE, LINEAR])
    m.opacity["thought"] = show(bubble, gone, frames)
    m.bones["thought"] = BoneMotion(scale=swell(bubble, 6))
    for i, at in enumerate(UNAMUSED_DOTS, 1):
        m.opacity[f"thought_dot{i}"] = show(at, gone, frames)
        m.bones[f"thought_dot{i}"] = BoneMotion(scale=swell(at, 3))
    m.bones["tail0"] = BoneMotion(rotate=hold(settle, off, frames, 5, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(settle, off, frames, 8, 0))
    ears(m, "droop", frames, at=(on, off), amount=6)  # flat, unimpressed
    m.check_frames = [0, 6, 12, 18, 22, 28, 34, 40, 46, 56, 70, 84]
    m.face_span = (on, off)
    return m


DISGUST_TURN = -0.35  # head_turn: away from the thing, held
DISGUST_GAG = 16      # "웩": the frame the tongue is all the way out and the body heaves


def disgust(fps=30, frames=60):
    """2 s of "우웩" (🤢): the head draws back, chin up, and turns away, the lids squeeze half shut with a straight
    edge, the brows low, the lips pressed; then "웩": the body heaves forward, the mouth opens a little and the
    tongue comes all the way out, and goes back in (held out it read as a face stuck that way); a shudder. The
    scared face's shade drains the upper face meanwhile (as the user asked: 무서움 그림자), the ears laid back."""
    m = Motion("disgust", fps, frames)
    on, off = 6, 46
    gag, back = DISGUST_GAG, DISGUST_GAG + 14  # the tongue out by gag, back in by back + 5
    m.opacity["fear_shade"] = fade(on, off, frames, fade_len=6)
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"flat": Track([(0, 0), (on, 0), (on + 6, 0.8), (off, 0.8), (off + 8, 0), (frames, 0)])}
    brows(m, {"low": hold(on + 6, off, frames, 0.8, 0), "angry": hold(on + 6, off, frames, 0.3, 0)})
    m.opacity["teeth"] = fade_out(on, off + 4, frames)
    # one after another: the mouth opens, then the tongue comes out; both held still; the tongue goes back in, then
    # the mouth shuts
    pressed = Track([(0, 0), (on, 0), (on + 6, 1), (gag - 7, 1), (gag - 3, 0), (back + 8, 0), (back + 12, 1), (off, 1),
                     (off + 6, 0), (frames, 0)])
    opened = Track([(0, 0), (gag - 7, 0), (gag - 3, 0.35), (back + 5, 0.35), (back + 9, 0), (frames, 0)])
    mouth(m, flat=pressed, open=opened)
    # the tongue has a track of its own ("out"), so it follows the mouth no more: it takes the mouth's shapes as
    # face_channels gives them, all but what the tongue out takes
    out = Track([(0, 0), (gag - 3, 0), (gag + 1, 1), (back, 1), (back + 5, 0), (frames, 0)])
    m.morphs["tongue"] = {"out": out, **{name: Track.sampled(lambda f, t=t: float(t.value(f)) * (1 - float(out.value(f))),
                                                             frames, TAIL_SAMPLE_STEP)
                                         for name, t in m.morphs["mouth"].items()}}
    # drawn back and away from it, the chin up; at "웩" the head bows a little with the heave and comes back
    turn(m, Track([(0, 0), (on, 0), (on + 8, DISGUST_TURN), (off, DISGUST_TURN), (off + 8, 0), (frames, 0)]))
    pitch(m, Track([(0, 0), (on, 0), (on + 6, -0.4), (gag - 4, -0.4), (gag + 2, 0.25), (gag + 10, -0.2), (off, -0.2),
                    (off + 8, 0), (frames, 0)]))
    m.bones["head"].rotate = Track([(0, 0), (on, 0), (on + 8, -3), (off, -3), (off + 8, 0), (frames, 0)])
    # the heave: the body squashes down and forward once, then a shudder
    shudder = [(back + 2 + 2 * i, [a, 0]) for i, a in enumerate((1.2, -1.2, 0.9, -0.9, 0.5, -0.5))]
    keys = [(0, [0, 0]), (back, [0, 0])] + shudder + [(back + 14, [0, 0]), (frames, [0, 0])]
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (gag - 4, [100, 100]), (gag, [101, 97.5]),
                                              (gag + 6, [100, 100.5]), (gag + 10, [100, 100]), (frames, [100, 100])]),
                                 translate=Track(keys, [LINEAR] * (len(keys) - 1)))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 14, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 12, 0))
    ears(m, "pin", frames, at=(on, off))  # laid back from it, stiff
    m.check_frames = [0, 6, 12, 16, 24, 32, 40, 52]
    m.face_span = (on, off)
    return m


def curious(fps=30, frames=60):
    """2 s of "what's that?": the brows go up and the eyes open a little wider on the one talking, the head tilts
    and leans in a little toward them, the mouth a small "o", a "?" pops up over the head (as the think's), the ears
    tilt. The eyes first, the head a few frames after."""
    m = Motion("curious", fps, frames)
    on, off = 6, 48
    brows(m, {"raise": Track([(0, 0), (2, 0), (on + 2, 0.7), (off, 0.6), (off + 6, 0), (frames, 0)])})
    lids_open(m, hold(on, off, frames, 0.5, 0))  # drawn lids lift: the eyes open wider
    m.bones["eyes"] = BoneMotion(scale=Track([(0, [100, 100]), (2, [100, 100]), (on + 2, [104, 106]),
                                              (off, [104, 106]), (off + 6, [100, 100]), (frames, [100, 100])]))
    m.opacity["teeth"] = fade_out(on - 2, off + 4, frames)
    mouth(m, o=Track([(0, 0), (on, 0), (on + 6, 0.3), (off - 4, 0.3), (off + 2, 0), (frames, 0)]))
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (on, 0), (on + 8, 7), (off - 2, 6), (off + 6, 0), (frames, 0)]))
    turn(m, Track([(0, 0), (on, 0), (on + 8, 0.15), (off - 2, 0.15), (off + 6, 0), (frames, 0)]))
    m.bones["root"] = BoneMotion(scale=hold(on + 6, off, frames, [100.8, 100.8], [100, 100]))  # leaning in
    m.opacity["question"] = show(on + 4, off + 3, frames)
    m.bones["question"] = BoneMotion(scale=pop(on + 4, off, frames),
                                     rotate=Track([(0, 0), (on + 12, 0), (30, -6), (42, 4), (off, 0), (frames, 0)]))
    blink(m, 36, frames)
    ears(m, "tilt", frames, at=(on, off))
    m.check_frames = [0, 6, 12, 24, 36, 50]
    m.face_span = (on, off)
    return m


AWKWARD_LOOK = (-5, 1)  # px the eyes slide aside (and a little down): not meeting the one talking


def awkward(fps=30, frames=60):
    """2 s of "ahaha..." (😅): a stiff little smile, one corner higher, the eyes slide aside and come back, the
    inner brows up, the head ducks a little and tilts, the big sweat drop of sorry swells on the side of the head
    and slides down. The eyes go first, the drop after, one blink as the eyes come back."""
    m = Motion("awkward", fps, frames)
    on, off = 6, 50
    brows(m, {"sad": Track([(0, 0), (2, 0), (on + 4, 0.6), (off, 0.6), (off + 6, 0), (frames, 0)])})
    m.bones["pupils"] = BoneMotion(translate=Track([(0, [0, 0]), (on, [0, 0]), (on + 6, list(AWKWARD_LOOK)),
                                                    (32, list(AWKWARD_LOOK)), (38, [0, 0]), (frames, [0, 0])]))
    blink(m, 34, frames)
    m.opacity["teeth"] = fade_out(on - 2, off + 4, frames)
    mouth(m, e=Track([(0, 0), (on, 0), (on + 6, 0.35), (off, 0.35), (off + 6, 0), (frames, 0)]),
          smirk=Track([(0, 0), (on, 0), (on + 6, 0.5), (off, 0.5), (off + 6, 0), (frames, 0)]))
    made_teeth(m, frames)
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (on + 2, 0), (on + 10, -4), (off, -4), (off + 6, 0),
                                               (frames, 0)]))
    pitch(m, Track([(0, 0), (on + 2, 0), (on + 10, 0.4), (off, 0.4), (off + 6, 0), (frames, 0)]))
    m.opacity["sorry_drop"] = show(12, 52, frames)
    m.bones["sorry_drop"] = BoneMotion(
        scale=Track([(0, [20, 20]), (12, [20, 20]), (20, [100, 100]), (48, [100, 100]), (52, [20, 20]),
                     (frames, [20, 20])], [LINEAR, (0.2, 0.6, 0.4, 1.0), EASE, EASE, LINEAR]),
        translate=Track([(0, [0, 0]), (18, [0, 0]), (48, [0, 8]), (53, [0, 8]), (54, [0, 0]), (frames, [0, 0])],
                        [LINEAR, EASE, LINEAR, LINEAR, LINEAR]))
    breathe(m)  # held still, the blink flickered to the 점검
    m.check_frames = [0, 6, 14, 24, 36, 52]
    m.face_span = (on, off)
    return m


def relief(fps=30, frames=90):
    """3 s of "phew": a breath in, then the eyes close softly as it goes out through the lips in a puff (the
    sulky's), the body sinks and the head drops a little, the brows ease (inner ends up a little); the eyes open
    to a soft closed smile."""
    m = Motion("relief", fps, frames)
    on, off = 8, 80
    inhale, exhale = 20, 30  # the breath is all in / goes out from
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (on, [100, 100]), (inhale, [100, 101.4]),
                                              (exhale, [100, 101.4]), (exhale + 16, [100, 98.6]), (off, [100, 99.4]),
                                              (frames, [100, 100])]))
    pitch(m, Track([(0, 0), (inhale, -0.3), (exhale, -0.3), (exhale + 16, 0.5), (off - 10, 0.3), (frames, 0)]))
    blink(m, exhale + 2, frames, shut=14)  # the eyes shut softly through the breath out
    brows(m, {"sad": Track([(0, 0), (inhale, 0), (exhale + 6, 0.45), (off - 6, 0.3), (off + 4, 0), (frames, 0)])})
    m.opacity["teeth"] = fade_out(exhale - 6, off + 4, frames)
    mouth(m, o=Track([(0, 0), (exhale - 2, 0), (exhale + 2, 0.3), (exhale + 14, 0.2), (exhale + 20, 0),
                      (frames, 0)]),
          smile=Track([(0, 0), (exhale + 16, 0), (exhale + 26, 0.25), (off, 0.25), (off + 6, 0), (frames, 0)]))
    made_teeth(m, frames)
    puff = exhale + 2
    m.opacity["sigh"] = Track([(0, 0), (puff, 0), (puff + 2, 100), (puff + 10, 90), (puff + 18, 0), (frames, 0)],
                              [LINEAR] * 5)
    m.bones["sigh"] = BoneMotion(
        scale=Track([(0, [30, 30]), (puff, [30, 30]), (puff + 6, [100, 100]), (puff + 18, [125, 125]),
                     (puff + 19, [30, 30]), (frames, [30, 30])], [LINEAR, (0.2, 0.6, 0.4, 1.0), EASE, LINEAR, LINEAR]),
        translate=Track([(0, [0, 0]), (puff, [0, 0]), (puff + 18, [-6, 18]), (puff + 19, [0, 0]), (frames, [0, 0])],
                        [LINEAR, (0.2, 0.6, 0.4, 1.0), LINEAR, LINEAR]))
    ears(m, "droop", frames, at=(exhale, off), amount=7)  # let go with the breath
    m.check_frames = [0, 20, 30, 36, 46, 60, 84]
    m.face_span = (on, off)
    return m


def twinkles(fps=30, frames=60):
    """Three twinkles by the head (auto_rig: twinkle_a-c), one after another: each swells in (softly: a solid shape
    popping past full size flickers), twinkles twice (a quick shrink and back, a small turn), and goes. Only the marks
    move: no emotion's motion, the 리깅 tab's 반짝반짝 plays it (rig_pose.MARK_CLIPS)."""
    m = Motion("twinkles", fps, frames)
    for i, pid in enumerate(("twinkle_a", "twinkle_b", "twinkle_c")):
        on, off = 4 + 6 * i, 50 - 3 * i  # the first in, the last out (the 리깅 tab plays the first one's span)
        m.opacity[pid] = show(on, off + 4, frames)
        blinks = [(on + 12 + 14 * k + 5 * i, t) for k in range(2) for t in (0, 3, 7)]
        scale = [(0, [20, 20]), (on, [20, 20]), (on + 6, [100, 100])]
        rot = [(0, 0), (on + 6, 0)]
        for t0, dt in blinks:
            if t0 + dt < off:
                scale.append((t0 + dt, [100, 100] if dt != 3 else [62, 62]))
                rot.append((t0 + dt, 0 if dt != 3 else 12))
        scale += [(off, [100, 100]), (off + 4, [20, 20]), (frames, [20, 20])]
        rot += [(off, 0), (frames, 0)]
        m.bones[pid] = BoneMotion(scale=Track(scale, [LINEAR, (0.2, 0.6, 0.4, 1.0)] + [EASE] * (len(scale) - 3)),
                                  rotate=Track(rot))
    m.face_span = (4, 56)
    return m


REALIZE_AT = 8  # the frame it dawns: the head snaps up, the bulb lights


def realize(fps=30, frames=60):
    """2 s of "aha!": the head snaps up a little and the eyes open wide with the brows up, the mouth a small "o"
    that turns into a smile, a light bulb lights over the head (its rays flashing twice), a small nod as it sinks in,
    the ears perk."""
    m = Motion("realize", fps, frames)
    at = REALIZE_AT
    on, off = at, 48
    brows(m, {"raise": Track([(0, 0), (at - 2, 0), (at + 2, 0.8), (off, 0.6), (off + 6, 0), (frames, 0)])})
    lids_open(m, hold(at + 2, off, frames, 0.8, 0))
    m.bones["eyes"] = BoneMotion(scale=Track([(0, [100, 100]), (at - 2, [100, 100]), (at + 2, [108, 112]),
                                              (at + 10, [104, 106]), (off, [104, 106]), (off + 6, [100, 100]),
                                              (frames, [100, 100])]))
    m.opacity["teeth"] = fade_out(at - 4, off + 4, frames)
    mouth(m, o=Track([(0, 0), (at - 2, 0), (at + 2, 0.5), (at + 12, 0.4), (at + 18, 0), (frames, 0)]),
          smile=Track([(0, 0), (at + 12, 0), (at + 20, 0.5), (off, 0.5), (off + 6, 0), (frames, 0)]))
    made_teeth(m, frames)
    # up as it dawns, then a small nod as it sinks in
    pitch(m, Track([(0, 0), (at - 2, 0), (at + 3, -0.5), (at + 14, -0.3), (at + 20, 0.4), (at + 28, 0),
                    (frames, 0)]))
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (at - 2, [100, 100]), (at + 3, [99.5, 101.5]),
                                              (at + 10, [100, 100]), (frames, [100, 100])]))
    # the bulb swells in (softly: a solid shape popping past full size flickers), its rays flash twice
    m.opacity["bulb"] = show(at, off + 4, frames)
    m.bones["bulb"] = BoneMotion(scale=Track([(0, [20, 20]), (at, [20, 20]), (at + 5, [100, 100]), (off, [100, 100]),
                                              (off + 4, [20, 20]), (frames, [20, 20])],
                                             [LINEAR, (0.2, 0.6, 0.4, 1.0), EASE, EASE, LINEAR]))
    m.opacity["bulb_rays"] = show(at + 4, off, frames)
    m.bones["bulb_rays"] = BoneMotion(scale=Track([(0, [60, 60]), (at + 4, [60, 60]), (at + 8, [115, 115]),
                                                   (at + 12, [95, 95]), (at + 16, [115, 115]), (at + 20, [100, 100]),
                                                   (off, [100, 100]), (frames, [60, 60])]))
    blink(m, 38, frames)
    breathe(m)  # held still, the blink flickered to the 점검
    ears(m, "perk", frames, at=(at + 2,))
    m.check_frames = [0, 6, 10, 14, 20, 30, 50]
    m.face_span = (on, off)
    return m


NOD_PITCH = (1.5, 0.7)  # pitch at the bottom of the big nod and the small one (1, 0.5 was too faint)
NOD_LOOK_UP = 2.0       # px the pupils go up at a full bow: the eyes stay on the one answered


def nod(fps=30, frames=60):
    """2 s of yes: two nods, a big one and a small one; the head bows (pitch: the face goes down in its outline,
    the ears up), not just moves down (that read as the head sliding); the eyes close softly as it goes down the
    first time and look up a little to stay on the screen on the second, a small closed smile, the body bowing a
    little with the head."""
    m = Motion("nod", fps, frames)
    on, off = 6, 44
    first, second = 12, 28  # the head at the bottom of each nod
    big, small = NOD_PITCH
    bow = Track([(0, 0), (on, 0), (first, big), (first + 8, 0), (second, small), (second + 7, 0), (frames, 0)])
    pitch(m, bow)  # straight down, facing front (a turn of the head with it read as tilting to one side)
    m.bones["pupils"] = BoneMotion(translate=Track([(t, [0, -NOD_LOOK_UP * v]) for t, v in bow.keys], bow.eases))
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (on, [100, 100]), (first, [100.5, 99]),
                                              (first + 8, [100, 100]), (second, [100.3, 99.5]), (second + 7, [100, 100]),
                                              (frames, [100, 100])]))
    blink(m, first - 4, frames, shut=5)  # shut as the head reaches the bottom, open as it comes up
    mouth(m, smile=hold(on, off, frames, 0.3, 0))
    made_teeth(m, frames)
    brows(m, {"raise": hold(on, off, frames, 0.3, 0)})
    m.bones["cheeks"] = BoneMotion(translate=hold(on, off, frames, [0, -2], [0, 0]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (first, 6), (second, -4), (off, 0), (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (first + 3, 9), (second + 3, -6), (off, 0), (frames, 0)]))
    m.check_frames = [0, 8, 12, 20, 28, 40, 55]
    m.face_span = (on, off)
    return m


SHAKE_TURN = (-0.6, 0.6, -0.45, 0.25)  # head_turn at each swing of a head shake, dying out
SHAKE_TIP = 3.0  # degrees the head tips toward the side it swings to, at a full turn


def shake(fps=30, frames=60):
    """2 s of no: the head shakes from side to side (turn), each swing smaller, the eyes held on the screen
    against it, a pout, the brows a little low, a blink on the first swing."""
    m = Motion("shake", fps, frames)
    on, off = 4, 44
    swings = [(10 + 7 * i, v) for i, v in enumerate(SHAKE_TURN)]
    done = swings[-1][0] + 7
    turn(m, Track([(0, 0), (on, 0)] + swings + [(done, 0), (frames, 0)]))
    # the head tips a little with each swing, as a shaken head does
    m.bones["head"].rotate = Track([(0, 0), (on, 0)] + [(t, SHAKE_TIP * v) for t, v in swings] + [(done, 0), (frames, 0)])
    # the pupils against the swing (the eyes stay on the one asked)
    m.bones["pupils"] = BoneMotion(translate=Track([(0, [0, 0]), (on, [0, 0])] + [(t, [-2.5 * v, 0]) for t, v in swings]
                                                   + [(done, [0, 0]), (frames, [0, 0])]))
    blink(m, 7, frames)
    m.opacity["teeth"] = fade_out(on - 2, off + 6, frames)
    mouth(m, bored=hold(on + 4, off, frames, 0.8, 0))
    brows(m, {"low": hold(on, off, frames, 0.5, 0)})
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (on, 0)] + [(t, 10 * v) for t, v in swings] +
                                               [(done, 0), (frames, 0)]))
    m.check_frames = [0, 10, 17, 24, 31, 40, 55]
    m.face_span = (on, off)
    return m


# frames each heartbeat (두-근) starts, one every 20 frames (every 12 was too quick). Its own rhythm, apart from the
# eyes' shine twinkling every 8 frames (twinkle): none of its swells falls on one of the shine's
BEATS = (7, 27)
BEAT_GLOW = (40, 100)    # % opacity of the chest's glow between beats and at a beat's peak
BEAT_SIZE = (90, 118, 110)  # % size of the glow between beats, at the 두 and at the 근
BEAT_LEN = 19  # frames a beat takes, the 두 at 4, the 근 at 12, easing back after (16 was quick)


def heartbeats(m, on, off, frames):
    """두근: the soft glow on the chest (generated.heartbeat_part) fades in by `on` and beats at BEATS as a heart
    does, a strong swell (두) and a lesser one right after (근), easing back between; gone by `off` + 4."""
    rest, peak = BEAT_GLOW
    base, lub, dub = BEAT_SIZE
    alpha, size = [(0, 0), (on, rest)], [(0, [base, base]), (on, [base, base])]
    for t in BEATS:
        alpha += [(t, rest), (t + 4, peak), (t + 8, 70), (t + 12, 90), (t + BEAT_LEN, rest)]
        size += [(t, [base, base]), (t + 4, [lub, lub]), (t + 8, [100, 100]), (t + 12, [dub, dub]),
                 (t + BEAT_LEN, [base, base])]
    alpha += [(off, rest)] if alpha[-1][0] < off else []  # (the last beat may end right at off)
    alpha += [(off + 4, 0), (frames, 0)]
    size += [(frames, [base, base])]
    m.opacity["heartbeat"] = Track(alpha, [LINEAR] + [EASE] * (len(alpha) - 3) + [LINEAR])
    m.bones["heartbeat"] = BoneMotion(scale=Track(size))


def expect(fps=30, frames=60):
    """2 s of looking forward to it: the eyes open wide and shine, the pupils grow, the brows go up, a closed
    smile; the body leans in (grows toward the screen) and keeps still, a soft pink glow on the chest beating as
    a heart does (heartbeats)."""
    m = Motion("expect", fps, frames)
    on, off = 6, 46
    m.bones["eyes"] = BoneMotion(scale=hold(on, off, frames, [106, 108], [100, 100]))
    lids_open(m, hold(on, off, frames, 0.8, 0))
    m.morphs["eye_pupil"] = {"big": hold(on, off, frames, 0.5, 0)}
    shine(m, on, off, frames)
    brows(m, {"raise": hold(on, off, frames, 0.8, 0)})
    mouth(m, smile=hold(on, off, frames, 0.35, 0))
    made_teeth(m, frames)
    m.bones["cheeks"] = BoneMotion(translate=hold(on, off, frames, [0, -3], [0, 0]),
                                   scale=hold(on, off, frames, [108, 108], [100, 100]))
    # leaning in, still: bobbing up on the toes read as the body trembling
    m.bones["root"] = BoneMotion(scale=hold(on + 2, off, frames, [101.5, 101.5], [100, 100]))
    m.bones["head"] = BoneMotion(rotate=hold(on, off, frames, -3, 0))
    heartbeats(m, on, off, frames)  # 두근: the heart beating on the chest
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (10, 8), (17, -6), (23, 8), (29, -6), (35, 8), (off, 0),
                                               (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (13, 12), (20, -9), (26, 12), (32, -9), (38, 12), (off, 0),
                                               (frames, 0)]))
    ears(m, "perk", frames, at=tuple(t + 4 for t in BEATS))  # with the heart's two big swells
    m.check_frames = [0, 6, 11, 19, 31, 40, 52]
    m.face_span = (on, off)
    return m


SORRY_PITCH = 1.6  # bowed, the eyes looking up from under it must still show


THANKS_ARM = (0, 140)  # degrees the screen-right upper arm swings in and the forearm folds: the hand on the chest.
# The upper arm stays (as the think's): swung in 20 it came over a sleeveless top's body, whose edge showed cut in a
# step between the arm's pieces where the skin copy starts (30% down the upper arm); folding the forearm further
# (150, 155) to cover it looked stiff and flickered on other outfits
THANKS_HEART = (16, 44)  # the heart over the hand: pops up as the hand lands, gone
CHEST_HEART = "thanks_heart_chest"  # the same heart where the heart beats (a special item's: no hand on the chest)
THANKS_PITCH = 2.4


def thanks(fps=30, frames=90):
    """3 s of thank you: the free (screen-right) hand comes to the chest (drawn in front of the body: the arm's
    copies, as the think's), a heart pops up over the hand as it lands (topmost, then shrinks away), and the head
    bows (pitch) with the eyes shut at the bottom, coming up with a warm closed smile; the hand goes back down."""
    m = Motion("thanks", fps, frames)
    on, off = 8, 76
    up, fold = THANKS_ARM
    land, leave, arm_back = 14, 60, frames - 12  # the hand on the chest, leaving it, the arm at rest again
    m.bones["upperarm_R"] = BoneMotion(rotate=Track([(0, 0), (3, 0), (land, up), (leave, up), (arm_back, 0),
                                                     (frames, 0)]))
    m.bones["forearm_R"] = BoneMotion(rotate=Track([(0, 0), (land - 2, fold), (leave, fold), (arm_back - 2, 0),
                                                    (frames, 0)]))
    m.opacity[ARM_FRONT_TRACK] = show(1, frames - 1, frames)
    # the outline gone and the rest-only edge back as the arm comes back (at the think's end, THINK_LINE before
    # it is still): on the motion's last frames instead, the still arm kept its outline 10 frames and then a
    # tiered dress's hem popped over it (a jump at frame 86)
    m.opacity[ARM_FRONT_LINE_TRACK] = show(THINK_LINE, arm_back - THINK_LINE, frames)
    m.opacity[ARM_FRONT_EDGE_TRACK] = Track([(0, 0), (1, 100), (THINK_LINE - 1, 100), (THINK_LINE, 0),
                                             (arm_back - THINK_LINE, 0), (arm_back - THINK_LINE + 1, 100),
                                             (frames - 1, 100), (frames, 0)], [LINEAR] * 7)
    shown, gone = THANKS_HEART
    m.opacity["thanks_heart"] = show(shown, gone, frames)
    m.bones["thanks_heart"] = BoneMotion(scale=pop(shown, gone - 4, frames, overshoot=130),
                                         translate=Track([(0, [0, 0]), (shown, [0, 0]), (gone - 4, [0, -8]),
                                                          (gone + 1, [0, -8]), (gone + 2, [0, 0]), (frames, [0, 0])],
                                                         [LINEAR, EASE, LINEAR, LINEAR, LINEAR]))
    # the heart where the heart beats (auto_rig: thanks_heart_chest), shown with the hand's but at no size: a
    # special item, with no hand on its chest, shows this one instead (motion_types.heart_on_chest: the types move
    # bones only, the items' layers are made with this motion)
    m.opacity[CHEST_HEART] = m.opacity["thanks_heart"]
    m.bones[CHEST_HEART] = BoneMotion(scale=Track([(0, [0, 0]), (frames, [0, 0])], [LINEAR]))
    down, held, back = 24, 34, 50  # the head at the bottom, starting up, back
    pitch(m, Track([(0, 0), (16, 0), (down, THANKS_PITCH), (held, THANKS_PITCH), (back, 0), (frames, 0)]))
    blink(m, down - 4, frames, shut=held - down)
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (16, [100, 100]), (down, [100.5, 98.8]),
                                              (held, [100.5, 98.8]), (back, [100, 100]), (frames, [100, 100])]))
    mouth(m, smile=hold(on, off, frames, 0.35, 0))
    made_teeth(m, frames)
    brows(m, {"raise": hold(on, off, frames, 0.3, 0)})
    m.bones["cheeks"] = BoneMotion(translate=hold(on, off, frames, [0, -2], [0, 0]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (down, 6), (held, 6), (back, 0), (frames, 0)]))
    ears(m, "perk", frames, at=(shown, back))  # glad: as the heart pops and as the head comes up
    m.check_frames = [0, 8, 14, 18, 24, 34, 44, 60, 76, 88]
    m.face_span = (on, off)
    return m


# sorry: where the eyes go while the head stays bowed (frame, pupils px): down, then up at the one wronged and
# away again, twice, a quick glance aside, and up to stay (watching how it is taken)
SORRY_EYES = ((0, (0, 0)), (8, (0, 3)), (16, (0, 3)), (20, (1, -3.5)), (32, (1, -3.5)), (36, (-4, 2)), (46, (-4, 2)),
              (50, (0, -3.5)), (60, (0, -3.5)), (63, (3.5, 2)), (67, (0, -3.5)), (76, (0, -3.5)), (86, (0, 0)),
              (90, (0, 0)))
SORRY_DROP = (18, 74, 10)  # the big sweat drop: shows, gone, px it slides down meanwhile


def sorry(fps=30, frames=90):
    """3 s of sorry: the head bows and stays down, but the eyes do not close: worried brows, the lids drooping a
    little, the eyes look up from under them at the one wronged and away again (눈치), twice, a quick glance
    aside, then up to stay; a big sweat drop swells on the side of the head and slides slowly down; the body
    shrinks a little, the lips pressed. The first version closed the eyes through a deep bow: too long shut."""
    m = Motion("sorry", fps, frames)
    on, off = 8, 76
    pitch(m, Track([(0, 0), (4, 0), (16, SORRY_PITCH), (off - 4, SORRY_PITCH), (off + 8, 0), (frames, 0)]))
    m.bones["pupils"] = BoneMotion(translate=Track([(t, list(p)) for t, p in SORRY_EYES]))
    # drooping a little (the eyes must show looking up from under them), let go for the blink as they glance away
    # (as the glance starts: at 40 it fell on the top of the breath, the body still, a flicker to the 점검)
    wink = 33
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"sad": Track([(0, 0), (on, 0.3), (wink - 1, 0.3), (wink + 2, 0), (wink + 7, 0),
                                      (wink + 11, 0.3), (off, 0.3), (frames, 0)])}
    blink(m, wink, frames)
    brows(m, {"sad": hold(on, off, frames, 1, 0)})
    m.opacity["teeth"] = fade_out(on - 6, off + 6, frames)
    mouth(m, press=hold(on, off, frames, 0.6, 0))
    m.bones["root"] = BoneMotion(scale=hold(on + 4, off, frames, [99, 98.5], [100, 100]))  # shrinking a little
    breathe(m)
    show_at, gone, slide = SORRY_DROP
    m.opacity["sorry_drop"] = show(show_at, gone, frames)
    # it swells in softly (a pop past full size, a solid blob, flashed for two frames: the 점검 took it for a flicker)
    m.bones["sorry_drop"] = BoneMotion(
        scale=Track([(0, [20, 20]), (show_at, [20, 20]), (show_at + 8, [100, 100]), (gone - 4, [100, 100]),
                     (gone, [20, 20]), (frames, [20, 20])], [LINEAR, (0.2, 0.6, 0.4, 1.0), EASE, EASE, LINEAR]),
        translate=Track([(0, [0, 0]), (show_at + 6, [0, 0]), (gone - 4, [0, slide]), (gone + 1, [0, slide]),
                         (gone + 2, [0, 0]), (frames, [0, 0])], [LINEAR, EASE, LINEAR, LINEAR, LINEAR]))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 10, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 12, 0))
    ears(m, "droop", frames, at=(on, off), amount=10)
    m.check_frames = [0, 12, 20, 30, 38, 44, 52, 64, 72, 84]
    m.face_span = (on, off)
    return m


LISTEN_NODS = ((16, 0.5), (44, 0.35), (86, 0.45))  # (frame at the bottom, pitch): small nods, unevenly spaced
LISTEN_HUH = (56, 82)  # a "hm?" between them: the head tilting and turning a little, the brows up


def listen(fps=30, frames=120):
    """4 s of listening (while the other types): the eyes on the one talking, small nods now and then, unevenly
    spaced (pitch), a "hm?" between them (the head tilts and turns a little, the brows lift), leaning in a little,
    a faint smile, two blinks. Rest to rest: it plays again and again while the other is typing."""
    m = Motion("listen", fps, frames)
    on, off = 4, 112
    keys = [(0, 0)]
    for t, v in LISTEN_NODS:
        keys += [(t - 6, 0), (t, v), (t + 8, 0)]
    pitch(m, Track(keys + [(frames, 0)]))
    a, b = LISTEN_HUH
    turn(m, Track([(0, 0), (a, 0), (a + 6, 0.15), (b - 8, 0.15), (b, 0), (frames, 0)]))
    m.bones["head"].rotate = Track([(0, 0), (a, 0), (a + 6, 4), (b - 8, 4), (b, 0), (frames, 0)])
    brows(m, {"raise": Track([(0, 0), (a, 0), (a + 4, 0.45), (b - 8, 0.45), (b - 2, 0), (frames, 0)])})
    blink(m, [30, 100], frames)
    mouth(m, smile=hold(on + 6, off, frames, 0.15, 0))
    made_teeth(m, frames)
    m.bones["root"] = BoneMotion(scale=hold(on + 6, off, frames, [100.8, 100.8], [100, 100]))  # leaning in
    breathe(m)  # one slow breath: still otherwise, it looked frozen
    m.check_frames = [0, 16, 44, 62, 74, 86, 100, 116]
    m.face_span = (on, off)
    return m


# pondering while an answer is made: where the eyes wander (frame, pupils px), up and to the sides, slowly
PONDER_EYES = ((0, (0, 0)), (10, (3, -3.5)), (30, (3.5, -3)), (40, (-2, -4)), (60, (-3, -3.5)), (70, (1, -4)),
               (90, (2.5, -3)), (106, (0, 0)), (120, (0, 0)))
PONDER_HEAD = 0.5  # share of the look the head follows (look_around's LOOK_HEAD times this)


def ponder(fps=30, frames=120):
    """4 s of thinking without the hand (while an answer is made, in place of a loading sign): the eyes wander
    slowly up and to the sides, the head following a moment later and part of the way, tilted a little; the
    mouth drawn to one side, one brow cocked; a blink as the eyes cross over. Rest to rest: it plays again and
    again until the answer comes."""
    m = Motion("ponder", fps, frames)
    on, off = 8, 104
    m.bones["pupils"] = BoneMotion(translate=Track([(t, list(p)) for t, p in PONDER_EYES]))
    look = [(min(frames, t + LOOK_LAG), (p[0] / LOOK_GAZE[0], p[1] / LOOK_GAZE[1])) for t, p in PONDER_EYES]
    look = [(0, (0.0, 0.0))] + [(t, v) for t, v in look if 0 < t < frames] + [(frames, (0.0, 0.0))]
    turn(m, Track([(t, LOOK_HEAD[0] * PONDER_HEAD * x) for t, (x, y) in look]))
    pitch(m, Track([(t, LOOK_HEAD[1] * PONDER_HEAD * y) for t, (x, y) in look]))
    m.bones["head"].rotate = hold(on, off, frames, 3, 0)
    lids_open(m, hold(on, off, frames, 0.4, 0))  # drawn lids lift so the eyes can look up
    blink(m, 34, frames)  # as the eyes cross from one side to the other
    brows(m, {"quirk": hold(on, off, frames, 0.6, 0)})
    m.opacity["teeth"] = fade_out(on - 6, off + 6, frames)
    mouth(m, frown=hold(on, off, frames, 0.25, 0))
    m.bones["mouth"] = BoneMotion(translate=hold(on, off, frames, [4, 0], [0, 0]))
    ears(m, "tilt", frames, at=(on, off))
    m.check_frames = [0, 10, 30, 40, 60, 70, 90, 110]
    m.face_span = (on, off)
    return m


LOOK_GAZE = (5.0, 4.0)  # px the pupils go at full gaze (face_channels.GAZE)
# glancing around (look_around): (frame, where the eyes go, how much of the way the head follows: 0 = a glance
# of the eyes alone). Not round the compass in turn (that read as one way only), but as someone looks about: a
# look, a big swing the other way, a small correction, a peek back with the eyes alone, back, up, home
GLANCES = ((8, (-0.85, -0.1), 0.6), (28, (0.75, -0.55), 1.0), (48, (0.85, 0.25), 0.9), (60, (-0.6, 0.55), 0.0),
           (68, (0.7, 0.1), 0.9), (82, (0.05, -0.85), 0.8), (98, (0.0, 0.0), 1.0))
GLANCE_EYES = 6         # frames the eyes take: off fast, settling softly, a little past the mark and back
GLANCE_OVER = 0.08      # share of the way the eyes overshoot
GLANCE_HEAD = (10, 8)   # frames the head takes: this, plus this much per unit of the way
GLANCE_DRIFT = 0.06     # the eyes drift this much while a look is held (still eyes looked like a photo)
GLANCE_BLINK = 0.7      # the head swinging this far (head_turn, head_pitch) blinks on the way: the big swings only
SNAP = (0.2, 0.0, 0.2, 1.0)  # off fast, a soft landing


def look_around(fps=30, frames=120):
    """4 s of glancing around (두리번): the eyes dart to a spot and settle, drifting a little while there; the
    head follows them a moment later (LOOK_LAG) and part of the way (LOOK_HEAD times each glance's share; a
    peek with the eyes alone leaves it), slower the further it goes, turning and bowing together on the
    diagonals; a blink as it swings far. Back to the front at the end."""
    m = Motion("look_around", fps, frames)
    eyes, eye_eases = [(0, (0.0, 0.0))], []
    head, head_eases = [(0, (0.0, 0.0))], []
    blinks = []
    for i, (t, (x, y), share) in enumerate(GLANCES):
        was = eyes[-1][1]
        past = tuple(w + (1 + GLANCE_OVER) * (v - w) for w, v in zip(was, (x, y)))
        eyes += [(t, was), (t + GLANCE_EYES - 2, past), (t + GLANCE_EYES, (x, y))]
        eye_eases += [EASE, SNAP, EASE]
        nxt = GLANCES[i + 1][0] if i + 1 < len(GLANCES) else frames
        if (x, y) != (0.0, 0.0) and nxt - t > GLANCE_EYES + 6:  # a little drift while it is held
            mid = (t + GLANCE_EYES + nxt) // 2
            eyes.append((mid, (x + GLANCE_DRIFT * (1 if i % 2 else -1), y + GLANCE_DRIFT / 2)))
            eye_eases.append(EASE)
        if share:
            to = (LOOK_HEAD[0] * x * share, LOOK_HEAD[1] * y * share)
            far = math.dist(to, head[-1][1])
            start = max(t + LOOK_LAG - 1, head[-1][0])
            head += [(start, head[-1][1]), (start + GLANCE_HEAD[0] + round(GLANCE_HEAD[1] * far), to)]
            head_eases += [EASE, EASE]
            if far >= GLANCE_BLINK:
                blinks.append(start + 2)
    blink(m, blinks, frames)
    eyes.append((frames, (0.0, 0.0)))
    head.append((frames, (0.0, 0.0)))
    eye_eases.append(EASE)
    head_eases.append(EASE)
    m.bones["pupils"] = BoneMotion(translate=Track([(t, [LOOK_GAZE[0] * x, LOOK_GAZE[1] * y]) for t, (x, y) in eyes],
                                                   eye_eases))
    turn(m, Track([(t, x) for t, (x, y) in head], head_eases))
    pitch(m, Track([(t, y) for t, (x, y) in head], head_eases))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (28, -5), (48, 5), (82, -3), (frames, 0)]))
    m.check_frames = [0] + [t + GLANCE_EYES + 4 for t, _, _ in GLANCES]
    m.face_span = (GLANCES[0][0], GLANCES[-1][0] + GLANCE_EYES)
    return m


CONFETTI_BURST = 8  # the frame the confetti bursts out, with the arms flying up


def confetti(m, burst, frames, gone=76):
    """The confetti parts (generated.confetti_parts) burst out one after another from `burst`, each kicked up
    and out a little, then flutter down (swaying, spinning, flipping over), faster or slower by piece, and
    shrink away from `gone` (all gone before the end: the last frame is the rest picture). They pop in and out
    whole, never half see-through: rlottie lets the whole picture show through a bit for each see-through layer,
    and 32 fading pieces dimmed the face. At the ends of the motion a piece is at rest (in place, full size)."""
    for i in range(CONFETTI_COUNT):
        pid = f"confetti{i:02d}"
        start, end = burst + (5 * i) % 9, gone + i % 6
        side = 1 if confetti_layout(i)[0] > 0.5 else -1
        kick, speed = (6 + 2 * (i % 4)) * side, 5.0 + 0.7 * ((3 * i) % 5)
        sway, period, flip = 7 + 1.5 * (i % 4), 22 + 3 * (i % 5), 9 + (2 * i) % 7
        spin = (4 + i % 5) * (1 if i % 2 else -1)
        # shown through end + 5 (shrunk to nothing by then); the tracks hold on one more frame so that the
        # step back to rest (the sampled keys: every 2 frames) comes while it is hidden
        shown = lambda f, start=start, end=end: start <= f <= end + 6

        def at(f, i=i, start=start, kick=kick, speed=speed, sway=sway, period=period, shown=shown):
            if not shown(f):
                return [0.0, 0.0]
            tau = f - start
            out = 1 - (1 - min(1.0, tau / 5)) ** 2        # the kick eases out
            late = max(0.0, tau - 3)
            fall = speed * (late * late / 12 if late < 6 else late - 3)  # picks up speed, then drifts down evenly
            drift = sway * math.sin(2 * math.pi * tau / period + 1.3 * i) * min(1.0, tau / 10)
            return [kick * out + drift, -14 * out + fall]

        def size(f, start=start, end=end, flip=flip, shown=shown):  # pops out, flips over and over (narrow
            # edge-on), shrinks away; small while waiting to pop out (at rest at frame 0)
            if not shown(f):
                return [20.0, 20.0] if 0 < f < start else [100.0, 100.0]
            grown = min(100.0, 20 + 80 * (f - start) / 3) * max(0.0, 1 - max(0, f - end) / 5)
            return [grown * (0.3 + 0.7 * abs(math.cos(math.pi * (f - start) / flip))), grown]

        m.opacity[pid] = Track([(0, 0), (start - 1, 0), (start, 100), (end + 5, 100), (end + 6, 0), (frames, 0)],
                               [LINEAR] * 5)
        m.bones[pid] = BoneMotion(
            translate=Track.sampled(at, frames, 2),
            rotate=Track.sampled(lambda f, start=start, spin=spin, shown=shown: spin * (f - start) if shown(f) else 0.0,
                                 frames, 2),
            scale=Track.sampled(size, frames, 2))


CELEBRATE_ARMS = (50, -140)  # degrees each forearm comes up (screen left, right): the left about as far as
# angry, the right as high as the wave


def celebrate(fps=30, frames=90):
    """3 s of celebrating (reference: a kid cheering under falling confetti): two bouncy hops with both forearms
    thrown up at the elbows (the right one high and shaking in a hooray, the left pumping), confetti bursting out
    over the head and fluttering down all around, then happy bounces on the knees; the face grins with "^ ^" eyes,
    raised cheeks and pink flushed cheeks.

    The upper arms move only a little (4 degrees out) and the feet stay on the ground on the knee bounces, as in
    the hop (bent knees shorten the legs, so the body sinks by as much)."""
    m = Motion("celebrate", fps, frames)
    on, off = 8, 76
    crouch, up, top, land, top2, land2, settle = 5, 9, 14, 20, 25, 30, 35
    dips, down = (40, 50, 60), 84  # knee bounces; the arms are down by `down`
    snap, drop, rise = (0.2, 0.0, 0.2, 1.0), (0.5, 0.0, 1.0, 1.0), (0.2, 0.6, 0.4, 1.0)
    bend = HOP_CROUCH / 2  # a half knee bend (thigh 97 %, shin 96 %) sinks the body this much
    move = [(0, [0, 0]), (crouch, [0, HOP_CROUCH]), (up, [0, -4]), (top, [0, -18]), (land, [0, bend]),
            (top2, [0, -10]), (land2, [0, bend]), (settle, [0, 0])]
    squash = [(0, [100, 100]), (crouch, [102, 97]), (up, [97, 104]), (top, [100, 100]), (land, [104, 95]),
              (top2, [99, 102]), (land2, [103, 96]), (settle, [100, 100])]
    thigh = [(0, [100, 100]), (crouch, LEGS_BENT[0]), (up, [100, 100]), (land, [100, 97]), (top2, [100, 100]),
             (land2, [100, 97]), (settle, [100, 100])]
    shin = [(0, [100, 100]), (crouch, LEGS_BENT[1]), (up, [100, 100]), (land, [100, 96]), (top2, [100, 100]),
            (land2, [100, 96]), (settle, [100, 100])]
    for t in dips:
        move += [(t, [0, bend]), (t + 5, [0, 0])]
        squash += [(t, [101, 98.5]), (t + 5, [100, 100.5])]
        thigh += [(t, [100, 97]), (t + 5, [100, 100])]
        shin += [(t, [100, 96]), (t + 5, [100, 100])]
    move.append((frames, [0, 0]))
    squash.append((frames, [100, 100]))
    m.bones["root"] = BoneMotion(
        translate=Track(move, [EASE, snap, rise, drop, rise, drop] + [EASE] * (len(move) - 7)),
        scale=Track(squash))
    for side, out in (("L", 1), ("R", -1)):
        m.bones[f"thigh_{side}"] = BoneMotion(
            rotate=Track([(0, 0), (up, out * 3), (top, out * 7), (land, 0), (top2, out * 5), (land2, 0), (frames, 0)]),
            scale=Track(thigh + [(frames, [100, 100])]))
        m.bones[f"shin_{side}"] = BoneMotion(  # the feet tuck in, in the air
            rotate=Track([(0, 0), (up, 0), (top, -out * 4), (land, 0), (top2, -out * 3), (land2, 0), (frames, 0)]),
            scale=Track(shin + [(frames, [100, 100])]))
        # the upper arms open a little (well under the think's 8 degrees)
        m.bones[f"upperarm_{side}"] = BoneMotion(rotate=Track([(0, 0), (crouch, 0), (up + 2, out * 4), (off, out * 4),
                                                               (down, 0), (frames, 0)]))
    # the arms: thrown up at the elbows as the body springs, the right hand shaking in a hooray, the left
    # pumping with the knee bounces
    left, right = CELEBRATE_ARMS
    shake = [(t, right + (10 if i % 2 == 0 else -8)) for i, t in enumerate(range(up + 8, off - 4, 5))]
    m.bones["forearm_R"] = BoneMotion(rotate=Track([(0, 0), (crouch, 0), (up + 2, right)] + shake
                                                   + [(off, right), (down, 0), (frames, 0)],
                                                   [EASE, snap] + [EASE] * (len(shake) + 3)))
    pump = sorted([(t, left - 8) for t in dips] + [(t + 5, left) for t in dips])
    m.bones["forearm_L"] = BoneMotion(rotate=Track([(0, 0), (crouch, 0), (up + 2, left), (land, left - 6),
                                                    (settle, left)] + pump + [(off, left), (down, 0), (frames, 0)],
                                                   [EASE, snap] + [EASE] * (len(pump) + 5)))
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (crouch, 0), (top, -3), (land, 2), (top2, -2), (land2, 2),
                                               (settle, 0), (45, 3), (55, -3), (65, 2), (off, 0), (frames, 0)]))
    m.bones["headitem"] = BoneMotion(translate=Track([(0, [0, 0]), (top, [0, -4]), (land + 2, [0, 2]),
                                                      (top2, [0, -3]), (land2 + 2, [0, 1]), (settle, [0, 0]),
                                                      (frames, [0, 0])]))
    # the face: a grin with "^ ^" eyes, the cheeks up and flushed pink
    mouth(m, smile=hold(on, off, frames, 1, 0))
    arc_eyes(m, crouch, on, off, frames)
    brows(m, {"raise": hold(on, off, frames, 0.8, 0)})
    m.bones["cheeks"] = BoneMotion(translate=hold(on, off, frames, [0, -4], [0, 0]),
                                   scale=hold(on, off, frames, [112, 112], [100, 100]))
    m.opacity["flush"] = fade(on - 2, off, frames, fade_len=8)
    confetti(m, CONFETTI_BURST, frames)
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (10, 9), (18, -7), (26, 9), (34, -7), (42, 9), (50, -7),
                                               (58, 9), (66, -6), (74, 5), (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (13, 13), (21, -10), (29, 12), (37, -10), (45, 12),
                                               (53, -10), (61, 12), (69, -8), (77, 6), (frames, 0)]))
    ears(m, "perk", frames, at=(9, 25))  # with the two take-offs
    m.check_frames = [0, 5, 10, 14, 20, 30, 45, 60, 78, 86]
    m.face_span = (on, off)
    return m


HELD_R, HELD_LR = "held_R", "held_LR"  # auto_rig.held_items: what the hands hold, away while they move
HELD_L = "held_L"  # auto_rig.left_held_items: what the screen-left hand alone holds, away while that arm moves
HELD_ALL = "held_all"  # auto_rig.held_whole: a box carried in both arms, away while an arm or a leg moves
HELD_FADE = 4        # frames the held item takes to go (as the arm starts) and come back (as it settles)
HELD_GESTURE = 10.0  # degrees an arm bone must turn for the motion to be a gesture of the hands (the idle sway,
                     # 2.5, is not: the held items stayed)
HELD_STILL = 0.5     # degrees from rest a gesturing arm bone has left it (the item starts to go)


def _moving(m, sides, limbs=("upperarm", "forearm")):
    """(first frame a gesturing arm bone of `sides` has left rest, the frame it is back after the last) or None.
    limbs: the bones looked at (the legs' too for HELD_ALL)."""
    tracks = [m.bones[f"{bone}_{side}"].rotate for side in sides for bone in limbs
              if m.bones.get(f"{bone}_{side}") and m.bones[f"{bone}_{side}"].rotate is not None]
    gesturing = [t for t in tracks if max(abs(float(t.value(f))) for f in range(m.frames + 1)) > HELD_GESTURE]
    frames = [f for f in range(m.frames + 1) if any(abs(float(t.value(f))) > HELD_STILL for t in gesturing)]
    return (frames[0], min(frames[-1] + 1, m.frames)) if frames else None


def with_held(m):
    """The motion with the held items' tracks: an item held in the screen-right hand (a bat, a hugged doll: HELD_R)
    or in both (a barbell: HELD_LR) goes while those arms move and is back when they are at rest, fading over
    HELD_FADE frames (it rode the hand across the face to the chin, or tore apart between the hands); one held in
    the screen-left hand alone (a wand, a balloon: HELD_L) while the left arm moves. Every motion has them, so a
    new motion follows the rule by itself."""
    for track, sides in ((HELD_R, "R"), (HELD_LR, "LR"), (HELD_L, "L"), (HELD_ALL, "LR")):
        span = _moving(m, sides, ("upperarm", "forearm", "thigh", "shin") if track == HELD_ALL else ("upperarm", "forearm"))
        if span is None:
            continue
        a, b = span
        gone, back = min(a + HELD_FADE, (a + b) // 2), max(b - HELD_FADE, (a + b) // 2)
        keys = [(0, 100), (a, 100), (gone, 0), (back, 0), (b, 100), (m.frames, 100)]
        clean = []
        for t, v in keys:
            if clean and clean[-1][0] >= t:
                clean[-1] = (clean[-1][0], v) if clean[-1][0] == t else clean[-1]
                continue
            clean.append((t, v))
        m.opacity[track] = Track(clean, [LINEAR] * (len(clean) - 1))
    return m


def _held(make):
    def made(*args, **kwargs):  # (within the joints' rules first: joint_rules.conform)
        return with_held(joint_rules.conform(make(*args, **kwargs)))
    made.__name__, made.__doc__ = make.__name__, make.__doc__
    return made


ALL = [_held(make) for make in (idle, wave, talk, smile, hop, angry, cry, tired, nervous, scared, surprised, think,
                                wink, shy, love, bored, dizzy, sulky, tease, celebrate, touched, doubt, unamused, disgust, curious, awkward, relief, realize, nod,
                                shake,
                                expect, look_around, sorry, listen, ponder, thanks, sway)]  # every motion build.py exports
for _make in ALL:  # (motions.think() and the like carry the held items' tracks too)
    globals()[_make.__name__] = _make
