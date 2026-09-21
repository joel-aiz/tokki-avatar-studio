import motions as motion_defs
from auto_rig import build_rig
from catalog_model import Catalog
from catalog_scene import REFERENCE_SELECTION, build_scene
from export_lottie import export_lottie
import catalog_rig
import fragments

FACE_SPANS = {
    "idle": None, "talk": (0, 90), "wave": (12, 48), "smile": (10, 50), "angry": (8, 50),
    "cry": (8, 110), "tired": (10, 80), "nervous": (8, 50), "scared": (6, 50), "surprised": (4, 46),
    "think": (10, 78), "wink": (6, 46), "shy": (8, 50), "love": (6, 50), "bored": (10, 80),
    "dizzy": (6, 84), "sulky": (10, 78), "tease": (8, 50),
}


def test_face_spans_match_the_spec():
    assert {m.name: m.face_span for m in (make() for make in motion_defs.ALL)} == FACE_SPANS


def test_motion_hash_is_stable_and_follows_edits():
    a, b = motion_defs.smile(), motion_defs.smile()
    assert fragments.motion_hash(a) == fragments.motion_hash(b)
    b.bones["head"].rotate.keys[1] = (b.bones["head"].rotate.keys[1][0], 9.0)
    assert fragments.motion_hash(a) != fragments.motion_hash(b)


def test_face_span_does_not_change_the_hash():
    a, b = motion_defs.smile(), motion_defs.smile()
    b.face_span = (1, 2)
    assert fragments.motion_hash(a) == fragments.motion_hash(b)


def test_bone_layers_from_tracks_equal_the_exported_bones(tmp_path):
    rig, canvas = build_rig(build_scene(REFERENCE_SELECTION, tmp_path, Catalog(), bake_colors=False))
    names = list(rig.bones)
    for make in (motion_defs.wave, motion_defs.dizzy, motion_defs.surprised):
        motion = make()
        exported = {l["nm"]: l for l in export_lottie(rig, motion, canvas, only=set())["layers"] if l["ty"] == 3}
        tracks = fragments.motion_tracks(motion)
        for i, name in enumerate(names):
            bone = rig.bones[name]
            parent = names.index(bone.parent) + 1000 if bone.parent else None
            built = fragments.bone_layer(name, list(bone.pivot), 1000 + i, parent, tracks)
            assert built == exported[f"bone:{name}"], (motion.name, name)
