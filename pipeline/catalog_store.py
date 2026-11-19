"""Which catalog version folder is in use and where its files are. Every module reads its catalog's paths here, none keeps
a fixed catalog/ path of its own.

Each version a designer loaded lives in CATALOGS/<name>/ (catalog.json, viewer-data.js, assets/, meta.json, its own
settings and its own work: rigged/, check_runs/ ...). CATALOGS/current names the one in use (a line of text; set_current
writes it); AVATAR_CATALOG_DIR over it points at any folder (the tests, a tool run on one catalog). What is in use is read
on every call, never kept: a switch is seen by the next call.

A folder with a meta.json is a version folder and holds its own settings and work. A plain folder (AVATAR_CATALOG_DIR on
a folder without one) keeps them where they were before versions: SEED (the git catalog/) for the settings and the
legacy path each caller gives for the work.
"""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "catalog"  # what git keeps: the settings a version folder starts from, the viewer's scripts
SETTINGS = ("accessory_parts.json", "hair_motion.json")  # what a version folder keeps of the designers' settings
WORK = ("rigged", "check_runs", "check_cache", "check_kept", "check_store")  # what a version folder keeps of the work
NAME_LENGTH = 32
RESERVED = ("current",)  # names in CATALOGS that are not version folders: the pointer file's
NO_CATALOG = "카탈로그를 먼저 불러오세요"


class NoCatalog(ValueError):
    """No catalog is loaded: the studio shows its load screen, the APIs that need one answer 409."""

    def __init__(self, message=NO_CATALOG):
        super().__init__(message)


def catalogs_dir():
    return Path(os.environ.get("AVATAR_CATALOGS_DIR") or ROOT / "catalogs")


def __getattr__(name):  # CATALOGS is read like a constant but follows AVATAR_CATALOGS_DIR as it is now
    if name == "CATALOGS":
        return catalogs_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def active():
    """The folder in use: AVATAR_CATALOG_DIR, else the folder CATALOGS/current names (when it is there), else None."""
    env = os.environ.get("AVATAR_CATALOG_DIR")
    if env:
        return Path(env)
    try:
        name = (catalogs_dir() / "current").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not name or name in (".", "..") or Path(name).name != name:  # one folder's name, never a path out of CATALOGS
        return None
    folder = catalogs_dir() / name
    return folder if folder.is_dir() else None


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


def folder_name(version, taken):
    """The folder a catalog version is loaded into: its letters, digits and . _ - (the rest become _) up to NAME_LENGTH,
    no leading dot (not . or .. or a hidden folder), -2, -3 ... when taken or reserved (current, in any case: the
    pointer file's name, and a Mac's folders do not tell Current from current)."""
    base = re.sub(r"[^A-Za-z0-9._-]", "_", version)[:NAME_LENGTH].lstrip(".") or "catalog"
    name, number = base, 1
    while name in taken or name.lower() in RESERVED:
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
