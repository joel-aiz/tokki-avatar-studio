"""Motion definitions in terms of bone names only (no output format here)."""
import math

from rig_model import EASE_IN_OUT as EASE, LINEAR, BoneMotion, Motion, Track

TAIL_SAMPLE_STEP = 2
ANGER_RED = "#FF3B2F"
MOUTH_DARK = "#2A1414"  # inside of a wide open mouth
LOVE_PINK = "#FF5C8A"


def idle(fps=30, frames=90):
    """3 s loop. Frame 0 is the rest pose."""

    def tail0(f):
        return 6 * math.sin(2 * math.pi * f / frames)

    def tail1(f):
        # peaks at 120 deg instead of 90 (lags behind tail0) and is 0 at frame 0
        p = 2 * math.pi * f / frames
        return 12 * (math.sin(p) - 0.5 * math.sin(2 * p)) / 1.299

    m = Motion("idle", fps, frames)
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (45, [100, 101.5]), (90, [100, 100])]))
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (23, 2.5), (45, 0), (68, -2.5), (90, 0)]))
    m.bones["eyes"] = BoneMotion(scale=Track([(0, [100, 100]), (60, [100, 100]), (63, [100, 8]),
                                              (66, [100, 100]), (90, [100, 100])]))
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

    The mouth morphs toward its "open" target (flat top under the upper teeth,
    round bottom); openness is the blend weight.
    """
    m = Motion("talk", fps, frames)
    # (frame, openness 0..1): phrase 1, pause, phrase 2, pause, phrase 3
    syllables = [(0, 0), (4, 0.8), (8, 0.3), (11, 1.0), (15, 0.2), (18, 0.7), (22, 0), (30, 0),
                 (34, 0.9), (38, 0.4), (41, 0.8), (45, 0.1), (48, 1.0), (52, 0.3), (56, 0.6), (60, 0),
                 (66, 0), (70, 0.7), (74, 0.2), (78, 0.9), (83, 0.3), (90, 0)]
    m.morphs["mouth"] = {"open": Track(syllables)}
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (11, -1.5), (22, 0.5), (34, -1), (48, 1.5),
                                               (60, 0), (72, -1.5), (90, 0)]))
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (45, [100, 101]), (90, [100, 100])]))
    m.bones["eyes"] = BoneMotion(scale=Track([(0, [100, 100]), (26, [100, 100]), (29, [100, 8]),
                                              (32, [100, 100]), (90, [100, 100])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (30, 4), (60, -4), (90, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (40, 7), (70, -7), (90, 0)]))
    m.check_frames = [0, 11, 29, 48, 56, 78]
    return m


def smile(fps=30, frames=60):
    """2 s loop: from the rest face into a big grin and back.

    Grin: mouth morphs to a wide open smile, the eyes close like a blink and turn
    into "^ ^" arcs, cheeks rise, the head tilts, the body bounces twice as in a
    giggle, the tail wags fast.
    """
    m = Motion("smile", fps, frames)
    on, off = 10, 50  # expression fully on between these frames
    m.morphs["mouth"] = {"smile": Track([(0, 0), (on, 1), (off, 1), (frames, 0)])}

    # eyes: blink closed (2-6), swap to arcs at 6, arcs grow in; reverse at the end
    closed, reopen = 6, off
    m.bones["eyes"] = BoneMotion(scale=Track([(0, [100, 100]), (2, [100, 100]), (closed, [100, 10]),
                                              (reopen, [100, 10]), (reopen + 4, [100, 100]),
                                              (frames, [100, 100])]))
    visible = Track([(0, 100), (closed - 1, 100), (closed, 0), (reopen, 0), (reopen + 1, 100), (frames, 100)],
                    [LINEAR] * 5)
    m.opacity["eye"] = m.opacity["eye_pupil"] = visible
    m.opacity["eye_arcs"] = Track([(0, 0), (closed - 1, 0), (closed, 100), (reopen, 100), (reopen + 1, 0),
                                   (frames, 0)], [LINEAR] * 5)
    m.bones["eye_arcs"] = BoneMotion(scale=Track([(0, [100, 30]), (closed - 1, [100, 30]), (on - 1, [100, 100]),
                                                  (reopen - 1, [100, 100]), (reopen + 1, [100, 30]),
                                                  (frames, [100, 30])]))
    m.bones["cheeks"] = BoneMotion(
        translate=Track([(0, [0, 0]), (on, [0, -4]), (off, [0, -4]), (frames, [0, 0])]),
        scale=Track([(0, [100, 100]), (on, [112, 112]), (off, [112, 112]), (frames, [100, 100])]))
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (on, 4), (30, 3), (off, 4), (frames, 0)]))
    # giggle: two quick bounces while the grin is held
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (on, [100, 100]), (17, [101, 98.5]),
                                              (24, [100, 101]), (31, [101, 98.5]), (38, [100, 101]),
                                              (off, [100, 100]), (frames, [100, 100])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (8, 7), (16, -5), (24, 7), (32, -5),
                                               (40, 7), (48, -5), (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (11, 12), (19, -9), (27, 12), (35, -9),
                                               (43, 12), (51, -9), (frames, 0)]))
    m.check_frames = [0, 4, 7, 10, 30, 52]
    return m


def wave(fps=30, frames=60):
    """2 s loop: the free (screen-right) arm stays down, only the forearm comes up
    at the elbow and waves, then goes back down.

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
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (15, 8), (30, -6), (45, 8), (60, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (20, 14), (35, -10), (50, 12), (60, 0)]))
    m.check_frames = [0, 6, 12, 18, 24, 30, 48, 54]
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


def jitter(start, end, frames, amp, step=2):
    """Trembling: root translate flipping between -amp and +amp every `step` frames."""
    keys = [(0, [0, 0]), (start, [0, 0])]
    sign = 1
    for t in range(start + step, end, step):
        keys.append((t, [sign * amp, 0]))
        sign = -sign
    keys += [(end, [0, 0]), (frames, [0, 0])]
    return Track(keys, [LINEAR] * (len(keys) - 1))


def angry(fps=30, frames=60):
    """Lids slant down toward the nose, small pupils, frown, flushed cheeks,
    trembling with rage, hammer raised, tail stiff and up."""
    m = Motion("angry", fps, frames)
    on, off = 8, 50
    m.opacity["teeth"] = fade_out(1, frames - 1, frames)
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"angry": hold(on, off, frames, 1, 0)}
    m.morphs["mouth"] = {"frown": hold(on, off, frames, 1, 0)}
    m.morphs["eye_pupil"] = {"small": hold(on, off, frames, 0.36, 0)}  # ~80% size
    m.bones["cheeks"] = BoneMotion(scale=hold(on, off, frames, [122, 122], [100, 100]))
    # the face flushes red (eyelid plates share the skin color, so they follow)
    m.tints["skin"] = (ANGER_RED, hold(on, off, frames, 0.35, 0))
    m.tints["skin_shade"] = (ANGER_RED, hold(on, off, frames, 0.3, 0))
    m.bones["head"] = BoneMotion(rotate=hold(on, off, frames, -2, 0))
    m.bones["root"] = BoneMotion(translate=jitter(on + 4, off - 4, frames, 1.2))
    m.bones["forearm_L"] = BoneMotion(rotate=Track([(0, 0), (on, 50), (20, 42), (28, 52), (36, 42),
                                                    (off, 50), (frames, 0)]))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, -14, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, -10, 0))
    m.check_frames = [0, 5, 10, 30, 55]
    return m


def cry(fps=30, frames=90):
    """3 s of wailing: sad lids, tears well up in the eyes (wobbling water line,
    glossy pupils), an open oval mouth, a tear drop spills from one eye and then
    the other and runs down the cheek, sobbing, tail droops."""
    m = Motion("cry", fps, frames)
    on, off = 8, 80
    m.opacity["teeth"] = fade_out(1, frames - 1, frames)
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"sad": hold(on, off, frames, 1, 0)}
    wail = [(0, 0), (on, 1)] + [(t, 0.8 if i % 2 == 0 else 1) for i, t in enumerate(range(20, off, 10))]
    m.morphs["mouth"] = {"wail": Track(wail + [(off, 1), (frames, 0)])}
    # tears well up from the lower rim (bone pivots on the eyes' bottom) before
    # they spill, wobble while crying, and drain at the end
    m.opacity["tear_pool"] = show(2, frames - 6, frames)
    m.bones["tear_pool"] = BoneMotion(scale=Track(
        [(0, [100, 1]), (2, [100, 1]), (7, [100, 100]), (off, [100, 100]), (frames - 6, [100, 1]),
         (frames, [100, 1])]))
    wobble = [(0, 0)] + [(t, (i + 1) % 2) for i, t in enumerate(range(4, frames, 8))]
    if wobble[-1][0] != frames:
        wobble.append((frames, 0))
    m.morphs["tear_pool"] = {"wobble": Track(wobble)}
    m.opacity["tear_shine"] = show(4, frames - 5, frames)
    # tear drops, one per eye in turn: swell out of the pool (bone pivots at the
    # tip), hang for a moment, then run down the cheek, speeding up, and vanish
    # before the chin
    for i, start in enumerate((12, 40)):
        tear_drop(m, f"tear_drop_{i}", start, frames)
    sob = [(0, [100, 100]), (on, [100, 100])]
    for t in range(on + 6, off - 4, 10):
        sob += [(t, [100, 98.5]), (t + 4, [100, 100])]
    sob += [(off, [100, 100]), (frames, [100, 100])]
    m.bones["root"] = BoneMotion(scale=Track(sob))
    m.bones["head"] = BoneMotion(translate=hold(on, off, frames, [0, 3], [0, 0]))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 10, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 12, 0))
    m.check_frames = [0, 16, 24, 30, 54, 62]
    return m


def tear_drop(m, name, start, frames, swell=8, hang=6, fall=16):
    t_fall, t_end = start + swell + hang, start + swell + hang + fall
    m.opacity[name] = Track([(0, 0), (start - 1, 0), (start, 100), (t_end - 2, 100), (t_end, 0), (frames, 0)],
                            [LINEAR] * 5)
    m.bones[name] = BoneMotion(scale=Track([(0, [0, 0]), (start, [0, 0]), (start + swell, [100, 100]),
                                            (frames, [100, 100])]))
    m.morphs[name] = {"fall": Track([(0, 0), (t_fall, 0), (t_end, 1), (frames, 1)],
                                    [LINEAR, (0.5, 0.0, 0.85, 0.7), LINEAR])}


def love(fps=30, frames=90):
    """3 s in love: the pupils turn into softly beating hearts, a dreamy smile,
    the blush grows and the face flushes pink, the head sways side to side, the
    tail wags slowly."""
    m = Motion("love", fps, frames)
    on, off = 10, 80
    # heart eyes grow in (soft overshoot) and cover the pupils, then beat a gentle
    # "ba-dum" every 20 frames
    pop, gone = 6, off + 4
    m.opacity["eye_pupil"] = Track([(0, 100), (pop + 2, 100), (pop + 3, 0), (gone - 3, 0), (gone - 2, 100),
                                    (frames, 100)], [LINEAR] * 5)
    beat = [(0, [0, 0]), (pop, [0, 0]), (pop + 6, [110, 110]), (pop + 11, [100, 100])]
    for t in range(20, off - 15, 20):
        beat += [(t, [100, 100]), (t + 5, [110, 110]), (t + 10, [100, 100]), (t + 13, [105, 105]),
                 (t + 18, [100, 100])]
    beat += [(off, [100, 100]), (gone, [0, 0]), (frames, [0, 0])]
    for i in range(2):
        m.opacity[f"heart_eye_{i}"] = show(pop, gone, frames)
        m.bones[f"heart_eye_{i}"] = BoneMotion(scale=Track(beat))
    m.morphs["mouth"] = {"smile": hold(on, off, frames, 0.45, 0)}
    m.bones["cheeks"] = BoneMotion(
        translate=hold(on, off, frames, [0, -3], [0, 0]),
        scale=hold(on, off, frames, [122, 122], [100, 100]))
    m.tints["skin"] = (LOVE_PINK, hold(on, off, frames, 0.12, 0))
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (on, 4), (30, -3), (50, 4), (70, -3), (off, 1),
                                               (frames, 0)]))
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (45, [100, 101.5]), (frames, [100, 100])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (20, 6), (40, -4), (60, 6), (80, -4), (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (25, 10), (45, -7), (65, 10), (85, -5), (frames, 0)]))
    m.check_frames = [0, 8, 18, 30, 45, 60, 86]
    return m


def bored(fps=30, frames=90):
    """3 s of boredom: half-shut flat lids, pupils drifting lazily low, a small
    crooked open mouth, one slow heavy blink, a sigh, the head tilted and
    sagging, a gray scribble floating beside the head, tail flat."""
    m = Motion("bored", fps, frames)
    on, off = 10, 80
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"bored": hold(on, off, frames, 1, 0)}
    m.bones["eyes"] = BoneMotion(scale=Track([(0, [100, 100]), (38, [100, 100]), (44, [100, 10]),
                                              (48, [100, 10]), (55, [100, 100]), (frames, [100, 100])]))
    m.bones["pupils"] = BoneMotion(translate=Track([(0, [0, 0]), (on, [-3, 3]), (36, [-3, 3]), (60, [3, 3]),
                                                    (off, [3, 3]), (frames, [0, 0])]))
    # the mouth hangs a little open, then opens more for a sigh (inhale, long exhale)
    m.morphs["mouth"] = {"meh": Track([(0, 0), (on, 0.75), (58, 0.75), (63, 1), (72, 0.7), (off, 0.75),
                                       (frames, 0)])}
    m.bones["root"] = BoneMotion(scale=Track([(0, [100, 100]), (58, [100, 100]), (63, [100, 101.5]),
                                              (74, [100, 98.8]), (off, [100, 100]), (frames, [100, 100])]))
    m.bones["head"] = BoneMotion(rotate=hold(on + 4, off, frames, 5, 0),
                                 translate=hold(on + 4, off, frames, [0, 2], [0, 0]))
    # the scribble pops in, wobbles and bobs lazily, and pops out
    m.opacity["scribble"] = show(8, off + 5, frames)
    m.bones["scribble"] = BoneMotion(
        scale=Track([(0, [0, 0]), (8, [0, 0]), (14, [110, 110]), (18, [100, 100]), (off, [100, 100]),
                     (off + 5, [0, 0]), (frames, [0, 0])]),
        rotate=Track([(0, 0), (14, 0), (34, 7), (54, -5), (74, 6), (frames, 0)]),
        translate=Track([(0, [0, 0]), (14, [0, 0]), (34, [0, -3]), (54, [0, 2]), (74, [0, -2]), (frames, [0, 0])]))
    m.bones["tail0"] = BoneMotion(rotate=Track([(0, 0), (on, 8), (45, 5), (off, 8), (frames, 0)]))
    m.bones["tail1"] = BoneMotion(rotate=Track([(0, 0), (on, 10), (50, 6), (off, 10), (frames, 0)]))
    m.check_frames = [0, 10, 30, 46, 64, 86]
    return m


DIZZY_ORBIT = (125, 24, 30)  # stars' orbit around the halo: x, y radius (px), frames per turn


def dizzy(fps=30, frames=90):
    """3 s dizzy: spinning spiral eyes, a wobbly crooked open mouth with drool,
    stars circling the halo, the head and body sway around in circles, tail limp."""
    m = Motion("dizzy", fps, frames)
    on, off = 8, 80

    def env(f):
        """0 -> 1 around `on`, 1 -> 0 around `off` (smoothstep), for the sways."""
        a = min(max((f - on + 6) / 10, 0), 1) * min(max((off + 4 - f) / 10, 0), 1)
        return a * a * (3 - 2 * a)

    # spiral eyes replace the pupils: pop in and spin
    swap, gone = 6, off + 3
    m.opacity["eye_pupil"] = Track([(0, 100), (swap, 100), (swap + 1, 0), (gone, 0), (gone + 1, 100),
                                    (frames, 100)], [LINEAR] * 5)
    for i in range(2):
        m.opacity[f"spiral_{i}"] = show(swap + 1, gone, frames)
        m.bones[f"spiral_{i}"] = BoneMotion(
            scale=Track([(0, [40, 40]), (swap, [40, 40]), (swap + 5, [100, 100]), (frames, [100, 100])]),
            rotate=Track([(0, 0), (swap, 0), (gone, -1440), (frames, -1440)], [LINEAR] * 3))
    # mouth: crooked and open, wobbling; darker inside
    wob = [(0, 0), (on, 0.9)] + [(t, 0.75 if i % 2 == 0 else 1) for i, t in enumerate(range(on + 8, off, 8))]
    m.morphs["mouth"] = {"woozy": Track(wob + [(off, 0.9), (frames, 0)])}
    m.tints["mouth"] = (MOUTH_DARK, hold(on, off, frames, 0.3, 0))
    # head and body sway around in circles
    turn = 2 * math.pi / 40
    m.bones["head"] = BoneMotion(
        rotate=Track.sampled(lambda f: 5 * env(f) * math.sin(turn * (f - on)), frames, TAIL_SAMPLE_STEP),
        translate=Track.sampled(lambda f: [3 * env(f) * math.cos(turn * (f - on)) - 3 * env(f),
                                           2 * env(f) * math.sin(turn * (f - on))], frames, TAIL_SAMPLE_STEP))
    # drool: a bulb gathers at the mouth corner and slowly sags (morph "drip"),
    # a drop breaks off and falls, the strand springs back up; twice. It swings
    # a little with the sway.
    m.opacity["drool"] = show(on + 2, off + 4, frames)
    drip, releases, t = [(0, 0), (on + 2, 0), (on + 8, 0.3)], [], on + 8
    while t + 30 <= off - 4:
        drip += [(t + 22, 1.0), (t + 25, 0.15), (t + 28, 0.4), (t + 30, 0.3)]
        releases.append(t + 22)
        t += 30
    drip += [(off, 0.3), (off + 4, 0), (frames, 0)]
    sag = (0.45, 0.0, 0.75, 1.0)  # slow start, gathering weight
    m.morphs["drool"] = {"drip": Track(drip, [LINEAR, EASE] + [sag, LINEAR, EASE, EASE] * len(releases)
                                       + [EASE, LINEAR, LINEAR])}
    m.bones["drool"] = BoneMotion(
        rotate=Track.sampled(lambda f: -3 * env(f) * math.sin(turn * (f - on) - 1.2), frames, TAIL_SAMPLE_STEP))
    fall = 10
    op, tr = [(0, 0)], [(0, [0, 0])]
    for r in releases:
        op += [(r - 1, 0), (r, 100), (r + fall - 3, 100), (r + fall, 0)]
        tr += [(r, [0, 0]), (r + fall, [1, 20]), (r + fall + 1, [0, 0])]
    op.append((frames, 0))
    tr.append((frames, [0, 0]))
    m.opacity["drool_drop"] = Track(op, [LINEAR] * (len(op) - 1))
    m.bones["drool_drop"] = BoneMotion(translate=Track(
        tr, [LINEAR] + [(0.5, 0.0, 1.0, 1.0), LINEAR, LINEAR] * len(releases)))
    m.bones["root"] = BoneMotion(
        rotate=Track.sampled(lambda f: 2 * env(f) * math.sin(turn * (f - on) - 0.8), frames, TAIL_SAMPLE_STEP))
    # stars circle the halo, bigger when passing in front
    rx, ry, period = DIZZY_ORBIT
    for i in range(2):
        def angle(f, i=i):
            return 2 * math.pi * f / period + i * math.pi
        m.opacity[f"star_{i}"] = Track([(0, 0), (on - 2, 0), (on + 2, 100), (off, 100), (off + 4, 0), (frames, 0)])
        m.bones[f"star_{i}"] = BoneMotion(
            translate=Track.sampled(lambda f, a=angle: [rx * math.cos(a(f)), ry * math.sin(a(f))],
                                    frames, TAIL_SAMPLE_STEP),
            scale=Track.sampled(lambda f, a=angle: [80 + 25 * math.sin(a(f))] * 2, frames, TAIL_SAMPLE_STEP),
            rotate=Track.sampled(lambda f, a=angle: 20 * math.cos(a(f)), frames, TAIL_SAMPLE_STEP))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 6, 0))
    m.bones["tail1"] = BoneMotion(rotate=Track.sampled(lambda f: 8 * env(f) * math.sin(turn * f), frames,
                                                       TAIL_SAMPLE_STEP))
    m.check_frames = [0, 8, 20, 35, 50, 65, 86]
    return m


def tired(fps=30, frames=90):
    """3 s: droopy half-closed lids, dozes off (lids almost shut, head sinks,
    mouth slack), jerks awake, back to droopy, then recovers."""
    m = Motion("tired", fps, frames)
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.opacity["dark_circles"] = Track([(0, 0), (2, 0), (12, 100), (80, 100), (88, 0), (frames, 0)])
    # "tired" is the almost-shut lid: ~0.45 is droopy half-closed, 1.0 is dozing
    m.morphs["lids"] = {"tired": Track([(0, 0), (10, 0.45), (28, 0.45), (46, 1.0), (50, 1.0), (53, 0.35),
                                        (56, 0.45), (80, 0.45), (88, 0), (frames, 0)])}
    m.morphs["mouth"] = {"open": Track([(0, 0), (28, 0), (46, 0.3), (50, 0.3), (53, 0), (frames, 0)])}
    m.bones["head"] = BoneMotion(
        rotate=Track([(0, 0), (10, 0), (28, 2), (46, 6), (50, 6), (53, -1), (58, 0), (frames, 0)]),
        translate=Track([(0, [0, 0]), (28, [0, 0]), (46, [0, 5]), (50, [0, 5]), (53, [0, -1]),
                         (58, [0, 0]), (frames, [0, 0])]))
    m.bones["root"] = BoneMotion(scale=hold(10, 80, frames, [100, 99], [100, 100]))
    m.bones["tail0"] = BoneMotion(rotate=hold(10, 80, frames, 8, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(10, 80, frames, 10, 0))
    m.check_frames = [0, 10, 30, 48, 55, 85]
    return m


def nervous(fps=30, frames=60):
    """Worried lids, a sweat drop slides down, eyes dart left and right, wobbly
    frown, slight trembling, tail tucked in."""
    m = Motion("nervous", fps, frames)
    on, off = 8, 50
    m.opacity["teeth"] = fade_out(1, frames - 1, frames)
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"sad": hold(on, off, frames, 0.4, 0)}
    m.opacity["sweat"] = show(6, 55, frames)
    m.bones["sweat"] = BoneMotion(translate=Track([(0, [0, 0]), (6, [0, 0]), (50, [0, 8]), (56, [0, 8]),
                                                   (57, [0, 0]), (frames, [0, 0])], [LINEAR] * 5))
    m.bones["pupils"] = BoneMotion(translate=Track([(0, [0, 0]), (on, [0, 0]), (11, [-5, 0]), (19, [-5, 0]),
                                                    (22, [5, 0]), (30, [5, 0]), (33, [-5, 0]), (41, [-5, 0]),
                                                    (44, [3, 0]), (off, [0, 0]), (frames, [0, 0])]))
    m.morphs["mouth"] = {"frown": Track([(0, 0), (on, 0.5), (14, 0.3), (20, 0.5), (26, 0.3), (32, 0.5),
                                         (38, 0.3), (44, 0.5), (off, 0.4), (58, 0), (frames, 0)])}
    m.bones["root"] = BoneMotion(translate=jitter(on, off, frames, 0.8))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 12, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 15, 0))
    m.check_frames = [0, 8, 15, 25, 35, 52]
    return m


def scared(fps=30, frames=60):
    """Pale blue shade over the upper face, eyes flinch then open wide with small
    quivering pupils glancing around, round gasping mouth, a sweat drop, fast
    trembling, head pulls back, the halo jumps, tail tucked, free arm raised."""
    m = Motion("scared", fps, frames)
    on, off = 6, 50
    # the upper face goes pale blue when the fright hits and fades back when the
    # face relaxes (opacity only: scaling would push the shade outside the face)
    m.opacity["gloom"] = Track([(0, 0), (on - 2, 0), (on + 3, 100), (off, 100), (off + 7, 0), (frames, 0)])
    # eyes: flinch shut for a moment, then snap wide open (each eye in place);
    # the pupils shrink, glance to one side and then the other, and quiver
    snap = (0.2, 0.0, 0.2, 1.0)
    m.bones["eyes"] = BoneMotion(scale=Track([(0, [100, 100]), (2, [100, 12]), (4, [100, 12]), (on + 1, [100, 100]),
                                              (frames, [100, 100])], [EASE, LINEAR, snap, LINEAR]))
    wide = [(0, 0), (4, 0), (on + 1, 1), (off, 1), (frames, 0)]
    m.morphs["eye"] = {"wide": Track(wide, [LINEAR, snap, LINEAR, EASE])}
    m.morphs["eye_pupil"] = {"small": Track([(t, 0.6 * w) for t, w in wide], [LINEAR, snap, LINEAR, EASE])}
    m.bones["pupils"] = BoneMotion(translate=quiver([(0, [0, 0]), (on + 1, [0, 0]), (on + 4, [-4, -1]),
                                                     (26, [-4, -1]), (29, [4, -1]), (off - 4, [4, -1]),
                                                     (off + 2, [0, 0]), (frames, [0, 0])], on + 4, off - 4, 0.7))
    m.morphs["mouth"] = {"gasp": hold(on, off, frames, 1, 0)}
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
    m.check_frames = [0, 4, 10, 30, 52]
    return m


def quiver(keys, start, end, amp, step=2):
    """Translate keys (linear between them) with a fast alternating up/down
    tremble of `amp` px added from start to end."""
    base = Track(keys, [LINEAR] * (len(keys) - 1))
    ts = sorted({t for t, _ in keys} | set(range(start, end + 1, step)))
    out = []
    for t in ts:
        v = base.value(t).tolist()
        if start < t < end:
            v[1] += amp if (t - start) // step % 2 else -amp
        out.append((t, v))
    return Track(out, [LINEAR] * (len(out) - 1))


def shake(start, end, frames, amp, step=2):
    """Violent trembling: a new random-looking offset every `step` frames (x and y)."""
    pattern = [(1, -0.6), (-0.8, 0.9), (0.7, 0.5), (-1, -0.7), (0.4, -1), (-0.5, 0.6)]
    keys = [(0, [0, 0]), (start, [0, 0])]
    for i, t in enumerate(range(start + step, end, step)):
        dx, dy = pattern[i % len(pattern)]
        keys.append((t, [dx * amp, dy * amp]))
    keys += [(end, [0, 0]), (frames, [0, 0])]
    return Track(keys, [LINEAR] * (len(keys) - 1))


def surprised(fps=30, frames=60):
    """Sudden shock: a tall dark open mouth with a tongue, wide trembling eyes
    with tiny pupils flicking to the side, a jump, halo pops up, both forearms
    fly up, tail bristles.

    The mouth switches crisply in `switch` frames: shape and color share the
    same keys, the teeth and the tongue are cut (no fades), and the tongue only
    shows while the mouth is fully open — otherwise it would hang outside the
    shrinking mouth and look like an afterimage."""
    m = Motion("surprised", fps, frames)
    on, off, switch = 4, 46, 3
    shut = off + switch
    cut = [LINEAR] * 5
    mouth_keys = [(0, 0), (1, 0), (1 + switch, 1), (off, 1), (shut, 0), (frames, 0)]
    m.morphs["mouth"] = {"shock": Track(mouth_keys, cut)}
    m.tints["mouth"] = (MOUTH_DARK, Track([(t, 0.85 * w) for t, w in mouth_keys], cut))
    m.opacity["teeth"] = Track([(0, 100), (1, 100), (2, 0), (shut - 1, 0), (shut, 100), (frames, 100)], cut)
    m.opacity["tongue"] = Track([(0, 0), (1 + switch, 0), (2 + switch, 100), (off - 1, 100), (off, 0),
                                 (frames, 0)], cut)
    m.bones["eyes"] = BoneMotion(
        scale=Track([(0, [100, 100]), (on, [118, 112]), (off, [118, 112]), (frames, [100, 100])],
                    [(0.2, 0.0, 0.2, 1.0), EASE, EASE]),
        translate=shake(on + 2, off, frames, 2.2))
    m.morphs["eye_pupil"] = {"small": hold(on, off, frames, 0.82, 0)}  # ~55% size
    m.bones["pupils"] = BoneMotion(
        translate=Track([(0, [0, 0]), (on, [0, 0]), (12, [7, -1]), (off, [7, -1]), (frames, [0, 0])]))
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
    m.check_frames = [0, 2, 3, 5, 20, 21, 47, 48, 55]
    return m


ALL = [idle, wave, talk, smile, angry, cry, love, bored, dizzy, tired, nervous, scared, surprised]  # every motion build.py exports
