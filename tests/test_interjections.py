"""An interjection alone ("아오!", "에휴…", "Ugh.") is acted as listed (catalog/recipes.json "interjections"), over the
rules and the acting model, whatever was said before (pipeline/acting.py INTERJECTIONS)."""
import pytest

import acting
import chat_classify as cc


@pytest.mark.parametrize("text, keys", [
    ("아오!", ["아오"]),
    ("아오오!!", ["아오오", "아오"]),        # written longer
    ("쳇쳇.", ["쳇쳇", "쳇"]),               # doubled
    ("하아아…", ["하아아", "하아", "하"]),   # each letter once, then without the vowel drawn out
    ("에휴우…", ["에휴우", "에휴"]),
    ("히이익!", ["히이익", "히익"]),
    ("ㅋㅋㅋㅋ", ["ㅋㅋ", "ㅋ"]),            # three or more: twice, as written
    ("하하하", ["하하", "하"]),
    ("Ughhh!!", ["ughh", "ugh"]),
    ("  Oh   MY god!! ", ["oh my god"]),
    ("えーっ！？", ["え"]),                  # a Japanese end drawn out
    ("아야", ["아야"]),                      # (야 does not draw 아 out)
])
def test_an_interjection_is_looked_up_as_written_then_shorter(text, keys):
    assert acting.interjection_keys(text) == keys


def test_the_list_names_faces_acts_and_levels_the_actor_has_and_no_spelling_twice():
    listed = acting.RECIPES["interjections"]
    assert len(acting.INTERJECTIONS) == len(listed)  # (no two written the same once looked up)
    for word, (face, act, lv) in listed.items():
        assert face in acting.RECIPES["faces"] and act in {"none", *acting.RECIPES["acts"]}, word
        assert lv in acting.EMOJI_LEVELS and (acting.JOIN.get((face, act)) or acting.JOIN.get((face, "none"))), word
    # (what the talk or the mark decides, and swearing the model's filter is to read, are not listed)
    for word in ("와", "우와", "아 진짜", "어", "아", "오", "뭐", "아이씨", "젠장"):
        assert acting.interjection_feeling(word) is None, word


@pytest.mark.parametrize("text, face, act", [
    ("아오!", "angry", "none"), ("에휴…", "resigned", "none"), ("하암~", "tired", "none"), ("쳇", "sulky", "none"),
    ("아하!", "surprise", "realize"), ("Ugh.", "sulky", "none"), ("Phew.", "calm", "relieved"), ("はぁ…", "tired", "none"),
])
def test_an_interjection_alone_is_acted_as_listed(text, face, act):
    s = acting.parse_line(text)[0]
    assert (s.face, s.act, s.sure, s.interjection) == (face, act, 1.0, True)
    assert max(s.emotion, key=s.emotion.get) == (acting.JOIN.get((face, act)) or acting.JOIN[face, "none"])


def test_a_line_of_interjections_alone_is_acted_as_listed_over_the_model():
    beats = [{"emotion": "calm", "intensity": 0.4, "face": "calm", "act": "none", "sure": 0.99, "cue": "wave"},
             {"emotion": "joy", "intensity": 0.7, "face": "joy", "act": "none", "sure": 0.9, "cue": "cheer"}]
    first, second = acting.parse_line("에휴… 쳇!", beats=beats)
    assert (first.face, first.intensity, second.face) == ("resigned", 0.4, "sulky") and first.interjection
    assert "손흔들기" not in first.tags and "축하" not in second.tags  # (nor the model's gestures)


def test_with_other_words_the_model_reads_an_interjection_with_them():
    """The words after an interjection say how it is meant ("wow. so much faith in me" is unamused, "음… 사만 구천 원."
    shy), and the model reads the message whole: its reading stands. Without the model the list stands in for the
    word rules."""
    beats = [{"emotion": "unamused", "intensity": 0.7, "face": "unamused", "act": "none", "sure": 0.9, "cue": "none"},
             {"emotion": "unamused", "intensity": 0.7, "face": "unamused", "act": "none", "sure": 0.9, "cue": "none"}]
    first, _ = acting.parse_line("wow. so much faith in me", beats=beats)
    assert first.face == "unamused" and not first.interjection
    ruled = acting.parse_line("아오! 진짜 속상하다.")[0]
    assert max(ruled.emotion, key=ruled.emotion.get) == "angry" and ruled.face is None and not ruled.interjection


def test_a_tag_still_sets_the_feeling_of_an_interjection():
    s = acting.parse_line("[기쁨] 아오!")[0]
    assert s.tagged and not s.interjection and max(s.emotion, key=s.emotion.get) == "joy"


def test_a_line_with_words_besides_an_interjection_is_not_one():
    assert acting.interjection_feeling("아오 진짜 짜증나") is None
    assert acting.interjection_feeling("휴, 다행이다.") is None


@pytest.fixture
def v6():
    import fake_llm
    url, seen, stop = fake_llm.start()
    cc._cache.clear()
    yield url, seen
    stop()


def test_a_message_of_interjections_alone_is_not_asked_of_the_model(v6):
    url, seen = v6
    assert cc.classify_message("에휴… 쳇!", url=url, fmt="v6") == {"source": "rule"}
    assert cc.classify_sentence([], "아오!", url=url, fmt="v6") is None
    assert seen == []
    got = cc.classify_message("아오! 진짜 속상하다.", url=url, fmt="v6")  # (with words: asked, both sentences)
    assert got["source"] == "model" and len(seen) == 1 and seen[0]["messages"][1]["content"].startswith("1: 아오!")
