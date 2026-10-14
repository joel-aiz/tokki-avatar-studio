"""New lines for an acting sample, written by the on-device model and tagged for the actor.

The 액팅 tab's 새 대사: the base model (Qwen3.5-2B, the acting model's base with its LoRA off, served by llama-server
at WRITER_URL) writes a new short monologue of the character on the sample's theme, with the sample as its example
(the acting is one avatar's: a talk between two is the 채팅 tab's); then the acting model
(chat_classify, at ACTING_URL) reads each line and its labels go in as the actor's tags ([기쁨 0.7], [손흔들기]...),
sentence by sentence, shown in the script where they can be changed. Without the acting model the lines go untagged:
the actor reads the words.
"""
import json
import os
import random
import re
import urllib.request

import acting
import chat_classify

TIMEOUT = 60.0  # s
MAX_LINES, MAX_TEXT = 8, 80
TEMPERATURE = 0.7  # (0.9 wandered: other languages)
FOREIGN = re.compile(r"[一-鿿぀-ヿ]")  # Chinese characters, kana
SYSTEM = ("너는 대화형 캐릭터 아바타의 대본 작가다. 캐릭터 혼자 이어서 말하는 짧은 한국어 대사를 쓴다. "
          "캐릭터는 듣는 사람의 다정한 친구이고 반말을 쓴다. 한 대사는 한두 문장으로 짧게 쓴다. "
          "듣는 사람의 말은 쓰지 않는다. 이모지, 괄호 속 지문, 대괄호는 쓰지 않는다. "
          "ㅋㅋ, ㅠㅠ, 하하 같은 채팅 표현은 써도 된다.")
SCHEMA = {"type": "json_schema", "json_schema": {"name": "monologue", "strict": True, "schema": {
    "type": "object",
    "properties": {"lines": {"type": "array", "minItems": 2, "maxItems": MAX_LINES, "items": {
        "type": "object",
        "properties": {"text": {"type": "string", "minLength": 1, "maxLength": MAX_TEXT}},
        "required": ["text"], "additionalProperties": False}}},
    "required": ["lines"], "additionalProperties": False}}}


class WriterUnavailable(RuntimeError):
    """No writer model to ask (WRITER_URL unset or down)."""


EMOJI = re.compile(r"[\U0001F000-\U0001FAFF☀-➿️]")  # (asked not to, it writes them now and then)


def plain(text):
    return re.sub(r"\s+", " ", EMOJI.sub("", acting.TAG.sub("", text))).strip()


def ask(url, sample, seed):
    example = "\n".join(plain(l["text"]) for l in sample["lines"])
    n = max(3, min(MAX_LINES, len(sample["lines"]) + 1))
    prompt = (f"주제: {sample['title']}\n예시 대사:\n{example}\n\n"
              f"같은 주제로 캐릭터의 새 대사를 {n}줄쯤 써라. 예시를 베끼지 말고 상황과 말을 바꿔라. "
              "캐릭터 혼자 말하고, 주제에 맞는 감정을 분명하게 드러낸다. 모두 한국어 반말로 쓴다.")
    body = json.dumps({"temperature": TEMPERATURE, "top_p": 0.95, "seed": seed, "max_tokens": 600, "response_format": SCHEMA,
                       "chat_template_kwargs": {"enable_thinking": False},
                       "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]})
    req = urllib.request.Request(f"{url.rstrip('/')}/v1/chat/completions", data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            content = json.loads(r.read())["choices"][0]["message"]["content"] or ""
        lines = json.loads(content)["lines"]
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        raise WriterUnavailable(f"대사 모델이 답하지 않았습니다 ({type(e).__name__}): {url}") from e
    # a small model slips into other scripts now and then: a line in Chinese characters goes
    texts = [plain(str(l.get("text", "")))[:MAX_TEXT] for l in lines if isinstance(l, dict)]
    texts = [t for t in texts if t and not FOREIGN.search(t)][:MAX_LINES]
    return [{"speaker": "bot", "text": t} for t in texts]


def tagged_v2(text, line):
    """A line with the acting model's labels as tags, sentence by sentence (a tag goes with the sentence after it):
    its feeling where it changes, its cue, a hidden feeling; [태그만] first, so it gestures as cued alone."""
    parts, prev = [f"[{acting.TAGS_ONLY}]"], None
    hidden = line.get("hidden") or {}
    for k, sentence in enumerate(acting.sentences_of(text)):
        b = line["beats"][k] if k < len(line["beats"]) else None
        if b and (b["emotion"], b["intensity"]) != prev:
            parts.append(f"[{acting.LABELS[b['emotion']]} {b['intensity']:g}]")
            prev = (b["emotion"], b["intensity"])
        if b and b.get("cue") in acting.CUE_TAGS:
            parts.append(f"[{acting.CUE_TAGS[b['cue']]}]")
        if hidden.get("n") == k:
            parts.append(f"[속마음:{acting.LABELS[hidden['emotion']]}]")
        parts.append(sentence)
    return " ".join(parts)


def tag(lines, classify=chat_classify.classify_message):
    """The lines with the acting model's labels as tags, sentence by sentence (tagged_v2); without the model as
    they are."""
    out = []
    for l in lines:
        label = classify(l["text"])
        chatty = chat_classify.to_line("me", l["text"], label)
        if chatty.get("blocked"):
            continue
        text = tagged_v2(l["text"], chatty) if chatty.get("beats") else l["text"]
        out.append({**l, "text": text, "label": label})
    return out


def write(sample, url=None, seed=None, classify=chat_classify.classify_message):
    """{"lines": [{"speaker", "text" (tagged), "label"}], "tagged": whether the acting model tagged them} of a new
    monologue on the sample's theme; WriterUnavailable without the writer model."""
    url = url if url is not None else os.environ.get("WRITER_URL", "")
    if not url:
        raise WriterUnavailable("대사 모델이 없습니다: WRITER_URL에 llama-server(Qwen3.5-2B)를 지정하세요(./studio.sh --writer)")
    lines = ask(url, sample, seed if seed is not None else random.randrange(1 << 30))
    if len(lines) < 2:
        raise WriterUnavailable("대사 모델이 대사를 쓰지 못했습니다")
    tagged = tag(lines, classify)
    return {"lines": tagged, "tagged": any(l["label"].get("source") == "model" for l in tagged)}
