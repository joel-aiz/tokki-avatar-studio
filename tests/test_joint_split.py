"""The joint split experiment (tools/joint_split): every problem pointed out (cases.json) stays fixed, and each
check still catches the problem it is there for (what the earlier version did, put back, must fail it)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "joint_split"))

import check  # noqa: E402

needs_browser = pytest.mark.skipif(check.ready() is not None, reason=str(check.ready()))


def test_every_case_says_what_was_seen_why_and_how_it_is_measured():
    spec = json.loads(check.CASES.read_text())
    ids = [c["id"] for c in spec["cases"]]
    assert len(ids) == len(set(ids))
    for c in spec["cases"]:
        assert c["combo"] in spec["combos"], c["id"]
        assert all(c.get(k) for k in ("지적", "원인", "고친 곳", "검사")), c["id"]
        assert ("min" in c["pass"]) != ("max" in c["pass"]), c["id"]
        assert "pose" in c or "poses" in c or c["check"] in ("rest", "ui"), c["id"]


@needs_browser
def test_no_problem_pointed_out_comes_back():
    failed = [(c["id"], r["worst"], r.get("error")) for c, r in check.run() if not r["ok"]]
    assert not failed


@needs_browser
def test_each_check_catches_what_it_is_there_for():
    missed = [c["id"] for c, r in check.run(selftest=True) if r["ok"]]
    assert not missed
