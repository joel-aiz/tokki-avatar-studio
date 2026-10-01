"""Skin weight functions. Each returns weight_fn(points Nx2) -> {bone: N weights}."""
import numpy as np


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def chain_weights(anchor_bone, bones, joints, anchor_span=0.25, blend=(0.15, 0.2)):
    """Weights for an appendage along a joint polyline (e.g. a tail).

    joints: [j0, j1, ..., jn] world points; bones[k] rotates segment j_k -> j_k+1.
    anchor_bone keeps the base (u < anchor_span) attached to the parent.
    Blending between consecutive bones is a smoothstep around each inner joint.
    """
    joints = [np.asarray(j, float) for j in joints]
    seg_len = [np.linalg.norm(b - a) for a, b in zip(joints, joints[1:])]
    total = sum(seg_len)
    starts = np.cumsum([0] + seg_len[:-1]) / total  # arc-length param of each segment start

    def chain_param(pts):
        best_d = np.full(len(pts), np.inf)
        u = np.zeros(len(pts))
        for k, (a, b) in enumerate(zip(joints, joints[1:])):
            ab = b - a
            t = np.clip(((pts - a) @ ab) / (ab @ ab), 0, 1)
            d = np.linalg.norm(pts - (a + t[:, None] * ab), axis=1)
            closer = d < best_d
            best_d[closer] = d[closer]
            u[closer] = starts[k] + t[closer] * seg_len[k] / total
        return u

    def fn(pts, **_):
        u = chain_param(pts)
        w_anchor = 1 - smoothstep(0.0, anchor_span, u)
        # membership of each bone: 1 after its start joint, handed over at the next one
        member = []
        for k in range(len(bones)):
            enter = smoothstep(starts[k] - blend[0], starts[k] + blend[1], u) if k > 0 else np.ones_like(u)
            leave = smoothstep(starts[k + 1] - blend[0], starts[k + 1] + blend[1], u) if k + 1 < len(bones) else np.zeros_like(u)
            member.append(np.clip(enter - leave, 0, 1))
        member = np.array(member) * (1 - w_anchor)
        out = {anchor_bone: w_anchor}
        for name, w in zip(bones, member):
            out[name] = out.get(name, 0) + w
        s = sum(out.values())
        return {k: v / s for k, v in out.items()}

    return fn


TORSO, ARM_L, ARM_R, LEG_L, LEG_R, SKIRT = 1, 2, 3, 4, 5, 6  # regions.py
def region_weights(label_map, arms, armpit_y, root="root", elbow_blend=0.08, shoulder_blend=(0.1, 10.0),
                   armpit_tube=(0.08, 4.0), legs=None, knee_blend=0.02, hip_blend=0.15, split_x=None,
                   skirt_waist=(-0.15, 0.08)):
    """Weights from a region label map (torso / arm_L / arm_R) instead of distance.

    The arms of this art style are separated from the torso by a gap of only a
    few pixels, so distance alone cannot tell them apart; region labels can.
    - torso vertices follow root, except within shoulder_blend[1] px of a shoulder
      pivot, where up to half of the upper arm is blended in to soften the crease
    - arm vertices are split between upper arm and forearm by their position
      along shoulder->hand, blended over +-elbow_blend around the elbow, and
      handed back to root just around the shoulder (param < shoulder_blend[0])
    - leg vertices (legs given) are split between thigh and shin the same way along
      hip->foot, blended over +-knee_blend around the knee, and handed over from root
      just below the hip (param 0 .. hip_blend), so the top of a leg stays with the hips
    - allow_arms=False (per path) pins the whole path to root
    - region (per path: a piece cut at the region borders, splitting.py) labels every
      vertex of the path; the armpit tube is not needed then
    label_map: full-canvas int array where every pixel has a label.
    arms: {"L"|"R": {"shoulder", "elbow", "hand", "radius"}}; legs: {"L"|"R": {"hip", "knee", "foot"}}.
    """
    H, W = label_map.shape

    def fn(pts, allow_arms=True, region=None, tube=True):
        n = len(pts)
        out = {root: np.ones(n)}
        if not allow_arms:
            return out
        if region is not None:
            labels = np.full(n, region)
        else:
            xi = np.clip(pts[:, 0].round().astype(int), 0, W - 1)
            yi = np.clip(pts[:, 1].round().astype(int), 0, H - 1)
            labels = label_map[yi, xi]
        for side, label in (("L", ARM_L), ("R", ARM_R)):
            arm = arms[side]
            upper, fore = np.zeros(n), np.zeros(n)
            sh, hand = np.asarray(arm["shoulder"]), np.asarray(arm["hand"])
            axis = hand - sh
            t = ((pts - sh) @ axis) / (axis @ axis)
            elbow_t = ((np.asarray(arm["elbow"]) - sh) @ axis) / (axis @ axis)
            rel = pts - sh
            lateral = np.abs(axis[0] * rel[:, 1] - axis[1] * rel[:, 0]) / np.linalg.norm(axis)

            # the armpit vertex of a sleeve sits in the shoulder area where the label
            # map says "torso"; on arm-covering paths, anything within the arm's
            # radius of its centerline (below the shoulder pivot) is arm, so the
            # inner edge rotates with the arm and the arm keeps its width
            # only above the armpit: below it the row-run labels are reliable, and the
            # shirt's side seam (inside the tube's reach) must stay on the torso
            in_tube = ((t >= armpit_tube[0]) & (lateral <= arm["radius"] + armpit_tube[1])
                       & (pts[:, 1] < armpit_y) & (region is None) & tube)
            on_arm = (labels == label) | (in_tube & (labels == TORSO))
            w_fore = smoothstep(elbow_t - elbow_blend, elbow_t + elbow_blend, t)
            w_arm = smoothstep(-shoulder_blend[0], shoulder_blend[0], t)
            upper[on_arm] = (w_arm * (1 - w_fore))[on_arm]
            fore[on_arm] = (w_arm * w_fore)[on_arm]

            near_shoulder = (labels == TORSO) & (np.linalg.norm(pts - sh, axis=1) < shoulder_blend[1])
            d = np.linalg.norm(pts - sh, axis=1)
            upper[near_shoulder] = 0.5 * (1 - smoothstep(0, shoulder_blend[1], d))[near_shoulder]

            out[root] = out[root] - upper - fore
            out[f"upperarm_{side}"] = upper
            out[f"forearm_{side}"] = fore
        for side, label in (("L", LEG_L), ("R", LEG_R)) if legs else ():
            leg, on_leg = legs[side], labels == label
            if not on_leg.any():  # every bone keeps a weight (0 here): baking asks per bone
                out[f"thigh_{side}"], out[f"shin_{side}"] = np.zeros(n), np.zeros(n)
                continue
            hip, foot = np.asarray(leg["hip"]), np.asarray(leg["foot"])
            axis = foot - hip
            t = ((pts - hip) @ axis) / (axis @ axis)
            knee_t = ((np.asarray(leg["knee"]) - hip) @ axis) / (axis @ axis)
            w_leg = smoothstep(0, hip_blend, t) * on_leg
            w_shin = smoothstep(knee_t - knee_blend, knee_t + knee_blend, t)
            out[root] = out[root] - w_leg
            out[f"thigh_{side}"] = w_leg * (1 - w_shin)
            out[f"shin_{side}"] = w_leg * w_shin
        if legs and split_x is not None and region == SKIRT:
            # a skirt (or a coat's hem, a dress) over the legs flares with them: below the hips each side
            # swings with its thigh, the more the farther out (0 down the middle, all past the leg's
            # middle), so the legs stay under it; the waist stays put
            for side in ("L", "R"):
                hip, foot = np.asarray(legs[side]["hip"]), np.asarray(legs[side]["foot"])
                axis = foot - hip
                t = ((pts - hip) @ axis) / (axis @ axis)
                w = smoothstep(skirt_waist[0], skirt_waist[1], t) * smoothstep(split_x, hip[0], pts[:, 0])
                out[root] = out[root] - w
                out[f"thigh_{side}"] = out[f"thigh_{side}"] + w
        return out

    return fn
