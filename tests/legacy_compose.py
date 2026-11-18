"""The store before format 4, kept as the reference the new stacking must match:
every item exported whole for the motion, each fragment with its own bone chain."""
import json

import catalog_rig
import hair_motion
from export_lottie import export_lottie


def fragment(lottie, owned):
    by_ind = {l["ind"]: l for l in lottie["layers"]}
    keep, bones = [], {}
    for layer in lottie["layers"]:
        if layer["ty"] == 4 and layer["nm"] in owned:
            keep.append(layer)
            parent = layer.get("parent")
            while parent is not None and parent not in bones:
                bones[parent] = by_ind[parent]
                parent = by_ind[parent].get("parent")
    meta = [{"nm": l["nm"], "layerKey": owned[l["nm"]][0], "band": owned[l["nm"]][1]} for l in keep]
    return {**{k: lottie[k] for k in ("v", "fr", "ip", "op", "w", "h", "ddd")},
            "layers": keep + list(bones.values()), "meta": {"layers": meta}}


def legacy_compose(catalog, selection, motion, item_rigs):
    visible = {}
    for layer in catalog.layers(selection):
        visible.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    face = catalog.selected(catalog_rig.FACE_SLOT, selection)
    stack, next_ind, frame = [], 1, None
    for slot, item in catalog.selected_items(selection):
        _, rig, canvas, owned = item_rigs(slot, item)
        moved = motion
        if slot == hair_motion.HAIR_SLOT:  # (its ends bend as the bake bends them: catalog_rig.rig_item)
            rig, moved = hair_motion.with_hair(rig, owned, motion, hair_motion.settings_for(item))
        frag = fragment(export_lottie(rig, moved, canvas, catalog_rig.BAKE_STEP, only=set(owned)), owned)
        frame = frame or frag
        remap = {}
        for layer in frag["layers"]:
            remap[layer["ind"]] = next_ind
            next_ind += 1
        meta = {m["nm"]: m for m in frag["meta"]["layers"]}
        for layer in frag["layers"]:
            layer = json.loads(json.dumps(layer))
            layer["ind"] = remap[layer["ind"]]
            if "parent" in layer:
                layer["parent"] = remap[layer["parent"]]
            m = meta.get(layer["nm"]) if layer["ty"] == 4 else None
            if m and m["layerKey"] != "effect" and m["layerKey"] not in visible.get((slot, item), set()):
                continue
            if m and m["layerKey"] == "effect" and slot == catalog_rig.FACE_SLOT and item != face:
                continue
            stack.append((m["band"] if m else -1, len(stack), layer))
    colors = catalog.colors(selection)
    parts = sorted((s for s in stack if s[0] >= 0), key=lambda s: (-s[0], s[1]))
    bones = [s[2] for s in stack if s[0] < 0]
    for _, _, layer in parts:
        catalog_rig.recolor_shapes(layer.get("shapes", []), colors)
    return {**{k: frame[k] for k in ("v", "fr", "ip", "op", "w", "h", "ddd")}, "nm": motion.name,
            "assets": [], "layers": [p[2] for p in parts] + bones}
