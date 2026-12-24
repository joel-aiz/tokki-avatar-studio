"""Which catalog version folder is in use and where its files are, and how a master catalog is loaded into one
(pipeline/catalog_store.py)."""
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pytest

import catalog_art
import catalog_store

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "catalog"


@pytest.fixture
def catalogs(tmp_path, monkeypatch):
    """An empty catalogs folder of the test's own, with no AVATAR_CATALOG_DIR over it."""
    monkeypatch.delenv("AVATAR_CATALOG_DIR", raising=False)
    monkeypatch.setenv("AVATAR_CATALOGS_DIR", str(tmp_path))
    return tmp_path


def _version(root, name, **meta):
    folder = root / name
    folder.mkdir()
    (folder / "meta.json").write_text(json.dumps(meta))
    return folder


def test_the_env_folder_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("AVATAR_CATALOGS_DIR", str(tmp_path / "catalogs"))
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(tmp_path / "a"))
    assert catalog_store.active() == tmp_path / "a"
    assert catalog_store.active_name() == "a"


def test_current_points_at_a_version(catalogs):
    _version(catalogs, "0.53.0")
    (catalogs / "current").write_text("0.53.0\n")
    assert catalog_store.active() == catalogs / "0.53.0"
    assert catalog_store.active_name() == "0.53.0"
    assert catalog_store.settings_path("hair_motion.json") == catalogs / "0.53.0" / "hair_motion.json"
    assert catalog_store.work_path("rigged", Path("x")) == catalogs / "0.53.0" / "rigged"
    assert catalog_store.catalog_json() == catalogs / "0.53.0" / "catalog.json"
    assert catalog_store.viewer_data() == catalogs / "0.53.0" / "viewer-data.js"
    assert catalog_store.assets() == catalogs / "0.53.0" / "assets"


def test_no_catalog(catalogs):
    assert catalog_store.active() is None
    assert catalog_store.active_name() is None
    with pytest.raises(catalog_store.NoCatalog, match="카탈로그를 먼저 불러오세요"):
        catalog_store.catalog_json()
    for call in (catalog_store.require, catalog_store.viewer_data, catalog_store.assets):
        with pytest.raises(catalog_store.NoCatalog):
            call()


def test_a_current_naming_a_missing_folder_is_no_catalog(catalogs):
    (catalogs / "current").write_text("0.53.0\n")
    assert catalog_store.active() is None


def test_a_current_naming_a_path_is_no_catalog(catalogs):
    (catalogs / "inner").mkdir()
    (catalogs / "current").write_text("inner/..\n")
    assert catalog_store.active() is None
    (catalogs / "current").write_text("..\n")
    assert catalog_store.active() is None
    (catalogs / "current").write_text("\n")
    assert catalog_store.active() is None


def test_a_current_that_is_not_text_is_no_catalog(catalogs):
    _version(catalogs, "a")
    (catalogs / "current").write_bytes(b"\xff\xfea\n")  # (not UTF-8: a file written by hand or broken)
    assert catalog_store.active() is None
    assert catalog_store.active_name() is None


def test_a_current_in_another_case_names_the_real_folder(catalogs):
    _version(catalogs, "v1", loadedAt=1)
    _version(catalogs, "b", loadedAt=2)
    (catalogs / "current").write_text("V1\n")  # (written by hand)
    if not (catalogs / "V1").is_dir():
        pytest.skip("a file system that tells V1 from v1: current names no folder")
    assert catalog_store.active_name() == "v1"
    with pytest.raises(ValueError, match="지금 쓰는 카탈로그는 지울 수 없습니다"):
        catalog_store.delete_version("v1")
    assert (catalogs / "v1" / "meta.json").is_file()


def _unset_after(monkeypatch, *names):
    """Each variable put back as it was after the test, whatever the code under test sets (monkeypatch.delenv of one
    that is not there records nothing to undo)."""
    for name in names:
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)


def test_a_pinned_process_keeps_its_version(catalogs, monkeypatch):
    """pin(): the version in use fixed for this process (and the ones it starts) through AVATAR_CATALOG_DIR, marked as
    its own pin; a switch from the terminal (current written) is not seen till unpin, the version pinned is the one
    in use and cannot be deleted."""
    _unset_after(monkeypatch, catalog_store.PINNED)
    _version(catalogs, "a", loadedAt=1)
    _version(catalogs, "b", loadedAt=2)
    catalog_store.set_current("a")
    assert catalog_store.pin() is True
    assert catalog_store.os.environ["AVATAR_CATALOG_DIR"] == str(catalogs / "a")
    assert catalog_store.os.environ[catalog_store.PINNED] == "1"
    catalog_store.set_current("b")  # (catalog_store.py use b, from a terminal)
    assert catalog_store.active() == catalogs / "a" and catalog_store.active_name() == "a"
    with pytest.raises(ValueError, match="지금 쓰는 카탈로그는 지울 수 없습니다"):
        catalog_store.delete_version("a")
    with pytest.raises(ValueError, match="다음에 켤 때 쓸 카탈로그"):  # (current names it: the next start's)
        catalog_store.delete_version("b")
    assert catalog_store.pin() is False  # (pinned already: the process run again does not pin over)
    catalog_store.unpin()
    assert "AVATAR_CATALOG_DIR" not in catalog_store.os.environ
    assert catalog_store.PINNED not in catalog_store.os.environ
    assert catalog_store.active_name() == "b"


def test_a_process_pinned_with_no_catalog_stays_without_one(catalogs, monkeypatch):
    _unset_after(monkeypatch, catalog_store.PINNED)
    assert catalog_store.pin() is True
    assert "AVATAR_CATALOG_DIR" not in catalog_store.os.environ
    _version(catalogs, "a", loadedAt=1)
    catalog_store.set_current("a")  # (fetch_catalog.sh, from a terminal)
    assert catalog_store.active() is None
    assert catalog_store.pin() is False
    catalog_store.unpin()
    assert catalog_store.active_name() == "a"


def test_a_catalog_folder_given_is_never_pinned_over_nor_unpinned(catalogs, monkeypatch, tmp_path):
    _unset_after(monkeypatch, catalog_store.PINNED)
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(tmp_path / "given"))
    assert catalog_store.pin() is False
    assert catalog_store.PINNED not in catalog_store.os.environ
    catalog_store.unpin()
    assert catalog_store.os.environ["AVATAR_CATALOG_DIR"] == str(tmp_path / "given")


def test_the_folder_is_read_on_every_call(catalogs):
    _version(catalogs, "a")
    _version(catalogs, "b")
    catalog_store.set_current("a")
    assert catalog_store.active_name() == "a"
    catalog_store.set_current("b")
    assert catalog_store.active_name() == "b"
    assert catalog_store.CATALOGS == catalogs


def test_a_plain_folder_keeps_the_seed_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(tmp_path / "plain"))
    (tmp_path / "plain").mkdir()
    assert not catalog_store.is_version(tmp_path / "plain")
    assert catalog_store.settings_path("accessory_parts.json") == catalog_store.SEED / "accessory_parts.json"
    legacy = Path("somewhere")
    assert catalog_store.work_path("rigged", legacy) == legacy


def test_no_catalog_keeps_the_seed_settings(catalogs):
    assert catalog_store.settings_path("hair_motion.json") == catalog_store.SEED / "hair_motion.json"
    assert catalog_store.work_path("check_runs", Path("x")) == Path("x")


def test_only_known_names_have_a_path(catalogs):
    with pytest.raises(ValueError):
        catalog_store.settings_path("../catalog.json")
    with pytest.raises(ValueError):
        catalog_store.work_path("../rigged", Path("x"))


def test_folder_names():
    assert catalog_store.folder_name("0.53.0", set()) == "0.53.0"
    assert catalog_store.folder_name("0.53.0", {"0.53.0"}) == "0.53.0-2"
    assert catalog_store.folder_name("0.53.0", {"0.53.0", "0.53.0-2"}) == "0.53.0-3"
    assert catalog_store.folder_name("a/../b c", set()) == "a_.._b_c"
    assert catalog_store.folder_name("", set()) == "catalog"
    assert len(catalog_store.folder_name("x" * 50, set())) == 32


def test_a_folder_name_is_never_a_dot_or_hidden():
    assert catalog_store.folder_name("..", set()) == "catalog"
    assert catalog_store.folder_name(".", set()) == "catalog"
    assert catalog_store.folder_name(".incoming-x", set()) == "incoming-x"


def test_a_folder_name_is_never_the_pointer_files_name():
    assert catalog_store.folder_name("current", set()) == "current-2"
    assert catalog_store.folder_name("Current", set()) == "Current-2"
    assert catalog_store.folder_name("current", {"current-2"}) == "current-3"


def test_a_folder_name_taken_in_another_case_is_taken():  # (a Mac's folders do not tell V1 from v1)
    assert catalog_store.folder_name("V1", {"v1"}) == "V1-2"
    assert catalog_store.folder_name("v1", {"V1", "v1-2"}) == "v1-3"


def test_versions_newest_first(catalogs):
    _version(catalogs, "a", version="1", loadedAt=1)
    _version(catalogs, "b", version="2", loadedAt=2)
    _version(catalogs, ".incoming-x", loadedAt=3)
    (catalogs / "current").write_text("a\n")
    found = catalog_store.versions()
    assert [v["name"] for v in found] == ["b", "a"]
    assert found[0]["version"] == "2"


def test_versions_skips_folders_that_are_not_versions(catalogs):
    (catalogs / "plain").mkdir()
    (catalogs / "broken").mkdir()
    (catalogs / "broken" / "meta.json").write_text("{not json")
    _version(catalogs, "ok", loadedAt=1)
    assert [v["name"] for v in catalog_store.versions()] == ["ok"]


def test_versions_of_a_missing_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("AVATAR_CATALOG_DIR", raising=False)
    monkeypatch.setenv("AVATAR_CATALOGS_DIR", str(tmp_path / "none"))
    assert catalog_store.versions() == []


def test_set_current_writes_one_line_and_leaves_no_temp_file(catalogs):
    catalog_store.set_current("0.53.0")
    assert (catalogs / "current").read_text() == "0.53.0\n"
    assert [p.name for p in catalogs.iterdir()] == ["current"]


def test_set_current_makes_the_catalogs_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("AVATAR_CATALOG_DIR", raising=False)
    monkeypatch.setenv("AVATAR_CATALOGS_DIR", str(tmp_path / "new"))
    catalog_store.set_current("a")
    assert (tmp_path / "new" / "current").read_text() == "a\n"


def test_reviewed_items_are_kept_in_the_version_folder(catalogs):
    """The redrawn items whose settings the designer saved in the version in use: its own file, the other versions'
    folders untouched, written beside and renamed over."""
    a, b = _version(catalogs, "a"), _version(catalogs, "b")
    (catalogs / "current").write_text("a\n")
    assert catalog_store.reviewed() == set()
    catalog_store.mark_reviewed("bditem/backitem004")
    catalog_store.mark_reviewed("hair/hair032")
    catalog_store.mark_reviewed("bditem/backitem004")  # (again: once)
    assert catalog_store.reviewed() == {"bditem/backitem004", "hair/hair032"}
    assert json.loads((a / "reviewed.json").read_text()) == {"items": ["bditem/backitem004", "hair/hair032"]}
    assert not (b / "reviewed.json").exists() and sorted(p.name for p in a.iterdir()) == ["meta.json", "reviewed.json"]
    (catalogs / "current").write_text("b\n")  # (another version in use: its own list)
    assert catalog_store.reviewed() == set()
    (a / "reviewed.json").write_text("not json")  # (a file broken by hand: nothing reviewed, never an error)
    (catalogs / "current").write_text("a\n")
    assert catalog_store.reviewed() == set()
    catalog_store.mark_reviewed("hair/hair017")
    assert catalog_store.reviewed() == {"hair/hair017"}


def test_reviewed_is_empty_without_a_version_folder(tmp_path_factory, monkeypatch, catalogs):
    plain = tmp_path_factory.mktemp("plain")  # (the tests' catalog: no meta.json, its settings are git's)
    monkeypatch.setenv("AVATAR_CATALOG_DIR", str(plain))
    catalog_store.mark_reviewed("bditem/backitem004")
    assert catalog_store.reviewed() == set() and list(plain.iterdir()) == []
    monkeypatch.delenv("AVATAR_CATALOG_DIR")  # (no catalog at all)
    catalog_store.mark_reviewed("bditem/backitem004")
    assert catalog_store.reviewed() == set() and list(catalogs.iterdir()) == []


# ---- loading a master catalog ----

def master_of_fixture():
    """The fixture catalog as a master: every asset's local path (assets/<folder>/<file>) becomes an https address."""
    def to_url(node):
        if isinstance(node, dict):
            return {k: to_url(v) for k, v in node.items()}
        if isinstance(node, list):
            return [to_url(v) for v in node]
        if isinstance(node, str) and node.startswith("assets/"):
            _, folder, name = node.split("/")
            return f"https://test.s3.amazonaws.com/{folder}/{name}"
        return node
    return to_url(json.loads((FIXTURE / "catalog.json").read_text()))


def fake_fetch(url, dest, base_url=None):
    """The download of the tests: the file of the same name in the fixture, no network."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIXTURE / catalog_store.fetch_catalog.local_path(url), dest)
    return url, "ok"


def asset_urls(master):
    urls = set()
    catalog_store.fetch_catalog.collect_urls(master, urls)
    return sorted(urls)


def digest(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def left_in(catalogs):
    return sorted(p.name for p in catalogs.iterdir())


@pytest.fixture
def loading(catalogs, monkeypatch):
    """A catalogs folder to load into, and no asset address of this Mac's .env.local or environment."""
    monkeypatch.setattr(catalog_store.fetch_catalog, "load_env", lambda *args, **kwargs: None)
    monkeypatch.delenv("AVATAR_ASSET_BASE_URL", raising=False)
    return catalogs


def test_a_master_loads_into_a_new_folder(loading):
    master = master_of_fixture()
    assert catalog_store.load_master(master, fetch_fn=fake_fetch) == "0.52.5"
    folder = loading / "0.52.5"
    for name in ("catalog.json", "viewer-data.js", "master.json", "meta.json", "accessory_parts.json", "hair_motion.json"):
        assert (folder / name).is_file(), name
    assert json.loads((folder / "master.json").read_text()) == master
    catalog = json.loads((folder / "catalog.json").read_text())
    assert catalog["base"]["layers"][0]["assets"]["svg"] == "assets/base/body.7c1edc1c.svg"
    assert (folder / "assets" / "base" / "body.7c1edc1c.svg").is_file()
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["sourceSha"] == catalog_store.source_sha(master)
    assert (meta["version"], meta["name"], meta["from"]) == ("0.52.5", "0.52.5", None)
    assert meta["slots"] == len(master["slots"])
    assert meta["items"] == sum(len(slot["items"]) for slot in master["slots"].values())
    assert isinstance(meta["loadedAt"], float)
    assert left_in(loading) == ["0.52.5"]  # no current, no .incoming-*
    assert [v["name"] for v in catalog_store.versions()] == ["0.52.5"]


def test_a_master_is_made_aside_until_it_is_done(loading):
    seen = []

    def watching(url, dest, base_url=None):
        seen.append((left_in(loading), catalog_store.versions()))
        return fake_fetch(url, dest, base_url)

    catalog_store.load_master(master_of_fixture(), fetch_fn=watching)
    assert seen
    for names, found in seen:  # while it downloads: one .incoming-* folder, and no version in the list
        assert len(names) == 1 and names[0].startswith(".incoming-")
        assert found == []


def test_the_default_download_is_looked_up_when_a_master_loads(loading, monkeypatch):
    calls = []

    def recording(url, dest, base_url=None):
        calls.append(url)
        return fake_fetch(url, dest, base_url)

    monkeypatch.setattr(catalog_store, "default_fetch", recording)
    master = master_of_fixture()
    catalog_store.load_master(master)
    assert sorted(calls) == asset_urls(master)


def test_the_default_download_copies_from_a_folder_given_for_the_tests(tmp_path, monkeypatch):
    """AVATAR_CATALOG_FETCH_FROM (a studio server a browser test starts, which no monkeypatch reaches): the file of the
    same path in that folder is copied, no network; a file it does not have fails as a download would."""
    monkeypatch.setenv("AVATAR_CATALOG_FETCH_FROM", str(FIXTURE))
    monkeypatch.setattr(catalog_store.fetch_catalog, "fetch", lambda *args: pytest.fail("the network was used"))
    url = "https://test.s3.amazonaws.com/base/body.7c1edc1c.svg"
    dest = tmp_path / "assets" / "base" / "body.7c1edc1c.svg"
    assert catalog_store.default_fetch(url, dest, None) == (url, "ok")
    assert dest.read_bytes() == (FIXTURE / "assets" / "base" / "body.7c1edc1c.svg").read_bytes()
    missing = "https://test.s3.amazonaws.com/base/none.svg"
    found, status = catalog_store.default_fetch(missing, tmp_path / "assets" / "base" / "none.svg", None)
    assert found == missing and status.startswith("failed") and not (tmp_path / "assets" / "base" / "none.svg").exists()


def test_without_the_folder_the_default_download_is_the_scripts(tmp_path, monkeypatch):
    monkeypatch.delenv("AVATAR_CATALOG_FETCH_FROM", raising=False)
    calls = []
    monkeypatch.setattr(catalog_store.fetch_catalog, "fetch", lambda *args: calls.append(args) or (args[0], "ok"))
    dest = tmp_path / "a.svg"
    assert catalog_store.default_fetch("https://test.s3.amazonaws.com/base/a.svg", dest, None) == (
        "https://test.s3.amazonaws.com/base/a.svg", "ok")
    assert calls == [("https://test.s3.amazonaws.com/base/a.svg", dest, None)]


def test_the_same_master_is_found(loading):
    master = master_of_fixture()
    assert catalog_store.find_same(master) is None
    catalog_store.load_master(master, fetch_fn=fake_fetch)
    assert catalog_store.find_same(master) == "0.52.5"
    other = json.loads(json.dumps(master))
    other["note"] = "a letter more"
    assert catalog_store.find_same(other) is None
    first = digest(loading / "0.52.5")
    assert catalog_store.load_master(other, fetch_fn=fake_fetch) == "0.52.5-2"
    assert digest(loading / "0.52.5") == first
    assert catalog_store.find_same(other) == "0.52.5-2"


def test_the_source_sha_does_not_depend_on_key_order():
    assert catalog_store.source_sha({"a": 1, "b": [1, 2]}) == catalog_store.source_sha({"b": [1, 2], "a": 1})
    assert catalog_store.source_sha({"a": 1}) != catalog_store.source_sha({"a": 2})
    assert len(catalog_store.source_sha({"a": "한글"})) == 16


def test_a_bubble_follows_its_item_to_the_layer_the_new_catalog_names():
    """0.54 moved items from front_bddeco to bddeco: their bubbles, set on the old layer, would not be drawn."""
    slots = {"bddeco": {"items": [{"id": "item024", "layers": [{"layerKey": "bddeco"}]},
                                  {"id": "item030", "layers": [{"layerKey": "back_bddeco"}, {"layerKey": "bddeco"}]}]}}
    settings = {"item024": {"bubble": {"layer": "front_bddeco", "x": 1}, "swing": {"ids": ["a"]}},
                "item030": {"bubble": {"layer": "front_bddeco"}}, "gone": {"bubble": {"layer": "front_bddeco"}}}
    got = catalog_store.follow_layers(settings, slots)
    assert got["item024"] == {"bubble": {"layer": "bddeco", "x": 1}, "swing": {"ids": ["a"]}}
    assert got["item030"] == settings["item030"] and got["gone"] == settings["gone"]  # (which layer is the designer's to say)


def test_settings_come_from_the_version_in_use(loading):
    master = master_of_fixture()
    catalog_store.load_master(master, fetch_fn=fake_fetch)
    for name in catalog_store.SETTINGS:  # no version in use: the git copy
        assert (loading / "0.52.5" / name).read_text() == (catalog_store.SEED / name).read_text()
    catalog_store.set_current("0.52.5")
    mine = {"hair017": {"front": {"follow": "off", "wind": None}}}
    (loading / "0.52.5" / "hair_motion.json").write_text(json.dumps(mine))
    (loading / "0.52.5" / "accessory_parts.json").write_text('{"item001": {}}')
    assert catalog_store.load_master(master, fetch_fn=fake_fetch) == "0.52.5-2"
    second = loading / "0.52.5-2"
    assert json.loads((second / "hair_motion.json").read_text()) == mine
    assert json.loads((second / "accessory_parts.json").read_text()) == {"item001": {}}
    assert json.loads((second / "meta.json").read_text())["from"] == "0.52.5"
    assert (loading / "current").read_text() == "0.52.5\n"  # loading never switches


def test_a_missing_settings_file_starts_empty(loading, monkeypatch, tmp_path):
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "hair_motion.json").write_text('{"hair001": {}}')  # accessory_parts.json is not there
    monkeypatch.setattr(catalog_store, "SEED", seed)
    catalog_store.load_master(master_of_fixture(), fetch_fn=fake_fetch)
    folder = loading / "0.52.5"
    assert json.loads((folder / "hair_motion.json").read_text()) == {"hair001": {}}
    assert json.loads((folder / "accessory_parts.json").read_text()) == {}


HAIR_SVG = "https://test.s3.amazonaws.com/hair/hair001.e8e4c011.svg"  # hair001's core_hair layer (the slot's default)
BODY_SVG = "https://test.s3.amazonaws.com/base/body.7c1edc1c.svg"  # the base, outside the items


def test_an_item_whose_asset_was_not_downloaded_is_left_out_and_said(loading):
    master = master_of_fixture()

    def failing(url, dest, base_url=None):
        return (url, "failed: 404") if url == HAIR_SVG else fake_fetch(url, dest, base_url)

    name = catalog_store.load_master(master, fetch_fn=failing)
    folder = loading / name
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["problems"] == [{"item": "hair/hair001", "layer": "core_hair", "asset": "svg", "url": HAIR_SVG,
                                 "reason": "받지 못함: failed: 404"}]
    assert meta["items"] == sum(len(slot["items"]) for slot in master["slots"].values()) - 1
    hair = json.loads((folder / "catalog.json").read_text())["slots"]["hair"]
    assert "hair001" not in [item["id"] for item in hair["items"]]
    assert "defaultItemId" not in hair  # (hair001 was the slot's default)
    assert '"hair001"' not in (folder / "viewer-data.js").read_text()
    assert json.loads((folder / "master.json").read_text()) == master  # (the master is kept as it came)
    assert [v["name"] for v in catalog_store.versions()] == [name]


def test_an_item_whose_file_is_not_what_its_place_takes_is_left_out_and_said(loading):
    """An .svg that is a PNG (bddeco/item041 of 0.54.5): the bundle could not read it as text."""
    master = master_of_fixture()
    png = FIXTURE / "assets" / "hair" / "hair001.2b1c1c42.png"

    def mixed_up(url, dest, base_url=None):
        if url != HAIR_SVG:
            return fake_fetch(url, dest, base_url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(png, dest)
        return url, "ok"

    name = catalog_store.load_master(master, fetch_fn=mixed_up)
    problems = json.loads((loading / name / "meta.json").read_text())["problems"]
    assert problems == [{"item": "hair/hair001", "layer": "core_hair", "asset": "svg", "url": HAIR_SVG,
                         "reason": "SVG 자리에 PNG 파일"}]


def test_a_load_without_problems_says_none(loading):
    name = catalog_store.load_master(master_of_fixture(), fetch_fn=fake_fetch)
    assert json.loads((loading / name / "meta.json").read_text())["problems"] == []


def _rigged_for(folder, keys, format_=None):
    """A rigged store of the tests' own in a version folder: a manifest of these keys, each with a static fragment, of
    the store's format now (catalog_rig.FORMAT) unless another is given."""
    import catalog_rig
    rigged = folder / "rigged"
    for key in keys:
        (rigged / key).mkdir(parents=True)
        (rigged / key / "static.json").write_text(json.dumps({"key": key}))
    (rigged / "manifest.json").write_text(json.dumps({"format": catalog_rig.FORMAT if format_ is None else format_,
                                                      "items": {k: {"static": True} for k in keys}}))


def _drawing_changed(master, item, fetch, note="drawn again"):
    """A download that writes different bytes for the first svg of the master's item (the same bytes for the same note)."""
    url = item["layers"][0]["assets"]["svg"]

    def changing(got, dest, base_url=None):
        out = fetch(got, dest, base_url)
        if got == url:
            with open(dest, "a", encoding="utf-8") as f:
                f.write(f"<!-- {note} -->")
        return out

    return changing


def test_a_load_writes_its_art(loading):
    name = catalog_store.load_master(master_of_fixture(), fetch_fn=fake_fetch)
    folder = loading / name
    assert catalog_art.ART_FILE == "art.json"
    assert json.loads((folder / "art.json").read_text()) == catalog_art.art_of(folder)
    assert "diff" not in json.loads((folder / "meta.json").read_text())  # (no version in use to compare with)


def test_a_load_after_another_says_the_diff_and_carries_the_same_items(loading):
    first_master = master_of_fixture()
    first_name = catalog_store.load_master(first_master, fetch_fn=fake_fetch)
    first = loading / first_name
    catalog_store.set_current(first_name)
    keep, changed, gone, copied = (f"bditem/{item['id']}" for item in first_master["slots"]["bditem"]["items"][:4])
    _rigged_for(first, [keep, changed])
    before = digest(first)

    master = master_of_fixture()
    master["version"] = "0.53.0"
    items = master["slots"]["bditem"]["items"]
    changing = _drawing_changed(master, items[1], fake_fetch)
    del items[2]
    items.append({**items[2], "id": "backitem_new"})  # (items[2] is now the fourth: its copy is a new id, a new key)
    name = catalog_store.load_master(master, fetch_fn=changing)
    assert name == "0.53.0"
    folder = loading / name
    meta = json.loads((folder / "meta.json").read_text())
    d = meta["diff"]
    assert d["from"] == first_name == "0.52.5" and d["sameBase"] is True
    assert d["added"] == ["bditem/backitem_new"] and d["removed"] == [gone] and d["changed"] == [changed]
    assert d["carried"] == [keep]
    assert copied not in d["carried"] and meta["from"] == first_name
    assert (folder / "rigged" / keep / "static.json").is_file()
    assert not (folder / "rigged" / changed).exists()
    assert set(json.loads((folder / "rigged" / "manifest.json").read_text())["items"]) == {keep}
    assert json.loads((folder / "art.json").read_text()) == catalog_art.art_of(folder)
    assert digest(first) == before  # (the version in use is only read)
    assert (loading / "current").read_text() == "0.52.5\n"
    assert left_in(loading) == ["0.52.5", "0.53.0", "current"]


def _diff_of(folder):
    return json.loads((folder / "meta.json").read_text())["diff"]


def _redrawn_in_b(loading, count=1):
    """The fixture as version 0.52.5 (A), then 0.53.0 (B) with its first `count` bditems drawn again, B switched to:
    -> (A's folder, B's folder, the redrawn items' keys, a download of B's drawings)."""
    master_a = master_of_fixture()
    a = loading / catalog_store.load_master(master_a, fetch_fn=fake_fetch)
    catalog_store.set_current(a.name)
    master_b = master_of_fixture()
    master_b["version"] = "0.53.0"
    fetch = fake_fetch
    for item in master_b["slots"]["bditem"]["items"][:count]:
        fetch = _drawing_changed(master_b, item, fetch)
    b = loading / catalog_store.load_master(master_b, fetch_fn=fetch)
    catalog_store.set_current(b.name)
    keys = [f"bditem/{item['id']}" for item in master_b["slots"]["bditem"]["items"][:count]]
    assert _diff_of(b)["changed"] == sorted(keys) and _diff_of(b)["pending"] == []
    return a, b, keys, fetch


def _load_c(loading, fetch, version="0.54.0", edit=None):
    master = master_of_fixture()
    master["version"] = version
    if edit:
        edit(master)
    return loading / catalog_store.load_master(master, fetch_fn=fetch)


def test_an_item_redrawn_and_not_looked_at_stays_to_look_at_in_the_next_version(loading):
    """A -> B: x redrawn. B -> C without saving x in B, x drawn in C as in B: C's own diff has no x in "changed", yet
    x's settings still fit A's drawing (the drawing of B they were never looked at on): "pending"."""
    a, b, (x, y), fetch = _redrawn_in_b(loading, count=2)
    before = digest(b)
    c = _load_c(loading, fetch)  # (the same drawings as in B)
    d = _diff_of(c)
    assert d["changed"] == [] and d["pending"] == sorted([x, y]) and d["from"] == "0.53.0"
    assert digest(b) == before  # (B is only read)
    # and on: C in use, still unlooked at, D after it
    catalog_store.set_current(c.name)
    assert _diff_of(_load_c(loading, fetch, "0.55.0"))["pending"] == sorted([x, y])


def test_a_pending_item_looked_at_in_the_version_before_is_not_carried_on(loading):
    a, b, (x, y), fetch = _redrawn_in_b(loading, count=2)
    catalog_store.mark_reviewed(x)  # (B in use: x's settings saved there)
    assert _diff_of(_load_c(loading, fetch))["pending"] == [y]
    (b / "reviewed.json").write_text("not json")  # (a file broken by hand: nothing looked at)
    assert _diff_of(_load_c(loading, fetch, "0.55.0"))["pending"] == sorted([x, y])


def test_a_pending_item_the_new_catalog_lacks_or_draws_again_is_not_pending(loading):
    a, b, (x, y), fetch = _redrawn_in_b(loading, count=2)
    gone = _diff_of(_load_c(loading, fetch, edit=lambda m: m["slots"]["bditem"]["items"].remove(
        next(i for i in m["slots"]["bditem"]["items"] if f"bditem/{i['id']}" == x))))
    assert gone["removed"] == [x] and gone["pending"] == [y]
    master = master_of_fixture()
    again = _drawing_changed(master, master["slots"]["bditem"]["items"][0], fetch, note="drawn another way")
    d = _diff_of(_load_c(loading, again, "0.56.0"))  # (x drawn in C neither as in A nor as in B)
    assert d["changed"] == [x] and d["pending"] == [y]


def test_the_first_load_and_a_load_after_a_version_without_a_diff_have_no_pending(loading):
    master = master_of_fixture()
    a = loading / catalog_store.load_master(master, fetch_fn=fake_fetch)
    assert "diff" not in json.loads((a / "meta.json").read_text())
    catalog_store.set_current(a.name)  # (A has no diff: nothing it left to look at)
    assert _diff_of(_load_c(loading, fake_fetch))["pending"] == []


def test_a_load_with_the_scene_changed_says_so_and_carries_nothing(loading):
    first_master = master_of_fixture()
    first_name = catalog_store.load_master(first_master, fetch_fn=fake_fetch)
    catalog_store.set_current(first_name)
    keep = f"bditem/{first_master['slots']['bditem']['items'][0]['id']}"
    _rigged_for(loading / first_name, [keep])
    master = master_of_fixture()
    master["version"] = "0.53.0"
    base_svg = master["base"]["layers"][0]["assets"]["svg"]

    def another_body(url, dest, base_url=None):
        out = fake_fetch(url, dest, base_url)
        if url == base_svg:
            with open(dest, "a", encoding="utf-8") as f:
                f.write("<!-- another body -->")
        return out

    folder = loading / catalog_store.load_master(master, fetch_fn=another_body)
    d = json.loads((folder / "meta.json").read_text())["diff"]
    assert d["sameBase"] is False and d["carried"] == []
    assert d["added"] == d["removed"] == d["changed"] == []  # (no item's own drawing changed)
    assert not (folder / "rigged").exists()


def test_a_load_after_a_store_of_an_older_format_carries_nothing(loading):
    """The new version's store reads a manifest of an older format as empty and clears its files at the first generate:
    the confirm would say 「가져온 아이템 n개」 for fragments that go at once."""
    import catalog_rig
    master = master_of_fixture()
    first_name = catalog_store.load_master(master, fetch_fn=fake_fetch)
    first = loading / first_name
    catalog_store.set_current(first_name)
    keep = f"bditem/{master['slots']['bditem']['items'][0]['id']}"
    _rigged_for(first, [keep], format_=catalog_rig.FORMAT - 1)
    before = digest(first)
    second = master_of_fixture()
    second["version"] = "0.53.0"
    folder = loading / catalog_store.load_master(second, fetch_fn=fake_fetch)
    d = json.loads((folder / "meta.json").read_text())["diff"]
    assert d["carried"] == [] and d["sameBase"] is True
    assert not (folder / "rigged").exists()
    assert digest(first) == before
    # (the same store at the format now is carried)
    (first / "rigged" / "manifest.json").write_text(json.dumps({"format": catalog_rig.FORMAT, "items": {keep: {}}}))
    third = master_of_fixture()
    third["version"] = "0.54.0"
    folder = loading / catalog_store.load_master(third, fetch_fn=fake_fetch)
    assert json.loads((folder / "meta.json").read_text())["diff"]["carried"] == [keep]


def test_a_load_says_its_step_after_the_assets_are_downloaded(loading):
    """Hashing the drawings of two versions and copying the fragments take a while after the last asset: the bar must
    not sit at 「에셋 n/n」 (progress says the assets; say the step after them)."""
    events = []
    progress = lambda done, total: events.append(("assets", done, total))  # noqa: E731
    first = catalog_store.load_master(master_of_fixture(), progress, fake_fetch, say=lambda text: events.append(("say", text)))
    assert [e[0] for e in events].count("say") == 1 and events[-1][0] == "say" and events[-2][:2] == ("assets", events[-2][2])
    assert "모션 조각" not in events[-1][1]  # (no version in use: nothing to compare or carry, only the drawings looked at)
    catalog_store.set_current(first)
    events.clear()
    second = master_of_fixture()
    second["version"] = "0.53.0"
    catalog_store.load_master(second, progress, fake_fetch, say=lambda text: events.append(("say", text)))
    assert events[-1] == ("say", "그림을 비교하고 모션 조각을 가져오는 중") and [e[0] for e in events].count("say") == 1
    assert catalog_store.load_master(master_of_fixture() | {"version": "0.54.0"}, fetch_fn=fake_fetch)  # (say is optional)


def test_a_version_without_art_is_compared_without_writing_to_it(loading):
    master = master_of_fixture()
    first_name = catalog_store.load_master(master, fetch_fn=fake_fetch)
    first = loading / first_name
    catalog_store.set_current(first_name)
    keep = f"bditem/{master['slots']['bditem']['items'][0]['id']}"
    _rigged_for(first, [keep])
    (first / "art.json").unlink()  # (a version loaded before art.json)
    before = digest(first)
    second = master_of_fixture()
    second["version"] = "0.53.0"
    folder = loading / catalog_store.load_master(second, fetch_fn=fake_fetch)
    d = json.loads((folder / "meta.json").read_text())["diff"]
    assert d["from"] == first_name and d["added"] == d["removed"] == d["changed"] == []
    assert d["carried"] == [keep] and d["sameBase"] is True
    assert not (first / "art.json").exists()
    assert digest(first) == before


def test_a_version_in_use_whose_art_cannot_be_computed_loads_without_a_diff(loading):
    _version(loading, "odd", version="0.1")  # (a version folder with no catalog.json)
    catalog_store.set_current("odd")
    folder = loading / catalog_store.load_master(master_of_fixture(), fetch_fn=fake_fetch)
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["from"] == "odd" and "diff" not in meta
    assert (folder / "art.json").is_file() and not (folder / "rigged").exists()


def test_a_version_in_use_whose_catalog_json_holds_no_items_loads_without_a_diff(loading):
    """An item that is not an object (art_of reads item['id']): a TypeError, which leaves the diff out like the
    unreadable files do."""
    folder = _version(loading, "odd", version="0.1")
    (folder / "catalog.json").write_text(json.dumps({"slots": {"top": {"items": [7]}}}))
    catalog_store.set_current("odd")
    new = loading / catalog_store.load_master(master_of_fixture(), fetch_fn=fake_fetch)
    meta = json.loads((new / "meta.json").read_text())
    assert meta["from"] == "odd" and "diff" not in meta
    assert (new / "art.json").is_file() and not (new / "rigged").exists()


def test_an_asset_outside_the_items_not_downloaded_leaves_nothing(loading):
    master = master_of_fixture()

    def failing(url, dest, base_url=None):
        return (url, "failed: 404") if url == BODY_SVG else fake_fetch(url, dest, base_url)

    with pytest.raises(ValueError, match="아이템이 아닌 에셋.* 1개를 쓸 수 없습니다") as error:
        catalog_store.load_master(master, fetch_fn=failing)
    assert BODY_SVG in str(error.value) and "failed: 404" in str(error.value)
    assert catalog_store.versions() == []
    assert left_in(loading) == []


def test_nothing_downloaded_leaves_nothing_and_lists_five_at_most(loading):
    master = master_of_fixture()

    def failing(url, dest, base_url=None):
        return url, "failed: 500"

    with pytest.raises(ValueError, match="아이템이 아닌 에셋") as error:
        catalog_store.load_master(master, fetch_fn=failing)
    assert str(error.value).count("https://") == 5
    assert left_in(loading) == []


def test_dropping_items_takes_their_defaults_off():
    catalog = {"slots": {"face": {"defaultItemId": "a", "items": [{"id": "a"}, {"id": "b"}],
                                  "itemGroups": {"g1": {"defaultItemId": "a"}, "g2": {"defaultItemId": "b"}}},
                         "hair": {"defaultItemId": "a", "items": [{"id": "a"}]}, "bad": "x"}}
    catalog_store.drop_items(catalog, {"face/a"})
    face = catalog["slots"]["face"]
    assert face["items"] == [{"id": "b"}] and "defaultItemId" not in face
    assert face["itemGroups"] == {"g1": {}, "g2": {"defaultItemId": "b"}}
    assert catalog["slots"]["hair"] == {"defaultItemId": "a", "items": [{"id": "a"}]}  # (another slot's a is kept)


def test_the_bundle_says_why_a_file_cannot_be_read(tmp_path):
    import build_catalog_viewer
    png = (FIXTURE / "assets" / "hair" / "hair001.2b1c1c42.png").read_bytes()
    cases = {"a.svg": png, "b.lottie": png, "c.png": b"<svg></svg>", "d.svg": b"hello",
             "ok.svg": b'<?xml version="1.0"?><svg/>', "ok.png": png, "ok.json": b"\x89"}
    for name, data in cases.items():
        (tmp_path / name).write_bytes(data)
    with zipfile.ZipFile(tmp_path / "e.lottie", "w") as z:  # a dotLottie with no animation in it
        z.writestr("manifest.json", "{}")
    said = {name: build_catalog_viewer.unreadable(tmp_path / name) for name in [*cases, "e.lottie"]}
    assert said == {"a.svg": "SVG 자리에 PNG 파일", "b.lottie": "LOTTIE 자리에 PNG 파일", "c.png": "PNG 자리에 알 수 없는 파일",
                    "d.svg": "SVG 태그가 없는 글 파일", "e.lottie": "애니메이션을 읽을 수 없는 zip 파일",
                    "ok.svg": None, "ok.png": None, "ok.json": None}
    zipped = next((FIXTURE / "assets").rglob("*.lottie"))
    assert build_catalog_viewer.unreadable(zipped) is None
    for path in sorted((FIXTURE / "assets").rglob("*")):  # every file of the tests' catalog is readable
        assert build_catalog_viewer.unreadable(path) is None, path


def test_a_failure_after_the_download_leaves_nothing(loading, monkeypatch):
    def broken(base, fixes, vendor):
        raise RuntimeError("bundling failed")

    monkeypatch.setattr("build_catalog_viewer.build", broken)
    with pytest.raises(RuntimeError, match="bundling failed"):
        catalog_store.load_master(master_of_fixture(), fetch_fn=fake_fetch)
    assert left_in(loading) == []


def test_a_load_whose_folder_was_cleared_midway_leaves_nothing(loading):
    """A studio server starting while a terminal loads (clear_incoming removes .incoming-*): the download makes the
    folders again, but master.json and the files fetched before are gone. The load fails, nothing goes in the list."""
    fetched = []

    def clearing(url, dest, base_url=None):
        fetched.append(url)
        if len(fetched) == 20:
            catalog_store.clear_incoming()
        return fake_fetch(url, dest, base_url)

    with pytest.raises(ValueError, match="카탈로그를 다 받지 못했습니다"):
        catalog_store.load_master(master_of_fixture(), fetch_fn=clearing)
    assert catalog_store.versions() == []
    assert left_in(loading) == []


def test_a_load_with_an_asset_missing_from_disk_leaves_nothing(loading):
    """A fetch that said "ok" but left no file: the bundle would drop its items quietly; the load fails instead."""
    master = master_of_fixture()
    gone = asset_urls(master)[3]

    def lying(url, dest, base_url=None):
        return (url, "ok") if url == gone else fake_fetch(url, dest, base_url)

    with pytest.raises(ValueError, match="카탈로그를 다 받지 못했습니다") as error:
        catalog_store.load_master(master, fetch_fn=lying)
    assert catalog_store.fetch_catalog.local_path(gone).as_posix() in str(error.value)
    assert left_in(loading) == []


def test_a_load_whose_bundle_left_items_out_leaves_nothing(loading, monkeypatch):
    import build_catalog_viewer
    real = build_catalog_viewer.build

    def dropping(base, fixes, vendor):
        return {**real(base, fixes, vendor), "dropped": ["hair/hair001"]}

    monkeypatch.setattr(build_catalog_viewer, "build", dropping)
    with pytest.raises(ValueError, match="hair/hair001"):
        catalog_store.load_master(master_of_fixture(), fetch_fn=fake_fetch)
    assert left_in(loading) == []


def test_the_bundle_says_what_it_left_out(tmp_path):
    import build_catalog_viewer
    shutil.copytree(FIXTURE, tmp_path / "c", ignore=shutil.ignore_patterns("viewer-data.js"))
    report = build_catalog_viewer.build(tmp_path / "c", catalog_store.SEED / "fixes.json", None)
    assert report["dropped"] == [] and report["missing"] == []
    (tmp_path / "c" / "assets" / "hair" / "hair001.e8e4c011.svg").unlink()
    report = build_catalog_viewer.build(tmp_path / "c", catalog_store.SEED / "fixes.json", None)
    assert "hair/hair001" in report["dropped"]


def test_a_name_taken_by_a_plain_folder_is_not_overwritten(loading):
    (loading / "0.52.5").mkdir()
    (loading / "0.52.5" / "mine.txt").write_text("keep")
    assert catalog_store.load_master(master_of_fixture(), fetch_fn=fake_fetch) == "0.52.5-2"
    assert (loading / "0.52.5" / "mine.txt").read_text() == "keep"


def bad_url_master(url):
    master = master_of_fixture()
    master["base"]["layers"][0]["assets"]["svg"] = url
    return master


@pytest.mark.parametrize("url", [
    "http://test.s3.amazonaws.com/base/y.svg",
    "HTTP://test.s3.amazonaws.com/base/y.svg",
    "https://evil.example/x/y.svg",
    "https://test.s3.amazonaws.com.evil.example/x/y.svg",
    "https://test.s3.amazonaws.com/../y.svg",
    "https://test.s3.amazonaws.com/x/..",
])
def test_a_master_with_a_bad_asset_url_is_refused(loading, url):
    calls = []

    def recording(url, dest, base_url=None):
        calls.append(url)
        return fake_fetch(url, dest, base_url)

    master = bad_url_master(url)
    with pytest.raises(ValueError):
        catalog_store.check_master(master)
    with pytest.raises(ValueError):
        catalog_store.load_master(master, fetch_fn=recording)
    assert calls == []
    assert left_in(loading) == []


def test_a_good_master_passes_the_check(loading):
    assert catalog_store.check_master(master_of_fixture()) is None


def test_with_a_base_url_the_catalogs_hosts_do_not_matter(loading, monkeypatch):
    monkeypatch.setenv("AVATAR_ASSET_BASE_URL", "https://cdn.example/assets/")
    seen = []

    def recording(url, dest, base_url=None):
        seen.append(base_url)
        return fake_fetch(url, dest, base_url)

    master = bad_url_master("https://evil.example/base/body.7c1edc1c.svg")  # fetched from the base URL, not from there
    assert catalog_store.load_master(master, fetch_fn=recording) == "0.52.5"
    assert set(seen) == {"https://cdn.example/assets"}


def test_a_base_url_that_is_not_https_is_refused(loading, monkeypatch):
    monkeypatch.setenv("AVATAR_ASSET_BASE_URL", "http://cdn.example/assets")
    with pytest.raises(ValueError, match="AVATAR_ASSET_BASE_URL"):
        catalog_store.check_master(master_of_fixture())
    with pytest.raises(ValueError, match="AVATAR_ASSET_BASE_URL"):
        catalog_store.load_master(master_of_fixture(), fetch_fn=fake_fetch)
    assert left_in(loading) == []


def ok_master(**more):
    return {"version": "1", "slots": {}, "tabs": [], **more}


@pytest.mark.parametrize("master", [
    [],
    "text",
    {"slots": {}},
    {"version": "1", "slots": {}},
    {"version": "1", "slots": [], "tabs": []},
    {"version": "1", "slots": {}, "tabs": {}},
    {"version": 1, "slots": {}, "tabs": []},
    ok_master(pad="x" * 10_000_000),
])
def test_wrong_masters_are_refused(loading, master):
    with pytest.raises(ValueError):
        catalog_store.check_master(master)
    with pytest.raises(ValueError):
        catalog_store.load_master(master, fetch_fn=fake_fetch)
    assert left_in(loading) == []


def test_a_master_of_the_size_limit_is_accepted():
    size = len(json.dumps(ok_master(pad="")).encode("utf-8"))
    assert catalog_store.check_master(ok_master(pad="x" * (10_000_000 - size))) is None


def test_an_empty_master_loads_into_a_folder_named_by_its_version(loading):
    assert catalog_store.load_master(ok_master(version="a/b"), fetch_fn=fake_fetch) == "a_b"
    meta = json.loads((loading / "a_b" / "meta.json").read_text())
    assert (meta["version"], meta["slots"], meta["items"]) == ("a/b", 0, 0)


def test_the_download_keeps_the_urls_it_could_not_fetch(tmp_path):
    master = {"version": "t", "slots": {}, "tabs": [], "files": [
        "https://test.s3.amazonaws.com/base/a.svg",
        "https://test.s3.amazonaws.com/hair/b.png",
        "https://test.s3.amazonaws.com/hair/c.png",
    ], "note": "not an address"}
    progress = []

    def fetch(url, dest, base_url=None):
        if url.endswith("c.png"):
            return url, "failed: 404"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"x")
        return url, "ok"

    out = tmp_path / "out"
    result = catalog_store.fetch_catalog.download_catalog(
        master, out, None, lambda done, total: progress.append((done, total)), fetch)
    assert result["failed"] == {"https://test.s3.amazonaws.com/hair/c.png": "failed: 404"}
    assert result["catalog"]["files"] == ["assets/base/a.svg", "assets/hair/b.png", "https://test.s3.amazonaws.com/hair/c.png"]
    assert result["catalog"]["note"] == "not an address"
    assert json.loads((out / "catalog.json").read_text()) == result["catalog"]
    assert (out / "assets" / "base" / "a.svg").read_bytes() == b"x"
    assert master["files"][0].startswith("https://")  # the master itself is not changed
    assert progress == [(1, 3), (2, 3), (3, 3)]


def test_the_host_rule_is_one_function_for_the_download_and_the_check(tmp_path):
    fetch_catalog = catalog_store.fetch_catalog
    assert fetch_catalog.host_allowed("https://b.s3.us-east-1.amazonaws.com/x/y.svg", None)
    assert not fetch_catalog.host_allowed("https://evil.example/x/y.svg", None)
    assert not fetch_catalog.host_allowed("https://amazonaws.com.evil.example/x/y.svg", None)
    assert fetch_catalog.host_allowed("https://cdn.example/x/y.svg", "https://cdn.example/assets")
    assert not fetch_catalog.host_allowed("https://b.s3.amazonaws.com/x/y.svg", "https://cdn.example/assets")
    dest = tmp_path / "y.svg"  # fetch asks the same rule, before any request
    assert fetch_catalog.fetch("https://evil.example/x/y.svg", dest) == ("https://evil.example/x/y.svg", "skipped host evil.example")
    assert not dest.exists()


def test_leftover_incoming_is_cleared(loading):
    (loading / ".incoming-x").mkdir()
    (loading / ".incoming-x" / "catalog.json").write_text("{}")
    (loading / ".incoming-y").mkdir()
    _version(loading, "a", loadedAt=1)
    (loading / "current").write_text("a\n")
    assert catalog_store.clear_incoming() == 2
    assert left_in(loading) == ["a", "current"]
    assert catalog_store.clear_incoming() == 0


def test_clearing_leftovers_of_a_missing_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("AVATAR_CATALOG_DIR", raising=False)
    monkeypatch.setenv("AVATAR_CATALOGS_DIR", str(tmp_path / "none"))
    assert catalog_store.clear_incoming() == 0
    assert not (tmp_path / "none").exists()


def test_the_version_in_use_cannot_be_deleted(catalogs):
    _version(catalogs, "a", loadedAt=1)
    _version(catalogs, "b", loadedAt=2)
    (catalogs / "a" / "work.txt").write_text("x")
    catalog_store.set_current("a")
    with pytest.raises(ValueError, match="지금 쓰는 카탈로그는 지울 수 없습니다"):
        catalog_store.delete_version("a")
    assert (catalogs / "a" / "work.txt").is_file()
    catalog_store.delete_version("b")
    assert not (catalogs / "b").exists()
    assert [v["name"] for v in catalog_store.versions()] == ["a"]


def test_only_listed_versions_are_deleted(catalogs):
    _version(catalogs, "a", loadedAt=1)
    (catalogs / "plain").mkdir()
    (catalogs / "outside").mkdir()
    for name in ("nope", "plain", "../outside", "current", ".incoming-x", ""):
        with pytest.raises(ValueError):
            catalog_store.delete_version(name)
    assert left_in(catalogs) == ["a", "outside", "plain"]


def test_the_cli_lists_loads_and_switches(loading, monkeypatch, tmp_path_factory, capsys):
    monkeypatch.setattr(catalog_store, "default_fetch", fake_fetch)
    path = tmp_path_factory.mktemp("master") / "master.json"  # not in the catalogs folder
    path.write_text(json.dumps(master_of_fixture()))
    assert catalog_store.main(["list"]) == 0
    assert capsys.readouterr().out.strip() == ""
    assert catalog_store.main(["load", str(path)]) == 0
    assert not (loading / "current").exists()
    assert catalog_store.main(["load", str(path), "--use"]) == 0  # the same master: found, not loaded again
    assert [v["name"] for v in catalog_store.versions()] == ["0.52.5"]
    assert (loading / "current").read_text() == "0.52.5\n"
    capsys.readouterr()
    assert catalog_store.main(["list"]) == 0
    assert "0.52.5" in capsys.readouterr().out
    assert catalog_store.main(["use", "nope"]) == 1
    assert "nope" in capsys.readouterr().err
    assert catalog_store.main(["use", "0.52.5"]) == 0


def test_the_cli_refuses_a_wrong_file(loading, tmp_path_factory, capsys):
    path = tmp_path_factory.mktemp("master") / "master.json"  # not in the catalogs folder
    path.write_text("[]")
    assert catalog_store.main(["load", str(path)]) == 1
    assert "카탈로그" in capsys.readouterr().err
    path.write_text("{not json")
    assert catalog_store.main(["load", str(path)]) == 1
    assert catalog_store.main(["load", str(path.parent / "missing.json")]) == 1
    assert left_in(loading) == []
