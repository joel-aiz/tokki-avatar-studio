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
            the 기호 칸 (`offer_mark`: a key of motion_brief.IMPORTABLE), and the designer's: `removed`, `comment`,
            `revised` (rewritten from a comment). There is one flow item, with no options (its other choices are
            `flows`), and one item for each graphic
  graphics  the new graphics, their place as motion_brief's graphics (kind, anchor, at, box, size, move, count), the
            stages they show in ([first, last], inclusive: graphic_span gives the frames), 1 to MAX_CANDIDATES shape
            candidates (pieces of a pivot and shapes, cleaned as motion_graphics cleans an unkeyed graphic) and the one
            picked
  asks      what cannot be made as asked, why, and up to MAX_WAYS ways it can be made, the last always SKIP (leave it
            out), and the way picked (None until the designer picks)
The AI answers in PLAN_SCHEMA's form ("" for no name, an options of an empty list for none; the designer's fields and
the picks left out); clean_plan takes that form or a cleaned plan back, as motion_brief.clean_brief takes a brief: a
wrong format or a name it does not know is refused (ValueError, in Korean), the rest is cut, moved or turned and said.
"""
import copy
import re

import numpy as np

import motion_brief
import motion_edit
import motion_graphics
import motion_parts
import motions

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
MAX_STAGES = motion_brief.MAX_STEPS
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
WHOLE_STAGE = motion_brief.WHOLE_STEP
MOVED = 1e-3                      # a base's track moves when it is this far from its rest at a point

# the code motions a plan may borrow from (motions.ALL: each function is named as the motion it makes); never the
# designers' (user_motions/) nor an imported Lottie
CODE_MOTIONS = tuple(make.__name__ for make in motions.ALL)

KEYS = ("read", "frames", "stages", "flows", "items", "graphics", "asks")
STAGE_KEYS = ("name", "about", "from", "to", "ease")
FLOW_KEYS = ("id", "label", "about", "stages")
OWN = ("removed", "comment", "revised")   # the designer's fields of an item (not in the AI's answer)
ITEM_KEYS = ("id", "kind", "title", "summary", "details", "source", "base", "parts", "options", "graphic",
             "offer_mark", *OWN)
ITEM_REQUIRED = tuple(k for k in ITEM_KEYS if k not in OWN)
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
    motion_brief.BRIEF_SCHEMA): no name is "", no options an options of an empty list."""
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
                 "ease": {"type": "string", "enum": list(motion_brief.STEP_EASES),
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
                       "description": "kind mark: an existing mark offered for the 기호 칸; else \"\""}})
    place = copy.deepcopy(motion_brief.BRIEF_SCHEMA["properties"]["graphics"]["items"])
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
    ask = obj({"asked": text(f"what is asked, in Korean (at most {motion_brief.MAX_ASK} characters)"),
               "why": text(f"why it cannot be made as asked, in Korean (at most {motion_brief.MAX_ASK} characters)"),
               "ways": arr(way, f"at most {MAX_WAYS} ways it can be made, the last \"{SKIP}\" (leave it out)")})
    return obj({
        "read": text(f"how the request was read, a sentence or two in Korean (at most {MAX_READ} characters)"),
        "frames": whole,
        "stages": stages,
        "flows": arr(flow, f"up to {MAX_FLOWS} other flows to pick from"),
        "items": arr(item, f"the layers, at most {MAX_ITEMS}"),
        "graphics": arr(place, f"the new graphics, at most {motion_graphics.MAX_GRAPHICS}"),
        "asks": arr(ask, f"what cannot be made as asked, at most {motion_brief.MAX_IMPOSSIBLE}")})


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
    """The stages in order from 0 to `frames`, no gap and no overlap, at most MAX_STAGES (as motion_brief._steps puts
    the steps): an ease not known is refused; a stage the wrong way round turned, one of no length or outside the
    length left out, one past it cut; each then starts where the one before ends (the first at 0), one inside the one
    before left out; the last ends at the length; none is one stage of the whole. Each change said."""
    out = []
    for i, s in enumerate(_list(stages, where)):
        s = _obj(s, f"{where} {i + 1}", STAGE_KEYS, STAGE_KEYS)
        name = _text(s["name"], MAX_STAGE_NAME, f"{where} {i + 1} 이름", fixes)
        at = f"{where} {name}" if name.strip() else f"{where} {i + 1}"
        about = _text(s["about"], MAX_ABOUT, f"{at} 설명", fixes)
        if s["ease"] not in motion_brief.STEP_EASES:
            raise ValueError(f"{at}: 들어가는 방식(ease)은 " + ", ".join(
                f"{e}({motion_brief.STEP_EASE_LABELS[e]})" for e in motion_brief.STEP_EASES)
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
    removed = _bool(x.get("removed", False), f"{where} removed")
    comment = _text(x.get("comment", ""), MAX_COMMENT, f"{where} 코멘트", fixes)
    revised = _bool(x.get("revised", False), f"{where} revised")
    return {"id": iid, "kind": kind, "title": title, "summary": summary, "details": details, "source": source,
            "base": is_base, "parts": parts, "options": options, "graphic": graphic, "offer_mark": offer,
            "removed": removed, "comment": comment, "revised": revised}


def _graphic_item(g, used):
    """The item of a graphic the plan had none for, told by its `what`."""
    return {"id": _free_id(g["name"], used), "kind": "graphic", "title": g["what"][:MAX_TITLE],
            "summary": g["what"], "details": [], "source": {"motion": None, "text": NEW_SOURCE}, "base": False,
            "parts": [f"graphic:{g['name']}"], "options": None, "graphic": g["name"], "offer_mark": None,
            "removed": False, "comment": "", "revised": False}


def _flow_item(stages, used):
    """The flow item of a plan that had none: its summary the first stage's line."""
    return {"id": _free_id("flow", used), "kind": "flow", "title": FLOW_TITLE,
            "summary": stages[0]["about"][:MAX_SUMMARY], "details": [], "source": {"motion": None, "text": ""},
            "base": False, "parts": [], "options": None, "graphic": None, "offer_mark": None,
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
    """What cannot be made as asked, at most motion_brief.MAX_IMPOSSIBLE, each with its ways and the way picked (None,
    or one of its ways: another left unpicked, said)."""
    out = []
    for i, a in enumerate(_capped(_list(asks, "그대로 만들 수 없는 요청"), motion_brief.MAX_IMPOSSIBLE, fixes,
                                  "그대로 만들 수 없는 요청")):
        where = f"그대로 만들 수 없는 요청 {i + 1}"
        a = _obj(a, where, ASK_KEYS, ASK_REQUIRED)
        asked = _text(a["asked"], motion_brief.MAX_ASK, f"{where} 요청", fixes)
        why = _text(a["why"], motion_brief.MAX_ASK, f"{where} 이유", fixes)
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
