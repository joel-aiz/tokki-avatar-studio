"""Check every outfit for the leftovers a person used to find by eye, and list only the suspicious ones.

usage: .venv/bin/python tools/outfit_check.py [--slots top bottom setup shoes socks] [--items top012 ...]
                                              [--new] [--jobs 8]
  -> build/outfit_check/index.html (suspicious items first, worst first; the rest folded as passed)
     build/outfit_check/summary.json (every item's numbers: --new checks the items not in it yet)

Per item, the rules docs/outfit-regions.md was built from (its 실패 사례), as numbers:
  drag       arm motions: pixels that stray from how the regions say they should move (outfit_regions.py)
  poke       a leg spread (the hop's widest frame): the body's legs, hidden at rest, showing past the outfit
  arm_sliver a thin strip of a cut path that moves with an arm (the body's edge past the seam)
  left_sliver a thin strip cut off the torso piece on its own (a sleeve's inner edge left behind)
  cut_line   a drawn line cut along its length (half of it stays)
  arm_hem    a bottom, or a piece below the hands, that follows an arm
  skirt_move a skirt's waist or middle that moves when the legs spread
A flagged item is not always broken, and a passed one not always clean: look at the frames of the
flagged ones, and fix the rules (not the item) for those that really are (docs/outfit-regions.md).
"""
import argparse
import base64
import dataclasses
import io
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tools"))

import catalog_rig  # noqa: E402
import motion_types  # noqa: E402
import regions  # noqa: E402
import splitting  # noqa: E402
from catalog_model import Catalog  # noqa: E402
from export_lottie import export_lottie  # noqa: E402
from outfit_regions import arm_strays, frame_alpha, item_regions, limb_motions  # noqa: E402
from svg_to_lottie import bezier_points, load_svg_paths  # noqa: E402

OUT = ROOT / "build" / "outfit_check"
SLOTS = ["top", "bottom", "setup", "shoes", "socks"]
CROP = (150, 360, 400, 670)  # shoulders to feet
BACKGROUND = (250, 230, 150, 255)  # a warm color: pale and white outfit parts still show
VISIBLE = 20  # px²: bits smaller than this hide under the seam's overlap
# over these an item is suspicious (all 110 outfits were at most 18 px off once fixed, 2026-09-24)
LIMITS = {"drag": 40, "poke": 40, "arm_sliver": 1, "left_sliver": 1, "cut_line": 1, "arm_hem": 1, "skirt_move": 1}
LABELS = {"drag": "팔 모션에서 어긋난 픽셀", "poke": "다리 벌릴 때 옷 밖으로 나온 다리 픽셀",
          "arm_sliver": "팔에 딸려 가는 가는 조각", "left_sliver": "몸통에 남는 가는 조각",
          "cut_line": "길이 방향으로 잘린 선", "arm_hem": "팔을 따라가는 하의·손 아래 조각",
          "skirt_move": "다리 벌릴 때 움직이는 치마 허리·가운데"}

CATALOG = HEAD_BOX = None


def _init(head_box):
    global CATALOG, HEAD_BOX
    CATALOG, HEAD_BOX = Catalog(), head_box


def _widths(path, offset, near_arm):
    """[(area, mean width, at an arm's seam?)] of the path's outlines (near_arm: a mask of the arm
    regions grown a few px): thin strips cut elsewhere (a stripe cut across at the hips) are fine."""
    out = []
    H, W = near_arm.shape
    for c in splitting._outlines(splitting._to_pathops(path["d"], path["attrs"].get("fill-rule"), (0, 0))):
        x0, y0, x1, y1 = c.bounds
        box = near_arm[max(int(y0 + offset[1]), 0):min(int(y1 + offset[1]) + 1, H),
                       max(int(x0 + offset[0]), 0):min(int(x1 + offset[0]) + 1, W)]
        out.append((abs(c.area), abs(c.area) / max(x1 - x0, y1 - y0, 1e-6), bool(box.any())))
    return out


def _leg_spread(motions):
    """(motion, frame) where the hop spreads the legs the most, its leg tracks only (a hanging hand
    beside the hips is not a leg)."""
    m = motions["hop"]
    motions["hop_legs"] = dataclasses.replace(m, bones={n: b for n, b in m.bones.items()
                                                        if n.startswith(("thigh", "shin"))})
    track = m.bones["thigh_L"].rotate
    return "hop_legs", max(range(m.frames + 1), key=lambda f: abs(float(track.value(f))))


def pieces_found(rig, slot, names, spread, labels):
    """{rule: [canvas boxes of the pieces breaking it]} from the cut pieces and their weights."""
    geo = rig.geometry
    radius = min(a["radius"] for a in geo["arms"].values())
    hand_y = max(a["hand"][1] for a in geo["arms"].values())
    found = {k: [] for k in ("arm_sliver", "left_sliver", "cut_line", "arm_hem", "skirt_move")}
    near_arm = ndimage.binary_dilation(np.isin(labels, (regions.ARM_L, regions.ARM_R)), iterations=4)
    for name in names:
        part = next(p for p in rig.parts if p["name"] == name)
        skin = rig.skins[name]
        for path in load_svg_paths(ROOT / part["svg"]):
            attrs = path["attrs"]
            pts = np.concatenate([bezier_points(b)[:, 0] for b in path["subpaths"]]) + [part["x"], part["y"]]
            box = (*pts.min(axis=0), *pts.max(axis=0))
            region = attrs.get("data-region")
            region = int(region) if region and region.isdigit() else 0  # ("vertex", "web": each point its own)
            if attrs.get("data-cut") == "piece" and path.get("fill") is not None:
                widths = [o for o in _widths(path, (part["x"], part["y"]), near_arm) if o[0] > VISIBLE]
                thin = [(a, near) for a, w, near in widths if w < splitting.SLIVER_WIDTH * radius]
                if region in (regions.ARM_L, regions.ARM_R) and any(near for _, near in thin):
                    found["arm_sliver"].append(box)
                if region == regions.TORSO and len(widths) > 1:
                    biggest = max(widths)[0]
                    if any(a < biggest and near for a, near in thin):
                        found["left_sliver"].append(box)
                if region in (regions.TORSO, regions.ARM_L, regions.ARM_R) and widths and \
                        all(w <= splitting.LINE_WIDTH and near for _, w, near in widths):
                    found["cut_line"].append(box)
            w = skin.weight_fn(pts, **skin.context_for(pts, attrs))
            arm = sum((v for k, v in w.items() if k.startswith(("upperarm", "forearm"))), np.zeros(1))
            if arm.max() > 0.01 and (slot in regions.NO_ARMS or pts[:, 1].min() > hand_y + 5):
                found["arm_hem"].append(box)
            if region == regions.SKIRT:
                moved = np.abs(skin.deform(rig, spread[0], spread[1], pts, **skin.context_for(pts, attrs))
                               - pts).max(axis=1)
                still = (np.abs(pts[:, 0] - geo["leg_split_x"]) < 2) | (pts[:, 1] < geo["crotch_y"] - 25)
                if moved[still].max(initial=0) > 1:
                    found["skirt_move"].append(box)
    return found


def legs_poking(rig, canvas, names, motions, spread):
    """Pixels of the body's legs, hidden under the outfit at rest, that show when the legs spread: each
    hidden pixel moved with the legs, where the outfit no longer covers it (a skirt the legs step out
    of; a trouser leg moves with its leg and keeps covering it, however its cuff tilts)."""
    geo = rig.geometry
    name, frame = spread
    outfit_rest = frame_alpha(rig, motions[name], 0, canvas, names)
    body_rest = frame_alpha(rig, motions[name], 0, canvas, {"body"})
    # a pixel's slack at the outfit's edge; the legs only
    hidden = body_rest & ndimage.binary_erosion(outfit_rest, iterations=2)
    hidden[:int(round(geo["crotch_y"])) + 1] = False
    poke = np.zeros_like(hidden)
    ys, xs = np.nonzero(hidden)
    if not len(ys):
        return poke
    pix = np.stack([xs, ys], axis=1).astype(float)
    skin = rig.skins["body"]
    w = skin.weight_fn(pix)
    pix = pix[sum((v for k, v in w.items() if k.startswith(("thigh", "shin"))), np.zeros(len(pix))) > 0.5]
    if not len(pix):  # the hands hanging under a long hem are no legs
        return poke
    moved = np.round(skin.deform(rig, motions[name], frame, pix)).astype(int)
    H, W = hidden.shape
    ok = (moved[:, 0] >= 0) & (moved[:, 0] < W) & (moved[:, 1] >= 0) & (moved[:, 1] < H)
    moved = moved[ok]
    covered = frame_alpha(rig, motions[name], frame, canvas, names)
    out = ~covered[moved[:, 1], moved[:, 0]]
    poke[moved[out, 1], moved[out, 0]] = True
    return ndimage.binary_opening(poke)  # a pixel's slack


def frame_image(rig, canvas, names, motion, frame, marks=(), boxes=()):
    from rlottie_python import LottieAnimation
    anim = LottieAnimation.from_data(json.dumps(export_lottie(rig, motion, canvas, only=names | {"body"})))
    im = anim.render_pillow_frame(frame_num=frame).convert("RGBA")
    bg = Image.new("RGBA", im.size, BACKGROUND)
    bg.alpha_composite(im)
    for mask, rgb in marks:
        layer = np.zeros((*mask.shape, 4), np.uint8)
        layer[mask] = (*rgb, 255)
        bg.alpha_composite(Image.fromarray(layer))
    draw = ImageDraw.Draw(bg)
    for x0, y0, x1, y1 in boxes:
        draw.rectangle((x0 - 2, y0 - 2, x1 + 2, y1 + 2), outline=(220, 0, 200, 255), width=1)
    w, h = CROP[2] - CROP[0], CROP[3] - CROP[1]
    return bg.crop(CROP).resize((w * 2, h * 2), Image.LANCZOS)


def check(slot, item):
    _, rig, canvas, owned = catalog_rig.item_rig(CATALOG, slot, item, HEAD_BOX)
    found = item_regions(rig, canvas, slot, owned)
    if found is None:
        return None
    _, outfit, _, labels, legs = found
    names = {p["name"] for p in outfit}
    motions = limb_motions()
    spread = _leg_spread(motions)
    boxes = pieces_found(rig, slot, names, (motions[spread[0]], spread[1]), labels)
    numbers = {k: len(v) for k, v in boxes.items()}
    arm = None
    # (an animal suit, motion_types SUIT: not cut at the arms, and no motion of its turns them)
    if slot not in regions.NO_ARMS and item not in motion_types.suits():
        arm = arm_strays(rig, canvas, names, labels, motions)
        numbers["drag"] = arm[4]
    # (an outfit of too many points, motion_types LEGFIX: the legs under it stay still)
    heavy = motion_types.leg_fixed(CATALOG, slot, item)
    poke = legs_poking(rig, canvas, names, motions, spread)
    numbers["poke"] = 0 if heavy else int(poke.sum())
    over = {k: v for k, v in numbers.items() if v >= LIMITS[k]}
    row = {"slot": slot, "item": item, "legs": legs, "numbers": numbers,
           "over": over, "score": sum(v / LIMITS[k] for k, v in over.items())}
    if arm:
        row["arm_frame"] = f"{arm[0]} {arm[1]}"
    if over:
        tiles = [frame_image(rig, canvas, names, motions["wave"], 0, boxes=[b for v in boxes.values() for b in v])]
        if arm:
            tiles.append(frame_image(rig, canvas, names, motions[arm[0]], arm[1],
                                     marks=[(arm[2], (230, 20, 20)), (arm[3], (20, 80, 230))]))
        tiles.append(frame_image(rig, canvas, names, motions[spread[0]], spread[1], marks=[(poke, (230, 20, 20))]))
        sheet = Image.new("RGB", (tiles[0].width * len(tiles), tiles[0].height), "white")
        for i, t in enumerate(tiles):
            sheet.paste(t, (i * t.width, 0))
        buf = io.BytesIO()
        sheet.save(buf, "PNG")
        row["png"] = base64.b64encode(buf.getvalue()).decode()
    return row


def page(rows, failed):
    flagged = sorted((r for r in rows if r["over"]), key=lambda r: -r["score"])
    passed = sorted((r for r in rows if not r["over"]), key=lambda r: (r["slot"], r["item"]))

    def card(r):
        issues = "".join(f"<li>{LABELS[k]} <b>{v}</b></li>" for k, v in sorted(r["over"].items(),
                                                                                key=lambda kv: -kv[1] / LIMITS[kv[0]]))
        return (f'<figure><figcaption><b>{r["slot"]}/{r["item"]}</b><ul>{issues}</ul></figcaption>'
                f'<img src="data:image/png;base64,{r["png"]}"></figure>')
    errors = "".join(f"<li>{s}/{i}: {e}</li>" for s, i, e in failed)
    return (
        '<!doctype html><meta charset="utf-8"><title>Outfit check</title>'
        '<style>body{font:14px system-ui;margin:16px;background:#f4f4f4;color:#222}'
        'figure{margin:0 0 16px;background:#fff;padding:8px;border-radius:8px}'
        'img{max-width:100%;display:block}ul{margin:4px 0 8px;padding-left:20px}'
        'details{background:#fff;padding:8px;border-radius:8px}</style>'
        f'<h1>의상 자동 점검</h1><p>확인 필요 <b>{len(flagged)}</b>개 · 통과 {len(passed)}개'
        f'{f" · 오류 {len(failed)}개" if failed else ""}</p>'
        '<p>그림: 쉬는 자세(보라 상자: 규칙에 걸린 조각) · 가장 많이 어긋난 팔 모션 프레임(빨강: 끌려가거나 늘어난 픽셀, '
        '파랑: 찢겨 빈 픽셀) · 깡충 다리 벌림(빨강: 옷 밖으로 나온 다리). 걸렸다고 모두 깨진 것은 아니니 그림을 보고 판단한다.</p>'
        + (f'<h2>오류</h2><ul>{errors}</ul>' if errors else "")
        + "".join(card(r) for r in flagged)
        + f'<details><summary>통과 {len(passed)}개</summary><p>'
        + ", ".join(f'{r["slot"]}/{r["item"]}' for r in passed) + '</p></details>')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slots", nargs="+", default=SLOTS)
    ap.add_argument("--items", nargs="+")
    ap.add_argument("--new", action="store_true", help="only the items not in the last summary.json")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()
    catalog = Catalog()
    summary_path = OUT / "summary.json"
    known = {}
    if summary_path.exists():
        known = {(r["slot"], r["item"]): r for r in json.loads(summary_path.read_text())}
    todo = [(slot, it["id"]) for slot in args.slots for it in catalog.slots[slot]["items"]
            if (not args.items or it["id"] in args.items) and catalog.item_layers(slot, it["id"])
            and not (args.new and (slot, it["id"]) in known)]
    print(f"{len(todo)} items, {args.jobs} jobs", flush=True)
    head_box = catalog_rig.reference_head_box(catalog)
    rows, failed = [], []
    with ProcessPoolExecutor(args.jobs, initializer=_init, initargs=(head_box,)) as pool:
        jobs = {pool.submit(check, slot, item): (slot, item) for slot, item in todo}
        for job in as_completed(jobs):
            slot, item = jobs[job]
            try:
                r = job.result()
            except Exception as e:  # noqa: BLE001 - one bad item must not stop the sheet
                failed.append((slot, item, str(e)))
                print(f"{slot}/{item}: {e}", flush=True)
                continue
            if r:
                rows.append(r)
                verdict = ", ".join(f"{k} {v}" for k, v in r["over"].items()) or "ok"
                print(f"{slot}/{item}: {verdict}", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    # the page shows this run; the summary keeps every item checked so far (--new, --items add to it)
    for r in rows:
        known[(r["slot"], r["item"])] = {k: v for k, v in r.items() if k != "png"}
    summary_path.write_text(json.dumps(sorted(known.values(), key=lambda r: (r["slot"], r["item"])),
                                       ensure_ascii=False, indent=1))
    (OUT / "index.html").write_text(page(rows, failed))
    flagged = sum(1 for r in rows if r["over"])
    print(f"확인 필요 {flagged}개 / {len(rows)}개 -> {OUT / 'index.html'}")
    return 1 if flagged or failed else 0


if __name__ == "__main__":
    sys.exit(main())
