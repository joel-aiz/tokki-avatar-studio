"""Arm / leg / torso regions of the body and the outfits (auto_rig.analyze_body, regions.py,
splitting.py): each piece of an outfit moves with its own limb only."""
import numpy as np
import pathops
import pytest

import motions as motion_defs
import regions
from rig_model import BoneMotion, Motion, Track
from splitting import _to_pathops
from svg_to_lottie import bezier_points, load_svg_paths

import catalog_rig

BOTTOM = ("bottom", "bottom001")
ROBE = ("setup", "setup018")      # long sleeves over a robe that reaches the feet
SKIRT = ("bottom", "bottom014")   # drawn across the legs
LIMBS = ("upperarm", "forearm", "thigh", "shin")


def pieces(rig, part_name):
    """[(region, canvas vertices)] of the part's paths."""
    part = next(p for p in rig.parts if p["name"] == part_name)
    out = []
    for path in load_svg_paths(catalog_rig.ROOT / part["svg"]):
        pts = np.concatenate([bezier_points(b)[:, 0] for b in path["subpaths"]]) + [part["x"], part["y"]]
        out.append((path["attrs"].get("data-region"), path["attrs"], pts))
    return out


def rid(region):
    """A piece's region as a number (0: none, or "vertex": a line whose vertices each go their own way, or "web":
    the web between a sleeve and the torso, likewise)."""
    return int(region) if region and region.isdigit() else 0


def weights_of(rig, part_name):
    skin = rig.skins[part_name]
    for region, attrs, pts in pieces(rig, part_name):
        yield region, pts, skin.weight_fn(pts, **skin.context_for(pts, attrs))


def outfit_parts(rig, slot):
    return [p["name"] for p in rig.parts if p.get("slot") == slot and p.get("role") == "outfit"
            and not p.get("armFront")]


def limb_weight(w, limbs=LIMBS):
    return sum((v for k, v in w.items() if k.split("_")[0] in limbs), np.zeros(1))


def test_the_legs_part_at_the_line_drawn_between_them(item_rigs):
    _, rig, _, _ = item_rigs(*BOTTOM)
    geo = rig.geometry
    assert abs(geo["leg_split_x"] - 272.5) < 1 and abs(geo["crotch_y"] - 517) < 1  # the body's divider line
    for side in ("L", "R"):
        hip, knee = rig.bones[f"thigh_{side}"], rig.bones[f"shin_{side}"]
        assert hip.parent == "root" and knee.parent == f"thigh_{side}"
        assert hip.pivot[1] == geo["crotch_y"] < knee.pivot[1] < geo["bottom_y"]
    assert rig.bones["thigh_L"].pivot[0] < geo["leg_split_x"] < rig.bones["thigh_R"].pivot[0]


def test_a_robe_hem_beside_the_hands_stays_with_the_body(item_rigs):
    """The arms swing the sleeves only: the robe's panels next to the hanging hands stay put."""
    _, rig, _, _ = item_rigs(*ROBE)
    hand_y = max(a["hand"][1] for a in rig.geometry["arms"].values())
    moved_sleeve = False
    for name in outfit_parts(rig, "setup"):
        for region, pts, w in weights_of(rig, name):
            arm = limb_weight(w, ("upperarm", "forearm"))
            if rid(region) == regions.TORSO:  # the torso piece does not follow the arms (but for the
                far = np.min([np.linalg.norm(pts - a["shoulder"], axis=1)  # shoulders' own soft crease)
                              for a in rig.geometry["arms"].values()], axis=0) > 12
                assert np.allclose(arm[far], 0), name
            if rid(region) in (regions.ARM_L, regions.ARM_R) and arm.max() > 0.9:
                moved_sleeve = True
        for region, pts, w in weights_of(rig, name):  # below the hands: nothing follows the arms
            if pts[:, 1].min() > hand_y + 5:
                assert np.allclose(limb_weight(w, ("upperarm", "forearm")), 0), name
    assert moved_sleeve


def test_bottoms_never_follow_the_arms(item_rigs):
    for item in ("bottom001", "bottom014", "bottom015"):
        _, rig, _, _ = item_rigs("bottom", item)
        for name in outfit_parts(rig, "bottom"):
            for _, _, w in weights_of(rig, name):
                assert np.allclose(limb_weight(w, ("upperarm", "forearm")), 0), (item, name)


def test_trousers_split_into_legs_and_a_skirt_does_not(item_rigs):
    _, rig, _, _ = item_rigs(*BOTTOM)
    sides = set()
    for name in outfit_parts(rig, "bottom"):
        for _, pts, w in weights_of(rig, name):
            for side in "LR":
                if w.get(f"thigh_{side}", np.zeros(1)).max() > 0.9:
                    sides.add(side)
    assert sides == {"L", "R"}
    _, rig, _, _ = item_rigs(*SKIRT)  # a skirt is not split: it flares with the legs (test_a_skirt_...)
    for name in outfit_parts(rig, "bottom"):
        for region, _, w in weights_of(rig, name):
            assert rid(region) != regions.LEG_L and rid(region) != regions.LEG_R, name
            assert np.allclose(limb_weight(w, ("shin",)), 0), name


def test_the_pieces_add_up_to_the_drawing(item_rigs):
    """Cut pieces cover what the paths drew: nothing lost, nothing added (the seams overlap)."""
    scene, rig, _, _ = item_rigs(*ROBE)

    def area(paths, offset):
        union = pathops.Path()
        for p in paths:
            if p["fill"] is not None:
                union = pathops.op(union, _to_pathops(p["d"], p["attrs"].get("fill-rule"), offset),
                                   pathops.PathOp.UNION)
        return union

    cut, drawn = pathops.Path(), pathops.Path()
    for name in outfit_parts(rig, "setup"):
        part = next(p for p in rig.parts if p["name"] == name)
        cut = pathops.op(cut, area(load_svg_paths(catalog_rig.ROOT / part["svg"]), (part["x"], part["y"])),
                         pathops.PathOp.UNION)
    for part in scene["parts"]:  # as the scene drew them, before the cut
        if part["name"] in outfit_parts(rig, "setup"):
            drawn = pathops.op(drawn, area(load_svg_paths(catalog_rig.ROOT / part["svg"]), (part["x"], part["y"])),
                               pathops.PathOp.UNION)
    assert pathops.op(cut, drawn, pathops.PathOp.XOR).area < 0.01 * drawn.area


def test_a_leg_swing_moves_each_trouser_leg_alone(item_rigs):
    _, rig, _, _ = item_rigs(*BOTTOM)
    swing = Motion("swing", 30, 10, bones={"thigh_L": BoneMotion(rotate=Track([(0, 0), (10, 20)]))})
    for name in outfit_parts(rig, "bottom"):
        skin = rig.skins[name]
        for region, attrs, pts in pieces(rig, name):
            moved = np.abs(skin.deform(rig, swing, 10, pts, **skin.context_for(pts, attrs)) - pts).max()
            if rid(region) == regions.LEG_L and pts[:, 1].min() > rig.geometry["crotch_y"] + 20:
                assert moved > 5
            elif rid(region) in (regions.LEG_R, regions.TORSO):
                assert moved < 1e-6


def test_a_sleeveless_top_has_no_arm_pieces(item_rigs):
    _, rig, _, _ = item_rigs("top", "top029")
    for name in outfit_parts(rig, "top"):
        for _, _, w in weights_of(rig, name):
            assert np.allclose(limb_weight(w, ("upperarm", "forearm")), 0), name


def test_the_arm_copies_look_the_same_as_the_arm_at_rest(item_rigs):
    """The front copies of the arm (auto_rig.arm_front_copies) switching on did not change the picture at rest: a
    sweater's body over the skin arm's inner edge left skin showing, a striped top's sleeve hid the stripes at the
    shoulder (a flicker as the hand came up). Where the outfit covers the skin copy, its copies cover it too (a
    sleeveless top's edge with a copy of its own, shown only at rest)."""
    import xml.etree.ElementTree as ET
    import auto_rig
    import pathops
    for item in ("top034", "top005", "top029"):
        _, rig, _, _ = item_rigs("top", item)
        by = {p["name"]: p for p in rig.parts}
        skin = pathops.Path()
        for half in ("body" + auto_rig.ARM_FRONT, "body" + auto_rig.ARM_FRONT + auto_rig.ARM_FRONT_FORE):
            skin = auto_rig.region_shape(ET.parse(auto_rig.ROOT / by[half]["svg"]).getroot(), by[half],
                                         str(regions.ARM_R), skin)
        for name in outfit_parts(rig, "top"):
            whole = auto_rig.region_shape(ET.parse(auto_rig.ROOT / by[name]["svg"]).getroot(), by[name], None)
            covered = pathops.Path()
            for suffix in (auto_rig.ARM_FRONT, auto_rig.ARM_FRONT + auto_rig.ARM_FRONT_FORE,
                           auto_rig.ARM_FRONT + auto_rig.ARM_FRONT_EDGE):
                if name + suffix in by:
                    copy = by[name + suffix]
                    covered = auto_rig.region_shape(ET.parse(auto_rig.ROOT / copy["svg"]).getroot(), copy,
                                                    str(regions.ARM_R), covered)
            over = pathops.op(pathops.op(whole, skin, pathops.PathOp.INTERSECTION), covered,
                              pathops.PathOp.DIFFERENCE)
            left = over.bounds if list(over) else (0, 0, 0, 0)
            assert (left[2] - left[0]) * (left[3] - left[1]) < 4, (item, name, left)


def test_a_see_through_sleeves_forearm_reaches_over_the_elbow_as_the_skins():
    """setup056's sleeve (opacity 0.85) was cut exactly at the elbow, the skin 1px past it: a line of skin across
    the sleeve as the arm's copy came on. A faint seam line is still cut exactly (overlapped, it darkens)."""
    import re
    import xml.etree.ElementTree as ET
    import auto_rig
    arm = {"shoulder": (5, 0), "elbow": (5, 50), "hand": (5, 100)}
    tops = []
    for opacity in ("1", "0.85", "0.15"):
        svg = ET.ElementTree(ET.fromstring(f'<svg><path d="M0 0H10V100H0Z" opacity="{opacity}"/></svg>'))
        d = auto_rig.split_at_elbow(svg, {"x": 0, "y": 0}, arm)[1].getroot()[0].get("d")
        tops.append(min(float(y) for _, y in re.findall(r"(-?[\d.]+)[ ,](-?[\d.]+)", d)))
    assert tops == pytest.approx([50 - auto_rig.ELBOW_OVERLAP] * 2 + [50], abs=0.01)


def test_a_short_sleeve_ends_at_its_cuff(item_rigs):
    """An open shirt's body panel over the arm below the short sleeve stays with the torso."""
    _, rig, _, _ = item_rigs("top", "top011")
    arm_pieces = [pts for name in outfit_parts(rig, "top") for region, _, pts in pieces(rig, name)
                  if rid(region) in (regions.ARM_L, regions.ARM_R)]
    assert arm_pieces  # the sleeves
    elbow_y = min(a["elbow"][1] for a in rig.geometry["arms"].values())
    assert max(p[:, 1].max() for p in arm_pieces) < elbow_y


# items whose leftovers were fixed one by one (docs/outfit-regions.md, 실패 사례): each rule once broke another
REGRESSIONS = [("top", "top005"), ("top", "top011"), ("top", "top029"), ("top", "top034"),
               ("setup", "setup011"), ("setup", "setup018"), ("setup", "setup019"), ("setup", "setup033")]


def test_a_long_glove_below_a_short_sleeve_goes_with_the_arm(item_rigs):
    """A long glove under a short puffed sleeve, bare arm between (setup010~014): the sleeve's length stopped at the
    first gap and the glove stayed at the hip. Below the gap the outfit wrapping both of the arm's edges is the arm
    again, each outline there whole: the glove and the band at its top go with the arm, the skirt under the glove's
    edge stays with the torso (a notch of it went with the arm)."""
    _, rig, _, _ = item_rigs("setup", "setup011")
    geo = rig.geometry
    for name in outfit_parts(rig, "setup"):
        for region, attrs, pts in pieces(rig, name):
            fill = attrs.get("fill")
            low = pts[:, 1].min() > geo["arms"]["R"]["elbow"][1] - 5  # below the elbow
            if fill == "white" and low and pts[:, 0].min() > geo["arms"]["R"]["shoulder"][0] - 5:
                assert rid(region) == regions.ARM_R, (name, "the right glove")
            if fill == "white" and low and pts[:, 0].max() < geo["arms"]["L"]["shoulder"][0] + 5:
                assert rid(region) == regions.ARM_L, (name, "the left glove")
            if pts[:, 0].min() < geo["arms"]["L"]["shoulder"][0] + 5 < geo["arms"]["R"]["shoulder"][0] - 5 < \
                    pts[:, 0].max() and pts[:, 1].min() > geo["armpit_y"]:
                assert rid(region) in (regions.TORSO, regions.SKIRT, 0), (name, fill, "across the body: the skirt")


def _outlines_of(pts_path):
    import splitting
    return splitting._outlines(pts_path)


@pytest.mark.parametrize("slot, item", REGRESSIONS)
def test_no_sliver_rides_an_arm_and_none_is_left_by_one(item_rigs, slot, item):
    """No thin strip of a cut path moves with an arm (the body's edge past the seam), and no thin
    strip is cut off the torso piece on its own (a sleeve's inner edge left behind)."""
    import splitting
    _, rig, _, _ = item_rigs(slot, item)
    radius = min(a["radius"] for a in rig.geometry["arms"].values())
    for name in outfit_parts(rig, slot):
        part = next(p for p in rig.parts if p["name"] == name)
        for path in load_svg_paths(catalog_rig.ROOT / part["svg"]):
            if path["attrs"].get("data-cut") != "piece":
                continue
            outlines = _outlines_of(splitting._to_pathops(path["d"], path["attrs"].get("fill-rule"), (0, 0)))
            widths = []
            for c in outlines:
                x0, y0, x1, y1 = c.bounds
                widths.append((abs(c.area), abs(c.area) / max(x1 - x0, y1 - y0, 1e-6)))
            region = int(path["attrs"]["data-region"])
            if region in (regions.ARM_L, regions.ARM_R):
                # bits of a few px under the sleeve are hidden by it: only visible strips count
                assert all(w >= splitting.SLIVER_WIDTH * radius for a, w in widths if a > 20), (item, name, widths)
            if region == regions.TORSO and len(widths) > 1:
                biggest = max(widths)[0]
                strays = [w for a, w in widths if a < biggest and a > 20 and w < splitting.SLIVER_WIDTH * radius]
                assert not strays, (item, name, strays)


def test_no_thread_is_left_along_a_seam(item_rigs):
    """A thin spit of a piece along the seam goes to the side it belongs to (splitting._threads). setup033: below the
    armpit the coat's sleeve hangs a hair from its body, and the sleeve's inner edge stayed on the torso piece as a
    thread down the side once the arm lifted. setup018: the robe's side edge by the forearm, joined to its cape
    sleeve, rode the arm as a line under the sleeve."""
    import splitting
    _, rig, _, _ = item_rigs("setup", "setup033")
    geo = rig.geometry
    for name in outfit_parts(rig, "setup"):
        part = next(p for p in rig.parts if p["name"] == name)
        for path in load_svg_paths(catalog_rig.ROOT / part["svg"]):
            attrs = path["attrs"]
            if attrs.get("data-cut") != "piece" or rid(attrs.get("data-region")) not in (regions.TORSO, regions.SKIRT):
                continue
            shape = splitting._to_pathops(path["d"], attrs.get("fill-rule"), (part["x"], part["y"]))
            for c in splitting._spits(shape, splitting.THREAD_WIDTH):
                x0, y0, x1, y1 = c.bounds
                by_an_arm = any(abs((x0 + x1) / 2 - arm["elbow"][0]) < arm["radius"] for arm in geo["arms"].values())
                assert not (by_an_arm and geo["armpit_y"] < y0 and y1 < geo["arms"]["R"]["hand"][1] + 5), (name, c.bounds)
    _, rig, _, _ = item_rigs(*ROBE)
    hand_y = rig.geometry["arms"]["R"]["hand"][1]
    for name in outfit_parts(rig, "setup"):
        for region, attrs, pts in pieces(rig, name):
            if attrs.get("fill") == "#53B3EE" and attrs.get("data-cut") == "piece" and \
                    rid(region) in (regions.ARM_L, regions.ARM_R):
                assert pts[:, 1].max() < hand_y - 20, (name, "the robe's side edge rides the arm")


def test_drawn_lines_go_whole(item_rigs):
    """A sleeve's outline drawn along the seam goes with the sleeve in one piece (top034, setup033)."""
    for slot, item in (("top", "top034"), ("setup", "setup033")):
        _, rig, _, _ = item_rigs(slot, item)
        lines = [p for name in outfit_parts(rig, slot) for p in
                 load_svg_paths(catalog_rig.ROOT / next(q for q in rig.parts if q["name"] == name)["svg"])
                 if p["attrs"].get("data-cut") == "line"]
        # each sleeve's outline goes with its arm (a line between the legs goes with a leg)
        assert {regions.ARM_L, regions.ARM_R} <= {int(p["attrs"]["data-region"]) for p in lines}, item


def test_sleeve_stripes_stay_on_the_sleeve(item_rigs):
    _, rig, _, _ = item_rigs("top", "top005")
    on_arms = [region for name in outfit_parts(rig, "top") for region, _, _ in pieces(rig, name)
               if rid(region) in (regions.ARM_L, regions.ARM_R)]
    assert len(on_arms) >= 10  # every stripe of both sleeves


def test_each_rig_keeps_its_own_made_shapes(catalog, head_box):
    """Shapes made for a rig (lids, smile arcs, ...) live next to its scene: rigging another face
    after it must not change the files it reads when it exports (a shared folder did)."""
    _, first, _, _ = catalog_rig.item_rig(catalog, "faceexpression", "faceexpression002-01", head_box)
    arcs = next(p for p in first.parts if p["name"] == "eye_arcs")
    before = (catalog_rig.ROOT / arcs["svg"]).read_text()
    catalog_rig.item_rig(catalog, "faceexpression", "faceexpression001-01", head_box)
    assert (catalog_rig.ROOT / arcs["svg"]).read_text() == before


def _thigh_swing():
    return Motion("swing", 30, 10, bones={"thigh_L": BoneMotion(rotate=Track([(0, 0), (10, 25)])),
                                          "thigh_R": BoneMotion(rotate=Track([(0, 0), (10, -25)]))})


def _moved(rig, name, motion):
    """[(region, max px moved at the last frame)] of the part's paths."""
    skin = rig.skins[name]
    return [(region, float(np.abs(skin.deform(rig, motion, 10, pts, **skin.context_for(pts, attrs)) - pts).max()))
            for region, attrs, pts in pieces(rig, name)]


@pytest.mark.parametrize("slot, item", [("setup", "setup033"), ("setup", "setup029"), ("setup", "setup018"),
                                        ("bottom", "bottom011"), ("bottom", "bottom014")])
def test_a_skirt_coat_or_dress_flares_with_the_legs(item_rigs, slot, item):
    """A skirt, coat or dress drawn across the legs is not split by them (even when trousers or shoes
    in the same layer are: their line between the legs lies under it); it flares with them instead,
    its middle and waist still, its sides swinging out with the thighs so the legs stay under it."""
    _, rig, _, _ = item_rigs(slot, item)
    geo = rig.geometry
    swing = _thigh_swing()
    flared = False
    for name in outfit_parts(rig, slot):
        skin = rig.skins[name]
        for region, attrs, pts in pieces(rig, name):
            if rid(region) != regions.SKIRT:
                continue
            moved = np.abs(skin.deform(rig, swing, 10, pts, **skin.context_for(pts, attrs)) - pts).max(axis=1)
            middle = np.abs(pts[:, 0] - geo["leg_split_x"]) < 2
            waist = pts[:, 1] < geo["crotch_y"] - 25
            assert moved[middle | waist].max(initial=0) < 1, (item, name)
            flared = flared or moved.max() > 5
    assert flared, item


@pytest.mark.parametrize("slot, item", [("setup", "setup001"), ("bottom", "bottom001"), ("bottom", "bottom015")])
def test_trouser_legs_and_their_middle_line_follow_the_legs(item_rigs, slot, item):
    _, rig, _, _ = item_rigs(slot, item)
    swing = _thigh_swing()
    moved = [m for name in outfit_parts(rig, slot) for m in _moved(rig, name, swing)]
    assert any(rid(r) == regions.LEG_L and m > 5 for r, m in moved)
    assert any(rid(r) == regions.LEG_R and m > 5 for r, m in moved)
    # the line between the legs goes whole with the leg drawn over the other (splitting.DIVIDER_LEG): each vertex with
    # its own leg, it opened into a wedge between the parted legs
    assert not [m for r, m in moved if r == "vertex"], item


def test_a_leg_motion_bakes_an_item_without_leg_pieces(item_rigs):
    """Every path keeps a weight for each leg bone, 0 where it has no leg piece: baking asks per bone."""
    from bake import bake_part
    _, rig, _, _ = item_rigs("top", "top001")
    for name in outfit_parts(rig, "top"):
        part = next(p for p in rig.parts if p["name"] == name)
        bake_part(rig, _thigh_swing(), part, load_svg_paths(catalog_rig.ROOT / part["svg"]), 2)


def test_the_outfit_check_passes_a_fixed_item_and_catches_legs_out_of_a_skirt(head_box, monkeypatch):
    """tools/outfit_check.py: bottom011 is clean now; with its skirt pinned to the body (the old
    rigging) its legs step out of the skirt when they spread, and the check says so."""
    import sys
    sys.path.insert(0, str(catalog_rig.ROOT / "tools"))
    import auto_rig
    import outfit_check
    outfit_check._init(head_box)
    row = outfit_check.check("bottom", "bottom011")
    assert row["over"] == {}, row["numbers"]
    flared = auto_rig.region_weights

    def no_flare(*args, **kwargs):
        return flared(*args, **{**kwargs, "split_x": None})
    monkeypatch.setattr(auto_rig, "region_weights", no_flare)
    assert "poke" in outfit_check.check("bottom", "bottom011")["over"]


def test_a_sole_line_under_both_shoes_is_cut_at_the_leg_split(item_rigs):
    """shoes019 draws the sole line and the line between the shoes in one path: it is not a skirt
    (only a filled shape runs across the legs), and each shoe takes its half of the sole line."""
    _, rig, _, _ = item_rigs("shoes", "shoes019")
    found = [(rid(region), attrs.get("data-cut")) for name in outfit_parts(rig, "shoes")
             for region, attrs, _ in pieces(rig, name)]
    assert not [r for r, _ in found if r == regions.SKIRT]
    assert {(regions.LEG_L, "line"), (regions.LEG_R, "line")} <= set(found)


def test_shoes_are_never_a_skirt(item_rigs):
    """shoes005's pair of sandals is one shape touching at the leg split: still one per leg."""
    _, rig, _, _ = item_rigs("shoes", "shoes005")
    found = {rid(region) for name in outfit_parts(rig, "shoes") for region, _, _ in pieces(rig, name)}
    assert regions.SKIRT not in found and {regions.LEG_L, regions.LEG_R} <= found


def test_the_torso_keeps_the_right_shoulder_under_the_arm(item_rigs):
    """The screen-right arm swings in across the body (think): the torso piece keeps the arm's root round the
    shoulder joint under the arm (hidden at rest), so no gap opens at the shoulder's outside (the back hair once
    showed through it)."""
    import splitting
    _, rig, _, _ = item_rigs("top", "top002")
    arm = rig.geometry["arms"]["R"]
    (cx, cy), r = arm["shoulder"], arm["radius"]
    under = {regions.ARM_R: splitting._polygon([(cx - 3 * r, cy - 3 * r), (cx + 3 * r, cy - 3 * r),
                                                  (cx + 3 * r, cy + 3 * r), (cx - 3 * r, cy + 3 * r)])}
    kept = splitting.shoulder_kept(under, rig.geometry)[regions.ARM_R]
    assert not kept.contains((cx, cy)) and kept.contains((cx + 2.5 * r, cy + 2.5 * r))
    from PIL import Image, ImageDraw
    top = next(p["name"] for p in rig.parts if p.get("item") == "top002" and "~" not in p["name"])
    img = Image.new("L", (545, 763), 0)
    for region, _, pts in pieces(rig, top):
        if region == str(regions.TORSO):
            ImageDraw.Draw(img).polygon([tuple(p) for p in pts], fill=255)
    inside = (cx + 0.6 * r, cy + 0.5 * r)  # the arm's side of the joint, under the arm at rest
    assert img.getpixel((int(inside[0]), int(inside[1]))) == 255
