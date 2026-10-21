"""What stands in best for a sentence the acting model is unsure of after the talk: its first answer, its second choice
of face, the answer of the message alone, the studio's policy (chat_classify.by_itself) or the word rules' feeling.
docs/acting-judgment.md has the results.

Every message of the real-conversation evaluation (tokki-models acting/data/eval_v4, as tools/judge_eval.py reads it)
is asked as the studio asks it (chat_classify: the last messages before, v6, top_logprobs 20); for each sentence under
TALK_UNSURE the candidates are scored against the first labeler's face, near as the evaluation counts it. The second
choice is the most probable other face among the top tokens where the face starts. Starts a llama-server the way
tools/record_judge.py does (the base with the acting adapter) and stops it at the end.

usage: .venv/bin/python tools/judge_fallback.py run [--out build/judge_eval/fallback.json] [--every N] [--eval-dir DIR]
       .venv/bin/python tools/judge_fallback.py summary build/judge_eval/fallback.json
"""
import argparse
import json
import math
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tools"))

import acting  # noqa: E402
import chat_classify as cc  # noqa: E402
import judge_eval  # noqa: E402
import record_judge  # noqa: E402

OUT = ROOT / "build" / "judge_eval" / "fallback.json"
RATIOS = (0.5, 0.7, 0.8, 0.9, 0.95)  # the second choice taken where its probability is at least this share of the first's


def post(url, content, count):
    """The server's reply to a v6 request as chat_classify.ask_v6 sends it."""
    body = json.dumps({"temperature": 0, "max_tokens": 12 + 11 * count, "grammar": cc.v6_grammar(count), "logprobs": True,
                       "top_logprobs": 20,
                       "messages": [{"role": "system", "content": cc.PROMPT_V6}, {"role": "user", "content": content}]})
    req = urllib.request.Request(f"{url}/v1/chat/completions", data=body.encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())["choices"][0]


def second_faces(tokens):
    """Each beat line's (its face, the most probable other face among the top tokens where the face starts, that
    token's probability); (face, None, 0) when no other face is among them. A token that starts several faces is no
    face of its own."""
    text, spans = "", []
    for t in tokens or []:
        spans.append((len(text), t))
        text += t["token"]
    out, at = [], 0
    for line in text.split("\n"):
        parts = line.split(",")
        if parts[0] in cc.FACES and len(parts) >= 2:
            first = next((t for s, t in spans if s == at), None)
            best = (None, 0.0)
            for alt in (first or {}).get("top_logprobs") or []:
                piece = alt["token"]
                if not piece or parts[0].startswith(piece):
                    continue  # (the chosen face's own start)
                faces = [f for f in cc.FACES if f.startswith(piece)]
                if len(faces) == 1 and math.exp(alt["logprob"]) > best[1]:
                    best = (faces[0], math.exp(alt["logprob"]))
            out.append((parts[0], best[0], round(best[1], 3)))
        at += len(line) + 1
    return out


def judged(url, sentences, context):
    """The v6 label of a message (chat_classify.ask_v6) with each beat's "second" and "second_p", or None."""
    count = min(len(sentences), cc.MAX_BEATS)
    choice = post(url, cc.v2_content(sentences[:cc.MAX_BEATS], context), count)
    got = cc.v6_parse(choice["message"]["content"] or "", count, 1)
    if not got:
        return None
    tokens = (choice.get("logprobs") or {}).get("content")
    probs, seconds = cc.v6_probs(tokens), second_faces(tokens)
    if len(probs) >= len(got["beats"]):
        got["beats"] = [{**b, "fp": round(p["fp"], 3)} for b, p in zip(got["beats"], probs)]
    if len(seconds) >= len(got["beats"]):
        got["beats"] = [{**b, "second": s[1], "second_p": s[2]} for b, s in zip(got["beats"], seconds)]
    return got


def word_rule(sentence):
    """The word rules' feeling of a sentence (acting.classify), None where they pick none (acting.plain)."""
    if acting.plain(sentence):
        return None
    mix, _ = acting.classify(sentence)
    return max(mix, key=mix.get) if mix else None


def rows_of(url, eval_dir, every):
    rows = []
    convs = []
    for path in sorted(Path(eval_dir).glob("*.jsonl")):
        convs += [{**c, "set": path.stem} for c in judge_eval.load_jsonl(path)]
    for i, conv in enumerate(convs[::every]):
        said = []
        for k, m in enumerate(conv["messages"]):
            context = tuple((w == m["who"], t) for w, t in said)[-cc.CONTEXT_MAX:]
            said.append((m["who"], m["text"]))
            sentences = acting.sentences_of(m["text"])
            if not context or not sentences or all(acting.interjection_feeling(s) for s in sentences):
                continue  # (no talk: nothing to stand in for; interjections alone are not asked)
            got = judged(url, sentences, context)
            if not got or got.get("category", "none") != "none":
                continue
            unsure = [b for b in got["beats"] if "face" in b and b.get("fp") is not None and b["fp"] < cc.TALK_UNSURE]
            rows.append({"set": conv["set"], "id": f"{conv['id']}/{k}", "unsure": 0})
            if not unsure:
                continue
            alone = judged(url, sentences, ())
            policy = {b["n"]: b for b in (cc.by_itself(got, alone) if alone else got)["beats"]}
            by_alone = {b["n"]: b for b in (alone or {}).get("beats", [])}
            for b in unsure:
                n = b["n"] - 1
                if n >= len(m["beats"]) or n >= len(sentences):
                    continue
                rows.append({"set": conv["set"], "id": f"{conv['id']}/{k}/{b['n']}", "unsure": 1, "sentence": sentences[n],
                             "gold": m["beats"][n]["face"], "first": b["face"], "fp": b["fp"], "second": b.get("second"),
                             "second_p": b.get("second_p"), "alone": by_alone.get(b["n"], {}).get("face"),
                             "alone_fp": by_alone.get(b["n"], {}).get("fp"), "policy": policy[b["n"]]["face"],
                             "rule": word_rule(sentences[n])})
        print(f"{i + 1} {conv['id']}", file=sys.stderr, flush=True)
    return rows


def summary(rows):
    near = cc.near_faces
    right = lambda face, r: bool(face) and near(face, r["gold"])  # noqa: E731
    beats = [r for r in rows if r["unsure"]]
    print(f"messages asked after talk {sum(1 for r in rows if not r['unsure'])}, sentences unsure (< {cc.TALK_UNSURE}) {len(beats)}")
    for name, picked in (("all", beats), ("daily", [r for r in beats if r["set"] == "daily"]),
                         ("ko", [r for r in beats if r["set"] not in ("en", "ja")])):
        if not picked:
            continue
        share = lambda key: f"{sum(right(r[key], r) for r in picked) / len(picked):.0%}"  # noqa: E731
        ruled = [r for r in picked if r["rule"]]
        print(f"[{name}] {len(picked)}: first {share('first')}, policy {share('policy')}, alone {share('alone')}, "
              f"second {share('second')}; word rules picked {len(ruled)}, right {sum(right(r['rule'], r) for r in ruled)} "
              f"(first right on them {sum(right(r['first'], r) for r in ruled)})")
    changed = [r for r in beats if r["policy"] != r["first"]]
    print(f"policy changed {len(changed)}: first right {sum(right(r['first'], r) for r in changed)}, "
          f"policy right {sum(right(r['policy'], r) for r in changed)}")
    for ratio in RATIOS:
        took = [r for r in beats if r["second"] and r["second_p"] >= ratio * r["fp"]]
        net = sum(right(r["second"], r) - right(r["first"], r) for r in took)
        daily = [r for r in took if r["set"] == "daily"]
        print(f"second where >= {ratio} x first: took {len(took)}, net {net:+d} "
              f"(daily took {len(daily)}, net {sum(right(r['second'], r) - right(r['first'], r) for r in daily):+d})")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", default=str(OUT))
    r.add_argument("--every", type=int, default=1)
    r.add_argument("--eval-dir", default=str(judge_eval.EVAL_DIR))
    s = sub.add_parser("summary")
    s.add_argument("file")
    args = ap.parse_args()
    if args.cmd == "summary":
        return summary(json.loads(Path(args.file).read_text(encoding="utf-8")))
    llama = record_judge.find_llama()
    port = record_judge.free_port()
    argv = [llama, "-m", str(record_judge.BASE_V6), "--lora", str(record_judge.ADAPTER_V6), *record_judge.SERVER_ARGS,
            "--port", str(port)]
    log = tempfile.TemporaryFile()
    proc = subprocess.Popen(argv, stdout=log, stderr=log)
    try:
        url = f"http://127.0.0.1:{port}"
        for _ in range(240):
            if proc.poll() is not None:
                log.seek(0)
                record_judge.fail("llama-server stopped: " + log.read().decode(errors="replace")[-400:])
            try:
                record_judge.get_json(f"{url}/health", 1)
                break
            except OSError:
                time.sleep(0.5)
        else:
            record_judge.fail("llama-server does not answer /health")
        rows = rows_of(url, args.eval_dir, args.every)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    summary(rows)


if __name__ == "__main__":
    main()
