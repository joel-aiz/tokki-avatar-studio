mod common;

use avatar_engine::actor::{chat_script, perform, perform_chat, timing, ChatIn, Script, RATES};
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

/// The script of the avatar "me" of a chat, as acting.chat_script makes it (its side to look to: nobody else speaks,
/// but an idle preset or a direction may look at the other avatar).
fn script_of(chat: &Value) -> Script {
    let lines: Vec<LineIn> = serde_json::from_value(chat["lines"].clone()).unwrap();
    let chat = ChatIn { lines, rate: chat.get("rate").and_then(Value::as_f64), at_once: chat["at_once"].as_bool().unwrap_or(false) };
    chat_script(&common::shared(), &chat, "me").unwrap()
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

/// The chat of a chat file as `perform_chat` takes it (a file's "note" says how the chat was made: not the chat's).
fn chat_of(chat: &Value) -> ChatIn {
    let lines: Vec<LineIn> = serde_json::from_value(chat["lines"].clone()).unwrap();
    ChatIn { lines, rate: chat.get("rate").and_then(Value::as_f64), at_once: chat["at_once"].as_bool().unwrap_or(false) }
}

/// Both avatars' plans of every chat of the references, set by set: the speaker's lines said, the other's heard over
/// the speaker's own times, both as long as each other (acting.chat_motions).
#[test]
fn both_avatars_plans_of_a_chat_are_the_actors() {
    let shared = common::shared();
    let mut all = (0, PlanCount::default());
    for set in ["samples", "rules", "edges", "corpus", "v4"] {
        let (mut count, mut lines, mut clips) = (PlanCount::default(), 0, 0);
        let chats = ids(set);
        for id in &chats {
            let file = chat_file(id);
            let (me, other) = perform_chat(&shared, &chat_of(&file["chat"])).unwrap_or_else(|e| panic!("{id}: {e}"));
            assert_eq!(me.duration(), other.duration(), "{id}: as long as each other");
            for (who, plan) in [("me", &me), ("other", &other)] {
                count.add(assert_plan(&plan.to_json(), &file["plans"][who], &format!("{id} ({who})")));
                lines += plan.lines().len();
                clips += plan.gestures().len() + plan.marks().len() + plan.effects().len();
            }
        }
        println!("{set}: {} chats, {} plans, {lines} lines, {} keys, {} pulses of {} keys, {clips} gestures, marks and effects (the greatest difference of a key {:e})",
                 chats.len(), chats.len() * 2, count.keys, count.pulses, count.pulse_keys, count.worst);
        all = (all.0 + chats.len(), { let mut sum = all.1; sum.add(count); sum });
    }
    assert!(all.0 > 700 && all.1.keys > 900_000 && all.1.pulses > 50_000);
    println!("chats: {} chats, {} plans, {} keys, {} pulses of {} keys: all the actor's (the greatest difference of a key {:e})",
             all.0, all.0 * 2, all.1.keys, all.1.pulses, all.1.pulse_keys, all.1.worst);
}

/// A line timed alone as its speaker says it (acting.speak_span), for every line an avatar hears in the samples, the
/// rules' and the edges' chats: from the time and under the number the listener's plan asks with.
#[test]
fn a_line_heard_is_timed_as_its_speaker_says_it() {
    let shared = common::shared();
    let cases = common::planner("spans.json");
    let (mut chats, mut silent, mut ends, mut chars) = (std::collections::BTreeMap::new(), 0, 0, 0);
    for case in cases.as_array().unwrap() {
        let id = case["chat"].as_str().unwrap();
        let (chat, before) = chats.entry(id.to_string()).or_insert_with(|| {
            let chat = chat_of(&chat_file(id)["chat"]);
            let before = with_moods(&shared.rules, &chat.lines, None).unwrap();
            (chat, before)
        });
        let (k, t) = (case["line"].as_u64().unwrap() as usize, case["t"].as_f64().unwrap());
        let label = format!("{id}, heard by {}, line {k} from {t}", case["me"]);
        assert_eq!(case["rate"].as_f64(), chat.rate, "{label}");
        let line = &chat.lines[k];
        assert_ne!(Some(line.who.as_str()), case["me"].as_str(), "{label}: a line heard is another's");
        let alone = Script { lines: vec![line.clone()], me: line.who.clone(), rate: chat.rate, at_once: chat.at_once, ..Default::default() };
        let said = timing(&shared, &alone, std::slice::from_ref(&before[k]), (t, k as u32)).unwrap_or_else(|e| panic!("{label}: {e}"));
        let want = &case["span"];
        let Some(said) = said.first() else {
            assert!(want.is_null(), "{label}: nothing said, the reference {want}");
            silent += 1;
            continue;
        };
        assert!(said.line.line as usize == k && !want.is_null(), "{label}");
        let near = |got: f64, want: &Value, what: &str| assert!((got - want.as_f64().unwrap()).abs() <= common::PLAN_TOLERANCE, "{label}: {what} {got}, the reference {want}");
        near(said.line.t0, &want["t0"], "t0");
        near(said.line.t1, &want["t1"], "t1");
        let (want_ends, want_chars) = (want["ends"].as_array().unwrap(), want["chars"].as_array().unwrap());
        assert_eq!((said.ends.len(), said.line.chars.len()), (want_ends.len(), want_chars.len()), "{label}: how many ends and characters");
        for (got, want) in said.ends.iter().zip(want_ends) {
            near(*got, want, "a sentence's end");
        }
        for ((n, s), want) in said.line.chars.iter().zip(want_chars) {
            assert_eq!(Some(*n as u64), want[0].as_u64(), "{label}: characters said");
            near(*s, &want[1], "a character's time");
        }
        ends += want_ends.len();
        chars += want_chars.len();
    }
    let n = cases.as_array().unwrap().len();
    assert!(n > 400 && silent > 5 && chats.len() > 100);
    println!("spans.json: {n} lines heard in {} chats ({silent} that say nothing), {ends} sentence ends, {chars} character times: all the actor's", chats.len());
}

/// Chats of texts at the edges of what a line can be, said by both in turn and shown either way: a plan for each
/// avatar or an error, never a panic.
#[test]
fn chats_of_odd_texts_end_in_plans_or_an_error() {
    let shared = common::shared();
    let long = "가나다라마바사아자차".repeat(200);
    let texts = ["", "   ", "[웃음]", "[윙크][끄덕]", "😀", "😂😂😂", "👍", "https://example.com/a?b=1&c=2", "kim@example.com", long.as_str(), "\n\n줄바꿈\n\n\n있는 글\n", "[기쁨",
                 "[기쁨 좋아", "[기쁨:abc]좋아", "[기쁨:abc]", "[ ] 안녕", "안녕 [ ]", "...", "?!", "ㅋㅋㅋㅋ", "메롱", "괜찮아.", "정말 괜찮아?", "1234567890", "[속마음:슬픔]괜찮아", "[태그만] 고마워!"];
    let (mut plans, mut refused) = (0, 0);
    for (k, text) in texts.iter().enumerate() {
        for at_once in [false, true] {
            // the odd text said by each in turn, among plain lines and next to another odd one
            let say = |who: &str, text: &str| LineIn { who: who.into(), text: text.into(), ..Default::default() };
            let lines = vec![say("other", "나 오늘 너무 슬펐어."), say("me", text), say("other", text), say("me", "응, 그랬구나."), say("other", texts[(k + 7) % texts.len()]), say("me", text)];
            match perform_chat(&shared, &ChatIn { lines, rate: None, at_once }) {
                Ok((me, other)) => {
                    assert!(me.duration() == other.duration() && me.duration() > 0.0, "{text:?}");
                    plans += 1;
                }
                Err(EngineError::Input(_)) => refused += 1,
                Err(e) => panic!("{text:?}: {e}"),
            }
        }
    }
    // (the tags Python raises on are the errors: a tag without a name, a level that is no number)
    assert!(plans > 30 && refused >= 6, "{plans} chats planned, {refused} refused");
    // only one of the two speaks, nobody speaks, a third one speaks: plans
    let say = |who: &str, text: &str| LineIn { who: who.into(), text: text.into(), ..Default::default() };
    for lines in [vec![say("me", "안녕!"), say("me", "있잖아.")], vec![say("other", "안녕!")], vec![], vec![say("someone", "안녕!"), say("me", "누구야?")]] {
        let (me, other) = perform_chat(&shared, &ChatIn { lines: lines.clone(), rate: None, at_once: false }).unwrap();
        assert!(me.duration() == other.duration() && me.lines().len() == lines.len() && other.lines().len() == lines.len());
    }
}

/// The comparison itself: a plan changed in one place is seen to differ there, and the first difference in time is
/// the one reported.
#[test]
fn the_comparison_sees_a_plan_that_differs() {
    let want = chat_file("solo-greeting-said")["plans"]["me"].clone();
    let differences = |change: &dyn Fn(&mut Value)| {
        let mut got = want.clone();
        change(&mut got);
        common::plan_differences(&got, &want, &mut PlanCount::default())
    };
    assert!(differences(&|_| {}).is_empty());
    let one = |change: &dyn Fn(&mut Value), part: &str, said: &str| {
        let found = differences(change);
        assert_eq!(found.len(), 1, "{part}: {said}");
        assert!(found[0].part == part && found[0].what.contains(said), "{part}: {}", found[0].what);
    };
    // a value or a time a little off, a key more or less, a channel or a gesture only one has
    one(&|p| p["layers"]["mouth"]["keys"]["mouth_open"][7][1] = json!(p["layers"]["mouth"]["keys"]["mouth_open"][7][1].as_f64().unwrap() + 1e-8), "mouth", "channel mouth_open, key 7");
    one(&|p| p["layers"]["blink"]["keys"]["blink"][3][0] = json!(p["layers"]["blink"]["keys"]["blink"][3][0].as_f64().unwrap() - 1e-8), "blink", "channel blink, key 3");
    one(&|p| { p["layers"]["saccade"]["keys"]["gaze_x"].as_array_mut().unwrap().pop(); }, "saccade", "none of");
    one(&|p| p["layers"]["saccade"]["keys"]["gaze_x"].as_array_mut().unwrap().push(json!([99.0, 0.0])), "saccade", "the reference has");
    one(&|p| { p["layers"]["head"]["pulses"]["head_pitch"].as_array_mut().unwrap().pop(); }, "head", "only the reference has it");
    // (a gesture taken out of the middle moves every one after it: each is a difference, the first the one taken out)
    let moved = differences(&|p| { p["layers"]["head"]["pulses"]["head_pitch"].as_array_mut().unwrap().remove(0); });
    assert!(moved.len() > 1 && moved.iter().min_by(|a, b| a.t.total_cmp(&b.t)).unwrap().what.contains("channel head_pitch, pulse 0, key 0"));
    one(&|p| p["layers"]["head"]["pulses"]["head_pitch"][2][1][1] = json!(0.5), "head", "channel head_pitch, pulse 2, key 1");
    one(&|p| { p["layers"]["accent"]["pulses"].as_object_mut().unwrap().remove("brow_raise"); }, "accent", "only the reference has pulses of it");
    one(&|p| p["layers"]["body"]["keys"]["sway"] = json!([[1.0, 0.5]]), "body", "only the plan made has keys of it");
    one(&|p| { p["layers"].as_object_mut().unwrap().remove("look"); }, "look", "only one plan has the layer");
    one(&|p| p["duration"] = json!(p["duration"].as_f64().unwrap() + 1e-6), "duration", "duration");
    one(&|p| p["gestures"][0]["size"] = json!(0.55), "gestures", "size");
    one(&|p| p["gestures"].as_array_mut().unwrap().clear(), "gestures", "none of 0");
    one(&|p| p["marks"].as_array_mut().unwrap().push(json!({"start": 1.0, "name": "sigh"})), "marks", "the reference has 0");
    one(&|p| p["lines"][1]["chars"][2][1] = json!(0.001), "lines", "chars");
    one(&|p| p["lines"][0]["text"] = json!("하이!"), "lines", "text");
    one(&|p| p["alive"][2]["phases"][1] = json!(0.25), "alive", "phases");
    one(&|p| { p.as_object_mut().unwrap().remove("effects"); }, "plan", "effects");
    // (within the tolerance: no difference)
    assert!(differences(&|p| p["duration"] = json!(p["duration"].as_f64().unwrap() + 1e-10)).is_empty());
    // of several, the first in time is the one a failure names
    let several = differences(&|p| {
        p["duration"] = json!(1.0);
        p["layers"]["mouth"]["keys"]["mouth_open"][7][1] = json!(0.123);
        p["layers"]["saccade"]["keys"]["gaze_y"][0][1] = json!(0.9);
    });
    let first = several.iter().min_by(|a, b| a.t.total_cmp(&b.t)).unwrap();
    assert!(several.len() == 3 && first.part == "saccade" && first.t == 0.6, "{}", first.what);
}

#[test]
#[should_panic(expected = "the chat's id: layer mouth, channel mouth_open, key 7: ")]
fn a_plan_that_differs_fails_with_its_chat_and_the_first_difference() {
    let want = chat_file("solo-greeting-said")["plans"]["me"].clone();
    let mut got = want.clone();
    got["layers"]["mouth"]["keys"]["mouth_open"][7][1] = json!(0.123);
    got["duration"] = json!(1.0);
    assert_plan(&got, &want, "the chat's id");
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
fn what_is_not_planned_is_an_error() {
    let shared = common::shared();
    let script = |json: Value| serde_json::from_value::<Script>(json);
    // (a line the avatar hears is planned: nodded to as its sentences end)
    let heard = script(json!({"me": "me", "lines": [{"who": "me", "text": "안녕!"}, {"who": "other", "text": "응, 안녕."}]})).unwrap();
    let plan = perform(&shared, &heard).unwrap();
    assert_eq!(plan.lines().iter().map(|line| line.speaker.as_str()).collect::<Vec<_>>(), ["bot", "user"]);
    // a voice, a streamed answer, a script without "me", a line said by a "speaker"
    assert!(script(json!({"me": "me", "lines": [{"who": "me", "text": "안녕!", "voice": {"words": []}}]})).is_err());
    assert!(script(json!({"me": "me", "lines": [{"who": "me", "text": "안녕!"}], "stream": {"cps": 20}})).is_err());
    assert!(script(json!({"lines": [{"who": "me", "text": "안녕!"}]})).is_err());
    assert!(script(json!({"me": "me", "lines": [{"speaker": "bot", "text": "안녕!"}]})).is_err());
    // what it reads: the script acting.chat_script makes
    let read = script(json!({"me": "me", "lines": [{"who": "me", "text": "안녕!"}], "rate": 5.0, "toward": -0.35, "at_once": true, "until": 12.5})).unwrap();
    assert_eq!((read.rate, read.toward, read.at_once, read.until), (Some(5.0), Some(-0.35), true, Some(12.5)));
    assert!(perform(&shared, &read).unwrap().duration() == 12.5);
    // a chat: its lines, pace and how it is shown; nothing else
    let chat = serde_json::from_value::<ChatIn>(json!({"lines": [{"who": "other", "text": "안녕!"}], "rate": 7.0, "at_once": true})).unwrap();
    assert_eq!((chat.lines.len(), chat.rate, chat.at_once), (1, Some(7.0), true));
    assert!(serde_json::from_value::<ChatIn>(json!({"lines": [], "stream": {"cps": 20}})).is_err());
    assert!(serde_json::from_value::<ChatIn>(json!({"lines": [{"who": "me", "text": "안녕!", "voice": {}}]})).is_err());
    // an avatar of a chat is "me" or "other"
    assert!(chat_script(&shared, &chat, "someone").is_err());
    let mine = chat_script(&shared, &chat, "me").unwrap();
    assert_eq!((mine.me.as_str(), mine.toward, mine.rate, mine.at_once, mine.until), ("me", Some(-0.35), Some(7.0), true, None));
    assert_eq!(chat_script(&shared, &chat, "other").unwrap().toward, Some(0.35));
}

#[test]
fn a_script_the_actor_cannot_act_is_an_error_and_never_a_panic() {
    let shared = common::shared();
    let say = |text: &str| LineIn { who: "me".into(), text: text.into(), ..Default::default() };
    let script = |lines: Vec<LineIn>| Script { lines, me: "me".into(), ..Default::default() };
    // numbers that are not numbers, a pace below zero, a plan longer than a plan may be
    for (rate, until) in [(Some(f64::NAN), None), (Some(f64::INFINITY), None), (Some(-3.0), None), (None, Some(f64::NAN)), (None, Some(f64::INFINITY)), (None, Some(1e9)),
                          (Some(1e-300), None), (Some(1e-4), None), (Some(5e-324), None), (Some(0.99), None), (Some(40.5), None), (Some(1e300), None)] {
        let bad = Script { rate, until, ..script(vec![say("안녕!")]) };
        assert!(matches!(perform(&shared, &bad), Err(EngineError::Input(_) | EngineError::Performance(_))), "rate {rate:?}, until {until:?}");
    }
    // (the paces a script may be said at: the studio's 5 to 20 and the references' 3 among them)
    assert_eq!(RATES, [1.0, 40.0]);
    for rate in [1.0, 3.0, 5.0, 7.0, 20.0, 40.0] {
        assert!(perform(&shared, &Script { rate: Some(rate), ..script(vec![say("안녕!")]) }).is_ok(), "rate {rate}");
    }
    // a script of more keys than a plan holds, or longer than a plan lasts: refused while its lines are laid (the
    // error is the laying's own, an input error saying what is too much: not the finished plan's)
    let (long, busy) = ("가나다라마바사아자차카타파하 ".repeat(140), "맘".repeat(1900));
    let many = perform(&shared, &Script { rate: Some(40.0), ..script(vec![say(&busy); 12]) });
    assert!(matches!(&many, Err(EngineError::Input(m)) if m.contains("more keys than a plan holds")), "{:?}", many.err());
    let slow = perform(&shared, &Script { rate: Some(1.0), ..script(vec![say(&long); 4]) });
    assert!(matches!(&slow, Err(EngineError::Input(m)) if m.contains("a sentence ends at a time no plan has")), "{:?}", slow.err());
    // ...and heard, the same: the listener times the line as its speaker says it
    let heard = perform(&shared, &Script { me: "other".into(), rate: Some(1.0), ..script(vec![say(&long); 4]) });
    assert!(matches!(&heard, Err(EngineError::Input(m)) if m.contains("at a time no plan has")), "{:?}", heard.err());
    assert!(perform(&shared, &Script { toward: Some(f64::NAN), ..script(vec![say("안녕!")]) }).is_err());
    // (a pace of 0 is none given, as in Python)
    let paced = perform(&shared, &Script { rate: Some(0.0), ..script(vec![say("안녕!")]) }).unwrap();
    assert_eq!(paced.to_json(), perform(&shared, &script(vec![say("안녕!")])).unwrap().to_json());
    // a tag Python raises on, a feeling the rules do not know, one so strong that the eyes' rhythm runs backwards
    assert!(matches!(perform(&shared, &script(vec![say("[ ] 안녕")])), Err(EngineError::Input(_))));
    let felt = |emotion: &str, intensity: f64| LineIn { emotion: Some(avatar_engine::feeling::EmotionIn::Name(emotion.into())), intensity: Some(intensity), ..say("그런 일이 있었어. 정말이야.") };
    assert!(matches!(perform(&shared, &script(vec![felt("nothing", 0.5)])), Err(EngineError::Input(m)) if !m.contains("nothing")));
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
    assert!(timing(&shared, &Script { rate: Some(1e300), ..script.clone() }, &before, (1.1, 0)).is_err(), "words said in no time at all");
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
    // a chat's two plans, and what the time goes to: what came before each line (with_moods, once for both), each
    // avatar's own plan (its lines said, the other's timed as their speaker says them and heard), and those timings
    // alone (speak_span: every line laid a second time, by its listener)
    let ms = |runs: usize, f: &mut dyn FnMut()| {
        let start = std::time::Instant::now();
        for _ in 0..runs {
            f();
        }
        start.elapsed().as_secs_f64() * 1000.0 / runs as f64
    };
    let greeting = chat_of(&chat_file("sample-greeting-said")["chat"]);
    let sixty = ChatIn { lines: greeting.lines.iter().cycle().take(60).cloned().collect(), ..greeting.clone() };
    let chats = [("sample-greeting-said", greeting), ("sample-heaven-said", chat_of(&chat_file("sample-heaven-said")["chat"])),
                 ("sample-prison-said", chat_of(&chat_file("sample-prison-said")["chat"])), ("edge-long-message", chat_of(&chat_file("edge-long-message")["chat"])),
                 ("the greeting 15 times over", sixty)];
    for (id, chat) in &chats {
        let (me, _) = perform_chat(&shared, chat).unwrap();
        let runs = 30;
        let both = ms(runs, &mut || drop(std::hint::black_box(perform_chat(&shared, std::hint::black_box(chat)).unwrap())));
        let before = with_moods(&shared.rules, &chat.lines, None).unwrap();
        let moods = ms(runs, &mut || drop(std::hint::black_box(with_moods(&shared.rules, &chat.lines, None).unwrap())));
        let (mine, others) = (chat_script(&shared, chat, "me").unwrap(), chat_script(&shared, chat, "other").unwrap());
        let one = ms(runs, &mut || drop(std::hint::black_box(perform(&shared, &mine).unwrap())));
        let other = ms(runs, &mut || drop(std::hint::black_box(perform(&shared, &others).unwrap())));
        let alone: Vec<(Script, usize, f64)> = me.lines().iter().map(|line| {
            let k = line.line as usize;
            (Script { lines: vec![chat.lines[k].clone()], me: chat.lines[k].who.clone(), rate: chat.rate, at_once: chat.at_once, ..Default::default() }, k, line.t0)
        }).collect();
        let spans = ms(runs, &mut || {
            for (script, k, t0) in &alone {
                std::hint::black_box(timing(&shared, script, std::slice::from_ref(&before[*k]), (*t0, *k as u32)).unwrap());
            }
        });
        println!("{id}: {} lines, {:.1} s: both plans {both:.2} ms (what came before {moods:.2} ms; \"me\" alone, with its own {moods:.2} ms of that, {one:.2} ms, \"other\" {other:.2} ms; every line timed alone {spans:.2} ms)",
                 chat.lines.len(), me.duration());
    }
}
