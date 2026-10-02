"""A chat message -> how the avatars act it: the on-device classifier's labels as script fields (acting.py).

The classifier (ondevice-model-test: Qwen3.5-2B + the unified-motion LoRA, served by llama-server) gives a
message one {"emotion", "intensity" 0-3, "motion", "category", "severity"}. The two axes go to the two avatars:
  motion   the speaking avatar's acting: an expression of the actor and at times a gesture (MOTION_ACTS), not a clip
  emotion  the chat reaction (emoji): how the listening avatar takes the message (REACTIONS); and the speaker's
           face when the motion is none
The model says what and how strongly; the actor keeps the timing, the eyes, the mouth and the rhythm.
Without a server (CHAT_LLM_URL unset or down) the actor's own rules classify the words (acting.classify).

Format v2 (CHAT_LLM_FORMAT=v2; the acting LoRA to train, meanwhile tools/acting_model_standin.py): the message's
sentences numbered as the actor splits them (acting.sentences_of), and back for each the actor's own words:
  {"beats": [{"n", "feel": an acting expression, "lv": 1-3, "cue": a gesture or direction (acting.CUE_TAGS)}],
   "hidden": {"feel", "n"}, "reaction": the emoji, "rlv": 0-3, "category", "severity"}
no mapping table between: the feelings are the actor's, the cues its tags; its lines gesture as they cue alone.
"""
import json
import math
import os
import re
import urllib.request

import acting

# the prompt the LoRA was trained on: byte for byte (ondevice-model-test prompts/unified_motion/single.md)
PROMPT = "채팅 메시지의 감정과 아바타 모션, 유해 표현을 분류한다."
EMOTIONS = ["love", "like", "joy", "surprise", "skull", "anger", "sadness", "none"]
MOTIONS = ["laugh", "angry", "cry", "wink", "wave", "tired", "nervous", "scared", "surprised", "thinking", "shy",
           "in_love", "bored", "dizzy", "none"]
CATEGORIES = ["profanity", "hate", "sexual", "none"]
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "unified", "strict": True, "schema": {
    "type": "object",
    "properties": {"emotion": {"type": "string", "enum": EMOTIONS},
                   "intensity": {"type": "integer", "minimum": 0, "maximum": 3},
                   "motion": {"type": "string", "enum": MOTIONS},
                   "category": {"type": "string", "enum": CATEGORIES},
                   "severity": {"type": "integer", "minimum": 0, "maximum": 3}},
    "required": ["emotion", "intensity", "motion", "category", "severity"], "additionalProperties": False}}}
TIMEOUT = 5.0  # s

# motion -> (the actor's expression, a tag: a gesture or a direction, or None)
MOTION_ACTS = {"laugh": ("laugh", None), "angry": ("angry", None), "cry": ("sad", None), "wink": ("tease", "윙크"),
               "wave": ("joy", "손흔들기"), "tired": ("tired", None), "nervous": ("worry", None),
               "scared": ("fear", None), "surprised": ("surprise", None), "thinking": ("think", None),
               "shy": ("shy", None), "in_love": ("love", None), "bored": ("bored", None),
               "dizzy": ("dizzy", None)}  # (its spinning eyes and stars: the dizzy gesture, acting GESTURE_FEELINGS)
# emotion -> the speaker's expression when the motion is none
EMOTION_ACTS = {"love": "love", "like": "calm", "joy": "joy", "surprise": "surprise", "skull": "laugh",
                "anger": "angry", "sadness": "sad"}
# emotion (the chat reaction) -> (the listener's expression, x the intensity). A few first, to look at in the studio;
# the others: the listener mirrors the speaker a little (acting)
REACTIONS = {"skull": ("laugh", 1.0), "sadness": ("worry", 1.0), "like": ("joy", 0.6)}
LEVELS = {0: 0.7, 1: 0.4, 2: 0.7, 3: 1.0}  # intensity 0-3 -> the actor's 0..1 (0: no emotion, a motion's own)
# a motion's own intensity (no emotion said) where not LEVELS[0]: a greeting is glad, not beaming (a calm smile
# half way to joy: acting.ladder; calm alone read flat on "와! 반가워")
MOTION_LEVELS = {"wave": 0.6}
PLAIN_LEVEL = 0.4  # a message with no feeling and no motion
MOTION_SHARE = 0.7  # the motion's share of the face when the emotion says another feeling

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
    return fmt or os.environ.get("CHAT_LLM_FORMAT", "v1")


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
V2_FORMATS = ("v2", "v3", "v4")  # the formats answering in the actor's words, sentence by sentence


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


def v4_text(answer):
    """The v4 lines of a v2 answer (training/build_data.py)."""
    lines = [beat_label(b) for b in answer["beats"]]
    hidden = answer.get("hidden") or {}
    if hidden.get("feel", "none") != "none":
        lines.append(f"h,{SPLIT.get(hidden['feel'], (hidden['feel'],))[0]},{hidden['n']}")
    if answer.get("category", "none") != "none":
        lines.append(f"c,{answer['category']},{answer.get('severity', 0)}")
    return "\n".join(lines)


PROMPT_V4 = "채팅 메시지의 문장마다 아바타의 표정과 말의 의도를 한 줄씩, 숨긴 감정과 유해 표현을 분류한다."
# a face the model is less sure of than this is worn mildly (PLAIN_LEVEL: no mark, no gesture, no effect): a wrong
# face is seen most when it is strong ("진짜 화딱지가 나!" read glad, at lv 2 with a bob of joy)
FACE_MIN_P = 0.5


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


def v4_parse(text, count, first=1):
    """The v2 answer of v4 lines for `count` sentences numbered from `first`, or None. Each beat: "face", "act", the
    feel that is both ("feel"; a pair with no name of its own: the act's, for the scores), no cue."""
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
            if len(parts) not in (2, 3) or not parts[-1].isdigit() or int(parts[-1]) not in V2_LEVELS or \
                    (len(parts) == 3 and parts[1] not in ACTS[1:]):
                continue
            face, act = parts[0], parts[1] if len(parts) == 3 else "none"
            out["beats"].append({"n": first + len(out["beats"]), "feel": JOIN.get((face, act)) or ACT_FEEL.get(act) or JOIN[face, "none"],
                                 "lv": int(parts[-1]), "cue": "none", "face": face, "act": act, "hold": hold})
    return out if out["beats"] else None


def v4_grammar(count):
    """The GBNF grammar of a v4 answer for `count` sentences: exactly that many lines, the labels from the lists."""
    alt = lambda words: " | ".join(f'"{w}"' for w in words)  # noqa: E731
    return "\n".join([
        "root ::= " + ' "\\n" '.join(["beat"] * count) + " tail",
        f'beat ::= face act? "," [1-3] (",{HOLD}")?',
        f'act ::= "," ({alt(ACTS[1:])})',
        f"face ::= {alt(FACES)}",
        f'tail ::= ("\\n" "h," face "," [1-{min(count, MAX_BEATS)}])? '
        f'("\\n" "c," ({alt(CATEGORIES[:-1])}) "," [1-3])?'])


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


def ask_labels(url, content, count, fmt, first=1):
    """The v2 answer of a v2, v3 or v4 model for `count` sentences (cues' probabilities as "p", a v4 label's as
    "fp"), or None."""
    if fmt == "v4":
        return ask_v4(url, content, count, first)
    if fmt == "v3":
        return ask_v3(url, PROMPT_V3, content, count, first)
    got, probs = ask(url, PROMPT_V2, content, RESPONSE_FORMAT_V2, 64 + 32 * count)
    got = valid_v2(got, first + count - 1)
    if got and len(probs) == len(got["beats"]):  # (the cues' probabilities, when the server gave them)
        got["beats"] = [{**b, "p": round(p, 3)} for b, p in zip(got["beats"], probs)]
    return got


def classify_message(text, url=None, fmt=None, context=()):
    """The classifier's labels of a message, with "source": "model" | "rule" (no server: the actor's rules) and
    "format": "v1" | "v2" | "v3". context: [(said by this message's sender?, text)] of the messages before (v2, v3)."""
    url = url if url is not None else os.environ.get("CHAT_LLM_URL", "")
    fmt = fmt_of(fmt)
    if not url:
        return {"source": "rule"}
    context = tuple(context)[-CONTEXT_MAX:] if fmt in V2_FORMATS else ()
    key = (url, fmt, text, context)
    if key not in _cache:
        try:
            if fmt in V2_FORMATS:
                sentences = acting.sentences_of(text)
                if not sentences:
                    return {"source": "rule"}
                got = ask_labels(url, v2_content(sentences[:MAX_BEATS], context), min(len(sentences), MAX_BEATS), fmt)
                if not got:
                    return {"source": "rule"}
            else:
                got, _ = ask(url, PROMPT, text, RESPONSE_FORMAT, 96)
                if got.get("emotion") not in EMOTIONS or got.get("motion") not in MOTIONS:
                    return {"source": "rule"}
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return {"source": "rule"}  # (not cached: the server may come up)
        _cache[key] = {**got, "source": "model", "format": fmt}
    return dict(_cache[key])


def classify_sentence(said, sentence, url=None, fmt=None):
    """A v2 beat of the next sentence of a message streaming in, the ones before it and their beats as context
    (said: [(sentence, beat)]); what came before stays as it was acted. None without the model."""
    url = url if url is not None else os.environ.get("CHAT_LLM_URL", "")
    fmt = fmt_of(fmt) if fmt_of(fmt) in V2_FORMATS else "v2"
    if not url:
        return None
    n = len(said) + 1
    said_as = beat_label if fmt == "v4" else (lambda b: f"{b['feel']} {b['lv']}")
    content = "\n".join(f"앞: {k}: {s} → {said_as(b)}" for k, (s, b) in enumerate(said, 1)) + \
        f"\n이번: {n}: {sentence}"
    try:
        got = ask_labels(url, content.strip(), 1, fmt, first=n) if fmt in ("v3", "v4") else \
            ask_labels(url, content.strip(), n, fmt)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    beats = [b for b in (got or {}).get("beats", []) if b["n"] == n]
    return beats[0] if beats else None


def to_line(who, text, label):
    """The chat script line of a message (acting CHAT): the speaker's expression mix and intensity, a tag for a
    gesture, the listener's reaction; "blocked": a message the filter holds back, not acted."""
    line = {"who": who, "text": text}
    if label.get("source") != "model":
        return line
    if label.get("category", "none") != "none":
        return {**line, "blocked": True}
    if label.get("format") in V2_FORMATS:
        return to_line_v2(line, label)
    emotion, motion = label["emotion"], label["motion"]
    own = MOTION_LEVELS.get(motion, LEVELS[0])
    level = LEVELS.get(label.get("intensity", 0), 0.7) if emotion != "none" else own
    act, tag = MOTION_ACTS.get(motion, (None, None))
    felt = EMOTION_ACTS.get(emotion)
    if act and felt and felt != act:  # (a mild feeling does not weaken the motion: "졸려 죽겠다 ㅋㅋ" is a little joy,
        line["emotion"] = {act: MOTION_SHARE, felt: round(1 - MOTION_SHARE, 2)}  # tired all the same; a strong
        level = max(level, own)                                                  # one makes it strong)
    elif act or felt:
        line["emotion"] = act or felt
    else:  # nothing felt, no motion: a mild calm face (a question: curious), not the actor's word rules, which
        # found feelings the model had not ("좋아하는 음식이 뭐야?": glad)
        line["emotion"] = "curious" if text.rstrip().endswith("?") else "calm"
        level = PLAIN_LEVEL
    if "emotion" in line:
        line["intensity"] = level
    if tag:
        line["text"] = f"{text} [{tag}]"
    if emotion in REACTIONS:
        face, k = REACTIONS[emotion]
        line["reaction"] = {"emotion": face, "intensity": round(level * k, 2)}
    return line


def to_line_v2(line, label):
    """A v2 label as the line's own fields, word for word the actor's: "beats" sentence by sentence (a cue the
    model is unsure of: none, CUE_MIN_P; a v4 face it is unsure of: worn mildly, FACE_MIN_P), "hidden", the
    listener's "reaction"."""
    sentences = acting.sentences_of(line["text"])
    beats = [None] * len(sentences)
    for b in label["beats"]:
        if 0 <= b["n"] - 1 < len(beats):
            felt = acting.emoji_feeling(sentences[b["n"] - 1]) if b.get("fp") is not None and b["fp"] < FACE_MIN_P else None
            if felt and felt[1] != "nod":  # unsure of the face, and the sentence has an emoji: its face, as it says
                beats[b["n"] - 1] = {"emotion": JOIN.get(felt[:2]) or JOIN[felt[0], "none"], "intensity": felt[2],
                                     "cue": "none", "face": felt[0], "act": felt[1], "sure": None, "hold": False}
                continue
            sure = b.get("p") is None or b["p"] >= CUE_MIN_P
            level = V2_LEVELS[b["lv"]] if b.get("fp") is None or b["fp"] >= FACE_MIN_P else PLAIN_LEVEL
            beats[b["n"] - 1] = {"emotion": b["feel"], "intensity": level, "cue": b["cue"] if sure else "none"}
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
