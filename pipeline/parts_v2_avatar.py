"""What an avatar wears besides its clothes, for the 리깅 테스트 page (파츠 v2): avatar(...) -> its face, hair, hats, glasses,
beard, what is on its back and in its hands, moving by one studio motion, as stills the page lays on its own bones.

Each item is rigged as the studio rigs it (catalog_rig.item_rig) and drawn with the moves the page makes itself (the
body's, the head's, the arms') taken out; what is left is its own: the face's, the hair's ends, a hat's ears, wings.
docs/parts-v2.md 「편집 조합의 얼굴·헤어·액세서리」."""
import copy
import dataclasses
import re

import accessories
import app_paths
import catalog_rig
import hair_motion
from export_svg import export_svg
from fragments import EYE_COVER_FADE, FACE_ITEM_FADE
from motions import HELD_ALL, HELD_L, HELD_LR, HELD_R
from rig_model import hex_rgb, rgb_hex
from smil_bake import bake

HEAD_SLOTS = ("faceexpression", "hair", "headwear", "headitem", "faceitem", "beard", "facedeco")
TURNING = ("faceexpression", "faceitem", "beard", "facedeco")  # go with the face as it turns; the rest with the whole head
BODY_SLOTS = ("bditem", "bddeco")
SLOTS = HEAD_SLOTS + BODY_SLOTS
BY_PAGE = {"root", "body", "neck", "head", "headitem", "upperarm_L", "forearm_L", "upperarm_R", "forearm_R",
           "thigh_L", "shin_L", "thigh_R", "shin_R"}
HELD = {HELD_L: "L", HELD_R: "R", HELD_LR: "LR", HELD_ALL: "LR"}  # whose arms' moving hides it
WORK = app_paths.data_path("build", "rig_test_avatar")  # its scenes: apart from what a generate reads


def compact(values):
    """values[i] (a text per frame) as its distinct texts and an index per frame."""
    out = []
    for per in values:
        u = list(dict.fromkeys(per))
        at = {s: j for j, s in enumerate(u)}
        out.append({"u": u, "k": [at[s] for s in per]})
    return out


def with_own_moves(motion, item):
    """The motion with the item's secondary moves (accessories) added where it does not move those bones itself."""
    kinds = accessories.load().get(item, {})
    if "tailsway" in kinds:
        motion = accessories.with_tail_sway(motion)
    if not kinds:
        return motion, {}
    mine = lambda bone: any(bone == f"acc_{k}" or bone.startswith(f"acc_{k}_") for k in kinds)  # noqa: E731
    acc = accessories.accessory_motion(-(-motion.frames // accessories.PERIOD) * accessories.PERIOD)
    return (dataclasses.replace(motion, bones={**{b: m for b, m in acc.bones.items() if mine(b)}, **motion.bones}),
            {b: t for b, t in acc.opacity.items() if mine(b)})


def bone_of(rig, part):
    """The page's bone a part goes with: head, foreL, foreR or torso (what is in both hands: item_layers)."""
    chain = {b.name for b in rig.chain(rig.skins[part["name"]].base if part["name"] in rig.skins else part["bone"])}
    return "head" if "head" in chain else "foreL" if chain & {"forearm_L", "upperarm_L"} else \
        "foreR" if chain & {"forearm_R", "upperarm_R"} else "torso"


def recolour(markup, colors):
    """The fills of the paths a palette colours (data-color) set to its colour; a tint's (export_svg.apply_tints: the
    path's first child) moved by as much, as the studio does (catalog_rig.recolor_shapes)."""
    def one(m):
        path, color, tint = m.group(1), m.group(2), m.group(3)
        old, new = re.search(r'\sfill="(#[0-9a-fA-F]{6})"', path), colors.get(color)
        if not old or not new:
            return m.group(0)
        by = hex_rgb(new) - hex_rgb(old.group(1))
        tint = re.sub(r'(?<=values=")[^"]*', lambda v: ";".join(
            rgb_hex((hex_rgb(c) + by).clip(0, 1)) for c in v.group(0).split(";")), tint, count=1)
        return path.replace(old.group(0), f' fill="{new}"') + tint
    return re.sub(r'(<path[^>]*\sdata-color="([^"]*)"[^>]*>)((?:<animate attributeName="fill"[^>]*>)?)', one, markup)


def dimmed(slot, item, scene, motion):
    """The opacity 0..1 per frame of a face item while the face says something (the studio's: fragments), or None."""
    if slot != "faceitem" or not motion.face_span:
        return None
    fade = EYE_COVER_FADE if catalog_rig.covers_eyes(scene, slot, item) else FACE_ITEM_FADE
    (on, off), low, n = motion.face_span, fade["opacity"] / 100, fade["frames"]
    share = lambda f: min(1, max(0, (f - on + n) / n), max(0, (off + n - f) / n))  # noqa: E731
    return [round(1 - (1 - low) * share(f), 3) for f in range(motion.frames + 1)]


def item_layers(catalog, slot, item, shown, motion, head_box, rigs, colors):
    """The item's layers [{slot, bone, band, turn, template, values}], a run of its parts of one bone and band each."""
    key = (slot, item)
    if key not in rigs:
        rigs[key] = catalog_rig.item_rig(catalog, slot, item, head_box, WORK)
    scene, rig, canvas, owned = rigs[key]
    # (the copies of what an arm holds in front of the body are the page's to make, and an item cut by the arms' and
    # legs' regions is drawn by them)
    owned = {n: v for n, v in owned.items() if "~arm" not in n and (v[0] in shown or v[0] == "effect")}
    if slot == "base":
        owned = {n: v for n, v in owned.items() if v[0] == "face"}
    rig, owned = catalog_rig.drawn_rig(slot, rig, owned, motion)
    motion, blink = with_own_moves(motion, item)
    if slot == hair_motion.HAIR_SLOT:
        rig, motion = hair_motion.with_hair(rig, owned, motion, hair_motion.settings_for(item))
    # (held in both hands: one piece. The motion sways each hand's half by its own (prop_L, prop_R): a barbell's bar and
    # its plates came apart)
    both = any(HELD.get(rig.opacity_alias.get(n)) == "LR" for n in owned)
    # (what a hand holds: hidden by the page, whose arms move by their own tracks)
    opacity = {**motion.opacity, **{p["name"]: blink[p["bone"]] for p in rig.parts if p.get("bone") in blink}}
    motion = dataclasses.replace(motion, bones={b: m for b, m in motion.bones.items()
                                                       if b not in BY_PAGE and not (both and b.startswith("prop"))},
                                 opacity={k: t for k, t in opacity.items() if k not in HELD})
    runs = {}
    for part in rig.parts:
        if part["name"] in owned:
            runs.setdefault((bone_of(rig, part), owned[part["name"]][1]), []).append(part)
    dim, out = dimmed(slot, item, scene, motion), []
    for (bone, band), parts in reversed(runs.items()):  # (back to front, as the sort by band keeps those of one band)
        one = copy.copy(rig)
        one.parts = parts
        svg = recolour(export_svg(one, motion, canvas), colors)
        template, values = bake(svg[svg.index(">") + 1:svg.rindex("</svg>")], motion.frames)
        if "<path" not in template:
            continue
        if dim:
            template = f'<g opacity="{{{{{len(values)}}}}}">{template}</g>'
            values.append([str(v) for v in dim])
        # (what a hand holds, not a glove: the page hides it while that arm moves)
        held = next((HELD[a] for p in parts if (a := rig.opacity_alias.get(p["name"])) in HELD), None)
        out.append({"slot": slot, "item": item, "bone": "both" if held == "LR" else bone, "band": band,
                    "turn": slot in TURNING, "held": held,
                    "template": template, "values": compact(values)})
    return out


def avatar(catalog, selection, motion, head_box, rigs):
    """{"frames", "skin": the body's colour, "layers": back to front}. rigs: kept between calls, as live_compose's."""
    shown = {}
    for layer in catalog.layers(selection):
        shown.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    colors = catalog.colors(selection)
    layers = []
    for slot, item in catalog.selected_items(selection):
        if (slot == "base" or slot in SLOTS) and (slot, item) in shown:
            layers += item_layers(catalog, slot, item, shown[slot, item], motion, head_box, rigs, colors)
    layers.sort(key=lambda l: l["band"])
    return {"frames": motion.frames, "skin": colors.get("body"), "layers": layers}
