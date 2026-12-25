"""The 리깅 테스트's frames (파츠 v2: rigSvg of tools/pose_rig_lab/page.html) as one Lottie: build(frames, name).

The page works out hips, knees and elbows anew in every frame, with clips, masks and an outline filter the mobile
players take otherwise (lottie_compat). So the frames are what is read, not the rig: each is resolved to flat painted
shapes (clips cut, masks and the filter worked out by skia-pathops), the shapes are followed from frame to frame, and
each is written as the least that draws it: a rigid piece turning, an outline's points moving, or runs of either shown
in turn. docs/parts-v2.md 「Lottie 내보내기」."""
import difflib
import json
import math
import re
import xml.etree.ElementTree as ET
from functools import lru_cache

import numpy as np
import pathops
from pathops import FillType, LineCap, LineJoin, PathOp, PathVerb
from svgpathtools import Arc

CANVAS = (545, 763)                                # the studio's canvas, px
SCALE = 1 / 0.3665                                 # px a lab unit (the page's 200 x 280 drawing)
OFFSET = np.array([-0.1116, -0.0956]) * SCALE      # px: where the lab's 0, 0 is on it
FPS = 30
TOL = 0.02        # lab units a key may be off (0.055 px)
FIT = 0.035       # lab units an outline drawn again (refit) may be off (0.1 px)
SMALL = 0.15      # lab units: an outline smaller than this is left out (a sliver a clip leaves)
FADE_BANDS = 5    # a line fading in (an arm's behind line) in this many plain bands: a gradient is not in lottie_compat
BACKDROP = "M0 20C"  # the start of the lab's own backdrop, not the avatar's
NOT_READ = "이 화면의 그림을 Lottie로 바꾸지 못했습니다"

IDENTITY = (1, 0, 0, 1, 0, 0)


def mul(a, b):
    return (a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3],
            a[1] * b[2] + a[3] * b[3], a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5])


def at(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


@lru_cache(4096)
def transform(text):
    m = IDENTITY
    for kind, args in re.findall(r"(\w+)\(([^)]*)\)", text or ""):
        a = [float(v) for v in re.split(r"[ ,]+", args.strip())]
        if kind == "matrix":
            n = tuple(a)
        elif kind == "translate":
            n = (1, 0, 0, 1, a[0], a[1] if len(a) > 1 else 0)
        elif kind == "scale":
            n = (a[0], 0, 0, a[-1], 0, 0)
        elif kind == "rotate":
            c, s = math.cos(math.radians(a[0])), math.sin(math.radians(a[0]))
            x, y = (a[1:] + [0, 0])[:2]
            n = (c, s, -s, c, x - c * x + s * y, y - s * x - c * y)
        else:
            raise ValueError(f"{NOT_READ}: transform {kind}")
        m = mul(m, n)
    return m


# ---------------------------------------------------------------- paths
def rdp(points, tol):
    """The points to keep so that straight lines between them stay within tol."""
    keep, todo = [0, len(points) - 1], [(0, len(points) - 1)]
    while todo:
        i, j = todo.pop()
        if j - i < 2:
            continue
        a, n = points[i], points[j] - points[i]
        length, r = np.hypot(*n), points[i + 1:j] - a
        off = np.abs(r[:, 0] * n[1] - r[:, 1] * n[0]) / length if length > 1e-9 else np.hypot(r[:, 0], r[:, 1])
        k = int(off.argmax())
        if off[k] > tol:
            keep.append(i + 1 + k)
            todo += [(i, i + 1 + k), (i + 1 + k, j)]
    return sorted(keep)


def lean(segments, tol=0.008):
    """Runs of short lines (the page draws an edge in steps of 0.08) thinned: skia fails on hundreds of them."""
    out, i, cur = [], 0, None
    while i < len(segments):
        j = i
        while j < len(segments) and segments[j][0] == "L":
            j += 1
        if j - i > 3 and cur is not None:
            q = np.array([cur] + [s[1][0] for s in segments[i:j]], float)
            out += [("L", (tuple(q[k]),)) for k in rdp(q, tol)[1:]]
            cur, i = segments[j - 1][1][0], j
            continue
        out.append(segments[i])
        cur = segments[i][1][-1] if segments[i][1] else cur
        i += 1
    return out


@lru_cache(4096)
def path_segments(d):
    """[(verb, points)], absolute: M, L, C, Q, Z (an arc and S as C)."""
    if re.search(r"[a-df-zT]", d):  # (relative commands and T: the page writes none)
        raise ValueError(f"{NOT_READ}: path")
    out, cur, start = [], (0, 0), (0, 0)
    for c, args in re.findall(r"([MLHVCSQAZ])([^MLHVCSQAZ]*)", d):
        n = [float(v) for v in re.findall(r"-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", args)]
        if c == "Z":
            out.append(("Z", ()))
            cur = start
            continue
        size = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "A": 7}[c]
        for i in range(0, len(n), size):
            p = n[i:i + size]
            if c == "A":
                arc = Arc(complex(*cur), complex(p[0], p[1]), p[2], bool(p[3]), bool(p[4]), complex(p[5], p[6]))
                out += [("C", tuple((z.real, z.imag) for z in (q.control1, q.control2, q.end)))
                        for q in arc.as_cubic_curves(4)]  # (one curve for a half circle is flat at its top)
                cur = (p[5], p[6])
                continue
            p = [p[0], cur[1]] if c == "H" else [cur[0], p[0]] if c == "V" else p
            if c == "S":  # (its first handle: the last curve's second, on the other side)
                back = out[-1][1][1] if out[-1][0] == "C" else cur
                p = [2 * cur[0] - back[0], 2 * cur[1] - back[1], *p]
            points = tuple(zip(p[::2], p[1::2]))
            cur = points[-1]
            if c == "M" and i == 0:
                start = cur
                out.append(("M", points))
            else:
                out.append(("L" if c in "MHV" else "C" if c == "S" else c, points))
    return lean(out)


def outline_d(e):
    """The d of a drawn element."""
    n = {k: float(e.get(k, 0)) for k in ("x", "y", "width", "height", "cx", "cy", "r", "rx", "ry")}
    if e.tag == "path":
        return e.get("d") or ""
    if e.tag == "rect":
        x, y, right, down = n["x"], n["y"], n["x"] + n["width"], n["y"] + n["height"]
        rx, ry = n["rx"] or n["ry"], n["ry"] or n["rx"]  # (one given: the other as it)
        rx, ry = min(rx, n["width"] / 2), min(ry, n["height"] / 2)
        if not rx:
            return f"M{x} {y}H{right}V{down}H{x}Z"
        arc = f"A{rx} {ry} 0 0 1 "
        return (f"M{x + rx} {y}H{right - rx}{arc}{right} {y + ry}V{down - ry}{arc}{right - rx} {down}H{x + rx}{arc}"
                f"{x} {down - ry}V{y + ry}{arc}{x + rx} {y}Z")
    if e.tag in ("circle", "ellipse"):
        rx, ry = (n["r"], n["r"]) if e.tag == "circle" else (n["rx"], n["ry"])
        left, right = n["cx"] - rx, n["cx"] + rx
        return f"M{left} {n['cy']}A{rx} {ry} 0 0 1 {right} {n['cy']}A{rx} {ry} 0 0 1 {left} {n['cy']}Z"
    raise ValueError(f"{NOT_READ}: {e.tag}")


def to_path(d, m=IDENTITY, rule=None):
    p = pathops.Path()
    draw = {"M": p.moveTo, "L": p.lineTo, "C": p.cubicTo, "Q": p.quadTo}
    for verb, points in path_segments(d):
        if verb == "Z":
            p.close()
        else:
            draw[verb](*[v for q in points for v in at(m, *q)])
    p.fillType = FillType.EVEN_ODD if rule == "evenodd" else FillType.WINDING
    return p


def simple(p):
    q = pathops.Path(p)
    q.fillType = p.fillType
    q.simplify(fix_winding=True)
    return q


def area(p):
    return abs(simple(p).area) if list(p) else 0


def combine(a, b, kind, must=True):
    """a and b (both simple) put together, checked: skia gives a wrong shape without an error now and then (a piece left
    out). What is in both and what is in a alone must make a, and with b the union; when they do not, again at another
    size, then with b moved a hair. None (must: ValueError) when no try is right."""
    if not list(a) or not list(b):
        return {PathOp.UNION: a if list(a) else b, PathOp.INTERSECTION: pathops.Path(), PathOp.DIFFERENCE: a}[kind]
    # (tidy, once every plain try has failed: a union can come back lying over itself, its area counted twice there)
    for tidy in (False, True) if must else (False,):
        if tidy:
            a, b = simple(a), simple(b)
        area_a, area_b = abs(a.area), abs(b.area)
        for move, z in ((0, 1), (0, 100), (0, 37.3), (0, 11.7), (1e-3, 53.1), (-1.7e-3, 1), (4e-3, 11.7), (-6e-3, 1), (0.02, 1)):
            x = a.transform(z, 0, 0, z, 0, 0)
            y = b.transform(z, 0, 0, z, move * z, move * 0.7 * z)
            try:
                got = pathops.op(x, y, kind)
                other = pathops.op(x, y, PathOp.DIFFERENCE if kind == PathOp.INTERSECTION else PathOp.INTERSECTION)
                if tidy:
                    got = simple(got)
            except pathops.PathOpsError:
                continue
            rest = abs(other.area) / z / z
            expected = area_a + area_b - rest if kind == PathOp.UNION else area_a - rest
            if abs(expected - abs(got.area) / z / z) <= 0.02 + 0.002 * min(area_a, area_b):
                return got.transform(1 / z, 0, 0, 1 / z, 0, 0)
    if must:
        raise ValueError(f"{NOT_READ}: 도형을 자르는 계산이 맞지 않습니다")
    return None


def stroked(p, width, join=LineJoin.ROUND_JOIN):
    for turn in (0, 0.01, 0.03, 0.1):  # (skia gives up on an outline now and then: again turned a little, then turned back)
        c, s = math.cos(turn), math.sin(turn)
        q = p.transform(c, s, -s, c, 0, 0) if turn else pathops.Path(p)
        q.stroke(width, LineCap.ROUND_CAP, join, 4)
        q.convertConicsToQuads(1e-3)
        try:
            q = simple(q)
        except pathops.PathOpsError:
            continue
        return q.transform(c, -s, s, c, 0, 0) if turn else q
    raise pathops.PathOpsError("no outline of a line")


def grow(p, r):
    """p wider by r all round (narrower for a negative one): feMorphology."""
    return combine(simple(p), stroked(p, 2 * abs(r), LineJoin.MITER_JOIN),
                   PathOp.UNION if r > 0 else PathOp.DIFFERENCE)


# ---------------------------------------------------------------- a frame's markup -> flat painted shapes
class Frame:
    """leaves: [{"p": path, "fill", "op", "key": what it is (its ancestors), "g": its v2 piece, "w": a line's width}],
    back to front."""

    def __init__(self, markup):
        if "<!" in markup:  # (no doctype, so no entities)
            raise ValueError(NOT_READ)
        markup = markup.replace("xlink:", "").replace(' xmlns="http://www.w3.org/2000/svg"', "")
        try:
            root = ET.fromstring(f"<svg>{markup}</svg>")
        except ET.ParseError:
            raise ValueError(NOT_READ) from None
        self.ids = {e.get("id"): e for e in root.iter() if e.get("id")}
        self.clips, self.leaves = {}, []
        self.walk(root, IDENTITY, {"fill": "black", "fill_op": 1.0, "stroke": None, "stroke_op": 1.0,
                                   "width": 1.0, "clip": (), "fade": None, "key": ()}, self.leaves)

    def ref(self, value):
        found = self.ids.get(re.sub(r"url\(#|\)|^#", "", value or ""))
        if found is None:
            raise ValueError(f"{NOT_READ}: {value}")
        return found

    def clip(self, e, m):
        key = (e.get("id"), m)
        if key not in self.clips:
            u = pathops.Path()
            for c in e:
                if c.tag != "g":  # (a group in a clipPath is not drawn: SVG)
                    q = simple(to_path(outline_d(c), mul(m, transform(c.get("transform"))), c.get("clip-rule")))
                    u = combine(u, q, PathOp.UNION)
            if e.get("clip-path"):
                u = combine(u, self.clip(self.ref(e.get("clip-path")), m), PathOp.INTERSECTION)
            self.clips[key] = u
        return self.clips[key]

    def painted(self, group, m, fill, clips, region):
        """`region` (what a mask leaves white) with the group's children painted over it in order."""
        for c in group:
            if c.tag == "defs":
                continue
            f, mm, cl = c.get("fill", fill), mul(m, transform(c.get("transform"))), clips
            if c.get("clip-path"):
                cl = clips + (self.clip(self.ref(c.get("clip-path")), mm),)
            if c.tag == "g" and c.get("filter"):
                got = self.painted(c, mm, f, cl, pathops.Path())
                for x in self.ref(c.get("filter")):
                    if x.tag != "feMorphology":
                        raise ValueError(f"{NOT_READ}: {x.tag}")
                    got = grow(got, (1 if x.get("operator") == "dilate" else -1) * float(x.get("radius")))
                region = combine(region, got, PathOp.UNION)
            elif c.tag == "g":
                region = self.painted(c, mm, f, cl, region)
            else:
                q = simple(to_path(outline_d(c), mm, c.get("fill-rule")))
                for k in cl:
                    q = combine(q, k, PathOp.INTERSECTION)
                region = combine(region, q, PathOp.DIFFERENCE if f in ("#000", "black", "#000000") else PathOp.UNION)
        return region

    def walk(self, e, m, state, out):
        for c in e:
            if c.tag in ("defs", "clipPath", "mask", "filter", "linearGradient"):
                continue
            opacity = float(c.get("opacity", 1))
            if opacity <= 0.002:
                continue
            if opacity < 1:
                whole = []
                self.draw(c, m, state, whole)
                out += [{**leaf, "op": leaf["op"] * opacity} for leaf in apart(whole)]
            else:
                self.draw(c, m, state, out)

    def draw(self, c, m, state, out):
        s, mm = dict(state), mul(m, transform(c.get("transform")))
        for key, name in (("fill", "fill"), ("stroke", "stroke")):
            s[key] = c.get(name, s[key])
        for key, name in (("fill_op", "fill-opacity"), ("stroke_op", "stroke-opacity"), ("width", "stroke-width")):
            s[key] = float(c.get(name, s[key]))
        name = re.sub(r"-d[a-z0-9]+$", "", c.get("id") or "")  # (the page ends ids with the drawing's hash)
        s["key"] += ((c.tag, name, c.get("data-v2"), c.get("data-shoe"), c.get("data-bone")),)
        if c.get("clip-path"):
            s["clip"] += (self.clip(self.ref(c.get("clip-path")), mm),)
        if c.get("mask"):
            self.mask(self.ref(c.get("mask")), mm, s)
        if c.tag == "g":
            self.walk(c, mm, s, out)
        elif c.tag == "use":  # (the outline filter's: a ring round what it uses)
            body, u = [], pathops.Path()
            self.walk([self.ref(c.get("href"))], mm, {**state, "clip": (), "fade": None}, body)
            for b in body:
                u = combine(u, simple(b["p"]), PathOp.UNION)
            f = self.ref(c.get("filter"))
            flood = next(x for x in f if x.tag == "feFlood")
            ring = combine(grow(u, float(f[0].get("radius"))), u, PathOp.DIFFERENCE)
            self.leaf(ring, {**s, "fill": flood.get("flood-color"), "fill_op": float(flood.get("flood-opacity"))}, out)
        elif not (c.get("d") or "").startswith(BACKDROP):
            d = outline_d(c)
            if s["fill"] != "none":
                self.leaf(to_path(d, mm, c.get("fill-rule")), s, out)
            if s["stroke"] not in (None, "none"):
                p, width = to_path(d, mm), s["width"] * math.sqrt(abs(mm[0] * mm[3] - mm[1] * mm[2]))
                line = {**s, "fill": s["stroke"], "fill_op": s["stroke_op"], "key": s["key"] + (("stroke",) * 5,)}
                if s["clip"]:
                    self.leaf(stroked(p, width), line, out)
                else:
                    self.leaf(p, line, out, width)

    def mask(self, mask, m, state):
        only = mask[0] if len(mask) == 1 else None
        if only is None or not (only.get("fill") or "").startswith("url"):
            state["clip"] += (self.painted(mask, m, "black", (), pathops.Path()),)
            return
        g = self.ref(only.get("fill"))  # (a gradient, clear to white along its line)
        state["fade"] = [at(m, float(g.get(a)), float(g.get(b))) for a, b in (("x1", "y1"), ("x2", "y2"))]
        state["clip"] += (simple(to_path(only.get("d"), m)),)

    def leaf(self, p, s, out, width=None):
        whole = area(p)
        for k in s["clip"]:
            cut = combine(simple(p), k, PathOp.INTERSECTION)
            if abs(area(cut) - area(p)) > max(2e-3, 1e-4 * whole):  # (a clip that takes nothing leaves it as drawn)
                p = cut
        made = {"p": p, "fill": s["fill"], "op": s["fill_op"], "key": s["key"], "w": width,
                "g": next((k[2] for k in s["key"] if k[2]), None)}
        if not s["fade"]:
            out.append(made)
            return
        a, b = np.array(s["fade"])
        along, far = b - a, 1000 / max(np.hypot(*(b - a)), 1e-6)
        side = np.array([-along[1], along[0]]) * far
        for i in range(FADE_BANDS):
            u, v = a + along * i / FADE_BANDS, a + along * ((i + 1) / FADE_BANDS if i < FADE_BANDS - 1 else far)
            band = pathops.Path()
            band.moveTo(*(u - side)), band.lineTo(*(u + side)), band.lineTo(*(v + side)), band.lineTo(*(v - side))
            band.close()
            out.append({**made, "p": combine(simple(p), simple(band), PathOp.INTERSECTION),
                        "op": made["op"] * (i + 0.5) / FADE_BANDS, "key": made["key"] + ((f"fade{i}",) * 5,)})


def apart(leaves):
    """A group's shapes with nothing of one under another, so the group's opacity can be given to each: a Lottie group's
    is laid on its shapes one by one (lottie-web, Android), and what lay under showed through."""
    out, cover = [], pathops.Path()
    for leaf in reversed(leaves):
        whole = stroked(leaf["p"], leaf["w"]) if leaf["w"] else simple(leaf["p"])
        seen = combine(whole, cover, PathOp.DIFFERENCE)
        if area(whole) - area(seen) > 2e-3:
            leaf = {**leaf, "p": seen, "w": None}
        if leaf["op"] >= 0.999:
            cover = combine(cover, whole, PathOp.UNION)
        out.append(leaf)
    return out[::-1]


def merged(leaves):
    """Neighbours of one paint and one v2 piece, opaque, as one shape (no seam between them)."""
    out = []
    for leaf in leaves:
        if leaf["w"] is None and not list(leaf["p"]):
            continue
        last = out[-1] if out else None
        if last and leaf["g"] and last["g"] == leaf["g"] and last["fill"] == leaf["fill"] \
                and last["w"] is None and leaf["w"] is None and min(last["op"], leaf["op"]) >= 0.999:
            u = combine(simple(last["p"]), simple(leaf["p"]), PathOp.UNION, must=False)
            if u is not None:
                out[-1] = {**last, "p": u}
                continue
        out.append(leaf)
    return out


# ---------------------------------------------------------------- outlines followed from frame to frame
def outlines(p):
    """[(points (n, 3, 2): the vertex, its in and out handles, absolute; closed)]"""
    out, cur = [], None

    def end(closed):
        nonlocal cur
        if cur and closed and len(cur) > 1 and np.hypot(*np.subtract(cur[0][0], cur[-1][0])) < 1e-4:
            cur[0][1] = cur[-1][1]
            cur.pop()
        if cur and len(cur) > 1:
            out.append((np.array(cur, float), closed))
        cur = None

    for verb, q in p:
        if verb == PathVerb.MOVE:
            end(False)
            cur = [[q[0]] * 3]
        elif verb == PathVerb.LINE:
            cur.append([q[0]] * 3)
        elif verb == PathVerb.CUBIC:
            cur[-1][2] = q[0]
            cur.append([q[2], q[1], q[2]])
        elif verb == PathVerb.QUAD:
            a, c, b = np.array(cur[-1][0]), np.array(q[0]), np.array(q[1])
            cur[-1][2] = tuple(a + (c - a) * 2 / 3)
            cur.append([tuple(b), tuple(b + (c - b) * 2 / 3), tuple(b)])
        elif verb == PathVerb.CLOSE:
            end(True)
    end(False)
    return out


def match(before, now):
    """now's outlines laid point to point on before's (a closed outline may start anywhere), or None."""
    if len(before) != len(now):
        return None
    left, out = list(range(len(now))), []
    for a, closed in before:
        best = None
        for j in left:
            b, b_closed = now[j]
            if b_closed != closed or len(a) != len(b):
                continue
            for r in range(len(b)) if closed else (0,):
                x = np.roll(b, -r, axis=0)
                d = np.abs(a[:, 0] - x[:, 0]).max()
                if best is None or d < best[0]:
                    best = (d, j, x)
        if best is None or best[0] > 9:
            return None
        left.remove(best[1])
        out.append((best[2], closed))
    return out


def dense(c, closed, step=0.12):
    """An outline as points, `step` apart at most."""
    n, out = len(c), []
    for i in range(n if closed else n - 1):
        p0, p1, p2, p3 = c[i][0], c[i][2], c[(i + 1) % n][1], c[(i + 1) % n][0]
        length = np.hypot(*(p1 - p0)) + np.hypot(*(p2 - p1)) + np.hypot(*(p3 - p2))
        u = np.linspace(0, 1, max(1, int(np.ceil(length / step))), endpoint=False)[:, None]
        d = p3 - p0
        flat = max(abs(d[0] * r[1] - d[1] * r[0]) for r in (p1 - p0, p2 - p0)) < 1e-4 * max(np.hypot(*d), 1)
        out.append(p0 + d * u if flat else
                   (1 - u) ** 3 * p0 + 3 * (1 - u) ** 2 * u * p1 + 3 * (1 - u) * u * u * p2 + u ** 3 * p3)
    if not closed:
        out.append(c[-1:, 0])
    q = np.concatenate(out)
    gap = np.hypot(*np.diff(q, axis=0, append=q[:1]).T)
    return q[np.r_[True, gap[:-1] > 1e-6]]


def corners(q, closed, deg=22, reach=0.45):
    """Where a dense outline turns more than deg within `reach` either way (an open one: its ends)."""
    n = len(q)
    if not closed:
        return [0, n - 1]
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(np.r_[q, q[:1]], axis=0).T))]
    length = s[-1]
    reach = min(reach, length / 8)
    around, points = np.r_[s[:-1] - length, s[:-1], s[:-1] + length], np.r_[q, q, q]

    def on(x):
        return np.stack([np.interp(x, around, points[:, 0]), np.interp(x, around, points[:, 1])], 1)

    a, b = q - on(s[:-1] - reach), on(s[:-1] + reach) - q
    turn = np.abs(np.degrees(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(1))))
    out = []
    for i in np.argsort(-turn):
        if turn[i] < deg:
            break
        if all(min(abs(s[i] - s[j]), length - abs(s[i] - s[j])) > reach for j in out):
            out.append(int(i))
    return sorted(out)


def cubics(q, m):
    """The stretch of points q as m cubics of equal lengths, its ends kept: (their points, how far off)."""
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]
    if s[-1] < 1e-9:
        return np.repeat(q[:1], m * 3 + 1, 0), 0.0
    n = max(m * 8, 24)
    g = np.linspace(0, 1, n + 1)
    y = np.stack([np.interp(g, s / s[-1], q[:, 0]), np.interp(g, s / s[-1], q[:, 1])], 1)
    ends = np.linspace(0, n, m + 1).round().astype(int)
    tangent = []
    for k in ends:
        d = y[min(n, k + 1)] - y[max(0, k - 1)]
        tangent.append(d / max(np.hypot(*d), 1e-9))
    out, off = [y[0]], 0.0
    for i in range(m):
        z = y[ends[i]:ends[i + 1] + 1]
        v, p0, p3 = np.linspace(0, 1, len(z)), z[0], z[-1]
        b0, b1, b2, b3 = (1 - v) ** 3, 3 * (1 - v) ** 2 * v, 3 * (1 - v) * v * v, v ** 3
        r = z - np.outer(b0, p0) - np.outer(b3, p3)
        if m > 1:  # (tangents shared where two meet)
            lines = np.stack([np.outer(b1, tangent[i]).ravel(), np.outer(b2, -tangent[i + 1]).ravel()], 1)
            h = np.linalg.lstsq(lines, (r - np.outer(b1, p0) - np.outer(b2, p3)).ravel(), rcond=None)[0]
            c1, c2 = p0 + tangent[i] * h[0], p3 - tangent[i + 1] * h[1]
        else:
            c1, c2 = np.linalg.lstsq(np.stack([b1, b2], 1), r, rcond=None)[0]
        off = max(off, np.abs(np.outer(b1, c1) + np.outer(b2, c2) - r).max())
        out += [c1, c2, p3]
    return np.array(out), off


def follow(before, marks, now):
    """now's outlines ([(dense points, closed)]) in before's order, and before's corners found on them; None when a
    corner is new or they are not in their order."""
    left, order, found = list(range(len(now))), [], []
    for (a, _), corner in zip(before, marks):
        k = min(left, key=lambda k: np.hypot(*(now[k][0].mean(0) - a.mean(0))))  # (the nearest middle)
        left.remove(k)
        q, closed = now[k]
        moved = q.mean(0) - a.mean(0)
        near, new = corners(q, closed, deg=10), []
        for c in corner:
            p = a[c] + moved
            gap = [np.hypot(*(q[x] - p)) for x in near]
            b = int(np.argmin(gap)) if near else -1
            new.append(near[b] if near and gap[b] < 1.2 and near[b] not in new
                       else int(np.hypot(*(q - p).T).argmin()))
        r = new.index(min(new))
        turned = new[r:] + new[:r]
        if any(x >= y for x, y in zip(turned, turned[1:])) or \
                any(min(np.hypot(*(q[s] - q[x])) for x in new) > 0.25 for s in corners(q, closed, deg=30)):
            return None
        order.append((q, closed))
        found.append(new)
    return order, found


def refit(frames):
    """frames: one shape's outlines in each frame, their points changing in number -> [(first frame, outlines per
    frame)]: runs whose outlines are drawn again with the same points in each, between the corners they share."""
    points, out, i = [[(dense(c, z), z) for c, z in o] for o in frames], [], 0
    while i < len(points):
        orders, marks, j = [points[i]], [[corners(q, z) or [0] for q, z in points[i]]], i + 1
        while j < len(points) and [z for _, z in points[j]] == [z for _, z in points[i]]:
            got = follow(orders[-1], marks[-1], points[j])
            if got is None:
                break
            orders.append(got[0])
            marks.append(got[1])
            j += 1
        drawn = [[] for _ in orders]
        for k, (_, closed) in enumerate(orders[0]):
            count, parts = len(marks[0][k]), [[] for _ in orders]
            for s in range(count if closed else count - 1):
                stretches = []
                for order, mark in zip(orders, marks):
                    q, a, b = order[k][0], mark[k][s], mark[k][(s + 1) % count]
                    stretches.append(q[a:b + 1] if b > a else np.r_[q[a:], q[:b + 1]])
                for m in (1, 2, 3, 4, 6, 8, 12, 16):  # (as few as fit every frame)
                    fit = [cubics(x, m) for x in stretches]
                    if max(f[1] for f in fit) < FIT:
                        break
                for part, f in zip(parts, fit):
                    part.append(f[0])
            for frame, part in zip(drawn, parts):
                v = []
                for a, x in enumerate(part):
                    came = part[a - 1][-2] if a or closed else x[0]
                    v += [[x[h], x[h - 1] if h else came, x[h + 1]] for h in range(0, len(x) - 1, 3)]
                if not closed:
                    v.append([part[-1][-1], part[-1][-2], part[-1][-1]])
                frame.append((np.array(v), closed))
        out.append((i, drawn))
        i = j
    return out


def runs_of(track):
    """A track [(frame, leaf)] as runs [[(frame, leaf, outlines)]]: frames in a row, the same points in each."""
    spans = []
    for t, leaf in track:
        o = [(c, z) for c, z in outlines(leaf["p"]) if leaf["w"] or np.ptp(c[:, 0], axis=0).max() > SMALL]
        if o and spans and spans[-1][-1][0] == t - 1:
            spans[-1].append((t, leaf, o))
        elif o:
            spans.append([(t, leaf, o)])
    out = []
    for span in spans:
        own = [[span[0]]]
        for t, leaf, o in span[1:]:
            same = match(own[-1][-1][2], o)
            if same is None:
                own.append([(t, leaf, o)])
            else:
                own[-1].append((t, leaf, same))
        if len(own) > 1:
            again = refit([x[2] for x in span])
            if len(again) < len(own):
                own = [[(*span[i + k][:2], o) for k, o in enumerate(drawn)] for i, drawn in again]
        out += own
    return out


def tracks_of(frames):
    """frames: the leaves of each -> [[(frame, leaf)]], back to front: each shape followed by what it is and where it
    lies among the rest."""
    def sign(leaf):
        return leaf["key"], leaf["w"] is None

    order, tracks = [], []
    for t, leaves in enumerate(frames):
        a, b, now = [sign(tracks[i][-1][1]) for i in order], [sign(x) for x in leaves], []
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, False).get_opcodes():
            now += order[i1:i2]
            if tag == "equal":
                for i, j in zip(order[i1:i2], range(j1, j2)):
                    tracks[i].append((t, leaves[j]))
            else:
                for j in range(j1, j2):
                    now.append(len(tracks))
                    tracks.append([(t, leaves[j])])
        order = now
    return [tracks[i] for i in order]


# ---------------------------------------------------------------- Lottie
def rounded(values, digits=2):
    return [int(v) if v == int(v) else v for v in (round(float(v), digits) for v in values)]  # (0, not -0.0: a fifth of a file)


def color(text):
    h = {"black": "000000", "white": "ffffff"}.get(text) or text.removeprefix("#")
    if not re.fullmatch(r"[0-9a-fA-F]{3}|[0-9a-fA-F]{6}", h):
        raise ValueError(f"{NOT_READ}: {text}")
    h = h if len(h) == 6 else "".join(x * 2 for x in h)
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


EASE_X = (0, 1 / 6, 1 / 3, 1 / 2, 2 / 3, 5 / 6, 1)  # where an eased key's two handles may stand in time


@lru_cache(None)
def eases(n):
    """For a stretch of n frames, each pair of handle times: (x1, x2, the frames' values from the end alone, the rows
    that give the values from y1 and y2, and their pseudo-inverse)."""
    want, out = np.arange(1, n) / n, []
    for x1 in EASE_X:
        for x2 in EASE_X:
            lo, hi = np.zeros(n - 1), np.ones(n - 1)
            for _ in range(24):
                s = (lo + hi) / 2
                under = 3 * (1 - s) ** 2 * s * x1 + 3 * (1 - s) * s * s * x2 + s ** 3 < want
                lo, hi = np.where(under, s, lo), np.where(under, hi, s)
            rows = np.stack([3 * (1 - s) ** 2 * s, 3 * (1 - s) * s * s], 1)
            out.append((x1, x2, s ** 3, rows, np.linalg.pinv(rows)))
    return out


def eased(x, i, j, tol):
    """(x1, y1, x2, y2) of one eased move from x[i] to x[j] that keeps every frame between within tol; else None."""
    if j - i < 2:
        return 0, 0, 1, 1
    d, r = x[j] - x[i], x[i + 1:j] - x[i]
    size, reach = d @ d, np.abs(d).max()
    if reach < 1e-9:
        return (0, 0, 1, 1) if np.abs(r).max() <= tol else None
    w = r @ d / size                                  # how far along each frame is
    if np.abs(r - w[:, None] * d).max() > tol * 0.7:  # (off the straight way: no easing brings it back)
        return None
    if np.abs(r - (np.arange(1, j - i) / (j - i))[:, None] * d).max() <= tol:
        return 0, 0, 1, 1
    best = None
    for x1, x2, end, rows, inverse in eases(j - i):
        y = np.round((inverse @ (w - end)).clip(0, 1), 2)
        off = np.abs(end + rows @ y - w).max()
        if best is None or off < best[0]:
            best = off, x1, y[0], x2, y[1]
    _, x1, y1, x2, y2 = best
    end, rows = next((e, r) for a, b, e, r, _ in eases(j - i) if (a, b) == (x1, x2))
    if np.abs(r - (end + rows @ (y1, y2))[:, None] * d).max() > tol:
        return None
    return round(x1, 3), float(y1), round(x2, 3), float(y2)


def keyed(times, values, tol, write):
    """A property: `values` a frame (the frames in a row), its keys as few as keep the eased moves between them within
    tol."""
    x = np.asarray(values, float).reshape(len(times), -1)
    if np.abs(x - x[0]).max() <= tol / 2:
        v = write(x[0])
        return {"a": 0, "k": v[0] if isinstance(v, list) and len(v) == 1 else v}
    last, i, moves = len(times) - 1, 0, []
    while i < last:
        far, how, step = i + 1, (0, 0, 1, 1), 1
        while step:  # (on by twice as much while it fits, then by half: the farthest one move reaches)
            j = min(last, far + step)
            got = eased(x, i, j, tol) if j > far else None
            if got:
                far, how, step = j, got, step * 2
            else:
                step = step // 2 if j - far > 1 or step > 1 else 0
        moves.append((i, how))
        i = far
    keys = []
    for i, how in [*moves, (last, None)]:
        v = write(x[i])
        n = 1 if isinstance(v, dict) else len(v)
        key = {"t": times[i], "s": [v] if isinstance(v, dict) else v}
        if how:
            x1, y1, x2, y2 = how
            key.update(o={"x": [x1] * n, "y": [y1] * n}, i={"x": [x2] * n, "y": [y2] * n})
        keys.append(key)
    return {"a": 1, "k": keys}


def shape_of(outline):
    c, closed = outline

    def write(values):
        q = values.reshape(len(c), 3, 2) * SCALE + OFFSET
        return {"c": closed, "v": [rounded(v, 1) for v in q[:, 0]], "i": [rounded(v, 1) for v in q[:, 1] - q[:, 0]],
                "o": [rounded(v, 1) for v in q[:, 2] - q[:, 0]]}
    return write


def group_of(run, last):
    """A run as one shape group: a rigid piece turned, moved and sized, or its points moving."""
    times, first = [x[0] for x in run], run[0][1]
    full = [np.concatenate([c.reshape(-1, 2) for c, _ in x[2]]) for x in run]
    a = full[0][:, 0] + 1j * full[0][:, 1]
    middle = a.mean()
    spread, laid = (np.abs(a - middle) ** 2).sum(), []
    for f in full:  # (the turn and size, and the move, that lay the first frame's points on this one's)
        b = f[:, 0] + 1j * f[:, 1]
        z = (np.conj(a - middle) * (b - b.mean())).sum() / spread if spread > 1e-9 else 1  # (a line of no length yet)
        laid.append((z, b.mean(), np.abs(z * (a - middle) + b.mean() - b).max()))
    still = {"a": 0, "k": [0, 0]}
    tr = {"ty": "tr", "p": still, "a": still, "s": {"a": 0, "k": [100, 100]}, "r": {"a": 0, "k": 0}}
    size = np.ones(len(run))
    if max(x[2] for x in laid) < TOL * 1.5:
        size = np.maximum(np.abs([x[0] for x in laid]), 1e-3)
        radius = np.abs(a - middle).max() + 1
        turn = np.degrees(np.unwrap(np.angle([x[0] for x in laid])))
        tr["a"] = {"a": 0, "k": rounded(np.array([middle.real, middle.imag]) * SCALE + OFFSET, 3)}
        tr["p"] = keyed(times, [(x[1].real, x[1].imag) for x in laid], TOL, lambda v: rounded(v * SCALE + OFFSET, 3))
        tr["r"] = keyed(times, turn, math.degrees(TOL / radius), lambda v: rounded(v, 3))
        tr["s"] = keyed(times, size, TOL / radius, lambda v: rounded([v[0] * 100] * 2, 3))
        items = [{"ty": "sh", "ks": {"a": 0, "k": shape_of(o)(o[0])}} for o in run[0][2]]
    else:
        def morphs(outlines):
            return [{"ty": "sh", "ks": keyed(times, [o[k].ravel() for o in outlines], TOL, shape_of(o))}
                    for k, o in enumerate(run[0][2])]
        items = morphs([[c for c, _ in x[2]] for x in run])
        # or its turn and move apart from what its points do besides (the hair's ends on a turning head): the shorter
        spin = np.unwrap(np.angle([x[0] for x in laid]))
        radius, two = np.abs(a - middle).max() + 1, np.array([middle.real, middle.imag])
        turned = {"a": {"a": 0, "k": rounded(two * SCALE + OFFSET, 3)},
                  "p": keyed(times, [(x[1].real, x[1].imag) for x in laid], TOL, lambda v: rounded(v * SCALE + OFFSET, 3)),
                  "r": keyed(times, np.degrees(spin), math.degrees(TOL / radius), lambda v: rounded(v, 3))}
        back = []
        for x, (_, b, _), q in zip(run, laid, spin):
            c, s = math.cos(q), math.sin(q)
            back.append([(o - (b.real, b.imag)) @ np.array([[c, -s], [s, c]]) + two for o, _ in x[2]])
        apart = morphs(back)
        if len(json.dumps([apart, turned])) < len(json.dumps(items)):
            items = apart
            tr.update(turned)
    paint = {"c": keyed(times, [color(x[1]["fill"]) for x in run], 0.004, lambda v: rounded([*v, 1], 4)),
             "o": keyed(times, [x[1]["op"] * 100 for x in run], 0.5, rounded)}
    if first["w"]:  # (a group's size widens its line too)
        width = keyed(times, [x[1]["w"] / s for x, s in zip(run, size)], 0.01, lambda v: rounded(v * SCALE))
        items.append({"ty": "st", **paint, "w": width, "lc": 2, "lj": 2})
    else:
        items.append({"ty": "fl", **paint, "r": 2 if first["p"].fillType == FillType.EVEN_ODD else 1})
    start, end = times[0], times[-1]
    shown = [{"t": 0, "s": [0], "h": 1}] if start else []
    if start or end < last:
        shown.append({"t": start, "s": [100], "h": 1})
    if end < last:
        shown.append({"t": end + 1, "s": [0], "h": 1})
    tr["o"] = {"a": 1, "k": shown} if shown else {"a": 0, "k": 100}
    name = next((k[1] or k[2] for k in reversed(first["key"]) if k[1] or k[2]), "")
    return {"ty": "gr", "nm": name, "it": [*items, tr]}


def build(frames, name):
    """The Lottie of the page's frames (markup, one a frame at FPS; the last is where the motion starts again, so it is
    not played). ValueError, in Korean, for frames that cannot be read or worked out."""
    try:
        leaves = [merged(Frame(f).leaves) for f in frames]
    except pathops.PathOpsError:
        raise ValueError(f"{NOT_READ}: 도형을 자르는 계산이 되지 않습니다") from None
    except (AttributeError, IndexError, KeyError, StopIteration, TypeError):  # (not drawn as the page draws)
        raise ValueError(NOT_READ) from None
    last = len(frames) - 1
    groups = [group_of(run, last) for track in tracks_of(leaves) for run in runs_of(track)]
    zero = {"a": 0, "k": [0, 0, 0]}
    layer = {"ddd": 0, "ind": 1, "ty": 4, "nm": "avatar", "sr": 1,
             "ks": {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0}, "p": zero, "a": zero,
                    "s": {"a": 0, "k": [100, 100, 100]}},
             "ao": 0, "shapes": groups[::-1], "ip": 0, "op": last, "st": 0, "bm": 0}
    return {"v": "5.7.0", "fr": FPS, "ip": 0, "op": last, "w": CANVAS[0], "h": CANVAS[1], "nm": name, "ddd": 0,
            "assets": [], "layers": [layer]}
