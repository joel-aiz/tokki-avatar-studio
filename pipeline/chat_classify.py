"""A chat message -> how the avatars act it: the acting model's labels as script fields (acting.py).

The acting model (a LoRA on Qwen3.5-2B trained here: training/, docs/acting-model-training.md; served by llama-server
at ACTING_URL) reads the message's sentences numbered as the actor splits them (acting.sentences_of) and answers in
the actor's own words, sentence by sentence. Format v2 (JSON):
  {"beats": [{"n", "feel": an acting expression, "lv": 1-3, "cue": a gesture or direction (acting.CUE_TAGS)}],
   "hidden": {"feel", "n"}, "reaction": the emoji, "rlv": 0-3, "category", "severity"}
v3 says the same in lines, v4 (the default, ACTING_FORMAT) a face and an act a sentence, v6 the v4 line with the
model's own gesture (kept_cue: the ones the actor takes). No mapping table between:
the feelings are the actor's, the cues its tags; its lines gesture as they cue alone. The model says what and how
strongly; the actor keeps the timing, the eyes, the mouth and the rhythm.
Without a server (ACTING_URL unset or down) the actor's own rules classify the words (acting.classify).
"""
import json
import math
import os
import re
import urllib.request

import acting

EMOTIONS = ["love", "like", "joy", "surprise", "skull", "anger", "sadness", "none"]  # the chat reactions (emoji)
CATEGORIES = ["profanity", "hate", "sexual", "none"]
TIMEOUT = 5.0  # s

# reaction (the chat emoji) -> (the listener's expression, x the intensity). A few first, to look at in the studio;
# the others: the listener mirrors the speaker a little (acting)
REACTIONS = {"skull": ("laugh", 1.0), "sadness": ("worry", 1.0), "like": ("joy", 0.6)}
LEVELS = {0: 0.7, 1: 0.4, 2: 0.7, 3: 1.0}  # a reaction's rlv 0-3 -> the actor's 0..1
PLAIN_LEVEL = 0.4  # a message with no feeling

# format v2: the acting's own vocabulary
PROMPT_V2 = "채팅 메시지의 문장마다 아바타의 감정과 몸짓을, 메시지의 리액션과 유해 표현을 분류한다."
FEELS = list(acting.LABELS)             # the actor's expressions (expressions.EXPRESSIONS)
CUES = ["none", *acting.CUE_TAGS]      # its gestures and directions
MAX_BEATS = 8
RESPONSE_FORMAT_V2 = {"type": "json_schema", "json_schema": {"name": "acting", "strict": True, "schema": {
    "type": "object",
    "properties": {
        "beats": {"type": "array", "minItems": 1, "maxItems": MAX_BEATS, "items": {
            "type": "object",
            "properties": {"n": {"type": "integer", "minimum": 1, "maximum": MAX_BEATS},
                           "feel": {"type": "string", "enum": FEELS},
                           "lv": {"type": "integer", "minimum": 1, "maximum": 3},
                           "cue": {"type": "string", "enum": CUES}},
            "required": ["n", "feel", "lv", "cue"], "additionalProperties": False}},
        "hidden": {"type": "object",
                   "properties": {"feel": {"type": "string", "enum": ["none", *FEELS]},
                                  "n": {"type": "integer", "minimum": 0, "maximum": MAX_BEATS}},
                   "required": ["feel", "n"], "additionalProperties": False},
        "reaction": {"type": "string", "enum": EMOTIONS},
        "rlv": {"type": "integer", "minimum": 0, "maximum": 3},
        "category": {"type": "string", "enum": CATEGORIES},
        "severity": {"type": "integer", "minimum": 0, "maximum": 3}},
    "required": ["beats", "hidden", "reaction", "rlv", "category", "severity"], "additionalProperties": False}}}
V2_LEVELS = {1: 0.4, 2: 0.7, 3: 1.0}
CUE_MIN_P = 0.5  # a cue the model is less sure of than this: no gesture (a wrong one reads worse than none)

_cache = {}


def fmt_of(fmt=None):
    return fmt or os.environ.get("ACTING_FORMAT") or "v4"


def numbered(sentences, first=1):
    return "\n".join(f"{n}: {s}" for n, s in enumerate(sentences, first))


CONTEXT_MAX = 3  # messages before this one the v2 model sees (docs/acting-model-training.md)
ME, OTHER = "나", "상대"  # who said a message before: the one sending this one, the other


def v2_content(sentences, context=()):
    """The v2 model's input: the messages before (context: [(said by the sender of this one?, text)], the last
    CONTEXT_MAX) and this one's sentences numbered. The same text in training (training/build_data.py)."""
    context = list(context)[-CONTEXT_MAX:]
    if not context:
        return numbered(sentences)
    before = "\n".join(f"{ME if mine else OTHER}: {' '.join(text.split())}" for mine, text in context)
    return f"앞 대화:\n{before}\n이번 메시지:\n{numbered(sentences)}"


def value_probs(tokens, key):
    """The probability of each "<key>": "<value>" the model wrote, in order: the product of its value's tokens'
    (tokens: an OpenAI-style logprobs content, [{"token", "logprob"}])."""
    text, spans = "", []
    for tok in tokens or []:
        spans.append((len(text), len(text) + len(tok["token"]), tok["logprob"]))
        text += tok["token"]
    out = []
    for m in re.finditer(rf'"{key}"\s*:\s*"([^"]*)"', text):
        a, b = m.span(1)
        out.append(math.exp(sum(lp for s, e, lp in spans if s < b and e > a)))
    return out


def ask(url, prompt, content, schema, max_tokens):
    """(parsed JSON, the cues' probabilities) of a llama-server's answer; ValueError / OSError if none."""
    body = json.dumps({"temperature": 0, "max_tokens": max_tokens, "response_format": schema, "logprobs": True,
                       "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": content}]})
    req = urllib.request.Request(f"{url.rstrip('/')}/v1/chat/completions", data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        choice = json.loads(r.read())["choices"][0]
    got = json.loads(choice["message"]["content"] or "")
    return got, value_probs((choice.get("logprobs") or {}).get("content"), "cue")


def valid_v2(got, count):
    beats = [b for b in got.get("beats", []) if isinstance(b, dict) and b.get("feel") in FEELS
             and b.get("cue") in CUES and 1 <= b.get("n", 0) <= count and b.get("lv") in V2_LEVELS]
    return {**got, "beats": beats} if beats else None


# format v3: the v2 labels in lines, the fewest tokens to say them. A phone writes ~22 tokens a second: the v2 JSON's
# 88 a message (its keys and brackets written token by token too) took 3.9 s on an iPhone 14 Pro, the lines' ~10 take
# under half a second. A line a sentence, "<feel> <lv>" or "<feel> <lv> <cue>"; then only those that say something,
# in this order: "h <feel> <n>" (hidden), "r <reaction> <rlv>", "c <category> <severity>". A grammar made for the
# message holds the model to its sentence count (v3_grammar)
PROMPT_V3 = "채팅 메시지의 문장마다 아바타의 감정과 몸짓을 한 줄씩, 메시지의 리액션과 유해 표현을 분류한다."
V2_FORMATS = ("v2", "v3", "v4", "v6")  # the formats answering in the actor's words, sentence by sentence


def v3_text(answer):
    """The v3 lines of a v2 answer (training/build_data.py)."""
    lines = [f"{b['feel']} {b['lv']}" + (f" {b['cue']}" if b["cue"] != "none" else "") for b in answer["beats"]]
    hidden = answer.get("hidden") or {}
    if hidden.get("feel", "none") != "none":
        lines.append(f"h {hidden['feel']} {hidden['n']}")
    if answer.get("reaction", "none") != "none":
        lines.append(f"r {answer['reaction']} {answer.get('rlv', 0)}")
    if answer.get("category", "none") != "none":
        lines.append(f"c {answer['category']} {answer.get('severity', 0)}")
    return "\n".join(lines)


def v3_parse(text, count, first=1):
    """The v2 answer of v3 lines for `count` sentences numbered from `first`, or None."""
    out = {"beats": [], "hidden": {"feel": "none", "n": 0}, "reaction": "none", "rlv": 0, "category": "none",
           "severity": 0}
    for line in text.strip().splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "h" and parts[2].isdigit():
            out["hidden"] = {"feel": parts[1], "n": int(parts[2])}
        elif len(parts) == 3 and parts[0] == "r" and parts[1] in EMOTIONS and parts[2].isdigit():
            out["reaction"], out["rlv"] = parts[1], int(parts[2])
        elif len(parts) == 3 and parts[0] == "c" and parts[1] in CATEGORIES and parts[2].isdigit():
            out["category"], out["severity"] = parts[1], int(parts[2])
        elif len(parts) in (2, 3) and parts[0] in FEELS and parts[1].isdigit() and len(out["beats"]) < count:
            out["beats"].append({"n": first + len(out["beats"]), "feel": parts[0], "lv": int(parts[1]),
                                 "cue": parts[2] if len(parts) == 3 else "none"})
    return valid_v2(out, first + count - 1)


def v3_grammar(count):
    """The GBNF grammar of a v3 answer for `count` sentences: exactly that many lines, the labels from the lists."""
    alt = lambda words: " | ".join(f'"{w}"' for w in words)  # noqa: E731
    return "\n".join([
        "root ::= " + ' "\\n" '.join(["beat"] * count) + " tail",
        'beat ::= feel " " [1-3] cue?',
        f'cue ::= " " ({alt(CUES[1:])})',
        f"feel ::= {alt(FEELS)}",
        f'tail ::= ("\\n" "h " feel " " [1-{min(count, MAX_BEATS)}])? ("\\n" "r " ({alt(EMOTIONS[:-1])}) " " [1-3])? '
        f'("\\n" "c " ({alt(CATEGORIES[:-1])}) " " [1-3])?'])


def v3_cue_probs(tokens):
    """The probability of each beat line's cue (" <cue>", the choice to make one and which), None where it has none."""
    text, spans = "", []
    for tok in tokens or []:
        spans.append((len(text), len(text) + len(tok["token"]), tok["logprob"]))
        text += tok["token"]
    out, at = [], 0
    for line in text.split("\n"):
        parts = line.split(" ")
        if len(parts) == 3 and parts[0] in FEELS:
            a = at + len(parts[0]) + 1 + len(parts[1])
            b = at + len(line)
            out.append(math.exp(sum(lp for s, e, lp in spans if s < b and e > a)))
        elif len(parts) == 2 and parts[0] in FEELS:
            out.append(None)
        at += len(line) + 1
    return out


def ask_v3(url, prompt, content, count, first=1):
    """The v2 answer of a llama-server asked for v3 lines (the cues' probabilities as "p"), or None; OSError if down."""
    body = json.dumps({"temperature": 0, "max_tokens": 16 + 8 * count, "grammar": v3_grammar(count), "logprobs": True,
                       "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": content}]})
    req = urllib.request.Request(f"{url.rstrip('/')}/v1/chat/completions", data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        choice = json.loads(r.read())["choices"][0]
    got = v3_parse(choice["message"]["content"] or "", count, first)
    if got:
        probs = v3_cue_probs((choice.get("logprobs") or {}).get("content"))
        if len(probs) == len(got["beats"]):
            got["beats"] = [{**b, **({"p": round(p, 3)} if p is not None else {})} for b, p in zip(got["beats"], probs)]
    return got


# format v4: what the model decides, as the avatar shows it in two layers. A face (the feeling: the expression and its
# rhythm) and an act (what the words do: thank, apologize, tease, ask...: the head, the body, the comic mark), where
# the 28 feels were one list of both ("proud" a glad face bragging, "sorry" a worried one apologizing). Fewer classes
# an axis, a miss on one leaves the other right, and pairs the 28 had no name for can be said (sorry with a laugh).
# A line a sentence, its items apart by commas: "<face>,<lv>" or "<face>,<act>,<lv>"; then only if any "h,<face>,<n>",
# "c,<category>,<severity>".
# No cue and no reaction: what the body, the marks and the effects do is the recipes' (catalog/recipes.json,
# acting.recipe: by the face, the act, the level and the words), the listener takes the speaker's feeling
FACES, ACTS, SPLIT, JOIN, ACT_FEEL = acting.FACES, acting.ACTS, acting.SPLIT, acting.JOIN, acting.ACT_FEEL  # (catalog/recipes.json)


def tail_lines(answer):
    """The lines after the beats, only those that say something: the hidden face "h,<face>,<n>", the filter
    "c,<category>,<severity>"."""
    lines = []
    hidden = answer.get("hidden") or {}
    if hidden.get("feel", "none") != "none":
        lines.append(f"h,{SPLIT.get(hidden['feel'], (hidden['feel'],))[0]},{hidden['n']}")
    if answer.get("category", "none") != "none":
        lines.append(f"c,{answer['category']},{answer.get('severity', 0)}")
    return lines


def v4_text(answer):
    """The v4 lines of a v2 answer (training/build_data.py)."""
    return "\n".join([beat_label(b) for b in answer["beats"]] + tail_lines(answer))


PROMPT_V4 = "채팅 메시지의 문장마다 아바타의 표정과 말의 의도를 한 줄씩, 숨긴 감정과 유해 표현을 분류한다."
# a face the model is less sure of than this is worn mildly (PLAIN_LEVEL: no mark, no gesture, no effect): a wrong
# face is seen most when it is strong ("진짜 화딱지가 나!" read glad, at lv 2 with a bob of joy). From 0.6 the faces worn
# strongly in the evaluation set were right 82.7% of the time, 9 of them far off (79.5%, 15 from 0.5), 11% fewer
# (docs/judgment-design.md §6-1); a face that colors the whole face when it is wrong (angry's flush, fear's shade: 20
# to 40% of the face's pixels, where two faces differ by 2% as a rule) from FACE_MIN_P_FOR (20 of its 21 right)
FACE_MIN_P = 0.6
FACE_MIN_P_FOR = {"angry": 0.7, "fear": 0.7}


def face_min_p(face):
    """The sureness a face (v4) is worn as said from (FACE_MIN_P, FACE_MIN_P_FOR); None: a label with no face."""
    return FACE_MIN_P_FOR.get(face, FACE_MIN_P)


HOLD = "hold"  # a v4 line's last item: the feeling is there and held in (said flatly, low: "됐어, 괜찮아.")


def v4_label(feel, lv, act=None, hold=False):
    """A beat's label in v4 words: "<face>,<lv>" or "<face>,<act>,<lv>", then ",hold" if the feeling is held in.
    feel: one of the emotions (its face and act: SPLIT) or a face; act: the act said apart, over the emotion's."""
    face, own = SPLIT.get(feel, (feel, "none"))
    act = act or own
    return (f"{face},{lv}" if act == "none" else f"{face},{act},{lv}") + (f",{HOLD}" if hold else "")


def beat_label(b):
    """v4_label of a labeled beat: the dialogues' ({"feel", "lv"}) or the face-and-act form ({"face", "act", "lv",
    "hold"}: training/data/dialogues_relabel)."""
    return v4_label(b.get("face") or b["feel"], b["lv"], b.get("act"), bool(b.get("hold")))


def parse_lines(text, count, first=1, cues=False):
    """The v2 answer of v4 lines, or with cues v6 lines (a gesture may follow the level), for `count` sentences
    numbered from `first`, or None. Each beat: "face", "act", the feel that is both ("feel"; a pair with no name of its
    own: the act's, for the scores), its "cue" ("none" in v4)."""
    out = {"beats": [], "hidden": {"feel": "none", "n": 0}, "reaction": "none", "rlv": 0, "category": "none",
           "severity": 0}
    for line in text.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) == 3 and parts[0] == "h" and parts[1] in FACES and parts[2].isdigit():
            out["hidden"] = {"feel": JOIN[parts[1], "none"], "n": int(parts[2])}
        elif len(parts) == 3 and parts[0] == "c" and parts[1] in CATEGORIES and parts[2].isdigit():
            out["category"], out["severity"] = parts[1], int(parts[2])
        elif len(parts) >= 2 and parts[0] in FACES and len(out["beats"]) < count:
            hold = parts[-1] == HOLD
            parts = parts[:-1] if hold else parts
            cue = parts.pop() if cues and len(parts) >= 3 and parts[-1] in CUES[1:] else "none"
            if len(parts) not in (2, 3) or not parts[-1].isdigit() or int(parts[-1]) not in V2_LEVELS or \
                    (len(parts) == 3 and parts[1] not in ACTS[1:]):
                continue
            face, act = parts[0], parts[1] if len(parts) == 3 else "none"
            out["beats"].append({"n": first + len(out["beats"]), "feel": JOIN.get((face, act)) or ACT_FEEL.get(act) or JOIN[face, "none"],
                                 "lv": int(parts[-1]), "cue": cue, "face": face, "act": act, "hold": hold})
    return out if out["beats"] else None


def v4_parse(text, count, first=1):
    """The v2 answer of v4 lines (parse_lines): no cue."""
    return parse_lines(text, count, first)


def answer_grammar(count, cues=False):
    """The GBNF grammar of a v4 answer for `count` sentences, or with cues a v6 one (a gesture may follow the level):
    exactly that many lines, the labels from the lists."""
    alt = lambda words: " | ".join(f'"{w}"' for w in words)  # noqa: E731
    return "\n".join([
        "root ::= " + ' "\\n" '.join(["beat"] * count) + " tail",
        f'beat ::= face act? "," [1-3]{" cue?" if cues else ""} (",{HOLD}")?',
        f'act ::= "," ({alt(ACTS[1:])})',
        *([f'cue ::= "," ({alt(CUES[1:])})'] if cues else []),
        f"face ::= {alt(FACES)}",
        f'tail ::= ("\\n" "h," face "," [1-{min(count, MAX_BEATS)}])? '
        f'("\\n" "c," ({alt(CATEGORIES[:-1])}) "," [1-3])?'])


def v4_grammar(count):
    return answer_grammar(count)


def v4_probs(tokens):
    """The probability of each beat line's label (its face and act, not its level), in order."""
    text, spans = "", []
    for tok in tokens or []:
        spans.append((len(text), len(text) + len(tok["token"]), tok["logprob"]))
        text += tok["token"]
    out, at = [], 0
    for line in text.split("\n"):
        parts = line.split(",")
        if parts[0] in FACES and len(parts) >= 2:
            level = next((i for i, x in enumerate(parts) if x.isdigit()), len(parts) - 1)
            a, b = at, at + len(",".join(parts[:level]))
            out.append(math.exp(sum(lp for s, e, lp in spans if s < b and e > a)))
        at += len(line) + 1
    return out


def ask_v4(url, content, count, first=1):
    """The v2 answer of a llama-server asked for v4 lines (each label's probability as "fp"), or None."""
    body = json.dumps({"temperature": 0, "max_tokens": 12 + 8 * count, "grammar": v4_grammar(count), "logprobs": True,
                       "messages": [{"role": "system", "content": PROMPT_V4}, {"role": "user", "content": content}]})
    req = urllib.request.Request(f"{url.rstrip('/')}/v1/chat/completions", data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        choice = json.loads(r.read())["choices"][0]
    got = v4_parse(choice["message"]["content"] or "", count, first)
    if got:
        probs = v4_probs((choice.get("logprobs") or {}).get("content"))
        if len(probs) >= len(got["beats"]):
            got["beats"] = [{**b, "fp": round(p, 3)} for b, p in zip(got["beats"], probs)]
    return got


# format v6 (tokki-models acting/contract; the model gemma4-e2b-acting-c3-Q6_K-p4): the v4 line with the model's own
# gesture after the level, "<face>[,<act>],<lv>[,<cue>][,hold]" (a line without one is the v4 line), the cue one of
# CUES. Whether the actor takes it is kept_cue's: people rated the model's gestures sentence by sentence, and the ones
# that read wrong are left out by the gesture (CUE_ALLOW: no wink, no hop) or by the face it comes with
# (CUE_SKIP_FACES: a hand on the chest with a loving or firm face, a fist with an angry one). How sure the model is
# did not part the wrong ones from the right: no threshold (CUE_MIN_P_V6)
PROMPT_V6 = "채팅 메시지의 문장마다 아바타의 표정과 말의 의도, 몸짓을 한 줄씩, 숨긴 감정과 유해 표현을 분류한다."
CUE_ALLOW = ["wave", "nod", "tilt", "look_down", "look_away", "chin", "fist", "cower", "arms_up", "cheer", "stagger",
             "chest"]
CUE_SKIP_FACES = {"chest": ["love", "firm"], "fist": ["angry"]}
CUE_MIN_P_V6 = None  # (spec.json "cue_min_p"; CUE_MIN_P is v2's)


def kept_cue(face, cue, cue_p=None):
    """The gesture the actor takes of a v6 beat: "none" if the cue is not in CUE_ALLOW, is one the face does not take
    (CUE_SKIP_FACES), or, with a threshold, the model is less sure of it than that or it is not known how sure."""
    if not cue or cue == "none" or (CUE_ALLOW is not None and cue not in CUE_ALLOW):
        return "none"
    if face in CUE_SKIP_FACES.get(cue, ()):
        return "none"
    if CUE_MIN_P_V6 is not None and (cue_p is None or cue_p < CUE_MIN_P_V6):
        return "none"
    return cue


def v6_label(feel, lv, act=None, hold=False, cue="none"):
    """A beat's label in v6 words: the v4 label, its cue after the level, then ",hold"."""
    return v4_label(feel, lv, act) + (f",{cue}" if cue and cue != "none" else "") + (f",{HOLD}" if hold else "")


def beat_label_v6(b):
    """v6_label of a labeled beat ({"feel", "lv"} or {"face", "act", "lv", "hold", "cue"})."""
    return v6_label(b.get("face") or b["feel"], b["lv"], b.get("act"), bool(b.get("hold")), b.get("cue", "none"))


def v6_text(answer):
    """The v6 lines of an answer."""
    return "\n".join([beat_label_v6(b) for b in answer["beats"]] + tail_lines(answer))


def v6_parse(text, count, first=1):
    """The v2 answer of v6 lines (parse_lines): each beat's "cue" the gesture after its level, else "none"."""
    return parse_lines(text, count, first, cues=True)


def v6_grammar(count):
    return answer_grammar(count, cues=True)


def level_mean(spans, pos, chosen):
    """The level the model leans to: of the alternatives at the token that wrote the level digit (at pos of the
    answer), those sharing the chosen token's head and putting 1, 2 or 3 there, the mean of the digits by their
    probability. The chosen level when there are none."""
    for s, e, t in spans:
        if s <= pos < e:
            i, head, p = pos - s, t["token"][:pos - s], {}
            for alt in t.get("top_logprobs") or []:
                a = alt["token"]
                if len(a) > i and a[:i] == head and a[i] in "123":
                    p[int(a[i])] = p.get(int(a[i]), 0.0) + math.exp(alt["logprob"])
            total = sum(p.values())
            return round(sum(k * v for k, v in p.items()) / total, 3) if total else float(chosen)
    return float(chosen)


def v6_probs(tokens):
    """Each beat line's {"fp": its face and act (as v4_probs), "face_p": its face alone, "cue_p": ",<cue>" after the
    level (None without one), "lv_mean": level_mean}, in order. tokens: the answer's logprobs content
    ([{"token", "logprob", "top_logprobs"}])."""
    text, spans = "", []
    for t in tokens or []:
        spans.append((len(text), len(text) + len(t["token"]), t))
        text += t["token"]
    prob = lambda a, b: math.exp(sum(t["logprob"] for s, e, t in spans if s < b and e > a))  # noqa: E731
    out, at = [], 0
    for line in text.split("\n"):
        parts = line.split(",")
        if parts[0] in FACES and len(parts) >= 2:
            level = next((i for i, x in enumerate(parts) if x.isdigit()), len(parts) - 1)
            label_end = at + len(",".join(parts[:level]))
            cue = parts[level + 1] if level + 1 < len(parts) and parts[level + 1] in CUES[1:] else None
            cue_at = at + len(",".join(parts[:level + 1]))  # (the comma before the cue)
            out.append({"fp": prob(at, label_end), "face_p": prob(at, at + len(parts[0])),
                        "cue_p": prob(cue_at, cue_at + 1 + len(cue)) if cue else None,
                        "lv_mean": level_mean(spans, label_end + 1, int(parts[level]) if parts[level].isdigit() else 1)})
        at += len(line) + 1
    return out


def ask_v6(url, content, count, first=1):
    """The v2 answer of a llama-server asked for v6 lines (tokki-models contract.ask_v6, no adapter: the merged model):
    each beat's "fp", "face_p", "lv_mean" and, with a gesture, "cue_p"; "cue_kept": the gesture the actor takes
    (kept_cue, shown under the bubble); None if it says nothing."""
    body = json.dumps({"temperature": 0, "max_tokens": 12 + 11 * count, "grammar": v6_grammar(count), "logprobs": True,
                       "top_logprobs": 20,
                       "messages": [{"role": "system", "content": PROMPT_V6}, {"role": "user", "content": content}]})
    req = urllib.request.Request(f"{url.rstrip('/')}/v1/chat/completions", data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        choice = json.loads(r.read())["choices"][0]
    got = v6_parse(choice["message"]["content"] or "", count, first)
    if got:
        probs = v6_probs((choice.get("logprobs") or {}).get("content"))
        if len(probs) >= len(got["beats"]):
            got["beats"] = [{**b, "fp": round(p["fp"], 3), "face_p": round(p["face_p"], 3), "lv_mean": p["lv_mean"],
                             **({"cue_p": round(p["cue_p"], 3)} if p["cue_p"] is not None else {})}
                            for b, p in zip(got["beats"], probs)]
        got["beats"] = [{**b, "cue_kept": kept_cue(b["face"], b["cue"], b.get("cue_p"))} for b in got["beats"]]
    return got


def ask_labels(url, content, count, fmt, first=1):
    """The v2 answer of a v2, v3, v4 or v6 model for `count` sentences (cues' probabilities as "p", a v4 or v6 label's
    as "fp", a v6 gesture's as "cue_p"), or None."""
    if fmt == "v6":
        return ask_v6(url, content, count, first)
    if fmt == "v4":
        return ask_v4(url, content, count, first)
    if fmt == "v3":
        return ask_v3(url, PROMPT_V3, content, count, first)
    got, probs = ask(url, PROMPT_V2, content, RESPONSE_FORMAT_V2, 64 + 32 * count)
    got = valid_v2(got, first + count - 1)
    if got and len(probs) == len(got["beats"]):  # (the cues' probabilities, when the server gave them)
        got["beats"] = [{**b, "p": round(p, 3)} for b, p in zip(got["beats"], probs)]
    return got


# the talk before can carry a message off: after a loving talk "한 번만 더 그러면 진짜 화낼 거야." was read as loving
# (docs/acting-judgment.md). A sentence the model is unsure of after the talk (under TALK_UNSURE) is asked again alone,
# and the reading alone stands where the model is sure of it (ALONE_SURE) and its face is far from the other's
# (near_faces). Taken more widely, by how sure the reading alone is, it lost more of the evaluation dialogues than it
# won: there the talk said how a line was meant ("네? 아…" worried, "you have got to be kidding me" unamused)
ALONE_SURE, TALK_UNSURE = 0.9, 0.5


def near_faces(a, b):
    """Two faces the same or near: the actor eases between them (acting.close) or one is the other's milder face
    (acting.LADDER), as the model's evaluation counts "가까운 표정"."""
    return a == b or acting.close(a, b) or acting.LADDER.get(a) == b or acting.LADDER.get(b) == a


def unsure_after_talk(label):
    """Whether a v4 or v6 label has a sentence the model was unsure of (TALK_UNSURE), not held back by the filter:
    its reading alone is asked."""
    return label.get("category", "none") == "none" and \
        any("face" in b and b.get("fp") is not None and b["fp"] < TALK_UNSURE for b in label.get("beats", []))


def by_itself(label, alone):
    """A label read after the talk with each sentence it was unsure of (TALK_UNSURE) read as alone, where the model is
    sure of that (ALONE_SURE) and its face is far (near_faces): that beat is the one alone's, with "alone": True."""
    alone_beats = {b["n"]: b for b in alone.get("beats", [])}
    beats = []
    for b in label["beats"]:
        a = alone_beats.get(b["n"])
        if a and "face" in b and b.get("fp") is not None and b["fp"] < TALK_UNSURE and (a.get("fp") or 0) >= ALONE_SURE \
                and not near_faces(a["face"], b["face"]):
            b = {**a, "alone": True}
        beats.append(b)
    return {**label, "beats": beats}


def classify_message(text, url=None, fmt=None, context=(), alone=False):
    """The acting model's labels of a message, with "source": "model" | "rule" (no server: the actor's rules) and
    "format": "v2" | "v3" | "v4" | "v6". context: [(said by this message's sender?, text)] of the messages before.
    alone: a sentence the model is unsure of after the talk is asked again alone (by_itself). Off unless asked: in the
    real conversations it changed 18 of 259 such sentences, 10 right before and 7 after, and it judged one message in five
    twice (docs/acting-judgment.md, 2026-10-21); it is kept for what it was made for, a threat read as loving after a
    loving talk."""
    url = url if url is not None else os.environ.get("ACTING_URL", "")
    fmt = fmt_of(fmt)
    if not url:
        return {"source": "rule"}
    context = tuple(context)[-CONTEXT_MAX:]
    key = (url, fmt, text, context, alone)
    if key not in _cache:
        sentences = acting.sentences_of(text)
        if not sentences or all(acting.interjection_feeling(s) for s in sentences):
            return {"source": "rule"}  # (interjections alone are acted as listed: nothing to ask)
        try:
            got = ask_labels(url, v2_content(sentences[:MAX_BEATS], context), min(len(sentences), MAX_BEATS), fmt)
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return {"source": "rule"}  # (not cached: the server may come up)
        if not got:
            return {"source": "rule"}
        if alone and context and unsure_after_talk(got):  # (the talk may have carried it off: as it reads alone)
            alone = classify_message(text, url=url, fmt=fmt)
            if alone.get("source") == "model":
                got = by_itself(got, alone)
        _cache[key] = {**got, "source": "model", "format": fmt}
    return dict(_cache[key])


def classify_sentence(said, sentence, url=None, fmt=None):
    """A v2 beat of the next sentence of a message streaming in, the ones before it and their beats as context
    (said: [(sentence, beat)]); what came before stays as it was acted. None without the model."""
    url = url if url is not None else os.environ.get("ACTING_URL", "")
    fmt = fmt_of(fmt)
    if not url or acting.interjection_feeling(sentence):  # (an interjection alone is acted as listed)
        return None
    n = len(said) + 1
    said_as = beat_label_v6 if fmt == "v6" else beat_label if fmt == "v4" else (lambda b: f"{b['feel']} {b['lv']}")
    content = "\n".join(f"앞: {k}: {s} → {said_as(b)}" for k, (s, b) in enumerate(said, 1)) + \
        f"\n이번: {n}: {sentence}"
    try:
        got = ask_labels(url, content.strip(), 1, fmt, first=n) if fmt in ("v3", "v4", "v6") else \
            ask_labels(url, content.strip(), n, fmt)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    beats = [b for b in (got or {}).get("beats", []) if b["n"] == n]
    return beats[0] if beats else None


def to_line(who, text, label):
    """The chat script line of a message (acting CHAT): the model's beats sentence by sentence (to_line_v2), the
    listener's reaction; "blocked": a message the filter holds back, not acted."""
    line = {"who": who, "text": text}
    if label.get("source") != "model":
        return line
    if label.get("category", "none") != "none":
        return {**line, "blocked": True}
    return to_line_v2(line, label)


def to_line_v2(line, label):
    """A v2 label as the line's own fields, word for word the actor's: "beats" sentence by sentence (a v2 cue the
    model is unsure of: none, CUE_MIN_P; a v6 gesture: as kept_cue; a v4 face it is unsure of: worn mildly,
    face_min_p), "hidden", the listener's "reaction"."""
    sentences = acting.sentences_of(line["text"])
    beats = [None] * len(sentences)
    for b in label["beats"]:
        if 0 <= b["n"] - 1 < len(beats):
            unsure = b.get("fp") is not None and b["fp"] < face_min_p(b.get("face"))
            felt = acting.emoji_feeling(sentences[b["n"] - 1]) if unsure else None
            if felt and felt[1] != "nod":  # unsure of the face, and the sentence has an emoji: its face, as it says
                beats[b["n"] - 1] = {"emotion": JOIN.get(felt[:2]) or JOIN[felt[0], "none"], "intensity": felt[2],
                                     "cue": "none", "face": felt[0], "act": felt[1], "sure": None, "hold": False}
                continue
            if "face" in b:  # v4, v6: the gesture the actor takes of the model's (kept_cue; a v4 line has none)
                cue = kept_cue(b["face"], b["cue"], b.get("cue_p"))
            else:  # v2, v3: a cue the model is unsure of is none
                cue = b["cue"] if b.get("p") is None or b["p"] >= CUE_MIN_P else "none"
            level = PLAIN_LEVEL if unsure else V2_LEVELS[b["lv"]]
            beats[b["n"] - 1] = {"emotion": b["feel"], "intensity": level, "cue": cue}
            if "face" in b:  # v4: the face worn, what the words do over it (acting.recipe); a pair with no name of
                # its own wears its face (a sad one thanking is sad: the bow and the hand are the thanks')
                beats[b["n"] - 1].update(emotion=JOIN.get((b["face"], b["act"])) or JOIN[b["face"], "none"],
                                         face=b["face"], act=b["act"], sure=b.get("fp"), hold=bool(b.get("hold")))
    line["beats"] = beats if any(beats) else [{"emotion": "calm", "intensity": PLAIN_LEVEL, "cue": "none"}]
    hidden = label.get("hidden") or {}
    if hidden.get("feel") in FEELS and 1 <= hidden.get("n", 0) <= len(beats):
        line["hidden"] = {"emotion": hidden["feel"], "n": hidden["n"] - 1}
    if label.get("reaction") in REACTIONS:
        face, k = REACTIONS[label["reaction"]]
        line["reaction"] = {"emotion": face, "intensity": round(LEVELS.get(label.get("rlv", 2), 0.7) * k, 2)}
    return line
