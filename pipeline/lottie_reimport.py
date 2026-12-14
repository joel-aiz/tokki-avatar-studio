"""Lottie 다시 가져오기: a motion Lottie the studio exported, edited in After Effects and handed back, read into a motion.

The studio's Lottie is the motion's tracks drawn on an avatar's items (fragments.compose_layers: every item has its own
copy of the bones). What the designer edited is found by comparing with the original: the same avatar's pieces composed
again (catalog_rig.compose) when the marker names the avatar and its pieces are still the same, else the marker's
motion itself (the bones alone). What differs is read from its keys (no AI); what does not stays as it was; what cannot
be read is said, never dropped in silence. Nothing here knows the server or the files.

Every message is a fixed Korean sentence: what the file holds (but the names of the studio's own bones and parts) is
never in it."""
import dataclasses
import math
import re
from dataclasses import dataclass, field

from motion_data import BONE_TRACKS, PART_NAME, VALUE_MAX, EASE_Y_MAX
import numpy as np

import joint_rules
import motion_style
import motion_types
from export_lottie import track_prop
from motion_data import check_motion_data, motion_to_data
from rig_model import EASE_IN_OUT, Motion
from rig_model import LINEAR, BoneMotion, Track, hex_rgb, tint_keys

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


# ---------------------------------------------------------------- the bones' copies
BONE_LAYER = re.compile(r"bone:(.+)")
NOT_MOTION_BONE = re.compile(r"acc_.*|.+_(mid|tip)|g_.+_\d+")   # accessories', hair's, a graphic's piece's
REST = {"translate": [0, 0], "rotate": 0, "scale": [100, 100]}
VALUE_TOL = 2e-3   # px, degrees, % (After Effects writes three decimals)
EASE_TOL = 2e-3


def _channel(value_or_track, rest):
    """A channel as a BoneMotion keeps it: None at rest, a one-key Track for a constant pose, else the Track."""
    if isinstance(value_or_track, Track):
        return value_or_track
    if _close(value_or_track, rest):
        return None
    return Track([(0, value_or_track)], [])


def _close(a, b, tol=VALUE_TOL):
    a = a if isinstance(a, list) else [a]
    b = b if isinstance(b, list) else [b]
    return len(a) == len(b) and all(abs(x - y) <= tol for x, y in zip(a, b))


def _minus(prop, anchor):
    """The position property less the anchor (pivot): the translate of export's p = pivot + translate."""
    def less(v):
        return [v[0] - anchor[0], v[1] - anchor[1]]
    if isinstance(prop, Track):
        return Track([(t, less(v)) for t, v in prop.keys], list(prop.eases))
    return less(prop)


def bone_copies(lottie, notes):
    """{bone: [BoneMotion, ...]}: each null layer named bone:<PART_NAME> (every item's copy, in the layers' order) as
    the motion it plays: translate = position - anchor, rotate, scale. A copy whose anchor moves or whose position is
    split in x and y is left out (said once a bone). Unreadable for a property that is none."""
    out = {}
    for layer in lottie.get("layers") or []:
        if not isinstance(layer, dict) or layer.get("ty") != 3 or not isinstance(layer.get("nm"), str):
            continue
        m = BONE_LAYER.fullmatch(layer["nm"])
        if not m or not PART_NAME.fullmatch(m.group(1)):
            continue
        bone, ks = m.group(1), layer.get("ks")
        copies = out.setdefault(bone, [])
        if not isinstance(ks, dict):
            raise Unreadable("뼈 레이어의 모양이 맞지 않습니다")
        anchor, position = ks.get("a", {"a": 0, "k": [0, 0, 0]}), ks.get("p", {"a": 0, "k": [0, 0, 0]})
        if not isinstance(anchor, dict) or anchor.get("a") != 0 or not isinstance(position, dict) \
                or position.get("s") is True:
            _note(notes, f"{bone}: 기준점이 움직이거나 위치를 x·y로 나눈 사본은 읽지 않았습니다")
            continue
        a = read_prop(anchor, 2, notes)
        bm = BoneMotion(
            translate=_channel(_minus(read_prop(position, 2, notes), a), REST["translate"]),
            rotate=_channel(read_prop(ks.get("r", {"a": 0, "k": 0}), 1, notes), REST["rotate"]),
            scale=_channel(read_prop(ks.get("s", {"a": 0, "k": [100, 100, 100]}), 2, notes), REST["scale"]))
        copies.append(bm)
    return out


def _linear(e):
    """A cubic ease whose handles lie on the diagonal is the straight line, whatever numbers it is written with
    (the studio writes (0, 0, 1, 1), After Effects 0.167 / 0.833)."""
    return abs(e[0] - e[1]) <= EASE_TOL and abs(e[2] - e[3]) <= EASE_TOL


def same_ease(ea, eb, flat=False):
    """Do two eases of one stretch play the same? Any ease of a stretch whose two ends are the same value does."""
    if flat:
        return True
    number = lambda e: e is not None and all(isinstance(v, (int, float)) for v in e)  # noqa: E731
    if not number(ea) or not number(eb):
        return ea == eb
    return (_linear(ea) and _linear(eb)) or all(abs(x - y) <= EASE_TOL for x, y in zip(ea, eb))


def same_channel(a, b):
    """Do two channels (None, or Tracks) play the same, to After Effects' rounding? A one-key Track is its value."""
    if a is None or b is None:
        other = b if a is None else a
        return other is None or (len(other.keys) == 1 and _close(other.keys[0][1], _rest_like(other.keys[0][1])))
    if len(a.keys) != len(b.keys):
        return False
    return all(abs(ta - tb) <= 1e-6 and _close(va, vb) for (ta, va), (tb, vb) in zip(a.keys, b.keys)) \
        and all(same_ease(ea, eb, _close(a.keys[i][1], a.keys[i + 1][1]))
                for i, (ea, eb) in enumerate(zip(a.eases, b.eases)))


def _rest_like(v):
    return [0, 0] if isinstance(v, list) else 0


def _same_bone(a, b):
    return all(same_channel(_rested(getattr(a, k), k), _rested(getattr(b, k), k)) for k in BONE_TRACKS)


def _rested(track, kind):
    """A channel as a Lottie can carry it, for comparing: a constant one its value as one key (export writes it so),
    and at rest None (a scale at 100 % is no scale)."""
    if track is not None and len(track.keys) > 1 and track.is_constant():
        track = Track([(0, track.keys[0][1])], [])
    if track is not None and len(track.keys) == 1 and _close(track.keys[0][1], REST[kind]):
        return None
    return track


def decide_bones(copies, references, motion_type="human", strict=True):
    """(bones {bone: {kind: Track or None}}: the channels edited, skipped [str], notes [str]) of the bones' copies.
    references: {bone: [(motion type, BoneMotion)]} what an untouched copy plays (the first is what the avatar
    plays; an older file's has the human motion and every type's version, motion_type None). A copy that is none of
    them is edited. Edited copies alike: theirs, for every item (said when not every copy was edited); unlike: left.
    An accessory's, hair's or graphic's bone (NOT_MOTION_BONE) edited is left, and so is a bone the motion type moves
    its own way (the human motion cannot be told from it), and with `strict` a bone the original does not have."""
    bones, skipped, notes = {}, [], []
    for bone, found in copies.items():
        refs = references.get(bone) or [("human", BoneMotion())]
        edited = [c for c in found if not any(_same_bone(c, r) for _, r in refs)]
        if not edited:
            continue
        if strict and bone not in references:
            skipped.append(f"{bone}: 원래 없는 뼈라 읽지 않았습니다")
            continue
        if NOT_MOTION_BONE.fullmatch(bone):
            skipped.append(f"{bone}: 보조 모션·헤어·그림의 뼈라 반영하지 않았습니다")
            continue
        human = next((r for t, r in refs if t == "human"), refs[0][1])
        typed = any(not _same_bone(r, human) for t, r in refs if t != "human")
        if typed and motion_type is None:
            skipped.append(f"{bone}: 모션 타입마다 다른 뼈라 조합 정보가 없는 파일에서는 읽지 않았습니다")
            continue
        if typed and motion_type != "human":
            skipped.append(f"{bone}: 모션 타입 {motion_type}으로 내보낸 파일이라 읽지 않았습니다")
            continue
        if any(not _same_bone(c, edited[0]) for c in edited[1:]):
            skipped.append(f"{bone}: 아이템마다 다르게 고쳐져 가져오지 않았습니다")
            continue
        got = edited[0]
        bones[bone] = {k: _rested(getattr(got, k), k) for k in BONE_TRACKS
                       if not same_channel(_rested(getattr(got, k), k), _rested(getattr(human, k), k))}
        if len(edited) < len(found):
            notes.append(f"{bone}: 사본 {len(found)}개 중 {len(edited)}개만 고쳐져 모든 아이템에 맞췄습니다")
    return bones, skipped, notes


# ---------------------------------------------------------------- the parts' layers
SHAPE_PROPS = {"sh": ("ks",), "fl": ("c", "o"), "st": ("c", "o", "w"), "tr": ("p", "a", "s", "r", "o"),
               "gf": ("o", "s", "e", "g"), "gs": ("o", "s", "e", "g", "w")}
LAYER_PLACE = {"p": [0, 0, 0], "a": [0, 0, 0], "s": [100, 100, 100], "r": 0}


@dataclass
class PartDiff:
    opacity: dict = field(default_factory=dict)       # opacity track name -> Track (0..100)
    tint_layers: dict = field(default_factory=dict)   # layer name -> (original layer, edited layer): a fill's colour
    morph_layers: dict = field(default_factory=dict)  # part name -> edited layer: a face shape redrawn
    skipped: list = field(default_factory=list)
    notes: list = field(default_factory=list)


def _close_json(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= VALUE_TOL
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_close_json(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(_close_json(a[k], b[k]) for k in a)
    return a == b


def _handle(h):
    """A key's ease handle as numbers [x, y], whether written as one number or one per dimension."""
    if not isinstance(h, dict):
        return None
    out = []
    for axis in ("x", "y"):
        v = h.get(axis)
        out.append(v[0] if isinstance(v, list) and v else v)
    return out


def same_prop(a, b, default=None):
    """Do two Lottie properties play the same (to After Effects' rounding and its ways of writing eases)?"""
    a = a if a is not None else ({"a": 0, "k": default} if default is not None else None)
    b = b if b is not None else ({"a": 0, "k": default} if default is not None else None)
    if not isinstance(a, dict) or not isinstance(b, dict):
        return a == b
    if a.get("a", 0) != b.get("a", 0):
        return False
    if a.get("a", 0) == 0:
        return _close_json(a.get("k"), b.get("k"))
    ka, kb = a.get("k"), b.get("k")
    if not isinstance(ka, list) or not isinstance(kb, list) or len(ka) != len(kb):
        return False
    for n, (x, y) in enumerate(zip(ka, kb)):
        if not isinstance(x, dict) or not isinstance(y, dict):
            return False
        if not _close_json(x.get("t"), y.get("t")) or not _close_json(x.get("s"), y.get("s")) \
                or (x.get("h") == 1) != (y.get("h") == 1):
            return False
        if x.get("h") == 1 or n + 1 == len(ka):
            continue
        ends = (x.get("s"), ka[n + 1].get("s") if isinstance(ka[n + 1], dict) else None)
        flat = ends[1] is not None and _close_json(ends[0], ends[1])
        if not same_ease(_ease_of(x), _ease_of(y), flat):
            return False
    return True


def _ease_of(key):
    o, i = _handle(key.get("o")), _handle(key.get("i"))
    if o is None and i is None:
        return None
    o, i = o or [None, None], i or [None, None]
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in o + i):
        return (repr(o), repr(i))
    return (o[0], o[1], i[0], i[1])


def _shape_items(items):
    return [it for it in items or [] if isinstance(it, dict) and it.get("ty") in (*SHAPE_PROPS, "gr")]


def _shape_diff(a, b, out):
    """Collect into `out` the kinds of shape items that differ ("sh", "fill" for a fill's colour, "other");
    False when the two trees do not have the same structure."""
    a, b = _shape_items(a), _shape_items(b)
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x.get("ty") != y.get("ty"):
            return False
        if x["ty"] == "gr":
            if not _shape_diff(x.get("it"), y.get("it"), out):
                return False
            continue
        for prop in SHAPE_PROPS[x["ty"]]:
            if not same_prop(x.get(prop), y.get(prop)):
                out.add("sh" if x["ty"] == "sh" else "fill" if (x["ty"], prop) == ("fl", "c") else "other")
    return True


def _keyed_layers(lottie):
    """{(name, parent bone, n): layer} of the layers that are not bones: n counts the layers of the same name under a
    bone of the same name, in their order (After Effects may number them anew: their "ind" is not looked at)."""
    layers = [l for l in lottie.get("layers") or [] if isinstance(l, dict)]
    bone_of = {l.get("ind"): l.get("nm") for l in layers if l.get("ty") == 3}
    out, seen = {}, {}
    for layer in layers:
        if layer.get("ty") == 3 or not isinstance(layer.get("nm"), str):
            continue
        base = (layer["nm"], bone_of.get(layer.get("parent")))
        n = seen.get(base, 0)
        seen[base] = n + 1
        out[(*base, n)] = layer
    return out


def _rig_of(rigs, part):
    return next((r for r in rigs if any(p.get("name") == part for p in r.parts)), None)


def diff_parts(original, imported, motion, rigs):
    """What differs in the layers that are not bones (PartDiff). original: the Lottie composed again for the avatar the
    marker names; motion: the marker's motion; rigs: the avatar's items' rigs. A part's opacity is read where the
    original's is the motion's (not a fade); a redrawn face shape (a part with morph targets, not one that follows
    another) goes to fit_morph; a fill's colour to fit_tint; anything else edited is said and left."""
    out = PartDiff()
    old, new = _keyed_layers(original), _keyed_layers(imported)
    added = [k for k in new if k not in old]
    gone = [k for k in old if k not in new]
    if added:
        out.skipped.append(f"새 그림 레이어는 다음 단계(그림 가져오기)에서 받습니다 ({len(added)}개)")
    if gone:
        out.notes.append(f"빠진 레이어 {len(gone)}개는 원래대로 둡니다")
    for key, layer in new.items():
        if key not in old:
            continue
        before, nm = old[key], key[0]
        shown = nm if PART_NAME.fullmatch(nm) else "레이어"
        ks_a, ks_b = before.get("ks") or {}, layer.get("ks") or {}
        if not isinstance(ks_b, dict):
            raise Unreadable("레이어의 모양이 맞지 않습니다")
        if any(not same_prop(ks_a.get(k), ks_b.get(k), d) for k, d in LAYER_PLACE.items()):
            out.skipped.append(f"{shown}: 레이어 자체의 위치·회전·크기는 반영하지 않았습니다 (뼈를 고쳐 주세요)")
        rig = _rig_of(rigs, nm)
        if not same_prop(ks_a.get("o"), ks_b.get("o"), 100):
            owned = rig is not None and nm not in rig.fixed_opacity and same_prop(
                ks_a.get("o"), track_prop(rig.opacity(motion, nm), 1, lambda v: [v], 100), 100)
            if owned:
                alias = rig.opacity_alias.get(nm)
                track = read_prop(ks_b.get("o"), 1, out.notes)
                track = track if isinstance(track, Track) else Track([(0, track)], [])
                out.opacity[alias if alias in motion.opacity else nm] = track
            else:
                out.skipped.append(f"{shown}: 흐림이 걸린 레이어의 불투명도라 반영하지 않았습니다")
        kinds = set()
        if not _shape_diff(before.get("shapes"), layer.get("shapes"), kinds):
            out.skipped.append(f"{shown}: 모양의 구조가 바뀌어 반영하지 않았습니다")
            continue
        if "sh" in kinds:
            morphing = rig is not None and nm in rig.morph_targets and nm not in rig.morph_follow
            if morphing:
                out.morph_layers[nm] = layer
            else:
                out.skipped.append(f"{shown}: 뼈에서 다시 계산되거나 움직이지 않는 모양이라 반영하지 않았습니다")
        if "fill" in kinds:
            out.tint_layers[nm] = (before, layer)
        if "other" in kinds:
            out.skipped.append(f"{shown}: 선·채움 투명도·그룹 속성을 고친 것은 반영하지 않았습니다")
    return out


# ---------------------------------------------------------------- face shapes and colours
MORPH_WARN_PX = 1.5     # a fitted face shape further than this (the mean of its points, px) is said (seen and tuned)
TINT_OFF_LINE = 0.02    # a colour this far (0..1 RGB) from the line between a role's colour and its tint is no tint
PATH_GROUP = re.compile(r".*_path(\d+)(#.*)?")
PATH_SUB = re.compile(r".*_sub(\d+)")


def _key_track(prop, notes):
    """A Track of the key indexes of an animated property (its times, eases and holds, read_prop's way): the value of
    each key says which of the property's keys it shows."""
    keys = [{**{k: v for k, v in key.items() if k in ("t", "o", "i", "h")}, "s": [n]}
            for n, key in enumerate(prop["k"]) if isinstance(key, dict)]
    return read_prop({"a": 1, "k": keys}, 1, notes)


def _points(path):
    """(N, 3, 2) of a Lottie path {"v", "i", "o"} (points, in and out handles relative to them)."""
    try:
        v, i, o = (np.asarray(path[k], float) for k in ("v", "i", "o"))
    except (KeyError, TypeError, ValueError):
        raise Unreadable("경로의 모양이 맞지 않습니다") from None
    if v.ndim != 2 or v.shape[1] != 2 or i.shape != v.shape or o.shape != v.shape or not np.isfinite(v).all() \
            or not np.isfinite(i).all() or not np.isfinite(o).all():
        raise Unreadable("경로의 모양이 맞지 않습니다")
    return np.stack([v, v + i, v + o], axis=1)


def _paths_of(layer):
    """{(path index, subpath index): sh property} of a face part's layer (morph_groups' names)."""
    out = {}

    def walk(items, idx):
        for it in items or []:
            if not isinstance(it, dict):
                continue
            if it.get("ty") == "gr":
                m = PATH_GROUP.fullmatch(str(it.get("nm", "")))
                walk(it.get("it"), int(m.group(1)) if m else idx)
            elif it.get("ty") == "sh":
                m = PATH_SUB.fullmatch(str(it.get("nm", "")))
                if idx is None or not m:
                    raise Unreadable("경로의 이름이 맞지 않습니다")
                out[(idx, int(m.group(1)))] = it.get("ks")
    walk(layer.get("shapes"), None)
    return out


FIT_DONE_PX = 0.05   # a blend this near every key's drawing needs no more targets
FIT_GAIN_PX = 0.02   # a target that brings the blend no nearer than this is not taken


def _blend(columns, picked, drawn):
    """([weights of every target per key], worst) of the blend of the `picked` targets nearest each key's drawing
    (least squares, kept in 0..1); worst: the largest mean distance (px) of a key's points from it."""
    weights, worst = [], 0.0
    for b in drawn:
        w = np.zeros(columns.shape[1])
        if picked:
            w[picked] = np.clip(np.linalg.lstsq(columns[:, picked], b, rcond=None)[0], 0.0, 1.0)
        miss = (columns @ w - b).reshape(-1, 3, 2)[:, 0]
        worst = max(worst, float(np.linalg.norm(miss, axis=1).mean()))
        weights.append(w)
    return weights, worst


def fit_morph(rig, part, layer, notes):
    """({target: Track of weight 0..1}, worst, problem or None) of a face part's layer redrawn: each key's shape as the
    nearest blend of the part's shapes (its rest and morph targets: least squares, kept in 0..1), only the targets it
    uses; worst: the largest mean distance (px) of a key's points from their blend. problem: a sentence when the
    layer's paths are not the part's (another number of points, keys at other times)."""
    targets = rig.morph_targets[part]
    rest = next(iter(targets.values()))[0]
    paths = _paths_of(layer)
    want = {(i, j) for i, rp in enumerate(rest) for j in range(len(rp))}
    if set(paths) != want:
        return {}, 0.0, f"{part}: 경로 구성이 달라 얼굴 모양을 읽지 못했습니다"
    animated = [ks for ks in paths.values() if isinstance(ks, dict) and ks.get("a") == 1]
    if animated:
        times = [k.get("t") for k in animated[0].get("k") or []]
        if any([k.get("t") for k in ks.get("k") or []] != times for ks in animated):
            return {}, 0.0, f"{part}: 키 시각이 서로 달라 얼굴 모양을 읽지 못했습니다"
        index = _key_track(animated[0], notes)
    else:
        index = Track([(0, 0)], [])
    count = len(animated[0]["k"]) if animated else 1
    shapes = []
    for n in range(count):
        shape = {}
        for key, ks in paths.items():
            if not isinstance(ks, dict):
                raise Unreadable("경로의 모양이 맞지 않습니다")
            value = (ks["k"][n].get("s") or [None])[0] if ks.get("a") == 1 else ks.get("k")
            pts = _points(value)
            if pts.shape != rest[key[0]][key[1]].shape:
                return {}, 0.0, f"{part}: 점 개수가 달라 얼굴 모양을 읽지 못했습니다"
            shape[key] = pts
        shapes.append(shape)
    names = list(targets)
    order = sorted(want)
    base = np.concatenate([rest[i][j].ravel() for i, j in order])
    columns = np.stack([np.concatenate([(targets[nm][1][i][j] - rest[i][j]).ravel() for i, j in order])
                        for nm in names], axis=1)
    drawn = [np.concatenate([shape[k].ravel() for k in order]) - base for shape in shapes]
    picked, (weights, worst) = [], _blend(columns, [], drawn)
    while worst > FIT_DONE_PX and len(picked) < len(names):   # (the fewest targets: a face's targets overlap,
        tries = [(_blend(columns, picked + [c], drawn), c) for c in range(len(names)) if c not in picked]
        (got, c) = min(tries, key=lambda x: x[0][1])               # smile is smile_L and smile_R)
        if worst - got[1] < FIT_GAIN_PX:
            break
        picked.append(c)
        weights, worst = got
    tracks = {}
    for c, nm in enumerate(names):
        keys = [(t, round(float(weights[int(n)][c]), 4)) for t, n in index.keys]
        if any(abs(v) > 1e-3 for _, v in keys):
            tracks[nm] = Track(keys, list(index.eases))
    return tracks, worst, None


def _fills(layer):
    out = []

    def walk(items):
        for it in items or []:
            if isinstance(it, dict) and it.get("ty") == "gr":
                walk(it.get("it"))
            elif isinstance(it, dict) and it.get("ty") == "fl":
                out.append(it.get("c"))
    walk(layer.get("shapes") if isinstance(layer, dict) and "shapes" in layer else [])
    return out


def _colors(prop, notes):
    """(Track of key indexes, [rgb per key]) of a fill's colour property."""
    if not isinstance(prop, dict):
        raise Unreadable("채움 색의 모양이 맞지 않습니다")
    keys = prop.get("k") if prop.get("a") == 1 else [{"t": 0, "s": prop.get("k")}]
    colors = []
    for k in keys if isinstance(keys, list) else []:
        c = k.get("s") if isinstance(k, dict) else None
        if not isinstance(c, list) or len(c) < 3 or not all(_number(x) for x in c[:3]):
            raise Unreadable("채움 색의 모양이 맞지 않습니다")
        colors.append(np.asarray(c[:3], float))
    if not colors:
        raise Unreadable("채움 색의 모양이 맞지 않습니다")
    index = _key_track(prop, notes) if prop.get("a") == 1 else Track([(0, 0)], [])
    return index, colors


def fit_tint(source_hex, tint_hex, fill, notes, shift=None):
    """The tint's Track of amount 0..1 that a fill's colour keys play (each key's colour on the line from the role's
    colour to the tint), or None when a key is off that line (TINT_OFF_LINE). fill: the colour property, or a layer
    (its first fill)."""
    if isinstance(fill, dict) and "shapes" in fill:
        fill = next((c for c in _fills(fill) if isinstance(c, dict) and c.get("a") == 1), (_fills(fill) or [None])[0])
    index, colors = _colors(fill, notes)
    src, dst = hex_rgb(source_hex), hex_rgb(tint_hex)
    if shift is not None:   # (the avatar's palette moved every key by the same difference: catalog_rig.recolor_shapes)
        src, dst = src + shift, dst + shift
    line = dst - src
    amounts = []
    for c in colors:
        a = float(np.dot(c - src, line) / max(float(np.dot(line, line)), 1e-12))
        if np.linalg.norm(c - (src + a * line)) > TINT_OFF_LINE:
            return None
        amounts.append(round(min(max(a, 0.0), 1.0), 4))
    return Track([(t, amounts[int(n)]) for t, n in index.keys], list(index.eases))


def tint_of(motion, rigs, nm, original, edited, notes):
    """(role, (tint hex, Track), problem or None) of a layer whose fill colour was edited: the role is the tint whose
    keys the original's fill plays (rig.color_roles' colour toward the motion's tint); a fill the motion did not tint
    is a problem (said and left)."""
    shown = nm if PART_NAME.fullmatch(nm) else "레이어"
    before, after = _fills(original), _fills(edited)
    pair = next(((a, b) for a, b in zip(before, after) if not same_prop(a, b)), None)
    if pair is None:
        return None, None, None
    old, new = pair
    if isinstance(old, dict) and old.get("a") == 1:
        _, old_colors = _colors(old, [])
        times = [k.get("t") for k in old["k"]]
        for role, (tint, track) in motion.tints.items():
            for rig in rigs:
                src = rig.color_roles.get(role)
                if src is None or [t for t, _ in track.keys] != times:
                    continue
                want = [c for _, c in tint_keys(src, tint, track)]
                shift = old_colors[0] - want[0]
                if all(np.abs(a - b - shift).max() <= 2e-3 for a, b in zip(old_colors, want)):
                    got = fit_tint(src, tint, new, notes, shift if np.abs(shift).max() > 2e-3 else None)
                    if got is None:
                        return role, None, f"{shown}: 원래 색과 바뀔 색 사이에 없는 색이라 반영하지 않았습니다"
                    return role, (tint, got), None
    return None, None, f"{shown}: 원래 색이 바뀌지 않던 곳이라 반영하지 않았습니다"


# ---------------------------------------------------------------- the motion
FRAMES_MAX = 120   # as long as the maker makes one from nothing (docs/motion-creator.md)
OLD_FILE = "조합 정보가 없거나 그 뒤 조각이 바뀐 파일이라 얼굴 모양·불투명도·색은 읽지 않았습니다"
UNMARKED = "표식이 없는 파일이라 뼈만 읽었습니다"
UNMARKED_FPS = 30  # the engine's (user_motions.RELEASE_FPS)


@dataclass
class Result:
    motion: Motion
    read: dict
    skipped: list
    fixes: list
    notes: list
    changed: bool


def _frames(lottie, fps):
    fr, op = lottie.get("fr"), lottie.get("op")
    if not _number(fr) or abs(fr - fps) > 1e-6:
        raise Unreadable("프레임 속도가 원래 모션과 다릅니다")
    if not _number(op) or abs(op - round(op)) > 1e-6 or not 1 <= round(op) <= FRAMES_MAX:
        raise Unreadable(f"길이는 1~{FRAMES_MAX}프레임이어야 합니다")
    return int(round(op))


def _cut(track, frames):
    """The track with no key past `frames` (one at `frames` keeps the value it had there)."""
    if track.keys[-1][0] <= frames:
        return track, False
    keys = [(t, v) for t, v in track.keys if t < frames]
    value = track.value(frames)
    value = float(value) if value.ndim == 0 else [float(x) for x in value]
    keys.append((frames, value))
    return Track(keys, list(track.eases[:len(keys) - 1])), True


def _rest_end(track, frames, out):
    """The track brought back over its last `out` frames to the value it starts with (frame 0 is the rest: every
    motion starts at rest), when it does not end there; (track, whether it was)."""
    first, last = track.value(0), track.value(frames)
    if np.allclose(first, last, atol=VALUE_TOL):
        return track, False
    start = max(frames - out, 0)
    as_value = lambda v: float(v) if v.ndim == 0 else [float(x) for x in v]  # noqa: E731
    keep = [i for i, (t, _) in enumerate(track.keys) if t < start]
    keys = [track.keys[i] for i in keep] + [(start, as_value(track.value(start))), (frames, as_value(first))]
    eases = [track.eases[i] for i in keep] + [EASE_IN_OUT]
    if start == 0:
        keys, eases = keys[-2:], [EASE_IN_OUT]
    return Track(keys, eases[:len(keys) - 1]), True


def _within_joints(bone, track, fixes):
    lim = joint_rules.limit(bone)
    if lim is None or track is None:
        return track
    keys = [(t, min(max(float(v), lim[0]), lim[1])) for t, v in track.keys]
    n = sum(abs(k[1] - float(v)) > 1e-9 for k, (_, v) in zip(keys, track.keys))
    if not n:
        return track
    fixes.append(f"{bone}: 관절 범위에 맞춰 {n}개 키를 잘랐습니다")
    return Track(keys, list(track.eases))


def _face_rested(track, frames, lead, end):
    """The face track at rest (0) over the first `lead` frames and from `end`: keys there taken away."""
    at = [i for i, (t, _) in enumerate(track.keys) if lead < t < end]
    inner = [track.keys[i] for i in at]
    eases = [track.eases[i] for i in at[:-1]]   # each stretch between inner keys keeps its own ease
    keys = [(0, 0.0), (lead, 0.0)] + inner + [(end, 0.0), (frames, 0.0)]
    eases = [LINEAR, EASE_IN_OUT] + eases
    eases += [EASE_IN_OUT, LINEAR] if inner else [LINEAR]
    if not inner:
        keys = [(0, 0.0), (lead, 0.0), (end, 0.0), (frames, 0.0)]
        eases = [LINEAR, LINEAR, LINEAR]
    return Track(keys, eases)


def _moving_span(tracks, frames):
    on = [f for f in range(frames + 1) if any(abs(float(t.value(f))) > 1e-3 for t in tracks)]
    return (on[0], on[-1]) if on else None


def _rest_faces(morphs, edited_parts, frames, fixes):
    """Each edited face part at rest at both ends (the existing motions' shortest in and out: motion_style), said."""
    ranges = motion_style.style_ranges()
    lead, end = ranges["in"], frames - ranges["out"]
    for part in edited_parts:
        tracks = morphs.get(part) or {}
        if not tracks:
            continue
        span = _moving_span(tracks.values(), frames)
        if span is None or (span[0] > lead and span[1] < end):
            continue
        morphs[part] = {t: _face_rested(tr, frames, lead, end) for t, tr in tracks.items()}
        fixes.append(f"{part}: 처음·끝을 쉬는 얼굴로 맞췄습니다")


def _references(copies, motion, original_lottie, motion_type):
    """What an untouched copy plays: the original's copy (what this avatar plays) and the human motion's; with no
    original, the human motion and every type's version."""
    if original_lottie is not None:
        first = {b: c[0] for b, c in bone_copies(original_lottie, []).items() if c}
        refs = {b: [(motion_type, bm)] for b, bm in first.items()}
        if motion_type != "human":
            for b in refs:
                refs[b].append(("human", motion.bones.get(b) or BoneMotion()))
        return refs
    variants = motion_types.variants_of(motion)
    return {b: [("human", motion.bones.get(b) or BoneMotion())] +
               [(t, v.bones.get(b) or BoneMotion()) for t, v in variants.items()] for b in copies}


def _same_motion(a, b):
    return motion_to_data(a) == motion_to_data(b)


def reimport(lottie, motion, original_lottie=None, rigs=None, motion_type="human"):
    """Result of an exported Lottie handed back: `motion` (the marker's) with what was edited read in. original_lottie:
    the avatar's pieces composed again (catalog_rig.compose, with the stamp the marker names) and `rigs` its items';
    None for an older file or pieces made since: its bones alone are compared with the motion's (and every motion
    type's version). Only the tracks edited are fitted to the rules (the joints' ranges, the face at rest at both ends);
    the rest stays as it was, so an untouched Lottie gives back the very motion. Unreadable for another frame rate, a
    length out of 1..FRAMES_MAX, or what the studio cannot keep."""
    frames = _frames(lottie, motion.fps)
    notes, fixes = [], []
    copies = bone_copies(lottie, notes)
    refs = _references(copies, motion, original_lottie, motion_type)
    bones, skipped, bnotes = decide_bones(copies, refs, motion_type if original_lottie is not None else None,
                                          strict=original_lottie is not None)
    notes += bnotes
    new_bones = dict(motion.bones)
    for bone, channels in bones.items():
        bm = new_bones.get(bone) or BoneMotion()
        changed = {k: (_within_joints(bone, t, fixes) if k == "rotate" else t) for k, t in channels.items()}
        bm = dataclasses.replace(bm, **changed)
        if all(getattr(bm, k) is None for k in BONE_TRACKS):
            new_bones.pop(bone, None)
        else:
            new_bones[bone] = bm
    morphs, opacity, tints = dict(motion.morphs), dict(motion.opacity), dict(motion.tints)
    read = {"bones": len(bones), "morphs": 0, "opacity": 0, "tints": 0}
    edited_parts = []
    if original_lottie is None:
        skipped.append(OLD_FILE)
    else:
        d = diff_parts(original_lottie, lottie, motion, rigs or [])
        skipped += d.skipped
        notes += d.notes
        opacity.update(d.opacity)
        read["opacity"] = len(d.opacity)
        for part, layer in d.morph_layers.items():
            rig = next(r for r in rigs if part in r.morph_targets)
            tracks, worst, problem = fit_morph(rig, part, layer, notes)
            if problem:
                skipped.append(problem)
                continue
            if worst > MORPH_WARN_PX:
                notes.append(f"{part}: 기존 모양과 차이가 커 근사했습니다 (최대 {worst:.1f}px)")
            morphs[part] = tracks
            edited_parts.append(part)
            read["morphs"] += 1
        taken = {}
        for nm, (before, after) in d.tint_layers.items():
            role, tint, problem = tint_of(motion, rigs or [], nm, before, after, notes)
            if problem:
                skipped.append(problem)
            elif tint is not None and role in taken:
                if taken[role][0] != tint[0] or not same_channel(taken[role][1], tint[1]):
                    shown = nm if PART_NAME.fullmatch(nm) else "레이어"
                    skipped.append(f"{shown}: 같은 색을 다른 곳에서 다르게 고쳐 첫 번째만 반영했습니다")
            elif tint is not None:
                taken[role] = tint
                tints[role] = tint
                read["tints"] += 1
    _rest_faces(morphs, edited_parts, frames, fixes)
    if frames < motion.frames:
        cut = 0
        for table in (opacity,):
            for k, t in list(table.items()):
                table[k], c = _cut(t, frames)
                cut += c
        for k, (hex_, t) in list(tints.items()):
            t2, c = _cut(t, frames)
            tints[k], cut = (hex_, t2), cut + c
        for part, targets in list(morphs.items()):
            for k, t in list(targets.items()):
                t2, c = _cut(t, frames)
                morphs[part] = {**morphs[part], k: t2}
                cut += c
        for bone, bm in list(new_bones.items()):
            for k in BONE_TRACKS:
                if getattr(bm, k) is not None:
                    t2, c = _cut(getattr(bm, k), frames)
                    bm = dataclasses.replace(bm, **{k: t2})
                    cut += c
            new_bones[bone] = bm
        if cut:
            fixes.append(f"길이를 줄여 트랙 {cut}개의 끝을 잘랐습니다")
        out = motion_style.style_ranges()["out"]
        rested = 0
        for k, t in list(opacity.items()):
            opacity[k], r = _rest_end(t, frames, out)
            rested += r
        for k, (hex_, t) in list(tints.items()):
            t2, r = _rest_end(t, frames, out)
            tints[k], rested = (hex_, t2), rested + r
        for part, targets in list(morphs.items()):
            for k, t in list(targets.items()):
                t2, r = _rest_end(t, frames, out)
                morphs[part] = {**morphs[part], k: t2}
                rested += r
        for bone, bm in list(new_bones.items()):
            for k in BONE_TRACKS:
                if getattr(bm, k) is not None:
                    t2, r = _rest_end(getattr(bm, k), frames, out)
                    bm = dataclasses.replace(bm, **{k: t2})
                    rested += r
            new_bones[bone] = bm
        if rested:
            fixes.append(f"길이를 줄여 트랙 {rested}개가 끝에서 쉬는 자세로 돌아오게 했습니다")
    span = motion.face_span
    moving = _moving_span([t for p in edited_parts for t in morphs[p].values()], frames)
    if moving is not None:
        span = (min(moving[0], span[0]), max(moving[1], span[1])) if span else moving
    if span is not None:
        clipped = (max(1, min(span[0], frames - 1)), max(1, min(span[1], frames - 1)))
        if clipped != tuple(span) and frames < motion.frames:
            fixes.append("표정 구간을 새 길이에 맞췄습니다")
        span = clipped if clipped != tuple(span) else span
    checks = [f for f in (motion.check_frames or []) if f <= frames] if motion.check_frames is not None else None
    made = dataclasses.replace(motion, frames=frames, bones=new_bones, morphs=morphs, opacity=opacity, tints=tints,
                               face_span=span, check_frames=checks)
    try:
        check_motion_data(motion_to_data(made), FRAMES_MAX)
    except ValueError:
        raise Unreadable("가져온 모션이 스튜디오 형식에 맞지 않습니다") from None
    return Result(made, read, skipped, fixes, notes, not _same_motion(made, motion))


def reimport_unmarked(lottie):
    """Result of a Lottie of the studio's layers that carries no marker (made in After Effects as the studio makes
    them): each bone whose copies all play alike, as it plays (absolute: the rest is the drawing's); nothing else."""
    frames = _frames(lottie, UNMARKED_FPS)
    notes = []
    copies = bone_copies(lottie, notes)
    bones, skipped, bnotes = decide_bones(copies, {}, "human", strict=False)
    some = {b for b in bones if any("사본" in n and n.startswith(f"{b}:") for n in bnotes)}
    skipped = skipped + [f"{b}: 아이템마다 다르게 움직여 가져오지 않았습니다" for b in sorted(some)]
    bones = {b: c for b, c in bones.items() if b not in some}
    made = Motion("lottie", UNMARKED_FPS, frames,
                  bones={b: BoneMotion(**{k: _cut(t, frames)[0] if t is not None else None for k, t in ch.items()})
                         for b, ch in bones.items()})
    try:
        check_motion_data(motion_to_data(made), FRAMES_MAX)
    except ValueError:
        raise Unreadable("가져온 모션이 스튜디오 형식에 맞지 않습니다") from None
    return Result(made, {"bones": len(bones), "morphs": 0, "opacity": 0, "tints": 0}, skipped + [UNMARKED], [],
                  notes, bool(bones))
