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
    path.write_text(text)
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
