"""The motion maker's brief (지시서): what the designer settles before a motion is made, and the form it is held in.

A brief is {"parts", "frames", "action", "feeling", "rows", "graphics", "steps", "repeat", "extra", "impossible",
"note"}:
  parts       worked out (brief_parts), never read: the parts the chips of the rows move (choice_parts: a gesture's
              every part, an accent's mark) and each new graphic, FIXED's order, then the marks and the graphics; the
              parts to change ([] the whole motion)
  frames      the length (a base keeps its own)
  action      what the motion does, in a line
  feeling     an existing feeling (motion_edit.FEELINGS) the face starts from, or None; only with a face row (FACE_ROWS)
              with a chip
  rows        {row: [choice, ...]} of ROWS, in its order: the chips (CHOICES) of each part the request moves, each a
              material the motion is made of. A row with no chip is the part left as it is (「안 바꿈」): it has no
              cells
  graphics    each new graphic of the motion, a mark or an effect (KINDS), with its anchor and, in r from the anchor
              (the eye radius; y down), a mark's place (`at`) and size (SIZES) or an effect's area (`box`: all it shows
              over the whole time it is seen), how it moves (MOVES), how many, and the frames it is shown from and to
              (worked out of the steps: the first to the last step its cell has words in)
  steps       the table of the motion's time: 1 to MAX_STEPS steps in order from frame 0 to the end with no gap and no
              overlap, each with a name, its frames, how its keys ease (STEP_EASES) and what each row and graphic does
              in it ("does": {row or "graphic:<name>": words}; a part with no cell rests in the step). A row's bar
              (brief_bars) is the stretch of its cells; a graphic is shown from the first step its cell is in to the
              last, the steps between too (a cell of SHOWN put in each of them)
  repeat      how many times the motion repeats what it does, or None
  extra       what else the designer asks, in a line
  impossible  what the request asks that cannot be made of the materials ({"asked", "why"}), as the AI read it
  note        what the AI read the request as
The AI fills it in a form of lists (BRIEF_SCHEMA: the rows and each step's cells as lists, "" and 0 for none);
clean_brief takes that form or the screen's (dicts, None) from either, as motion_edit.clean_edit takes the edit
layer: a wrong format or a name it does not know is refused (ValueError), the rest is cut, moved or turned and said.
A brief of the form before the steps (a "timeline" of bars) is refused (OLD_BRIEF). The server holds the made motion
to the brief within TOLERANCE (a mark's size, as a share) and TIMING_SLACK (the frames a row's bar may be off).

The designer may also draw one area on the preview (사용자 설정: {"anchor", "box"}, clean_area): the new graphics of the
make go inside it. seat_in_area puts the brief's new graphics there; area_brief makes a brief of it for a make that
asked for none. The parts it covers (COVER_PART or more of one of a part's pieces) are added to the parts to change by
the screen.

The designer may also bring one existing mark in (IMPORTABLE, clean_mark) as a new graphic to change: imported_graphic
copies its shape, mark_text tells the AI of it and ensure_mark_in_brief puts its graphic in a brief that has none.

The reference face's record (catalog/motion_graphics_reference.json) gives the sizes in r. It is read when it is
needed (motion_graphics.reference()), not when this module is imported.
"""
import copy
import functools
import json
import math

import numpy as np

import expressions
import face_channels as fc
import motion_edit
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
TIMING_SLACK = 6      # frames a row's bar may be off in the made motion before it is warned about
CHOICE_USED = 0.05    # a chip's channel is used when a key has it this far its way (brief_warnings)
ARM_USED = 5          # degrees a chip's elbow is used at when a key turns it its way
MAX_WHAT = 60         # characters of a graphic's one-line description
MAX_NOTE = 300
MAX_ACTION = 80       # characters of the action's line
MAX_EXTRA = 300
MAX_STEP_NAME = 20
MAX_DOES = 80         # characters of a step's cell
MAX_STEPS = 8
MAX_REPEAT = 8
MAX_IMPOSSIBLE = 6
MAX_ASK = 80          # characters of an ask that cannot be made, and of its why
REACH = motion_graphics.COORD + motion_graphics.MOVE   # |a value of an effect's box| in r: a shape and its move
COVER_PART = 0.5      # the area (사용자 설정) covers a part when it overlaps this share of one of its pieces, or more

KEYS = ("parts", "frames", "action", "feeling", "rows", "graphics", "steps", "repeat", "extra", "impossible", "note")
REQUIRED = tuple(k for k in KEYS if k != "parts")   # (the parts are worked out: a brief may come without them)
AREA_KEYS = ("anchor", "box")
GRAPHIC_KEYS = ("name", "what", "kind", "anchor", "at", "box", "size", "move", "count", "from", "to")
# the fields every graphic has, and those of a kind alone (the others are left as they are, not looked at); its
# stretch ("from", "to") is worked out of the steps, not read
GRAPHIC_ALWAYS = ("name", "what", "kind", "anchor", "move", "count")
GRAPHIC_OF_KIND = {"mark": ("at", "size"), "effect": ("box",)}
NEUTRAL = {"at": [0, 0], "box": [0, 0, 0, 0], "size": "mark"}   # what a field a kind does not use holds when left out
ROW_KEYS = ("row", "choices")
STEP_KEYS = ("name", "from", "to", "ease", "does")
CELL_KEYS = ("target", "text")
ASK_KEYS = ("asked", "why")
OLD_BRIEF = "지시서 형식이 바뀌었습니다. 지시서를 다시 만들어 주세요"

# ---- the rows of the brief and the chips of each: a chip is a material the motion is made of

ROWS = ("head", "body", "arm_L", "arm_R", "eyes", "brows", "mouth", "cheeks", "accents")
ROW_LABELS = {"head": "고개", "body": "몸", "arm_L": "왼팔", "arm_R": "오른팔", "eyes": "눈", "brows": "눈썹", "mouth": "입",
              "cheeks": "볼", "accents": "곁들임"}
FACE_ROWS = ("eyes", "brows", "mouth", "cheeks")   # the rows a feeling goes with
STEP_EASES = ("smooth", "snap")
STEP_EASE_LABELS = {"smooth": "부드럽게", "snap": "튕기듯"}
WHOLE_STEP = "전체"   # the name of the one step a brief with none is given
SHOWN = "보임"        # the cell of a graphic shown in a step it has no words in


def _ch(name, sign=1):
    """A face channel (motion_edit.CHANNELS) a chip uses, the way it goes: 1, -1, or 0 either way."""
    return ("channel", name, sign)


def _row(*chips):
    """{id: {"label", "uses"}} of (id, label, use, ...)."""
    return {c[0]: {"label": c[1], "uses": tuple(c[2:])} for c in chips}


# {row: {choice: {"label", "uses"}}}: each use is ("channel", name, sign), ("gesture", name), ("effect", name),
# ("arm", key of motion_edit.ARMS, sign) or ("mark", clip). A gesture's chip is in the row of the part it is for; it
# moves more (gesture_parts)
CHOICES = {
    "head": _row(("nod", "끄덕", _ch("head_nod", 0)), ("tilt", "갸웃", _ch("head_tilt", 0)),
                 ("turn", "돌림", _ch("head_turn", 0)), ("lift", "들기", _ch("head_pitch", -1)),
                 ("lower", "숙이기", _ch("head_pitch", 1)), ("look_side", "시선 옆", _ch("gaze_x", 0)),
                 ("look_vertical", "시선 위아래", _ch("gaze_y", 0)), ("g_nod", "몸짓 끄덕", ("gesture", "nod")),
                 ("g_shake", "도리도리", ("gesture", "shake")), ("g_look_around", "두리번", ("gesture", "look_around"))),
    "body": _row(("g_hop", "깡충", ("gesture", "hop")), ("g_celebrate", "축하", ("gesture", "celebrate")),
                 ("g_sway", "살랑살랑", ("gesture", "sway"))),
    "arm_L": _row(("raise", "바깥으로 들기", ("arm", "fore_L", 1)), ("fold", "몸 앞으로 접기", ("arm", "fore_L", -1))),
    "arm_R": _row(("raise", "바깥으로 들기", ("arm", "fore_R", -1)), ("fold", "몸 앞으로 접기", ("arm", "fore_R", 1)),
                  ("g_wave", "손 흔들기", ("gesture", "wave"))),
    "eyes": _row(("wide", "크게 뜸", _ch("eyes_wide")), ("smile", "웃는 눈", _ch("eye_smile")),
                 ("blink", "깜빡임", _ch("blink")), ("wink", "윙크", _ch("wink")),
                 ("squint", "가늘게", _ch("squint_L"), _ch("squint_R")), ("heavy", "졸린 눈", _ch("lid_heavy")),
                 ("angry", "화난 눈", _ch("lid_angry")), ("sad", "슬픈 눈", _ch("lid_sad")),
                 ("teary", "그렁그렁", _ch("teary")), ("e_heart_eyes", "하트 눈", ("effect", "heart_eyes")),
                 ("e_spiral_eyes", "나선 눈", ("effect", "spiral_eyes")), ("e_welling", "눈물 고임", ("effect", "welling")),
                 ("e_tears", "눈물 흘림", ("effect", "tears")), ("e_dark_circles", "다크서클", ("effect", "dark_circles")),
                 ("e_fear_shade", "무서움 그림자", ("effect", "fear_shade")),
                 ("e_fear_lines", "무서움 선", ("effect", "fear_lines"))),
    "brows": _row(("raise", "올림", _ch("brow_raise")), ("low", "내림", _ch("brow_low")),
                  ("angry", "화남", _ch("brow_angry")), ("sad", "슬픔", _ch("brow_sad")),
                  ("quirk", "한쪽 올림", _ch("brow_quirk"))),
    "mouth": _row(("smile", "웃음", _ch("smile")), ("open", "크게 벌림", _ch("mouth_open")), ("oh", "오", _ch("mouth_oh")),
                  ("pout", "삐죽", _ch("pout")), ("tongue", "혀", _ch("tongue_out")), ("press", "꾹 다묾", _ch("press_lips")),
                  ("sad", "시무룩", _ch("mouth_sad"), _ch("frown")), ("smirk", "히죽", _ch("smirk")),
                  ("grimace", "이 악묾", _ch("grimace")), ("e_drool", "침", ("effect", "drool"))),
    "cheeks": _row(("blush", "홍조", _ch("blush")), ("flush", "붉어짐", _ch("flush_red")),
                   ("raise", "볼 올림", _ch("cheek_raise"))),
    "accents": _row(("sweat", "관자놀이 땀", ("mark", "sweat")), ("sigh", "입김", ("mark", "sigh")),
                    ("heartbeat", "가슴 두근", ("mark", "heartbeat")), ("wink_star", "윙크 별", ("mark", "wink_star"))),
}


def _check_choices():
    """Each material a chip uses is one there is (asserted when the module is imported)."""
    there = {"channel": motion_edit.CHANNELS, "gesture": rig_pose.GESTURES, "effect": rig_pose.EFFECTS,
             "arm": motion_edit.ARMS, "mark": rig_pose.MARK_CLIPS}
    assert tuple(CHOICES) == ROWS and set(ROW_LABELS) == set(ROWS)
    for row, choices in CHOICES.items():
        for choice, c in choices.items():
            for use in c["uses"]:
                assert use[1] in there[use[0]], (row, choice, use)


_check_choices()

# every chip id of every row, each once (ROWS' order): the AI may name no other (BRIEF_SCHEMA); one of another row's
# is dropped from a row (clean_brief), one of none refused
CHIP_IDS = tuple(dict.fromkeys(c for row in ROWS for c in CHOICES[row]))


@functools.cache
def gesture_parts(name):
    """The parts a gesture (rig_pose.GESTURES) moves, FIXED's order: those of the tracks it plays in a made motion
    (motion_edit.gesture_tracks)."""
    bones, shown = motion_edit.gesture_tracks(motion_edit._gesture(name))
    parts = {motion_parts.part_of_track(t) for t in (*bones, *shown)} - {None}
    return tuple(p for p in motion_parts.FIXED if p in parts)


def choice_parts(row, choice):
    """The parts a chip moves: a gesture's (gesture_parts), an accent's mark ("mark:<clip>"), else its row's."""
    uses = CHOICES[row][choice]["uses"]
    gesture = next((u[1] for u in uses if u[0] == "gesture"), None)
    if gesture is not None:
        return gesture_parts(gesture)
    marks = tuple(f"mark:{u[1]}" for u in uses if u[0] == "mark")
    return marks or (row,)


def page_choices():
    """The rows and their chips as the screen shows them ({"rows": [{"id", "label", "choices": [{"id", "label",
    "also"}]}], "feelings": [{"id", "label"}]}): `also` names the other parts a chip moves (a gesture's) as the rows
    are named (ROW_LABELS), the feelings are motion_edit.FEELINGS."""
    def also(row, choice):
        return [_target_label(p) for p in choice_parts(row, choice) if p != row and not p.startswith("mark:")]
    return {"rows": [{"id": row, "label": ROW_LABELS[row],
                      "choices": [{"id": c, "label": v["label"], "also": also(row, c)}
                                  for c, v in CHOICES[row].items()]} for row in ROWS],
            "feelings": [{"id": k, "label": v} for k, v in motion_edit.FEELINGS.items()]}

MOVE_TEXT = {"rise": "rises", "fall": "falls", "stay": "stays in place", "spread": "spreads outward",
             "shake": "shakes"}
SIZE_TEXT = {"half": "half as big as the middle existing mark", "mark": "as big as the middle existing mark",
             "double": "twice as big as the middle existing mark", "head": "as wide as the head",
             OWN: "the size it is drawn in; the studio does not resize it (the mark the designer brought in has it)"}


def _schema():
    """The answer's form: every field required, none optional (as motion_graphics.GRAPHICS_SCHEMA). A field a kind
    does not use is [0, 0] / [0, 0, 0, 0] / "mark". The rows and each step's cells are lists (an object's keys cannot
    be named in it), no feeling is "" and no repeat 0; the parts and a graphic's stretch are not asked for (worked out
    of the rows and the steps)."""
    num, whole = {"type": "number"}, {"type": "integer"}

    def obj(props, about=None):
        out = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
        return {**out, "description": about} if about else out

    def arr(items, about=None):
        out = {"type": "array", "items": items}
        return {**out, "description": about} if about else out
    graphic = obj({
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
    text = {"type": "string"}
    chips = "; ".join(f"{row}: {', '.join(CHOICES[row])}" for row in ROWS)
    row = obj({"row": {"type": "string", "enum": list(ROWS)},
               "choices": arr({"type": "string", "enum": list(CHIP_IDS)}, f"the row's chips, of its own: {chips}")})
    cell = obj({"target": {"type": "string", "description": "a row id of the rows, or graphic:<name>"},
                "text": {**text, "description": f"what it does in the step, in a few words (at most {MAX_DOES} "
                                                "characters)"}})
    step = obj({"name": {**text, "description": f"the step's name, a word or two (at most {MAX_STEP_NAME} characters)"},
                "from": whole, "to": whole,
                "ease": {"type": "string", "enum": list(STEP_EASES),
                         "description": "smooth: eased in and out; snap: quick, as if bouncing"},
                "does": arr(cell, "what each row and each graphic does in the step; a row left out rests in it, a "
                                  "graphic is shown from the first step it has a cell in to the last, the steps "
                                  "between too")})
    ask = obj({"asked": {**text, "description": f"what is asked, in Korean (at most {MAX_ASK} characters)"},
               "why": {**text, "description": f"why it cannot be made, in Korean (at most {MAX_ASK} characters)"}})
    return obj({
        "frames": whole,
        "action": {**text, "description": f"what the motion does, in a line (at most {MAX_ACTION} characters)"},
        "feeling": {"type": "string", "enum": ["", *motion_edit.FEELINGS],
                    "description": "the existing feeling the face starts from, \"\" for none (only with a row of the "
                                   "face: " + ", ".join(FACE_ROWS) + ")"},
        "rows": arr(row, "a row for each part the request moves, only those; a row with no chip is the part left as "
                         "it is"),
        "graphics": arr(graphic, "the new graphics of the motion (marks and effects), none if it needs none"),
        "steps": arr(step, f"the steps in time, 1 to {MAX_STEPS}: the first from frame 0, each from where the one "
                           "before ended, the last to the end"),
        "repeat": {**whole, "description": f"how many times what it does repeats, 0 for none (at most {MAX_REPEAT})"},
        "extra": {**text, "description": f"what else the designer asked, in a line (at most {MAX_EXTRA} characters)"},
        "impossible": arr(ask, f"what the request asks that cannot be made of these materials, at most "
                               f"{MAX_IMPOSSIBLE}; none if all of it can"),
        "note": {**text, "description": "how the request was read, in a sentence"}})


BRIEF_SCHEMA = _schema()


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
    which the steps give (a stretch given is not read). A name an earlier graphic has (`used`, which takes the name)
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
    out["from"] = out["to"] = None   # (the steps give them: clean_brief)
    return out


def _pairs(x, where, keys):
    """[(key, value)] of a dict, or of a list of objects of the two `keys` (the AI's form)."""
    if isinstance(x, dict):
        return list(x.items())
    if isinstance(x, list):
        return [(o[keys[0]], o[keys[1]]) for o in (_obj(o, f"{where} {i + 1}", keys, keys) for i, o in enumerate(x))]
    raise ValueError(f"{where}: 목록이나 객체여야 합니다 ({_short(x)})")


def _row_in_scope(row, scope):
    """Whether a row is within the designer's scope (a list of parts; [] limits nothing): a part's row by its part, the
    accents by any of their marks."""
    return not scope or any(motion_parts.in_scope(p, scope) for c in CHOICES[row] for p in _own_parts(row, c))


def _own_parts(row, choice):
    """The parts a chip is of itself: an accent's mark, else its row (a gesture's other parts are not: the chip is its
    row's, and the screen names the other parts it moves under it)."""
    return tuple(p for p in choice_parts(row, choice) if p.startswith("mark:")) or (row,)


def _chip_name(chip):
    """A chip id as the screen names it: its label when every row that has it labels it alike, else the id."""
    labels = {CHOICES[row][chip]["label"] for row in ROWS if chip in CHOICES[row]}
    return labels.pop() if len(labels) == 1 else chip


def _rows(rows, scope, fixes):
    """({row: [chip, ...]} in ROWS' order, each chip once; the rows left out for the scope). A row not known, or a chip
    of no row (CHIP_IDS), is refused; a chip of another row is left out of this one, a row named twice is the first, a
    row outside the scope (and an accent whose mark is) is left out; said."""
    got, gone = {}, set()
    for row, chips in _pairs(rows, "줄", ROW_KEYS):
        if not isinstance(row, str) or row not in CHOICES:
            raise ValueError(f"줄: 모르는 줄입니다 ({_short(row)})")
        where = f"줄 {ROW_LABELS[row]}"
        out = []
        for c in _list(chips, f"{where}의 선택지"):
            if not isinstance(c, str) or c not in CHIP_IDS:
                raise ValueError(f"{where}: 모르는 선택지입니다 ({_short(c)})")
            if c not in CHOICES[row]:
                fixes.append(f"{where}: {_chip_name(c)} 칩은 이 줄의 칩이 아니라 뺌")
            elif c not in out:
                out.append(c)
        if row in got or row in gone:
            fixes.append(f"{where}: 같은 줄이 둘 이상이라 앞의 것만 둠")
            continue
        if not _row_in_scope(row, scope):
            fixes.append(f"{where}: 고칠 범위에 없어 뺌")
            gone.add(row)
            continue
        if scope:
            for c in [c for c in out if not all(motion_parts.in_scope(p, scope) for p in _own_parts(row, c))]:
                fixes.append(f"{where}: {CHOICES[row][c]['label']}은(는) 고칠 범위에 없어 뺌")
                out.remove(c)
        got[row] = out
    return {row: got[row] for row in ROWS if row in got}, gone


def _feeling(feeling, rows, fixes):
    """The feeling (motion_edit.FEELINGS) or None ("" too); one not known is refused, one with no face row with a chip
    left out, said."""
    if feeling is None or feeling == "":
        return None
    if not isinstance(feeling, str) or feeling not in motion_edit.FEELINGS:
        raise ValueError(f"표정 바탕: 모르는 감정입니다 ({_short(feeling)})")
    if not any(rows.get(r) for r in FACE_ROWS):
        fixes.append(f"표정 바탕: {motion_edit.FEELINGS[feeling]} 뺌 (칩을 고른 얼굴 줄(눈·눈썹·입·볼)이 없음)")
        return None
    return feeling


def _target_label(target):
    return ROW_LABELS[target] if target in ROW_LABELS else motion_parts.label(target)


def _cells(does, where):
    """[(target, words)] of a step's cells, their form checked: a target or words that are no text are refused (a
    target that names nothing the brief has is left to _does, which leaves it out)."""
    out = []
    for target, words in _pairs(does, f"{where}의 칸", CELL_KEYS):
        if not isinstance(target, str):
            raise ValueError(f"{where}: 칸의 대상은 글이어야 합니다 ({_short(target)})")
        if not isinstance(words, str):
            raise ValueError(f"{where} {_cell_label(target)} 칸: 글이어야 합니다 ({_short(words)})")
        out.append((target, words))
    return out


def _cell_label(target):
    """A cell's target as the screen names it: a row's label, a graphic's "새 그림 <name>", else the target as given
    (short)."""
    if target in ROW_LABELS:
        return ROW_LABELS[target]
    name = target[len("graphic:"):] if target.startswith("graphic:") else None
    return motion_parts.label(target) if name and motion_graphics.NAME.fullmatch(name) else _short(target)


def _does(cells, where, rows, gone, names, idle, fixes):
    """A kept step's cells {target: words} (of _cells): a row's of the brief's rows with a chip or a graphic's of its
    graphics (`names`). A cell with no words is none; one named twice is the first, one of a row or a graphic the
    brief has not got, or of a target that is neither (mark:sweat), is left out (said; a row left out for the scope
    silently: that row is said; a row with no chip silently, put in `idle`: said once for the row), its words cut to
    MAX_DOES."""
    out = {}
    for target, words in cells:
        graphic = target.startswith("graphic:")
        said = f"{where}: {_cell_label(target)} 칸"
        if not words.strip() or target in gone:
            continue
        if not graphic and target in rows and not rows[target]:
            idle.add(target)
        elif target in out:
            fixes.append(f"{said}이 둘 이상이라 앞의 것만 둠")
        elif graphic and target[len("graphic:"):] not in names:
            fixes.append(f"{said}은 지시서에 없는 새 그림이라 뺌")
        elif not graphic and target not in ROW_LABELS:
            fixes.append(f"{said}은 지시서에 없는 대상이라 뺌")
        elif not graphic and target not in rows:
            fixes.append(f"{said}은 그 줄이 없어 뺌")
        else:
            out[target] = _text(words, MAX_DOES, said, fixes)
    return out


def _whole_step(frames):
    return {"name": WHOLE_STEP, "from": 0, "to": frames, "ease": "smooth", "does": {}}


def _steps(steps, frames, rows, gone, names, fixes):
    """The steps in order from 0 to `frames`, no gap and no overlap, at most MAX_STEPS. An ease not known, or a cell
    of a wrong form (_cells), is refused. A step the wrong way round is turned, one of no length left out, one past the
    length cut to it (one with nothing in it left out); each then starts where the one before ends (the first at 0),
    one inside the one before left out; the last ends at the length; none is one step of the whole. Each change said.
    The cells of the steps kept are then cleaned (_does: the cells of a step left out are not looked at past their
    form), the
    cells of a row with no chip left out and said once for the row."""
    out = []
    for i, s in enumerate(_list(steps, "단계")):
        s = _obj(s, f"단계 {i + 1}", STEP_KEYS, STEP_KEYS)
        name = _text(s["name"], MAX_STEP_NAME, f"단계 {i + 1} 이름", fixes)
        where = f"단계 {name}" if name.strip() else f"단계 {i + 1}"
        if s["ease"] not in STEP_EASES:
            raise ValueError(f"{where}: 들어가는 방식(ease)은 " + ", ".join(
                f"{e}({STEP_EASE_LABELS[e]})" for e in STEP_EASES) + f" 중 하나여야 합니다 ({_short(s['ease'])})")
        a, b = _whole(s["from"], f"{where}: 시작"), _whole(s["to"], f"{where}: 끝")
        cells = _cells(s["does"], where)
        if a > b:
            fixes.append(f"{where}: {a}~{b} → {b}~{a}프레임 (거꾸로라 뒤집음)")
            a, b = b, a
        if a == b:
            fixes.append(f"{where}: 길이가 0이라 뺌")
            continue
        lo, hi = min(max(a, 0), frames), min(max(b, 0), frames)
        if lo >= hi:
            fixes.append(f"{where}: {a}~{b}프레임이 길이(0~{frames}프레임) 안에 없어 뺌")
            continue
        if (lo, hi) != (a, b):
            fixes.append(f"{where}: {a}~{b} → {lo}~{hi}프레임 (길이 0~{frames}프레임 안으로)")
        out.append({"name": name, "from": lo, "to": hi, "ease": s["ease"], "cells": cells, "where": where})
    out.sort(key=lambda s: (s["from"], s["to"]))
    kept = []
    for s in out:
        start = kept[-1]["to"] if kept else 0
        if s["to"] <= start:
            fixes.append(f"{s['where']}: 앞 단계와 겹쳐 뺌 (앞 단계가 {start}프레임까지)")
            continue
        if s["from"] != start:
            fixes.append(f"{s['where']}: 시작 {s['from']} → {start}프레임 (단계는 0프레임부터 빈틈·겹침 없이 이어짐)")
            s["from"] = start
        kept.append(s)
    if len(kept) > MAX_STEPS:
        fixes.append(f"단계 {len(kept)}개 → {MAX_STEPS}개 (상한이라 뒤의 것을 뺌)")
        kept = kept[:MAX_STEPS]
    if not kept:
        fixes.append(f"단계: 남은 단계가 없어 처음부터 끝까지 한 단계({WHOLE_STEP})로 둠")
        return [_whole_step(frames)]
    if kept[-1]["to"] != frames:
        fixes.append(f"{kept[-1]['where']}: 끝 {kept[-1]['to']} → {frames}프레임 (마지막 단계는 끝까지)")
        kept[-1]["to"] = frames
    idle = set()
    done = [{"name": s["name"], "from": s["from"], "to": s["to"], "ease": s["ease"],
             "does": _does(s["cells"], s["where"], rows, gone, names, idle, fixes)} for s in kept]
    fixes += [f"{ROW_LABELS[row]} 칸: 칩이 없는 줄(안 바꿈)이라 칸을 뺌" for row in ROWS if row in idle]
    return done


def _stretch(steps, target):
    """(from, to) of the steps a target's cell has words in, the first to the last; None if none."""
    on = [s for s in steps if target in s["does"]]
    return (on[0]["from"], on[-1]["to"]) if on else None


def _repeat(repeat, fixes):
    """The times it repeats, within 1..MAX_REPEAT, or None (0 too); said when cut."""
    if repeat is None:
        return None
    times = _whole(repeat, "반복")
    if times <= 0:
        if times < 0:
            fixes.append(f"반복: {times} → 없음 (0보다 작음)")
        return None
    if times > MAX_REPEAT:
        fixes.append(f"반복: {times} → {MAX_REPEAT}번 (상한)")
        return MAX_REPEAT
    return times


def _impossible(asks, fixes):
    """The asks that cannot be made, at most MAX_IMPOSSIBLE, each's texts cut to MAX_ASK; said."""
    asks = _list(asks, "만들 수 없는 항목")
    if len(asks) > MAX_IMPOSSIBLE:
        fixes.append(f"만들 수 없는 항목 {len(asks)}개 → {MAX_IMPOSSIBLE}개 (상한이라 뒤의 것을 뺌)")
        asks = asks[:MAX_IMPOSSIBLE]
    out = []
    for i, a in enumerate(asks):
        a = _obj(a, f"만들 수 없는 항목 {i + 1}", ASK_KEYS, ASK_KEYS)
        out.append({k: _text(a[k], MAX_ASK, f"만들 수 없는 항목 {i + 1}", fixes) for k in ASK_KEYS})
    return out


def brief_parts(brief):
    """The parts a brief changes: those the chips of its rows move (choice_parts), FIXED's order, then the marks as
    the chips name them, then each new graphic ("graphic:<name>")."""
    moved = [p for row, chips in brief["rows"].items() for c in chips for p in choice_parts(row, c)]
    marks = [p for p in dict.fromkeys(moved) if p.startswith("mark:")]
    return [p for p in motion_parts.FIXED if p in moved] + marks + [f"graphic:{g['name']}" for g in brief["graphics"]]


def brief_bars(brief):
    """[{"target", "from", "to"}]: for each row of a part (FIXED) with a chip, in the rows' order, the stretch of the
    steps its cell has words in (none when no cell has)."""
    out = []
    for row, chips in brief["rows"].items():
        span = _stretch(brief["steps"], row) if chips and row in motion_parts.FIXED else None
        if span:
            out.append({"target": row, "from": span[0], "to": span[1]})
    return out


def makeable(brief):
    """Whether a brief has anything to make: a row with a chip, or a new graphic."""
    return any(brief["rows"].values()) or bool(brief["graphics"])


def clean_brief(brief, base, scope=None):
    """(a cleaned brief, what it fixed) from a brief the screen sent (dicts) or the AI gave (lists: BRIEF_SCHEMA).
    Only a wrong format (a type, a value that is no number), a name it does not know (a row, a chip of no row, a
    feeling, an ease, an anchor, a size, a kind, a move) and a brief of the old form (a "timeline": OLD_BRIEF) are
    refused (ValueError, in Korean); the rest is fitted and said. A length other than the base's is the base's (a
    base keeps its length), one from rest is cut into motion_edit.FRAMES; a chip of another row is left out of its
    row; a row outside the designer's `scope` (a list of parts; None or [] limits nothing) is left out with its cells;
    a feeling with no face row with a chip is left out; the steps are put in order from 0 to the end (_steps); a cell
    of a row or a graphic the brief has not got, of a target that is neither, or of a row with no chip, is left out;
    a graphic is shown from the first step its cell has words in to the last (a
    cell of SHOWN put in a step between with none), one with none in every step (a cell of SHOWN put in each); a
    mark's place and an effect's box are cut into their reach (a box's sides sorted, one with no width
    made a mark wide); a name an earlier graphic has is renamed (the cells keep pointing at the first); what is over a
    limit of number or length (the graphics, the steps, a graphic's count, the repeats, the asks, a text) is cut. The
    parts and the graphics' stretches given are not read: they are worked out (brief_parts, the steps).
    A field a graphic's kind does not use (a mark's box, an effect's at and size) is not looked at and is kept."""
    if isinstance(brief, dict) and "timeline" in brief:
        raise ValueError(OLD_BRIEF)
    b = _obj(brief, "지시서", KEYS, REQUIRED)
    fixes = []
    frames = _whole(b["frames"], "길이")
    if base is not None:
        if frames != base.frames:
            fixes.append(f"길이: {frames}프레임 → {base.frames}프레임 (베이스 길이)")
        frames = base.frames
    else:
        cut = min(max(frames, motion_edit.FRAMES[0]), motion_edit.FRAMES[1])
        if cut != frames:
            lo, hi = motion_edit.FRAMES
            fixes.append(f"길이: {frames}프레임 → {cut}프레임 ({lo}~{hi}프레임 안으로)")
            frames = cut
    action = _text(b["action"], MAX_ACTION, "동작", fixes)
    rows, gone = _rows(b["rows"], scope or [], fixes)
    feeling = _feeling(b["feeling"], rows, fixes)
    graphics = _list(b["graphics"], "새 그림")
    if len(graphics) > motion_graphics.MAX_GRAPHICS:
        fixes.append(f"새 그림 {len(graphics)}개 → {motion_graphics.MAX_GRAPHICS}개 (상한이라 뒤의 것을 뺌)")
        graphics = graphics[:motion_graphics.MAX_GRAPHICS]
    used = set()
    graphics = [_graphic(g, i, used, fixes) for i, g in enumerate(graphics)]
    steps = _steps(b["steps"], frames, rows, gone, used, fixes)
    for g in graphics:
        target = f"graphic:{g['name']}"
        on = [i for i, s in enumerate(steps) if target in s["does"]]
        if not on:
            fixes.append(f"새 그림 {g['name']}: 보이는 단계가 없어 모든 단계에 「{SHOWN}」을 채움 (처음부터 끝까지 보임)")
            gap = steps
        else:
            gap = [s for s in steps[on[0]:on[-1] + 1] if target not in s["does"]]
            if gap:
                fixes.append(f"새 그림 {g['name']}: 칸이 빈 단계도 보임 (처음 칸~마지막 칸)")
        for s in gap:
            s["does"][target] = SHOWN
        g["from"], g["to"] = _stretch(steps, target)
    out = {"parts": [], "frames": frames, "action": action, "feeling": feeling, "rows": rows, "graphics": graphics,
           "steps": steps, "repeat": _repeat(b["repeat"], fixes), "extra": _text(b["extra"], MAX_EXTRA, "추가 지시", fixes),
           "impossible": _impossible(b["impossible"], fixes), "note": _text(b["note"], MAX_NOTE, "메모", fixes)}
    out["parts"] = brief_parts(out)
    return out, fixes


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
    the anchor, y down; the same box an effect of the brief has), checked; None is None. It is the screen's own value,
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
    """A new graphic as the screen starts it (a "+ new graphic" and a change of kind): the marks' spot with no move
    and one piece, shown all through. A mark sits where the existing marks do, at the size of one; an effect has the
    square of twice that around the place, as its area."""
    if kind not in KINDS:
        raise ValueError(f"종류(kind)는 {', '.join(KINDS)} 중 하나여야 합니다 ({_short(kind)})")
    half = size_target("double") / 2
    return {"name": name, "what": what, "kind": kind, "anchor": "spot", "at": [0, 0],
            "box": [-half, -half, half, half] if kind == "effect" else [0, 0, 0, 0], "size": "mark",
            "move": "stay", "count": 1, "from": 0, "to": frames}


# ---- the area the designer drew (사용자 설정): where the new graphics go

AREA_SAID = "사용자 설정의 박스"
# what a fix of apply_brief names as where the box, its middle and the anchor come from: the brief's, or the area's
# when a make with no brief is held to the area (area_brief)
BRIEF_WORDS = {"box": "지시서의 영역", "middle": "지시서 영역의 가운데", "anchor": "지시서의 기준점"}
AREA_WORDS = {"box": AREA_SAID, "middle": f"{AREA_SAID} 가운데", "anchor": f"{AREA_SAID}의 기준점"}


MARK_FILLS = f"가져온 기호는 {AREA_SAID}에 맞춰 효과처럼 채움"


def _seat_effect(g, area, fixes):
    """The brief's graphic g (changed here) as an effect whose box is the area: a mark is turned into one (its place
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


def seat_in_area(brief, area, fresh, mark=None):
    """(the brief with its graphics named in `fresh` (the new ones of this make) seated in the area; what that changed,
    a line for each thing changed). An effect gets the area's anchor and its box as its own, and so does the graphic of
    the mark the designer brought in (`mark`, a key of IMPORTABLE, or None), made an effect (_seat_effect: the
    designer sized it by the box, so the make fills the box with it as with an effect); another mark gets the area's
    anchor, the middle of the box as its place (kept within the reach of a mark's place) and, for its size, "mark"
    (half a mark where the box's diagonal is less than a mark across). The other graphics and fields are the brief's.
    The brief given is not changed; with no area (None) nothing is."""
    out, fixes = copy.deepcopy(brief), []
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
    """A brief to hold a make to when the designer drew an area and asked for no brief (바로 만들기): each graphic of
    the answer given (a list of graphics; those with no valid name are left out, at most motion_graphics.MAX_GRAPHICS)
    is an effect whose box is the area, shown through all the `frames` (default_graphic, with the area's anchor and
    box); the rest of the brief's form empty (no parts, rows or steps: only the length and the graphics are read).
    It is not a cleaned brief. apply_brief takes it as it is (with AREA_WORDS, so the fixes name the area, and grow
    False): the new graphics come inside the area, made smaller when they are bigger than it (never bigger), and the
    other graphics are not touched. ValueError (Korean) for no area or a wrong one."""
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
    return {"parts": [], "frames": frames, "action": "", "feeling": None, "rows": {}, "graphics": graphics, "steps": [],
            "repeat": None, "extra": "", "impossible": [], "note": ""}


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


def ensure_mark_in_brief(brief, mark, area):
    """(the brief with the graphic of the mark the designer brought in (IMPORTABLE[mark]) in it; what that changed, a
    line for each thing changed). The server calls it after seat_in_area (given the mark: it seats this graphic as
    below when it is among the new ones), so a graphic seated already is not changed or said again.
    A graphic of that name the brief has already: with an area it is made an effect whose box is the area
    (_seat_effect: the area's anchor and box, each change said; held to the brief, the make fills the box with it);
    with no area it is left as it is. Else it is added (default_graphic), shown in every step (a cell of SHOWN in each)
    and so all through; where the brief is full (motion_graphics.MAX_GRAPHICS) the last graphic is left out for it (the
    designer picked this one), with its cells. The parts are worked out again (brief_parts: the added graphic among
    them, the one left out not). With no area it is added as a mark on the
    mark's own anchor, of its own size (OWN: apply_brief does not resize it), where it is drawn (its first seen
    centre, in r from the anchor), so holding the made motion to the brief changes nothing in it. With an area
    (clean_area's form) it is added as an effect of the area's anchor and box, said in the one line that adds it. The
    brief given is not changed; with no mark (None) nothing is. ValueError (Korean) for a mark that cannot be brought
    in or an area that is wrong."""
    out, fixes = copy.deepcopy(brief), []
    if clean_mark(mark) is None:
        return out, fixes
    area = clean_area(area)
    name, label = IMPORTABLE[mark], mark_label(mark)
    have = next((g for g in out["graphics"] if g["name"] == name), None)
    if have is not None:
        if area is not None:
            _seat_effect(have, area, fixes)
        return out, fixes
    where = f"새 그림 {name}"
    if len(out["graphics"]) >= motion_graphics.MAX_GRAPHICS:
        last = out["graphics"].pop()["name"]
        for s in out["steps"]:
            s["does"].pop(f"graphic:{last}", None)
        fixes.append(f"새 그림 {last}: 뺌 (상한 {motion_graphics.MAX_GRAPHICS}개에 디자이너가 가져온 기호 {label}의 "
                     "자리를 냄)")
    if area is not None:
        g = {**default_graphic(name, label, "effect", out["frames"]), "anchor": area["anchor"],
             "box": list(area["box"])}
        fixes.append(f"{where}: 지시서에 없어 디자이너가 가져온 기호 {label}의 모양으로 더함 (기준점 {g['anchor']}, "
                     f"{MARK_FILLS})")
    else:
        drawn = imported_graphic(mark, out["frames"], None)
        g = default_graphic(name, label, "mark", out["frames"])
        g["anchor"], g["size"] = drawn["anchor"], OWN
        g["at"] = [round(v, 3) + 0.0 for v in _first_centre(drawn, out["frames"])]
        fixes.append(f"{where}: 지시서에 없어 디자이너가 가져온 기호 {label}의 모양으로 더함 (기준점 {g['anchor']}, "
                     "그려진 크기와 자리 그대로)")
    out["graphics"].append(g)
    for s in out["steps"]:
        s["does"][f"graphic:{name}"] = SHOWN
    out["parts"] = brief_parts(out)
    return out, fixes


def own_only_imported(brief, mark):
    """(the brief with each mark of size OWN other than the graphic of the mark brought in (IMPORTABLE[mark]; every
    one with no mark, None) at the size "mark"; what that changed, a line for each). Only the mark brought in has a
    drawing whose size it keeps: clean_brief takes OWN on any mark (it does not know the mark), the server calls this
    after it. An effect's size is not looked at. The brief given is not changed."""
    out, fixes = copy.deepcopy(brief), []
    imported = IMPORTABLE[clean_mark(mark)] if mark is not None else None
    for g in out["graphics"]:
        if g["kind"] == "mark" and g["size"] == OWN and g["name"] != imported:
            fixes.append(f"새 그림 {g['name']}: 크기 {SIZE_LABELS[OWN]} → {SIZE_LABELS['mark']} "
                         "(원래 크기는 가져온 기호만 씀)")
            g["size"] = "mark"
    return out, fixes


# ---- the made motion held to the brief

EDGE = 2            # frames a graphic may come in before its stretch and go out after it (hidden outside them)
PLACE_SLACK = 0.1   # r a mark's first seen centre may be off its place before it is moved there
FILL = 0.75         # an effect fills its box this much (its width or its height) at least
MARGIN = 0.01       # r an effect is fitted inside its box by (the shapes' two decimals, the keys' three)
OFF_REST = 1e-3     # a track this far from its rest value has left it (a row's bar's start and end)
MOVED = 0.5         # r a graphic's centre (or its pieces' spread) changes by to count as rising, falling, spreading
TURNS = 2           # a piece whose x or rotate turns back more often than this shakes

SIZE_LABELS = {"half": "기호의 ½", "mark": "기호만큼", "double": "기호의 2배", "head": "머리만큼", OWN: "원래 크기"}
MOVE_LABELS = {"rise": "솟아오름", "fall": "떨어짐", "stay": "제자리", "spread": "퍼짐", "shake": "흔들림"}


def sized(brief):
    """The names of the brief's graphics: their size is the brief's (a mark's size, an effect's box), so they are not
    warned of as bigger than the existing marks."""
    return frozenset(g["name"] for g in brief["graphics"])


def prepare(answer, brief):
    """(the AI's answer, before clean_edit, with the brief's length and each graphic named in the brief on its anchor;
    what that changed). The answer given is not changed. A graphic not of the form is left for clean_edit to refuse."""
    out, fixes = copy.deepcopy(answer), []
    if not isinstance(out, dict):
        return out, fixes
    if out.get("frames") != brief["frames"]:
        fixes.append(f"길이 {_short(out.get('frames'))} → {brief['frames']}프레임 (지시서의 길이)")
        out["frames"] = brief["frames"]
    anchors = {g["name"]: g["anchor"] for g in brief["graphics"]}
    graphics = out.get("graphics")
    for g in graphics if isinstance(graphics, list) else []:
        if isinstance(g, dict) and isinstance(g.get("name"), str) and g["name"] in anchors \
                and g.get("anchor") != anchors[g["name"]]:
            fixes.append(f"그림 {g['name']}: 기준점 {_short(g.get('anchor'))} → {anchors[g['name']]} (지시서의 기준점)")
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
                             "(상한이라 구간 안의 뒤의 것을 뺌: 지시서 구간 밖을 숨기는 키를 넣을 자리)")
            piece["keys"] = motion_graphics.clean_piece_keys(keys, frames, fixes, f"{where} 조각 {i + 1}")
    if changed:
        fixes.append(f"{where}: 지시서 구간 {b['from']}~{b['to']}프레임 밖에서 숨김 (들어오고 나가는 {EDGE}프레임은 둠)")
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
                         f"(지시서의 크기 {SIZE_LABELS[b['size']]})")
    centre = _first_centre(g, frames)
    if centre is None:
        return g
    dx, dy = b["at"][0] - centre[0], b["at"][1] - centre[1]
    if math.hypot(dx, dy) > PLACE_SLACK:
        g = motion_graphics.graphic_shifted(g, dx, dy)
        fixes.append(f"{where}: 자리 {_list_text([round(v, 2) for v in centre])} → {_list_text(b['at'])} "
                     "(지시서의 자리)")
    return g


def _inside(ext, box, eps=1e-6):
    return ext[0] >= box[0] - eps and ext[1] >= box[1] - eps and ext[2] <= box[2] + eps and ext[3] <= box[3] + eps


def _as_effect(g, b, frames, fixes, where, words=BRIEF_WORDS, grow=True):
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


def _held(g, b, frames, fixes, words=BRIEF_WORDS, grow=True):
    """A graphic held to its brief graphic: on its anchor, hidden outside its stretch, at its size and place (a mark)
    or in its box (an effect; made bigger to fill it only with `grow`), then within the canvas (the canvas wins) and
    its keys cleaned. `words` name where the box, its middle and the anchor come from in the fixes (BRIEF_WORDS,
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


def apply_brief(edit, brief, words=BRIEF_WORDS, grow=True):
    """(a cleaned edit layer with its new graphics held to the brief, what that changed). A graphic of a name the brief
    has: on the brief's anchor; hidden outside its stretch, EDGE frames before and after it left to come in and go
    out; a mark at the brief's size within TOLERANCE and its first seen centre at the brief's place, an effect all in
    the brief's box and (`grow`) filling FILL of it; then shrunk into the canvas where it is past it (the canvas wins).
    Its moves and count are not fitted, nor graphics the brief has not got (brief_warnings says these). The edit given
    is not changed; one with no graphic the brief names comes back equal. `words` name where the box and the anchor
    come from in the fixes: the brief's (BRIEF_WORDS), or AREA_WORDS for a brief of the area alone (area_brief). With
    grow False (the area's: the designer drew where it goes, not how big it is) an effect is only made smaller to fit
    its box and put in its middle, never made bigger."""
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


def _graphic_warnings(g, b, frames):
    where = f"새 그림 {g['name']}"
    out = []
    shown = [f for f, _ in motion_graphics._seen_at(g, motion_graphics._on_keys(g), frames)]
    if not any(b["from"] <= f <= b["to"] for f in shown):
        out.append(f"{where}: 구간 안에서 보이지 않음 (지시서 {b['from']}~{b['to']}프레임)")
    if not shown:
        return out
    if b["kind"] == "mark":
        if b["size"] != OWN:   # (as drawn it has no size to fall short of)
            target, now = size_target(b["size"]), _mark_size(g, b["size"], frames)
            if now < (1 - TOLERANCE) * target:
                out.append(f"{where}: 고른 크기보다 작음(캔버스) ({now:.1f}r, 지시서 {SIZE_LABELS[b['size']]} "
                           f"{target:.1f}r)")
    else:
        ext, box = motion_graphics.graphic_extent(g, frames), b["box"]
        if ext[2] - ext[0] < FILL * (box[2] - box[0]) - 1e-6 and ext[3] - ext[1] < FILL * (box[3] - box[1]) - 1e-6:
            out.append(f"{where}: 고른 영역보다 작음(캔버스) (영역 {_list_text(box)})")
    does, most = _moves(g, frames)
    if not does.get(b["move"]):
        out.append(f"{where}: 움직임이 지시서({MOVE_LABELS[b['move']]})와 다름")
    if most < b["count"]:   # (more pieces than the count may be the parts of one thing: the flame's body and spark)
        out.append(f"{where}: 개수가 지시서({b['count']}개)보다 적음 (함께 보이는 조각 {most}개)")
    return out


def _bar_warning(motion, line):
    """A warning of a row's bar (brief_bars) whose part's tracks leave rest first or come back to it last more than
    TIMING_SLACK frames off the bar's ends, or never leave it; None when within."""
    a, b = line["from"], line["to"]
    said = f"타이밍 {_target_label(line['target'])}"
    off = set()
    tracks = motion_parts._tracks(motion)
    brows_lids = motion_parts.brows_alone_on_lids(tracks)
    for key, track in tracks.items():
        if motion_parts.part_of_key(key, brows_lids) != line["target"]:
            continue
        rest = motion_parts._rest(key[0], key[1])
        off |= {f for f in range(motion.frames + 1)
                if float(np.max(np.abs(np.atleast_1d(np.asarray(track.value(f), float)) - rest))) > OFF_REST}
    if not off:
        return f"{said}: 만든 모션에서 움직이지 않음 (지시서 {a}~{b}프레임)"
    start, back = min(off), max(off) + 1
    if abs(start - a) > TIMING_SLACK or abs(back - b) > TIMING_SLACK:
        return f"{said}: 만든 모션은 {start}~{back}프레임 (지시서 {a}~{b}프레임에서 {TIMING_SLACK}프레임 넘게 다름)"
    return None


# a channel's one morph target (part, target), the one a feeling's motion face moves it by too (face_channels.controls)
CHANNEL_MORPHS = {**{ch: ("mouth", t) for ch, t in fc.MOUTH_TARGETS.items()},
                  **{ch: ("lids", t) for ch, t in fc.LID_TARGETS.items()},
                  **{ch: ("brows", t) for ch, t in fc.BROW_TARGETS.items()}, "teary": ("eye_pupil", "teary")}


def _feelings_move(pose, name):
    """How far the feelings of a key's pose move a channel, as face_channels.controls mixes them in: each feeling at
    its weight on the channel's region ("expr:<feeling>", or "expr:<feeling>@<region>" for that region, "@skin" the
    skin's color's: those motion_edit.clean_edit takes) times its extra channel and its motion face's morph target of
    the channel (CHANNEL_MORPHS) at the expression's weight."""
    region = fc.SKIN if name in fc.SKIN_CHANNELS else fc.region_of(name)
    whole, regional = {}, {}
    for k, w in pose.items():
        if k.startswith(fc.EXPR):
            feeling, _, at = k[len(fc.EXPR):].partition("@")
            if at:
                regional[feeling, at] = float(w)
            else:
                whole[feeling] = float(w)
    part, target = CHANNEL_MORPHS.get(name, (None, None))
    moved = 0.0
    for feeling in {*whole, *(f for f, _ in regional)}:
        weight = regional.get((feeling, region), whole.get(feeling, 0.0))
        e = expressions.EXPRESSIONS[feeling]
        face = expressions.face(feeling)["morphs"].get(part, {}).get(target, 0.0) if part else 0.0
        moved += weight * (e.extra.get(name, 0.0) + e.weight * face)
    return moved


def _used(use, edit):
    """Whether the edit layer (cleaned) uses a chip's material: a channel a key has CHOICE_USED or more its way (either
    way for 0), itself or through the key's feelings (_feelings_move), a gesture, an effect or a mark clip it plays, an
    elbow a key turns ARM_USED degrees or more its way."""
    kind, name = use[0], use[1]
    if kind == "channel":
        sign = use[2]
        return any((abs(v) if sign == 0 else sign * v) >= CHOICE_USED
                   for k in edit.get("keys") or [] for v in (k["pose"].get(name, 0.0), _feelings_move(k["pose"], name)))
    if kind == "arm":
        return any(a.get(name, 0.0) * use[2] >= ARM_USED for a in edit.get("arms") or [])
    field = {"gesture": "gestures", "effect": "effects", "mark": "marks"}[kind]
    return any(x["name"] == name for x in edit.get(field) or [])


def brief_warnings(motion, edit, brief, base=None):
    """What the made motion (and its cleaned edit layer, held to the brief: apply_brief) does off the brief, in Korean;
    only said. A graphic the brief has not got, or one of the brief's not drawn; of a graphic of the brief's: never seen
    within its stretch, smaller than its size or its box (the canvas won), another move than the brief's, fewer pieces
    seen at once than its count; a row's bar (brief_bars) whose part's tracks leave rest or come back more than
    TIMING_SLACK frames off it; with no base (the base may do what a chip asks), a chip none of whose materials the edit
    layer uses (_used)."""
    out = []
    graphics = edit.get("graphics") or []
    wanted = {g["name"]: g for g in brief["graphics"]}
    names = [g["name"] for g in graphics]
    out += [f"지시서에 없는 그림 {n}이(가) 더해짐" for n in names if n not in wanted]
    out += [f"지시서의 그림 {n} 빠짐 (만든 모션에 없음)" for n in wanted if n not in names]
    for g in graphics:
        if g["name"] in wanted:
            out += _graphic_warnings(g, wanted[g["name"]], edit["frames"])
    for line in brief_bars(brief):
        said = _bar_warning(motion, line)
        if said:
            out.append(said)
    if base is None:
        out += [f"{ROW_LABELS[row]}: {CHOICES[row][c]['label']} 없음 (만든 모션에서 쓰지 않음)"
                for row, chips in brief["rows"].items() for c in chips
                if not any(_used(use, edit) for use in CHOICES[row][c]["uses"])]
    return out


# ---- the brief for the AI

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


def _use_text(use):
    """A chip's material as the make names it: a channel (with its way where it goes both ways), "gesture <name>",
    "effect <name>", "arms <key> +/-" or "mark <clip>"."""
    kind, name = use[0], use[1]
    way = lambda sign: "+" if sign > 0 else "-"  # noqa: E731
    if kind == "channel":
        sign = use[2]
        return name if sign == 0 or motion_edit.CHANNELS[name].lo >= 0 else f"{name} {way(sign)}"
    if kind == "arm":
        return f"arms {name} {way(use[2])}"
    return f"{kind} {name}"


def _row_text(row, chips):
    if not chips:
        return f"- {row}: leave as it is"
    return f"- {row}: " + ", ".join(
        f"{c} ({', '.join(_use_text(u) for u in CHOICES[row][c]['uses'])})" for c in chips)


def _step_text(n, step):
    cells = "; ".join(f"{target}: {json.dumps(words, ensure_ascii=False)}" for target, words in step["does"].items())
    return (f"- Step {n} {json.dumps(step['name'], ensure_ascii=False)}, frames {step['from']}-{step['to']}, "
            f"{step['ease']}: {cells or 'all at rest'}")


def brief_text(brief):
    """The brief (cleaned) as the text the AI is given: the parts, the length, and each graphic with its kind, what it
    gives in r (a mark: its place and its size; an effect: the box all it shows is to stay in) and the frames it is
    shown over; then the action and the feeling (each when there is one), each row's chips with the materials each is
    made of (a row with no chip left as it is), each step with its frames, its ease and its cells, the repeats, the
    extra ask and what is left out (the asks that cannot be made). A text of the designer's or the AI's is quoted: it
    stays within its line."""
    parts = ", ".join(brief["parts"]) if brief["parts"] else "the whole motion (no limit on the parts)"
    lines = ["Brief (the designer has settled these: follow them):",
             f"- Parts to change: {parts}",
             f"- Length: {brief['frames']} frames"]
    lines.append("- New graphics (r: the eye radius; x to the right, y down, both from the graphic's anchor):"
                 if brief["graphics"] else "- New graphics: none")
    for i, g in enumerate(brief["graphics"], 1):
        head = f'{json.dumps(g["name"])} ({json.dumps(g["what"], ensure_ascii=False)}), anchor {g["anchor"]}'
        if g["kind"] == "mark" and g["size"] == OWN:
            kind = f"a mark: it sits at {_list_text(g['at'])}, at {SIZE_TEXT[OWN]}"
        elif g["kind"] == "mark":
            kind = (f"a mark: it sits at {_list_text(g['at'])}, about {size_target(g['size']):.1f} r across "
                    f"({SIZE_TEXT[g['size']]})")
        else:
            kind = (f"an effect: all it draws, over the whole time it is shown, stays inside the box "
                    f"{_list_text(g['box'])} and fills most of it")
        lines.append(f"  {i}. {head}, {kind}. It {MOVE_TEXT[g['move']]}. Count {g['count']}. "
                     f"Shown from frame {g['from']} to {g['to']}.")
    if brief["action"]:
        lines.append(f"- Action: {json.dumps(brief['action'], ensure_ascii=False)}")
    if brief["feeling"]:
        lines.append(f"- Feeling: expr:{brief['feeling']}")
    lines += [_row_text(row, chips) for row, chips in brief["rows"].items()]
    lines += [_step_text(n, s) for n, s in enumerate(brief["steps"], 1)]
    if brief["repeat"]:
        lines.append(f"- Repeat: {brief['repeat']}")
    if brief["extra"]:
        lines.append(f"- Extra: {json.dumps(brief['extra'], ensure_ascii=False)}")
    if brief["impossible"]:
        lines.append("- Leave out (they cannot be made): " +
                     ", ".join(json.dumps(a["asked"], ensure_ascii=False) for a in brief["impossible"]))
    if brief["note"]:
        lines.append(f"- Note: {json.dumps(brief['note'], ensure_ascii=False)}")
    return "\n".join(lines)
