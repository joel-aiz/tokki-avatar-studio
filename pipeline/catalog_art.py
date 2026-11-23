"""What each item of a catalog version looks like, to see which items a newer version changed and to carry the motion
fragments (rigged/) of the ones it did not.

The hash of an item is made of the bytes of its drawing files, never their names or paths: a file renamed in a newer
master is the same drawing, and a price or an acquisition way (`monetization`) is not part of it. Hashed with it are the
things that decide how the item is rigged: its layers' keys and visibleWhen, its tags, its group and, for a palette
item (it has no layer), its colors.

An item is rigged in the scene of the base body and face, the sample face and the item (catalog_rig), and the comic marks
are placed from the head box of the reference avatar (catalog_scene.REFERENCE_SELECTION). So the `context` is the hash
of that scene: the base, the layer tables and rules, the reference avatar's items and the default items of the other
slots (the reference scene wears them too). A version whose context differs from the previous one's carries no
fragment at all, whichever items did not change.

A version folder may keep its hashes in art.json (cached_art); nothing here writes it. The file says the RECIPE its
hashes were made by: a later change of what goes into a hash (the inputs of _item_sha or of the context) raises it, and a
file of another recipe is computed anew, never compared with hashes of a different make.
"""
import hashlib
import json
import shutil
from pathlib import Path

from catalog_scene import REFERENCE_SELECTION

ART_FILE = "art.json"
RECIPE = 1  # what the hashes are made of (art_of): raise it when that changes, or every item would read as drawn again
MANIFEST = "rigged/manifest.json"
BASE_KEY = "base/-"  # the manifest key of the base body's fragments (catalog_rig): its drawing is part of the context


def _sha(text):
    """16 hex characters, as catalog_store.source_sha."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _json_sha(value):
    return _sha(json.dumps(value, sort_keys=True, ensure_ascii=False))


def _file_sha(folder, relative):
    """The sha256 of a drawing file's bytes, "missing" for one the folder does not have (or has as a folder)."""
    path = Path(folder) / relative
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "missing"


def _layer(folder, layer):
    return {"layerKey": layer.get("layerKey"), "visibleWhen": layer.get("visibleWhen"),
            "assets": {key: _file_sha(folder, value) for key, value in (layer.get("assets") or {}).items()}}


def _layers(folder, layers):
    return [_layer(folder, layer) for layer in layers or []]


def _item_sha(folder, item):
    return _json_sha({"layers": _layers(folder, item.get("layers")), "tags": item.get("tags"),
                      "group": item.get("group"), "palette": item.get("palette")})


def art_of(folder):
    """{"recipe": RECIPE, "context": hash of the scene every item is rigged in, "items": {"slot/id": hash of its
    drawing}} of the catalog.json in the folder and the files it names."""
    folder = Path(folder)
    catalog = json.loads((folder / "catalog.json").read_text(encoding="utf-8"))
    slots = catalog.get("slots") or {}
    items = {f"{slot}/{item['id']}": _item_sha(folder, item)
             for slot, spec in slots.items() for item in spec.get("items") or []}
    reference = {slot: items.get(f"{slot}/{item_id}") for slot, item_id in REFERENCE_SELECTION.items()}
    # the reference scene (catalog_rig.reference_head_box) also wears the default item of every other slot
    # (Catalog.selected), and the rules decide which of them it hides
    defaults = {slot: {"default": spec.get("defaultItemId"), "art": items.get(f"{slot}/{spec.get('defaultItemId')}")}
                for slot, spec in slots.items() if slot not in REFERENCE_SELECTION}
    context = _json_sha({"base": _layers(folder, (catalog.get("base") or {}).get("layers")),
                         "layerBands": catalog.get("layerBands"),
                         "layerVisibilityDefaults": catalog.get("layerVisibilityDefaults"),
                         "colorBindings": catalog.get("colorBindings"),
                         "rules": catalog.get("rules"),
                         "reference": reference,
                         "defaults": defaults})
    return {"recipe": RECIPE, "context": context, "items": items}


def _is_art(value):
    return (isinstance(value, dict) and isinstance(value.get("context"), str) and isinstance(value.get("items"), dict)
            and all(isinstance(k, str) and isinstance(v, str) for k, v in value["items"].items()))


def cached_art(folder):
    """The folder's art.json when it has one of the right shape made by this RECIPE, else art_of(folder). Never writes
    the file."""
    try:
        kept = json.loads((Path(folder) / ART_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = None
    return kept if _is_art(kept) and kept.get("recipe") == RECIPE else art_of(folder)


def diff(old, new):
    """The item keys a newer version added, removed and changed (a different hash), each sorted."""
    a, b = old["items"], new["items"]
    return {"added": sorted(k for k in b if k not in a), "removed": sorted(k for k in a if k not in b),
            "changed": sorted(k for k in a if k in b and a[k] != b[k])}


def _safe_key(key):
    parts = Path(key).parts
    return bool(parts) and not Path(key).is_absolute() and ".." not in parts


def carry_rigged(old_folder, new_folder, old, new, min_format=None):
    """Copy the rigged fragments of the items drawn the same in `new` as in `old` from the old version folder to the
    new one; return the manifest keys copied, sorted. Nothing is copied when the scene changed or the old folder has no
    manifest, nor, with `min_format` (the store's current format: catalog_rig.FORMAT), from a manifest of an older
    format (a missing or non-number one is format 1): the new version's store reads such a manifest as empty and
    clears its files at the first generate (catalog_rig.load_manifest). The new manifest is the old one cut down to the copied items (its other fields as they were); with
    nothing copied, neither it nor the shared tracks are written. The old folder is only read.

    The manifest's own keys are compared, not the catalog's items: the colorings of a face share the rig stored under
    their source item (catalog_rig.shared_rigs), and that key is the one whose drawing decides. The base body's
    ("base/-") is carried like an item whose drawing did not change: the context is the same."""
    old_folder, new_folder = Path(old_folder), Path(new_folder)
    if old["context"] != new["context"]:
        return []
    try:
        manifest = json.loads((old_folder / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(manifest, dict) or not isinstance(manifest.get("items"), dict):
        return []
    stored = manifest.get("format", 1)
    if min_format is not None and not (isinstance(stored, (int, float)) and stored >= min_format):
        return []
    carried = []
    for key, entry in manifest["items"].items():
        # the base body is not an item of the catalog: its drawing is in the context, which is the same here
        same = key == BASE_KEY or (key in old["items"] and key in new["items"]
                                   and old["items"][key] == new["items"][key])
        if (same and _safe_key(key) and not (isinstance(entry, dict) and "error" in entry)
                and (old_folder / "rigged" / key).is_dir()):
            shutil.copytree(old_folder / "rigged" / key, new_folder / "rigged" / key, dirs_exist_ok=True)
            carried.append(key)
    if not carried:
        return []
    if (old_folder / "rigged" / "_tracks").is_dir():
        shutil.copytree(old_folder / "rigged" / "_tracks", new_folder / "rigged" / "_tracks", dirs_exist_ok=True)
    cut = {**manifest, "items": {key: manifest["items"][key] for key in carried}}
    (new_folder / MANIFEST).write_text(json.dumps(cut, ensure_ascii=False, indent=1), encoding="utf-8")
    return sorted(carried)
