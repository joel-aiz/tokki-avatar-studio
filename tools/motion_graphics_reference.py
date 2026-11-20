"""Write the reference face's record for a made motion's drawn graphics (모션 만들기, stage 2).

usage: .venv/bin/python tools/motion_graphics_reference.py [--out PATH]   -> catalog/motion_graphics_reference.json

Measured on the tests' catalog (tests/fixtures/catalog, catalog_store.FIXTURE: the one tests/test_motion_graphics.py
compares the file against), whichever one this Mac has loaded; AVATAR_CATALOG_DIR given picks another.

The reference face (faceexpression001-01 on the base body, the catalog's head box) rigged as every item is, measured:
the canvas, the eye radius r and the anchors (auto_rig: geometry["marks"]), the eyes and the mouth in px, and the
existing comic marks drawn in r from their anchor (the AI's examples), with the limits they set: the biggest mark
(markMax), the middle one (markMid: the size "mark" of a brief), the thinnest and the thickest line, and the fastest a
mark moves; and the head's width in r (head: the size "head" of a brief). Run it again when the marks or the anchors
change (tests/test_motion_graphics.py fails until then).
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
from svgpathtools import parse_path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

if __name__ == "__main__":
    # (before the pipeline is imported: it reads the catalog's paths then) the tests' catalog, as the file is checked
    import catalog_store  # noqa: E402
    os.environ.setdefault("AVATAR_CATALOG_DIR", str(catalog_store.FIXTURE))

import motion_graphics  # noqa: E402
import motions as motion_defs  # noqa: E402
import rig_pose  # noqa: E402
from generated import eye_circles  # noqa: E402
from svg_to_lottie import cubic_at, load_svg_paths, segment_to_cubic  # noqa: E402

FACE = ("faceexpression", "faceexpression001-01")
MARK_ANCHORS = {"star_a": "top"}  # a mark drawn from another anchor than the marks' spot (the dizzy stars' orbit)
CURVE_SAMPLES = 24  # points along each curve for a bounding box (the handles overshoot)


def _round(v):
    """Floats to 3 decimals, tuples to lists: what json writes and reads back as it is."""
    if isinstance(v, dict):
        return {k: _round(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)):
        return [_round(x) for x in v]
    if isinstance(v, (float, np.floating)):
        return round(float(v), 3) + 0.0  # (no -0.0)
    return v


def _num(v):
    s = f"{v:.2f}"
    return "0.00" if s == "-0.00" else s


def _hex(color):
    c = color.strip().upper()
    if len(c) == 4 and c.startswith("#"):
        c = "#" + "".join(ch * 2 for ch in c[1:])
    if len(c) != 7 or not c.startswith("#"):
        raise ValueError(f"not a #RRGGBB color: {color}")
    return c


def _cubics(d, shift):
    """[(closed, [(p0, c1, c2, p1) as arrays])] of each subpath of d, moved by shift (canvas px)."""
    out = []
    for sub in parse_path(d).continuous_subpaths():
        segs = [tuple(np.array([z.real, z.imag]) + shift for z in segment_to_cubic(s))
                for s in sub if abs(s.end - s.start) > 1e-9]
        out.append((abs(sub.start - sub.end) < 1e-6, segs))
    return out


def _d(subpaths, origin, r):
    """Absolute M/L/C/Z in r from origin, 2 decimals; a straight segment as L."""
    at = lambda p: " ".join(_num(v) for v in (p - origin) / r)  # noqa: E731
    d = ""
    for closed, segs in subpaths:
        d += "M" + at(segs[0][0])
        for p0, c1, c2, p1 in segs:
            straight = np.allclose(c1, p0) and np.allclose(c2, p1)
            d += ("L" + at(p1)) if straight else ("C" + " ".join(at(p) for p in (c1, c2, p1)))
        d += "Z" if closed else ""
    return d


def _points(subpaths):
    ts = np.linspace(0, 1, CURVE_SAMPLES)
    return np.concatenate([cubic_at(seg, ts) for _, segs in subpaths for seg in segs])


def _part(rig, name):
    return next(p for p in rig.parts if p["name"] == name)


def _paths(part):
    """[(svg path, its subpaths' cubics in canvas px)] of a part."""
    shift = np.array([part["x"], part["y"]], float)
    return [(p, _cubics(p["d"], shift)) for p in load_svg_paths(ROOT / part["svg"])]


def _mark_parts(name):
    """The parts a mark is drawn with: a clip's (the bulb's rays, the thought's dots), else the mark's own part."""
    return rig_pose.MARK_CLIPS[name][1] if name in rig_pose.MARK_CLIPS else (name,)


def _mark(rig, name, origin, r):
    """{"shapes": [...]} of a mark in r from origin, and its bounding box and stroke widths in r."""
    shapes, points, widths = [], [], []
    for part_name in _mark_parts(name):
        for p, subpaths in _paths(_part(rig, part_name)):
            d = _d(subpaths, origin, r)
            pts = (_points(subpaths) - origin) / r
            # SVG paints the stroke over the fill: a path with both is two shapes, the fill first
            if p["fill"] is not None:
                shape = {"type": "path", "d": d, "fill": _hex(p["attrs"]["fill"])}
                opacity = p["fill_opacity"] * p["opacity"]
                shapes.append({**shape, **({"opacity": opacity} if opacity < 1 else {})})
                points.append(pts)
            if p["stroke"] is not None:
                width = p["stroke_width"] / r
                shape = {"type": "path", "d": d, "stroke": _hex(p["attrs"]["stroke"]), "width": width}
                opacity = p["stroke_opacity"] * p["opacity"]
                shapes.append({**shape, **({"opacity": opacity} if opacity < 1 else {})})
                widths.append(width)
                points += [pts - width / 2, pts + width / 2]  # the line's own thickness
    pts = np.concatenate(points)
    return shapes, pts.min(axis=0), pts.max(axis=0), widths


def _speed(rig, r):
    """The fastest a comic mark moves on its own (its bone's translation, the head's not counted), in r a frame,
    over the frames it shows: {clip: speed}."""
    bone_of = {p["name"]: p["bone"] for p in rig.parts}
    out = {}
    for clip, (motion_name, parts) in rig_pose.MARK_CLIPS.items():
        m = motion_defs.__dict__[motion_name]()
        fastest = 0.0
        for part in parts:
            track, shown = m.bones.get(bone_of[part]), m.opacity.get(part)
            if track is None or track.translate is None or shown is None:
                continue
            for f in range(m.frames):
                if max(float(shown.value(f)), float(shown.value(f + 1))) <= 0:
                    continue
                step = np.linalg.norm(track.translate.value(f + 1) - track.translate.value(f))
                fastest = max(fastest, float(step) / r)
        out[clip] = fastest
    return out


def measure(get_rig):
    """The record, measured now (nothing written). get_rig(slot, item) -> (scene, rig, canvas, owned), as
    catalog_rig.item_rig with the catalog's reference head box (tests: the item_rigs fixture)."""
    _, rig, canvas, _ = get_rig(*FACE)
    g = rig.geometry["marks"]
    r = g["r"]
    head_box = rig.geometry["head_box"]  # [x0, y0, x1, y1] in canvas px
    eye = _part(rig, "eye")
    mouth = np.concatenate([_points(s) for _, s in _paths(_part(rig, "mouth"))])
    marks, sizes, widths = {}, [], []
    for name in motion_graphics.REFERENCE_MARKS:
        anchor = MARK_ANCHORS.get(name, "spot")
        shapes, lo, hi, w = _mark(rig, name, np.array(g[anchor], float), r)
        marks[name] = {"anchor": anchor, "shapes": shapes}
        sizes.append(float(np.linalg.norm(hi - lo)))
        widths += w
    return _round({
        "face": FACE[1], "canvas": list(canvas), "r": r,
        "anchors": {k: g[k] for k in motion_graphics.ANCHORS},
        "eyes": [[c[0] + eye["x"], c[1] + eye["y"], rad] for c, rad in eye_circles(eye)],
        "mouth": [*mouth.min(axis=0), *mouth.max(axis=0)],
        "marks": marks,
        "markMax": max(sizes),
        "markMid": float(np.median(sizes)),  # (an even count: the mean of the middle two)
        "head": float(head_box[2] - head_box[0]) / r,
        "strokes": [min(widths), max(widths)],
        "speed": max(_speed(rig, r).values()),
    })


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=motion_graphics.REFERENCE, help="default: %(default)s")
    out = ap.parse_args().out
    import catalog_rig
    from catalog_model import Catalog
    catalog = Catalog()
    head_box = catalog_rig.reference_head_box(catalog)
    record = measure(lambda slot, item: catalog_rig.item_rig(catalog, slot, item, head_box))
    out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {out}: r {record['r']}, markMax {record['markMax']}, "
          f"markMid {record['markMid']}, head {record['head']}, strokes {record['strokes']}, "
          f"speed {record['speed']}")


if __name__ == "__main__":
    main()
