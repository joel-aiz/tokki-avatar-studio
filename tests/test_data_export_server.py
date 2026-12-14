"""The motion tab's 데이터 내보내기 (tools/studio_server.py clean_data_export · run_data_export): the picked motions as the
engine reads them, for the avatar's items alone (pipeline/engine_bundle.py --items --motions --user in a fresh process),
into a new output/<YYYY-MM-DD_NN>/data. The designer motions are the engine's references' (tests/fixtures/user_motions):
u_fixture_hungry is marked 릴리즈, u_fixture_kept is not (it goes all the same: an export takes the motions named),
u_fixture_flame draws a graphic of its own (left out, said)."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import studio_server  # noqa: E402
import user_motions  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "user_motions"
ITEMS = [["base", "-"], ["hair", "hair001"]]


@pytest.fixture
def here(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", FIXTURES)
    monkeypatch.setenv("AVATAR_USER_MOTIONS_DIR", str(FIXTURES))  # (the bundle's own process reads the same folder)
    return tmp_path


def test_the_picked_motions_go_out_for_the_avatars_items_alone(here):
    items, names = studio_server.clean_data_export(
        {"items": ITEMS + [["hair", "hair001"]], "motions": ["smile", "u_fixture_kept", "u_fixture_flame"]})
    assert items == [("base", "-"), ("hair", "hair001")]  # (each item once)
    seen = []
    job = {"items": [list(i) for i in items], "motions": names}
    got = studio_server.run_data_export(job, lambda done, total, message: seen.append(message))
    assert re.fullmatch(r"output/\d{4}-\d{2}-\d{2}_\d{2}/data", got["path"]), got
    assert got["leftOut"] == [{"motion": "u_fixture_flame", "reason": user_motions.RELEASE_GRAPHICS}]
    assert got["notRigged"] == [] and seen == ["아이템 1/2", "아이템 2/2"]
    out = here / got["path"]
    assert sorted(p.name for p in (out / "motions").glob("*.json")) == ["smile.json", "u_fixture_kept.json"]
    manifest = json.loads((out / "manifest.json").read_text())
    assert {"base/-", "hair/hair001"} <= set(manifest["items"]) and len(manifest["items"]) == 2, list(manifest["items"])


def test_an_export_is_refused_for_what_is_no_avatar_or_no_motion(here):
    for body, said in (({"items": [], "motions": ["smile"]}, "items"),
                       ({"items": [["hair"]], "motions": ["smile"]}, "items"),
                       ({"items": [["hair", "../x"]], "motions": ["smile"]}, "items"),
                       ({"items": ITEMS, "motions": []}, "motions"),
                       ({"items": ITEMS, "motions": ["smile", "smile"]}, "motions"),
                       ({"items": ITEMS, "motions": ["u_none"]}, "그런 모션이 없습니다: u_none")):
        with pytest.raises(ValueError, match=said):
            studio_server.clean_data_export(body)


def test_a_bundle_that_stops_fails_the_job_and_leaves_no_empty_folder(here):
    class Stopped:
        stdout = iter(["  1/2 base/-  0s\n"])
        stderr = type("E", (), {"read": staticmethod(lambda: "Traceback...\nKeyError: 'x'\n")})()

        def wait(self):
            return 2
    with pytest.raises(studio_server.JobFailed, match="KeyError: 'x'"):
        studio_server.run_data_export({"items": ITEMS, "motions": ["smile"]}, lambda *a: None, popen=lambda *a, **k: Stopped())
    assert list((here / "output").iterdir()) == []


def test_the_export_is_a_post_of_the_studios_own_page():
    assert "/api/export/data" in studio_server.MOTION_POSTS
