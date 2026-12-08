"""Checks of what the studio plays: a combination's motions, or a script acted, rendered as the studio renders them
(lottie-web, tools/render_frames.js), frame by frame, for what the guides say must not happen:

  pop      something shows for a frame or two and is gone again (a flicker: a part toggled at the wrong frame)
  jump     one frame changes far more than the frames around it (a change meant to ease in, done at once)
  rest     the first / last frame is not the resting avatar (motions start and end on the rest face)
  arm      the arm drawn in front of the body (auto_rig.arm_front_copies) changes the picture as it switches on
           with the arm still at rest (it flickers as the hand starts up)
  mouth    (acting) a line's mouth trembles: turning back within 3 frames by a small step, or chattering

usage (the studio runs it as a job, tools/studio_server.py):
  .venv/bin/python pipeline/checks.py motions '{"faceexpression": ..., ...}' [--motions think wave] [--progress-json]
  .venv/bin/python pipeline/checks.py acting '{"selection": {...}, "script": {...}}' [--progress-json]
  -> the last line: {"result": {"kind", "checked": [...], "issues": [{"motion" | "t", "kind", "frame", "px",
     "message", "box", "image"}]}} (image: a PNG data URL, the frames around it with the change in magenta)
"""
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import catalog_store  # noqa: E402

DIFF = 40            # channel difference that counts a pixel as changed
POP_PX = 60          # px a frame must change to be a pop
POP_BACK = 0.35      # ...and the frame after must bring back all but this share of it
JUMP_PX = 400        # px a frame must change to be a jump
JUMP_TIMES = 6.0     # ...and this many times the median change of the frames around it
JUMP_AROUND = 6      # frames each side the median is taken over
JUMP_NEXT = 3.0      # ...and this many times the frame before and the one after (a quick move over 3-4 frames is one)
SOLID = 0.3          # share of a change left after eroding it 2 px that makes it a part shown / hidden (a move leaves
                     # thin bands along the edges: a stomp, a shiver)
SHAKE = 3            # pops this many in a row, each within 3 frames of the last, are a shiver (nervous, scared)
REST_PX = 60         # px the first / last frame may differ from the resting avatar
ARM_PX = 20          # px the arm's front copies may change at rest (tools/arm_front_check.py REST_LIMIT)
ARM_TRACKS = ("arm_front_R", "arm_front_edge_R", "arm_front_L", "arm_front_edge_L")
MOUTH_OPENS = 5.0    # a line's mouth opening more often a second chatters (tests/test_acting.py)
THUMB = 200         # px a side of an issue's picture


_renderer = None  # tools/render_server.js, kept open for this process (one Chrome for every render)


def _render_server():
    global _renderer
    if _renderer is None or _renderer.poll() is not None:
        _renderer = subprocess.Popen(["node", str(ROOT / "tools" / "render_server.js")], cwd=str(ROOT / "tools"),
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True)
    return _renderer


def render(lottie, frames, scale=1, on_white=True):
    """[RGBA array] of the frames (lottie-web, as the studio shows it), on white (or as drawn, over nothing)."""
    import shutil
    d = tempfile.mkdtemp()
    try:
        (Path(d) / "a.json").write_text(json.dumps(lottie))
        server = _render_server()
        server.stdin.write(json.dumps({"input": f"{d}/a.json", "outdir": d, "frames": list(frames),
                                       "scale": scale}) + "\n")
        server.stdin.flush()
        answer = json.loads(server.stdout.readline() or '{"error": "the renderer stopped"}')
        if "error" in answer:
            raise RuntimeError(f"render: {answer['error']}")
        out, grids = [], {}
        cw, ch = answer["w"] * scale, answer["h"] * scale
        for i, _ in enumerate(frames):  # frame i: grid i // GRID, cell i % GRID (render_server.js)
            k, cell = divmod(i, answer["grid"])
            if k not in grids:
                grids[k] = Image.open(f"{d}/grid_{k}.png").convert("RGBA")
            col, row = cell % answer["cols"], cell // answer["cols"]
            im = grids[k].crop((col * cw, row * ch, (col + 1) * cw, (row + 1) * ch))
            if not on_white:
                out.append(np.asarray(im))
                continue
            # on white, as seen: a faint part over nothing kept its full color in the PNG (a fading "zZ" counted
            # as shown at once)
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)
            out.append(np.asarray(bg))  # (uint8: compared with cv2, changed)
        return out
    finally:
        shutil.rmtree(d, ignore_errors=True)


def changed(a, b):
    """Mask of the pixels that differ between two frames (on white: the alpha is whole, the colors are compared)."""
    import cv2
    if a.dtype != np.uint8:
        a, b = a.astype(np.uint8), b.astype(np.uint8)
    # the frames as they are (no copy of their colors: slicing the alpha off copied every frame, each time), the
    # largest of the three colors' differences plane by plane (over the last axis it was half of a check's time)
    d = cv2.absdiff(np.ascontiguousarray(a), np.ascontiguousarray(b))
    return cv2.max(cv2.max(d[..., 0], d[..., 1]), d[..., 2]) > DIFF


def _box(mask):
    ys, xs = np.nonzero(mask)
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None


def picture(frames, mask):
    """A PNG data URL: the frames side by side around the change (marked magenta on the last), cropped to it."""
    box = _box(mask)
    H, W = frames[0].shape[:2]
    x0, y0, x1, y1 = box or (0, 0, W, H)
    cx, cy, half = (x0 + x1) // 2, (y0 + y1) // 2, max(x1 - x0, y1 - y0, 60) // 2 + 20
    crop = (max(0, cx - half), max(0, cy - half), min(W, cx + half), min(H, cy + half))
    tiles = []
    for k, f in enumerate(frames):
        im = f.copy()
        if k == len(frames) - 1:
            im[mask] = [255, 0, 255, 255]
        bg = Image.new("RGBA", (W, H), (255, 255, 255, 255))
        bg.alpha_composite(Image.fromarray(im.astype(np.uint8)))
        tile = bg.crop(crop)
        side = THUMB * tile.width // max(tile.width, tile.height)
        tiles.append(tile.resize((max(side, 1), THUMB * tile.height // max(tile.width, tile.height))))
    out = Image.new("RGB", (sum(t.width for t in tiles) + 4 * (len(tiles) - 1), max(t.height for t in tiles)), "white")
    x = 0
    for t in tiles:
        out.paste(t, (x, 0))
        x += t.width + 4
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _solid(mask):
    """Is the change a part shown or hidden (a blob), not a part moved (thin bands along its edges)?"""
    from scipy import ndimage
    return ndimage.binary_erosion(mask, iterations=2).sum() >= SOLID * max(mask.sum(), 1)


def _shakes(issues):
    """The pops but the runs of them (a shiver on purpose)."""
    pops = sorted((i for i in issues if i["kind"] == "pop"), key=lambda i: i["frame"])
    runs, run = [], []
    for i in pops:
        if run and i["frame"] - run[-1]["frame"] > 3:
            runs.append(run)
            run = []
        run.append(i)
    runs.append(run)
    shaking = {id(i) for r in runs if len(r) >= SHAKE for i in r}
    return [i for i in issues if id(i) not in shaking]


def frame_issues(images, fps):
    """[issue] of a run of frames: pops and jumps (see the module's doc)."""
    n = len(images)
    diffs = [None] + [changed(images[f - 1], images[f]) for f in range(1, n)]
    counts = np.array([0] + [int(d.sum()) for d in diffs[1:]])
    issues, taken = [], set()
    for f in range(1, n - 1):
        for span in (1, 2):  # something shown for one or two frames and gone again
            g = f + span
            if g >= n or f in taken:
                continue
            into = counts[f]
            if into <= POP_PX or (span == 1 and counts[g] <= POP_PX) or (span == 2 and counts[g] <= 0):
                continue  # (the frame comparisons below only where something changed enough)
            out = counts[g] if span == 1 else int(changed(images[f + 1], images[g]).sum())
            if out <= POP_PX:
                continue
            again = changed(images[f - 1], images[g])
            if int(again.sum()) < POP_BACK * min(into, out):
                mask = diffs[f] & ~again
                if mask.sum() > POP_PX and _solid(mask):
                    issues.append({"kind": "pop", "frame": f, "px": int(mask.sum()), "box": _box(mask),
                                   "message": f"{f}프레임에 {'한' if span == 1 else '두'} 프레임만 보였다 사라지는 곳이 있습니다(깜빡임)",
                                   "image": picture([images[f - 1], images[f], images[g]], mask)})
                    taken.update(range(f, g + 1))
    for f in range(1, n):
        if f in taken:
            continue
        around = [counts[k] for k in range(max(1, f - JUMP_AROUND), min(n, f + JUMP_AROUND + 1)) if k != f]
        base = float(np.median(around)) if around else 0.0
        near = max(counts[f - 1] if f > 1 else 0, counts[f + 1] if f + 1 < n else 0)
        if counts[f] > JUMP_PX and counts[f] > JUMP_TIMES * max(base, 1.0) and counts[f] > JUMP_NEXT * max(near, 1):
            issues.append({"kind": "jump", "frame": f, "px": int(counts[f]), "box": _box(diffs[f]),
                           "message": f"{f}프레임에서 한 번에 크게 바뀝니다(앞뒤 프레임 변화의 {counts[f] / max(base, 1):.0f}배)",
                           "image": picture([images[f - 1], images[f]], diffs[f])})
    return _shakes(issues)


def rest_issues(first, last, rest, frames):
    """[issue] where the first / last frame (the motion's end: its frame `frames`) is not the resting avatar."""
    out = []
    images = {0: first, frames: last}
    for k, name in ((0, "첫"), (frames, "마지막")):
        mask = changed(images[k], rest)
        if mask.sum() > REST_PX:
            out.append({"kind": "rest", "frame": k, "px": int(mask.sum()), "box": _box(mask),
                        "message": f"{name} 프레임이 쉬는 자세와 다릅니다({int(mask.sum())}px)",
                        "image": picture([rest, images[k]], mask)})
    return out


def _through_end(lottie):
    """The lottie one frame longer: a player shows frames 0 .. op-1, and a motion is back at rest on frame op."""
    out = json.loads(json.dumps(lottie))
    for layer in out["layers"]:
        if layer.get("op") == lottie["op"]:
            layer["op"] = lottie["op"] + 1
    out["op"] = lottie["op"] + 1
    return out


# What was found in an animation is kept (build/check_cache/<key>.json): the same animation looked at again, by the
# same check, is not drawn again. A check after one motion was changed draws that motion alone. The key: the
# animation as it is played (its numbers to 6 places: an acted script's bone angles differ in their last bits from
# one run to the next), what it is compared with (the rest picture's animation), and the check itself (this file
# and the renderer: a new limit or rule looks at everything again). AVATAR_CHECK_CACHE=off looks at everything.
CACHE = os.environ.get("AVATAR_CHECK_CACHE") or str(catalog_store.work_path("check_cache", ROOT / "build" / "check_cache"))
_stamp = None


def _check_stamp():
    global _stamp
    if _stamp is None:
        import hashlib
        h = hashlib.sha1()
        for path in (Path(__file__), ROOT / "tools" / "render_server.js",
                     ROOT / "tools" / "node_modules" / "lottie-web" / "package.json"):
            h.update(path.read_bytes() if path.exists() else b"-")
        _stamp = h.hexdigest()
    return _stamp


def animation_key(lottie):
    """What an animation is, for the cache: a hash of it with its numbers to 6 places."""
    import hashlib
    if lottie is None:
        return "-"
    rounded = json.loads(json.dumps(lottie), parse_float=lambda s: round(float(s), 6))
    return hashlib.sha1(json.dumps(rounded, sort_keys=True).encode()).hexdigest()


def cached(parts, find):
    """find()'s issues, or the ones kept for the same parts (animation keys and the like) by the same check."""
    import hashlib
    if CACHE == "off":
        return find()
    key = hashlib.sha1("|".join([_check_stamp(), *parts]).encode()).hexdigest()
    path = Path(CACHE) / f"{key}.json"
    if path.exists():
        try:
            return json.loads(path.read_text())
        except ValueError:
            pass  # (a file cut short: found again)
    found = find()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(found, ensure_ascii=False))
        tmp.replace(path)
    except OSError:
        pass  # (the cache is a help, not the check)
    return found


_RIGS = {}  # live_compose's rigs, kept for the process (rigging a combination took longer than its acting)


def _live(catalog, selection, motion, acting=False):
    import catalog_rig
    lottie, missing = catalog_rig.live_compose(catalog, selection, motion, catalog_rig.reference_head_box(catalog),
                                               _RIGS, acting=acting)
    return lottie


def arm_issues(catalog, selection):
    """[issue] if the arm's front copies change the picture as they switch on at rest."""
    from rig_model import LINEAR, Motion, Track
    shots = []
    for shown in (0, 100):
        m = Motion("rest", 30, 2)
        for track in ARM_TRACKS:
            m.opacity[track] = Track([(0, shown), (2, shown)], [LINEAR])
        m.face_span = (0, 2)
        shots += render(_live(catalog, selection, m), [1])
    mask = changed(*shots)
    if mask.sum() <= ARM_PX:
        return []
    return [{"kind": "arm", "frame": 1, "px": int(mask.sum()), "box": _box(mask),
             "message": f"몸 앞 팔이 켜질 때 쉬는 자세가 바뀝니다({int(mask.sum())}px: 손이 올라가기 시작할 때 깜빡임)",
             "image": picture(shots, mask)}]


def check_motions(selection, motions=None, progress=None):
    """{"kind": "motions", "checked", "missing", "issues"} of a combination's stored motions."""
    import catalog_rig
    from catalog_model import Catalog
    catalog = Catalog()
    manifest = catalog_rig.load_manifest()
    names = motions or list(manifest.get("motions", {}))
    rest_lottie, _ = catalog_rig.compose(catalog, selection, "idle", manifest)
    rest_key, rest = animation_key(rest_lottie), []  # (the rest picture drawn only when a motion is looked at)
    checked, missing, issues = [], [], []

    def look(lottie):
        if rest_lottie and not rest:
            rest.append(render(rest_lottie, [0])[0])
        images = render(lottie, list(range(lottie["op"])))
        found = frame_issues(images, lottie["fr"])
        if rest:
            found += rest_issues(images[0], render(_through_end(lottie), [lottie["op"]])[0], rest[0], lottie["op"])
        return found
    for k, name in enumerate(names):
        if progress:
            progress(k, len(names) + 1, f"{name} 점검")
        lottie, gone = catalog_rig.compose(catalog, selection, name, manifest)
        if lottie is None:
            missing.append(name)
            continue
        found = cached(["motion", animation_key(lottie), rest_key], lambda: look(lottie))
        issues += [{"motion": name, **i} for i in found]
        checked.append(name)
    if progress:
        progress(len(names), len(names) + 1, "몸 앞 팔 점검")
    if "think" in checked or "think" in names:
        issues += [{"motion": "think", **i} for i in arm_issues(catalog, selection)]
    return {"kind": "motions", "checked": checked, "missing": missing, "issues": issues}


def check_acting(selection, script, progress=None):
    """{"kind": "acting", "duration", "issues"} of a script acted by a combination (as POST /api/acting makes it)."""
    import acting
    import motion_types
    from catalog_model import Catalog
    catalog = Catalog()
    if progress:
        progress(0, 3, "연기 만들기")
    mtype, _, _ = motion_types.type_of_selection(catalog, selection)
    motion, perf = acting.performance_motion(script, motion_type=mtype)
    lottie = _live(catalog, selection, motion, acting=True)  # (the hair without its wind, as the acting tab)
    if progress:
        progress(1, 3, f"{lottie['op']}프레임 그리기")
    fps = lottie["fr"]
    found = cached(["acting", animation_key(lottie)],
                   lambda: frame_issues(render(lottie, list(range(lottie["op"]))), fps))
    if progress:
        progress(2, 3, "살펴보기")
    issues = [{"t": i["frame"] / fps, **i} for i in found] + mouth_issues(perf, fps)
    return {"kind": "acting", "duration": perf.duration, "fps": fps,
            "issues": sorted(issues, key=lambda i: i["t"])}


def mouth_issues(perf, fps):
    """[issue] where a line's mouth trembles: it turns back within 3 frames by a small step (0.02-0.25: the same
    size, quickly), or opens more than MOUTH_OPENS times a second (tests/test_acting.py measures it the same)."""
    import acting
    import face_channels as fc
    out = []
    for b in (b for b in perf.beats if b.speaker == "bot"):
        k0 = int(b.start * acting.FPS)
        op = []
        for k in range(k0, int(b.end * acting.FPS) + 1):
            m = fc.controls(perf.pose(k / acting.FPS)).morphs.get("mouth", {})
            op.append(sum(m.get(t, 0) for t in ("open", "oh", "e", "i", "u")))
        turns = [i for i in range(1, len(op) - 1) if (op[i] - op[i - 1]) * (op[i + 1] - op[i]) < 0]
        shakes = [x for x, y in zip(turns, turns[1:]) if y - x <= 3 and 0.02 < abs(op[y] - op[x]) < 0.25]
        if shakes:
            f = (k0 + shakes[0]) * fps / acting.FPS
            out.append({"kind": "mouth", "t": f / fps, "frame": int(f), "px": len(shakes), "box": None, "image": None,
                        "message": f"\"{b.text}\": 입이 작은 폭으로 빠르게 {len(shakes)}번 떨립니다(3프레임 안에 되돌아감)"})
        opens = sum(1 for i in range(1, len(op) - 1) if op[i - 1] < op[i] > op[i + 1])
        if len(op) > acting.FPS // 2 and opens / (len(op) / acting.FPS) > MOUTH_OPENS:
            out.append({"kind": "mouth", "t": b.start, "frame": int(b.start * fps), "px": opens, "box": None,
                        "image": None,
                        "message": f"\"{b.text}\": 입을 1초에 {opens / (len(op) / acting.FPS):.1f}번 여닫습니다(덜덜 떨려 보임)"})
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("kind", choices=("motions", "acting"))
    ap.add_argument("what", help="motions: the selection (JSON); acting: {selection, script} (JSON)")
    ap.add_argument("--motions", nargs="*")
    ap.add_argument("--progress-json", action="store_true")
    args = ap.parse_args()

    def progress(done, total, message):
        if args.progress_json:
            print(json.dumps({"done": done, "total": total, "message": message}, ensure_ascii=False), flush=True)
    what = json.loads(args.what)
    result = check_motions(what, args.motions, progress) if args.kind == "motions" else \
        check_acting(what["selection"], what["script"], progress)
    print(json.dumps({"result": result}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
