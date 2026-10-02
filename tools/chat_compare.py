"""Comparison sheet of the chat acting: for each message of catalog/chat_compare.json (and of the 채팅 samples),
what the classifier said, what the actor made of it (after the budget) and what the word rules would have done,
beside what a person expects. Nothing is played: a sheet to run through, then play the doubtful ones in the studio.

usage: .venv/bin/python tools/chat_compare.py [--url http://127.0.0.1:8092] [--format v2] [--samples]
  -> build/chat_compare/index.html
The classifier as the studio has it (CHAT_LLM_URL, CHAT_LLM_FORMAT; ./studio.sh --model=NAME starts one on 8092), or none:
the word rules alone. A row whose acted gesture differs from the rules' is marked, and one with none of both.
"""
import argparse
import html
import json
import os
import sys
import time
from itertools import zip_longest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import acting  # noqa: E402
import chat_classify as cc  # noqa: E402

OUT = ROOT / "build" / "chat_compare"
GESTURE_NAMES = {g: tag for tag, g in reversed(acting.GESTURE_TAGS.items())}


def name(emotion):
    return acting.LABELS.get(emotion, emotion)


def gesture_name(g):
    return GESTURE_NAMES.get(g, g) if g else ""


def row_of(text, url, fmt):
    """{"label", "acted", "ruled", "ms"} of a message said alone."""
    t = time.time()
    label = cc.classify_message(text, url=url, fmt=fmt) if url else {"source": "rule"}
    ms = round((time.time() - t) * 1000)
    line = cc.to_line("me", text, label)
    acted = []
    if not line.get("blocked"):
        perf = acting.perform({"lines": [{**line, "speaker": "bot"}]})
        acted = perf.lines[0].get("acted", []) if perf.lines else []
    return {"label": label, "blocked": bool(line.get("blocked")), "acted": acted, "ruled": acting.rule_gestures(text),
            "ms": ms}


def model_cell(label):
    if label.get("source") != "model":
        return "단어 규칙"
    if label.get("format") == "v2":
        parts = []
        for b in label["beats"]:
            cue = "" if b["cue"] == "none" else f" {acting.CUE_TAGS.get(b['cue'], b['cue'])}"
            if cue and b.get("p") is not None and b["p"] < cc.CUE_MIN_P:
                cue = f" ({cue.strip()}? {b['p']:.2f}: 안 함)"
            parts.append(f"{b['n']}. {name(b['feel'])} {b['lv']}{cue}")
        hidden = label.get("hidden") or {}
        if hidden.get("feel", "none") != "none":
            parts.append(f"속마음 {hidden['n']}. {name(hidden['feel'])}")
        return "<br>".join(html.escape(p) for p in parts)
    return html.escape(f"모션 {label['motion']} · 리액션 {label['emotion']} {label['intensity']}")


def acted_cell(acted):
    return "<br>".join(html.escape(f"{k}. {name(a['emotion'])}" + (f" ({name(a['glance'])} 스침)" if a["glance"] else "")
                                   + (f" +{gesture_name(a['gesture'])}" if a["gesture"] else "")
                                   + "".join(f" [{t}]" for t in a["tags"] if t not in acting.GESTURE_TAGS))
                       for k, a in enumerate(acted, 1)) or "-"


def page(rows, source):
    groups = []
    for r in rows:
        if not groups or groups[-1][0] != r["group"]:
            groups.append((r["group"], []))
        groups[-1][1].append(r)
    body = []
    for group, rs in groups:
        body.append(f'<tr class="group"><th colspan="6">{html.escape(group)}</th></tr>')
        for r in rs:
            gestures = [a["gesture"] for a in r["acted"]]
            cls = "differs" if any(g != a for g, a in zip_longest(r["ruled"], gestures)) else ""
            body.append(
                f'<tr class="{cls}"><td>{html.escape(r["text"])}</td><td class="expect">{html.escape(r.get("expect", ""))}</td>'
                f'<td>{"가려짐" if r["blocked"] else model_cell(r["label"])}</td><td>{acted_cell(r["acted"])}</td>'
                f'<td>{html.escape(" · ".join(f"{k}. {gesture_name(g)}" for k, g in enumerate(r["ruled"], 1) if g)) or "-"}</td>'
                f'<td class="ms">{r["ms"]}</td></tr>')
    differs = sum(1 for line in body if 'class="differs"' in line)
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><title>채팅 연기 비교</title>
<style>
  :root {{ --bg: #f5f5f3; --panel: #fff; --fg: #1f1f22; --muted: #74747c; --line: #e4e4e0; --mark: #fff4d6; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --bg: #17171a; --panel: #212125; --fg: #ececf0; --muted: #9a9aa3;
    --line: #34343a; --mark: #3a3320; }} }}
  body {{ margin: 0; padding: 20px; background: var(--bg); color: var(--fg); font: 14px/1.5 system-ui, "Apple SD Gothic Neo", sans-serif; }}
  h1 {{ font-size: 17px; margin: 0 0 4px; }} p {{ color: var(--muted); margin: 0 0 14px; }}
  table {{ border-collapse: collapse; width: 100%; background: var(--panel); }}
  th, td {{ border-bottom: 1px solid var(--line); padding: 7px 9px; text-align: left; vertical-align: top; }}
  thead th {{ position: sticky; top: 0; background: var(--panel); font-size: 12px; color: var(--muted); }}
  tr.group th {{ background: var(--bg); font-size: 13px; padding-top: 14px; }}
  tr.differs td {{ background: var(--mark); }}
  td.expect, td.ms {{ color: var(--muted); }} td.ms {{ text-align: right; font-variant-numeric: tabular-nums; }}
</style></head><body>
<h1>채팅 연기 비교</h1>
<p>{html.escape(source)} · 메시지 {len(rows)}개 · 노란 줄: 단어 규칙의 몸짓과 실제 연기가 다른 것 {differs}개.
메시지 하나를 혼자 보냈을 때의 연기다. 의심스러운 줄은 스튜디오 채팅에서 보낸다.</p>
<table><thead><tr><th>메시지</th><th>기대</th><th>모델</th><th>연기 (연출 예산 뒤)</th><th>단어 규칙이었다면</th><th>ms</th></tr></thead>
<tbody>{"".join(body)}</tbody></table></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("CHAT_LLM_URL", ""))
    ap.add_argument("--format", default=os.environ.get("CHAT_LLM_FORMAT", "v1"), choices=["v1", "v2"])
    ap.add_argument("--samples", action="store_true", help="the 채팅 samples' messages too")
    args = ap.parse_args()
    messages = json.loads((ROOT / "catalog" / "chat_compare.json").read_text())["messages"]
    if args.samples:
        for s in json.loads((ROOT / "catalog" / "chat_samples.json").read_text())["samples"]:
            messages += [{"group": f"샘플: {s['title']}", "text": m["text"]} for m in s["messages"]]
    rows = []
    for m in messages:
        rows.append({**m, **row_of(m["text"], args.url, args.format)})
        print(f"{len(rows)}/{len(messages)} {m['text']}", flush=True)
    used = rows and rows[0]["label"].get("source") == "model"
    source = f"분류: {args.url} ({args.format})" if used else "분류: 단어 규칙 (모델 없음)"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.html").write_text(page(rows, source))
    print(OUT / "index.html")


if __name__ == "__main__":
    main()
