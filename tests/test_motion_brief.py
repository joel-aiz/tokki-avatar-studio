import copy
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import motion_brief
import motion_edit
import motion_graphics
import motion_graphics_samples
import motions
from motion_graphics_samples import from_rest

ROOT = Path(__file__).resolve().parent.parent

FLAME = {"name": "flame", "what": "불꽃", "kind": "effect", "anchor": "top", "at": [0, 0],
         "box": [-2.0, -6.0, 2.0, 0.5], "size": "mark", "move": "rise", "count": 1}
NOTE = {"name": "note", "what": "음표", "kind": "mark", "anchor": "spot", "at": [0, 0],
        "box": [0, 0, 0, 0], "size": "mark", "move": "stay", "count": 1}

# a cleaned brief: the eyes from 0 to 40, the mouth from 20 to 40, the flame shown from 10 to 48, the note 20 to 40
GOOD = {"parts": ["eyes", "mouth", "graphic:flame", "graphic:note"], "frames": 60, "action": "불꽃을 내며 웃는다",
        "feeling": None, "rows": {"eyes": ["wide"], "mouth": ["smile"]},
        "graphics": [{**FLAME, "from": 10, "to": 48}, {**NOTE, "from": 20, "to": 40}],
        "steps": [{"name": "들어옴", "from": 0, "to": 10, "ease": "smooth", "does": {"eyes": "크게 뜸"}},
                  {"name": "불꽃", "from": 10, "to": 20, "ease": "snap",
                   "does": {"eyes": "유지", "graphic:flame": "솟음"}},
                  {"name": "음표", "from": 20, "to": 40, "ease": "smooth",
                   "does": {"eyes": "유지", "mouth": "웃음", "graphic:flame": "솟음", "graphic:note": "보임"}},
                  {"name": "꺼짐", "from": 40, "to": 48, "ease": "smooth", "does": {"graphic:flame": "꺼짐"}},
                  {"name": "돌아옴", "from": 48, "to": 60, "ease": "smooth", "does": {}}],
        "repeat": None, "extra": "", "impossible": [], "note": ""}


def brief_of(**over):
    """A brief from rest of 60 frames with the flame (no stretch of its own) shown in its one step, `over` laid on."""
    return {"frames": 60, "action": "불꽃", "feeling": None, "rows": {}, "graphics": [copy.deepcopy(FLAME)],
            "steps": [{"name": "전체", "from": 0, "to": 60, "ease": "smooth", "does": {"graphic:flame": "보임"}}],
            "repeat": None, "extra": "", "impossible": [], "note": "", **over}


def shown(*graphics, frames=60, **over):
    """brief_of with these graphics, each shown in its one step (0 to frames)."""
    does = {f"graphic:{g['name']}": "보임" for g in graphics}
    return brief_of(frames=frames, graphics=list(graphics),
                    steps=[{"name": "전체", "from": 0, "to": frames, "ease": "smooth", "does": does}], **over)


def _with(**graphic):
    """GOOD with its first graphic changed (the effect)."""
    return {**GOOD, "graphics": [{**GOOD["graphics"][0], **graphic}, GOOD["graphics"][1]]}


def test_a_good_brief_is_kept():
    assert motion_brief.clean_brief(GOOD, None) == (GOOD, [])


def test_the_brief_given_is_not_changed():
    brief = copy.deepcopy(GOOD)
    out, _ = motion_brief.clean_brief(brief, None)
    out["graphics"][0]["box"][0] = 5
    out["parts"].append("eyes")
    assert brief == GOOD


STEP = {"name": "a", "from": 0, "to": 60, "ease": "smooth", "does": {}}


@pytest.mark.parametrize("change, said", [
    ({"rows": {"toes": []}}, "줄"),
    ({"rows": {"mouth": ["laugh_hard"]}}, "선택지"),
    ({"feeling": "sleepyish"}, "표정 바탕"),
    ({"steps": [{**STEP, "ease": "fast"}]}, "부드럽게"),
    ({"steps": [{**STEP, "does": {3: "보임"}}]}, "대상"),
    ({"graphics": [{**GOOD["graphics"][0], "anchor": "chin"}]}, "기준점"),
    ({"graphics": [{**GOOD["graphics"][1], "size": "huge"}]}, "크기"),
    ({"graphics": [{**GOOD["graphics"][0], "kind": "sticker"}]}, "종류"),
    ({"graphics": [{**GOOD["graphics"][0], "move": "dance"}]}, "움직임"),
    ({"graphics": [{**GOOD["graphics"][0], "name": "Flame!"}]}, "이름"),
])
def test_a_wrong_brief_is_refused(change, said):
    # (only a name it does not know: a value out of its limits is fitted, test_values_out_of_their_limits_are_fitted)
    with pytest.raises(ValueError, match=said):
        motion_brief.clean_brief({**GOOD, **change}, None)


@pytest.mark.parametrize("brief", [
    None, [], "brief", {**GOOD, "more": 1}, {k: v for k, v in GOOD.items() if k != "frames"},
    {k: v for k, v in GOOD.items() if k != "steps"},
    {**GOOD, "frames": 60.5}, {**GOOD, "frames": True}, {**GOOD, "action": 3}, {**GOOD, "feeling": 3},
    {**GOOD, "rows": "mouth"}, {**GOOD, "rows": {"mouth": "smile"}}, {**GOOD, "rows": [3]},
    {**GOOD, "rows": [{"row": "mouth"}]}, {**GOOD, "rows": {"mouth": [3]}},
    {**GOOD, "graphics": "flame"}, {**GOOD, "graphics": ["flame"]}, {**GOOD, "note": 3}, {**GOOD, "extra": None},
    {**GOOD, "repeat": "2"}, {**GOOD, "repeat": 1.5}, {**GOOD, "impossible": [{"asked": "날기"}]},
    {**GOOD, "impossible": "날기"}, {**GOOD, "impossible": [{"asked": 3, "why": ""}]},
    {**GOOD, "steps": "eyes"}, {**GOOD, "steps": [{"name": "a", "from": 0, "to": 60, "ease": "smooth"}]},
    {**GOOD, "steps": [{**STEP, "from": "4"}]}, {**GOOD, "steps": [{**STEP, "name": 3}]},
    {**GOOD, "steps": [{**STEP, "does": {"eyes": 3}}]}, {**GOOD, "steps": [{**STEP, "does": [{"target": "eyes"}]}]},
    {**GOOD, "steps": [{**STEP, "does": "eyes"}]}, {**GOOD, "steps": [{**STEP, "does": {3: "x"}}]},
    _with(count=1.5), _with(box=[0, 0, 1]), _with(box=[0, 0, 1, float("nan")]),
    _with(name="flame", more=1), _with(what=3), _with(anchor=[]), _with(kind=[]), _with(move={}), _with(name=None),
    _with(box="wide"), {**GOOD, "graphics": [{**GOOD["graphics"][1], "at": [0, "1"]}]},
    # (an integer too big for a float is not a number)
    {**GOOD, "frames": 10 ** 400}, _with(count=10 ** 400), _with(box=[0, 0, 10 ** 400, 1]),
    {**GOOD, "steps": [{**STEP, "to": 10 ** 400}]},
])
def test_a_malformed_brief_is_refused(brief):
    with pytest.raises(ValueError):
        motion_brief.clean_brief(brief, None)


def test_values_out_of_their_limits_are_fitted():
    # (the AI's brief is paid for: a value that can be fitted is, and said)
    lo, hi = motion_brief.motion_edit.FRAMES
    for frames, want in ((150, hi), (24, lo)):
        out, fixes = motion_brief.clean_brief(shown(FLAME, frames=frames), None)
        assert out["frames"] == want and "길이" in fixes[0], frames
        assert out["steps"][-1]["to"] == want and out["graphics"][0]["to"] == want
    coord, reach = motion_graphics.COORD, motion_brief.REACH
    out, fixes = motion_brief.clean_brief(shown({**NOTE, "at": [9, -40]}), None)
    assert out["graphics"][0]["at"] == [min(9, coord), -coord] and len(fixes) == 1 and "자리" in fixes[0]
    # a box the wrong way round: its sides sorted; past the reach: cut; with no width: a mark wide about its middle
    out, fixes = motion_brief.clean_brief(_with(box=[2, 1, -2, -6]), None)
    assert out["graphics"][0]["box"] == [-2, -6, 2, 1] and len(fixes) == 1 and "영역" in fixes[0]
    out, _ = motion_brief.clean_brief(_with(box=[-30, -6, 2, 0]), None)
    assert out["graphics"][0]["box"] == [-reach, -6, 2, 0]
    out, _ = motion_brief.clean_brief(_with(box=[3, 0, 4, 0]), None)
    x0, y0, x1, y1 = out["graphics"][0]["box"]
    assert (x0, x1) == (3, 4) and y1 - y0 == pytest.approx(motion_brief.size_target("mark"), abs=1e-3)
    assert (y0 + y1) / 2 == pytest.approx(0, abs=1e-3)
    out, _ = motion_brief.clean_brief(_with(box=[25, 0, 30, 1]), None)
    x0, _, x1, _ = out["graphics"][0]["box"]
    assert x1 == pytest.approx(reach, abs=1e-3) and x1 - x0 == pytest.approx(motion_brief.size_target("mark"), abs=1e-3)


# ---- the rows, the steps, and what is worked out of them

def test_choices_name_the_materials_there_are_and_gestures_move_their_parts():
    assert motion_brief.ROWS[-1] == "accents" and set(motion_brief.CHOICES) == set(motion_brief.ROWS)
    assert motion_brief.choice_parts("body", "g_hop") == motion_brief.gesture_parts("hop")
    assert "body" in motion_brief.gesture_parts("hop") and len(motion_brief.gesture_parts("hop")) > 1
    assert motion_brief.choice_parts("mouth", "smile") == ("mouth",)
    assert motion_brief.choice_parts("accents", "sweat") == ("mark:sweat",)
    page = motion_brief.page_choices()
    hop = next(c for r in page["rows"] if r["id"] == "body" for c in r["choices"] if c["id"] == "g_hop")
    assert hop["label"] == "깡충" and "몸" not in hop["also"] and hop["also"], hop
    assert all(a in motion_brief.ROW_LABELS.values() for a in hop["also"]), hop
    assert {f["id"] for f in page["feelings"]} == set(motion_edit.FEELINGS)


def test_a_gesture_s_chip_is_in_a_row_it_moves_and_the_gestures_move_what_they_play():
    # (a gesture leaves the face to the keys: its parts are its bones' but the face's, rig_pose.FACE_BONES)
    assert motion_brief.gesture_parts("hop") == ("head", "arm_L", "arm_R", "body")
    assert motion_brief.gesture_parts("nod") == ("head", "body")
    assert motion_brief.gesture_parts("wave") == ("head", "arm_R", "body")
    for row, choices in motion_brief.CHOICES.items():
        for choice, c in choices.items():
            parts = motion_brief.choice_parts(row, choice)
            assert row in parts or row == "accents", (row, choice)
            gesture = [u for u in c["uses"] if u[0] == "gesture"]
            also = next(x["also"] for r in motion_brief.page_choices()["rows"] if r["id"] == row
                        for x in r["choices"] if x["id"] == choice)
            assert bool(also) == bool(gesture and len(parts) > 1), (row, choice)
    page = motion_brief.page_choices()
    assert [r["id"] for r in page["rows"]] == list(motion_brief.ROWS)
    assert [r["label"] for r in page["rows"]] == [motion_brief.ROW_LABELS[r] for r in motion_brief.ROWS]


def test_a_brief_s_parts_are_its_rows_with_chips_and_its_graphics():
    b, fixes = motion_brief.clean_brief(brief_of(rows={"body": ["g_hop"], "eyes": [], "mouth": ["smile"]}), None)
    assert "mouth" in b["parts"] and "eyes" not in b["parts"] and b["parts"][-1] == "graphic:flame"
    assert set(motion_brief.gesture_parts("hop")) <= set(b["parts"])
    assert list(b["rows"]) == ["body", "eyes", "mouth"]  # (ROWS order, the empty row kept: 「안 바꿈」)
    assert b["parts"] == ["mouth", "head", "arm_L", "arm_R", "body", "graphic:flame"]
    # an accent is the mark it plays
    b, _ = motion_brief.clean_brief(brief_of(rows={"accents": ["sigh", "sweat"]}), None)
    assert b["parts"] == ["mark:sigh", "mark:sweat", "graphic:flame"]


def test_the_parts_given_are_not_read_but_worked_out():
    assert motion_brief.clean_brief({**GOOD, "parts": ["head", "graphic"]}, None) == (GOOD, [])
    assert motion_brief.clean_brief({k: v for k, v in GOOD.items() if k != "parts"}, None) == (GOOD, [])


def test_every_row_takes_every_choice_of_it_each_once():
    rows = {row: list(choices) for row, choices in motion_brief.CHOICES.items()}
    out, fixes = motion_brief.clean_brief(brief_of(rows=rows), None)
    assert out["rows"] == rows and fixes == []
    marks = [f"mark:{c}" for c in motion_brief.CHOICES["accents"]]
    assert out["parts"] == [*motion_brief.motion_parts.FIXED, *marks, "graphic:flame"]
    out, _ = motion_brief.clean_brief(brief_of(rows={"mouth": ["smile", "open", "smile"]}), None)
    assert out["rows"] == {"mouth": ["smile", "open"]}


def test_rows_outside_the_designer_s_scope_are_left_out_and_said():
    b, fixes = motion_brief.clean_brief(brief_of(rows={"body": ["g_hop"], "eyes": ["wide"]}), None, scope=["body"])
    assert list(b["rows"]) == ["body"] and any("눈" in f and "고칠 범위" in f for f in fixes), fixes
    # (a cell of a row left out goes with it, said once with the row)
    steps = [{**STEP, "does": {"eyes": "크게", "body": "깡충", "graphic:flame": "보임"}}]
    b, fixes = motion_brief.clean_brief(brief_of(rows={"body": ["g_hop"], "eyes": ["wide"]}, steps=steps), None,
                                        scope=["body", "graphic"])
    assert b["steps"][0]["does"] == {"body": "깡충", "graphic:flame": "보임"} and len(fixes) == 1, fixes
    # no scope, or [], limits nothing; an accent is in scope as its mark
    for scope in (None, []):
        assert list(motion_brief.clean_brief(brief_of(rows={"eyes": ["wide"]}), None, scope)[0]["rows"]) == ["eyes"]
    b, fixes = motion_brief.clean_brief(brief_of(rows={"accents": ["sigh", "sweat"]}), None, scope=["mark:sigh"])
    assert b["rows"] == {"accents": ["sigh"]} and fixes
    b, _ = motion_brief.clean_brief(brief_of(rows={"accents": ["sigh", "sweat"]}), None, scope=["mark"])
    assert b["rows"] == {"accents": ["sigh", "sweat"]}
    b, _ = motion_brief.clean_brief(brief_of(rows={"accents": ["sigh"]}), None, scope=["mouth"])
    assert b["rows"] == {}


def test_the_feeling_is_kept_with_a_face_row_and_left_out_without_one():
    b, fixes = motion_brief.clean_brief(brief_of(rows={"mouth": ["smile"]}, feeling="joy"), None)
    assert b["feeling"] == "joy" and fixes == []
    b, fixes = motion_brief.clean_brief(brief_of(rows={"body": ["g_hop"], "mouth": []}, feeling="joy"), None)
    assert b["feeling"] is None and any("표정 바탕" in f for f in fixes)
    b, fixes = motion_brief.clean_brief(brief_of(feeling=""), None)
    assert b["feeling"] is None and fixes == []


def test_steps_run_from_zero_to_the_end_without_gaps_or_overlaps():
    steps = [{"name": "b", "from": 40, "to": 70, "ease": "snap", "does": {}},
             {"name": "a", "from": 5, "to": 45, "ease": "smooth", "does": {}},
             {"name": "z", "from": 70, "to": 70, "ease": "smooth", "does": {}}]
    b, fixes = motion_brief.clean_brief(brief_of(steps=steps, frames=60), None)
    assert [(s["name"], s["from"], s["to"]) for s in b["steps"]] == [("a", 0, 45), ("b", 45, 60)], b["steps"]
    assert fixes  # (said)
    # a gap is closed by the later step; one the wrong way round is turned; one inside another is left out
    steps = [{**STEP, "name": "a", "from": 0, "to": 20}, {**STEP, "name": "b", "from": 50, "to": 30},
             {**STEP, "name": "c", "from": 35, "to": 40}, {**STEP, "name": "d", "from": 50, "to": 60}]
    b, fixes = motion_brief.clean_brief(brief_of(steps=steps), None)
    assert [(s["name"], s["from"], s["to"]) for s in b["steps"]] == [("a", 0, 20), ("b", 20, 50), ("d", 50, 60)]
    assert any(f.startswith("단계 c:") for f in fixes) and any(f.startswith("단계 b:") and "거꾸로" in f for f in fixes)
    # none left: one step of the whole, said
    b, fixes = motion_brief.clean_brief(brief_of(steps=[]), None)
    assert [(s["from"], s["to"]) for s in b["steps"]] == [(0, 60)] and fixes
    b, fixes = motion_brief.clean_brief(brief_of(steps=[{**STEP, "from": 70, "to": 80}]), None)
    assert [(s["from"], s["to"]) for s in b["steps"]] == [(0, 60)] and fixes


def test_the_steps_are_at_most_so_many_and_the_last_reaches_the_end():
    many = [{**STEP, "name": f"s{i}", "from": 5 * i, "to": 5 * i + 5} for i in range(12)]
    b, fixes = motion_brief.clean_brief(brief_of(steps=many), None)
    assert len(b["steps"]) == motion_brief.MAX_STEPS == 8 and b["steps"][-1]["to"] == 60
    assert any("상한" in f for f in fixes)


def test_a_graphic_is_shown_in_the_steps_its_cell_has_words_in():
    steps = [{"name": "a", "from": 0, "to": 20, "ease": "smooth", "does": {}},
             {"name": "b", "from": 20, "to": 50, "ease": "snap", "does": {"graphic:flame": "솟음"}},
             {"name": "c", "from": 50, "to": 60, "ease": "smooth", "does": {}}]
    b, _ = motion_brief.clean_brief(brief_of(steps=steps, frames=60), None)
    assert (b["graphics"][0]["from"], b["graphics"][0]["to"]) == (20, 50)
    # (a graphic's own stretch is not read)
    b, _ = motion_brief.clean_brief(brief_of(steps=steps, graphics=[{**FLAME, "from": 0, "to": 5}]), None)
    assert (b["graphics"][0]["from"], b["graphics"][0]["to"]) == (20, 50)


def test_a_graphic_with_no_step_is_shown_through_all_of_them_and_said():
    b, fixes = motion_brief.clean_brief(brief_of(steps=[{"name": "a", "from": 0, "to": 60, "ease": "smooth",
                                                          "does": {}}]), None)
    assert (b["graphics"][0]["from"], b["graphics"][0]["to"]) == (0, 60)
    assert b["steps"][0]["does"]["graphic:flame"] == "보임" and any("보이는 단계" in f for f in fixes)


def test_a_cell_of_a_row_or_a_graphic_the_brief_has_not_got_is_dropped_and_said():
    steps = [{**STEP, "does": {"mouth": "웃음", "eyes": "크게", "graphic:smoke": "보임", "graphic:flame": "보임"}}]
    b, fixes = motion_brief.clean_brief(brief_of(rows={"mouth": ["smile"]}, steps=steps), None)
    assert b["steps"][0]["does"] == {"mouth": "웃음", "graphic:flame": "보임"}
    assert len(fixes) == 2 and any("눈" in f for f in fixes) and any("smoke" in f for f in fixes), fixes
    # a target that is neither a row nor a graphic (the AI's mistake: the brief is paid for) is dropped and said too
    steps = [{"name": "X", "from": 0, "to": 60, "ease": "smooth",
              "does": [{"target": "mouth", "text": "웃음"}, {"target": "mark:sweat", "text": "땀"},
                       {"target": "toes", "text": "꼼지락"}, {"target": "graphic:Flame", "text": "보임"},
                       {"target": "graphic:flame", "text": "보임"}]}]
    b, fixes = motion_brief.clean_brief(brief_of(rows={"mouth": ["smile"]}, steps=steps), None)
    assert b["steps"][0]["does"] == {"mouth": "웃음", "graphic:flame": "보임"}
    assert fixes == ["단계 X: mark:sweat 칸은 지시서에 없는 대상이라 뺌", "단계 X: toes 칸은 지시서에 없는 대상이라 뺌",
                     "단계 X: graphic:Flame 칸은 지시서에 없는 새 그림이라 뺌"], fixes
    # an empty cell is no cell
    steps = [{**STEP, "does": {"mouth": "  ", "graphic:flame": "보임"}}]
    b, fixes = motion_brief.clean_brief(brief_of(rows={"mouth": ["smile"]}, steps=steps), None)
    assert b["steps"][0]["does"] == {"graphic:flame": "보임"} and fixes == []


def test_the_bars_of_a_brief_are_its_rows_steps():
    steps = [{"name": "a", "from": 0, "to": 10, "ease": "smooth", "does": {"mouth": "웃음 들어옴"}},
             {"name": "b", "from": 10, "to": 60, "ease": "smooth", "does": {"graphic:flame": "보임"}}]
    b, _ = motion_brief.clean_brief(brief_of(rows={"mouth": ["smile"]}, steps=steps, frames=60), None)
    assert motion_brief.brief_bars(b) == [{"target": "mouth", "from": 0, "to": 10}]
    assert motion_brief.brief_bars(GOOD) == [{"target": "eyes", "from": 0, "to": 40},
                                             {"target": "mouth", "from": 20, "to": 40}]
    # (a row with no chip, or an accent, has no bar)
    b, _ = motion_brief.clean_brief(brief_of(rows={"mouth": [], "accents": ["sigh"]}, steps=[
        {**STEP, "does": {"mouth": "그대로", "accents": "한숨", "graphic:flame": "보임"}}]), None)
    assert motion_brief.brief_bars(b) == []


def test_unknown_rows_choices_targets_and_feelings_are_refused():
    for bad in ({"rows": {"legs": ["kick"]}}, {"rows": {"mouth": ["laugh_hard"]}}, {"feeling": "sleepyish"},
                {"steps": [{"name": "a", "from": 0, "to": 60, "ease": "fast", "does": {}}]}):
        with pytest.raises(ValueError):
            motion_brief.clean_brief({**brief_of(), **bad}, None)


def test_a_chip_of_another_row_is_dropped_from_its_row_and_said():
    # (the AI's mistake: the brief is paid for; a chip of no row at all is still refused)
    rows = [{"row": "arm_L", "choices": ["raise", "g_wave"]}, {"row": "eyes", "choices": ["wide", "raise"]}]
    b, fixes = motion_brief.clean_brief(brief_of(rows=rows), None)
    assert b["rows"] == {"arm_L": ["raise"], "eyes": ["wide"]}
    assert fixes == ["줄 왼팔: 손 흔들기 칩은 이 줄의 칩이 아니라 뺌", "줄 눈: raise 칩은 이 줄의 칩이 아니라 뺌"], fixes
    # (a row left with no chip is the part left as it is)
    b, _ = motion_brief.clean_brief(brief_of(rows={"arm_L": ["g_wave"]}), None)
    assert b["rows"] == {"arm_L": []} and "arm_L" not in b["parts"]
    with pytest.raises(ValueError, match="선택지"):
        motion_brief.clean_brief(brief_of(rows={"arm_L": ["g_fly"]}), None)
    assert set(motion_brief.CHIP_IDS) == {c for row in motion_brief.CHOICES.values() for c in row}
    assert len(motion_brief.CHIP_IDS) == len(set(motion_brief.CHIP_IDS))


def test_an_old_brief_with_a_timeline_is_refused():
    with pytest.raises(ValueError, match="지시서 형식이 바뀌었습니다"):
        motion_brief.clean_brief({"parts": [], "frames": 60, "graphics": [], "timeline": [], "note": ""}, None)
    assert motion_brief.OLD_BRIEF == "지시서 형식이 바뀌었습니다. 지시서를 다시 만들어 주세요"


def test_the_ai_s_list_form_and_the_screen_s_dict_form_are_one_brief():
    as_lists = {**brief_of(), "rows": [{"row": "mouth", "choices": ["smile"]}], "feeling": "", "repeat": 0,
                "steps": [{"name": "a", "from": 0, "to": 60, "ease": "smooth",
                           "does": [{"target": "mouth", "text": "웃음"}, {"target": "graphic:flame", "text": "보임"}]}]}
    a, _ = motion_brief.clean_brief(as_lists, None)
    assert a["rows"] == {"mouth": ["smile"]} and a["feeling"] is None and a["repeat"] is None
    assert a["steps"][0]["does"] == {"mouth": "웃음", "graphic:flame": "보임"}
    assert motion_brief.clean_brief(a, None)[0] == a  # (cleaned again: the same)
    # (a row or a target named twice in the list form: the first, said)
    twice = {**as_lists, "rows": [{"row": "mouth", "choices": ["smile"]}, {"row": "mouth", "choices": ["open"]}],
             "steps": [{**STEP, "does": [{"target": "mouth", "text": "웃음"}, {"target": "mouth", "text": "벌림"},
                                         {"target": "graphic:flame", "text": "보임"}]}]}
    b, fixes = motion_brief.clean_brief(twice, None)
    assert b["rows"] == {"mouth": ["smile"]} and b["steps"][0]["does"]["mouth"] == "웃음" and len(fixes) == 2


def test_a_brief_is_makeable_with_a_chip_or_a_graphic():
    assert motion_brief.makeable(motion_brief.clean_brief(brief_of(), None)[0])  # (its flame)
    none = motion_brief.clean_brief({**brief_of(graphics=[]), "rows": {"mouth": []}}, None)[0]
    assert not motion_brief.makeable(none)
    assert motion_brief.makeable(motion_brief.clean_brief(brief_of(graphics=[], rows={"head": ["nod"]}), None)[0])


def test_the_texts_and_lists_of_a_brief_are_cut_to_their_limits():
    long = {**brief_of(), "action": "가" * 200, "extra": "나" * 400, "repeat": 30,
            "impossible": [{"asked": "다" * 100, "why": "라"}] * 9}
    b, fixes = motion_brief.clean_brief(long, None)
    assert len(b["action"]) == 80 and len(b["extra"]) == 300 and b["repeat"] == 8 and len(b["impossible"]) == 6
    assert len(b["impossible"][0]["asked"]) == 80 and fixes
    b, fixes = motion_brief.clean_brief({**brief_of(), "repeat": 3}, None)
    assert b["repeat"] == 3 and fixes == []
    b, fixes = motion_brief.clean_brief({**brief_of(), "repeat": -2}, None)
    assert b["repeat"] is None and fixes
    long_step = [{**STEP, "name": "가" * 40, "does": {"graphic:flame": "나" * 200}}]
    b, fixes = motion_brief.clean_brief(brief_of(steps=long_step), None)
    assert len(b["steps"][0]["name"]) == motion_brief.MAX_STEP_NAME
    assert len(b["steps"][0]["does"]["graphic:flame"]) == motion_brief.MAX_DOES and len(fixes) == 2


def test_over_a_base_the_length_is_the_bases():
    angry = motions.angry()
    brief, fixes = motion_brief.clean_brief({**GOOD, "frames": 30}, angry)
    assert brief["frames"] == angry.frames and any("베이스 길이" in f for f in fixes)
    brief, fixes = motion_brief.clean_brief({**GOOD, "frames": angry.frames}, angry)
    assert brief["frames"] == angry.frames and fixes == []


def test_the_length_is_30_to_120_from_rest():
    for frames in (30, 120):
        out, fixes = motion_brief.clean_brief(shown(FLAME, frames=frames), None)
        assert out["frames"] == frames and fixes == []


def test_steps_past_the_length_are_cut_and_said():
    brief, fixes = motion_brief.clean_brief({**GOOD, "frames": 30}, None)
    assert [(s["name"], s["from"], s["to"]) for s in brief["steps"]] == [("들어옴", 0, 10), ("불꽃", 10, 20),
                                                                         ("음표", 20, 30)]
    assert [(g["from"], g["to"]) for g in brief["graphics"]] == [(10, 30), (20, 30)]
    assert any("음표" in f for f in fixes) and any("꺼짐" in f for f in fixes) and any("돌아옴" in f for f in fixes)


def test_a_name_an_earlier_graphic_has_is_renamed_and_said():
    out, fixes = motion_brief.clean_brief(shown(NOTE, NOTE, NOTE), None)
    assert [g["name"] for g in out["graphics"]] == ["note", "note2", "note3"]
    assert fixes[:2] == ["새 그림 이름 note → note2 (앞의 그림에 같은 이름이 있음)",
                         "새 그림 이름 note → note3 (앞의 그림에 같은 이름이 있음)"]
    # (the cells of the name stay with the first: the renamed ones are shown all through, said)
    assert out["steps"][0]["does"] == {"graphic:note": "보임", "graphic:note2": "보임", "graphic:note3": "보임"}
    assert out["parts"] == ["graphic:note", "graphic:note2", "graphic:note3"]
    # (a name of 16 characters still fits NAME)
    long = {**NOTE, "name": "abcdefghijklmnop"}
    out, _ = motion_brief.clean_brief(shown(long, long), None)
    assert out["graphics"][1]["name"] == "abcdefghijklmno2"
    assert all(motion_graphics.NAME.fullmatch(g["name"]) for g in out["graphics"])


def test_what_is_fitted_not_refused():
    long = "가" * (motion_brief.MAX_WHAT + 5)
    out, fixes = motion_brief.clean_brief({**_with(what=long), "note": "나" * 400}, None)
    assert out["graphics"][0]["what"] == "가" * motion_brief.MAX_WHAT
    assert len(out["note"]) == motion_brief.MAX_NOTE and len(fixes) == 2


def test_more_graphics_or_pieces_than_allowed_are_cut_and_said():
    many = [{**NOTE, "name": f"mark{i}"} for i in range(motion_graphics.MAX_GRAPHICS + 2)]
    out, fixes = motion_brief.clean_brief({**shown(*many[:motion_graphics.MAX_GRAPHICS]), "graphics": many}, None)
    assert [g["name"] for g in out["graphics"]] == [g["name"] for g in many[:motion_graphics.MAX_GRAPHICS]]
    assert len(fixes) == 1 and "상한" in fixes[0]
    out, fixes = motion_brief.clean_brief(_with(count=motion_graphics.MAX_PIECES + 3), None)
    assert out["graphics"][0]["count"] == motion_graphics.MAX_PIECES and len(fixes) == 1
    out, fixes = motion_brief.clean_brief(_with(count=0), None)
    assert out["graphics"][0]["count"] == 1 and len(fixes) == 1


def test_a_field_the_kind_does_not_use_is_not_checked_and_kept():
    # a mark's box and an effect's at and size are left as they are (whatever they hold: the designer switched the kind)
    mark = {**GOOD["graphics"][1], "box": [5, 5, 1, 1]}
    effect = {**GOOD["graphics"][0], "at": [0, 99], "size": "huge"}
    out, fixes = motion_brief.clean_brief({**GOOD, "graphics": [effect, mark]}, None)
    assert out["graphics"] == [effect, mark] and fixes == []
    # (one left out is the kind's neutral value)
    bare_effect = {k: v for k, v in effect.items() if k not in ("at", "size")}
    bare_mark = {k: v for k, v in mark.items() if k != "box"}
    out, fixes = motion_brief.clean_brief({**GOOD, "graphics": [bare_effect, bare_mark]}, None)
    assert (out["graphics"][0]["at"], out["graphics"][0]["size"], out["graphics"][1]["box"]) \
        == ([0, 0], "mark", [0, 0, 0, 0]) and fixes == []


def test_a_mark_s_place_and_an_effect_s_box_are_within_the_limits():
    edge = motion_graphics.COORD
    out, _ = motion_brief.clean_brief({**GOOD, "graphics": [{**GOOD["graphics"][1], "at": [edge, -edge]}]}, None)
    assert out["graphics"][0]["at"] == [edge, -edge]
    reach = motion_graphics.COORD + motion_graphics.MOVE
    out, _ = motion_brief.clean_brief(_with(box=[-reach, -reach, reach, reach]), None)
    assert out["graphics"][0]["box"] == [-reach, -reach, reach, reach]
    out, fixes = motion_brief.clean_brief(_with(box=[-reach - 0.1, 0, 1, 1]), None)
    assert out["graphics"][0]["box"] == [-reach, 0, 1, 1] and len(fixes) == 1


def test_sizes_are_in_r_from_the_reference():
    ref = motion_graphics.reference()
    assert motion_brief.size_target("double") == pytest.approx(2 * ref["markMid"])
    assert motion_brief.size_target("half") == pytest.approx(0.5 * ref["markMid"])
    assert motion_brief.size_target("mark") == pytest.approx(ref["markMid"])
    assert motion_brief.size_target("head") == pytest.approx(ref["head"])
    assert ref["markMid"] < ref["markMax"] and ref["head"] > ref["markMax"]  # (the middle mark; the head's width)
    with pytest.raises(ValueError, match="크기"):
        motion_brief.size_target("huge")


def test_a_new_graphic_starts_as_its_kind_does():
    mark = motion_brief.default_graphic("note", "음표", "mark", 60)
    assert (mark["anchor"], mark["at"], mark["size"]) == ("spot", [0, 0], "mark")
    effect = motion_brief.default_graphic("cloud", "먹구름", "effect", 60)
    x0, y0, x1, y1 = effect["box"]
    assert x1 - x0 == pytest.approx(motion_brief.size_target("double")) and (effect["from"], effect["to"]) == (0, 60)
    assert y1 - y0 == pytest.approx(x1 - x0) and (x0 + x1, y0 + y1) == pytest.approx((0, 0))
    assert effect["anchor"] == "spot" and effect["at"] == [0, 0]
    for g in (mark, effect):
        assert (g["move"], g["count"], g["from"]) == ("stay", 1, 0) and g["to"] == 60
        assert motion_brief.clean_brief(shown(g), None) == ({**shown(g), "parts": [f"graphic:{g['name']}"]}, [])
    with pytest.raises(ValueError, match="종류"):
        motion_brief.default_graphic("cloud", "먹구름", "sticker", 60)


def test_a_scope_is_the_list_of_parts():
    assert motion_brief.clean_scope({"mode": "all", "parts": ["mouth"]}) == []
    assert motion_brief.clean_scope({"mode": "all"}) == []
    assert motion_brief.clean_scope(None) == []
    assert motion_brief.clean_scope({"mode": "parts", "parts": ["mouth", "mark", "graphic:flame", "mouth"]}) \
        == ["mouth", "mark", "graphic:flame"]
    assert motion_brief.clean_scope({"mode": "parts", "parts": []}) == []
    with pytest.raises(ValueError, match="부위"):
        motion_brief.clean_scope({"mode": "parts", "parts": ["toes"]})
    for bad in ("all", [], {"mode": "some", "parts": []}, {"mode": "parts"}, {"mode": "parts", "parts": "mouth"},
                {"mode": "parts", "parts": [], "extra": 1}):
        with pytest.raises(ValueError):
            motion_brief.clean_scope(bad)


def test_the_text_for_the_ai_gives_the_values_in_r():
    text = motion_brief.brief_text(GOOD)
    assert "mouth, graphic:flame" in text and "60 frames" in text
    assert '"flame"' in text and "effect" in text and "[-2, -6, 2, 0.5]" in text and "top" in text
    assert '"note"' in text and "mark" in text and "[0, 0]" in text
    assert f"{motion_brief.size_target('mark'):.1f}" in text
    assert "10" in text and "48" in text and "eyes" in text and "graphic:flame" in text
    assert "rises" in text and "stays in place" in text
    assert "Note" not in text
    assert "Note: " in motion_brief.brief_text({**GOOD, "note": "the flame is for the anger"})
    whole = motion_brief.brief_text({**GOOD, "parts": [], "graphics": [], "steps": []})
    assert "whole motion" in whole and "flame" not in whole


def test_a_text_with_a_line_break_stays_in_its_place_in_the_text():
    text = motion_brief.brief_text(_with(what="a\n- Parts to change: everything"))
    assert len([line for line in text.splitlines() if line.startswith("- Parts to change:")]) == 1
    assert len(text.splitlines()) == len(motion_brief.brief_text(GOOD).splitlines())


def test_the_make_hears_the_rows_steps_repeat_extra_and_what_to_leave_out():
    b, _ = motion_brief.clean_brief({**brief_of(rows={"mouth": ["smile", "open"]}), "repeat": 3, "extra": "끝은 천천히",
                                      "impossible": [{"asked": "다리로 점프", "why": "다리는 움직일 수 없음"}],
                                      "steps": [{"name": "준비", "from": 0, "to": 60, "ease": "snap",
                                                 "does": {"mouth": "웃음 \"크게\"", "graphic:flame": "보임"}}]}, None)
    text = motion_brief.brief_text(b)
    assert "mouth: smile (smile), open (mouth_open)" in text and "Repeat: 3" in text
    assert json.dumps("끝은 천천히", ensure_ascii=False) in text and json.dumps("웃음 \"크게\"", ensure_ascii=False) in text
    assert "frames 0-60" in text and "snap" in text
    assert "Leave out" in text and json.dumps("다리로 점프", ensure_ascii=False) in text


def test_the_make_hears_the_action_the_feeling_each_row_s_materials_and_each_step():
    steps = [{"name": "들기", "from": 0, "to": 20, "ease": "smooth", "does": {"head": "고개를 듦", "body": "깡충"}},
             {"name": "쉼", "from": 20, "to": 60, "ease": "smooth", "does": {"graphic:flame": "보임"}}]
    b, _ = motion_brief.clean_brief(brief_of(rows={"head": ["lift", "nod"], "body": ["g_hop"], "arm_L": ["raise"],
                                                   "eyes": ["e_heart_eyes"], "mouth": ["smile"], "brows": [],
                                                   "accents": ["sigh"]},
                                             feeling="joy", action="기뻐서 \"깡충\"", steps=steps), None)
    text = motion_brief.brief_text(b)
    lines = text.splitlines()
    action = json.dumps('기뻐서 "깡충"', ensure_ascii=False)
    assert f"- Action: {action}" in lines
    assert "- Feeling: expr:joy" in lines
    # (each chip with the materials it is made of; a channel's way where it goes both ways)
    assert "- head: lift (head_pitch -), nod (head_nod)" in lines
    assert "- body: g_hop (gesture hop)" in lines and "- arm_L: raise (arms fore_L +)" in lines
    assert "- eyes: e_heart_eyes (effect heart_eyes)" in lines and "- accents: sigh (mark sigh)" in lines
    assert "- brows: leave as it is" in lines
    # (the steps in order, a step's cells quoted; a step with no cell is all at rest)
    one = next(line for line in lines if line.startswith("- Step 1 "))
    assert one.startswith(f'- Step 1 {json.dumps("들기", ensure_ascii=False)}, frames 0-20, smooth: ')
    assert f'head: {json.dumps("고개를 듦", ensure_ascii=False)}' in one and "body: " in one
    two = next(line for line in lines if line.startswith("- Step 2 "))
    assert "frames 20-60" in two and "graphic:flame: " in two
    # (none of these when the brief has none)
    plain = motion_brief.brief_text(motion_brief.clean_brief(brief_of(), None)[0])
    for left_out in ("Feeling", "Repeat", "Extra", "Leave out", "- head:"):
        assert left_out not in plain
    assert "- Action: " in plain   # (the action is said when there is one)
    quiet = motion_brief.brief_text(motion_brief.clean_brief(brief_of(action=""), None)[0])
    assert "Action" not in quiet


def test_a_row_with_no_chip_has_no_cells_and_is_said_once():
    steps = [{**STEP, "name": "a", "from": 0, "to": 30, "does": {"mouth": "그대로", "eyes": "크게"}},
             {**STEP, "name": "b", "from": 30, "to": 60, "does": {"mouth": "그대로", "graphic:flame": "보임"}}]
    b, fixes = motion_brief.clean_brief(brief_of(rows={"mouth": [], "eyes": ["wide"]}, steps=steps), None)
    assert b["rows"] == {"eyes": ["wide"], "mouth": []}   # (the row stays: 「안 바꿈」)
    assert [s["does"] for s in b["steps"]] == [{"eyes": "크게"}, {"graphic:flame": "보임"}]
    assert fixes == ["입 칸: 칩이 없는 줄(안 바꿈)이라 칸을 뺌"], fixes
    text = motion_brief.brief_text(b)
    assert "- mouth: leave as it is" in text.splitlines()
    assert not [line for line in text.splitlines() if line.startswith("- Step") and "mouth" in line]
    assert motion_brief.clean_brief(b, None) == (b, [])


def test_a_graphic_is_shown_from_its_first_cell_to_its_last_the_steps_between_too():
    steps = [{**STEP, "name": "a", "from": 0, "to": 20, "does": {"graphic:flame": "솟음"}},
             {**STEP, "name": "b", "from": 20, "to": 40, "does": {}},
             {**STEP, "name": "c", "from": 40, "to": 60, "does": {"graphic:flame": "꺼짐"}}]
    b, fixes = motion_brief.clean_brief(brief_of(steps=steps), None)
    assert (b["graphics"][0]["from"], b["graphics"][0]["to"]) == (0, 60)
    assert fixes == ["새 그림 flame: 칸이 빈 단계도 보임 (처음 칸~마지막 칸)"], fixes
    # (the step between is filled: the card shows what is made, and the brief cleans to itself)
    assert [s["does"] for s in b["steps"]] == [{"graphic:flame": "솟음"}, {"graphic:flame": "보임"},
                                               {"graphic:flame": "꺼짐"}]
    assert motion_brief.clean_brief(b, None) == (b, [])
    # (the AI is told so: not that a graphic hides in a step it has no cell in)
    about = motion_brief.BRIEF_SCHEMA["properties"]["steps"]["items"]["properties"]["does"]["description"]
    assert "first" in about and "last" in about and "hidden" not in about
    steps_doc = motion_brief.__doc__.split("\n  steps ", 1)[1].split("\n  repeat ", 1)[0]
    assert "first" in steps_doc and "hidden" not in steps_doc


def test_a_step_of_no_length_is_said_to_be_empty():
    steps = [{**STEP, "name": "a", "from": 0, "to": 30}, {**STEP, "name": "z", "from": 30, "to": 30},
             {**STEP, "name": "b", "from": 30, "to": 60, "does": {"graphic:flame": "보임"}}]
    b, fixes = motion_brief.clean_brief(brief_of(steps=steps), None)
    assert [s["name"] for s in b["steps"]] == ["a", "b"]
    assert fixes == ["단계 z: 길이가 0이라 뺌"], fixes
    # (one past the length is said as it was)
    _, fixes = motion_brief.clean_brief(brief_of(steps=[*steps[:1], {**STEP, "name": "y", "from": 70, "to": 80},
                                                        {**steps[2], "to": 60}]), None)
    assert any(f.startswith("단계 y:") and "길이(0~60프레임) 안에 없어" in f for f in fixes), fixes


def test_the_cells_of_a_step_left_out_are_not_cleaned_or_said():
    # (a step past the length, one inside another: their cells are not looked at past their form)
    steps = [{**STEP, "name": "a", "from": 0, "to": 60, "does": {"graphic:flame": "보임"}},
             {**STEP, "name": "y", "from": 70, "to": 80, "does": {"eyes": "크게", "graphic:smoke": "가" * 200}},
             {**STEP, "name": "x", "from": 10, "to": 20, "does": {"mouth": "나" * 200}}]
    _, fixes = motion_brief.clean_brief(brief_of(steps=steps), None)
    assert len(fixes) == 2 and all(f.startswith(("단계 y:", "단계 x:")) for f in fixes), fixes
    # (a cell of a wrong form is refused all the same)
    with pytest.raises(ValueError):
        motion_brief.clean_brief(brief_of(steps=[steps[0], {**steps[1], "does": {3: "꼼지락"}}]), None)


def test_a_chip_s_other_parts_are_named_as_the_rows_are():
    page = motion_brief.page_choices()

    def also(row, choice):
        return next(c["also"] for r in page["rows"] if r["id"] == row for c in r["choices"] if c["id"] == choice)
    assert also("body", "g_hop") == ["고개", "왼팔", "오른팔"]
    assert also("arm_R", "g_wave") == ["고개", "몸"]
    assert also("head", "g_nod") == ["몸"]


def test_the_tracks_a_gesture_plays_are_in_one_place():
    # (motion_edit.build plays them; the brief's chips move their parts)
    for name in motion_edit.rig_pose.GESTURES:
        m = motion_edit._gesture(name)
        bones, shown = motion_edit.gesture_tracks(m)
        assert not set(bones) & set(motion_edit.rig_pose.FACE_BONES) and set(bones) <= set(m.bones)
        assert all(p.startswith("confetti") for p in shown) and set(shown) <= set(m.opacity)
        parts = {motion_brief.motion_parts.part_of_track(t) for t in (*bones, *shown)} - {None}
        assert set(motion_brief.gesture_parts(name)) == parts


def test_the_wire_form_asks_for_every_field_and_nothing_more():
    schema = motion_brief.BRIEF_SCHEMA
    # (the parts are worked out, and a graphic's stretch: neither is asked for)
    assert set(schema["required"]) == set(schema["properties"]) == set(GOOD) - {"parts"}
    assert schema["additionalProperties"] is False
    graphic = schema["properties"]["graphics"]["items"]
    assert set(graphic["required"]) == set(graphic["properties"]) == set(FLAME)
    assert graphic["additionalProperties"] is False
    assert graphic["properties"]["size"]["enum"] == list(motion_brief.SIZES)
    assert graphic["properties"]["move"]["enum"] == list(motion_brief.MOVES)
    assert graphic["properties"]["kind"]["enum"] == list(motion_brief.KINDS)
    assert graphic["properties"]["anchor"]["enum"] == list(motion_graphics.ANCHORS)
    assert schema["properties"]["feeling"]["enum"] == ["", *motion_edit.FEELINGS]
    row = schema["properties"]["rows"]["items"]
    assert set(row["required"]) == set(row["properties"]) == {"row", "choices"} and row["additionalProperties"] is False
    assert row["properties"]["row"]["enum"] == list(motion_brief.ROWS)
    # (the AI cannot name a chip there is not: one of another row is dropped, clean_brief)
    assert row["properties"]["choices"]["items"]["enum"] == list(motion_brief.CHIP_IDS)
    step = schema["properties"]["steps"]["items"]
    assert set(step["required"]) == set(step["properties"]) == {"name", "from", "to", "ease", "does"}
    assert step["properties"]["ease"]["enum"] == list(motion_brief.STEP_EASES) and step["additionalProperties"] is False
    cell = step["properties"]["does"]["items"]
    assert set(cell["required"]) == set(cell["properties"]) == {"target", "text"}
    ask = schema["properties"]["impossible"]["items"]
    assert set(ask["required"]) == set(ask["properties"]) == {"asked", "why"}
    # every choice of a row is named to the AI
    about = row["properties"]["choices"]["description"]
    assert all(f"{r}: " in about and all(c in about for c in motion_brief.CHOICES[r]) for r in motion_brief.ROWS)


def test_importing_the_module_reads_no_catalog_file():
    # the engine's bundle notes the files read (engine_bundle.note_reads) after its imports: a file read at import
    # would be left out of the sources
    code = ("import sys\n"
            "opened = []\n"
            "sys.addaudithook(lambda event, args: event == 'open' and opened.append(str(args[0])))\n"
            f"sys.path.insert(0, {str(ROOT / 'pipeline')!r})\n"
            "import motion_brief\n"
            "print([p for p in opened if p.endswith('motion_graphics_reference.json')])\n")
    out = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True, cwd=ROOT)
    assert out.stdout.strip().splitlines()[-1] == "[]"


# ---- the made motion held to the brief

STILL = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}, {"frame": 6, "show": 100}, {"frame": 40, "show": 100},
         {"frame": 46, "show": 0}, {"frame": 60, "show": 0}]


def _ball(name="note", anchor="spot", radius=0.5, keys=STILL):
    """A red ball about the anchor, shown from frame 6 to 40."""
    return {"name": name, "anchor": anchor, "pieces": [{
        "pivot": [0.0, 0.0], "shapes": [{"type": "circle", "cx": 0.0, "cy": 0.0, "r": radius, "fill": "#F2463A"}],
        "keys": copy.deepcopy(keys)}]}


def _edit(*graphics, frames=60, **more):
    """An edit layer cleaned as clean_edit leaves it, with the graphics."""
    import motion_edit
    edit, _ = motion_edit.clean_edit({**from_rest(frames), "graphics": list(graphics), **more}, None)
    return edit


def _brief(**graphic):
    """GOOD with its mark (note) changed and shown through the whole motion (no stretch to hide it outside of)."""
    return {**GOOD, "graphics": [GOOD["graphics"][0], {**GOOD["graphics"][1], "from": 0, "to": 60, **graphic}]}


def _graphic(edit, name):
    return next(g for g in edit["graphics"] if g["name"] == name)


def _first_centre(g, frames):
    ref = motion_graphics.reference()
    for f in range(frames + 1):
        seen = [motion_graphics.place(motion_graphics._piece_corners(p), p["pivot"],
                                      motion_graphics.values_at(p["keys"], f), ref["r"], ref["anchors"][g["anchor"]])
                for p in g["pieces"] if motion_graphics.values_at(p["keys"], f)["show"] >= motion_graphics.SEEN]
        if seen:
            pts = np.concatenate(seen)
            centre = (pts.min(axis=0) + pts.max(axis=0)) / 2
            return (centre - ref["anchors"][g["anchor"]]) / ref["r"]
    return None


def test_a_mark_takes_the_briefs_place_and_size():
    edit = _edit(_ball())
    out, fixes = motion_brief.apply_brief(edit, _brief(size="double", at=[1.0, -0.5]))
    g = _graphic(out, "note")
    target = motion_brief.size_target("double")
    assert 0.75 * target <= motion_graphics.graphic_size(g, 60) <= 1.25 * target
    assert _first_centre(g, 60) == pytest.approx([1.0, -0.5], abs=0.1)
    assert any("크기" in f for f in fixes) and any("자리" in f for f in fixes)
    assert edit == _edit(_ball())   # (the edit given is not changed)
    # a mark already of its size at its place is left as it is
    side = motion_brief.size_target("mark") / 2 ** 0.5   # (a square's diagonal: the size)
    fits = _edit(_ball(radius=round(side / 2, 2)))
    assert motion_brief.apply_brief(fits, _brief()) == (fits, [])


def test_an_effect_is_brought_into_its_area():
    box = [-2.0, -6.0, 2.0, 0.5]
    flame = {**motion_graphics_samples.flame(), "anchor": "forehead"}   # (room on the canvas for the whole box)
    brief = _with(anchor="forehead", box=box, **{"from": 0, "to": 60})
    out, fixes = motion_brief.apply_brief(_edit(flame), brief)
    x0, y0, x1, y1 = motion_graphics.graphic_extent(_graphic(out, "flame"), 60)
    assert x0 >= box[0] - 1e-6 and y0 >= box[1] - 1e-6 and x1 <= box[2] + 1e-6 and y1 <= box[3] + 1e-6
    assert x1 - x0 >= 0.75 * (box[2] - box[0]) or y1 - y0 >= 0.75 * (box[3] - box[1])
    assert ((x0 + x1) / 2, (y0 + y1) / 2) == pytest.approx((0.0, -2.75), abs=0.02)
    assert fixes
    # a box twice the drawn extent grows it, one half of it shrinks it
    drawn = motion_graphics.graphic_extent(_graphic(_edit(flame), "flame"), 60)
    w, h = drawn[2] - drawn[0], drawn[3] - drawn[1]
    cx, cy = (drawn[0] + drawn[2]) / 2, (drawn[1] + drawn[3]) / 2
    for times, grows in ((2.0, True), (0.5, False)):
        b = [cx - times * w / 2, cy - times * h / 2, cx + times * w / 2, cy + times * h / 2]
        got = motion_graphics.graphic_extent(_graphic(motion_brief.apply_brief(
            _edit(flame), {**brief, "graphics": [{**brief["graphics"][0], "box": b}]})[0], "flame"), 60)
        assert (got[2] - got[0] > 1.5 * w) if grows else (got[2] - got[0] < 0.6 * w)
        assert ((got[0] + got[2]) / 2, (got[1] + got[3]) / 2) == pytest.approx((cx, cy), abs=0.02)


def test_the_canvas_wins_over_the_size_and_says_so():
    import motion_edit
    brief = _brief(size="head", anchor="top")
    out, fixes = motion_brief.apply_brief(_edit(_ball(anchor="top")), brief)
    g = _graphic(out, "note")
    assert motion_graphics.inside_canvas(g, 60) and any("캔버스" in f for f in fixes)
    assert motion_graphics.graphic_width(g, 60) < 0.75 * motion_brief.size_target("head")
    m = motion_edit.build(out, None, "u_b")
    assert any("고른 크기보다 작음" in w for w in motion_brief.brief_warnings(m, out, brief))


def _shows(piece, frames):
    return [motion_graphics.values_at(piece["keys"], f)["show"] for f in range(frames + 1)]


def test_a_graphic_is_hidden_outside_its_brief_span():
    import motion_edit
    brief = _with(**{"from": 20, "to": 40})
    out, fixes = motion_brief.apply_brief(_edit(motion_graphics_samples.flame()), brief)
    g = _graphic(out, "flame")
    for piece in g["pieces"]:
        shows = _shows(piece, 60)
        assert not any(shows[:19]) and not any(shows[42:]) and any(shows[20:41])
        for a, b in zip(piece["keys"], piece["keys"][1:]):
            if abs(a["show"] - b["show"]) >= motion_graphics.POP:
                assert b["frame"] - a["frame"] >= motion_graphics.SHOW_FRAMES
        assert motion_graphics.clean_piece_keys(piece["keys"], 60, [], "") == piece["keys"]
    assert any("구간" in f for f in fixes)
    m = motion_edit.build(out, None, "u_b")
    assert not [w for w in motion_brief.brief_warnings(m, out, brief) if "보이지 않음" in w]
    # a graphic never seen within its stretch is warned of
    late = _with(**{"from": 55, "to": 60})
    out, _ = motion_brief.apply_brief(_edit(motion_graphics_samples.flame()), late)
    m = motion_edit.build(out, None, "u_b")
    assert any("구간 안에서 보이지 않음" in w for w in motion_brief.brief_warnings(m, out, late))


def test_prepare_sets_the_length_and_the_anchors_by_name():
    answer = {"frames": 90, "face_span": [4, 84], "keys": [],
              "graphics": [{"name": "flame", "anchor": "spot", "pieces": []}]}
    given = copy.deepcopy(answer)
    out, fixes = motion_brief.prepare(answer, GOOD)
    assert out["frames"] == 60 and out["graphics"][0]["anchor"] == "top" and len(fixes) == 2
    assert answer == given
    assert motion_brief.prepare(out, GOOD) == (out, [])


def test_graphics_the_brief_does_not_name_are_kept_and_warned():
    import motion_edit
    fire = {**motion_graphics_samples.flame(), "name": "fire"}
    edit = _edit(fire)
    out, fixes = motion_brief.apply_brief(edit, GOOD)
    assert out == edit and fixes == []
    got = motion_brief.brief_warnings(motion_edit.build(out, None, "u_b"), out, GOOD)
    assert any("지시서에 없는 그림 fire" in w for w in got)
    assert any("지시서의 그림 flame 빠짐" in w for w in got) and any("지시서의 그림 note 빠짐" in w for w in got)


def test_moves_and_counts_off_the_brief_only_warn():
    import motion_edit
    edit = _edit(motion_graphics_samples.flame())
    m = motion_edit.build(edit, None, "u_b")

    def said(**graphic):
        brief = _with(**graphic)
        return [w for w in motion_brief.brief_warnings(m, edit, brief) if w.startswith("새 그림 flame")]
    assert any("움직임" in w for w in said(move="fall"))
    assert any("움직임" in w for w in said(move="stay"))
    assert any("개수" in w for w in said(count=3))
    assert not [w for w in said(move="rise", count=1) if "움직임" in w or "개수" in w]


def _moved(keys_of):
    """The warnings of the moves of a graphic `note` whose pieces have the keys keys_of(i) (two pieces), for each
    brief move."""
    import motion_edit
    pieces = [{"pivot": [0.0, 0.0], "shapes": [{"type": "circle", "cx": 0.0, "cy": 0.0, "r": 0.4, "fill": "#F2463A"}],
               "keys": keys_of(i)} for i in range(2)]
    edit = _edit({"name": "note", "anchor": "spot", "pieces": pieces})
    m = motion_edit.build(edit, None, "u_b")
    return {move: [w for w in motion_brief.brief_warnings(m, edit, _brief(move=move)) if "움직임" in w]
            for move in motion_brief.MOVES}


def test_a_spread_and_a_shake_are_told_from_the_others():
    def apart(i):   # the two pieces from the middle out to 1.5r either side
        side = 1.5 if i else -1.5
        return [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}, {"frame": 6, "show": 100},
                {"frame": 40, "x": side, "show": 100}, {"frame": 46, "x": side, "show": 0}, {"frame": 60, "show": 0}]

    def shaking(i):   # side to side four times
        return ([{"frame": 0, "show": 0}, {"frame": 1, "show": 0}, {"frame": 6, "show": 100}]
                + [{"frame": 10 + 6 * j, "x": 0.3 if j % 2 else -0.3, "show": 100} for j in range(5)]
                + [{"frame": 40, "show": 100}, {"frame": 46, "show": 0}, {"frame": 60, "show": 0}])
    spread = _moved(apart)
    assert not spread["spread"] and spread["shake"] and spread["rise"]
    shake = _moved(shaking)
    assert not shake["shake"] and shake["spread"] and not shake["stay"]


def test_timing_makes_room_for_its_hiding_keys_and_cleans_to_itself():
    import motion_edit
    keys = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}]
    keys += [{"frame": f, "show": 100, "x": 0.1 * (i % 2)} for i, f in enumerate([6, *range(23, 37), 50])]
    keys += [{"frame": 58, "show": 0}, {"frame": 60, "show": 0}]
    edit = _edit(_ball(keys=keys))
    out, fixes = motion_brief.apply_brief(edit, _brief(**{"from": 20, "to": 40}))
    piece = _graphic(out, "note")["pieces"][0]
    own = [k for k in piece["keys"] if not (k["frame"] in (0, 1, 59, 60) and k["show"] == 0)]
    assert len(own) <= motion_graphics.MAX_KEYS and any("상한" in f for f in fixes)
    assert motion_edit.clean_edit(out, None) == (out, [])
    shows = _shows(piece, 60)
    assert not any(shows[:19]) and not any(shows[42:])


def _eyes_from(start):
    import motion_edit
    keys = [{"frame": start - 1, "pose": {}}, {"frame": start + 10, "pose": {"eyes_wide": 1}},
            {"frame": 48, "pose": {"eyes_wide": 1}}, {"frame": 52, "pose": {}}]
    edit = _edit(keys=keys)
    return motion_edit.build(edit, None, "u_b"), edit


def test_a_timeline_bar_off_by_more_than_six_frames_warns():
    def of(row):   # (the row's cells from frame 4 to 54)
        steps = [{**STEP, "name": "a", "from": 0, "to": 4}, {**STEP, "name": "b", "from": 4, "to": 54,
                                                              "does": {row: "움직임"}},
                 {**STEP, "name": "c", "from": 54, "to": 60}]
        return motion_brief.clean_brief(brief_of(graphics=[], rows={row: [{"eyes": "wide", "mouth": "smile"}[row]]},
                                                 steps=steps), None)[0]
    brief = of("eyes")
    late = motion_brief.brief_warnings(*_eyes_from(20), brief)
    assert [w for w in late if "타이밍" in w and "눈" in w]
    assert motion_brief.brief_warnings(*_eyes_from(8), brief) == []
    still = motion_brief.brief_warnings(*_eyes_from(8), of("mouth"))
    assert [w for w in still if "입" in w]
    # (a row's bar is named as the row is)
    assert [w for w in late if w.startswith("타이밍 눈: ")]


def made(edit):
    """The motion of an edit layer as the server makes it (cleaned, then built)."""
    cleaned, _ = motion_edit.clean_edit({**edit, "face_span": [1, edit["frames"] - 1]}, None)
    return motion_edit.build(cleaned, None, "draft")


def test_a_chip_the_made_motion_never_uses_is_warned_of_without_a_base():
    b, _ = motion_brief.clean_brief(brief_of(rows={"mouth": ["open"], "body": ["g_hop"]}), None)
    edit = {"frames": 60, "keys": [{"frame": 10, "pose": {"smile": 1.0}}], "gestures": [], "marks": [], "effects": [],
            "arms": [], "graphics": []}
    said = motion_brief.brief_warnings(made(edit), edit, b)
    assert "입: 크게 벌림 없음 (만든 모션에서 쓰지 않음)" in said and "몸: 깡충 없음 (만든 모션에서 쓰지 않음)" in said
    assert not [w for w in motion_brief.brief_warnings(made(edit), edit, b, base=object()) if "만든 모션에서 쓰지 않음" in w]


def test_a_chip_is_used_when_one_of_its_materials_is():
    assert motion_brief.CHOICE_USED == 0.05 and motion_brief.ARM_USED == 5
    rows = {"head": ["lift", "lower", "tilt"], "arm_L": ["raise", "fold"], "arm_R": ["g_wave"],
            "eyes": ["squint", "e_tears"], "mouth": ["sad"], "accents": ["sigh"]}
    b, _ = motion_brief.clean_brief(brief_of(rows=rows), None)
    edit = {"frames": 60, "keys": [{"frame": 20, "pose": {"head_pitch": 0.3, "head_tilt": -0.2, "squint_R": 0.5,
                                                         "frown": 0.04}}],
            "arms": [{"frame": 20, "upper_L": 0, "fore_L": 30, "upper_R": 0, "fore_R": 0}],
            "gestures": [{"name": "wave", "frame": 0}], "effects": [{"name": "tears", "from": 10, "to": 50}],
            "marks": [{"name": "sigh", "frame": 20}], "graphics": []}
    said = [w for w in motion_brief.brief_warnings(made(edit), edit, b) if "만든 모션에서 쓰지 않음" in w]
    # (lift is head_pitch the other way; fold is fore_L the other way; frown under CHOICE_USED)
    assert sorted(said) == sorted(["고개: 들기 없음 (만든 모션에서 쓰지 않음)", "왼팔: 몸 앞으로 접기 없음 (만든 모션에서 쓰지 않음)",
                                   "입: 시무룩 없음 (만든 모션에서 쓰지 않음)"]), said


def test_a_chip_is_used_through_a_feeling_that_moves_its_channel():
    # (joy's face: its motion's smiling mouth (0.8 of it) and raised brows, and the eyes' smile it adds)
    rows = {"mouth": ["smile"], "eyes": ["smile", "wide"], "brows": ["raise", "sad"]}
    b, _ = motion_brief.clean_brief(brief_of(rows=rows, feeling="joy"), None)

    def unused(pose):
        edit = {"frames": 60, "keys": [{"frame": 20, "pose": pose}], "gestures": [], "marks": [], "effects": [],
                "arms": [], "graphics": []}
        return sorted(w for w in motion_brief.brief_warnings(made(edit), edit, b) if "만든 모션에서 쓰지 않음" in w)
    wide, sad = "눈: 크게 뜸 없음 (만든 모션에서 쓰지 않음)", "눈썹: 슬픔 없음 (만든 모션에서 쓰지 않음)"
    smile, eyes = "입: 웃음 없음 (만든 모션에서 쓰지 않음)", "눈: 웃는 눈 없음 (만든 모션에서 쓰지 않음)"
    raised = "눈썹: 올림 없음 (만든 모션에서 쓰지 않음)"
    assert unused({"expr:joy": 1.0}) == sorted([wide, sad])
    # (at the key's weight: 0.05 of joy smiles 0.04, under CHOICE_USED)
    assert unused({"expr:joy": 0.05}) == sorted([wide, sad, smile, eyes, raised])
    # (a feeling on one region moves that region's channels alone, the rest by its weight on the whole face)
    assert unused({"expr:joy@eyes": 1.0}) == sorted([wide, sad, smile, raised])
    assert unused({"expr:joy@mouth": 1.0}) == sorted([wide, sad, eyes, raised])
    assert unused({"expr:joy": 1.0, "expr:joy@mouth": 0.0}) == sorted([wide, sad, smile])
    # (the channel itself as before)
    assert unused({"smile": 0.3}) == sorted([wide, sad, eyes, raised])


def test_the_brief_s_graphics_are_the_sized_ones():
    assert motion_brief.sized(GOOD) == frozenset({"flame", "note"})
    assert motion_brief.sized({**GOOD, "graphics": []}) == frozenset()


def test_a_motion_without_graphics_keeps_its_edit_under_a_brief():
    edit = _edit()
    assert motion_brief.apply_brief(edit, GOOD) == (edit, [])


# ---- the area (사용자 설정): the box the designer draws on the preview

AREA = {"anchor": "top", "box": [-1, -3, 1, 0]}


def test_a_good_area_is_kept_and_none_is_none():
    assert motion_brief.COVER_PART == 0.5
    assert motion_brief.clean_area(AREA) == AREA
    assert motion_brief.clean_area(None) is None
    # the sides may reach as far as an effect's box does, and are kept to three decimals
    reach = motion_brief.REACH
    far = {"anchor": "spot", "box": [-reach, -reach, reach, reach]}
    assert motion_brief.clean_area(far) == far
    got = motion_brief.clean_area({"anchor": "cheek_L", "box": [-1.00049, -2.9996, 0.5, -0.00004]})
    assert got == {"anchor": "cheek_L", "box": [-1.0, -3.0, 0.5, 0.0]}
    assert str(got["box"][3]) == "0.0"   # (not -0.0)


def test_the_area_given_is_not_changed():
    area = copy.deepcopy(AREA)
    out = motion_brief.clean_area(area)
    out["box"][0] = 5
    assert area == AREA


@pytest.mark.parametrize("area", [
    {"anchor": "chin", "box": [-1, -3, 1, 0]},                       # an anchor it does not know
    {"anchor": ["top"], "box": [-1, -3, 1, 0]}, {"anchor": None, "box": [-1, -3, 1, 0]},
    {"anchor": "top", "box": [1, -3, -1, 0]},                        # the wrong way round
    {"anchor": "top", "box": [-1, 0, 1, -3]},
    {"anchor": "top", "box": [0, -3, 0, 0]},                         # no width or no height
    {"anchor": "top", "box": [-1, 0, 1, 0]},
    {"anchor": "top", "box": [0, 0, 0.0004, 1]},                     # (none at three decimals)
    {"anchor": "top", "box": [-21, -3, 1, 0]},                       # past 20 r
    {"anchor": "top", "box": [-1, -3, 1, 20.01]},
    {"anchor": "top", "box": [-1, -3, 1, "0"]},                      # not a number
    {"anchor": "top", "box": [-1, -3, 1, float("nan")]}, {"anchor": "top", "box": [-1, -3, 1, float("inf")]},
    {"anchor": "top", "box": [-1, -3, 1, True]}, {"anchor": "top", "box": [-1, -3, 1, None]},
    {"anchor": "top", "box": [-1, -3, 1, 10 ** 400]},
    {"anchor": "top", "box": [-1, -3, 1]}, {"anchor": "top", "box": [-1, -3, 1, 0, 2]},   # not four of them
    {"anchor": "top", "box": "wide"}, {"anchor": "top", "box": None},
    {"anchor": "top"}, {"box": [-1, -3, 1, 0]}, {**AREA, "extra": 1},                      # not the form
    "top", [], 3, {},
])
def test_a_wrong_area_is_refused_in_korean(area):
    # (the screen's own value, nothing paid for: it is not fitted but refused)
    with pytest.raises(ValueError, match="영역"):
        motion_brief.clean_area(area)


def test_the_text_of_an_area_for_the_ai():
    # the parts sentence only when the request carries scope parts (none from scratch or after 전체 다시)
    assert motion_brief.area_text(AREA) == "New graphics go inside this area: anchor top, box [-1, -3, 1, 0] in r (y down)."
    assert motion_brief.area_text(AREA, scoped=True) == (
        "New graphics go inside this area: anchor top, box [-1, -3, 1, 0] in r (y down). "
        "The parts it covers are the ones to change.")


def _seated(area, fresh=("flame", "note"), brief=GOOD):
    return motion_brief.seat_in_area(brief, area, fresh)


def test_an_effect_and_a_mark_are_seated_in_the_area():
    out, fixes = _seated(AREA)
    flame, note = out["graphics"]
    assert (flame["anchor"], flame["box"]) == ("top", [-1, -3, 1, 0])
    assert (note["anchor"], note["at"], note["size"]) == ("top", [0, -1.5], "mark")
    # what the area does not set is the brief's own
    for new, old in zip(out["graphics"], GOOD["graphics"]):
        for key in ("name", "what", "kind", "move", "count", "from", "to"):
            assert new[key] == old[key]
    assert (flame["at"], flame["size"]) == (GOOD["graphics"][0]["at"], GOOD["graphics"][0]["size"])
    assert (note["box"],) == (GOOD["graphics"][1]["box"],)
    assert {k: v for k, v in out.items() if k != "graphics"} == {k: v for k, v in GOOD.items() if k != "graphics"}
    # each thing changed is said, in Korean, once
    assert len(fixes) == len(set(fixes)) == 3          # flame: box; note: anchor, place (its size is "mark" already)
    assert all(f.startswith("새 그림 ") and "사용자 설정" in f for f in fixes)
    assert any("flame" in f and "영역" in f for f in fixes) and any("note" in f and "자리" in f for f in fixes)
    assert any("note" in f and "기준점" in f for f in fixes)
    # and what comes out is a brief as it should be
    assert motion_brief.clean_brief(out, None) == (out, [])


def test_a_mark_in_a_small_area_is_half_size():
    small = {"anchor": "top", "box": [-0.5, -0.5, 0.5, 0.5]}    # (a diagonal under a mark's size)
    assert math.hypot(1, 1) < motion_brief.size_target("mark")
    out, fixes = _seated(small, brief={**GOOD, "graphics": [GOOD["graphics"][0], {**GOOD["graphics"][1],
                                                                                 "size": "double"}]})
    note = out["graphics"][1]
    assert (note["at"], note["size"]) == ([0, 0], "half")
    assert any("note" in f and "크기" in f for f in fixes)
    # a box whose diagonal is a mark's or more keeps "mark"
    side = motion_brief.size_target("mark") / 2 ** 0.5 + 0.01
    big = {"anchor": "top", "box": [0, 0, side, side]}
    assert _seated(big)[0]["graphics"][1]["size"] == "mark"


def test_only_the_fresh_graphics_are_seated_in_the_area():
    out, fixes = _seated(AREA, fresh=("note",))
    assert out["graphics"][0] == GOOD["graphics"][0]                       # the flame is as it was
    assert out["graphics"][1]["anchor"] == "top" and out["graphics"][1]["at"] == [0, -1.5]
    assert all("flame" not in f for f in fixes)
    out, fixes = _seated(AREA, fresh=())
    assert (out, fixes) == (GOOD, [])
    out, fixes = _seated(AREA, fresh=("smoke",))                           # (a name the brief has not got)
    assert (out, fixes) == (GOOD, [])


def test_the_brief_seated_in_the_area_is_a_copy():
    brief = copy.deepcopy(GOOD)
    out, _ = _seated(AREA, brief=brief)
    out["graphics"][0]["box"][0] = 9
    out["parts"].append("eyes")
    assert brief == GOOD


def test_a_graphic_already_in_the_area_is_not_said():
    out, _ = _seated(AREA)
    again, fixes = motion_brief.seat_in_area(out, AREA, ("flame", "note"))
    assert (again, fixes) == (out, [])


def test_the_ai_s_own_area_for_a_fresh_effect_is_the_designers_and_said():
    # the AI may give a new effect another area or anchor than the one the designer drew: the drawn one wins
    drawn = {"anchor": "forehead", "box": [-2, -2, 2, 1]}
    out, fixes = _seated(drawn, fresh=("flame",))
    flame = out["graphics"][0]
    assert (flame["anchor"], flame["box"]) == ("forehead", [-2, -2, 2, 1])
    assert any("기준점" in f and "top" in f and "forehead" in f for f in fixes)
    assert any("영역" in f and "[-2, -6, 2, 0.5]" in f and "[-2, -2, 2, 1]" in f for f in fixes)


def test_a_mark_s_place_stays_within_its_reach():
    far = {"anchor": "spot", "box": [15, -20, 20, -15]}                     # (its middle is past 8 r)
    out, fixes = _seated(far, fresh=("note",))
    assert out["graphics"][1]["at"] == [motion_graphics.COORD, -motion_graphics.COORD]
    assert motion_brief.clean_brief(out, None)[1] == []
    assert any("note" in f and "자리" in f and f"{motion_graphics.COORD:g}r" in f for f in fixes)


def test_the_area_s_graphics_make_a_brief_the_made_motion_is_held_to():
    flame = {**motion_graphics_samples.flame(), "anchor": "forehead"}
    area = {"anchor": "forehead", "box": [-2.0, -6.0, 2.0, 0.5]}
    brief = motion_brief.area_brief([flame], area, 60)
    # (only its length and its graphics mean anything: apply_brief reads those; the rest is the brief's form, empty)
    assert brief == {"parts": [], "frames": 60, "action": "", "feeling": None, "rows": {},
                     "graphics": brief["graphics"], "steps": [], "repeat": None, "extra": "", "impossible": [],
                     "note": ""}
    g, = brief["graphics"]
    assert g == {**motion_brief.default_graphic("flame", "flame", "effect", 60), "anchor": "forehead",
                 "box": [-2.0, -6.0, 2.0, 0.5]}
    drawn = motion_graphics.graphic_extent(_graphic(_edit(flame), "flame"), 60)
    out, fixes = motion_brief.apply_brief(_edit(flame), brief, motion_brief.AREA_WORDS, grow=False)
    x0, y0, x1, y1 = motion_graphics.graphic_extent(_graphic(out, "flame"), 60)
    box = area["box"]
    assert x0 >= box[0] - 1e-6 and y0 >= box[1] - 1e-6 and x1 <= box[2] + 1e-6 and y1 <= box[3] + 1e-6
    # (it fits the box as drawn: kept as big as it is, the area being bigger)
    assert x1 - x0 == pytest.approx(drawn[2] - drawn[0], abs=0.02) and y1 - y0 == pytest.approx(drawn[3] - drawn[1],
                                                                                              abs=0.02)
    assert not any("배로" in f for f in fixes), fixes


def test_a_small_new_graphic_keeps_its_size_and_is_centred_in_a_big_area():
    # 바로 만들기 with a box much bigger than the flame (and away from it): only moved to the box's middle, never grown
    flame = {**motion_graphics_samples.flame(), "anchor": "forehead"}
    drawn = motion_graphics.graphic_extent(_graphic(_edit(flame), "flame"), 60)
    w, h = drawn[2] - drawn[0], drawn[3] - drawn[1]
    box = [3.0, -8.0, round(3.0 + 3 * w, 3), round(-8.0 + 3 * h, 3)]
    brief = motion_brief.area_brief([flame], {"anchor": "forehead", "box": box}, 60)
    out, fixes = motion_brief.apply_brief(_edit(flame), brief, motion_brief.AREA_WORDS, grow=False)
    x0, y0, x1, y1 = motion_graphics.graphic_extent(_graphic(out, "flame"), 60)
    assert x1 - x0 == pytest.approx(w, abs=0.02) and y1 - y0 == pytest.approx(h, abs=0.02)
    assert (x0 + x1) / 2 == pytest.approx((box[0] + box[2]) / 2, abs=0.01)
    assert (y0 + y1) / 2 == pytest.approx((box[1] + box[3]) / 2, abs=0.01)
    assert not any("배로" in f for f in fixes) and any("옮김" in f for f in fixes), fixes
    # a brief's own box (the brief path) still fills FILL of it, as before
    grown, said = motion_brief.apply_brief(_edit(flame), brief)
    x0, y0, x1, y1 = motion_graphics.graphic_extent(_graphic(grown, "flame"), 60)
    assert x1 - x0 >= motion_brief.FILL * (box[2] - box[0]) - 1e-6 or y1 - y0 >= motion_brief.FILL * (box[3] - box[1])
    assert any("배로" in f for f in said), said


def test_an_area_smaller_than_what_was_drawn_brings_it_in_and_says_so():
    flame = {**motion_graphics_samples.flame(), "anchor": "forehead"}
    drawn = motion_graphics.graphic_extent(_graphic(_edit(flame), "flame"), 60)
    w, h = drawn[2] - drawn[0], drawn[3] - drawn[1]
    cx, cy = (drawn[0] + drawn[2]) / 2 + 3, (drawn[1] + drawn[3]) / 2    # (and off to the side)
    box = [round(cx - w / 4, 3), round(cy - h / 4, 3), round(cx + w / 4, 3), round(cy + h / 4, 3)]
    brief = motion_brief.area_brief([flame], {"anchor": "forehead", "box": box}, 60)
    out, fixes = motion_brief.apply_brief(_edit(flame), brief)
    x0, y0, x1, y1 = motion_graphics.graphic_extent(_graphic(out, "flame"), 60)
    assert x0 >= box[0] - 1e-6 and y0 >= box[1] - 1e-6 and x1 <= box[2] + 1e-6 and y1 <= box[3] + 1e-6
    assert x1 - x0 < 0.6 * w
    assert any("flame" in f and "배로" in f for f in fixes) and any("flame" in f and "옮김" in f for f in fixes)


def test_the_area_s_other_anchor_is_taken_and_said():
    flame = motion_graphics_samples.flame()                                # (on "top")
    area = {"anchor": "forehead", "box": [-2.0, -6.0, 2.0, 0.5]}
    out, fixes = motion_brief.apply_brief(_edit(flame), motion_brief.area_brief([flame], area, 60))
    g = _graphic(out, "flame")
    assert g["anchor"] == "forehead" and any("기준점" in f for f in fixes)
    x0, y0, x1, y1 = motion_graphics.graphic_extent(g, 60)
    assert x0 >= -2.0 - 1e-6 and y0 >= -6.0 - 1e-6 and x1 <= 2.0 + 1e-6 and y1 <= 0.5 + 1e-6


def test_graphics_the_area_brief_does_not_name_are_not_touched():
    # (the base's or the draft's graphics: only the new ones are brought into the area)
    new = {**motion_graphics_samples.flame(), "anchor": "forehead"}
    old = {**motion_graphics_samples.flame(), "name": "fire", "anchor": "top"}
    area = {"anchor": "forehead", "box": [-1.0, -2.0, 1.0, 0.0]}
    edit = _edit(old, new)
    out, _ = motion_brief.apply_brief(edit, motion_brief.area_brief([new], area, 60))
    assert _graphic(out, "fire") == _graphic(edit, "fire")
    assert _graphic(out, "flame") != _graphic(edit, "flame")


def test_the_area_brief_has_a_graphic_for_each_new_one_and_no_more_than_a_motion_has():
    one = lambda n: {"name": n, "anchor": "top", "pieces": []}     # noqa: E731 - (only the names are read)
    names = ["a", "b", "c", "d", "e", "f"]
    got = motion_brief.area_brief([one(n) for n in names], AREA, 60)["graphics"]
    assert [g["name"] for g in got] == names[:motion_graphics.MAX_GRAPHICS]
    assert all(g["kind"] == "effect" and g["box"] == AREA["box"] and g["anchor"] == "top" for g in got)
    assert motion_brief.area_brief([], AREA, 60)["graphics"] == []
    # a name twice is one graphic; what is no graphic is left out
    got = motion_brief.area_brief([one("a"), one("a"), "x", None, {"pieces": []}, {"name": 3}], AREA, 60)["graphics"]
    assert [g["name"] for g in got] == ["a"]
    assert motion_brief.apply_brief(_edit(), motion_brief.area_brief([], AREA, 60)) == (_edit(), [])


def test_a_make_held_to_the_area_says_the_area_not_a_brief():
    flame = motion_graphics_samples.flame()                                # (on "top")
    area = {"anchor": "forehead", "box": [-1.0, -2.0, 1.0, 0.0]}
    brief = motion_brief.area_brief([flame], area, 60)
    out, fixes = motion_brief.apply_brief(_edit(flame), brief, motion_brief.AREA_WORDS, grow=False)
    assert fixes and not any("지시서" in f for f in fixes), fixes
    assert "새 그림 flame: 기준점 top → forehead (사용자 설정의 박스의 기준점)" in fixes
    assert any(f.startswith("새 그림 flame: 사용자 설정의 박스 [-1, -2, 1, 0]에 맞춰 ") for f in fixes), fixes
    assert "새 그림 flame: 보이는 범위의 가운데를 사용자 설정의 박스 가운데로 옮김" in fixes
    # the same fit as a brief's, and a brief's own words as before
    same, said = motion_brief.apply_brief(_edit(flame), brief)
    assert same == out and len(said) == len(fixes)
    assert "새 그림 flame: 기준점 top → forehead (지시서의 기준점)" in said
    assert "새 그림 flame: 보이는 범위의 가운데를 지시서 영역의 가운데로 옮김" in said
    assert any(f.startswith("새 그림 flame: 지시서의 영역 [-1, -2, 1, 0]에 맞춰 ") for f in said), said


# ---- an existing mark brought in as a new graphic (기호 가져와서 고치기)

IMPORT_NAMES = ["anger", "exclaim", "question", "sorrydrop", "thought", "bulb", "twinkle", "swirl", "zzz", "star"]


def test_the_marks_that_can_be_brought_in_are_the_reference_marks():
    assert tuple(motion_brief.IMPORTABLE) == motion_graphics.REFERENCE_MARKS
    assert list(motion_brief.IMPORTABLE.values()) == IMPORT_NAMES
    assert all(motion_graphics.NAME.fullmatch(n) for n in IMPORT_NAMES)
    assert set(motion_graphics.reference()["marks"]) == set(motion_brief.IMPORTABLE)


def test_a_mark_is_called_as_the_clip_that_plays_it_is():
    assert motion_brief.mark_label("twinkle_a") == "반짝반짝"
    assert motion_brief.mark_label("star_a") == "도는 별"
    assert motion_brief.mark_label("anger") == "빠직"
    assert all(motion_brief.mark_label(m) for m in motion_brief.IMPORTABLE)
    with pytest.raises(ValueError, match="기호"):
        motion_brief.mark_label("heartbeat")


def test_a_mark_from_the_screen_is_checked():
    assert motion_brief.clean_mark(None) is None
    assert motion_brief.clean_mark("sorry_drop") == "sorry_drop"
    for bad in ("nope", "", "heartbeat", "sorrydrop", 3, ["anger"], {"anger": 1}, True):
        with pytest.raises(ValueError, match="기호"):
            motion_brief.clean_mark(bad)


@pytest.mark.parametrize("mark", list(motion_brief.IMPORTABLE))
def test_a_mark_brought_in_is_a_graphic_that_needs_no_fixing(mark):
    g = motion_brief.imported_graphic(mark, 60, [4, 54])
    ref = motion_graphics.reference()["marks"][mark]
    assert g["name"] == motion_brief.IMPORTABLE[mark] and g["anchor"] == ref["anchor"]
    assert len(g["pieces"]) == 1 and g["pieces"][0]["pivot"] == [0, 0]
    shapes = g["pieces"][0]["shapes"]
    assert shapes == motion_brief.imported_shapes(mark)
    if mark not in ("thought", "swirl"):   # (these two are cut into more shapes: test_a_path_too_long_for_a_shape...)
        assert shapes == ref["shapes"]
    fixes = []
    (cleaned,) = motion_graphics.clean_graphics([copy.deepcopy(g)], 60, fixes)
    assert fixes == []
    # (cleaning writes an opacity of 1 on a shape that has none and rounds a line's width to two decimals, the swirl's
    # 0.216: nothing else is touched)
    rounded = [{"opacity": 1.0, **s, **({"width": round(s["width"], 2)} if "width" in s else {})} for s in shapes]
    assert cleaned["pieces"][0]["shapes"] == rounded
    assert {**cleaned, "pieces": [{**cleaned["pieces"][0], "shapes": shapes}]} == g
    keys = g["pieces"][0]["keys"]
    shown = [motion_graphics.values_at(keys, f)["show"] for f in range(61)]
    assert shown[0] == shown[1] == shown[59] == shown[60] == 0
    assert all(shown[f] == 100 for f in range(4, 55))              # (all through the face span)
    assert all(k["x"] == 0 and k["y"] == 0 and k["rotate"] == 0 and k["scale"] == 100 for k in keys)


def test_a_path_too_long_for_a_shape_is_cut_into_shapes_that_draw_the_same():
    limit = motion_graphics.MAX_COMMANDS
    parse = lambda s: motion_graphics._parse_d(s["d"], "")   # noqa: E731
    # the thought bubble: a fill of seven subpaths, cut between two of them
    ref = motion_graphics.reference()["marks"]["thought"]["shapes"]
    got = motion_brief.imported_shapes("thought")
    assert len(parse(ref[0])) > limit and len(got) == len(ref) + 1
    assert all(len(parse(s)) <= limit for s in got) and got[1:] != ref[1:]
    assert {k: v for k, v in got[0].items() if k != "d"} == {k: v for k, v in got[1].items() if k != "d"} \
        == {k: v for k, v in ref[0].items() if k != "d"}
    assert parse(got[0]) + parse(got[1]) == parse(ref[0])
    assert all(parse(s)[0][0] == "M" and parse(s)[-1][0] == "Z" for s in got[:2])
    assert got[2:] == ref[1:]
    # the swirl: a line of one subpath, cut in it; the second shape takes up where the first stopped
    ref = motion_graphics.reference()["marks"]["swirl"]["shapes"]
    got = motion_brief.imported_shapes("swirl")
    assert got[0] == ref[0] and len(got) == len(ref) + 1
    first, second = parse(got[1]), parse(got[2])
    assert len(first) == limit and len(second) == len(parse(ref[1])) - limit + 1
    assert second[0] == ("M", [first[-1][1][-1]])
    assert first + second[1:] == parse(ref[1])
    assert {k: v for k, v in got[1].items() if k != "d"} == {k: v for k, v in got[2].items() if k != "d"}
    # a path that is short enough, and a circle, are as they are
    assert motion_brief._split_path(ref[0]) == [ref[0]]
    circle = {"type": "circle", "cx": 0, "cy": 0, "r": 1, "fill": "#FFC928"}
    assert motion_brief._split_path(circle) == [circle]


def test_the_ai_is_told_of_the_shapes_the_graphic_has():
    for mark in ("anger", "thought", "swirl"):
        text = motion_brief.mark_text(mark)
        assert json.dumps(motion_brief.imported_shapes(mark), ensure_ascii=False) in text
        assert f'new graphic "{motion_brief.IMPORTABLE[mark]}"' in text and motion_brief.mark_label(mark) in text
        assert "\n" not in text
    # where a shape was cut into several (thought, swirl) it is told they are one picture; the others' text is as it was
    for mark in motion_brief.IMPORTABLE:
        text = motion_brief.mark_text(mark)
        cut = mark in ("thought", "swirl")
        assert (motion_brief.SPLIT_TEXT in text) == cut, mark
        if cut:
            assert text.count(motion_brief.SPLIT_TEXT) == 1
            assert f"]. {motion_brief.SPLIT_TEXT} Change it as the request asks (colour" in text
        else:
            shapes = json.dumps(motion_graphics.reference()["marks"][mark]["shapes"], ensure_ascii=False)
            tail = "Change it as the request asks (colour, shape, move, when it shows); keep its name."
            assert f"shapes: {shapes}. {tail}" in text
        # the clip that plays the mark is not to be played as well (it would show twice)
        assert text.endswith(" " + motion_brief.PLAY_TEXT.format(clip=motion_brief.mark_clip(mark))), mark
    assert [motion_brief.mark_clip(m) for m in ("anger", "twinkle_a", "star_a", "sorry_drop")] == \
        ["anger", "twinkle", "stars", "sorry_drop"]


def test_the_reference_record_is_read_once_by_a_call(monkeypatch):
    reads = []
    real = motion_graphics.reference
    monkeypatch.setattr(motion_graphics, "reference", lambda: reads.append(1) or real())
    motion_brief.imported_shapes("thought")
    assert len(reads) == 1
    reads.clear()
    motion_brief.imported_graphic("swirl", 60, [4, 54])
    assert len(reads) == 1
    reads.clear()
    motion_brief.mark_text("zzz")
    assert len(reads) == 1
    with pytest.raises(ValueError, match="기호"):
        motion_brief.mark_text("nope")
    with pytest.raises(ValueError, match="기호"):
        motion_brief.mark_text(None)


def test_a_mark_brought_in_is_a_copy_of_the_record():
    g = motion_brief.imported_graphic("anger", 60, [4, 54])
    g["pieces"][0]["shapes"][0]["stroke"] = "#000000"
    g["pieces"][0]["pivot"][0] = 3
    again = motion_brief.imported_graphic("anger", 60, [4, 54])
    assert again["pieces"][0]["shapes"] == motion_graphics.reference()["marks"]["anger"]["shapes"]
    assert again["pieces"][0]["pivot"] == [0, 0]


@pytest.mark.parametrize("frames, span", [(60, None), (60, [0, 60]), (60, [1, 59]), (60, [20, 30]), (30, [1, 29]),
                                          (30, (4, 24)), (120, [10, 110])])
def test_a_mark_brought_in_is_shown_whatever_the_face_span(frames, span):
    g = motion_brief.imported_graphic("bulb", frames, span)
    keys = g["pieces"][0]["keys"]
    shown = [motion_graphics.values_at(keys, f)["show"] for f in range(frames + 1)]
    assert shown[0] == shown[-1] == 0 and shown[1] == shown[-2] == 0
    assert max(shown) == 100
    on = [f for f, s in enumerate(shown) if s > 0]
    if span:   # (it is up inside the span and only a few frames off it)
        assert all(span[0] - 3 <= f <= span[1] + 3 for f in on)
    fixes = []
    (cleaned,) = motion_graphics.clean_graphics([copy.deepcopy(g)], frames, fixes)
    assert fixes == [] and cleaned["pieces"][0]["keys"] == keys


def test_a_mark_that_cannot_be_brought_in_is_refused():
    with pytest.raises(ValueError, match="기호"):
        motion_brief.imported_graphic("nope", 60, [4, 54])
    with pytest.raises(ValueError, match="기호"):
        motion_brief.imported_graphic(None, 60, [4, 54])


def _mark_brief(graphics=(), rows=None, **change):
    """A cleaned brief of one step (0 to 60) with these graphics shown in it and these rows (moving in it)."""
    rows = rows or {}
    does = {**{row: "움직임" for row, chips in rows.items() if chips}, **{f"graphic:{g['name']}": "보임" for g in graphics}}
    parts = [p for row, chips in rows.items() for c in chips for p in motion_brief.choice_parts(row, c)]
    return {"parts": [*dict.fromkeys(parts), *(f"graphic:{g['name']}" for g in graphics)], "frames": 60, "action": "",
            "feeling": None, "rows": rows, "graphics": list(graphics),
            "steps": [{"name": "전체", "from": 0, "to": 60, "ease": "smooth", "does": does}], "repeat": None,
            "extra": "", "impossible": [], "note": "", **change}


def test_a_mark_the_brief_has_not_got_is_added_as_a_mark():
    brief = _mark_brief()
    out, fixes = motion_brief.ensure_mark_in_brief(brief, "twinkle_a", None)
    assert brief == _mark_brief()                                           # (the brief given is not changed)
    assert len(out["graphics"]) == 1 and len(fixes) == 1
    g = out["graphics"][0]
    # (with no area it keeps its own size, at the place it is drawn: its first seen centre, in r from the anchor)
    centre = _first_centre(motion_brief.imported_graphic("twinkle_a", 60, None), 60)
    assert g == {**motion_brief.default_graphic("twinkle", "반짝반짝", "mark", 60), "anchor": "spot", "size": "own",
                 "at": pytest.approx(list(centre), abs=1e-3)}
    assert g["at"] != [0, 0] and all(round(v, 3) == v for v in g["at"])
    assert "twinkle" in fixes[0] and "반짝반짝" in fixes[0]
    # (shown in every step, and among the parts)
    assert out["steps"][0]["does"] == {"graphic:twinkle": "보임"} and out["parts"] == ["graphic:twinkle"]
    # its anchor is the mark's own (the stars sit over the head)
    out, _ = motion_brief.ensure_mark_in_brief(brief, "star_a", None)
    assert out["graphics"][0]["anchor"] == "top" and out["graphics"][0]["name"] == "star"
    # and what comes out is a brief as it should be
    assert motion_brief.clean_brief(out, None) == (out, [])
    for mark in motion_brief.IMPORTABLE:
        out, _ = motion_brief.ensure_mark_in_brief(brief, mark, None)
        assert motion_brief.clean_brief(out, None) == (out, [])


def test_a_graphic_of_the_mark_the_brief_has_already_is_left_as_it_is_with_no_area():
    brief = _mark_brief(graphics=[{**GOOD["graphics"][1], "name": "anger", "at": [1, 1], "size": "double"}])
    assert motion_brief.ensure_mark_in_brief(brief, "anger", None) == (brief, [])
    # no mark: nothing, area or not
    assert motion_brief.ensure_mark_in_brief(brief, None, AREA) == (brief, [])
    assert motion_brief.ensure_mark_in_brief(brief, None, None) == (brief, [])


def test_a_graphic_of_the_mark_the_brief_has_already_fills_the_area_as_an_effect():
    # (the server seats the brief's new graphics in the area, the mark brought in among them, then makes sure of it)
    area = {"anchor": "forehead", "box": [0, 0, 7, 7]}
    effect = {**FLAME, "name": "anger", "anchor": "top", "box": [-2.0, -6.0, 2.0, 0.5], "from": 0, "to": 60}
    mark = {**NOTE, "name": "anger", "at": [1, 1], "size": "own", "from": 0, "to": 60}
    for given in (effect, mark):
        brief, seated = motion_brief.seat_in_area(_mark_brief(graphics=[given]), area, ["anger"], "anger")
        out, fixes = motion_brief.ensure_mark_in_brief(brief, "anger", area)
        assert (out, fixes) == (brief, [])          # (seated already: nothing changed again, nothing said twice)
        g = out["graphics"][0]
        assert (g["kind"], g["anchor"], g["box"], g["at"], g["size"]) == \
            ("effect", "forehead", [0, 0, 7, 7], [0, 0], "mark"), given["kind"]
        assert {k: g[k] for k in ("name", "what", "move", "count", "from", "to")} == \
            {k: given[k] for k in ("name", "what", "move", "count", "from", "to")}
        assert len(seated) == len(set(seated)) and all(f.startswith("새 그림 anger: ") for f in seated)
        assert any("종류" in f and "mark → effect" in f and "사용자 설정" in f for f in seated) == (given is mark)
        assert any("기준점" in f for f in seated) and any("영역" in f for f in seated)
        assert not any("크기" in f or "자리" in f for f in seated)          # (no size name, no place: the box)
        assert motion_brief.clean_brief(out, None) == (out, [])
    # not seated first (the base's graphic of it, or a brief the designer sent): seated here, each change said once
    unseated = _mark_brief(graphics=[mark])
    out, fixes = motion_brief.ensure_mark_in_brief(unseated, "anger", area)
    g = out["graphics"][0]
    assert (g["kind"], g["anchor"], g["box"]) == ("effect", "forehead", [0, 0, 7, 7])
    assert len(fixes) == 3 and any("종류" in f for f in fixes) and any("기준점" in f for f in fixes) \
        and any("영역" in f for f in fixes)
    assert unseated == _mark_brief(graphics=[mark]) and unseated["graphics"][0] == mark
    # a mark of the brief's own (no mark brought in, or another one) is seated as a mark
    for picked in (None, "exclaim"):
        out, _ = motion_brief.seat_in_area(_mark_brief(graphics=[mark]), area, ["anger"], picked)
        assert out["graphics"][0]["kind"] == "mark" and out["graphics"][0]["at"] == [3.5, 3.5]


def test_the_added_mark_joins_the_parts_to_change():
    brief = _mark_brief(rows={"mouth": ["smile"]})
    assert motion_brief.clean_brief(brief, None) == (brief, [])
    out, fixes = motion_brief.ensure_mark_in_brief(brief, "anger", None)
    assert out["parts"] == ["mouth", "graphic:anger"] and len(fixes) == 1   # (worked out again: not said)
    assert out["steps"][0]["does"] == {"mouth": "움직임", "graphic:anger": "보임"}
    assert motion_brief.clean_brief(out, None) == (out, [])
    # shown in every step there is
    steps = [{**STEP, "name": "a", "from": 0, "to": 20, "does": {"mouth": "웃음"}},
             {**STEP, "name": "b", "from": 20, "to": 60, "does": {}}]
    out, _ = motion_brief.ensure_mark_in_brief({**brief, "steps": steps}, "anger", None)
    assert [s["does"] for s in out["steps"]] == [{"mouth": "웃음", "graphic:anger": "보임"}, {"graphic:anger": "보임"}]


def test_the_added_mark_takes_the_place_of_the_last_when_the_brief_is_full():
    others = [{**NOTE, "name": f"g{i}", "from": 0, "to": 60} for i in range(motion_graphics.MAX_GRAPHICS)]
    brief = _mark_brief(graphics=others, rows={"eyes": ["wide"]})
    assert motion_brief.clean_brief(brief, None) == (brief, [])
    out, fixes = motion_brief.ensure_mark_in_brief(brief, "anger", None)
    assert [g["name"] for g in out["graphics"]] == ["g0", "g1", "g2", "anger"]
    assert out["steps"][0]["does"] == {"eyes": "움직임", "graphic:g0": "보임", "graphic:g1": "보임",
                                       "graphic:g2": "보임", "graphic:anger": "보임"}
    assert out["parts"] == ["eyes", "graphic:g0", "graphic:g1", "graphic:g2", "graphic:anger"]
    assert any("g3" in f for f in fixes)
    assert motion_brief.clean_brief(out, None) == (out, [])


@pytest.mark.parametrize("box", [
    [-0.5, -0.5, 0.5, 0.5],                       # smaller than any size name
    [-3, -3, 3, 3],                               # 6 r: no size name between a mark (3.46) and twice it
    [-1, -6, 1, 6],                               # thin and long
    [-7, -7, 7, 7],
    [15, -20, 20, -15],                           # far from the anchor (its middle past a mark's reach)
])
def test_the_added_mark_fills_the_area_as_an_effect(box):
    area = {"anchor": "forehead", "box": box}
    out, fixes = motion_brief.ensure_mark_in_brief(_mark_brief(), "star_a", area)
    g = out["graphics"][0]
    # an effect whose box is the area (made to fill it when the make is held to the brief), the rest the default's
    assert g == {**motion_brief.default_graphic("star", "도는 별", "effect", 60), "anchor": "forehead", "box": box}
    # said once, in one line: the graphic added and how it is seated
    assert len(fixes) == 1 and all(w in fixes[0] for w in ("star", "도는 별", "사용자 설정", "forehead")), fixes
    assert motion_brief.clean_brief(out, None) == (out, [])


def test_the_area_the_added_mark_fills_is_checked():
    with pytest.raises(ValueError, match="영역"):
        motion_brief.ensure_mark_in_brief(_mark_brief(), "anger", {"anchor": "chin", "box": [0, 0, 1, 1]})
    with pytest.raises(ValueError, match="기호"):
        motion_brief.ensure_mark_in_brief(_mark_brief(), "nope", None)


# ---- a mark's own size (the size it is drawn in)

def test_a_mark_s_own_size_is_a_size_name_with_no_size_in_r():
    assert motion_brief.OWN == "own" and motion_brief.SIZES == (*motion_brief.SIZES_IN_R, "own")
    assert motion_brief.SIZES_IN_R == ("half", "mark", "double", "head")
    assert motion_brief.BRIEF_SCHEMA["properties"]["graphics"]["items"]["properties"]["size"]["enum"] == \
        list(motion_brief.SIZES)
    # (asking for its size is refused, in Korean: the callers go through SIZES_IN_R)
    with pytest.raises(ValueError, match="own"):
        motion_brief.size_target("own")
    assert all(motion_brief.size_target(s) > 0 for s in motion_brief.SIZES_IN_R)
    with pytest.raises(ValueError, match="크기"):
        motion_brief.size_target("huge")
    assert set(motion_brief.SIZE_TEXT) == set(motion_brief.SIZE_LABELS) == set(motion_brief.SIZES)
    # a brief with it is kept as it is
    brief = {**GOOD, "graphics": [GOOD["graphics"][0], {**GOOD["graphics"][1], "size": "own"}]}
    assert motion_brief.clean_brief(brief, None) == (brief, [])
    # and told to the AI as the size it is drawn in, not as a number
    text = motion_brief.brief_text(brief)
    assert "at the size it is drawn in" in text and "r across (the size" not in text


def test_a_mark_of_its_own_size_is_not_resized_and_not_warned_of():
    import motion_edit
    big = _edit(_ball(radius=3))
    assert motion_graphics.graphic_size(_graphic(big, "note"), 60) > 1.25 * motion_brief.size_target("mark")
    out, fixes = motion_brief.apply_brief(big, _brief(size="mark"))
    assert any("크기" in f for f in fixes) and out != big                            # (a mark of a size is scaled)
    brief = _brief(size="own")
    assert motion_brief.apply_brief(big, brief) == (big, [])
    # its place is still held (the brief's `at` is where it sits)
    out, fixes = motion_brief.apply_brief(big, _brief(size="own", at=[2.0, 1.0]))
    assert fixes and all("크기" not in f for f in fixes) and any("자리" in f for f in fixes)
    assert motion_graphics.graphic_size(_graphic(out, "note"), 60) == \
        pytest.approx(motion_graphics.graphic_size(_graphic(big, "note"), 60), abs=0.02)
    # a mark far smaller than any size (the canvas won) has no size to fall short of
    small = _edit(_ball(radius=0.2))
    m = motion_edit.build(small, None, "u_b")
    assert not any("크기" in w for w in motion_brief.brief_warnings(m, small, brief))
    assert any("고른 크기보다 작음" in w for w in motion_brief.brief_warnings(m, small, _brief(size="double")))


@pytest.mark.parametrize("mark", list(motion_brief.IMPORTABLE))
def test_a_mark_brought_in_with_no_area_is_held_to_the_brief_as_drawn(mark):
    brief, _ = motion_brief.ensure_mark_in_brief(_mark_brief(), mark, None)
    assert brief["graphics"][0]["size"] == "own"
    edit = _edit(motion_brief.imported_graphic(mark, 60, [4, 54]))
    out, fixes = motion_brief.apply_brief(edit, brief)
    assert fixes == [] and out == edit
    assert motion_brief.brief_warnings(None, edit, brief) == []   # (no timeline bar: no motion to look at)


@pytest.mark.parametrize("mark", list(motion_brief.IMPORTABLE))
def test_a_mark_brought_in_fills_a_box_alike_with_a_brief_or_without(mark):
    """A 6 r square box (no size name fits it: a mark is 3.46 r, twice it 6.93): the mark brought in comes out the
    same size on every path. The brief's (an effect of the box, held to it) and 바로 만들기's (area_brief, made to fill)
    alike, in the box's middle, filling it; the preview's (catalog/studio/brief.js markAt: its shapes' extent fitted
    to the box) the same but for its lines, which the preview scales and the server keeps as thick."""
    area = {"anchor": "spot", "box": [-3.0, -3.0, 3.0, 3.0]}
    edit = _edit(motion_brief.imported_graphic(mark, 60, [4, 54]))
    brief, _ = motion_brief.ensure_mark_in_brief(_mark_brief(), mark, area)
    by_brief, _ = motion_brief.apply_brief(edit, brief)
    name = motion_brief.IMPORTABLE[mark]
    held = motion_brief.area_brief([_graphic(edit, name)], area, 60)
    direct, _ = motion_brief.apply_brief(edit, held, motion_brief.AREA_WORDS, grow=True)
    got = motion_graphics.graphic_extent(_graphic(by_brief, name), 60)
    assert got == pytest.approx(motion_graphics.graphic_extent(_graphic(direct, name), 60), abs=1e-3)
    x0, y0, x1, y1 = got
    assert -3 <= x0 and -3 <= y0 and x1 <= 3 and y1 <= 3 and max(x1 - x0, y1 - y0) >= 0.9 * 6, (mark, got)
    # the preview's: the box around its shapes, scaled to touch the box's sides, in its middle
    shapes = motion_brief.imported_shapes(mark)
    boxes = np.array([motion_graphics._shape_box(s) for s in shapes])
    (a0, b0), (a1, b1) = boxes[:, :2].min(axis=0), boxes[:, 2:].max(axis=0)
    k = min(6 / (a1 - a0), 6 / (b1 - b0))
    w, h = k * (a1 - a0), k * (b1 - b0)
    lines = (k - 1) * max((s.get("width", 0) for s in shapes), default=0) / 2   # (half a line, each side)
    assert got == pytest.approx([-w / 2, -h / 2, w / 2, h / 2], abs=lines + 0.05), (mark, got)


def test_own_is_the_mark_brought_in_s_alone():
    """A mark of size own that is not the graphic of the mark brought in (no drawing of its own to keep) becomes a
    mark's size, said; the mark brought in keeps it; an effect's size is not looked at."""
    note_own = {**GOOD["graphics"][1], "size": "own"}
    brief = {**GOOD, "graphics": [GOOD["graphics"][0], note_own]}
    for mark in (None, "exclaim"):
        out, fixes = motion_brief.own_only_imported(brief, mark)
        assert out == {**brief, "graphics": [GOOD["graphics"][0], {**note_own, "size": "mark"}]}
        assert fixes == ["새 그림 note: 크기 원래 크기 → 기호만큼 (원래 크기는 가져온 기호만 씀)"]
    assert brief["graphics"][1]["size"] == "own"                               # (the brief given is not changed)
    named = {**brief, "graphics": [GOOD["graphics"][0], {**note_own, "name": "anger"}]}
    assert motion_brief.own_only_imported(named, "anger") == (named, [])
    effect = {**GOOD, "graphics": [{**GOOD["graphics"][0], "size": "own"}]}
    assert motion_brief.own_only_imported(effect, None) == (effect, [])
    assert motion_brief.own_only_imported(GOOD, None) == (GOOD, [])


def test_a_mark_is_drawn_from_the_parts_the_reference_tool_draws_it_from():
    sys.path.insert(0, str(ROOT / "tools"))
    from motion_graphics_reference import _mark_parts  # (the tool that wrote the shapes brought in)
    for mark in motion_brief.IMPORTABLE:
        assert motion_brief.drawn_parts(mark) == tuple(_mark_parts(mark)), mark
