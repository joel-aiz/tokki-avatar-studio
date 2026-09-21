import json

import pytest

import catalog_rig
import motions as motion_defs


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog_rig, "RIGGED", tmp_path / "rigged")
    return tmp_path / "rigged"


def entry(key):
    return catalog_rig.load_manifest()["items"][key]


def test_hair_gets_a_static_fragment_and_no_motion_files(store, catalog):
    catalog_rig.generate([("hair", "hair001")], ["smile", "wave"], catalog=catalog)
    assert (store / "hair" / "hair001" / "static.json").exists()
    assert not (store / "hair" / "hair001" / "smile.json").exists()
    e = entry("hair/hair001")
    assert e["motions"]["smile"]["own"] is False and e["motions"]["wave"]["own"] is False
    assert (store / "_tracks" / "smile.json").exists()
    assert set(catalog_rig.ready_motions(catalog_rig.load_manifest(), "hair/hair001")) == {"smile", "wave"}


def test_top_gets_a_motion_file_only_where_the_arms_move(store, catalog):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    e = entry("top/top002")
    assert e["motions"]["smile"]["own"] is False
    assert e["motions"]["wave"]["own"] is True
    assert (store / "top" / "top002" / "wave.json").exists()


def test_a_changed_motion_makes_only_that_motion_stale(store, catalog, monkeypatch):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    before = entry("top/top002")

    def edited_wave(fps=30, frames=60):
        m = motion_defs.wave(fps, frames)
        m.bones["head"].rotate.keys[1] = (m.bones["head"].rotate.keys[1][0], -9.0)
        return m
    real = catalog_rig.all_motions
    monkeypatch.setattr(catalog_rig, "all_motions", lambda: {**real(), "wave": edited_wave()})

    manifest = catalog_rig.load_manifest()
    manifest.update(catalog_rig.store_info())
    assert catalog_rig.is_current(manifest, "top/top002", "smile")
    assert not catalog_rig.is_current(manifest, "top/top002", "wave")

    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    after = entry("top/top002")
    assert after["static"] == before["static"]
    assert after["motions"]["smile"] == before["motions"]["smile"]
    assert after["motions"]["wave"]["motionHash"] != before["motions"]["wave"]["motionHash"]


def test_delete_removes_the_item_when_no_motion_is_left(store, catalog):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    catalog_rig.delete([("top", "top002")], ["smile", "wave"])
    assert "top/top002" not in catalog_rig.load_manifest()["items"]
    assert not (store / "top" / "top002").exists()


def test_an_old_store_is_reset(store, catalog):
    (store / "hair" / "hair001").mkdir(parents=True)
    (store / "hair" / "hair001" / "idle.json").write_text("{}")
    (store / "manifest.json").write_text(json.dumps({"format": 3, "items": {"hair/hair001": {"motions": {"idle": "x"}}}}))
    manifest = catalog_rig.load_manifest()
    assert manifest["items"] == {} and manifest["previousFormat"] == 3
    catalog_rig.generate([("shoes", "shoes001")], ["idle"], catalog=catalog)
    assert not (store / "hair").exists()
    assert "previousFormat" not in catalog_rig.load_manifest()
