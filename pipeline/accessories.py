"""Accessory secondary motion: parts of an item that move on their own (wings flapping,
an animal hood's ears flicking, a wand swung with sparkles around it, nunchaku whirling, a bat
tapped on the other hand, ripples off a glove, soap bubbles out of a toy gun, a sword swished,
a glint along goggles, a scouter's power reading, stars twinkling, rain on an umbrella, a sprout swaying, a cloud floating, jelly wobbling, a bow wiggling, a fan waved, a sword shaken, a cape billowing, magic rings pulsing, water sloshing in a flask, a rocket firing, a nose sniffing,
flies buzzing, steam rising), over whatever motion plays.

accessory_parts.json names, per item, the SVG elements of each moving part. The studio reads and writes the one of the
catalog version in use (catalogs/<version>/, catalog_store.settings_path); the git catalog/accessory_parts.json is the
tests' settings, the engine fixtures' (engine/scripts/fixtures.sh) and the seed a Mac's first load copies: editing it
changes those, not the version the studio uses.
  {"backitem009": {"flap_L": {"ids": ["Union_2"]}, "flap_R": {"ids": ["Union"]}}, ...}
  ids    a path belongs to the part when any id on its id chain (its own or a group's) is listed
  side   "L" / "R": only the path's subpaths left / right of the middle (one element holding both)
  layer  only in this layer (an item with several)
  hand   "L" / "R": the part is held in this hand (its bone hangs on a prop bone there)
  piece  n: only the n-th subpath of the element, counted from the left (one element, several shapes)
  cut    true, with side: a subpath across the middle is cut there first (two rods drawn as one V)
"sparkle", "ripple", "bubble", "glint", "power", "rain", "drip" and "flame" are not drawn in the item (GENERATED): {"layer": <layerKey>}
adds shapes around the far end of the layer's paths, far from the hand holding them or, with
"from": [ids], from those paths; with "of": [ids], of those paths only; with "around": <kind>, of
that kind's paths only, on bones hanging on acc_<around>. Each shape is on its own bone
(acc_sparkle_<n>, acc_ripple_<n> ...) and they take turns.

Each kind is a bone acc_<kind>: its parts ride on it as one piece, it turns / scales around a
pivot found from the parts' shape (PIVOTS) and hangs on the bone of the item's other parts (or
SLOT_PARENT). The bone's tracks (tracks) repeat every PERIOD frames, which every motion's length
is a multiple of; catalog_rig keeps them apart from the motions' (_tracks/_accessory.json) and
compose() uses them for any acc_* bone a motion does not move itself.

"tailsway" takes no settings ({}) and makes no bone: a back item's tail (a bending chain, tail0 /
tail1) sways on its own over whatever bend the motion gives it. The tail is baked into the item's
motion fragments, so catalog_rig adds the sway to the motion before baking (with_tail_sway).
"""
import contextlib
import contextvars
import dataclasses
import json
import math
import os
import re
from pathlib import Path

import numpy as np

import catalog_store
from rig_model import LINEAR, BoneMotion, Motion, Track
from svg_to_lottie import bezier_points, parse_d

ROOT = Path(__file__).resolve().parent.parent
ACCESSORY_PARTS = Path(os.environ.get("AVATAR_ACCESSORY_PARTS") or catalog_store.settings_path("accessory_parts.json"))
SPARKLES, RIPPLES, BUBBLES = 3, 2, 4
SPARKLE_KINDS = tuple(f"sparkle_{n}" for n in range(1, SPARKLES + 1))
RIPPLE_KINDS = tuple(f"ripple_{n}" for n in range(1, RIPPLES + 1))
BUBBLE_KINDS = tuple(f"bubble_{n}" for n in range(1, BUBBLES + 1))
GLINT_KINDS = ("glint_1",)
POWER_READINGS = ("5", "82", "530", "4800", "9000")  # a scouter counting up
POWER_KINDS = tuple(f"power_{n}" for n in range(1, len(POWER_READINGS) + 1))
RAINDROPS = 5
RAIN_KINDS = tuple(f"rain_{n}" for n in range(1, RAINDROPS + 1))
DRIPS = 3
DRIP_KINDS = tuple(f"drip_{n}" for n in range(1, DRIPS + 1))
TWINKLE_KINDS = tuple(f"twinkle_{n}" for n in range(1, 5))
PULSE_KINDS = tuple(f"pulse_{n}" for n in range(1, 5))  # concentric rings, inner to outer
FLAME_KINDS = ("flame_1", "flame_2")  # a rocket's exhaust: outer, inner
SIGNAL_L_KINDS, SIGNAL_R_KINDS = ("signal_L_1", "signal_L_2"), ("signal_R_1", "signal_R_2")  # inner, outer arcs
SCREEN_KINDS = ("screen_1",)  # a TV screen's flicker
TRACK_KINDS = ("tailsway",)  # no parts, no bone: tracks added to the item's own bones (a tail's chain)
TAIL_SWAY = {"tail0": (3, 0), "tail1": (5, 4)}  # bone: (degrees each way, frames behind): the tip lags
# rule -> the kinds of its shapes
GENERATED = {"sparkle": SPARKLE_KINDS, "ripple": RIPPLE_KINDS, "bubble": BUBBLE_KINDS,
             "glint": GLINT_KINDS, "power": POWER_KINDS, "rain": RAIN_KINDS, "drip": DRIP_KINDS, "flame": FLAME_KINDS,
             "signal_L": SIGNAL_L_KINDS, "signal_R": SIGNAL_R_KINDS, "screen": SCREEN_KINDS}
BUZZ_KINDS, STEAM_KINDS = ("buzz_1", "buzz_2"), ("steam_1", "steam_2")
KINDS = ("flap_L", "flap_R", "ear_L", "ear_R", "spin", "flash", "flicker", "swing", "whirl", "tap", "slash",
         "sway", "float", "jelly", "wiggle", "fan", "shake", "billow", "slosh", "antenna_L", "antenna_R", "sniff") + PULSE_KINDS + BUZZ_KINDS + STEAM_KINDS + SPARKLE_KINDS + RIPPLE_KINDS + BUBBLE_KINDS \
    + GLINT_KINDS + POWER_KINDS + RAIN_KINDS + TWINKLE_KINDS + DRIP_KINDS + FLAME_KINDS \
    + SIGNAL_L_KINDS + SIGNAL_R_KINDS + SCREEN_KINDS
# "parent": at the parent bone's pivot (a wand swung from the hand holding it); "near_parent":
# the part's point nearest it (nunchaku whirled where the chain meets the stick held); "near_item":
# where the part meets the rest of its item (a flame grows out of the nozzle); both in auto_rig
PIVOTS = {"flap_L": "right", "flap_R": "left", "ear_L": "bottom", "ear_R": "bottom",
          "spin": "center", "flash": "center", "flicker": "bottom", "swing": "parent",
          "whirl": "near_parent", "tap": "parent", "slash": "parent",
          "sway": "bottom", "float": "center", "jelly": "bottom", "wiggle": "center", "fan": "parent",
          "shake": "parent", "billow": "top", "slosh": "bowl", **{k: "near_item" for k in FLAME_KINDS},
          "antenna_L": "bottom_right", "antenna_R": "bottom_left", "sniff": "center",
          **{k: "center" for k in SIGNAL_L_KINDS + SIGNAL_R_KINDS + SCREEN_KINDS},  # they only show and hide
          **{k: "center" for k in BUZZ_KINDS + STEAM_KINDS + PULSE_KINDS},
          **{k: "center" for k in SPARKLE_KINDS + RIPPLE_KINDS + BUBBLE_KINDS + GLINT_KINDS
             + POWER_KINDS + RAIN_KINDS + TWINKLE_KINDS + DRIP_KINDS}}
SPARKLE_FILL = "#FFE45C"
# sparkles around the far end: (angle from the outward direction in degrees, distance, size) in canvas px
SPARKLE_SPOTS = ((-65, 40, 16), (5, 46, 12), (70, 38, 14))
RIPPLE_STROKE, RIPPLE_RADIUS, RIPPLE_WIDTH = "#FFFFFF", 26, 3
# bubbles out of the muzzle: (dx, dy, radius) each, canvas px
BUBBLE_SPOTS = ((0, 0, 9), (-3, 4, 6.5), (2, -3, 11), (-2, -2, 7.5))
BUBBLE_FILL, BUBBLE_EDGE = "#D6F0FF", "#FFFFFF"
# the glint: a white capsule on a line, travelling GLINT_TRAVEL either way of its middle (faceitem012's
# line is 157 px long: the tracks are shared by every item, so the travel is set for it)
GLINT_WIDTH, GLINT_TRAVEL = 20, 62
GLINT_PASS = 24  # frames the glint takes across (seen); the rest of the period it goes back unseen
POWER_COLOR, POWER_HEIGHT, POWER_STROKE = "#FFFFFF", 11, 2  # seven-segment digits
RAIN_COLOR, RAIN_LENGTH, RAIN_FALL, RAIN_WIDTH = "#8FD3FF", 18, 48, 4
RAIN_EDGE, RAIN_EDGE_WIDTH = "#3D8BD9", 6.5  # a blue edge round a light core: seen on any background
# over the canopy's sloping sides (0 left .. 1 right): its top reaches the canvas's, so only there
# is the whole fall in the picture
RAIN_XS = (0.06, 0.14, 0.22, 0.8, 0.9)
FLAME_COLORS = ("#FF8A1F", "#FFD93B")  # outer, inner
SIGNAL_COLOR, SIGNAL_WIDTH, SIGNAL_RADII, SIGNAL_SPAN = "#FFD54A", 3, (9, 16), 45  # arcs about a tip, ± degrees
# an old TV filmed: a dark band rolling up its screen. SCREEN_ROLL is how far it goes (canvas px): the
# tracks are shared by every item, so it is set for headwear007's screen (212 px tall)
SCREEN_BAND, SCREEN_MARGIN, SCREEN_INSET, SCREEN_ROLL = 24, 8, 0.06, 170
FLAME_SIZES = ((0.7, 1.7), (0.4, 1.1))  # (width, length) times the nozzle's width: outer, inner
DRIP_WIDTH, DRIP_HEIGHT = 7, 10
DRIP_XS = (0.3, 0.55, 0.78)  # under the cloud (0 left .. 1 right)
# an item whose parts all move hangs them on its slot's usual bone (headitem: only when a headitem part made it)
# (faceitem: the features, as glasses go where the eyes go when the head turns: auto_rig.FEATURES_BONE)
SLOT_PARENT = {"bditem": "root", "bddeco": "root", "headwear": "head", "faceitem": "features", "headitem": "headitem"}
FAN_SWAY = 5  # degrees each way: a fan waved gently from the hand
SHAKE_TURN = 8  # degrees each way: a sword shaken up and down
BILLOW = (3, 1.5)  # % wider, % shorter: a cape filling with wind
SLOSH = (3.5, 1)  # degrees: the swing once a second, a ripple twice a second
SNIFF = (18, 12, 2.5)  # a sniff at its height: % wider, % flatter, px lifted
SNIFF_STARTS, SNIFF_LIFE = (1, 10), 7  # frames: two sniffs a second, each swelling and settling over 7
# a TV's antenna tuned: (frame, degrees the right rod turns in), held between the clicks
ANTENNA_KEYS = ((0, 0), (4, 0), (7, 6), (12, 6), (15, 12), (22, 12), (26, 0), (30, 0))
# the signal comes in while they hold: the inner arc at each hold, the outer one too at the last
SIGNAL_KEYS = (((0, 0), (8, 0), (9, 100), (11, 100), (12, 0), (16, 0), (17, 100), (21, 100), (22, 0), (30, 0)),
               ((0, 0), (18, 0), (19, 100), (21, 100), (22, 0), (30, 0)))
SCREEN_START, SCREEN_LIFE = 6, 45  # frames: the band rolls up over 1.5 s, gone by 51 (the shortest motion: 60)


def _roll(t):
    """(how far up 0..1, opacity) of the screen's band at frame t: fading in and out at the ends."""
    u = (t - SCREEN_START) / SCREEN_LIFE
    if not 0 <= u <= 1:
        return 0, 0
    return u, 100 * min(u / 0.15, 1) * min((1 - u) / 0.15, 1)
PULSE_GROW, PULSE_LIFE, PULSE_STARTS = 8, 16, (0, 4, 8, 12)  # % bigger; each ring 4 frames after the one inside
PERIOD = 30
# the kinds done once a motion (the guide's 2.3), not every PERIOD: a stored motion does them from its start, the
# engine each time the avatar starts to say a line (engine/core/src/accessory.rs). Back at rest by ONCE_FRAMES (the
# shortest motion); every other kind repeats every PERIOD (tests/test_engine_bundle.py holds both)
ONCE_KINDS = ("ear_L", "ear_R") + STEAM_KINDS + POWER_KINDS + FLAME_KINDS + SCREEN_KINDS
ONCE_FRAMES = 60
MID_X = 545 / 2  # the pipeline canvas's middle


# ---------------------------------------------------------------- an item's own moves (the studio's 아이템 tab)
# A kind of one item alone, made in the studio: u_<item>_<n>, its rule the parts it moves (ids, side, layer, hand,
# piece, as any drawn kind's) and "move", how: one of MOVES, its amount, the frames it moves over (within a PERIOD
# when it repeats, within ONCE_FRAMES when it is done once), how many times in them and where it turns. Its tracks
# are made from those numbers (custom_tracks): no code, and no other item shares them.
CUSTOM = re.compile(r"u_([A-Za-z]+\d+)_(\d{1,2})")
# type -> label, the most it may be (the guide's 2.5: a slight turn), its default, its unit, the pivot it starts with,
# the frames at the least each time it moves takes (the guide's 2.1: slow. A swing goes both ways in a time: in 11
# frames it crossed nearly three quarters of its swing in one; the code's own swing takes 30)
MOVES = {"swing": {"label": "흔들기", "max": 15, "default": 6, "unit": "°", "pivot": "bottom", "span": 20},
         "tilt": {"label": "까딱", "max": 15, "default": 8, "unit": "°", "pivot": "bottom", "span": 10},
         "float": {"label": "둥실", "max": 16, "default": 5, "unit": "px", "pivot": "center", "span": 10},
         "breathe": {"label": "숨쉬기", "max": 20, "default": 6, "unit": "%", "pivot": "bottom", "span": 10},
         "blink": {"label": "깜빡임", "max": 100, "default": 60, "unit": "%", "pivot": "center", "span": 10},
         "bounce": {"label": "통통", "max": 16, "default": 6, "unit": "px", "pivot": "bottom", "span": 12}}
MOVE_PIVOTS = ("center", "bottom", "top", "left", "right", "bottom_left", "bottom_right", "parent")
MOVE_KEYS = ("type", "amount", "from", "to", "count", "once", "pivot", "reverse")
MOVE_COUNTS = (1, 3)
_OVERRIDE = contextvars.ContextVar("accessory_override", default=None)


def load(path=None):
    """The settings: ACCESSORY_PARTS (the version folder's, else git's), with the items an `overridden` block sets in their place (the
    studio's preview of settings not saved). An item whose rules are empty has none."""
    path = Path(path or ACCESSORY_PARTS)
    config = json.loads(path.read_text()) if path.exists() else {}
    override = _OVERRIDE.get()
    if override:
        config = {item: rules for item, rules in {**config, **override}.items() if rules}
    return config


@contextlib.contextmanager
def overridden(rules_by_item):
    """Within the block (this thread alone), load() gives these items' rules ({item: rules}, {} for none) in place of
    the file's: the item rigged and moved as its settings would be once saved."""
    token = _OVERRIDE.set(dict(rules_by_item))
    try:
        yield
    finally:
        _OVERRIDE.reset(token)


def is_custom(kind, item=None):
    """Is the kind an item's own move (u_<item>_<n>), of `item` when it is given?"""
    m = CUSTOM.fullmatch(kind)
    return m is not None and (item is None or m.group(1) == item)


def custom_rule(kind):
    """The rule of an item's own kind as load() gives it, {} when there is none."""
    m = CUSTOM.fullmatch(kind)
    return load().get(m.group(1), {}).get(kind, {}) if m else {}


def clean_move(move, fixes, where=""):
    """An item's own move (MOVES) within its rules, each change said in `fixes` (Korean): the amount within 0..max,
    the frames within the PERIOD (or ONCE_FRAMES when done once) and at least the type's span a time, the count within
    MOVE_COUNTS. Absent fields take their defaults; "reverse" turns it the other way (a pair's other side, as flap_R
    is flap_L's), moves it down, shrinks it. ValueError (Korean) for one that is no move: not an object, a
    type or a pivot not known, a field not known, a number that is none."""
    if not isinstance(move, dict):
        raise ValueError(f"{where}움직임은 객체여야 합니다")
    unknown = [k for k in move if k not in MOVE_KEYS]
    if unknown:
        raise ValueError(f"{where}모르는 항목: {', '.join(map(str, unknown))}")
    kind = move.get("type")
    if kind not in MOVES:
        raise ValueError(f"{where}움직임 종류는 {', '.join(MOVES)} 중 하나여야 합니다")
    spec = MOVES[kind]
    once, reverse = move.get("once", False), move.get("reverse", False)
    if not isinstance(once, bool) or not isinstance(reverse, bool):
        raise ValueError(f"{where}once와 reverse는 true 또는 false여야 합니다")
    pivot = move.get("pivot", spec["pivot"])
    if pivot not in MOVE_PIVOTS:
        raise ValueError(f"{where}기준점은 {', '.join(MOVE_PIVOTS)} 중 하나여야 합니다")
    end = ONCE_FRAMES if once else PERIOD
    numbers = {}
    for key, default, whole in (("amount", spec["default"], False), ("from", 4 if once else 0, True),
                                ("to", 40 if once else 20, True), ("count", 1, True)):
        v = move.get(key, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
                or (whole and v != int(v)):
            raise ValueError(f"{where}{key}는 {'정수' if whole else '숫자'}여야 합니다")
        numbers[key] = int(v) if whole else round(float(v), 2)

    def cut(key, lo, hi, what):
        v = numbers[key]
        if not lo <= v <= hi:
            numbers[key] = min(max(v, lo), hi)
            fixes.append(f"{where}{what}: {v} → {numbers[key]} ({lo}~{hi})")
    cut("amount", 0, spec["max"], f"세기({spec['unit']})")
    cut("count", *MOVE_COUNTS, "횟수")
    span = spec["span"]
    cut("from", 0, end - span, "시작 프레임")
    cut("to", numbers["from"] + span, end, "끝 프레임")
    most = (numbers["to"] - numbers["from"]) // span
    if numbers["count"] > most:
        fixes.append(f"{where}횟수: {numbers['count']} → {most} (한 번에 {span}프레임 이상)")
        numbers["count"] = most
    if isinstance(numbers["amount"], float) and numbers["amount"].is_integer():
        numbers["amount"] = int(numbers["amount"])
    return {"type": kind, **numbers, "once": once, "pivot": pivot, "reverse": reverse}


def _bump(u):
    return math.sin(math.pi * u) ** 2  # 0 -> 1 -> 0, still at both ends


SWING_PEAK = max(math.sin(2 * math.pi * u) * math.sin(math.pi * u) for u in np.linspace(0, 1, 2001))


def _shape(kind, u):
    """The move's unit curve at u (0..1 of one time): 0 at both ends."""
    if kind == "swing":  # to one side and the other, eased in and out
        return math.sin(2 * math.pi * u) * math.sin(math.pi * u) / SWING_PEAK
    if kind == "bounce":  # up and down, then a small one
        return math.sin(math.pi * u / 0.65) if u < 0.65 else 0.3 * math.sin(math.pi * (u - 0.65) / 0.35)
    return _bump(u)


def move_value(move, t):
    """The cleaned move's unit value at frame t (0 at rest): repeating every PERIOD, or once over ONCE_FRAMES."""
    if move["once"]:
        if t > ONCE_FRAMES:
            return 0.0
    else:
        t = t % PERIOD
    if not move["from"] <= t <= move["to"]:
        return 0.0
    u = (t - move["from"]) / (move["to"] - move["from"]) * move["count"]
    return _shape(move["type"], u - math.floor(u)) if u < move["count"] else 0.0


def custom_tracks(frames):
    """({acc_<kind>: BoneMotion}, {acc_<kind>: opacity Track}) of the items' own moves (load()) over frames."""
    bones, opacity = {}, {}
    for item, rules in load().items():
        for kind, rule in rules.items():
            if not is_custom(kind, item) or not isinstance(rule.get("move"), dict):
                continue
            move = clean_move(rule["move"], [])
            a, bone = move["amount"] * (-1 if move["reverse"] else 1), f"acc_{kind}"
            v = lambda t, m=move: move_value(m, t)  # noqa: E731
            if move["type"] in ("swing", "tilt"):  # (a tilt: one way and back, as flap_L lifts a wing)
                bones[bone] = BoneMotion(rotate=Track.sampled(lambda t: a * v(t), frames, 1))
            elif move["type"] in ("float", "bounce"):
                bones[bone] = BoneMotion(translate=Track.sampled(lambda t: [0, -a * v(t)], frames, 1))
            elif move["type"] == "breathe":
                bones[bone] = BoneMotion(scale=Track.sampled(lambda t: [100 + a * v(t)] * 2, frames, 1))
            else:  # blink: it only fades
                bones[bone] = BoneMotion()
                opacity[bone] = Track.sampled(lambda t: 100 - abs(a) * v(t), frames, 1)
    return bones, opacity


def once_kinds():
    """The kinds done once a motion: ONCE_KINDS and the items' own moves done once."""
    return ONCE_KINDS + tuple(kind for item, rules in load().items() for kind, rule in rules.items()
                              if is_custom(kind, item) and isinstance(rule.get("move"), dict)
                              and rule["move"].get("once") is True)


def pivot_rule(kind):
    """Where the kind's bone turns (PIVOTS; an item's own move: its pivot)."""
    if kind in PIVOTS:
        return PIVOTS[kind]
    move = custom_rule(kind).get("move")
    return move.get("pivot", MOVES.get(move.get("type"), {}).get("pivot", "center")) if isinstance(move, dict) \
        else "center"


def _slot_of(catalog, item):
    return next((s for s, spec in catalog.slots.items() if any(i.get("id") == item for i in spec.get("items", []))), None)


def errors(config, catalog):
    """What is wrong with the accessory settings (empty: nothing)."""
    from catalog_scene import FRAME
    from svg_flatten import flatten
    msgs = []
    for item, parts in config.items():
        slot = _slot_of(catalog, item)
        if not slot:
            msgs.append(f"{item!r} is not a catalog item")
            continue
        layers = {l.layer_key: flatten(l.svg.read_text(), 1.0, frame=FRAME)[0] for l in catalog.item_layers(slot, item)}
        drawn = set(parts) - set(GENERATED)
        for kind, rule in parts.items():
            if kind in TRACK_KINDS:
                if rule or slot != "bditem":
                    msgs.append(f"{item}.{kind}: takes no settings ({{}}) and is for back items (bditem) only")
                continue
            if kind in GENERATED:
                if "around" in rule and rule["around"] not in drawn:
                    msgs.append(f"{item}.{kind}: around must be another kind of the item")
                if rule.get("layer") not in layers:
                    msgs.append(f"{item}.{kind}: layer must be one of {', '.join(layers)}")
                    continue
                ids = rule.get("from", []) + rule.get("of", [])
            elif is_custom(kind):
                if not is_custom(kind, item):
                    msgs.append(f"{item}.{kind}: an item's own kind is named u_{item}_<n>")
                    continue
                try:
                    fixes = []
                    clean_move(rule.get("move"), fixes)
                    if fixes:
                        msgs.append(f"{item}.{kind}: move out of its limits ({'; '.join(fixes)})")
                except ValueError as e:
                    msgs.append(f"{item}.{kind}: {e}")
                ids = rule.get("ids") or [""]
            elif kind not in KINDS or any(kind in ks for ks in GENERATED.values()):
                msgs.append(f"{item}: {kind!r} is not a kind ({', '.join(KINDS)})")
                continue
            else:
                ids = rule.get("ids") or [""]
            if rule.get("side") not in (None, "L", "R") or rule.get("hand") not in (None, "L", "R"):
                msgs.append(f"{item}.{kind}: side and hand must be L or R")
                continue
            chains = [set(p.get("ids") or []) for key, ps in layers.items()
                      if rule.get("layer", key) == key for p in ps]
            missing = [i for i in ids if not any(i in c for c in chains)]
            if missing:
                msgs.append(f"{item}.{kind}: no element {', '.join(map(repr, missing))}")
    return msgs


def subpaths(path):
    """The path split into one path per subpath (flattened d: every subpath starts with an absolute M)."""
    return [{**path, "d": d} for d in re.split(r"(?=M)", path["d"]) if d.strip()]


def _cut(path, x):
    """A closed subpath across the vertical line x as its two halves either side (closed by the
    line); one that does not cross it, or crosses it other than twice, as it is."""
    from svgpathtools import Line, Path as SvgPath, parse_path
    shape = parse_path(path["d"])
    x0, x1, y0, y1 = shape.bbox()
    if not x0 + 1e-3 < x < x1 - 1e-3:  # a half already cut ends on the line (to rounding)
        return [path]
    cutter = Line(complex(x, y0 - 1), complex(x, y1 + 1))
    hits = []
    for i, seg in enumerate(shape):
        for t, _ in seg.intersect(cutter):
            T = shape.t2T(i, t)
            if all(abs(shape.point(T) - shape.point(h)) > 1e-6 for h in hits):  # a vertex: once
                hits.append(T)
    if len(hits) != 2:
        return [path]
    a, b = sorted(hits)
    between = list(shape.cropped(a, b))
    around = (list(shape.cropped(b, 1)) if b < 1 else []) + (list(shape.cropped(0, a)) if a > 0 else [])
    return [{**path, "d": SvgPath(*segs).d() + "Z"} for segs in (between, around)]  # Z: along the cut


def _center_x(path):
    pts = np.concatenate([bezier_points(b)[:, 0] for b in parse_d(path["d"])])
    return (pts[:, 0].min() + pts[:, 0].max()) / 2


def _star4_d(cx, cy, r, inner=0.28):
    pts = [(cx + (r if k % 2 == 0 else r * inner) * math.cos(math.radians(-90 + 45 * k)),
            cy + (r if k % 2 == 0 else r * inner) * math.sin(math.radians(-90 + 45 * k))) for k in range(8)]
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z"


def _far_end(paths, hands, origin_paths=None):
    """(far end, unit vector from it back inward): the point of `paths` farthest from the
    origin: the center of origin_paths, else the hand nearest the paths."""
    def points(ps):
        return np.concatenate([bezier_points(b)[:, 0] for p in ps for b in parse_d(p["d"])])
    pts = points(paths)
    if origin_paths:
        o = points(origin_paths)
        origin = (o.min(axis=0) + o.max(axis=0)) / 2
    else:
        origin = min((np.asarray(h, float) for h in hands.values()),
                     key=lambda h: np.linalg.norm(pts - h, axis=1).min())
    far = pts[np.argmax(np.linalg.norm(pts - origin, axis=1))]
    return far, (origin - far) / np.linalg.norm(origin - far)


def sparkle_paths(paths, hands, origin_paths=None):
    """SPARKLES four-pointed stars around the far end of `paths`."""
    far, inward = _far_end(paths, hands, origin_paths)
    center = far + 22 * inward  # about the middle of the wand's head
    out = []
    for n, (deg, dist, size) in enumerate(SPARKLE_SPOTS, 1):
        a = math.radians(deg)
        rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        x, y = center + dist * (rot @ -inward)
        out.append((n, [{"d": _star4_d(x, y, size), "fill": SPARKLE_FILL, "ids": [f"sparkle_{n}"],
                         "element_id": f"sparkle_{n}", "color_id": None}]))
    return out


def ripple_paths(paths, hands, origin_paths=None):
    """RIPPLES rings (drawn in one place, spreading in turn) at the far end of `paths`."""
    far, inward = _far_end(paths, hands, origin_paths)
    d = _circle_d(*(far + 12 * inward), RIPPLE_RADIUS)
    return [(n, [{"d": d, "fill": "none", "stroke": RIPPLE_STROKE, "stroke-width": RIPPLE_WIDTH,
                  "ids": [f"ripple_{n}"], "element_id": f"ripple_{n}", "color_id": None}])
            for n in range(1, RIPPLES + 1)]


def _circle_d(x, y, r):
    return _ellipse_d(x, y, r, r)


def _ellipse_d(x, y, rx, ry):
    kx, ky = 0.5523 * rx, 0.5523 * ry
    return (f"M{x:.2f} {y - ry:.2f}C{x + kx:.2f} {y - ry:.2f} {x + rx:.2f} {y - ky:.2f} {x + rx:.2f} {y:.2f}"
            f"C{x + rx:.2f} {y + ky:.2f} {x + kx:.2f} {y + ry:.2f} {x:.2f} {y + ry:.2f}"
            f"C{x - kx:.2f} {y + ry:.2f} {x - rx:.2f} {y + ky:.2f} {x - rx:.2f} {y:.2f}"
            f"C{x - rx:.2f} {y - ky:.2f} {x - kx:.2f} {y - ry:.2f} {x:.2f} {y - ry:.2f}Z")


def bubble_paths(paths, hands, origin_paths=None):
    """BUBBLES soap bubbles (a pale disc with a white rim and a glint) just out of the muzzle: the
    far end of `paths`. They start there and float away (tracks)."""
    far, inward = _far_end(paths, hands, origin_paths)
    x0, y0 = far - 8 * inward
    out = []
    for n, (dx, dy, r) in enumerate(BUBBLE_SPOTS, 1):
        x, y = x0 + dx, y0 + dy
        ids = {"ids": [f"bubble_{n}"], "element_id": f"bubble_{n}", "color_id": None}
        out.append((n, [{"d": _circle_d(x, y, r), "fill": BUBBLE_FILL, "fill-opacity": 0.35,
                         "stroke": BUBBLE_EDGE, "stroke-width": 1.8, **ids},
                        {"d": _circle_d(x - 0.4 * r, y - 0.4 * r, 0.22 * r), "fill": BUBBLE_EDGE, **ids}]))
    return out


def _bbox(paths):
    pts = np.concatenate([bezier_points(b)[:, 0] for p in paths for b in parse_d(p["d"])])
    return (*pts.min(axis=0), *pts.max(axis=0))


def glint_paths(paths, hands, origin_paths=None):
    """A white oval in the middle of the line `paths` (it travels along it)."""
    x0, y0, x1, y1 = _bbox(paths)
    d = _ellipse_d((x0 + x1) / 2, (y0 + y1) / 2, GLINT_WIDTH / 2, (y1 - y0) * 0.35)
    return [(1, [{"d": d, "fill": "#FFFFFF", "fill-opacity": 0.85, "ids": ["glint_1"], "element_id": "glint_1",
                  "color_id": None}])]


# seven segments (a..g) as lines in a 0..1 x 0..2 cell
SEGMENTS = {"a": ((0, 0), (1, 0)), "b": ((1, 0), (1, 1)), "c": ((1, 1), (1, 2)), "d": ((0, 2), (1, 2)),
            "e": ((0, 1), (0, 2)), "f": ((0, 0), (0, 1)), "g": ((0, 1), (1, 1))}
DIGITS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc",
          "7": "abc", "8": "abcdefg", "9": "abcdfg"}


def _digits_d(text, right, top, height):
    """Seven-segment digits right-aligned at `right` (canvas px)."""
    s, gap = height / 2, height * 0.3
    x, ds = right - len(text) * (s + gap) + gap, []
    for ch in text:
        for seg in DIGITS[ch]:
            (ax, ay), (bx, by) = SEGMENTS[seg]
            ds.append(f"M{x + ax * s:.2f} {top + ay * s:.2f}L{x + bx * s:.2f} {top + by * s:.2f}")
        x += s + gap
    return "".join(ds)


def power_paths(paths, hands, origin_paths=None):
    """A scouter's readings, one part each, at the top right of the lens `paths`."""
    x0, y0, x1, y1 = _bbox(paths)
    right, top = x1 - 0.08 * (x1 - x0), y0 + 0.12 * (y1 - y0)  # clear of the lens's own marks at its top left
    return [(n, [{"d": _digits_d(text, right, top, POWER_HEIGHT), "fill": "none", "stroke": POWER_COLOR,
                  "stroke-width": POWER_STROKE, "stroke-linecap": "round", "stroke-linejoin": "round",
                  "ids": [f"power_{n}"], "element_id": f"power_{n}", "color_id": None}])
            for n, text in enumerate(POWER_READINGS, 1)]


def _top_y(paths, x):
    """The top of the shape `paths` at x (sampled along its outline)."""
    from svgpathtools import parse_path
    ys = [pt.imag for p in paths for seg in parse_path(p["d"]) for pt in (seg.point(t) for t in np.linspace(0, 1, 40))
          if abs(pt.real - x) < 3]
    return min(ys)


def rain_paths(paths, hands, origin_paths=None):
    """RAINDROPS streaks above the canopy `paths`, each RAIN_FALL above where it lands."""
    x0, _, x1, _ = _bbox(paths)
    out = []
    for n, f in enumerate(RAIN_XS, 1):
        x = x0 + f * (x1 - x0)
        bottom = _top_y(paths, x) - RAIN_FALL - 2
        streak = {"d": f"M{x:.2f} {bottom - RAIN_LENGTH:.2f}L{x:.2f} {bottom:.2f}", "fill": "none",
                  "stroke-linecap": "round", "ids": [f"rain_{n}"], "element_id": f"rain_{n}", "color_id": None}
        out.append((n, [{**streak, "stroke": RAIN_EDGE, "stroke-width": RAIN_EDGE_WIDTH},
                        {**streak, "stroke": "#FFFFFF", "stroke-width": RAIN_WIDTH - 1}]))
    return out


def _outline(paths, n=24):
    """Points along the outline of `paths` (canvas px)."""
    from svgpathtools import parse_path
    return np.array([[pt.real, pt.imag] for p in paths for seg in parse_path(p["d"])
                     for pt in (seg.point(t) for t in np.linspace(0, 1, n))])


def _flame_d(base, u, width, length):
    """A flame from `base` along the unit vector u: as wide as width there, coming to a point."""
    n, h = np.array([-u[1], u[0]]), width / 2
    a, b, tip = base + n * h, base - n * h, base + u * length
    f = lambda p: f"{p[0]:.2f} {p[1]:.2f}"  # noqa: E731
    return (f"M{f(a)}C{f(a + u * length * 0.45)} {f(tip - u * length * 0.2 + n * h * 0.35)} {f(tip)}"
            f"C{f(tip - u * length * 0.2 - n * h * 0.35)} {f(b + u * length * 0.45)} {f(b)}Z")


def flame_paths(paths, hands, origin_paths=None):
    """Flames (outer, inner) out of the end of `paths` farthest from origin_paths: a rocket's
    nozzle, away from its nose. They start a little inside it, so they grow out of it."""
    pts = _outline(paths)
    o = _outline(origin_paths) if origin_paths else pts
    axis = (pts.min(0) + pts.max(0)) / 2 - (o.min(0) + o.max(0)) / 2
    u = axis / np.linalg.norm(axis)
    along = pts @ u
    face = pts[along >= along.max() - 2]  # the end's outline
    across = face @ np.array([-u[1], u[0]])
    nozzle = across.max() - across.min()
    base = face.mean(axis=0) - 2 * u
    return [(i, [{"d": _flame_d(base, u, w * nozzle, l * nozzle), "fill": color,
                  "ids": [f"flame_{i}"], "element_id": f"flame_{i}", "color_id": None}])
            for i, ((w, l), color) in enumerate(zip(FLAME_SIZES, FLAME_COLORS), 1)]


def _arc_d(c, r, a, b):
    """An arc of radius r about c from angle a to b (radians, under 180 degrees) as one cubic."""
    k = 4 / 3 * math.tan((b - a) / 4) * r
    p0, p3 = c + r * np.array([math.cos(a), math.sin(a)]), c + r * np.array([math.cos(b), math.sin(b)])
    p1, p2 = p0 + k * np.array([-math.sin(a), math.cos(a)]), p3 - k * np.array([-math.sin(b), math.cos(b)])
    f = lambda p: f"{p[0]:.2f} {p[1]:.2f}"  # noqa: E731
    return f"M{f(p0)}C{f(p1)} {f(p2)} {f(p3)}"


def signal_paths(paths, hands, origin_paths=None):
    """Radio-wave arcs (inner, outer) about the far end of `paths` from origin_paths (an antenna's
    tip, away from its foot), facing outward."""
    far, inward = _far_end(paths, hands, origin_paths)
    a = math.atan2(-inward[1], -inward[0])
    span = math.radians(SIGNAL_SPAN)
    return [(n, [{"d": _arc_d(far + 2 * inward, r, a - span, a + span), "fill": "none", "stroke": SIGNAL_COLOR,
                  "stroke-width": SIGNAL_WIDTH, "stroke-linecap": "round",
                  "ids": [f"signal_{n}"], "element_id": f"signal_{n}", "color_id": None}])
            for n, r in enumerate(SIGNAL_RADII, 1)]


def screen_paths(paths, hands, origin_paths=None):
    """A dark band across the bottom of the screen `paths` (it rolls up it: tracks), clear of its
    corners, soft at its edges: a darker core between two fainter strips."""
    x0, y0, x1, y1 = _bbox(paths)
    left, right = x0 + SCREEN_INSET * (x1 - x0), x1 - SCREEN_INSET * (x1 - x0)
    top = y1 - SCREEN_MARGIN - SCREEN_BAND
    strips = ((0, 0.25, 0.12), (0.25, 0.75, 0.28), (0.75, 1, 0.12))  # (from, to) of the band's height, opacity
    return [(1, [{"d": f"M{left:.2f} {top + a * SCREEN_BAND:.2f}H{right:.2f}V{top + b * SCREEN_BAND:.2f}H{left:.2f}Z",
                  "fill": "#000000", "fill-opacity": o, "ids": ["screen_1"], "element_id": "screen_1",
                  "color_id": None} for a, b, o in strips])]


def _bottom_y(paths, x):
    """The bottom of the shape `paths` at x (sampled along its outline)."""
    from svgpathtools import parse_path
    ys = [pt.imag for p in paths for seg in parse_path(p["d"]) for pt in (seg.point(t) for t in np.linspace(0, 1, 40))
          if abs(pt.real - x) < 3]
    return max(ys)


def _drop_d(x, top, w=DRIP_WIDTH, h=DRIP_HEIGHT):
    """A raindrop: pointed at the top, round at the bottom."""
    r = w / 2
    cy, k, mid = top + h - r, 0.5523 * r, top + (h - 2 * r) / 2
    return (f"M{x:.2f} {top:.2f}C{x + 0.2 * r:.2f} {mid:.2f} {x + r:.2f} {cy - 0.6 * r:.2f} {x + r:.2f} {cy:.2f}"
            f"C{x + r:.2f} {cy + k:.2f} {x + k:.2f} {cy + r:.2f} {x:.2f} {cy + r:.2f}"
            f"C{x - k:.2f} {cy + r:.2f} {x - r:.2f} {cy + k:.2f} {x - r:.2f} {cy:.2f}"
            f"C{x - r:.2f} {cy - 0.6 * r:.2f} {x - 0.2 * r:.2f} {mid:.2f} {x:.2f} {top:.2f}Z")


def drip_paths(paths, hands, origin_paths=None):
    """DRIPS raindrops just under the cloud `paths` (they fall from there: tracks)."""
    x0, _, x1, _ = _bbox(paths)
    out = []
    for n, f in enumerate(DRIP_XS, 1):
        x = x0 + f * (x1 - x0)
        out.append((n, [{"d": _drop_d(x, _bottom_y(paths, x) + 2), "fill": RAIN_COLOR,
                         "ids": [f"drip_{n}"], "element_id": f"drip_{n}", "color_id": None}]))
    return out


GENERATORS = {"sparkle": sparkle_paths, "ripple": ripple_paths, "bubble": bubble_paths,
              "glint": glint_paths, "power": power_paths, "rain": rain_paths, "drip": drip_paths,
              "flame": flame_paths, "signal_L": signal_paths, "signal_R": signal_paths, "screen": screen_paths}


def rule_of(rules, kind):
    """The item's rule a kind comes from (sparkle_2 -> the "sparkle" rule)."""
    return next((rules[g] for g, ks in GENERATED.items() if kind in ks and g in rules), rules.get(kind, {}))


def split(paths, rules, layer_key, mid_x=MID_X, hands=None):
    """A layer's paths as [(part name, kind or None, paths)] by the item's rules, in drawing order:
    runs of consecutive paths of one part. The item's own part keeps the layer's name, a moving
    part is <layerKey>_<kind>; a part that comes back after another gets _2, _3 ...
    With hands ({side: (x, y)}), a GENERATED rule for the layer adds its shapes in front."""
    pieces = []
    for p in paths:
        chain = set(p.get("ids") or [])
        pending = [p]
        for kind, rule in rules.items():
            if kind in GENERATED or kind in TRACK_KINDS or rule.get("layer", layer_key) != layer_key \
                    or not chain & set(rule["ids"]):
                continue
            if "piece" in rule:  # the n-th shape of the element from the left (counted in the whole element)
                whole = subpaths(p)
                d = sorted(whole, key=_center_x)[rule["piece"] - 1]["d"]
                subs = [x for q in pending for x in subpaths(q)]
                pieces += [(kind, x) for x in subs if x["d"] == d]
                pending = [x for x in subs if x["d"] != d]
                continue
            if "side" not in rule:
                pieces += [(kind, q) for q in pending]
                pending = []
                break
            keep = []
            for q in pending:
                for s in (x for sub in subpaths(q) for x in (_cut(sub, mid_x) if rule.get("cut") else [sub])):
                    if ("L" if _center_x(s) < mid_x else "R") == rule["side"]:
                        pieces.append((kind, s))
                    else:
                        keep.append(s)
            pending = keep
        pieces += [(None, q) for q in pending]
    runs = []
    for kind, q in pieces:
        if runs and runs[-1][0] == kind:
            runs[-1][1].append(q)
        else:
            runs.append((kind, [q]))
    for gen, rule in rules.items():  # shapes the item does not have, in front of the layer
        if hands and gen in GENERATED and rule["layer"] == layer_key:
            around = [q for kind, q in pieces if kind == rule["around"]] if "around" in rule else \
                [q for q in paths if set(q.get("ids") or []) & set(rule["of"])] if "of" in rule else paths
            origin = [q for q in paths if set(q.get("ids") or []) & set(rule.get("from", []))]
            runs += [(f"{gen}_{n}", qs) for n, qs in GENERATORS[gen](around, hands, origin)] if around else []
    out, count = [], {}
    for kind, ps in runs:
        base = layer_key if kind is None else f"{layer_key}_{kind}"
        count[base] = count.get(base, 0) + 1
        out.append((base if count[base] == 1 else f"{base}_{count[base]}", kind, ps))
    return out


def pivot(kind, mask):
    """Where the kind's bone turns: from the bounding box of its parts' shape (canvas px)."""
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())
    rule = pivot_rule(kind)  # "parent": auto_rig uses the parent bone's pivot
    if rule == "right":
        return x1, (y0 + y1) / 2
    if rule == "left":
        return x0, (y0 + y1) / 2
    if rule == "bottom":
        return (x0 + x1) / 2, y1
    if rule == "top":
        return (x0 + x1) / 2, y0
    if rule == "bottom_right":  # a rod leaning out to the left, at its foot
        return x1, y1
    if rule == "bottom_left":
        return x0, y1
    if rule == "bowl":  # the center of the circle the shape's round bottom is an arc of (water in a flask)
        return (x0 + x1) / 2, y1 - (x1 - x0) / 2
    return (x0 + x1) / 2, (y0 + y1) / 2


def _repeat(keys, frames, period=PERIOD):
    """One period's keys [(t, value)] repeated over frames (t = 0 .. period)."""
    out = []
    for start in range(0, frames, period):
        for t, v in keys:
            if start + t <= frames and not (out and out[-1][0] == start + t):
                out.append((start + t, v))
    return Track(out, [LINEAR] * (len(out) - 1))


def tracks(frames):
    """{acc_<kind>: BoneMotion}: the secondary motions over frames (a multiple of PERIOD)."""
    wave = lambda t, period: math.sin(2 * math.pi * t / period)  # noqa: E731
    flap = lambda t: 14 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 30))  # noqa: E731  up to 14 deg, once a second

    def flicker(t):
        s = wave(t, 10)
        return [100 - 4 * s, 100 + (10 if s > 0 else 6) * s]

    return {
        **custom_tracks(frames)[0],  # (the items' own moves: kinds of their own names)
        "acc_flap_L": BoneMotion(rotate=Track.sampled(lambda t: flap(t), frames, 1)),   # left wing up: clockwise
        "acc_flap_R": BoneMotion(rotate=Track.sampled(lambda t: -flap(t), frames, 1)),
        # each ear once, slowly, outward (eased), then still to the end of the motion (not every PERIOD)
        "acc_ear_L": BoneMotion(rotate=Track([(0, 0), (4, 0), (12, -12), (20, 0), (frames, 0)])),
        "acc_ear_R": BoneMotion(rotate=Track([(0, 0), (24, 0), (32, 12), (40, 0), (frames, 0)])),
        "acc_spin": BoneMotion(rotate=Track([(t, 12 * t) for t in range(0, frames + 1, PERIOD)],
                                            [LINEAR] * (frames // PERIOD))),  # a turn a second
        "acc_flash": BoneMotion(scale=_repeat([(0, [100, 100]), (1, [125, 125]), (3, [100, 100]), (15, [100, 100])],
                                              frames, 15)),
        "acc_flicker": BoneMotion(scale=Track.sampled(flicker, frames, 1)),
        "acc_swing": BoneMotion(rotate=Track.sampled(lambda t: 12 * wave(t, 30), frames, 1)),  # to and fro a second
        # sparkles: hidden at rest, each pops up and fades in turn, 10 frames apart
        **{f"acc_{k}": BoneMotion(scale=_repeat([(0, [0, 0]), (o, [0, 0]), (o + 4, [115, 115]), (o + 6, [100, 100]),
                                                 (o + 10, [0, 0]), (30, [0, 0])], frames))
           for k, o in zip(SPARKLE_KINDS, range(0, PERIOD, PERIOD // SPARKLES))},
        "acc_whirl": BoneMotion(rotate=Track([(t, 24 * t) for t in range(0, frames + 1, 15)],
                                             [LINEAR] * (frames // 15))),  # a turn every half second
        # lifted and brought down on the other hand twice, then a rest (the part is left of the hand holding it)
        "acc_tap": BoneMotion(rotate=_repeat([(0, 0), (4, 9), (7, -1.5), (9, 0), (12, 7), (15, -1.5), (17, 0), (30, 0)],
                                             frames)),
        # ripples: each spreads from small and fades out (opacity: ripple_opacity), in turn
        **{f"acc_{k}": BoneMotion(scale=_repeat(([(0, [40, 40])] if o else []) + [
            (o, [40, 40]), (o + RIPPLE_LIFE, [140, 140]), (o + RIPPLE_LIFE + 1, [40, 40]), (30, [40, 40])], frames))
           for k, o in zip(RIPPLE_KINDS, RIPPLE_STARTS)},
        # a light swish from the hand: raised back, brought down past rest, settling (the blade left of the hand)
        "acc_slash": BoneMotion(rotate=_repeat([(0, 0), (7, 10), (12, -12), (18, -8), (24, 0), (30, 0)], frames)),
        # bubbles: a burst, each floats up and away from the muzzle, growing, and pops; then a rest
        **{f"acc_{k}": BoneMotion(translate=Track.sampled(lambda t, o=o: _bubble(t, o)[0], frames, 1),
                                  scale=Track.sampled(lambda t, o=o: _bubble(t, o)[1], frames, 1))
           for k, o in zip(BUBBLE_KINDS, BUBBLE_STARTS)},
        # the glint sweeps slowly across the line, then goes back unseen (opacity), once a second
        "acc_glint_1": BoneMotion(translate=Track.sampled(lambda t: [_glint_x(t), 0], frames, 1)),
        # stars twinkling in turn: a dip, a flare with a little turn, back
        **{f"acc_{k}": BoneMotion(scale=_repeat(([(0, [100, 100])] if o else []) + [
            (o, [100, 100]), (o + 3, [70, 70]), (o + 6, [118, 118]), (o + 10, [100, 100]), (30, [100, 100])], frames),
            rotate=_repeat(([(0, 0)] if o else []) + [(o, 0), (o + 6, TWINKLE_TURN), (o + 10, 0), (30, 0)], frames))
           for k, o in zip(TWINKLE_KINDS, TWINKLE_STARTS)},
        # a sprout / antennas swaying from their foot, once a second
        "acc_sway": BoneMotion(rotate=Track.sampled(lambda t: 6 * wave(t, 30), frames, 1)),
        # bobbing up and down
        "acc_float": BoneMotion(translate=Track.sampled(lambda t: [0, -5 * wave(t, 30)], frames, 1)),
        # squashed and stretched from its foot, twice a second
        "acc_jelly": BoneMotion(scale=Track.sampled(lambda t: [100 + 5 * wave(t, 15), 100 - 5 * wave(t, 15)],
                                                    frames, 1)),
        # a small quick rock, twice a second
        "acc_wiggle": BoneMotion(rotate=Track.sampled(lambda t: 4 * wave(t, 15), frames, 1)),
        # a fan waved gently from the hand holding it, once a second
        "acc_fan": BoneMotion(rotate=Track.sampled(lambda t: FAN_SWAY * wave(t, 30), frames, 1)),
        # a sword shaken up and down from the hand, twice a second, never still
        "acc_shake": BoneMotion(rotate=Track.sampled(lambda t: SHAKE_TURN * wave(t, 15), frames, 1)),
        # a cape filled by the wind from its top: wider as it gets shorter, slowly (once a second:
        # the slowest that loops in every motion)
        "acc_billow": BoneMotion(scale=Track.sampled(
            lambda t: [100 + BILLOW[0] * wave(t, 30), 100 - BILLOW[1] * wave(t, 30)], frames, 1)),
        # a TV antenna tuned like a machine: the right rod closes in click by click from its foot,
        # holding between, at an even speed, then back at once, once a second; the left one stays put
        "acc_antenna_L": BoneMotion(),
        "acc_antenna_R": BoneMotion(rotate=_repeat([(t, -v) for t, v in ANTENNA_KEYS], frames)),
        # a nose sniffing: two flares, wider, flatter and lifted a little, then a rest, once a second
        "acc_sniff": BoneMotion(
            scale=Track.sampled(lambda t: [100 + SNIFF[0] * _sniff(t), 100 - SNIFF[1] * _sniff(t)], frames, 1),
            translate=Track.sampled(lambda t: [0, -SNIFF[2] * _sniff(t)], frames, 1)),
        # the signal arcs only show and hide (opacity)
        **{f"acc_{k}": BoneMotion() for k in SIGNAL_L_KINDS + SIGNAL_R_KINDS},
        # a dark band rolling slowly up the screen, once a motion
        "acc_screen_1": BoneMotion(translate=Track.sampled(lambda t: [0, -SCREEN_ROLL * _roll(t)[0]], frames, 1)),
        # a rocket's engine: lit, burning with a flicker, going out; once a motion (still to its end)
        **{f"acc_{k}": BoneMotion(scale=Track.sampled(lambda t, ph=ph: [_flame(t, ph)] * 2, frames, 1))
           for k, ph in zip(FLAME_KINDS, (0, 2))},
        # water tilting to and fro in its flask, with a little ripple on top of the swing
        "acc_slosh": BoneMotion(rotate=Track.sampled(
            lambda t: SLOSH[0] * wave(t, 30) + SLOSH[1] * wave(t, 15), frames, 1)),
        # rings swelling in turn from the inner one out: a wave spreading, once a second
        **{f"acc_{k}": BoneMotion(scale=Track.sampled(lambda t, o=o: [_pulse(t, o)] * 2, frames, 1))
           for k, o in zip(PULSE_KINDS, PULSE_STARTS)},
        # flies: little loops of their own
        "acc_buzz_1": BoneMotion(translate=Track.sampled(lambda t: [7 * wave(t, 15), 4 * wave(t, 7.5)], frames, 1)),
        "acc_buzz_2": BoneMotion(translate=Track.sampled(lambda t: [-6 * wave(t, 10), 4 * wave(t, 5)], frames, 1)),
        # steam: a puff each, one after the other, rising slowly, swelling and thinning out; once a motion
        **{f"acc_{k}": BoneMotion(translate=Track.sampled(lambda t, o=o: [0, -STEAM_RISE * _steam(t, o)], frames, 1),
                                  scale=Track.sampled(lambda t, o=o: [100 + 12 * _steam(t, o)] * 2, frames, 1))
           for k, o in zip(STEAM_KINDS, STEAM_STARTS)},
        # the scouter's readings only show and hide (opacity)
        **{f"acc_{k}": BoneMotion() for k in POWER_KINDS},
        # raindrops falling onto the canopy in turn
        **{f"acc_{k}": BoneMotion(translate=Track.sampled(lambda t, o=o: [0, RAIN_FALL * _rain(t, o)[0]], frames, 1))
           for k, o in zip(RAIN_KINDS, RAIN_STARTS)},
        # raindrops from a cloud: a few fall in turn, then a rest
        **{f"acc_{k}": BoneMotion(translate=Track.sampled(lambda t, o=o: [0, DRIP_FALL * _drip(t, o)[0]], frames, 1))
           for k, o in zip(DRIP_KINDS, DRIP_STARTS)},
    }


RIPPLE_LIFE, RIPPLE_STARTS = 14, (0, 15)
BUBBLE_LIFE, BUBBLE_STARTS = 14, (0, 3, 6, 9)  # all out by frame 23, then a rest to the period's end
TWINKLE_STARTS, TWINKLE_TURN = (0, 15, 7, 20), 3  # degrees: a hint of a turn, not a spin
# each puff once a motion, slowly: gone by frame 54, within the shortest motion (60)
STEAM_STARTS, STEAM_LIFE, STEAM_RISE = (2, 14), 40, 18


def _steam(t, start):
    """How far a steam puff has risen, 0..1 over its STEAM_LIFE frames; 0 before and after."""
    u = (t - start) / STEAM_LIFE
    return u if 0 <= u <= 1 else 0


RAIN_LIFE, RAIN_STARTS = 11, (0, 12, 6, 18, 24)  # frames to fall RAIN_FALL (about 4.4 px a frame)
DRIP_LIFE, DRIP_STARTS, DRIP_FALL = 14, (0, 4, 8), 34  # the last is gone by frame 22: a rest to the period's end
POWER_ON, POWER_STEP, POWER_BLINKS = 4, 5, ((24, 28), (31, 35), (38, 42))  # once a motion


def _drip(t, start):
    """(how far down 0..1, opacity) of a raindrop from a cloud at frame t: hangs, then falls faster."""
    u = ((t - start) % PERIOD) / DRIP_LIFE
    if u >= 1:
        return 0, 0
    return u * u, 90 * min(u / 0.15, 1) * (1 if u < 0.6 else (1 - u) / 0.4)


def _rain(t, start):
    """(how far down 0..1, opacity) of a raindrop at frame t."""
    u = ((t - start) % PERIOD) / RAIN_LIFE
    if u >= 1:
        return 0, 0
    return u, 85 * min(u / 0.2, 1)


def _power(n, frames):
    """Opacity of the n-th reading: each on for POWER_STEP frames, the last one blinking, then gone."""
    if n < len(POWER_READINGS):
        on = POWER_ON + (n - 1) * POWER_STEP
        spans = [(on, on + POWER_STEP)]
    else:
        spans = list(POWER_BLINKS)
    keys = [(0, 0)]
    for a, b in spans:
        keys += [(a - 1, 0), (a, 100), (b - 1, 100), (b, 0)]
    keys.append((frames, 0))
    keys = [k for i, k in enumerate(keys) if i == 0 or k[0] > keys[i - 1][0]]
    return Track(keys, [LINEAR] * (len(keys) - 1))


def _bubble(t, start):
    """(translate, scale, opacity) of a bubble at frame t: out of the muzzle, left and up, growing."""
    u = ((t - start) % PERIOD) / BUBBLE_LIFE
    if u >= 1:
        return [0, 0], [30, 30], 0
    x = -23 * u + 2 * math.sin(3 * math.pi * u)
    y = 5 * u - 27 * u * u
    s = 30 + 70 * min(u / 0.3, 1) + (15 if u > 0.92 else 0)
    o = 90 * min(u / 0.12, 1) * (1 if u < 0.9 else max(0.0, (1 - u) / 0.1))
    return [x, y], [s, s], o


FLAME_ON, FLAME_BURN, FLAME_OUT = 5, 24, 32  # frames: lit by, burning until, gone by (once a motion)


def _flame(t, phase):
    """Scale % of a flame at frame t: grows out to 110%, flickers about 100%, dies down, then none."""
    if t <= FLAME_ON:
        return 110 * math.sin(math.pi / 2 * t / FLAME_ON)
    if t <= FLAME_BURN:
        u = t + phase  # two waves out of step: an uneven flicker, not a beat
        return 100 + 7 * math.sin(2 * math.pi * u / 5) + 4 * math.sin(2 * math.pi * u / 3)
    if t <= FLAME_OUT:
        return 100 * (FLAME_OUT - t) / (FLAME_OUT - FLAME_BURN)
    return 0


def _sniff(t):
    """How far into a sniff the nose is at frame t: 0 at rest, 1 at its height; smooth."""
    p = t % PERIOD
    return max((math.sin(math.pi * (p - s) / SNIFF_LIFE) ** 2 if 0 <= p - s <= SNIFF_LIFE else 0)
               for s in SNIFF_STARTS)


def _pulse(t, start):
    """Scale % of a ring at frame t: swells and settles smoothly over PULSE_LIFE frames from start."""
    u = ((t - start) % PERIOD) / PULSE_LIFE
    return 100 + PULSE_GROW * math.sin(math.pi * u) ** 2 if u < 1 else 100


def _glint_x(t):
    """Where the glint is along its line at frame t: eased across in GLINT_PASS frames, straight back."""
    p = t % PERIOD
    if p <= GLINT_PASS:
        return -GLINT_TRAVEL * math.cos(math.pi * p / GLINT_PASS)
    return GLINT_TRAVEL - 2 * GLINT_TRAVEL * (p - GLINT_PASS) / (PERIOD - GLINT_PASS)


def opacity(frames):
    """{acc_<kind>: Track of opacity 0..100} for the kinds that fade (compose sets it on their parts)."""
    return {**custom_tracks(frames)[1],
            **{f"acc_{k}": _repeat(([(0, 0)] if o else []) + [(o, 0), (o + 3, 70), (o + RIPPLE_LIFE, 0), (30, 0)],
                                   frames)
               for k, o in zip(RIPPLE_KINDS, RIPPLE_STARTS)},
            **{f"acc_{k}": Track.sampled(lambda t, o=o: _bubble(t, o)[2], frames, 1)
               for k, o in zip(BUBBLE_KINDS, BUBBLE_STARTS)},
            "acc_glint_1": _repeat([(0, 0), (3, 100), (GLINT_PASS - 3, 100), (GLINT_PASS, 0), (30, 0)], frames),
            **{f"acc_{k}": _repeat(keys, frames) for kinds in (SIGNAL_L_KINDS, SIGNAL_R_KINDS)
               for k, keys in zip(kinds, SIGNAL_KEYS)},
            "acc_screen_1": Track.sampled(lambda t: _roll(t)[1], frames, 1),
            **{f"acc_{k}": Track.sampled(lambda t, o=o: _rain(t, o)[1], frames, 1) for k, o in zip(RAIN_KINDS, RAIN_STARTS)},
            **{f"acc_{k}": Track.sampled(lambda t, o=o: _drip(t, o)[1], frames, 1) for k, o in zip(DRIP_KINDS, DRIP_STARTS)},
            **{f"acc_{k}": _power(n, frames) for n, k in enumerate(POWER_KINDS, 1)},
            # a puff shows, then thins out as it rises
            **{f"acc_{k}": Track.sampled(lambda t, o=o: 85 * min(_steam(t, o) / 0.2, 1) * (1 - _steam(t, o)),
                                         frames, 1) for k, o in zip(STEAM_KINDS, STEAM_STARTS)}}


def accessory_motion(frames):
    """The secondary motions as a Motion of bone tracks, with opacity per bone (not per part as in
    other motions; catalog_rig stores it apart as boneOpacity)."""
    return Motion("accessory", 30, frames, bones=tracks(frames), opacity=opacity(frames))


def tail_sway(frames):
    """{tail0, tail1: Track of degrees}: a tail swaying to and fro once a PERIOD, the tip lagging."""
    return {bone: Track.sampled(lambda t, a=a, lag=lag: a * math.sin(2 * math.pi * (t - lag) / PERIOD), frames, 1)
            for bone, (a, lag) in TAIL_SWAY.items()}


def tail_sway_motion(frames):
    """The tail sway as a Motion (for its hash)."""
    return Motion("tailsway", 30, frames, bones={b: BoneMotion(rotate=t) for b, t in tail_sway(frames).items()})


def with_tail_sway(motion):
    """A copy of the motion with the tail sway added to its tail bones' turn (the motion is not changed)."""
    bones = dict(motion.bones)
    for bone, sway in tail_sway(motion.frames).items():
        old = bones.get(bone) or BoneMotion()
        turn = Track.sampled(lambda t, base=old.rotate, s=sway: (float(base.value(t)) if base else 0.0)
                             + float(s.value(t)), motion.frames, 1)
        bones[bone] = BoneMotion(translate=old.translate, rotate=turn, scale=old.scale)
    return dataclasses.replace(motion, bones=bones)
