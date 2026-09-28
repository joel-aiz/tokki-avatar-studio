"""The acting classifier's stand-in (tools/acting_model_standin.py): v2 answers from the v1 classifier."""
import sys
from pathlib import Path

import pytest

import chat_classify as cc
import fake_llm

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import acting_model_standin as standin  # noqa: E402


@pytest.fixture
def upstream(monkeypatch):
    url, seen, stop = fake_llm.start()
    cc._cache.clear()
    yield url, seen
    stop()


def test_each_sentence_is_asked_alone_and_answered_in_v2(upstream):
    url, seen = upstream
    got = standin.answer("1: 이거 완전 웃겨!\n2: 진짜 최고야.", url)
    assert [m["messages"][1]["content"] for m in seen] == ["이거 완전 웃겨!", "진짜 최고야.", "이거 완전 웃겨! 진짜 최고야."]
    assert got["beats"] == [{"n": 1, "feel": "laugh", "lv": 3, "cue": "none"}, {"n": 2, "feel": "laugh", "lv": 3, "cue": "none"}]
    assert (got["reaction"], got["rlv"], got["category"]) == ("joy", 3, "none")
    assert cc.valid_v2(got, 2)  # what the v2 schema takes


def test_a_covered_sadness_is_hidden(upstream, monkeypatch):
    url, _ = upstream
    labels = {"시험 망쳤어 ㅠㅠ": {"emotion": "sadness", "intensity": 2, "motion": "none"},
              "괜찮아 ㅋㅋ": {"emotion": "none", "intensity": 0, "motion": "none"}}
    fake = lambda text, url=None, fmt=None: {**labels.get(text, {"emotion": "none", "intensity": 0, "motion": "none"}),
                                             "category": "none", "severity": 0, "source": "model", "format": "v1"}
    monkeypatch.setattr(cc, "classify_message", fake)
    got = standin.answer("1: 시험 망쳤어 ㅠㅠ\n2: 괜찮아 ㅋㅋ", url)
    assert [b["feel"] for b in got["beats"]] == ["sad", "calm"] and got["hidden"] == {"feel": "sad", "n": 2}


def test_a_streamed_sentence_is_answered_alone(upstream):
    url, seen = upstream
    got = standin.answer("앞: 1: 헐 대박. → surprise 2\n이번: 2: 근데 너무 졸려.", url)
    assert [b["n"] for b in got["beats"]] == [2] and seen[0]["messages"][1]["content"] == "근데 너무 졸려."


def test_a_strong_feelings_gesture_needs_its_strength():
    assert standin.MOTION_CUES["angry"] == ("fist", 3) and standin.level_of(0.7) == 2
