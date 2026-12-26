"""A designer's shoes or socks drawn from the front (the feet where the figure's are) made what the 리깅 테스트 wears: the
drawing of tools/pose_rig_lab/shoes_v2/ and socks_v2/, a group a foot with the height of its top. Nothing is drawn anew:
each shape goes to its foot. ValueError (Korean) for a drawing that is not two feet apart, in their place.
"""
import io
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pathops
import resvg_py
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
import parts_v2_legs  # noqa: E402
import parts_v2_lottie as lottie  # noqa: E402

MIDDLE = 99.946                    # the figure's: the right foot is the left one turned over at it
FOOT = 88.35                       # the middle of the left foot...
OFF, SOLE, SOLE_OFF = 5, 237.8, 4  # ...how far a drawn one may be from it, where its sole is, and how far from that
TOUCH = 0.5                        # px a shape may go past the middle
KNEE_SOCK = 211                    # a sock whose top is over this goes up to the knee: its colours by height (build.py socks_v2 "up")
SHIN = 226                         # ...down to here, its foot drawn from here on
SCALE = 10                         # px a unit the colours are read at
NAMED = {"white": "#FFFFFF", "black": "#000000"}
PASSED = ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "fill-rule", "fill-opacity", "stroke-opacity")


def _shapes(svg):
    """The drawing's shapes in order: (path on the canvas, the rest of its attributes), a fill and a line apart."""
    out = []

    def walk(e, m, had, clear):
        tag = e.tag.split("}")[-1]
        if tag in ("defs", "clipPath", "title", "desc"):
            return
        own = {k: v.strip().removesuffix("px") for k, v in e.attrib.items()}
        m = lottie.mul(m, lottie.transform(own.get("transform") or ""))
        had = {**had, **{k: own[k] for k in PASSED if k in own}}
        clear *= float(own.get("opacity", 1))
        if tag in ("svg", "g"):
            for c in e:
                walk(c, m, had, clear)
            return
        if tag == "line":
            tag, own = "path", {"d": f"M{own.get('x1', 0)} {own.get('y1', 0)}L{own.get('x2', 0)} {own.get('y2', 0)}"}
        elif tag in ("polyline", "polygon"):
            tag, own = "path", {"d": f"M{own.get('points', '')}{'Z' if tag == 'polygon' else ''}"}
        path = lottie.to_path(lottie.outline_d(ET.Element(tag, own)), m, had.get("fill-rule"))
        for paint in ("fill", "stroke"):
            colour, seen = had.get(paint, "#000000" if paint == "fill" else "none"), clear * float(had.get(f"{paint}-opacity", 1))
            if colour == "none" or not seen or (paint == "stroke" and not float(had.get("stroke-width", 1))):
                continue
            put = {paint: NAMED.get(colour, colour)} | ({f"{paint}-opacity": f"{seen:g}"} if seen < 1 else {})
            if paint == "stroke":
                put |= {"stroke-width": f"{float(had.get('stroke-width', 1)) * math.sqrt(abs(m[0] * m[3] - m[1] * m[2])):.4g}", "fill": "none",
                        **{k: had[k] for k in ("stroke-linecap", "stroke-linejoin") if k in had}}
            out.append((lottie.simple(path) if paint == "fill" and had.get("fill-rule") == "evenodd" else path, put))
    walk(ET.fromstring(svg), lottie.IDENTITY, {}, 1)
    return out


def _apart(shapes):
    """{"L": [...], "R": [...]}: each shape's outlines by the foot they are on (one path may hold both feet)."""
    feet = {"L": [], "R": []}
    for path, put in shapes:
        sides = {"L": pathops.Path(), "R": pathops.Path()}
        for one in path.contours:
            left, _, right, _ = one.bounds
            if left < MIDDLE - TOUCH and right > MIDDLE + TOUCH:
                raise ValueError("두 발이 붙어 있습니다. 정면에서 본 모양으로, 왼발과 오른발을 떨어뜨려 그려 주세요")
            one.draw(sides["L" if left + right < 2 * MIDDLE else "R"].getPen())
        for sd, p in sides.items():
            if list(p):
                feet[sd].append((p, put))
    return feet


def _markup(shapes):
    return "".join(f'<path d="{parts_v2_legs.d_of(p)}" ' + " ".join(f'{k}="{v}"' for k, v in put.items()) + "/>\n" for p, put in shapes)


def _bands(shapes, top):
    """A long sock's colours from its top down to SHIN: [(y, "#RRGGBB"), ...]. ValueError when a height has more than one."""
    png = resvg_py.svg_to_bytes(svg_string=f'<svg xmlns="http://www.w3.org/2000/svg" width="{200 * SCALE}" height="{280 * SCALE}" viewBox="0 0 200 280">{_markup(shapes)}</svg>')
    im = np.asarray(Image.open(io.BytesIO(bytes(png))).convert("RGBA")).astype(int)
    out = []
    for y in range(math.ceil(top * SCALE) + 3, SHIN * SCALE):
        row = im[y][im[y][:, 3] > 250][:, :3]
        row = row[4:-4]  # (its soft edges)
        if not len(row):
            raise ValueError("양말의 목이 중간에 끊겨 있습니다")
        colour = np.median(row, axis=0)
        if (np.abs(row - colour).max(axis=1) > 24).mean() > 0.06:
            if out and len(row) and (np.abs(row - row[0]).max() < 200) and y - out[-1][2] < 3:
                continue  # (a band's soft edge)
            raise ValueError("무릎까지 오는 양말은 단색이나 가로줄 무늬만 쓸 수 있습니다. 다른 무늬는 개발자에게 맡겨 주세요")
        if not out or np.abs(colour - out[-1][1]).max() > 24:
            out.append([y / SCALE, colour, y])
        out[-1][2] = y
    out = [b for b in out if b[2] - b[0] * SCALE >= 3]  # (a soft edge read as a band)
    out[0][0] = top
    return [(round(y, 2), "#" + "".join(f"{round(c):02X}" for c in colour)) for y, colour, _ in out]


def _below(shapes):
    """The shapes from SHIN down, lines as what they cover."""
    box = pathops.Path()
    pen = box.getPen()
    pen.moveTo((0, SHIN)), pen.lineTo((200, SHIN)), pen.lineTo((200, 280)), pen.lineTo((0, 280)), pen.closePath()
    out = []
    for p, put in shapes:
        if "stroke" in put:
            p, put = lottie.stroked(p, float(put["stroke-width"])), {"fill": put["stroke"]} | ({"fill-opacity": put["stroke-opacity"]} if "stroke-opacity" in put else {})
        cut = pathops.op(p, box, pathops.PathOp.INTERSECTION)
        if list(cut):
            out.append((cut, put))
    return out


def feet(slot, svg):
    """The shoes_v2/ (slot "shoes") or socks_v2/ ("socks") drawing of an uploaded one."""
    drawn, out = _apart(_shapes(svg)), []
    if not all(drawn.values()):
        raise ValueError("왼발과 오른발이 모두 있어야 합니다")
    for sd, shapes in drawn.items():
        bounds = np.array([p.bounds for p, _ in shapes])
        left, top, right, sole = *bounds[:, :2].min(axis=0), *bounds[:, 2:].max(axis=0)
        middle = FOOT if sd == "L" else 2 * MIDDLE - FOOT
        if abs((left + right) / 2 - middle) > OFF or abs(sole - SOLE) > SOLE_OFF:
            raise ValueError(f"{'왼' if sd == 'L' else '오른'}발의 자리가 다릅니다. 발의 가운데는 x {middle:.0f}, 바닥은 y {SOLE:.0f} 근처여야 합니다 "
                             f"(지금 x {(left + right) / 2:.0f}, y {sole:.0f})")
        says = f'data-boot="{top:.2f}"'
        if slot == "socks":
            says = f'data-top="{top:.2f}"'
            if top < KNEE_SOCK:
                says = f'data-top="{SHIN}" data-up="{" ".join(f"{y:g} {c}" for y, c in _bands(shapes, top))}"'
                shapes = _below(shapes)
            if not any("fill" in put and put["fill"] != "none" for _, put in shapes):
                raise ValueError("양말에 색을 채운 면이 없습니다")
        out.append(f'<g id="{slot}_{sd}" {says}>\n{_markup(shapes)}</g>\n')
    return '<svg width="200" height="280" viewBox="0 0 200 280" fill="none" xmlns="http://www.w3.org/2000/svg">\n' + "".join(out) + "</svg>\n"
