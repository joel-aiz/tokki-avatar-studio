"""The 리깅 tab: a pose put together by hand (the face's channels, feelings mixed in, where the eyes look, comic marks
and eye effects, the arms and the legs, a gesture of the body) as one motion the studio plays on the avatar.

It is played from the resting face into the pose and back (the motions' rule: rest at both ends, docs/emotion-
motion-guide.md 2), or held still while a control is being dragged. Everything it shows comes from the parts and the
motions there are: the face through face_channels (as the acting), the marks and the eye effects as their emotion
motions play them (clips, as the acting's marks), the gestures as their motions move the body.
"""
import math

import numpy as np

import acting
import face_channels
import joint_rules
import motions as motion_defs
from rig_model import Track

IN, OUT, HOLD = 8, 8, 44   # frames into the pose, out of it, and held between (a play: 2 s at the least)
FACE_BONES = {"pupils", "eyes", "mouth", "cheeks", "eye_arcs", "expr_brows", "expr_ridge"}  # a gesture leaves them to
# the pose: its body moves, the face stays as it is set

# gestures of the body (their motions, for the bones they move but the face's)
GESTURES = {"hop": "깡충", "celebrate": "축하", "nod": "끄덕", "shake": "도리도리", "look_around": "두리번",
            "wave": "손 흔들기", "sway": "살랑살랑"}
# 살랑살랑 (motions.sway): the body swaying from side to side, stepping lightly, for any avatar (the 몸짓 tab). An
# avatar whose arms do not move (a special item, an animal suit) waves that way too: its 손 흔들기 is the sway
ARMLESS_GESTURE = {"wave": "sway"}
GESTURE_SIZE = (0.5, 1.5)  # how much of its motion a gesture moves (1: as the motion)
# the 리깅 tab's 모션: one of the avatar's motions played whole (its face too), its body's turns and moves sized (모션 크기,
# GESTURE_SIZE): the skeleton's bones only, the marks, the effects, the graphics and the face as the motion has them
SIZED_BONES = ("root", "head", "upperarm_L", "forearm_L", "upperarm_R", "forearm_R", "thigh_L", "shin_L", "thigh_R",
               "shin_R")
MOTION_NAME_MAX = 80
# comic marks: acting.MARK_CLIPS (the motion and the parts each plays as), and a few more the motions have
MARK_CLIPS = {**{k: v for k, v in acting.MARK_CLIPS.items() if k != "gloom"},  # (the fear lines: an effect here)
              "heartbeat": ("expect", ("heartbeat",)),
              "stars": ("dizzy", ("star_a", "star_b")),
              "wink_star": ("wink", ("wink_star",)),
              "twinkle": ("twinkles", ("twinkle_a", "twinkle_b", "twinkle_c"))}
MARK_LABELS = {"exclaim": "!", "question": "?", "anger": "빠직", "zzz": "zZ", "swirl": "소용돌이", "thought": "말풍선 …",
               "bulb": "전구", "sorry_drop": "큰 땀방울", "sweat": "관자놀이 땀", "sigh": "입김", "heartbeat": "가슴 두근",
               "stars": "도는 별", "wink_star": "윙크 별",
               "twinkle": "반짝반짝"}
# eye and face effects: (motion, parts it shows, parts whose shapes it morphs, parts it hides meanwhile)
EFFECTS = {"heart_eyes": ("love", ("heart_eyes", "heart_echo1", "heart_echo2"), ("heart_eyes",), ("eye_pupil",)),
           "spiral_eyes": ("dizzy", ("spiral_L", "spiral_R"), (), ("eye_pupil",)),
           "welling": ("touched", ("welling",), ("welling",), ()),
           "tears": ("cry", ("tear_l1", "tear_l2", "tear_r1", "tear_r2"), ("tear_l1", "tear_l2", "tear_r1", "tear_r2"), ()),
           "dark_circles": ("tired", ("dark_circles",), (), ()),
           "fear_shade": ("scared", ("fear_shade",), (), ()),
           "fear_lines": ("scared", ("gloom",), (), ()),
           "drool": ("tired", ("drool",), ("drool",), ())}
# an effect is held through the pose, its motion's fullest stretch looping (the water up in the eyes, the shade down,
# the hearts beating): the ones over the face fade in and out with the pose; the ones that take the pupils' place
# swap with them as the pose is half in and half out (a swap while it was held flickered to the 점검). Tears run
# over the whole of their motion's face span (a drop is shown only a moment)
SWAPS = {"heart_eyes", "spiral_eyes", "tears"}
# effects that stand in one place: one of a set at a time (the hearts and the spirals both take the pupils' place;
# the tears run below the eyes and go with either)
EFFECT_EXCLUSIVE = (("heart_eyes", "spiral_eyes"),)
EFFECT_LABELS = {"heart_eyes": "하트 눈", "spiral_eyes": "나선 눈", "welling": "눈물 고임", "tears": "눈물 흘림",
                 "dark_circles": "다크서클", "fear_shade": "무서움 그림자", "fear_lines": "무서움 선", "drool": "침"}

# the arms and the legs: the joints and their ranges are joint_rules' (the shoulders stay put: a pose turns the elbows,
# the hips and the knees). "arms": {side: [0, forearm]} (the upper arm's place kept, always 0: older requests sent
# it), "legs": {side: [thigh, shin]}. An elbow folded in brings the arm in front of the body (its copies drawn over
# it: auto_rig.arm_front_copies)
FORE = joint_rules.ELBOW
FRONT_LINE_FROM = joint_rules.FRONT_LINE_FROM


def _num(v, lo, hi):
    return max(lo, min(hi, float(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def clean(body):
    """The request of POST /api/rig, cleaned; ValueError when it is not one."""
    if not isinstance(body, dict):
        raise ValueError("body must be an object")
    face = body.get("face") or {}
    if not isinstance(face, dict):
        raise ValueError("face: {channel: value}")
    out = {"face": {}, "feel": {}, "marks": [], "effects": [], "arms": {"L": [0.0, 0.0], "R": [0.0, 0.0]},
           "legs": {"L": [0.0, 0.0], "R": [0.0, 0.0]},
           "heart": bool(body.get("heart")), "gesture": None, "mode": "hold" if body.get("mode") == "hold" else "play",
           "gesture_size": _num(body.get("gesture_size", 1.0), *GESTURE_SIZE),
           "look": None}
    for k, v in face.items():
        ch = face_channels.BY_NAME.get(k)
        if ch is None:
            raise ValueError(f"unknown channel: {k}")
        out["face"][k] = _num(v, ch.lo, ch.hi)
    import expressions
    for k, v in (body.get("feel") or {}).items():
        if k not in expressions.EXPRESSIONS:
            raise ValueError(f"unknown feeling: {k}")
        out["feel"][k] = _num(v, 0.0, 1.0)
    for key, known in (("marks", MARK_CLIPS), ("effects", EFFECTS)):
        got = body.get(key) or []
        if not isinstance(got, list) or any(m not in known for m in got):
            raise ValueError(f"{key}: some of {', '.join(known)}")
        out[key] = list(dict.fromkeys(got))
    for group in EFFECT_EXCLUSIVE:
        if sum(e in out["effects"] for e in group) > 1:
            raise ValueError(f"effects: only one of {', '.join(group)}")
    arms = body.get("arms") or {}
    for side in ("L", "R"):
        _, fore = (list(arms.get(side) or []) + [0, 0])[:2]
        out["arms"][side] = [0.0, joint_rules.clean_arm(side, fore)]  # (the shoulder stays put)
    legs, limits = body.get("legs") or {}, body.get("leg_limits") if isinstance(body.get("leg_limits"), dict) else None
    for side in ("L", "R"):
        thigh, shin = (list(legs.get(side) or []) + [0, 0])[:2]
        out["legs"][side] = list(joint_rules.clean_leg(side, thigh, shin, limits))
    if body.get("gesture") is not None:
        if body["gesture"] not in GESTURES:
            raise ValueError(f"gesture: one of {', '.join(GESTURES)}")
        out["gesture"] = body["gesture"]
    name = body.get("motion")
    if name is not None and (not isinstance(name, str) or not 0 < len(name) <= MOTION_NAME_MAX):
        raise ValueError("motion: a motion's name")
    out["motion"] = name
    out["motion_size"] = _num(body.get("motion_size", 1.0), *GESTURE_SIZE) if name else 1.0
    look = body.get("look")
    if isinstance(look, dict):
        out["look"] = {"x": _num(look.get("x"), -1, 1), "y": _num(look.get("y"), -1, 1),
                       "head": _num(look.get("head", 0), 0, 1)}
    return out


def _clip(motion_name, parts):
    """(motion, first frame, last frame) its first part shows over."""
    m = motion_defs.__dict__[motion_name]()
    shown = [f for f in range(m.frames + 1) if float(m.opacity[parts[0]].value(f)) > 0]
    return m, max(0, shown[0] - 1), min(m.frames, shown[-1] + 1)


def _weight(frames, mode):
    """The pose's weight at each frame: in over IN, held, out over OUT (eased); a held pose all 1."""
    if mode == "hold":
        return [1.0] * (frames + 1)
    ease = lambda t: t * t * (3 - 2 * t)  # noqa: E731
    return [ease(min(1.0, f / IN, (frames - f) / OUT)) if 0 < f < frames else 0.0 for f in range(frames + 1)]


def _hand(arm, up, fore):
    """Where the screen-right hand is with its upper arm turned `up` and its forearm `fore` degrees (auto_rig)."""
    from auto_rig import _turned
    elbow = _turned(arm["elbow"], arm["shoulder"], up)
    return _turned(_turned(arm["hand"], arm["elbow"], fore), arm["shoulder"], up), elbow


def heart_reach(arm):
    """How far past the hand's middle the heart's middle is, along the forearm (generated.thanks_heart_part)."""
    from generated import THANKS_HEART_PAST, THANKS_HEART_SIZE
    return float(arm["radius"]) * (1 + THANKS_HEART_PAST * THANKS_HEART_SIZE)


HEART_RAISED = 90.0  # degrees the forearm raises (-fore) by which the heart is where a raised hand holds it
HEART_HELD = -110.0  # the forearm of 한 손 들기: a raised hand holds the heart where this one does, from the hand (the
# wave's upright forearm put it along the forearm and up again, far over the hand)


def heart_at(arm, up, fore):
    """Where the hand's heart is with the arm at these angles, the way the forearm points: just past the fingertips,
    as the thanks draws it on the chest (a hand down holds it below); as the forearm raises, its middle comes onto the
    fingertips and up by half its size (heart_lift), as 한 손 들기 holds it (HEART_HELD), where it stays from the hand
    at any raised angle (the wave), all there by HEART_RAISED."""
    hand, elbow = _hand(arm, up, fore)
    toward = (hand - elbow) / np.linalg.norm(hand - elbow)
    t = min(1.0, max(0.0, -fore / HEART_RAISED))
    past = hand + toward * heart_reach(arm)
    return past + t * (hand + heart_held(arm) - past)


def heart_held(arm):
    """Where a raised hand holds the heart, from the hand's middle: as 한 손 들기 (HEART_HELD) on the fingertips (one hand
    radius along the forearm) and up by half its size."""
    hand, elbow = _hand(arm, 0.0, HEART_HELD)
    toward = (hand - elbow) / np.linalg.norm(hand - elbow)
    return toward * float(arm["radius"]) - [0.0, heart_lift(arm)]


def heart_lift(arm):
    """How far up the heart goes on a raised hand: half its size (it is about 2 * THANKS_HEART_SIZE hand radii tall)."""
    from generated import THANKS_HEART_SIZE
    return THANKS_HEART_SIZE * float(arm["radius"])


def pose_motion(req, arm_geometry=None, motion_type="human"):
    """The Motion of a cleaned request. arm_geometry: the rig's geometry["arms"]["R"] (the hand's heart follows the
    hand; without it the heart stays where the thanks lays the hand). motion_type: the avatar's (motion_types): one
    whose arms do not move waves with its body (ARMLESS_GESTURE)."""
    clips = {}  # name -> (motion, f0, f1, parts, morph parts, hidden parts, bones too)
    for name in req["marks"]:
        motion_name, parts = MARK_CLIPS[name]
        m, f0, f1 = _clip(motion_name, parts)
        clips[name] = [m, f0, f1, parts, (), (), "mark"]
    for name in req["effects"]:
        motion_name, parts, morphed, hidden = EFFECTS[name]
        m = motion_defs.__dict__[motion_name]()
        a, b = _fullest(m, name, parts, morphed)
        clips[name] = [m, a, b, parts, morphed, hidden, "effect", name]
    gesture = None
    if req["gesture"]:
        armed = motion_type in ("human", "legfix")  # (legfix: the legs stay still, the arms move)
        name = req["gesture"] if armed else ARMLESS_GESTURE.get(req["gesture"], req["gesture"])
        gesture = motion_defs.__dict__[name]()
    size = req.get("gesture_size", 1.0)
    if req["mode"] == "hold":
        frames = 1
    else:
        longest = max([c[2] - c[1] for c in clips.values() if c[6] == "mark"] + [0])
        frames = max(IN + HOLD + OUT, IN + longest + OUT, gesture.frames if gesture else 0)
    w = _weight(frames, req["mode"])

    # the frame of a clip's motion at frame f: a mark plays once from the pose in; an effect loops its fullest stretch;
    # a held pose shows the middle of either
    def at(c, f):
        if req["mode"] == "hold":
            return (c[1] + c[2]) // 2
        if c[6] == "mark":
            return max(c[1], min(c[2], c[1] + f - (IN - 1)))
        return c[1] + (f % (c[2] - c[1] + 1))

    def strength(c, wf):  # how much of an effect shows at a pose weight
        if c[6] == "mark":
            return 1.0
        return (1.0 if wf >= 0.5 else 0.0) if c[7] in SWAPS else wf

    face = dict(req["face"])
    if req["look"]:
        look = face_channels.look_at(req["look"]["x"], req["look"]["y"], req["look"]["head"])
        for k, v in look.items():
            face[k] = face.get(k, 0.0) + v
    feel = {face_channels.EXPR + k: v for k, v in req["feel"].items() if v}
    poses = [{**{k: v * wf for k, v in face.items()}, **{k: v * wf for k, v in feel.items()}} for wf in w]

    (up_l, fore_l), (up_r, fore_r) = req["arms"]["L"], req["arms"]["R"]
    legs = req.get("legs") or {"L": [0.0, 0.0], "R": [0.0, 0.0]}
    # the heart is drawn past the fingertips as the thanks lays the hand on the chest (auto_rig): moved to where it is
    # past them now (heart_at)
    laid = heart_at(arm_geometry, *motion_defs.THANKS_ARM) if req["heart"] and arm_geometry is not None else None
    bodies = []
    for f, wf in enumerate(w):
        body, shown, hidden = {}, {}, {}
        # the arms (upper arm L turns clockwise to go out, R the other way: motions.breath_arms)
        for bone, deg in (("upperarm_L", up_l), ("upperarm_R", -up_r), ("forearm_L", fore_l), ("forearm_R", fore_r)):
            if deg:
                body[bone] = ((0.0, 0.0), deg * wf, (100.0, 100.0))
        for side in ("L", "R"):  # the legs (thigh_L turns clockwise to open outward: joint_rules.hip)
            for bone, deg in ((f"thigh_{side}", legs[side][0]), (f"shin_{side}", legs[side][1])):
                if deg:
                    body[bone] = ((0.0, 0.0), deg * wf, (100.0, 100.0))
        for side, fore in (("L", fore_l), ("R", fore_r)):  # an arm in front of the body: its copies (motions.think)
            fold = joint_rules.fold(side, fore * wf)
            if fold > joint_rules.FOLD_FROM:
                copies, line, edge = motion_defs.ARM_FRONT_TRACKS[side]
                shown[copies] = 100
                shown[line if fold > FRONT_LINE_FROM else edge] = 100
        # the clips: the tracks of their parts as their motions play them
        for c in clips.values():
            m, _, _, parts, _, hide = c[:6]
            g, k = at(c, f), strength(c, wf)
            if not k:
                continue
            for part in parts:
                if part in m.opacity:
                    shown[part] = max(shown.get(part, 0), k * float(m.opacity[part].value(g)))
                bm = m.bones.get(part)
                if bm is not None:
                    body[part] = _bone_at(bm, g)
            for part in hide:
                if part in m.opacity:
                    hidden[part] = min(hidden.get(part, 100), float(m.opacity[part].value(g)))
        if gesture is not None:
            for bone, bm in gesture.bones.items():
                if bone in FACE_BONES or bone in body:
                    continue
                body[bone] = _sized(_bone_at(bm, min(f, gesture.frames)), size)
            for part, track in gesture.opacity.items():
                if part.startswith("confetti"):
                    shown[part] = float(track.value(min(f, gesture.frames)))
        if req["heart"]:  # past the hand, with it as it moves (a gesture's arm too); it swells in with the pose
            shown["thanks_heart"] = 100 * min(1.0, 2 * wf)
            t = (0.0, 0.0)
            if laid is not None:  # the screen-right arm as it is turned now (upperarm_R turns the other way)
                up, fore = -body.get("upperarm_R", (0, 0.0))[1], body.get("forearm_R", (0, 0.0))[1]
                t = tuple(float(v) for v in heart_at(arm_geometry, up, fore) - laid)
            s = 100 * min(1.0, 0.2 + wf)
            body["thanks_heart"] = (t, 0.0, (s, s))
        body["_opacity"], body["_hidden"] = shown, hidden
        bodies.append(body)
    m = face_channels.pose_motion(poses, name="rig", bodies=bodies)
    # the clips' morphs (a heart eye beating, the water welling), which no channel sets
    for c in clips.values():
        c_m, morphed = c[0], c[4]
        for part in morphed:
            for target, track in c_m.morphs.get(part, {}).items():
                m.morphs.setdefault(part, {})[target] = Track(
                    [(f, float(track.value(at(c, f)))) for f in range(max(frames, 1) + 1)])
    m.face_span = (0, frames)
    # within the joints' rules (a gesture's tracks added to the pose's), and what the hand holds goes while the arms
    # move (motions.with_held)
    return motion_defs.with_held(joint_rules.conform(m))


def _fullest(m, name, parts, morphed):
    """(first, last) frame of the stretch an effect is at its fullest in its motion: its first part fully shown and,
    for water that wells up, the water up (its "empty" shape at 0), for lines that grow in (the fear's), grown whole;
    tears: their motion's face span."""
    if name == "tears":
        return m.face_span
    top = max(float(m.opacity[parts[0]].value(f)) for f in range(m.frames + 1))
    empty = next((m.morphs[p]["empty"] for p in morphed if "empty" in m.morphs.get(p, {})), None)
    grow = m.bones.get(parts[0])
    grow = grow.scale if grow is not None else None
    full = [f for f in range(m.frames + 1) if float(m.opacity[parts[0]].value(f)) >= top - 0.01
            and (empty is None or float(empty.value(f)) < 0.01)
            and (grow is None or min(np.ravel(grow.value(f))) >= 99)]
    return full[0], full[-1]


def sized(motion, k):
    """The motion with its skeleton's turns and moves (SIZED_BONES) k times as far from rest, within the joints' rules
    (joint_rules.conform); the motion itself at k = 1."""
    if abs(k - 1.0) < 1e-6:
        return motion
    import dataclasses

    from rig_model import BoneMotion

    def track(t, f):
        return None if t is None else Track([(fr, f(v)) for fr, v in t.keys], list(t.eases))

    bones = dict(motion.bones)
    for name in SIZED_BONES:
        bm = bones.get(name)
        if bm is None:
            continue
        bones[name] = BoneMotion(
            translate=track(bm.translate, lambda v: [float(x) * k for x in np.ravel(v)]),
            rotate=track(bm.rotate, lambda v: float(v) * k),
            scale=track(bm.scale, lambda v: [100 + (float(x) - 100) * k for x in np.ravel(v)]))
    return joint_rules.conform(dataclasses.replace(motion, bones=bones))


def _sized(bone, k):
    """A bone's (translate, rotate, scale) moved k times as far from rest."""
    t, r, s = bone
    return (tuple(v * k for v in t), r * k, tuple(100 + (v - 100) * k for v in s))


def _bone_at(bm, f):
    t = bm.translate.value(f) if bm.translate is not None else (0.0, 0.0)
    r = float(bm.rotate.value(f)) if bm.rotate is not None else 0.0
    s = bm.scale.value(f) if bm.scale is not None else (100.0, 100.0)
    return (tuple(float(v) for v in np.ravel(t)), r, tuple(float(v) for v in np.ravel(s)))


def options():
    """What the tab offers: channels (name, label, group, range), feelings, marks, effects (and which go together),
    gestures, arm ranges."""
    import expressions
    return {"channels": [{"name": c.name, "label": c.label, "group": c.group, "lo": c.lo, "hi": c.hi}
                         for c in face_channels.CHANNELS if not c.name.startswith("mark_")],
            "feelings": {k: e.label for k, e in expressions.EXPRESSIONS.items() if k != "neutral"},
            "marks": MARK_LABELS, "effects": EFFECT_LABELS, "gestures": GESTURES,
            "exclusive": {"effects": [list(g) for g in EFFECT_EXCLUSIVE]},
            "arms": {"fore": FORE}, "legs": {"hip": {s: joint_rules.hip(s) for s in "LR"},
                                              "knee": {s: joint_rules.knee(s) for s in "LR"}},
            "joints": joint_rules.options(), "frames": {"in": IN, "hold": HOLD, "out": OUT}}
