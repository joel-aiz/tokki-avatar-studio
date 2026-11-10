"""The rigged store's pieces and how they stack (no file I/O here; see catalog_rig.py).

A motion is stored as bone tracks that do not depend on any item: translate
deltas (the pivot is added when stacking), rotation and scale per bone name.
An item is stored as a static fragment (its layers at rest) plus, per motion,
only the layers that motion changes (needs_motion). Fragments carry the
definitions (pivot, parent) of the bones their layers hang from and name
their parent bone, so compose_layers() builds each item's bone layers from
its own pivots, as each fragment carried its own bone copies before.
catalog/studio/motion.js (composeMotion) mirrors compose_layers().
"""
import hashlib
import json

import numpy as np

from export_lottie import BONE_IND_BASE, ROOT, track_prop
from rig_model import BoneMotion, Motion, Track, hex_rgb
from svg_to_lottie import bezier_points, load_svg_paths, static

REST = Motion("rest", 30, 1)  # no tracks: every layer at rest (the static fragment)
EYE_COVER_FADE = {"opacity": 10, "frames": 6}  # (20, then 15 before: the eyes under a mask were still hard to read)
FACE_ITEM_FADE = {"opacity": 30, "frames": 6}  # the other face items (glasses, a patch): dimmed less, the face reads


# ---------------------------------------------------------------- motions
def _plain(value):
    """Motion data -> JSON-able data (for hashing)."""
    if isinstance(value, Track):
        return {"keys": _plain(value.keys), "eases": _plain(value.eases)}
    if isinstance(value, BoneMotion):
        return {"t": _plain(value.translate), "r": _plain(value.rotate), "s": _plain(value.scale)}
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, np.ndarray):
        return _plain(value.tolist())
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    return value


def motion_hash(motion):
    """What the fragments of a motion depend on (not its face_span: compose-time only)."""
    data = {"fps": motion.fps, "frames": motion.frames, "bones": motion.bones, "morphs": motion.morphs,
            "opacity": motion.opacity, "tints": motion.tints}
    if motion.graphics:  # (only then: the hash of a motion without graphics stays what it was)
        data["graphics"] = motion.graphics
    return hashlib.sha1(json.dumps(_plain(data), sort_keys=True).encode()).hexdigest()[:16]


def motion_tracks(motion):
    """Pivot-free bone tracks: translate deltas, rotation, scale (Lottie properties)."""
    bones = {}
    for name, bm in motion.bones.items():
        bones[name] = {
            "t": track_prop(bm.translate, 3, lambda v: [v[0], v[1], 0], [0, 0, 0]),
            "r": track_prop(bm.rotate, 1, lambda v: [v], 0),
            "s": track_prop(bm.scale, 3, lambda v: [v[0], v[1], 100], [100, 100, 100]),
        }
    return {"fr": motion.fps, "op": motion.frames, "bones": bones}


def _with_pivot(prop, px, py):
    if not prop.get("a"):
        k = prop["k"]
        return static([px + k[0], py + k[1], 0])
    return {"a": 1, "k": [{**kf, "s": [px + kf["s"][0], py + kf["s"][1], 0]} for kf in prop["k"]]}


def bone_layer(name, pivot, ind, parent_ind, tracks):
    """A bone's null layer (as export_lottie.bone_layer writes it) from its pivot + the motion's tracks."""
    px, py = pivot
    t = tracks["bones"].get(name)
    ks = {"o": static(100),
          "r": t["r"] if t else static(0),
          "p": _with_pivot(t["t"], px, py) if t else static([px, py, 0]),
          "a": static([px, py, 0]),
          "s": t["s"] if t else static([100, 100, 100])}
    layer = {"ddd": 0, "ind": ind, "ty": 3, "nm": f"bone:{name}", "sr": 1, "ks": ks,
             "ao": 0, "ip": 0, "op": tracks["op"], "st": 0, "bm": 0}
    if parent_ind is not None:
        layer["parent"] = parent_ind
    return layer


# ---------------------------------------------------------------- which layers a motion changes
def animated_bones(motion):
    """Bones whose transform differs from rest at any key (translate [0, 0], rotate 0,
    scale [100, 100]) - a constant non-rest pose counts too, not only a changing one."""
    def differs(track, rest):
        if track is None:
            return False
        try:  # every key at once (an acted script has thousands of keys)
            return not np.allclose(np.array([v for _, v in track.keys], float), rest)
        except ValueError:  # keys of unlike shapes: one by one
            return any(not np.allclose(v, rest) for _, v in track.keys)
    return {name for name, bm in motion.bones.items()
            if differs(bm.translate, [0, 0]) or differs(bm.rotate, 0) or differs(bm.scale, [100, 100])}


def _skin_moves(rig, part, skin, animated):
    """Does the motion bend the skinned part (move a weighted bone relative to the skin's base)?"""
    base_chain = {b.name for b in rig.chain(skin.base)}
    movers = animated - base_chain
    if not movers:
        return False
    offset = np.array([part["x"], part["y"]])
    for path in load_svg_paths(ROOT / part["svg"]):
        subs = [bezier_points(b) + offset for b in path["subpaths"]]
        vertices = np.concatenate([s[:, 0] for s in subs])
        points = np.concatenate([s.reshape(-1, 2) for s in subs])  # vertices + handles
        weights = skin.weight_fn(points, **skin.context_for(vertices, path["attrs"]))
        for bone, w in weights.items():
            if np.max(w) > 1e-6 and movers & {b.name for b in rig.chain(bone)}:
                return True
    return False


def _static_fills(items, out):
    for it in items:
        if it.get("ty") == "gr":
            _static_fills(it["it"], out)
        elif it.get("ty") == "fl" and not it["c"].get("a"):
            out.append(it["c"]["k"][:3])
    return out


def needs_motion(rig, part, motion, static_layer, animated=None):
    """Does the motion change this part beyond moving it with its bone?
    static_layer: the part's layer in the static fragment (None: hidden at rest).
    animated: animated_bones(motion) when the caller has it (asked for many parts of one motion)."""
    name = part["name"]
    if rig.opacity(motion, name) is not None:
        return True
    if name in rig.morph_targets and (motion.morphs.get(name) or motion.morphs.get(rig.morph_follow.get(name))):
        return True
    skin = rig.skins.get(name)
    if skin and _skin_moves(rig, part, skin, animated_bones(motion) if animated is None else animated):
        return True
    if static_layer is not None:  # export_lottie.apply_tints recolors fills of the role's color
        fills = _static_fills(static_layer.get("shapes", []), [])
        for role, (_, track) in motion.tints.items():
            source = rig.color_roles.get(role)
            if source is None or all(np.isclose(a, 0) for _, a in track.keys):  # rest amount is 0
                continue
            rgb = hex_rgb(source)
            if any(all(abs(a - b) < 1e-3 for a, b in zip(f, rgb)) for f in fills):
                return True
    return False


def motion_layers(rig, motion, owned, static_frag):
    """Names of the owned layers the motion changes."""
    static_by_name = {l["nm"]: l for l in static_frag["layers"]}
    parts = {p["name"]: p for p in rig.parts}
    animated = animated_bones(motion)  # once for all the parts
    return {n for n in owned if needs_motion(rig, parts[n], motion, static_by_name.get(n), animated)}


# ---------------------------------------------------------------- item fragments
def item_fragment(rig, lottie, owned, meta):
    """The owned shape layers of an export, each naming its parent bone, with the
    definitions of those bones (whole chains) and each layer's rig order."""
    bone_names = list(rig.bones)
    order = {p["name"]: i for i, p in enumerate(rig.parts)}
    layers, bones, layers_meta = [], {}, []
    for layer in lottie["layers"]:
        if layer["ty"] != 4 or layer["nm"] not in owned:
            continue
        layer = dict(layer)
        del layer["ind"]
        parent = bone_names[layer.pop("parent") - BONE_IND_BASE]
        layer["parentBone"] = parent
        layers.append(layer)
        name = parent
        while name and name not in bones:
            bone = rig.bones[name]
            bones[name] = {"pivot": [float(bone.pivot[0]), float(bone.pivot[1])], "parent": bone.parent}
            name = bone.parent
        layer_key, band = owned[layer["nm"]]
        layers_meta.append({"nm": layer["nm"], "layerKey": layer_key, "band": band, "order": order[layer["nm"]]})
    return {"meta": {**meta, "layers": layers_meta}, "bones": bones, "layers": layers}


# ---------------------------------------------------------------- eye-covering items
def eye_cover_opacity(face_span, frames, fade=EYE_COVER_FADE):
    """Opacity of an eye-covering item's layers: dimmed while the expression is on,
    so the eyes show. None: the motion has no expression (idle)."""
    if not face_span:
        return None
    on, off = face_span
    low, n = fade["opacity"], fade["frames"]
    if on <= 0 and off >= frames:
        return static(low)
    keys = []
    for t, v in [(0, 100), (max(0, on - n), 100), (on, low), (off, low), (min(frames, off + n), 100), (frames, 100)]:
        if keys and keys[-1][0] == t:
            keys[-1] = (t, v)  # a later key at the same frame wins
        else:
            keys.append((t, v))
    out = []
    for i, (t, v) in enumerate(keys):
        k = {"t": t, "s": [v]}
        if i < len(keys) - 1:
            k["o"], k["i"] = {"x": [0], "y": [0]}, {"x": [1], "y": [1]}
        out.append(k)
    return {"a": 1, "k": out}


# ---------------------------------------------------------------- stacking
def compose_layers(tracks, items, fade=None, face_item_fade=None):
    """Stack items into Lottie layers: shape layers front to back, then bone layers.
    items: [{"slot", "item", "static": fragment, "motion": fragment or None,
             "visible": layerKeys the catalog shows, "effects": show effect layers,
             "coversEyes": dim with `fade`, "faceItem": a face item that does not: dim with
             `face_item_fade`}]. A motion fragment's layers replace the
    static ones of the same name; each item gets its own bone layers."""
    next_ind, stack, bones_out = 1, [], []
    for it in items:
        layers, meta, bone_defs = {}, {}, {}
        for frag in (it["static"], it["motion"]):
            if frag is None:
                continue
            bone_defs.update(frag["bones"])
            meta.update({m["nm"]: m for m in frag["meta"]["layers"]})
            layers.update({l["nm"]: l for l in frag["layers"]})
        bone_ind = {}
        for name in bone_defs:
            bone_ind[name] = next_ind
            next_ind += 1
        for name, d in bone_defs.items():
            parent = bone_ind[d["parent"]] if d["parent"] else None
            bones_out.append(bone_layer(name, d["pivot"], bone_ind[name], parent, tracks))
        for nm in sorted(layers, key=lambda n: meta[n]["order"]):
            m = meta[nm]
            if m["layerKey"] == "effect" and not it["effects"]:
                continue
            if m["layerKey"] != "effect" and m["layerKey"] not in it["visible"]:
                continue  # hidden by the catalog's visibility rules (e.g. hair under a cap)
            layer = json.loads(json.dumps(layers[nm]))
            layer["ind"] = next_ind
            next_ind += 1
            bone = layer.pop("parentBone")
            layer["parent"] = bone_ind[bone]
            if bone in tracks.get("boneOpacity", {}):  # an accessory that fades (accessories.opacity)
                layer["ks"]["o"] = json.loads(json.dumps(tracks["boneOpacity"][bone]))
            layer["ip"], layer["op"] = 0, tracks["op"]
            if fade is not None and it.get("coversEyes"):
                layer["ks"]["o"] = json.loads(json.dumps(fade))
            elif face_item_fade is not None and it.get("faceItem"):
                layer["ks"]["o"] = json.loads(json.dumps(face_item_fade))
            stack.append((m["band"], len(stack), layer))
    parts = [s[2] for s in sorted(stack, key=lambda s: (-s[0], s[1]))]
    return parts, bones_out
