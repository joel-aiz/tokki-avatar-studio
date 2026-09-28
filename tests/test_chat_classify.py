"""A chat message's labels (the on-device classifier) -> the chat script line (pipeline/chat_classify.py)."""
import json
import math
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import acting
import chat_classify as cc


def label(emotion="none", intensity=0, motion="none", category="none", severity=0):
    return {"emotion": emotion, "intensity": intensity, "motion": motion, "category": category,
            "severity": severity, "source": "model"}


def test_the_motion_is_the_speakers_expression_and_the_emotion_the_listeners_reaction():
    line = cc.to_line("other", "시험 망쳤어", label("sadness", 3, "cry"))
    assert line["emotion"] == "sad" and line["intensity"] == 1.0
    assert line["reaction"] == {"emotion": "worry", "intensity": 1.0}


def test_two_feelings_mix_the_motion_leading():
    line = cc.to_line("me", "졸려 죽겠다 ㅋㅋ", label("joy", 1, "tired"))
    assert line["emotion"] == {"tired": cc.MOTION_SHARE, "joy": round(1 - cc.MOTION_SHARE, 2)}
    assert line["intensity"] == cc.LEVELS[0]  # tired as a motion is, the little joy only its share
    assert cc.to_line("me", "ㅋㅋㅋㅋ 미쳤다", label("joy", 3, "laugh"))["intensity"] == 1.0  # a strong one: strong


def test_no_motion_the_face_comes_from_the_emotion():
    line = cc.to_line("me", "이거 완전 웃기다", label("skull", 3))
    assert line["emotion"] == "laugh" and line["reaction"]["emotion"] == "laugh"


def test_a_motion_with_a_gesture_or_a_look_tags_the_line():
    wave = cc.to_line("me", "안녕", label(motion="wave"))
    assert wave["text"] == "안녕 [손흔들기]"
    assert (wave["emotion"], wave["intensity"]) == ("joy", 0.6)  # a greeting: glad, a calm smile half way to joy
    assert cc.to_line("me", "몰라 몰라~", label(motion="wink"))["text"] == "몰라 몰라~ [윙크]"
    perf = acting.perform(acting.chat_script({"lines": [cc.to_line("me", "머리가 핑 돌아", label(motion="dizzy"))]},
                                             "me"))
    assert [g for _, g in perf.gestures] == ["dizzy"]


def test_nothing_felt_is_a_mild_calm_face_a_question_curious():
    """No feeling and no motion: a mild calm face, not the actor's word rules ("좋아" found joy the model had not)."""
    assert {k: v for k, v in cc.to_line("me", "좋아하는 음식이 뭐야?", label()).items() if k != "text"} == {
        "who": "me", "emotion": "curious", "intensity": cc.PLAIN_LEVEL}
    assert cc.to_line("me", "오늘 비 온대", label())["emotion"] == "calm"


def test_dizzy_is_its_own_face():
    assert cc.to_line("me", "머리가 핑 돌아", label(motion="dizzy"))["emotion"] == "dizzy"


def test_a_filtered_message_is_not_acted():
    assert cc.to_line("other", "...", label("anger", 2, "angry", "profanity", 2)).get("blocked")


def test_without_the_model_the_actor_reads_the_words():
    assert cc.classify_message("안녕", url="") == {"source": "rule"}
    assert cc.to_line("me", "안녕", {"source": "rule"}) == {"who": "me", "text": "안녕"}
    assert cc.classify_message("안녕", url="http://127.0.0.1:9") == {"source": "rule"}  # nothing listens there


@pytest.fixture
def server():
    """A stand-in llama-server: answers every message with one label, recording the requests."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body))
            content = json.dumps({k: v for k, v in label("joy", 2, "laugh").items() if k != "source"})
            out = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}", seen
    httpd.shutdown()


def test_the_model_is_asked_as_it_was_trained(server):
    url, seen = server
    got = cc.classify_message("ㅋㅋㅋ 대박", url=url, fmt="v1")
    assert got == {**label("joy", 2, "laugh"), "format": "v1"}
    path, body = seen[0]
    assert path == "/v1/chat/completions" and body["temperature"] == 0
    assert body["messages"] == [{"role": "system", "content": cc.PROMPT}, {"role": "user", "content": "ㅋㅋㅋ 대박"}]
    assert body["response_format"]["json_schema"]["schema"]["required"] == [
        "emotion", "intensity", "motion", "category", "severity"]
    cc.classify_message("ㅋㅋㅋ 대박", url=url, fmt="v1")
    assert len(seen) == 1  # the same message: asked once


@pytest.fixture
def v2():
    import fake_llm
    url, seen, stop = fake_llm.start()
    cc._cache.clear()
    yield url, seen
    stop()


def test_v2_the_sentences_are_numbered_as_the_actor_splits_them(v2):
    url, seen = v2
    got = cc.classify_message("안녕! 나 생일 까먹었어… 괜찮아 ㅋㅋ", url=url, fmt="v2")
    ask = seen[0]
    assert ask["response_format"]["json_schema"]["name"] == "acting" and ask["messages"][0]["content"] == cc.PROMPT_V2
    assert ask["messages"][1]["content"] == "1: 안녕!\n2: 나 생일 까먹었어…\n3: 괜찮아 ㅋㅋ"
    assert got["format"] == "v2" and [b["n"] for b in got["beats"]] == [1, 2, 3]
    assert got["beats"][0]["p"] == 1.0 and got["beats"][1]["p"] == pytest.approx(0.3, abs=0.01)  # from the logprobs


def test_v2_labels_are_the_actors_own_words(v2):
    """Each sentence its feeling, level and cue; a cue the model is unsure of: none; the hidden feeling on its
    sentence; the reaction for the listener. Acted: the waving first sentence, no cheer for the unsure one."""
    url, _ = v2
    text = "안녕! 나 생일 까먹었어… 괜찮아 ㅋㅋ"
    line = cc.to_line("other", text, cc.classify_message(text, url=url, fmt="v2"))
    assert line["beats"] == [{"emotion": "joy", "intensity": 0.7, "cue": "wave"},
                             {"emotion": "sad", "intensity": 0.7, "cue": "none"},
                             {"emotion": "sad", "intensity": 0.7, "cue": "none"}]
    assert line["hidden"] == {"emotion": "sad", "n": 2} and line["reaction"]["emotion"] == "worry"
    perf = acting.perform(acting.chat_script({"lines": [line]}, "other"))
    assert [g for _, g in perf.gestures] == ["wave"]  # no cheer for "생일": the model was unsure, the rules are off
    assert perf.lines[0]["acted"][2]["tags"] == ["속마음:슬픔"]


def test_v2_streams_a_sentence_at_a_time_after_what_was_said(v2):
    url, seen = v2
    beat = cc.classify_sentence([("헐 대박.", {"feel": "surprise", "lv": 2})], "근데 너무 졸려.", url=url)
    assert seen[-1]["messages"][1]["content"] == "앞: 1: 헐 대박. → surprise 2\n이번: 2: 근데 너무 졸려."
    assert beat["n"] == 2 and beat["feel"] == "sad"


def test_the_probability_of_a_value_is_its_tokens():
    tokens = [{"token": t, "logprob": lp} for t, lp in
              [('{"cue": "', 0.0), ("wa", -0.1), ("ve", -0.2), ('"}', 0.0)]]
    assert cc.value_probs(tokens, "cue") == [pytest.approx(math.exp(-0.3))]
