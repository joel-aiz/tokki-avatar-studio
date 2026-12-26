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
TROUSERS = next((ASSETS / "bottom").glob("bottom003.*.svg")).read_text()


def svg(inside, box='viewBox="0 0 200 280"', head=""):
    return f'{head}<svg width="200" height="280" {box} fill="none" xmlns="http://www.w3.org/2000/svg">{inside}</svg>'


NEW = DRAWN.replace("</svg>", '<path d="M90 160H91V161Z" fill="#123456"/></svg>')  # (a drawing the catalog has not)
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
        od._fits(f.parent.name, f.read_text())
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


@pytest.mark.parametrize("slot,text,why", [
    ("top", svg(PATH.replace("/>", ' stroke="black"/>')), "Outline stroke"),
    ("top", svg(f'<g stroke="black" stroke-width="2">{PATH}</g>'), "Outline stroke"),  # (the line its group's)
    ("top", TROUSERS, "하의 목록"), ("bottom", DRAWN, "상의 목록"),
    ("top", svg(f'<g transform="translate(12 0)">{PATH}</g>'), "어긋나"), ("top", svg(f'<g transform="translate(0 -30)">{PATH}</g>'), "어긋나"),
    ("bottom", svg(f'<g transform="translate(0 50)">{PATH}</g>'), "어긋나"),
    ("top", svg('<path d="M10 L" fill="#112233"/>'), "읽을 수 없"), ("top", svg('<path d="M80 150H120V190Z"/>'), "보이는 모양")])
def test_a_top_or_a_bottom_that_cannot_be_worn_is_refused_as_it_comes(slot, text, why, drafts):
    with pytest.raises(ValueError, match=re.escape(why)):
        od.add({"slot": slot, "name": "a", "svg": text})
    assert not drafts.exists()
    od._fits("top", svg(PATH + '<path d="M90 150H110" stroke="black"/><path d="M90 160H110V165Z" fill="#fff" stroke="red" stroke-opacity="0"/>'))


def test_a_drafts_neck_is_told_as_the_pages_own_are():
    """A V neck kept open: the sleeve of a lifted arm came over it in a 시안 alone, once in the catalog it did not."""
    import draft
    page = (ROOT / "catalog" / "rig_test" / "index.html").read_text()
    find = lambda name, text: json.loads(re.search(rf"^const {name} = (.*?);(?:  //.*)?$", text, re.M)[1])  # noqa: E731
    top = next(i for i in find("PARTS_V2", page) if i["id"] == "top/top022")
    got = find("DRAFT", draft.page_with({"id": "top/top901", "items": [{**top, "id": "top/top901"}]}))
    assert got["necks"]["top/top901"] == find("NECKS_V2", page)["top/top022"]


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
    key, v = od.add({"slot": "bottom", "name": "바지", "svg": TROUSERS})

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


def test_an_upload_is_made_and_checked_for_real_and_again_with_a_piece_changed(drafts):
    """tools/pose_rig_lab/draft.py itself (some 15 s a time): a bottom of the catalog as a draft, then a calf's piece taken out."""
    key, v = od.add({"slot": "bottom", "name": "바지", "svg": next((ASSETS / "bottom").glob("bottom003.*.svg")).read_text()})
    od.make(key, v, lambda *a: None)
    first = od.read(key)
    assert first["state"] == "ready" and {i["id"] for i in first["items"]} >= {f"bottom/{key}", f"bottom/{key}#half"}, first["error"]
    calf = next(i for i, p in enumerate(next(x for x in first["items"] if x["id"].endswith("#half"))["pieces"]) if p["bone"] == "calfL")
    od.set_parts(key, v, f"bottom/{key}#half", {str(calf): {"from": "00000000", "paths": []}})
    od.make(*od.again({"key": key, "v": v}), lambda *a: None)
    then = od.read(key)
    assert then["state"] == "ready" and then["items"] == first["items"]
    assert len(then["places"]) > len(first["places"]), then["places"]  # (the leg's gap is seen: the change is what was checked)


def test_the_pieces_changed_are_the_drafts_own_and_checked_again(drafts):
    import studio_server
    key = ready(drafts)
    at, piece = {"key": key, "v": 1, "item": f"top/{key}"}, {"from": "0123abcd", "paths": [{"d": "M0 0L1 1Z", "fill": "#112233"}]}
    od.note({"key": key, "v": 1, "pose": "동작02", "with": "bottom/bottom001", "ok": True})
    od.note({"key": key, "v": 1, "pose": "동작02", "with": "bottom/bottom001", "memo": "허리"})
    before = studio_server.PART_OVERRIDES.read_bytes()
    assert studio_server.save_draft_parts({**at, "pieces": {"0": piece}}) == {f"top/{key}": {"0": piece}}
    assert studio_server.PART_OVERRIDES.read_bytes() == before  # (never the catalog's outfits')
    assert od.again({"key": key, "v": 1}) == (key, 1) and od.read(key)["state"] == "making" and od.read(key)["items"]
    with pytest.raises(ValueError, match="점검이 끝난"):
        studio_server.save_draft_parts({**at, "pieces": {}})
    # the check done: the same finding stays fine, another in its place is to be looked at
    od._going.clear()
    found = drafts / key / "v1" / "found.json"
    one = {"kind": "허리 틈", "at": [100, 180], "pose": "동작02", "bottom": "bottom/bottom001"}
    found.write_text(json.dumps([one]))
    assert od.saved()[0]["count"] == 0
    found.write_text(json.dumps([one, {**one, "kind": "살 조각"}]))
    assert od.saved()[0]["count"] == 1
    with zipfile.ZipFile(io.BytesIO(od.memo_file(key)[1])) as z:
        assert json.loads(z.read("v1_parts.json")) == {f"top/{key}": {"0": piece}} and "v1_parts.json" in z.read("메모.md").decode()
    for bad in ({"item": "top/top001"}, {"item": "base/body"}, {"item": f"top/{key}#x"}, {"v": 2}, {"key": "../x"}, {"pieces": {"a": piece}},
                {"pieces": {"0": {**piece, "paths": [{"d": '"><script>'}]}}}, {"pieces": None}):
        with pytest.raises(ValueError):
            studio_server.save_draft_parts({**at, "pieces": {"0": piece}, **bad})
    assert studio_server.save_draft_parts({**at, "pieces": {}}) == {}


def catalog_with(tmp_path, monkeypatch, item, text):
    """The tests' catalog with one more top, drawn by the text."""
    folder = tmp_path / "catalog"
    folder.mkdir()
    for f in ASSETS.parent.iterdir():
        if f.name != "catalog.json":
            (folder / f.name).symlink_to(f)
    raw = json.loads((ASSETS.parent / "catalog.json").read_text())
    tops = raw["slots"]["top"]["items"]
    one = json.loads(json.dumps(next(i for i in tops if i["id"] == "top001")))
    one["id"], one["layers"][0]["assets"]["svg"] = item, "../new.svg"
    (tmp_path / "new.svg").write_text(text)
    tops.append(one)
    (folder / "catalog.json").write_text(json.dumps(raw))
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(folder))


def test_a_draft_confirmed_waits_for_the_catalog_and_becomes_its_item(drafts, tmp_path, monkeypatch):
    import studio_server
    key = ready(drafts, NEW)
    drawn, at = od.read(key)["svg"], {"key": key, "v": 1}
    own = json.loads((drafts / key / "v1" / "items.json").read_text())[0]["pieces"][0]["d"]
    for name in ("PART_OVERRIDES", "PART_HISTORY", "V2_ADDED", "V2_MADE"):
        monkeypatch.setattr(studio_server, name, tmp_path / f"{name}.json")
    built = []
    monkeypatch.setattr(studio_server, "build_rig_test", lambda: built.append(1))
    studio_server.V2_MADE.write_text('[{"id": "top/top001", "pieces": []}]')
    change = {"0": {"from": studio_server.piece_hash(own), "paths": []}}
    od.set_parts(key, 1, f"top/{key}", change)
    # not while a place is left to look at; then nothing of it changes but its memos
    with pytest.raises(ValueError, match="볼 곳 1개"):
        od.confirm({**at, "on": True})
    od.note({**at, "pose": "동작02", "with": "bottom/bottom001", "ok": True})
    assert od.confirm({**at, "on": True}) == {"confirmed": 1}
    for what in (lambda: od.add({"key": key, "svg": DRAWN}), lambda: od.again(at), lambda: od.set_parts(key, 1, f"top/{key}", {}),
                 lambda: od.trash(at), lambda: od.note({**at, "pose": "동작02", "with": "bottom/bottom001", "ok": False})):
        with pytest.raises(ValueError, match="확정한 시안"):
            what()
    od.note({**at, "pose": "대기", "with": "", "memo": "a"})
    assert od.confirm({**at, "on": False}) == {"confirmed": None} and od.confirm({**at, "on": True})
    # no such drawing in the catalog; then the catalog has it, its line ends another's
    with pytest.raises(ValueError, match="같은 SVG가 없습니다"):
        studio_server.adopt_draft(at)
    catalog_with(tmp_path, monkeypatch, "top038", "\ufeff" + drawn.replace("\n", "\r\n") + "\n")
    assert od.saved()[0]["match"] == ["top038"]
    studio_server.PART_OVERRIDES.write_text(json.dumps({"top/top038": {"1": change["0"]}}))
    with pytest.raises(ValueError, match="이미 저장한 조각 수정"):
        studio_server.adopt_draft(at)
    assert not studio_server.V2_ADDED.exists() and len(json.loads(studio_server.V2_MADE.read_text())) == 1 and not built
    studio_server.PART_OVERRIDES.unlink()
    assert studio_server.adopt_draft(at) == {"item": "top/top038"} and built == [1]
    made = json.loads(studio_server.V2_MADE.read_text())
    assert [i["id"] for i in made] == ["top/top001", "top/top038"] and key not in studio_server.V2_MADE.read_text()
    assert json.loads(studio_server.V2_ADDED.read_text()) == ["top/top038"]
    assert json.loads(studio_server.PART_OVERRIDES.read_text()) == {"top/top038": change}
    assert od.read(key)["adopted"] == "top/top038"
    with pytest.raises(ValueError, match="이미"):
        studio_server.adopt_draft(at)
    with pytest.raises(ValueError, match="이미"):
        od.confirm({**at, "on": False})
    assert od.trash(at) == []


# 의상 조정 on an outfit's own page: whether its menu is there, whose values it has, the pickers shut (what is looked at stays on)
OWN = {"top001": {"shown": True, "of": ["top"], "fixed": ["outfitSetup", "outfitV2"]},
       "shoes001": {"shown": False, "of": [], "fixed": ["outfitSetup", "outfitShoes"]},
       "socks001": {"shown": False, "of": [], "fixed": ["outfitSetup", "outfitSocks"]},
       "setup011": {"shown": True, "of": ["top", "bottom"], "fixed": ["outfitSetup", "outfitV2", "outfitV2Bottom"]},
       "spitem001": {"shown": False, "of": [], "fixed": ["outfitSetup"]}}


def test_a_catalogs_outfit_is_looked_at_and_given_memos_too(store, drafts):  # noqa: F811
    """The outfit picked in the list opens in every pose, a one-piece whole; its memo is kept apart from the 시안 and goes
    out as a zip; an outfit with no parts v2 is refused (tests/viewer_item_poses.js)."""
    for server in run_server(store, {"AVATAR_OUTFIT_DRAFTS_DIR": str(drafts)}):
        done = subprocess.run(["node", str(ROOT / "tests" / "viewer_item_poses.js"), server], capture_output=True, text=True, cwd=ROOT)
        assert done.returncode == 0, done.stderr[-3000:]
    out = json.loads(done.stdout)
    assert out["errors"] == [], out
    assert out["quick"] is True
    assert out["kinds"] == {"after": "의상", "under": ["상의", "하의", "양말", "신발"], "count": True, "beside": True, "across": 7}, out["kinds"]
    assert out["opened"] == {"tabs": ["edit", "saved"], "menu": "items", "note": True}, out["opened"]
    for key, name, fix in (("top001", "상의", {"item": "top/top001", "top": "top/top001", "shoes": ""}),
                           ("shoes001", "신발", {"shoes": "shoes/shoes001", "socks": "", "whole": "", "pieces": False}),
                           ("socks001", "양말", {"shoes": "none", "socks": "socks/socks001", "whole": "", "pieces": False}),
                           ("setup011", "셋업", {"item": "top/setup011", "top": "top/setup011", "shoes": "shoes/setup011"}),
                           ("spitem001", "스페셜", {"shoes": "", "socks": "", "whole": "spitem001", "pieces": False})):
        alone = name in ("셋업", "스페셜")
        assert out[key] == {"before": {"opens": False, "memo": None}, "after": {"opens": True, "memo": "메모 1"}, "upload": not alone,
                            "head": {"heads": ["포즈 11"], "picker": not alone, "drawn": 11},
                            "bar": {"title": key, "about": f"카탈로그의 {name}", "shown": []},
                            "large": [True, name in ("신발", "양말", "스페셜"), True], "fix": fix, "own": OWN[key]}, out[key]
    assert out["fitted"] is True
    assert od.item_memos() == {"setup/setup011": 1, "shoes/shoes001": 1, "socks/socks001": 1, "spitem/spitem001": 1, "top/top001": 1} and od.saved() == []
    name, data = od.memo_file("top001")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert name == "memo_top001.zip" and z.namelist() == ["메모.md"] and "  > 소매를 <b>봐 주세요" in z.read("메모.md").decode()
    pose = od.read("top001")["notes"][0]["pose"]
    assert od.note({"key": "top001", "pose": pose, "with": "", "memo": ""}) == {"notes": []} and "top/top001" not in od.item_memos()
    for body, why in (({"key": "top001", "pose": "대기", "with": "", "ok": True}, "저장할 내용"),
                      ({"key": "top899", "pose": "대기", "with": "", "memo": "a"}, "v2로 바꾸지 않은"),
                      ({"key": "../top001", "pose": "대기", "with": "", "memo": "a"}, "그 시안이 없습니다")):
        with pytest.raises(ValueError, match=why):
            od.note(body)


LAB = ROOT / "tools" / "pose_rig_lab"


FLAT = svg('<path d="M79 231H98V238H79Z" fill="#123456"/><path d="M102 231H121V238H102Z" fill="#123456"/>')


def plain(slot, name):
    """A pair of the page's as a designer uploads it: without the heights noted on its groups."""
    return re.sub(r' data-[a-z]+="[^"]*"', "", (LAB / f"{slot}_v2" / f"{name}.svg").read_text())


def knee(more=""):
    foot = ('<rect x="82.5" y="205" width="12.6" height="4.3" fill="#B06CE1"/><rect x="82.5" y="209.3" width="12.6" height="1.5" fill="white"/>'
            '<path d="M82.5 210.8V227C79 232 79 237.8 84 237.8H93C98 237.8 98 232 95.1 227V210.8Z" fill="#B06CE1"/>' + more)
    return svg(f'{foot}<g transform="matrix(-1 0 0 1 199.892 0)">{foot}</g>')


def test_shoes_and_socks_from_the_front_are_taken_as_they_are_drawn():
    """Every pair the page has, its notes taken off, comes out the same picture with the same height of its top; what is
    not two feet apart in their place is refused as it is uploaded; a long sock's bands are read by their heights."""
    sys.path.insert(0, str(LAB))
    import foot_drafts
    import numpy as np
    from outline_check import resvg_py
    from PIL import Image

    def drawn(text):
        png = resvg_py.svg_to_bytes(svg_string=text.replace('width="200" height="280"', 'width="800" height="1120"', 1))
        return np.asarray(Image.open(io.BytesIO(bytes(png))).convert("RGBA")).astype(int)
    for slot, note in (("shoes", "data-boot"), ("socks", "data-top")):
        for f in sorted((LAB / f"{slot}_v2").glob("*.svg")):
            was, now = f.read_text(), foot_drafts.feet(slot, od.clean_svg(plain(slot, f.stem)))
            tops = [float(re.search(rf'{note}="([\d.]+)"', t)[1]) for t in (was, now)]
            assert abs(tops[0] - tops[1]) < 0.5 and (np.abs(drawn(was) - drawn(now)).max(axis=2) > 40).sum() <= 2, (f.stem, tops)
    assert re.findall(r'data-[a-z]+="[^"]*"', foot_drafts.feet("socks", knee())) == ['data-top="226"', 'data-up="205 #B06CE1 209.3 #FFFFFF 210.8 #B06CE1"'] * 2
    left = '<path d="M80 226H97V238H80Z" fill="#123456"/>'
    for slot, text, why in (("shoes", svg(left), "모두 있어야"), ("shoes", svg(left + '<path d="M97 230H120V238H97Z" fill="#123456"/>'), "붙어 있습니다"),
                            ("shoes", svg(left + '<path d="M130 226H147V238H130Z" fill="#123456"/>'), "오른발의 자리"),
                            ("socks", knee('<circle cx="88" cy="216" r="3" fill="white"/>'), "단색이나 가로줄")):
        with pytest.raises(ValueError, match=why):
            od.add({"slot": slot, "name": "a", "svg": text})


@pytest.mark.parametrize("slot, name", [("shoes", "shoes001"), ("socks", "socks012")])
def test_a_pair_uploaded_is_worn_checked_and_becomes_the_catalogs(slot, name, drafts, tmp_path, monkeypatch):
    """Made and checked for real: nothing to look at in one that fits, a gap at the ankle in one too flat to reach it; then 반영 puts
    its drawing in the page's folder, never over another."""
    import studio_server
    made = [od.add({"slot": slot, "name": "a", "svg": text}) for text in (plain(slot, name), FLAT)]
    for key, v in made:
        od.make(key, v, lambda *a: None)
    good, flat = (od.read(key) for key, _ in made)
    assert (good["state"], good["places"]) == ("ready", []) and [i["id"] for i in good["items"]] == [f"{slot}/{slot}901"]
    assert any("신발과 다리 사이로 배경이 보입니다" in p["says"] for p in flat["places"]), flat["places"]
    with pytest.raises(ValueError, match="조각이 아닙니다"):
        od.set_parts(good["key"], 1, good["id"], {})
    monkeypatch.setattr(studio_server, "V2_FEET", tmp_path)
    monkeypatch.setattr(studio_server, "build_rig_test", lambda: None)
    monkeypatch.setattr(od, "in_catalog", lambda s, text: [f"{slot}099"])
    (tmp_path / f"{slot}_v2").mkdir()
    to, at = tmp_path / f"{slot}_v2" / f"{slot}099.svg", {"key": good["key"], "v": 1}
    od.confirm({**at, "on": True})
    to.write_text("another")
    with pytest.raises(ValueError, match="이미 v2 그림이"):
        studio_server.adopt_draft(at)
    to.unlink()
    assert studio_server.adopt_draft(at) == {"item": f"{slot}/{slot}099"} and to.read_text() == good["items"][0]["svg"]


def test_a_piece_is_named_as_the_page_names_it():
    import studio_server
    page = (ROOT / "tools" / "pose_rig_lab" / "page.html").read_text()
    js = re.search(r"^const pieceHash = .*?\n.*?; \};", page, re.M | re.S)[0]
    d = "M0 0L10.5 -3C1 2 3 4 5 6Z"
    out = subprocess.run(["node", "-e", f"{js} console.log(pieceHash({json.dumps(d)}))"], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == studio_server.piece_hash(d)


def ready(drafts, drawn=DRAWN):
    """A draft made and checked, its pieces the page's own top001's."""
    page = (ROOT / "catalog" / "rig_test" / "index.html").read_text()
    items = json.loads(re.search(r"^const PARTS_V2 = (.*);", page, re.M)[1])
    key, v = od.add({"slot": "top", "name": "<b>셔츠</b>", "svg": drawn})
    od._going.clear()
    at = drafts / key / "v1"
    (at / "items.json").write_text(json.dumps([{**next(i for i in items if i["id"] == "top/top001"), "id": f"top/{key}"}]))
    (at / "found.json").write_text(json.dumps([{"kind": "허리 틈", "at": [100, 180], "pose": "동작02", "bottom": "bottom/bottom001"}]))
    return key


def test_a_draft_is_looked_at_in_every_pose(store, tmp_path, drafts):  # noqa: F811
    """The list's 「SVG 올리기」 and draft cells, the poses with the one to look at first, a picture large, the moves, an upload
    refused said on the page (tests/viewer_drafts.js)."""
    ready(drafts, NEW)
    (tmp_path / "bad.svg").write_text(svg(PATH + "<script>1</script>"))
    for server in run_server(store, {"AVATAR_OUTFIT_DRAFTS_DIR": str(drafts), "MOTION_AI": "fake"}):
        done = subprocess.run(["node", str(ROOT / "tests" / "viewer_drafts.js"), server, str(tmp_path / "bad.svg")],
                              capture_output=True, text=True, cwd=ROOT)
        assert done.returncode == 0, done.stderr[-3000:]
    out = json.loads(done.stdout)
    assert out["errors"] == [], out
    assert out["cells"] == [["+SVG 올리기"], ["<b>셔츠</b>시안볼 곳 1"]], out["cells"]
    assert out["title"] == "<b>셔츠</b>" and out["tab"] == "edit" and out["versions"] is True, out
    assert out["heads"] == ["볼 곳 1동그라미 친 곳을 확인해 주세요", "괜찮음 10"] and out["circles"] == 1 and out["drawn"] == 11, out
    assert "상의와 하의 사이로 배경이 보입니다" in out["look"] and "하의 bottom001" in out["look"], out["look"]
    assert out["large"] == {"open": True, "name": "동작02 · 하의 bottom001", "next": "베이직", "closed": True, "whole": ["0 0 200 280", ["전체*", "확대"]],
                            "near": ["80 152 40 56", ["전체", "확대*"]], "then": ["0 0 200 280", []]}, out["large"]
    assert out["memo"] == {"arrow": "동작02 · 하의 bottom001", "caption": True, "link": "메모 1개 내보내기", "zip": "PK", "kept": "<i>허리</i>가 벌어져요"}, out["memo"]
    assert out["fine"] == {"heads": ["괜찮음 11"], "circles": 0, "cell": True}, out["fine"]
    # AI에게 맡기기: in that pose with that bottom, the piece by the place picked, the answer applied but not saved
    assert out["mended"] == {"pane": True, "pose": "동작02", "bottom": "bottom/bottom001", "bone": "torso", "slots": 0,
                             "fix": "scale", "edited": ["top/top901"], "fixed": 0}, out["mended"]
    assert out["confirm"] == {"before": True, "after": False, "says": True, "upload": True, "svg": NEW, "name": "<b>셔츠</b>.svg",
                              "ok": True, "cell": "<b>셔츠</b>시안반영 대기메모 1", "again": True}, out["confirm"]
    assert out["moves"] == {"worn": "top/top901", "name": "<b>셔츠</b>", "playing": "st_idle", "rules": False, "own": [False, True]}, out["moves"]
    assert "<script>" in out["refused"] and out["kept"] == 1, out
