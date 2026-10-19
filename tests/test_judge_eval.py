import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "pipeline"))

import acting  # noqa: E402
import judge_eval  # noqa: E402

FACES = set(acting.RECIPES["faces"])
ACTS = set(acting.RECIPES["acts"]) | {"none"}
NEW_FACES = {"pain", "disgust"}  # (the faces the interjections are to have: docs/superpowers/specs/2026-10-19-*)


def test_near_faces_are_the_ones_the_actor_eases_between_or_a_milder_one():
    assert judge_eval.near_face("joy", "calm") and judge_eval.near_face("calm", "joy")
    assert judge_eval.near_face("fear", "worry") and judge_eval.near_face("angry", "sulky")  # (LADDER)
    assert not judge_eval.near_face("angry", "joy") and not judge_eval.near_face("love", "angry")


def test_the_interjections_set_names_only_faces_acts_and_bodies_there_are():
    items = judge_eval.load_jsonl(judge_eval.SETS / "interjections.jsonl")
    assert len({i["id"] for i in items}) == len(items)
    for i in items:
        assert set(i["ok_faces"]) <= FACES, i["id"]
        assert i.get("want_face") in (None, *NEW_FACES), i["id"]
        assert set(i.get("ok_acts", ())) <= ACTS, i["id"]
        assert i["body"] in ("any", "no_big") and i["lang"] in ("ko", "en", "ja"), i["id"]
    assert {i["lang"] for i in items} == {"ko", "en", "ja"} and any(i.get("held_out") for i in items)


def test_the_context_set_says_each_plain_line_alone_and_after_talk():
    path = judge_eval.SETS / "context.jsonl"
    items = judge_eval.load_jsonl(path)
    by_line = {}
    for i in items:
        assert i["gold_face"] in FACES and i["gold_face"] != "calm", i["id"]
        assert i["kind"] in ("none", "small_talk", "opposite", "topic", "echo"), i["id"]
        assert (i["context"] == []) == (i["kind"] == "none"), i["id"]
        by_line.setdefault(i["id"].rsplit("/", 1)[0], set()).add(i["kind"])
    assert all({"none", "small_talk", "topic", "echo"} <= kinds for kinds in by_line.values())
    assert len(by_line) >= 60


def test_a_line_judged_without_the_model_is_acted_by_the_word_rules():
    row = judge_eval.judge("ㅠㅠ", (), "", "v6")
    assert row["source"] == "rule" and row["label"] == []
    assert row["acted"][0]["face"] == "sad"


def test_the_scores_count_what_is_wrong_and_what_is_too_much():
    rows = [{"text": "엥?", "held_out": False, "face_ok": True, "act_ok": None, "big_on_mild": True, "want_ok": None,
             "acted": [{"face": "surprise", "gesture": "surprised"}]},
            {"text": "웩", "held_out": True, "face_ok": False, "act_ok": None, "big_on_mild": False, "want_ok": False,
             "want_face": "disgust", "acted": [{"face": "calm", "gesture": None}]}]
    s = judge_eval.score_interjections(rows)
    assert s["face_ok_all"] == 0.5 and s["face_ok_held_out"] == 0.0 and s["big_on_mild"] == 1
    assert s["want_face"] == "0/1" and s["wrong"] == ["웩→calm"]
    g = judge_eval.score_gestures([{"text": "화났어", "acted": [{"face": "angry", "gesture": "angry"}]}])
    assert g["awkward"] == 1 and g["big"] == 1
    print(json.dumps(s, ensure_ascii=False))
