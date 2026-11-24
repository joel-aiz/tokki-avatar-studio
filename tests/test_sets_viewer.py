import json
import shutil
import subprocess
from pathlib import Path

import pytest

from test_viewer import CHROME, run_server

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")


def a_set(set_id, name, created, **lacking):
    return {"id": set_id, "name": name, "createdAt": created, "catalogVersion": "0.52.5",
            "selection": {"faceexpression": "faceexpression001-01", "hair": "hair001", **lacking}}


@pytest.fixture
def sets_server(tmp_path):
    sets_dir = tmp_path / "sets"
    sets_dir.mkdir()
    (sets_dir / "onserver.json").write_text(json.dumps(a_set("onserver", "서버 세트", 1)))
    (tmp_path / "rigged").mkdir()
    yield from ((url, sets_dir) for url in run_server(tmp_path / "rigged", {"AVATAR_SETS_DIR": str(sets_dir)}))


def test_viewer_loads_the_sets_dir_and_moves_browser_sets_into_it(sets_server):
    url, sets_dir = sets_server
    local = [a_set("inbrowser", "브라우저 세트", 2, top="top999", nosuchslot="x"),
             a_set("onserver", "같은 id: 서버 쪽이 남음", 3)]
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_sets.js"), url, json.dumps(local)],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["count"] == "(2)"
    assert set(shown["names"]) == {"서버 세트", "브라우저 세트"}
    assert "sets/" in shown["note"]
    # a set wearing items this catalog lacks (an item and a slot it has none of) says how many on its card
    cards = {c["name"]: c for c in shown["cards"]}
    assert cards["브라우저 세트"]["missing"] == "없는 아이템 2개"
    assert "top/top999" in cards["브라우저 세트"]["missingTitle"] and "nosuchslot" in cards["브라우저 세트"]["missingTitle"]
    assert cards["서버 세트"]["missing"] is None  # a normal set's card has none
    assert json.loads((sets_dir / "inbrowser.json").read_text())["name"] == "브라우저 세트"  # moved to the server
    assert json.loads((sets_dir / "onserver.json").read_text())["name"] == "서버 세트"  # the server's kept
    assert shown["local"] is None and json.loads(shown["backup"]) == local  # moved once, kept as a backup
    # 랜덤으로 만들기 is a view of 세트 (no tab of its own): a random combination saved is a set like any other
    assert "random" not in shown["tabs"] and "saved" in shown["tabs"]
    assert shown["random"] == {"cards": 12, "savedShown": False, "keep": shown["random"]["keep"]} and shown["random"]["keep"]
    assert "랜덤 세트" in shown["after"]["names"] and len(shown["after"]["names"]) == 3
    assert shown["after"]["randomFrames"] == 0  # the hidden view's players freed
    saved = [json.loads(p.read_text()) for p in sets_dir.glob("*.json")]
    assert any(s["name"] == "랜덤 세트" for s in saved)


def test_sets_api_round_trip(sets_server):
    import urllib.error
    import urllib.request
    url, sets_dir = sets_server
    api = url.rsplit("/", 1)[0] + "/api/sets"

    def call(method, path="", body=None):
        req = urllib.request.Request(api + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    assert call("PUT", "/new1", a_set("new1", "새 세트", 5))["name"] == "새 세트"
    assert [s["id"] for s in call("GET")["sets"]] == ["onserver", "new1"]
    assert call("DELETE", "/new1") == {"deleted": True}
    assert not (sets_dir / "new1.json").exists()
    with pytest.raises(urllib.error.HTTPError) as bad:
        call("PUT", "/..%2Fevil", a_set("x", "x", 1))
    assert bad.value.code == 400 and not (sets_dir.parent / "evil.json").exists()


def test_a_set_is_renamed_in_the_page_not_by_prompt(sets_server):
    """이름 변경 asks in the page (askText): the app's window has no prompt(). A cancel or a blank answer keeps the name,
    an answer is trimmed and saved to the sets folder."""
    url, sets_dir = sets_server
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_set_rename.js"), url, "서버 세트"],
                         capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stderr[-2000:]
    shown = json.loads(out.stdout)
    assert shown["asked"] == {"title": "세트 이름", "value": "서버 세트", "maxLength": 40}
    assert shown["cancelled"] == shown["blank"] == ["서버 세트"]
    assert shown["renamed"] == ["새 이름"] and shown["hidden"] is True
    assert json.loads((sets_dir / "onserver.json").read_text())["name"] == "새 이름"
