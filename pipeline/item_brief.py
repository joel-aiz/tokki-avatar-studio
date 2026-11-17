"""The item's brief: its moving parts as the server turns them into the item's settings, in element numbers.

A part has a name, the elements it is made of (by the numbers drawn on a picture of the item: item_picture), a side,
a move (one of accessories.MOVES, or "keep": the code's kind it moves by now, as it is), a strength, repeating or once,
the frames it moves over, how many times, a pivot and a direction. The 악세사리 · 바디템 tabs' plan (item_plan) is said
in sentences and choices; the server makes it a brief (item_plan.brief_of_plan) and the brief the item's settings with
no AI (clean_brief, then rules_of) for the preview and the save. A part that keeps its code kind stays that kind
(shared with the other items of it); any other move is the item's own (u_<item>_<n>), so a change moves this item alone.
"""
import copy
import io

from PIL import Image, ImageDraw, ImageFont

import accessories

PARTS_MAX = 8
NAME_MAX, NOTE_MAX, ASKED_MAX, IMPOSSIBLE_MAX = 20, 300, 80, 6
STRENGTHS = {"weak": 0.6, "normal": 1.0, "strong": 1.8}  # times the move's default amount, within its max
STRENGTH_LABELS = {"weak": "약하게", "normal": "보통", "strong": "크게"}
REPEATS = ("loop", "once")
SIDES = ("", "L", "R")
KEEP = "keep"
PICTURE_SIDE = 900  # px: the longest side of the picture the AI is shown

# ---------------------------------------------------------------- the item's elements
def elements_of(layers):
    """The item's elements numbered from 1 (the drawn ones: no group), from studio_server.item_motion_info's layers:
    [{"n", "id", "layer", "box", "across"}]."""
    out = []
    for layer in layers:
        for e in layer["elements"]:
            if not e.get("group"):
                out.append({"n": len(out) + 1, "id": e["id"], "layer": layer["layer"], "box": e["box"],
                            "across": e["across"]})
    return out


def _numbers_of(ids, layers, elements):
    """The element numbers a rule's ids pick: an element's own, or every element of a group picked ("members")."""
    picked = set(ids or [])
    for layer in layers:
        for e in layer["elements"]:
            if e["id"] in picked and e.get("group"):
                picked |= set(e.get("members") or [])
    return sorted(e["n"] for e in elements if e["id"] in picked)


def item_picture(catalog, slot, item, elements):
    """A PNG (bytes) of the item alone, cropped to it, each element's box outlined and its number written at its
    corner, the screen's middle a dashed line: what the AI picks parts from."""
    from catalog_scene import CANVAS, FRAME, SCALE
    from svg_flatten import flatten, to_svg
    import resvg_py
    canvas = Image.new("RGBA", CANVAS, (255, 255, 255, 255))
    for layer in sorted(catalog.item_layers(slot, item), key=lambda l: l.band):
        paths = flatten(layer.svg.read_text(), SCALE, frame=FRAME)[0]
        png = resvg_py.svg_to_bytes(svg_string=to_svg(paths, *CANVAS))
        canvas.alpha_composite(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))
    if elements:
        x0 = max(0, min(e["box"][0] for e in elements) - 40)
        y0 = max(0, min(e["box"][1] for e in elements) - 40)
        x1 = min(CANVAS[0], max(e["box"][2] for e in elements) + 40)
        y1 = min(CANVAS[1], max(e["box"][3] for e in elements) + 40)
    else:
        x0, y0, x1, y1 = 0, 0, *CANVAS
    k = PICTURE_SIDE / max(x1 - x0, y1 - y0)
    pic = canvas.crop((int(x0), int(y0), int(x1), int(y1))).resize((round((x1 - x0) * k), round((y1 - y0) * k)))
    draw = ImageDraw.Draw(pic)
    try:
        font = ImageFont.load_default(size=22)
    except TypeError:  # (an older Pillow: one size)
        font = ImageFont.load_default()
    mid = (accessories.MID_X - x0) * k
    for y in range(0, pic.height, 16):
        draw.line([(mid, y), (mid, y + 8)], fill=(150, 150, 150, 255), width=2)
    colors = [(230, 25, 75), (60, 140, 60), (0, 100, 220), (245, 130, 48), (145, 30, 180), (0, 150, 160)]
    boxes = []
    for e in elements:
        c = colors[(e["n"] - 1) % len(colors)]
        b = [(e["box"][0] - x0) * k, (e["box"][1] - y0) * k, (e["box"][2] - x0) * k, (e["box"][3] - y0) * k]
        draw.rectangle(b, outline=c, width=2)
        boxes.append((e, b, c))
    placed = []  # (the labels drawn: one that would cover another goes down, then right, out of its way)
    for e, b, c in boxes:
        label = str(e["n"])
        w = draw.textlength(label, font=font) + 8
        x, y = b[0], b[1]
        for _ in range(40):
            if not any(x < px1 and px0 < x + w and y < py1 and py0 < y + 26 for px0, py0, px1, py1 in placed):
                break
            y += 28
            if y + 26 > max(b[3], b[1] + 28 * 4):
                x, y = x + w + 2, b[1]
        placed.append((x, y, x + w, y + 26))
        draw.rectangle([x, y, x + w, y + 26], fill=c)
        draw.text((x + 4, y + 1), label, fill=(255, 255, 255, 255), font=font)
    out = io.BytesIO()
    pic.convert("RGB").save(out, "PNG")
    return out.getvalue()


# ---------------------------------------------------------------- the brief of the settings there are
def _strength_of(move):
    spec = accessories.MOVES[move["type"]]
    k = move["amount"] / spec["default"] if spec["default"] else 1
    return min(STRENGTHS, key=lambda s: abs(STRENGTHS[s] - k))


def brief_of_rules(rules, layers):
    """The brief of an item's settings as they are (no AI): a part each drawn kind (the code's: "keep"), the item's
    own with their moves (and their amounts, kept exact: "amount"). The code's generated kinds and the tail's sway are
    not parts: they stay as they are."""
    elements = elements_of(layers)
    parts = []
    for kind, rule in rules.items():
        if kind in accessories.GENERATED or kind in accessories.TRACK_KINDS:
            continue
        part = {"name": kind_name(kind), "elements": _numbers_of(rule.get("ids"), layers, elements),
                "side": rule.get("side", ""), "keep": kind}
        if accessories.is_custom(kind) and isinstance(rule.get("move"), dict):
            m = accessories.clean_move(rule["move"], [])
            part.update(move=m["type"], strength=_strength_of(m), amount=m["amount"],
                        repeat="once" if m["once"] else "loop", **{"from": m["from"], "to": m["to"]},
                        count=m["count"], pivot=m["pivot"], reverse=m["reverse"])
        else:
            pivot = accessories.pivot_rule(kind)
            part.update(move=KEEP, strength="normal", repeat="loop", **{"from": 0, "to": 20}, count=1,
                        pivot=pivot if pivot in accessories.MOVE_PIVOTS else "center", reverse=False)
        parts.append(part)
    return {"note": "", "parts": parts, "impossible": []}


KIND_NAMES = {"flap_L": "왼쪽 날개", "flap_R": "오른쪽 날개", "ear_L": "왼쪽 귀", "ear_R": "오른쪽 귀",
              "antenna_L": "왼쪽 안테나", "antenna_R": "오른쪽 안테나"}


def kind_name(kind):
    """A part's first name from its kind: the item's own 움직임 <n>, a few of the code's by their place, else the kind."""
    m = accessories.CUSTOM.fullmatch(kind)
    if m:
        return f"움직임 {m.group(2)}"
    return KIND_NAMES.get(kind, kind)


# ---------------------------------------------------------------- the brief checked, and made settings
def _text(v, most, where):
    if not isinstance(v, str):
        raise ValueError(f"{where}: 글이어야 합니다")
    return " ".join(v.split())[:most]


def clean_brief(brief, elements, rules):
    """(the brief within its rules, what was fitted: a line each, Korean). Fitted and said: a name or a note cut to its
    length, element numbers there are not (left out), a part with no element left (left out), a keep of a kind the
    item has not (the move made the kind's nearest own: a tilt), the frames, count and strength of the move
    (accessories.clean_move, on the amount the strength gives), parts past PARTS_MAX. Refused (ValueError, Korean):
    not an object, a field missing or of the wrong type, a move, side, strength, repeat or pivot not known."""
    if not isinstance(brief, dict) or not isinstance(brief.get("parts"), list):
        raise ValueError("지시서는 {parts: [...]} 객체여야 합니다")
    fixes, numbers = [], {e["n"]: e for e in elements}
    drawn = {k for k in rules if k not in accessories.GENERATED and k not in accessories.TRACK_KINDS}
    out = {"note": _text(brief.get("note", ""), NOTE_MAX, "note"), "parts": [], "impossible": []}
    for i, part in enumerate(brief["parts"]):
        if not isinstance(part, dict):
            raise ValueError("부분은 객체여야 합니다")
        name = _text(part.get("name", ""), NAME_MAX, "name") or f"부분 {i + 1}"
        where = f"{name}: "
        if len(out["parts"]) >= PARTS_MAX:
            fixes.append(f"{where}뺌 (부분은 {PARTS_MAX}개까지)")
            continue
        for key, allowed in (("side", SIDES), ("move", (KEEP, *accessories.MOVES)), ("strength", tuple(STRENGTHS)),
                             ("repeat", REPEATS), ("pivot", accessories.MOVE_PIVOTS)):
            if part.get(key) not in allowed:
                raise ValueError(f"{where}{key}는 {', '.join(a or '없음' for a in allowed)} 중 하나여야 합니다")
        got = part.get("elements")
        if not isinstance(got, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in got):
            raise ValueError(f"{where}elements는 요소 번호 목록이어야 합니다")
        known = sorted({n for n in got if n in numbers})
        if len(known) < len(set(got)):
            fixes.append(f"{where}없는 요소 번호 뺌 ({', '.join(str(n) for n in sorted(set(got) - set(known)))})")
        if not known:
            fixes.append(f"{where}움직일 요소가 없어 뺌")
            continue
        if not isinstance(part.get("reverse"), bool):
            raise ValueError(f"{where}reverse는 true 또는 false여야 합니다")
        keep = part.get("keep", "")
        if not isinstance(keep, str):
            raise ValueError(f"{where}keep은 글이어야 합니다")
        if keep and keep not in drawn:
            fixes.append(f"{where}지금 움직임({keep})이 이 아이템에 없어 새 움직임으로 봄")
            keep = ""
        move = part["move"]
        own = rules.get(keep, {}).get("move") if keep and accessories.is_custom(keep) else None
        if move == KEEP and isinstance(own, dict):  # (an own move kept: its saved numbers, as a move of the brief)
            m = accessories.clean_move(own, [])
            part = {**part, "move": m["type"], "strength": _strength_of(m), "amount": m["amount"],
                    "repeat": "once" if m["once"] else "loop", "from": m["from"], "to": m["to"], "count": m["count"],
                    "pivot": m["pivot"], "reverse": m["reverse"]}
            move = m["type"]
        if move == KEEP and not keep:
            fixes.append(f"{where}그대로 둘 움직임이 없어 「까딱」으로 바꿈")
            move = "tilt"
        clean = {"name": name, "elements": known, "side": part["side"], "move": move, "keep": keep,
                 "strength": part["strength"], "repeat": part["repeat"], "pivot": part["pivot"],
                 "reverse": part["reverse"]}
        if move == KEEP:
            clean.update({"from": 0, "to": 20}, count=1)
        else:
            m = accessories.clean_move(_move_of(part, move), fixes, where)
            clean.update({"from": m["from"], "to": m["to"]}, count=m["count"])
            if part.get("amount") is not None:  # (a saved move's exact amount; a strength chip pressed drops it)
                clean["amount"] = m["amount"]
        out["parts"].append(clean)
    for x in brief.get("impossible") or []:
        if len(out["impossible"]) >= IMPOSSIBLE_MAX or not isinstance(x, dict):
            continue
        out["impossible"].append({"asked": _text(x.get("asked", ""), ASKED_MAX, "asked"),
                                  "why": _text(x.get("why", ""), ASKED_MAX, "why")})
    return out, fixes


def amount_of(move, strength):
    spec = accessories.MOVES[move]
    return round(min(spec["max"], spec["default"] * STRENGTHS[strength]), 1)


def _move_of(part, move):
    """The accessories move of a brief's part (not cleaned): its amount from its strength."""
    count = part.get("count", 1)
    fields = {k: part.get(k) for k in ("from", "to")}
    for k, v in (*fields.items(), ("count", count)):
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError(f"{part.get('name', '')}: {k}는 정수여야 합니다")
    amount = part.get("amount")
    if amount is None or isinstance(amount, bool) or not isinstance(amount, (int, float)):
        amount = amount_of(move, part["strength"])
    return {"type": move, "amount": amount, **fields, "count": count,
            "once": part["repeat"] == "once", "pivot": part["pivot"], "reverse": part["reverse"]}


def rules_of(item, brief, layers, rules, written=None):
    """(the item's settings of a cleaned brief, what was fitted: a line each, Korean). The code's generated kinds and
    the tail's sway of `rules` (the settings there are) are kept as they are. A part that keeps its kind is that kind
    with the part's elements (its own ids when they pick the same elements), its other keys (hand, layer, piece, cut)
    kept; any other part is the item's own kind u_<item>_<n> in the brief's order, the hand and the layer of the kind
    it was kept. A kind kept twice, or a part moving what an earlier one moves (studio_server's clash: split gives it
    to the first) is left out, said. `written` (a list), when given, gets the kind each part was written as, in the
    brief's order (None for one left out)."""
    elements = elements_of(layers)
    by_number = {e["n"]: e for e in elements}
    out = {k: copy.deepcopy(r) for k, r in rules.items() if k in accessories.GENERATED or k in accessories.TRACK_KINDS}
    fixes, own = [], 0
    for part in brief["parts"]:
        ids = list(dict.fromkeys(by_number[n]["id"] for n in part["elements"]))
        on = {by_number[n]["layer"] for n in part["elements"]}  # (the layers the part's elements are on)
        was = rules.get(part["keep"], {}) if part["keep"] else {}
        rule = {"ids": ids}
        if part["side"]:
            rule["side"] = part["side"]
        for key in ("hand", "piece", "cut"):
            if key in was:
                rule[key] = was[key]
        if len(on) == 1 and len({e["layer"] for e in elements}) > 1:  # (an item of layers: the part's own)
            rule["layer"] = next(iter(on))
        if part["move"] == KEEP:
            kind = part["keep"]
            if kind in out:
                fixes.append(f"{part['name']}: 같은 움직임({kind})을 두 부분이 써서 뺌")
                if written is not None:
                    written.append(None)
                continue
            if _numbers_of(was.get("ids"), layers, elements) == part["elements"] and \
                    (was.get("side") or "") == part["side"]:
                rule = copy.deepcopy(was)  # (the same pick: its own ids, a group's or the whole item's, as they were)
        else:
            own += 1
            kind = f"u_{item}_{own}"
            rule["move"] = accessories.clean_move(_move_of(part, part["move"]), [])
        why = clash({**out, kind: rule})
        if why:
            fixes.append(f"{part['name']}: 앞의 부분과 같은 곳을 움직여 뺌")
            if written is not None:
                written.append(None)
            continue
        out[kind] = rule
        if written is not None:
            written.append(kind)
    return out, fixes


SIDE_TEXT = {"L": "화면 왼쪽", "R": "화면 오른쪽", None: "양쪽"}


def clash(rules):
    """The reason (Korean) two kinds of the settings move the same part, or None: an element both pick, on sides that
    meet (none is both sides), of the same piece and layer (none is any). accessories.split gives such a part to the
    first kind alone, so the other's move would not show."""
    drawn = [(k, r) for k, r in rules.items() if r.get("ids") and k not in accessories.GENERATED
             and k not in accessories.TRACK_KINDS]
    for i, (a, ra) in enumerate(drawn):
        for b, rb in drawn[i + 1:]:
            meets = lambda key: ra.get(key) is None or rb.get(key) is None or ra.get(key) == rb.get(key)  # noqa: E731
            shared = [x for x in ra["ids"] if x in rb["ids"]]
            if shared and meets("side") and meets("piece") and meets("layer"):
                return (f"{kind_name(a)}와 {kind_name(b)}가 같은 부분({shared[0]}, "
                        f"{SIDE_TEXT[ra.get('side') or rb.get('side')]})을 움직입니다. 한쪽에서 빼 주세요")
    return None


# ---------------------------------------------------------------- what the AI is told of the moves (item_plan)
MOVE_ABOUT = {"swing": "turns one way, then the other, then back (a pendulum, a wand waved)",
              "tilt": "turns one way and back (a wing lifted, an ear flicked)",
              "float": "rises and comes back down (a cloud, a balloon)",
              "breathe": "grows and comes back (a heart, a jelly)",
              "blink": "fades and comes back (a light, a glow)",
              "bounce": "hops up, comes down, a small hop again"}
