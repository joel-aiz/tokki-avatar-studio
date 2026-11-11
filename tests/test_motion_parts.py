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
             "thigh_L": "body", "shin_R": "body", "skin": "cheeks", "cry_mouth": "mouth",
             # (the drool is the mouth's effect)
             "drool": "mouth"}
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
              "tear_r1", "tear_r2", "dark_circles", "fear_shade", "gloom", "cold_sweat"}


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


def test_a_part_id_is_known_by_its_form():
    for part in (*motion_parts.FIXED, "mark:anger", "graphic:flame", "graphic:a1"):
        assert motion_parts.known(part) and motion_parts.known(part, groups=True)
    for group in motion_parts.GROUPS:   # (a group is a scope's id, not a part's)
        assert not motion_parts.known(group) and motion_parts.known(group, groups=True)
    for bad in ("toes", "mark:nope", "graphic:Flame", "graphic:", "graphic:" + "a" * 17, "mark:", "", None, 3,
                ["eyes"]):
        assert not motion_parts.known(bad) and not motion_parts.known(bad, groups=True)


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


def _layer(base, **layer):
    """A cleaned edit layer over a base (None: from rest, 60 frames), its face keys between rest at both ends."""
    frames = base.frames if base is not None else 60
    face = [{"frame": 4, "pose": {}}, *layer.pop("keys", []), {"frame": frames - 6, "pose": {}}]
    edit, fixes = motion_edit.clean_edit({"frames": frames, "face_span": [4, frames - 6], "keys": face, **layer}, base)
    assert fixes == [], fixes
    return edit


def _reverted(edit, part, previous, base):
    """revert_part's layer cleaned (as the server does) and built."""
    out, _ = motion_edit.clean_edit(motion_parts.revert_part(edit, part, previous, base), base)
    return out, motion_edit.build(out, base, "t")


def test_reverting_the_mouth_over_a_base_keeps_the_rest_of_the_new_face():
    angry = motions.angry()
    edit = _layer(angry, keys=[{"frame": 30, "pose": {"expr:joy": 0.8, "smile": 0.5}}], drop=["mouth"])
    assert motion_parts.changed_parts(angry, motion_edit.build(edit, angry, "t"))[:2] == ["eyes", "brows"]
    out, built = _reverted(edit, "mouth", None, angry)
    key = next(k for k in out["keys"] if k["frame"] == 30)
    assert key["pose"] == {f"expr:joy@{r}": 0.8 for r in ("eyes", "brows", "cheeks", "head", "skin")}
    assert "mouth" not in out["drop"]
    changed = motion_parts.changed_parts(angry, built)
    assert "mouth" not in changed and "eyes" in changed and "brows" in changed


def test_reverting_a_region_keeps_one_the_key_already_has():
    edit = _layer(None, keys=[{"frame": 30, "pose": {"expr:joy": 0.8, "expr:joy@head": 0.2}}])
    out = motion_parts.revert_part(edit, "cheeks", None, None)
    key = next(k for k in out["keys"] if k["frame"] == 30)
    # (the cheeks take the skin's color: no "@skin" when they go back)
    assert key["pose"] == {"expr:joy@eyes": 0.8, "expr:joy@brows": 0.8, "expr:joy@mouth": 0.8,
                           "expr:joy@head": 0.2}


def test_reverting_the_mouth_from_a_draft_takes_the_drafts_mouth():
    previous = _layer(None, keys=[{"frame": 24, "pose": {"smile": 0.6, "gaze_x": 0.5}}])
    edit = _layer(None, keys=[{"frame": 30, "pose": {"expr:joy": 0.8, "smile": 0.2}},
                              {"frame": 40, "pose": {"expr:joy": 0.6}}])
    before = motion_edit.build(previous, None, "t")
    out, built = _reverted(edit, "mouth", previous, None)
    changed = motion_parts.changed_parts(before, built)
    assert "mouth" not in changed and "eyes" in changed and "brows" in changed
    # (the draft's keys' frames as the draft has them, the new face's there as it is between its keys)
    at = {k["frame"]: k["pose"] for k in out["keys"]}
    assert at[24]["smile"] == 0.6 and "gaze_x" not in at[24]
    assert at[30]["expr:joy@eyes"] == 0.8 and "smile" in at[30]
    new = motion_edit.build(edit, None, "t")
    assert "mouth" in motion_parts.changed_parts(new, built)
    assert [p for p in motion_parts.changed_parts(new, built) if p != "mouth"] == []


def test_reverting_the_eyes_takes_the_eye_effects_and_the_mouth_the_drool():
    angry = motions.angry()
    previous = _layer(angry, effects=[{"name": "welling", "from": 10, "to": 40}, {"name": "drool", "from": 10, "to": 40}])
    edit = _layer(angry, effects=[{"name": "dark_circles", "from": 12, "to": 44}])
    out = motion_parts.revert_part(edit, "eyes", previous, angry)
    assert [e["name"] for e in out["effects"]] == ["welling"]
    out = motion_parts.revert_part(edit, "mouth", previous, angry)
    assert [e["name"] for e in out["effects"]] == ["dark_circles", "drool"]
    out = motion_parts.revert_part(previous, "eyes", None, angry)
    assert [e["name"] for e in out["effects"]] == ["drool"]
    out, built = _reverted(previous, "mouth", None, angry)
    assert [e["name"] for e in out["effects"]] == ["welling"]
    assert "mouth" not in motion_parts.changed_parts(angry, built)


def test_reverting_an_arm_the_body_and_a_mark():
    angry = motions.angry()
    previous = _layer(angry, arms=[{"frame": 30, "fore_L": 20}], marks=[{"name": "exclaim", "frame": 10}])
    edit = _layer(angry, arms=[{"frame": 24, "fore_L": 30, "fore_R": 25}], gestures=[{"name": "nod", "frame": 0}],
                  marks=[{"name": "exclaim", "frame": 5}, {"name": "sweat", "frame": 8}])
    before = motion_edit.build(previous, angry, "t")
    _, built = _reverted(edit, "arm_L", previous, angry)
    changed = motion_parts.changed_parts(before, built)
    assert "arm_L" not in changed and "arm_R" in changed
    _, built = _reverted(edit, "arm_R", None, angry)
    changed = motion_parts.changed_parts(angry, built)
    assert "arm_R" not in changed and "arm_L" in changed
    out, built = _reverted(edit, "body", None, angry)
    assert out["gestures"] == [] and "body" not in motion_parts.changed_parts(angry, built)
    out = motion_parts.revert_part(edit, "mark:exclaim", previous, angry)
    assert out["marks"] == [{"name": "sweat", "frame": 8}, {"name": "exclaim", "frame": 10}]
    out = motion_parts.revert_part(edit, "mark:sweat", None, angry)
    assert out["marks"] == [{"name": "exclaim", "frame": 5}]


def test_reverting_a_graphic_from_a_draft_takes_the_draft_graphic():
    previous = _layer(None, graphics=[flame()])
    moved = {**flame(), "anchor": "forehead"}
    spark = {**flame(), "name": "spark"}
    edit = _layer(None, graphics=[moved, spark])
    out = motion_parts.revert_part(edit, "graphic:flame", previous, None)
    assert [(g["name"], g["anchor"]) for g in out["graphics"]] == [("spark", "top"), ("flame", "top")]
    assert next(g for g in out["graphics"] if g["name"] == "flame") == previous["graphics"][0]
    out = motion_parts.revert_part(edit, "graphic:spark", previous, None)
    assert [g["name"] for g in out["graphics"]] == ["flame"]
    _, built = _reverted(edit, "graphic:flame", previous, None)
    assert motion_parts.changed_parts(motion_edit.build(previous, None, "t"), built) == ["graphic:spark"]


def test_reverting_over_a_base_gives_back_what_was_dropped():
    angry = motions.angry()
    edit = _layer(angry, drop=["mouth", "brows", "skin"])
    out = motion_parts.revert_part(edit, "brows", None, angry)
    assert out["drop"] == ["mouth", "skin"]
    assert motion_parts.revert_part(edit, "cheeks", None, angry)["drop"] == ["mouth", "brows"]


def test_a_gesture_alone_changes_the_body_alone_and_the_body_puts_it_back():
    # (a gesture turns the head and the arms too; those are the gesture's, put back with the body: not the head's)
    angry = motions.angry()
    plain = _layer(angry)
    for name in ("nod", "wave", "hop", "shake", "sway"):
        edit = _layer(angry, gestures=[{"frame": 0, "name":name}])
        built = motion_edit.build(edit, angry, "t")
        assert motion_parts.edit_changed_parts(angry, built, edit, None, angry) == ["body"], name
        drafted = motion_edit.build(plain, angry, "t")
        assert motion_parts.edit_changed_parts(drafted, built, edit, plain, angry) == ["body"], name
        out, back = _reverted(edit, "body", None, angry)
        assert motion_parts.edit_changed_parts(angry, back, out, None, angry) == [], name
    # the same gesture in both and a head key: the head alone; another gesture: the body too
    nodded = _layer(angry, gestures=[{"frame": 0, "name":"nod"}])
    turned = _layer(angry, gestures=[{"frame": 0, "name":"nod"}], keys=[{"frame": 30, "pose": {"head_turn": 0.8}}])
    before, after = motion_edit.build(nodded, angry, "t"), motion_edit.build(turned, angry, "t")
    assert motion_parts.edit_changed_parts(before, after, turned, nodded, angry) == ["head"]
    out, back = _reverted(turned, "head", nodded, angry)
    assert motion_parts.edit_changed_parts(before, back, out, nodded, angry) == []
    hopped = _layer(angry, gestures=[{"frame": 0, "name":"hop"}])
    assert motion_parts.edit_changed_parts(before, motion_edit.build(hopped, angry, "t"), hopped, nodded, angry) == \
        ["body"]


def test_a_layer_with_no_gestures_is_compared_as_its_tracks():
    angry = motions.angry()
    edit = _layer(angry, keys=[{"frame": 20, "pose": {"smile": 0.8}}], marks=[{"name": "exclaim", "frame": 10}])
    built = motion_edit.build(edit, angry, "t")
    assert motion_parts.edit_changed_parts(angry, built, edit, None, angry) == \
        motion_parts.changed_parts(angry, built) == ["mouth", "mark:exclaim"]


def test_the_brows_looks_on_the_lids_are_the_brows():
    # (a face that shows the brows' looks on its lids has lid shapes under the brows' names, the lids shown for them)
    angry = motions.angry()
    for base in (None, angry):
        rest = motion_edit.build(_layer(base), base, "t")
        browed = motion_edit.build(_layer(base, keys=[{"frame": 30, "pose": {"brow_angry": 0.8}}]), base, "t")
        assert motion_parts.changed_parts(rest, browed) == ["brows"], base
    assert motion_parts.part_of_key(("lids", "morph", "brow_sad")) == "brows"
    assert motion_parts.part_of_key(("lids", "morph", "sad")) == "eyes"
    assert motion_parts.part_of_key(("lids", "opacity", "")) == "eyes"
    assert motion_parts.part_of_key(("lids", "opacity", ""), lids_for_brows=True) == "brows"
    # the eyes of a feeling put back: its brows (on the lids too) are left, the eyes are not changed
    sad = _layer(None, keys=[{"frame": 30, "pose": {"expr:sad": 0.8}}])
    rest = motion_edit.build(_layer(None), None, "t")
    assert "eyes" in motion_parts.changed_parts(rest, motion_edit.build(sad, None, "t"))
    _, built = _reverted(sad, "eyes", None, None)
    changed = motion_parts.changed_parts(rest, built)
    assert "eyes" not in changed and "brows" in changed
    _, built = _reverted(sad, "brows", None, None)
    assert "brows" not in motion_parts.changed_parts(rest, built)


def test_scope_groups_take_every_mark_and_graphic():
    assert motion_parts.in_scope("mark:anger", ["mark"]) and motion_parts.in_scope("graphic:flame", ["graphic:flame"])
    assert not motion_parts.in_scope("graphic:flame", ["mark", "mouth"])
    assert motion_parts.in_scope("graphic:flame", ["graphic"]) and motion_parts.in_scope("mouth", ["mouth"])
    assert not motion_parts.in_scope("mark:anger", ["graphic", "mark:zzz"]) and not motion_parts.in_scope("mouth", ["mark"])
