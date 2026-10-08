"""The real-time engine's data bundle (docs/superpowers/specs/2026-10-03-engine-package-slice-design.md): each
item's rig as the engine (engine/) reads it, the data every avatar shares, and the catalog's rules, as JSON files.
Every item is taken from its rig (catalog_rig.item_rig), the static ones too: one form, no stored fragments needed.
The palette's colors are not baked: a path keeps its color id, painted as the engine assembles a combination.

Also the references the engine is tested against (engine/fixtures): the Python assembly of the test combinations
(assemble: what rig_package.build does, from these files) and the poses the reference renderer draws.

usage: .venv/bin/python pipeline/engine_bundle.py                    (the test bundle and references: engine/fixtures/out)
       .venv/bin/python pipeline/engine_bundle.py --all              (every item: build/engine_bundle)
       .venv/bin/python pipeline/engine_bundle.py --items top/top003 hair/hair001 [--out DIR]
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path

import catalog_rig
import joint_rules
import motion_types
import motions as motion_defs
import regions
import rig_package
from catalog_model import Catalog

ROOT = Path(__file__).resolve().parent.parent
FORMAT_VERSION = 2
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
        "mouthTargets": dict(fc.MOUTH_TARGETS), "spoken": sorted(fc.SPOKEN), "shutShapes": sorted(fc.SHUT_SHAPES),
        "openShapes": sorted(fc.OPEN_SHAPES),
        "lidTargets": dict(fc.LID_TARGETS), "browTargets": dict(fc.BROW_TARGETS),
        "browOnLids": {k: _num(v) for k, v in fc.BROW_ON_LIDS.items()}, "browLids": dict(generated.BROW_LIDS),
        "blinkShapes": list(fc.BLINK_SHAPES),
        # (the nested "wink" entry, a pair per eye, is the one limit_lids skips)
        "lidShapes": {k: [_num(x) for x in v] for k, v in generated.LID_SHAPES.items()
                      if not isinstance(v[0], tuple)},
        "lidRest": _num(generated.LID_REST), "lidFloor": _num(fc.LID_FLOOR),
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
        {"expr:sad": 0.5, "expr:sad@mouth": 1}, {"mark_exclaim": 1.2}, {"smile": 2, "gaze_x": -3},
        {"mouth_e": 1, "mouth_open": 1, "expr:sad": 1}, {"blink": 1, "expr:angry": 1, "brow_angry": 1}]
    rng = random.Random(seed)
    chans, emos = list(fc.CHANNELS), [n for n in expressions.EXPRESSIONS if n != "neutral"]
    for i in range(200):
        pose = {c.name: round(rng.uniform(c.lo, c.hi), 3) for c in rng.sample(chans, rng.randint(1, 8))}
        for n in rng.sample(emos, rng.randint(0, 2)):
            pose[f"expr:{n}"] = round(rng.random(), 3)
        named = [k for k in pose if k.startswith(fc.EXPR) and "@" not in k]
        if i % 2 and named:
            pose[f"{rng.choice(named)}@{rng.choice(fc.REGIONS)}"] = round(rng.random(), 3)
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
            "acting": acting_data(), "rules": rules_data()}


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


def rules_data():
    """The values of the acting rules the engine's planner reads: every uppercase constant of acting.py under its
    Python name, the classifier's tables, the gestures' and marks' lengths and the effects that hide parts. What is
    not data (regexes, functions) is named under "_notData"."""
    import re
    import acting
    import chat_classify
    rules, not_data = {}, []
    for module, only in ((acting, None), (chat_classify, ("PLAIN_LEVEL", "V2_LEVELS", "LEVELS", "REACTIONS", "FACE_MIN_P",
                                                         "CUE_MIN_P", "FEELS", "CUES"))):
        for name in only or sorted(n for n in vars(module) if re.fullmatch(r"[A-Z][A-Z0-9_]*", n)):
            try:
                rules[name] = _plain(getattr(module, name))
            except _NotData:
                not_data.append(name)
    rules["_notData"] = sorted(not_data)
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
    rules["expressions"] = list(acting.LABELS)
    return rules


# ---------------------------------------------------------------- the acting (pipeline/acting.py)
SAMPLES = ("greeting", "celebrate", "worry", "tease", "short", "effects", "boundary")
FIXTURE_ONLY = ("boundary",)  # (the samples that are in the fixtures but not in performances/index.json: the example apps do not show them)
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
    bones, opacity = {"root", "head", *motion_defs.breath_arms(1.0)}, set()
    clips = [c for g in gestures.values() for c in g["clips"]] + list(marks.values()) + list(effects.values())
    for c in clips:
        bones |= set(c["bones"])
        opacity |= set(c["opacity"]) | set(c.get("hidden", ()))
    limits = {b: [_num(v) for v in joint_rules.limit(b)] for b in sorted(bones) if joint_rules.limit(b)}
    return {
        "fps": acting.FPS, "regionLag": {k: float(v) for k, v in acting.REGION_LAG.items()},
        "gazeFollowLag": acting.GAZE_FOLLOW_LAG, "headFollow": list(acting.HEAD_FOLLOW), "lidFollow": list(acting.LID_FOLLOW),
        "aliveEase": acting.ALIVE_EASE,
        "body": {"breathEase": acting.BREATH_EASE, "lean": acting.LEAN, "laughBounce": list(acting.LAUGH_BOUNCE),
                 "headBreath": motion_defs.HEAD_BREATH, "bodyToHead": motion_defs.BODY_TO_HEAD,
                 "breathArms": [_num(v) for v in motion_defs.BREATH_ARMS], "breathRef": motion_defs.BREATH_REF},
        "effectEase": acting.EFFECT_EASE, "gestures": gestures, "marks": marks, "effects": effects,
        "strip": _stripped_names(sorted(bones), sorted(opacity)), "limits": limits}


def sample_performances(sample):
    """{"me": Performance, "other": Performance} of a sample chat (catalog/chat_samples.json) as the studio acts a
    chat without the model (the actor's word rules): both as long as each other (acting.chat_motions)."""
    import acting
    found = next(s for s in json.loads(CHAT_SAMPLES.read_text(encoding="utf-8"))["samples"] + [EFFECTS_CHAT, BOUNDARY_CHAT] if s["id"] == sample)
    chat = {"lines": [{k: v for k, v in m.items() if k in ("who", "text", "emotion", "intensity")} for m in found["messages"]]}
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
            "gestures": [{"start": float(s), "name": n, "size": float(perf.gesture_sizes.get(i, 1.0))}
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
    m = acting._motion(perf, "reference", fps, motion_type)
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
    titles = {s["id"]: s["title"] for s in json.loads(CHAT_SAMPLES.read_text(encoding="utf-8"))["samples"] + [EFFECTS_CHAT, BOUNDARY_CHAT]}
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


def write_bundle(catalog, keys, out, head_box=None, failed=None, each=None):
    """Write the bundle of these items ("slot/item") into out; returns the manifest. An item drawn as an earlier one
    of its group (a face's colorings: catalog_rig.shared_rigs) is written once and aliased.

    An item that cannot be rigged stops the export, unless a list is given as failed: then (key, error) is added to
    it, the item left out (the engine draws the rest and names it missing) and the others written. each(key) is
    called as an item is written."""
    out = Path(out)
    head_box = head_box or catalog_rig.reference_head_box(catalog)
    shared_rigs = catalog_rig.shared_rigs(catalog)
    manifest = {"formatVersion": FORMAT_VERSION, "items": {}, "aliases": {}}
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
        if each:
            each(source)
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


def assemble(catalog, manifest, shared, packs, selection):
    """The rig package (format 1, as catalog/rig_engine.js reads it) of a selection from the bundle's items: what
    rig_package.build makes, every item from its rig. The engine's assembly is tested against it."""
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
        kept = [copy.deepcopy(l) for l in pack["layers"] if (l["layerKey"] == "effect" and effects) or l["layerKey"] in shown]
        index = len(items)
        items.append({"slot": slot, "item": item, "bones": pack["bones"]})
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
    """{id: selection} the engine is tested with: some of catalog/check_combos.json and a face coloring sharing the
    basic face's rig (catalog_rig.shared_rigs)."""
    listed = {c["id"]: c["selection"] for c in json.loads(COMBOS.read_text(encoding="utf-8"))["combos"]}
    combos = {i: dict(listed[i]) for i in COMBO_IDS}
    face = combos["basic"]["faceexpression"]
    alias = next(k for k, v in sorted(catalog_rig.shared_rigs(catalog).items()) if v == f"faceexpression/{face}")
    combos["coloring"] = {**combos["basic"], "faceexpression": alias.split("/", 1)[1]}
    return combos


def write_fixtures(catalog, out):
    """The bundle of the test combinations' items and, per combination, the Python assembly (out/combos)."""
    out = Path(out)
    combos = fixture_combos(catalog)
    keys = sorted({f"{s}/{i}" for sel in combos.values() for s, i in catalog.selected_items(sel)})
    write_bundle(catalog, keys, out / "bundle")
    manifest, shared, packs = load_bundle(out / "bundle")
    for cid, sel in combos.items():
        pkg = assemble(catalog, manifest, shared, packs, sel)
        _write(out / "combos" / f"{cid}.json", {
            "selection": sel, "package": pkg, "missing": pkg["missing"], "motionType": pkg["motionType"],
            "background": pkg["background"], "order": [f"{l['itemIndex']}:{l['name']}" for l in pkg["layers"]]})
    _write(out / "poses.json", POSES)
    _write(out / "tables.json", rig_package.channel_tables())  # (the prototype, catalog/rig_engine.js, draws with these)
    _write(out / "face_cases.json", face_cases())
    acting_fixtures(out, catalog)


def bundle_size(out):
    """(files, bytes, bytes gzipped file by file) of a bundle: what an app holds and what it downloads."""
    import gzip
    files = [p for p in Path(out).rglob("*.json")]
    return len(files), sum(p.stat().st_size for p in files), sum(len(gzip.compress(p.read_bytes())) for p in files)


def export(catalog, keys, out):
    """Write the bundle of these items alone (no test references), saying how it went; returns the items that could
    not be rigged."""
    import time
    failed, start = [], time.time()
    def each(key):
        print(f"  {len(seen) + 1}/{len(keys)} {key}  {time.time() - start:.0f}s", flush=True)
        seen.append(key)
    seen = []
    manifest = write_bundle(catalog, keys, out, failed=failed, each=each)
    files, size, packed = bundle_size(out)
    print(f"bundle -> {out}: {len(manifest['items'])} items, {len(manifest['aliases'])} drawn as another, "
          f"{files} files, {size / 1e6:.1f} MB ({packed / 1e6:.1f} MB gzipped), {time.time() - start:.0f}s")
    for key, error in failed:
        print(f"  not rigged: {key}: {error}")
    return failed


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", help="where to write (default: engine/fixtures/out, or build/engine_bundle with --all/--items)")
    ap.add_argument("--all", action="store_true", help="the bundle of every item of the catalog, without test references")
    ap.add_argument("--items", nargs="+", metavar="SLOT/ITEM", help="the bundle of these items (and the base) alone")
    args = ap.parse_args()
    catalog = Catalog()
    if args.all or args.items:
        known = all_keys(catalog)
        unknown = [k for k in args.items or [] if k not in known]
        if unknown:
            ap.error(f"not in the catalog: {' '.join(unknown)}")
        keys = known if args.all else ["base/-"] + [k for k in args.items if k != "base/-"]
        raise SystemExit(1 if export(catalog, keys, args.out or ROOT / "build" / "engine_bundle") else 0)
    out = args.out or ROOT / "engine" / "fixtures" / "out"
    write_fixtures(catalog, out)
    print(f"bundle and fixtures -> {out}")


if __name__ == "__main__":
    main()
