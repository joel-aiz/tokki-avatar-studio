"""The motion maker's plan (연출안): what the designer reads, picks, removes and comments on before a motion is made,
in plain Korean sentences, and the form it is held in.

A plan is {"read", "frames", "stages", "flows", "items", "graphics", "asks"}:
  read      how the AI read the request, in a sentence or two
  frames    the length: a base's own over a base, else within motion_edit.FRAMES
  stages    the flow's stages in time (the flow item's numbered lines): 1 to MAX_STAGES in order from frame 0 to the end
            with no gap and no overlap, each with a name, what happens in it (`about`) and how its keys ease
  flows     up to MAX_FLOWS other flows ({"id", "label", "about", "stages"}) the designer may swap in at once (their
            stages as the flow's)
  items     what the motion is made of, each a layer (ITEM_KINDS) told in sentences: a title, a summary, details, the
            code motion it borrows from (`source`: a name of motions.ALL or None, and a sentence of what is borrowed),
            whether the base already has it (`base`: only when the base moves one of its `parts`), the parts it moves,
            the choices of it (`options`: one or many on), a graphic item's graphic, a mark item's mark offered through
            the 기호 칸 (`offer_mark`: a key of motion_brief.IMPORTABLE), whether it carries what the request asks
            for (`key`: the AI's 핵심, which the card colours; a plan kept from before it has none, read as false),
            and the designer's: `removed`, `comment`, `revised` (rewritten from a comment). There is one flow item, with no options (its other choices are
            `flows`), and one item for each graphic
  graphics  the new graphics, their place as motion_brief's graphics (kind, anchor, at, box, size, move, count), the
            stages they show in ([first, last], inclusive: graphic_span gives the frames), 1 to MAX_CANDIDATES shape
            candidates (pieces of a pivot and shapes, cleaned as motion_graphics cleans an unkeyed graphic) and the one
            picked
  asks      what cannot be made as asked, why, and up to MAX_WAYS ways it can be made, the last always SKIP (leave it
            out), and the way picked (None until the designer picks)
The AI answers in PLAN_SCHEMA's form ("" for no name, an options of an empty list for none; the designer's fields and
the picks left out); clean_plan takes that form or a cleaned plan back, as motion_edit.clean_edit takes the edit
layer: a wrong format or a name it does not know is refused (ValueError, in Korean), the rest is cut, moved or turned
and said.
"""
import copy
import json
import re

import numpy as np

import motion_brief
import motion_edit
import motion_graphics
import motion_parts
import motions
import rig_pose

PLAN_NOTHING = "만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 다듬기」를 눌러 주세요"
PLAN_PICK_WAY = "그대로 만들 수 없는 요청의 만들 방법을 골라 주세요"
PLAN_REFINE = "새 그림이 더해지는 방법을 골랐습니다. 「다시 다듬기」를 눌러 주세요"
OLD_PLAN = "지시서 형식이 바뀌었습니다. 연출안을 다시 받아 주세요"

SKIP = "skip"                     # the way of an ask that leaves it out: always the last
SKIP_LABEL = "빼고 만들기"
SKIP_ABOUT = "이 요청은 빼고 나머지를 만듭니다"
NEW_SOURCE = "기존 모션에 없는 그림이라 새로 그립니다"   # the source of a graphic item the plan had not got

MAX_ITEMS = 12
MAX_FLOWS = 3
MAX_CANDIDATES = 3
MAX_WAYS = 4                      # with SKIP
MAX_STAGES = 8
MAX_ASKS = 6                      # what cannot be made as asked
MAX_ASK = 80                      # characters of an ask, and of its why
MAX_OPTIONS = 6
MAX_DETAILS = 6
MAX_READ = 200
MAX_STAGE_NAME = 20
MAX_ABOUT = 120                   # a stage's, a flow's, an option's and a way's line
MAX_LABEL = 30                    # a flow's, an option's and a way's name
MAX_TITLE = 30
MAX_SUMMARY = 160
MAX_DETAIL = 160
MAX_SOURCE = 120
MAX_COMMENT = 300
MAX_CANDIDATE_LABEL = 20
MAX_CANDIDATE_ABOUT = 60

ITEM_KINDS = ("flow", "face", "head", "body", "graphic", "mark")
KEEP_IN_SCOPE = ("flow", "graphic", "mark")   # kinds kept whatever the scope (a mark item may have no parts)
CAP_KEEPS = ("flow", "graphic")       # kinds never left out for MAX_ITEMS (one flow, MAX_GRAPHICS graphics at most)
FLOW_TITLE = "흐름"
ID = re.compile(r"[a-z][a-z0-9_]{0,23}")
ID_MAX = 24
WHOLE_STAGE = "전체"              # the name of the one stage a plan with none is given
STAGE_EASES = ("smooth", "snap")
STAGE_EASE_LABELS = {"smooth": "부드럽게", "snap": "튕기듯"}
MOVED = 1e-3                      # a base's track moves when it is this far from its rest at a point

# the code motions a plan may borrow from (motions.ALL: each function is named as the motion it makes); never the
# designers' (user_motions/) nor an imported Lottie
CODE_MOTIONS = tuple(make.__name__ for make in motions.ALL)

KEYS = ("read", "frames", "stages", "flows", "items", "graphics", "asks")
STAGE_KEYS = ("name", "about", "from", "to", "ease")
FLOW_KEYS = ("id", "label", "about", "stages")
OWN = ("removed", "comment", "revised")   # the designer's fields of an item (not in the AI's answer)
LATER = ("key",)   # the AI's fields a plan kept from before them has not got (read as false)
ITEM_KEYS = ("id", "kind", "title", "summary", "details", "source", "base", "parts", "options", "graphic",
             "offer_mark", *LATER, *OWN)
ITEM_REQUIRED = tuple(k for k in ITEM_KEYS if k not in OWN and k not in LATER)
SOURCE_KEYS = ("motion", "text")
OPTIONS_KEYS = ("multi", "list")
OPTION_KEYS = ("id", "label", "about", "on")
PLACE_KEYS = tuple(k for k in motion_brief.GRAPHIC_KEYS if k not in ("from", "to"))
# a graphic's stretch ("from", "to") is worked out of its stages (graphic_span): one given is not read
GRAPHIC_KEYS = (*PLACE_KEYS, "stages", "candidates", "picked", "from", "to")
GRAPHIC_REQUIRED = (*motion_brief.GRAPHIC_ALWAYS, "stages", "candidates")
CANDIDATE_KEYS = ("label", "about", "pieces")
ASK_KEYS = ("asked", "why", "ways", "picked")
ASK_REQUIRED = ("asked", "why", "ways")
WAY_KEYS = ("id", "label", "about", "adds")

_short, _obj, _list, _whole, _text = (motion_brief._short, motion_brief._obj, motion_brief._list, motion_brief._whole,
                                      motion_brief._text)


# ---- the answer's form

def _schema():
    """The AI's answer: the cleaned plan without the designer's fields (removed, comment, revised) and the picks (a
    graphic's and an ask's), an option's `on` given (the AI's first pick). Every field required (as
    motion_graphics.GRAPHICS_SCHEMA): no name is "", no options an options of an empty list."""
    whole, flag = {"type": "integer"}, {"type": "boolean"}

    def obj(props, about=None):
        out = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
        return {**out, "description": about} if about else out

    def arr(items, about=None):
        out = {"type": "array", "items": items}
        return {**out, "description": about} if about else out

    def text(about):
        return {"type": "string", "description": about}
    ident = text("a-z, then a-z, 0-9 or _, at most 24; unique among its kind")
    stage = obj({"name": text(f"the stage's name, a word or two in Korean (at most {MAX_STAGE_NAME} characters)"),
                 "about": text(f"what happens in it, a plain Korean sentence (at most {MAX_ABOUT} characters)"),
                 "from": whole, "to": whole,
                 "ease": {"type": "string", "enum": list(STAGE_EASES),
                          "description": "smooth: eased in and out; snap: quick, as if bouncing"}})
    stages = arr(stage, f"1 to {MAX_STAGES} stages in time: the first from frame 0, each from where the one before "
                        "ended, the last to the end")
    flow = obj({"id": ident, "label": text(f"its name in Korean (at most {MAX_LABEL} characters)"),
                "about": text(f"how it differs, a Korean sentence (at most {MAX_ABOUT} characters)"),
                "stages": stages})
    option = obj({"id": ident, "label": text(f"its name in Korean (at most {MAX_LABEL} characters)"),
                  "about": text(f"what it does, a Korean sentence (at most {MAX_ABOUT} characters)"),
                  "on": {**flag, "description": "chosen to start with; exactly one when not multi"}})
    item = obj({
        "id": ident,
        "kind": {"type": "string", "enum": list(ITEM_KINDS)},
        "title": text(f"the layer's name in Korean (at most {MAX_TITLE} characters)"),
        "summary": text(f"what it does, one plain Korean sentence (at most {MAX_SUMMARY} characters)"),
        "details": arr(text(f"a plain Korean sentence (at most {MAX_DETAIL} characters)"),
                       f"what moves, how and when, at most {MAX_DETAILS} sentences"),
        "source": obj({"motion": {"type": "string", "enum": ["", *CODE_MOTIONS],
                                  "description": "the existing motion it borrows from, \"\" for none (new, or the "
                                                 "base's own)"},
                       "text": text(f"what is borrowed, a Korean sentence (at most {MAX_SOURCE} characters)")}),
        "base": {**flag, "description": "the base already has this layer"},
        "parts": arr(text("a part: " + ", ".join(motion_parts.FIXED) + ", mark:<mark> or graphic:<name>"),
                     "the parts it moves"),
        "options": obj({"multi": {**flag, "description": "true: any of them together; false: exactly one"},
                        "list": arr(option, f"at most {MAX_OPTIONS}; none when there is no real choice")}),
        "graphic": text("kind graphic: the name of its graphic in graphics; else \"\""),
        "offer_mark": {"type": "string", "enum": ["", *motion_brief.IMPORTABLE],
                       "description": "kind mark: an existing mark offered for the 기호 칸; else \"\""},
        "key": {**flag, "description": "it carries what the request asks for: one of the 1 to 3 items the designer "
                                       "most needs to check"}})
    place = copy.deepcopy(motion_brief.GRAPHIC_SCHEMA)
    shape = copy.deepcopy(motion_graphics.GRAPHICS_SCHEMA["items"]["properties"]["pieces"]["items"]["properties"]
                          ["shapes"]["items"])
    piece = obj({"pivot": arr({"type": "number"}, "[x, y] in r from the anchor: what the piece turns and sizes about"),
                 "shapes": arr(shape)})
    candidate = obj({"label": text(f"its name in Korean (at most {MAX_CANDIDATE_LABEL} characters)"),
                     "about": text(f"what it looks like, in Korean (at most {MAX_CANDIDATE_ABOUT} characters)"),
                     "pieces": arr(piece, "the pieces that move apart, each drawn about its pivot")})
    place["properties"].update({
        "stages": arr(whole, "[first, last]: the indices (from 0) of the stages it shows in, inclusive"),
        "candidates": arr(candidate, f"1 to {MAX_CANDIDATES} shapes to pick from")})
    place["required"] = list(place["properties"])
    way = obj({"id": ident, "label": text(f"its name in Korean (at most {MAX_LABEL} characters)"),
               "about": text(f"what is made instead, a Korean sentence (at most {MAX_ABOUT} characters)"),
               "adds": {**flag, "description": "it needs a new graphic the plan has not got"}})
    ask = obj({"asked": text(f"what is asked, in Korean (at most {MAX_ASK} characters)"),
               "why": text(f"why it cannot be made as asked, in Korean (at most {MAX_ASK} characters)"),
               "ways": arr(way, f"at most {MAX_WAYS} ways it can be made, the last \"{SKIP}\" (leave it out)")})
    return obj({
        "read": text(f"how the request was read, a sentence or two in Korean (at most {MAX_READ} characters)"),
        "frames": whole,
        "stages": stages,
        "flows": arr(flow, f"up to {MAX_FLOWS} other flows to pick from"),
        "items": arr(item, f"the layers, at most {MAX_ITEMS}"),
        "graphics": arr(place, f"the new graphics, at most {motion_graphics.MAX_GRAPHICS}"),
        "asks": arr(ask, f"what cannot be made as asked, at most {MAX_ASKS}")})


PLAN_SCHEMA = _schema()


# ---- cleaning

def _bool(x, where):
    if not isinstance(x, bool):
        raise ValueError(f"{where}: 참·거짓이어야 합니다 ({_short(x)})")
    return x


def _name(x):
    """A name field: "" (the AI's none) and None are None."""
    return None if x is None or x == "" else x


def _id(x, where):
    if not isinstance(x, str) or not ID.fullmatch(x):
        raise ValueError(f"{where}: 이름(id)은 영소문자로 시작하는 영소문자·숫자·_ {ID_MAX}자 이하여야 합니다 "
                         f"({_short(x)})")
    return x


def _free_id(x, used):
    """x, or with _2, _3… after it (cut to ID_MAX) when used."""
    if x not in used:
        return x
    k = 2
    while True:
        cand = x[:ID_MAX - len(f"_{k}")] + f"_{k}"
        if cand not in used:
            return cand
        k += 1


def _unique(x, used, where, fixes):
    """A checked id, renamed when an earlier one has it (said); taken into `used`."""
    x = _id(x, where)
    new = _free_id(x, used)
    if new != x:
        fixes.append(f"{where}: 이름 {x} → {new} (앞에 같은 이름이 있음)")
    used.add(new)
    return new


def _stages(stages, frames, fixes, where):
    """The stages in order from 0 to `frames`, no gap and no overlap, at most MAX_STAGES: an ease not known is refused; a stage the wrong way round turned, one of no length or outside the
    length left out, one past it cut; each then starts where the one before ends (the first at 0), one inside the one
    before left out; the last ends at the length; none is one stage of the whole. Each change said."""
    out = []
    for i, s in enumerate(_list(stages, where)):
        s = _obj(s, f"{where} {i + 1}", STAGE_KEYS, STAGE_KEYS)
        name = _text(s["name"], MAX_STAGE_NAME, f"{where} {i + 1} 이름", fixes)
        at = f"{where} {name}" if name.strip() else f"{where} {i + 1}"
        about = _text(s["about"], MAX_ABOUT, f"{at} 설명", fixes)
        if s["ease"] not in STAGE_EASES:
            raise ValueError(f"{at}: 들어가는 방식(ease)은 " + ", ".join(
                f"{e}({STAGE_EASE_LABELS[e]})" for e in STAGE_EASES)
                + f" 중 하나여야 합니다 ({_short(s['ease'])})")
        a, b = _whole(s["from"], f"{at}: 시작"), _whole(s["to"], f"{at}: 끝")
        if a > b:
            fixes.append(f"{at}: {a}~{b} → {b}~{a}프레임 (거꾸로라 뒤집음)")
            a, b = b, a
        if a == b:
            fixes.append(f"{at}: 길이가 0이라 뺌")
            continue
        lo, hi = min(max(a, 0), frames), min(max(b, 0), frames)
        if lo >= hi:
            fixes.append(f"{at}: {a}~{b}프레임이 길이(0~{frames}프레임) 안에 없어 뺌")
            continue
        if (lo, hi) != (a, b):
            fixes.append(f"{at}: {a}~{b} → {lo}~{hi}프레임 (길이 0~{frames}프레임 안으로)")
        out.append({"name": name, "about": about, "from": lo, "to": hi, "ease": s["ease"], "at": at})
    out.sort(key=lambda s: (s["from"], s["to"]))
    kept = []
    for s in out:
        start = kept[-1]["to"] if kept else 0
        if s["to"] <= start:
            fixes.append(f"{s['at']}: 앞 구간과 겹쳐 뺌 (앞 구간이 {start}프레임까지)")
            continue
        if s["from"] != start:
            fixes.append(f"{s['at']}: 시작 {s['from']} → {start}프레임 (구간은 0프레임부터 빈틈·겹침 없이 이어짐)")
            s["from"] = start
        kept.append(s)
    if len(kept) > MAX_STAGES:
        fixes.append(f"{where} {len(kept)}개 → {MAX_STAGES}개 (상한이라 뒤의 것을 뺌)")
        kept = kept[:MAX_STAGES]
    if not kept:
        fixes.append(f"{where}: 남은 구간이 없어 처음부터 끝까지 한 구간({WHOLE_STAGE})으로 둠")
        return [{"name": WHOLE_STAGE, "about": "", "from": 0, "to": frames, "ease": "smooth"}]
    if kept[-1]["to"] != frames:
        fixes.append(f"{kept[-1]['at']}: 끝 {kept[-1]['to']} → {frames}프레임 (마지막 구간은 끝까지)")
        kept[-1]["to"] = frames
    return [{k: s[k] for k in STAGE_KEYS} for s in kept]


def _capped(items, cap, fixes, what):
    if len(items) > cap:
        fixes.append(f"{what} {len(items)}개 → {cap}개 (상한이라 뒤의 것을 뺌)")
    return items[:cap]


def _flows(flows, frames, fixes):
    """The other flows, at most MAX_FLOWS, each's stages as the flow's (_stages)."""
    out, used = [], set()
    for i, f in enumerate(_capped(_list(flows, "다른 흐름"), MAX_FLOWS, fixes, "다른 흐름")):
        f = _obj(f, f"다른 흐름 {i + 1}", FLOW_KEYS, FLOW_KEYS)
        fid = _unique(f["id"], used, f"다른 흐름 {i + 1}", fixes)
        label = _text(f["label"], MAX_LABEL, f"다른 흐름 {i + 1} 이름", fixes)
        where = f"다른 흐름 {label}" if label.strip() else f"다른 흐름 {fid}"
        out.append({"id": fid, "label": label, "about": _text(f["about"], MAX_ABOUT, f"{where} 설명", fixes),
                    "stages": _stages(f["stages"], frames, fixes, f"{where} 구간")})
    return out


def _span(x, count, where, fixes):
    """[first, last] stage indices within 0..count - 1, first ≤ last; said when turned or cut."""
    if not isinstance(x, list) or len(x) != 2:
        raise ValueError(f"{where}: 보이는 구간(stages)은 [처음, 끝] 두 개의 번호여야 합니다 ({_short(x)})")
    a, b = (_whole(v, f"{where} 보이는 구간") for v in x)
    if a > b:
        fixes.append(f"{where}: 보이는 구간 [{a}, {b}] → [{b}, {a}] (거꾸로라 뒤집음)")
        a, b = b, a
    lo, hi = min(max(a, 0), count - 1), min(max(b, 0), count - 1)
    if (lo, hi) != (a, b):
        fixes.append(f"{where}: 보이는 구간 [{a}, {b}] → [{lo}, {hi}] (구간 번호 0~{count - 1} 안으로)")
    return [lo, hi]


def _candidates(x, name, anchor, frames, where, fixes):
    """1..MAX_CANDIDATES shape candidates, each's pieces cleaned as motion_graphics cleans an unkeyed graphic (said
    under the candidate's name); a candidate with no piece left is left out (said), none left is refused."""
    cands = _list(x, f"{where} 모양 후보")
    if not cands:
        raise ValueError(f"{where}: 모양 후보가 없습니다")
    out = []
    prefix = f"그림 {name}"
    for j, c in enumerate(_capped(cands, MAX_CANDIDATES, fixes, f"{where} 모양 후보")):
        c = _obj(c, f"{where} 후보 {j + 1}", CANDIDATE_KEYS, CANDIDATE_KEYS)
        label = _text(c["label"], MAX_CANDIDATE_LABEL, f"{where} 후보 {j + 1} 이름", fixes)
        at = f"{where} 후보 {label}" if label.strip() else f"{where} 후보 {j + 1}"
        about = _text(c["about"], MAX_CANDIDATE_ABOUT, f"{at} 설명", fixes)
        said = []
        got = motion_graphics._clean([{"name": name, "anchor": anchor, "pieces": c["pieces"]}], frames, said,
                                     frozenset(), keyed=False)
        fixes += [at + (f[len(prefix):] if f.startswith(prefix) else f": {f}") for f in said]
        if not got:
            fixes.append(f"{at}: 남은 조각이 없어 후보에서 뺌")
            continue
        out.append({"label": label, "about": about, "pieces": got[0]["pieces"]})
    if not out:
        raise ValueError(f"{where}: 남은 모양 후보가 없습니다")
    return out


def _picked(x, count, where, fixes):
    """The candidate picked: 0 when none is given, or one out of range (said)."""
    if x is None:
        return 0
    k = _whole(x, f"{where} 고른 후보")
    if not 0 <= k < count:
        fixes.append(f"{where}: 고른 후보 {k} → 0 (후보 0~{count - 1} 안으로)")
        return 0
    return k


def _graphics(graphics, count, frames, fixes):
    """The new graphics, at most motion_graphics.MAX_GRAPHICS: the place fields as motion_brief._graphic cleans them (a
    name an earlier one has renamed), the stages they show in, the candidates and the pick."""
    out, used = [], set()
    for i, g in enumerate(_capped(_list(graphics, "새 그림"), motion_graphics.MAX_GRAPHICS, fixes, "새 그림")):
        g = _obj(g, f"새 그림 {i + 1}", GRAPHIC_KEYS, GRAPHIC_REQUIRED)
        placed = motion_brief._graphic({k: g[k] for k in PLACE_KEYS if k in g}, i, used, fixes)
        del placed["from"], placed["to"]   # (graphic_span gives them)
        where = f"새 그림 {placed['name']}"
        placed["stages"] = _span(g["stages"], count, where, fixes)
        placed["candidates"] = _candidates(g["candidates"], placed["name"], placed["anchor"], frames, where, fixes)
        placed["picked"] = _picked(g.get("picked"), len(placed["candidates"]), where, fixes)
        out.append(placed)
    return out


def base_parts(base):
    """The parts a base motion moves (None: none): those of its tracks (motion_parts.part_of_key) that are away from
    their rest by more than MOVED at one of motion_parts.POINTS + 1 points of its length, and its own graphics."""
    if base is None:
        return set()
    tracks = motion_parts._tracks(base)
    lids = motion_parts.brows_alone_on_lids(tracks)
    at = [round(i / motion_parts.POINTS * base.frames) for i in range(motion_parts.POINTS + 1)]
    out = set()
    for key, track in tracks.items():
        part = motion_parts.part_of_key(key, lids)
        if part is None or part in out:
            continue
        rest = motion_parts._rest(key[0], key[1])
        if any(float(np.max(np.abs(v - rest))) > MOVED
               for v in motion_parts._values(track, rest, base.frames, at).values()):
            out.add(part)
    return out | {f"graphic:{g['name']}" for g in base.graphics or []}


def _source(x, where, fixes):
    s = _obj(x, f"{where} 참고", SOURCE_KEYS, SOURCE_KEYS)
    motion = _name(s["motion"])
    if motion is not None and (not isinstance(motion, str) or motion not in CODE_MOTIONS):
        raise ValueError(f"{where} 참고: 모르는 모션입니다 ({_short(motion)}; 기존 코드 모션만 빌려 올 수 있음)")
    return {"motion": motion, "text": _text(s["text"], MAX_SOURCE, f"{where} 참고", fixes)}


def _options(x, where, fixes):
    """None, or {"multi", "list"} with at most MAX_OPTIONS options of unique ids; a single choice has exactly one on
    (none on: the first; more: the first of them), said. An empty list is None."""
    if x is None:
        return None
    o = _obj(x, f"{where} 선택지", OPTIONS_KEYS, OPTIONS_KEYS)
    multi = _bool(o["multi"], f"{where} 선택지 multi")
    raw = _list(o["list"], f"{where} 선택지")
    if not raw:
        return None
    out, used = [], set()
    for j, c in enumerate(_capped(raw, MAX_OPTIONS, fixes, f"{where} 선택지")):
        c = _obj(c, f"{where} 선택지 {j + 1}", OPTION_KEYS, OPTION_KEYS)
        cid = _unique(c["id"], used, f"{where} 선택지 {j + 1}", fixes)
        label = _text(c["label"], MAX_LABEL, f"{where} 선택지 {j + 1} 이름", fixes)
        at = f"{where} 선택지 {label}" if label.strip() else f"{where} 선택지 {cid}"
        out.append({"id": cid, "label": label, "about": _text(c["about"], MAX_ABOUT, f"{at} 설명", fixes),
                    "on": _bool(c["on"], f"{at} on")})
    if not multi:
        on = [c for c in out if c["on"]]
        if len(on) != 1:
            first = on[0] if on else out[0]
            fixes.append(f"{where}: 하나만 고르는 선택지라 {first['label'] or first['id']}만 고름 "
                         f"(고른 것이 {len(on)}개)")
            for c in out:
                c["on"] = c is first
    return {"multi": multi, "list": out}


def _item(x, i, used, names, moves, base, fixes):
    """One item cleaned (see the module's text); `names` the plan's graphics, `moves` the parts the base moves."""
    x = _obj(x, f"항목 {i + 1}", ITEM_KEYS, ITEM_REQUIRED)
    iid = _unique(x["id"], used, f"항목 {i + 1}", fixes)
    kind = x["kind"]
    if not isinstance(kind, str) or kind not in ITEM_KINDS:
        raise ValueError(f"항목 {iid}: 종류(kind)는 {', '.join(ITEM_KINDS)} 중 하나여야 합니다 ({_short(kind)})")
    title = _text(x["title"], MAX_TITLE, f"항목 {iid} 제목", fixes)
    where = f"항목 {title}" if title.strip() else f"항목 {iid}"
    summary = _text(x["summary"], MAX_SUMMARY, f"{where} 요약", fixes)
    details = [_text(d, MAX_DETAIL, f"{where} 설명 {j + 1}", fixes)
               for j, d in enumerate(_capped(_list(x["details"], f"{where} 설명"), MAX_DETAILS, fixes,
                                             f"{where} 설명"))]
    source = _source(x["source"], where, fixes)
    parts = motion_brief._parts(x["parts"], f"{where} 부위", groups=False)
    is_base = _bool(x["base"], f"{where} base")
    if is_base and not any(p in moves for p in parts):
        fixes.append(f"{where}: 베이스가 없어 베이스의 층이 아님" if base is None else
                     f"{where}: 베이스가 움직이는 부위가 없어 베이스의 층이 아님")
        is_base = False
    options = _options(x["options"], where, fixes)
    graphic = _name(x["graphic"])
    if kind == "graphic":
        if graphic is None:
            raise ValueError(f"{where}: 새 그림 항목에 그림 이름(graphic)이 없습니다")
        if not isinstance(graphic, str) or graphic not in names:
            raise ValueError(f"{where}: 모르는 새 그림입니다 ({_short(graphic)})")
    elif graphic is not None:
        fixes.append(f"{where}: 새 그림 항목이 아니라 그림 이름({_short(graphic)})을 뺌")
        graphic = None
    offer = _name(x["offer_mark"])
    if offer is not None:
        if kind != "mark":
            fixes.append(f"{where}: 기호 항목이 아니라 제안한 기호({_short(offer)})를 뺌")
            offer = None
        else:
            motion_brief.clean_mark(offer)
    key = _bool(x.get("key", False), f"{where} key")
    removed = _bool(x.get("removed", False), f"{where} removed")
    comment = _text(x.get("comment", ""), MAX_COMMENT, f"{where} 코멘트", fixes)
    revised = _bool(x.get("revised", False), f"{where} revised")
    return {"id": iid, "kind": kind, "title": title, "summary": summary, "details": details, "source": source,
            "base": is_base, "parts": parts, "options": options, "graphic": graphic, "offer_mark": offer, "key": key,
            "removed": removed, "comment": comment, "revised": revised}


def _graphic_item(g, used):
    """The item of a graphic the plan had none for, told by its `what`."""
    return {"id": _free_id(g["name"], used), "kind": "graphic", "title": g["what"][:MAX_TITLE],
            "summary": g["what"], "details": [], "source": {"motion": None, "text": NEW_SOURCE}, "base": False,
            "parts": [f"graphic:{g['name']}"], "options": None, "graphic": g["name"], "offer_mark": None,
            "key": False, "removed": False, "comment": "", "revised": False}


def _flow_item(stages, used):
    """The flow item of a plan that had none: its summary the first stage's line."""
    return {"id": _free_id("flow", used), "kind": "flow", "title": FLOW_TITLE,
            "summary": stages[0]["about"][:MAX_SUMMARY], "details": [], "source": {"motion": None, "text": ""},
            "base": False, "parts": [], "options": None, "graphic": None, "offer_mark": None, "key": False,
            "removed": False, "comment": "", "revised": False}


def _said(item):
    return f"항목 {item['title'] or item['id']}"


def _in_scope(item, scope, moves, fixes):
    """Whether an item stays with a scope: a kind of KEEP_IN_SCOPE always (as it is), another when one of its parts is
    in the scope, its parts then cut to those (said; and no longer the base's when the base moves none of them)."""
    if item["kind"] in KEEP_IN_SCOPE:
        return True
    parts = [p for p in item["parts"] if motion_parts.in_scope(p, scope)]
    if not parts:
        fixes.append(f"{_said(item)}: 고칠 범위에 없어 뺌")
        return False
    if parts != item["parts"]:
        gone = ", ".join(motion_parts.label(p) for p in item["parts"] if p not in parts)
        fixes.append(f"{_said(item)}: 고칠 범위에 없는 부위({gone})를 뺌")
        item["parts"] = parts
        if item["base"] and not any(p in moves for p in parts):
            fixes.append(f"{_said(item)}: 남은 부위를 베이스가 움직이지 않아 베이스의 층이 아님")
            item["base"] = False
    return True


def _items(items, stages, graphics, moves, base, scope, fixes):
    """The items, at most MAX_ITEMS: exactly one flow item (a second one left out, a missing one added at the front;
    its choices are the plan's flows, so it has no options) and one item for each graphic (a second one left out, a
    missing one added from its `what`); with a scope only the items of a part in it (their parts cut to those), and the
    flow, graphic and mark items; past the cap the other items left out from the back. Each change said."""
    names = {g["name"] for g in graphics}
    used, out, told, flow = set(), [], set(), False
    for i, x in enumerate(_list(items, "항목")):
        item = _item(x, i, used, names, moves, base, fixes)
        if item["kind"] == "graphic":
            if item["graphic"] in told:
                fixes.append(f"{_said(item)}: 새 그림 {item['graphic']}의 항목이 이미 있어 뺌")
                continue
            told.add(item["graphic"])
        if item["kind"] == "flow":
            if flow:
                fixes.append(f"{_said(item)}: 흐름 항목이 이미 있어 뺌")
                continue
            flow = True
            if item["options"] is not None:
                fixes.append(f"{_said(item)}: 흐름의 다른 안은 다른 흐름(flows)에 있어 선택지를 뺌")
                item["options"] = None
        out.append(item)
    if not flow:
        item = _flow_item(stages, used)
        used.add(item["id"])
        fixes.append(f"흐름: 항목이 없어 「{FLOW_TITLE}」 항목을 더함")
        out.insert(0, item)
    for g in graphics:
        if g["name"] not in told:
            item = _graphic_item(g, used)
            used.add(item["id"])
            fixes.append(f"새 그림 {g['name']}: 항목이 없어 「{item['title']}」 항목을 더함")
            out.append(item)
    if scope:
        out = [item for item in out if _in_scope(item, scope, moves, fixes)]
    over = len(out) - MAX_ITEMS
    if over > 0:
        cut = [k for k in range(len(out)) if out[k]["kind"] not in CAP_KEEPS][-over:]
        fixes += [f"{_said(out[k])}: 항목 {len(out)}개 → {MAX_ITEMS}개 (상한이라 뒤의 항목을 뺌)" for k in cut]
        out = [item for k, item in enumerate(out) if k not in cut]
    return out


def _ways(x, where, fixes):
    """The ways of an ask: at most MAX_WAYS, the last SKIP (moved there, or added when missing; its name SKIP_LABEL, it
    adds nothing; a second one left out), said."""
    out, used, skip = [], set(), None
    for j, w in enumerate(_list(x, f"{where} 방법")):
        w = _obj(w, f"{where} 방법 {j + 1}", WAY_KEYS, WAY_KEYS)
        if w["id"] == SKIP and skip is not None:
            fixes.append(f"{where}: 「{SKIP_LABEL}」가 둘 이상이라 앞의 것만 둠")
            continue
        wid = _unique(w["id"], used, f"{where} 방법 {j + 1}", fixes)
        label = _text(w["label"], MAX_LABEL, f"{where} 방법 {j + 1} 이름", fixes)
        at = f"{where} 방법 {label}" if label.strip() else f"{where} 방법 {wid}"
        way = {"id": wid, "label": label, "about": _text(w["about"], MAX_ABOUT, f"{at} 설명", fixes),
               "adds": _bool(w["adds"], f"{at} adds")}
        if wid != SKIP:
            out.append(way)
            continue
        if j != len(x) - 1:
            fixes.append(f"{where}: 「{SKIP_LABEL}」를 마지막으로 옮김")
        if way["label"] != SKIP_LABEL:
            fixes.append(f"{where}: {SKIP} 방법의 이름 {_short(way['label'])} → {SKIP_LABEL}")
            way["label"] = SKIP_LABEL
        if way["adds"]:
            fixes.append(f"{where}: 「{SKIP_LABEL}」는 새 그림을 더하지 않음")
            way["adds"] = False
        skip = way
    if skip is None:
        fixes.append(f"{where}: 「{SKIP_LABEL}」가 없어 마지막에 더함")
        skip = {"id": SKIP, "label": SKIP_LABEL, "about": SKIP_ABOUT, "adds": False}
    return _capped(out, MAX_WAYS - 1, fixes, f"{where} 방법({SKIP_LABEL} 말고)") + [skip]


def _asks(asks, fixes):
    """What cannot be made as asked, at most MAX_ASKS, each with its ways and the way picked (None, or one of its
    ways: another left unpicked, said)."""
    out = []
    for i, a in enumerate(_capped(_list(asks, "그대로 만들 수 없는 요청"), MAX_ASKS, fixes,
                                  "그대로 만들 수 없는 요청")):
        where = f"그대로 만들 수 없는 요청 {i + 1}"
        a = _obj(a, where, ASK_KEYS, ASK_REQUIRED)
        asked = _text(a["asked"], MAX_ASK, f"{where} 요청", fixes)
        why = _text(a["why"], MAX_ASK, f"{where} 이유", fixes)
        ways = _ways(a["ways"], where, fixes)
        picked = a.get("picked")
        if picked is not None:
            if not isinstance(picked, str):
                raise ValueError(f"{where}: 고른 방법은 글이어야 합니다 ({_short(picked)})")
            if picked not in {w["id"] for w in ways}:
                fixes.append(f"{where}: 고른 방법 {_short(picked)}이(가) 없어 고르지 않은 것으로 둠")
                picked = None
        out.append({"asked": asked, "why": why, "ways": ways, "picked": picked})
    return out


def clean_plan(answer, base, scope=None):
    """(a cleaned plan, what it fixed) from the AI's answer (PLAN_SCHEMA) or a cleaned plan the screen sent back.
    Only a wrong format (a type, a value that is no number, a field not known or missing, an id not of ID) and a name it
    does not know (a kind, a part, a borrowed motion other than a code motion's, an ease, an anchor, a size, a move, a
    graphic of an item the plan has not got, a mark offered that cannot be brought in) are refused (ValueError, in
    Korean); the rest is fitted and said: a length other than a base's is the base's, one from rest is cut into
    motion_edit.FRAMES; the stages (and each other flow's) put in order from 0 to the end; texts and lists cut to their
    limits; a repeated id renamed with _2; an item's `base` true only where the base moves one of its parts; one flow
    item (with no options: its choices are the flows) and one item for every graphic, the other items past MAX_ITEMS
    left out from the back; a graphic's stages within the stage count, its candidates cleaned (none left: refused) and
    its pick within them; every ask's last way SKIP; with a `scope` (a list of parts; None or [] limits nothing) only
    the items of a part in it (their parts cut to the scope), and the flow, graphic and mark items. The designer's
    fields are False / "" when absent, the picks 0 and None. A cleaned plan cleans to itself."""
    p = _obj(answer, "연출안", KEYS, KEYS)
    fixes = []
    frames = _whole(p["frames"], "길이")
    if base is not None:
        if frames != base.frames:
            fixes.append(f"길이: {frames}프레임 → {base.frames}프레임 (베이스 길이)")
        frames = base.frames
    else:
        lo, hi = motion_edit.FRAMES
        cut = min(max(frames, lo), hi)
        if cut != frames:
            fixes.append(f"길이: {frames}프레임 → {cut}프레임 ({lo}~{hi}프레임 안으로)")
            frames = cut
    read = _text(p["read"], MAX_READ, "읽은 요청", fixes)
    stages = _stages(p["stages"], frames, fixes, "흐름 구간")
    flows = _flows(p["flows"], frames, fixes)
    graphics = _graphics(p["graphics"], len(stages), frames, fixes)
    items = _items(p["items"], stages, graphics, base_parts(base), base, scope or [], fixes)
    return {"read": read, "frames": frames, "stages": stages, "flows": flows, "items": items, "graphics": graphics,
            "asks": _asks(p["asks"], fixes)}, fixes


def graphic_span(plan, g):
    """(from, to) frames a plan's graphic shows in: the start of its first stage to the end of its last (the indices
    kept within the plan's stages)."""
    last = len(plan["stages"]) - 1
    first, end = (min(max(k, 0), last) for k in g["stages"])
    return plan["stages"][first]["from"], plan["stages"][end]["to"]


# ---- what a make takes from the plan

def _removed_graphics(plan):
    """The names of the plan's graphics whose item the designer removed (✕)."""
    return {i["graphic"] for i in plan["items"] if i["kind"] == "graphic" and i["removed"]}


def kept_graphics(plan):
    """The plan's graphics the make draws: those whose item is not removed."""
    gone = _removed_graphics(plan)
    return [g for g in plan["graphics"] if g["name"] not in gone]


def plan_frame(plan):
    """What motion_brief.prepare and motion_brief.apply_brief read, from a cleaned plan: its length and each
    graphic the make draws (not of a removed item) with its place (PLACE_KEYS) and the frames it shows over
    (graphic_span) as its from and to."""
    graphics = []
    for g in kept_graphics(plan):
        start, end = graphic_span(plan, g)
        graphics.append({**{k: copy.deepcopy(g[k]) for k in PLACE_KEYS}, "from": start, "to": end})
    return {"frames": plan["frames"], "graphics": graphics}


def plan_drop(plan, base):
    """The base's names the make drops (the edit's `drop`, sorted) for the base items the designer removed (✕): of
    each such item's parts that the base moves (base_parts: the rule that made the item the base's), the base's tracks
    of those parts (motion_parts.part_of_track), with every track of the clip of a `mark:<clip>` part
    (rig_pose.MARK_CLIPS: a clip's part another clip plays first is part_of_track's other mark) and the base's own
    graphic of a `graphic:<name>` part by its name (its pieces' tracks go with it). [] with no base."""
    if base is None:
        return []
    moves = base_parts(base)
    names = {*base.bones, *base.morphs, *base.opacity, *base.tints}
    parts, clips = set(), set()
    for item in plan["items"]:
        if not (item["removed"] and item["base"]):
            continue
        for p in item["parts"]:
            if p not in moves:
                continue
            parts.add(p)
            kind, _, name = p.partition(":")
            if kind == "mark":
                clips.update(rig_pose.MARK_CLIPS[name][1])
    out = {n for n in names if not motion_graphics.GRAPHIC_PART.fullmatch(n)
           and motion_parts.part_of_track(n) in parts} | (clips & names)
    out |= {g["name"] for g in base.graphics or [] if f"graphic:{g['name']}" in parts}
    return sorted(out)


def _shown_keys(start, end, frames):
    """Cleaned keys of a piece with no move shown from `start` to `end` (as motion_brief.imported_graphic shows a mark
    brought in): it comes in over SHOW_FRAMES to be fully shown there and goes out the same way, kept off the frames at
    the ends that cleaning hides."""
    pop = motion_graphics.SHOW_FRAMES
    first = motion_graphics.HIDDEN_ENDS + pop
    last = max(frames - first, first)
    on = min(max(start, first), last)
    off = max(min(end, last), on)
    shows = dict(sorted({on - pop: 0, on: 100, off: 100, off + pop: 0}.items()))
    return motion_graphics.clean_piece_keys([{"frame": f, "show": s} for f, s in shows.items()], frames, [], "")


def _shape_of(pieces):
    return [(p["pivot"], p["shapes"]) for p in pieces]


def _candidate(g):
    """A cleaned graphic's picked shape candidate."""
    return g["candidates"][g["picked"]]


def lock_shapes(edit, plan, fixes):
    """The cleaned edit layer with the shapes of each graphic the plan draws locked to its picked candidate (the make AI
    adds keys only), each change said in `fixes`: the edit's graphic of that name gets the candidate's pieces (pivots
    and shapes) and the plan's anchor, each piece keeping the keys of the edit's piece in its place, a piece past the
    edit's given the last one's keys, the edit's pieces past the candidate's left out; a graphic the edit has not got is
    added with the candidate's pieces shown over its span (graphic_span) with no move (where the edit is full, the last
    graphic the plan has not got is left out for it); a graphic of a removed item is left out. The other graphics are
    the edit's. Run before motion_brief.apply_brief (plan_frame), which sizes, places and fits the locked shapes. The
    edit given is not changed."""
    out = copy.deepcopy(edit)
    gone, planned = _removed_graphics(plan), {g["name"] for g in plan["graphics"]}
    graphics = []
    for g in out.get("graphics") or []:
        if g["name"] in gone:
            fixes.append(f"새 그림 {g['name']}: 연출안에서 뺀 그림이라 뺌")
            continue
        graphics.append(g)
    for pg in kept_graphics(plan):
        cand, where = _candidate(pg), f"새 그림 {pg['name']}"
        have = next((g for g in graphics if g["name"] == pg["name"]), None)
        if have is None:
            if len(graphics) >= motion_graphics.MAX_GRAPHICS:
                other = next((g for g in reversed(graphics) if g["name"] not in planned), None)
                if other is None:
                    continue   # (the plan's graphics are within MAX_GRAPHICS: not reached)
                graphics.remove(other)
                fixes.append(f"새 그림 {other['name']}: 뺌 (상한 {motion_graphics.MAX_GRAPHICS}개에 연출안의 그림 "
                             f"{pg['name']}의 자리를 냄)")
            start, end = graphic_span(plan, pg)
            keys = _shown_keys(start, end, out["frames"])
            graphics.append({"name": pg["name"], "anchor": pg["anchor"],
                             "pieces": [{**copy.deepcopy(p), "keys": copy.deepcopy(keys)} for p in cand["pieces"]]})
            fixes.append(f"{where}: 답에 없어 고른 모양 후보 「{cand['label']}」로 더함 ({start}~{end}프레임에 보임, "
                         "움직임 없음)")
            continue
        if have["anchor"] != pg["anchor"]:
            fixes.append(f"{where}: 기준점 {have['anchor']} → {pg['anchor']} (연출안의 기준점: 고른 모양이 그 기준점에서 "
                         "그려짐)")
            have["anchor"] = pg["anchor"]
        pieces = have["pieces"]
        if _shape_of(pieces) == _shape_of(cand["pieces"]):
            continue
        n, m = len(pieces), len(cand["pieces"])
        have["pieces"] = [{**copy.deepcopy(p), "keys": copy.deepcopy(pieces[min(i, n - 1)]["keys"])}
                          for i, p in enumerate(cand["pieces"])]
        fixes.append(f"{where}: 조각·도형을 고른 모양 후보 「{cand['label']}」의 것으로 바꿈 (모양은 연출안에서 정함, "
                     "키는 답의 것)")
        if n > m:
            fixes.append(f"{where}: 조각 {n}개 → {m}개 (고른 모양의 조각 수라 뒤의 조각을 뺌)")
        elif n < m:
            fixes.append(f"{where}: 조각 {n}개 → {m}개 (고른 모양의 조각 수라 더한 조각은 마지막 조각의 키를 씀)")
    out["graphics"] = graphics
    return out


def _q(text):
    return json.dumps(text, ensure_ascii=False)


def _place_text(g):
    """A graphic's place as the make is told it: a mark's place and size in r, an effect's box."""
    if g["kind"] == "mark" and g["size"] == motion_brief.OWN:
        return f"a mark: it sits at {motion_brief._list_text(g['at'])}, at {motion_brief.SIZE_TEXT[motion_brief.OWN]}"
    if g["kind"] == "mark":
        return (f"a mark: it sits at {motion_brief._list_text(g['at'])}, about "
                f"{motion_brief.size_target(g['size']):.1f} r across ({motion_brief.SIZE_TEXT[g['size']]})")
    return (f"an effect: all it draws, over the whole time it is shown, stays inside the box "
            f"{motion_brief._list_text(g['box'])} and fills most of it")


def _item_text(item):
    parts = ", ".join(item["parts"]) or "none"
    head = f"  - {_q(item['title'])} ({item['kind']}; parts: {parts})"
    if item["removed"]:
        if item["kind"] == "graphic":
            return [f"{head}: removed by the designer: leave out (do not draw it)"]
        own = " (the base's own layer: it is dropped)" if item["base"] else ""
        return [f"{head}: removed by the designer: leave to rest{own}"]
    line = f"{head}: {_q(item['summary'])}"
    if item["base"]:
        line += " The base already has this layer."
    if item["source"]["motion"]:
        line += f" Borrow from the motion {item['source']['motion']}: {_q(item['source']['text'])}"
    lines = [line] + [f"    - {_q(d)}" for d in item["details"]]
    if item["options"]:
        on = [o for o in item["options"]["list"] if o["on"]]
        lines.append("    Chosen: " + ("; ".join(f"{_q(o['label'])} ({_q(o['about'])})" for o in on) or "none"))
    if item["offer_mark"]:
        lines.append(f"    The mark {item['offer_mark']} shows only if the designer picks it in the mark box.")
    if item["comment"]:
        lines.append("    The designer's comment on this layer (follow it; it does not change the locked shapes or "
                     f"the stage times): {_q(item['comment'])}")
    return lines


def _ask_text(ask):
    way = next((w for w in ask["ways"] if w["id"] == ask["picked"]), None)
    head = f"  - {_q(ask['asked'])} (cannot be made as asked: {_q(ask['why'])})"
    if way is None:
        return f"{head}: no way picked"
    if way["id"] == SKIP:
        return f"{head}: leave out"
    return f"{head}: make it this way: {_q(way['label'])} ({_q(way['about'])})"


def plan_text(plan):
    """The plan (cleaned, with the designer's picks) as the text the make AI is given: how the request was read, the
    length, the stages numbered with their frames and ease, each layer kept with its summary, details, the code motion
    it borrows from, the options chosen (`on`) and the designer's comment (an instruction for that layer), each removed
    one as left to rest (a graphic's: left out); the graphics drawn with their place, move, count and frames, and their
    picked shape as locked (keys only); the asks with the way picked (SKIP: left out). A text of the designer's or the
    AI's is quoted: it stays within its line."""
    lines = ["Plan (the designer has settled these: follow them):",
             f"- Read: {_q(plan['read'])}",
             f"- Length: {plan['frames']} frames",
             "- Stages (each stage's keys ease as given):"]
    lines += [f"  {n}. {_q(s['name'])}, frames {s['from']}-{s['to']}, {s['ease']}: {_q(s['about'])}"
              for n, s in enumerate(plan["stages"], 1)]
    lines.append("- Layers:")
    for item in plan["items"]:
        lines += _item_text(item)
    graphics = kept_graphics(plan)
    lines.append("- New graphics (r: the eye radius; x to the right, y down, both from the graphic's anchor):"
                 if graphics else "- New graphics: none")
    for g in graphics:
        start, end = graphic_span(plan, g)
        cand = _candidate(g)
        pieces = [{"pivot": p["pivot"], "shapes": p["shapes"]} for p in cand["pieces"]]
        lines.append(f"  - {_q(g['name'])} ({_q(g['what'])}), anchor {g['anchor']}, {_place_text(g)}. "
                     f"It {motion_brief.MOVE_TEXT[g['move']]}. Count {g['count']}. Shown from frame {start} to {end}. "
                     f"Shape {_q(cand['label'])}, locked shapes: add keys only, do not change pieces or shapes "
                     f"(one key list for each of its {len(pieces)} pieces, in this order): "
                     + json.dumps(pieces, ensure_ascii=False))
    if plan["asks"]:
        lines.append("- Asked but not made as asked:")
        lines += [_ask_text(a) for a in plan["asks"]]
    return "\n".join(lines)


def _graphic_item_of(items):
    return {i["graphic"]: i for i in items if i["kind"] == "graphic"}


def _way_picked(ask):
    return next((w for w in ask["ways"] if w["id"] == ask["picked"]), None)


def keep_uncommented(old, new, fixes=None):
    """The plan the AI refined (`new`, cleaned) with what the designer did not comment on kept as the designer left it
    (`old`, cleaned), in old's order: an old item with no comment put back by its id (its removed state and option
    picks too), and so is one with a comment the new plan lost; one with a comment taken from `new` with `revised`
    True and its comment cleared; the new plan's other items after them (a second flow item or a second item of one
    graphic left out). The flow item kept keeps old's length, stages and flows; a graphic whose item is kept keeps
    old's graphic (its candidates and pick; its stages within the stages' count), the others are new's, a graphic no
    item names left out; past the caps the new plan's own graphics and items go from the back. An ask keeps old's pick
    for the same `asked` where new's ways have it, but never a way that adds a graphic (old's or new's way of that id:
    the refine was to draw it): where the plan now has a graphic old had not, the ask is taken as drawn and left out;
    else it is left unpicked, to be picked again (each said in `fixes`). Neither plan given is changed."""
    said = fixes if fixes is not None else []
    out = copy.deepcopy(new)
    olds = {i["id"] for i in old["items"]}
    news = {i["id"]: i for i in new["items"]}
    items, kept = [], set()            # kept: the ids of the items put back from old
    for o in old["items"]:
        if o["comment"] and o["id"] in news:
            items.append({**copy.deepcopy(news[o["id"]]), "revised": True, "comment": ""})
        else:
            items.append(copy.deepcopy(o))
            kept.add(o["id"])
    added = []
    for i in new["items"]:
        if i["id"] in olds:
            continue
        if (i["kind"] == "flow" and any(x["kind"] == "flow" for x in items)) or (
                i["kind"] == "graphic" and i["graphic"] in _graphic_item_of(items + added)):
            continue
        added.append(copy.deepcopy(i))
    flow = next((i for i in items if i["kind"] == "flow"), None)
    if flow is not None and flow["id"] in kept:
        out["frames"], out["stages"], out["flows"] = (copy.deepcopy(old[k]) for k in ("frames", "stages", "flows"))
    count = len(out["stages"])
    from_old = {name for name, i in _graphic_item_of(items).items() if i["id"] in kept}
    old_graphics = {g["name"]: g for g in old["graphics"]}

    def from_old_graphic(name):
        g = copy.deepcopy(old_graphics[name])
        g["stages"] = [min(max(k, 0), count - 1) for k in g["stages"]]
        return g
    graphics = [from_old_graphic(g["name"]) if g["name"] in from_old else copy.deepcopy(g) for g in new["graphics"]]
    graphics += [from_old_graphic(n) for n in old_graphics if n in from_old and n not in {g["name"] for g in graphics}]
    while len(graphics) > motion_graphics.MAX_GRAPHICS:
        own = [g for g in graphics if g["name"] not in from_old]
        graphics.remove(own[-1])
    while len(items) + len(added) > MAX_ITEMS:
        added.pop()
    items += added
    named = _graphic_item_of(items)
    out["graphics"] = [g for g in graphics if g["name"] in named]
    drawn = {g["name"] for g in out["graphics"]}
    out["items"] = [i for i in items if i["kind"] != "graphic" or i["graphic"] in drawn]
    olds_picked = {a["asked"]: _way_picked(a) for a in old["asks"]}
    added_graphics = [n for n in drawn if n not in old_graphics]
    asks = []
    for a in out["asks"]:
        was = olds_picked.get(a["asked"])
        ways = {w["id"]: w for w in a["ways"]}
        if was is None or was["id"] not in ways:
            asks.append(a)
            continue
        where = f"그대로 만들 수 없는 요청 「{a['asked']}」"
        if was["adds"] or ways[was["id"]]["adds"]:
            if added_graphics:
                said.append(f"{where}: 고른 방법 「{was['label']}」의 새 그림을 더해 뺌")
                continue
            said.append(f"{where}: 고른 방법 「{was['label']}」의 새 그림이 다듬은 연출안에 없어 방법을 다시 고르게 둠")
            a["picked"] = None
        else:
            a["picked"] = was["id"]
        asks.append(a)
    out["asks"] = asks
    return out


def plan_checks(plan):
    """{graphic name: the lines said of it before the make} for each graphic the plan draws: a mark that, held to its
    size (motion_brief.size_target, within the make's tolerance) and its place as the make holds it, would be shrunk
    into the canvas of the reference face (motion_graphics.fit_graphic; its picked shape shown over its span); an
    effect whose box reaches past that canvas."""
    ref = motion_graphics.reference()
    (w, h), r = ref["canvas"], ref["r"]
    eps = 1e-6
    frames = plan["frames"]
    shapes = {g["name"]: g for g in plan["graphics"]}
    out = {}
    for b in plan_frame(plan)["graphics"]:
        g, lines = shapes[b["name"]], []
        if b["kind"] == "effect":
            ax, ay = ref["anchors"][b["anchor"]]
            x0, y0, x1, y1 = (ax + r * b["box"][0], ay + r * b["box"][1], ax + r * b["box"][2], ay + r * b["box"][3])
            if x0 < -eps or y0 < -eps or x1 > w + eps or y1 > h + eps:
                lines.append(f"「{g['what']}」의 영역이 화면 밖으로 넘칩니다")
        else:
            keys = _shown_keys(b["from"], b["to"], frames)
            drawn = {"name": g["name"], "anchor": g["anchor"],
                     "pieces": [{**copy.deepcopy(p), "keys": copy.deepcopy(keys)} for p in _candidate(g)["pieces"]]}
            held = motion_brief._as_mark(drawn, b, frames, [], "")
            fitted = motion_graphics.fit_graphic(held, frames, [])
            if fitted is not held:
                before = max(abs(v) for v in motion_graphics._extent(held))
                s = max(abs(v) for v in motion_graphics._extent(fitted)) / before if before else 0.0
                lines.append(f"「{g['what']}」을 이 크기로 이 자리에 두면 화면 밖으로 넘쳐 {s:.1f}배로 줄어듭니다")
        out[b["name"]] = lines
    return out


def _makes(item, mark):
    """Whether an item is something the make makes, `mark` the 기호 칸's (or None): a layer of the base the designer
    removed (its layers dropped), or one of the plan's own kept (not the flow's, nor a mark offered that the 기호 칸 has
    not got: it shows only when picked there)."""
    if item["kind"] == "flow":
        return False
    if item["removed"]:
        return item["base"]
    if item["base"]:
        return False
    return not (item["kind"] == "mark" and item["offer_mark"] and item["offer_mark"] != mark)


def plan_block(plan, mark):
    """Why the make cannot be made of the plan as it is ("" when it can), the first that holds of: PLAN_NOTHING
    (nothing to make: no item makes something (_makes: a base's layer removed, or a layer of the plan's own kept that
    is not a mark offered but not picked), no graphic is drawn and no mark is picked in the 기호 칸: `mark`, or None),
    PLAN_PICK_WAY (an ask has no way picked), PLAN_REFINE (a way picked adds a graphic the plan has not got:
    「다시 다듬기」 draws it first). The screen's planBlock says the same in the same order."""
    if not any(_makes(i, mark) for i in plan["items"]) and not kept_graphics(plan) and mark is None:
        return PLAN_NOTHING
    picked = [_way_picked(a) for a in plan["asks"]]
    if any(w is None for w in picked):
        return PLAN_PICK_WAY
    if any(w["adds"] for w in picked):
        return PLAN_REFINE
    return ""


# the part of each mark of the 기호 칸 (motion_brief.IMPORTABLE): `mark:<clip>`, the clip that plays its shape
MARK_PARTS = {motion_parts.part_of_track(m): m for m in motion_brief.IMPORTABLE}


def item_marks(item):
    """The marks of the 기호 칸 a base item is a layer of (each of its parts a mark's part: MARK_PARTS), in its parts'
    order; [] for an item that is not the base's or has a part of another kind. The 기호 칸 decides these: such an item
    is in the made motion only while one of its marks is the one picked there."""
    if not item["base"] or not item["parts"] or not all(p in MARK_PARTS for p in item["parts"]):
        return []
    return [MARK_PARTS[p] for p in item["parts"]]


def held_to_mark(plan, mark):
    """(the plan with each base item of the 기호 칸's marks (item_marks) removed exactly when the 기호 칸 (`mark`, or
    None) has none of its marks, what that changed said): the make shows only the mark picked there
    (studio_server.unpicked_marks drops the others' tracks, said there), so the AI is told so and the draft's plan
    says so, as the card shows it. An item of the picked mark the designer removed comes back (said): the 기호 칸 brings
    that mark in all the same. The plan given is not changed."""
    out, fixes = copy.deepcopy(plan), []
    for item in out["items"]:
        marks = item_marks(item)
        if not marks:
            continue
        gone = mark not in marks
        if item["removed"] and not gone:
            fixes.append(f"{_said(item)}: 기호 칸에서 고른 기호라 빼지 않음 (빼려면 기호 칸을 비움)")
        item["removed"] = gone
    return out, fixes
