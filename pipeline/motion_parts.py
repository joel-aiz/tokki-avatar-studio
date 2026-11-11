"""The parts of a made motion: which part (an eye, a mouth, an arm, a mark, a new graphic...) each of its tracks
belongs to, and which parts two motions differ in. The motion maker's brief names the parts to change; what the make
changed outside them is listed by these parts.

A part is one of FIXED, `mark:<mark>` (rig_pose.MARK_CLIPS) or `graphic:<graphic>` (a made motion's own new graphic).
GROUPS are only scope ids: `mark` stands for every mark, `graphic` for every new graphic.
"""
import json
import re

import numpy as np

import face_channels
import motion_edit
import motion_graphics
import motions
import rig_pose

FIXED = ("eyes", "brows", "mouth", "cheeks", "head", "arm_L", "arm_R", "body")
GROUPS = ("mark", "graphic")

LABELS = {"eyes": "눈", "brows": "눈썹", "mouth": "입", "cheeks": "볼", "head": "고개", "arm_L": "팔 왼쪽",
          "arm_R": "팔 오른쪽", "body": "몸"}

# the parts a mark plays as (one that several marks play: the first of MARK_CLIPS), and those of the eye effects
MARK_OF = {part: mark for mark, (_, parts) in reversed(list(rig_pose.MARK_CLIPS.items())) for part in parts}
EFFECT_PARTS = {part for _, parts, _, _ in rig_pose.EFFECTS.values() for part in parts}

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
    no change; a track only one has is compared with rest), the new graphics by their shapes."""
    parts = set()
    a_tracks, b_tracks = _tracks(before), _tracks(after)
    for key in {**a_tracks, **b_tracks}:
        part = part_of_track(key[0])
        if part is not None and part not in parts and _differs(
                key, a_tracks.get(key), b_tracks.get(key), before.frames, after.frames):
            parts.add(part)
    old = {g["name"]: _canon(g["pieces"]) for g in before.graphics or []}
    new = {g["name"]: _canon(g["pieces"]) for g in after.graphics or []}
    parts |= {f"graphic:{name}" for name in {*old, *new} if old.get(name) != new.get(name)}
    marks = sorted(p for p in parts if p.startswith("mark:"))
    graphics = sorted(p for p in parts if p.startswith("graphic:"))
    return [p for p in FIXED if p in parts] + marks + graphics
