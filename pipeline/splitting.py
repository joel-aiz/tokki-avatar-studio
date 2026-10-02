"""Cut a part's filled paths at the borders of its arm / leg / torso regions (regions.py).

Each filled path becomes a torso piece and a piece per limb region it reaches, same paint,
in the path's place: the torso piece first, a hair (SEAM_OVERLAP) past the borders so no
hairline shows between the pieces, the limb pieces over it. Paths drawn with a stroke are
not cut (a stroke cannot be clipped as a fill): their vertices take their region's label.
Every path is marked with its region (attribute data-region: Skin.context_for reads it); what
the cut made is marked data-cut ("piece", or "line" for a drawn line kept whole). A
A filled outline thin as a drawn line (LINE_WIDTH: a fold or seam line along the sleeve) is not
cut lengthwise either: it goes whole with the region most of it lies in, or a strip of it would be
left behind as the limb moves. A
stroke is not cut: it follows a limb whole if all its vertices lie in a piece cut out for that
limb (a cuff line on a sleeve), the torso whole if none do, else each of its vertices follows
its own region (data-region "vertex": piping running from the collar down a sleeve bends).
"""
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pathops
from svgpathtools import parse_path

import regions

SVG_NS = "http://www.w3.org/2000/svg"
SEAM_OVERLAP = 1.0  # px the torso piece reaches under a limb piece
LINE_WIDTH = 2.5    # px an outline is wide on average (area / its longer side) at most to be a drawn line
# the line drawn between the legs goes whole with the screen-right leg: the leg drawn over the other where they
# overlap (joint_rules.ORDER), so the line is its edge. Each vertex going with its own side's leg, the line opened into
# a gray wedge filling the gap as the hips turned and the legs parted
DIVIDER_LEG = regions.LEG_R
SLIVER_WIDTH = 0.35  # arm radii: a limb piece of a path crossing the seam thinner than this on average is
                     # the body's edge poking past the seam (a sleeve is drawn over it), and stays with the torso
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


def _majority(shape_pts, exact):
    """The limb region most of these points lie in, else the torso."""
    counts = {label: sum(region.contains(p) for p in shape_pts) for label, region in exact.items()}
    best = max(counts, key=counts.get, default=None)
    return best if best is not None and counts[best] > len(shape_pts) / 2 else regions.TORSO


def _lines(shape):
    """(the shape without its line-thin outlines, [those outlines]): outlines lying inside another
    outline of the path (holes) stay."""
    kept, lines = [], []
    contours = []
    for contour in shape.contours:
        c = pathops.Path()
        c.addPath(contour)
        c.fillType = pathops.FillType.WINDING
        contours.append(c)
    for k, c in enumerate(contours):
        x0, y0, x1, y1 = c.bounds
        thin = abs(c.area) / max(x1 - x0, y1 - y0, 1e-6) < LINE_WIDTH
        start = next(iter(c))[1][0] if list(c) else None
        hole = start is not None and any(o.contains(start) for j, o in enumerate(contours) if j != k)
        (lines if thin and not hole else kept).append(contours[k] if thin and not hole else k)
    body = pathops.Path()
    for contour in (list(shape.contours)[k] for k in kept):
        body.addPath(contour)
    body.fillType = shape.fillType
    return body, lines


def line_mask(parts, shape):
    """Canvas mask of the parts' drawn lines (the line-thin outlines of their filled paths, _lines):
    where a sleeve's outline runs between sleeve and body, its line is the seam (regions.own_gaps)."""
    import cv2
    H, W = shape
    out = np.zeros((H, W), np.uint8)
    for part in parts:
        tree = ET.parse(part["svg"] if Path(part["svg"]).is_absolute() else regions_root() / part["svg"])
        root = tree.getroot()
        for el in root.iter(f"{{{SVG_NS}}}path"):
            if not el.get("d") or el.get("fill", root.get("fill", "black")) == "none" or \
                    el.get("stroke") not in (None, "none"):
                continue
            try:
                _, lines = _lines(_to_pathops(el.get("d"), el.get("fill-rule"), (part["x"], part["y"])))
            except pathops.PathOpsError:
                continue
            for line in lines:
                pts = np.array([pt for _, pts in line for pt in pts], float)
                if len(pts) >= 3:
                    cv2.fillPoly(out, [np.round(pts).astype(np.int32)], 1)
    return out.astype(bool)


def _outlines(path):
    """The path's outlines, each as a filled shape of its own."""
    out = []
    for contour in path.contours:
        c = pathops.Path()
        c.addPath(contour)
        c.fillType = pathops.FillType.WINDING
        out.append(c)
    return out


BAND_IN_ARM = 0.8  # share of a thin outline of a path lying in an arm that makes it the sleeve's band (_cut)


def _sleeve_bands(shape, exact, radii):
    """([(arm, piece)], the rest of the shape): the path's thin outlines lying mostly in an arm (BAND_IN_ARM) go
    with it whole: a short sleeve's hem band drawn in one path with the collar, thinner than a sliver, went to the
    torso and stuck out as the arm swung in. (A sliver cut off a torso panel lies mostly on the torso.)"""
    taken, rest = [], shape
    for o in _outlines(shape):
        x0, y0, x1, y1 = o.bounds
        width = abs(o.area) / max(x1 - x0, y1 - y0, 1e-6)
        for label, radius in radii.items():
            if label in exact and width < SLIVER_WIDTH * radius and abs(o.area) > 0 and \
                    abs(pathops.op(o, exact[label], pathops.PathOp.INTERSECTION).area) >= BAND_IN_ARM * abs(o.area):
                piece = pathops.op(rest, o, pathops.PathOp.INTERSECTION)
                if not _empty(piece):
                    taken.append((label, piece))
                    rest = pathops.op(rest, o, pathops.PathOp.DIFFERENCE)
                break
    return taken, rest


def _cut(shape, exact, under, radii=None, wide=None, plain=None):
    """(_cut_rest's pieces then the sleeve's bands (_sleeve_bands), how many bands)."""
    bands = []
    if radii:
        bands, shape = _sleeve_bands(shape, exact, radii)
        if _empty(shape):
            return bands, len(bands)
    return _cut_rest(shape, exact, under, radii, wide, plain) + bands, len(bands)


def _cut_rest(shape, exact, under, radii=None, wide=None, plain=None):
    """[(region, piece)] of a filled shape: the torso piece first; [(region, shape)] if it lies
    in one region. radii: {arm label: radius}; a path crossing into an arm keeps there only its
    outlines wider than a sliver (SLIVER_WIDTH), and a sliver cut off the torso piece on its own
    lying along an arm (wide: the arms reaching a little past the seam) goes with that arm."""
    limbs = {label: pathops.op(shape, region, pathops.PathOp.INTERSECTION) for label, region in exact.items()}
    whole = [label for label, p in limbs.items() if _empty(pathops.op(shape, p, pathops.PathOp.XOR))]
    if whole:
        return [(whole[0], shape)]
    for label, radius in (radii or {}).items():
        if label not in limbs or _empty(limbs[label]):
            continue
        kept = None
        for c in _outlines(limbs[label]):
            x0, y0, x1, y1 = c.bounds
            if abs(c.area) / max(x1 - x0, y1 - y0, 1e-6) >= SLIVER_WIDTH * radius:
                kept = c if kept is None else pathops.op(kept, c, pathops.PathOp.UNION)
        if kept is None:
            del limbs[label]
        else:
            limbs[label] = pathops.op(limbs[label], kept, pathops.PathOp.INTERSECTION)
            under = {**under, label: pathops.op(under[label], kept, pathops.PathOp.INTERSECTION)}
    torso = shape
    for label in limbs:
        torso = pathops.op(torso, under[label], pathops.PathOp.DIFFERENCE)
    if plain is not None:  # what the torso keeps round the shoulder (shoulder_kept), but for line-thin bits of it:
        bare = shape       # the ring of a patch on the sleeve left an arc of itself on the body
        for label in limbs:
            bare = pathops.op(bare, plain[label], pathops.PathOp.DIFFERENCE)
        for c in _outlines(pathops.op(torso, bare, pathops.PathOp.DIFFERENCE)):
            x0, y0, x1, y1 = c.bounds
            if abs(c.area) / max(x1 - x0, y1 - y0, 1e-6) < LINE_WIDTH:
                torso = pathops.op(torso, c, pathops.PathOp.DIFFERENCE)
    if radii and wide:  # slivers of the torso piece cut off along an arm (a sleeve's inner edge)
        outlines = _outlines(torso)
        biggest = max(range(len(outlines)), key=lambda k: abs(outlines[k].area), default=None)
        keep = []
        for k, c in enumerate(outlines):
            x0, y0, x1, y1 = c.bounds
            thin = abs(c.area) / max(x1 - x0, y1 - y0, 1e-6) < SLIVER_WIDTH * min(radii.values())
            arm = [label for label in radii if label in wide and
                   abs(pathops.op(c, wide[label], pathops.PathOp.INTERSECTION).area) > 0.5 * abs(c.area)]
            if k != biggest and thin and arm and arm[0] in limbs:
                limbs[arm[0]] = pathops.op(limbs[arm[0]], c, pathops.PathOp.UNION)
            else:
                keep.append(k)
        if len(keep) < len(outlines):
            rebuilt = pathops.Path()
            for k in keep:
                rebuilt.addPath(list(torso.contours)[k])
            rebuilt.fillType = torso.fillType
            torso = rebuilt
    if radii:
        torso, limbs = _threads(torso, limbs, wide, radii)
    pieces = [(label, p) for label, p in [(regions.TORSO, torso)] + list(limbs.items()) if not _empty(p)]
    whole = [label for label, p in pieces if label != regions.TORSO and
             _empty(pathops.op(shape, p, pathops.PathOp.XOR))] or \
        [label for label, p in pieces if _empty(pathops.op(shape, p, pathops.PathOp.XOR))]
    return [(whole[0], shape)] if whole else pieces


THREAD_WIDTH = 2.5   # px: a spit of a piece thinner than this along the seam is a thread (_threads)
THREAD_LENGTH = 4.0  # px it is long at least, and
THREAD_AREA = 1.5    # px2 its area (the crumbs rounding leaves at corners are not threads)
THREAD_ALONG = 0.8   # share of a thread lying by the other side's piece that makes it that side's edge


def _spits(piece, width):
    """[the piece's spits, each a shape]: what an opening of it (by the width) takes off its ends, long enough to be a
    thread."""
    r = width / 2
    rim = pathops.Path()
    piece.draw(rim.getPen())
    rim.stroke(2 * r, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    rim.convertConicsToQuads()
    core = pathops.op(piece, rim, pathops.PathOp.DIFFERENCE)
    if _empty(core):
        return []
    out, parts = [], len(_outlines(piece))
    for c in _outlines(pathops.op(piece, _grown(core, r), pathops.PathOp.DIFFERENCE)):
        x0, y0, x1, y1 = c.bounds
        # joined to the piece at one end: a waist between two wide parts of it is no thread (taking it cut a puff
        # sleeve's piece in two: setup011)
        if max(x1 - x0, y1 - y0) >= THREAD_LENGTH and abs(c.area) >= THREAD_AREA and \
                len(_outlines(pathops.op(piece, c, pathops.PathOp.DIFFERENCE))) <= parts:
            out.append(c)
    return out


def _threads(torso, limbs, wide, radii):
    """(the torso piece, the limbs) with the threads along an arm's seam given to the side they belong to. A thread
    is a thin spit of a piece (_spits) joined to it at one end, so not a sliver cut off on its own (_cut_rest).
    - An arm piece's (thin as a sliver, SLIVER_WIDTH), lying along the torso piece (THREAD_ALONG): the body's edge
      poking past the seam, back to the torso. A robe's side edge by the forearm, joined to its cape sleeve at the
      elbow, rode the arm as a line under the sleeve (setup018).
    - The torso piece's, within the arm's reach (wide): the sleeve's inner edge, to the arm. Below the armpit a sleeve
      hangs beside the body a notch of 0 to 2 px apart, and the seam runs a hair inside the sleeve's edge there: that
      edge and the overlap under the arm (SEAM_OVERLAP) stayed as a thread down the body's side once the arm lifted
      (setup033's coat). Where sleeve and body touch, the overlap is no spit and stays."""
    arms = [label for label in limbs if label in ARMS and label in (wide or {})]
    if not arms:
        return torso, limbs
    try:
        out, given = torso, dict(limbs)
        for label in arms:
            sliver = SLIVER_WIDTH * radii[label]
            near = _grown(torso, sliver)
            for c in _spits(limbs[label], sliver):
                if abs(pathops.op(c, near, pathops.PathOp.INTERSECTION).area) >= THREAD_ALONG * abs(c.area):
                    out = pathops.op(out, c, pathops.PathOp.UNION)
                    given[label] = pathops.op(given[label], c, pathops.PathOp.DIFFERENCE)
        # only to a sleeve the path itself draws there, the thread lying along it: a belly patch poking a hair past
        # the seam has no sleeve, and its edge given to the arm cut it and took the web off that side (setup037)
        sleeves = {label: _grown(limbs[label], SEAM_OVERLAP) for label in arms
                   if any(not _thin(o, SLIVER_WIDTH * radii[label]) for o in _outlines(limbs[label]))}
        for c in _spits(out, THREAD_WIDTH):
            for label in sleeves:
                mine = pathops.op(c, wide[label], pathops.PathOp.INTERSECTION)
                x0, y0, x1, y1 = mine.bounds
                if max(x1 - x0, y1 - y0) >= THREAD_LENGTH and abs(mine.area) >= THREAD_AREA and \
                        abs(pathops.op(mine, sleeves[label], pathops.PathOp.INTERSECTION).area) >= THREAD_ALONG * abs(mine.area):
                    out = pathops.op(out, mine, pathops.PathOp.DIFFERENCE)
                    given[label] = pathops.op(given[label], mine, pathops.PathOp.UNION)
        return out, {label: p for label, p in given.items() if not _empty(p)}
    except pathops.PathOpsError:  # left as cut
        return torso, limbs


def _is_leg_divider(line, geo):
    """Is this drawn line the one between the legs (thin, upright, on the leg split, below the crotch)?"""
    x0, y0, x1, y1 = line.bounds
    return x1 - x0 <= 4 and abs((x0 + x1) / 2 - geo["leg_split_x"]) <= 3 and y1 > geo["crotch_y"] + 10


def _across_the_legs(line, exact, geo):
    """[(leg, part)] of a line drawn across both legs below the crotch (a sole's line under both
    shoes), cut across its width at the leg split, so each leg takes its own half; [] for any other."""
    x0, y0, x1, y1 = line.bounds
    split = geo["leg_split_x"]
    if not (y0 > geo["crotch_y"] and x0 < split - 3 < split + 3 < x1 and x1 - x0 > y1 - y0):
        return []
    out = [(label, pathops.op(line, exact[label], pathops.PathOp.INTERSECTION))
           for label in (regions.LEG_L, regions.LEG_R) if label in exact]
    return [(label, piece) for label, piece in out if list(piece)]


def _line_region(line, exact):
    """The region most of a thin outline's area lies in (exact: the arms reaching a line's width
    past the seam, so a sleeve's outline drawn along the seam goes with the sleeve)."""
    total = abs(line.area)
    shares = {label: abs(pathops.op(line, region, pathops.PathOp.INTERSECTION).area) for label, region in exact.items()}
    shares[regions.TORSO] = total - sum(shares.values())
    return max(shares, key=shares.get)


def leg_dividers(parts, geo):
    """[((part z, path index), top y, bottom y)] of the lines drawn between the legs (thin, upright,
    on the leg split, reaching below the crotch) in the parts, in drawing order."""
    out = []
    x, crotch = geo["leg_split_x"], geo["crotch_y"]
    for part in parts:
        tree = ET.parse(part["svg"] if Path(part["svg"]).is_absolute() else regions_root() / part["svg"])
        for k, el in enumerate(tree.getroot().iter(f"{{{SVG_NS}}}path")):
            if not el.get("d"):
                continue
            for sub in parse_path(el.get("d")).continuous_subpaths():
                xs = [p.real + part["x"] for seg in sub for p in (seg.start, seg.end)]
                ys = [p.imag + part["y"] for seg in sub for p in (seg.start, seg.end)]
                if max(xs) - min(xs) <= 4 and abs((max(xs) + min(xs)) / 2 - x) <= 3 and max(ys) > crotch + 10:
                    out.append(((part["z"], k), min(ys), max(ys)))
    return out


def across_legs(shape, geo, order, dividers):
    """Does a filled shape run across both legs below the crotch (a skirt, a coat's hem) rather than
    down each leg (trousers)? It covers the leg split in most of its rows there, and no line between
    the legs is drawn over it (a coat drawn over the trousers' line hides it)."""
    x, crotch = geo["leg_split_x"], geo["crotch_y"]
    x0, y0, x1, y1 = shape.bounds
    if x1 - x0 <= 4:
        return False  # the line between the legs itself
    ys = np.arange(max(y0, crotch + 2), y1, 1.0)
    if len(ys) < 3:
        return False
    covered = [shape.contains((x, y)) for y in ys]
    if np.mean(covered) < 0.5:
        return False  # drawn with the legs apart
    rows = ys[np.asarray(covered)]
    for key, top, bottom in dividers:
        if key > order and np.mean((rows >= top) & (rows <= bottom)) >= 0.5:
            return False  # a line between the legs drawn over it: trousers
    return True


SHOULDER_KEPT = 1.0  # arm radii around the screen-right shoulder joint the torso piece keeps under the arm


def shoulder_kept(under, geo):
    """`under` with the screen-right arm's root at the shoulder left to the torso piece (a disk SHOULDER_KEPT arm
    radii round the joint): hidden under the arm at rest, it fills the shoulder when the arm swings in across the
    body (motions.think), where the back hair once showed through a gap at the shoulder's outside."""
    arm = (geo.get("arms") or {}).get("R")
    if regions.ARM_R not in under or not arm:
        return under
    (cx, cy), r = arm["shoulder"], SHOULDER_KEPT * arm["radius"]
    disk = _polygon([(cx + r * np.cos(a), cy + r * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 32, endpoint=False)])
    return {**under, regions.ARM_R: pathops.op(under[regions.ARM_R], disk, pathops.PathOp.DIFFERENCE)}


def _gloved(body, exact, gloves):
    """(pieces going whole with an arm [(label, piece)], the rest of the shape) for regions.glove_zones: an outline
    lying mostly in an arm's glove zone goes with that arm whole."""
    taken, rest = [], body
    for label, area in gloves.items():
        if label not in exact:
            continue
        pick = None
        for c in _outlines(rest):
            if abs(c.area) > 0 and abs(pathops.op(c, area, pathops.PathOp.INTERSECTION).area) > 0.5 * abs(c.area):
                pick = c if pick is None else pathops.op(pick, c, pathops.PathOp.UNION)
        if pick is None:
            continue
        piece = pathops.op(rest, pick, pathops.PathOp.INTERSECTION)  # (the shape's own holes kept)
        if not _empty(piece):
            taken.append((label, piece))
            rest = pathops.op(rest, pick, pathops.PathOp.DIFFERENCE)
    return taken, rest


UNDERLAY = 0.8  # share of a path's arm piece under sleeves drawn after it that makes it an underlay (_underlay)
UNDERLAY_TOUCH = 1.5  # px: an underlay's uncovered bit this near the torso piece goes back to it
UNDERLAY_BORDER = 8.0  # px: as wide on average as that bit may be (a border strip: a jacket's 5~6, a yoke's 17)
ARMS = (regions.ARM_L, regions.ARM_R)


def _thin(c, width):
    x0, y0, x1, y1 = c.bounds
    return abs(c.area) / max(x1 - x0, y1 - y0, 1e-6) < width


def _grown(shape, r):
    """The shape grown by r px all round."""
    band = pathops.Path()
    shape.draw(band.getPen())
    band.stroke(2 * r, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    band.convertConicsToQuads()
    return pathops.op(shape, band, pathops.PathOp.UNION)


def _underlay(pieces, line_pieces, over):
    """A base shape's arm piece lying mostly (UNDERLAY) under the pieces of the same limb drawn after it (a
    varsity jacket's pink body under its cream sleeves) goes with the arm only where they cover it; the rest of it,
    along the sleeve's edge, stays with the path's torso piece (a pink border rode along the cream sleeve)."""
    torso_k = next((k for k, (label, _) in enumerate(pieces) if label in (regions.TORSO, regions.SKIRT)), None)
    if torso_k is None:
        return pieces
    out, give = [], []
    for k, (label, piece) in enumerate(pieces):
        if k not in line_pieces and label in over and label in ARMS:
            try:
                piece, rest = _underlaid(piece, over[label], pieces[torso_k][1])
            except pathops.PathOpsError:  # left as cut
                rest = None
            if rest is not None:
                give.append(rest)
        out.append((label, piece))
    if give:
        label, torso = out[torso_k]
        for rest in give:
            torso = pathops.op(torso, rest, pathops.PathOp.UNION)
        out[torso_k] = (label, torso)
    return out


def _underlaid(piece, over, torso):
    """(the arm piece, its bit going back to the torso piece or None): see _underlay."""
    covered = pathops.op(piece, over, pathops.PathOp.INTERSECTION)
    if abs(covered.area) < UNDERLAY * abs(piece.area) or not abs(piece.area) > 0:
        return piece, None
    # only a thin border along the torso piece: the base showing between a sleeve and its cuff bands (the cuff's
    # stripes) is the sleeve's, and so is a two-tone top's yoke over the shoulder (it stuck out as the arm swung in)
    edge = [c for c in _outlines(pathops.op(piece, over, pathops.PathOp.DIFFERENCE)) if _thin(c, UNDERLAY_BORDER)
            and not _empty(pathops.op(_grown(c, UNDERLAY_TOUCH), torso, pathops.PathOp.INTERSECTION))]
    if not edge:
        return piece, None
    rest = edge[0]
    for c in edge[1:]:
        rest = pathops.op(rest, c, pathops.PathOp.UNION)
    return pathops.op(piece, rest, pathops.PathOp.DIFFERENCE), rest


def _without(regions_by_label, gloves):
    """The limb regions but the arms' glove zones (a path lying mostly on the torso is not cut there)."""
    return {label: pathops.op(r, gloves[label], pathops.PathOp.DIFFERENCE) if label in gloves else r
            for label, r in regions_by_label.items()}


def split_svg(part, geo, arm_polys, legs, out_path, dividers=(), skirts=True, gloves=None, webs=False, flare=True):
    """Write the part's SVG cut into region pieces to out_path; returns the number of paths cut.
    webs: add a web between each sleeve and the torso (_webs: an outfit's, not the body's).
    dividers: leg_dividers of the item's parts: a path running across the legs with none drawn over
    it (a skirt, a coat) is not cut at the legs (across_legs). skirts=False: the item has none (shoes,
    socks: one per leg, though a pair may touch at the leg split). gloves: regions.glove_zones (_gloved).
    flare=False: a skirt stays on the torso, not flaring with the legs (regions.HEAVY_POINTS)."""
    gloves = {label: _polygon(poly) for label, poly in (gloves or {}).items()}
    variants = {}
    for with_legs in ({legs, False}):
        exact_v = limb_shapes(geo, arm_polys, with_legs)
        # drawn lines: a sleeve is drawn over the body, so its outline along the seam is the sleeve's
        plain_v = limb_shapes(geo, arm_polys, with_legs, grow=-SEAM_OVERLAP)
        variants[with_legs] = (exact_v, shoulder_kept(plain_v, geo),
                               {**exact_v, **limb_shapes(geo, arm_polys, False, grow=LINE_WIDTH)}, plain_v)
    exact, under, wide, plain = variants[legs]  # the torso piece reaches past `under`
    tree = ET.parse(part["svg"] if Path(part["svg"]).is_absolute() else regions_root() / part["svg"])
    root = tree.getroot()
    cut = 0
    strokes, cut_limbs = [], {}  # strokes are placed once every fill's limb pieces are known
    over = {}  # {limb: opaque limb pieces of the paths drawn after the one being cut} (_underlay)
    web_arms, web_torso = {}, []  # the opaque arm pieces {label: [(piece, fill)]} and torso pieces (_webs)
    order = {id(el): (part["z"], k) for k, el in enumerate(root.iter(f"{{{SVG_NS}}}path"))}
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
            exact, under, wide, plain = variants[legs]
            skirt = False
            if legs and _is_leg_divider(shape, geo):  # the line between the legs, on its own: too thin to cut. It
                el.set("data-region", str(DIVIDER_LEG))  # is the edge of the leg drawn over the other (DIVIDER_LEG)
                continue
            try:
                body, lines = _lines(shape)
                # by its filled shape, not its lines: a shoe's sole line drawn in one path with the line
                # between the legs covers the leg split without running across the legs
                if skirts and list(body) and across_legs(body, geo, order[id(el)], dividers):
                    exact, under, wide, plain = variants[False]  # a skirt or a coat's hem: whole over the legs,
                    skirt = True                           # flaring with them (regions.SKIRT)
                # the line between the legs: each side's vertices go with their own leg (too thin to cut)
                split_lines = [line for line in lines if legs and _is_leg_divider(line, geo)]
                lines = [line for line in lines if not any(line is s for s in split_lines)]
                radii = {regions.ARM_L: geo["arms"]["L"]["radius"], regions.ARM_R: geo["arms"]["R"]["radius"]}
                gloved, line_gloved = [], {}
                if gloves:
                    for line in lines:  # a glove's drawn outline goes with it
                        taken, _ = _gloved(line, exact, gloves)
                        if taken:
                            line_gloved[id(line)] = taken[0][0]
                    if list(body):
                        gloved, body = _gloved(body, exact, gloves)
                    exact, under, wide, plain = (_without(exact, gloves), _without(under, gloves),
                                                 _without(wide, gloves), _without(plain, gloves))
                pieces, n_bands = _cut(body, exact, under, radii, wide, plain) if list(body) else ([], 0)
                band_pieces = set(range(len(pieces) - n_bands, len(pieces)))  # (a sleeve's bands: _sleeve_bands)
                pieces += gloved
                line_pieces = set()  # indexes of the pieces that are drawn lines
                grouped = {}  # drawn lines go whole, grouped by region
                for line in lines:
                    halves = _across_the_legs(line, exact, geo) if legs and not skirt else []
                    for label, half in halves or [(line_gloved.get(id(line)) or _line_region(line, wide), line)]:
                        grouped.setdefault(label, []).append(half)
                for line in split_lines:  # the line between the legs: the edge of the leg drawn over the other
                    pieces.append((DIVIDER_LEG, line))
                    line_pieces.add(len(pieces) - 1)
                for label, group in grouped.items():
                    merged = pathops.Path()
                    for line in group:
                        merged.addPath(line)
                    pieces.append((label, merged))
                    line_pieces.add(len(pieces) - 1)
            except pathops.PathOpsError:  # a path the cut cannot handle: whole, with most of its points
                pts = [(p.real + part["x"], p.imag + part["y"]) for seg in parse_path(el.get("d"))
                       for p in (seg.start, seg.end)]
                el.set("data-region", str(_majority(pts, exact)))
                continue
            if skirt and flare:
                pieces = [(regions.SKIRT if label == regions.TORSO else label, p) for label, p in pieces]
            pieces = _underlay(pieces, line_pieces, over)
            opaque = float(el.get("fill-opacity", 1)) == 1 and float(el.get("opacity", 1)) == 1
            for k, (label, piece) in enumerate(pieces):
                if opaque and k not in line_pieces:  # (for the webs: _webs)
                    if label in ARMS:
                        web_arms.setdefault(label, []).append((piece, fill))
                    elif label in (regions.TORSO, regions.SKIRT):
                        web_torso.append(piece)
                if label not in (regions.TORSO, regions.SKIRT, "vertex"):
                    cut_limbs.setdefault(label, []).append(piece)
                    if opaque and k not in line_pieces and label in ARMS:  # (from the last drawn path back)
                        over[label] = pathops.op(over[label], piece, pathops.PathOp.UNION) if label in over else piece
            if len(pieces) == 1 and not lines:  # all in one region: left as drawn
                el.set("data-region", str(pieces[0][0]))
                continue
            parent.remove(el)
            for k, (label, piece) in enumerate(pieces):
                new = ET.Element(el.tag, {a: v for a, v in el.attrib.items() if a not in ("d", "fill-rule")})
                new.set("d", _d(piece, (part["x"], part["y"])))
                if piece.fillType == pathops.FillType.EVEN_ODD:
                    new.set("fill-rule", "evenodd")
                new.set("data-region", str(label))
                new.set("data-cut", "line" if k in line_pieces else "band" if k in band_pieces else "piece")  # (checks)
                parent.insert(i + k, new)
            cut += 1
    for el in strokes:
        pts = [(p.real + part["x"], p.imag + part["y"]) for seg in parse_path(el.get("d")) for p in (seg.start, seg.end)]
        on = {label: [any(piece.contains(p) for piece in pieces) for p in pts] for label, pieces in cut_limbs.items()}
        whole = [label for label, flags in on.items() if all(flags)]
        crossing = any(any(flags) for flags in on.values())
        el.set("data-region", str(whole[0]) if whole else "vertex" if crossing else str(regions.TORSO))
    if webs and arm_polys:  # under all of the part: hidden at rest under its sleeve and its torso
        for d, fill, region in _webs(geo, web_arms, web_torso, variants[legs][0]):
            shifted = _d(_to_pathops(d, None, (0, 0)), (part["x"], part["y"]))
            root.insert(0, ET.Element(f"{{{SVG_NS}}}path", {"d": shifted, "fill": fill, "data-region": region, "data-cut": "web"}))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_path, xml_declaration=False)
    return cut


WEB_IN = 2.0    # px a web's arm side lies inside the sleeve's inner edge (it turns with the sleeve)
WEB_OUT = 3.0   # px its torso side lies past that edge, under the torso piece (it stays)
WEB_STEP = 4.0  # px between its points down the upper arm
WEB_BELOW = 10.0  # px under the armpit it goes down to (to the elbow it spread as a wing between the arm and the body)
LINING_PAST = 1.5  # px past the bare arm's inner edge a sleeve's lining reaches


def _webs(geo, arm_pieces, torso_pieces, region):
    """[(d, fill, data-region)]: for each arm an outfit draws, its lining (a strip riding the arm: below) and its
    web: a strip along the seam between its sleeve and its torso, from the shoulder down to a little under the
    armpit, as far as the two touch. Marked data-region "web", each of its points follows
    the region it lies in (the arm side the arm, the torso side the root), so it is hidden under the two at rest and
    spans the gap between them, in the sleeve's color, once the arm lifts: the sleeve turned away from the torso
    piece and the bare arm showed in the wedge (a robe's body lies over the arm: its sleeve is narrower than the arm).
    arm_pieces: {label: [(piece, fill)]} opaque, last drawn first; torso_pieces: [piece] opaque; region: {label: the
    arm's region}."""
    out = []
    torso = None
    for p in torso_pieces:
        torso = p if torso is None else pathops.op(torso, p, pathops.PathOp.UNION)
    if torso is None:
        return out
    for side, label in (("L", regions.ARM_L), ("R", regions.ARM_R)):
        pieces = arm_pieces.get(label)
        if not pieces or label not in region:
            continue
        arm = geo["arms"][side]
        sh, elbow = np.asarray(arm["shoulder"], float), np.asarray(arm["elbow"], float)
        other = np.asarray(geo["arms"]["R" if side == "L" else "L"]["shoulder"], float)
        u = (elbow - sh) / np.linalg.norm(elbow - sh)
        e = np.array([-u[1], u[0]])
        if (other - sh) @ e < 0:  # across the arm, toward the body
            e = -e
        sleeve = None
        for p, _ in pieces:
            sleeve = p if sleeve is None else pathops.op(sleeve, p, pathops.PathOp.UNION)
        inner, outer, fills = [], [], {}
        lin_in, lin_out, web_done = [], [], False
        length = np.linalg.norm(np.asarray(arm["hand"], float) - sh)
        d = 0.1 * length  # (above it the arm's points go back to the root)
        while d <= length - 6:
            at = lambda s: tuple(sh + u * d + e * s)
            def edge(shape):  # how far across, toward the body, the shape reaches (from the far side in: a line drawn
                s = 3 * arm["radius"]  # down the sleeve, a piece of its own, leaves a slit in it)
                while s > 0 and not shape.contains(at(s)):
                    s -= 0.5
                return s
            hidden = lambda a, b: all(sleeve.contains(at(s)) or torso.contains(at(s)) for s in np.arange(a, b + 0.01, 0.5))
            sl, rg = edge(sleeve), edge(region[label])
            fill = next((f for p, f in pieces if p.contains(at(sl - WEB_IN))), None)
            # the web, down to a little under the armpit: the sleeve's edge and the arm region's (a drawn line along
            # the seam goes whole to one side of it): its arm side inside both, its torso side past both (each point
            # follows the region it lies in). The two touch here: the torso piece just past the sleeve, and nothing
            # bare between them (a gap there would show the web at rest)
            a, b = min(sl, rg) - WEB_IN, max(sl, rg) + WEB_OUT
            if not web_done and at(0)[1] <= geo["armpit_y"] + WEB_BELOW and a >= 1 and hidden(a, b) and \
                    torso.contains(at(b)) and not region[label].contains(at(b)):
                inner.append(at(a))
                outer.append(at(b))
                fills[fill] = fills.get(fill, 0) + 1
            elif inner:
                web_done = True
            # the lining, down the sleeve: where the sleeve is narrower than the bare arm in it (the garment's torso
            # lies over the rest of the arm), the sleeve's color on out to the arm's inner edge, riding the arm. The
            # arm lifted, the bare arm showed past the sleeve as a strip of skin all down it
            # (from by the shoulder on down only: a stretch of it on its own further down, where a skirt lies over
            # a glove, came out beside the glove as a block once the arm moved)
            # Where the sleeve widens to the arm's width (a jacket's sleeve steps out by the elbow) it runs one point
            # on into the wide part: ending a point short of the step left a notch there, the bare arm in it, once
            # the elbow bent outward
            reach = arm["radius"] + LINING_PAST
            if sl >= 1 and reach > sl + 1 and hidden(sl - WEB_IN, reach) and (lin_in or d <= 0.1 * length + 3 * WEB_STEP):
                lin_in.append(at(sl - WEB_IN))
                lin_out.append(at(reach))
                fills[fill] = fills.get(fill, 0) + 1
            elif len(lin_in) >= 3:
                if 1 <= sl < reach + 1 and hidden(sl - WEB_IN, sl - 0.5):
                    lin_in.append(at(sl - WEB_IN))
                    lin_out.append(at(sl - 0.5))
                break
            else:
                lin_in, lin_out = [], []
            d += WEB_STEP
        fill = max(fills, key=fills.get) if fills else None
        d_of = lambda pts: "M" + "L".join(f"{x:.2f},{y:.2f}" for x, y in pts) + "Z"
        if len(lin_in) >= 3 and fill is not None:
            out.append((d_of(lin_in + lin_out[::-1]), fill, str(label)))
        if len(inner) >= 3 and fill is not None:
            out.append((d_of(inner + outer[::-1]), fill, "web"))
    return out


def regions_root():
    return Path(__file__).resolve().parent.parent


def piece_region(label_map):
    """path_context: the region most of a path's vertices lie in (a cut piece lies in one)."""
    def ctx(vertices):
        labels = regions.label_points(label_map, vertices)
        values, counts = np.unique(labels, return_counts=True)
        return {"region": int(values[np.argmax(counts)])}
    return ctx
