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
    """Dropping files on the drop zone (the middle column, the request's, and the right one, the base's) attaches them
    (the whole maker keeps a dropped file from opening in the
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


def test_the_history_tab_lists_a_row_a_work_and_unfolds_its_versions():
    import time
    out = run("history-list")
    html, t = out["html"], 1763350200
    when = lambda s, f="%Y-%m-%d %H:%M": time.strftime(f, time.localtime(s))  # noqa: E731
    rows = re.findall(r'<div class="history-row"[^>]*>(.*?)</div>', html, re.S)
    assert len(rows) == 2, html
    # the newest work first as the server listed it: its newest draft's time, the base, the first request (escaped),
    # v1~v3, 연출안 (one of them made from a plan), the name it was saved as (escaped)
    assert f'<span class="history-when">{when(t + 125)}</span>' in rows[0], rows[0]
    assert '<span class="history-base">화남</span>' in rows[0] and "불꽃 &lt;b&gt;크게&lt;/b&gt;" in rows[0], rows[0]
    assert '<span class="history-vs">v1~v3</span>' in rows[0] and ">연출안</span>" in rows[0], rows[0]
    assert '<span class="history-saved">저장됨 u_&lt;fire&gt;</span>' in rows[0], rows[0]
    assert "<b>" not in html and "<fire>" not in html, html
    assert '<span class="history-base">처음부터</span>' in rows[1] and '<span class="history-vs">v1</span>' in rows[1], rows[1]
    assert "연출안" not in rows[1] and "저장됨" not in rows[1] and when(t - 3600) in rows[1], rows[1]
    assert out["kept"] == "최근 시안 50개까지 남습니다" and out["status"] == "", out
    # folded at first; ▸ unfolds the versions (vK · HH:MM · request), ▾ folds them again
    versions = lambda h: re.findall(r'<ol class="history-versions"( hidden)?>(.*?)</ol>', h, re.S)  # noqa: E731
    assert [hidden for hidden, _ in versions(html)] == [" hidden", " hidden"] and "▸" in rows[0], html
    shown = versions(out["unfolded"])
    assert shown[0][0] == "" and shown[1][0] == " hidden" and "▾" in out["unfolded"], out["unfolded"]
    assert out["focused"] == ["history-list:q"], out["focused"]  # (the ▸ keeps the focus in the list drawn anew)
    items = re.findall(r'<li class="history-version" data-open="0" data-v="(\d)" tabindex="0"[^>]*>([^<]*)</li>',
                       shown[0][1])
    assert items == [("1", f"v1 · {when(t, '%H:%M')} · 불꽃 &lt;b&gt;크게&lt;/b&gt;"),
                     ("2", f"v2 · {when(t + 60, '%H:%M')} · 더 천천히"), ("3", f"v3 · {when(t + 125, '%H:%M')} · 조금 작게")], items
    assert out["folded"] == html
    assert out["empty"] == ("<li class=\"history-work empty\">히스토리가 없습니다. 아바타 모션 탭의 &#39;+&#39;에서 모션을 만들면 "
                            "여기에 모입니다</li>"), out["empty"]
    # (a list that cannot be read is said in the list too; a server started before the tab is asked to start again)
    assert out["old"] == ("<li class=\"history-work empty\">히스토리를 불러오지 못했습니다. 스튜디오 서버가 이 기능보다 "
                          "먼저 켜졌습니다. 스튜디오를 다시 켜 주세요(./studio.sh --open)</li>"), out["old"]
    assert out["failed"] == ("<li class=\"history-work empty\">히스토리를 불러오지 못했습니다: "
                             "&lt;b&gt;디스크&lt;/b&gt; 오류</li>"), out["failed"]
    assert out["lists"] == 2 and out["opened"] == [], out  # (read each time the tab opens; nothing opened by listing)
    assert out["offline"] == {"warn": False, "main": True, "lists": 2}, out["offline"]  # (without the server: said)


def test_opening_a_work_puts_its_drafts_in_the_history_and_plays_the_one_picked():
    out = run("history-open")
    work = [{"v": 1, "draftId": "h1", "from": None, "request": "요청 h1", "savedAs": None, "images": 0, "style": "reuse"},
            {"v": 2, "draftId": "h2", "from": "h1", "request": "요청 h2", "savedAs": "u_fire", "images": 0, "style": "new"},
            {"v": 3, "draftId": "h3", "from": "h2", "request": "요청 h3", "savedAs": None, "images": 0, "style": "reuse"}]
    v = out["version"]
    # asked first (이력 held another work's draft), each draft asked, in 이력 in place of what was there, v2 shown and played
    assert v["confirms"] == 1 and v["opened"] == ["h1", "h2", "h3"] and v["drafts"] == work, v
    assert v["mode"] == "create" and v["shown"] == 2 and v["last"] == "h2", v
    # the boxes as v2's: its base, its way, its mark (waiting for the marks to come); nothing going on from, no card
    assert v["base"] == "angry" and v["style"] == "new" and v["mark"] == "anger", v
    assert v["continuing"] is None and v["card"] is None, v
    assert ">v1에서</span>" in v["history"] and ">v2에서</span>" in v["history"] and "다른 작업" not in v["history"], v["history"]
    # the row: its newest version, nothing asked (이력 holds that work only)
    r = out["row"]
    assert r["confirms"] == 1 and r["opened"] == ["h1", "h2", "h3"] and r["shown"] == 3 and r["last"] == "h3", r
    assert r["style"] == "reuse" and r["mark"] == "" and r["drafts"] == work, r
    # a version focused, Enter: that version opened (another key: nothing)
    assert out["otherKey"] == "history", out
    e = out["enter"]
    assert e["opened"] == ["h1", "h2", "h3"] and e["mode"] == "create" and e["shown"] == 1 and e["last"] == "h1", e
    # a draft no longer kept: left out and said by its time and its request's start (its number would differ in 이력);
    # v3 of the list is v2 of 이력 now
    import time
    g = out["gone"]
    # (h3 shown: its preview played from the one kept since the row opened it)
    assert [(d["v"], d["draftId"]) for d in g["drafts"]] == [(1, "h1"), (2, "h3")] and g["shown"] == 2, g
    gone = time.strftime("%H:%M", time.localtime(1763350200 + 60))
    assert f"{gone} 시안(더 천천히)은 더 읽을 수 없어 뺐습니다" in out["toasts"], out["toasts"]
    # another work, declined: nothing asked of the server, nothing changed
    d = out["declined"]
    assert d["confirms"] == 2 and d["opened"] == [] and d["mode"] == "history" and d["drafts"] == g["drafts"], d
    # none of it read: said, nothing changed
    u = out["unread"]
    assert u["confirms"] == 3 and u["opened"] == ["h4"] and u["mode"] == "history" and u["drafts"] == g["drafts"], u
    assert any(t.startswith("이 작업의 시안을 읽지 못했습니다") for t in out["toasts"]), out["toasts"]


def test_the_tabs_are_grouped_by_what_they_are_for():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    modes = re.findall(r'<button type="button" data-mode="(\w+)"', html)
    assert modes == ["edit", "saved", "motion", "hairitems", "accitems", "bodyitems", "history", "acting", "chat",
                     "check", "package", "rig", "lab"], modes
    groups = re.findall(r'<span class="mode-group-label">([^<]+)</span>', html)
    assert groups == ["아바타", "모션", "아이템 모션", "기록", "연기", "출시", "도구"], groups
    assert '<button type="button" data-mode="history" aria-pressed="false">히스토리</button>' in html
    assert re.search(r'id="panel-history"[^>]*\bhidden\b', html) and 'id="history-offline"' in html
    boot = (ROOT / "catalog" / "studio" / "boot.js").read_text()  # (the scripts' order: boot.js puts them in)
    assert boot.index('"studio/brief.js"') < boot.index('"studio/history.js"') < boot.index('"studio/main.js"')
    assert "모션 (아바타 모션), 아이템 모션 (헤어, 악세사리, 바디템)" in html
    # (아바타 모션, then the items' tabs as 편집 groups them)
    for mode, label in (("motion", "아바타 모션"), ("hairitems", "헤어"), ("accitems", "악세사리"), ("bodyitems", "바디템")):
        assert f'<button type="button" data-mode="{mode}" aria-pressed="false">{label}</button>' in html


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


def test_the_scope_list_starts_with_all_ticked_and_its_parts_go_with_the_plan_and_the_make():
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
    assert out["planBody"]["scope"] == out["parts"] and out["makeBody"]["scope"] == out["parts"]
    assert out["planBody"]["selection"] == {"faceexpression": "faceexpression001-01"}, out  # (the avatar shown)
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


PLAN_NOTHING = "만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 다듬기」를 눌러 주세요"
PLAN_PICK_WAY = "그대로 만들 수 없는 요청의 만들 방법을 골라 주세요"
PLAN_REFINE = "새 그림이 더해지는 방법을 골랐습니다. 「다시 다듬기」를 눌러 주세요"


def plan_item(html, item):
    """The HTML of one item of a plan card (its <div> up to the next item's, the length, an ask or the card's hint)."""
    m = re.search(rf'<div class="plan-item[^"]*" data-item="{item}"(.*?)(?=<div class="plan-item[ "][^>]*data-item=|'
                  rf'<div class="plan-item plan-length|<div class="plan-ask|<p class="plan-)', html, re.S)
    assert m, (item, html)
    return m.group(0)


def test_the_page_says_the_plans_block_as_the_server_does():
    """planBlock's sentences are motion_plan's (the page says why 이대로 만들기 cannot go before the server would)."""
    if str(ROOT / "pipeline") not in sys.path:
        sys.path.insert(0, str(ROOT / "pipeline"))
    import motion_plan
    assert (PLAN_NOTHING, PLAN_PICK_WAY, PLAN_REFINE) == (motion_plan.PLAN_NOTHING, motion_plan.PLAN_PICK_WAY,
                                                          motion_plan.PLAN_REFINE)
    js = (ROOT / "catalog" / "studio" / "plan.js").read_text()
    for sentence in (PLAN_NOTHING, PLAN_PICK_WAY, PLAN_REFINE):
        assert f'"{sentence}"' in js, sentence


def test_the_plan_card_shows_items_in_sentences_with_their_sources():
    out = run("plan-card")
    html = out["html"]
    # the head: the length and how the AI read the request
    assert "<b>연출안 (2초)</b>" in html and "한순간 머리 위로 불꽃이 터져 나오고" in html, html
    # the flow's stages numbered, each its name, what happens and its time at the end
    flow = plan_item(html, "flow")
    assert re.search(r'<ol class="plan-desc"><li><b>참음</b>: 화난 얼굴로 몸이 살짝 움츠러들며 힘이 들어갑니다\. '
                     r'<span class="plan-t">\(0~0\.4초\)</span></li>', flow), flow
    assert "(0.4~0.6초)" in flow and "(1.6~2초)" in flow and flow.count("<li>") == 4, flow
    # each item: its title, summary, details and the motion it borrows from in a sentence; 💬 코멘트 and ✕ 빼기 (none
    # on the flow: the timing of every other item)
    body = plan_item(html, "body")
    assert "<b>몸 · 팔</b>" in body and "몸 · 팔이(가) 움직입니다." in body and "몸 · 팔의 움직임을 풀어 쓴 문장입니다." in body
    assert '<span class="plan-src">참고: 「놀람」 모션처럼 빠르게 바뀝니다.</span>' in body, body
    assert ">💬 코멘트</button>" in body and ">✕ 빼기</button>" in body and "✕ 빼기" not in flow, body
    # a base's layer says so; the new graphic says when, where and how big, in the stages' names
    face = plan_item(html, "face")
    assert "베이스(화남) 그대로입니다." in face and '<span class="plan-tag"' in face, face
    fire = plan_item(html, "fire")
    assert "<b>언제</b>: 「폭발」부터 「가라앉음」까지 보입니다" in fire and "(0.4~2초)" in fire, fire
    assert "<b>어디·크기</b>: 머리 위 기준 6×9.5r 영역" in fire and "기존 모션에 없는 그림이라 새로 그립니다" in fire, fire
    # what the server said of it before the make, in orange
    assert '<div class="plan-warn">「머리 위로 솟구치는 불꽃」의 영역이 화면 밖으로 넘칩니다</div>' in fire, fire
    # then the length (a base keeps its own), what cannot be made as asked, the fixes, the buttons
    assert "베이스 길이 60프레임(2초)으로 정해져 있습니다" in html and re.search(r'data-frames="30" disabled', html), html
    assert "그대로는 만들 수 없는 요청: 「몸 주변에 큰 불꽃이 일렁임」" in html, html
    assert "&lt;b&gt;몸&lt;/b&gt;" in html and "연출안: 입력 1" in html, html
    keys = ['data-item="flow"', 'data-item="face"', 'data-item="body"', 'data-item="fire"', "plan-length", "plan-ask",
            "고친 곳", 'data-act="refine"', 'data-act="direct"', 'data-act="make"']
    assert [html.index(k) for k in keys] == sorted(html.index(k) for k in keys), html
    assert ">다시 다듬기</button>" in html and ">연출안 없이 바로 만들기</button>" in html and ">이대로 만들기</button>" in html
    assert out["block"] == PLAN_PICK_WAY, out["block"]  # (no way picked yet)
    # from scratch the four lengths to pick
    assert re.findall(r'data-frames="(\d+)"( checked)?', out["free"]) == [("30", ""), ("60", " checked"), ("90", ""), ("120", "")]
    assert "베이스 길이" not in out["free"] and "흐름의 구간이 같은 비율로" in out["free"], out["free"]
    # what the designer changed marked (the body's choice, the face taken out, the fire's shape), nothing else
    changed = re.findall(r'class="plan-item changed[^"]*" data-item="(\w+)"', out["changed"])
    assert changed == ["face", "body", "fire"] and 'class="plan-item changed' not in html, changed
    face = plan_item(out["changed"], "face")
    assert ">되돌리기</button>" in face and "베이스의 이 층을 빼고 쉬는 자세로 둡니다" in face, face
    # what the server said of the fire before the make was of the AI's shape: another shape picked, no longer said
    assert "plan-warn" not in plan_item(out["changed"], "fire"), out["changed"]
    # an item the AI rewrote from a comment: 「코멘트 반영」, not marked as changed by the designer
    revised = plan_item(out["revised"], "body")
    assert '<span class="plan-badge"' in revised and ">코멘트 반영</span>" in revised and "changed" not in revised.split(">")[0]
    assert out["revised"].count('class="plan-badge"') == 1, out["revised"]


def test_multi_options_are_checkboxes_and_single_ones_radios():
    html = run("plan-card")["html"]
    body, head, flow = plan_item(html, "body"), plan_item(html, "head"), plan_item(html, "flow")
    assert body.count('type="checkbox"') == 3 and 'type="radio"' not in body, body
    assert "여러 개 고를 수 있습니다. 하나도 고르지 않으면 이 항목은 움직이지 않습니다" in body, body
    assert re.findall(r'data-option="(\w+)"( checked)?', body) == [("shrink", " checked"), ("jump", " checked"), ("shake", "")]
    assert "<b>움츠림</b><br>참는 동안 움츠립니다." in body, body
    assert head.count('type="radio" name="plan-option-head"') == 2 and ">하나만 고릅니다<" in head, head
    # the flow's other flows: dots, the one now first (「지금 안」), each its name and line
    assert re.findall(r'type="radio" name="plan-flow" data-act="flow" data-flow="(\w+)"( checked)?', flow) == \
        [("first", " checked"), ("slow", ""), ("burst", "")], flow
    assert "<b>처음 안</b> (지금 안)" in flow and "<b>천천히 끓어오름</b><br>참는 구간을 길게 두고 천천히 터집니다." in flow, flow
    assert "흐름은 하나만 고릅니다" in flow, flow
    # the ways of what cannot be made as asked: dots, one to pick
    assert html.count('name="plan-ask-0"') == 3, html


def test_choosing_another_flow_applies_at_once_and_clamps_graphics():
    out = run("plan-acts")
    burst = out["burst"]
    assert burst["posts"] == 0, burst  # (no AI asked)
    assert burst["stages"] == [["활활", 0, 45], ["꺼짐", 45, 60]], burst
    assert burst["fire"] == [1, 1], burst  # (the fire's [1, 3] within the two stages it has now)
    # the stages it had go back among the flows in its place, to choose again
    assert burst["flows"] == [["slow", "천천히 끓어오름"], ["first", "처음 안"]], burst
    flow = plan_item(burst["html"], "flow")
    assert "<b>활활</b>: 처음부터 탑니다." in flow and "(0~1.5초)" in flow, flow
    assert re.search(r'data-flow="burst" checked', flow) and 'class="plan-item changed" data-item="flow"' in burst["html"]
    assert "<b>언제</b>: 「꺼짐」 구간에 보입니다" in plan_item(burst["html"], "fire"), burst["html"]
    # the flow item tells the flow chosen (its line), and the first one's words come back with it
    assert burst["summary"] == "폭발 없이 시작부터 불꽃이 타오릅니다." and burst["details"] == [], burst
    assert '<div class="plan-sum">폭발 없이 시작부터 불꽃이 타오릅니다.</div>' in flow, flow
    assert out["back"]["summary"] == "네 구간으로 나눕니다. 폭발은 아주 짧게, 활활 타는 구간을 가장 길게 둡니다.", out["back"]
    back = out["back"]
    assert back["stages"] == [["참음", 0, 12], ["폭발", 12, 18], ["활활", 18, 48], ["가라앉음", 48, 60]], back
    # (the fire's stages as they were with that flow: kept by the card, not left cut to the shorter flow)
    assert back["flows"] == ["slow", "burst"] and back["fire"] == [1, 3], back
    # the length from scratch: the stages and the other flows in the same proportion; a base keeps its own
    length = out["length"]
    assert length["frames"] == 120 and length["stages"] == [[0, 24], [24, 36], [36, 96], [96, 120]], length
    assert length["ends"] == [120, 120] and "<b>연출안 (4초)</b>" in length["html"], length
    assert "plan-item plan-length changed" in length["html"], length["html"]
    assert out["baseLength"] == {"took": False, "frames": 60}, out["baseLength"]


def test_a_way_that_adds_a_graphic_needs_a_refine():
    out = run("plan-acts")
    assert out["start"]["block"] == PLAN_PICK_WAY, out["start"]
    assert out["adds"]["block"] == PLAN_REFINE, out["adds"]
    assert re.search(r'data-way="two_sides" checked><span><b>몸 양옆에 불꽃 두 개</b><br>[^<]*'
                     r'<span class="plan-need">다시 다듬기 필요</span>', out["adds"]["html"]), out["adds"]["html"]
    assert out["picked"]["block"] == "" and "다시 다듬기 필요" not in out["picked"]["html"], out["picked"]
    # nothing of its own kept (every item but the flow's out or the base's, no graphic, no mark)
    assert out["nothing"] == PLAN_NOTHING, out["nothing"]
    # as motion_plan.plan_block: a mark offered is nothing to make till it is picked in the 기호 칸; a base's layer
    # taken out is something (the base without it)
    assert out["offerNotPicked"] == PLAN_NOTHING and out["offered"]["block"] == "", out
    assert out["baseRemoved"] == "", out["baseRemoved"]


def test_comments_are_counted_on_refine_and_sent_with_the_make():
    out = run("plan-acts")
    comments = out["comments"]
    assert comments["refine"] == "다시 다듬기 (코멘트 2)", comments
    # (the boxes stay open through the card drawn again; the designer's words escaped; the locked hint on a graphic's)
    fire, body = plan_item(comments["html"], "fire"), plan_item(comments["html"], "body")
    assert ">&lt;b&gt;뾰족하게&lt;/b&gt;</textarea>" in fire and ">덜 튀게</textarea>" in body, comments["html"]
    assert ">💬 코멘트 1</button>" in fire and "모양과 구간 시간은 「다시 다듬기」에서만 바뀝니다" in fire, fire
    assert "모양과 구간 시간은" not in body and 'maxlength="300"' in body, body
    # 다시 다듬기: the plan as left, the request it was asked with; nothing asked first with the same request
    refined = out["refined"]
    assert refined["confirms"] == 0 and refined["body"]["planRequest"] == "불꽃" == refined["body"]["request"], refined
    # (with the base and the scope the card was asked with: 고칠 범위 emptied and the base box cleared since change nothing)
    assert out["emptyScope"] is True and refined["body"]["base"] == "angry" and "scope" not in refined["body"], refined
    sent = {i["id"]: i["comment"] for i in refined["body"]["plan"]["items"] if i["comment"]}
    assert sent == {"fire": "<b>뾰족하게</b>", "body": "덜 튀게"} and refined["body"]["plan"]["asks"][0]["picked"] == "skip"
    # another request with the card changed: asked first (the plan comes anew whole), the plan's own request told
    anew = out["refinedAnew"]
    assert anew["confirms"] == 1 and anew["body"]["request"] == "불꽃을 더 크게" and anew["body"]["planRequest"] == "불꽃", anew
    # 이대로 만들기: the comment goes with its item
    make = run("plan-make")["posts"][-1]
    assert next(i for i in make["plan"]["items"] if i["id"] == "fire")["comment"] == "불꽃 끝이 더 뾰족하게", make


def test_removing_a_base_item_and_bringing_it_back():
    out = run("plan-acts")
    assert out["removed"]["removed"] is True, out["removed"]
    face = plan_item(out["removed"]["html"], "face")
    assert 'class="plan-item changed removed"' in face and ">되돌리기</button>" in face and "✕ 빼기" not in face, face
    # (taken out: its title, summary and why; its details and choices not shown)
    assert "얼굴의 움직임을 풀어 쓴 문장입니다." not in face and "베이스의 이 층을 빼고 쉬는 자세로 둡니다" in face, face
    assert out["restored"]["removed"] is False, out["restored"]
    face = plan_item(out["restored"]["html"], "face")
    assert ">✕ 빼기</button>" in face and "changed" not in face.split(">")[0], face


def test_the_mark_box_decides_the_base_s_mark_item():
    """The base's 빠직 is out while the 기호 칸 has not got 빠직 (the make leaves it out: motion_plan.held_to_mark), said
    so; 되돌리기 picks 빠직 in the 기호 칸, ✕ empties it (so the make never brings back a mark taken out), and picking it
    there by hand brings the item back too. Going on from a draft the 기호 칸 is fixed: neither button."""
    out = run("plan-acts")
    first = out["angerOut"]
    assert first["removed"] is False and first["mark"] == "", first   # (nothing picked: out, though not taken out)
    item = plan_item(first["html"], "anger_mark")
    assert 'class="plan-item removed"' in item and "기호 칸에서 고르지 않아 빠집니다" in item, item
    assert "「되돌리기」를 누르면 기호 칸에서 「빠직」을(를) 고릅니다" in item and ">되돌리기</button>" in item, item
    back = out["angerBack"]
    assert back["removed"] is False and back["mark"] == back["box"] == "anger", back
    item = plan_item(back["html"], "anger_mark")
    assert "removed" not in item.split(">")[0] and ">✕ 빼기</button>" in item and "기호 칸을 비우고 이 기호를 뺍니다" in item, item
    gone = out["angerRemoved"]
    assert gone["removed"] is True and gone["mark"] == gone["box"] == "", gone
    item = plan_item(gone["html"], "anger_mark")
    assert "✕ 빼기로 기호 칸을 비웠습니다. 기호 칸에서 고르지 않아 빠집니다" in item and ">되돌리기</button>" in item, item
    picked = out["angerPicked"]
    assert picked["removed"] is False and picked["mark"] == "anger", picked
    assert ">✕ 빼기</button>" in plan_item(picked["html"], "anger_mark"), picked["html"]
    fixed = out["angerFixed"]
    item = plan_item(fixed["html"], "anger_mark")
    assert "이어서 고치는 중에는 기호 칸이 시안의 것으로 정해져 있습니다" in item and "되돌리기</button>" not in item, item
    assert "✕ 빼기" not in item and fixed["took"] is False and fixed["mark"] == "", fixed
    js = (ROOT / "catalog" / "studio" / "plan.js").read_text()   # (the sentence the ruling gave, as it is)
    assert '"기호 칸에서 고르지 않아 빠집니다"' in js


def test_the_candidates_are_images_of_the_servers_svgs_only():
    out = run("plan-card")
    fire = plan_item(out["html"], "fire")
    # each candidate a dot with the server's picture, its name and line; the one not an SVG data URL has no picture
    shapes = re.findall(r'<label class="plan-shape( on)?"><input type="radio" name="plan-shape-rocketfire" data-act="shape" '
                        r'data-g="0" data-k="(\d)"( checked)?>(<img src="([^"]*)" alt="">)?<small><b>([^<]*)</b>', fire)
    assert [(k, src, label) for _, k, _, _, src, label in shapes] == [
        ("0", "data:image/svg+xml;base64,PHN2Zy8+", "세 갈래"), ("1", "", "한 줄기"),
        ("2", "data:image/svg+xml;base64,PHN2ZyAvPg==", "두 갈래")], shapes
    assert "javascript:" not in out["html"] and "모양은 하나만 고릅니다. 고른 모양 그대로 그립니다" in fire, fire
    # the AI's words escaped everywhere, a picture's url too
    evil = out["evil"]
    for raw in ("<img src=x", "<b>움츠림", "<i>참음", "<script>", "<u>세", "<b>넘침"):
        assert raw not in evil, raw
    assert "&lt;img src=x onerror=1&gt;" in evil and "&lt;b&gt;움츠림&lt;/b&gt;" in evil and "&lt;i&gt;참음&lt;/i&gt;" in evil
    assert 'src="data:image/svg+xml,&quot;&gt;&lt;script&gt;y&lt;/script&gt;"' in evil, evil
    assert "&lt;img src=x onerror=4&gt;" in evil and "&lt;b&gt;넘침&lt;/b&gt;" in evil, evil


def test_offering_a_mark_sets_the_mark_box():
    out = run("plan-acts")
    offer = plan_item(out["offerCard"], "offer")
    assert '<button type="button" data-act="offer" data-item="offer">기호 칸에서 고르기</button>' in offer, offer
    assert "누르면 기호 칸이 「!」(으)로 바뀝니다" in offer, offer
    offered = out["offered"]
    assert offered["mark"] == "exclaim" and offered["box"] == "exclaim", offered
    assert offered["block"] == "", offered  # (nothing else of its own: the mark picked makes something)


ANEW = "다시 연출안 생성하기"
ANEW_TIP = "지금 연출안을 초기화하고 위의 요청 글로 연출안을 새로 받습니다. 지금 연출안을 고치려면 「다시 다듬기」를 누릅니다"
ANEW_ASKED = {"title": "연출안을 다시 생성할까요?",
              "text": "지금 연출안이 초기화됩니다. 연출안에서 고른 선택지, 뺀 항목, 고른 모양, 코멘트가 모두 사라지고, 위의 요청 글로 "
                      "연출안을 새로 받습니다. 요청 글과 이미지, 베이스, 이력의 시안은 그대로 남습니다.\n\n"
                      "지금 연출안을 고쳐서 쓰려면 「취소」를 누르고 연출안 아래의 「다시 다듬기」를 누르세요.",
              "opts": {"ok": "다시 하기", "cancel": "취소"}}


def test_asking_for_a_plan_with_a_card_open_says_the_card_is_reset_first():
    """With a card open 연출안 받기 reads 「다시 연출안 생성하기」 and asks every time, with 취소 and 다시 하기 (not
    confirm): 취소 sends nothing and keeps the card as left; 다시 하기 sends the ask anew (no plan, no comments) and the
    card goes once the server took it; a refused ask keeps the card; 닫기 gives 연출안 받기 back."""
    out = run("plan-anew")
    assert out["first"] == {"button": {"text": ANEW, "title": ANEW_TIP}, "yeses": 0, "plans": 1, "shown": True}, out["first"]
    cancelled = out["cancelled"]
    assert cancelled["took"] is False and cancelled["yeses"] == [ANEW_ASKED], cancelled
    assert cancelled["plans"] == 1 and cancelled["shown"] is True and cancelled["kept"] is True, cancelled
    assert cancelled["confirms"] == 0 and cancelled["button"]["text"] == ANEW, cancelled
    again = out["again"]
    assert again["took"] is True and again["yeses"] == 2 and again["plans"] == 2 and again["confirms"] == 0, again
    assert again["shown"] is False and again["button"]["text"] == "연출안을 받는 중…", again
    assert again["body"]["request"] == "크게 화나서 머리 위가 폭발" and "plan" not in again["body"], again
    assert "planRequest" not in again["body"], again
    assert out["came"] == {"shown": True, "button": {"text": ANEW, "title": ANEW_TIP}}, out["came"]
    refused = out["refused"]
    assert refused["took"] is False and refused["shown"] is True and refused["yeses"] == 3, refused
    assert refused["button"]["text"] == ANEW and refused["toast"] == "다른 만들기가 돌고 있습니다", refused
    closed = out["closed"]
    assert closed["shown"] is False and closed["button"]["text"] == "연출안 받기" and closed["yeses"] == 3, closed
    assert closed["button"]["title"].startswith("Claude가 먼저 요청을 읽어 연출안"), closed


def test_the_items_the_ai_marks_as_the_requests_core_are_coloured():
    out = run("plan-card")
    fire = plan_item(out["key"], "fire")
    assert re.match(r'<div class="plan-item key[ "]', fire), fire
    assert ('<span class="plan-badge plan-key" title="AI가 이 요청의 핵심으로 고른 항목입니다. 먼저 확인해 보세요">핵심</span>'
            in fire), fire
    for item in ("flow", "face", "body", "head", "anger_mark", "offer"):
        one = plan_item(out["key"], item)
        assert not re.match(r'<div class="plan-item key', one) and "plan-key" not in one, one
    assert "plan-key" not in out["html"] and 'class="plan-item key' not in out["html"]  # (none marked: none coloured)
    css = (ROOT / "catalog" / "viewer.html").read_text()
    assert ".plan-item.key {" in css and ".plan-badge.plan-key {" in css and "--key:" in css


def test_closing_a_changed_card_asks_first():
    close = run("plan-acts")["close"]
    assert close == {"plain": 0, "plainClosed": True, "edited": 1, "editedClosed": True}, close


def test_a_plan_made_is_sent_as_the_designer_left_it():
    out = run("plan-make")  # plan job done -> card -> choices, a way, a shape, a comment -> 이대로 만들기
    plan_post, make = out["posts"][0], out["posts"][-1]
    assert plan_post["base"] == "angry" and "plan" not in plan_post and plan_post["selection"], plan_post
    assert "planRequest" not in plan_post, plan_post  # (asked anew)
    assert make["base"] == "angry" and "scope" not in make and make["request"] == "크게 화나서 머리 위가 폭발", make
    assert out["cardShown"] is True and out["cardAfter"] is True, out  # (the card closes once the make is taken)
    assert out["chipKept"] is True and "fromDraft" not in make, out  # (a draft gone on from after the plan came stays)
    assert out["refine"] == "다시 다듬기 (코멘트 1)", out
    plan = make["plan"]
    items = {i["id"]: i for i in plan["items"]}
    assert [o["on"] for o in items["body"]["options"]["list"]] == [True, False, False], items["body"]
    assert [o["on"] for o in items["head"]["options"]["list"]] == [False, True], items["head"]
    assert plan["asks"][0]["picked"] == "head_ring" and plan["graphics"][0]["picked"] == 2, plan
    # the plan as the server gave it otherwise: its fields, nothing of the page's own
    assert set(plan) == {"read", "frames", "stages", "flows", "items", "graphics", "asks"}, plan.keys()
    assert "selection" not in make and "brief" not in make, make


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
    # the card lights the graphic picked (its item and 「프리뷰에서 고르는 중」), and marks the one moved as changed
    assert re.search(r'data-act="pick" data-g="2" aria-pressed="true">프리뷰에서 고르는 중<', out["pickedCard"]), out["pickedCard"]
    assert re.search(r'class="plan-item changed picked" data-item="fire"', out["changedCard"]), out["changedCard"]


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
    assert out["planBody"]["scope"] == out["scope"] and out["planBody"]["area"] == out["area"], out["planBody"]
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


def test_a_plan_made_sends_the_area_and_the_scope_it_was_asked_with():
    out = run("area-nobox")
    assert out["area"] and out["cardOn"]["plan"] and out["cardOn"]["area"] == out["area"], out["cardOn"]
    assert out["cardOff"]["plan"] and "area" not in out["cardOff"], out["cardOff"]    # (turned off with the card open)
    # (the plan was asked with only some parts: its make goes with them, as the server cleaned the plan with them)
    assert out["cardOn"]["scope"] == out["drawn"], out["cardOn"]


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
    # the bodies: the make, the plan and the card's 이대로 만들기
    assert out["make"]["mark"] == "anger" and out["make"]["scope"] == out["scope"], out["make"]
    assert out["planBody"]["mark"] == "anger" and out["planBody"]["scope"] == out["scope"], out["planBody"]
    assert out["cardMake"]["mark"] == "anger" and out["cardMake"]["plan"], out["cardMake"]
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


def test_a_plan_with_the_mark_brought_in_draws_it_at_its_own_size():
    """The card says 「원래 크기」 of the mark brought in (size own: not resized); on the preview its shapes are drawn
    at its place, and its circle is as big as it is drawn (its extent's diagonal), not a mark's size."""
    out = run("mark-card")
    card = out["card"]
    assert "<b>어디·크기</b>: 기호 자리에서 (1, 0.3)r · 원래 크기." in plan_item(card, "anger_g"), card
    assert "<b>어디·크기</b>: 기호 자리 · 기호만큼." in plan_item(card, "note_g"), card  # (the other mark at a mark's size)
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


def test_a_plan_with_the_mark_brought_in_and_a_box_shows_it_as_an_effect_filling_the_box():
    """Asked with 「사용자 설정」's box the plan has the mark brought in as an effect whose box is the area: the card
    says its area (6×6 r) and no size, and the preview draws the mark filling that box (the spot [350, 190], r 30)."""
    out = run("mark-card")
    anger = plan_item(out["boxCard"], "anger_g")
    assert "<b>어디·크기</b>: 기호 자리 기준 6×6r 영역" in anger and "원래 크기" not in anger, anger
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
    assert "mark" not in out["plan"] and out["plan"]["fromDraft"] == "d2", out["plan"]
    assert out["cleared"] == out["start"], out


def test_a_face_that_cannot_be_had_says_why_there_are_no_marks():
    out = run("mark-fail")
    assert out["failed"]["options"] == [["", "선택 안 함 · 기호를 보일 수 없습니다"]], out
    assert "기준점을 받지 못해 기호를 보일 수 없습니다" in out["failed"]["title"] and "얼굴을 읽지 못했습니다" in out["failed"]["title"], out
    assert out["had"]["options"] == 11 and "받지 못해" not in out["had"]["title"], out  # (another avatar: had)


def test_going_on_from_a_draft_asks_its_plan_with_it():
    out = run("continue-plan")
    assert out["posts"][-1]["fromDraft"] == "d1" and out["card"]  # (the plan job asked with the draft)
    # (and with its plan, the plan the new request changes, and the request it was asked with)
    assert out["posts"][-1]["planRequest"] == "불꽃" and out["posts"][-1]["plan"]["items"][0]["id"] == "flow", out["posts"][-1]
    assert out["chip"] is False and out["partChips"] is True, out  # (still going on from v1, its chips shown)


def test_going_on_from_another_draft_closes_a_card_of_the_draft_before():
    """A card bound to v1 (its own plan, or one the AI gave going on from it) is not v2's: 「이어서 고치기」 on v2 closes
    it, so 「이대로 만들기」 never makes from v1 while the chip says v2."""
    out = run("continue-other")
    assert out["own"] is True and out["afterOwn"]["card"] is True and "v2" in out["afterOwn"]["chip"], out
    assert out["asked"] is True and out["afterAsked"] is True, out


def test_going_on_from_a_draft_with_a_plan_opens_its_own_plan_without_asking_the_ai():
    """「이어서 고치기」 of a draft made from a plan opens the card with that plan as the designer left it (no AI call, its
    graphics not edited on the preview, its shapes with no pictures); a choice changed and 이대로 만들기 sends it going on
    from the draft; 다시 다듬기 asks the AI with the draft and the plan. A draft kept before plans opens no card: its
    request is put back in the box."""
    out = run("continue-own")
    assert out["card"] is True and out["asked"] == 0, out
    assert out["askLabel"] == "연출안 받기", out  # (its card goes with the ask: not thrown away)
    # every item opens folded: its title row (title, 💬, ✕ / 되돌리기) and its summary only; the length, the ask and the
    # buttons as ever
    folded = out["folded"]
    for item in ("flow", "face", "body", "head", "fire", "anger_mark", "offer"):
        one = plan_item(folded, item)
        assert re.match(r'<div class="plan-item[^"]* folded"', one), one
        assert 'data-act="fold"' in one and 'aria-expanded="false"' in one and 'class="plan-sum"' in one, one
        assert "plan-desc" not in one and "plan-ck" not in one and "plan-rd" not in one and "plan-shape" not in one, one
        assert "<textarea" not in one and "plan-src" not in one, one
    assert ">💬 코멘트 1</button>" in plan_item(folded, "fire") and ">되돌리기</button>" in plan_item(folded, "face")
    assert "그대로는 만들 수 없는 요청" in folded and 'data-act="make"' in folded and "plan-length" in folded, folded
    assert "바뀜" not in folded and "새 항목" not in folded, folded
    # a title row pressed opens and folds its item, kept through the card drawn again; 💬 opens a folded item's box
    assert out["headOpen"] == {"head": True, "body": False} and out["headFolded"] is False, out
    assert out["commentOpens"] == {"open": True, "box": True}, out
    # the preview plays the draft gone on from (shown in 이력 as when picked), not the avatar at rest
    assert out["shown"] == {"shown": 1, "holds": False, "play": False}, out
    html = out["html"]
    assert 'class="plan-item changed' not in html, html  # (as left: nothing marked)
    face, fire = plan_item(html, "face"), plan_item(html, "fire")
    # its shapes drawn and what was said of them, as the server gave them with the draft (the picture that is none of
    # the server's left out as ever)
    assert re.findall(r'<img src="([^"]*)"', fire) == ["data:image/svg+xml;base64,PHN2Zy8+",
                                                      "data:image/svg+xml;base64,PHN2ZyAvPg=="], fire
    assert '<div class="plan-warn">「머리 위로 솟구치는 불꽃」의 영역이 화면 밖으로 넘칩니다</div>' in fire, fire
    assert 'class="plan-item removed"' in face and ">되돌리기</button>" in face, face
    assert ">불꽃 끝이 더 뾰족하게</textarea>" in fire and ">💬 코멘트 1</button>" in fire, fire  # (its box open)
    assert re.search(r'data-way="head_ring" checked', html) and "프리뷰에서 고르기" not in html, html
    assert "v1의 연출안" in out["status"] and out["overlay"] is True, out
    assert out["marked"] == 1, out
    make = out["make"]
    assert make["fromDraft"] == "d1" and make["base"] == "angry" and make["request"] == "불꽃", make  # (the box empty)
    items = {i["id"]: i for i in make["plan"]["items"]}
    assert items["face"]["removed"] is True and items["fire"]["comment"] == "불꽃 끝이 더 뾰족하게", items
    assert [o["on"] for o in items["body"]["options"]["list"]] == [True, True, True], items["body"]
    assert out["after"] == {"card": True, "chip": True, "scope": True}, out  # (taken: the base box is the designer's again)
    refine = out["refine"]
    assert refine["fromDraft"] == "d1" and refine["plan"]["items"][1]["removed"] is True, refine
    assert refine["planRequest"] == "불꽃", refine
    assert out["refined"] == {"own": None, "face": True}, out
    # ✕ closes the draft's card with the chip; 고칠 범위's list stays, base or none
    assert out["scope"] == [True, True] and out["cancelled"] == {"card": True, "scope": True, "base": ""}, out
    assert out["faces"] == [None, None, True], out  # (a face with no anchor known is no face to draw on)
    # a draft kept before plans: no card, its request back in the box (to ask a plan anew)
    assert out["old"] == {"card": True, "plan": None, "request": "옛 지시서의 요청", "chip": "v9를 이어서 고치는 중"}, out["old"]


def test_the_draft_shown_plays_from_the_start_with_or_without_a_card():
    """「모션 재생」 plays the draft shown in 이력 from the start at any time (shut with none shown); 이어서 고치기 shows and
    plays the draft gone on from (its own card has no new graphics: no boxes over it); a card with new graphics holds
    the avatar at rest till 「모션 재생」, which plays under it without its boxes, and 「프리뷰에서 고르기」 or a new card
    gives the preview back to the card."""
    out = run("continue-play")
    assert out["none"] == {"disabled": True, "previews": 0}, out["none"]
    no_plan = out["noPlan"]
    assert no_plan["shown"] == 2 and no_plan["playing"] is True and no_plan["card"] is False, no_plan
    assert no_plan["last"] == "d2" and no_plan["play"] is False, no_plan
    own = out["own"]
    assert own["shown"] == 1 and own["card"] is True and own["holds"] is False and own["playing"] is True, own
    assert own["overlay"] is True and own["last"] == "d1" and "v1의 연출안을 고치는 중" in own["status"], own
    fresh = out["fresh"]
    assert fresh["holds"] is True and fresh["playing"] is False and fresh["stilled"] is True, fresh
    assert fresh["overlay"] is False and "점선 상자와 원을 끌어" in fresh["status"], fresh
    replay = out["replay"]
    assert replay["holds"] is False and replay["playing"] is True and replay["overlay"] is True, replay
    assert replay["started"] == 1 and replay["autoplay"] is True and replay["card"] is True, replay
    assert replay["status"].startswith("v1 · 1.0초") and "새 그림의 상자를 그리지 않습니다" in replay["status"], replay
    other = out["other"]
    assert other["shown"] == 2 and other["status"].startswith("v2 · 1.0초") and other["playing"] is True, other
    for back in (out["picked"], out["reopened"]):
        assert back["holds"] is True and back["playing"] is False and back["overlay"] is False, back
    # (the press while it played only brought the boxes back: the fire, picked when the card opened, stays picked)
    assert replay["lit"] == "rocketfire" and out["picked"]["lit"] == "rocketfire", out["picked"]
    assert out["noCard"]["started"] == 1 and out["noCard"]["playing"] is True and out["noCard"]["card"] is False, out


def test_a_new_plan_going_on_from_a_draft_opens_what_changed_and_folds_the_rest():
    """「연출안 받기」 going on from a draft made from a plan sends that plan (its own card as the designer left it, a
    comment too) with the draft's request; the card that comes folds the items as they were, opens the changed ones
    with 「바뀜」 and the new ones with 「새 항목」 (the flow by its stages). Not going on from a draft, nothing is sent
    or marked."""
    out = run("continue-diff")
    assert out["confirms"] == 0, out  # (the card's changes go with the plan: nothing lost)
    assert out["sent"] == {"fromDraft": "d1", "planRequest": "불꽃", "request": "불꽃을 더 크게, 몸은 부르르",
                           "fire": "불꽃을 더 크게", "face": True}, out["sent"]
    state = out["state"]
    assert state["own"] is None and sorted(state["folded"]) == ["anger_mark", "face", "flow", "head", "offer"], state
    assert state["diff"] == [["body", "changed"], ["fire", "changed"], ["sparkle", "new"]], state
    # the face the AI left as it was keeps the designer's removal (folded, not 바뀜, nothing marked yellow, nothing to
    # lose); the fire the AI changed has the AI's shape picked
    assert state["face"] is True and state["firePicked"] == 0 and state["edited"] is False, state
    assert out["yellow"] == 0, out
    html = out["card"]
    for item in ("body", "fire"):
        one = plan_item(html, item)
        assert '<span class="plan-badge plan-diff"' in one and ">바뀜</span>" in one and "folded" not in one.split(">")[0], one
    sparkle = plan_item(html, "sparkle")
    assert ">새 항목</span>" in sparkle and "&lt;b&gt;반짝&lt;/b&gt; 눈" in sparkle and "<b>반짝" not in sparkle, sparkle
    for item in ("flow", "face", "head", "anger_mark", "offer"):
        one = plan_item(html, item)
        assert "folded" in one.split(">")[0] and "바뀜" not in one and "새 항목" not in one, one
    assert out["playing"] == {"holds": False, "shown": 1}, out  # (no new graphics: the draft plays)
    # asked again going on from the draft: its plan sent; the flow marked by its stages; the fire the AI left as it was
    # keeps the shape the designer had picked, the face its removal
    second = out["second"]
    assert second["sent"] == "불꽃" and second["plan"] is True, second
    assert second["diff"] == [["flow", "changed"], ["head", "changed"]], second
    assert second["face"] is True and second["firePicked"] == 2 and second["edited"] is False and second["yellow"] == 0, second
    assert out["fresh"] == {"plan": False, "folded": 0, "diff": 0}, out["fresh"]


def test_the_page_has_the_play_button_above_the_save():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    side = html[html.index('id="create-side-col"'):html.index('id="panel-acting"')]
    play = re.search(r'<button type="button" id="btn-create-play" disabled title="([^"]*)">([^<]*)</button>\s*'
                     r'<button type="button" class="primary" id="btn-create-save"', side)
    assert play and play.group(2) == "모션 재생", side
    assert play.group(1) == "이력에서 고른 시안의 모션을 처음부터 재생합니다"
    assert side.index('id="create-history"') < side.index('id="btn-create-play"')


def test_the_maker_puts_the_preview_left_the_request_middle_and_the_base_with_the_history_right():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    main = html[html.index('id="create-main"'):html.index('id="panel-acting"')]
    stage, middle, side = main.index('id="create-stage"'), main.index('id="create-request-col"'), main.index('id="create-side-col"')
    assert stage < middle < side
    for id_ in ("create-request", "create-image-file", "btn-create-plan", "btn-create-make", "create-plan"):
        assert middle < main.index(f'id="{id_}"') < side, id_
    for id_ in ("create-base", "btn-create-import", "create-mark", "create-scope", "create-style", "create-history",
                "btn-create-save", "btn-create-export", "btn-create-v1"):
        assert side < main.index(f'id="{id_}"'), id_
    assert "minmax(280px, 1fr) minmax(360px, 1.3fr) minmax(280px, 1fr)" in html


def test_the_page_has_the_plan_buttons_the_card_and_the_overlay():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    assert html.index('id="create-base"') < html.index('id="create-mark"') < html.index('id="create-scope"')
    assert html.index('id="create-request"') < html.index('id="create-base"')  # (the request column stands before the base column)
    assert re.search(r'<label[^>]*for="create-mark"[^>]*>기호</label>', html)
    assert re.search(r'class="primary" id="btn-create-plan"[^>]*>연출안 받기<', html)
    assert re.search(r'id="btn-create-make"[^>]*>바로 만들기<', html)
    assert html.index('id="create-stage"') < html.index('id="create-request"') < html.index('id="create-plan"')
    # (the maker's brief card is gone; the 아이템 tab has a 지시서 card of its own, in its own panel)
    maker = html[html.index('id="panel-create"'):html.index('id="panel-acting"')]
    assert "create-brief" not in maker and "지시서" not in maker, "the brief's card is gone"
    # the overlay is over the preview (in its holder, moved into the maker with it)
    holder = re.search(r'<div class="frame-holder">(.*?)</div>\s*<div class="player-wrap"', html, re.S).group(1)
    assert 'id="frame"' in holder and re.search(r'id="brief-overlay"[^>]*\bhidden\b', holder), holder
    boot = (ROOT / "catalog" / "studio" / "boot.js").read_text()  # (the scripts' order: boot.js puts them in)
    assert boot.index('"studio/create.js"') < boot.index('"studio/plan.js"') < boot.index('"studio/brief.js"') \
        < boot.index('"studio/main.js"')
    # the card's code is plan.js's; brief.js keeps the preview's overlay only
    brief = (ROOT / "catalog" / "studio" / "brief.js").read_text()
    for gone in ("briefCardHtml", "briefAct", "briefBlock", "openBrief", "createBrief", "step-edge", "ignoreImpossible"):
        assert gone not in brief, gone
    create = (ROOT / "catalog" / "studio" / "create.js").read_text()
    assert "api/motion-brief" not in create and '"api/motion-plan"' in create and "createChoices" not in create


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
    # the GIF export is right under it, shut the same way, and goes to its own endpoint
    assert html.index('id="btn-create-export"') < html.index('id="btn-create-gif"') < html.index('id="btn-create-v1"')
    gif = re.search(r'<button type="button" id="btn-create-gif"([^>]*)>GIF로 내보내기</button>', html)
    assert gif and re.search(r"\bdisabled\b", gif.group(1)), gif
    assert ('title="보고 있는 시안을 편집 탭의 아바타에 입힌 GIF로 내보냅니다(output/ 아래 새 폴더). '
            '공유해서 확인하는 용도이고 다시 가져올 수는 없습니다"') in gif.group(1)
    assert re.search(r'<button type="button" id="btn-create-export"[^>]*>Lottie 내보내기</button>\s*'
                     r'<button type="button" id="btn-create-gif"', html), "right under 「Lottie 내보내기」, no button between"
    assert '"api/motion-create/export-gif"' in js and '$("btn-create-gif").onclick = exportGif' in js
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
    # (where it went in a notice that opens the Finder, not a toast)
    assert done["note"] == {"text": "Lottie를 저장했습니다", "path": "output/2026-11-12_01/draft_v1.json"}, done
    assert "저장했습니다" not in (done.get("toast") or ""), done
    assert done["button"] == {"disabled": False, "text": "Lottie 내보내기"}, done
    assert out["askedAgain"] == {"previews": 2, "posts": 2}, out  # (no cache: asked, then exported)
    assert out["failed"] == {"toast": "내보내지 못했습니다: 디스크가 가득 찼습니다", "notes": 2,  # (no notice for it)
                             "button": {"disabled": False, "text": "Lottie 내보내기"}}, out["failed"]
    assert out["noFace"]["posts"] == 0 and "모션을 지원하지 않아 내보낼 수 없습니다" in out["noFace"]["toast"], out["noFace"]


def test_the_draft_shown_is_exported_as_a_gif_from_the_same_preview():
    """「GIF로 내보내기」 is shut and open as 「Lottie 내보내기」 is, sends the same Lottie (the preview in the cache, no second
    ask) to its own endpoint without the draft's id (a GIF carries no motion), and says where the GIF is. Either export
    going shuts both buttons, and the one going says so."""
    out = run("export-draft")
    assert out["gifNoDraft"] == {"disabled": True, "text": "GIF로 내보내기"} and out["noDraftPosts"] == 0, out
    assert out["gifWithDraft"] == {"disabled": False, "text": "GIF로 내보내기"}, out
    assert out["gifWhileGoing"] == {"gif": {"disabled": True, "text": "GIF 만드는 중…"},
                                    "lottie": {"disabled": True, "text": "Lottie 내보내기"}}, out["gifWhileGoing"]
    assert out["gifPostsWhileGoing"] == {"gifs": 1, "lottie": 0}, out["gifPostsWhileGoing"]  # (pressed again: nothing more sent)
    done = out["gifDone"]
    assert done["post"] == {"motion": "draft_v1", "lottie": {"op": 30, "fr": 30, "layers": [{"nm": "face"}]}}, done
    assert done["previews"] == 0, done  # (the cached preview: no second ask)
    assert done["note"] == {"text": "GIF를 저장했습니다", "path": "output/2026-11-12_02/draft_v1.gif"}, done
    assert done["gif"] == {"disabled": False, "text": "GIF로 내보내기"}, done
    assert done["lottie"] == {"disabled": False, "text": "Lottie 내보내기"}, done
    assert out["gifFailed"] == {"toast": "내보내지 못했습니다: Lottie를 그리지 못했습니다", "gifs": 2,
                                "gif": {"disabled": False, "text": "GIF로 내보내기"},
                                "lottie": {"disabled": False, "text": "Lottie 내보내기"}}, out["gifFailed"]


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
    assert after["chip"] is True and after["plan"] is True, after
    assert after["focus"] == before["focus"] + 1, (before, after)
    # going on from a draft with its card open: both end, the base box is free again
    assert out["continuing"]["chip"] is False and out["continuing"]["baseDisabled"] is True and out["continuing"]["plan"] is False, out["continuing"]
    fresh = out["fromDraft"]
    assert fresh["mode"] == "create" and fresh["chip"] is True and fresh["card"] is True and fresh["plan"] is True, fresh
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


# ---------------------------------------------------------------- 헤어 (items.js, itemedit.js for a hair)
def test_the_hair_tab_lists_hairs_and_its_bar_says_what_moves():
    """헤어 has one slot (no chips). A hair picked asks the server once what it does (every hair bends by default) and
    the bar says it per part; 수정 waits for it, and a hair too short to bend has it shut. A hair a designer changed
    reads 「고침 · 」 first."""
    out = run("hair-list")
    assert out["chips"] is True, out
    assert out["loading"] == {"hidden": False, "name": "헤어 · hair017", "state": "불러오는 중…", "button": "수정",
                              "disabled": True}, out["loading"]
    assert out["long"] == {"hidden": False, "name": "헤어 · hair017", "state": "앞머리 따라 출렁 보통 · 뒷머리 따라 출렁 보통",
                           "button": "수정", "disabled": False, "asked": 1}, out["long"]
    assert out["again"] == 1, out  # (asked once a hair)
    assert out["short"]["state"] == "짧아서 움직이지 않음" and out["short"]["disabled"] is True, out["short"]
    assert out["saved"] == "고침 · 앞머리 움직이지 않음 · 뒷머리 따라 출렁 세게, 바람 약하게", out["saved"]


def test_a_hair_the_server_did_not_tell_is_asked_again():
    """The server did not answer for a hair: the bar says so and 수정 stays open (the editor asks again); picked again,
    the hair is asked again and the bar says what it does (a failure is not kept as the answer)."""
    out = run("hair-retry")
    assert out["failed"] == {"state": "불러오지 못했습니다: 서버가 응답하지 않습니다", "disabled": False, "asked": 1}, out
    assert out["retrying"] == "불러오는 중…", out
    assert out["again"] == {"state": "앞머리 따라 출렁 보통 · 뒷머리 따라 출렁 보통", "disabled": False, "asked": 2}, out


def test_the_hair_editor_previews_a_motion_and_picks_no_place():
    """The editor on a hair: 「아바타에 입혀 보기」 by default (a hair alone is hard to read), a box of the studio's motions
    to preview it in (the server's pick first), the card's parts moving whole (no boxes to pick, no side), a strength
    picked sent with the save. An accessory opened after it is alone again, with no motion box."""
    out = run("hair-editor")
    o = out["opened"]
    assert o["tab"] == "hairitems" and o["hidden"] is False and o["value"] == "tease", o
    assert o["options"] == [["tease", "놀리기"], ["hop", "폴짝"]] and o["alone"] is False and o["motion"] == "tease", o
    assert "앞머리 따라 출렁 보통" in o["item"], o
    assert out["card"] == {"whole": True, "pick": False, "side": False}, out["card"]
    assert out["hop"] == "hop", out
    assert out["saved"] == {"item": "hair017", "strength": "strong"}, out["saved"]
    assert out["accessory"] == {"hidden": True, "alone": True, "motion": False, "tab": "bodyitems"}, out["accessory"]


# ---------------------------------------------------------------- 악세사리 · 바디템 (items.js)
def test_an_accessory_with_no_motion_is_recommended_one():
    """「자동 추천」 is on the bar of an accessory with no motion (not one that moves, not a hair): pressed, the item editor
    opens on it, the request box gets the recommend request and a plan is asked with it; the card comes as Claude's and
    nothing is saved."""
    out = run("item-recommend")
    assert out["shut"] == {"hidden": False, "disabled": True, "title": "API 키가 없습니다. 「연결 설정」에서 넣어 주세요"}, out
    assert out["still"] == {"hidden": False, "disabled": False} and out["moving"]["hidden"] is True, out  # (drawn again)
    assert out["mode"] == "itemedit" and out["request"] == out["recommend"], out
    assert out["body"] == {"item": "backitem004", "request": out["recommend"]}, out["body"]
    assert "느리고 잔잔하게" in out["recommend"] and "1~2곳" in out["recommend"], out["recommend"]
    assert out["came"] == {"fromAi": True, "request": out["recommend"], "saves": 0}, out["came"]
    assert out["hair"] is True, out


def test_the_item_tabs_list_their_items_and_a_bar_opens_on_the_one_picked():
    """An item picked opens the bar at the bottom, as the 아바타 tab's: the slot and the item, whether it moves, 생성 or
    수정; ✕ closes it; another tab lets the pick go. With nothing picked the list's preview is 편집's avatar whole as a grey
    silhouette, no item on it (its left column shows the item picked: test_the_item_lists_preview_the_item_picked); the
    item picked is asked of the server once, for its preview."""
    out = run("item-list")
    assert out["first"]["hidden"] is True, out["first"]  # (nothing picked: no bar, not an empty one)
    assert out["previewed"] == 1 and out["ghost"] == {"item": False, "box": None, "only": None}, out  # (the silhouette)
    assert out["still"] == {"hidden": False, "name": "백아이템 · backitem004", "state": "모션 없음", "button": "생성",
                            "picked": "backitem004", "infos": 1}, out["still"]
    assert out["moving"] == {"hidden": False, "name": "백아이템 · backitem004", "state": "모션 있음 · 날개 파닥임",
                             "button": "수정"}, out["moving"]
    assert out["closed"] is True and out["otherTab"] == {"picked": None, "hidden": True}, out


def test_the_item_lists_preview_the_item_picked():
    """헤어 · 악세사리 · 바디템's list has the preview column: a hint till an item is picked, then the item picked moving as
    it is saved, as the editor opens it (an accessory alone, a hair on 편집's avatar in the motion the server picks),
    the player under it; the one shown is not asked again. Whether it moves is its saved settings' (an effect alone,
    bubbles, is no part on its card but moves); one with no motion, or a hair too short to bend, is drawn all the same
    with a line saying so."""
    out = run("list-preview")
    assert out["before"] == {"hint": "아이템을 고르면 그 아이템의 모션을 여기서 보여 줍니다", "player": False, "previews": 0}, out
    assert out["picked"] == {"hint": "", "player": True, "previews": 1, "item": "backitem004", "alone": True,
                             "motion": False, "parts": 2}, out["picked"]
    assert out["again"] == 1, out
    assert out["effect"] == {"hint": "", "player": True, "previews": 2}, out["effect"]
    assert out["none"] == {"hint": "이 아이템은 모션이 없습니다. 「생성」으로 만듭니다", "player": True, "previews": 3}, out["none"]
    assert out["otherTab"]["hint"].startswith("아이템을 고르면") and out["otherTab"]["player"] is False, out["otherTab"]
    assert out["hair"] == {"hint": "", "player": True, "previews": 4, "item": "hair017", "alone": False,
                           "motion": "tease"}, out["hair"]
    assert out["short"] == {"hint": "이 헤어는 짧아서 휘지 않습니다(고개와 함께만 움직입니다)", "player": True,
                            "previews": 5}, out["short"]


def test_an_item_lists_preview_is_a_still_with_a_ring_while_it_is_made():
    """While the item picked is asked and its preview made, the list's preview is its still picture with the ring over
    it: an accessory alone cut to its area (white till the area is told), a hair on 편집's face and hair; the ring goes
    when it plays, or when it fails (said)."""
    out = run("list-still")
    assert out["asking"] == {"busy": True, "stills": 0, "hint": True}, out["asking"]
    face = {"faceexpression": "faceexpression001-01"}
    assert out["making"] == {"busy": True, "player": False, "still": {
        "sel": {**face, "hair": "hair001", "bditem": "backitem004"}, "box": [30, 30, 510, 370], "only": True}}, out["making"]
    assert out["keeps"] == [True, False], out  # (the item's parts alone)
    assert out["shown"] == {"busy": False, "played": 1, "player": True}, out["shown"]
    on_avatar = {"sel": {**face, "hair": "hair017"}, "box": None, "only": False}
    assert out["hairAsking"] == {"busy": True, "still": on_avatar}, out["hairAsking"]
    assert out["hairMaking"] == {"busy": True, "still": on_avatar}, out["hairMaking"]
    assert out["hairPlayed"] is False, out
    assert out["failed"]["busy"] is False and out["failed"]["hint"].startswith("프리뷰를 만들지 못했습니다"), out["failed"]


def test_the_item_editors_preview_is_a_still_with_a_ring_while_it_is_made():
    """Each time the editor asks for its preview (opened, the card changed, the view switched) the still picture is
    drawn with the ring over it, the item alone cut to the area its last preview had; 「모션 재생」 waits for it."""
    out = run("editor-still")
    alone = {"box": [7, 281, 540, 541], "only": True}
    assert out["opening"] == {"busy": True, "still": alone, "mode": "itemedit", "play": True}, out["opening"]
    assert out["opened"] == {"busy": False, "play": False}, out["opened"]
    assert out["again"] == {"busy": True, "still": alone}, out["again"]
    assert out["avatar"] == {"busy": True, "still": {"box": None, "only": False}}, out["avatar"]
    assert out["avatarPlayed"] is False, out


def test_the_item_bars_delete_takes_the_items_motion_out_once_agreed():
    """An item that moves has a red 「삭제」 by 수정. It asks first (no: nothing sent); yes saves no settings for the item
    (an accessory: rules {}, out of accessory_parts.json; a hair: both parts off) and asks the item anew. An item that
    does not move (no settings, a hair with both parts off) has 생성 and no 「삭제」; a hair too short to bend neither."""
    out = run("item-delete")
    assert out["moving"] == {"del": True, "button": "수정"}, out["moving"]
    assert out["cancelled"] == {"asked": 1, "saves": 0}, out["cancelled"]
    assert out["deleted"]["save"] == {"item": "backitem004", "rules": {}}, out["deleted"]
    assert out["deleted"]["askedAgain"] == 1 and "삭제" in out["deleted"]["toast"], out["deleted"]
    assert out["none"] == {"del": False, "button": "생성"}, out["none"]
    assert out["hair"] == {"del": True, "button": "수정"}, out["hair"]
    off = {"follow": "off", "wind": None}
    assert out["hairDeleted"] == {"asked": 1, "save": {"item": "hair017", "settings": {"front": off, "back": off}}}, out
    assert out["hairOff"] == {"del": False, "button": "생성"}, out["hairOff"]
    assert out["short"] == {"del": False, "button": "수정"}, out["short"]


def test_the_item_tabs_show_their_slots_and_an_items_saved_motion_as_a_plan():
    """악세사리 shows 헤드웨어 · 헤드템 · 페이스템, 바디템 아이템 · 백아이템; an item picked opens its saved motion as a plan
    card: each part in a sentence, 「지금 있는 움직임」, its one choice 「지금 그대로」 (the server's sentence not said twice).
    The AI's card marks 핵심, says each choice's move in the server's words, and its words are escaped; the button
    reads 「다시 연출안 생성하기」 over it. Another tab's slots: the item goes."""
    out = run("item-card")
    assert out["acc"] == [["헤드웨어", True], ["헤드템", False], ["페이스템", False]], out["acc"]
    assert out["body"] == [["아이템", True], ["백아이템", False]], out["body"]
    assert out["title"] == "백아이템 · backitem004" and out["button"] == "연출안 받기", out
    saved = out["saved"]
    left = plan_item(saved, "p1")
    assert '<span class="plan-tag" title="이 아이템이 지금 하는 움직임입니다">지금 있는 움직임</span>' in left, left
    assert "<b>지금 그대로</b><br>저장된 움직임을 그대로 둡니다" in left and "item-said" not in left, left
    assert "참고: 지금 이 아이템이 쓰는 「날개 파닥임」 움직임입니다" in left, left
    assert "프리뷰 박스 1개 · 화면 왼쪽만" in left and 'data-act="pick"' in left and ">프리뷰에서 고르기</button>" in left, left
    assert 'name="item-side-p1"' in left and "가운데에 걸친 그림은 한쪽만" in left, left  # (an element across the middle)
    # (저장 and 되돌리기 are the editor's, in its right column: the card keeps 다시 다듬기)
    assert "저장된 움직임입니다" in saved and 'data-act="save"' not in saved and 'data-act="refine"' in saved, saved
    ai = out["ai"]
    assert re.search(r'<div class="plan-item key[ "][^>]*data-item="p1"', ai) and "plan-key" not in plan_item(ai, "p2"), ai
    assert '<span class="item-said">→ &lt;u&gt;말&lt;/u&gt;</span>' in ai, ai
    for raw in ("<img src=x", "<b>왼쪽", "<i>크게", "<u>말", "<script>", "<s>고침"):
        assert raw not in ai, raw
    assert "그대로는 만들 수 없는 요청: 「&lt;script&gt;x&lt;/script&gt;」" in ai and 'name="item-ask-0"' in ai, ai
    assert out["aiButton"] == "다시 연출안 생성하기", out
    assert out["otherTab"] == {"info": None, "card": None}, out["otherTab"]


def test_the_item_cards_choices_preview_at_once_and_stop_a_save_as_the_server_would():
    """A choice, ✕, the side and the places picked on the preview's boxes change the card and the preview with no AI
    (the card's plan sent); a part with no place moves nothing (left out of the preview) and stops 저장, then an ask
    with no way picked; 저장 sends the plan and opens the saved settings' card again; 되돌리기 brings that back."""
    out = run("item-acts")
    option = out["option"]
    assert option["previews"] == 1 and option["body"]["item"] == "backitem004", option
    on = [o["id"] for o in option["body"]["plan"]["items"][0]["options"] if o["on"]]
    assert on == ["now"] and re.search(r'<div class="plan-item key changed"[^>]*data-item="p1"', option["card"]), option
    assert out["removed"]["removed"] is True and "뺀 부분입니다. 저장하면 이 움직임이 없어지고" in out["removed"]["card"], out["removed"]
    assert out["side"] == ""
    pick = out["pick"]
    assert pick["focus"] == "p1" and pick["overlay"] is False and pick["boxes"].count('class="el on"') == 1, pick
    assert out["picked"] == [1, 2]  # (the smaller box under the press: the star)
    assert out["empty"] == {"previewed": ["p2"], "block": "왼쪽 날개: 움직일 곳을 프리뷰에서 하나 이상 골라 주세요"}, out["empty"]
    assert out["emptySave"] == {"posts": 0, "toast": "왼쪽 날개: 움직일 곳을 프리뷰에서 하나 이상 골라 주세요"}, out["emptySave"]
    assert out["askBlock"] == "그대로 만들 수 없는 요청의 만들 방법을 골라 주세요" and out["wayBlock"] == "", out
    assert out["comment"] == "다시 다듬기 (코멘트 1)", out
    save = out["save"]
    assert save["item"] == "backitem004" and save["plan"]["asks"][0]["picked"] == "body", save
    assert save["plan"]["items"][1]["comment"] == "더 천천히" and save["plan"]["items"][0]["elements"] == [1], save
    assert out["afterSave"] == {"infos": 2, "fromAi": True, "saved": True}, out["afterSave"]  # (the card stays)
    assert out["edited"] is False and out["reverted"] is True, out


def test_asking_for_an_items_plan_and_refining_it():
    """연출안 받기 sends the item and the request (no card); over the AI's card the button reads 「다시 연출안 생성하기」
    and asks first (취소 sends nothing); 다시 다듬기 sends the card as left with its comments and the request it was
    asked with; the saved card changed asks first too; refined by its comments alone it goes with a request of its own."""
    out = run("item-ask")
    assert out["first"] == {"took": True, "yeses": 0} and out["body"] == {"item": "backitem004", "request": "날개를 크게"}, out
    came = out["came"]
    assert came["fromAi"] is True and came["request"] == "날개를 크게" and came["button"] == "다시 연출안 생성하기", came
    assert came["toast"] == "연출안을 받았습니다 (0초, 약 $0.012)" and "Claude가 쓴 안입니다" in came["card"], came
    assert "고친 곳 1" in came["card"] and "&lt;b&gt;꼬리&lt;/b&gt;" in came["card"], came
    anew = out["anew"]
    assert anew["took"] is False and anew["plans"] == 1 and anew["yes"]["title"] == "연출안을 다시 생성할까요?", anew
    assert anew["yes"]["opts"] == {"ok": "다시 하기", "cancel": "취소"} and "저장된 움직임은 그대로 남습니다" in anew["yes"]["text"], anew
    refine = out["refine"]
    assert refine["request"] == "날개를 크게" and refine["planRequest"] == "날개를 크게", refine
    assert refine["plan"]["items"][1]["comment"] == "더 천천히", refine
    assert out["savedEdited"] == {"yes": "연출안을 받을까요?", "plans": 2}, out["savedEdited"]
    by = out["byComments"]
    assert by["request"] == "코멘트대로 고쳐 주세요" and "planRequest" not in by, by
    assert out["byCommentsAsked"] == 0, out  # (the saved card refined by its comments: nothing to lose, nothing asked)
    assert by["plan"]["items"][0]["comment"] == "더 크게", by


def test_the_item_editor_opens_on_the_item_alone():
    """생성 / 수정 opens the editor (its tab kept pressed), the item's saved motion as the card, the preview of the item
    alone (its area the overlay's viewBox, so the boxes sit on it); 「아바타에 입혀 보기」 asks for the whole canvas; a
    face of no motion shuts it and draws the item alone; 「모션 재생」 plays it from the start."""
    out = run("itemedit-open")
    opened = out["opened"]
    assert opened["mode"] == "itemedit" and opened["tab"] == "bodyitems" and opened["infos"] == [{"item": "backitem004"}], opened
    assert opened["title"] == "백아이템 · backitem004" and "백아이템 · backitem004" in opened["item"], opened
    assert "지금 있는 움직임" in opened["card"] and opened["alone"] is True, opened
    assert out["overlayAlone"] == "7 281 533 260", out
    assert out["avatar"] == {"alone": False, "overlay": "0 0 545 763"}, out["avatar"]
    assert out["replayed"] == 1, out
    assert out["faceless"] == {"disabled": True, "alone": True}, out["faceless"]


def test_leaving_the_item_editor_with_the_card_changed_asks_first():
    out = run("itemedit-leave")
    assert out["untouched"] == {"ok": True, "asked": 0}, out
    assert out["cancelled"] == {"ok": False, "asked": 1} and out["stayed"] == "itemedit", out
    assert out["agreed"] is True and out["back"] == {"mode": "bodyitems", "picked": "backitem004"}, out


def test_saving_in_the_item_editor_keeps_the_card():
    """저장 sends the card's plan with the request it was asked with; the card stays the AI's, the part taken out gone,
    the rest the item's now; nothing is left to save (its words are the AI's, not the saved settings')."""
    out = run("itemedit-save")
    assert out["before"] == {"saved": False, "save": False}, out["before"]
    after = out["after"]
    assert after["body"]["request"] == "날개를 크게" and after["body"]["item"] == "backitem004", after
    assert [i["removed"] for i in after["body"]["plan"]["items"]] == [False, True], after
    assert after["ids"] == ["p1"] and after["base"] is True and after["changed"] is False and after["saved"] is True, after
    assert after["fromAi"] is True and after["infos"] == 2 and after["save"] is True, after


def test_an_item_saved_in_the_app_points_to_the_work_export_not_the_package_tab():
    """The app has no 패키지 tab: its save says to hand the work over with 「작업 내보내기」; the studio says as before."""
    studio, app = run("itemedit-save")["after"]["toast"], run("itemedit-save", "app")["after"]["toast"]
    assert studio.startswith("backitem004 저장함 · 아이템을 다시 생성합니다. 앱에 넣으려면 패키지 탭에서 다시 만듭니다"), studio
    assert app.startswith("backitem004 저장함 · 아이템을 다시 생성합니다. 개발자에게 넘기려면 상단 「작업 ▾」의 「작업 내보내기」를 누르세요"), app
    assert "패키지" not in app


def test_the_item_editor_keeps_each_plan_and_save_as_a_version_to_go_back_to():
    """이력: 「저장된 움직임」 first, then each plan asked or refined and each save as vN, newest first, going on from the
    version shown; pressing a version opens its plan (asked first only when the card was changed); words escaped."""
    out = run("itemedit-versions")
    assert 'data-v="0"' in out["start"] and "저장된 움직임" in out["start"] and 'data-v="1"' not in out["start"], out["start"]
    first = out["first"]
    assert "from" not in first["body"] and first["shown"] == 1, first
    assert re.search(r'<li class="[^"]*selected[^"]*" data-v="1"', first["history"]), first["history"]
    assert "v1 · " in first["history"] and "연출안 · 날개를 &lt;b&gt;크게&lt;/b&gt;" in first["history"], first["history"]
    assert "<b>크게" not in first["history"], first["history"]
    assert out["second"] == {"from": "i1", "shown": 2, "count": 2}, out["second"]
    assert out["v1"] == {"shown": 1, "asked": 0, "request": "날개를 <b>크게</b>", "fromAi": True, "comment": ""}, out["v1"]
    assert out["kept"] == {"shown": 1, "asked": 1}, out["kept"]
    assert out["saved"] == {"shown": 0, "fromAi": False, "savedCard": True}, out["saved"]
    save = out["save"]
    assert save["from"] == "i2" and save["shown"] == 3 and "v3 · " in save["history"] and "저장 · " in save["history"], save
    assert save["history"].index('data-v="3"') < save["history"].index('data-v="2"') < save["history"].index('data-v="1"'), save
    assert out["pressed"] == 1, out
    assert out["reverted"] == {"shown": 0, "selected": True} and out["reopened"] == 1, out


def test_the_item_editor_exports_its_preview_as_a_lottie_and_a_gif():
    out = run("itemedit-export")
    assert out["before"] == {"lottie": True, "gif": True}, out["before"]  # (no preview yet)
    assert out["ready"] == {"lottie": False, "gif": False} and out["going"] == {"lottie": True, "gif": True}, out
    lottie = out["lottie"]
    assert lottie["post"] == {"motion": "backitem004_item", "lottie": {"op": 60, "fr": 30, "w": 533, "h": 260}}, lottie
    assert lottie["note"] == {"text": "Lottie를 저장했습니다", "path": "output/2026-11-12_01/draft_v1.json"}, lottie
    gif = out["gif"]
    assert gif["post"]["motion"] == "backitem004_item" and gif["note"]["text"] == "GIF를 저장했습니다", gif
    assert gif["buttons"] == {"lottie": False, "gif": False}, gif
    assert out["failed"] == {"toast": "내보내지 못했습니다: Lottie를 그리지 못했습니다", "notes": 2}, out["failed"]
    failed = out["previewFailed"]  # (the preview the card asked for failed: the one shown before is no longer exported)
    assert failed["buttons"] == {"lottie": True, "gif": True} and failed["after"] == failed["posts"], failed
    assert failed["status"] == "프리뷰를 만들지 못했습니다: 두 부분이 같은 곳을 움직입니다", failed


def test_the_history_tab_lists_the_items_works_beside_the_motions():
    """The items' versions by work beside the motions' drafts, newest first: an item's row says its slot and item, its
    first request, v1~vN, 「아이템」, 「저장됨」 when one was saved; one list that cannot be read is said on the status
    line while the other is shown (an old server asked to be started again); an item's work opens in the item editor with
    the versions read in 이력, the one pressed shown."""
    out = run("history-items")
    both = out["both"]
    rows = re.findall(r'<li class="history-work" data-work="(\d)">(.*?)</ol></li>', both["html"], re.S)
    assert len(rows) == 2 and "백아이템 · backitem004" in rows[0][1] and "불꽃" in rows[1][1], both["html"]  # (the item's newer)
    item = rows[0][1]
    assert '<span class="create-tag" title="아이템 모션 작업입니다">아이템</span>' in item and "v1~v3" in item, item
    assert '<span class="history-saved">저장됨</span>' in item and "날개를 &lt;b&gt;크게&lt;/b&gt;" in item and "<b>크게" not in item, item
    assert both["status"] == "" and both["kept"] == "최근 시안 50개까지 남습니다 · 아이템 버전 50개까지", both
    failed = out["itemsFailed"]
    assert "불꽃" in failed["html"] and "backitem004" not in failed["html"], failed
    assert failed["status"] == "아이템 히스토리를 불러오지 못했습니다: <b>디스크</b> 오류", failed  # (textContent: shown as text)
    assert out["itemsOld"] == ("아이템 히스토리를 불러오지 못했습니다. 스튜디오 서버가 이 기능보다 먼저 켜졌습니다. "
                               "스튜디오를 다시 켜 주세요(./studio.sh --open)"), out["itemsOld"]
    motions = out["motionsFailed"]
    assert "backitem004" in motions["html"] and motions["status"] == "모션 히스토리를 불러오지 못했습니다: 연결이 끊겼습니다", motions
    opened = out["opened"]
    assert opened["mode"] == "itemedit" and opened["tab"] == "bodyitems" and opened["asked"] == ["k1", "k2", "k3"], opened
    assert opened["versions"] == [[1, "k2", "plan", "요청 k2"], [2, "k3", "save", "요청 k3"]], opened
    assert opened["shown"] == 1 and opened["read"] == "버전 k2의 연출안", opened  # (v2 pressed: k2, the first of those read)
    assert opened["toast"].endswith("은 더 읽을 수 없어 뺐습니다") and "시안(날개)" in opened["toast"], opened
