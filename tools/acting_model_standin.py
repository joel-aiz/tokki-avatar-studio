"""A stand-in for the acting classifier (chat_classify format v2) until its LoRA is trained: a llama-server-like
server that answers v2 by asking today's classifier (v1: one label a message) about each sentence alone.

usage: .venv/bin/python tools/acting_model_standin.py [--port 8092] [--upstream http://127.0.0.1:8090]
(./started by hand, in front of the classifier of ./studio.sh --models)

Its answers are v2 in form, not in quality: a short sentence alone loses what came around it ("반가워." after
"와!" is none), the cues are what the v1 motions can say (MOTION_CUES; no nod, tilt or look), and a hidden feeling is
a rule (a sad sentence covered by a calm or glad one saying "괜찮아" or laughing). It is there to see the format
acted in the studio before training.
"""
import argparse
import json
import re
import sys
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import chat_classify as cc  # noqa: E402

# a v1 motion -> the cue it stands for, and the v1 intensity it takes (the gestures of a strong feeling)
MOTION_CUES = {"wave": ("wave", 0), "wink": ("wink", 0), "dizzy": ("stagger", 0), "thinking": ("chin", 0),
               "scared": ("cower", 2), "surprised": ("arms_up", 3), "angry": ("fist", 3)}
COVERS = ("괜찮", "별거 아니", "신경 쓰지 마", "ㅋㅋ", "ㅎㅎ")  # a sad sentence covered by one of these: hidden
LOW_FEELINGS = ("sad", "fear", "worry")
BRIGHT_FEELINGS = ("calm", "joy", "laugh", "neutral")


def level_of(intensity):
    return 1 if intensity <= 0.45 else 2 if intensity <= 0.75 else 3


def beat_of(n, sentence, upstream):
    label = cc.classify_message(sentence, url=upstream, fmt="v1")
    line = cc.to_line("me", sentence, label)
    emotion = line.get("emotion") or "calm"
    feel = max(emotion, key=emotion.get) if isinstance(emotion, dict) else emotion
    cue, needs = MOTION_CUES.get(label.get("motion"), ("none", 0))
    if label.get("intensity", 0) < needs:
        cue = "none"
    return {"n": n, "feel": feel, "lv": level_of(line.get("intensity", 0.4)), "cue": cue}


def answer(content, upstream):
    """The v2 answer to a numbered message ("1: ...\\n2: ...") or one sentence streaming in ("앞: ...\\n이번: n: ...")."""
    numbered = re.findall(r"^(이번: )?(\d+): (.*)$", content, re.M)
    if any(now for now, _, _ in numbered):  # streaming: the new sentence only
        numbered = [x for x in numbered if x[0]]
    beats = [beat_of(int(n), text, upstream) for _, n, text in numbered]
    whole = " ".join(text for _, _, text in numbered)
    label = cc.classify_message(whole, url=upstream, fmt="v1")
    if label.get("source") != "model":
        raise OSError("the upstream classifier did not answer")
    hidden = {"feel": "none", "n": 0}
    for b in beats:  # a sadness covered: "망쳤어 ㅠㅠ. 괜찮아 ㅋㅋ"
        earlier = [a for a in beats if a["n"] < b["n"] and a["feel"] in LOW_FEELINGS]
        text = next(t for _, n, t in numbered if int(n) == b["n"])
        if earlier and b["feel"] in BRIGHT_FEELINGS and any(w in text for w in COVERS):
            hidden = {"feel": earlier[-1]["feel"], "n": b["n"]}
    return {"beats": beats, "hidden": hidden, "reaction": label["emotion"], "rlv": label["intensity"],
            "category": label["category"], "severity": label["severity"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8092)
    ap.add_argument("--upstream", default="http://127.0.0.1:8090")
    args = ap.parse_args()

    class Handler(BaseHTTPRequestHandler):
        def send_json(self, payload, status=HTTPStatus.OK):
            out = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_GET(self):
            if self.path != "/health":
                return self.send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            try:
                urllib.request.urlopen(f"{args.upstream}/health", timeout=1)
            except OSError:
                return self.send_json({"status": "upstream down"}, HTTPStatus.SERVICE_UNAVAILABLE)
            return self.send_json({"status": "ok"})

        def do_POST(self):
            if self.path != "/v1/chat/completions":
                return self.send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                got = answer(body["messages"][-1]["content"], args.upstream)
            except (ValueError, KeyError, IndexError, TypeError) as e:
                return self.send_json({"error": str(e)}, HTTPStatus.BAD_REQUEST)
            except OSError as e:
                return self.send_json({"error": str(e)}, HTTPStatus.SERVICE_UNAVAILABLE)
            return self.send_json({"choices": [{"message": {"content": json.dumps(got, ensure_ascii=False)}}]})

        def log_message(self, *a):
            pass

    print(f"acting classifier stand-in on {args.port}, asking {args.upstream}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
