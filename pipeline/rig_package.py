"""A rig package: an avatar as data a real-time engine draws and moves by itself (the 리깅 tab's engine prototype,
catalog/rig_engine.js; later the Rust + ThorVG engine, docs/face-acting.md 단계 6).

What the pipeline bakes into Lottie for a motion (export_lottie) is here as the rig it comes from, for the engine to
evaluate every frame instead:
  bones    per item: name, pivot, parent (a bone moves about its pivot: translate, rotate, scale; its children with it)
  layers   front to back (as the studio stacks them: catalog_rig._stack): each a part on a bone at (x, y), its paths
           (absolute bezier points [v, in, out] in the part's own space, fill / stroke, the palette's colors applied),
           its opacity at rest, and when it deforms:
             morph  the rest shape and each target's shape (the part draws rest + sum of weight x (target - rest))
             skin   the part in scene space, split where its weights change, each control point's bone weights
                    (linear blend skinning in the space of its base bone: rig_model.Skin)
  channels how the face answers each channel (face_channels) and each feeling (expressions): the rig controls at
           sampled values, from the rest face. The engine interpolates each and adds them up: bone moves add (scales
           multiply), shape weights add, a part's opacity takes the one furthest from rest, color tints add.
           (Mixed channels are only added: face_channels.controls also keeps the mouth's shapes within one and the
           lids within the eye, which the engine does not yet.)
  roles    the skin's color roles, for the tints (a fill of a role's color moves toward the tint)
  arms     the screen-right arm's joints (the heart over the hand follows it), what the arm rules need
"""
import json

import numpy as np

import catalog_rig
import expressions
import face_channels
import joint_rules
import motion_types
import motions as motion_defs
from catalog_model import Catalog
from rig_model import hex_rgb
from svg_to_lottie import bezier_points, cubic_at, load_svg_paths, subdivide

SAMPLE_STEP = 0.05       # channel values sampled every this much over the channel's range
SKIN_SPLIT = 8           # pieces a segment is cut into where its weights change (a bend at a joint)
SKIN_VARY = 0.02         # a weight changing more than this along a segment: it is cut


def _rgb(c):
    if c is None:
        return None
    if isinstance(c, str):
        return [round(float(v), 4) for v in hex_rgb(c)]
    return [round(float(v), 4) for v in c[:3]]


def _pts(arr, offset=(0.0, 0.0)):
    """(N, 3, 2) absolute points -> [[vx, vy, ix, iy, ox, oy], ...] minus offset."""
    a = np.asarray(arr, float) - np.asarray(offset, float)
    return np.round(a.reshape(len(a), 6), 2).tolist()


def _svg_paths(part):
    """The part's paths from its SVG (part-local coordinates), in drawing order (first drawn first)."""
    out = []
    for p in load_svg_paths(catalog_rig.ROOT / part["svg"]):
        out.append({"fill": _rgb(p["fill"]), "fillOpacity": p["fill_opacity"], "stroke": _rgb(p["stroke"]),
                    "strokeOpacity": p["stroke_opacity"], "strokeWidth": p["stroke_width"],
                    "lineCap": p["attrs"].get("stroke-linecap", "butt"), "lineJoin": p["attrs"].get("stroke-linejoin", "miter"),
                    "opacity": p["opacity"], "evenodd": p["fill_rule"] == "evenodd", "colorId": p["attrs"].get("data-color"),
                    "web": p["attrs"].get("data-cut") == "web",  # (the web between a sleeve and the torso: splitting._webs)
                    "subs": [{"closed": b["closed"], "pts": _pts(bezier_points(b))} for b in p["subpaths"]],
                    "_raw": p})
    return out


def _fragment_paths(layer):
    """The paths of a stored static fragment's shape layer (Lottie groups, last path first) in drawing order."""
    out = []
    for g in reversed(layer.get("shapes", [])):
        if g.get("ty") != "gr":
            continue
        subs, path = [], {"fill": None, "fillOpacity": 1, "stroke": None, "strokeOpacity": 1, "strokeWidth": 1,
                          "lineCap": "butt", "lineJoin": "miter", "opacity": 1, "evenodd": False,
                          "colorId": g.get("nm", "").partition("#c:")[2] or None}
        for it in g["it"]:
            if it["ty"] == "sh":
                k = it["ks"]["k"]
                v, i, o = (np.asarray(k[x], float) for x in ("v", "i", "o"))
                subs.append({"closed": k["c"], "pts": np.round(np.concatenate([v, v + i, v + o], axis=1), 2).tolist()})
            elif it["ty"] == "fl":
                path.update(fill=_rgb(it["c"]["k"]), fillOpacity=it["o"]["k"] / 100, evenodd=it.get("r") == 2)
            elif it["ty"] == "st":
                path.update(stroke=_rgb(it["c"]["k"]), strokeOpacity=it["o"]["k"] / 100, strokeWidth=it["w"]["k"],
                            lineCap={1: "butt", 2: "round", 3: "square"}.get(it.get("lc"), "butt"),
                            lineJoin={1: "miter", 2: "round", 3: "bevel"}.get(it.get("lj"), "miter"))
            elif it["ty"] == "tr":
                path["opacity"] = it["o"]["k"] / 100
        path["subs"] = subs
        out.append(path)
    return out


def _skin(rig, part, paths):
    """The part's paths split where its bone weights change, in scene space, with each control point's weights."""
    skin = rig.skins[part["name"]]
    offset = np.array([part["x"], part["y"]], float)
    bones = set()
    for p in paths:
        raw = p.pop("_raw")
        original = [bezier_points(b) + offset for b in raw["subpaths"]]
        context = skin.context_for(np.concatenate([s[:, 0] for s in original]), raw["attrs"])

        def pieces(curve):
            w = skin.weight_fn(cubic_at(curve, np.linspace(0, 1, 9)), **context)
            vary = max((float(np.ptp(np.broadcast_to(x, (9,)))) for x in w.values()), default=0.0)
            return SKIN_SPLIT if vary > SKIN_VARY else 1
        subs = [subdivide(s, b["closed"], pieces) for s, b in zip(original, raw["subpaths"])]
        p["subs"], p["weights"] = [], []
        for s, b in zip(subs, raw["subpaths"]):
            flat = s.reshape(-1, 2)
            w = skin.weight_fn(flat, **context)
            p["subs"].append({"closed": b["closed"], "pts": _pts(s)})  # scene space
            p["weights"].append({bone: np.round(np.broadcast_to(x, (len(flat),)), 4).tolist()
                                 for bone, x in w.items() if np.any(np.broadcast_to(x, (len(flat),)) > 1e-4)})
            bones |= set(p["weights"][-1])
    return skin.base, sorted(bones)


def _morph(rig, name, paths):
    """The part's rest shape (the morph's, subdivided like its targets) and each target's shape."""
    targets = rig.morph_targets[name]
    rest = next(iter(targets.values()))[0]
    for p, rp in zip(paths, rest):
        p["subs"] = [{"closed": s["closed"], "pts": _pts(r)} for s, r in zip(p["subs"], rp)] if len(rp) == len(p["subs"]) \
            else [{"closed": True, "pts": _pts(r)} for r in rp]
    return {t: [[_pts(tt) for tt in tp] for tp in target] for t, (_, target) in targets.items()}


def _live_layers(rig, owned):
    """Layers of an item the live acting rigs (its rig: every owned part, the hidden ones too)."""
    order = {p["name"]: i for i, p in enumerate(rig.parts)}
    out = []
    for part in rig.parts:
        name = part["name"]
        if name not in owned:
            continue
        layer_key, band = owned[name]
        paths = _svg_paths(part)
        layer = {"name": name, "bone": part["bone"], "x": part["x"], "y": part["y"], "band": band, "order": order[name],
                 "layerKey": layer_key, "opacity": 0 if part.get("hidden") else 100,
                 "fixed": name in rig.fixed_opacity, "alias": rig.opacity_alias.get(name)}
        if name in rig.morph_targets:
            layer["morph"] = _morph(rig, name, paths)
        if name in rig.morph_follow:
            layer["follow"] = rig.morph_follow[name]
        if name in rig.skins:
            layer["bone"], layer["skinBones"] = _skin(rig, part, paths)
            layer["skinned"] = True
        for p in paths:
            p.pop("_raw", None)
        layer["paths"] = paths
        out.append(layer)
    return out


def _static_layers(fragment):
    meta = {m["nm"]: m for m in fragment["meta"]["layers"]}
    out = []
    for layer in fragment["layers"]:
        m = meta[layer["nm"]]
        p = layer["ks"]["p"]["k"]
        o = layer["ks"]["o"]
        out.append({"name": layer["nm"], "bone": layer["parentBone"], "x": p[0], "y": p[1], "band": m["band"],
                    "order": m["order"], "layerKey": m["layerKey"], "opacity": o["k"] if o.get("a") == 0 else 100,
                    "fixed": True, "alias": None, "paths": _fragment_paths(layer)})
    return out


def _responses(key_values):
    """{key: {"values": [...], "at": [controls at each, as change from rest]}} for pose keys and their values."""
    rest = face_channels.controls({})

    def change(c):
        out = {}
        bones = {}
        for b, v in c.bones.items():
            r = rest.bones.get(b, {"translate": [0, 0], "rotate": 0, "scale": [100, 100]})
            t = [v["translate"][0] - r["translate"][0], v["translate"][1] - r["translate"][1]]
            s = [v["scale"][0] / r["scale"][0], v["scale"][1] / r["scale"][1]]
            if abs(t[0]) + abs(t[1]) > 1e-4 or abs(v["rotate"] - r["rotate"]) > 1e-4 or abs(s[0] - 1) + abs(s[1] - 1) > 1e-5:
                bones[b] = [round(t[0], 3), round(t[1], 3), round(v["rotate"] - r["rotate"], 3), round(s[0], 5), round(s[1], 5)]
        if bones:
            out["bones"] = bones
        morphs = {}
        for part, targets in c.morphs.items():
            for t, w in targets.items():
                d = w - rest.morphs.get(part, {}).get(t, 0.0)
                if abs(d) > 1e-4:
                    morphs.setdefault(part, {})[t] = round(d, 4)
        if morphs:
            out["morphs"] = morphs
        opacity = {p: round(o, 2) for p, o in c.opacity.items()
                   if abs(o - rest.opacity.get(p, face_channels.rest_opacity(p))) > 0.01}
        if opacity:
            out["opacity"] = opacity
        tints = {role: [color, round(a - rest.tints.get(role, (color, 0))[1], 4)] for role, (color, a) in c.tints.items()
                 if abs(a - rest.tints.get(role, (color, 0))[1]) > 1e-4}
        if tints:
            out["tints"] = tints
        return out
    return {k: {"values": vs, "at": [change(face_channels.controls({k: v})) for v in vs]} for k, vs in key_values.items()}


def _held_look(body):
    """A mark's or an effect's look held still (rig_pose, a held pose): the parts it shows, their bones and shapes,
    and the parts it hides, as an answer the engine adds like a channel's."""
    import rig_pose
    m = rig_pose.pose_motion(rig_pose.clean({**body, "mode": "hold"}))
    out = {"bones": {}, "morphs": {}, "opacity": {}}
    for part, track in m.opacity.items():
        o = float(track.value(1))
        if abs(o - face_channels.rest_opacity(part)) > 0.01 and not part.startswith("held"):
            out["opacity"][part] = round(o, 2)
    for bone, bm in m.bones.items():
        t = bm.translate.value(1) if bm.translate is not None else (0, 0)
        r = float(bm.rotate.value(1)) if bm.rotate is not None else 0.0
        s = bm.scale.value(1) / 100 if bm.scale is not None else (1, 1)
        if abs(t[0]) + abs(t[1]) > 1e-3 or abs(r) > 1e-3 or abs(s[0] - 1) + abs(s[1] - 1) > 1e-4:
            out["bones"][bone] = [round(float(t[0]), 3), round(float(t[1]), 3), round(r, 3),
                                  round(float(s[0]), 4), round(float(s[1]), 4)]
    for part, targets in m.morphs.items():
        ws = {t: round(float(tr.value(1)), 4) for t, tr in targets.items() if abs(float(tr.value(1))) > 1e-4}
        if ws:
            out["morphs"][part] = ws
    return out


_CHANNELS = None


def channel_tables():
    """The face's answer to each channel and feeling, and the held look of each comic mark and effect (the same for
    every avatar: made once)."""
    global _CHANNELS
    if _CHANNELS is None:
        import rig_pose
        grid = lambda lo, hi: [round(float(v), 3) for v in np.arange(lo, hi + 1e-9, SAMPLE_STEP)]  # noqa: E731
        keys = {c.name: grid(c.lo, c.hi) for c in face_channels.CHANNELS}
        keys.update({face_channels.EXPR + name: grid(0, 1) for name in expressions.EXPRESSIONS if name != "neutral"})
        _CHANNELS = {"rest": {"opacity": {}}, "keys": _responses(keys),
                     "marks": {name: _held_look({"marks": [name]}) for name in rig_pose.MARK_CLIPS},
                     "effects": {name: _held_look({"effects": [name]}) for name in rig_pose.EFFECTS},
                     "visibleAtRest": sorted(face_channels.VISIBLE_AT_REST),
                     "look": {"head": list(motion_defs.LOOK_HEAD)}}
    return _CHANNELS


_LEG_LIMITS = {}  # {(slot, item): joint_rules.leg_limits of it}, kept while the server runs
WORN_SLOTS = ("setup", "top", "bottom", "shoes", "socks", motion_types.SPITEM_SLOT)  # the clothes (the rig tab's 입은 옷)


def _worn_types(catalog, selection, worn):
    mtype, owner, _ = motion_types.type_of_selection(catalog, selection)
    return [{**w, "motionType": mtype if w["item"] == owner and mtype != "human" else None} for w in worn]


def leg_limits(src, rig, canvas, owned):
    if src not in _LEG_LIMITS:
        _LEG_LIMITS[src] = joint_rules.leg_limits(rig, canvas, {n for n in owned if "~" not in n})
    return _LEG_LIMITS[src]


def build(catalog, selection, head_box, rigs, manifest=None):
    """The rig package of a selection (items not made yet are left out and named in "missing")."""
    manifest = manifest or catalog_rig.load_manifest()
    visible = {}
    for layer in catalog.layers(selection):
        visible.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    face = catalog.selected(catalog_rig.FACE_SLOT, selection)
    shared = catalog_rig.shared_rigs(catalog)
    stack, items, missing, roles, arms = [], [], [], {}, None
    leg_limit = {}
    worn = []  # the clothes on (the rig tab's 입은 옷): each with what is its own (its legs' reach under it)
    for slot, item in catalog.selected_items(selection):
        if slot in WORN_SLOTS:
            worn.append({"slot": slot, "item": item, "legLimits": None})
        src = catalog_rig.rig_source(shared, slot, item)
        entry = manifest["items"].get("/".join(src))
        if not entry or not catalog_rig.static_path(*src).exists():
            missing.append(f"{slot}/{item}")
            if worn and worn[-1]["item"] == item:
                worn[-1]["missing"] = True
            continue
        # (the engine turns the legs and the arms: what goes with a leg, and what a hand holds, too)
        live = catalog_rig.is_live(entry, src, legs=True, tracks=catalog_rig.HELD_TRACKS)
        if live:
            if src not in rigs:
                rigs[src] = catalog_rig.item_rig(catalog, *src, head_box)
            _, rig, canvas, owned = rigs[src]
            if src[0] in catalog_rig.LIMB_SLOTS:  # how far the legs turn under its skirt (joint_rules.leg_limits)
                limits = leg_limits(src, rig, canvas, owned)
                if limits and worn and worn[-1]["item"] == item:
                    worn[-1]["legLimits"] = dict(limits)
                if limits:
                    leg_limit = {k: min(leg_limit.get(k, v), v) for k, v in limits.items()}
            layers = _live_layers(rig, owned)
            bones = {n: {"pivot": [float(b.pivot[0]), float(b.pivot[1])], "parent": b.parent} for n, b in rig.bones.items()}
            if slot == catalog_rig.FACE_SLOT:
                roles = dict(rig.color_roles)
                arm = rig.geometry["arms"]["R"]
                arms = {k: [float(v) for v in np.asarray(arm[k])] for k in ("shoulder", "elbow", "hand")}
                import rig_pose
                arms["heartReach"] = rig_pose.heart_reach(arm)  # the heart this far past the hand's middle
                arms["heartHeld"] = [float(v) for v in rig_pose.heart_held(arm)]  # and from a raised hand
                arms["heartRaised"] = rig_pose.HEART_RAISED
        else:
            frag = json.loads(catalog_rig.static_path(*src).read_text())
            layers, bones = _static_layers(frag), frag["bones"]
        effects = slot != catalog_rig.FACE_SLOT or item == face
        shown = visible.get((slot, item), set())
        kept = [l for l in layers if (l["layerKey"] == "effect" and effects) or l["layerKey"] in shown]
        index = len(items)
        items.append({"slot": slot, "item": item, "bones": bones})
        for l in sorted(kept, key=lambda l: l["order"]):
            l["itemIndex"] = index
            stack.append((l["band"], len(stack), l))
    layers = [s[2] for s in sorted(stack, key=lambda s: (-s[0], s[1]))]  # front to back
    colors = catalog.colors(selection)
    role_rgb = {role: _rgb(hexv) for role, hexv in roles.items()}
    for l in layers:
        for p in l["paths"]:
            if p.get("fill") is not None:  # the skin's roles, as drawn (before the palette's colors)
                p["role"] = next((r for r, c in role_rgb.items() if all(abs(a - b) < 2e-3 for a, b in zip(c, p["fill"]))), None)
            if p.get("colorId") and p["colorId"] in colors:
                rgb = _rgb(colors[p["colorId"]])
                if p.get("fill") is not None:
                    p["fill"] = rgb
                elif p.get("stroke") is not None:
                    p["stroke"] = rgb
    from auto_rig import BROWS_PART, CHEEK_PART
    return {"format": 1, "canvas": list(catalog_rig.CANVAS), "items": items, "layers": layers,
            "face": {"brows": any(l["name"] == BROWS_PART for l in layers),  # drawn brows (인상 2)
                     "cheeks": any(l["name"] == CHEEK_PART for l in layers)},  # a 볼 꾸미기, the cheeks bone's only part
            "roles": role_rgb, "arms": arms, "missing": missing,
            "joints": joint_rules.options(), "legLimits": leg_limit or None,  # (the avatar's own, under a skirt)
            "motionType": motion_types.type_of_selection(catalog, selection)[0],  # not "human": the arms stay put
            # the clothes on and, of the one that sets a motion type not "human" (an animal suit, an outfit of too many
            # points, a special item), that type: the rig tab's 입은 옷
            "worn": _worn_types(catalog, selection, worn),
            "held": {"R": motion_defs.HELD_R, "LR": motion_defs.HELD_LR, "L": motion_defs.HELD_L,
                     "all": motion_defs.HELD_ALL}, "armFront": {
                "copies": motion_defs.ARM_FRONT_TRACK, "line": motion_defs.ARM_FRONT_LINE_TRACK,
                "edge": motion_defs.ARM_FRONT_EDGE_TRACK,  # (the screen-right arm's, as before; per side:)
                **{side: {"copies": t[0], "line": t[1], "edge": t[2]} for side, t in motion_defs.ARM_FRONT_TRACKS.items()}},
            "thanksArm": list(motion_defs.THANKS_ARM),
            "background": _rgb(catalog.background(selection)) if catalog.background(selection) else None}


if __name__ == "__main__":  # a quick look: python pipeline/rig_package.py '<selection json>'
    import sys
    cat = Catalog()
    pkg = build(cat, json.loads(sys.argv[1]), catalog_rig.reference_head_box(cat), {})
    print(len(pkg["layers"]), "layers", len(json.dumps(pkg)) // 1024, "KB", "missing", pkg["missing"])
