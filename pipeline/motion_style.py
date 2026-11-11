"""The style check of a made motion (모션 만들기): does it still look like one set with the motions there are?

A made motion is warned when it moves a bone further, or faster in one frame, than any motion there is moves it (more
than MOVE_FACTOR times), when a shape or a part changes in one frame by more than the motions do, or when the face
comes in or goes back to rest quicker than the quickest of them. The ranges are read off motions.ALL, not set by
hand: a new motion widens them. A warning only says so (in Korean, for the designer): nothing is fixed here.
The graphics a made motion draws for itself are measured against the existing marks in motion_graphics
(graphic_warnings), and their lines come last.

The ranges (style_ranges), measured at every frame of every motion:
  move / turn            bone -> the most its translate (px) / rotate (degrees) is from rest in any motion
  move_step / turn_step  bone -> the most its translate (px) / rotate (degrees) changes between two frames
                         (the larger of the two sides for a bone with a left and a right: _L, _R)
  weight_step            part -> target -> the most a shape weight changes between two frames
  opacity_step           part -> the most a part's opacity changes between two frames
  in / out               the fewest frames from the first frame to face_span[0], and from face_span[1] to the last
"""
import functools

import numpy as np

import expressions
import face_channels as fc
import motion_graphics
import motions
import rig_pose

MOVE_FACTOR = 1.25   # a bone may move, turn and step this much beyond the most any motion does
WEIGHT_STEP = 0.35   # a shape weight changes by at most this much between two frames (or as far as a motion does it)
OPACITY_STEP = 50.0  # a part's opacity changes by at most this much between two frames (or as far as a motion does it)
BONE_KINDS = ("move", "turn", "move_step", "turn_step")
BONE_WARNINGS = {
    "move": "{bone} 이동 {v:.0f}px: 기존 모션 최대 {seen:.0f}px의 {r:.1f}배",
    "turn": "{bone} 회전 {v:.0f}°: 기존 모션 최대 {seen:.0f}°의 {r:.1f}배",
    "move_step": "{bone} 한 프레임에 너무 빨리 움직임: 이동 {v:.1f}px (기존 모션 최대 {seen:.1f}px)",
    "turn_step": "{bone} 한 프레임에 너무 빨리 움직임: 회전 {v:.1f}° (기존 모션 최대 {seen:.1f}°)"}


def _switched_whole():
    """The parts that are switched whole in a frame on purpose, so a jump of their opacity is no jump on the screen:
    the plates the face rules switch (lids, the eyes' swaps, the brows' cartoon plates, the lower lids, the drawn
    teeth), the comic marks that pop in, and the arm's copies in front of the body (their shape or size grows in)."""
    arms = {part for copies in motions.ARM_FRONT_TRACKS.values() for part in copies}
    face = {fc.EXPR_BROWS, fc.EXPR_RIDGE, "lower_lids", "drawn_teeth"}
    return frozenset(expressions.LIDDED | expressions.SWAPPED | face | MARK_PARTS | arms)


# the comic marks' parts (their bones are named as they are): a mark comes in hidden, its bone going from rest to its
# place in the frame it starts to show (and back as it goes), which is no quick move on the screen
MARK_PARTS = frozenset(part for _, parts in rig_pose.MARK_CLIPS.values() for part in parts)
SWITCHED_WHOLE = _switched_whole()
# the shapes that change in one frame when the eyes swap to "^ ^" arcs (eye_smile past half, face_channels.controls):
# the drawn lids lift away and the lower lids' shape goes in the frame the arcs come
EYE_SWAP_SHAPES = frozenset({("lids", "open"), ("lower_lids", "smile")})
# the parts that take the mouth's shapes (face_channels.REGION_OF): a shut shape (fc.SHUT_SHAPES) of these falling in
# the frame an open one rises is a yield (the disgust's flat mouth giving way as the mouth opens), not a cut
MOUTH_PARTS = frozenset({"mouth", "tongue", "teeth"})


def _frames(track, frames):
    """The track's value at every frame 0..frames, as an array (one row per frame)."""
    return np.array([np.asarray(track.value(f), float) for f in range(frames + 1)])


def _bone_moves(m):
    """{bone: {kind of BONE_KINDS: the most}} in a motion: how far it moves (px) and turns (degrees) from rest, and how
    far it moves and turns between two frames."""
    out = {}
    for bone, bm in m.bones.items():
        row = dict.fromkeys(BONE_KINDS, 0.0)
        if bm.translate is not None:
            v = _frames(bm.translate, m.frames)
            row["move"] = float(np.hypot(v[:, 0], v[:, 1]).max())
            row["move_step"] = float(np.hypot(*np.diff(v, axis=0).T).max()) if len(v) > 1 else 0.0
        if bm.rotate is not None:
            v = _frames(bm.rotate, m.frames)
            row["turn"] = float(np.abs(v).max())
            row["turn_step"] = float(np.abs(np.diff(v)).max()) if len(v) > 1 else 0.0
        out[bone] = row
    return out


def _largest(change):
    """(the largest change, the frame it ends at) of an array of changes between two frames."""
    return (float(change.max()), int(change.argmax()) + 1) if change.size else (0.0, 0)


def _weight_steps(m):
    """{(part, target): (change, frame)}: the largest change of each shape weight between two frames, and the frame it
    ends at. A shut mouth shape falling in a frame an open one rises (MOUTH_PARTS) is a yield, left out."""
    out = {}
    for part, shapes in m.morphs.items():
        diffs = {target: np.diff(_frames(track, m.frames)) for target, track in shapes.items()}
        opens = [d > 1e-6 for t, d in diffs.items() if t not in fc.SHUT_SHAPES and t != "out"]
        coming = np.any(opens, axis=0) if part in MOUTH_PARTS and opens else None
        for target, d in diffs.items():
            change = np.abs(d)
            if coming is not None and target in fc.SHUT_SHAPES:
                change = np.where((d < 0) & coming, 0.0, change)
            out[(part, target)] = _largest(change)
    return out


def _opacity_steps(m):
    """{part: (change, frame)}: the largest change of each part's opacity between two frames, and the frame it ends at."""
    return {part: _largest(np.abs(np.diff(_frames(track, m.frames)))) for part, track in m.opacity.items()}


def _mirrored(reach):
    """A bone's other side shares its range: a left hand held under the chin turns the elbow as far as the right
    one does in the motions that have it."""
    out = {}
    for bone, v in reach.items():
        sided = bone[-2:] in ("_L", "_R")
        out[bone] = max(v, reach.get(bone[:-1] + ("R" if bone[-1] == "L" else "L"), 0.0)) if sided else v
    return out


@functools.cache
def style_ranges():
    """The ranges of the motions there are (motions.ALL), computed once. The result is shared: do not change it."""
    bones, weight, opacity, on, off = {k: {} for k in BONE_KINDS}, {}, {}, [], []
    for make in motions.ALL:
        m = make()
        for bone, row in _bone_moves(m).items():
            for kind, v in row.items():
                bones[kind][bone] = max(bones[kind].get(bone, 0.0), v)
        for (part, target), (d, _) in _weight_steps(m).items():
            row = weight.setdefault(part, {})
            row[target] = max(row.get(target, 0.0), d)
        for part, (d, _) in _opacity_steps(m).items():
            opacity[part] = max(opacity.get(part, 0.0), d)
        if m.face_span:
            on.append(m.face_span[0])
            off.append(m.frames - m.face_span[1])
    return {**{kind: {b: v for b, v in _mirrored(reach).items() if v > 0} for kind, reach in bones.items()},
            "weight_step": weight, "opacity_step": opacity, "in": min(on), "out": min(off)}


def style_warnings(m, ranges=None, sized=frozenset()):
    """What a made motion does past the style of the motions there are, one line each in Korean; [] when it sits
    inside. A bone no motion moves has nothing to be compared with and is left alone. `sized`: the graphics whose size
    the brief chose (motion_graphics.graphic_warnings)."""
    ranges = ranges or style_ranges()
    warnings = []
    for bone, row in _bone_moves(m).items():
        for kind in BONE_KINDS:
            seen = ranges[kind].get(bone)
            if kind.endswith("_step") and bone in MARK_PARTS:
                continue
            if seen and row[kind] > MOVE_FACTOR * seen:
                warnings.append(BONE_WARNINGS[kind].format(bone=bone, v=row[kind], seen=seen, r=row[kind] / seen))
    for (part, target), (d, f) in _weight_steps(m).items():
        limit = max(WEIGHT_STEP, ranges["weight_step"].get(part, {}).get(target, 0.0))
        if round(d, 2) > round(limit, 2) and (part, target) not in EYE_SWAP_SHAPES:  # (as it reads in the warning)
            warnings.append(f"급변: {part}의 {target} 모양이 {f - 1}→{f}프레임 사이에 {d:.2f} 변함 (기준 {limit:.2f})")
    for part, (d, f) in _opacity_steps(m).items():
        if motion_graphics.graphic_of(part, m.graphics or []) is not None:
            continue  # (a drawn graphic's piece: cleaning keeps it from popping, its blinking is graphic_warnings')
        limit = max(OPACITY_STEP, ranges["opacity_step"].get(part, 0.0))
        if round(d) > round(limit) and part not in SWITCHED_WHOLE:
            warnings.append(f"급변: {part} 투명도가 {f - 1}→{f}프레임 사이에 {d:.0f} 변함 (기준 {limit:.0f})")
    if m.face_span:
        on, off = m.face_span[0], m.frames - m.face_span[1]
        if on < ranges["in"]:
            warnings.append(f"들어감이 {on}프레임: 기존 모션은 가장 빨라도 {ranges['in']}프레임")
        if off < ranges["out"]:
            warnings.append(f"돌아옴이 {off}프레임: 기존 모션은 가장 빨라도 {ranges['out']}프레임")
    return warnings + motion_graphics.graphic_warnings(m, sized)
