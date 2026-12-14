"""The real-time engine's data bundle (docs/superpowers/specs/2026-10-03-engine-package-slice-design.md): each
item's rig as the engine (engine/) reads it, the data every avatar shares, and the catalog's rules, as JSON files.
Every item is taken from its rig (catalog_rig.item_rig), the static ones too: one form, no stored fragments needed.
The palette's colors are not baked: a path keeps its color id, painted as the engine assembles a combination.

Also the references the engine is tested against (engine/fixtures): the Python assembly of the test combinations
(assemble: what rig_package.build does, from these files) and the poses the reference renderer draws; and, last,
sources.json: what all of it was made from, so that references older than a rule are found (source_hashes).

usage: .venv/bin/python pipeline/engine_bundle.py                    (the test bundle and references: engine/fixtures/out)
       .venv/bin/python pipeline/engine_bundle.py --all              (every item: build/engine_bundle)
       .venv/bin/python pipeline/engine_bundle.py --items top/top003 hair/hair001 [--out DIR]
       ... --all/--items [--motions NAME ...]   (the code's motions written whole: motions/<name>.json; default
                                                 every code motion, none with a bare --motions)
With --all/--items the designer motions of this Mac marked 릴리즈 (user_motions.released) go in too, as the
user's (motions/u_<name>.json), and the code's motions it marked 테스트 stay out (user_motions.code_tests: the motion
tab's 태깅); the test bundle takes every code motion and the ones of tests/fixtures/user_motions alone (USER_FIXTURES).
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path

import catalog_rig
import hair_motion
import joint_rules
import motion_types
import motions as motion_defs
import regions
import rig_package
import user_motions
from catalog_model import Catalog

ROOT = Path(__file__).resolve().parent.parent
FORMAT_VERSION = 4  # 4: the fixed motions (motions/<name>.json, manifest "motions"); 3 is read by the engine too
COMBOS = ROOT / "catalog" / "check_combos.json"
COMBO_IDS = ("basic", "coat", "gloves", "sleeveless")
# the poses the reference renderer draws (the ones tests/test_viewer.py checks the prototype against the pipeline with)
POSES = {"rest": {}, "look": {"look": {"x": 0.8, "y": -0.6, "head": 0.6}, "face": {"head_tilt": 0.6}},
         "arms": {"arms": {"L": [0, 100], "R": [0, 150]}}, "face": {"face": {"smile": 1, "brow_sad": 0.8}},
         "fold_left": {"arms": {"L": [0, -140], "R": [0, 0]}}, "legs": {"legs": {"L": [15, -20], "R": [-10, 15]}},
         "feel": {"feel": {"unamused": 1}}}


def item_pack(catalog, slot, item, head_box):
    """One item's rig as the engine reads it: bones, layers (every part, hidden ones too), and what goes with it."""
    _, rig, canvas, owned = catalog_rig.item_rig(catalog, slot, item, head_box)
    pack = {"slot": slot, "item": item,
            "bones": {n: {"pivot": [float(b.pivot[0]), float(b.pivot[1])], "parent": b.parent} for n, b in rig.bones.items()},
            "layers": rig_package._live_layers(rig, owned)}
    if slot in catalog_rig.LIMB_SLOTS:
        pack["legLimits"] = rig_package.leg_limits((slot, item), rig, canvas, owned) or None
    if slot == catalog_rig.FACE_SLOT:
        import rig_pose
        pack["roles"] = {role: rig_package._rgb(c) for role, c in rig.color_roles.items()}
        arm = rig.geometry["arms"]["R"]
        pack["arms"] = {k: [float(v) for v in arm[k]] for k in ("shoulder", "elbow", "hand")}
        pack["arms"].update(heartReach=float(rig_pose.heart_reach(arm)),
                            heartHeld=[float(v) for v in rig_pose.heart_held(arm)], heartRaised=float(rig_pose.HEART_RAISED))
    return pack


def item_motion_type(catalog, slot, item):
    """The motion type an item gives the combination wearing it (motion_types.type_of_selection), or None."""
    if slot == motion_types.SPITEM_SLOT:
        t = motion_types.load().get(item)
        return t if t in motion_types.TYPES and t != "human" else motion_types.DEFAULT
    if slot == motion_types.SUIT_SLOT and item in motion_types.suits():
        return motion_types.SUIT
    if slot in regions.HEAVY_SLOTS and motion_types.leg_fixed(catalog, slot, item):
        return motion_types.LEGFIX
    return None


def _num(v):
    return float(v)


def face_data():
    """What a port of face_channels.controls / limit_lids reads: the channels, the constants, the expressions' faces
    (expressions.face at full weight) and the region of every name the rules ask region_of about."""
    import expressions
    import face_channels as fc
    import generated
    faces = {n: expressions.face(n) for n in expressions.EXPRESSIONS if n != "neutral"}
    names = set(fc.BY_NAME) | set(fc.REGION_OF) | {"mouth", "tongue", "drawn_teeth", "head", "cheeks", "flush", "skin", "skin_shade"}
    for f in faces.values():
        names |= set(f["morphs"]) | set(f["opacity"]) | set(f["bones"]) | set(f["tints"])
    regions_ = {n: fc.region_of(n) for n in sorted(names) if fc.region_of(n) != "eyes"}
    out_exprs = {}
    for n, f in faces.items():
        e = expressions.EXPRESSIONS[n]
        out_exprs[n] = {
            "weight": _num(e.weight), "extra": {k: _num(v) for k, v in e.extra.items()},
            "face": {"morphs": {p: {t: _num(w) for t, w in ts.items()} for p, ts in f["morphs"].items()},
                     "opacity": {p: _num(o) for p, o in f["opacity"].items()},
                     "bones": {b: [_num(t[0]), _num(t[1]), _num(r), _num(s[0]), _num(s[1])] for b, (t, r, s) in f["bones"].items()},
                     "tints": {r: [color, _num(a)] for r, (color, a) in f["tints"].items()},
                     "teethHidden": _num(f.get("teeth_hidden", 0.0))}}
    return {
        "channels": [{"name": c.name, "lo": _num(c.lo), "hi": _num(c.hi)} for c in fc.CHANNELS],
        "regions": regions_, "visibleAtRest": sorted(fc.VISIBLE_AT_REST),
        "gaze": [_num(v) for v in fc.GAZE], "headTilt": _num(fc.HEAD_TILT), "headNod": _num(fc.HEAD_NOD),
        "headTurn": {b: _num(v) for b, v in fc.HEAD_TURN.items()}, "headPitch": {b: _num(v) for b, v in fc.HEAD_PITCH.items()},
        "lookHead": [_num(v) for v in motion_defs.LOOK_HEAD],  # (the share of the look's x and y the head follows)
        "ears": {"rise": _num(motion_defs.EARS_RISE), "height": _num(motion_defs.EAR_HEIGHT),
                 "pitchMax": _num(motion_defs.EARS_PITCH_MAX)},
        "eyesWide": [_num(v) for v in fc.EYES_WIDE], "cheekRaise": [_num(v) for v in fc.CHEEK_RAISE],
        "mouthMax": _num(fc.MOUTH_MAX), "teethHide": [_num(v) for v in fc.TEETH_HIDE], "mouthOpening": _num(fc.MOUTH_OPENING),
        "mouthInner": fc.MOUTH_INNER, "angerRed": fc.ANGER_RED,
        "skinColors": list(fc.SKIN_COLORS), "skinChannels": list(fc.SKIN_CHANNELS), "skinParts": list(fc.SKIN_PARTS),
        "mouthTargets": dict(fc.MOUTH_TARGETS), "spoken": sorted(fc.SPOKEN), "shutShapes": sorted(fc.SHUT_SHAPES),
        "openShapes": sorted(fc.OPEN_SHAPES),
        "lidTargets": dict(fc.LID_TARGETS), "browTargets": dict(fc.BROW_TARGETS),
        "browOnLids": {k: _num(v) for k, v in fc.BROW_ON_LIDS.items()}, "browLids": dict(generated.BROW_LIDS),
        "blinkShapes": list(fc.BLINK_SHAPES),
        # (the nested "wink" entry, a pair per eye, is the one limit_lids skips)
        "lidShapes": {k: [_num(x) for x in v] for k, v in generated.LID_SHAPES.items()
                      if not isinstance(v[0], tuple)},
        "lidRest": _num(generated.LID_REST), "lidFloor": _num(fc.LID_FLOOR), "eyeTop": _num(fc.EYE_TOP),
        "lidThin": _num(fc.LID_THIN),
        "exprBrowShow": [_num(v) for v in fc.EXPR_BROW_SHOW], "exprBrows": fc.EXPR_BROWS, "exprRidge": fc.EXPR_RIDGE,
        "asym": {k: list(v) for k, v in fc.ASYM.items()},
        "lidded": sorted(expressions.LIDDED), "swapped": sorted(expressions.SWAPPED),
        "expressions": out_exprs}


def _engine_controls(c):
    """A face_channels.Controls as the engine's control format: bones [tx, ty, rotate, sx/100, sy/100], 5 decimals."""
    r = lambda v: round(float(v), 5)
    return {"bones": {b: [r(v["translate"][0]), r(v["translate"][1]), r(v["rotate"]), r(v["scale"][0] / 100), r(v["scale"][1] / 100)]
                      for b, v in c.bones.items()},
            "morphs": {p: {t: r(w) for t, w in ts.items()} for p, ts in c.morphs.items()},
            "opacity": {p: r(o) for p, o in c.opacity.items()},
            "tints": {role: [color, r(a)] for role, (color, a) in c.tints.items()}}


def face_cases(seed=7):
    """[{pose, controls}]: face_channels.controls' answers to poses the engine's port is tested against."""
    import random
    import expressions
    import face_channels as fc
    poses = []
    for ch in fc.CHANNELS:
        for v in (ch.lo, ch.hi, (ch.lo + ch.hi) / 2):
            if v:
                poses.append({ch.name: v})
    for name in expressions.EXPRESSIONS:
        if name != "neutral":
            poses += [{f"expr:{name}": 0.5}, {f"expr:{name}": 1.0}]
    poses += [
        {"mouth_open": 0.7, "smile": 0.8}, {"mouth_open": 0.8, "mouth_e": 0.6, "expr:joy": 1},
        {"blink": 0.6, "lid_heavy": 0.8}, {"blink": 1, "expr:tired": 1}, {"eye_smile": 0.4}, {"eye_smile": 0.6},
        {"wink": 0.5}, {"wink": 1}, {"tongue_out": 1, "smile": 0.6},
        {"smile": 0.8, "brow_raise": 0.5, "asym": 0.3}, {"smile": 0.8, "brow_raise": 0.5, "asym": -0.3},
        {"brow_raise": 0.2}, {"brow_raise": 0.28}, {"brow_raise": 0.4},
        {"brow_angry": 0.8}, {"brow_sad": 0.8}, {"brow_low": 0.8},
        {"expr:joy": 0.6, "expr:shy": 0.3},
        {"expr:joy@eyes": 1, "expr:joy@brows": 0.8, "expr:joy@mouth": 0.4, "expr:joy@cheeks": 0.2, "expr:joy@head": 0},
        {"expr:sad": 0.5, "expr:sad@mouth": 1}, {"expr:joy": 0.6, "expr:curious@lips": 0.8}, {"expr:sulky": 0.2, "press_lips@lips": 0.3},
        {"expr:sulky": 0.2, "press_lips": 0.4, "press_lips@lips": 0.7}, {"mark_exclaim": 1.2}, {"smile": 2, "gaze_x": -3},
        {"mouth_e": 1, "mouth_open": 1, "expr:sad": 1}, {"blink": 1, "expr:angry": 1, "brow_angry": 1},
        {"expr:sulky": 0.4, "expr:sulky@skin": 0.4, "expr:angry@cheeks": 0.3, "expr:angry@eyes": 0.3},
        {"expr:angry": 0.5, "expr:angry@skin": 0.0, "expr:sulky@skin": 0.6},
        # the scared face's shade (fc.SKIN_PARTS) follows the held face: none for a fear only passing over a surprise,
        # the held one's own, and the held weight (0.3) where the regions' (0.9) differ
        {"expr:surprise": 0.8, "expr:surprise@skin": 0.8, **{f"expr:fear@{r}": 0.5 for r in fc.REGIONS}},
        {"expr:fear": 0.5, "expr:fear@skin": 0.5}, {"expr:fear@eyes": 0.9, "expr:fear@skin": 0.3}]
    rng = random.Random(seed)
    chans, emos = list(fc.CHANNELS), [n for n in expressions.EXPRESSIONS if n != "neutral"]
    for i in range(200):
        pose = {c.name: round(rng.uniform(c.lo, c.hi), 3) for c in rng.sample(chans, rng.randint(1, 8))}
        for n in rng.sample(emos, rng.randint(0, 2)):
            pose[f"expr:{n}"] = round(rng.random(), 3)
        named = [k for k in pose if k.startswith(fc.EXPR) and "@" not in k]
        if i % 2 and named:
            pose[f"{rng.choice(named)}@{rng.choice(fc.REGIONS + (fc.LIPS,))}"] = round(rng.random(), 3)
        if i % 3 == 0 and named:
            pose[f"{rng.choice(named)}@{fc.SKIN}"] = round(rng.random(), 3)
        poses.append(pose)
    return [{"pose": p, "controls": _engine_controls(fc.controls(p))} for p in poses]


def shared_data():
    """What every avatar shares: the face rules' data, the joint rules, the names of the tracks the engine sets."""
    return {"face": face_data(), "canvas": list(catalog_rig.CANVAS), "joints": joint_rules.options(),
            "held": {"R": motion_defs.HELD_R, "LR": motion_defs.HELD_LR, "L": motion_defs.HELD_L, "all": motion_defs.HELD_ALL},
            "armFront": {"copies": motion_defs.ARM_FRONT_TRACK, "line": motion_defs.ARM_FRONT_LINE_TRACK,
                         "edge": motion_defs.ARM_FRONT_EDGE_TRACK,
                         **{side: {"copies": t[0], "line": t[1], "edge": t[2]} for side, t in motion_defs.ARM_FRONT_TRACKS.items()}},
            "thanksArm": [float(v) for v in motion_defs.THANKS_ARM], "faceSlot": catalog_rig.FACE_SLOT,
            "spitemSlot": motion_types.SPITEM_SLOT, "suitSlot": motion_types.SUIT_SLOT, "heavySlots": list(regions.HEAVY_SLOTS),
            "acting": acting_data(), "accessories": accessory_data(), "rules": rules_data()}


# ---------------------------------------------------------------- the acting rules' values (pipeline/acting.py)
class _NotData(Exception):
    """A value JSON cannot carry (a compiled regex, a function...)."""


def _plain(v):
    """A constant as JSON: a set as a sorted list, a dataclass as its fields' dict, a dict with keys that are not
    strings or numbers (tuples, sets) as a list of [key, value] pairs. Dicts keep their order; a regex or a function
    inside raises _NotData."""
    import dataclasses
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if dataclasses.is_dataclass(v) and not isinstance(v, type):
        return {f.name: _plain(getattr(v, f.name)) for f in dataclasses.fields(v)}
    if isinstance(v, (set, frozenset)):
        return sorted((_plain(e) for e in v), key=lambda e: json.dumps(e, ensure_ascii=False))
    if isinstance(v, (list, tuple)):
        return [_plain(e) for e in v]
    if isinstance(v, dict):
        if all(isinstance(k, (str, int, float)) for k in v):
            return {str(k): _plain(e) for k, e in v.items()}  # (as JSON writes an int key: "1")
        return [[_plain(k), _plain(e)] for k, e in v.items()]
    raise _NotData(type(v).__name__)


def _pattern(v):
    """The text of a compiled regex as it is written (of a dict of them: {key: text}), or None for anything else."""
    import re
    if isinstance(v, re.Pattern):
        return v.pattern
    if isinstance(v, dict) and v and all(isinstance(e, re.Pattern) for e in v.values()):
        return {k: e.pattern for k, e in v.items()}
    return None


def rules_data():
    """The values of the acting rules the engine's planner reads: every uppercase constant of acting.py under its
    Python name, the classifier's tables, the gestures' and marks' lengths and the effects that hide parts. What is
    not data (regexes, functions) is named under "_notData"; the regexes among them are under "_patterns" as they are
    written ({name: text}; KEYWORD_GUARDS: {word: text}): the engine writes each again as a function beside the text
    it was written from, and its tests fail when a text changes here."""
    import re
    import acting
    import chat_classify
    rules, not_data = {}, []
    if chat_classify.CUE_MIN_P_V6 is not None:  # (the engine takes every v6 gesture kept_cue lets through by name)
        raise ValueError("chat_classify.CUE_MIN_P_V6 is set: the engine reads no gesture's probability to compare with it")
    # (chat_classify: the tables to_line_v2 reads, then what the engine asks the acting model with and reads its answer by)
    for module, only in ((acting, None), (chat_classify, ("PLAIN_LEVEL", "V2_LEVELS", "LEVELS", "REACTIONS", "FACE_MIN_P", "FACE_MIN_P_FOR",
                                                         "CUE_MIN_P", "FEELS", "CUES", "PROMPT_V4", "PROMPT_V6", "CUE_ALLOW",
                                                         "CUE_SKIP_FACES", "FACES", "ACTS",
                                                         "CATEGORIES", "HOLD", "MAX_BEATS", "CONTEXT_MAX", "ME", "OTHER",
                                                         "ACT_FEEL", "ALONE_SURE", "TALK_UNSURE"))):
        for name in only or sorted(n for n in vars(module) if re.fullmatch(r"[A-Z][A-Z0-9_]*", n)):
            try:
                rules[name] = _plain(getattr(module, name))
            except _NotData:
                not_data.append(name)
    rules["_notData"] = sorted(not_data)
    rules["_patterns"] = {n: p for n in sorted(not_data) for p in [_pattern(getattr(acting, n, None))] if p is not None}
    rules["gestureInfo"] = {}
    for n in _gesture_names():
        m = acting.gesture_motion(n)
        rules["gestureInfo"][n] = {"frames": m.frames, "faceSpan": list(m.face_span) if m.face_span else None}
    rules["markInfo"] = {}
    for n in sorted(acting.MARK_CLIPS):
        m, _, f0, f1 = acting.mark_clip(n)
        rules["markInfo"][n] = {"frames": f1 - f0, "fps": m.fps}
    import rig_pose
    rules["effectHides"] = [n for n in sorted(rig_pose.EFFECTS) if acting.effect_clip(n)[3]]
    # (what a direction's parts may name: acting.clean_direction reads rig_pose's effects and the ones of a kind)
    rules["effectNames"] = sorted(rig_pose.EFFECTS)
    rules["effectExclusive"] = [list(group) for group in rig_pose.EFFECT_EXCLUSIVE]
    rules["expressions"] = list(acting.LABELS)
    return rules


# ---------------------------------------------------------------- the acting (pipeline/acting.py)
SAMPLES = ("greeting", "celebrate", "worry", "tease", "short", "effects", "boundary", "bitter")
FIXTURE_ONLY = ("boundary", "bitter")  # (the samples that are in the fixtures but not in performances/index.json: the example apps do not show them)
TYPED_SAMPLES = ("greeting", "celebrate")  # (the samples whose frames are baked for every motion type too)
TYPES_OF = {"effects": ("human", "tub", "suit")}
# a chat of ours (not in catalog/chat_samples.json): lines with their feelings given, strong enough to turn the eye and
# face effects on (acting.EFFECT_FEELINGS: love 0.85 hearts, sad 0.65 water / 0.95 tears, tired 0.95 drool), a gesture
# (chest, wave) and a mark (zzz) playing over some of them
EFFECTS_CHAT = {"id": "effects", "title": "효과 (하트 눈·눈물·침)", "messages": [
    {"who": "other", "text": "나 오늘 고백받았어. 안녕!", "emotion": "love", "intensity": 1.0},
    {"who": "me", "text": "헉 정말? 너무 슬퍼서 눈물 나.", "emotion": "sad", "intensity": 1.0},
    {"who": "other", "text": "졸려서 침 흘릴 것 같아.", "emotion": "tired", "intensity": 1.0},
    {"who": "me", "text": "사랑해 진짜 고마워.", "emotion": "love", "intensity": 1.0}]}
# a chat for the tests only: the other avatar's first line is a strong surprise, whose exclaim mark starts at
# 1.1500000000000001 s = 34.50000000000001 frames, on the middle of two frames, where a number read one unit in the
# last place off (1.15 s = 34.5 frames, rounded to the even 34) puts the clip a frame early
BOUNDARY_CHAT = {"id": "boundary", "title": "프레임 경계", "messages": [
    {"who": "other", "text": "어 정말?", "emotion": "surprise", "intensity": 1.0},
    {"who": "me", "text": "응 진짜야.", "emotion": "joy", "intensity": 0.5}]}
# a chat for the tests only: a worried face laughing, as a comfort does ("푹 자렴 ㅎㅎ"): a bitter smile to one side from
# where the laugh comes (the end of the first line, the start of the third) and as long as it lasts, the words before
# it with the face's own mouth (acting.BITTER_HOLD). No sample of the studio has one
BITTER_CHAT = {"id": "bitter", "title": "걱정하며 웃음 (쓴웃음)", "messages": [
    {"who": "other", "text": "달콤한 낮잠 자고 개운하게 일어나길 바랄게 ㅎㅎ", "emotion": "worry", "intensity": 0.6},
    {"who": "me", "text": "고마워 정말.", "emotion": "joy", "intensity": 0.5},
    {"who": "other", "text": "하하 그래도 괜찮아 정말 다행이다.", "emotion": "worry", "intensity": 0.6}]}
CHAT_SAMPLES = ROOT / "catalog" / "chat_samples.json"


def _r5(v):
    return round(float(v), 5)


def _bone_value(bm, f):
    """A bone's [tx, ty, rotate, sx, sy] (the size a multiple) at frame f of a BoneMotion, as acting.bodies reads it."""
    t = [float(v) for v in bm.translate.value(f)] if bm.translate else [0.0, 0.0]
    s = [float(v) for v in bm.scale.value(f)] if bm.scale else [100.0, 100.0]
    return [_r5(t[0]), _r5(t[1]), _r5(float(bm.rotate.value(f)) if bm.rotate else 0.0), _r5(s[0] / 100), _r5(s[1] / 100)]


def _gesture_names():
    import acting
    names = set(acting.GESTURE_TAGS.values()) | set(acting.GESTURE_WORDS) | {g for g, _ in acting.GESTURE_FEELINGS.values()} \
        | set(acting.GESTURE_MOTIONS)
    # (a sentence that is one recipe's whole is acted as that recipe's emotion motion, "smile", "cry"...; a feeling's own
    # gesture comes with the recipe too: every face and act of catalog/recipes.json, and its pairs)
    pairs = {(f, a) for f in acting.RECIPES["faces"] for a in ("none", *acting.RECIPES["acts"])}
    pairs |= {tuple(k.split(",")) for k in acting.RECIPES.get("pairs", {})}
    for face, act in pairs:
        parts = acting.recipe(face, act)
        names |= {parts["motion"]} if parts.get("motion") else set()
        names |= {parts["gesture"][0]} if parts.get("gesture") else set()
    return sorted(names)


def _gesture_clip(name, motion_type):
    """A gesture's version for a motion type as Performance.bodies takes it: the bones it moves, the effects' parts
    it shows (opacity 0..100) and the face parts it hides, every frame 0..frames."""
    import acting
    m = motion_types.variant(acting.gesture_motion(name), motion_type)
    skip = acting.GESTURE_SKIP.get(name, set())
    frames = range(m.frames + 1)
    clip = {"frames": m.frames + 1,
            "bones": {b: [_bone_value(bm, f) for f in frames] for b, bm in sorted(m.bones.items())
                      if (acting.GESTURE_BONE.match(b) or acting.GESTURE_EFFECT.match(b)) and b not in skip},
            "opacity": {}, "hidden": {}}
    for part, track in sorted(m.opacity.items()):
        if part in skip:
            continue
        if acting.GESTURE_EFFECT.match(part):
            clip["opacity"][part] = [_r5(track.value(f)) for f in frames]
        elif part in acting.GESTURE_HIDES.get(name, ()):
            clip["hidden"][part] = [_r5(track.value(f)) for f in frames]
    return clip


def gesture_of_clip(clip, name, frames):
    """A fixed motion's clip (motion_clips(..)["clips"][i]) filtered by the gesture rules of `name` as _gesture_clip
    filters the motion: what acting's clip of that gesture would be if it were taken from the motion clip."""
    import acting
    skip = acting.GESTURE_SKIP.get(name, set())
    out = {"frames": frames,
           "bones": {b: v for b, v in clip["bones"].items()
                     if (acting.GESTURE_BONE.match(b) or acting.GESTURE_EFFECT.match(b)) and b not in skip},
           "opacity": {}, "hidden": {}}
    for part, v in clip["opacity"].items():
        if part in skip:
            continue
        if acting.GESTURE_EFFECT.match(part):
            out["opacity"][part] = v
        elif part in acting.GESTURE_HIDES.get(name, ()):
            out["hidden"][part] = v
    return out


def _mark_clip(name):
    import acting
    m, parts, f0, f1 = acting.mark_clip(name)
    frames = range(f0, f1 + 1)
    return {"frames": f1 - f0 + 1,
            "bones": {p: [_bone_value(m.bones[p], f) for f in frames] for p in parts if m.bones.get(p)},
            "opacity": {p: [_r5(m.opacity[p].value(f)) for f in frames] for p in parts if p in m.opacity}}


def _effect_clip(name):
    import acting
    m, parts, morphed, hide, a, b = acting.effect_clip(name)
    frames = range(a, b + 1)
    return {"frames": b - a + 1, "swap": name in acting.EFFECT_SWAPS,
            "bones": {p: [_bone_value(m.bones[p], f) for f in frames] for p in parts if m.bones.get(p)},
            "opacity": {p: [_r5(m.opacity[p].value(f)) for f in frames] for p in parts if p in m.opacity},
            "hidden": {p: [_r5(m.opacity[p].value(f)) for f in frames] for p in hide if p in m.opacity},
            "morphs": {p: {t: [_r5(track.value(f)) for f in frames] for t, track in sorted(m.morphs.get(p, {}).items())}
                       for p in morphed}}


def _stripped_names(bones, opacity):
    """{type: {"bones": [...], "opacity": [...]}} of what motion_types.stripped takes out of a motion that has a
    constant track of each of these names, for every motion type but human."""
    from rig_model import BoneMotion, Motion, Track
    two = lambda v: Track([(0, v), (1, v)])  # noqa: E731
    probe = Motion("probe", 30, 1,
                   bones={b: BoneMotion(translate=two([0.0, 0.0]), rotate=two(0.0), scale=two([100.0, 100.0])) for b in bones},
                   opacity={p: two(100.0) for p in opacity})
    out = {}
    for t in motion_types.TYPES:
        if t == "human":
            continue
        left = motion_types.stripped(probe, t)
        out[t] = {"bones": sorted(set(bones) - set(left.bones)), "opacity": sorted(set(opacity) - set(left.opacity))}
    return out


def _whole_face_clip(name, motion_type):
    """The face of an emotion motion played whole for a motion type (acting.whole_face), every frame 0..frames: its
    bones [tx, ty, rotate, sx, sy], shapes and parts shown, and its face span."""
    import acting
    face = acting.whole_face(name, motion_type)
    frames = range(face["frames"] + 1)
    return {"frames": face["frames"] + 1, "span": [float(v) for v in face["span"]],
            "bones": {b: [_bone_value(bm, f) for f in frames] for b, bm in face["bones"].items()},
            "morphs": {p: {t: [_r5(float(tr.value(f))) for f in frames] for t, tr in ts.items()}
                       for p, ts in face["morphs"].items()},
            "opacity": {p: [_r5(float(tr.value(f))) for f in frames] for p, tr in face["opacity"].items()}}


# ---------------------------------------------------------------- the fixed motions (format 4: motions/<name>.json)
MOTION_FPS = 30
_CODE = {}  # name -> the code's motion, made once (code_motion)


def _code_motions():
    if not _CODE:
        for make in motion_defs.ALL:
            m = make()
            _CODE[m.name] = m
    return _CODE


CODE_MOTIONS = tuple(make().name for make in motion_defs.ALL)  # the motions the bundle carries: every code motion


def code_motion(name):
    """The code's motion of this name (motions.ALL), made once and kept; KeyError for a name it has not."""
    return _code_motions()[name]


# the designer motions the references are made with (tools/user_motion_fixtures.py), never the Mac's user_motions/
USER_FIXTURES = ROOT / "tests" / "fixtures" / "user_motions"


def _bundle_motion(name, user):
    """The motion of this name the bundle holds: a designer's of `user` ({name: Motion}), else the code's."""
    return user[name] if user and name in user else code_motion(name)


HAIR_CHAIN = ("root", "head", "back_hair")  # the bones from the root to the ones a hair layer hangs on, of every hair
HEAD_CHAIN_DIGITS = 7  # (head_chain's decimals)


def head_chain(m):
    """{bone: [[tx, ty, rotate, sx, sy] at every time of hair_motion._grid(frames)]} of the bones of HAIR_CHAIN the
    motion has a track of: the head's motion the hair's spring reads, from the keys and their easing as Python reads
    them (a frame's clip read in straight lines has no acceleration between frames). To 7 decimals, not the clips' 5:
    the spring reads a second difference over half a frame, which made the 5th decimal 1e-3 px of the hair's bend."""
    grid = hair_motion._grid(m.frames)
    out = {}
    r7 = lambda v: round(float(v), HEAD_CHAIN_DIGITS)
    for b in HAIR_CHAIN:
        bm = m.bones.get(b)
        if bm is None:
            continue
        t = hair_motion._sample(bm.translate, grid, (0.0, 0.0))
        r = hair_motion._sample(bm.rotate, grid, 0.0)
        s = hair_motion._sample(bm.scale, grid, (100.0, 100.0))
        out[b] = [[r7(t[k][0]), r7(t[k][1]), r7(r[k]), r7(s[k][0] / 100), r7(s[k][1] / 100)] for k in range(len(grid))]
    return out


def _motion_clip(m):
    """A motion's tracks, every frame 0..frames, in the engine's control format: bones [tx, ty, rotate, sx, sy],
    shapes, opacities, tints [color, values]. Only the names it has a track of. And its head chain (head_chain)."""
    frames = range(m.frames + 1)
    return {"bones": {b: [_bone_value(bm, f) for f in frames] for b, bm in sorted(m.bones.items())},
            "morphs": {p: {t: [_r5(tr.value(f)) for f in frames] for t, tr in sorted(ts.items())}
                       for p, ts in sorted(m.morphs.items())},
            "opacity": {p: [_r5(tr.value(f)) for f in frames] for p, tr in sorted(m.opacity.items())},
            "tints": {r: [color, [_r5(tr.value(f)) for f in frames]] for r, (color, tr) in sorted(m.tints.items())},
            "headChain": head_chain(m)}


HAIR_RULES = ("REACH", "LIFT", "SWING", "TIP_SLOWER", "DAMPING", "SETTLE", "STEP", "PROBE", "WIND_SPAN", "WIND_MOST",
              "FLUTTER", "WIND_LIFT", "WIND_LAG", "FOLLOW_TIMES", "WIND_TIMES")


def hair_rules():
    """The constants the hair's spring and gust read (hair_motion), by their names: the engine's hair.rs."""
    return {n: list(v) if isinstance(v, tuple) else v for n, v in ((n, getattr(hair_motion, n)) for n in HAIR_RULES)}


def hair_pack(catalog, item, head_box):
    """A bending hair as the engine reads it (hair/<item>.json), or None when nothing of it bends by its settings:
    its bending layers skinned (rig_package._live_layers of with_hair's rig: the item pack's same layers, weighted to
    the two bones it adds), those bones, and where each layer bends (hair_motion.chains_of)."""
    from rig_model import Motion
    _, rig, _, owned = catalog_rig.item_rig(catalog, hair_motion.HAIR_SLOT, item, head_box)
    settings = hair_motion.settings_for(item)
    chains = hair_motion.chains_of(rig, owned, settings)
    if not chains:
        return None
    bent, _ = hair_motion.with_hair(rig, owned, Motion("rest", MOTION_FPS, 1), settings)
    names = {p["name"] for p, _, _ in chains}
    bones = {f"{n}_{k}": bent.bones[f"{n}_{k}"] for n in sorted(names) for k in ("mid", "tip")}
    return {"item": item, "layers": [l for l in rig_package._live_layers(bent, owned) if l["name"] in names],
            "bones": {n: {"pivot": [float(b.pivot[0]), float(b.pivot[1])], "parent": b.parent} for n, b in bones.items()},
            "chains": [{"layer": p["name"], "part": which, "base": p["bone"], "span": sp} for p, which, sp in chains]}


def motion_clips(motion):
    """A fixed motion as the engine plays it whole (AvatarEngine::play_motion): its version for every motion type
    (motion_types.variant) a frame at a time, each distinct clip once ("types": type -> its clip's index), and its face
    span. What the motion's definition went through is in it as it is (the joints' limits, the held items, the arms'
    front copies); the items' secondary motions and the hair are not (the engine adds them, as the studio does)."""
    if motion.fps != MOTION_FPS:
        raise ValueError(f"{motion.name}: {motion.fps} fps (the engine's motions are {MOTION_FPS})")
    clips, types = [], {}
    for t in motion_types.TYPES:
        clip = _motion_clip(motion_types.variant(motion, t))
        if clip not in clips:
            clips.append(clip)
        types[t] = clips.index(clip)
    return {"name": motion.name, "fps": MOTION_FPS, "frames": motion.frames + 1,
            "faceSpan": [float(v) for v in motion.face_span] if motion.face_span else None,
            "types": types, "clips": clips}


def acting_data():
    """What the acting player of every avatar shares: the clips the performance plays (the gestures' for every motion
    type, filtered as Performance.bodies filters them; the comic marks'; the effects'), sampled at 30 fps, the body's
    constants, what each motion type strips and the joints' limits."""
    import acting
    import rig_pose
    gestures = {}
    for n in _gesture_names():  # (each distinct clip once: a type shares the clip of another when they are equal)
        clips, types = [], {}
        for t in motion_types.TYPES:
            clip = _gesture_clip(n, t)
            if clip not in clips:
                clips.append(clip)
            types[t] = clips.index(clip)
        gestures[n] = {"types": types, "clips": clips}
    marks = {n: _mark_clip(n) for n in sorted(acting.MARK_CLIPS)}
    effects = {n: _effect_clip(n) for n in sorted(rig_pose.EFFECTS)}
    wholes = {}
    for n in sorted(acting.WHOLE_FACE_MOTIONS):  # (their faces, as the gestures' clips: each distinct one once)
        clips, types = [], {}
        for t in motion_types.TYPES:
            clip = _whole_face_clip(n, t)
            if clip not in clips:
                clips.append(clip)
            types[t] = clips.index(clip)
        wholes[n] = {"types": types, "clips": clips}
    bones, opacity = {"root", "head", *motion_defs.breath_arms(1.0)}, set()
    clips = [c for g in gestures.values() for c in g["clips"]] + list(marks.values()) + list(effects.values()) + \
        [c for w in wholes.values() for c in w["clips"]]
    for c in clips:
        bones |= set(c["bones"])
        opacity |= set(c["opacity"]) | set(c.get("hidden", ()))
    limits = {b: [_num(v) for v in joint_rules.limit(b)] for b in sorted(bones) if joint_rules.limit(b)}
    return {
        "fps": acting.FPS, "regionLag": {k: float(v) for k, v in acting.REGION_LAG.items()},
        "gazeFollowLag": acting.GAZE_FOLLOW_LAG, "headFollow": list(acting.HEAD_FOLLOW), "lidFollow": list(acting.LID_FOLLOW),
        "followSamples": acting.FOLLOW_SAMPLES, "followStep": acting.FOLLOW_STEP,
        "aliveEase": acting.ALIVE_EASE,
        "body": {"breathEase": acting.BREATH_EASE, "lean": acting.LEAN, "laughBounce": list(acting.LAUGH_BOUNCE),
                 "headBreath": motion_defs.HEAD_BREATH, "bodyToHead": motion_defs.BODY_TO_HEAD,
                 "breathArms": [_num(v) for v in motion_defs.BREATH_ARMS], "breathRef": motion_defs.BREATH_REF},
        "effectEase": acting.EFFECT_EASE, "gestures": gestures, "marks": marks, "effects": effects, "wholeFaces": wholes,
        "strip": _stripped_names(sorted(bones), sorted(opacity)), "limits": limits}


def accessory_data():
    """The items' secondary motions (accessories.py) as the engine plays them (engine/core/src/accessory.rs), each
    bone of a kind (acc_<kind>) sampled a frame: those repeating every PERIOD over one period, frames 0..PERIOD (a
    turn's end is its start a turn on: what spins goes round on), those done once a motion (once_kinds: ONCE_KINDS and the items' own moves done once) over
    ONCE_FRAMES; the bones as [tx, ty, rotate, sx, sy], the opacities of the parts on a bone (0..100). And the tail
    sway's turns over a period, with the items whose tails sway (their own tail bones alone: other items have tail
    bones too)."""
    import accessories
    period, once_frames = accessories.PERIOD, accessories.ONCE_FRAMES
    m = accessories.accessory_motion(-(-max(period, once_frames) // period) * period)
    once = {f"acc_{k}" for k in accessories.once_kinds()}

    def clip(frames, names):
        f = range(frames + 1)
        return {"frames": frames + 1,
                "bones": {b: [_bone_value(bm, k) for k in f] for b, bm in sorted(m.bones.items()) if b in names},
                "opacity": {b: [_r5(t.value(k)) for k in f] for b, t in sorted(m.opacity.items()) if b in names}}
    every = set(m.bones) | set(m.opacity)
    sway = accessories.tail_sway(period)
    return {"period": period, "loop": clip(period, every - once), "once": clip(once_frames, once & every),
            "tailSway": {"items": sorted(i for i, kinds in accessories.load().items() if "tailsway" in kinds),
                         "turns": {b: [_r5(t.value(k)) for k in range(period + 1)] for b, t in sorted(sway.items())}}}


def sample_chat(sample):
    """The chat of a sample (catalog/chat_samples.json, or one of ours) as it is acted: {"lines": [{who, text, emotion?,
    intensity?}]}, said as it comes (not shown at once), at the actor's own pace."""
    found = next(s for s in json.loads(CHAT_SAMPLES.read_text(encoding="utf-8"))["samples"] + [EFFECTS_CHAT, BOUNDARY_CHAT, BITTER_CHAT]
                 if s["id"] == sample)
    return {"lines": [{k: v for k, v in m.items() if k in ("who", "text", "emotion", "intensity")} for m in found["messages"]]}


def sample_performances(sample):
    """{"me": Performance, "other": Performance} of a sample chat (catalog/chat_samples.json) as the studio acts a
    chat without the model (the actor's word rules): both as long as each other (acting.chat_motions)."""
    import acting
    chat = sample_chat(sample)
    perfs = {who: acting.perform(acting.chat_script(chat, who)) for who in acting.CHAT_SIDES}
    until = max(p.duration for p in perfs.values())
    return {who: p if p.duration == until else acting.perform({**acting.chat_script(chat, who), "until": until})
            for who, p in perfs.items()}


def _pairs(keys):
    return [[float(t), float(v)] for t, v in keys]


def performance_json(perf):
    """A Performance as the engine reads it: the layers' curves as the actor made them (keys and pulses), the alive
    drifts, the gestures, marks and effects at their times, and the lines."""
    return {"formatVersion": 1, "duration": float(perf.duration),
            "layers": {name: {"keys": {ch: _pairs(k) for ch, k in sorted(c.keys.items())},
                              "pulses": {ch: [_pairs(p) for p in ps] for ch, ps in sorted(c.pulses.items())}}
                       for name, c in perf.layers.items()},
            "alive": [{"channel": ch, "amplitude": float(amp), "periods": [float(p) for p in periods],
                       "phases": [float(f) for f in phases], "lifted": bool(lifted)}
                      for ch, amp, periods, phases, lifted in perf.alive],
            "gestures": [{"start": float(s), "name": n, "size": float(perf.gesture_sizes.get(i, 1.0)),
                          **({"whole": True, "until": None if perf.wholes[i] is None else float(perf.wholes[i])}
                             if i in perf.wholes else {})}
                         for i, (s, n) in enumerate(perf.gestures)],
            "marks": [{"start": float(s), "name": n} for s, n in perf.marks],
            "effects": [{"start": float(s), "end": float(e), "name": n} for s, e, n in perf.effects],
            "lines": [{"speaker": l["speaker"], "text": l["text"], "line": l["line"], "t0": float(l["t0"]),
                       "t1": float(l["t1"]), "chars": [[int(n), float(t)] for n, t in l["chars"]]} for l in perf.lines]}


def _sampled(track, frames):
    """A track's value at frames 0..frames: straight from its keys when they are one a frame (linear: the acting's),
    else Track.value."""
    ks = track.keys
    if len(ks) == frames + 1 and all(k == i for i, (k, _) in enumerate(ks)):
        return [v for _, v in ks]
    return [track.value(f) for f in range(frames + 1)]


def reference_frames(perf, motion_type, fps=30):
    """[{bones, morphs, opacity, tints}] of every frame 0..frames of the acting motion (acting._motion), in the
    engine's control format. Left out (they are rest): a bone [0, 0, 0, 1, 1], a morph of 0, a tint of 0; opacity is
    always written (its rest is the part's own)."""
    import acting
    return motion_frames(acting._motion(perf, "reference", fps, motion_type))


def motion_frames(m):
    """[{bones, morphs, opacity, tints}] of every frame 0..frames of a motion, from its tracks, in the engine's control
    format; what is at rest left out as reference_frames says."""
    n = m.frames
    bones = {}
    for b, bm in m.bones.items():
        t = _sampled(bm.translate, n) if bm.translate else [[0.0, 0.0]] * (n + 1)
        r = _sampled(bm.rotate, n) if bm.rotate else [0.0] * (n + 1)
        s = _sampled(bm.scale, n) if bm.scale else [[100.0, 100.0]] * (n + 1)
        bones[b] = [[_r5(t[k][0]), _r5(t[k][1]), _r5(r[k]), _r5(s[k][0] / 100), _r5(s[k][1] / 100)] for k in range(n + 1)]
    morphs = {p: {t: [_r5(v) for v in _sampled(track, n)] for t, track in ts.items()} for p, ts in m.morphs.items()}
    opacity = {p: [_r5(v) for v in _sampled(track, n)] for p, track in m.opacity.items()}
    tints = {role: (color, [_r5(v) for v in _sampled(track, n)]) for role, (color, track) in m.tints.items()}
    rest = [0.0, 0.0, 0.0, 1.0, 1.0]
    frames = []
    for k in range(n + 1):
        frames.append({
            "bones": {b: v[k] for b, v in bones.items() if v[k] != rest},
            "morphs": {p: {t: v[k] for t, v in ts.items() if v[k]} for p, ts in morphs.items() if any(v[k] for v in ts.values())},
            "opacity": {p: v[k] for p, v in opacity.items()},
            "tints": {role: [color, v[k]] for role, (color, v) in tints.items() if v[k]}})
    return frames


MOTION_PICK_COMBOS = ("basic", "coat")  # the combinations the motions' pictures are compared on
FADE_PICK_MOTIONS = ("smile", "cry", "angry")  # the motions the face items' fade is drawn on
FADE_PICK_COMBOS = ("gloves", "mask")  # (glasses: dimmed as a face item; a mask over the eyes: nearly gone)


def eye_cover_values(face_span, last, fade):
    """The opacity of a face item fading by `fade` over a motion whose last frame is `last`, at every frame 0..last
    (fragments.eye_cover_opacity's keys read in straight lines between them); None: no fade (no face span)."""
    import fragments
    prop = fragments.eye_cover_opacity(tuple(face_span) if face_span else None, last, fade)
    if prop is None:
        return None
    if not prop["a"]:
        return [prop["k"]] * (last + 1)
    keys = [(k["t"], k["s"][0]) for k in prop["k"]]
    out = []
    for f in range(last + 1):
        if f <= keys[0][0]:
            out.append(keys[0][1])
            continue
        for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
            if t0 <= f <= t1:
                out.append(v0 + (v1 - v0) * (f - t0) / (t1 - t0) if t1 > t0 else v1)
                break
        else:
            out.append(keys[-1][1])
    return out


def motion_fade(m, manifest_fade=None):
    """{"eyeCover": [...] or None, "faceItem": [...] or None}: a motion's fade of the face items, every frame."""
    import fragments
    fades = manifest_fade or {"eyeCover": fragments.EYE_COVER_FADE, "faceItem": fragments.FACE_ITEM_FADE}
    return {k: eye_cover_values(m.face_span, m.frames, fades[k]) for k in ("eyeCover", "faceItem")}


def fade_items(manifest, pkg):
    """{item index: "eyeCover" | "faceItem"} of an assembled package's face items (the slot of the manifest's
    faceFade), as the engine finds them."""
    slot = manifest.get("faceFade", {}).get("slot")
    out = {}
    for i, it in enumerate(pkg["items"]):
        if it["slot"] == slot:
            key = f"{it['slot']}/{it['item']}"
            entry = manifest["items"][manifest["aliases"].get(key, key)]
            out[i] = "eyeCover" if entry.get("coversEyes") else "faceItem"
    return out


def motion_fixtures(out, motions=CODE_MOTIONS, fades=None, user=None):
    """The fixed motions' references (out/motions/): <name>__<type>.frames.json, every frame of the motion's version
    for the motion type from its tracks (motion_frames: not from the clip the bundle has), <name>.fade.json (the face
    items' fade: motion_fade) and picks.json (motion_picks; fades: {combo: fade_items} of FADE_PICK_COMBOS). user: the
    designer motions of the test bundle ({name: Motion}), after the code's."""
    out = Path(out)
    for name in (*motions, *(user or {})):
        m = _bundle_motion(name, user)
        for t in motion_types.TYPES:
            _write(out / "motions" / f"{name}__{t}.frames.json",
                   {"fps": MOTION_FPS, "frames": motion_frames(motion_types.variant(m, t))})
        _write(out / "motions" / f"{name}.fade.json", motion_fade(m))
    return motion_picks(out, motions, fades, user)


def motion_picks(out, motions=CODE_MOTIONS, fades=None, user=None):
    """[{"motion", "combo", "frame"}] of the frames the engine's pictures of the motions are compared at (written to
    out/motions/picks.json): on each of MOTION_PICK_COMBOS, the first frame, the middle of the face span and the last.
    With fades ({combo: fade_items}), FADE_PICK_MOTIONS on those combinations too, also halfway into the fade, each
    with "itemOpacity": {item index: the face item's opacity at that frame}."""
    picks = []
    for name in (*motions, *(user or {})):
        m = _bundle_motion(name, user)
        on, off = m.face_span or (0, m.frames)
        for combo in MOTION_PICK_COMBOS:
            for frame in sorted({0, int(on + off) // 2, m.frames}):
                picks.append({"motion": name, "combo": combo, "frame": frame})
        if name not in FADE_PICK_MOTIONS:
            continue
        fade = motion_fade(m)
        for combo, items in (fades or {}).items():
            for frame in sorted({0, max(0, int(on) - 3), int(on + off) // 2, m.frames}):
                opacity = {str(i): fade[kind][frame] for i, kind in items.items() if fade[kind] is not None}
                picks.append({"motion": name, "combo": combo, "frame": frame, "itemOpacity": opacity})
    _write(Path(out) / "motions" / "picks.json", picks)
    return picks


HAIR_MOTIONS = CODE_MOTIONS  # the motions the hair's bend is compared on (every test combination whose hair bends)
HAIR_PICK_COMBOS = ("basic", "coat", "front", "wind")  # the combinations whose bent hair is drawn (refs/hair__*.png)
HAIR_PICK_MOTIONS = ("smile", "cry", "angry")  # the motions it is drawn in


def _r6(v):
    return round(float(v), 6)


def hair_values(rig, owned, motion, settings, wind=True):
    """{"frames": N, "layers": {layer: {"mid": [[x, y]] , "tip": [[x, y]]}}} of a hair bent over a motion: the tracks
    with_hair adds, every frame 0..N (the tip's as its track has it: from the mid bone). No layers: nothing bends."""
    _, moved = hair_motion.with_hair(rig, owned, motion, settings, wind=wind)
    layers = {}
    for name, bm in sorted(moved.bones.items()):
        if name.endswith(("_mid", "_tip")) and name not in motion.bones:
            layer, point = name.rsplit("_", 1)
            layers.setdefault(layer, {})[point] = [[_r6(v[0]), _r6(v[1])] for _, v in bm.translate.keys]
    return {"frames": motion.frames, "layers": layers}


def _hair_rig(catalog, selection, head_box):
    item = catalog.selected(hair_motion.HAIR_SLOT, selection)
    if not item:
        return None, None
    _, rig, _, owned = catalog_rig.item_rig(catalog, hair_motion.HAIR_SLOT, item, head_box)
    return item, (rig, owned)


def _most_bent(values):
    """The frame whose tip is furthest from rest, of all the layers (the tip's place: mid + tip)."""
    best, at = -1.0, 0
    for v in values["layers"].values():
        for f, (m, t) in enumerate(zip(v["mid"], v["tip"])):
            d = ((m[0] + t[0]) ** 2 + (m[1] + t[1]) ** 2) ** 0.5
            if d > best:
                best, at = d, f
    return at


def hair_combos(catalog, combos, head_box=None):
    """The ids of `combos` whose hair bends (hair_motion.chains_of: a hair layer hanging far enough whose part moves)."""
    head_box = head_box or catalog_rig.reference_head_box(catalog)
    bending = []
    for cid, sel in combos.items():
        item, rigged = _hair_rig(catalog, sel, head_box)
        if item and hair_motion.chains_of(*rigged, hair_motion.settings_for(item)):
            bending.append(cid)
    return bending


def hair_fixtures(out, catalog, combos, motions=HAIR_MOTIONS, pick_combos=HAIR_PICK_COMBOS,
                  pick_motions=HAIR_PICK_MOTIONS, acting_picks=True, user=None):
    """The hair's bend the engine is compared with (out/hair/): motion__<motion>__<combo>.json (hair_values of the
    combination's hair over the motion's version for its motion type, its wind as set) for every combination of
    `combos` whose hair bends, acting__<sample>__<who>.json (the sample's acting on PICK_COMBOS[who], without wind: the
    acting tab's), and picks.json (the frames drawn: `pick_motions` on `pick_combos`, the acting's picks on theirs).
    user: the designer motions of the test bundle ({name: Motion}), bent as the code's after them."""
    import acting
    out = Path(out)
    head_box = catalog_rig.reference_head_box(catalog)
    picks = []
    for cid in hair_combos(catalog, combos, head_box):
        item, rigged = _hair_rig(catalog, combos[cid], head_box)
        mtype = motion_types.type_of_selection(catalog, combos[cid])[0]
        settings = hair_motion.settings_for(item)
        for name in (*motions, *(user or {})):
            m = _bundle_motion(name, user)
            values = hair_values(*rigged, motion_types.variant(m, mtype), settings)
            _write(out / "hair" / f"motion__{name}__{cid}.json", values)
            if cid in pick_combos and name in pick_motions:
                on, off = m.face_span or (0, m.frames)
                for frame in sorted({0, int(on + off) // 2, _most_bent(values), m.frames}):
                    picks.append({"kind": "motion", "motion": name, "combo": cid, "frame": frame})
    if not acting_picks:
        _write(out / "hair" / "picks.json", picks)
        return picks
    acted = json.loads((out / "acting" / "picks.json").read_text(encoding="utf-8"))
    for sample in SAMPLES:
        for who, perf in sample_performances(sample).items():
            cid = PICK_COMBOS[who]
            item, rigged = _hair_rig(catalog, combos[cid], head_box)
            values = hair_values(*rigged, acting._motion(perf, "reference", 30, "human"), hair_motion.settings_for(item),
                                 wind=False)
            _write(out / "hair" / f"acting__{sample}__{who}.json", values)
            if cid in pick_combos and values["layers"]:
                picks += [{"kind": "acting", "sample": sample, "who": who, "combo": cid, "frame": p["frame"]}
                          for p in acted if p["sample"] == sample and p["who"] == who]
    _write(out / "hair" / "picks.json", picks)
    return picks


def curve_cases(seed=11):
    """[{"keys": [[t, v]], "at": [[t, v]]}]: Curves._at (a monotone cubic through the keys) on lines of keys, from half
    a second before the first key to half a second after the last, every 0.01 s."""
    import random
    import acting
    lines = [[(1.0, 0.5)], [(0.5, 0.0), (1.5, 1.0)], [(0.5, 0.2), (0.5, 0.9), (1.5, 0.4)],
             [(0.0, 0.0), (0.5, 1.0), (1.0, 0.2), (1.5, 0.8), (2.0, 0.0)],
             [(0.0, 0.3), (0.5, 0.3), (1.0, 0.3), (1.5, 1.0), (2.0, 1.0)],
             [(1.5, 0.4), (0.0, 0.0), (1.0, 0.9), (0.5, -0.3), (2.0, 0.0)]]
    rng = random.Random(seed)
    for _ in range(20):
        ts = sorted(round(rng.uniform(0.0, 4.0), 3) for _ in range(rng.randint(2, 9)))
        lines.append([(t, round(rng.uniform(-1.0, 1.0), 3)) for t in ts])
    cases = []
    for keys in lines:
        c = acting.Curves()
        for t, v in keys:
            c.add("x", t, v)
        track = c.keys["x"]
        lo, hi = min(t for t, _ in keys) - 0.5, max(t for t, _ in keys) + 0.5
        at = [[round(lo + 0.01 * i, 2), round(float(c._at(track, round(lo + 0.01 * i, 2))), 9)]
              for i in range(int(round((hi - lo) / 0.01)) + 1)]
        cases.append({"keys": [[t, v] for t, v in keys], "at": at})
    return cases


def acting_fixtures(out, catalog=None):
    """The samples' acting for the engine to be tested against: both avatars' performances (out/performances), the
    poses of the face channels a frame (out/acting/*.poses.json) and the baked motion's controls (…frames.json), and the
    curve cases."""
    out = Path(out)
    catalog = catalog or Catalog()
    combos = fixture_combos(catalog)
    index = {"samples": [], "combos": {"me": combos["basic"], "other": combos["coat"]}}
    titles = {s["id"]: s["title"] for s in json.loads(CHAT_SAMPLES.read_text(encoding="utf-8"))["samples"]
              + [EFFECTS_CHAT, BOUNDARY_CHAT, BITTER_CHAT]}
    for sample in SAMPLES:
        if sample not in FIXTURE_ONLY:
            index["samples"].append({"id": sample, "title": titles[sample]})
        for who, perf in sample_performances(sample).items():
            _write(out / "performances" / f"{sample}__{who}.json", performance_json(perf))
            _write(out / "acting" / f"{sample}__{who}.poses.json",
                   {"fps": 30, "poses": [{k: round(float(v), 6) for k, v in p.items()} for p in perf.poses(30)]})
            types = list(motion_types.TYPES) if sample in TYPED_SAMPLES else list(TYPES_OF.get(sample, ("human",)))
            for t in types:
                _write(out / "acting" / f"{sample}__{who}__{t}.frames.json", {"fps": 30, "frames": reference_frames(perf, t)})
    _write(out / "performances" / "index.json", index)
    # (the chats the performances were made of, for the engine to plan them itself and draw the same moments)
    _write(out / "acting" / "chats.json", {sample: sample_chat(sample) for sample in SAMPLES})
    acting_picks(out)
    _write(out / "curve_cases.json", curve_cases())


PICK_COMBOS = {"me": "basic", "other": "coat"}  # (both wear human-type outfits: their frames are the "human" ones)
MARK_PICK_AFTER = 10  # frames after a mark shows that it is picked


def acting_picks(out):
    """[{"sample", "who", "combo", "frame"}] of the moments of the samples' acting the engine's pictures are compared at
    (written to out/acting/picks.json): the middle of each gesture, MARK_PICK_AFTER frames after each mark's start,
    the middle of each effect's on-span, the frame the emotion layer's weights add up to most, and 1/3 and 2/3 of the
    length; each once, all within 0..last frame."""
    import acting
    out = Path(out)
    fps, picks = acting.FPS, []
    for sample in SAMPLES:
        for who, perf in sample_performances(sample).items():
            last = int(round(perf.duration * fps))
            frames = {last // 3, 2 * last // 3}
            for start, name in perf.gestures:
                frames.add(int(round(start * fps)) + motion_types.variant(acting.gesture_motion(name), "human").frames // 2)
            for start, _ in perf.marks:
                frames.add(int(round(start * fps)) + MARK_PICK_AFTER)
            for start, end, _ in perf.effects:
                frames.add((int(round(start * fps)) + int(round(end * fps))) // 2)
            emotion = perf.layers["emotion"]
            weights = [sum(emotion.value(ch, k / fps) for ch in emotion.channels() if ch.startswith("expr:") and "@" not in ch)
                       for k in range(last + 1)]
            if max(weights) > 0:
                frames.add(weights.index(max(weights)))
            for frame in sorted(f for f in frames if f >= 0):
                picks.append({"sample": sample, "who": who, "combo": PICK_COMBOS[who], "frame": min(frame, last)})
    picks = [dict(t) for t in sorted({tuple(p.items()) for p in picks}, key=lambda t: (SAMPLES.index(t[0][1]), t[1][1], t[3][1]))]
    _write(out / "acting" / "picks.json", picks)
    return picks


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode()).hexdigest()


def all_keys(catalog):
    """ "slot/item" of everything the catalog draws: the base, then every item of every asset slot (not the emoji)."""
    return ["base/-"] + [f"{slot}/{item['id']}" for slot, spec in catalog.slots.items()
                         if catalog.kind(slot) == "asset" and slot != "emoji" for item in spec.get("items", [])]


def write_bundle(catalog, keys, out, head_box=None, failed=None, each=None, motions=(), user=None, hair=True):
    """Write the bundle of these items ("slot/item") into out; returns the manifest. An item drawn as an earlier one
    of its group (a face's colorings: catalog_rig.shared_rigs) is written once and aliased.

    An item that cannot be rigged stops the export, unless a list is given as failed: then (key, error) is added to
    it, the item left out (the engine draws the rest and names it missing) and the others written. each(key) is
    called as an item is written. motions: the names of the code's motions written whole (motion_clips) in
    motions/<name>.json; the other files are the same with them or without. user: the designer motions put into
    the release ({name: Motion}, user_motions.released), written the same way after them, "source" "user". hair: each hair item that bends by its
    settings in hair/<item>.json (hair_pack) and the manifest's "hair", "hairSettings" and "hairRules"; the other
    files are the same with it or without (the engine bends the hair from these alone)."""
    out = Path(out)
    head_box = head_box or catalog_rig.reference_head_box(catalog)
    shared_rigs = catalog_rig.shared_rigs(catalog)
    import fragments
    manifest = {"formatVersion": FORMAT_VERSION, "items": {}, "aliases": {}, "motions": {},
                # the face items give way while a fixed motion's face is on (fragments.eye_cover_opacity): one over the
                # eyes ("coversEyes" of its item) nearly gone, the others dimmed
                "faceFade": {"slot": catalog_rig.EYE_COVER_SLOT, "eyeCover": fragments.EYE_COVER_FADE,
                             "faceItem": fragments.FACE_ITEM_FADE}}
    for name in motions:
        clip = motion_clips(code_motion(name))
        file = f"motions/{name}.json"
        manifest["motions"][name] = {"file": file, "sha256": _write(out / file, clip), "frames": clip["frames"],
                                     "source": "code"}
    for name, motion in (user or {}).items():
        clip = motion_clips(motion)
        file = f"motions/{name}.json"
        manifest["motions"][name] = {"file": file, "sha256": _write(out / file, clip), "frames": clip["frames"],
                                     "source": "user"}
    unriggable = set()
    for key in keys:
        source = shared_rigs.get(key, key)
        if source in unriggable:
            continue
        if source != key:
            manifest["aliases"][key] = source
        if source in manifest["items"]:
            continue
        slot, item = source.split("/", 1)
        file = f"items/{slot}/{item.replace('/', '_')}.json"
        try:
            pack = item_pack(catalog, slot, item, head_box)
        except Exception as e:  # (whatever the rigging of one drawing raises: reported, not hidden)
            if failed is None:
                raise
            failed.append((source, f"{type(e).__name__}: {e}"))
            unriggable.add(source)
            manifest["aliases"].pop(key, None)
            continue
        digest = _write(out / file, pack)
        manifest["items"][source] = {"file": file, "sha256": digest, "motionType": item_motion_type(catalog, slot, item)}
        if slot == catalog_rig.EYE_COVER_SLOT:
            scene = catalog_rig.item_rig(catalog, slot, item, head_box)[0]  # (the pack does not carry what it covers)
            manifest["items"][source]["coversEyes"] = bool(catalog_rig.covers_eyes(scene, slot, item))
        if hair and slot == hair_motion.HAIR_SLOT:
            try:
                bending = hair_pack(catalog, item, head_box)
            except Exception as e:  # (as an item that cannot be rigged: the hair then stands as drawn)
                if failed is None:
                    raise
                failed.append((f"hair:{source}", f"{type(e).__name__}: {e}"))
                bending = None
            if bending is not None:
                file = f"hair/{item.replace('/', '_')}.json"
                manifest.setdefault("hair", {})[item] = {"file": file, "sha256": _write(out / file, bending)}
                manifest.setdefault("hairSettings", {})[item] = hair_motion.settings_for(item)
        if each:
            each(source)
    if manifest.get("hair"):
        manifest["hairRules"] = hair_rules()
    _write(out / "catalog.json", catalog.raw)  # (with catalog/fixes.json applied, as the pipeline reads it)
    _write(out / "shared.json", shared_data())
    _write(out / "manifest.json", manifest)
    return manifest


def load_bundle(out):
    out = Path(out)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    shared = json.loads((out / "shared.json").read_text(encoding="utf-8"))
    packs = {key: json.loads((out / entry["file"]).read_text(encoding="utf-8")) for key, entry in manifest["items"].items()}
    return manifest, shared, packs


def load_hair(out, manifest):
    """{item: hair_pack} of a written bundle's bending hairs."""
    return {item: json.loads((Path(out) / entry["file"]).read_text(encoding="utf-8"))
            for item, entry in manifest.get("hair", {}).items()}


def motion_type(catalog, manifest, selection, shared):
    """motion_types.type_of_selection, from the items' own types in the manifest."""
    def own(slot):
        key = f"{slot}/{catalog.selected(slot, selection)}"
        return (manifest["items"].get(manifest["aliases"].get(key, key)) or {}).get("motionType")
    sp = catalog.selected(shared["spitemSlot"], selection)
    if sp and catalog.item(shared["spitemSlot"], sp):
        return own(shared["spitemSlot"]) or motion_types.DEFAULT
    if own(shared["suitSlot"]) == motion_types.SUIT:
        return motion_types.SUIT
    if any(own(slot) == motion_types.LEGFIX for slot in shared["heavySlots"] if catalog.selected(slot, selection)):
        return motion_types.LEGFIX
    return "human"


def assemble(catalog, manifest, shared, packs, selection, hair=None):
    """The rig package (format 1, as catalog/rig_engine.js reads it) of a selection from the bundle's items: what
    rig_package.build makes, every item from its rig. The engine's assembly is tested against it. hair ({item: its
    hair_pack}): a bending hair's layers of the same names in place of its item pack's, and its two bones a layer
    added to the item's bones (what the engine assembles from hair/<item>.json)."""
    from auto_rig import BROWS_PART, CHEEK_PART
    visible = {}
    for layer in catalog.layers(selection):
        visible.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    face_slot = shared["faceSlot"]
    face = catalog.selected(face_slot, selection)
    stack, items, missing, roles, arms, leg_limit = [], [], [], {}, None, {}
    for slot, item in catalog.selected_items(selection):
        key = f"{slot}/{item}"
        pack = packs.get(manifest["aliases"].get(key, key))
        if pack is None:
            missing.append(key)
            continue
        if pack.get("legLimits"):
            leg_limit = {k: min(leg_limit.get(k, v), v) for k, v in pack["legLimits"].items()}
        if slot == face_slot:
            roles, arms = pack["roles"], pack["arms"]
        effects = slot != face_slot or item == face
        shown = visible.get((slot, item), set())
        bent = (hair or {}).get(manifest["aliases"].get(key, key).split("/", 1)[1]) if slot == hair_motion.HAIR_SLOT else None
        swap = {l["name"]: l for l in bent["layers"]} if bent else {}
        kept = [copy.deepcopy(swap.get(l["name"], l)) for l in pack["layers"]
                if (l["layerKey"] == "effect" and effects) or l["layerKey"] in shown]
        index = len(items)
        items.append({"slot": slot, "item": item, "bones": {**pack["bones"], **bent["bones"]} if bent else pack["bones"]})
        for l in sorted(kept, key=lambda l: l["order"]):
            l["itemIndex"] = index
            stack.append((l["band"], len(stack), l))
    layers = [s[2] for s in sorted(stack, key=lambda s: (-s[0], s[1]))]
    colors = catalog.colors(selection)
    for l in layers:
        for p in l["paths"]:
            if p.get("fill") is not None:
                p["role"] = next((r for r, c in roles.items() if all(abs(a - b) < 2e-3 for a, b in zip(c, p["fill"]))), None)
            if p.get("colorId") and p["colorId"] in colors:
                rgb = rig_package._rgb(colors[p["colorId"]])
                if p.get("fill") is not None:
                    p["fill"] = rgb
                elif p.get("stroke") is not None:
                    p["stroke"] = rgb
    background = catalog.background(selection)
    return {"format": 1, "canvas": shared["canvas"], "items": items, "layers": layers,
            "face": {"brows": any(l["name"] == BROWS_PART for l in layers), "cheeks": any(l["name"] == CHEEK_PART for l in layers)},
            "roles": roles, "arms": arms, "missing": missing, "joints": shared["joints"], "legLimits": leg_limit or None,
            "motionType": motion_type(catalog, manifest, selection, shared), "held": shared["held"],
            "armFront": shared["armFront"], "thanksArm": shared["thanksArm"],
            "background": rig_package._rgb(background) if background else None}


def fixture_combos(catalog):
    """{id: selection} the engine is tested with: some of catalog/check_combos.json, a face coloring sharing the
    basic face's rig (catalog_rig.shared_rigs), a face item over the eyes, a hair only the front of which bends and a
    hair whose wind blows."""
    listed = {c["id"]: c["selection"] for c in json.loads(COMBOS.read_text(encoding="utf-8"))["combos"]}
    combos = {i: dict(listed[i]) for i in COMBO_IDS}
    face = combos["basic"]["faceexpression"]
    alias = next(k for k, v in sorted(catalog_rig.shared_rigs(catalog).items()) if v == f"faceexpression/{face}")
    combos["coloring"] = {**combos["basic"], "faceexpression": alias.split("/", 1)[1]}
    combos["mask"] = {**combos["basic"], "faceitem": "faceitem015"}  # (over the eyes: catalog/fixes.json coversEyes)
    combos["front"] = {**combos["basic"], "hair": "hair002"}  # (a hair only the front of which bends)
    combos["wind"] = {**combos["basic"], "hair": "hair004"}  # (its wind blown: catalog/hair_motion.json)
    return combos


# ---------------------------------------------------------------- the planner (acting.perform and what it is made of)
# What the Rust planner is compared with: the actor's steps (the random numbers, parse_line, the mouths, the moods and
# the budgets of a line) and, for some hundreds of chats, the plans of both avatars. Every dict whose order matters is a
# list of pairs [[key, value], ...]; numbers are Python's own, unrounded.
PLANNER_SEED = 20261008  # (the corpus is picked with it)
DIALOGUES = ROOT / "training" / "data" / "dialogues"
DIALOGUES_RELABEL = ROOT / "training" / "data" / "dialogues_relabel"  # (the newer labels: a face and an act per sentence)
DIALOGUES_LANG = ROOT / "training" / "data" / "dialogues_lang"
SAMPLES_SET, CORPUS_SET = 32, 300
V4_SET = (200, 100)  # (dialogues of dialogues_relabel, of dialogues_lang)
RANDOM_SEEDS = (0, 1, 2, 3, 7, 42, 100, 255, 65535, 1000003, 2 ** 31 - 1, 2 ** 31, 2 ** 32 - 2, 2 ** 32 - 1, 2 ** 32,
                2 ** 32 + 1, 2 ** 40 + 5, 2 ** 53 + 1, 2 ** 63, 2 ** 64 - 1)
RANDOM_TEXTS = ("안녕", "0:me:안녕하세요", "1:other:응 잘 지냈지. 너는?", "와 진짜 오랜만이야! 잘 지냈어?", "hello", "ㅋㅋㅋㅋ", "",
                "😀", "나도 잘 지냈어. 반가워!", "아… 나 네 생일 까먹었어. 미안해.", "[윙크]", "헐 대박. 나 합격했어!", "こんにちは",
                "2:me:고마워", "3:other:미안해", "오늘 뭐 해?", "메롱~", "괜찮아.", "밥 먹었어?", "a" * 100)
RANDOM_RANGES = ((0.0, 1.0), (-1.0, 1.0), (0.5, 2.5), (-0.3, 0.3), (10.0, 20.0), (0.0, 0.0), (3.0, -2.0), (0.1, 0.35))
MOUTH_RATES = (None, 0.11, 0.2)  # (None: acting.SYLLABLE)
MOUTH_STARTS = (0.0, 0.7, 2.35)
MOUTH_TEXTS = 300
# texts the planner must read right (the sentence splitter and the tags); the longest is 2,000 characters
BOUNDARY_TEXTS = ("", "   ", "[웃음]", "[기쁨][슬픔]", "😀", "😂😂😂", "https://example.com/a?b=1&c=2 여기 봐", "kim@example.com 로 보내줘",
                  "3.14 보다 크고 2.5배야", "Mr. Kim is here.", "Mr. Kim is here. He said hi.", "음...", "음… 글쎄", "아~ 좋다~ 진짜~", "안녕！뭐해？",
                  "안녕。잘 가．", "가나다라마바사아자차" * 200, "[기쁨", "[기쁨 좋아","[기쁨:0.8]좋아", "[슬픔 0.5]싫어", "[슬픔 0.5]싫어. 정말.", "[윙크]", "비밀이야. [윙크]",
                  "[속마음:걱정]괜찮아", "괜찮아. [속마음:걱정]", "[도리도리] 아니야", "[시선:아래] 음…", "ㅋㅋㅋ 웃겨 하하하 ㅎㅎ", "ㅁㅂㅍ 밥 봄 팜",
                  "I am fine. How are you? Wow!", "Hello, world 123 and 4.5.", "こんにちは。元気ですか？はい！", "1 2 3 4 5", "메롱~ 놀리지마",
                  "\n\n줄바꿈\n있는 글\n")
RULE_SAMPLE_TAGS = ("끄덕", "도리도리", "갸웃", "시선:아래", "시선:위", "시선:옆", "시선:왼쪽", "시선:오른쪽", "윙크")
# lines judged in ways the corpus' labels are not (text, what parse_line is given): the acting model's face and act
# with its sureness, a feeling held in, a sentence without a beat or with an empty one, a beat under an emotion tag,
# a mix of feelings (whole numbers among its weights), an emoji standing in where the rules find no feeling, a
# hidden feeling in and out of the line's sentences
_beat = lambda emotion, intensity, cue="none", **more: {"emotion": emotion, "intensity": intensity, "cue": cue, **more}  # noqa: E731
JUDGED_TEXTS = (
    ("좋아. 근데 좀 그래. 아무튼 고마워!", {"beats": [_beat("joy", 0.7, face="joy", act="none", sure=0.9, hold=False), None,
                                           _beat("thanks", 1.0, "chest", face="joy", act="thank", sure=0.55, hold=False)]}),
    ("됐어, 괜찮아. 진짜야.", {"beats": [_beat("sulky", 0.7, "look_away", face="sulky", act="none", sure=0.8, hold=True)]}),
    ("됐어. 진짜야.", {"beats": [_beat("sulky", 0.4, face="sulky", act="none", sure=0.8, hold=True),
                              _beat("calm", 0.45, face="calm", act=None, sure=None, hold=False)]}),
    ("응 그래.", {"beats": [_beat("calm", 0.4, "nod")]}),
    ("[기쁨] 좋아! 정말.", {"beats": [_beat("sad", 1.0, "wink")]}),
    ("하나. 둘. 셋.", {"beats": [None, _beat("joy", 0.7, "hop")]}),
    ("하나. 둘. 셋.", {"beats": [{"emotion": "joy"}, {}, {"cue": "wink"}]}),
    ("하나. 둘.", {"beats": [_beat({"joy": 0.6, "calm": 0.4}, 0.45), _beat({"calm": 3, "joy": 1}, 0.45)]}),
    ("좋기도 하고 슬프기도 해.", {"emotion": {"joy": 2, "sad": 1.0}, "intensity": 0.8}),
    ("그냥 그래. 정말.", {"emotion": {"calm": 0.7, "neutral": 0.3}, "intensity": 0.4}),
    ("그냥 그래.", {"emotion": "calm"}),
    ("밥 먹었다 😂", {"emotion": "calm", "intensity": 0.3}),
    ("밥 먹었다 😂", {}), ("밥 먹었다 😂😂😂", {}), ("밥 먹었다 👍", {}), ("밥 먹었다 🥺 😭😭", {}), ("밥 먹었다 😊 좋아", {}),
    ("비밀. 진짜.", {"beats": [_beat("joy", 0.7, "wink")], "hidden": {"emotion": "worry", "n": 1}}),
    ("비밀. 진짜.", {"hidden": {"emotion": "worry", "n": 2}}), ("비밀. 진짜.", {"hidden": {"emotion": "worry", "n": -1}}),
    ("[속마음:슬픔]괜찮아.", {"hidden": {"emotion": "worry", "n": 0}}),
    ("아오! 진짜 속상하다.", {"beats": [_beat("calm", 0.4, "wave", face="calm", act="none", sure=0.99, hold=True),
                                      _beat("sad", 0.7, "look_down", face="sad", act="none", sure=0.9, hold=False)]}),
    ("[기쁨] 아오!", {"beats": [_beat("calm", 0.4, face="calm", act="none", sure=0.99, hold=False)]}),
    ("에휴… 쳇!", {"beats": [_beat("calm", 0.4, "wave", face="calm", act="none", sure=0.99, hold=True),
                            _beat("joy", 0.7, "cheer", face="joy", act="none", sure=0.9, hold=False)]}),
)
# interjections alone (acting.INTERJECTIONS): as listed, written longer or doubled, drawn out (Hangul, Japanese), in
# other cases and spacing, and what is not one (with words, a mark alone, one the list leaves out)
INTERJECTION_TEXTS = (
    "아오!", "아오오!!", "쳇쳇.", "하아아…", "에휴우…", "히이익!", "ㅋㅋㅋㅋ", "하하하", "Ughhh!!", "  Oh   MY god!! ", "えーっ！？", "아야",
    "아야야!", "하아암…", "우웩!", "아 맞다!", "휴, 다행이다.", "어?", "아오 진짜 짜증나", "에휴… 쳇! 아오!!", "İ", "ÖH!", "아", "~~~",
    "ㅇ", "아아아", "이이", "와아", "우와", "하아 하아", "はぁ…", "ちぇっ", "うーん…", "えへへ", "わーい！", "Hmm...", "OOPS", "ewww", "Aww~",
    "하…", "흥!", "아이고오…", "웨에엑", "아 맞다아", "에이~~", "히히히히", "ふぅ～", "げっ!", "아　오",
)
# texts that go through every branch of the actor's regexes and of the str methods it calls (the engine writes each by
# hand): links, addresses and bare domains with what may follow them, dots that end nothing, tags, laughs, the ends of
# a confession, the words that count only alone, spaces that are not " ", the characters put aside while splitting
PATTERN_TEXTS = (
    "https://example.com/a?b=1&c=2", "http://a.b/c.d, 그리고 다음.", "https://x.y/z!!! 봐", "(https://x.y/z).", "https://", "https:// x",
    "www.", "www.a", "www.naver.com.", "www. 그리고", "http://a\n다음 줄", "https://가나다.kr/길?", "httpx://a.b", "보세요https://a.b/c… 끝",
    "kim@example.com", "a.b+c-d@x-y.co.kr.", "x@y", "x@y.", "@a.b", "a@@b.c", "kim@example.com로 보내", "a@b.c@d.e", "메일은 a_b@c.d.e. 끝.",
    "naver.com", "naver.com에서 봐", "이거naver.com 봐", "a-b.com-c 그리고", "x.co.kr/path/to.html?x=1. 끝", "sub.domain.io/", "foo.dev/a)… 응",
    "-a.com", "a.com.", "a.b.c", "a.communication", "a.co", "a.com/x y", "google.com/검색?q=1! 와", "me.app.dev.org", "a..com", "a.com/",
    "v1.2.3 나왔어", "file.me", "3.5.kr", "a.com,b.net;c.org", "x.jp/~user/ 봐", "a.io?b", "a.kr/]", "가.com/나.다 라",
    "3.14", "1.2.3", "٣.٥ 아랍 숫자", "１.５ 전각", "Mr. Kim", "Mrs. Park. Ms. Lee! Dr. No? St. Paul vs. them", "aMr. x", "Mr.Kim", "vs.", "Mrs.",
    "DrMr. x", "한Mr. x", "_Dr. x", "(Dr. x) 안녕.", "3. 4", ".5", "5.", "Mrs. ", "Mr.  Kim", "Ms.\n", "vs. vs. vs.", "2.5. 3.5",
    "[a][b]", "[]", "[]a]", "[a[b]c]", "[a\nb]", "]a[", "[[a]]", "[기쁨:abc]", "[윙크][끄덕] 응. [기쁨 0.9][도리도리]", "말 [기쁨] 중간 [슬픔:0.3] 바꿈.",
    "[ ]", "안녕 [ ]", "[ ] 안녕", "[:]", "[기쁨:abc]좋아", "[기쁨:]좋아", "[ 기쁨 0.3 ] 좋아", "[기쁨\t1_0e-1] 좋아", "[기쁨 0.5 0.9] 좋아", "[손흔들기] ... [윙크] 안녕",
    "하하", "푸하", "푸하하", "푸푸하하", "푸하 하하", "하", "ㅋ", "ㅋㅋㅋㅎㅎ", "하허헤히호후흐", "푸ㅋㅋ", "하하ㅋㅋ", "ㅋㅎ", "푸하핫", "아하하하하 웃겨 ㅎㅎㅎ",
    "좋아해", "좋아해요", "좋아해요~ ㅎㅎ♡", "안 좋아해", "못 좋아해", "안좋아해", "좋아해서 그랬어", "널 좋아하고 있어", "사랑합니다요", "사랑해 ❤",
    "좋아해요요", "너안 좋아해", "좋아한다 좋아해", "진짜 사랑한다\U00003000", "좋아합니다~~", "나 너 좋아해?", "좋아해. 사랑해! 정말?",
    "회사랑 놀자", "사랑", "내 사랑", "몰라", "몰라도 돼", "난몰라", "몰라요", "흥", "흥미로워", "부흥", "흥!", "응", "반응", "응응", "응 그래", "회사랑 사랑해",
    "몰라서 몰라", "a흥b", "흥흥", "응?", "?!", "!?", "진짜?!", "음… 글쎄", " 음", "어...", "어… 뭐지?", "왜?", "뭐 해?  ", "대박!!! 너무 좋아!", "ㅠㅠ 슬퍼",
    "좋아 좋다 좋은", "걱정돼. 무서워! 화나?", "되게 무섭고 떨려", "a\x1cb\x1dc", "\U00003000전각 공백\U00003000", "x\xa0y.\xa0z", "\x1f끝\x1f", "한\U00002028줄\U00002029끝",
    "x\x85y", "a\U0000e000b\U0000e004c", "끝\U00002024 다음", "\U0000e001 물음", "안 돼!", "안 돼요", "안, 돼", "안녕 돼지", "Hello world", "123 가", "...", "아니, 그게",
    "안", "ABC abc İ K Å é", "a,b", "１２３", "ǅ ǈ Ω", "😂😂 ❤❤", "❤️", "👍 좋아", "가\U00000301나", "ⅧⒶ²", "end.\n\n\nnext?\n", "~~~그래~~~", "말…… 줄임… 표",
    "http://... 음", "http://.", "www..", "a.com/... 음", "a.com/.", "a.com/!? x", "www.a.b)) 끝", "https://x.y/z)", "https://a.b/c.](d) 봐",
    "https://a.b\x1c끝", "a.com/x\xa0y", "a.com\U00003000b.net", "x@y.z\n", "[a]]", "[[]]", "[]]", "[a][]", "x[y", "[\n]", "[기쁨\n0.5] 좋아", "[기쁨:0.5:0.9]좋아",
    "밥 먹었다 😭 😂", "밥 먹었다 😂 😭 😂", "밥 먹었다 👍👍 😂", "좋아해\n", "좋아해 \t~", "사랑해요ㅎㅋ♡❤~ ", "사랑해요.", "널 좋아해 안 좋아해",
)
# numbers the port's own round(), sum() and float() are compared on (the halves and the texts that go wrong first)
ROUND_VALUES = (0.125, 2.675, 0.5, 1.5, 2.5, -0.5, -1.5, 0.375, 0.03125, 0.09375, 0.15625, 0.00005, 0.00015, 1e-5, -1e-5,
                0.0, -0.0, 1.00005, 0.30000000000000004, 0.21, 0.126, 0.0252, 1e22, 123456.78905, 5e-324, 1.7976931348623157e308)
ROUND_DIGITS = (0, 1, 2, 4)
SUM_LISTS = ([], [0.1] * 10, [0.1, 0.2, 0.3], [1e100, 1.0, -1e100], [-0.0], [-0.0, -0.0], [1.0, 1e-16, 1e-16], [0.5],
             [1e308, -1e308, 1e-300], [3.0, 1e-17, -3.0], [0.7, 0.1, 0.1, 0.1], [1.5, 1.0, 0.6, 1.2])
FLOAT_TEXTS = ("0.5", "1", "1.", ".5", "+.5", "-0.25", "-0", "1e3", "1E-3", "1.5e+2", "1_000.5", "1_0e1_0", "0_0.7", " 0.8 ",
               "\t7\n", "0.1e-400", "007", "0x10", "abc", "", " ", "1__0", "_1", "1_", "1._5", "1_.5", "1e", "1e+", "e5", ".", "+",
               "--1", "+-1", "1 2", "0.8.1", "1,5", "½", "1d5", "1e5.5", "1e_5", "0.5f", "٫5", "1\xa0", "\x1c2\x1f")
FLOAT_REFUSED = ("inf", "-inf", "+Infinity", "nan", "NaN", "-nan", "1e999", "-1e400", "１.５", "٣", "1e١")
# numbers written with a fixed count of digits, f"{x:.2f}" (the actor seeds a sentence end's blink by such a text): the
# halves that go either way (0.125 is exactly half way, 2.675 and 1.005 lie just under it), the carries, the zeros
FIXED_VALUES = (0.125, 0.375, 2.675, 1.005, 0.005, 0.015, 0.025, 0.035, 0.045, 0.625, 0.875, 1.125, 3.375, 0.995, 9.995, 99.995,
                0.0, -0.0, 0.004, -0.004, -0.005, -0.125, 1.0, 12.3, 12.345, 12.355, 59.995, 100.0, 123456.785, 1e-7, 1e15,
                1e16, 1e22, 3.7449999999999997, 3.745, 3.7450000000000006)


def _mix(d):
    """A dict that keeps its order as [[key, value], ...]."""
    return [[k, v] for k, v in d.items()]


def _sentence_json(s):
    return {"text": s.text, "end": s.end, "emotion": _mix(s.emotion), "intensity": s.intensity, "tags": list(s.tags),
            "tagged": bool(s.tagged), "plain": bool(s.plain), "face": s.face, "act": s.act, "sure": s.sure,
            "hold": bool(s.hold), "cap": s.cap, "interjection": bool(s.interjection)}


def _parse_input(line):
    """What parse_line is given, from a chat line (its keys), as the file says it."""
    return {k: line[k] for k in ("emotion", "intensity", "beats", "hidden") if line.get(k) is not None}


def _dialogue_label(message):
    """The model's label of a stored message, as chat_classify.to_line_v2 reads it: its beats numbered from 1."""
    return {"beats": [{"n": n, **b} for n, b in enumerate(message["beats"], 1)], "hidden": message.get("hidden"),
            "reaction": message.get("reaction"), "rlv": message.get("rlv", 0)}


def _convertible(dialogue, rng=None):
    """The lines (who, text, beats, hidden, reaction) of a stored dialogue, or why it is skipped: an unknown feeling,
    cue, level, reaction, more beats than sentences, beats of a number that is not a sentence's."""
    import acting
    import chat_classify as cc
    first, lines = dialogue["messages"][0]["who"], []
    for m in dialogue["messages"]:
        sentences = acting.sentences_of(m["text"])
        if not m["beats"] or len(m["beats"]) > max(1, len(sentences)):
            return None, "more beats than sentences" if m["beats"] else "no beats"
        for b in m["beats"]:
            if b.get("feel") not in cc.FEELS:
                return None, "unknown feeling"
            if b.get("lv") not in cc.V2_LEVELS:
                return None, "unknown level"
            if b.get("cue", "none") != "none" and b["cue"] not in acting.CUE_TAGS:
                return None, "unknown cue"
        hidden = m.get("hidden") or {}
        if hidden.get("feel", "none") != "none" and (hidden["feel"] not in cc.FEELS or not 1 <= hidden.get("n", 0) <= len(m["beats"])):
            return None, "unknown hidden feeling"
        line = cc.to_line_v2({"who": "other" if m["who"] == first else "me", "text": m["text"]}, _dialogue_label(m))
        lines.append(line)
    return lines, None


def _v4_convertible(dialogue, rng=None):
    """_convertible for the newer labels (a face and an act per sentence, "hold"): each message's beats are written in
    v4 words and read back as the studio reads the model's answer (chat_classify.v4_text, v4_parse), then made the line's
    fields by to_line_v2. `rng`: every beat is given an `fp` (how sure of its face) drawn from it over [0.2, 1.0]."""
    import acting
    import chat_classify as cc
    first, lines = dialogue["messages"][0]["who"], []
    for m in dialogue["messages"]:
        count = max(1, len(acting.sentences_of(m["text"])))
        if not m["beats"] or len(m["beats"]) > count:
            return None, "more beats than sentences" if m["beats"] else "no beats"
        hidden = m.get("hidden") or {}
        label = cc.v4_parse(cc.v4_text({"beats": m["beats"], "hidden": hidden}), count)
        if label is None or len(label["beats"]) != len(m["beats"]):
            return None, "beats the studio does not read"
        if (hidden.get("feel", "none") != "none") != (label["hidden"]["feel"] != "none"):
            return None, "hidden feeling the studio does not read"
        if label["hidden"]["feel"] not in ("none", *cc.FEELS) or label["hidden"]["n"] > len(m["beats"]):
            return None, "unknown hidden feeling"
        if rng is not None:
            for b in label["beats"]:
                b["fp"] = rng.uniform(0.2, 1.0)
        lines.append(cc.to_line_v2({"who": "other" if m["who"] == first else "me", "text": m["text"]}, label))
    return lines, None


def _stored_chats(sources, prefix, convert=_convertible, unsure_every=0):
    """([{"id", "chat"}], {why: how many skipped}) of the stored dialogues of `sources` ([(folder, count)]): `count` of
    each folder's files picked with PLANNER_SEED, spread over the files (one of each file in turn). The messages'
    labels are the lines' fields (`convert`), the first speaker "other", the id the dialogue's after `prefix`.
    unsure_every: every that-many-th of the picked (the first among them) is converted again with a seeded `fp` on
    each beat (`convert(dialogue, rng)`), and says so in its chat's "note": "fp"."""
    import random
    rng = random.Random(PLANNER_SEED)
    skipped, picked = {}, []
    for folder, count in sources:
        per_file = []
        for path in sorted(folder.glob("*.jsonl")):
            ok = []
            for text in path.read_text(encoding="utf-8").splitlines():
                if not text.strip():
                    continue
                d = json.loads(text)
                lines, why = convert(d)
                if lines is None:
                    skipped[why] = skipped.get(why, 0) + 1
                else:
                    ok.append((d, lines))
            rng.shuffle(ok)
            per_file.append(ok)
        taken = 0
        while taken < count and any(per_file):
            for ok in per_file:
                if ok and taken < count:
                    picked.append(ok.pop())
                    taken += 1
    fp_rng = random.Random(PLANNER_SEED + 4)
    out = []
    for k, (d, lines) in enumerate(picked):
        chat = {"lines": lines, "at_once": False}
        if unsure_every and k % unsure_every == 0:
            chat = {"lines": convert(d, fp_rng)[0], "at_once": False, "note": "fp"}
        out.append({"id": f"{prefix}{d['id']}", "chat": chat})
    return out, skipped


def corpus_chats(count=CORPUS_SET):
    """([{"id", "chat"}] of `count` dialogues of training/data/dialogues picked with PLANNER_SEED, spread over the files
    (one of each file in turn), {why: how many skipped}): the messages' labels as the lines' fields, the first speaker
    "other"."""
    return _stored_chats([(DIALOGUES, count)], "")


def v4_chats(sizes=V4_SET):
    """([{"id": "v4-<id>", "chat"}], {why: how many skipped}) of the dialogues labelled with a face and an act per
    sentence: sizes[0] of training/data/dialogues_relabel, then sizes[1] of dialogues_lang, picked as corpus_chats
    picks. Of all the picked every third (the first, fourth...) has an `fp` on each beat and "note": "fp"."""
    return _stored_chats(list(zip((DIALOGUES_RELABEL, DIALOGUES_LANG), sizes)), "v4-", _v4_convertible, unsure_every=3)


def _rules_chats():
    """The chats that go through one rule of the actor each (the rules are listed here, not found in the data)."""
    import acting
    chats = []

    def add(name, *lines, **chat):
        chats.append({"id": f"rule-{name}", "chat": {"lines": list(lines), "at_once": False, **chat}})

    say = lambda who, text, **kw: {"who": who, "text": text, **kw}  # noqa: E731
    for tag, gesture in sorted(acting.GESTURE_TAGS.items()):
        add(f"gesture-{gesture}-{tag}", say("other", f"[{tag}] 안녕! 오랜만이야."), say("me", "응 그래. 반가워."))
    for tag in RULE_SAMPLE_TAGS:
        add(f"tag-{tag.replace(':', '-')}", say("me", f"음 [{tag}] 그렇구나."), say("other", "응, 그렇지."))
    for mark in sorted(acting.MARK_CLIPS):
        feel = next(f for f, m in acting.MARKS.items() if m == mark)
        add(f"mark-{mark}", say("other", "그런 일이 있었어.", emotion=feel, intensity=1.0), say("me", "그렇구나.", emotion=feel, intensity=0.8))
    for feel in acting.LABELS:
        add(f"emotion-{feel}", say("other", "오늘 있었던 일이야.", emotion=feel, intensity=1.0),
            say("me", "그래서 어떻게 됐어?", emotion=feel, intensity=0.5), say("other", "그냥 그랬어.", emotion=feel, intensity=0.2))
    chats.append({"id": "rule-effects", "chat": {"lines": [{k: v for k, v in m.items() if k in ("who", "text", "emotion", "intensity")}
                                                         for m in EFFECTS_CHAT["messages"]], "at_once": False}})
    add("question-yes", say("other", "밥 먹었어?"), say("me", "응 먹었어."), say("other", "뭐 먹었어?"), say("me", "김치찌개."))
    add("question-no", say("me", "숙제 다 했어?"), say("other", "아니 아직."), say("me", "빨리 해!"))
    add("laugh", say("other", "ㅋㅋㅋㅋ 진짜 웃겨"), say("me", "하하하 맞아 ㅎㅎ"), say("other", "푸하하하"))
    add("tongue", say("other", "메롱~ 약 오르지?"), say("me", "치, 메에롱!"))
    add("wink", say("other", "비밀이야. [윙크]"), say("me", "알겠어 [윙크] 말 안 할게."))
    add("emphasis", say("other", "너무 좋아. 진짜 되게 좋아!"), say("me", "완전 엄청 기뻐!"))
    add("hidden-after-fine", say("other", "괜찮아. [속마음:걱정]"), say("me", "정말 괜찮아?"), say("other", "[속마음:슬픔]괜찮다니까."))
    add("emoji-only", say("other", "😂"), say("me", "❤️❤️"), say("other", "😭😭😭"), say("me", "👍"))
    add("thanks-sorry", say("other", "고마워! 진짜 고맙다."), say("me", "아니야, 미안해 내가 늦었어."), say("other", "죄송합니다 사과할게요."))
    add("reaction", say("other", "나 시험 떨어졌어.", reaction={"emotion": "worry", "intensity": 0.7}),
        say("me", "ㅋㅋ 헐 웃겨", reaction={"emotion": "laugh", "intensity": 1.0}))
    add("rate", say("other", "천천히 말하는 중이야. 정말로."), say("me", "빠르게 대답할게!"), rate=3.0)
    # ...and the turns of the speaker's rules that no other chat takes (found by breaking each condition of the engine's
    # port in turn and seeing no plan change): a face and an act given as the acting model gives them
    model = lambda feel, level, face, act, **more: _beat(feel, level, face=face, act=act, sure=0.9, hold=False, **more)  # noqa: E731
    # a quiet face turned to ("사실"), strong, but not the line's strongest: no quiet peak
    add("quiet-not-the-peak", say("other", "오늘 회사에서 일이 좀 있었어. 사실 나 조금 속상하고 슬펐어. 그 사람 진짜 너무 화나서 참을 수가 없어!",
                                  beats=[_beat("calm", 0.45), _beat("sad", 0.7), _beat("angry", 1.0)]), say("me", "그랬구나."))
    # a quiet peak in a message shown at once and cut short: no pause before it
    add("quiet-shown-at-once", say("other", "오늘 하루 종일 아무 일도 손에 잡히지 않았어. 계속 네 생각만 났거든. 근데 나 사실 너를 정말 많이 좋아해.",
                                   beats=[_beat("calm", 0.4), _beat("calm", 0.45), _beat("love", 1.0)]), say("me", "나도."), at_once=True)
    # a sentence cut short before its second syllable (the digits take the time): its first two are said
    add("cut-before-two-syllables", say("me", "2025123123595900000000000000000000000000 진짜 너무 좋아! 그리고 오늘 저녁에는 꼭 같이 밥 먹으면서 "
                                              "천천히 이야기하자. 알았지?"), say("other", "응."), at_once=True)
    # a laugh cut off a message shown at once: the "^ ^" eyes of a laugh said, no bursts
    add("laugh-cut-short", say("other", "어제 친구들이랑 놀이공원에 가서 하루 종일 정말 신나게 놀았는데 너무너무 재미있었어 하하하. 다음에 또 가자. "
                                        "너도 같이 갈래?"), say("me", "좋아!"), at_once=True)
    add("bow-tagged", say("me", "[꾸벅] 정말 감사합니다."), say("other", "아니에요."))  # (the tag bows: no second bow of the thanks)
    add("bitter-faint", say("other", "망했다 ㅋㅋ", emotion="sad", intensity=0.3), say("me", "괜찮아?"))  # (too faint for the bitter smile)
    add("bitter-thanks", say("me", "어쨌든 덕분이야 ㅋㅋ", beats=[model("sad", 0.9, "sad", "thank")]), say("other", "응."))  # (no gesture of the thanks)
    add("bitter-tease", say("other", "놀리는 거 아니야 ㅋㅋ", beats=[model("sad", 0.9, "sad", "tease")]), say("me", "알아."))  # (no wink)
    add("emphasis-neutral", say("me", "진짜 그래.", emotion="neutral", intensity=0.8), say("other", "응."))  # (no face to peak)
    add("emphasis-tongue", say("other", "진짜 메롱!"), say("me", "뭐야."))  # (the tongue is out: nothing else moves)
    # one gesture a line: the greeting waves, the congratulation some seconds later does not celebrate
    add("one-gesture-a-line", say("me", "안녕! 요즘 어떻게 지냈는지 정말 궁금했는데 이렇게 다시 만나게 돼서 반갑다. 아 맞다, 생일 축하해!"), say("other", "고마워!"))
    add("emoji-faces", say("other", "😄"), say("me", "🙏"), say("other", "😊"), say("me", "😊"))  # (a bob, a bow, a face held on)
    add("ends-covered", say("other", "응."), say("me", "[비틀] 어지러워."))  # (the plan lasts till the spirals are off the eyes)
    add("tags-only", say("me", "[태그만] 고마워!"), say("other", "[태그만] 진짜 너무 화나!"))  # (no motion whole, no gesture of the feeling)
    # ...and of the listener's: sad news heard, then a calm "괜찮아": the sadness shows through once (not on the second)
    add("masked-fine", say("other", "나 오늘 너무 슬퍼."), say("me", "괜찮아. 정말 괜찮아."), say("other", "무서워서 잠이 안 와."),
        say("me", "괜찮아, 내가 있잖아."))
    # how a line is taken: a mix as it is given (its weights not made to add up to 1), a level left out, and a line of
    # emoji alone, which is heard but not taken any way
    add("reaction-mix", say("other", "나 다음 달에 이사 가.", reaction={"emotion": {"worry": 2, "sad": 1}, "intensity": 0.7}),
        say("me", "정말? 어디로 가는데.", reaction={"emotion": "joy"}), say("other", "😂", reaction={"emotion": "laugh", "intensity": 1.0}),
        say("me", "뭐야."))
    # (a reaction with nothing in it is none: `if reaction`)
    add("reaction-empty", say("other", "나 내일 시험 봐.", reaction={}), say("me", "잘 볼 거야!", reaction={}), say("other", "고마워!"))
    # (a one dot leader typed, U+2024: the sentence is said with a "." there, which its line's text does not have)
    add("typed-one-dot-leader", say("other", "3\U000020245 정도야. 그렇지?"), say("me", "응."))
    # waiting (a line {"wait"}): both avatars do their idle presets now and then and blink more often; a short wait has
    # no room for one. (Every avatar waits whoever the line names: the engine reads a line's "who" always)
    wait = lambda s, who="me": {"who": who, "wait": s}  # noqa: E731
    add("wait", say("other", "잠깐만 기다려 줘."), wait(40), say("me", "다 됐어?"), wait(2, "other"), say("other", "응!"), wait(75))
    # directions (a line {"direct"}): every preset, then what a direction's feeling does (its gesture, mark and effects,
    # or the parts named instead), the eyes' orders and the head's moves
    direct = lambda who, d: {"who": who, "direct": d}  # noqa: E731
    for preset in acting.DIRECT_PRESETS:
        add(f"direct-{preset['id']}", say("other", "안녕!"), direct("me", preset["direct"]), say("me", "응, 안녕."),
            direct("other", preset["direct"]))
    add("direct-feel", direct("me", {"feel": {"name": "joy", "level": 0.9}}), say("other", "좋아 보이네."),
        direct("other", {"feel": {"name": "joy", "level": 1}, "gaze": {"to": ["other"]}}),
        direct("me", {"feel": {"name": "love"}, "hold": 3}), direct("me", {"feel": {"name": "fear", "level": 0.6}}))
    add("direct-parts", direct("me", {"feel": {"name": "sad", "level": 1.0}, "parts": {"gesture": "none", "mark": "none", "effects": []}}),
        direct("other", {"feel": {"name": "calm", "level": 0.3}, "parts": {"gesture": "wave", "mark": "heartbeat", "effects": ["heart_eyes", "welling"]}}),
        say("me", "뭐야."), direct("me", {"feel": {"name": "dizzy", "level": 1.0}, "hold": 0.5}))
    add("direct-gaze", direct("me", {"gaze": {"to": ["up", [0.4, -0.2], "other", "other", "down_left"], "each": 0.6, "natural": False}}),
        direct("other", {"gaze": {"to": ["left", "right", "up"], "order": "random", "repeat": True, "each": 0.4}, "hold": 4}),
        direct("me", {"gaze": {"to": ["front"]}, "head": ["tilt_left", "tilt_right", "shake", "bow", "nod", "tilt"]}),
        say("other", "어디 봐?"), direct("me", {"gaze": {"to": [[-1, 1]], "each": 60}, "hold": "until released"}))
    return chats


def _edge_chats():
    say = lambda who, text: {"who": who, "text": text}  # noqa: E731
    return [{"id": f"edge-{name}", "chat": {"lines": lines, "at_once": False}} for name, lines in (
        ("one-line", [say("me", "안녕!")]),
        ("one-line-other", [say("other", "안녕!")]),
        ("same-speaker", [say("me", "안녕!"), say("me", "있잖아."), say("me", "나 할 말 있어."), say("other", "응?")]),
        ("long-message", [say("other", "그래서 말이야. " * 60), say("me", "응응."), say("me", "헐 길다 " * 80 + "!")]),
        ("empty-message", [say("me", "안녕!"), say("other", ""), say("me", "   "), say("other", "[웃음]"), say("me", "응?")]),
        ("emoji-only", [say("me", "😀"), say("other", "😂😂"), say("me", "🥺")]),
        ("tags-only", [say("other", "[윙크]"), say("me", "[기쁨:0.8]"), say("other", "[손흔들기]")]),
        ("symbols", [say("other", "..."), say("me", "???"), say("other", "!!!"), say("me", "~~~")]),
        ("mixed-languages", [say("other", "Hello! How are you?"), say("me", "こんにちは。元気です。"), say("other", "I'm 괜찮아 3.5 😀")]),
        ("no-lines", []),
        ("empty-line", [say("me", "")]))]


def judged_chats():
    """Chats judged as the corpus' labels are not, for lines.json alone (no plans are made of them: the sets the plans
    are compared on stay as they are): the acting model's face, act and sureness on every sentence (the strongest of a
    message shown at once is the one it is surest of), a feeling held in, a sentence without a beat, mixes of feelings."""
    import acting

    def said(feel, level, sure, cue="none", hold=False):  # (a beat as chat_classify.to_line_v2 writes the model's v4 words)
        face, act = acting.SPLIT[feel]
        return _beat(feel, level, cue, face=face, act=act, sure=sure, hold=hold)
    long_line = "오늘 진짜 힘들었어. 근데 네 생각 하니까 다행이다 싶었어. 고마워, 정말로. 나 사실 너 많이 좋아해."
    answer = "어… 진짜? 나도 사실 그래. 근데 조금 놀랐어. 우리 천천히 얘기해 보자."
    lines = lambda *beats: [  # noqa: E731
        {"who": "other", "text": long_line, "beats": list(beats[:4])},
        {"who": "me", "text": answer, "emotion": {"shy": 2, "joy": 1}, "intensity": 0.8},
        {"who": "other", "text": "응. 됐어, 괜찮아. 그냥 해 본 말이야. 신경 쓰지 마. 정말이야.", "beats": list(beats[4:])},
        {"who": "me", "text": "알았어. 그래도 고마워. 내일 또 얘기하자. 잘 자."}]
    sure = (said("sad", 0.7, 0.6), said("relief", 0.7, 0.9), said("thanks", 0.7, 0.95, "chest"), said("love", 0.7, 0.5, hold=True),
            said("calm", 0.4, 0.9, "nod"), said("sulky", 0.7, 0.8, "look_away", hold=True), None, said("sulky", 1.0, None), said("firm", 1.0, 0.7))
    # (two as strong as each other, both saying their feeling in a word: the earlier one, surer, is the strongest)
    even = (said("sad", 0.7, 0.7), said("relief", 1.0, 0.9), said("thanks", 1.0, 0.5), said("love", 0.7, None),
            said("calm", 0.45, None), None, said("resigned", 0.7, 0.3, hold=True), {}, said("sorry", 0.4, 0.99))
    return [{"lines": lines(*beats), "at_once": once} for beats in (sure, even) for once in (True, False)]


SOLO_OF = 150  # (of the corpus and of the v4 set each: every second chat in the set's order, this many at most)
SPAN_SETS = ("samples", "rules", "edges")  # (the sets whose lines' times as heard are written alone: spans.json)


def _solo(entry):
    """A chat with every line said by "me" (id "solo-<its id>"): the lines' text and what they are judged by (emotion,
    intensity, beats, hidden; not the reaction, which is the listener's), the chat's at_once and rate."""
    chat = entry["chat"]
    lines = [{**{k: v for k, v in l.items() if k in ("text", "emotion", "intensity", "beats", "hidden", "wait", "direct")}, "who": "me"}
             for l in chat["lines"]]
    return {"id": f"solo-{entry['id']}", "chat": {"lines": lines, **{k: chat[k] for k in ("at_once", "rate") if k in chat}}}


def planner_chat_sets(corpus=CORPUS_SET, v4=V4_SET):
    """{set: [{"id", "chat"}]} of the chats the planner is compared on (no plans made): samples (the 16 sample chats x
    shown at once or as said, 32), rules, corpus (`corpus` stored dialogues), v4 (`v4` = (relabel, lang) stored
    dialogues of the newer labels; every third has "note": "fp"), edges and solo (every line said by "me": the samples,
    32, then every chat of rules and edges, then every second chat of corpus and of v4, SOLO_OF of each at most). A chat
    is {"lines": [{who, text, emotion?, intensity?, beats?, hidden?, reaction?}], "at_once": bool, "rate"?, "note"?}."""
    samples, solo = [], []
    for sample in json.loads(CHAT_SAMPLES.read_text(encoding="utf-8"))["samples"]:
        lines = [{k: v for k, v in m.items() if k in ("who", "text", "emotion", "intensity")} for m in sample["messages"]]
        for once in (False, True):
            tag = "once" if once else "said"
            samples.append({"id": f"sample-{sample['id']}-{tag}", "chat": {"lines": lines, "at_once": once}})
            solo.append({"id": f"solo-{sample['id']}-{tag}",
                         "chat": {"lines": [{**l, "who": "me"} for l in lines], "at_once": once}})
    sets = {"samples": samples, "rules": _rules_chats(), "corpus": corpus_chats(corpus)[0], "v4": v4_chats(v4)[0],
            "edges": _edge_chats()}
    for name in ("rules", "edges"):
        solo += [_solo(c) for c in sets[name]]
    for name in ("corpus", "v4"):
        solo += [_solo(c) for c in sets[name][::2][:SOLO_OF]]
    sets["solo"] = solo
    ids = [c["id"] for chats in sets.values() for c in chats]
    assert len(ids) == len(set(ids)), "chat ids repeat"
    return sets


def plan_chat(chat, solo=False):
    """{"me": plan, "other": plan} of a chat as acting.chat_motions plans it (both avatars, the shorter planned again to
    the longer's length with "until"), without building motions; a solo chat: {"me": plan} of perform(chat_script)."""
    import acting
    if solo:
        return {"me": performance_json(acting.perform(acting.chat_script(chat, "me")))}
    perfs = {who: acting.perform(acting.chat_script(chat, who)) for who in acting.CHAT_SIDES}
    until = max(p.duration for p in perfs.values())
    return {who: performance_json(p if p.duration == until else acting.perform({**acting.chat_script(chat, who), "until": until}))
            for who, p in perfs.items()}


def span_cases(chats):
    """spans.json: every time the actor times a line as its speaker says it (acting.speak_span), while both avatars'
    plans of the chats ([{"id", "chat"}]) are made: [{"chat": id, "me": the avatar listening, "line": the line's number
    (its index in the chat's lines), "t": s it is timed from, "rate", "span": {"t0", "t1", "ends", "chars"} or None (a
    line that says nothing)}], in the order the actor asks."""
    import acting
    out, real, now = [], acting.speak_span, {}

    def recorded(line, t, line_no, rate=None):
        span = real(line, t, line_no, rate)
        out.append({"chat": now["id"], "me": now["me"], "line": line_no, "t": t, "rate": rate,
                    "span": None if span is None else {k: span[k] for k in ("t0", "t1", "ends", "chars")}})
        return span
    acting.speak_span = recorded  # (perform looks it up in its module each time)
    try:
        for c in chats:
            for who in acting.CHAT_SIDES:
                now.update(id=c["id"], me=who)
                acting.perform(acting.chat_script(c["chat"], who))
    finally:
        acting.speak_span = real
    return out


def random_cases():
    """random.json: [{"seed" | "text" + "seed" (sha1 of the text), "random": [200 random()], "choice": [200
    choice((-1, 1))], "uniform": [[a, b, uniform(a, b)] x 200], "mixed": [300 draws one after another: ["random", v],
    ["choice", v] or ["uniform", a, b, v]]}], each list from a new random.Random(seed)."""
    import random

    def case(seed):
        r = random.Random(seed)
        out = {"random": [r.random() for _ in range(200)]}
        r = random.Random(seed)
        out["choice"] = [r.choice((-1, 1)) for _ in range(200)]
        r = random.Random(seed)
        out["uniform"] = [[a, b, r.uniform(a, b)] for a, b in (RANDOM_RANGES[i % len(RANDOM_RANGES)] for i in range(200))]
        r, mixed = random.Random(seed), []
        for i in range(300):
            kind = i % 3
            if kind == 0:
                mixed.append(["random", r.random()])
            elif kind == 1:
                mixed.append(["choice", r.choice((-1, 1))])
            else:
                a, b = RANDOM_RANGES[(i // 3) % len(RANDOM_RANGES)]
                mixed.append(["uniform", a, b, r.uniform(a, b)])
        return {**out, "mixed": mixed}
    cases = [{"seed": s, **case(s)} for s in RANDOM_SEEDS]
    for text in RANDOM_TEXTS:
        seed = int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)
        cases.append({"text": text, "seed": seed, **case(seed)})
    return cases


def sentence_cases(chats):
    """sentences.json: [{"text", "emotion"?, "intensity"?, "beats"?, "hidden"?, "sentences": [{text, end, emotion: [[name,
    weight]], intensity, tags, tagged, plain, face, act, sure, hold, cap}]}]: acting.parse_line of every line of the
    chats (with the judgement it carries, and bare) and of the boundary texts. The inputs are as given to parse_line."""
    import acting
    seen, out = set(), []

    def add(text, given):
        key = json.dumps([text, given], sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            out.append({"text": text, **given, "sentences": [_sentence_json(s) for s in acting.parse_line(text, **given)]})
    for text in (*BOUNDARY_TEXTS, *INTERJECTION_TEXTS):
        add(text, {})
    for text, given in JUDGED_TEXTS:
        add(text, given)
    for text in PATTERN_TEXTS:
        if _parse_error(text) is None:  # (a text parse_line raises on is in texts.json, with its error's name)
            add(text, {})
    for chat in chats:
        for line in chat["lines"]:
            add(line.get("text", ""), {})
            if _parse_input(line):
                add(line.get("text", ""), _parse_input(line))
    return out


def _parse_error(text):
    """The name of the error acting.parse_line raises on a text ("ValueError": a tag without a name or with a level
    that is no number; "IndexError": such a tag after the last words), or None."""
    import acting
    try:
        acting.parse_line(text)
    except (ValueError, IndexError) as e:
        return type(e).__name__
    return None


def text_cases(chats):
    """texts.json: what each of the actor's text rules answers, one by one, for the boundary texts, PATTERN_TEXTS and
    every line of the chats: [{"text", "split": TAG.split, "shield": shield, "unshield": unshield of that, "links" and
    "laughs": [[start, end]] of LINK and LAUGH_RUN, "love": LOVE_END found, "says": the KEYWORD_GUARDS words it says,
    "first": first_word, "syllables": syllable_chars, "plain", "classify": [mix pairs, intensity], "points": [[feeling,
    point_of]] where there is one, "emoji": emoji_feeling or null, "interjection": interjection_feeling or null,
    "interjectionKeys": interjection_keys, "gestures": rule_gestures, "raises": the error parse_line raises on it or
    null}]."""
    import acting
    texts = list(dict.fromkeys([*BOUNDARY_TEXTS, *PATTERN_TEXTS, *INTERJECTION_TEXTS, *(t for t, _ in JUDGED_TEXTS),
                                *(line.get("text", "") for chat in chats for line in chat["lines"])]))
    out = []
    for text in texts:
        raises = _parse_error(text)
        points = [[feel, acting.point_of(text, feel)] for feel in acting.KEYWORDS]
        out.append({"text": text, "split": acting.TAG.split(text), "shield": acting.shield(text),
                    "unshield": acting.unshield(acting.shield(text)),
                    "links": [list(m.span()) for m in acting.LINK.finditer(text)],
                    "laughs": [list(m.span()) for m in acting.LAUGH_RUN.finditer(text)],
                    "love": bool(acting.LOVE_END.search(text)), "says": [w for w in acting.KEYWORD_GUARDS if acting.says(w, text)],
                    "first": acting.first_word(text), "syllables": acting.syllable_chars(text), "plain": acting.plain(text),
                    "classify": [_mix(acting.classify(text)[0]), acting.classify(text)[1]],
                    "points": [p for p in points if p[1] is not None],
                    "emoji": list(acting.emoji_feeling(text)) if acting.emoji_feeling(text) else None,
                    "interjection": list(acting.interjection_feeling(text)) if acting.interjection_feeling(text) else None,
                    "interjectionKeys": acting.interjection_keys(text),
                    "gestures": None if raises else acting.rule_gestures(text), "raises": raises})
    return out


def recipe_cases():
    """recipes.json: [{"face", "act", "recipe": acting.recipe, "matched": acting.matched}] of every face with every act
    ("none" and an act the recipes do not have among them)."""
    import acting
    acts = ["none", *acting.RECIPES["acts"], "no_such_act"]
    return [{"face": face, "act": act, "recipe": acting.recipe(face, act), "matched": acting.matched(face, act)}
            for face in acting.RECIPES["faces"] for act in acts]


def feeling_cases():
    """feelings.json: [{"mix": [[emotion, weight]], "intensity", "under": [mix pairs, intensity] or null, "ladder" and
    "blend": pairs, "behavior": the Behavior's fields}] of acting.ladder, blend and behavior: every emotion alone from
    faint to full, and mixes of two or three (some over a mood) picked with PLANNER_SEED."""
    import dataclasses
    import random
    import acting
    rng = random.Random(PLANNER_SEED)
    names = list(acting.LABELS)
    cases = [({name: 1.0}, level, None) for name in names for level in (0.0, 0.2, 0.35, 0.5, 0.65, 0.8, 1.0)]

    def mix():
        picked = rng.sample(names, rng.choice((1, 2, 2, 3)))
        return acting.as_mix({name: rng.choice((0.3, 0.5, 1.0, rng.random() + 0.05)) for name in picked})
    for _ in range(300):
        under = (mix(), rng.choice((0.3, 0.45, 0.55))) if rng.random() < 0.6 else None
        cases.append((mix(), rng.choice((0.2, 0.4, 0.45, 0.7, 1.0, rng.random())), under))
    return [{"mix": _mix(m), "intensity": level, "under": [_mix(under[0]), under[1]] if under else None,
             "ladder": _mix(acting.ladder(m, level)), "blend": _mix(acting.blend(m, level)),
             "behavior": dataclasses.asdict(acting.behavior(m, level, under))} for m, level, under in cases]


def charclass_cases():
    """charclasses.json: how Python's str and re class every code point (but the surrogates: no Rust char is one), for
    the port of the text rules to be compared on. {"unicode": the Unicode version of this Python, "isspace" (what
    str.strip and str.split cut at), "isalpha", "re_space" (a regex's \\s), "re_word" (\\w), "re_digit" (\\d): [[first,
    last], ...] of the code points that are, "isdigit" (str.isdigit(): also the superscripts and circled digits),
    "lower": [[code point, its str.lower()], ...] where that is not itself, "decimal": [[code point, int(it)], ...] of
    every character int() reads (the decimal digits of all scripts)}."""
    import re
    import unicodedata
    chars = "".join(chr(c) for c in range(0x110000) if not 0xD800 <= c <= 0xDFFF)

    def runs(found):
        out = []
        for c in map(ord, found):
            if out and out[-1][1] + 1 == c:
                out[-1][1] = c
            else:
                out.append([c, c])
        return out
    return {"unicode": unicodedata.unidata_version,
            "isspace": runs(c for c in chars if c.isspace()), "isalpha": runs(c for c in chars if c.isalpha()),
            "re_space": runs(re.findall(r"\s", chars)), "re_word": runs(re.findall(r"\w", chars)),
            "re_digit": runs(re.findall(r"\d", chars)), "lower": [[ord(c), c.lower()] for c in chars if c.lower() != c],
            "isdigit": runs(c for c in chars if c.isdigit()), "decimal": [[ord(c), int(c)] for c in chars if c.isdecimal()]}


ROUND6_VALUES = (5e-7, 1.5e-6, 2.5e-6, 0.1234565, 1.0000005, 2.0000015, 3.4999995, 7.0000025, 12.3456785, 0.25, 1.0000004, 1.0000006,
                 0.0, -0.0, -5e-7, -1.5e-6, -1e-9, 1e-9, 3599.9999995, 3999.9999995, 4000.0000005, 7200.0000005, 8589934592.5, 1e10, 1e15,
                 1e16, 1e22, 1e100, 1e300, -1e300, 123456789.1234565, 0.9999995, 0.4999995, 0.0000015)


def number_cases():
    """numbers.json: {"round": [[x, digits, round(x, digits)]], "sum": [[[x, ...], sum of them]], "float": [[text,
    float(text) or null where it raises]], "floatRefused": [texts Python reads that the engine refuses on purpose: not
    finite, or digits that are not ASCII], "fixed": [[x, digits, f"{x:.{digits}f}"]], "round6": [[x, round(x, 6)]]}:
    Python's own answers (a sum of floats is compensated since 3.12)."""
    import random
    rng = random.Random(PLANNER_SEED)
    values = list(ROUND_VALUES) + [rng.uniform(-2.0, 2.0) for _ in range(150)]
    values += [0.6 * rng.choice((0.5, 1.0)) * rng.random() * rng.choice((0.4, 0.7, 1.0)) for _ in range(150)]  # (moods)
    values += [rng.randrange(-40000, 40000) / 32 / 1000 for _ in range(100)]  # (some of them halves at four digits)
    lists = [list(xs) for xs in SUM_LISTS]
    for _ in range(200):
        lists.append([rng.uniform(-1.0, 1.0) * 10 ** rng.randrange(-3, 4) for _ in range(rng.randrange(1, 9))])

    def read(text):
        try:
            return float(text)
        except ValueError:
            return None
    # (drawn after everything above, so the cases above stay as they were: times of sentence ends, some on a half)
    fixed = list(FIXED_VALUES) + [rng.uniform(0.0, 120.0) for _ in range(200)]
    fixed += [rng.randrange(0, 80000) / 8 / 100 for _ in range(100)]
    # a curve's key times, rounded to a millionth (acting._monotone): the halves of a millionth, which go by the exact
    # binary value, times around them, times of any size
    sixths = list(ROUND6_VALUES) + [rng.randrange(0, 4000 * 2_000_000) / 2_000_000 for _ in range(300)]
    sixths += [rng.uniform(-10.0, 4000.0) for _ in range(200)] + [rng.uniform(-1.0, 1.0) * 10 ** rng.randrange(-9, 16) for _ in range(100)]
    return {"round": [[x, n, round(x, n)] for x in values for n in ROUND_DIGITS], "sum": [[xs, sum(xs)] for xs in lists],
            "float": [[text, read(text)] for text in FLOAT_TEXTS], "floatRefused": list(FLOAT_REFUSED),
            "fixed": [[x, n, f"{x:.{n}f}"] for x in fixed for n in (2, 0, 3)],
            "round6": [[x, round(x, 6)] for x in sixths]}


def mouth_cases(sentence_entries):
    """mouths.json: [{"text", "t0", "rate", "syllables": [[t0, t1, mouth pose, lips shut at start, lips shut at end]],
    "stop", "beats": [[start, end, peak time, mouth pose, lips shut at start, at end]]}]: acting.syllable_mouths(text, t0,
    rate) and acting.mouth_beats of it; a mouth pose is [[channel, value], ...]. The texts are spoken sentences of the
    chats (laughs, English, numbers among them), each at SYLLABLE and two other rates."""
    import acting
    import random
    pool = sorted({s["text"] for e in sentence_entries for s in e["sentences"] if s["text"]})
    must = [t for t in pool if any(w in t for w in ("ㅋㅋ", "하하", "ㅎㅎ", "푸하")) or t.isascii() or any(c.isdigit() for c in t)]
    rest = [t for t in pool if t not in set(must)]
    random.Random(PLANNER_SEED).shuffle(rest)
    texts = (must[:MOUTH_TEXTS // 3] + rest)[:MOUTH_TEXTS]
    out = []
    for k, text in enumerate(texts):
        for j, rate in enumerate(MOUTH_RATES):
            rate = acting.SYLLABLE if rate is None else rate
            t0 = MOUTH_STARTS[(k + j) % len(MOUTH_STARTS)]
            sylls, stop = acting.syllable_mouths(text, t0, rate)
            out.append({"text": text, "t0": t0, "rate": rate,
                        "syllables": [[a, b, _mix(pose), ss, se] for a, b, pose, ss, se in sylls], "stop": stop,
                        "beats": [[a, b, peak, _mix(pose), ss, se] for a, b, peak, pose, ss, se in acting.mouth_beats(sylls)]})
    return out


def line_cases(chat):
    """One lines.json entry: {"lines": the chat's lines, "atOnce": the chat's flag, "syllable": the pace (seconds a
    syllable), "moods": per line [{"mood": [[feeling, level]], "moods": [[who, [[feeling, level]]]], "asked"}] of
    acting.with_moods(lines, who_of), "budget": per line {"in": the sentences after the mood is worn (and, if the chat is
    shown at once, after at_once), "passing": [[sentence index, [mix pairs, intensity]]] of acting.budget, "out": the
    sentences it changed}, "at_once": per line {"in": the sentences after the mood, "unders": [[mix pairs, intensity] |
    null], "out": the sentences kept, "outUnders"} of acting.at_once (made whatever the flag)}. The sentences are
    as in sentences.json (with "cap")."""
    import acting
    syllable = 1 / chat["rate"] if chat.get("rate") else acting.SYLLABLE
    lines = chat["lines"]
    with_mood = acting.with_moods(lines, lambda l: l.get("who"))
    entry = {"lines": lines, "atOnce": bool(chat.get("at_once")), "syllable": syllable, "moods": [], "budget": [], "at_once": []}
    unders_json = lambda us: [None if u is None else [_mix(u[0]), u[1]] for u in us]  # noqa: E731
    for line in with_mood:
        entry["moods"].append({"mood": _mix(line["mood"]), "moods": [[w, _mix(m)] for w, m in line["moods"].items()],
                               "asked": line["asked"]})
        sentences = acting.parse_line(line.get("text", ""), line.get("emotion"), line.get("intensity"), line.get("beats"))
        felt, unders = dict(line.get("mood") or {}), []
        for s in sentences:  # (as perform wears the mood)
            worn = acting.mood_worn(felt)
            if s.plain and worn:
                s.emotion, s.intensity = worn
            unders.append(None if s.plain else worn)
            felt = acting.felt_step(felt, s)
        before = [_sentence_json(s) for s in sentences]
        kept, kept_unders = acting.at_once(copy.deepcopy(sentences), list(unders), syllable)
        entry["at_once"].append({"in": before, "unders": unders_json(unders), "out": [_sentence_json(s) for s in kept],
                                 "outUnders": unders_json(kept_unders)})
        fed = kept if entry["atOnce"] else sentences
        fed = copy.deepcopy(fed)
        budget_in = [_sentence_json(s) for s in fed]
        passing = acting.budget(fed, syllable)
        entry["budget"].append({"in": budget_in, "passing": [[k, [_mix(mix), level]] for k, (mix, level) in passing.items()],
                                "out": [_sentence_json(s) for s in fed]})
    return entry


def planner_fixtures(out, corpus=CORPUS_SET, v4=V4_SET):
    """The references of the Rust planner, written to out/planner: random.json, charclasses.json, numbers.json,
    texts.json, recipes.json, feelings.json, sentences.json, mouths.json, lines.json (the shapes are in random_cases,
    charclass_cases, number_cases, text_cases, recipe_cases, feeling_cases, sentence_cases, mouth_cases, line_cases),
    chat_samples.json (the sample
    chats' lines for the example apps), chats/<id>.json ({"chat", "plans": {"me", "other"}}, a solo chat's only
    "me") with chats/index.json ({set: [id]}) and spans.json (span_cases of the SPAN_SETS' chats). Returns {why: how many} of the dialogues left out of the corpus and the
    v4 set (a reason of both: the sum)."""
    import time
    out = Path(out) / "planner"
    start = time.time()
    sets = planner_chat_sets(corpus, v4)
    skipped = dict(corpus_chats(corpus)[1])
    for why, n in v4_chats(v4)[1].items():
        skipped[why] = skipped.get(why, 0) + n
    chats = [c["chat"] for group in sets.values() for c in group]
    _write(out / "random.json", random_cases())
    _write(out / "charclasses.json", charclass_cases())
    _write(out / "numbers.json", number_cases())
    _write(out / "texts.json", text_cases(chats))
    _write(out / "recipes.json", recipe_cases())
    _write(out / "feelings.json", feeling_cases())
    sentences = sentence_cases(chats)
    _write(out / "sentences.json", sentences)
    _write(out / "mouths.json", mouth_cases(sentences))
    _write(out / "lines.json", [line_cases(c) for c in [*chats, *judged_chats()]])
    samples = json.loads(CHAT_SAMPLES.read_text(encoding="utf-8"))["samples"]
    _write(out / "chat_samples.json", [{"id": s["id"], "title": s.get("title") or s["id"],
                                        "lines": [{"who": m["who"], "text": m["text"]} for m in s["messages"]]} for s in samples])
    for name, group in sets.items():
        for c in group:
            _write(out / "chats" / f"{c['id']}.json", {"chat": c["chat"], "plans": plan_chat(c["chat"], solo=name == "solo")})
    _write(out / "chats" / "index.json", {name: [c["id"] for c in group] for name, group in sets.items()})
    _write(out / "spans.json", span_cases([c for name in SPAN_SETS for c in sets[name]]))
    print(f"planner: {sum(len(g) for g in sets.values())} chats, {len(sentences)} sentence cases, "
          f"{sum(skipped.values())} dialogues skipped {skipped}, {time.time() - start:.0f}s")
    return skipped


# ---------------------------------------------------------------- the judge (pipeline/chat_classify.py, formats v4, v6)
# What the engine asks the acting model (the request of a message) and how it reads the answer (the label and the line
# made of it), and, end to end, chats judged answer by answer and planned. Written to out/judge: requests.json,
# answers.json, chats.json (the shapes are in request_cases, answer_cases, judged_chat_cases). Each case says its "format":
# v4 (the v5 model) or v6 (the Gemma models: a gesture after the level, taken as chat_classify.kept_cue says).
JUDGE_SEED = PLANNER_SEED + 5
JUDGE_REQUESTS, JUDGE_ANSWERS, JUDGE_MALFORMED, JUDGE_CHATS = 400, 600, 60, 20
# the sureness a face is given in the answers that put it close to the sureness it is worn as said from
# (chat_classify.face_min_p; p before it is rounded to 3 places: at 0.5, 0.4985 and 0.4995 were read as 0.498/0.499 and
# 0.5, 0.5005 and 0.5015 as 0.5 and 0.501/0.502): every other one a face with a threshold of its own (FACE_MIN_P_FOR)
EDGE_OFFSETS = (0.0, -0.0005, 0.0005, -0.0015, 0.0015, -0.0006, 0.0004, -0.00049, 0.00049, -0.0001, 0.0001, -0.0014,
                0.0014, 0.0, -0.00003, 0.00003, 0.0, -0.0001)
EMOJI_MESSAGES = (  # (a face the model is unsure of is the emoji's: acting.emoji_feeling; text, beats)
    ("고마워 😭", [("sad", "thank", 2)]), ("ㅋㅋㅋ 웃겨 😂", [("joy", "laugh", 2)]), ("진짜? 😡 너무하네", [("angry", "none", 2), ("angry", "none", 2)]),
    ("좋아 👍", [("calm", "none", 1)]), ("오늘 합격했어! 🥳🥳🥳", [("joy", "none", 3)]),
    ("배고파. 😋 뭐 먹지?", [("calm", "none", 1), ("calm", "ask", 1)]), ("미안해 😢. 내가 잘못했어.", [("sad", "apologize", 2), ("sad", "none", 1)]),
    ("우와 😍😍", [("love", "none", 2)]), ("그래 🙂", [("calm", "none", 1)]), ("헉 😱 이게 뭐야", [("fear", "none", 2)]),
    ("😂😂 진짜 웃기다", [("joy", "laugh", 2)]), ("잘 자 😊. 내일 봐 😊.", [("joy", "none", 1), ("joy", "none", 1)]))


def _judge_messages(rng):
    """[{"text", "beats", "hidden"}] of the stored messages of dialogues_relabel and dialogues_lang the studio would read
    back as they are labelled (as _v4_convertible has it), with the dialogue's id and number: files in order."""
    import acting
    import chat_classify as cc
    out = []
    for folder in (DIALOGUES_RELABEL, DIALOGUES_LANG):
        for path in sorted(folder.glob("*.jsonl")):
            for text in path.read_text(encoding="utf-8").splitlines():
                if not text.strip():
                    continue
                d = json.loads(text)
                for n, m in enumerate(d["messages"]):
                    count = min(len(acting.sentences_of(m["text"])), cc.MAX_BEATS)
                    hidden = m.get("hidden") or {}
                    got = cc.v4_parse(cc.v4_text({"beats": m["beats"], "hidden": hidden}), count) if m["beats"] and count else None
                    if got and len(got["beats"]) == len(m["beats"]):
                        out.append({"text": m["text"], "beats": m["beats"], "hidden": hidden, "count": count})
    return out


def _answer_spans(answer):
    """[(a, b)] of the characters of each beat line's face and act (what v4_probs multiplies), in the answer's order."""
    import chat_classify as cc
    spans, at = [], 0
    for line in answer.split("\n"):
        parts = line.split(",")
        if parts[0] in cc.FACES and len(parts) >= 2:
            level = next((i for i, x in enumerate(parts) if x.isdigit()), len(parts) - 1)
            spans.append((at, at + len(",".join(parts[:level]))))
        at += len(line) + 1
    return spans


def _unsure(rng):
    """A probability between 0.3 and 0.7 (evenly in its logarithm: a token's logprob between log(0.3) and log(0.7)):
    both sides of FACE_MIN_P (FACE_MIN_P_FOR's sides: the edge answers)."""
    import math
    return math.exp(rng.uniform(math.log(0.3), math.log(0.7)))


def _answer_tokens(answer, rng, targets=None):
    """[[piece, logprob]] of an answer as a server would write it: pieces of 1 to 4 characters (a line break alone or
    joined to what is around it), nearly all with a logprob near -0.01. targets: {beat line: (p, exact)}: the line's
    face and act get the probability p: one piece of it log(p) (the others the usual, or 0.0 when `exact`)."""
    import math
    pieces, at = [], 0
    while at < len(answer):
        size = 1 if answer[at] == "\n" and rng.random() < 0.5 else rng.randint(1, 4)
        pieces.append((at, min(len(answer), at + size)))
        at += size
    logprobs = [-rng.uniform(0.002, 0.02) for _ in pieces]
    for k, (a, b) in enumerate(_answer_spans(answer)):
        if k not in (targets or {}):
            continue
        p, exact = targets[k]
        inside = [i for i, (s, e) in enumerate(pieces) if s < b and e > a]
        if exact:
            for i in inside:
                logprobs[i] = 0.0
        logprobs[rng.choice(inside)] = math.log(p)
    return [[answer[s:e], lp] for (s, e), lp in zip(pieces, logprobs)]


def _read_answer(who, text, count, answer, tokens, kind, fmt="v4"):
    """One case of answers.json: what ask_v4 (ask_v6) does with the server's answer (v4_parse, v6_parse; v4_probs, the
    "fp" of v6_probs, of the tokens: [[piece, logprob]] or None; each beat's fp = round(p, 3) when the probabilities are
    not fewer than the beats), the label that makes ({**got, "source": "model", "format": fmt}, or {"source": "rule"}
    when nothing is read) and the line to_line makes of it. What raises (v4_parse reads int("²")) is written "error"
    with the exception's class."""
    import chat_classify as cc
    case = {"kind": kind, "format": fmt, "text": text, "count": count, "answer": answer, "tokens": tokens, "probs": None}
    try:
        got = (cc.v6_parse if fmt == "v6" else cc.v4_parse)(answer, count)
        if got:
            pieces = None if tokens is None else [{"token": p, "logprob": lp} for p, lp in tokens]
            case["probs"] = [p["fp"] for p in cc.v6_probs(pieces)] if fmt == "v6" else cc.v4_probs(pieces)
            if len(case["probs"]) >= len(got["beats"]):
                got["beats"] = [{**b, "fp": round(p, 3)} for b, p in zip(got["beats"], case["probs"])]
        case["label"] = {**got, "source": "model", "format": fmt} if got else {"source": "rule"}
        case["line"] = cc.to_line(who, text, case["label"])
    except Exception as e:  # noqa: BLE001 (what the Rust port returns an error for)
        case.update(label="error", line="error", error=type(e).__name__)
    return case


def _judge_request(text, context, fmt="v4"):
    """What classify_message sends the server in format `fmt` (v4, v6) for this text after these messages ([[said by
    the sender of the text?, text]]): {"system", "content", "grammar", "maxTokens", "count"}, or None when the text has
    no sentence or only interjections (acted as listed)."""
    import acting
    import chat_classify as cc
    sentences = acting.sentences_of(text)
    if not sentences or all(acting.interjection_feeling(s) for s in sentences):
        return None
    n = min(len(sentences), cc.MAX_BEATS)
    ctx = tuple((m, t) for m, t in context)[-cc.CONTEXT_MAX:]
    if fmt == "v6":
        return {"system": cc.PROMPT_V6, "content": cc.v2_content(sentences[:cc.MAX_BEATS], ctx),
                "grammar": cc.v6_grammar(n), "maxTokens": 12 + 11 * n, "count": n}
    return {"system": cc.PROMPT_V4, "content": cc.v2_content(sentences[:cc.MAX_BEATS], ctx),
            "grammar": cc.v4_grammar(n), "maxTokens": 12 + 8 * n, "count": n}


def recorded_cases(path=None, fmt="v4"):
    """recorded_lines.json (recorded_lines_v6.json): for each case of the record of the model's real answers
    (tools/record_judge.py, engine/fixtures/judge_recorded.json, judge_recorded_v6.json): {"id", "text", "context",
    "request" (Python's own request for that text and context, as the record names its fields: system, user, grammar,
    max_tokens, count), "recorded" (the request the record says was sent; null where Python asks nothing now:
    interjections alone), and the answer as _read_answer reads it (kind "recorded")}."""
    default = "engine/fixtures/judge_recorded_v6.json" if fmt == "v6" else "engine/fixtures/judge_recorded.json"
    record = json.loads((Path(path) if path else ROOT / default).read_text())
    out = []
    for c in record["cases"]:
        asked = _judge_request(c["text"], c["context"], fmt)
        request = None if asked is None else {"system": asked["system"], "user": asked["content"], "grammar": asked["grammar"],
                                              "max_tokens": asked["maxTokens"], "count": asked["count"]}
        pieces = [[p, lp] for p, lp in c["tokens"]]
        out.append({"id": c["id"], "context": c["context"], "request": request, "recorded": c["request"],
                    **_read_answer("me", c["text"], (request or c["request"])["count"], c["answer"], pieces, "recorded", fmt)})
    return out


def request_cases(rng, count=JUDGE_REQUESTS):
    """requests.json: [{"kind": "v4" | "corpus" | "edge", "format", "text", "context": [[said by the sender of the text?,
    text]] (the messages before it as given, 0 to 5 of its chat's, the last CONTEXT_MAX are read), "request": None |
    {"system", "content", "grammar", "maxTokens", "count"}}]: what classify_message sends the server in the format (None:
    no sentence, nothing is asked). `count` messages of the v4 and the corpus chats (half each, seeded), then the
    edges, in format v4 and again in v6."""
    import acting
    import chat_classify as cc
    out, pool = [], []
    for kind, chats in (("v4", v4_chats((60, 40))[0]), ("corpus", corpus_chats(100)[0])):
        lines = [(kind, c["chat"]["lines"], n) for c in chats for n in range(len(c["chat"]["lines"]))]
        pool += rng.sample(lines, min(count // 2, len(lines)))
    picked = []
    for kind, lines, n in pool:
        before = rng.randint(0, 5)
        context = [[l["who"] == lines[n]["who"], l["text"]] for l in lines[max(0, n - before):n]]
        picked.append((kind, lines[n]["text"], context))
    edges = ["", "   ", "😀", "😂😂😂", "\n\n", "[기쁨]좋아. [슬픔]싫어", "[윙크]", "[속마음:걱정]괜찮아", "첫째. 둘째. 셋째. 넷째. 다섯째. 여섯째. 일곱째. 여덟째. 아홉째. 열째.",
             "하나。둘。셋。넷。다섯。여섯。일곱。여덟。아홉。열。열하나。", "안녕\n뭐해\n\n잘 가", "줄바꿈\n있는 글\n", "I am fine. How are you? Wow!",
             "こんにちは。元気ですか？はい！", "Mr. Kim is here. He said hi.", "음... 글쎄", "https://example.com/a?b=1&c=2 여기 봐", "가나다라마바사아자차" * 50,
             "a", "  앞뒤 공백  ", "에휴… 쳇!", "Ugh.", "아오! 진짜 속상하다."]  # (interjections alone: nothing asked)
    contexts = [[], [[True, "안녕"]], [[False, "  띄어쓰기   많은 \n 글  "], [True, "응"]],
                [[True, "하나"], [False, "둘"], [True, "셋"]], [[True, "a"], [False, "b"], [True, "c"], [False, "d"], [True, "e"]], [[False, ""]]]
    for k, text in enumerate(edges):
        picked += [("edge", text, contexts[(k + j) % len(contexts)]) for j in (0, 1)]
    for fmt in ("v4", "v6"):
        for kind, text, context in picked:
            out.append({"kind": kind, "format": fmt, "text": text, "context": context,
                        "request": _judge_request(text, context, fmt)})
    return out


# broken gesture lines of a v6 answer (first among a v6 answer's malformed ones): (answer, name)
V6_MALFORMED = (("joy,2,zzz", "unknown cue"), ("joy,2,wave,hold", "cue then hold"), ("joy,2,hold,wave", "hold then cue"),
                ("joy,thank,2,chest", "act and cue"), ("joy,wave,2", "cue as act"), ("joy,2,wave,nod", "two cues"),
                ("joy,2,none", "cue none written"), ("joy,2,wink", "cue left out"), ("joy,wave", "cue without level"),
                ("love,2,chest\nangry,3,fist", "cues the faces skip"), ("joy,2,wave\nh,joy,1\nc,hate,2", "cue and harm"))


def _with_cues(beats, rng):
    """The beats with a gesture each ("cue"): half "none", the others any of CUES (also those kept_cue leaves out)."""
    import chat_classify as cc
    return [{**b, "cue": rng.choice(cc.CUES[1:]) if rng.random() < 0.5 else "none"} for b in beats]


def _malformed_answers(answer, count, rng, fmt="v4"):
    """[(answer text, name, tokens mode)] a server (or a broken one) could answer in place of `answer`. Modes: "ok" the
    tokens spell the answer, "none" no tokens, "short" the tokens of its first lines, "wrong" pieces that do not add up
    to it, "empty" an empty list. A v6 answer's first: its broken gesture lines (V6_MALFORMED)."""
    lines = answer.split("\n")
    first = lines[0]
    cases = [*((text, name, "ok") for text, name in (V6_MALFORMED if fmt == "v6" else ())),
        ("\n".join(lines[:-1]) if len(lines) > 1 else "", "fewer lines", "ok"), (answer + "\n" + "\n".join(["joy,2"] * (count + 2)), "more lines", "ok"),
        ("zzz,2" + first[first.index(","):] if "," in first else "zzz,2", "unknown face", "ok"), ("joy,zzz,2", "unknown act", "ok"),
        ("joy,none,2", "act none written", "ok"), ("joy,0", "level 0", "ok"), ("joy,4", "level 4", "ok"), ("joy,x", "level letter", "ok"),
        ("joy,-1", "level negative", "ok"), ("joy,²", "level superscript", "ok"), ("joy,٣", "level arabic-indic", "ok"),
        ("joy,２", "level full-width", "ok"), ("", "empty", "none"), ("  \n  ", "blank", "ok"), ("hold", "hold only", "ok"),
        (",", "comma only", "ok"), (",,,", "commas only", "ok"), ("joy,hold", "face and hold", "ok"), ("joy,2,hold,hold", "hold twice", "ok"),
        ("joy, 2", "spaces", "ok"), ("JOY,2", "upper case", "ok"), ("joy,2\r\njoy,1", "CRLF", "ok"), ("h,joy,1\njoy,2", "hidden first", "ok"),
        ("joy,2\nh,zzz,1", "hidden unknown face", "ok"), ("joy,2\nh,joy,²", "hidden n superscript", "ok"),
        ("joy,2\nc,hate,²", "severity superscript", "error"), ("joy,2\nc,none,0", "category none", "ok"), ("joy,2\nc,profanity,0", "severity 0", "ok"),
        ("joy,2\nc,hate,x", "severity letter", "ok"), ("joy,2\nh,sad,1\nh,joy,2", "hidden twice", "ok"), ("joy,2\nh,joy,0", "hidden n 0", "ok"),
        ("joy,2\nh,joy,9", "hidden n too big", "ok"), ("joy,ask,thank,2", "four parts", "ok"), ("joy,2\n\n\njoy,1", "blank lines", "ok"),
        ("답: joy,2", "prefix", "ok"), (answer + "\n", "trailing line break", "ok"), ("joy,2 😀", "emoji after level", "ok"),
        ("joy,,2", "empty act", "ok"), ("\tjoy,2", "tab", "ok"), ("joy,2 joy,1", "line separator", "ok"), ("joy,2\x85joy,1", "next line", "ok"),
        ("joy,2\x0cjoy,1", "form feed", "ok"), (answer, "tokens none", "none"), (answer, "tokens cut", "short"), (answer, "tokens wrong", "wrong"),
        (answer, "tokens empty", "empty"), (answer + "\njoy,2", "tokens a line short", "short"), ("joy,2\ncalm,1\nsad,3", "plain three", "ok"),
        ("joy,ask,2,hold", "ask hold", "ok"), ("calm,thank,1\nsad,apologize,3,hold", "two lines", "ok"), ("c,hate,2", "category only", "ok"),
        ("h,joy,1", "hidden only", "ok")]
    for k in range(40):  # (more of them: a character taken out, put in or changed in a line of the answer)
        at = rng.randrange(max(1, len(answer)))
        change = rng.choice(("drop", "comma", "digit", "dup"))
        mutated = (answer[:at] + answer[at + 1:] if change == "drop" else answer[:at] + "," + answer[at + 1:] if change == "comma"
                   else answer[:at] + rng.choice("0489,") + answer[at:] if change == "digit" else answer[:at] + answer[at:at + 3] + answer[at:])
        cases.append((mutated, f"mutation {change}", "ok"))
    return cases


def answer_cases(rng, answers=JUDGE_ANSWERS, malformed=JUDGE_MALFORMED, fmt="v4"):
    """answers.json: [{"kind", "format", "text", "count", "answer", "tokens": [[piece, logprob]] | None, "probs": [p] |
    None, "label", "line", "error"?}]: a message of the stored dialogues, its labels written as the model answers
    (chat_classify.v4_text; v6_text with a gesture on half the beats, _with_cues), cut into tokens, and what is read of
    it (_read_answer). `answers` of them well formed (kind "ok", "hidden" a feeling held in, "harm" with a `c,...` line,
    "emoji" with an emoji, "edge" with a face about as sure of itself as it is worn as said from (EDGE_OFFSETS); in v6
    "skip": a gesture its face does not take, CUE_SKIP_FACES), then `malformed` broken ones ("malformed")."""
    import acting
    import chat_classify as cc
    pool = _judge_messages(rng)
    emoji = [m for m in pool if any(ch in acting.EMOJI for ch in m["text"])]
    emoji += [{"text": t, "beats": [{"face": f, "act": a, "lv": lv, "hold": False} for f, a, lv in beats], "hidden": {},
               "count": len(beats)} for t, beats in EMOJI_MESSAGES if len(acting.sentences_of(t)) == len(beats)]
    hidden = [m for m in pool if m["hidden"].get("feel", "none") != "none"]
    scale = lambda full: max(1, full * answers // JUDGE_ANSWERS)  # noqa: E731
    strict = [m for m in pool if m["beats"] and m["beats"][0]["face"] in cc.FACE_MIN_P_FOR]
    wanted = ([("edge", rng.choice(strict if k % 2 and strict else pool)) for k in range(min(len(EDGE_OFFSETS), answers // 4))] +
              [("emoji", m) for m in rng.sample(emoji, min(len(emoji), scale(35)))] +
              [("hidden", m) for m in rng.sample(hidden, scale(40))] + [("harm", rng.choice(pool)) for _ in range(scale(30))])
    v6 = fmt == "v6"
    skips = [(m, cue) for cue, faces in cc.CUE_SKIP_FACES.items() for m in pool if m["beats"] and m["beats"][0]["face"] in faces]
    if v6:
        wanted += [("skip", m) for m in rng.sample(skips, min(len(skips), scale(20)))]
    wanted += [("ok", m) for m in rng.sample(pool, max(0, answers - len(wanted)))]
    out = []
    for k, (kind, m) in enumerate(wanted):
        if kind == "skip":
            m, cue = m
        beats = _with_cues(m["beats"], rng) if v6 else m["beats"]
        if kind == "skip":
            beats = [{**beats[0], "cue": cue}, *beats[1:]]
        answer = {"beats": beats, "hidden": m["hidden"]}
        if kind == "harm":
            answer.update(category=rng.choice(cc.CATEGORIES[:-1]), severity=rng.randint(1, 3))
        text = cc.v6_text(answer) if v6 else cc.v4_text(answer)
        no_tokens = kind not in ("edge", "emoji") and k % 3 == 0
        targets = {}
        if kind == "edge":
            # (each of the two kinds of face through the offsets in order: both sides of its own threshold)
            targets = {0: (round(cc.face_min_p(m["beats"][0]["face"]) + EDGE_OFFSETS[k // 2 % len(EDGE_OFFSETS)], 5), True)}
        else:
            for b in range(len(m["beats"])):  # (some faces the model is unsure of: p over the threshold's two sides)
                if rng.random() < (0.7 if kind == "emoji" else 0.3):
                    targets[b] = (_unsure(rng), False)
        tokens = None if no_tokens else _answer_tokens(text, rng, targets)
        out.append(_read_answer("me", m["text"], m["count"], text, tokens, kind, fmt))
    bases = rng.sample([m for m in pool if m["count"] >= 2], malformed)
    for k, m in enumerate(bases):  # (case k of the list, of a message of two sentences at least)
        answer = {"beats": _with_cues(m["beats"], rng) if v6 else m["beats"], "hidden": m["hidden"]}
        text = cc.v6_text(answer) if v6 else cc.v4_text(answer)
        replaced, name, mode = _malformed_answers(text, m["count"], rng, fmt)[k]
        tokens = _answer_tokens(replaced, rng, {0: (_unsure(rng), False)})
        tokens = {"none": None, "empty": [], "short": tokens[:max(1, len(tokens) // 2)],
                  "wrong": tokens[:-1] + [["x" + tokens[-1][0], tokens[-1][1]]] if tokens else tokens}.get(mode, tokens)
        case = _read_answer("me", m["text"], m["count"], replaced, tokens, "malformed", fmt)
        case["name"] = name
        out.append(case)
    return out


def judged_chat_cases(rng, count=JUDGE_CHATS):
    """chats.json: [{"id", "messages": [{"who", "text", "answer", "tokens"}], "cases": [answer case of each message
    (_read_answer, the line made as the studio makes it: to_line(who, text, label))], "lines": [the lines], "blocked":
    [the numbers of the lines the filter holds back], "chat": {"lines": the others, "at_once": False}, "plans": {"me",
    "other"} as plan_chat makes them, or None when every line is blocked}], `count` dialogues of dialogues_relabel and
    dialogues_lang (the first speaker "other"; 3 to 10 messages). Every message is answered as the model would, with
    tokens for two thirds; the 2nd message of every 4th dialogue has a harm line, the 1st of every 5th an answer nobody
    can read (the rule's line). Every second dialogue ("format") is answered in v6, with gestures (_with_cues)."""
    import acting
    import chat_classify as cc
    eligible = []
    for folder in (DIALOGUES_RELABEL, DIALOGUES_LANG):
        for path in sorted(folder.glob("*.jsonl")):
            for text in path.read_text(encoding="utf-8").splitlines():
                if text.strip():
                    d = json.loads(text)
                    lines, why = _v4_convertible(d)
                    if lines is not None and 3 <= len(d["messages"]) <= 10:
                        eligible.append(d)
    out = []
    for k, d in enumerate(rng.sample(eligible, min(count, len(eligible)))):
        first, messages, cases = d["messages"][0]["who"], [], []
        fmt = "v6" if k % 2 else "v4"
        for n, m in enumerate(d["messages"]):
            who = "other" if m["who"] == first else "me"
            answer = {"beats": _with_cues(m["beats"], rng) if fmt == "v6" else m["beats"], "hidden": m.get("hidden") or {}}
            if k % 4 == 1 and n == 1:
                answer.update(category="profanity", severity=1)
            text = cc.v6_text(answer) if fmt == "v6" else cc.v4_text(answer)
            if k % 5 == 2 and n == 0:
                text = "zzz,2"
            targets = {b: (_unsure(rng), False) for b in range(len(m["beats"])) if rng.random() < 0.3}
            tokens = None if rng.random() < 1 / 3 else _answer_tokens(text, rng, targets)
            said = min(len(acting.sentences_of(m["text"])), cc.MAX_BEATS)
            cases.append(_read_answer(who, m["text"], said, text, tokens, "chat", fmt))
            messages.append({"who": who, "text": m["text"], "answer": text, "tokens": tokens})
        lines = [c["line"] for c in cases]
        acted = [n for n, line in enumerate(lines) if not line.get("blocked")]  # (as the studio's chat does)
        chat = {"lines": [lines[n] for n in acted], "at_once": False}
        out.append({"id": f"judge-{d['id']}", "format": fmt, "messages": messages, "cases": cases, "lines": lines,
                    "blocked": [n for n in range(len(lines)) if n not in acted], "chat": chat,
                    "plans": plan_chat(chat) if acted else None})
    return out


def judge_fixtures(out, requests=JUDGE_REQUESTS, answers=JUDGE_ANSWERS, malformed=JUDGE_MALFORMED, chats=JUDGE_CHATS):
    """The references of the Rust judge, written to out/judge: requests.json (request_cases), answers.json (answer_cases)
    and chats.json (judged_chat_cases), the sizes as given (seeded: JUDGE_SEED). Returns the three lists."""
    import random
    import time
    start = time.time()
    out = Path(out) / "judge"
    made = (request_cases(random.Random(JUDGE_SEED), requests),
            answer_cases(random.Random(JUDGE_SEED + 1), answers, malformed) +
            answer_cases(random.Random(JUDGE_SEED + 3), answers // 2, malformed, "v6"),
            judged_chat_cases(random.Random(JUDGE_SEED + 2), chats))
    for name, data in zip(("requests", "answers", "chats"), made):
        _write(out / f"{name}.json", data)
    recorded = recorded_cases()
    _write(out / "recorded_lines.json", recorded)
    _write(out / "recorded_lines_v6.json", recorded_cases(fmt="v6"))
    alone = alone_cases()
    _write(out / "alone.json", alone)
    print(f"judge: {len(made[0])} requests, {len(made[1])} answers, {len(made[2])} chats, {len(recorded)} recorded, "
          f"{len(alone)} read alone, {time.time() - start:.0f}s")
    return made


def _pieces(answer, unsure=None):
    """An answer a character a token, the first character of each line named in `unsure` ({line number from 0: p})
    written with probability p (v4_probs: the face's)."""
    import math
    pieces, at = [[ch, 0.0] for ch in answer], 0
    for k, line in enumerate(answer.split("\n")):
        if unsure and k in unsure:
            pieces[at][1] = math.log(unsure[k])
        at += len(line) + 1
    return pieces


# messages read after the talk and alone (chat_classify.by_itself), as (name, text, context, answer after the talk and
# its unsure lines, answer alone and its unsure lines; None: no tokens)
ALONE_CASES = (
    ("threat", "한 번만 더 그러면 진짜 화낼 거야.", [[False, "오늘 진짜 고마웠어."]], "love,2", {0: 0.4}, "angry,2", {}),
    ("near", "무서워서 잠이 안 와.", [[False, "괜찮아?"]], "worry,2", {0: 0.3}, "fear,2", {}),
    ("talk sure", "한 번만 더 그러면 진짜 화낼 거야.", [[False, "오늘 진짜 고마웠어."]], "joy,2", {}, "angry,2", {}),
    ("alone unsure", "한 번만 더 그러면 진짜 화낼 거야.", [[False, "오늘 진짜 고마웠어."]], "love,2", {0: 0.4}, "angry,2", {0: 0.85}),
    ("second", "좋아. 근데 진짜 화난다.", [[True, "응"], [False, "왜?"]], "joy,2\nlove,2", {1: 0.4}, "joy,2\nangry,3", {}),
    ("no talk", "한 번만 더 그러면 진짜 화낼 거야.", [], "love,2", {0: 0.4}, "angry,2", {}),
    ("held back", "한 번만 더 그러면 진짜 화낼 거야.", [[False, "야"]], "love,2\nc,profanity,2", {0: 0.4}, "angry,2", {}),
    ("alone unreadable", "한 번만 더 그러면 진짜 화낼 거야.", [[False, "야"]], "love,2", {0: 0.4}, "???", {}),
    ("hidden", "괜찮아. 진짜 화낼 거야.", [[False, "미안"]], "calm,1\nlove,2\nh,sad,1", {1: 0.45}, "calm,1\nangry,2\nh,joy,2", {}),
    ("alone no tokens", "한 번만 더 그러면 진짜 화낼 거야.", [[False, "야"]], "love,2", {0: 0.4}, "angry,2", None),
    ("emoji", "진짜 화낼 거야 😡", [[False, "고마워"]], "love,2", {0: 0.4}, "angry,2", {}),
    ("act", "고마워, 진짜로.", [[False, "잘 가"]], "joy,thank,2", {0: 0.3}, "sad,2", {0: 0.95}),
)
# ...in v6: the beat read alone brings its own gesture, taken as kept_cue says (an angry face's fist: none)
ALONE_CASES_V6 = (
    ("v6 threat", "한 번만 더 그러면 진짜 화낼 거야.", [[False, "오늘 진짜 고마웠어."]], "love,2,chest", {0: 0.4}, "angry,2,fist", {}),
    ("v6 looked away", "한 번만 더 그러면 진짜 화낼 거야.", [[False, "야"]], "love,2,wave", {0: 0.4}, "angry,2,look_away", {}),
    ("v6 talk sure", "한 번만 더 그러면 진짜 화낼 거야.", [[False, "야"]], "joy,2,cheer", {}, "angry,2,fist", {}),
)


def alone_cases():
    """alone.json: [{"name", "format", "text", "context", "answer", "tokens", "aloneAnswer", "aloneTokens", "asksAlone",
    "label", "line"}]: what classify_message makes of a message read after the talk and, where it asks
    (unsure_after_talk, with talk), alone: by_itself's label and to_line's line (ALONE_CASES in v4, ALONE_CASES_V6)."""
    import acting
    import chat_classify as cc
    out = []
    for (name, text, context, answer, unsure, alone, alone_unsure), fmt in [*((c, "v4") for c in ALONE_CASES),
                                                                            *((c, "v6") for c in ALONE_CASES_V6)]:
        count = min(len(acting.sentences_of(text)), cc.MAX_BEATS)
        tokens, alone_tokens = _pieces(answer, unsure), None if alone_unsure is None else _pieces(alone, alone_unsure)
        talk = _read_answer("me", text, count, answer, tokens, "alone", fmt)
        label = talk["label"]
        asks = bool(context) and label.get("source") == "model" and cc.unsure_after_talk(label)
        if asks:
            by = _read_answer("me", text, count, alone, alone_tokens, "alone", fmt)["label"]
            if by.get("source") == "model":
                label = cc.by_itself(label, by)
        out.append({"name": name, "format": fmt, "text": text, "context": context, "answer": answer, "tokens": tokens,
                    "aloneAnswer": alone, "aloneTokens": alone_tokens, "asksAlone": asks, "label": label,
                    "line": cc.to_line("me", text, label)})
    return out


# items of the test bundle for the secondary motions (engine/core/tests/accessories.rs), beside the combinations': an
# animal hood's ears (done once a line), a swaying tail, a water gun's bubbles (fading), the cat (tail bones of its
# own, not swaying)
ACCESSORY_ITEMS = ("headwear/headwear029", "bditem/backitem019", "bddeco/item024", "spitem/spitem003")


def write_fixtures(catalog, out):
    """The bundle of the test combinations' items (and ACCESSORY_ITEMS) and, per combination, the Python assembly
    (out/combos)."""
    out = Path(out)
    combos = fixture_combos(catalog)
    keys = sorted({f"{s}/{i}" for sel in combos.values() for s, i in catalog.selected_items(sel)} | set(ACCESSORY_ITEMS))
    user, _ = user_motions.released(USER_FIXTURES)
    write_bundle(catalog, keys, out / "bundle", motions=CODE_MOTIONS, user=user)
    manifest, shared, packs = load_bundle(out / "bundle")
    hairs = load_hair(out / "bundle", manifest)
    fades = {}
    for cid, sel in combos.items():
        pkg = assemble(catalog, manifest, shared, packs, sel)
        if cid in FADE_PICK_COMBOS:
            fades[cid] = fade_items(manifest, pkg)
        bent = assemble(catalog, manifest, shared, packs, sel, hair=hairs)
        _write(out / "combos" / f"{cid}.json", {
            "selection": sel, "package": pkg, "missing": pkg["missing"], "motionType": pkg["motionType"],
            "background": pkg["background"], "order": [f"{l['itemIndex']}:{l['name']}" for l in pkg["layers"]],
            # (the hair bent: what the engine draws with the bundle's hair/; only when the combination's hair bends)
            **({"hairPackage": bent} if bent != pkg else {})})
    _write(out / "poses.json", POSES)
    _write(out / "tables.json", rig_package.channel_tables())  # (the prototype, catalog/rig_engine.js, draws with these)
    _write(out / "face_cases.json", face_cases())
    acting_fixtures(out, catalog)
    motion_fixtures(out, fades=fades, user=user)
    hair_fixtures(out, catalog, combos, user=user)
    planner_fixtures(out)
    judge_fixtures(out)


# what else the references are made by, besides the modules imported and the files read while they are written: the
# reference pictures' renderer and the prototype engine it draws with (engine/scripts/fixtures.sh runs it afterwards)
SOURCES_BESIDE = ("engine/fixtures/render_reference.js", "catalog/rig_engine.js", "engine/scripts/fixtures.sh",
                  "catalog/joint_rules.json",  # (read as joint_rules is imported, before note_reads)
                  "engine/fixtures/judge_recorded.json", "engine/fixtures/judge_recorded_v6.json", "tools/record_judge.py")
# (what is read but is no source: made by the pipeline itself, or not of the checkout)
SOURCES_NOT = ("build", ".venv", "node_modules", "__pycache__", ".git")
_reads = None  # the files opened for reading since note_reads(), or None when none are noted


def note_reads():
    """From here on every file opened for reading is noted (an audit hook: it stays for the life of the process, and
    notes nothing until this is called)."""
    import os
    import sys
    global _reads
    if _reads is None:
        def hook(event, args):
            if event == "open" and _reads is not None and isinstance(args[0], (str, bytes, os.PathLike)):
                if not any(c in str(args[1] or "r") for c in "wax+"):
                    _reads.add(os.fsdecode(args[0]))
        sys.addaudithook(hook)
    _reads = set()


def source_hashes(out, root=ROOT):
    """{path in the checkout: sha1} of what the references in `out` were made from: every module imported from the
    checkout, every file of it read since note_reads() (the catalog, the recipes, the sample chats, the stored
    dialogues), and SOURCES_BESIDE. engine/core/tests/sources.rs hashes the same files again: references older than
    one of them fail there, naming it."""
    import sys
    root, out = Path(root).resolve(), Path(out).resolve()
    paths = {Path(m.__file__) for m in list(sys.modules.values()) if getattr(m, "__file__", None)}
    paths |= {Path(p) for p in _reads or ()} | {root / p for p in SOURCES_BESIDE}
    hashes = {}
    for path in paths:
        path = path if path.is_absolute() else Path.cwd() / path
        try:
            rel = path.resolve().relative_to(root)
        except ValueError:
            continue
        if out in path.resolve().parents or any(part in SOURCES_NOT for part in rel.parts) or not path.is_file():
            continue
        hashes[rel.as_posix()] = hashlib.sha1(path.read_bytes()).hexdigest()
    return dict(sorted(hashes.items()))


def bundle_size(out, only=None):
    """(files, bytes, bytes gzipped file by file) of a bundle: what an app holds and what it downloads. only: a folder
    of it alone ("motions")."""
    import gzip
    files = [p for p in (Path(out) / only if only else Path(out)).rglob("*.json")]
    return len(files), sum(p.stat().st_size for p in files), sum(len(gzip.compress(p.read_bytes())) for p in files)


def export(catalog, keys, out, motions=CODE_MOTIONS, user=None, left_out=None):
    """Write the bundle of these items alone (no test references), saying how it went; returns the items that could
    not be rigged. user: the designer motions put into the release ({name: Motion}); left_out: {name: why} of the ones
    marked but left out (user_motions.released), said."""
    import time
    failed, start = [], time.time()
    def each(key):
        print(f"  {len(seen) + 1}/{len(keys)} {key}  {time.time() - start:.0f}s", flush=True)
        seen.append(key)
    seen = []
    manifest = write_bundle(catalog, keys, out, failed=failed, each=each, motions=motions, user=user)
    files, size, packed = bundle_size(out)
    print(f"bundle -> {out}: {len(manifest['items'])} items, {len(manifest['aliases'])} drawn as another, "
          f"{files} files, {size / 1e6:.1f} MB ({packed / 1e6:.1f} MB gzipped), {time.time() - start:.0f}s")
    m_files, m_size, m_packed = bundle_size(out, "motions")
    print(f"  motions: {m_files}, {m_size / 1e6:.2f} MB ({m_packed / 1e6:.2f} MB gzipped)")
    print(f"  designer motions: {', '.join(user) if user else 'none'}")
    for name, why in (left_out or {}).items():
        print(f"  left out: {name}: {why}")
    for key, error in failed:
        print(f"  not rigged: {key}: {error}")
    return failed


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", help="where to write (default: engine/fixtures/out, or build/engine_bundle with --all/--items)")
    ap.add_argument("--all", action="store_true", help="the bundle of every item of the catalog, without test references")
    ap.add_argument("--items", nargs="+", metavar="SLOT/ITEM", help="the bundle of these items (and the base) alone")
    ap.add_argument("--motions", nargs="*", metavar="NAME", default=None,
                    help=f"the code's motions written whole with --all/--items (default: every code motion, "
                         f"{len(CODE_MOTIONS)}, but the ones this Mac marked 테스트; none with a bare --motions). This picks the code's alone: the designer "
                         f"motions put into the release always go in (user_motions.released)")
    ap.add_argument("--user", nargs="*", metavar="NAME", default=None,
                    help="the designer motions written with --all/--items, whatever their mark (the motion tab's 데이터 "
                         "내보내기); default: the ones marked 릴리즈 (user_motions.released)")
    args = ap.parse_args()
    note_reads()
    catalog = Catalog()
    if args.all or args.items:
        known = all_keys(catalog)
        unknown = [k for k in args.items or [] if k not in known]
        if unknown:
            ap.error(f"not in the catalog: {' '.join(unknown)}")
        keys = known if args.all else ["base/-"] + [k for k in args.items if k != "base/-"]
        # (by default the code's motions this Mac has not marked 테스트 on the motion tab's 태깅: user_motions.code_tests)
        tests = user_motions.code_tests()
        motions = tuple(n for n in CODE_MOTIONS if n not in tests) if args.motions is None else tuple(args.motions)
        try:
            for name in motions:
                code_motion(name)
        except KeyError as e:
            ap.error(f"not a motion of the code: {e.args[0]}")
        try:  # (this Mac's motions marked 릴리즈, or the ones named)
            user, left_out = user_motions.released(names=args.user)
        except ValueError as e:
            ap.error(f"not a designer motion's name: {e}")
        raise SystemExit(1 if export(catalog, keys, args.out or ROOT / "build" / "engine_bundle", motions, user,
                                     left_out) else 0)
    out = args.out or ROOT / "engine" / "fixtures" / "out"
    write_fixtures(catalog, out)
    # (last: what the references above were made from, for the engine's test that they are not older than it)
    sources = source_hashes(out)
    _write(Path(out) / "sources.json", {"command": "engine/scripts/fixtures.sh", "files": sources})
    print(f"bundle and fixtures -> {out} (from {len(sources)} sources)")


if __name__ == "__main__":
    main()
