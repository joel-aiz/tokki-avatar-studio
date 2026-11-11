"""The maker's page logic (catalog/studio/create.js) in node, the rest of the studio stood in for
(tests/viewer_create_logic.js): no browser and no server."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def run(scenario):
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_create_logic.js"), scenario], capture_output=True,
                          text=True, timeout=60)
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


def test_a_failed_preview_stops_the_draft_shown_before():
    """The history and the save button point at the new draft: the one before must not go on playing under it."""
    out = run("preview-fail")
    assert out["stills"] == 1 and out["played"] == 0, out
    assert "미리보기를 만들지 못했습니다" in out["status"] and "v2" in out["status"], out
