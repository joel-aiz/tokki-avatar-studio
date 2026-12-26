"""The studio's motions for the pose rig lab: per motion the face 인상 1 (faceexpression001-01) baked to stills, and the
body's channels per frame converted to the lab's rig, with the lab's own additions.

usage (build.py runs it): AVATAR_CATALOG_DIR=tests/fixtures/catalog AVATAR_USER_MOTIONS_DIR=<an empty folder> \
         .venv/bin/python tools/pose_rig_lab/studio_motions.py <out.json> [names]
  (no names: every motion of motions.ALL)

The body, frame by frame (K = 0.3665: the studio canvas onto the lab's drawing, the eyes matched):
  head.rotate -> head; head.translate × K -> head.ox/oy; root.rotate -> ra; root.translate × K -> rx/ry;
  upperarm/forearm rotate -> upper/fore (+ the lab's rest); thigh/shin rotate -> thigh/calf.
Added (the lab can do what the studio's flat rig cannot):
  turn   the face turns over its sphere toward where the head moves: pitch = head.ty / 7, turn = head.tx / 2.4
  hang   the arms hang as the hips tilt: upper arms -0.5 × root.rotate 3 frames late, forearms -0.3 × 5 frames late
  breath root.scale y: a stretch lifts the body (ry), a squash lowers it and bends the knees (unless the studio
         moves the legs itself)
  front  the studio's arm copies in front of the body (arm_front_R/L opacity) -> the lab's front copy of that forearm
"""
import copy
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(Path(__file__).parent))

import catalog_rig  # noqa: E402
import motions  # noqa: E402
from catalog_model import Catalog  # noqa: E402
from export_svg import export_svg  # noqa: E402
from smil_bake import bake  # noqa: E402

K = 0.3665
REST_ARM = 64
MOVED_BY_LAB = {"root", "body", "neck", "head", "headitem"}


def series(m, bone, ch, idx=None, default=0.0):
    bm = m.bones.get(bone)
    tr = getattr(bm, ch, None) if bm else None
    if tr is None:
        return np.full(m.frames + 1, default, float)
    v = np.array([tr.value(f) for f in range(m.frames + 1)], float)
    return v if idx is None else v[:, idx]


def late(v, n):
    """v n frames late, eased back to v's end over the last n frames (so the motion still ends at rest)."""
    if not n:
        return v
    out = np.concatenate([np.full(n, v[0]), v[:-n]])
    w = np.clip((len(v) - 1 - np.arange(len(v))) / n, 0, 1)
    return v[-1] + (out - v[-1]) * w


# ---- an arm pose per motion ----
# Targets in the lab's angles (upper arm from the T pose, forearm from its upper arm; the rest is upper ∓64, forearm 0).
# L is the screen's left: its upper arm goes out/up toward 0, its forearm folds in toward the chest with − (and the
# screen-right arm mirrored). The poses are what the drawn parts allow: the hands reach the chin at most (the head is
# wider than an arm), so nothing goes over the head or the face. Hands behind the back cannot be: the arms are
# drawn over the legs, so the hands showed in front of the crotch.
CLASP_CHEST = {"upperL": -40, "foreL": -132, "upperR": 40, "foreR": 132, "front": ["foreL", "foreR"]}   # 동작04's hands at the chest
CLASP_LOW = {"upperL": -36, "foreL": -110, "upperR": 36, "foreR": 110, "front": ["foreL", "foreR"]}      # hands together low in front
HIPS = {"upperL": -35, "foreL": -98, "upperR": 35, "foreR": 98}                                         # hands on the hips
CROSSED = {"upperL": -58, "foreL": -118, "upperR": 62, "foreR": 128, "front": ["foreL", "foreR"]}        # arms crossed: the lab's pose 팔짱 (folded past ~140° the hands only rose to the chest)
DEFEND = {"upperL": -48, "foreL": -150, "upperR": 48, "foreR": 150, "front": ["foreL", "foreR"]}         # hands up before the chest
HIP_L = {"upperL": -35, "foreL": -98}
LIMP = {"upperL": -71, "foreL": -6, "upperR": 71, "foreR": 6}                                           # arms hanging heavy
CHIN_L = {"upperL": -64, "foreL": -160, "front": ["foreL"]}                                              # CHIN_R mirrored (동작02's own hand, reached the other way round, folded the elbow through its upper arm: 223)
CHIN_R = {"upperR": 64, "foreR": 160, "front": ["foreR"]}  # the studio's think (THINK_ARM): 동작02 mirrored met the cheek, not the chin
PROP_L = {"upperL": -56, "foreL": -100, "front": ["foreL"]}                                              # the other arm across the belly
PROP_R = {"upperR": 56, "foreR": 100, "front": ["foreR"]}
CHEST_R = {"upperR": 56, "foreR": 122, "front": ["foreR"]}                                               # a hand on the chest
CHEST_L = {"upperL": -56, "foreL": -122, "front": ["foreL"]}
HOORAY = {"upperL": -18, "foreL": 55, "upperR": 18, "foreR": -55}                                       # a V beside the head
SCRATCH_R = {"upperR": 14, "foreR": -122}                                                                # the hand behind the head
IDEA_R = {"upperR": 50, "foreR": -112}                                                                   # a hand up by the shoulder
EXPLAIN_R = {"upperR": 54, "foreR": -48}                                                                 # a forearm up, explaining


def P(*parts, keep=(), wig=(), dip=0, label="", act=None, behind=False):
    """A pose of parts (later ones win); keep: channels the studio's own track keeps (its arm is the point);
    wig: [(channel, amplitude, period frames)] while it holds; dip: knees bent (deg) while it holds."""
    pose, front = {}, []
    for p in parts:
        pose.update({k: v for k, v in p.items() if k != "front"})
        front += [b for b in p.get("front", []) if b not in front]
    return {"pose": pose, "front": front, "keep": set(keep), "wig": list(wig), "dip": dip, "label": label, "act": act,
            "behind": behind}


# behind=True: the arms are drawn behind the legs, pelvis and torso from the frame they start to move till they are
# back at the rest (at the rest they touch nothing, so the switch does not show). The frames go out as "behind".
BEHIND_SPANS = {}
BEHIND = {"upperL": -72, "foreL": -67, "upperR": 72, "foreR": 67}  # the lab's pose 뒷짐: the hands hidden behind the hips


def note_behind(m, spec, *weights):
    if spec.get("behind"):
        moving = np.flatnonzero(np.max(weights, axis=0) > 1e-3)
        BEHIND_SPANS[m.name] = [int(moving[0]), int(moving[-1]) + 1]


# Acting for a pose (act=A(...)): how the body goes into it and holds it, not only the arms.
#   tin, tout: frames into the pose and back (fast for a fright, slow for a bow)
#   over: how far the arms pass the pose before they settle (0.1 = 10%)
#   lead: "L" or "R", the arm that goes first; the other follows `lag` frames later; a forearm 2 frames after its upper arm
#   body: channels held with the pose (torso tilt, face.turn/pitch, head tilt, head.oy, ry sink, rx shift, legs)
#   lift: "L"/"R", amount 0..1 — that knee up as 동작01's
#   antic: channels pushed the other way for a moment just before (a dip before a jump)
#   live: a breath while it holds (degrees on the upper arms, a third of it as px on the body's height)
def A(tin=9, tout=11, over=0.0, lead=None, lag=3, body=None, lift=None, antic=None, antic_frames=6, live=0.6, says=""):
    return {"tin": tin, "tout": tout, "over": over, "lead": lead, "lag": lag, "body": body or {}, "lift": lift,
            "antic": antic or {}, "antic_frames": antic_frames, "live": live, "says": says}


LIFT = {"thigh": (-0.874, -12.877), "calf": (-2.234, -19.553)}  # 동작01's lifted knee, as the lab's liftKeys
SULK_LEAN = {"rx": -1.5, "thighR": -2.5, "calfR": 4.5}           # the weight on the screen-left leg, the other knee easy


POSES = {
    "talk": P(EXPLAIN_R, wig=[("foreR", 9, 15)], label="오른손을 들어 말에 맞춰 흔듦"),
    "smile": P(CLASP_LOW, label="손을 앞에 모음"),
    "hop": P(HOORAY, keep=["foreL", "foreR"], label="뛸 때 팔을 V로 벌림"),
    "cry": P(LIMP, label="팔이 축 늘어짐"),
    "tired": P(LIMP, dip=3, label="팔이 축 늘어지고 무릎이 풀림"),
    "nervous": P({**CLASP_CHEST, "foreL": -118, "foreR": 118}, wig=[("foreL", 6, 6), ("foreR", -6, 6)], label="가슴 앞에서 손을 꼼지락"),
    "scared": P(DEFEND, dip=6, wig=[("foreL", 2, 4), ("foreR", -2, 4)], label="손을 가슴 앞으로 올려 움츠리고 떪",
                act=A(tin=8, tout=12, lead="R", lag=1, live=0,  # (no over: back_out goes nearly all the way in its first frames, 140 deg of an elbow in one)
                      body={"ry": 2.5, "head.oy": 2.5, "torso": -4, "head": -4, "face.turn": -0.35},
                      says="8프레임에 확 움츠림, 몸을 낮추고 목을 움츠리며 몸통·얼굴을 화면 왼쪽으로 피함")),
    "think": P(PROP_L, keep=["upperR", "foreR"], label="왼팔로 턱 괸 팔꿈치를 받침"),
    "wink": P(HIP_L, {"upperR": 56, "foreR": -128}, label="한 손은 허리, 한 손은 얼굴 옆으로"),
    "shy": P(CLASP_LOW, label="손을 앞에 모음"),
    "love": P(CLASP_CHEST, label="가슴 앞에서 손을 맞잡음"),
    "bored": P(HIP_L, {"upperR": 70}, wig=[("upperR", 3, 30)], label="한 손은 허리, 한 팔은 축 늘어져 흔들림"),
    "sulky": P(CROSSED, label="팔짱",
               act=A(tin=8, tout=12, lead="L", lag=4,
                     body={"face.turn": 0.5, "face.pitch": -0.15, "head": 5, "torso": -2.5, **SULK_LEAN},
                     says="왼팔 먼저, 오른팔이 4프레임 뒤 위로 겹치며 팔짱, 얼굴을 홱 돌리고 턱을 들며 한쪽 다리에 체중")),
    "tease": P(HIP_L, CHIN_R, label="손으로 입가를 가리고 키득"),
    "celebrate": P(HOORAY, keep=[], label="팔을 V로 벌려 만세",
                   act=A(tin=6, tout=12, over=0.18, lead="R", lag=2, lift="R", live=0,
                         antic={"upperL": -12, "upperR": 12, "ry": 2, "thighL": 4, "calfL": -6, "thighR": -4, "calfR": 6},
                         says="들기 전 팔과 무릎을 살짝 내렸다가 팔을 튕기듯 V로(지나쳤다 멈춤), 오른 무릎을 들어 올림")),
    "touched": P(CLASP_CHEST, wig=[("foreL", 2, 4), ("foreR", -2, 4)], label="가슴 앞에서 손을 맞잡고 떪"),
    "doubt": P(CHIN_L, PROP_R, label="턱을 괴고 다른 팔로 받침"),
    "unamused": P(HIPS, label="허리에 손"),
    "disgust": P({**DEFEND, "foreL": -122, "foreR": 122, "upperL": -52, "upperR": 52}, label="손을 앞으로 내밀어 밀어냄"),
    "curious": P(BEHIND, label="뒷짐을 지고 갸웃", behind=True,
                 act=A(tin=10, tout=12, lead="L", lag=2, live=0.5, says="왼팔 먼저, 오른팔이 2프레임 뒤 따라 뒷짐")),
    "awkward": P(SCRATCH_R, wig=[("foreR", 8, 8)], label="뒷머리를 긁음"),
    "relief": P(CHEST_R, label="가슴에 손을 얹음"),
    "realize": P(IDEA_R, label="손을 번쩍 듦"),
    "nod": P({**CLASP_LOW, "upperL": -50, "foreL": -96, "upperR": 50, "foreR": 96}, label="손을 앞에 모으고 끄덕임"),
    "shake": P({"upperR": 46, "foreR": 135, "front": ["foreR"]}, wig=[("foreR", 12, 8)], label="손을 가슴 앞에서 저음"),
    "expect": P(CLASP_CHEST, wig=[("ry", -1, 10)], label="가슴 앞에서 손을 맞잡고 들썩임"),
    "look_around": P({**HIP_L, "front": ["foreL"]}, label="한 손은 허리(손이 몸 앞)",
                     act=A(lead=None, live=0.5, says="허리에 얹은 손이 몸통 앞에 보임")),
    "sorry": P(CLASP_CHEST, label="손을 모아 사과",
               act=A(tin=14, tout=16, lead="R", lag=3,
                     body={"face.pitch": 0.55, "head.oy": 2.5, "ry": 2.0, "head": -2,
                           "thighL": 3, "calfL": -4.5, "thighR": -3, "calfR": 4.5},
                     says="천천히 손을 모으며 고개를 숙이고 몸을 낮추고 무릎을 굽혀 꾸벅")),
    "listen": P(CLASP_LOW, label="손을 앞에 모으고 들음"),
    "ponder": P(CHIN_R, PROP_L, label="턱을 괴고 다른 팔로 받침"),
    "thanks": P(CHEST_L, keep=["upperR", "foreR"], label="두 손을 가슴에"),
    "sway": P({"upperL": -48, "upperR": 48}, wig=[("upperL", 6, 30), ("upperR", 6, 30)], label="팔을 벌려 흔듦"),
}
IN, OUT = 9, 11  # frames into the pose and back to the rest


def pose_weight(m):
    """0 → 1 → 0 over the expression (the motion's face_span, or all but its ends), eased."""
    on, off = m.face_span or (8, m.frames - 8)
    on, off = max(on, IN / 2 + 1), min(off, m.frames - OUT / 2 - 1)  # back at rest by the first and the last frame
    f = np.arange(m.frames + 1, dtype=float)
    a = np.clip((f - (on - IN / 2)) / IN, 0, 1)
    b = np.clip(((off + OUT / 2) - f) / OUT, 0, 1)
    w = np.minimum(a, b)
    return w * w * (3 - 2 * w), on


def smooth(x):
    return x * x * (3 - 2 * x)


def back_out(x, over):
    """0 → 1 passing 1 by about `over` before it settles (easeOutBack)."""
    s_ = over * 17
    return 1 + (s_ + 1) * (x - 1) ** 3 + s_ * (x - 1) ** 2


def act_weights(m, act):
    """weight(delay, over) → 0..1..0 over the expression with that delay; and the anticipation bump; on."""
    on, off = m.face_span or (8, m.frames - 8)
    tin, tout, maxd = act["tin"], act["tout"], act["lag"] + 2
    on = max(on, tin / 2 + 1 + (act["antic_frames"] if act["antic"] else 0))
    off = min(off, m.frames - tout / 2 - 1 - maxd)
    f = np.arange(m.frames + 1, dtype=float)

    def weight(delay=0, over=0.0):
        a = np.clip((f - (on - tin / 2 + delay)) / tin, 0, 1)
        b = np.clip(((off + tout / 2 + delay) - f) / tout, 0, 1)
        rise = back_out(a, over) if over else smooth(a)
        return np.where(f < (on + off) / 2, rise, smooth(b))

    start = on - tin / 2
    x = np.clip((f - (start - act["antic_frames"])) / (act["antic_frames"] + tin / 2), 0, 1)
    bump = np.sin(np.pi * x) ** 2
    return weight, bump, on, off


# a smaller face turn where the studio's own face already moves its mouth aside: think's mouth slides right, and the
# turn (0.6 at the head's 2.2 px) carried it further right of the nose
FACE_TURN_CAP = {"think": 0.0}  # its face moves +3.6 and its mouth +6 (studio px) on their own: no more turn on top


def body(m):
    n = m.frames + 1
    ch, added = {}, []
    ch["head"] = series(m, "head", "rotate")
    tx, ty = series(m, "head", "translate", 0), series(m, "head", "translate", 1)
    ch["head.ox"], ch["head.oy"] = tx * K, ty * K
    ra = series(m, "root", "rotate")
    ch["ra"] = ra
    ch["rx"], ch["ry"] = series(m, "root", "translate", 0) * K, series(m, "root", "translate", 1) * K
    for side in "LR":
        rest = -REST_ARM if side == "L" else REST_ARM
        ch[f"upper{side}"] = rest + series(m, f"upperarm_{side}", "rotate")
        ch[f"fore{side}"] = series(m, f"forearm_{side}", "rotate")
        ch[f"thigh{side}"] = series(m, f"thigh_{side}", "rotate")
        ch[f"calf{side}"] = series(m, f"shin_{side}", "rotate")
    # turn: the face over its sphere toward the head's move
    # (a head that goes down while it shrinks is the breath's hold, studio breath_head: no nod in it)
    breath = np.ptp(series(m, "head", "scale", 1, 100.0)) > 0.1
    if np.abs(tx).max() > 0.05 or (np.abs(ty).max() > 0.05 and not breath):
        ch["face.pitch"] = np.zeros_like(ty) if breath else np.clip(ty / 7, -0.6, 0.8)
        cap = FACE_TURN_CAP.get(m.name, 0.6)
        ch["face.turn"] = np.clip(tx / 2.4, -cap, cap)
        added.append("얼굴이 고개가 움직이는 쪽으로 입체로 돎")
    # the pose: from the rest to the motion's arm pose and back, over its expression
    pose_front = []
    spec = POSES.get(m.name)
    if spec and spec["act"]:
        act = spec["act"]
        weight, bump, on, off = act_weights(m, act)
        f = np.arange(n, dtype=float)
        w = weight()
        delay_of = lambda k: (act["lag"] if act["lead"] and not k.endswith(act["lead"]) else 0) + (2 if k.startswith("fore") else 0)
        for k, target in spec["pose"].items():
            if k in spec["keep"]:
                continue
            rest = -REST_ARM if k == "upperL" else REST_ARM if k == "upperR" else 0.0
            ch[k] = rest + weight(delay_of(k), act["over"]) * (target - rest)
        for k, v in act["body"].items():
            ch[k] = ch.get(k, np.zeros(n)) + w * v
        for k, v in act["antic"].items():
            ch[k] = ch.get(k, np.zeros(n)) + bump * v
        if act["lift"]:
            side, sx = act["lift"], 1 if act["lift"] == "R" else -1
            wl = weight(3)
            for bone in ("thigh", "calf"):
                ch[f"{bone}{side}.ox"] = ch.get(f"{bone}{side}.ox", np.zeros(n)) + wl * sx * LIFT[bone][0]
                ch[f"{bone}{side}.oy"] = ch.get(f"{bone}{side}.oy", np.zeros(n)) + wl * LIFT[bone][1]
        for k, amp, period in spec["wig"]:
            ch[k] = ch.get(k, np.zeros(n)) + w * amp * np.sin(2 * np.pi * (f - on) / period)
        if spec["dip"]:
            for k, sign in (("thighL", 1), ("calfL", -1.5), ("thighR", -1), ("calfR", 1.5)):
                ch[k] = ch.get(k, np.zeros(n)) + w * spec["dip"] * sign
        if act["live"]:
            # a breath while it holds: one slow cycle over the hold, 0 where the pose comes and goes
            hold = np.clip((f - on) / max(off - on, 1), 0, 1)
            br = w * np.sin(np.pi * hold) ** 2 * np.sin(2 * np.pi * (f - on) / 45)
            for k, sign in (("upperL", -1), ("upperR", 1)):
                if k in ch:
                    ch[k] = ch[k] + sign * act["live"] * br
            ch["ry"] = ch.get("ry", np.zeros(n)) - act["live"] / 3 * br
        # the copy on top within the first sixth of the arm's way, while the hand is still beside the body: faded over
        # the whole move (or a third of it) the hand showed see-through over the body
        pose_front = [(b, np.clip(6 * weight(delay_of(b)), 0, 1)) for b in spec["front"]]
        added.insert(0, "팔 자세: " + spec["label"])
        added.insert(1, "연기: " + act["says"])
        note_behind(m, spec, *[weight(delay_of(k)) for k in spec["pose"]])
    elif spec:
        w, on = pose_weight(m)
        f = np.arange(n, dtype=float)
        for k, target in spec["pose"].items():
            if k in spec["keep"]:
                continue
            rest = -REST_ARM if k == "upperL" else REST_ARM if k == "upperR" else 0.0
            ch[k] = rest + w * (target - rest)  # the studio's own small arm moves give way to the pose
        for k, amp, period in spec["wig"]:
            ch[k] = ch.get(k, np.zeros(n)) + w * amp * np.sin(2 * np.pi * (f - on) / period)
        if spec["dip"]:
            for k, sign in (("thighL", 1), ("calfL", -1.5), ("thighR", -1), ("calfR", 1.5)):
                ch[k] = ch.get(k, np.zeros(n)) + w * spec["dip"] * sign
        pose_front = [(b, w) for b in spec["front"]]
        added.insert(0, "팔 자세: " + spec["label"])
        note_behind(m, spec, w)
    # hang: the arms keep hanging as the hips tilt
    if np.abs(ra).max() > 0.3:
        for side in "LR":
            ch[f"upper{side}"] = ch[f"upper{side}"] - 0.5 * late(ra, 3)
            ch[f"fore{side}"] = ch[f"fore{side}"] - 0.3 * late(ra, 5)
        added.append("몸이 기울면 팔이 늦게 따라 늘어짐")
    # breath: the root's vertical scale as a lift, or a dip with the knees
    sy = series(m, "root", "scale", 1, 100.0)
    if np.abs(sy - 100).max() > 0.2:
        ch["ry"] = ch["ry"] - (sy - 100) * 0.8
        legs_moved = any(np.abs(ch[k]).max() > 0.1 for k in ("thighL", "thighR", "calfL", "calfR"))
        if (sy < 99.5).any() and not legs_moved:
            dip = np.clip(100 - sy, 0, None)
            ch["thighL"], ch["calfL"] = 3 * dip, -4.5 * dip
            ch["thighR"], ch["calfR"] = -3 * dip, 4.5 * dip
            added.append("몸이 눌리면 무릎이 굽음")
        added.append("숨·들썩임을 몸 높이로")
    # front: the forearm in front of the body as the studio's arm copy shows
    front, bones = np.zeros(n), []
    for side in "LR":
        tr = m.opacity.get(f"arm_front_{side}")
        if tr is not None and not tr.is_constant():
            front = np.maximum(front, np.array([tr.value(f) for f in range(n)], float) / 100)
            bones.append(f"fore{side}")
    for b, w in pose_front:
        front = np.maximum(front, w)
        if b not in bones:
            bones.append(b)
    if bones:
        ch["front"] = front
        added.append("손이 몸 앞으로 올 때 아래팔 사본을 서서히 앞으로")
    # only the channels that move; values rounded
    out = {k: [round(float(x), 3) for x in v] for k, v in ch.items() if np.ptp(v) > 1e-3}
    return out, bones, added


def compact(values):
    """values[i] (a string per frame) as its distinct strings and an index per frame."""
    out = []
    for per in values:
        u = list(dict.fromkeys(per))
        idx = {s: j for j, s in enumerate(u)}
        out.append({"u": u, "k": [idx[s] for s in per]})
    return out


out_path, names = Path(sys.argv[1]), sys.argv[2:]
cat = Catalog()
head_box = catalog_rig.reference_head_box(cat)
_, rig, canvas, owned = catalog_rig.item_rig(cat, "faceexpression", "faceexpression001-01", head_box)
face_rig = copy.copy(rig)
face_rig.parts = [p for p in rig.parts if p["name"] in owned]
chain = set()
for p in face_rig.parts:
    b = p.get("bone")
    while b:
        chain.add(b)
        b = rig.bones[b].parent if b in rig.bones else None
# the studio stacks items by band: the face's parts behind the body (< 0), under the front hair (< 585), over it
HAIR_BAND = cat.bands["front_hair"]
def band_layer(band):
    return "back" if band < 0 else "under" if band < HAIR_BAND else "over"
layer_rigs = {}
for layer in ("back", "under", "over"):
    r = copy.copy(face_rig)
    r.parts = [p for p in face_rig.parts if band_layer(owned[p["name"]][1]) == layer]
    if r.parts:
        layer_rigs[layer] = r
print({k: len(v.parts) for k, v in layer_rigs.items()})
labels = json.loads((ROOT / "catalog" / "motion_layers.json").read_text())["motions"]
names = names or [make().name for make in motions.ALL]
out = {"xform": [K, 0, 0, K, 0.1116, 0.0956], "motions": {}}
for name in names:
    m = getattr(motions, name)()
    ch, front_bones, added = body(m)
    fm = copy.deepcopy(m)
    for b in [b for b in fm.bones if b in MOVED_BY_LAB or b not in chain]:
        del fm.bones[b]
    layers = {}
    for layer, rig_of in layer_rigs.items():
        svg = export_svg(rig_of, fm, canvas)
        template, values = bake(svg[svg.index(">") + 1:svg.rindex("</svg>")], m.frames)
        if re.search(r"<(path|circle|ellipse|rect|polygon|line|polyline)\b", template):
            layers[layer] = {"template": template, "values": compact(values)}
    out["motions"][name] = {"label": labels.get(name, {}).get("label", name), "frames": m.frames, "layers": layers,
                            "body": ch, "front": front_bones, "added": added, "behind": BEHIND_SPANS.get(name),
                            "tints": {r: [t[0], [[k, v] for k, v in t[1].keys]] for r, t in m.tints.items()}}
    size = len(json.dumps(out["motions"][name])) // 1024
    print(f"{name:12s} {m.frames:3d}f {size:4d} KB  body {sorted(ch)}  front {front_bones}")
out_path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
print("total", out_path.stat().st_size // 1024, "KB")
