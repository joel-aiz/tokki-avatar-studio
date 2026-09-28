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


def classify_message(text, url=None, fmt=None):
    """The classifier's labels of a message, with "source": "model" | "rule" (no server: the actor's rules) and
    "format": "v1" | "v2"."""
    url = url if url is not None else os.environ.get("CHAT_LLM_URL", "")
    fmt = fmt_of(fmt)
    if not url:
        return {"source": "rule"}
    key = (url, fmt, text)
    if key not in _cache:
        try:
            if fmt == "v2":
                sentences = acting.sentences_of(text)
                if not sentences:
                    return {"source": "rule"}
                got, probs = ask(url, PROMPT_V2, numbered(sentences[:MAX_BEATS]), RESPONSE_FORMAT_V2, 64 + 32 * len(sentences))
                got = valid_v2(got, len(sentences))
                if not got:
                    return {"source": "rule"}
                if len(probs) == len(got["beats"]):  # (the cues' probabilities, when the server gave them)
                    got["beats"] = [{**b, "p": round(p, 3)} for b, p in zip(got["beats"], probs)]
            else:
                got, _ = ask(url, PROMPT, text, RESPONSE_FORMAT, 96)
                if got.get("emotion") not in EMOTIONS or got.get("motion") not in MOTIONS:
                    return {"source": "rule"}
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return {"source": "rule"}  # (not cached: the server may come up)
        _cache[key] = {**got, "source": "model", "format": fmt}
    return dict(_cache[key])


def classify_sentence(said, sentence, url=None):
    """A v2 beat of the next sentence of a message streaming in, the ones before it and their beats as context
    (said: [(sentence, beat)]); what came before stays as it was acted. None without the model."""
    url = url if url is not None else os.environ.get("CHAT_LLM_URL", "")
    if not url:
        return None
    n = len(said) + 1
    content = "\n".join(f"앞: {k}: {s} → {b['feel']} {b['lv']}" for k, (s, b) in enumerate(said, 1)) + \
        f"\n이번: {n}: {sentence}"
    try:
        got, probs = ask(url, PROMPT_V2, content.strip(), RESPONSE_FORMAT_V2, 96)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    beats = [b for b in (valid_v2(got, n) or {}).get("beats", []) if b["n"] == n]
    if not beats:
        return None
    beat = beats[0]
    return {**beat, "p": round(probs[got["beats"].index(beat)], 3)} if len(probs) == len(got["beats"]) else beat


def to_line(who, text, label):
    """The chat script line of a message (acting CHAT): the speaker's expression mix and intensity, a tag for a
    gesture, the listener's reaction; "blocked": a message the filter holds back, not acted."""
    line = {"who": who, "text": text}
    if label.get("source") != "model":
        return line
    if label.get("category", "none") != "none":
        return {**line, "blocked": True}
    if label.get("format") == "v2":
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
    model is unsure of: none, CUE_MIN_P), "hidden", the listener's "reaction"."""
    beats = [None] * len(acting.sentences_of(line["text"]))
    for b in label["beats"]:
        if 0 <= b["n"] - 1 < len(beats):
            sure = b.get("p") is None or b["p"] >= CUE_MIN_P
            beats[b["n"] - 1] = {"emotion": b["feel"], "intensity": V2_LEVELS[b["lv"]],
                                 "cue": b["cue"] if sure else "none"}
    line["beats"] = beats if any(beats) else [{"emotion": "calm", "intensity": PLAIN_LEVEL, "cue": "none"}]
    hidden = label.get("hidden") or {}
    if hidden.get("feel") in FEELS and 1 <= hidden.get("n", 0) <= len(beats):
        line["hidden"] = {"emotion": hidden["feel"], "n": hidden["n"] - 1}
    if label.get("reaction") in REACTIONS:
        face, k = REACTIONS[label["reaction"]]
        line["reaction"] = {"emotion": face, "intensity": round(LEVELS.get(label.get("rlv", 2), 0.7) * k, 2)}
    return line
