"""A stand-in llama-server for the on-device models: the writer (dialogue_writer: a "monologue" schema) gets WRITTEN,
the v1 classifier (chat_classify: a "unified" schema) LABEL, the v2 one (an "acting" schema) acting_label() of the
sentences it is given, with token logprobs. Records the requests."""
import json
import math
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

WRITTEN = {"lines": [{"text": "나 오늘 상 받았어!"},
                     {"text": "선생님이 칭찬해 주셨어 😊"},  # an emoji: fixed after
                     {"text": "我很高兴"},  # another language: dropped
                     {"text": "우와, 축하해! 정말 대단하다."}]}
LABEL = {"emotion": "joy", "intensity": 3, "motion": "laugh", "category": "none", "severity": 0}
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


def start():
    """(url, requests seen, stop)"""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            name = body.get("response_format", {}).get("json_schema", {}).get("name")
            answer = {"monologue": WRITTEN, "acting": None}.get(name, LABEL)
            if name == "acting":
                answer = acting_label(body["messages"][-1]["content"])
            content = json.dumps(answer, ensure_ascii=False)
            choice = {"message": {"content": content}}
            if name == "acting":
                choice["logprobs"] = logprobs_of(content)
            if "act ::=" in body.get("grammar", ""):  # v4: a face and an act a line, the second line's unsure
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
