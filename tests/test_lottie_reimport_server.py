"""Lottie 다시 가져오기 on the server: the marker of a 모션 탭 export names the avatar it was composed for and a stamp of
its pieces (so the original Lottie can be made again and compared), and the endpoints that check an edited Lottie and
keep it as a designer's motion."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import catalog_rig  # noqa: E402
import motion_data  # noqa: E402
import studio_server  # noqa: E402
import user_motions  # noqa: E402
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


# ---------------------------------------------------------------- Task 7: the endpoints
from test_lottie_reimport import bone_layer, edited_copy, fade_in, nod  # noqa: E402


def export_of(server, out_dir, catalog, motion="cry", selection=SEL):
    lottie, _ = catalog_rig.compose(catalog, selection, motion)
    got = server.post("/api/export/lottie", {"motion": motion, "lottie": lottie, "selection": selection})
    return exported(out_dir, got)


def mine(tmp_path):
    folder = tmp_path / "user_motions"
    return sorted(p.stem for p in folder.glob("u_*.json")) if folder.exists() else []


def test_check_of_an_untouched_export_says_nothing_changed(server, small_store, catalog, out_dir):
    got = server.post("/api/motion-reimport/check", {"lottie": export_of(server, out_dir, catalog)})
    assert got["changed"] is False and got["name"] == "cry" and got["skipped"] == [] and got["fixes"] == []
    assert got["read"] == {"bones": 0, "morphs": 0, "opacity": 0, "tints": 0}
    assert set(got) == {"label", "kind", "name", "frames", "read", "skipped", "fixes", "notes", "changed",
                        "replaceable", "changedSince"}


def test_check_of_an_edited_export_lists_what_it_read_and_writes_nothing(server, small_store, catalog, out_dir):
    edited = edited_copy(export_of(server, out_dir, catalog), 0)
    got = server.post("/api/motion-reimport/check", {"lottie": edited})
    assert got["changed"] is True and got["read"]["bones"] == 1
    assert mine(out_dir) == []


def test_check_of_an_old_export_reads_bones_only(server, small_store, catalog, out_dir):
    lottie = export_of(server, out_dir, catalog)
    del lottie["meta"][studio_server.MARKER_KEY]["avatar"]
    got = server.post("/api/motion-reimport/check", {"lottie": edited_copy(lottie, 0)})
    assert got["changed"] is True and got["skipped"][-1].startswith("조합 정보가 없거나")


def test_check_of_an_export_whose_pieces_were_made_again_reads_bones_only(server, small_store, catalog, out_dir):
    lottie = export_of(server, out_dir, catalog)
    lottie["meta"][studio_server.MARKER_KEY]["avatar"]["stamp"] = "0" * 16
    got = server.post("/api/motion-reimport/check", {"lottie": lottie})
    assert got["changed"] is False and got["skipped"] == ["조합 정보가 없거나 그 뒤 조각이 바뀐 파일이라 얼굴 모양·불투명도·색은 읽지 않았습니다"]


def test_save_new_keeps_a_designers_motion_made_over_the_markers_motion(server, small_store, catalog, out_dir):
    edited = edited_copy(export_of(server, out_dir, catalog), 0)
    got = server.post("/api/motion-reimport/save", {"lottie": edited, "as": "new"})
    assert got["name"] == "u_cry" and mine(out_dir) == ["u_cry"]
    record = json.loads((out_dir / "user_motions" / "u_cry.json").read_text())
    assert record["base"] == "cry" and record["request"] == "Lottie 다시 가져오기" and record["edit"] == {}
    assert record["motion"]["bones"]["head"]["rotate"]["keys"] == [[t, v] for t, v in nod(25.0).rotate.keys]
    again = server.post("/api/motion-reimport/save", {"lottie": edited, "as": "new"})
    assert again["name"] == "u_cry_2"


def keep_mine(name="u_mine", label="내 모션", release=True):
    motion = catalog_rig.all_motions()["cry"]
    import dataclasses
    user_motions.save(name, label, "감정", dataclasses.replace(motion, name=name), {}, "", "cry", release=release)


def marked_as(lottie, name):
    out = copy.deepcopy(lottie)
    out["meta"][studio_server.MARKER_KEY]["name"] = name
    return out


def test_check_lists_mine_with_the_markers_first(server, small_store, catalog, out_dir):
    keep_mine("u_a", "가")
    keep_mine("u_mine", "내 모션")
    got = server.post("/api/motion-reimport/check", {"lottie": marked_as(export_of(server, out_dir, catalog), "u_mine")})
    assert [r["name"] for r in got["replaceable"]] == ["u_mine", "u_a"]
    assert got["replaceable"][0] == {"name": "u_mine", "label": "내 모션"}


def test_save_replace_trashes_mine_and_keeps_its_release_mark(server, small_store, catalog, out_dir):
    keep_mine()
    edited = edited_copy(export_of(server, out_dir, catalog), 0)
    got = server.post("/api/motion-reimport/save", {"lottie": edited, "as": "replace", "target": "u_mine"})
    assert got["name"] == "u_mine" and got["trashId"].startswith("u_mine-")
    record = json.loads((out_dir / "user_motions" / "u_mine.json").read_text())
    assert record["release"] is True and record["label"] == "내 모션" and record["kind"] == "감정"
    assert record["motion"]["name"] == "u_mine" and record["base"] == "cry"
    assert [t["name"] for t in user_motions.trashed()] == ["u_mine"]


@pytest.mark.parametrize("target", ["cry", "u_gone", None, 3, "../x"])
def test_save_replace_of_a_code_motion_or_a_gone_one_is_refused(server, small_store, catalog, out_dir, target):
    edited = edited_copy(export_of(server, out_dir, catalog), 0)
    got = server.post("/api/motion-reimport/save", {"lottie": edited, "as": "replace", "target": target}, expect=400)
    assert got["error"] == "대체할 내 모션을 찾지 못했습니다" and mine(out_dir) == []


def test_check_says_changed_since_when_mine_differs_from_the_marker(server, small_store, catalog, out_dir):
    lottie = marked_as(export_of(server, out_dir, catalog), "u_mine")
    keep_mine()
    assert server.post("/api/motion-reimport/check", {"lottie": lottie})["changedSince"] is True  # (u_mine's name)
    marker = lottie["meta"][studio_server.MARKER_KEY]
    record = json.loads((out_dir / "user_motions" / "u_mine.json").read_text())
    marker["motion"] = record["motion"]
    assert server.post("/api/motion-reimport/check", {"lottie": lottie})["changedSince"] is False


def test_save_of_an_unchanged_lottie_is_refused(server, small_store, catalog, out_dir):
    got = server.post("/api/motion-reimport/save", {"lottie": export_of(server, out_dir, catalog), "as": "new"},
                      expect=400)
    assert got["error"] == "바뀐 것이 없습니다" and mine(out_dir) == []


@pytest.mark.parametrize("body", [{"lottie": "x"}, {"lottie": {"layers": 3}}, [], {"as": "new"}])
def test_a_body_that_is_no_lottie_is_a_400(server, small_store, body):
    server.post("/api/motion-reimport/check", body, expect=400)


def test_a_bad_save_kind_is_a_400(server, small_store, catalog, out_dir):
    edited = edited_copy(export_of(server, out_dir, catalog), 0)
    server.post("/api/motion-reimport/save", {"lottie": edited, "as": "both"}, expect=400)


def test_a_broken_lottie_is_a_400_without_its_words(server, small_store, catalog, out_dir):
    lottie = export_of(server, out_dir, catalog)
    head = next(l for l in lottie["layers"] if l["nm"] == "bone:head")
    head["ks"]["r"] = {"a": 1, "k": [{"t": 0, "s": ["SECRET_TEXT"]}]}
    got = server.post("/api/motion-reimport/check", {"lottie": lottie}, expect=400)
    assert "SECRET_TEXT" not in json.dumps(got, ensure_ascii=False)


def test_an_unmarked_lottie_reads_its_bones(server, small_store):
    lottie = {"fr": 30, "op": 30, "ip": 0, "w": 400, "h": 400, "nm": "AE 고개",
              "layers": [bone_layer("head", bm=nod(12.0))]}
    got = server.post("/api/motion-reimport/check", {"lottie": lottie})
    assert got["name"] is None and got["label"] == "AE 고개" and got["changed"] is True and got["changedSince"] is False
    saved = server.post("/api/motion-reimport/save", {"lottie": lottie, "as": "new"})
    assert saved["name"] == "u_lottie"


def test_the_endpoints_take_this_servers_page_only(server, small_store):
    import urllib.request
    import urllib.error
    for path in ("/api/motion-reimport/check", "/api/motion-reimport/save"):
        req = urllib.request.Request(server.base + path, data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json", "Origin": "https://evil.example"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=30)
        assert e.value.code == 403
        req = urllib.request.Request(server.base + path, data=b"{}", method="POST",
                                     headers={"Content-Type": "text/plain"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=30)
        assert e.value.code == 415
