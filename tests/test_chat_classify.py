"""A chat message's labels (the acting model) -> the chat script line (pipeline/chat_classify.py)."""
import math

import pytest

import acting
import chat_classify as cc


def test_a_filtered_message_is_not_acted():
    label = {"beats": [{"n": 1, "feel": "angry", "lv": 2, "cue": "none"}], "category": "profanity", "severity": 2,
             "source": "model", "format": "v4"}
    assert cc.to_line("other", "...", label).get("blocked")


def test_without_the_model_the_actor_reads_the_words():
    assert cc.classify_message("안녕", url="") == {"source": "rule"}
    assert cc.to_line("me", "안녕", {"source": "rule"}) == {"who": "me", "text": "안녕"}
    assert cc.classify_message("안녕", url="http://127.0.0.1:9") == {"source": "rule"}  # nothing listens there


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
    cc.classify_message("안녕! 나 생일 까먹었어… 괜찮아 ㅋㅋ", url=url, fmt="v2")
    assert len(seen) == 1  # the same message: asked once


def test_v2_sees_the_messages_before_as_it_was_trained(v2):
    """The messages before (the last CONTEXT_MAX), "나" the sender's own, "상대" the other's, then this one's
    sentences numbered (v2_content: the same text the model was trained on, tokki-models acting/scripts/build_data.py)."""
    url, seen = v2
    context = [(False, "나 할 말 있어."), (True, "뭔데?"), (False, "사실…  나 너 좋아해."), (True, "진짜?")]
    cc.classify_message("응. 오래됐어.", url=url, fmt="v2", context=context)
    assert seen[0]["messages"][1]["content"] == ("앞 대화:\n나: 뭔데?\n상대: 사실… 나 너 좋아해.\n나: 진짜?\n"
                                                  "이번 메시지:\n1: 응.\n2: 오래됐어.")
    assert cc.v2_content(["응."]) == "1: 응."  # (none before: as the stand-in reads it)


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
    beat = cc.classify_sentence([("헐 대박.", {"feel": "surprise", "lv": 2})], "근데 너무 졸려.", url=url, fmt="v2")
    assert seen[-1]["messages"][1]["content"] == "앞: 1: 헐 대박. → surprise 2\n이번: 2: 근데 너무 졸려."
    assert beat["n"] == 2 and beat["feel"] == "sad"


def test_the_probability_of_a_value_is_its_tokens():
    tokens = [{"token": t, "logprob": lp} for t, lp in
              [('{"cue": "', 0.0), ("wa", -0.1), ("ve", -0.2), ('"}', 0.0)]]
    assert cc.value_probs(tokens, "cue") == [pytest.approx(math.exp(-0.3))]


@pytest.mark.parametrize("text, beats, gestures", [
    ("반가워!", [{"emotion": "joy", "intensity": 0.7, "cue": "none"}], ["wave"]),
    ("하나도 안 반갑거든.", [{"emotion": "unamused", "intensity": 0.7, "cue": "none"}], []),
    ("나 네 생일 까먹었어.", [{"emotion": "sorry", "intensity": 0.7, "cue": "none"}], []),
    ("헉 이게 뭐야", [{"emotion": "surprise", "intensity": 1.0, "cue": "none"}], ["surprised"])])
def test_a_models_line_gestures_where_its_feeling_agrees(text, beats, gestures):
    """A classifier's line: a word's gesture when the model's feeling agrees with it (GESTURE_AGREE), a strong
    feeling's gesture from the model's feeling; none where the words say it and the feeling does not."""
    perf = acting.perform(acting.chat_script({"lines": [{"who": "me", "text": text, "beats": beats}]}, "me"))
    assert [g for _, g in perf.gestures] == gestures


def test_v3_says_the_v2_labels_in_lines():
    """Format v3: a line a sentence ("<feel> <lv>[ <cue>]"), then hidden, reaction and filter lines only when they say
    something; read back the same labels. ~10 tokens a message where the v2 JSON took ~88."""
    answer = {"beats": [{"n": 1, "feel": "joy", "lv": 2, "cue": "wave"}, {"n": 2, "feel": "sad", "lv": 1, "cue": "none"}],
              "hidden": {"feel": "sad", "n": 2}, "reaction": "sadness", "rlv": 2, "category": "none", "severity": 0}
    text = cc.v3_text(answer)
    assert text == "joy 2 wave\nsad 1\nh sad 2\nr sadness 2"
    assert cc.v3_parse(text, 2) == answer
    assert cc.v3_text({**answer, "hidden": {"feel": "none", "n": 0}, "reaction": "none", "rlv": 0}) == "joy 2 wave\nsad 1"
    grammar = cc.v3_grammar(3)
    assert grammar.splitlines()[0] == 'root ::= beat "\\n" beat "\\n" beat tail'
    assert '"look_down"' in grammar and '"none"' not in grammar.split("cue ::=")[1].splitlines()[0]


def test_v3_is_asked_with_a_grammar_and_acted_as_v2(v2):
    """Asked with the message's grammar (its sentence count) and PROMPT_V3; the cues' probabilities from the logprobs
    of " <cue>"; acted as a v2 label (the unsure cheer left out)."""
    url, seen = v2
    text = "안녕! 나 생일 까먹었어… 괜찮아 ㅋㅋ"
    got = cc.classify_message(text, url=url, fmt="v3")
    ask = seen[0]
    assert ask["messages"][0]["content"] == cc.PROMPT_V3 and ask["grammar"] == cc.v3_grammar(3)
    assert got["format"] == "v3" and [b["feel"] for b in got["beats"]] == ["joy", "sad", "sad"]
    assert got["beats"][0]["p"] == 1.0 and got["beats"][1]["p"] == pytest.approx(0.3, abs=0.01)
    line = cc.to_line("other", text, got)
    assert [b["cue"] for b in line["beats"]] == ["wave", "none", "none"] and line["hidden"]["emotion"] == "sad"


def test_v4_says_a_face_and_an_act_a_line():
    """Format v4: "<face>,<lv>" or "<face>,<act>,<lv>" a sentence (the 28 feels split in a face and what the words do),
    then the hidden face and the filter only when they say something; no cue, no reaction. Read back as the v2 labels;
    a pair the 28 had no name for is acted as half of each."""
    answer = {"beats": [{"n": 1, "feel": "thanks", "lv": 2, "cue": "wave"}, {"n": 2, "feel": "sad", "lv": 1, "cue": "none"},
                        {"n": 3, "feel": "curious", "lv": 1, "cue": "none"}],
              "hidden": {"feel": "sorry", "n": 2}, "reaction": "sadness", "rlv": 2, "category": "profanity", "severity": 2}
    text = cc.v4_text(answer)
    assert text == "joy,thank,2\nsad,1\ncalm,ask,1\nh,worry,2\nc,profanity,2"
    got = cc.v4_parse(text, 3)
    assert [(b["feel"], b["lv"], b["face"], b["act"]) for b in got["beats"]] == \
        [("thanks", 2, "joy", "thank"), ("sad", 1, "sad", "none"), ("curious", 1, "calm", "ask")]
    assert got["hidden"] == {"feel": "worry", "n": 2} and got["category"] == "profanity" and got["reaction"] == "none"
    assert all(cc.JOIN[cc.SPLIT[f]] == f for f in cc.FEELS if f != "neutral")  # every feel comes back
    odd, = cc.v4_parse("sad,thank,2", 1)["beats"]  # a pair with no name: acted as its face, the act's parts over it
    line = cc.to_line_v2({"who": "me", "text": "고마웠어."}, {"beats": [odd]})
    assert odd["feel"] == "thanks" and line["beats"][0]["emotion"] == "sad" and line["beats"][0]["act"] == "thank"
    grammar = cc.v4_grammar(2)
    assert grammar.splitlines()[0] == 'root ::= beat "\\n" beat tail' and 'beat ::= face act? "," [1-3]' in grammar
    assert '"none"' not in grammar and '"laugh_off"' in grammar and cc.v4_parse("joy,9", 1) is None


def test_v4_is_asked_with_a_grammar_and_an_unsure_face_is_worn_mildly(v2):
    """Asked with PROMPT_V4 and the message's grammar; each label's probability from the logprobs ("fp"); acted as a
    v2 label with no cue, a face the model is unsure of (under FACE_MIN_P) at PLAIN_LEVEL."""
    url, seen = v2
    text = "안녕! 나 생일 까먹었어… 괜찮아 ㅋㅋ"
    got = cc.classify_message(text, url=url, fmt="v4")
    ask = seen[0]
    assert ask["messages"][0]["content"] == cc.PROMPT_V4 and ask["grammar"] == cc.v4_grammar(3)
    assert got["format"] == "v4" and [b["feel"] for b in got["beats"]] == ["joy", "sad", "sad"]
    assert [b["fp"] for b in got["beats"]] == [1.0, pytest.approx(0.3, abs=0.01), 1.0]
    line = cc.to_line("other", text, got)
    assert [b["intensity"] for b in line["beats"]] == [0.7, cc.PLAIN_LEVEL, 0.7]
    assert [b["cue"] for b in line["beats"]] == ["none"] * 3 and line["hidden"]["emotion"] == "sad" and "reaction" not in line
    beat = cc.classify_sentence([("고마워.", {"feel": "thanks", "lv": 2})], "근데 좀 슬퍼.", url=url, fmt="v4")
    assert seen[-1]["messages"][-1]["content"] == "앞: 1: 고마워. → joy,thank,2\n이번: 2: 근데 좀 슬퍼." and beat["n"] == 2


def test_v4_says_a_feeling_held_in_and_the_new_faces_and_acts():
    """",hold" after the level: the feeling held in (read back as the beat's "hold", acted low); the faces and acts
    added to the recipes (firm, resigned, plead) are the model's words; a labeled beat in the face-and-act form (the
    second labeling) is said as it is."""
    assert cc.v4_label("angry", 2, hold=True) == "angry,2,hold" and cc.v4_label("sad", 2, act="laugh") == "sad,laugh,2"
    assert cc.beat_label({"face": "sulky", "act": "plead", "lv": 2, "hold": True}) == "sulky,plead,2,hold"
    assert cc.beat_label({"feel": "proud", "lv": 1, "cue": "none"}) == "joy,brag,1"
    got = cc.v4_parse("firm,2\nresigned,1,hold\nsulky,plead,3", 3)
    assert [(b["face"], b["act"], b["lv"], b["hold"]) for b in got["beats"]] == \
        [("firm", "none", 2, False), ("resigned", "none", 1, True), ("sulky", "plead", 3, False)]
    line = cc.to_line_v2({"who": "me", "text": "그만해. 됐어. 제발 좀!"}, got)
    assert [b["emotion"] for b in line["beats"]] == ["firm", "resigned", "sulky"] and line["beats"][1]["hold"]
    assert '(",hold")?' in cc.v4_grammar(1) and '"firm"' in cc.v4_grammar(1) and '"plead"' in cc.v4_grammar(1)
    tokens = [{"token": ch, "logprob": -0.1 if i < 4 else 0.0} for i, ch in enumerate("firm,2,hold")]
    assert cc.v4_probs(tokens) == [pytest.approx(math.exp(-0.4))]


def test_a_face_that_colors_the_whole_face_is_worn_as_said_only_when_the_model_is_surer():
    """From FACE_MIN_P a face is worn as the model says it; angry and fear (the whole face flushed or shaded when wrong)
    from FACE_MIN_P_FOR."""
    beat = lambda face, fp: {"n": 1, "feel": face, "lv": 2, "cue": "none", "face": face, "act": "none", "fp": fp}  # noqa: E731
    level = lambda face, fp: cc.to_line_v2({"who": "me", "text": "그래."}, {"beats": [beat(face, fp)]})["beats"][0]["intensity"]  # noqa: E731
    assert level("joy", 0.65) == cc.V2_LEVELS[2] and level("joy", 0.55) == cc.PLAIN_LEVEL
    assert level("angry", 0.65) == level("fear", 0.65) == cc.PLAIN_LEVEL and level("angry", 0.75) == cc.V2_LEVELS[2]


def test_an_unsure_face_with_an_emoji_takes_the_emojis():
    label = {"beats": [{"n": 1, "feel": "joy", "lv": 2, "cue": "none", "face": "joy", "act": "none", "fp": 0.3}]}
    line = cc.to_line_v2({"who": "me", "text": "괜찮아 😢"}, label)
    assert line["beats"][0]["emotion"] == "sad" and line["beats"][0]["intensity"] == 0.7
    sure = cc.to_line_v2({"who": "me", "text": "괜찮아 😢"}, {"beats": [{**label["beats"][0], "fp": 0.9}]})
    assert sure["beats"][0]["emotion"] == "joy"


def test_v6_is_asked_with_the_gestures_and_the_actor_takes_the_kept_ones(v2):
    """Asked with PROMPT_V6, the message's v6 grammar and the alternatives' probabilities (lv_mean); each sentence's
    gesture with how sure the model is ("cue_p") and whether the actor takes it ("cue_kept": no threshold, so the
    unsure wave is done; the hand on the chest with a loving face and the wink are not)."""
    url, seen = v2
    text = "안녕! 나 생일 까먹었어… 괜찮아 ㅋㅋ"
    got = cc.classify_message(text, url=url, fmt="v6")
    ask = seen[0]
    assert ask["messages"][0]["content"] == cc.PROMPT_V6 and ask["grammar"] == cc.v6_grammar(3)
    assert ask["top_logprobs"] == 20 and ask["max_tokens"] == 12 + 11 * 3 and "lora" not in ask
    assert got["format"] == "v6" and "v6" in cc.V2_FORMATS
    assert [(b["face"], b["cue"]) for b in got["beats"]] == [("joy", "wave"), ("love", "chest"), ("joy", "wink")]
    assert got["beats"][0]["cue_p"] == pytest.approx(0.3, abs=0.01) and [b["fp"] for b in got["beats"]] == [1.0] * 3
    assert [b["cue_kept"] for b in got["beats"]] == ["wave", "none", "none"]
    line = cc.to_line("other", text, got)
    assert [b["cue"] for b in line["beats"]] == ["wave", "none", "none"] and line["hidden"]["emotion"] == "sad"
    beat = cc.classify_sentence([("안녕!", {"face": "joy", "act": "none", "lv": 2, "cue": "wave"})], "근데 좀 슬퍼.",
                                url=url, fmt="v6")
    assert seen[-1]["messages"][-1]["content"] == "앞: 1: 안녕! → joy,2,wave\n이번: 2: 근데 좀 슬퍼."
    assert seen[-1]["grammar"] == cc.v6_grammar(1) and beat["n"] == 2 and beat["cue"] == "chest"


def test_a_sentence_the_talk_carries_off_is_read_as_it_is_alone_when_asked(v2):
    """After a loving talk the model read a threat as loving, unsure of it; alone it is angry and sure. Unless asked
    (alone=True) the model is asked once and the reading after the talk stands (2026-10-21: in real conversations the
    reading alone gained nothing). Asked, the reading alone stands (ALONE_SURE, TALK_UNSURE), and the model is asked
    again only for a message it was unsure of."""
    url, seen = v2
    text, talk = "한 번만 더 그러면 진짜 화낼 거야.", [(False, "오늘 진짜 고마웠어.")]
    once = cc.classify_message(text, url=url, fmt="v6", context=talk)
    assert len(seen) == 1 and not once["beats"][0].get("alone") and once["beats"][0]["face"] != "angry"
    got = cc.classify_message(text, url=url, fmt="v6", context=talk, alone=True)
    assert (got["beats"][0]["face"], got["beats"][0]["alone"]) == ("angry", True) and len(seen) == 3
    assert seen[1]["messages"][-1]["content"].startswith("앞 대화:") and not seen[2]["messages"][-1]["content"].startswith("앞 대화:")
    assert cc.to_line("me", text, got)["beats"][0]["emotion"] == "angry"
    sure = cc.classify_message("안녕! 반가워.", url=url, fmt="v6", context=talk, alone=True)  # (sure after the talk: asked once)
    assert len(seen) == 4 and not any(b.get("alone") for b in sure["beats"])
    assert cc.classify_message(text, url=url, fmt="v6")["beats"][0]["face"] == "angry" and len(seen) == 4  # (kept)


def test_the_reading_after_the_talk_stands_unless_the_one_alone_is_sure_and_far():
    talk = {"beats": [{"n": 1, "face": "love", "act": "none", "lv": 2, "fp": 0.4},
                      {"n": 2, "face": "worry", "act": "none", "lv": 2, "fp": 0.3},
                      {"n": 3, "face": "joy", "act": "none", "lv": 2, "fp": 0.9}], "hidden": {"feel": "none", "n": 0}}
    alone = {"beats": [{"n": 1, "face": "angry", "act": "none", "lv": 2, "fp": 0.85},   # not sure enough
                       {"n": 2, "face": "fear", "act": "none", "lv": 2, "fp": 0.99},    # near: fear and worry
                       {"n": 3, "face": "angry", "act": "none", "lv": 2, "fp": 0.99}]}  # the talk's was sure
    assert cc.by_itself(talk, alone) == talk
    alone["beats"][0]["fp"] = cc.ALONE_SURE
    got = cc.by_itself(talk, alone)
    assert [b["face"] for b in got["beats"]] == ["angry", "worry", "joy"] and got["beats"][0]["alone"]
    assert cc.near_faces("worry", "fear") and cc.near_faces("joy", "calm") and not cc.near_faces("love", "angry")


def test_a_v6_gesture_with_no_probability_a_held_feeling_or_an_unsure_face():
    """No threshold: a gesture with no probability (a server without logprobs) is done. A held feeling keeps its
    gesture (the look down is how it is held). A face the model is unsure of, with an emoji, takes the emoji's face and
    no gesture, as v4."""
    nod = {"n": 1, "feel": "neutral", "lv": 1, "cue": "nod", "face": "calm", "act": "none", "hold": False}
    assert cc.to_line_v2({"who": "me", "text": "응."}, {"beats": [nod]})["beats"][0]["cue"] == "nod"
    held, = cc.v6_parse("sad,1,look_down,hold", 1)["beats"]
    assert (held["cue"], held["hold"]) == ("look_down", True)
    beat = cc.to_line_v2({"who": "me", "text": "됐어."}, {"beats": [held]})["beats"][0]
    assert (beat["cue"], beat["hold"]) == ("look_down", True)
    unsure = {**nod, "feel": "joy", "face": "joy", "cue": "wave", "fp": 0.3, "cue_p": 0.9}
    beat = cc.to_line_v2({"who": "me", "text": "괜찮아 😢"}, {"beats": [unsure]})["beats"][0]
    assert beat["emotion"] == "sad" and beat["cue"] == "none"


def test_a_v6_face_the_model_is_unsure_of_is_worn_mildly_and_its_gesture_still_done():
    """Unlike v4's recipes (no gesture at PLAIN_LEVEL), the model's own gesture stays with an unsure face: people
    rated the gestures apart from the faces, and of the kept ones on a face under FACE_MIN_P none read wrong (gemma-c2:
    8, 5 fitting, 3 fine; tokki-models shared/results/cue_rating_gemma-c2e2.json)."""
    unsure = {"n": 1, "feel": "thanks", "lv": 2, "cue": "chest", "face": "worry", "act": "thank", "hold": False,
              "fp": 0.319, "cue_p": 0.8}
    beat = cc.to_line_v2({"who": "me", "text": "thank you, i owe you one"}, {"beats": [unsure]})["beats"][0]
    assert beat["intensity"] == cc.PLAIN_LEVEL and beat["cue"] == "chest"
