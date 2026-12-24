"""Which catalog version folder is in use and where its files are. Every module reads its catalog's paths here, none keeps
a fixed catalog/ path of its own.

Each version a designer loaded lives in CATALOGS/<name>/ (catalog.json, viewer-data.js, assets/, meta.json, its own
settings and its own work: rigged/, check_runs/ ...). CATALOGS/current names the one in use (a line of text; set_current
writes it); AVATAR_CATALOG_DIR over it points at any folder (the tests, a tool run on one catalog). What is in use is read
on every call, never kept: a switch is seen by the next call. The studio server pins the one in use as it starts (pin:
AVATAR_CATALOG_DIR with AVATAR_CATALOG_PINNED), so a switch from the terminal waits for its restart.

A folder with a meta.json is a version folder and holds its own settings and work. A plain folder (AVATAR_CATALOG_DIR on
a folder without one) keeps them where they were before versions: SEED (the git catalog/) for the settings and the
legacy path each caller gives for the work.

A master catalog (tokki's json) is loaded into a folder of its own: made aside in CATALOGS/.incoming-<id>/, put in with one
rename when it is whole, removed when anything fails, so a version in the list is always a complete one. Loading never
changes the version in use (CATALOGS/current): switching is a separate step. The new folder gets art.json (what each
item looks like, pipeline/catalog_art.py), the rigged fragments of the items drawn as in the version in use, and in
meta.json a "diff" from that version (items added, removed, drawn differently, fragments carried, and "pending": the
items that version had to look at and the designer did not, which this one draws as it does). A version folder also
keeps reviewed.json (the items whose settings the designer saved in it: reviewed, mark_reviewed).

A Mac that worked before versions (catalog/rigged, build/check_runs ...) has its work moved once into CATALOGS/0.52.5/,
made of the tests' copy of that catalog (migrate_legacy, run by the studio as it starts).

usage: python pipeline/catalog_store.py load <master.json> [--use] | list | use <name>
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.append(str(ROOT / "tools"))  # last: a module of tools/ never shadows one of the pipeline's
import app_paths  # noqa: E402  where the studio writes (AVATAR_DATA_DIR, else the repository)
import fetch_catalog  # noqa: E402  standard library only: the download and its rules, shared with the script

SEED = ROOT / "catalog"  # what git keeps: the settings a version folder starts from, the viewer's scripts
FIXTURE = ROOT / "tests" / "fixtures" / "catalog"  # the catalog 0.52.5 (the tests'): the version of the work of before
LEGACY_VERSION = "0.52.5"  # (migrate_legacy)
SETTINGS = ("accessory_parts.json", "hair_motion.json")  # what a version folder keeps of the designers' settings
WORK = ("rigged", "check_runs", "check_cache", "check_kept", "check_store")  # what a version folder keeps of the work
REVIEWED = "reviewed.json"  # a version folder's: the redrawn items whose settings were saved in it (reviewed, mark_reviewed)
NAME_LENGTH = 32
RESERVED = ("current",)  # names in CATALOGS that are not version folders: the pointer file's
MAX_MASTER_BYTES = 10_000_000  # the largest master catalog json
NO_CATALOG = "카탈로그를 먼저 불러오세요"
FETCH_FROM = "AVATAR_CATALOG_FETCH_FROM"  # (default_fetch: for the tests only)
PINNED = "AVATAR_CATALOG_PINNED"  # "1": AVATAR_CATALOG_DIR is this process's own pin (pin), not one given from outside


class NoCatalog(ValueError):
    """No catalog is loaded: the studio shows its load screen, the APIs that need one answer 409."""

    def __init__(self, message=NO_CATALOG):
        super().__init__(message)


def default_fetch(url, dest, base_url=None):
    """How load_master downloads an asset when it is given no other: (url, dest, base_url) -> (url, status), the
    script's (fetch_catalog.fetch). For the tests only: with AVATAR_CATALOG_FETCH_FROM=<a catalog folder> (a studio
    server a browser test starts, which no monkeypatch reaches) the file of the same path in that folder
    (assets/<folder>/<file>) is copied, no network; one it does not have fails as a download would."""
    source = os.environ.get(FETCH_FROM)
    if not source:
        return fetch_catalog.fetch(url, dest, base_url)
    found = Path(source) / fetch_catalog.local_path(url)
    if not found.is_file():
        return url, f"failed: {found} not found ({FETCH_FROM})"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(found, dest)
    return url, "ok"


def catalogs_dir():
    """AVATAR_CATALOGS_DIR, else catalogs/ in the data folder (AVATAR_DATA_DIR), else under this module's ROOT (the
    repository: the tests' fake repositories move it)."""
    given = os.environ.get("AVATAR_CATALOGS_DIR")
    if given:
        return Path(given)
    return app_paths.data_path("catalogs") if app_paths.in_app_data() else ROOT / "catalogs"


def __getattr__(name):  # CATALOGS is read like a constant but follows AVATAR_CATALOGS_DIR as it is now
    if name == "CATALOGS":
        return catalogs_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def active():
    """The folder in use: AVATAR_CATALOG_DIR, else none when this process pinned "no catalog" (pin), else the folder
    CATALOGS/current names (named_by_current), else None."""
    env = os.environ.get("AVATAR_CATALOG_DIR")
    if env:
        return Path(env)
    if os.environ.get(PINNED):
        return None
    return named_by_current()


def named_by_current():
    """The folder CATALOGS/current names (when it is there: its name as the folder has it, whatever case current wrote),
    else None. What a start would use, whatever this process uses (active: AVATAR_CATALOG_DIR, the pin)."""
    try:
        name = (catalogs_dir() / "current").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):  # (ValueError: not UTF-8, a file written by hand or broken)
        return None
    if not name or name in (".", "..") or Path(name).name != name:  # one folder's name, never a path out of CATALOGS
        return None
    folder = catalogs_dir() / name
    if not folder.is_dir():
        return None
    try:  # (a Mac's folders do not tell V1 from v1: the name as the folder has it, for the delete's protection)
        names = os.listdir(catalogs_dir())
    except OSError:
        return folder
    if name in names:
        return folder
    return catalogs_dir() / next((n for n in names if n.lower() == name.lower()), name)


def pin():
    """Fix the version in use for this process's whole life and the processes it starts (the studio server, as it
    starts): AVATAR_CATALOG_DIR set to it, PINNED saying the pin is this process's own (unpin takes it off); with none
    in use, PINNED alone (no catalog till a restart, whatever current comes to say). A switch from the terminal
    (current written) is then seen by the next start only, never half: the catalog's files read on each call and the
    work's paths read as the modules are imported stay one version. -> True when it pinned (the process runs itself
    again, for the modules imported already); False when pinned already or an AVATAR_CATALOG_DIR is given (kept)."""
    if os.environ.get("AVATAR_CATALOG_DIR") or os.environ.get(PINNED):
        return False
    folder = active()
    os.environ[PINNED] = "1"
    if folder is not None:
        os.environ["AVATAR_CATALOG_DIR"] = str(folder)
    return True


def unpin():
    """Take off this process's own pin (a switch, before it runs itself again on the version current names). An
    AVATAR_CATALOG_DIR given from outside (no PINNED) is kept."""
    if os.environ.pop(PINNED, None) is not None:
        os.environ.pop("AVATAR_CATALOG_DIR", None)


def active_name():
    folder = active()
    return folder.name if folder else None


def require():
    folder = active()
    if folder is None:
        raise NoCatalog()
    return folder


def is_version(path):
    return (Path(path) / "meta.json").is_file()


def catalog_json():
    return require() / "catalog.json"


def viewer_data():
    return require() / "viewer-data.js"


def assets():
    return require() / "assets"


def _in_version(name, names):
    if name not in names:
        raise ValueError(f"unknown name {name!r}: one of {', '.join(names)}")
    folder = active()
    return folder if folder is not None and is_version(folder) else None


def settings_path(name):
    """A designers' settings file: in the version folder when one is in use, else the git copy in SEED."""
    folder = _in_version(name, SETTINGS)
    return folder / name if folder else SEED / name


def work_path(name, legacy):
    """A place the studio keeps its work: in the version folder when one is in use, else where it was (legacy)."""
    folder = _in_version(name, WORK)
    return folder / name if folder else legacy


def _reviewed_list(folder):
    """The keys ("slot/id") in the folder's reviewed.json, in the order marked; none for a file that is not there or cannot
    be read."""
    try:
        items = json.loads((folder / REVIEWED).read_text(encoding="utf-8")).get("items")
    except (OSError, ValueError, AttributeError):  # (ValueError: not UTF-8 or not JSON; AttributeError: not an object)
        return []
    return [item for item in items if isinstance(item, str)] if isinstance(items, list) else []


def reviewed():
    """The items ("slot/id") whose settings the designer saved in the version in use since it was loaded: the ones of its
    diff's "changed" that are no longer to be looked at again. Kept in the version folder (REVIEWED); with none in use,
    or a plain folder (the tests' catalog), none."""
    folder = active()
    return set(_reviewed_list(folder)) if folder is not None and is_version(folder) else set()


def mark_reviewed(key):
    """The item "slot/id" looked at in the version in use (its settings saved or taken out): written beside and renamed
    over reviewed.json, so a reader sees the old list or the new one, never half. Nothing is written when no version
    folder is in use. It reads the list and writes it back whole, so the callers hold one lock (the studio server's
    item_motion_lock): two marks at once would lose one."""
    folder = active()
    if folder is None or not is_version(folder):
        return
    items = _reviewed_list(folder)
    if key in items:
        return
    temp = folder / f".{REVIEWED}.tmp"
    temp.write_text(json.dumps({"items": [*items, key]}, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, folder / REVIEWED)


def _pending(used, items, changed):
    """The items ("slot/id") a version loaded after `used` carries on to look at: the ones `used` itself had to (its diff's
    "changed" and "pending") that its own reviewed.json does not hold (no save in it), kept for the ones still in `items`
    (the new catalog's art) and not in `changed` (the new diff's: those are flagged by it). Sorted. `used` is only read."""
    try:
        diff = json.loads((used / "meta.json").read_text(encoding="utf-8")).get("diff")
    except (OSError, ValueError, AttributeError):
        return []
    if not isinstance(diff, dict):
        return []
    left = set()
    for name in ("changed", "pending"):
        listed = diff.get(name)
        if isinstance(listed, list):
            left.update(key for key in listed if isinstance(key, str))
    return sorted((left - set(_reviewed_list(used)) - set(changed)) & set(items))


def folder_name(version, taken):
    """The folder a catalog version is loaded into: its letters, digits and . _ - (the rest become _) up to NAME_LENGTH,
    no leading dot (not . or .. or a hidden folder), -2, -3 ... when taken or reserved (current, in any case: the
    pointer file's name, and a Mac's folders do not tell Current from current; a name taken in any case is taken too)."""
    base = re.sub(r"[^A-Za-z0-9._-]", "_", version)[:NAME_LENGTH].lstrip(".") or "catalog"
    taken = {t.lower() for t in taken}  # (V1 is taken by v1 on a Mac)
    name, number = base, 1
    while name.lower() in taken or name.lower() in RESERVED:
        number += 1
        name = f"{base}-{number}"
    return name


def _loaded_at(meta):
    value = meta.get("loadedAt")
    return value if isinstance(value, (int, float)) else 0


def versions():
    """The loaded versions, newest first: each one's meta.json and its folder's name. A folder still being loaded
    (.incoming-*) or without a readable meta.json is not one."""
    found = []
    try:
        folders = sorted(catalogs_dir().iterdir())
    except OSError:
        return found
    for folder in folders:
        if folder.name.startswith(".") or not folder.is_dir():
            continue
        try:
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict):
            found.append({**meta, "name": folder.name})
    return sorted(found, key=_loaded_at, reverse=True)


def set_current(name):
    """Switch: CATALOGS/current names the folder in use. Written beside it and renamed over it, so a reader sees the old
    name or the new one, never half."""
    folder = catalogs_dir()
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / ".current.tmp"
    temp.write_text(f"{name}\n", encoding="utf-8")
    os.replace(temp, folder / "current")


def check_version(name):
    """ValueError unless `name` is a folder in the list (never a path, never current or .incoming-*)."""
    if name not in [v["name"] for v in versions()]:
        raise ValueError(f"불러온 카탈로그에 없는 이름입니다: {name}")


def delete_version(name):
    """Remove a loaded version with its settings and its work. Not the one in use, nor the one current names (the next
    start's: a switch from the terminal while a studio runs on its pinned one), in any case (a Mac's folders do not
    tell V1 from v1)."""
    def same(folder):
        return isinstance(name, str) and folder is not None and name.lower() == folder.name.lower()
    if same(active()):
        raise ValueError("지금 쓰는 카탈로그는 지울 수 없습니다")
    if same(named_by_current()):
        raise ValueError("다음에 켤 때 쓸 카탈로그(catalogs/current)는 지울 수 없습니다")
    check_version(name)
    shutil.rmtree(catalogs_dir() / name)


def clear_incoming():
    """Remove what a load that was cut off left (.incoming-*): the studio calls it as it starts. -> how many."""
    try:
        left = sorted(catalogs_dir().glob(".incoming-*"))
    except OSError:
        return 0
    for path in left:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    return len(left)


def _items_of(slots):
    return sum(len(slot["items"]) for slot in slots.values()
               if isinstance(slot, dict) and isinstance(slot.get("items"), list))


def legacy_work():
    """[(the work's name in a version folder, where it was before versions)]: what migrate_legacy moves."""
    return [("rigged", ROOT / "catalog" / "rigged"), ("check_runs", ROOT / "build" / "check_runs"),
            ("check_cache", ROOT / "build" / "check_cache"), ("check_store", ROOT / "build" / "check_store"),
            ("check_kept", ROOT / "check_kept")]


def _legacy_folder():
    """The version folder migrate_legacy made (its meta.json says "legacy"), or None. Not a 0.52.5 loaded from a
    master: that one is from null too when it was the first."""
    folder = catalogs_dir() / LEGACY_VERSION
    try:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return folder if isinstance(meta, dict) and meta.get("legacy") is True and meta.get("from") is None else None


def migrate_legacy():
    """On a Mac that worked before versions: with no AVATAR_CATALOG_DIR nor AVATAR_CATALOGS_DIR (the tests: a catalogs
    folder of their own never takes this checkout's work), no version loaded and a ROOT/catalog/rigged,
    the catalog of that work (FIXTURE, 0.52.5) is copied into CATALOGS/0.52.5/ with a meta.json ("legacy": true) and
    SEED's settings and made the version in use; then the work (legacy_work: the ones there) is moved into it. A
    move that failed is taken up again on the next call (the version made is there, the old place too), and a work
    whose place in the version folder is taken already is left where it was (said on stderr), never written over.
    -> the version's name when it was made or a work moved, else None. The modules read their paths as they are
    imported: a process that moved must run itself again. Nothing moves with an AVATAR_DATA_DIR (the app has no work of
    before versions)."""
    if os.environ.get("AVATAR_CATALOG_DIR") or os.environ.get("AVATAR_CATALOGS_DIR") or app_paths.in_app_data():
        return None
    folder = _legacy_folder()
    made = folder is None
    if made:
        if versions() or not (ROOT / "catalog" / "rigged").is_dir():
            return None
        folder = _make_legacy_version()
        set_current(folder.name)  # (before the moves: a move that fails leaves a catalog to work on)
    elif active() is None:
        set_current(folder.name)
    moved = False
    for work, old in legacy_work():
        if not old.exists():
            continue
        target = folder / work
        if target.exists():
            print(f"{old}을 옮기지 않고 둡니다: {target}이 이미 있습니다", file=sys.stderr)
            continue
        shutil.move(str(old), str(target))
        moved = True
    return folder.name if made or moved else None


def _make_legacy_version():
    """CATALOGS/0.52.5/ made of FIXTURE (aside, then one rename, as a load is), with its meta.json and SEED's
    settings. -> the folder."""
    catalogs = catalogs_dir()
    catalogs.mkdir(parents=True, exist_ok=True)
    name = LEGACY_VERSION
    incoming = catalogs / f".incoming-{uuid.uuid4().hex}"
    try:  # (the work is moved only into the folder once it is in the list: clear_incoming never removes it)
        shutil.copytree(FIXTURE, incoming)
        for setting in SETTINGS:
            source = SEED / setting
            if source.is_file():
                shutil.copyfile(source, incoming / setting)
            else:
                (incoming / setting).write_text("{}", encoding="utf-8")
        catalog = json.loads((incoming / "catalog.json").read_text(encoding="utf-8"))
        slots = catalog.get("slots") if isinstance(catalog.get("slots"), dict) else {}
        meta = {"version": name, "name": name, "loadedAt": time.time(), "sourceSha": source_sha(catalog), "from": None,
                "items": _items_of(slots), "slots": len(slots), "legacy": True}
        (incoming / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        os.rename(incoming, catalogs / name)
    except BaseException:
        shutil.rmtree(incoming, ignore_errors=True)
        raise
    return catalogs / name


def _strings(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)
    elif isinstance(node, str):
        yield node


def _base_url():
    """The download address the script would use (fetch_catalog.resolve_base_url), a refused load when it is wrong."""
    try:
        return fetch_catalog.resolve_base_url()
    except SystemExit:  # the script exits for a base URL that is not https
        raise ValueError(f"{fetch_catalog.BASE_URL_VAR}는 https 주소여야 합니다") from None


def check_master(master):
    """ValueError (Korean) unless `master` is a catalog json to load: an object with version (text), slots (object) and
    tabs (list) up to MAX_MASTER_BYTES, every asset address https, a path of its own and a host the download takes
    (S3, or the base URL's). Run before anything is made or downloaded."""
    if not isinstance(master, dict):
        raise ValueError("카탈로그 json이 아닙니다. 객체여야 합니다")
    for key, kind, word in (("version", str, "문자열"), ("slots", dict, "객체"), ("tabs", list, "배열")):
        if not isinstance(master.get(key), kind):
            raise ValueError(f"카탈로그 json에 {key}({word}) 항목이 있어야 합니다")
    if len(json.dumps(master, ensure_ascii=False).encode("utf-8")) > MAX_MASTER_BYTES:
        raise ValueError("카탈로그 json이 10MB를 넘습니다")
    for text in _strings(master):
        if text[:7].lower() == "http://":  # collect_urls takes https only: an http address would be left unread
            raise ValueError(f"에셋 주소는 https여야 합니다: {text[:200]}")
    base_url = _base_url()
    urls = set()
    fetch_catalog.collect_urls(master, urls)
    for url in sorted(urls):
        try:
            fetch_catalog.local_path(url)
        except ValueError:
            raise ValueError(f"에셋 주소의 경로가 올바르지 않습니다: {url}") from None
        if not fetch_catalog.host_allowed(fetch_catalog.source_url(url, base_url), base_url):
            raise ValueError(f"받을 수 없는 에셋 주소입니다. S3 주소나 {fetch_catalog.BASE_URL_VAR}의 "
                             f"호스트만 받습니다: {url}")


def source_sha(master):
    """Which master a version was loaded from: the same json, whatever its key order or spacing, has the same sha."""
    text = json.dumps(master, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def find_same(master):
    """The name of a loaded version that came from this very master, else None."""
    sha = source_sha(master)
    return next((v["name"] for v in versions() if v.get("sourceSha") == sha), None)


def check_whole(folder, bundle):
    """ValueError (Korean) unless a version being loaded is whole before it goes in the list: its master.json there,
    every asset its catalog.json names (assets/...) a file on disk, and the viewer bundle (build_catalog_viewer.build's
    report) leaving no item out. A load whose folder was removed midway (clear_incoming, a studio server starting while
    a terminal loads) has its folders made again by the download, without what was written before."""
    lacking = [] if (folder / "master.json").is_file() else ["master.json"]
    try:
        catalog = json.loads((folder / "catalog.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        catalog, lacking = {}, [*lacking, "catalog.json"]
    lacking += sorted({text for text in _strings(catalog) if text.startswith("assets/") and not (folder / text).is_file()})
    dropped = list((bundle or {}).get("dropped") or [])
    if lacking or dropped:
        said = ", ".join([*lacking[:5], *(f"아이템 {item}" for item in dropped[:5])])
        raise ValueError(f"카탈로그를 다 받지 못했습니다(파일 {len(lacking)}개 없음, 아이템 {len(dropped)}개 빠짐: {said}). "
                         "다시 불러와 주세요")


def _items(catalog):
    """(slot key, item) of every item of a catalog's slots (a slot or an item that is not an object is skipped)."""
    for slot_key, slot in (catalog.get("slots") or {}).items():
        if isinstance(slot, dict) and isinstance(slot.get("items"), list):
            for item in slot["items"]:
                if isinstance(item, dict):
                    yield slot_key, item


def asset_problems(master, catalog, folder, failed, unreadable):
    """What a downloaded catalog cannot use, split in two: ([problem] of the items' layers, [Korean] of the rest). A
    problem is {"item": "slot/id", "layer": its layerKey (else its number), "asset": the key (svg, png, lottie), "url":
    the master's address, "reason": Korean}: a download that failed (`failed`: {address: status}) or a file whose content
    is not what its place takes (`unreadable(path)`: Korean or None). An address used outside the items too (the base,
    a group's thumbnail) is the rest's. A file said fetched but not on disk is neither: check_whole fails the load."""
    urls = set()
    fetch_catalog.collect_urls(master, urls)
    url_of = {fetch_catalog.local_path(url).as_posix(): url for url in urls}  # a downloaded file -> its address
    bare = {**master, "slots": {k: {**s, "items": []} if isinstance(s, dict) else s
                                for k, s in (master.get("slots") or {}).items()}}
    outside = set()
    fetch_catalog.collect_urls(bare, outside)  # (addresses of the base, the groups' thumbnails, ...)
    reasons = {}  # catalog.json's value (a local path, or the address of one not fetched) -> (address, Korean)
    for text in set(_strings(catalog)):
        if text in failed:
            reasons[text] = (text, f"받지 못함: {failed[text]}")
        elif text.startswith("assets/") and (folder / text).is_file():
            reason = unreadable(folder / text)
            if reason:
                reasons[text] = (url_of.get(text, text), reason)
    problems, taken = [], set()
    for slot_key, item in _items(catalog):
        for number, layer in enumerate(item.get("layers") or []):
            assets = layer.get("assets") if isinstance(layer, dict) else None
            for key, value in assets.items() if isinstance(assets, dict) else ():
                if value not in reasons or reasons[value][0] in outside:
                    continue
                url, reason = reasons[value]
                taken.add(value)
                problems.append({"item": f"{slot_key}/{item.get('id')}", "layer": layer.get("layerKey", number),
                                 "asset": key, "url": url, "reason": reason})
    rest = [f"{url} ({reason})" for value, (url, reason) in sorted(reasons.items()) if value not in taken]
    return problems, rest


def drop_items(catalog, ids):
    """Take the items `ids` ("slot/id") out of a catalog, in place: a slot or an item group whose default is one of them
    loses its default."""
    for slot_key, slot in (catalog.get("slots") or {}).items():
        if not isinstance(slot, dict) or not isinstance(slot.get("items"), list):
            continue
        gone = {item.get("id") for item in slot["items"] if isinstance(item, dict) and f"{slot_key}/{item.get('id')}" in ids}
        if not gone:
            continue
        slot["items"] = [item for item in slot["items"] if not (isinstance(item, dict) and item.get("id") in gone)]
        if slot.get("defaultItemId") in gone:
            slot.pop("defaultItemId")
        for group in (slot.get("itemGroups") or {}).values() if isinstance(slot.get("itemGroups"), dict) else ():
            if isinstance(group, dict) and group.get("defaultItemId") in gone:
                group.pop("defaultItemId")


def follow_layers(settings, slots):
    """The accessory settings with the layer of a generated kind (a sparkle, a bubble) put to the item's layer as the catalog
    names it now: 0.54 moved front_bddeco items to bddeco, and the bubbles of a layer that is gone are not drawn. Only for
    an item of one layer; with more the designer picks (the studio flags the item)."""
    keys = {item["id"]: [layer["layerKey"] for layer in item.get("layers", [])] for _, item in _items({"slots": slots})}
    return {item: {kind: {**rule, "layer": keys[item][0]} if isinstance(rule, dict) and "layer" in rule
                   and len(keys.get(item, ())) == 1 else rule for kind, rule in rules.items()}
            for item, rules in settings.items()}


def load_master(master, progress=None, fetch_fn=None, say=None):
    """Load a master catalog into a new version folder and return its name. Nothing is in the list until it is whole:
    check_master, then CATALOGS/.incoming-<id>/ gets master.json, the downloaded assets (progress(done, total)), the
    viewer bundle (then check_whole: nothing missing), the settings copied from the version in use (else from SEED),
    art.json (what each item looks like: catalog_art), the rigged fragments of the items drawn as in the version in use
    (carry_rigged), meta.json (with "diff" when there is a version in use to compare with: see _pending for its
    "pending"), and one rename puts it in.
    Anything that fails removes the folder and is raised again. The version in use is only read, never changed (its
    art is computed, not written, when it has no art.json). say(text) tells the step that follows the assets and takes
    long without a count of its own: the drawings hashed and compared, the fragments copied. An item with an asset that
    was not downloaded or cannot be read (asset_problems) is taken out of its catalog.json and said in meta.json's
    "problems" (the studio's warning beside the version); such an asset outside the items (the base, a group's
    thumbnail) fails the load."""
    check_master(master)
    import build_catalog_viewer  # here, not above: it imports the modules that import this one
    import catalog_art  # (likewise: it imports catalog_scene, which imports catalog_model, which imports this)
    base_url = _base_url()
    catalogs = catalogs_dir()
    catalogs.mkdir(parents=True, exist_ok=True)
    incoming = catalogs / f".incoming-{uuid.uuid4().hex}"
    incoming.mkdir()
    try:
        (incoming / "master.json").write_text(json.dumps(master, ensure_ascii=False), encoding="utf-8")
        downloaded = fetch_catalog.download_catalog(master, incoming, base_url, progress, fetch_fn or default_fetch)
        catalog = downloaded["catalog"]
        problems, rest = asset_problems(master, catalog, incoming, downloaded["failed"], build_catalog_viewer.unreadable)
        if rest:
            raise ValueError(f"아이템이 아닌 에셋(기본 몸·얼굴, 그룹 썸네일 등) {len(rest)}개를 쓸 수 없습니다: "
                             f"{', '.join(rest[:5])}")
        if problems:
            drop_items(catalog, {problem["item"] for problem in problems})
            (incoming / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")
        bundle = build_catalog_viewer.build(incoming, SEED / "fixes.json", None)
        check_whole(incoming, bundle)
        for name in SETTINGS:
            source = settings_path(name)
            if source.is_file():
                shutil.copyfile(source, incoming / name)
            else:
                (incoming / name).write_text("{}", encoding="utf-8")
        moving = incoming / "accessory_parts.json"
        settings = json.loads(moving.read_text(encoding="utf-8"))
        if (followed := follow_layers(settings, catalog["slots"])) != settings:  # (else the file as it was written)
            moving.write_text(json.dumps(followed, ensure_ascii=False, indent=1), encoding="utf-8")
        in_use = active()
        used = in_use if in_use is not None and is_version(in_use) else None
        if say:
            say("그림을 비교하고 모션 조각을 가져오는 중" if used is not None else "그림을 확인하는 중")
        art = catalog_art.art_of(incoming)
        (incoming / catalog_art.ART_FILE).write_text(json.dumps(art, ensure_ascii=False, indent=1), encoding="utf-8")
        name = folder_name(master["version"], {path.name for path in catalogs.iterdir()})
        meta = {
            "version": master["version"], "name": name, "loadedAt": time.time(), "sourceSha": source_sha(master),
            "from": used.name if used is not None else None,
            "items": _items_of(catalog["slots"]),
            "slots": len(master["slots"]),
            "problems": problems,
        }
        try:
            old = catalog_art.cached_art(used) if used is not None else None
        except (OSError, ValueError, KeyError, TypeError):  # a version folder whose drawings cannot be read: no comparison
            old = None
        if old is not None:
            import catalog_rig  # (the store's format: a manifest of an older one is read as empty, nothing to carry)
            carried = catalog_art.carry_rigged(used, incoming, old, art, min_format=catalog_rig.FORMAT)
            changes = catalog_art.diff(old, art)
            meta["diff"] = {"from": used.name, **changes, "carried": carried, "sameBase": old["context"] == art["context"],
                            "pending": _pending(used, art["items"], changes["changed"])}
        (incoming / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        os.rename(incoming, catalogs / name)
    except BaseException:
        shutil.rmtree(incoming, ignore_errors=True)
        raise
    return name


def _print_progress(done, total):
    if done % 50 == 0 or done == total:
        print(f"  {done}/{total}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Load a master catalog into catalogs/<version>/, list the versions, switch.")
    commands = ap.add_subparsers(dest="command", required=True)
    load = commands.add_parser("load", help="download a master catalog json into a folder of its own")
    load.add_argument("master", type=Path, help="master catalog JSON")
    load.add_argument("--use", action="store_true", help="make it the version in use")
    commands.add_parser("list", help="the loaded versions, newest first (* is the one in use)")
    use = commands.add_parser("use", help="make a loaded version the one in use")
    use.add_argument("name")
    args = ap.parse_args(argv)
    try:
        if args.command == "list":
            for v in versions():
                loaded = v.get("loadedAt")
                when = time.strftime("%Y-%m-%d %H:%M", time.localtime(loaded)) if isinstance(loaded, (int, float)) else "-"
                mark = "*" if v["name"] == active_name() else " "
                print(f"{mark} {v['name']}  {when}  slots {v.get('slots', '-')}  items {v.get('items', '-')}")
            return 0
        if args.command == "use":
            check_version(args.name)
            set_current(args.name)
            print(f"in use: {args.name} (restart a running studio to switch it)")
            return 0
        try:
            master = json.loads(args.master.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError(f"{args.master}을 읽을 수 없습니다: {error}") from None
        check_master(master)
        name = find_same(master)
        if name:
            print(f"already loaded as {name}")
        else:
            print(f"catalog {master['version']}: {len(master['slots'])} slots, loading into {catalogs_dir()}")
            name = load_master(master, _print_progress)
            print(f"loaded {name}")
            problems = json.loads((catalogs_dir() / name / "meta.json").read_text(encoding="utf-8"))["problems"]
            if problems:
                print(f"아이템 {len({p['item'] for p in problems})}개를 뺐습니다:")
                for p in problems:
                    print(f"  {p['item']} {p['layer']} {p['asset']}: {p['reason']} ({p['url']})")
        if args.use:
            set_current(name)
            print(f"in use: {name} (restart a running studio to switch it)")
        return 0
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
