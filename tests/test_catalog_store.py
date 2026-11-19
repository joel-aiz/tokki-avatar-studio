"""Which catalog version folder is in use and where its files are (pipeline/catalog_store.py)."""
import json
from pathlib import Path

import pytest

import catalog_store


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
