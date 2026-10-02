"""The v1 classifier's training set (ondevice-model-test lora/data/unified_trainset.jsonl: one label a message,
{"text", "emotion", "intensity", "motion", "category", "severity", "lang"}) in the v2 model's form: each sentence
the face the chat gives the v1 label (chat_classify.to_line: the motion's expression, the emotion's), the gesture
cues it had (wave, wink, the dizzy's stagger), its reaction and its filter labels as they were. No context: they
are messages alone. They carry what the dialogues do not: the filter (profanity, hate, sexual), English and Japanese.

usage: .venv/bin/python training/convert_v1.py [--src <unified_trainset.jsonl>] -> build/training/v1_unified.jsonl
(under build/: made again from the v1 set, and the filter's rows are profanity)
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import acting  # noqa: E402
import chat_classify as cc  # noqa: E402

ONDEVICE = Path(os.environ.get("ONDEVICE_DIR", Path.home() / "Worksapce/Python/ondevice-model-test"))
SRC = ONDEVICE / "lora/data/unified_trainset.jsonl"
OUT = ROOT / "build/training/v1_unified.jsonl"
CUES = {"wave": ("wave", 0), "wink": ("wink", -1), "dizzy": ("stagger", 0)}  # motion -> (cue, the sentence it goes on)


def lv_of(intensity):
    return 1 if intensity < 0.55 else 2 if intensity < 0.85 else 3


def convert(row):
    """The v2 example of a v1 row, or None if it has no sentence to act."""
    sentences = acting.sentences_of(row["text"])
    if not sentences:
        return None
    label = {"source": "model", "format": "v1", **{k: row[k] for k in ("emotion", "intensity", "motion")},
             "category": "none", "severity": 0}  # (the filter aside: a blocked line has no face)
    line = cc.to_line("me", row["text"], label)
    mix = acting.as_mix(line["emotion"])
    feel = max(mix, key=mix.get)
    beats = [{"feel": feel, "lv": lv_of(line["intensity"]), "cue": "none"} for _ in sentences]
    if row["motion"] in CUES:
        cue, at = CUES[row["motion"]]
        beats[at]["cue"] = cue
    reaction = row["emotion"] if row["emotion"] in cc.EMOTIONS else "none"
    return {"source": "v1", "lang": row.get("lang", "ko"), "text": row["text"], "context": [], "beats": beats,
            "hidden": {"feel": "none", "n": 0}, "reaction": reaction,
            "rlv": int(row.get("intensity", 0)) if reaction != "none" else 0,
            "category": row.get("category", "none"), "severity": int(row.get("severity", 0))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(SRC))
    args = ap.parse_args()
    rows = [json.loads(line) for line in Path(args.src).read_text().splitlines() if line.strip()]
    out = [ex for ex in map(convert, rows) if ex]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(ex, ensure_ascii=False) + "\n" for ex in out))
    print(f"{len(rows)} rows -> {len(out)} examples: {OUT}")


if __name__ == "__main__":
    main()
