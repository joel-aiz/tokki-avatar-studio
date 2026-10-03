"""The real-time engine's data bundle (docs/superpowers/specs/2026-10-03-engine-package-slice-design.md): each
item's rig as the engine (engine/) reads it, the tables every avatar shares, and the catalog's rules, as JSON files.
Every item is taken from its rig (catalog_rig.item_rig), the static ones too: one form, no stored fragments needed.
The palette's colors are not baked: a path keeps its color id, painted as the engine assembles a combination.

Also the references the engine is tested against (engine/fixtures): the Python assembly of the test combinations
(assemble: what rig_package.build does, from these files) and the poses the reference renderer draws.

usage: .venv/bin/python pipeline/engine_bundle.py --out engine/fixtures/out [--combos basic coat gloves sleeveless]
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
FORMAT_VERSION = 1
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


def shared_data():
    """What every avatar shares: the channel tables, the joint rules, the names of the tracks the engine sets."""
    return {"canvas": list(catalog_rig.CANVAS), "tables": rig_package.channel_tables(), "joints": joint_rules.options(),
            "held": {"R": motion_defs.HELD_R, "LR": motion_defs.HELD_LR, "L": motion_defs.HELD_L, "all": motion_defs.HELD_ALL},
            "armFront": {"copies": motion_defs.ARM_FRONT_TRACK, "line": motion_defs.ARM_FRONT_LINE_TRACK,
                         "edge": motion_defs.ARM_FRONT_EDGE_TRACK,
                         **{side: {"copies": t[0], "line": t[1], "edge": t[2]} for side, t in motion_defs.ARM_FRONT_TRACKS.items()}},
            "thanksArm": [float(v) for v in motion_defs.THANKS_ARM], "faceSlot": catalog_rig.FACE_SLOT,
            "spitemSlot": motion_types.SPITEM_SLOT, "suitSlot": motion_types.SUIT_SLOT, "heavySlots": list(regions.HEAVY_SLOTS)}


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode()).hexdigest()


def write_bundle(catalog, keys, out, head_box=None):
    """Write the bundle of these items ("slot/item") into out; returns the manifest. An item drawn as an earlier one
    of its group (a face's colorings: catalog_rig.shared_rigs) is written once and aliased."""
    out = Path(out)
    head_box = head_box or catalog_rig.reference_head_box(catalog)
    shared_rigs = catalog_rig.shared_rigs(catalog)
    manifest = {"formatVersion": FORMAT_VERSION, "items": {}, "aliases": {}}
    for key in keys:
        source = shared_rigs.get(key, key)
        if source != key:
            manifest["aliases"][key] = source
        if source in manifest["items"]:
            continue
        slot, item = source.split("/", 1)
        file = f"items/{slot}/{item.replace('/', '_')}.json"
        digest = _write(out / file, item_pack(catalog, slot, item, head_box))
        manifest["items"][source] = {"file": file, "sha256": digest, "motionType": item_motion_type(catalog, slot, item)}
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "engine" / "fixtures" / "out"))
    args = ap.parse_args()
    write_fixtures(Catalog(), args.out)
    print(f"bundle and fixtures -> {args.out}")


if __name__ == "__main__":
    main()
