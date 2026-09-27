"""Motion types: the motions of special items whose body is not a person's.

A combination wearing a special item (spitem001 toilet, spitem003 cat, ...) cannot follow a
person's joints: its motions are the person's motions in a version for its motion type.

  human   a person (no special item): the motions as they are
  tub     a body moving as one piece, no arms or legs (toilet, cone)
  animal  a body moving as one piece with a tail of its own
  cat     spitem003 only: its paws and legs cut from the drawing (catalog/special_limbs.json) move as the
          person's arms and legs do (cat())

A type version changes only bone tracks: the face (morphs), opacity and tints stay the
person's, so every item's stored fragments serve every type and only the bone tracks differ
(catalog_rig writes _tracks/<motion>@<type>.json). By default a version leaves out the arm
and hand-prop tracks; the motions whose point is the arms have a version of their own that
says it with the whole body (root) and the head. tub and animal share them for now.

catalog/motion_types.json assigns a type to each special item ({"spitem001": "tub", ...});
a special item without one moves as DEFAULT.
"""
import dataclasses
import json
import os
import re
from pathlib import Path

from motions import EASE, hold, jitter
from rig_model import LINEAR, BoneMotion, Track

ROOT = Path(__file__).resolve().parent.parent
MOTION_TYPES = Path(os.environ.get("AVATAR_MOTION_TYPES") or ROOT / "catalog" / "motion_types.json")
SPITEM_SLOT = "spitem"
TYPES = {"human": "사람", "tub": "통형", "animal": "동물형", "cat": "고양이(spitem003 전용)"}
DEFAULT = "tub"
ONLY = {"cat": "spitem003"}  # a type moving bones only that item has (auto_rig.special_limbs)
ARM_BONE = re.compile(r"(upperarm|forearm|thigh|shin)_[LR]$|prop\d*_[LR]$")


def strip_arms(motion):
    """The motion without its arm, hand-prop and leg tracks (a special item has neither)."""
    return dataclasses.replace(motion, bones={n: b for n, b in motion.bones.items() if not ARM_BONE.match(n)})


def _with(motion, **bones):
    """The motion with these bones' tracks replaced (a BoneMotion each)."""
    return dataclasses.replace(motion, bones={**motion.bones, **bones})


def wave(m):
    """An arm up and waving -> the body sways from side to side on its feet, a small hop in."""
    f, up, end = m.frames, 12, 48
    sway = [(0, 0), (up, 7)] + [(t, -7 if i % 2 == 0 else 7) for i, t in enumerate(range(up + 6, end, 6))]
    return _with(m, root=BoneMotion(
        rotate=Track(sway + [(end, 0), (f, 0)]),
        translate=Track([(0, [0, 0]), (6, [0, -8]), (up, [0, 0]), (f, [0, 0])]),
        scale=Track([(0, [100, 100]), (up, [102, 98]), (up + 4, [100, 100]), (f, [100, 100])])))


def surprised(m):
    """Both arms flung up -> a bigger jump, the body stretching up and landing squashed."""
    snap = (0.2, 0.0, 0.2, 1.0)
    return _with(m, root=BoneMotion(
        translate=Track([(0, [0, 0]), (4, [0, -16]), (9, [0, 0]), (m.frames, [0, 0])],
                        [snap, (0.5, 0.0, 1.0, 1.0), (0.55, 0.0, 0.45, 1.0)]),
        scale=Track([(0, [100, 100]), (4, [96, 108]), (9, [105, 94]), (14, [100, 100]), (m.frames, [100, 100])])))


def scared(m):
    """An arm raised in fright -> the body cowers (squashed down) and trembles."""
    f, on, off = m.frames, 6, 50
    root = m.bones.get("root") or BoneMotion()
    return _with(m, root=BoneMotion(translate=root.translate, rotate=root.rotate,
                                    scale=hold(on, off, f, [104, 93], [100, 100])))


def angry(m):
    """A hammer brandished -> stronger trembling, the body puffed up."""
    f, on, off = m.frames, 8, 50
    return _with(m, root=BoneMotion(translate=jitter(on + 4, off - 4, f, 2.2),
                                    scale=hold(on, off, f, [105, 105], [100, 100])))


def hop(m):
    """A hop with legs swinging and arms cheering -> the whole body squashes, springs higher
    stretched tall, and lands squashed with a bounce."""
    f = m.frames
    snap, drop = (0.2, 0.0, 0.2, 1.0), (0.5, 0.0, 1.0, 1.0)
    return _with(m, root=BoneMotion(
        translate=Track([(0, [0, 0]), (7, [0, 0]), (11, [0, -8]), (17, [0, -36]), (24, [0, 0]), (29, [0, -4]),
                         (34, [0, 0]), (f, [0, 0])],
                        [EASE, snap, (0.2, 0.6, 0.4, 1.0), drop, EASE, EASE, EASE]),
        scale=Track([(0, [100, 100]), (7, [108, 92]), (11, [94, 108]), (17, [100, 102]), (24, [110, 90]),
                     (29, [98, 103]), (34, [100, 100]), (f, [100, 100])])))


def celebrate(m):
    """Two hops with arms thrown up and bounces on the knees -> the whole body springs twice, stretched tall and
    landing squashed, then bounces on the spot rocking from side to side (the confetti falls as it does)."""
    f = m.frames
    snap, drop, rise = (0.2, 0.0, 0.2, 1.0), (0.5, 0.0, 1.0, 1.0), (0.2, 0.6, 0.4, 1.0)
    move = [(0, [0, 0]), (5, [0, 0]), (9, [0, -6]), (14, [0, -26]), (20, [0, 0]), (25, [0, -14]), (30, [0, 0])]
    squash = [(0, [100, 100]), (5, [107, 93]), (9, [95, 107]), (14, [100, 102]), (20, [108, 92]), (25, [97, 104]),
              (30, [106, 94]), (35, [100, 100])]
    rock = [(0, 0), (35, 0)]
    for i, t in enumerate((40, 50, 60)):
        move += [(t, [0, -5]), (t + 5, [0, 0])]
        squash += [(t, [98, 103]), (t + 5, [103, 97])]
        rock.append((t + 3, 4 if i % 2 == 0 else -4))
    return _with(m, root=BoneMotion(
        translate=Track(move + [(f, [0, 0])], [EASE, snap, rise, drop, rise, drop] + [EASE] * 7),
        scale=Track(squash + [(72, [100, 100]), (f, [100, 100])]),
        rotate=Track(rock + [(72, 0), (f, 0)])))


DEDICATED = {"wave": wave, "surprised": surprised, "scared": scared, "angry": angry, "hop": hop,
             "celebrate": celebrate}


CAT_ARM = 0.75        # share of a person's arm swing (upper arm + forearm) a cat's paw turns at its shoulder: one
                      # joint, a short stubby paw (a waving forearm's 150 degrees would flip it over its head)
CAT_ARM_OUT = 115.0   # degrees a paw swings out and up at most
CAT_ARM_IN = 15.0     # degrees a paw swings in at most: the cat's body is drawn behind the head (a paw brought in
                      # to the chin went behind the face)
CAT_DRAWN = (1.0, 6.0)  # degrees a paw has turned when its drawn sleeve starts to fade and is gone: the round body's
                         # side, turned it bent like a sausage; a straight one behind it shows (auto_rig: tube)
CAT_TUBE_WIDE = 128.0    # % the straight sleeve widens to as the drawn one fades: hidden behind it at rest it is
                         # narrower (15.2) than the drawn arm (19.6), thin once turned
CAT_LEG = 0.8       # share of a person's thigh swing a cat's leg turns at its hip
CAT_STEP = 2          # frames between the keys sampled from the person's tracks


def _rotations(m, names):
    tracks = [m.bones[n].rotate for n in names if m.bones.get(n) and m.bones[n].rotate is not None]
    return [sum(float(t.value(f)) for t in tracks) for f in range(m.frames + 1)] if tracks else None


def _sampled(values, frames, fn):
    keys = [(f, fn(values[f])) for f in list(range(0, frames, CAT_STEP)) + [frames]]
    return Track(keys, [LINEAR] * (len(keys) - 1))


def cat_think(m):
    """think's paw: not to the chin (behind the face), raised beside it, a beckoning cat's paw that taps twice."""
    f, on, off = m.frames, 10, 78
    return Track([(0, 0), (3, 0), (on + 2, -140), (30, -140), (34, -125), (38, -140), (50, -140), (54, -125),
                  (58, -140), (off - 4, -140), (f - 2, 0), (f, 0)],
                 [EASE] * 11)


def cat(m):
    """A person's motion for spitem003, a cat with paws and legs of its own (auto_rig.special_limbs: cat_arm_L/R
    at the shoulders, cat_leg_L/R at the hips): the person's arms and legs moved on them, the paw one joint (the
    person's upper arm and forearm together, CAT_ARM of it, CAT_ARM_OUT out and up at most, CAT_ARM_IN in), its
    drawn sleeve fading into a straight one as it turns (CAT_DRAWN), the leg its thigh (CAT_LEG); the body, head
    and face as the person's. Thinking, the paw is raised beside the face.
    Only that item has these bones: no other item moves by them."""
    out = strip_arms(m)
    bones, drawn = dict(out.bones), {}
    for side, sign in (("R", 1.0), ("L", -1.0)):  # (outward: negative on the right, positive on the left)
        arm = _rotations(m, [f"upperarm_{side}", f"forearm_{side}"])
        if arm and max(abs(v) for v in arm) > 0.1:
            lo, hi = (-CAT_ARM_OUT, CAT_ARM_IN) if sign > 0 else (-CAT_ARM_IN, CAT_ARM_OUT)
            bones[f"cat_arm_{side}"] = BoneMotion(rotate=_sampled(arm, m.frames,
                                                                  lambda v: max(lo, min(hi, CAT_ARM * v))))
            drawn[side] = bones[f"cat_arm_{side}"].rotate
        leg = _rotations(m, [f"thigh_{side}"])
        if leg and max(abs(v) for v in leg) > 0.1:
            bones[f"cat_leg_{side}"] = BoneMotion(rotate=_sampled(leg, m.frames, lambda v: CAT_LEG * v))
    if m.name == "think":
        bones["cat_arm_R"] = BoneMotion(rotate=cat_think(m))
        drawn["R"] = bones["cat_arm_R"].rotate
    lo, hi = CAT_DRAWN
    fade = {f"cat_arm_{side}_drawn": Track.sampled(
                lambda t, turn=turn: 100 * min(1.0, max(0.0, (hi - abs(float(turn.value(t)))) / (hi - lo))), m.frames, 1)
            for side, turn in drawn.items()}
    for side, turn in drawn.items():  # the straight sleeve as wide as the drawn arm while the drawn one is gone
        bones[f"cat_arm_{side}_tube"] = BoneMotion(scale=Track.sampled(
            lambda t, turn=turn: [100 + (CAT_TUBE_WIDE - 100) * min(1.0, max(0.0, (abs(float(turn.value(t))) - lo)
                                                                              / (hi - lo))), 100], m.frames, 1))
    return dataclasses.replace(out, bones=bones, bone_opacity=fade)


def variant(motion, motion_type):
    """The motion's version for a motion type (the motion itself for human)."""
    if motion_type == "human":
        return motion
    if motion_type == "cat":
        return cat(motion)
    base = strip_arms(motion)
    make = DEDICATED.get(motion.name)
    return make(base) if make else base


def variants_of(motion):
    """{type: version} for every motion type but human."""
    return {t: variant(motion, t) for t in TYPES if t != "human"}


def load(path=None):
    path = Path(path or MOTION_TYPES)
    return json.loads(path.read_text()) if path.exists() else {}


def save(config, path=None):
    path = Path(path or MOTION_TYPES)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(config, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    tmp.replace(path)


def errors(config, catalog):
    """What is wrong with the assignments (empty: nothing)."""
    if not isinstance(config, dict):
        return ["motion_types.json must hold a JSON object"]
    choices = ", ".join(t for t in TYPES if t != "human")
    msgs = []
    for item, t in config.items():
        if not catalog.item(SPITEM_SLOT, item):
            msgs.append(f"{item!r} is not a special item")
        elif t not in TYPES or t == "human":
            msgs.append(f"{item}: {t!r} is not a special item's motion type ({choices})")
        elif ONLY.get(t, item) != item:
            msgs.append(f"{item}: {t!r} is {ONLY[t]}'s own motion type")
    return msgs


def type_of_selection(catalog, selection, config=None):
    """(motion type, special item or None, assigned in the file?) of a combination."""
    item = catalog.selected(SPITEM_SLOT, selection)
    if not item or not catalog.item(SPITEM_SLOT, item):
        return "human", None, False
    config = load() if config is None else config
    t = config.get(item)
    return (t, item, True) if t in TYPES and t != "human" else (DEFAULT, item, False)
