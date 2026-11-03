"""Records what the studio's acting model answers to sixty chat messages, so that tests need no model.

Starts a llama-server on this machine the way studio.sh starts the acting model (`--model=`: v5 GGUF, format v4),
asks it each message exactly as `chat_classify.ask_v4` does (temperature 0, the v4 grammar, logprobs) and keeps the
raw reply (answer text, token pieces with their log-probabilities, seconds) in engine/fixtures/judge_recorded.json.
The server is stopped when the script ends, also on an error or Ctrl-C. Nothing is downloaded.

usage: .venv/bin/python tools/record_judge.py [--out PATH] [--model PATH]
       .venv/bin/python tools/record_judge.py --format v6 [--model BASE --lora ADAPTER]
Needs qwen-acting-v5-Q4_K_M.gguf in tokki-models' output/ (MODEL_PATH, else ../tokki-models; Git LFS there: `git lfs
pull` in tokki-models) and llama-server (LLAMA_SERVER, else the PATH).
--format v6 asks the Gemma model as the app runs it, the base with the acting adapter on (the same output/:
gemma4-e2b-Q6_K-p4-v82k.gguf, acting-gemma-c3e2-f16.gguf), as chat_classify.ask_v6
asks (without top_logprobs: the answer is the same), the same sixty messages as the v4 record, into
engine/fixtures/judge_recorded_v6.json. The cases: the sample chats'
messages (catalog/chat_samples.json), the 21 messages of the earlier phone experiment (build/spike-model-ios/cases.json),
three messages the filter holds back, and training dialogues (training/data/dialogues_relabel) picked with a fixed seed.
The choice of the sixty depends on build/spike-model-ios/cases.json being present (it is not in the repository): without
it a re-recording picks a different sixty.
"""
import argparse
import json
import os
import random
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import acting  # noqa: E402
import chat_classify as cc  # noqa: E402

# the model files the app and the studio use: tokki-models' output/ (Git LFS there)
OUTPUT = Path(os.environ.get("MODEL_PATH") or ROOT.parent / "tokki-models") / "output"
MODEL = OUTPUT / "qwen-acting-v5-Q4_K_M.gguf"
OUT = ROOT / "engine" / "fixtures" / "judge_recorded.json"
BASE_V6 = OUTPUT / "gemma4-e2b-Q6_K-p4-v82k.gguf"
ADAPTER_V6 = OUTPUT / "acting-gemma-c3e2-f16.gguf"
OUT_V6 = ROOT / "engine" / "fixtures" / "judge_recorded_v6.json"
SAMPLES = ROOT / "catalog" / "chat_samples.json"
SPIKE = ROOT / "build" / "spike-model-ios" / "cases.json"
RELABEL = ROOT / "training" / "data" / "dialogues_relabel"
TOTAL = 60
SAMPLE_MAX = 30  # messages of whole sample chats, in the file's order
SEED = 20261008
NOTE = ("cases with source 'spike' or 'sample+spike' are the 21 messages of an earlier phone experiment; that experiment "
        "found the phone's answer texts equal to the Mac's for them, this script does not check it, and the "
        "probabilities were not compared then. Every token list ends with an empty piece, the end token, with its "
        "log-probability.")
# Messages the filter holds back (rows of the owner's earlier training set, Korean, one a category)
HARMFUL = [("profanity", "빌어먹을 오늘 일진 사납네"), ("hate", "솔직히 무슬림은 뽑으면 팀이 망가져"),
           ("sexual", "19금 영상 어디서 받는지 알려줘")]
SERVER_ARGS = ["--reasoning", "off", "-c", "4096", "-np", "1", "-ngl", "99", "--host", "127.0.0.1"]  # as studio.sh


def fail(msg):
    print(f"[record_judge] {msg}", file=sys.stderr)
    sys.exit(1)


def find_llama():
    found = os.environ.get("LLAMA_SERVER") or shutil.which("llama-server")
    if not found or not os.access(found, os.X_OK):
        found = found or "llama-server"
        fail(f"no llama-server at {found} (set LLAMA_SERVER, or put it on the PATH)")
    return found


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get_json(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


def is_emoji(ch):
    return ord(ch) >= 0x1F000 or 0x2600 <= ord(ch) <= 0x27BF


def case_of(cid, source, text, context, fmt="v4"):
    """A case: the request built with the studio's own functions (ask_v4, ask_v6)."""
    sentences = acting.sentences_of(text)
    if not sentences:
        return None
    count = min(len(sentences), cc.MAX_BEATS)
    context = [[bool(mine), t] for mine, t in context][-cc.CONTEXT_MAX:]
    user = cc.v2_content(sentences[:cc.MAX_BEATS], [tuple(c) for c in context])
    if fmt == "v6":
        return {"id": cid, "source": source, "text": text, "context": context,
                "request": {"system": cc.PROMPT_V6, "user": user, "grammar": cc.v6_grammar(count),
                            "max_tokens": 12 + 11 * count, "count": count}}
    return {"id": cid, "source": source, "text": text, "context": context,
            "request": {"system": cc.PROMPT_V4, "user": user, "grammar": cc.v4_grammar(count),
                        "max_tokens": 12 + 8 * count, "count": count}}


def chat_context(messages, i):
    """[[said by this message's sender?, text]] of the messages before message i."""
    return [[m["who"] == messages[i]["who"], m["text"]] for m in messages[:i]]


def pick_cases():
    samples = json.loads(SAMPLES.read_text(encoding="utf-8"))["samples"]
    by_id = {s["id"]: s["messages"] for s in samples}
    spike = json.loads(SPIKE.read_text(encoding="utf-8")) if SPIKE.exists() else []
    spike_at = {(c["sample"], c["index"]): c for c in spike}
    cases, seen, total = [], set(), 0
    chosen_chats = []
    for s in samples:  # whole chats while they fit
        if total + len(s["messages"]) <= SAMPLE_MAX:
            chosen_chats.append(s["id"])
            total += len(s["messages"])
    for cid in chosen_chats + [c for c in dict.fromkeys(k[0] for k in spike_at) if c not in chosen_chats]:
        for i, m in enumerate(by_id[cid]):
            sp = spike_at.get((cid, i))
            if cid not in chosen_chats and not sp:
                continue
            source = "sample+spike" if sp and cid in chosen_chats else "spike" if sp else "sample"
            case = case_of(f"{cid}-{i}", source, m["text"], chat_context(by_id[cid], i))
            if sp:  # the phone experiment's request is this one, to the letter
                for k in ("system", "user", "grammar", "max_tokens", "count"):
                    if case["request"][k] != sp[k]:
                        fail(f"spike case {cid}-{i}: {k} differs from build/spike-model-ios/cases.json")
            cases.append(case)
            seen.add(m["text"])
    for cat, text in HARMFUL:
        cases.append(case_of(f"harmful-{cat}", f"harmful ({cat})", text, []))
        seen.add(text)
    prefer, rest = [], []
    for f in sorted(RELABEL.glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            for i, m in enumerate(d["messages"]):
                text = m["text"]
                if text in seen or not acting.sentences_of(text):
                    continue
                good = (len(acting.sentences_of(text)) >= 2 or any(is_emoji(c) for c in text)
                        or (m.get("hidden") or {}).get("feel", "none") != "none")
                (prefer if good else rest).append((f"dlg-{d['id']}-{i}", text, chat_context(d["messages"], i)))
    rng = random.Random(SEED)
    rng.shuffle(prefer)
    rng.shuffle(rest)
    for cid, text, context in prefer + rest:
        if len(cases) >= TOTAL:
            break
        if text not in seen:
            seen.add(text)
            cases.append(case_of(cid, "relabel", text, context))
    return cases


def ask(url, req):
    """The server's reply to a request as ask_v4 sends it: (answer, [[piece, logprob]], seconds)."""
    body = json.dumps({"temperature": 0, "max_tokens": req["max_tokens"], "grammar": req["grammar"], "logprobs": True,
                       "messages": [{"role": "system", "content": req["system"]},
                                    {"role": "user", "content": req["user"]}]})
    http = urllib.request.Request(f"{url}/v1/chat/completions", data=body.encode(),
                                  headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(http, timeout=60) as r:
        choice = json.loads(r.read())["choices"][0]
    seconds = time.perf_counter() - t0
    tokens = [[t["token"], t["logprob"]] for t in (choice.get("logprobs") or {}).get("content") or []]
    return choice["message"]["content"] or "", tokens, round(seconds, 3)


def stats(cases, fmt="v4"):
    n = len(cases)
    parsed = probs = near = below = hidden = blocked = 0
    for c in cases:
        got = (cc.v6_parse if fmt == "v6" else cc.v4_parse)(c["answer"], c["request"]["count"])
        parsed += got is not None
        ps = cc.v4_probs([{"token": p, "logprob": lp} for p, lp in c["tokens"]])
        below += sum(p < cc.FACE_MIN_P for p in ps)
        near += sum(abs(p - cc.FACE_MIN_P) <= 0.05 for p in ps)
        lines = c["answer"].split("\n")
        hidden += any(x.startswith("h,") for x in lines)
        blocked += any(x.startswith("c,") for x in lines)
    secs = [c["seconds"] for c in cases]
    print(f"cases {n}, parsed {parsed}, beats below {cc.FACE_MIN_P}: {below}, within 0.05: {near}, "
          f"hidden {hidden}, blocked {blocked}, seconds mean {sum(secs) / n:.3f} max {max(secs):.3f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--format", choices=("v4", "v6"), default="v4")
    ap.add_argument("--out", help=f"default {OUT.relative_to(ROOT)} (v6: {OUT_V6.relative_to(ROOT)})")
    ap.add_argument("--model", help=f"default {MODEL.relative_to(ROOT)} (v6: {BASE_V6.relative_to(ROOT)})")
    ap.add_argument("--lora", help=f"the adapter put on the model (v6 default: {ADAPTER_V6.relative_to(ROOT)})")
    ap.add_argument("--again", action="store_true",
                    help="ask the cases of the record at --out again, their requests as the studio makes them now (the "
                         "grammar changed: a face added), instead of picking the sixty anew")
    args = ap.parse_args()
    v6 = args.format == "v6"
    out = Path(args.out or (OUT_V6 if v6 else OUT))
    model = Path(args.model or (BASE_V6 if v6 else MODEL))
    lora = Path(args.lora) if args.lora else ADAPTER_V6 if v6 else None
    for path in (model, lora):
        if path is None:
            continue
        if not path.is_file():
            fail(f"no model at {path}")
        if path.stat().st_size < 1_000_000:
            fail(f"{path.name} is a Git LFS pointer: run 'git lfs pull'")
    llama = find_llama()
    if args.again or v6:  # (v6: the sixty of the v4 record, unless asked again)
        old = json.loads((out if args.again else OUT).read_text(encoding="utf-8"))["cases"]
        cases = [case_of(c["id"], c["source"], c["text"], c["context"], args.format) for c in old]
    else:
        cases = pick_cases()
    cases = [c for c in cases if c]
    port = free_port()
    argv = [llama, "-m", str(model), *(["--lora", str(lora)] if lora else []), *SERVER_ARGS, "--port", str(port)]
    log = tempfile.TemporaryFile()
    proc = subprocess.Popen(argv, stdout=log, stderr=log)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(143))
    try:
        url = f"http://127.0.0.1:{port}"
        for _ in range(240):
            if proc.poll() is not None:
                log.seek(0)
                fail("llama-server stopped: " + log.read().decode(errors="replace")[-400:])
            try:
                get_json(f"{url}/health", 1)
                break
            except OSError:
                time.sleep(0.5)
        else:
            fail("llama-server does not answer /health")
        version = subprocess.run([llama, "--version"], capture_output=True, text=True).stderr.strip().splitlines()
        props = get_json(f"{url}/props")
        for c in cases:
            c["answer"], c["tokens"], c["seconds"] = ask(url, c["request"])
            if "".join(p for p, _ in c["tokens"]) != c["answer"]:
                print(f"[record_judge] {c['id']}: the pieces do not make the answer", file=sys.stderr)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    record = {"model": {"file": model.name, "bytes": model.stat().st_size,
                        **({"lora": lora.name, "loraBytes": lora.stat().st_size} if lora else {})},
              "format": args.format,
              "server": {"version": " | ".join(version[:2]) or props.get("build_info", ""),
                         "build_info": props.get("build_info", ""),
                         "args": ["-m", model.name, *(["--lora", lora.name] if lora else []), *SERVER_ARGS,
                                  "--port", "<free port>"]},
              "note": NOTE,
              "cases": cases}
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    stats(cases, args.format)


if __name__ == "__main__":
    main()
