"""Write what each code motion does, by layer (모션 만들기's plan: the AI picks the motion a layer is borrowed from).

usage: .venv/bin/python tools/motion_layers.py           -> catalog/motion_layers.json
       .venv/bin/python tools/motion_layers.py --check   exit 1 when the file is not what is written now

For every motion of motions.ALL (never a designer's, from user_motions/): its label, its length in frames, `about` (its row
of the motion table of docs/emotion-motion-guide.md, "지금 있는 모션"; a motion missing from that table gets a short line
built from its parts, and the tool says which) and `parts`: the parts its moving tracks go to (motion_plan.base_parts, so
a plan's base parts and this list agree). Run it again when a motion or the guide's table changes
(tests/test_motion_layers.py fails until then).
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

if __name__ == "__main__":
    # (before the pipeline is imported: it reads the folder then) never the motions designers made on this Mac
    _NO_USER_MOTIONS = tempfile.TemporaryDirectory(prefix="avatar_user_motions_")
    os.environ["AVATAR_USER_MOTIONS_DIR"] = _NO_USER_MOTIONS.name

import catalog_rig  # noqa: E402
import motion_parts  # noqa: E402
import motion_plan  # noqa: E402
import motions  # noqa: E402

LAYERS = ROOT / "catalog" / "motion_layers.json"
GUIDE = ROOT / "docs" / "emotion-motion-guide.md"
TABLE_HEAD = "| 모션 | 이름 | 길이 | 핵심 표현 |"  # (the first table of that shape; the later tables have other heads)
ROW = re.compile(r"\| `(\w+)` \| (.+?) \| (\d+) \| (.+) \|")


def guide_rows(text):
    """{name: (the name column, the 핵심 표현 column)} of the guide's motion table."""
    lines = text.splitlines()
    if TABLE_HEAD not in lines:
        raise ValueError(f"{GUIDE.name}에서 모션 표({TABLE_HEAD})를 찾지 못했습니다")
    rows = {}
    for line in lines[lines.index(TABLE_HEAD) + 1:]:
        if not line.startswith("|"):
            break  # (the table's end)
        m = ROW.fullmatch(line)
        if m:  # (the divider line is not a row)
            rows[m.group(1)] = (m.group(2), m.group(4).strip())
    return rows


def parts_line(parts):
    """A short line of what moves, for a motion the guide does not tell."""
    return "움직이는 부위: " + ", ".join(motion_parts.label(p) for p in parts)


def build(guide=None):
    """(the record, the names of the motions the guide's table lacks), measured now (nothing written)."""
    rows = guide_rows(GUIDE.read_text() if guide is None else guide)
    labels = catalog_rig.motion_labels()
    out, missing = {}, []
    for make in motions.ALL:
        motion = make()
        parts = sorted(motion_plan.base_parts(motion))
        row = rows.get(motion.name)
        if row is None:
            missing.append(motion.name)
        label = row[0] if row else labels.get(motion.name, ("", motion.name))[1]
        out[motion.name] = {"label": label, "frames": motion.frames, "about": row[1] if row else parts_line(parts),
                            "parts": parts}
    return {"motions": out}, missing


def render(record):
    return json.dumps(record, indent=1, ensure_ascii=False) + "\n"


def main(argv):
    record, missing = build()
    text = render(record)
    if "--check" in argv:
        if not LAYERS.exists() or LAYERS.read_text() != text:
            print(f"{LAYERS.relative_to(ROOT)} is not what is written now: run tools/motion_layers.py", file=sys.stderr)
            return 1
        return 0
    LAYERS.write_text(text)
    print(f"wrote {LAYERS.relative_to(ROOT)}: {len(record['motions'])} motions")
    if missing:
        print(f"not in the guide's motion table (a line built from the parts): {', '.join(missing)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
