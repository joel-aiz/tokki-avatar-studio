"""New lines for an acting sample by the on-device models (pipeline/dialogue_writer.py)."""
import pytest

import acting
import chat_classify
import dialogue_writer as dw
import fake_llm

SAMPLE = {"id": "news", "title": "깜짝 소식", "lines": [{"speaker": "bot", "text": "헉, 진짜?! [놀람] 대박!"},
                                                    {"speaker": "bot", "text": "정말 축하해!"}]}


@pytest.fixture
def llm():
    url, seen, stop = fake_llm.start()
    chat_classify._cache.clear()
    yield url, seen
    stop()


def test_the_writer_is_asked_for_a_new_monologue_on_the_theme(llm):
    url, seen = llm
    got = dw.write(SAMPLE, url=url, seed=7, classify=lambda text: chat_classify.classify_message(text, url=url))
    ask = seen[0]
    assert ask["response_format"]["json_schema"]["name"] == "monologue" and ask["seed"] == 7
    prompt = ask["messages"][1]["content"]
    assert "깜짝 소식" in prompt and "헉, 진짜?! 대박!" in prompt  # the example, its tags out
    assert "사용자" not in prompt and "사용자" not in ask["messages"][0]["content"]  # nobody to talk with
    texts = [plain for plain in (dw.plain(l["text"]) for l in got["lines"])]
    assert texts == ["나 오늘 상 받았어!", "선생님이 칭찬해 주셨어", "우와, 축하해! 정말 대단하다."]
    assert {l["speaker"] for l in got["lines"]} == {"bot"}  # the character alone


def test_the_acting_model_tags_each_line_for_the_actor(llm):
    """The acting model in its own format (v4, the default) tags each line as the actor reads it back."""
    url, _ = llm
    got = dw.write(SAMPLE, url=url, classify=lambda text: chat_classify.classify_message(text, url=url))
    assert got["tagged"]
    line = got["lines"][0]
    assert line["text"] == "[태그만] [기쁨 0.7] [속마음:슬픔] 나 오늘 상 받았어!"
    s = acting.parse_line(line["text"])[0]
    assert max(s.emotion, key=s.emotion.get) == "joy" and s.intensity == 0.7 and s.text == "나 오늘 상 받았어"


def test_a_v2_model_tags_sentence_by_sentence(llm):
    """v2: a tag before each sentence (a tag goes with the sentence after it): its feeling where it changes, its
    cue, the hidden feeling; [태그만] first, so the lines gesture as cued alone. Read back as it was labelled."""
    url, _ = llm
    got = dw.write(SAMPLE, url=url, classify=lambda text: chat_classify.classify_message(text, url=url, fmt="v2"))
    text = got["lines"][2]["text"]  # "우와, 축하해! 정말 대단하다.": joy and waving, then sad (the unsure cheer: none)
    assert text == "[태그만] [기쁨 0.7] [손흔들기] 우와, 축하해! [슬픔 0.7] [속마음:슬픔] 정말 대단하다."
    s = acting.parse_line(text)
    assert [max(x.emotion, key=x.emotion.get) for x in s] == ["joy", "sad"]
    assert s[0].tags == ["태그만", "손흔들기"] and s[1].tags == ["속마음:슬픔"]


def test_without_the_acting_model_the_lines_go_untagged(llm):
    url, _ = llm
    got = dw.write(SAMPLE, url=url, classify=lambda text: {"source": "rule"})
    assert not got["tagged"] and got["lines"][0]["text"] == "나 오늘 상 받았어!"


def test_without_the_writer_it_says_so():
    with pytest.raises(dw.WriterUnavailable):
        dw.write(SAMPLE, url="")
    with pytest.raises(dw.WriterUnavailable):
        dw.write(SAMPLE, url="http://127.0.0.1:9")
