"""Check the arm drawn in front of the body (auto_rig.arm_front_copies, motions.think) on every item of the slots.

usage: .venv/bin/python tools/arm_front_check.py [top setup bditem bddeco hair ...] [--items top/top034 ...] [--quick]
                                                 [--workers 4] [--frames 0,5,20,45,80]
  -> build/arm_front_check/<slot>.png  (per item: think frames on the whole avatar, 2x around the arm)
     build/arm_front_check/summary.json  (per item: pixels changed at rest as the copies switch on)

Two things to look at, each on every item:
- "rest": the copies switching on with the arm still at rest must not change the picture (it flickers as the
  hand starts up): anything over 20 px is listed first. Hair, hoods or a coat's edge over the arm, a sleeveless
  top's edge, stripes the sleeve copy covers all showed here.
- the frames: the arm must read as one arm in front of the body (its outline over a top of its color, the
  forearm over the upper arm's lines, a glove on the hand, no sliver of the outfit riding on it).
Rendered by lottie-web (as the studio shows it) from a scratch store: the studio's is left as it is.
"""
import argparse
import json
import os
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "arm_front_check"
BASE = {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"}
SLOTS = ["top", "setup", "bditem", "bddeco", "hair", "headwear", "beard", "faceitem", "spitem"]
# --quick: one item for each thing once fixed (docs/emotion-motion-guide.md 3.5.1)
QUICK = ["setup/setup033", "top/top003", "top/top034", "top/top005", "top/top029", "top/top013", "top/top025",
         "setup/setup011", "setup/setup029", "setup/setup019", "bddeco/item019", "bddeco/item002", "bddeco/item013",
         "bddeco/Item031", "bddeco/Item032",  # held: under the copies, the fading doll / honey pot flickered
         "headwear/headwear015", "headwear/headwear006", "faceitem/faceitem001", "spitem/spitem001"]
SCALE = 2
CROP = (170, 330, 390, 600)  # canvas px: the chin to the hips, the screen-right arm
FRAMES = "0,5,20,45,80"
REST_LIMIT = 20  # px changed at rest past which an item is listed first
CELL = 4  # canvas px: the change's place is told in cells of this size (rest_check)
# shown at rest in think (not the outline); the screen-left arm's alike (auto_rig.ARM_FRONT_TRACKS). Each arm's
# copies switched on by themselves: the px changed are the worse arm's
TOGGLED = (("arm_front_R", "arm_front_edge_R"), ("arm_front_L", "arm_front_edge_L"))


def selection(slot, item):
    sel = dict(BASE)
    if slot == "setup":
        sel.pop("top"), sel.pop("bottom")
    sel[slot] = item
    return sel


def _worker_init():
    os.environ["AVATAR_RIGGED_DIR"] = tempfile.mkdtemp()
    sys.path.insert(0, str(ROOT / "pipeline"))
    import catalog_rig
    catalog_rig.WORK = Path(tempfile.mkdtemp())


def _render(lottie, frames):
    """The frames as drawn (over nothing), SCALE times: by the renderer the checks keep open (pipeline/checks.py: a
    Chrome started for each picture, four an item, was most of this check's time)."""
    import numpy as np
    import checks
    return [im.astype(np.int16) for im in checks.render(lottie, frames, scale=SCALE, on_white=False)]


_RIGS = {}  # the items rigged for the pictures, kept for the process (the base, the face and the hair are every item's)


def rest_check(spec):
    """(spec, px changed at rest, a picture of it (checks.picture, a PNG data URL) or None, where it changed: {"side":
    the arm, "cells": the canvas cells of CELL px changed}): check() without the frames (tools/check_all.py: two
    items changing at the same place are one problem)."""
    return check(spec, None)


def check(spec, frames):
    """(spec, px changed at rest, tiles as a uint8 array) for one slot/item; frames None: (spec, px changed at rest,
    a picture of the change or None, where it changed)."""
    import numpy as np
    import catalog_rig
    from catalog_model import Catalog
    from rig_model import LINEAR, Motion, Track
    import motion_types
    slot, item = spec.split("/")
    cat = Catalog()
    sel = selection(slot, item)
    catalog_rig.generate([(s, i) for s, i in sel.items() if i] + [("base", "-")], ["think"], catalog=cat)
    # the same frame with the copies off and on (between two frames an accessory's own motion changes the picture)
    rigs, head_box, worst = _RIGS, catalog_rig.reference_head_box(cat), None
    # (an animal suit's arms stay put and its motions never show the copies, motion_types.stripped: nothing to switch)
    suit = slot == motion_types.SUIT_SLOT and item in motion_types.suits()
    for tracks in () if suit else TOGGLED:
        shots = []
        for shown in (0, 100):
            rest = Motion("rest", 30, 2)
            for track in tracks:
                rest.opacity[track] = Track([(0, shown), (2, shown)], [LINEAR])
            rest.face_span = (0, 2)
            lottie, _ = catalog_rig.live_compose(cat, sel, rest, head_box, rigs)
            shots += _render(lottie, [1])
        side_mask = np.abs(shots[0] - shots[1]).max(axis=2) > 40
        if worst is None or side_mask.sum() > worst[2].sum():
            worst = (*shots, side_mask, tracks[0][-1])
    off, on, mask, side = worst or (None, None, None, None)
    changed = int(mask.sum()) if worst else 0
    if frames is None:
        import checks
        if changed <= REST_LIMIT:
            return spec, changed, None, None
        ys, xs = np.nonzero(mask)
        cells = sorted({(int(x) // (CELL * SCALE), int(y) // (CELL * SCALE)) for x, y in zip(xs, ys)})
        return spec, changed, checks.picture([off, on], mask), {"side": side, "cells": [list(c) for c in cells]}
    lottie, _ = catalog_rig.compose(cat, sel, "think")
    x0, y0, x1, y1 = (v * SCALE for v in CROP)
    tiles = []
    for im in _render(lottie, frames):
        white = np.full_like(im, 255)
        a = im[..., 3:4] / 255
        tiles.append((im * a + white * (1 - a))[y0:y1, x0:x1].astype(np.uint8))
    return spec, changed, np.concatenate(tiles, axis=1)


def sheet(rows, path):
    import numpy as np
    from PIL import Image, ImageDraw
    label = 160
    h, w = rows[0][2].shape[:2]
    im = Image.new("RGB", (label + w, h * len(rows)), "white")
    draw = ImageDraw.Draw(im)
    for k, (spec, changed, tiles) in enumerate(rows):
        im.paste(Image.fromarray(np.ascontiguousarray(tiles[..., :3])), (label, k * h))
        draw.text((8, k * h + 8), spec, fill="black")
        draw.text((8, k * h + 24), f"rest {changed}px", fill="red" if changed > REST_LIMIT else "gray")
    im.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("slots", nargs="*", default=SLOTS)
    ap.add_argument("--items", nargs="*", default=[], help="slot/item (in place of whole slots)")
    ap.add_argument("--quick", action="store_true", help="only the items once fixed (QUICK)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--frames", default=FRAMES)
    ap.add_argument("--per-sheet", type=int, default=12)
    ap.add_argument("--out", type=Path, default=OUT, help="folder of the sheets and the summary")
    args = ap.parse_args()
    out = args.out
    sys.path.insert(0, str(ROOT / "pipeline"))
    from catalog_model import Catalog
    cat = Catalog()
    specs = QUICK if args.quick else args.items or [f"{s}/{i['id']}" for s in args.slots for i in cat.slots[s]["items"]]
    unknown = [s for s in specs if s.split("/")[1] not in {i["id"] for i in cat.slots[s.split("/")[0]]["items"]}]
    if unknown:
        ap.error(f"no such items: {unknown}")
    frames = [int(f) for f in args.frames.split(",")]
    out.mkdir(parents=True, exist_ok=True)
    results, failed = [], []
    with ProcessPoolExecutor(args.workers, initializer=_worker_init) as pool:
        futures = {spec: pool.submit(check, spec, frames) for spec in specs}
        for spec, fut in futures.items():
            try:
                results.append(fut.result())
            except Exception as e:  # noqa: BLE001 - one item's failure is reported, the rest go on
                failed.append((spec, repr(e)[:300]))
            print(spec, results[-1][1] if results and results[-1][0] == spec else "FAILED", flush=True)
    by_slot = {}
    for r in results:
        by_slot.setdefault(r[0].split("/")[0], []).append(r)
    for slot, rows in by_slot.items():
        for n in range(0, len(rows), args.per_sheet):
            sheet(rows[n:n + args.per_sheet], out / f"{slot}_{n // args.per_sheet + 1}.png")
    summary = {"rest": {spec: c for spec, c, _ in sorted(results, key=lambda r: -r[1])}, "failed": dict(failed)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    over = [(s, c) for s, c in summary["rest"].items() if c > REST_LIMIT]
    print(f"{len(results)} items, {len(over)} over {REST_LIMIT}px at rest: {over}; failed: {[f for f, _ in failed]}")


if __name__ == "__main__":
    main()
