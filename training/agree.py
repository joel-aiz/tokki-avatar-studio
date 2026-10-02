"""How far a second labeling in the face-and-act form (training/data/dialogues_relabel) agrees with the first
(training/data/dialogues: the 28 feels, each a face and an act: acting.SPLIT), file by file and where they differ.

usage: .venv/bin/python training/agree.py [name ...]   (the files both have; default all of dialogues_relabel)
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import acting  # noqa: E402

FIRST, SECOND = ROOT / "training/data/dialogues", ROOT / "training/data/dialogues_relabel"
FACES = json.loads((ROOT / "training/data/face_distance.json").read_text())


def pair(b):
    """(face, act, lv, hold) of a labeled beat in either form."""
    face, act = (b["face"], b.get("act", "none")) if "face" in b else acting.SPLIT[b["feel"]]
    return face, act, b["lv"], bool(b.get("hold"))


def rows(name):
    """[(sentence, first beat, second beat)] of a file both labelings have."""
    load = lambda d: {c["id"]: c for c in map(json.loads, filter(str.strip, (d / f"{name}.jsonl").read_text().splitlines()))}  # noqa: E731
    first, second = load(FIRST), load(SECOND)
    out = []
    for cid, conv in first.items():
        for m, n in zip(conv["messages"], second[cid]["messages"]):
            out += list(zip(acting.sentences_of(m["text"]), m["beats"], n["beats"]))
    return out


def looks_alike(a, b):
    """Do two faces look alike on the avatar (their difference under the larger of their own lv 1 to lv 2 steps)?"""
    fa, fb = (acting.JOIN[f, "none"] for f in (a, b))
    if fa == fb:
        return True
    d = FACES["pairs"].get(f"{fa}|{fb}", FACES["pairs"].get(f"{fb}|{fa}", 1.0))
    return d <= max(FACES["steps"].get(fa, 0), FACES["steps"].get(fb, 0))


def main(names):
    names = names or sorted(p.stem for p in SECOND.glob("*.jsonl"))
    total = Counter()
    for name in names:
        got = rows(name)
        c = Counter()
        differ = Counter()
        for _, a, b in got:
            (fa, aa, la, _), (fb, ab, lb, hb) = pair(a), pair(b)
            c["n"] += 1
            c["face"] += fa == fb
            c["act"] += aa == ab
            c["both"] += (fa, aa) == (fb, ab)
            c["alike"] += looks_alike(fa, fb)
            c["lv"] += la == lb
            c["hold"] += hb
            c["new"] += fb in ("firm", "resigned") or ab == "plead"
            if fa != fb:
                differ[f"{fa}->{fb}"] += 1
        total.update(c)
        print(f"{name}: {c['n']} sentences, face {c['face'] / c['n']:.0%}, act {c['act'] / c['n']:.0%}, both "
              f"{c['both'] / c['n']:.0%}, faces alike {c['alike'] / c['n']:.0%}, lv {c['lv'] / c['n']:.0%}; second: hold "
              f"{c['hold']}, firm/resigned/plead {c['new']}")
        print("  faces that differ:", ", ".join(f"{k} {v}" for k, v in differ.most_common(12)))
    if len(names) > 1:
        n = total["n"]
        print(f"all: {n} sentences, face {total['face'] / n:.0%}, act {total['act'] / n:.0%}, both {total['both'] / n:.0%}, "
              f"faces alike {total['alike'] / n:.0%}")


if __name__ == "__main__":
    main(sys.argv[1:])
