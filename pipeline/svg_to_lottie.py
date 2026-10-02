"""Convert the simple Figma part SVGs (path + fill/stroke/opacity only) into
Lottie shape groups.

Every path becomes one Lottie group: its subpaths ("sh"), then fill/stroke,
then the group transform. SVG paints later paths on top; Lottie paints the
first group on top, so groups are emitted in reverse document order.
"""
import xml.etree.ElementTree as ET

import numpy as np
from svgpathtools import CubicBezier, Line, QuadraticBezier, parse_path

SVG_NS = "{http://www.w3.org/2000/svg}"


def static(value):
    return {"a": 0, "k": value}


def hex_to_rgba(color):
    color = color.lstrip("#")
    if color == "black":
        return [0, 0, 0, 1]
    if color == "white":
        return [1, 1, 1, 1]
    return [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)] + [1]


def named_or_hex(color):
    return hex_to_rgba(color if color.startswith("#") else color.lower())


def segment_to_cubic(seg):
    """Return (p0, c1, c2, p1) as complex numbers."""
    if isinstance(seg, CubicBezier):
        return seg.start, seg.control1, seg.control2, seg.end
    if isinstance(seg, Line):
        return seg.start, seg.start, seg.end, seg.end
    if isinstance(seg, QuadraticBezier):
        c1 = seg.start + 2 / 3 * (seg.control - seg.start)
        c2 = seg.end + 2 / 3 * (seg.control - seg.end)
        return seg.start, c1, c2, seg.end
    raise ValueError(f"unsupported segment {type(seg).__name__}")


def subpath_to_bezier(subpath, closed):
    """Absolute cubic chain -> dict(points=[[v, in_abs, out_abs], ...], closed).

    Vertex k is the start of segment k; its out handle is that segment's c1 and
    its in handle is the previous segment's c2. For a closed path Lottie draws
    the last vertex -> first vertex segment itself, which is exactly the final
    segment (the closing line, if any), so nothing is dropped.
    """
    cubics = [segment_to_cubic(s) for s in subpath if abs(s.end - s.start) > 1e-9]
    points = []
    for k, (p0, c1, _, _) in enumerate(cubics):
        if k > 0 or closed:
            in_abs = cubics[k - 1][2]
        else:
            in_abs = p0
        points.append([p0, in_abs, c1])
    if not closed and cubics:
        _, _, c2, p1 = cubics[-1]
        points.append([p1, c2, p1])
    return {"points": points, "closed": closed}


def parse_d(d):
    """Split an SVG path d into bezier subpaths (absolute coords)."""
    path = parse_path(d)
    out = []
    for sub in path.continuous_subpaths():
        closed = abs(sub.start - sub.end) < 1e-6
        out.append(subpath_to_bezier(sub, closed))
    return out


def bezier_points(bez):
    """Subpath -> array (N, 3, 2): per vertex [vertex, in handle, out handle], absolute."""
    return np.array([[[p.real, p.imag] for p in triple] for triple in bez["points"]], float)


def split_cubic(p0, p1, p2, p3, t):
    """de Casteljau split -> (left control points, right control points)."""
    a, b, c = p0 + (p1 - p0) * t, p1 + (p2 - p1) * t, p2 + (p3 - p2) * t
    d, e = a + (b - a) * t, b + (c - b) * t
    f = d + (e - d) * t
    return (p0, a, d, f), (f, e, c, p3)


def split_n(curve, n):
    """Split a cubic into n pieces of equal parameter length."""
    pieces, rest = [], curve
    for i in range(n - 1):
        left, rest = split_cubic(*rest, 1 / (n - i))
        pieces.append(left)
    pieces.append(rest)
    return pieces


def split_at(curve, ts):
    """Split a cubic at sorted parameters ts (0 < t < 1)."""
    pieces, rest, done = [], curve, 0.0
    for t in ts:
        left, rest = split_cubic(*rest, (t - done) / (1 - done))
        pieces.append(left)
        done = t
    pieces.append(rest)
    return pieces


def cubic_at(curve, t):
    p0, p1, p2, p3 = curve
    t = np.asarray(t, float)[:, None]
    return (1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3


def subdivide(pts, closed, pieces_for):
    """Split segments as pieces_for(curve) says (shape unchanged): a piece count
    (equal parameter steps) or a sorted list of split parameters.

    Needed before skinning: a long straight edge has vertices only at its ends,
    so it cannot bend at a joint in between (e.g. an arm edge spanning the elbow).
    pts: (N, 3, 2) [vertex, in, out] absolute; curve = (p0, c1, c2, p3).
    """
    n = len(pts)
    seg_count = n if closed else n - 1
    out = [list(pts[0])]
    for k in range(seg_count):
        a, b = pts[k], pts[(k + 1) % n]
        curve = (a[0], a[2], b[1], b[0])
        split = pieces_for(curve)
        pieces = split_at(curve, split) if isinstance(split, list) else split_n(curve, max(1, int(split)))
        for piece in pieces[:-1]:
            out[-1][2] = piece[1]
            out.append([piece[3], piece[2], None])
        last = pieces[-1]
        out[-1][2] = last[1]
        if k + 1 < n:
            out.append([last[3], last[2], None])
        else:
            out[0][1] = last[2]  # closing segment ends at vertex 0
    if not closed:
        out[-1][2] = pts[-1][2]
    return np.array(out, float)


def points_to_lottie(pts, closed):
    v = pts[:, 0]
    # (+ 0.0: a zero is written 0.0, never -0.0. A value a hair under zero rounds to -0.0, and which side of zero it
    # falls on is the last bit of a sum: the same shape was written two ways)
    return {
        "c": closed,
        "v": (np.round(v, 2) + 0.0).tolist(),
        "i": (np.round(pts[:, 1] - v, 2) + 0.0).tolist(),
        "o": (np.round(pts[:, 2] - v, 2) + 0.0).tolist(),
    }


def points_to_d(pts, closed):
    """Absolute bezier points -> SVG d with a fixed command structure (M, C..., Z)."""
    def f(p):
        return f"{p[0]:.2f} {p[1]:.2f}"
    n = len(pts)
    parts = [f"M{f(pts[0, 0])}"]
    for k in range(1, n):
        parts.append(f"C{f(pts[k - 1, 2])} {f(pts[k, 1])} {f(pts[k, 0])}")
    if closed:
        parts.append(f"C{f(pts[n - 1, 2])} {f(pts[0, 1])} {f(pts[0, 0])}Z")
    return "".join(parts)


def bezier_to_lottie(bez, transform=None):
    """Bezier subpath -> Lottie shape value. transform maps an Nx2 array to Nx2."""
    pts = bezier_points(bez)
    if transform is not None:
        pts = transform(pts.reshape(-1, 2)).reshape(pts.shape)
    return points_to_lottie(pts, bez["closed"])


def load_svg_paths(svg_path):
    """Return list of paths in document order with their paint attributes."""
    root = ET.parse(svg_path).getroot()
    inherited_fill = root.get("fill", "black")
    paths = []
    for el in root.iter(f"{SVG_NS}path"):
        fill = el.get("fill", inherited_fill)
        paths.append({
            "d": el.get("d"),
            "attrs": {k: v for k, v in el.attrib.items() if k != "d"},
            "subpaths": parse_d(el.get("d")),
            "fill": None if fill == "none" else named_or_hex(fill),
            "fill_opacity": float(el.get("fill-opacity", 1)),
            "fill_rule": el.get("fill-rule", "nonzero"),
            "stroke": None if el.get("stroke") in (None, "none") else named_or_hex(el.get("stroke")),
            "stroke_opacity": float(el.get("stroke-opacity", 1)),
            "stroke_width": float(el.get("stroke-width", 1)),
            "opacity": float(el.get("opacity", 1)),
        })
    return paths


def group_transform(opacity=100):
    return {"ty": "tr", "p": static([0, 0]), "a": static([0, 0]), "s": static([100, 100]),
            "r": static(0), "o": static(opacity), "sk": static(0), "sa": static(0)}


LINECAP = {"butt": 1, "round": 2, "square": 3}   # SVG -> Lottie lc
LINEJOIN = {"miter": 1, "round": 2, "bevel": 3}  # SVG -> Lottie lj


def paint_items(p):
    """Stroke before fill: within a Lottie group the first style is drawn on top,
    and SVG paints the stroke over the fill."""
    items = []
    if p["stroke"] is not None:
        items.append({"ty": "st", "nm": "stroke", "c": static(p["stroke"]), "o": static(p["stroke_opacity"] * 100),
                      "w": static(p["stroke_width"]), "lc": LINECAP.get(p["attrs"].get("stroke-linecap"), 1),
                      "lj": LINEJOIN.get(p["attrs"].get("stroke-linejoin"), 1), "ml": 4})
    if p["fill"] is not None:
        items.append({"ty": "fl", "nm": "fill", "c": static(p["fill"]), "o": static(p["fill_opacity"] * 100),
                      "r": 2 if p["fill_rule"] == "evenodd" else 1})
    return items


def path_group(p, name, shape_values):
    """shape_values: list (per subpath) of Lottie path property dicts ({"a":0|1,"k":...})."""
    shapes = [{"ty": "sh", "nm": f"{name}_sub{k}", "ks": ks} for k, ks in enumerate(shape_values)]
    color = p["attrs"].get("data-color")  # catalog recolor id (svg_flatten): "...#c:<id>" lets a player recolor it
    return {"ty": "gr", "nm": f"{name}#c:{color}" if color else name,
            "it": shapes + paint_items(p) + [group_transform(p["opacity"] * 100)]}


def static_groups(paths, name):
    groups = []
    for idx, p in enumerate(paths):
        values = [static(bezier_to_lottie(b)) for b in p["subpaths"]]
        groups.append(path_group(p, f"{name}_path{idx}", values))
    return list(reversed(groups))
