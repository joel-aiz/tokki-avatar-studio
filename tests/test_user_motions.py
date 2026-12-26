import dataclasses
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

import catalog_rig
import motion_data
import motion_edit
import motion_names
import motions
import user_motions
from motion_graphics_samples import flame, from_rest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "catalog" / "motion_create_examples.json"


def example_edit(example_id):
    """(the cleaned edit, its base motion or None) of an example in catalog/motion_create_examples.json."""
    ex = next(e for e in json.loads(EXAMPLES.read_text())["examples"] if e["id"] == example_id)
    base = catalog_rig.all_motions()[ex["base"]] if ex.get("base") else None
    edit, _ = motion_edit.clean_edit(ex["edit"], base)
    return edit, base


def hungry(name="u_hungry"):
    return motion_edit.build(*example_edit("hungry"), name)


def test_a_saved_motion_is_listed_in_the_studio_but_not_in_motions_all(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    m = motion_edit.build(*example_edit("hungry"), "u_hungry")
    user_motions.save("u_hungry", "배고픔", "감정", m, {}, "허기져서…", None)
    assert "u_hungry" in catalog_rig.all_motions() and catalog_rig.motion_labels()["u_hungry"] == ("감정", "배고픔")
    assert "u_hungry" not in {make().name for make in motions.ALL}


def test_names_are_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    for bad in ("cry", "u_", "u_Bad", "../x", "u_" + "a" * 41):
        with pytest.raises(ValueError):
            user_motions.save(bad, "x", "동작", motion_edit.build(*example_edit("hungry"), "x"), {}, "", None)
    assert list(tmp_path.iterdir()) == []


def test_an_import_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    user_motions.save("u_hungry", "배고픔", "감정", motion_edit.build(*example_edit("hungry"), "u_hungry"), {}, "", None)
    assert user_motions.import_(user_motions.export("u_hungry")) == "u_hungry_2"
    assert user_motions.import_(user_motions.export("u_hungry")) == "u_hungry_3"
    assert set(user_motions.load_all()) == {"u_hungry", "u_hungry_2", "u_hungry_3"}
    # the copy is a motion of its own name, with the same frames
    assert user_motions.load_all()["u_hungry_2"].name == "u_hungry_2"
    assert motion_data.same_frames(user_motions.load_all()["u_hungry"], user_motions.load_all()["u_hungry_2"])


def test_a_file_is_one_motion_with_what_made_it(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "made")  # a folder not there yet
    edit, base = example_edit("sad_smile")
    m = motion_edit.build(edit, base, "u_sad_smile")
    got = user_motions.save("u_sad_smile", "슬프게 웃기", "감정", m, edit, "슬픈데 웃는 모션", "cry")
    assert [p.name for p in (tmp_path / "made").iterdir()] == ["u_sad_smile.json"]
    data = json.loads((tmp_path / "made" / "u_sad_smile.json").read_text())
    assert data == got
    assert set(data) == {"name", "label", "kind", "motion", "edit", "request", "base", "created"}
    assert (data["name"], data["label"], data["kind"], data["request"], data["base"]) == \
        ("u_sad_smile", "슬프게 웃기", "감정", "슬픈데 웃는 모션", "cry")
    assert data["edit"] == json.loads(json.dumps(edit)) and data["created"]
    # read back, the motion has the same frames as the one that was saved
    assert motion_data.same_frames(user_motions.load_all()["u_sad_smile"], m)


def test_saving_again_replaces_the_motion_and_keeps_when_it_was_made(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    first = user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "", None)
    second = user_motions.save("u_hungry", "많이 배고픔", "동작", hungry(), {}, "다시", None)
    assert second["created"] == first["created"] and second["label"] == "많이 배고픔"
    assert user_motions.labels() == {"u_hungry": ("동작", "많이 배고픔")}
    assert [p.name for p in tmp_path.iterdir()] == ["u_hungry.json"]  # no temporary file is left


def test_what_is_saved_is_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    with pytest.raises(ValueError, match="종류"):
        user_motions.save("u_hungry", "배고픔", "기타", hungry(), {}, "", None)
    with pytest.raises(ValueError, match="표시 이름"):
        user_motions.save("u_hungry", "  ", "감정", hungry(), {}, "", None)
    with pytest.raises(ValueError, match="이름"):  # the motion carries another name than the file
        user_motions.save("u_hungry", "배고픔", "감정", hungry("u_other"), {}, "", None)
    with pytest.raises(ValueError, match="베이스"):  # the base is the name of a motion, not the motion
        user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "", catalog_rig.all_motions()["cry"])
    assert list(tmp_path.iterdir()) == []


def test_a_label_is_at_most_the_length_a_marker_may_have(tmp_path, monkeypatch):
    """A Lottie exported carries the label, and the import takes at most LABEL_MAX characters of it (blanks at the ends
    not counted, as they are not kept): a longer one is refused in Korean when the motion is saved, or imported."""
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    assert user_motions.LABEL_MAX == 40
    with pytest.raises(ValueError, match="표시 이름은 40자 이하여야 합니다"):
        user_motions.save("u_hungry", "가" * 41, "감정", hungry(), {}, "", None)
    assert list(tmp_path.iterdir()) == []
    kept = user_motions.save("u_hungry", "  " + "가" * 40 + " ", "감정", hungry(), {}, "", None)
    assert kept["label"] == "가" * 40
    with pytest.raises(ValueError, match="40자 이하"):  # (a file from another Mac, too)
        user_motions.import_({**user_motions.export("u_hungry"), "name": "u_glad", "label": "나" * 41})
    # a file kept before the length was held to still lists and plays, with its label as it is
    path = tmp_path / "u_hungry.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "label": "다" * 60}, ensure_ascii=False))
    assert user_motions.labels()["u_hungry"] == ("감정", "다" * 60) and "u_hungry" in user_motions.load_all()


def test_the_names_are_there_whichever_build_was_imported(monkeypatch):
    """tools/pose_rig_lab has a build.py too: once the studio had imported it, every motion lost its Korean name."""
    monkeypatch.setitem(sys.modules, "build", type(sys)("build"))
    assert catalog_rig.motion_labels()["idle"] == ("동작", "기본 대기")


def test_without_a_folder_or_without_files_nothing_is_listed(tmp_path, monkeypatch):
    code = {make().name for make in motions.ALL}
    for folder in (tmp_path / "not_there", tmp_path):  # no folder; an empty one
        monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", folder)
        assert user_motions.load_all() == {} and user_motions.labels() == {} and user_motions.trashed() == []
        assert set(catalog_rig.all_motions()) == code
        assert catalog_rig.motion_labels() == motion_names.LABELS and catalog_rig.motion_labels() is not motion_names.LABELS
    assert user_motions.dir_mtime() == tmp_path.stat().st_mtime  # (an empty folder: its own time)
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "not_there")
    assert user_motions.dir_mtime() == 0.0


def test_a_file_that_cannot_be_read_is_skipped_with_a_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "", None)
    (tmp_path / "u_broken.json").write_text("{not json")
    good = json.loads((tmp_path / "u_hungry.json").read_text())
    (tmp_path / "u_nomotion.json").write_text(json.dumps({**good, "name": "u_nomotion", "motion": {"name": "u_nomotion"}}))
    (tmp_path / "u_renamed.json").write_text(json.dumps({**good, "name": "u_other"}))  # its file is not its name
    (tmp_path / "cry.json").write_text(json.dumps({**good, "name": "cry"}))  # never a code motion's name
    (tmp_path / "notes.txt").write_text("not a motion")
    assert set(user_motions.load_all()) == {"u_hungry"}
    got = capsys.readouterr()
    assert got.out == ""  # (stdout is the --store-info JSON's: the lines go to stderr)
    lines = got.err.strip().splitlines()
    assert len(lines) == 4  # one line for each file that is not taken, naming it
    for file in ("cry.json", "u_broken.json", "u_nomotion.json", "u_renamed.json"):
        assert sum(file in line for line in lines) == 1
    assert set(catalog_rig.all_motions()) == {make().name for make in motions.ALL} | {"u_hungry"}
    assert "u_broken" not in user_motions.labels() and "u_hungry" in user_motions.labels()


def test_a_motion_is_deleted_and_exported(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    saved = user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "요청", None)
    assert user_motions.export("u_hungry") == saved
    user_motions.delete("u_hungry")
    assert user_motions.load_all() == {} and not (tmp_path / "u_hungry.json").exists()
    for call in (user_motions.delete, user_motions.export):
        with pytest.raises(ValueError, match="u_hungry"):
            call("u_hungry")
        with pytest.raises(ValueError):
            call("../u_hungry")


# ---- the trash: a deleted motion waits in user_motions/.trash/ until it is restored or purged

def test_a_trashed_motion_leaves_the_list_and_comes_back_on_restore(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    saved = user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "요청", None)
    trash_id = user_motions.trash("u_hungry")
    assert user_motions.TRASH_ID.fullmatch(trash_id) and trash_id.startswith("u_hungry-")
    assert "u_hungry" not in user_motions.load_all() and "u_hungry" not in user_motions.labels()
    assert not (tmp_path / "u_hungry.json").exists()
    assert user_motions.TRASH_DIR == tmp_path / ".trash" and [p.name for p in user_motions.TRASH_DIR.iterdir()] == \
        [f"{trash_id}.json"]  # (the trash follows the folder, also when a test points the folder elsewhere)
    got, = user_motions.trashed()
    assert (got["id"], got["name"], got["label"], got["kind"]) == (trash_id, "u_hungry", "배고픔", "감정")
    assert datetime.fromisoformat(got["trashed"]).tzinfo is not None
    assert set(got) == {"id", "name", "label", "kind", "trashed"}
    assert user_motions.restore(trash_id) == "u_hungry"
    assert "u_hungry" in user_motions.load_all() and user_motions.trashed() == []
    assert user_motions.export("u_hungry") == saved  # (the file as it was: also when it was made)
    assert list(user_motions.TRASH_DIR.iterdir()) == []


def test_a_restore_onto_a_name_taken_since_keeps_both(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    user_motions.save("u_a", "옛것", "동작", hungry("u_a"), {}, "옛 요청", None)
    trash_id = user_motions.trash("u_a")
    newer = user_motions.save("u_a", "새것", "감정", hungry("u_a"), {}, "새 요청", None)
    assert user_motions.restore(trash_id) == "u_a_2"
    assert user_motions.export("u_a") == newer  # (the new u_a is as it was made)
    back = user_motions.export("u_a_2")
    assert (back["name"], back["label"], back["kind"], back["request"]) == ("u_a_2", "옛것", "동작", "옛 요청")
    assert set(user_motions.load_all()) == {"u_a", "u_a_2"}
    assert user_motions.load_all()["u_a_2"].name == "u_a_2"  # (the motion carries its new name too)
    assert motion_data.same_frames(user_motions.load_all()["u_a"], user_motions.load_all()["u_a_2"])


def test_the_most_recently_trashed_is_listed_first(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    for name in ("u_a", "u_b", "u_c"):
        user_motions.save(name, name, "동작", hungry(name), {}, "", None)
    ids = [user_motions.trash(name) for name in ("u_b", "u_c", "u_a")]
    assert [t["id"] for t in user_motions.trashed()] == ids[::-1]
    assert [t["name"] for t in user_motions.trashed()] == ["u_a", "u_c", "u_b"]


def test_purge_removes_it_for_good_and_unknown_ids_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "", None)
    trash_id = user_motions.trash("u_hungry")
    user_motions.purge(trash_id)
    assert user_motions.trashed() == [] and list(user_motions.TRASH_DIR.iterdir()) == []
    assert user_motions.load_all() == {}
    for call in (user_motions.restore, user_motions.purge):
        for bad in (trash_id, "u_x-20260101T000000000000", "../x", "u_x-20260101T000000000000/../../u_y", "", None):
            with pytest.raises(ValueError, match="휴지통에 그런 모션이 없습니다"):
                call(bad)


def test_the_trash_is_not_a_motion_of_the_list(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    for name in ("u_hungry", "u_stray", "u_kept"):
        user_motions.save(name, name, "동작", hungry(name), {}, "", None)
    user_motions.trash("u_hungry")
    os.replace(tmp_path / "u_stray.json", user_motions.TRASH_DIR / "u_stray.json")  # (a motion's own file in the trash)
    assert set(user_motions.load_all()) == {"u_kept"} and set(user_motions.labels()) == {"u_kept"}
    assert {"u_kept"} == set(catalog_rig.all_motions()) & {"u_hungry", "u_stray", "u_kept"}


def test_trashing_what_is_not_there_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    with pytest.raises(ValueError, match="u_hungry: 그런 모션이 없습니다"):
        user_motions.trash("u_hungry")
    for bad in ("../u_hungry", "cry", "u_Bad"):
        with pytest.raises(ValueError):
            user_motions.trash(bad)
    assert list(tmp_path.iterdir()) == []  # (no trash folder made for nothing)


def test_a_file_of_the_trash_that_cannot_be_read_is_skipped_with_a_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "", None)
    good_id = user_motions.trash("u_hungry")
    good = json.loads((user_motions.TRASH_DIR / f"{good_id}.json").read_text())
    stamp = "20260101T000000000000"
    (user_motions.TRASH_DIR / f"u_broken-{stamp}.json").write_text("{not json")
    (user_motions.TRASH_DIR / f"u_renamed-{stamp}.json").write_text(json.dumps({**good, "name": "u_other"}))
    (user_motions.TRASH_DIR / f"u_notime-{stamp}.json").write_text(
        json.dumps({k: v for k, v in good.items() if k != "trashed"} | {"name": "u_notime"}))
    (user_motions.TRASH_DIR / "no_id.json").write_text(json.dumps(good))
    (user_motions.TRASH_DIR / "notes.txt").write_text("not a motion")
    assert [t["id"] for t in user_motions.trashed()] == [good_id]
    got = capsys.readouterr()
    assert got.out == ""  # (stdout is the --store-info JSON's: the lines go to stderr)
    lines = got.err.strip().splitlines()
    assert len(lines) == 4
    for file in ("u_broken-", "u_renamed-", "u_notime-", "no_id.json"):
        assert sum(file in line for line in lines) == 1
    with pytest.raises(ValueError):  # a restore of what cannot be read leaves it where it is
        user_motions.restore(f"u_broken-{stamp}")
    assert (user_motions.TRASH_DIR / f"u_broken-{stamp}.json").exists()
    assert user_motions.restore(good_id) == "u_hungry"


def test_the_folder_time_moves_with_a_trash_and_a_restore(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "made")
    user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "", None)
    os.utime(tmp_path / "made", (1000, 1000))
    os.utime(tmp_path / "made" / "u_hungry.json", (1000, 1000))
    trash_id = user_motions.trash("u_hungry")
    assert user_motions.dir_mtime() > 1000.0
    os.utime(tmp_path / "made", (1000, 1000))
    assert user_motions.dir_mtime() == 1000.0
    user_motions.restore(trash_id)
    assert user_motions.dir_mtime() > 1000.0


def test_an_import_is_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "", None)
    good = user_motions.export("u_hungry")
    for bad in ({**good, "name": "cry"}, {**good, "name": "../x"}, {**good, "kind": "기타"}, {**good, "label": ""},
                {**good, "motion": {"name": "u_hungry"}}, {k: v for k, v in good.items() if k != "motion"}, "text", None):
        with pytest.raises(ValueError):
            user_motions.import_(bad)
    assert [p.name for p in tmp_path.iterdir()] == ["u_hungry.json"]
    # a name from another Mac keeps its own when it is free
    assert user_motions.import_({**good, "name": "u_glad", "motion": {**good["motion"], "name": "u_glad"}}) == "u_glad"
    assert user_motions.load_all()["u_glad"].name == "u_glad"


def test_the_folder_time_moves_with_a_save_and_a_delete(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "made")
    assert user_motions.dir_mtime() == 0.0
    user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "", None)
    for p in [tmp_path / "made", tmp_path / "made" / "u_hungry.json"]:
        os.utime(p, (1000, 1000))
    assert user_motions.dir_mtime() == 1000.0
    user_motions.save("u_hungry", "배고픔 2", "감정", hungry(), {}, "", None)  # replaced in place
    after_save = user_motions.dir_mtime()
    assert after_save > 1000.0
    os.utime(tmp_path / "made", (1000, 1000))
    os.utime(tmp_path / "made" / "u_hungry.json", (1000, 1000))
    user_motions.delete("u_hungry")
    assert user_motions.dir_mtime() > 1000.0


def test_the_folder_is_set_by_the_environment():
    out = subprocess.run([sys.executable, "-c", "import user_motions; print(user_motions.USER_MOTIONS_DIR)"],
                         cwd=ROOT / "pipeline", capture_output=True, text=True, check=True,
                         env={**os.environ, "AVATAR_USER_MOTIONS_DIR": "/somewhere/made"}).stdout.strip()
    assert out == "/somewhere/made"
    env = {k: v for k, v in os.environ.items() if k != "AVATAR_USER_MOTIONS_DIR"}
    out = subprocess.run([sys.executable, "-c", "import user_motions; print(user_motions.USER_MOTIONS_DIR)"],
                         cwd=ROOT / "pipeline", capture_output=True, text=True, check=True, env=env).stdout.strip()
    assert out == str(ROOT / "user_motions")


def test_store_info_lists_a_made_motion_but_keeps_the_accessory_hashes(tmp_path, monkeypatch):
    """A saved motion (even a longer one than the code's) never moves the accessory pieces' hashes: that would
    make every item's accessory fragments stale."""
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    before = catalog_rig.store_info()
    assert "u_long" not in before["motions"]
    longest = max(m["frames"] for m in before["motions"].values())
    # (one longer than the maker makes from rest: a file imported, or made over a long base)
    edit, _ = motion_edit.clean_edit({"frames": 60, "face_span": [8, 50], "keys": []}, None)
    long = dataclasses.replace(motion_edit.build(edit, None, "u_long"), frames=240, face_span=(8, 230))
    assert long.frames > longest
    user_motions.save("u_long", "긴 모션", "동작", long, edit, "", None)
    after = catalog_rig.store_info()
    assert after["motions"]["u_long"]["frames"] == 240 and after["motions"]["u_long"]["label"] == ["동작", "긴 모션"]
    assert {k: v for k, v in after["motions"].items() if k != "u_long"} == before["motions"]
    assert (after["accessoryHash"], after["tailSwayHash"]) == (before["accessoryHash"], before["tailSwayHash"])
    # the accessories' stored tracks are made over the code's motions too
    assert catalog_rig.accessory_motion(catalog_rig.all_motions()).frames == longest


# ---- graphics (모션 만들기 2단계): an import is as clean as the maker's own graphics, or it is refused

@pytest.fixture
def tmp_user_motions(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    return tmp_path


def exported_with_graphic(name="u_flame"):
    """The record of a saved motion with the flame drawn into it, as a file from another Mac would hold it."""
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    user_motions.save(name, "불꽃", "동작", motion_edit.build(edit, None, name), edit, "불꽃을 그려 줘", None)
    return json.loads(json.dumps(user_motions.export(name)))


def test_an_imported_motion_with_a_clean_graphic_keeps_it(tmp_user_motions):
    data = exported_with_graphic()
    name = user_motions.import_(data)
    assert name == "u_flame_2"
    got = user_motions.load_all()[name]
    assert got.graphics == data["motion"]["graphics"] and {"g_flame_0", "g_flame_1"} <= set(got.opacity)


def test_an_imported_motion_with_a_bad_graphic_is_refused(tmp_user_motions):
    data = exported_with_graphic()
    data["motion"]["graphics"][0]["pieces"][0]["shapes"][0]["fill"] = "#123456"   # (not a color of the palette)
    with pytest.raises(ValueError, match="그림"):
        user_motions.import_(data)
    assert [p.name for p in tmp_user_motions.iterdir()] == ["u_flame.json"]


@pytest.mark.parametrize("spoil", [
    lambda g: g[0]["pieces"][0]["shapes"][0].update(type="polygon"),             # a shape there is none of
    lambda g: g[0]["pieces"][0]["shapes"][0].update(r=0.123),                   # past two decimals: cleaning rounds it
    lambda g: g[0]["pieces"][1]["shapes"][0].update(d="M0 0A1 1 0 0 1 2 2"),    # an arc
    lambda g: g[0]["pieces"][0]["shapes"][0].update(cx=99.0),                   # past the coordinates' range
    lambda g: g[0]["pieces"][0]["shapes"][0].update(opacity=0.1),               # past the opacity's range
    lambda g: g[0]["pieces"][0]["shapes"][0].update(stroke="#F2463A"),          # a fill and a stroke
    lambda g: g[0].update(name="Flame"),                                         # not a name
    lambda g: g[0].update(anchor="nose"),                                        # an anchor there is none of
    lambda g: g[0].update(extra=1),                                              # an item it does not know
    lambda g: g.append(dict(g[0])),                                              # two of one name
    lambda g: g[0]["pieces"].extend([g[0]["pieces"][0]] * 8),                   # past the cap of pieces
    lambda g: g[0]["pieces"][0].update(keys=[]),                                 # keys there are none of (in the defs)
])
def test_each_way_a_graphic_is_not_clean_is_refused(tmp_user_motions, spoil):
    data = exported_with_graphic()
    spoil(data["motion"]["graphics"])
    with pytest.raises(ValueError):
        user_motions.import_(data)
    assert [p.name for p in tmp_user_motions.iterdir()] == ["u_flame.json"]


@pytest.mark.parametrize("graphics", ["flame", {"name": "flame"}, 7, [1], [[]], [{"name": "flame"}]])
def test_graphics_of_another_form_are_refused_not_crashed(tmp_user_motions, graphics):
    data = exported_with_graphic()
    data["motion"]["graphics"] = graphics
    with pytest.raises(ValueError):
        user_motions.import_(data)


def test_tracks_of_a_graphic_the_motion_does_not_have_are_refused(tmp_user_motions):
    base = exported_with_graphic()
    named_otherwise = json.loads(json.dumps(base))
    named_otherwise["motion"]["graphics"][0]["name"] = "ember"        # g_flame_* play a graphic named flame
    gone = json.loads(json.dumps(base))
    del gone["motion"]["graphics"]                                     # none at all
    fewer = json.loads(json.dumps(base))
    del fewer["motion"]["graphics"][0]["pieces"][1]                    # g_flame_1 has no piece
    for data in (named_otherwise, gone, fewer):
        with pytest.raises(ValueError, match="g_flame"):
            user_motions.import_(data)
    assert [p.name for p in tmp_user_motions.iterdir()] == ["u_flame.json"]


def test_a_motion_with_no_graphics_imports_as_before(tmp_user_motions):
    user_motions.save("u_hungry", "배고픔", "감정", hungry(), {}, "", None)
    good = user_motions.export("u_hungry")
    assert "graphics" not in good["motion"]
    assert user_motions.import_(good) == "u_hungry_2"
    assert user_motions.import_({**good, "motion": {**good["motion"], "graphics": None}}) == "u_hungry_3"
    assert user_motions.import_({**good, "motion": {**good["motion"], "graphics": []}}) == "u_hungry_4"


def test_new_graphics_over_a_base_s_fill_only_the_room_it_leaves_and_the_motion_imports(tmp_user_motions):
    """The cap (MAX_GRAPHICS) is the motion's: over a base with 3 graphics, of 2 new ones the last is cut and said, and
    the saved motion of 4 is imported (one of 5 was refused)."""
    def named(n):
        g = flame()
        g["name"] = n
        return g
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [named("a"), named("b"), named("c")]}, None)
    user_motions.save("u_a", "A", "동작", motion_edit.build(edit, None, "u_a"), edit, "a", None)
    base = user_motions.load_all()["u_a"]
    edit2, fixes = motion_edit.clean_edit({**from_rest(60), "graphics": [named("d"), named("e")]}, base)
    assert [g["name"] for g in edit2["graphics"]] == ["d"]
    assert fixes == ["그림 2개 → 1개 (상한 4개에 베이스의 그림 3개가 들어 있어 뒤의 것을 뺌)"], fixes
    made = motion_edit.build(edit2, base, "u_b")
    assert [g["name"] for g in made.graphics] == ["a", "b", "c", "d"]
    user_motions.save("u_b", "B", "동작", made, edit2, "b", "u_a")
    assert user_motions.import_(json.loads(json.dumps(user_motions.export("u_b")))) == "u_b_2"
    # a base graphic dropped makes room again; cleaning the cleaned layer changes nothing (a draft gone on from)
    edit3, fixes3 = motion_edit.clean_edit({**from_rest(60), "drop": ["a"], "graphics": [named("d"), named("e")]},
                                           base)
    assert [g["name"] for g in edit3["graphics"]] == ["d", "e"] and not any("상한" in f for f in fixes3), fixes3
    assert motion_edit.clean_edit(json.loads(json.dumps(edit2)), base) == (edit2, [])


# ---------------------------------------------------------------- the release (the engine bundle takes these)
def drawing(name="u_flame"):
    """A saved motion that draws a graphic of its own (the flame), its file's name."""
    edit, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    user_motions.save(name, "불꽃", "동작", motion_edit.build(edit, None, name), edit, "불꽃을 그려 줘", None)
    return name


def plain(name="u_hungry"):
    user_motions.save(name, "배고픔", "감정", hungry(name), {}, "허기져서…", None)
    return name


def marked(path, release):
    """A file's "release" set by hand (as a file edited or handed in from elsewhere would have it)."""
    data = json.loads(path.read_text())
    data["release"] = release
    path.write_text(json.dumps(data, ensure_ascii=False))


def test_a_motion_is_released_and_taken_back(tmp_user_motions):
    name = plain()
    assert user_motions.set_release(name, True)["release"] is True
    assert list(user_motions.released()[0]) == [name]
    user_motions.set_release(name, False)
    assert user_motions.released() == ({}, {})
    assert "release" not in json.loads((tmp_user_motions / f"{name}.json").read_text())


def test_a_motion_that_draws_is_not_released(tmp_user_motions):
    name = drawing()
    with pytest.raises(ValueError) as e:
        user_motions.set_release(name, True)
    assert str(e.value) == user_motions.RELEASE_GRAPHICS
    assert "release" not in json.loads((tmp_user_motions / f"{name}.json").read_text())
    with pytest.raises(ValueError, match="그런 모션이 없습니다"):
        user_motions.set_release("u_none", True)


def test_a_save_is_a_change_and_marks_it_test(tmp_user_motions):
    """태깅: a motion made or changed is 테스트 till it is marked 릴리즈 again; a caller that keeps a mark (an import of
    the work zip) says so."""
    name = plain("u_flame")
    assert user_motions.release_marks() == set()  # (made: 테스트)
    user_motions.set_release(name, True)
    plain("u_flame")
    assert user_motions.released() == ({}, {}) and user_motions.release_marks() == set()
    user_motions.save(name, "배고픔", "감정", hungry(name), {}, "허기져서…", None, release=True)
    assert list(user_motions.released()[0]) == [name]
    drawing("u_flame")
    assert "release" not in json.loads((tmp_user_motions / f"{name}.json").read_text())


def test_the_code_motions_are_released_till_this_mac_marks_them_test(tmp_user_motions):
    assert user_motions.code_tests() == set()
    user_motions.set_code_stage("smile", "test")
    user_motions.set_code_stage("cry", "test")
    user_motions.set_code_stage("cry", "release")
    assert user_motions.code_tests() == {"smile"}
    assert user_motions.load_all() == {} and user_motions.release_marks() == set()  # (no motion's file)
    for bad in (("u_hungry", "test"), ("smile", "done"), (None, "test")):
        with pytest.raises(ValueError):
            user_motions.set_code_stage(*bad)
    (tmp_user_motions / ".marks" / "code.json").write_text("{not json")
    assert user_motions.code_tests() == set()


def test_released_leaves_out_what_draws_and_what_is_not_true(tmp_user_motions):
    marked(tmp_user_motions / f"{drawing()}.json", True)
    marked(tmp_user_motions / f"{plain()}.json", "yes")
    motions, left = user_motions.released()
    assert motions == {} and left == {"u_flame": user_motions.RELEASE_GRAPHICS}


@pytest.mark.parametrize("broken", ["kind", "motion"])
def test_a_marked_file_that_cannot_be_read_is_left_out_with_a_fixed_reason(tmp_user_motions, broken, capsys):
    """A file marked for release that is no motion's record (a kind of its own) or whose motion cannot be made: left
    out with the one fixed sentence (what the file holds is never sent on to the package tab), the cause on stderr."""
    path = tmp_user_motions / f"{plain()}.json"
    data = json.loads(path.read_text())
    if broken == "kind":
        data["kind"] = "동작1"
    else:
        data["motion"] = {"name": "u_hungry", "secret_key": 1}
    path.write_text(json.dumps({**data, "release": True}, ensure_ascii=False))
    assert user_motions.released() == ({}, {"u_hungry": user_motions.RELEASE_UNREADABLE})
    assert "u_hungry" in capsys.readouterr().err


def test_a_file_that_is_no_json_is_not_known_to_be_marked(tmp_user_motions):
    (tmp_user_motions / "u_odd.json").write_text("{not json")
    assert user_motions.released() == ({}, {})


def test_released_leaves_out_a_motion_not_at_30_fps(tmp_user_motions):
    user_motions.save("u_slow", "느림", "동작", dataclasses.replace(hungry("u_slow"), fps=24), {}, "", None)
    marked(tmp_user_motions / "u_slow.json", True)
    assert user_motions.released() == ({}, {"u_slow": "24 fps (엔진의 모션은 30 fps)"})


def test_released_reads_the_folder_it_is_given(tmp_path, monkeypatch):
    other = tmp_path / "other"
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", other)
    user_motions.set_release(plain(), True)
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "empty")
    assert user_motions.released() == ({}, {})
    assert list(user_motions.released(other)[0]) == ["u_hungry"]


def test_a_trashed_motion_is_not_released_and_comes_back_released(tmp_user_motions):
    name = plain()
    user_motions.set_release(name, True)
    trash_id = user_motions.trash(name)
    assert user_motions.released() == ({}, {})
    assert user_motions.restore(trash_id) == name
    assert list(user_motions.released()[0]) == [name]


def test_release_marks_reads_the_records(tmp_user_motions):
    user_motions.set_release(plain(), True)
    marked(tmp_user_motions / f"{drawing()}.json", True)   # (marked by hand: the record says so, the bundle leaves it out)
    plain("u_kept")
    assert user_motions.release_marks() == {"u_hungry", "u_flame"}


def test_store_info_says_which_motions_draw_and_how_each_is_marked(tmp_user_motions):
    user_motions.set_release(plain(), True)
    drawing()
    user_motions.set_code_stage("cry", "test")
    listed = catalog_rig.store_info()["motions"]
    assert listed["u_hungry"]["stage"] == "release" and "graphics" not in listed["u_hungry"]
    assert listed["u_flame"]["graphics"] is True and listed["u_flame"]["stage"] == "test"
    assert listed["smile"]["stage"] == "release" and "graphics" not in listed["smile"]
    assert listed["cry"]["stage"] == "test"


def test_an_import_keeps_the_release(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "a")
    user_motions.set_release(plain(), True)
    data = json.loads(json.dumps(user_motions.export("u_hungry")))
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "b")
    assert user_motions.import_(data) == "u_hungry"
    assert list(user_motions.released()[0]) == ["u_hungry"]


def test_released_takes_the_motions_named_whatever_their_mark(tmp_user_motions):
    """데이터 내보내기: the motions named go whatever their mark; one that draws, or has no file, is left out with why."""
    plain()
    drawing()
    motions, left = user_motions.released(names=["u_hungry", "u_flame", "u_none"])
    assert list(motions) == ["u_hungry"]
    assert left == {"u_flame": user_motions.RELEASE_GRAPHICS, "u_none": user_motions.RELEASE_UNREADABLE}
    assert user_motions.released(names=[]) == ({}, {})
    with pytest.raises(ValueError):
        user_motions.released(names=["smile"])
