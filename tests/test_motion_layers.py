import json
import subprocess
import sys
from pathlib import Path

import pytest

import motion_ai
import motion_parts
import motion_plan
import motions

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import motion_layers  # noqa: E402


def test_every_code_motion_is_listed_with_its_parts():
    data = json.loads((ROOT / "catalog" / "motion_layers.json").read_text())["motions"]
    names = {m().name for m in motions.ALL}
    assert set(data) == names and all(data[n]["about"] and data[n]["parts"] for n in names)


def test_the_file_is_what_the_tool_writes_now():
    assert subprocess.run([sys.executable, "tools/motion_layers.py", "--check"], cwd=ROOT).returncode == 0


def test_a_borrowed_layer_lists_only_its_parts():
    text = motion_ai.borrowed_summary("shy", ["eyes"])
    assert "pupils" in text and "cheeks" not in text and len(text.encode()) < 4000


def test_the_listed_parts_are_the_ones_the_plan_reads_and_the_guide_s_row_is_the_about():
    data = json.loads((ROOT / "catalog" / "motion_layers.json").read_text())["motions"]
    rows = motion_layers.guide_rows((ROOT / "docs" / "emotion-motion-guide.md").read_text())
    for make in motions.ALL:
        m = make()
        assert data[m.name]["parts"] == sorted(motion_plan.base_parts(m)) and data[m.name]["frames"] == m.frames
        assert (data[m.name]["label"], data[m.name]["about"]) == rows[m.name]


def test_the_guide_s_motion_table_is_the_first_table_of_four_columns():
    rows = motion_layers.guide_rows("\n".join([
        "| 모션 | 통형 버전 |", "|---|---|", "| `wave` | 다른 표 |", "",
        motion_layers.TABLE_HEAD, "|---|---|---|---|",
        "| `idle` | 기본 대기 | 90 | 숨쉬기, 깜빡임 |", "| `wave` | 손 흔들기 | 60 | 손 흔들기 |", "",
        "| 모션 | 더 있는 표 |", "|---|---|", "| `idle` | 또 다른 표 |"]))
    assert rows == {"idle": ("기본 대기", "숨쉬기, 깜빡임"), "wave": ("손 흔들기", "손 흔들기")}
    with pytest.raises(ValueError):
        motion_layers.guide_rows("| 모션 | 이름 |")


def test_a_motion_the_guide_lacks_gets_a_line_built_from_its_parts():
    guide = (ROOT / "docs" / "emotion-motion-guide.md").read_text()
    lines = guide.splitlines()
    without = "\n".join(line for line in lines if not line.startswith("| `shy` | 부끄러움 |"))
    assert len(without.splitlines()) == len(lines) - 1
    record, missing = motion_layers.build(without)
    shy = record["motions"]["shy"]
    assert missing == ["shy"] and shy["label"] == "부끄러움"
    assert shy["about"] == "움직이는 부위: " + ", ".join(motion_parts.label(p) for p in shy["parts"])
    assert motion_layers.build(guide)[1] == []


def test_a_borrowed_layer_is_what_the_base_summary_lists_for_those_parts():
    shy = motions.shy()
    whole = motion_ai.base_summary(shy).splitlines()[1:]
    eyes = motion_ai.borrowed_summary("shy", ["eyes"]).splitlines()
    assert eyes[0].startswith("Borrowed from shy") and eyes[1:] and set(eyes[1:]) < set(whole)
    both = motion_ai.borrowed_summary("shy", ["eyes", "cheeks"]).splitlines()[1:]
    assert set(eyes[1:]) < set(both) and any("cheeks" in line for line in both)
    # (every moving track goes to one of the motion's parts: the parts together list the whole)
    parts = sorted(motion_plan.base_parts(shy))
    assert set(motion_ai.borrowed_summary("shy", parts).splitlines()[1:]) == set(whole)


def test_a_borrowed_layer_is_cut_past_its_limit_and_only_a_code_motion_is_borrowed():
    text = motion_ai.borrowed_summary("celebrate", list(motion_parts.FIXED))
    assert len(text.encode()) <= motion_ai.BORROW_LIMIT
    assert "생략" not in motion_ai.borrowed_summary("shy", ["eyes"])
    for name in ("not_a_motion", "import:abc", ""):
        with pytest.raises(ValueError):
            motion_ai.borrowed_summary(name, ["eyes"])
