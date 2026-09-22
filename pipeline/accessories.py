"""Accessory secondary motion: parts of an item that move on their own (wings flapping,
an animal hood's ears flicking, a wand swung with sparkles around it), over whatever motion plays.

catalog/accessory_parts.json names, per item, the SVG elements of each moving part:
  {"backitem009": {"flap_L": {"ids": ["Union_2"]}, "flap_R": {"ids": ["Union"]}}, ...}
  ids    a path belongs to the part when any id on its id chain (its own or a group's) is listed
  side   "L" / "R": only the path's subpaths left / right of the middle (one element holding both)
  layer  only in this layer (an item with several)
"sparkle" is not drawn in the item: {"around": <kind>, "layer": <layerKey>} adds SPARKLES small
stars around the far end (from the hand) of that kind's paths in the layer, each on its own bone
acc_sparkle_<n> hanging on acc_<around>, twinkling one after another.

Each kind is a bone acc_<kind>: its parts ride on it as one piece, it turns / scales around a
pivot found from the parts' shape (PIVOTS) and hangs on the bone of the item's other parts (or
SLOT_PARENT). The bone's tracks (tracks) repeat every PERIOD frames, which every motion's length
is a multiple of; catalog_rig keeps them apart from the motions' (_tracks/_accessory.json) and
compose() uses them for any acc_* bone a motion does not move itself.
"""
import json
import math
import os
import re
from pathlib import Path

import numpy as np

from rig_model import LINEAR, BoneMotion, Motion, Track
from svg_to_lottie import bezier_points, parse_d

ROOT = Path(__file__).resolve().parent.parent
ACCESSORY_PARTS = Path(os.environ.get("AVATAR_ACCESSORY_PARTS") or ROOT / "catalog" / "accessory_parts.json")
SPARKLES = 3
SPARKLE_KINDS = tuple(f"sparkle_{n}" for n in range(1, SPARKLES + 1))
KINDS = ("flap_L", "flap_R", "ear_L", "ear_R", "spin", "flash", "flicker", "swing") + SPARKLE_KINDS
# "parent": at the parent bone's pivot (a wand swung from the hand holding it)
PIVOTS = {"flap_L": "right", "flap_R": "left", "ear_L": "bottom", "ear_R": "bottom",
          "spin": "center", "flash": "center", "flicker": "bottom", "swing": "parent",
          **{k: "center" for k in SPARKLE_KINDS}}
SPARKLE_FILL = "#FFE45C"
# sparkles around the far end: (angle from the outward direction in degrees, distance, size) in canvas px
SPARKLE_SPOTS = ((-65, 40, 16), (5, 46, 12), (70, 38, 14))
# an item whose parts all move hangs them on its slot's usual bone (headitem: only when a headitem part made it)
SLOT_PARENT = {"bditem": "root", "bddeco": "root", "headwear": "head", "faceitem": "head", "headitem": "headitem"}
PERIOD = 30
MID_X = 545 / 2  # the pipeline canvas's middle


def load(path=None):
    path = Path(path or ACCESSORY_PARTS)
    return json.loads(path.read_text()) if path.exists() else {}


def _slot_of(catalog, item):
    return next((s for s, spec in catalog.slots.items() if any(i.get("id") == item for i in spec.get("items", []))), None)


def errors(config, catalog):
    """What is wrong with the accessory settings (empty: nothing)."""
    from svg_flatten import flatten
    msgs = []
    for item, parts in config.items():
        slot = _slot_of(catalog, item)
        if not slot:
            msgs.append(f"{item!r} is not a catalog item")
            continue
        layers = {l.layer_key: flatten(l.svg.read_text(), 1.0)[0] for l in catalog.item_layers(slot, item)}
        for kind, rule in parts.items():
            if kind == "sparkle":
                if rule.get("around") not in set(parts) - {"sparkle"}:
                    msgs.append(f"{item}.sparkle: around must be another kind of the item")
                if rule.get("layer") not in layers:
                    msgs.append(f"{item}.sparkle: layer must be one of {', '.join(layers)}")
                continue
            if kind not in KINDS or kind in SPARKLE_KINDS:
                msgs.append(f"{item}: {kind!r} is not a kind ({', '.join(KINDS)})")
                continue
            if rule.get("side") not in (None, "L", "R"):
                msgs.append(f"{item}.{kind}: side must be L or R")
                continue
            chains = [set(p.get("ids") or []) for key, ps in layers.items()
                      if rule.get("layer", key) == key for p in ps]
            missing = [i for i in rule.get("ids") or [""] if not any(i in c for c in chains)]
            if missing:
                msgs.append(f"{item}.{kind}: no element {', '.join(map(repr, missing))}")
    return msgs


def subpaths(path):
    """The path split into one path per subpath (flattened d: every subpath starts with an absolute M)."""
    return [{**path, "d": d} for d in re.split(r"(?=M)", path["d"]) if d.strip()]


def _center_x(path):
    pts = np.concatenate([bezier_points(b)[:, 0] for b in parse_d(path["d"])])
    return (pts[:, 0].min() + pts[:, 0].max()) / 2


def _star4_d(cx, cy, r, inner=0.28):
    pts = [(cx + (r if k % 2 == 0 else r * inner) * math.cos(math.radians(-90 + 45 * k)),
            cy + (r if k % 2 == 0 else r * inner) * math.sin(math.radians(-90 + 45 * k))) for k in range(8)]
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z"


def sparkle_paths(paths, hands):
    """SPARKLES four-pointed stars around the end of `paths` farthest from the nearest hand."""
    pts = np.concatenate([bezier_points(b)[:, 0] for p in paths for b in parse_d(p["d"])])
    hand = min((np.asarray(h, float) for h in hands.values()),
               key=lambda h: np.linalg.norm(pts - h, axis=1).min())
    far = pts[np.argmax(np.linalg.norm(pts - hand, axis=1))]
    inward = (hand - far) / np.linalg.norm(hand - far)
    center = far + 22 * inward  # about the middle of the wand's head
    out = []
    for n, (deg, dist, size) in enumerate(SPARKLE_SPOTS, 1):
        a = math.radians(deg)
        rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        x, y = center + dist * (rot @ -inward)
        out.append((n, {"d": _star4_d(x, y, size), "fill": SPARKLE_FILL, "ids": [f"sparkle_{n}"],
                        "element_id": f"sparkle_{n}", "color_id": None}))
    return out


def split(paths, rules, layer_key, mid_x=MID_X, hands=None):
    """A layer's paths as [(part name, kind or None, paths)] by the item's rules, in drawing order:
    runs of consecutive paths of one part. The item's own part keeps the layer's name, a moving
    part is <layerKey>_<kind>; a part that comes back after another gets _2, _3 ...
    With hands ({side: (x, y)}), a "sparkle" rule for the layer adds its stars in front."""
    pieces = []
    for p in paths:
        chain = set(p.get("ids") or [])
        pending = [p]
        for kind, rule in rules.items():
            if kind == "sparkle" or rule.get("layer", layer_key) != layer_key or not chain & set(rule["ids"]):
                continue
            if "side" not in rule:
                pieces += [(kind, q) for q in pending]
                pending = []
                break
            keep = []
            for q in pending:
                for s in subpaths(q):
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
    sparkle = rules.get("sparkle")
    if hands and sparkle and sparkle["layer"] == layer_key:
        around = [q for kind, q in pieces if kind == sparkle["around"]]
        runs += [(f"sparkle_{n}", [q]) for n, q in sparkle_paths(around, hands)] if around else []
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
    rule = PIVOTS[kind]  # "parent": auto_rig uses the parent bone's pivot
    if rule == "right":
        return x1, (y0 + y1) / 2
    if rule == "left":
        return x0, (y0 + y1) / 2
    if rule == "bottom":
        return (x0 + x1) / 2, y1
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
    flap = lambda t: 14 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 15))  # noqa: E731  up to 14 deg, twice a second

    def flicker(t):
        s = wave(t, 10)
        return [100 - 4 * s, 100 + (10 if s > 0 else 6) * s]

    return {
        "acc_flap_L": BoneMotion(rotate=Track.sampled(lambda t: flap(t), frames, 1)),   # left wing up: clockwise
        "acc_flap_R": BoneMotion(rotate=Track.sampled(lambda t: -flap(t), frames, 1)),
        "acc_ear_L": BoneMotion(rotate=_repeat([(0, 0), (3, 0), (6, -12), (9, 0), (30, 0)], frames)),  # outward
        "acc_ear_R": BoneMotion(rotate=_repeat([(0, 0), (18, 0), (21, 12), (24, 0), (30, 0)], frames)),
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
    }


def accessory_motion(frames):
    """The secondary motions as a Motion of bone tracks only (catalog_rig stores it apart)."""
    return Motion("accessory", 30, frames, bones=tracks(frames))
