"""Check sheet of the outfits' arm / leg / torso regions (pipeline/regions.py).

usage: .venv/bin/python tools/outfit_regions.py [--slots top bottom setup] [--items top012 ...]
  -> build/outfit_regions/index.html

Per outfit item: the item over the body with its regions tinted (arm: orange, leg: green,
torso: none), then the item alone in the frame of the arm motion (MOTIONS, limb tracks only)
where it strays most from how the regions say it should move: each rest pixel moved by its
region's bones (torso still, arm pixels with the arm). Red: drawn but should be bare (dragged
or stretched along); blue: bare but should be drawn (torn away). Worst items first.
"""
import argparse
import base64
import dataclasses
import io
import json
import re
import sys
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import catalog_rig  # noqa: E402
import regions  # noqa: E402
import splitting  # noqa: E402
from catalog_model import Catalog  # noqa: E402
from raster import part_mask  # noqa: E402
from export_lottie import export_lottie  # noqa: E402
from rig_model import Skin  # noqa: E402
from scipy import ndimage  # noqa: E402
from weights import region_weights  # noqa: E402
from svg_to_lottie import bezier_points, load_svg_paths  # noqa: E402
import motions as motion_defs  # noqa: E402

OUT = ROOT / "build" / "outfit_regions"
CROP = (170, 370, 380, 660)  # shoulders to feet
LIMB = re.compile(r"(upperarm|forearm|thigh|shin)_[LR]$")
MOTIONS = {"wave": 30, "think": 45, "surprised": 30, "angry": 30, "scared": 30}  # frames with the arms out


def frame_alpha(rig, motion, frame, canvas, only):
    """The parts `only` in a frame of the motion (rlottie), as an alpha mask."""
    from rlottie_python import LottieAnimation
    anim = LottieAnimation.from_data(json.dumps(export_lottie(rig, motion, canvas, only=only)))
    return np.asarray(anim.render_pillow_frame(frame_num=frame).convert("RGBA"))[..., 3] > 127


TINT = {regions.ARM_L: (255, 140, 0), regions.ARM_R: (255, 140, 0),
        regions.LEG_L: (40, 170, 90), regions.LEG_R: (40, 170, 90)}


def render(parts, canvas):
    W, H = canvas
    inner = ""
    for p in parts:
        body = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", (ROOT / p["svg"]).read_text().strip())
        inner += f'<g transform="translate({p["x"]} {p["y"]})">{body}</g>'
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" fill="none">{inner}</svg>'
    return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg)))).convert("RGBA")


def item_regions(rig, canvas, slot, owned):
    """(body, outfit parts, outfit mask, region label map, legs split?) of an item, or None if it has no outfit."""
    geo = rig.geometry
    body = next(p for p in rig.parts if p["name"] == "body")
    body_mask = part_mask(body, canvas)
    # (not the arm's copies drawn in front, auto_rig.arm_front_copies: their outlines counted as slivers)
    outfit = [p for p in rig.parts if p["name"] in owned and p.get("role") == "outfit" and not p.get("armFront")]
    if not outfit:
        return None
    mask = np.logical_or.reduce([part_mask(p, canvas) for p in outfit])
    subs = []
    for p in outfit:
        for q in load_svg_paths(ROOT / p["svg"]):
            for b in q["subpaths"]:
                subs.append(bezier_points(b)[:, 0] + np.array([p["x"], p["y"]]))
    gaps = regions.own_gaps(regions.body_gaps(body_mask, geo), mask & ~splitting.line_mask(outfit, mask.shape), geo)
    arm_polys = None if slot in regions.NO_ARMS else regions.arm_polygons(geo, gaps, mask)
    legs = regions.has_legs(slot, subs, mask, geo)
    labels = regions.region_map(mask.shape, geo, arm_polys, legs)
    if arm_polys:
        # a base shape's thin border along a sleeve drawn over it stays with the torso (splitting._underlay); a
        # thick piece left off the arm (a glove at the hip) still counts
        arm_pieces = _region_mask(outfit, regions.ARM_L, mask.shape) | _region_mask(outfit, regions.ARM_R, mask.shape)
        torso_pieces = _region_mask(outfit, regions.TORSO, mask.shape)
        border = np.isin(labels, (regions.ARM_L, regions.ARM_R)) & torso_pieces & ~arm_pieces
        half = int(splitting.UNDERLAY_BORDER // 2)  # (as wide as splitting gives back)
        border &= ~ndimage.binary_dilation(ndimage.binary_erosion(border, iterations=half), iterations=half)
        labels = np.where(border, regions.TORSO, labels)
    if arm_polys:  # in a glove zone the pieces are the arm's by path, not by place (splitting._gloved)
        for label, zone in regions.glove_zones(geo, mask).items():
            inside = _poly_mask(zone, mask.shape)
            on_arm = _region_mask(outfit, label, mask.shape)
            labels = np.where(inside & on_arm, label, np.where(inside & (labels == label), regions.TORSO, labels))
    return body, outfit, mask, labels, legs


def _poly_mask(poly, shape):
    import cv2
    out = np.zeros(shape, np.uint8)
    cv2.fillPoly(out, [np.round(np.asarray(poly, float)).astype(np.int32)], 1)
    return out.astype(bool)


def _region_mask(parts, label, shape):
    """Canvas mask of the parts' cut pieces of one region (data-region)."""
    import cv2
    import xml.etree.ElementTree as ET
    out = np.zeros(shape, np.uint8)
    for p in parts:
        root = ET.parse(ROOT / p["svg"]).getroot()
        for el in root.iter():
            if el.tag.endswith("path") and el.get("d") and el.get("data-region") == str(label):
                shape_ = splitting._to_pathops(el.get("d"), el.get("fill-rule"), (p["x"], p["y"]))
                for c in splitting._outlines(shape_):
                    pts = np.array([pt for _, pts in c for pt in pts], float)
                    if len(pts) >= 3:
                        cv2.fillPoly(out, [np.round(pts).astype(np.int32)], 1)
    return out.astype(bool)


def limb_motions():
    """Every motion with the limbs' tracks only: the body itself stays put, so whatever else moves was dragged."""
    return {m.name: dataclasses.replace(m, bones={n: b for n, b in m.bones.items() if LIMB.match(n)})
            for m in (make() for make in motion_defs.ALL)}


def arm_strays(rig, canvas, names, labels, motions):
    """(motion, frame, extra, missing, stray px) of the arm motion frame (MOTIONS) where the parts `names`
    stray most from how the regions say they should move: every rest pixel with its region's bones."""
    geo = rig.geometry
    rest = frame_alpha(rig, motions["wave"], 0, canvas, names)
    arm_labels = np.where(np.isin(labels, (regions.ARM_L, regions.ARM_R)), labels, regions.TORSO)
    ideal_skin = Skin(region_weights(arm_labels, geo["arms"], geo["armpit_y"]), base="root")
    ys, xs = np.nonzero(rest)
    pix = np.stack([xs, ys], axis=1).astype(float)
    H, W = rest.shape
    parts = [p for p in rig.parts if p["name"] in names and "/regions/" in p["svg"]]
    arm_pieces = _region_mask(parts, regions.ARM_L, rest.shape) | _region_mask(parts, regions.ARM_R, rest.shape)
    torso_pieces = _region_mask(parts, regions.TORSO, rest.shape) | _region_mask(parts, regions.SKIRT, rest.shape)
    hidden = ndimage.binary_dilation(arm_pieces & torso_pieces, iterations=1)
    copies = [p["name"] for p in rig.parts if p.get("armFront") and p["name"].split("~")[0] in set(names) | {"body"}]
    worst = None
    for name, frame in MOTIONS.items():
        moved = ideal_skin.deform(rig, motions[name], frame, pix)
        ideal = np.zeros_like(rest)
        xi, yi = np.round(moved[:, 0]).astype(int), np.round(moved[:, 1]).astype(int)
        ok = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
        ideal[yi[ok], xi[ok]] = True
        ideal = ndimage.binary_closing(ideal, iterations=1)
        actual = frame_alpha(rig, motions[name], frame, canvas, names)
        # a pixel's slack either way: edges and rounding are not strays; nor a torso piece that lay under an arm
        # piece at rest, showing as the arm moves away (a skirt's edge under a long glove)
        extra = actual & ~ndimage.binary_dilation(ideal, iterations=2) & ~hidden
        if copies:  # nor what the arm drawn in front covers (motions.think: auto_rig.arm_front_copies)
            extra &= ~frame_alpha(rig, motions[name], frame, canvas, copies)
        missing = ideal & ~ndimage.binary_dilation(actual, iterations=2)
        n = int(extra.sum() + missing.sum())
        if worst is None or n > worst[4]:
            worst = (name, frame, extra, missing, n)
    return worst


def check(catalog, slot, item, head_box):
    scene, rig, canvas, owned = catalog_rig.item_rig(catalog, slot, item, head_box)
    found = item_regions(rig, canvas, slot, owned)
    if found is None:
        return None
    body, outfit, mask, labels, legs = found
    names = {p["name"] for p in outfit}
    motions = limb_motions()
    name, frame, extra, missing, dragged = arm_strays(rig, canvas, names, labels, motions)

    img = render([body] + outfit, canvas)
    tint = np.zeros((*mask.shape, 4), np.uint8)
    for label, rgb in TINT.items():
        tint[(labels == label) & mask] = (*rgb, 110)
    img.alpha_composite(Image.fromarray(tint))
    from rlottie_python import LottieAnimation
    moved = LottieAnimation.from_data(json.dumps(export_lottie(rig, motions[name], canvas, only=names)))
    moved = moved.render_pillow_frame(frame_num=frame).convert("RGBA")
    red = np.zeros((*extra.shape, 4), np.uint8)
    red[extra] = (230, 20, 20, 255)
    red[missing] = (20, 80, 230, 255)
    moved.alpha_composite(Image.fromarray(red))
    w, h = CROP[2] - CROP[0], CROP[3] - CROP[1]
    tile = Image.new("RGBA", (w * 4, h * 2), (255, 255, 255, 255))
    for i, im in enumerate((img, moved)):
        tile.alpha_composite(im.crop(CROP).resize((w * 2, h * 2), Image.LANCZOS), (i * w * 2, 0))
    buf = io.BytesIO()
    tile.convert("RGB").save(buf, "PNG")
    return {"slot": slot, "item": item, "dragged": dragged, "motion": f"{name} {frame}", "legs": legs,
            "png": base64.b64encode(buf.getvalue()).decode()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slots", nargs="+", default=["top", "bottom", "setup"])
    ap.add_argument("--items", nargs="+")
    args = ap.parse_args()
    catalog = Catalog()
    head_box = catalog_rig.reference_head_box(catalog)
    rows = []
    for slot in args.slots:
        for it in catalog.slots[slot]["items"]:
            if args.items and it["id"] not in args.items:
                continue
            if not catalog.item_layers(slot, it["id"]):
                continue
            try:
                r = check(catalog, slot, it["id"], head_box)
            except Exception as e:  # noqa: BLE001 - one bad item must not stop the sheet
                print(f"{slot}/{it['id']}: {e}", flush=True)
                continue
            if r:
                rows.append(r)
                print(f"{slot}/{it['id']}: dragged {r['dragged']} px ({r['motion']})"
                      f"{' (legs)' if r['legs'] else ''}", flush=True)
    rows.sort(key=lambda r: -r["dragged"])
    OUT.mkdir(parents=True, exist_ok=True)
    cards = "".join(
        f'<figure><img src="data:image/png;base64,{r["png"]}"><figcaption><b>{r["slot"]}/{r["item"]}</b>'
        f' · 어긋난 픽셀 {r["dragged"]} ({r["motion"]}){" · 다리 분리" if r["legs"] else ""}'
        f'</figcaption></figure>' for r in rows)
    (OUT / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Outfit regions</title>'
        '<style>body{font:13px system-ui;margin:16px;background:#f4f4f4}main{display:flex;flex-wrap:wrap;gap:12px}'
        'figure{margin:0;background:#fff;padding:6px;border-radius:8px}img{width:420px;display:block}</style>'
        '<h1>의상 영역 점검</h1><p>왼쪽: 쉬는 자세(주황 팔 영역, 초록 다리 영역) · 오른쪽: 가장 많이 어긋난 모션 프레임'
        '(팔·다리 뼈만 움직임. 빨강: 끌려가거나 늘어난 픽셀, 파랑: 찢겨 빈 픽셀)</p><main>' + cards + '</main>')
    (OUT / "summary.json").write_text(json.dumps([{k: v for k, v in r.items() if k != "png"} for r in rows],
                                                 ensure_ascii=False, indent=1))
    print(OUT / "index.html")


if __name__ == "__main__":
    main()
