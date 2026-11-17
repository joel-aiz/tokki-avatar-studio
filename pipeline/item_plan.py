"""The 악세사리 · 바디템 tabs' plan (연출안) of an item's secondary motion: what the designer reads, picks, removes and
comments on before the item's motion is saved, in plain Korean sentences, as the motion maker's plan (motion_plan) is.

A plan is {"read", "items", "asks"}:
  read   how the AI read the request, a sentence or two
  items  the item's moving parts, each an item: a title ("왼쪽 날개"), a summary sentence, details, what it borrows
         (`source`: {"kind": the code's kind it moves by now, "" for a new part; "text": a sentence}), the elements it
         is made of (item_brief.elements_of's numbers: picked on the preview's boxes) and the side, whether the item
         moves it now (`base`: its source kind is one the item has; ✕ then takes that motion out), whether it carries
         what the request asks for (`key`, 핵심: a plan from before it has none, read as false), its choices
         (`options`: 1 to OPTIONS_MAX, exactly one on, each a sentence and a move: item_brief's part fields, `move` one
         of accessories.MOVES or "keep"; `said`: the server's own sentence of the move, recomputed each time), and the
         designer's: `removed`, `comment`, `revised` (rewritten from a comment)
  asks   what cannot be made as asked, why, and up to WAYS_MAX ways, the last always SKIP, and the way picked
The AI answers in PLAN_SCHEMA's form (no designer's fields, no picks, no `said`, no `base`). The server turns a plan into
the item's settings with no AI: brief_of_plan (the parts kept with their picked moves) -> item_brief.clean_brief ->
item_brief.rules_of. A move kept ("keep") is the code's kind as it moves every item of it; any other move is the
item's own (u_<item>_<n>), so a choice here moves this item alone.
"""
import copy
import json
import re

import accessories
import item_brief

ITEMS_MAX = item_brief.PARTS_MAX
OPTIONS_MAX = 3
DETAILS_MAX = 3
ASKS_MAX, WAYS_MAX = 4, 4
MAX_READ, MAX_TITLE, MAX_SUMMARY, MAX_DETAIL, MAX_SOURCE = 300, 20, 160, 160, 120
MAX_LABEL, MAX_ABOUT, MAX_ASKED, MAX_COMMENT = 30, 120, 80, 300
SKIP, SKIP_LABEL, SKIP_ABOUT = "skip", "빼고 만들기", "이 요청은 빼고 나머지를 만듭니다"
NOW_OPTION = {"id": "now", "label": "지금 그대로", "about": "저장된 움직임을 그대로 둡니다"}
OWN = ("removed", "comment", "revised")   # the designer's fields of an item (not in the AI's answer)
ID = re.compile(r"[a-z][a-z0-9_]{0,23}")
MOVE_FIELDS = ("move", "strength", "repeat", "from", "to", "count", "pivot", "reverse")
# what stops a save (plan_block, in this order; the page's itemPlanBlock says the same, and before them an item kept
# with no element to move: the server leaves such an item out as it cleans, the page stops it)
PICK_WAY = "그대로 만들 수 없는 요청의 만들 방법을 골라 주세요"
REFINE = "새 부분이 더해지는 방법을 골랐습니다. 「다시 다듬기」를 눌러 주세요"

# the code's kinds by their names on the card (motion.js's ACCESSORY_KINDS: tests/test_item_plan.py keeps them alike)
KIND_LABELS = {"flap": "날개 파닥임", "ear": "귀 까딱임", "spin": "회전", "flash": "번쩍임", "flicker": "일렁임",
               "swing": "흔들기", "sparkle": "반짝이", "whirl": "돌리기", "tap": "탁탁 치기", "ripple": "물결",
               "bubble": "비눗방울", "slash": "휘두르기", "glint": "반사광", "power": "전투력 숫자", "twinkle": "반짝임",
               "rain": "빗줄기", "drip": "빗방울", "sway": "살랑", "float": "둥실", "jelly": "말랑", "wiggle": "까딱",
               "fan": "부채 살랑", "buzz": "윙윙", "steam": "김", "tailsway": "꼬리 살랑", "pulse": "파동",
               "shake": "위아래 흔들기", "billow": "펄럭임", "slosh": "출렁임", "flame": "불꽃 분사",
               "antenna": "안테나 조정", "signal_L": "전파 수신", "signal_R": "전파 수신", "screen": "화면 롤링 띠",
               "sniff": "킁킁"}
PIVOT_WORDS = {"center": "가운데", "bottom": "아래", "top": "위", "left": "왼쪽 끝", "right": "오른쪽 끝",
               "bottom_left": "왼쪽 아래", "bottom_right": "오른쪽 아래", "parent": "붙은 곳"}
STRENGTH_WORDS = {"weak": "살짝 ", "normal": "", "strong": "크게 "}
MOVE_VERBS = {"swing": "흔들립니다", "tilt": "까딱입니다", "float": "둥실 떴다 내려옵니다", "breathe": "커졌다 돌아옵니다",
              "blink": "흐려졌다 돌아옵니다", "bounce": "통통 튑니다"}
REVERSE_WORDS = {"swing": "반대쪽 먼저", "tilt": "반대쪽으로", "float": "아래로", "bounce": "아래로",
                 "breathe": "작아지게"}
PIVOTED = ("swing", "tilt", "breathe")   # the moves whose pivot the sentence says


def kind_label(kind):
    """A code kind's name on the card (flap_L 날개 파닥임); an item's own 직접 만든 움직임."""
    if accessories.CUSTOM.fullmatch(kind or ""):
        return "직접 만든 움직임"
    return KIND_LABELS.get(kind) or KIND_LABELS.get(re.sub(r"_(L|R|\d+)$", "", kind or ""), kind)


def _object(word):
    """The word with its object particle: 을 after a final consonant (끝을), else 를 (아래를)."""
    last = word[-1]
    return word + ("을" if "가" <= last <= "힣" and (ord(last) - ord("가")) % 28 else "를")


def _secs(f):
    return f"{round(f / accessories.PERIOD, 2):g}"


def describe(move, kind=""):
    """The server's sentence of a part's move (an option's `said`): 「1초마다 아래를 기준으로 살짝 흔들립니다 (0~0.67초)」,
    「처음에 한 번, 크게 2번 통통 튑니다 (0.13~1.33초)」, 「지금의 「날개 파닥임」 움직임 그대로입니다…」."""
    if move["move"] == item_brief.KEEP:
        return f"지금의 「{kind_label(kind)}」 움직임 그대로입니다. 같은 움직임을 쓰는 다른 아이템과 함께 움직입니다"
    m = move["move"]
    when = "처음에 한 번, " if move["repeat"] == "once" else "1초마다 "
    pivot = f"{_object(PIVOT_WORDS[move['pivot']])} 기준으로 " if m in PIVOTED else ""
    way = f"{REVERSE_WORDS[m]} " if move.get("reverse") and m in REVERSE_WORDS else ""
    count = f"{move['count']}번 " if move["count"] > 1 else ""
    return (f"{when}{pivot}{STRENGTH_WORDS[move['strength']]}{way}{count}{MOVE_VERBS[m]} "
            f"({_secs(move['from'])}~{_secs(move['to'])}초)")


# ---------------------------------------------------------------- the AI's form
def _schema():
    text = {"type": "string"}
    flag, whole = {"type": "boolean"}, {"type": "integer"}

    def obj(props):
        return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}
    move = obj({"move": {"type": "string", "enum": [item_brief.KEEP, *accessories.MOVES]},
                "strength": {"type": "string", "enum": list(item_brief.STRENGTHS)},
                "repeat": {"type": "string", "enum": list(item_brief.REPEATS)},
                "from": whole, "to": whole, "count": whole,
                "pivot": {"type": "string", "enum": list(accessories.MOVE_PIVOTS)}, "reverse": flag})
    option = obj({"id": text, "label": text, "about": text, "on": flag, "move": move})
    item = obj({"id": text, "title": text, "summary": text, "details": {"type": "array", "items": text},
                "source": obj({"kind": text, "text": text}),
                "elements": {"type": "array", "items": whole}, "side": {"type": "string", "enum": list(item_brief.SIDES)},
                "key": flag, "options": {"type": "array", "items": option}})
    way = obj({"id": text, "label": text, "about": text, "adds": flag})
    ask = obj({"asked": text, "why": text, "ways": {"type": "array", "items": way}})
    return obj({"read": text, "items": {"type": "array", "items": item}, "asks": {"type": "array", "items": ask}})


PLAN_SCHEMA = _schema()


# ---------------------------------------------------------------- the plan of the settings there are (no AI)
def plan_of_rules(rules, layers):
    """The item's saved settings as a plan: a part each drawn kind (item_brief.brief_of_rules), each the item's now
    (`base`), its one choice 「지금 그대로」 (its move as saved: an own move's exact amount kept). Not yet cleaned."""
    items = []
    for i, part in enumerate(item_brief.brief_of_rules(rules, layers)["parts"]):
        move = {k: part[k] for k in MOVE_FIELDS}
        if "amount" in part:
            move["amount"] = part["amount"]
        own = accessories.CUSTOM.fullmatch(part["keep"])
        items.append({"id": f"p{i + 1}", "title": part["name"], "summary": describe(move, part["keep"]), "details": [],
                      "source": {"kind": part["keep"],
                                 "text": "이 아이템만의 움직임입니다" if own else
                                 f"지금 이 아이템이 쓰는 「{kind_label(part['keep'])}」 움직임입니다"},
                      "elements": part["elements"], "side": part["side"], "key": False,
                      "options": [{**NOW_OPTION, "on": True, "move": move}]})
    return {"read": "", "items": items, "asks": []}


# ---------------------------------------------------------------- the plan checked
def _text(v, most, where, fixes, default=""):
    if v is None:
        return default
    if not isinstance(v, str):
        raise ValueError(f"{where}: 글이어야 합니다")
    t = " ".join(v.split())
    if len(t) > most:
        fixes.append(f"{where}: {most}자까지 줄임")
    return t[:most]


def _bool(v, where, default=False):
    if v is None:
        return default
    if not isinstance(v, bool):
        raise ValueError(f"{where}: 참·거짓이어야 합니다")
    return v


def _id(v, used, where, fixes):
    if not isinstance(v, str) or not ID.fullmatch(v):
        fixes.append(f"{where}: id를 새로 붙임")
        v = "part"
    base, n = v, 2
    while v in used:
        v = f"{base[:20]}_{n}"
        n += 1
    used.add(v)
    return v


def clean_plan(plan, elements, rules):
    """(the plan within its rules, what was fitted: a line each, Korean), from the AI's form or a cleaned plan back
    (the page's). Fitted and said: words cut to their lengths, ids made unique, element numbers there are not and items
    with none left (left out), a source kind the item has not (a new part), each choice's move as item_brief.clean_brief
    fits a part's (frames, count, strength, a keep with nothing to keep), choices past OPTIONS_MAX, none or two on (the
    first on), items past ITEMS_MAX, asks past ASKS_MAX, ways past WAYS_MAX with SKIP last, a pick that is no way.
    Refused (ValueError, Korean): not an object, a field of the wrong type, a move, side, strength, repeat or pivot not
    known."""
    if not isinstance(plan, dict) or not isinstance(plan.get("items"), list):
        raise ValueError("연출안은 {items: [...]} 객체여야 합니다")
    fixes, used = [], set()
    drawn = {k for k in rules if k not in accessories.GENERATED and k not in accessories.TRACK_KINDS}
    out = {"read": _text(plan.get("read"), MAX_READ, "읽은 대로", fixes), "items": [], "asks": []}
    for i, x in enumerate(plan["items"]):
        if not isinstance(x, dict):
            raise ValueError("항목은 객체여야 합니다")
        title = _text(x.get("title"), MAX_TITLE, f"항목 {i + 1} 이름", fixes) or f"부분 {i + 1}"
        where = f"항목 {title}"
        if len(out["items"]) >= ITEMS_MAX:
            fixes.append(f"{where}: 뺌 (항목은 {ITEMS_MAX}개까지)")
            continue
        source = x.get("source") if isinstance(x.get("source"), dict) else {}
        kind = source.get("kind") or ""
        if not isinstance(kind, str):
            raise ValueError(f"{where}: source.kind는 글이어야 합니다")
        if kind and kind not in drawn:
            fixes.append(f"{where}: 지금 움직임({kind[:40]})이 이 아이템에 없어 새 부분으로 봄")
            kind = ""
        options = x.get("options")
        if not isinstance(options, list):
            raise ValueError(f"{where}: 선택지(options)는 목록이어야 합니다")
        if not options:   # (the answer is paid for: the item left out, the rest kept)
            fixes.append(f"{where}: 선택지가 없어 뺌")
            continue
        if len(options) > OPTIONS_MAX:
            fixes.append(f"{where}: 선택지는 {OPTIONS_MAX}개까지 남김")
            options = options[:OPTIONS_MAX]
        clean_options, option_ids, kept = [], set(), None
        for j, o in enumerate(options):
            if not isinstance(o, dict) or not isinstance(o.get("move"), dict):
                raise ValueError(f"{where}: 선택지는 {{id, label, about, on, move}} 객체여야 합니다")
            part = {"name": title, "elements": x.get("elements"), "side": x.get("side", ""), "keep": kind,
                    **{k: o["move"].get(k) for k in MOVE_FIELDS}}
            if "amount" in o["move"]:
                part["amount"] = o["move"]["amount"]
            brief, more = item_brief.clean_brief({"parts": [part]}, elements, rules)
            fixes.extend(line for line in more if line not in fixes)   # (the elements' and the kind's: said once)
            if not brief["parts"]:   # (no element there: the item is left out)
                kept = None
                break
            p = kept = brief["parts"][0]
            move = {k: p[k] for k in MOVE_FIELDS}
            if "amount" in p:
                move["amount"] = p["amount"]
            label = _text(o.get("label"), MAX_LABEL, f"{where} 선택지", fixes) or f"안 {j + 1}"
            clean_options.append({"id": _id(o.get("id"), option_ids, f"{where} 선택지", []), "label": label,
                                  "about": _text(o.get("about"), MAX_ABOUT, f"{where} 선택지 설명", fixes),
                                  "on": o.get("on") is True, "move": move, "said": describe(move, p["keep"])})
        if kept is None:
            continue
        on = [o for o in clean_options if o["on"]]
        if len(on) != 1:
            fixes.append(f"{where}: 고른 선택지가 없어 첫 것을 고름" if not on else
                         f"{where}: 고른 선택지가 여럿이라 첫 것만 남김")
            first = on[0] if on else clean_options[0]
            for o in clean_options:
                o["on"] = o is first
        details = x.get("details") if isinstance(x.get("details"), list) else []
        if len(details) > DETAILS_MAX:
            fixes.append(f"{where}: 설명은 {DETAILS_MAX}줄까지 남김")
        out["items"].append({
            "id": _id(x.get("id"), used, where, fixes), "title": title,
            "summary": _text(x.get("summary"), MAX_SUMMARY, f"{where} 요약", fixes),
            "details": [_text(d, MAX_DETAIL, f"{where} 설명", fixes) for d in details[:DETAILS_MAX]],
            "source": {"kind": kept["keep"], "text": _text(source.get("text"), MAX_SOURCE, f"{where} 참고", fixes)},
            "elements": kept["elements"], "side": kept["side"], "base": kept["keep"] in drawn,
            "key": _bool(x.get("key"), f"{where} key"), "options": clean_options,
            "removed": _bool(x.get("removed"), f"{where} removed"),
            "comment": _text(x.get("comment"), MAX_COMMENT, f"{where} 코멘트", fixes),
            "revised": _bool(x.get("revised"), f"{where} revised")})
    asks = plan.get("asks") if isinstance(plan.get("asks"), list) else []
    if len(asks) > ASKS_MAX:
        fixes.append(f"그대로 만들 수 없는 요청은 {ASKS_MAX}개까지 남김")
    for a in asks[:ASKS_MAX]:
        if not isinstance(a, dict) or not isinstance(a.get("ways"), list):
            raise ValueError("그대로 만들 수 없는 요청은 {asked, why, ways} 객체여야 합니다")
        asked = _text(a.get("asked"), MAX_ASKED, "그대로 만들 수 없는 요청", fixes)
        ways, way_ids = [], set()
        for w in a["ways"]:
            if not isinstance(w, dict):
                raise ValueError(f"「{asked}」: 방법은 객체여야 합니다")
            if w.get("id") == SKIP:
                continue
            ways.append({"id": _id(w.get("id"), way_ids, f"「{asked}」 방법", []),
                         "label": _text(w.get("label"), MAX_LABEL, f"「{asked}」 방법", fixes),
                         "about": _text(w.get("about"), MAX_ABOUT, f"「{asked}」 방법 설명", fixes),
                         "adds": _bool(w.get("adds"), f"「{asked}」 adds")})
        if len(ways) > WAYS_MAX - 1:
            fixes.append(f"「{asked}」: 방법은 {WAYS_MAX}개까지 남김")
            ways = ways[:WAYS_MAX - 1]
        ways.append({"id": SKIP, "label": SKIP_LABEL, "about": SKIP_ABOUT, "adds": False})
        picked = a.get("picked")
        out["asks"].append({"asked": asked, "why": _text(a.get("why"), MAX_ASKED, f"「{asked}」 이유", fixes),
                            "ways": ways, "picked": picked if any(w["id"] == picked for w in ways) else None})
    return out, fixes


def brief_of_plan(plan):
    """The brief (item_brief's form, to be cleaned) of a cleaned plan: a part each item kept, with its picked move."""
    parts = []
    for item in plan["items"]:
        if item["removed"]:
            continue
        on = next(o for o in item["options"] if o["on"])
        parts.append({"name": item["title"], "elements": item["elements"], "side": item["side"],
                      "keep": item["source"]["kind"], **copy.deepcopy(on["move"])})
    return {"note": plan["read"], "parts": parts, "impossible": []}


def plan_block(plan):
    """Why a cleaned plan cannot be saved ("" it can): an ask with no way picked, a way picked that adds a part (it
    needs 「다시 다듬기」)."""
    picked = [next((w for w in a["ways"] if w["id"] == a["picked"]), None) for a in plan["asks"]]
    if any(w is None for w in picked):
        return PICK_WAY
    if any(w["adds"] for w in picked):
        return REFINE
    return ""


def keep_uncommented(answer, card, same_request):
    """A refined plan (cleaned) with what the designer did not ask to change put back: with the same request, each
    item of the card with no comment as the designer left it (also when the AI lost it), each item with a comment the
    AI's, marked `revised` (its comment answered: emptied), a commented item the AI lost back with its comment, and
    the ways picked of the asks it asked again. With another request the answer as it is."""
    if not same_request:
        return answer
    out = copy.deepcopy(answer)
    theirs = {i["id"]: i for i in out["items"]}
    items = []
    for mine in card["items"]:
        got = theirs.pop(mine["id"], None)
        if not mine["comment"].strip():
            items.append(copy.deepcopy(mine))
        elif got is not None:
            items.append({**got, "revised": True, "comment": ""})
        else:
            items.append(copy.deepcopy(mine))
    items.extend(theirs.values())   # (the AI's new items, after the card's)
    out["items"] = items[:ITEMS_MAX]
    picks = {a["asked"]: a["picked"] for a in card["asks"] if a["picked"]}
    for a in out["asks"]:
        if a["picked"] is None and any(w["id"] == picks.get(a["asked"]) for w in a["ways"]):
            a["picked"] = picks[a["asked"]]
    return out


# ---------------------------------------------------------------- what the AI is told
SYSTEM_TEXT = """\
You plan the secondary motion of one item of a cartoon avatar app: a back item, a held item, a hat, a hood, a face \
item. Some of its parts move on their own, over whatever the avatar does. You answer with a plan (연출안), a JSON \
object of the given schema, written for a designer in plain Korean sentences. The studio turns the plan into the \
item's settings with no further AI; the designer reads it, picks among the choices, removes parts, comments, and \
saves.

The picture shows the item alone, each drawn element boxed with its number, the screen's middle a dashed line. \
"L" and "R" are the left and right of the picture (the screen), not the avatar's own. A part is made of element \
numbers. One element may span both sides (two wings drawn as one shape): give it with side "L" or "R" to move one \
side of it; side "" moves all of it. Two parts never move the same element on the same side.

The plan:
- "read": how you read the request, one or two Korean sentences.
- "items": every moving part of the item after the request, at most {items_max}: the parts it has now that the \
request does not change (as they are: one option of move "keep"), the parts it changes, and new ones. An item:
  - "id": a-z then a-z0-9_ (at most 24), unique; keep the id of a part the plan you are shown has.
  - "title": the part's name a designer would use ("왼쪽 날개", "별", "귀 끝").
  - "summary": what it does, one plain Korean sentence a designer understands at once, its time at the end in \
parentheses ("1초마다 날개 끝이 살짝 들렸다 내려옵니다 (0~0.67초)"); "details": up to {details_max} more sentences \
when they help; no jargon, no numbers but times.
  - "source": "kind" the code's kind the part moves by now (the item's parts now are listed with their kinds), "" \
for a new part; "text" a sentence of what it keeps or borrows ("지금의 날개 파닥임을 그대로 둡니다", "이 아이템만의 \
새 움직임입니다").
  - "elements", "side": the part's element numbers and side.
  - "key": true for the 1 to 2 parts that carry what the request asks for (the designer checks them first); false \
for the parts left as they are.
  - "options": 1 to {options_max} real choices of how the part moves, exactly one "on" (your pick), each a Korean \
"label" (a few words), an "about" (a sentence of how it looks) and its "move". A part the request leaves alone has \
one option, move "keep". Never an option of not moving: the designer removes the part for that.
- "move": how it moves:
{moves}
  - "keep": as it moves now by its source kind (the code's kind: every item of that kind moves alike).
  - "strength": "weak", "normal" or "strong" (times 0.6, 1, 1.8 of the move's usual size, within its most).
  - "repeat": "loop" repeats every {period} frames (one second); "once" is done once from the motion's start, within \
{once} frames, then stays still. Big moves are once; small ones may loop.
  - "from", "to": the frames it moves over (within {period} for a loop, {once} for once); the rest it keeps still; at \
least the move's frames for each time. "count": how many times in from..to (1 to 3).
  - "pivot": where it turns or grows from: {pivots}. "parent" is where it is attached (the hand that holds it).
  - "reverse": the other way round (a pair's other side mirrors: the right wing reversed when the left is not; down \
for float and bounce; smaller for breathe).
- "asks": what the request asks that cannot be made as asked (at most {asks_max}): a part that is not drawn apart, a \
shape not drawn at all (sparkles, rain, a tail). Each: "asked" (the request's words), "why" (a Korean sentence), \
"ways" (up to {ways_max} ways it can be made instead, each an "id", a "label", an "about" and "adds": true when the \
way adds a part the plan does not have yet). The studio adds 「빼고 만들기」 (leave it out) as the last way itself.

Keep to the house style: slow and calm, a move and then a rest, never on and on; turns are slight; a hard thing \
(a sword, a stick, an ice cream) is never bent, only turned or moved as one; spinning is for things that really \
spin.

With "The plan the designer has now" in the request: keep every item id. Answer each comment on its item (rewrite \
that item as the comment asks); items with no comment come back as they are. A way the designer picked that adds a \
part: add that part and leave the ask out. With "The request the plan was asked with" too, the request changed: \
write the plan anew for the new request.
"""


def system_text():
    moves = "\n".join(f'  - "{k}" ({v["label"]}): {item_brief.MOVE_ABOUT[k]}; at most {v["max"]}{v["unit"]}, at least '
                      f'{v["span"]} frames a time' for k, v in accessories.MOVES.items())
    return SYSTEM_TEXT.format(items_max=ITEMS_MAX, details_max=DETAILS_MAX, options_max=OPTIONS_MAX, moves=moves,
                              period=accessories.PERIOD, once=accessories.ONCE_FRAMES,
                              pivots=", ".join(accessories.MOVE_PIVOTS), asks_max=ASKS_MAX, ways_max=WAYS_MAX - 1)


def _for_ai(plan):
    """A cleaned plan as the AI is shown it: without the server's sentences and the base marks."""
    out = copy.deepcopy(plan)
    for item in out["items"]:
        item.pop("base", None)
        for o in item["options"]:
            o.pop("said", None)
    return out


def build_messages(request, item, layers, rules, picture, card=None, card_request=None):
    """(system text, content blocks) of an item plan's request: the picture, the elements' numbers and boxes, the item's
    parts now (as plan_of_rules says them), the plan the designer has open to refine (card: its comments, removals and
    picks) with the request it was asked with when that is not this one, the request."""
    import base64
    elements = item_brief.elements_of(layers)
    now = [{"kind": i["source"]["kind"], "title": i["title"], "elements": i["elements"], "side": i["side"],
            "moves": i["summary"]} for i in plan_of_rules(rules, layers)["items"]]
    fixed = [k for k in rules if k in accessories.GENERATED or k in accessories.TRACK_KINDS]
    text = [f"Item: {item}.",
            "Elements (number: box x0, y0, x1, y1 in px of the avatar's canvas; across: spans the middle): " +
            "; ".join(f'{e["n"]}: {", ".join(f"{v:g}" for v in e["box"])}{" across" if e["across"] else ""}'
                      for e in elements),
            "Its moving parts now: " + (json.dumps(now, ensure_ascii=False) if now else "none")]
    if fixed:
        text.append(f"Drawn by the code around it and kept as they are (not parts of the plan): {', '.join(fixed)}.")
    if card is not None:
        text.append("The plan the designer has now: " + json.dumps(_for_ai(card), ensure_ascii=False))
        if card_request is not None and card_request.strip() != request.strip():
            text.append(f"The request the plan was asked with: {card_request}")
    text.append(f"Request: {request}")
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                            "data": base64.b64encode(picture).decode()}},
               {"type": "text", "text": "\n\n".join(text)}]
    return system_text(), content


def fake_plan(rules, layers):
    """The fake connection's answer: the settings there are as a plan, else the first element tilted (as the AI
    answers: no designer's fields, no amount)."""
    plan = plan_of_rules(rules, layers)
    if not plan["items"] and item_brief.elements_of(layers):
        plan["items"] = [{"id": "p1", "title": "부분 1", "summary": "1초마다 아래를 기준으로 까딱입니다 (0~0.67초)",
                          "details": [], "source": {"kind": "", "text": "이 아이템만의 새 움직임입니다"},
                          "elements": [1], "side": "", "key": True,
                          "options": [{"id": "tilt", "label": "까딱", "about": "아래를 기준으로 까딱입니다", "on": True,
                                       "move": {"move": "tilt", "strength": "normal", "repeat": "loop", "from": 0,
                                                "to": 20, "count": 1, "pivot": "bottom", "reverse": False}}]}]
    for item in plan["items"]:
        for o in item["options"]:
            o["move"].pop("amount", None)
    return {**plan, "read": "연결 방식 fake: 지금 설정을 연출안으로 옮김"}
