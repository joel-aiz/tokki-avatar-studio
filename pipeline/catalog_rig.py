"""Rigged catalog items: shared motion tracks, a static fragment per item, motion fragments only where needed.

usage:
  .venv/bin/python pipeline/catalog_rig.py --set sets.json [--name NAME]   items of a saved set
  .venv/bin/python pipeline/catalog_rig.py --items hair/hair028 setup/setup001 ...
  .venv/bin/python pipeline/catalog_rig.py --reference                      the avatar.png set
  options: --motions idle smile ...   --force (regenerate up-to-date items)   --progress-json

Every avatar shares the base body and face, so an item can be rigged on its own
and stacked later. The store (manifest format 4; rigged/ is the catalog version's own, RIGGED):

  rigged/manifest.json                  motions (hash, face span), items (what each has)
  rigged/_tracks/<motion>.json          the motion's bone tracks, pivot-free: shared by all items
  rigged/_tracks/<motion>@<type>.json   its version for a motion type (special items; motion_types)
  rigged/<slot>/<item>/static.json      the item at rest: made once, whatever the motion
  rigged/<slot>/<item>/<motion>.json    only the layers the motion changes (none: no file)

A layer needs a motion fragment when the motion bends it (skinned outfit,
arms moving), morphs it (mouth, lids), fades it (effects) or tints its color
(fragments.needs_motion); anything else just follows its bone. Fragments name
their parent bones and carry those bones' pivots, so compose() builds each
item's bone layers from the tracks (see fragments.py).

An item is rigged in a scene of the base body + face, the sample face
(faceexpression001-01) and the item, so the rig and the generated effects
(tears, lids, marks, the cheek flush, ...) come out the same in every item's
scene. The effects belong to the face expression item; they are placed from the
face (eyes, mouth), so a face looks the same whatever else is worn. Each fragment layer carries its
layerKey and band (catalog layerBands; effects get a band that puts them where
the full-avatar pipeline draws them), so compose() can stack any combination.
Face items that hide the eyes (covers_eyes) are dimmed during expressions.

The six colorings of a face (a catalog item group: 인상 1 is faceexpression001-01 to -06) are
the same drawing, so they share one rig: an item drawn the same as an earlier item of its
group is stored under that item (shared_rigs), and picking another coloring needs no rigging.

A motion fragment is current while its motionHash matches the motion's; a
changed motion makes only its own fragments stale. --force remakes everything
requested (the static fragment too).
"""
import argparse
import dataclasses
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

import accessories
import app_paths
import hair_motion
from auto_rig import ARM_FRONT, ARM_FRONT_COVER, ARM_FRONT_EDGE, ARM_FRONT_FORE, arm_front_side, build_rig
import motion_types
from catalog_model import FIXES, Catalog
from catalog_scene import REFERENCE_SELECTION, write_scene
from export_lottie import export_lottie, track_prop
from generated import CONFETTI_COUNT, confetti_layout
from fragments import EYE_COVER_FADE, FACE_ITEM_FADE, REST, compose_layers, eye_cover_opacity, item_fragment, \
    motion_hash, motion_layers, motion_tracks
from raster import part_mask
from rig_model import Motion
import catalog_store
import motions as motion_defs
import user_motions

ROOT = Path(__file__).resolve().parent.parent
# env: a separate store (tests); else the version in use keeps its own (a plain folder: catalog/rigged, as before)
RIGGED = Path(os.environ.get("AVATAR_RIGGED_DIR") or catalog_store.work_path("rigged", ROOT / "catalog" / "rigged"))
WORK = Path(os.environ.get("AVATAR_CATALOG_ITEMS_DIR") or app_paths.data_path("build", "catalog_items"))
CANVAS = (545, 763)
PARTS = "v1"  # the parts system the motions are made with (docs/parts-v2.md): the pipeline reads v1 only, v2 is the 리깅 테스트's
BAKE_STEP = 2
FORMAT = 51  # 51: an outfit of too many points stays as drawn and keeps the legs still (legfix), the body and the limbs' items keep legfix fragments; 5: outfits cut at their arm / leg / torso borders, leg bones; 6: skirts flare with the legs; 7: a line across both legs is cut between them, not a skirt; 8: faces get lower lids (a smiling eye); 9: faces get confetti (celebrate); 10: drawn teeth ride the mouth bone; 11: (muscle lines, dropped); 12: faces without brows get cartoon brows; 13: 인상 1's are the muscle over the eye; 14: soft, skin-colored; 15: 인상 1 shows them on its lids; 16: soft dark circles, no one-eyed brow look; 17: 인상 4 shows them on its lids; 18: 인상 3 too, worried dots slant; 19: copies of the right arm drawn in front (think); 20: the torso keeps the right shoulder under the arm; 21: the arm copies carry the hand's items and the outfit over the skin arm; 22: the arm in front is outlined, a sleeveless edge copied apart; 23: the copy's forearm drawn over its upper arm; 24: the copies under hats and glasses, forearms over all upper arms, covers kept at rest; long gloves, sleeve bands and underlays cut anew; 25: a held item's copy over the rest-only pieces; 26: what the hand holds goes while the hands gesture; 27: spitem003 cut into a body and paws and legs of its own (special_limbs); 28: its paws cut along the drawn side, turning round the middle of their root; 29-30: (a straight sleeve, dropped); 31: back to 28; 32: what is on the face rides a features bone, the nose, the ears and the back hair bones of their own (a turning head); 33: a back item bends as a tail only when it is one (tailsway), the rest one piece on root; 34: faces get the big sweat drop of sorry (sorry_drop); 35: the ear drawn into the face outline is a part of its own (earR), no ear morphs; 36: faces get the heart of thanks over the hand (thanks_heart); 37: faces get the wink's star (wink_star) and the heartbeat rings on the chest (beat_a, beat_b); 38: one soft heartbeat glow for the rings (heartbeat); 39: the glow a heart, bigger; 40: clearer; 41: what the hand holds over the arm's copies (no flicker as it fades); 42: faces get the heart of thanks where the heart beats too (thanks_heart_chest: a special item's); 43: faces get a straight-lidded look (lids "flat", no arch) and a straight mouth (mouth "flat"), and a thought bubble with "..." (thought, thought_dot1-3), for unamused; 44: faces get the light bulb of realize (bulb, bulb_rays); 45: faces get three twinkles by the head (twinkle_a-c: the 리깅 tab's 반짝반짝); 46: outfits get a web between each sleeve and the torso and a lining down a sleeve narrower than the arm (splitting._webs), the seams eased (regions._eased); 47: a thread along an arm's seam goes to the side it belongs to (splitting._threads); 48: copies of the screen-left arm drawn in front too, under the right's (auto_rig.arm_front_copies side "L"); the line between the legs whole with the right leg (splitting.DIVIDER_LEG); an animal suit and the body under it made with the suit's version of each motion, its arms still (TYPE_FRAGMENTS); 49: what the screen-left hand alone holds goes while that arm moves (held_L), and an item's entry names the tracks of what a hand holds ("held": is_live); 50: a box carried in both arms is one piece on root, gone while an arm or a leg moves (auto_rig.held_whole, held_all)
FACE_SLOT, SAMPLE_FACE = "faceexpression", "faceexpression001-01"
# faces the effects are fitted to (인상 1-4): a face with lids and brows drawn in (002, 004) moves them too;
# a face drawn with pupils only (003) gets its effects around eyes that are not drawn
SUPPORTED_FACE_PREFIXES = ("faceexpression001-", "faceexpression002-", "faceexpression003-", "faceexpression004-")
EYE_COVER_SLOT = "faceitem"
EYE_COVER_OPAQUE, EYE_COVER_RATIO = 0.8, 0.5  # opacity counted as covering; share of the eyes covered

# generated effects -> band (catalog layerBands: face 450, facedeco 495, core_hair 540,
# faceexpression 720, faceitem 810, headitem 855): where the full pipeline draws them
EFFECT_BANDS = {
    "fear_shade": 451,                                    # on the face, under the cheek blush
    "flush": 452,                                         # shy flush: on the face, under the cheek blush
    "expr_brows": 600,                                    # cartoon brows: over the hair, under hoods, hats, glasses
    "expr_ridge": 600,
    "gloom": 541,                                         # over the core hair, under the cap
    **{n: 811 for n in ("tear_l1", "tear_l2", "tear_r1", "tear_r2",
                        "heart_eyes", "heart_echo1", "heart_echo2")},  # in front of the glasses
    **{n: 1000 for n in ("sweat", "sweat_drops", "cold_sweat", "exclaim", "zzz", "zigzag", "tension",
                         "anger", "question", "thought", "thought_dot1", "thought_dot2", "thought_dot3", "bulb", "bulb_rays", "twinkle_a", "twinkle_b", "twinkle_c", "sparkle", "swirl", "star_a", "star_b", "sigh", "sorry_drop", "thanks_heart",
                         "thanks_heart_chest", "wink_star",
                         "heartbeat")},  # frontmost
    # confetti: the pieces at the sides frontmost, the ones over the middle behind everything
    **{f"confetti{i:02d}": 1000 if confetti_layout(i)[4] else -1 for i in range(CONFETTI_COUNT)},
}
# auto_rig.arm_front_copies: the arm's copies between the front hair (585) and a hood (630), in their parts' order
# (band // ARM_FRONT_STEP), the forearms' over all the upper arms': over the face and the hair, under the hats,
# hoods, glasses, the face's expression and a costume over the body, as they are at rest (at +600, over them all,
# an octopus hat's legs or a ramen bowl over the shoulders went behind the arm the moment its copies showed)
# The pieces shown only while the arm is at rest over them all: another item's over the arm (a bag's strap across
# the body, auto_rig ARM_FRONT_COVER), an outfit's edge over the arm (ARM_FRONT_EDGE: under the forearms' copies a tiered
# dress's hem over the forearm went behind it the moment the copies showed).
# What the hand holds whole (a glove) over those too: at rest a glove covered a sweater's seam line, and the
# sweater's rest-only edge came over the glove as the copies showed.
ARM_FRONT_BANDS = (586, 606, 626, 629)  # upper arm, forearm, at rest, held
ARM_FRONT_STEPS = (25, 25, 200, 1000)
AT_REST = (ARM_FRONT_COVER, ARM_FRONT_EDGE)
# what the hand holds (auto_rig.held_items) in front of the body (its front layer, bddeco 420 / front_bditem 405,
# not its back one behind the body): over the arm's copies, at the held tier
# (one the catalog draws further in front, front_bddeco 870, stays there)
HELD_TRACKS = (motion_defs.HELD_R, motion_defs.HELD_LR, motion_defs.HELD_L, motion_defs.HELD_ALL)
HELD_OVER_ARM_FROM = 400


ARM_FRONT_LEFT_UNDER = 0.5  # the screen-left arm's copies: this much under the right's of their tier (joint_rules.ORDER)


def arm_front_band(band, tier, side="R"):
    # (an item in front of the head, front_bddeco 870 since 0.54: its copies as the frontmost of the body's, in their tier)
    return ARM_FRONT_BANDS[tier] + min(band, 499) // ARM_FRONT_STEPS[tier] - (ARM_FRONT_LEFT_UNDER if side == "L" else 0)
EFFECT_DEFAULT_BAND = 720  # eye/mouth effects (lids, arcs, welling, spirals, tongue, drool, ...): with the face

def all_motions():
    """The studio's motions: the code's (motion_defs.ALL), then the ones designers made on this Mac (user_motions:
    their names start with u_). Tests, the checks, run.sh and the engine bundle read motion_defs.ALL, not this."""
    return {**{m.name: m for m in (make() for make in motion_defs.ALL)}, **user_motions.load_all()}


def motion_labels():
    try:
        from build import LABELS  # (kind, Korean label) per motion
        labels = dict(LABELS)
    except Exception:  # noqa: BLE001 - labels are cosmetic
        labels = {}
    return {**labels, **user_motions.labels()}


def store_info(motions=None, catalog=None):
    """What the viewer needs to list and stack motions (also before anything is rigged)."""
    motions = motions or all_motions()
    labels = motion_labels()
    released, tests = user_motions.release_marks(), user_motions.code_tests()
    stage = lambda name: ("release" if name in released else "test") if user_motions.is_user_name(name) \
        else ("test" if name in tests else "release")  # noqa: E731
    return {"format": FORMAT, "canvas": list(CANVAS),
            "motions": {m.name: {"fps": m.fps, "frames": m.frames, "label": list(labels.get(m.name, ("", m.name))), "parts": PARTS,
                                 "motionHash": motion_hash(m),
                                 "faceSpan": list(m.face_span) if m.face_span else None,
                                 # the motion's version per motion type (special items): its tracks' hash
                                 "variants": {t: motion_hash(v) for t, v in motion_types.variants_of(m).items()},
                                 # 태깅's mark: "release" (the engine bundle holds it) or "test" (a designer motion
                                 # not marked, a code motion this Mac marked 테스트); and one that draws a graphic of
                                 # its own (it cannot be released yet): no key otherwise
                                 "stage": stage(m.name),
                                 **({"graphics": True} if m.graphics else {})}
                        for m in motions.values()},
            # the accessories' secondary motions (_tracks/_accessory.json), apart from the motions'
            "accessoryHash": motion_hash(accessory_motion(motions)),
            # the tail sway baked into some back items' motion fragments (accessories.with_tail_sway), over the code's
            # motions: a motion made in the studio, longer or not, must not make every item's pieces stale
            "tailSwayHash": motion_hash(accessories.tail_sway_motion(_longest(motions))),
            "accessories": {item: list(parts) for item, parts in accessories.load().items()},  # item -> its kinds
            # the hairs whose bending a designer changed (hair_motion: the others bend as by default), and how hair bends
            # (its fragments are made from both: wanted_hash)
            "hairSettings": {item: hair_motion.settings_for(item) for item in hair_motion.load()},
            "hairVersion": hair_motion.VERSION,
            # the hairs that move, with their parts that do (the lists' 「모션」 badge: too short to bend or turned off, none)
            "hairMotion": hair_motion.moving_hairs(catalog or Catalog()),
            "effectBands": EFFECT_BANDS, "supportedFaces": list(SUPPORTED_FACE_PREFIXES), "eyeCoverFade": EYE_COVER_FADE,
            "faceItemFade": FACE_ITEM_FADE}


# ---------------------------------------------------------------- store
def static_path(slot, item):
    return RIGGED / slot / item / "static.json"


def fragment_path(slot, item, motion):
    return RIGGED / slot / item / f"{motion}.json"


# the body under an animal suit (motion_types.SUIT): its arms must not move, and they are baked into its fragments.
# The body keeps a second fragment of each motion, made with the suit's version (<motion>@suit.json), which a
# combination wearing a suit takes (compose, the viewer's composeMotion); the manifest says whether it has layers of
# its own there (motions[name]["types"]["suit"])
# Under an outfit whose legs stay still (motion_types.LEGFIX) the legs are baked in the same way: the body and every
# item of the limbs' slots keep a second fragment (<motion>@legfix.json) of the motions that turn a leg.
SUIT, LEGFIX = motion_types.SUIT, motion_types.LEGFIX


def type_fragments(slot, item=None):
    """The motion types the item keeps fragments of its own for."""
    return (SUIT, LEGFIX) if slot == "base" else (LEGFIX,) if slot in LIMB_SLOTS else ()


def type_fragment(entry, src, motion_name, motion_type):
    """(the fragment's name, has it layers of its own?) of the item's fragment of the motion for a motion type: its
    own version when the store has one (TYPE_FRAGMENTS), else the motion's."""
    done = entry["motions"][motion_name]
    types = done.get("types") or {}
    if motion_type in type_fragments(*src) and motion_type in types:
        return f"{motion_name}@{motion_type}", types[motion_type]
    return motion_name, done["own"]


def _same_fragment(slot, item, name, other):
    """Are two of the item's fragments the same but for their names (both missing: the same)?"""
    a, b = fragment_path(slot, item, name), fragment_path(slot, item, other)
    if not a.exists() or not b.exists():
        return a.exists() == b.exists()
    layers = lambda path: {k: v for k, v in json.loads(path.read_text()).items() if k != "meta"}  # noqa: E731
    return layers(a) == layers(b)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")))
    tmp.replace(path)


def load_manifest():
    """The store's manifest. A store of an older format reads as empty ("previousFormat" says
    which); generate() clears it."""
    path = RIGGED / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {"format": FORMAT, "items": {}}
    if manifest.get("format", 1) < FORMAT:
        return {"format": FORMAT, "items": {}, "previousFormat": manifest.get("format", 1)}
    manifest.setdefault("items", {})
    return manifest


def save_manifest(manifest):
    RIGGED.mkdir(parents=True, exist_ok=True)
    tmp = RIGGED / "manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    tmp.replace(RIGGED / "manifest.json")


def clear_store():
    """Remove everything but the manifest (an older store's files)."""
    for child in RIGGED.iterdir() if RIGGED.exists() else []:
        if child.is_dir():
            shutil.rmtree(child)


def sways(manifest, key):
    """Is the item a tail that sways (its motion fragments are baked with the sway)?"""
    return "tailsway" in (manifest.get("accessories") or {}).get(key.split("/", 1)[1], [])


def wanted_hash(manifest, key, motion):
    """The hash the item's fragment of the motion must be made from: the motion's (and the tail sway's; a hair's
    settings and how hair bends: hair_motion.fragment_tag)."""
    want = (manifest.get("motions") or {}).get(motion, {}).get("motionHash")
    if want is not None and sways(manifest, key):
        want = f"{want}+{manifest.get('tailSwayHash')}"
    slot, item = key.split("/", 1)
    if want is not None and slot == hair_motion.HAIR_SLOT:
        settings = (manifest.get("hairSettings") or {}).get(item) or hair_motion.DEFAULT
        want = f"{want}+hair:{hair_motion.fragment_tag(settings)}"
    return want


def is_current(manifest, key, motion):
    """Does the item have the motion, made from the motion as it is now?"""
    entry = manifest.get("items", {}).get(key) or {}
    if entry.get("error"):
        return False
    done = (entry.get("motions") or {}).get(motion)
    want = wanted_hash(manifest, key, motion)
    return bool(entry.get("static")) and done is not None and want is not None and done.get("motionHash") == want


def ready_motions(manifest, key):
    return [m for m in manifest.get("motions", {}) if is_current(manifest, key, m)]


def variant_tracks_path(motion, motion_type):
    """_tracks/<motion>.json (human) or _tracks/<motion>@<type>.json (a motion type's version)."""
    return RIGGED / "_tracks" / (f"{motion}.json" if motion_type == "human" else f"{motion}@{motion_type}.json")


def accessory_tracks_path():
    return RIGGED / "_tracks" / "_accessory.json"


def _longest(motions):
    """The frames of the longest of the code's motions (the motions made in the studio left out)."""
    return max(m.frames for name, m in motions.items() if not user_motions.is_user_name(name))


def accessory_motion(motions):
    """The accessories' secondary motions over the longest motion (every length is a multiple of their period).
    A motion made in the studio does not count: it would change the hash of the accessories' stored tracks and
    with it every item's accessory pieces."""
    return accessories.accessory_motion(_longest(motions))


def accessory_tracks(motion):
    """The tracks of the accessories' secondary motions (accessories.accessory_motion) as stored: {"bones",
    "boneOpacity", ...}."""
    return {**motion_tracks(motion),
            "boneOpacity": {b: track_prop(t, 1, lambda v: [v], 100) for b, t in motion.opacity.items()}}


def live_accessory_tracks(frames, items):
    """The secondary motions over a motion made on the spot: as long as it is (rounded up to their period), not the
    stored ones' length (the longest stored motion, 4 s: an acted line of 10 s had its wings stop flapping at 4 s).
    Only the kinds `items` (item ids, as accessories.load() keys them) have: a kind's bones are acc_<kind> and
    acc_<kind>_<n> (every kind's over a long chat took most of a second)."""
    kinds = {k for item in items for k in accessories.load().get(item, {})}
    if not kinds:
        return {}
    mine = lambda bone: any(bone == f"acc_{k}" or bone.startswith(f"acc_{k}_") for k in kinds)  # noqa: E731
    motion = accessories.accessory_motion(-(-frames // accessories.PERIOD) * accessories.PERIOD)
    return accessory_tracks(dataclasses.replace(motion, bones={b: m for b, m in motion.bones.items() if mine(b)},
                                                opacity={b: t for b, t in motion.opacity.items() if mine(b)}))


def write_tracks(motions):
    """_tracks/<motion>.json and _tracks/<motion>@<type>.json for every motion and motion type
    whose file is missing or was made from another version."""
    for motion in motions.values():
        for t, m in [("human", motion), *motion_types.variants_of(motion).items()]:
            path, h = variant_tracks_path(motion.name, t), motion_hash(m)
            if path.exists() and json.loads(path.read_text()).get("motionHash") == h:
                continue
            write_json(path, {**motion_tracks(m), "motionHash": h})
    motion = accessory_motion(motions)
    path, h = accessory_tracks_path(), motion_hash(motion)
    if not (path.exists() and json.loads(path.read_text()).get("motionHash") == h):
        write_json(path, {**accessory_tracks(motion), "motionHash": h})


def shared_rigs(catalog):
    """{"slot/item": "slot/source"} for items drawn the same (the same SVGs) as an earlier item of
    their catalog group: they use the source's fragments (a face's colorings share its motions)."""
    out = {}
    for slot, spec in catalog.slots.items():
        firsts = {}  # (group, drawing) -> the first item drawn so
        for it in spec.get("items", []):
            if not it.get("group"):
                continue
            drawing = tuple((l.layer_key, l.svg.read_bytes()) for l in catalog.item_layers(slot, it["id"]))
            source = firsts.setdefault((it["group"], drawing), it["id"])
            if source != it["id"]:
                out[f"{slot}/{it['id']}"] = f"{slot}/{source}"
    return out


def rig_source(shared, slot, item):
    """(slot, item) whose fragments the item uses (itself unless shared_rigs maps it)."""
    return tuple(shared.get(f"{slot}/{item}", f"{slot}/{item}").split("/", 1))


# ---------------------------------------------------------------- rigging one item
def reference_head_box(catalog):
    """The head box of the avatar.png set: comic marks are placed from it in every scene."""
    from catalog_scene import build_scene
    # a folder of each call's own: the studio, the checks and the tests ask at the same moment, and one that wrote the
    # scene anew took the files another was reading
    with tempfile.TemporaryDirectory(prefix="avatar_reference_") as work:
        rig, _ = build_rig(build_scene(REFERENCE_SELECTION, work, catalog, bake_colors=False))
    return rig.geometry["head_box"]


def item_scene(catalog, slot, item, head_box, work=None):
    """Scene of the base + sample face (the context every item is rigged in) + the item, written under `work`
    (WORK if not given: the 아이템 tab's preview writes elsewhere, not over what a generate reads)."""
    layers = catalog.item_layers("base", "-")
    face_item = item if slot == FACE_SLOT else SAMPLE_FACE
    layers += catalog.item_layers(FACE_SLOT, face_item)
    if slot not in ("base", FACE_SLOT):
        layers += catalog.item_layers(slot, item)
    layers.sort(key=lambda l: l.band)
    path = write_scene(layers, (work or WORK) / slot / item, colors={}, extra={"headBox": head_box})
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
            if slot != FACE_SLOT:  # generated effects belong to the face expression item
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


def item_rig(catalog, slot, item, head_box, work=None):
    """The item rigged in its scene: (scene, rig, canvas, owned {part name: (layerKey, band)})."""
    scene_path = item_scene(catalog, slot, item, head_box, work)
    scene = json.loads(scene_path.read_text())
    rig, canvas = build_rig(scene_path)
    owned = owned_parts(rig, slot, item)
    held = {p["name"] for p in rig.parts if p.get("armHeld")}
    held_left = {p["name"] for p in rig.parts if p.get("heldLeft")}
    for name, (layer_key, band) in list(owned.items()):
        if band is None:
            owned[name] = (layer_key, catalog.bands.get(layer_key, 0))
        if arm_front_side(name):  # an arm's copy (and its outline) in front: over the face and the hair
            owned[name] = (owned[name][0], arm_front_band(owned[name][1], 3 if name in held else
                                                          2 if name.endswith(AT_REST) else
                                                          1 if ARM_FRONT_FORE in name else 0, arm_front_side(name)))
        elif name in held_left and owned[name][1] >= HELD_OVER_ARM_FROM:
            # what the screen-left hand alone holds (auto_rig.left_held_items): over the left arm's copies, as it is
            # over the arm at rest (the copies showing while it fades, the hand came over a wand's handle)
            owned[name] = (owned[name][0], max(owned[name][1], arm_front_band(owned[name][1], 3, "L")))
        elif rig.opacity_alias.get(name) in HELD_TRACKS and owned[name][1] >= HELD_OVER_ARM_FROM:
            # what the hand holds, in front of the body: over the arm's copies too, as it is over the arm at rest. It
            # goes over the first 4 frames of a hand gesture while the copies are already on: under them, the hand and
            # the forearm came over a fading barbell or doll (1,000 to 9,000 px in one frame: a flicker)
            owned[name] = (owned[name][0], max(owned[name][1], arm_front_band(owned[name][1], 3)))
    return scene, rig, canvas, owned


def drawn_rig(slot, rig, owned, motion):
    """(rig, owned) a motion's fragment of the item is made from: the face expression item's with the motion's own
    graphics added (motion_graphics.with_graphics, a copy), else as they are. The bake and the preview alike."""
    if slot == FACE_SLOT and motion.graphics:
        import motion_graphics  # (here, not at the top: it pulls in acting, whose recipes file engine_bundle notes after its imports)
        return motion_graphics.with_graphics(rig, owned, motion)
    return rig, owned


def rig_item(catalog, slot, item, need_static, motions, head_box):
    """Write the item's static fragment (need_static) and its fragments for the motions.
    Returns (notes, roles, covers_eyes or None, {motion: has its own fragment})."""
    scene, rig, canvas, owned = item_rig(catalog, slot, item, head_box)
    notes = [f"{k}: {', '.join(v)} ignored" for k, v in scene.get("notes", {}).items()
             if k.startswith(f"{slot}/{item}/") or (slot == "base" and k.startswith("base/"))]
    roles = {p["name"]: f"{rig.report.get(p['name'], {}).get('role')}/{rig.report.get(p['name'], {}).get('bone')}"
             for p in rig.parts if p["name"] in owned}
    meta = {"slot": slot, "item": item}
    if need_static:
        static_frag = item_fragment(rig, export_lottie(rig, REST, canvas, BAKE_STEP, only=set(owned)), owned,
                                    {**meta, "motion": "static"})
        write_json(static_path(slot, item), static_frag)
    else:
        static_frag = json.loads(static_path(slot, item).read_text())
    covers = covers_eyes(scene, slot, item) if need_static and slot == EYE_COVER_SLOT else None
    sway = "tailsway" in accessories.load().get(item, {})
    suit = slot == motion_types.SUIT_SLOT and item in motion_types.suits()  # (its arms stay put: its own version)
    hair = hair_motion.settings_for(item) if slot == hair_motion.HAIR_SLOT else None  # (its ends follow the head)
    own, types = {}, {}

    def bake(motion, name):
        baked = accessories.with_tail_sway(motion) if sway else motion  # the tail sways over the motion's bend
        drawn, drawn_owned = drawn_rig(slot, rig, owned, baked)
        if hair is not None:
            drawn, baked = hair_motion.with_hair(drawn, drawn_owned, baked, hair)
        names = motion_layers(drawn, baked, drawn_owned, static_frag)
        path = fragment_path(slot, item, name)
        if names:
            lottie = export_lottie(drawn, baked, canvas, BAKE_STEP, only=names)
            write_json(path, item_fragment(drawn, lottie, drawn_owned, {**meta, "motion": name}))
        elif path.exists():
            path.unlink()
        return bool(names)
    for motion in motions:
        own[motion.name] = bake(motion_types.variant(motion, SUIT) if suit else motion, motion.name)
        for t in type_fragments(slot, item):
            if t == LEGFIX and not motion_types.turns_legs(motion):
                continue  # (no leg turned: the motion's own fragment is its legfix one)
            has = bake(motion_types.variant(motion, t), f"{motion.name}@{t}")
            if t == LEGFIX and has == own[motion.name] and _same_fragment(slot, item, motion.name, f"{motion.name}@{t}"):
                # (an item no leg moves, a top: its own fragment serves, not kept twice)
                fragment_path(slot, item, f"{motion.name}@{t}").unlink(missing_ok=True)
                continue
            types.setdefault(motion.name, {})[t] = has
    held = sorted({rig.opacity_alias.get(n) for n in owned} & set(HELD_TRACKS))  # (what a hand holds: is_live)
    return notes, roles, covers, own, types, held


MAX_WORKERS = 8  # processes a generate rigs its items in at the most (each loads the pipeline: about 0.2 GB)


def _rig_task(task, catalog=None, motions=None):
    """One item of a generate: (rig_item's result, None, seconds), or (None, the error, seconds). In a process of
    its own (generate's workers) the catalog and the motions are read there; the store and the work folder are the
    parent's (they may be other than this module's: a test's, AVATAR_RIGGED_DIR)."""
    global RIGGED, WORK
    slot, item, need_static, stale, head_box, rigged, work = task
    RIGGED, WORK = rigged, work
    started = time.time()
    try:
        if slot == FACE_SLOT and not item.startswith(SUPPORTED_FACE_PREFIXES):
            raise ValueError("only faceexpression001-* to 004-* faces are supported for now")
        if motions is None:  # a worker: the motions made once for the items it rigs
            motions = _rig_task.motions = getattr(_rig_task, "motions", None) or all_motions()
        got = rig_item(catalog or Catalog(), slot, item, need_static, [motions[m] for m in stale], head_box)
        return got, None, time.time() - started
    except Exception as e:  # noqa: BLE001 - one bad item must not stop the rest
        return None, str(e), time.time() - started


def generate(items, motion_names=None, force=False, progress=None, catalog=None, workers=1):
    """Rig items [(slot, item)] for the motions; updates the shared manifest.
    Makes an item's static fragment when it has none (or force), and the motion
    fragments that are missing or stale (or all requested, with force).
    progress(done, total, message) is called as work advances.
    workers: how many processes rig the items (each item writes its own files alone; the manifest is written here,
    item by item in their order). More than one reads the catalog and the motions from disk in each process: what
    the studio's jobs run (the CLI); a caller that changed them in memory (a test) keeps 1."""
    catalog = catalog or Catalog()
    motions = all_motions()
    names = motion_names or list(motions)
    unknown = [n for n in names if n not in motions]
    if unknown:
        raise ValueError(f"unknown motions: {', '.join(unknown)}")
    manifest = load_manifest()
    if manifest.pop("previousFormat", None) is not None:
        clear_store()
    manifest.update({"catalogVersion": catalog.version, **store_info(motions, catalog)})
    write_tracks(motions)
    shared = shared_rigs(catalog)
    todo = []
    for slot, item in dict.fromkeys(rig_source(shared, *i) for i in items):
        key = f"{slot}/{item}"
        entry = manifest["items"].get(key, {})
        need_static = (force or not entry.get("static") or "error" in entry
                       or not static_path(slot, item).exists())
        if need_static:  # the static fragment is remade: every motion the item had needs remaking too
            stale = list(dict.fromkeys(names + [m for m in entry.get("motions", {})
                                                if m in motions and m not in names]))
        else:
            stale = [m for m in names if not is_current(manifest, key, m)]
        if need_static or stale:
            todo.append((slot, item, need_static, stale))
    report = progress or (lambda done, total, msg: None)
    report(0, len(todo), f"{len(items)} items, {len(todo)} to rig")
    if not todo:
        save_manifest(manifest)
        return manifest, []
    head_box = reference_head_box(catalog)
    failures = []
    tasks = [(*t, head_box, RIGGED, WORK) for t in todo]
    workers = max(1, min(int(workers), len(todo), MAX_WORKERS))
    pool = None
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        pool = ProcessPoolExecutor(workers)
        results = pool.map(_rig_task, tasks)  # (in the items' order, each as it and those before it are done)
    else:
        results = (_rig_task(t, catalog, motions) for t in tasks)
    for n, ((slot, item, need_static, stale), (got, error, took)) in enumerate(zip(todo, results), 1):
        key = f"{slot}/{item}"
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        prev = manifest["items"].get(key, {})
        try:
            if error is not None:
                raise ValueError(error)
            notes, roles, covers, own, types, held = got
            done = {} if need_static else dict(prev.get("motions", {}))  # a new static fragment: old ones are void
            done.update({m: {"at": now, "own": own[m], "motionHash": wanted_hash(manifest, key, m),
                             **({"types": types[m]} if m in types else {})} for m in stale})
            entry = {"static": now if need_static else prev["static"], "motions": dict(sorted(done.items())),
                     "notes": notes, "roles": roles}
            if held:
                entry["held"] = held
            if slot == EYE_COVER_SLOT:
                entry["coversEyes"] = covers if need_static else prev.get("coversEyes", False)
            manifest["items"][key] = entry
            save_manifest(manifest)
            report(n, len(todo), f"{key} · 모션 {len(stale)}개 ({took:.1f}s)")
        except Exception as e:  # noqa: BLE001 - one bad item must not stop the rest
            failures.append((slot, item, str(e)))
            manifest["items"][key] = {**prev, "motions": prev.get("motions", {}), "error": str(e)}
            save_manifest(manifest)
            report(n, len(todo), f"{key} failed: {e}")
    if pool is not None:
        pool.shutdown()
    return manifest, failures


def delete(items, motion_names, progress=None, catalog=None):
    """Remove the items' fragments of the motions from the shared store (other sets
    wearing the same items, or items sharing their rig, lose them too); an item left
    without motions loses its static fragment and entry."""
    manifest = load_manifest()
    report = progress or (lambda done, total, msg: None)
    shared = shared_rigs(catalog or Catalog())
    items = list(dict.fromkeys(rig_source(shared, *i) for i in items))
    report(0, len(items), f"{len(items)} items, {len(motion_names)} motions to delete")
    removed = 0
    for n, (slot, item) in enumerate(items, 1):
        for name in motion_names:
            path = fragment_path(slot, item, name)
            if path.exists():
                path.unlink()
                removed += 1
            for t in type_fragments(slot, item):  # (its versions for the motion types, with it)
                if fragment_path(slot, item, f"{name}@{t}").exists():
                    fragment_path(slot, item, f"{name}@{t}").unlink()
        key = f"{slot}/{item}"
        entry = manifest.get("items", {}).get(key)
        if entry:
            entry["motions"] = {m: v for m, v in entry.get("motions", {}).items() if m not in motion_names}
            if not entry["motions"]:
                del manifest["items"][key]
                if static_path(slot, item).exists():
                    static_path(slot, item).unlink()
        folder = RIGGED / slot / item
        if folder.exists() and not any(folder.iterdir()):
            folder.rmdir()
        slot_dir = RIGGED / slot
        if slot_dir.exists() and not any(slot_dir.iterdir()):
            slot_dir.rmdir()
        save_manifest(manifest)
        report(n, len(items), key)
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


def with_accessory_tracks(tracks, acc=None):
    """The accessories' secondary motions added to a motion's tracks, where it does not move those bones itself.
    acc: their tracks (live_accessory_tracks); the stored ones (_tracks/_accessory.json) if not given."""
    if acc is None:
        acc_path = accessory_tracks_path()
        acc = json.loads(acc_path.read_text()) if acc_path.exists() else None
    if acc:
        tracks["boneOpacity"] = {b: o for b, o in acc.get("boneOpacity", {}).items() if b not in tracks["bones"]}
        tracks["bones"] = {**acc["bones"], **tracks["bones"]}
    return tracks


def _stack(catalog, selection, tracks, fragments, face_span, manifest, fade, name):
    """One Lottie of the selection's items. fragments(src, entry) -> (static, motion fragment or None),
    or None when the item is missing (not generated). tracks: the motion's, or a function of the items' sources
    [(slot, item)] that makes them (what goes with the items there are only)."""
    visible = {}  # (slot, item) -> visible layerKeys
    for layer in catalog.layers(selection):
        visible.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    face = catalog.selected(FACE_SLOT, selection)
    shared = shared_rigs(catalog)
    items, missing = [], []
    if callable(tracks):
        tracks = tracks([rig_source(shared, slot, item) for slot, item in catalog.selected_items(selection)])
    for slot, item in catalog.selected_items(selection):
        src = rig_source(shared, slot, item)
        entry = manifest["items"].get("/".join(src))
        got = fragments(src, entry) if entry else None
        if got is False:  # (left out on purpose: not missing)
            continue
        if got is None:
            missing.append(f"{slot}/{item}")
            continue
        items.append({"slot": slot, "item": item, "static": got[0], "motion": got[1],
                      "visible": visible.get((slot, item), set()),
                      "effects": slot != FACE_SLOT or item == face,
                      "coversEyes": bool(entry.get("coversEyes")), "faceItem": slot == EYE_COVER_SLOT})
    if not items:
        return None, missing
    # while the face says something the face items give way: one over the eyes nearly gone, the others dimmed
    fade_prop = eye_cover_opacity(face_span, tracks["op"], manifest.get("eyeCoverFade", EYE_COVER_FADE)) \
        if fade else None
    item_fade = eye_cover_opacity(face_span, tracks["op"], manifest.get("faceItemFade", FACE_ITEM_FADE)) \
        if fade else None
    parts, bones = compose_layers(tracks, items, fade_prop, item_fade)
    colors = catalog.colors(selection)
    for layer in parts:
        recolor_shapes(layer.get("shapes", []), colors)
    return {"v": "5.7.0", "fr": tracks["fr"], "ip": 0, "op": tracks["op"], "w": CANVAS[0], "h": CANVAS[1],
            "ddd": 0, "nm": name, "assets": [], "layers": parts + bones}, missing


def compose(catalog, selection, motion_name, manifest=None, fade=True):
    """Stack the stored pieces of a selection into one Lottie (the viewer does the same in JS).
    fade: dim eye-covering face items over the motion's face span.
    Returns (lottie or None, missing: items not current for the motion, or "_tracks/<motion>")."""
    manifest = manifest or load_manifest()
    # a special item moves by its motion type: that version's bone tracks (the items are the same)
    motion_type, _, _ = motion_types.type_of_selection(catalog, selection)
    path = variant_tracks_path(motion_name, motion_type)
    if not path.exists():
        return None, [str(path.relative_to(RIGGED).with_suffix(""))]
    tracks = with_accessory_tracks(json.loads(path.read_text()))

    def fragments(src, entry):
        if not is_current(manifest, "/".join(src), motion_name):
            return None
        name, own = type_fragment(entry, src, motion_name, motion_type)
        return (json.loads(static_path(*src).read_text()),
                json.loads(fragment_path(*src, name).read_text()) if own else None)
    face_span = manifest.get("motions", {}).get(motion_name, {}).get("faceSpan")
    return _stack(catalog, selection, tracks, fragments, face_span, manifest, fade, motion_name)


def compose_stamp(catalog, selection, motion_name, manifest=None):
    """A stamp of what compose(catalog, selection, motion_name) stacks: the bone tracks of the selection's motion type
    (their motionHash), the accessories' stored tracks, and each item's static piece and its piece of the motion (when
    and from what it was made). The same stamp later means compose makes the same Lottie again (Lottie 다시 가져오기
    compares an edited one with it). None when the motion's tracks or any item's piece is not current."""
    manifest = manifest or load_manifest()
    motion_type, _, _ = motion_types.type_of_selection(catalog, selection)
    path = variant_tracks_path(motion_name, motion_type)
    acc = accessory_tracks_path()
    try:
        tracks_hash = json.loads(path.read_text()).get("motionHash")
        acc_hash = json.loads(acc.read_text()).get("motionHash") if acc.exists() else None
    except (OSError, ValueError):
        return None
    if tracks_hash is None:
        return None
    shared = shared_rigs(catalog)
    pieces = []
    for slot, item in catalog.selected_items(selection):
        key = "/".join(rig_source(shared, slot, item))
        entry = manifest.get("items", {}).get(key) or {}
        if not is_current(manifest, key, motion_name):
            return None
        done = entry["motions"][motion_name]
        pieces.append([slot, item, key, entry.get("static"), done.get("at"), done.get("motionHash")])
    data = {"type": motion_type, "tracks": tracks_hash, "accessory": acc_hash, "pieces": pieces}
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


# stored motions that move the face as the actor does: an item with its own layers in any of them (the
# body, the face, hair bent with the head) is rigged for a live motion; the rest keep their static look
LIVE_REFERENCE = ("talk", "smile", "angry", "cry", "shy", "surprised", "tease", "wave", "think", "hop", "scared", "celebrate")
# slots whose items go with the limbs (cut into arm / leg pieces: regions.py): rigged for a live motion that turns a
# leg whatever their stored motions (trousers, shoes and socks follow a hip or a knee turned in the 리깅 tab)
LIMB_SLOTS = ("top", "bottom", "setup", "shoes", "socks")
LEG_BONES = ("thigh_L", "thigh_R", "shin_L", "shin_R")


def is_live(entry, src, legs=False, tracks=()):
    """Is the item rigged for a live motion? One a stored motion moved (LIVE_REFERENCE); with `legs` (the motion turns
    a leg), any item of the limbs' slots too; and what a hand holds (the entry's "held": its tracks, HELD_TRACKS) when
    the motion has one of them (`tracks`: its opacity tracks). A wand in the left hand, made with the talk and the
    think alone (neither moves that arm), was not rigged live and stayed while the left arm moved in the 리깅 tab."""
    return any(entry.get("motions", {}).get(m, {}).get("own") for m in LIVE_REFERENCE) or \
        (legs and src[0] in LIMB_SLOTS) or any(t in tracks for t in entry.get("held") or ())


def live_compose(catalog, selection, motion, head_box, rigs, manifest=None, fade=True, only=None, acting=False):
    """Stack a selection moving by a motion made on the spot (the actor's, pipeline/acting.py), not stored.
    rigs: {(slot, item): item_rig(...)} kept between calls (rigging is the slow part). A hair is rigged for it whenever
    its settings bend it (hair_motion: before it is made again with them too). `only` (a (slot, item) source): that
    item alone, the others left out and not said missing. `acting` (the acting and chat tabs, the acting check): the
    hair follows the head without its wind, as the engine plays a plan.
    Returns (lottie or None, missing: items without a stored static fragment: generate them first)."""
    manifest = manifest or load_manifest()
    legs = any(b in motion.bones for b in LEG_BONES)

    def tracks(srcs):  # the secondary motions as long as the motion, of the items' kinds
        return with_accessory_tracks(motion_tracks(motion), live_accessory_tracks(motion.frames, [i for _, i in srcs]))

    def fragments(src, entry):
        if only is not None and src != tuple(only):
            return False
        if not static_path(*src).exists():
            return None
        static = json.loads(static_path(*src).read_text())
        drawn = src[0] == FACE_SLOT and motion.graphics  # (the face draws them whatever it was rigged for)
        hair = hair_motion.settings_for(src[1]) if src[0] == hair_motion.HAIR_SLOT else None
        if not drawn and not is_live(entry, src, legs, motion.opacity) and not (hair and hair_motion.moves(hair)):
            return static, None
        if src not in rigs:
            rigs[src] = item_rig(catalog, *src, head_box)
        _, rig, canvas, owned = rigs[src]
        rig, owned = drawn_rig(src[0], rig, owned, motion)  # (a copy: the kept rig stays as it is)
        baked = accessories.with_tail_sway(motion) if "tailsway" in accessories.load().get(src[1], {}) else motion
        if hair is not None:
            rig, baked = hair_motion.with_hair(rig, owned, baked, hair, wind=not acting)  # (copies too)
        names = motion_layers(rig, baked, owned, static)
        if not names:
            return static, None
        lottie = export_lottie(rig, baked, canvas, BAKE_STEP, only=names)
        return static, item_fragment(rig, lottie, owned, {"slot": src[0], "item": src[1], "motion": motion.name})
    lottie, missing = _stack(catalog, selection, tracks, fragments, motion.face_span, manifest, fade, motion.name)
    if only is not None:  # (the others are left out: not made is not missing)
        missing = [m for m in missing if tuple(m.split("/", 1)) == tuple(only)]
    return lottie, missing


def hair_preview(catalog, selection, item, settings, motion, head_box, rigs, alone=False):
    """The selection moving by `motion` with the hair `item` bending by `settings` (hair_motion's form, saved or not:
    the 헤어 tab's), as live_compose stacks it; `alone`: the hair by itself. -> (lottie or None, missing)."""
    with hair_motion.overridden({item: settings}):
        return live_compose(catalog, selection, motion, head_box, rigs, only=(hair_motion.HAIR_SLOT, item) if alone else None)


ITEM_PREVIEW_FRAMES = 60  # the 아이템 tab's preview: two periods, and a move done once (accessories.ONCE_FRAMES)


def item_preview(catalog, selection, slot, item, rules, head_box, work, manifest=None, frames=ITEM_PREVIEW_FRAMES,
                 alone=False):
    """The selection at rest with one item of it moving by its accessory settings `rules` (accessories.py's form,
    {} for none: what the 아이템 tab has, saved or not), as one Lottie of `frames`: the item rigged anew with them
    (under `work`), the others' stored static fragments. -> (lottie or None, missing: items with no static fragment).
    `alone`: the item by itself (the other items left out, none said missing): the item editor's 「아이템만」."""
    manifest = manifest or load_manifest()
    src = (slot, item)
    with accessories.overridden({item: rules}):
        _, rig, canvas, owned = item_rig(catalog, slot, item, head_box, work)
        meta = {"slot": slot, "item": item}
        static = item_fragment(rig, export_lottie(rig, REST, canvas, BAKE_STEP, only=set(owned)), owned,
                               {**meta, "motion": "static"})
        still = Motion("item", 30, frames)
        own = None
        if "tailsway" in rules:  # (the tail's sway is baked into the item's motion fragments: catalog_rig.rig_item)
            baked = accessories.with_tail_sway(still)
            names = motion_layers(rig, baked, owned, static)
            if names:
                own = item_fragment(rig, export_lottie(rig, baked, canvas, BAKE_STEP, only=names), owned,
                                    {**meta, "motion": "item"})
        tracks = with_accessory_tracks(motion_tracks(still), live_accessory_tracks(frames, [item]))
    key = "/".join(src)
    manifest = {**manifest, "items": {**manifest.get("items", {}), key: {**manifest.get("items", {}).get(key, {}),
                                                                          "static": "preview"}}}

    def fragments(at, entry):
        if at == src:
            return static, own
        if alone:
            return None
        return (json.loads(static_path(*at).read_text()), None) if static_path(*at).exists() else None
    lottie, missing = _stack(catalog, selection, tracks, fragments, None, manifest, False, f"{item}:preview")
    return lottie, [] if alone else missing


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
    src = ap.add_mutually_exclusive_group(required=False)
    src.add_argument("--set", type=Path, help="saved set(s) JSON (viewer export, one set, or a selection)")
    src.add_argument("--items", nargs="+", help="slot/item ...")
    src.add_argument("--reference", action="store_true", help="the avatar.png set")
    ap.add_argument("--name", help="with --set: only the set with this name")
    ap.add_argument("--motions", nargs="+", help="default: all")
    ap.add_argument("--force", action="store_true", help="regenerate items that are up to date")
    ap.add_argument("--progress-json", action="store_true", help="progress as JSON lines (for the studio server)")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1,
                    help=f"processes the items are rigged in (default: the cores, at most {MAX_WORKERS}; 1: in turn)")
    ap.add_argument("--store-info", action="store_true",
                    help="print store_info() as JSON and exit (no source needed)")
    args = ap.parse_args()

    if args.store_info:
        print(json.dumps(store_info()))
        return 0
    if not (args.set or args.items or args.reference):
        ap.error("one of --set, --items, --reference or --store-info is required")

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

    _, failures = generate(items, args.motions, args.force, progress, catalog, workers=args.workers)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
