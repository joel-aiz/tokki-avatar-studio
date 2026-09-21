"""Rigged catalog items: one Lottie fragment per item per motion.

usage:
  .venv/bin/python pipeline/catalog_rig.py --set sets.json [--name NAME]   items of a saved set
  .venv/bin/python pipeline/catalog_rig.py --items hair/hair028 setup/setup001 ...
  .venv/bin/python pipeline/catalog_rig.py --reference                      the avatar.png set
  options: --motions idle smile ...   --force (regenerate up-to-date items)   --progress-json

Every avatar shares the base body and face, so the rig (bones, pivots, the
body/outfit weights) is common, and each item can be rigged on its own and
stacked later: a fragment holds the item's layers for one motion plus the
bone chain they hang from. The store is shared by generating one saved set and
generating everything; a set only (re)writes its own items:

  catalog/rigged/manifest.json                  motions, items (which motions each has, when made)
  catalog/rigged/<slot>/<item>/<motion>.json    fragment (Lottie with a "meta" block)

An item is rigged in a scene of the base body + face, the sample face
(faceexpression001-01) and the item, so the rig and the generated effects
(tears, lids, marks, ...) come out the same in every item's scene. The
effects belong to the face expression item, except the "///" blush lines,
which hang on the cheek blush item (facedeco). Each fragment layer carries its
layerKey and band (catalog layerBands; effects get a band that puts them where
the full-avatar pipeline draws them), so compose() can stack any combination.

A motion either exists for an item or not; generating it again overwrites it
(--force, or "다시 생성" in the viewer). Without --force only missing motions are made.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from auto_rig import build_rig
from catalog_model import FIXES, Catalog
from catalog_scene import REFERENCE_SELECTION, write_scene
from export_lottie import export_lottie
from raster import part_mask
import motions as motion_defs

ROOT = Path(__file__).resolve().parent.parent
RIGGED = Path(os.environ.get("AVATAR_RIGGED_DIR") or ROOT / "catalog" / "rigged")  # env: a separate store (tests)
WORK = ROOT / "build" / "catalog_items"
CANVAS = (545, 763)
BAKE_STEP = 2
FACE_SLOT, SAMPLE_FACE = "faceexpression", "faceexpression001-01"
SUPPORTED_FACE_PREFIX = "faceexpression001-"  # the effects are fitted to this face
EYE_COVER_SLOT = "faceitem"
EYE_COVER_OPAQUE, EYE_COVER_RATIO = 0.8, 0.5  # opacity counted as covering; share of the eyes covered

# generated effects -> band (catalog layerBands: face 450, facedeco 495, core_hair 540,
# faceexpression 720, faceitem 810, headitem 855): where the full pipeline draws them
EFFECT_BANDS = {
    "fear_shade": 451,                                    # on the face, under the cheek blush
    "flush": 452,                                         # shy flush: on the face, under the cheek blush
    "blush_lines": 496,                                   # on the cheek blush
    "gloom": 541,                                         # over the core hair, under the cap
    **{n: 811 for n in ("tear_l1", "tear_l2", "tear_r1", "tear_r2",
                        "heart_eyes", "heart_echo1", "heart_echo2")},  # in front of the glasses
    **{n: 1000 for n in ("sweat", "sweat_drops", "cold_sweat", "exclaim", "zzz", "zigzag", "tension",
                         "anger", "question", "sparkle", "swirl", "star_a", "star_b", "sigh")},  # frontmost
}
EFFECT_DEFAULT_BAND = 720  # eye/mouth effects (lids, arcs, welling, spirals, tongue, drool, ...): with the face

def all_motions():
    return {m.name: m for m in (make() for make in motion_defs.ALL)}


def motion_labels():
    try:
        from build import LABELS  # (kind, Korean label) per motion
        return LABELS
    except Exception:  # noqa: BLE001 - labels are cosmetic
        return {}


def store_info(motions=None):
    """What the viewer needs to list and stack motions (also before anything is rigged)."""
    motions = motions or all_motions()
    return {"canvas": list(CANVAS),
            "motions": {m.name: {"fps": m.fps, "frames": m.frames,
                                 "label": list(motion_labels().get(m.name, ("", m.name)))}
                        for m in motions.values()},
            "effectBands": EFFECT_BANDS, "supportedFace": SUPPORTED_FACE_PREFIX}


# ---------------------------------------------------------------- store
def fragment_path(slot, item, motion):
    return RIGGED / slot / item / f"{motion}.json"


def load_manifest():
    """The store's manifest. items: {"slot/item": {"motions": {motion: generated at}, ...}}
    (a motion list from an earlier manifest is read the same way)."""
    path = RIGGED / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {"items": {}}
    old = manifest.get("format", 1) < 3  # earlier: a motion list, or {motion: rig version}
    manifest.pop("rigVersion", None)
    for entry in manifest.get("items", {}).values():
        entry.pop("rigVersion", None)
        if old and entry.get("motions"):
            entry["motions"] = {m: entry.get("generatedAt") for m in entry["motions"]}
        entry.setdefault("motions", {})
    manifest["format"] = 3
    return manifest


def save_manifest(manifest):
    RIGGED.mkdir(parents=True, exist_ok=True)
    tmp = RIGGED / "manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    tmp.replace(RIGGED / "manifest.json")


def missing_motions(manifest, slot, item, motion_names):
    """The motions (of motion_names) the item does not have yet."""
    have = manifest.get("items", {}).get(f"{slot}/{item}", {}).get("motions", {})
    return [m for m in motion_names if m not in have]


# ---------------------------------------------------------------- rigging one item
def reference_head_box(catalog):
    """The head box of the avatar.png set: comic marks are placed from it in every scene."""
    from catalog_scene import build_scene
    rig, _ = build_rig(build_scene(REFERENCE_SELECTION, WORK / "_reference", catalog, bake_colors=False))
    return rig.geometry["head_box"]


def item_scene(catalog, slot, item, head_box):
    """Scene of the base + sample face (the context every item is rigged in) + the item."""
    layers = catalog.item_layers("base", "-")
    face_item = item if slot == FACE_SLOT else SAMPLE_FACE
    layers += catalog.item_layers(FACE_SLOT, face_item)
    if slot not in ("base", FACE_SLOT):
        layers += catalog.item_layers(slot, item)
    layers.sort(key=lambda l: l.band)
    path = write_scene(layers, WORK / slot / item, colors={}, extra={"headBox": head_box})
    scene = json.loads(path.read_text())
    scene["headBox"] = head_box
    path.write_text(json.dumps(scene, indent=1, ensure_ascii=False))
    return path


def owned_parts(rig, slot, item):
    """Names of the rig parts that belong to the item, with (layerKey, band) each."""
    out = {}
    for part in rig.parts:
        name = part["name"]
        if part.get("role") == "generated" or "slot" not in part:
            owner = ("facedeco", None) if name == "blush_lines" else (FACE_SLOT, None)
            if owner[0] != slot:
                continue
            out[name] = ("effect", EFFECT_BANDS.get(name, EFFECT_DEFAULT_BAND))
        elif part["slot"] == slot and part["item"] == item:
            out[name] = (part["layerKey"], part.get("band"))
    return out


def eye_cover_ratio(scene, slot, item):
    """Share of the sample face's eyes covered by the item's opaque pixels (tinted lenses do not count)."""
    canvas = scene["canvas"]
    eye_mask = part_mask(next(p for p in scene["parts"] if p["name"] == "eye"), canvas)
    cover = np.zeros_like(eye_mask)
    for part in scene["parts"]:
        if part.get("slot") == slot and part.get("item") == item:
            cover |= part_mask(part, canvas, threshold=EYE_COVER_OPAQUE)
    return float((eye_mask & cover).sum() / eye_mask.sum())


def covers_eyes(scene, slot, item):
    """Does the face item hide the eyes? catalog/fixes.json "coversEyes" overrides the measure."""
    overrides = json.loads(FIXES.read_text()).get("coversEyes", {}) if FIXES.exists() else {}
    if item in overrides:
        return bool(overrides[item])
    return eye_cover_ratio(scene, slot, item) >= EYE_COVER_RATIO


def fragment(lottie, owned, meta):
    """The owned part layers of a full export + the bone layers they hang from."""
    by_ind = {l["ind"]: l for l in lottie["layers"]}
    keep, bones = [], {}
    for layer in lottie["layers"]:
        if layer["ty"] == 4 and layer["nm"] in owned:
            keep.append(layer)
            parent = layer.get("parent")
            while parent is not None and parent not in bones:
                bones[parent] = by_ind[parent]
                parent = by_ind[parent].get("parent")
    layers_meta = [{"nm": l["nm"], "layerKey": owned[l["nm"]][0], "band": owned[l["nm"]][1]} for l in keep]
    return {**{k: lottie[k] for k in ("v", "fr", "ip", "op", "w", "h", "ddd")},
            "nm": f"{meta['slot']}/{meta['item']}/{meta['motion']}", "assets": [],
            "layers": keep + list(bones.values()), "meta": {**meta, "layers": layers_meta}}


def item_rig(catalog, slot, item, head_box):
    """The item rigged in its scene: (scene, rig, canvas, owned {part name: (layerKey, band)})."""
    scene_path = item_scene(catalog, slot, item, head_box)
    scene = json.loads(scene_path.read_text())
    rig, canvas = build_rig(scene_path)
    owned = owned_parts(rig, slot, item)
    for name, (layer_key, band) in list(owned.items()):
        if band is None:
            owned[name] = (layer_key, catalog.bands.get(layer_key, 0))
    return scene, rig, canvas, owned


def rig_item(catalog, slot, item, motions, head_box):
    """Write the item's fragments; returns notes (unsupported SVG features etc.)."""
    scene, rig, canvas, owned = item_rig(catalog, slot, item, head_box)
    notes = [f"{k}: {', '.join(v)} ignored" for k, v in scene.get("notes", {}).items()
             if k.startswith(f"{slot}/{item}/") or (slot == "base" and k.startswith("base/"))]
    roles = {p["name"]: f"{rig.report.get(p['name'], {}).get('role')}/{rig.report.get(p['name'], {}).get('bone')}"
             for p in rig.parts if p["name"] in owned}
    for motion in motions:
        lottie = export_lottie(rig, motion, canvas, BAKE_STEP, only=set(owned))
        frag = fragment(lottie, owned, {"slot": slot, "item": item, "motion": motion.name})
        path = fragment_path(slot, item, motion.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(frag, separators=(",", ":")))
    return notes, roles


def generate(items, motion_names=None, force=False, progress=None, catalog=None):
    """Rig items [(slot, item)] for the motions; updates the shared manifest.
    force: make every requested motion again (overwrite); else only the missing ones.
    progress(done, total, message) is called as work advances."""
    catalog = catalog or Catalog()
    motions = all_motions()
    names = motion_names or list(motions)
    manifest = load_manifest()
    manifest.update({"catalogVersion": catalog.version, **store_info(motions)})
    todo = [(s, i, names if force else missing_motions(manifest, s, i, names)) for s, i in dict.fromkeys(items)]
    todo = [t for t in todo if t[2]]
    report = progress or (lambda done, total, msg: None)
    report(0, len(todo), f"{len(items)} items, {len(todo)} to rig")
    if not todo:
        save_manifest(manifest)
        return manifest, []
    head_box = reference_head_box(catalog)
    failures = []
    for n, (slot, item, item_motions) in enumerate(todo, 1):
        started = time.time()
        try:
            if slot == FACE_SLOT and not item.startswith(SUPPORTED_FACE_PREFIX):
                raise ValueError("only faceexpression001-* faces are supported for now")
            notes, roles = rig_item(catalog, slot, item, [motions[m] for m in item_motions], head_box)
            prev = manifest["items"].get(f"{slot}/{item}", {})
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            motions_done = {**prev.get("motions", {}), **{m: now for m in item_motions}}
            manifest["items"][f"{slot}/{item}"] = {
                "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "motions": dict(sorted(motions_done.items())), "notes": notes, "roles": roles}
            save_manifest(manifest)
            report(n, len(todo), f"{slot}/{item} · 모션 {len(item_motions)}개 ({time.time() - started:.1f}s)")
        except Exception as e:  # noqa: BLE001 - one bad item must not stop the rest
            failures.append((slot, item, str(e)))
            manifest["items"][f"{slot}/{item}"] = {**manifest["items"].get(f"{slot}/{item}", {"motions": {}}), "error": str(e),
                                                   "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            save_manifest(manifest)
            report(n, len(todo), f"{slot}/{item} failed: {e}")
    return manifest, failures


def delete(items, motion_names, progress=None):
    """Remove the items' fragments of the motions from the shared store (other sets
    wearing the same items lose them too) and update the manifest."""
    manifest = load_manifest()
    report = progress or (lambda done, total, msg: None)
    items = list(dict.fromkeys(items))
    report(0, len(items), f"{len(items)} items, {len(motion_names)} motions to delete")
    removed = 0
    for n, (slot, item) in enumerate(items, 1):
        for name in motion_names:
            path = fragment_path(slot, item, name)
            if path.exists():
                path.unlink()
                removed += 1
        entry = manifest.get("items", {}).get(f"{slot}/{item}")
        if entry:
            entry["motions"] = {m: v for m, v in entry.get("motions", {}).items() if m not in motion_names}
            if not entry["motions"]:
                del manifest["items"][f"{slot}/{item}"]
        folder = RIGGED / slot / item
        if folder.exists() and not any(folder.iterdir()):
            folder.rmdir()
        save_manifest(manifest)
        report(n, len(items), f"{slot}/{item}")
    return removed


# ---------------------------------------------------------------- stacking fragments
def recolor_shapes(items, colors):
    """Fill colors of groups tagged "#c:<id>" (svg_to_lottie.path_group) set to colors[id].
    An animated fill (a tint) is shifted by the same difference."""
    for it in items:
        if it.get("ty") != "gr":
            continue
        color_id = it.get("nm", "").partition("#c:")[2]
        hex_ = colors.get(color_id)
        if hex_:
            rgb = [int(hex_.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            for fill in (x for x in it["it"] if x.get("ty") == "fl"):
                c = fill["c"]
                if not c.get("a"):
                    c["k"] = rgb + [1]
                else:
                    base = c["k"][0]["s"][:3]
                    for kf in c["k"]:
                        kf["s"] = [min(1, max(0, v + (n - b))) for v, n, b in zip(kf["s"][:3], rgb, base)] + [1]
        recolor_shapes(it.get("it", []), colors)


def compose(catalog, selection, motion_name):
    """Stack the stored fragments of a selection into one Lottie (the viewer does the same in JS).
    Returns (lottie, missing items)."""
    visible = {}  # (slot, item) -> visible layerKeys
    for layer in catalog.layers(selection):
        visible.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    face = catalog.selected(FACE_SLOT, selection)
    stack, missing, next_ind, frame = [], [], 1, None
    for slot, item in catalog.selected_items(selection):
        path = fragment_path(slot, item, motion_name)
        if not path.exists():
            missing.append(f"{slot}/{item}")
            continue
        frag = json.loads(path.read_text())
        frame = frame or frag
        remap = {}
        for layer in frag["layers"]:
            remap[layer["ind"]] = next_ind
            next_ind += 1
        meta = {m["nm"]: m for m in frag["meta"]["layers"]}
        for order, layer in enumerate(frag["layers"]):
            layer = json.loads(json.dumps(layer))
            layer["ind"] = remap[layer["ind"]]
            if "parent" in layer:
                layer["parent"] = remap[layer["parent"]]
            m = meta.get(layer["nm"]) if layer["ty"] == 4 else None
            if m and m["layerKey"] != "effect" and m["layerKey"] not in visible.get((slot, item), set()):
                continue  # hidden by the catalog's visibility rules (e.g. hair under a cap)
            if m and m["layerKey"] == "effect" and slot == FACE_SLOT and item != face:
                continue
            stack.append((m["band"] if m else -1, len(stack), layer))
    colors = catalog.colors(selection)
    parts = sorted((s for s in stack if s[0] >= 0), key=lambda s: (-s[0], s[1]))
    bones = [s[2] for s in stack if s[0] < 0]
    for _, _, layer in parts:
        recolor_shapes(layer.get("shapes", []), colors)
    if frame is None:
        return None, missing
    return {**{k: frame[k] for k in ("v", "fr", "ip", "op", "w", "h", "ddd")}, "nm": motion_name,
            "assets": [], "layers": [p[2] for p in parts] + bones}, missing


# ---------------------------------------------------------------- CLI
def items_of_set(path, name=None, catalog=None):
    """Items of a saved set: a viewer export ({sets: [...]}), a set, or a bare selection."""
    catalog = catalog or Catalog()
    data = json.loads(Path(path).read_text())
    sets = data.get("sets") if isinstance(data, dict) and "sets" in data else [data]
    chosen = [s for s in sets if not name or s.get("name") == name]
    if not chosen:
        raise SystemExit(f"no set named {name!r} in {path}")
    items = []
    for s in chosen:
        items += catalog.selected_items(s.get("selection", s))
    return items


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--set", type=Path, help="saved set(s) JSON (viewer export, one set, or a selection)")
    src.add_argument("--items", nargs="+", help="slot/item ...")
    src.add_argument("--reference", action="store_true", help="the avatar.png set")
    ap.add_argument("--name", help="with --set: only the set with this name")
    ap.add_argument("--motions", nargs="+", help="default: all")
    ap.add_argument("--force", action="store_true", help="regenerate items that are up to date")
    ap.add_argument("--progress-json", action="store_true", help="progress as JSON lines (for the studio server)")
    args = ap.parse_args()

    catalog = Catalog()
    if args.set:
        items = items_of_set(args.set, args.name, catalog)
    elif args.items:
        items = [tuple(s.split("/", 1)) for s in args.items]
        bad = [s for s in args.items if "/" not in s or not (
            s == "base/-" or catalog.item(*s.split("/", 1)))]
        if bad:
            raise SystemExit(f"unknown items (expected slot/item from the catalog): {', '.join(bad)}")
    else:
        items = catalog.selected_items(REFERENCE_SELECTION)

    def progress(done, total, msg):
        if args.progress_json:
            print(json.dumps({"done": done, "total": total, "message": msg}, ensure_ascii=False), flush=True)
        else:
            print(f"[{done}/{total}] {msg}", flush=True)

    _, failures = generate(items, args.motions, args.force, progress, catalog)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
