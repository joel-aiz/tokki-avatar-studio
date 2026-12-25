"""The 리깅 테스트's motions (파츠 v2) as an outfit's body the engine plays (engine/core/src/worn.rs): build(told), told by the
page (motionData of tools/pose_rig_lab/page.html). The body (clothes, arms, legs, what is on the back and in the hands)
is each frame's flat painted shapes (parts_v2_lottie.Frame: clips and masks cut); the face, the hair and the hats are not
in it, only where they go: the engine draws its own there. docs/parts-v2.md 「데이터 내보내기」."""
import math
from collections import defaultdict

import numpy as np
from pathops import FillType

from parts_v2_lottie import FPS, NOT_READ, Frame, color, merged, outlines

FORMAT, VERSION = "avatar-v2-body", 1
MAX_FRAMES = 301  # (studio_server.RIG_TEST_FRAMES)
SKIN = "#f39f8d"  # the base body's: written as "skin", the engine's avatar's own colour in its place
NEAR = 0.02  # how far a point may be from where it was drawn, for a shape to be another one moved (1 is 2.7 px of 545 x 763)
PLACES = ("head", "face", "chest")  # what the engine draws goes with one of them


def matrix(value):
    if not isinstance(value, list) or len(value) != 6 \
            or not all(type(v) in (int, float) and math.isfinite(v) for v in value):
        raise ValueError(f"{NOT_READ}: matrix")
    return value


def painted(leaves):
    for leaf in merged(leaves):
        lines = [[[round(float(c), 2) for q in points for p in q for c in p], bool(closed)] for points, closed in outlines(leaf["p"])]
        if lines:
            yield {"p": lines, "c": "skin" if leaf["fill"].lower() == SKIN else [round(v, 4) for v in color(leaf["fill"])],
                   "o": round(leaf["op"], 4), "w": leaf["w"] and round(leaf["w"], 3), "e": leaf["p"].fillType == FillType.EVEN_ODD}


def once(body, near=NEAR):
    """`drawn`'s body with its shapes as "outlines" and "shapes" [outline, a, b, c, d, x, y]: most of a motion's shapes are
    one shape moved, turned or stretched, so each outline is written once. An outline's points are whole hundredths: each
    corner from the one before, its two handles from the corner (small numbers, which zip well)."""
    alike = defaultdict(list)
    for i, s in enumerate(body["shapes"]):
        alike[repr((s["c"], s["o"], s["w"], s["e"], [(len(q), closed) for q, closed in s["p"]]))].append(i)
    outlines, shapes = [], [None] * len(body["shapes"])
    for ids in alike.values():
        points = np.array([[c for q, _ in body["shapes"][i]["p"] for c in q] for i in ids]).reshape(len(ids), -1, 2)
        ids = np.array(ids)
        while len(ids):
            middle = points[0].mean(0).round(2)
            corners = np.c_[(points[0] - middle).round(2), np.ones(len(points[0]))]
            m = np.linalg.pinv(corners, rcond=1e-4) @ points
            m[0] = [[1, 0], [0, 1], middle]
            m[:, :2], m[:, 2] = m[:, :2].round(4), m[:, 2].round(2)
            same = np.abs(corners @ m - points).max((1, 2)) <= near
            same[0] = True
            for i, place in zip(ids[same], m[same]):
                shapes[i] = [len(outlines), *(round(v, 4) for v in place.ravel().tolist())]
            whole, subs = (corners[:, :2] * 100).round().astype(int).reshape(-1, 3, 2), []
            for q, closed in body["shapes"][ids[0]]["p"]:
                sub, whole = whole[:len(q) // 6].copy(), whole[len(q) // 6:]
                sub[:, 1:] -= sub[:, :1]
                sub[1:, 0] -= sub[:-1, 0].copy()
                subs.append([sub.ravel().tolist(), closed])
            outlines.append({**body["shapes"][ids[0]], "p": subs})
            points, ids = points[~same], ids[~same]
    return {**body, "outlines": outlines, "shapes": shapes}


def build(told):
    """The engine's file."""
    return once(drawn(told))


def drawn(told):
    """{"xform", "motions": {name: {"label", "face", "frames": [{"svg", *PLACES}]}}} with every painted shape once,
    a frame's by their numbers, back to front; the engine's back hair comes before its `back`th, the rest before its
    `head`th. ValueError, in Korean, for what cannot be read."""
    shapes, motions = {}, {}
    if not isinstance(told, dict) or not isinstance(told.get("motions"), dict) or not told["motions"]:
        raise ValueError(NOT_READ)
    for name, m in told["motions"].items():
        if not isinstance(m, dict) or not isinstance(m.get("frames"), list) or not 2 <= len(m["frames"]) <= MAX_FRAMES:
            raise ValueError(f"data: 프레임 2~{MAX_FRAMES}개가 있어야 합니다")
        face = m.get("face")
        if face is not None and not (isinstance(face, list) and len(face) == 2 and isinstance(face[0], str)
                                     and type(face[1]) in (int, float) and 0 < face[1] < 100):
            raise ValueError(f"{NOT_READ}: face")
        frames = []
        for f in m["frames"]:
            if not isinstance(f, dict) or not isinstance(f.get("svg"), str):
                raise ValueError(NOT_READ)
            leaves = Frame(f["svg"]).leaves
            marks = [next((i for i, leaf in enumerate(leaves) if leaf["g"] == f"live:{k}"), None) for k in ("back", "head")]
            if None in marks or marks[0] > marks[1]:
                raise ValueError(f"{NOT_READ}: live")
            ids, ends = [], []
            for run in (leaves[:marks[0]], leaves[marks[0] + 1:marks[1]], leaves[marks[1] + 1:]):
                for s in painted(run):
                    key = repr(s)
                    ids.append(shapes.setdefault(key, (len(shapes), s))[0])
                ends.append(len(ids))
            frames.append({"s": ids, "back": ends[0], "head": ends[1], "at": [matrix(f.get(k)) for k in PLACES]})
        motions[name] = {"label": str(m.get("label", name)), "face": face, "frames": frames}
    return {"format": FORMAT, "version": VERSION, "fps": FPS, "xform": matrix(told.get("xform")), "motions": motions,
            "shapes": [s for _, s in shapes.values()]}
