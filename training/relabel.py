"""The evaluation conversations without their labels, for a second labeler to label blind (training/eval.py measures how
far the two agree: the ceiling a model is measured against).

usage: .venv/bin/python training/relabel.py [training/data/eval_lang] -> build/training/relabel/<part>.jsonl
  each line {"id", "genre", "messages": [{"who", "text", "sentences": [...]}]}: the sentences as the actor splits them,
  one beat each to label. The second labels go to training/data/eval_relabel/<part>.jsonl, in the dialogues' form
  (docs/acting-model-training.md), checked with training/validate.py.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "training"))

import acting  # noqa: E402
import eval as evaluation  # noqa: E402

OUT = ROOT / "build/training/relabel"


def stripped(conv):
    return {"id": conv["id"], "genre": conv["genre"],
            "messages": [{"who": m["who"], "text": m["text"], "sentences": acting.sentences_of(m["text"])}
                         for m in conv["messages"]]}


def main():
    if len(sys.argv) > 1:  # another set's folder (training/data/eval_lang)
        evaluation.DIRS["evals"] = ROOT / sys.argv[1]
    convs = evaluation.conversations()
    parts = {}
    for conv in convs.values():
        parts.setdefault(conv["part"], []).append(stripped(conv))
    OUT.mkdir(parents=True, exist_ok=True)
    for part, rows in parts.items():
        (OUT / f"{part}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        print(f"{part}: {len(rows)} conversations, {sum(len(m['sentences']) for r in rows for m in r['messages'])} sentences")


if __name__ == "__main__":
    main()
