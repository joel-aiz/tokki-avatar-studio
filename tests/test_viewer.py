import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import catalog_rig
from test_equivalence import SELECTIONS, store  # noqa: F401 - the generated store fixture

ROOT = Path(__file__).resolve().parent.parent
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
pytestmark = pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")


def run_server(store, extra_env=None):
    """Start tools/studio_server.py on the store; yields the viewer URL (a fixture body)."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    # (AVATAR_REVEAL_LOG: a notice pressed writes the Finder's command there, no Finder window opens on the Mac running these)
    env = {**os.environ, "AVATAR_RIGGED_DIR": str(store), "AVATAR_REVEAL_LOG": os.devnull, **(extra_env or {})}
    proc = subprocess.Popen([sys.executable, str(ROOT / "tools" / "studio_server.py"), "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 20
    while True:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/manifest", timeout=1)
            break
        except (urllib.error.URLError, ConnectionError, TimeoutError):  # (a busy machine: the first manifest takes over 1 s)
            if time.time() > deadline or proc.poll() is not None:
                proc.terminate()
                raise RuntimeError("studio_server.py did not come up in time")
            time.sleep(0.1)
    try:
        yield f"http://127.0.0.1:{port}/viewer.html"
    finally:  # (also when the generator is let go before its end: `break`, a failure in the loop)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


@pytest.fixture(scope="module")
def server(store):  # noqa: F811
    yield from run_server(store)


def test_the_makers_area_box_is_drawn_over_the_avatar_at_rest(server):
    """「사용자 설정」's box overlay lies over the preview: the avatar drawn at rest has item layers with z-indexes in
    the hundreds, which once caught the pointer under the overlay, so no box could be drawn (.frame isolates them)."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_area.js"), server],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    got = json.loads(out)
    assert got["errors"] == [] and got["met"], got
    assert got["box"] and got["box"]["box"][0] < got["box"]["box"][2] and got["box"]["box"][1] < got["box"]["box"][3], got


def test_the_makers_mark_is_drawn_over_the_avatar_and_a_box_can_be_drawn_on_it(server):
    """A mark picked under the base is drawn on the overlay over the avatar at rest (its shapes, the pointer passing
    through it to the preview), 고칠 범위 not changed by it (no chip of it); with 「사용자 설정」 on a box drawn starting
    on the mark is kept, and the mark is drawn inside the box."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_area.js"), server, "mark"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    got = json.loads(out)
    assert got["errors"] == [], got
    assert got["options"][0] == "" and len(got["options"]) == 11 and "anger" in got["options"], got
    assert got["mark"]["shapes"] >= 1 and got["mark"]["box"][2] > 4 and got["mark"]["over"] is False, got
    assert got["chip"] is False, got
    assert got["met"] and got["box"] and got["box"]["box"][0] < got["box"]["box"][2], got
    x0, y0, x1, y1 = got["drawn"]
    left, top, width, height = got["inBox"]["box"]
    assert x0 - 1 <= left and left + width <= x1 + 1 and y0 - 1 <= top and top + height <= y1 + 1, got


def test_the_makers_plan_card_is_used_as_a_designer_would(server):
    """The 연출안 card in a real page: a comment typed and Tab keeps the words and moves the focus on (the card is not
    drawn again), 「다시 다듬기」 counts it; a shape candidate picked is kept with the focus on it, its picture drawn, the
    comment box still open after the card is drawn again; a way that adds a graphic stops 이대로 만들기 (said over it),
    the other lets it go; another flow swaps the stages at once; nothing in the card goes past its column."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_area.js"), server, "plan"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    got = json.loads(out)
    assert got["errors"] == [], got
    assert got["start"]["block"] == "그대로 만들 수 없는 요청의 만들 방법을 골라 주세요" and got["start"]["makeOff"], got
    assert got["start"]["refine"] == "다시 다듬기" and got["start"]["open"] is False, got["start"]
    typed = got["typed"]
    assert typed["comment"] == "불꽃 끝이 더 뾰족하게" and typed["focus"] == "comment-clear:fire", typed
    assert typed["refine"] == "다시 다듬기 (코멘트 1)" and typed["link"] == "💬 코멘트 1", typed
    shape = got["shape"]
    assert shape["picked"] == 1 and shape["on"] == [False, True, False] and shape["focus"] == "shape", shape
    assert shape["open"] and shape["comment"] == "불꽃 끝이 더 뾰족하게", shape  # (the box kept open through the redraw)
    assert shape["pictures"] == [True, True, True], shape
    adds = got["adds"]
    assert adds["block"] == "새 그림이 더해지는 방법을 골랐습니다. 「다시 다듬기」를 눌러 주세요" and adds["makeOff"], adds
    assert adds["need"] == 1, adds
    skip = got["skip"]
    assert skip["block"] == "" and skip["makeOff"] == bool(skip["connection"]), skip
    assert got["flow"] == ["활활", "꺼짐"], got
    assert got["fits"]["inside"] and got["fits"]["scroll"], got["fits"]  # (nothing past the card's column)
    # a title row pressed folds its item to the row and its summary, pressed again opens it
    assert got["fold"]["folded"] == {"folded": True, "choices": 0, "sum": True}, got["fold"]
    assert got["fold"]["open"] == {"folded": False, "choices": 2, "sum": True}, got["fold"]
    # 「모션 재생」 right above 「이 모션으로 저장」, as wide as the buttons there, not primary, shut with no draft shown
    play = got["play"]
    assert play["text"] == "모션 재생" and play["disabled"] is True and play["primary"] is False, play
    assert play["above"] and play["left"] and len(set(play["widths"])) == 1, play


def test_the_makers_scope_list_boxes_its_parts_on_the_preview(server):
    """고칠 범위's drop-down list in a real page: every part ticked at first, their boxes over the avatar at rest; the
    list opened by its button, 전체 선택 clearing them all (no box, the makes stopped), one ticked (its box alone, the
    focus kept on it), a press outside or Escape closing the list, 박스 표시 hiding the boxes and showing them again;
    then a 「사용자 설정」 box can still be drawn over them."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_area.js"), server, "scope"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    got = json.loads(out)
    assert got["errors"] == [], got
    assert got["all"]["rects"] == 1 and got["all"]["names"] == ["전체"], got["all"]  # (one box around the avatar)
    assert got["all"]["summary"] == "전체" and got["all"]["open"] is False and got["all"]["stopped"] == [False, False], got
    assert got["opened"]["open"] is True, got["opened"]
    assert got["none"]["rects"] == 0 and got["none"]["stopped"] == [True, True] and got["none"]["open"] is True, got["none"]
    assert got["none"]["summary"] == "선택 안 함" and got["none"]["focus"] == "all", got["none"]
    mouth = got["mouth"]
    assert mouth["names"] == ["입"] and mouth["stopped"] == [False, False] and mouth["focus"] == "mouth", mouth
    assert got["closed"]["open"] is False and got["closed"]["names"] == ["입"], got["closed"]
    assert got["boxesOff"]["hidden"] is True and got["boxesOn"]["names"] == ["입"], got
    assert got["allAgain"]["summary"] == "전체" and got["allAgain"]["open"] is True, got["allAgain"]
    assert got["escaped"]["open"] is False, got["escaped"]
    assert got["met"] and got["box"] and got["box"]["box"][0] < got["box"]["box"][2], got


def test_lottie_frames_draws_png_scenes_of_a_lottie(server):
    """The maker draws a Lottie taken in as reference (no motion of the studio's in it) as PNG scenes: lottie-web in a
    hidden box, the svg painted on a canvas. A tiny Lottie built in the page gives three scenes of image/png in
    base64 that differ and have ink, the longer side 1024 at most; the Lottie handed in is left as it was, the hidden
    box is gone, and the maker's player does not change the data it plays (the preview kept for 내보내기)."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_lottie_frames.js"), server],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    got = json.loads(out)
    assert got["errors"] == [], got
    assert got["count"] == 3 and got["mediaTypes"] == ["image/png"] * 3, got
    assert got["base64"] == [True] * 3 and got["urls"] == [True] * 3, got
    assert got["names"] == ["tiny.json ¼", "tiny.json ½", "tiny.json ¾"], got
    assert got["differ"] == 3, got  # (the rectangle is somewhere else in each)
    assert [look["size"] for look in got["looks"]] == [[200, 100]] * 3 and all(look["ink"] for look in got["looks"]), got
    assert got["big"] == [[1024, 512]], got
    assert got["empty"] == [0, 0] and got["left"] == 0, got
    assert got["kept"] is True and got["playKept"] is True, got
    # the scenes are drawn in a sandboxed frame (no same-origin, a CSP that shuts the network, lottie-web given
    # runExpressions: false), removed after
    assert got["frames"] == [{"sandbox": "allow-scripts", "csp": True, "noNetwork": True, "expressionsOff": True}], got
    assert got["frameLeft"] == 0, got
    # a frame that never answers is given up on at the timeout (here 0.5 s), with no scenes, and removed
    assert got["timeout"]["scenes"] == 0 and 400 <= got["timeout"]["ms"] < 5000 and got["timeout"]["left"] == 0, got
    # the copy lottie-web is given keeps a Lottie of the studio's kind as it is, and one of the studio's own is drawn too
    assert got["cleanSame"] is True and got["real"] is True, got
    assert got["realScenes"]["count"] == 3 and all(look and look["ink"] for look in got["realScenes"]["looks"]), got


def test_lottie_frames_draws_a_lottie_from_outside_without_its_expressions_or_outside_files(server):
    """lottie-web here is the full build: it evaluates a property's expression string (`x`) with eval and asks for an
    image asset's or a font's file by the URL the Lottie names. A Lottie from outside (the reference path of the maker)
    is drawn on the studio's own origin, where a script could call the studio's endpoints, so lottieFrames gives
    lottie-web a copy without them. The control (the same Lottie handed to lottie-web as it is) runs the expression and
    asks the other origin, which shows that the test would see it."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_lottie_frames.js"), server],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    got = json.loads(out)
    assert got["errors"] == [], got
    evil = got["evil"]
    assert evil["scenes"] == 1 and evil["kept"] is True, evil  # (still drawn, the Lottie handed in untouched)
    assert evil["badX"] == 0 and evil["outsideUrl"] is False, evil  # (no `x` left but numbers and lists of numbers)
    # every asset (the one shaped like a precomp too) holds an embedded image only; the font names no file
    assert evil["assets"] == [True] * 4 and evil["embedded"] is True and evil["font"] == [None, "n"], evil
    # the frame the scenes are drawn in: no same-origin (so it cannot read the studio's storage, and its requests to the studio
    # carry Origin: null), a CSP with no network, lottie-web given runExpressions: false
    assert evil["frames"] == [{"sandbox": "allow-scripts", "noNetwork": True, "expressionsOff": True}], evil
    # the Lottie whose assets and fonts are no arrays and which has slots: cleaned to nothing of the kind
    listy = got["listy"]
    assert listy["kept"] is True and listy["assets"] is True and listy["fonts"] == '{"list":[]}', listy
    assert listy["slots"] is False and listy["outsideUrl"] is False, listy
    assert evil["ran"] == [], evil  # (no expression ran: a string, a list, in an effect, in a text layer, from a slot)
    assert evil["asked"] == [] and evil["hits"] == [], evil  # (nothing asked of the other origin, by either Lottie)
    control = got["control"]
    assert control["ran"] == ["__ran_array", "__ran_effect", "__ran_slot", "__ran_string", "__ran_text"], control
    files = sorted(["/abs.png", "/evil.woff", "/img/px.png", "/sneaky.png",  # (the first Lottie's)
                    "/obj-asset.png", "/obj-font.css", "/slot-asset.png"])  # (the other's: lists, slot)
    assert control["asked"] == files and control["hits"] == files, control


def test_an_items_plan_card_is_used_in_chrome(store, tmp_path):  # noqa: F811
    """바디템: the slots of the tab, the list with no preview and the bar of the item picked, 수정 opening the item editor
    (its tab pressed, the preview moved into it, the item alone), an item's saved motion as a plan card, a title row folding its part, a comment kept
    past Tab, a side picked with the focus kept (and previewed), the preview's boxes picking where it moves (none left
    stops 저장), 연출안 받기 with the fake connection and 「다시 연출안 생성하기」 asking first (tests/viewer_items.js)."""
    (tmp_path / "drafts").mkdir()
    for server in run_server(store, {"MOTION_AI": "fake", "AVATAR_MOTION_DRAFTS_DIR": str(tmp_path / "drafts")}):
        done = subprocess.run(["node", str(ROOT / "tests" / "viewer_items.js"), server],
                              capture_output=True, text=True, cwd=ROOT)
        assert done.returncode == 0, done.stderr[-3000:]
        out = json.loads(done.stdout)
    assert out["errors"] == [], out["errors"]
    assert out["slots"] == ["헤어", "헤드웨어", "헤드템", "페이스템", "아이템", "백아이템"], out["slots"]
    # (nothing picked: a grey silhouette of 편집's avatar, not a white box; gone once an item is picked)
    assert out["empty"] == {"ghost": True, "layers": True, "flat": True,
                            "hint": "아이템을 고르면 그 아이템의 모션을 여기서 보여 줍니다"}, out["empty"]
    # (헤어's with nothing picked is 바디템's: 편집's avatar whole, its hair not taken off)
    assert out["hairWorn"] == "hair017", out["hairWorn"]
    assert out["emptyHair"] == {**out["empty"], "sameAsBody": True}, out["emptyHair"]
    assert out["ghostAfterPick"] is False, out
    assert out["filterRight"] == {"slots": True, "hair": True}, out["filterRight"]  # (the filter at the row's right end)
    # (the list: the item picked playing alone in the preview column, the bar of the item picked, the grid all shown)
    assert out["list"] == {"preview": "flex", "player": True, "name": "백아이템 · backitem004", "button": "수정",
                           "previews": 1, "alone": True, "grid": "none", "ring": False,  # (the ring gone)
                           "del": {"shown": True, "text": "삭제", "afterEdit": True, "red": True}}, out["list"]
    assert out["editor"] == {"panel": True, "list": False, "pressed": "itemmoves", "stage": True, "player": True,
                             "title": "백아이템 · backitem004"}, out["editor"]
    assert out["alone"] is True, out  # (the item alone by default)
    opened = out["opened"]
    assert opened["titles"] == ["왼쪽 날개", "오른쪽 날개"] and opened["ask"] == "연출안 받기", opened
    assert opened["save"] is True and opened["block"] == "", opened  # (nothing changed: nothing to save)
    assert out["folded"] == [True, False], out["folded"]
    comment = out["comment"]
    # (a comment is no change to save: it goes to 다시 다듬기, never into the settings)
    assert comment["value"] == "더 천천히" and comment["refine"] == "다시 다듬기 (코멘트 1)" and comment["save"] is True, comment
    side = out["side"]
    assert side["sent"] == "R" and side["focus"] == {"act": "side", "side": "R", "item": "p1", "tag": "INPUT"}, side
    assert side["save"] is False, side  # (the side changed: something to save)
    assert side["where"][0].startswith("움직이는 곳: 프리뷰 박스 1개 · 화면 오른쪽만"), side
    assert out["overlay"] == {"shown": True, "on": 1}, out["overlay"]
    dropped = out["dropped"]
    assert dropped["where"][0].startswith("움직이는 곳: 아직 고르지 않았습니다"), dropped
    assert dropped["block"] == "왼쪽 날개: 움직일 곳을 프리뷰에서 하나 이상 골라 주세요" and dropped["save"] is True, dropped
    assert out["askedSaved"] == "연출안을 받을까요?", out  # (the saved card had been changed)
    assert out["came"]["ask"] == "다시 연출안 생성하기" and out["came"]["titles"] == ["왼쪽 날개", "오른쪽 날개"], out["came"]
    assert out["asked"] == {"shown": True, "title": "연출안을 다시 생성할까요?"} and out["cancelled"] is True, out
    assert out["stayed"] is True and out["left"] == {"list": True, "stage": False, "bar": True}, out
    assert out["dialogs"] == ["backitem004의 저장하지 않은 연출안을 버릴까요?"] * 2, out["dialogs"]
    # the catalog version (manifest.catalog): with no previous version nothing shows; an item it added is badged 신규 and
    # filtered by the 신규 button (shown only when something is new, 전체 when nothing is left), an item to realign
    # 다시 맞춰야 함 (the reason in the badge's title, led in its bar: a hair's too)
    reason = "그림이 바뀌었습니다. 움직임을 확인해 주세요"
    assert out["catalogNone"] == {"cells": 0, "filter": ["전체*", "모션 있음", "모션 없음"],
                                  "state": "모션 있음 · 날개 파닥임"}, out["catalogNone"]
    listed = out["catalogList"]
    assert listed["news"] == [f"{listed['first']}:신규"], listed
    assert listed["realigns"] == [f"backitem004:다시 맞춰야 함:{reason}"], listed
    assert listed["filter"] == ["전체*", "모션 있음", "모션 없음", "신규"], listed
    assert listed["state"].startswith(f"다시 맞춰야 함 · {reason} · 모션 있음"), listed
    assert out["catalogFilter"] == {"cells": [listed["first"]], "filter": ["전체", "모션 있음", "모션 없음", "신규*"]}, out["catalogFilter"]
    assert out["catalogGone"] == {"cells": listed["all"], "filter": ["전체*", "모션 있음", "모션 없음"]}, out["catalogGone"]
    assert out["catalogBack"] == out["catalogNone"], out["catalogBack"]
    assert out["hairRealign"] == {"state": f"다시 맞춰야 함 · {reason} · 앞머리 따라 출렁 보통 · 뒷머리 따라 출렁 보통",
                                  "badge": "다시 맞춰야 함"}, out["hairRealign"]
    # while the list's preview is made: the item's still alone (its layers, the canvas scaled up to its area), the ring
    assert out["making"] == {"ring": True, "layers": 1, "bigger": True}, out["making"]  # (its one layer, not the avatar's)
    # a hair that bends has the 「모션」 badge an accessory that moves has, in 편집 and in 헤어; one too short to bend none
    assert out["editBadges"] == {"hair017": "모션", "hair005": None}, out["editBadges"]
    assert out["versions"] == {"top001": "v2", "top002": "v2", "bottom002": "v2", "bottom012": "v2"}, out["versions"]  # (every top and bottom)
    assert out["hairPrice"]["hair017"] not in ("v1", "v2", None), out["hairPrice"]
    assert out["hairList"] == {"badges": {"hair017": "모션", "hair005": None},
                               "filter": ["전체", "모션 있음", "모션 없음"]}, out["hairList"]
    # 헤어: a hair picked, its bar saying what it does, 수정 opening it on the avatar with a motion to preview it in
    assert out["hair"] == {"state": "앞머리 따라 출렁 보통 · 뒷머리 따라 출렁 보통", "button": "수정", "disabled": False,
                           "pressed": "itemmoves", "motionBox": True, "motion": "tease", "alone": False,
                           "titles": ["앞머리 · 따라 출렁", "뒷머리 · 따라 출렁"]}, out["hair"]


def test_every_tab_opens_without_a_script_error(store, tmp_path):  # noqa: F811
    """The page's scripts (catalog/studio/*.js) share one scope: each tab opens, its own panel shown, and nothing
    one script uses of another is missing. The scripts come never from the browser's cache (a page would mix old
    and new ones after a pull). The server reads empty folders of drafts and motions of its own (히스토리 lists the
    drafts: never this Mac's build/motion_drafts or user_motions)."""
    (tmp_path / "drafts").mkdir()
    (tmp_path / "user_motions").mkdir()
    for server in run_server(store, {"AVATAR_MOTION_DRAFTS_DIR": str(tmp_path / "drafts"),
                                     "AVATAR_USER_MOTIONS_DIR": str(tmp_path / "user_motions")}):
        every_tab_opens(server)


def every_tab_opens(server):
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_tabs.js"), server],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["errors"] == []
    assert shown["modes"] == ["edit", "itemmoves", "saved", "motion", "history", "acting", "lab", "check", "package", "rig"]
    assert shown["menus"] == [["아이템", "edit"], ["모션", "motion"], ["연기", "acting"], ["출시", "lab"], ["리깅", "rig"]], shown["menus"]
    assert shown["again"] == "saved" and all(shown["notes"].values()), shown  # (a menu opens its tab used last; a line for each tab)
    panel = {"itemmoves": "panel-items"}
    assert all(panels == [panel.get(m, f"panel-{m}")] for m, panels in shown["tabs"].items()), shown["tabs"]
    # 연기: one tab, 대본 (the acting) or 대화 (the chat) picked on top; the one used last opened again
    acting = shown["acting"]
    assert acting["script"] == {"panels": ["panel-acting"], "tab": "acting", "view": ["acting"]}, acting
    assert acting["talk"] == {"panels": ["panel-chat"], "tab": "acting", "view": ["chat"]}, acting
    assert acting["back"] == acting["talk"], acting
    # 파츠 시스템 in the header: 리깅 shows 파츠 v1 (the rig) or 파츠 v2 (the 리깅 테스트, its page in a frame); with v2 the
    # motion tab shows the v2 motions; the pick kept over a reload
    rig = shown["rig"]
    assert rig["v1"] == {"panels": ["panel-rig"], "tab": "rig", "view": [], "pressed": ["v1"], "button": "파츠 v1", "open": False, "plus": False}, rig
    assert rig["v2"]["panels"] == ["panel-rigtest"] and rig["v2"]["tab"] == "rig" and rig["v2"]["pressed"] == ["v2"], rig
    assert rig["v2"]["button"] == "파츠 v2" and rig["v2"]["open"] is False, rig
    # the preview the same in both (파츠 v1's column), 크게 보기 480px in both
    sizes = rig["sizes"]
    assert sizes["v1"] == sizes["v2"] and sizes["v1Zoom"][1] == sizes["v2Zoom"][1] == 480, sizes
    assert sizes["player"] == {"play": True, "scrub": True, "bar": True}, sizes
    assert sizes["told"] == ["bottom", "setup", "shoes", "socks", "spitem", "top"], sizes
    assert sizes["round"]["v1"] == sizes["round"]["v2"] == ["16px", "hidden", "1px"], sizes
    assert rig["frame"] == "rig_test/index.html", rig
    got = rig["motionV2"]  # (모션 with v2: its own motions on 편집's avatar, played and exported, none made yet)
    assert got["panels"] == ["panel-motionv2"] and got["tab"] == "motion" and "v1과 따로" in got["note"], got
    assert got["cards"] == got["motions"] >= 62 and got["first"] == "st_idle" and got["hidden"] and not got["sample"], got
    assert got["playing"] == "st_wave" and got["pressed"] == ["st_wave"] and got["frame"] > 0 and got["canExport"], got
    assert rig["itemsV2"] == {"헤어": False, "헤드웨어": False, "백아이템": False}, rig["itemsV2"]
    lab = rig["labV2"]  # (모아보기 with v2: the v2 outfits in every pose of the 리깅 테스트)
    assert lab["src"] == "rig_test/index.html?view=grid" and "팔짱" in lab["poses"] and len(lab["poses"]) >= 7, lab
    assert {"top/top001", "bottom/bottom001"} <= {r[0] for r in lab["rows"]}, lab
    assert all(n == len(lab["poses"]) for _, n in lab["rows"]), lab
    # 크게 보기's 세트에 추가: a set of the avatar on show with that top on
    assert rig["addSet"]["note"] == "'시험 조합' 세트에 추가했습니다." and rig["addSet"]["set"]["top"] == "top011", rig["addSet"]
    z = rig["addSet"]["zoomOnScreen"]  # (크게 보기 in the middle of the window, not below it)
    assert z["top"] >= 0 and (z["bottom"] <= z["height"] or z["top"] <= 8), z
    assert rig["reloaded"]["panels"] == ["panel-rigtest"] and rig["reloaded"]["pressed"] == ["v2"], rig
    assert rig["backV1"]["panels"] == ["panel-rig"] and rig["backV1"]["pressed"] == ["v1"], rig
    base = server.rsplit("/", 1)[0]
    for path, cached in (("studio/main.js", False), ("rig_engine.js", False), ("vendor/lottie.min.js", True)):
        with urllib.request.urlopen(f"{base}/{path}", timeout=10) as r:
            assert (r.headers.get("Cache-Control") != "no-store") == cached, path


def test_the_app_page_leaves_out_the_tabs_and_the_check_button_of_the_features_the_app_lacks(store, tmp_path):  # noqa: F811
    """The server run with AVATAR_APP=1 (the Mac app) tells the page so (app-mode.js): no 연기 group nor 점검, no 모아보기
    tab, no 점검 button in the 아바타 tab nor a badge on its cards (태깅 stays: it needs no Node); setMode sends a left-out tab to 편집; no request of the
    page is answered 404 (tests/viewer_app_mode.js). The studio without the variable keeps every tab (the test of every
    tab's, above)."""
    (tmp_path / "drafts").mkdir()
    (tmp_path / "user_motions").mkdir()
    for server in run_server(store, {"AVATAR_APP": "1", "APP_VERSION": "20261124-abc1234",
                                     "AVATAR_MOTION_DRAFTS_DIR": str(tmp_path / "drafts"),
                                     "AVATAR_USER_MOTIONS_DIR": str(tmp_path / "user_motions")}):
        done = subprocess.run(["node", str(ROOT / "tests" / "viewer_app_mode.js"), server],
                              capture_output=True, text=True, cwd=ROOT)
        assert done.returncode == 0, done.stderr[-3000:]
        out = json.loads(done.stdout)
    assert out["errors"] == [] and out["notFound"] == [], out
    assert out["app"] == {"version": "20261124-abc1234"}, out["app"]
    assert out["modes"] == ["edit", "itemmoves", "saved", "motion", "history", "package", "rig"], out["modes"]
    # (no 「연기」; 「출시」 with 릴리즈 alone, its 엔진 빌드 hidden; 리깅's 파츠 v2 (the 리깅 테스트) is in the app)
    assert out["groups"] == ["아이템", "모션", "출시", "리깅"], out["groups"]
    panel = {"itemmoves": "panel-items"}
    assert all(panels == [panel.get(m, f"panel-{m}")] for m, panels in out["tabs"].items()), out["tabs"]
    assert out["sent"] == {m: ["edit", ["panel-edit"], ["edit"]] for m in ("acting", "chat", "check", "lab")}, out["sent"]
    assert out["lab"] is None, out  # (the 모아보기 page is never asked for)
    motion = out["motion"]
    assert motion["button"] is None and motion["badges"] == 0 and motion["cards"] > 1, motion
    assert "btn-check-motions" not in motion["filterRow"] and "btn-pick-motions" in motion["filterRow"], motion
    assert "btn-manage-motions" in motion["filterRow"], motion


def test_the_motion_tab_has_the_create_card_and_the_settings():
    """모션 만들기: a '+' card first in the motion grid opens the maker (its own panel, studio/create.js), and a
    settings menu in the header sets the AI connection (studio/settings.js)."""
    html = (ROOT / "catalog" / "viewer.html").read_text()
    js = (ROOT / "catalog" / "studio" / "motion.js").read_text()
    boot = (ROOT / "catalog" / "studio" / "boot.js").read_text()  # (the page's scripts: boot.js puts them in)
    assert 'id="panel-create"' in html and 'id="btn-settings"' in html and '"studio/create.js"' in boot
    assert '"studio/settings.js"' in boot
    assert "new-motion" in js  # the '+' card's class


STUDIO_SCRIPTS = ["rig_engine.js", "studio/avatar-core.js", "studio/avatar.js", "studio/motion.js", "studio/checks.js", "studio/acting.js",
                  "studio/rig.js", "studio/chat.js", "studio/jobs.js", "studio/settings.js", "studio/create.js",
                  "studio/plan.js", "studio/brief.js", "studio/history.js", "studio/package.js", "studio/items.js",
                  "studio/itemedit.js", "studio/drafts.js", "studio/work.js", "studio/main.js"]


def test_the_page_puts_its_scripts_in_through_boot_js():
    """viewer.html loads the catalog's data and boot.js; boot.js puts the studio's scripts in, in their order (they
    share one scope: each uses what the ones before it declared), only when there is a catalog."""
    html = (ROOT / "catalog" / "viewer.html").read_text()
    tags = re.findall(r'<script src="([^"]+)"></script>', html)
    assert tags == ["vendor/lottie.min.js", "app-mode.js", "viewer-data.js", "studio/boot.js"], tags  # (app-mode.js: window.AVATAR_APP)
    boot = (ROOT / "catalog" / "studio" / "boot.js").read_text()
    listed = re.search(r"const STUDIO_SCRIPTS = \[(.*?)\];", boot, re.S).group(1)
    assert re.findall(r'"([^"]+)"', listed) == STUDIO_SCRIPTS
    assert 'id="catalog-menu"' in html and html.index('id="meta"') < html.index('id="catalog-menu"') \
        < html.index('id="btn-settings"')


def test_a_studio_without_a_catalog_loads_one_from_a_file(tmp_path):
    """No catalog loaded: the whole page is the 「카탈로그 없음」 screen (no studio script runs); a master catalog json put
    in its file box is loaded as a job (the download: the fixture's files, AVATAR_CATALOG_FETCH_FROM), switched to (the
    server runs itself again) and the page reads itself anew on it; the header's catalog menu lists it, in use. The
    server is started here, not by run_server: it runs itself again on the switch (the same process)."""
    from test_catalog_store import master_of_fixture
    master, other = tmp_path / "master.json", tmp_path / "other.json"
    master.write_text(json.dumps(master_of_fixture()))
    other_master = {**master_of_fixture(), "version": "0.53.0"}
    gone = "https://test.s3.amazonaws.com/hair/hair001.missing.svg"  # (not in the fixture: its download fails)
    other_master["slots"]["hair"]["items"][0]["layers"][1]["assets"]["svg"] = gone
    other.write_text(json.dumps(other_master))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if k != "AVATAR_CATALOG_DIR"}
    env.update({"AVATAR_CATALOGS_DIR": str(tmp_path / "catalogs"),
                "AVATAR_CATALOG_FETCH_FROM": str(ROOT / "tests" / "fixtures" / "catalog"),
                "AVATAR_ASSET_BASE_URL": "",  # (not this Mac's .env.local: the master's own addresses)
                "AVATAR_REVEAL_LOG": os.devnull})
    log = tmp_path / "server.log"
    with open(log, "w") as out:
        proc = subprocess.Popen([sys.executable, str(ROOT / "tools" / "studio_server.py"), "--port", str(port)],
                                cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT)
    try:
        deadline = time.time() + 20
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/catalogs", timeout=1) as r:
                    assert json.loads(r.read()) == {"current": None, "versions": []}
                break
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                assert time.time() < deadline and proc.poll() is None, log.read_text()
                time.sleep(0.1)
        run = subprocess.run(["node", str(ROOT / "tests" / "viewer_catalogs.js"), f"http://127.0.0.1:{port}/viewer.html",
                              str(master), str(other)], capture_output=True, text=True, cwd=ROOT, timeout=300)
        assert run.returncode == 0, run.stderr + log.read_text()
        got = json.loads(run.stdout)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    assert got["errors"] == [], got
    assert got["noCatalog"] == "카탈로그 없음" and got["button"] == "카탈로그 불러오기", got
    assert "studio/catalogs.js" in got["scripts"] and not set(STUDIO_SCRIPTS) & set(got["scripts"]), got["scripts"]
    loads = "\n에셋을 내려받고, 지금 버전의 아이템 모션 설정을 복사해 시작합니다"
    # (a catalog loaded asks before switching to it, except from the 「카탈로그 없음」 screen where there is nothing to
    # compare with and no 카탈로그 ▾ to switch from later: the first load is switched to at once; the second has hair001
    # taken out by its download, which counts as 삭제, and the first version has no fragments to carry)
    assert got["dialogs"] == [f"0.52.5을 불러옵니다 · 슬롯 27개 · 아이템 522개{loads}",
                              f"0.53.0을 불러옵니다 · 슬롯 27개 · 아이템 522개{loads}",
                              "「0.53.0」을 불러왔습니다.\n"
                              "0.52.5과 비교: 아이템 추가 0개 · 삭제 1개 · 그림 바뀜 0개\n"
                              "모션 조각을 그대로 가져온 아이템 0개, 나머지는 스튜디오에서 다시 생성합니다.\n"
                              "이 버전으로 바꿀까요?",
                              "0.52.5과 그 버전에서 한 모션 작업이 지워집니다. 지울까요?"], got["dialogs"]
    # (the switch confirm in each shape of a load's diff: the scene changed says what the scene is made of, which is
    # more than the base body and face: the rules, the layer tables and the reference avatar's items too)
    assert got["texts"] == {
        "same": "「0.53.0」을 불러왔습니다.\n"
                "0.52.5과 비교: 아이템 추가 1개 · 삭제 2개 · 그림 바뀜 3개\n"
                "모션 조각을 그대로 가져온 아이템 4개, 나머지는 스튜디오에서 다시 생성합니다.\n"
                "이 버전으로 바꿀까요?",
        "scene": "「0.53.0」을 불러왔습니다.\n"
                 "0.52.5과 비교: 아이템 추가 1개 · 삭제 2개 · 그림 바뀜 3개\n"
                 "기본 몸·얼굴, 기준 아바타의 아이템이나 레이어 규칙이 바뀌어 모션 조각을 모두 다시 생성해야 합니다.\n"
                 "이 버전으로 바꿀까요?",
        "none": "「0.53.0」을 불러왔습니다. 이 버전으로 바꿀까요?"}, got["texts"]
    first, second, deleted = got["first"], got["second"], got["deleted"]
    assert first["meta"].startswith("카탈로그 0.52.5 · 슬롯 "), first
    assert first["versions"] == ["0.52.5"] and first["current"] == ["0.52.5"] and first["deletes"] == 0, first
    assert first["other"] == "다른 카탈로그 불러오기"
    assert second["meta"].startswith("카탈로그 0.53.0 · 슬롯 "), second
    assert second["versions"] == ["0.53.0", "0.52.5"] and second["current"] == ["0.53.0"] and second["deletes"] == 1, second
    assert first["warn"] is None and second["warn"] == "⚠ 빠진 아이템 1개", (first, second)
    assert second["meta"].endswith(" · 아이템 521개"), second  # (hair001 left out)
    shown = second["problems"]
    assert shown["listHidden"] and not shown["panelHidden"] and shown["items"] == ["hair/hair001"], shown
    assert "core_hair · svg: 받지 못함: failed: " in shown["text"] and gone in shown["text"], shown
    assert "이 버전을 지우고 같은 json을 다시 불러오세요" in shown["text"], shown
    assert second["panelAfter"], second  # (the version list opened shuts the warning's panel)
    assert deleted["versions"] == ["0.53.0"] and deleted["current"] == ["0.53.0"] and deleted["deletes"] == 0, deleted
    assert (tmp_path / "catalogs" / "current").read_text().strip() == "0.53.0"
    assert sorted(p.name for p in (tmp_path / "catalogs").iterdir()) == ["0.53.0", "current"]


def test_a_server_let_go_before_its_end_is_stopped(store):  # noqa: F811
    """A test that leaves `for url in run_server(...)` by `break` (or fails inside it) lets the generator go without
    running it to its end: the server stops then too. They were left running, one or two a test run."""
    import urllib.parse
    serving = run_server(store)
    port = urllib.parse.urlparse(next(serving)).port
    serving.close()  # (what `break` and a failure come to once the generator is let go)
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        alive = True
    except OSError:
        alive = False
    assert not alive, f"the server on {port} still answers"


def lottie_web_frames(lottie, frames, out_dir):
    path = out_dir / "anim.json"
    path.write_text(json.dumps(lottie))
    subprocess.run(["node", str(ROOT / "tools" / "render_frames.js"), "lottie", str(path), str(out_dir),
                    ",".join(map(str, frames)), str(lottie["fr"])], check=True, capture_output=True)
    return [np.asarray(Image.open(out_dir / f"lottie_{f:03d}.png").convert("RGBA"), dtype=np.int16) for f in frames]


@pytest.mark.parametrize("motion_name", ["smile", "wave", "angry", "sulky"])
@pytest.mark.parametrize("set_name", list(SELECTIONS))
def test_viewer_stacks_like_python(server, catalog, tmp_path, set_name, motion_name):
    selection = SELECTIONS[set_name]
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_compose.js"), server, json.dumps(selection),
                          motion_name], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    viewer = json.loads(out)
    assert viewer["missing"] == []
    python, missing = catalog_rig.compose(catalog, selection, motion_name)
    assert missing == []
    frames = [0, 10, 30, 45]
    (tmp_path / "v").mkdir()
    (tmp_path / "p").mkdir()

    def differences():
        diffs = [np.abs(a - b) for a, b in zip(lottie_web_frames(viewer["data"], frames, tmp_path / "v"),
                                               lottie_web_frames(python, frames, tmp_path / "p"))]
        return [(f, int(d.max()), float((d > 0).mean())) for f, d in zip(frames, diffs)
                if d.max() > 2 or (d > 0).mean() >= 0.001]

    # Chrome now and then draws one pixel of the same data differently: a real difference is there in a second drawing too
    assert not (differences() and differences())


def test_viewer_plays_another_coloring_of_a_rigged_face(server, catalog):
    selection = {**SELECTIONS["face2"], "faceexpression": "faceexpression002-04"}  # rigged as 002-01 only
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_compose.js"), server, json.dumps(selection),
                          "smile"], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    viewer = json.loads(out)
    assert viewer["missing"] == [] and viewer["data"]
    assert catalog_rig.compose(catalog, selection, "smile")[1] == []


def test_the_motion_tab_bar_edits_trashes_and_makes_a_motion(store, tmp_path, monkeypatch):  # noqa: F811
    """The 모션 tab's bar under the cards: any card is picked (also one not generated yet, the preview its still avatar),
    with 편집 / 삭제 / 생성 (다시 생성 for one that plays) of that motion; the default motion cannot be deleted; 편집 opens
    the maker on that motion; a designer motion goes to the 휴지통 (count, list, 복구, 영구 삭제) and the bar of
    선택 has 생성, Lottie 내보내기 and 초기화 together; the old 가져오기 of a motion file, the cards' own 내보내기 / 삭제,
    이어 보기, 관리 and the row's own Lottie 내보내기 are gone."""
    import dataclasses

    import user_motions
    mine = tmp_path / "user_motions"
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", mine)  # (a folder of the test's own: never the real one)
    wave = catalog_rig.all_motions()["wave"]
    user_motions.save("u_test", "시험 모션", "동작", dataclasses.replace(wave, name="u_test"), {}, "", None)
    for url in run_server(store, {"AVATAR_USER_MOTIONS_DIR": str(mine)}):
        done = subprocess.run(["node", str(ROOT / "tests" / "viewer_motion_actions.js"), url,
                               json.dumps(SELECTIONS["face2"]), "u_test"], capture_output=True, text=True, cwd=ROOT)
    assert done.returncode == 0, done.stderr[-2000:]
    got = json.loads(done.stdout)
    assert got["errors"] == [], got
    assert got["gone"] == {"importButton": False, "importFile": False, "userActs": 0, "sequence": False, "manage": False,
                           "export": False}, got["gone"]
    assert got["row"] == ["내보내기", "태깅", "휴지통 (0)"], got["row"]  # (the row after the filters)
    assert got["trashButtonFirst"] == "휴지통 (0)", got
    # the picked motion from the start is idle; the bar sticks to the panel's bottom
    start = got["noneYet"]
    assert start["shown"] and start["rigMotion"] == "idle" and start["name"].endswith(" (idle)"), start
    assert start["position"] == "sticky" and start["bottom"] == "16px", start  # (off the window's bottom edge)
    # the notice bars' blue, narrower than the cards, ✕ first; ✕ closes it till a card is picked again
    look = got["look"]
    assert look["bg"] == look["warnBg"] and look["border"] == look["warnBorder"], look
    assert look["width"] < look["cards"] - 40 and look["first"] == "btn-motion-actions-close", look
    assert got["closed"] is False and got["reopened"] is True, got
    assert got["closedSelected"] == [], got  # (the card's mark goes with the bar)
    # the picked card picked again: no mark, no bar, the motion still the one shown; once more, both back
    again = got["again"]
    assert again["shown"] is False and again["selected"] == [] and again["rigMotion"] == "u_test", again
    assert got["againBack"]["shown"] is True and got["againBack"]["selected"] == ["u_test"], got["againBack"]
    assert int(start["zIndex"]) > 1001, start  # (over the cards' badges and checkboxes, z-index 1000 and 1001)
    # a card not generated yet: picked (a mark on it), the bar with 생성, the preview the still avatar
    pending = got["pending"]
    assert pending["shown"] and pending["rigMotion"] == "u_test" and pending["selected"] == ["u_test"], pending
    assert pending["name"] == "시험 모션 (u_test)", pending
    assert (pending["edit"]["text"], pending["trash"]["text"], pending["gen"]["text"]) == ("편집", "삭제", "생성"), pending
    assert not pending["edit"]["disabled"] and not pending["trash"]["disabled"] and not pending["gen"]["disabled"], pending
    assert "pending" in got["pendingCardClass"] and "selected" in got["pendingCardClass"], got
    assert got["pendingFrame"]["empty"] is False and got["pendingFrame"]["svg"] >= 1, got["pendingFrame"]
    assert got["pendingFrame"]["busy"] is False, got["pendingFrame"]  # (no job: the still alone, 「생성 필요」 says it)
    assert got["making"] == {"all": {"ring": True, "svg": True}, "this": True, "other": False, "reset": False,
                             "done": False}, got["making"]
    assert got["editMine"] == {"mode": "create", "base": "u_test", "panel": True}, got["editMine"]
    # a generated card: 다시 생성; the default motion cannot be deleted
    idle = got["idle"]
    assert idle["rigMotion"] == "idle" and idle["gen"]["text"] == "다시 생성" and not idle["gen"]["disabled"], idle
    assert idle["trash"]["disabled"] and idle["trash"]["title"] == "기본 모션은 지울 수 없습니다", idle
    assert got["editIdle"] == {"mode": "create", "base": "idle"}, got["editIdle"]
    # 태깅: a designer motion made is 테스트, a code motion 릴리즈; marked 릴리즈 and back from the 태깅 bar
    assert got["stageBefore"] == {"mine": "stage test", "idle": "stage release"}, got["stageBefore"]
    # (its box: the title, what the two marks mean and 닫기 on the first line; the button keeps its words, pressed)
    assert got["manageBar"] == {"shown": True, "buttons": ["닫기", "테스트", "릴리즈"], "actions": False, "manage": "태깅",
                               "pressed": "true",
                               "head": ["태깅", "릴리즈: 서비스(엔진 패키지 · 릴리즈 탭)에 들어갑니다 · 테스트: 서비스에 들어가지 않습니다"],
                               "count": "카드를 눌러 고릅니다"}, got
    # one box at a time: 휴지통 closes 태깅, 태깅 closes 휴지통; the 휴지통's first line as theirs
    assert got["trashOverTag"] == {"edit": False, "trash": True, "pressed": ["btn-trash"]}, got["trashOverTag"]
    assert got["trashHead"] == "휴지통", got["trashHead"]
    assert got["tagOverTrash"] == {"edit": True, "trash": False, "pressed": ["btn-manage-motions"]}, got["tagOverTrash"]
    assert "1개를 릴리즈로 표시했습니다" in got["markedToast"], got["markedToast"]
    assert got["stageAfter"] == "stage test", got["stageAfter"]
    # the maker holds the motion edited while no draft is shown, not played by itself; ▶ plays it
    plays = got["editPlays"]
    assert plays["held"] == {"playing": False, "paused": True, "button": "▶"}, plays
    assert plays["playing"] is True and plays["paused"] is False and plays["layers"] >= 1, plays
    # the '+' card: the maker anew, and the tab's pick let go (idle, its bar closed)
    assert got["plusMaker"] == {"mode": "create", "base": ""}, got["plusMaker"]
    assert got["plusBack"]["rigMotion"] == "idle" and got["plusBack"]["shown"] is False, got["plusBack"]
    assert got["plusBack"]["selected"] == [], got["plusBack"]
    # 선택 hides the bar and gives it back; its bar: the count, 생성 · Lottie 내보내기 · 초기화 together
    assert got["manage"]["bar"]["shown"] is False and got["manage"]["bar"]["hidden"] is True, got["manage"]
    assert got["manage"]["del"] == {"text": "초기화", "title": "선택한 모션의 생성된 조각을 지웁니다(모션은 목록에 남습니다)"}, got["manage"]
    assert got["manage"]["buttons"] == [["생성", False], ["Lottie 내보내기", False], ["초기화", False]], got["manage"]
    assert got["manage"]["label"] == "내보내기" and got["manage"]["pressed"] == "true", got["manage"]
    assert got["manage"]["title"] == "내보내기" and got["manage"]["count"] == "카드를 눌러 고릅니다", got["manage"]
    assert got["manage"]["picked"] == {"count": "1개 선택", "gen": "생성 (1)", "export": "Lottie 내보내기 (1)",
                                       "del": "초기화 (1)"}, got["manage"]
    assert got["manageClosed"] == {"shown": True, "label": "내보내기", "checked": 0}, got  # (the picks let go)
    # the designer motion deleted while picked and in the checks: to the trash
    assert got["dialogs"][0] == "'시험 모션'(u_test)\n휴지통으로 옮깁니다. 휴지통에서 복구할 수 있고, 아이템마다 만든 조각은 지워집니다", got["dialogs"]
    deleted = got["deleted"]
    assert deleted["state"] == {"rigMotion": "idle", "checked": False}, deleted
    assert deleted["trash"]["button"] == "휴지통 (1)" and deleted["trash"]["open"] is False, deleted
    assert got["trashOpen"]["open"] is True and got["trashOpen"]["pressed"] == "true", got["trashOpen"]
    assert len(got["trashOpen"]["rows"]) == 1 and got["trashOpen"]["rows"][0]["buttons"] == ["복구", "영구 삭제"], got["trashOpen"]
    assert "시험 모션" in got["trashNames"] and "u_test" in got["trashNames"] and got["trashStamp"] is True, got["trashNames"]
    # the trash that cannot be read: the count as it was, the panel says it could not read it (not that it is empty)
    failed = got["trashFails"]["failed"]
    assert failed["button"] == "휴지통 (1)" and failed["rows"] == 0 and failed["bad"] is True, failed
    assert "휴지통을 읽지 못했습니다: 연결이 끊겼습니다" in failed["text"] and "휴지통이 비어 있습니다" not in failed["text"], failed
    again = got["trashFails"]["again"]
    assert again["button"] == "휴지통 (1)" and again["rows"] == 1 and again["bad"] is False, again
    assert "읽지 못했습니다" not in again["text"], again
    # 복구: the card is back, the count 0
    assert got["restored"]["toast"] == "복구했습니다: 시험 모션 (u_test). 생성하면 재생됩니다", got["restored"]
    assert got["restored"]["trash"]["button"] == "휴지통 (0)" and got["restored"]["trash"]["rows"] == [], got["restored"]
    assert got["restored"]["trash"]["empty"] is True, got["restored"]
    # 영구 삭제: gone for good (a confirm that cannot be undone)
    assert len(got["dialogs"]) == 3 and got["dialogs"][-1] == "'시험 모션'(u_test)을 영구 삭제할까요? 되돌릴 수 없습니다.", got["dialogs"]
    assert got["purged"]["card"] is False and got["purged"]["trash"]["button"] == "휴지통 (0)", got["purged"]
    assert not (mine / "u_test.json").exists() and list((mine / ".trash").iterdir()) == []
    assert got["ask"] == {"first": {"max": "40", "length": 40, "shown": True}, "cancelled": None,
                          "second": {"max": None, "length": 60}, "after": None, "hidden": True}, got["ask"]
    notes = got["notes"]
    stacked = notes["stacked"]
    assert stacked["paths"] == [f"output/2026-11-17_0{i}" for i in range(2, 7)], stacked  # (five: the first gone)
    assert (stacked["position"], stacked["direction"], stacked["right"], stacked["bottom"]) == ("fixed", "column-reverse", 16, 16), stacked
    assert stacked["newestOnTop"] is True and stacked["escaped"] == "&lt;b&gt;GIF&lt;/b&gt;를 저장했습니다", stacked
    assert stacked["hint"] == "클릭하면 Finder에서 엽니다", stacked
    assert notes["closed"] == {"paths": [f"output/2026-11-17_0{i}" for i in range(3, 7)], "asked": 0}, notes["closed"]
    assert notes["opened"] == {"paths": ["output/2026-11-17_03", "output/2026-11-17_04", "output/2026-11-17_05"],
                               "asked": [{"path": "output/2026-11-17_06"}]}, notes["opened"]
    assert notes["failed"] == {"paths": ["output/2026-11-17_03", "output/2026-11-17_04"],
                               "toast": "Finder를 열지 못했습니다: output/2026-11-17_09이(가) 없습니다"}, notes["failed"]
    assert got["askYes"] == {"shown": True, "title": "제목", "text": "첫 줄\n둘째 줄", "ok": "다시 하기", "cancel": "취소",
                             "focus": "ask-yes-cancel", "breaks": "pre-line", "cancelled": False, "said": True,
                             "plain": {"ok": "확인", "cancel": "취소"}, "escaped": False, "clicked": False,
                             "hidden": True}, got["askYes"]
    # the server's delete jobs: a 초기화 reads 초기화 (the bar, the toast), the pieces removed after a trash read 삭제
    words = got["jobWords"]
    assert words["reset"]["texts"][0].startswith("초기화 중 · 0/2 · 시작"), words["reset"]
    assert words["reset"]["texts"][1].startswith("초기화 중 · 1/2 · 아이템 1/2") and words["reset"]["tagged"] is True, words["reset"]
    assert words["reset"]["toast"] == "'아바타' 초기화 완료 (파일 3개)", words["reset"]
    assert words["trash"]["texts"][1].startswith("삭제 중 · 1/2 · 아이템 1/2") and words["trash"]["tagged"] is False, words["trash"]
    assert words["trash"]["toast"] == "'아바타' 삭제 완료 (파일 3개)", words["trash"]
    assert words["resetFailed"]["toast"].startswith("초기화 실패:") and words["trashFailed"]["toast"].startswith("삭제 실패:"), words


def test_picked_motions_are_exported_as_the_preview_plays_them(store, tmp_path):  # noqa: F811
    """Lottie 내보내기: the motions picked under it are written together to a new output/<YYYY-MM-DD_NN>/<motion>.json,
    each the Lottie the page composes for the preview; a button of 선택's bar with 생성 and 초기화."""
    folder = f"{datetime.date.today().isoformat()}_01"
    log = tmp_path / "reveal.jsonl"
    for url in run_server(store, {"AVATAR_OUTPUT_DIR": str(tmp_path / "output"), "AVATAR_REVEAL_LOG": str(log)}):
        out = subprocess.run(["node", str(ROOT / "tests" / "viewer_export.js"), url,
                              json.dumps(SELECTIONS["face2"]), "wave", "smile"],
                             check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["opened"] == {"open": True, "gen": True, "export": True, "text": "Lottie 내보내기", "disabled": True,
                               "gif": {"text": "GIF로 내보내기", "disabled": True}, "label": "내보내기"}
    assert shown["picked"]["text"] == "Lottie 내보내기 (2)" and not shown["picked"]["disabled"]
    # where they went in a notice at the bottom right; pressed, the server opens that folder in the Finder and the bar goes
    assert shown["note"] == {"text": f"Lottie 2개를 저장했습니다output/{folder}클릭하면 Finder에서 엽니다✕", "bars": 1}, shown["note"]
    assert shown["revealed"] == {"status": 200, "bars": 0}, shown["revealed"]
    assert [json.loads(line) for line in log.read_text().splitlines()] == [["open", str(tmp_path / "output" / folder)]]
    assert [p.name for p in (tmp_path / "output").iterdir()] == [folder]  # (both motions in one folder)
    for name in ("wave", "smile"):
        written = json.loads((tmp_path / "output" / folder / f"{name}.json").read_text())
        # (the Lottie the page composed, and in its meta the studio's motion of that name: found by the server)
        marker = written["meta"]["avatarStudio"]
        assert written == {**shown["composed"][name], "nm": name, "meta": {"g": "avatar-studio", "avatarStudio": marker}}
        assert (marker["format"], marker["name"], marker["motion"]["name"]) == (1, name, name)
        assert (marker["kind"], marker["label"]) == catalog_rig.motion_labels()[name]
    assert shown["closed"]["open"] is False and shown["closed"]["label"] == "내보내기"


def _gif_export(store, out_dir, fail="", error=""):
    """What tests/viewer_export.js prints when it exports the motions wave and smile with GIF로 내보내기 (`fail`: the
    motions, comma-separated, whose GIF the page is told the server refuses, in the words of `error`: by default those for
    a Lottie over 300 frames), the server writing under out_dir/output."""
    out_dir.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "EXPORT_KIND": "gif", "EXPORT_FAIL": fail, "EXPORT_FAIL_ERROR": error}
    for url in run_server(store, {"AVATAR_OUTPUT_DIR": str(out_dir / "output"),
                                  "AVATAR_REVEAL_LOG": str(out_dir / "reveal.jsonl")}):
        done = subprocess.run(["node", str(ROOT / "tests" / "viewer_export.js"), url,
                               json.dumps(SELECTIONS["face2"]), "wave", "smile"],
                              capture_output=True, text=True, cwd=ROOT, env=env)
    assert done.returncode == 0, done.stderr[-1500:]  # (the script's own error, not only that it failed)
    return json.loads(done.stdout)


def test_picked_motions_are_exported_as_gifs(store, tmp_path):  # noqa: F811
    """GIF로 내보내기: the motions picked under 선택 are written together to a new output/<YYYY-MM-DD_NN>/<motion>.gif."""
    folder = f"{datetime.date.today().isoformat()}_01"
    shown = _gif_export(store, tmp_path)
    assert shown["opened"]["gif"] == {"text": "GIF로 내보내기", "disabled": True}
    assert shown["picked"]["gif"] == {"text": "GIF로 내보내기 (2)", "disabled": False}
    # while the first GIF is being made: it says so, and the Lottie button is shut too
    assert shown["during"]["gif"] == {"text": "GIF 만드는 중 1/2", "disabled": True}, shown["during"]
    assert shown["during"]["disabled"] is True, shown["during"]
    assert shown["note"] == {"text": f"GIF 2개를 저장했습니다output/{folder}클릭하면 Finder에서 엽니다✕", "bars": 1}, shown["note"]
    assert sorted(p.name for p in (tmp_path / "output").iterdir()) == [folder]  # (both motions in one folder)
    assert sorted(p.name for p in (tmp_path / "output" / folder).iterdir()) == ["smile.gif", "wave.gif"]  # (no .json)
    for name in ("wave", "smile"):
        lottie = shown["composed"][name]
        with Image.open(tmp_path / "output" / folder / f"{name}.gif") as gif:
            # (Pillow joins neighbouring frames that are the same, so n_frames can be under the Lottie's frames)
            assert gif.format == "GIF" and gif.width <= 400 and gif.info["loop"] == 0
            assert 2 <= gif.n_frames <= round(lottie["op"] - lottie.get("ip", 0)), (name, gif.n_frames)
    assert shown["closed"]["open"] is False and shown["closed"]["label"] == "내보내기"


def test_a_motion_that_cannot_be_a_gif_is_left_out_of_the_gif_export(store, tmp_path):  # noqa: F811
    """The server refuses one motion's GIF (400): that one is left out, the rest go on, and a toast says how many were left out."""
    folder = f"{datetime.date.today().isoformat()}_01"
    one = _gif_export(store, tmp_path / "one", fail="wave")  # (the first fails: the second makes the folder)
    # (the notice stays till it is closed: it says how many were left out, as it says how many were not generated)
    assert one["note"]["text"] == (f"GIF 1개를 저장했습니다 (GIF로 만들지 못한 1개는 건너뛰었습니다)"
                                   f"output/{folder}클릭하면 Finder에서 엽니다✕"), one["note"]
    assert one["gifRequests"] == ["wave", "smile"]
    assert [p.name for p in (tmp_path / "one" / "output" / folder).iterdir()] == ["smile.gif"]
    assert one["toast"].startswith("GIF로 만들지 못해 건너뛴 모션 1개: ") and "301프레임" in one["toast"], one["toast"]
    every = _gif_export(store, tmp_path / "all", fail="wave,smile")
    assert every["note"] is None and list((tmp_path / "all" / "output").glob("*")) == []  # (no folder, no notice)
    assert every["toast"].startswith("GIF로 만들지 못해 건너뛴 모션 2개: "), every["toast"]


def test_a_gif_export_stops_at_a_refusal_that_is_not_the_motions_own(store, tmp_path):  # noqa: F811
    """The server answers 400 for more than a Lottie that cannot be a GIF (the export folder cannot be written...): that is
    no motion's fault and every motion would meet it, so the 내보내기 stops at the first, as a Lottie export does, and the
    toast says why."""
    said = "내보내기 폴더에 쓸 수 없습니다 (시스템 설정에서 허용하세요)"
    shown = _gif_export(store, tmp_path, fail="wave", error=said)
    assert shown["gifRequests"] == ["wave"], shown["gifRequests"]  # (smile was never asked)
    assert shown["note"] is None and list((tmp_path / "output").glob("*")) == []
    assert shown["toast"] == f"내보내지 못했습니다: {said}", shown["toast"]


def test_the_acting_tab_acts_a_sample_script(server, tmp_path):
    """액팅: a sample dialogue loads, the server acts it with the avatar (made on the spot), it plays and
    the line being said lights up."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_acting.js"), server,
                          json.dumps(SELECTIONS["face2"]), "news", str(tmp_path / "acting.png")],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert "진짜" in shown["loaded"]  # picking the sample in the list loaded it, no button
    assert shown["acted"] and not shown["msg"], shown["msg"]  # made, with no "n초 연기" note over the list
    assert shown["beats"] and {b[0] for b in shown["beats"]} == {"bot"}  # the character alone: no other side
    assert any("진짜" in b[1] for b in shown["beats"])
    assert shown["now"] >= 1 and re.fullmatch(r"\d+\.\d초", shown["label"])  # the whole play's length
    # no sample picked: 생성 off; made with the box's 생성, then 시작 <-> 중지 (red) plays the lines in turn
    assert shown["unpicked"] == {"picked": "", "gen": True, "start": True}
    # picked: its lines in the list at once (no script box), nothing at their end; 모두 생성 pressed, 생성 중; made,
    # the same lines with how each is acted
    pending = shown["pending"]
    assert pending["box"] and pending["lines"] and {e for _, e in pending["lines"]} == {""}
    assert shown["generating"] and set(shown["generating"]) == {"생성 중"}, shown["generating"]
    assert [t for t, _ in pending["lines"]] == [b[1] for b in shown["beats"]]  # split as the actor splits them
    assert all("%" in b[2] for b in shown["beats"])
    assert shown["need"]["start"] and not shown["ready"]["start"], (shown["need"], shown["ready"])
    assert shown["running"] == {"text": "중지", "stop": True} and shown["stopped"] == {"text": "시작", "stop": False}
    # the sentence being acted is under the character's feet in the preview: one of the list's, and nothing else
    box = shown["nowBox"]
    assert not box["hidden"] and box["inPreview"] and (box["said"] + box["come"]).strip()
    assert not box["acted"] and box["text"].strip() in [b[1].strip() for b in shown["beats"]], box
    assert not box["oldCaption"] and box["listFirst"] == "acting-check"  # the list alone: nothing above it but the check


@pytest.mark.parametrize("face", ["face2", "face3"])
def test_the_rig_tab_puts_a_pose_together(server, tmp_path, face):
    """리깅: the gaze joystick dragged, shape tiles, a mark, a posture with the heart, then played; the engine
    prototype (rig_engine.js) draws the held pose every frame as the controls move, the server makes ▶ 재생, and
    초기화 takes it all back. The 눈썹 tab only for a face with drawn brows (인상 2)."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig.js"), server, json.dumps(SELECTIONS[face]),
                          str(tmp_path)], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["live"]["during"] >= 5, shown["live"]
    assert ("brows" in shown["tabs"]) == (face == "face2") and "fx" in shown["tabs"]
    steps = {s["name"]: s for s in shown["steps"]}
    assert "실시간" in steps["gaze"]["status"] and steps["gaze"]["summary"][0].startswith("시선")
    assert shown["engine"]["frames"] > 30 and shown["engine"]["drawMs"] < 30  # drawn every frame, quickly
    assert {"눈꺼풀 일자 1", "일자 입 1"} <= set(steps["mouth"]["summary"])
    assert "전구" in steps["bulb"]["summary"]  # held by the engine (▶ 재생 plays it)
    assert {"오른팔 팔꿈치 140°", "손 위 하트"} <= set(steps["arms"]["summary"])
    # no Mix, a 각도 룰 tab: a preview of the elbow's range, the arm kept within it, the rules now back with a press
    assert "feel" not in shown["tabs"] and shown["tabs"][-3:] == ["rules", "outfit", "reflect"]
    # the menu in the work's order, the 리깅 테스트's groups: 팔·손 first, the face folded; ③ 입은 옷, the clothes shown
    menu = shown["menu"]
    assert menu["groups"] == ["움직임", "공통 규칙", "세부 조정", "점검·적용"] and menu["pressed"] == "arms" and menu["faceHidden"], menu
    assert menu["reflect"] == ["모션 조각", "엔진 기준 파일", "리깅 테스트 페이지"], menu
    pieces = menu["pieces"]  # (the motions never made are no save's to make: the fixture's avatar has most of them unmade)
    assert pieces["fresh"]["ok"] and "만든 적 없는 모션은 모션 탭에서" in pieces["fresh"]["text"], pieces
    assert not pieces["stale"]["ok"] and pieces["key"] in pieces["stale"]["text"], pieces
    assert pieces["stale"]["button"] == "다시 생성 (아이템 1개)", pieces
    # two items out of date in different motions: one press, a job each in turn, then said what is left
    assert pieces["two"] == "다시 생성 (아이템 2개)" and pieces["going"] == "생성 중… (1/2)", pieces
    assert sorted(pieces["jobs"]) == sorted([[[pieces["key"]], [pieces["name"]]], [[pieces["key2"]], [pieces["name2"]]]]), pieces
    assert "낡은 조각이 남았습니다" in pieces["left"], pieces
    assert menu["labels"] == ["아바타", "자세"] and len(set(menu["heights"])) == 1, menu
    assert menu["outfit"].startswith("입은 옷") and "프리뷰에 보이는 옷만" in menu["outfit"], menu
    clothes = {k: v for k, v in SELECTIONS[face].items() if k in ("setup", "top", "bottom", "shoes", "socks", "spitem")}
    worn = {f"{k}/{v}" for k, v in clothes.items()}
    assert worn <= set(menu["worn"]) and set(menu["rows"]) == worn, menu  # (the inner wear on the package, not a row)
    # 아바타 기본 의상: 편집's clothes off (the inner top and bottom, nothing else), its hair kept; off, as 편집 has them
    bare = shown["bare"]
    assert bare["on"] == {"top": "top_inner", "bottom": "bottom_inner", "setup": None, "shoes": None, "socks": None,
                          "hair": bare["before"]["hair"]}, bare
    assert bare["off"] == bare["before"] and bare["before"] != bare["on"], bare
    assert "오른팔 팔꿈치 100°" in steps["rules"]["summary"]
    ruled = shown["ruled"]
    assert "미리보기" in ruled["warn"] and ruled["reset"] and ruled["save"] and ruled["armMax"] == "100" and ruled["armMaxBack"] == "160"
    assert "legs" in shown["tabs"] and "어깨" in " ".join(shown["limits"])  # the joints' rules (joint_rules)
    assert shown["exclusive"]["on"]["disabled"] and "하트 눈" in shown["exclusive"]["on"]["title"]  # one in the pupils' place
    assert not shown["exclusive"]["off"]["disabled"]
    has_deco = "facedeco" in SELECTIONS[face]  # 볼 올림 moves the 볼 꾸미기 only
    assert shown["cheeks"]["disabled"] != has_deco and ("볼 꾸미기" in shown["cheeks"]["title"]) != has_deco
    limits = " ".join(shown["limits"])  # what this avatar cannot do, said under the tab
    assert ("볼 올림" in limits) != has_deco and ("눈썹" in limits) != (face == "face2") and "나선 눈" in limits
    assert "재생" in steps["play"]["status"]
    assert steps["reset"]["summary"] == ["쉬는 얼굴 (아무것도 켜지 않음)"]
    assert "재생" in steps["previewPlay"]["status"], steps["previewPlay"]
    # 모션: every motion of the avatar (the motion tab's), played whole and sized; the gestures' tiles gone elsewhere
    motions = menu["motions"]
    assert motions["label"].startswith("모션") and motions["groups"][:2] == ["동작", "감정"] and motions["sizeOff"], motions
    assert {"idle", "nod", "celebrate", "sway", "wave"} <= set(motions["tiles"]) and len(motions["tiles"]) >= 37, motions
    assert menu["motionSent"]["motion"] == "nod" and menu["motionSent"]["motion_size"] == 1 and menu["sizeOn"], menu
    assert menu["sizedSent"]["motion_size"] == 1.5 and "재생" in steps["motionSized"]["status"], menu
    assert "모션 끄덕임 (긍정) 1.5배" in steps["motionSized"]["summary"] and menu["after"] == 0, steps["motionSized"]


@pytest.mark.parametrize("face", ["face2", "face4"])
def test_the_rig_engine_draws_what_the_pipeline_draws(server, tmp_path, face):
    """The engine prototype (catalog/rig_engine.js), drawing the rig package in the browser, against the pipeline's
    picture of the same held pose (rig_pose -> live_compose -> lottie-web): the rest, the gaze and the head, the
    arms (skinned sleeves, the forearm's copies in front), shapes and a feeling (the channel tables)."""
    import numpy as np
    from PIL import Image
    import catalog_rig
    import checks
    import rig_pose
    from catalog_model import Catalog
    poses = {"rest": {}, "look": {"look": {"x": 0.8, "y": -0.6, "head": 0.6}, "face": {"head_tilt": 0.6}},
             "arms": {"arms": {"L": [4, 100], "R": [0, 150]}}, "face": {"face": {"smile": 1, "brow_sad": 0.8}},
             "fold_left": {"arms": {"L": [0, -140], "R": [0, 0]}},  # the screen-left arm in front (its own copies)
             "both": {"arms": {"L": [0, -115], "R": [0, 115]}},  # the right arm's copies over the left's
             "legs": {"legs": {"L": [15, -20], "R": [-10, 15]}},  # the hips and the knees, the trousers with them
             "feel": {"feel": {"unamused": 1}}}
    sel = SELECTIONS[face]
    subprocess.run(["node", str(ROOT / "tests" / "engine_render.js"), server, json.dumps(sel), json.dumps(poses),
                    str(tmp_path)], check=True, capture_output=True, text=True, cwd=ROOT)
    cat = Catalog()
    rigs, head_box = {}, catalog_rig.reference_head_box(cat)
    src = catalog_rig.rig_source(catalog_rig.shared_rigs(cat), "faceexpression", sel["faceexpression"])
    rigs[src] = catalog_rig.item_rig(cat, *src, head_box)
    for name, pose in poses.items():
        motion = rig_pose.pose_motion(rig_pose.clean({**pose, "mode": "hold"}), rigs[src][1].geometry["arms"]["R"])
        lottie, _ = catalog_rig.live_compose(cat, sel, motion, head_box, rigs)
        ref = checks.render(lottie, [0], scale=2)[0].astype(np.int16)
        im = Image.open(tmp_path / f"engine_{name}.png").convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        eng = np.asarray(bg, np.int16)
        off = (np.abs(ref - eng).max(axis=2) > 40).mean()
        assert off < 0.003, (name, off)  # all but a few edge pixels (the lids' limit is not in the engine yet)


def test_the_acting_tab_tries_another_face(server, tmp_path):
    """얼굴: 인상 3 in place of the avatar's face (인상 2 here), the rest and the coloring as they are (a face not
    made yet: 시작 stays off until the box's 모두 생성 makes it, tests/viewer_acting.js)."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_acting.js"), server,
                          json.dumps(SELECTIONS["face2"]), "news", str(tmp_path / "face3.png"), "-",
                          "faceexpression003-"], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["acted"] and not shown["msg"], shown["msg"]  # made, with no "n초 연기" note over the list
    assert shown["actedFace"] == "faceexpression003-" + SELECTIONS["face2"]["faceexpression"].rsplit("-", 1)[1]
    assert "인상 3" in shown["current"]


def test_the_acting_tab_starts_once_all_is_made(server, tmp_path):
    """An item not made yet (a hat none of the sets wears): the box says so and 시작 stays off; the box's 모두 생성
    makes it, and 시작 then acts."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_acting.js"), server,
                          json.dumps({**SELECTIONS["face2"], "headwear": "headwear001"}), "news",
                          str(tmp_path / "made.png")], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["made"] and shown["need"]["start"], shown["need"]  # 시작 off until made
    assert "생성이 필요한 아이템이 1개" in shown["need"]["text"] and "시작할 수" in shown["need"]["text"]
    assert shown["acted"] and not shown["msg"], shown["msg"]  # made, with no "n초 연기" note over the list


@pytest.fixture(scope="module")
def llm_server(store):  # noqa: F811
    """The studio with the on-device models (a stand-in: tests/fake_llm.py) for writing and tagging lines."""
    import fake_llm
    url, _, stop = fake_llm.start()
    yield from run_server(store, {"WRITER_URL": url, "ACTING_URL": url})
    stop()


def test_the_acting_tab_writes_new_lines_and_acts_them(llm_server, tmp_path):
    """새 대사: the on-device model writes a new dialogue on the sample's theme, the acting model tags it; it goes in
    the script and is acted."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_acting.js"), llm_server,
                          json.dumps(SELECTIONS["face2"]), "news", str(tmp_path / "write.png"), "write"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["script"].splitlines()[0] == "[태그만] [기쁨 0.7] [속마음:슬픔] 나 오늘 상 받았어!"
    # made, acted by the acting model (it tagged the lines: the tab says so), with no "n초 연기" note over the list
    assert shown["acted"] and shown["msg"] == "연기 분류 모델의 판정으로 연기했습니다", shown["msg"]
    assert any("대단하다" in b[1] for b in shown["beats"])


def test_without_the_writer_the_acting_tab_says_so(server):
    base = server.rsplit("/", 1)[0]
    req = urllib.request.Request(f"{base}/api/acting/write", data=b'{"sample": "news"}',
                                 headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 503 and "WRITER_URL" in json.loads(e.value.read())["error"]


def test_the_chat_room_acts_both_avatars(server, tmp_path):
    """채팅: a message from each side; both avatars play, and the message being said fills its bubble as it
    is said, from the start of the new message (the earlier one already said)."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat.js"), server, json.dumps(SELECTIONS["face2"]),
                          str(tmp_path / "chat.png")], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert "초 만에 만듦" in shown["msg"], shown["msg"]
    assert [c.split()[0] for c, *_ in shown["bubbles"]] == ["other", "me"]
    assert all(n > 0 for n in shown["players"])
    early, later = shown["early"], shown["later"]
    assert early["said"][0] == early["lengths"][0]  # played on from the new message: the first is said
    assert early["said"][1] < later["said"][1] <= later["lengths"][1]


def test_the_chat_api_classifies_and_times_both_avatars(server):
    """POST api/chat: each message labelled (the actor's rules here: no model), both avatars' Lottie, one timeline."""
    base = server.rsplit("/", 1)[0]
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face3"], "rate": 10,
            "messages": [{"who": "me", "text": "안녕!"}, {"who": "other", "text": "반가워 ㅋㅋ"}]}
    req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as res:
        got = json.loads(res.read())
    assert got["me"]["lottie"] and got["other"]["lottie"]
    assert got["me"]["lottie"]["op"] == got["other"]["lottie"]["op"]
    assert [(l["who"], l["label"]["source"]) for l in got["lines"]] == [("me", "rule"), ("other", "rule")]
    assert got["lines"][0]["t1"] <= got["lines"][1]["t0"] + 1e-9
    bad = urllib.request.Request(f"{base}/api/chat", data=b'{"me": {}, "other": {}, "messages": []}',
                                 headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(bad)
    assert e.value.code == 400


def test_the_chat_api_acts_a_direction_between_the_messages(server):
    """POST api/chat: a message that is a direction ({"who", "direct"}) is acted without words between the others,
    told with its times and never classified; one that is no direction is refused."""
    base = server.rsplit("/", 1)[0]
    direct = {"feel": {"name": "curious", "level": 0.8}, "gaze": {"to": ["up", "other"], "natural": False}}
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face3"], "rate": 10,
            "messages": [{"who": "other", "text": "안녕! 오늘 뭐 했어?"}, {"who": "me", "direct": direct},
                         {"who": "me", "text": "시험 봤어."}]}

    def post(messages):
        req = urllib.request.Request(f"{base}/api/chat", data=json.dumps({**body, "messages": messages}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as res:
            return json.loads(res.read())

    got = post(body["messages"])
    said, told, after = got["lines"]
    assert told["who"] == "me" and told["direct"] == direct and told["text"] == "" and told["label"] is None
    assert "chars" not in told and not told["blocked"]
    assert said["t1"] <= told["t0"] < told["t1"] <= after["t0"]
    assert got["me"]["lottie"]["op"] == got["other"]["lottie"]["op"]
    plain = post([body["messages"][0], body["messages"][2]])
    assert got["duration"] > plain["duration"] and [l["label"]["source"] for l in plain["lines"]] == ["rule", "rule"]
    # a chat of a direction alone
    alone = post([{"who": "other", "direct": {"gaze": {"to": ["left", "right"]}}}])
    assert alone["me"]["lottie"] and alone["lines"][0]["t0"] > 0
    for bad in ({"who": "me", "direct": {"feel": {"name": "nowhere"}}}, {"who": "me", "direct": "wave"},
                {"who": "me", "direct": {"gaze": {"to": ["up"]}}, "text": "안녕"}, {"who": "them", "direct": direct}):
        with pytest.raises(urllib.error.HTTPError) as e:
            post([body["messages"][0], bad])
        assert e.value.code == 400, bad
    with urllib.request.urlopen(f"{base}/api/chat/options") as res:
        options = json.loads(res.read())
    assert options["feelings"]["curious"] == "궁금함" and "neutral" not in options["feelings"]
    assert options["looks"]["up_left"] == "왼쪽위" and options["looks"]["other"] == "상대" and len(options["looks"]) == 10
    assert options["gestures"]["wave"] == "손흔들기" and set(options["gestures"]) == set(acting_gestures())
    assert options["marks"]["question"] and set(options["marks"]) == set(acting_marks())
    import acting
    assert options["heads"]["tilt"] == "갸웃" and set(options["heads"]) == set(acting.DIRECT_HEADS)
    assert options["places"] == {name: list(xy) for name, xy in acting.DIRECT_LOOKS.items()}
    assert set(options["places"]) == set(options["looks"]) - {"other"}
    assert options["presets"] == acting.DIRECT_PRESETS and options["groups"] == {"idle": "대기", "event": "이벤트", "motion": "모션"}
    # (a direction of the head alone is acted too)
    nod = post([body["messages"][0], {"who": "me", "direct": {"head": ["tilt", "nod"]}}])
    assert nod["lines"][1]["direct"] == {"head": ["tilt", "nod"]} and nod["lines"][1]["t1"] > nod["lines"][1]["t0"]


def test_the_chat_room_waits_once_the_chat_has_played(server):
    """채팅: a chat that has played through does not stop on its last frame (no breath, no blink: an avatar seemed to
    breathe once and freeze): both avatars wait, an animation of them waiting played again and again, till the next
    message, which is acted from itself."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat_idle.js"), server, json.dumps(SELECTIONS["face2"])],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["errors"] == [] and shown["playing"] is None
    idle = shown["idle"]
    assert 25 <= idle["duration"] <= 40 and "대기" in idle["msg"]
    assert all(b > a for a, b in zip(idle["seen"], idle["seen"][1:])) and idle["seen"][-1] - idle["seen"][0] > 1.5
    assert all(n > 0 for n in idle["players"]) and idle["interruptDisabled"] and idle["nowHidden"]
    assert idle["chat"]["said"] == idle["chat"]["lengths"]  # (the chat's messages stay said)
    assert shown["again"] < 2.0, "the waiting stopped at its end"
    after = shown["after"]
    assert after["idle"] is None and after["t0"] - 0.25 <= after["t"]


def test_the_chat_api_has_both_avatars_wait(server):
    """POST api/chat: a message that is a wait ({"wait": s}) is no message for that long: both avatars do idle
    presets by themselves, told with the wait's times; what is no wait is refused."""
    import acting
    base = server.rsplit("/", 1)[0]
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face3"], "rate": 10,
            "messages": [{"who": "other", "text": "안녕!"}, {"wait": 12}, {"who": "me", "text": "응, 안녕."}]}

    def post(messages):
        req = urllib.request.Request(f"{base}/api/chat", data=json.dumps({**body, "messages": messages}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as res:
            return json.loads(res.read())

    got = post(body["messages"])
    said, wait, after = got["lines"]
    assert wait["wait"] == 12.0 and wait["who"] is None and wait["label"] is None and "chars" not in wait
    assert wait["t1"] - wait["t0"] == pytest.approx(12.0) and said["t1"] <= wait["t0"] and wait["t1"] <= after["t0"]
    idle = {p["id"] for p in acting.DIRECT_PRESETS if p["group"] == "idle"}
    assert set(wait["idle"]) == {"me", "other"} and wait["idle"]["me"] != wait["idle"]["other"]
    assert all(wait["t0"] < at < wait["t1"] and name in idle for picks in wait["idle"].values() for at, name in picks)
    assert got["me"]["lottie"]["op"] == got["other"]["lottie"]["op"]
    alone = post([{"wait": 6}])  # (a chat that only waits)
    assert alone["me"]["lottie"] and alone["lines"][0]["t1"] - alone["lines"][0]["t0"] == pytest.approx(6.0)
    for bad in ({"wait": 0}, {"wait": "long"}, {"wait": 500}, {"wait": 5, "who": "me"}, {"wait": 5, "text": "안녕"}):
        with pytest.raises(urllib.error.HTTPError) as e:
            post([body["messages"][0], bad])
        assert e.value.code == 400, bad


def test_the_chat_api_tries_larger_looks_and_head_moves(server):
    """POST api/chat with "gains": the same chat acted with the eyes and the head going farther, to compare; told back
    as it was read, none by default, what is no gain refused."""
    base = server.rsplit("/", 1)[0]
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face3"], "rate": 10,
            "messages": [{"who": "other", "text": "안녕! 오늘 뭐 했어?"}, {"who": "me", "text": "시험 봤어."}]}

    def post(extra):
        req = urllib.request.Request(f"{base}/api/chat", data=json.dumps({**body, **extra}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as res:
            return json.loads(res.read())

    plain = post({})
    assert "gains" not in plain and "gains" not in post({"gains": {"gaze": 1, "head": 1}})
    big = post({"gains": {"gaze": 2, "head": 1.5, "follow": [0.35, 0.25]}})
    assert big["gains"] == {"gaze": 2.0, "head": 1.5, "follow": [0.35, 0.25]}
    assert big["duration"] == plain["duration"] and [l["t0"] for l in big["lines"]] == [l["t0"] for l in plain["lines"]]
    assert big["me"]["lottie"] != plain["me"]["lottie"], "the chat is drawn the same with larger looks"
    assert post({})["me"]["lottie"] == plain["me"]["lottie"], "the gains of one chat stay on the next"
    for bad in ({"gains": {"gaze": 9}}, {"gains": "big"}, {"gains": {"follow": [2, 0]}}):
        with pytest.raises(urllib.error.HTTPError) as e:
            post(bad)
        assert e.value.code == 400, bad


def test_the_chat_room_puts_a_direction_in(server):
    """채팅 「연기 지시」: a feeling and where to look put together under 직접 만들기 (the places pressed on the pad, in
    order) go in as a row of the chat (not a bubble), are acted without words, and a message after it is said once
    it is over. A preset loaded there goes in as changed; a preset's chip goes in at once."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat_direct.js"), server, json.dumps(SELECTIONS["face2"])],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["errors"] == []
    assert shown["empty"] == 0, "a direction of nothing was put in"
    drafted = shown["drafted"]
    assert drafted["seq"] == ["1 위", "2 (0.4, -0.2)", "3 상대"]  # (상대 is no place on the pad)
    assert drafted["spots"] == ["1", "2"] and drafted["chatWho"] == "me"  # (one side, in both pickers)
    assert drafted["preview"].startswith("넣을 것: ") and "궁금함 0.8" in drafted["preview"]
    alone = shown["alone"]
    assert not alone["need"], alone["need"]
    assert alone["sent"] == {"who": "me", "direct": {"feel": {"name": "curious", "level": 0.8},
                                                      "gaze": {"to": ["up", [0.4, -0.2], "other"], "order": "listed",
                                                               "natural": True, "repeat": False}}}
    (cls, text, has_time), = alone["rows"]
    assert "direct" in cls.split() and "me" in cls.split() and has_time
    assert "연기 지시" in text and "궁금함" in text and "위" in text and "상대" in text
    assert alone["gaze"] == 0, "the places stay picked after the direction went in"
    assert alone["chat"]["said"] == [0] and alone["chat"]["lengths"] == [0]  # (a chat of no message plays)
    assert shown["removed"] == {"seq": ["1 오른쪽"], "rows": 1}
    # a preset fills 직접 만들기 (the picker itself goes back: what is there is what goes in), and what was changed
    # there is what is put in
    import acting
    count = lambda group: sum(p["group"] == group for p in acting.DIRECT_PRESETS)  # noqa: E731
    assert shown["groups"] == [["대기", count("idle")], ["이벤트", count("event")], ["모션", count("motion")]]
    assert shown["filled"] == {"gaze": ["1 상대"], "head": ["1 갸웃"], "each": "1.8", "random": False, "natural": True,
                               "repeat": False, "hold": "0.2", "feel": "", "picked": ""}
    preset = shown["preset"]
    assert not preset["need"], preset["need"]
    assert preset["sent"] == {"who": "me", "direct": {"gaze": {"to": ["other"], "order": "listed", "natural": True,
                                                                "repeat": False, "each": 1.8},
                                                       "head": ["tilt", "nod"]}}
    assert "머리 갸웃 → 끄덕임" in preset["row"] and "시선 상대" in preset["row"]
    played = shown["played"]
    direction, _, message = played["starts"]
    assert direction < message and direction - 0.25 <= played["t"] < message
    assert len(played["now"]) == 1 and "direct" in played["now"][0].split() and played["nowHidden"]
    assert all(n > 0 for n in played["players"])
    # the head's moves larger, then the head following the eyes farther: the same chat made again each time
    assert shown["before"] is None
    assert shown["gains"] == {"now": {"head": 1.5, "follow": [0.35, 0.25]}, "rows": 3}
    # 대기 넣기: a row of the wait, with what each avatar did by itself, played from it
    waited = shown["waited"]
    assert not waited["need"], waited["need"]
    assert "wait" in waited["cls"].split() and waited["text"].startswith("대기 12초")
    assert len(waited["did"]) == 2 and waited["did"][0].startswith(("나 · ", "상대 · ")) and "초 " in waited["did"][0]
    assert waited["did"][0].split(" · ", 1)[1] != waited["did"][1].split(" · ", 1)[1]  # (each its own)
    assert waited["t0"] - 0.25 <= waited["t"] < waited["t0"] + 12 and waited["nowHidden"]
    assert waited["said"] == waited["lengths"] == 4
    # a preset's chip: in at once as it is, to the side picked (after the message: the turn passed to 나)
    chip = shown["chip"]
    assert not chip["need"], chip["need"]
    assert chip["sent"] == {"who": "me", "direct": {"head": ["bow"]}} and "머리 꾸벅" in chip["row"]


def acting_gestures():
    """What a direction may name as its gesture: a tag's, or an emotion motion played whole."""
    import acting
    return set(acting.DIRECT_GESTURES)


def acting_marks():
    import acting
    return set(acting.MARK_CLIPS)


def test_the_chat_api_interrupts_the_acting(server):
    """POST api/chat with interruptAt: the chat up to there, the blend into waiting, then waiting; the lines keep
    their times. A time that is no time of the chat is refused."""
    import acting
    import chat_interrupt
    base = server.rsplit("/", 1)[0]
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face3"], "rate": 10,
            "messages": [{"who": "me", "text": "안녕! 오늘 정말 기분 좋아. 시험도 끝났어."},
                         {"who": "other", "text": "반가워 ㅋㅋ"}]}

    def post(extra):
        req = urllib.request.Request(f"{base}/api/chat", data=json.dumps({**body, **extra}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as res:
            return json.loads(res.read())

    whole = post({})
    assert "interrupted" not in whole
    at = round(whole["lines"][0]["t0"] + 1.0, 2)
    fps = whole["me"]["lottie"]["fr"]
    blend = acting.INTERRUPT_BLEND
    started = time.time()
    got = post({"interruptAt": at})
    print(f"the interrupted clip took {time.time() - started:.2f} s to make")
    # only the moments around the cut are baked: a second of the acting, the blend, the waiting (the wait for it does
    # not grow with the chat); "from" is where the clip begins on the chat's clock, "duration" where it ends
    start = chat_interrupt.clip_start(at, chat_interrupt.LEAD, fps)
    assert start > 0
    assert got["interrupted"] == {"at": at, "blend": blend, "from": start / fps}
    assert got["duration"] == pytest.approx(at + blend + chat_interrupt.IDLE, abs=1 / fps)
    clip = got["me"]["lottie"]["op"]
    assert clip == got["other"]["lottie"]["op"]
    assert clip / fps == pytest.approx(chat_interrupt.LEAD + blend + chat_interrupt.IDLE, abs=2 / fps)
    assert [(l["t0"], l["t1"], l["chars"]) for l in got["lines"]] == [(l["t0"], l["t1"], l["chars"]) for l in whole["lines"]]
    # drawn: no pop and no jump from before the cut to after the blend (pipeline/checks.py, as the studio's 점검)
    import checks
    cut = round(at * fps) - start
    around = list(range(max(0, cut - 8), cut + round(blend * fps) + 20))
    for who in ("me", "other"):
        found = checks.frame_issues(checks.render(got[who]["lottie"], around), fps)
        assert not found, f"{who}: {[{k: v for k, v in i.items() if k != 'picture'} for i in found]}"
    # another length of the blend, to compare
    longer = post({"interruptAt": at, "interruptBlend": 0.6})
    assert longer["interrupted"] == {"at": at, "blend": 0.6, "from": start / fps}
    assert longer["me"]["lottie"]["op"] - clip == pytest.approx((0.6 - blend) * fps, abs=1)
    for bad in ({"interruptAt": "soon"}, {"interruptAt": True}, {"interruptAt": -1}, {"interruptAt": 1e6},
                {"interruptAt": at, "interruptBlend": 0}, {"interruptAt": at, "interruptBlend": "long"},
                {"interruptAt": at, "interruptBlend": 11}):
        with pytest.raises(urllib.error.HTTPError) as e:
            post(bad)
        assert e.value.code == 400, bad


DIRECTED = [
    ("a feeling with its gesture", {"feel": {"name": "think", "level": 0.9}, "hold": 2.0}),
    ("a look around, natural", {"gaze": {"to": ["up", "left", "other", "down_right"], "each": 0.8}}),
    ("a look around, as given", {"gaze": {"to": ["left", "right", "up"], "each": 0.6, "natural": False}}),
    ("a feeling and a look", {"feel": {"name": "love", "level": 1.0}, "gaze": {"to": ["other", "up_left"]}, "hold": 3.0}),
    ("spirals for eyes", {"feel": {"name": "dizzy", "level": 0.9}}),
    ("then its avatar speaks", {"feel": {"name": "joy", "level": 0.9}}),
    ("the head's moves", {"head": ["tilt_left", "nod", "shake", "bow"]}),
    # (presets of catalog/direction_presets.json: a look far to a side, a look with a tilt, a look and two moves)
    ("idle_look_far", {"gaze": {"to": [[0.9, -0.1], [-0.9, -0.1]], "each": 2.2, "order": "random"}, "hold": 2.5}),
    ("idle_tilt_at_other", {"gaze": {"to": ["other"], "each": 1.8}, "head": ["tilt"]}),
    ("idle_look_then_nod", {"gaze": {"to": ["left", "right"], "each": 0.8}, "head": ["tilt", "nod"]}),
]


def test_the_presets_drawn_are_the_presets():
    import acting
    by_id = {p["id"]: p["direct"] for p in acting.DIRECT_PRESETS}
    assert all(by_id[what] == direct for what, direct in DIRECTED if what in by_id)
    assert sum(what in by_id for what, _ in DIRECTED) == 3


@pytest.mark.parametrize("what, direct", DIRECTED, ids=[w for w, _ in DIRECTED])
def test_a_direction_is_drawn_without_a_pop_or_a_jump(store, catalog, head_box, what, direct):  # noqa: F811
    """A direction as drawn (pipeline/checks.py, as the studio's 점검): from a message, through the direction, into
    the next message (the other avatar's, or its own: said sadly after a glad direction)."""
    import acting
    import checks
    after = {"who": "me", "text": "시험 망했어. 진짜 속상해.", "emotion": "sad", "intensity": 0.8} \
        if what == "then its avatar speaks" else {"who": "other", "text": "그래."}
    chat = {"lines": [{"who": "other", "text": "안녕!"}, {"who": "me", "direct": direct}, after],
            "rate": None, "at_once": False}
    motion, perf = acting.chat_motions(chat)["me"]
    told = next(l for l in perf.lines if l.get("direct"))
    lottie, missing = catalog_rig.live_compose(catalog, SELECTIONS["face2"], motion, head_box, {})
    assert not missing
    fps = lottie["fr"]
    until = perf.lines[-1]["t1"] if after["who"] == "me" else told["t1"] + 0.5
    frames = list(range(max(0, round(told["t0"] * fps) - 10), min(lottie["op"], round(until * fps))))
    found = checks.frame_issues(checks.render(lottie, frames), fps)
    assert not found, [{k: v for k, v in i.items() if k != "picture"} | {"frame": frames[i["frame"]]} for i in found]


@pytest.mark.parametrize("who", ["me", "other"])
def test_a_wait_is_drawn_without_a_pop_or_a_jump(store, catalog, head_box, who):  # noqa: F811
    """Both avatars waiting, each doing idle presets by itself and blinking more often, as drawn (pipeline/checks.py):
    from a message, through 14 s of waiting, into the next message."""
    import acting
    import checks
    chat = {"lines": [{"who": "other", "text": "안녕!"}, {"wait": 14}, {"who": "me", "text": "응, 안녕."}],
            "rate": None, "at_once": False}
    motion, perf = acting.chat_motions(chat)[who]
    wait = next(l for l in perf.lines if l.get("wait"))
    assert len(wait["idle"]) >= 2
    lottie, missing = catalog_rig.live_compose(catalog, SELECTIONS["face2"], motion, head_box, {})
    assert not missing
    fps = lottie["fr"]
    frames = list(range(max(0, round(wait["t0"] * fps) - 10), min(lottie["op"], round(wait["t1"] * fps) + 20)))
    found = [{k: v for k, v in i.items() if k != "picture"} | {"frame": frames[i["frame"]],
                                                                "moved": what_moved(motion, frames[i["frame"]])}
             for i in checks.frame_issues(checks.render(lottie, frames), fps)]
    # An avatar that waits is so still that the lids shutting are a "jump" to the checks (the frames around a jump
    # must change six times less: while it acts they do not). A blink is no jump: as long as any, the lids going half
    # way and then shut. What is left must be none
    blink = lambda i: i["kind"] == "jump" and all(n.startswith(("shape lids.", "shape eye_pupil.")) for n in list(i["moved"])[:2])  # noqa: E731
    assert [i for i in found if blink(i)], "no blink was seen while it waited (is the avatar that still?)"
    assert not [i for i in found if not blink(i)], [i for i in found if not blink(i)]
    # ...and where the studio joins them, nothing is seen: the chat's last frame and the first and the last frame of
    # a wait alone (played again and again once a chat has played through) are drawn as the same picture
    alone, _ = acting.chat_motions({"lines": [{"wait": 30}], "rate": None, "at_once": False})[who]
    waiting, _ = catalog_rig.live_compose(catalog, SELECTIONS["face2"], alone, head_box, {})
    # (a player shows frames 0 to op - 1, and a motion is back at rest on frame op: the frame that the next
    # animation's first stands for)
    end, = checks.render(checks._through_end(lottie), [lottie["op"]])
    first, = checks.render(waiting, [0])
    last, = checks.render(checks._through_end(waiting), [waiting["op"]])
    # (all three the rest pose. Drawn, they are 100 to 300 px apart along an outfit's seams: as much as two frames of
    # an avatar breathing differ, and under the least the checks call a jump)
    for what, a, b, limit in (("the waiting's end and its start", last, first, checks.JUMP_PX),
                              ("the chat's end and the waiting's start", end, first, checks.JUMP_PX)):
        apart = checks.changed(a, b)
        assert int(apart.sum()) <= limit, \
            f"{what}: {int(apart.sum())} px apart, within {checks._box(apart)}; the chat's last frames move {what_moved(motion, motion.frames)}"


def what_moved(motion, f, most=6):
    """The values of a motion that change most from frame f - 1 to f: {name: (before, after)} (what a pop or a jump
    the checks found at f is made of)."""
    from chat_interrupt import frames_of
    from test_chat_interrupt import flat
    a, b = (flat(x) for x in frames_of(motion, [f - 1, f]))
    names = sorted(a.keys() | b.keys(), key=lambda n: -abs(a.get(n, 0.0) - b.get(n, 0.0)))[:most]
    return {n: (round(a.get(n, 0.0), 3), round(b.get(n, 0.0), 3)) for n in names if abs(a.get(n, 0.0) - b.get(n, 0.0)) > 1e-6}


@pytest.mark.parametrize("at, who", [(1.6, "other"), (4.5, "me"), (7.5, "other")])
def test_an_interrupted_chat_is_drawn_without_a_pop_or_a_jump(store, catalog, head_box, at, who):  # noqa: F811
    """The going over to waiting as drawn (pipeline/checks.py, as the studio's 점검), interrupted while an arm is
    raised in a gesture, while a line is said, and while an eye effect is on."""
    import acting
    import chat_interrupt
    import checks
    from test_chat_interrupt import CHAT
    motion, _ = chat_interrupt.interrupted(CHAT, at)[who]
    lottie, missing = catalog_rig.live_compose(catalog, SELECTIONS["face2"], motion, head_box, {})
    assert not missing
    fps = lottie["fr"]
    cut = round(at * fps)
    around = list(range(max(0, cut - 8), cut + round(acting.INTERRUPT_BLEND * fps) + 20))
    found = checks.frame_issues(checks.render(lottie, around), fps)
    assert not found, [{k: v for k, v in i.items() if k != "picture"} | {"frame": around[i["frame"]]} for i in found]


def test_the_chat_room_interrupts_the_acting(server):
    """채팅 「중단」: the acting stops where it is; the moments around the cut (a second of the acting, the going over
    to waiting, the waiting) are then shown again and again, the page saying which of them is on. Another length of
    the blend makes the same moment again; 재생 plays the whole chat."""
    import acting
    import chat_interrupt
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat_interrupt.js"), server, json.dumps(SELECTIONS["face2"])],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["disabledBefore"], "중단 can be pressed with nothing playing"
    cut = shown["interrupted"]
    assert cut, shown["need"]
    at, blend, first, end = cut["at"], cut["blend"], cut["from"], cut["duration"]
    assert 1.8 < at < 3.2 and blend == acting.INTERRUPT_BLEND
    assert first == pytest.approx(at - chat_interrupt.LEAD, abs=1 / 30)  # from a second before the cut
    assert end == pytest.approx(at + blend + chat_interrupt.IDLE, abs=1 / 30)
    seen = shown["seen"]
    assert all(first - 0.01 <= s["t"] <= end + 0.01 for s in seen), "played outside the moments around the cut"
    # which moment is on, as the page says it
    for s in seen:
        want = "연기 중" if s["t"] < at else "넘어가는 중" if s["t"] < at + blend else "대기"
        assert s["phase"] == want, s
    assert {s["phase"] for s in seen} == {"연기 중", "넘어가는 중", "대기"}
    # again and again: after the waiting the clip is back before the cut
    back = [i for i, (a, b) in enumerate(zip(seen, seen[1:])) if b["t"] < a["t"] - 1.0]
    assert back and seen[back[0]]["t"] > at + blend and seen[back[0] + 1]["t"] < at, "the clip did not begin again"
    # from the cut on every message is shown whole and none is being said; before it the first is still being said
    assert not [s for s in seen if s["t"] >= at and not (s["whole"] and s["nowHidden"])]
    before = [s for s in seen if shown["saidFrom"] + 0.05 < s["t"] < at - 0.05]
    assert before and not [s for s in before if s["whole"] or s["nowHidden"]]
    assert not [s for s in seen if not s["interruptDisabled"]]  # (재생 first, to interrupt at another moment)
    # another length of the blend: the same moment, made again
    longer = shown["longer"]
    assert longer and longer["at"] == at and longer["blend"] == 0.6 and longer["from"] == first
    assert longer["duration"] == pytest.approx(at + 0.6 + chat_interrupt.IDLE, abs=1 / 30)
    # 재생: from the start, the whole chat, the note of the interrupt gone
    assert shown["whole"]["t"] < 1.0 and not shown["whole"]["cut"] and "중단" not in shown["whole"]["msg"]
    # a message sent after an interrupt: played from that message (not from where the interrupted clip stood, which
    # is the middle of a line in the chat acted whole again)
    resumed = shown["resumed"]
    assert not resumed["cut"] and resumed["t"] >= resumed["t0"] - 0.25, resumed


@pytest.fixture(scope="module")
def v2_server(store):  # noqa: F811
    """The studio with the acting model (format v2; a stand-in: tests/fake_llm.py)."""
    import fake_llm
    url, _, stop = fake_llm.start()
    yield from run_server(store, {"ACTING_URL": url, "ACTING_FORMAT": "v2"})
    stop()


def test_the_chat_room_acts_the_acting_classifier_sentence_by_sentence(v2_server, tmp_path):
    """v2: each sentence as the model says (the first glad and waving; the next sad, its unsure cheer not done),
    and under the bubble what the model said, what was acted and what the word rules would have done."""
    base = v2_server.rsplit("/", 1)[0]
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face2"],
            "messages": [{"who": "me", "text": "안녕! 나 생일 까먹었어."}]}
    req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as res:
        line = json.loads(res.read())["lines"][0]
    assert line["label"]["format"] == "v2"
    # (the budget: "안녕!" too brief for a face of its own, the gladness passes over the sad face, the wave played)
    assert [(a["emotion"], a["glance"], a["gesture"]) for a in line["acted"]] == [("sad", "joy", "wave"),
                                                                              ("sad", None, None)]
    assert line["ruled"] == ["wave", "celebrate"]  # "생일": the word rule would have celebrated
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat.js"), v2_server, json.dumps(SELECTIONS["face2"]),
                          str(tmp_path / "chat_v2.png")], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    labels = json.loads(out)["bubbles"][1][2]
    assert labels[0].startswith("모델 · ①기쁨 2 손흔들기 · ②슬픔 2 (축하? 0.30: 안 함)"), labels
    # (under the model's: the recipe each sentence was matched to, then what was acted of it)
    assert labels[1].startswith("레시피 · ①") and labels[2].startswith("연기 · ①") and "단어 규칙이었다면" in labels[3], labels


@pytest.fixture(scope="module")
def v6_server(store):  # noqa: F811
    """The studio with the acting model in format v6 (a stand-in: tests/fake_llm.py; one gesture kept, one not)."""
    import fake_llm
    url, _, stop = fake_llm.start()
    yield from run_server(store, {"ACTING_URL": url, "ACTING_FORMAT": "v6"})
    stop()


def test_the_chat_room_acts_the_v6_gestures_it_keeps(v6_server, tmp_path):
    """v6: the first sentence's wave (how sure: 0.30, no threshold) is played; the second's hand on the chest with a
    loving face is left out (CUE_SKIP_FACES), and the bubble says both."""
    base = v6_server.rsplit("/", 1)[0]
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face2"],
            "messages": [{"who": "me", "text": "안녕! 나 생일 까먹었어."}]}
    req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as res:
        line = json.loads(res.read())["lines"][0]
    assert line["label"]["format"] == "v6" and [b["cue_kept"] for b in line["label"]["beats"]] == ["wave", "none"]
    gestures = [a["gesture"] for a in line["acted"]]
    assert "wave" in gestures and "chest" not in gestures, gestures
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat.js"), v6_server, json.dumps(SELECTIONS["face2"]),
                          str(tmp_path / "chat_v6.png")], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    labels = json.loads(out)["bubbles"][1][2]
    assert labels[0].startswith("모델 · ①"), labels
    assert "손흔들기 (0.30)" in labels[0] and "(가슴에손: 안 씀)" in labels[0], labels


def test_the_chat_room_plays_a_sample_conversation(server, tmp_path):
    """샘플 대화: picking one shows what to look for and plays the whole conversation from the start."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat_sample.js"), server, json.dumps(SELECTIONS["face2"]),
                          "negation", str(tmp_path / "sample.png")], check=True, capture_output=True, text=True,
                         cwd=ROOT).stdout
    shown = json.loads(out)
    assert "뜻이 반대" in shown["note"] and "초 만에 만듦" in shown["msg"], shown["msg"]
    assert [b[0] for b in shown["bubbles"]] == ["other", "me", "other", "me"]
    assert shown["chat"]["t"] < 5 and shown["chat"]["said"][0] > 0  # from the start: the first message being said
    # the line being said under the speaker's (상대) feet, marked in the log
    assert shown["now"].startswith("오늘 무슨 날") and shown["nowIn"] == "chat-av-other" and shown["marked"] == ["0"]


def test_the_chat_room_makes_both_avatars_on_entering(server):
    """POST api/chat/prepare (the 채팅 tab on entering): an item not made yet (a hair here) is made, its look and
    the talk, so the chat draws the whole avatar, not the face alone."""
    base = server.rsplit("/", 1)[0]
    other = {**SELECTIONS["face2"], "hair": "hair011"}
    post = lambda path, body: json.loads(urllib.request.urlopen(urllib.request.Request(  # noqa: E731
        f"{base}/{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}),
        timeout=600).read())
    got = post("api/chat/prepare", {"me": SELECTIONS["face2"], "other": other})
    assert "hair/hair011" in got["made"] and not got["missing"]
    assert post("api/chat/prepare", {"me": SELECTIONS["face2"], "other": other}) == {"made": [], "missing": []}
    chat = post("api/chat", {"me": SELECTIONS["face2"], "other": other, "messages": [{"who": "other", "text": "안녕"}]})
    assert not chat["other"]["missing"]


def test_the_page_and_its_data_are_never_cached(server):
    """A new sample dialogue shows on the next visit: the page and its JSON come with no-store (a browser
    kept the old sample list without it)."""
    base = server.rsplit("/", 1)[0]
    for path in ("viewer.html", "acting_samples.json", "api/manifest"):
        with urllib.request.urlopen(f"{base}/{path}") as res:
            assert res.headers.get("Cache-Control") == "no-store", path


def test_the_acting_tab_streams_an_answer_in(server, tmp_path):
    """스트리밍: the answer comes in a few characters at a time; the caption shows what has come in and, of
    it, what has been said (never more than has come in)."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_acting.js"), server,
                          json.dumps(SELECTIONS["face2"]), "news", str(tmp_path / "stream.png"), "stream"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    cap = json.loads(out)["caption"]
    assert cap and cap["said"] <= cap["arrived"] <= cap["length"]
    assert cap["arrived"] < cap["length"]  # 2.5 s in at 6 characters a second: still coming in


def test_the_selection_core_gives_the_results_it_gave_before_it_moved(server):
    """The studio's selection · rules · palette calculations (catalog/studio/avatar-core.js, which the release viewer
    page loads too) give, in the page, what they gave in avatar.js before they moved: resolveAvatar,
    effectiveSelection and disableState of every SELECTIONS entry, defaultSelection(), and applySelection of the
    default with one item swapped in (tests/fixtures/viewer_core_expected.json, written by tests/viewer_core.js)."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_core.js"), server, json.dumps(SELECTIONS)],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    expected = json.loads((ROOT / "tests" / "fixtures" / "viewer_core_expected.json").read_text())
    got = json.loads(out)
    assert got.keys() == expected.keys()
    for key in expected:
        assert got[key] == expected[key], key
