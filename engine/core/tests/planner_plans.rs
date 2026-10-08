mod common;

use avatar_engine::actor::{perform, timing, Script};
use avatar_engine::feeling::LineIn;
use avatar_engine::mood::with_moods;
use avatar_engine::performance::Performance;
use avatar_engine::{AvatarEngine, Bundle, EngineError};
use common::{assert_plan, PlanCount};
use serde_json::{json, Value};
use std::sync::Arc;

/// The ids of a set of the planner's chats (engine/fixtures/out/planner/chats/index.json).
fn ids(set: &str) -> Vec<String> {
    common::planner("chats/index.json")[set].as_array().unwrap().iter().map(|id| id.as_str().unwrap().to_string()).collect()
}

/// A chat file: {"chat": {lines, at_once, rate?}, "plans": {"me": plan, "other"?: plan}}.
fn chat_file(id: &str) -> Value {
    common::planner(&format!("chats/{id}.json"))
}

/// The script of the avatar "me" of a chat, as acting.chat_script makes it (no side to look to: nobody else speaks).
fn script_of(chat: &Value) -> Script {
    let lines: Vec<LineIn> = serde_json::from_value(chat["lines"].clone()).unwrap();
    Script { lines, me: "me".into(), rate: chat.get("rate").and_then(Value::as_f64), at_once: chat["at_once"].as_bool().unwrap_or(false), ..Default::default() }
}

#[test]
fn a_speakers_plan_is_the_actors() {
    let shared = common::shared();
    let solo = ids("solo");
    let (mut count, mut lines, mut clips) = (PlanCount::default(), 0, 0);
    for id in &solo {
        let file = chat_file(id);
        let plan = perform(&shared, &script_of(&file["chat"])).unwrap_or_else(|e| panic!("{id}: {e}"));
        count.add(assert_plan(&plan.to_json(), &file["plans"]["me"], id));
        lines += plan.lines().len();
        clips += plan.gestures().len() + plan.marks().len() + plan.effects().len();
    }
    assert!(solo.len() > 400 && count.keys > 100_000 && count.pulses > 10_000 && clips > 500);
    println!("solo plans: {} chats, {lines} lines, {} keys, {} pulses of {} keys, {clips} gestures, marks and effects: all the actor's (the greatest difference of a key {:e})",
             solo.len(), count.keys, count.pulses, count.pulse_keys, count.worst);
}

#[test]
fn a_plan_made_is_read_back_and_played() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &common::selection(&common::combo("basic"))).unwrap();
    for id in ids("solo") {
        let plan = perform(&bundle.shared, &script_of(&chat_file(&id)["chat"])).unwrap();
        let written = plan.to_json();
        let read = Performance::from_json(&serde_json::to_vec(&written).unwrap()).unwrap_or_else(|e| panic!("{id}: {e}"));
        assert_eq!(read.to_json(), written, "{id}: read back");
        assert_eq!(read.duration(), plan.duration());
        engine.play(Arc::new(plan)).unwrap_or_else(|e| panic!("{id}: {e}"));
        assert!(engine.playing());
    }
}

#[test]
fn what_is_not_planned_yet_is_an_error() {
    let shared = common::shared();
    let script = |json: Value| serde_json::from_value::<Script>(json);
    // a line the avatar hears
    let heard = script(json!({"me": "me", "lines": [{"who": "me", "text": "안녕!"}, {"who": "other", "text": "응, 안녕."}]})).unwrap();
    assert!(matches!(perform(&shared, &heard), Err(EngineError::Input(_))));
    // a voice, a streamed answer, a script without "me", a line said by a "speaker"
    assert!(script(json!({"me": "me", "lines": [{"who": "me", "text": "안녕!", "voice": {"words": []}}]})).is_err());
    assert!(script(json!({"me": "me", "lines": [{"who": "me", "text": "안녕!"}], "stream": {"cps": 20}})).is_err());
    assert!(script(json!({"lines": [{"who": "me", "text": "안녕!"}]})).is_err());
    assert!(script(json!({"me": "me", "lines": [{"speaker": "bot", "text": "안녕!"}]})).is_err());
    // what it reads: the script acting.chat_script makes
    let read = script(json!({"me": "me", "lines": [{"who": "me", "text": "안녕!"}], "rate": 5.0, "toward": -0.35, "at_once": true, "until": 12.5})).unwrap();
    assert_eq!((read.rate, read.toward, read.at_once, read.until), (Some(5.0), Some(-0.35), true, Some(12.5)));
    assert!(perform(&shared, &read).unwrap().duration() == 12.5);
}

#[test]
fn a_script_the_actor_cannot_act_is_an_error_and_never_a_panic() {
    let shared = common::shared();
    let say = |text: &str| LineIn { who: "me".into(), text: text.into(), ..Default::default() };
    let script = |lines: Vec<LineIn>| Script { lines, me: "me".into(), ..Default::default() };
    // numbers that are not numbers, a pace below zero, a plan longer than a plan may be
    for (rate, until) in [(Some(f64::NAN), None), (Some(f64::INFINITY), None), (Some(-3.0), None), (None, Some(f64::NAN)), (None, Some(f64::INFINITY)), (None, Some(1e9)),
                          (Some(1e-300), None), (Some(1e-4), None), (Some(5e-324), None)] {
        let bad = Script { rate, until, ..script(vec![say("안녕!")]) };
        assert!(perform(&shared, &bad).is_err(), "rate {rate:?}, until {until:?}");
    }
    assert!(perform(&shared, &Script { toward: Some(f64::NAN), ..script(vec![say("안녕!")]) }).is_err());
    // (a pace of 0 is none given, as in Python)
    let paced = perform(&shared, &Script { rate: Some(0.0), ..script(vec![say("안녕!")]) }).unwrap();
    assert_eq!(paced.to_json(), perform(&shared, &script(vec![say("안녕!")])).unwrap().to_json());
    // a tag Python raises on, a feeling the rules do not know, one so strong that the eyes' rhythm runs backwards
    assert!(matches!(perform(&shared, &script(vec![say("[ ] 안녕")])), Err(EngineError::Input(_))));
    let felt = |emotion: &str, intensity: f64| LineIn { emotion: Some(avatar_engine::feeling::EmotionIn::Name(emotion.into())), intensity: Some(intensity), ..say("그런 일이 있었어. 정말이야.") };
    assert!(matches!(perform(&shared, &script(vec![felt("nothing", 0.5)])), Err(EngineError::UnknownFeeling(_))));
    for intensity in [3.0, 50.0, 1e6, 1e300, -4.0, -1e300] {
        for emotion in ["fear", "angry", "sad", "joy"] {
            // (an error or a plan: no panic, no plan that never ends)
            if let Ok(plan) = perform(&shared, &script(vec![felt(emotion, intensity)])) {
                assert!(plan.duration().is_finite(), "{emotion} {intensity}");
            }
        }
    }
    assert!(perform(&shared, &script(vec![felt("fear", 3.0)])).is_err(), "blinks that go back in time");
    // odd texts: said or not, never a panic
    for text in ["", "   ", "...", "?!", "[웃음]", "[기쁨:0.8]", "😀", "😂😂😂", "👍", "1234567890".repeat(40).as_str(), "메롱", "ㅋ", "a", "?", "가", "가,,,,", "\n\n", "[시선:아래]", "하하하하하하하하!",
                 "https://example.com/a?b=1", "가나다라마바사 ".repeat(300).as_str()] {
        for at_once in [false, true] {
            let plan = perform(&shared, &Script { at_once, ..script(vec![say(text), say(text)]) });
            assert!(plan.is_ok_and(|plan| plan.duration() > 0.0), "{text:?}");
        }
    }
}

#[test]
fn the_lines_alone_are_timed_as_the_plan_times_them() {
    let shared = common::shared();
    for id in ["solo-greeting-said", "solo-greeting-once", "solo-rule-tongue", "solo-edge-emoji-only", "solo-edge-empty-message"] {
        let script = script_of(&chat_file(id)["chat"]);
        let before = with_moods(&shared.rules, &script.lines, None).unwrap();
        let plan = perform(&shared, &script).unwrap();
        // from the start of a chat: the plan's own lines, each with as many ends as it has sentences
        let said = timing(&shared, &script, &before, (plan.lines().first().map_or(1.1, |line| line.t0), 0)).unwrap();
        assert_eq!(said.len(), plan.lines().len(), "{id}");
        for (said, line) in said.iter().zip(plan.lines()) {
            assert_eq!((said.line.line, &said.line.text, said.line.t0, said.line.t1, &said.line.chars), (line.line, &line.text, line.t0, line.t1, &line.chars), "{id}");
            assert!(!said.ends.is_empty() && said.ends.iter().all(|end| line.t0 < *end && *end <= line.t1), "{id}: {:?}", said.ends);
        }
        // a line alone, from where it starts and under its number (acting.speak_span): timed as in the whole
        for (k, (line, moods)) in script.lines.iter().zip(&before).enumerate() {
            let Some(whole) = plan.lines().iter().find(|l| l.line as usize == k) else { continue };
            let alone = Script { lines: vec![line.clone()], ..script.clone() };
            let said = timing(&shared, &alone, std::slice::from_ref(moods), (whole.t0, k as u32)).unwrap();
            assert_eq!(said.len(), 1, "{id} line {k}");
            assert_eq!((said[0].line.line, said[0].line.t0, said[0].line.t1, &said[0].line.chars), (whole.line, whole.t0, whole.t1, &whole.chars), "{id} line {k}");
        }
    }
    let script = script_of(&chat_file("solo-greeting-said")["chat"]);
    assert!(timing(&shared, &script, &[], (1.1, 0)).is_err(), "lines without what came before them");
    let before = with_moods(&shared.rules, &script.lines, None).unwrap();
    for start in [f64::NAN, f64::INFINITY, -1.0, 1e9] {
        assert!(timing(&shared, &script, &before, (start, 0)).is_err(), "from {start}");
    }
    assert!(perform(&shared, &Script { rate: Some(1e300), ..script.clone() }).is_ok(), "words said in no time at all");
    assert!(timing(&shared, &script, &before, (1.1, u32::MAX)).is_err(), "more lines than numbers");
}

/// How long a plan takes to make (run with `cargo test --release -p avatar-engine --test planner_plans -- --ignored --nocapture`).
#[test]
#[ignore]
fn how_long_a_plan_takes() {
    let shared = common::shared();
    for id in ["solo-greeting-said", "solo-prison-said", "solo-edge-long-message"] {
        let script = script_of(&chat_file(id)["chat"]);
        let plan = perform(&shared, &script).unwrap();
        let runs = 50;
        let start = std::time::Instant::now();
        for _ in 0..runs {
            std::hint::black_box(perform(&shared, std::hint::black_box(&script)).unwrap());
        }
        let keys: usize = plan.to_json()["layers"].as_object().unwrap().values()
            .map(|l| l["keys"].as_object().unwrap().values().chain(l["pulses"].as_object().unwrap().values().flat_map(|p| p.as_array().unwrap())).map(|k| k.as_array().unwrap().len()).sum::<usize>()).sum();
        println!("{id}: {} lines, {:.1} s, {keys} keys: {:.2} ms a plan", script.lines.len(), plan.duration(), start.elapsed().as_secs_f64() * 1000.0 / runs as f64);
    }
}
