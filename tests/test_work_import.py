"""작업 가져오기: another designer's work zip (작업 내보내기's) taken into this studio. Asked first (what is in it, how each
piece stands against this studio's), then taken with the pieces chosen: nothing deleted, a motion or a set never
replaced (a copy comes in), an item setting that differs replaced only when chosen, item settings only from a zip made
on the catalog version in use. Every file is in a folder of the test's own; the catalog is the tests' (0.52.5)."""
import base64
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import accessories  # noqa: E402
import hair_motion  # noqa: E402
import motion_types  # noqa: E402
import studio_server  # noqa: E402
import user_motions  # noqa: E402
from test_motion_create_server import _raw, server  # noqa: E402,F401  (the studio in this process, on a free port)
from test_user_motions import hungry  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "catalog"
WINGS = {"flap_L": {"ids": ["Union"], "side": "L"}, "flap_R": {"ids": ["Union"], "side": "R"}}
EARS = {"ear_L": {"ids": ["Union", "Union_2"], "side": "L"}, "ear_R": {"ids": ["Union", "Union_2"], "side": "R"}}
CALM = {"front": {"follow": "off", "wind": None}, "back": {"follow": "off", "wind": None}}
SET = {"id": "couple", "name": "커플", "createdAt": 1, "catalogVersion": "0.52.5", "selection": {"hair": "hair001"}}


@pytest.fixture
def here(tmp_path, monkeypatch):
    """This studio: a loaded catalog version v1 (0.52.5, the tests' catalog), its item settings, the motion types, the
    motions and the sets, each in a folder of the test's own; jobs recorded, not run."""
    version = tmp_path / "catalogs" / "v1"
    version.mkdir(parents=True)
    (version / "meta.json").write_text(json.dumps({"version": "0.52.5", "name": "v1", "loadedAt": 1}))
    for name in ("catalog.json", "assets"):
        (version / name).symlink_to(FIXTURE / name)
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(version))
    monkeypatch.setattr(accessories, "ACCESSORY_PARTS", version / "accessory_parts.json")
    monkeypatch.setattr(hair_motion, "HAIR_MOTION", version / "hair_motion.json")
    monkeypatch.setattr(motion_types, "MOTION_TYPES", tmp_path / "motion_types.json")
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "user_motions")
    monkeypatch.setattr(studio_server, "SETS_DIR", tmp_path / "sets")
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    jobs = []
    monkeypatch.setattr(studio_server, "new_job", lambda items, *a, **k: jobs.append(items) or {
        "id": "j1", "label": a[2] if len(a) > 2 else "", "action": "generate", "state": "queued", "done": 0, "total": 0,
        "message": "", "created": 0})
    return {"version": version, "jobs": jobs, "tmp": tmp_path}


def work_zip(files, catalog="0.52.5"):
    """A work zip (as 작업 내보내기 writes one) of {name: JSON value}, in base64 as the page sends it."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("manifest.json", json.dumps({"app": "20261207-abc1234", "made": "2026-12-07T10:00:00+09:00",
                                                "catalog": catalog and {"name": "v1", "version": catalog},
                                                "files": ["manifest.json", *files]}))
        for name, value in files.items():
            z.writestr(name, value if isinstance(value, (str, bytes)) else json.dumps(value, ensure_ascii=False))
    return base64.b64encode(out.getvalue()).decode()


def motion_record(name="u_hungry", label="배고픔"):
    """A motion's file as user_motions keeps it (written in a folder of its own, then read back)."""
    return json.loads(json.dumps(user_motions.save(name, label, "감정", hungry(name), {}, "", None)))


def states(plan):
    return {e["key"]: e["state"] for e in plan["entries"]}


def test_the_check_says_how_each_piece_stands_and_writes_nothing(here):
    (here["version"] / "accessory_parts.json").write_text(json.dumps({"headwear029": EARS}))
    motion_types.save({"spitem001": "animal"})
    record = motion_record()  # (this studio has it: the zip's is the same)
    studio_server.save_set("couple", SET)
    zip64 = work_zip({"catalog/accessory_parts.json": {"backitem004": WINGS, "headwear029": {**EARS, "ear_L": WINGS["flap_L"]}},
                      "catalog/hair_motion.json": {"hair001": CALM}, "settings/motion_types.json": {"spitem001": "tub"},
                      f"user_motions/{record['name']}.json": record, "sets/couple.json": {**SET, "name": "다른 커플"},
                      "notes.txt": "hello"})
    before = sorted(p.relative_to(here["tmp"]) for p in here["tmp"].rglob("*"))
    plan = studio_server.work_import_check({"zip": zip64})
    assert sorted(p.relative_to(here["tmp"]) for p in here["tmp"].rglob("*")) == before
    assert plan["catalog"] == {"zip": "0.52.5", "current": "0.52.5", "same": True}
    assert plan["manifest"] == {"app": "20261207-abc1234", "made": "2026-12-07T10:00:00+09:00"}
    assert states(plan) == {"accessory/backitem004": "new", "accessory/headwear029": "differs", "hair/hair001": "new",
                            "type/spitem001": "differs", "motion/u_hungry": "same", "set/couple": "copy"}
    assert plan["skipped"] == ["notes.txt"]


@pytest.mark.parametrize("zip_released", [True, False])
def test_a_motion_that_differs_only_by_its_release_mark_is_the_same(here, zip_released):
    """The release mark is this Mac's choice of what its engine package holds: a zip's motion that is this studio's
    but for the mark is the same motion (no copy comes in to ship twice), and this studio's mark stays as it is."""
    record = motion_record()
    if not zip_released:
        user_motions.set_release("u_hungry", True)
    zipped = {**record, "release": True} if zip_released else record
    zip64 = work_zip({"user_motions/u_hungry.json": zipped})
    assert states(studio_server.work_import_check({"zip": zip64}))["motion/u_hungry"] == "same"
    studio_server.work_import_apply({"zip": zip64, "take": ["motion/u_hungry"]})
    assert sorted(p.name for p in (here["tmp"] / "user_motions").glob("*.json")) == ["u_hungry.json"]
    assert list(user_motions.released()[0]) == ([] if zip_released else ["u_hungry"])


def test_apply_takes_the_new_and_the_copies_and_the_differences_only_when_chosen(here):
    (here["version"] / "accessory_parts.json").write_text(json.dumps({"headwear029": EARS}))
    motion_types.save({"spitem001": "animal", "spitem002": "tub"})
    record = motion_record()
    (user_motions.USER_MOTIONS_DIR / "u_hungry.json").write_text(
        json.dumps({**record, "label": "내 배고픔"}, ensure_ascii=False))  # (this studio's own, not the zip's)
    studio_server.save_set("couple", SET)
    theirs = {**EARS, "ear_L": WINGS["flap_L"]}
    zip64 = work_zip({"catalog/accessory_parts.json": {"backitem004": WINGS, "headwear029": theirs},
                      "catalog/reviewed.json": {"items": ["bditem/backitem004"]},
                      "settings/motion_types.json": {"spitem001": "tub", "spitem002": "animal"},
                      "user_motions/u_hungry.json": record, "sets/couple.json": {**SET, "name": "다른 커플"}})
    got = studio_server.work_import_apply({"zip": zip64, "take": ["type/spitem002"]})
    assert got["added"] == {"accessory": 1, "hair": 0, "type": 1, "outfit": 0, "motion": 1, "set": 1}
    assert got["renamed"] == [{"group": "motion", "from": "u_hungry", "to": "u_hungry_2"},
                              {"group": "set", "from": "couple", "to": "couple-2"}]
    assert accessories.load(accessories.ACCESSORY_PARTS) == {"headwear029": EARS, "backitem004": WINGS}  # (mine kept)
    assert motion_types.load() == {"spitem001": "animal", "spitem002": "animal"}  # (only the one taken)
    assert json.loads((user_motions.USER_MOTIONS_DIR / "u_hungry.json").read_text())["label"] == "내 배고픔"
    assert json.loads((user_motions.USER_MOTIONS_DIR / "u_hungry_2.json").read_text())["label"] == "배고픔"
    sets = {s["id"]: s["name"] for s in studio_server.list_sets()}
    assert sets == {"couple": "커플", "couple-2": "다른 커플"}
    assert here["jobs"] == [[("bditem", "backitem004")]] and got["job"]["id"] == "j1"
    assert json.loads((here["version"] / "reviewed.json").read_text())["items"] == ["bditem/backitem004"]
    assert states(got["plan"])["accessory/backitem004"] == "same"  # (read again after: taken)


def test_a_difference_taken_replaces_this_studios_setting(here):
    (here["version"] / "accessory_parts.json").write_text(json.dumps({"headwear029": EARS}))
    theirs = {**EARS, "ear_L": WINGS["flap_L"]}
    zip64 = work_zip({"catalog/accessory_parts.json": {"headwear029": theirs}})
    got = studio_server.work_import_apply({"zip": zip64, "take": ["accessory/headwear029"]})
    assert got["added"]["accessory"] == 1
    assert accessories.load(accessories.ACCESSORY_PARTS) == {"headwear029": theirs}
    assert here["jobs"] == [[("headwear", "headwear029")]]


def test_item_settings_of_another_catalog_version_are_left_out(here):
    zip64 = work_zip({"catalog/accessory_parts.json": {"backitem004": WINGS},
                      "catalog/hair_motion.json": {"hair001": CALM},
                      "settings/motion_types.json": {"spitem001": "tub"}}, catalog="0.53.0")
    plan = studio_server.work_import_check({"zip": zip64})
    assert plan["catalog"]["same"] is False
    assert states(plan) == {"accessory/backitem004": "skip", "hair/hair001": "skip", "type/spitem001": "new"}
    assert "카탈로그 버전이 달라" in plan["entries"][0]["note"]
    got = studio_server.work_import_apply({"zip": zip64, "take": ["accessory/backitem004"]})
    assert got["added"] == {"accessory": 0, "hair": 0, "type": 1, "outfit": 0, "motion": 0, "set": 0}
    assert not accessories.ACCESSORY_PARTS.exists() and here["jobs"] == []


def test_a_piece_that_cannot_be_taken_says_why_and_the_rest_comes_in(here):
    broken = {**motion_record("u_odd"), "kind": "기타"}
    (user_motions.USER_MOTIONS_DIR / "u_odd.json").unlink()
    zip64 = work_zip({"catalog/accessory_parts.json": {"nosuch001": WINGS, "backitem004": WINGS},
                      "user_motions/u_odd.json": broken, "sets/bad.json": {"selection": "no"}})
    plan = studio_server.work_import_check({"zip": zip64})
    skips = {e["key"]: e["note"] for e in plan["entries"] if e["state"] == "skip"}
    assert set(skips) == {"accessory/nosuch001", "motion/u_odd", "set/bad"}
    assert skips["accessory/nosuch001"] == "이 카탈로그에 없는 아이템입니다"
    got = studio_server.work_import_apply({"zip": zip64})
    assert got["added"]["accessory"] == 1 and not (user_motions.USER_MOTIONS_DIR / "u_odd.json").exists()


@pytest.mark.parametrize("body, said", [
    ({}, "zip:"),
    ({"zip": "not base64!"}, "작업 zip이 아닙니다"),
    ({"zip": base64.b64encode(b"PK no zip").decode()}, "작업 zip이 아닙니다"),
])
def test_what_is_no_work_zip_is_refused(here, body, said):
    with pytest.raises(ValueError, match=said):
        studio_server.work_import_check(body)


def test_a_zip_without_a_manifest_or_with_a_file_that_is_not_json_is_refused_whole(here):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("sets/couple.json", json.dumps(SET))
    with pytest.raises(ValueError, match="작업 zip이 아닙니다"):
        studio_server.work_import_check({"zip": base64.b64encode(out.getvalue()).decode()})
    zip64 = work_zip({"sets/couple.json": SET, "sets/solo.json": "{not json"})
    with pytest.raises(ValueError, match="sets/solo.json이\\(가\\) JSON이 아닙니다"):
        studio_server.work_import_apply({"zip": zip64})
    assert studio_server.list_sets() == []


def test_names_that_are_no_part_of_a_work_never_become_paths(here):
    zip64 = work_zip({"sets/../../evil.json": SET, "user_motions/../x.json": {"name": "x"}, "catalog/other.json": {}})
    plan = studio_server.work_import_check({"zip": zip64})
    assert plan["entries"] == []
    assert sorted(plan["skipped"]) == ["catalog/other.json", "sets/../../evil.json", "user_motions/../x.json"]
    studio_server.work_import_apply({"zip": zip64})
    assert not (here["tmp"] / "evil.json").exists() and studio_server.list_sets() == []


def test_a_file_bigger_than_it_may_be_is_refused(here, monkeypatch):
    monkeypatch.setattr(studio_server, "WORK_IMPORT_FILE_MAX", 100)
    with pytest.raises(ValueError, match="파일이 너무 큽니다"):
        studio_server.work_import_check({"zip": work_zip({"sets/couple.json": {**SET, "name": "x" * 200}})})


# ---------------------------------------------------------------- a motion taken or left one by one, or replacing mine
def mine_and_theirs(here):
    """A zip of u_hungry (this studio has one of its own of that name, labelled 내 배고픔) and u_nod (written here too by
    motion_record: the same here until a test takes it away)."""
    record = motion_record()
    (user_motions.USER_MOTIONS_DIR / "u_hungry.json").write_text(
        json.dumps({**record, "label": "내 배고픔"}, ensure_ascii=False))
    return work_zip({"user_motions/u_hungry.json": record, "user_motions/u_nod.json": motion_record("u_nod", "끄덕")})


def test_the_plan_says_which_copies_can_replace_mine(here):
    plan = studio_server.work_import_check({"zip": mine_and_theirs(here)})
    entry = next(e for e in plan["entries"] if e["key"] == "motion/u_hungry")
    assert entry["state"] == "copy" and entry["replaceable"] is True and entry["mine"] == "내 배고픔"
    assert "replaceable" not in next(e for e in plan["entries"] if e["key"] == "motion/u_nod")


def test_a_motion_skipped_does_not_come_in(here):
    zip64 = mine_and_theirs(here)
    (user_motions.USER_MOTIONS_DIR / "u_nod.json").unlink()  # (new to this studio now)
    got = studio_server.work_import_apply({"zip": zip64, "skip": ["motion/u_nod", "motion/u_hungry"]})
    assert got["added"]["motion"] == 0 and got["replaced"] == [] and got["deleteJob"] is None
    assert sorted(p.name for p in user_motions.USER_MOTIONS_DIR.glob("*.json")) == ["u_hungry.json"]


def test_a_replace_trashes_mine_keeps_my_mark_and_deletes_its_pieces(here, monkeypatch):
    zip64 = mine_and_theirs(here)
    user_motions.set_release("u_hungry", True)
    monkeypatch.setattr(studio_server.catalog_rig, "load_manifest",
                        lambda: {"items": {"face/face001": {"motions": {"u_hungry": {}}}, "hair/hair001": {"motions": {}}}})
    got = studio_server.work_import_apply({"zip": zip64, "replace": ["motion/u_hungry"]})
    saved = json.loads((user_motions.USER_MOTIONS_DIR / "u_hungry.json").read_text())
    assert saved["label"] == "배고픔" and saved["release"] is True
    assert [t["name"] for t in user_motions.trashed()] == ["u_hungry"]
    assert [r["name"] for r in got["replaced"]] == ["u_hungry"] and got["replaced"][0]["trashId"].startswith("u_hungry-")
    assert got["deleteJob"] is not None and got["added"]["motion"] == 1 and got["renamed"] == []
    assert here["jobs"] == [[("face", "face001")]]
    assert not (user_motions.USER_MOTIONS_DIR / "u_hungry_2.json").exists()


def test_a_replace_of_an_unmarked_motion_stays_unmarked(here):
    zip64 = work_zip({"user_motions/u_hungry.json": {**motion_record(), "release": True}})
    (user_motions.USER_MOTIONS_DIR / "u_hungry.json").write_text(
        json.dumps({**motion_record(), "label": "내 배고픔"}, ensure_ascii=False))
    studio_server.work_import_apply({"zip": zip64, "replace": ["motion/u_hungry"]})
    saved = json.loads((user_motions.USER_MOTIONS_DIR / "u_hungry.json").read_text())
    assert saved["label"] == "배고픔" and "release" not in saved


@pytest.mark.parametrize("body, said", [
    ({"replace": ["motion/u_nod"]}, "motion/u_nod: 대체할 수 있는 모션이 아닙니다"),  # (new here)
    ({"replace": ["motion/u_x"]}, "motion/u_x: 대체할 수 있는 모션이 아닙니다"),     # (not in the zip)
    ({"skip": ["set/couple"]}, "set/couple: 가져오지 않을 수 있는 모션이 아닙니다"),
    ({"skip": ["motion/u_hungry"], "replace": ["motion/u_hungry"]},
     "motion/u_hungry: 가져오지 않기와 대체를 함께 고를 수 없습니다"),
    ({"replace": "motion/u_hungry"}, "replace: 대체할 모션의 키 목록이어야 합니다"),
    ({"skip": [1]}, "skip: 가져오지 않을 모션의 키 목록이어야 합니다")])
def test_a_wrong_choice_is_refused_and_writes_nothing(here, body, said):
    zip64 = mine_and_theirs(here)
    (user_motions.USER_MOTIONS_DIR / "u_nod.json").unlink()
    before = sorted(p.relative_to(here["tmp"]) for p in here["tmp"].rglob("*"))
    with pytest.raises(ValueError) as refused:
        studio_server.work_import_apply({"zip": zip64, **body})
    assert str(refused.value) == said
    assert sorted(p.relative_to(here["tmp"]) for p in here["tmp"].rglob("*")) == before


def test_a_file_of_mine_that_cannot_be_read_cannot_be_replaced(here):
    record = motion_record()
    (user_motions.USER_MOTIONS_DIR / "u_hungry.json").write_text("{not json")
    zip64 = work_zip({"user_motions/u_hungry.json": record})
    entry = next(e for e in studio_server.work_import_check({"zip": zip64})["entries"] if e["key"] == "motion/u_hungry")
    assert entry["state"] == "copy" and "replaceable" not in entry and "mine" not in entry
    with pytest.raises(ValueError, match="대체할 수 있는 모션이 아닙니다"):
        studio_server.work_import_apply({"zip": zip64, "replace": ["motion/u_hungry"]})
    assert (user_motions.USER_MOTIONS_DIR / "u_hungry.json").read_text() == "{not json"


@pytest.mark.parametrize("mine", ["[1, 2]", '"text"', '{"name": "SECRET_TEXT", "label": "x"}'])
def test_a_file_of_mine_that_is_no_motion_is_not_replaceable_and_the_check_goes_on(here, mine):
    """A file of mine that parses as JSON but is no motion (no object, the wrong name...) cannot go to the trash
    (user_motions.trash reads it as a motion): the check says it is a copy only, and does not fail."""
    record = motion_record()  # (written here by user_motions.save: then mine put in its place)
    (user_motions.USER_MOTIONS_DIR / "u_hungry.json").write_text(mine)
    zip64 = work_zip({"user_motions/u_hungry.json": record})
    entry = next(e for e in studio_server.work_import_check({"zip": zip64})["entries"] if e["key"] == "motion/u_hungry")
    assert entry["state"] == "copy" and "replaceable" not in entry and "mine" not in entry
    with pytest.raises(ValueError) as refused:
        studio_server.work_import_apply({"zip": zip64, "replace": ["motion/u_hungry"]})
    assert "SECRET_TEXT" not in str(refused.value)


def test_a_v2_motion_comes_in_new_as_a_copy_or_in_place_of_mine(here):
    import motion_v2
    mine = motion_v2.save({"motion": motion_v2.fake_motion("", None), "label": "인사", "request": "손 흔들어 줘"})
    name, key = mine["name"], f"motion/{mine['name']}"
    theirs = {**mine, "label": "큰 인사"}
    zip_of = lambda r, n=name: work_zip({f"user_motions/v2/{n}.json": r})  # noqa: E731
    assert states(studio_server.work_import_check({"zip": zip_of(mine)})) == {key: "same"}
    (entry,) = studio_server.work_import_check({"zip": zip_of(theirs)})["entries"]
    assert (entry["state"], entry["replaceable"], entry["mine"], entry["name"]) == ("copy", True, "인사", f"파츠 v2 · 큰 인사 ({name})")
    assert motion_v2.saved() == [mine]  # (nothing written by the check)

    got = studio_server.work_import_apply({"zip": zip_of(theirs), "skip": [key]})
    assert got["added"]["motion"] == 0 and motion_v2.saved() == [mine]
    got = studio_server.work_import_apply({"zip": zip_of(theirs)})
    (renamed,) = got["renamed"]
    assert renamed["from"] == name and {m["name"]: m["label"] for m in motion_v2.saved()} == {name: "인사", renamed["to"]: "큰 인사"}
    got = studio_server.work_import_apply({"zip": zip_of(theirs), "replace": [key]})
    assert motion_v2.mine(name) == theirs and got["renamed"] == [] and got["deleteJob"] is None and here["jobs"] == []
    assert [(t["id"], t["label"]) for t in motion_v2.trashed()] == [(got["replaced"][0]["trashId"], "인사")]
    (motion_v2.folder() / f"{name}.json").unlink()
    assert states(studio_server.work_import_check({"zip": zip_of(theirs)})) == {key: "new"}
    studio_server.work_import_apply({"zip": zip_of(theirs)})
    assert motion_v2.mine(name) == theirs  # (new here: its own name)

    (motion_v2.folder() / f"{name}.json").write_text("[1]")  # (mine does not read: the zip's comes in beside it)
    (entry,) = studio_server.work_import_check({"zip": zip_of(theirs)})["entries"]
    assert entry["state"] == "copy" and "replaceable" not in entry
    for bad in ([1], {**theirs, "name": "m2_00000000"}, {**theirs, "tracks": {"wing": [[0, 1]]}}, {**theirs, "face": ["x"]}):
        assert states(studio_server.work_import_check({"zip": zip_of(bad)})) == {key: "skip"}
    plan = studio_server.work_import_check({"zip": work_zip({"user_motions/v2/../m2_00000000.json": theirs, "user_motions/m2_00000000.json": theirs})})
    assert plan["entries"] == [] and len(plan["skipped"]) == 2


def test_mine_gone_between_the_check_and_the_replace_writes_nothing(here, monkeypatch):
    """Mine taken away (모션 탭's 삭제) after the plan said it can be replaced: refused before anything is written, the
    other pieces chosen (a motion type that differs) included, with a sentence of its own (no file's words)."""
    motion_types.save({"spitem001": "animal"})
    zip64 = work_zip({"user_motions/u_hungry.json": motion_record(), "settings/motion_types.json": {"spitem001": "tub"}})
    (user_motions.USER_MOTIONS_DIR / "u_hungry.json").write_text(
        json.dumps({**motion_record(), "label": "내 배고픔"}, ensure_ascii=False))
    plan_of = studio_server.work_import_plan

    def then_gone(work):
        plan = plan_of(work)
        (user_motions.USER_MOTIONS_DIR / "u_hungry.json").unlink(missing_ok=True)
        return plan
    monkeypatch.setattr(studio_server, "work_import_plan", then_gone)
    with pytest.raises(ValueError) as refused:
        studio_server.work_import_apply({"zip": zip64, "take": ["type/spitem001"], "replace": ["motion/u_hungry"]})
    assert str(refused.value) == "u_hungry: 내 모션 파일을 읽지 못해 대체하지 못했습니다. 다시 가져와 주세요"
    assert motion_types.load() == {"spitem001": "animal"}
    assert user_motions.trashed() == [] and here["jobs"] == []


def test_the_recent_exports_are_the_dated_folders_and_the_work_zips_newest_first(here):
    out = studio_server.OUTPUT_DIR
    (out / "2026-12-01_01").mkdir(parents=True)
    (out / "work-2026-12-02_01.zip").write_bytes(b"zip")
    (out / "2026-12-03_01").mkdir()
    (out / "face-proto").mkdir()  # (no export's name)
    (out / "notes.zip").write_bytes(b"x")
    import os
    for at, name in enumerate(("2026-12-01_01", "work-2026-12-02_01.zip", "2026-12-03_01")):
        os.utime(out / name, (1000 + at, 1000 + at))
    got = studio_server.recent_exports()["exports"]
    assert [(e["path"], e["kind"]) for e in got] == [("output/2026-12-03_01", "folder"),
                                                     ("output/work-2026-12-02_01.zip", "work"),
                                                     ("output/2026-12-01_01", "folder")]


def test_no_export_folder_is_no_recent_export(here):
    assert studio_server.recent_exports() == {"exports": []}


def test_the_work_menu_exports_lists_and_imports_in_the_page(tmp_path, monkeypatch):
    """The page (tests/viewer_work.js): 작업 ▾ with 작업 내보내기 · 작업 가져오기 · the newest exports; the export asks what
    goes in and writes what was ticked, listed after; a zip picked opens what it brings in, and the difference ticked comes
    in with the new pieces and the copies; a motion of a taken name replaces mine (asked first, mine to the trash), a new
    one unticked stays out. The tests' catalog is no loaded version: the item settings are left out, with the warning."""
    from test_viewer import run_server
    sets, out, motions = tmp_path / "sets", tmp_path / "output", tmp_path / "user_motions"
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", motions)
    theirs, nod = motion_record(), motion_record("u_nod", "끄덕")
    (motions / "u_hungry.json").write_text(json.dumps({**theirs, "label": "내 배고픔"}, ensure_ascii=False))
    (motions / "u_nod.json").unlink()  # (new to this studio)
    import motion_v2
    hello = {**motion_v2.clean_motion(motion_v2.fake_motion("", None))[0], "name": "m2_0000000a", "label": "인사", "request": "", "created": "2026-12-24"}
    sets.mkdir()
    (sets / "couple.json").write_text(json.dumps(SET, ensure_ascii=False))
    types = tmp_path / "motion_types.json"
    types.write_text(json.dumps({"spitem001": "animal"}))
    zip_path = tmp_path / "work-2026-12-07_01.zip"
    zip_path.write_bytes(base64.b64decode(work_zip({
        "catalog/accessory_parts.json": {"backitem004": WINGS}, "settings/motion_types.json": {"spitem001": "tub"},
        "sets/couple.json": {**SET, "name": "다른 커플"}, "sets/solo.json": {**SET, "id": "solo", "name": "혼자"},
        "user_motions/u_hungry.json": theirs, "user_motions/u_nod.json": nod,
        "user_motions/v2/m2_0000000a.json": hello})))
    for url in run_server(tmp_path / "rigged", {"AVATAR_SETS_DIR": str(sets), "AVATAR_OUTPUT_DIR": str(out),
                                                "AVATAR_MOTION_TYPES": str(types),
                                                "AVATAR_USER_MOTIONS_DIR": str(motions),
                                                "AVATAR_MOTION_DRAFTS_DIR": str(tmp_path / "drafts")}):
        done = subprocess.run(["node", str(ROOT / "tests" / "viewer_work.js"), url, str(zip_path)],
                              capture_output=True, text=True, cwd=ROOT)
        assert done.returncode == 0, done.stderr[-3000:]
        got = json.loads(done.stdout)
    assert got["errors"] == [], got["errors"]
    assert got["first"] == {"open": True, "items": ["작업 내보내기", "작업 가져오기…", "Lottie 다시 가져오기…"], "recent": ["아직 내보낸 것이 없습니다"]}
    assert got["exportDialog"] == {"motions": [["u_hungry", True, "내 배고픔 · u_hungry"]],
                                   "groups": [["types", True, "스페셜 아이템 모션 타입"], ["sets", True, "세트 1개"]],
                                   "ok": False}, got["exportDialog"]
    assert got["exportNoneOk"] is True and got["exportShut"] is True
    assert got["afterExport"]["open"] is False
    [zip_made] = out.glob("work-*.zip")
    import zipfile as zf
    assert zf.ZipFile(zip_made).namelist() == ["manifest.json", "user_motions/u_hungry.json"]
    assert len(got["second"]["recent"]) == 1 and got["second"]["recent"][0].startswith("작업 zip · work-"), got["second"]
    assert got["shut"]["open"] is False
    d = got["dialog"]
    assert d["meta"].startswith("work-2026-12-07_01.zip · 만든 때 2026-12-07 10:00"), d["meta"]
    assert "카탈로그 버전이 달라 아이템 모션 설정은 가져오지 않습니다" in d["warn"], d["warn"]
    assert d["groups"] == [
        {"group": "accessory", "title": "악세사리·바디템 모션 설정", "counts": "가져올 수 없음 1", "takes": []},
        {"group": "type", "title": "스페셜 아이템 모션 타입", "counts": "내 것과 다름 1", "takes": ["type/spitem001"]},
        {"group": "motion", "title": "내가 만든 모션", "counts": "새로 추가 2 · 이름이 겹쳐 사본으로 추가 1", "takes": []},
        {"group": "set", "title": "세트", "counts": "새로 추가 1 · 이름이 겹쳐 사본으로 추가 1", "takes": []}], d["groups"]
    assert d["motionTakes"] == [["motion/u_nod", True], ["motion/m2_0000000a", True]]
    assert d["motionPicks"] == [["motion/u_hungry", "copy", ["copy", "replace", "skip"]]]
    assert d["ok"] == ["가져오기", False]
    assert "내 모션 '내 배고픔'을(를) 가져온 것으로 바꿉니다" in got["asked"] and "휴지통" in got["asked"], got["asked"]
    assert "가져왔습니다: 모션 타입 1 · 모션 2 · 세트 2 (사본 1개 · 대체 1개, 내 것은 휴지통)" in got["toasts"], got["toasts"]
    assert sorted(p.name for p in motions.glob("*.json")) == ["u_hungry.json"]
    assert json.loads((motions / "u_hungry.json").read_text())["label"] == "배고픔"
    assert (motions / "v2" / "m2_0000000a.json").is_file() and got["v2"] == [[], ["인사"]], got["v2"]  # (shown with no reload)
    assert [t["name"] for t in user_motions.trashed()] == ["u_hungry"]
    assert sorted(got["sets"]) == [["couple", "커플"], ["couple-2", "다른 커플"], ["solo", "혼자"]]
    assert got["types"] == {"spitem001": "tub"}


def test_only_this_servers_page_may_import_and_the_app_does_not_leave_it_out(server):  # noqa: F811
    """Taking a work in writes the designer's settings: JSON from this server's own page only (as 모션 만들기's POSTs),
    and the app keeps it (not in APP_LEFT_OUT)."""
    port = server.base.rsplit(":", 1)[1]
    for path in ("/api/import/work/check", "/api/import/work"):
        assert path in studio_server.MOTION_POSTS and not path.startswith(studio_server.APP_LEFT_OUT)
        status, _ = _raw(server, "POST", path, b'{"zip": "x"}',
                         {"Content-Type": "application/json", "Origin": "http://evil.example"})
        assert status == 403
        status, _ = _raw(server, "POST", path, b'{"zip": "x"}', {"Content-Type": "text/plain"})
        assert status == 415
        status, answer = _raw(server, "POST", path, b'{"zip": "x"}',
                              {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"})
        assert status == 400 and "작업 zip이 아닙니다" in answer["error"], answer
    status, answer = _raw(server, "GET", "/api/export/recent")
    assert status == 200 and isinstance(answer["exports"], list)
