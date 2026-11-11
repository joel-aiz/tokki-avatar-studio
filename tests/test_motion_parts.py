import copy

import motion_edit
import motion_parts
import motions
from motion_graphics_samples import flame
from rig_model import BoneMotion, Motion, Track


def _made(angry, **layer):
    """angry with the layer's keys, marks and the like over it, built as the motion maker does."""
    face = [{"frame": 4, "pose": {}}, *layer.pop("keys", []), {"frame": angry.frames - 6, "pose": {}}]
    edit, fixes = motion_edit.clean_edit({"frames": angry.frames, "face_span": [4, angry.frames - 6], "keys": face,
                                          **layer}, angry)
    assert fixes == [], fixes
    return motion_edit.build(edit, angry, "t")


def test_tracks_are_sorted_into_parts():
    cases = {"g_flame_0": "graphic:flame", "anger": "mark:anger", "sweat_drops": "mark:sweat",
             "heart_eyes": "eyes", "lids": "eyes", "pupils": "eyes", "brows": "brows", "mouth": "mouth",
             "teeth": "mouth", "cheeks": "cheeks", "flush": "cheeks", "head": "head", "features": "head",
             "upperarm_L": "arm_L", "forearm_R": "arm_R", "root": "body", "tail0": "body", "confetti00": "body",
             # (in the code's motions, and not the eyes': the hand's prop and the head's item sway, the chest's heart)
             "prop_L": "body", "headitem": "head", "thanks_heart": "body", "thanks_heart_chest": "body",
             "arm_front_L": "arm_L", "arm_front_line_R": "arm_R", "arm_front_edge_L": "arm_L",
             "star_a": "mark:stars", "wink_star": "mark:wink_star", "thought_dot2": "mark:thought",
             "gloom": "eyes", "spiral_R": "eyes", "tear_l1": "eyes", "ears": "head", "back_hair": "head",
             "thigh_L": "body", "shin_R": "body", "skin": "cheeks", "cry_mouth": "mouth"}
    for name, part in cases.items():
        assert motion_parts.part_of_track(name) == part, name
    for held in motion_parts.motion_edit.HELD:
        assert motion_parts.part_of_track(held) is None


def test_every_track_of_the_code_motions_has_a_part():
    for make in motions.ALL:
        m = make()
        for name in [*m.bones, *m.morphs, *m.opacity, *m.tints]:
            part = motion_parts.part_of_track(name)
            assert part is None or part in motion_parts.FIXED or part.startswith(("mark:", "graphic:")), (m.name, name)


EYE_TRACKS = {"eye", "eyes", "eye_arcs", "eye_pupil", "eye_shine", "pupils", "pupil_glare", "pupil_shine", "lids",
              "wink_arc", "wink_lid", "pupil_tear_L", "pupil_tear_L_neck", "pupil_tear_R", "pupil_tear_R_neck",
              "heart_eyes", "heart_echo1", "heart_echo2", "spiral_L", "spiral_R", "welling", "tear_l1", "tear_l2",
              "tear_r1", "tear_r2", "dark_circles", "fear_shade", "gloom", "drool", "cold_sweat"}


def test_only_the_eyes_tracks_of_the_code_motions_are_taken_for_the_eyes():
    # a body or head track that falls to the eyes (the rest of part_of_track) is named here: it goes in BODY_FROM or
    # HEAD_TRACKS, not in this list
    fallen = {name for make in motions.ALL for m in [make()] for name in [*m.bones, *m.morphs, *m.opacity, *m.tints]
              if motion_parts.part_of_track(name) == "eyes"}
    assert fallen <= EYE_TRACKS, sorted(fallen - EYE_TRACKS)


def test_a_mark_that_several_marks_play_is_the_first_ones():
    assert motion_parts.MARK_OF["sweat_drops"] == "sweat"
    assert motion_parts.part_of_track("heartbeat") == "mark:heartbeat"


def test_labels_are_the_screens_names():
    assert [motion_parts.label(p) for p in motion_parts.FIXED] == [
        "눈", "눈썹", "입", "볼", "고개", "팔 왼쪽", "팔 오른쪽", "몸"]
    assert motion_parts.label("mark:anger") == "기호 빠직" and motion_parts.label("mark:exclaim") == "기호 !"
    assert motion_parts.label("graphic:flame") == "새 그림 flame"


def test_a_motion_against_itself_changes_nothing_and_a_mouth_key_changes_the_mouth():
    angry = motions.angry()
    assert motion_parts.changed_parts(angry, angry) == []
    assert motion_parts.changed_parts(angry, copy.deepcopy(angry)) == []
    smiling = _made(angry, keys=[{"frame": 20, "pose": {"smile": 0.8}}])
    assert motion_parts.changed_parts(angry, smiling) == ["mouth"]
    marked = _made(angry, marks=[{"name": "exclaim", "frame": 10}])
    assert motion_parts.changed_parts(angry, marked) == ["mark:exclaim"]
    both = _made(angry, keys=[{"frame": 20, "pose": {"smile": 0.8}}], marks=[{"name": "exclaim", "frame": 10}])
    assert motion_parts.changed_parts(angry, both) == ["mouth", "mark:exclaim"]


def test_a_part_that_a_motion_has_not_got_is_compared_with_rest():
    still = Motion("still", 30, 60)
    swayed = Motion("swayed", 30, 60, bones={"upperarm_L": BoneMotion(rotate=Track([(0, 0), (30, 12), (60, 0)]))})
    assert motion_parts.changed_parts(still, swayed) == ["arm_L"] == motion_parts.changed_parts(swayed, still)
    shown = Motion("shown", 30, 60, opacity={"eye": Track([(0, 100), (60, 100)])})
    assert motion_parts.changed_parts(still, shown) == []  # (an eye is shown at rest)
    hidden = Motion("hidden", 30, 60, opacity={"eye": Track([(0, 0), (60, 0)])})
    assert motion_parts.changed_parts(still, hidden) == ["eyes"]


def test_small_differences_and_a_shift_of_a_frame_are_no_change():
    def move(at, size):
        return Motion("m", 30, 60, bones={"head": BoneMotion(rotate=Track([(0, 0), (at, 0), (at + 8, size), (60, 0)]))})
    assert motion_parts.changed_parts(move(20, 10), move(21, 10)) == []
    assert motion_parts.changed_parts(move(20, 10), move(30, 10)) == ["head"]
    assert motion_parts.changed_parts(move(20, 10), move(20, 11.5)) == []
    assert motion_parts.changed_parts(move(20, 10), move(20, 14)) == ["head"]


def test_motions_of_other_lengths_are_compared_at_the_same_shares_of_their_length():
    def slow(frames):
        return Motion("m", 30, frames, bones={"head": BoneMotion(rotate=Track([(0, 0), (frames // 2, 10), (frames, 0)]))})
    assert motion_parts.changed_parts(slow(60), slow(90)) == []
    other = Motion("o", 30, 90, bones={"head": BoneMotion(rotate=Track([(0, 0), (30, 10), (90, 0)]))})
    assert motion_parts.changed_parts(slow(60), other) == ["head"]


def test_a_new_graphic_is_a_part_by_its_shapes_and_by_its_moves():
    angry = motions.angry()
    plain = _made(angry)
    with_flame = _made(angry, graphics=[flame()])
    assert motion_parts.changed_parts(plain, with_flame) == ["graphic:flame"]
    assert motion_parts.changed_parts(with_flame, with_flame) == []
    # the same shapes, another color: changed; the same graphic made again: not
    again = _made(angry, graphics=[flame()])
    assert motion_parts.changed_parts(with_flame, again) == []
    recolored = copy.deepcopy(again)
    recolored.graphics[0]["pieces"][0]["shapes"][0]["fill"] = "#FFFFFF"
    assert motion_parts.changed_parts(with_flame, recolored) == ["graphic:flame"]


def test_the_held_items_are_never_a_change():
    still = Motion("still", 30, 60)
    held = Motion("held", 30, 60, opacity={"held_R": Track([(0, 100), (20, 0), (40, 0), (60, 100)])})
    assert motion_parts.changed_parts(still, held) == []


def test_scope_groups_take_every_mark_and_graphic():
    assert motion_parts.in_scope("mark:anger", ["mark"]) and motion_parts.in_scope("graphic:flame", ["graphic:flame"])
    assert not motion_parts.in_scope("graphic:flame", ["mark", "mouth"])
    assert motion_parts.in_scope("graphic:flame", ["graphic"]) and motion_parts.in_scope("mouth", ["mouth"])
    assert not motion_parts.in_scope("mark:anger", ["graphic", "mark:zzz"]) and not motion_parts.in_scope("mouth", ["mark"])
