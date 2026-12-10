"""Lottie 다시 가져오기: a motion Lottie the studio exported, edited in After Effects and handed back, read into a motion.

The studio's Lottie is the motion's tracks drawn on an avatar's items (fragments.compose_layers: every item has its own
copy of the bones). What the designer edited is found by comparing with the original: the same avatar's pieces composed
again (catalog_rig.compose) when the marker names the avatar and its pieces are still the same, else the marker's
motion itself (the bones alone). What differs is read from its keys (no AI); what does not stays as it was; what cannot
be read is said, never dropped in silence. Nothing here knows the server or the files.

Every message is a fixed Korean sentence: what the file holds (but the names of the studio's own bones and parts) is
never in it."""
import math

from motion_data import VALUE_MAX, EASE_Y_MAX
from rig_model import LINEAR, Track

MAX_KEYS = 2000          # keys of one property (the studio's longest motion has well under 200)
NOTE_EASE_DIMS = "차원별 이징을 하나로 맞춤"
NOTE_SPATIAL = "위치 곡선은 직선으로 읽음"


class Unreadable(ValueError):
    """A Lottie (or a part of it) that cannot be read: its message a fixed Korean sentence."""


def _note(notes, text):
    if text not in notes:
        notes.append(text)


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and abs(x) <= VALUE_MAX


def _value(v, dims):
    """A key's value as a track keeps it: a number (dims 1) or [x, y] (dims 2, of Lottie's [x, y, z])."""
    if _number(v):
        v = [v]
    if not isinstance(v, list) or len(v) < dims or not all(_number(x) for x in v[:dims]):
        raise Unreadable("키의 값이 숫자가 아닙니다")
    return v[0] if dims == 1 else [v[0], v[1]]


def _first(handle, axis, notes):
    """The handle's x or y: a number, or one per dimension (the first, said once when they differ)."""
    v = handle.get(axis) if isinstance(handle, dict) else None
    if _number(v):
        return v
    if not isinstance(v, list) or not v or not all(_number(x) for x in v):
        raise Unreadable("키의 이징이 맞지 않습니다")
    if any(abs(x - v[0]) > 1e-9 for x in v):
        _note(notes, NOTE_EASE_DIMS)
    return v[0]


def _ease(key, notes):
    x1, y1 = _first(key.get("o"), "x", notes), _first(key.get("o"), "y", notes)
    x2, y2 = _first(key.get("i"), "x", notes), _first(key.get("i"), "y", notes)
    if abs(y1) > EASE_Y_MAX or abs(y2) > EASE_Y_MAX:
        raise Unreadable("키의 이징이 맞지 않습니다")
    return (min(max(x1, 0.0), 1.0), y1, min(max(x2, 0.0), 1.0), y2)


def read_prop(prop, dims, notes):
    """A Lottie property as a track keeps it: its value ({"a": 0}) or a Track ({"a": 1}). dims 1 (a rotation, an
    opacity) or 2 (a position or a scale, of Lottie's three numbers). After Effects writes what the studio does not:
    eases of one number or one per dimension (the first, NOTE_EASE_DIMS), holds ("h": 1: the value until the frame
    before the next key), spatial tangents ("to"/"ti": dropped, NOTE_SPATIAL), and an old file's last key without
    "s" (the previous key's "e"). Unreadable for keys out of order, before 0, not numbers or over MAX_KEYS."""
    if not isinstance(prop, dict) or prop.get("a") not in (0, 1) or isinstance(prop.get("a"), bool):
        raise Unreadable("속성의 모양이 맞지 않습니다")
    if prop["a"] == 0:
        return _value(prop.get("k"), dims)
    keys = prop.get("k")
    if not isinstance(keys, list) or not keys or len(keys) > MAX_KEYS or not all(isinstance(k, dict) for k in keys):
        raise Unreadable("키의 모양이 맞지 않습니다")
    times, values = [], []
    for n, k in enumerate(keys):
        t = k.get("t")
        if not _number(t) or t < 0 or (times and t <= times[-1]):
            raise Unreadable("키의 시각이 맞지 않습니다")
        if "s" in k:
            v = k["s"]
        elif n == len(keys) - 1 and n > 0 and "e" in keys[n - 1]:
            v = keys[n - 1]["e"]
        else:
            raise Unreadable("키의 값이 없습니다")
        times.append(t)
        values.append(_value(v, dims))
        if dims == 2 and any(_number(x) and abs(x) > 1e-9 for h in ("to", "ti")
                             for x in (k.get(h) if isinstance(k.get(h), list) else [])):
            _note(notes, NOTE_SPATIAL)
    out_keys, eases = [(times[0], values[0])], []
    for n in range(len(keys) - 1):
        t1, v0, v1 = times[n + 1], values[n], values[n + 1]
        if keys[n].get("h") == 1:   # (a hold: the value till the frame before the next key, then the next)
            if t1 - times[n] > 1:
                out_keys.append((t1 - 1, v0))
                eases.append(LINEAR)
            out_keys.append((t1, v1))
            eases.append(LINEAR)
            continue
        out_keys.append((t1, v1))
        eases.append(_ease(keys[n], notes))
    if len(out_keys) == 1:
        return Track(out_keys, [])
    return Track(out_keys, eases)
