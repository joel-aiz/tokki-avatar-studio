"""An avatar's rig package for the joint split experiment (page.html): every item rigged on the spot
(catalog_rig.item_rig; nothing stored is needed, outfits skinned too), plus the limb joints.

  .venv/bin/python tools/joint_split/export.py <out.html> <set file | {"from": set file, slot: item, "label"}>...
  (a page with those avatars in it; server.py serves the page and makes a package for any selection)
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import catalog_rig  # noqa: E402
import rig_package  # noqa: E402
from catalog_model import Catalog  # noqa: E402


class _Made:  # rig_package.build asks whether an item's stored rest picture exists: rigged live, none is needed
    def exists(self):
        return True


def package(cat, sel, rigs, head_box):
    """The selection's rig package, every item rigged live (rigs: {(slot, item): item_rig(...)} kept between calls),
    with "joints": each limb's root / middle joint, radii, inner side line and reach across at the middle joint."""
    shared = catalog_rig.shared_rigs(cat)
    sources = [("base", "-")] + [catalog_rig.rig_source(shared, s, i) for s, i in cat.selected_items(sel)]
    manifest = {"items": {"/".join(src): {"motions": {catalog_rig.LIVE_REFERENCE[0]: {"own": True}}} for src in sources}}
    static_path = rig_package.catalog_rig.static_path
    rig_package.catalog_rig.static_path = lambda *a: _Made()
    try:
        pkg = rig_package.build(cat, sel, head_box, rigs, manifest)
    finally:
        rig_package.catalog_rig.static_path = static_path
    face = next(rigs[src][1] for src in sources
                if src in rigs and getattr(rigs[src][1], "geometry", None) and rigs[src][1].geometry.get("arms"))
    g = face.geometry
    from auto_rig import BODY_PART, part_mask
    body_part = next((p for p in face.parts if p["name"] == BODY_PART), None)
    body = part_mask(body_part, pkg["canvas"]) if body_part else None
    joints = {}
    for side in "LR":
        a, l = g["arms"][side], g["legs"][side]
        ia, ib = (float(v) for v in g["inner_edges"][side])
        o = -1 if side == "L" else 1  # the limb's inner side line x = a*y + b, and which way is out
        joints[f"arm{side}"] = {"root": list(map(float, a["shoulder"])), "mid": list(map(float, a["elbow"])),
                                "end": list(map(float, a["hand"])), "radius": float(a["radius"]),
                                "inner": [ia, ib], "out": o, "armpitY": float(g["armpit_y"])}
        joints[f"leg{side}"] = {"root": list(map(float, l["hip"])), "mid": list(map(float, l["knee"])),
                                "end": list(map(float, l["foot"])), "radius": float(l["radius"]),
                                "inner": [0.0, float(g["leg_split_x"])], "out": o}
    if body is not None:  # the half width at each joint, from the body's silhouette
        depth = ndimage.distance_transform_edt(body)
        for name, j in joints.items():
            for k in ("root", "mid"):
                x, y = (int(round(v)) for v in j[k])
                j[f"{k}R"] = float(depth[y, x])
            j["midHalf"] = _half_widths(body, j, split=float(g["leg_split_x"]) if name.startswith("leg") else None)
    pkg["joints"] = joints
    pkg["layers"] = [l for l in pkg["layers"] if l["opacity"] and "~" not in l["name"]]  # shown at rest, no arm copies
    return pkg


def _half_widths(mask, j, split=None, step=0.25, reach=60.0):
    """[-n side, +n side]: px from the middle joint to the limb's edges across it (n: the axis turned a quarter).
    The legs touch: a leg's inner edge is the line between them (split), not the body's edge."""
    p1, p0 = np.array(j["mid"]), np.array(j["root"])
    u = (p1 - p0) / np.linalg.norm(p1 - p0)
    n = np.array([-u[1], u[0]])
    out = []
    for sign in (-1, 1):
        d = 0.0
        while d < reach:
            q = p1 + sign * (d + step) * n
            x, y = int(round(q[0])), int(round(q[1]))
            if not (0 <= y < mask.shape[0] and 0 <= x < mask.shape[1]) or not mask[y, x]:
                break
            if split is not None and (q[0] - split) * (p1[0] - split) <= 0:
                break
            d += step
        out.append(round(d, 2))
    return out


def selection_of(arg, base=None):
    """A saved set's selection, or {"from": set file, slot: item, ...}: that set's with some slots changed."""
    if isinstance(arg, dict) or arg.startswith("{"):
        change = dict(arg) if isinstance(arg, dict) else json.loads(arg)
        change.pop("label", None)
        start = json.loads((ROOT / "sets" / change.pop("from")).read_text())["selection"]
        return {**start, **change}
    return json.loads((ROOT / "sets" / arg).read_text())["selection"]


if __name__ == "__main__":
    cat, rigs = Catalog(), {}
    head_box = catalog_rig.reference_head_box(cat)
    pkgs = {}
    for arg in sys.argv[2:]:
        name = json.loads(arg).get("label", "조합") if arg.startswith("{") else \
            json.loads((ROOT / "sets" / arg).read_text()).get("name", arg)
        try:
            pkgs[f"{name} ({arg[:6]})"] = package(cat, selection_of(arg), rigs, head_box)
        except Exception as e:  # noqa: BLE001
            print(arg, "skipped:", type(e).__name__, e)
    html = (HERE / "page.html").read_text().replace("/*PKGS*/", json.dumps(pkgs))
    Path(sys.argv[1]).write_text(html)
    print(sys.argv[1], len(html) // 1024, "KB", list(pkgs))
