"""Motion types: the motions of special items whose body is not a person's.

A combination wearing a special item (spitem001 toilet, spitem003 cat, ...) cannot follow a
person's joints: its motions are the person's motions in a version for its motion type.

  human   a person (no special item): the motions as they are
  tub     a body moving as one piece, no arms or legs (toilet, cone)
  animal  a body moving as one piece with a tail of its own
  cat     spitem003 only: its paws and legs cut from the drawing (catalog/special_limbs.json) move as the
          person's arms and legs do (cat())
  suit    an animal suit worn as an outfit (setup036~041): a person's body and legs, but its arms stay put. Its
          sleeves are drawn into the body with a belly patch and stripes over the seam, and cut at the arm they came
          apart whatever the rule, so no motion turns its arms: what the arms say is said with the body, as the
          special items do (DEDICATED); the legs move. A special item hides the person's arms behind it; a suit does
          not, so its version has no arm tracks to bake at all: the suit's own fragments, and the body's under it
          (catalog_rig: <motion>@suit.json), are made with this version, and the arm's copies in front and the
          held items' fading are left out of it (ARM_SHOWN). The kimonos (setup059~062) too: their long sleeves hang
          behind the hands
  legfix  a person wearing an outfit drawn with too many points to move with the legs (regions.HEAVY_POINTS: a knit
          skirt of 15,000, bottom012): the legs stay still, the rest as a person's. Found by counting the points
          (leg_fixed), not assigned. The body and the items going with the legs keep a second fragment of the
          motions that turn a leg, made with this version (catalog_rig: <motion>@legfix.json)

A type version changes only bone tracks: the face (morphs), opacity and tints stay the
person's, so every item's stored fragments serve every type and only the bone tracks differ
(catalog_rig writes _tracks/<motion>@<type>.json). By default a version leaves out the arm
and hand-prop tracks; the motions whose point is the arms have a version of their own that
says it with the whole body (root) and the head. tub and animal share them for now.

catalog/motion_types.json assigns a type to each special item ({"spitem001": "tub", ...});
a special item without one moves as DEFAULT. The suits are listed in catalog/fixes.json ("armsFixed": a fact of
the drawings, not a choice made in the studio).
"""
import dataclasses
import json
import os
import re
from pathlib import Path

import app_paths
import regions
from motions import EASE, hold, jitter, sway_steps
from rig_model import LINEAR, BoneMotion, Track

ROOT = Path(__file__).resolve().parent.parent
SETTING = "catalog/motion_types.json"  # the assignments, as a path in the repository (app_paths.writable_setting)
# a file of its own (AVATAR_MOTION_TYPES: the tests') or None: the setting's place, which is catalog/motion_types.json in the
# repository and, with an AVATAR_DATA_DIR, the data folder's copy once saved (the one in git read till then)
MOTION_TYPES = Path(os.environ["AVATAR_MOTION_TYPES"]) if os.environ.get("AVATAR_MOTION_TYPES") else None
SPITEM_SLOT = "spitem"
TYPES = {"human": "사람", "tub": "통형", "animal": "동물형", "cat": "고양이(spitem003 전용)", "suit": "팔 고정 옷(동물 옷·기모노)",
         "legfix": "꼭짓점 많은 옷(다리 고정)"}
SUIT, SUIT_SLOT = "suit", "setup"  # an outfit's own type: the setup items of suits(), and only they
LEGFIX = "legfix"  # an outfit's own type too: the items of leg_fixed(), found by their points
OUTFIT_TYPES = (SUIT, LEGFIX)  # not a special item's: never assigned in the studio
FIXES = ROOT / "catalog" / "fixes.json"


def suits():
    """The animal suits and the kimonos: setup items whose arms stay put (catalog/fixes.json "armsFixed")."""
    return set(json.loads(FIXES.read_text()).get("armsFixed", {}).get("items", [])) if FIXES.exists() else set()
DEFAULT = "tub"
ONLY = {"cat": "spitem003"}  # a type moving bones only that item has (auto_rig.special_limbs)
ARM_BONE = re.compile(r"(upperarm|forearm|thigh|shin)_[LR]$|prop\d*_[LR]$")
ARM_ONLY = re.compile(r"(upperarm|forearm)_[LR]$|prop\d*_[LR]$")  # (a suit's legs move)
LEG_ONLY = re.compile(r"(thigh|shin)_[LR]$")  # (legfix: the arms move)
_points = {}  # svg path -> (mtime, its points)


def points(catalog, slot, item):
    """How many points the item's drawings have (every path's vertices: what a piece that bends writes each key)."""
    from svg_to_lottie import load_svg_paths
    total = 0
    for layer in catalog.item_layers(slot, item):
        stamp = layer.svg.stat().st_mtime
        if _points.get(layer.svg, (None,))[0] != stamp:
            _points[layer.svg] = (stamp, sum(len(sub["points"]) for p in load_svg_paths(layer.svg) for sub in p["subpaths"]))
        total += _points[layer.svg][1]
    return total


def leg_fixed(catalog, slot, item):
    """Is the item drawn with too many points to move with the legs (regions.HEAVY_POINTS, HEAVY_SLOTS)?"""
    return slot in regions.HEAVY_SLOTS and bool(catalog.item(slot, item)) and points(catalog, slot, item) > regions.HEAVY_POINTS


def leg_fixed_items(catalog):
    """["slot/item"] of every such item (the studio's list)."""
    return sorted(f"{slot}/{i['id']}" for slot in regions.HEAVY_SLOTS if slot in catalog.slots
                  for i in catalog.slots[slot]["items"] if leg_fixed(catalog, slot, i["id"]))


def strip_legs(motion):
    """The motion without its leg tracks, the arms as they are (LEGFIX)."""
    return dataclasses.replace(motion, bones={n: b for n, b in motion.bones.items() if not LEG_ONLY.match(n)})


def turns_legs(motion):
    """Does the motion turn a leg (its legfix version differs)?"""
    return any(LEG_ONLY.match(n) for n in motion.bones)


def strip_arms(motion):
    """The motion without its arm, hand-prop and leg tracks (a special item has neither)."""
    return dataclasses.replace(motion, bones={n: b for n, b in motion.bones.items() if not ARM_BONE.match(n)})


def strip_arms_only(motion):
    """The motion without its arm and hand-prop tracks, the legs as they are (a suit: SUIT)."""
    return dataclasses.replace(motion, bones={n: b for n, b in motion.bones.items() if not ARM_ONLY.match(n)})


ARM_SHOWN = re.compile(r"arm_front(_line|_edge)?_[RL]$|held_(R|L|LR|all)$")  # opacity tracks the arms' moving turns on


def stripped(motion, motion_type):
    """The motion without the limbs' tracks the type has none of (a motion made on the spot: the acting, a pose).
    A suit's: no arm tracks, and none of what an arm's moving shows or hides (its copies in front, what it holds)."""
    if motion_type == "human":
        return motion
    if motion_type == LEGFIX:
        return strip_legs(motion)
    if motion_type != SUIT:
        return strip_arms(motion)
    still = strip_arms_only(motion)
    return dataclasses.replace(still, opacity={k: v for k, v in still.opacity.items() if not ARM_SHOWN.match(k)})


def _with(motion, **bones):
    """The motion with these bones' tracks replaced (a BoneMotion each)."""
    return dataclasses.replace(motion, bones={**motion.bones, **bones})


def wave(m):
    """An arm up and waving -> 살랑살랑: the body sways from side to side on its feet, stepping lightly
    (motions.sway_steps, the sway any avatar can do: motions.sway)."""
    return _with(m, root=sway_steps(m.frames))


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


CAT_TUCK = {"scared": 8.0}  # degrees the paws turn in (toward the belly), a little: cowering in fright. Only where
                            # turning in says the feeling: the others raise the arms out (the round paw bent like a
                            # sausage), thinking brings a hand to the chin (a paw turned in reads as nothing)
CAT_LEG = 0.8         # share of a person's thigh swing a cat's leg turns at its hip
CAT_STEP = 2          # frames between the keys sampled from the person's tracks


def _rotations(m, names):
    tracks = [m.bones[n].rotate for n in names if m.bones.get(n) and m.bones[n].rotate is not None]
    return [sum(float(t.value(f)) for t in tracks) for f in range(m.frames + 1)] if tracks else None


def _sampled(values, frames, fn):
    keys = [(f, fn(values[f])) for f in list(range(0, frames, CAT_STEP)) + [frames]]
    return Track(keys, [LINEAR] * (len(keys) - 1))


def cat(m):
    """A person's motion for spitem003, a cat with paws and legs of its own (auto_rig.special_limbs: cat_arm_L/R
    at the shoulders, cat_leg_L/R at the hips). The paws keep their drawn shape: they only turn in, a little
    (CAT_TUCK), where that says the feeling; the arms' meaning is otherwise said with the body as the other special
    items do (DEDICATED). The legs swing as the person's thighs (CAT_LEG). Only that item has these bones."""
    base = strip_arms(m)
    make = DEDICATED.get(m.name)
    out = make(base) if make else base
    bones = dict(out.bones)
    for side in ("R", "L"):
        leg = _rotations(m, [f"thigh_{side}"])
        if leg and max(abs(v) for v in leg) > 0.1:
            bones[f"cat_leg_{side}"] = BoneMotion(rotate=_sampled(leg, m.frames, lambda v: CAT_LEG * v))
    tuck = CAT_TUCK.get(m.name)
    if tuck and m.face_span:
        on, off = m.face_span
        for side, sign in (("R", 1.0), ("L", -1.0)):  # (in: positive on the right, negative on the left)
            bones[f"cat_arm_{side}"] = BoneMotion(rotate=Track(
                [(0, 0), (on, sign * tuck), (off, sign * tuck), (min(off + on, m.frames), 0), (m.frames, 0)],
                [EASE] * 4))
    return dataclasses.replace(out, bones=bones)


HAND_HEART, CHEST_HEART = "thanks_heart", "thanks_heart_chest"  # (auto_rig: over the hand / where the heart beats)


def heart_on_chest(m):
    """The thanks' heart where the heart beats (the heartbeat's place), not over a hand laid on the chest: a special
    item has none there, and the hand's heart floated beside its body. A type changes bone tracks only (the items'
    layers, their opacity too, are made with the person's motion): both hearts are shown there, the hand's at no
    size (motions.thanks), so the chest's takes the hand's pop and the hand's goes to no size."""
    if HAND_HEART not in m.bones or CHEST_HEART not in m.bones:
        return m
    return dataclasses.replace(m, bones={**m.bones, CHEST_HEART: m.bones[HAND_HEART],
                                         HAND_HEART: m.bones[CHEST_HEART]})


def variant(motion, motion_type):
    """The motion's version for a motion type (the motion itself for human)."""
    if motion_type == "human":
        return motion
    if motion_type == "cat":
        return heart_on_chest(cat(motion))
    if motion_type == LEGFIX:  # (the arms say what they say: no version of its own)
        return strip_legs(motion)
    base = stripped(motion, motion_type)
    make = DEDICATED.get(motion.name)
    return heart_on_chest(make(base) if make else base)


def variants_of(motion):
    """{type: version} for every motion type but human."""
    return {t: variant(motion, t) for t in TYPES if t != "human"}


def _files(path=None):
    """(the file to read, the file to write): the one given, else MOTION_TYPES, else the setting's own places."""
    path = path or MOTION_TYPES
    if path:
        return Path(path), Path(path)
    return app_paths.writable_setting(SETTING)


def load(path=None):
    path = _files(path)[0]
    return json.loads(path.read_text()) if path.exists() else {}


def save(config, path=None):
    path = _files(path)[1]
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
        elif t in OUTFIT_TYPES:
            msgs.append(f"{item}: {t!r} is an outfit's motion type (catalog/fixes.json armsFixed, regions.HEAVY_POINTS)")
        elif t not in TYPES or t == "human":
            msgs.append(f"{item}: {t!r} is not a special item's motion type ({choices})")
        elif ONLY.get(t, item) != item:
            msgs.append(f"{item}: {t!r} is {ONLY[t]}'s own motion type")
    return msgs


def type_of_selection(catalog, selection, config=None):
    """(motion type, special item or None, assigned in the file?) of a combination."""
    item = catalog.selected(SPITEM_SLOT, selection)
    config = load() if config is None else config
    if not item or not catalog.item(SPITEM_SLOT, item):
        suit = catalog.selected(SUIT_SLOT, selection)  # an animal suit worn as the outfit: its arms stay put
        if suit and suit in suits():
            return SUIT, suit, True
        for slot in regions.HEAVY_SLOTS:  # an outfit of too many points: the legs stay still
            heavy = catalog.selected(slot, selection)
            if heavy and leg_fixed(catalog, slot, heavy):
                return LEGFIX, heavy, True
        return "human", None, False
    t = config.get(item)
    return (t, item, True) if t in TYPES and t != "human" else (DEFAULT, item, False)
