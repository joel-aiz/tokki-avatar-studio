"""Bake the studio's SMIL (export_svg's forms) into a still template plus per-frame values.

Every <animate>/<animateTransform> goes; its parent gets the attribute as a token {{i}}, and values[i] holds the
attribute's text at each frame 0..frames (SMIL's spline/linear timing, numbers and #colors interpolated). An
animation whose value never changes is written in place. Chrome draws a SMIL-animated group snapped to whole pixels
(the studio face shook against the smoothly moving head); stills move smoothly."""
import re
import xml.etree.ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
NUM = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", re.I)


def bezier_y(x1, y1, x2, y2, u):
    """keySplines: the eased share at time share u (solve x(s) = u by bisection)."""
    lo, hi = 0.0, 1.0
    for _ in range(40):
        s = (lo + hi) / 2
        x = 3 * (1 - s) ** 2 * s * x1 + 3 * (1 - s) * s * s * x2 + s ** 3
        lo, hi = (s, hi) if x < u else (lo, s)
    s = (lo + hi) / 2
    return 3 * (1 - s) ** 2 * s * y1 + 3 * (1 - s) * s * s * y2 + s ** 3


def mix_text(a, b, k):
    """Two values of the same shape (numbers in the same places, or #rrggbb colors) mixed by k."""
    if a.startswith("#") and b.startswith("#"):
        ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
        cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
        return "#" + "".join(f"{round(x + (y - x) * k):02x}" for x, y in zip(ca, cb))
    nb = [float(v) for v in NUM.findall(b)]
    it = iter(nb)
    return NUM.sub(lambda m: f"{(lambda x, y: x + (y - x) * k)(float(m.group(0)), next(it)):.2f}".rstrip("0").rstrip("."), a)


def value_at(anim, t):
    vals = anim.get("values").split(";")
    times = [float(v) for v in anim.get("keyTimes").split(";")]
    if t <= times[0]:
        return vals[0]
    if t >= times[-1]:
        return vals[-1]
    i = max(j for j in range(len(times) - 1) if times[j] <= t)
    u = (t - times[i]) / ((times[i + 1] - times[i]) or 1)
    if anim.get("calcMode") == "spline":
        x1, y1, x2, y2 = map(float, anim.get("keySplines").split(";")[i].split())
        u = bezier_y(x1, y1, x2, y2, u)
    return mix_text(vals[i], vals[i + 1], u)


def bake(markup, frames):
    root = ET.fromstring(f'<g xmlns="{SVG}">{markup}</g>')
    parents = {c: p for p in root.iter() for c in p}
    values = []
    for anim in [e for e in root.iter() if e.tag in (f"{{{SVG}}}animate", f"{{{SVG}}}animateTransform")]:
        parent = parents[anim]
        attr = anim.get("attributeName")
        kind = anim.get("type")
        per = [value_at(anim, f / frames) for f in range(frames + 1)]
        if kind:
            per = [f"{kind}({v})" for v in per]
        parent.remove(anim)
        if len(set(per)) == 1:
            parent.set(attr, per[0])
        else:
            parent.set(attr, f"{{{{{len(values)}}}}}")
            values.append(per)
    inner = "".join(ET.tostring(c, encoding="unicode") for c in root)
    return inner, values
