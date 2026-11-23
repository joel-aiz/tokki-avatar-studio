"""The drawing of each catalog item and of the scene every item is rigged in, hashed from the files' bytes; two versions
compared; the motion fragments of the items whose drawing did not change carried over (pipeline/catalog_art.py)."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest

import catalog_art
import catalog_scene

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "catalog"


def digest(folder):
    """Every file's relative path and bytes: the same before and after means nothing in the folder changed."""
    h = hashlib.sha256()
    for p in sorted(Path(folder).rglob("*")):
        h.update(str(p.relative_to(folder)).encode())
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


def copy_of(folder, dest):
    shutil.copytree(folder, dest)
    return dest


def read(folder):
    return json.loads((folder / "catalog.json").read_text())


def write(folder, catalog):
    (folder / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False))


def item_of(catalog, slot, item_id=None):
    items = catalog["slots"][slot]["items"]
    return items[0] if item_id is None else next(i for i in items if i["id"] == item_id)


def svg_of(folder, item):
    return folder / item["layers"][0]["assets"]["svg"]


def touch_drawing(path):
    with open(path, "a", encoding="utf-8") as f:
        f.write("<!-- x -->")


@pytest.fixture(scope="module")
def old(tmp_path_factory):
    return copy_of(FIXTURE, tmp_path_factory.mktemp("old") / "catalog")


@pytest.fixture
def new(old, tmp_path):
    return copy_of(old, tmp_path / "new")


def test_the_same_folder_has_the_same_art(old, tmp_path):
    assert catalog_art.art_of(old) == catalog_art.art_of(copy_of(old, tmp_path / "copy"))


def test_the_art_has_a_context_and_an_item_per_slot_and_id(old):
    art = catalog_art.art_of(old)
    catalog = read(old)
    assert set(art) == {"recipe", "context", "items"}
    assert len(art["context"]) == 16
    assert set(art["items"]) == {f"{slot}/{i['id']}" for slot, spec in catalog["slots"].items() for i in spec["items"]}
    assert all(len(h) == 16 and int(h, 16) >= 0 for h in art["items"].values())


def test_an_items_drawing_changed_changes_only_its_hash(old, new):
    item = item_of(read(new), "bditem")
    key = f"bditem/{item['id']}"
    touch_drawing(svg_of(new, item))
    a, b = catalog_art.art_of(old), catalog_art.art_of(new)
    assert a["context"] == b["context"]
    assert [k for k in a["items"] if a["items"][k] != b["items"][k]] == [key]


def test_a_renamed_asset_with_the_same_bytes_keeps_the_hash(old, new):
    catalog = read(new)
    item = item_of(catalog, "bditem")
    layer = item["layers"][0]
    before = layer["assets"]["svg"]
    renamed = before.replace(".svg", ".renamed.svg")
    assert renamed != before
    (new / before).rename(new / renamed)
    layer["assets"]["svg"] = renamed
    write(new, catalog)
    assert catalog_art.art_of(old) == catalog_art.art_of(new)


def test_a_price_change_keeps_the_hash(old, new):
    catalog = read(new)
    item_of(catalog, "bditem")["monetization"] = {"acquisition": "PAID", "price": 999}
    write(new, catalog)
    assert catalog_art.art_of(old) == catalog_art.art_of(new)


def test_a_missing_file_is_hashed_as_missing(old, new):
    item = item_of(read(new), "bditem")
    svg_of(new, item).unlink()
    key = f"bditem/{item['id']}"
    a, b = catalog_art.art_of(old), catalog_art.art_of(new)
    assert a["items"][key] != b["items"][key]


def test_a_palette_change_changes_the_hash(old, new):
    catalog = read(new)
    item = item_of(catalog, "hair_palette")
    item["palette"] = {"color": "#010203"}
    write(new, catalog)
    a, b = catalog_art.art_of(old), catalog_art.art_of(new)
    assert [k for k in a["items"] if a["items"][k] != b["items"][k]] == [f"hair_palette/{item['id']}"]


def test_the_tags_and_the_group_are_part_of_the_hash(old, new):
    catalog = read(new)
    item_of(catalog, "bditem")["tags"] = ["covers:body"]
    item_of(catalog, "faceexpression")["group"] = "other"
    write(new, catalog)
    a, b = catalog_art.art_of(old), catalog_art.art_of(new)
    changed = {k for k in a["items"] if a["items"][k] != b["items"][k]}
    assert changed == {f"bditem/{item_of(catalog, 'bditem')['id']}", f"faceexpression/{item_of(catalog, 'faceexpression')['id']}"}


def test_the_base_or_a_reference_item_changes_the_context(old, new, tmp_path):
    base = read(new)["base"]["layers"][0]["assets"]["svg"]
    touch_drawing(new / base)
    assert catalog_art.art_of(old)["context"] != catalog_art.art_of(new)["context"]

    other = copy_of(old, tmp_path / "other")
    hair = item_of(read(other), "hair", catalog_scene.REFERENCE_SELECTION["hair"])
    touch_drawing(svg_of(other, hair))
    assert catalog_art.art_of(old)["context"] != catalog_art.art_of(other)["context"]


def test_the_scene_tables_are_part_of_the_context(old, new):
    catalog = read(new)
    catalog["layerVisibilityDefaults"] = {**catalog["layerVisibilityDefaults"], "x": True}
    write(new, catalog)
    assert catalog_art.art_of(old)["context"] != catalog_art.art_of(new)["context"]


def test_the_rules_are_part_of_the_context(old, new):
    catalog = read(new)
    assert catalog["rules"]
    catalog["rules"] = catalog["rules"][1:]
    write(new, catalog)
    assert catalog_art.art_of(old)["context"] != catalog_art.art_of(new)["context"]


def test_the_default_item_of_a_slot_outside_the_reference_is_part_of_the_context(old, new, tmp_path):
    """The reference scene also wears every other slot's default item (Catalog.selected): top_inner, bottom_inner."""
    catalog = read(old)
    assert "top" not in catalog_scene.REFERENCE_SELECTION and catalog["slots"]["top"]["defaultItemId"]
    other = next(i["id"] for i in catalog["slots"]["top"]["items"] if i["id"] != catalog["slots"]["top"]["defaultItemId"])
    changed = read(new)
    changed["slots"]["top"]["defaultItemId"] = other
    write(new, changed)
    assert catalog_art.art_of(old)["context"] != catalog_art.art_of(new)["context"]

    drawn = copy_of(old, tmp_path / "drawn")
    default = item_of(read(drawn), "top", catalog["slots"]["top"]["defaultItemId"])
    touch_drawing(svg_of(drawn, default))
    assert catalog_art.art_of(old)["context"] != catalog_art.art_of(drawn)["context"]


def test_an_item_outside_the_reference_leaves_the_context(old, new):
    catalog = read(new)
    item_of(catalog, "bditem")["monetization"] = {"acquisition": "PAID"}
    write(new, catalog)
    touch_drawing(svg_of(new, item_of(catalog, "bditem")))
    assert catalog_art.art_of(old)["context"] == catalog_art.art_of(new)["context"]


def test_diff_lists_added_removed_changed():
    assert catalog_art.diff({"items": {"a/1": "x", "a/2": "y"}}, {"items": {"a/2": "z", "a/3": "w"}}) == \
        {"added": ["a/3"], "removed": ["a/1"], "changed": ["a/2"]}


def test_diff_sorts_its_keys_and_finds_nothing_in_the_same():
    old = {"items": {"b/2": "x", "a/1": "x", "c/3": "x"}}
    assert catalog_art.diff(old, old) == {"added": [], "removed": [], "changed": []}
    new = {"items": {"c/3": "y", "a/1": "y", "b/2": "y", "z/0": "y", "d/9": "y"}}
    assert catalog_art.diff(old, new) == {"added": ["d/9", "z/0"], "removed": [], "changed": ["a/1", "b/2", "c/3"]}


def test_cached_art_reads_the_file_and_never_writes(old, new):
    before = digest(new)
    assert not (new / catalog_art.ART_FILE).exists()
    assert catalog_art.cached_art(new) == catalog_art.art_of(new)
    assert digest(new) == before  # computed, not written

    kept = {"recipe": catalog_art.RECIPE, "context": "0" * 16, "items": {"a/1": "1" * 16}}
    (new / catalog_art.ART_FILE).write_text(json.dumps(kept))
    before = digest(new)
    assert catalog_art.cached_art(new) == kept
    assert digest(new) == before


def test_the_art_says_the_recipe_it_was_hashed_by(old):
    assert catalog_art.RECIPE == 1 and catalog_art.art_of(old)["recipe"] == catalog_art.RECIPE


@pytest.mark.parametrize("recipe", [2, 0, None, "1"])
def test_cached_art_computes_when_the_recipe_is_another_or_missing(old, new, recipe):
    """What the hash is made of changed since the file was written: its hashes would all differ from the ones computed
    now, and every item would read as drawn again."""
    kept = {"context": "0" * 16, "items": {"a/1": "1" * 16}}
    if recipe is not None:
        kept["recipe"] = recipe
    (new / catalog_art.ART_FILE).write_text(json.dumps(kept))
    before = digest(new)
    assert catalog_art.cached_art(new) == catalog_art.art_of(new)
    assert digest(new) == before


@pytest.mark.parametrize("text", ["not json", "[]", '{"context": 1, "items": {}}', '{"context": "x"}',
                                  '{"context": "x", "items": []}', '{"context": "x", "items": {"a/1": 2}}'])
def test_cached_art_computes_when_the_file_is_not_the_right_shape(old, new, text):
    (new / catalog_art.ART_FILE).write_text(text)
    assert catalog_art.cached_art(new) == catalog_art.art_of(new)


def _rigged(folder, keys, motions=None, format_=51):
    """A rigged store of the tests' own: a manifest of these keys, each with a static fragment, and a shared track."""
    rigged = folder / "rigged"
    manifest = {"format": format_, "motions": motions or {"idle": {"hash": "h"}},
                "items": {k: {"static": True, "motions": ["idle"]} for k in keys}, "extra": {"note": "kept"}}
    for key in keys:
        (rigged / key).mkdir(parents=True)
        (rigged / key / "static.json").write_text(json.dumps({"key": key}))
        (rigged / key / "idle.json").write_text("{}")
    (rigged / "_tracks").mkdir(parents=True, exist_ok=True)
    (rigged / "_tracks" / "idle.json").write_text("{}")
    (rigged / "manifest.json").write_text(json.dumps(manifest))
    return manifest


def _two_bditems(catalog):
    first, second = catalog["slots"]["bditem"]["items"][:2]
    return f"bditem/{first['id']}", f"bditem/{second['id']}", second


def test_carry_copies_the_same_items_only(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    same, changed, item = _two_bditems(read(new))
    manifest = _rigged(old, [same, changed])
    touch_drawing(svg_of(new, item))
    before = digest(old)
    carried = catalog_art.carry_rigged(old, new, catalog_art.art_of(old), catalog_art.art_of(new))
    assert carried == [same]
    assert (new / "rigged" / same / "static.json").is_file()
    assert (new / "rigged" / same / "idle.json").is_file()
    assert not (new / "rigged" / changed).exists()
    saved = json.loads((new / "rigged" / "manifest.json").read_text())
    assert set(saved["items"]) == {same}
    assert saved["items"][same] == manifest["items"][same]
    assert {k: v for k, v in saved.items() if k != "items"} == {k: v for k, v in manifest.items() if k != "items"}
    assert (new / "rigged" / "_tracks" / "idle.json").is_file()
    assert digest(old) == before


@pytest.mark.parametrize("stored, wanted, carries", [(51, 51, True), (52, 51, True), (50, 51, False), (1, 51, False)])
def test_carry_copies_nothing_from_a_store_of_an_older_format(tmp_path, stored, wanted, carries):
    """The new version's store reads a manifest of an older format as empty and clears its files at the first generate:
    what is copied from one would be copied for nothing (catalog_rig.load_manifest)."""
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    same, _, _ = _two_bditems(read(new))
    _rigged(old, [same], format_=stored)
    before = digest(old)
    got = catalog_art.carry_rigged(old, new, catalog_art.art_of(old), catalog_art.art_of(new), min_format=wanted)
    assert got == ([same] if carries else [])
    assert (new / "rigged").exists() == carries
    assert digest(old) == before


@pytest.mark.parametrize("format_", [None, "51", [51]])
def test_carry_copies_nothing_from_a_manifest_without_a_format_number(tmp_path, format_):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    same, _, _ = _two_bditems(read(new))
    manifest = _rigged(old, [same])
    if format_ is None:
        del manifest["format"]  # (no format at all: format 1, as catalog_rig.load_manifest reads it)
    else:
        manifest["format"] = format_
    (old / "rigged" / "manifest.json").write_text(json.dumps(manifest))
    assert catalog_art.carry_rigged(old, new, catalog_art.art_of(old), catalog_art.art_of(new), min_format=51) == []
    assert not (new / "rigged").exists()


def test_carry_copies_nothing_when_the_context_changed(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    same, changed, _ = _two_bditems(read(new))
    _rigged(old, [same, changed])
    touch_drawing(new / read(new)["base"]["layers"][0]["assets"]["svg"])
    art_old, art_new = catalog_art.art_of(old), catalog_art.art_of(new)
    assert art_old["context"] != art_new["context"]
    assert catalog_art.carry_rigged(old, new, art_old, art_new) == []
    assert not (new / "rigged").exists()


def test_carry_carries_the_base_body_when_the_context_is_the_same(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    same, _, _ = _two_bditems(read(new))
    _rigged(old, ["base/-", same])
    art = catalog_art.art_of(old)
    assert "base/-" not in art["items"]  # the base body is part of the context, not an item
    assert catalog_art.carry_rigged(old, new, art, catalog_art.art_of(new)) == ["base/-", same]
    assert (new / "rigged" / "base" / "-" / "static.json").is_file()
    assert set(json.loads((new / "rigged" / "manifest.json").read_text())["items"]) == {"base/-", same}


def test_carry_does_not_carry_the_base_body_when_the_context_changed(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    _rigged(old, ["base/-"])
    touch_drawing(new / read(new)["base"]["layers"][0]["assets"]["svg"])
    assert catalog_art.carry_rigged(old, new, catalog_art.art_of(old), catalog_art.art_of(new)) == []
    assert not (new / "rigged").exists()


def test_carry_skips_a_base_body_with_an_error_or_without_a_folder(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    same, _, _ = _two_bditems(read(new))
    manifest = _rigged(old, ["base/-", same])
    manifest["items"]["base/-"] = {"error": "boom"}
    (old / "rigged" / "manifest.json").write_text(json.dumps(manifest))
    art = catalog_art.art_of(old)
    assert catalog_art.carry_rigged(old, new, art, art) == [same]
    assert not (new / "rigged" / "base").exists()

    nofolder = copy_of(FIXTURE, tmp_path / "nofolder")
    _rigged(nofolder, ["base/-"])
    shutil.rmtree(nofolder / "rigged" / "base")
    other = copy_of(FIXTURE, tmp_path / "other")
    assert catalog_art.carry_rigged(nofolder, other, art, art) == []
    assert not (other / "rigged").exists()


def test_carry_copies_nothing_without_a_manifest(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    art = catalog_art.art_of(old)
    assert catalog_art.carry_rigged(old, new, art, art) == []
    assert not (new / "rigged").exists()


def test_carry_skips_errors_and_missing_folders(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    catalog = read(new)
    items = catalog["slots"]["bditem"]["items"]
    good, broken, absent, gone = (f"bditem/{items[i]['id']}" for i in range(4))
    manifest = _rigged(old, [good, broken, absent, gone])  # gone: in the manifest, with its folder, not in the new art
    manifest["items"][broken] = {"error": "boom"}
    (old / "rigged" / "manifest.json").write_text(json.dumps(manifest))
    shutil.rmtree(old / "rigged" / absent)
    assert (old / "rigged" / gone / "static.json").is_file()  # so only its absence from the new art skips it
    art_old = catalog_art.art_of(old)
    art_new = {**art_old, "items": {k: v for k, v in art_old["items"].items() if k != gone}}
    assert catalog_art.carry_rigged(old, new, art_old, art_new) == [good]
    assert not (new / "rigged" / broken).exists()
    assert not (new / "rigged" / absent).exists()
    assert not (new / "rigged" / gone).exists()
    assert set(json.loads((new / "rigged" / "manifest.json").read_text())["items"]) == {good}


def test_carry_writes_nothing_when_no_item_is_carried(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    only, _, _ = _two_bditems(read(new))
    _rigged(old, [only])
    touch_drawing(svg_of(new, item_of(read(new), "bditem")))
    assert catalog_art.carry_rigged(old, new, catalog_art.art_of(old), catalog_art.art_of(new)) == []
    assert not (new / "rigged").exists()


def test_carry_works_per_manifest_key(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    source = "faceexpression/faceexpression001-01"  # the face every item is rigged with: the colorings share its rig
    _rigged(old, [source])
    art_old, art_new = catalog_art.art_of(old), catalog_art.art_of(new)
    assert catalog_art.carry_rigged(old, new, art_old, art_new) == [source]
    assert (new / "rigged" / source / "static.json").is_file()


def test_carry_ignores_a_change_of_another_coloring_of_the_face(tmp_path):
    old = copy_of(FIXTURE, tmp_path / "old")
    new = copy_of(FIXTURE, tmp_path / "new")
    source = "faceexpression/faceexpression001-01"
    coloring = item_of(read(new), "faceexpression", "faceexpression001-02")
    _rigged(old, [source])
    touch_drawing(svg_of(new, coloring))  # not the sample face: the scene is the same, the source's rig is current
    art_old, art_new = catalog_art.art_of(old), catalog_art.art_of(new)
    assert art_old["context"] == art_new["context"]
    assert catalog_art.carry_rigged(old, new, art_old, art_new) == [source]
