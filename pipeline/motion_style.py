"""The style check of a made motion (모션 만들기): does it still look like one set with the motions there are?

A made motion is warned when it moves a bone further than any motion there is moves it (more than MOVE_FACTOR
times), when a shape or a part changes in one frame by more than the motions do, or when the face comes in or goes
back to rest quicker than the quickest of them. The ranges are read off motions.ALL, not set by hand: a new motion
widens them. A warning only says so (in Korean, for the designer): nothing is fixed here.

The ranges (style_ranges), measured at every frame of every motion:
  move / turn  bone -> the most its translate (px) / rotate (degrees) is from rest in any motion (the larger of the
               two sides for a bone with a left and a right: _L, _R)
  weight_step  part -> target -> the most a shape weight changes between two frames
  opacity_step part -> the most a part's opacity changes between two frames
  in / out     the fewest frames from the first frame to face_span[0], and from face_span[1] to the last
"""
import functools

import numpy as np

import expressions
import face_channels as fc
import motions
import rig_pose

MOVE_FACTOR = 1.25   # a bone may move and turn this much beyond the most any motion does
WEIGHT_STEP = 0.35   # a shape weight changes by at most this much between two frames (or as far as a motion does it)
OPACITY_STEP = 50.0  # a part's opacity changes by at most this much between two frames (or as far as a motion does it)


def _switched_whole():
    """The parts that are switched whole in a frame on purpose, so a jump of their opacity is no jump on the screen:
    the plates the face rules switch (lids, the eyes' swaps, the brows' cartoon plates, the lower lids, the drawn
    teeth), the comic marks that pop in, and the arm's copies in front of the body (their shape or size grows in)."""
    marks = {part for _, parts in rig_pose.MARK_CLIPS.values() for part in parts}
    arms = {part for copies in motions.ARM_FRONT_TRACKS.values() for part in copies}
    face = {fc.EXPR_BROWS, fc.EXPR_RIDGE, "lower_lids", "drawn_teeth"}
    return frozenset(expressions.LIDDED | expressions.SWAPPED | face | marks | arms)


SWITCHED_WHOLE = _switched_whole()
# the shapes that change in one frame when the eyes swap to "^ ^" arcs (eye_smile past half, face_channels.controls):
# the drawn lids lift away and the lower lids' shape goes in the frame the arcs come
EYE_SWAP_SHAPES = frozenset({("lids", "open"), ("lower_lids", "smile")})


def _frames(track, frames):
    """The track's value at every frame 0..frames, as an array (one row per frame)."""
    return np.array([np.asarray(track.value(f), float) for f in range(frames + 1)])


def _bone_reach(m):
    """{bone: (the most it moves from rest in px, the most it turns in degrees)} in a motion."""
    out = {}
    for bone, bm in m.bones.items():
        move = turn = 0.0
        if bm.translate is not None:
            v = _frames(bm.translate, m.frames)
            move = float(np.hypot(v[:, 0], v[:, 1]).max())
        if bm.rotate is not None:
            turn = float(np.abs(_frames(bm.rotate, m.frames)).max())
        out[bone] = (move, turn)
    return out


def _steps(m):
    """(weight steps {(part, target): (change, frame)}, opacity steps {part: (change, frame)}): the largest change
    between two frames of each track, and the frame it ends at."""
    def largest(track):
        d = np.abs(np.diff(_frames(track, m.frames)))
        return (float(d.max()), int(d.argmax()) + 1) if d.size else (0.0, 0)
    weights = {(part, target): largest(tr) for part, ts in m.morphs.items() for target, tr in ts.items()}
    opacity = {part: largest(tr) for part, tr in m.opacity.items()}
    return weights, opacity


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
    move, turn, weight, opacity, on, off = {}, {}, {}, {}, [], []
    for make in motions.ALL:
        m = make()
        for bone, (mv, tn) in _bone_reach(m).items():
            move[bone], turn[bone] = max(move.get(bone, 0.0), mv), max(turn.get(bone, 0.0), tn)
        weights, opacities = _steps(m)
        for (part, target), (d, _) in weights.items():
            row = weight.setdefault(part, {})
            row[target] = max(row.get(target, 0.0), d)
        for part, (d, _) in opacities.items():
            opacity[part] = max(opacity.get(part, 0.0), d)
        if m.face_span:
            on.append(m.face_span[0])
            off.append(m.frames - m.face_span[1])
    return {"move": {b: v for b, v in _mirrored(move).items() if v > 0},
            "turn": {b: v for b, v in _mirrored(turn).items() if v > 0},
            "weight_step": weight, "opacity_step": opacity, "in": min(on), "out": min(off)}


def style_warnings(m, ranges=None):
    """What a made motion does past the style of the motions there are, one line each in Korean; [] when it sits
    inside. A bone no motion moves has nothing to be compared with and is left alone."""
    ranges = ranges or style_ranges()
    warnings = []
    for bone, (mv, tn) in _bone_reach(m).items():
        for value, seen, unit, what in ((mv, ranges["move"].get(bone), "px", "이동"),
                                        (tn, ranges["turn"].get(bone), "°", "회전")):
            if seen and value > MOVE_FACTOR * seen:
                warnings.append(f"{bone} {what} {value:.0f}{unit}: 기존 모션 최대 {seen:.0f}{unit}의 {value / seen:.1f}배")
    weights, opacities = _steps(m)
    for (part, target), (d, f) in weights.items():
        limit = max(WEIGHT_STEP, ranges["weight_step"].get(part, {}).get(target, 0.0))
        if round(d, 2) > round(limit, 2) and (part, target) not in EYE_SWAP_SHAPES:  # (as it reads in the warning)
            warnings.append(f"급변: {part}의 {target} 모양이 {f - 1}→{f}프레임 사이에 {d:.2f} 변함 (기준 {limit:.2f})")
    for part, (d, f) in opacities.items():
        limit = max(OPACITY_STEP, ranges["opacity_step"].get(part, 0.0))
        if round(d) > round(limit) and part not in SWITCHED_WHOLE:
            warnings.append(f"급변: {part} 투명도가 {f - 1}→{f}프레임 사이에 {d:.0f} 변함 (기준 {limit:.0f})")
    if m.face_span:
        on, off = m.face_span[0], m.frames - m.face_span[1]
        if on < ranges["in"]:
            warnings.append(f"들어감이 {on}프레임: 기존 모션은 가장 빨라도 {ranges['in']}프레임")
        if off < ranges["out"]:
            warnings.append(f"돌아옴이 {off}프레임: 기존 모션은 가장 빨라도 {ranges['out']}프레임")
    return warnings
