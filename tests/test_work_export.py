"""작업 내보내기: the designer's work (the item settings of the catalog version in use, the motion-type settings the studio
saved, the motions made in 모션 만들기, the sets) bundled into one output/work-<날짜_NN>.zip for the developers, and shown in
the Finder. Every file the export reads is in a folder of the test's own."""
import datetime
import json
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import catalog_store  # noqa: E402
import local_settings  # noqa: E402
import motion_types  # noqa: E402
import studio_server  # noqa: E402
import user_motions  # noqa: E402
from test_motion_create_server import _raw, server  # noqa: E402,F401  (the studio in this process, on a free port)

DAY = datetime.date(2026, 11, 24)
APP = "20261124-abc1234"
KEY = "sk-ant-api03-FAKE-work-export-key-0123456789"
SETTINGS = {"accessory_parts.json": '{\n "item001": {"wave": 1}\n}\n', "hair_motion.json": '{\n "hair002": {"tip": 2}\n}\n',
            "reviewed.json": '{"items": ["accessory/item001"]}'}
MOTION_TYPES = '{\n "spitem001": "tub"\n}\n'
MOTIONS = {"u_hungry.json": '{"name": "u_hungry"}', "u_nod.json": '{"name": "u_nod"}'}
SETS = {"couple.json": '{"id": "couple"}', "solo.json": '{"id": "solo"}'}
EVERYTHING = ["manifest.json", "catalog/accessory_parts.json", "catalog/hair_motion.json", "catalog/reviewed.json",
              "settings/motion_types.json", "user_motions/u_hungry.json", "user_motions/u_nod.json", "sets/couple.json",
              "sets/solo.json"]


@pytest.fixture
def work(tmp_path, monkeypatch):
    """A designer's work in folders of the test's own: a loaded catalog version (catalogs/v1, with the item settings), the
    motion-type setting saved, two motions (and one in the trash), two sets, the export folder (not made yet) and an app
    version in the environment. Returns the folders."""
    version = tmp_path / "catalogs" / "v1"
    version.mkdir(parents=True)
    (version / "meta.json").write_text(json.dumps({"version": "0.52.5", "name": "v1", "loadedAt": 1}))
    for name, text in SETTINGS.items():
        (version / name).write_text(text)
    types = tmp_path / "motion_types.json"
    types.write_text(MOTION_TYPES)
    motions, sets = tmp_path / "user_motions", tmp_path / "sets"
    (motions / ".trash").mkdir(parents=True)
    sets.mkdir()
    for name, text in MOTIONS.items():
        (motions / name).write_text(text)
    (motions / ".trash" / "u_gone-20261120T101010101010.json").write_text('{"name": "u_gone", "trashed": 1}')
    for name, text in SETS.items():
        (sets / name).write_text(text)
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(version))
    monkeypatch.setenv("APP_VERSION", APP)
    monkeypatch.setattr(motion_types, "MOTION_TYPES", types)
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", motions)
    monkeypatch.setattr(studio_server, "SETS_DIR", sets)
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(local_settings, "ENV_FILE", tmp_path / ".env.local")
    return {"version": version, "types": types, "motions": motions, "sets": sets, "out": tmp_path / "output"}


def opened(work, made):
    """The zip an export made, opened (made: the export's answer)."""
    assert made["path"].startswith(f"{work['out'].name}/")
    return zipfile.ZipFile(work["out"] / made["path"].split("/", 1)[1])


def test_the_work_export_holds_the_settings_motions_and_sets(work):
    made = studio_server.export_work(DAY)
    assert made["path"] == "output/work-2026-11-24_01.zip"
    assert made["files"] == EVERYTHING
    with opened(work, made) as z:
        assert z.namelist() == EVERYTHING and z.testzip() is None
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["app"] == APP and manifest["files"] == EVERYTHING
        assert manifest["catalog"] == {"name": "v1", "version": "0.52.5"}
        assert datetime.datetime.fromisoformat(manifest["made"]).tzinfo is not None
        assert set(manifest) == {"app", "made", "catalog", "files"}
        for name, text in SETTINGS.items():
            assert z.read(f"catalog/{name}").decode() == text
        assert z.read("settings/motion_types.json").decode() == MOTION_TYPES
        for name, text in MOTIONS.items():
            assert z.read(f"user_motions/{name}").decode() == text
        for name, text in SETS.items():
            assert z.read(f"sets/{name}").decode() == text
    assert sorted(p.name for p in work["out"].iterdir()) == ["work-2026-11-24_01.zip"]  # (nothing else is written)


def test_the_work_export_never_holds_the_key(work, monkeypatch):
    """The key is in .env.local and in the environment the server runs in: the export reads settings and motions only, so
    it is in no file of the zip, nor in a name."""
    (work["out"].parent / ".env.local").write_text(f"ANTHROPIC_API_KEY={KEY}\nMOTION_AI=api\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    made = studio_server.export_work(DAY)
    with opened(work, made) as z:
        assert z.namelist() == EVERYTHING
        for info in z.infolist():
            assert KEY not in info.filename and "env" not in info.filename.lower()
            assert KEY.encode() not in z.read(info) and b"ANTHROPIC" not in z.read(info), info.filename
    assert KEY.encode() not in (work["out"] / "work-2026-11-24_01.zip").read_bytes()
    assert KEY not in json.dumps(made)


def test_trashed_motions_stay_out(work):
    with opened(work, studio_server.export_work(DAY)) as z:
        names = z.namelist()
    assert [n for n in names if n.startswith("user_motions/")] == ["user_motions/u_hungry.json", "user_motions/u_nod.json"]
    assert not [n for n in names if "trash" in n or "u_gone" in n]
    # (a motion the designer deleted since is out, one made since is in)
    (work["motions"] / "u_hungry.json").unlink()
    (work["motions"] / "u_new.json").write_text('{"name": "u_new"}')
    with opened(work, studio_server.export_work(DAY)) as z:
        assert [n for n in z.namelist() if n.startswith("user_motions/")] == ["user_motions/u_new.json",
                                                                              "user_motions/u_nod.json"]


def test_two_exports_a_day_take_two_numbers(work):
    first, second = studio_server.export_work(DAY), studio_server.export_work(DAY)
    assert first["path"] == "output/work-2026-11-24_01.zip" and second["path"] == "output/work-2026-11-24_02.zip"
    assert studio_server.export_work(DAY + datetime.timedelta(days=1))["path"] == "output/work-2026-11-25_01.zip"
    # (the day's exports of the 모션 tab are folders with numbers of their own: a work zip does not take theirs)
    (work["out"] / "2026-11-26_01").mkdir()
    assert studio_server.export_work(DAY + datetime.timedelta(days=2))["path"] == "output/work-2026-11-26_01.zip"
    # (an export at the same moment: every one takes a number of its own, none is written over)
    paths, errors = [], []

    def run():
        try:
            paths.append(studio_server.export_work(DAY)["path"])
        except Exception as e:  # noqa: BLE001 - shown by the assertion below
            errors.append(e)
    threads = [threading.Thread(target=run) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and sorted(paths) == [f"output/work-2026-11-24_{n:02d}.zip" for n in range(3, 11)]
    for path in paths:
        with zipfile.ZipFile(work["out"] / path.split("/")[1]) as z:
            assert z.namelist() == EVERYTHING and z.testzip() is None


def test_without_a_catalog_the_export_still_holds_motions_and_sets(work, monkeypatch):
    # (no version in use: this process pinned none)
    monkeypatch.delenv("AVATAR_CATALOG_DIR")
    monkeypatch.setenv(catalog_store.PINNED, "1")
    assert catalog_store.active() is None
    made = studio_server.export_work(DAY)
    expected = [n for n in EVERYTHING if not n.startswith("catalog/")]
    assert made["files"] == expected
    with opened(work, made) as z:
        assert z.namelist() == expected
        assert json.loads(z.read("manifest.json"))["catalog"] is None
    # (a folder that is no version, as the tests' own catalog: none either, and no settings taken from the repository)
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(ROOT / "tests" / "fixtures" / "catalog"))
    monkeypatch.delenv(catalog_store.PINNED)
    made = studio_server.export_work(DAY)
    assert made["files"] == expected
    with opened(work, made) as z:
        assert json.loads(z.read("manifest.json"))["catalog"] is None


def test_what_was_never_saved_is_not_in_the_zip(work):
    """reviewed.json is there only once an item was saved in the version, the motion-type setting only once it was saved
    (the data folder's copy), a motion or a set only when one was made."""
    (work["version"] / "reviewed.json").unlink()
    (work["version"] / "hair_motion.json").unlink()
    work["types"].unlink()
    shutil.rmtree(work["motions"])  # (the folders of an app that has made none yet are not there at all)
    shutil.rmtree(work["sets"])
    made = studio_server.export_work(DAY)
    assert made["files"] == ["manifest.json", "catalog/accessory_parts.json"]
    with opened(work, made) as z:
        assert json.loads(z.read("manifest.json"))["files"] == made["files"]


def test_the_manifest_names_the_app_or_the_repository_commit(work, monkeypatch):
    def app():
        with opened(work, studio_server.export_work(DAY)) as z:
            return json.loads(z.read("manifest.json"))["app"]
    assert app() == APP
    monkeypatch.delenv("APP_VERSION")
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    assert head and app() == head
    # (the app has no .git; and with no git program the manifest says none, the export goes on)
    monkeypatch.setattr(studio_server, "ROOT", work["out"].parent)
    assert app() == ""
    (work["out"].parent / ".git").mkdir()

    def no_git(*args, **kwargs):
        raise FileNotFoundError("git")
    monkeypatch.setattr(studio_server.subprocess, "run", no_git)
    assert app() == ""


def test_a_file_that_cannot_be_read_is_said_and_leaves_no_half_zip(work, monkeypatch):
    broken = work["sets"] / "broken.json"
    broken.mkdir()  # (a folder where a set's file is expected: it is skipped, not a set)
    assert "sets/broken.json" not in studio_server.export_work(DAY)["files"]
    real = Path.read_bytes

    def refuse(path):
        if path.name == "solo.json":
            raise PermissionError(13, "denied", str(path))
        return real(path)
    monkeypatch.setattr(Path, "read_bytes", refuse)
    with pytest.raises(ValueError, match="solo.json"):
        studio_server.export_work(DAY)
    assert sorted(p.name for p in work["out"].iterdir()) == ["work-2026-11-24_01.zip"]  # (only the first, whole one)


def test_reveal_takes_a_work_zip(server, work, monkeypatch):
    """The 「작업 내보내기」 shows the zip it made in the Finder (open -R): a work zip of the export folder is taken, any
    other name or place is not, and nothing outside the export folder."""
    shown = []
    monkeypatch.setattr(studio_server, "open_in_finder", shown.append)
    monkeypatch.setattr(studio_server, "CAN_REVEAL", True)
    made = server.post("/api/export/work", {})
    assert made["path"] == f"output/work-{datetime.date.today().isoformat()}_01.zip"
    assert server.post("/api/export/reveal", {"path": made["path"]}) == {"revealed": made["path"]}
    assert shown == [work["out"] / made["path"].split("/")[1]]
    day = datetime.date.today().isoformat()
    (work["out"] / f"work-{day}_09.zip.bak").write_text("x")
    (work["out"] / f"work-{day}_08.zip").mkdir()  # (a folder with a zip's name)
    (work["out"] / "sub").mkdir()
    (work["out"] / "sub" / f"work-{day}_01.zip").write_text("x")
    (work["out"].parent / f"work-{day}_01.zip").write_text("x")
    for path in (f"output/work-{day}_09.zip.bak", f"output/work-{day}.zip", f"output/work-{day}_1.zip", f"output/sub/work-{day}_01.zip",
                 f"other/work-{day}_01.zip", f"output/../work-{day}_01.zip", f"/output/work-{day}_01.zip",
                 f"output/work-{day}_01.zip/", f"output/{day}_01/work-{day}_01.zip", "output/work-x.zip"):
        refused = server.post("/api/export/reveal", {"path": path}, expect=400)
        assert refused["error"] == studio_server.REVEAL_REFUSED, (path, refused)
    for path in (f"output/work-{day}_02.zip", f"output/work-{day}_08.zip"):  # (named like one, but gone or no file)
        assert "없습니다" in server.post("/api/export/reveal", {"path": path}, expect=400)["error"], path
    assert len(shown) == 1


def test_other_sites_cannot_export_work(server, work):
    """The export writes a file and opens the Finder: a page of another site (an Origin that is not this server's own) is
    refused, and so is a body that is not said to be JSON (a cross-site POST of text needs no preflight)."""
    port = server.base.rsplit(":", 1)[1]
    data = json.dumps({}).encode()
    for origin in ("http://evil.example", "null", f"http://evil.example:{port}", f"https://127.0.0.1:{port}"):
        status, out = _raw(server, "POST", "/api/export/work", data, {"Content-Type": "application/json", "Origin": origin})
        assert status == 403 and "다른 사이트" in out["error"], (origin, status, out)
    for kind in ("text/plain", "application/x-www-form-urlencoded", None):
        status, out = _raw(server, "POST", "/api/export/work", data, {"Content-Type": kind} if kind else {})
        assert status == 415 and "JSON" in out["error"], (kind, status, out)
    assert not work["out"].exists()  # (no file written by any of them)
    # (the studio page's own request goes on)
    status, out = _raw(server, "POST", "/api/export/work", data,
                       {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"})
    assert status == 200 and out["files"] == EVERYTHING, (status, out)
    assert [p.name for p in work["out"].iterdir()] == [Path(out["path"]).name]


def test_a_work_zip_the_mac_does_not_let_the_studio_write_says_where_to_allow_it(server, work, monkeypatch):
    """The app writes the work zip in ~/Documents, which macOS asks the user to allow: a folder the studio may not make or
    write in answers 400 with what to turn on, naming the folder only (never a key: the API key is set)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    said = studio_server.export_denied()
    assert str(work["out"]) in said and "문서 폴더" in said
    real_mkdir = Path.mkdir

    def denied(self, *args, **kwargs):
        if self == work["out"]:
            raise PermissionError(1, "Operation not permitted", str(self))
        return real_mkdir(self, *args, **kwargs)
    monkeypatch.setattr(Path, "mkdir", denied)  # (the export folder not made)
    refused = server.post("/api/export/work", {}, expect=400)
    assert refused == {"error": said} and KEY not in json.dumps(refused)
    monkeypatch.setattr(Path, "mkdir", real_mkdir)
    work["out"].mkdir()
    work["out"].chmod(0o500)  # (there, but not to be written in)
    try:
        assert server.post("/api/export/work", {}, expect=400) == {"error": said}
    finally:
        work["out"].chmod(0o700)
    assert list(work["out"].iterdir()) == []

    def denied_zip(*args, **kwargs):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(studio_server.zipfile.ZipFile, "writestr", denied_zip)  # (made, then refused while written)
    with pytest.raises(ValueError) as refused:
        studio_server.export_work(DAY)
    assert str(refused.value) == said and list(work["out"].iterdir()) == []  # (no half zip)


def test_a_link_among_the_motions_or_the_sets_is_not_followed_into_the_zip(work, tmp_path):
    """A *.json in user_motions/ or sets/ that is a symbolic link (to .env.local, to any file elsewhere) is left out: the
    zip holds the designer's own files of those folders only."""
    secret = tmp_path / ".env.local"
    secret.write_text(f"ANTHROPIC_API_KEY={KEY}\n")
    (work["motions"] / "u_link.json").symlink_to(secret)
    (work["sets"] / "linked.json").symlink_to(work["sets"] / "solo.json")
    made = studio_server.export_work(DAY)
    assert made["files"] == EVERYTHING
    with opened(work, made) as z:
        assert all(KEY.encode() not in z.read(name) for name in z.namelist())


# ---------------------------------------------------------------- what goes in, picked (작업 내보내기's dialog)
def test_the_export_holds_only_what_was_picked(work):
    made = studio_server.export_work(DAY, pick={"motions": ["u_nod"], "groups": ["sets"]})
    names = opened(work, made).namelist()
    assert names == ["manifest.json", "user_motions/u_nod.json", "sets/couple.json", "sets/solo.json"]
    assert made["files"] == names
    assert json.loads(opened(work, made).read("manifest.json"))["files"] == names


def test_a_v2_motion_goes_in_beside_the_others_and_its_trash_stays_out(work):
    (work["motions"] / "v2" / ".trash").mkdir(parents=True)
    for file in ("m2_0000000a.json", "m2_0000000b.json", "notes.json", ".trash/m2_0000000c-20261224T101010101010.json"):
        (work["motions"] / "v2" / file).write_text('{"label": "인사"}')
    (work["motions"] / "v2" / "m2_0000000d.json").symlink_to(work["types"])
    assert [f for f in studio_server.export_work(DAY)["files"] if "/v2/" in f] == [
        "user_motions/v2/m2_0000000a.json", "user_motions/v2/m2_0000000b.json"]
    assert studio_server.work_export_list()["motions"][-1] == {"name": "m2_0000000b", "label": "인사"}
    assert studio_server.export_work(DAY, pick={"motions": ["u_nod", "m2_0000000b"], "groups": []})["files"] == [
        "manifest.json", "user_motions/u_nod.json", "user_motions/v2/m2_0000000b.json"]
    with pytest.raises(ValueError, match="m2_0000000c: 내보낼 수 있는 모션이 아닙니다"):
        studio_server.export_work(DAY, pick={"motions": ["m2_0000000c"], "groups": []})


def test_the_groups_picked_go_in_whole(work):
    made = studio_server.export_work(DAY, pick={"motions": [], "groups": ["catalog", "types"]})
    assert made["files"] == ["manifest.json", "catalog/accessory_parts.json", "catalog/hair_motion.json",
                             "catalog/reviewed.json", "settings/motion_types.json"]


def test_no_pick_is_everything(work):
    assert studio_server.export_work(DAY, pick=None)["files"] == EVERYTHING
    assert studio_server.work_pick({}) is None


@pytest.mark.parametrize("body, said", [
    ({"motions": [], "groups": []}, "내보낼 것을 하나 이상 고르세요"),
    ({"motions": "u_nod"}, "motions: 모션 이름의 목록이어야 합니다"),
    ({"motions": [3]}, "motions: 모션 이름의 목록이어야 합니다"),
    ({"groups": ["keys"]}, "groups: catalog, types, outfits, sets 중에서 고른 목록이어야 합니다"),
    ({"groups": "sets"}, "groups: catalog, types, outfits, sets 중에서 고른 목록이어야 합니다"),
    ({"motions": ["../x"]}, "내보낼 수 있는 모션이 아닙니다"),
    ({"motions": ["u_gone"]}, "u_gone: 내보낼 수 있는 모션이 아닙니다"),   # (in the trash)
    ({"motions": ["u_none"]}, "u_none: 내보낼 수 있는 모션이 아닙니다")])
def test_a_wrong_pick_is_refused_and_makes_no_zip(work, body, said):
    with pytest.raises(ValueError) as refused:
        studio_server.export_work(DAY, pick=studio_server.work_pick(body))
    assert str(refused.value) == said
    assert not work["out"].exists() or not list(work["out"].glob("*.zip"))


def test_the_export_list_names_the_motions_and_the_groups(work):
    (work["motions"] / "u_nod.json").write_text('{"name": "u_nod", "label": "끄덕"}')
    assert studio_server.work_export_list() == {
        "motions": [{"name": "u_hungry", "label": ""}, {"name": "u_nod", "label": "끄덕"}],
        "groups": {"catalog": True, "types": True, "outfits": False, "sets": 2}}


def test_the_page_picks_through_the_server(server, work):
    assert server.get("/api/export/work")["groups"]["sets"] == 2
    made = server.post("/api/export/work", {"motions": ["u_nod"], "groups": []})
    assert made["files"] == ["manifest.json", "user_motions/u_nod.json"]
    assert "하나 이상" in server.post("/api/export/work", {"motions": [], "groups": []}, expect=400)["error"]
