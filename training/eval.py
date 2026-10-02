"""Evaluate an acting model (format v2) served by llama-server, and how far the labels themselves agree.

The reference: the evaluation conversations (training/data/eval/*.jsonl, never trained on: drama, daily, news,
questions and the tenth of the first dialogues held out, heldout.jsonl). Each message is asked as the studio asks it, with the messages before
it (chat_classify.v2_content). A second labeling of the same conversations, made blind to the first
(training/data/eval_relabel/*.jsonl, training/relabel.py), says how far two labelers agree: the ceiling a model can
be measured against.

Each sentence's feel is scored three ways:
  exact        the same feel
  near         a feel the actor eases between (acting.close) or its milder face (acting.LADDER)
  looks right  a face that differs less from the reference's than the reference's own face does from lv 1 to lv 2
               (training/data/face_distance.json; at least the median of those steps): what a viewer sees

usage: .venv/bin/python training/eval.py [--url http://127.0.0.1:8093] [--format v3] [--preds build/training/preds_<name>.json]
                                           [--samples] [--out build/training/eval_<name>.json]
  --url asks the model and keeps its answers in --preds; without --url the answers kept there are scored again.
"""
import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "training"))

import acting  # noqa: E402
import build_data as build  # noqa: E402
import chat_classify as cc  # noqa: E402

PLAIN = {"calm", "neutral"}
# what the chat is judged by first: everyday talk (the daily set), then the sets like it (questions, the held-out
# dialogues of friends, comfort, family and work); drama is not the measure (docs/acting-model-training.md)
EVERYDAY = ("daily", "questions", "heldout")
FACES = json.loads((ROOT / "training/data/face_distance.json").read_text())
STEP_FLOOR = float(np.median(list(FACES["steps"].values())))


DIRS = {"evals": build.EVALS, "relabels": ROOT / "training/data/eval_relabel"}  # (--evals, --relabels: another
# set, as the other languages' training/data/eval_lang and eval_lang_relabel)


def conversations():
    """{id: conversation} of the reference (training/data/eval), each with its "part" (the file it is in)."""
    out = {}
    for path in sorted(Path(DIRS["evals"]).glob("*.jsonl")):
        for line in path.read_text().splitlines():
            if line.strip():
                conv = json.loads(line)
                out[conv["id"]] = {**conv, "part": path.stem}
    return out


def relabeled():
    out = {}
    for path in sorted(Path(DIRS["relabels"]).glob("*.jsonl")):
        for line in path.read_text().splitlines():
            if line.strip():
                conv = json.loads(line)
                out[conv["id"]] = conv
    return out


def name_of(b):
    """A labeled or answered beat's name to compare: its feel, or in the face-and-act form the emotion its face and
    act are (acting.JOIN), else "<face>+<act>" (a pair with no name of its own)."""
    if "face" not in b:
        return b["feel"]
    pair = (b["face"], b.get("act", "none"))
    return cc.JOIN.get(pair) or (b["face"] if pair[1] == "none" else f"{pair[0]}+{pair[1]}")


def face_of(name):
    """The emotion of a name's face alone (the look compared: face_distance)."""
    return cc.JOIN[name.split("+")[0], "none"] if "+" in name else name


def pair_of(b):
    return (b["face"], b.get("act", "none")) if "face" in b else cc.SPLIT[b["feel"]]


def near(a, b):
    a, b = (a, b) if a == b else (face_of(a), face_of(b))
    return a == b or acting.close(a, b) or acting.LADDER.get(a) == b or acting.LADDER.get(b) == a


def face_diff(a, b):
    return 0.0 if a == b else FACES["pairs"].get(f"{a}|{b}", FACES["pairs"].get(f"{b}|{a}", 1.0))


def looks_right(pred, ref):
    pred, ref = face_of(pred), face_of(ref)
    return face_diff(pred, ref) <= max(FACES["steps"][ref], STEP_FLOOR)


CONTEXT = [cc.CONTEXT_MAX]  # messages before each the model is shown (--context: 0 measures what they are worth)


def messages_of(conv):
    """[(message key, content, sentence count, message)] of a conversation, as the studio asks each."""
    out, said = [], []
    for k, m in enumerate(conv["messages"]):
        sentences = acting.sentences_of(m["text"])[:cc.MAX_BEATS]
        before = [(w == m["who"], t) for w, t in said][-CONTEXT[0]:] if CONTEXT[0] else []
        out.append((f"{conv['id']}/{k}", cc.v2_content(sentences, before), len(sentences), m))
        said.append((m["who"], m["text"]))
    return out


def ask_all(url, convs, preds, fmt="v2"):
    """The model's feels and cues for every message not kept yet: {key: [{"feel", "cue"}] by sentence}."""
    t0, asked = time.time(), 0
    for conv in convs.values():
        for key, content, count, _ in messages_of(conv):
            if key in preds:
                continue
            beats = {b["n"]: b for b in (cc.ask_labels(url, content, count, fmt) or {"beats": []})["beats"]}
            preds[key] = [{"feel": beats.get(n, {}).get("feel", "calm"), "cue": beats.get(n, {}).get("cue", "none"),
                           **{k: beats[n][k] for k in ("face", "act", "fp", "lv", "hold") if n in beats and k in beats[n]}}
                          for n in range(1, count + 1)]
            asked += 1
    return round(1000 * (time.time() - t0) / max(asked, 1))


def score(pairs):
    """Scores of [(predicted feel, reference feel)] and of the cues [(predicted, reference)] alike."""
    n = len(pairs)
    return {"sentences": n,
            "exact": round(sum(p == r for p, r in pairs) / n, 3),
            "near": round(sum(near(p, r) for p, r in pairs) / n, 3),
            "looks_right": round(sum(looks_right(p, r) for p, r in pairs) / n, 3),
            "felt_kept": round(sum(p not in PLAIN for p, r in pairs if r not in PLAIN)
                               / max(1, sum(r not in PLAIN for _, r in pairs)), 3)}


def report(convs, preds, second):
    model_ref, model_second, labelers, cues = [], [], [], []
    held = [0, 0, 0]  # hold: said by both, by the model, by the reference
    axes, sure = [0, 0, 0], []  # v4: the face right, the act right, of how many; (the label's probability, right?)
    per_feel = defaultdict(lambda: [0, 0])
    confusion = Counter()
    either = [0, 0]
    for cid, conv in convs.items():
        other = second.get(cid)
        for k, (key, _, count, m) in enumerate(messages_of(conv)):
            got = preds.get(key)
            ref = [name_of(b) for b in m["beats"][:count]]
            alt = [name_of(b) for b in other["messages"][k]["beats"][:count]] if other else None
            if alt:
                labelers += list(zip(alt, ref))
            if not got:
                continue
            for i, r in enumerate(ref):
                p = name_of(got[i])
                model_ref.append((p, r))
                held[0] += bool(got[i].get("hold")) and bool(m["beats"][i].get("hold"))
                held[1] += bool(got[i].get("hold"))
                held[2] += bool(m["beats"][i].get("hold"))
                per_feel[r][0] += p == r
                per_feel[r][1] += 1
                if p != r:
                    confusion[(r, p)] += 1
                cues.append((got[i]["cue"], m["beats"][i].get("cue", "none")))
                if "face" in got[i]:
                    face, act = pair_of(m["beats"][i])
                    axes[0] += got[i]["face"] == face
                    axes[1] += got[i]["act"] == act
                    axes[2] += 1
                    if "fp" in got[i]:
                        sure.append((got[i]["fp"], looks_right(p, r)))
                if alt:
                    model_second.append((p, alt[i]))
                    either[0] += p in (r, alt[i])
                    either[1] += 1
    out = {"conversations": len(convs)}
    if model_ref:
        hit = sum(p == r and r != "none" for p, r in cues)
        out["model"] = {**score(model_ref),
                        "cue_precision": round(hit / max(1, sum(p != "none" for p, _ in cues)), 3),
                        "cue_recall": round(hit / max(1, sum(r != "none" for _, r in cues)), 3)}
        if held[2]:
            out["model"]["hold_precision"] = round(held[0] / max(1, held[1]), 3)
            out["model"]["hold_recall"] = round(held[0] / held[2], 3)
        if axes[2]:
            out["model"]["face_exact"], out["model"]["act_exact"] = (round(a / axes[2], 3) for a in axes[:2])
        if sure:  # how right the faces look by how sure the model was: where to wear a face mildly (FACE_MIN_P)
            out["by_sureness"] = {f"<{hi}": f"{sum(ok for p, ok in rows)}/{len(rows)} {sum(ok for p, ok in rows) / len(rows):.0%}"
                                  for lo, hi in ((0, 0.4), (0.4, 0.5), (0.5, 0.6), (0.6, 0.8), (0.8, 1.01))
                                  for rows in [[x for x in sure if lo <= x[0] < hi]] if rows}
        out["per_feel"] = {f: f"{a}/{n} {a / n:.0%}" for f, (a, n) in sorted(per_feel.items(), key=lambda kv: -kv[1][1])}
        out["confusions"] = [f"{r}->{p} {k}" for (r, p), k in confusion.most_common(20)]
    if labelers:
        out["labelers"] = score(labelers)  # the second labeling against the first: the ceiling
        if model_second:
            out["model_vs_second"] = score(model_second)
            out["model_either"] = round(either[0] / either[1], 3)  # the model agrees with one labeler or the other
    return out


def samples(url, fmt="v2"):
    d = json.loads((ROOT / "catalog/chat_samples.json").read_text())
    items = d if isinstance(d, list) else d["samples"]
    out, plain = [], [0, 0]
    for s in items:
        said = []
        for m in s["messages"]:
            sentences = acting.sentences_of(m["text"])[:cc.MAX_BEATS]
            got = cc.ask_labels(url, cc.v2_content(sentences, [(w == m["who"], t) for w, t in said]), len(sentences), fmt)
            beats = (got or {"beats": []})["beats"]
            plain[0] += sum(b["feel"] in PLAIN for b in beats)
            plain[1] += len(beats)
            out.append({"sample": s["id"], "who": m["who"], "text": m["text"],
                        "beats": [f"{b['feel']}{b['lv']}" + (f" {b['cue']}" if b["cue"] != "none" else "") for b in beats]})
            said.append((m["who"], m["text"]))
    return {"calm_share": round(plain[0] / max(plain[1], 1), 3), "messages": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    ap.add_argument("--preds")
    ap.add_argument("--samples", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--format", default="v2", choices=["v2", "v3", "v4"], help="the model's answer: v2 JSON, v3 lines, v4 face and act lines")
    ap.add_argument("--context", type=int, default=cc.CONTEXT_MAX, help="messages before each shown (0: none)")
    ap.add_argument("--evals", help="the reference conversations' folder (default training/data/eval)")
    ap.add_argument("--relabels", help="their second labeling's folder (default training/data/eval_relabel)")
    args = ap.parse_args()
    CONTEXT[0] = args.context
    DIRS.update({k: ROOT / v for k, v in (("evals", args.evals), ("relabels", args.relabels)) if v})
    convs = conversations()
    preds_path = Path(args.preds) if args.preds else None
    preds = json.loads(preds_path.read_text()) if preds_path and preds_path.exists() else {}
    ms = None
    if args.url:
        ms = ask_all(args.url, convs, preds, args.format)
        if preds_path:
            preds_path.write_text(json.dumps(preds, ensure_ascii=False))
    second = relabeled()
    langs = ("en", "ja")  # (the other languages' parts: scored apart, not in the whole)
    korean = {c: v for c, v in convs.items() if v["part"] not in langs} or convs
    out = {"daily": report({c: v for c, v in convs.items() if v["part"] == "daily"}, preds, second),
           "everyday": report({c: v for c, v in convs.items() if v["part"] in EVERYDAY}, preds, second),
           **report(korean, preds, second)}
    for part in sorted({v["part"] for v in convs.values()} & set(langs)):
        out[part] = report({c: v for c, v in convs.items() if v["part"] == part}, preds, second)
    out["by_part"] = {part: report({c: v for c, v in convs.items() if v["part"] == part}, preds, second)["model"]["exact"]
                      for part in sorted({v["part"] for v in convs.values()}) if preds}
    for k in out:  # (the parts' headlines: the model's and the labelers' scores)
        if isinstance(out[k], dict) and "conversations" in out[k] and k in ("daily", "everyday", "en", "ja"):
            out[k] = {kk: out[k][kk] for kk in ("model", "labelers", "confusions", "by_sureness") if kk in out[k]}
    if ms is not None:
        out["ms_per_message"] = ms
    if args.samples and args.url:
        out["samples"] = samples(args.url, args.format)
    print(json.dumps({k: v for k, v in out.items() if k != "samples"} | (
        {"samples_calm_share": out["samples"]["calm_share"]} if "samples" in out else {}), ensure_ascii=False, indent=1))
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
