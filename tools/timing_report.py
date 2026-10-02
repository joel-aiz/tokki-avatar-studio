"""Where the studio's time goes: build/studio_timing.jsonl (tools/studio_server.py writes it: every API request and
its steps, every job, and what the page timed) summed up.

  .venv/bin/python tools/timing_report.py [log file] [--since HH:MM] [--last N]

  what      the request (POST /api/acting), the job (job:generate) or the page's step (page:fetch ..., page:lottie,
            page:compose <motion>, page:job generate)
  n, median, max, total   seconds
  steps     the median of each step the server timed inside it (ensure: items made first, wait: behind another
            acting, motion, compose, json, send; a job: startup, rigged)
--last N lists the last N lines as they came.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "build" / "studio_timing.jsonl"
STEPS = ("ensure", "wait", "motion", "compose", "build", "json", "send", "read", "startup", "rigged")


def read(path, since=None):
    out = []
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if since is None or row.get("at", "")[11:16] >= since:
            out.append(row)
    return out


def summary(rows):
    """[(what, n, median s, max s, total s, {step: median s})], the most time first."""
    groups = {}
    for row in rows:
        groups.setdefault(row["what"], []).append(row)
    out = []
    for what, got in groups.items():
        secs = [r["ms"] / 1000 for r in got]
        steps = {}
        for name in STEPS:
            vals = [float(r[name]) / (1 if what.startswith("job:") else 1000) for r in got
                    if isinstance(r.get(name), (int, float))]
            if vals and max(vals) >= 0.01:
                steps[name] = statistics.median(vals)
        out.append((what, len(got), statistics.median(secs), max(secs), sum(secs), steps))
    return sorted(out, key=lambda g: -g[4])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log", nargs="?", type=Path, default=LOG)
    ap.add_argument("--since", help="HH:MM: only what came at or after it")
    ap.add_argument("--last", type=int, default=0, help="also list the last N lines")
    args = ap.parse_args()
    rows = read(args.log, args.since)
    if not rows:
        print(f"{args.log}: nothing timed yet")
        return 0
    print(f"{'what':46s} {'n':>4s} {'median':>7s} {'max':>7s} {'total':>7s}  steps (median s)")
    for what, n, med, top, total, steps in summary(rows):
        print(f"{what[:46]:46s} {n:4d} {med:7.2f} {top:7.2f} {total:7.1f}  "
              + " ".join(f"{k}={v:.2f}" for k, v in steps.items()))
    for row in rows[-args.last:] if args.last else []:
        rest = {k: v for k, v in row.items() if k not in ("at", "what", "ms")}
        print(f"{row['at'][11:]} {row['ms'] / 1000:7.2f}s {row['what']} {rest or ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
