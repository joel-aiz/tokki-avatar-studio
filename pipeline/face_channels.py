"""Face channels: the face as a set of dials (0..1, or -1..1) an actor turns, instead of fixed clips.

A pose is {channel: value}; `controls` turns it into what the rig understands (morph target
weights, bone transforms, part opacity, color tints), and `pose_motion` lays poses out as the
frames of a Motion, so the pipeline renders them as it renders any motion. This is the reference
the runtime engine follows (docs/face-acting.md): the same pose must look the same there.

Channels add up: morph targets move the rest shape by weight * their offset (morph.morph_keys),
bone translations and rotations add, bone scales multiply. Channels whose parts a face lacks
(eyebrows on a face drawn without them) change nothing there.
"""
import math
from dataclasses import dataclass

from generated import BROW_LIDS, LID_REST, LID_SHAPES
from motions import (ANGER_RED, HEAD_PITCH, HEAD_TURN, ears_pitch,  # a turned, bowed head,
                     LOOK_DIRECTIONS, LOOK_HEAD, MOUTH_INNER)  # where it looks
from rig_model import LINEAR, BoneMotion, Motion, Track

GAZE = (5.0, 4.0)       # px the pupils move at full gaze (x, y): as far as the motions look
HEAD_TILT = 6.0         # degrees
HEAD_NOD = 4.0          # px the head moves down at a full nod
EYES_WIDE = (12.0, 10.0)  # % the eyes grow (x, y) wide open (surprised: 18 / 12)
CHEEK_RAISE = (4.0, 12.0)  # px up, % bigger
MOUTH_MAX = 1.0         # the mouth shapes' weights add up to this at most
TEETH_HIDE = (0.375, 0.3751)  # the drawn teeth go between these shares of shut shapes (frown, pout, small o...): at once
MOUTH_OPENING = 0.55   # the inside of an open mouth darkens this much at full opening (motions.mouth)


@dataclass(frozen=True)
class Channel:
    name: str
    label: str      # Korean, for the studio
    group: str      # 시선·머리 / 눈 / 눈썹 / 입 / 볼
    lo: float = 0.0
    hi: float = 1.0


CHANNELS = [
    Channel("gaze_x", "시선 좌우", "시선·머리", -1, 1),
    Channel("gaze_y", "시선 위아래", "시선·머리", -1, 1),
    Channel("head_tilt", "고개 기울임", "시선·머리", -1, 1),
    Channel("head_nod", "고개 숙임", "시선·머리", -1, 1),
    Channel("head_turn", "고개 돌림", "시선·머리", -1, 1),
    Channel("head_pitch", "고개 숙임·듦", "시선·머리", -1, 1),  # +: bowed (the face down in its outline), -: chin up
    Channel("blink", "깜빡임", "눈"),
    Channel("blink_L", "깜빡임 왼쪽", "눈"),
    Channel("blink_R", "깜빡임 오른쪽", "눈"),
    Channel("wink", "윙크 ^", "눈"),
    Channel("squint_L", "찡긋 왼쪽", "눈"),
    Channel("squint_R", "찡긋 오른쪽", "눈"),
    Channel("lid_heavy", "눈꺼풀 무거움", "눈"),
    Channel("lid_angry", "눈꺼풀 화남", "눈"),
    Channel("lid_sad", "눈꺼풀 슬픔", "눈"),
    Channel("lid_sulky", "눈꺼풀 시무룩", "눈"),
    Channel("lid_flat", "눈꺼풀 일자", "눈"),  # half down with a straight edge (unamused: "flat")
    Channel("eyes_wide", "눈 크게", "눈"),
    Channel("pupil_size", "눈동자 크기", "눈", -1, 1),
    Channel("teary", "촉촉한 눈", "눈"),
    Channel("eye_smile", "눈웃음 ^^", "눈"),
    Channel("brow_raise", "눈썹 올림", "눈썹"),
    Channel("brow_low", "눈썹 내림", "눈썹"),
    Channel("brow_angry", "눈썹 V자", "눈썹"),
    Channel("brow_sad", "눈썹 걱정", "눈썹"),
    Channel("brow_quirk", "눈썹 한쪽", "눈썹"),
    Channel("brow_raise_L", "눈썹 올림 왼쪽", "눈썹"),
    Channel("brow_raise_R", "눈썹 올림 오른쪽", "눈썹"),
    Channel("mouth_open", "입 벌림 (아)", "입"),
    Channel("mouth_oh", "입 오", "입"),
    Channel("mouth_e", "입 에", "입"),
    Channel("mouth_o", "입 작은 o", "입"),
    Channel("mouth_i", "입 이", "입"),
    Channel("mouth_u", "입 우", "입"),
    Channel("press_lips", "입 꾹 다물기", "입"),
    Channel("mouth_flat", "일자 입", "입"),  # a straight line (unamused: "flat")
    Channel("smile", "미소", "입"),
    Channel("smile_L", "미소 왼쪽", "입"),
    Channel("smile_R", "미소 오른쪽", "입"),
    Channel("frown", "찡그림 ∩", "입"),
    Channel("mouth_sad", "슬픈 입", "입"),
    Channel("smirk", "한쪽 입꼬리", "입"),
    Channel("grimace", "이 드러냄", "입"),
    Channel("pout", "삐죽 입", "입"),
    Channel("tongue_out", "메롱(혀)", "입"),
    *(Channel(f"mark_{m}", f"기호 {label}", "기호", 0.0, 1.5) for m, label in (
        ("anger", "빠직"), ("exclaim", "!"), ("question", "?"), ("sweat", "땀"), ("zigzag", "번개"),
        ("tension", "긴장선"), ("zzz", "zZ"), ("swirl", "소용돌이"), ("sigh", "입김"), ("sparkle", "반짝"))),
    Channel("cheek_raise", "볼 올림", "볼"),
    Channel("blush", "홍조", "볼"),
    Channel("flush_red", "붉어짐(화)", "볼"),
    Channel("asym", "좌우 비대칭", "입", -1, 1),
]
BY_NAME = {c.name: c for c in CHANNELS}

# mouth channel -> mouth target (auto_rig.MOUTH_SHAPES; the tongue and made teeth follow the mouth)
MOUTH_TARGETS = {"mouth_open": "open", "mouth_oh": "oh", "mouth_e": "e", "mouth_o": "o", "smile": "smile",
                 "smile_L": "smile_L", "smile_R": "smile_R",
                 "frown": "frown", "mouth_sad": "sad", "smirk": "smirk", "grimace": "grimace", "pout": "bored",
                 "mouth_i": "i", "mouth_u": "u", "press_lips": "press", "mouth_flat": "flat"}
# mouth shapes (auto_rig.MOUTH_SHAPES) that stay shut: the drawn upper teeth hide (motions.fade_out); a
# face's crying mouth is a frown over drawn teeth (and opens on faces without them, which have none to hide)
SHUT_SHAPES = {"frown", "sad", "smirk", "bored", "o", "cry", "press", "flat"}
SPOKEN = {"mouth_open", "mouth_oh", "mouth_e", "mouth_i", "mouth_u"}  # speech: first in the mouth (the small "o"
# is a face's: curious, not a syllable)
OPEN_SHAPES = {"open", "oh", "e", "o", "smile", "smile_L", "smile_R", "grimace", "yawn", "scream", "wobble", "i", "u"}
EXPR = "expr:"  # a pose key "expr:<name>": an expression's weight (expressions.py)
# "expr:<name>@<region>": its weight on one region of the face only (the acting brings an expression in the
# eyes first, then the brows, the mouth, the cheeks and the head); a region without one takes "expr:<name>"
REGIONS = ("eyes", "brows", "mouth", "cheeks", "head")
# "expr:<name>@lips": its weight on the mouth, as "@mouth", but the drawn teeth stay as the other faces have them (a
# feeling passing over the face, acting.GLANCE: its mouth shows, and a shut one no longer hides the teeth for a
# moment in the middle of a sentence)
LIPS = "lips"
# "expr:<name>@skin": its weight on the skin's color (anger's red, SKIN_COLORS, and the channels that tint it,
# SKIN_CHANNELS) and on the parts laid over the skin that fade with a weight (SKIN_PARTS) only, a region without one
# taking "expr:<name>". The acting gives it the held face's weight (acting.Performance.pose): a feeling passing over
# the face (a glance, a hidden feeling, a stressed word) reddened the whole face in under half a second, which
# flashed; a fear passing over a surprised or shy face did the same with the scared face's shade over the forehead
# and eyes (up to 40 in 3 frames, out within 0.4 s)
SKIN = "skin"
SKIN_COLORS = ("skin", "skin_shade")
SKIN_CHANNELS = ("flush_red",)
SKIN_PARTS = ("fear_shade",)
REGION_OF = {"brows": "brows", "expr_brows": "brows", "expr_ridge": "brows", "mouth": "mouth", "tongue": "mouth", "teeth": "mouth", "drawn_teeth": "mouth",
             "cry_mouth": "mouth", "head": "head", "cheeks": "cheeks", "flush": "cheeks", "skin": "cheeks",
             "skin_shade": "cheeks"}  # a part, bone or color role -> its region (the rest: eyes)
EXPR_BROWS = "expr_brows"   # generated.EXPR_BROWS
EXPR_RIDGE = "expr_ridge"   # generated.EXPR_RIDGE
# the brows' looks on the lids of a face that shows them there (a V: the angry lid, worried: the sad lid, low: the
# heavy lid), this much of the brows' weight: on top of the lids the
# feeling's own face brings (angry and sad lids already), so a little
BROW_ON_LIDS = {"angry": 0.35, "sad": 0.4, "low": 0.45}  # no cocked brow: one eye narrowed alone looked broken
LID_FLOOR = -0.1  # eye radii from the eye's middle (up: -): as low as a held lid comes, over the top of the pupil
EYE_TOP = -1.0    # the eye's top, in the same radii
# a held lid that comes less far than this over the eye (eye radii, at its deeper corner) comes further: as far as
# LID_THIN * sqrt(how far / LID_THIN). A mild feeling's lids (a worried face heard, sorry said softly: 인상 1's sad
# lid at a tenth) lay a hairline along the top of the eye, too thin to read (2026-10-15); a lid off the eye stays off
LID_THIN = 0.3
EXPR_BROW_SHOW = (0.24, 0.32)  # the brows' pull they start to show at, and are whole at: a calm face's lift (0.22)
# shows none, a feeling's (0.35 and up) whole brows; in between only while a face comes on (no brows held half grown)
# asym: the shapes with a side version (auto_rig.SIDE_TARGETS) that lean to one side
ASYM = {"mouth": ("smile", "sad"), "tongue": ("smile", "sad"), "brows": ("raise", "sad")}


def region_of(name):
    """The region of a part, bone or color role (REGION_OF), or of a channel (by its name)."""
    if name in REGION_OF:
        return REGION_OF[name]
    if name.startswith("brow_"):
        return "brows"
    if name.startswith(("mouth_", "smile", "frown", "smirk", "grimace", "pout", "press_", "tongue")):
        return "mouth"
    if name.startswith("head_"):
        return "head"
    if name in ("cheek_raise", "blush", "flush_red"):
        return "cheeks"
    return "eyes"
LID_TARGETS = {"lid_heavy": "heavy", "lid_angry": "angry", "lid_sad": "sad", "lid_sulky": "sulky", "lid_flat": "flat"}
BROW_TARGETS = {"brow_raise": "raise", "brow_low": "low", "brow_angry": "angry", "brow_sad": "sad",
                "brow_quirk": "quirk", "brow_raise_L": "raise_L", "brow_raise_R": "raise_R"}


def look_at(x, y, head=1.0):
    """The channels of a face looking at (x, y) (-1..1, x +: screen right, y +: down; motions.LOOK_DIRECTIONS
    names nine of them): the eyes all the way, the head part of it (motions.LOOK_HEAD) times `head` (0: the eyes
    alone). A runtime moving the face to where it looks sets these every frame, the eyes first and the head
    following them a moment later (motions.LOOK_LAG)."""
    return {"gaze_x": x, "gaze_y": y, "head_turn": LOOK_HEAD[0] * x * head, "head_pitch": LOOK_HEAD[1] * y * head}


LOOK_REACH = 240.0  # px (the canvas: about the head's width) from the eyes a point is looked at all the way
LOOK_NEAR = 0.15    # a point closer than this share of the reach: looked at straight ahead (snapped)


def look_toward(dx, dy, reach=LOOK_REACH, snap=False):
    """Where the face looks (x, y for look_at) for a point dx, dy px from the middle of the eyes on the screen
    (a touch on a phone, in the avatar's own pixels: +x right, +y down): the point's direction as it is, all
    the way from `reach` out and less nearer. snap: the nearest of the nine looks (motions.LOOK_DIRECTIONS)."""
    d = math.hypot(dx, dy)
    if d < 1e-6:
        return 0.0, 0.0
    k = min(1.0, d / reach)
    x, y = k * dx / d, k * dy / d
    if snap:
        if k < LOOK_NEAR:
            return 0.0, 0.0
        return min((v for n, v in LOOK_DIRECTIONS.items() if n != "정면"),
                   key=lambda v: (v[0] - dx / d) ** 2 + (v[1] - dy / d) ** 2)
    return x, y


class Controls:
    """What a pose sets on the rig."""

    def __init__(self):
        self.morphs = {}    # part -> {target: weight}
        self.bones = {}     # bone -> {"translate": [x, y], "rotate": deg, "scale": [sx%, sy%]}
        self.opacity = {}   # part -> 0..100
        self.tints = {}     # color role -> (hex, amount)

    def morph(self, part, target, w):
        if w:
            d = self.morphs.setdefault(part, {})
            d[target] = d.get(target, 0.0) + w

    def bone(self, name, translate=(0, 0), rotate=0.0, scale=(100, 100)):
        b = self.bones.setdefault(name, {"translate": [0.0, 0.0], "rotate": 0.0, "scale": [100.0, 100.0]})
        b["translate"] = [b["translate"][0] + translate[0], b["translate"][1] + translate[1]]
        b["rotate"] += rotate
        b["scale"] = [b["scale"][0] * scale[0] / 100, b["scale"][1] * scale[1] / 100]


def controls(pose):
    """The rig controls of a pose {channel: value} (missing channels are at rest, 0). "expr:<name>": w
    mixes in an expression (expressions.py): w x the face of its emotion motion, and its extra channels."""
    import expressions
    base, regional = {}, {}  # name -> weight; (name, region) -> weight ("expr:<name>@<region>")
    for k, w in pose.items():
        if k.startswith(EXPR):
            name, _, region = k[len(EXPR):].partition("@")
            assert not region or region in REGIONS or region in (LIPS, SKIN), f"unknown region: {k}"
            if region:
                regional[name, region] = float(w)
            else:
                base[name] = float(w)
    # "<mouth channel>@lips": drawn as that channel, but the teeth stay as the face has them (a mouth only passing:
    # LIPS)
    lips = {k[:-len(LIPS) - 1]: float(w) for k, w in pose.items() if not k.startswith(EXPR) and k.endswith("@" + LIPS)}
    assert all(ch in MOUTH_TARGETS for ch in lips), f"no mouth channel: {sorted(lips)}"
    pose = {k: w for k, w in pose.items() if not k.startswith(EXPR) and not k.endswith("@" + LIPS)}
    names = set(base) | {n for n, _ in regional}
    unknown = (set(pose) - set(BY_NAME)) | (names - set(expressions.EXPRESSIONS))
    assert not unknown, f"unknown channels: {sorted(unknown)}"
    # (the mouth's with its lips; the teeth's: the mouth's without them)
    weight = lambda name, region: regional.get((name, region), base.get(name, 0.0)) + \
        (regional.get((name, LIPS), 0.0) if region == "mouth" else 0.0)
    teeth = lambda name: regional.get((name, "mouth"), base.get(name, 0.0))
    skin = lambda name: regional.get((name, SKIN), base.get(name, 0.0))  # (the skin's color: SKIN)
    pose = dict(pose)
    for name in names:
        for ch, x in expressions.EXPRESSIONS[name].extra.items():
            pose[ch] = pose.get(ch, 0.0) + x * (skin(name) if ch in SKIN_CHANNELS else weight(name, region_of(ch)))
    # [(its motion face, {region: weight, "teeth": the mouth's weight but its lips', SKIN: the skin color's})]
    faces = [(expressions.face(name), {**{r: weight(name, r) * expressions.EXPRESSIONS[name].weight for r in REGIONS},
                                       "teeth": teeth(name) * expressions.EXPRESSIONS[name].weight,
                                       SKIN: skin(name) * expressions.EXPRESSIONS[name].weight})
             for name in names]
    faces = [(f, ws) for f, ws in faces if any(ws.values())]
    # (the teeth's mouth: the channels without their lips')
    kept = {ch: max(BY_NAME[ch].lo, min(BY_NAME[ch].hi, float(pose.get(ch, 0.0)))) for ch in lips}
    for ch, w in lips.items():
        pose[ch] = pose.get(ch, 0.0) + w
    v = {c.name: max(c.lo, min(c.hi, float(pose.get(c.name, 0.0)))) for c in CHANNELS}
    c = Controls()

    # gaze and head
    c.bone("pupils", translate=(GAZE[0] * v["gaze_x"], GAZE[1] * v["gaze_y"]))
    c.bone("head", translate=(0, HEAD_NOD * v["head_nod"]), rotate=HEAD_TILT * v["head_tilt"])
    turn = v["head_turn"]
    if turn:
        for bone, px in HEAD_TURN.items():
            c.bone(bone, translate=(px * turn, 0))
    bow = v["head_pitch"]  # the head bowing (+) or the chin up (-): the face goes down or up in its outline
    if bow:
        for bone, px in HEAD_PITCH.items():
            c.bone(bone, translate=(0, px * bow))
        rise, tall = ears_pitch(bow)
        c.bone("ears", translate=(0, rise), scale=(100, tall))

    # eyes: a blink goes rest -> half -> closed (motions.blink), on the drawn lids and, for a face of
    # dots only (인상 3), on the dots themselves
    for ch, suffix in (("blink", ""), ("blink_L", "_L"), ("blink_R", "_R")):  # one eye: a wink
        b = v[ch]
        half, closed = (2 * b, 0.0) if b <= 0.5 else (2 - 2 * b, 2 * b - 1)
        for part in ("lids", "eye_pupil"):
            c.morph(part, "half" + suffix, half)
            c.morph(part, "closed" + suffix, closed)
    for ch, target in LID_TARGETS.items():
        c.morph("lids", target, v[ch])
    for side in ("L", "R"):  # one eye narrowed: a knowing look, a doubt
        c.morph("lids", f"heavy_{side}", 0.6 * v[f"squint_{side}"])
    wide = v["eyes_wide"]
    c.morph("lids", "open", wide)  # drawn lids (인상 2) lift off the eyes
    c.bone("eyes", scale=(100 + EYES_WIDE[0] * wide, 100 + EYES_WIDE[1] * wide))
    size = v["pupil_size"]
    c.morph("eye_pupil", "big" if size > 0 else "small", abs(size))
    c.morph("eye_pupil", "teary", v["teary"])
    for part in ("eye_shine", "pupil_shine"):
        c.opacity[part] = 100 * v["teary"]
    if any(v[ch] for ch in ("blink", "blink_L", "blink_R", "squint_L", "squint_R", *LID_TARGETS)):
        c.opacity["lids"] = 100
    # eye smile: up to half, the cheeks push the lower lids up and the eyes narrow into smiling crescents
    # (squashing the eyes looked broken); past half they turn into "^ ^" arcs that grow in (motions.smile)
    s = v["eye_smile"]
    if s:
        if s < 0.5:
            c.opacity["lower_lids"] = 100
            c.morph("lower_lids", "smile", 2 * s)
        else:
            c.morph("lids", "open", 1.0)  # drawn lids lift away first (no sliver left)
            c.bone("eyes", scale=(100, 10))
            for part in ("eye", "eye_pupil"):
                c.opacity[part] = 0
            c.opacity["eye_arcs"] = 100
            c.bone("eye_arcs", scale=(100, 30 + 140 * (s - 0.5)))  # 30 -> 100

    # a wink (motions.wink): the screen-right eye shuts under a skin-colored lid, leaving a "^"; drawn
    # lids (인상 2) lift a little on the open eye, the brows take their wink look
    w = v["wink"]
    if w:
        c.opacity["wink_lid"] = 100
        c.morph("wink_lid", "wink", w)
        c.opacity["wink_arc"] = 100 if w >= 0.9 else 0  # once the eye is (nearly) shut: no "^" over an open eye
        c.morph("lids", "open", 0.5 * w)
        c.morph("brows", "wink", w)

    # eyebrows (drawn on 인상 2 only)
    for ch, target in BROW_TARGETS.items():
        c.morph("brows", target, v[ch])

    # mouth: shapes mix, their weights adding up to MOUTH_MAX at most (a smile and a spoken "e" on top
    # of it would push the lips and the tongue past any drawn shape); the inside darkens as it opens.
    # The spoken shapes come first: the face's mouth (a smile) gives way to them, and is back whenever the
    # mouth closes between syllables. Shrinking both alike hid the speech under a strong feeling.
    spoken = {}  # target -> weight: the spoken shapes (SPOKEN)
    mouth = {}   # target -> weight: the other channels' and the expressions' motion mouths
    held = {}    # ...and the mouth whether the teeth hide is read from (the lips' left out: LIPS)
    for ch, target in MOUTH_TARGETS.items():
        into = spoken if ch in SPOKEN else mouth
        into[target] = into.get(target, 0.0) + v[ch]
        if ch not in SPOKEN:
            held[target] = held.get(target, 0.0) + kept.get(ch, v[ch])
    for f, ws in faces:
        for target, x in f["morphs"].get("mouth", {}).items():
            mouth[target] = mouth.get(target, 0.0) + x * ws["mouth"]
            held[target] = held.get(target, 0.0) + x * ws["teeth"]
    said = sum(spoken.values())
    if said > MOUTH_MAX:
        spoken = {t: w * MOUTH_MAX / said for t, w in spoken.items()}
        said = MOUTH_MAX
    rest = sum(mouth.values())
    # whether the face's mouth is shut (the drawn teeth hide, below) is the face's, not the words': as the mouth
    # gave way to each syllable the teeth came and went with it (a curious "o" flickered them)
    held_rest = sum(held.values())
    held_shut = sum(w for t, w in held.items() if t in SHUT_SHAPES) * min(1.0, MOUTH_MAX / held_rest) if held_rest else 0.0
    if rest > MOUTH_MAX - said:
        mouth = {t: w * (MOUTH_MAX - said) / rest for t, w in mouth.items()}
    for target, w in spoken.items():
        mouth[target] = mouth.get(target, 0.0) + w
    out = v["tongue_out"]
    for target, w in mouth.items():
        c.morph("mouth", target, w)
        # the tongue takes the mouth's shapes (morph_follow), and its own when stuck out: a part with
        # tracks of its own follows no other, so it gets the mouth's weights too. Stuck out it keeps its
        # own shape: the mouth's tongues (a wide dome for a smile) would widen it as the face moves on
        c.morph("tongue", target, w * (1 - out))
    c.morph("tongue", "out", out)
    opening = min(1.0, sum(w for t, w in mouth.items() if t in OPEN_SHAPES))
    if opening:
        c.tints["mouth"] = (MOUTH_INNER, MOUTH_OPENING * opening)
    # the drawn upper teeth hide on a shut mouth, all at once: half see-through teeth look broken
    shut = held_shut + v["tongue_out"]  # hidden while the tongue is out
    shut += sum(f.get("teeth_hidden", 0.0) * ws["teeth"] for f, ws in faces)  # and where the expression's motion hides them
    u = min(1.0, max(0.0, (shut - TEETH_HIDE[0]) / (TEETH_HIDE[1] - TEETH_HIDE[0])))
    c.opacity["drawn_teeth"] = 100 * (1 - u * u * (3 - 2 * u))

    # comic marks (generated.py, as the emotion motions pop them: motions.pop): the value is the mark's
    # size, 0 hidden; a curve that overshoots and settles pops it in, one that shrinks to 0 takes it away
    for ch in (c_.name for c_ in CHANNELS if c_.name.startswith("mark_")):
        size = v[ch]
        if size > 0.02:
            part = ch[len("mark_"):]
            c.opacity[part] = 100
            c.bone(part, scale=(100 * size, 100 * size))

    # cheeks
    r = v["cheek_raise"]
    c.bone("cheeks", translate=(0, -CHEEK_RAISE[0] * r), scale=(100 + CHEEK_RAISE[1] * r,) * 2)
    c.opacity["flush"] = 100 * v["blush"]
    if v["flush_red"]:
        c.tints["skin"] = (ANGER_RED, 0.35 * v["flush_red"])
        c.tints["skin_shade"] = (ANGER_RED, 0.3 * v["flush_red"])

    # the expressions' motion faces, weighted (the mouth is in above)
    shown = {}  # part -> opacity change from rest
    for f, ws in faces:
        for part, targets in f["morphs"].items():
            if part != "mouth":
                for target, x in targets.items():
                    c.morph(part, target, x * ws[region_of(part)])
        for bone, (t, r, s) in f["bones"].items():
            w = ws[region_of(bone)]
            c.bone(bone, translate=(t[0] * w, t[1] * w), rotate=r * w,
                   scale=(100 + (s[0] - 100) * w, 100 + (s[1] - 100) * w))
        for role, (color, amount) in f["tints"].items():
            had = c.tints.get(role, (color, 0.0))
            c.tints[role] = (had[0], had[1] + amount * ws[SKIN if role in SKIN_COLORS else region_of(role)])
        for part, o in f["opacity"].items():
            w = ws[SKIN if part in SKIN_PARTS else region_of(part)]
            if part in expressions.LIDDED:
                k = 1.0 if w > 0.01 else 0.0
            elif part in expressions.SWAPPED:
                k = 1.0 if w >= 0.5 else 0.0
            else:
                k = w
            shown[part] = shown.get(part, 0.0) + (o - rest_opacity(part)) * k
    for part, d in shown.items():
        c.opacity[part] = max(0.0, min(100.0, c.opacity.get(part, rest_opacity(part)) + d))
    # asymmetry: the smile and the brows lean to one side, as no real face is the same on both sides (a > 0:
    # the screen-left side stays, the other eases off by 2|a|): the whole shape gives up that share to its
    # one-sided version, so the weights add up as before (the mouth stays within MOUTH_MAX). Nothing to lean
    # on a face at rest
    a = v["asym"]
    if a:
        side, k = ("L" if a > 0 else "R"), min(0.5, abs(a))
        for part, targets in ASYM.items():
            m = c.morphs.get(part, {})
            for t in targets:
                if m.get(t):
                    w = m[t]
                    m[t] = w * (1 - 2 * k)
                    m[f"{t}_{side}"] = m.get(f"{t}_{side}", 0.0) + 2 * k * w
    # a face drawn without brows (인상 1·3·4) has cartoon brows (generated.expr_brows_part) that take the drawn
    # brows' looks, shown only while a feeling moves the brows: grown in from a line as it does, never for the
    # hair's breadth a held face drifts by (acting ALIVE)
    brows = c.morphs.get("brows")
    if brows:
        pull = sum(abs(w) for w in brows.values())
        s = min(1.0, max(0.0, (pull - EXPR_BROW_SHOW[0]) / (EXPR_BROW_SHOW[1] - EXPR_BROW_SHOW[0])))
        if s > 0.01:
            c.morphs[EXPR_BROWS] = dict(brows)
            c.opacity[EXPR_BROWS] = 100
            c.bone(EXPR_BROWS, scale=(100, 100 * s * s * (3 - 2 * s)))
        # a face that shows the brows' looks on its lids (generated.BROW_LOOKS "lids": 인상 1) has lid shapes under
        # the brows' names; the others have none and ignore them. The raised looks, which lids cannot show, are
        # the muscle over the eye's ("lids+ridge")
        lids = c.morphs.setdefault("lids", {})
        for t, k in BROW_ON_LIDS.items():
            if brows.get(t):
                lids[f"brow_{t}"] = lids.get(f"brow_{t}", 0.0) + k * brows[t]
                c.opacity["lids"] = 100
        rise = {t: w for t, w in brows.items() if t.startswith("raise")}
        s = min(1.0, max(0.0, (sum(rise.values()) - EXPR_BROW_SHOW[0]) / (EXPR_BROW_SHOW[1] - EXPR_BROW_SHOW[0])))
        if s > 0.01:
            c.morphs[EXPR_RIDGE] = rise
            c.opacity[EXPR_RIDGE] = 100
            c.bone(EXPR_RIDGE, scale=(100, 100 * s * s * (3 - 2 * s)))
    limit_lids(c.morphs.get("lids"))
    return c


BLINK_SHAPES = ("half", "closed")


def limit_lids(lids):
    """The lids never come down past the eye: their shapes are each a way down, so their weights add up to
    1 (shut) at most, as the mouth's do. A blink wins over the expression's lids (the bored lids and a
    blink on top once reached 1.8: the lid slid below the eye); drawn lids lifting off ("open") don't count."""
    if not lids:
        return
    shut = min(1.0, lids.get("closed", 0.0) + 0.5 * lids.get("half", 0.0))
    held = [t for t in lids if t != "open" and t not in BLINK_SHAPES and not t.endswith(("_L", "_R"))]
    if shut and any(lids[t] for t in held):
        # from where the lids are down to shut: through "half" a blink would first lift heavy lids to it
        for t in held:
            lids[t] *= 1 - shut
        lids.pop("half", None)
        lids["closed"] = shut
    # the brows' looks on the lids (brow_*: only a face that shows them there has them) take only the room the
    # other shapes leave: counted with them, they would shrink the feeling's own lids on every other face
    looks = {t: lids.pop(t) for t in [t for t in lids if t.startswith("brow_")]}
    sides = [sum(w for t, w in lids.items() if t.endswith(s)) for s in ("_L", "_R")]
    total = sum(w for t, w in lids.items() if t != "open" and not t.endswith(("_L", "_R"))) + max(sides)
    if total > 1:
        for t in lids:
            if t != "open":
                lids[t] /= total
        total = 1.0
    room = max(0.0, 1.0 - total)
    extra = sum(looks.values())
    for t, w in looks.items():
        lids[t] = w * min(1.0, room / extra) if extra else 0.0
    # held lids (not a blink) come down no further than LID_FLOOR: the black of the eye still shows (tired lids
    # and a heavy look on top had shut the eyes). How far down each shape goes: its edge (generated.LID_SHAPES)
    edge = lambda t: LID_SHAPES.get(BROW_LIDS.get(t[len("brow_"):]) if t.startswith("brow_") else t.rsplit("_", 1)[0]
                                    if t.endswith(("_L", "_R")) else t)
    depth = {t: w * (sum(edge(t)) / 2 - LID_REST) for t, w in lids.items()
             if t not in ("open", *BLINK_SHAPES) and edge(t) and not isinstance(edge(t)[0], tuple)}
    down = sum(depth.values())
    if LID_REST + down > LID_FLOOR:
        k = (LID_FLOOR - LID_REST) / down
        for t in depth:
            lids[t] *= k
    # a held lid that comes only a hair over the eye comes a little further (LID_THIN): how far the lids come over the
    # eye at the deeper corner, of either eye (one narrowed: its own lid), a blink under way with them (as it shuts
    # the eye, the held lids are left as they are), and the held shapes all brought down by one share, never past
    # what the shapes add up to (1). Thicker lids are as they were; it joins without a jump as a lid comes onto the
    # eye (0 stays 0)
    shaped = {t: e for t in lids if t != "open" for e in [edge(t)] if e and not isinstance(e[0], tuple)}

    def corner(side):
        outer = inner = LID_REST
        for t, e in shaped.items():
            if t.endswith(("_L", "_R")) and not t.endswith(side):
                continue
            outer += lids[t] * (e[0] - LID_REST)
            inner += lids[t] * (e[1] - LID_REST)
        return max(outer, inner)
    cover = max(corner("_L"), corner("_R")) - EYE_TOP
    held = [t for t in shaped if t not in BLINK_SHAPES]
    if 0 < cover < LID_THIN and held:
        k = (EYE_TOP - LID_REST + LID_THIN * math.sqrt(cover / LID_THIN)) / (EYE_TOP - LID_REST + cover)
        some = sum(lids[t] for t in held)
        rest = sum(w for t, w in lids.items() if t != "open") - some
        if some > 0 and rest + k * some > 1:
            k = max(1.0, (1 - rest) / some)
        for t in held:
            lids[t] *= k


def rest_opacity(part):
    return 100 if part in VISIBLE_AT_REST else 0


# parts shown at rest (their opacity track rests at 100); every other opacity rests at 0
VISIBLE_AT_REST = {"eye", "eye_pupil", "drawn_teeth"}


def pose_motion(poses, name="pose", fps=30, bodies=None):
    """A Motion whose frame k is poses[k] (held: one key per frame, linear between); bodies[k] adds bone
    moves {bone: (translate, rotate, scale)} to frame k (the body's breath, lean and gestures)."""
    ctl = [controls(p) for p in poses]
    for c, extra in zip(ctl, bodies or ()):
        for bone, move in extra.items():
            if bone == "_opacity":  # parts the body clips show (acting.OPACITY: the comic marks)
                for part, o in move.items():
                    c.opacity[part] = max(c.opacity.get(part, 0.0), o)
                continue
            if bone == "_hidden":  # and the face parts they hide (acting.HIDDEN: the pupils under dizzy spirals)
                for part, o in move.items():
                    c.opacity[part] = min(c.opacity.get(part, rest_opacity(part)), o)
                continue
            t, r, s = move
            c.bone(bone, translate=t, rotate=r, scale=s)
    frames = max(len(poses) - 1, 1)
    m = Motion(name, fps, frames)
    keys = lambda values: Track(list(enumerate(values)) + ([(1, values[0])] if len(values) == 1 else []),
                                [LINEAR] * max(len(values) - 1, 1))

    for part in {p for c in ctl for p in c.morphs}:
        targets = {t for c in ctl for t in c.morphs.get(part, {})}
        m.morphs[part] = {t: keys([c.morphs.get(part, {}).get(t, 0.0) for c in ctl]) for t in sorted(targets)}
    for bone in {b for c in ctl for b in c.bones}:
        got = [c.bones.get(bone, {"translate": [0, 0], "rotate": 0, "scale": [100, 100]}) for c in ctl]
        m.bones[bone] = BoneMotion(translate=keys([g["translate"] for g in got]),
                                   rotate=keys([g["rotate"] for g in got]),
                                   scale=keys([g["scale"] for g in got]))
    for part in {p for c in ctl for p in c.opacity}:
        rest = 100 if part in VISIBLE_AT_REST else 0
        m.opacity[part] = keys([c.opacity.get(part, rest) for c in ctl])
    for role in {r for c in ctl for r in c.tints}:
        color = next(c.tints[role][0] for c in ctl if role in c.tints)
        m.tints[role] = (color, keys([c.tints.get(role, (color, 0.0))[1] for c in ctl]))
    m.face_span = (0, frames)
    return m
