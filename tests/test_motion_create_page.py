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
    all the same); the style goes with every make; no image key without an image."""
    got = run("body")["bodies"]
    assert got[0] == {"request": "더 천천히", "style": "new", "fromDraft": "abc", "base": "angry"}, got
    assert got[1] == {"request": "불꽃", "style": "new", "base": "sad"}, got
    assert got[2] == {"request": "불꽃", "style": "reuse", "base": None, "image": {"mediaType": "image/png", "data": "AAA"}}, got
    assert got[3] == {"request": "불꽃", "style": "reuse", "base": None}, got  # (no style given: the default way)
    assert got[4] == {"request": "처음부터", "style": "reuse", "fromDraft": "abc", "base": None}, got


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


def test_a_make_the_server_refuses_clears_the_chip_too():
    out = run("continue-fail")
    assert len(out["posts"]) == 1 and out["posts"][0]["fromDraft"] == "d1", out
    assert out["afterSend"]["chip"]["hidden"] is True and out["afterSend"]["base"]["disabled"] is False, out
    assert out["toasts"] == ["다른 만들기가 돌고 있습니다"], out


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


def test_a_failed_preview_stops_the_draft_shown_before():
    """The history and the save button point at the new draft: the one before must not go on playing under it."""
    out = run("preview-fail")
    assert out["stills"] == 1 and out["played"] == 0, out
    assert "미리보기를 만들지 못했습니다" in out["status"] and "v2" in out["status"], out
