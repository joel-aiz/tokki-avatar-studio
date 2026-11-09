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


def test_arms_out_of_range_are_cut_and_said():
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [8, 50],
                                          "arms": [{"frame": 30, "upper_L": 0, "fore_L": 0, "upper_R": 0, "fore_R": 999}]}, None)
    assert edit["arms"][0]["fore_R"] < 999 and fixes
