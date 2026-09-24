"""Cut a part's filled paths at the borders of its arm / leg / torso regions (regions.py).

Each filled path becomes a torso piece and a piece per limb region it reaches, same paint,
in the path's place: the torso piece first, a hair (SEAM_OVERLAP) past the borders so no
hairline shows between the pieces, the limb pieces over it. Paths drawn with a stroke are
not cut (a stroke cannot be clipped as a fill): their vertices take their region's label.
Every path is marked with its region (attribute data-region: Skin.context_for reads it). A
stroke is not cut: it follows a limb only if all its vertices lie in a piece cut out for that
limb (a cuff line on a sleeve), else the torso (an edge line running down the body).
"""
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pathops
from svgpathtools import parse_path

import regions

SVG_NS = "http://www.w3.org/2000/svg"
SEAM_OVERLAP = 1.0  # px the torso piece reaches under a limb piece
ARM_COVER = 0.5     # share of an arm piece that must lie over the body's own arm: else it is a
                    # sliver of a loose body poking into the gap by the arm, and stays with the torso
ARM_MIN_WIDTH = 0.35  # arm radii an arm piece is wide on average (area / its longer side): thinner is a
                      # sliver of the body's edge along the arm, not a sleeve
ET.register_namespace("", SVG_NS)


def _polygon(points):
    p = pathops.Path()
    pts = np.asarray(points, float)
    p.moveTo(*pts[0])
    for x, y in pts[1:]:
        p.lineTo(x, y)
    p.close()
    return p


def _to_pathops(d, fill_rule, offset):
    ox, oy = offset
    p = pathops.Path()
    for sub in parse_path(d).continuous_subpaths():
        start = sub.start
        p.moveTo(start.real + ox, start.imag + oy)
        for seg in sub:
            name = type(seg).__name__
            if name == "Line":
                p.lineTo(seg.end.real + ox, seg.end.imag + oy)
            elif name == "CubicBezier":
                p.cubicTo(seg.control1.real + ox, seg.control1.imag + oy, seg.control2.real + ox,
                          seg.control2.imag + oy, seg.end.real + ox, seg.end.imag + oy)
            elif name == "QuadraticBezier":
                p.quadTo(seg.control.real + ox, seg.control.imag + oy, seg.end.real + ox, seg.end.imag + oy)
            else:  # an arc: its cubic approximation
                for c in seg.as_cubic_curves():
                    p.cubicTo(c.control1.real + ox, c.control1.imag + oy, c.control2.real + ox,
                              c.control2.imag + oy, c.end.real + ox, c.end.imag + oy)
        if abs(sub.start - sub.end) < 1e-6:
            p.close()
    p.fillType = pathops.FillType.EVEN_ODD if fill_rule == "evenodd" else pathops.FillType.WINDING
    return p


def _d(path, offset):
    ox, oy = offset
    out = []
    for verb, pts in path:
        pts = [(x - ox, y - oy) for x, y in pts]
        if verb == pathops.PathVerb.MOVE:
            out.append("M%.3f %.3f" % pts[0])
        elif verb == pathops.PathVerb.LINE:
            out.append("L%.3f %.3f" % pts[0])
        elif verb == pathops.PathVerb.CUBIC:
            out.append("C" + " ".join("%.3f %.3f" % p for p in pts))
        elif verb == pathops.PathVerb.QUAD:
            out.append("Q" + " ".join("%.3f %.3f" % p for p in pts))
        elif verb == pathops.PathVerb.CLOSE:
            out.append("Z")
        else:
            raise ValueError(f"unexpected verb {verb}")
    return "".join(out)


def _empty(path):
    b = path.bounds
    return b[2] - b[0] < 0.2 or b[3] - b[1] < 0.2


def limb_shapes(geo, arm_polys, legs, grow=0.0):
    """{label: pathops path} of the limb regions in canvas coordinates; grow moves their
    borders with the torso outward (negative: inward) by that many px."""
    out = {}
    for label, (side_poly, reach) in (arm_polys or {}).items():
        side = np.array(side_poly, float)
        outward = np.sign(side[0, 0]) or 1.0  # the far corner lies on the arm's side
        side[1:-1, 0] -= outward * grow  # the seam, toward the torso
        side[:2, 1] -= grow  # the top edge at the shoulder, up
        cap = np.array(reach, float)  # the reach, its border moved by grow (about its middle)
        center = cap.mean(axis=0)
        dist = np.linalg.norm(cap - center, axis=1, keepdims=True)
        cap = center + (cap - center) * np.maximum(dist + grow, 0.1) / np.maximum(dist, 1e-6)
        out[label] = pathops.op(_polygon(side), _polygon(cap), pathops.PathOp.INTERSECTION)
    if legs:
        arms = None
        for shape in out.values():
            arms = shape if arms is None else pathops.op(arms, shape, pathops.PathOp.UNION)
        for label, poly in regions.leg_polygons(geo).items():
            poly = np.array(poly, float)
            poly[:, 1] = np.where(poly[:, 1] <= geo["crotch_y"] + 1e-6, poly[:, 1] - grow, poly[:, 1])
            shape = _polygon(poly)
            out[label] = pathops.op(shape, arms, pathops.PathOp.DIFFERENCE) if arms is not None else shape
    return out


def fill_shape(part):
    """Union of the part's filled paths, in canvas coordinates."""
    tree = ET.parse(part["svg"] if Path(part["svg"]).is_absolute() else regions_root() / part["svg"])
    root = tree.getroot()
    out = pathops.Path()
    for el in root.iter(f"{{{SVG_NS}}}path"):
        if el.get("d") and el.get("fill", root.get("fill", "black")) != "none":
            out = pathops.op(out, _to_pathops(el.get("d"), el.get("fill-rule"), (part["x"], part["y"])),
                             pathops.PathOp.UNION)
    return out


def arm_part(piece, body, radius):
    """The outlines of the piece cut out of the arm region that are a sleeve (filled shapes, their
    union), or None: each outline on its own must be wide enough (ARM_MIN_WIDTH) and lie mostly
    over the body's arm (ARM_COVER); a thin or off-arm one is a sliver of the body's edge."""
    kept = None
    for contour in piece.contours:
        shape = pathops.Path()
        shape.addPath(contour)
        shape.fillType = pathops.FillType.WINDING
        area = abs(shape.area)
        if area < 0.5:
            continue
        x0, y0, x1, y1 = shape.bounds
        thin = area / max(x1 - x0, y1 - y0) < ARM_MIN_WIDTH * radius
        off_arm = body is not None and \
            abs(pathops.op(shape, body, pathops.PathOp.INTERSECTION).area) < ARM_COVER * area
        if not (thin or off_arm):
            kept = shape if kept is None else pathops.op(kept, shape, pathops.PathOp.UNION)
    return kept


def split_svg(part, geo, arm_polys, legs, out_path, body=None):
    """Write the part's SVG cut into region pieces to out_path; returns the number of paths cut.
    body: the body's filled shape (fill_shape): an arm piece must lie mostly over the body's arm."""
    exact = limb_shapes(geo, arm_polys, legs)
    under = limb_shapes(geo, arm_polys, legs, grow=-SEAM_OVERLAP)  # the torso piece reaches past these
    tree = ET.parse(part["svg"] if Path(part["svg"]).is_absolute() else regions_root() / part["svg"])
    root = tree.getroot()
    cut = 0
    strokes, cut_limbs = [], {}  # strokes are placed once every fill's limb pieces are known
    for parent in list(root.iter()):
        for i, el in reversed(list(enumerate(list(parent)))):
            if el.tag != f"{{{SVG_NS}}}path" or not el.get("d"):
                continue
            fill = el.get("fill", root.get("fill", "black"))
            stroke = el.get("stroke")
            if fill == "none" or (stroke not in (None, "none")):  # a stroke stays whole
                strokes.append(el)
                continue
            shape = _to_pathops(el.get("d"), el.get("fill-rule"), (part["x"], part["y"]))
            limbs = {label: pathops.op(shape, region, pathops.PathOp.INTERSECTION) for label, region in exact.items()}
            keep = {label: under[label] for label in limbs}  # where the torso piece gives way
            for label, side in ((regions.ARM_L, "L"), (regions.ARM_R, "R")):
                if label in limbs:  # slivers of a loose body along the arm stay with the torso
                    sleeve = arm_part(limbs[label], body, geo["arms"][side]["radius"])
                    if sleeve is None:
                        del limbs[label], keep[label]
                    else:
                        limbs[label] = pathops.op(limbs[label], sleeve, pathops.PathOp.INTERSECTION)
                        keep[label] = pathops.op(under[label], sleeve, pathops.PathOp.INTERSECTION)
            torso = shape
            for label in limbs:
                torso = pathops.op(torso, keep[label], pathops.PathOp.DIFFERENCE)
            pieces = [(regions.TORSO, torso)] + list(limbs.items())
            for label, piece in limbs.items():
                cut_limbs[label] = piece if label not in cut_limbs else \
                    pathops.op(cut_limbs[label], piece, pathops.PathOp.UNION)
            pieces = [(label, p) for label, p in pieces if not _empty(p)]
            whole = [label for label, p in pieces if _empty(pathops.op(shape, p, pathops.PathOp.XOR))]
            if whole:  # all in one region: left as drawn
                el.set("data-region", str(whole[0]))
                continue
            parent.remove(el)
            for k, (label, piece) in enumerate(pieces):
                new = ET.Element(el.tag, {a: v for a, v in el.attrib.items() if a not in ("d", "fill-rule")})
                new.set("d", _d(piece, (part["x"], part["y"])))
                if piece.fillType == pathops.FillType.EVEN_ODD:
                    new.set("fill-rule", "evenodd")
                new.set("data-region", str(label))
                parent.insert(i + k, new)
            cut += 1
    for el in strokes:
        pts = [(p.real + part["x"], p.imag + part["y"]) for seg in parse_path(el.get("d")) for p in (seg.start, seg.end)]
        inside = [label for label, piece in cut_limbs.items() if all(piece.contains(p) for p in pts)]
        el.set("data-region", str(inside[0] if inside else regions.TORSO))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_path, xml_declaration=False)
    return cut


def regions_root():
    return Path(__file__).resolve().parent.parent


def piece_region(label_map):
    """path_context: the region most of a path's vertices lie in (a cut piece lies in one)."""
    def ctx(vertices):
        labels = regions.label_points(label_map, vertices)
        values, counts = np.unique(labels, return_counts=True)
        return {"region": int(values[np.argmax(counts)])}
    return ctx
