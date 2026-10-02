"""Check dialogue files of the acting model's training data (docs/acting-model-training.md): each line one
conversation, each message's beats one per sentence as the actor splits it (acting.sentences_of), labels from the
model's vocabulary.

usage: .venv/bin/python training/validate.py training/data/dialogues/*.jsonl
Prints each problem (file:line id message: what) and a count per file; exits 1 if there is any.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import acting  # noqa: E402
import chat_classify as cc  # noqa: E402

FEELS, CUES, REACTIONS = set(cc.FEELS), set(cc.CUES), set(cc.EMOTIONS)


def problems_of(conv):
    """[str] of what is wrong with a conversation ({"id", "genre", "messages"})."""
    out = []
    if not isinstance(conv.get("id"), str) or not conv.get("messages"):
        return ["needs an id and messages"]
    for i, m in enumerate(conv["messages"], 1):
        where = f"message {i}"
        if m.get("who") not in ("A", "B"):
            out.append(f"{where}: who must be A or B")
        text = m.get("text", "")
        sentences = acting.sentences_of(text)
        beats = m.get("beats") or []
        if len(beats) != len(sentences):
            out.append(f"{where}: {len(beats)} beats for {len(sentences)} sentences {sentences}")
        for k, b in enumerate(beats, 1):
            if "face" in b:  # the face-and-act form (the second labeling: training/data/dialogues_relabel)
                if b["face"] not in cc.FACES or b.get("act", "none") not in cc.ACTS or b.get("lv") not in (1, 2, 3) \
                        or not isinstance(b.get("hold", False), bool):
                    out.append(f"{where} beat {k}: {b} (face one of {cc.FACES}, act one of {cc.ACTS}, lv 1-3, hold)")
                continue
            if b.get("feel") not in FEELS:
                out.append(f"{where} beat {k}: feel {b.get('feel')!r} not one of the 28")
            if b.get("lv") not in (1, 2, 3):
                out.append(f"{where} beat {k}: lv must be 1, 2 or 3")
            if b.get("cue") not in CUES:
                out.append(f"{where} beat {k}: cue {b.get('cue')!r} not one of {sorted(CUES)}")
        hidden = m.get("hidden") or {"feel": "none", "n": 0}
        if hidden.get("feel") != "none" and (hidden.get("feel") not in FEELS | set(cc.FACES) or not 1 <= hidden.get("n", 0) <= len(sentences)):
            out.append(f"{where}: hidden {hidden} (feel one of the 28 or none, n a sentence 1..{len(sentences)})")
        if m.get("reaction", "none") not in REACTIONS or m.get("rlv", 0) not in (0, 1, 2, 3):
            out.append(f"{where}: reaction {m.get('reaction')!r} / rlv {m.get('rlv')!r}")
    return out


def main(paths):
    bad = 0
    for path in paths:
        count, convs = 0, 0
        for n, line in enumerate(Path(path).read_text().splitlines(), 1):
            if not line.strip():
                continue
            convs += 1
            try:
                conv = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"{path}:{n}: not JSON ({e})")
                count += 1
                continue
            for p in problems_of(conv):
                print(f"{path}:{n} {conv.get('id')} {p}")
                count += 1
        print(f"{path}: {convs} conversations, {count} problems")
        bad += count
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
