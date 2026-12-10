"""Lottie 다시 가져오기 on the server: the marker of a 모션 탭 export names the avatar it was composed for and a stamp of
its pieces (so the original Lottie can be made again and compared), and the endpoints that check an edited Lottie and
keep it as a designer's motion."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import catalog_rig  # noqa: E402
import studio_server  # noqa: E402
from reimport_store import REIMPORT_SELECTIONS, small_store  # noqa: E402,F401
from test_motion_create_server import server  # noqa: E402,F401

SEL = REIMPORT_SELECTIONS["reference"]


@pytest.fixture
def out_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    (tmp_path / "output").mkdir()
    return tmp_path


def exported(tmp_path, got):
    return json.loads((tmp_path / got["path"]).read_text())


def test_the_motion_tabs_export_carries_the_avatar_and_its_stamp(server, small_store, catalog, out_dir):
    lottie, missing = catalog_rig.compose(catalog, SEL, "cry")
    assert not missing
    got = server.post("/api/export/lottie", {"motion": "cry", "lottie": lottie, "selection": SEL})
    marker = exported(out_dir, got)["meta"][studio_server.MARKER_KEY]
    stamp = catalog_rig.compose_stamp(catalog, SEL, "cry")
    assert isinstance(stamp, str) and len(stamp) == 16
    assert marker["avatar"] == {"selection": SEL, "stamp": stamp}
    assert marker["format"] == 1


def test_an_export_without_a_selection_has_no_avatar(server, small_store, catalog, out_dir):
    lottie, _ = catalog_rig.compose(catalog, SEL, "cry")
    got = server.post("/api/export/lottie", {"motion": "cry", "lottie": lottie})
    assert "avatar" not in exported(out_dir, got)["meta"][studio_server.MARKER_KEY]


def test_an_export_of_a_motion_not_made_for_the_avatar_has_no_avatar(server, small_store, catalog, out_dir):
    lottie, _ = catalog_rig.compose(catalog, SEL, "cry")
    assert catalog_rig.compose_stamp(catalog, SEL, "smile") is None   # (not generated in the small store)
    got = server.post("/api/export/lottie", {"motion": "smile", "lottie": lottie, "selection": SEL})
    assert "avatar" not in exported(out_dir, got)["meta"][studio_server.MARKER_KEY]


@pytest.mark.parametrize("bad", [[1], {"hair": 3}, "hair001"])
def test_a_bad_selection_is_refused_and_nothing_written(server, small_store, catalog, out_dir, bad):
    lottie, _ = catalog_rig.compose(catalog, SEL, "cry")
    server.post("/api/export/lottie", {"motion": "cry", "lottie": lottie, "selection": bad}, expect=400)
    assert list((out_dir / "output").iterdir()) == []


def test_the_stamp_changes_when_a_piece_is_made_again(small_store, catalog, monkeypatch):
    before = catalog_rig.compose_stamp(catalog, SEL, "cry")
    manifest = catalog_rig.load_manifest()
    key = next(k for k in manifest["items"] if k.startswith("hair/"))
    manifest["items"][key]["motions"]["cry"]["at"] = "2099-01-01T00:00:00+00:00"
    assert catalog_rig.compose_stamp(catalog, SEL, "cry", manifest) != before
    assert catalog_rig.compose_stamp(catalog, SEL, "cry") == before


@pytest.mark.parametrize("marker", [
    {}, {"avatar": None}, {"avatar": {"selection": 3, "stamp": "a" * 16}},
    {"avatar": {"selection": {"hair": "hair001"}, "stamp": 5}},
    {"avatar": {"selection": {"hair": "x" * 65}, "stamp": "a" * 16}},
    {"avatar": {"selection": {"hair": "hair001"}}},
])
def test_read_marker_avatar_is_none_for_a_marker_without_one_or_a_broken_one(marker):
    assert studio_server.read_marker_avatar(marker) is None


def test_read_marker_avatar_gives_a_good_one():
    avatar = {"selection": {"hair": "hair001", "top": None}, "stamp": "0123456789abcdef"}
    assert studio_server.read_marker_avatar({"avatar": avatar}) == avatar
