import copy
import random
import sys
from pathlib import Path

import numpy as np
import pytest

import motion_graphics
from motion_graphics_samples import flame, wire

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

FACES = [("faceexpression", f"faceexpression00{i}-01") for i in (1, 2, 3, 4)]


@pytest.mark.parametrize("src", FACES)
def test_the_anchors_sit_alike_on_every_face(item_rigs, src):
    _, rig, _, _ = item_rigs(*src)
    g = rig.geometry["marks"]
    r = g["r"]
    at = lambda k: np.array(g[k]) / r  # noqa: E731
    assert at("top")[1] < at("forehead")[1] < at("cheek_L")[1]
    assert at("cheek_L")[0] < at("forehead")[0] < at("cheek_R")[0]
    assert abs(at("cheek_L")[1] - at("cheek_R")[1]) < 0.2
    assert set(g) == {"r", *motion_graphics.ANCHORS}


def test_the_rig_s_parts_and_bones_are_as_before(item_rigs):
    _, rig, _, _ = item_rigs(*FACES[0])
    assert not any(p["name"].startswith("g_") for p in rig.parts) and not any(b.startswith("g_") for b in rig.bones)


def test_the_reference_file_is_what_the_tool_measures_now(item_rigs):
    from motion_graphics_reference import measure  # the tool's function: the content, no file written
    assert measure(item_rigs) == motion_graphics.reference()


def test_the_reference_marks_are_in_the_shape_format():
    ref = motion_graphics.reference()
    assert set(ref["marks"]) == set(motion_graphics.REFERENCE_MARKS)
    for mark in ref["marks"].values():
        assert mark["anchor"] in motion_graphics.ANCHORS and mark["shapes"]
        for s in mark["shapes"]:
            assert s["type"] == "path" and set(s["d"]) <= set("MLCZ0123456789.- ")
            assert ("fill" in s) != ("stroke" in s) and ("width" in s) == ("stroke" in s)
            assert 0.3 <= s.get("opacity", 1) <= 1
    lo, hi = ref["strokes"]
    assert 0 < lo <= hi and ref["markMax"] > 0 and ref["speed"] > 0


# ---- clean_graphics

def test_a_clean_flame_passes_unchanged():
    fixes = []; out = motion_graphics.clean_graphics([flame()], 60, fixes)
    assert fixes == [] and out[0]["name"] == "flame" and len(out[0]["pieces"]) == 2


def _fits(value, schema, at="graphics"):
    """value against the subset of JSON schema GRAPHICS_SCHEMA uses (a stand-in for the API's strict check)."""
    kind = schema["type"]
    if kind == "object":
        assert isinstance(value, dict) and set(value) == set(schema["required"]) == set(schema["properties"]), at
        for k, v in value.items():
            _fits(v, schema["properties"][k], f"{at}.{k}")
    elif kind == "array":
        assert isinstance(value, list), at
        for i, v in enumerate(value):
            _fits(v, schema["items"], f"{at}[{i}]")
    else:
        assert isinstance(value, {"string": str, "number": (int, float), "integer": int}[kind]), at
        assert value in schema.get("enum", [value]), at


def test_the_answer_s_shape_has_no_optional_fields_and_cleans_as_the_loose_one():
    def objects(s):
        if s["type"] == "object":
            yield s
            for p in s["properties"].values():
                yield from objects(p)
        elif s["type"] == "array":
            yield from objects(s["items"])
    assert all(set(o["required"]) == set(o["properties"]) and o["additionalProperties"] is False
               for o in objects(motion_graphics.GRAPHICS_SCHEMA))
    _fits([wire(flame())], motion_graphics.GRAPHICS_SCHEMA)
    fixes = []
    assert motion_graphics.clean_graphics([wire(flame())], 60, fixes) == \
        motion_graphics.clean_graphics([flame()], 60, []) and fixes == []


def test_an_answer_s_circle_of_unlike_radii_becomes_an_ellipse_and_paint_names_fill_or_stroke():
    g = wire(flame()); g["pieces"][0]["shapes"][0]["ry"] = 0.5
    fixes = []; s = motion_graphics.clean_graphics([g], 60, fixes)[0]["pieces"][0]["shapes"][0]
    assert s["type"] == "ellipse" and (s["rx"], s["ry"]) == (0.9, 0.5) and "r" not in s and fixes
    g = wire(flame()); g["pieces"][0]["shapes"][0]["paint"] = "glow"
    with pytest.raises(ValueError, match="glow"):
        motion_graphics.clean_graphics([g], 60, [])


def test_a_cleaned_graphic_cleans_to_itself():
    once = motion_graphics.clean_graphics([flame()], 60, [])
    fixes = []
    assert motion_graphics.clean_graphics(copy.deepcopy(once), 60, fixes) == once and fixes == []


def test_an_off_palette_color_snaps_to_the_nearest_and_is_said():
    g = flame(); g["pieces"][0]["shapes"][0]["fill"] = "#FF0000"
    fixes = []; out = motion_graphics.clean_graphics([g], 60, fixes)
    assert out[0]["pieces"][0]["shapes"][0]["fill"] == motion_graphics.PALETTE["mark_red"] and "#FF0000" in fixes[0]


def test_a_filled_and_stroked_shape_keeps_its_fill_only():
    g = flame(); g["pieces"][0]["shapes"][0].update(stroke=motion_graphics.PALETTE["mark_blue"], width=0.3)
    fixes = []; s = motion_graphics.clean_graphics([g], 60, fixes)[0]["pieces"][0]["shapes"][0]
    assert "stroke" not in s and "width" not in s and s["fill"] == flame()["pieces"][0]["shapes"][0]["fill"]
    assert len(fixes) == 1


def test_a_white_line_turns_to_the_sigh_s_edge():
    g = flame(); g["pieces"][1]["shapes"][0] = {"type": "path", "d": "M0 -2L0 -3", "stroke": "#FFFFFF", "width": 0.3}
    fixes = []; s = motion_graphics.clean_graphics([g], 60, fixes)[0]["pieces"][1]["shapes"][0]
    assert s["stroke"] == motion_graphics.PALETTE["sigh_edge"] and len(fixes) == 1


def test_an_arc_is_refused_naming_it():
    g = flame(); g["pieces"][1]["shapes"][0]["d"] = "M0 0A1 1 0 0 1 2 2"
    with pytest.raises(ValueError, match="A"):
        motion_graphics.clean_graphics([g], 60, [])


def test_relative_commands_are_rewritten_absolute():
    g = flame(); g["pieces"][1]["shapes"][0]["d"] = "m1 1l1 0h1v1z"
    out = motion_graphics.clean_graphics([g], 60, [])
    assert out[0]["pieces"][1]["shapes"][0]["d"] == "M1.00 1.00L2.00 1.00L3.00 1.00L3.00 2.00Z"


def test_a_bad_name_or_an_unknown_field_is_refused():
    for bad in ({"name": "Flame!"}, {"anchor": "nose"}, {"glow": 1}):
        with pytest.raises(ValueError):
            motion_graphics.clean_graphics([{**flame(), **bad}], 60, [])


def test_the_show_takes_at_least_two_frames():
    assert motion_graphics.SHOW_FRAMES >= 2


def test_the_ends_are_hidden_and_a_one_frame_pop_is_spread():
    g = flame(); g["pieces"][0]["keys"] = [{"frame": 0, "show": 100}, {"frame": 1, "show": 100},
                                           {"frame": 30, "show": 100}, {"frame": 31, "show": 0}]
    fixes = []; keys = motion_graphics.clean_graphics([g], 40, fixes)[0]["pieces"][0]["keys"]
    n = motion_graphics.SHOW_FRAMES
    assert [(k["frame"], k["show"]) for k in keys] == [(0, 0), (n, 100), (30, 100), (30 + n, 0), (40, 0)]
    assert fixes


def _pops(keys):
    n = motion_graphics.SHOW_FRAMES
    return [(a["frame"], b["frame"]) for a, b in zip(keys, keys[1:])
            if abs(a["show"] - b["show"]) >= motion_graphics.POP and b["frame"] - a["frame"] < n]


def test_densely_alternating_keys_never_pop_and_each_key_is_said_once():
    g = flame(); g["pieces"][0]["keys"] = [{"frame": f, "show": 100 * (f % 2)} for f in range(10, 26)]
    fixes = []; keys = motion_graphics.clean_graphics([g], 30, fixes)[0]["pieces"][0]["keys"]
    assert _pops(keys) == []
    moved = [f for f in fixes if f.startswith("그림 flame 조각 1 키") and "보임" in f]
    assert len(moved) <= 16 and len(set(moved)) == len(moved)


def test_keys_that_cannot_move_have_the_shown_side_softened():
    g = flame(); g["pieces"][0]["keys"] = [{"frame": 0, "show": 0}, {"frame": 1, "show": 100}, {"frame": 2, "show": 0}]
    fixes = []; keys = motion_graphics.clean_graphics([g], 30, fixes)[0]["pieces"][0]["keys"]
    # (0 → 1: neither key can move, 0 is the first frame and 1 sits next to it; 1 → 2: the hidden key goes out)
    n = motion_graphics.SHOW_FRAMES
    assert [(k["frame"], k["show"]) for k in keys] == [(0, 0), (1, motion_graphics.POP - 1), (1 + n, 0), (30, 0)]
    assert any("100 → 49" in f for f in fixes)


def test_no_random_keys_are_left_popping():
    rng = random.Random(4)
    for _ in range(400):
        frames = rng.choice((30, 60, 120))
        keys = [{"frame": rng.randint(0, frames), "show": rng.choice((0, 30, 70, 100))}
                for _ in range(rng.randint(1, 16))]
        g = flame(); g["pieces"] = g["pieces"][:1]; g["pieces"][0]["keys"] = keys
        fixes = []; out = motion_graphics.clean_graphics([g], frames, fixes)[0]["pieces"][0]["keys"]
        assert _pops(out) == [], keys
        assert out[0]["show"] == 0 and out[-1]["show"] == 0


def test_a_hidden_piece_off_the_canvas_does_not_shrink_its_graphic():
    g = flame(); g["pieces"][0]["keys"][-1]["y"] = -11.0  # 60프레임: 52프레임부터 숨어 있는 동안 캔버스 위로
    fixes = []; out = motion_graphics.clean_graphics([g], 60, fixes)
    assert fixes == [] and out[0]["pieces"][0]["keys"][-1]["y"] == -11.0
    assert motion_graphics.inside_canvas(out[0], 60)


def test_a_graphic_past_the_canvas_is_shrunk_toward_its_anchor():
    g = flame(); g["pieces"][0]["keys"][1]["y"] = -11.0   # 머리 위 11r: 대표 얼굴에서 캔버스 위로 나감
    fine = motion_graphics.clean_graphics([flame()], 60, [])[0]
    fine["pieces"][0]["keys"][1]["y"] = -11.0
    assert not motion_graphics.inside_canvas(fine, 60)
    fixes = []; out = motion_graphics.clean_graphics([g], 60, fixes)
    assert any("줄" in f for f in fixes)
    assert motion_graphics.inside_canvas(out[0], 60)        # (정리 6의 검사 함수를 공개로)
    assert motion_graphics.inside_canvas(motion_graphics.clean_graphics([flame()], 60, [])[0], 60)


def test_over_cap_pieces_are_cut_and_said():
    g = flame(); g["pieces"] = g["pieces"] * 5               # 10개
    fixes = []; out = motion_graphics.clean_graphics([g], 60, fixes)
    assert len(out[0]["pieces"]) == motion_graphics.MAX_PIECES and fixes


def test_a_graphic_named_as_the_base_s_is_renamed_and_said():
    fixes = []; out = motion_graphics.clean_graphics([flame()], 60, fixes, taken={"flame"})
    assert out[0]["name"] == "flame2" and fixes


def test_check_defs_refuses_what_cleaning_would_change():
    d = motion_graphics.defs(motion_graphics.clean_graphics([flame()], 60, []))
    assert motion_graphics.check_defs(d) == d
    d[0]["pieces"][0]["shapes"][0]["fill"] = "#123456"
    with pytest.raises(ValueError): motion_graphics.check_defs(d)


def test_a_point_is_turned_and_sized_about_its_piece_s_pivot_then_moved():
    key = {"x": 1.0, "y": 0.0, "rotate": 90.0, "scale": 200.0}
    got = motion_graphics.place([[1.0, 0.0]], [0.0, 0.0], key, 10.0, [100.0, 100.0])
    assert np.allclose(got, [[110.0, 120.0]])  # (2, 0) turned clockwise on screen: (0, 2); then +(1, 0); × r


def test_the_eases_live_in_rig_model():
    import motion_edit
    import rig_model
    assert motion_edit.EASES is rig_model.EASES
