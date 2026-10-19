"""A stand-in llama-server for the on-device models: the writer (dialogue_writer: a "monologue" schema) gets WRITTEN,
the acting model (chat_classify: v2 an "acting" schema, v3, v4 and v6 a grammar) acting_label() of the sentences it is
given, with token logprobs. Records the requests."""
import json
import math
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

WRITTEN = {"lines": [{"text": "나 오늘 상 받았어!"},
                     {"text": "선생님이 칭찬해 주셨어 😊"},  # an emoji: fixed after
                     {"text": "我很高兴"},  # another language: dropped
                     {"text": "우와, 축하해! 정말 대단하다."}]}
UNSURE = 0.3  # the probability of the second sentence's cue (under chat_classify.CUE_MIN_P)


def acting_label(content):
    """v2: the first sentence glad and waving, the others sad with a cheer the model is unsure of, the last's
    feeling hidden: sadness; the reaction: sadness."""
    numbers = [int(n) for n in re.findall(r"^(?:이번: )?(\d+):", content, re.M)]
    first = numbers[0] if numbers and "이번:" not in content else (numbers[-1] if numbers else 1)
    beats = [{"n": n, "feel": "joy" if n == 1 else "sad", "lv": 2, "cue": "wave" if n == 1 else "cheer"}
             for n in (numbers if "이번:" not in content else [first])]
    return {"beats": beats, "hidden": {"feel": "sad", "n": beats[-1]["n"]}, "reaction": "sadness", "rlv": 2,
            "category": "none", "severity": 0}


def v3_answer(content):
    """v3: acting_label() in lines (chat_classify.v3_text), a token per character, the cues after the first beat's
    written with probability UNSURE."""
    import chat_classify
    text = chat_classify.v3_text(acting_label(content))
    tokens = [{"token": ch, "logprob": 0.0} for ch in text]
    at = 0
    for k, line in enumerate(text.split("\n")):
        parts = line.split(" ")
        if k and len(parts) == 3 and parts[0] not in ("h", "r", "c"):
            a, b = at + len(parts[0]) + 1 + len(parts[1]), at + len(line)
            for i in range(a, b):
                tokens[i]["logprob"] = math.log(UNSURE) / (b - a)
        at += len(line) + 1
    return text, {"content": tokens}


def logprobs_of(text):
    """A token per character; the cues after the first one written with probability UNSURE."""
    tokens = [{"token": ch, "logprob": 0.0} for ch in text]
    for k, m in enumerate(re.finditer(r'"cue"\s*:\s*"([^"]*)"', text)):
        if k:
            a, b = m.span(1)
            for i in range(a, b):
                tokens[i]["logprob"] = math.log(UNSURE) / (b - a)
    return {"content": tokens}


V6_CUES = {1: ("joy", "wave"), 2: ("love", "chest")}  # then ("joy", "wink")
TURNED = "화낼 거야"  # a threat the talk before carries off: read loving after any talk (with probability TURNED_P), angry
TURNED_P = 0.4        # alone (sure)


def v6_answer(content):
    """v6: a line a sentence of acting_label()'s: the first glad and waving (its cue written with probability UNSURE:
    no threshold in v6, it is done), the second loving with a hand on the chest (a gesture that face does not take:
    chat_classify.CUE_SKIP_FACES), the others glad and winking (not a gesture the actor takes: CUE_ALLOW); the hidden
    feeling as v4 says it. A token per character. A message with TURNED: its first sentence loving after talk, unsure
    (TURNED_P), angry alone."""
    import chat_classify
    label = acting_label(content)
    if TURNED in content:
        talk = "앞 대화:" in content
        beats = [{"face": "love" if talk else "angry", "act": "none", "lv": 2, "hold": False, "cue": "none"}]
        text = chat_classify.v6_text({**label, "beats": beats})
        tokens = [{"token": ch, "logprob": 0.0} for ch in text]
        if talk:
            tokens[0]["logprob"] = math.log(TURNED_P)
        return text, {"content": tokens}
    beats = [{"face": V6_CUES.get(b["n"], ("joy", "wink"))[0], "act": "none", "lv": 2, "hold": False,
              "cue": V6_CUES.get(b["n"], ("joy", "wink"))[1]} for b in label["beats"]]
    text = chat_classify.v6_text({**label, "beats": beats})
    tokens = [{"token": ch, "logprob": 0.0} for ch in text]
    at = text.find(",wave")
    if at >= 0:
        for i in range(at, at + len(",wave")):
            tokens[i]["logprob"] = math.log(UNSURE) / len(",wave")
    return text, {"content": tokens}


def start():
    """(url, requests seen, stop)"""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            name = body.get("response_format", {}).get("json_schema", {}).get("name")
            answer = WRITTEN if name == "monologue" else acting_label(body["messages"][-1]["content"])
            content = json.dumps(answer, ensure_ascii=False)
            choice = {"message": {"content": content}}
            if name == "acting":
                choice["logprobs"] = logprobs_of(content)
            grammar = body.get("grammar", "")
            if "act ::=" in grammar and "cue ::=" in grammar:  # v6: v4 lines with the model's gestures (v3 has cues alone)
                content, logprobs = v6_answer(body["messages"][-1]["content"])
                choice = {"message": {"content": content}, "logprobs": logprobs}
            elif "act ::=" in body.get("grammar", ""):  # v4: a face and an act a line, the second line's unsure
                import chat_classify
                content = chat_classify.v4_text(acting_label(body["messages"][-1]["content"]))
                tokens = [{"token": ch, "logprob": 0.0} for ch in content]
                first = content.find("\n") + 1
                if first and not content[first:].startswith(("h,", "c,")):
                    tokens[first]["logprob"] = math.log(UNSURE)
                choice = {"message": {"content": content}, "logprobs": {"content": tokens}}
            elif "grammar" in body:  # v3: lines
                content, logprobs = v3_answer(body["messages"][-1]["content"])
                choice = {"message": {"content": content}, "logprobs": logprobs}
            out = json.dumps({"choices": [choice]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_port}", seen, httpd.shutdown
