"""The new graphics of the motion maker: where each goes and how big it is, and the made motion held to that.

The plan (연출안, motion_plan) gives each new graphic a place in this form (its graphic fields, GRAPHIC_SCHEMA): a mark
or an effect (KINDS), its anchor and, in r from the anchor (the eye radius; y down), a mark's place (`at`) and size
(SIZES) or an effect's area (`box`: all it shows over the whole time it is seen), how it moves (MOVES), how many, and
the frames it is shown from and to (motion_plan.plan_frame works them out of the plan's stages). _graphic cleans those
fields; prepare and apply_brief hold the made motion to them (a mark's size within TOLERANCE, as a share) and
graphic_warnings says what it does off them. A "brief" here is that frame: {"frames", "graphics"} (the names of this
module are those of the 지시서 the plan replaced).

The designer may also draw one area on the preview (사용자 설정: {"anchor", "box"}, clean_area): the new graphics of the
make go inside it. seat_in_area puts the plan's new graphics there; area_brief makes a frame of it for a make that
asked for no plan. The parts it covers (COVER_PART or more of one of a part's pieces) are added to the parts to change
by the screen.

The designer may also bring one existing mark in (IMPORTABLE, clean_mark) as a new graphic to change: imported_graphic
copies its shape and mark_text tells the AI of it.

The reference face's record (catalog/motion_graphics_reference.json) gives the sizes in r. It is read when it is
needed (motion_graphics.reference()), not when this module is imported.
"""
import copy
import json
import math

import numpy as np

import motion_graphics
import motion_parts
import rig_pose

# a mark's size: half a mark, a mark, twice a mark, as wide as the head
SIZES_IN_R = ("half", "mark", "double", "head")
OWN = "own"           # a mark's size as it is drawn: not resized (the mark brought in); it has no size in r
SIZES = (*SIZES_IN_R, OWN)
MOVES = ("rise", "fall", "stay", "spread", "shake")
KINDS = ("mark", "effect")
TOLERANCE = 0.25      # a mark's size may be this share off the size chosen (the made motion is fitted to it)
MAX_WHAT = 60         # characters of a graphic's one-line description
REACH = motion_graphics.COORD + motion_graphics.MOVE   # |a value of an effect's box| in r: a shape and its move
COVER_PART = 0.5      # the area (사용자 설정) covers a part when it overlaps this share of one of its pieces, or more

AREA_KEYS = ("anchor", "box")
GRAPHIC_KEYS = ("name", "what", "kind", "anchor", "at", "box", "size", "move", "count", "from", "to")
# the fields every graphic has, and those of a kind alone (the others are left as they are, not looked at); its
# stretch ("from", "to") is worked out of the plan's stages, not read
GRAPHIC_ALWAYS = ("name", "what", "kind", "anchor", "move", "count")
GRAPHIC_OF_KIND = {"mark": ("at", "size"), "effect": ("box",)}
NEUTRAL = {"at": [0, 0], "box": [0, 0, 0, 0], "size": "mark"}   # what a field a kind does not use holds when left out

MOVE_TEXT = {"rise": "rises", "fall": "falls", "stay": "stays in place", "spread": "spreads outward",
             "shake": "shakes"}
SIZE_TEXT = {"half": "half as big as the middle existing mark", "mark": "as big as the middle existing mark",
             "double": "twice as big as the middle existing mark", "head": "as wide as the head",
             OWN: "the size it is drawn in; the studio does not resize it (the mark the designer brought in has it)"}


def _graphic_schema():
    """A new graphic's place in the AI's answer (the plan's graphics take it and add their own fields): every field
    required, none optional (as motion_graphics.GRAPHICS_SCHEMA). A field a kind does not use is [0, 0] /
    [0, 0, 0, 0] / "mark"; its stretch is not asked for (worked out of the plan's stages)."""
    num, whole = {"type": "number"}, {"type": "integer"}

    def obj(props):
        return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}

    def arr(items, about):
        return {"type": "array", "items": items, "description": about}
    return obj({
        "name": {"type": "string", "description": "a-z then a-z0-9, at most 16"},
        "what": {"type": "string", "description": f"what it is, in a few words (at most {MAX_WHAT} characters)"},
        "kind": {"type": "string", "enum": list(KINDS),
                 "description": "mark: a comic mark, sits at a place; effect: fills an area (fire, a cloud, sparkles)"},
        "anchor": {"type": "string", "enum": list(motion_graphics.ANCHORS)},
        "at": arr(num, "mark: [x, y] in r from the anchor where it sits ([0, 0]: where the existing marks sit); "
                       "effect: [0, 0]"),
        "box": arr(num, "effect: [x0, y0, x1, y1] in r from the anchor, all it shows over the whole time it is seen "
                        "(x0 < x1, y0 < y1); mark: [0, 0, 0, 0]"),
        "size": {"type": "string", "enum": list(SIZES),
                 "description": "mark: half | mark | double of the middle existing mark's size, or head: as wide as "
                                "the head, or own: as it is drawn, not resized (only for a mark the designer brought "
                                "in); effect: \"mark\""},
        "move": {"type": "string", "enum": list(MOVES)},
        "count": whole})


GRAPHIC_SCHEMA = _graphic_schema()


# ---- cleaning

def _short(v):
    s = v if isinstance(v, str) else repr(v)
    return s if len(s) <= 40 else s[:40] + "…"


def _number(v, where):
    try:
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    except OverflowError:   # (an integer too big for a float)
        ok = False
    if not ok:
        raise ValueError(f"{where}: 숫자가 아닙니다 ({_short(v)})")
    return float(v)


def _whole(v, where):
    x = _number(v, where)
    if x != int(x):
        raise ValueError(f"{where}: 정수가 아닙니다 ({_short(v)})")
    return int(x)


def _numbers(v, count, where):
    if not isinstance(v, list) or len(v) != count:
        raise ValueError(f"{where}: 숫자 {count}개의 목록이어야 합니다 ({_short(v)})")
    return [_number(x, where) for x in v]


def _obj(x, where, keys, required):
    """x, a dict of known fields with the required ones in it."""
    if not isinstance(x, dict):
        raise ValueError(f"{where}: 객체여야 합니다 ({_short(x)})")
    extra = set(x) - set(keys)
    if extra:
        raise ValueError(f"{where}: 모르는 항목 {', '.join(sorted(_short(str(e)) for e in extra))}")
    missing = [k for k in required if k not in x]
    if missing:
        raise ValueError(f"{where}: 빠진 항목 {', '.join(missing)}")
    return x


def _list(x, where):
    if not isinstance(x, list):
        raise ValueError(f"{where}: 목록이어야 합니다 ({_short(x)})")
    return x


def _text(x, limit, where, fixes):
    """A text cut to `limit` characters, said."""
    if not isinstance(x, str):
        raise ValueError(f"{where}: 글이어야 합니다 ({_short(x)})")
    if len(x) > limit:
        fixes.append(f"{where}: {len(x)}자 → {limit}자 (글자 수 상한이라 뒤를 뺌)")
        return x[:limit]
    return x


def _part(part, where, groups):
    """A part id: a FIXED part, "mark:<mark>", "graphic:<name>", and with `groups` the groups "mark" and "graphic"."""
    if motion_parts.known(part, groups):
        return part
    raise ValueError(f"{where}: 모르는 부위입니다 ({_short(part)})")


def _parts(parts, where, groups=True):
    """The parts of a list, each once (in the order given)."""
    out = []
    for part in _list(parts, where):
        part = _part(part, where, groups)
        if part not in out:
            out.append(part)
    return out


def _within(v, limit):
    return min(max(v, -limit), limit)


def _box(box, where, fixes):
    """An effect's box within REACH: its sides sorted (x0 < x1, y0 < y1) and cut into it, a side left with no width
    made as wide as a mark (size_target("mark")) about its middle; said."""
    out = []
    for lo, hi in ((box[0], box[2]), (box[1], box[3])):
        lo, hi = sorted((_within(lo, REACH), _within(hi, REACH)))
        if hi - lo < 1e-6:
            half = size_target("mark") / 2
            mid = _within((lo + hi) / 2, REACH - half)
            lo, hi = round(mid - half, 3), round(mid + half, 3)
        out.append((lo, hi))
    out = [out[0][0], out[1][0], out[0][1], out[1][1]]
    if out != box:
        fixes.append(f"{where}: 영역 {_list_text(box)} → {_list_text(out)} "
                     f"(x0<x1, y0<y1, 기준점에서 {REACH:g}r 안으로)")
    return out


def _graphic(g, index, used, fixes):
    """One graphic, cleaned: every field there (those a kind does not use as they were, else neutral) but its stretch,
    which the plan's stages give (a stretch given is not read). A name an earlier graphic has (`used`, which takes the name)
    becomes a free one, said."""
    where = f"새 그림 {index + 1}"
    g = _obj(g, where, GRAPHIC_KEYS, GRAPHIC_ALWAYS)
    name = g["name"]
    if not isinstance(name, str) or not motion_graphics.NAME.fullmatch(name):
        raise ValueError(f"{where}: 이름은 영소문자로 시작하는 영소문자·숫자 16자 이하여야 합니다 ({_short(name)})")
    new = motion_graphics._free(name, used)
    if new != name:
        fixes.append(f"새 그림 이름 {name} → {new} (앞의 그림에 같은 이름이 있음)")
    used.add(new)
    name = new
    where = f"새 그림 {name}"
    kind = g["kind"]
    if kind not in KINDS:
        raise ValueError(f"{where}: 종류(kind)는 {', '.join(KINDS)} 중 하나여야 합니다 ({_short(kind)})")
    _obj(g, where, GRAPHIC_KEYS, GRAPHIC_OF_KIND[kind])
    out = {"name": name, "what": _text(g["what"], MAX_WHAT, f"{where} 설명", fixes), "kind": kind}
    if not isinstance(g["anchor"], str) or g["anchor"] not in motion_graphics.ANCHORS:
        raise ValueError(f"{where}: 기준점(anchor)은 {', '.join(motion_graphics.ANCHORS)} 중 하나여야 합니다 "
                         f"({_short(g['anchor'])})")
    out["anchor"] = g["anchor"]
    place = size = box = None
    if kind == "mark":
        place = _numbers(g["at"], 2, f"{where} 자리(at)")
        cut = [_within(v, motion_graphics.COORD) for v in place]
        if cut != place:
            fixes.append(f"{where}: 자리 {_list_text(place)} → {_list_text(cut)} "
                         f"(기준점에서 {motion_graphics.COORD:g}r 안으로)")
            place = cut
        size = g["size"]
        if size not in SIZES:
            raise ValueError(f"{where}: 크기(size)는 {', '.join(SIZES)} 중 하나여야 합니다 ({_short(size)})")
    else:
        box = _box(_numbers(g["box"], 4, f"{where} 영역(box)"), where, fixes)
    out["at"] = place if place is not None else copy.deepcopy(g.get("at", NEUTRAL["at"]))
    out["box"] = box if box is not None else copy.deepcopy(g.get("box", NEUTRAL["box"]))
    out["size"] = size if size is not None else copy.deepcopy(g.get("size", NEUTRAL["size"]))
    if g["move"] not in MOVES:
        raise ValueError(f"{where}: 움직임(move)은 {', '.join(MOVES)} 중 하나여야 합니다 ({_short(g['move'])})")
    out["move"] = g["move"]
    count = _whole(g["count"], f"{where} 개수(count)")
    out["count"] = min(max(count, 1), motion_graphics.MAX_PIECES)
    if out["count"] != count:
        fixes.append(f"{where}: 개수 {count} → {out['count']} (범위 1~{motion_graphics.MAX_PIECES})")
    out["from"] = out["to"] = None   # (the plan's stages give them: motion_plan.plan_frame)
    return out


def clean_scope(scope):
    """The parts a scope names: {"mode": "all"} is [] (the whole motion), {"mode": "parts", "parts": [...]} its parts
    (each once; none chosen is [] too), None is []. A wrong form or a part not known is refused (ValueError)."""
    if scope is None:
        return []
    scope = _obj(scope, "고칠 범위", ("mode", "parts"), ("mode",))
    if scope["mode"] == "all":
        return []
    if scope["mode"] != "parts":
        raise ValueError(f"고칠 범위: mode는 all 또는 parts여야 합니다 ({_short(scope['mode'])})")
    return _parts(_obj(scope, "고칠 범위", ("mode", "parts"), ("mode", "parts"))["parts"], "고칠 범위의 부위")


def clean_area(area):
    """The area the designer drew on the preview (「사용자 설정」: {"anchor", "box"}, the box [x0, y0, x1, y1] in r from
    the anchor, y down; the same box an effect of the plan has), checked; None is None. It is the screen's own value,
    nothing paid for, so none of it is fitted: a wrong form, an anchor not known, a number that is none, a side the
    wrong way round or with no width (x0 < x1, y0 < y1) or a value past REACH is refused (ValueError, in Korean).
    Numbers are kept to three decimals."""
    if area is None:
        return None
    a = _obj(area, "영역", AREA_KEYS, AREA_KEYS)
    anchor = a["anchor"]
    if not isinstance(anchor, str) or anchor not in motion_graphics.ANCHORS:
        raise ValueError(f"영역: 기준점(anchor)은 {', '.join(motion_graphics.ANCHORS)} 중 하나여야 합니다 "
                         f"({_short(anchor)})")
    box = [round(v, 3) + 0.0 for v in _numbers(a["box"], 4, "영역(box)")]   # (+ 0.0: no -0.0)
    if max(abs(v) for v in box) > REACH:
        raise ValueError(f"영역(box): 기준점에서 {REACH:g}r 안이어야 합니다 ({_list_text(box)})")
    if not (box[0] < box[2] and box[1] < box[3]):
        raise ValueError(f"영역(box): 왼쪽<오른쪽, 위<아래여야 합니다 ({_list_text(box)})")
    return {"anchor": anchor, "box": box}


# ---- the sizes, and a graphic to start from

def size_target(size):
    """The size of a mark, in r, a size name stands for: the middle existing mark's (the reference face's
    "markMid"), half of it, twice it, or the head's width. OWN (as it is drawn) is a size name too but has no size in
    r: asking for it is a ValueError (Korean); callers go through SIZES_IN_R."""
    if size not in SIZES:
        raise ValueError(f"크기(size)는 {', '.join(SIZES)} 중 하나여야 합니다 ({_short(size)})")
    if size == OWN:
        raise ValueError("크기(size) own은 그려진 그대로의 크기라 r로 나타낼 수 없습니다")
    ref = motion_graphics.reference()
    return {"half": 0.5 * ref["markMid"], "mark": ref["markMid"], "double": 2 * ref["markMid"],
            "head": ref["head"]}[size]


def default_graphic(name, what, kind, frames):
    """A new graphic to start from (area_brief starts each of its graphics so): the marks' spot with no move and one
    piece, shown all through. A mark sits where the existing marks do, at the size of one; an effect has the
    square of twice that around the place, as its area."""
    if kind not in KINDS:
        raise ValueError(f"종류(kind)는 {', '.join(KINDS)} 중 하나여야 합니다 ({_short(kind)})")
    half = size_target("double") / 2
    return {"name": name, "what": what, "kind": kind, "anchor": "spot", "at": [0, 0],
            "box": [-half, -half, half, half] if kind == "effect" else [0, 0, 0, 0], "size": "mark",
            "move": "stay", "count": 1, "from": 0, "to": frames}


# ---- the area the designer drew (사용자 설정): where the new graphics go

AREA_SAID = "사용자 설정의 박스"
# what a fix of apply_brief names as where the box, its middle and the anchor come from: the plan's, or the area's
# when a make with no plan is held to the area (area_brief)
PLAN_WORDS = {"box": "연출안의 영역", "middle": "연출안 영역의 가운데", "anchor": "연출안의 기준점"}
AREA_WORDS = {"box": AREA_SAID, "middle": f"{AREA_SAID} 가운데", "anchor": f"{AREA_SAID}의 기준점"}


MARK_FILLS = f"가져온 기호는 {AREA_SAID}에 맞춰 효과처럼 채움"


def _seat_effect(g, area, fixes):
    """The plan's graphic g (changed here) as an effect whose box is the area: a mark is turned into one (its place
    and size neutral: an effect has none), the area's anchor, its box. Each thing changed is said in `fixes`."""
    where = f"새 그림 {g['name']}"
    if g["kind"] != "effect":
        fixes.append(f"{where}: 종류 {g['kind']} → effect ({MARK_FILLS})")
        g["kind"], g["at"], g["size"] = "effect", list(NEUTRAL["at"]), NEUTRAL["size"]
    if g["anchor"] != area["anchor"]:
        fixes.append(f"{where}: 기준점 {g['anchor']} → {area['anchor']} ({AREA_SAID})")
        g["anchor"] = area["anchor"]
    if g["box"] != area["box"]:
        fixes.append(f"{where}: 영역 {_list_text(g['box'])} → {_list_text(area['box'])} ({AREA_SAID})")
        g["box"] = list(area["box"])


def seat_in_area(plan, area, fresh, mark=None):
    """(the plan (any dict of "graphics" in the plan's place fields) with its graphics named in `fresh` (the new ones
    of this make) seated in the area; what that changed,
    a line for each thing changed). An effect gets the area's anchor and its box as its own, and so does the graphic of
    the mark the designer brought in (`mark`, a key of IMPORTABLE, or None), made an effect (_seat_effect: the
    designer sized it by the box, so the make fills the box with it as with an effect); another mark gets the area's
    anchor, the middle of the box as its place (kept within the reach of a mark's place) and, for its size, "mark"
    (half a mark where the box's diagonal is less than a mark across). The other graphics and fields are the plan's.
    The plan given is not changed; with no area (None) nothing is."""
    out, fixes = copy.deepcopy(plan), []
    area = clean_area(area)
    if area is None:
        return out, fixes
    anchor, box = area["anchor"], area["box"]
    names = set(fresh)
    imported = IMPORTABLE[clean_mark(mark)] if mark is not None else None
    for g in out["graphics"]:
        if g["name"] not in names:
            continue
        if g["kind"] == "effect" or g["name"] == imported:
            _seat_effect(g, area, fixes)
            continue
        where = f"새 그림 {g['name']}"
        if g["anchor"] != anchor:
            fixes.append(f"{where}: 기준점 {g['anchor']} → {anchor} ({AREA_SAID})")
            g["anchor"] = anchor
        middle = [round((box[0] + box[2]) / 2, 3) + 0.0, round((box[1] + box[3]) / 2, 3) + 0.0]
        place = [_within(v, motion_graphics.COORD) for v in middle]
        if place != g["at"]:
            said = AREA_SAID if place == middle else \
                f"{AREA_SAID}의 가운데, 기준점에서 {motion_graphics.COORD:g}r 안으로"
            fixes.append(f"{where}: 자리 {_list_text(g['at'])} → {_list_text(place)} ({said})")
            g["at"] = place
        size = "half" if math.hypot(box[2] - box[0], box[3] - box[1]) < size_target("mark") else "mark"
        if size != g["size"]:
            fixes.append(f"{where}: 크기 {SIZE_LABELS[g['size']]} → {SIZE_LABELS[size]} ({AREA_SAID}에 맞춤)")
            g["size"] = size
    return out, fixes


def area_brief(answer_graphics, area, frames):
    """A frame ({"frames", "graphics"}, as motion_plan.plan_frame gives of a plan) to hold a make to when the designer
    drew an area and asked for no plan (바로 만들기): each graphic of the answer given (a list of graphics; those with
    no valid name are left out, at most motion_graphics.MAX_GRAPHICS) is an effect whose box is the area, shown through
    all the `frames` (default_graphic, with the area's anchor and box). apply_brief takes it (with AREA_WORDS, so the
    fixes name the area, and grow False): the new graphics come inside the area, made smaller when they are bigger
    than it (never bigger), and the other graphics are not touched. ValueError (Korean) for no area or a wrong one."""
    area = clean_area(area)
    if area is None:
        raise ValueError("영역이 없습니다")
    names = []
    for g in answer_graphics:
        name = g.get("name") if isinstance(g, dict) else None
        if isinstance(name, str) and motion_graphics.NAME.fullmatch(name) and name not in names:
            names.append(name)
    graphics = [{**default_graphic(name, name, "effect", frames), "anchor": area["anchor"], "box": list(area["box"])}
                for name in names[:motion_graphics.MAX_GRAPHICS]]
    return {"frames": frames, "graphics": graphics}


# ---- an existing mark brought in as a new graphic (기호 가져와서 고치기)

# the marks of the reference face's record that can be brought in -> the name of the new graphic each becomes (the
# mark's name without its underscore and its trailing letter)
IMPORTABLE = {"anger": "anger", "exclaim": "exclaim", "question": "question", "sorry_drop": "sorrydrop",
              "thought": "thought", "bulb": "bulb", "twinkle_a": "twinkle", "swirl": "swirl", "zzz": "zzz",
              "star_a": "star"}


def clean_mark(mark):
    """The mark the designer picked, checked; None is None. It is the screen's own value, nothing paid for: one that is
    not a key of IMPORTABLE is refused (ValueError, in Korean)."""
    if mark is None:
        return None
    if not isinstance(mark, str) or mark not in IMPORTABLE:
        raise ValueError(f"기호: 가져올 수 없는 기호입니다 ({_short(mark)})")
    return mark


def mark_clip(mark):
    """The clip (rig_pose.MARK_CLIPS) that plays a mark's shape: the reference mark twinkle_a is a part of the clip
    twinkle, star_a of stars, the others of their own. ValueError (Korean) for a mark that cannot be brought in."""
    if clean_mark(mark) is None:
        raise ValueError("기호: 가져올 기호가 없습니다")
    return next(c for c, (_, parts) in rig_pose.MARK_CLIPS.items() if mark in parts)


def drawn_parts(mark):
    """The rig parts the reference shape of a mark is drawn from (as tools/motion_graphics_reference.py draws it): a
    clip's parts where the mark is a clip (the thought and its dots, the bulb and its rays), else the mark's own part
    (anger; star_a, not star_b). ValueError (Korean) for a mark that cannot be brought in."""
    if clean_mark(mark) is None:
        raise ValueError("기호: 가져올 기호가 없습니다")
    return tuple(rig_pose.MARK_CLIPS[mark][1]) if mark in rig_pose.MARK_CLIPS else (mark,)


def mark_label(mark):
    """The name the screen calls a mark by: the label of the clip that plays its shape (mark_clip,
    rig_pose.MARK_LABELS). ValueError (Korean) for a mark that cannot be brought in."""
    return rig_pose.MARK_LABELS[mark_clip(mark)]


def _split_path(shape):
    """The shape as it is, or (a path of more than motion_graphics.MAX_COMMANDS commands) cut into shapes of the same
    paint, each of at most that many: between two subpaths where they fit (a fill stays whole), else in the middle of
    one, the next shape taking up with an M where the last stopped."""
    limit = motion_graphics.MAX_COMMANDS
    cmds = motion_graphics._parse_d(shape["d"], "") if shape["type"] == "path" else []
    if len(cmds) <= limit:
        return [shape]
    subpaths = []
    for c in cmds:
        if c[0] == "M" or not subpaths:
            subpaths.append([])
        subpaths[-1].append(c)
    chunks, chunk = [], []
    for sub in subpaths:
        if chunk and len(chunk) + len(sub) > limit:
            chunks.append(chunk)
            chunk = []
        while len(sub) > limit:   # (one subpath too long for a shape: cut in it, the chunk before it is whole)
            chunks.append(sub[:limit])
            stopped = next(pts[-1] for _, pts in reversed(sub[:limit]) if pts)
            sub = [("M", [stopped])] + sub[limit:]
        chunk += sub
    chunks.append(chunk)
    return [{**shape, "d": motion_graphics._write_d(c)} for c in chunks]


def _record(mark):
    """The reference record of a mark that can be brought in ({"anchor", "shapes"}, a copy; the record is read once).
    ValueError (Korean) for a mark that cannot be."""
    if clean_mark(mark) is None:
        raise ValueError("기호: 가져올 기호가 없습니다")
    return motion_graphics.reference()["marks"][mark]


def _shapes_of(record):
    """The shapes of a record, a path too long for a shape cut into shapes (_split_path)."""
    return [part for s in record["shapes"] for part in _split_path(s)]


def imported_shapes(mark):
    """The shapes of the mark brought in (a copy of the reference record's, in r), a path too long for a shape cut into
    shapes (_split_path: the thought bubble's and the swirl's are), so cleaning them changes nothing. ValueError
    (Korean) for a mark that cannot be brought in."""
    return _shapes_of(_record(mark))


def imported_graphic(mark, frames, face_span):
    """A mark brought in as a new graphic, in the cleaned form (motion_graphics.clean_graphics says nothing of it):
    named IMPORTABLE[mark], on the mark's own anchor, one piece with the mark's shapes (imported_shapes) at the pivot
    [0, 0]. It comes in over SHOW_FRAMES frames to be fully shown from the start of the `face_span` ([on, off] frames;
    None: all through) to its end, then goes out the same way, kept off the frames at the ends of the motion that
    cleaning hides (motion_graphics.HIDDEN_ENDS). ValueError (Korean) for a mark that cannot be brought in."""
    record = _record(mark)
    shapes = _shapes_of(record)
    pop = motion_graphics.SHOW_FRAMES
    first = motion_graphics.HIDDEN_ENDS + pop   # (the first frame it may be fully shown)
    last = frames - first
    on, off = face_span if face_span else (first, last)
    start = min(max(on, first), last)
    end = max(min(off, last), start)
    shows = dict(sorted({start - pop: 0, start: 100, end: 100, end + pop: 0}.items()))
    keys = motion_graphics.clean_piece_keys([{"frame": f, "show": s} for f, s in shows.items()], frames, [], "기호")
    return {"name": IMPORTABLE[mark], "anchor": record["anchor"],
            "pieces": [{"pivot": [0, 0], "shapes": shapes, "keys": keys}]}


SPLIT_TEXT = "Some of its shapes are parts of one drawing: change them together, as one picture."
PLAY_TEXT = 'Do not also play the mark clip "{clip}" in "marks": this graphic takes its place.'


def mark_text(mark):
    """The paragraph that tells the AI of the mark the designer brought in: its label, the new graphic's name and anchor
    and its shapes (imported_shapes) in r, to be changed as the request asks, its name kept, and the clip that plays
    the mark not to be played as well (PLAY_TEXT: the mark would show twice). Where a shape had to be cut into several
    (the thought bubble, the swirl) it says they are one picture (SPLIT_TEXT). ValueError (Korean) for a mark that
    cannot be brought in."""
    record = _record(mark)
    shapes = _shapes_of(record)
    split = f" {SPLIT_TEXT}" if len(shapes) != len(record["shapes"]) else ""
    return (f'The designer brought the existing mark {mark_label(mark)} in as the new graphic "{IMPORTABLE[mark]}" '
            f"(anchor {record['anchor']}), shapes: {json.dumps(shapes, ensure_ascii=False)}.{split} Change it as the "
            "request asks (colour, shape, move, when it shows); keep its name. "
            + PLAY_TEXT.format(clip=mark_clip(mark)))


def own_only_imported(plan, mark):
    """(the plan with each mark of size OWN other than the graphic of the mark brought in (IMPORTABLE[mark]; every
    one with no mark, None) at the size "mark"; what that changed, a line for each). Only the mark brought in has a
    drawing whose size it keeps: motion_plan.clean_plan takes OWN on any mark (it does not know the mark), the server
    calls this after it. An effect's size is not looked at. The plan given is not changed."""
    out, fixes = copy.deepcopy(plan), []
    imported = IMPORTABLE[clean_mark(mark)] if mark is not None else None
    for g in out["graphics"]:
        if g["kind"] == "mark" and g["size"] == OWN and g["name"] != imported:
            fixes.append(f"새 그림 {g['name']}: 크기 {SIZE_LABELS[OWN]} → {SIZE_LABELS['mark']} "
                         "(원래 크기는 가져온 기호만 씀)")
            g["size"] = "mark"
    return out, fixes


# ---- the made motion held to the plan's graphics (a "brief": {"frames", "graphics"}, motion_plan.plan_frame)

EDGE = 2            # frames a graphic may come in before its stretch and go out after it (hidden outside them)
PLACE_SLACK = 0.1   # r a mark's first seen centre may be off its place before it is moved there
FILL = 0.75         # an effect fills its box this much (its width or its height) at least
MARGIN = 0.01       # r an effect is fitted inside its box by (the shapes' two decimals, the keys' three)
MOVED = 0.5         # r a graphic's centre (or its pieces' spread) changes by to count as rising, falling, spreading
TURNS = 2           # a piece whose x or rotate turns back more often than this shakes

SIZE_LABELS = {"half": "기호의 ½", "mark": "기호만큼", "double": "기호의 2배", "head": "머리만큼", OWN: "원래 크기"}
MOVE_LABELS = {"rise": "솟아오름", "fall": "떨어짐", "stay": "제자리", "spread": "퍼짐", "shake": "흔들림"}


def prepare(answer, brief):
    """(the AI's answer, before clean_edit, with the frame's length and each graphic named in the frame on its anchor;
    what that changed). The answer given is not changed. A graphic not of the form is left for clean_edit to refuse."""
    out, fixes = copy.deepcopy(answer), []
    if not isinstance(out, dict):
        return out, fixes
    if out.get("frames") != brief["frames"]:
        fixes.append(f"길이 {_short(out.get('frames'))} → {brief['frames']}프레임 (연출안의 길이)")
        out["frames"] = brief["frames"]
    anchors = {g["name"]: g["anchor"] for g in brief["graphics"]}
    graphics = out.get("graphics")
    for g in graphics if isinstance(graphics, list) else []:
        if isinstance(g, dict) and isinstance(g.get("name"), str) and g["name"] in anchors \
                and g.get("anchor") != anchors[g["name"]]:
            fixes.append(f"그림 {g['name']}: 기준점 {_short(g.get('anchor'))} → {anchors[g['name']]} (연출안의 기준점)")
            g["anchor"] = anchors[g["name"]]
    return out, fixes


def _hidden_outside(piece, start, end, frames):
    """(a piece's keys with it hidden before frame start - EDGE and after end + EDGE, how many of its own keys there
    were before some were left out). The keys outside are left out and hidden keys put in on the pose its keys had
    there, at those two frames (and, when the show takes longer than EDGE to change, the frame past each: the
    spreading then moves the shown key inward, not the hidden one outward) and at the ends and the frames next to them;
    a key of the pose it had put in at start and at end where there is none (it comes in over the EDGE frames). A side
    within the frames the ends hide already is left as it is. Its own keys (not the hidden ones at and next to the
    ends) are kept within motion_graphics.MAX_KEYS: the keys inside the stretch are left out from the back to make room
    (cleaning again would otherwise cut the hiding keys at the back)."""
    keys, ends = piece["keys"], motion_graphics.HIDDEN_ENDS
    lo, hi = start - EDGE, end + EDGE
    cut_lo, cut_hi = lo > ends, hi < frames - ends
    guard = motion_graphics.SHOW_FRAMES > EDGE
    kept = [k for k in keys if (not cut_lo or k["frame"] > lo) and (not cut_hi or k["frame"] < hi)]
    hidden, shown = set(), set()
    if cut_lo:
        hidden |= {f for f in (0, ends, lo - 1 if guard else lo, lo) if 0 <= f <= lo}
        shown.add(start)
    if cut_hi:
        hidden |= {f for f in (hi, hi + 1 if guard else hi, frames - ends, frames) if hi <= f <= frames}
        shown.add(end)
    shown -= {k["frame"] for k in kept}

    def key(f, **change):
        pose = {n: round(v, 3) + 0.0 for n, v in motion_graphics.values_at(keys, f).items()}
        return {"frame": f, **pose, "ease": "inout", **change}
    added = [key(f, show=0.0) for f in hidden] + [key(f) for f in shown]
    at_end = {0, ends, frames - ends, frames}

    def own(k):
        return not (k["frame"] in at_end and k["show"] == 0)
    count = sum(own(k) for k in kept + added)
    was = count
    for k in sorted((k for k in kept if own(k)), key=lambda k: -k["frame"]):
        if count <= motion_graphics.MAX_KEYS:
            break
        kept.remove(k)
        count -= 1
    return sorted(kept + added, key=lambda k: k["frame"]), was


def _timed(g, b, frames, fixes, where):
    """The graphic hidden outside the brief's stretch (but EDGE frames to come in and go out), its keys cleaned."""
    out = copy.deepcopy(g)
    changed = False
    for i, piece in enumerate(out["pieces"]):
        before = [motion_graphics.values_at(piece["keys"], f)["show"] for f in range(frames + 1)]
        keys, own = _hidden_outside(piece, b["from"], b["to"], frames)
        if [motion_graphics.values_at(keys, f)["show"] for f in range(frames + 1)] != before:
            changed = True
            if own > motion_graphics.MAX_KEYS:
                fixes.append(f"{where} 조각 {i + 1} 키 {own}개 → {motion_graphics.MAX_KEYS}개 "
                             "(상한이라 구간 안의 뒤의 것을 뺌: 연출안 구간 밖을 숨기는 키를 넣을 자리)")
            piece["keys"] = motion_graphics.clean_piece_keys(keys, frames, fixes, f"{where} 조각 {i + 1}")
    if changed:
        fixes.append(f"{where}: 연출안 구간 {b['from']}~{b['to']}프레임 밖에서 숨김 (들어오고 나가는 {EDGE}프레임은 둠)")
    return out


def _reach(g):
    """The largest |value| of a graphic's shapes and pivots, in r (each is kept within motion_graphics.SHAPE_COORD)."""
    values = []
    for piece in g["pieces"]:
        values += [abs(v) for v in piece["pivot"]]
        for s in piece["shapes"]:
            if s["type"] == "path":
                values += [abs(v) for _, pts in motion_graphics._parse_d(s["d"], "") for p in pts for v in p]
            else:
                values += [abs(s[k]) for k in motion_graphics._SIZES[s["type"]]]
    return max(values, default=0.0)


def _scale(g, s, fixes, where):
    """The graphic s times as big about its anchor, no more than keeps its shapes within
    motion_graphics.SHAPE_COORD."""
    reach = _reach(g)
    if reach * s > motion_graphics.SHAPE_COORD:
        s = motion_graphics.SHAPE_COORD / reach
        fixes.append(f"{where}: 도형이 기준점에서 {motion_graphics.SHAPE_COORD:g}r 안에 들게 {s:.2f}배까지만 바꿈")
    return motion_graphics._scaled(g, round(s, 4))


def _first_centre(g, frames):
    """[x, y] in r from the anchor of the centre of what a graphic shows at the first frame it is seen; None if
    never."""
    seen = motion_graphics._seen_at(g, motion_graphics._on_keys(g), frames)
    if not seen:
        return None
    ref = motion_graphics.reference()
    pts = np.concatenate([c for _, c in seen[0][1]])
    centre = ((pts.min(axis=0) + pts.max(axis=0)) / 2 - np.asarray(ref["anchors"][g["anchor"]], float)) / ref["r"]
    return [float(v) for v in centre]


def _mark_size(g, size, frames):
    """A mark's size to hold to `size`: across x for "head" (a head's width), else corner to corner."""
    return (motion_graphics.graphic_width if size == "head" else motion_graphics.graphic_size)(g, frames)


def _as_mark(g, b, frames, fixes, where):
    """The mark at the brief's size (within TOLERANCE, else scaled about its anchor to it; not OWN, which is left as it
    is drawn) and its first seen centre at the brief's place (within PLACE_SLACK, else moved there). A mark never seen
    is left as it is."""
    if b["size"] != OWN:
        target, now = size_target(b["size"]), _mark_size(g, b["size"], frames)
        if now <= 0:
            return g
        if abs(now / target - 1) > TOLERANCE:
            g = _scale(g, target / now, fixes, where)
            fixes.append(f"{where}: 크기 {now:.1f}r → {_mark_size(g, b['size'], frames):.1f}r "
                         f"(연출안의 크기 {SIZE_LABELS[b['size']]})")
    centre = _first_centre(g, frames)
    if centre is None:
        return g
    dx, dy = b["at"][0] - centre[0], b["at"][1] - centre[1]
    if math.hypot(dx, dy) > PLACE_SLACK:
        g = motion_graphics.graphic_shifted(g, dx, dy)
        fixes.append(f"{where}: 자리 {_list_text([round(v, 2) for v in centre])} → {_list_text(b['at'])} "
                     "(연출안의 자리)")
    return g


def _inside(ext, box, eps=1e-6):
    return ext[0] >= box[0] - eps and ext[1] >= box[1] - eps and ext[2] <= box[2] + eps and ext[3] <= box[3] + eps


def _as_effect(g, b, frames, fixes, where, words=PLAN_WORDS, grow=True):
    """The effect within the brief's box: scaled about its anchor (alike across and down) when what it shows reaches
    past the box or (`grow`) fills less than FILL of both its width and its height, then the middle of what it shows
    moved to the box's middle. Not `grow` (the area's, 사용자 설정): only made smaller, never bigger."""
    box = b["box"]
    bw, bh = box[2] - box[0], box[3] - box[1]
    times, moved = 1.0, False
    for _ in range(4):  # (the rounding of the shapes and the keys may leave a hair out: again, a little smaller)
        ext = motion_graphics.graphic_extent(g, frames)
        if ext is None:
            return g
        ew, eh = max(ext[2] - ext[0], 1e-6), max(ext[3] - ext[1], 1e-6)
        if not _inside(ext, box) or (grow and ew < FILL * bw and eh < FILL * bh):
            s = min((bw - 2 * MARGIN) / ew, (bh - 2 * MARGIN) / eh)
            if not grow:
                s = min(s, 1.0)   # (past the box but small enough: moved in below, as big as it is)
            if abs(s - 1) > 1e-4:
                g = _scale(g, s, fixes, where)
                times *= s
                ext = motion_graphics.graphic_extent(g, frames)
        dx, dy = (box[0] + box[2] - ext[0] - ext[2]) / 2, (box[1] + box[3] - ext[1] - ext[3]) / 2
        if math.hypot(dx, dy) > 1e-3:
            g = motion_graphics.graphic_shifted(g, dx, dy)
            moved = True
        if _inside(motion_graphics.graphic_extent(g, frames), box):
            break
    if abs(times - 1) > 1e-4:
        fixes.append(f"{where}: {words['box']} {_list_text(box)}에 맞춰 {times:.2f}배로 바꿈")
    if moved:
        fixes.append(f"{where}: 보이는 범위의 가운데를 {words['middle']}로 옮김")
    return g


def _held(g, b, frames, fixes, words=PLAN_WORDS, grow=True):
    """A graphic held to its frame's graphic: on its anchor, hidden outside its stretch, at its size and place (a mark)
    or in its box (an effect; made bigger to fill it only with `grow`), then within the canvas (the canvas wins) and
    its keys cleaned. `words` name where the box, its middle and the anchor come from in the fixes (PLAN_WORDS,
    AREA_WORDS)."""
    where = f"새 그림 {g['name']}"
    if g["anchor"] != b["anchor"]:
        fixes.append(f"{where}: 기준점 {g['anchor']} → {b['anchor']} ({words['anchor']})")
        g = {**g, "anchor": b["anchor"]}
    g = _timed(g, b, frames, fixes, where)
    g = _as_mark(g, b, frames, fixes, where) if b["kind"] == "mark" else \
        _as_effect(g, b, frames, fixes, where, words, grow)
    g = motion_graphics.fit_graphic(g, frames, fixes)
    for i, piece in enumerate(g["pieces"]):   # (the moves within their range)
        piece["keys"] = motion_graphics.clean_piece_keys(piece["keys"], frames, fixes, f"{where} 조각 {i + 1}")
    return g


def apply_brief(edit, brief, words=PLAN_WORDS, grow=True):
    """(a cleaned edit layer with its new graphics held to the frame `brief` ({"frames", "graphics"}: a plan's,
    motion_plan.plan_frame, or the area's, area_brief), what that changed). A graphic of a name the frame has: on the
    frame's anchor; hidden outside its stretch, EDGE frames before and after it left to come in and go out; a mark at
    the frame's size within TOLERANCE and its first seen centre at the frame's place, an effect all in the frame's box
    and (`grow`) filling FILL of it; then shrunk into the canvas where it is past it (the canvas wins). Its moves and
    count are not fitted (graphic_warnings says these), nor graphics the frame has not got. The edit given is not
    changed; one with no graphic the frame names comes back equal. `words` name where the box and the anchor come
    from in the fixes: the plan's (PLAN_WORDS), or AREA_WORDS for the area's frame. With grow False (the area's: the
    designer drew where it goes, not how big it is) an effect is only made smaller to fit its box and put in its
    middle, never made bigger."""
    wanted = {g["name"]: g for g in brief["graphics"]}
    graphics = edit.get("graphics") or []
    if not any(g["name"] in wanted for g in graphics):
        return copy.deepcopy(edit), []
    out, fixes = copy.deepcopy(edit), []
    out["graphics"] = [_held(g, wanted[g["name"]], out["frames"], fixes, words, grow) if g["name"] in wanted else g
                       for g in out["graphics"]]
    return out, fixes


def _moves(g, frames):
    """{rise, fall, stay, spread, shake: whether the graphic does it} and the most pieces seen at once."""
    seen = motion_graphics._seen_at(g, motion_graphics._on_keys(g), frames)
    if not seen:
        return {}, 0
    r = motion_graphics.reference()["r"]

    def centres(pieces):
        return np.array([(c.min(axis=0) + c.max(axis=0)) / 2 for _, c in pieces]) / r

    def spread(pieces):
        c = centres(pieces)
        d = [np.hypot(*(a - b)) for i, a in enumerate(c) for b in c[i + 1:]]
        return float(np.mean(d)) if d else 0.0
    first, last = seen[0][1], seen[-1][1]
    dx, dy = centres(last).mean(axis=0) - centres(first).mean(axis=0)
    turns = 0
    for i, piece in enumerate(g["pieces"]):
        poses = [motion_graphics.values_at(piece["keys"], f) for f, pieces in seen if any(j == i for j, _ in pieces)]
        for n in ("x", "rotate"):
            steps = [b[n] - a[n] for a, b in zip(poses, poses[1:]) if abs(b[n] - a[n]) > 1e-6]
            turns = max(turns, sum(1 for a, b in zip(steps, steps[1:]) if (a > 0) != (b > 0)))
    does = {"rise": dy < -MOVED, "fall": dy > MOVED, "stay": abs(dx) <= MOVED and abs(dy) <= MOVED,
            "spread": spread(last) - spread(first) > MOVED, "shake": turns > TURNS}
    return does, max(len(pieces) for _, pieces in seen)


def graphic_warnings(g, b, frames):
    """What a made graphic g (held to its frame's graphic b: apply_brief) does off it, in Korean; only said: never seen
    within its stretch, smaller than its size or its box (the canvas won), another move than b's, fewer pieces seen
    at once than its count."""
    where = f"새 그림 {g['name']}"
    out = []
    shown = [f for f, _ in motion_graphics._seen_at(g, motion_graphics._on_keys(g), frames)]
    if not any(b["from"] <= f <= b["to"] for f in shown):
        out.append(f"{where}: 구간 안에서 보이지 않음 (연출안 {b['from']}~{b['to']}프레임)")
    if not shown:
        return out
    if b["kind"] == "mark":
        if b["size"] != OWN:   # (as drawn it has no size to fall short of)
            target, now = size_target(b["size"]), _mark_size(g, b["size"], frames)
            if now < (1 - TOLERANCE) * target:
                out.append(f"{where}: 고른 크기보다 작음(캔버스) ({now:.1f}r, 연출안 {SIZE_LABELS[b['size']]} "
                           f"{target:.1f}r)")
    else:
        ext, box = motion_graphics.graphic_extent(g, frames), b["box"]
        if ext[2] - ext[0] < FILL * (box[2] - box[0]) - 1e-6 and ext[3] - ext[1] < FILL * (box[3] - box[1]) - 1e-6:
            out.append(f"{where}: 고른 영역보다 작음(캔버스) (영역 {_list_text(box)})")
    does, most = _moves(g, frames)
    if not does.get(b["move"]):
        out.append(f"{where}: 움직임이 연출안({MOVE_LABELS[b['move']]})과 다름")
    if most < b["count"]:   # (more pieces than the count may be the parts of one thing: the flame's body and spark)
        out.append(f"{where}: 개수가 연출안({b['count']}개)보다 적음 (함께 보이는 조각 {most}개)")
    return out


# ---- the AI's paragraph of the area

def _list_text(values):
    return "[" + ", ".join(f"{v:g}" for v in values) + "]"


AREA_PARTS_TEXT = "The parts it covers are the ones to change."


def area_text(area, scoped=False):
    """The paragraph that tells the AI of the area the designer drew (ValueError, Korean, for a wrong area): where the
    new graphics go, and (`scoped`: the request carries the parts to change) AREA_PARTS_TEXT. With no parts to change
    (from scratch, 전체 다시) the area sets the new graphics' place alone."""
    area = clean_area(area)
    if area is None:
        raise ValueError("영역이 없습니다")
    text = f"New graphics go inside this area: anchor {area['anchor']}, box {_list_text(area['box'])} in r (y down)."
    return f"{text} {AREA_PARTS_TEXT}" if scoped else text
