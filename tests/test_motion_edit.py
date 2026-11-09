import json
from pathlib import Path

import pytest

import catalog_rig
import motion_edit

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "catalog" / "motion_create_examples.json"


def test_the_examples_build_clean():  # catalog/motion_create_examples.json: 처음부터 2개(배고픔, 끄덕이며 반가움), 베이스 1개(cry + 웃는 입)
    for ex in json.loads(EXAMPLES.read_text())["examples"]:
        base = catalog_rig.all_motions()[ex["base"]] if ex.get("base") else None
        edit, fixes = motion_edit.clean_edit(ex["edit"], base)
        assert fixes == [], ex["id"]
        m = motion_edit.build(edit, base, "u_" + ex["id"])
        assert m.frames == edit["frames"] and m.face_span == tuple(edit["face_span"])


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


def test_a_pose_as_a_list_cleans_as_a_pose_as_an_object():  # the wire form (EDIT_SCHEMA) and the internal one
    keys = lambda pose: {"frames": 60, "face_span": [8, 50], "keys": [{"frame": 30, "pose": pose}]}  # noqa: E731
    listed, fixes_l = motion_edit.clean_edit(keys([{"name": "smile", "value": 0.6}, {"name": "expr:joy", "value": 2}]),
                                             None)
    named, fixes_n = motion_edit.clean_edit(keys({"smile": 0.6, "expr:joy": 2}), None)
    assert listed == named and fixes_l == fixes_n and named["keys"][0]["pose"] == {"smile": 0.6, "expr:joy": 1.0}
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


def test_a_built_motion_is_at_rest_at_both_ends():  # the motions' rule: rest at frame 0 and at the last frame
    edits = [(ex["id"], ex["edit"], catalog_rig.all_motions()[ex["base"]] if ex.get("base") else None)
             for ex in json.loads(EXAMPLES.read_text())["examples"]]
    edits.append(("everything", {  # an effect, a mark ending on the last frame, gestures and folded arms
        "frames": 90, "face_span": [8, 80],
        "keys": [{"frame": 40, "pose": [{"name": "smile", "value": 0.5}, {"name": "expr:shy", "value": 0.6}]}],
        "arms": [{"frame": 20, "fore_L": -50, "fore_R": 60}, {"frame": 60, "fore_L": -50, "fore_R": 60}],
        "marks": [{"name": "exclaim", "frame": 10}, {"name": "zzz", "frame": 28}],
        "effects": [{"name": "heart_eyes", "from": 10, "to": 70}, {"name": "welling", "from": 5, "to": 85},
                    {"name": "tears", "from": 20, "to": 80}],
        "gestures": [{"name": "celebrate", "frame": 0}, {"name": "wave", "frame": 10}]}, None))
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
