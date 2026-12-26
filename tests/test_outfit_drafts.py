"""시안 (pipeline/outfit_drafts.py, tools/pose_rig_lab/draft.py, catalog/studio/drafts.js): a designer's SVG uploaded."""
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "tools"), str(ROOT / "tools" / "pose_rig_lab"), str(ROOT / "tests")]
import outfit_drafts as od  # noqa: E402
from test_viewer import run_server, store  # noqa: E402, F401

ASSETS = ROOT / "tests" / "fixtures" / "catalog" / "assets"
DRAWN = next((ASSETS / "top").glob("top001.*.svg")).read_text()


def svg(inside, box='viewBox="0 0 200 280"', head=""):
    return f'{head}<svg width="200" height="280" {box} fill="none" xmlns="http://www.w3.org/2000/svg">{inside}</svg>'


PATH = '<path d="M80 150L120 150L120 190Z" fill="#112233"/>'


@pytest.fixture
def drafts(tmp_path, monkeypatch):
    monkeypatch.setenv("AVATAR_OUTFIT_DRAFTS_DIR", str(tmp_path / "drafts"))
    monkeypatch.setattr(od, "_going", set())
    return tmp_path / "drafts"


def test_every_top_and_bottom_of_the_catalog_is_taken_as_it_is():
    for f in [*(ASSETS / "top").glob("*.svg"), *(ASSETS / "bottom").glob("*.svg")]:
        if f.stem.startswith("bottom012."):  # (over 2,000 points: refused, as the pipeline leaves it still)
            continue
        assert od.clean_svg(f.read_text()) == f.read_text(), f.name
    # (a frame's own clip, as Figma exports it: it cuts nothing)
    od.clean_svg(svg(f'<g clip-path="url(#clip0_1_2)">{PATH}</g><defs><clipPath id="clip0_1_2">'
                     '<rect width="200" height="280" fill="white"/></clipPath></defs>'))


@pytest.mark.parametrize("text,why", [
    ("", "비어"), ("<svg", "읽을 수 없"), ("<html/>", "SVG 파일이 아닙"),
    (svg(PATH, 'viewBox="0 0 24 24"'), "200 × 280"), (svg(""), "모양이 없"),
    (svg(PATH, head='<!DOCTYPE svg [<!ENTITY a "b">]>'), "선언"),
    (svg(PATH + "<script>alert(1)</script>"), "<script>"), (svg(PATH.replace("/>", ' onload="alert(1)"/>')), "onload"),
    (svg(PATH + '<image href="https://example.com/a.png"/>'), "이미지"), (svg(PATH + "<foreignObject/>"), "<foreignObject>"),
    (svg(PATH.replace("#112233", "url(#g)")), "그라데이션"), (svg(PATH.replace("#112233", '#1&quot;&gt;')), "fill 속성"),
    (svg(PATH.replace("/>", ' style="fill:url(https://example.com)"/>')), "style 속성"),
    (svg('<rect width="200" height="280" fill="#fff"/>' + PATH), "배경 사각형"),
    (svg(f'<g clip-path="url(#c)">{PATH}</g><defs><clipPath id="c"><rect width="20" height="20"/></clipPath></defs>'), "클리핑"),
    (svg(PATH.replace("M80 150", "M80 150" + "L1 2" * 7000)), "꼭짓점"), (svg(PATH) + " " * od.MAX_SVG, "1 MB")])
def test_what_is_not_plain_shapes_is_refused_saying_why(text, why):
    with pytest.raises(ValueError, match=re.escape(why)):
        od.clean_svg(text)


def test_a_draft_its_versions_and_the_trash(drafts):
    key, v = od.add({"slot": "top", "name": "  초록  셔츠 ", "svg": DRAWN})
    assert (key, v) == ("top901", 1) and od.read(key)["state"] == "making" and od.read(key)["name"] == "초록 셔츠"
    assert (drafts / key / "v1" / "drawing.svg").read_bytes() == DRAWN.encode()  # (as uploaded)
    with pytest.raises(ValueError, match="점검이 끝난"):
        od.trash({"key": key})
    od._going.clear()
    assert od.read(key)["state"] == "stopped" and od.add({"key": key, "svg": DRAWN}) == (key, 2)
    od._going.clear()
    assert od.read(key)["versions"] == [1, 2] and od.read(key, 1)["v"] == 1 and od.again({"key": key, "v": 1}) == (key, 1)
    od._going.clear()
    assert od.trash({"key": key}) == [] and [p.name[:7] for p in (drafts / ".trash").iterdir()] == ["top901-"]
    assert od.add({"slot": "top", "name": "a", "svg": DRAWN})[0] == "top902"  # (a number is never used again)
    for bad in ("../top901", "top901/..", "bottom901", None, 3):
        with pytest.raises(ValueError):
            od.read(bad)
    for body in ({"slot": "hair", "name": "a", "svg": DRAWN}, {"slot": "top", "name": " ", "svg": DRAWN}, [], None):
        with pytest.raises(ValueError):
            od.add(body)


def test_a_making_that_fails_says_why_and_can_be_done_again(drafts):
    key, v = od.add({"slot": "bottom", "name": "바지", "svg": DRAWN})

    class Proc:
        def __init__(self, cmd, **_):
            assert cmd[2:4] == ["bottom/bottom901", str(drafts / key / "v1" / "drawing.svg")], cmd
            self.stdout, self.stderr, self.returncode = io.StringIO(""), io.StringIO("Traceback\nValueError: no legs\n"), 1

        def wait(self):
            return self.returncode
    with pytest.raises(RuntimeError):
        od.make(key, v, lambda *a: None, popen=Proc)
    got = od.read(key)
    assert got["state"] == "failed" and "하의로 입히지 못했습니다" in got["error"] and "no legs" not in got["error"], got
    od.again({"key": key, "v": 1})
    assert od.read(key)["state"] == "making"


def test_the_places_shown_are_the_ones_big_enough_to_see():
    at = [100, 180]
    got = od.places([{"kind": "꺾임", "off": 0.7, "at": at, "pose": "동작01"}, {"kind": "꺾임", "off": 1.2, "at": at, "pose": "동작02"},
                     {"kind": "끊김", "area": 3, "at": [1, 2], "pose": "동작02"},
                     {"kind": "허리 틈", "at": at, "pose": "동작02", "bottom": "bottom/bottom001"},
                     {"kind": "옆선 턱", "at": at, "pose": "베이직", "bottom": "bottom/bottom001"},
                     {"kind": "옆선 턱", "at": at, "pose": "대기", "bottom": "bottom/bottom001"}])
    assert [(p["pose"], p["with"], len(p["at"]), p.get("also")) for p in got] == [
        ("동작02", "", 2, None), ("동작02", "bottom/bottom001", 1, None), ("베이직", "bottom/bottom001", 1, ["대기"])], got


def test_what_is_said_of_a_picture_is_kept_and_the_memos_go_to_the_developer(drafts):
    key = ready(drafts)
    at = {"key": key, "v": 1, "pose": "동작02", "with": "bottom/bottom001"}
    assert od.saved()[0]["count"] == 1
    od.note({**at, "ok": True})
    od.note({**at, "memo": " 허리가 벌어져요\n# 두 줄 "})
    got = od.saved()[0]
    assert (got["count"], got["memos"]) == (0, 1) and od.read(key)["notes"][0]["ok"], got
    name, data = od.memo_file(key)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        text = z.read("메모.md").decode()
        assert name == "memo_top901.zip" and z.read("v1.svg") == DRAWN.encode()
    assert "상의와 하의 사이로 배경이 보입니다 (위치 (100, 180))" in text and "  > 허리가 벌어져요\n  > # 두 줄\n" in text, text
    assert od.note({**at, "ok": False, "memo": ""}) == {"notes": []}
    with pytest.raises(ValueError, match="없습니다"):
        od.memo_file(key)
    for bad in ({"v": 2}, {"pose": "<b>"}, {"pose": 3}, {"with": "../x"}, {"with": None}, {"key": "../.."}, {"memo": "가" * 1001}, {"memo": 3}, {"ok": "yes"}):
        with pytest.raises(ValueError):
            od.note({**at, "memo": "a", **bad})


def ready(drafts):
    """A draft made and checked, its pieces the page's own top001's."""
    page = (ROOT / "catalog" / "rig_test" / "index.html").read_text()
    items = json.loads(re.search(r"^const PARTS_V2 = (.*);", page, re.M)[1])
    key, v = od.add({"slot": "top", "name": "<b>셔츠</b>", "svg": DRAWN})
    od._going.clear()
    at = drafts / key / "v1"
    (at / "items.json").write_text(json.dumps([{**next(i for i in items if i["id"] == "top/top001"), "id": f"top/{key}"}]))
    (at / "found.json").write_text(json.dumps([{"kind": "허리 틈", "at": [100, 180], "pose": "동작02", "bottom": "bottom/bottom001"}]))
    return key


def test_a_draft_is_looked_at_in_every_pose(store, tmp_path, drafts):  # noqa: F811
    """The list's 「SVG 올리기」 and draft cells, the poses with the one to look at first, a picture large, the moves, an upload
    refused said on the page (tests/viewer_drafts.js)."""
    ready(drafts)
    (tmp_path / "bad.svg").write_text(svg(PATH + "<script>1</script>"))
    for server in run_server(store, {"AVATAR_OUTFIT_DRAFTS_DIR": str(drafts)}):
        done = subprocess.run(["node", str(ROOT / "tests" / "viewer_drafts.js"), server, str(tmp_path / "bad.svg")],
                              capture_output=True, text=True, cwd=ROOT)
        assert done.returncode == 0, done.stderr[-3000:]
    out = json.loads(done.stdout)
    assert out["errors"] == [], out
    assert out["cells"] == [["+SVG 올리기"], ["<b>셔츠</b>시안볼 곳 1"]], out["cells"]
    assert out["title"] == "<b>셔츠</b>" and out["tab"] == "edit" and out["versions"] is True, out
    assert out["heads"] == ["볼 곳 1동그라미 친 곳을 확인해 주세요", "괜찮음 10"] and out["circles"] == 1 and out["drawn"] == 11, out
    assert "상의와 하의 사이로 배경이 보입니다" in out["look"] and "하의 bottom001" in out["look"], out["look"]
    assert out["large"] == {"open": True, "name": "동작02 · 하의 bottom001", "next": "베이직", "closed": True}, out["large"]
    assert out["memo"] == {"arrow": "동작02 · 하의 bottom001", "caption": True, "link": "메모 1개 내보내기", "zip": "PK", "kept": "<i>허리</i>가 벌어져요"}, out["memo"]
    assert out["fine"] == {"heads": ["괜찮음 11"], "circles": 0, "cell": True}, out["fine"]
    assert out["moves"] == {"worn": "top/top901", "name": "<b>셔츠</b>", "playing": "st_idle", "rules": False}, out["moves"]
    assert "<script>" in out["refused"] and out["kept"] == 1, out
