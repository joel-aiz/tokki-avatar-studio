"""Motion definitions in terms of bone names only (no output format here)."""
import math

from rig_model import EASE_IN_OUT as EASE, LINEAR, BoneMotion, Motion, Track

TAIL_SAMPLE_STEP = 2
ANGER_RED = "#FF3B2F"
MOUTH_DARK = "#2A1414"  # inside of a wide open mouth
FEAR_PURPLE = "#8A63C8"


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
    """3 s of wailing: sad lids, an open oval mouth, two wide tear streams with
    rippling wavy edges pour straight down to the ground, sobbing, tail droops."""
    m = Motion("cry", fps, frames)
    on, off = 8, 80
    m.opacity["teeth"] = fade_out(1, frames - 1, frames)
    m.opacity["lids"] = show(2, frames - 3, frames)
    m.morphs["lids"] = {"sad": hold(on, off, frames, 1, 0)}
    wail = [(0, 0), (on, 1)] + [(t, 0.8 if i % 2 == 0 else 1) for i, t in enumerate(range(20, off, 10))]
    m.morphs["mouth"] = {"wail": Track(wail + [(off, 1), (frames, 0)])}
    # the streams grow down from the eyes (bone pivots at the top), fade at the end
    m.opacity["tear_streams"] = show(6, off + 5, frames)
    m.bones["tear_streams"] = BoneMotion(scale=Track(
        [(0, [100, 1]), (6, [100, 1]), (22, [100, 100]), (frames, [100, 100])],
        [LINEAR, (0.4, 0.0, 1.0, 1.0), LINEAR]))
    # the wavy edges ripple: blend back and forth between two wave phases
    flow = [(0, 0)] + [(t, (i + 1) % 2) for i, t in enumerate(range(6, frames, 6))]
    if flow[-1][0] != frames:
        flow.append((frames, 0))
    m.morphs["tear_streams"] = {"flow": Track(flow, [LINEAR] * (len(flow) - 1))}
    sob = [(0, [100, 100]), (on, [100, 100])]
    for t in range(on + 6, off - 4, 10):
        sob += [(t, [100, 98.5]), (t + 4, [100, 100])]
    sob += [(off, [100, 100]), (frames, [100, 100])]
    m.bones["root"] = BoneMotion(scale=Track(sob))
    m.bones["head"] = BoneMotion(translate=hold(on, off, frames, [0, 3], [0, 0]))
    m.bones["tail0"] = BoneMotion(rotate=hold(on, off, frames, 10, 0))
    m.bones["tail1"] = BoneMotion(rotate=hold(on, off, frames, 12, 0))
    m.check_frames = [0, 10, 18, 30, 50, 86]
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
    """Eyes wide with tiny pupils, round gasping mouth, a sweat drop, fast
    trembling, head pulls back, the halo jumps, tail tucked, free arm raised."""
    m = Motion("scared", fps, frames)
    on, off = 6, 50
    # the face goes purple when the fright hits and stays so until the face relaxes
    pale = hold(on, off, frames, 0.4, 0)
    m.tints["skin"] = (FEAR_PURPLE, pale)
    m.tints["skin_shade"] = (FEAR_PURPLE, pale)
    m.bones["eyes"] = BoneMotion(scale=hold(on, off, frames, [112, 118], [100, 100]))
    m.morphs["eye_pupil"] = {"small": hold(on, off, frames, 1, 0)}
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


ALL = [idle, wave, talk, smile, angry, cry, tired, nervous, scared, surprised]  # every motion build.py exports
