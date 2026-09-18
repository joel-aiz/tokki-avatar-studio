"""Parts that the assets do not have but expressions need, generated from the
geometry of existing parts: happy "^ ^" eye arcs, eyelids, eye shine, dark
circles, tear streams + puddle, a sweat drop. Effects are flat fills without
outlines, like the avatar art.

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


def sweat_part(eye):
    """A big sweat drop at the temple beside the screen-right eye."""
    circles = eye_circles(eye)
    (cx, cy), r = circles[-1]
    tx, ty = cx + 2.3 * r, cy - 1.2 * r
    markup = f'<path d="{_drop_d(tx, ty, 0.42 * r, 0.8 * r)}" fill="{SWEAT_FILL}"/>'
    return write_part("sweat", eye, markup, "sweat", np.array([tx, ty]) + np.array([eye["x"], eye["y"]]))


# ---------------------------------------------------------------- crying
STREAM_WAVE = (2.2, 42.0)  # amplitude px, wavelength px of the stream edges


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


def _stream_d(cx, top, bottom, w_top, w_bottom, phase, side=0, drift=0.0, step=10.0):
    """A tear stream: round cap under the eye, wavy edges, flat end on the ground.
    The first 40 px bend `drift` px toward `side` (-1 left, +1 right), like water
    running over the cheek before it falls."""
    amp, wavelength = STREAM_WAVE
    n = max(int((bottom - top) / step), 2)
    ys = np.linspace(top, bottom, n + 1)
    t = (ys - top) / (bottom - top)
    ramp = np.clip((ys - top) / 20.0, 0, 1)  # the top stays attached under the eye
    bend = np.clip((ys - top) / 40.0, 0, 1)
    offset = amp * ramp * np.sin(2 * np.pi * (ys - top) / wavelength + phase) + side * drift * bend * bend * (3 - 2 * bend)
    hw = (w_top + (w_bottom - w_top) * t) / 2
    left = np.c_[cx + offset - hw, ys]
    right = np.c_[cx + offset + hw, ys][::-1]
    xl, xr = left[0][0], right[-1][0]
    return (f"M{xl:.2f} {top:.2f}" + _catmull(left) + f"L{right[0][0]:.2f} {right[0][1]:.2f}" + _catmull(right)
            + f"C{xr:.2f} {top - 1.1 * hw[0]:.2f} {xl:.2f} {top - 1.1 * hw[0]:.2f} {xl:.2f} {top:.2f}Z")


def streams_part(eye, canvas, ground_y):
    """Two tear streams from under the eyes down to the ground (world coords).
    Morph target "flow" shifts the edge waves by half a wavelength; blending back
    and forth makes the water wobble. The bone pivots at the top so scale-y grows
    the streams downward."""
    circles = eye_circles(eye)
    ex, ey = eye["x"], eye["y"]
    # start under the outer half of each eye and drift outward, so the streams
    # frame the mouth instead of covering it
    specs = []
    for i, ((cx, cy), r) in enumerate(circles):
        side = -1 if i == 0 else 1
        specs.append((cx + ex + side * 0.45 * r, cy + ey + 0.8 * r, 0.8 * r, 0.95 * r, side, 0.5 * r))

    def d(phase):
        return "".join(_stream_d(cx, top, ground_y - 2, wt, wb, phase, side, drift)
                       for cx, top, wt, wb, side, drift in specs)

    base = {"x": 0.0, "y": 0.0, "width": canvas[0], "height": canvas[1], "z": eye["z"]}
    pivot = (np.mean([sp[0] for sp in specs]), min(sp[1] for sp in specs))
    part = write_part("tear_streams", base, f'<path d="{d(0)}" fill="{TEAR_FILL}"/>', "tear_streams", pivot)

    def points(dd):
        return [[bezier_points(b) for b in parse_d(dd)]]

    return part, {"flow": (points(d(0)), points(d(np.pi)))}


def puddle_part(canvas, center_x, ground_y, width=280.0):
    """A cloud-edged puddle on the ground; the bone pivots at its bottom center."""
    base_y = ground_y - 4
    x0, x1 = center_x - width / 2, center_x + width / 2
    heights = [12, 18, 14, 20, 13, 17, 12]
    xs = np.linspace(x0, x1, len(heights) + 1)
    d = f"M{x0:.2f} {base_y:.2f}"
    for (a, b), h in zip(zip(xs, xs[1:]), heights):
        d += f"C{a:.2f} {base_y - 1.3 * h:.2f} {b:.2f} {base_y - 1.3 * h:.2f} {b:.2f} {base_y:.2f}"
    d += f"C{x1 + 12:.2f} {base_y + 12:.2f} {x0 - 12:.2f} {base_y + 12:.2f} {x0:.2f} {base_y:.2f}Z"
    base = {"x": 0.0, "y": 0.0, "width": canvas[0], "height": canvas[1], "z": 0}
    return write_part("puddle", base, f'<path d="{d}" fill="{TEAR_FILL}"/>', "puddle", (center_x, base_y + 6))


def shine_part(pupil):
    """Glossy teary eyes: a big and a small white highlight on each pupil.
    Uses the pupils bone, so it follows pupil scaling and movement."""
    markup = ""
    for (cx, cy), r in eye_circles(pupil):
        for dx, dy, rr in ((-0.32, -0.32, 0.36), (0.38, 0.36, 0.17)):
            x, y, q = cx + dx * r, cy + dy * r, rr * r
            k = 0.5523 * q
            markup += (f'<path d="M{x + q:.2f} {y:.2f}C{x + q:.2f} {y + k:.2f} {x + k:.2f} {y + q:.2f} {x:.2f} {y + q:.2f}'
                       f'C{x - k:.2f} {y + q:.2f} {x - q:.2f} {y + k:.2f} {x - q:.2f} {y:.2f}'
                       f'C{x - q:.2f} {y - k:.2f} {x - k:.2f} {y - q:.2f} {x:.2f} {y - q:.2f}'
                       f'C{x + k:.2f} {y - q:.2f} {x + q:.2f} {y - k:.2f} {x + q:.2f} {y:.2f}Z" fill="#FFFFFF"/>')
    return write_part("eye_shine", pupil, markup, "pupils", (0, 0))


# ---------------------------------------------------------------- tired
DARK_CIRCLE_TINT, DARK_CIRCLE_AMOUNT = "#6B4A7A", 0.5


def dark_circles_part(eye, face):
    """Crescents under the eyes in a darker, purplish skin color. Sits behind the
    eye whites (their bottom edge covers the crescent's top) and behind the
    lenses, so it is tinted like the face around it."""
    skin = first_fill(ROOT / face["svg"])
    c = lambda h: np.array([int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], float)
    rgb = c(skin) + DARK_CIRCLE_AMOUNT * (c(DARK_CIRCLE_TINT) - c(skin))
    color = "#" + "".join(f"{int(round(v)):02X}" for v in rgb)
    d = ""
    for (cx, cy), r in eye_circles(eye):
        # visible band: from the eye bottom (1.0 r) down to ~1.5 r below the center
        w, a, b, k = 0.9 * r, 0.7 * r, 1.8 * r, 1.0 * r
        d += (f"M{cx - w:.2f} {cy + a:.2f}C{cx - 0.6 * w:.2f} {cy + b:.2f} {cx + 0.6 * w:.2f} {cy + b:.2f} "
              f"{cx + w:.2f} {cy + a:.2f}C{cx + 0.5 * w:.2f} {cy + k:.2f} {cx - 0.5 * w:.2f} {cy + k:.2f} "
              f"{cx - w:.2f} {cy + a:.2f}Z")
    return write_part("dark_circles", eye, f'<path d="{d}" fill="{color}"/>', "head", (0, 0))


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
