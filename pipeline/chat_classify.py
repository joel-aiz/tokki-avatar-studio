"""A chat message -> how the avatars act it: the on-device classifier's labels as script fields (acting.py).

The classifier (ondevice-model-test: Qwen3.5-2B + the unified-motion LoRA, served by llama-server) gives a
message one {"emotion", "intensity" 0-3, "motion", "category", "severity"}. The two axes go to the two avatars:
  motion   the speaking avatar's acting: an expression of the actor and at times a gesture (MOTION_ACTS), not a clip
  emotion  the chat reaction (emoji): how the listening avatar takes the message (REACTIONS); and the speaker's
           face when the motion is none
The model says what and how strongly; the actor keeps the timing, the eyes, the mouth and the rhythm.
Without a server (CHAT_LLM_URL unset or down) the actor's own rules classify the words (acting.classify).
"""
import json
import os
import urllib.request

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

_cache = {}


def classify_message(text, url=None):
    """The classifier's labels of a message, with "source": "model" | "rule" (no server: the actor's rules)."""
    url = url if url is not None else os.environ.get("CHAT_LLM_URL", "")
    if not url:
        return {"source": "rule"}
    key = (url, text)
    if key not in _cache:
        body = json.dumps({"temperature": 0, "max_tokens": 96, "response_format": RESPONSE_FORMAT,
                           "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": text}]})
        req = urllib.request.Request(f"{url.rstrip('/')}/v1/chat/completions", data=body.encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                content = json.loads(r.read())["choices"][0]["message"]["content"] or ""
            got = json.loads(content)
        except (OSError, ValueError, KeyError, IndexError):
            return {"source": "rule"}  # (not cached: the server may come up)
        if got.get("emotion") not in EMOTIONS or got.get("motion") not in MOTIONS:
            return {"source": "rule"}
        _cache[key] = {**got, "source": "model"}
    return dict(_cache[key])


def to_line(who, text, label):
    """The chat script line of a message (acting CHAT): the speaker's expression mix and intensity, a tag for a
    gesture, the listener's reaction; "blocked": a message the filter holds back, not acted."""
    line = {"who": who, "text": text}
    if label.get("source") != "model":
        return line
    if label.get("category", "none") != "none":
        return {**line, "blocked": True}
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
