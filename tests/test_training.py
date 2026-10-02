"""The acting model's training data (training/: docs/acting-model-training.md): the dialogues pass their checks, and
the examples ask the model as the studio will (chat_classify.v2_content, the schema's order)."""
import json
import random
import sys
from pathlib import Path

import pytest

import acting
import chat_classify as cc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "training"))

import build_data as build  # noqa: E402
import validate  # noqa: E402

CONV = {"id": "test-001", "genre": "연인", "messages": [
    {"who": "A", "text": "나 할 말 있어.", "beats": [{"feel": "shy", "lv": 2, "cue": "none"}]},
    {"who": "B", "text": "뭔데? 말해 봐.", "beats": [{"feel": "curious", "lv": 1, "cue": "tilt"},
                                                 {"feel": "love", "lv": 1, "cue": "none"}]},
    {"who": "A", "text": "응. 나 너 좋아해.", "beats": [{"feel": "shy", "lv": 2, "cue": "none"},
                                                   {"feel": "shy", "lv": 3, "cue": "chest"}],
     "hidden": {"feel": "none", "n": 0}, "reaction": "love", "rlv": 3}]}


def test_the_dialogues_pass_their_checks():
    files = sorted((ROOT / "training/data/dialogues").glob("*.jsonl"))
    assert files
    for path in files:
        for line in path.read_text().splitlines():
            conv = json.loads(line)
            assert not validate.problems_of(conv), (path.name, conv["id"], validate.problems_of(conv))


def test_a_message_needs_a_beat_for_each_sentence_the_actor_says():
    assert not validate.problems_of(CONV)
    bad = json.loads(json.dumps(CONV))
    bad["messages"][1]["beats"].pop()
    bad["messages"][0]["beats"][0]["feel"] = "happy"
    got = validate.problems_of(bad)
    assert any("1 beats for 2 sentences" in p for p in got) and any("'happy'" in p for p in got)


def test_the_examples_ask_as_the_studio_does():
    """Each message with the ones before it ("나" its sender's, "상대" the other's), the answer in the schema's order."""
    rows = build.of_conversation(CONV, random.Random(1))
    whole = [r for r in rows if not r["messages"][1]["content"].startswith("앞: ")]
    assert [r["messages"][0]["content"] for r in whole] == [cc.PROMPT_V2] * 3
    third = whole[2]["messages"][1]["content"]
    assert third == cc.v2_content(acting.sentences_of("응. 나 너 좋아해."), [(True, "나 할 말 있어."), (False, "뭔데? 말해 봐.")])
    answer = json.loads(whole[2]["messages"][2]["content"])
    schema = cc.RESPONSE_FORMAT_V2["json_schema"]["schema"]
    assert list(answer) == list(schema["properties"]) and list(answer["beats"][0]) == ["n", "feel", "lv", "cue"]
    assert answer["beats"][1] == {"n": 2, "feel": "shy", "lv": 3, "cue": "chest"} and answer["reaction"] == "love"


@pytest.mark.parametrize("seed", range(6))
def test_a_streamed_example_asks_one_sentence_after_the_ones_labeled(seed):
    """As chat_classify.classify_sentence asks: the sentences before with their feel and lv, then this one."""
    for r in build.of_conversation(CONV, random.Random(seed)):
        content = r["messages"][1]["content"]
        if content.startswith("앞: "):
            assert content.splitlines()[-1].startswith("이번: ")
            answer = json.loads(r["messages"][2]["content"])
            assert len(answer["beats"]) == 1 and answer["beats"][0]["n"] == len(content.splitlines())


def test_the_second_labels_are_of_the_same_conversations():
    """training/data/eval_relabel: every evaluation conversation labeled again, the same messages and sentences."""
    import eval as evaluation
    convs, second = evaluation.conversations(), evaluation.relabeled()
    assert set(second) == set(convs)
    for cid, conv in convs.items():
        assert [m["text"] for m in second[cid]["messages"]] == [m["text"] for m in conv["messages"]], cid
        assert not validate.problems_of(second[cid]), cid


def test_the_face_distances_cover_every_feel():
    """training/data/face_distance.json: each pair of the 28 feels and each feel's own step (made again when the
    expressions change: training/face_distance.py)."""
    import eval as evaluation
    feels = cc.FEELS
    assert set(evaluation.FACES["steps"]) == set(feels)
    assert all(evaluation.face_diff(a, b) < 1.0 for a in feels for b in feels)
    assert evaluation.looks_right("joy", "joy") and not evaluation.looks_right("angry", "calm")


def test_the_v4_examples_say_a_face_and_an_act():
    """--format v4: the same examples with PROMPT_V4, the answer in v4 lines, a streamed message's sentences before
    labeled in v4 words."""
    import build_data as build
    row = build.example("앞: 1: 고마워. → thanks 2\n이번: 2: 근데 슬퍼.", build.target([{"feel": "sad", "lv": 1, "cue": "none"}], first=2))
    system, user, answer = build.as_format(row, "v4")["messages"]
    assert system["content"] == build.cc.PROMPT_V4 and answer["content"] == "sad,1"
    assert user["content"] == "앞: 1: 고마워. → joy,thank,2\n이번: 2: 근데 슬퍼."
