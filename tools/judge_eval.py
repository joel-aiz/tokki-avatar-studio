"""Measures how lines are judged and acted: the acting model (or the word rules) and the actor together, as the chat and
the 액팅 tab do (chat_classify.classify_message, then acting.perform). docs/acting-judgment.md has the results.

Three sets:
- interjections (catalog/judge_eval/interjections.jsonl): one line each, said alone. The faces that fit it
  ("ok_faces"), the acts when they matter ("ok_acts"), whether a big body motion is too much ("body": "no_big"), the
  face it is to have once the actor has it ("want_face"), and the spellings no list was written from ("held_out")
- context (catalog/judge_eval/context.jsonl, made once by make-context): lines whose feeling is plain (the two
  labelers and the model asked of the line alone agree), each said alone and after other talk: small talk, the
  opposite mood, a jump to another topic, the other saying the same first. The feeling should stay
- real: the evaluation dialogues of tokki-models (acting/data/eval_v4), each message after its own talk, scored
  against the first labeler's faces

usage:
  .venv/bin/python tools/judge_eval.py run --url http://127.0.0.1:8093 --out build/judge_eval/NAME.json
  .venv/bin/python tools/judge_eval.py run --out build/judge_eval/rules.json          (no --url: the word rules)
  .venv/bin/python tools/judge_eval.py make-context --url http://127.0.0.1:8093       (writes context.jsonl)
  .venv/bin/python tools/judge_eval.py compare build/judge_eval/A.json build/judge_eval/B.json
The model server is the studio's (studio.sh): llama-server with the acting model, format from --format (v6).
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import acting  # noqa: E402
import chat_classify as cc  # noqa: E402

SETS = ROOT / "catalog" / "judge_eval"
EVAL_DIR = ROOT.parent / "tokki-models" / "acting" / "data" / "eval_v4"
# body gestures that are big for a line said mildly: the arms thrown up, a hop, a cheer, a fist
BIG = {"surprised", "hop", "celebrate", "angry"}
# the face and gesture pairs people rated awkward (the v6 gesture rating: cue_skip_faces), and the hop (cue_allow)
AWKWARD = {("angry", "angry"), ("love", "chest"), ("firm", "chest")}
POSITIVE = {"joy", "love", "touched", "shy"}
NEGATIVE = {"sad", "worry", "fear", "angry", "sulky", "unamused", "tired", "bored", "resigned", "dizzy"}
# the talk put before a plain line (make-context), by language: [(said by the line's sender?, text)]
TALK = {
    "ko": {"small_talk": [(False, "오늘 점심 뭐 먹었어?"), (True, "그냥 회사 앞에서 김밥 먹었어.")],
           "positive": [(False, "오늘 진짜 고마웠어. 덕분에 너무 행복했어!"), (True, "나도 너랑 있어서 정말 좋았어.")],
           "negative": [(False, "나 오늘 면접 떨어졌어… 너무 속상해."), (True, "에고… 많이 힘들었겠다.")],
           "topic": [(False, "아 맞다, 근데 너 고양이 좋아해?")]},
    "en": {"small_talk": [(False, "what did you have for lunch?"), (True, "just a sandwich at my desk.")],
           "positive": [(False, "thank you so much for today, i had the best time!"), (True, "me too, i loved it.")],
           "negative": [(False, "i didn't get the job... i'm so upset."), (True, "oh no... that must be really hard.")],
           "topic": [(False, "oh wait, do you like cats?")]},
    "ja": {"small_talk": [(False, "お昼なに食べた？"), (True, "会社の前でおにぎり食べたよ。")],
           "positive": [(False, "今日は本当にありがとう！すごく楽しかった！"), (True, "私もすごく楽しかったよ。")],
           "negative": [(False, "面接落ちちゃった…すごく悲しい。"), (True, "そっか…つらかったね。")],
           "topic": [(False, "あ、そういえば猫好き？")]},
}
QUOTA = {"ko": 60, "en": 25, "ja": 25}  # plain lines picked by make-context, by language
SURE = 0.9  # how sure the model asked of the line alone must be for it to be plain


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def near_face(a, b):
    """Two faces the same or near: the actor eases between them (acting.close) or one is the other's milder face
    (acting.LADDER), as the model evaluation's "가까운 표정" (tokki-models acting/scripts/eval.py near)."""
    return a == b or acting.close(a, b) or acting.LADDER.get(a) == b or acting.LADDER.get(b) == a


def lang_of(conv_id):
    return "en" if conv_id.startswith("eval-en-") else "ja" if conv_id.startswith("eval-ja-") else "ko"


def judge(text, context, url, fmt):
    """A line judged and acted: {"source", "label": [beat], "acted": [sentence], "secs"} (secs: the judgement's)."""
    t0 = time.perf_counter()
    label = cc.classify_message(text, url=url, fmt=fmt, context=context)
    secs = time.perf_counter() - t0
    line = {"speaker": "bot", "text": text}
    beats = []
    if label.get("source") == "model":
        got = cc.to_line_v2({"who": "bot", "text": text}, label)
        line.update({k: got[k] for k in ("beats", "hidden") if k in got})
        beats = [{k: b.get(k) for k in ("n", "face", "act", "lv", "fp", "cue", "cue_kept")} for b in label["beats"]]
    perf = acting.perform({"lines": [line]})
    acted = next((l.get("acted") or [] for l in perf.lines if l.get("speaker") == "bot"), [])
    return {"source": label.get("source"), "label": beats, "secs": round(secs, 4),
            "acted": [{k: a.get(k) for k in ("face", "act", "emotion", "intensity", "gesture", "whole", "mark")}
                      for a in acted]}


def first_face(row):
    return row["acted"][0]["face"] if row["acted"] else None


def score_interjections(rows):
    out = {"n": len(rows)}
    for part, picked in (("all", rows), ("listed", [r for r in rows if not r["held_out"]]),
                         ("held_out", [r for r in rows if r["held_out"]])):
        if picked:
            out[f"face_ok_{part}"] = round(sum(r["face_ok"] for r in picked) / len(picked), 3)
    acts = [r for r in rows if r["act_ok"] is not None]
    out["act_ok"] = round(sum(r["act_ok"] for r in acts) / len(acts), 3) if acts else None
    out["big_on_mild"] = sum(r["big_on_mild"] for r in rows)
    wanted = [r for r in rows if r.get("want_face")]
    out["want_face"] = f"{sum(r['want_ok'] for r in wanted)}/{len(wanted)}"
    out["wrong"] = [f"{r['text']}→{first_face(r)}" for r in rows if not r["face_ok"]]
    return out


def run_interjections(url, fmt):
    rows = []
    for item in load_jsonl(SETS / "interjections.jsonl"):
        row = {**item, "held_out": bool(item.get("held_out")), **judge(item["text"], (), url, fmt)}
        face = first_face(row)
        acts = {a["act"] for a in row["acted"]}
        row["face_ok"] = face in item["ok_faces"] or face == item.get("want_face")
        row["want_ok"] = face == item.get("want_face") if item.get("want_face") else None
        row["act_ok"] = bool(acts & set(item["ok_acts"])) if item.get("ok_acts") else None
        row["big_on_mild"] = item["body"] == "no_big" and any(a["gesture"] in BIG for a in row["acted"])
        rows.append(row)
    return rows


def run_context(url, fmt):
    path = SETS / "context.jsonl"
    if not path.exists():
        return []
    rows = []
    for item in load_jsonl(path):
        row = {**item, **judge(item["text"], [tuple(c) for c in item["context"]], url, fmt)}
        face = first_face(row)
        row["near"] = face is not None and near_face(face, item["gold_face"])
        row["exact"] = face == item["gold_face"]
        rows.append(row)
    return rows


def score_context(rows):
    out = {"n": len(rows)}
    for kind in ("none", "small_talk", "opposite", "topic", "echo"):
        picked = [r for r in rows if r["kind"] == kind]
        if picked:
            out[f"flip_{kind}"] = round(1 - sum(r["near"] for r in picked) / len(picked), 3)
    talk = [r for r in rows if r["kind"] != "none"]
    if talk:
        out["flip_after_talk"] = round(1 - sum(r["near"] for r in talk) / len(talk), 3)
    out["flipped"] = [f"{r['kind']}: {r['text'][:24]} {r['gold_face']}→{first_face(r)}" for r in talk if not r["near"]]
    return out


def conversations(eval_dir, every=1):
    convs = []
    for path in sorted(Path(eval_dir).glob("*.jsonl")):
        convs += load_jsonl(path)
    return convs[::every]


def run_real(url, fmt, eval_dir, every=1):
    rows = []
    for conv in conversations(eval_dir, every):
        said = []
        for k, m in enumerate(conv["messages"]):
            context = [(w == m["who"], t) for w, t in said][-cc.CONTEXT_MAX:]
            row = {"id": f"{conv['id']}/{k}", "lang": lang_of(conv["id"]), "text": m["text"],
                   "gold": [b["face"] for b in m["beats"]], **judge(m["text"], context, url, fmt)}
            pairs = list(zip(row["gold"], [a["face"] for a in row["acted"]]))
            row["exact"] = sum(g == f for g, f in pairs)
            row["near"] = sum(f is not None and near_face(f, g) for g, f in pairs)
            row["scored"] = len(pairs)
            rows.append(row)
            said.append((m["who"], m["text"]))
    return rows


def score_real(rows):
    n = sum(r["scored"] for r in rows)
    out = {"messages": len(rows), "sentences": n}
    if n:
        out["exact"] = round(sum(r["exact"] for r in rows) / n, 3)
        out["near"] = round(sum(r["near"] for r in rows) / n, 3)
    for lang in ("ko", "en", "ja"):
        picked = [r for r in rows if r["lang"] == lang]
        m = sum(r["scored"] for r in picked)
        if m:
            out[f"near_{lang}"] = round(sum(r["near"] for r in picked) / m, 3)
    return out


def score_gestures(all_rows):
    awkward, big, hop, total = [], 0, 0, 0
    for r in all_rows:
        for a in r["acted"]:
            if not a["gesture"]:
                continue
            total += 1
            big += a["gesture"] in BIG
            hop += a["gesture"] == "hop"
            if (a["face"], a["gesture"]) in AWKWARD:
                awkward.append(f"{a['face']}+{a['gesture']}: {r['text'][:24]}")
    return {"gestures": total, "big": big, "hop": hop, "awkward": len(awkward), "awkward_lines": awkward[:20]}


def score_secs(all_rows):
    secs = sorted(r["secs"] for r in all_rows if r["source"] == "model")
    if not secs:
        return {}
    return {"mean": round(statistics.mean(secs), 3), "p50": secs[len(secs) // 2], "p90": secs[int(len(secs) * 0.9)]}


def run(args):
    url, fmt = args.url or "", args.format
    rows = {}
    if "interjections" in args.sets:
        rows["interjections"] = run_interjections(url, fmt)
    if "context" in args.sets:
        rows["context"] = run_context(url, fmt)
    if "real" in args.sets:
        rows["real"] = run_real(url, fmt, args.eval_dir, args.every)
    every = [r for part in rows.values() for r in part]
    summary = {"interjections": score_interjections(rows["interjections"]) if "interjections" in rows else None,
               "context": score_context(rows["context"]) if rows.get("context") else None,
               "real": score_real(rows["real"]) if "real" in rows else None,
               "gestures": score_gestures(every), "secs": score_secs(every)}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"meta": {"url": url, "format": fmt, "sets": args.sets, "every": args.every},
                               "summary": summary, "rows": rows}, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def make_context(args):
    """The context set: per language, single-sentence messages of the evaluation dialogues with a face that is not
    calm, the two labelers agreeing on it, and the model asked of the message alone near it and sure (SURE); picked
    face by face in turn (QUOTA), each said alone and after each kind of talk (TALK)."""
    relabel = {c["id"]: c for c in conversations(Path(args.eval_dir).parent / (Path(args.eval_dir).name + "_relabel"))}
    found = {lang: {} for lang in QUOTA}
    for conv in conversations(args.eval_dir):
        other = relabel.get(conv["id"])
        for k, m in enumerate(conv["messages"]):
            if len(m["beats"]) != 1 or len(acting.sentences_of(m["text"])) != 1:
                continue
            face = m["beats"][0]["face"]
            if face == "calm" or not other or other["messages"][k]["beats"][0]["face"] != face:
                continue
            label = cc.classify_message(m["text"], url=args.url, fmt=args.format)
            beats = label.get("beats") or []
            if label.get("source") != "model" or not beats or not near_face(beats[0]["face"], face) or \
                    (beats[0].get("fp") or 0) < SURE:
                continue
            found[lang_of(conv["id"])].setdefault(face, []).append(
                {"id": f"{conv['id']}/{k}", "text": m["text"], "gold_face": face, "gold_act": m["beats"][0]["act"]})
    items = []
    for lang, by_face in found.items():
        picked, queues = [], [list(v) for _, v in sorted(by_face.items())]
        while len(picked) < QUOTA[lang] and any(queues):
            for q in queues:
                if q and len(picked) < QUOTA[lang]:
                    picked.append(q.pop(0))
        for p in picked:
            mood = "negative" if p["gold_face"] in POSITIVE else "positive" if p["gold_face"] in NEGATIVE else None
            talks = {"none": [], "small_talk": TALK[lang]["small_talk"], "topic": TALK[lang]["topic"],
                     "echo": [(False, p["text"])], **({"opposite": TALK[lang][mood]} if mood else {})}
            for kind, talk in talks.items():
                items.append({**p, "id": f"{p['id']}/{kind}", "lang": lang, "kind": kind, "context": talk})
    out = SETS / "context.jsonl"
    out.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")
    print(f"{out}: {len(items)} items, " + ", ".join(f"{lang} {sum(len(v) for v in f.values())} plain lines found"
                                                    for lang, f in found.items()))


def compare(args):
    a, b = (json.loads(Path(p).read_text())["summary"] for p in (args.a, args.b))

    def flat(d, prefix=""):
        out = {}
        for k, v in (d or {}).items():
            if isinstance(v, dict):
                out.update(flat(v, f"{prefix}{k}."))
            elif not isinstance(v, list):
                out[f"{prefix}{k}"] = v
        return out
    fa, fb = flat(a), flat(b)
    for k in sorted(set(fa) | set(fb)):
        if fa.get(k) != fb.get(k):
            print(f"{k:40} {fa.get(k)!s:>10} -> {fb.get(k)!s:>10}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--url", default="")
    r.add_argument("--format", default="v6")
    r.add_argument("--out", required=True)
    r.add_argument("--sets", default="interjections,context,real")
    r.add_argument("--eval-dir", default=str(EVAL_DIR))
    r.add_argument("--every", type=int, default=1, help="every n-th evaluation dialogue (real)")
    m = sub.add_parser("make-context")
    m.add_argument("--url", required=True)
    m.add_argument("--format", default="v6")
    m.add_argument("--eval-dir", default=str(EVAL_DIR))
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    args = ap.parse_args()
    {"run": run, "make-context": make_context, "compare": compare}[args.cmd](args)


if __name__ == "__main__":
    main()
