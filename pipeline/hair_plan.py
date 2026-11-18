"""The 헤어 tab's plan (연출안) of a hair's bending (hair_motion): what the designer reads, picks, removes and comments
on before the hair's settings are saved, in the shape of the 악세사리 tab's plan (item_plan) so the page's card is
the same.

A plan is {"read", "items", "asks"}: "read" and "asks" as item_plan's; an item is a part (front 앞머리, back 뒷머리) and
a move (follow 따라 출렁, wind 바람 살랑), at most one item of each: {"id", "title" (the server's: 「앞머리 · 따라 출렁」),
"summary", "details", "source" ({"kind": "<part>_<move>" when the hair moves so now, else ""; "text"}), "part", "kind",
"elements" (the server's: the part's element numbers, for the preview), "side": "", "base" (the hair moves so now; ✕
then turns it off), "key", "options" (1 to item_plan.OPTIONS_MAX, one on, each {"id", "label", "about", "on", "move":
{"strength"}, "said"}: "said" the server's sentence), "removed", "comment", "revised"}. The AI answers PLAN_SCHEMA's
form (an option's strength as "strength", no designer's fields). The server turns a plan into the hair's settings with
no AI (settings_of_plan): every part of the hair that bends is off but for its items kept, each at its picked
strength; item_plan.plan_block and item_plan.keep_uncommented hold for it as they are.
"""
import base64
import copy
import json

import hair_motion
import item_plan

KINDS = ("follow", "wind")
ITEMS_MAX = len(hair_motion.PARTS) * len(KINDS)
PART_WORDS = {"front": "앞머리", "back": "뒷머리"}
KIND_WORDS = {"follow": "따라 출렁", "wind": "바람 살랑"}
STRENGTH_LABELS = {"weak": "약하게", "normal": "보통", "strong": "세게"}
STRENGTH_WORDS = {"weak": "살짝 ", "normal": "", "strong": "크게 "}
SOURCE_TEXT = {"follow": "모든 헤어가 기본으로 하는 움직임입니다", "wind": "지금 이 헤어에 설정된 바람입니다"}
OFF_TEXT = "꺼 둔 움직임입니다. 되돌리면 다시 고개를 따라 출렁입니다"
_text, _bool, _id = item_plan._text, item_plan._bool, item_plan._id


def title_of(part, kind):
    return f"{PART_WORDS[part]} · {KIND_WORDS[kind]}"


def describe(part, kind, strength):
    """The server's sentence of a part's move at a strength (an option's `said`)."""
    word, how = PART_WORDS[part], STRENGTH_WORDS[strength]
    if kind == "follow":
        return f"고개와 몸을 따라 {word} 끝이 {how}출렁입니다"
    return f"모션마다 한 번 바람이 불어 {word} 끝이 {how}날렸다 돌아옵니다"


def _now(part_settings, kind):
    """The strength the part moves so now, or None."""
    got = part_settings["follow"] if kind == "follow" else part_settings["wind"]
    return None if got in (None, "off") else got


# ---------------------------------------------------------------- the AI's form
def _schema():
    text, flag = {"type": "string"}, {"type": "boolean"}

    def obj(props):
        return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}
    option = obj({"id": text, "label": text, "about": text, "on": flag,
                  "strength": {"type": "string", "enum": list(hair_motion.STRENGTHS)}})
    item = obj({"id": text, "title": text, "summary": text, "details": {"type": "array", "items": text},
                "part": {"type": "string", "enum": list(hair_motion.PARTS)}, "kind": {"type": "string", "enum": list(KINDS)},
                "key": flag, "options": {"type": "array", "items": option}})
    way = obj({"id": text, "label": text, "about": text, "adds": flag})
    ask = obj({"asked": text, "why": text, "ways": {"type": "array", "items": way}})
    return obj({"read": text, "items": {"type": "array", "items": item}, "asks": {"type": "array", "items": ask}})


PLAN_SCHEMA = _schema()


# ---------------------------------------------------------------- the plan of the settings there are (no AI)
def plan_of_settings(settings, places):
    """The hair's settings as a plan (not cleaned): an item per part of `places` ({part: [element numbers]}, the parts
    that bend) and move it does now, its one choice 「지금 그대로」 at its strength. Every part's follow is there: one
    turned off taken out (`removed`, 「되돌리기」 puts it back at normal), so it can be turned on again with no AI."""
    s = hair_motion.clean_settings(settings)
    items = []
    for part in hair_motion.PARTS:
        if part not in places:
            continue
        for kind in KINDS:
            now = _now(s[part], kind)
            if now is None and kind == "follow":
                items.append({"id": f"{part}_{kind}", "title": title_of(part, kind),
                              "summary": describe(part, kind, "normal"), "details": [], "part": part, "kind": kind,
                              "source": {"kind": "", "text": OFF_TEXT}, "key": False, "removed": True,
                              "options": [{"id": "normal", "label": STRENGTH_LABELS["normal"], "about": "", "on": True,
                                           "strength": "normal"}]})
            if now is None:
                continue
            items.append({"id": f"{part}_{kind}", "title": title_of(part, kind), "summary": describe(part, kind, now),
                          "details": [], "part": part, "kind": kind,
                          "source": {"kind": f"{part}_{kind}", "text": SOURCE_TEXT[kind]}, "key": False,
                          "options": [{**item_plan.NOW_OPTION, "on": True, "strength": now}]})
    return {"read": "", "items": items, "asks": []}


# ---------------------------------------------------------------- the plan checked
def clean_plan(plan, places, settings):
    """(the plan within its rules, what was fitted: a line each, Korean), from the AI's form or a cleaned plan back
    (the page's). Fitted and said: the read and the asks as item_plan's, words cut to their lengths, ids made unique,
    an item of a part that does not bend (left out), a second item of the same part and move (left out), an item with
    no choice (left out), choices past OPTIONS_MAX, none or two on (the first on). The title, the elements and the base
    are the server's. Refused (ValueError, Korean): not an object, a field of the wrong type, a part, move or strength
    not known."""
    if not isinstance(plan, dict) or not isinstance(plan.get("items"), list):
        raise ValueError("연출안은 {items: [...]} 객체여야 합니다")
    s = hair_motion.clean_settings(settings)
    head, fixes = item_plan.clean_plan({"read": plan.get("read"), "items": [], "asks": plan.get("asks")}, [], {})
    for ask in head["asks"]:  # (a hair has nothing to add: its parts are its layers. A way said to add one would stop
        for way in ask["ways"]:  # the save with 「다시 다듬기」 for good)
            way["adds"] = False
    out = {"read": head["read"], "items": [], "asks": head["asks"]}
    used, seen = set(), set()
    for i, x in enumerate(plan["items"]):
        if not isinstance(x, dict):
            raise ValueError("항목은 객체여야 합니다")
        part, kind = x.get("part"), x.get("kind")
        if part not in hair_motion.PARTS:
            raise ValueError(f"항목 {i + 1}: part는 {', '.join(hair_motion.PARTS)} 중 하나여야 합니다")
        if kind not in KINDS:
            raise ValueError(f"항목 {i + 1}: kind는 {', '.join(KINDS)} 중 하나여야 합니다")
        title = title_of(part, kind)
        where = f"항목 {title}"
        if part not in places:
            fixes.append(f"{where}: 이 헤어는 {PART_WORDS[part]}가 휘지 않아 뺌")
            continue
        if (part, kind) in seen:
            fixes.append(f"{where}: 같은 부분과 움직임이 둘이라 뒤의 것을 뺌")
            continue
        options = x.get("options")
        if not isinstance(options, list):
            raise ValueError(f"{where}: 선택지(options)는 목록이어야 합니다")
        if not options:
            fixes.append(f"{where}: 선택지가 없어 뺌")
            continue
        if len(options) > item_plan.OPTIONS_MAX:
            fixes.append(f"{where}: 선택지는 {item_plan.OPTIONS_MAX}개까지 남김")
            options = options[:item_plan.OPTIONS_MAX]
        clean_options, option_ids = [], set()
        for o in options:
            if not isinstance(o, dict):
                raise ValueError(f"{where}: 선택지는 {{id, label, about, on, strength}} 객체여야 합니다")
            move = o.get("move")  # (a cleaned plan's choice: {"strength"}; the AI's: "strength")
            strength = o.get("strength", move.get("strength") if isinstance(move, dict) else None)
            if strength not in hair_motion.STRENGTHS:
                raise ValueError(f"{where}: 세기는 {', '.join(hair_motion.STRENGTHS)} 중 하나여야 합니다")
            clean_options.append({"id": _id(o.get("id"), option_ids, f"{where} 선택지", []),
                                  "label": _text(o.get("label"), item_plan.MAX_LABEL, f"{where} 선택지", fixes)
                                  or STRENGTH_LABELS[strength],
                                  "about": _text(o.get("about"), item_plan.MAX_ABOUT, f"{where} 선택지 설명", fixes),
                                  "on": o.get("on") is True, "move": {"strength": strength},
                                  "said": describe(part, kind, strength)})
        on = [o for o in clean_options if o["on"]]
        if len(on) != 1:
            fixes.append(f"{where}: 고른 선택지가 없어 첫 것을 고름" if not on else
                         f"{where}: 고른 선택지가 여럿이라 첫 것만 남김")
            first = on[0] if on else clean_options[0]
            for o in clean_options:
                o["on"] = o is first
        picked = next(o for o in clean_options if o["on"])
        details = x.get("details") if isinstance(x.get("details"), list) else []
        if len(details) > item_plan.DETAILS_MAX:
            fixes.append(f"{where}: 설명은 {item_plan.DETAILS_MAX}줄까지 남김")
        source = x.get("source") if isinstance(x.get("source"), dict) else {}
        base = _now(s[part], kind) is not None
        seen.add((part, kind))
        out["items"].append({
            "id": _id(x.get("id"), used, where, fixes), "title": title,
            "summary": _text(x.get("summary"), item_plan.MAX_SUMMARY, f"{where} 요약", fixes) or picked["said"],
            "details": [_text(d, item_plan.MAX_DETAIL, f"{where} 설명", fixes) for d in details[:item_plan.DETAILS_MAX]],
            "source": {"kind": f"{part}_{kind}" if base else "",
                       "text": _text(source.get("text"), item_plan.MAX_SOURCE, f"{where} 참고", fixes)},
            "part": part, "kind": kind, "elements": list(places[part]), "side": "", "base": base,
            "key": _bool(x.get("key"), f"{where} key"), "options": clean_options,
            "removed": _bool(x.get("removed"), f"{where} removed"),
            "comment": _text(x.get("comment"), item_plan.MAX_COMMENT, f"{where} 코멘트", fixes),
            "revised": _bool(x.get("revised"), f"{where} revised")})
    return out, fixes


def settings_of_plan(plan, places):
    """The hair's settings of a cleaned plan: the parts that bend (`places`) off but for their items kept, each at its
    picked strength; the parts that do not bend as by default (nothing to keep for them)."""
    out = copy.deepcopy(hair_motion.DEFAULT)
    for part in places:
        out[part] = {"follow": "off", "wind": None}
    for item in plan["items"]:
        if item["removed"] or item["part"] not in places:
            continue
        on = next(o for o in item["options"] if o["on"])
        out[item["part"]]["follow" if item["kind"] == "follow" else "wind"] = on["move"]["strength"]
    return out


# ---------------------------------------------------------------- what the AI is told
SYSTEM_TEXT = """\
You plan how the hair of a cartoon avatar app moves: its ends bend while its roots stay on the head. You answer with \
a plan (연출안), a JSON object of the given schema, written for a designer in plain Korean sentences. The studio turns \
the plan into the hair's settings with no further AI; the designer reads it, picks among the choices, removes items, \
comments, and saves.

The picture shows the hair alone, each drawn element boxed with its number. The hair has up to two parts, each a \
whole layer of the drawing (it cannot be cut into strands): "front" (앞머리: the bangs and side locks over the face) \
and "back" (뒷머리: what hangs behind). You are told which parts bend; only those can move.

Two moves, each a part may have once:
- "follow" (따라 출렁): the ends lag a beat behind the head and the body and settle, in every motion. Every hair \
has it by default.
- "wind" (바람 살랑): once in every motion a gentle gust pushes the ends to the screen's right, they flutter a little \
and come back. No hair has it by default.
Each at a strength: "weak" (약하게), "normal" (보통), "strong" (세게).

The plan:
- "read": how you read the request, one or two Korean sentences.
- "items": every move of every part after the request, at most {items_max}: those the hair has now that the request \
does not change (one option, "지금 그대로", at their strength now), those it changes, and new ones. A move left out is \
turned off. An item:
  - "id": a-z then a-z0-9_ (at most 24), unique; keep the id of an item the plan you are shown has ("front_follow", \
"back_wind" for new ones).
  - "title": a few words; "summary": what it does, one plain Korean sentence a designer understands at once; \
"details": up to {details_max} more sentences when they help. No jargon, no numbers.
  - "part", "kind": the part and the move.
  - "key": true for the 1 to 2 items that carry what the request asks for; false for the others.
  - "options": 1 to {options_max} real choices of strength, exactly one "on" (your pick), each a Korean "label" (a \
few words), an "about" (a sentence of how it looks) and its "strength". Never an option of not moving: the designer \
removes the item for that.
- "asks": what the request asks that cannot be made as asked (at most {asks_max}): one strand or a braid alone, a \
part that does not bend, another colour or length, a move that is neither follow nor wind. Each: "asked" (the \
request's words), "why" (a Korean sentence), "ways" (up to {ways_max} ways it can be made instead, each an "id", a \
"label", an "about" and "adds": false). The studio adds 「빼고 만들기」 (leave it out) as the last way itself.

Keep to the house style: slow and calm, slight; hair never whips about.

With "The plan the designer has now" in the request: keep every item id. Answer each comment on its item (rewrite \
that item as the comment asks); items with no comment come back as they are. With "The request the plan was asked \
with" too, the request changed: write the plan anew for the new request.
"""


def system_text():
    return SYSTEM_TEXT.format(items_max=ITEMS_MAX, details_max=item_plan.DETAILS_MAX, options_max=item_plan.OPTIONS_MAX,
                              asks_max=item_plan.ASKS_MAX, ways_max=item_plan.WAYS_MAX - 1)


def _for_ai(plan):
    """A cleaned plan as the AI is shown it: without the server's sentences, elements and base marks."""
    out = copy.deepcopy(plan)
    for item in out["items"]:
        for k in ("base", "elements", "side"):
            item.pop(k, None)
        for o in item["options"]:
            o.pop("said", None)
            o["strength"] = o.pop("move", {}).get("strength")
    return out


def build_messages(request, item, places, settings, picture, card=None, card_request=None):
    """(system text, content blocks) of a hair plan's request: the picture, the parts that bend and their element
    numbers, the settings and the moves now, the plan the designer has open to refine (card) with the request it was
    asked with when that is not this one, the request."""
    now = [{"id": i["id"], "part": i["part"], "kind": i["kind"], "strength": i["options"][0]["strength"]}
           for i in plan_of_settings(settings, places)["items"] if not i.get("removed")]
    text = [f"Hair: {item}.",
            "Its parts that bend (element numbers on the picture): " +
            ("; ".join(f"{p}: elements {places[p]}" for p in places) if places else "none"),
            "Its settings now: " + json.dumps(hair_motion.clean_settings(settings), ensure_ascii=False),
            "Its moves now: " + (json.dumps(now, ensure_ascii=False) if now else "none")]
    if card is not None:
        text.append("The plan the designer has now: " + json.dumps(_for_ai(card), ensure_ascii=False))
        if card_request is not None and card_request.strip() != request.strip():
            text.append(f"The request the plan was asked with: {card_request}")
    text.append(f"Request: {request}")
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                            "data": base64.b64encode(picture).decode()}},
               {"type": "text", "text": "\n\n".join(text)}]
    return system_text(), content


def fake_plan(settings, places):
    """The fake connection's answer: the settings there are as a plan (as the AI answers: no move turned off)."""
    plan = plan_of_settings(settings, places)
    return {**plan, "items": [i for i in plan["items"] if not i.get("removed")],
            "read": "연결 방식 fake: 지금 설정을 연출안으로 옮김"}
