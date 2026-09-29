"""The 채팅방 samples (catalog/chat_samples.json) and the comparison sheet (tools/chat_compare.py)."""
import json
import sys
from pathlib import Path

import acting

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = json.loads((ROOT / "catalog" / "chat_samples.json").read_text())["samples"]
COMPARE = json.loads((ROOT / "catalog" / "chat_compare.json").read_text())["messages"]
sys.path.insert(0, str(ROOT / "tools"))
import chat_compare  # noqa: E402


def test_each_sample_is_a_conversation_both_avatars_act():
    """Ids unique, a note to look for, messages from both sides; acted by both avatars on one timeline."""
    assert len({s["id"] for s in SAMPLES}) == len(SAMPLES)
    for s in SAMPLES:
        assert s["title"] and s["note"] and {m["who"] for m in s["messages"]} == {"me", "other"}, s["id"]
        motions = acting.chat_motions({"lines": s["messages"], "rate": 10})
        assert len(motions["me"][1].lines) == len(s["messages"]), s["id"]


def test_the_script_samples_are_acted_whole():
    """드라마·연극 대본: each monologue acted line for line, every line said (the tags taken from the stage directions
    known to the actor, the rest left out); left out of the acting check (tools/check_all.py)."""
    acting_samples = json.loads((ROOT / "catalog" / "acting_samples.json").read_text())["samples"]
    scripts = [s for s in acting_samples if s.get("group")]
    assert len(scripts) >= 20 and len({s["id"] for s in acting_samples}) == len(acting_samples)
    for s in scripts:
        assert all(line["speaker"] == "bot" for line in s["lines"]), s["id"]  # one actor
        assert "(" not in "".join(line["text"] for line in s["lines"]), s["id"]  # no stage directions left
        perf = acting.perform(s)
        assert len(perf.lines) == len(s["lines"]), s["id"]
    import check_all
    checked = {s["id"] for s in check_all.checked_samples()}
    assert not checked & {s["id"] for s in scripts} and checked == {"all"}  # 전체 감정 보기 only
    quick = {s["id"] for s in check_all.checked_samples(quick=True)}
    assert len(quick) == 3 and not quick & ({s["id"] for s in scripts} | {"all"})  # short ones: the quick check stays quick


def test_the_comparison_messages_each_say_what_to_expect():
    assert len(COMPARE) >= 40 and all(m["group"] and m["text"] and m["expect"] for m in COMPARE)
    assert len({m["text"] for m in COMPARE}) == len(COMPARE)


def test_the_comparison_sheet_marks_where_the_acting_and_the_rules_part():
    """Without a model the acting is the rules' (nothing marked); a row whose gestures differ is marked."""
    rows = [{"group": "g", "text": t, "expect": "", **chat_compare.row_of(t, "", "v1")}
            for t in ("안녕!", "그냥 그래.")]
    assert rows[0]["ruled"] == ["wave"] and [a["gesture"] for a in rows[0]["acted"]] == ["wave"]
    assert 'class="differs"' not in chat_compare.page(rows, "rules")
    rows[0]["acted"][0]["gesture"] = None  # (as a classifier that said no gesture)
    assert chat_compare.page(rows, "rules").count('class="differs"') == 1
