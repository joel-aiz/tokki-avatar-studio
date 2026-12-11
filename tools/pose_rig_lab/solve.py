"""Find the skeleton in a designer's pose SVGs: one base pose and poses drawn by moving copies of the base's parts.

Each part of a pose is the base's part turned and moved (no other change). A bone is a group of parts that move
together. A limb piece and its mirror on the other side fit each other turned round, so which pose piece belongs to
which bone is chosen by the joints: of every left/right assignment, the one whose joints stay together. Each joint's
pivot is the base point that a parent and its child carry to the same place in every pose (least squares). What a
pose does beyond turning about the pivots (a thigh slid up to show a lifted knee) is kept as the joint's offset.

    solve(base_svg, [pose_svg, ...]) -> {"bones", "pivots", "root_pivot", "poses": {name: {"angles", "offsets",
    "root", "order", "gaps"}}, "elements"}
"""
import itertools
import re
from pathlib import Path

import numpy as np

# bone: (parent, parts by base id; the first is matched, the others must land with the same move)
BONES = {
    "pelvis": (None, ["Union_4"]),
    "torso": ("pelvis", ["Subtract", "Intersect_3", "Ellipse 1398", "body_3"]),
    "head": ("torso", ["face", "earL", "mouth", "teeth", "eye", "eye_pupil", "nose", "front_hair"]),
    "upperL": ("torso", ["Union"]), "foreL": ("upperL", ["Intersect", "body"]),
    "upperR": ("torso", ["Union_2"]), "foreR": ("upperR", ["Intersect_2", "body_2"]),
    "thighL": ("pelvis", ["Union_3"]), "calfL": ("thighL", ["Union_7", "Intersect_5"]),
    "thighR": ("pelvis", ["Union_5"]), "calfR": ("thighR", ["Union_6", "Intersect_4"]),
}
# parts that ride a bone but are not matched (a sole: a plain rectangle, drawn mirrored in some poses), each drawn
# right after the part named
RIDERS = {"Rectangle 43457_2": ("calfL", "Intersect_5"), "Rectangle 43457": ("calfR", "Intersect_4")}
STATIC = ["-"]  # the background
PAIRS = [("upperL", "upperR"), ("foreL", "foreR"), ("thighL", "thighR"), ("calfL", "calfR")]
# first guesses of the pivots (base coordinates), read off where the pieces overlap
GUESS = {"torso": (100, 180), "head": (100, 140), "upperL": (97, 147), "upperR": (103, 147), "foreL": (66, 150),
         "foreR": (134, 150), "thighL": (91.5, 184), "thighR": (108.5, 184), "calfL": (90, 208), "calfR": (110, 208)}


def points(d):
    toks = re.findall(r"[MLHVCZmlhvcz]|-?\d*\.?\d+(?:e-?\d+)?", d)
    out, i, cmd, cur = [], 0, None, (0.0, 0.0)
    while i < len(toks):
        if re.match(r"[A-Za-z]", toks[i]):
            cmd = toks[i]; i += 1
            if cmd in "Zz":
                continue
        n = lambda k: float(toks[i + k])
        if cmd in "ML":
            cur = (n(0), n(1)); out.append(cur); i += 2
        elif cmd == "H":
            cur = (n(0), cur[1]); out.append(cur); i += 1
        elif cmd == "V":
            cur = (cur[0], n(0)); out.append(cur); i += 1
        elif cmd == "C":
            out += [(n(0), n(1)), (n(2), n(3))]; cur = (n(4), n(5)); out.append(cur); i += 6
        else:
            raise ValueError(f"path command {cmd} is not read")
    return np.array(out)


def rect_points(a):
    g = lambda k: float(re.search(rf' {k}="([^"]*)"', a).group(1)) if re.search(rf' {k}="', a) else 0.0
    x, y, w, h = g("x"), g("y"), g("width"), g("height")
    pts = np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])
    m = re.search(r"matrix\(([^)]*)\)", a)
    if m:
        A = [float(v) for v in m.group(1).split()]
        pts = pts @ np.array([[A[0], A[1]], [A[2], A[3]]]) + np.array([A[4], A[5]])
    return pts


def parts(path):
    s = Path(path).read_text()
    out = []
    for m in re.finditer(r"<(path|rect)([^>]*)/>", s):
        a = m.group(2)
        idm = re.search(r' id="([^"]*)"', a)
        pts = points(re.search(r' d="([^"]*)"', a).group(1)) if m.group(1) == "path" else rect_points(a)
        out.append({"id": idm.group(1) if idm else "-", "fill": re.search(r' fill="([^"]*)"', a).group(1),
                    "pts": pts, "markup": m.group(0)})
    return out


def rigid(a, b):
    ca, cb = a.mean(0), b.mean(0)
    U, _, Vt = np.linalg.svd((a - ca).T @ (b - cb))
    R = (U @ Vt).T
    if np.linalg.det(R) < 0:
        return None
    t = cb - R @ ca
    return R, t, float(np.sqrt(((a @ R.T + t - b) ** 2).sum(1).mean()))


def _rms(a, R, t, b):
    return float(np.sqrt(((a @ R.T + t - b) ** 2).sum(1).mean()))


def unit_candidates(base, pose, ids):
    """moves that carry all of a bone's parts onto pose parts at once: [(R, t, [pose index of each part])]"""
    by = {p["id"]: p for p in base}
    out = []
    for j, q in enumerate(pose):
        b0 = by[ids[0]]
        if q["fill"] != b0["fill"] or len(q["pts"]) != len(b0["pts"]):
            continue
        r = rigid(b0["pts"], q["pts"])
        if not r or r[2] > 0.3:
            continue
        R, t, _ = r
        idx = [j]
        for pid in ids[1:]:
            bp = by[pid]
            hit = [k for k, q2 in enumerate(pose) if q2["fill"] == bp["fill"] and len(q2["pts"]) == len(bp["pts"])
                   and _rms(bp["pts"], R, t, q2["pts"]) < 0.5]
            if not hit:
                break
            idx.append(hit[0])
        else:
            out.append((R, t, idx))
    return out


def gap(world, bone, p):
    parent = BONES[bone][0]
    (Rc, tc, _), (Rp, tp, _) = world[bone], world[parent]
    return float(np.linalg.norm((Rc @ p + tc) - (Rp @ p + tp)))


def solve_pose(base, pose, piv, name):
    cands = {b: unit_candidates(base, pose, ids) for b, (_, ids) in BONES.items()}
    missing = [b for b, c in cands.items() if not c]
    if missing:
        raise ValueError(f"{name}: no parts found for {missing}")
    pair_opts = [[(a, c) for a in cands[l] for c in cands[r] if a[2][0] != c[2][0]] for l, r in PAIRS]
    single = {b: cands[b][0] for b in BONES if all(b not in pr for pr in PAIRS)}
    best = None
    for combo in itertools.product(*pair_opts):
        world = dict(single)
        for (l, r), (a, c) in zip(PAIRS, combo):
            world[l], world[r] = a, c
        score = sum(gap(world, b, np.array(piv[b])) for b in piv)
        if best is None or score < best[0]:
            best = (score, world)
    return best[1]


def solve_pivots(worlds):
    piv = {}
    for bone, (parent, _) in BONES.items():
        if parent is None:
            continue
        M = np.vstack([w[bone][0] - w[parent][0] for w in worlds] + [0.05 * np.eye(2)])
        v = np.concatenate([w[parent][1] - w[bone][1] for w in worlds] + [0.05 * np.array(GUESS[bone], float)])
        piv[bone] = np.linalg.lstsq(M, v, rcond=None)[0]
    return piv


def angle(R):
    return float(np.degrees(np.arctan2(R[1, 0], R[0, 0])))


def solve(base_svg, pose_svgs):
    base = parts(base_svg)
    poses = {Path(p).stem: parts(p) for p in pose_svgs}
    piv = {b: np.array(g, float) for b, g in GUESS.items()}
    for _ in range(3):
        worlds = {n: solve_pose(base, q, piv, n) for n, q in poses.items()}
        piv = solve_pivots(list(worlds.values()))
    root_pivot = piv["torso"]
    out = {"bones": {b: {"parent": par, "parts": ids} for b, (par, ids) in BONES.items()},
           "riders": {k: v[0] for k, v in RIDERS.items()},
           "pivots": {b: [round(float(v), 3) for v in p] for b, p in piv.items()},
           "root_pivot": [round(float(v), 3) for v in root_pivot], "poses": {},
           "elements": [{"id": p["id"], "markup": p["markup"]} for p in base]}
    rest = {"angles": {b: 0.0 for b in BONES}, "offsets": {b: [0.0, 0.0] for b in BONES if BONES[b][0]},
            "root": {"angle": 0.0, "move": [0.0, 0.0]}, "order": [p["id"] for p in base], "gaps": {}}
    out["poses"][Path(base_svg).stem] = rest
    for n, w in worlds.items():
        ang, off, gaps = {}, {}, {}
        for b, (par, _) in BONES.items():
            if par is None:
                continue
            a = angle(w[b][0]) - angle(w[par][0])
            ang[b] = round((a + 180) % 360 - 180, 3)
            Rc, tc, _ = w[b]; Rp, tp, _ = w[par]
            p = piv[b]
            o = Rp.T @ (Rc @ p + tc - tp) - p
            off[b] = [round(float(v), 3) for v in o]
            gaps[b] = round(float(np.linalg.norm(o)), 2)
        Rr, tr, _ = w["pelvis"]
        ang["pelvis"] = round(angle(Rr), 3)
        move = Rr @ root_pivot + tr - root_pivot
        # draw order: base ids in the order the pose file draws them; the soles right after their shoes
        where = {pid: k for b, (_, ids) in BONES.items() for pid, k in zip(ids, w[b][2])}
        order = ["-"] + sorted(where, key=lambda pid: where[pid])
        for rid, (_, after) in RIDERS.items():
            order.insert(order.index(after) + 1, rid)
        if len(order) != len(base):
            raise ValueError(f"{n}: {len(order)} parts placed of {len(base)}")
        out["poses"][n] = {"angles": ang, "offsets": off,
                           "root": {"angle": ang.pop("pelvis"), "move": [round(float(v), 3) for v in move]},
                           "order": order, "gaps": gaps}
        out["poses"][n]["angles"]["pelvis"] = 0.0
    return out


if __name__ == "__main__":
    import json
    import sys
    r = solve(sys.argv[1], sys.argv[2:])
    print(json.dumps({"pivots": r["pivots"], "gaps": {n: p["gaps"] for n, p in r["poses"].items()}}, ensure_ascii=False, indent=1))
