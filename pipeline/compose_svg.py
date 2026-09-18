"""Compose part SVGs into one scene SVG using build/layout.json, then verify
against avatar.png and refine each part's offset to sub-pixel precision.

Part SVGs are exported at 1x, so layout positions (1x) apply directly.
Refinement: coordinate descent over (dx, dy) per part, minimizing the
whole-image error of the rendered scene.

Outputs (build/):
  scene.json         parts with refined float positions + z order (source of truth)
  avatar_scene.svg   composed static SVG
  scene_render.png   resvg render of avatar_scene.svg
"""
import io
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
PARTS_DIR = ROOT / "parts"
BUILD = ROOT / "build"
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

REFINE_STEPS = [0.5, 0.25, 0.125]  # search radius shrinks each pass
REFINE_PASSES = 2


def load_part_svg(name):
    path = PARTS_DIR / f"{name}.svg"
    if not path.exists() or path.stat().st_size == 0:
        return None
    root = ET.parse(path).getroot()
    inner = "".join(ET.tostring(child, encoding="unicode") for child in root)
    return {"width": float(root.get("width")), "height": float(root.get("height")), "inner": inner}


def scene_svg(canvas, parts):
    w, h = canvas
    body = []
    for p in sorted(parts, key=lambda p: p["z"]):  # back to front
        body.append(
            f'<g id="{p["id"]}" data-name="{p["name"]}" '
            f'transform="translate({p["x"]:.4f} {p["y"]:.4f})">{p["svg"]["inner"]}</g>'
        )
    return (f'<svg xmlns="{SVG_NS}" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">'
            + "".join(body) + "</svg>")


def render(svg):
    png = resvg_py.svg_to_bytes(svg_string=svg)
    return np.asarray(Image.open(io.BytesIO(bytes(png))).convert("RGBA"), np.float32) / 255.0


def premult(rgba):
    return np.concatenate([rgba[..., :3] * rgba[..., 3:], rgba[..., 3:]], axis=2)


def error(target, rgba):
    return float(np.sqrt(((target - premult(rgba)) ** 2).mean()))


def slug(name):
    return name.lower().replace(" ", "_")


def main():
    layout = json.loads((BUILD / "layout.json").read_text())
    canvas = layout["canvas"]
    target = premult(np.asarray(Image.open(ROOT / "avatar.png").convert("RGBA"), np.float32) / 255.0)

    parts = []
    for entry in layout["parts"]:
        svg = load_part_svg(entry["name"])
        if svg is None or entry.get("status") != "ok":
            print(f"{entry['name']:20s} skipped ({'no svg' if svg is None else entry.get('status')})")
            continue
        parts.append({"id": slug(entry["name"]), "name": entry["name"], "z": entry["z"],
                      "x": float(entry["x"]), "y": float(entry["y"]), "svg": svg})

    best = error(target, render(scene_svg(canvas, parts)))
    print(f"integer layout error: {best:.5f}")

    for step in REFINE_STEPS:
        for _ in range(REFINE_PASSES):
            for p in parts:
                x0, y0 = p["x"], p["y"]
                best_xy = (x0, y0)
                for dy in (-step, 0, step):
                    for dx in (-step, 0, step):
                        if dx == 0 and dy == 0:
                            continue
                        p["x"], p["y"] = x0 + dx, y0 + dy
                        e = error(target, render(scene_svg(canvas, parts)))
                        if e < best - 1e-7:
                            best, best_xy = e, (p["x"], p["y"])
                p["x"], p["y"] = best_xy
        print(f"after step {step}: error {best:.5f}")

    svg = scene_svg(canvas, parts)
    (BUILD / "avatar_scene.svg").write_text(svg)
    img = render(svg)
    Image.fromarray((img * 255 + 0.5).astype(np.uint8)).save(BUILD / "scene_render.png")
    diff = np.abs(target - premult(img)).max(axis=2)
    print(f"final error {best:.5f}, pixels off by >10%: {(diff > 0.1).mean() * 100:.2f}%")

    scene = {
        "canvas": canvas,
        "parts": [{"id": p["id"], "name": p["name"], "z": p["z"], "x": p["x"], "y": p["y"],
                   "width": p["svg"]["width"], "height": p["svg"]["height"],
                   "svg": f"parts/{p['name']}.svg"} for p in sorted(parts, key=lambda p: -p["z"])],
    }
    (BUILD / "scene.json").write_text(json.dumps(scene, indent=2))
    for p in scene["parts"]:
        print(f"  {p['name']:20s} ({p['x']:8.3f}, {p['y']:8.3f})")


if __name__ == "__main__":
    main()
