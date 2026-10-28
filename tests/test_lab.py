"""모아보기 (tools/joint_split/page.html): its poses are the 리깅 tab's (catalog/studio/rig.js)."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import joint_rules  # noqa: E402

PAGES = {"studio": ROOT / "catalog" / "studio" / "rig.js", "page": ROOT / "tools" / "joint_split" / "page.html"}


def poses(path, name):
    """The list `const <name> = [...];` of a page, without its spacing."""
    got = re.search(rf"const {name} = (\[.*?\]);", path.read_text(), re.S)
    assert got, f"{path.name}: no {name}"
    return re.sub(r"\s+", " ", got.group(1))


@pytest.mark.parametrize("name", ["RIG_ARMS", "RIG_LEGS"])
def test_the_page_lists_the_rig_tabs_poses(name):
    assert poses(PAGES["page"], name) == poses(PAGES["studio"], name)


def test_the_poses_are_within_the_joints_rules():
    pairs = lambda text: [(side, float(a), float(b))  # noqa: E731
                          for side, a, b in re.findall(r"([LR]): \[(-?[\d.]+), (-?[\d.]+)\]", text)]
    for side, upper, fore in pairs(poses(PAGES["page"], "RIG_ARMS")):
        assert upper == 0 and joint_rules.clean_arm(side, fore) == fore
    for side, thigh, shin in pairs(poses(PAGES["page"], "RIG_LEGS")):
        assert joint_rules.clean_leg(side, thigh, shin) == (thigh, shin)
