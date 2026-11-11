import copy
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import motion_brief
import motion_graphics
import motion_graphics_samples
import motions
from motion_graphics_samples import from_rest

ROOT = Path(__file__).resolve().parent.parent

GOOD = {"parts": ["mouth", "graphic:flame", "graphic:note"], "frames": 60, "note": "",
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
    ({"parts": ["toes"]}, "부위"),
    ({"graphics": [{**GOOD["graphics"][0], "anchor": "chin"}]}, "기준점"),
    ({"graphics": [{**GOOD["graphics"][1], "size": "huge"}]}, "크기"),
    ({"graphics": [{**GOOD["graphics"][0], "kind": "sticker"}]}, "종류"),
    ({"graphics": [{**GOOD["graphics"][0], "move": "dance"}]}, "움직임"),
    ({"graphics": [{**GOOD["graphics"][0], "name": "Flame!"}]}, "이름"),
    ({"timeline": [{"target": "toes", "from": 1, "to": 2}]}, "부위"),
])
def test_a_wrong_brief_is_refused(change, said):
    # (only a name it does not know: a value out of its limits is fitted, test_values_out_of_their_limits_are_fitted)
    with pytest.raises(ValueError, match=said):
        motion_brief.clean_brief({**GOOD, **change}, None)


@pytest.mark.parametrize("brief", [
    None, [], "brief", {**GOOD, "extra": 1}, {k: v for k, v in GOOD.items() if k != "frames"},
    {**GOOD, "frames": 60.5}, {**GOOD, "frames": True}, {**GOOD, "parts": "mouth"}, {**GOOD, "parts": [3]},
    {**GOOD, "graphics": "flame"}, {**GOOD, "graphics": ["flame"]}, {**GOOD, "note": 3},
    {**GOOD, "timeline": [{"target": "eyes", "from": 1}]},
    {**GOOD, "timeline": [{"target": "eyes", "from": "4", "to": 54}]},
    {**GOOD, "timeline": "eyes"}, {**GOOD, "timeline": [{"target": 3, "from": 4, "to": 54}]},
    _with(count=1.5), _with(**{"from": None}), _with(box=[0, 0, 1]), _with(box=[0, 0, 1, float("nan")]),
    _with(name="flame", extra=1), _with(what=3), _with(anchor=[]), _with(kind=[]), _with(move={}), _with(name=None),
    _with(box="wide"), {**GOOD, "graphics": [{**GOOD["graphics"][1], "at": [0, "1"]}]},
    # (an integer too big for a float is not a number)
    {**GOOD, "frames": 10 ** 400}, _with(count=10 ** 400), _with(box=[0, 0, 10 ** 400, 1]),
    {**GOOD, "timeline": [{"target": "eyes", "from": 4, "to": 10 ** 400}]},
])
def test_a_malformed_brief_is_refused(brief):
    with pytest.raises(ValueError):
        motion_brief.clean_brief(brief, None)


def test_values_out_of_their_limits_are_fitted():
    # (the AI's brief is paid for: a value that can be fitted is, and said)
    lo, hi = motion_brief.motion_edit.FRAMES
    for frames, want in ((150, hi), (24, lo)):
        out, fixes = motion_brief.clean_brief({**GOOD, "frames": frames, "graphics": [], "timeline": []}, None)
        assert out["frames"] == want and len(fixes) == 1 and "길이" in fixes[0], frames
    coord, reach = motion_graphics.COORD, motion_brief.REACH
    out, fixes = motion_brief.clean_brief({**GOOD, "graphics": [{**GOOD["graphics"][1], "at": [9, -40]}],
                                           "timeline": []}, None)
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
    # a stretch the wrong way round: turned; an empty one: a frame long
    out, fixes = motion_brief.clean_brief(_with(**{"from": 48, "to": 10}), None)
    assert (out["graphics"][0]["from"], out["graphics"][0]["to"]) == (10, 48) and len(fixes) == 1 and "구간" in fixes[0]
    out, fixes = motion_brief.clean_brief(_with(**{"from": 30, "to": 30}), None)
    assert (out["graphics"][0]["from"], out["graphics"][0]["to"]) == (30, 31) and len(fixes) == 1
    out, fixes = motion_brief.clean_brief(_with(**{"from": 70, "to": 65}), None)
    assert (out["graphics"][0]["from"], out["graphics"][0]["to"]) == (55, 60) and len(fixes) == 2
    out, fixes = motion_brief.clean_brief({**GOOD, "timeline": [{"target": "eyes", "from": 54, "to": 4}]}, None)
    assert out["timeline"] == [{"target": "eyes", "from": 4, "to": 54}] and len(fixes) == 1


def test_a_bar_of_a_group_or_of_a_graphic_the_brief_has_not_got_is_dropped_and_said():
    bars = [{"target": "mark", "from": 4, "to": 54}, {"target": "graphic", "from": 4, "to": 54},
            {"target": "graphic:smoke", "from": 4, "to": 54}, *GOOD["timeline"]]
    out, fixes = motion_brief.clean_brief({**GOOD, "timeline": bars}, None)
    assert out["timeline"] == GOOD["timeline"] and len(fixes) == 3
    assert "mark" in fixes[0] and "graphic" in fixes[1] and "smoke" in fixes[2]


def test_the_timeline_has_at_most_so_many_bars():
    many = [{"target": "eyes", "from": 4, "to": 54}] * (motion_brief.MAX_BARS + 5)
    out, fixes = motion_brief.clean_brief({**GOOD, "timeline": many}, None)
    assert out["timeline"] == many[:1] and "상한" in fixes[0]
    assert motion_brief.MAX_BARS == 2 * (len(motion_brief.motion_parts.FIXED) + motion_graphics.MAX_GRAPHICS)


def test_the_brief_s_own_graphics_are_among_its_parts():
    # (a brief of the mouth and a flame: the flame is a part it changes, not a change outside it)
    out, fixes = motion_brief.clean_brief({**GOOD, "parts": ["mouth"]}, None)
    assert out["parts"] == ["mouth", "graphic:flame", "graphic:note"]
    assert fixes == ["고칠 부위: 새 그림 flame 더함 (지시서의 새 그림)", "고칠 부위: 새 그림 note 더함 (지시서의 새 그림)"]
    for parts in (["mouth", "graphic"], [], ["graphic:flame", "graphic:note"]):
        out, fixes = motion_brief.clean_brief({**GOOD, "parts": parts}, None)
        assert out["parts"] == parts and fixes == [], parts
    # (cleaned again: the same)
    once, _ = motion_brief.clean_brief({**GOOD, "parts": ["eyes"]}, None)
    assert motion_brief.clean_brief(once, None) == (once, [])


def test_the_parts_may_be_every_part_a_mark_or_a_graphic_and_each_group():
    parts = [*motion_brief.motion_parts.FIXED, "mark", "graphic", "mark:anger", "graphic:flame"]
    out, fixes = motion_brief.clean_brief({**GOOD, "parts": parts}, None)
    assert out["parts"] == parts and fixes == []
    for bad in ("mark:nothing", "graphic:", "graphic:Flame", "arm_C"):
        with pytest.raises(ValueError, match="부위"):
            motion_brief.clean_brief({**GOOD, "parts": [bad]}, None)


def test_a_part_named_twice_is_kept_once():
    out, _ = motion_brief.clean_brief({**GOOD, "parts": ["mouth", "eyes", "mouth"], "graphics": [], "timeline": []},
                                      None)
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
    out, fixes = motion_brief.clean_brief({**GOOD, "parts": ["mouth", "graphic"], "timeline": [],
                                           "graphics": [mark, {**mark, "from": 5}, {**mark, "from": 6}]}, None)
    assert [g["name"] for g in out["graphics"]] == ["note", "note2", "note3"]
    assert [g["from"] for g in out["graphics"]] == [20, 5, 6]   # (each keeps its own)
    assert fixes == ["새 그림 이름 note → note2 (앞의 그림에 같은 이름이 있음)",
                     "새 그림 이름 note → note3 (앞의 그림에 같은 이름이 있음)"]
    # (the bars and the parts of the name stay with the first)
    both = {**GOOD, "parts": ["graphic:flame"], "graphics": [GOOD["graphics"][0], GOOD["graphics"][0]]}
    out, _ = motion_brief.clean_brief(both, None)
    assert [g["name"] for g in out["graphics"]] == ["flame", "flame2"]
    # (the renamed one a part of its own: the brief's graphics are among its parts)
    assert out["parts"] == ["graphic:flame", "graphic:flame2"] and out["timeline"] == GOOD["timeline"]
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
    out, fixes = motion_brief.clean_brief({**GOOD, "parts": ["graphic"], "graphics": many, "timeline": []}, None)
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
        assert motion_brief.clean_brief({**GOOD, "parts": ["graphic"], "graphics": [g], "timeline": []}, None)[1] == []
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
    brief = {**_with(anchor="forehead", box=box, **{"from": 0, "to": 60}), "timeline": []}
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
    brief = {**_with(**{"from": 20, "to": 40}), "timeline": []}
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
    late = {**_with(**{"from": 55, "to": 60}), "timeline": []}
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
        brief = {**_with(**graphic), "timeline": []}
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
    brief = {**GOOD, "graphics": [], "timeline": [{"target": "eyes", "from": 4, "to": 54}]}
    late = motion_brief.brief_warnings(*_eyes_from(20), brief)
    assert [w for w in late if "타이밍" in w and "눈" in w]
    assert motion_brief.brief_warnings(*_eyes_from(8), brief) == []
    still = motion_brief.brief_warnings(*_eyes_from(8), {**brief, "timeline": [{"target": "mouth", "from": 4,
                                                                                  "to": 54}]})
    assert [w for w in still if "입" in w]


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
    assert {k: out[k] for k in ("parts", "frames", "timeline", "note")} == \
        {k: GOOD[k] for k in ("parts", "frames", "timeline", "note")}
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
    assert brief["frames"] == 60 and brief["parts"] == [] and brief["timeline"] == [] and brief["note"] == ""
    g, = brief["graphics"]
    assert g == {**motion_brief.default_graphic("flame", "flame", "effect", 60), "anchor": "forehead",
                 "box": [-2.0, -6.0, 2.0, 0.5]}
    assert motion_brief.clean_brief(brief, None) == (brief, [])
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


def _mark_brief(**change):
    return {"parts": [], "frames": 60, "note": "", "graphics": [], "timeline": [], **change}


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
    effect = {**GOOD["graphics"][0], "name": "anger", "anchor": "top", "box": [-2.0, -6.0, 2.0, 0.5]}
    mark = {**GOOD["graphics"][1], "name": "anger", "at": [1, 1], "size": "own"}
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
    brief = _mark_brief(parts=["mouth"])
    out, fixes = motion_brief.ensure_mark_in_brief(brief, "anger", None)
    assert out["parts"] == ["mouth", "graphic:anger"] and len(fixes) == 2
    assert motion_brief.clean_brief(out, None) == (out, [])
    # parts that cover it already (the whole motion, or every new graphic) are left
    for parts in ([], ["graphic"]):
        out, fixes = motion_brief.ensure_mark_in_brief(_mark_brief(parts=parts), "anger", None)
        assert out["parts"] == parts and len(fixes) == 1


def test_the_added_mark_takes_the_place_of_the_last_when_the_brief_is_full():
    others = [{**GOOD["graphics"][1], "name": f"g{i}"} for i in range(motion_graphics.MAX_GRAPHICS)]
    brief = _mark_brief(parts=[f"graphic:g{i}" for i in range(4)], graphics=others,
                        timeline=[{"target": "graphic:g3", "from": 4, "to": 40}, {"target": "eyes", "from": 4, "to": 40}])
    assert motion_brief.clean_brief(brief, None) == (brief, [])
    out, fixes = motion_brief.ensure_mark_in_brief(brief, "anger", None)
    assert [g["name"] for g in out["graphics"]] == ["g0", "g1", "g2", "anger"]
    assert out["timeline"] == [{"target": "eyes", "from": 4, "to": 40}]
    assert out["parts"] == ["graphic:g0", "graphic:g1", "graphic:g2", "graphic:anger"]
    # (the last one's part was the only one: the mark's part is then the only one, not "the whole motion")
    only = _mark_brief(parts=["graphic:g3"], graphics=others)
    assert motion_brief.ensure_mark_in_brief(only, "anger", None)[0]["parts"] == ["graphic:anger"]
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
