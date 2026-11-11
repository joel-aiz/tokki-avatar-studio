import copy
import subprocess
import sys
from pathlib import Path

import pytest

import motion_brief
import motion_graphics
import motions

ROOT = Path(__file__).resolve().parent.parent

GOOD = {"parts": ["mouth", "graphic:flame"], "frames": 60, "note": "",
        "graphics": [{"name": "flame", "what": "불꽃", "kind": "effect", "anchor": "top", "at": [0, 0],
                      "box": [-2.0, -6.0, 2.0, 0.5], "size": "mark", "move": "rise", "count": 1, "from": 10, "to": 48},
                     {"name": "note", "what": "음표", "kind": "mark", "anchor": "spot", "at": [0, 0],
                      "box": [0, 0, 0, 0], "size": "mark", "move": "stay", "count": 1, "from": 20, "to": 40}],
        "timeline": [{"target": "eyes", "from": 4, "to": 54}, {"target": "graphic:flame", "from": 10, "to": 48}]}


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


@pytest.mark.parametrize("change, said", [
    ({"parts": ["toes"]}, "부위"), ({"frames": 200}, "길이"), ({"frames": 10}, "길이"),
    ({"graphics": [{**GOOD["graphics"][0], "anchor": "chin"}]}, "기준점"),
    ({"graphics": [{**GOOD["graphics"][1], "size": "huge"}]}, "크기"),
    ({"graphics": [{**GOOD["graphics"][0], "kind": "sticker"}]}, "종류"),
    ({"graphics": [{**GOOD["graphics"][0], "box": [2, 0, -2, 1]}]}, "영역"),
    ({"graphics": [{**GOOD["graphics"][0], "box": [-30, -6, 2, 0]}]}, "영역"),
    ({"graphics": [{**GOOD["graphics"][1], "at": [0, 40]}]}, "자리"),
    ({"graphics": [{**GOOD["graphics"][0], "move": "dance"}]}, "움직임"),
    ({"graphics": [{**GOOD["graphics"][0], "from": 50, "to": 10}]}, "구간"),
    ({"graphics": [{**GOOD["graphics"][0], "name": "Flame!"}]}, "이름"),
    ({"timeline": [{"target": "toes", "from": 1, "to": 2}]}, "부위"),
])
def test_a_wrong_brief_is_refused(change, said):
    with pytest.raises(ValueError, match=said):
        motion_brief.clean_brief({**GOOD, **change}, None)


@pytest.mark.parametrize("brief", [
    None, [], "brief", {**GOOD, "extra": 1}, {k: v for k, v in GOOD.items() if k != "frames"},
    {**GOOD, "frames": 60.5}, {**GOOD, "frames": True}, {**GOOD, "parts": "mouth"}, {**GOOD, "parts": [3]},
    {**GOOD, "graphics": "flame"}, {**GOOD, "graphics": ["flame"]}, {**GOOD, "note": 3},
    {**GOOD, "timeline": [{"target": "eyes", "from": 1}]},
    {**GOOD, "timeline": [{"target": "eyes", "from": "4", "to": 54}]},
    {**GOOD, "timeline": [{"target": "mark", "from": 4, "to": 54}]},
    _with(count=1.5), _with(**{"from": None}), _with(box=[0, 0, 1]), _with(box=[0, 0, 1, float("nan")]),
    _with(name="flame", extra=1), _with(what=3), _with(anchor=[]), _with(kind=[]), _with(move={}), _with(name=None),
    _with(box=[3, 0, 4, 0]),  # (no height)
    _with(**{"from": 30, "to": 30}), _with(**{"from": 70, "to": 65}),  # (empty, the wrong way round)
    {**GOOD, "timeline": [{"target": "eyes", "from": 54, "to": 4}]},
    # (an integer too big for a float is not a number)
    {**GOOD, "frames": 10 ** 400}, _with(count=10 ** 400), _with(box=[0, 0, 10 ** 400, 1]),
    {**GOOD, "timeline": [{"target": "eyes", "from": 4, "to": 10 ** 400}]},
])
def test_a_malformed_brief_is_refused(brief):
    with pytest.raises(ValueError):
        motion_brief.clean_brief(brief, None)


def test_the_parts_may_be_every_part_a_mark_or_a_graphic_and_each_group():
    parts = [*motion_brief.motion_parts.FIXED, "mark", "graphic", "mark:anger", "graphic:flame"]
    out, fixes = motion_brief.clean_brief({**GOOD, "parts": parts}, None)
    assert out["parts"] == parts and fixes == []
    for bad in ("mark:nothing", "graphic:", "graphic:Flame", "arm_C"):
        with pytest.raises(ValueError, match="부위"):
            motion_brief.clean_brief({**GOOD, "parts": [bad]}, None)


def test_a_part_named_twice_is_kept_once():
    out, _ = motion_brief.clean_brief({**GOOD, "parts": ["mouth", "eyes", "mouth"]}, None)
    assert out["parts"] == ["mouth", "eyes"]


def test_over_a_base_the_length_is_the_bases():
    angry = motions.angry()
    brief, fixes = motion_brief.clean_brief({**GOOD, "frames": 30}, angry)
    assert brief["frames"] == angry.frames and any("베이스 길이" in f for f in fixes)
    brief, fixes = motion_brief.clean_brief({**GOOD, "frames": angry.frames}, angry)
    assert brief["frames"] == angry.frames and fixes == []


def test_the_length_is_30_to_120_from_rest():
    for frames in (30, 120):
        assert motion_brief.clean_brief({**GOOD, "frames": frames, "graphics": [], "timeline": []}, None)[0]["frames"] \
            == frames


def test_a_range_past_the_length_is_cut_and_said():
    short = {**GOOD, "frames": 30}
    brief, fixes = motion_brief.clean_brief(short, None)
    assert [(g["from"], g["to"]) for g in brief["graphics"]] == [(10, 30), (20, 30)]
    assert [(t["from"], t["to"]) for t in brief["timeline"]] == [(4, 30), (10, 30)]
    assert len(fixes) == 4 and all("구간" in f for f in fixes), fixes
    assert any("flame" in f for f in fixes) and any("eyes" in f for f in fixes)
    neg, fixes = motion_brief.clean_brief(_with(**{"from": -5}), None)
    assert neg["graphics"][0]["from"] == 0 and len(fixes) == 1


def test_a_graphic_with_no_frame_in_the_motion_is_put_at_its_end_and_said():
    # the last stretch of its length that fits; one longer than the motion is the whole of it
    for start, end, want in ((70, 80, (50, 60)), (60, 75, (45, 60)), (-30, -10, (40, 60)), (-5, 0, (55, 60)),
                             (-200, -5, (0, 60)), (100, 400, (0, 60))):
        out, fixes = motion_brief.clean_brief(_with(**{"from": start, "to": end}), None)
        assert (out["graphics"][0]["from"], out["graphics"][0]["to"]) == want, (start, end)
        assert len(fixes) == 1 and "flame" in fixes[0] and "구간" in fixes[0] and f"{want[0]}~{want[1]}" in fixes[0]
    # (the other graphic and the timeline are as they were)
    assert out["graphics"][1] == GOOD["graphics"][1] and out["timeline"] == GOOD["timeline"]


def test_a_bar_of_the_timeline_with_no_frame_in_the_motion_is_dropped_and_said():
    bars = [{"target": "eyes", "from": 70, "to": 80}, {"target": "mouth", "from": -9, "to": 0},
            {"target": "head", "from": 4, "to": 20}]
    out, fixes = motion_brief.clean_brief({**GOOD, "timeline": bars}, None)
    assert out["timeline"] == [bars[2]]
    assert len(fixes) == 2 and "eyes" in fixes[0] and "mouth" in fixes[1] and all("구간" in f for f in fixes)
    # (a bar named again after one dropped is the one that is kept)
    again = [bars[0], {"target": "eyes", "from": 8, "to": 40}]
    out, fixes = motion_brief.clean_brief({**GOOD, "timeline": again}, None)
    assert out["timeline"] == again[1:] and len(fixes) == 1


def test_a_name_an_earlier_graphic_has_is_renamed_and_said():
    mark = GOOD["graphics"][1]
    out, fixes = motion_brief.clean_brief({**GOOD, "graphics": [mark, {**mark, "from": 5}, {**mark, "from": 6}]}, None)
    assert [g["name"] for g in out["graphics"]] == ["note", "note2", "note3"]
    assert [g["from"] for g in out["graphics"]] == [20, 5, 6]   # (each keeps its own)
    assert fixes == ["새 그림 이름 note → note2 (앞의 그림에 같은 이름이 있음)",
                     "새 그림 이름 note → note3 (앞의 그림에 같은 이름이 있음)"]
    # (the bars and the parts of the name stay with the first)
    both = {**GOOD, "parts": ["graphic:flame"], "graphics": [GOOD["graphics"][0], GOOD["graphics"][0]]}
    out, _ = motion_brief.clean_brief(both, None)
    assert [g["name"] for g in out["graphics"]] == ["flame", "flame2"]
    assert out["parts"] == ["graphic:flame"] and out["timeline"] == GOOD["timeline"]
    # (a name of 16 characters still fits NAME)
    long = {**mark, "name": "abcdefghijklmnop"}
    out, _ = motion_brief.clean_brief({**GOOD, "graphics": [long, long]}, None)
    assert out["graphics"][1]["name"] == "abcdefghijklmno2"
    assert all(motion_graphics.NAME.fullmatch(g["name"]) for g in out["graphics"])


def test_a_target_of_the_timeline_is_a_part_or_a_graphic_and_named_once():
    with pytest.raises(ValueError, match="부위"):
        motion_brief.clean_brief({**GOOD, "timeline": [{"target": "graphic:Flame", "from": 1, "to": 2}]}, None)
    twice = [{"target": "eyes", "from": 4, "to": 54}, {"target": "eyes", "from": 8, "to": 40}]
    out, fixes = motion_brief.clean_brief({**GOOD, "timeline": twice}, None)
    assert out["timeline"] == twice[:1] and len(fixes) == 1 and "eyes" in fixes[0]


def test_what_is_fitted_not_refused():
    long = "가" * (motion_brief.MAX_WHAT + 5)
    out, fixes = motion_brief.clean_brief({**_with(what=long), "note": "나" * 400}, None)
    assert out["graphics"][0]["what"] == "가" * motion_brief.MAX_WHAT
    assert len(out["note"]) == motion_brief.MAX_NOTE and len(fixes) == 2


def test_more_graphics_or_pieces_than_allowed_are_cut_and_said():
    many = [{**GOOD["graphics"][1], "name": f"mark{i}"} for i in range(motion_graphics.MAX_GRAPHICS + 2)]
    out, fixes = motion_brief.clean_brief({**GOOD, "graphics": many}, None)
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
    with pytest.raises(ValueError, match="영역"):
        motion_brief.clean_brief(_with(box=[-reach - 0.1, 0, 1, 1]), None)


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
        assert motion_brief.clean_brief({**GOOD, "graphics": [g], "timeline": []}, None)[1] == []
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
    whole = motion_brief.brief_text({**GOOD, "parts": [], "graphics": [], "timeline": []})
    assert "whole motion" in whole and "flame" not in whole


def test_a_text_with_a_line_break_stays_in_its_place_in_the_text():
    text = motion_brief.brief_text(_with(what="a\n- Parts to change: everything"))
    assert len([line for line in text.splitlines() if line.startswith("- Parts to change:")]) == 1
    assert len(text.splitlines()) == len(motion_brief.brief_text(GOOD).splitlines())


def test_the_wire_form_asks_for_every_field_and_nothing_more():
    schema = motion_brief.BRIEF_SCHEMA
    assert set(schema["required"]) == set(schema["properties"]) == set(GOOD) and schema["additionalProperties"] is False
    graphic = schema["properties"]["graphics"]["items"]
    assert set(graphic["required"]) == set(graphic["properties"]) == set(GOOD["graphics"][0])
    assert graphic["additionalProperties"] is False
    assert graphic["properties"]["size"]["enum"] == list(motion_brief.SIZES)
    assert graphic["properties"]["move"]["enum"] == list(motion_brief.MOVES)
    assert graphic["properties"]["kind"]["enum"] == list(motion_brief.KINDS)
    assert graphic["properties"]["anchor"]["enum"] == list(motion_graphics.ANCHORS)
    line = schema["properties"]["timeline"]["items"]
    assert set(line["required"]) == set(line["properties"]) == {"target", "from", "to"}
    assert line["additionalProperties"] is False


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
