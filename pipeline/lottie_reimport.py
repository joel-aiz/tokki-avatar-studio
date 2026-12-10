"""Lottie 다시 가져오기: a motion Lottie the studio exported, edited in After Effects and handed back, read into a motion.

The studio's Lottie is the motion's tracks drawn on an avatar's items (fragments.compose_layers: every item has its own
copy of the bones). What the designer edited is found by comparing with the original: the same avatar's pieces composed
again (catalog_rig.compose) when the marker names the avatar and its pieces are still the same, else the marker's
motion itself (the bones alone). What differs is read from its keys (no AI); what does not stays as it was; what cannot
be read is said, never dropped in silence. Nothing here knows the server or the files.

Every message is a fixed Korean sentence: what the file holds (but the names of the studio's own bones and parts) is
never in it."""
import math
import re
from dataclasses import dataclass, field

from motion_data import BONE_TRACKS, PART_NAME, VALUE_MAX, EASE_Y_MAX
from export_lottie import track_prop
from rig_model import LINEAR, BoneMotion, Track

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


def same_channel(a, b):
    """Do two channels (None, or Tracks) play the same, to After Effects' rounding? A one-key Track is its value."""
    if a is None or b is None:
        other = b if a is None else a
        return other is None or (len(other.keys) == 1 and _close(other.keys[0][1], _rest_like(other.keys[0][1])))
    if len(a.keys) != len(b.keys):
        return False
    return all(abs(ta - tb) <= 1e-6 and _close(va, vb) for (ta, va), (tb, vb) in zip(a.keys, b.keys)) \
        and all(all(abs(x - y) <= EASE_TOL for x, y in zip(ea, eb)) for ea, eb in zip(a.eases, b.eases))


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
    for x, y in zip(ka, kb):
        if not isinstance(x, dict) or not isinstance(y, dict):
            return False
        if not _close_json(x.get("t"), y.get("t")) or not _close_json(x.get("s"), y.get("s")) \
                or (x.get("h") == 1) != (y.get("h") == 1):
            return False
        for h in ("o", "i"):
            if not _close_json(_handle(x.get(h)), _handle(y.get(h))):
                return False
    return True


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
