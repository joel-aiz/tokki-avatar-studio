"""The actor's expressions, taken from the faces of the emotion motions (motions.py).

The emotion motions are faces the user has looked at and tuned many times (docs/emotion-motion-guide.md):
the acting builds on them instead of drawing new ones. An expression is the face of a motion at one
frame of its hold: its eyelids, pupils, eyebrows, mouth, cheeks, blush, colors and the head's tilt.
Everything else of the motion stays out: comic marks (vein, "!", "?", sweat, zzz), arms and props,
trembling, tears running, blinks (the actor blinks on its own).

What a motion lacks for acting is added as face channels (face_channels.py) on top: `extra`. An
expression with no motion is channels only. Weights mix: 0.6 joy + 0.3 shy is 60% of the smile
motion's face and 30% of the shy one's.
"""
from dataclasses import dataclass, field

import motions as motion_defs

# the tracks of a motion that are its face
FACE_MORPHS = {"lids", "eye_pupil", "brows", "mouth", "eye_shine", "pupil_shine", "wink_lid", "welling"}
FACE_OPACITY = {"lids", "eye", "eye_pupil", "eye_arcs", "flush", "pupil_glare", "eye_shine", "pupil_shine",
                "dark_circles", "fear_shade", "wink_lid", "wink_arc", "welling"}
WELLING = frozenset({"welling", "welling:flow1", "welling:flow2", "welling:flow3", "welling:empty"})  # brimming
# eyes (touched keeps them; sad leaves them out, as its face was tuned without)
FACE_BONES = {"head", "eyes", "pupils", "mouth", "cheeks", "eye_arcs"}
FACE_TINTS = {"skin", "skin_shade", "cry_mouth"}
# how a weighted expression shows a part the motion shows or hides (the rest fade with the weight: blush,
# dark circles, the fear shade, the crying shine):
LIDDED = {"lids", "wink_lid"}  # plates whose shape morphs say how far down: fully opaque at any weight (a
                               # faded lid shows the pupil through it)
SWAPPED = {"eye", "eye_pupil", "eye_arcs", "pupil_glare", "wink_arc"}  # one look for another: at half weight
# never taken: the actor blinks by itself; drawn teeth hide by the mouth's shape (face_channels)
ALWAYS_DROP = {"lids:half", "lids:closed", "eye_pupil:half", "eye_pupil:closed"}
EYES_SHUT_TO_ARCS = {"eye", "eye_pupil", "eye_arcs", "bone:eyes", "bone:eye_arcs", "lids:open"}  # smile's "^ ^"


@dataclass(frozen=True)
class Expression:
    label: str                   # Korean, for the studio
    motion: str = None           # the motion whose face it is (None: channels only)
    frame: int = None            # the frame of it (default: the middle of its face span)
    drop: frozenset = frozenset()  # tracks left out: "part" (opacity), "part:target" (morph), "bone:name"
    extra: dict = field(default_factory=dict)  # face channels added (what the motion lacks), at full weight
    weight: float = 1.0          # how much of the motion's face at full expression


EXPRESSIONS = {
    "neutral": Expression("평온"),
    "calm": Expression("잔잔함", "wave", 30, weight=0.6, extra={"lid_heavy": 0.08}),
    # the grin of 기쁨·웃음 without its "^ ^" eyes: held through a sentence they read as eyes shut
    "joy": Expression("기쁨", "smile", 30, drop=frozenset(EYES_SHUT_TO_ARCS), weight=0.8, extra={"eye_smile": 0.12}),
    # a laugh opens wider than a smile and throws the head back a little
    "laugh": Expression("웃음", "smile", 30, drop=frozenset(EYES_SHUT_TO_ARCS), extra={"eye_smile": 0.22,
                                                                                   "mouth_open": 0.35,
                                                                                   "head_nod": -0.35}),
    "sad": Expression("슬픔", "cry", 60, drop=WELLING, weight=0.8, extra={"gaze_y": 0.3, "head_nod": 0.25}),
    "angry": Expression("화남", "angry", 30),
    "surprise": Expression("놀람", "surprised", 25),
    "fear": Expression("두려움", "scared", 30, weight=0.8),
    "shy": Expression("부끄러움", "shy", 30),
    # 사랑에 빠짐 without its heart eyes (the pupils hide under them): the eyes stay, moist and big
    "love": Expression("애정", "love", 30, drop=frozenset({"eye_pupil"}), extra={"teary": 0.5, "pupil_size": 0.4}),
    # the eyes up and aside, looking for the answer
    "think": Expression("생각", "think", 45, extra={"gaze_y": -0.35, "gaze_x": 0.3}),
    # interest: the curious motion's raised brows, wider eyes, small "o" and tilted head; the pupils open (channels
    # only before the motion was made)
    "curious": Expression("궁금함", "curious", 24, extra={"pupil_size": 0.25}),
    # without the nervous motion's blush: with it worry read as shyness
    "worry": Expression("걱정", "nervous", 30, drop=frozenset({"flush"}), weight=0.7, extra={"pupil_size": -0.3}),
    "tease": Expression("장난", "tease", 30),
    # sulking turns the head and the eyes away (boredom lolls instead): alike faces, told apart by where
    # they look (tools/face_sheet.py --distinct)
    "sulky": Expression("시무룩", "sulky", 45, extra={"head_turn": -0.5, "gaze_x": -0.45, "head_nod": 0.15,
                                                   "flush_red": 0.25}),  # a little red with annoyance
    # droopy, not dozing: the frame the eyes hang half shut (at 45 the motion dozes off: the lids had shut)
    "tired": Expression("피곤함", "tired", 20, drop=frozenset({"mouth:yawn"}), extra={"pout": 0.3}),
    "bored": Expression("지루함", "bored", 45, extra={"head_tilt": 0.5, "gaze_y": -0.3, "gaze_x": 0.25}),
    # dazed: the drawn lids up (round eyes), worried brows, the wobbly mouth; the pupils stay: the spinning spirals
    # that take their place turn, which a face held still cannot (the dizzy gesture brings them and hides the
    # pupils meanwhile: acting GESTURE_HIDES)
    "dizzy": Expression("어지러움", "dizzy", 45, drop=frozenset({"eye_pupil"})),
    # pleased with oneself: the chin up, the eyes half shut, a closed-mouth smile
    "proud": Expression("뿌듯함", extra={"smile": 0.65, "lid_sulky": 0.5, "head_nod": -0.8, "cheek_raise": 0.5,
                                      "head_tilt": -0.25}),
    # moved: brimming, shining eyes over a small smile (no tears running: that is sadness)
    "touched": Expression("감동", "touched", 30),
    # a side glance: the head a little away (head_turn: the motion's turn rides bones the faces leave out), the
    # eyes on the one talking, narrowed
    "doubt": Expression("의심", "doubt", 30, drop=frozenset({"bone:head"}), extra={"head_turn": -0.3,
                                                                              "head_tilt": -0.33}),
    "expect": Expression("기대", "expect", 30),
    # 😑: flat half-lidded eyes held on the one talking, a straight mouth; the head a little away (head_turn: the
    # motion's turn rides bones the faces leave out), as doubt's
    "unamused": Expression("어이없음", "unamused", 30, drop=frozenset({"bone:head"}), extra={"head_turn": -0.2,
                                                                                      "head_tilt": -0.25}),
    # 😅: the stiff little smile, the eyes aside, the inner brows up; the duck is the head's pitch
    "awkward": Expression("머쓱", "awkward", 24, drop=frozenset({"bone:head"}), extra={"head_pitch": 0.4,
                                                                                 "head_tilt": -0.3}),
    # phew: the face once the breath is out and the eyes open again, eased brows over a soft smile
    "relief": Expression("안도", "relief", 64),
    # aha: wide eyes, the brows up, the smile it turns into
    "realize": Expression("깨달음", "realize", 32),
    # thankful: the thanks motion's smile as the head comes up, the eyes open (the bow is the head's pitch and the
    # hand on the chest a gesture: not taken)
    "thanks": Expression("감사", "thanks", 44, drop=frozenset({"bone:head"}), extra={"eye_smile": 0.2}),
    # sorry: worried brows, the lids drooping a little, looking up from under them (눈치); the bow is the head's pitch
    "sorry": Expression("미안", "sorry", 26, drop=frozenset({"bone:head"}), extra={"head_pitch": 0.5}),
    # no motions of their own yet: channels only (docs/face-acting.md "단호·체념"). Set: the brows low and level, the
    # lips pressed, the eyes steady on the listener ("그만하자.", "꼭 할 거야."): read calm or angry before
    "firm": Expression("단호", extra={"brow_low": 0.7, "brow_angry": 0.25, "press_lips": 0.8, "mouth_flat": 0.3,
                                    "eyes_wide": 0.12, "pupil_size": -0.15, "head_nod": 0.12}),
    # given up: the lids half down, the eyes down and aside, a flat mouth ("어쩔 수 없지.", "그래, 됐어."): read sulky,
    # tired or sad before
    "resigned": Expression("체념", extra={"lid_heavy": 0.55, "brow_sad": 0.45, "brow_raise": 0.2, "mouth_flat": 0.6,
                                        "mouth_sad": 0.25, "gaze_y": 0.4, "gaze_x": 0.3, "head_nod": 0.25,
                                        "head_tilt": 0.25}),
    # a wince ("아야!", "아파 죽겠어"): the eyes watering under drooping lids, the brows pinched up, the teeth set, the head
    # ducked and tilted away (read fear or sad before, and the arms went up for "아야!")
    "pain": Expression("아픔", extra={"brow_sad": 1.0, "lid_sad": 0.45, "lid_heavy": 0.3, "grimace": 1.0, "teary": 0.5,
                                    "head_pitch": 0.35, "head_tilt": 0.35, "head_turn": 0.2}),
    # yuck ("웩", "징그러워"): flat lids, the brows down, a twisted mouth, the head drawn back and away (read unamused,
    # angry or surprised before). The tongue is not the face's: it comes out and goes back in as the feeling comes on
    # (catalog/recipes.json "tongue", acting.YUCK_TONGUE), all the way out (about 60% of the mouth wide)
    "disgust": Expression("역겨움", extra={"lid_flat": 0.45, "brow_low": 0.5, "brow_angry": 0.2, "frown": 0.5,
                                       "mouth_open": 0.15, "head_turn": -0.45, "head_pitch": -0.3}),
}

_MOTIONS = {}
_FACES = {}


def motion(name):
    if not _MOTIONS:
        _MOTIONS.update({m.name: m for m in (make() for make in motion_defs.ALL)})
    return _MOTIONS[name]


def frame_of(expr):
    m = motion(expr.motion)
    if expr.frame is not None:
        return expr.frame
    on, off = m.face_span
    return (on + off) // 2


def face(name):
    """The face tracks of an expression's motion at its frame, at full weight:
    {"morphs": {part: {target: w}}, "opacity": {part: 0..100}, "bones": {bone: (translate, rotate, scale)},
     "tints": {role: (hex, amount)}}; empty for an expression with no motion."""
    if name in _FACES:
        return _FACES[name]
    expr = EXPRESSIONS[name]
    out = {"morphs": {}, "opacity": {}, "bones": {}, "tints": {}}
    if expr.motion:
        m, f = motion(expr.motion), frame_of(expr)
        drop = expr.drop | ALWAYS_DROP
        for part, tracks in m.morphs.items():
            if part in FACE_MORPHS:
                for target, track in tracks.items():
                    if f"{part}:{target}" not in drop:
                        w = float(track.value(f))
                        if w:
                            out["morphs"].setdefault(part, {})[target] = w
        for part, track in m.opacity.items():
            if part in FACE_OPACITY and part not in drop:
                out["opacity"][part] = float(track.value(f))
        for bone, bm in m.bones.items():
            if bone in FACE_BONES and f"bone:{bone}" not in drop:
                out["bones"][bone] = (list(bm.translate.value(f)) if bm.translate else [0.0, 0.0],
                                      float(bm.rotate.value(f)) if bm.rotate else 0.0,
                                      list(bm.scale.value(f)) if bm.scale else [100.0, 100.0])
        for role, (color, track) in m.tints.items():
            if role in FACE_TINTS:
                out["tints"][role] = (color, float(track.value(f)))
        # the drawn teeth the motion hides here (a mouth pushed aside while thinking would leave them behind)
        teeth = m.opacity.get("teeth") or m.opacity.get("drawn_teeth")
        if teeth is not None:
            out["teeth_hidden"] = 1 - float(teeth.value(f)) / 100
    _FACES[name] = out
    return out
