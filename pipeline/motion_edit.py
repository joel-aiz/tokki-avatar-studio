"""The edit layer of a made motion (모션 만들기): what the AI writes, checked and laid out as a Motion.

The AI writes no tracks and no code: it writes this layer (EDIT_SCHEMA) out of what the 리깅 tab offers
(vocabulary): face channels and feelings keyed over time, the arms at the elbows, comic marks, eye effects and body
gestures, which play here as the 리깅 tab plays them (rig_pose). clean_edit brings a layer within the rules (names it
knows, values within their ranges, rest at both ends) and says what it changed; build lays it out as a Motion, from
rest or over a base motion whose tracks all stay but those the layer drops (docs/superpowers/specs/
2026-11-09-motion-creator-design.md).

Keys: a key's pose is {channel or "expr:<feeling>": value}; a channel a key leaves out is at rest (0) there, and the
pose comes into each key along its ease. Without a key at frame 0 or at the last frame the face is at rest there; a
key there is always the resting face (the motions' rule). The arms are keyed the same way (eased in and out).
"""
import copy
import functools

import numpy as np

import expressions
import face_channels as fc
import joint_rules
import motion_graphics
import motion_style
import motions as motion_defs
import rig_pose
from rig_model import EASE_IN_OUT, EASES, LINEAR, BoneMotion, Motion, Track, cubic_bezier_ease

# a motion's length from rest (a base keeps its own): at most the longest code motion's, as the accessories' stored
# tracks are as long (catalog_rig.accessory_motion) and a longer motion would play past them once saved
FRAMES = (30, 120)
EFFECT_FADE = 8  # frames an effect takes to come in at its "from" and to go by its "to" (rig_pose.IN, OUT)
# the face channels the layer keys: the 리깅 tab's (the marks' channels left out: a mark is played as its motion
# plays it, "marks")
CHANNELS = {c.name: c for c in fc.CHANNELS if not c.name.startswith("mark_")}
FEELINGS = {k: e.label for k, e in expressions.EXPRESSIONS.items() if k != "neutral"}
# an arm key's angles -> (bone, sign): the upper arms turn out L clockwise, R the other way (motions.breath_arms, the
# engine's controls.rs); the forearms as their bones turn (joint_rules.ELBOW: L + raised out, R + folded in)
ARMS = {"upper_L": ("upperarm_L", 1), "fore_L": ("forearm_L", 1), "upper_R": ("upperarm_R", -1),
        "fore_R": ("forearm_R", 1)}
# the tracks of the held items: laid again for the arms as they move in the made motion (motions.with_held)
HELD = (motion_defs.HELD_R, motion_defs.HELD_LR, motion_defs.HELD_L, motion_defs.HELD_ALL)


def _schema():
    num, whole = {"type": "number"}, {"type": "integer"}

    def obj(props, required, about=None):
        out = {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}
        return {**out, "description": about} if about else out
    # (a list of {name, value} on the wire: a strict schema copes badly with dozens of optional properties; clean_edit
    # takes it or the {name: value} form and gives the latter)
    pose = {"type": "array", "items": obj({"name": {"type": "string"}, "value": num}, ("name", "value")),
            "description": "channel or expr:<feeling> with its value; a name left out is at rest (0)"}
    key = obj({"frame": whole, "pose": pose,
               "ease": {"type": "string", "enum": list(EASES), "description": "how the pose comes into this key"}},
              ("frame", "pose"))
    arm = obj({"frame": whole, **{k: num for k in ARMS}}, ("frame",),
              "degrees; upper_*: the shoulder sways only; fore_L +: raised outward, -: folded in front of the body; "
              "fore_R the other way round")
    named = lambda names, *fields: {"type": "array", "items": obj(  # noqa: E731
        {"name": {"type": "string", "enum": list(names)}, **{f: whole for f in fields}}, ("name", *fields))}
    return obj({
        "frames": whole,
        "face_span": {"type": "array", "items": whole,
                      "description": "[on, off]: the frames the face leaves rest at and is back at rest by"},
        "keys": {"type": "array", "items": key},
        "arms": {"type": "array", "items": arm},
        "marks": named(rig_pose.MARK_CLIPS, "frame"),
        "effects": named(rig_pose.EFFECTS, "from", "to"),
        "gestures": named(rig_pose.GESTURES, "frame"),
        "graphics": motion_graphics.GRAPHICS_SCHEMA,
        "drop": {"type": "array", "items": {"type": "string"},
                 "description": "the base motion's parts and bones whose tracks are left out, and its graphics"},
        "reasons": {"type": "array",
                    "items": obj({"part": {"type": "string", "description": "a part id: eyes, brows, mouth, cheeks, "
                                                                            "head, arm_L, arm_R, body, mark:<name>, "
                                                                            "graphic:<name>"},
                                  "why": {"type": "string", "description": "why, in one Korean sentence"}},
                                 ("part", "why")),
                    "description": "only when the request limits the parts to change: a line for each other part "
                                   "that you changed too; empty otherwise"},
        "note": {"type": "string", "description": "one line for the designer"},
    }, ("frames", "face_span", "keys"))


EDIT_SCHEMA = _schema()


def vocabulary():
    """What the AI may use: the 리깅 tab's controls (rig_pose.options) and the joints' ranges."""
    return {"channels": [{"name": c.name, "label": c.label, "lo": c.lo, "hi": c.hi} for c in CHANNELS.values()],
            "expressions": dict(FEELINGS), "regions": list(fc.REGIONS), "marks": dict(rig_pose.MARK_LABELS),
            "effects": dict(rig_pose.EFFECT_LABELS), "gestures": dict(rig_pose.GESTURES),
            "effects_exclusive": [list(g) for g in rig_pose.EFFECT_EXCLUSIVE],
            "arms": joint_rules.options(), "frames": {"min": FRAMES[0], "max": FRAMES[1]}, "eases": list(EASES)}


# ---- the clips the marks, effects and gestures play (their motions made once)

@functools.lru_cache(maxsize=None)
def _mark(name):
    """(motion, first frame, last frame) of a mark's clip (rig_pose._clip)."""
    motion_name, parts = rig_pose.MARK_CLIPS[name]
    return rig_pose._clip(motion_name, parts)


@functools.lru_cache(maxsize=None)
def _effect(name):
    """(motion, first frame, last frame) of an effect's fullest stretch (rig_pose._fullest)."""
    motion_name, parts, morphed, _ = rig_pose.EFFECTS[name]
    m = motion_defs.__dict__[motion_name]()
    return (m, *rig_pose._fullest(m, name, parts, morphed))


@functools.lru_cache(maxsize=None)
def _gesture(name):
    return motion_defs.__dict__[name]()


def gesture_tracks(m):
    """([bone], [opacity part]) a gesture's clip (a Motion) plays in a made motion, in the clip's order: its bones but
    the face's (rig_pose.FACE_BONES: the face is left to the keys) and the confetti it shows. build plays them, and the
    brief's chips move their parts (motion_brief.gesture_parts)."""
    return ([b for b in m.bones if b not in rig_pose.FACE_BONES],
            [p for p in m.opacity if p.startswith("confetti")])


def _length(kind, name):
    """Frames a mark's clip or a gesture plays over."""
    if kind == "marks":
        _, a, b = _mark(name)
        return b - a
    return _gesture(name).frames


# ---- clean_edit

def _number(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not np.isfinite(v):
        raise ValueError(f"{where}: 숫자가 아닙니다 ({v!r})")
    return float(v)


def _whole(v, where):
    x = _number(v, where)
    if x != int(x):
        raise ValueError(f"{where}: 정수가 아닙니다 ({v!r})")
    return int(x)


def _list(edit, field):
    got = edit.get(field)
    if got is None:
        return []
    if not isinstance(got, list):
        raise ValueError(f"{field}: 목록이어야 합니다")
    return got


def _item(x, field, allowed):
    if not isinstance(x, dict):
        raise ValueError(f"{field}: 항목은 객체여야 합니다 ({x!r})")
    extra = set(x) - set(allowed)
    if extra:
        raise ValueError(f"{field}: 모르는 항목 {', '.join(sorted(map(str, extra)))}")
    return x


def _cut(v, lo, hi, fixes, what, why):
    """v within lo..hi; a cut said in fixes."""
    c = min(hi, max(lo, v))
    if c != v:
        fixes.append(f"{what}: {v:g} → {c:g} ({why} {lo:g}~{hi:g})")
    return c


def _range(name):
    """(lo, hi) of a pose name: a channel's own, a feeling's 0..1 (on the whole face, or on one region of it:
    "expr:<feeling>@<region>", fc.REGIONS, or on the skin's color, "@skin", as motion_parts.revert_part writes it and
    never offered to the AI); ValueError for a name there is none of."""
    if name.startswith(fc.EXPR):
        feeling, at, region = name[len(fc.EXPR):].partition("@")
        if feeling in FEELINGS and (not at or region in fc.REGIONS or region == fc.SKIN):
            return 0.0, 1.0
    ch = CHANNELS.get(name)
    if ch is None:
        hint = " (기호는 marks로)" if name in fc.BY_NAME else ""
        raise ValueError(f"모르는 채널·표정: {name}{hint}")
    return ch.lo, ch.hi


def _pose(pose, f):
    """A key's pose as {name: value}: from the wire's [{name, value}] (EDIT_SCHEMA) or as it is already."""
    if pose is None:
        return {}
    if isinstance(pose, dict):
        return pose
    if not isinstance(pose, list):
        raise ValueError(f"키 {f}프레임: pose는 [{{name, value}}] 목록이어야 합니다")
    out = {}
    for item in pose:
        item = _item(item, f"키 {f}프레임 pose", ("name", "value"))
        if "name" not in item or "value" not in item:
            raise ValueError(f"키 {f}프레임 pose: name과 value가 모두 있어야 합니다 ({item!r})")
        if not isinstance(item["name"], str):
            raise ValueError(f"키 {f}프레임 pose: name은 글이어야 합니다 ({item['name']!r})")
        if item["name"] in out:
            raise ValueError(f"키 {f}프레임 pose: {item['name']}이(가) 두 번 있습니다")
        out[item["name"]] = item["value"]
    return out


def _keyed(items, frames, fixes, label):
    """Keys sorted by frame, at frames within the motion; of two at one frame the later is kept."""
    for k in items:
        f = _cut(k["frame"], 0, frames, fixes, f"{label} {k['frame']}프레임", "길이")
        k["frame"] = int(f)
    out = {}
    for k in sorted(items, key=lambda k: k["frame"]):  # (stable: the later of two at one frame last)
        if k["frame"] in out:
            fixes.append(f"{label} {k['frame']}프레임이 두 번 있어 뒤의 것을 씀")
        out[k["frame"]] = k
    return list(out.values())


def _rest_ends(keys, frames, fixes):
    """The keys with the face at rest over the existing motions' shortest in and out (motion_style.style_ranges), so
    face_span starts and ends as far in and the glasses over the eyes fade over as many frames as in those
    (fragments.eye_cover_opacity). A face off rest from frame 1 (no rest key before the first pose) had them dim over
    the whole motion and jump at both ends. A key off rest inside the rest stretch moves just past it; a rest key
    goes at its edge; each is said."""
    ranges = motion_style.style_ranges()
    lead, end = ranges["in"], frames - ranges["out"]
    moving = _moving(keys, frames)
    if not moving or (moving[0] > lead and moving[-1] < end):
        return keys
    at = {k["frame"]: k for k in keys}
    for k in [k for k in keys if any(k["pose"].values()) and (k["frame"] <= lead or k["frame"] >= end)]:
        to = lead + 1 if k["frame"] <= lead else end - 1
        del at[k["frame"]]
        if to in at:
            fixes.append(f"키 {k['frame']}프레임: 쉬는 얼굴로 둘 구간이라 옮길 {to}프레임에 이미 키가 있어 뺌")
            continue
        fixes.append(f"키 {k['frame']}프레임 → {to}프레임 (쉬는 얼굴로 둘 구간 밖으로)")
        at[to] = {**k, "frame": to}
    if moving[0] <= lead and lead not in at:
        fixes.append(f"얼굴이 {moving[0]}프레임부터 움직여 처음 {lead}프레임은 쉬는 얼굴로 둠 (기존 모션의 가장 짧은 들어감)")
        at[lead] = {"frame": lead, "pose": {}, "ease": "inout"}
    if moving[-1] >= end and end not in at:
        fixes.append(f"얼굴이 {moving[-1]}프레임까지 움직여 끝 {ranges['out']}프레임은 쉬는 얼굴로 둠 (기존 모션의 가장 짧은 돌아옴)")
        at[end] = {"frame": end, "pose": {}, "ease": "inout"}
    return [at[f] for f in sorted(at)]


SUMMARY_HEADS = ("bone ", "shapes of ", "opacity of ", "tint ", "graphic ")  # motion_ai.base_summary의 줄 머리


def _drop_names(drop, base, fixes):
    """The base's track and graphic names the drop asks for: a name written as the base summary's line ("bone head",
    "- shapes of mouth: cry 0..1", "- graphic flame (top, 2 pieces): ...") read as the bare name, a graphic's piece
    (motion_graphics.part_name) as the graphic (a graphic goes whole), a name the base has not left out (the answer
    is paid for: said, not refused; dropping what is not there would change nothing but the base keeps what the
    request meant to drop)."""
    graphics = base.graphics or []
    names = set(base.bones) | set(base.morphs) | set(base.opacity) | set(base.tints) | {g["name"] for g in graphics}
    out = []
    for d in drop:
        name = d.strip().removeprefix("- ").split(":")[0].strip()
        name = next((name[len(h):].strip() for h in SUMMARY_HEADS if name.startswith(h)), name)
        name = name.split(" (")[0].strip()  # (a graphic's line: "flame (top, 2 pieces)")
        whole = motion_graphics.graphic_of(name, graphics)
        if whole is not None:
            fixes.append(f"drop {d!r} → {whole} (그림 {whole}의 조각: 그림 전체를 뺌)")
            name = whole
        elif name not in names:
            fixes.append(f"drop {d!r}: 베이스 {base.name}에 없는 부품·뼈·그림이라 뺌 (베이스의 그 움직임은 남음)")
            continue
        elif name != d:
            fixes.append(f"drop {d!r} → {name}")
        if name not in out:
            out.append(name)
    return out


def _moving(keys, frames):
    """The frames the keys' face is off rest at."""
    return [f for f, p in enumerate(_sample(keys, frames, lambda k: k["pose"], lambda k: EASES[k["ease"]]))
            if any(abs(v) > 1e-9 for v in p.values())]


def _limb_turns(base, drop, frames):
    """{limb bone: its turn at each frame 0..frames} of the base's tracks kept (joint_rules.limit's bones)."""
    out = {}
    for bone, bm in (base.bones.items() if base is not None else ()):
        if bone not in drop and bm.rotate is not None and joint_rules.limit(bone) is not None:
            out[bone] = np.array([float(bm.rotate.value(f)) for f in range(frames + 1)])
    return out


def _gesture_turns(x, frames):
    """{limb bone: its turn at each frame 0..frames} of a gesture played from its frame (as _edit_motion lays it)."""
    g_m = _gesture(x["name"])
    out = {}
    for bone, bm in g_m.bones.items():
        if bm.rotate is None or joint_rules.limit(bone) is None or bone in rig_pose.FACE_BONES:
            continue
        turns = np.zeros(frames + 1)
        for f in range(x["frame"], min(frames, x["frame"] + g_m.frames) + 1):
            turns[f] = rig_pose._bone_at(bm, f - x["frame"])[1]
        out[bone] = turns
    return out


def _within(bone, turns):
    lo, hi = joint_rules.limit(bone)
    return turns.min() >= lo - 1e-6 and turns.max() <= hi + 1e-6


REASON_MAX = 200  # characters of a reason (a part changed outside the brief's scope: why)


def _reasons(items, fixes):
    """The reasons of the layer, [{"part", "why"}]: the line of a part (motion_parts.known: not a group) it does not
    know left out and a second line of one part too, the text on one line and cut to REASON_MAX characters; each said.
    A line of another form is refused (ValueError)."""
    import motion_parts  # (here: it reads this module)
    out = []
    for x in items:
        x = _item(x, "reasons", ("part", "why"))
        part, why = x.get("part"), x.get("why")
        if not isinstance(part, str) or not isinstance(why, str):
            raise ValueError(f"reasons: part와 why는 글이어야 합니다 ({repr(x)[:60]})")
        if not motion_parts.known(part):
            fixes.append(f"이유 {part[:40]}: 모르는 부위라 뺌")
            continue
        if any(r["part"] == part for r in out):
            fixes.append(f"이유 {part}: 같은 부위가 둘 이상이라 앞의 것만 둠")
            continue
        why = " ".join(why.split())
        if len(why) > REASON_MAX:
            fixes.append(f"이유 {part}: {len(why)}자 → {REASON_MAX}자 (글자 수 상한이라 뒤를 뺌)")
            why = why[:REASON_MAX]
        out.append({"part": part, "why": why})
    return out


def clean_edit(edit, base):
    """(the edit layer cleaned, what was changed in Korean). Names it does not know (a channel, a feeling, a mark, an
    effect, a gesture, a part of the base) and values of the wrong kind raise ValueError naming them: the AI's answer
    is not that of the schema. What can be fixed is fixed and said, as the answer has been paid for: values past
    their ranges cut to them, the length the base's (30..FRAMES[1] frames from rest), a clip that cannot play whole
    in it or would turn a limb past its joint (with the base's and the other gestures' turns) left out, an arm key cut
    so the arm with the base and the gestures stays within its joint, an effect cut into the motion (left out when
    nothing of it is left or it would show with one it cannot be shown with), the keys at the first and the last
    frame the resting face, face_span widened to every key off rest, and the new graphics as
    motion_graphics.clean_graphics leaves them (one named as a base's graphic that stays renamed), and the reasons as
    _reasons leaves them (the designer's reading only: the motion is built without them)."""
    if not isinstance(edit, dict):
        raise ValueError("편집 층은 객체여야 합니다")
    extra = set(edit) - set(EDIT_SCHEMA["properties"])
    if extra:
        raise ValueError(f"모르는 항목: {', '.join(sorted(map(str, extra)))}")
    fixes = []

    # the names first (the length waits on the longest clip)
    marks = [_item(x, "marks", ("name", "frame")) for x in _list(edit, "marks")]
    effects = [_item(x, "effects", ("name", "from", "to")) for x in _list(edit, "effects")]
    gestures = [_item(x, "gestures", ("name", "frame")) for x in _list(edit, "gestures")]
    for field, items, known, what in (("marks", marks, rig_pose.MARK_CLIPS, "기호"),
                                      ("effects", effects, rig_pose.EFFECTS, "효과"),
                                      ("gestures", gestures, rig_pose.GESTURES, "몸짓")):
        for x in items:
            if x.get("name") not in known:
                raise ValueError(f"모르는 {what}: {x.get('name')}")

    # the base's tracks left out
    drop = _list(edit, "drop")
    bad = [d for d in drop if not isinstance(d, str)]
    if bad:
        raise ValueError(f"drop: 이름(글자)이어야 합니다 ({bad[0]!r})")
    if drop and base is None:
        fixes.append(f"베이스가 없어 drop({', '.join(drop)})을 뺌")
        drop = []
    if drop:
        drop = _drop_names(drop, base, fixes)

    # the length; a clip that cannot play whole in it (in the base's, or in the longest from rest) left out
    if base is not None:
        frames = base.frames
        if "frames" in edit and _whole(edit["frames"], "frames") != frames:
            fixes.append(f"길이 {_whole(edit['frames'], 'frames')} → {frames}프레임 (베이스 {base.name}의 길이)")
    else:
        if "frames" not in edit:
            raise ValueError("frames가 없습니다")
        frames = int(_cut(_whole(edit["frames"], "frames"), *FRAMES, fixes, "길이", "프레임"))
    room = frames if base is not None else FRAMES[1]
    clips = {"marks": [], "gestures": []}
    for field, items, what in (("marks", marks, "기호"), ("gestures", gestures, "몸짓")):
        for x in items:
            f = _whole(x.get("frame"), f"{field}.frame")
            n = _length(field, x["name"])
            if n > room:
                fixes.append(f"{what} {x['name']}: {n}프레임이라 {'베이스' if base is not None else '최대'} 길이 "
                             f"{room}프레임에 들어가지 않아 뺌")
                continue
            clips[field].append((x["name"], f))
    need = max([_length(field, n) for field, items in clips.items() for n, _ in items] + [0])
    if need > frames:
        n = next(n for field, items in clips.items() for n, _ in items if _length(field, n) == need)
        fixes.append(f"길이 {frames} → {need}프레임 ({n}이(가) 들어가도록)")
        frames = need

    # the clips: played whole within the motion
    out_marks, out_gestures = [], []
    for field, out, what in (("marks", out_marks, "기호"), ("gestures", out_gestures, "몸짓")):
        for name, f in clips[field]:
            last = frames - _length(field, name)
            out.append({"name": name, "frame": int(_cut(f, 0, last, fixes, f"{what} {name} 시작", "프레임"))})

    # the limbs: a gesture that would turn one past its joint with the base and the gestures before it left out
    limbs = base_limbs = _limb_turns(base, drop, frames)
    kept, gestured = [], set()  # (the limbs the kept gestures turn)
    for x in out_gestures:
        add = _gesture_turns(x, frames)
        trial = {**limbs, **{b: limbs.get(b, 0.0) + t for b, t in add.items()}}
        past = [b for b in add if not _within(b, trial[b])]
        if past:
            with_what = "·".join(w for w, has in (("베이스", any(b in base_limbs for b in past)),
                                                   ("다른 몸짓", any(b in gestured for b in past))) if has)
            with_what += "과" if with_what.endswith("몸짓") else "와"
            fixes.append(f"몸짓 {x['name']} {x['frame']}프레임: {with_what} 더하면 {', '.join(past)}이(가) "
                         "관절 범위를 넘어 뺌")
            continue
        limbs = trial
        gestured |= set(add)
        kept.append(x)
    out_gestures = kept

    # the keys: names known, values within their ranges, rest at both ends
    keys = []
    for x in _list(edit, "keys"):
        x = _item(x, "keys", ("frame", "pose", "ease"))
        f = _whole(x.get("frame"), "keys.frame")
        pose = _pose(x.get("pose"), f)
        ease = x.get("ease", "inout")
        if ease not in EASES:
            raise ValueError(f"키 {f}프레임: 모르는 이징 {ease} ({', '.join(EASES)} 중 하나)")
        clean = {}
        for name, v in pose.items():
            lo, hi = _range(name)
            clean[name] = _cut(_number(v, f"키 {f}프레임 {name}"), lo, hi, fixes, f"키 {f}프레임 {name}", "범위")
        keys.append({"frame": f, "pose": clean, "ease": ease})
    keys = _keyed(keys, frames, fixes, "키")
    for k in keys:
        if k["frame"] in (0, frames):
            if any(k["pose"].values()):
                fixes.append(f"키 {k['frame']}프레임: {'첫' if k['frame'] == 0 else '마지막'} 프레임은 쉬는 얼굴이라 포즈를 비움")
            k["pose"] = {}
    keys = _rest_ends(keys, frames, fixes)

    # the arms: within the joints' ranges, at rest at both ends
    arms = []
    for x in _list(edit, "arms"):
        x = _item(x, "arms", ("frame", *ARMS))
        f = _whole(x.get("frame"), "arms.frame")
        a = {"frame": f}
        for k, (bone, sign) in ARMS.items():
            lo, hi = sorted(sign * v for v in joint_rules.limit(bone))
            a[k] = _cut(_number(x.get(k, 0), f"팔 {f}프레임 {k}"), lo, hi, fixes, f"팔 {f}프레임 {k}", "관절 범위")
        arms.append(a)
    arms = _keyed(arms, frames, fixes, "팔")
    for a in arms:
        if a["frame"] in (0, frames):
            if any(a[k] for k in ARMS):
                fixes.append(f"팔 {a['frame']}프레임: {'첫' if a['frame'] == 0 else '마지막'} 프레임은 쉬는 자세라 팔을 내림")
            a.update({k: 0.0 for k in ARMS})
    # with the base's and the gestures' turns: a key's angle is eased into from the key before and out to the key
    # after (in-out, never past either), so within the joint over both stretches the sum stays within it
    # everywhere (the base and the gestures are within it on their own)
    stops = sorted({0, frames, *(a["frame"] for a in arms)})
    with_what = "베이스·몸짓과" if base is not None else "몸짓과"
    for a in arms:
        f = a["frame"]
        if f in (0, frames):
            continue
        i = stops.index(f)
        for k, (bone, sign) in ARMS.items():
            if bone not in limbs:
                continue
            lo, hi = joint_rules.limit(bone)
            near = np.clip(limbs[bone][stops[i - 1]:stops[i + 1] + 1], lo, hi)
            own_lo, own_hi = sorted(sign * v for v in (lo, hi))
            r_lo, r_hi = sorted((sign * (lo - near.min()), sign * (hi - near.max())))
            r_lo = max(own_lo, float(np.ceil(r_lo * 1e4) / 1e4))  # (inward: never past by a hair)
            r_hi = min(own_hi, float(np.floor(r_hi * 1e4) / 1e4))
            a[k] = float(_cut(a[k], r_lo, r_hi, fixes, f"팔 {f}프레임 {k}", f"{with_what} 더해도 관절 범위 안인 값"))

    # the face's span: within the motion, and over every key off rest (it dims the glasses over the eyes,
    # fragments.eye_cover_opacity: a face outside it would show through them)
    if "face_span" in edit:
        span = edit["face_span"]
        if not isinstance(span, list) or len(span) != 2:
            raise ValueError("face_span: [on, off] 두 정수여야 합니다")
        on, off = (_whole(v, "face_span") for v in span)
    elif base is not None and base.face_span is not None:
        on, off = base.face_span
    else:
        raise ValueError("face_span이 없습니다")
    moving = _moving(keys, frames)
    # (never the first or the last frame: a span over the whole motion dims the glasses from frame 0, a jump)
    need_on, need_off = (max(1, moving[0] - 1), min(frames - 1, moving[-1] + 1)) if moving else (frames, 0)
    on2 = int(_cut(on, min(1, need_on), frames - 2, fixes, "face_span 시작", "범위"))
    off2 = int(_cut(off, on2 + 1, max(frames - 1, need_off), fixes, "face_span 끝", "범위"))
    if need_on < on2:
        fixes.append(f"face_span 시작 {on2} → {need_on} (얼굴이 {need_on + 1}프레임부터 쉬는 얼굴을 떠남)")
        on2 = need_on
    if need_off > off2:
        fixes.append(f"face_span 끝 {off2} → {need_off} (얼굴이 {need_off}프레임에야 쉬는 얼굴로 돌아옴)")
        off2 = need_off

    # the effects: cut into the motion; one with nothing left of it, or over an earlier one it cannot be shown with
    # (one of a set at a time, rig_pose.EFFECT_EXCLUSIVE, and one of each), left out
    cut_effects = []
    for x in effects:
        a, b = _whole(x.get("from"), "effects.from"), _whole(x.get("to"), "effects.to")
        said = []  # (said only of an effect kept: of one left out, that it is)
        a2 = int(_cut(a, 0, frames, said, f"효과 {x['name']} from", "프레임"))
        b2 = int(_cut(b, 0, frames, said, f"효과 {x['name']} to", "프레임"))
        if b2 <= a2:
            fixes.append(f"효과 {x['name']} {a}~{b}프레임: 모션 안에 남는 구간이 없어 뺌")
            continue
        fixes += said
        cut_effects.append({"name": x["name"], "from": a2, "to": b2})
    out_effects = []
    for x in sorted(cut_effects, key=lambda e: e["from"]):  # (stable: of two from one frame, the first listed first)
        clash = next((y for y in out_effects if (x["name"] == y["name"] or any(
            {x["name"], y["name"]} <= set(g) for g in rig_pose.EFFECT_EXCLUSIVE)) and x["from"] < y["to"]
            and y["from"] < x["to"]), None)
        if clash:
            fixes.append(f"효과 {x['name']} {x['from']}~{x['to']}프레임: {clash['name']}({clash['from']}~{clash['to']})"
                         "와 함께 켤 수 없어 뺌")
            continue
        out_effects.append(x)

    # the new drawings (motion_graphics.clean_graphics), named apart from the base's graphics that stay, and as many as
    # the room those leave (the motion holds both: a saved one past MAX_GRAPHICS would not import)
    taken = {g["name"] for g in (base.graphics or [])} - set(drop) if base is not None else set()
    graphics = motion_graphics.clean_graphics(_list(edit, "graphics"), frames, fixes, taken, kept=len(taken))

    reasons = _reasons(_list(edit, "reasons"), fixes)

    note = edit.get("note") or ""
    if not isinstance(note, str):
        raise ValueError("note는 글이어야 합니다")
    return ({"frames": frames, "face_span": [on2, off2], "keys": keys, "arms": arms, "marks": out_marks,
             "effects": out_effects, "gestures": out_gestures, "graphics": graphics, "drop": drop,
             "reasons": reasons, "note": " ".join(note.split())}, fixes)


# ---- build

def _sample(keys, frames, value, ease):
    """[{name: value}] at each frame 0..frames of keys eased into one another (rest, {}, at 0 and at the last frame
    when not keyed there). value(key) -> {name: value}, ease(key) -> its bezier."""
    pts = [(k["frame"], value(k), ease(k)) for k in keys]
    if not pts or pts[0][0] > 0:
        pts.insert(0, (0, {}, LINEAR))
    if pts[-1][0] < frames:
        pts.append((frames, {}, EASE_IN_OUT))
    out, i = [], 0
    for f in range(frames + 1):
        while i + 2 < len(pts) and pts[i + 1][0] < f:
            i += 1
        (t0, a, _), (t1, b, e) = pts[i], pts[i + 1]
        # (on a key: its value as it is; the bezier's search leaves a hair off it, 1e-25, which shows a feeling's
        # lids at rest)
        u = 0.0 if f == t0 else 1.0 if f == t1 else cubic_bezier_ease(e, (f - t0) / (t1 - t0))
        out.append({n: a.get(n, 0.0) + u * (b.get(n, 0.0) - a.get(n, 0.0)) for n in set(a) | set(b)})
    return out


def _add(body, bone, move):
    """A bone move added to what the frame's body has for it: translations and turns add, scales multiply."""
    t, r, s = move
    if bone not in body:
        body[bone] = (tuple(t), r, tuple(s))
        return
    t0, r0, s0 = body[bone]
    body[bone] = ((t0[0] + t[0], t0[1] + t[1]), r0 + r, (s0[0] * s[0] / 100, s0[1] * s[1] / 100))


def _smooth(t):
    return t * t * (3 - 2 * t)  # (rig_pose._weight's ease)


def _effect_frame(spans, f):
    """The frame of an effect's motion at frame f: its fullest stretch looping from the "from" of the span f is in;
    outside them, where the nearest one before starts or ends (its morphs held while it is hidden)."""
    spans = sorted(spans)  # (by "from": the edit lists them in any order)
    for a, b, c0, c1 in spans:
        if a <= f <= b:
            return c0 + (f - a) % (c1 - c0 + 1)
    before = [s for s in spans if s[1] < f]
    a, b, c0, c1 = before[-1] if before else spans[0]
    return c0 + (b - a) % (c1 - c0 + 1) if before else c0


def _edit_motion(edit, name, motion_type):
    """The layer alone as a Motion from rest (its arm copies and held items laid later)."""
    frames = edit["frames"]
    poses = _sample(edit["keys"], frames, lambda k: k["pose"], lambda k: EASES[k.get("ease", "inout")])
    bodies = [{"_opacity": {}, "_hidden": {}} for _ in range(frames + 1)]
    arms = _sample(edit["arms"], frames, lambda k: {n: k[n] for n in ARMS}, lambda k: EASE_IN_OUT)
    for f, a in enumerate(arms):
        for k, (bone, sign) in ARMS.items():
            if a.get(k):
                _add(bodies[f], bone, ((0.0, 0.0), sign * a[k], (100.0, 100.0)))

    def show(f, m, g, part, k=1.0):
        if part in m.opacity:
            shown = bodies[f]["_opacity"]
            shown[part] = max(shown.get(part, 0.0), k * float(m.opacity[part].value(g)))

    for x in edit["marks"]:  # once from its frame (rig_pose: a mark plays once)
        m, f0, f1 = _mark(x["name"])
        for f in range(x["frame"], min(frames, x["frame"] + f1 - f0) + 1):
            g = f0 + f - x["frame"]
            for part in rig_pose.MARK_CLIPS[x["name"]][1]:
                show(f, m, g, part)
                # (moved only while it shows: a clip's last frame, hidden, keeps its pop's size, which left the
                # motion's last frame off rest)
                if part in m.bones and part in m.opacity and float(m.opacity[part].value(g)) > 0:
                    _add(bodies[f], part, rig_pose._bone_at(m.bones[part], g))
    morphs, spans = {}, {}  # the effects' morphs, which no channel sets; name -> [(from, to, c0, c1)]
    for x in edit["effects"]:  # its fullest stretch looping from..to, coming in and going over EFFECT_FADE
        m, c0, c1 = _effect(x["name"])
        _, parts, morphed, hidden = rig_pose.EFFECTS[x["name"]]
        spans.setdefault(x["name"], []).append((x["from"], x["to"], c0, c1))
        for f in range(x["from"], x["to"] + 1):
            w = _smooth(min(1.0, (f - x["from"]) / EFFECT_FADE, (x["to"] - f) / EFFECT_FADE))
            k = (1.0 if w >= 0.5 else 0.0) if x["name"] in rig_pose.SWAPS else w
            if not k:
                continue
            g = _effect_frame(spans[x["name"]][-1:], f)
            for part in parts:
                show(f, m, g, part, k)
                if part in m.bones:
                    _add(bodies[f], part, rig_pose._bone_at(m.bones[part], g))
            for part in hidden:
                if part in m.opacity:
                    gone = bodies[f]["_hidden"]
                    gone[part] = min(gone.get(part, 100.0), float(m.opacity[part].value(g)))
    # (the morphs held while hidden, eased off toward the motion's ends over EFFECT_FADE: at rest on its first and
    # last frame, as every track)
    ends = [min(1.0, f / EFFECT_FADE, (frames - f) / EFFECT_FADE) for f in range(frames + 1)]
    for effect, sp in spans.items():
        m = _effect(effect)[0]
        for part in rig_pose.EFFECTS[effect][2]:
            for target, track in m.morphs.get(part, {}).items():
                morphs[part, target] = [e * float(track.value(_effect_frame(sp, f))) for f, e in enumerate(ends)]
    armed = motion_type in ("human", "legfix")  # (rig_pose: an avatar whose arms do not move waves its body)
    for x in edit["gestures"]:  # its body from its frame, the face left to the keys (rig_pose.FACE_BONES)
        g_m = _gesture(x["name"] if armed else rig_pose.ARMLESS_GESTURE.get(x["name"], x["name"]))
        bones, shown = gesture_tracks(g_m)
        for f in range(x["frame"], min(frames, x["frame"] + g_m.frames) + 1):
            g = f - x["frame"]
            for bone in bones:
                _add(bodies[f], bone, rig_pose._bone_at(g_m.bones[bone], g))
            for part in shown:
                show(f, g_m, g, part)
    m = fc.pose_motion(poses, name=name, bodies=bodies)
    for (part, target), values in morphs.items():
        m.morphs.setdefault(part, {})[target] = _track(values)
    return m


def _track(values):
    return Track(list(enumerate(values)), [LINEAR] * (len(values) - 1))


def _at_rest(track, rest):
    return all(np.allclose(np.asarray(v, float), rest, rtol=0, atol=1e-9) for _, v in track.keys)


def _moved(m):
    """The motion without its tracks that stay at rest (pose_motion lays the pupils, the head, the drawn teeth... on
    every pose): over a base they would only cover its own."""
    bones = {}
    for bone, bm in m.bones.items():
        kept = {k: t for k, rest in (("translate", (0, 0)), ("rotate", 0), ("scale", (100, 100)))
                for t in [getattr(bm, k)] if t is not None and not _at_rest(t, rest)}
        if kept:
            bones[bone] = BoneMotion(**kept)
    morphs = {p: kept for p, ts in m.morphs.items() for kept in [{t: tr for t, tr in ts.items() if not _at_rest(tr, 0)}]
              if kept}
    opacity = {p: t for p, t in m.opacity.items() if not _at_rest(t, fc.rest_opacity(p))}
    tints = {r: (c, t) for r, (c, t) in m.tints.items() if not _at_rest(t, 0)}
    return Motion(m.name, m.fps, m.frames, bones, morphs, opacity, tints)


def _merge(base, edit_m, drop, name):
    """The base's tracks but the dropped ones (and the held items', laid again), with the edit's moved tracks: bones
    turn and move by both and scale by both, shape weights add (within 0..1), a part shows as much as the more shown
    of the two, tints add (within 0..1). A dropped graphic's pieces' tracks go with it."""
    gone = set(drop) | set(HELD)
    gone |= {motion_graphics.part_name(g["name"], i) for g in (base.graphics or []) if g["name"] in gone
             for i in range(len(g["pieces"]))}
    frames = range(base.frames + 1)
    both = lambda a, b, f: _track([f(np.asarray(a.value(i), float), np.asarray(b.value(i), float))  # noqa: E731
                                   for i in frames])
    plain = lambda v: v.tolist() if v.ndim else float(v)  # noqa: E731
    out = Motion(name, base.fps, base.frames, check_frames=list(base.check_frames) if base.check_frames else None)
    for bone in {**base.bones, **edit_m.bones}:
        b, e = (None if bone in gone else base.bones.get(bone)), edit_m.bones.get(bone)
        if b is None or e is None:
            if (b or e) is not None:
                out.bones[bone] = b or e
            continue
        kinds = {}
        for k, f in (("translate", lambda x, y: plain(x + y)), ("rotate", lambda x, y: plain(x + y)),
                     ("scale", lambda x, y: plain(x * y / 100))):
            tb, te = getattr(b, k), getattr(e, k)
            kinds[k] = both(tb, te, f) if tb is not None and te is not None else tb or te
        out.bones[bone] = BoneMotion(**kinds)
    for part in {**base.morphs, **edit_m.morphs}:
        b = {} if part in gone else base.morphs.get(part, {})
        e = edit_m.morphs.get(part, {})
        out.morphs[part] = {t: both(b[t], e[t], lambda x, y: float(np.clip(x + y, 0, 1))) if t in b and t in e
                            else b.get(t) or e.get(t) for t in {**b, **e}}
        if not out.morphs[part]:
            del out.morphs[part]
    for part in {**base.opacity, **edit_m.opacity}:
        b, e = (None if part in gone else base.opacity.get(part)), edit_m.opacity.get(part)
        if b is not None and e is not None:
            out.opacity[part] = both(b, e, lambda x, y: float(max(x, y)))
        elif (b or e) is not None:
            out.opacity[part] = b or e
    for role in {**base.tints, **edit_m.tints}:
        b, e = (None if role in gone else base.tints.get(role)), edit_m.tints.get(role)
        if b is not None and e is not None:
            out.tints[role] = (b[0], both(b[1], e[1], lambda x, y: float(np.clip(x + y, 0, 1))))
        elif (b or e) is not None:
            out.tints[role] = b or e
    return out


def _front_copies(m, sides):
    """The arm's copies in front of the body as the 리깅 tab shows them (rig_pose.pose_motion), for the forearm as it
    turns now: shown while it is folded in, with its outline past FRONT_LINE_FROM and its edge before."""
    for side in sides:
        copies, line, edge = motion_defs.ARM_FRONT_TRACKS[side]
        for part in (copies, line, edge):
            m.opacity.pop(part, None)
        bm = m.bones.get(f"forearm_{side}")
        if bm is None or bm.rotate is None:
            continue
        folds = [joint_rules.fold(side, float(bm.rotate.value(f))) for f in range(m.frames + 1)]
        on = [d > joint_rules.FOLD_FROM for d in folds]
        if not any(on):
            continue
        m.opacity[copies] = _track([100.0 if o else 0.0 for o in on])
        lines = [100.0 if o and d > rig_pose.FRONT_LINE_FROM else 0.0 for o, d in zip(on, folds)]
        edges = [100.0 if o and d <= rig_pose.FRONT_LINE_FROM else 0.0 for o, d in zip(on, folds)]
        for part, values in ((line, lines), (edge, edges)):
            if any(values):
                m.opacity[part] = _track(values)


def build(edit, base, name, motion_type="human"):
    """The Motion of a cleaned edit layer (clean_edit): from rest, or over the base (its tracks kept but the dropped
    ones). Within the joints' rules, the arms' copies shown while an elbow folds in, the held items away while the
    arms move (as every motion: motions._held); its face span the layer's. Its graphics (Motion.graphics, their
    shapes) the base's not dropped and the layer's, each piece played by its own tracks
    (motion_graphics.graphic_tracks); None when there are none."""
    m = _edit_motion(edit, name, motion_type)
    if base is None:
        sides = "LR"
    else:
        m = _moved(m)
        sides = [s for s in "LR" if f"forearm_{s}" in m.bones or f"forearm_{s}" in edit["drop"]]
        m = _merge(base, m, edit["drop"], name)
    # (after the merge: _moved would leave out a piece's tracks while they are at rest, and the base has none of them)
    graphics = edit.get("graphics") or []  # (a draft kept before graphics has no such field)
    bones, opacity = motion_graphics.graphic_tracks(graphics, m.frames)
    m.bones.update(bones)
    m.opacity.update(opacity)
    # (as every motion; clean_edit has kept the limbs within the joints and said what it cut, so this cuts nothing:
    # tests/test_motion_edit.py fails a build it would cut)
    m = joint_rules.conform(m)
    _front_copies(m, sides)
    m = motion_defs.with_held(m)
    kept = [g for g in (base.graphics or []) if g["name"] not in edit["drop"]] if base is not None else []
    m.name, m.face_span = name, tuple(edit["face_span"])
    m.graphics = copy.deepcopy(kept) + motion_graphics.defs(graphics) or None
    return m
