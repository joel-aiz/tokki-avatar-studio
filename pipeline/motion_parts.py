"""The parts of a made motion: which part (an eye, a mouth, an arm, a mark, a new graphic...) each of its tracks
belongs to, and which parts two motions differ in. The motion maker's brief names the parts to change; what the make
changed outside them is listed by these parts.

A part is one of FIXED, `mark:<mark>` (rig_pose.MARK_CLIPS) or `graphic:<graphic>` (a made motion's own new graphic).
GROUPS are only scope ids: `mark` stands for every mark, `graphic` for every new graphic.
"""
import copy
import json
import re

import numpy as np

import face_channels
import motion_edit
import motion_graphics
import motions
import rig_pose
from rig_model import EASE_IN_OUT, EASES

FIXED = ("eyes", "brows", "mouth", "cheeks", "head", "arm_L", "arm_R", "body")
GROUPS = ("mark", "graphic")

LABELS = {"eyes": "눈", "brows": "눈썹", "mouth": "입", "cheeks": "볼", "head": "고개", "arm_L": "팔 왼쪽",
          "arm_R": "팔 오른쪽", "body": "몸"}

# the parts a mark plays as (one that several marks play: the first of MARK_CLIPS), and those of the eye effects; the
# effects of the mouth (the drool, from the lower lip) and their parts
MARK_OF = {part: mark for mark, (_, parts) in reversed(list(rig_pose.MARK_CLIPS.items())) for part in parts}
MOUTH_EFFECTS = ("drool",)
MOUTH_EFFECT_PARTS = {part for name in MOUTH_EFFECTS for part in rig_pose.EFFECTS[name][1]}
EFFECT_PARTS = {part for _, parts, _, _ in rig_pose.EFFECTS.values() for part in parts} - MOUTH_EFFECT_PARTS

# the tracks of the body: the root, the accessories' sway (a tail, an animal's ears, the prop in a hand: prop_L,
# prop2_L..., the heart of thanks over the hand or the chest), the confetti of a celebration, the spine and the legs
BODY_FROM = ("tail", "acc_ear", "thanks_heart", "confetti", "spine", "hip", "leg", "thigh", "shin", "foot")
PROP = re.compile(r"prop\d*_[LR]")
# the tracks of the head: the head and what rides it (the face's frame, the ears, the nose, the hair behind, the item
# on the head)
HEAD_TRACKS = ("head", "features", "ears", "nose", "back_hair", "headitem")


def label(part):
    """The name of a part on the screen (the label of an id not known: the id)."""
    if part in LABELS:
        return LABELS[part]
    kind, _, name = part.partition(":")
    if kind == "mark":
        return "기호 " + rig_pose.MARK_LABELS.get(name, name)
    if kind == "graphic":
        return "새 그림 " + name
    return part


def part_of_track(name):
    """The part a track of a motion (a bone, a part or a color role) belongs to; None for the held items' tracks
    (laid again for the arms as they move: motions.with_held)."""
    graphic = motion_graphics.GRAPHIC_PART.fullmatch(name)
    if graphic:
        return f"graphic:{graphic.group(1)}"
    if name in motion_edit.HELD:
        return None
    if name in MARK_OF:
        return f"mark:{MARK_OF[name]}"
    if name in MOUTH_EFFECT_PARTS:
        return "mouth"
    if name in EFFECT_PARTS:
        return "eyes"
    for side, tracks in motions.ARM_FRONT_TRACKS.items():
        if name in (f"upperarm_{side}", f"forearm_{side}", *tracks):
            return f"arm_{side}"
    if name == "root" or name.startswith(BODY_FROM) or PROP.fullmatch(name):
        return "body"
    if name in HEAD_TRACKS:
        return "head"
    return face_channels.region_of(name)


# the lids of a face that shows the brows' looks on them have lid shapes under the brows' names (face_channels:
# BROW_ON_LIDS), and are shown for them
LIDS = "lids"
BROW_ON_LIDS = "brow_"


def part_of_key(key, lids_for_brows=False):
    """The part a track (a key as _tracks gives it: name, kind, target) belongs to: part_of_track's, but the brows'
    looks on the lids (a lid shape under a brow's name) are the brows', and the lids' being shown too when the lids have
    no shape but those (`lids_for_brows`)."""
    name, kind, target = key
    if name == LIDS and ((kind == "morph" and target.startswith(BROW_ON_LIDS))
                         or (kind == "opacity" and lids_for_brows)):
        return "brows"
    return part_of_track(name)


def brows_alone_on_lids(*tracks):
    """Whether the lids of these motions (their tracks as _tracks gives them) have no shape but the brows' looks: then
    their being shown is the brows'."""
    return all(target.startswith(BROW_ON_LIDS) for t in tracks for name, kind, target in t
               if name == LIDS and kind == "morph")


def known(part, groups=False):
    """Whether `part` is a part id: one of FIXED, `mark:<mark>` (rig_pose.MARK_CLIPS) or `graphic:<name>` (a name as
    motion_graphics.NAME), and with `groups` one of GROUPS too."""
    if not isinstance(part, str):
        return False
    if part in FIXED or (groups and part in GROUPS):
        return True
    kind, _, name = part.partition(":")
    return (kind == "mark" and name in rig_pose.MARK_CLIPS) or (
        kind == "graphic" and motion_graphics.NAME.fullmatch(name) is not None)


def in_scope(part, scope):
    """Whether a part is in a scope (a list of part ids and groups): a mark or a graphic by its own id or its group."""
    group = part.partition(":")[0]
    return part in scope or (group in GROUPS and group in scope)


# how far a track may be from the other motion's before the part counts as changed (rotate: degrees, translate: px,
# scale: %, morph: weight, opacity: 0..100, tint: amount)
THRESHOLD = {"rotate": 2.0, "translate": 1.5, "scale": 3.0, "morph": 0.05, "opacity": 5.0, "tint": 0.05}
POINTS = 60   # the motions are compared at POINTS + 1 points of their length, 0 to 1


def _rest(name, kind):
    """The value of a track that a motion has not got: a bone at 0, 0 / 0 / 100, 100, a shape weight and a tint at 0,
    a part as shown at rest (face_channels.rest_opacity)."""
    if kind == "opacity":
        return np.full(1, float(face_channels.rest_opacity(name)))
    return {"translate": np.zeros(2), "scale": np.full(2, 100.0)}.get(kind, np.zeros(1))


def _tracks(m):
    """{(name, kind, target): Track} of every track of a motion: a bone's translate, rotate and scale (the ones it
    moves), a morph's target, an opacity, a tint. name: the bone, the part or the color role."""
    out = {}
    for bone, bm in m.bones.items():
        out.update({(bone, kind, ""): getattr(bm, kind) for kind in ("translate", "rotate", "scale")
                    if getattr(bm, kind) is not None})
    for part, targets in m.morphs.items():
        out.update({(part, "morph", target): track for target, track in targets.items()})
    out.update({(part, "opacity", ""): track for part, track in m.opacity.items()})
    out.update({(role, "tint", ""): track for role, (_, track) in m.tints.items()})
    return out


def _values(track, rest, frames, at):
    """{frame: value} of a track (rest when it has none) at the given frames of a motion `frames` long."""
    return {f: rest if track is None else np.atleast_1d(np.asarray(track.value(f), float))
            for f in {min(max(f, 0), frames) for f in at}}


def _differs(key, a, b, a_frames, b_frames):
    """Whether a track (key as _tracks gives it) of two motions (a Track or None) differs by more than its kind's
    threshold at any of the points; a point is compared with the nearest of the other's values a frame either side
    of it (a shift of a frame is no change)."""
    name, kind, _ = key
    rest = _rest(name, kind)
    points = range(POINTS + 1)
    fa = [round(i / POINTS * a_frames) for i in points]
    fb = [round(i / POINTS * b_frames) for i in points]
    va = _values(a, rest, a_frames, fa)
    vb = _values(b, rest, b_frames, [f + d for f in fb for d in (-1, 0, 1)])
    return any(min(float(np.max(np.abs(va[x] - vb[min(max(y + d, 0), b_frames)]))) for d in (-1, 0, 1))
               > THRESHOLD[kind] for x, y in zip(fa, fb))


def _canon(pieces):
    """A graphic's pieces as text, to tell whether two are the same (a tuple is a list; a numpy number a number)."""
    return json.dumps(pieces, sort_keys=True, default=float)


def changed_parts(before, after):
    """The parts the second motion differs from the first in, FIXED's order and then the marks and the new graphics by
    name. Compared as made: the tracks at 61 points of the motions' length (a small difference or a shift of a frame is
    no change; a track only one has is compared with rest; each of its part: part_of_key), the new graphics by their
    shapes."""
    parts = set()
    a_tracks, b_tracks = _tracks(before), _tracks(after)
    brows_lids = brows_alone_on_lids(a_tracks, b_tracks)
    for key in {**a_tracks, **b_tracks}:
        part = part_of_key(key, brows_lids)
        if part is not None and part not in parts and _differs(
                key, a_tracks.get(key), b_tracks.get(key), before.frames, after.frames):
            parts.add(part)
    old = {g["name"]: _canon(g["pieces"]) for g in before.graphics or []}
    new = {g["name"]: _canon(g["pieces"]) for g in after.graphics or []}
    parts |= {f"graphic:{name}" for name in {*old, *new} if old.get(name) != new.get(name)}
    marks = sorted(p for p in parts if p.startswith("mark:"))
    graphics = sorted(p for p in parts if p.startswith("graphic:"))
    return [p for p in FIXED if p in parts] + marks + graphics


def _no_gestures(edit, base):
    """The motion of a cleaned edit layer built without its gestures."""
    return motion_edit.build({**edit, "gestures": []}, base, "compared")


def edit_changed_parts(compared, motion, edit, previous, base):
    """The parts a made motion (built from its cleaned edit layer `edit` over `base`) changed from the one it is
    compared with (`compared`: built from `previous`, a draft's cleaned layer, or the base itself when previous is
    None), as revert_part puts them back: the tracks as changed_parts compares them but for the gestures', and the body
    when the layers' gestures differ (a gesture turns the head and the arms too: those are the gesture's, put back with
    the body). Layers with no gestures: changed_parts of the two motions."""
    mine, theirs = edit.get("gestures") or [], (previous or {}).get("gestures") or []
    if not mine and not theirs:
        return changed_parts(compared, motion)
    before = _no_gestures(previous, base) if theirs else compared
    parts = set(changed_parts(before, _no_gestures(edit, base) if mine else motion))
    if mine != theirs:
        parts.add("body")
    return [p for p in FIXED if p in parts] + sorted(p for p in parts if p.startswith("mark:")) + \
        sorted(p for p in parts if p.startswith("graphic:"))


# ---- one part put back

FACE = face_channels.REGIONS
EXPR = face_channels.EXPR
SKIN = face_channels.SKIN
# how far the keys a part is put back with may be from the two layers' own curves (a pose's values; the arms: degrees),
# well within what changed_parts counts as a change (a feeling's brows grow over a pull of 0.08, EXPR_BROW_SHOW: 0.01
# off a weight showed 5% of their size). A moving stretch is keyed about every frame then
CLOSE = {"pose": 0.002, "arms": 0.5}


def _holds(region):
    """The regions of a feeling's weight a face region holds: its own, and for the cheeks the skin's color too
    (face_channels.REGION_OF: the skin is the cheeks')."""
    return (region, SKIN) if region == "cheeks" else (region,)


def _region_pose(pose, region):
    """The entries of a pose that a face region has: its channels and its feelings' weight on it, a feeling on the
    whole face ("expr:x") as "expr:x@<region>" where the pose has no own one there (face_channels.controls)."""
    out, whole = {}, {}
    for name, v in pose.items():
        if name.startswith(EXPR):
            feeling, at, r = name[len(EXPR):].partition("@")
            if not at:
                whole[feeling] = v
            elif r in _holds(region):
                out[name] = v
        elif face_channels.region_of(name) == region:
            out[name] = v
    for feeling, v in whole.items():
        for r in _holds(region):
            out.setdefault(f"{EXPR}{feeling}@{r}", v)
    return out


def _pose_without(pose, region):
    """A pose without a face region's entries: a feeling on the whole face ("expr:x") kept on the other regions (and
    on the skin's color but for the cheeks) as "expr:x@<region>", one the pose has there already as it is."""
    gone = _holds(region)
    out, whole = {}, {}
    for name, v in pose.items():
        if name.startswith(EXPR):
            feeling, at, r = name[len(EXPR):].partition("@")
            if not at:
                whole[feeling] = v
            elif r not in gone:
                out[name] = v
        elif face_channels.region_of(name) != region:
            out[name] = v
    for feeling, v in whole.items():
        for r in (*FACE, SKIN):
            if r not in gone:
                out.setdefault(f"{EXPR}{feeling}@{r}", v)
    return out


def _merged(new, frames, prev, prev_frames, keep, take, value, ease, close):
    """[(frame, values, the key whose ease comes into it)]: keep(the new keys' values) with take(the previous keys'
    values), each read as its keys ease into one another (motion_edit._sample: on a key its value as it is), keyed at
    the frames of both (within the new length; the ease there the new key's, else the previous one's). One ease
    over the stretch between two keys cannot follow both layers' curves, so a key is added where the keys made are
    furthest from them until none is more than `close` off (its ease the next key's)."""
    a = motion_edit._sample(new, frames, value, ease)
    b = motion_edit._sample(prev, prev_frames, value, ease)
    rest = lambda d: {n: v for n, v in d.items() if abs(v) > 1e-9}  # noqa: E731 (a name at rest: left out)
    want = [{**rest(keep(a[f])), **(rest(take(b[f])) if f <= prev_frames else {})} for f in range(frames + 1)]
    at = {k["frame"]: k for k in prev if k["frame"] <= frames} | {k["frame"]: k for k in new}
    gap = lambda x, y: max([abs(x.get(n, 0.0) - y.get(n, 0.0)) for n in {*x, *y}] + [0.0])  # noqa: E731
    while True:
        made = [{"frame": f, "values": want[f], "key": at[f]} for f in sorted(at)]
        got = motion_edit._sample(made, frames, lambda k: k["values"], lambda k: ease(k["key"]))
        worst = max(range(frames + 1), key=lambda f: gap(got[f], want[f]))
        if gap(got[worst], want[worst]) <= close:
            return [(k["frame"], k["values"], k["key"]) for k in made]
        at[worst] = next((at[f] for f in sorted(at) if f > worst), {})


def _drop_part(name, base):
    """The part a dropped name of the base is of: a graphic of the base by its name, a track by part_of_track."""
    if base is not None and any(g["name"] == name for g in base.graphics or []):
        return f"graphic:{name}"
    return part_of_track(name)


def revert_part(edit, part, previous, base):
    """A cleaned edit layer with one part (FIXED, "mark:x" or "graphic:x") put back as it was before: as the
    previous draft's cleaned layer has it, or as the base (or rest) has it when previous is None (the layer's drop of
    the part's tracks given back). Not cleaned: the caller runs motion_edit.clean_edit on it.

    A face region: its channels and its feelings' weight on it out of every key (a feeling on the whole face split
    over the other regions, face_channels.controls), and the previous draft's there at the frames of both layers'
    keys; the eyes take the eye effects, the mouth the mouth's (MOUTH_EFFECTS). An arm: its two angles the same way.
    The body: the gestures. A mark or a graphic: the entries of that name."""
    out = copy.deepcopy(edit)
    prev = previous or {}
    out["drop"] = [d for d in edit.get("drop") or [] if _drop_part(d, base) != part] + \
        [d for d in prev.get("drop") or [] if _drop_part(d, base) == part and d not in edit.get("drop", [])]
    take = lambda field, mine: [copy.deepcopy(x) for x in prev.get(field) or [] if mine(x)]  # noqa: E731
    kind, _, name = part.partition(":")
    if part in FACE:
        if previous is None:
            for k in out["keys"]:
                k["pose"] = _pose_without(k["pose"], part)
        else:
            of_key, ease = (lambda k: k["pose"]), (lambda k: EASES[k.get("ease", "inout")])
            out["keys"] = [{"frame": f, "pose": pose, "ease": k.get("ease", "inout")} for f, pose, k in _merged(
                edit["keys"], edit["frames"], previous["keys"], previous["frames"],
                lambda p: _pose_without(p, part), lambda p: _region_pose(p, part), of_key, ease, CLOSE["pose"])]
        if part in ("eyes", "mouth"):
            mouths = lambda x: (x["name"] in MOUTH_EFFECTS) == (part == "mouth")  # noqa: E731
            out["effects"] = [x for x in out.get("effects") or [] if not mouths(x)] + take("effects", mouths)
    elif part in ("arm_L", "arm_R"):
        side = part[-1]
        mine = [k for k in motion_edit.ARMS if k.endswith(side)]
        if previous is None:
            out["arms"] = [{n: v for n, v in a.items() if n not in mine} for a in out.get("arms") or []]
        else:
            values = lambda a: {n: a.get(n, 0.0) for n in motion_edit.ARMS}  # noqa: E731
            out["arms"] = [{"frame": f, **v} for f, v, _ in _merged(
                edit.get("arms") or [], edit["frames"], previous.get("arms") or [], previous["frames"],
                lambda v: {n: x for n, x in v.items() if n not in mine},
                lambda v: {n: x for n, x in v.items() if n in mine}, values, lambda a: EASE_IN_OUT, CLOSE["arms"])]
    elif part == "body":
        out["gestures"] = take("gestures", lambda x: True)
    elif kind == "mark":
        out["marks"] = [x for x in out.get("marks") or [] if x["name"] != name] + \
            take("marks", lambda x: x["name"] == name)
    elif kind == "graphic":
        out["graphics"] = [g for g in out.get("graphics") or [] if g["name"] != name] + \
            take("graphics", lambda g: g["name"] == name)
    else:
        raise ValueError(f"모르는 부위: {part}")
    return out
