"""The outline check of parts v2 outfits: is each pose's outfit drawn with clean edges, as a person tracing it with a
pen tool would find it?

For each outfit and each pose of the lab page (and the studio's own drawing, "원본", to compare with):

1. the outfit's outline where it shows: drawn large, its edge followed (the head, the hands and the trousers drawn over
   it cut it; those edges are theirs, and left out);
2. where it turns in a short space: a turn of MIN_TURN or more that turns within TURN_SHORT as much as within
   TURN_LONG is a point, not a curve. A big one (CORNER and up) is a corner (a cuff's, the armpit's); a small one a
   kink (꺾임), where a straight or smoothly curved edge should have run on. Two points close together (STEP) are a
   step or a bump (턱); a small hole in the outfit (GAP) shows the background between pieces (틈);
3. the edges between the points traced again with as few straight lines and Bezier curves as fit within FIT_TOL:
   how many points a person would set (the anchors), and where;
4. at rest (기본 대기: the arms down as the asset is drawn; outline_poses.js's restOwn) the asset's paints the outfit keeps much less of (무늬
   빠짐: pattern_lost, a bottom's lines gone below the crotch, a hem's lace).

    AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python tools/pose_rig_lab/outline_check.py top/top001 ...

writes build/outline_check/<item>/<pose>.png (the pose, its traced outline, its points and what is found) and
build/outline_check/report.json. The page is catalog/rig_test/index.html (build.py --page-only); it needs node and
Chrome (tools/node_modules, outline_poses.js).

Lengths are in the lab's units (the studio asset's 200 × 280 drawing).
"""
import argparse
import base64
import functools
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import resvg_py
from scipy.ndimage import gaussian_filter1d

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline"))

SCALE = 40          # px per lab unit, the outline drawn at
SMOOTH = 1.0        # px: the edge's pixel steps smoothed along it
STEP_PX = 0.5       # px between the outline's points
TURN_SHORT = 0.55   # lab: a turn read over this much of the edge each way...
ARM_MAX = 6.0      # lab: a straight side read this far each way of a kink at most
TURN_LONG = 1.5     # ...and over this much: a point turns as much in both
POINT_RATIO = 0.7   # ... this share of the longer's turn within the shorter
MIN_TURN = 2.0      # degrees: a point, from this much
CORNER = 35.0       # degrees: a corner, from this much; a kink below
STEP = 1.0          # lab along the edge: two points this near are a step or a bump
GAP = 4.0           # lab²: a hole in the outfit as small as this is a gap between pieces
CRUMB = 0.02        # lab²: less, a hole or a piece is antialiasing's speck, not drawn
FACET_RUN = 3       # kinks in a row along an edge...
FACET_GAP = 3.0     # ... this many lab apart at most: a curve drawn as a polygon
SPECK = 4.0         # lab²: a piece of the outfit apart from the rest, as small as this
HIDDEN_PIECE = 0.5  # such a piece is the outfit seen between things over it when more of its edge than this is theirs
FIT_TOL = 0.1       # lab: the traced line's distance from the edge
REFINE_PX = 1.5    # px each way: how far a point is moved across the edge to where it is half covered
HIDDEN_PX = 3.0     # px past the edge: what hides it (the head, a hand) read there
MARGIN = 3.0        # lab round the outfit
APART_SCALE = 4     # px per lab unit the whole figure is drawn at for 끊김
APART_MIN = 1.0     # lab²: a part of the figure apart from the body this big is 끊김 (less: antialiasing's speck)
LINE_SCALE = 8      # px per lab unit an arm's middle line is read at
LINE_STEP = 0.05    # lab between its samples
SKIN_SCALE = 8      # px per lab unit the body's skin under a top is read at for 피부 비침
SKIN_OPEN = 0.8     # lab: skin thinner than twice this (with the arms' and the face's skin next to it) is a sliver
SKIN_SHOW_LEN = 4.0  # lab: a sliver this long is 피부 비침 (the skin's corners round a crop top's belly ran to 3.9)
SKIN_NEAR = 40      # a paint this near the skin's (per channel, 0–255) is skin too: the arms', the face's
LEG_SLIT_CLOSE = 0.5  # lab: a notch into the figure narrower than twice this, with skin round it, is 맨다리 틈
LEG_SLIT_LEN = 1.0    # lab long at least (a corner's soft pixels closed are shorter)
LEG_SLIT_SKIN = 0.8   # its edge's share of skin
SKIN_NECK = ((95, 128), (105, 158))  # lab, the torso at rest: round the neck the page keeps the skin whole (page.html SKIN_NECK)
SKIN_BGR = np.array([0x8D, 0x9F, 0xF3])  # the lab body's skin (#F39F8D)
SKIN_TOL = 14       # how far from it (0-255, any channel) a sample is still skin
SEAM_MAX = 0.8      # lab: a run off the skin this short at most, skin both sides, is a seam
SEAM_DIFF = 24      # how far off the skin (any channel) it must go
INNER_SHARE = 0.002  # a paint of the torso pieces covering this share of them at least is one of theirs (less: antialiasing's blends)
INNER_NEAR = 1.0    # lab: two kinks this near are one line read twice; a kink is the drawing's where the pictures differ within half of it
INNER_MIN = 1.0     # lab²: a patch of one paint this small is not read
INNER_DIFF = 24      # the two pictures' paints this far apart (RGB summed) differ (a line drawn a shade darker: top016's, 67)
INNER_HAIR = 0.025   # lab: a difference this thin or less is the edges' antialiasing (0.04: an 8-piece curve's 0.05 apart, top004)
TORSO_GREY = 50     # the torso's grey in the bones figure (outline_poses.js BONE_GREY)
REST_POSE = "베이직"  # the pose an outfit is drawn in: its torso as drawn (v2Torso bends nothing there)
LOST_SCALE = 6      # px per lab unit the asset and the outfit are drawn at for 무늬 빠짐
LOST_NEAR = 24      # how far (0-255, any channel) a pixel is from a colour still of it
LOST_OWN = 0.004    # a colour of the asset over this share of it (its own pixels, eroded a pixel) is one of its paints
LOST_SHARE = 0.5    # a paint of the asset whose share of the outfit falls under this much of its share of the asset: lost
SEAM_BAND = 1.2     # lab each side of a bottom's middle: a paint mostly in it (SEAM_SHARE) is the seam's, left out of v2
SEAM_SHARE = 0.6
BACKDROP = re.compile(r'<path d="M0 20C[^"]*V260[^"]*"[^>]*?(?:/>|></path>)')  # the lab artboard's backdrop (rounded 200×280)

DEFAULT_PAGE = ROOT / "catalog" / "rig_test" / "index.html"
OUT = ROOT / "build" / "outline_check"


# ---- drawing

# the page's filters that resvg draws too slowly, done here: the body's skin under a v2 top is masked by its bare part
# opened (page.html bodySkin: feMorphology erode then dilate), and resvg's feMorphology takes time growing with the
# cube of the scale (40 s a figure at 12 px/lab, SCALE is 40). The mask's content is drawn without the filter, opened
# with OpenCV at no more than SKIN_MASK_SCALE px/lab and put back as an image: its edge lies SKIN_UNDER_CLOTH (1.5 lab)
# out past the bare skin, under the cloth or off the figure, so the lower scale does not show
SKIN_MASK_SCALE = 8
SKIN_FILTER = re.compile(r'<filter id="(v2-skin-open-[^"]+)"([^>]*)>(.*?)</filter>', re.S)


def _balanced_g(s, start):
    """The end of the <g …> opened at start (after its </g>)."""
    depth, i = 0, start
    for m in re.compile(r"<g\b[^>]*?(/?)>|</g>").finditer(s, start):
        if m.group(0) == "</g>":
            depth -= 1
        elif not m.group(1):
            depth += 1
        if depth == 0:
            return m.end()
    raise ValueError("unbalanced <g> in the skin's mask")


def flat_skin(svg):
    """svg with each skin filter (page.html bodySkin) applied here: the filtered group in the mask an image of it."""
    for m in list(SKIN_FILTER.finditer(svg)):
        fid, attrs, body = m.groups()
        a = dict(re.findall(r'(\w+)="([^"]*)"', attrs))
        x, y, w, h = (float(a[k]) for k in ("x", "y", "width", "height"))
        erode, dilate = (float(re.search(rf'operator="{op}" radius="([^"]+)"', body).group(1)) for op in ("erode", "dilate"))
        use = svg.find(f'<g filter="url(#{fid})">')
        if use < 0:
            continue
        end = _balanced_g(svg, use)
        inner = svg[svg.index(">", use) + 1:end - len("</g>")]
        vb = re.search(r'<svg[^>]*\swidth="([\d.]+)"[^>]*\sviewBox="[^"]*\s([\d.]+)\s[\d.]+"', svg)
        k = min(SKIN_MASK_SCALE, float(vb.group(1)) / float(vb.group(2))) if vb else SKIN_MASK_SCALE
        cut = _opened(inner, (x, y, w, h), k, erode, dilate)
        image = (f'<image x="{cut[0]}" y="{cut[1]}" width="{cut[2]}" height="{cut[3]}" preserveAspectRatio="none" '
                 f'href="data:image/png;base64,{cut[4]}"/>' if cut else "")
        svg = svg[:use] + image + svg[end:]
    return SKIN_FILTER.sub("", svg)


@functools.lru_cache(maxsize=64)
def _opened(inner, box, k, erode, dilate):
    """The mask's content (inner, over box) drawn at k px/lab and opened as the filter does: (x, y, w, h, base64 PNG)
    of its white cut out (outside it the mask is black as it was: resvg stretches a smaller image the faster), None
    when none is left. (Kept: a pose's four copies (drawn, visible, alone, bones) leave the mask's content as it is)"""
    x, y, w, h = box
    src = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{round(w * k)}" height="{round(h * k)}" viewBox="{x} {y} {w} {h}">'
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#000"/>{inner}</svg>')
    im = cv2.imdecode(np.frombuffer(bytes(resvg_py.svg_to_bytes(svg_string=src)), np.uint8), cv2.IMREAD_GRAYSCALE)
    box_k = lambda r: cv2.getStructuringElement(cv2.MORPH_RECT, (2 * round(r * k) + 1,) * 2)  # (feMorphology: a rectangle)
    im = cv2.dilate(cv2.erode((im > 127).astype(np.uint8) * 255, box_k(erode)), box_k(dilate))
    ys, xs = np.nonzero(im)
    if not len(xs):
        return None
    x0, x1, y0, y1 = max(0, xs.min() - 2), min(im.shape[1], xs.max() + 3), max(0, ys.min() - 2), min(im.shape[0], ys.max() + 3)
    png = base64.b64encode(cv2.imencode(".png", im[y0:y1, x0:x1])[1].tobytes()).decode()
    return (x + x0 / k, y + y0 / k, (x1 - x0) / k, (y1 - y0) / k, png)


# the torso's edge over the arms behind it (page.html rigSvg behindLine: the torso grown, feMorphology,
# less itself, black at the flood's opacity), done here as the skin's: drawn at the figure's own scale (the line shows)
EDGE_FILTER = re.compile(r'<filter id="(v2-edge-[^"]+)"([^>]*)>(.*?)</filter>', re.S)


def flat_edge(svg):
    """svg with each torso edge filter (page.html behindLine) applied here: its <use> an image of the line."""
    for m in list(EDGE_FILTER.finditer(svg)):
        fid, attrs, body = m.groups()
        a = dict(re.findall(r'(\w+)="([^"]*)"', attrs))
        box = tuple(float(a[k]) for k in ("x", "y", "width", "height"))
        radius = float(re.search(r'operator="dilate" radius="([^"]+)"', body).group(1))
        alpha = float(re.search(r'flood-opacity="([^"]+)"', body).group(1))
        use = re.search(rf'<use[^>]*filter="url\(#{re.escape(fid)}\)"[^>]*?(?:/>|></use>)', svg)
        if not use:
            continue
        ref = re.search(r'href="#([^"]+)"', use.group(0)).group(1)
        at = svg.find(f'<g id="{ref}"')
        vb = re.search(r'<svg[^>]*\swidth="([\d.]+)"[^>]*\sviewBox="[^"]*\s([\d.]+)\s[\d.]+"', svg)
        k = float(vb.group(1)) / float(vb.group(2)) if vb else SKIN_MASK_SCALE
        cut = _edged(svg[at:_balanced_g(svg, at)], box, k, radius, alpha) if at >= 0 else None
        image = (f'<image x="{cut[0]}" y="{cut[1]}" width="{cut[2]}" height="{cut[3]}" preserveAspectRatio="none" '
                 f'href="data:image/png;base64,{cut[4]}"/>' if cut else "")
        svg = svg[:use.start()] + image + svg[use.end():]
    return EDGE_FILTER.sub("", svg)


@functools.lru_cache(maxsize=64)
def _edged(inner, box, k, radius, alpha):
    """The torso (inner, over box) drawn at k px/lab, its alpha grown by radius (feMorphology: a rectangle) less
    itself (feComposite out: its antialiased edge kept): (x, y, w, h, base64 PNG) of that ring in black at alpha, None
    when none is in the box."""
    x, y, w, h = box
    src = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{round(w * k)}" height="{round(h * k)}" viewBox="{x} {y} {w} {h}">'
           f'{inner}</svg>')
    im = cv2.imdecode(np.frombuffer(bytes(resvg_py.svg_to_bytes(svg_string=src)), np.uint8), cv2.IMREAD_UNCHANGED)
    cloth = im[..., 3].astype(np.float32) / 255
    ring = cv2.dilate(cloth, cv2.getStructuringElement(cv2.MORPH_RECT, (2 * round(radius * k) + 1,) * 2)) * (1 - cloth)
    ys, xs = np.nonzero(ring > 1 / 255)
    if not len(xs):
        return None
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    out = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
    out[..., 3] = np.round(ring[y0:y1, x0:x1] * alpha * 255).astype(np.uint8)
    png = base64.b64encode(cv2.imencode(".png", out)[1].tobytes()).decode()
    return (x + x0 / k, y + y0 / k, (x1 - x0) / k, (y1 - y0) / k, png)


def svg_png(svg):
    """An svg drawn to PNG bytes by resvg, the page's skin and edge filters done here (flat_skin, flat_edge)."""
    if "v2-edge-" in svg:
        svg = flat_edge(svg)
    return bytes(resvg_py.svg_to_bytes(svg_string=flat_skin(svg) if "v2-skin-open-" in svg else svg))



def render(svg_inner, box, scale, view="0 0 200 280"):
    """svg_inner drawn over the box (x, y, w, h, lab) as a grey image, black behind."""
    x, y, w, h = box
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{round(w * scale)}" height="{round(h * scale)}" '
           f'viewBox="{x} {y} {w} {h}"><rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#000"/>{svg_inner}</svg>')
    png = bytes(svg_png(svg))
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)


def render_color(svg_inner, box, scale):
    x, y, w, h = box
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{round(w * scale)}" height="{round(h * scale)}" '
           f'viewBox="{x} {y} {w} {h}">{svg_inner}</svg>')
    png = bytes(svg_png(svg))
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)


def bbox(svg_inner):
    """The lab box round the white of a mask, MARGIN out."""
    k = 2
    im = render(svg_inner, (0, 0, 200, 280), k)
    ys, xs = np.nonzero(im > 128)
    if not len(xs):
        return None
    x0, x1, y0, y1 = xs.min() / k - MARGIN, (xs.max() + 1) / k + MARGIN, ys.min() / k - MARGIN, (ys.max() + 1) / k + MARGIN
    return (math.floor(x0), math.floor(y0), math.ceil(x1 - math.floor(x0)), math.ceil(y1 - math.floor(y0)))


def original_mask(item):
    """The studio's drawing of the item as a mask: its asset svg (in the lab's units), white wherever it paints."""
    import catalog_store
    slot, name = item.split("/")
    path = next(iter(sorted((catalog_store.assets() / slot).glob(name + ".*.svg"))), None)
    if path is None:
        return None
    s = path.read_text(encoding="utf-8")
    inner = re.sub(r"^.*?<svg[^>]*>|</svg>\s*$", "", s, flags=re.S)
    # (the root's paint kept: an svg exported fill="none" leaves a stroke-only path unfilled, as the studio draws it)
    root = re.search(r"<svg[^>]*>", s)
    fill = re.search(r'\sfill="([^"]*)"', root.group(0)) if root else None
    return f'<g fill="{fill.group(1)}">{inner}</g>' if fill else inner


def alpha_render(svg_inner, box, scale):
    x, y, w, h = box
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{round(w * scale)}" height="{round(h * scale)}" '
           f'viewBox="{x} {y} {w} {h}">{svg_inner}</svg>')
    png = bytes(svg_png(svg))
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)[:, :, 3]


# ---- the pattern

def _paint_box(svg_inner):
    """The lab box round what svg_inner paints, MARGIN out (None if nothing)."""
    k = 2
    a = alpha_render(svg_inner, (0, 0, 200, 280), k)
    ys, xs = np.nonzero(a > 128)
    if not len(xs):
        return None
    x0, y0 = math.floor(xs.min() / k - MARGIN), math.floor(ys.min() / k - MARGIN)
    return (x0, y0, math.ceil((xs.max() + 1) / k + MARGIN) - x0, math.ceil((ys.max() + 1) / k + MARGIN) - y0)


def _own_pixels(bgr, painted, pal):
    """Each paint's own pixels (nearest of pal, within LOST_NEAR), eroded a pixel: an edge's soft pixels (two paints
    meeting on one row of pixels blend into a third) are no paint of their own."""
    d = np.abs(bgr.astype(int)[:, :, None, :] - pal[None, None]).max(axis=3)
    near, k = (d.min(axis=2) < LOST_NEAR) & painted, d.argmin(axis=2)
    kernel = np.ones((3, 3), np.uint8)
    return [cv2.erode(((k == i) & near).astype(np.uint8), kernel) > 0 for i in range(len(pal))]


def pattern_lost(original, outfit, seam_x=None):
    """무늬 빠짐: the paints of the asset (svg, the lab's units) that the outfit (svg: the converted outfit alone at
    rest) keeps under LOST_SHARE of: each paint's share of all the drawing's pixels, the asset's against the
    outfit's (shares, so a bottom widened at the hips compares as drawn). seam_x: a bottom's middle (lab), whose seam
    line v2 leaves out by design: a paint mostly within SEAM_BAND of it is not read. Lines and patterns gone from part
    of the outfit (a bottom's below the crotch, a hem's lace) show here; a stripe moved a little does not."""
    bo, bv = _paint_box(original), _paint_box(outfit)
    if bo is None or bv is None:
        return []
    o, v = render_rgba(original, bo, LOST_SCALE), render_rgba(outfit, bv, LOST_SCALE)
    om, vm = o[:, :, 3] >= 250, v[:, :, 3] >= 250
    if not om.any() or not vm.any():
        return []
    cols, cnt = np.unique((o[:, :, :3][om] // 4) * 4 + 2, axis=0, return_counts=True)
    pal = []
    for i in np.argsort(-cnt):
        if cnt[i] < LOST_OWN * om.sum():
            break
        if all(np.abs(cols[i].astype(int) - q).max() >= LOST_NEAR for q in pal):
            pal.append(cols[i].astype(int))
    if not pal:
        return []
    pal = np.array(pal)
    own_o, own_v = _own_pixels(o[:, :, :3], om, pal), _own_pixels(v[:, :, :3], vm, pal)
    xs = bo[0] + (np.arange(om.shape[1]) + 0.5) / LOST_SCALE
    band = (np.abs(xs - seam_x) < SEAM_BAND)[None, :] if seam_x is not None else None
    found = []
    for i, colour in enumerate(pal):
        a, b = own_o[i].sum() / om.sum(), own_v[i].sum() / vm.sum()
        if a < LOST_OWN or b >= LOST_SHARE * a:
            continue
        if band is not None and (own_o[i] & band).sum() >= SEAM_SHARE * own_o[i].sum():
            continue
        ys, xs_ = np.nonzero(own_o[i])
        found.append({"kind": "무늬 빠짐", "at": [round(float(bo[0] + (xs_.mean() + 0.5) / LOST_SCALE), 3),
                                              round(float(bo[1] + (ys.mean() + 0.5) / LOST_SCALE), 3)],
                      "colour": "#%02x%02x%02x" % tuple(int(round(c)) for c in o[:, :, :3][own_o[i]].mean(axis=0)[::-1]),
                      "share": [round(float(a), 4), round(float(b), 4)]})
    return found


def item_pattern_lost(item, poses):
    """pattern_lost of an outfit, its asset against it at rest (poses: poses_of's, its restOwn); [] without them. A
    bottom's seam is read about its asset's middle."""
    own = (poses.get(REST_POSE) or {}).get("restOwn")
    orig = original_mask(item)
    if not own or orig is None:
        return []
    seam_x = None
    if item.startswith("bottom/"):
        box = _paint_box(orig)
        seam_x = box[0] + box[2] / 2 if box else None
    return pattern_lost(orig, own, seam_x)


# ---- the outline


def outlines(visible):
    """[(points (n, 2) px, is_hole, area px²)] of the mask's edges, outer edges and holes."""
    cs, hier = cv2.findContours((visible > 128).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    out = []
    for c, hi in zip(cs, hier[0] if hier is not None else []):
        if len(c) < 8:
            continue
        out.append((c[:, 0, :].astype(float), hi[3] >= 0, abs(cv2.contourArea(c))))
    return out


def resample(pts):
    """The closed edge smoothed of its pixel steps, at STEP_PX between points."""
    pts = np.stack([gaussian_filter1d(pts[:, 0], SMOOTH, mode="wrap"), gaussian_filter1d(pts[:, 1], SMOOTH, mode="wrap")], 1)
    closed = np.vstack([pts, pts[:1]])
    seg = np.linalg.norm(np.diff(closed, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    n = max(8, int(s[-1] / STEP_PX))
    t = np.linspace(0, s[-1], n, endpoint=False)
    return np.stack([np.interp(t, s, closed[:, 0]), np.interp(t, s, closed[:, 1])], 1)


def refine(p, im):
    """Each point moved across the edge to where the drawn image is half covered: the pixels' own edge is in steps
    (2.5° kinks every few pixels down a slanting side), the antialiased grey says where in the pixel the edge is."""
    t = np.roll(p, -4, axis=0) - np.roll(p, 4, axis=0)
    n = np.stack([-t[:, 1], t[:, 0]], 1) / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
    offs = np.arange(-REFINE_PX, REFINE_PX + 1e-9, 0.25)
    q = p[:, None, :] + n[:, None, :] * offs[None, :, None]
    grey, q = im.astype(np.float32) / 255, q.astype(np.float32)
    # (in parts: remap takes fewer than 32767 rows, and a long edge has more points: top/setup002)
    v = np.concatenate([cv2.remap(grey, part[..., 0], part[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                        for part in np.array_split(q, len(q) // 30000 + 1)]) - 0.5
    out = p.copy()
    for i in range(len(p)):
        c = np.nonzero(np.sign(v[i, :-1]) != np.sign(v[i, 1:]))[0]
        if not len(c):
            continue
        j = c[np.argmin(np.abs(offs[c] + 0.125))]
        a, b = v[i, j], v[i, j + 1]
        o = offs[j] + 0.25 * a / (a - b) if a != b else offs[j]
        out[i] = p[i] + n[i] * o
    return out


def turn(p, w):
    """Signed degrees the closed edge turns at each point, read w points each way."""
    a, b = p - np.roll(p, w, axis=0), np.roll(p, -w, axis=0) - p
    return np.degrees(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(1)))


def hidden_at(p, visible, alone):
    """Each point of an edge made by something drawn over the outfit (the outfit goes on under it)."""
    t = np.roll(p, -2, axis=0) - np.roll(p, 2, axis=0)
    n = np.stack([-t[:, 1], t[:, 0]], 1) / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
    h, w = visible.shape

    def at(im, q):
        xi, yi = np.clip(np.round(q[:, 0]).astype(int), 0, w - 1), np.clip(np.round(q[:, 1]).astype(int), 0, h - 1)
        return im[yi, xi] > 128

    a, b = p + n * HIDDEN_PX, p - n * HIDDEN_PX
    out = np.where(at(visible, a), b.T, a.T).T  # the side off the outfit
    return at(alone, out)


def points(p, scale, hidden):
    """[(index, degrees, hidden, off)] where the edge turns at a point (MIN_TURN; as much within TURN_SHORT as
    TURN_LONG); off: lab the edge goes off the straight across it."""
    ws, wl = max(2, round(TURN_SHORT * scale / STEP_PX)), max(3, round(TURN_LONG * scale / STEP_PX))
    ts, tl = turn(p, ws), turn(p, wl)
    mag = np.abs(ts)
    found = []
    n = len(p)
    for i in np.nonzero(mag >= MIN_TURN)[0]:
        lo, hi = i - ws, i + ws + 1
        window = mag[np.arange(lo, hi) % n]
        if mag[i] < window.max() or (mag[i] == window.max() and np.argmax(window) != ws):
            continue  # not the most at this point
        if np.sign(ts[i]) != np.sign(tl[i]) or abs(ts[i]) < POINT_RATIO * abs(tl[i]):
            continue  # turning on past it: a curve
        # how far the edge goes off the straight across it: a point a pen needs only past FIT_TOL. Read over as much
        # of each side as runs straight (TURN_LONG to ARM_MAX): a small kink in a long straight side bends it visibly
        arm = wl
        while arm * 2 <= round(ARM_MAX * scale / STEP_PX) and arm * 2 < n // 3 and all(
                _line_err(p[np.arange(i + a, i + b + 1) % n]) <= FIT_TOL * scale / 2 for a, b in ((-arm * 2, 0), (0, arm * 2))):
            arm *= 2
        if arm > wl:  # still a point read over the long arms: a curve turns on along them
            a, b = p[i] - p[(i - arm) % n], p[(i + arm) % n] - p[i]
            ta = math.degrees(math.atan2(a[0] * b[1] - a[1] * b[0], float(a @ b)))
            if np.sign(ta) != np.sign(ts[i]) or abs(ts[i]) < POINT_RATIO * abs(ta):
                continue
        dev = _line_err(p[np.arange(i - arm, i + arm + 1) % n]) / scale
        found.append((int(i), float(ts[i]), bool(hidden[np.arange(i - wl, i + wl + 1) % n].any()), dev))
    return found


# ---- tracing again: as few lines and Bezier curves as fit


def _bez(c, t):
    t = t[:, None]
    return ((1 - t) ** 3) * c[0] + 3 * ((1 - t) ** 2) * t * c[1] + 3 * (1 - t) * t * t * c[2] + t ** 3 * c[3]


def _line_err(P):
    a, b = P[0], P[-1]
    d = b - a
    L = np.linalg.norm(d)
    if L < 1e-9:
        return np.linalg.norm(P - a, axis=1).max()
    return np.abs((P[:, 0] - a[0]) * d[1] - (P[:, 1] - a[1]) * d[0]).max() / L


def _fit_bez(P, t1, t2, u):
    A1, A2 = t1[None, :] * (3 * (1 - u) ** 2 * u)[:, None], t2[None, :] * (3 * (1 - u) * u ** 2)[:, None]
    C = np.array([[(A1 * A1).sum(), (A1 * A2).sum()], [(A1 * A2).sum(), (A2 * A2).sum()]])
    base = _bez(np.array([P[0], P[0], P[-1], P[-1]]), u)
    tmp = P - base
    X = np.array([(A1 * tmp).sum(), (A2 * tmp).sum()])
    det = np.linalg.det(C)
    seg = np.linalg.norm(P[-1] - P[0])
    if abs(det) > 1e-12:
        a1, a2 = np.linalg.solve(C, X)
    else:
        a1 = a2 = seg / 3
    if a1 < seg * 1e-6 or a2 < seg * 1e-6:
        a1 = a2 = seg / 3
    return np.array([P[0], P[0] + t1 * a1, P[-1] + t2 * a2, P[-1]])


def _reparam(P, c, u):
    d1 = 3 * np.diff(c, axis=0)
    d2 = 2 * np.diff(d1, axis=0)
    for _ in range(2):
        q, t = _bez(c, u) - P, u[:, None]
        q1 = ((1 - t) ** 2) * d1[0] + 2 * (1 - t) * t * d1[1] + t * t * d1[2]
        q2 = (1 - t) * d2[0] + t * d2[1]
        num, den = (q * q1).sum(1), (q1 * q1).sum(1) + (q * q2).sum(1)
        u = np.clip(u - np.where(np.abs(den) > 1e-12, num / np.where(den == 0, 1, den), 0), 0, 1)
    return u


def _tangent(P, k, forward):
    q = P[min(k, len(P) - 1)] - P[0] if forward else P[max(len(P) - 1 - k, 0)] - P[-1]
    return q / max(np.linalg.norm(q), 1e-9)


def trace(P, tol, k):
    """[segment] tracing the open run P within tol: ("L", a, b) or ("C", c0, c1, c2, c3)."""
    if len(P) < 3 or _line_err(P) <= tol:
        return [("L", P[0], P[-1])]
    t1, t2 = _tangent(P, k, True), _tangent(P, k, False)
    return _trace(P, t1, t2, tol, k)


def _trace(P, t1, t2, tol, k):
    if len(P) < 3 or _line_err(P) <= tol:
        return [("L", P[0], P[-1])]
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    u = d / d[-1]
    c = _fit_bez(P, t1, t2, u)
    for _ in range(4):
        err = np.linalg.norm(_bez(c, u) - P, axis=1)
        if err.max() <= tol:
            return [("C", *c)]
        u = _reparam(P, c, u)
        c = _fit_bez(P, t1, t2, u)
    err = np.linalg.norm(_bez(c, u) - P, axis=1)
    if err.max() <= tol:
        return [("C", *c)]
    s = int(np.clip(np.argmax(err[1:-1]) + 1, 2, len(P) - 3)) if len(P) > 5 else len(P) // 2
    tc = P[max(s - k, 0)] - P[min(s + k, len(P) - 1)]
    tc = tc / max(np.linalg.norm(tc), 1e-9)
    return _trace(P[:s + 1], t1, tc, tol, k) + _trace(P[s:], -tc, t2, tol, k)


# ---- one figure


def facets(kinks, n, scale):
    """The kinks of an edge, those in a row along it (FACET_RUN or more, FACET_GAP apart at most) as one: a curve
    drawn as a polygon (각진 곡선), its corners all about one angle."""
    out, run = [], []

    def flush():
        if len(run) >= FACET_RUN:
            degs = [f["deg"] for _, f in run]
            mid = run[len(run) // 2][1]
            out.append({"kind": "각진 곡선", "at": mid["at"], "corners": len(run),
                        "deg": [min(degs), max(degs)], "from": run[0][1]["at"], "to": run[-1][1]["at"]})
        else:
            out.extend(f for _, f in run)
        run.clear()

    for i, f in kinks:
        if run and ((i - run[-1][0]) % n) * STEP_PX / scale > FACET_GAP:
            flush()
        run.append((i, f))
    flush()
    return out


def joint(p, i, visible, bones, scale):
    """The edge turns in at i where two bones' pieces meet (an arm across the body, the inside of a bent elbow): a
    corner as drawn, not a kink. The line across the turn lies off the outfit, and each side's edge is another bone's."""
    n, w = len(p), max(3, round(TURN_SHORT * scale / STEP_PX))
    h, wd = visible.shape

    def at(im, q):
        return im[int(np.clip(round(q[1]), 0, h - 1)), int(np.clip(round(q[0]), 0, wd - 1))]

    a, b = p[(i - w) % n], p[(i + w) % n]
    if at(visible, (a + b) / 2) > 128:
        return False  # turning out

    def bone(j):
        t = p[(j + 2) % n] - p[(j - 2) % n]
        nrm = np.array([-t[1], t[0]]) / max(np.linalg.norm(t), 1e-9)
        for side in (nrm, -nrm):
            v = int(at(bones, p[j % n] + side * HIDDEN_PX))
            if 0 < v < 250:
                return round(v / 40)
        return None

    x, y = bone(i - w), bone(i + w)
    return x is not None and y is not None and x != y


def check(visible, alone, box, scale, bones=None):
    """{"found": [...], "edges": [[segments]], "anchors": n} of a figure's masks (alone None: nothing hides it;
    bones: each bone's pieces in their own grey)."""
    x0, y0 = box[0], box[1]
    lab = lambda q: [round((float(q[0]) + 0.5) / scale + x0, 3), round((float(q[1]) + 0.5) / scale + y0, 3)]
    found, small, edges, anchors = [], [], [], 0
    k = max(2, round(TURN_SHORT * scale / STEP_PX / 2))
    for pts, hole, area in outlines(visible):
        area_lab = area / scale ** 2
        if area_lab <= (GAP if hole else SPECK):
            if area_lab < CRUMB:
                continue  # a speck of antialiasing
            if not hole and alone is not None:
                q = resample(pts)
                if hidden_at(q, visible, alone).mean() > HIDDEN_PIECE:
                    continue  # the outfit seen between things drawn over it (a sleeve behind the back, between the legs)
            found.append({"kind": "틈" if hole else "조각", "at": lab(pts.mean(0)), "area": round(area_lab, 2)})
            continue
        p = refine(resample(pts), visible)
        hidden = hidden_at(p, visible, alone) if alone is not None else np.zeros(len(p), bool)
        pt = points(p, scale, hidden)
        n = len(p)
        kinks = []
        for i, deg, hid, off in pt:
            if hid or abs(deg) >= CORNER or (bones is not None and joint(p, i, visible, bones, scale)):
                continue
            f = {"kind": "꺾임", "at": lab(p[i]), "deg": round(abs(deg), 1), "off": round(off, 3)}
            if off >= FIT_TOL:
                kinks.append((i, f))
            else:
                small.append(f)
        found += facets(kinks, n, scale)
        # a pen sets a point only where the edge goes off its line by FIT_TOL: less is too small to see (small)
        pt = [q for q in pt if q[3] >= FIT_TOL]
        # two points close along the edge: a step or a bump
        idx = [i for i, _, hid, _ in pt if not hid]
        for a, b in zip(idx, idx[1:] + idx[:1]):
            gap = ((b - a) % n) * STEP_PX / scale
            if 0 < gap < STEP:
                found.append({"kind": "턱", "at": lab(p[(a + ((b - a) % n) // 2) % n]),
                              "length": round(gap, 2)})
        # traced again: split at the points and where the hidden edges start and end
        cuts = sorted({q[0] for q in pt} | {i for i in range(n) if hidden[i] != hidden[i - 1]})
        if not cuts:
            cuts = [0]
        for a, b in zip(cuts, cuts[1:] + [cuts[0] + n]):
            run = p[np.arange(a, b + 1) % n]
            if hidden[(a + (b - a) // 2) % n]:
                continue
            segs = trace(run, FIT_TOL * scale, k)
            anchors += len(segs)
            edges.append([[s[0]] + [lab(q) for q in s[1:]] for s in segs])
    return {"found": found, "small": small, "edges": edges, "anchors": anchors}


def overlay(drawn, result, box, scale, path):
    """The pose as drawn, faded, with its traced edges (blue), anchors (dots) and what was found (red)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), render_color(overlay_svg(drawn, result, box), box, 12))


def overlay_svg(drawn, result, box):
    """overlay's picture as svg (the 점검 tab crops it round each finding: tools/check_all.py)."""
    x0, y0 = box[0], box[1]
    d = ""
    dots = ""
    for edge in result["edges"]:
        for s in edge:
            pts = s[1:]
            if s[0] == "L":
                d += f"M{pts[0][0]} {pts[0][1]}L{pts[1][0]} {pts[1][1]}"
            else:
                d += f"M{pts[0][0]} {pts[0][1]}C{pts[1][0]} {pts[1][1]} {pts[2][0]} {pts[2][1]} {pts[3][0]} {pts[3][1]}"
                dots += "".join(f'<circle cx="{q[0]}" cy="{q[1]}" r="0.12" fill="#7fd0ff"/>' for q in pts[1:3])
            dots += f'<circle cx="{pts[0][0]}" cy="{pts[0][1]}" r="0.22" fill="#0050c8"/>'
    marks = "".join(f'<circle cx="{f["at"][0]}" cy="{f["at"][1]}" r="1.6" fill="none" stroke="#ff2020" stroke-width="0.3"/>'
                    for f in result["found"])
    return (f'<rect x="{x0}" y="{y0}" width="{box[2]}" height="{box[3]}" fill="#fff"/><g opacity="0.35">{drawn}</g>'
            f'<path d="{d}" fill="none" stroke="#0050c8" stroke-width="0.08"/>{dots}{marks}')


def poses_of(page, item):
    tools = ROOT / "tools"
    r = subprocess.run(["node", str(tools / "pose_rig_lab" / "outline_poses.js"), str(page), item],
                       cwd=tools, capture_output=True, text=True, check=True)
    out = json.loads(r.stdout)
    if out["errors"]:
        raise RuntimeError(f"{item}: the page failed: {out['errors']}")
    poses = out["poses"]
    if out.get("restOwn") and REST_POSE in poses:  # (the outfit at rest in its paint, kept with the poses: 무늬 빠짐)
        poses[REST_POSE]["restOwn"] = out["restOwn"]
    return poses


def apart(drawn):
    """끊김: the figure as drawn (body, outfit, all) in pieces apart from one another. One figure is one piece; a part
    off it (a forearm floating off the shoulder: a short sleeve with no skin upper arm under it, top011) is found at
    its point nearest the body, with its area and how far it is from it (lab). The artboard's backdrop (a path over the
    whole 200×280) is left out and what is painted read by its alpha: read by colour, a dark outfit as the backdrop's
    grey was taken for it (top031's stripes)."""
    figure = BACKDROP.sub("", drawn, count=1)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{200 * APART_SCALE}" height="{280 * APART_SCALE}" '
           f'viewBox="0 0 200 280">{figure}</svg>')
    rgba = cv2.imdecode(np.frombuffer(bytes(svg_png(svg)), np.uint8), cv2.IMREAD_UNCHANGED)
    fig = (rgba[:, :, 3] > 128).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(fig, connectivity=8)
    if n <= 2:
        return []
    main = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
    dist = cv2.distanceTransform((labels != main).astype(np.uint8), cv2.DIST_L2, 3)
    out = []
    for i in range(1, n):
        area = stats[i, cv2.CC_STAT_AREA] / APART_SCALE ** 2
        if i == main or area < APART_MIN:
            continue
        ys, xs = np.nonzero(labels == i)
        k = int(dist[ys, xs].argmin())
        out.append({"kind": "끊김", "at": [round((xs[k] + 0.5) / APART_SCALE, 3), round((ys[k] + 0.5) / APART_SCALE, 3)],
                    "area": round(float(area), 2), "gap": round(float(dist[ys[k], xs[k]]) / APART_SCALE, 2)})
    return out


def arm_breaks(drawn, arms):
    """끊김 and 맨살 선 along each arm's middle line (armLines: shoulder, elbow, hand). The backdrop through the line is a
    cut (a short sleeve with no skin upper arm under it, top011); a thin line across bare skin, the skin the same on
    both sides of it, is a seam the drawing does not have (the skin upper arm's end turned in, a hairline round the
    forearm's round end). One finding per run, at its middle."""
    figure = BACKDROP.sub("", drawn, count=1)
    k = LINE_SCALE
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{200 * k}" height="{280 * k}" viewBox="0 0 200 280">'
           f'{figure}</svg>')
    im = cv2.imdecode(np.frombuffer(bytes(svg_png(svg)), np.uint8), cv2.IMREAD_UNCHANGED)
    out = []
    for side, pts in (arms or {}).items():
        samples = []
        for a, b in zip(pts, pts[1:]):
            n = max(2, int(math.dist(a, b) / LINE_STEP))
            samples += [(a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n) for t in range(n)]
        px = [im[min(im.shape[0] - 1, int(y * k)), min(im.shape[1] - 1, int(x * k))].astype(int) for x, y in samples]
        # cuts: runs of the backdrop
        gone = [p[3] < 128 for p in px]
        i = 0
        while i < len(gone):
            if not gone[i]:
                i += 1
                continue
            j = i
            while j < len(gone) and gone[j]:
                j += 1
            m = samples[(i + j) // 2]
            out.append({"kind": "끊김", "at": [round(m[0], 3), round(m[1], 3)], "side": side,
                        "length": round((j - i) * LINE_STEP, 2)})
            i = j
        # seams: a short run off the skin, skin of one colour on both sides of it
        skin = [p[3] >= 128 and np.abs(p[:3] - SKIN_BGR).max() <= SKIN_TOL for p in px]
        i = 0
        while i < len(px):
            if skin[i] or not (0 < i and skin[i - 1]):
                i += 1
                continue
            j = i
            while j < len(px) and not skin[j] and j - i <= SEAM_MAX / LINE_STEP:
                j += 1
            if j < len(px) and skin[j] and j - i <= SEAM_MAX / LINE_STEP and \
                    np.abs(px[i - 1][:3] - px[j][:3]).max() <= SKIN_TOL and \
                    max(np.abs(px[q][:3] - px[i - 1][:3]).max() for q in range(i, j)) >= SEAM_DIFF:
                m = samples[(i + j) // 2]
                out.append({"kind": "맨살 선", "at": [round(m[0], 3), round(m[1], 3)], "side": side})
            i = j
    return out


def render_rgba(svg_inner, box, scale):
    x, y, w, h = box
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{round(w * scale)}" height="{round(h * scale)}" '
           f'viewBox="{x} {y} {w} {h}">{svg_inner}</svg>')
    png = bytes(svg_png(svg))
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)


def undo_bend(figs, p):
    """Where the points p (n, 2) of a pose are drawn (the torso's own frame): the page's hem bend undone (figs["bend"],
    v2Torso: from Y0 down to the hem a point goes over to the pelvis by a share growing evenly with its height), else
    the torso's matrix undone."""
    mat = lambda m: np.array([[m[0], m[2], m[4]], [m[1], m[3], m[5]], [0, 0, 1]], float)
    by = lambda M, q: q @ M[:2, :2].T + M[:2, 2]
    b = figs.get("bend")
    T = mat(b["torso"] if b else figs["torsoM"])
    Ti = np.linalg.inv(T)
    r0 = by(Ti, p)
    if not b or b["hem"] <= b["Y0"]:
        return r0
    P = mat(b["pelvis"])
    y0, hem = b["Y0"], b["hem"]
    r = r0.copy()
    for _ in range(30):
        u = np.clip((r[:, 1] - y0) / (hem - y0), 0, 1)[:, None]
        at = np.stack([r[:, 0], np.full(len(r), hem)], 1)
        n = by(Ti, p - u * (by(P, at) - by(T, at)))
        done = np.abs(n - r).max() < 1e-4
        r = n
        if done:
            break
    under = r[:, 1] >= hem
    r[under] = by(np.linalg.inv(P), p[under])
    return r


def bent_rest(rest, figs, box, scale=SCALE):
    """The rest's torso pieces (RGBA) bent as the pose bends them, ideally: each pixel of the pose's box from where it
    is drawn (undo_bend), so its raster runs as the pose's does."""
    rbox = bbox(rest["alone"])
    if rbox is None:
        return None
    m = 4
    rbox = (rbox[0] - m, rbox[1] - m, rbox[2] + 2 * m, rbox[3] + 2 * m)
    im = render_rgba(rest["torso"], rbox, scale)
    if im is None or im.ndim != 3 or im.shape[2] != 4:
        return None
    h, w = round(box[3] * scale), round(box[2] * scale)
    ys, xs = np.mgrid[0:h, 0:w]
    p = np.stack([(xs.ravel() + 0.5) / scale + box[0], (ys.ravel() + 0.5) / scale + box[1]], 1)
    loc = undo_bend(figs, p)
    rm = rest["torsoM"]
    q = loc @ np.array([[rm[0], rm[2]], [rm[1], rm[3]]]).T + [rm[4], rm[5]]  # (the rest's own torso matrix)
    mx = ((q[:, 0] - rbox[0]) * scale - 0.5).reshape(h, w).astype(np.float32)
    my = ((q[:, 1] - rbox[1]) * scale - 0.5).reshape(h, w).astype(np.float32)
    return cv2.remap(im, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))


def paint_kinks(im, shown, box, scale=SCALE):
    """[{"at", "deg", "off"}] where a line between two paints of im (RGBA) kinks (under CORNER), each paint's patches
    read as the outline's are (refine, points); only where shown (None: wherever im is painted) on both sides."""
    if im is None or im.ndim != 3 or im.shape[2] != 4:
        return []
    rgb, alpha = im[..., :3].astype(float), im[..., 3].astype(float) / 255
    solid = alpha > 0.99
    if not solid.any():
        return []
    cols, counts = np.unique(im[..., :3][solid].reshape(-1, 3), axis=0, return_counts=True)
    pal = cols[counts >= INNER_SHARE * solid.sum()].astype(float)
    if len(pal) < 2:
        return []
    if shown is None:
        shown = alpha > 0.5
    h, w = shown.shape
    lab = lambda q: [round((float(q[0]) + 0.5) / scale + box[0], 3), round((float(q[1]) + 0.5) / scale + box[1], 3)]
    found = []
    for k, c in enumerate(pal):
        sep = min(np.linalg.norm(c - d) for j, d in enumerate(pal) if j != k)
        member = np.clip(1 - np.linalg.norm(rgb - c, axis=2) / max(sep, 1), 0, 1) * (alpha > 0.5)
        member = (member * 255).astype(np.uint8)
        for pts, hole, area in outlines(member):
            if area / scale ** 2 < INNER_MIN:
                continue
            q = refine(resample(pts), member)
            # a point off what is read (the outfit's edge, or something over it) on either side: not a line inside
            t = np.roll(q, -2, axis=0) - np.roll(q, 2, axis=0)
            n = np.stack([-t[:, 1], t[:, 0]], 1) / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
            off_inside = np.zeros(len(q), bool)
            for side in (1, -1):
                r = q + side * n * HIDDEN_PX
                xi, yi = np.clip(np.round(r[:, 0]).astype(int), 0, w - 1), np.clip(np.round(r[:, 1]).astype(int), 0, h - 1)
                off_inside |= ~shown[yi, xi]
            for i, deg, hid, off in points(q, scale, off_inside):
                if hid or abs(deg) >= CORNER or off < FIT_TOL:
                    continue
                at = lab(q[i])
                if any(math.dist(at, f["at"]) < INNER_NEAR / 2 for f in found):
                    continue  # (the same line read from the paint on its other side)
                found.append({"at": at, "deg": round(abs(deg), 1), "off": round(off, 3)})
    return found


def inner_kinks(figs, box, rest, scale=SCALE):
    """[{"at", "deg", "off"}] where a line inside the shirt (between two of its paints, the outfit on both sides and
    nothing over it) kinks and the pose's drawing differs there from the rest's drawing bent as the pose bends it
    (bent_rest): what the drawing of the bend adds (8 straight pieces for a curve, a chord for a bent line, a cut into a
    line), not the drawn shirt's own corners nor the bend itself. (Matching the kinks themselves, by the torso's frame
    or in the same raster, read new ones beside a drawn corner where the two pictures are the same: the corner's turn
    read a little apart, top002, top012, top022, top026.)"""
    if not figs.get("torso") or not figs.get("torsoM") or not rest.get("torso"):
        return []
    im = render_rgba(figs["torso"], box, scale)
    shown = (np.abs(render(figs["bones"], box, scale).astype(int) - TORSO_GREY) <= 3) & (render(figs["visible"], box, scale) > 128)
    pose = paint_kinks(im, shown, box, scale)
    if not pose:
        return []
    ideal = bent_rest(rest, figs, box, scale)
    if ideal is None:
        return pose
    flat = lambda x: x[..., :3].astype(int) * (x[..., 3:4].astype(int) > 127)
    differs = ((np.abs(flat(im) - flat(ideal)).sum(2) > INNER_DIFF) | ((im[..., 3] > 127) != (ideal[..., 3] > 127))).astype(np.uint8)
    k = max(1, round(INNER_HAIR * scale))
    differs = cv2.morphologyEx(differs, cv2.MORPH_OPEN, np.ones((2 * k + 1, 2 * k + 1), np.uint8))  # (an edge's antialiasing apart)
    r = round(INNER_NEAR / 2 * scale)
    out = []
    for f in pose:
        x, y = round((f["at"][0] - box[0]) * scale - 0.5), round((f["at"][1] - box[1]) * scale - 0.5)
        if differs[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].any():
            out.append(f)
    return out


def skin_show(drawn, torso_m=(1, 0, 0, 1, 0, 0)):
    """피부 비침: the base body's skin under a v2 top (page.html bodySkin, <g data-skin="body">) showing as a sliver or a
    hairline past the cloth: what it adds to the figure (drawn with and without it), thinner than 2 × SKIN_OPEN with the
    other skin by it (an arm's, the face's: one with it), SKIN_SHOW_LEN long or more. Round the neck it is kept (a
    V-neck's point is thin by design). The skin drawn whole had its edge on the cloth's as a pink line round the
    shoulders, and stood out past a side bent with the hips."""
    m = re.search(r'<g data-skin="body"[^>]*>', drawn)
    if not m:
        return []
    end = _balanced_g(drawn, m.start())
    k = SKIN_SCALE

    def draw(markup):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{200 * k}" height="{280 * k}" viewBox="0 0 200 280">'
               f'{BACKDROP.sub("", markup, count=1)}</svg>')
        return cv2.imdecode(np.frombuffer(svg_png(svg), np.uint8), cv2.IMREAD_UNCHANGED).astype(int)
    with_, without = draw(drawn), draw(drawn[:m.end()] + drawn[end - len("</g>"):])
    shown = (np.abs(with_ - without).max(axis=2) > 24).astype(np.uint8)
    paints = {c.lower() for c in re.findall(r'fill="(#[0-9a-fA-F]{6})"', drawn[m.end():end])}
    near = set()
    for c in set(re.findall(r'fill="(#[0-9a-fA-F]{6})"', drawn)):
        rgb = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
        if any(max(abs(rgb[i] - int(s[1 + 2 * i:3 + 2 * i], 16)) for i in range(3)) <= SKIN_NEAR for s in paints):
            near.add(c.lower())
    other = np.zeros_like(shown)
    for c in near:
        bgr = np.array([int(c[5:7], 16), int(c[3:5], 16), int(c[1:3], 16)])
        other |= ((np.abs(without[..., :3] - bgr).max(axis=2) < 30) & (without[..., 3] > 200)).astype(np.uint8)
    ker = cv2.getStructuringElement(cv2.MORPH_RECT, (2 * round(SKIN_OPEN * k) + 1,) * 2)
    thin = shown & (1 - cv2.morphologyEx(shown | other, cv2.MORPH_OPEN, ker))
    a, b, c, d, e, f = torso_m
    (x0, y0), (x1, y1) = SKIN_NECK
    neck = [[a * x + c * y + e, b * x + d * y + f] for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    cv2.fillPoly(thin, [np.round(np.array(neck) * k).astype(np.int32)], 0)
    n, _, st, cen = cv2.connectedComponentsWithStats(thin, connectivity=8)
    return [{"kind": "피부 비침", "at": [round(float(cen[i][0]) / k, 3), round(float(cen[i][1]) / k, 3)],
             "length": round(max(int(st[i, 2]), int(st[i, 3])) / k, 2)}
            for i in range(1, n) if max(st[i, 2], st[i, 3]) / k >= SKIN_SHOW_LEN]


def leg_slits(drawn):
    """맨다리 틈 (a bottom only: on a top's figure the neck's, the chin's and a sleeveless shoulder's own corners are
    as narrow): a notch into the figure narrower than 2 × LEG_SLIT_CLOSE, its edge skin (LEG_SLIT_SKIN), LEG_SLIT_LEN
    long or more: the backdrop through a bare leg where its thigh and calf came apart (bottom001 동작05·06: each turned
    on its own, the pose's slid calf opened a slit past the knee's round)."""
    k = SKIN_SCALE
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{200 * k}" height="{280 * k}" viewBox="0 0 200 280">'
           f'{BACKDROP.sub("", drawn, count=1)}</svg>')
    r = cv2.imdecode(np.frombuffer(svg_png(svg), np.uint8), cv2.IMREAD_UNCHANGED).astype(int)
    fig = (r[..., 3] > 128).astype(np.uint8)
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * round(LEG_SLIT_CLOSE * k) + 1,) * 2)
    gap = cv2.morphologyEx(fig, cv2.MORPH_CLOSE, ker) & (1 - fig)
    skin = np.zeros_like(fig)
    for c in {c.lower() for c in re.findall(r'fill="(#[0-9a-fA-F]{6})"', drawn)}:
        rgb = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
        if max(abs(rgb[i] - int(SKIN_BGR[2 - i])) for i in range(3)) > SKIN_NEAR:  # (the lab's skin, the legs' near it)
            continue
        skin |= ((np.abs(r[..., :3] - np.array(rgb[::-1])).max(axis=2) < 30) & (r[..., 3] > 200)).astype(np.uint8)
    n, lab, st, cen = cv2.connectedComponentsWithStats(gap, connectivity=8)
    out = []
    for i in range(1, n):
        length = max(int(st[i, 2]), int(st[i, 3])) / k
        if length < LEG_SLIT_LEN:
            continue
        edge = cv2.dilate((lab == i).astype(np.uint8), np.ones((5, 5), np.uint8)) & fig
        if (edge & skin).sum() > LEG_SLIT_SKIN * max(1, edge.sum()):
            out.append({"kind": "맨다리 틈", "at": [round(float(cen[i][0]) / k, 3), round(float(cen[i][1]) / k, 3)],
                        "length": round(length, 2)})
    return out


def check_pose(figs, rest=None, bottom=False):
    """(result, box) of one pose of poses_of, as main checks it; None when the outfit does not show. rest: the figures
    of the pose the outfit is drawn in (베이직): a line inside the shirt that kinks only as the pose draws it (안쪽 꺾임).
    bottom: the outfit is a bottom (맨다리 틈)."""
    box = bbox(figs["alone"])
    if box is None:
        return None
    res = check(render(figs["visible"], box, SCALE), render(figs["alone"], box, SCALE), box, SCALE,
                render(figs["bones"], box, SCALE))
    res["found"] += apart(figs["drawn"]) + arm_breaks(figs["drawn"], figs.get("arms")) + \
        skin_show(figs["drawn"], figs.get("torsoM") or (1, 0, 0, 1, 0, 0)) + (leg_slits(figs["drawn"]) if bottom else [])
    if rest is not None and rest is not figs:
        for f in inner_kinks(figs, box, rest):
            res["found"].append({"kind": "안쪽 꺾임", "at": f["at"], "deg": f["deg"], "off": f["off"]})
    return res, box


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("items", nargs="+", help="parts v2 outfits, e.g. top/top001")
    ap.add_argument("--page", default=str(DEFAULT_PAGE))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--poses", help="only these poses, comma separated")
    args = ap.parse_args()
    out = Path(args.out)
    report = {}
    for item in args.items:
        rows = {}
        orig = original_mask(item)
        if orig is not None:
            box = bbox(orig.replace("<svg", "<g").replace("</svg>", "</g>"))
            box = box or (0, 0, 200, 280)
            a = alpha_render(orig, box, SCALE)
            res = check(a, None, box, SCALE)
            overlay(orig, res, box, SCALE, out / item / "원본.png")
            rows["원본"] = res
        poses = poses_of(Path(args.page).resolve(), item)
        for pose, figs in poses.items():
            if args.poses and pose not in args.poses.split(","):
                continue
            checked = check_pose(figs, poses.get(REST_POSE), item.startswith("bottom/"))
            if checked is None:
                continue
            res, box = checked
            if pose == REST_POSE:  # (무늬 빠짐: shown with the pose the outfit is drawn in)
                res["found"] += item_pattern_lost(item, poses)
            overlay(figs["drawn"], res, box, SCALE, out / item / f"{pose}.png")
            rows[pose] = res
        report[item] = rows
        for pose, res in rows.items():
            kinds = {}
            for f in res["found"]:
                kinds[f["kind"]] = kinds.get(f["kind"], 0) + 1
            print(f"{item:12} {pose:6} 점 {res['anchors']:4}  " + ("  ".join(f"{k} {v}" for k, v in kinds.items()) or "문제 없음"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
