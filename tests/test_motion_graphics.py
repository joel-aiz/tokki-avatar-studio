import copy
import json
import random
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

import motion_graphics
from motion_graphics_samples import flame, from_rest, wire

ROOT = Path(__file__).resolve().parent.parent
SVG = "{http://www.w3.org/2000/svg}"
sys.path.insert(0, str(ROOT / "tools"))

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


def test_the_tool_measures_the_tests_catalog_whichever_one_is_loaded(tmp_path):
    """Run with no AVATAR_CATALOG_DIR (and here, no catalog loaded at all), the tool measures the tests' catalog
    (catalog_store.FIXTURE), which this test file compares the committed reference against."""
    import os
    import subprocess
    env = {k: v for k, v in os.environ.items() if k not in ("AVATAR_CATALOG_DIR", "AVATAR_CATALOG_PINNED")}
    env["AVATAR_CATALOGS_DIR"] = str(tmp_path / "catalogs")  # (none loaded)
    out = tmp_path / "reference.json"
    run = subprocess.run([sys.executable, str(ROOT / "tools" / "motion_graphics_reference.py"), "--out", str(out)],
                         cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    assert run.returncode == 0, run.stderr
    assert json.loads(out.read_text()) == motion_graphics.reference()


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
    assert 0 < ref["markMid"] < ref["markMax"] < ref["head"]  # (the middle mark; the head's width, in r)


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


def test_a_cleaned_piece_of_the_most_keys_cleans_to_itself():
    """A draft continued: its cleaned piece of MAX_KEYS keys of its own came back with the hidden end keys cleaning
    added (0, 1, last-1, last); those are not counted, so none of its own keys is cut the second time."""
    g = flame()
    g["pieces"] = g["pieces"][:1]
    g["pieces"][0]["keys"] = [{"frame": 4 + 3 * i, "y": -0.05 * i, "scale": 100, "show": 100}
                              for i in range(motion_graphics.MAX_KEYS)]
    fixes = []
    once = motion_graphics.clean_graphics([g], 60, fixes)
    assert not any("상한" in f for f in fixes)
    assert len(once[0]["pieces"][0]["keys"]) > motion_graphics.MAX_KEYS  # (the hidden ends added)
    again = []
    assert motion_graphics.clean_graphics(copy.deepcopy(once), 60, again) == once and again == []
    # over the cap of its own: cut from the back and said, the hidden ends kept
    g["pieces"][0]["keys"].append({"frame": 52, "y": -0.8, "show": 100})
    fixes = []
    out = motion_graphics.clean_graphics([g], 60, fixes)
    assert any(f"{motion_graphics.MAX_KEYS + 1}개 → {motion_graphics.MAX_KEYS}개" in f for f in fixes)
    assert 52 not in [k["frame"] for k in out[0]["pieces"][0]["keys"]]


@pytest.mark.parametrize("frame", [[1], {"a": 1}])
def test_a_key_frame_of_the_wrong_shape_is_refused_in_korean(frame):
    g = flame()
    g["pieces"][0]["keys"].insert(1, {"frame": frame, "show": 0})
    with pytest.raises(ValueError, match="숫자가 아닙니다"):
        motion_graphics.clean_graphics([g], 60, [])


def test_a_flood_of_hidden_keys_is_cut_once():
    g = flame()
    g["pieces"] = g["pieces"][:1]
    g["pieces"][0]["keys"] = [{"frame": 0, "show": 0}] * 5000 + g["pieces"][0]["keys"]
    fixes = []
    out = motion_graphics.clean_graphics([g], 60, fixes)
    # (one line for the flood; what is said of the keys kept is bounded by them)
    assert sum(f"5006개 → {motion_graphics.RAW_KEYS}개" in f for f in fixes) == 1
    assert len(fixes) <= motion_graphics.RAW_KEYS + 4
    assert len(out[0]["pieces"][0]["keys"]) <= motion_graphics.MAX_KEYS + 4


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


def _graphic(d, keys_x=0.0, pivot=(0.0, 0.0), shapes=None):
    return {"name": "fire", "anchor": "top", "pieces": [{
        "pivot": list(pivot), "shapes": shapes or [{"type": "path", "d": d, "fill": "#F2463A", "opacity": 1.0}],
        "keys": [{"frame": 10, "x": keys_x, "y": 0, "rotate": 0, "scale": 100, "show": 100, "ease": "inout"},
                 {"frame": 20, "x": keys_x, "y": 0, "rotate": 0, "scale": 100, "show": 100, "ease": "inout"}]}]}


def _points(g):
    return [p for s in g["pieces"][0]["shapes"] for _, pts in motion_graphics._parse_d(s["d"], "") for p in pts]


@pytest.fixture
def no_canvas_fit(monkeypatch):
    """The reference canvas is 22 r wide (anchors sit 8..14 r from its sides), so a graphic as wide as the coordinate
    limit is always shrunk to it by fit_graphic after fit_coords: these tests look at fit_coords alone."""
    monkeypatch.setattr(motion_graphics, "fit_graphic", lambda graphic, frames, fixes: graphic)


def test_a_shape_past_the_limit_is_moved_whole_and_looks_the_same(no_canvas_fit):
    fixes = []
    [g] = motion_graphics.clean_graphics([_graphic("M10 0L30 0L30 5Z")], 60, fixes)
    assert [x for x, _ in _points(g)] == [0.0, 20.0, 20.0]  # (moved 10 r left, the shape as it was)
    assert all(k["x"] == 10.0 for k in g["pieces"][0]["keys"] if k["show"])  # (the keys 10 r right: seen in place)
    assert "그림 fire: 도형이 기준점에서 20r을 넘어 모양 그대로 옮김" in fixes and not any("자름" in f for f in fixes), fixes


def test_a_shape_too_wide_to_move_is_shrunk_whole(no_canvas_fit):
    fixes = []
    [g] = motion_graphics.clean_graphics([_graphic("M-30 0L30 0L0 15Z")], 60, fixes)
    assert _points(g) == [(-20.0, 0.0), (20.0, 0.0), (0.0, 10.0)]  # (two thirds: the shape's proportions kept)
    assert "그림 fire: 도형이 기준점에서 20r을 넘어 모양 그대로 0.67배로 줄임" in fixes, fixes


def test_a_move_past_the_moves_limit_shrinks_instead(no_canvas_fit):
    fixes = []
    [g] = motion_graphics.clean_graphics([_graphic("M10 0L30 0L30 5Z", keys_x=5.0)], 60, fixes)  # (10 + 5 > MOVE 12)
    assert max(x for x, _ in _points(g)) == pytest.approx(20.0, abs=0.01)
    assert "그림 fire: 도형이 기준점에서 20r을 넘어 모양 그대로 0.67배로 줄임" in fixes, fixes


def test_circles_count_in_the_extent(no_canvas_fit):
    fixes = []
    shapes = [{"type": "circle", "cx": 18, "cy": 0, "r": 6, "fill": "#F2463A", "opacity": 1.0}]
    [g] = motion_graphics.clean_graphics([_graphic("", shapes=shapes)], 60, fixes)
    c = g["pieces"][0]["shapes"][0]
    assert c["cx"] + c["r"] <= motion_graphics.SHAPE_COORD + 1e-9 and c["r"] == 6, c


def test_huge_numbers_are_shrunk_not_refused():
    fixes = []
    [g] = motion_graphics.clean_graphics([_graphic("M0 0L1000000 0L0 5Z")], 60, fixes)
    assert max(abs(v) for p in _points(g) for v in p) <= motion_graphics.SHAPE_COORD
    assert "그림 fire: 도형이 기준점에서 20r을 넘어 모양 그대로 0.00배로 줄임" in fixes, fixes


def test_fit_coords_does_not_change_the_given_graphic_and_leaves_one_within_the_limit_alone():
    inside, past = _graphic("M-3 0L3 0L0 5Z"), _graphic("M10 0L30 0L30 5Z")
    before, fixes = copy.deepcopy((inside, past)), []
    same, moved = motion_graphics.fit_coords(inside, fixes), motion_graphics.fit_coords(past, fixes)
    assert (inside, past) == before and same == inside and moved != past and len(fixes) == 1


def test_a_graphic_fitted_to_the_limit_is_then_fitted_to_the_canvas_too():
    fixes = []
    [g] = motion_graphics.clean_graphics([_graphic("M10 0L30 0L30 5Z")], 60, fixes)  # (the canvas is 22 r wide)
    assert motion_graphics.inside_canvas(g, 60) and any("대표 얼굴에서 캔버스" in f for f in fixes)
    assert motion_graphics.clean_graphics([g], 60, []) == [g]  # (a cleaned graphic cleans to itself)


def test_an_unkeyed_graphic_past_the_limit_is_fitted_too():
    g = _graphic("M-30 0L30 0L0 15Z")
    del g["pieces"][0]["keys"]
    fixes = []
    [out] = motion_graphics._clean([g], 60, fixes, frozenset(), keyed=False)
    assert max(abs(v) for p in _points(out) for v in p) <= motion_graphics.SHAPE_COORD


def test_six_flames_spread_wide_keep_six_shapes():
    # (the body fire of draft 3d73a369e18c: flames at x -14..14 r, cut to ±8 they flattened into one line)
    flames = [{"pivot": [x, 4.0], "shapes": [{"type": "path", "d": f"M{x} 8C{x + 1} 6 {x + 1.5} 3 {x} -2C{x - 1.5} 3 {x - 1} 6 {x} 8Z",
                                              "fill": "#F2463A", "opacity": 1.0}],
               "keys": [{"frame": 10, "x": 0, "y": 0, "rotate": 0, "scale": 100, "show": 100, "ease": "inout"},
                        {"frame": 20, "x": 0, "y": 0, "rotate": 0, "scale": 100, "show": 100, "ease": "inout"}]}
              for x in (-14, -10, -6, 6, 10, 14)]
    [g] = motion_graphics.clean_graphics([{"name": "bodyfire", "anchor": "forehead", "pieces": flames}], 60, [])
    widths = [max(x for x, _ in pts) - min(x for x, _ in pts)
              for pts in ([p for _, ps in motion_graphics._parse_d(pc["shapes"][0]["d"], "") for p in ps]
                          for pc in g["pieces"])]
    assert all(w > 1.0 for w in widths), widths  # (none squashed to a line)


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
    # (0 and 1: hidden, the first frame and the one next to it; 31 → 30 + n: spread)
    assert [(k["frame"], k["show"]) for k in keys] == [(0, 0), (1, 0), (30, 100), (30 + n, 0), (40, 0)]
    assert any("1프레임: 처음·끝 둘째 프레임이라 보임 100 → 0" in f for f in fixes), fixes


def test_the_frames_next_to_the_ends_are_hidden_too():
    """A piece is hidden on frame 1 and on the last but one (its bone goes to rest on the first and the last frame,
    and a player draws between frames): a key there shown is hidden, else a hidden key is put in where it showed."""
    g = flame(); g["pieces"][0]["keys"] = [{"frame": 0, "show": 0}, {"frame": 10, "y": -1.0, "show": 100},
                                           {"frame": 50, "show": 100}, {"frame": 59, "show": 100}]
    fixes = []; keys = motion_graphics.clean_graphics([g], 60, fixes)[0]["pieces"][0]["keys"]
    assert [(k["frame"], k["show"]) for k in keys][:2] == [(0, 0), (1, 0)]
    assert [(k["frame"], k["show"]) for k in keys][-2:] == [(59, 0), (60, 0)]
    first = next(k for k in keys if k["frame"] == 1)  # on the pose it was going through
    assert first["y"] == pytest.approx(motion_graphics.values_at(
        [{"frame": 0, "x": 0, "y": 0, "rotate": 0, "scale": 100, "show": 0, "ease": "inout"},
         {"frame": 10, "x": 0, "y": -1.0, "rotate": 0, "scale": 100, "show": 100, "ease": "inout"}], 1)["y"], abs=1e-3)
    assert any("1프레임에 보임 0인 키를 더함" in f for f in fixes) and any("59프레임" in f for f in fixes)
    assert _pops(keys) == []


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
    g = flame(); g["pieces"][0]["keys"] = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}, {"frame": 2, "show": 100},
                                           {"frame": 3, "show": 0}]
    fixes = []; keys = motion_graphics.clean_graphics([g], 30, fixes)[0]["pieces"][0]["keys"]
    # (1 → 2: neither key can move, 1 is next to the first frame and 3 is next to 2; 2 → 3: the hidden key goes out)
    n = motion_graphics.SHOW_FRAMES
    assert [(k["frame"], k["show"]) for k in keys] == [(0, 0), (1, 0), (2, motion_graphics.POP - 1), (2 + n, 0),
                                                       (30, 0)]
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
        for f in (0, 1, frames - 1, frames):  # (the bone's rest at the ends comes and goes unseen)
            assert motion_graphics.values_at(out, f)["show"] == 0, (keys, f)


def test_a_hidden_piece_off_the_canvas_does_not_shrink_its_graphic():
    g = flame(); g["pieces"][0]["keys"][-1]["y"] = -11.0  # 60프레임: 52프레임부터 숨어 있는 동안 캔버스 위로
    fixes = []; out = motion_graphics.clean_graphics([g], 60, fixes)
    assert fixes == [] and out[0]["pieces"][0]["keys"][-1]["y"] == -11.0
    assert motion_graphics.inside_canvas(out[0], 60)


def test_a_graphic_past_the_canvas_is_shrunk_toward_its_anchor():
    g = flame(); g["pieces"][0]["keys"][2]["y"] = -11.0   # 머리 위 11r(8프레임): 대표 얼굴에서 캔버스 위로 나감
    fine = motion_graphics.clean_graphics([flame()], 60, [])[0]
    fine["pieces"][0]["keys"][2]["y"] = -11.0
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


def test_a_pivot_of_more_numbers_keeps_the_first_two_and_one_of_fewer_is_refused():
    g = flame(); g["pieces"][0]["pivot"] = [0.0, 0.0, 5.0]
    fixes = []; out = motion_graphics.clean_graphics([g], 60, fixes)
    assert out[0]["pieces"][0]["pivot"] == [0.0, 0.0]
    assert fixes == ["그림 flame 조각 1 pivot: 숫자 3개 → 앞의 2개 ([x, y])"], fixes
    for bad in ([0.0], [], "0 0", ["a", 1.0], [0.0, None, 1.0]):
        g = flame(); g["pieces"][0]["pivot"] = bad
        with pytest.raises(ValueError, match="pivot"):
            motion_graphics.clean_graphics([g], 60, [])


def test_new_graphics_fill_the_room_the_base_s_kept_ones_leave():
    many = [dict(flame(), name=n) for n in ("a", "b", "c")]
    fixes = []; out = motion_graphics.clean_graphics(many, 60, fixes, kept=2)
    assert [g["name"] for g in out] == ["a", "b"]
    assert fixes == ["그림 3개 → 2개 (상한 4개에 베이스의 그림 2개가 들어 있어 뒤의 것을 뺌)"], fixes
    fixes = []; assert motion_graphics.clean_graphics(many, 60, fixes, kept=4) == [] and len(fixes) == 1
    fixes = []; assert len(motion_graphics.clean_graphics(many, 60, fixes, kept=1)) == 3 and fixes == []


def test_the_same_svg_written_by_threads_at_once_is_written_whole(graphics_dir):
    """The server's threads draw at once (a preview and a bake): each writes a temp file of its own, and a file
    written meanwhile is not written again."""
    import threading
    canvas = motion_graphics.reference()["canvas"]
    markups = [f'<path d="M0 0L{i} 1" fill="#F2463A" fill-opacity="1.00"/>' for i in range(40)]
    errors, start = [], threading.Barrier(8)

    def draw():
        start.wait()
        for markup in markups:
            try:
                motion_graphics._write_svg(markup, canvas)
            except Exception as e:  # noqa: BLE001
                errors.append(e)
    threads = [threading.Thread(target=draw) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    files = sorted(graphics_dir.iterdir())
    assert len(files) == len(markups) and all(p.suffix == ".svg" for p in files)  # (no temp file left)
    first = files[0].read_text()
    assert first.startswith("<svg") and first.endswith("</svg>")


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


# ---- drawing: the pieces as parts of the face item's fragment (baked and in the preview)

def made(name="u_flame"):
    """A motion with the flame drawn (made as the motion maker makes it)."""
    import motion_edit
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    return motion_edit.build(edit, None, name)


def svg_box(svg):
    """(x0, y0, x1, y1) px around the points (vertices and handles) of an SVG's paths."""
    root = ET.parse(ROOT / svg).getroot()
    nums = [float(v) for p in root.iter(f"{SVG}path") for v in re.findall(r"-?\d+\.?\d*", p.get("d"))]
    pts = np.array(nums).reshape(-1, 2)
    return (*pts.min(axis=0), *pts.max(axis=0))


@pytest.fixture(autouse=True)
def graphics_dir(tmp_path, monkeypatch):
    """The pieces' SVGs a test draws go to its own folder, not build/motion_graphics."""
    monkeypatch.setattr(motion_graphics, "GRAPHICS_DIR", tmp_path / "motion_graphics")
    return tmp_path / "motion_graphics"


@pytest.fixture
def tmp_store(tmp_path, monkeypatch):
    import catalog_rig
    monkeypatch.setattr(catalog_rig, "RIGGED", tmp_path / "rigged")
    return tmp_path / "rigged"


@pytest.mark.parametrize("src", FACES)
def test_a_graphic_sits_at_its_anchor_in_eye_radii_on_every_face(item_rigs, src):
    _, rig, _, owned = item_rigs(*src)
    rig2, owned2 = motion_graphics.with_graphics(rig, owned, made())
    g = rig.geometry["marks"]
    bone = rig2.bones["g_flame_0"]
    assert bone.parent == "head" and owned2["g_flame_0"] == ("effect", motion_graphics.GRAPHIC_BAND)
    assert np.allclose((np.array(bone.pivot) - g["top"]) / g["r"], flame()["pieces"][0]["pivot"], atol=1e-6)
    assert np.allclose((np.array(rig2.bones["g_flame_1"].pivot) - g["top"]) / g["r"],
                       flame()["pieces"][1]["pivot"], atol=1e-6)
    # the shape in r too: the body (a circle of 0.9 r at (0, -1) r from the head top) as wide and as placed on any face
    part = rig2.parts[-1]
    assert part["name"] == "g_flame_0" and part["bone"] == "g_flame_0" and part["hidden"]
    box = np.array(svg_box(part["svg"]))
    assert np.allclose((box[2] - box[0]) / g["r"], 1.8, atol=0.02)
    assert np.allclose(((box[:2] + box[2:]) / 2 - g["top"]) / g["r"], [0.0, -1.0], atol=0.02)


def test_the_last_piece_is_drawn_in_front_and_the_other_parts_keep_their_order(item_rigs):
    _, rig, _, owned = item_rigs(*FACES[0])
    rig2, owned2 = motion_graphics.with_graphics(rig, owned, made())
    n = len(rig.parts)
    assert rig2.parts[:n] == rig.parts and [p["name"] for p in rig2.parts[n:]] == ["g_flame_1", "g_flame_0"]
    assert list(rig2.bones)[:len(rig.bones)] == list(rig.bones)
    assert {k: v for k, v in owned2.items() if k in owned} == owned
    # in front of the existing marks, the hats and the glasses
    assert motion_graphics.GRAPHIC_BAND > max(b for _, b in owned.values())


def test_with_graphics_leaves_the_rig_as_it_was(item_rigs):
    _, rig, _, owned = item_rigs(*FACES[0])
    parts, bones, own = list(rig.parts), dict(rig.bones), dict(owned)
    motion_graphics.with_graphics(rig, owned, made())
    assert rig.parts == parts and rig.bones == bones and owned == own
    # a motion without graphics: the very rig
    import motions as motion_defs
    smile = motion_defs.smile()
    assert motion_graphics.with_graphics(rig, owned, smile) == (rig, owned)


def test_the_graphic_svg_has_only_what_is_allowed(item_rigs):
    _, rig, _, owned = item_rigs(*FACES[2])
    stroked = copy.deepcopy(flame())
    stroked["pieces"][1]["shapes"].append({"type": "ellipse", "cx": 0.5, "cy": -2.0, "rx": 0.3, "ry": 0.2,
                                           "stroke": "#4B6FE3", "width": 0.2, "opacity": 0.5})
    import motion_edit
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [stroked]}, None)
    rig2, _ = motion_graphics.with_graphics(rig, owned, motion_edit.build(edit, None, "u_s"))
    allowed = {"d", "fill", "fill-opacity", "stroke", "stroke-width", "stroke-opacity", "stroke-linecap",
               "stroke-linejoin"}
    colors = set(motion_graphics.PALETTE.values())
    seen = set()
    for part in rig2.parts[len(rig.parts):]:
        root = ET.parse(ROOT / part["svg"]).getroot()
        assert root.tag == f"{SVG}svg"
        for el in root:
            assert el.tag == f"{SVG}path" and set(el.attrib) <= allowed and not list(el)
            paint = "fill" if el.get("fill") != "none" else "stroke"
            assert el.get(paint) in colors
            seen.add(paint)
            if paint == "stroke":
                assert el.get("stroke-linecap") == el.get("stroke-linejoin") == "round"
                assert float(el.get("stroke-width")) == pytest.approx(0.2 * rig.geometry["marks"]["r"], abs=0.01)
                assert el.get("stroke-opacity") == "0.50"
    assert seen == {"fill", "stroke"}


@pytest.mark.parametrize("paint", ["fill", "stroke"])
@pytest.mark.parametrize("color", ['#F2463A" onload="x', "#123456", "red", 7])
def test_only_palette_colors_are_ever_written_into_the_svg(paint, color):
    """A stored or imported motion's shapes come here uncleaned: a color is the one string written into an
    attribute, so anything but the palette's is refused there."""
    shape = {"type": "circle", "cx": 0.0, "cy": 0.0, "r": 1.0, paint: color, "opacity": 1.0}
    if paint == "stroke":
        shape["width"] = 0.3
    with pytest.raises(ValueError):
        motion_graphics.piece_markup({"pivot": [0.0, 0.0], "shapes": [shape]}, [100.0, 100.0], 20.0)


def test_the_svgs_go_to_their_folder(item_rigs, graphics_dir):
    _, rig, _, owned = item_rigs(*FACES[0])
    rig2, _ = motion_graphics.with_graphics(rig, owned, made())
    assert all(Path(p["svg"]).parent == graphics_dir for p in rig2.parts[len(rig.parts):])


def test_a_preview_kept_rig_draws_a_motion_without_graphics_without_them(catalog, head_box, tmp_store):
    """The live preview keeps its rigs between motions (live_compose's rigs): one with graphics, then one without,
    the second has none of the first's pieces."""
    import catalog_rig
    import motion_edit
    slot, item = FACES[0]
    catalog_rig.generate([(slot, item)], ["smile"], catalog=catalog)
    rigs = {}
    drawn, _ = catalog_rig.live_compose(catalog, {slot: item}, made(), head_box, rigs)
    assert any(l["nm"].startswith(("g_", "bone:g_")) for l in drawn["layers"])
    plain = motion_edit.build(motion_edit.clean_edit(from_rest(60), None)[0], None, "u_plain")
    after, _ = catalog_rig.live_compose(catalog, {slot: item}, plain, head_box, rigs)
    assert len(rigs) == 1 and not any(l["nm"].startswith(("g_", "bone:g_")) for l in after["layers"])
    _, rig, _, owned = rigs[(slot, item)]
    assert not any(n.startswith("g_") for n in (*rig.bones, *owned))


def test_the_baked_fragment_and_the_live_preview_draw_the_same_graphic(catalog, head_box, tmp_store):
    import catalog_rig
    slot, item = FACES[0]
    catalog_rig.generate([(slot, item)], ["smile"], catalog=catalog)  # (the static fragment, the face live)
    motion = made()
    catalog_rig.rig_item(catalog, slot, item, False, [motion], head_box)
    baked = json.loads(catalog_rig.fragment_path(slot, item, motion.name).read_text())
    names = ["g_flame_0", "g_flame_1"]
    assert [l["nm"] for l in baked["layers"] if l["nm"].startswith("g_")] == ["g_flame_1", "g_flame_0"]
    meta = {m["nm"]: m for m in baked["meta"]["layers"]}
    assert all(meta[n]["band"] == motion_graphics.GRAPHIC_BAND and meta[n]["layerKey"] == "effect" for n in names)
    assert meta["g_flame_1"]["order"] < meta["g_flame_0"]["order"]
    assert all(baked["bones"][n]["parent"] == "head" for n in names)
    lottie, _ = catalog_rig.live_compose(catalog, {slot: item}, motion, head_box, {})
    live = {l["nm"]: l for l in lottie["layers"]}
    for layer in (l for l in baked["layers"] if l["nm"] in names):
        assert live[layer["nm"]]["shapes"] == layer["shapes"] and live[layer["nm"]]["ks"] == layer["ks"]
        assert live[layer["nm"]]["ks"]["o"]["a"] == 1  # shown by its own track
    for n in names:  # the bone moves by the motion's track, about its pivot on this face
        bone = live[f"bone:{n}"]["ks"]
        assert bone["a"]["k"][:2] == baked["bones"][n]["pivot"] and bone["p"]["a"] == 1
    # stacked in front of every other layer of the face (the band over the marks')
    shapes = [l["nm"] for l in lottie["layers"] if l["ty"] == 4]
    assert shapes[:2] == ["g_flame_1", "g_flame_0"]


def test_motions_without_graphics_bake_the_same_fragments(catalog, head_box, tmp_store):
    """The fragments of a motion without graphics are what the code made before graphics were drawn: written by
    rig_item and made here the old way (motion_layers, export_lottie, item_fragment on the rig as it is)."""
    import catalog_rig
    import motions as motion_defs
    from fragments import item_fragment, motion_layers
    from export_lottie import export_lottie
    for slot, item in (FACES[0], FACES[2]):
        _, rig, canvas, owned = catalog_rig.item_rig(catalog, slot, item, head_box)
        moves = [motion_defs.smile(), motion_defs.angry()]
        catalog_rig.rig_item(catalog, slot, item, True, moves, head_box)
        static = json.loads(catalog_rig.static_path(slot, item).read_text())
        for m in moves:
            names = motion_layers(rig, m, owned, static)
            old = item_fragment(rig, export_lottie(rig, m, canvas, catalog_rig.BAKE_STEP, only=names), owned,
                                {"slot": slot, "item": item, "motion": m.name})
            got = json.loads(catalog_rig.fragment_path(slot, item, m.name).read_text())
            assert got == json.loads(json.dumps(old)), (item, m.name)
            assert not any(l["nm"].startswith("g_") for l in got["layers"])


def test_the_preview_is_the_graphic_alone_at_its_most_shown_frame():
    motion = made()
    svg = motion_graphics.preview_svg(motion.graphics[0], motion)
    root = ET.fromstring(svg)
    assert root.tag == f"{SVG}svg"
    x, y, w, h = (float(v) for v in root.get("viewBox").split())
    r = motion_graphics.reference()["r"]
    # around the graphic only: a few eye radii, not the canvas
    assert 1.5 * r < w < 6 * r and 2 * r < h < 8 * r
    groups = [el for el in root if el.tag == f"{SVG}g"]
    assert len(groups) == 2 and all(float(g.get("opacity")) == pytest.approx(1.0) for g in groups)
    assert all(g.get("transform") for g in groups)
    # the posed pieces lie within the view
    top = np.array(motion_graphics.reference()["anchors"]["top"])
    assert x < top[0] < x + w and y < top[1] - 1.0 * r < y + h


def candidate_root(url):
    import base64
    assert url.startswith("data:image/svg+xml;base64,") and url == url.strip()
    return ET.fromstring(base64.b64decode(url.split(",", 1)[1]).decode("ascii"))


def test_a_shape_candidate_is_a_picture_of_its_pieces_at_rest():
    """A plan's shape candidate (pieces of a pivot and shapes, cleaned) as the card's <img>: a data URL of an SVG of the
    pieces at rest on the reference face, cropped around them, nothing in it but numbers and the palette's colors."""
    pieces = [{"pivot": [0.0, 0.0], "shapes": [{"type": "path", "d": "M-1.00 0.00L0.00 -4.00L1.00 0.00Z",
                                                  "fill": "#F2463A", "opacity": 1.0}]},
              {"pivot": [0.0, -5.0], "shapes": [{"type": "circle", "cx": 0.0, "cy": -5.0, "r": 0.5,
                                                   "stroke": "#FFC928", "width": 0.3, "opacity": 0.8}]}]
    root = candidate_root(motion_graphics.candidate_svg(pieces, "top"))
    assert root.tag == f"{SVG}svg" and [el.tag for el in root] == [f"{SVG}path", f"{SVG}path"]
    x, y, w, h = (float(v) for v in root.get("viewBox").split())
    assert (float(root.get("width")), float(root.get("height"))) == pytest.approx((w, h), abs=0.01)
    ref = motion_graphics.reference()
    r, (ax, ay) = ref["r"], ref["anchors"]["top"]
    # around the pieces alone (2 r wide, 5.5 r tall with the ring's line), with a quarter r about them
    assert w == pytest.approx(2.5 * r, abs=0.1) and h == pytest.approx((5.5 + 0.15 + 0.5) * r, abs=0.1)
    assert x == pytest.approx(ax - 1.25 * r, abs=0.05) and y == pytest.approx(ay - (5.5 + 0.15 + 0.25) * r, abs=0.05)
    assert root[0].get("fill") == "#F2463A" and root[1].get("stroke") == "#FFC928"
    assert root[1].get("stroke-opacity") == "0.80"
    # another anchor: the same shapes, elsewhere
    other = candidate_root(motion_graphics.candidate_svg(pieces, "cheek_L"))
    assert other.get("viewBox") != root.get("viewBox") and other.get("width") == root.get("width")
    # a color off the palette, an anchor or pieces there are none of: refused, never drawn
    off = [{**pieces[0], "shapes": [{**pieces[0]["shapes"][0], "fill": '#000" onload="x'}]}]
    for bad in ((off, "top"), (pieces, "nose"), ([], "top")):
        with pytest.raises(ValueError):
            motion_graphics.candidate_svg(*bad)


# ---- warnings (shown, never fixed): motion_graphics.graphic_warnings, added by motion_style.style_warnings

STILL = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}, {"frame": 6, "show": 100}, {"frame": 40, "show": 100},
         {"frame": 46, "show": 0}, {"frame": 60, "show": 0}]


def a_graphic(anchor="top", pivot=(0.0, 0.0), shape=None, keys=None, name="blob"):
    """A small red ball at `pivot` (r from the anchor), shown from frame 6 to 40 where it was put."""
    shape = shape or {"type": "circle", "cx": pivot[0], "cy": pivot[1], "r": 0.5, "fill": "#F2463A"}
    return {"name": name, "anchor": anchor, "pieces": [{"pivot": list(pivot), "shapes": [shape],
                                                       "keys": copy.deepcopy(STILL if keys is None else keys)}]}


def made_of(graphic, clean=True, frames=60, **edit):
    """The motion the maker builds of an edit with the graphic (and any other part of the edit given)."""
    import motion_edit
    cleaned, fixes = motion_edit.clean_edit({**from_rest(frames), "graphics": [graphic], **edit}, None)
    assert not clean or fixes == [], fixes  # (a sample that is clean is warned, not fixed)
    return motion_edit.build(cleaned, None, "u_w")


def made_at(anchor, pivot, **kw):
    return made_of(a_graphic(anchor, pivot, **kw))


def warned(m):
    return motion_graphics.graphic_warnings(m)


def test_a_graphic_over_the_eyes_is_warned_not_changed():
    import motion_style
    m = made_at("spot", pivot=[-3.0, 3.5])   # (from the marks' spot onto the right eye)
    before = copy.deepcopy(m.graphics)
    got = motion_style.style_warnings(m)
    assert "새 그림 blob: 얼굴(눈)을 가립니다" in got and m.graphics == before
    assert any("얼굴" in w for w in got)
    assert warned(m) == ["새 그림 blob: 얼굴(눈)을 가립니다"]  # (this and nothing else)


def test_a_graphic_over_the_mouth_is_warned():
    assert warned(made_at("spot", pivot=[-3.27, 5.4])) == ["새 그림 blob: 얼굴(입)을 가립니다"]


def a_rect(x0, y0, x1, y1):
    """A filled rectangle of a path, in r from the anchor."""
    return {"type": "path", "d": f"M{x0:.2f} {y0:.2f}L{x1:.2f} {y0:.2f}L{x1:.2f} {y1:.2f}L{x0:.2f} {y1:.2f}Z",
            "fill": "#F2463A"}


def test_a_graphic_that_slides_over_the_eye_later_is_warned():
    """At the frame it is most shown (the first it is whole: 6) it stands at the spot; it slides onto the right eye
    by frame 40, still shown."""
    slide = copy.deepcopy(STILL)
    slide[3].update(x=-3.0, y=3.5)
    slide[4].update(x=-3.0, y=3.5)
    assert warned(made_at("spot", [0.0, 0.0], keys=slide)) == ["새 그림 blob: 얼굴(눈)을 가립니다"]


def test_a_graphic_over_the_eye_only_while_hidden_is_not_warned():
    hop = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}, {"frame": 10, "show": 0, "x": -3.0, "y": 3.5},
           {"frame": 12, "show": 0}, {"frame": 16, "show": 100}, {"frame": 40, "show": 100},
           {"frame": 46, "show": 0}, {"frame": 60, "show": 0}]
    assert not any("얼굴" in w for w in warned(made_at("spot", [0.0, 0.0], keys=hop)))


@pytest.mark.parametrize("anchor,radius,warns", [
    ("cheek_L", 0.6, False), ("cheek_R", 0.6, False),  # an ordinary mark on a cheek: only the edge of the eye
    ("cheek_L", 1.5, True), ("cheek_R", 1.5, True)])   # one that covers the eye
def test_a_graphic_on_a_cheek_is_warned_only_when_it_covers_a_good_part_of_the_face(anchor, radius, warns):
    ball = {"type": "circle", "cx": 0.0, "cy": 0.0, "r": radius, "fill": "#F2463A"}
    got = [w for w in warned(made_at(anchor, [0.0, 0.0], shape=ball)) if "얼굴" in w]
    assert bool(got) == warns, got


def test_the_eye_is_covered_at_a_quarter_of_its_disc():
    """A rectangle over the right eye from a vertical edge to the spot's side: the disc part right of an edge d eye
    radii from its center is 25% at d = 0.4, 31% at d = 0.3, 20% at d = 0.5 (-3.0 is the eye's center from the spot)."""
    def over(d):
        return warned(made_at("spot", [0.0, 0.0], shape=a_rect(-3.0 + d, 2.0, 0.0, 5.0)))
    assert over(0.5) == []
    assert over(0.3) == ["새 그림 blob: 얼굴(눈)을 가립니다"]


def test_the_mouth_is_covered_at_a_quarter_of_its_box():
    """A rectangle over the mouth's whole height from the spot's side back to a share of its width (the mouth runs
    from x -4.21 to -2.33 r and from y 5.28 to 5.50 r of the spot)."""
    def over(share):
        left = -2.33 - share * 1.88
        return warned(made_at("spot", [0.0, 0.0], shape=a_rect(left, 5.1, 0.0, 5.7)))
    assert over(0.2) == []
    assert over(0.4) == ["새 그림 blob: 얼굴(입)을 가립니다"]


def test_a_piece_without_a_show_track_is_hidden_in_the_warnings_and_in_the_preview_alike():
    """Only in an imported file: the piece is a hidden part that nothing shows."""
    m = made_at("spot", pivot=[-3.0, 3.5])
    assert warned(m) == ["새 그림 blob: 얼굴(눈)을 가립니다"]
    del m.opacity["g_blob_0"]
    assert warned(m) == []
    groups = [el for el in ET.fromstring(motion_graphics.preview_svg(m.graphics[0], m)) if el.tag == f"{SVG}g"]
    assert [float(g.get("opacity")) for g in groups] == [0.0]


def test_the_existing_motions_get_no_graphic_warnings():
    import motions
    for make in motions.ALL:
        assert not motion_graphics.graphic_warnings(make())


def test_an_ordinary_graphic_gets_no_warning():  # the flame: normal size, up on the head, slow
    import motion_style
    m = made()
    assert warned(m) == []
    assert not [w for w in motion_style.style_warnings(m) if w.startswith("새 그림")]


def test_a_motion_without_graphics_gets_no_graphic_warning():
    import motion_edit
    import motion_style
    m = motion_edit.build(motion_edit.clean_edit(from_rest(60), None)[0], None, "u_p")
    assert m.graphics is None and warned(m) == []
    assert not [w for w in motion_style.style_warnings(m) if "새 그림" in w]


def test_a_big_graphic_is_warned_with_its_size_and_the_marks_largest():
    ref = motion_graphics.reference()
    big = {"type": "circle", "cx": 0.0, "cy": 0.0, "r": 3.5, "fill": "#F2463A"}  # 7r across: 9.9r corner to corner
    got = [w for w in warned(made_at("spot", [0.0, 0.0], shape=big)) if "큽니다" in w]
    assert got == [f"새 그림 blob: 기존 기호보다 큽니다 (9.9r, 기호 최대 {ref['markMax']:.1f}r)"]
    inside = {"type": "circle", "cx": 0.0, "cy": 0.0, "r": 2.3, "fill": "#F2463A"}  # 6.5r < 1.5 × 4.6r
    assert not [w for w in warned(made_at("spot", [0.0, 0.0], shape=inside)) if "큽니다" in w]


def test_a_sized_graphic_is_not_called_big():
    import motion_style
    big = {"type": "circle", "cx": 0.0, "cy": 0.0, "r": 3.5, "fill": "#F2463A"}
    m = made_at("spot", [0.0, 0.0], shape=big)
    assert any("기존 기호보다 큽니다" in w for w in motion_graphics.graphic_warnings(m))
    assert not any("기존 기호보다 큽니다" in w for w in motion_graphics.graphic_warnings(m, sized={"blob"}))
    assert not any("기존 기호보다 큽니다" in w for w in motion_style.style_warnings(m, sized=frozenset({"blob"})))
    assert any("기존 기호보다 큽니다" in w for w in motion_graphics.graphic_warnings(m, sized={"other"}))


def test_the_size_measured_on_the_keys_is_the_warning_s():
    def cleaned(g):
        return motion_graphics.clean_graphics([g], 60, [])[0]
    big = cleaned(a_graphic("spot", shape={"type": "circle", "cx": 0.0, "cy": 0.0, "r": 3.5, "fill": "#F2463A"}))
    assert motion_graphics.graphic_size(big, 60) == pytest.approx(7 * 2 ** 0.5)   # (9.9r corner to corner)
    assert motion_graphics.graphic_width(big, 60) == pytest.approx(7.0)
    assert motion_graphics.graphic_extent(big, 60) == pytest.approx((-3.5, -3.5, 3.5, 3.5))
    hidden = cleaned(a_graphic("spot", keys=[{**k, "show": 0} for k in STILL]))
    assert motion_graphics.graphic_size(hidden, 60) == 0.0 and motion_graphics.graphic_extent(hidden, 60) is None


def test_a_graphic_shifted_moves_every_key():
    g = flame()
    moved = motion_graphics.graphic_shifted(g, 1.0, -0.5)
    assert g == flame()
    for a, b in zip(g["pieces"], moved["pieces"]):
        assert [(k.get("x", 0.0) + 1.0, k.get("y", 0.0) - 0.5) for k in a["keys"]] == \
            pytest.approx([(k["x"], k["y"]) for k in b["keys"]])


def test_the_size_is_what_is_seen_a_piece_sized_up_counts_and_one_hidden_does_not():
    ball = {"type": "circle", "cx": 0.0, "cy": 0.0, "r": 1.0, "fill": "#F2463A"}  # 2r across
    grown = copy.deepcopy(STILL)
    grown[2]["scale"] = grown[3]["scale"] = 300  # shown at 3 ×: 6r across, 8.5r corner to corner
    assert any("큽니다" in w for w in warned(made_at("spot", [0.0, 0.0], shape=ball, keys=grown)))
    hidden = copy.deepcopy(STILL)
    for k in hidden:
        k["show"], k["scale"] = 0, 300
    assert not any("큽니다" in w for w in warned(made_at("spot", [0.0, 0.0], shape=ball, keys=hidden)))


def test_a_fast_graphic_is_warned_and_a_slow_one_is_not():
    ref = motion_graphics.reference()
    fast = copy.deepcopy(STILL)
    fast[3].update(frame=9, x=5.0)   # 5r in 3 frames after it stands from frame 6
    fast[4].update(x=5.0)
    got = [w for w in warned(made_at("spot", [0.0, 0.0], keys=fast)) if "빠르게" in w]
    assert len(got) == 1 and got[0].startswith("새 그림 blob: 기존 기호보다 훨씬 빠르게") and \
        f"기호 최대 {ref['speed']:.2f}r" in got[0]
    slow = copy.deepcopy(STILL)
    slow[3].update(x=5.0)            # the same 5r over 34 frames, and it stays there
    slow[4].update(x=5.0)
    assert not any("빠르게" in w for w in warned(made_at("spot", [0.0, 0.0], keys=slow)))


def test_a_move_while_hidden_is_not_a_fast_one():
    jump = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}, {"frame": 10, "show": 0},
            {"frame": 12, "show": 0, "x": 5.0},      # 2.5r a frame, hidden: nobody sees it
            {"frame": 16, "show": 100, "x": 5.0}, {"frame": 40, "show": 100, "x": 5.0},
            {"frame": 46, "show": 0, "x": 5.0}, {"frame": 60, "show": 0}]
    assert not any("빠르게" in w for w in warned(made_at("spot", [0.0, 0.0], keys=jump)))


def test_on_a_key_frame_the_piece_is_as_the_key_says():
    """The 'in' ease's bezier ends a hair short of 1 (0.9999999999999999): a hiding key's pose was shown at 1.4e-14
    on its own frame, so cleaning shrank the graphic for a pose nobody sees and a move while hidden was fast."""
    pose = {"y": 0.0, "rotate": 0.0, "scale": 100.0}
    keys = [{"frame": 0, "x": 0.0, "show": 0.0, "ease": "inout", **pose},
            {"frame": 26, "x": 0.0, "show": 100.0, "ease": "out", **pose},
            {"frame": 30, "x": 12.0, "show": 0.0, "ease": "in", **pose},
            {"frame": 60, "x": 12.0, "show": 0.0, "ease": "inout", **pose}]
    assert motion_graphics.values_at(keys, 30) == {"x": 12.0, "show": 0.0, **pose}

    def spark(keys):
        return {"name": "spark", "anchor": "cheek_R", "pieces": [{"pivot": [0.0, 0.0], "shapes": [
            {"type": "circle", "cx": 0.0, "cy": 0.0, "r": 0.3, "fill": "#FFC928"}], "keys": keys}]}

    def k(f, x, show, ease):
        return {"frame": f, "x": x, "show": show, "ease": ease}
    # fades out moving right, its hiding key's pose off the canvas: hidden there, so not shrunk
    fixes = []
    motion_graphics.clean_graphics([spark([k(0, 0, 0, "inout"), k(10, 0, 0, "inout"), k(14, 0, 100, "out"),
                                           k(26, 0, 100, "linear"), k(30, 12, 0, "in"), k(60, 12, 0, "inout")])],
                                   60, fixes)
    assert not any("줄임" in f for f in fixes), fixes
    # fades out in place, then moved away while hidden: no fast move
    moved = made_of(spark([k(0, 0, 0, "inout"), k(10, 0, 0, "inout"), k(14, 0, 100, "out"), k(26, 0, 100, "linear"),
                           k(30, 0, 0, "in"), k(31, 8, 0, "linear"), k(60, 8, 0, "inout")]))
    assert not any("빠르게" in w for w in warned(moved)), warned(moved)


def test_a_mark_not_recorded_at_an_anchor_meets_no_graphic():
    """The sweat, the sigh, the heartbeat... are drawn from their own parts, not known to be at an anchor: a graphic at
    the marks' spot shown with them is not warned (the anger, recorded at spot, still is)."""
    ref = motion_graphics.reference()
    assert motion_graphics.mark_anchor("sweat", ("sweat",), ref) is None
    assert motion_graphics.mark_anchor("anger", ("anger",), ref) == "spot"
    assert warned(made_of(a_graphic("spot"), marks=[{"name": "sweat", "frame": 4}])) == []
    assert warned(made_of(a_graphic("spot"), marks=[{"name": "anger", "frame": 4}])) == \
        ["새 그림 blob: 기존 기호(빠직)와 같은 기준점(spot)에서 같은 때에 보입니다"]


@pytest.mark.parametrize("width,warns", [(0.1, True), (0.16, False), (0.3, False), (0.5, False), (0.8, True)])
def test_a_line_outside_the_marks_widths_is_warned(width, warns):
    lo, hi = motion_graphics.reference()["strokes"]
    line = {"type": "path", "d": "M0.00 0.00L1.00 0.00", "stroke": "#F2463A", "width": width}
    got = [w for w in warned(made_at("spot", [0.0, 0.0], shape=line)) if "굵기" in w]
    assert got == ([f"새 그림 blob: 선 굵기가 기존 기호 범위를 벗어납니다 ({width:.2f}r, 기호 {lo:g}~{hi:g}r)"]
                   if warns else [])


def test_a_graphic_shown_with_a_mark_at_the_same_anchor_is_warned_once():
    anger = [{"name": "anger", "frame": 4}]   # the vein shows from frame 5 to 50, drawn from the marks' spot
    assert warned(made_of(a_graphic("spot"), marks=anger)) == \
        ["새 그림 blob: 기존 기호(빠직)와 같은 기준점(spot)에서 같은 때에 보입니다"]
    assert warned(made_of(a_graphic("top"), marks=anger)) == []   # the head top is not the marks' spot
    late = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}, {"frame": 50, "show": 0}, {"frame": 53, "show": 100},
            {"frame": 55, "show": 100}, {"frame": 58, "show": 0}, {"frame": 60, "show": 0}]
    assert warned(made_of(a_graphic("spot", keys=late), marks=anger)) == []   # it comes when the mark has gone


def test_a_mark_drawn_from_the_head_top_overlaps_a_graphic_there():
    stars = [{"name": "stars", "frame": 4}]   # the dizzy stars orbit the head top (the reference's star_a)
    assert motion_graphics.reference()["marks"]["star_a"]["anchor"] == "top"
    long = STILL[:-1] + [{"frame": 100, "show": 0}]
    assert warned(made_of(a_graphic("top", keys=long), frames=100, marks=stars)) == \
        ["새 그림 blob: 기존 기호(도는 별)와 같은 기준점(top)에서 같은 때에 보입니다"]
    assert warned(made_of(a_graphic("spot", keys=long), frames=100, marks=stars)) == []


def test_each_kind_is_said_once_for_a_graphic():
    two = a_graphic("spot", [-3.0, 3.5])   # two pieces over the eye: one line
    two["pieces"].append(copy.deepcopy(two["pieces"][0]))
    assert warned(made_of(two)) == ["새 그림 blob: 얼굴(눈)을 가립니다"]


def test_a_graphic_that_blinks_is_warned_and_one_that_comes_three_times_is_not():
    def blinking(times, every):
        keys = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}]
        for i in range(times):
            f = 4 + every * i
            keys += [{"frame": f, "show": 100}, {"frame": f + every // 2, "show": 0}]
        return keys + [{"frame": 60, "show": 0}]
    four = made_of(a_graphic("top", keys=blinking(4, 6)))   # up at 4, 10, 16, 22: four in 18 frames
    assert warned(four) == ["새 그림 blob: 30프레임 안에 4번 나타났다 사라져 깜빡입니다"]
    assert warned(made_of(a_graphic("top", keys=blinking(3, 6)))) == []
    assert warned(made_of(a_graphic("top", keys=blinking(4, 12)))) == []  # up at 4, 16, 28, 40: 36 frames apart


def test_a_cleaned_dense_alternation_still_blinks_and_is_warned():
    """clean_graphics softens a show that changes by 0↔100 every frame to 0↔49 (it cannot be spread): it blinks on
    the screen all the same."""
    keys = [{"frame": 0, "show": 0}, {"frame": 1, "show": 0}]
    keys += [{"frame": f, "show": 100 * (f % 2)} for f in range(4, 20)]
    keys += [{"frame": 60, "show": 0}]
    m = made_of(a_graphic("top", keys=keys), clean=False)
    shows = [round(float(m.opacity["g_blob_0"].value(f))) for f in range(3, 15)]
    assert shows == [0, 49, 0, 49, 0, 49, 0, 49, 0, 49, 0, 49]  # (softened: never as much as 50)
    assert any("깜빡입니다" in w for w in warned(m))


def test_a_graphic_that_fades_in_and_out_once_does_not_blink():
    assert not any("깜빡" in w for w in warned(made()))
