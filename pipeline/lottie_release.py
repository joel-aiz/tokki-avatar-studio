"""Lottie release: every item's parts as Lottie files of their own, for the service to put together (the studio's
Lottie export is the combination being edited; this is the parts of all items).

This part decides which motions can be released. The verdict is read from the motion's definition alone (the opacity
tracks of the Motion that motions.ALL makes), never from the fragments or the catalog: which items a Mac has made
must not change which motions are blocked.

- ok           a code motion that draws nothing the service cannot stack as a part of its own
- blocked      a code motion whose arm comes in front of the body (motions.ARM_FRONT_TRACKS): those are copies of other
               parts, put at a band that differs per item and shown only while the motion runs
- unsupported  a motion that is not the code's: the ones designers made (user_motions/, u_<name>), released later

The parts of an item (item_parts) are made from its stored pieces (catalog_rig's store), the way catalog_rig.compose
stacks them, one item at a time: a part is one catalog layer of the item (layerKey, at the band its pieces put it), a
Lottie of its own carrying only the bones it hangs from. The service stacks the parts by band as it stacks the layers.

build_release makes the folder: every part of every item as a dotLottie file of its own, and release.json, the list the
service reads (which items and parts there are, at which band, shown when, in which file). The list is written last,
and a folder that already has one is refused (nothing in it is touched): so a folder whose run stopped halfway has no
list, and a list never points at files of another run.

The folder holds the page that shows the parts stacked too (catalog/release/: index.html, viewer.js; the studio's
avatar-core.js and lottie-web copied beside them) with the data it reads as scripts, so it opens from the folder as a file
(a page opened so cannot fetch): data/catalog.js (the catalog with the studio's corrections, the thumbnails in thumbs/),
data/release.js (the list), data/parts-<motion>.js (the Lottie of every part of a motion, written as the parts are made).
"""
import contextlib
import functools
import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import catalog_rig
import fragments
import motion_types
import motions as motion_defs

ROOT = Path(__file__).resolve().parent.parent
RELEASE_FORMAT = 1  # the format of release.json (the list the service reads)

BLOCKED_ARM_FRONT = "몸 앞으로 오는 팔"
UNSUPPORTED_USER_MOTION = "디자이너가 만든 모션은 아직 릴리즈할 수 없습니다"

ARM_FRONT_TRACK_NAMES = frozenset(n for names in motion_defs.ARM_FRONT_TRACKS.values() for n in names)
USER_MOTION_PREFIX = "u_"  # user_motions.py: the name of a motion a designer made


@functools.lru_cache(maxsize=1)
def code_motion_names():
    """The names of the code's motions (motions.ALL), the ones released."""
    return frozenset(make().name for make in motion_defs.ALL)


def motion_status(name, motions=None):
    """{"motion", "status": "ok" | "blocked" | "unsupported", "reason": str | None} of one motion.
    motions: {name: Motion} (default catalog_rig.all_motions()). A name that is not in it is a ValueError."""
    if motions is None:
        motions = catalog_rig.all_motions()
    if name not in motions:
        raise ValueError(f"모르는 모션입니다: {name}")
    if name.startswith(USER_MOTION_PREFIX) or name not in code_motion_names():
        return {"motion": name, "status": "unsupported", "reason": UNSUPPORTED_USER_MOTION}
    if ARM_FRONT_TRACK_NAMES & set(motions[name].opacity):
        return {"motion": name, "status": "blocked", "reason": BLOCKED_ARM_FRONT}
    return {"motion": name, "status": "ok", "reason": None}


def check_motions(names):
    """The verdicts of the motions, grouped: {"ok": [name], "blocked": [{"motion", "reason"}], "unsupported": [...]},
    each in the order of names. A name that is no motion is a ValueError."""
    motions = catalog_rig.all_motions()
    out = {"ok": [], "blocked": [], "unsupported": []}
    for name in names:
        got = motion_status(name, motions)
        if got["status"] == "ok":
            out["ok"].append(name)
        else:
            out[got["status"]].append({"motion": name, "reason": got["reason"]})
    return out


def refusal(names, verdict):
    """The text of a release refused for its motions (build_release's ValueError, the server's 400), or None when none is:
    a heading line, then a line "<motion>: <reason>" for each of the names that is blocked or unsupported in the verdict
    (check_motions' answer for these names), in the order of names. One place says it, so the two cannot say it apart."""
    refused = {r["motion"]: r["reason"] for r in verdict["blocked"] + verdict["unsupported"]}
    if not refused:
        return None
    return "릴리즈할 수 없는 모션이 있습니다:\n" + "\n".join(f"{n}: {refused[n]}" for n in names if n in refused)


# ---------------------------------------------------------------- the parts of an item
UNSUPPORTED_SLOT = "이모지 · 팔레트는 파츠로 내지 않습니다"
UNSUPPORTED_DUPLICATE_LAYERS = "같은 레이어 키의 레이어가 둘인 아이템입니다"
EFFECT_KEY = "effect"  # the layerKey of the effects the pipeline draws (fragments' meta): not a catalog layer
BASE_SLOT = "base"
FACE_SLOT = catalog_rig.FACE_SLOT  # its items are listed as their groups (face_groups), one face a group and a motion
# The motion types an item can bring to a combination, the one the combination moves by first: a special item's (spitem: one
# at a time), else an animal suit's, else the legs-still outfit's (motion_types.type_of_selection's order). The page and the
# service pick a combination's type with it (the list's "typePriority"), "human" when no item brings one.
TYPE_PRIORITY = ("tub", "animal", "cat", "suit", "legfix")


@dataclass
class Part:
    """One Lottie of an item: one catalog layer (kind "layer"), or the face's effects at a band no layer of the
    face has (kind "effect", layer_key "effect"). z: the band times ten, rounded (the service's z-index)."""
    slot: str
    item: str
    layer_key: str
    band: float
    z: int
    kind: str
    visible_when: dict | None
    lottie: dict


class StalePieces(Exception):
    """The item has no stored pieces of the motion, or they were made from the motion as it was (catalog_rig.is_current)."""

    def __init__(self, slot, item, motion):
        super().__init__(f"{slot}/{item}: {motion} 조각이 없거나 낡았습니다. 다시 생성하세요")
        self.slot, self.item, self.motion = slot, item, motion


class ReleaseMismatch(Exception):
    """The pieces hold what the motion's verdict says they cannot (an arm's copies in a motion found ok): the whole
    release stops."""


def _catalog_layers(catalog, slot, item):
    """The item's catalog layers (catalog/fixes.json applied) that have a drawing."""
    specs = (catalog.raw.get("base") or {}).get("layers", []) if slot == BASE_SLOT \
        else (catalog.item(slot, item) or {}).get("layers", [])
    return [layer for layer in specs if (layer.get("assets") or {}).get("svg")]


def item_type(catalog, slot, item):
    """The motion type the item brings to a combination (motion_types.type_of_selection of the item worn alone): "human",
    or the type of a special item (tub, animal, cat), of an animal suit (suit), of an outfit drawn with too many points to
    move with the legs (legfix)."""
    return motion_types.type_of_selection(catalog, {slot: _source(catalog, slot, item)})[0]


def rank_of(motion_type):
    """Where the type stands in TYPE_PRIORITY (0 moves a combination before any other); "human" is last."""
    return TYPE_PRIORITY.index(motion_type) if motion_type in TYPE_PRIORITY else len(TYPE_PRIORITY)


def combination_type(types):
    """The motion type a combination moves by, from the types of the items it wears: the first of TYPE_PRIORITY that any
    item has, else "human" (what motion_types.type_of_selection says of the selection)."""
    return next((t for t in TYPE_PRIORITY if t in set(types)), "human")


def item_supported(catalog, slot, item):
    """(released?, why not or None) of one item: not the emoji and the palettes, not one with two catalog layers of one
    layerKey (one part each key: both would be drawn as one). An item of a motion type other than the person's (a special
    item, an animal suit, an outfit of too many points) is released: its parts are made as that type moves, and the
    other items have the parts of that type's version beside theirs (item_parts' motion_type, the list's "variants")."""
    if slot == "emoji" or catalog.kind(slot) == "palette":
        return False, UNSUPPORTED_SLOT
    item = _source(catalog, slot, item)  # (a face group: its face's)
    if slot != BASE_SLOT and catalog.item(slot, item) is None:
        raise ValueError(f"모르는 아이템입니다: {slot}/{item}")
    keys = [layer["layerKey"] for layer in _catalog_layers(catalog, slot, item)]
    if len(keys) != len(set(keys)):
        return False, UNSUPPORTED_DUPLICATE_LAYERS
    return True, None


def _visible_when(catalog, slot, item, layer_key):
    declared = next((layer.get("visibleWhen") for layer in _catalog_layers(catalog, slot, item)
                     if layer["layerKey"] == layer_key), None)
    return declared or catalog.visibility_defaults.get(layer_key)


def _name_groups_by_id(items):
    """Color groups "<name>#c:<id>" (svg_to_lottie) named "<id>": the service colors a part's group of that name."""
    for it in items:
        if it.get("ty") == "gr":
            if "#c:" in it.get("nm", ""):
                it["nm"] = it["nm"].partition("#c:")[2]
            _name_groups_by_id(it.get("it", []))


def item_parts(catalog, manifest, slot, item, motion, motion_type=None):
    """The item's parts for the motion, bottom to top (by band; of equal bands the one compose_layers draws over the
    other last), from its stored pieces. motion_type: the type the combination moves by (default: the item's own, item_type):
    the bone tracks are that type's version of the motion, and the item's fragments of it where it keeps some (the body,
    and the outfits that go with the legs). StalePieces when the pieces, or the type's tracks, are missing or not current."""
    src = catalog_rig.rig_source(catalog_rig.shared_rigs(catalog), slot, item)
    key = "/".join(src)
    entry = (manifest.get("items") or {}).get(key)
    motion_type = item_type(catalog, slot, item) if motion_type is None else motion_type
    tracks_path = catalog_rig.variant_tracks_path(motion, motion_type)
    if not entry or not catalog_rig.is_current(manifest, key, motion) or not tracks_path.exists():
        raise StalePieces(slot, item, motion)
    tracks = catalog_rig.with_accessory_tracks(json.loads(tracks_path.read_text()))
    name, own = catalog_rig.type_fragment(entry, src, motion, motion_type)
    static = json.loads(catalog_rig.static_path(*src).read_text())
    moving = json.loads(catalog_rig.fragment_path(*src, name).read_text()) if own else None
    meta = {}
    for frag in (static, moving):
        if frag is not None:
            meta.update({m["nm"]: m for m in frag["meta"]["layers"]})
    # as catalog_rig._stack: the face items give way while the face says something
    span = (manifest.get("motions") or {}).get(motion, {}).get("faceSpan")
    fade = fragments.eye_cover_opacity(span, tracks["op"], manifest.get("eyeCoverFade", fragments.EYE_COVER_FADE))
    item_fade = fragments.eye_cover_opacity(span, tracks["op"], manifest.get("faceItemFade", fragments.FACE_ITEM_FADE))
    one = {"slot": slot, "item": item, "static": static, "motion": moving,
           "visible": {m["layerKey"] for m in meta.values()}, "effects": True,
           "coversEyes": bool(entry.get("coversEyes")), "faceItem": slot == catalog_rig.EYE_COVER_SLOT}
    drawn, bones = fragments.compose_layers(tracks, [one], fade, item_fade)  # (top first)
    bone_of = {b["ind"]: b for b in bones}
    # an effect drawn at the band of exactly one of the item's layers goes with it (the face's own effects, between
    # its layers); the others are parts of their own, one a band
    layer_groups = {(m["layerKey"], m["band"]) for m in meta.values() if m["layerKey"] != EFFECT_KEY}
    groups = {}
    for layer in drawn:
        m = meta[layer["nm"]]
        group = (m["layerKey"], m["band"])
        if m["layerKey"] == EFFECT_KEY:
            same_band = [g for g in layer_groups if g[1] == m["band"]]
            if len(same_band) == 1:
                group = same_band[0]
        groups.setdefault(group, []).append(layer)
    colors = catalog.colors({})  # the default palette, baked
    parts = []
    for (layer_key, band), layers in groups.items():
        chain = {}
        for layer in layers:
            parent = layer.get("parent")
            while parent is not None and parent not in chain:
                chain[parent] = bone_of[parent]
                parent = bone_of[parent].get("parent")
        for layer in layers:
            catalog_rig.recolor_shapes(layer.get("shapes", []), colors)
            _name_groups_by_id(layer.get("shapes", []))
        effect = layer_key == EFFECT_KEY
        lottie = {"v": "5.7.0", "fr": tracks["fr"], "ip": 0, "op": tracks["op"],
                  "w": catalog_rig.CANVAS[0], "h": catalog_rig.CANVAS[1], "ddd": 0,
                  "nm": f"{slot}.{item}.{layer_key}.{band}", "assets": [],
                  "layers": layers + [b for ind, b in sorted(chain.items())]}
        parts.append(Part(slot, item, layer_key, band, int(round(band * 10)), "effect" if effect else "layer",
                          None if effect else _visible_when(catalog, slot, item, layer_key), lottie))
    # groups come top first (compose_layers' order): reversed, then by band (stable), bottom to top
    return sorted(reversed(parts), key=lambda p: p.band)


# ---------------------------------------------------------------- the release folder
DOTLOTTIE_GENERATOR = "avatar-studio"  # (the manifest.json of a .lottie names its maker)
ZIP_TIME = (1980, 1, 1, 0, 0, 0)  # the same part, the same bytes: no clock in the file
ARM_COPY_KEYS = ("top", "setup", "body", "bottom")  # the layers an arm's copies in front of the body are made of


def animation_id(name):
    """The id of the animation in a .lottie: its Lottie's name with every character a file name could mind written "_"."""
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(name or "")).strip("_") or "animation"


def _safe_name(name):
    """A folder or file name from an id: [A-Za-z0-9_.-] only, never "." or ".."."""
    out = re.sub(r"[^A-Za-z0-9_.-]", "_", str(name))
    return "_" if out in ("", ".", "..") else out


def _band_text(band):
    """628.5 -> "628_5", 720.0 -> "720", -1 -> "-1" (a band in a file name)."""
    band = float(band)
    return (str(int(band)) if band.is_integer() else str(band)).replace(".", "_")


def write_dotlottie(path, lottie):
    """Write the Lottie as a dotLottie v1 file: a zip of manifest.json and animations/<id>.json, nothing else. The zip is
    made under a temporary name next to the file and moved into place (a file that is there is never half replaced).
    The folder is made. Returns the bytes written. OSError when it cannot write (nothing is left behind)."""
    path = Path(path)
    anim_id = animation_id(lottie.get("nm"))
    manifest = {"version": "1", "generator": DOTLOTTIE_GENERATOR, "author": DOTLOTTIE_GENERATOR,
                "animations": [{"id": anim_id, "playMode": "normal"}]}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in (("manifest.json", manifest), (f"animations/{anim_id}.json", lottie)):
                info = zipfile.ZipInfo(name, date_time=ZIP_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, json.dumps(data, separators=(",", ":")))
        tmp.replace(path)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)  # (it is gone once it was moved)
    return path.stat().st_size


def face_groups(catalog):
    """[(group, the item its parts are made of)] of the face slot's item groups (인상 1 to 4), in the catalog's order: the
    group's defaultItemId when the slot has it, else the group's first item. The faces of a group are one drawing (the
    motion acts the expression: the -02 to -06 drawings are only in their .lottie), so a release makes one face a group."""
    spec = catalog.slots.get(FACE_SLOT) or {}
    items = spec.get("items", [])
    ids = {i["id"] for i in items}
    out = []
    for group, g in (spec.get("itemGroups") or {}).items():
        members = [i["id"] for i in items if i.get("group") == group]
        source = g.get("defaultItemId") if g.get("defaultItemId") in ids else (members[0] if members else None)
        if source:
            out.append((group, source))
    return out


def face_id(group, motion):
    """The id of a group's face in a motion: <group>-<motion> (faceexpression001-wave). The service reads the group as what
    comes before the last "-" of an id, as it does of the catalog's (faceexpression001-04)."""
    return f"{group}-{motion}"


def _face_target(catalog, slot, item):
    """(slot, item) as the release lists it: a face of a group is the group, anything else itself."""
    if slot == FACE_SLOT:
        found = catalog.item(slot, item)
        if found and found.get("group") in dict(face_groups(catalog)):
            return slot, found["group"]
    return slot, item


def _source(catalog, slot, item):
    """The catalog item a listed item is made of: a face group's (face_groups), else the item."""
    if slot == FACE_SLOT:
        return dict(face_groups(catalog)).get(item, item)
    return item


def _targets(catalog):
    """(slot, item) of everything a release looks at: the base, and every item of an asset slot (not the emoji: those
    and the palettes are no parts), in the catalog's order; the faces as their groups (face_groups), one each."""
    out = [(BASE_SLOT, "-")]
    for slot, spec in catalog.slots.items():
        if catalog.kind(slot) == "asset" and slot != "emoji":
            out += list(dict.fromkeys(_face_target(catalog, slot, it["id"]) for it in spec.get("items", [])))
    return out


def release_items(catalog):
    """[(slot, item)] the release makes parts of: the base and every item item_supported accepts, as catalog items (what the
    pieces are made for and what build_release's items take): a face group is the face it is made of (face_groups)."""
    return [(slot, _source(catalog, slot, item)) for slot, item in _targets(catalog) if item_supported(catalog, slot, item)[0]]


def unsupported_items(catalog):
    """[{"slot", "item", "reason"}] of the items a release lists as unsupported (item_supported's reason)."""
    out = []
    for slot, item in _targets(catalog):
        ok, why = item_supported(catalog, slot, item)
        if not ok:
            out.append({"slot": slot, "item": item, "reason": why})
    return out


def _part_files(parts):
    """The file name of each part (of one item in one motion): <layerKey>.lottie, and <layerKey>.<band>.lottie (the "." of
    a band written "_") when the item has two parts of that layerKey."""
    count = {}
    for p in parts:
        count[p.layer_key] = count.get(p.layer_key, 0) + 1
    return [f"{_safe_name(p.layer_key)}.lottie" if count[p.layer_key] == 1
            else f"{_safe_name(p.layer_key)}.{_band_text(p.band)}.lottie" for p in parts]


def _variant_types(own, present):
    """The types of the release's items (present) whose version of an item's parts the page needs: a combination moves by
    the type that comes first in TYPE_PRIORITY among its items', so an item of type `own` is worn in combinations of its own
    type (its own parts) or of one that comes before it: a person's item in all of them, a suit's in the special items',
    a special item's in none but its own."""
    return [t for t in TYPE_PRIORITY if t in present and rank_of(t) < rank_of(own)]


def _write_parts(out_dir, motion, slot, item, parts, names, suffix=""):
    """Write the .lottie file of each part (the name of a file with `suffix` before its extension) and return
    ([the list's entry of each], [(the page's key, Lottie) of each], the bytes written)."""
    listed, in_page, total = [], [], 0
    for part, name in zip(parts, names):
        stem = Path(name).stem + suffix
        rel = Path("lottie", _safe_name(motion), _safe_name(slot), _safe_name(item), f"{stem}.lottie")
        try:
            size = write_dotlottie(out_dir / rel, part.lottie)
        except OSError as err:
            raise _cannot_write(out_dir / rel, err) from err
        total += size
        listed.append({"layerKey": part.layer_key, "band": part.band, "z": part.z, "kind": part.kind,
                       "visibleWhen": part.visible_when, "file": rel.as_posix(), "bytes": size})
        in_page.append((f"{slot}/{item}/{stem}", part.lottie))  # (the page's key: the file's name without .lottie)
    return listed, in_page, total


def _write_variant(out_dir, motion, slot, item, own, known, parts, motion_type):
    """The item's version of the motion for a combination type, beside its own parts: None when no part of it differs
    from the own parts (the page then draws those), else ([the list's entry of each part], [(page key, Lottie) of the new
    files], the bytes written). known: {(layerKey, band): [(Lottie, the list's entry, is it the item's own part)]} of the
    files the item already has in the motion, which this adds the new ones to: a part that is the same Lottie as one of them
    (the own part, or the same part of another type: tub and cat move every item but the cat's alike) is that file."""
    found = [next(((e, mine) for lottie, e, mine in known.get((p.layer_key, p.band), []) if lottie == p.lottie), None)
             for p in parts]
    if len(parts) == len(own) and all(f is not None and f[1] for f in found):
        return None
    names = _part_files(parts)
    fresh = [i for i, f in enumerate(found) if f is None]
    written, in_page, total = _write_parts(out_dir, motion, slot, item, [parts[i] for i in fresh],
                                           [names[i] for i in fresh], f"@{motion_type}")
    entries = dict(zip(fresh, written))
    for i, entry in entries.items():
        known.setdefault((parts[i].layer_key, parts[i].band), []).append((parts[i].lottie, entry, False))
    return [found[i][0] if found[i] is not None else entries[i] for i in range(len(parts))], in_page, total


def _check_arm_copies(catalog, slot, item, motion, parts):
    """The pieces of a motion the check let through hold a part of the body, the top, the setup or the bottom at a band
    the catalog does not have for its layer: an arm's copy (motions.ARM_FRONT_TRACKS). The check was wrong."""
    for p in parts:
        if p.layer_key in ARM_COPY_KEYS and p.band != catalog.bands.get(p.layer_key):
            raise ReleaseMismatch(
                f"모션 {motion}, 아이템 {slot}/{item}: {p.layer_key} 파츠가 카탈로그의 위치({catalog.bands.get(p.layer_key)})가 "
                f"아닌 {p.band:g}에 있습니다. 몸 앞으로 오는 팔의 사본으로 보입니다. 모션 판정과 조각이 어긋나서 릴리즈를 멈춥니다")


def _cannot_write(path, err):
    return ValueError(f"릴리즈 폴더에 쓸 수 없습니다: {path} ({err.strerror or err})")


# ---------------------------------------------------------------- the page in the folder
PAGE_SOURCES = {  # the page's files in the folder, and where the repo has them (the core is the studio's own file)
    "index.html": ROOT / "catalog" / "release" / "index.html",
    "viewer.js": ROOT / "catalog" / "release" / "viewer.js",
    "avatar-core.js": ROOT / "catalog" / "studio" / "avatar-core.js",
    "vendor/lottie.min.js": ROOT / "catalog" / "vendor" / "lottie.min.js",
}
# what the page's core never reads of the catalog (asset paths: the files are not in the folder; prices; the tag texts)
UNREAD_TOP = ("paletteSchemas", "tags", "chatImageLayers")


def _parts_path(out_dir, motion):
    return out_dir / "data" / f"parts-{_safe_name(motion)}.js"


class _PartsFile:
    """data/parts-<motion>.js, written as the parts are made: window.PARTS[motion] = {"<slot>/<item>/<file name without .lottie>":
    <Lottie>, ...}. add() appends the parts of one item, finish() closes the object. Each call opens the file to append to it and
    holds none open: a run that stops leaves a file that is not closed, in a folder that has no list. An OSError is the caller's to say."""

    def __init__(self, path, motion):
        self.path, self.empty = path, True
        path.write_text(f"window.PARTS = window.PARTS || {{}};\nwindow.PARTS[{json.dumps(motion)}] = {{", encoding="utf-8")

    def _append(self, text):
        with self.path.open("a", encoding="utf-8") as f:
            f.write(text)

    def add(self, entries):
        """[(key, Lottie)]: nothing for none (no comma is left in the object either way)."""
        text = ",".join(f"{json.dumps(key)}:{json.dumps(lottie, separators=(',', ':'))}" for key, lottie in entries)
        if text:
            self._append(text if self.empty else "," + text)
            self.empty = False

    def finish(self):
        self._append("};\n")


def _without(mapping, *keys):
    return {k: v for k, v in mapping.items() if k not in keys}


def _bare(layers):
    return [_without(layer, "assets") for layer in layers or []]


def _viewer_catalog(catalog):
    """The catalog the page's core reads (catalog.raw, the studio's corrections applied), without what it never reads (UNREAD_TOP,
    the layers' asset paths, the items' prices, the item groups' picture paths). Its own copy: catalog.raw is not changed."""
    raw = catalog.raw
    out = _without(raw, *UNREAD_TOP)
    out["base"] = {**(raw.get("base") or {}), "layers": _bare((raw.get("base") or {}).get("layers"))}
    out["slots"] = {}
    for key, spec in raw.get("slots", {}).items():
        slot = _without(spec, "itemGroups", "items")
        if "itemGroups" in spec:
            slot["itemGroups"] = {gid: _without(g, "thumbnailUrl") for gid, g in spec["itemGroups"].items()}
        slot["items"] = [{**_without(item, "monetization"), "layers": _bare(item.get("layers"))} for item in spec.get("items", [])]
        out["slots"][key] = slot
    return out


def _thumbnails(catalog, records):
    """{"slot/item": the item's thumbnail: its most filled-in layer PNG (tools/build_catalog_viewer.item_thumbnails)} of the items
    the list has, as paths in the catalog's folder."""
    import build_catalog_viewer  # (here, not above: it imports the modules that import this one. tools/ is on the path since catalog_store)
    listed = {(r["slot"], r.get("source", r["item"])) for r in records}  # (a face group shows its source's picture)
    pared = {"slots": {slot: {"items": [i for i in spec.get("items", []) if (slot, i["id"]) in listed]}
                       for slot, spec in catalog.raw.get("slots", {}).items()}}
    return build_catalog_viewer.item_thumbnails(pared, catalog.dir)


def _put(path, text):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError as err:
        raise _cannot_write(path, err) from err


def _copy(src, dst):
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    except OSError as err:
        raise _cannot_write(dst, err) from err


def _write_page(catalog, out_dir, listing, parts_files):
    """The page of the folder: its files (PAGE_SOURCES), the thumbnails (thumbs/<slot>/<item>.png, the item's own picture), the
    data it reads as scripts (data/catalog.js, data/release.js) and the end of every parts file (_PartsFile, the motions').
    ValueError (_cannot_write) for what cannot be written."""
    for rel, src in PAGE_SOURCES.items():
        _copy(src, out_dir / rel)
    thumbs = {}
    for key, png in sorted(_thumbnails(catalog, listing["items"]).items()):
        slot, _, item = key.partition("/")
        rel = f"thumbs/{_safe_name(slot)}/{_safe_name(item)}.png"
        _copy(catalog.dir / png, out_dir / rel)
        thumbs[key] = rel
    compact = {"ensure_ascii": False, "separators": (",", ":")}
    _put(out_dir / "data" / "catalog.js",
         "// generated by pipeline/lottie_release.py: the catalog the page's core reads. Do not edit\n"
         f"window.AVATAR_CATALOG = {json.dumps(_viewer_catalog(catalog), **compact)};\n"
         f"window.AVATAR_THUMBS = {json.dumps(thumbs, **compact)};\n"
         "window.AVATAR_FILES = {};\n")
    _put(out_dir / "data" / "release.js", f"window.RELEASE = {json.dumps(listing, **compact)};\n")
    for parts_file in parts_files:
        try:
            parts_file.finish()
        except OSError as err:
            raise _cannot_write(parts_file.path, err) from err


def build_release(catalog, motions, out_dir, *, items=None, marks=None, progress=None, manifest=None):
    """Make the release folder of the motions in out_dir: lottie/<motion>/<slot>/<item>/<layerKey>[.<band>].lottie for
    every part of every item (items: [(slot, item)], default _targets(catalog): the base and every item of an asset slot,
    the ones item_supported refuses listed as "unsupported" with their reason, not left out), and release.json.

    The stored pieces must be made (catalog_rig.generate): an item that has none for a motion, or not current ones,
    is listed as "stale" and the rest go on; any other failure of an item and a motion is listed "failed". A failure
    is one {"slot", "item", "motion", "error"} of the summary, and the item's "parts" holds the motions that went well.
    An item is "unsupported" (item_supported: listed with its reason, no files), "failed", "stale" or "ok", in that
    precedence. ValueError (Korean), before anything is written, when a motion cannot be released (check_motions: a
    line for each) or is not in the store, or an item is not in the catalog; ValueError when the folder cannot be made
    or written, and no release.json then; ReleaseMismatch when the pieces hold what the check says a motion cannot.
    Each part of the list carries "bytes": the size of its .lottie file on disk (what the service downloads; the page shows it).
    Each item carries "motionType": "human", or the type it brings to a combination (item_type), and the list "typePriority"
    (TYPE_PRIORITY): a combination moves by the first of them that an item it wears has, "human" if none ("typeLabels": the
    types' names for the page). An item's "parts" are
    made as its own type moves it. When the release has items of other types, an item also has "variants":
    {motion: {type: [parts]}}, its parts as a combination of that type moves it, listed only where they differ from "parts"
    (a part that is the same Lottie is the same file, "bytes" counted once; the files of the others are named
    <layerKey>@<type>.lottie). A type of a motion that could not be made is null there (the page cannot draw such a combination).
    release.json is written last, under a temporary name and moved into place. out_dir must not hold a release.json
    already: that is a ValueError (a new folder is needed) before anything is written or deleted, because the new
    files would overwrite the ones the old list points at, and a run that stops halfway would leave that list.

    The page that shows the parts stacked goes in the folder too (the module's docstring): its files (PAGE_SOURCES, a
    ValueError before anything is written when one is not there), the thumbnails of the items listed, and the data it
    reads as scripts, data/parts-<motion>.js written part by part as the files are. All of it comes before release.json.

    marks: {"slot/item": ["신규" | "다시 맞춰야 함"]} from the caller, written as they are to the item's "marks".
    progress(done, total, message) after each item. manifest: the store's (default catalog_rig.load_manifest()).
    Returns {"motions": [name], "items": how many items have files, "parts": n, "bytes": n, "unsupported":
    [{"slot", "item", "reason"}], "failed": [...]}."""
    names = list(dict.fromkeys(motions))
    if not names:
        raise ValueError("릴리즈할 모션을 고르세요")
    refused = refusal(names, check_motions(names))
    if refused:
        raise ValueError(refused)
    dashed = [n for n in names if "-" in n]
    if dashed:
        raise ValueError(f"모션 이름에 '-'가 있어 얼굴 id(<인상>-<모션>)를 만들 수 없습니다: {', '.join(dashed)}")
    out_dir = Path(out_dir)
    try:
        has_list = (out_dir / "release.json").exists()
    except OSError as err:
        raise _cannot_write(out_dir, err) from err
    if has_list:
        raise ValueError(f"이 폴더에는 이미 릴리즈 목록(release.json)이 있습니다. 새 폴더에 만드세요: {out_dir}")
    gone = [str(src) for src in PAGE_SOURCES.values() if not src.is_file()]
    if gone:
        raise ValueError(f"보기 페이지의 파일을 찾을 수 없습니다: {', '.join(gone)}")
    manifest = catalog_rig.load_manifest() if manifest is None else manifest
    made = manifest.get("motions") or {}
    absent = [n for n in names if n not in made]
    if absent:
        raise ValueError(f"조각 저장소에 없는 모션입니다. 먼저 생성하세요: {', '.join(absent)}")
    marks = marks or {}
    records = []
    groups = dict(face_groups(catalog))
    for slot, item in dict.fromkeys(_targets(catalog) if items is None else (_face_target(catalog, *i) for i in items)):
        ok, why = item_supported(catalog, slot, item)  # (ValueError for an item that is not in the catalog)
        rec = {"slot": slot, "item": item, "status": "ok" if ok else "unsupported", "reason": why,
               "motionType": item_type(catalog, slot, item), "marks": list(marks.get(f"{slot}/{item}", [])), "parts": {}}
        if slot == FACE_SLOT and item in groups:  # (one face a group: made of its source, named <group>-<motion>)
            members = [i["id"] for i in catalog.slots[slot]["items"] if i.get("group") == item]
            rec.update(group=item, source=groups[item], ids={n: face_id(item, n) for n in names},
                       marks=list(dict.fromkeys(m for i in members for m in marks.get(f"{slot}/{i}", []))))
        records.append(rec)
    try:
        (out_dir / "lottie").mkdir(parents=True, exist_ok=True)
        (out_dir / "data").mkdir(exist_ok=True)
        parts_files = {motion: _PartsFile(_parts_path(out_dir, motion), motion) for motion in names}  # (the page's, begun)
    except OSError as err:
        raise _cannot_write(out_dir, err) from err
    todo = [r for r in records if r["status"] != "unsupported"]
    present = {r["motionType"] for r in todo} - {"human"}  # the types the items built bring: a combination may move by any of them
    report = progress or (lambda done, total, message: None)
    report(0, len(todo), f"{len(todo)}개 아이템 조립")
    failed, total_parts, total_bytes = [], 0, 0
    for done, rec in enumerate(todo, 1):
        slot, item = rec["slot"], rec.get("source", rec["item"])  # (a face group: made of its source item)
        errors, other = [], False
        for motion in names:
            try:
                parts = item_parts(catalog, manifest, slot, item, motion)
            except StalePieces as err:
                failed.append({"slot": slot, "item": rec["item"], "motion": motion, "error": str(err)})
                errors.append(str(err))
                continue
            except Exception as err:  # noqa: BLE001 - one item and motion failing must not stop the others
                text = f"{type(err).__name__}: {err}"
                failed.append({"slot": slot, "item": rec["item"], "motion": motion, "error": text})
                errors.append(f"{slot}/{item}: {motion} {text}")
                other = True
                continue
            _check_arm_copies(catalog, slot, item, motion, parts)  # (after the try: this stops the release)
            named = rec["ids"][motion] if "ids" in rec else item  # (the folder and the page's key: a face's id in the motion)
            listed, in_page, size = _write_parts(out_dir, motion, slot, named, parts, _part_files(parts))
            total_bytes += size
            versions = {}  # the item's parts as the other motion types move it (only where they differ from its own)
            known = {(p.layer_key, p.band): [(p.lottie, entry, True)] for p, entry in zip(parts, listed)}
            for vtype in _variant_types(rec["motionType"], present):
                try:
                    parts_of_type = item_parts(catalog, manifest, slot, item, motion, vtype)
                except StalePieces as err:
                    failed.append({"slot": slot, "item": rec["item"], "motion": motion, "error": f"{vtype}: {err}"})
                    versions[vtype] = None  # (the page says the combination cannot be drawn: it has no parts of that type)
                    continue
                version = _write_variant(out_dir, motion, slot, named, parts, known, parts_of_type, vtype)
                if version is not None:
                    versions[vtype] = version[0]
                    in_page += version[1]
                    total_parts += len(version[1])  # (the files it wrote: a part that is the item's own is counted once)
                    total_bytes += version[2]
            try:
                parts_files[motion].add(in_page)
            except OSError as err:
                raise _cannot_write(parts_files[motion].path, err) from err
            total_parts += len(listed)
            rec["parts"][motion] = listed
            if versions:
                rec.setdefault("variants", {})[motion] = versions
        if errors:
            rec["status"] = "failed" if other else "stale"
            rec["reason"] = "; ".join(dict.fromkeys(errors))
        report(done, len(todo), f"{rec['slot']}/{rec['item']}")
    listing = {"format": RELEASE_FORMAT, "catalogVersion": catalog.version, "typePriority": list(TYPE_PRIORITY),
               "typeLabels": {t: motion_types.TYPES[t] for t in TYPE_PRIORITY},
               "builtAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "motions": [{"name": n, "frames": made[n]["frames"], "fps": made[n]["fps"], "hash": made[n]["motionHash"],
                            "hairVersion": manifest.get("hairVersion"), "hairSettings": manifest.get("hairSettings") or {}}
                           for n in names],
               "items": records}
    _write_page(catalog, out_dir, listing, parts_files.values())  # (before the list: the list is what says the folder is whole)
    path, tmp = out_dir / "release.json", out_dir / "release.json.tmp"
    try:
        tmp.write_text(json.dumps(listing, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        tmp.replace(path)
    except OSError as err:
        raise _cannot_write(path, err) from err
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
    return {"motions": names, "items": sum(1 for r in records if r["parts"]), "parts": total_parts, "bytes": total_bytes,
            "unsupported": [{"slot": r["slot"], "item": r["item"], "reason": r["reason"]}
                            for r in records if r["status"] == "unsupported"],
            "failed": failed}
