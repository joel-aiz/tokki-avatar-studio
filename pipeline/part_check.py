"""A replaced or edited parts v2 piece checked by Claude (the 리깅 테스트's 조각 card, docs/parts-v2.md 「조각 고치기」).

The page sends what it measured of the piece (facts: its boxes and area before and after, its rings and points, its
colors, how far it reaches past its joints, what lies outside the drawing) and two pictures: the piece before and
after, and the outfit worn in a few poses (rest, arms raised, elbows bent, legs apart). Claude answers a report card:
a verdict, a summary, and issues each with at most one fix the page can apply on a click: move the piece, scale it,
paint it, take it back to as converted, or new path data. The answer is data: clean_report keeps the fields the card
shows, cuts the texts, and checks every fix (a path is SVG path letters and numbers alone, as the overrides' are).
The studio server asks it as a job of the AI's queue (studio_server.run_part_check).
"""
import base64
import binascii
import json

import motion_ai

VERDICTS = ("ok", "check", "bad")       # 문제 없음 · 확인 필요 · 고쳐야 함
SEVERITIES = ("high", "mid", "low")
OPS = ("none", "move", "scale", "fill", "revert", "paths")
ISSUES_MAX = 8
TEXT_MAX = 400
MOVE_MAX = 20.0          # page units a fix may move a piece (the drawing is 200 × 280)
SCALE_RANGE = (0.5, 2.0)
PATH_MAX = 20000         # chars of the path data a fix may give
FACTS_MAX = 6000         # chars of the facts' JSON the page may send
IMAGES = ("piece", "poses")
EFFORT = "low"
MAX_TOKENS = 12000


def _schema():
    text, num = {"type": "string"}, {"type": "number"}

    def obj(props):
        return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}
    fix = obj({"op": {"type": "string", "enum": list(OPS)}, "label": text, "dx": num, "dy": num, "factor": num,
               "color": text, "d": text})
    issue = obj({"severity": {"type": "string", "enum": list(SEVERITIES)}, "title": text, "detail": text, "fix": fix})
    return obj({"verdict": {"type": "string", "enum": list(VERDICTS)}, "summary": text,
                "issues": {"type": "array", "items": issue}})


SCHEMA = _schema()

SYSTEM = """You check one piece of a 2D avatar's outfit for a designer. The outfit is cut into rigid pieces, one per \
bone (upper arm, forearm, torso, pelvis, thigh, calf); each piece turns about its joint, and is drawn on past its joint \
as a round cap half the limb wide, so a bent elbow or a turned shoulder shows no gap. The designer has just edited the \
piece's points or put an SVG of their own in its place. Coordinates are in the page's units: a 200 × 280 drawing, y down.

You get what the page measured (before: as converted automatically; now: as the designer has it) and two pictures: the \
piece before (left) and now (right) with the outfit's other pieces faint, and the outfit worn in a few poses.

When the facts have a "problem", nobody has edited the piece: the designer asks you to mend it. The outfit's check found problem.says at problem.at, in the first pose of the poses picture (circled there; at is in that pose's drawing, not in the piece's own place). Say whether this piece causes it and give the smallest fix of this piece that takes it away and harms no other pose; if this piece cannot mend it, say which bone's piece would, with fix "none". problem.d is the piece's path data now, when it is short.

Look for what breaks the outfit when it moves, not for taste: a gap or a step at a joint in a pose, a cap that is gone \
or too small, the piece moved off its place or scaled so its edges no longer meet the pieces beside it, a color that is \
not the outfit's (the catalog recolors faces of the outfit's color), parts outside the drawing, stray specks or slivers, \
holes, lines drawn as thin faces that break when bent. Say only what you can see or what the numbers show.

Answer in Korean, plainly, for a designer: the verdict (ok: nothing to fix; check: look again; bad: breaks in a pose), a \
one or two sentence summary, and the issues, the worst first, at most 8. Give an issue a fix only when one of these \
does it: move (dx, dy in page units, at most 20), scale (factor 0.5 to 2 about the piece's middle), fill (color \
#RRGGBB), revert (back to as converted), paths (new path data for the whole piece: absolute M L C Z only, at most 20000 \
characters; only when a small redraw fixes it). Else op "none". Fill every field: unused numbers 0, unused texts "". \
"label" says what the fix does in a few Korean words."""


def clean_facts(facts):
    """The page's facts, checked: a JSON object of at most FACTS_MAX chars (ValueError otherwise)."""
    if not isinstance(facts, dict):
        raise ValueError("facts: 조각을 잰 값(객체)")
    text = json.dumps(facts, ensure_ascii=False)
    if len(text) > FACTS_MAX:
        raise ValueError("facts가 너무 깁니다")
    return facts


def clean_images(images):
    """{"piece", "poses"}: PNG pictures as base64 ({"mediaType": "image/png", "data"}), checked as the motion maker's
    reference images are (motion_ai.image_block); ValueError (Korean) otherwise."""
    if not isinstance(images, dict) or set(images) != set(IMAGES):
        raise ValueError("images: piece와 poses 그림")
    out = {}
    for k in IMAGES:
        try:
            motion_ai.image_block(images[k])
            base64.b64decode(images[k]["data"], validate=True)
        except (motion_ai.MotionAIError, binascii.Error, KeyError, TypeError) as e:
            raise ValueError(f"images.{k}: {e}") from None
        out[k] = images[k]
    return out


def build_messages(facts, images):
    """(system text, content blocks): the two pictures, then the facts."""
    content = [motion_ai.image_block(images["piece"]), {"type": "text", "text": "Above: the piece before (left) and now (right)."},
               motion_ai.image_block(images["poses"]), {"type": "text", "text": "Above: the outfit worn in poses, with the piece as now."},
               {"type": "text", "text": "Measured: " + json.dumps(facts, ensure_ascii=False)}]
    return SYSTEM, content


def _cut(s, limit=TEXT_MAX):
    s = " ".join(str(s or "").split())
    return s if len(s) <= limit else s[:limit - 1] + "…"


def clean_fix(fix):
    """A fix the page can apply, or None (an op it cannot do, or values out of range: left out, not refused)."""
    import re
    if not isinstance(fix, dict) or fix.get("op") not in OPS or fix["op"] == "none":
        return None
    op, label = fix["op"], _cut(fix.get("label"), 60) or "제안 반영"
    num = lambda k: float(fix.get(k) or 0) if isinstance(fix.get(k), (int, float)) and not isinstance(fix.get(k), bool) else 0.0
    if op == "move":
        dx, dy = (max(-MOVE_MAX, min(MOVE_MAX, num(k))) for k in ("dx", "dy"))
        return {"op": op, "label": label, "dx": round(dx, 3), "dy": round(dy, 3)} if dx or dy else None
    if op == "scale":
        f = num("factor")
        return {"op": op, "label": label, "factor": round(f, 4)} if SCALE_RANGE[0] <= f <= SCALE_RANGE[1] and f != 1 else None
    if op == "fill":
        c = fix.get("color")
        return {"op": op, "label": label, "color": c.upper()} if isinstance(c, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", c) else None
    if op == "revert":
        return {"op": op, "label": label}
    d = fix.get("d")
    if isinstance(d, str) and 0 < len(d) <= PATH_MAX and re.fullmatch(r"[MLCZmlcz0-9eE.,+\- ]+", d) and d.lstrip()[:1] in "Mm":
        return {"op": op, "label": label, "d": d}
    return None


def clean_report(answer):
    """The report card the page shows: {"verdict", "summary", "issues": [{"severity", "title", "detail", "fix" | None}]}
    and the number of fixes left out. ValueError when the answer is no report."""
    if not isinstance(answer, dict) or answer.get("verdict") not in VERDICTS:
        raise ValueError("no report")
    issues, dropped = [], 0
    for it in (answer.get("issues") if isinstance(answer.get("issues"), list) else [])[:ISSUES_MAX]:
        if not isinstance(it, dict) or not _cut(it.get("title")):
            continue
        fix = clean_fix(it.get("fix"))
        dropped += isinstance(it.get("fix"), dict) and it["fix"].get("op") not in (None, "none") and fix is None
        issues.append({"severity": it.get("severity") if it.get("severity") in SEVERITIES else "mid",
                       "title": _cut(it.get("title"), 80), "detail": _cut(it.get("detail")), "fix": fix})
    order = {s: i for i, s in enumerate(SEVERITIES)}
    issues.sort(key=lambda i: order[i["severity"]])
    return {"verdict": answer["verdict"], "summary": _cut(answer.get("summary")) or "검사를 마쳤습니다", "issues": issues}, dropped


def fake_report(facts):
    """The fake connection's answer (tests, no AI): from the facts alone, one issue with each kind of fix the page
    applies when there is something to say."""
    now, before = facts.get("now") or {}, facts.get("before") or {}
    issues = []
    if facts.get("problem"):
        issues.append({"severity": "mid", "title": "조각을 조금 키우면 덮입니다", "detail": "점검이 찾은 곳입니다.",
                       "fix": {"op": "scale", "label": "2% 키우기", "dx": 0, "dy": 0, "factor": 1.02, "color": "", "d": ""}})
    if now.get("outside"):
        issues.append({"severity": "high", "title": "그림 밖으로 나간 곳이 있습니다", "detail": "200×280 밖의 점이 있습니다.",
                       "fix": {"op": "move", "label": "안으로 옮기기", "dx": 0, "dy": -2, "factor": 0, "color": "", "d": ""}})
    a, b = now.get("area") or 0, before.get("area") or 0
    if b and abs(a - b) / b > 0.2:
        issues.append({"severity": "mid", "title": "넓이가 변환한 조각과 많이 다릅니다",
                       "detail": f"넓이 {a:.0f} (변환 {b:.0f}). 옆 조각과 맞닿는지 포즈에서 봐 주세요.",
                       "fix": {"op": "revert", "label": "변환한 그대로", "dx": 0, "dy": 0, "factor": 0, "color": "", "d": ""}})
    if now.get("fills") and before.get("fills") and now["fills"] != before["fills"]:
        issues.append({"severity": "low", "title": "색이 옷 색과 다릅니다", "detail": "카탈로그가 색을 바꾸지 못할 수 있습니다.",
                       "fix": {"op": "fill", "label": "옷 색으로", "dx": 0, "dy": 0, "factor": 0, "color": before["fills"][0], "d": ""}})
    return {"verdict": "bad" if any(i["severity"] == "high" for i in issues) else "check" if issues else "ok",
            "summary": "가짜 연결의 검사입니다(숫자만 봄)." if issues else "숫자로는 문제가 없습니다(가짜 연결).", "issues": issues}


def ask(facts, images):
    """{"report" (as answered: clean_report it), "usage", "mode"}; motion_ai.MotionAIError (Korean) when it cannot ask."""
    import local_settings
    mode, model = local_settings.mode(), local_settings.model()
    if mode == "fake":
        return {"report": fake_report(facts), "usage": motion_ai._usage(0, 0, cost=0.0), "mode": mode}
    system, content = build_messages(facts, images)
    if mode == "api":
        report, usage = motion_ai._ask_api(system, content, model, EFFORT, SCHEMA, MAX_TOKENS)
    else:
        report, usage = motion_ai._ask_claude_code(system, content, model, EFFORT, SCHEMA)
    return {"report": report, "usage": usage, "mode": mode}
