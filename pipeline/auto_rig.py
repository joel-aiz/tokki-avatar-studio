"""Derive bones, pivots, part->bone mapping and skins from part geometry.

Side naming follows the assets (earL is on the screen-left): L = screen left.

Roles
  known slot names (face, eye, ...)  -> fixed bone by name
  unnamed groups, classified by mask geometry relative to face/body:
    head_accessory  centroid above the neck               -> head
    outfit          >= 60% of its pixels overlap the body -> skinned like the body
    appendage       drawn behind the body                 -> chain-skinned (tail)
    prop            anything else                         -> nearest hand

Everything can be overridden per part in rig_overrides.json:
  {"<part name>": {"role": "prop", "bone": "forearm_R"}}
"""
import copy as copy_module
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pathops
from scipy import ndimage

import accessories
import motions as motion_defs

from generated import (EXPR_BROWS, PUPIL_TEARS, confetti_layout, confetti_parts, expr_brows_part, brow_look, BROW_LIDS, BROW_BROWN, EXPR_RIDGE, SHINE_GROW, TEARY_GROW, eye_shine_part, pupil_glare_part, pupil_shine_part, pupil_tear_parts, DRAWN_LID_SHAPES, PUPIL_DARK_CIRCLE, PUPIL_LID_GROW, PUPIL_LID_SHAPES, anger_part, mouth_line_part, pupil_eye_part, art_lid_arch, art_lid_rest, brow_targets, flush_part, wink_lid_part, dark_circles_part, drool_part, drops_part, exclaim_part,
                       eye_arcs_part, eye_circles, fear_shade_part, first_fill, gloom_part, heart_eyes_part,
                       lids_part, lower_lids_part, orbit_star_part, sigh_part, question_part, sparkle_part, spiral_eye_part,
                       sorry_drop_part, sweat_part, thought_parts, bulb_parts, twinkle_parts, swirl_part, tear_drop_part, teeth_part, tension_part, tongue_part,
                       thanks_heart_part, heartbeat_center, heartbeat_part, welling_part,
                       wink_arc_part, wink_star_part, zigzag_part, zzz_part)
from morph import MouthShape, points_d, split_ear, mouth_bend_target, mouth_shape_target, scale_each_target, \
    side_target, tongue_d, tongue_out_points
from raster import part_mask, row_runs
from rig_model import Bone, Rig, Skin
from svg_to_lottie import bezier_points, load_svg_paths, parse_d
from weights import chain_weights, region_weights
import generated as generated_shapes
import regions
import splitting

ROOT = Path(__file__).resolve().parent.parent

HEAD_PARTS = {"face", "earL", "earR", "nose", "teeth", "core_hair", "back_hair", "deco_hair", "back_deco_hair"}
# a turned head (face_channels head_turn): what lies on the face (eyes, mouth, cheeks, brows, the effects
# drawn on them, glasses and beards) rides the "features" bone under the head and slides toward the side
# turned to; the nose, standing out of the face, slides further; the ears and the back hair, behind it,
# slide the other way. The face outline and the hair around it stay with the head
FEATURES_BONE = "features"
TURN_BONES = {"nose": "nose", "earL": "ears", "earR": "ears", "back_hair": "back_hair",
              "back_deco_hair": "back_hair"}  # part -> bone
# layerKeys: glasses sit on the eyes, beards around the mouth
FEATURE_LAYERS = {"faceitem", "faceitem_front", "beard", "beard_back", "beard_rear"}
# effects around the head, not on the face: they stay with the head as the features turn
MARK_EYE_SPOT = (3.0, -3.5)  # eye radii from the screen-right eye's center: where a comic mark's middle goes (up and
# out on the eye's diagonal, by the head's top-right edge; the sorry drop's middle too); the scared zigzag stays by the
# head's corner
FOREHEAD_UP = 2.6  # eye radii up from between the eyes: the forehead a motion's drawn graphic can attach to
HEAD_EFFECTS = {"bulb", "bulb_rays", "twinkle_a", "twinkle_b", "twinkle_c", "thought", "thought_dot1", "thought_dot2", "thought_dot3", "exclaim", "zzz", "zigzag", "tension", "anger", "question", "sparkle", "swirl", "star_a",
                "star_b", "sweat_drops", "cold_sweat", "gloom", "fear_shade", "sorry_drop",
                "wink_star"}
BODY_EFFECTS = {"thanks_heart", "thanks_heart_chest", "heartbeat"}  # effects on the body (over the hand on the chest): on root, not moving with the head
MOUTH_PART = "mouth"     # own bone + morph targets; drawn teeth ride its bone as the upper teeth (no morph)
CHEEK_PART = "facedeco"  # blush; own bone so it can rise with a smile
# mouth shapes after reference/face_expr*.png (px for the 47x6 mouth bar; see morph.MouthShape)
MOUTH_SHAPES = {
    "open": MouthShape(0.8, 0.7, depth=18, corner=0.9, tongue=0.45),                # talking "a"
    "o": MouthShape(0.46, 0.46, depth=17, corner=1.0, top_arch=6, tongue=0.3),      # round "O" (surprised)
    "e": MouthShape(1.1, 1.0, depth=8, corner=0.95, top_curve=-2, tongue=0.3),      # talking "e"
    "oh": MouthShape(0.7, 0.66, depth=15, corner=1.0, top_arch=2, tongue=0.3),       # talking "o" (teeth fit)
    "smile": MouthShape(1.25, 1.0, depth=22, corner=0.97, top_curve=-4, tongue=0.45),  # happy "D"
    "grimace": MouthShape(0.85, 1.05, depth=18, corner=0.45, bottom_bump=5, tongue=0.45),  # angry/flustered
    "scream": MouthShape(1.1, 1.2, depth=24, corner=0.55, top_curve=3, bottom_bump=6, tongue=0.45),  # scared
    "sad": MouthShape(0.88, 0.88, depth=13, corner=0.98, top_curve=10, bottom_curve=10, tongue=0.35),  # "∩"
    "yawn": MouthShape(0.74, 0.68, depth=20, corner=0.85, tongue=0.45, teeth=0),     # tired: tall, drawn teeth
    # fit; a face drawn without teeth yawns without them (as faceexpression002-06 is drawn)
    "wobble": MouthShape(0.85, 1.0, depth=16, corner=0.6, bottom_bump=4, tilt=-4, tongue=0.45),  # dizzy
    "bored": MouthShape(0.75, 0.75, top_curve=3, bottom_curve=3),                    # flat "∩", teeth below
    "smirk": MouthShape(0.9, 0.9, top_curve=-4, bottom_curve=-4, tilt=-7),           # closed, right corner up
    # speech and holding back (face_channels, acting): "i" wide and flat, "u" small and round (smaller
    # than "o"), lips pressed thin
    "i": MouthShape(1.2, 1.15, depth=5, corner=0.98, top_curve=-1.5, tongue=0.15),  # talking "i"
    "u": MouthShape(0.6, 0.55, depth=11, corner=1.0, top_arch=5, tongue=0.0),       # talking "u" (drawn teeth fit)
    "press": MouthShape(0.82, 0.82, depth=-2.0, corner=0.9),                          # pressed shut
    "flat": MouthShape(0.9, 0.9, depth=-1.0, corner=0.9),  # unamused: a straight line (a drawn smile or curve
    # straightened all the way: press, at part weight, left some of it)
}
EYE_PARTS = {"eye", "eye_pupil"}
DRAWN_LID_PART = "eyelid"  # lids drawn in the face (faceexpression002): the generated lids replace them
PUPIL_BLINK = {"half": (1.1, 0.55), "closed": (1.3, 0.16)}  # (x, y) scale of a dot mid-blink / shut: a dash
BROWS_PART = "brows"       # eyebrows drawn in the face: they morph (generated.BROW_SHAPES)
# teardrops (part = bone name, eye index, x offset in eye radii): two per eye so a new
# one can form while the last one is still running down
# (faceexpression001-04: the left one from the outer side, the right one from the inner side)
TEAR_DROPS = (("tear_l1", 0, 0.0), ("tear_l2", 0, 0.0), ("tear_r1", -1, 0.0), ("tear_r2", -1, 0.0))
BODY_PART = "body"
OUTFIT_OVERLAP = 0.6
FAINT_THRESHOLD = 0.02  # a part's shape when none of it is over half opaque


def bbox(mask):
    ys, xs = np.nonzero(mask)
    return xs.min(), ys.min(), xs.max(), ys.max()


def centroid(mask):
    ys, xs = np.nonzero(mask)
    return np.array([xs.mean(), ys.mean()])


# ---------------------------------------------------------------- skeleton geometry
def leg_divider(body_paths, part):
    """The line drawn between the legs (a thin, tall subpath low on the body): (x, top y) in
    canvas coordinates, or None."""
    best = None
    for p in body_paths:
        for b in p["subpaths"]:
            v = bezier_points(b)[:, 0] + np.array([part["x"], part["y"]])
            (x0, y0), (x1, y1) = v.min(axis=0), v.max(axis=0)
            if x1 - x0 <= 4 and y1 - y0 >= 30 and (best is None or y1 - y0 > best[2]):
                best = ((x0 + x1) / 2, y0, y1 - y0)
    return None if best is None else (float(best[0]), float(best[1]))


def analyze_body(body_mask, divider=None):
    """Torso axis, root, arm and leg joints from the row structure of the body silhouette.

    Rows below the armpits split into 3 runs: arm | torso | arm. The legs part below the
    crotch: where the line drawn between them starts (`divider`: (x, top y), see leg_divider),
    else two thirds of the way from the armpits to the feet, split at the torso axis.
    """
    x0, y0, x1, y1 = bbox(body_mask)
    split_rows = []
    for y in range(y0, y1 + 1):
        runs = row_runs(body_mask[y])
        if len(runs) == 3:
            split_rows.append((y, runs))
    if not split_rows:
        raise ValueError("could not find separated arms in the body silhouette")

    torso_centers = np.array([(r[1][0] + r[1][1]) / 2 for _, r in split_rows])
    torso_half = float(np.median([(r[1][1] - r[1][0]) / 2 for _, r in split_rows]))
    torso_x = float(np.median(torso_centers))
    armpit_y = split_rows[0][0]

    arms = {}
    for side, idx in (("L", 0), ("R", 2)):
        ys = np.array([y for y, _ in split_rows], float)
        cx = np.array([(r[idx][0] + r[idx][1]) / 2 for _, r in split_rows])
        width = float(np.median([r[idx][1] - r[idx][0] + 1 for _, r in split_rows]))
        a, b = np.polyfit(ys, cx, 1)  # arm centerline x = a*y + b
        shoulder_y = armpit_y - width  # the upper arm starts about one arm-width above the armpit
        hand_y = ys.max() - width / 2   # center of the round hand at the bottom
        shoulder = np.array([a * shoulder_y + b, shoulder_y])
        hand = np.array([a * hand_y + b, hand_y])
        arms[side] = {"shoulder": shoulder, "elbow": (shoulder + hand) / 2, "hand": hand, "radius": width / 2}

    # inner arm edges (facing the torso), for splitting the shoulder area above the armpit
    ys = np.array([y for y, _ in split_rows], float)
    inner = {"L": np.polyfit(ys, [r[0][1] for _, r in split_rows], 1),
             "R": np.polyfit(ys, [r[2][0] for _, r in split_rows], 1)}

    # legs: hip at the crotch over each leg's middle, knee halfway to the foot
    split_x, crotch_y = divider if divider else (torso_x, armpit_y + 2 * (y1 - armpit_y) / 3)
    leg_rows = [row_runs(body_mask[y]) for y in range(int(crotch_y), int(crotch_y + 0.6 * (y1 - crotch_y)))]
    spans = [next(((a, b) for a, b in runs if a <= split_x <= b), None) for runs in leg_rows]
    spans = [s for s in spans if s] or [(torso_x - torso_half, torso_x + torso_half)]
    legs = {}
    for side, pick in (("L", lambda s: (s[0], split_x)), ("R", lambda s: (split_x, s[1]))):
        edges = np.array([pick(s) for s in spans], float)
        cx, half = float(np.median(edges.mean(axis=1))), float(np.median(edges[:, 1] - edges[:, 0])) / 2
        hip, foot = np.array([cx, crotch_y]), np.array([cx, y1 - half / 2])
        legs[side] = {"hip": hip, "knee": (hip + foot) / 2, "foot": foot, "radius": half}

    return {
        "torso_x": torso_x, "torso_half": torso_half, "armpit_y": armpit_y,
        "top_y": y0, "bottom_y": y1, "arms": arms, "inner_edges": inner,
        "arm_bottom_y": int(ys.max() + 1),
        "crotch_y": float(crotch_y), "leg_split_x": float(split_x), "legs": legs,
    }


def appendage_joints(part, mask, attach_mask):
    """Chain joints for a tail-like part: base buried deepest in the body, tip farthest away."""
    depth = ndimage.distance_transform_edt(attach_mask)
    pts = np.concatenate([bezier_points(b)[:, 0] for p in load_svg_paths(ROOT / part["svg"])
                          for b in p["subpaths"]]) + np.array([part["x"], part["y"]])
    xi = np.clip(pts[:, 0].round().astype(int), 0, mask.shape[1] - 1)
    yi = np.clip(pts[:, 1].round().astype(int), 0, mask.shape[0] - 1)
    j0 = pts[np.argmax(depth[yi, xi])]

    ys, xs = np.nonzero(mask)
    pix = np.c_[xs, ys].astype(float)
    dist = np.linalg.norm(pix - j0, axis=1)
    j2 = pix[dist >= np.quantile(dist, 0.9)].mean(axis=0)
    axis = j2 - j0
    t = (pix - j0) @ axis / (axis @ axis)
    j1 = pix[(t > 0.45) & (t < 0.55)].mean(axis=0)
    return j0, j1, j2


# ---------------------------------------------------------------- rig assembly
def classify(part, masks, face_bottom, body_mask, body_z):
    m = masks[part["name"]]
    if centroid(m)[1] < face_bottom:
        return "head_accessory"
    if (m & body_mask).sum() / max(m.sum(), 1) >= OUTFIT_OVERLAP:
        return "outfit"
    if part["z"] < body_z:
        return "appendage"
    return "prop"


def region_skins(parts, masks, body_mask, geo, out_dir):
    """Cut the body and each outfit item at its arm / leg / torso borders (regions.py: from the
    item's own shape, splitting.py: the pieces) and give each item a skin whose pieces move with
    their own limb. Rewrites the parts' "svg" to the cut files in out_dir.
    Returns ({part: Skin}, the body's region label map)."""
    groups = {}
    for name, part in parts.items():
        if name == BODY_PART or part["role"] == "outfit":
            key = ("base", "-") if name == BODY_PART else (part.get("slot") or "", part.get("item") or name)
            groups.setdefault(key, []).append(name)
    body_gaps = regions.body_gaps(body_mask, geo)
    skins, body_labels = {}, None
    for (slot, item), names in groups.items():
        mask = np.logical_or.reduce([masks[n] for n in names])
        subs = [bezier_points(b)[:, 0] + np.array([parts[n]["x"], parts[n]["y"]])
                for n in names for q in load_svg_paths(ROOT / parts[n]["svg"]) for b in q["subpaths"]]
        gaps = body_gaps if slot == "base" else \
            regions.own_gaps(body_gaps, mask & ~splitting.line_mask([parts[n] for n in names], mask.shape), geo)
        arm_polys = None if slot in regions.NO_ARMS else \
            regions.arm_polygons(geo, gaps, None if slot == "base" else mask)
        # drawn with too many points to move with the legs (regions.HEAVY_POINTS): all of it on the torso, as drawn
        fixed = slot in regions.HEAVY_SLOTS and sum(len(s) for s in subs) > regions.HEAVY_POINTS
        legs = slot == "base" or (not fixed and regions.has_legs(slot, subs, mask, geo))
        dividers = splitting.leg_dividers([parts[n] for n in names], geo) if legs else []
        gloves = regions.glove_zones(geo, mask) if arm_polys and slot != "base" else None
        labels = regions.region_map(mask.shape, geo, arm_polys, legs)
        skin = Skin(region_weights(labels, geo["arms"], geo["armpit_y"], legs=geo["legs"],
                                   split_x=geo["leg_split_x"]), base="root",
                    path_context=splitting.piece_region(labels))
        for n in names:
            out = Path(out_dir) / "regions" / f"{n}.svg"
            splitting.split_svg(parts[n], geo, arm_polys, legs, out, dividers,
                                skirts=slot not in regions.ALWAYS_LEGS, gloves=gloves, webs=slot != "base",
                                flare=not fixed)
            parts[n]["svg"] = str(out.relative_to(ROOT)) if out.is_relative_to(ROOT) else str(out)
            skins[n] = skin
        if slot == "base":
            body_labels = labels
    return skins, body_labels


ARM_FRONT = "~armR"          # a part's copy of its screen-right arm pieces, drawn in front (arm_front_copies)
ARM_FRONT_TRACK = "arm_front_R"  # the opacity track that shows them (motions.think)
ARM_FRONT_COVER = "~cover"   # another item's piece over the arm at rest, kept over the copies at rest (arm_front_copies)
ARM_FRONT_COVER_UNDER = 586  # parts with a band (catalog) under this are drawn under the copies (catalog_rig.ARM_FRONT_BANDS)
ARM_FRONT_FORE = "~fore"    # the forearm's half of a copy, drawn over every upper arm's (split_at_elbow)
ARM_FRONT_EDGE = "~edge"    # an outfit's edge over the skin arm away from its sleeve (arm_front_copies)
ARM_FRONT_EDGE_TRACK = "arm_front_edge_R"  # the opacity track that shows it: at rest, till the outline shows
ARM_FRONT_LINE = "~line"    # a copy's outline (arm_front_line): over a body of its color the arm showed no shape
ARM_FRONT_LINE_TRACK = "arm_front_line_R"  # the opacity track that shows the outlines (motions.think)
ARM_FRONT_LINE_WIDTH = 1.4   # px: the outfits' own lines (0.5 at the assets' scale, 1.36 on the canvas)
ARM_FRONT_LINE_ALPHA = 0.15  # black over the color, like the outfits' own lines
ARM_FRONT_LINE_SMOOTH = 3.0  # px: notches and steps narrower than twice this closed under the outline
ARM_FRONT_LINE_FROM = 0.5   # share of the upper arm down from the shoulder the outline starts at
ELBOW_OVERLAP = 1.0          # px a forearm piece of a copy (not a faint line) reaches back over the upper arm's (forearm_last)
ARM_FRONT_SLEEVE_SIDE = 8.0 # px beside an outfit's sleeve its other pieces over the skin arm come along (sleeve_side)


ARM_FRONT_SKIN_FROM = 0.3  # share of the upper arm down from the shoulder the body's copy starts at
# the screen-left arm's copies, as the right's: drawn under them (joint_rules.ORDER: the left arm, then the right)
ARM_FRONT_L = "~armL"
ARM_FRONTS = {"R": ARM_FRONT, "L": ARM_FRONT_L}
ARM_FRONT_TRACKS = {"R": (ARM_FRONT_TRACK, ARM_FRONT_LINE_TRACK, ARM_FRONT_EDGE_TRACK),  # (copies, outline, edge)
                    "L": ("arm_front_L", "arm_front_line_L", "arm_front_edge_L")}
ARM_REGION = {"R": regions.ARM_R, "L": regions.ARM_L}


def arm_front_side(name):
    """The side ("R" / "L") of the arm a part is a front copy of, by its name; None for any other part."""
    return next((side for side, mark in ARM_FRONTS.items() if mark in name), None)


def below_shoulder(arm, share=ARM_FRONT_SKIN_FROM):
    """The canvas past a line across the arm `share` of the way from the shoulder to the elbow (a pathops polygon):
    the arm but its root at the shoulder."""
    s, e = np.asarray(arm["shoulder"], float), np.asarray(arm["elbow"], float)
    along = (e - s) / np.linalg.norm(e - s)
    across = np.array([-along[1], along[0]])
    start = s + share * (e - s)
    far = 5000.0
    return splitting._polygon([start + far * across, start - far * across,
                               start - far * across + far * along, start + far * across + far * along])


def filled(el, root):
    """A filled path, not a drawn line (splitting cuts only these)."""
    return el.get("fill", root.get("fill", "black")) != "none" and el.get("stroke") in (None, "none")


def region_shape(root, part, region, shape=None):
    """The union of the part's filled pieces of `region` (splitting: data-region, a string; None: all of them) and
    `shape`, a pathops path."""
    shape = shape if shape is not None else pathops.Path()
    for el in root.iter():
        if el.tag.endswith("path") and el.get("d") and region in (None, el.get("data-region")) and filled(el, root):
            piece = splitting._to_pathops(el.get("d"), el.get("fill-rule"), (part["x"], part["y"]))
            shape = pathops.op(shape, piece, pathops.PathOp.UNION)
    return shape


def arm_skin_shape(body, below, region=regions.ARM_R):
    """The body's skin arm the copies show (its pieces of the arm's region past `below`), a pathops path."""
    if body["svg"].find("/regions/") < 0:
        return None
    shape = region_shape(ET.parse(ROOT / body["svg"]).getroot(), body, str(region))
    return pathops.op(shape, below, pathops.PathOp.INTERSECTION)


def clipped_copy(tree, part, clip, arm_pieces, whole_arm, sleeve=None, region=regions.ARM_R):
    """Keep in the part's SVG (tree) its filled pieces within `clip` and, with `arm_pieces`, its pieces of the arm
    (`region`; whole with `whole_arm`, else within `clip` too), all riding the arm (data-region). Returns how
    many are kept. sleeve: (the sleeve's shape, its base paint {attr: value}): another piece's part beside the
    sleeve is painted as the sleeve (a varsity jacket's pink body over the arm's inner edge rode on the cream sleeve
    as a pink scrap); over the sleeve (stripes) it keeps its own paint."""
    kept = 0
    root = tree.getroot()
    for parent in list(root.iter()):
        for el in list(parent):
            if not el.tag.endswith("path"):
                continue
            if el.get("data-cut") == "web":  # the web under the sleeve and the torso (splitting._webs): not a piece
                parent.remove(el)            # of the arm's, and in front of the body it would show
                continue
            arm = el.get("data-region") == str(region)
            if (arm and not arm_pieces) or (not arm and (not filled(el, root) or not whole_arm)):
                parent.remove(el)
                continue
            if not (arm and whole_arm) and el.get("d"):
                shape = splitting._to_pathops(el.get("d"), el.get("fill-rule"), (part["x"], part["y"]))
                cut = pathops.op(shape, clip, pathops.PathOp.INTERSECTION)
                if splitting._empty(cut):
                    parent.remove(el)
                    continue
                if sleeve is not None and not arm:
                    beside = pathops.op(cut, sleeve[0], pathops.PathOp.DIFFERENCE)
                    if not splitting._empty(beside):
                        cut = pathops.op(cut, sleeve[0], pathops.PathOp.INTERSECTION)
                        painted = ET.Element(el.tag, {**{k: v for k, v in el.attrib.items()
                                                         if k not in ("fill", "fill-opacity", "opacity",
                                                                      "data-color", "fill-rule")}, **sleeve[1]})
                        painted.set("d", splitting._d(beside, (part["x"], part["y"])))
                        if beside.fillType == pathops.FillType.EVEN_ODD:
                            painted.set("fill-rule", "evenodd")
                        painted.set("data-region", str(region))
                        parent.insert(list(parent).index(el) + 1, painted)
                        kept += 1
                        if splitting._empty(cut):
                            parent.remove(el)
                            continue
                el.set("d", splitting._d(cut, (part["x"], part["y"])))
                el.set("data-region", str(region))
            kept += 1
    return kept


def sleeve_paint(root, part, region=regions.ARM_R):
    """The paint of the part's biggest piece of the arm (its sleeve's base color), {attr: value}, or None."""
    best, paint = 0.0, None
    for el in root.iter():
        if el.tag.endswith("path") and el.get("d") and el.get("data-region") == str(region) and filled(el, root):
            area = abs(splitting._to_pathops(el.get("d"), el.get("fill-rule"), (part["x"], part["y"])).area)
            if area > best:
                best = area
                paint = {k: el.get(k) for k in ("fill", "fill-opacity", "opacity", "data-color") if el.get(k)}
    return paint


def split_at_elbow(tree, part, arm):
    """The copy (tree: its SVG) cut at the elbow: (upper arm's tree, forearm's tree), each None when empty. The
    forearm's copy is drawn over every upper arm's (ARM_FRONT_FORE): in one layer the upper arm's seam lines,
    drawn after the fills, showed over the forearm folded up in front of it (the arm looked folded backwards), and
    across layers a short sleeve's copy covered the skin forearm. A forearm piece reaches ELBOW_OVERLAP back over
    the upper arm's (no hairline between them; a sleeve a little see-through too, the skin's reached past it:
    setup056); a faint one (a line) is cut exactly."""
    past = below_shoulder(arm, 1.0)
    reach = np.linalg.norm(np.subtract(arm["elbow"], arm["shoulder"]))
    back = below_shoulder(arm, 1.0 - ELBOW_OVERLAP / reach)
    halves = []
    for fore in (False, True):
        half = copy_module.deepcopy(tree)
        kept = 0
        for parent in list(half.getroot().iter()):
            for el in list(parent):
                if not (el.tag.endswith("path") and el.get("d")):
                    continue
                shape = splitting._to_pathops(el.get("d"), el.get("fill-rule"), (part["x"], part["y"]))
                solid = float(el.get("fill-opacity", 1)) * float(el.get("opacity", 1)) > 0.5
                cut = pathops.op(shape, back if solid else past, pathops.PathOp.INTERSECTION) if fore else \
                    pathops.op(shape, past, pathops.PathOp.DIFFERENCE)
                if splitting._empty(cut):
                    parent.remove(el)
                    continue
                el.set("d", splitting._d(cut, (part["x"], part["y"])))
                el.attrib.pop("fill-rule", None)
                kept += 1
        halves.append(half if kept else None)
    return tuple(halves)


def sleeve_side(sleeve, skin_arm):
    """Where an outfit's other pieces come along with its sleeve's copy (pathops): the sleeve itself, and the skin
    arm within ARM_FRONT_SLEEVE_SIDE of it."""
    if splitting._empty(sleeve):
        return sleeve
    side = pathops.Path()
    sleeve.draw(side.getPen())
    side.stroke(2 * ARM_FRONT_SLEEVE_SIDE, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    side.convertConicsToQuads()
    side = pathops.op(side, sleeve, pathops.PathOp.UNION)
    if skin_arm is not None:
        side = pathops.op(side, pathops.op(skin_arm, sleeve, pathops.PathOp.UNION), pathops.PathOp.INTERSECTION)
    return pathops.op(side, sleeve, pathops.PathOp.UNION)


def _band(shape, r):
    """The band within r of a pathops shape's outline."""
    band = pathops.Path()
    shape.draw(band.getPen())
    band.stroke(2 * r, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    band.convertConicsToQuads()
    return band


def _grown(shape, r):
    return pathops.op(shape, _band(shape, r), pathops.PathOp.UNION)


def arm_front_lines(part, root, arm, outs, region=regions.ARM_R):
    """The outline of an arm copy's pieces (root: its SVG, whole), drawn as the outfits draw their own lines (black,
    see-through) and riding the arm like the copy (data-region ARM_R); past the upper arm's middle: above it the
    arm hardly leaves its place, and the copy's cut there is no edge. Cut at the elbow like the copy and written to
    outs = (upper arm's, forearm's), each drawn behind its half of the copy, half of it showing outside: over it,
    the upper arm's outline showed through the forearm folded over it. Of the whole copy's outline, not its
    halves': no line across the elbow. Returns which were written."""
    shape = region_shape(root, part, str(region))
    if splitting._empty(shape):
        return (False, False)
    # of the shape with its notches and steps closed: the cuts along a sweater's sleeve and its cuff's notch drew
    # a wobbly line around the folded forearm, like a bottle
    try:
        shape = pathops.op(_grown(shape, ARM_FRONT_LINE_SMOOTH), _band(_grown(shape, ARM_FRONT_LINE_SMOOTH),
                                                                       ARM_FRONT_LINE_SMOOTH), pathops.PathOp.DIFFERENCE)
        ring = _band(shape, ARM_FRONT_LINE_WIDTH)
        ring = pathops.op(ring, below_shoulder(arm, ARM_FRONT_LINE_FROM), pathops.PathOp.INTERSECTION)
    except pathops.PathOpsError:  # a shape the outline cannot be made of (setup036's left sleeve): the copy without one
        return (False, False)
    past = below_shoulder(arm, 1.0)
    size = " ".join(f'{k}="{root.get(k)}"' for k in ("width", "height", "viewBox") if root.get(k))
    written = []
    for half, out in zip((pathops.PathOp.DIFFERENCE, pathops.PathOp.INTERSECTION), outs):
        piece = pathops.op(ring, past, half)
        written.append(not splitting._empty(piece))
        if written[-1]:
            out.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" {size} fill="none">'
                           f'<path d="{splitting._d(piece, (part["x"], part["y"]))}" fill="black" '
                           f'fill-opacity="{ARM_FRONT_LINE_ALPHA}" data-region="{region}"/></svg>')
    return tuple(written)


SPECIAL_LIMBS = ROOT / "catalog" / "special_limbs.json"
WHOLE_IN = 0.5  # share of a path lying in a limb that takes it whole to the limb (special_limbs)
WHOLE_OTHER = 0.1  # share of it in another limb above which it is cut between them instead (both feet in one path)


def special_limbs(parts, masks, canvas, bones, report):
    """A special item with limbs of its own (catalog/special_limbs.json: spitem003's paws and legs): its drawing
    cut into a body piece and a piece a limb, each limb rigid on a bone of its own (cat_<limb>, from root at the
    joint), drawn right behind the body. The body's side is the one drawn (the armpit's slit, the seam line) and
    it keeps the shoulder above the joint; a paw's root is a ball round its joint (`ball`, the joint the middle of
    the root) so no gap opens as it turns; a leg reaches `overlap` up under the body. Only that item has these
    bones: the motions move them in its motion type's version (motion_types: cat). Returns [(body part, limb
    part)]."""
    import catalog_scene
    config = json.loads(SPECIAL_LIMBS.read_text()) if SPECIAL_LIMBS.exists() else {}
    out = []
    for name, part in list(parts.items()):
        spec = config.get(part.get("item") or "") if part.get("slot") == "spitem" else None
        if not spec or part.get("role") == "tail_rigid" or name in [p for p, _ in out]:
            continue
        s, off = catalog_scene.SCALE, (part["x"], part["y"])
        cut, taken = {}, pathops.Path()
        for limb, lspec in spec["limbs"].items():
            poly = np.asarray(lspec["poly"], float)
            top = poly[:, 1].min()
            reach = poly.copy()
            reach[np.isclose(poly[:, 1], top), 1] -= lspec.get("overlap", 0)
            region = splitting._polygon(reach * s)
            if lspec.get("ball"):  # the limb's root: a ball round its joint, behind the body's shoulder
                cx, cy = np.asarray(lspec["pivot"], float) * s
                r = lspec["ball"] * s
                region = pathops.op(region, splitting._polygon([(cx + r * np.cos(a), cy + r * np.sin(a))
                                                                for a in np.linspace(0, 2 * np.pi, 40, endpoint=False)]),
                                    pathops.PathOp.UNION)
            for other, ospec in spec["limbs"].items():  # a leg reaching up under the body stops at a paw
                if other != limb:
                    region = pathops.op(region, splitting._polygon(np.asarray(ospec["poly"], float) * s),
                                        pathops.PathOp.DIFFERENCE)
            cut[limb] = region
            taken = pathops.op(taken, splitting._polygon(poly * s), pathops.PathOp.UNION)
        path = ROOT / part["svg"]
        pieces = {"body": taken, **cut}
        drawn = {piece: pathops.Path() for piece in pieces}  # what each piece draws (canvas coordinates)

        def whole_in(el):
            """The limb a path lies mostly in (a paw's white tip, a toe's line: whole with it, not cut), or None."""
            shape = splitting._to_pathops(el.get("d"), el.get("fill-rule"), off)
            area = abs(shape.area)
            if not area:
                return None
            share = {limb: abs(pathops.op(shape, region, pathops.PathOp.INTERSECTION).area) / area
                     for limb, region in cut.items()}
            for limb, v in share.items():  # (both feet in one path: cut between them)
                if v > WHOLE_IN and all(o < WHOLE_OTHER for other, o in share.items() if other != limb):
                    return limb
            return None
        for piece, region in pieces.items():
            tree = ET.parse(path)
            kept_any = False
            for parent in list(tree.getroot().iter()):
                for el in list(parent):
                    if not (el.tag.endswith("path") and el.get("d")):
                        continue
                    shape = splitting._to_pathops(el.get("d"), el.get("fill-rule"), off)
                    owner = whole_in(el)
                    if owner is not None:  # whole with its limb
                        if owner != piece:
                            parent.remove(el)
                        else:
                            drawn[piece] = pathops.op(drawn[piece], shape, pathops.PathOp.UNION)
                            kept_any = True
                        continue
                    op = pathops.PathOp.DIFFERENCE if piece == "body" else pathops.PathOp.INTERSECTION
                    shape = pathops.op(shape, region, op)
                    if splitting._empty(shape):
                        parent.remove(el)
                        continue
                    el.set("d", splitting._d(shape, off))
                    el.attrib.pop("fill-rule", None)
                    drawn[piece] = pathops.op(drawn[piece], shape, pathops.PathOp.UNION)
                    kept_any = True
            if not kept_any:
                continue
            svg = path.with_name(f"{path.stem}~{piece}.svg")
            tree.write(svg)
            rel = str(svg.relative_to(ROOT)) if svg.is_relative_to(ROOT) else str(svg)
            if piece == "body":
                part["svg"] = rel
                masks[name] = part_mask(part, canvas)
                continue
            bone = f"cat_{piece}"
            bones.append(Bone(bone, tuple(np.asarray(spec["limbs"][piece]["pivot"], float) * s), "root"))
            limb = {**part, "name": f"{name}~{piece}", "id": f"{part.get('id', name)}~{piece}", "svg": rel,
                    "role": "prop", "bone": bone}
            parts[limb["name"]] = limb
            masks[limb["name"]] = part_mask(limb, canvas)
            report[limb["name"]] = {"role": "prop", "bone": bone}
            out.append((name, limb))
        for tail in [p for p in parts.values() if p.get("role") == "tail_rigid" and p.get("item") == part.get("item")]:
            _behind_limbs(tail, drawn, masks, canvas)
    return out


def _behind_limbs(part, drawn, masks, canvas):
    """A part drawn behind a special item (its tail) without what only its limbs hid: a paw raised or a leg
    swung would leave that bit floating where the limb was."""
    hidden = pathops.Path()
    for piece, shape in drawn.items():
        if piece != "body":
            hidden = pathops.op(hidden, shape, pathops.PathOp.UNION)
    hidden = pathops.op(hidden, drawn["body"], pathops.PathOp.DIFFERENCE)
    if splitting._empty(hidden):
        return
    path = ROOT / part["svg"]
    off = (part["x"], part["y"])
    tree = ET.parse(path)
    for parent in list(tree.getroot().iter()):
        for el in list(parent):
            if not (el.tag.endswith("path") and el.get("d")):
                continue
            shape = pathops.op(splitting._to_pathops(el.get("d"), el.get("fill-rule"), off), hidden,
                               pathops.PathOp.DIFFERENCE)
            if splitting._empty(shape):
                parent.remove(el)
                continue
            el.set("d", splitting._d(shape, off))
            el.attrib.pop("fill-rule", None)
    svg = path.with_name(f"{path.stem}~shown.svg")
    tree.write(svg)
    part["svg"] = str(svg.relative_to(ROOT)) if svg.is_relative_to(ROOT) else str(svg)
    masks[part["name"]] = part_mask(part, canvas)


def held_whole():
    """The items carried in both arms that lie over the body like an outfit (catalog/fixes.json "heldWhole": a box):
    one piece, not cut at the arms, gone while an arm or a leg moves (motions.HELD_ALL)."""
    fixes = ROOT / "catalog" / "fixes.json"
    return set(json.loads(fixes.read_text()).get("heldWhole", {}).get("items", [])) if fixes.exists() else set()


HELD_COVER = 0.5 # share of the screen-right hand (a disk of the arm's radius) a part riding it covers below which
                  # the item is held in the hand, not worn (a glove covers all of it; a barbell, a bat, a hugged doll,
                  # a honey dipper 0-7%)


def held_items(parts, masks, skins, geo, bones):
    """{part: motions.HELD_R / HELD_LR} of every part of the items held in the screen-right hand: they go while
    the hands gesture (motions.with_held; carried to the chin a bat crossed the face, a doll held in both arms tore
    apart). Held in both hands (a part riding each forearm: a barbell, a honey pot and its dipper): HELD_LR, gone
    while either arm moves. Worn (a glove) or held in the other hand only: not held."""
    from motions import HELD_LR, HELD_R
    parent = {b.name: b.parent for b in bones}

    def side_of(bone):
        while bone:
            if bone in ("forearm_R", "forearm_L"):
                return bone[-1]
            bone = parent.get(bone)
        return None
    arm = geo["arms"]["R"]
    H, W = next(iter(masks.values())).shape
    yy, xx = np.mgrid[:H, :W]
    hand = np.hypot(xx - arm["hand"][0], yy - arm["hand"][1]) < arm["radius"]
    items = {}
    for name, part in parts.items():
        if name in skins or not part.get("item") or part.get("slot") in (None, "base"):
            continue
        side = side_of(part.get("bone"))
        if side:
            items.setdefault((part.get("slot"), part["item"]), {}).setdefault(side, []).append(name)
    out = {}
    for (slot, item), sides in items.items():
        held = [n for n in sides.get("R", []) if (masks[n] & hand).sum() < HELD_COVER * hand.sum()]
        if not held:
            continue
        track = HELD_LR if "L" in sides else HELD_R
        out.update({n: track for n, p in parts.items() if p.get("slot") == slot and p.get("item") == item})
    return out


WORN_REACH = 2.0  # arm radii from the forearm within which a thing is on it (left_held_items)
WORN_ON = 0.5     # share of a thing lying there that makes it worn, not held


def left_held_items(parts, masks, skins, geo, bones, held):
    """The parts of the items held in the screen-left hand alone (a wand, a balloon's string: riding the left forearm,
    covering little of the hand, HELD_COVER): they go while the left arm gestures (motions.HELD_L, as the right
    hand's do: held_items), and have no copy in front of the body: copied whole like a glove, a balloon came over
    the body and the face the moment the left arm's copies showed."""
    parent = {b.name: b.parent for b in bones}

    def on_left(bone):
        while bone:
            if bone == "forearm_L":
                return True
            bone = parent.get(bone)
        return False
    arm = geo["arms"]["L"]
    H, W = next(iter(masks.values())).shape
    yy, xx = np.mgrid[:H, :W]
    hand = np.hypot(xx - arm["hand"][0], yy - arm["hand"][1]) < arm["radius"]
    # on the forearm: within WORN_REACH arm radii of it. A thing worn lies there (a glove); a big thing held over the
    # hand (a slime, a bouquet) covers the hand too but reaches far past it
    e, h = np.asarray(arm["elbow"], float), np.asarray(arm["hand"], float)
    t = np.clip(((xx - e[0]) * (h - e)[0] + (yy - e[1]) * (h - e)[1]) / ((h - e) @ (h - e)), 0, 1)
    forearm = np.hypot(xx - (e[0] + t * (h - e)[0]), yy - (e[1] + t * (h - e)[1])) < WORN_REACH * arm["radius"]
    items = set()
    for name, part in parts.items():
        if name in skins or name in held or not part.get("item") or part.get("slot") in (None, "base"):
            continue
        if on_left(part.get("bone")) and ((masks[name] & hand).sum() < HELD_COVER * hand.sum() or
                                          (masks[name] & forearm).sum() < WORN_ON * masks[name].sum()):
            items.add((part.get("slot"), part["item"]))
    return {n for n, p in parts.items() if (p.get("slot"), p.get("item")) in items}


def arm_front_copies(parts, skins, ordered, report, geo, bones, held=(), side="R"):
    """The arms are drawn behind the body: a hand brought in front of it (to the chin, motions.think) went behind
    it. Each part cut into regions (the body, the outfits) gets a copy of its screen-right arm pieces
    (splitting: data-region ARM_R), skinned as it is; each part riding the screen-right forearm whole (a glove,
    what the hand holds, their ornaments: on prop_R and the bones under it) a copy of itself (a glove was left
    behind the arm's copies). They are hidden but for the motions that show them (opacity track
    ARM_FRONT_TRACK), in front of the face and the hair, behind the head's items (hats, glasses), and keep the
    parts' order among them. Where the arm is not over the body the copy lies exactly on the arm. Each copy has an
    outline behind it (ARM_FRONT_LINE, its own track: over a top of its color the arm showed no shape), an outfit's
    edge over the skin arm away from its sleeve a copy of its own (ARM_FRONT_EDGE, its own track).
    side: the arm ("R" the screen-right one, "L" the left: the same copies of its own pieces, ARM_FRONTS, shown by
    its own tracks, ARM_FRONT_TRACKS). Returns (the pieces kept at rest, the forearms' copies, the upper arms'), not
    yet in `ordered` (arms_front_copies)."""
    parent = {b.name: b.parent for b in bones}
    ARM_FRONT, region = ARM_FRONTS[side], ARM_REGION[side]  # noqa: N806 (this arm's mark, as the module's for "R")
    sources = [p["name"] for p in ordered if p["name"] in parts and not parts[p["name"]].get("armFront")]

    def on_forearm(bone):
        while bone:
            if bone == f"forearm_{side}":
                return True
            bone = parent.get(bone)
        return False

    arm = geo["arms"][side]
    below = below_shoulder(arm)
    skin_arm = arm_skin_shape(parts[BODY_PART], below, region) if BODY_PART in parts else None
    uppers, fores, covers = [], [], []  # the forearms' copies over all the upper arms', the covers over them all
    body_band = parts[BODY_PART].get("band") if BODY_PART in parts else None
    cover_arm = _grown(skin_arm, ARM_FRONT_SLEEVE_SIDE) if skin_arm is not None else None
    for name in sources:
        part = parts[name]
        if name in held:  # (gone while the hand gestures: held_items)
            continue
        if name not in skins and on_forearm(part.get("bone")):  # rigid on the hand: the whole of it
            suffix = ARM_FRONT + ARM_FRONT_FORE
            copy = {**part, "name": name + suffix, "id": str(part.get("id", name)) + suffix, "hidden": True,
                    "armFront": True, "armHeld": True}  # (over the rest-only pieces: catalog_rig.arm_front_band)
            parts[copy["name"]] = copy
            report[copy["name"]] = {**report.get(name, {}), "role": "arm_front"}
            fores.append(copy)
            continue
        if name not in skins and cover_arm is not None and body_band is not None \
                and body_band < (part.get("band") or 0) < ARM_FRONT_COVER_UNDER:
            # a part over the arm at rest, not riding it (a bag's strap across the body): the copies went over it the
            # moment they showed. Its piece over the arm stays in place over them while the arm is at rest
            tree = ET.parse(ROOT / part["svg"])
            if clipped_copy(tree, part, cover_arm, arm_pieces=False, whole_arm=True, region=region):
                suffix = ARM_FRONT + ARM_FRONT_COVER
                generated_shapes.GEN_DIR.mkdir(parents=True, exist_ok=True)  # (never next to the item's own art)
                out = Path(generated_shapes.GEN_DIR) / (name.replace("/", "_") + suffix + ".svg")
                tree.write(out)
                copy = {**part, "name": name + suffix, "id": str(part.get("id", name)) + suffix,
                        "svg": str(out.relative_to(ROOT)) if out.is_relative_to(ROOT) else str(out), "hidden": True,
                        "armFront": True}
                parts[copy["name"]] = copy
                report[copy["name"]] = {**report.get(name, {}), "role": "arm_front"}
                covers.append(copy)
            continue
        if name not in skins or part["svg"].find("/regions/") < 0:
            continue
        path = ROOT / part["svg"]

        def add(suffix, svg):
            copy = {**part, "name": name + suffix, "id": str(part.get("id", name)) + suffix,
                    "svg": str(svg.relative_to(ROOT)) if svg.is_relative_to(ROOT) else str(svg), "hidden": True,
                    "armFront": True}
            parts[copy["name"]] = copy
            skins[copy["name"]] = skins[name]
            report[copy["name"]] = {**report.get(name, {}), "role": "arm_front"}
            (fores if ARM_FRONT_FORE in suffix else uppers).append(copy)

        # the body's skin but the arm's root at the shoulder, which stays behind the outfit's armhole: a whole skin
        # arm showed past narrower sleeves at the shoulder, and from the elbow down only a sleeveless outfit hid the
        # upper arm behind it. An outfit's other pieces over the skin arm come along with the arm: a sweater's body
        # covering the arm's inner edge (its own seam further out) left a strip of skin showing on the copies
        # and over its own arm pieces (a striped top's stripes at the shoulder stay with the body's piece); but
        # only beside its sleeve: a sleeveless top's edge over the arm rode on the arm, a sliver of it on the skin.
        # That edge has a copy of its own, shown only while the arm has hardly left its place (ARM_FRONT_EDGE_TRACK)
        if name == BODY_PART:
            cuts = [(ARM_FRONT, below, True, None)]
        else:
            source = ET.parse(path).getroot()
            sleeve = region_shape(source, part, str(region))
            near = sleeve_side(sleeve, skin_arm)
            paint = sleeve_paint(source, part, region)
            # at rest the pieces beside the sleeve as drawn, over the copies; moving, painted as the sleeve
            cuts = [(ARM_FRONT + ARM_FRONT_EDGE, pathops.op(skin_arm, sleeve, pathops.PathOp.DIFFERENCE), False,
                     None)] if skin_arm is not None else []
            cuts.append((ARM_FRONT, near, True, (sleeve, paint) if paint else None))
        for suffix, clip, arm_pieces, *painted in cuts:
            tree = ET.parse(path)
            if not clipped_copy(tree, part, clip, arm_pieces, whole_arm=name != BODY_PART,
                                sleeve=painted[0] if painted else None, region=region):
                continue
            if suffix != ARM_FRONT:
                out = path.with_name(path.stem + suffix + ".svg")
                tree.write(out)
                add(suffix, out)
                continue
            halves = split_at_elbow(tree, part, arm)
            halves_suffix = (ARM_FRONT, ARM_FRONT + ARM_FRONT_FORE)
            line_outs = [path.with_name(path.stem + s + ARM_FRONT_LINE + ".svg") for s in halves_suffix]
            lines = arm_front_lines(part, tree.getroot(), arm, line_outs, region)
            for half, s, line, line_out in zip(halves, halves_suffix, lines, line_outs):
                if half is not None:
                    out = path.with_name(path.stem + s + ".svg")
                    half.write(out)
                    add(s, out)
                if line:  # behind its copy
                    add(s + ARM_FRONT_LINE, line_out)
    return covers, fores, uppers


def arms_front_copies(parts, skins, ordered, report, geo, bones, held=(), left_held=()):
    """Both arms' copies (arm_front_copies), put into `ordered` in front of the head's parts: in their parts' order
    (front to back), the pieces kept at rest in front, then the forearms', then the upper arms' (a forearm over every
    upper arm, the other arm's too), in each the screen-right arm's in front of the left's (joint_rules.ORDER).
    Returns the copies' names."""
    made = {side: arm_front_copies(parts, skins, ordered, report, geo, bones,
                                   set(held) | set(left_held) if side == "L" else held, side) for side in ("R", "L")}
    heads = [i for i, p in enumerate(ordered) if p.get("role") in ("head", "eyes", "mouth")]
    at = heads[0] if heads else 0
    copies = [c for tier in range(3) for side in ("R", "L") for c in made[side][tier]]
    for k, copy in enumerate(copies):
        ordered.insert(at + k, copy)
    return [c["name"] for c in copies]


EAR_R = "earR"  # the screen-right ear, taken out of the face outline it is drawn into (split_face_ear)


def _turned(point, center, degrees):
    """`point` turned about `center` by `degrees` (clockwise on the page, as the bones turn)."""
    a = np.radians(degrees)
    rot = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    return (np.asarray(point, float) - np.asarray(center, float)) @ rot.T + np.asarray(center, float)


def split_face_ear(parts):
    """The base face draws its screen-right ear into its outline (the left one is a part of its own, behind
    it). Taken out as its own part, a circle in the face's color right behind the face, and the face left as the
    oval, the two drawn together look as the outline does; the ear then slides behind the face with the ears'
    bone as the head turns and bows, as the left one does (morphing the outline's ear kinked its joins)."""
    face = parts.get("face")
    if not face or EAR_R in parts:
        return
    paths = load_svg_paths(ROOT / face["svg"])
    split = split_ear(paths)
    if not split:
        return
    oval, (cx, cy, r) = split
    attrs = " ".join(f'{k}="{v}"' for k, v in paths[0]["attrs"].items())
    w, h = face["width"], face["height"]
    head = f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg">'
    generated_shapes.GEN_DIR.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, d in (("face", points_d(oval[0])), (EAR_R, generated_shapes._circle_d(cx, cy, r))):
        path = generated_shapes.GEN_DIR / f"{name}_split.svg"
        path.write_text(f'{head}<path d="{d}" {attrs}/></svg>')
        out[name] = str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
    parts["face"] = {**face, "svg": out["face"]}
    parts[EAR_R] = {**face, "id": EAR_R, "name": EAR_R, "svg": out[EAR_R]}


def build_rig(scene_path, overrides_path=ROOT / "rig_overrides.json"):
    scene = json.loads(Path(scene_path).read_text())
    # the shapes made for this rig (lids, arcs, tears, ...) next to its scene: one shared folder
    # would let the next rig (another face) overwrite files this one still reads when exporting
    generated_shapes.GEN_DIR = Path(scene_path).resolve().parent / "generated"
    canvas = scene["canvas"]
    overrides = json.loads(overrides_path.read_text()) if overrides_path.exists() else {}
    parts = {p["name"]: dict(p) for p in scene["parts"]}
    # a mouth drawn as a plain line (인상 3: a stroke, no fill) is drawn as a filled bar where it
    # paints, so it has an outline the mouth shapes can open and a fill the motions can tint
    line_mouth = False
    if MOUTH_PART in parts:
        drawn_mouth = load_svg_paths(ROOT / parts[MOUTH_PART]["svg"])
        line_mouth = bool(drawn_mouth) and all(p["fill"] is None and p["stroke"] for p in drawn_mouth)
        if line_mouth:
            parts[MOUTH_PART]["svg"] = mouth_line_part(drawn_mouth, parts[MOUTH_PART])["svg"]
    split_face_ear(parts)
    masks = {n: part_mask(p, canvas) for n, p in parts.items()}
    for n, m in masks.items():
        if not m.any():  # drawn faint all over (e.g. freckles at 30% opacity): whatever it draws
            masks[n] = part_mask(parts[n], canvas, threshold=FAINT_THRESHOLD)

    body_mask = masks[BODY_PART]
    face_mask = masks["face"]
    geo = analyze_body(body_mask, leg_divider(load_svg_paths(ROOT / parts[BODY_PART]["svg"]), parts[BODY_PART]))
    face_bottom = bbox(face_mask)[3]

    bones = [
        Bone("root", (geo["torso_x"], float(geo["bottom_y"]))),
        Bone("head", (geo["torso_x"], float(face_bottom)), "root"),
    ]
    fb = bbox(face_mask)
    bones.append(Bone(FEATURES_BONE, ((fb[0] + fb[2]) / 2, (fb[1] + fb[3]) / 2), "head"))
    for part, bone in TURN_BONES.items():
        if part in parts and bone not in {b.name for b in bones}:
            pb = bbox(np.logical_or.reduce([masks[p] for p, b in TURN_BONES.items() if b == bone and p in parts]))
            bones.append(Bone(bone, ((pb[0] + pb[2]) / 2, (pb[1] + pb[3]) / 2),
                              FEATURES_BONE if bone == "nose" else "head"))
    for side, arm in geo["arms"].items():
        bones.append(Bone(f"upperarm_{side}", tuple(arm["shoulder"]), "root"))
        bones.append(Bone(f"forearm_{side}", tuple(arm["elbow"]), f"upperarm_{side}"))
    for side, leg in geo["legs"].items():
        bones.append(Bone(f"thigh_{side}", tuple(leg["hip"]), "root"))
        bones.append(Bone(f"shin_{side}", tuple(leg["knee"]), f"thigh_{side}"))
    if any(n in parts for n in EYE_PARTS):
        eye_box = bbox(np.logical_or.reduce([masks[n] for n in EYE_PARTS if n in parts]))
        bones.append(Bone("eyes", ((eye_box[0] + eye_box[2]) / 2, (eye_box[1] + eye_box[3]) / 2), FEATURES_BONE))
    if "eye_pupil" in parts:
        # own bone so pupils can shrink (fear) or dart (nervousness) inside the eyes
        pb = bbox(masks["eye_pupil"])
        bones.append(Bone("pupils", ((pb[0] + pb[2]) / 2, (pb[1] + pb[3]) / 2), "eyes"))
    if "headitem" in parts:
        hb = bbox(masks["headitem"])
        bones.append(Bone("headitem", ((hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2), "head"))
    if MOUTH_PART in parts:
        # pivot on the top edge: scaling y opens the mouth downward, under the upper teeth
        mb = bbox(masks[MOUTH_PART])
        bones.append(Bone("mouth", ((mb[0] + mb[2] + 1) / 2, float(mb[1])), FEATURES_BONE))
    if CHEEK_PART in parts:
        cb = bbox(masks[CHEEK_PART])
        bones.append(Bone("cheeks", ((cb[0] + cb[2]) / 2, (cb[1] + cb[3]) / 2), FEATURES_BONE))

    skins, report = {}, {}
    attach_mask = body_mask.copy()
    for name, part in parts.items():
        ov = overrides.get(name, {})
        if name == BODY_PART:
            role, bone = "body", "root"
        elif name == "teeth" and MOUTH_PART in parts:
            # the drawn upper teeth go where the mouth goes (a turned head shifts it sideways): on the head they
            # stayed behind, off the mouth. Their bone only moves the mouth, never scales it
            role, bone = "head", "mouth"
        elif name in HEAD_PARTS:
            role, bone = "head", TURN_BONES.get(name, "head")
        elif name == BROWS_PART:
            role, bone = "head", FEATURES_BONE
        elif name in EYE_PARTS:
            role, bone = "eyes", "pupils" if name == "eye_pupil" else "eyes"
        elif name == "headitem":
            role, bone = "headitem", "headitem"
        elif name == MOUTH_PART:
            role, bone = "mouth", "mouth"
        elif name == CHEEK_PART:
            role, bone = "cheeks", "cheeks"
        else:
            # catalog scenes name the role by layerKey (catalog_scene.LAYER_ROLES); else guess from geometry
            # (a box carried in both arms lies over the body like an outfit: one piece on root, held_whole)
            whole = part.get("item") in held_whole()
            role = ov.get("role") or part.get("role") or ("prop" if whole else None) \
                or classify(part, masks, face_bottom, body_mask, parts[BODY_PART]["z"])
            bone = part.get("bone") or {"head": "head", "head_accessory": "head", "outfit": "root",
                                        "appendage": "root", "prop": "root" if whole else None}[role]
            if bone == "head" and part.get("layerKey") in FEATURE_LAYERS:
                bone = FEATURES_BONE
        part["role"], part["bone"] = role, ov.get("bone", bone)
        if role == "outfit":
            attach_mask |= masks[name]
        if part.get("slot") == "spitem" and role != "tail_rigid":
            attach_mask |= masks[name]  # a special item's body: where its tail is attached

    # the body and the outfits: each piece with its own limb (the same formulas: they bend alike)
    region_skin, labels = region_skins(parts, masks, body_mask, geo, Path(scene_path).resolve().parent)
    skins.update(region_skin)

    # a back item with parts moving on their own (accessories.py) is one piece around them: the rest
    # of it stays still on root, neither bending like a tail nor riding the head where it reaches up
    # (a flask whose water sloshes, its cork high on the back)
    moving = {(p.get("slot"), p.get("item")) for p in parts.values() if p["role"] == "accessory"}
    for name, part in parts.items():
        if part.get("slot") == "bditem" and (part["slot"], part.get("item")) in moving \
                and part["role"] in ("appendage", "head_accessory"):
            part["role"], part["bone"] = "prop", "root"

    # an item held in the hand is one piece: when any of its parts is a hand prop, its parts drawn
    # behind the body (a stick's back half) are props too, not a bending tail. A part lying over the
    # body (an outfit) stays skinned to it: that skin is what draws it
    held = {}  # (slot, item) -> names of its hand props
    for name, part in parts.items():
        if part["role"] == "prop" and part["bone"] is None and part.get("item"):
            held.setdefault((part.get("slot"), part["item"]), []).append(name)
    for name, part in parts.items():
        if (part.get("slot"), part.get("item")) in held and part["role"] == "appendage":
            part["role"], part["bone"] = "prop", None

    # a back item drawn behind the body bends like a tail only when it is one (its "tailsway" setting,
    # accessories.py): anything else on the back is a hard thing, one piece still on root. A popsicle, a fan, a
    # sword and a rainbow bent with the motions' tail tracks, wobbling (and moved with no 모션 badge)
    swaying = {item for item, spec in accessories.load().items() if "tailsway" in spec}
    for name, part in parts.items():
        if part.get("slot") == "bditem" and part["role"] == "appendage" and part.get("item") not in swaying:
            part["role"], part["bone"] = "prop", "root"

    props_per_hand = {}

    def hand_bone(mask, side=None):
        """A new bone on the hand nearest the shape, or on `side` (a prop held in it)."""
        ys, xs = np.nonzero(mask)
        pix = np.c_[xs, ys]
        side = side or min(geo["arms"], key=lambda s: np.min(np.linalg.norm(pix - geo["arms"][s]["hand"], axis=1)))
        n = props_per_hand[side] = props_per_hand.get(side, 0) + 1  # prop_L, prop_R, then prop2_L ...
        bone_name = f"prop_{side}" if n == 1 else f"prop{n}_{side}"
        bones.append(Bone(bone_name, tuple(geo["arms"][side]["hand"]), f"forearm_{side}"))
        return bone_name

    def nearest_hand(mask):
        ys, xs = np.nonzero(mask)
        pix = np.c_[xs, ys]
        return min(geo["arms"], key=lambda s: np.min(np.linalg.norm(pix - geo["arms"][s]["hand"], axis=1)))

    # the hand each held item is in, when all its props are in one (gloves: one per hand, None)
    held_side = {}
    for key, names in held.items():
        sides = {nearest_hand(masks[n]) for n in names}
        held_side[key] = sides.pop() if len(sides) == 1 else None
    item_bones = {}  # (slot, item, side) -> the prop bone the item's parts in that hand share

    def item_hand_bone(part, mask):
        key = (part.get("slot"), part.get("item"))
        if key not in held:
            return hand_bone(mask)
        side = held_side[key] or nearest_hand(mask)
        if (*key, side) not in item_bones:
            item_bones[(*key, side)] = hand_bone(mask, side)
        return item_bones[(*key, side)]

    for name, part in parts.items():
        if part["role"] == "accessory":
            continue  # below, once the bones they may hang on (props) are made
        if part["role"] == "tail_rigid":  # a special item's tail: turns where it leaves the body
            if "tail0" not in {b.name for b in bones}:
                bones.append(Bone("tail0", tuple(appendage_joints(part, masks[name], attach_mask)[0]), "root"))
            report[name] = {"role": part["role"], "bone": part["bone"]}
            continue
        if part["role"] == "appendage":
            j0, j1, j2 = appendage_joints(part, masks[name], attach_mask)
            prefix = "tail" if not any(b.name == "tail0" for b in bones) else f"tail_{part['id']}_"
            bones += [Bone(f"{prefix}0", tuple(j0), "root"), Bone(f"{prefix}1", tuple(j1), f"{prefix}0")]
            skins[name] = Skin(chain_weights("root", [f"{prefix}0", f"{prefix}1"], [j0, j1, j2]), base="root")
        elif part["role"] == "prop" and part["bone"] is None:
            part["bone"] = item_hand_bone(part, masks[name])
        report[name] = {"role": part["role"], "bone": part["bone"]}

    # accessory parts (accessories.py): one bone per kind, turning at the pivot its parts' shape
    # gives, hanging on the bone of the item's other rigid parts (not a bending appendage); with
    # none, where the parts would ride on their own: a hand when they are a prop, else the slot's
    # usual bone (or a hand the settings name). Shapes drawn around a kind hang on it (made first).
    # The shape counts its faint parts too: a pale halo is part of what turns.
    acc_parts = {}
    for name, part in parts.items():
        if part["role"] == "accessory":
            acc_parts.setdefault((part.get("slot"), part.get("item"), part["accessory"]), []).append(name)
    for (slot, item, kind), names in sorted(acc_parts.items(), key=lambda kv: "accessoryParent" in parts[kv[1][0]]):
        bone = f"acc_{kind}"
        if bone not in {b.name for b in bones}:
            mask = np.logical_or.reduce([part_mask(parts[n], canvas, threshold=FAINT_THRESHOLD) for n in names])
            hand = parts[names[0]].get("accessoryHand")
            own = parts[names[0]].get("accessoryParent")
            own = own and f"acc_{own}"
            own = own or (hand and hand_bone(mask, hand)) or next(
                (p["bone"] for p in parts.values() if p.get("item") == item and p.get("slot") == slot
                 and p["role"] not in ("accessory", "appendage") and p["bone"]), None)
            z = max(parts[n]["z"] for n in names)  # in front of the body when any of it is
            # a back item is never held: its accessories stay on its slot's bone (a bow with a knot drawn
            # in front of the body is not a prop)
            if not own and slot != "bditem" and classify({"name": bone, "z": z}, {bone: mask}, face_bottom,
                                                         body_mask, parts[BODY_PART]["z"]) == "prop":
                own = hand_bone(mask)
            parent = own or accessories.SLOT_PARENT.get(slot, "root")
            if parent not in {b.name for b in bones}:  # a headitem that all moves: its bone from all of it
                whole = np.logical_or.reduce([part_mask(parts[n], canvas, threshold=FAINT_THRESHOLD)
                                              for (s, i, _), ns in acc_parts.items() if (s, i) == (slot, item)
                                              for n in ns])
                hb = bbox(whole)
                bones.append(Bone(parent, ((hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2), "head"))
            parent_pivot = np.asarray(next(b.pivot for b in bones if b.name == parent), float)
            if accessories.pivot_rule(kind) == "parent":
                pivot = parent_pivot
            elif accessories.pivot_rule(kind) == "near_parent":
                ys, xs = np.nonzero(mask)
                pix = np.c_[xs, ys].astype(float)
                pivot = pix[np.argmin(np.linalg.norm(pix - parent_pivot, axis=1))]
            elif accessories.pivot_rule(kind) == "near_item" and (rest := [
                    part_mask(p, canvas) for p in parts.values()
                    if p.get("slot") == slot and p.get("item") == item and p["role"] != "accessory"]):
                # where the shape meets the rest of its item: the middle of its pixels nearest it
                dist = ndimage.distance_transform_edt(~np.logical_or.reduce(rest))
                ys, xs = np.nonzero(mask)
                near = dist[ys, xs] <= dist[ys, xs].min() + 0.5
                pivot = (float(xs[near].mean()), float(ys[near].mean()))
            else:
                pivot = accessories.pivot(kind, mask)
            bones.append(Bone(bone, tuple(pivot), parent))
        for n in names:
            report[n] = {"role": "accessory", "bone": bone}

    limb_parts = special_limbs(parts, masks, canvas, bones, report)
    ordered = [dict(parts[p["name"]]) for p in scene["parts"]]  # keep front-to-back order
    if EAR_R in parts and not any(p["name"] == EAR_R for p in ordered):  # right behind the face (split_face_ear)
        ordered.insert(next(i for i, p in enumerate(ordered) if p["name"] == "face") + 1, dict(parts[EAR_R]))
    for base, limb in reversed(limb_parts):  # a special item's limbs: right behind its body (special_limbs)
        at = next(i for i, p in enumerate(ordered) if p["name"] == base)
        ordered.insert(at + 1, dict(limb))
    morph_targets, fixed_opacity = {}, set()
    held = held_items(parts, masks, skins, geo, bones)
    from motions import HELD_ALL
    held.update({n: HELD_ALL for n, p in parts.items() if p.get("item") in held_whole()})  # gone as any limb moves
    left_held = left_held_items(parts, masks, skins, geo, bones, held)
    arm_front = arms_front_copies(parts, skins, ordered, report, geo, bones, held, left_held)
    for p in ordered:  # (drawn over the left arm's copies, as over the arm at rest: catalog_rig.item_rig)
        if p["name"] in left_held:
            p["heldLeft"] = True
    from motions import HELD_L
    held = {**held, **{n: HELD_L for n in left_held}}  # gone while the left arm gestures (motions.with_held)
    drawn_eyes = "eye" in parts  # eye whites drawn; else pupils only (인상 3)
    if drawn_eyes or "eye_pupil" in parts:
        pupil = parts.get("eye_pupil")
        # a face drawn with pupils only: the effects are made around an eye that is not drawn
        eye = parts["eye"] if drawn_eyes else pupil_eye_part(pupil)
        index_of = lambda name: next(i for i, p in enumerate(ordered) if p["name"] == name)
        # arcs and lids: in front of the pupils, behind the glasses so the lenses tint them
        behind_lens = "eye_pupil" if pupil else "eye"
        arcs = eye_arcs_part(eye, pupil)
        # eyelids in the eyelid color: the nose / ear color (faceexpression001: eyelid == earL_nose).
        # A face with lids drawn over its eyes (faceexpression002): the generated lids take their
        # place, starting where they are and always shown, so they can blink, lift and slant
        # A face drawn with pupils only (인상 3): lids in the skin color over the dots themselves cut
        # them for the heavy and slanted looks; a blink squashes the dots instead (eye_pupil below)
        drawn = parts.get(DRAWN_LID_PART)
        if not drawn_eyes:
            lids, morph_targets["lids"] = lids_part(pupil, parts["face"], pupil, shapes=PUPIL_LID_SHAPES,
                                                    recolor="face", grow=PUPIL_LID_GROW)
            lids["bone"] = "pupils"  # the cut goes where the dots look
        else:
            lids, morph_targets["lids"] = lids_part(
                eye, parts.get("nose") or parts.get("earL"), pupil,
                **({"rest": art_lid_rest(eye, drawn), "arch": art_lid_arch(eye, drawn), "shapes": DRAWN_LID_SHAPES}
                   if drawn else {}))
        if drawn:
            lids["hidden"] = False
            fixed_opacity.add("lids")
            ordered = [p for p in ordered if p["name"] != DRAWN_LID_PART]
            report.pop(DRAWN_LID_PART, None)
        # the lower lids of a smiling eye (the cheek pushing up): behind the upper lids, over the pupils;
        # on a face of dots they cut the dots from below and look where the dots look
        lower, morph_targets["lower_lids"] = (lower_lids_part(eye, parts["face"]) if drawn_eyes else
                                              lower_lids_part(pupil, parts["face"], grow=PUPIL_LID_GROW))
        if not drawn_eyes:
            lower["bone"] = "pupils"
        generated = [arcs, lids, lower]
        ordered.insert(index_of(behind_lens), arcs)
        ordered.insert(index_of(behind_lens), lids)
        ordered.insert(index_of(behind_lens), lower)
        if not drawn_eyes:  # the angry and crying eyes 인상 3 is drawn with: over the lids
            shine, morph_targets["pupil_shine"] = pupil_shine_part(pupil)
            for g in (pupil_glare_part(pupil), shine):
                ordered.insert(index_of("lids"), g)
                generated.append(g)
        # dark circles: right behind the eye whites, in front of the face (on a face with pupils only,
        # hugging the dots, a little wider: the shade under them is what shows)
        circles = dark_circles_part(eye, parts["face"]) if drawn_eyes else \
            dark_circles_part(pupil, parts["face"], thickness=PUPIL_DARK_CIRCLE)
        ordered.insert(index_of("eye" if drawn_eyes else "eye_pupil") + 1, circles)
        generated.append(circles)
        # teardrops: in front of the frontmost part covering the eyes (the glasses)
        # so they are not tinted, and in front of the body they fall past
        covering = [p["name"] for p in ordered
                    if p["name"] in masks and p["name"] not in EYE_PARTS and (masks[p["name"]] & masks["eye" if drawn_eyes else "eye_pupil"]).any()]
        if drawn_eyes:
            drops = [tear_drop_part(pid, eye, canvas, index, dx) for pid, index, dx in TEAR_DROPS]
            for part in drops:
                ordered.insert(index_of(covering[0]) if covering else 0, part)
        else:  # 인상 3 cries with drops hanging from its dots, as drawn (faceexpression003-04): behind the dots
            drops = [p for pid in PUPIL_TEARS for p in pupil_tear_parts(pid, pupil)]
            for part in drops:  # the neck behind its drop
                ordered.insert(index_of("eye_pupil") + 1, part)
                bones.append(Bone(part["bone"], tuple(part["pivot"]), "pupils"))  # they go where the dots look
        sweat = sweat_part(eye)
        ordered.insert(0, sweat)  # frontmost
        generated += drops + [sweat]
        # comic marks around the head and on the face (frontmost unless noted)
        r = float(np.mean([rad for _, rad in eye_circles(eye)]))
        # catalog scenes pin the head box (catalog_rig), so marks sit alike whatever hat an item scene has
        head_box = scene.get("headBox") or bbox(np.logical_or.reduce(
            [masks[n] for n, p in parts.items() if p["bone"] == "head"]))
        corner = (float(head_box[2]), float(head_box[1]))
        geo["head_box"] = [float(v) for v in head_box]
        orbit = ((head_box[0] + head_box[2]) / 2, head_box[1] + 0.6 * r)  # dizzy stars circle the head top
        # marks over the screen-right eye, up and out on its diagonal (not off the head's corner, far from the face
        # under a tall hairdo or hat): the corner the marks are drawn from, moved so a mark's middle (about 1.3 and
        # 0.3 eye radii past it) lands there
        (ex, ey), _ = eye_circles(eye)[-1]
        spot = np.array([ex + eye["x"], ey + eye["y"]]) + r * np.array(MARK_EYE_SPOT)
        eye_corner = (float(spot[0] - 1.3 * r), float(spot[1] - 0.3 * r))
        # where a motion's own drawn graphics attach (motion_graphics.ANCHORS), kept so the bake and the preview use
        # the same points: the marks' spot, the forehead (up from between the eyes), the head top (the dizzy stars'
        # orbit) and the cheeks where the flush goes (L: screen left). First guesses, to be seen in the studio
        (lx, ly), _ = eye_circles(eye)[0]
        cheek_l, cheek_r = [(eye["x"] + x, eye["y"] + y) for x, y, _ in
                            (generated_shapes.cheek_centers(eye)[i] for i in (0, -1))]
        geo["marks"] = {"r": r, "spot": [float(v) for v in spot],
                        "forehead": [float(eye["x"] + (lx + ex) / 2),
                                     float(eye["y"] + (ly + ey) / 2 - FOREHEAD_UP * r)],
                        "top": [float(v) for v in orbit],
                        "cheek_L": [float(v) for v in cheek_l], "cheek_R": [float(v) for v in cheek_r]}
        marks = [exclaim_part(canvas, eye["z"], eye_corner, r), zzz_part(canvas, eye["z"], eye_corner, r),
                 zigzag_part(canvas, eye["z"], corner, r), tension_part(canvas, eye["z"], eye_corner, r),
                 wink_star_part(eye, canvas),
                 anger_part(canvas, eye["z"], eye_corner, r), question_part(canvas, eye["z"], eye_corner, r),
                 sorry_drop_part(canvas, eye["z"], spot, r), *thought_parts(canvas, eye["z"], spot, r),
                 *bulb_parts(canvas, eye["z"], spot, r), *twinkle_parts(canvas, eye["z"], spot, r),
                 sparkle_part(canvas, eye["z"], eye_corner, r), swirl_part(canvas, eye["z"], eye_corner, r),
                 orbit_star_part("star_a", canvas, eye["z"], orbit, r),
                 orbit_star_part("star_b", canvas, eye["z"], orbit, r),
                 drops_part("sweat_drops", eye, [(1, 2.05, -0.2, 0.55), (1, 2.6, 0.45, 0.4)]),
                 drops_part("cold_sweat", eye, [(0, -1.75, 0.9, 0.5), (0, -1.45, 1.8, 0.38), (1, 1.95, 0.7, 0.45)])]
        # the heart of thanks: over the screen-right hand where the thanks motion lays it on the chest (the arm's
        # bones turned by its angles), frontmost; on root, so the head's bow leaves it where the hand is
        arm = geo["arms"]["R"]
        up, fold = motion_defs.THANKS_ARM
        hand = _turned(_turned(arm["hand"], arm["elbow"], fold), arm["shoulder"], up)
        elbow = _turned(arm["elbow"], arm["shoulder"], up)
        heart = thanks_heart_part(canvas, eye["z"], hand, (hand - elbow) / np.linalg.norm(hand - elbow), arm["radius"])
        marks.append(heart)
        # the heartbeat glow (expect) on the chest, between the armpits and the crotch
        chest = (geo["torso_x"], geo["torso_half"], geo["armpit_y"], geo["crotch_y"])
        marks.append(heartbeat_part(canvas, eye["z"], *chest))
        # the heart of thanks where the heart beats, for a special item with no hand to lay on the chest (the
        # motion types but human show it in its place: motion_types.variant): the hand's heart floated off its body
        marks.append(thanks_heart_part(canvas, eye["z"], heartbeat_center(*chest), (0.0, 0.0), arm["radius"],
                                       pid="thanks_heart_chest"))
        for g in marks:
            ordered.insert(0, g)
        # confetti (celebrate): over the whole picture, not on the head (bones of their own, under no other):
        # the pieces at the sides in front of everything, the ones over the middle behind everything
        for i, g in enumerate(confetti_parts(canvas, eye["z"], r)):
            if confetti_layout(i)[4]:
                ordered.insert(0, g)
            else:
                ordered.append(g)
            bones.append(Bone(g["bone"], tuple(g["pivot"]), None))
            report[g["name"]] = {"role": g["role"], "bone": g["bone"]}
        # gloom lines: in front of the hair that frames the face, behind the cap
        gloom = gloom_part(eye, canvas, r)
        ordered.insert(index_of("core_hair") if "core_hair" in parts else 0, gloom)
        generated += marks + [gloom]
        # welling tears: over the pupils, behind the lenses (tinted like the eyes). Not on a face
        # with pupils only: there is no eye white for the water to fill
        if drawn_eyes:
            welling, morph_targets["welling"] = welling_part(eye, pupil)
            ordered.insert(index_of(behind_lens), welling)
            generated.append(welling)
            if pupil:  # crying pupils shine (faceexpression001/002/004-04): right on the pupils, under the water
                shine, morph_targets["eye_shine"] = eye_shine_part(pupil)
                ordered.insert(index_of("eye_pupil"), shine)
                generated.append(shine)
        # fear shade and the shy flush: right in front of the face, behind everything drawn on it
        shade = fear_shade_part(parts["face"], eye, r)
        ordered.insert(index_of("face"), shade)
        flush = flush_part(eye)
        ordered.insert(index_of("face"), flush)
        generated += [shade, flush]
        # a face drawn without brows gets cartoon brows that come with a feeling (hidden at rest), drawn over the
        # hair as cartoons draw them through the bangs (catalog band: over the hair, under hats and glasses)
        if BROWS_PART not in parts:
            # the look by face (generated.BROW_LOOKS); a scene without item ids is the reference avatar (인상 1)
            look = brow_look(parts[MOUTH_PART if MOUTH_PART in parts else "face"].get("item") or "faceexpression001-01")
            lid_color = parts.get("nose") or parts.get("earL")
            shade = first_fill(ROOT / lid_color["svg"]) if lid_color else BROW_BROWN
            if look.startswith("lids"):  # the brows' looks on the lids: their own shapes under the brows' names
                lid_shapes = morph_targets["lids"]
                morph_targets["lids"].update({f"brow_{look_}": lid_shapes[shape] for look_, shape in BROW_LIDS.items()})
            if look == "lids":
                brows = None
            elif look == "lids+ridge":  # the raised looks, which the lids cannot show, by the muscle over the eye
                brows = expr_brows_part(eye, "ridge", shade, pid=EXPR_RIDGE)
            elif look == "ridge":
                brows = expr_brows_part(eye, look, shade)
            else:
                brows = expr_brows_part(eye)
            if brows:
                over = [p["name"] for p in ordered if p["name"] in ("front_hair", "core_hair", "fear_shade")]
                ordered.insert(index_of(over[0]), brows)  # in front of the hair (or the fear shade: not tinted by it)
                generated.append(brows)
                morph_targets[brows["name"]] = brow_targets(brows, r)
        # eyes for dizzy / in love / wink: over the pupils, behind the lenses
        eye_marks = [spiral_eye_part("spiral_L", eye, pupil, 0), spiral_eye_part("spiral_R", eye, pupil, -1)]
        for g in eye_marks:
            ordered.insert(index_of(behind_lens), g)
        # heart eyes: in front of the lenses so they stay pink; the two afterimages
        # (fainter, spreading wider) sit right behind the hearts
        for pid, grow, alpha in (("heart_echo2", 2.4, 0.5), ("heart_echo1", 1.9, 0.65), ("heart_eyes", 1.3, 1.0)):
            part, morph_targets[pid] = heart_eyes_part(eye, pid, grow=grow, opacity=alpha)
            ordered.insert(index_of(covering[0]) if covering else 0, part)
            eye_marks.append(part)
        # the wink "^" goes over the eyelid plate that shuts the eye
        # the wink: a skin-colored lid over the eyelids, the "^" over it
        wink_lid, morph_targets["wink_lid"] = wink_lid_part(eye if drawn_eyes else pupil, parts["face"])
        ordered.insert(index_of("lids"), wink_lid)
        generated.append(wink_lid)
        wink_arc = wink_arc_part(eye, parts["face"], pupil)
        ordered.insert(index_of("wink_lid"), wink_arc)
        generated += eye_marks + [wink_arc]
        known = {b.name for b in bones}
        for g in generated:
            on_face = g["name"] not in HEAD_EFFECTS | BODY_EFFECTS  # the lids, tears, flush...: where the eyes go
            if on_face and g["bone"] == "head":
                g["bone"] = FEATURES_BONE
            if g["bone"] not in known:
                parent = "root" if g["name"] in BODY_EFFECTS else FEATURES_BONE if on_face else "head"
                bones.append(Bone(g["bone"], tuple(g["pivot"]), parent))
                known.add(g["bone"])
            report[g["name"]] = {"role": g["role"], "bone": g["bone"]}
    if MOUTH_PART in parts:
        # tongue on the bottom of the open mouth: in front of the mouth, behind the teeth;
        # it morphs with the mouth's tracks
        # the crying mouth follows the face's drawn mouth (faceexpression001/002/004-04): one with front
        # teeth drawn shuts in a frown over them, a curved one without teeth (and a line) opens
        cry = None if "teeth" in parts else MOUTH_SHAPES["sad"]
        tongue, morph_targets["tongue"] = tongue_part(parts[MOUTH_PART], {**MOUTH_SHAPES, "frown": None, "cry": cry})
        # stuck out ("메롱", face_channels tongue_out): its own target, not a mouth shape
        tongue_rest = next(iter(morph_targets["tongue"].values()))[0]
        morph_targets["tongue"]["out"] = (tongue_rest, [[bezier_points(b) for b in parse_d(tongue_d(
            tongue_out_points(load_svg_paths(ROOT / parts[MOUTH_PART]["svg"]))))]])
        ordered.insert(next(i for i, p in enumerate(ordered) if p["name"] == MOUTH_PART), tongue)
        report["tongue"] = {"role": tongue["role"], "bone": "mouth"}
        # a face drawn without teeth: upper teeth show when the mouth opens (인상 2's open mouths have
        # them). A mouth drawn as a plain line (인상 3) opens without teeth, as the face is drawn
        if "teeth" not in parts and not line_mouth:
            teeth, morph_targets["teeth"] = teeth_part(parts[MOUTH_PART], {**MOUTH_SHAPES, "frown": None, "cry": cry})
            ordered.insert(next(i for i, p in enumerate(ordered) if p["name"] == "tongue"), teeth)
            report["teeth"] = {"role": teeth["role"], "bone": "mouth"}
        if drawn_eyes or "eye_pupil" in parts:
            # drool from the lower lip of the sagging (tired) mouth, in front of the mouth
            drool = drool_part(parts[MOUTH_PART], r, MOUTH_SHAPES["yawn"])
            ordered.insert(next(i for i, p in enumerate(ordered) if p["name"] == MOUTH_PART), drool)
            bones.append(Bone("drool", tuple(drool["pivot"]), FEATURES_BONE))
            report["drool"] = {"role": drool["role"], "bone": "drool"}
            # a puff of breath out of the mouth (sighs), in front of everything
            sigh = sigh_part(parts[MOUTH_PART], r)
            ordered.insert(0, sigh)
            bones.append(Bone("sigh", tuple(sigh["pivot"]), MOUTH_PART))
            report["sigh"] = {"role": sigh["role"], "bone": "sigh"}
    rig = Rig(bones, ordered, skins)
    rig.geometry = geo
    rig.labels = labels
    rig.report = report
    rig.morph_targets.update(morph_targets)
    rig.fixed_opacity = fixed_opacity
    for name, track in held.items():  # what the hand holds, gone while the hands gesture (motions.with_held)
        rig.opacity_alias.setdefault(name, track)
    for name in arm_front:  # the copies of an arm drawn in front: shown by one track for all of them
        copies, line, edge = ARM_FRONT_TRACKS[arm_front_side(name)]
        rig.opacity_alias[name] = line if name.endswith(ARM_FRONT_LINE) else \
            edge if name.endswith((ARM_FRONT_EDGE, ARM_FRONT_COVER)) else copies
    rig.morph_follow["tongue"] = MOUTH_PART
    if "teeth" in morph_targets:  # generated teeth (a face drawn without them) open with the mouth
        rig.morph_follow["teeth"] = MOUTH_PART
    if BROWS_PART in parts and "eye" in parts:
        rig.morph_targets[BROWS_PART] = brow_targets(parts[BROWS_PART], r)
    if "eye_pupil" in parts:
        # each pupil resized in place (weight 1 = these factors)
        pupil_paths = load_svg_paths(ROOT / parts["eye_pupil"]["svg"])
        rig.morph_targets["eye_pupil"] = {"small": scale_each_target(pupil_paths, 0.45),
                                          "big": scale_each_target(pupil_paths, 1.35)}
        # a blink (motions.blink): on a face drawn with pupils only the dots squash into dashes; a
        # drawn eye's lids come down over its pupils instead, so they stay as they are
        rig.morph_targets["eye_pupil"].update(
            {name: scale_each_target(pupil_paths, 1.0 if drawn_eyes else k) for name, k in PUPIL_BLINK.items()})
        # crying (motions.cry): a face drawn with pupils only cries with big dots (faceexpression003-04)
        rig.morph_targets["eye_pupil"]["teary"] = scale_each_target(pupil_paths, TEARY_GROW if drawn_eyes else SHINE_GROW)
    # skin colors motions can tint: face (+ eyelid plates, same color) and the
    # darker skin of ears/nose
    if "face" in parts:
        rig.color_roles["skin"] = first_fill(ROOT / parts["face"]["svg"])
    shade = next((n for n in ("earL", "earR", "nose") if n in parts), None)
    if shade:
        rig.color_roles["skin_shade"] = first_fill(ROOT / parts[shade]["svg"])
    if MOUTH_PART in parts:
        rig.color_roles["mouth"] = first_fill(ROOT / parts[MOUTH_PART]["svg"])
        mouth_paths = load_svg_paths(ROOT / parts[MOUTH_PART]["svg"])
        rig.morph_targets[MOUTH_PART] = {name: mouth_shape_target(mouth_paths, shape)
                                         for name, shape in MOUTH_SHAPES.items()}
        rig.morph_targets[MOUTH_PART]["frown"] = mouth_bend_target(mouth_paths, bend=7.0, width_scale=0.85)
        # crying (see the tongue above): a frown over drawn front teeth, which hide ("drawn_teeth"
        # opacity: the teeth made for a face without them stay), else the sad open mouth, whose
        # inside darkens (tint role "cry_mouth")
        if "teeth" in parts:
            rig.morph_targets[MOUTH_PART]["cry"] = rig.morph_targets[MOUTH_PART]["frown"]
            rig.opacity_alias["teeth"] = "drawn_teeth"
        else:
            rig.morph_targets[MOUTH_PART]["cry"] = rig.morph_targets[MOUTH_PART]["sad"]
            rig.color_roles["cry_mouth"] = rig.color_roles["mouth"]
    add_side_targets(rig)
    return rig, canvas


# one-sided looks for the face channels (face_channels.py: a wink, one brow up, a lopsided smile):
# part -> (targets, how soft the hand-over across the middle is, x its width). The tongue and the made
# teeth morph by the mouth's tracks, so they get the mouth's one-sided targets too.
SIDE_TARGETS = {"lids": (("half", "closed", "heavy"), 0.05), "eye_pupil": (("half", "closed"), 0.05),
                BROWS_PART: (("raise", "sad"), 0.05), EXPR_BROWS: (("raise", "sad"), 0.05),
                MOUTH_PART: (("smile", "sad"), 0.6), "tongue": (("smile", "sad"), 0.6), "teeth": (("smile", "sad"), 0.6)}


def add_side_targets(rig):
    for part, (names, soft) in SIDE_TARGETS.items():
        targets = rig.morph_targets.get(part)
        for name in names if targets else ():
            if name in targets:
                for side in ("L", "R"):
                    targets[f"{name}_{side}"] = side_target(*targets[name], side, soft)


def describe(rig):
    out = {"bones": [{"name": b.name, "parent": b.parent, "pivot": [round(float(v), 2) for v in b.pivot]}
                     for b in rig.bones.values()],
           "parts": rig.report}
    return out
