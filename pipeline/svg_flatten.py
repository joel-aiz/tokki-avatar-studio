"""Flatten a catalog SVG into plain paths the rigging pipeline can read.

The pipeline (svg_to_lottie.load_svg_paths) understands only top-level-style
<path> elements with fill / stroke / opacity attributes and M/L/C/Q/Z data.
Catalog item SVGs also use <g> with transforms and inherited paint, <rect>,
<circle>, <ellipse>, arcs, style="" attributes, gradients, masks and filters.
flatten() resolves all of that into absolute paths:

  - transforms (matrix / translate / scale / rotate / skew) applied to the points
  - rect / circle / ellipse / line / polyline / polygon turned into paths
  - arcs and quadratics turned into cubics, so d uses only M, L, C, Z
  - paint inherited from groups; group opacity multiplied into each path
  - gradient fills replaced by their first stop color (reported)
  - masks and filters ignored (reported): the shapes are drawn unmasked

Each path keeps where its color can be changed from: `color_id` is the id
whose fill a palette recolor (tokki recolor-svg: set fill on the element with
that id) would reach — its own id, or the nearest ancestor id it inherits the
fill from. `ids` is the chain of ids from the root down to the path, used to
split one file into several parts (e.g. the face expression into eye, mouth, ...).
"""
import math
import re
import xml.etree.ElementTree as ET

import numpy as np
from svgpathtools import Arc, CubicBezier, Line, QuadraticBezier, parse_path

SVG_NS = "{http://www.w3.org/2000/svg}"
INHERITED = ("fill", "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity",
             "stroke-linecap", "stroke-linejoin")
SKIP = {"defs", "mask", "clipPath", "filter", "linearGradient", "radialGradient", "title", "desc",
        "metadata", "style", "symbol", "pattern"}
KAPPA = 0.5522847498


def local(tag):
    return tag.split("}", 1)[-1]


def parse_style(el):
    """Attributes with style="a:b; c:d" merged on top (style wins, as in CSS)."""
    attrs = dict(el.attrib)
    for decl in (attrs.pop("style", "") or "").split(";"):
        if ":" in decl:
            k, v = decl.split(":", 1)
            attrs[k.strip()] = v.strip()
    return attrs


def parse_transform(text):
    """SVG transform list -> 3x3 matrix."""
    m = np.eye(3)
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        v = [float(x) for x in re.split(r"[\s,]+", args.strip()) if x]
        if name == "matrix":
            t = np.array([[v[0], v[2], v[4]], [v[1], v[3], v[5]], [0, 0, 1]])
        elif name == "translate":
            t = np.array([[1, 0, v[0]], [0, 1, v[1] if len(v) > 1 else 0], [0, 0, 1]])
        elif name == "scale":
            sx, sy = v[0], v[1] if len(v) > 1 else v[0]
            t = np.diag([sx, sy, 1.0])
        elif name == "rotate":
            a = math.radians(v[0])
            r = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
            if len(v) == 3:
                cx, cy = v[1], v[2]
                r = np.array([[1, 0, cx], [0, 1, cy], [0, 0, 1]]) @ r @ np.array([[1, 0, -cx], [0, 1, -cy], [0, 0, 1]])
            t = r
        elif name == "skewX":
            t = np.array([[1, math.tan(math.radians(v[0])), 0], [0, 1, 0], [0, 0, 1]])
        elif name == "skewY":
            t = np.array([[1, 0, 0], [math.tan(math.radians(v[0])), 1, 0], [0, 0, 1]])
        else:
            continue
        m = m @ t
    return m


def num(attrs, key, default=0.0):
    value = attrs.get(key)
    if value is None:
        return default
    return float(re.sub(r"px$", "", str(value)))


def ellipse_d(cx, cy, rx, ry):
    kx, ky = KAPPA * rx, KAPPA * ry
    return (f"M{cx + rx} {cy}C{cx + rx} {cy + ky} {cx + kx} {cy + ry} {cx} {cy + ry}"
            f"C{cx - kx} {cy + ry} {cx - rx} {cy + ky} {cx - rx} {cy}"
            f"C{cx - rx} {cy - ky} {cx - kx} {cy - ry} {cx} {cy - ry}"
            f"C{cx + kx} {cy - ry} {cx + rx} {cy - ky} {cx + rx} {cy}Z")


def rect_d(x, y, w, h, rx, ry):
    if rx <= 0 and ry <= 0:
        return f"M{x} {y}L{x + w} {y}L{x + w} {y + h}L{x} {y + h}Z"
    rx, ry = min(rx or ry, w / 2), min(ry or rx, h / 2)
    kx, ky = KAPPA * rx, KAPPA * ry
    return (f"M{x + rx} {y}L{x + w - rx} {y}C{x + w - rx + kx} {y} {x + w} {y + ry - ky} {x + w} {y + ry}"
            f"L{x + w} {y + h - ry}C{x + w} {y + h - ry + ky} {x + w - rx + kx} {y + h} {x + w - rx} {y + h}"
            f"L{x + rx} {y + h}C{x + rx - kx} {y + h} {x} {y + h - ry + ky} {x} {y + h - ry}"
            f"L{x} {y + ry}C{x} {y + ry - ky} {x + rx - kx} {y} {x + rx} {y}Z")


def shape_d(tag, a):
    """Path data for a basic shape element, or None."""
    if tag == "path":
        return a.get("d")
    if tag == "rect":
        return rect_d(num(a, "x"), num(a, "y"), num(a, "width"), num(a, "height"), num(a, "rx", 0), num(a, "ry", 0))
    if tag == "circle":
        r = num(a, "r")
        return ellipse_d(num(a, "cx"), num(a, "cy"), r, r)
    if tag == "ellipse":
        return ellipse_d(num(a, "cx"), num(a, "cy"), num(a, "rx"), num(a, "ry"))
    if tag == "line":
        return f"M{num(a, 'x1')} {num(a, 'y1')}L{num(a, 'x2')} {num(a, 'y2')}"
    if tag in ("polyline", "polygon"):
        pts = [float(v) for v in re.split(r"[\s,]+", a.get("points", "").strip()) if v]
        pairs = list(zip(pts[::2], pts[1::2]))
        if not pairs:
            return None
        d = "M" + "L".join(f"{x} {y}" for x, y in pairs)
        return d + ("Z" if tag == "polygon" else "")
    return None


def cubics(seg):
    """A segment as a list of (p0, c1, c2, p1) complex tuples."""
    if isinstance(seg, CubicBezier):
        return [(seg.start, seg.control1, seg.control2, seg.end)]
    if isinstance(seg, Line):
        return [(seg.start, seg.start, seg.end, seg.end)]
    if isinstance(seg, QuadraticBezier):
        return [(seg.start, seg.start + 2 / 3 * (seg.control - seg.start),
                 seg.end + 2 / 3 * (seg.control - seg.end), seg.end)]
    if isinstance(seg, Arc):
        return [c for part in seg.as_cubic_curves() for c in cubics(part)]
    raise ValueError(f"unsupported segment {type(seg).__name__}")


def transform_d(d, m):
    """Path data with matrix m applied: absolute M / L / C / Z only."""
    apply = lambda z: complex(m[0, 0] * z.real + m[0, 1] * z.imag + m[0, 2],
                              m[1, 0] * z.real + m[1, 1] * z.imag + m[1, 2])
    fmt = lambda z: f"{z.real:.3f} {z.imag:.3f}"
    out = []
    for sub in parse_path(d).continuous_subpaths():
        segs = [c for s in sub if abs(s.end - s.start) > 1e-9 or isinstance(s, Arc) for c in cubics(s)]
        if not segs:
            continue
        out.append("M" + fmt(apply(segs[0][0])))
        for p0, c1, c2, p1 in segs:
            if c1 == p0 and c2 == p1:
                out.append("L" + fmt(apply(p1)))
            else:
                out.append("C" + " ".join(fmt(apply(z)) for z in (c1, c2, p1)))
        if abs(sub.start - sub.end) < 1e-6:
            out.append("Z")
    return "".join(out)


def gradient_colors(root):
    """Gradient id -> its first stop color (fallback for url(#...) fills)."""
    out = {}
    for el in root.iter():
        if local(el.tag) in ("linearGradient", "radialGradient") and el.get("id"):
            for stop in el.iter():
                if local(stop.tag) == "stop":
                    a = parse_style(stop)
                    if a.get("stop-color"):
                        out[el.get("id")] = a["stop-color"]
                        break
    return out


def flatten(svg_text, scale=1.0, frame=None):
    """-> (paths, width, height, notes). Each path: d, paint attrs, color_id, ids, element_id.

    frame (width, height): the box the drawing is shown in. A drawing of another size is fitted into it whole and
    centered, as a page or an app shows an SVG in a box (preserveAspectRatio xMidYMid meet); the size returned is
    then the frame's."""
    root = ET.fromstring(svg_text)
    width = num(root.attrib, "width", 0) or float(root.get("viewBox", "0 0 0 0").split()[2])
    height = num(root.attrib, "height", 0) or float(root.get("viewBox", "0 0 0 0").split()[3])
    base = np.diag([scale, scale, 1.0])
    out_width, out_height = width, height
    if frame and (width, height) != tuple(frame) and width > 0 and height > 0:
        fit = min(frame[0] / width, frame[1] / height)
        base = base @ np.array([[fit, 0, (frame[0] - width * fit) / 2], [0, fit, (frame[1] - height * fit) / 2],
                                [0, 0, 1]])
    if frame:
        out_width, out_height = frame
    vb = root.get("viewBox")
    if vb:
        vx, vy, vw, vh = [float(v) for v in re.split(r"[\s,]+", vb.strip())]
        base = base @ np.array([[width / vw, 0, -vx * width / vw], [0, height / vh, -vy * height / vh], [0, 0, 1]])
    grads = gradient_colors(root)
    notes, paths = set(), []

    def walk(el, m, paint, opacity, color_id, ids):
        tag = local(el.tag)
        if tag in SKIP:
            return
        a = parse_style(el)
        if "mask" in a:
            notes.add("mask")
        if "filter" in a:
            notes.add("filter")
        if "clip-path" in a:
            notes.add("clip-path")
        if a.get("display") == "none" or a.get("visibility") == "hidden":
            return
        m = m @ parse_transform(a.get("transform"))
        paint = dict(paint)
        for k in INHERITED:
            if k in a:
                paint[k] = a[k]
        opacity *= num(a, "opacity", 1.0)
        el_id = a.get("id")
        if el_id:  # a recolor sets fill on this element; children inheriting it follow
            color_id = el_id
            ids = ids + [el_id]
        elif "fill" in a:  # its own fill: an ancestor's recolor no longer reaches it
            color_id = None
        d = shape_d(tag, a)
        if d:
            fill = paint.get("fill", "black")
            if fill.startswith("url("):
                ref = re.search(r"#([^)'\"]+)", fill)
                fill = grads.get(ref.group(1), "black") if ref else "black"
                notes.add("gradient")
            if fill == "currentColor":
                fill = paint.get("color", "black")
            det = abs(np.linalg.det(m[:2, :2])) ** 0.5
            paths.append({
                "d": transform_d(d, m),
                "fill": fill,
                "fill-opacity": paint.get("fill-opacity", "1"),
                "fill-rule": paint.get("fill-rule", "nonzero"),
                "stroke": paint.get("stroke", "none"),
                "stroke-width": f"{num(paint, 'stroke-width', 1.0) * det:.3f}",
                "stroke-opacity": paint.get("stroke-opacity", "1"),
                "stroke-linecap": paint.get("stroke-linecap"),
                "stroke-linejoin": paint.get("stroke-linejoin"),
                "opacity": f"{opacity:.4f}",
                "color_id": color_id,
                "ids": ids,
                "element_id": el_id,
            })
        for child in el:
            walk(child, m, paint, opacity, color_id, ids)

    paint0 = {k: root.get(k) for k in INHERITED if root.get(k) is not None}
    for child in root:
        walk(child, base, paint0, 1.0, None, [])
    return [p for p in paths if p["d"]], out_width * scale, out_height * scale, sorted(notes)


def to_svg(paths, width, height):
    """Plain SVG with one <path> per flattened path (document order kept).
    data-color carries the recolor id (see flatten)."""
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" '
           f'viewBox="0 0 {width:g} {height:g}" fill="none">']
    for p in paths:
        attrs = [f'd="{p["d"]}"', f'fill="{p["fill"]}"']
        for k in ("fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity",
                  "stroke-linecap", "stroke-linejoin", "opacity"):
            v = p.get(k)
            if v is not None and not (k == "stroke" and v == "none") and \
                    not (k in ("fill-opacity", "stroke-opacity", "opacity") and float(v) == 1):
                if k in ("stroke-width", "stroke-opacity", "stroke-linecap", "stroke-linejoin") and \
                        p.get("stroke", "none") == "none":
                    continue
                attrs.append(f'{k}="{v}"')
        if p.get("color_id"):
            attrs.append(f'data-color="{p["color_id"]}"')
        out.append(f'<path {" ".join(attrs)}/>')
    out.append("</svg>")
    return "\n".join(out)
