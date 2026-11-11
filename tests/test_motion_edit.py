import copy
import json
from pathlib import Path

import pytest

import catalog_rig
import fragments
import motion_ai
import motion_edit
import motion_graphics
import motion_style
from motion_graphics_samples import flame, from_rest, wire

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "catalog" / "motion_create_examples.json"


def test_the_examples_build_clean():  # catalog/motion_create_examples.json: 처음부터 2개(배고픔, 끄덕이며 반가움), 베이스 2개(cry + 웃는 입, angry + 불꽃 그림)
    for ex in json.loads(EXAMPLES.read_text())["examples"]:
        base = catalog_rig.all_motions()[ex["base"]] if ex.get("base") else None
        edit, fixes = motion_edit.clean_edit(ex["edit"], base)
        assert fixes == [], ex["id"]
        m = motion_edit.build(edit, base, "u_" + ex["id"])
        assert m.frames == edit["frames"] and m.face_span == tuple(edit["face_span"])


def test_a_feeling_may_be_keyed_on_one_region():
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [4, 54], "keys": [
        {"frame": 4, "pose": {}}, {"frame": 20, "pose": {"expr:angry@mouth": 0.7, "expr:angry@eyes": 0.4}},
        {"frame": 54, "pose": {}}]}, None)
    assert edit["keys"][1]["pose"] == {"expr:angry@mouth": 0.7, "expr:angry@eyes": 0.4} and not fixes
    with pytest.raises(ValueError, match="모르는 채널"):
        motion_edit.clean_edit({"frames": 60, "face_span": [4, 54], "keys": [
            {"frame": 20, "pose": {"expr:angry@toes": 1}}]}, None)
    with pytest.raises(ValueError, match="모르는 채널"):  # (the lips are the acting's, not the AI's)
        motion_edit.clean_edit({"frames": 60, "face_span": [4, 54], "keys": [
            {"frame": 20, "pose": {"expr:angry@lips": 1}}]}, None)
    with pytest.raises(ValueError, match="모르는 채널"):
        motion_edit.clean_edit({"frames": 60, "face_span": [4, 54], "keys": [
            {"frame": 20, "pose": {"expr:nothing@eyes": 1}}]}, None)
    # (the skin: only as revert_part writes it, never offered to the AI)
    edit, _ = motion_edit.clean_edit({"frames": 60, "face_span": [4, 54], "keys": [
        {"frame": 20, "pose": {"expr:angry@skin": 0.5}}]}, None)
    assert edit["keys"][1]["pose"] == {"expr:angry@skin": 0.5}
    vocab = motion_edit.vocabulary()
    assert vocab["regions"] == ["eyes", "brows", "mouth", "cheeks", "head"]
    assert "expr:<feeling>@<region>" in motion_ai.system_text()


def test_the_ends_are_forced_to_rest():
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [8, 50],
                                          "keys": [{"frame": 0, "pose": {"smile": 1}}, {"frame": 60, "pose": {"smile": 1}}]}, None)
    assert edit["keys"][0]["pose"] == {} and edit["keys"][-1]["pose"] == {} and len(fixes) == 2


def test_unknown_names_are_named():
    with pytest.raises(ValueError, match="smiel"):
        motion_edit.clean_edit({"frames": 60, "face_span": [8, 50], "keys": [{"frame": 30, "pose": {"smiel": 1}}]}, None)


def test_a_base_keeps_its_length():
    cry = catalog_rig.all_motions()["cry"]
    edit, fixes = motion_edit.clean_edit({"frames": 30, "face_span": [5, 25], "keys": []}, cry)
    assert edit["frames"] == cry.frames and fixes


def test_a_base_keeps_what_is_not_dropped():
    cry = catalog_rig.all_motions()["cry"]
    tears = [p for p in cry.opacity if p.startswith("tear")]
    edit, _ = motion_edit.clean_edit({"frames": cry.frames, "face_span": list(cry.face_span), "drop": ["mouth"],
                                      "keys": [{"frame": 20, "pose": {"smile": 0.8}}]}, cry)
    m = motion_edit.build(edit, cry, "u_sad_smile")
    assert tears and all(p in m.opacity for p in tears)
    assert "smile" in m.morphs["mouth"] and not any(t in m.morphs["mouth"] for t in cry.morphs.get("mouth", {}) if t != "smile")


def test_a_drop_as_the_base_summary_writes_it_is_read_as_the_bare_name():  # motion_ai.base_summary의 줄 머리 그대로
    cry = catalog_rig.all_motions()["cry"]
    edit, fixes = motion_edit.clean_edit({"frames": cry.frames, "face_span": list(cry.face_span), "keys": [],
                                          "drop": ["bone head", "shapes of mouth", "- opacity of welling: 0..100",
                                                   "tint cry_mouth", "mouth"]}, cry)
    assert edit["drop"] == ["head", "mouth", "welling", "cry_mouth"]
    assert len(fixes) == 4 and all("drop" in f for f in fixes)


def test_a_drop_the_base_has_not_is_left_out_and_said_not_refused():  # 이미 돈이 든 답: 빼고 「고친 곳」에 적는다
    cry = catalog_rig.all_motions()["cry"]
    edit, fixes = motion_edit.clean_edit({"frames": cry.frames, "face_span": list(cry.face_span), "keys": [],
                                          "drop": ["mouth", "bone tail9"]}, cry)
    assert edit["drop"] == ["mouth"] and any("tail9" in f for f in fixes)
    with pytest.raises(ValueError, match="drop"):
        motion_edit.clean_edit({"frames": cry.frames, "face_span": list(cry.face_span), "drop": [{"name": "mouth"}]}, cry)


def test_a_pose_as_a_list_cleans_as_a_pose_as_an_object():  # the wire form (EDIT_SCHEMA) and the internal one
    keys = lambda pose: {"frames": 60, "face_span": [8, 50], "keys": [{"frame": 30, "pose": pose}]}  # noqa: E731
    listed, fixes_l = motion_edit.clean_edit(keys([{"name": "smile", "value": 0.6}, {"name": "expr:joy", "value": 2}]),
                                             None)
    named, fixes_n = motion_edit.clean_edit(keys({"smile": 0.6, "expr:joy": 2}), None)
    at_30 = next(k for k in named["keys"] if k["frame"] == 30)  # (a rest key goes before it: _rest_ends)
    assert listed == named and fixes_l == fixes_n and at_30["pose"] == {"smile": 0.6, "expr:joy": 1.0}
    assert motion_edit.EDIT_SCHEMA["properties"]["keys"]["items"]["properties"]["pose"]["type"] == "array"
    with pytest.raises(ValueError, match="smile"):
        motion_edit.clean_edit(keys([{"name": "smile", "value": 0.6}, {"name": "smile", "value": 0.2}]), None)


def _rest_off(m, f, base=None, drop=()):
    """The tracks of m off rest at frame f: (track, value). A base's own tracks (not dropped) are as the base has them
    there (cry's hidden drops rest at a tenth of their size); the held items' rest shown, as the motions lay them."""
    import numpy as np

    import face_channels
    import motion_data
    own = {k: t for k, t in motion_data._tracks(base).items() if k[1] not in drop} if base is not None else {}
    off = []
    for k, t in motion_data._tracks(m).items():
        if k[0] == "opacity" and k[1].startswith("held_"):
            continue
        if k in own:
            rest = own[k].value(f)
        elif k[0] == "bone":
            rest = {"translate": 0.0, "rotate": 0.0, "scale": 100.0}[k[2]]
        elif k[0] == "opacity":
            rest = face_channels.rest_opacity(k[1])
        else:
            rest = 0.0
        if not np.allclose(t.value(f), rest, rtol=0, atol=1e-6):
            off.append((k, np.round(t.value(f), 3).tolist()))
    return off


def test_a_built_motion_is_at_rest_at_both_ends(monkeypatch):  # the motions' rule: rest at frame 0 and at the last frame
    _never_cut_by_conform(monkeypatch)
    edits =[(ex["id"], ex["edit"], catalog_rig.all_motions()[ex["base"]] if ex.get("base") else None)
             for ex in json.loads(EXAMPLES.read_text())["examples"]]
    edits.append(("everything", {  # an effect, a mark ending on the last frame, gestures and folded arms
        "frames": 90, "face_span": [8, 80],
        "keys": [{"frame": 8, "pose": []},
                 {"frame": 40, "pose": [{"name": "smile", "value": 0.5}, {"name": "expr:shy", "value": 0.6}]},
                 {"frame": 80, "pose": []}],
        "arms": [{"frame": 20, "fore_L": -50, "fore_R": 60}, {"frame": 60, "fore_L": -50, "fore_R": 60}],
        "marks": [{"name": "exclaim", "frame": 10}, {"name": "zzz", "frame": 28}],
        "effects": [{"name": "heart_eyes", "from": 10, "to": 70}, {"name": "welling", "from": 5, "to": 85},
                    {"name": "tears", "from": 20, "to": 80}],
        "gestures": [{"name": "celebrate", "frame": 0}, {"name": "nod", "frame": 10}]}, None))
    # (a wave over celebrate would raise the right forearm past its joint: one wave alone, which a suit sways)
    edits.append(("waving", {"frames": 90, "face_span": [8, 80], "keys": [],
                             "gestures": [{"name": "wave", "frame": 10}]}, None))
    for name, raw, base in edits:
        edit, fixes = motion_edit.clean_edit(raw, base)
        assert fixes == [], name
        for motion_type in ("human", "suit"):
            m = motion_edit.build(edit, base, "u_" + name, motion_type)
            for f in (0, m.frames):
                assert _rest_off(m, f, base, edit["drop"]) == [], (name, motion_type, f)


def test_arms_out_of_range_are_cut_and_said():
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [8, 50],
                                          "arms": [{"frame": 30, "upper_L": 0, "fore_L": 0, "upper_R": 0, "fore_R": 999}]}, None)
    assert edit["arms"][0]["fore_R"] < 999 and fixes


def _never_cut_by_conform(monkeypatch):
    """joint_rules.conform as build calls it, failing when it would cut anything: clean_edit keeps every limb (the
    base's, the gestures' and the arm keys' together) within the joints, and says what it cut."""
    from types import SimpleNamespace

    import joint_rules

    def strict(m):
        out = joint_rules.conform(m)
        cut = [b for b in out.bones if out.bones[b] is not m.bones.get(b)]
        assert out is m, f"conform cut {cut} silently"
        return out
    # (motion_edit's own: the code motions conform their keys as they are made, which is theirs to do)
    monkeypatch.setattr(motion_edit, "joint_rules", SimpleNamespace(**{**vars(joint_rules), "conform": strict}))


def test_arms_over_a_base_are_cut_within_the_joint_and_said(monkeypatch):
    """think folds the right forearm to 160° (the joint's end): the arm keys added on top are cut so the sum stays
    within it, and said; build never leaves it to conform's silent cut."""
    _never_cut_by_conform(monkeypatch)
    think = catalog_rig.all_motions()["think"]
    raw = {"frames": 90, "face_span": [10, 78], "keys": [],
           "arms": [{"frame": 40, "fore_R": 100}, {"frame": 60, "fore_R": 100}, {"frame": 70, "fore_L": -60}]}
    edit, fixes = motion_edit.clean_edit(raw, think)
    assert any("팔 40프레임 fore_R" in f and "베이스" in f for f in fixes), fixes
    assert edit["arms"][0]["fore_R"] < 100
    assert motion_edit.clean_edit(edit, think) == (edit, [])  # (cleaned once: clean)
    m = motion_edit.build(edit, think, "u_think_more")
    lo, hi = motion_edit.joint_rules.ELBOW["R"]
    assert all(lo <= float(m.bones["forearm_R"].rotate.value(f)) <= hi for f in range(m.frames + 1))


def test_a_gesture_over_the_same_limbs_of_the_base_is_left_out_and_said(monkeypatch):
    """hop's legs over hop's legs would open the thighs to 32° (the hip's end is 20°): the gesture is left out and
    said; the arms of a gesture are counted against the arm keys too."""
    _never_cut_by_conform(monkeypatch)
    hop = catalog_rig.all_motions()["hop"]
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [8, 46], "keys": [],
                                          "gestures": [{"name": "hop", "frame": 0}]}, hop)
    assert edit["gestures"] == [] and any("몸짓 hop" in f for f in fixes), fixes
    motion_edit.build(edit, hop, "u_hop_hop")
    # from rest: wave raises the right forearm to -150° (the joint's end), so an arm key there is cut
    edit, fixes = motion_edit.clean_edit({"frames": 90, "face_span": [8, 80], "keys": [],
                                          "gestures": [{"name": "wave", "frame": 10}],
                                          "arms": [{"frame": 30, "fore_R": -60}, {"frame": 50, "fore_R": -60}]}, None)
    assert [g["name"] for g in edit["gestures"]] == ["wave"] and edit["arms"][0]["fore_R"] > -60
    assert any("팔 30프레임 fore_R" in f for f in fixes), fixes
    motion_edit.build(edit, None, "u_wave_more")


def test_fixable_effects_and_clips_are_cut_and_said_not_refused():
    """The AI's answer is paid for: what can be fixed is fixed and said (an effect past the motion's end, one with
    nothing left of it, one over another it cannot be shown with, a mark longer than the base), and only names it
    does not know fail the job."""
    cry = catalog_rig.all_motions()["cry"]
    edit, fixes = motion_edit.clean_edit({
        "frames": 120, "face_span": [8, 110], "keys": [],
        "effects": [{"name": "heart_eyes", "from": 10, "to": 60}, {"name": "spiral_eyes", "from": 40, "to": 90},
                    {"name": "tears", "from": 200, "to": 260}, {"name": "welling", "from": 50, "to": 50},
                    {"name": "heart_eyes", "from": 50, "to": 70}, {"name": "dark_circles", "from": 30, "to": 400}]},
        cry)
    assert edit["effects"] == [{"name": "heart_eyes", "from": 10, "to": 60},
                               {"name": "dark_circles", "from": 30, "to": 120}], edit["effects"]
    for said in ("spiral_eyes", "tears", "welling", "heart_eyes 50", "dark_circles to"):
        assert any(said in f for f in fixes), (said, fixes)
    assert motion_edit.clean_edit(edit, cry) == (edit, [])

    nod = catalog_rig.all_motions()["nod"]  # 60 frames: stars (78) cannot play in it
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [6, 44], "keys": [],
                                          "marks": [{"name": "stars", "frame": 0}, {"name": "sigh", "frame": 20}],
                                          "gestures": [{"name": "look_around", "frame": 0}]}, nod)
    assert edit["marks"] == [{"name": "sigh", "frame": 20}] and edit["gestures"] == []
    assert any("stars" in f for f in fixes) and any("look_around" in f for f in fixes), fixes
    with pytest.raises(ValueError, match="no_such_mark"):
        motion_edit.clean_edit({"frames": 60, "face_span": [6, 44], "keys": [],
                                "marks": [{"name": "no_such_mark", "frame": 0}]}, nod)


def test_the_face_span_covers_every_key_off_rest():
    """face_span dims the glasses over the eyes (fragments.eye_cover_opacity): a face key outside it would show
    through them. It is widened to the keys and said."""
    edit, fixes = motion_edit.clean_edit({"frames": 120, "face_span": [40, 50], "keys": [
        {"frame": 5, "pose": []}, {"frame": 10, "pose": {"smile": 1}}, {"frame": 80, "pose": {"smile": 1}},
        {"frame": 90, "pose": []}]}, None)
    assert edit["face_span"] == [5, 90] and any("face_span" in f for f in fixes), fixes
    assert motion_edit.clean_edit(edit, None) == (edit, [])
    # a face that would leave rest on frame 1 (no rest key before its first pose) is kept at rest over the existing
    # motions' shortest in and out, and the span covers what is left
    r = motion_style.style_ranges()
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [8, 50],
                                          "keys": [{"frame": 20, "pose": {"smile": 0.5}}]}, None)
    assert edit["face_span"] == [r["in"], 60 - r["out"]], edit["face_span"]
    assert motion_edit.clean_edit(edit, None) == (edit, [])


def _eye_cover(m):
    """(the frame the glasses are fully dimmed from, the frame they are back from) of a built motion."""
    keys = fragments.eye_cover_opacity(m.face_span, m.frames)["k"]
    low = fragments.EYE_COVER_FADE["opacity"]
    dim = [k["t"] for k in keys if k["s"] == [low]]
    assert keys[0]["t"] == 0 and keys[0]["s"] == [100] and keys[-1]["t"] == m.frames and keys[-1]["s"] == [100], keys
    return dim[0], dim[-1]


def test_the_glasses_dim_in_and_out_over_as_many_frames_as_the_existing_motions():
    """A face off rest from frame 1 (no rest key before its first pose) widened face_span to [0, length]: the glasses
    over the eyes (fragments.eye_cover_opacity) were dim the whole motion and jumped 100 → 10 at its first frame and
    back at its last. The face now stays at rest over the existing motions' shortest in and out, so the glasses fade
    over as many frames as in those, and no style warning on in or out is left."""
    r = motion_style.style_ranges()
    for keys in ([{"frame": 20, "pose": {"smile": 0.5}}],
                 [{"frame": 10, "pose": {"smile": 0.6}}, {"frame": 50, "pose": {"smile": 0.6}}],
                 [{"frame": 2, "pose": {"smile": 0.6}}, {"frame": 58, "pose": {"frown": 0.4}}]):
        edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [8, 50], "keys": keys}, None)
        assert any(f"처음 {r['in']}프레임" in f for f in fixes) and any(f"끝 {r['out']}프레임" in f for f in fixes), fixes
        m = motion_edit.build(edit, None, "u_glasses")
        on, off = _eye_cover(m)
        assert on >= r["in"] and m.frames - off >= r["out"], (on, off)
        assert not [w for w in motion_style.style_warnings(m) if "들어감" in w or "돌아옴" in w]


def test_a_face_already_at_rest_over_the_lead_in_is_left_as_it_is():
    """A face that leaves rest late enough (a rest key before its first pose, as the examples have) is not moved."""
    edit = {"frames": 60, "face_span": [8, 50], "keys": [{"frame": 8, "pose": []}, {"frame": 20, "pose": {"smile": 0.5}},
                                                          {"frame": 40, "pose": {"smile": 0.5}}, {"frame": 50, "pose": []}]}
    cleaned, fixes = motion_edit.clean_edit(edit, None)
    assert fixes == [] and [k["frame"] for k in cleaned["keys"]] == [8, 20, 40, 50]


def test_a_motion_from_rest_is_at_most_as_long_as_the_longest_code_motion():
    """The accessories' stored tracks are as long as the longest code motion (120): a longer motion from rest would
    play past them once saved. A base keeps its own length."""
    import motions
    longest = max(make().frames for make in motions.ALL)
    assert motion_edit.FRAMES[1] == longest == 120
    edit, fixes = motion_edit.clean_edit({"frames": 240, "face_span": [8, 230], "keys": []}, None)
    assert edit["frames"] == 120 and any("길이: 240 → 120" in f for f in fixes), fixes
    assert motion_edit.vocabulary()["frames"]["max"] == 120


# ---- graphics (모션 만들기 2단계: AI가 그린 새 그림)

def _flame_motion(name="u_b"):
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    return motion_edit.build(edit, None, name)


def test_a_graphic_is_built_as_tracks_and_kept_on_the_motion():
    edit, fixes = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    assert fixes == [] and motion_edit.clean_edit(edit, None) == (edit, [])  # (cleaned once: clean)
    m = motion_edit.build(edit, None, "u_t")
    assert m.graphics == motion_graphics.defs(edit["graphics"])
    assert "g_flame_0" in m.opacity and "g_flame_0" in m.bones
    assert m.opacity["g_flame_0"].value(0) == 0 and m.opacity["g_flame_0"].value(60) == 0
    # the keys eased frame by frame: moved in r of the reference face, turned in degrees, sized in %
    r = motion_graphics.reference()["r"]
    for i, piece in enumerate(edit["graphics"][0]["pieces"]):
        part = motion_graphics.part_name("flame", i)
        bm = m.bones[part]
        for f in range(1, 60):
            v = motion_graphics.values_at(piece["keys"], f)
            assert float(m.opacity[part].value(f)) == pytest.approx(v["show"])
            assert bm.translate.value(f).tolist() == pytest.approx([v["x"] * r, v["y"] * r])
            assert float(bm.rotate.value(f)) == pytest.approx(v["rotate"])
            assert bm.scale.value(f).tolist() == pytest.approx([v["scale"], v["scale"]])


def test_a_graphic_is_at_rest_at_both_ends():  # the motions' rule: rest at frame 0 and at the last frame
    m = _flame_motion()
    for f in (0, m.frames):
        assert _rest_off(m, f) == [], f


def test_the_wire_form_builds_as_the_loose_one():  # GRAPHICS_SCHEMA의 모양(모든 필드)과 느슨한 모양
    loose, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    wired, fixes = motion_edit.clean_edit({**from_rest(60), "graphics": [wire(flame())]}, None)
    assert wired == loose and fixes == []
    assert motion_edit.EDIT_SCHEMA["properties"]["graphics"] == motion_graphics.GRAPHICS_SCHEMA
    assert "graphics" not in motion_edit.EDIT_SCHEMA["required"]


def test_a_base_s_graphics_are_kept_unless_dropped():
    base = _flame_motion()
    kept = motion_edit.build(motion_edit.clean_edit({"keys": []}, base)[0], base, "u_k")
    assert kept.graphics == base.graphics and "g_flame_0" in kept.opacity
    edit, fixes = motion_edit.clean_edit({"keys": [], "drop": ["g_flame_1"]}, base)
    gone = motion_edit.build(edit, base, "u_g")
    assert gone.graphics is None and "g_flame_0" not in gone.opacity and edit["drop"] == ["flame"] and fixes
    assert not [p for p in (*gone.opacity, *gone.bones) if p.startswith("g_")]
    for said in ("flame", "- graphic flame (top, 2 pieces): may go in \"drop\""):  # (as the base summary writes it)
        edit, _ = motion_edit.clean_edit({"keys": [], "drop": [said]}, base)
        assert edit["drop"] == ["flame"], said


def test_a_base_s_graphic_plays_as_it_did():
    import motion_data
    base = _flame_motion()
    kept = motion_edit.build(motion_edit.clean_edit({"keys": []}, base)[0], base, "u_k")
    tracks = {k: t for k, t in motion_data._tracks(kept).items() if k[1].startswith("g_")}
    want = {k: t for k, t in motion_data._tracks(base).items() if k[1].startswith("g_")}
    assert tracks.keys() == want.keys()
    for k, t in tracks.items():
        for f in range(base.frames + 1):
            assert t.value(f).tolist() == pytest.approx(want[k].value(f).tolist()), (k, f)


def test_a_graphic_named_as_the_base_s_is_renamed_and_both_are_kept():
    base = _flame_motion()
    edit, fixes = motion_edit.clean_edit({"keys": [], "graphics": [flame()]}, base)
    assert [g["name"] for g in edit["graphics"]] == ["flame2"] and any("flame2" in f for f in fixes), fixes
    assert motion_edit.clean_edit(edit, base) == (edit, [])
    m = motion_edit.build(edit, base, "u_two")
    assert [g["name"] for g in m.graphics] == ["flame", "flame2"]
    assert "g_flame_0" in m.opacity and "g_flame2_0" in m.opacity
    # dropped, its name is free again
    edit, fixes = motion_edit.clean_edit({"keys": [], "drop": ["flame"], "graphics": [flame()]}, base)
    assert [g["name"] for g in edit["graphics"]] == ["flame"]
    m = motion_edit.build(edit, base, "u_new")
    assert m.graphics == motion_graphics.defs(edit["graphics"])


def test_an_edit_without_graphics_builds_the_same_motion_as_before():
    for ex in (e for e in motion_ai._examples() if not e["edit"].get("graphics")):  # (그림 없는 예시들)
        base = catalog_rig.all_motions().get(ex["base"]) if ex["base"] else None
        edit, _ = motion_edit.clean_edit(copy.deepcopy(ex["edit"]), base)
        m = motion_edit.build(edit, base, "u_x")
        assert m.graphics is None and edit["graphics"] == []
        old = dict(edit)
        del old["graphics"]  # (a draft kept before graphics: its edit has no such field)
        assert fragments.motion_hash(motion_edit.build(old, base, "u_x")) == fragments.motion_hash(m)


# ---- reasons: why a part outside the brief's scope was changed too

def _with_reasons(reasons):
    return {"frames": 60, "face_span": [8, 50], "keys": [], "reasons": reasons}


def test_reasons_are_kept_for_known_parts_only():
    edit, fixes = motion_edit.clean_edit(_with_reasons([{"part": "eyes", "why": "불꽃에 맞춰 찡그림"},
                                                        {"part": "toes", "why": "x"}]), None)
    assert edit["reasons"] == [{"part": "eyes", "why": "불꽃에 맞춰 찡그림"}] and any("toes" in f for f in fixes)


def test_reasons_are_optional_and_kept_empty():
    assert "reasons" in motion_edit.EDIT_SCHEMA["properties"]
    assert "reasons" not in motion_edit.EDIT_SCHEMA["required"]
    edit, fixes = motion_edit.clean_edit(from_rest(60), None)
    assert edit["reasons"] == [] and fixes == []


def test_a_reason_is_for_one_part_a_mark_or_a_graphic_not_a_group():
    kept = [{"part": p, "why": "이어지려고"} for p in ("mouth", "arm_L", "body", "mark:sigh", "graphic:flame")]
    edit, fixes = motion_edit.clean_edit(_with_reasons(kept), None)
    assert edit["reasons"] == kept and fixes == []
    edit, fixes = motion_edit.clean_edit(_with_reasons([{"part": "mark", "why": "x"}, {"part": "mark:nope", "why": "x"},
                                                        {"part": "graphic:Bad!", "why": "x"}]), None)
    assert edit["reasons"] == [] and len(fixes) == 3


def test_a_reason_is_cut_to_200_characters_and_said():
    edit, fixes = motion_edit.clean_edit(_with_reasons([{"part": "head", "why": "가" * 250}]), None)
    assert edit["reasons"] == [{"part": "head", "why": "가" * 200}] and any("250" in f and "200" in f for f in fixes)
    edit, fixes = motion_edit.clean_edit(_with_reasons([{"part": "head", "why": "가" * 200}]), None)
    assert edit["reasons"][0]["why"] == "가" * 200 and fixes == []


def test_a_part_with_two_reasons_keeps_the_first_and_the_text_stays_on_one_line():
    edit, fixes = motion_edit.clean_edit(_with_reasons([{"part": "head", "why": "첫째\n줄"},
                                                        {"part": "head", "why": "둘째"}]), None)
    assert edit["reasons"] == [{"part": "head", "why": "첫째 줄"}] and any("head" in f for f in fixes)


@pytest.mark.parametrize("reasons", ["eyes", [{"part": "eyes"}], [{"part": "eyes", "why": 3}],
                                     [{"part": "eyes", "why": "x", "extra": 1}], ["eyes"], [{"part": 3, "why": "x"}]])
def test_reasons_of_the_wrong_form_are_refused(reasons):
    with pytest.raises(ValueError, match="^reasons"):
        motion_edit.clean_edit(_with_reasons(reasons), None)


def test_reasons_do_not_change_the_motion_built():
    plain, _ = motion_edit.clean_edit(from_rest(60), None)
    said, _ = motion_edit.clean_edit({**from_rest(60), "reasons": [{"part": "eyes", "why": "x"}]}, None)
    assert fragments.motion_hash(motion_edit.build(said, None, "u_x")) == \
        fragments.motion_hash(motion_edit.build(plain, None, "u_x"))
