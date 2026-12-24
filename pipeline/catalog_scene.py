"""A catalog selection as a rigging scene (the same shape compose_svg.py writes).

usage: .venv/bin/python pipeline/catalog_scene.py [selection.json] [--out build/catalog_scene]

Every visible layer of the selection is flattened (svg_flatten) onto the
pipeline canvas: the catalog frame is 200x280, the pipeline works at 545x763
(the frame of avatar.png, 2.725x), so the bones and the motion amplitudes
tuned on avatar.png apply unchanged. A drawing of another size (headwear001 is
208 wide, backitem001 207) is first fitted into the frame and centered, as the
app and the studio's 편집 preview show it.

Parts are named so auto_rig finds them the way it finds the avatar.png parts:
  base face   -> face, earL          (split by element id)
  base body   -> body
  face exp.   -> eye, eye_pupil, mouth, teeth, nose, eyelid, brows (split by element id;
                 anything else stays "faceexpression")
  other items -> their layerKey (core_hair, hat, setup, headitem, ...)
and carry a rig role by layerKey (LAYER_ROLES), so auto_rig does not have to
guess them from the geometry. Layers without a role (body items) are still
classified by geometry.

Colors: with bake_colors the selection's palettes are painted in (for a
preview of one combination); without, the item's own colors stay and the
recolor id is kept on each path (data-color) for recoloring later.
"""
import argparse
import json
from pathlib import Path

import accessories
import app_paths
from catalog_model import Catalog
from svg_flatten import flatten, to_svg

ROOT = Path(__file__).resolve().parent.parent
SCENE_DIR = app_paths.data_path("build", "catalog_scene")  # where a scene is written unless told otherwise
CANVAS = (545, 763)
FRAME = (200, 280)  # the catalog frame: a drawing of another size is fitted into it (svg_flatten.flatten)
SCALE = CANVAS[0] / FRAME[0]

# part name -> element ids it takes from a file split by id
SPLITS = {
    "face": {"earL": {"earL"}, "face": None},  # None: everything not taken by another part
    "faceexpression": {"eye": {"eye"}, "eye_pupil": {"eye_pupil"}, "mouth": {"mouth"},
                       "teeth": {"teeth"}, "nose": {"nose"}, "eyelid": {"eyelid"}, "brows": {"eyebrows"},
                       "faceexpression": None},
}
# layerKey -> (role, bone) for auto_rig; roles as in auto_rig.classify
LAYER_ROLES = {
    "front_hair": ("head", "head"), "core_hair": ("head", "head"), "back_hair": ("head", "head"),
    "deco_hair": ("head", "head"), "back_deco_hair": ("head", "head"),  # side locks; the back hair shown under a hat
    "hat": ("head_accessory", "head"), "hood": ("head_accessory", "head"),
    "faceitem": ("head_accessory", "head"), "faceitem_front": ("head_accessory", "head"),
    "beard": ("head_accessory", "head"), "beard_back": ("head_accessory", "head"), "beard_rear": ("head_accessory", "head"),
    "faceexpression": ("head", "head"),
    "top": ("outfit", "root"), "bottom": ("outfit", "root"), "setup": ("outfit", "root"),
    "top_front": ("outfit", "root"), "top_back": ("outfit", "root"), "bottom_front": ("outfit", "root"),
    "socks": ("outfit", "root"), "shoes": ("outfit", "root"), "shoes_front": ("outfit", "root"),
    # special items replace the body (covers:body) with a shape of their own: one rigid
    # piece on root, so the base body's arms do not bend or split it
    "front_spitem": ("prop", "root"), "back_spitem": ("prop", "root"),
}

# body items worn on both hands (gloves) are split into a left and a right part so each
# follows its own hand; the hands of the base body (auto_rig.analyze_body, pipeline canvas)
HAND_ITEM_KEYS = {"front_bddeco", "bddeco", "back_bddeco", "front_bditem", "back_bditem", "rear_bditem"}
HANDS = {"L": (218.0, 547.5), "R": (326.0, 547.5)}
# a special item's tail (element id): a part of its own on the tail bone, so it can swing
TAIL_IDS = {"꼬리", "tail"}
TORSO_X, HAND_REACH = 272.0, 80.0


def path_center(p):
    from svg_to_lottie import bezier_points, parse_d
    import numpy as np
    v = np.concatenate([bezier_points(b)[:, 0] for b in parse_d(p["d"])])
    return (v.min(axis=0) + v.max(axis=0)) / 2


def readable(key):
    """Some exports carry Korean ids as UTF-8 bytes read as Latin-1 ("ê¼¬ë¦¬" is 꼬리)."""
    try:
        return key.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return key


def is_tail(path):
    return any(readable(i).lower() in TAIL_IDS for i in path.get("ids") or [])


def split_by_hand(paths):
    """{"L": paths, "R": paths} when the paths form one group at each hand, else None."""
    import numpy as np
    sides = {"L": [], "R": []}
    for p in paths:
        sides["L" if path_center(p)[0] < TORSO_X else "R"].append(p)
    if not sides["L"] or not sides["R"]:
        return None
    for side, ps in sides.items():
        c = np.mean([path_center(p) for p in ps], axis=0)
        if np.hypot(*(c - np.array(HANDS[side]))) > HAND_REACH:
            return None
    return sides


# the selection that reproduces avatar.png (hammer and tail are not in the catalog)
REFERENCE_SELECTION = {
    "faceexpression": "faceexpression001-01", "faceexpression_palette": "skincolor001",
    "hair": "hair028", "hair_palette": "hair_color_004", "headwear": "headwear004",
    "faceitem": "faceitem002", "headitem": "headitem003", "facedeco": "facedeco001",
    "setup": "setup001",
}


def accessory_fields(kind, rule):
    """Scene fields of an accessory part (auto_rig makes its bone)."""
    return {"role": "accessory", "bone": f"acc_{kind}", "accessory": kind,
            **({"accessoryParent": rule["around"]} if "around" in rule else {}),  # shapes drawn around a kind
            **({"accessoryHand": rule["hand"]} if "hand" in rule else {})}


def split_paths(paths, spec):
    """{part name: paths} by the ids on each path's id chain."""
    out = {name: [] for name in spec}
    rest = next((n for n, ids in spec.items() if ids is None), None)
    for p in paths:
        chain = set(p["ids"])
        name = next((n for n, ids in spec.items() if ids and chain & ids), rest)
        if name:
            out[name].append(p)
    return {n: ps for n, ps in out.items() if ps}


def build_scene(selection, out_dir=SCENE_DIR, catalog=None, bake_colors=True):
    """The visible layers of a selection as a scene (optionally in its palette colors)."""
    catalog = catalog or Catalog()
    return write_scene(catalog.layers(selection), out_dir,
                       colors=catalog.colors(selection) if bake_colors else {},
                       extra={"catalogVersion": catalog.version, "selection": selection,
                              "background": catalog.background(selection)})


def write_scene(layers, out_dir, colors=None, extra=None):
    """Layers (back to front) -> flattened part SVGs + scene.json in out_dir."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.svg"):
        old.unlink()
    colors = colors or {}
    back_to_front, notes = [], {}
    acc_rules = accessories.load()
    for layer in layers:
        rules = None
        paths, _, _, layer_notes = flatten(layer.svg.read_text(), SCALE, frame=FRAME)
        if layer_notes:
            notes[f"{layer.slot}/{layer.item}/{layer.layer_key}"] = layer_notes
        for p in paths:
            if p["color_id"] in colors:
                p["fill"] = colors[p["color_id"]]
        spec = SPLITS.get("face" if layer.layer_key == "face" else layer.layer_key)
        if spec:
            groups = [(n, ps, {}) for n, ps in split_paths(paths, spec).items()]
        elif rules := {k: r for k, r in acc_rules.get(layer.item, {}).items() if k not in accessories.TRACK_KINDS}:
            # an accessory with moving parts (accessories.py); a tail sway alone splits nothing
            groups = []
            for n, kind, ps in accessories.split(paths, rules, layer.layer_key, hands=HANDS):
                hands = kind is None and layer.layer_key in HAND_ITEM_KEYS and split_by_hand(ps)
                if hands:  # the item's own part worn on both hands (gloves): one per hand, as below
                    groups += [(f"{n}_{side}", hps, {}) for side, hps in hands.items()]
                else:
                    groups.append((n, ps, {} if kind is None else
                                   accessory_fields(kind, accessories.rule_of(rules, kind))))
        elif layer.slot == "spitem" and any(map(is_tail, paths)) and not all(map(is_tail, paths)):
            groups = [(layer.layer_key, [p for p in paths if not is_tail(p)], {}),
                      (f"{layer.layer_key}_tail", [p for p in paths if is_tail(p)],
                       {"role": "tail_rigid", "bone": "tail0"})]  # auto_rig: turns where it leaves the body
        elif layer.layer_key in HAND_ITEM_KEYS and (hands := split_by_hand(paths)):
            groups = [(f"{layer.layer_key}_{side}", ps, {}) for side, ps in hands.items()]  # one per hand
        else:
            groups = [(layer.layer_key, paths, {})]
        # a file's later paths are in front: keep document order back to front
        # (accessories.split already returns its runs in drawing order, with subpaths not in `paths`)
        ordered = groups if rules else sorted(groups, key=lambda g: paths.index(g[1][0]))
        for name, ps, fields in ordered:
            back_to_front.append((name, layer, ps, fields))

    parts, used = [], set()
    for z, (name, layer, ps, fields) in enumerate(back_to_front):
        pid = name if name not in used else f"{name}_{z}"
        used.add(pid)
        svg = out_dir / f"{pid}.svg"
        svg.write_text(to_svg(ps, *CANVAS))
        part = {"id": pid, "name": pid, "z": z, "x": 0.0, "y": 0.0, "width": float(CANVAS[0]),
                "height": float(CANVAS[1]),
                # walk_up: tests build scenes outside ROOT (e.g. tmp_path); needs Python 3.12+
                "svg": str(svg.relative_to(ROOT, walk_up=True)),
                "layerKey": layer.layer_key, "slot": layer.slot, "item": layer.item, "band": layer.band}
        if layer.layer_key in LAYER_ROLES:
            part["role"], part["bone"] = LAYER_ROLES[layer.layer_key]
        part.update(fields)
        parts.append(part)
    scene = {"canvas": list(CANVAS), "parts": parts[::-1],  # front to back, like compose_svg.py
             "notes": notes, **(extra or {})}
    (out_dir / "scene.json").write_text(json.dumps(scene, indent=1, ensure_ascii=False))
    return out_dir / "scene.json"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("selection", nargs="?", type=Path, help="JSON: {slot: item id} (default: the avatar.png set)")
    ap.add_argument("--out", type=Path, default=SCENE_DIR)
    args = ap.parse_args()
    selection = REFERENCE_SELECTION
    if args.selection:
        data = json.loads(args.selection.read_text())
        selection = data.get("selection", data)
    path = build_scene(selection, args.out)
    scene = json.loads(path.read_text())
    print(f"{path}: {len(scene['parts'])} parts")
    for p in scene["parts"]:
        print(f"  {p['name']:16s} {p['layerKey']:15s} {p['slot']}/{p['item']}  role={p.get('role', '(geometry)')}")
    for k, v in scene["notes"].items():
        print(f"  note {k}: {', '.join(v)} ignored")


if __name__ == "__main__":
    main()
