"""Parts v2 from an outfit drawn for the studio (docs/parts-v2.md): the studio's own cut into regions (regions.py,
splitting.py: torso, arm L, arm R), each arm cut again at its elbow into an upper and a fore piece, and each piece
drawn on past its joints as a round cap half the sleeve wide (a bent elbow or a turned shoulder shows no gap).

The pieces stay where the studio draws them (in the lab's units: the studio canvas × 0.3665, as the studio face is
put on the lab), with the studio's arm joints, so the lab page lays each piece on its bone at its rest pose
(page.html: v2Pieces). Paint is kept as drawn, and a path the catalog recolors keeps its data-color.

    AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python tools/pose_rig_lab/parts_v2.py out.json top/top001 ...
"""
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pathops

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline"))
import catalog_rig  # noqa: E402
import splitting  # noqa: E402
from catalog_model import Catalog  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"
LAB = (0.3665, 0.1116, 0.0956)  # studio canvas -> lab: scale, x, y (the studio face's xform, studio_motions.py)
FAR = 400.0                      # canvas px: "off the arm" for the half planes cutting at the elbow
CAP_STEPS = 24
TORSO, ARM_L, ARM_R = "1", "2", "3"


def lab(p):
    return [round(float(p[0]) * LAB[0] + LAB[1], 3), round(float(p[1]) * LAB[0] + LAB[2], 3)]


def circle(c, r):
    p = pathops.Path()
    for k in range(CAP_STEPS):
        a = 2 * np.pi * k / CAP_STEPS
        (p.moveTo if k == 0 else p.lineTo)(c[0] + r * np.cos(a), c[1] + r * np.sin(a))
    p.close()
    return p


def half_plane(point, axis, side):
    """The side (+1 toward the hand, -1 toward the shoulder) of the line through point across the axis."""
    n = np.array([-axis[1], axis[0]])
    a, b = point + n * FAR, point - n * FAR
    return splitting._polygon([a, b, b + axis * FAR * side, a + axis * FAR * side])


def op(a, b, kind):
    return pathops.op(a, b, kind)


def span_across(piece, point, axis):
    """(middle, half width) of the piece across the axis at point: its width where it is cut there."""
    n = np.array([-axis[1], axis[0]])
    band = op(piece, splitting._polygon([point + n * FAR + axis * 0.4, point - n * FAR + axis * 0.4,
                                         point - n * FAR - axis * 0.4, point + n * FAR - axis * 0.4]),
              pathops.PathOp.INTERSECTION)
    pts = np.array([q for _, qs in band for q in qs], float)
    if not len(pts):
        return None
    t = (pts - point) @ n
    return point + n * (t.max() + t.min()) / 2, (t.max() - t.min()) / 2


def torso_shape(rig, owned):
    """The item's torso pieces (region 1) as one shape (canvas px)."""
    out = pathops.Path()
    for part in rig.parts:
        if part["name"] in owned and "~" not in part["name"]:
            for el in ET.parse(ROOT / part["svg"]).getroot().iter(f"{NS}path"):
                if el.get("data-region") == TORSO and el.get("fill") not in (None, "none"):
                    out = op(out, splitting._to_pathops(el.get("d"), el.get("fill-rule"), (0, 0)), pathops.PathOp.UNION)
    return out


COLLAR_DOWN = 3.0  # canvas px below the torso's top where the neck's sides are read
PIT_DOWN = 3.0     # canvas px below the armpit where the torso's side is read
SIDE_FIT = 25.0    # canvas px below the armpit of the second row read: the side's slope, carried up to the shoulder


def shoulder_cuts(geo, torso):
    """{side: the shoulder's part of the torso}: outward of the seam from the armpit (the torso's own side there)
    straight up the side to the shoulder's height, then in to the neck's side; above the armpit."""
    pts = np.array([q for _, qs in torso for q in qs], float)
    if not len(pts):
        return {}
    y = pts[:, 1].min() + COLLAR_DOWN
    band = op(torso, splitting._polygon([(-FAR, y - 0.5), (FAR * 2, y - 0.5), (FAR * 2, y + 0.5), (-FAR, y + 0.5)]),
              pathops.PathOp.INTERSECTION)
    row = np.array([q for _, qs in band for q in qs], float)
    mid = geo["torso_x"]
    cuts = {}
    for side, sign in (("L", -1), ("R", 1)):
        near = row[(row[:, 0] - mid) * sign > 0, 0] if len(row) else []
        if not len(near):
            continue
        neck = np.array([near.min() if sign > 0 else near.max(), y])  # the neck's side: the shoulder's inner end
        # the armpit: the torso piece's own side just below the armpit (the shirt's side seam). The body's arm edge
        # there lay inside it, and the torso's side stepped out under the cut
        ay = float(geo["armpit_y"])

        def side_x(row_y):
            band = op(torso, splitting._polygon([(-FAR, row_y - 0.5), (FAR * 2, row_y - 0.5),
                                                 (FAR * 2, row_y + 0.5), (-FAR, row_y + 0.5)]), pathops.PathOp.INTERSECTION)
            xs = np.array([q[0] for _, qs in band for q in qs], float)
            xs = xs[(xs - mid) * sign > 0]
            return (xs.max() if sign > 0 else xs.min()) if len(xs) else None

        pit_x = side_x(ay + PIT_DOWN)
        if pit_x is None:
            pit_x = float(np.polyval(geo["inner_edges"][side], ay))
        pit = np.array([pit_x, ay])
        # the side seam goes on straight up past the shoulder: the torso keeps its top between its sides, the arm
        # takes the round shoulder outside them. Cut in to the neck (straight from the armpit, or from the shoulder's
        # height), the torso narrowed upward and its top corners showed cut off under the arms raised (베이직)
        # The side's own line, carried on up to the torso's top (x per px up: from the row below to the armpit). Its
        # sign once flipped carried the seam up leaning the other way, and the side bent in at the armpit (a ">"
        # under the arm, 베이직); and leaning in past the neck was judged FAR up, where any lean in passes it
        lower = side_x(ay + SIDE_FIT)
        slope = (pit_x - lower) / (SIDE_FIT - PIT_DOWN) if lower is not None else 0.0
        top_y = pts[:, 1].min() - 1.0
        top = np.array([pit_x + slope * (ay - top_y), top_y])
        if (top[0] - neck[0]) * sign < 0:  # a side leaning in past the neck: straight up
            top = np.array([pit_x, top_y])
        cuts[side] = splitting._polygon([pit, top, (top[0], top_y - FAR), (top[0] + sign * FAR, top_y - FAR),
                                         (pit[0] + sign * FAR, ay)])
    return cuts


def sleeve_line(fore, e, h, axis, n=5):
    """The forearm sleeve's own axis (degrees) and narrowest half width (lab px): its middles across the arm along
    the middle of the forearm (a sleeve drawn tapering or a little off the arm's joints). The upper arm's piece is
    not measured: its inner edge is the seam to the torso (regions.py), not the sleeve's."""
    if splitting._empty(fore):
        return {}
    spans = [sp for sp in (span_across(fore, e + (h - e) * t, axis) for t in np.linspace(0.2, 0.8, n)) if sp]
    if len(spans) < 2:
        return {}
    mids = np.array([m for m, _ in spans]) * LAB[0]
    d = mids[-1] - mids[0]
    return {"foreDir": float(np.degrees(np.arctan2(d[1], d[0]))), "narrowest": float(min(r for _, r in spans) * LAB[0])}


def lab_d(path):
    """A pathops path as SVG path data in the lab's units."""
    out = []
    for verb, pts in path:
        pts = [lab(p) for p in pts]
        out.append({pathops.PathVerb.MOVE: "M", pathops.PathVerb.LINE: "L", pathops.PathVerb.CUBIC: "C",
                    pathops.PathVerb.QUAD: "Q", pathops.PathVerb.CLOSE: "Z"}[verb] +
                   " ".join("%g %g" % tuple(p) for p in pts))
    return "".join(out)


def convert(cat, head_box, slot, item):
    _, rig, _, owned = catalog_rig.item_rig(cat, slot, item, head_box)
    arms = rig.geometry["arms"]
    pieces, sleeves = [], {}
    for part in rig.parts:
        if part["name"] not in owned or "~" in part["name"]:  # the studio's front copies: v2 has none
            continue
        tree = ET.parse(ROOT / part["svg"])
        for el in tree.getroot().iter(f"{NS}path"):
            region, cut = el.get("data-region"), el.get("data-cut")
            # webs stretch a sleeve to the torso: a v2 arm turns, so the arm's webs go. The torso's own (region "web")
            # fill its side under the armpit: without them it showed a notch there
            if (cut == "web" and region != "web") or el.get("fill") in (None, "none"):
                continue
            paint = {k: el.get(k) for k in ("fill", "fill-opacity", "opacity", "data-color") if el.get(k)}
            shape = splitting._to_pathops(el.get("d"), el.get("fill-rule"), (0, 0))
            if region not in (ARM_L, ARM_R):
                # the shoulders go with the arms (a raglan seam from the neck down to the armpit, as the sample's
                # shirt): left on the torso, a set-in shoulder stayed put as a lump over the arm turning out
                for side, cut in shoulder_cuts(rig.geometry, torso_shape(rig, owned)).items():
                    sh = op(shape, cut, pathops.PathOp.INTERSECTION)
                    if not splitting._empty(sh):
                        pieces.append({"bone": "upper" + side, "d": lab_d(sh), **paint})
                    shape = op(shape, cut, pathops.PathOp.DIFFERENCE)
                if not splitting._empty(shape):
                    pieces.append({"bone": "torso", "d": lab_d(shape), **paint})
                continue
            side = "L" if region == ARM_L else "R"
            a = arms[side]
            s, e, h = (np.asarray(a[k], float) for k in ("shoulder", "elbow", "hand"))
            axis = (h - s) / np.linalg.norm(h - s)
            upper = op(shape, half_plane(e, axis, -1), pathops.PathOp.INTERSECTION)
            fore = op(shape, half_plane(e, axis, 1), pathops.PathOp.INTERSECTION)
            at_elbow = span_across(shape, e, axis)
            if at_elbow:  # both halves drawn on round past the elbow, under each other
                cap = circle(*at_elbow)
                if side not in sleeves or at_elbow[1] > sleeves[side]["half"]:  # the sleeve, not a stripe on it
                    sleeves[side] = {"middle": lab(at_elbow[0]), "half": at_elbow[1] * LAB[0],
                                     **sleeve_line(fore, e, h, axis)}
                upper = op(upper, cap, pathops.PathOp.UNION) if not splitting._empty(upper) else upper
                fore = op(fore, cap, pathops.PathOp.UNION) if not splitting._empty(fore) else fore
            if not splitting._empty(upper) and at_elbow:
                # the sleeve whole up to the shoulder: its width at the elbow carried up the arm. The studio's cut
                # (regions.py) leaves the sleeve's inner top on the torso, down from the shoulder to the armpit, and an
                # arm raised showed a notch under it. At rest this lies under the torso, drawn over the arm
                mid_e, half_e = at_elbow
                n = np.array([-axis[1], axis[0]])
                reach = mid_e - axis * np.linalg.norm(e - s)  # to the shoulder joint: higher showed over the shoulder
                upper = op(upper, splitting._polygon([mid_e + n * half_e, mid_e - n * half_e,
                                                      reach - n * half_e, reach + n * half_e]), pathops.PathOp.UNION)
            if not splitting._empty(upper):
                top = span_across(upper, s + axis * 1.0, axis)
                if top:  # the shoulder: round under the torso, so the arm turning out shows no corner
                    upper = op(upper, circle(top[0], top[1]), pathops.PathOp.UNION)
                pieces.append({"bone": "upper" + side, "d": lab_d(upper), **paint})
            if not splitting._empty(fore):
                pieces.append({"bone": "fore" + side, "d": lab_d(fore), **paint})
    return {"id": f"{slot}/{item}",
            "joints": {side: {k: lab(arms[side][k]) for k in ("shoulder", "elbow", "hand")} for side in "LR"},
            # each sleeve's middle across the elbow, its own axes (degrees) and narrowest half width: the page lays the
            # sleeve along the rig's arm and widens it to cover the skin arm
            "sleeves": {side: {k: (round(float(v), 3) if not isinstance(v, list) else v) for k, v in sl.items()}
                        for side, sl in sleeves.items()},
            "pieces": pieces}


def main(out, keys):
    cat = Catalog()
    head_box = catalog_rig.reference_head_box(cat)
    items = [convert(cat, head_box, *k.split("/", 1)) for k in keys]
    Path(out).write_text(json.dumps(items, ensure_ascii=False))
    for it in items:
        print(it["id"], {b: sum(p["bone"] == b for p in it["pieces"]) for b in sorted({p["bone"] for p in it["pieces"]})})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
