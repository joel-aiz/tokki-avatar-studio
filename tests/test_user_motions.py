import dataclasses
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build
import catalog_rig
import motion_data
import motion_edit
import motions
import user_motions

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


def test_without_a_folder_or_without_files_nothing_is_listed(tmp_path, monkeypatch):
    code = {make().name for make in motions.ALL}
    for folder in (tmp_path / "not_there", tmp_path):  # no folder; an empty one
        monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", folder)
        assert user_motions.load_all() == {} and user_motions.labels() == {}
        assert set(catalog_rig.all_motions()) == code
        assert catalog_rig.motion_labels() == build.LABELS and catalog_rig.motion_labels() is not build.LABELS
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
