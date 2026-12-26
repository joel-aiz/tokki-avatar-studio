"""The 리깅 테스트's 조각 card: a converted v2 outfit's pieces replaced by the designer's, kept in
tools/pose_rig_lab/part_overrides.json (GET / PUT /api/rig-test/parts) and built into the page."""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "pipeline")]
import studio_server  # noqa: E402
from test_motion_create_server import server  # noqa: E402,F401  (the studio in this process)
from test_motion_create_server import _raw  # noqa: E402

GOOD = {"item": "top/top001", "index": 2, "override": {"from": "0123abcd", "paths": [
    {"d": "M10 10L20 10L20 20Z", "fill": "#3B6FD8", "data-color": "top"}]}}


def test_a_replaced_piece_is_checked_saved_and_taken_back(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_server, "PART_OVERRIDES", tmp_path / "part_overrides.json")
    monkeypatch.setattr(studio_server, "PART_HISTORY", tmp_path / "part_history.json")
    assert studio_server.part_overrides() == {}
    saved = studio_server.save_part_override(GOOD)
    assert saved == {"top/top001": {"2": GOOD["override"]}}
    assert json.loads((tmp_path / "part_overrides.json").read_text()) == saved
    for bad in ({**GOOD, "item": "../x"}, {**GOOD, "index": -1}, {**GOOD, "index": True},
                {**GOOD, "override": {"from": "zz", "paths": []}},
                {**GOOD, "override": {"from": "0123abcd", "paths": [{"d": "M0 0<script>"}]}},
                {**GOOD, "override": {"from": "0123abcd", "paths": [{"d": "M0 0Z", "fill": "red"}]}},
                {**GOOD, "override": {"from": "0123abcd", "paths": [{"d": "M0 0Z", "onload": "x"}]}},
                {**GOOD, "override": {"from": "0123abcd", "paths": [{"d": "M0 0Z"}] * 51}}):
        with pytest.raises(ValueError):
            studio_server.save_part_override(bad)
    assert studio_server.save_part_override({**GOOD, "override": None}) == {}
    (tmp_path / "part_overrides.json").write_text('{"top/top001": {"1": {"from": "bad"}}, "x": 3')
    assert studio_server.part_overrides() == {}


def test_an_outfits_pieces_are_saved_whole_with_what_they_were_before(server, tmp_path, monkeypatch):  # noqa: F811
    """{"item", "pieces"}: all at once, a bottom's in its hip width (#half); each save's history; the outfits adjusted said."""
    for name in ("PART_OVERRIDES", "PART_HISTORY", "TOP_FITS", "HIP_WIDTHS", "ITEM_RULES_V2"):
        monkeypatch.setattr(studio_server, name, tmp_path / f"{name}.json")
    o, item = GOOD["override"], "bottom/bottom001#half"
    save = lambda pieces: studio_server.save_part_override({"item": item, "pieces": pieces})  # noqa: E731
    assert save({"3": o, "1": o}) == {item: {"1": o, "3": o}} and save({"1": o, "3": o}) == {item: {"1": o, "3": o}}
    studio_server.save_top_fit({"item": "top/top016", "fit": {"skirt": "out"}})
    studio_server.save_hip_width({"item": "bottom/bottom002", "mode": "half"})  # (the default: no adjustment)
    assert _raw(server, "GET", "/api/rig-test/adjusted") == (200, {"top/top016": {"fit": ["치마와 입을 때: 밖으로"], "pieces": 0},
                                                                  "bottom/bottom001": {"fit": [], "pieces": 2}})
    assert save({}) == {} and studio_server.part_overrides() == {}
    code, past = _raw(server, "GET", "/api/rig-test/part-history?item=bottom%2Fbottom001%23half")
    assert code == 200 and [h["pieces"] for h in past] == [{"1": o, "3": o}, {}], past  # (saved the same: no entry)
    assert save(past[0]["pieces"]) == {item: {"1": o, "3": o}}
    for bad in ({"item": item, "pieces": {"x": o}}, {"item": item, "pieces": {"1": None}}, {"item": "bottom/bottom001#wide", "pieces": {}}):
        with pytest.raises(ValueError):
            studio_server.save_part_override(bad)


def test_one_outfit_is_checked_alone(server, tmp_path, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(studio_server, "run_check_all", lambda job, progress: asked.append(job["check"]) or {"run": "none"})
    server.post("/api/check-runs", {"groups": ["outline", "same"], "items": ["bottom/bottom001"]}, expect=202)
    for bad in ({"groups": ["motions"], "items": ["bottom/bottom001"]}, {"groups": ["same"], "items": ["--quick"]}):
        server.post("/api/check-runs", bad, expect=400)
    for _ in range(50):
        if asked:
            break
        time.sleep(0.1)
    assert asked == [{"groups": ["outline", "same"], "quick": False, "items": ["bottom/bottom001"]}]


def test_the_page_saves_over_http_and_another_site_cannot(server, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(studio_server, "PART_OVERRIDES", tmp_path / "part_overrides.json")
    monkeypatch.setattr(studio_server, "PART_HISTORY", tmp_path / "part_history.json")
    body = json.dumps(GOOD).encode()
    assert _raw(server, "PUT", "/api/rig-test/parts", body, {"Content-Type": "application/json",
                                                             "Origin": "http://evil.example"})[0] == 403
    assert not (tmp_path / "part_overrides.json").exists()
    assert _raw(server, "PUT", "/api/rig-test/parts", body, {"Content-Type": "application/json"})[0] == 200
    assert _raw(server, "GET", "/api/rig-test/parts") == (200, {"saved": {"top/top001": {"2": GOOD["override"]}},
                                                                "canSave": True, "canCheck": True})


def test_the_page_is_built_with_the_card_and_the_saved_pieces():
    page = (ROOT / "catalog" / "rig_test" / "index.html").read_text()
    assert "/*PART_OVERRIDES*/" not in page and "/*PARTS_EDIT_JS*/" not in page and 'id = "partsCard"' in page


def test_the_card_edits_a_piece_puts_an_svg_in_its_place_and_saves_it(server, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(studio_server, "PART_OVERRIDES", tmp_path / "part_overrides.json")
    monkeypatch.setattr(studio_server, "PART_HISTORY", tmp_path / "part_history.json")
    monkeypatch.setattr(studio_server, "build_rig_test", lambda: {"stale": []})  # (never the repo's page)
    monkeypatch.setattr(studio_server, "run_check_all", lambda job, progress: {"run": "none"})
    svg = tmp_path / "piece.svg"  # (as Figma exports a 200 × 280 frame at ×4: a group moved, a rect and a line)
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="1120" viewBox="0 0 800 1120">'
                   '<g transform="translate(40 0)"><rect x="300" y="600" width="80" height="40" fill="#9a9fa4"/></g>'
                   '<path d="M0 0L10 10" stroke="#000" fill="none"/></svg>')
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig_parts.js"), f"{server.base}/rig_test/index.html", str(svg)],
                          capture_output=True, text=True, cwd=ROOT, timeout=180)
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    assert not got["errors"], got["errors"]
    assert len(got["listed"]) == got["apart"] > 5, got
    shown = got["shown"]  # (the pieces' own box: narrower than the drawing's 200, the card as wide as the pane lets)
    assert shown["view"][0] < 200 and shown["view"][1] < 280 and shown["width"] > 300, shown
    assert shown["bones"][0] == "몸통" and all(not n.isdigit() for n in shown["names"]), shown
    # (top001 is plain: its pieces are the sleeves' bases and the shoulders, no 무늬)
    assert {"바탕", "어깨", "옷 색 면"} <= set(shown["names"]) and not any(n.startswith("무늬") for n in shown["names"]), shown
    assert shown["groups"] == ["색", "리소스", "검사", "되돌리기"], shown  # (수정사항 적용하기 on its own row, no label)
    assert shown["title"] == "top/top001 · 위팔 L · 어깨", shown  # (piece 0: the torso's shoulder gone with the left arm)
    # under it, what the piece is, what moves it, and the motions and poses that turn the left upper arm
    assert "어깨 부분" in shown["about"] and "왼쪽 위팔" in shown["about"] and "움직이는 모션" in shown["about"], shown
    assert "만세" in shown["about"] or "동작01" in shown["about"], shown
    assert got["changedByDrag"] and got["marked"].endswith("*") and got["saveOn"] and got["undone"], got
    assert "선" in got["warn"], got  # (the line left out, said)
    # (the shoulder is the torso's recolorable face: the rect painted its color keeps its data-color)
    assert got["replaced"] == [{"d": "M85 150L105 150L105 160L85 160Z", "fill": "#9A9FA4", "data-color": "top"}], got
    report = got["report"]  # (the fake connection: from the numbers, the area far from the converted piece's)
    assert report["verdict"] == "check" and "넓이" in got["card"] and "반영" in got["card"], report
    assert got["reverted"] is None and got["back"] == got["replaced"], got  # (the fix taken, then undone)
    assert got["saved"].startswith("저장됨"), got
    saved = json.loads((tmp_path / "part_overrides.json").read_text())
    assert saved["top/top001"]["0"]["paths"] == got["replaced"]
    assert got["after"]["mark"].endswith("✎") and got["after"]["overrides"]["top/top001"]["0"]["paths"] == got["replaced"]
    assert got["replacedShown"], got
    # (edited, the button pressed, 상의's list, 하의's list, worn top, worn bottom)
    t1, t5, b1, b2, legs = "top/top001", "top/top005", "bottom/bottom001", "bottom/bottom002", "base/legs"
    assert got["slots"] == {"mixed": [0, 0], "all": True, "out": [
        [b1, "하의", t1, b1, t1, b1], [t1, "상의", t1, b1, t1, b1], [t1, "상의", t1, b2, t1, b2],
        [t5, "상의", t5, b2, t5, b2], [legs, "하의", t5, legs, t5, b2], [legs, "하의", t5, legs, t5, b1]]}, got["slots"]


def test_claudes_report_is_cleaned_to_what_the_card_shows():
    import part_check
    nums = {"dx": 0, "dy": 0, "factor": 0, "color": "", "d": ""}
    answer = {"verdict": "bad", "summary": "  팔꿈치에서   틈이 보입니다 ", "issues": [
        {"severity": "low", "title": "색", "detail": "x", "fix": {**nums, "op": "fill", "label": "옷 색", "color": "#3b6fd8"}},
        {"severity": "high", "title": "틈", "detail": "y" * 900, "fix": {**nums, "op": "move", "label": "옮기기", "dx": 50, "dy": -1}},
        {"severity": "mid", "title": "다시 그림", "detail": "", "fix": {**nums, "op": "paths", "label": "", "d": "M0 0L1 1Z<script>"}},
        {"severity": "mid", "title": "크기", "detail": "", "fix": {**nums, "op": "scale", "label": "줄이기", "factor": 9}},
        {"severity": "odd", "title": "", "detail": "", "fix": {**nums, "op": "none", "label": ""}}]}
    report, dropped = part_check.clean_report(answer)
    assert report["verdict"] == "bad" and report["summary"] == "팔꿈치에서 틈이 보입니다"
    assert [i["title"] for i in report["issues"]] == ["틈", "다시 그림", "크기", "색"]  # (the worst first; no title: out)
    assert report["issues"][0]["fix"] == {"op": "move", "label": "옮기기", "dx": 20.0, "dy": -1.0}  # (at most 20)
    assert len(report["issues"][0]["detail"]) <= part_check.TEXT_MAX
    assert report["issues"][1]["fix"] is None and report["issues"][2]["fix"] is None and dropped == 2
    assert report["issues"][3]["fix"] == {"op": "fill", "label": "옷 색", "color": "#3B6FD8"}
    with pytest.raises(ValueError):
        part_check.clean_report({"verdict": "great"})


def test_a_check_is_a_job_of_the_ais_queue(server):  # noqa: F811
    import base64
    import io
    import time
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(buf, "PNG")
    pic = {"mediaType": "image/png", "data": base64.b64encode(buf.getvalue()).decode()}
    facts = {"item": "top/top001", "before": {"area": 100, "fills": ["#9A9FA4"]},
             "now": {"area": 40, "fills": ["#FF0000"], "outside": 3}}
    server.post("/api/rig-test/parts/check", {"facts": facts, "images": {"piece": pic}}, expect=400)
    job = server.post("/api/rig-test/parts/check", {"facts": facts, "images": {"piece": pic, "poses": pic}}, expect=202)
    assert job["action"] == "partcheck", job
    for _ in range(100):
        got = server.get(f"/api/jobs/{job['id']}")
        if got["state"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert got["state"] == "done", got
    report = got["result"]["report"]
    assert report["verdict"] == "bad" and [i["fix"]["op"] for i in report["issues"]] == ["move", "revert", "fill"], report
    assert "/api/rig-test/parts/check" in studio_server.APP_LEFT_OUT


def test_the_page_plays_as_the_studios_rig_tab():
    """The 리깅 테스트 laid out as 파츠 v1's 리깅 tab: the studio's player under the preview plays, pauses and scrubs a
    motion; 재생 plays the pose in and out (2 s); 초기화 leaves nothing to play."""
    page = (ROOT / "catalog" / "rig_test" / "index.html").as_uri()
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig_test_player.js"), page],
                          check=True, capture_output=True, text=True, cwd=ROOT)
    got = json.loads(done.stdout)
    assert got["errors"] == [], got
    out = got["out"]
    assert out["top"]["labels"] == ["아바타", "일체형", "상의", "하의", "신발", "양말", "자세"] and len(set(out["top"]["heights"])) == 1, out
    assert out["start"]["dis"] and out["start"]["btn"] == "▶", out
    assert out["back"] == "rgb(97, 97, 97)", out  # (the box filled with the drawing's backdrop: no white in its rounding)
    assert out["playing"]["btn"] == "❚❚" and int(out["playing"]["max"]) > 0 and int(out["playing"]["v"]) > 0, out
    assert out["paused"]["btn"] == "▶" and out["scrub"]["v"] == "10" and out["scrub"]["t"] == "0.3초", out
    # 모션 as 파츠 v1's: every motion a tile, in groups; 모션 크기 off till one is picked, sizing the frame shown
    assert out["motions"]["groups"] == ["동작", "감정", "운동 · 춤", "시험 샘플"], out
    assert out["motions"]["tiles"] == out["motions"]["all"], out
    assert out["sizeBefore"]["off"] and out["sizeBefore"]["picked"] == [], out
    assert out["sized"] == {"changed": True, "back": "1배"} and not out["sizeOn"]["off"] and out["sizeOn"]["picked"] == ["st_idle"], out
    assert out["pose"]["dis"], out  # (a pose picked: the motion let go)
    assert out["rigPlay"]["btn"] == "❚❚" and out["rigPlay"]["max"] == "60", out
    assert out["reset"]["dis"], out
    assert out["previewPlay"]["btn"] == "❚❚" and out["previewPlay"]["max"] == "60", out  # (▶ with nothing: the pose)
    wear = out["wear"]
    assert wear["alone"] == {"top": "", "bottom": "", "shut": False, "note": "", "on": False}, wear
    assert wear["edit"]["top"] == "top/top001" and wear["edit"]["bottom"] == "" and "bottom999" in wear["edit"]["note"], wear
    assert wear["sample"] == {"top": "", "bottom": "", "shut": False, "note": "", "on": True}, wear
    assert wear["over"]["top"] == "top/top005" and wear["sampleBack"] == wear["sample"], wear  # (picked over the samples, 샘플 의상 puts them back)
    assert wear["back"] == wear["edit"], wear
    # 상의 · 하의 picked here: kept when the studio sends the same outfit again, 지금 아바타 puts 편집's back
    assert wear["picked"]["top"] == "top/top005" and wear["picked"]["note"] == "" and wear["again"] == wear["picked"], wear
    assert wear["undone"] == wear["edit"], wear


def test_the_rules_are_checked_saved_and_taken_away(server, tmp_path, monkeypatch):  # noqa: F811
    """PUT / GET /api/rig-test/rules: the 리깅 테스트's 각도 룰 (degrees from the rest pose) checked, written whole, and
    taken away with null; another site's page cannot write them."""
    monkeypatch.setattr(studio_server, "JOINT_RULES_V2", tmp_path / "joint_rules_v2.json")
    assert _raw(server, "GET", "/api/rig-test/rules") == (200, {"saved": None, "canSave": True})
    body = json.dumps({"rules": {"upperR": [-30, 0.3], "foreL": [-180, 180]}}).encode()
    assert _raw(server, "PUT", "/api/rig-test/rules", body, {"Content-Type": "application/json",
                                                             "Origin": "http://evil.example"})[0] == 403
    assert not (tmp_path / "joint_rules_v2.json").exists()
    assert _raw(server, "PUT", "/api/rig-test/rules", body, {"Content-Type": "application/json"}) == \
        (200, {"saved": {"foreL": [-180.0, 180.0], "upperR": [-30.0, 0.5]}})  # (the bones' order, half degrees)
    assert json.loads((tmp_path / "joint_rules_v2.json").read_text()) == {"foreL": [-180.0, 180.0], "upperR": [-30.0, 0.5]}
    for bad in ({"rules": {"pelvis": [0, 1]}}, {"rules": {"upperR": [5, -5]}}, {"rules": {"upperR": [0, 200]}},
                {"rules": {"upperR": [0, True]}}, {"rules": {"upperR": "0,1"}}, {"nope": 1}):
        assert _raw(server, "PUT", "/api/rig-test/rules", json.dumps(bad).encode(),
                    {"Content-Type": "application/json"})[0] == 400, bad
    assert _raw(server, "PUT", "/api/rig-test/rules", b'{"rules": null}', {"Content-Type": "application/json"}) == \
        (200, {"saved": None})
    assert not (tmp_path / "joint_rules_v2.json").exists()


def test_the_page_previews_the_rules_and_draws_within_the_saved(server, tmp_path, monkeypatch):  # noqa: F811
    """각도 룰's pane: the rules start where nothing is cut; the right upper arm narrowed to 0° names what it cuts and
    ends 관절 각도's slider there, 저장된 값으로 takes it back; saved, a reload draws every pose within it."""
    monkeypatch.setattr(studio_server, "JOINT_RULES_V2", tmp_path / "joint_rules_v2.json")
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig_rules.js"), f"{server.base}/rig_test/index.html"],
                          check=True, capture_output=True, text=True, cwd=ROOT)
    got = json.loads(done.stdout)
    assert got["errors"] == [], got
    out = got["out"]
    assert out["first"]["rows"] == 10 and out["first"]["inside"] and out["first"]["saved"] == "저장된 값 없음", out
    assert out["first"]["sliderMax"] == "180" and not out["first"]["save"], out  # (none saved: the joints free)
    # 대기, before 팔짱: the body as the motion 기본 대기 starts
    names = out["idle"]["names"]
    assert names[-1] == "양반다리"
    assert names[names.index("팔짱") - 1] == "대기" and out["idle"]["order"] and out["idle"]["off"] < 1e-6, out["idle"]
    assert out["narrowed"]["cut"] > 0 and out["narrowed"]["upperR"].endswith("~ 0") and out["narrowed"]["sliderMax"] == "0", out
    assert out["narrowed"]["back"] and out["narrowed"]["save"], out
    assert out["back"]["inside"] and out["back"]["sliderMax"] == "180" and not out["back"]["back"], out
    assert out["typed"] == ["12.5", True, "180", "180"], out["typed"]
    assert out["joint"] == [None, 33.3, "33.3", -180], out["joint"]
    assert out["saving"] == "저장됨" and json.loads((tmp_path / "joint_rules_v2.json").read_text())["upperR"][1] == 0, out
    assert out["reloaded"]["saved"].endswith("~ 0°") and out["reloaded"]["sliderMax"] == "0" and out["drawn"] <= 0, out
    assert out["reflect"]["build"] and "joint_rules_v2.json" in out["reflect"]["text"] and "v2 모션" in out["reflect"]["text"], out


def test_a_skirts_leg_ranges_are_checked_saved_and_taken_back(server, tmp_path, monkeypatch):  # noqa: F811
    """PUT / GET /api/rig-test/item-rules: a skirt's own 다리 허용 범위 (the legs' joints only, degrees from rest) checked
    and written beside the others'; null takes it back to the default; another site's page cannot write them."""
    monkeypatch.setattr(studio_server, "ITEM_RULES_V2", tmp_path / "item_rules.json")
    json_ = {"Content-Type": "application/json"}
    assert _raw(server, "GET", "/api/rig-test/item-rules") == (200, {"saved": {}, "canSave": True})
    body = json.dumps({"item": "bottom/bottom014", "rules": {"thighR": [-4, 3.2], "thighL": [-3, 4]}}).encode()
    assert _raw(server, "PUT", "/api/rig-test/item-rules", body, {**json_, "Origin": "http://evil.example"})[0] == 403
    assert not (tmp_path / "item_rules.json").exists()
    assert _raw(server, "PUT", "/api/rig-test/item-rules", body, json_) == \
        (200, {"saved": {"bottom/bottom014": {"thighL": [-3.0, 4.0], "thighR": [-4.0, 3.0]}}})
    two = json.dumps({"item": "bottom/bottom005", "rules": {"calfL": [-10, 10]}}).encode()
    assert set(_raw(server, "PUT", "/api/rig-test/item-rules", two, json_)[1]["saved"]) == {"bottom/bottom005", "bottom/bottom014"}
    for bad in ({"item": "bottom/bottom014", "rules": {"upperR": [0, 1]}}, {"item": "top/top001", "rules": {"thighL": [0, 1]}},
                {"item": "bottom/bottom014", "rules": {"thighL": [5, -5]}}, {"item": "bottom/../x", "rules": None}, {"nope": 1}):
        assert _raw(server, "PUT", "/api/rig-test/item-rules", json.dumps(bad).encode(), json_)[0] == 400, bad
    back = json.dumps({"item": "bottom/bottom014", "rules": None}).encode()
    assert _raw(server, "PUT", "/api/rig-test/item-rules", back, json_) == (200, {"saved": {"bottom/bottom005": {"calfL": [-10.0, 10.0]}}})
    (tmp_path / "item_rules.json").write_text('{"bottom/bottom001": {"upperR": [0, 1]}, "x": {}}')  # (not one: left out)
    assert _raw(server, "GET", "/api/rig-test/item-rules") == (200, {"saved": {}, "canSave": True})


def test_a_skirt_is_worn_on_the_pelvis_its_legs_within_its_ranges(server, tmp_path, monkeypatch):  # noqa: F811
    """A skirt worn: all on the pelvis, its legs within the skirts' default (±5° at the hips); 의상 조정's sliders narrow
    this skirt's alone, saved a reload draws within them, another skirt keeps the default and trousers have none."""
    monkeypatch.setattr(studio_server, "ITEM_RULES_V2", tmp_path / "item_rules.json")
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig_skirt.js"), f"{server.base}/rig_test/index.html"],
                          check=True, capture_output=True, text=True, cwd=ROOT)
    got = json.loads(done.stdout)
    assert got["errors"] == [], got
    out = got["out"]
    assert out["first"]["shown"] and out["first"]["rows"] == 4 and out["first"]["thighL"] == "-5 ~ 5", out
    assert out["first"]["widest"] <= 5 and out["first"]["skirtPelvis"] and not out["first"]["save"], out
    assert out["narrowed"]["thighL"] == "-2 ~ 2" and out["narrowed"]["widest"] <= 2 and out["narrowed"]["save"], out
    assert out["saving"] == "저장됨", out
    assert json.loads((tmp_path / "item_rules.json").read_text())["bottom/bottom014"]["thighL"] == [-2, 2]
    assert out["reloaded"]["thighL"] == "-2 ~ 2" and out["reloaded"]["widest"] <= 2 and not out["reloaded"]["save"], out
    assert out["other"]["shown"] and out["other"]["thighL"] == "-5 ~ 5" and out["other"]["widest"] <= 5, out
    assert not out["trousers"]["shown"] and out["trousers"]["widest"] > 5, out


def test_reflect_names_what_is_to_be_made_again(server, tmp_path, monkeypatch):  # noqa: F811
    """GET /api/rig/reflect: the engine's references' sources changed since they were made (their noted hashes), and the
    리깅 테스트's saved files its page has not got; POST /api/rig-test/build makes the page again (here a stand-in
    script), from this server's own page only."""
    import hashlib
    same, changed = tmp_path / "same.txt", tmp_path / "changed.txt"
    same.write_text("a"); changed.write_text("b")
    root = tmp_path
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps({"files": {"same.txt": hashlib.sha1(b"a").hexdigest(), "changed.txt": "0" * 40,
                                             "gone.txt": "0" * 40}}))
    hips, parts, rules = tmp_path / "hip_widths.json", tmp_path / "part_overrides.json", tmp_path / "joint_rules_v2.json"
    hips.write_text('{"bottom/bottom024": "orig"}\n'); parts.write_text("{}\n"); rules.write_text('{"upperR": [-30, 0]}\n')
    page = tmp_path / "index.html"
    page.write_text('const HIP_WIDTHS = {"bottom/bottom024": "orig"}\n;\nconst PART_OVERRIDES = {}\n;\nconst JOINT_RULES_V2 = null;')
    for name, value in (("ROOT", root), ("ENGINE_SOURCES", sources), ("HIP_WIDTHS", hips), ("PART_OVERRIDES", parts),
                        ("JOINT_RULES_V2", rules), ("RIG_TEST_PAGE", page),
                        ("TOP_FITS", tmp_path / "top_fits.json"), ("ITEM_RULES_V2", tmp_path / "item_rules.json")):  # (none saved: the git files' left out of this page)
        monkeypatch.setattr(studio_server, name, value)
    assert _raw(server, "GET", "/api/rig/reflect") == (200, {
        "engine": {"checked": True, "changed": ["changed.txt", "gone.txt"]}, "rigTest": {"stale": ["joint_rules_v2.json"]}})
    build = tmp_path / "build.py"  # (stands in for build.py: puts the rules into the page)
    build.write_text("import pathlib, sys\np = pathlib.Path(%r)\n"
                     "p.write_text(p.read_text().replace('JOINT_RULES_V2 = null', 'JOINT_RULES_V2 = ' + pathlib.Path(%r).read_text()))\n"
                     % (str(page), str(rules)))
    monkeypatch.setattr(studio_server, "RIG_TEST_BUILD", build)
    assert _raw(server, "POST", "/api/rig-test/build", b"{}", {"Content-Type": "application/json",
                                                               "Origin": "http://evil.example"})[0] == 403
    assert _raw(server, "POST", "/api/rig-test/build", b"{}", {"Content-Type": "application/json"}) == (200, {"stale": []})


def test_the_worn_top_fits_the_bottom():
    """The outfit is picked at the top (상의 · 하의); 의상 맞춤 fits the top to the bottom: 밑단 폭, 넣어 입기, both, each top's
    own (top009 and top015 saved 보통 상의 길이), over the sample's trousers too."""
    page = (ROOT / "catalog" / "rig_test" / "index.html").as_uri()
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig_fit.js"), page], capture_output=True, text=True, cwd=ROOT, timeout=180)
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    assert not got["errors"], got["errors"]
    assert got["pickers"] == [True, True], got  # (at the top, by 지금 아바타 | 샘플 의상)
    assert got["chevron"] == {"url": "studio/icons/dropdown.svg", "size": "8px 5px", "at": "calc(100% - 10px) 50%", "pad": "24px", "w": 8, "h": 5}, got
    # the studio's dropdowns use the same file (viewer.html select, button.dd)
    viewer = (ROOT / "catalog" / "viewer.html").read_text()
    assert '--dd-arrow: url("studio/icons/dropdown.svg")' in viewer and "background-size: 8px 5px" in viewer
    c = got["combos"]
    assert c["worn"].startswith("상의 top005 (v2) · 하의 bottom002 (v2)") and "위의 「상의」·「하의」" in c["worn"], c
    rest = c["--"]
    assert rest["note"] == "" and c["W-"]["h"] == rest["h"] and c["W-"]["w"] > rest["w"] and "밑단 폭" in c["W-"]["note"], c
    # tucked: the top's lowest point on the waist (TUCK_OVER below its top), as wide as drawn
    assert c["-T"]["w"] == rest["w"] and abs(c["-T"]["bottom"] - (c["waist"] + 1.0)) < 0.3 and "길이 줄임" in c["-T"]["note"], c
    assert c["WT"]["h"] == c["-T"]["h"] and "밑단 폭" in c["WT"]["note"], c
    assert json.loads(c["kept"]) == {"width": "bottom", "length": "tuck"}, c  # (the top's own: top005's)
    assert c["other"] == {"w": "", "t": "", "note": ""} and c["back"] == {"w": "bottom", "t": "tuck"}, c
    # over the sample's trousers: tucked into their waist (top009 stood longer than their crotch, 모아보기)
    assert abs(c["sample"]["bottom"] - (c["sample"]["waist"] + 1.0)) < 0.3 and "길이 줄임" in c["sample"]["note"], c
    # top009, top015: saved to most tops' length (top_fits.json), whatever the bottom; top009's V as drawn
    assert len(c["saved"]) == 4, c
    for worn, r in c["saved"].items():
        assert r["t"] == "normal" and r["w"] == "" and abs(r["bottom"] - 183.4) < 0.3 and r["hip"] is worn.endswith("|"), (worn, r)
        assert (r["v"] == 165) is worn.startswith("top/top009"), (worn, r)
    assert c["short"] is None, c
    x0, x1, left, right = c["tuckedIn"]  # (top029 in bottom017: its body stood 2 out beside the belt)
    assert abs(left - x0) < 0.01 and abs(right - x1) < 0.01, c["tuckedIn"]
    assert c["shoes"] == {"n": 25, "over": True, "gone": True, "under": 2, "ankle": [], "back": True}, c["shoes"]
    assert c["socks"] == {"n": 27, "none": True, "long": 2, "knee": [True, True, True], "short": True, "back": True, "uneven": ["", "R", "LR"], "alone": [False, True, False, False], "under": True, "toes": ["#FEFFEC", "#F39F8D"],
                          "worn": [["none", "socks/socks003"], ["shoes/shoes001", "socks/socks003"], ["", ""]]}, c["socks"]
    assert c["setup"] == {"on": ["top/setup045", "bottom/setup045", "shoes/setup045", "socks/setup045"], "listed": [0, 0, 0, 0], "grid": [["일체형", ["top/setup045", "bottom/setup045", "shoes/setup045", "socks/setup045"], True]], "alone": "", "off": ["", "", "", ""],
                          "worn": [["setup028", "top/setup028", "bottom/setup028", "shoes/setup028", "socks/setup028", 0], ["", "", "", "", "", 1]], "special": [True, False, "", False], "belly": [["torso", 2], ["torso", 0]]}, c["setup"]
    assert c["dress"] == {"long": [0, 0, -70], "posed": [4, 1.5, -30.2], "hips": ["orig", "orig", "half", "half"], "short": [0, 0, -64], "lifts": [3.4, 14.1], "jump": 3.1, "floor": [True] * 3}, c["dress"]  # (3.4: the skirt down over the feet, LONG_DIP; floor: they stay on it)
    assert c["belt"]["n"] > 2000 and not c["belt"]["bad"], c["belt"]
    (a, b), (_, calf) = c["behind"]
    assert b < calf and b - a < 60, c["behind"]
    # a long skirt's side goes out over a leg kicked past it, left as drawn while the legs are inside
    assert c["cover"]["rest"] and not c["cover"]["same"] and 4 < c["cover"]["more"] < 8, c["cover"]
    # 동작01's lifted leg goes under a skirt, the shoe over the leg, a long skirt's lifted less; over trousers as posed
    assert c["lift"] == {"014": [22.4, True, True], "005": [6, True, True], "002": [32.4, False, False]}, c["lift"]
    # 밑단 폭 자동: over v2 trousers only. Sat down the hem goes up to the waist (3px at most in a motion, an open jacket's no
    # further than its shirt inside covers); a raised thigh lifts its own side; leaning, the corners go out to the side
    a = c["auto"]
    assert a["none"] == [None, None] and all(1.03 < v < 1.15 for v in a["wider"]), a
    assert a["sit"][4] > 6 and max(map(abs, a["sit"][:4])) < 0.01 and a["moving"][4] == 3 and 0 < a["open"][4] < a["openRoom"] - 1, a
    assert a["raised"][3] > a["raised"][2] + 1 and a["lean"][0] < -0.3 and max(map(abs, a["raised"][:2] + a["lean"][:2])) <= 3, a
    # 치마와 입을 때: tucked in by default (the tie's end over the waist, the body and the belt together), or out over it
    k = c["skirt"]
    assert k["tucked"] == [[True, True]] * 2 and k["off"] < 1e-6 and k["tie"][0] < k["tie"][1] < k["tieOut"], k
    assert k["out"] == [[False, True]] * 2 and k["side"] > 1.02, k
    # a bottom's hips none picked: half, the top's hem fitted to that width; one with replaced pieces too
    h = c["hips"]
    assert h["none"] == ["half", "#half", True] and h["now"] == ["", True] and h["replaced"] == "half" and h["back"] == "half" and h["half"] < h["wide"], h
    # a drawn side line shows over the arms only as they hang down; a straight elbow's cut is painted under
    assert c["side"]["out"] == 1 and c["side"]["down"] > 4, c
    assert min(c["seam"]) >= 3, c
    assert min(c["teeth"]["top013"] + c["teeth"]["top034"]) > max(c["teeth"]["top001"]), c["teeth"]
    # a raglan's seam keeps its drawn slant (~36 from upright) whatever the arm does, turned on only by an arm raised high
    for name, slants in c["raglan"].items():
        for slant in slants[:1] if name == "동작03" else slants:
            assert 33 <= slant <= 39, (name, c["raglan"])
    assert 0 < c["raglan"]["동작03"][1] < 33, c["raglan"]
    assert c["outlined"] == [[2, False], [0, True]], c["outlined"]
    assert c["met"] == [[True, False, True]] * 4, c["met"]
    assert c["apart"] == [False, False, False, True], c["apart"]
    assert c["folds"][0] >= 1 and c["folds"][1] == 0, c
    assert c["stripes"] == [4, 4, 0] and c["bare"] == 2 and c["cuffs"] == [2, 0], c
    assert c["groups"] == ["상의", "색", "길이", "밑단 폭", "치마와 입을 때", "하의", "엉덩이 폭"], c
    assert c["noTop"] == {"note": "", "off": True}, c
    pose = got["pose"]
    assert pose["menu"] == ["자세", "모션", "얼굴", "관절 허용 범위", "관절 어긋남", "업데이트 필요"], pose  # (no 관절 각도, no 뼈대; 의상 조정 and 조각 수정: an outfit's own page)
    assert pose["groups"] == ["움직임", "공통 규칙", "점검·적용"], pose
    assert pose["inPose"] and pose["shown"] and pose["set"], pose
    v = got["view"]
    assert v["closed"] and v["open"] == {"shown": True, "inFrame": True, "beside": True, "inRigPane": 0,
                                         "labels": ["뼈대·관절 표시", "원본 자세 겹쳐 보기", "관절 오프셋 포함"]}, v
    assert v["bones"] == {"drawn": True, "on": True, "stillOpen": True} and v["escClosed"] and v["outsideClosed"] and v["offAgain"], v
    assert got["gaps"]["red"] > 0 and "빨간 숫자는 2px 넘게" in got["gaps"]["note"] and "오프셋" in got["gaps"]["note"], got["gaps"]


def test_the_face_is_the_face_labs_direction_card():
    """얼굴 is the face lab's 방향 card as it is: its sticks, ends, sliders and pink knob; the gaze pulls the head by
    시선 따라 머리도 (0.4 × 0.6 across), 고개 기울임 turns the head bone 6°, 재생 plays, 정면으로 ends it; a pose keeps the face."""
    page = (ROOT / "catalog" / "rig_test" / "index.html").as_uri()
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig_face.js"), page], capture_output=True, text=True, cwd=ROOT, timeout=180)
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    assert not got["errors"], got["errors"]
    r = got["r"]
    assert r["card"] == {"title": "방향 정면으로 재생", "joys": ["시선", "고개"], "ends": ["위", "아래", "왼", "오", "턱 듦", "숙임", "왼", "오"],
                         "sliders": ["시선 따라 머리도 0.4", "고개 기울임 0"], "knob": "rgb(255, 63, 204)"}, r
    assert r["parts"] == {"mouthC": True, "noNaN": True, "moved": ["eye", "nose", "mouth", "teeth", "front_hair"]}, r
    assert r["follow"]["gx"] > 0.5 and abs(r["follow"]["turn"] - 0.24 * r["follow"]["gx"]) < 0.01, r
    assert r["head"]["pitch"] > 0.5, r
    assert r["tilt"] == 6 and r["changed"], r
    assert r["play"]["on"] and r["play"]["gx"] != 0, r
    assert r["front"] == {"on": False, "gx": 0, "turn": 0, "head": 0}, r
    assert r["keptOnPose"] and r["poseFaceSliders"] == 0 and r["resetFace"] is None, r


def test_the_grids_cells_each_draw_with_their_own_clips():
    """모아보기 puts every outfit's every pose in one page: no clip, mask or filter name is shared by two drawings
    (rigSvg → ownIds), and a cell as shown is its own markup drawn alone (it was cut by the first cell's hem: top001's
    동작04 shirt short, 동작05's torso gone)."""
    page = (ROOT / "catalog" / "rig_test" / "index.html").as_uri()
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig_grid_ids.js"), page], capture_output=True, text=True, cwd=ROOT, timeout=240)
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    assert not got["errors"], got["errors"]
    assert got["shared"] == [], got["shared"]
    assert all(n <= 20 for n in got["cells"].values()), got["cells"]


def test_a_tops_fit_is_checked_saved_and_taken_back(server, tmp_path, monkeypatch):  # noqa: F811
    """PUT / GET /api/rig-test/top-fits: a top's own 길이 · 밑단 폭 written beside the others'; none takes it back
    to as drawn; another site's page cannot write them."""
    monkeypatch.setattr(studio_server, "TOP_FITS", tmp_path / "top_fits.json")
    json_ = {"Content-Type": "application/json"}
    assert _raw(server, "GET", "/api/rig-test/top-fits") == (200, {"saved": {}, "canSave": True})
    body = json.dumps({"item": "top/top009", "fit": {"length": "normal", "width": ""}}).encode()
    assert _raw(server, "PUT", "/api/rig-test/top-fits", body, {**json_, "Origin": "http://evil.example"})[0] == 403
    assert not (tmp_path / "top_fits.json").exists()
    assert _raw(server, "PUT", "/api/rig-test/top-fits", body, json_) == (200, {"saved": {"top/top009": {"length": "normal"}}})
    two = json.dumps({"item": "top/top015", "fit": {"width": "bottom"}}).encode()
    drawn = json.dumps({"item": "top/top020", "fit": {"width": "drawn", "skirt": "out"}}).encode()
    assert _raw(server, "PUT", "/api/rig-test/top-fits", drawn, json_)[1]["saved"]["top/top020"] == {"width": "drawn", "skirt": "out"}
    _raw(server, "PUT", "/api/rig-test/top-fits", json.dumps({"item": "top/top020", "fit": {}}).encode(), json_)
    assert set(_raw(server, "PUT", "/api/rig-test/top-fits", two, json_)[1]["saved"]) == {"top/top009", "top/top015"}
    for bad in ({"item": "bottom/bottom001", "fit": {"length": "tuck"}}, {"item": "top/top009", "fit": {"long": "tuck"}},
                {"item": "top/top009", "fit": {"length": True}}, {"item": "top/top009", "fit": {"length": ["tuck"]}}, {"item": "top/top009", "fit": {"skirt": "in"}}, {"item": "top/../x", "fit": {}}, {"nope": 1}):
        assert _raw(server, "PUT", "/api/rig-test/top-fits", json.dumps(bad).encode(), json_)[0] == 400, bad
    back = json.dumps({"item": "top/top009", "fit": {}}).encode()
    assert _raw(server, "PUT", "/api/rig-test/top-fits", back, json_) == (200, {"saved": {"top/top015": {"width": "bottom"}}})
    (tmp_path / "top_fits.json").write_text('{"top/top001": {"length": "long"}, "x": {"length": "tuck"}}')  # (not one: left out)
    assert _raw(server, "GET", "/api/rig-test/top-fits") == (200, {"saved": {}, "canSave": True})


def test_an_off_shoulder_band_lies_with_the_torso_while_the_arms_hang():
    """top017's band and the line under it run on from sleeve to sleeve in 뒷짐, 대기 and 팔짱, as drawn: both arms' parts laid alike,
    with the torso. An arm raised (베이직) carries its own."""
    out = subprocess.run(["node", "pose_rig_lab/outline_poses.js", str(ROOT / "catalog/rig_test/index.html"), "top/top017"],
                         cwd=ROOT / "tools", capture_output=True, text=True, timeout=120)
    poses = json.loads(out.stdout)["poses"]

    def laid(pose, sd):  # the band's drawing -> the page
        part = poses[pose]["drawn"].split(f'data-v2="upper{sd}">', 1)[1]
        nums = lambda t: np.array([float(v) for v in t.split()]).reshape(3, 2).T  # noqa: E731
        bone = nums(re.search(r'<g transform="matrix\(([^)]*)\)"', part)[1])
        band = nums(re.search(r'<path transform="matrix\(([^)]*)\)"[^>]*data-band', part)[1])
        return bone @ np.vstack([band, [0, 0, 1]]) @ [100, 160, 1]

    for pose in ("뒷짐", "대기", "팔짱"):
        assert np.abs(laid(pose, "L") - laid(pose, "R")).max() < 0.01, pose
    assert np.abs(laid("베이직", "L") - laid("베이직", "R")).max() > 5


def test_no_sleeve_lies_in_a_tops_neck():
    """The hole of a top's neck (build.py necks_v2): there for a round neck, a V and an open collar, reaching the cloth's
    lowest point in the middle; none for a neck closed up, and skin painted only in one wider than the lab's neck."""
    sys.path.insert(0, str(ROOT / "tools" / "pose_rig_lab"))
    import build
    necks = build.necks_v2()
    assert {"top/top001", "top/top022", "top/top027", "top/setup002", "top/setup052"} <= set(necks)
    assert not {"top/top006", "top/top012", "top/top033", "top/setup038"} & set(necks)
    low = lambda d: max(float(y) for y in re.findall(r"[ ,](-?[\d.]+)(?=[A-Z]|$| )", d) if float(y) < 170)  # noqa: E731
    assert low(necks["top/top027"][0]) > 150 and necks["top/top015"][1] and not necks["top/top001"][1]


def test_the_animal_suits_are_one_body():
    """setup036-041 differ in color, marks and cuffs only (036 and 037 were drawn with a narrower belly)."""
    drawn = [(ROOT / f"tools/pose_rig_lab/setups_v2/setup{n:03d}.svg").read_text() for n in range(36, 42)]
    for group, k in (("top", 0), ("top", 1), ("bottom", 0), ("belly", 0)):  # the arms and shoulders, the body, the legs, the belly
        found = {re.findall(r' d="([^"]+)"', re.search(rf'<g id="{group}">(.*?)</g>', svg, re.S)[1])[k] for svg in drawn}
        assert len(found) == 1, (group, k)


def test_items_of_one_type_are_made_alike():
    """item_types.json: an item is of one type, and a type's bottoms are all skirts or all trousers (the middle pleat of
    bottom004 and the check line of bottom028 were read as the line between two legs)."""
    types = json.loads((ROOT / "tools/pose_rig_lab/item_types.json").read_text())
    for slot, ts in types.items():
        items = [i for t in ts for i in t["items"]]
        assert len(items) == len(set(items)) and all(re.fullmatch(rf"{slot}\d{{3}}", i) for i in items), slot
    page = (ROOT / "catalog/rig_test/index.html").read_text()
    made = {p["id"]: bool(p.get("skirt")) for p in json.loads(re.search(r"^const PARTS_V2 = (.*);", page, re.M)[1])}
    for t in types["bottom"]:
        assert {made[f"bottom/{i}"] for i in t["items"]} == {bool(t.get("skirt"))}, t["name"]
