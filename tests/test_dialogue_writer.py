"""New lines for an acting sample by the on-device models (pipeline/dialogue_writer.py)."""
import pytest

import acting
import chat_classify
import dialogue_writer as dw
import fake_llm

SAMPLE = {"id": "news", "title": "깜짝 소식", "lines": [{"speaker": "user", "text": "나 드디어 합격했어!"},
                                                    {"speaker": "bot", "text": "헉, 진짜?! [놀람] 대박!"}]}


@pytest.fixture
def llm():
    url, seen, stop = fake_llm.start()
    chat_classify._cache.clear()
    yield url, seen
    stop()


def test_the_writer_is_asked_for_a_new_chat_on_the_theme(llm):
    url, seen = llm
    got = dw.write(SAMPLE, url=url, seed=7, classify=lambda text: chat_classify.classify_message(text, url=url))
    ask = seen[0]
    assert ask["response_format"]["json_schema"]["name"] == "dialogue" and ask["seed"] == 7
    prompt = ask["messages"][1]["content"]
    assert "깜짝 소식" in prompt and "캐릭터: 헉, 진짜?! 대박!" in prompt  # the example, its tags out
    texts = [plain for plain in (dw.plain(l["text"]) for l in got["lines"])]
    assert texts == ["나 오늘 상 받았어!", "선생님이 칭찬해 주셨어", "우와, 축하해! 정말 대단하다."]
    assert [l["speaker"] for l in got["lines"]] == ["user", "bot", "user"]  # taking turns, the user first


def test_the_classifier_tags_each_line_for_the_actor(llm):
    url, _ = llm
    got = dw.write(SAMPLE, url=url, classify=lambda text: chat_classify.classify_message(text, url=url))
    assert got["tagged"]
    line = got["lines"][0]
    assert line["text"] == "[웃음 1] 나 오늘 상 받았어!"
    s = acting.parse_line(line["text"])[0]
    assert s.emotion == {"laugh": 1.0} and s.intensity == 1.0 and s.text == "나 오늘 상 받았어"


def test_without_the_classifier_the_lines_go_untagged(llm):
    url, _ = llm
    got = dw.write(SAMPLE, url=url, classify=lambda text: {"source": "rule"})
    assert not got["tagged"] and got["lines"][0]["text"] == "나 오늘 상 받았어!"


def test_without_the_writer_it_says_so():
    with pytest.raises(dw.WriterUnavailable):
        dw.write(SAMPLE, url="")
    with pytest.raises(dw.WriterUnavailable):
        dw.write(SAMPLE, url="http://127.0.0.1:9")
