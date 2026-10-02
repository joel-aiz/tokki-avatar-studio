"""An avatar's rig package for 모아보기 (page.html): every item rigged on the spot
(catalog_rig.item_rig; nothing stored is needed, outfits skinned too), plus the limb joints.
server.py and the studio server serve the page and make a package for any selection.
"""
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
    with each limb's root, middle and end joint (where the page looks) added to its "joints"."""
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
    # beside the joints' rules (joint_rules.options). The layers hidden at rest stay in: the arms' copies in front of
    # the body are shown when an elbow folds in, as the 리깅 tab's engine shows them
    pkg["joints"] = {**pkg["joints"], **joints}
    return pkg
