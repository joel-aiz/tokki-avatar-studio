//! A line split and felt as the actor does it (pipeline/acting.py parse_line, with_moods, at_once, budget), against
//! Python's answers for the planner's chats (engine/fixtures/out/planner/sentences.json, lines.json).
mod common;

use avatar_engine::feeling::{at_once, budget, parse_line, sentences_of, BeatIn, EmotionIn, HiddenIn, LineIn, Mix, Sentence};
use avatar_engine::mood::{felt_step, mood_worn, with_moods};
use avatar_engine::rules::Rules;
use avatar_engine::EngineError;
use serde_json::Value;

const TOLERANCE: f64 = 1e-12;

/// The greatest difference from Python seen in a test's numbers.
struct Worst(f64);

impl Worst {
    fn number(&mut self, got: f64, want: &Value, label: &str) {
        let want = want.as_f64().unwrap_or_else(|| panic!("{label}: {got}, Python has {want}"));
        let d = (got - want).abs();
        assert!(d <= TOLERANCE, "{label}: {got} want {want}");
        self.0 = self.0.max(d);
    }

    /// A mix against Python's [[name, weight], ...]: the names in order, the weights.
    fn mix(&mut self, got: &Mix, want: &Value, label: &str) {
        let want = want.as_array().unwrap();
        let names: Vec<&str> = want.iter().map(|p| p[0].as_str().unwrap()).collect();
        assert_eq!(got.iter().map(|(name, _)| name).collect::<Vec<_>>(), names, "{label}");
        for ((name, weight), pair) in got.iter().zip(want) {
            self.number(weight, &pair[1], &format!("{label} {name}"));
        }
    }

    fn optional(&mut self, got: Option<f64>, want: &Value, label: &str) {
        match got {
            Some(got) => self.number(got, want, label),
            None => assert!(want.is_null(), "{label}: none, Python has {want}"),
        }
    }

    fn sentences(&mut self, got: &[Sentence], want: &Value, label: &str) {
        let want = want.as_array().unwrap();
        assert_eq!(got.len(), want.len(), "{label}: the number of sentences");
        for (k, (g, w)) in got.iter().zip(want).enumerate() {
            let tag = format!("{label} sentence {k}");
            assert_eq!(w.as_object().unwrap().len(), 13, "{tag}: Python's fields");
            assert_eq!(g.text.iter().collect::<String>(), w["text"].as_str().unwrap(), "{tag} text");
            assert_eq!(g.end.iter().collect::<String>(), w["end"].as_str().unwrap(), "{tag} end");
            self.mix(&g.emotion, &w["emotion"], &format!("{tag} emotion"));
            self.number(g.intensity, &w["intensity"], &format!("{tag} intensity"));
            assert_eq!(g.tags.iter().map(String::as_str).collect::<Vec<_>>(), w["tags"].as_array().unwrap().iter().map(|t| t.as_str().unwrap()).collect::<Vec<_>>(), "{tag} tags");
            assert_eq!(g.tagged, w["tagged"].as_bool().unwrap(), "{tag} tagged");
            assert_eq!(g.plain, w["plain"].as_bool().unwrap(), "{tag} plain");
            assert_eq!(g.face.as_deref(), w["face"].as_str(), "{tag} face");
            assert_eq!(g.act.as_deref(), w["act"].as_str(), "{tag} act");
            self.optional(g.sure, &w["sure"], &format!("{tag} sure"));
            assert_eq!(g.hold, w["hold"].as_bool().unwrap(), "{tag} hold");
            self.optional(g.cap, &w["cap"], &format!("{tag} cap"));
            assert_eq!(g.interjection, w["interjection"].as_bool().unwrap(), "{tag} interjection");
        }
    }

    /// The moods under a line's sentences against Python's [null | [mix, intensity], ...].
    fn unders(&mut self, got: &[Option<(Mix, f64)>], want: &Value, label: &str) {
        let want = want.as_array().unwrap();
        assert_eq!(got.len(), want.len(), "{label}: how many");
        for (k, (g, w)) in got.iter().zip(want).enumerate() {
            match g {
                Some((mix, level)) => {
                    self.mix(mix, &w[0], &format!("{label} {k}"));
                    self.number(*level, &w[1], &format!("{label} {k} intensity"));
                }
                None => assert!(w.is_null(), "{label} {k}: none, Python has {w}"),
            }
        }
    }
}

/// A case of sentences.json as the line it is: its text and what parse_line was given.
fn line_of(case: &Value) -> LineIn {
    let mut line = case.as_object().unwrap().clone();
    line.remove("sentences");
    line.insert("who".into(), "me".into());
    serde_json::from_value(Value::Object(line)).unwrap()
}

fn parse(rules: &Rules, line: &LineIn, hidden: bool) -> Result<Vec<Sentence>, EngineError> {
    parse_line(rules, &line.text, line.emotion.as_ref(), line.intensity, line.beats.as_deref(), line.hidden.as_ref().filter(|_| hidden))
}

#[test]
fn every_line_is_split_and_felt_as_the_actor_does() {
    let shared = common::shared();
    let rules = &shared.rules;
    let cases = common::planner("sentences.json");
    let cases = cases.as_array().unwrap();
    let mut worst = Worst(0.0);
    let (mut sentences, mut judged) = (0, 0);
    for (k, case) in cases.iter().enumerate() {
        let line = line_of(case);
        let label = format!("case {k} {:?}", line.text);
        line.check(rules).unwrap_or_else(|e| panic!("{label}: {e}"));
        let got = parse(rules, &line, true).unwrap_or_else(|e| panic!("{label}: {e}"));
        worst.sentences(&got, &case["sentences"], &label);
        if case.as_object().unwrap().len() == 2 {
            // (as a classifier numbers them)
            let said: Vec<String> = case["sentences"].as_array().unwrap().iter().map(|s| format!("{}{}", s["text"].as_str().unwrap(), s["end"].as_str().unwrap())).collect();
            assert_eq!(sentences_of(rules, &line.text).unwrap(), said, "{label} sentences_of");
        } else {
            judged += 1;
        }
        sentences += got.len();
    }
    assert!(cases.len() > 4000 && judged > 2000);
    println!("sentences.json: {} cases ({judged} with a judgement), {sentences} sentences, the greatest difference {:e}", cases.len(), worst.0);
}

#[test]
fn the_moods_the_short_acting_and_the_budget_are_the_actors() {
    let shared = common::shared();
    let rules = &shared.rules;
    let cases = common::planner("lines.json");
    let cases = cases.as_array().unwrap();
    let mut worst = Worst(0.0);
    let (mut lines_seen, mut sentences_seen, mut cut, mut glances, mut both, mut alone) = (0, 0, 0, 0, 0, 0);
    let sides = ["me".to_string(), "other".to_string()];
    for (c, case) in cases.iter().enumerate() {
        let lines: Vec<LineIn> = serde_json::from_value(case["lines"].clone()).unwrap_or_else(|e| panic!("chat {c}: {e}"));
        let syllable = case["syllable"].as_f64().unwrap();
        let shown_at_once = case["atOnce"].as_bool().unwrap();
        let moods = with_moods(rules, &lines, None).unwrap_or_else(|e| panic!("chat {c}: {e}"));
        assert_eq!(moods.len(), lines.len());
        // a chat both sides speak in: naming the two gives the same as finding them in the lines (a side that is only
        // directed says nothing, and is not found)
        let speaking = |side: &String| lines.iter().any(|line| &line.who == side && !line.silent());
        if sides.iter().all(speaking) && lines.iter().all(|line| sides.contains(&line.who)) {
            assert_eq!(with_moods(rules, &lines, Some(&sides)).unwrap(), moods, "chat {c}: the moods with the sides named");
            let twice = ["me".to_string(), "me".to_string(), "other".to_string(), "me".to_string()];
            assert_eq!(with_moods(rules, &lines, Some(&twice)).unwrap(), moods, "chat {c}: a side named twice hears once");
            both += 1;
        } else if lines.len() > 1 && lines.iter().all(|line| sides.contains(&line.who)) {
            // one side says it all: the other, named, hears it (a mood of its own), and the speaker's is the same
            let named = with_moods(rules, &lines, Some(&sides)).unwrap();
            // (the lines it says: a line that directs the other side is that side's, whose mood it has heard)
            let said = named.iter().zip(&moods).zip(&lines).filter(|(_, line)| !line.silent());
            assert!(said.into_iter().all(|((a, b), _)| a.mood == b.mood && a.asked == b.asked), "chat {c}: the speaker's mood with the sides named");
            assert_eq!((moods.last().map(|m| m.moods.len()), named.last().map(|m| m.moods.len())), (Some(1), Some(2)), "chat {c}: who has a mood");
            alone += 1;
        }
        for (n, (line, before)) in lines.iter().zip(&moods).enumerate() {
            let label = format!("chat {c} line {n} {:?}", line.text);
            line.check(rules).unwrap_or_else(|e| panic!("{label}: {e}"));
            let want = &case["moods"][n];
            worst.mix(&before.mood, &want["mood"], &format!("{label} mood"));
            let want_moods = want["moods"].as_array().unwrap();
            assert_eq!(before.moods.iter().map(|(who, _)| who.as_str()).collect::<Vec<_>>(), want_moods.iter().map(|m| m[0].as_str().unwrap()).collect::<Vec<_>>(), "{label} moods");
            for ((who, mood), want_mood) in before.moods.iter().zip(want_moods) {
                worst.mix(mood, &want_mood[1], &format!("{label} mood of {who}"));
            }
            assert_eq!(before.asked, want["asked"].as_bool().unwrap(), "{label} asked");

            // the mood is worn as acting.perform wears it (engine_bundle.line_cases)
            let mut sentences = parse(rules, line, false).unwrap();
            let mut felt = before.mood.clone();
            let mut unders = Vec::new();
            for s in sentences.iter_mut() {
                let worn = mood_worn(rules, &felt).unwrap();
                if let Some((mix, level)) = worn.as_ref().filter(|_| s.plain) {
                    s.emotion = mix.clone();
                    s.intensity = *level;
                }
                unders.push(if s.plain { None } else { worn });
                felt = felt_step(rules, &felt, s);
            }
            let want = &case["at_once"][n];
            worst.sentences(&sentences, &want["in"], &format!("{label} with its mood"));
            worst.unders(&unders, &want["unders"], &format!("{label} unders"));
            let (kept, kept_unders) = at_once(rules, sentences.clone(), unders.clone(), syllable).unwrap();
            worst.sentences(&kept, &want["out"], &format!("{label} at_once"));
            worst.unders(&kept_unders, &want["outUnders"], &format!("{label} at_once unders"));
            cut += (kept.len() < sentences.len()) as usize;

            let mut fed = if shown_at_once { kept } else { sentences };
            let want = &case["budget"][n];
            worst.sentences(&fed, &want["in"], &format!("{label} before the budget"));
            let passing = budget(rules, &mut fed, syllable).unwrap();
            // (Python's dict is in the order the sentences gave way, ours by index: the same entries)
            let mut want_passing: Vec<&Value> = want["passing"].as_array().unwrap().iter().collect();
            want_passing.sort_by_key(|p| p[0].as_u64().unwrap());
            assert_eq!(passing.keys().map(|k| *k as u64).collect::<Vec<_>>(), want_passing.iter().map(|p| p[0].as_u64().unwrap()).collect::<Vec<_>>(), "{label} passing");
            for ((k, (mix, level)), want_one) in passing.iter().zip(&want_passing) {
                worst.mix(mix, &want_one[1][0], &format!("{label} passing {k}"));
                worst.number(*level, &want_one[1][1], &format!("{label} passing {k} intensity"));
            }
            worst.sentences(&fed, &want["out"], &format!("{label} budget"));
            glances += passing.len();
            lines_seen += 1;
            sentences_seen += fed.len();
        }
    }
    assert!(cases.len() > 400 && cut > 50 && glances > 100 && both > 300 && alone > 20);
    println!(
        "lines.json: {} chats ({both} with the two sides named too), {lines_seen} lines, {sentences_seen} sentences, {cut} lines acted in short, {glances} passing feelings, the greatest difference {:e}",
        cases.len(), worst.0
    );
}

/// The texts a chat can bring that are no sentence, or more than one would think: each ends without a panic, in
/// Python's answer (they are in sentences.json: compared above) or in an error where Python raises.
#[test]
fn odd_texts_end_in_pythons_answer_or_an_error() {
    let shared = common::shared();
    let rules = &shared.rules;
    let cases = common::planner("sentences.json");
    let python: Vec<&str> = cases.as_array().unwrap().iter().filter(|c| c.as_object().unwrap().len() == 2).map(|c| c["text"].as_str().unwrap()).collect();
    let bare = |text: &str| parse_line(rules, text, None, None, None, None);
    let long = "가나다라마바사아자차".repeat(200);
    // (text, how many sentences): nothing to say, tags alone, emoji alone, a link alone, 2,000 characters, line breaks,
    // a "[" never closed, a level that is no number in a tag nothing is said after (Python never reads it)
    let odd: [(&str, usize); 12] = [
        ("", 0), ("   ", 0), ("[윙크]", 0), ("[기쁨][슬픔]", 0), ("😀", 0), ("https://example.com/a?b=1&c=2", 1), (long.as_str(), 1),
        ("\n\n줄바꿈\n있는 글\n", 2), ("[기쁨", 1), ("[기쁨 좋아", 1), ("[기쁨:abc]", 0), ("[ ]", 0),
    ];
    for (text, count) in odd {
        assert!(python.contains(&text), "{text:?} is not among Python's answers (sentences.json)");
        assert_eq!(bare(text).unwrap().len(), count, "{text:?}");
    }
    assert_eq!(long.chars().count(), 2000);
    // Python raises: ValueError (a level that is no number, a tag without a name), IndexError (such a tag after the last words)
    for text in ["[기쁨:abc]좋아", "[기쁨:1.2.3] 좋아", "[ ] 안녕", "안녕 [:]", "안녕. [ ]"] {
        assert!(matches!(bare(text), Err(EngineError::Input(_))), "{text:?} should be an error");
    }
    // Python carries on with these levels (an infinity, a NaN, digits of another script): refused on purpose
    for text in ["[기쁨:inf]좋아", "[기쁨:nan]좋아", "[기쁨 1e999]좋아", "[기쁨 １.５]좋아"] {
        assert!(matches!(bare(text), Err(EngineError::Input(_))), "{text:?} should be refused");
    }
    assert_eq!(bare("[기쁨\u{3000}0.5]좋아").unwrap()[0].intensity, 0.5);
}

#[test]
fn a_judgement_the_rules_cannot_read_is_an_error() {
    let shared = common::shared();
    let rules = &shared.rules;
    let line = |json: &str| serde_json::from_str::<LineIn>(json);
    let acted = |json: &str| {
        let line = line(json).unwrap();
        line.check(rules).and_then(|_| parse(rules, &line, true))
    };
    assert_eq!(acted(r#"{"who": "me", "text": "좋아.", "emotion": "joy", "intensity": 1}"#).unwrap()[0].emotion, Mix::one("joy"));
    // names the rules do not know (Python: an unknown emotion fails later, the others are left out). The error says
    // whose name it is and where, not the name: a model or a file wrote it
    for (line, whose) in [
        (r#"{"who": "me", "text": "좋아.", "emotion": "glad"}"#, "the line's emotion names"),
        (r#"{"who": "me", "text": "좋아.", "emotion": {"joy": 1, "glad": 1}}"#, "the line's emotion's weight 2 names"),
        (r#"{"who": "me", "text": "좋아.", "beats": [null, {"emotion": "glad"}]}"#, "beat 1's emotion names"),
        (r#"{"who": "me", "text": "좋아.", "hidden": {"emotion": "glad", "n": 0}}"#, "the hidden feeling names"),
        (r#"{"who": "me", "text": "좋아.", "reaction": {"emotion": "glad"}}"#, "the reaction's emotion names"),
    ] {
        match acted(line) {
            Err(EngineError::Input(message)) => assert!(message.starts_with(whose) && !message.contains("glad"), "{line}: {message}"),
            other => panic!("{line}: {other:?}"),
        }
    }
    assert!(matches!(acted(r#"{"who": "me", "text": "좋아.", "reaction": {"emotion": ""}}"#), Err(EngineError::Input(_))));
    // (a reaction with nothing in it is none, as Python takes it: `if reaction`. The plans of a chat with one are
    // Python's: the reference chat rule-reaction-empty)
    assert_eq!(line(r#"{"who": "me", "text": "좋아.", "reaction": {}}"#).unwrap().reaction, None);
    assert_eq!(avatar_engine::line::labels_from_json(r#"{"reaction": {}}"#).unwrap().reaction, None);
    assert!(line(r#"{"who": "me", "text": "좋아.", "reaction": {"intensity": 0.5}}"#).is_err(), "a reaction with a level and no emotion");
    for beat in [r#"{"emotion": "joy", "cue": "dance"}"#, r#"{"emotion": "joy", "face": "glad"}"#, r#"{"emotion": "joy", "face": "joy", "act": "sing"}"#] {
        assert!(matches!(acted(&format!(r#"{{"who": "me", "text": "좋아.", "beats": [{beat}]}}"#)), Err(EngineError::Input(_))), "{beat}");
    }
    // (a name that is "" is none given: Python finds no cue, no face and no act of that name)
    let unnamed = acted(r#"{"who": "me", "text": "좋아.", "beats": [{"emotion": "sad", "cue": "", "face": "", "act": ""}]}"#).unwrap();
    assert_eq!((unnamed[0].emotion.top().unwrap(), unnamed[0].face.as_deref(), unnamed[0].tags.len()), ("sad", None, 0));
    // weights that add up to nothing (Python: ZeroDivisionError)
    assert!(matches!(acted(r#"{"who": "me", "text": "좋아.", "emotion": {"joy": 1, "sad": -1}}"#), Err(EngineError::Input(_))));
    assert!(matches!(acted(r#"{"who": "me", "text": "좋아.", "beats": [{"emotion": {"joy": 0}}]}"#), Err(EngineError::Input(_))));
    // an emotion that is "" or {} is none given, as in Python; a hidden feeling for a sentence that is not there is left out
    assert_eq!(acted(r#"{"who": "me", "text": "밥 먹었다.", "emotion": "", "beats": [{"emotion": {}}]}"#).unwrap()[0].emotion, Mix::one("calm"));
    assert!(acted(r#"{"who": "me", "text": "좋아.", "hidden": {"emotion": "worry", "n": 7}}"#).unwrap()[0].tags.is_empty());
    // what is not a line of the port: other keys (a voice, a script's speaker), numbers that are no numbers
    for json in [
        r#"{"who": "me", "text": "좋아.", "voice": {"path": "a.wav"}}"#, r#"{"speaker": "bot", "text": "좋아."}"#, r#"{"text": "좋아."}"#,
        r#"{"who": "me", "text": "좋아.", "beats": [{"emotion": "joy", "intensity": null}]}"#,
        r#"{"who": "me", "text": "좋아.", "beats": [{"emotion": "joy", "level": 2}]}"#, r#"{"who": "me", "text": "좋아.", "beats": ["joy"]}"#,
        r#"{"who": "me", "text": "좋아.", "emotion": {"joy": "much"}}"#, r#"{"who": "me", "text": "좋아.", "emotion": 3}"#,
        r#"{"who": "me", "text": "좋아.", "hidden": {"emotion": "worry", "n": 0.5}}"#, r#"{"who": "me", "text": "좋아.", "hidden": {}}"#,
    ] {
        assert!(line(json).is_err(), "{json} should not be read as a line");
    }
    // numbers that are not finite cannot be written in JSON: made in code, refused when checked
    let broken = [
        LineIn { who: "me".into(), text: "좋아.".into(), intensity: Some(f64::NAN), ..Default::default() },
        LineIn { who: "me".into(), text: "좋아.".into(), at: Some(f64::INFINITY), ..Default::default() },
        LineIn { who: "me".into(), text: "좋아.".into(), emotion: Some(EmotionIn::Mix(Mix(vec![("joy".into(), f64::INFINITY)]))), ..Default::default() },
        LineIn { who: "me".into(), text: "좋아.".into(), emotion: Some(EmotionIn::Mix(Mix(vec![("joy".into(), 1.0), ("joy".into(), 1.0)]))), ..Default::default() },
        LineIn { who: "me".into(), text: "좋아.".into(), beats: Some(vec![Some(BeatIn { sure: Some(f64::NAN), ..Default::default() })]), ..Default::default() },
    ];
    for line in &broken {
        assert!(matches!(line.check(rules), Err(EngineError::Input(_))), "{line:?}");
    }
    assert!(parse_line(rules, "좋아.", None, Some(f64::NAN), None, None).is_err());
    let hidden = HiddenIn { emotion: "glad".into(), n: 0 };
    assert!(parse_line(rules, "좋아.", None, None, None, Some(&hidden)).is_err());
    // an emotion written twice in a mix: the last weight at the first place, as Python reads the JSON
    let twice = line(r#"{"who": "me", "text": "좋아.", "emotion": {"joy": 1, "sad": 1, "joy": 3}}"#).unwrap();
    assert_eq!(twice.emotion, Some(EmotionIn::Mix(Mix(vec![("joy".into(), 3.0), ("sad".into(), 1.0)]))));
    // an empty beat is none (the one before goes on), a beat with a key is one, even if it says nothing
    let beats = line(r#"{"who": "me", "text": "하나. 둘. 셋.", "beats": [{"emotion": "joy"}, {}, {"cue": null}]}"#).unwrap();
    assert_eq!(beats.beats, Some(vec![Some(BeatIn { emotion: Some(EmotionIn::Name("joy".into())), ..Default::default() }), None, Some(BeatIn::default())]));
    let felt: Vec<String> = parse(rules, &beats, true).unwrap().iter().map(|s| s.emotion.top().unwrap().to_string()).collect();
    assert_eq!(felt, ["joy", "joy", "calm"]);
}
