"""The maker's page logic (catalog/studio/create.js) in node, the rest of the studio stood in for
(tests/viewer_create_logic.js): no browser and no server."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def run(scenario, *args):
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_create_logic.js"), scenario, *args],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_a_poll_that_fails_once_does_not_lose_the_make():
    """The server goes on making (and has paid for) the motion: a poll lost on the way is asked again."""
    out = run("poll-retry")
    assert out["drafts"] == 1 and out["failure"] is None and out["job"] is None and out["polls"] == 3, out


def test_polls_that_keep_failing_fail_the_make_after_the_retries():
    out = run("poll-give-up")
    assert out["drafts"] == 0 and out["polls"] == 4, out  # (the first and three more)
    assert "진행 상태를 받지 못했습니다" in out["failure"]["message"], out


def test_a_make_sends_its_style_and_the_draft_it_goes_on_from():
    """Going on from a draft sends fromDraft with that draft's own base (the server ignores a base sent with it
    all the same); the style goes with every make; no images key without an image."""
    got = run("body")["bodies"]
    assert got[0] == {"request": "더 천천히", "style": "new", "fromDraft": "abc", "base": "angry"}, got
    assert got[1] == {"request": "불꽃", "style": "new", "base": "sad"}, got
    assert got[2] == {"request": "불꽃", "style": "reuse", "base": None,
                      "images": [{"mediaType": "image/png", "data": "AAA"}, {"mediaType": "image/jpeg", "data": "BBB"}]}, got
    assert got[3] == {"request": "불꽃", "style": "reuse", "base": None}, got  # (no style given: the default way)
    assert got[4] == {"request": "처음부터", "style": "reuse", "fromDraft": "abc", "base": None}, got


def test_picked_or_dropped_files_attach_up_to_three_images_and_say_why_the_rest_did_not():
    out = run("images")
    assert out["names"] == ["a.png", "d.webp", "e.gif"], out  # (a bmp and a file over 5 MB left out, f.jpg the 4th)
    assert out["first"] == {"mediaType": "image/png", "data": "QUJD"}, out
    said = " ".join(out["toasts"])
    assert "PNG·JPEG·WebP·GIF" in said and "5MB" in said and "3장까지" in said and len(out["toasts"]) == 1, out
    assert out["button"] == {"text": "＋ 이미지 (3/3)", "disabled": True, "drop": "3장을 모두 붙였습니다"}, out
    assert out["after"] == {"text": "＋ 이미지 (2/3)", "disabled": False, "drop": "여기에 이미지를 끌어다 놓기"}, out


def test_the_maker_takes_dropped_files_and_picks_several():
    """Dropping files on the request column attaches them (the whole maker keeps a dropped file from opening in the
    tab); the file picker takes several at once."""
    root = Path(__file__).resolve().parent.parent / "catalog"
    js, html = (root / "studio" / "create.js").read_text(), (root / "viewer.html").read_text()
    assert 'addEventListener("drop"' in js and 'addEventListener("dragover"' in js and "e.preventDefault()" in js
    assert 'id="create-image-file" accept="image/png,image/jpeg,image/webp,image/gif" multiple' in html
    assert ".create-col.dropping" in html
    # (the area beside ＋ 이미지 that says where to drop, and picks files too when pressed)
    assert re.search(r'id="btn-create-image"[^>]*>[^<]*</button>\s*<input[^>]*id="create-image-file"[^>]*>\s*'
                     r'<div class="create-drop" id="create-drop"', html)
    assert '$("create-drop").onclick' in js


def test_the_images_a_make_was_sent_with_are_taken_off_when_its_draft_comes():
    out = run("images-after-make")
    assert out["failed"] == ["a.png", "b.png"], out  # (the make failed: kept, to try again)
    assert out["sent"] == 2 and out["done"]["drafts"] == 1, out
    assert out["done"]["names"] == ["c.png"] and out["done"]["button"] == "＋ 이미지 (1/3)", out  # (attached meanwhile: stays)


def test_a_new_graphic_is_an_image_never_markup():
    """The studio's svg is shown as an <img> data URL; the AI's words (a name, an anchor) are escaped."""
    out = run("graphic")
    html = out["html"]
    assert 'src="data:image/svg+xml;charset=utf-8,%3Csvg%2F%3E"' in html, html
    assert "<svg" not in html and "flame" in html and "머리 위" in html, html
    evil = out["evil"]
    assert "<img src=x" not in evil and "<svg" not in evil and "&lt;img src=x" in evil, evil
    assert evil.count("<b>") == 1 and "&lt;b&gt;" in evil, evil  # (only the card's own bold name)
    assert evil.count("<img") == 1, evil  # (only the card's own picture)
    for card, name in zip(out["anchors"], ["기호 자리", "이마", "머리 위", "왼쪽 볼", "오른쪽 볼"]):
        assert name in card, (name, card)


def test_the_history_shows_the_way_and_the_draft_a_draft_went_on_from():
    html = run("history")["html"]
    tags = re.findall(r'<span class="create-tag"[^>]*>([^<]+)</span>', html)
    assert tags == ["새로 추가", "v1에서", "활용 우선"], tags  # (newest first; the draft kept before styles has none)
    for v in (1, 2, 3):
        assert f'data-continue="{v}"' in html, html
    assert html.count("이어서 고치기") == 3, html


def test_going_on_from_a_draft_fixes_the_base_and_clears_after_the_make():
    out = run("continue")
    assert out["start"] == {"chip": {"hidden": True, "text": ""}, "base": {"value": "sad", "disabled": False}}, out
    assert out["continuing"] == {"chip": {"hidden": False, "text": "v1을 이어서 고치는 중"},
                                 "base": {"value": "angry", "disabled": True}}, out
    assert out["posts"] == [{"request": "더 천천히", "style": "new", "fromDraft": "d1", "base": "angry"}], out
    # sent: the chip is gone and the base box is the designer's again, with what they had chosen
    assert out["afterSend"] == out["afterJob"] == out["start"], out
    assert out["drafts"][2] == {"v": 3, "style": "new", "from": "d1", "base": "angry"}, out
    # a draft made from nothing is gone on from from nothing; ✕ gives the box back
    assert out["scratch"] == {"chip": {"hidden": False, "text": "v2를 이어서 고치는 중"},
                              "base": {"value": "", "disabled": True}}, out
    assert out["cancelled"] == out["start"], out
    assert out["backToV1"] == {"chip": {"hidden": True, "text": ""}, "base": {"value": "angry", "disabled": False}}, out


def test_a_make_the_server_refuses_keeps_the_draft_being_continued():
    """Nothing was made: the chip and the fixed base stay, so pressing 만들기 again goes on from the same draft."""
    out = run("continue-fail")
    assert len(out["posts"]) == 1 and out["posts"][0]["fromDraft"] == "d1", out
    assert out["afterSend"] == out["continuing"] == {"chip": {"hidden": False, "text": "v1을 이어서 고치는 중"},
                                                     "base": {"value": "angry", "disabled": True}}, out
    assert out["toasts"] == ["다른 만들기가 돌고 있습니다"], out
    assert out["drafts"] == [{"v": 1, "style": "reuse", "from": None, "base": "angry"},
                             {"v": 2, "style": "reuse", "from": None, "base": None}], out
    assert out["cancelled"] == out["start"], out  # (✕ still gives the box back, to what was chosen before)


def test_going_on_from_one_draft_to_another_keeps_what_the_designer_chose_and_a_gone_base_shows_its_name():
    out = run("continue-switch")
    base_list = [["", ""], ["sad", "sad"], ["angry", "angry"]]
    steps = out["steps"]
    # v1 -> v2 -> v3 -> v1 with no ✕ between: each fixes the box to its own base, and the chip names it
    assert [s["chip"] for s in steps] == ["v1을 이어서 고치는 중", "v2를 이어서 고치는 중", "v3을 이어서 고치는 중",
                                         "v1을 이어서 고치는 중"], steps
    assert [s["base"] for s in steps] == ["angry", "", "vanished", "angry"], steps
    assert all(s["disabled"] and not s["hidden"] for s in steps), steps
    assert steps[0]["options"] == steps[1]["options"] == steps[3]["options"] == base_list, steps
    # v3's base is no longer in the list: its name is a temporary option, so the box is not blank; gone with the draft
    assert steps[2]["options"] == base_list + [["vanished", "vanished (모션 목록에 없음)"]], steps
    # ✕ after all of it: the box is what the designer chose before the first one, not a draft's base
    assert out["cleared"] == {"chip": "", "hidden": True, "base": "sad", "disabled": False, "options": base_list}, out
    assert out["backToV1"]["options"] == base_list and out["backToV1"]["disabled"] is False, out


def test_back_to_v1_shows_a_gone_base_by_its_name():
    """「v1로 되돌리기」 puts v1's base in the box as going on from a draft does: a base no longer in the list is its
    name (a temporary option), not a blank box that would silently make from nothing."""
    out = run("v1-gone")
    base_list = [["", ""], ["sad", "sad"], ["angry", "angry"]]
    gone = base_list + [["vanished", "vanished (모션 목록에 없음)"]]
    assert out["backToV1"] == {"base": "vanished", "disabled": False, "options": gone, "request": "a"}, out
    assert out["continuing"]["base"] == "angry" and out["continuing"]["options"] == base_list, out
    assert out["again"]["base"] == "vanished" and out["again"]["options"] == gone, out


def test_another_draft_chosen_while_the_make_is_sent_is_not_wiped_by_it():
    out = run("continue-race")
    assert [p["fromDraft"] for p in out["posts"]] == ["d1"], out  # (the make went on from the draft it was pressed with)
    chosen = {"chip": "v2를 이어서 고치는 중", "hidden": False, "base": "", "disabled": True}
    assert out["inFlight"] == out["afterSend"] == out["afterJob"] == chosen, out
    assert out["cleared"]["base"] == "sad" and out["cleared"]["hidden"] is True, out  # (prevBase carried over)


def test_the_new_graphics_panel_follows_the_draft_shown():
    out = run("graphics-panel")
    two = out["two"]
    assert two["hidden"] is False and two["html"].count('class="create-graphic"') == 2, two
    assert "flame" in two["html"] and "머리 위" in two["html"] and "왼쪽 볼" in two["html"], two
    assert "<b>tear" not in two["html"] and "&lt;b&gt;tear" in two["html"], two
    for key in ("none", "old", "empty"):  # (no graphics, a draft kept before graphics, no draft)
        assert out[key] == {"hidden": True, "html": ""}, (key, out[key])


def test_the_page_has_the_style_menu_the_chip_and_the_panel():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    menu = re.search(r'<select id="create-style"[^>]*>(.*?)</select>', html, re.S)
    assert menu, "no <select id=create-style>"
    options = re.findall(r'<option value="(\w+)"[^>]*>([^<]+)</option>', menu.group(1))
    assert options == [("reuse", "기존 스타일 활용 우선"), ("new", "스타일을 따른 채 새로 추가")], options  # (reuse first: the default)
    assert re.search(r'id="create-continue"[^>]*\bhidden\b', html) and 'id="btn-create-continue-cancel"' in html
    assert re.search(r'id="create-graphics"[^>]*\bhidden\b', html) and 'id="create-graphic-list"' in html
    assert html.index('id="create-stage"') < html.index('id="create-graphics"') < html.index('id="create-history"')
    # the chip is above the request box; the way is under it
    assert html.index('id="create-continue"') < html.index('id="create-request"') < html.index('id="create-style"')
    size = re.search(r"\.create-graphic img\s*{[^}]*?\bwidth:\s*(\d+)px", html)
    assert size and int(size.group(1)) >= 96, "a new graphic is shown at 96px or more"
    track = re.search(r"\.create-graphic-list\s*{[^}]*minmax\((\d+)px", html)
    pad = 2 * 8 + 2 * 1.5  # (a card's padding and border around the picture)
    assert track and int(track.group(1)) >= int(size.group(1)) + pad, "a card must fit its column"


def scope_items(html):
    """[(part, label, ticked)] of 고칠 범위's list, in its order."""
    return [(p, label.strip(), bool(on)) for p, on, label in
            re.findall(r'<input type="checkbox" data-part="(\w+)"( checked)?>([^<]+)', html)]


def scope_summary(html):
    m = re.search(r'<span class="create-scope-summary">([^<]*)</span>', html)
    assert m, html
    return m.group(1)


def test_the_scope_list_starts_with_all_ticked_and_its_parts_go_with_the_brief_and_the_make():
    out = run("scope")
    # at first every part ticked (the whole motion), with or without a base; the list closed under its button
    assert out["start"]["scope"] == {"mode": "all", "parts": []} and out["start"]["buttons"] == [False, False], out["start"]
    start = out["start"]["html"]
    assert scope_items(start) == [("eyes", "눈", True), ("brows", "눈썹", True), ("mouth", "입", True), ("cheeks", "볼", True),
                                  ("head", "고개", True), ("arm_L", "팔 왼쪽", True), ("arm_R", "팔 오른쪽", True),
                                  ("body", "몸", True), ("mark", "기호", True)], start
    assert scope_summary(start) == "전체" and re.search(r'data-scope="all" checked>\s*전체 선택', start), start
    assert 'aria-expanded="false"' in start and re.search(r'id="create-scope-menu"[^>]*hidden', start), start
    # no base: the list all the same, its parts the scope
    assert out["none"] == {"mode": "parts", "parts": ["mouth"]} and scope_items(out["noBase"])[2] == ("mouth", "입", True)
    assert scope_summary(out["noBase"]) == "입", out["noBase"]
    assert out["parts"] == {"mode": "parts", "parts": ["mouth"]}  # (a 「graphic」 part is none to tick)
    assert out["briefBody"]["scope"] == out["parts"] and out["makeBody"]["scope"] == out["parts"]
    assert out["briefBody"]["selection"] == {"faceexpression": "faceexpression001-01"}, out  # (the avatar shown)
    assert out["hidden"] == [False, False], out
    # beside the list 「사용자 설정」; no 「새 그림」, no 「전체 다시 / 일부만」, no chip of a mark
    chips = out["chips"]
    assert ">새 그림<" not in chips and 'data-part="graphic"' not in chips and re.search(r'data-area="1"[^>]*>사용자 설정<', chips), chips
    assert ">전체 다시<" not in chips and ">일부만<" not in chips and "기호:" not in chips, chips
    # 전체 선택: every part ticked, no scope sent; pressed again: none ticked, the makes stopped and said why
    assert out["allBody"] == {"request": "x", "style": "reuse", "base": "angry"}, out
    assert all(on for _, _, on in scope_items(out["allHtml"])) and scope_summary(out["allHtml"]) == "전체", out["allHtml"]
    empty = out["empty"]
    assert empty["scope"] == {"mode": "parts", "parts": []} and empty["empty"] is True and empty["buttons"] == [True, True], empty
    assert not any(on for _, _, on in scope_items(empty["html"])) and scope_summary(empty["html"]) == "선택 안 함", empty
    assert "고칠 범위를 하나 이상 골라 주세요" in empty["html"], empty["html"]
    assert out["emptyMade"] == [False, False] and out["emptyPosts"] == 0, out  # (nothing sent)
    assert out["toasts"] == ["고칠 범위를 하나 이상 골라 주세요"] * 2, out["toasts"]
    # one ticked: the makes can start again
    assert out["one"]["scope"] == {"mode": "parts", "parts": ["head"]} and out["one"]["buttons"] == [False, False], out["one"]
    assert "고칠 범위를 하나 이상" not in out["one"]["html"], out["one"]
    # the list's button opens and closes it
    assert 'aria-expanded="true"' in out["open"] and not re.search(r'id="create-scope-menu"[^>]*hidden', out["open"]), out["open"]
    assert 'aria-expanded="false"' in out["closed"] and re.search(r'id="create-scope-menu"[^>]*hidden', out["closed"]), out["closed"]


def test_the_parts_in_the_scope_are_boxed_on_the_preview_and_the_boxes_can_be_hidden():
    """The boxes of the parts in the scope over the preview: every part's with all ticked (a box each piece, the part
    named once), those ticked else, and those 「사용자 설정」's box covers; 박스 표시 off hides them and 「사용자 설정」's box
    (which goes with the make all the same, and cannot be drawn while hidden)."""
    out = run("scope-boxes")
    # all ticked: one box around every part's pieces and the marks' place, named 전체
    assert out["all"] == {"names": ["전체"], "rects": 1, "view": False, "rect": [180, 100, 320, 300]}, out["all"]
    assert out["some"] == {"names": ["입", "볼"], "rects": 3}, out["some"]
    # 고개 (and 몸) in their own colour, line and tag; the eyes not (two eyes, the head, then the tags: 눈, 고개)
    assert out["big"] == ["rect", "rect", "rect:big", "tag", "tag:big"], out["big"]
    # 기호: the square of the middle mark's size (3.5 r on a face of r 30) around the spot [350, 190]; its tag above it
    assert out["mark"]["names"] == ["기호"] and out["mark"]["rect"] == pytest.approx([297.5, 137.5, 105, 105]), out["mark"]
    x, y, w, h = out["mark"]["tag"]
    assert x == pytest.approx(297.5) and y + h == pytest.approx(137.5) and w > 2 * 20, out["mark"]
    assert out["none"] == {"hidden": True, "html": ""}, out["none"]  # (nothing ticked: no box)
    boxed = out["boxed"]
    assert boxed["names"] == ["눈"] and boxed["scope"] == {"mode": "parts", "parts": ["eyes", "graphic"]}, boxed
    assert boxed["buttons"] == [False, False] and "brief-box" in boxed["html"], boxed  # (a box drawn: a scope)
    assert boxed["html"].index("scope-rect") < boxed["html"].index("brief-box"), boxed  # (the box to drag over them)
    hidden = out["hiddenBoxes"]
    assert hidden["overlay"] == {"hidden": True, "html": ""} and hidden["pressed"] == "박스 표시 끔", hidden
    assert "박스 표시가 꺼져" in hidden["status"] and hidden["area"] == boxed["area"], hidden
    assert out["notDrawn"] == boxed["area"], out  # (hidden: nothing drawn)
    assert out["shownAgain"] == {"names": ["눈"], "brief": True, "pressed": "박스 표시 켬"}, out["shownAgain"]


def test_the_brief_card_marks_what_the_designer_changed_and_escapes_the_ai_words():
    out = run("brief-card")
    assert out["html"].count('class="changed') == 1 and "&lt;img" in out["evil"] and "<img src=x" not in out["evil"]
    assert 'class="changed' not in out["same"], out["same"]  # (as the AI filled it: nothing marked)
    assert "기호만큼" in out["same"] and "솟아오름" in out["same"] and "머리 위" in out["same"], out["same"]
    assert out["based"].count("disabled") >= 1 and "베이스 길이" in out["based"], out["based"]  # (a base keeps its length)
    # what the parts not chosen keep to: the base, the draft gone on from, or (neither) the pose at rest
    assert "나머지는 베이스 그대로" in out["based"] and "나머지는 이전 시안 그대로" in out["drafted"], out["drafted"]
    assert "나머지는 쉬는 자세 그대로" in out["same"] and "나머지는 베이스" not in out["same"], out["same"]


def test_the_brief_card_shows_only_the_sections_the_brief_has():
    out = run("brief-sections")
    full, graphics_only = out["card"], out["graphicsOnly"]
    assert "웃음" in full and "표정 바탕" in full and "준비" in full and "0.67초" in full, full
    assert "표정 바탕" not in graphics_only and 'data-row="mouth"' not in graphics_only and "새 그림 1" in graphics_only
    assert "만들 수 없는 항목" not in full and "반복" not in full  # (none in this brief)
    assert out["choices"] == ["head", "body", "arm_L", "arm_R", "eyes", "brows", "mouth", "cheeks", "accents"], out
    # the order: 개요, the face's rows, the new graphics, the steps, the length, 추가 지시
    keys = ["동작", 'data-row="mouth"', "새 그림 1", 'class="brief-steps', "길이", "추가 지시"]
    assert [full.index(k) for k in keys] == sorted(full.index(k) for k in keys), full
    assert not re.search(r'data-act="chip" data-row="(head|body|arm_L|arm_R)"', full), full  # (no row of the body's)
    assert 'data-group="moves"' not in full and 'data-group="face"' in full, full
    # the steps: their names, times and ease; a column for the row and each graphic, cells as the brief has them
    assert full.count('class="brief-step-edge"') == 1 and 'data-step="1"' in full, full
    assert re.search(r'data-act="step-does" data-step="0" data-target="mouth"[^>]*value="웃음 들어옴"', full), full
    assert re.search(r'data-act="step-does" data-step="1" data-target="graphic:flame"[^>]*value="솟음"', full), full
    assert "0.00–0.67초" in full and "0.67–2.00초" in full, full
    assert "새 그림은 글이 있는 첫 단계부터 마지막 단계까지 보입니다(사이 칸을 비워도 보임)" in full, full  # (an emptied middle cell does not hide it)
    # the limits of the texts held by the inputs too
    assert re.search(r'data-act="action"[^>]*maxlength="80"', full) and re.search(r'data-act="extra"[^>]*maxlength="300"', full)
    assert re.search(r'data-act="step-name"[^>]*maxlength="20"', full) and re.search(r'data-act="step-does"[^>]*maxlength="80"', full)
    # asked with the whole motion: the rows not in the brief can be added; with only some parts asked, none
    assert 'data-act="row-add" data-row="eyes"' in full and 'data-act="row-add"' not in graphics_only, graphics_only


def test_asks_it_cannot_make_block_the_make_till_the_box_is_ticked_and_go_with_it():
    out = run("brief-sections")
    assert "이 항목은 빼고 만들기" in out["impossible"]["html"] and "&lt;img" in out["impossible"]["html"]
    assert "<img src=x" not in out["impossible"]["html"]
    assert out["impossible"]["block"] == "만들 수 없는 항목을 빼고 만들려면 위의 체크를 켜 주세요"
    assert out["impossible"]["ticked"] == "" and out["sent"]["ignoreImpossible"] is True
    assert out["nothing"] == "만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 해석」을 눌러 주세요"
    assert out["sent"]["brief"]["impossible"] == [{"asked": "<img src=x onerror=1>", "why": "다리는 움직일 수 없음"}], out


def test_a_graphic_shown_in_no_step_blocks_the_make_and_a_middle_cell_emptied_is_shown_all_the_same():
    out = run("brief-sections")
    assert out["unseen"]["block"] == "새 그림 flame: 보이는 단계가 없습니다", out["unseen"]
    assert 'data-unseen="flame">보이는 단계가 없습니다' in out["unseen"]["card"], out["unseen"]
    assert 'data-unseen="note" hidden>' in out["unseen"]["card"], out["unseen"]
    assert out["unseen"]["flame"] == [20, 60], out["unseen"]  # (left as it was: the server fills every step)
    # nothing to make, with asks it cannot make: no box to tick, the reason in its place
    nothing = out["nothingCard"]
    assert "다리를 굽혀 뛰기" in nothing["html"] and 'data-act="impossible-ok"' not in nothing["html"], nothing
    assert "이 항목은 빼고 만들기" not in nothing["html"], nothing
    assert '<p class="brief-warn">만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 해석」을 눌러 주세요</p>' in nothing["html"], nothing
    assert nothing["block"] == "만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 해석」을 눌러 주세요", nothing
    assert out["gap"] == ["보임", 0, 60], out["gap"]  # (from the first cell to the last, as the server does)


def test_a_step_edge_moves_both_steps_and_the_graphics_with_them():
    out = run("brief-sections")
    assert [(s["from"], s["to"]) for s in out["moved"]["steps"]] == [(0, 21), (21, 60)]
    assert out["moved"]["flame"] == [21, 60]
    assert len(out["split"]) == 3 and len(out["merged"]) == 2
    # split in the middle, the cells copied to both halves; merged back as it was
    assert [(s["from"], s["to"]) for s in out["split"]] == [(0, 21), (21, 40), (40, 60)], out["split"]
    assert out["split"][1]["does"] == out["split"][2]["does"] == out["moved"]["steps"][1]["does"], out["split"]
    assert [(s["from"], s["to"]) for s in out["merged"]] == [(0, 21), (21, 60)], out["merged"]
    assert out["merged"][1]["does"] == out["moved"]["steps"][1]["does"], out["merged"]
    assert out["most"] == {"steps": 8, "said": "단계는 8개까지입니다"}, out["most"]
    assert out["added"] == ["eyes", "mouth"], out  # (in the rows' order)
    assert out["removed"] == {"rows": ["eyes"], "cells": False}, out["removed"]


def test_a_row_with_no_chip_sends_no_cells_and_takes_the_feeling_away():
    # (the server leaves both out, motion_brief.clean_brief, and would say so each make: the card does not send them)
    idle = run("brief-sections")["idle"]
    assert idle["feeling"] is False and idle["kept"] == ["joy", "웃음 들어옴"], idle  # (the card keeps them)
    assert idle["again"] == {"feeling": True, "cell": True}, idle  # (the chip on again: as they were)
    assert idle["sent"] == {"feeling": None, "rows": {"mouth": []},
                            "does": [{}, {"graphic:flame": "솟음", "graphic:note": "보임"}]}, idle
    assert idle["noChip"] is False, idle  # (표정 바탕 only with a face row with a chip, as the server keeps it)
    assert idle["line"] is False and idle["said"] is True, idle  # (no line in the steps for it: said once)


def test_closing_a_changed_card_asks_first():
    close = run("brief-sections")["close"]
    assert close == {"plain": 0, "plainClosed": True, "edited": 1, "editedClosed": True}, close


def test_a_brief_made_is_sent_as_the_designer_left_it():
    out = run("brief-make")  # brief job done -> card -> one size changed -> 이대로 만들기
    assert out["posts"][-1]["brief"]["graphics"][0]["size"] == "head"
    brief_post, make = out["posts"][0], out["posts"][-1]
    assert brief_post["base"] == "angry" and "brief" not in brief_post and brief_post["selection"], brief_post
    assert make["base"] == "angry" and "scope" not in make and make["request"] == "화난 입에 음표", make
    assert out["cardShown"] is True and out["cardAfter"] is True, out  # (the card closes once the make is taken)
    assert out["chipKept"] is True and "fromDraft" not in make, out  # (a draft gone on from after the brief came stays)
    # 「+ 새 그림」 starts as the server's default_graphic: the marks' spot, a mark's size, in place, one, all through
    assert make["brief"]["graphics"][2] == {"name": "spark", "what": "반짝", "kind": "mark", "anchor": "spot",
                                            "at": [0, 0], "box": [0, 0, 0, 0], "size": "mark", "move": "stay",
                                            "count": 1, "from": 0, "to": 60}, make
    # (shown in every step: a cell of 「보임」 in each)
    assert [s["does"].get("graphic:spark") for s in make["brief"]["steps"]] == ["보임", "보임"], make["brief"]["steps"]
    # a mark made an effect starts as the square of twice a mark around the spot (default_graphic); back, a mark's size
    assert out["asEffect"] == {"anchor": "spot", "at": [0, 0], "box": [-3.5, -3.5, 3.5, 3.5], "size": "mark"}, out
    # → on the first step's edge: both steps and the graphics shown in the second follow it
    assert [(s["from"], s["to"]) for s in make["brief"]["steps"]] == [(0, 21), (21, 60)], make["brief"]["steps"]
    assert make["brief"]["graphics"][1]["from"] == 21 and make["brief"]["graphics"][1]["to"] == 60, make
    assert "timeline" not in make["brief"] and "ignoreImpossible" not in make, make  # (no asks it cannot make)
    assert out["badName"] and len(make["brief"]["graphics"]) == 3, out  # (a name the server would refuse is asked again)


def test_outside_changes_list_with_a_revert_each():
    out = run("outside")
    assert 'data-revert="eyes"' in out["html"] and "눈" in out["html"] and out["reverted"] == {"draftId": "d1", "part": "eyes"}
    assert "&lt;b&gt;" in out["html"] and "<b>이어" not in out["html"], out["html"]  # (the AI's reason, escaped)
    assert out["drafts"] == [{"v": 1, "from": None, "revertOf": None}, {"v": 2, "from": "d1", "revertOf": "eyes"}], out
    assert out["shown"] == 2, out
    tags = re.findall(r'<span class="create-tag"[^>]*>([^<]+)</span>', out["history"])
    assert tags == ["v1에서", "눈 되돌림", "지시서"], tags  # (newest first)
    assert out["none"] == "", out  # (no outside changes: no list)


def test_an_area_drawn_on_the_preview_is_kept_from_the_nearest_anchor_in_r():
    out = run("area")
    # a box drawn above the head of a face with r 30 and top at [230, 110]: anchor "top", box in r, and back
    assert out["graphic"]["anchor"] == "top" and out["graphic"]["box"] == pytest.approx([-1, -3, 1, 0], abs=0.01)
    assert out["back"] == pytest.approx(out["drawn"], abs=0.3)  # (px)
    assert out["mark"]["anchor"] == "spot" and out["shown"] == ["flame", "note"]  # (fresh only)
    # on the preview: a new box drawn for the effect picked, a mark dragged, a corner pulled
    assert out["redrawn"]["anchor"] == "spot" and out["redrawn"]["box"] == pytest.approx(
        [(330 - 350) / 30, (150 - 190) / 30, (390 - 350) / 30, (230 - 190) / 30], abs=0.01), out
    assert out["moved"] == {"anchor": "spot", "at": pytest.approx([0.5, 0.5], abs=0.01)}, out
    assert out["pulled"] == pytest.approx([(330 - 350) / 30, (150 - 190) / 30, (420 - 350) / 30, (260 - 190) / 30],
                                          abs=0.01), out
    assert out["markR"] == pytest.approx(3.5 * 30 / 2), out  # (a mark's circle: its size, in px)


def test_the_parts_an_area_covers_are_those_it_covers_half_of_one_piece_of_or_more():
    """A box over one eye (all of the left, or the right) picks the eyes, and over one cheek the cheeks; 44% of an eye
    and 20% of the head's box are neither; the order is FIXED's, and a part's pieces that are none (not a list, not
    four numbers, no area) are no part."""
    assert run("area-parts")["parts"] == [["eyes"], [], [], ["eyes", "mouth"], ["eyes"], ["cheeks"]]


def test_on_the_reference_face_a_box_over_one_eye_or_one_cheek_lights_it_and_a_fifth_of_the_head_does_not(catalog):
    if str(ROOT / "tools") not in sys.path:
        sys.path.insert(0, str(ROOT / "tools"))
    import motion_graphics
    import studio_server
    pieces = studio_server.part_boxes(catalog, {"faceexpression": motion_graphics.reference()["face"]})

    def hug(b, pad=2):
        return [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad]
    x0, y0, x1, y1 = pieces["head"][0]
    fifth = [x0, y0, x0 + (x1 - x0) / 2, y0 + (y1 - y0) * 0.4]   # (its top left: a fifth of the head's box)
    boxes = [hug(pieces["eyes"][0]), hug(pieces["eyes"][1]), hug(pieces["cheeks"][0]), hug(pieces["cheeks"][1]), fifth]
    lit = run("area-parts", json.dumps({"parts": pieces, "boxes": boxes}))["given"]
    assert all("eyes" in got for got in lit[:2]) and all("cheeks" in got for got in lit[2:4]), lit
    assert "head" not in lit[4], lit


def chip_states(html):
    """{part: "direct" | "box" | "off"} of the scope's list: ticked, in it by 「사용자 설정」's box (its 「박스」 mark), or
    neither."""
    states = {}
    for part, on, inner in re.findall(r'<input type="checkbox" data-part="(\w+)"( checked)?>(.*?)</label>', html):
        states[part] = "direct" if on else "box" if "박스" in inner else "off"
    return states


def test_an_area_drawn_for_user_setting_picks_the_parts_it_covers_and_goes_with_the_make():
    out = run("area-scope")
    # no base: the list and 「사용자 설정」 beside it
    assert out["noBase"]["hidden"] is False and "data-part=" in out["noBase"]["html"], out["noBase"]
    assert "사용자 설정" in out["noBase"]["html"], out["noBase"]
    # on: the avatar's parts asked, the preview at rest with the overlay (no box yet: the mouth's box alone)
    assert out["faces"] == [{"faceexpression": "faceexpression001-01"}], out["faces"]
    assert out["on"]["overlay"]["hidden"] is False and "brief-box" not in out["on"]["overlay"]["html"], out["on"]
    assert re.findall(r'class="scope-name"[^>]*>([^<]+)<', out["on"]["overlay"]["html"]) == ["입"], out["on"]
    assert "사용자 설정" in out["on"]["status"] and "끌어" in out["on"]["status"], out["on"]["status"]
    assert out["on"]["scope"] == {"mode": "parts", "parts": ["mouth"]} and out["on"]["area"] is None, out["on"]
    # the box over the eyes: their chip lit by it (a 「박스」 mark, not as one picked), as it is dragged and after
    assert chip_states(out["dragging"])["eyes"] == "box", out["dragging"]
    states = chip_states(out["chips"])
    assert states["eyes"] == "box" and states["mouth"] == "direct" and states["head"] == "off", states
    assert re.search(r'data-area="1"[^>]*aria-pressed="true"', out["chips"]), out["chips"]
    assert "brief-box" in out["drawn"]["html"] and "사용자 설정" in out["drawn"]["html"], out["drawn"]
    box = [(300 - 350) / 30, (170 - 190) / 30, (360 - 350) / 30, (230 - 190) / 30]
    assert out["area"]["anchor"] == "spot" and out["area"]["box"] == pytest.approx(box, abs=0.001), out["area"]
    assert out["scope"] == {"mode": "parts", "parts": ["eyes", "mouth", "graphic"]}, out["scope"]
    make = out["make"]
    assert make["scope"] == out["scope"] and make["area"] == out["area"], make
    assert out["briefBody"]["scope"] == out["scope"] and out["briefBody"]["area"] == out["area"], out["briefBody"]
    # the draft made is played, with the box kept over it to drag (and going with the next make)
    after = out["afterMake"]
    # (played twice: the base chosen, while no draft was shown, then v1)
    assert after["played"] == 2 and after["area"] == out["area"] and "v1" in after["status"], after
    assert after["overlay"]["hidden"] is False and "brief-box" in after["overlay"]["html"], after
    # another avatar's parts being asked: the box's parts of the last one stay in the scope till they come
    assert out["asking"] == out["scope"], out["asking"]
    # the card's boxes take the overlay while it is open; the area's again when it closes
    assert "새 그림의 자리와 영역" in out["card"]["html"] and "사용자 설정" not in out["card"]["html"], out["card"]
    assert out["afterCard"]["hidden"] is False and "사용자 설정" in out["afterCard"]["html"], out["afterCard"]
    assert out["pulled"]["box"] == pytest.approx([box[0], box[1], (420 - 350) / 30, (290 - 190) / 30], abs=0.001), out
    # another avatar: its parts asked, the chips by where they are on it
    assert out["faces2"][-1] == {"faceexpression": "faceexpression002-01"} and len(out["faces2"]) == 2, out["faces2"]
    states2 = chip_states(out["chips2"])
    assert states2["eyes"] == "off" and states2["brows"] == "box" and states2["mouth"] == "direct", states2
    assert out["scope2"] == {"mode": "parts", "parts": ["brows", "mouth", "graphic"]}, out["scope2"]
    # off: no box, no area, the list as ticked (the mouth's box over the preview: none on this avatar), the make with
    # no area
    assert out["off"]["overlay"] == {"hidden": True, "html": ""}, out["off"]
    assert out["off"]["area"] is None, out["off"]
    assert out["off"]["scope"] == {"mode": "parts", "parts": ["mouth"]} and "create-chip-box" not in out["off"]["chips"], out
    assert set(chip_states(out["off"]["chips"]).values()) == {"direct", "off"}, out["off"]["chips"]
    assert "area" not in out["offMake"] and out["offMake"]["scope"] == out["off"]["scope"], out["offMake"]
    # no base: the parts ticked and the box's go all the same, the box the new graphics' place
    assert "data-part=" in out["scratchChips"] and re.search(r'data-area="1"[^>]*aria-pressed="true"', out["scratchChips"]), out
    # (on the other avatar, where the box covers the brows)
    assert out["scratchMake"]["scope"] == {"mode": "parts", "parts": ["brows", "mouth", "graphic"]}, out["scratchMake"]
    assert out["scratchMake"]["area"]["anchor"] == "spot" and out["scratchMake"]["base"] is None, out["scratchMake"]
    tags = re.findall(r'<span class="create-tag"[^>]*>([^<]+)</span>', out["history"])
    assert tags.count("사용자 설정") == 1, tags


def test_user_setting_with_every_part_ticked_only_seats_the_new_graphics():
    """On with every part ticked (before a base and after): the whole motion all the same, the box drawn only the new
    graphics' place (said, and no part marked 「박스」); off, the whole motion still."""
    out = run("area-more")
    assert out["baseLater"] == {"mode": "all", "parts": []}, out
    drawn = out["allDrawn"]
    assert drawn["scope"] == {"mode": "all", "parts": []} and drawn["area"]["anchor"] == "spot", drawn
    assert "박스는 새 그림의 자리만 정합니다" in drawn["status"] and "create-chip-box" not in drawn["html"], drawn
    assert out["offBack"] == {"mode": "all", "parts": []}, out


def test_user_setting_with_no_box_adds_nothing_and_asks_for_one():
    out = run("area-nobox")
    assert "프리뷰에 박스를 그려 주세요" in out["status"], out["status"]
    assert out["scope"] == {"mode": "all", "parts": []}, out["scope"]           # (every part ticked: the whole motion)
    assert "scope" not in out["make"] and "area" not in out["make"], out["make"]
    assert out["picked"] == {"mode": "parts", "parts": ["mouth"]}, out["picked"]  # (no 「새 그림」 without a box)
    assert out["drawn"] == {"mode": "parts", "parts": ["eyes", "mouth", "graphic"]}, out["drawn"]


def test_a_brief_made_sends_the_area_as_it_is_now():
    out = run("area-nobox")
    assert out["area"] and out["cardOn"]["brief"] and out["cardOn"]["area"] == out["area"], out["cardOn"]
    assert out["cardOff"]["brief"] and "area" not in out["cardOff"], out["cardOff"]    # (turned off with the card open)


def test_an_area_dragged_past_the_preview_is_cut_to_it_and_a_failure_is_said_of_its_avatar_only():
    out = run("area-more")
    # [500, 700]-[900, 1000] on a 545x763 canvas: [500, 700, 545, 763], from cheek_R [290, 310] in r 30
    assert out["cut"]["anchor"] == "cheek_R" and out["cut"]["box"] == pytest.approx(
        [(500 - 290) / 30, (700 - 310) / 30, (545 - 290) / 30, (763 - 310) / 30], abs=0.001), out["cut"]
    assert out["outside"] == out["cut"], out  # (wholly past it: no width left, not kept)
    assert "받지 못했습니다" in out["failed"] and "얼굴을 읽지 못했습니다" in out["failed"], out["failed"]
    assert "받지 못했습니다" not in out["other"] and "끌어" in out["other"], out["other"]


def mark_place(html):
    """(x, y, k) of the mark drawn on the overlay: the px its anchor goes to and the px of one r."""
    m = re.search(r'<g class="mark-pick"[^>]*transform="translate\(([-\d.]+) ([-\d.]+)\) scale\(([-\d.]+)\)"', html)
    assert m, html
    return tuple(float(v) for v in m.groups())


def test_a_mark_picked_under_the_base_shows_on_the_preview_and_joins_the_parts_to_change():
    out = run("mark")
    marks = [["", "선택 안 함"], ["anger", "빠직"], ["exclaim", "!"], ["question", "?"], ["sorry_drop", "큰 땀방울"],
             ["thought", "말풍선 …"], ["bulb", "전구"], ["twinkle_a", "반짝반짝"], ["swirl", "소용돌이"], ["zzz", "zZ"],
             ["star_a", "도는 별"]]
    assert out["before"] == [["", "선택 안 함"]] and out["options"] == marks, out["options"]  # (asked with the face)
    assert "mark-pick" not in out["idle"]["html"], out["idle"]  # (none picked: no mark, the parts' boxes alone)
    # picked: 고칠 범위's list as it was (no chip of it), the graphic in the scope sent
    assert "graphic:anger" not in out["chips"] and "기호:" not in out["chips"], out["chips"]
    assert scope_items(out["chips"]) == scope_items(out["listBefore"]), out["chips"]
    assert out["scope"] == {"mode": "parts", "parts": ["mouth", "graphic:anger"]}, out["scope"]
    # drawn over the avatar at rest at its own anchor (the spot, [350, 190] on a face of r 30), its own size, its
    # palette colour and its line in r; it takes no pointer
    shown = out["shown"]
    assert shown["hidden"] is False and 'pointer-events="none"' in shown["html"], shown
    assert mark_place(shown["html"]) == pytest.approx((350, 190, 30)), shown["html"]
    assert 'stroke="#F2463A"' in shown["html"] and 'stroke-width="0.3"' in shown["html"] and "M-0.24 -0.80C" in shown["html"]
    assert "brief-box" not in shown["html"], shown  # (no 「사용자 설정」 box)
    # the bodies: the make, the brief and the card's 이대로 만들기
    assert out["make"]["mark"] == "anger" and out["make"]["scope"] == out["scope"], out["make"]
    assert out["briefBody"]["mark"] == "anger" and out["briefBody"]["scope"] == out["scope"], out["briefBody"]
    assert out["cardMake"]["mark"] == "anger" and out["cardMake"]["brief"], out["cardMake"]
    # not over a draft played (it plays the mark brought in itself); at rest again, drawn again
    assert out["overDraft"]["played"] >= 1 and "mark-pick" not in out["overDraft"]["overlay"]["html"], out["overDraft"]
    plays = out["basePlays"]  # (no draft shown, the base chosen: the base held on its first frame, the mark drawn over)
    assert plays["played"] == 1 and "mark-pick" in plays["overlay"]["html"] and "베이스" in plays["status"], plays
    assert "mark-pick" in out["atRest"]["html"] and out["atRest"]["hidden"] is False, out["atRest"]
    # in the box ([300, 170]-[360, 230]): in its middle, fitted to it (grown or shrunk), the box over it
    x0, y0, x1, y1 = out["boxed"]["drawn"]
    assert ((x0 + x1) / 2, (y0 + y1) / 2) == pytest.approx((330, 200), abs=0.05), out["boxed"]
    assert x0 >= 299.9 and y0 >= 169.9 and x1 <= 360.1 and y1 <= 230.1, out["boxed"]
    assert max(x1 - x0, y1 - y0) == pytest.approx(60, abs=0.05), out["boxed"]
    html = out["boxed"]["html"]
    assert html.index('class="mark-pick"') < html.index("brief-box"), html  # (the box drawn over it, to drag)
    assert "graphic:anger" in out["boxed"]["scope"]["parts"], out["boxed"]
    # no base: the list as it was, the make with the mark and the parts ticked (the mark's graphic in them)
    assert "graphic:anger" not in out["noBase"] and scope_items(out["noBase"]) == scope_items(out["listBefore"]), out["noBase"]
    assert out["scratchMake"]["mark"] == "anger" and out["scratchMake"]["scope"] == out["scope"], out["scratchMake"]
    # 선택 안 함: all of it gone
    off = out["off"]
    assert "graphic:anger" not in off["chips"] and "기호:" not in off["chips"], off
    assert off["scope"] == {"mode": "parts", "parts": ["mouth"]} and "mark" not in off["body"], off
    assert "mark-pick" not in off["overlay"]["html"], off
    tags = re.findall(r'<span class="create-tag"[^>]*>([^<]+)</span>', out["history"])
    assert "기호: 빠직" in tags, tags


def test_a_brief_with_the_mark_brought_in_draws_it_at_its_own_size():
    """The card has 「원래 크기」 for the mark brought in (size own: not resized); on the preview its shapes are drawn
    at its place, and its circle is as big as it is drawn (its extent's diagonal), not a mark's size."""
    out = run("mark-card")
    card = out["card"]
    own = re.search(r'<button[^>]*data-g="2" data-size="own"([^>]*)>원래 크기</button>', card)
    assert own and 'aria-pressed="true"' in own.group(1), card
    assert card.count("원래 크기") == 1, card  # (the other mark has none)
    x0, y0, x1, y1 = out["extent"]
    assert out["extent"] == pytest.approx([-1.25, -0.95, 1.25, 1.55]), out["extent"]  # (with half its line)
    anger = next(it for it in out["items"] if it["name"] == "anger")
    assert anger["radius"] == pytest.approx(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 * 30 / 2), anger
    # its extent's middle at its place ([350 + 30, 190 + 9]), at its own size
    x, y, k = mark_place(out["overlay"])
    assert k == pytest.approx(30) and (x + k * (x0 + x1) / 2, y + k * (y0 + y1) / 2) == pytest.approx((380, 199), abs=0.01), \
        out["overlay"]  # (the translate written to 2 decimals, the scale to 4)
    # 「기호만큼」 (3.5 r on that face): drawn at that size, in the same place
    x, y, k = mark_place(out["marked"])
    diagonal = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    assert k == pytest.approx(30 * 3.5 / diagonal), out["marked"]
    assert (x + k * (x0 + x1) / 2, y + k * (y0 + y1) / 2) == pytest.approx((380, 199), abs=0.01), out["marked"]
    # 「머리만큼」 (13 r): across x, as the server holds a mark to the head's width (motion_brief._mark_size)
    x, y, k = mark_place(out["head"])
    assert k == pytest.approx(30 * 13 / (x1 - x0), rel=1e-4), out["head"]
    assert out["ownAgain"] == "own" and out["other"].count("원래 크기") == 1, out


def test_a_brief_with_the_mark_brought_in_and_a_box_shows_it_as_an_effect_filling_the_box():
    """Asked with 「사용자 설정」's box the brief has the mark brought in as an effect whose box is the area: the card
    shows its area (6×6 r) and no size, and the preview draws the mark filling that box (the spot [350, 190], r 30)."""
    out = run("mark-card")
    card = re.search(r'<div class="[^"]*brief-graphic[^"]*" data-g="2">(.*?)이 그림 빼기', out["boxCard"], re.S)
    assert card, out["boxCard"]
    anger = card.group(1)
    assert re.search(r'data-g="2" data-kind="effect" aria-pressed="true"', anger), anger
    assert "6×6r 상자" in anger and "원래 크기" not in anger and 'data-act="size"' not in anger, anger
    x, y, k = mark_place(out["boxOverlay"])
    x0, y0, x1, y1 = out["extent"]
    left, top, right, bottom = x + k * x0, y + k * y0, x + k * x1, y + k * y1
    assert ((left + right) / 2, (top + bottom) / 2) == pytest.approx((350, 190), abs=0.05), out["boxOverlay"]
    assert left >= 259.9 and top >= 99.9 and right <= 440.1 and bottom <= 280.1, out["boxOverlay"]
    assert max(right - left, bottom - top) == pytest.approx(180, abs=0.05), out["boxOverlay"]


def test_going_on_from_a_draft_takes_its_mark_and_gives_the_box_back_after():
    """As the base box: going on from a draft sets the mark box to the draft's mark and fixes it (a make going on from
    a draft made with 빠직 must send it, or the base's own 빠직 would come back); taken or ✕, the designer's again.
    (chip: the mark's graphic in the scope sent with only the mouth ticked)"""
    out = run("mark-continue")
    assert out["start"] == {"mark": "exclaim", "disabled": False, "chip": "exclaim"}, out
    assert out["continuing"] == {"mark": "anger", "disabled": True, "chip": "anger"}, out
    assert out["make"]["mark"] == "anger" and out["make"]["fromDraft"] == "d1", out["make"]
    assert out["afterMake"] == {"mark": "exclaim", "disabled": False, "chip": "exclaim", "base": "sad"}, out
    assert out["second"] == {"mark": "", "disabled": True, "chip": None}, out  # (v2 was made with none)
    assert "mark" not in out["brief"] and out["brief"]["fromDraft"] == "d2", out["brief"]
    assert out["cleared"] == out["start"], out


def test_a_face_that_cannot_be_had_says_why_there_are_no_marks():
    out = run("mark-fail")
    assert out["failed"]["options"] == [["", "선택 안 함 · 기호를 보일 수 없습니다"]], out
    assert "기준점을 받지 못해 기호를 보일 수 없습니다" in out["failed"]["title"] and "얼굴을 읽지 못했습니다" in out["failed"]["title"], out
    assert out["had"]["options"] == 11 and "받지 못해" not in out["had"]["title"], out  # (another avatar: had)


def test_going_on_from_a_draft_opens_its_brief():
    out = run("continue-brief")
    assert out["posts"][-1]["fromDraft"] == "d1" and out["card"]  # (the brief job asked with the draft)
    assert out["chip"] is False and out["partChips"] is True, out  # (still going on from v1, its chips shown)


def test_going_on_from_another_draft_closes_a_card_of_the_draft_before():
    """A card bound to v1 (its own brief, or one the AI filled going on from it) is not v2's: 「이어서 고치기」 on v2 closes
    it, so 「이대로 만들기」 never makes from v1 while the chip says v2."""
    out = run("continue-other")
    assert out["own"] is True and out["afterOwn"]["card"] is True and "v2" in out["afterOwn"]["chip"], out
    assert out["asked"] is True and out["afterAsked"] is True, out


def test_going_on_from_a_draft_with_a_brief_opens_its_own_brief_without_asking_the_ai():
    """「이어서 고치기」 of a draft made from a brief opens the card with that brief (no AI call, its graphics not edited on
    the preview); a field changed and 이대로 만들기 sends it going on from the draft; 다시 해석 asks the AI with the draft."""
    out = run("continue-own")
    assert out["card"] is True and out["asked"] == 0, out
    assert "「note」" in out["html"] and "「flame」" in out["html"] and 'class="changed' not in out["html"], out["html"]
    # (its scope not known: no rows added or taken away)
    assert 'data-act="row-add"' not in out["html"] and 'data-act="row-remove"' not in out["html"], out["html"]
    assert "v1의 지시서" in out["status"] and out["overlay"] is True, out
    assert out["marked"] == 1, out
    make = out["make"]
    assert make["fromDraft"] == "d1" and make["base"] == "angry" and make["brief"]["graphics"][0]["size"] == "head", make
    assert make["request"] == "불꽃", make  # (the box empty: the draft's own request)
    assert out["after"] == {"card": True, "chip": True, "scope": True}, out  # (taken: the base box is the designer's again)
    assert out["reask"]["fromDraft"] == "d1" and out["reasked"] == {"own": None, "face": True}, out
    # ✕ closes the draft's card with the chip; 고칠 범위's list stays, base or none
    assert out["scope"] == [True, True] and out["cancelled"] == {"card": True, "scope": True, "base": ""}, out
    assert out["faces"] == [None, None, True], out  # (a face with no anchor known is no face to draw on)


def test_the_maker_puts_the_preview_left_the_request_middle_and_the_base_with_the_history_right():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    main = html[html.index('id="create-main"'):html.index('id="panel-acting"')]
    stage, middle, side = main.index('id="create-stage"'), main.index('id="create-request-col"'), main.index('id="create-side-col"')
    assert stage < middle < side
    for id_ in ("create-request", "create-image-file", "btn-create-brief", "btn-create-make", "create-brief"):
        assert middle < main.index(f'id="{id_}"') < side, id_
    for id_ in ("create-base", "btn-create-import", "create-mark", "create-scope", "create-style", "create-history",
                "btn-create-save", "btn-create-export", "btn-create-v1"):
        assert side < main.index(f'id="{id_}"'), id_
    assert "minmax(280px, 1fr) minmax(360px, 1.3fr) minmax(280px, 1fr)" in html


def test_the_page_has_the_brief_buttons_the_card_and_the_overlay():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    assert html.index('id="create-base"') < html.index('id="create-mark"') < html.index('id="create-scope"')
    assert html.index('id="create-request"') < html.index('id="create-base"')  # (the request column stands before the base column)
    assert re.search(r'<label[^>]*for="create-mark"[^>]*>기호</label>', html)
    assert re.search(r'class="primary" id="btn-create-brief"[^>]*>지시서 만들기<', html)
    assert re.search(r'id="btn-create-make"[^>]*>바로 만들기<', html)
    assert html.index('id="create-stage"') < html.index('id="create-request"') < html.index('id="create-brief"')
    # the overlay is over the preview (in its holder, moved into the maker with it)
    holder = re.search(r'<div class="frame-holder">(.*?)</div>\s*<div class="player-wrap"', html, re.S).group(1)
    assert 'id="frame"' in holder and re.search(r'id="brief-overlay"[^>]*\bhidden\b', holder), holder
    assert html.index('src="studio/create.js"') < html.index('src="studio/brief.js"') < html.index('src="studio/main.js"')


def test_the_page_has_the_lottie_import_and_export_buttons():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    js = (ROOT / "catalog" / "studio" / "create.js").read_text()
    # the import sits right under the base box (before the mark box); its file box is hidden and takes JSON only
    assert html.index('id="create-base"') < html.index('id="btn-create-import"') < html.index('id="create-mark"')
    assert re.search(r'<select id="create-base"[^>]*></select>\s*<button[^>]*id="btn-create-import"[^>]*>Lottie 가져오기</button>', html)
    assert re.search(r'<input type="file" id="create-import-file" accept="application/json,\.json" hidden>', html)
    # the export is beside the save button, shut till a draft is shown
    assert html.index('id="btn-create-save"') < html.index('id="btn-create-export"') < html.index('id="btn-create-v1"')
    assert re.search(r'id="btn-create-export"[^>]*\bdisabled\b[^>]*>Lottie 내보내기</button>', html)
    for call in ("api/motion-create/import", "api/export/lottie"):
        assert call in js, call
    save = re.search(r"async function saveDraft\(\) \{.*?\n  \}\n", js, re.S).group(0)
    assert not re.search(r"\breplace\b(?!\()", save) and "confirm(" not in save, \
        "a motion is saved under a new name: the maker never sends replace nor asks to overwrite"


def test_a_lottie_taken_in_as_the_base_is_an_option_of_the_base_box_and_the_base_of_the_make():
    """The server keeps the Lottie's motion (import:<id>); the box lists it under 「가져옴」 after the motion groups and
    keeps it picked when the list is made anew. A motion the studio already has is only picked. Going on from a draft
    ends when a base is taken in (the box would be fixed to the draft's)."""
    out = run("import-base")
    wave = ["wave", "wave (wave)"]
    assert out["start"] == {"value": "", "disabled": False, "options": [["", "선택 안 함 (처음부터)"], wave],
                            "groups": [["동작", ["wave (wave)"]]]}, out["start"]
    assert out["clicks"] == ["create-import-file"] and out["input"] == "", out  # (the button opens the file box, which is emptied)
    assert out["sent"] == [{"lottie": {"v": "5.7.0", "nm": "fire", "w": 10, "h": 10}}], out["sent"]
    imported = out["imported"]
    assert imported["value"] == "import:abc" and imported["disabled"] is False, imported
    assert imported["options"] == [["", "선택 안 함 (처음부터)"], wave, ["import:abc", "가져옴: 불꽃"]], imported
    assert imported["groups"] == [["동작", ["wave (wave)"]], ["가져옴", ["가져옴: 불꽃"]]], imported
    assert imported["imports"] == [["import:abc", "불꽃"]] and imported["toast"] == "불꽃을 베이스로 가져왔습니다", imported
    assert out["make"]["base"] == "import:abc", out["make"]
    assert out["history"] is True, out  # (the draft's row names the import, not its id)
    assert out["kept"]["value"] == "import:abc" and out["kept"]["groups"] == imported["groups"], out["kept"]  # (made anew)
    known = out["known"]
    assert known["value"] == "wave" and known["groups"] == imported["groups"] and known["imports"] == imported["imports"], known
    assert known["toast"] == "이미 스튜디오에 있는 모션이라 손 흔들기를 베이스로 골랐습니다", known
    assert out["chipBefore"] is False, out
    assert out["afterChip"] == {"chip": True, "value": "import:def", "disabled": False}, out["afterChip"]
    assert out["twice"] == 1, out  # (the same file again is the same option)


def test_a_lottie_with_no_motion_of_the_studios_is_attached_as_scenes_up_to_the_places_left():
    """No marker: the scenes at ¼ ½ ¾ become reference images (as many as the three places leave), and the toast says
    why fewer or none were attached."""
    out = run("import-reference")
    assert out["all"]["names"] == ["fire.json ¼", "fire.json ½", "fire.json ¾"], out["all"]
    assert out["all"]["toast"] == "베이스로 쓸 수 없는 Lottie라 장면 3장을 참고 이미지로 붙였습니다", out["all"]
    assert out["all"]["calls"] == [{"at": [0.25, 0.5, 0.75], "label": "fire.json", "nm": "fire"}], out["all"]
    assert out["all"]["base"] == "", out["all"]  # (a reference does not touch the base box)
    assert out["two"]["names"] == ["mine0.png", "fire.json ¼", "fire.json ½"], out["two"]
    assert out["two"]["toast"] == ("베이스로 쓸 수 없는 Lottie라 장면 2장을 참고 이미지로 붙였습니다 · "
                                   "이미지는 3장까지 붙일 수 있습니다"), out["two"]
    assert out["two"]["button"] == "＋ 이미지 (3/3)", out["two"]
    assert out["full"] == {"names": ["mine0.png", "mine1.png", "mine2.png"], "drawn": 0,
                           "toast": "이미지는 3장까지 붙일 수 있어 Lottie의 장면을 붙이지 못했습니다"}, out["full"]
    assert out["none"] == {"names": [], "toast": "장면을 그리지 못했습니다"}, out["none"]
    assert out["broken"] == out["none"], out["broken"]  # (the drawing failing as a whole is the same)
    assert out["sent"] == 5, out


def test_a_lottie_that_cannot_be_taken_in_is_said_and_leaves_the_maker_as_it_was():
    out = run("import-errors")
    assert out["big"] == {"toast": "Lottie는 24MB까지 가져올 수 있습니다", "sent": 0}, out["big"]
    assert out["notJson"] == {"toast": "Lottie(JSON)를 읽지 못했습니다", "sent": 0}, out["notJson"]
    assert out["refused"] == {"toast": "가져오지 못했습니다: Lottie의 모션 표식을 읽을 수 없습니다", "sent": 1,
                              "imports": 0, "base": ""}, out["refused"]
    assert out["after"] == {"base": "import:abc", "button": {"disabled": False, "text": "Lottie 가져오기"}}, out["after"]


def test_a_json_dropped_on_the_request_or_the_base_column_is_taken_in_and_the_images_are_attached():
    """The first .json (or application/json) of a drop goes to the import; the images keep being attached, and a file
    that is neither says so as before. The request column and the base column take a drop alike, and both are lit
    while a file is over either; a drop elsewhere in the maker takes nothing."""
    out = run("drop-json")
    mixed = out["mixed"]
    assert mixed["names"] == ["a.png"] and mixed["sent"] == ["fire"] and mixed["base"] == "import:abc", mixed
    assert "PNG·JPEG·WebP·GIF 이미지만 붙일 수 있습니다" in mixed["toasts"], mixed
    assert "불꽃을 베이스로 가져왔습니다" in mixed["toasts"], mixed
    # ("typed" came in on the base column, the image on the request column)
    assert out["more"] == {"sent": ["fire", "typed"], "images": 2}, out["more"]
    assert out["elsewhere"] == {"sent": ["fire", "typed"], "images": 2, "prevented": 1}, out["elsewhere"]
    assert out["lit"] == {"text": [False, False], "entered": [True, True], "intoOther": [True, True],
                          "left": [False, False], "dropped": [False, False]}, out["lit"]


def test_the_draft_shown_is_exported_as_a_lottie_from_its_preview():
    """The preview in the cache (the one the draft played from) is exported with the draft's id: the server puts the
    draft's own motion in the file. The button is shut with no draft and while an export goes."""
    out = run("export-draft")
    assert out["noDraft"] == {"disabled": True, "text": "Lottie 내보내기"} and out["noDraftPosts"] == 0, out
    assert out["withDraft"] == {"disabled": False, "text": "Lottie 내보내기"}, out
    assert out["asked"] == 1 and out["playedACopy"] is True, out  # (lottie-web completes what it plays: the cached one is kept clean)
    assert out["whileGoing"] == {"disabled": True, "text": "내보내는 중…"} and out["postsWhileGoing"] == 1, out
    done = out["done"]
    assert done["post"] == {"motion": "draft_v1", "lottie": {"op": 30, "fr": 30, "layers": [{"nm": "face"}]}, "draftId": "d1"}, done
    assert done["previews"] == 1, done  # (no second ask for the preview)
    assert done["toast"] == "Lottie를 output/2026-11-12_01/draft_v1.json에 저장했습니다", done
    assert done["button"] == {"disabled": False, "text": "Lottie 내보내기"}, done
    assert out["askedAgain"] == {"previews": 2, "posts": 2}, out  # (no cache: asked, then exported)
    assert out["failed"] == {"toast": "내보내지 못했습니다: 디스크가 가득 찼습니다",
                             "button": {"disabled": False, "text": "Lottie 내보내기"}}, out["failed"]
    assert out["noFace"]["posts"] == 0 and "모션을 지원하지 않아 내보낼 수 없습니다" in out["noFace"]["toast"], out["noFace"]


def test_a_draft_is_saved_under_a_new_name_and_a_taken_name_is_asked_again():
    out = run("save-new-name")
    base = {"action": "save", "draftId": "d1", "label": "불꽃", "kind": "동작"}
    assert out["saves"][:2] == [{**base, "name": "u_fire"}, {**base, "name": "u_fire2"}], out["saves"]
    assert all("replace" not in s for s in out["saves"]) and out["confirms"] == 0 and out["left"] == 0, out
    assert out["draft"] == {"savedAs": "u_fire2", "label": "불꽃"}, out
    assert any("이미 있는 이름" in t for t in out["toasts"]), out["toasts"]
    assert out["cancelled"] == {"posts": 1, "savedAs": None, "confirms": 0}, out["cancelled"]  # (cancelled at the new name: nothing more sent)
    # the questions of the first save: the name suggested from the request, the label with the length a marker may carry
    name_ask = "모션 이름 (u_로 시작, 영문 소문자·숫자·밑줄)"
    assert out["firstAsks"][:2] == [{"title": name_ask, "value": "u_fire", "opts": None},
                                    {"title": "모션 목록에 보일 이름 (40자까지)", "value": "fire", "opts": {"maxLength": 40}}], out["firstAsks"]
    # saved again: the name asked first is the suggestion, not the name of the save before (u_fire2: taken, as every kept name)
    again = out["resave"]
    assert [(a["title"], a["value"]) for a in again["asks"]] == [(name_ask, "u_fire"), ("모션 목록에 보일 이름 (40자까지)", "불꽃"),
                                                                ("종류 (동작 또는 감정)", "동작")], again["asks"]
    assert again["asks"][1]["opts"] == {"maxLength": 40}, again
    assert again["saved"] == [{"action": "save", "draftId": "d1", "name": "u_fire_b", "label": "u_fire_b", "kind": "동작"}], again
    assert again["savedAs"] == "u_fire_b", again
    # (a blank label is the name, cut to the 40 characters a label may have: the name may have 42)
    assert out["longName"]["label"] == ("u_" + "a" * 40)[:40] and len(out["longName"]["label"]) == 40, out["longName"]


def test_the_new_motion_card_opens_the_maker_anew():
    """The '+' card after 편집 left the maker on a base: no base, no mark, nothing going on from, no card, an empty request,
    no images, every part in 고칠 범위, 사용자 설정 off, no draft shown and the avatar at rest; the drafts stay listed."""
    out = run("open-new")
    before, after = out["before"], out["after"]
    assert before["base"] == "sad" and before["mark"] == "anger" and before["images"] == 1 and before["area"] is True, before
    assert before["chip"] is False and before["card"] is False and before["scope"]["mode"] == "parts", before
    assert after == {**after, "mode": "create", "base": "", "mark": "", "request": "", "images": 0, "area": False, "shown": 0,
                     "chip": True, "card": True, "drafts": 1, "playing": False}, after
    assert after["scope"] == {"mode": "all", "parts": []}, after


def test_edit_motion_opens_the_maker_on_that_base_with_the_rest_cleared():
    """What the motion tab's 편집 bar calls: the maker on the motion as the base, no mark, nothing going on from, the
    request box empty and focused; 고칠 범위 is the designer's and stays; a make going does not keep it from opening."""
    out = run("edit-motion")
    before, after = out["before"], out["after"]
    assert before["mode"] == "motion" and before["base"] == "sad" and before["mark"] == "anger", before
    assert before["parts"] == ["mouth", "graphic:anger"] and before["request"] == "빠직을 더 크게", before
    assert after["mode"] == "create" and after["base"] == "wave" and after["baseDisabled"] is False, after
    assert after["mark"] == "" and after["createMark"] == "" and after["request"] == "", after
    assert after["parts"] == ["mouth"], after  # (the scope stays; the mark's graphic went with the mark)
    assert after["chip"] is True and after["brief"] is True, after
    assert after["focus"] == before["focus"] + 1, (before, after)
    # going on from a draft with its card open: both end, the base box is free again
    assert out["continuing"]["chip"] is False and out["continuing"]["baseDisabled"] is True and out["continuing"]["brief"] is False, out["continuing"]
    fresh = out["fromDraft"]
    assert fresh["mode"] == "create" and fresh["chip"] is True and fresh["card"] is True and fresh["brief"] is True, fresh
    assert fresh["base"] == "wave" and fresh["baseDisabled"] is False, fresh
    busy = out["busy"]
    assert busy["mode"] == "create" and busy["base"] == "sad" and busy["buttons"] == [True, True], busy
    # a motion that plays a mark (화남's 빠직): that mark picked in the 기호 box; a motion without one leaves the box at
    # 「선택 안 함」 (wave, sad above). The preview holds the motion itself on its first frame, not played till ▶ (the
    # mark picked drawn over it till then)
    mark = out["withMark"]
    assert mark["asked"] == {"base": "angry"} and mark["base"] == "angry", mark
    assert mark["mark"] == "anger" and mark["createMark"] == "anger" and mark["overlay"] is True, mark
    # (the base as a make keeps it: first with no mark in the box, then asked again with the mark picked)
    sel = {"faceexpression": "faceexpression001-01"}
    assert mark["previews"] == [{"base": "angry", "mark": "", "selection": sel},
                                {"base": "angry", "mark": "anger", "selection": sel}], mark
    assert mark["autoplay"] is False and mark["button"] == "▶" and mark["playing"] is False, mark
    assert mark["shown"] == 0 and "베이스" in mark["status"] and "▶" in mark["status"], mark
    assert out["byHand"]["createMark"] == "exclaim", out["byHand"]  # (set by hand before the answer: kept)


def test_a_failed_preview_stops_the_draft_shown_before():
    """The history and the save button point at the new draft: the one before must not go on playing under it."""
    out = run("preview-fail")
    assert out["stills"] == 1 and out["played"] == 0, out
    assert "미리보기를 만들지 못했습니다" in out["status"] and "v2" in out["status"], out
