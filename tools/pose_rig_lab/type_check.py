"""Items whose drawn outlines are the same are one type (item_types.json): made, mended and checked alike, only their
colors and patterns their own. This reads both sides of it, in about half a minute:

  .venv/bin/python tools/pose_rig_lab/type_check.py [bottom/bottom004 ...]   (none: every type)

- each type's items beside its first one, in POSES: how far (px) their outlines are apart in parts v2, where that is more
  than LIMIT (a type's own "apart": item_types.json) and than the originals are (a pleat read as the line between two legs made a skirt shorts: bottom004)
- the items of no type whose original is as one of a type, or as another's (a new item: put it into item_types.json)

It needs the catalog the page was converted from, node and Chrome (tools/node_modules, type_poses.js). The pictures stay
in build/type_check/.
"""
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
from app_paths import data_path  # noqa: E402

TYPES = HERE / "item_types.json"
PAGE = ROOT / "catalog" / "rig_test" / "index.html"
POSES = ["대기", "동작01", "동작02", "동작03", "동작04", "동작06"]
SCALE, WIDE = 5, 800  # type_poses.js's px a unit, and a picture's width
SLACK = 0.5  # px more than the originals two of one type may be apart in v2
LIMIT = 1.2  # px apart two outlines still are the same (the originals of one type are up to 1.2 apart, their bows aside)


def apart(a, b):
    """(px, (x, y)) the two masks' outlines are apart at most, and where; (0, None) for the same."""
    if not a.any() or not b.any():
        return (0.0, None) if a.any() == b.any() else (99.0, None)
    far = [cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 5) * n for m, n in ((a, b), (b, a))]
    d = max(far, key=lambda f: f.max())
    y, x = np.unravel_index(d.argmax(), d.shape)
    return (round(float(d.max()) / SCALE, 1), (round(20 + x / SCALE), round(100 + y / SCALE))) if d.max() else (0.0, None)


def outlines(path):
    """[the original's mask, then of each pose the top's, the bottom's and the feet's; a one-piece outfit's as one: its
    trousers may end on boots or go on down as them]."""
    m = cv2.imread(str(path)) > 127
    cells = [m[:, k * WIDE:(k + 1) * WIDE] for k in range(len(POSES) + 1)]
    close = lambda q: cv2.morphologyEx(q.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5))) > 0  # noqa: E731  (a line's gap)
    red = [close(c[..., 2] & ~c[..., 1]) for c in cells[1:]], [close(c[..., 0]) for c in cells[1:]], [close(c[..., 1] & c[..., 2]) for c in cells[1:]]
    if path.name.startswith("setup"):
        red = ([close(c.any(axis=2)) for c in cells[1:]],)
    return [cells[0].any(axis=2), *zip(*red)]


def main(only=()):
    import catalog_store
    types, folder = json.loads(TYPES.read_text()), catalog_store.require()
    files = {f"{slot}/{f.name.split('.')[0]}": str(f) for slot in types for f in sorted((folder / "assets" / slot).glob(f"{slot}[0-9]*.svg"))}
    of = {f"{slot}/{i}": t for slot, ts in types.items() for t in ts for i in t["items"]}
    wanted = {j for i in only for j in ([f"{i.split('/')[0]}/{n}" for n in of[i]["items"]] if i in of else [i])} or set(files)
    out = data_path("build", "type_check")
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.png"):  # (its own pictures: an item out of parts v2 is not read from before)
        old.unlink()
    subprocess.run(["node", str(HERE / "type_poses.js"), str(PAGE), str(out), json.dumps({k: files[k] for k in wanted}), json.dumps(POSES)],
                   cwd=ROOT / "tools", check=True)
    seen = {k: outlines(f) for k in sorted(wanted) if (f := out / f"{k.replace('/', '~')}.png").exists()}
    found = 0
    for slot, ts in types.items():
        for t in ts:
            first, *rest = [f"{slot}/{i}" for i in t["items"]]
            if first not in seen:
                continue
            worst = 0
            for k in (r for r in rest if r in seen):
                drawn = apart(seen[first][0], seen[k][0])[0]
                got = [(*max((apart(a, b) for a, b in zip(p, q)), key=lambda d: d[0]), pose) for pose, p, q in zip(POSES, seen[first][1:], seen[k][1:])]
                worst = max(worst, max(g[0] for g in got))
                off = [g for g in got if g[0] > max(t.get("apart", LIMIT), drawn + SLACK)]
                found += bool(off)
                if off:
                    print(f"다름  {t['name']}: {k} ↔ {first} (원본 차이 {drawn}px) " + " · ".join(f"{pose} {d}px {at}" for d, at, pose in off))
            print(f"  {slot} {t['name']} {len(rest) + 1}개: v2 외곽 차이 최대 {worst}px")
    for k in sorted(set(seen) - set(of)):
        slot = k.split("/")[0]
        like = [o for o in files if o != k and o in seen and o.startswith(slot) and apart(seen[k][0], seen[o][0])[0] <= LIMIT]
        if like:
            print(f"타입 없음  {k}: 원본 외곽이 {', '.join(like[:3])}와 같다")
    print(f"{len(seen)}개, 같은 타입인데 다른 것 {found}개")
    return found


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
