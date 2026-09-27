"""Render outfit items on the body in frames of arm motions, to look for leftovers at a glance.

usage: .venv/bin/python tools/outfit_frames.py setup/setup033 top/top034 [--motions wave:30 think:45 surprised:30]
  -> build/outfit_frames/<slot>_<item>.png  (rest, then each frame; zoom to the arms before judging)

The check sheet (tools/outfit_regions.py) scores how far an item strays from its regions, but it
cannot see a piece that the regions themselves put on the wrong side (a sliver, a drawn line):
those only show in the frames. Look at every item touched, in each frame, before calling it done.
"""
import argparse
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import catalog_rig  # noqa: E402
import motions as motion_defs  # noqa: E402
from catalog_model import Catalog  # noqa: E402
from export_lottie import export_lottie  # noqa: E402

OUT = ROOT / "build" / "outfit_frames"
CROP = (150, 360, 400, 660)  # shoulders to feet
BACKGROUND = (250, 230, 150, 255)  # a warm color: pale and white outfit parts still show


def frames(catalog, head_box, slot, item, specs):
    from rlottie_python import LottieAnimation
    _, rig, canvas, owned = catalog_rig.item_rig(catalog, slot, item, head_box)
    names = {p["name"] for p in rig.parts if p["name"] in owned or p["name"] == "body" or p["name"].startswith("body~armR")}  # (the arm drawn
    # in front of the body, auto_rig.arm_front_copies)
    motions = {m.name: m for m in (make() for make in motion_defs.ALL)}
    tiles = []
    for name, frame in [("idle", 0)] + specs:
        anim = LottieAnimation.from_data(json.dumps(export_lottie(rig, motions[name], canvas, only=names)))
        im = anim.render_pillow_frame(frame_num=frame).convert("RGBA")
        bg = Image.new("RGBA", im.size, BACKGROUND)
        bg.alpha_composite(im)
        w, h = CROP[2] - CROP[0], CROP[3] - CROP[1]
        tiles.append(bg.crop(CROP).resize((w * 2, h * 2), Image.LANCZOS))
    sheet = Image.new("RGB", (tiles[0].width * len(tiles), tiles[0].height), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * t.width, 0))
    return sheet


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("items", nargs="+", help="slot/item")
    ap.add_argument("--motions", nargs="+", default=["wave:30", "think:45", "surprised:30"])
    args = ap.parse_args()
    specs = [(m.split(":")[0], int(m.split(":")[1])) for m in args.motions]
    catalog = Catalog()
    head_box = catalog_rig.reference_head_box(catalog)
    OUT.mkdir(parents=True, exist_ok=True)
    for spec in args.items:
        slot, item = spec.split("/")
        path = OUT / f"{slot}_{item}.png"
        frames(catalog, head_box, slot, item, specs).save(path)
        print(path)


if __name__ == "__main__":
    main()
