"""The v1 classifier's training set (ondevice-model-test lora/data/unified_trainset.jsonl: one label a message,
{"text", "emotion", "intensity", "motion", "category", "severity", "lang"}) in the v2 model's form: each sentence
the face the chat gave the v1 label when the studio still asked the v1 classifier (face_of: the motion's
expression, the emotion's), the gesture cues it had (wave, wink, the dizzy's stagger), its reaction and its filter labels as they were. No context: they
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

MODEL_PATH = Path(os.environ.get("MODEL_PATH") or ROOT.parent / "tokki_models")  # (once ondevice-model-test)
SRC = MODEL_PATH / "lora/data/unified_trainset.jsonl"
OUT = ROOT / "build/training/v1_unified.jsonl"
CUES = {"wave": ("wave", 0), "wink": ("wink", -1), "dizzy": ("stagger", 0)}  # motion -> (cue, the sentence it goes on)

# How the studio acted a v1 label (chat_classify before the v1 classifier was taken out), kept for its training set:
# motion -> the actor's expression
MOTION_ACTS = {"laugh": "laugh", "angry": "angry", "cry": "sad", "wink": "tease", "wave": "joy", "tired": "tired",
               "nervous": "worry", "scared": "fear", "surprised": "surprise", "thinking": "think", "shy": "shy",
               "in_love": "love", "bored": "bored", "dizzy": "dizzy"}
# emotion -> the speaker's expression when the motion is none
EMOTION_ACTS = {"love": "love", "like": "calm", "joy": "joy", "surprise": "surprise", "skull": "laugh",
                "anger": "angry", "sadness": "sad"}
LEVELS = {0: 0.7, 1: 0.4, 2: 0.7, 3: 1.0}  # intensity 0-3 -> the actor's 0..1 (0: no emotion, a motion's own)
MOTION_LEVELS = {"wave": 0.6}  # a motion's own intensity where not LEVELS[0]: a greeting is glad, not beaming
PLAIN_LEVEL = 0.4  # no feeling and no motion
MOTION_SHARE = 0.7  # the motion's share of the face when the emotion says another feeling


def lv_of(intensity):
    return 1 if intensity < 0.55 else 2 if intensity < 0.85 else 3


def face_of(text, emotion, intensity, motion):
    """(the expression or a mix {expression: weight}, the intensity 0..1) the studio gave a v1 label."""
    own = MOTION_LEVELS.get(motion, LEVELS[0])
    level = LEVELS.get(intensity, 0.7) if emotion != "none" else own
    act, felt = MOTION_ACTS.get(motion), EMOTION_ACTS.get(emotion)
    if act and felt and felt != act:  # (a mild feeling does not weaken the motion, a strong one makes it strong)
        return {act: MOTION_SHARE, felt: round(1 - MOTION_SHARE, 2)}, max(level, own)
    if act or felt:
        return act or felt, level
    return ("curious" if text.rstrip().endswith("?") else "calm"), PLAIN_LEVEL


def convert(row):
    """The v2 example of a v1 row, or None if it has no sentence to act."""
    sentences = acting.sentences_of(row["text"])
    if not sentences:
        return None
    face, level = face_of(row["text"], row["emotion"], row["intensity"], row["motion"])  # (a blocked line too)
    mix = acting.as_mix(face)
    feel = max(mix, key=mix.get)
    beats = [{"feel": feel, "lv": lv_of(level), "cue": "none"} for _ in sentences]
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
