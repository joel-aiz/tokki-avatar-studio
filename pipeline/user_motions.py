"""Motions designers made in the studio (모션 만들기): kept on this Mac only, one JSON file each.

user_motions/<name>.json (git-ignored; the folder is AVATAR_USER_MOTIONS_DIR when that is set: a test's):

    {"name", "label", "kind", "motion", "edit", "request", "base", "created", "release"?}

name   u_<a-z 0-9 _>, 3 to 42 characters: never a motion of the code's (the `u_` marks a made one)
label  what the motion tab calls it: not blank, at most LABEL_MAX characters (a Lottie exported carries it)
kind   "동작" or "감정": where the motion tab lists it
motion the Motion as motion_data writes it: every frame is in the file, so the file alone plays
edit, request, base   what made it (the edit layer, what the designer asked, the base motion's name or None)
release true when the designer marked it 릴리즈 (the motion tab's 태깅: set_release): the engine bundle holds it
       (released). Only on a motion that draws no graphic of its own (the engine cannot draw those yet). No key: 테스트,
       which every save makes it (a motion made or changed is to be tried first); an import and a restore keep it.

The code's motions are 릴리즈 unless this Mac marked them 테스트 (태깅): user_motions/.marks/code.json {"test": [name]}
(code_tests, set_code_stage). The folder is not a motion's file, so no listing below reads it.

The graphics a motion draws for itself (motion_graphics) are in "motion" as the Motion keeps them. A file handed in
(import_) must hold them as the maker leaves them, else it is refused: nothing in a file is fixed.

catalog_rig.all_motions() and motion_labels() list these after the code's, which is all the studio's motion tab,
the rigging jobs and the viewer's manifest read. Tests, the full check and run.sh use motions.ALL
(pipeline/motions.py) and never see them (tools/check_all.py and the tests point AVATAR_USER_MOTIONS_DIR at an
empty folder of their own). The engine bundle takes the ones put into the release (released), its references the
ones of tests/fixtures/user_motions alone. A file that cannot be read is skipped with a line on
stderr, never a stop of the studio's motion list.

A motion the designer deletes goes to user_motions/.trash/<name>-<UTC time>.json (trash: the same record, with "trashed"
added) and waits there: restore makes it a motion again (under name_2, name_3, ... when its name is taken by then),
purge removes it for good. The trash is a folder inside the motions' folder that no listing above reads (they look at
the folder's own *.json only), so a trashed motion is not a motion until it is restored. The id of a trashed motion is
its file's name without .json: trash_id is checked against TRASH_ID before any path is made of it.
"""
import dataclasses
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import app_paths
from motion_data import motion_from_data, motion_to_data

USER_MOTIONS_DIR = Path(os.environ.get("AVATAR_USER_MOTIONS_DIR") or app_paths.data_path("user_motions"))
KINDS = ("동작", "감정")
NAME_LENGTH = (3, 42)
NAME = re.compile(r"u_[a-z0-9_]{1,40}")
# a label's characters (the label with its blanks cut off): a Lottie exported carries it in its marker, and the import
# of a marker takes no more (studio_server.IMPORT_LABEL_MAX is this)
LABEL_MAX = 40
# a trashed motion's id: its name, "-", and when it was trashed (UTC %Y%m%dT%H%M%S%f); the name has no "-"
TRASH_ID = re.compile(r"u_[a-z0-9_]{1,40}-\d{8}T\d{12}", re.ASCII)
_TRASH_STAMP = "%Y%m%dT%H%M%S%f"
_NO_SUCH_TRASHED = "휴지통에 그런 모션이 없습니다"
RELEASE_GRAPHICS = "새 그림이 있는 모션은 아직 엔진에 넣을 수 없습니다"
RELEASE_UNREADABLE = "모션 파일을 읽지 못했습니다"
STAGES = ("test", "release")  # 태깅: 테스트, 릴리즈
RELEASE_FPS = 30  # the engine's motions' (engine_bundle.MOTION_FPS: not imported here, it pulls in the whole pipeline)


def __getattr__(attr):
    """TRASH_DIR: user_motions/.trash, the motions' folder as it is now (a test that points USER_MOTIONS_DIR elsewhere
    moves the trash with it: a constant made at import would stay behind)."""
    if attr == "TRASH_DIR":
        return _trash_dir()
    raise AttributeError(f"module {__name__!r} has no attribute {attr!r}")


def _trash_dir():
    return USER_MOTIONS_DIR / ".trash"


def is_user_name(name):
    """Whether a motion's name is a made one's (the code's motions never start with `u_`)."""
    return isinstance(name, str) and NAME.fullmatch(name) is not None


def _check_name(name):
    if not is_user_name(name):
        raise ValueError(f"모션 이름은 u_로 시작하는 영문 소문자·숫자·밑줄 {NAME_LENGTH[0]}~{NAME_LENGTH[1]}자여야 합니다 ({name!r})")
    return name


def _path(name):
    return USER_MOTIONS_DIR / f"{_check_name(name)}.json"


def _check_fields(label, kind, edit, request, base):
    if kind not in KINDS:
        raise ValueError(f"종류는 {' 또는 '.join(KINDS)}이어야 합니다 ({kind!r})")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("표시 이름이 비어 있습니다")
    if len(label.strip()) > LABEL_MAX:
        raise ValueError(f"표시 이름은 {LABEL_MAX}자 이하여야 합니다")
    if not isinstance(edit, dict):
        raise ValueError("편집 층은 객체여야 합니다")
    if not isinstance(request, str):
        raise ValueError("요청은 글이어야 합니다")
    if base is not None and not isinstance(base, str):
        raise ValueError(f"베이스는 모션의 이름(글)이거나 없어야 합니다 ({type(base).__name__})")


def _motion_of(data):
    """The Motion of a record's "motion" (ValueError if that is not a motion)."""
    try:
        return motion_from_data(data["motion"])
    except Exception as e:  # noqa: BLE001 - whatever is wrong with the data, it is one answer
        raise ValueError(f"모션 데이터를 읽을 수 없습니다 ({type(e).__name__}: {e})") from e


def save(name, label, kind, motion, edit, request, base, release=False):
    """Keep a motion as user_motions/<name>.json (replacing the one of that name, which keeps when it was made) and
    give the file's record. base: the name of the motion it was made over, or None. release: whether it is 릴리즈:
    a save is a motion made or changed, 테스트, unless the caller keeps a mark (an import, a restore); never for a
    motion that draws."""
    _check_name(name)
    _check_fields(label, kind, edit, request, base)
    if motion.name != name:
        raise ValueError(f"모션의 이름({motion.name})이 저장할 이름({name})과 다릅니다")
    path = _path(name)
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    before = {}
    try:
        before = json.loads(path.read_text())
        created = before["created"]
    except (OSError, ValueError, KeyError, TypeError):  # not there yet, or not readable: made now
        pass
    record = {"name": name, "label": label.strip(), "kind": kind, "motion": motion_to_data(motion), "edit": edit,
              "request": request, "base": base, "created": created}
    if release is True and not motion.graphics:
        record["release"] = True
    text = _dumps(record)
    _write_atomic(path, text)
    return json.loads(text)


def _dumps(record):
    return json.dumps(record, ensure_ascii=False, indent=1)


def _write_atomic(path, text):
    """text as the file `path` (its folder made when not there): whole or not at all, the studio may be reading."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _read(path, name=None):
    """The record in a file (ValueError naming what is wrong with it). name: the motion's name when it is not the file's
    (a trashed motion's file is named by its id)."""
    name = path.stem if name is None else name
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"읽을 수 없습니다 ({e})") from e
    if not isinstance(data, dict):
        raise ValueError("모션 파일이 아닙니다")
    if data.get("name") != name or not is_user_name(name):
        raise ValueError(f"파일 이름과 모션 이름이 맞지 않거나 u_ 이름이 아닙니다 ({data.get('name')!r})")
    if data.get("kind") not in KINDS or not isinstance(data.get("label"), str) or not data["label"].strip():
        raise ValueError("종류나 표시 이름이 맞지 않습니다")
    if not isinstance(data.get("motion"), dict):
        raise ValueError("모션 데이터가 없습니다")
    return data


def _files():
    return sorted(p for p in USER_MOTIONS_DIR.glob("*.json") if p.is_file())


def load_all():
    """{name: Motion} of the motions in the folder, in the order of their names. A file that cannot be read
    (not JSON, not a motion, named otherwise than its file) is left out, with a line printed naming it."""
    out = {}
    for path in _files():
        try:
            data = _read(path)
            motion = _motion_of(data)
            if motion.name != path.stem:
                raise ValueError(f"모션의 이름({motion.name})이 파일 이름과 다릅니다")
            out[path.stem] = motion
        except ValueError as e:
            # (stderr: catalog_rig.py --store-info prints the manifest's JSON on stdout, which the studio parses)
            print(f"[user_motions] {path.name}을(를) 건너뜁니다: {e}", file=sys.stderr, flush=True)
    return out


def set_release(name, on):
    """Put a motion into the release (on) or take it out, and give the file's record. ValueError: no such motion,
    RELEASE_GRAPHICS for one that draws a graphic of its own put in."""
    path = _path(name)
    if not path.is_file():
        raise ValueError(f"{name}: 그런 모션이 없습니다")
    data = _read(path)
    if on and _motion_of(data).graphics:
        raise ValueError(RELEASE_GRAPHICS)
    data.pop("release", None)
    if on:
        data["release"] = True
    text = _dumps(data)
    _write_atomic(path, text)
    return json.loads(text)


def _code_marks_path():
    return USER_MOTIONS_DIR / ".marks" / "code.json"


def code_tests():
    """The names of the code's motions this Mac marked 테스트 (태깅); every other code motion is 릴리즈. A file that is
    not there or cannot be read marks none (the code's motions stay as they were: all 릴리즈)."""
    try:
        data = json.loads(_code_marks_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    names = data.get("test") if isinstance(data, dict) else None
    return {n for n in names if isinstance(n, str)} if isinstance(names, list) else set()


def set_code_stage(name, stage):
    """Mark a code motion 테스트 ("test") or 릴리즈 ("release") on this Mac. Whether `name` is a motion of the code is
    the caller's to know (this module does not load the code's motions); a made one's name is refused."""
    if not isinstance(name, str) or is_user_name(name):
        raise ValueError(f"코드 모션의 이름이 아닙니다 ({name!r})")
    if stage not in STAGES:
        raise ValueError(f"표시는 {' 또는 '.join(STAGES)}여야 합니다 ({stage!r})")
    tests = code_tests()
    tests.discard(name)
    if stage == "test":
        tests.add(name)
    _write_atomic(_code_marks_path(), _dumps({"test": sorted(tests)}))


def released(folder=None, names=None):
    """({name: Motion}, {name: why left out}) of the motions marked for release (a "release" of true) in `folder`
    (the motions' folder when None), in the order of their names; with `names`, those motions whatever their mark
    (the motion tab's 데이터 내보내기: a motion tried in the engine before it is released; a name with no file is left
    out as unreadable). Left out with why: one that draws a graphic of its own (RELEASE_GRAPHICS), one not at
    RELEASE_FPS, one whose record or motion cannot be read (RELEASE_UNREADABLE: the reason goes on to the package tab,
    so what the file holds stays out of it; the cause is printed on stderr). A file that is no JSON object is not
    known to be marked: not listed."""
    folder = USER_MOTIONS_DIR if folder is None else Path(folder)
    motions, left = {}, {}
    if names is None:
        paths = sorted(p for p in folder.glob("*.json") if p.is_file())
    else:
        paths = [folder / f"{_check_name(n)}.json" for n in sorted(set(names))]
    for path in paths:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if names is not None:
                left[path.stem] = RELEASE_UNREADABLE
            continue
        if not isinstance(raw, dict) or (names is None and raw.get("release") is not True):
            if names is not None:
                left[path.stem] = RELEASE_UNREADABLE
            continue
        try:
            motion = _motion_of(_read(path))
            if motion.name != path.stem:
                raise ValueError(f"모션의 이름({motion.name})이 파일 이름과 다릅니다")
        except ValueError as e:
            print(f"[user_motions] 릴리즈한 {path.name}을(를) 읽지 못해 뺍니다: {e}", file=sys.stderr, flush=True)
            left[path.stem] = RELEASE_UNREADABLE
            continue
        if motion.graphics:
            left[path.stem] = RELEASE_GRAPHICS
        elif motion.fps != RELEASE_FPS:
            left[path.stem] = f"{motion.fps:g} fps (엔진의 모션은 {RELEASE_FPS} fps)"
        else:
            motions[path.stem] = motion
    return motions, left


def release_marks():
    """The names of the motions whose record is marked for release (read from the records, without making the
    motions): what the motion tab shows. Whether the bundle takes each is released's to say."""
    out = set()
    for path in _files():
        try:
            data = _read(path)
        except ValueError:
            continue
        if data.get("release") is True:
            out.add(path.stem)
    return out


def labels():
    """{name: (kind, label)} of the motions in the folder (read from the records, without making the motions)."""
    out = {}
    for path in _files():
        try:
            data = _read(path)
        except ValueError:
            continue  # (load_all says which files it left out)
        out[path.stem] = (data["kind"], data["label"])
    return out


def delete(name):
    path = _path(name)
    try:
        path.unlink()
    except FileNotFoundError:
        raise ValueError(f"{name}: 그런 모션이 없습니다") from None


def export(name):
    """The record of a motion, as a file would hold it: the designer hands it to someone for import_."""
    path = _path(name)
    if not path.is_file():
        raise ValueError(f"{name}: 그런 모션이 없습니다")
    try:
        return _read(path)
    except ValueError as e:
        raise ValueError(f"{name}: {e}") from e


def _free_name(name):
    """name, or name_2, name_3, ... (the first that no file has), within the length a name may have."""
    n, candidate = 1, name
    while _path(candidate).exists():
        n += 1
        suffix = f"_{n}"
        candidate = name[:NAME_LENGTH[1] - len(suffix)] + suffix
    return candidate


def _check_graphics(motion, graphics):
    """ValueError (Korean) unless the file's graphics (`graphics`, as the file has them: None for none) are as the
    maker leaves them, and every track of a graphic's piece in the motion belongs to a graphic it has. A file is not a
    paid answer: nothing is fixed here."""
    import motion_graphics  # (here, not at the top: it pulls in acting, whose recipes file engine_bundle notes after its imports)
    if graphics is not None:
        try:
            motion_graphics.check_defs(graphics)
        except ValueError as e:
            raise ValueError(f"모션의 그림이 맞지 않습니다: {e}") from e
        except Exception as e:  # noqa: BLE001 - whatever is wrong with the data, it is one answer
            raise ValueError(f"모션의 그림을 읽을 수 없습니다 ({type(e).__name__}: {e})") from e
    played = (*motion.bones, *motion.morphs, *motion.opacity, *motion.tints)
    stray = sorted(n for n in played if motion_graphics.GRAPHIC_PART.fullmatch(n)
                   and motion_graphics.graphic_of(n, motion.graphics or []) is None)
    if stray:
        raise ValueError(f"모션의 그림에 없는 조각의 트랙이 있습니다: {', '.join(stray[:3])}")


def check_import(data):
    """The Motion of a record import_ would keep, nothing written; ValueError (Korean) for one it would refuse."""
    if not isinstance(data, dict):
        raise ValueError("가져올 모션 파일이 아닙니다")
    _check_name(data.get("name"))
    _check_fields(data.get("label"), data.get("kind"), data.get("edit", {}), data.get("request", ""), data.get("base"))
    if not isinstance(data.get("motion"), dict):
        raise ValueError("모션 데이터가 없습니다")
    motion = _motion_of(data)
    _check_graphics(motion, data["motion"].get("graphics"))
    return motion


def import_(data):
    """Keep a record that export gave (on this Mac or another) as a motion of its own and give its name: the
    record's name when no motion has it, else name_2, name_3, ... (an import never replaces a motion). The graphics
    of its motion must be clean (motion_graphics.check_defs) and the tracks of a graphic must belong to one it has."""
    motion = check_import(data)
    edit, request, base = data.get("edit", {}), data.get("request", ""), data.get("base")
    name = _free_name(data["name"])
    save(name, data["label"], data["kind"], dataclasses.replace(motion, name=name), edit, request, base,
         release=data.get("release") is True)
    return name


def _trash_path(trash_id):
    """The file of a trashed motion's id; ValueError unless the id is one of the TRASH_ID's form (nothing else is
    ever made a path)."""
    if not isinstance(trash_id, str) or TRASH_ID.fullmatch(trash_id) is None:
        raise ValueError(_NO_SUCH_TRASHED)
    return _trash_dir() / f"{trash_id}.json"


def _trashed_name(trash_id):
    return trash_id.rpartition("-")[0]


def _trash_stamp(trash_id):
    return trash_id.rpartition("-")[2]


def _read_trashed(path):
    """The record in a file of the trash (ValueError naming what is wrong with it)."""
    if TRASH_ID.fullmatch(path.stem) is None:
        raise ValueError("휴지통 파일 이름이 아닙니다")
    data = _read(path, _trashed_name(path.stem))
    if not isinstance(data.get("trashed"), str):
        raise ValueError("지운 때가 없습니다")
    return data


def trash(name):
    """Move a motion to the trash (user_motions/.trash/<name>-<time>.json, its record with "trashed": when) and give the
    id it waits under. The motion is no longer in the list; restore brings it back, purge removes it for good."""
    path = _path(name)
    if not path.is_file():
        raise ValueError(f"{name}: 그런 모션이 없습니다")
    try:
        record = _read(path)
    except ValueError as e:
        raise ValueError(f"{name}: {e}") from e
    now = datetime.now(timezone.utc)
    trash_id = f"{name}-{now.strftime(_TRASH_STAMP)}"
    record["trashed"] = now.isoformat(timespec="seconds")
    _write_atomic(_trash_path(trash_id), _dumps(record))  # (whole in the trash before it leaves the list: never none)
    path.unlink(missing_ok=True)
    return trash_id


def trashed():
    """[{"id", "name", "label", "kind", "trashed"}] of the motions in the trash, the latest trashed first. A file that
    cannot be read is left out, with a line printed naming it."""
    out = []
    for path in sorted(p for p in _trash_dir().glob("*.json") if p.is_file()):
        try:
            data = _read_trashed(path)
        except ValueError as e:
            print(f"[user_motions] 휴지통의 {path.name}을(를) 건너뜁니다: {e}", file=sys.stderr, flush=True)
            continue
        out.append({"id": path.stem, "name": data["name"], "label": data["label"], "kind": data["kind"],
                    "trashed": data["trashed"]})
    return sorted(out, key=lambda t: (_trash_stamp(t["id"]), t["id"]), reverse=True)


def restore(trash_id):
    """Make a trashed motion a motion again and give its name: the one it had when no motion has it now, else name_2,
    name_3, ... (a restore never replaces a motion). The file is as it was before it was trashed."""
    path = _trash_path(trash_id)
    if not path.is_file():
        raise ValueError(_NO_SUCH_TRASHED)
    name = _trashed_name(trash_id)
    try:
        record = _read_trashed(path)
        motion = _motion_of(record)
        if motion.name != name:
            raise ValueError(f"모션의 이름({motion.name})이 모션 이름({name})과 다릅니다")
    except ValueError as e:
        raise ValueError(f"{trash_id}: {e}") from e
    del record["trashed"]
    free = _free_name(name)
    if free != name:
        record["name"] = free
        record["motion"] = motion_to_data(dataclasses.replace(motion, name=free))
    _write_atomic(_path(free), _dumps(record))
    path.unlink(missing_ok=True)
    return free


def purge(trash_id):
    """Remove a trashed motion for good."""
    try:
        _trash_path(trash_id).unlink()
    except FileNotFoundError:
        raise ValueError(_NO_SUCH_TRASHED) from None


def dir_mtime():
    """When the folder's motions last changed (0.0: no folder): the newest time of the folder and its files. The
    folder's own moves with a file made, replaced or removed. The studio server reads its motions again then."""
    newest = 0.0
    for path in (USER_MOTIONS_DIR, *USER_MOTIONS_DIR.glob("*.json")):
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:  # (gone while we look)
            pass
    return newest
