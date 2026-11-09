"""The maker's page logic (catalog/studio/create.js) in node, the rest of the studio stood in for
(tests/viewer_create_logic.js): no browser and no server."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def run(scenario):
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_create_logic.js"), scenario], capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_a_poll_that_fails_once_does_not_lose_the_make():
    """The server goes on making (and has paid for) the motion: a poll lost on the way is asked again."""
    out = run("poll-retry")
    assert out["drafts"] == 1 and out["failure"] is None and out["job"] is None and out["polls"] == 3, out


def test_polls_that_keep_failing_fail_the_make_after_the_retries():
    out = run("poll-give-up")
    assert out["drafts"] == 0 and out["polls"] == 4, out  # (the first and three more)
    assert "진행 상태를 받지 못했습니다" in out["failure"]["message"], out


def test_a_failed_preview_stops_the_draft_shown_before():
    """The history and the save button point at the new draft: the one before must not go on playing under it."""
    out = run("preview-fail")
    assert out["stills"] == 1 and out["played"] == 0, out
    assert "미리보기를 만들지 못했습니다" in out["status"] and "v2" in out["status"], out
