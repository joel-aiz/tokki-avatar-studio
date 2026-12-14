"""pipeline/checks.py: what the studio's 점검 finds, and the studio's buttons for it."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

import acting
import catalog_rig
import checks

ROOT = Path(__file__).resolve().parent.parent
H, W = 60, 60


def frames(n, draw):
    """n RGBA frames, white, with draw(frame index, image) painting on each."""
    out = []
    for f in range(n):
        im = np.full((H, W, 4), 255, np.int16)
        draw(f, im)
        out.append(im)
    return out


def block(im, x, y, size=14):
    im[y:y + size, x:x + size, :3] = 0


def test_a_part_shown_for_a_frame_is_a_pop():
    shown = frames(12, lambda f, im: block(im, 20, 20) if f == 5 else None)
    found = checks.frame_issues(shown, 30)
    assert [(i["kind"], i["frame"]) for i in found] == [("pop", 5)]
    assert found[0]["image"].startswith("data:image/png;base64,") and found[0]["box"][:2] == [20, 20]
    two = frames(12, lambda f, im: block(im, 20, 20) if f in (5, 6) else None)
    assert [(i["kind"], i["frame"]) for i in checks.frame_issues(two, 30)] == [("pop", 5)]


def test_a_shiver_and_a_move_are_not_pops():
    """A part moved and back (thin bands along its edges, a stomp) or a shiver every other frame (nervous) is on
    purpose; a quick move over a few frames is no jump."""
    stomp = frames(12, lambda f, im: block(im, 20, 20 + (2 if f == 5 else 0), 30))
    assert checks.frame_issues(stomp, 30) == []
    shiver = frames(20, lambda f, im: block(im, 20, 20) if f % 2 and 4 < f < 16 else None)
    assert checks.frame_issues(shiver, 30) == []
    slide = frames(20, lambda f, im: block(im, min(max(f - 6, 0), 4) * 9, 20, 24))
    assert [i for i in checks.frame_issues(slide, 30) if i["kind"] == "jump"] == []


def test_a_change_done_at_once_is_a_jump():
    """Still, then everything changed in one frame (a change meant to ease in)."""
    snap = frames(16, lambda f, im: (block(im, 5, 5, 25), block(im, 32, 32, 25)) if f >= 8 else None)
    assert [(i["kind"], i["frame"]) for i in checks.frame_issues(snap, 30)] == [("jump", 8)]


def test_the_first_and_last_frames_are_the_rest():
    rest = frames(1, lambda f, im: block(im, 20, 20))[0]
    moved = frames(1, lambda f, im: block(im, 30, 30))[0]
    assert checks.rest_issues(rest, rest, rest, 60) == []
    assert [(i["kind"], i["frame"]) for i in checks.rest_issues(rest, moved, rest, 60)] == [("rest", 60)]


def test_a_trembling_mouth_is_found_and_a_spoken_line_is_not():
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "안녕 반가워 오늘 날씨 정말 좋다 그치"}]})
    assert checks.mouth_issues(perf, acting.FPS) == []
    import face_channels as fc
    pose = perf.pose

    def trembling(t):  # the mouth wobbling by 0.1 every frame
        p = dict(pose(t))
        p["mouth_open"] = 0.3 + (0.1 if int(t * acting.FPS) % 2 else 0)
        return p
    perf.pose = trembling
    assert fc.controls(trembling(0.5)).morphs.get("mouth")  # (the channel moves the mouth)
    found = checks.mouth_issues(perf, acting.FPS)
    assert found and all(i["kind"] == "mouth" for i in found) and "떨립니다" in found[0]["message"]


# ---------------------------------------------------------------- the studio's buttons
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
SEL = {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"}


@pytest.fixture(scope="module")
def check_store(tmp_path_factory, catalog):
    root = tmp_path_factory.mktemp("checks")
    old = catalog_rig.RIGGED
    catalog_rig.RIGGED = root / "rigged"
    _, failures = catalog_rig.generate(catalog.selected_items(SEL), ["idle", "wave", "think", "talk"], catalog=catalog)
    assert not failures
    yield root
    catalog_rig.RIGGED = old


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_the_studio_checks_the_motions_and_the_acting(check_store):
    """모션 tab: 점검 checks every motion generated, lists what it found and badges each card; 액팅 tab: 점검 acts the
    script and checks it."""
    from test_viewer import run_server
    for url in run_server(check_store / "rigged"):
        out = subprocess.run(["node", str(ROOT / "tests" / "viewer_checks.js"), url, json.dumps(SEL), "안녕! 반가워."],
                             check=True, capture_output=True, text=True, cwd=ROOT, timeout=1200).stdout
        shown = json.loads(out)
        motions = shown["motions"]
        assert set(motions["result"]["checked"]) >= {"idle", "wave", "think", "talk"}
        assert motions["result"]["issues"] == motions["listed"] == 0 and "문제 없음" in motions["head"]
        assert {m for m, _ in motions["badges"]} >= {"wave", "think"} and all(b == "✓" for _, b in motions["badges"])
        assert shown["acting"]["duration"] > 0 and "문제" in shown["acting"]["head"]
        break


def test_what_was_found_is_kept_for_the_same_animation(tmp_path, monkeypatch):
    """The same animation by the same check is not looked at again; another animation, or another check, is. The
    key takes an animation's numbers to 6 places (an acted script's differ in their last bits from run to run)."""
    monkeypatch.setattr(checks, "CACHE", str(tmp_path / "cache"))
    looks = []

    def find():
        looks.append(1)
        return [{"kind": "pop", "frame": 3, "px": 70, "box": [1, 2, 3, 4], "message": "깜빡임", "image": "data:"}]
    a = {"op": 60, "layers": [{"ks": {"r": {"k": 1.0000000000000002}}}]}
    same = {"op": 60, "layers": [{"ks": {"r": {"k": 1.0}}}]}
    other = {"op": 60, "layers": [{"ks": {"r": {"k": 1.5}}}]}
    assert checks.animation_key(a) == checks.animation_key(same) != checks.animation_key(other)
    first = checks.cached(["motion", checks.animation_key(a), "rest"], find)
    assert checks.cached(["motion", checks.animation_key(same), "rest"], find) == first and len(looks) == 1
    checks.cached(["motion", checks.animation_key(other), "rest"], find)   # another animation
    checks.cached(["motion", checks.animation_key(a), "other rest"], find)  # compared with another rest picture
    assert len(looks) == 3
    monkeypatch.setattr(checks, "_stamp", "another check")  # the check itself changed: everything again
    checks.cached(["motion", checks.animation_key(a), "rest"], find)
    assert len(looks) == 4
    monkeypatch.setattr(checks, "CACHE", "off")
    checks.cached(["motion", checks.animation_key(a), "rest"], find)
    assert len(looks) == 5


def test_the_acting_check_composes_without_wind(monkeypatch):
    """The acting check composes the acting as the acting tab does: the hair follows the head without its wind."""
    seen = []

    def compose(catalog, selection, motion, head_box, rigs, **k):
        seen.append(k.get("acting", False))
        raise RuntimeError("stop here")
    monkeypatch.setattr(catalog_rig, "live_compose", compose)
    monkeypatch.setattr(catalog_rig, "reference_head_box", lambda catalog: None)
    with pytest.raises(RuntimeError, match="stop here"):
        checks.check_acting({}, {"lines": [{"speaker": "bot", "text": "안녕"}]})
    assert seen == [True]
