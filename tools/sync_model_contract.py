"""Bring the acting model's contract from the model project: tokki-models' acting/contract/{spec.json, vectors.jsonl,
vectors_v6.jsonl} (the prompts, the words, the cue gate, and cases of a message split, asked and read in v4 and v6) to
catalog/model_contract/, the copy tests/test_model_contract.py checks the actor and the model's client against. The
model project is where the contract is made and the model trained: change it there, then bring it here.

usage: .venv/bin/python tools/sync_model_contract.py [--from <tokki-models>] [--to <folder>]
  --from: default MODEL_PATH, else ../tokki-models. Nothing is copied if a file is missing there.
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ("spec.json", "vectors.jsonl", "vectors_v6.jsonl")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="src", default=os.environ.get("MODEL_PATH") or str(ROOT.parent / "tokki-models"))
    ap.add_argument("--to", default=str(ROOT / "catalog" / "model_contract"))
    args = ap.parse_args()
    src = Path(args.src).expanduser() / "acting" / "contract"
    missing = [name for name in FILES if not (src / name).is_file()]
    if missing:
        print(f"no {', '.join(missing)} in {src}: nothing copied", file=sys.stderr)
        return 1
    dst = Path(args.to)
    dst.mkdir(parents=True, exist_ok=True)
    head = subprocess.run(["git", "-C", str(src), "rev-parse", "--short", "HEAD"], capture_output=True,
                          text=True).stdout.strip()
    for name in FILES:
        shutil.copyfile(src / name, dst / name)
        print(f"{name}: sha256 {hashlib.sha256((dst / name).read_bytes()).hexdigest()[:12]}")
    print(f"from {src} (tokki-models {head or 'unknown'}) -> {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
