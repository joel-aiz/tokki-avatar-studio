"""Parts that the assets do not have but expressions need, generated from the
geometry of existing parts: happy "^ ^" eye arcs, eyelids, dark circles,
welling tears, falling tear drops, a sweat drop, heart eyes, spiral eyes,
a bored scribble, dizzy stars, a tongue. Effects are flat fills
without outlines, like the avatar art.

Each generated part is written to build/generated/<id>.svg (so exporters treat
it like any other part) and is hidden (opacity 0) unless a motion shows it.
Sizes are relative to the eye radius, so they follow the character's scale.
"""
from pathlib import Path

import numpy as np

from svg_to_lottie import bezier_points, load_svg_paths, parse_d

ROOT = Path(__file__).resolve().parent.parent
GEN_DIR = ROOT / "build" / "generated"

TEAR_FILL, SWEAT_FILL = "#86C3F0", "#9FD6FA"  # flat fills, no outlines (matches the art)

# lid bottom edge per expression: (outer, inner) height relative to the eye
# center, in eye radii (negative = above the center)
LID_SHAPES = {
    "tired": (0.75, 0.75),    # flat, almost shut (droopy = partial weight)
    "angry": (-0.85, -0.05),  # inner corner down
    "sad": (-0.10, -0.80),    # outer corner down
    "bored": (-0.05, -0.2),   # half shut, almost flat
}
LID_REST = -1.05              # just above the eye: nothing covered
LID_LINE_RADIUS = 0.9         # the lid line stays within this fraction of the eye radius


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


def write_part(pid, base, markup, bone, pivot, role="generated"):
    """Write <pid>.svg in `base`'s local frame and return a scene part dict."""
    GEN_DIR.mkdir(parents=True, exist_ok=True)
    w, h = base["width"], base["height"]
    path = GEN_DIR / f"{pid}.svg"
    path.write_text(f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" '
                    f'xmlns="http://www.w3.org/2000/svg">{markup}</svg>')
    return {"id": pid, "name": pid, "z": base["z"], "x": base["x"], "y": base["y"], "width": w, "height": h,
            "svg": str(path.relative_to(ROOT)), "bone": bone, "role": role, "hidden": True,
            "pivot": np.asarray(pivot, float)}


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


def _lid_ds(circles, heights):
    """d strings for (skin plate, lid line) given per-eye (left y, right y) of the bottom edge."""
    fill_d, line_d = "", ""
    for ((cx, cy), r), (yl, yr) in zip(circles, heights):
        top = cy - r - 6
        x0, x1 = cx - 1.15 * r, cx + 1.15 * r
        fill_d += f"M{x0:.2f} {top:.2f}L{x1:.2f} {top:.2f}L{x1:.2f} {yr:.2f}L{x0:.2f} {yl:.2f}Z"
        (lx0, ly0), (lx1, ly1) = _chord((cx, cy), LID_LINE_RADIUS * r, (x0, yl), (x1, yr))
        line_d += f"M{lx0:.2f} {ly0:.2f}L{lx1:.2f} {ly1:.2f}"
    return fill_d, line_d


def _chord(center, radius, a, b):
    """Where the line a-b crosses the circle; a zero-length chord at the circle's
    nearest point if it misses. The lid line runs along this chord, so it stays
    inside the eye (and the lens) — also for any blend between two lid shapes,
    because the circle is convex."""
    c, a, b = np.asarray(center, float), np.asarray(a, float), np.asarray(b, float)
    d = b - a
    f = a - c
    A, B, C = d @ d, 2 * f @ d, f @ f - radius ** 2
    disc = B * B - 4 * A * C
    if disc <= 0:
        t = -B / (2 * A)
        closest = a + t * d
        n = (closest - c) / max(np.linalg.norm(closest - c), 1e-9)
        p = c + radius * n
        # keep a tiny length: a zero-length segment would be dropped by the path parser
        # and the rest/target shapes would no longer have the same vertices
        u = d / np.linalg.norm(d)
        return p - 0.05 * u, p + 0.05 * u
    s = np.sqrt(disc)
    return a + (-B - s) / (2 * A) * d, a + (-B + s) / (2 * A) * d


def _lid_heights(circles, outer_inner):
    """Per-eye (left y, right y). The inner corner faces the other eye."""
    outer, inner = outer_inner
    out = []
    for i, ((cx, cy), r) in enumerate(circles):
        left_is_outer = i == 0  # the screen-left eye has its outer corner on the left
        yl = cy + r * (outer if left_is_outer else inner)
        yr = cy + r * (inner if left_is_outer else outer)
        out.append((yl, yr))
    return out


def lids_part(eye, face, pupil):
    """Skin-colored eyelid plates over the eye whites (behind the lenses, so the
    tint matches the face around them) plus a lid line in the pupil color.
    Returns (part, morph targets {name: (rest, target)})."""
    circles = eye_circles(eye)
    skin = first_fill(ROOT / face["svg"])
    line = first_fill(ROOT / pupil["svg"]) if pupil else "black"
    r_mean = float(np.mean([r for _, r in circles]))
    rest_fill, rest_line = _lid_ds(circles, _lid_heights(circles, (LID_REST, LID_REST)))
    markup = (f'<path d="{rest_fill}" fill="{skin}"/>'
              f'<path d="{rest_line}" stroke="{line}" stroke-width="{0.12 * r_mean:.2f}" '
              f'stroke-linecap="round"/>')
    part = write_part("lids", eye, markup, "head", world_center(eye, circles))

    def points(fill_d, line_d):
        return [[bezier_points(b) for b in parse_d(fill_d)], [bezier_points(b) for b in parse_d(line_d)]]

    rest = points(rest_fill, rest_line)
    targets = {name: (rest, points(*_lid_ds(circles, _lid_heights(circles, shape))))
               for name, shape in LID_SHAPES.items()}
    return part, targets


def _drop_d(tx, ty, w, h):
    """Teardrop with the tip up, centered at (tx, ty)."""
    return (f"M{tx:.2f} {ty - h:.2f}C{tx + w:.2f} {ty - 0.2 * h:.2f} {tx + w:.2f} {ty + 0.5 * h:.2f} "
            f"{tx:.2f} {ty + 0.5 * h:.2f}C{tx - w:.2f} {ty + 0.5 * h:.2f} {tx - w:.2f} {ty - 0.2 * h:.2f} "
            f"{tx:.2f} {ty - h:.2f}Z")


SWEAT_SIZE = (0.42, 0.8)  # half-width, height of the sweat drop (eye radii); tear drops reuse it


def sweat_part(eye):
    """A big sweat drop at the temple beside the screen-right eye."""
    circles = eye_circles(eye)
    (cx, cy), r = circles[-1]
    tx, ty = cx + 2.3 * r, cy - 1.2 * r
    markup = f'<path d="{_drop_d(tx, ty, SWEAT_SIZE[0] * r, SWEAT_SIZE[1] * r)}" fill="{SWEAT_FILL}"/>'
    return write_part("sweat", eye, markup, "sweat", np.array([tx, ty]) + np.array([eye["x"], eye["y"]]))


# ---------------------------------------------------------------- crying
TEAR_EDGE = "#FFFFFF"  # shine line on the welling tears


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


DROP_SPILL = (0.62, 0.78)  # where a drop leaves the pool: outward, down from the eye center (eye radii)


def drops_part(eye, face_mask, index):
    """A tear drop — the sweat drop of sweat_part (same shape, size and color) —
    that spills from the outer lower rim of one eye's welling tears (pool_part,
    drawn in front so the drop comes out of it) and runs down the cheek.
    Morph target "fall" moves it down to the lowest spot where it
    still sits inside the face outline; the bone pivots at the tip so scaling it
    up makes the drop swell out of the pool. index 0 = screen-left eye.
    Returns (part, morph targets)."""
    (cx, cy), r = eye_circles(eye)[index]
    side = -1 if index == 0 else 1
    x, tip = cx + side * DROP_SPILL[0] * r, cy + DROP_SPILL[1] * r
    w, h = SWEAT_SIZE[0] * r, SWEAT_SIZE[1] * r
    # lowest face pixel under every column the drop covers; the drop stays above it
    wx = x + eye["x"]
    cols = np.arange(int(np.floor(wx - w)), int(np.ceil(wx + w)) + 1)
    chin = min(np.flatnonzero(face_mask[:, c]).max() for c in cols) - eye["y"]
    low_tip = chin - 4 - 1.5 * h  # the drop spans tip .. tip + 1.5 h

    def drop(tip_y):
        return _drop_d(x, tip_y + h, w, h)  # _drop_d is centered 1 h below the tip

    pid = f"tear_drop_{index}"
    part = write_part(pid, eye, f'<path d="{drop(tip)}" fill="{SWEAT_FILL}"/>', pid,
                      (eye["x"] + x, eye["y"] + tip))
    points = lambda d: [[bezier_points(b) for b in parse_d(d)]]
    return part, {"fall": (points(drop(tip)), points(drop(low_tip)))}


POOL_LEVEL, POOL_WAVE, POOL_OPACITY = 0.25, 0.07, 0.85  # eye radii below the center; wave amp; fill


def _pool_ds(circles, phase, samples=9):
    """d strings (water, shine line) for tears welling up on the lower rim of each
    eye: the eye's bottom arc closed by a wavy water line. The wave fades to 0 at
    the ends so they stay on the eye edge."""
    water, shine = "", ""
    for (cx, cy), r in circles:
        rr, h = 0.97 * r, POOL_LEVEL * r
        w = np.sqrt(rr * rr - h * h)
        xs = np.linspace(cx - w, cx + w, samples)
        u = (xs - cx) / w
        ys = cy + h + POOL_WAVE * r * (1 - u * u) * np.sin(2.5 * np.pi * u + phase)
        top = np.c_[xs, ys]
        a0, a1 = np.arcsin(h / rr), np.pi - np.arcsin(h / rr)
        arc = np.c_[cx + rr * np.cos(np.linspace(a0, a1, samples)), cy + rr * np.sin(np.linspace(a0, a1, samples))]
        water += f"M{top[0][0]:.2f} {top[0][1]:.2f}" + _catmull(top) + _catmull(arc) + "Z"
        line = top[2:samples - 2] + np.array([0, 0.14 * r])  # just under the water line
        shine += f"M{line[0][0]:.2f} {line[0][1]:.2f}" + _catmull(line)
    return water, shine


def pool_part(eye):
    """Tears welling up in the lower half of each eye, in front of the glasses like
    the drops (same untinted color; the drops come out from behind it), with a
    white shine under the water line. Slightly see-through so the pupils show.
    Morph target "wobble" shifts the water line's wave; the bone pivots on the
    eyes' bottom so scale-y fills them upward. Returns (part, morph targets)."""
    circles = eye_circles(eye)
    r_mean = float(np.mean([r for _, r in circles]))

    def markup_ds(phase):
        return _pool_ds(circles, phase)

    water, shine = markup_ds(0)
    markup = (f'<path d="{water}" fill="{TEAR_FILL}" fill-opacity="{POOL_OPACITY}"/>'
              f'<path d="{shine}" stroke="{TEAR_EDGE}" stroke-width="{0.09 * r_mean:.2f}" stroke-linecap="round"/>')
    bottom = max(cy + r for (cx, cy), r in circles)
    pivot = world_center(eye, circles)[0], bottom + eye["y"]
    part = write_part("tear_pool", eye, markup, "tear_pool", pivot)

    def points(ds):
        return [[bezier_points(b) for b in parse_d(dd)] for dd in ds]

    return part, {"wobble": (points(markup_ds(0)), points(markup_ds(np.pi)))}


def _circle_d(x, y, r):
    """Circle from four cubics (arcs would not survive the Lottie conversion)."""
    k = 0.5523 * r
    return (f"M{x:.2f} {y - r:.2f}C{x + k:.2f} {y - r:.2f} {x + r:.2f} {y - k:.2f} {x + r:.2f} {y:.2f}"
            f"C{x + r:.2f} {y + k:.2f} {x + k:.2f} {y + r:.2f} {x:.2f} {y + r:.2f}"
            f"C{x - k:.2f} {y + r:.2f} {x - r:.2f} {y + k:.2f} {x - r:.2f} {y:.2f}"
            f"C{x - r:.2f} {y - k:.2f} {x - k:.2f} {y - r:.2f} {x:.2f} {y - r:.2f}Z")


def shine_part(pupil):
    """Glossy teary eyes: a big and a small white highlight on each pupil."""
    d = ""
    for (cx, cy), r in eye_circles(pupil):
        for dx, dy, k in ((-0.32, -0.36, 0.34), (0.38, 0.28, 0.15)):
            d += _circle_d(cx + dx * r, cy + dy * r, k * r)
    return write_part("tear_shine", pupil, f'<path d="{d}" fill="white"/>', "pupils", (0, 0))


# ---------------------------------------------------------------- in love
HEART_FILL = "#F0305E"                   # deep enough to read on the red lens too
HEART_EYE_SIZE = 0.78                    # heart half-width (eye radii)


def _heart_d(x, y, s):
    """Heart of half-width s, centered at (x, y): two round lobes, point down."""
    y -= 0.07 * s
    pts = [(x, y - 0.3 * s),
           (x - 0.1 * s, y - 0.8 * s), (x - s, y - 0.85 * s), (x - s, y - 0.2 * s),
           (x - s, y + 0.3 * s), (x - 0.4 * s, y + 0.55 * s), (x, y + 0.95 * s),
           (x + 0.4 * s, y + 0.55 * s), (x + s, y + 0.3 * s), (x + s, y - 0.2 * s),
           (x + s, y - 0.85 * s), (x + 0.1 * s, y - 0.8 * s), (x, y - 0.3 * s)]
    d = f"M{pts[0][0]:.2f} {pts[0][1]:.2f}"
    for i in range(1, len(pts), 3):
        d += "C" + " ".join(f"{px:.2f} {py:.2f}" for px, py in pts[i:i + 3])
    return d + "Z"


def _heart_markup(x, y, s):
    """A heart with a small white shine on its left lobe."""
    return (f'<path d="{_heart_d(x, y, s)}" fill="{HEART_FILL}"/>'
            f'<path d="{_circle_d(x - 0.5 * s, y - 0.4 * s, 0.18 * s)}" fill="white"/>')


def heart_eyes_parts(eye, pupil):
    """One heart per eye, over the pupil, in front of the glasses so the lenses do
    not tint it; each has its own bone pivoting on its center so it can beat in place."""
    r_eye = float(np.mean([r for _, r in eye_circles(eye)]))
    s = HEART_EYE_SIZE * r_eye
    parts = []
    for i, ((cx, cy), _) in enumerate(eye_circles(pupil)):
        pid = f"heart_eye_{i}"
        parts.append(write_part(pid, pupil, _heart_markup(cx, cy, s), pid, (pupil["x"] + cx, pupil["y"] + cy)))
    return parts


# ---------------------------------------------------------------- bored / dizzy
SCRIBBLE_STROKE = "#6B7BA0"
STAR_FILL = "#FFC934"  # warmer than the halo so the stars stand out against it
SPIRAL = (0.78, 2.4, 0.15)  # radius, turns, stroke width (eye radii)


def spiral_eyes_parts(eye, pupil):
    """One spiral per eye, centered in the eye, in the pupil color and behind the
    glasses (the lenses tint it like the pupils). Each has its own bone pivoting
    on its center so it can spin."""
    color = first_fill(ROOT / pupil["svg"]) if pupil else "black"
    R, turns, width = SPIRAL
    parts = []
    for i, ((cx, cy), r) in enumerate(eye_circles(eye)):
        t = np.linspace(0, 1, 40)
        a = 2 * np.pi * turns * t
        rad = r * R * (0.08 + 0.92 * t)
        pts = np.c_[cx + rad * np.cos(a), cy + rad * np.sin(a)]
        d = f"M{pts[0][0]:.2f} {pts[0][1]:.2f}" + _catmull(pts)
        pid = f"spiral_{i}"
        markup = (f'<path d="{d}" stroke="{color}" stroke-width="{width * r:.2f}" stroke-linecap="round" '
                  f'stroke-linejoin="round"/>')
        parts.append(write_part(pid, eye, markup, pid, (eye["x"] + cx, eye["y"] + cy)))
    return parts


def scribble_part(eye, anchor, canvas):
    """A gray coiled scribble floating beside the head (boredom), a loose coil
    that winds down and ends in a short tail. `anchor`: the world point it hangs
    around (right of the head item). Sizes from the eye radius."""
    r = float(np.mean([rr for _, rr in eye_circles(eye)]))
    ax, ay = anchor
    t = np.linspace(0, 1, 48)
    a = np.pi * (0.9 + 2 * 2.2 * t)
    rad = r * (0.95 - 0.45 * t)
    pts = np.c_[ax + 1.1 * rad * np.cos(a), ay + 1.6 * r * t + 0.55 * rad * np.sin(a)]
    tail = pts[-1] + np.array([-0.5 * r, 0.5 * r])
    d = f"M{pts[0][0]:.2f} {pts[0][1]:.2f}" + _catmull(np.vstack([pts, tail]))
    markup = (f'<path d="{d}" stroke="{SCRIBBLE_STROKE}" stroke-width="{0.16 * r:.2f}" stroke-linecap="round" '
              f'stroke-linejoin="round"/>')
    base = {"x": 0.0, "y": 0.0, "width": canvas[0], "height": canvas[1], "z": eye["z"]}
    return write_part("scribble", base, markup, "scribble", (ax, ay + 0.8 * r))


def _star_d(x, y, R, k=0.48):
    """Five-point star, point up, outer radius R."""
    pts = []
    for i in range(10):
        a = -np.pi / 2 + i * np.pi / 5
        rr = R if i % 2 == 0 else k * R
        pts.append((x + rr * np.cos(a), y + rr * np.sin(a)))
    return "M" + "L".join(f"{px:.2f} {py:.2f}" for px, py in pts) + "Z"


def star_parts(eye, center, canvas, n=2, color=STAR_FILL):
    """Stars for a dizzy orbit, all drawn at `center` (world; the halo's center):
    the motion moves each one around it. Rounded corners via a same-color stroke."""
    r = float(np.mean([rr for _, rr in eye_circles(eye)]))
    cx, cy = center
    base = {"x": 0.0, "y": 0.0, "width": canvas[0], "height": canvas[1], "z": eye["z"]}
    return [write_part(f"star_{i}", base,
                       f'<path d="{_star_d(cx, cy, 0.8 * r)}" fill="{color}" stroke="{color}" '
                       f'stroke-width="{0.12 * r:.2f}" stroke-linejoin="round"/>', f"star_{i}", (cx, cy))
            for i in range(n)]


DROOL_REST = (7.0, 2.6, 3.8, 0.0)     # hanging length, neck half-width, bulb radius, sideways bend (px)
DROOL_LONG = (20.0, 1.7, 5.0, 1.8)    # stretched by gravity just before the drop falls
DROOL_FLARE = (7.0, 3.0)              # spread along the lip toward the mouth's middle, toward the corner (px)


def _drool_ds(x, top, inside, shape):
    """d strings (drool, shine) for a strand hanging from (x, top + inside): a
    root hidden inside the mouth that spreads along the lip as it comes out
    (DROOL_FLARE: mostly toward the middle, following the lip's rise to the
    corner), a neck that thins and bends a little
    sideways, and a round bulb at the end with a shine. Same vertices for every
    shape, so shapes blend."""
    length, neck, rb, bend = shape
    root = top + inside                       # where it leaves the lip
    yb = root + length                        # bulb center
    xb = x + bend
    k = 0.7 * rb
    fl, fr = DROOL_FLARE
    pts = [(x - fl, top), (x - fl, root + 1.5), (x - 0.4 * fl - neck, root + 3.0),
           (x - neck - 0.4 * bend, root + 0.45 * length), (xb - 0.8 * neck - 0.3 * rb, yb - 1.2 * rb),
           (xb - rb, yb), (xb - k, yb + k), (xb, yb + rb), (xb + k, yb + k), (xb + rb, yb),
           (xb + 0.8 * neck + 0.3 * rb, yb - 1.2 * rb), (x + neck + 0.2 * bend, root + 0.45 * length),
           (x + 0.4 * fr + neck, root + 1.5), (x + fr, root - 0.5), (x + fr, top)]
    drool = f"M{pts[0][0]:.2f} {pts[0][1]:.2f}" + _catmull(pts) + "Z"
    return drool, _circle_d(xb - 0.4 * rb, yb - 0.25 * rb, 0.22 * rb)


def drool_part(mouth, corner, inside=6.0):
    """Drool at the mouth corner (mouth-local point on the lip edge), in the blue
    of the sweat and tear drops, drawn behind the mouth so its root is hidden.
    Morph target "drip" stretches it (thinner neck, heavier bulb) the way
    gravity pulls drool down; a separate drop part falls from the bulb.
    Returns (part, morph targets, drop part)."""
    x, y = corner
    top = y - inside
    rest = _drool_ds(x, top, inside, DROOL_REST)
    long = _drool_ds(x, top, inside, DROOL_LONG)
    markup = f'<path d="{rest[0]}" fill="{SWEAT_FILL}"/><path d="{rest[1]}" fill="white"/>'
    part = write_part("drool", mouth, markup, "drool", (mouth["x"] + x, mouth["y"] + y))

    length, _, rb, bend = DROOL_LONG
    bx, by = x + bend, y + length
    drop = write_part("drool_drop", mouth,
                      f'<path d="{_circle_d(bx, by, 0.9 * rb)}" fill="{SWEAT_FILL}"/>'
                      f'<path d="{_circle_d(bx - 0.35 * rb, by - 0.25 * rb, 0.2 * rb)}" fill="white"/>',
                      "drool_drop", (mouth["x"] + bx, mouth["y"] + by))

    def points(ds):
        return [[bezier_points(b) for b in parse_d(d)] for d in ds]

    return part, {"drip": (points(rest), points(long))}, drop


# ---------------------------------------------------------------- tired
DARK_CIRCLE_TINT, DARK_CIRCLE_AMOUNT = "#6B4A7A", 0.5


def _mix(a, b, amount):
    """Hex color `amount` of the way from a to b."""
    c = lambda h: np.array([int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], float)
    return "#" + "".join(f"{int(round(v)):02X}" for v in c(a) + amount * (c(b) - c(a)))


def dark_circles_part(eye, face, thickness=0.5, span=(-12.0, 192.0)):
    """Shadows wrapping the lower half of each eye: a band hugging the eye edge
    from one side, around the bottom, to the other (angles in degrees, y down,
    90 = bottom), thickest under the eye and tapering to the ends. It stays
    within `1 + thickness` eye radii, clear of the mouth below. Drawn in a darker,
    purplish skin color behind the eye whites (they cover the inner edge) and
    behind the lenses, so it is tinted like the face around it."""
    color = _mix(first_fill(ROOT / face["svg"]), DARK_CIRCLE_TINT, DARK_CIRCLE_AMOUNT)
    a0, a1 = np.radians(span[0]), np.radians(span[1])
    angles = np.linspace(a0, a1, 15)
    taper = np.sin(np.pi * (angles - a0) / (a1 - a0)) ** 0.7
    d = ""
    for (cx, cy), r in eye_circles(eye):
        inner_r = 0.95 * r  # just inside the eye edge: no gap, the eye white covers it
        outer = [(cx + (inner_r + thickness * r * k) * np.cos(a), cy + (inner_r + thickness * r * k) * np.sin(a))
                 for a, k in zip(angles, taper)]
        inner = [(cx + inner_r * np.cos(a), cy + inner_r * np.sin(a)) for a in angles[::-1]]
        d += f"M{outer[0][0]:.2f} {outer[0][1]:.2f}" + _catmull(outer) + _catmull(inner) + "Z"
    return write_part("dark_circles", eye, f'<path d="{d}" fill="{color}"/>', "head", (0, 0))


# ---------------------------------------------------------------- scared
GLOOM_FILL = "#3E4C8C"               # cool blue shade (the 😱 look)
GLOOM_FADE = (0.38, 0.66, 20, 0.045)  # fade from/to depth (face heights), steps, opacity per step


def _face_rows(face_mask, y0, y1, step=3):
    """Face outline (1 px inside) between rows y0..y1 as a closed polygon d."""
    def span(y):
        cols = np.flatnonzero(face_mask[int(round(y))])
        return cols.min() + 1, cols.max()
    rows = np.arange(y0, y1 + 0.01, step).tolist()
    if rows[-1] < y1:
        rows.append(y1)
    pts = [(span(y)[0], y) for y in rows] + [(span(y)[1], y) for y in rows[::-1]]
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z"


def gloom_part(face, face_mask):
    """Fright shade on the upper face (the 😱 look): a cool blue shade, darkest
    at the top, fading out above the cheeks. The exporters draw flat fills only,
    so the fade is stacked translucent bands of growing depth. Drawn right in
    front of the face (the cap, hair, glasses, blush, nose and mouth all cover
    it) and inside the face outline; shown by opacity only (scaling would push
    it past the outline)."""
    ys, xs = np.nonzero(face_mask)
    top, h = ys.min(), ys.max() - ys.min()
    y0, y1, steps, alpha = GLOOM_FADE
    markup = "".join(f'<path d="{_face_rows(face_mask, top + 1, top + (y0 + (y1 - y0) * (k + 1) / steps) * h)}" '
                     f'fill="{GLOOM_FILL}" fill-opacity="{alpha}"/>' for k in range(steps))
    base = {"x": 0.0, "y": 0.0, "width": face_mask.shape[1], "height": face_mask.shape[0], "z": face["z"]}
    return write_part("gloom", base, markup, "head", (xs.mean(), top))


# ---------------------------------------------------------------- surprised
TONGUE_FILL, TONGUE_SHADE = "#EE6A63", "#B84C45"


def tongue_part(mouth, depth, width_scale):
    """Two-tone tongue lying on the flat bottom of the shocked mouth
    (morph.mouth_arch_target with the same depth/width). Round top, flat bottom;
    the bone pivots on the bottom so scale-y raises it as the mouth opens."""
    paths = load_svg_paths(ROOT / mouth["svg"])
    v = np.concatenate([bezier_points(b)[:, 0] for p in paths for b in p["subpaths"]])
    cx, top = (v[:, 0].min() + v[:, 0].max()) / 2, v[:, 1].min()
    mouth_w = (v[:, 0].max() - v[:, 0].min()) * width_scale
    by, hw, h = top + depth - 1.0, 0.34 * mouth_w, 0.3 * mouth_w

    def lump(dy, scale):
        w, hh, b = hw * scale, h * scale, by
        return (f"M{cx - w:.2f} {b:.2f}C{cx - w:.2f} {b - 1.3 * hh + dy:.2f} {cx + w:.2f} {b - 1.3 * hh + dy:.2f} "
                f"{cx + w:.2f} {b:.2f}Z")

    markup = (f'<path d="{lump(-3.0, 1.0)}" fill="{TONGUE_SHADE}"/>'
              f'<path d="{lump(0.0, 0.92)}" fill="{TONGUE_FILL}"/>')
    return write_part("tongue", mouth, markup, "tongue", (mouth["x"] + cx, mouth["y"] + by))
