"""Rig + Motion -> Lottie JSON.

Bones -> null layers (anchor = pivot, position = pivot + translate), linked by
parenting. Rigid parts -> shape layers parented to their bone. Skinned parts
-> unparented shape layers whose paths are baked in world space.
"""
from pathlib import Path

from bake import bake_part
from morph import morph_keys
from rig_model import LINEAR, hex_rgb, tint_keys
from svg_to_lottie import load_svg_paths, path_group, points_to_lottie, static, static_groups

ROOT = Path(__file__).resolve().parent.parent
BONE_IND_BASE = 1000


def track_prop(track, dims, to_value, static_value):
    """Track -> Lottie property. to_value maps a track value to the Lottie value list."""
    if track is None or track.is_constant():
        v = static_value if track is None else to_value(track.keys[0][1])
        return static(v[0] if dims == 1 and isinstance(v, list) else v)
    keys = []
    for n, (t, v) in enumerate(track.keys):
        k = {"t": t, "s": to_value(v)}
        if n < len(track.keys) - 1:
            x1, y1, x2, y2 = track.eases[n]
            k["o"] = {"x": [x1] * dims, "y": [y1] * dims}
            k["i"] = {"x": [x2] * dims, "y": [y2] * dims}
        keys.append(k)
    return {"a": 1, "k": keys}


def layer_transform(p=(0, 0), a=(0, 0), r=None, s=None):
    return {"o": static(100), "r": r or static(0), "p": p if isinstance(p, dict) else static([p[0], p[1], 0]),
            "a": static([a[0], a[1], 0]), "s": s or static([100, 100, 100])}


def bone_layer(bone, motion, ind, parent_ind, frames):
    bm = motion.bones.get(bone.name)
    px, py = bone.pivot
    ks = layer_transform(
        p=track_prop(bm and bm.translate, 3, lambda v: [px + v[0], py + v[1], 0], [px, py, 0]),
        a=bone.pivot,
        r=track_prop(bm and bm.rotate, 1, lambda v: [v], 0),
        s=track_prop(bm and bm.scale, 3, lambda v: [v[0], v[1], 100], [100, 100, 100]),
    )
    layer = {"ddd": 0, "ind": ind, "ty": 3, "nm": f"bone:{bone.name}", "sr": 1, "ks": ks,
             "ao": 0, "ip": 0, "op": frames, "st": 0, "bm": 0}
    if parent_ind is not None:
        layer["parent"] = parent_ind
    return layer


def skinned_groups(paths, part, baked):
    groups = []
    for idx, (p, b) in enumerate(zip(paths, baked)):
        values = []
        if b["static"]:
            values = [static(points_to_lottie(per_frame[0], bez["closed"]))
                      for bez, per_frame in zip(p["subpaths"], b["subs"])]
            groups.append(path_group(p, f"{part['id']}_path{idx}", values))
            continue
        frames = b["frames"]
        for bez, per_frame in zip(p["subpaths"], b["subs"]):
            keys = []
            for n, (t, pts) in enumerate(zip(frames, per_frame)):
                k = {"t": t, "s": [points_to_lottie(pts, bez["closed"])]}
                if n < len(frames) - 1:
                    x1, y1, x2, y2 = LINEAR
                    k["o"], k["i"] = {"x": [x1], "y": [y1]}, {"x": [x2], "y": [y2]}
                keys.append(k)
            values.append({"a": 1, "k": keys})
        groups.append(path_group(p, f"{part['id']}_path{idx}", values))
    return list(reversed(groups))


def morph_groups(paths, part, keys):
    """Shape keyframes straight from the morph track (players interpolate them)."""
    times, eases, shapes = keys
    groups = []
    for idx, p in enumerate(paths):
        values = []
        for sub, bez in enumerate(p["subpaths"]):
            ks = []
            for n, t in enumerate(times):
                k = {"t": t, "s": [points_to_lottie(shapes[n][idx][sub], bez["closed"])]}
                if n < len(times) - 1:
                    x1, y1, x2, y2 = eases[n]
                    k["o"], k["i"] = {"x": [x1], "y": [y1]}, {"x": [x2], "y": [y2]}
                ks.append(k)
            values.append({"a": 1, "k": ks})
        groups.append(path_group(p, f"{part['id']}_path{idx}", values))
    return list(reversed(groups))


def apply_tints(layers, rig, motion):
    """Replace static fills of each tinted role's color with color keyframes."""
    for role, (tint, track) in motion.tints.items():
        source = rig.color_roles.get(role)
        if source is None or track.is_constant():
            continue
        src = list(hex_rgb(source))
        keys = []
        for n, (t, rgb) in enumerate(tint_keys(source, tint, track)):
            k = {"t": t, "s": [round(float(v), 4) for v in rgb] + [1]}
            if n < len(track.keys) - 1:
                x1, y1, x2, y2 = track.eases[n]
                k["o"], k["i"] = {"x": [x1], "y": [y1]}, {"x": [x2], "y": [y2]}
            keys.append(k)

        def walk(items):
            for it in items:
                if it.get("ty") == "gr":
                    walk(it["it"])
                elif it.get("ty") == "fl" and it["c"]["a"] == 0 and \
                        all(abs(a - b) < 1e-3 for a, b in zip(it["c"]["k"][:3], src)):
                    it["c"] = {"a": 1, "k": keys}

        for layer in layers:
            walk(layer.get("shapes", []))


def export_lottie(rig, motion, canvas, bake_step=2, only=None):
    """only: part names to export (others skipped; all bones are still written)."""
    W, H = canvas
    bone_ind = {name: BONE_IND_BASE + i for i, name in enumerate(rig.bones)}
    layers = []
    for ind, part in enumerate(rig.parts, start=1):  # front-to-back == Lottie order
        if only is not None and part["name"] not in only:
            continue
        if part.get("hidden") and part["name"] not in motion.opacity:
            continue  # generated part this motion never shows
        paths = load_svg_paths(ROOT / part["svg"])
        layer = {"ddd": 0, "ind": ind, "ty": 4, "nm": part["name"], "sr": 1, "ao": 0,
                 "ip": 0, "op": motion.frames, "st": 0, "bm": 0}
        skin = rig.skins.get(part["name"])
        morph = morph_keys(rig, motion, part["name"])
        baked, is_static = bake_part(rig, motion, part, paths, bake_step) if skin else (None, True)
        if morph:
            layer["ks"] = layer_transform(p=(part["x"], part["y"]))
            layer["shapes"] = morph_groups(paths, part, morph)
            layer["parent"] = bone_ind[part["bone"]]
        elif not is_static:
            # points are in the base bone's space, which equals scene space at rest
            layer["ks"] = layer_transform()
            layer["shapes"] = skinned_groups(paths, part, baked)
            layer["parent"] = bone_ind[skin.base]
        else:
            layer["ks"] = layer_transform(p=(part["x"], part["y"]))
            layer["shapes"] = static_groups(paths, part["id"])
            layer["parent"] = bone_ind[skin.base if skin else part["bone"]]
        opacity = motion.opacity.get(part["name"])
        if opacity is not None or part.get("hidden"):
            layer["ks"]["o"] = track_prop(opacity, 1, lambda v: [v], 0)
        layers.append(layer)
    for name, bone in rig.bones.items():
        layers.append(bone_layer(bone, motion, bone_ind[name],
                                 bone_ind[bone.parent] if bone.parent else None, motion.frames))
    apply_tints(layers, rig, motion)
    return {"v": "5.7.0", "fr": motion.fps, "ip": 0, "op": motion.frames, "w": W, "h": H,
            "nm": f"avatar_{motion.name}", "ddd": 0, "assets": [], "layers": layers}
