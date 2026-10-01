"""An avatar's rig package for the joint angle lab (page.html): every item rigged on the spot
(catalog_rig.item_rig; nothing stored is needed, outfits skinned too), plus the limb joints.

  .venv/bin/python tools/joint_split/export.py <out.html> <set file | {"from": set file, slot: item, "label"}>...
  (a page with those avatars in it; server.py serves the page and makes a package for any selection)
"""
import json
import sys
from pathlib import Path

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
    with "joints": each limb's root, middle and end joint (where the page looks)."""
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
    joints = {}
    for side in "LR":
        a, l = g["arms"][side], g["legs"][side]
        joints[f"arm{side}"] = {"root": list(map(float, a["shoulder"])), "mid": list(map(float, a["elbow"])),
                                "end": list(map(float, a["hand"]))}
        joints[f"leg{side}"] = {"root": list(map(float, l["hip"])), "mid": list(map(float, l["knee"])),
                                "end": list(map(float, l["foot"]))}
    pkg["joints"] = joints
    pkg["layers"] = [l for l in pkg["layers"] if l["opacity"] and "~" not in l["name"]]  # shown at rest, no arm copies
    return pkg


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
