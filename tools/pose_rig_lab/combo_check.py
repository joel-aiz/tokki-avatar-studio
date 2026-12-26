"""The combination check (조합 점검): every top and every pair of shoes worn with every bottom, in each pose of the 리깅
테스트 page, where two garments meet.

combo_poses.js draws each combination as a map, a garment one flat colour (KINDS); the findings are read off the maps:

  waist_gap  허리 틈: the backdrop through a slit between the top's hem and the bottom
  shoe_gap   신발 틈: the backdrop through a slit between the shoe and the trousers' hem or the leg over it
  top_out    상의 조각: a sliver of the top past the bottom or the leg in front of it
  bottom_out 하의 조각: a sliver of the bottom beside the top or a leg
  shoe_out   신발 조각: a sliver of the shoe beside the trousers, a skirt or the leg, over its own top
  skin_out   살 조각: a sliver of the body's or a leg's skin past the bottom
  belly_out  배 위 하의: a thorn of the bottom up on the bare belly, its skin on both sides
  arm_out    팔 비침: a spot of an arm or a sleeve behind, seen through the trousers (between their legs)
  side_step  옆선 턱: the side of the top or the bottom in at once by STEP or more, a corner standing out over the rest of it; or a
             notch down into it, open upward

A sliver or slit is one narrower than 2 x THIN, THICK at its widest and LONG long at least (less is not seen; a piece
off the rest of its garment, CRUMB); one an
arm, a hand or the head lies on is not read (they cut any garment into slivers).

usage: combo_check.py [--items top/top001 shoes/shoes003] [--bottoms bottom/bottom001] [--page FILE] [--out FILE]
"""
import argparse
import base64
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
from app_paths import data_path  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
POSES_JS = Path(__file__).with_name("combo_poses.js")
KEPT = 5000  # maps kept for an item: some 8 pages of a whole check
PAGE = ROOT / "catalog" / "rig_test" / "index.html"
SAMPLE_SHOES = "shoes/shoes002"  # the page's own, its select's ""
SCALE = 4       # px per lab unit
FROM = 130      # lab: from here down (under the armpits)
THIN = 0.6
WIDE = 1.6      # lab: a slit at the waist is one narrower than twice this
THICK = 0.4     # lab
LONG = 2.8      # lab
CRUMB = 1.0     # lab: a piece apart from the rest of its garment, this long
STEP = 0.75    # lab: the side in by this over half a lab unit, its line going on over and under it
DRAWN_STEPS = {"top/top013", "top/top014", "top/top016", "top/top034", "bottom/bottom003", "bottom/bottom008", "bottom/bottom020", "bottom/bottom023",
               # (a garland's fringe, a tiered skirt, a belt in from its jacket, a cape's and a jacket's hem)
               *(f"setup/setup{n}" for n in ("010", "011", "012", "013", "014", "029", "057", "058", "060"))}  # drawn with one (a hem drawn in, a pocket): not read
SPOT = 8.0      # lab: an arm's spot is one no longer than this
ANKLES = ((87.7, 226.4), (112.3, 226.4))  # lab, as drawn: a shoe's gap is one near its own leg's end...
ANKLE_NEAR = 7  # lab: ...within this (a folded leg's shoe lies by the other thigh)
BACK, TOP, ARM, BOTTOM, SKIN, SHOE, HEAD, LEG = range(8)
CODES = np.array([BACK, BOTTOM, SKIN, HEAD, TOP, SHOE, ARM, LEG], np.uint8)  # by the paint's r*4 + g*2 + b (combo_poses.js PAINT)
KINDS = {"waist_gap": "허리 틈", "shoe_gap": "신발 틈", "top_out": "상의 조각", "bottom_out": "하의 조각",
         "shoe_out": "신발 조각", "skin_out": "살 조각", "belly_out": "배 위 하의", "arm_out": "팔 비침", "side_step": "옆선 턱"}
POSES = ["베이직", "동작01", "동작02", "동작03", "동작04", "동작05", "동작06", "대기", "팔짱", "뒷짐", "양반다리",
         # frames of motions, between the poses: a leg on its way up under a skirt, a hand before it
         "춤 이어 추기@27", "축하 · 만세@17", "손 흔들며 스텝@6", "손 흔들며 스텝@67", "동작 이어 보기@60", "동작 이어 보기@28"]
BELLY_POSE = POSES[-1]  # the knee up by the waist, slips of the top and the bottom beside it as they should be: read for belly_out and side_step only


def items(page=PAGE):
    """(tops, bottoms, shoes) the page has."""
    ids = sorted(set(re.findall(r'"((?:top/top|bottom/bottom|shoes/shoes)\d+)"', Path(page).read_text())))
    tops, bottoms, shoes = ([i for i in ids if i.startswith(k)] for k in ("top/", "bottom/", "shoes/"))
    return tops, bottoms, sorted({*shoes, SAMPLE_SHOES})


def setup_items(page=PAGE):
    """The one-piece outfits the page has, each worn whole: with its own bottom and shoes only."""
    return [f"setup/{i}" for i in sorted(set(re.findall(r'"bottom/(setup\d+)"', Path(page).read_text())))]


def labels(im):
    """What shows at each pixel of a map (RGB); a blend of two paints along a clip's soft edge goes to the nearer one."""
    b = im > 127
    lab = CODES[b[..., 0] * 4 + b[..., 1] * 2 + b[..., 2]]
    mixed = ((im > 50) & (im < 205)).any(axis=2)
    if not mixed.any():
        return lab
    _, near = cv2.distanceTransformWithLabels(mixed.astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL)
    own = np.zeros(near.max() + 1, np.uint8)
    own[near[~mixed]] = lab[~mixed]
    return own[near]


def _slivers(m, lab):
    """Each run of a mask of slivers: (the share of its edge on each kind, its middle, length, thickness; lab)."""
    n, comp, st, cen = cv2.connectedComponentsWithStats(m, connectivity=8)
    for i in range(1, n):
        x, y, w, h, _ = st[i]
        length = float(np.hypot(w, h)) / SCALE
        if length < CRUMB:
            continue
        box = (slice(max(0, y - 3), y + h + 3), slice(max(0, x - 3), x + w + 3))
        one = np.pad((comp[box] == i).astype(np.uint8), 1)
        thick = 2 * float(cv2.distanceTransform(one, cv2.DIST_L2, 5).max() - 0.5) / SCALE
        if thick < THICK:
            continue
        one = one[1:-1, 1:-1]
        ring = cv2.dilate(one, np.ones((3, 3), np.uint8)).astype(bool) & ~one.astype(bool)
        edge = np.bincount(lab[box][ring], minlength=8) / max(1, ring.sum())
        yield edge, [round(float(cen[i][0]) / SCALE, 1), round(float(cen[i][1]) / SCALE, 1)], round(length, 1), round(thick, 2)


def _side_steps(lab, kind):
    """Where the side of a garment on the backdrop goes in at once: (its middle, how far in; lab)."""
    out, least = [], round(STEP * SCALE)
    for flip in (False, True):
        m, b = (np.pad((lab[:, ::-1] if flip else lab) == k, ((8, 8), (16, 1))) for k in (kind, BACK))
        end = m & np.roll(b, -1, 1)  # the garment's last pixel, the backdrop past it
        seen = np.zeros_like(end)
        own, bare = m.copy(), np.ones_like(m)  # (the garment over the step, the backdrop under it)
        for q in range(1, 13):
            own &= np.roll(m, q, 1)
            bare &= np.roll(np.roll(b, -2, 0), q - 1, 1)
            if q >= least:
                seen |= end & own & bare & np.roll(np.roll(end, -2, 0), q, 1)

        def follow(y, x, down, rows):  # the side's line on from (y, x), a pixel across a row at most
            for _ in range(rows):
                x = next((x + q for q in (0, -1, 1) if end[y + down, x + q]), None)
                if x is None:
                    return None
                y += down
            return x
        for y, x in zip(*np.nonzero(seen)):
            over, inner = follow(y, x, -1, 5), next(q for q in range(least, 13) if end[y + 2, x - q])
            if follow(y, x, 1, 2) is not None or over is None or over - x > 2 or follow(y + 2, x - inner, 1, 6) is None:
                continue
            at = [(lab.shape[1] - 1 - (x - 16) if flip else x - 16) / SCALE, (y - 8) / SCALE]
            if all(math.dist(at, o) > 2 for o, _ in out):
                out.append(([round(float(v), 1) for v in at], inner / SCALE))
    return out


def check(im):
    """The findings of one map (RGB, 200 x 280 lab at SCALE): [{"kind", "at", "length", "thick"}]."""
    im = im[-(280 - FROM) * SCALE:]
    # (only round the figure: the rest is the backdrop. By whole lab units, wider than any reach below)
    x, y, w, h = cv2.boundingRect((im.max(axis=2) > 50).astype(np.uint8))
    x0, y0 = (max(0, v // SCALE - 6) for v in (x, y))
    lab = labels(im[y0 * SCALE:y + h + 6 * SCALE, x0 * SCALE:x + w + 6 * SCALE])
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * round(THIN * SCALE) + 1,) * 2)
    out = []

    def add(kind, at, length, thick):
        out.append({"kind": kind, "at": [round(at[0] + x0, 1), round(at[1] + y0 + FROM, 1)], "length": length, "thick": thick})
    figure = (lab != BACK).astype(np.uint8)
    # (between the two, both sides of it: a corner where they meet has one side open)
    for kind, one, two, wide in (("waist_gap", (TOP, SKIN), (BOTTOM,), WIDE), ("shoe_gap", (SHOE,), (BOTTOM, LEG), THIN)):
        near = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * round(wide * SCALE) + 1,) * 2)
        for edge, *rest in _slivers(cv2.morphologyEx(figure, cv2.MORPH_CLOSE, near) & (1 - figure), lab):
            if rest[1] >= LONG and not (edge[ARM] or edge[HEAD] or edge[BACK] > 0.15) and min(sum(edge[k] for k in ks) for ks in (one, two)) > 0.25:
                add(kind, *rest)
    for kind, own, by in (("top_out", (TOP,), (BOTTOM, LEG)), ("bottom_out", (BOTTOM,), (TOP, LEG)),
                          ("shoe_out", (SHOE,), (BOTTOM, LEG)), ("skin_out", (SKIN, LEG), (BOTTOM,))):
        m = np.isin(lab, own).astype(np.uint8)
        for edge, *rest in _slivers(m & (1 - cv2.morphologyEx(m, cv2.MORPH_OPEN, ker)), lab):
            if rest[1] < LONG and any(edge[k] for k in own):
                continue
            if edge[ARM] or edge[HEAD] or edge[BACK] < 0.2 or sum(edge[k] for k in by) < 0.25:
                continue
            add(kind, *rest)
    skin = (lab == SKIN).astype(np.uint8)
    between = cv2.morphologyEx(skin, cv2.MORPH_CLOSE, np.ones((1, 2 * round(WIDE * SCALE) + 1), np.uint8))
    for edge, *rest in _slivers(between & (lab == BOTTOM).astype(np.uint8), lab):
        if edge[SKIN] > 0.5:
            add("belly_out", *rest)
    for edge, *rest in _slivers((lab == ARM).astype(np.uint8), lab):
        if rest[1] < SPOT and edge[BOTTOM] > 0.5 and not (edge[TOP] or edge[SKIN] or edge[HEAD]):
            add("arm_out", *rest)
    for kind in (TOP, BOTTOM):
        # (a notch: the backdrop between two pieces of the garment, closed under it by the garment)
        m = (lab == kind).astype(np.uint8)
        gap = cv2.morphologyEx(np.pad(m, 9), cv2.MORPH_CLOSE, np.ones((1, 9), np.uint8))[9:-9, 9:-9] & (lab == BACK)
        n, comp, st, cen = cv2.connectedComponentsWithStats(gap, connectivity=8)
        notches = []
        for i in range(1, n):
            x, y, w, h, area = st[i]
            under, over = ((comp[y:y + h] == i) & (np.roll(lab, d, 0)[y:y + h] == k) for d, k in ((-1, kind), (1, BACK)))
            if h >= STEP * SCALE and area >= 4 and under.sum() > 0.8 * w and over[0].any():
                notches.append(([round(float(c) / SCALE, 1) for c in cen[i]], float(h) / SCALE))
        for at, far in _side_steps(lab, kind) + notches:
            add("side_step", at, far, 0)
            out[-1]["of"] = "top" if kind == TOP else "bottom"
    return out


def _kept(item):
    """(the file of an item's maps read before, {a map's key: check()'s findings}): a map drawn the same is not drawn or
    read again. By this check alone (_stamp); AVATAR_CHECK_CACHE=off keeps nothing."""
    path = data_path("build", "combo_cache", f"{item.replace('/', '-')}.json")
    try:
        kept = json.loads(path.read_text())
    except (OSError, ValueError):
        return path, {}
    return path, kept["found"] if kept["stamp"] == _stamp() else {}


def _stamp():
    chrome = Path("/Applications/Google Chrome.app/Contents/Info.plist")
    return hashlib.sha1(b"".join(p.read_bytes() for p in (Path(__file__), POSES_JS, chrome) if p.exists())).hexdigest()


def check_item(item, bottoms, page=PAGE, poses=POSES):
    """A top or a pair of shoes with each of the bottoms in each pose: [{"bottom", "pose", **finding}]."""
    off = os.environ.get("AVATAR_CHECK_CACHE") == "off"
    path, kept = (None, {}) if off else _kept(item)
    known = tempfile.NamedTemporaryFile("w", suffix=".json")
    known.write(json.dumps(list(kept)))
    known.flush()
    p = subprocess.Popen(["node", str(POSES_JS), str(page), "shoes/" if item == SAMPLE_SHOES else item, json.dumps(bottoms),
                          json.dumps(poses, ensure_ascii=False), str(SCALE), str(FROM), known.name], cwd=ROOT / "tools", stdout=subprocess.PIPE, text=True)
    found = []
    for line in p.stdout:
        r = json.loads(line)
        if "png" in r:
            kept[r["key"]] = check(cv2.imdecode(np.frombuffer(base64.b64decode(r["png"]), np.uint8), cv2.IMREAD_COLOR)[..., ::-1])
        else:
            kept[r["key"]] = kept.pop(r["key"])  # (the last seen last: the oldest go first)
        # (a top's run wears the sample's shoes, a pair of shoes' the sample's shirt: each is read for its own)
        # (a one-piece outfit's wears its own: read for both)
        shoes, whole = item.startswith(("shoes/", "socks/")), item.startswith("setup/")
        ankles = [[m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]] for m, (x, y) in zip((r["W"]["calfL"], r["W"]["calfR"]), ANKLES)]
        found += [{"bottom": r["bottom"], "pose": r["pose"], **f} for f in map(dict, kept[r["key"]])
                  if f.pop("of", "") not in ({"top", "bottom"} if whole and item in DRAWN_STEPS else {i.split("/")[0] for i in (item, r["bottom"]) if i in DRAWN_STEPS}) and (f["kind"] in ("belly_out", "side_step") or r["pose"] != BELLY_POSE) and (whole or shoes == (f["kind"].startswith("shoe") or min(math.dist(f["at"], a) for a in ankles) < ANKLE_NEAR))
                  and (f["kind"] != "shoe_gap" or min(math.dist(f["at"], a) for a in ankles) < ANKLE_NEAR)]
    if p.wait():
        raise RuntimeError(f"{item}: combo_poses.js failed")
    if not off:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"stamp": _stamp(), "found": dict(list(kept.items())[-KEPT:])}))
        tmp.replace(path)
    return found


def drawn(item, wanted, page=PAGE):
    """The figure as the page draws it, for each (bottom, pose) of `wanted`: {(bottom, pose): svg markup}."""
    r = subprocess.run(["node", str(POSES_JS), str(page), "shoes/" if item == SAMPLE_SHOES else item,
                        json.dumps(sorted({b for b, _ in wanted})), json.dumps(sorted({p for _, p in wanted}), ensure_ascii=False), str(SCALE), str(FROM), "", "drawn"],
                       cwd=ROOT / "tools", capture_output=True, text=True, check=True)
    rows = map(json.loads, r.stdout.splitlines())
    return {(row["bottom"], row["pose"]): row["drawn"] for row in rows if (row["bottom"], row["pose"]) in wanted}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--items", nargs="+")
    ap.add_argument("--bottoms", nargs="+")
    ap.add_argument("--page", type=Path, default=PAGE)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", type=Path, help="the findings as JSON")
    args = ap.parse_args()
    tops, bottoms, shoes = items(args.page)
    todo = args.items or tops + shoes + setup_items(args.page)
    with ThreadPoolExecutor(args.workers) as pool:
        found = dict(zip(todo, pool.map(lambda i: check_item(i, [i.replace("setup/", "bottom/")] if i.startswith("setup/") else args.bottoms or bottoms, args.page.resolve()), todo)))
    if args.out:
        args.out.write_text(json.dumps(found, ensure_ascii=False))
    for item, fs in found.items():
        for f in fs:
            print(item, f["bottom"], f["pose"], KINDS[f["kind"]], f["at"], f["length"], f["thick"])
    print(sum(map(len, found.values())), "found")


if __name__ == "__main__":
    sys.exit(main())
