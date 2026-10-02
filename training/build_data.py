"""The acting model's training and evaluation examples (docs/acting-model-training.md): each message of the dialogues
(training/data/dialogues/*.jsonl) with the messages before it, some sentences as a streamed message asks them
(chat_classify.classify_sentence), and a part of the v1 set in the v2 form (build/training/v1_unified.jsonl: the
filter, English and Japanese). The evaluation conversations (training/data/eval/*.jsonl) are the eval examples the
training keeps its best epoch by; a dialogue that says a line of theirs (10 characters or more) is left out.

usage: .venv/bin/python training/build_data.py [--out build/training/<name>] [--no-v1] [--format v3]
  -> <out>/{train,eval}.jsonl ({"messages": [system, user, assistant]})
"""
import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import acting  # noqa: E402
import chat_classify as cc  # noqa: E402

DIALOGUES = ROOT / "training/data/dialogues"
EVALS = ROOT / "training/data/eval"
V1 = ROOT / "build/training/v1_unified.jsonl"
OUT = ROOT / "build/training"
EVAL_SHARE = 0.1      # of the conversations first held out (by id): now training/data/eval/heldout.jsonl
STREAMED = 0.25       # of the messages of 2+ sentences also asked one sentence at a time
V1_CALM = 0.15        # of the v1 messages with no feeling (all calm) kept: the v1 set is mostly calm, the dialogues' point
V1_SEED = 7


def held_out(conv_id):
    return int(hashlib.sha1(conv_id.encode()).hexdigest()[:8], 16) % 1000 < EVAL_SHARE * 1000


def target(beats, hidden=None, reaction="none", rlv=0, category="none", severity=0, first=1):
    """The model's answer (chat_classify.RESPONSE_FORMAT_V2, its keys in the schema's order)."""
    hidden = hidden or {"feel": "none", "n": 0}
    return {"beats": [{"n": n, "feel": b.get("feel") or cc.JOIN.get((b["face"], b.get("act", "none")), b["face"]),
                       "lv": b["lv"], "cue": b.get("cue", "none"),  # (the face-and-act form: said as it is in v4)
                       **{k: b[k] for k in ("face", "act", "hold") if k in b}} for n, b in enumerate(beats, first)],
            "hidden": {"feel": hidden["feel"], "n": hidden["n"] if hidden["feel"] != "none" else 0},
            "reaction": reaction, "rlv": rlv if reaction != "none" else 0, "category": category, "severity": severity}


def example(content, answer):
    return {"messages": [{"role": "system", "content": cc.PROMPT_V2}, {"role": "user", "content": content},
                         {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)}]}


def as_format(row, fmt):
    """An example in the answer format asked (v2: as made; v3: the same labels in lines, chat_classify.v3_text; v4: a
    face and an act a line, chat_classify.v4_text)."""
    if fmt == "v2":
        return row
    system, user, answer = row["messages"]
    if fmt == "v4":  # (a streamed message's sentences before: labeled in v4 words too)
        said = re.sub(r"→ (\w+) (\d)$", lambda m: "→ " + cc.v4_label(m[1], m[2]), user["content"], flags=re.M)
        return {"messages": [{**system, "content": cc.PROMPT_V4}, {**user, "content": said},
                             {**answer, "content": cc.v4_text(json.loads(answer["content"]))}]}
    return {"messages": [{**system, "content": cc.PROMPT_V3}, user,
                         {**answer, "content": cc.v3_text(json.loads(answer["content"]))}]}


def of_conversation(conv, rng):
    """[example] of a conversation: each message with the ones before it; some also sentence by sentence."""
    out, said = [], []
    for m in conv["messages"]:
        sentences = acting.sentences_of(m["text"])[:cc.MAX_BEATS]
        beats = m["beats"][:cc.MAX_BEATS]
        context = [(who == m["who"], text) for who, text in said]
        out.append(example(cc.v2_content(sentences, context),
                           target(beats, m.get("hidden"), m.get("reaction", "none"), m.get("rlv", 0))))
        if len(sentences) > 1 and rng.random() < STREAMED:  # a streamed message: one sentence, the ones before labeled
            n = rng.randrange(2, len(sentences) + 1)
            before = "\n".join(f"앞: {k}: {s} → " + (cc.beat_label(b) if "face" in b else f"{b['feel']} {b['lv']}")
                               for k, (s, b) in enumerate(zip(sentences[:n - 1], beats), 1))
            out.append(example(f"{before}\n이번: {n}: {sentences[n - 1]}",
                               target([beats[n - 1]], None, m.get("reaction", "none"), m.get("rlv", 0), first=n)))
        said.append((m["who"], m["text"]))
    return out


def of_v1(ex):
    return example(cc.v2_content(acting.sentences_of(ex["text"])[:cc.MAX_BEATS]),
                   target(ex["beats"][:cc.MAX_BEATS], ex["hidden"], ex["reaction"], ex["rlv"], ex["category"],
                          ex["severity"]))


def load(folder):
    return [json.loads(line) for path in sorted(folder.glob("*.jsonl")) for line in path.read_text().splitlines()
            if line.strip()]


def said(text):
    return " ".join(text.split())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--no-v1", action="store_true", help="the dialogues alone")
    ap.add_argument("--format", default="v2", choices=["v2", "v3", "v4"], help="the answer: v2 JSON, v3 lines, v4 face and act lines")
    ap.add_argument("--dialogues", nargs="+", help="the dialogues' folders (default training/data/dialogues); the "
                    "second labeling in the face-and-act form: training/data/dialogues_relabel training/data/dialogues_lang")
    ap.add_argument("--evals", help="the evaluation conversations' folder (default training/data/eval; in the "
                    "face-and-act form: training/data/eval_v4)")
    args = ap.parse_args()
    out = Path(args.out)
    rng = random.Random(V1_SEED)
    evaluation = load(ROOT / args.evals if args.evals else EVALS)
    lines = {said(m["text"]) for conv in evaluation for m in conv["messages"] if len(said(m["text"])) >= 10}
    convs = [c for d in (args.dialogues or [DIALOGUES]) for c in load(ROOT / d)]
    kept_convs = [c for c in convs if not any(said(m["text"]) in lines for m in c["messages"])]
    train, feels = [], Counter()
    for conv in kept_convs:
        train.extend(of_conversation(conv, rng))
        feels.update(b.get("feel") or b["face"] for m in conv["messages"] for b in m["beats"])
    evals = [r for conv in evaluation for r in of_conversation(conv, random.Random(0))
             if not r["messages"][1]["content"].startswith("앞: ")]  # (whole messages: as the studio asks)
    v1 = [json.loads(line) for line in V1.read_text().splitlines()] if V1.exists() and not args.no_v1 else []
    kept = [ex for ex in v1 if ex["category"] != "none" or any(b["feel"] != "calm" for b in ex["beats"])
            or rng.random() < V1_CALM]
    train += [of_v1(ex) for ex in kept]
    rng.shuffle(train)
    train, evals = [as_format(r, args.format) for r in train], [as_format(r, args.format) for r in evals]
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train", train), ("eval", evals)):
        (out / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"{len(kept_convs)}/{len(convs)} conversations (left out for saying an evaluation line: "
          f"{len(convs) - len(kept_convs)}), {sum(feels.values())} sentences, v1 {len(kept)}/{len(v1)} kept")
    print(f"train {len(train)}, eval {len(evals)} -> {out}")
    print("dialogue feels (train):", ", ".join(f"{k} {v}" for k, v in feels.most_common()))


if __name__ == "__main__":
    main()
