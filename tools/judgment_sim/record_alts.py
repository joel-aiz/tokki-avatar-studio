"""Ask the v5 model every message of the evaluation set as the studio asks it (eval.py's messages_of), with
top_logprobs, and keep the whole logprobs content: {key: {"text": answer, "tokens": [{"token", "logprob",
"top": [[token, logprob], ...]}]}} -> alts.json. Resumes from what is kept."""
import json, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, '/Users/joel/Workspace/projects/tokki-models/acting/contract')
import contract as cc

URL = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8093'
EVALS = Path('/Users/joel/Workspace/projects/tokki-models/acting/data/eval_v4')
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else 'build/judgment_alts.json')
TOP = 10


def messages_of(conv):
    out, said = [], []
    for k, m in enumerate(conv['messages']):
        sentences = cc.sentences_of(m['text'])[:cc.MAX_BEATS]
        before = [(w == m['who'], t) for w, t in said][-cc.CONTEXT_MAX:]
        out.append((f"{conv['id']}/{k}", cc.v2_content(sentences, before), len(sentences)))
        said.append((m['who'], m['text']))
    return out


def ask(content, count):
    request = {"temperature": 0, "max_tokens": 12 + 8 * count, "grammar": cc.v4_grammar(count), "logprobs": True,
               "top_logprobs": TOP,
               "messages": [{"role": "system", "content": cc.PROMPT_V4}, {"role": "user", "content": content}]}
    req = urllib.request.Request(f"{URL}/v1/chat/completions", data=json.dumps(request).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        choice = json.loads(r.read())["choices"][0]
    toks = (choice.get("logprobs") or {}).get("content") or []
    return {"text": choice["message"]["content"] or "",
            "tokens": [{"token": t["token"], "logprob": t["logprob"],
                        "top": [[x["token"], x["logprob"]] for x in t.get("top_logprobs", [])]} for t in toks]}


kept = json.loads(OUT.read_text()) if OUT.exists() else {}
t0, n = time.time(), 0
for path in sorted(EVALS.glob('*.jsonl')):
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        conv = json.loads(line)
        for key, content, count in messages_of(conv):
            if key in kept or count == 0:
                continue
            kept[key] = ask(content, count)
            n += 1
            if n % 100 == 0:
                OUT.write_text(json.dumps(kept, ensure_ascii=False))
                print(n, f"{(time.time() - t0) / n * 1000:.0f} ms/msg", flush=True)
OUT.write_text(json.dumps(kept, ensure_ascii=False))
print('done', len(kept), 'messages', f"{time.time() - t0:.0f}s")
