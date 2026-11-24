"""Where the studio writes. One place decides it, every module that writes under the repository root asks here.

AVATAR_DATA_DIR (the Mac app's data folder, ~ expanded) is the root of everything the studio writes: catalogs/, build/,
user_motions/, sets/, .env.local, and the settings it saves (catalog/motion_types.json). Without it the root is the
repository (ROOT), so the studio started from a checkout writes where it always did. The variable is read on every call,
never kept: a module keeps the path it got as it was imported, as before.

A folder that has a variable of its own (AVATAR_CATALOGS_DIR, AVATAR_SETS_DIR, AVATAR_USER_MOTIONS_DIR,
AVATAR_OUTPUT_DIR, ...) keeps using it first; the callers write `Path(os.environ.get("<variable>") or data_path(...))`.
What the studio only reads (pipeline/, catalog/'s pages and settings in git) stays at ROOT.

Standard library only: every module of pipeline/ and tools/ may import it.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # the repository (or the app's copy of its sources)
DATA_DIR = "AVATAR_DATA_DIR"


def in_app_data():
    """True when AVATAR_DATA_DIR is given (the app): what the studio writes is not in the repository then."""
    return bool(os.environ.get(DATA_DIR))


def data_root():
    """The root of what the studio writes: AVATAR_DATA_DIR (~ expanded) when it is given, else the repository."""
    given = os.environ.get(DATA_DIR)
    return Path(given).expanduser() if given else ROOT


def data_path(*parts):
    """A path under data_root()."""
    return data_root().joinpath(*parts)


def writable_setting(rel):
    """(the file to read, the file to write) of a setting the studio saves: `rel` is its path in the repository
    ("catalog/motion_types.json"). It is written to data_path(rel); it is read from there when it is there, else from
    the repository's (the start setting git keeps: a setting never saved follows the sources it came with). With the
    repository as the data root both are the git file."""
    write = data_path(rel)
    return (write if write.exists() else ROOT / rel), write
