"""The joints an avatar moves at, and how far: the one place the 리깅 tab, 모아보기, the motions and the acting read.

The way settled by turning the joints by hand (in what is 모아보기 now, tools/joint_split): the limbs bend where the engine bends them, each point moved by its
bones' weights (weights.region_weights) over the pieces the outfits are cut into (regions.py, splitting.py).

- The shoulders stay put. An upper arm turned out opens the armpit and the sleeve's seam on every outfit
  (docs/emotion-motion-guide.md 3.5), so a pose turns the elbow alone; only a breath sways the upper arm a little
  (SHOULDER_SWAY, motions.breath_arms).
- The elbows bend both ways: raised outward, or folded in front of the body (the arm's copies drawn in front then:
  auto_rig.arm_front_copies).
- The hips open sideways a little and the knees bend a little: the avatar faces the viewer, so a step forward or back
  does not show (docs/outfit-regions.md 다리 모션 범위).
- Under a skirt, a coat or a dress the legs turn only as far as they stay inside it (leg_limits: by the item).

What is drawn over what while the limbs move (ORDER): the body, the legs (the screen-right one over the left), the
screen-left arm, the screen-right arm. At rest the picture is as it is drawn; the order is taken on when a motion needs
it (an arm folding in front of the body).
"""
import json
import os
from pathlib import Path

import numpy as np

SHOULDER_SWAY = 2.5   # degrees an upper arm sways out at the most, with a breath (motions.BREATH_ARMS)

# How far the elbows, the hips and the knees turn: catalog/joint_rules.json (a git file; the studio's 리깅 tab 각도 룰
# writes it, save_rules), read once as this module is imported (the studio server runs itself again after a save).
# ELBOW: forearm_L + raises it outward, - folds it in front of the body; forearm_R the other way round (the
# screen-right arm turns clockwise to fold in). HIP_OUT: a thigh opens outward (15 looks natural, 20 is a jump's; 30
# creases a short's hip); HIP_IN: closes inward (at 15 the legs lie over each other); KNEE: either way (60 looks like
# a kick). AVATAR_JOINT_RULES: another file (tests).
RULES_FILE = Path(os.environ.get("AVATAR_JOINT_RULES") or Path(__file__).resolve().parent.parent / "catalog" / "joint_rules.json")
# what the studio may set, degrees each way: (the 리깅 tab's names, the most): an elbow folded in or raised out, the
# hips opened or closed, a knee bent
EDITABLE = {"foldL": 180, "raiseL": 180, "raiseR": 180, "foldR": 180, "hipOut": 60, "hipIn": 45, "knee": 90}


def _read(path=None):
    data = json.loads(Path(path or RULES_FILE).read_text(encoding="utf-8"))
    elbow = {s: (float(data["elbow"][s][0]), float(data["elbow"][s][1])) for s in "LR"}
    return elbow, float(data["hipOut"]), float(data["hipIn"]), float(data["knee"])


ELBOW, HIP_OUT, HIP_IN, KNEE = _read()
FOLD_FROM = 0.5       # degrees an elbow folds in from which the arm is in front of the body (its copies shown)
FRONT_LINE_FROM = 40.0  # degrees folded past which the copies' outline shows (at rest a line popped up round the arm)
ORDER = ("body", "leg_L", "leg_R", "arm_L", "arm_R")  # back to front, while the limbs move

# under a skirt (leg_limits): the leg's pixels that may lie beside it at the most, and the angles tried
SKIRT_OUT = 40        # px (as tools/outfit_check.py LIMITS "poke")
SKIRT_STEPS = 5.0     # degrees between the angles tried
LEG_SLACK = 2         # px past the skirt's side edge a leg's pixel is still under it
HEM_END = 6           # px in from the skirt's side its hem's end is read over


def hip(side):
    """(lo, hi) degrees of thigh_<side>: thigh_L turns clockwise (+) to open outward, thigh_R the other way."""
    return (-HIP_IN, HIP_OUT) if side == "L" else (-HIP_OUT, HIP_IN)


def knee(side):
    return (-KNEE, KNEE)


def fold(side, fore):
    """How many degrees the forearm is folded in front of the body (0: at rest or raised outward)."""
    return max(0.0, -fore if side == "L" else fore)


def clamp(v, lo, hi):
    return max(lo, min(hi, float(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def clean_arm(side, fore):
    return clamp(fore, *ELBOW[side])


def clean_leg(side, thigh, shin, limits=None):
    """(thigh, shin) degrees within the rules, and within an avatar's own limits (leg_limits) when given."""
    lo, hi = hip(side)
    out_max = (limits or {}).get("hipOut", HIP_OUT)
    in_max = (limits or {}).get("hipIn", HIP_IN)
    lo, hi = (max(lo, -in_max), min(hi, out_max)) if side == "L" else (max(lo, -out_max), min(hi, in_max))
    k = (limits or {}).get("knee", KNEE)
    return clamp(thigh, lo, hi), clamp(shin, -k, k)


def limit(bone):
    """(lo, hi) degrees a limb's bone may turn (None for any other bone): the shoulder its sway, the elbow, the hip
    and the knee their ranges."""
    kind, _, side = bone.rpartition("_")
    if side not in ("L", "R"):
        return None
    return {"upperarm": (-SHOULDER_SWAY, SHOULDER_SWAY), "forearm": ELBOW[side], "thigh": hip(side),
            "shin": knee(side)}.get(kind)


def conform(motion):
    """The motion with its limbs' turns within the rules (limit): a key past a joint's range is brought to its end.
    Every motion goes through it (motions.ALL, the acting's, a pose of the 리깅 tab), so a new one keeps the rules by
    itself; the motion itself when it is within them already."""
    import dataclasses

    from rig_model import Track
    bones = {}
    for name, bm in motion.bones.items():
        lim = limit(name)
        if lim is None or bm.rotate is None:
            continue
        keys = [(f, min(max(float(v), lim[0]), lim[1])) for f, v in bm.rotate.keys]
        if any(abs(k[1] - float(v)) > 1e-9 for k, (_, v) in zip(keys, bm.rotate.keys)):
            bones[name] = dataclasses.replace(bm, rotate=Track(keys, list(bm.rotate.eases)))
    return dataclasses.replace(motion, bones={**motion.bones, **bones}) if bones else motion


def options():
    """The rules as the 리깅 tab takes them."""
    return {"shoulderSway": SHOULDER_SWAY, "elbow": ELBOW, "hip": {s: hip(s) for s in "LR"},
            "knee": {s: knee(s) for s in "LR"}, "foldFrom": FOLD_FROM, "frontLineFrom": FRONT_LINE_FROM,
            "order": list(ORDER)}


def _leg_motion(thigh, shin):
    """Both legs turned alike, outward by `thigh` and their knees by `shin` (frame 1; frame 0 at rest)."""
    from rig_model import BoneMotion, Motion, Track
    turn = lambda deg: BoneMotion(rotate=Track([(0, 0.0), (1, float(deg))]))  # noqa: E731
    return Motion("legs", 30, 1, bones={"thigh_L": turn(thigh), "thigh_R": turn(-thigh),
                                        "shin_L": turn(shin), "shin_R": turn(-shin)})


def _pieces(rig, names, labels):
    """[(skin, attrs, canvas points)] of the outlines of the parts' cut pieces of these regions (data-region)."""
    import xml.etree.ElementTree as ET

    import splitting
    from catalog_rig import ROOT
    out = []
    for part in rig.parts:
        if part["name"] not in names or "/regions/" not in str(part.get("svg", "")) or part["name"] not in rig.skins:
            continue
        for el in ET.parse(ROOT / part["svg"]).getroot().iter():
            if not (el.tag.endswith("path") and el.get("d") and el.get("data-region") in labels) or \
                    el.get("fill", "none") == "none":
                continue
            shape = splitting._to_pathops(el.get("d"), el.get("fill-rule"), (part["x"], part["y"]))
            for c in splitting._outlines(shape):
                pts = np.array([pt for _, pts in c for pt in pts], float)
                if len(pts) >= 3:
                    out.append((rig.skins[part["name"]], dict(el.attrib), _dense(pts)))
    return out


def _dense(pts, step=4.0):
    """The closed outline with a point every `step` px along its sides: a long straight side has points at its ends
    alone, and would stay straight where the leg under it bends at the hip."""
    out = []
    for a, b in zip(pts, np.roll(pts, -1, axis=0)):
        n = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        out.extend(a + (b - a) * t for t in np.arange(n) / n)
    return np.array(out)


def _mask(pieces, shape, rig=None, motion=None, frame=0):
    """The pieces filled on the canvas, as they are at the motion's frame (at rest without one)."""
    import cv2
    out = np.zeros(shape, np.uint8)
    for skin, attrs, pts in pieces:
        if motion is not None:
            pts = skin.deform(rig, motion, frame, pts, **skin.context_for(pts, attrs))
        cv2.fillPoly(out, [np.round(pts).astype(np.int32)], 1)
    return out.astype(bool)


def legs_outside(rig, canvas, names, motion, frame, _cache=None, mask=False):
    """How many px of the body's legs lie beside the outfit's skirt at the motion's frame (the skirt: the parts'
    pieces that do not go with a leg, regions TORSO and SKIRT: a skirt, a coat's or a dress's hem): a leg's pixel past
    the skirt's side (LEG_SLACK) and above the hem's end on that side. A skirt flares with the thighs (regions.SKIRT)
    and keeps the legs inside; a knee bent under a robe brings the shin out of its side. A leg showing under a hem,
    lifted or tilted as the skirt flared, is not outside it. mask: those pixels instead of their number."""
    import regions
    W, H = canvas
    c = _cache if _cache is not None else {}
    if "skirt" not in c:
        c["skirt"] = _pieces(rig, names, (str(regions.TORSO), str(regions.SKIRT)))
        legs = _mask(_pieces(rig, {"body"}, (str(regions.LEG_L), str(regions.LEG_R))), (H, W))
        ys, xs = np.nonzero(legs)
        c["legs"] = np.stack([xs, ys], axis=1).astype(float)
    out = np.zeros((H, W), bool)
    if not c["skirt"] or not len(c["legs"]):
        return out if mask else 0
    skirt = _mask(c["skirt"], (H, W), rig, motion, frame)
    skirt[:int(round(rig.geometry["crotch_y"])) + 1] = False
    cols = np.flatnonzero(skirt.any(axis=0))
    if not len(cols):
        return out if mask else 0
    x0, x1 = cols[0], cols[-1]
    bottom = H - 1 - skirt[::-1].argmax(axis=0)  # the hem, per column
    hem = {x0: bottom[x0:x0 + HEM_END + 1][skirt.any(axis=0)[x0:x0 + HEM_END + 1]].max(),
           x1: bottom[x1 - HEM_END:x1 + 1][skirt.any(axis=0)[x1 - HEM_END:x1 + 1]].max()}
    moved = np.round(rig.skins["body"].deform(rig, motion, frame, c["legs"])).astype(int)
    moved = moved[(moved[:, 1] >= 0) & (moved[:, 1] < H) & (moved[:, 0] >= 0) & (moved[:, 0] < W)]
    x, y = moved[:, 0], moved[:, 1]
    beside = ((x < x0 - LEG_SLACK) & (y < hem[x0] - LEG_SLACK)) | ((x > x1 + LEG_SLACK) & (y < hem[x1] - LEG_SLACK))
    if mask:
        out[y[beside], x[beside]] = True
        return out
    return int(beside.sum())


def leg_limits(rig, canvas, names):
    """{"hipOut", "hipIn", "knee"} degrees the legs may turn under the item's skirt, coat or dress (its parts `names`):
    the widest of the angles tried (SKIRT_STEPS apart, up to the rules') at which the legs stay inside it (SKIRT_OUT
    px more than at rest). None for an item with nothing over the legs but what goes with them (trousers)."""
    cache = {}
    rest = legs_outside(rig, canvas, names, _leg_motion(0, 0), 0, cache)
    if not cache.get("skirt") or \
            not _mask(cache["skirt"], (canvas[1], canvas[0]))[int(rig.geometry["crotch_y"]) + 2:].any():
        return None

    def widest(top, motion_of):
        best = 0.0
        for deg in np.arange(SKIRT_STEPS, top + 0.01, SKIRT_STEPS):
            if legs_outside(rig, canvas, names, motion_of(deg), 1, cache) - rest > SKIRT_OUT:
                break
            best = float(deg)
        return best

    out = widest(HIP_OUT, lambda d: _leg_motion(d, 0))
    inward = widest(HIP_IN, lambda d: _leg_motion(-d, 0))
    bend = min(widest(KNEE, lambda d: _leg_motion(0, d)), widest(KNEE, lambda d: _leg_motion(0, -d)))
    return {"hipOut": out, "hipIn": inward, "knee": bend}


def editable():
    """The rules as the 리깅 tab's 각도 룰 sets them: {foldL, raiseL, raiseR, foldR, hipOut, hipIn, knee} (degrees)."""
    return {"foldL": -ELBOW["L"][0], "raiseL": ELBOW["L"][1], "raiseR": -ELBOW["R"][0], "foldR": ELBOW["R"][1],
            "hipOut": HIP_OUT, "hipIn": HIP_IN, "knee": KNEE}


def clean_rules(body):
    """The 각도 룰 a request sets, checked (ValueError with the reason in Korean): every one of EDITABLE, a whole number
    of degrees from 0 to its most."""
    if not isinstance(body, dict) or set(body) != set(EDITABLE):
        raise ValueError(f"각도 룰은 {', '.join(EDITABLE)}을 모두 보내야 합니다")
    out = {}
    for k, most in EDITABLE.items():
        v = body[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or not 0 <= v <= most:
            raise ValueError(f"{k}: 0에서 {most} 사이의 정수(도)여야 합니다")
        out[k] = int(v)
    return out


def save_rules(rules, path=None):
    """catalog/joint_rules.json with the 각도 룰 (clean_rules') in place, its note kept; read on the next import."""
    path = Path(path or RULES_FILE)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["elbow"] = {"L": [-float(rules["foldL"]), float(rules["raiseL"])], "R": [-float(rules["raiseR"]), float(rules["foldR"])]}
    data.update(hipOut=float(rules["hipOut"]), hipIn=float(rules["hipIn"]), knee=float(rules["knee"]))
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
