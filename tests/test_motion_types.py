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
    assert set(mt.variants_of(m)) == {"tub", "animal", "cat"}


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
    assert mt.errors(real, catalog) == []


def test_the_cat_moves_its_paws_and_legs_as_the_person_moves_arms_and_legs():
    """cat: the person's arm and leg swings moved onto spitem003's own paws and legs (cat_*), no person limb
    tracks; a paw stays within its range, starts and ends at rest; thinking, the paw is raised beside the face."""
    moved = {}
    for m in all_motions():
        v = mt.variant(m, "cat")
        assert not [b for b in v.bones if b in ARM or b.startswith("prop")], m.name
        for b, bm in v.bones.items():
            if not b.startswith("cat_") or bm.rotate is None:  # (a straight sleeve only widens)
                continue
            angles = [float(bm.rotate.value(f)) for f in range(m.frames + 1)]
            assert abs(angles[0]) < 0.5 and abs(angles[-1]) < 0.5, (m.name, b)
            lo, hi = (-mt.CAT_ARM_OUT, mt.CAT_ARM_IN) if b == "cat_arm_R" else (-mt.CAT_ARM_IN, mt.CAT_ARM_OUT)
            if b.startswith("cat_arm") and m.name != "think":
                assert lo - 0.01 <= min(angles) and max(angles) <= hi + 0.01, (m.name, b)
            moved.setdefault(m.name, {})[b] = max(abs(a) for a in angles)
    assert moved["wave"]["cat_arm_R"] > 100 and moved["think"]["cat_arm_R"] > 130
    # the drawn sleeve (the round body's side) is there at rest and gone once the paw has turned
    for m in all_motions():
        v = mt.variant(m, "cat")
        for bone, fade in v.bone_opacity.items():
            turn = v.bones[bone.removesuffix("_drawn")].rotate
            wide = v.bones[bone.replace("_drawn", "_tube")].scale  # the straight one as wide as the arm once turned
            for f in range(m.frames + 1):
                a, o, w = abs(float(turn.value(f))), float(fade.value(f)), float(wide.value(f)[0])
                if a < mt.CAT_DRAWN[0]:
                    assert o > 99 and w < 100.5, (m.name, f, a, o, w)
                elif a > mt.CAT_DRAWN[1]:
                    assert o < 1 and w > mt.CAT_TUBE_WIDE - 0.5, (m.name, f, a, o, w)
    assert set(mt.variant(motion_defs.wave(), "cat").bone_opacity) >= {"cat_arm_R_drawn"}
    assert not mt.variant(motion_defs.wave(), "tub").bone_opacity
    assert {"cat_leg_L", "cat_leg_R"} <= set(moved["hop"])
    assert "cat_arm_R" not in moved.get("smile", {})
