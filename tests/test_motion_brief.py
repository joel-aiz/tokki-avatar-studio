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
from motion_graphics_samples import from_rest

ROOT = Path(__file__).resolve().parent.parent

FLAME = {"name": "flame", "what": "불꽃", "kind": "effect", "anchor": "top", "at": [0, 0],
         "box": [-2.0, -6.0, 2.0, 0.5], "size": "mark", "move": "rise", "count": 1}
NOTE = {"name": "note", "what": "음표", "kind": "mark", "anchor": "spot", "at": [0, 0],
        "box": [0, 0, 0, 0], "size": "mark", "move": "stay", "count": 1}

# a frame of a plan (motion_plan.plan_frame): the flame shown from 10 to 48, the note from 20 to 40
GOOD = {"frames": 60, "graphics": [{**FLAME, "from": 10, "to": 48}, {**NOTE, "from": 20, "to": 40}]}


def _with(**graphic):
    """GOOD with its first graphic changed (the effect)."""
    return {**GOOD, "graphics": [{**GOOD["graphics"][0], **graphic}, GOOD["graphics"][1]]}


def cleaned(g, used=None):
    """(a graphic's place fields as _graphic cleans them, what that said)."""
    fixes = []
    return motion_brief._graphic(g, 0, set() if used is None else used, fixes), fixes


def _clean(g):
    """A clean graphic's place as _graphic gives it back: its stretch is the plan's (None)."""
    return {**{k: v for k, v in g.items() if k not in ("from", "to")}, "from": None, "to": None}


# ---- a graphic's place fields

def test_a_good_graphic_is_kept():
    for g in (FLAME, NOTE):
        assert cleaned(g) == (_clean(g), [])
    # (its stretch given is not read: the plan's stages give it)
    assert cleaned({**FLAME, "from": 3, "to": 9}) == (_clean(FLAME), [])


@pytest.mark.parametrize("change, said", [
    ({"anchor": "chin"}, "기준점"),
    ({"kind": "mark", "size": "huge"}, "크기"),
    ({"kind": "sticker"}, "종류"),
    ({"move": "dance"}, "움직임"),
    ({"name": "Flame!"}, "이름"),
])
def test_a_wrong_graphic_is_refused(change, said):
    # (only a name it does not know: a value out of its limits is fitted, test_values_out_of_their_limits_are_fitted)
    with pytest.raises(ValueError, match=said):
        cleaned({**FLAME, **change})


@pytest.mark.parametrize("g", [
    {**FLAME, "count": 1.5}, {**FLAME, "box": [0, 0, 1]}, {**FLAME, "box": [0, 0, 1, float("nan")]},
    {**FLAME, "more": 1}, {**FLAME, "what": 3}, {**FLAME, "anchor": []}, {**FLAME, "kind": []},
    {**FLAME, "move": {}}, {**FLAME, "name": None}, {**FLAME, "box": "wide"}, {**NOTE, "at": [0, "1"]},
    {k: v for k, v in FLAME.items() if k != "move"}, {k: v for k, v in FLAME.items() if k != "box"},
    {k: v for k, v in NOTE.items() if k != "at"}, "flame", None,
    # (an integer too big for a float is not a number)
    {**FLAME, "count": 10 ** 400}, {**FLAME, "box": [0, 0, 10 ** 400, 1]},
])
def test_a_malformed_graphic_is_refused(g):
    with pytest.raises(ValueError):
        cleaned(g)


def test_values_out_of_their_limits_are_fitted():
    # (the AI's plan is paid for: a value that can be fitted is, and said)
    coord, reach = motion_graphics.COORD, motion_brief.REACH
    out, fixes = cleaned({**NOTE, "at": [9, -40]})
    assert out["at"] == [min(9, coord), -coord] and len(fixes) == 1 and "자리" in fixes[0]
    # a box the wrong way round: its sides sorted; past the reach: cut; with no width: a mark wide about its middle
    out, fixes = cleaned({**FLAME, "box": [2, 1, -2, -6]})
    assert out["box"] == [-2, -6, 2, 1] and len(fixes) == 1 and "영역" in fixes[0]
    out, _ = cleaned({**FLAME, "box": [-30, -6, 2, 0]})
    assert out["box"] == [-reach, -6, 2, 0]
    out, _ = cleaned({**FLAME, "box": [3, 0, 4, 0]})
    x0, y0, x1, y1 = out["box"]
    assert (x0, x1) == (3, 4) and y1 - y0 == pytest.approx(motion_brief.size_target("mark"), abs=1e-3)
    assert (y0 + y1) / 2 == pytest.approx(0, abs=1e-3)
    out, _ = cleaned({**FLAME, "box": [25, 0, 30, 1]})
    x0, _, x1, _ = out["box"]
    assert x1 == pytest.approx(reach, abs=1e-3) and x1 - x0 == pytest.approx(motion_brief.size_target("mark"), abs=1e-3)


def test_a_name_an_earlier_graphic_has_is_renamed_and_said():
    used, fixes = set(), []
    names = [motion_brief._graphic(NOTE, i, used, fixes)["name"] for i in range(3)]
    assert names == ["note", "note2", "note3"]
    assert fixes == ["새 그림 이름 note → note2 (앞의 그림에 같은 이름이 있음)",
                     "새 그림 이름 note → note3 (앞의 그림에 같은 이름이 있음)"]
    # (a name of 16 characters still fits NAME)
    long, used = {**NOTE, "name": "abcdefghijklmnop"}, set()
    got = [motion_brief._graphic(long, i, used, [])["name"] for i in range(2)]
    assert got[1] == "abcdefghijklmno2" and all(motion_graphics.NAME.fullmatch(n) for n in got)


def test_what_is_fitted_not_refused():
    out, fixes = cleaned({**FLAME, "what": "가" * (motion_brief.MAX_WHAT + 5)})
    assert out["what"] == "가" * motion_brief.MAX_WHAT and len(fixes) == 1


def test_more_pieces_than_allowed_are_cut_and_said():
    out, fixes = cleaned({**FLAME, "count": motion_graphics.MAX_PIECES + 3})
    assert out["count"] == motion_graphics.MAX_PIECES and len(fixes) == 1
    out, fixes = cleaned({**FLAME, "count": 0})
    assert out["count"] == 1 and len(fixes) == 1


def test_a_field_the_kind_does_not_use_is_not_checked_and_kept():
    # a mark's box and an effect's at and size are left as they are (whatever they hold)
    mark = {**NOTE, "box": [5, 5, 1, 1]}
    effect = {**FLAME, "at": [0, 99], "size": "huge"}
    assert cleaned(effect) == (_clean(effect), []) and cleaned(mark) == (_clean(mark), [])
    # (one left out is the kind's neutral value)
    out, fixes = cleaned({k: v for k, v in effect.items() if k not in ("at", "size")})
    assert (out["at"], out["size"], fixes) == ([0, 0], "mark", [])
    out, fixes = cleaned({k: v for k, v in mark.items() if k != "box"})
    assert (out["box"], fixes) == ([0, 0, 0, 0], [])


def test_a_mark_s_place_and_an_effect_s_box_are_within_the_limits():
    edge = motion_graphics.COORD
    assert cleaned({**NOTE, "at": [edge, -edge]})[0]["at"] == [edge, -edge]
    reach = motion_graphics.COORD + motion_graphics.MOVE
    assert cleaned({**FLAME, "box": [-reach, -reach, reach, reach]})[0]["box"] == [-reach, -reach, reach, reach]
    out, fixes = cleaned({**FLAME, "box": [-reach - 0.1, 0, 1, 1]})
    assert out["box"] == [-reach, 0, 1, 1] and len(fixes) == 1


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
        assert cleaned(g) == (_clean(g), [])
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


def test_the_wire_form_asks_for_every_field_and_nothing_more():
    graphic = motion_brief.GRAPHIC_SCHEMA
    # (a graphic's stretch is worked out of the plan's stages: not asked for)
    assert set(graphic["required"]) == set(graphic["properties"]) == set(FLAME)
    assert graphic["additionalProperties"] is False
    assert graphic["properties"]["size"]["enum"] == list(motion_brief.SIZES)
    assert graphic["properties"]["move"]["enum"] == list(motion_brief.MOVES)
    assert graphic["properties"]["kind"]["enum"] == list(motion_brief.KINDS)
    assert graphic["properties"]["anchor"]["enum"] == list(motion_graphics.ANCHORS)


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


# ---- the made motion held to the plan's graphics

STILL = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}, {"frame": 6, "show": 100}, {"frame": 40, "show": 100},
         {"frame": 46, "show": 0}, {"frame": 60, "show": 0}]


def _ball(name="note", anchor="spot", radius=0.5, keys=STILL):
    """A red ball about the anchor, shown from frame 6 to 40."""
    return {"name": name, "anchor": anchor, "pieces": [{
        "pivot": [0.0, 0.0], "shapes": [{"type": "circle", "cx": 0.0, "cy": 0.0, "r": radius, "fill": "#F2463A"}],
        "keys": copy.deepcopy(keys)}]}


def _edit(*graphics, frames=60, **more):
    """An edit layer cleaned as clean_edit leaves it, with the graphics."""
    edit, _ = motion_edit.clean_edit({**from_rest(frames), "graphics": list(graphics), **more}, None)
    return edit


def _brief(**graphic):
    """GOOD with its mark (note) changed and shown through the whole motion (no stretch to hide it outside of)."""
    return {**GOOD, "graphics": [GOOD["graphics"][0], {**GOOD["graphics"][1], "from": 0, "to": 60, **graphic}]}


def _graphic(edit, name):
    return next(g for g in edit["graphics"] if g["name"] == name)


def warnings(edit, frame):
    """What each graphic of the edit that the frame names does off it (motion_brief.graphic_warnings)."""
    wanted = {g["name"]: g for g in frame["graphics"]}
    return [w for g in edit.get("graphics") or [] if g["name"] in wanted
            for w in motion_brief.graphic_warnings(g, wanted[g["name"]], edit["frames"])]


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


def test_a_mark_takes_the_plans_place_and_size():
    edit = _edit(_ball())
    out, fixes = motion_brief.apply_brief(edit, _brief(size="double", at=[1.0, -0.5]))
    g = _graphic(out, "note")
    target = motion_brief.size_target("double")
    assert 0.75 * target <= motion_graphics.graphic_size(g, 60) <= 1.25 * target
    assert _first_centre(g, 60) == pytest.approx([1.0, -0.5], abs=0.1)
    assert any("크기" in f for f in fixes) and any("자리" in f for f in fixes)
    assert all("연출안" in f for f in fixes if "크기" in f or "자리" in f), fixes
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
    brief = _brief(size="head", anchor="top")
    out, fixes = motion_brief.apply_brief(_edit(_ball(anchor="top")), brief)
    g = _graphic(out, "note")
    assert motion_graphics.inside_canvas(g, 60) and any("캔버스" in f for f in fixes)
    assert motion_graphics.graphic_width(g, 60) < 0.75 * motion_brief.size_target("head")
    assert any("고른 크기보다 작음" in w for w in warnings(out, brief))


def _shows(piece, frames):
    return [motion_graphics.values_at(piece["keys"], f)["show"] for f in range(frames + 1)]


def test_a_graphic_is_hidden_outside_its_plan_span():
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
    assert any("연출안 구간" in f for f in fixes), fixes
    assert not [w for w in warnings(out, brief) if "보이지 않음" in w]
    # a graphic never seen within its stretch is warned of
    late = _with(**{"from": 55, "to": 60})
    out, _ = motion_brief.apply_brief(_edit(motion_graphics_samples.flame()), late)
    assert any("구간 안에서 보이지 않음 (연출안 55~60프레임)" in w for w in warnings(out, late))


def test_prepare_sets_the_length_and_the_anchors_by_name():
    answer = {"frames": 90, "face_span": [4, 84], "keys": [],
              "graphics": [{"name": "flame", "anchor": "spot", "pieces": []}]}
    given = copy.deepcopy(answer)
    out, fixes = motion_brief.prepare(answer, GOOD)
    assert out["frames"] == 60 and out["graphics"][0]["anchor"] == "top"
    assert fixes == ["길이 90 → 60프레임 (연출안의 길이)", "그림 flame: 기준점 spot → top (연출안의 기준점)"]
    assert answer == given
    assert motion_brief.prepare(out, GOOD) == (out, [])


def test_graphics_the_plan_does_not_name_are_kept():
    fire = {**motion_graphics_samples.flame(), "name": "fire"}
    edit = _edit(fire)
    out, fixes = motion_brief.apply_brief(edit, GOOD)
    assert out == edit and fixes == [] and warnings(out, GOOD) == []


def test_moves_and_counts_off_the_plan_only_warn():
    edit = _edit(motion_graphics_samples.flame())

    def said(**graphic):
        return warnings(edit, _with(**graphic))
    assert "새 그림 flame: 움직임이 연출안(떨어짐)과 다름" in said(move="fall")
    assert any("움직임" in w for w in said(move="stay"))
    assert any("개수가 연출안(3개)보다 적음" in w for w in said(count=3))
    assert not [w for w in said(move="rise", count=1) if "움직임" in w or "개수" in w]


def _moved(keys_of):
    """The warnings of the moves of a graphic `note` whose pieces have the keys keys_of(i) (two pieces), for each
    move of the plan's."""
    pieces = [{"pivot": [0.0, 0.0], "shapes": [{"type": "circle", "cx": 0.0, "cy": 0.0, "r": 0.4, "fill": "#F2463A"}],
               "keys": keys_of(i)} for i in range(2)]
    edit = _edit({"name": "note", "anchor": "spot", "pieces": pieces})
    return {move: [w for w in warnings(edit, _brief(move=move)) if "움직임" in w] for move in motion_brief.MOVES}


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


def test_a_motion_without_graphics_keeps_its_edit_under_a_plan():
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


def _seated(area, fresh=("flame", "note"), plan=GOOD):
    return motion_brief.seat_in_area(plan, area, fresh)


def test_an_effect_and_a_mark_are_seated_in_the_area():
    out, fixes = _seated(AREA)
    flame, note = out["graphics"]
    assert (flame["anchor"], flame["box"]) == ("top", [-1, -3, 1, 0])
    assert (note["anchor"], note["at"], note["size"]) == ("top", [0, -1.5], "mark")
    # what the area does not set is the plan's own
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
    # and what comes out is a graphic's place as it should be
    assert all(cleaned(g)[1] == [] for g in out["graphics"])


def test_a_mark_in_a_small_area_is_half_size():
    small = {"anchor": "top", "box": [-0.5, -0.5, 0.5, 0.5]}    # (a diagonal under a mark's size)
    assert math.hypot(1, 1) < motion_brief.size_target("mark")
    out, fixes = _seated(small, plan={**GOOD, "graphics": [GOOD["graphics"][0], {**GOOD["graphics"][1],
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
    out, fixes = _seated(AREA, fresh=("smoke",))                           # (a name the plan has not got)
    assert (out, fixes) == (GOOD, [])


def test_the_plan_seated_in_the_area_is_a_copy():
    plan = copy.deepcopy(GOOD)
    out, _ = _seated(AREA, plan=plan)
    out["graphics"][0]["box"][0] = 9
    out["graphics"].pop()
    assert plan == GOOD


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
    assert cleaned(out["graphics"][1])[1] == []
    assert any("note" in f and "자리" in f and f"{motion_graphics.COORD:g}r" in f for f in fixes)


def test_the_mark_brought_in_is_seated_as_an_effect_that_fills_the_area():
    # (the server seats the plan's new graphics in the area, the mark brought in among them)
    area = {"anchor": "forehead", "box": [0, 0, 7, 7]}
    effect = {**FLAME, "name": "anger", "anchor": "top", "box": [-2.0, -6.0, 2.0, 0.5], "from": 0, "to": 60}
    mark = {**NOTE, "name": "anger", "at": [1, 1], "size": "own", "from": 0, "to": 60}
    for given in (effect, mark):
        out, seated = motion_brief.seat_in_area({"frames": 60, "graphics": [given]}, area, ["anger"], "anger")
        g = out["graphics"][0]
        assert (g["kind"], g["anchor"], g["box"], g["at"], g["size"]) == \
            ("effect", "forehead", [0, 0, 7, 7], [0, 0], "mark"), given["kind"]
        assert {k: g[k] for k in ("name", "what", "move", "count", "from", "to")} == \
            {k: given[k] for k in ("name", "what", "move", "count", "from", "to")}
        assert len(seated) == len(set(seated)) and all(f.startswith("새 그림 anger: ") for f in seated)
        assert any("종류" in f and "mark → effect" in f and "사용자 설정" in f for f in seated) == (given is mark)
        assert any("기준점" in f for f in seated) and any("영역" in f for f in seated)
        assert not any("크기" in f or "자리" in f for f in seated)          # (no size name, no place: the box)
        assert cleaned(g)[1] == []
    # a mark of the plan's own (no mark brought in, or another one) is seated as a mark
    for picked in (None, "exclaim"):
        out, _ = motion_brief.seat_in_area({"frames": 60, "graphics": [mark]}, area, ["anger"], picked)
        assert out["graphics"][0]["kind"] == "mark" and out["graphics"][0]["at"] == [3.5, 3.5]


def test_the_area_s_graphics_make_a_frame_the_made_motion_is_held_to():
    flame = {**motion_graphics_samples.flame(), "anchor": "forehead"}
    area = {"anchor": "forehead", "box": [-2.0, -6.0, 2.0, 0.5]}
    frame = motion_brief.area_brief([flame], area, 60)
    # (as motion_plan.plan_frame gives of a plan: its length and its graphics, all apply_brief reads)
    assert frame == {"frames": 60, "graphics": frame["graphics"]}
    g, = frame["graphics"]
    assert g == {**motion_brief.default_graphic("flame", "flame", "effect", 60), "anchor": "forehead",
                 "box": [-2.0, -6.0, 2.0, 0.5]}
    drawn = motion_graphics.graphic_extent(_graphic(_edit(flame), "flame"), 60)
    out, fixes = motion_brief.apply_brief(_edit(flame), frame, motion_brief.AREA_WORDS, grow=False)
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
    frame = motion_brief.area_brief([flame], {"anchor": "forehead", "box": box}, 60)
    out, fixes = motion_brief.apply_brief(_edit(flame), frame, motion_brief.AREA_WORDS, grow=False)
    x0, y0, x1, y1 = motion_graphics.graphic_extent(_graphic(out, "flame"), 60)
    assert x1 - x0 == pytest.approx(w, abs=0.02) and y1 - y0 == pytest.approx(h, abs=0.02)
    assert (x0 + x1) / 2 == pytest.approx((box[0] + box[2]) / 2, abs=0.01)
    assert (y0 + y1) / 2 == pytest.approx((box[1] + box[3]) / 2, abs=0.01)
    assert not any("배로" in f for f in fixes) and any("옮김" in f for f in fixes), fixes
    # a plan's own box still fills FILL of it, as before
    grown, said = motion_brief.apply_brief(_edit(flame), frame)
    x0, y0, x1, y1 = motion_graphics.graphic_extent(_graphic(grown, "flame"), 60)
    assert x1 - x0 >= motion_brief.FILL * (box[2] - box[0]) - 1e-6 or y1 - y0 >= motion_brief.FILL * (box[3] - box[1])
    assert any("배로" in f for f in said), said


def test_an_area_smaller_than_what_was_drawn_brings_it_in_and_says_so():
    flame = {**motion_graphics_samples.flame(), "anchor": "forehead"}
    drawn = motion_graphics.graphic_extent(_graphic(_edit(flame), "flame"), 60)
    w, h = drawn[2] - drawn[0], drawn[3] - drawn[1]
    cx, cy = (drawn[0] + drawn[2]) / 2 + 3, (drawn[1] + drawn[3]) / 2    # (and off to the side)
    box = [round(cx - w / 4, 3), round(cy - h / 4, 3), round(cx + w / 4, 3), round(cy + h / 4, 3)]
    frame = motion_brief.area_brief([flame], {"anchor": "forehead", "box": box}, 60)
    out, fixes = motion_brief.apply_brief(_edit(flame), frame)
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


def test_graphics_the_area_frame_does_not_name_are_not_touched():
    # (the base's or the draft's graphics: only the new ones are brought into the area)
    new = {**motion_graphics_samples.flame(), "anchor": "forehead"}
    old = {**motion_graphics_samples.flame(), "name": "fire", "anchor": "top"}
    area = {"anchor": "forehead", "box": [-1.0, -2.0, 1.0, 0.0]}
    edit = _edit(old, new)
    out, _ = motion_brief.apply_brief(edit, motion_brief.area_brief([new], area, 60))
    assert _graphic(out, "fire") == _graphic(edit, "fire")
    assert _graphic(out, "flame") != _graphic(edit, "flame")


def test_the_area_frame_has_a_graphic_for_each_new_one_and_no_more_than_a_motion_has():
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


def test_a_make_held_to_the_area_says_the_area_not_the_plan():
    flame = motion_graphics_samples.flame()                                # (on "top")
    area = {"anchor": "forehead", "box": [-1.0, -2.0, 1.0, 0.0]}
    frame = motion_brief.area_brief([flame], area, 60)
    out, fixes = motion_brief.apply_brief(_edit(flame), frame, motion_brief.AREA_WORDS, grow=False)
    assert fixes and not any("연출안" in f or "지시서" in f for f in fixes), fixes
    assert "새 그림 flame: 기준점 top → forehead (사용자 설정의 박스의 기준점)" in fixes
    assert any(f.startswith("새 그림 flame: 사용자 설정의 박스 [-1, -2, 1, 0]에 맞춰 ") for f in fixes), fixes
    assert "새 그림 flame: 보이는 범위의 가운데를 사용자 설정의 박스 가운데로 옮김" in fixes
    # the same fit as a plan's, and a plan's own words
    same, said = motion_brief.apply_brief(_edit(flame), frame)
    assert same == out and len(said) == len(fixes)
    assert "새 그림 flame: 기준점 top → forehead (연출안의 기준점)" in said
    assert "새 그림 flame: 보이는 범위의 가운데를 연출안 영역의 가운데로 옮김" in said
    assert any(f.startswith("새 그림 flame: 연출안의 영역 [-1, -2, 1, 0]에 맞춰 ") for f in said), said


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
    (cleaned_graphic,) = motion_graphics.clean_graphics([copy.deepcopy(g)], 60, fixes)
    assert fixes == []
    # (cleaning writes an opacity of 1 on a shape that has none and rounds a line's width to two decimals, the swirl's
    # 0.216: nothing else is touched)
    rounded = [{"opacity": 1.0, **s, **({"width": round(s["width"], 2)} if "width" in s else {})} for s in shapes]
    assert cleaned_graphic["pieces"][0]["shapes"] == rounded
    assert {**cleaned_graphic, "pieces": [{**cleaned_graphic["pieces"][0], "shapes": shapes}]} == g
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
    (cleaned_graphic,) = motion_graphics.clean_graphics([copy.deepcopy(g)], frames, fixes)
    assert fixes == [] and cleaned_graphic["pieces"][0]["keys"] == keys


def test_a_mark_that_cannot_be_brought_in_is_refused():
    with pytest.raises(ValueError, match="기호"):
        motion_brief.imported_graphic("nope", 60, [4, 54])
    with pytest.raises(ValueError, match="기호"):
        motion_brief.imported_graphic(None, 60, [4, 54])


# ---- a mark's own size (the size it is drawn in)

def test_a_mark_s_own_size_is_a_size_name_with_no_size_in_r():
    assert motion_brief.OWN == "own" and motion_brief.SIZES == (*motion_brief.SIZES_IN_R, "own")
    assert motion_brief.SIZES_IN_R == ("half", "mark", "double", "head")
    assert motion_brief.GRAPHIC_SCHEMA["properties"]["size"]["enum"] == list(motion_brief.SIZES)
    # (asking for its size is refused, in Korean: the callers go through SIZES_IN_R)
    with pytest.raises(ValueError, match="own"):
        motion_brief.size_target("own")
    assert all(motion_brief.size_target(s) > 0 for s in motion_brief.SIZES_IN_R)
    with pytest.raises(ValueError, match="크기"):
        motion_brief.size_target("huge")
    assert set(motion_brief.SIZE_TEXT) == set(motion_brief.SIZE_LABELS) == set(motion_brief.SIZES)
    # a graphic with it is kept as it is
    own = {**NOTE, "size": "own"}
    assert cleaned(own) == (_clean(own), [])


def test_a_mark_of_its_own_size_is_not_resized_and_not_warned_of():
    big = _edit(_ball(radius=3))
    assert motion_graphics.graphic_size(_graphic(big, "note"), 60) > 1.25 * motion_brief.size_target("mark")
    out, fixes = motion_brief.apply_brief(big, _brief(size="mark"))
    assert any("크기" in f for f in fixes) and out != big                            # (a mark of a size is scaled)
    brief = _brief(size="own")
    assert motion_brief.apply_brief(big, brief) == (big, [])
    # its place is still held (the plan's `at` is where it sits)
    out, fixes = motion_brief.apply_brief(big, _brief(size="own", at=[2.0, 1.0]))
    assert fixes and all("크기" not in f for f in fixes) and any("자리" in f for f in fixes)
    assert motion_graphics.graphic_size(_graphic(out, "note"), 60) == \
        pytest.approx(motion_graphics.graphic_size(_graphic(big, "note"), 60), abs=0.02)
    # a mark far smaller than any size (the canvas won) has no size to fall short of
    small = _edit(_ball(radius=0.2))
    assert not any("크기" in w for w in warnings(small, brief))
    assert any("고른 크기보다 작음" in w for w in warnings(small, _brief(size="double")))


@pytest.mark.parametrize("mark", list(motion_brief.IMPORTABLE))
def test_a_mark_brought_in_held_at_its_own_size_where_it_is_drawn_is_left_as_it_is(mark):
    name = motion_brief.IMPORTABLE[mark]
    drawn = motion_brief.imported_graphic(mark, 60, [4, 54])
    g = {**motion_brief.default_graphic(name, motion_brief.mark_label(mark), "mark", 60), "anchor": drawn["anchor"],
         "size": "own", "at": [round(v, 3) + 0.0 for v in _first_centre(drawn, 60)]}
    frame = {"frames": 60, "graphics": [g]}
    edit = _edit(drawn)
    out, fixes = motion_brief.apply_brief(edit, frame)
    assert fixes == [] and out == edit
    assert warnings(edit, frame) == []


@pytest.mark.parametrize("mark", list(motion_brief.IMPORTABLE))
def test_a_mark_brought_in_fills_a_box_as_the_preview_shows_it(mark):
    """A 6 r square box (no size name fits it: a mark is 3.46 r, twice it 6.93): the mark brought in, held to the
    area (area_brief, made to fill), comes out in the box's middle, filling it, as the preview draws it
    (catalog/studio/brief.js markAt: its shapes' extent fitted to the box) but for its lines, which the preview
    scales and the server keeps as thick."""
    area = {"anchor": "spot", "box": [-3.0, -3.0, 3.0, 3.0]}
    edit = _edit(motion_brief.imported_graphic(mark, 60, [4, 54]))
    name = motion_brief.IMPORTABLE[mark]
    held = motion_brief.area_brief([_graphic(edit, name)], area, 60)
    direct, _ = motion_brief.apply_brief(edit, held, motion_brief.AREA_WORDS, grow=True)
    got = motion_graphics.graphic_extent(_graphic(direct, name), 60)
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
    plan = {**GOOD, "graphics": [GOOD["graphics"][0], note_own]}
    for mark in (None, "exclaim"):
        out, fixes = motion_brief.own_only_imported(plan, mark)
        assert out == {**plan, "graphics": [GOOD["graphics"][0], {**note_own, "size": "mark"}]}
        assert fixes == ["새 그림 note: 크기 원래 크기 → 기호만큼 (원래 크기는 가져온 기호만 씀)"]
    assert plan["graphics"][1]["size"] == "own"                                # (the plan given is not changed)
    named = {**plan, "graphics": [GOOD["graphics"][0], {**note_own, "name": "anger"}]}
    assert motion_brief.own_only_imported(named, "anger") == (named, [])
    effect = {**GOOD, "graphics": [{**GOOD["graphics"][0], "size": "own"}]}
    assert motion_brief.own_only_imported(effect, None) == (effect, [])
    assert motion_brief.own_only_imported(GOOD, None) == (GOOD, [])


def test_a_mark_is_drawn_from_the_parts_the_reference_tool_draws_it_from():
    sys.path.insert(0, str(ROOT / "tools"))
    from motion_graphics_reference import _mark_parts  # (the tool that wrote the shapes brought in)
    for mark in motion_brief.IMPORTABLE:
        assert motion_brief.drawn_parts(mark) == tuple(_mark_parts(mark)), mark
