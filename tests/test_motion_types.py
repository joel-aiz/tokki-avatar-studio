from pathlib import Path

import motion_types as mt
import motions as motion_defs

ARM = ("upperarm_L", "upperarm_R", "forearm_L", "forearm_R", "thigh_L", "thigh_R", "shin_L", "shin_R")


def all_motions():
    return [make() for make in motion_defs.ALL]


def test_arms_stay_in_the_range_every_sleeve_takes():
    """Upper arms barely turn (a turned shoulder opens every sleeve's armpit: the hop's cheer once did),
    forearms fold at the elbow as far as the motions that look clean (docs/emotion-motion-guide.md 3.5). The one
    exception swings the screen-right arm in across the body (35 at most, the hand to the chin: think), drawn in
    front of it meanwhile (the arm's copies: motions.ARM_FRONT_TRACK), where no armpit opens."""
    for m in all_motions():
        in_front = motion_defs.ARM_FRONT_TRACK in m.opacity
        limits = {"upperarm_L": (-8, 8), "upperarm_R": (-8, 35 if in_front else 8), "forearm_L": (-10, 52),
                  "forearm_R": (-150, 160)}
        for bone, (lo, hi) in limits.items():
            bm = m.bones.get(bone)
            if bm and bm.rotate:
                angles = [float(bm.rotate.value(f)) for f in range(m.frames + 1)]
                assert lo <= min(angles) and max(angles) <= hi, (m.name, bone, min(angles), max(angles))


def test_a_type_version_changes_only_bones():
    for m in all_motions():
        for t in ("tub", "animal", "cat"):
            v = mt.variant(m, t)
            for f in ("name", "fps", "frames", "morphs", "opacity", "tints", "face_span"):
                assert getattr(v, f) == getattr(m, f), (m.name, t, f)


def test_type_versions_have_no_arm_or_prop_tracks():
    for m in all_motions():
        v = mt.variant(m, "tub")
        assert not [b for b in v.bones if b in ARM or b.startswith("prop")], m.name


def test_dedicated_versions_differ_from_the_plain_rule():
    for m in all_motions():
        if m.name in mt.DEDICATED:
            assert mt.variant(m, "tub").bones != mt.strip_arms(m).bones, m.name
    assert set(mt.DEDICATED) == {"wave", "surprised", "scared", "angry", "hop", "celebrate"}


def test_human_is_the_motion_itself():
    m = motion_defs.wave()
    assert mt.variant(m, "human") is m
    assert set(mt.variants_of(m)) == {"tub", "animal", "cat", "suit", "legfix"}


def test_assignments_and_selection_types(catalog, tmp_path):
    path = tmp_path / "motion_types.json"
    assert mt.load(path) == {}
    mt.save({"spitem003": "animal"}, path)
    config = mt.load(path)
    sp = {"faceexpression": "faceexpression001-01"}
    assert mt.type_of_selection(catalog, sp, config) == ("human", None, False)
    assert mt.type_of_selection(catalog, {**sp, "spitem": "spitem003"}, config) == ("animal", "spitem003", True)
    assert mt.type_of_selection(catalog, {**sp, "spitem": "spitem001"}, config) == ("tub", "spitem001", False)
    assert mt.errors({"spitem003": "animal"}, catalog) == []
    assert len(mt.errors({"spitem999": "tub", "spitem001": "human", "spitem002": "wing"}, catalog)) == 3


def test_the_studio_file_assigns_the_known_special_items(catalog):
    real = mt.load(Path(__file__).resolve().parent.parent / "catalog" / "motion_types.json")
    assert real == {"spitem001": "tub", "spitem002": "tub", "spitem003": "cat"}
    # the animal suits and the kimonos (catalog/fixes.json armsFixed)
    assert mt.suits() == {f"setup0{n}" for n in (*range(36, 42), *range(59, 63))}
    assert mt.errors(real, catalog) == []


def test_the_cat_turns_its_paws_in_a_little_only_where_that_says_the_feeling():
    """cat: spitem003's paws keep their drawn shape and only turn in, a little, where that helps (scared: cowering);
    the arms' meaning is otherwise the other special items' body version; the legs swing as the person's thighs."""
    moved = {}
    for m in all_motions():
        v = mt.variant(m, "cat")
        assert not [b for b in v.bones if b in ARM or b.startswith("prop")], m.name
        assert v.bones.get("root") == mt.variant(m, "animal").bones.get("root"), m.name
        for b, bm in v.bones.items():
            if not b.startswith("cat_"):
                continue
            angles = [float(bm.rotate.value(f)) for f in range(m.frames + 1)]
            assert abs(angles[0]) < 0.5 and abs(angles[-1]) < 0.5, (m.name, b)
            if b == "cat_arm_R":  # in only: positive on the right, negative on the left
                assert 0 <= min(angles) and max(angles) <= mt.CAT_TUCK[m.name] + 0.01, (m.name, b)
            elif b == "cat_arm_L":
                assert -mt.CAT_TUCK[m.name] - 0.01 <= min(angles) and max(angles) <= 0, (m.name, b)
            moved.setdefault(m.name, set()).add(b)
    assert {n for n, bs in moved.items() if bs & {"cat_arm_R", "cat_arm_L"}} == set(mt.CAT_TUCK) == {"scared"}
    assert {"cat_leg_L", "cat_leg_R"} <= moved["hop"]


def test_an_animal_suit_keeps_its_arms_still_and_moves_its_legs(catalog):
    """setup036~041, animal suits worn as the outfit (catalog/fixes.json armsFixed): their sleeves are drawn into the
    body (a belly patch and stripes over the seam) and came apart cut at the arm, so their motions are the "suit"
    versions: no arm tracks, nothing an arm's moving shows or hides (its copies in front, what it holds), what the
    arms say said with the body (DEDICATED), the legs as a person's. The body under it takes its own fragment of
    the motion, made with that version (catalog_rig.type_fragment): its arms are baked into its fragments."""
    import catalog_rig
    sel = {"faceexpression": "faceexpression001-01", "setup": "setup037"}
    assert mt.type_of_selection(catalog, sel, {}) == ("suit", "setup037", True)
    assert mt.type_of_selection(catalog, {**sel, "setup": "setup033"}, {}) == ("human", None, False)
    assert len(mt.errors({"setup037": "suit", "spitem001": "suit"}, catalog)) == 2  # not a studio assignment
    for m in all_motions():
        v = mt.variant(m, "suit")
        assert not [b for b in v.bones if b.startswith(("upperarm", "forearm", "prop"))], m.name
        assert {b for b in m.bones if b.startswith(("thigh", "shin"))} <= set(v.bones), m.name  # the legs move
        assert not [k for k in v.opacity if k.startswith(("arm_front", "held_"))], m.name
    assert mt.variant(motion_defs.wave(), "suit").bones["root"].rotate is not None  # the wave: the body sways
    entry = {"motions": {"wave": {"own": True, "types": {"suit": False}}, "talk": {"own": False}}}
    assert catalog_rig.type_fragment(entry, ("base", "-"), "wave", "suit") == ("wave@suit", False)
    assert catalog_rig.type_fragment(entry, ("base", "-"), "wave", "human") == ("wave", True)
    assert catalog_rig.type_fragment(entry, ("base", "-"), "wave", "tub") == ("wave", True)  # (hidden behind the item)
    assert catalog_rig.type_fragment(entry, ("base", "-"), "talk", "suit") == ("talk", False)  # an older store
    assert catalog_rig.type_fragment(entry, ("top", "top001"), "wave", "suit") == ("wave", True)


def test_an_outfit_of_too_many_points_keeps_the_legs_still(catalog):
    """bottom012, a knit skirt drawn with 15,000 points: flaring with the legs, every point written again each other
    frame, made the celebration 17 MB. An outfit over regions.HEAVY_POINTS stays as drawn (auto_rig.region_skins: not
    cut at the legs, not flared) and the avatar wearing it moves by the "legfix" versions: no leg tracks, the arms
    and all the rest as a person's. Found by counting, not assigned. The body and the limbs' items take their own
    fragment of a motion that turns a leg (catalog_rig.type_fragment)."""
    import catalog_rig
    import regions
    assert mt.points(catalog, "bottom", "bottom012") > regions.HEAVY_POINTS
    assert mt.leg_fixed_items(catalog) == ["bottom/bottom012"]
    sel = {"faceexpression": "faceexpression001-01", "top": "top013", "bottom": "bottom012"}
    assert mt.type_of_selection(catalog, sel, {}) == ("legfix", "bottom012", True)
    assert mt.type_of_selection(catalog, {**sel, "bottom": "bottom001"}, {}) == ("human", None, False)
    assert mt.type_of_selection(catalog, {**sel, "spitem": "spitem001"}, {})[0] == "tub"  # (a special item: its type)
    assert len(mt.errors({"spitem001": "legfix"}, catalog)) == 1  # not a studio assignment
    turning = []
    for m in all_motions():
        v = mt.variant(m, "legfix")
        assert not [b for b in v.bones if b.startswith(("thigh", "shin"))], m.name
        assert {b: t for b, t in m.bones.items() if not b.startswith(("thigh", "shin"))} == v.bones, m.name
        assert v.opacity == m.opacity and mt.stripped(m, "legfix").bones == v.bones, m.name  # (the arm's copies too)
        if mt.turns_legs(m):
            turning.append(m.name)
    assert {"hop", "celebrate"} <= set(turning)
    entry = {"motions": {"hop": {"own": True, "types": {"legfix": False}}, "wave": {"own": True}}}
    assert catalog_rig.type_fragment(entry, ("shoes", "shoes005"), "hop", "legfix") == ("hop@legfix", False)
    assert catalog_rig.type_fragment(entry, ("shoes", "shoes005"), "wave", "legfix") == ("wave", True)  # no leg turned
    assert catalog_rig.type_fragment(entry, ("shoes", "shoes005"), "hop", "human") == ("hop", True)
    assert catalog_rig.type_fragment(entry, ("hair", "hair001"), "hop", "legfix") == ("hop", True)


def test_no_other_outfit_is_too_heavy_to_move(catalog):
    """The points are measured in the slots going with the legs alone (regions.HEAVY_SLOTS). A top or a one-piece that
    heavy would need its arms kept still too: none is, and one added shows here (the other outfits: 350 at the most)."""
    import catalog_rig
    import regions
    heavy = {f"{slot}/{i['id']}": mt.points(catalog, slot, i["id"]) for slot in catalog_rig.LIMB_SLOTS
             if slot not in regions.HEAVY_SLOTS for i in catalog.slots[slot]["items"]}
    assert not {k: n for k, n in heavy.items() if n > regions.HEAVY_POINTS}
