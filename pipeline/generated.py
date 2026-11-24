"""Parts that the assets do not have but expressions need, generated from the
geometry of existing parts: happy "^ ^" eye arcs, eyelids, dark circles,
teardrops, sweat drops, drool, a tongue that follows the mouth, spiral and
heart eyes (with afterimages), and comic marks ("!", "zZ", "?", a popping
vein, a lightning squiggle, tension strokes, gloom lines, stars, a swirl),
a pink cheek flush. Effects are flat fills or plain strokes without outlines, like the
avatar art.

Each generated part is written to build/generated/<id>.svg (so exporters treat
it like any other part) and is hidden (opacity 0) unless a motion shows it.
Sizes are relative to the eye radius, so they follow the character's scale.
"""
from pathlib import Path

import numpy as np

import app_paths
from morph import mouth_bbox, teeth_points, tongue_d, tongue_points
from svg_to_lottie import bezier_points, load_svg_paths, parse_d
from svg_flatten import rect_d

ROOT = Path(__file__).resolve().parent.parent
GEN_DIR = app_paths.data_path("build", "generated")

TEAR_FILL, SWEAT_FILL = "#86C3F0", "#9FD6FA"  # flat fills, no outlines (matches the art)
DROOL_FILL = "#BFE4F8"

# lid bottom edge per expression: (outer, inner) height relative to the eye
# center, in eye radii (negative = above the center)
LID_SHAPES = {
    "tired": (0.75, 0.75),    # flat, almost shut (droopy = partial weight)
    "angry": (-0.85, -0.05),  # inner corner down
    "sad": (-0.10, -0.80),    # outer corner down
    "bored": (-0.05, -0.05),  # flat, half closed
    "sulky": (-0.1, 0.1),     # heavy, half closed, inner corner a little lower (grumpy)
    "half": (0.0, 0.0),       # blink, half way (blinks pass through it: a straight edge coming down)
    "closed": (1.2, 1.2),     # blink, shut
    "heavy": (1.2, 1.2),      # sunk almost shut (bored), not a blink
    "wink": ((-1.2, -1.2), (1.2, 1.2)),  # per eye (screen left, right): right eye shut
    "open": (-1.2, -1.2),     # lifted off the eye (a face with drawn lids opens its eyes wide)
    "flat": (-0.1, -0.1),     # unamused: half down, a straight edge (no arch, on drawn arched lids too: FLAT_LIDS)
}
FLAT_LIDS = {"flat"}          # shapes whose edge stays straight on a face with arched lids (lids_part `arch`)
LID_REST = -1.2               # above the eye: nothing covered
# the brows' looks on the lids of a face that shows them there (BROW_LOOKS "lids"): brow look -> the lid shape
BROW_LIDS = {"angry": "angry", "sad": "sad", "low": "heavy"}
# a face whose lids are drawn half over the eyes (faceexpression002) already looks like "bored":
# its heavy looks sit lower, so they still read as a change
DRAWN_LID_SHAPES = {**LID_SHAPES, "bored": (0.3, 0.3), "sulky": (0.2, 0.45), "flat": (0.1, 0.1),
                    "angry": (-0.3, 0.35)}  # a glare: lower at the inner corner than at rest, not lifted
# a face drawn with pupils only (인상 3): lids in the skin color over the dots cut them for the heavy and
# slanted looks (in pupil radii); a blink squashes the dots instead, so these lids do not shut
PUPIL_LID_SHAPES = {**LID_SHAPES, "half": (LID_REST, LID_REST), "closed": (LID_REST, LID_REST),
                    "heavy": (0.6, 0.6),
                    # worried: a slant across the dot, down at the outer side (a dot's top is its whole eye: the
                    # eyes' shape barely touched it, and worry showed nothing with the brows gone)
                    "sad": (1.6, -0.2),
                    "angry": (-1.22, 0.12)}  # hides the dot above the glare's lid line (pupil_glare_part)
PUPIL_LID_GROW = 1.08          # a lid over a dot: its soft edge is a larger share of it
LID_RADIUS = 1.03             # the lid is the eye circle (a hair larger, to cover its edge)
WINK_LID_GROW = 1.1           # the wink's skin lid over a shut eye
LID_POINTS = 24               # points across the eye (the same for every shape, so they blend)


def first_fill(svg_path, default="black"):
    fills = [p["attrs"].get("fill") for p in load_svg_paths(svg_path)
             if p["attrs"].get("fill") not in (None, "none")]
    return fills[0] if fills else default


def eye_circles(eye):
    """[(center (x, y) local, radius)] — one circle (subpath) per eye, left to right."""
    circles = []
    for p in load_svg_paths(ROOT / eye["svg"]):
        for b in p["subpaths"]:
            v = bezier_points(b)[:, 0]
            lo, hi = v.min(axis=0), v.max(axis=0)
            circles.append(((lo + hi) / 2, (hi - lo).max() / 2))
    return sorted(circles, key=lambda c: c[0][0])


def eye_fit_circles(eye):
    """Like eye_circles, but the radius is the eye's narrower half: what fits inside a tall or tilted
    eye (faceexpression004's tall eyes). A round eye: the same."""
    circles = []
    for p in load_svg_paths(ROOT / eye["svg"]):
        for b in p["subpaths"]:
            v = bezier_points(b)[:, 0]
            lo, hi = v.min(axis=0), v.max(axis=0)
            circles.append(((lo + hi) / 2, (hi - lo).min() / 2))
    return sorted(circles, key=lambda c: c[0][0])


def eye_outlines(eye, n=48):
    """Points along each eye's outline (local), in the order of eye_circles: the eyes' real
    shape (a circle, or a tilted almond), so lids and water fit inside it."""
    out = []
    for p in load_svg_paths(ROOT / eye["svg"]):
        for b in p["subpaths"]:
            arr = bezier_points(b)  # (N, 3, 2): vertex, in handle, out handle
            curve = []
            for i in range(len(arr) if b["closed"] else len(arr) - 1):
                p0, h1 = arr[i][0], arr[i][2]
                h2, p3 = arr[(i + 1) % len(arr)][1], arr[(i + 1) % len(arr)][0]
                for t in np.linspace(0, 1, n // max(len(arr), 1) + 2)[:-1]:
                    s = 1 - t
                    curve.append(s ** 3 * p0 + 3 * s * s * t * h1 + 3 * s * t * t * h2 + t ** 3 * p3)
            out.append(np.array(curve))
    return sorted(out, key=lambda o: (o[:, 0].min() + o[:, 0].max()) / 2)


def profile(outline, xs):
    """(top, bottom) of the closed outline at each x (where a vertical line crosses it)."""
    a, b = outline, np.roll(outline, -1, axis=0)
    top, bottom = np.full(len(xs), np.nan), np.full(len(xs), np.nan)
    for i, x in enumerate(xs):
        lo, hi = np.minimum(a[:, 0], b[:, 0]), np.maximum(a[:, 0], b[:, 0])
        hit = (lo <= x) & (x <= hi) & (hi > lo)
        if not hit.any():
            continue
        t = (x - a[hit, 0]) / (b[hit, 0] - a[hit, 0])
        ys = a[hit, 1] + t * (b[hit, 1] - a[hit, 1])
        top[i], bottom[i] = ys.min(), ys.max()
    c = outline.mean(axis=0)[1]
    return np.nan_to_num(top, nan=c), np.nan_to_num(bottom, nan=c)


def _across(outline, scale, count):
    """count x positions across the outline scaled about its center (denser at the sides),
    and the scaled outline."""
    lo, hi = outline.min(axis=0), outline.max(axis=0)
    c = (lo + hi) / 2
    grown = c + scale * (outline - c)
    half = scale * (hi[0] - lo[0]) / 2
    theta = np.linspace(0.02, np.pi - 0.02, count)
    return c[0] - half * np.cos(theta), grown


def write_part(pid, base, markup, bone, pivot, role="generated"):
    """Write <pid>.svg in `base`'s local frame and return a scene part dict."""
    GEN_DIR.mkdir(parents=True, exist_ok=True)
    w, h = base["width"], base["height"]
    path = GEN_DIR / f"{pid}.svg"
    path.write_text(f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" '
                    f'xmlns="http://www.w3.org/2000/svg">{markup}</svg>')
    return {"id": pid, "name": pid, "z": base["z"], "x": base["x"], "y": base["y"], "width": w, "height": h,
            "svg": str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path), "bone": bone, "role": role,
            "hidden": True,
            "pivot": np.asarray(pivot, float)}


# a face drawn with pupils only (인상 3: black dots, no eye whites): the eye every effect is made
# around sits on each pupil, this many times its radius (인상 1's eye white is 9 px to a 4 px pupil)
PUPIL_EYE_SCALE = 2.25


def pupil_eye_part(pupil):
    """An eye that is not drawn: a circle PUPIL_EYE_SCALE times each pupil, on it, for a face
    drawn with pupils only (인상 3). The effects (lids, "^ ^" arcs, tears, marks, ...) are placed
    and sized from it as from a drawn eye white. Never shown: only its outline is read."""
    circles = eye_circles(pupil)
    markup = "".join(f'<path d="{_circle_d(cx, cy, PUPIL_EYE_SCALE * r)}" fill="none"/>' for (cx, cy), r in circles)
    return write_part("pupil_eye", pupil, markup, "eyes", world_center(pupil, circles))


# 인상 3's drawn angry eyes (faceexpression003-05), in dot radii: a disc GLARE_RADIUS times the dot,
# a thick outline around a yellow eye, cut by a slanted lid line (inner end lower) that runs a
# little past the disc: the line's outer and inner ends (outer x, y; inner x, y) and thickness
GLARE_RADIUS, GLARE_RING, GLARE_LINE, GLARE_WIDTH = 1.22, 0.33, ((1.31, -1.31), (-1.33, 0.22)), 0.46
GLARE_YELLOW = "#EFBA00"
# 인상 3's drawn crying eyes (faceexpression003-04): the dots grow this much and shine with two
# white spots (x, y, radius in grown-dot radii): a big one up left, a small one down right
SHINE_GROW, SHINE_SPOTS = 1.38, ((-0.17, -0.26, 0.33), (0.37, 0.29, 0.17))


def _half_plane_clip(pts, a, b):
    """The polygon pts cut to the side of the line a->b its right-hand normal points to
    (below a line running left to right, y down)."""
    side = lambda p: (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])  # noqa: E731
    out = []
    for p, q in zip(pts, pts[1:] + pts[:1]):
        sp, sq = side(p), side(q)
        if sp >= 0:
            out.append(p)
        if (sp >= 0) != (sq >= 0):
            t = sp / (sp - sq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def _poly_d(pts):
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z"


def _capsule_d(a, b, half, n=10):
    """A thick line from a to b with round caps, as a filled outline."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    ang = np.arctan2(*(b - a)[::-1])
    cap = lambda c, start: [tuple(c + half * np.array([np.cos(t), np.sin(t)]))  # noqa: E731
                            for t in np.linspace(start, start + np.pi, n)]
    return _poly_d(cap(b, ang - np.pi / 2) + cap(a, ang + np.pi / 2))


def pupil_glare_part(pupil):
    """The angry eyes of a face drawn with pupils only, as faceexpression003-05 draws them: over
    each dot a disc in the dot color with a yellow eye inside, the part above a slanted lid line
    cut off (PUPIL_LID_SHAPES "angry" hides the dot there), the line drawn thick past the disc.
    On the pupils bone: it goes where the dots look."""
    circles = eye_circles(pupil)
    color = first_fill(ROOT / pupil["svg"])
    markup = ""
    for i, ((cx, cy), r) in enumerate(circles):
        o = -1 if i == 0 else 1  # the outer side: the screen-left eye's is on the left
        (ox, oy), (ix, iy) = GLARE_LINE
        outer, inner = (cx + o * ox * r, cy + oy * r), (cx + o * ix * r, cy + iy * r)
        a, b = (outer, inner) if o < 0 else (inner, outer)  # left to right: keep what is below
        big = GLARE_RADIUS * r
        ring = [(cx + big * np.cos(t), cy + big * np.sin(t)) for t in np.linspace(0, 2 * np.pi, 64, endpoint=False)]
        eye = [(cx + (big - GLARE_RING * r) * np.cos(t), cy + (big - GLARE_RING * r) * np.sin(t))
               for t in np.linspace(0, 2 * np.pi, 64, endpoint=False)]
        markup += f'<path d="{_poly_d(_half_plane_clip(ring, a, b))}" fill="{color}"/>'
        markup += f'<path d="{_poly_d(_half_plane_clip(eye, a, b))}" fill="{GLARE_YELLOW}"/>'
        markup += f'<path d="{_capsule_d(outer, inner, GLARE_WIDTH * r / 2)}" fill="{color}"/>'
    return write_part("pupil_glare", pupil, markup, "pupils", world_center(pupil, circles))


# crying pupils on a face with eyes drawn (faceexpression001/002/004-04's animation): they grow this
# much and shine with two white spots (x, y, radius in grown-pupil half widths)
TEARY_GROW, TEARY_SPOTS = 1.48, ((-0.3, -0.15, 0.45), (0.42, 0.55, 0.23))
TWINKLE = 0.79  # the spots shrink to this and back as they twinkle (the animations' 47 -> 37 %)


def shine_part(pid, pupil, grow, spots):
    """Crying pupils' shine: two white spots on each pupil once it has grown `grow` times (eye_pupil
    "teary"), placed by the pupil's half width (a tall pupil too). On the pupils bone. Morph target
    "twinkle" shrinks each spot in place. Returns (part, morph targets)."""
    circles = eye_circles(pupil)
    boxes = []
    for p in load_svg_paths(ROOT / pupil["svg"]):
        for b in p["subpaths"]:
            v = bezier_points(b)[:, 0]
            boxes.append(((v.min(axis=0) + v.max(axis=0)) / 2, (v.max(axis=0) - v.min(axis=0))[0] / 2))
    boxes.sort(key=lambda c: c[0][0])

    def d(k):
        return "".join(_circle_d(cx + x * grow * hw, cy + y * grow * hw, k * s * grow * hw)
                       for (cx, cy), hw in boxes for x, y, s in spots)

    def points(dd):
        return [[bezier_points(b) for b in parse_d(dd)]]

    part = write_part(pid, pupil, f'<path d="{d(1.0)}" fill="white"/>', "pupils", world_center(pupil, circles))
    return part, {"twinkle": (points(d(1.0)), points(d(TWINKLE)))}


def pupil_shine_part(pupil):
    """The crying eyes of a face drawn with pupils only (faceexpression003-04): two white spots on
    each dot once it has grown SHINE_GROW times. Returns (part, morph targets)."""
    return shine_part("pupil_shine", pupil, SHINE_GROW, SHINE_SPOTS)


def eye_shine_part(pupil):
    """The crying eyes of a face with eyes drawn (faceexpression001/002/004-04): two white spots
    on each pupil once it has grown TEARY_GROW times. Returns (part, morph targets)."""
    return shine_part("eye_shine", pupil, TEARY_GROW, TEARY_SPOTS)


# 인상 3's drawn tears (faceexpression003-04), in grown-dot radii from the dot center: per tear
# (eye index, where it hangs from the dot, bulb center, bulb radius, tail half width, white spot x, y, r)
# (the left eye's drop, as drawn; the right eye's is its mirror image, out from the outer corner too)
PUPIL_TEARS = {"pupil_tear_L": (0, (-0.71, 0.71), (-1.5, 1.5), 0.71, 0.24, (-1.69, 1.27, 0.15)),
               "pupil_tear_R": (-1, (0.71, 0.71), (1.5, 1.5), 0.71, 0.24, (1.69, 1.27, 0.15))}
PUPIL_TEAR_BLUE = "#00B2FF"


def _neck_d(a, b, half, n=12):
    """A tail from a to b that flares where it leaves a (twice `half` wide there) and narrows to
    `half` toward b, where the drop's bulb covers its end."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    along = (b - a) / np.linalg.norm(b - a)
    side = np.array([-along[1], along[0]])
    ts = np.linspace(0, 1, n)
    widths = half * (1 + (1 - ts) ** 2)
    left = [tuple(a + t * (b - a) + w * side) for t, w in zip(ts, widths)]
    right = [tuple(a + t * (b - a) - w * side) for t, w in zip(ts, widths)]
    return _poly_d(left + right[::-1])


def pupil_tear_parts(pid, pupil):
    """One of the tears a face drawn with pupils only cries with (faceexpression003-04): a blue drop
    with a white spot hanging from the grown dot (SHINE_GROW), behind it, and the tail it hangs on
    (if any; part "<pid>_neck"), so the drop can fall while the tail draws back into the eye. Each
    has its own bone (its name) where the tear hangs from the dot, so scaling grows it out of the eye.
    Returns [drop, neck (if any)]."""
    index, hang, bulb, size, tail, spot = PUPIL_TEARS[pid]
    (cx, cy), r = eye_circles(pupil)[index]
    big = SHINE_GROW * r
    at = lambda p: (cx + p[0] * big, cy + p[1] * big)  # noqa: E731
    x, y = at(hang)
    pivot = (x + pupil["x"], y + pupil["y"])
    drop = (f'<path d="{_circle_d(*at(bulb), size * big)}" fill="{PUPIL_TEAR_BLUE}"/>'
            f'<path d="{_circle_d(*at(spot[:2]), spot[2] * big)}" fill="white"/>')
    parts = [write_part(pid, pupil, drop, pid, pivot)]
    if tail:
        neck = f'<path d="{_neck_d(at(hang), at(bulb), tail * big)}" fill="{PUPIL_TEAR_BLUE}"/>'
        parts.append(write_part(f"{pid}_neck", pupil, neck, f"{pid}_neck", pivot))
    return parts


def mouth_line_part(paths, mouth):
    """A filled bar where a mouth drawn as a plain line paints (인상 3: a stroke, no fill), with the
    same round caps and color, so the mouth has an outline the mouth shapes can open. Assumes the
    line runs about level (the only such mouth there is)."""
    pts = np.concatenate([bezier_points(b)[:, 0] for p in paths for b in p["subpaths"]])
    x0, x1, y = float(pts[:, 0].min()), float(pts[:, 0].max()), float(pts[:, 1].mean())
    width, color = paths[0]["stroke_width"], paths[0]["attrs"].get("stroke", "#D50000")
    half = width / 2
    d = rect_d(x0 - half, y - half, x1 - x0 + width, width, half, half)
    recolor = paths[0]["attrs"].get("data-color")
    markup = f'<path d="{d}" fill="{color}"' + (f' data-color="{recolor}"' if recolor else "") + "/>"
    part = write_part("mouth", mouth, markup, "mouth", (0, 0))
    part["hidden"] = False
    return part


def world_center(base, circles):
    return np.array([c for c, _ in circles]).mean(axis=0) + np.array([base["x"], base["y"]])


def eye_arcs_part(eye, pupil, width=0.62, rise=0.5, drop=0.12, stroke=0.24):
    """Closed happy eyes: one upward arch per eye, in the pupil color."""
    circles = eye_circles(eye)
    color = first_fill(ROOT / pupil["svg"]) if pupil else "black"
    r_mean = float(np.mean([r for _, r in circles]))
    markup = ""
    for (cx, cy), r in circles:
        w, h, d = width * r, rise * r, drop * r
        markup += (f'<path d="M{cx - w:.2f} {cy + d:.2f}C{cx - 0.55 * w:.2f} {cy - h:.2f} '
                   f'{cx + 0.55 * w:.2f} {cy - h:.2f} {cx + w:.2f} {cy + d:.2f}" stroke="{color}" '
                   f'stroke-width="{stroke * r_mean:.2f}" stroke-linecap="round" stroke-linejoin="round"/>')
    return write_part("eye_arcs", eye, markup, "eye_arcs", world_center(eye, circles))


def _lid_ds(circles, heights, outlines, grow=None, arch=0.0):
    """d of the eyelids (after faceexpression001-01): the part of each eye (its outline
    grown by LID_RADIUS) above a straight edge through (left y, right y) at x = cx -+ 1.15r;
    no outline.

    Points sit at fixed x across the eye (denser at the sides): the top runs along
    the eye's top, the bottom along the edge, clamped into the eye (edge above the
    eye: no area; below it: the whole eye). Every shape has the same points at the
    same x, so any blend of two shapes is again a lid with a straight-ish edge
    in between (a morph does not shrink it into a blob).

    `arch` (eye radii): the edge's middle rises above the straight line, as drawn lids arch
    (faceexpression004). The lower a shape's edge sits, the flatter it gets, so a shut lid covers the
    whole eye."""
    d = ""
    for ((cx, cy), r), (yl, yr), outline in zip(circles, heights, outlines):
        xs, grown = _across(outline, grow or LID_RADIUS, LID_POINTS)
        top, bottom = profile(grown, xs)
        edge = yl + (yr - yl) * (xs - (cx - 1.15 * r)) / (2.3 * r)
        if arch:
            x0, x1 = outline[:, 0].min(), outline[:, 0].max()
            bump = np.clip(1 - ((xs - (x0 + x1) / 2) / ((x1 - x0) / 2)) ** 2, 0, None)
            low_by = np.clip(((yl + yr) / 2 - cy) / r / 1.2, 0, 1)  # 0 at the middle of the eye .. 1 shut
            edge = edge - arch * r * (1 - low_by) * bump
        # a hair below the top at least: equal points would be dropped as zero-length edges
        low = np.clip(edge, top + 0.01, bottom + 0.01)
        pts = list(zip(xs, top)) + list(zip(xs[::-1], low[::-1]))
        d += "M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in pts) + "Z"
    return d


def _lid_heights(circles, outer_inner):
    """Per-eye (left y, right y). The inner corner faces the other eye.
    outer_inner is (outer, inner) for both eyes, or one such pair per eye."""
    per_eye = outer_inner if isinstance(outer_inner[0], tuple) else [outer_inner] * len(circles)
    out = []
    for i, ((cx, cy), r) in enumerate(circles):
        outer, inner = per_eye[i]
        left_is_outer = i == 0  # the screen-left eye has its outer corner on the left
        yl = cy + r * (outer if left_is_outer else inner)
        yr = cy + r * (inner if left_is_outer else outer)
        out.append((yl, yr))
    return out


def _drawn_lid_edges(eye, eyelid):
    """Per eye: (y at x = cx - 1.15r, y at cx + 1.15r, arch) of the bottom edge of the eyelids drawn in
    a face: the line through the edge near its two ends, and how far (in eye radii) its middle rises
    above that line (0: a straight edge, faceexpression002; faceexpression004's arches up)."""
    circles = eye_circles(eye)
    lids = eye_outlines(eyelid)  # one closed outline per lid, left to right
    out = []
    for ((cx, cy), r), lid in zip(circles, lids):
        lid = lid + np.array([eyelid["x"] - eye["x"], eyelid["y"] - eye["y"]])
        x0, x1 = lid[:, 0].min(), lid[:, 0].max()
        inset = 0.05 * (x1 - x0)
        xa, xb, xm = x0 + inset, x1 - inset, (x0 + x1) / 2
        _, (ya, yb, ym) = profile(lid, np.array([xa, xb, xm]))
        line = lambda x: ya + (yb - ya) * (x - xa) / (xb - xa)  # noqa: E731
        arch = (line(xm) - ym) / r
        out.append((line(cx - 1.15 * r), line(cx + 1.15 * r), float(arch) if arch > 0.02 else 0.0))
    return circles, out


def art_lid_rest(eye, eyelid):
    """(outer, inner) in eye radii of the bottom edge of the eyelids drawn in a face (faceexpression002:
    the lids cover the top half of the eyes at rest), through its two ends."""
    circles, edges = _drawn_lid_edges(eye, eyelid)
    heights = []
    for i, (((cx, cy), r), (yl, yr, _)) in enumerate(zip(circles, edges)):
        outer, inner = (yl, yr) if i == 0 else (yr, yl)
        heights.append(((outer - cy) / r, (inner - cy) / r))
    return tuple(float(v) for v in np.mean(heights, axis=0))


def art_lid_arch(eye, eyelid):
    """How far (eye radii) the middle of the drawn lids' edge rises above its ends (0: straight)."""
    return float(np.mean([arch for _, _, arch in _drawn_lid_edges(eye, eyelid)[1]]))


def lids_part(eye, shade, pupil=None, rest=(LID_REST, LID_REST), shapes=None, recolor="eyelid", grow=None,
              arch=0.0):
    """Eyelids as in faceexpression001-01: the eye above a straight edge, in the
    eyelid color (the nose / ear color; recolor id "eyelid"), no outline. Over the
    pupils, behind the lenses. Morph targets move the edge (LID_SHAPES, or `shapes`);
    blinks go rest -> half -> closed. `rest`: the edge at rest (above the eye: none shows;
    a face with drawn lids: where they are). `recolor`: the palette id its color follows; `grow`:
    how much larger than the eye (LID_RADIUS; more over a small dot, to cover its soft edge); `arch`:
    how far the edge's middle rises (drawn lids that arch, faceexpression004).
    Returns (part, morph targets {name: (rest, target)})."""
    circles, outlines = eye_circles(eye), eye_outlines(eye)
    color = first_fill(ROOT / shade["svg"]) if shade else "#F17F66"
    rest_d = _lid_ds(circles, _lid_heights(circles, rest), outlines, grow, arch)
    part = write_part("lids", eye, f'<path d="{rest_d}" fill="{color}" data-color="{recolor}"/>', "eyes",
                      world_center(eye, circles))

    def points(d):
        return [[bezier_points(b) for b in parse_d(d)]]

    rest_pts = points(rest_d)
    targets = {name: (rest_pts, points(_lid_ds(circles, _lid_heights(circles, shape), outlines, grow,
                                               0.0 if name in FLAT_LIDS else arch)))
               for name, shape in (shapes or LID_SHAPES).items()}
    return part, targets


# eyebrows drawn in a face (faceexpression002): per look, per brow (screen left, right):
# (moved toward the nose, down, degrees the inner end goes down), in eye radii
BROW_SHAPES = {
    "raise": ((0, -0.45, 0), (0, -0.45, 0)),       # surprise, delight
    "low": ((0, 0.22, 0), (0, 0.22, 0)),           # heavy, tired
    "angry": ((0.1, 0.2, 24), (0.1, 0.2, 24)),     # a V: the inner ends down, drawn together
    "sad": ((0.04, -0.12, -20), (0.04, -0.12, -20)),  # worried: the inner ends up
    "quirk": ((0, 0.05, 6), (0, -0.5, -10)),       # the screen-right brow cocked up (smug, curious)
    "wink": ((0, -0.15, -4), (0, 0.2, 10)),        # the shut eye's brow comes down, the other lifts
}


EXPR_BROWS = "expr_brows"
BROW_BROWN = "#511C00"  # faceexpression002's drawn brows
# cartoon brows for a face drawn without them (인상 1·3·4), shown only while a feeling moves the brows: sized
# and placed as 인상 2's (in eye half-widths: wide, thick, their middle this far over the top of the eye)
EXPR_BROW_SIZE = (1.32, 0.5)
EXPR_BROW_ABOVE = 0.62


# how a face without brows shows the brows' looks, by face item prefix: "lids" (on its own lids, nothing drawn:
# 인상 1·4, the closest to their design), "lids+ridge" (the lids, and the muscle over the eye for the raised looks the
# lids cannot show), "ridge" (the muscle over the eye: soft shading in the skin's shade) or "bar" (cartoon brows
# as 인상 2's, the default: 인상 3)
BROW_LOOKS = {"faceexpression001-": "lids", "faceexpression003-": "lids", "faceexpression004-": "lids"}
RIDGE_SIZE = (1.6, 0.42)  # the ridge: as wide and thick in its middle (eye half-widths), fading at its ends
RIDGE_LAYERS, RIDGE_ALPHA = 4, 0.3  # see-through crescents stacked into soft shading (as the shy flush)


def brow_look(item):
    return next((look for prefix, look in BROW_LOOKS.items() if item.startswith(prefix)), "bar")


EXPR_RIDGE = "expr_ridge"  # "lids+ridge": the muscle over the eye for the raised looks only


def expr_brows_part(eye, look="bar", color=BROW_BROWN, recolor="eyelid", pid=EXPR_BROWS):
    """Brows over the eyes, left to right so brow_targets moves them as it moves drawn brows: rounded bars as
    인상 2's ("bar"), or the muscle over each eye ("ridge"): the skin bulging and folding over the eye's top,
    soft shading in the skin's shade (`color`, recolored with the skin: palette id `recolor`). Pivot on the
    line through their middles: the channels grow them in from a line."""
    d, mids, markup = "", [], ""
    for p in load_svg_paths(ROOT / eye["svg"]):
        for b in p["subpaths"]:
            v = bezier_points(b)[:, 0]
            lo, hi = v.min(axis=0), v.max(axis=0)
            half = (hi[0] - lo[0]) / 2
            cx, cy = (lo[0] + hi[0]) / 2, lo[1] - EXPR_BROW_ABOVE * half
            if look == "ridge":  # soft shading, not a shape: see-through crescents stacked, each smaller and
                # nearer the fold at the bottom, so the fold is darkest and the bulge fades up into the brow
                for k in range(RIDGE_LAYERS):
                    f = 1 - k / RIDGE_LAYERS
                    w, t = RIDGE_SIZE[0] * half * (0.55 + 0.45 * f), RIDGE_SIZE[1] * half * f / 1.25
                    y = cy + (1 - f) * RIDGE_SIZE[1] * half * 0.35
                    end = y + 0.25 * t
                    markup += (f'<path d="M{cx - w / 2:.2f} {end:.2f}Q{cx:.2f} {y - 1.75 * t:.2f} {cx + w / 2:.2f} '
                               f'{end:.2f}Q{cx:.2f} {y + 0.75 * t:.2f} {cx - w / 2:.2f} {end:.2f}Z" fill="{color}" '
                               f'fill-opacity="{RIDGE_ALPHA}" data-color="{recolor}"/>')
            else:
                w, h = EXPR_BROW_SIZE[0] * half, EXPR_BROW_SIZE[1] * half
                k = h / 2
                d += (f"M{cx - w / 2 + k:.2f} {cy - k:.2f}L{cx + w / 2 - k:.2f} {cy - k:.2f}"
                      f"C{cx + w / 2 - k + KAPPA * k:.2f} {cy - k:.2f} {cx + w / 2:.2f} {cy - KAPPA * k:.2f} {cx + w / 2:.2f} {cy:.2f}"
                      f"C{cx + w / 2:.2f} {cy + KAPPA * k:.2f} {cx + w / 2 - k + KAPPA * k:.2f} {cy + k:.2f} {cx + w / 2 - k:.2f} {cy + k:.2f}"
                      f"L{cx - w / 2 + k:.2f} {cy + k:.2f}"
                      f"C{cx - w / 2 + k - KAPPA * k:.2f} {cy + k:.2f} {cx - w / 2:.2f} {cy + KAPPA * k:.2f} {cx - w / 2:.2f} {cy:.2f}"
                      f"C{cx - w / 2:.2f} {cy - KAPPA * k:.2f} {cx - w / 2 + k - KAPPA * k:.2f} {cy - k:.2f} {cx - w / 2 + k:.2f} {cy - k:.2f}Z")
            mids.append((cx, cy))
    pivot = (np.mean([m[0] for m in mids]) + eye["x"], np.mean([m[1] for m in mids]) + eye["y"])
    if d:
        markup += f'<path d="{d}" fill="{color}"/>'
    return write_part(pid, eye, markup, pid, pivot)


def brow_targets(brows, r):
    """Morph targets of drawn eyebrows (BROW_SHAPES): each brow (a subpath, left to right)
    moved and turned about its own center. Returns {name: (rest, target)}."""
    paths = load_svg_paths(ROOT / brows["svg"])
    rest = [[bezier_points(b) for b in p["subpaths"]] for p in paths]
    centers = sorted(((s[:, 0].min(axis=0) + s[:, 0].max(axis=0)) / 2)[0] for p in rest for s in p)
    mid = (centers[0] + centers[-1]) / 2
    out = {}
    for name, per_brow in BROW_SHAPES.items():
        target = []
        for p in rest:
            subs = []
            for s in p:
                c = (s[:, 0].min(axis=0) + s[:, 0].max(axis=0)) / 2
                left = c[0] < mid
                inward, down, turn = per_brow[0 if left else 1]
                a = np.radians(turn if left else -turn)  # clockwise lowers the right (inner) end of the left brow
                rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
                shift = np.array([(inward if left else -inward) * r, down * r])
                subs.append((s - c) @ rot.T + c + shift)
            target.append(subs)
        out[name] = (rest, target)
    return out


def _drop_d(tx, ty, w, h):
    """Teardrop with the tip up, centered at (tx, ty)."""
    return (f"M{tx:.2f} {ty - h:.2f}C{tx + w:.2f} {ty - 0.2 * h:.2f} {tx + w:.2f} {ty + 0.5 * h:.2f} "
            f"{tx:.2f} {ty + 0.5 * h:.2f}C{tx - w:.2f} {ty + 0.5 * h:.2f} {tx - w:.2f} {ty - 0.2 * h:.2f} "
            f"{tx:.2f} {ty - h:.2f}Z")


def sweat_part(eye):
    """A big sweat drop at the temple beside the screen-right eye."""
    circles = eye_circles(eye)
    (cx, cy), r = circles[-1]
    tx, ty = cx + 2.3 * r, cy - 1.2 * r
    markup = f'<path d="{_drop_d(tx, ty, 0.42 * r, 0.8 * r)}" fill="{SWEAT_FILL}"/>'
    return write_part("sweat", eye, markup, "sweat", np.array([tx, ty]) + np.array([eye["x"], eye["y"]]))


# ---------------------------------------------------------------- crying
def _catmull(points):
    """Smooth cubic through points (Catmull-Rom): C commands only, no M."""
    pts = [np.asarray(p, float) for p in points]
    out = ""
    for i in range(len(pts) - 1):
        p0, p1, p2 = pts[max(i - 1, 0)], pts[i], pts[i + 1]
        p3 = pts[min(i + 2, len(pts) - 1)]
        c1, c2 = p1 + (p2 - p0) / 6, p2 - (p3 - p1) / 6
        out += f"C{c1[0]:.2f} {c1[1]:.2f} {c2[0]:.2f} {c2[1]:.2f} {p2[0]:.2f} {p2[1]:.2f}"
    return out


TEAR_BLUE = "#269EFF"  # faceexpression001/002/004-04: clear blue water and tears


def tear_drop_part(pid, eye, canvas, index, dx=0.0, width=0.42, length=0.5, gap=0.2):
    """One tear as in faceexpression001/002/004-04's animation: an upright capsule of water
    `width` x `length` eye half widths, `gap` of it below the bottom of eye `index`, under its
    middle (`dx` half widths off it), in front of the glasses. Pivot at its top, so scale-y
    lengthens it downward."""
    (cx, _), _ = eye_circles(eye)[index]
    outline = sorted(eye_outlines(eye), key=lambda o: o[:, 0].mean())[index]
    r = (outline[:, 0].max() - outline[:, 0].min()) / 2  # an eye taller than wide: its width counts
    x, top = cx + eye["x"] + dx * r, outline[:, 1].max() + eye["y"] + gap * r
    w, h = width * r, length * r
    d = rect_d(x - w / 2, top, w, h, w / 2, w / 2)
    base = {"x": 0.0, "y": 0.0, "width": canvas[0], "height": canvas[1], "z": eye["z"]}
    return write_part(pid, base, f'<path d="{d}" fill="{TEAR_BLUE}"/>', pid, (x, top))


# water surface below the eye center (eye radii: faceexpression001/002/004-04 fill about the bottom
# third of the eye); wave amplitude, cycles across
WELL_LEVEL, WELL_WAVE = 0.38, (0.07, 1.5)


def _pool_ds(circles, phase, outlines, empty=False):
    """Water over the bottom of each eye up to a wavy surface (faceexpression001-04).
    Points at fixed x across the eye (like the eyelids), so phases blend. empty: the
    surface down at the bottom (the water about to rise, or gone)."""
    d = ""
    amp, cycles = WELL_WAVE
    for ((cx, cy), r), outline in zip(circles, outlines):
        xs, grown = _across(outline, 1.0, 28)
        top, bottom = profile(grown, xs)
        u = (xs - xs.min()) / max(xs.max() - xs.min(), 1e-6)
        surface = cy + WELL_LEVEL * r + amp * r * np.sin(2 * np.pi * cycles * u + phase)
        if empty:
            surface = bottom
        level = np.clip(surface, top, bottom - 0.01)
        pts = list(zip(xs, bottom)) + list(zip(xs[::-1], level[::-1]))
        d += "M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in pts) + "Z"
    return d


def welling_part(eye, pupil=None):
    """Brimming eyes as in faceexpression001-04: clear blue water over the bottom
    of each eye with a wavy surface. Morph target "flow" moves the waves (blend
    back and forth to make the water ripple). In front of the pupils, behind the
    lenses. Bone "welling" pivots at the eyes' center. Returns (part, targets)."""
    circles, outlines = eye_circles(eye), eye_outlines(eye)
    rest = _pool_ds(circles, 0.0, outlines)
    part = write_part("welling", eye, f'<path d="{rest}" fill="{TEAR_BLUE}"/>', "welling", world_center(eye, circles))

    def points(d):
        return [[bezier_points(b) for b in parse_d(d)]]

    # the surface a quarter wave further each: stepping 0 -> 1 -> 2 -> 3 makes the waves travel;
    # "empty": the water down at the bottom of the eye, so it can rise and sink
    targets = {f"flow{k}": (points(rest), points(_pool_ds(circles, k * np.pi / 2, outlines))) for k in (1, 2, 3)}
    targets["empty"] = (points(rest), points(_pool_ds(circles, 0.0, outlines, empty=True)))
    return part, targets


# ---------------------------------------------------------------- tired
DARK_CIRCLE_TINT, DARK_CIRCLE_AMOUNT = "#6B4A7A", 0.5
DARK_CIRCLE_LAYERS, DARK_CIRCLE_ALPHA = 4, 0.35  # see-through bands stacked: deepest at the eye, fading out
PUPIL_DARK_CIRCLE = 0.9  # band width in pupil radii, on a face drawn with pupils only (인상 3)


def dark_circles_part(eye, face, thickness=0.5, span=(-12.0, 192.0)):
    """Shadows wrapping the lower half of each eye: a band hugging the eye edge
    from one side, around the bottom, to the other (angles in degrees, y down,
    90 = bottom), thickest under the eye and tapering to the ends, following the eye's own outline
    (a tall or tilted eye too). It stays within `thickness` of the eye's narrower half past the eye,
    clear of the mouth below. Drawn in a darker,
    purplish skin color behind the eye whites (they cover the inner edge) and
    behind the lenses, so it is tinted like the face around it."""
    skin = first_fill(ROOT / face["svg"])
    c = lambda h: np.array([int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], float)
    rgb = c(skin) + DARK_CIRCLE_AMOUNT * (c(DARK_CIRCLE_TINT) - c(skin))
    color = "#" + "".join(f"{int(round(v)):02X}" for v in rgb)
    a0, a1 = np.radians(span[0]), np.radians(span[1])
    angles = np.linspace(a0, a1, 15)
    taper = np.sin(np.pi * (angles - a0) / (a1 - a0)) ** 0.7
    markup = ""
    for ((cx, cy), _), outline in zip(eye_circles(eye), eye_outlines(eye)):
        # the eye's edge at each angle (a circle: its radius; a tall or tilted eye: its own outline),
        # and the band as wide as the eye's narrower half
        lo, hi = outline.min(axis=0), outline.max(axis=0)
        rel = outline - np.array([cx, cy])
        order = np.argsort(np.arctan2(rel[:, 1], rel[:, 0]))
        theta, rho = np.arctan2(rel[:, 1], rel[:, 0])[order], np.hypot(rel[:, 0], rel[:, 1])[order]
        edge = np.interp(np.angle(np.exp(1j * angles)), theta, rho, period=2 * np.pi)
        width = thickness * float(min(hi - lo)) / 2
        inner_r = 0.95 * edge  # just inside the eye edge: no gap, the eye white covers it
        inner = [(cx + ri * np.cos(a), cy + ri * np.sin(a)) for a, ri in zip(angles[::-1], inner_r[::-1])]
        # soft, not a ring: see-through bands stacked, each narrower (as the shy flush), so the shadow is
        # deepest at the eye and fades out into the cheek and toward its ends (one solid band read as goggles)
        for n in range(DARK_CIRCLE_LAYERS):
            reach = width * (1 - n / DARK_CIRCLE_LAYERS)
            outer = [(cx + (ri + reach * k) * np.cos(a), cy + (ri + reach * k) * np.sin(a))
                     for a, k, ri in zip(angles, taper, inner_r)]
            markup += (f'<path d="M{outer[0][0]:.2f} {outer[0][1]:.2f}{_catmull(outer)}{_catmull(inner)}Z" '
                       f'fill="{color}" fill-opacity="{DARK_CIRCLE_ALPHA}"/>')
    return write_part("dark_circles", eye, markup, "head", (0, 0))


# ---------------------------------------------------------------- comic marks
# Manga symbols around the head (reference/face_expr*.png). Drawn in world
# coordinates on a canvas-sized part; each part has its own bone (named like
# the part) under the head. `corner` is the top-right corner of the head's
# bounding box, `r` the eye radius.
MARK_RED, MARK_BLUE, MARK_PURPLE, MARK_GLOOM = "#F2463A", "#4B6FE3", "#7B5CC9", "#6A55B8"
KAPPA = 0.5523  # cubic handle length for a quarter circle


def _rotate(points, center, deg):
    a = np.radians(deg)
    rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    c = np.asarray(center, float)
    return (np.asarray(points, float) - c) @ rot.T + c


def _poly_d(points):
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in points)


def _circle_d(cx, cy, rad):
    k = KAPPA * rad
    return (f"M{cx:.2f} {cy - rad:.2f}C{cx + k:.2f} {cy - rad:.2f} {cx + rad:.2f} {cy - k:.2f} {cx + rad:.2f} {cy:.2f}"
            f"C{cx + rad:.2f} {cy + k:.2f} {cx + k:.2f} {cy + rad:.2f} {cx:.2f} {cy + rad:.2f}"
            f"C{cx - k:.2f} {cy + rad:.2f} {cx - rad:.2f} {cy + k:.2f} {cx - rad:.2f} {cy:.2f}"
            f"C{cx - rad:.2f} {cy - k:.2f} {cx - k:.2f} {cy - rad:.2f} {cx:.2f} {cy - rad:.2f}Z")


def _stroke(d, color, width):
    return (f'<path d="{d}" stroke="{color}" stroke-width="{width:.2f}" stroke-linecap="round" '
            f'stroke-linejoin="round"/>')


def _mark_part(pid, canvas, z, markup, pivot, bone=None):
    base = {"x": 0.0, "y": 0.0, "width": canvas[0], "height": canvas[1], "z": z}
    return write_part(pid, base, markup, bone or pid, pivot)


def exclaim_part(canvas, z, corner, r, tilt=12.0):
    """A red "!" beside the top of the head, leaning outward. Pivot at its foot
    so scaling pops it up from there."""
    x, top = corner[0] + 1.2 * r, corner[1] - 0.2 * r
    bar = _rotate([(x, top), (x, top + 1.45 * r)], (x, top + 2.6 * r), tilt)
    dot = _rotate([(x, top + 2.25 * r)], (x, top + 2.6 * r), tilt)[0]
    markup = (_stroke(_poly_d(bar), MARK_RED, 0.45 * r)  # as thick as the "?" (question_part), its dot as big
              + f'<path d="{_circle_d(dot[0], dot[1], 0.35 * r)}" fill="{MARK_RED}"/>')
    return _mark_part("exclaim", canvas, z, markup, (x, top + 2.6 * r))


def zzz_part(canvas, z, corner, r):
    """Sleepy "zZ": a small z low and a big Z higher up, tilted. Pivot at the small z."""
    def z_letter(cx, cy, s):
        h = s / 2
        return _poly_d(_rotate([(cx - h, cy - h), (cx + h, cy - h), (cx - h, cy + h), (cx + h, cy + h)], (cx, cy), -10))
    small, big = (corner[0] + 0.6 * r, corner[1] + 1.5 * r), (corner[0] + 2.0 * r, corner[1] + 0.1 * r)
    markup = (_stroke(z_letter(*small, 0.95 * r), MARK_BLUE, 0.4 * r)
              + _stroke(z_letter(*big, 1.5 * r), MARK_BLUE, 0.5 * r))
    return _mark_part("zzz", canvas, z, markup, small)


def zigzag_part(canvas, z, corner, r):
    """A purple lightning squiggle beside the head (shivers with fright). Pivot at its middle."""
    x, top = corner[0] + 1.0 * r, corner[1] - 0.3 * r
    pts = [(x + dx * r, top + dy * r) for dx, dy in
           [(0.0, 0.0), (0.75, 0.8), (0.05, 1.25), (0.8, 2.05), (0.1, 2.5), (0.85, 3.3)]]
    return _mark_part("zigzag", canvas, z, _stroke(_poly_d(pts), MARK_PURPLE, 0.42 * r), (x + 0.4 * r, top + 1.65 * r))


def tension_part(canvas, z, corner, r):
    """Three short red strokes radiating from the top-right of the head. Pivot
    at the point they radiate from, so scaling makes them pulse outward."""
    o = np.array([corner[0] - 1.0 * r, corner[1] + 1.4 * r])
    d = ""
    for deg in (-75, -45, -15):
        u = np.array([np.cos(np.radians(deg)), np.sin(np.radians(deg))])
        d += _poly_d([o + 1.0 * r * u, o + 1.9 * r * u])
    return _mark_part("tension", canvas, z, _stroke(d, MARK_RED, 0.36 * r), o)


def gloom_part(eye, canvas, r, xs=(2.2, 2.7, 3.2), lengths=(1.6, 2.1, 1.3)):
    """Gloom lines: vertical purple strokes on the face beside the screen-right
    eye (the cap hides the forehead). Pivot on their top so scale-y grows them down."""
    (cx, cy), _ = eye_circles(eye)[-1]
    cx, cy = cx + eye["x"], cy + eye["y"]
    top = cy - 1.0 * r
    d = "".join(_poly_d([(cx + dx * r, top), (cx + dx * r, top + ln * r)]) for dx, ln in zip(xs, lengths))
    return _mark_part("gloom", canvas, eye["z"], _stroke(d, MARK_GLOOM, 0.32 * r), (cx + 2.7 * r, top))


def drops_part(pid, eye, spots):
    """Small sweat drops (tip up). spots: (eye index, dx, dy, size) in eye radii
    from that eye's center. Pivot at the first drop."""
    circles = eye_circles(eye)
    d, first = "", None
    for i, dx, dy, s in spots:
        (cx, cy), r = circles[i]
        tx, ty = cx + dx * r, cy + dy * r
        d += _drop_d(tx, ty, 0.5 * s * r, s * r)
        first = first if first is not None else (tx, ty)
    return write_part(pid, eye, f'<path d="{d}" fill="{SWEAT_FILL}"/>', pid,
                      np.array(first) + np.array([eye["x"], eye["y"]]))


def cheek_centers(eye, out=0.5, down=1.3):
    """The cheekbone under each eye, a little outward (where the flush goes):
    (x, y, eye radius) in the eye part's frame."""
    return [(cx + (-1 if i == 0 else 1) * out * r, cy + down * r, r) for i, ((cx, cy), r) in enumerate(eye_circles(eye))]


FLUSH_PINK = "#FF7A93"


def flush_part(eye, layers=5, alpha=0.24, width=1.1, height=0.9):
    """A shy flush: a slightly wide, rounded pink glow on each cheekbone (half axes
    in eye radii), faded out at the edge by stacking a few translucent ellipses (no
    blur in Lottie). Placed from the eyes, so it works whatever cheek blush item is worn."""
    markup = ""
    for x, y, r in cheek_centers(eye):
        for k in range(layers):
            f = 1 - 0.16 * k  # outer to inner
            markup += (f'<path d="{_ellipse_d(x, y, width * r * f, height * r * f)}" fill="{FLUSH_PINK}" '
                       f'fill-opacity="{alpha}"/>')
    return write_part("flush", eye, markup, "head", (0, 0))


def _ellipse_d(cx, cy, rx, ry):
    kx, ky = KAPPA * rx, KAPPA * ry
    return (f"M{cx + rx:.2f} {cy:.2f}C{cx + rx:.2f} {cy + ky:.2f} {cx + kx:.2f} {cy + ry:.2f} {cx:.2f} {cy + ry:.2f}"
            f"C{cx - kx:.2f} {cy + ry:.2f} {cx - rx:.2f} {cy + ky:.2f} {cx - rx:.2f} {cy:.2f}"
            f"C{cx - rx:.2f} {cy - ky:.2f} {cx - kx:.2f} {cy - ry:.2f} {cx:.2f} {cy - ry:.2f}"
            f"C{cx + kx:.2f} {cy - ry:.2f} {cx + rx:.2f} {cy - ky:.2f} {cx + rx:.2f} {cy:.2f}Z")


def anger_part(canvas, z, corner, r, size=1.1):
    """The popping-vein mark: four curved strokes around a center, each bowed
    in toward it. Pivot at the center, so scaling makes it throb."""
    c = np.array([corner[0] + 1.3 * r, corner[1] + 0.6 * r])
    s = size * r
    d = ""
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        p0, k, p1 = (c + s * np.array(v) for v in ((sx * 0.22, sy), (sx * 0.3, sy * 0.3), (sx, sy * 0.22)))
        d += f"M{p0[0]:.2f} {p0[1]:.2f}C{k[0]:.2f} {k[1]:.2f} {k[0]:.2f} {k[1]:.2f} {p1[0]:.2f} {p1[1]:.2f}"
    return _mark_part("anger", canvas, z, _stroke(d, MARK_RED, 0.3 * r), c)


def sorry_drop_part(canvas, z, spot, r, w=0.85, h=1.6):
    """A big manga sweat drop, its middle on `spot` (where the comic marks go, auto_rig.MARK_EYE_SPOT) (sorry,
    awkward): flat, one fill and no outline or glint (as the art is drawn: an outline and a glint looked like a
    sticker), about twice the temple's sweat drop. Pivot at its tip, so it swells from there and slides down with a
    move of its bone."""
    tx, ty = spot[0], spot[1] + 0.25 * h * r  # the drop spans h above its center to h / 2 below
    markup = f'<path d="{_drop_d(tx, ty, w * r, h * r)}" fill="{SWEAT_FILL}"/>'
    return _mark_part("sorry_drop", canvas, z, markup, (tx, ty - h * r))


# the thought bubble of unamused: puffs (dx, dy, radius) of its cloud, in eye radii from its middle (no trail of
# small bubbles toward the head: tried, not needed); the "..." dots across it
THOUGHT_PUFFS = [(0.0, -0.15, 1.0), (-1.05, 0.2, 0.75), (1.05, 0.2, 0.75), (-0.55, 0.5, 0.7), (0.55, 0.5, 0.7),
                 (-0.5, -0.6, 0.65), (0.5, -0.6, 0.65)]
THOUGHT_DOTS, THOUGHT_DOT_R = (-0.62, 0.0, 0.62), 0.17


def thought_parts(canvas, z, spot, r, size=1.0):  # 1.15 was big over the head (the 리깅 tab)
    """A white thought bubble (a cloud of puffs) with "..." inside,
    its middle on `spot` (where the comic marks go): flat, one white fill, no outline (3.7). The cloud and each
    dot are parts of their own, so the dots can come one by one. Pivots: the cloud's middle, each dot's."""
    k = size * r
    cx, cy = spot
    d = "".join(_circle_d(cx + dx * k, cy + dy * k, rad * k) for dx, dy, rad in THOUGHT_PUFFS)
    parts = [_mark_part("thought", canvas, z, f'<path d="{d}" fill="{SWIRL_WHITE}"/>', (cx, cy))]
    for i, dx in enumerate(THOUGHT_DOTS, 1):
        c = (cx + dx * k, cy + 0.1 * k)
        parts.append(_mark_part(f"thought_dot{i}", canvas, z, f'<path d="{_circle_d(*c, THOUGHT_DOT_R * k)}" '
                                                                   f'fill="#000000"/>', c))
    return parts


BULB_YELLOW, BULB_BASE = "#FFD84A", "#9AA0AB"


def bulb_parts(canvas, z, spot, r, size=1.0):
    """The light bulb of realizing ("aha!"), its glass on `spot` (where the comic marks go): a yellow glass with a
    gray screw base under it, and short yellow rays around its top as a part of their own (they flash as it lights):
    flat, no outline or glint (3.7). Pivots: the glass's middle."""
    k = size * r
    cx, cy = spot
    glass = _circle_d(cx, cy - 0.15 * k, 0.8 * k)
    neck = _poly_d([(cx - 0.42 * k, cy + 0.45 * k), (cx + 0.42 * k, cy + 0.45 * k), (cx + 0.34 * k, cy + 0.85 * k),
                    (cx - 0.34 * k, cy + 0.85 * k)]) + "Z"
    base = (f'<path d="{rect_d(cx - 0.36 * k, cy + 0.85 * k, 0.72 * k, 0.42 * k, 0.12 * k, 0.12 * k)}" '
            f'fill="{BULB_BASE}"/>')
    bulb = f'<path d="{glass}{neck}" fill="{BULB_YELLOW}"/>' + base
    rays = ""
    for deg in (-150, -115, -90, -65, -30):
        u = np.array([np.cos(np.radians(deg)), np.sin(np.radians(deg))])
        o = np.array([cx, cy - 0.15 * k])
        rays += _poly_d([o + 1.15 * k * u, o + 1.6 * k * u])
    return [_mark_part("bulb", canvas, z, bulb, (cx, cy)),
            _mark_part("bulb_rays", canvas, z, _stroke(rays, BULB_YELLOW, 0.22 * k), (cx, cy - 0.15 * k))]


def question_part(canvas, z, corner, r, size=1.25, tilt=10.0):
    """A blue "?" beside the top of the head. Pivot at the foot of the dot."""
    c = np.array([corner[0] + 1.3 * r, corner[1] + 0.3 * r])
    s = size * r
    hook = [(-0.5, -0.45), (-0.5, -1.1), (0.55, -1.1), (0.55, -0.45), (0.55, 0.0), (0.0, 0.0), (0.0, 0.35)]
    foot = c + s * np.array([0.0, 1.2])
    pts = _rotate([c + s * np.array(p) for p in hook], foot, tilt)
    d = (f"M{pts[0][0]:.2f} {pts[0][1]:.2f}"
         + "".join(f"C{a[0]:.2f} {a[1]:.2f} {b[0]:.2f} {b[1]:.2f} {e[0]:.2f} {e[1]:.2f}"
                   for a, b, e in (pts[1:4], pts[4:7])))
    dot = _rotate([c + s * np.array([0.0, 0.95])], foot, tilt)[0]
    markup = (_stroke(d, MARK_BLUE, 0.45 * r)
              + f'<path d="{_circle_d(dot[0], dot[1], 0.28 * s)}" fill="{MARK_BLUE}"/>')
    return _mark_part("question", canvas, z, markup, foot)


# ---------------------------------------------------------------- scared
FEAR_SHADE = "#7B5CC9"


def _sample_polygon(subpath, per_curve=8):
    """Points along a closed bezier subpath (per vertex [vertex, in handle, out handle])."""
    t = np.linspace(0, 1, per_curve, endpoint=False)[:, None]
    v = bezier_points(subpath)
    pts = []
    for a, b in zip(v, np.roll(v, -1, axis=0)):
        p0, p1, p2, p3 = a[0], a[2], b[1], b[0]
        pts.append((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3)
    return np.concatenate(pts)


def _clip_above(poly, y_cut):
    """Sutherland-Hodgman: the part of a polygon with y <= y_cut."""
    out = []
    for a, b in zip(poly, np.roll(poly, -1, axis=0)):
        a_in, b_in = a[1] <= y_cut, b[1] <= y_cut
        if a_in:
            out.append(a)
        if a_in != b_in:
            t = (y_cut - a[1]) / (b[1] - a[1])
            out.append(a + t * (b - a))
    return np.array(out)


def fear_shade_part(face, eye, r, bands=10, alpha=0.07, top=-1.2, bottom=1.0):
    """Fear draining the color from the upper face: the face outline cut off at
    a stack of heights from `top` to `bottom` eye radii around the eye center,
    each a faint purple layer — so the shade is strongest at the top and fades
    out by the bottom of the eyes (a gradient from flat fills). In front of the
    face, behind everything on it."""
    subs = [b for p in load_svg_paths(ROOT / face["svg"]) for b in p["subpaths"]]
    outline = max((_sample_polygon(b) for b in subs), key=lambda q: np.ptp(q[:, 0]) * np.ptp(q[:, 1]))
    eye_y = np.mean([c[1] for c, _ in eye_circles(eye)]) + eye["y"] - face["y"]
    markup = ""
    for y_cut in np.linspace(eye_y + top * r, eye_y + bottom * r, bands):
        band = _clip_above(outline, y_cut)
        if len(band) >= 3:  # one path per layer: subpaths of one path would not stack
            markup += f'<path d="{_poly_d(band)}Z" fill="{FEAR_SHADE}" fill-opacity="{alpha}"/>'
    return write_part("fear_shade", face, markup, "head", (0, 0))


# ---------------------------------------------------------------- tired
def drool_part(mouth, r, shape, u=0.6, length=1.05, lip=0.11, strand=0.06, bead=0.15):
    """Drool dribbling from the lower lip of the sagging mouth (`shape`, the tired
    "yawn" fully open), right of the middle at `u` (-1..1 across the mouth): it
    leaves the lip a little wide (`lip` eye radii, half width), thins to a
    strand (`strand`), curves slightly outward and ends in a small bead
    (`bead` radius) with a white glint. Pivot on the lip so scale-y lets it run
    down from there."""
    x0, y0, x1, y1 = mouth_bbox(load_svg_paths(ROOT / mouth["svg"]))
    cx, hw = (x0 + x1) / 2, (x1 - x0) / 2
    _, bottom = shape.edges(np.array(u), y0, y1 - y0)
    ax, ay = cx + u * hw * shape.wb, float(bottom) - 0.08 * r  # just on the lip, not below it
    L, R = length * r, bead * r
    t = np.linspace(0, 0.86, 12)
    center = np.stack([ax + 0.1 * r * t ** 2, ay + L * t], axis=1)
    half = strand * r + (lip - strand) * r * (1 - t / 0.86) ** 3
    bx, by = ax + 0.1 * r, ay + L
    arc = [(bx + R * np.cos(a), by + R * np.sin(a)) for a in np.radians(np.linspace(-65, 245, 16))]
    pts = [tuple(p) for p in center + np.stack([half, 0 * half], axis=1)] + arc \
        + [tuple(p) for p in (center - np.stack([half, 0 * half], axis=1))[::-1]]
    d = f"M{pts[0][0]:.2f} {pts[0][1]:.2f}" + _catmull(pts + [pts[0]]) + "Z"
    markup = (f'<path d="{d}" fill="{DROOL_FILL}"/>'
              f'<path d="{_circle_d(bx - 0.35 * R, by - 0.2 * R, 0.3 * R)}" fill="#FFFFFF"/>')
    return write_part("drool", mouth, markup, "drool", (mouth["x"] + ax, mouth["y"] + ay))


SIGH_FILL, SIGH_EDGE = "#FFFFFF", "#C9D3DF"


def sigh_part(mouth, r, size=0.8):
    """A sigh: a small puff of breath (three overlapping round lobes) coming out of
    the middle of the mouth, white with a thin gray-blue edge. Own bone (under the
    mouth's, so it follows the mouth) pivoting at the mouth's center, so the
    motion can blow it out from there."""
    x0, y0, x1, y1 = mouth_bbox(load_svg_paths(ROOT / mouth["svg"]))
    ax, ay = (x0 + x1) / 2, (y0 + y1) / 2
    s = size * r
    cx, cy = ax, ay + 0.55 * s  # right under the middle of the mouth: it comes out of it
    lobes = [(cx - 0.55 * s, cy + 0.1 * s, 0.55 * s), (cx + 0.1 * s, cy - 0.25 * s, 0.7 * s),
             (cx + 0.6 * s, cy + 0.2 * s, 0.5 * s)]
    markup = "".join(f'<path d="{_circle_d(x, y, rad)}" fill="{SIGH_EDGE}"/>' for x, y, rad in lobes)
    edge = 0.1 * s
    markup += "".join(f'<path d="{_circle_d(x, y, rad - edge)}" fill="{SIGH_FILL}"/>' for x, y, rad in lobes)
    return write_part("sigh", mouth, markup, "sigh", (mouth["x"] + ax, mouth["y"] + ay))


# ---------------------------------------------------------------- mouth
TONGUE_FILL = "#F2545E"


def tongue_part(mouth, shapes):
    """A tongue dome on the bottom of the open mouth (reference: lighter red
    under a darker inside). It morphs with the mouth — one target per mouth
    shape, same names — and is a speck at rest, so it needs no opacity keys.
    Returns (part, morph targets)."""
    paths = load_svg_paths(ROOT / mouth["svg"])

    def points(pts):
        return [[bezier_points(b) for b in parse_d(tongue_d(pts))]]

    rest_pts = tongue_points(paths, None)
    rest = points(rest_pts)
    part = write_part("tongue", mouth, f'<path d="{tongue_d(rest_pts)}" fill="{TONGUE_FILL}"/>', "mouth", (0, 0))
    part["hidden"] = False
    return part, {name: (rest, points(tongue_points(paths, shape))) for name, shape in shapes.items()}


TEETH_FILL = "#F8F8F8"  # faceexpression001's teeth


def teeth_part(mouth, shapes):
    """Upper teeth for a face drawn without them (faceexpression002): two teeth under the top of
    the open mouth. Named "teeth" like drawn teeth, so the motions that hide the teeth (closed
    mouths) hide these too; they morph with the mouth and are a speck at rest.
    Returns (part, morph targets)."""
    paths = load_svg_paths(ROOT / mouth["svg"])

    def points(pts):
        return [[bezier_points(b) for b in parse_d(tongue_d(pts))]]

    rest_pts = teeth_points(paths, None)
    rest = points(rest_pts)
    part = write_part("teeth", mouth, f'<path d="{tongue_d(rest_pts)}" fill="{TEETH_FILL}"/>', "mouth", (0, 0))
    part["hidden"] = False
    return part, {name: (rest, points(teeth_points(paths, shape))) for name, shape in shapes.items()}


# ---------------------------------------------------------------- new expressions
STAR_YELLOW, HEART_PINK, SWIRL_WHITE = "#FFC928", "#FF6F91", "#FFFFFF"  # the swirl's disc


def _star_d(cx, cy, outer, inner_ratio=0.45, rot=-90.0):
    pts = []
    for k in range(10):
        a = np.radians(rot + 36 * k)
        rad = outer if k % 2 == 0 else outer * inner_ratio
        pts.append((cx + rad * np.cos(a), cy + rad * np.sin(a)))
    return _poly_d(pts) + "Z"


def _heart_d(cx, cy, s):
    """Heart with its point down, about 2s wide and 2s tall, centered."""
    p = lambda x, y: f"{cx + x * s:.2f} {cy + y * s:.2f}"
    return (f"M{p(0, 0.95)}C{p(-0.6, 0.5)} {p(-1.05, 0.05)} {p(-1.0, -0.4)}"
            f"C{p(-0.95, -0.9)} {p(-0.25, -1.0)} {p(0, -0.5)}"
            f"C{p(0.25, -1.0)} {p(0.95, -0.9)} {p(1.0, -0.4)}"
            f"C{p(1.05, 0.05)} {p(0.6, 0.5)} {p(0, 0.95)}Z")


THANKS_HEART_SIZE = 1.6   # the heart's half width in hand radii (1.15 was small)
THANKS_HEART_PAST = 0.55  # its middle this far past the fingertips (heart sizes): its edge just over them


def thanks_heart_part(canvas, z, at, toward, size, pid="thanks_heart"):
    """A pink heart at the fingertips of the hand laid on the chest (thanks), drawn topmost, just covering them:
    flat, one fill and no outline (as the art is drawn). `at`: the middle of the hand where it lands, `toward`: the
    way the fingers point (a unit vector; zero: the heart right at `at`), `size`: the hand's radius. Pivot at its
    middle, so it pops there."""
    s = THANKS_HEART_SIZE * size
    c = np.asarray(at, float) + np.asarray(toward, float) * (size + THANKS_HEART_PAST * s)
    markup = f'<path d="{_heart_d(c[0], c[1], s)}" fill="{HEART_PINK}"/>'
    return _mark_part(pid, canvas, z, markup, c)


BEAT_GLOW = ((1.0, 0.24), (0.78, 0.3), (0.56, 0.36), (0.34, 0.42))  # (size, opacity) of the stacked hearts


def heartbeat_center(torso_x, torso_half, top, bottom):
    """Where the heart beats on the chest (heartbeat_part): on the heart's side, just under the armpits."""
    return (torso_x + 0.3 * torso_half, top + 0.12 * (bottom - top))


def heartbeat_part(canvas, z, torso_x, torso_half, top, bottom):
    """A soft pink heart glowing on the chest, on the heart's side (screen right of the middle): no line, hearts of
    one pink stacked faint (BEAT_GLOW, as the soft blush and dark circles), deepest in the middle and fading out to
    its edge. The expect motion beats it (두-근). Pivot at its center."""
    c = heartbeat_center(torso_x, torso_half, top, bottom)
    size = 0.85 * torso_half  # the heart about twice as wide (_heart_d): nearly the body's width
    markup = "".join(f'<path d="{_heart_d(c[0], c[1], k * size)}" fill="{HEART_PINK}" fill-opacity="{a}"/>'
                     for k, a in BEAT_GLOW)
    return _mark_part("heartbeat", canvas, z, markup, c)


def _spiral_pts(cx, cy, radius, turns=2.5, n=60, start=0.0):
    t = np.linspace(0, 1, n)
    a = start + 2 * np.pi * turns * t
    rad = radius * (0.08 + 0.92 * t)
    return [(cx + q * np.cos(b), cy + q * np.sin(b)) for q, b in zip(rad, a)]


def spiral_eye_part(pid, eye, pupil, index, stroke=0.14):
    """A dizzy spiral over one eye, in the pupil color (behind the lens, so it
    is tinted like the eye). Own bone at the eye center so it can spin in place. Sized to fit the eye."""
    (cx, cy), r = eye_fit_circles(eye)[index]
    color = first_fill(ROOT / pupil["svg"]) if pupil else "black"
    pts = _spiral_pts(cx, cy, 0.78 * r)
    d = f"M{pts[0][0]:.2f} {pts[0][1]:.2f}" + _catmull(pts)
    return write_part(pid, eye, _stroke(d, color, stroke * r), pid, (cx + eye["x"], cy + eye["y"]))


def heart_eyes_part(eye, pid="heart_eyes", size=0.62, grow=1.3, opacity=1.0):
    """A pink heart on each eye. Morph target "beat" enlarges each heart in
    place by `grow` (a bone scale would pull them together). With a lower
    `opacity` and a bigger `grow` the same hearts make the afterimage that
    spreads out on a beat. Sized to fit the eyes. Returns (part, morph targets)."""
    circles = eye_fit_circles(eye)

    def d(k):
        return "".join(_heart_d(cx, cy + 0.05 * r, size * k * r) for (cx, cy), r in circles)

    def points(dd):
        return [[bezier_points(b) for b in parse_d(dd)]]

    markup = f'<path d="{d(1.0)}" fill="{HEART_PINK}" fill-opacity="{opacity}"/>'
    part = write_part(pid, eye, markup, "head", (0, 0))
    return part, {"beat": (points(d(1.0)), points(d(grow)))}


def wink_lid_part(eye, face):
    """The wink's lid: shaped like the eyelids (LID_SHAPES["wink"]: only the screen-right
    eye shuts) but in the face color, so the shut eye is plain skin under the "^" and
    no eyelid shows. Returns (part, morph targets {"wink": ...})."""
    circles, outlines = eye_circles(eye), eye_outlines(eye)
    skin = first_fill(ROOT / face["svg"])
    # a little larger than the eyelids, so a lid over the shut eye leaves no edge
    rest_d = _lid_ds(circles, _lid_heights(circles, (LID_REST, LID_REST)), outlines, WINK_LID_GROW)
    part = write_part("wink_lid", eye, f'<path d="{rest_d}" fill="{skin}" data-color="face"/>', "head",
                      world_center(eye, circles))

    def points(d):
        return [[bezier_points(b) for b in parse_d(d)]]

    return part, {"wink": (points(rest_d),
                           points(_lid_ds(circles, _lid_heights(circles, LID_SHAPES["wink"]), outlines,
                                          WINK_LID_GROW)))}


# the cheeks pushing up under smiling eyes (a real smile's lower lids): the eye below an edge rising
# from the eye's bottom, its middle higher than its ends, so the eye left above it is a smiling crescent.
# (height of the edge's ends, how far its middle rises), in eye radii below the eye's center
LOWER_LID_REST = (1.25, 0.0)   # below the eye: nothing covered
LOWER_LID_SMILE = (0.5, 0.45)  # a smiling eye: the lower third or so covered, the edge arched up


def _lower_lid_ds(circles, shape, outlines, grow):
    d = ""
    height, rise = shape
    for ((cx, cy), r), outline in zip(circles, outlines):
        xs, grown = _across(outline, grow, LID_POINTS)
        top, bottom = profile(grown, xs)
        bump = np.clip(1 - ((xs - cx) / (1.1 * r)) ** 2, 0, None)
        edge = cy + r * (height - rise * bump)
        # a hair above the bottom at least: equal points would be dropped as zero-length edges
        high = np.clip(edge, top - 0.01, bottom - 0.01)
        pts = list(zip(xs, high)) + list(zip(xs[::-1], bottom[::-1]))
        d += "M" + "L".join(f"{x:.3f} {y:.3f}" for x, y in pts) + "Z"
    return d


def lower_lids_part(eye, face, grow=None):
    """The lower lids of a smiling eye, in the face color (the cheek pushing up): the eye narrows from
    below into a crescent, as a real smile's do, instead of squashing. Behind the upper lids, over the
    pupils. Returns (part, morph targets {"smile": ...})."""
    circles, outlines = eye_circles(eye), eye_outlines(eye)
    skin = first_fill(ROOT / face["svg"])
    grow = grow or LID_RADIUS
    rest_d = _lower_lid_ds(circles, LOWER_LID_REST, outlines, grow)
    part = write_part("lower_lids", eye, f'<path d="{rest_d}" fill="{skin}" data-color="face"/>', "eyes",
                      world_center(eye, circles))

    def points(d):
        return [[bezier_points(b) for b in parse_d(d)]]

    return part, {"smile": (points(rest_d), points(_lower_lid_ds(circles, LOWER_LID_SMILE, outlines, grow)))}


def wink_arc_part(eye, face, pupil, index=-1, width=0.62, rise=0.45, stroke=0.24):
    """A closed "^" eye for a wink, over eye `index` (screen right by default),
    drawn over the eyelid that shuts that eye."""
    (cx, cy), r = eye_circles(eye)[index]
    color = first_fill(ROOT / pupil["svg"]) if pupil else "black"
    w, h = width * r, rise * r
    d = (f"M{cx - w:.2f} {cy + 0.12 * r:.2f}C{cx - 0.55 * w:.2f} {cy - h:.2f} "
         f"{cx + 0.55 * w:.2f} {cy - h:.2f} {cx + w:.2f} {cy + 0.12 * r:.2f}")
    return write_part("wink_arc", eye, _stroke(d, color, stroke * r), "head", (0, 0))


def sparkle_part(canvas, z, corner, r):
    """A yellow star twinkling beside the head (wink). Pivot at its center."""
    c = (corner[0] + 1.5 * r, corner[1] + 0.1 * r)
    d = _star_d(*c, 1.2 * r)
    markup = f'<path d="{d}" fill="{STAR_YELLOW}" stroke="{STAR_YELLOW}" stroke-width="{0.18 * r:.2f}" ' \
             f'stroke-linejoin="round"/>'
    return _mark_part("sparkle", canvas, z, markup, c)


TWINKLES = (("twinkle_a", -0.55, -0.35, 1.0), ("twinkle_b", 0.75, 0.05, 0.55), ("twinkle_c", 0.1, 0.8, 0.7))
# (part, x, y in eye radii from the marks' spot, size): a big one up left, a small one right, a middle one below


def _twinkle_d(cx, cy, s):
    """A four-pointed twinkle: points up, right, down and left (taller than wide), the sides curving in."""
    top, bottom, side, pinch = (cx, cy - s), (cx, cy + s), 0.72 * s, 0.14 * s
    p = lambda x, y: f"{x:.2f} {y:.2f}"  # noqa: E731
    return (f"M{p(*top)}Q{p(cx + pinch, cy - pinch)} {p(cx + side, cy)}Q{p(cx + pinch, cy + pinch)} {p(*bottom)}"
            f"Q{p(cx - pinch, cy + pinch)} {p(cx - side, cy)}Q{p(cx - pinch, cy - pinch)} {p(*top)}Z")


def twinkle_parts(canvas, z, spot, r):
    """Three yellow twinkles by the head, on the marks' spot (TWINKLES): flat, one fill and no outline (3.7), each a
    part of its own so they pop and twinkle one after another (motions.twinkles). Pivots: their middles."""
    parts = []
    for pid, dx, dy, size in TWINKLES:
        c = (spot[0] + dx * r, spot[1] + dy * r)
        parts.append(_mark_part(pid, canvas, z, f'<path d="{_twinkle_d(*c, size * r)}" fill="{STAR_YELLOW}"/>', c))
    return parts


def wink_star_part(eye, canvas, index=-1):
    """A small yellow star by the outer corner of the winking eye (screen right by default); the wink pops it
    out there and flings it off outward. Pivot at its center."""
    (cx, cy), r = eye_circles(eye)[index]
    c = (eye["x"] + cx + 1.5 * r, eye["y"] + cy - 0.8 * r)
    d = _star_d(*c, 0.7 * r)
    markup = f'<path d="{d}" fill="{STAR_YELLOW}" stroke="{STAR_YELLOW}" stroke-width="{0.14 * r:.2f}" ' \
             f'stroke-linejoin="round"/>'
    return _mark_part("wink_star", canvas, eye["z"], markup, c)


def orbit_star_part(pid, canvas, z, center, r):
    """A small yellow star drawn at `center` (the orbit center over the head);
    the motion moves it around its orbit. Pivot at the center."""
    d = _star_d(*center, 0.95 * r)
    markup = f'<path d="{d}" fill="{STAR_YELLOW}" stroke="{STAR_YELLOW}" stroke-width="{0.16 * r:.2f}" ' \
             f'stroke-linejoin="round"/>'
    return _mark_part(pid, canvas, z, markup, center)


CONFETTI_COLORS = ("#FF7A59", "#FFC93C", "#3FA9F5", "#FF77C8", "#4CC76A", "#8E6CF0", "#F2463A")
CONFETTI_COUNT = 32
CONFETTI_FRONT = (0.3, 0.7)  # pieces this far to the sides (share of the canvas) fall in front; the ones
# over the middle fall behind the avatar, so none crosses the face


def confetti_layout(i):
    """(x, y) share of the canvas a piece is drawn at (a 2D low-discrepancy sequence: even, never in a row), its
    color, its tilt and whether it falls in front."""
    x = 0.04 + 0.92 * ((0.13 + i * 0.7548777) % 1.0)
    y = -0.04 + 0.55 * ((0.41 + i * 0.5698403) % 1.0)
    return x, y, CONFETTI_COLORS[(3 * i) % len(CONFETTI_COLORS)], (37 * i) % 180 - 90, \
        not CONFETTI_FRONT[0] < x < CONFETTI_FRONT[1]


def confetti_parts(canvas, z, r):
    """Paper confetti (celebrate): small colored slips across the top of the canvas, one part and bone each
    (confetti00, ...), pivot at its center; the motion bursts them out and lets them flutter down."""
    parts = []
    for i in range(CONFETTI_COUNT):
        x, y, color, tilt, _ = confetti_layout(i)
        c = (x * canvas[0], y * canvas[1])
        w, h = (0.8 + 0.15 * (i % 3) / 2) * r, 0.45 * r
        corners = _rotate([(c[0] - w / 2, c[1] - h / 2), (c[0] + w / 2, c[1] - h / 2), (c[0] + w / 2, c[1] + h / 2),
                           (c[0] - w / 2, c[1] + h / 2)], c, tilt)
        parts.append(_mark_part(f"confetti{i:02d}", canvas, z, f'<path d="{_poly_d(corners)}Z" fill="{color}"/>', c))
    return parts


SWIRL_DISC_ALPHA = 0.7  # the swirl's white disc, a little see-through (the hair's color through it: less of a sticker)


def swirl_part(canvas, z, corner, r, size=1.35):
    """A black swirl on a see-through white disc over the head (bored), `size` times the base swirl (0.9 eye
    radii). One color alone did not show over every hair (light gray and white went into white and yellow hair,
    black into black hair): black on the disc shows over any hair, hat or background, with no color picked by the
    hair. No tail (it stuck out of the disc). Pivot at the spiral's center."""
    k = size * r
    c = (corner[0] + 1.3 * r + 0.3 * (k - r), corner[1] + 0.3 * r - 0.2 * (k - r))
    pts = _spiral_pts(*c, 0.9 * k, turns=2.2, start=np.pi)[::-1]
    d = f"M{pts[0][0]:.2f} {pts[0][1]:.2f}" + _catmull(pts)
    disc = f'<path d="{_circle_d(c[0], c[1], 1.05 * k)}" fill="{SWIRL_WHITE}" fill-opacity="{SWIRL_DISC_ALPHA}"/>'
    return _mark_part("swirl", canvas, z, disc + _stroke(d, "#000000", 0.16 * k), c)
