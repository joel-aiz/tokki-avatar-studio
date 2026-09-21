"""The rigged store's pieces and how they stack (no file I/O here; see catalog_rig.py).

A motion is stored as bone tracks that do not depend on any item: translate
deltas (the pivot is added when stacking), rotation and scale per bone name.
An item is stored as a static fragment (its layers at rest) plus, per motion,
only the layers that motion changes (needs_motion). Fragments carry the
definitions (pivot, parent) of the bones their layers hang from and name
their parent bone, so compose_layers() builds each item's bone layers from
its own pivots, as each fragment carried its own bone copies before.
catalog/viewer.html (composeMotion) mirrors compose_layers().
"""
import hashlib
import json

import numpy as np

from export_lottie import BONE_IND_BASE, ROOT, track_prop
from rig_model import BoneMotion, Motion, Track, hex_rgb
from svg_to_lottie import bezier_points, load_svg_paths, static

REST = Motion("rest", 30, 1)  # no tracks: every layer at rest (the static fragment)
EYE_COVER_FADE = {"opacity": 20, "frames": 6}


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
