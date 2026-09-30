"""The joint split experiment's checks: every problem pointed out so far (cases.json) measured again, so none comes
back. Each case names what was seen, why, where it was fixed and how it is measured; a new one is added the moment
a problem is fixed.

  .venv/bin/python tools/joint_split/check.py             every case: a table, exit 1 when one fails
  .venv/bin/python tools/joint_split/check.py --selftest  each case's check with what an earlier version did put back:
                                                          it must fail, or it would not have caught the problem
  .venv/bin/python tools/joint_split/check.py --only shoulder-cut,elbow-bump

Needs node, puppeteer-core (tools/node_modules, here or in the main checkout) and Chrome (CHROME to point elsewhere).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import export  # noqa: E402
import server  # noqa: E402

CASES = HERE / "cases.json"


def node_path():
    """Where puppeteer-core is: tools/node_modules of this checkout, or of the main one (a worktree has none)."""
    out = [export.ROOT / "tools" / "node_modules"]
    try:
        common = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=export.ROOT, capture_output=True,
                                text=True, check=True).stdout.strip()
        out.append((export.ROOT / common).resolve().parent / "tools" / "node_modules")
    except (OSError, subprocess.CalledProcessError):
        pass
    return [p for p in out if (p / "puppeteer-core").exists()]


def ready():
    """Why the checks cannot run here, or None."""
    if not shutil.which("node"):
        return "node not found"
    if not node_path():
        return "puppeteer-core not found (npm install in tools/)"
    chrome = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not Path(chrome).exists():
        return f"Chrome not found: {chrome}"
    return None


def run(selftest=False, only=None):
    """[(case, result)] of the cases (only: their ids)."""
    spec = json.loads(CASES.read_text())
    cases = [c for c in spec["cases"] if not only or c["id"] in only]
    selections = {name: export.selection_of(c) for name, c in spec["combos"].items()
                  if any(k["combo"] == name for k in cases)}
    httpd, port = server.serve(0)
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"cases": cases, "selections": selections}, f)
        env = {**os.environ, "NODE_PATH": os.pathsep.join(map(str, node_path()))}
        cmd = ["node", str(HERE / "check.js"), f"http://127.0.0.1:{port}/", f.name] + (["--selftest"] if selftest else [])
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=1800)
        if proc.returncode:
            raise RuntimeError(proc.stderr.strip() or "check.js failed")
        results = {r["id"]: r for r in map(json.loads, filter(None, proc.stdout.splitlines()))}
    finally:
        httpd.shutdown()
        os.unlink(f.name)
    return [(c, results[c["id"]]) for c in cases if c["id"] in results]


def _fmt(v):
    return "-" if v is None else f"{v:.4f}" if isinstance(v, float) and v < 1.5 else f"{v:g}" if isinstance(v, float) else str(v)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    why = ready()
    if why:
        print("검사를 돌릴 수 없음:", why)
        return 2
    rows = run(args.selftest, set(filter(None, args.only.split(","))))
    bad = 0
    for case, r in rows:
        limit = f"≥ {case['pass']['min']}" if "min" in case["pass"] else f"≤ {case['pass']['max']}"
        if args.selftest:  # the old way must fail
            caught = not r["ok"]
            bad += not caught
            mark = "잡음" if caught else "못 잡음"
        else:
            bad += not r["ok"]
            mark = "통과" if r["ok"] else "실패"
        if not args.quiet or mark in ("실패", "못 잡음"):
            worst_layer = next((v["layer"] for v in r["values"] if v["value"] == r["worst"]), "")
            print(f"[{mark}] {case['id']}: {_fmt(r['worst'])} ({limit}) {worst_layer}  — {case['지적']}")
            if r.get("error"):
                print("       오류:", r["error"])
            if not r["ok"] and not args.selftest:
                for v in r["values"]:
                    print(f"       {v['layer']}: {_fmt(v['value'])}{'  ' + v['detail'] if v.get('detail') else ''}")
    total = len(rows)
    print(f"{'자체 점검' if args.selftest else '검사'}: {total - bad}/{total} {'잡음' if args.selftest else '통과'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
