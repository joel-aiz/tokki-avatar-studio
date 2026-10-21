//! What the acting model is asked of a message and how its answer is read, against Python's own (engine/fixtures/out/judge,
//! written by pipeline/engine_bundle.py judge_fixtures from pipeline/chat_classify.py).
mod common;

use avatar_engine::chat::{Chat, Labels, Who};
use avatar_engine::feeling::{BeatIn, EmotionIn};
use avatar_engine::judge::{self, Format, Judged, Token, ANSWER_MAX, TOKENS_MAX};
use avatar_engine::{Bundle, EngineError};
use serde_json::Value;

fn judge_file(name: &str) -> Value {
    let path = common::out_dir().join("judge").join(name);
    serde_json::from_slice(&std::fs::read(&path).unwrap_or_else(|_| panic!("no judge/{name}: run engine/scripts/fixtures.sh"))).unwrap()
}

fn context_of(case: &Value) -> Vec<(bool, String)> {
    case["context"].as_array().unwrap().iter().map(|c| (c[0].as_bool().unwrap(), c[1].as_str().unwrap().to_string())).collect()
}

/// The format a case was asked and answered in ("v4" when it says none).
fn format_of(case: &Value) -> Format {
    match case["format"].as_str() {
        None | Some("v4") => Format::V4,
        Some("v6") => Format::V6,
        Some(other) => panic!("a case in format {other}"),
    }
}

fn tokens_of(case: &Value) -> Option<Vec<Token>> {
    case["tokens"].as_array().map(|tokens| tokens.iter().map(|t| Token { piece: t[0].as_str().unwrap().to_string(), logprob: t[1].as_f64().unwrap() }).collect())
}

// ---------------------------------------------------------------- the request
#[test]
fn a_request_is_what_the_classifier_sends_the_server() {
    let shared = common::shared();
    let cases = judge_file("requests.json");
    let cases = cases.as_array().unwrap();
    let (mut asked, mut none, mut with_context, mut capped, mut v6) = (0, 0, 0, 0, 0);
    for case in cases {
        let text = case["text"].as_str().unwrap();
        let context = context_of(case);
        let format = format_of(case);
        v6 += (format == Format::V6) as usize;
        let got = judge::request(&shared.rules, format, text, &context).unwrap_or_else(|e| panic!("{text:?}: {e}"));
        let want = &case["request"];
        match (got, want.is_null()) {
            (None, true) => none += 1,
            (Some(got), false) => {
                assert_eq!(got.system, want["system"].as_str().unwrap(), "{text:?}: system");
                assert_eq!(got.user, want["content"].as_str().unwrap(), "{text:?}: user");
                assert_eq!(got.grammar, want["grammar"].as_str().unwrap(), "{text:?}: grammar");
                assert_eq!(u64::from(got.max_tokens), want["maxTokens"].as_u64().unwrap(), "{text:?}: max_tokens");
                assert_eq!(u64::from(got.count), want["count"].as_u64().unwrap(), "{text:?}: count");
                asked += 1;
                with_context += !context.is_empty() as usize;
                capped += (got.count as usize == shared.rules.max_beats) as usize;
            }
            (got, _) => panic!("{text:?}: {got:?}, Python's request {want}"),
        }
    }
    assert!(asked > 800 && none >= 20 && with_context > 500 && capped >= 4 && 2 * v6 == cases.len(), "{asked} asked, {none} without a sentence, {with_context} with context, {capped} at the most, {v6} in v6");
    println!("judge/requests.json: {} requests compared ({asked} asked, {none} without a sentence, {with_context} with context, {capped} cut at {} sentences; {v6} in v6)", cases.len(), shared.rules.max_beats);
}

/// The start a runner reads ahead (`talk_start`) is the start of every request after that talk: the same system text and a
/// user text that opens with it (Python's requests, with their talk before), and there is none without a talk.
#[test]
fn the_talk_read_ahead_is_the_start_of_the_request() {
    let shared = common::shared();
    let cases = judge_file("requests.json");
    let mut checked = 0;
    for case in cases.as_array().unwrap().iter().filter(|c| !c["request"].is_null()) {
        let (context, format) = (context_of(case), format_of(case));
        let start = judge::talk_start(&shared.rules, format, &context).unwrap();
        let Some((system, user)) = start else {
            assert!(context.is_empty(), "{}: a talk before and nothing to read ahead", case["text"]);
            continue;
        };
        assert_eq!(system, case["request"]["system"].as_str().unwrap());
        let content = case["request"]["content"].as_str().unwrap();
        assert!(content.starts_with(&user) && content.len() > user.len(), "{}: the request opens with the talk read ahead", case["text"]);
        checked += 1;
    }
    assert!(checked > 500, "{checked} requests with a talk");
}

/// The budget a runner is given holds the longest answer the grammar allows (the reviewer's count with this model's
/// vocabulary: a beat line up to 11 tokens, so 12 per sentence, plus the hidden and category lines and the end token).
#[test]
fn the_budget_for_a_runner_holds_the_longest_answer_of_every_sentence_count() {
    let shared = common::shared();
    // (a v6 beat line adds its gesture: a comma and a word, up to 3 tokens more)
    for (format, per, longest) in [(Format::V4, 8, 12), (Format::V6, 11, 15)] {
        for count in 1..=shared.rules.max_beats {
            let text = (1..=count).map(|k| format!("문장 {k}번이야.")).collect::<Vec<_>>().join(" ");
            let request = judge::request(&shared.rules, format, &text, &[]).unwrap().unwrap();
            assert_eq!(request.count as usize, count, "{text}");
            assert_eq!(request.max_tokens, 12 + per * count as u32, "Python's budget stays as it is");
            assert_eq!(request.run_tokens, 2 * request.max_tokens + 16);
            assert!(request.run_tokens as usize >= longest * count + 16 && request.run_tokens > request.max_tokens, "{count} sentences: {}", request.run_tokens);
        }
    }
}

#[test]
fn a_request_that_cannot_be_made_is_an_error_without_the_text() {
    let shared = common::shared();
    let rules = &shared.rules;
    // a tag without a name before words
    let secret = "[ ] 비밀번호는 12345 입니다";
    let error = judge::request(rules, Format::V4, secret, &[]).unwrap_err();
    assert!(matches!(&error, EngineError::Input(_)) && !error.to_string().contains("12345"), "{error}");
    // a message, or one before it, that is too long
    let long = "가".repeat(avatar_engine::chat::TEXT_MAX + 1);
    assert!(matches!(judge::request(rules, Format::V6, &long, &[]), Err(EngineError::Input(_))));
    assert!(matches!(judge::request(rules, Format::V4, "안녕", &[(true, long.clone())]), Err(EngineError::Input(_))));
    // (only the messages the model sees are looked at: older ones are not)
    let context: Vec<(bool, String)> = std::iter::once((true, long)).chain((0..rules.context_max).map(|k| (k % 2 == 0, format!("{k}번째")))).collect();
    let request = judge::request(rules, Format::V4, "안녕", &context).unwrap().unwrap();
    assert_eq!(request.user, "앞 대화:\n나: 0번째\n상대: 1번째\n나: 2번째\n이번 메시지:\n1: 안녕");
    // no sentence: nothing to ask
    assert_eq!(judge::request(rules, Format::V6, "  ", &[]).unwrap(), None);
}

// ---------------------------------------------------------------- the answer
fn same(got: f64, want: f64, what: &str) {
    assert!((got - want).abs() <= 1e-12, "{what}: {got} want {want}");
}

fn name(emotion: &Option<EmotionIn>) -> &str {
    match emotion {
        Some(EmotionIn::Name(name)) => name,
        other => panic!("an emotion that is no name: {other:?}"),
    }
}

/// Labels against the line Python made of them (to_line): the beats one by one, the hidden feeling, and nothing else.
fn same_line(labels: &Labels, line: &Value, label: &str) {
    assert!(labels.emotion.is_none() && labels.intensity.is_none() && labels.reaction.is_none(), "{label}: only beats and a hidden feeling");
    let want = line["beats"].as_array().unwrap_or_else(|| panic!("{label}: a line with beats"));
    let beats = labels.beats.as_ref().unwrap();
    assert_eq!(beats.len(), want.len(), "{label}: beats");
    for (k, (got, want)) in beats.iter().zip(want).enumerate() {
        let at = format!("{label} beat {k}");
        match (got, want.is_null()) {
            (None, true) => {}
            (Some(BeatIn { emotion, intensity, cue, face, act, sure, hold }), false) => {
                assert_eq!(name(emotion), want["emotion"].as_str().unwrap(), "{at}: emotion");
                same(intensity.unwrap(), want["intensity"].as_f64().unwrap(), &format!("{at}: intensity"));
                assert_eq!(cue.as_deref(), want["cue"].as_str(), "{at}: cue");
                assert_eq!(face.as_deref(), want["face"].as_str(), "{at}: face");
                assert_eq!(act.as_deref(), want["act"].as_str(), "{at}: act");
                match (sure, want["sure"].as_f64()) {
                    (None, None) => {}
                    (Some(got), Some(want)) => same(*got, want, &format!("{at}: sure")),
                    (got, want) => panic!("{at}: sure {got:?}, Python {want:?}"),
                }
                assert_eq!(*hold, want["hold"].as_bool(), "{at}: hold");
            }
            (got, _) => panic!("{at}: {got:?}, Python {want}"),
        }
    }
    match (&labels.hidden, line.get("hidden")) {
        (None, None) => {}
        (Some(got), Some(want)) => {
            assert_eq!((got.emotion.as_str(), got.n), (want["emotion"].as_str().unwrap(), want["n"].as_i64().unwrap()), "{label}: hidden");
        }
        (got, want) => panic!("{label}: hidden {got:?}, Python {want:?}"),
    }
}

/// A judgement against Python's case: its label and the line made of it.
fn same_judged(judged: &Judged, case: &Value, label: &str) {
    let line = &case["line"];
    let source = case["label"]["source"].as_str().unwrap();
    if source == "rule" {
        assert_eq!((judged.labels.as_ref(), judged.blocked, judged.category.as_str(), judged.severity), (None, false, "none", 0), "{label}: unreadable");
        assert!(line.get("beats").is_none() && line.get("blocked").is_none(), "{label}");
        return;
    }
    assert_eq!(judged.category, case["label"]["category"].as_str().unwrap(), "{label}: category");
    assert_eq!(u64::from(judged.severity), case["label"]["severity"].as_u64().unwrap(), "{label}: severity");
    assert_eq!(judged.blocked, line["blocked"].as_bool() == Some(true), "{label}: blocked");
    match &judged.labels {
        None => assert!(judged.blocked, "{label}: no labels, not blocked"),
        Some(labels) => {
            assert!(!judged.blocked, "{label}");
            same_line(labels, line, label);
        }
    }
}

#[test]
fn an_answer_is_read_as_the_studio_reads_the_models() {
    let shared = common::shared();
    let cases = judge_file("answers.json");
    let cases = cases.as_array().unwrap();
    let (mut read, mut rule, mut blocked, mut raised, mut emoji, mut hidden, mut near_edge, mut below, mut above) = (0, 0, 0, 0, 0, 0, 0, 0, 0);
    let (mut gestures, mut left_out) = (0, 0);
    for (k, case) in cases.iter().enumerate() {
        let (text, answer) = (case["text"].as_str().unwrap(), case["answer"].as_str().unwrap());
        let label = format!("case {k} ({} {}{}) {answer:?}", case["format"].as_str().unwrap(), case["kind"].as_str().unwrap(), case["name"].as_str().map(|n| format!(", {n}")).unwrap_or_default());
        let tokens = tokens_of(case);
        let got = judge::read(&shared.rules, format_of(case), text, answer, tokens.as_deref());
        if case["label"] == "error" {
            // (Python raises ValueError: an int() of a digit it cannot read)
            match got {
                Err(EngineError::Input(message)) => assert!(!message.contains(answer) && !message.contains(text), "{label}: the error carries the answer"),
                other => panic!("{label}: Python raised {}, got {other:?}", case["error"]),
            }
            raised += 1;
            continue;
        }
        let judged = got.unwrap_or_else(|e| panic!("{label}: {e}"));
        same_judged(&judged, case, &label);
        match (&judged.labels, judged.blocked) {
            (None, true) => blocked += 1,
            (None, false) => rule += 1,
            (Some(labels), _) => {
                read += 1;
                hidden += labels.hidden.is_some() as usize;
                for (j, beat) in labels.beats.iter().flatten().enumerate().filter_map(|(j, b)| Some((j, b.as_ref()?))) {
                    // (a gesture the model gave: taken, or left out as people rated it)
                    let said = case["label"]["beats"].as_array().unwrap().iter().find(|b| b["n"].as_u64() == Some(j as u64 + 1)).and_then(|b| b["cue"].as_str()).filter(|c| *c != "none");
                    gestures += (said.is_some() && beat.cue.as_deref() == said) as usize;
                    left_out += (said.is_some() && beat.cue.as_deref() == Some("none")) as usize;
                    // (an emoji's face: the model was unsure of its own, so Python's label has a sureness the line has not)
                    let sureness = case["label"]["beats"].as_array().unwrap().iter().find(|b| b["n"].as_u64() == Some(j as u64 + 1)).map(|b| b["fp"].is_null());
                    emoji += (beat.sure.is_none() && sureness == Some(false)) as usize;
                    if let Some(fp) = beat.sure {
                        // (about the sureness the face is worn as said from: FACE_MIN_P, FACE_MIN_P_FOR)
                        let edge = beat.face.as_ref().and_then(|f| shared.rules.face_min_p_for.get(f)).copied().unwrap_or(shared.rules.face_min_p);
                        near_edge += ((edge - 0.0001..=edge + 0.0001).contains(&fp)) as usize;
                        below += (fp < edge) as usize;
                        above += (fp >= edge) as usize;
                    }
                }
            }
        }
    }
    assert!(read > 650 && rule >= 20 && blocked >= 35 && raised >= 3 && emoji >= 10 && hidden >= 60 && near_edge >= 9 && below > 150 && above > 500 && gestures > 100 && left_out > 50,
            "{read} read, {rule} unreadable, {blocked} held back, {raised} errors, {emoji} emoji beats, {hidden} hidden, {near_edge} at the edge, {below} below, {above} above, {gestures} gestures taken, {left_out} left out");
    println!("judge/answers.json: {} answers compared ({read} read, {rule} unreadable, {blocked} held back, {raised} errors; {hidden} with a hidden feeling, {emoji} emoji beats; sureness {below} below and {above} at or above the face's threshold, {near_edge} within 0.0001 of it; v6 gestures {gestures} taken, {left_out} left out)", cases.len());
}

/// The models' real answers (engine/fixtures/judge_recorded.json of the v5 model, judge_recorded_v6.json of the Gemma
/// base with the acting adapter, recorded by tools/record_judge.py): the request the engine makes is the one Python
/// makes and the one that was sent to the server; the answer is read as Python reads it.
#[test]
fn the_recorded_answers_of_the_model_are_read_as_python_reads_them() {
    for name in ["recorded_lines.json", "recorded_lines_v6.json"] {
        recorded_answers_are_read_as_python_reads_them(name);
    }
}

fn recorded_answers_are_read_as_python_reads_them(name: &str) {
    let shared = common::shared();
    let cases = judge_file(name);
    let cases = cases.as_array().unwrap();
    let (mut beats, mut unsure, mut hidden, mut blocked, mut interjections, mut gestures) = (0, 0, 0, 0, 0, 0);
    for case in cases {
        let (id, text, answer) = (case["id"].as_str().unwrap(), case["text"].as_str().unwrap(), case["answer"].as_str().unwrap());
        // the request: the engine's, Python's and the recorded one agree in every field (none for interjections alone,
        // acted as listed: the record asked before they were)
        let format = format_of(case);
        let got = judge::request(&shared.rules, format, text, &context_of(case)).unwrap_or_else(|e| panic!("{id}: {e}"));
        let Some(got) = got else {
            assert!(case["request"].is_null() && case["recorded"].is_object(), "{id}: no request, and Python makes one");
            interjections += 1;
            let judged = judge::read(&shared.rules, format, text, answer, tokens_of(case).as_deref()).unwrap_or_else(|e| panic!("{id}: {e}"));
            same_judged(&judged, case, id);
            continue;
        };
        for (whose, want) in [("Python", &case["request"]), ("the record", &case["recorded"])] {
            assert_eq!(got.system, want["system"].as_str().unwrap(), "{id}: system ({whose})");
            assert_eq!(got.user, want["user"].as_str().unwrap(), "{id}: user ({whose})");
            assert_eq!(got.grammar, want["grammar"].as_str().unwrap(), "{id}: grammar ({whose})");
            assert_eq!(u64::from(got.max_tokens), want["max_tokens"].as_u64().unwrap(), "{id}: max_tokens ({whose})");
            assert_eq!(u64::from(got.count), want["count"].as_u64().unwrap(), "{id}: count ({whose})");
        }
        // the answer
        let tokens = tokens_of(case);
        let judged = judge::read(&shared.rules, format, text, answer, tokens.as_deref()).unwrap_or_else(|e| panic!("{id}: {e}"));
        same_judged(&judged, case, id);
        blocked += judged.blocked as usize;
        if let Some(labels) = &judged.labels {
            hidden += labels.hidden.is_some() as usize;
            for beat in labels.beats.iter().flatten().flatten() {
                beats += 1;
                unsure += beat.sure.is_some_and(|p| p < 0.5) as usize;
                gestures += beat.cue.as_deref().is_some_and(|c| c != "none") as usize;
            }
        }
    }
    // (the v5 model holds a feeling in now and then; the Gemma one did not in these sixty, and it gives gestures)
    let v6 = name.contains("v6");
    assert!(cases.len() == 60 && blocked == 3 && unsure > 0 && interjections == 2 && (v6 || hidden > 0) && (gestures > 0) == v6,
            "{name}: {} cases, {blocked} held back, {unsure} unsure beats, {hidden} hidden, {interjections} interjections alone, {gestures} gestures", cases.len());
    println!("judge/{name}: {} recorded answers compared ({beats} beats, {unsure} with sureness below 0.5, {hidden} with a hidden feeling, {blocked} held back, {gestures} gestures)", cases.len());
}

/// A message read after the talk and, where the model was unsure of a sentence, alone (chat_classify.by_itself): the
/// engine asks alone where Python does, with the request it makes of the message alone, and reads the two answers as
/// Python reads them (judge/alone.json: the sentence carried off read alone, a near face, a sure reading, no talk, a
/// message held back, an answer alone that cannot be read or has no tokens, a hidden feeling, an emoji, an act).
#[test]
fn a_sentence_the_talk_carried_off_is_read_as_it_is_alone() {
    let shared = common::shared();
    let rules = &shared.rules;
    let cases = judge_file("alone.json");
    let cases = cases.as_array().unwrap();
    let mut switched = 0;
    for case in cases {
        let (name, text, answer, alone) =
            (case["name"].as_str().unwrap(), case["text"].as_str().unwrap(), case["answer"].as_str().unwrap(), case["aloneAnswer"].as_str().unwrap());
        let tokens = tokens_of(case);
        let alone_tokens: Option<Vec<Token>> = case["aloneTokens"].as_array()
            .map(|tokens| tokens.iter().map(|t| Token { piece: t[0].as_str().unwrap().to_string(), logprob: t[1].as_f64().unwrap() }).collect());
        let format = format_of(case);
        let asked = judge::alone_request(rules, format, text, &context_of(case), answer, tokens.as_deref()).unwrap();
        assert_eq!(asked.is_some(), case["asksAlone"].as_bool().unwrap(), "{name}: asks alone");
        if let Some(asked) = &asked {
            assert_eq!(Some(asked.clone()), judge::request(rules, format, text, &[]).unwrap(), "{name}: the request alone");
        }
        let judged = judge::read_with_alone(rules, format, text, answer, tokens.as_deref(), asked.as_ref().map(|_| (alone, alone_tokens.as_deref()))).unwrap();
        same_judged(&judged, case, name);
        switched += case["label"]["beats"].as_array().is_some_and(|beats| beats.iter().any(|b| b["alone"] == true)) as usize;
    }
    assert!(cases.len() == 15 && switched == 7, "{} cases, {switched} read alone", cases.len());
}

#[test]
fn a_broken_answer_ends_without_a_panic() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let rules = &bundle.shared.rules;
    let eight = "하나. 둘. 셋. 넷. 다섯. 여섯. 일곱. 여덟.";
    let texts = ["안녕", "안녕. 잘 지냈어? 😊", "", "[ ] x", eight, "가나. 다라 😡"];
    let pieces = ["joy", ",", "2", "\n", "h", "c", "hold", "²", "٣", " ", "\r\n", "\u{85}", "sexual", "ask", "wave"];
    // every combination of up to three pieces, as an answer with the same pieces as tokens, and without tokens
    let mut answers = vec![String::new()];
    for _ in 0..3 {
        let next: Vec<String> = answers.iter().flat_map(|a| pieces.iter().map(move |p| format!("{a}{p}"))).collect();
        answers.extend(next);
        answers.sort();
        answers.dedup();
    }
    let logprobs = [0.0, -1e9, -1e-300, -0.5, -20.0, f64::NEG_INFINITY, f64::INFINITY, f64::NAN, 800.0];
    let (mut compared, mut said) = (0, 0);
    for (t, text) in texts.iter().enumerate() {
        for (a, answer) in answers.iter().enumerate() {
            let chars: Vec<char> = answer.chars().collect();
            let lp = |k: usize| logprobs[(k + a + t) % logprobs.len()];
            let variants: Vec<Option<Vec<Token>>> = vec![
                None,
                Some(vec![]),
                // the whole answer in one piece
                Some(vec![Token { piece: answer.clone(), logprob: -0.5 }]),
                // one token per character, and many tiny pieces (two characters, shifted by one) across the line breaks
                Some(chars.iter().enumerate().map(|(k, c)| Token { piece: c.to_string(), logprob: lp(k) }).collect()),
                Some(chars.windows(2).enumerate().map(|(k, w)| Token { piece: w.iter().collect(), logprob: lp(k) }).collect()),
                // pieces that are not the answer's, and empty ones
                Some(vec![Token { piece: "joy,\n,,1\n\n".into(), logprob: lp(0) }, Token { piece: String::new(), logprob: lp(1) }, Token { piece: answer.chars().rev().collect(), logprob: lp(2) }]),
            ];
            // (the token variants on every third answer: the run stays short in a debug build)
            // (the token variants on every third answer: the run stays short in a debug build; v6 on every second)
            for (v, with) in variants.iter().enumerate().filter(|(v, _)| *v < 3 || (a + v) % 3 == 0) {
                let format = if (a + v) % 2 == 0 { Format::V6 } else { Format::V4 };
                if let Ok(judged) = judge::read(rules, format, text, answer, with.as_deref()) {
                    assert!(!(judged.labels.is_some() && judged.blocked));
                    // (whatever the numbers: the labels read can be said)
                    if let Some(labels) = judged.labels {
                        said += 1;
                        if said % 40 == 0 {
                            assert!(Chat::new(&bundle).say(Who::Me, text, None, Some(labels)).is_ok());
                        }
                    }
                }
                compared += 1;
            }
        }
    }
    assert!(compared > 40_000);
    println!("{compared} broken answers read without a panic");
}

#[test]
fn what_python_raises_and_what_the_engine_refuses() {
    let shared = common::shared();
    let rules = &shared.rules;
    let read = |answer: &str, tokens: Option<&[Token]>| judge::read(rules, Format::V4, "안녕", answer, tokens);
    // a digit int() cannot read: the hidden n, the severity and a level
    for answer in ["joy,1\nh,joy,²", "joy,1\nc,hate,²", "joy,²"] {
        assert!(matches!(read(answer, None), Err(EngineError::Input(_))), "{answer:?}");
    }
    // ...and ones it can, of other scripts
    assert_eq!(read("joy,٣", None).unwrap().labels.unwrap().beats.unwrap()[0].as_ref().unwrap().intensity, Some(1.0));
    // a number too large to count is still a number: a level that is none, a hidden feeling nowhere
    assert_eq!(read("joy,99999999999999999999999", None).unwrap().labels, None);
    assert_eq!(read("joy,1\nh,joy,99999999999999999999999", None).unwrap().labels.unwrap().hidden, None);
    assert_eq!(read("joy,1\nc,hate,99999999999999999999999", None).unwrap().severity, u32::MAX);
    // too long an answer, too many tokens, and a text of tokens too long
    assert!(matches!(read(&"a".repeat(ANSWER_MAX + 1), None), Err(EngineError::Input(_))));
    assert!(read(&"a".repeat(ANSWER_MAX), None).is_ok());
    let token = |lp: f64| Token { piece: "joy".into(), logprob: lp };
    let many = vec![token(-1.0); TOKENS_MAX + 1];
    assert!(matches!(read("joy,1", Some(&many)), Err(EngineError::Input(_))));
    assert!(read("joy,1", Some(&many[1..])).is_ok());
    let wide = vec![Token { piece: "가".repeat(ANSWER_MAX + 1), logprob: -1.0 }; 2];
    assert!(matches!(read("joy,1", Some(&wide)), Err(EngineError::Input(_))));
    // log probabilities: -inf is a probability of 0, a positive one a probability above 1 (as Python gives); a sureness
    // that is NaN or infinite (+inf, or a finite sum too large for exp) makes the answer unreadable, not an error: the
    // labels `read` returns are always ones `say` takes
    let sure = |lp: f64| -> Option<f64> {
        let judged = read("joy,1", Some(&[token(lp), Token { piece: ",1".into(), logprob: 0.0 }])).unwrap();
        assert!(!judged.blocked);
        judged.labels.map(|labels| labels.beats.unwrap()[0].as_ref().unwrap().sure.unwrap())
    };
    assert_eq!(sure(f64::NEG_INFINITY), Some(0.0));
    assert_eq!(sure(0.5), Some(1.649));
    for lp in [f64::NAN, f64::INFINITY, 800.0] {
        assert_eq!(sure(lp), None, "{lp}");
    }
    // +inf and -inf together are Python's NaN
    let both = read("joy,1", Some(&[Token { piece: "jo".into(), logprob: f64::INFINITY }, Token { piece: "y,1".into(), logprob: f64::NEG_INFINITY }])).unwrap();
    assert_eq!((both.labels, both.blocked), (None, false));
    // a NaN no label's text overlaps changes nothing; a held back answer stays held back whatever its numbers
    let apart = read("joy,1", Some(&[token(-0.5), Token { piece: ",1".into(), logprob: f64::NAN }])).unwrap();
    assert!(apart.labels.is_some());
    let held = read("joy,1\nc,hate,2", Some(&[token(f64::NAN)])).unwrap();
    assert_eq!((held.blocked, held.labels, held.category.as_str(), held.severity), (true, None, "hate", 2));
    // the labels of a sureness that is read can be said
    let mut chat = Chat::new(&Bundle::from_files(&common::bundle_files()).unwrap());
    chat.say(Who::Me, "안녕", None, read("joy,1", Some(&[token(-0.5), Token { piece: ",1".into(), logprob: 0.0 }])).unwrap().labels).unwrap();
    // a message too long
    assert!(matches!(judge::read(rules, Format::V6, &"가".repeat(avatar_engine::chat::TEXT_MAX + 1), "joy,1", None), Err(EngineError::Input(_))));
}

/// Every error `read` can return, with a marker in the message, the answer and a token's piece: none of the three is in
/// the error's text.
#[test]
fn the_errors_of_read_never_carry_what_they_were_given() {
    let shared = common::shared();
    let rules = &shared.rules;
    let marker = "비밀표식";
    let piece = |p: &str| Token { piece: p.to_string(), logprob: -1.0 };
    let long = |p: &str, n: usize| format!("{p}{}", "a".repeat(n));
    let cases: Vec<(String, String, Vec<Token>)> = vec![
        // a digit int() cannot read: in a level, a hidden n and a severity (the marker is in the same line)
        (format!("안녕 {marker}"), format!("{marker}\njoy,²"), vec![piece(marker)]),
        (format!("안녕 {marker}"), format!("{marker}\njoy,1\nh,joy,²"), vec![piece(marker)]),
        (format!("안녕 {marker}"), format!("{marker}\njoy,1\nc,hate,²"), vec![piece(marker)]),
        // sizes
        (format!("안녕 {marker}"), long(marker, ANSWER_MAX), vec![piece(marker)]),
        (format!("안녕 {marker}"), format!("joy,1 {marker}"), vec![piece(marker); TOKENS_MAX + 1]),
        (format!("안녕 {marker}"), format!("joy,1 {marker}"), vec![piece(&long(marker, ANSWER_MAX)); 2]),
        (long(marker, avatar_engine::chat::TEXT_MAX), format!("joy,1 {marker}"), vec![piece(marker)]),
        // a text the actor cannot read
        (format!("[ ] {marker}"), format!("joy,1 {marker}"), vec![piece(marker)]),
    ];
    for (k, (text, answer, tokens)) in cases.iter().enumerate() {
        let format = if k % 2 == 0 { Format::V4 } else { Format::V6 };
        let Err(error) = judge::read(rules, format, text, answer, Some(tokens)) else { panic!("case {k} is not an error") };
        assert!(matches!(error, EngineError::Input(_)), "case {k}");
        assert!(!error.to_string().contains(marker), "case {k}: {error}");
    }
}

// ---------------------------------------------------------------- the chats
#[test]
fn judged_messages_are_said_and_the_plans_are_pythons() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let rules = &bundle.shared.rules;
    let chats = judge_file("chats.json");
    let chats = chats.as_array().unwrap();
    let (mut messages, mut said, mut dropped, mut unread, mut lines, mut keys) = (0, 0, 0, 0, 0, 0);
    for chat in chats {
        let id = chat["id"].as_str().unwrap();
        let given = &chat["chat"];
        let mut live = Chat::with(&bundle, given.get("rate").and_then(Value::as_f64), given["at_once"].as_bool().unwrap_or(false), 0).unwrap();
        let (mut blocked, mut said_lines) = (Vec::new(), given["lines"].as_array().unwrap().iter());
        for (k, message) in chat["messages"].as_array().unwrap().iter().enumerate() {
            let (who, text, answer) = (message["who"].as_str().unwrap(), message["text"].as_str().unwrap(), message["answer"].as_str().unwrap());
            let tokens = tokens_of(message);
            let judged = judge::read(rules, format_of(chat), text, answer, tokens.as_deref()).unwrap_or_else(|e| panic!("{id}, message {}: {e}", k + 1));
            messages += 1;
            // the judgement is the case Python recorded for it
            same_judged(&judged, &chat["cases"][k], &format!("{id}, message {}", k + 1));
            if judged.blocked {
                blocked.push(k);
                dropped += 1;
                continue;
            }
            unread += judged.labels.is_none() as usize;
            let who = if who == "me" { Who::Me } else { Who::Other };
            // (the labels `read` made are the labels `say` takes, and they are the line Python made of them)
            let want = said_lines.next().unwrap_or_else(|| panic!("{id}: more lines said than Python's"));
            if let Some(labels) = &judged.labels {
                same_line(labels, want, &format!("{id}, message {}", k + 1));
            }
            live.say(who, text, None, judged.labels).unwrap_or_else(|e| panic!("{id}, message {}: {e}", k + 1));
            said += 1;
        }
        assert_eq!(blocked, chat["blocked"].as_array().unwrap().iter().map(|n| n.as_u64().unwrap() as usize).collect::<Vec<_>>(), "{id}: the held back");
        assert!(said_lines.next().is_none(), "{id}: fewer lines said than Python's");
        let (me, other) = live.plans_to(None).unwrap_or_else(|e| panic!("{id}: {e}"));
        let mut count = common::assert_plan(&me.to_json(), &chat["plans"]["me"], &format!("{id} (me)"));
        count.add(common::assert_plan(&other.to_json(), &chat["plans"]["other"], &format!("{id} (other)")));
        lines += 1;
        keys += count.keys + count.pulse_keys;
    }
    assert!(messages > 150 && said + dropped == messages && dropped >= 4 && unread >= 3);
    println!("judge/chats.json: {} chats compared, {messages} messages read ({said} said, {dropped} held back, {unread} unreadable and left to the word rules), {lines} x 2 plans of {keys} keys equal to 1e-9", chats.len());
}

/// An answer `read` cannot use may still hold a message back: `held_back` reads the category line leniently.
#[test]
fn an_answer_that_cannot_be_used_can_still_hold_the_message_back() {
    let shared = common::shared();
    let rules = &shared.rules;
    let held = |answer: &str| judge::held_back(rules, answer);
    assert_eq!(held("c,hate,3\njoy,²").as_deref(), Some("hate"));
    assert_eq!(held("c,hate,²").as_deref(), Some("hate"));
    assert_eq!(held("joy,²\nc,sexual").as_deref(), Some("sexual"));
    assert_eq!(held(" c , profanity , x ").as_deref(), Some("profanity"));
    assert_eq!(held(&format!("{}c,hate,2", "joy,1\n".repeat(8))).as_deref(), Some("hate"));
    for not in ["c,none,1", "c,unknown,1", "joy,1", "", "c", "h,joy,2"] {
        assert_eq!(held(not), None, "{not:?}");
    }
    // against the reference answers: held back where `read` holds back (same category), nowhere else
    let (mut blocked, mut other, mut lenient) = (0, 0, 0);
    for case in judge_file("answers.json").as_array().unwrap() {
        let (text, answer) = (case["text"].as_str().unwrap(), case["answer"].as_str().unwrap());
        let tokens = tokens_of(case);
        let Ok(judged) = judge::read(rules, format_of(case), text, answer, tokens.as_deref()) else { continue };
        match (judged.blocked, held(answer)) {
            (true, Some(category)) => {
                assert_eq!(category, judged.category, "{answer:?}");
                blocked += 1;
            }
            (false, None) => other += 1,
            // the one difference: a category line `read` ignores for its form (no or a non-number severity) that
            // `held_back` holds back by, by design
            (false, Some(_)) => {
                let malformed = answer.lines().any(|l| {
                    let parts: Vec<&str> = l.split(',').map(str::trim).collect();
                    parts[0] == "c" && !(parts.len() == 3 && !parts[2].is_empty() && parts[2].chars().all(|c| c.is_ascii_digit()))
                });
                // (or an answer without a beat, which `read` leaves to the word rules whatever its category line says)
                assert!(malformed || judged.labels.is_none(), "{answer:?}: read does not block, held_back does, and no category line is malformed");
                lenient += 1;
            }
            (true, None) => panic!("{answer:?}: read blocks, held_back does not"),
        }
    }
    assert!(blocked >= 40 && other > 750 && lenient >= 1, "{blocked} blocked, {other} not, {lenient} malformed category lines");
    // and an answer `read` errs on can be held back (the reference's digit it cannot read)
    assert!(judge::read(rules, Format::V4, "안녕", "joy,2\nc,hate,²", None).is_err());
    assert_eq!(held("joy,2\nc,hate,²").as_deref(), Some("hate"));
}

#[test]
fn the_start_margin_of_a_chat_is_its_rules() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let chat = Chat::new(&bundle);
    assert!((chat.start_margin() - 1.1).abs() < 1e-12, "{}", chat.start_margin());
    assert_eq!(chat.start_margin(), avatar_engine::chat::start_margin(&bundle.shared.rules));
}

#[test]
fn rules_the_judge_cannot_work_with_are_a_format_error() {
    let broken = |f: &dyn Fn(&mut Value)| {
        let mut files = common::bundle_files();
        let mut shared: Value = serde_json::from_slice(&files["shared.json"]).unwrap();
        f(&mut shared["rules"]);
        files.insert("shared.json".to_string(), serde_json::to_vec(&shared).unwrap());
        matches!(Bundle::from_files(&files), Err(EngineError::Format(_)))
    };
    assert!(broken(&|r| { r.as_object_mut().unwrap().remove("PROMPT_V4"); }));
    assert!(broken(&|r| { r["PROMPT_V4"] = " ".into(); }));
    assert!(broken(&|r| { r["FACES"] = serde_json::json!([]); }));
    assert!(broken(&|r| { r["FACES"].as_array_mut().unwrap().push("joy".into()); }));
    assert!(broken(&|r| { r["FACES"].as_array_mut().unwrap().push("a\"b".into()); }));
    assert!(broken(&|r| { r["FACES"].as_array_mut().unwrap().push("nowhere".into()); }));
    assert!(broken(&|r| { r["ACTS"][0] = "ask".into(); }));
    assert!(broken(&|r| { r["ACTS"].as_array_mut().unwrap().push("nowhere".into()); }));
    assert!(broken(&|r| { r["CATEGORIES"] = serde_json::json!(["hate"]); }));
    assert!(broken(&|r| { r["HOLD"] = "joy".into(); }));
    assert!(broken(&|r| { r["MAX_BEATS"] = 0.into(); }));
    assert!(broken(&|r| { r["MAX_BEATS"] = 10.into(); }));
    assert!(broken(&|r| { r["CONTEXT_MAX"] = 0.into(); }));
    assert!(broken(&|r| { r["OTHER"] = r["ME"].clone(); }));
    assert!(broken(&|r| { r["ACT_FEEL"]["nowhere"] = "joy".into(); }));
    assert!(broken(&|r| { r["ACT_FEEL"]["ask"] = "nowhere".into(); }));
    assert!(broken(&|r| { r["FEELS"].as_array_mut().unwrap().push("nowhere".into()); }));
    assert!(broken(&|r| { r["V2_LEVELS"].as_object_mut().unwrap().remove("3"); }));
    assert!(broken(&|r| { r["PLAIN_LEVEL"] = serde_json::Value::Null; }));
    assert!(broken(&|r| { r["JOIN"].as_array_mut().unwrap().retain(|j| j[0] != serde_json::json!(["calm", "none"])); }));
    assert!(broken(&|r| { r.as_object_mut().unwrap().remove("PROMPT_V6"); }));
    assert!(broken(&|r| { r["PROMPT_V6"] = "".into(); }));
    assert!(broken(&|r| { r["CUE_ALLOW"].as_array_mut().unwrap().push("nowhere".into()); }));
    assert!(broken(&|r| { r["CUE_ALLOW"].as_array_mut().unwrap().push("none".into()); }));
    assert!(broken(&|r| { r["CUE_SKIP_FACES"]["nowhere"] = serde_json::json!(["angry"]); }));
    assert!(broken(&|r| { r["CUE_SKIP_FACES"]["fist"] = serde_json::json!(["nowhere"]); }));
    assert!(!broken(&|_| {}));
}

// ---------------------------------------------------------------- v6
/// A v6 request asks for the model's own gesture after the level (chat_classify.answer_grammar with cues), and a v6
/// answer's gesture is the one the actor takes as chat_classify.kept_cue says: none for one people rated wrong
/// (CUE_ALLOW: no wink, no hop) or wrong with the face (CUE_SKIP_FACES: a loving hand on the chest, an angry fist).
#[test]
fn a_v6_answer_brings_the_gestures_people_rated_fitting() {
    let shared = common::shared();
    let rules = &shared.rules;
    let request = judge::request(rules, Format::V6, "안녕. 반가워!", &[]).unwrap().unwrap();
    assert_eq!(request.system, rules.prompt_v6);
    assert!(request.grammar.contains("beat ::= face act? \",\" [1-3] cue? (\",hold\")?") && request.grammar.contains("cue ::= \",\" (\"wave\" |"), "{}", request.grammar);
    assert_eq!(request.max_tokens, 12 + 11 * 2);
    let cues = |answer: &str| -> Vec<String> {
        let judged = judge::read(rules, Format::V6, "안녕. 반가워!", answer, None).unwrap();
        judged.labels.unwrap().beats.unwrap().into_iter().map(|b| b.and_then(|b| b.cue).unwrap_or_default()).collect()
    };
    assert_eq!(cues("calm,1,wave\njoy,2,cheer"), ["wave", "cheer"]);
    assert_eq!(cues("calm,1,wink\njoy,2,hop"), ["none", "none"]);
    assert_eq!(cues("love,2,chest\nangry,3,fist"), ["none", "none"]);
    assert_eq!(cues("joy,thank,2,chest\njoy,2,wave,hold"), ["chest", "wave"]);
    // (a v4 request is read as v4: a gesture after the level is no beat it knows)
    let v4 = judge::read(rules, Format::V4, "안녕. 반가워!", "calm,1,wave\njoy,2", None).unwrap().labels.unwrap().beats.unwrap();
    // (lines are numbered as they are read: the beat that is read is the first sentence's, as in Python)
    assert!(v4[0].as_ref().unwrap().face.as_deref() == Some("joy") && v4[0].as_ref().unwrap().cue.as_deref() == Some("none") && v4[1].is_none());
}
