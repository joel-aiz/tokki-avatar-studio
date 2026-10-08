mod common;

use avatar_engine::actor::{chat_script, leads, perform_chat, ChatIn};
use avatar_engine::body::{controls_at, Breath};
use avatar_engine::chat::{self, Chat, Labels, Who};
use avatar_engine::feeling::LineIn;
use avatar_engine::performance::Performance;
use avatar_engine::pyrandom::PyRandom;
use avatar_engine::{Bundle, Controls, EngineError, Shared};
use serde_json::Value;
use std::collections::BTreeMap;
use std::sync::Arc;

const FPS: f64 = 30.0;

fn ids(set: &str) -> Vec<String> {
    common::planner("chats/index.json")[set].as_array().unwrap().iter().map(|id| id.as_str().unwrap().to_string()).collect()
}

/// The chat of a chat file (engine/fixtures/out/planner/chats/<id>.json).
fn chat_of(id: &str) -> ChatIn {
    let chat = &common::planner(&format!("chats/{id}.json"))["chat"];
    let lines: Vec<LineIn> = serde_json::from_value(chat["lines"].clone()).unwrap();
    ChatIn { lines, rate: chat.get("rate").and_then(Value::as_f64), at_once: chat["at_once"].as_bool().unwrap_or(false) }
}

fn who_of(line: &LineIn) -> Who {
    match line.who.as_str() {
        "me" => Who::Me,
        "other" => Who::Other,
        who => panic!("a line of {who}"),
    }
}

/// What a reference line is judged by, as `say` takes it.
fn labels_of(line: &LineIn) -> Option<Labels> {
    let labels = Labels { emotion: line.emotion.clone(), intensity: line.intensity, beats: line.beats.clone(), hidden: line.hidden.clone(), reaction: line.reaction.clone() };
    (labels != Labels::default()).then_some(labels)
}

/// Every control of two plans' frames at one moment of the app's clock is the same (1e-6), for a motion type; else what
/// differs first.
fn frame_differs(a: &Controls, b: &Controls) -> Option<String> {
    let near = |x: f32, y: f32| (f64::from(x) - f64::from(y)).abs() <= 1e-6;
    for (bone, v) in &a.bones {
        let w = b.bones.get(bone).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
        if !(0..5).all(|j| near(v[j], w[j])) {
            return Some(format!("bone {bone}: {v:?} / {w:?}"));
        }
    }
    for (bone, w) in &b.bones {
        if !a.bones.contains_key(bone) && !(0..5).all(|j| near([0.0, 0.0, 0.0, 1.0, 1.0][j], w[j])) {
            return Some(format!("bone {bone}: none / {w:?}"));
        }
    }
    let morphs = |c: &Controls| -> BTreeMap<(String, String), f32> { c.morphs.iter().flat_map(|(p, ts)| ts.iter().map(move |(t, v)| ((p.clone(), t.clone()), *v))).collect() };
    let (ma, mb) = (morphs(a), morphs(b));
    for key in ma.keys().chain(mb.keys()) {
        let (x, y) = (ma.get(key).copied().unwrap_or(0.0), mb.get(key).copied().unwrap_or(0.0));
        if !near(x, y) {
            return Some(format!("shape {}.{}: {x} / {y}", key.0, key.1));
        }
    }
    for part in a.opacity.keys().chain(b.opacity.keys()) {
        match (a.opacity.get(part), b.opacity.get(part)) {
            (Some(x), Some(y)) if near(*x, *y) => {}
            (x, y) => return Some(format!("opacity {part}: {x:?} / {y:?}")),
        }
    }
    for role in a.tints.keys().chain(b.tints.keys()) {
        match (a.tints.get(role), b.tints.get(role)) {
            (Some((n, x)), Some((m, y))) if n == m && near(*x, *y) => {}
            (x, y) => return Some(format!("tint {role}: {x:?} / {y:?}")),
        }
    }
    None
}

/// A plan with its breath, for drawing its frames.
struct Playing {
    plan: Arc<Performance>,
    breath: Breath,
}

impl Playing {
    fn new(shared: &Shared, plan: Arc<Performance>) -> Playing {
        let breath = Breath::new(plan.body(), plan.duration(), shared.acting.fps);
        Playing { plan, breath }
    }

    /// The controls at a moment of the app's clock.
    fn at(&self, shared: &Shared, now: f64, motion_type: &str) -> Controls {
        controls_at(shared, &self.plan, &self.breath, now - self.plan.origin(), motion_type, &BTreeMap::new()).unwrap()
    }
}

/// The first frame (30 a second, of the app's clock) in `from..until` at which two plans differ, and how. `every`: one
/// frame in so many is drawn (1: each).
fn first_difference(shared: &Shared, a: &Playing, b: &Playing, from: f64, until: f64, every: usize, types: &[&str], frames: &mut usize) -> Option<(f64, String)> {
    let mut f = (from * FPS).ceil().max(0.0) as usize;
    while (f as f64) / FPS < until {
        let now = f as f64 / FPS;
        for motion_type in types {
            *frames += 1;
            if let Some(what) = frame_differs(&a.at(shared, now, motion_type), &b.at(shared, now, motion_type)) {
                return Some((now, format!("{motion_type}: {what}")));
            }
        }
        f += every;
    }
    None
}

// ---------------------------------------------------------------- with no arrival times: Python's chat
/// Messages said without a time of arrival follow one another as in a script: the chat's plans (to their own
/// length) are actor::perform_chat's, which are Python's, to the last key, wherever both sides speak. Where only one
/// does, the speaker's plan is still the same; the listener's differs (it takes part from the first line here, and so
/// has a mood from what it hears).
#[test]
fn no_arrival_times_is_the_actors_chat() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chats, mut both, mut lone, mut lone_differs) = (0, 0, 0, 0);
    for set in ["samples", "rules", "edges", "corpus", "v4"] {
        for (k, id) in ids(set).iter().enumerate() {
            // (every chat of the small sets, a third of the large ones)
            if matches!(set, "corpus" | "v4") && k % 3 != 0 {
                continue;
            }
            let given = chat_of(id);
            let mut chat = Chat::with(&bundle, given.rate, given.at_once).unwrap();
            for line in &given.lines {
                chat.say(who_of(line), &line.text, None, labels_of(line)).unwrap_or_else(|e| panic!("{id}: {e}"));
            }
            let (me, other) = chat.plans_to(None).unwrap_or_else(|e| panic!("{id}: {e}"));
            let (want_me, want_other) = perform_chat(&bundle.shared, &given).unwrap();
            let speakers: std::collections::BTreeSet<&str> = given.lines.iter().map(|line| line.who.as_str()).collect();
            chats += 1;
            if speakers.len() == 2 {
                assert_eq!(me.to_json(), want_me.to_json(), "{id}: me");
                assert_eq!(other.to_json(), want_other.to_json(), "{id}: other");
                both += 1;
                // ...and the lines are told with the times their speakers say them
                let lines = chat.lines();
                assert_eq!(lines.len(), given.lines.len(), "{id}");
                for (line, given) in lines.iter().zip(&given.lines) {
                    let plan = if given.who == "me" { &want_me } else { &want_other };
                    assert_eq!(line.who, who_of(given));
                    match plan.lines().iter().find(|said| said.speaker == "bot" && said.text == line.text && said.t0 == line.start) {
                        Some(said) => assert_eq!((line.end, &line.chars), (said.t1, &said.chars), "{id}"),
                        None => assert!(line.chars.is_empty() && line.start == line.end, "{id}: a line that says nothing"),
                    }
                }
            } else if let Some(speaker) = speakers.first() {
                // (the plans are as long as each other: the listener's own length may differ, so the speaker's is
                // compared without its length and the passes over it)
                let (mine, want) = if *speaker == "me" { (&me, &want_me) } else { (&other, &want_other) };
                let (mine, want) = (mine.to_json(), want.to_json());
                for layer in ["emotion", "accent", "gaze", "look", "mouth", "head", "body"] {
                    assert_eq!(mine["layers"][layer], want["layers"][layer], "{id}: the speaker's {layer}");
                }
                assert_eq!((&mine["gestures"], &mine["marks"], &mine["effects"], &mine["lines"]), (&want["gestures"], &want["marks"], &want["effects"], &want["lines"]), "{id}");
                let (hears, want) = if *speaker == "me" { (&other, &want_other) } else { (&me, &want_me) };
                lone += 1;
                lone_differs += (hears.to_json() != want.to_json()) as usize;
            } else if !given.lines.is_empty() {
                assert_eq!((me.to_json(), other.to_json()), (want_me.to_json(), want_other.to_json()), "{id}: nobody speaks");
            } else {
                // (no message at all: a chat that waits. Its avatars each have their own rhythm of the eyes, where a
                // script's two have one; "me" has the script's)
                assert_eq!(me.to_json(), want_me.to_json(), "{id}: no lines");
                assert!(other.duration() == want_other.duration() && other.to_json() != want_other.to_json(), "{id}: no lines");
            }
        }
    }
    assert!(chats > 300 && both > 250 && lone >= 2);
    println!("{chats} chats said without arrival times: {both} with both sides speaking have the actor's plans; of {lone} with one side speaking the listener's plan differs in {lone_differs}");
}

// ---------------------------------------------------------------- the start margin
/// No line lays anything earlier than the start margin before its own start: a key of any layer, a blink, a clip, in
/// either avatar's plan, over every reference chat. So a line that starts its margin after it arrived lays nothing
/// before it arrived.
#[test]
fn a_line_lays_nothing_earlier_than_the_margin_before_its_start() {
    let shared = common::shared();
    let margin = chat::start_margin(&shared.rules);
    let rules = &shared.rules;
    assert!((margin - (rules.lead + rules.ease_in + rules.take.last().unwrap()[0] + chat::MARGIN_SLACK)).abs() < 1e-12);
    let (mut lines, mut longest, mut at) = (0, 0.0f64, String::new());
    for set in ["samples", "rules", "edges", "corpus", "v4"] {
        for id in ids(set) {
            let chat = chat_of(&id);
            for who in ["me", "other"] {
                for lead in leads(&shared, &chat_script(&shared, &chat, who).unwrap()).unwrap() {
                    let before = lead.start - lead.earliest;
                    assert!(before <= margin - chat::MARGIN_SLACK + 1e-9, "{id} ({who}), line {}: something is laid {before} s before its start", lead.line);
                    lines += 1;
                    if before > longest {
                        (longest, at) = (before, format!("{id} ({who}) line {}", lead.line));
                    }
                }
            }
        }
    }
    assert!(lines > 9_000 && longest > 0.5, "{lines} lines, the longest lead {longest} ({at})");
    println!("{lines} lines laid: the earliest thing of a line is {longest:.4} s before its start ({at}); the margin is {margin:.4} s");
}

// ---------------------------------------------------------------- a message joined
/// The messages of a chat arriving one by one as in a real chat: some while the line before is still said, some as
/// its face goes back to rest, some long after. `gaps`: s after the end of the line before (below 0: before it).
fn arrivals(rng: &mut PyRandom, chat: &Chat, last_at: f64) -> f64 {
    let lines = chat.lines();
    let Some(last) = lines.iter().rev().find(|line| !line.chars.is_empty()) else { return last_at + rng.uniform(0.0, 3.0) };
    let at = match rng.below(4) {
        0 => rng.uniform(last.start, last.end),          // while it is said
        1 => last.end + rng.uniform(-0.6, 1.2),          // as its face goes back to rest
        2 => last.end + rng.uniform(1.2, 4.0),           // a little after
        _ => last.end + rng.uniform(4.0, 9.0),           // long after
    };
    at.max(last_at)
}

/// The chats joined message by message: the 16 samples (shown at once, as a chat is), some chats judged by the model's
/// labels, and rule chats with an effect, emoji alone, a hidden feeling, a long gesture, a laugh, a tongue.
fn joined_chats() -> Vec<(String, ChatIn)> {
    let mut chats: Vec<String> = ids("samples").into_iter().filter(|id| id.ends_with("-once")).collect();
    chats.extend(ids("v4").into_iter().step_by(37));
    chats.extend(["rule-effects", "rule-emoji-only", "rule-masked-fine", "rule-gesture-dizzy-비틀", "rule-laugh", "rule-tongue"].map(String::from));
    let mut chats: Vec<(String, ChatIn)> = chats.into_iter().map(|id| { let chat = chat_of(&id); (id, chat) }).collect();
    // ...and chats made for what the references have little of: one side saying strong lines of one feeling in a row
    // (an effect on the eyes that the next line would take up again), long lines (a face that settles), short ones
    let felt = |who: &str, text: &str, emotion: &str, intensity: f64| LineIn {
        who: who.into(), text: text.into(), emotion: Some(avatar_engine::feeling::EmotionIn::Name(emotion.into())), intensity: Some(intensity), ..Default::default()
    };
    let effects = vec![felt("me", "너무 슬퍼서 눈물이 나.", "sad", 1.0), felt("me", "정말 슬퍼.", "sad", 1.0), felt("me", "계속 눈물이 나.", "sad", 1.0), felt("me", "아 슬퍼.", "sad", 0.7),
                       felt("other", "보고 싶었어.", "love", 1.0), felt("other", "정말이야.", "love", 1.0), felt("other", "졸려.", "tired", 1.0), felt("other", "너무 졸려.", "tired", 1.0),
                       felt("me", "응.", "sad", 1.0), felt("me", "응응.", "sad", 1.0)];
    let long = "오늘은 아침부터 저녁까지 정말 이런저런 일이 끝도 없이 많아서 하나하나 다 이야기하려면 시간이 한참 걸릴 것 같은데 그래도 천천히 들어 줄 수 있겠니";
    let settling = vec![felt("me", long, "sad", 0.8), felt("other", "응.", "calm", 0.4), felt("other", long, "joy", 0.9), felt("me", "그래.", "worry", 0.7), felt("me", long, "angry", 0.9),
                        felt("other", long, "fear", 0.9), felt("me", "응.", "tired", 0.9)];
    // (a face held about five seconds has just settled when its line ends: a line joined then must come in after it)
    let mut settled = Vec::new();
    for n in [29, 30, 31, 30, 29, 31, 30] {
        let (who, other) = if settled.len() % 4 == 0 { ("me", "other") } else { ("other", "me") };
        settled.push(felt(who, &format!("{}.", "나".repeat(n)), "calm", 0.6));
        settled.push(felt(other, "응.", "joy", 0.7));
    }
    for round in 0..3 {
        chats.push((format!("made-effects-{round}"), ChatIn { lines: effects.clone(), rate: None, at_once: false }));
        chats.push((format!("made-settling-{round}"), ChatIn { lines: settling.clone(), rate: None, at_once: false }));
        chats.push((format!("made-settled-{round}"), ChatIn { lines: settled.clone(), rate: None, at_once: false }));
    }
    chats
}

/// After every message the plans are made again; each new plan is the plan before it on the frames before the
/// message arrived: every control of both avatars. Every frame of the 3 s before the arrival and one in ten of the
/// earlier ones for the human type, the last 1.5 s for two more (`a_message_joined_changes_no_frame_before_it` draws
/// every frame of all three, in several rounds of arrival times: run it with --release --ignored).
#[test]
fn a_message_joined_changes_nothing_before_it() {
    joined(1, false);
}

#[test]
#[ignore]
fn a_message_joined_changes_no_frame_before_it() {
    joined(4, true);
}

fn joined(rounds: u64, every_frame: bool) {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let chats = joined_chats();
    let (mut joins, mut frames, mut during, mut resting) = (0, 0usize, 0, 0);
    for (n, (id, given)) in chats.iter().enumerate() {
        for round in 0..rounds {
            let mut rng = PyRandom::new(2026 + 7 * n as u64 + round);
            // (a chat's messages are shown whole; the made chats say theirs through)
            let mut chat = Chat::with(&bundle, None, !id.starts_with("made-")).unwrap();
            let mut at = 0.0;
            let plans = chat.plans(at).unwrap();
            let mut before = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
            for (k, line) in given.lines.iter().enumerate() {
                at = arrivals(&mut rng, &chat, at);
                let ended = chat.lines().iter().rev().find(|line| !line.chars.is_empty()).map_or(0.0, |line| line.end);
                chat.say(who_of(line), &line.text, Some(at), labels_of(line)).unwrap_or_else(|e| panic!("{id} line {k}: {e}"));
                let plans = chat.plans(at).unwrap_or_else(|e| panic!("{id} line {k}: {e}"));
                let after = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                for (who, (was, now)) in ["me", "other"].iter().zip(before.iter().zip(&after)) {
                    let found = if every_frame {
                        first_difference(shared, was, now, 0.0, at, 1, &["human", "tub", "suit"], &mut frames)
                    } else {
                        first_difference(shared, was, now, at - 3.0, at, 1, &["human"], &mut frames)
                            .or_else(|| first_difference(shared, was, now, 0.0, at - 3.0, 10, &["human"], &mut frames))
                            .or_else(|| first_difference(shared, was, now, at - 1.5, at, 1, &["tub", "suit"], &mut frames))
                    };
                    if let Some((when, what)) = found {
                        panic!("{id} (round {round}), {who}: the plan with line {k} (arrived at {at:.3}, the line before ended at {ended:.3}) differs at {when:.3} s: {what}");
                    }
                }
                joins += 1;
                during += (at < ended) as usize;
                resting += (at > ended + 1.2) as usize;
                before = after;
            }
        }
    }
    assert!(joins as u64 > 150 * rounds && during as u64 > 30 * rounds && resting as u64 > 50 * rounds && frames > 40_000,
            "{joins} joins, {during} while a line is said, {resting} at rest, {frames} frames");
    println!("{joins} messages joined in {} chats ({during} while the line before was said, {resting} after it had come to rest): {frames} frames of both avatars the same before each",
             chats.len() as u64 * rounds);
}

/// A face held about five seconds has just settled a little when its line ends (the actor lets a face held long
/// settle, and decides it by when the next face comes: at a script's end, the rest). A line that arrives while that
/// line is said is joined right after it: the settling the plan before had laid stays, and the new face comes in after
/// it. Lines of every length around five seconds, the next said by the same one or by the other, arriving at moments
/// through the settling.
#[test]
fn a_face_that_has_settled_stays_settled_when_a_line_is_joined() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let calm = || Some(Labels { emotion: Some(avatar_engine::feeling::EmotionIn::Name("calm".into())), intensity: Some(0.6), ..Default::default() });
    let (mut joins, mut frames, mut settled) = (0, 0usize, 0);
    for n in 28..=36 {
        let long = format!("{}.", "나".repeat(n));
        for next in [Who::Me, Who::Other] {
            for step in 0..7 {
                let mut chat = Chat::with(&bundle, None, false).unwrap();
                chat.say(Who::Me, &long, Some(0.0), calm()).unwrap();
                let line = chat.lines()[0].clone();
                // (from 3 s into the line, when a settling begins, to the last moment the next is joined right after)
                let at = line.start + 2.8 + 0.25 * step as f64;
                if at > line.end - chat::start_margin(&shared.rules) {
                    continue;
                }
                let plans = chat.plans(at).unwrap();
                let before = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                let keys = |plan: &Performance| plan.to_json()["layers"]["emotion"]["keys"]["expr:calm"].as_array().map_or(0, Vec::len);
                settled += (keys(&before[0].plan) > 4) as usize;
                // (a face of another feeling: the calm one goes as it comes)
                chat.say(next, "응.", Some(at), Some(Labels { emotion: Some(avatar_engine::feeling::EmotionIn::Name("surprise".into())), intensity: Some(0.8), ..Default::default() })).unwrap();
                assert!((chat.lines()[1].start - line.end).abs() < 1e-9, "joined right after the line");
                let plans = chat.plans(at).unwrap();
                let after = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                for (who, (was, now)) in ["me", "other"].iter().zip(before.iter().zip(&after)) {
                    if let Some((when, what)) = first_difference(shared, was, now, 0.0, at, 1, &["human"], &mut frames) {
                        panic!("a line of {n} syllables, the next by {next:?} arriving at {at:.2} ({who}): differs at {when:.3} s: {what}");
                    }
                }
                joins += 1;
            }
        }
    }
    assert!(joins > 80 && settled > 20 && settled < joins, "{joins} joins, {settled} after a face that settles");
    println!("{joins} lines joined after a line of about 5 s ({settled} of them after a face that had settled): {frames} frames the same before each");
}

/// A second message arriving at every moment around a first one, from before it starts to seconds after it ends: lines
/// that leave something behind them (an effect on the eyes, a gesture that covers them, a question held, a sigh, a
/// laugh, a tongue), the second said by the same one or by the other. `step`: s between the moments tried.
fn joined_at_every_moment(step: f64, every: usize) {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let felt = |emotion: &str, intensity: f64| Some(Labels { emotion: Some(avatar_engine::feeling::EmotionIn::Name(emotion.into())), intensity: Some(intensity), ..Default::default() });
    let firsts: Vec<(&str, Option<Labels>)> = vec![
        ("응 그래. 반가워.", None), ("너무 슬퍼서 눈물이 나.", felt("sad", 1.0)), ("너무 졸려서 눈이 감겨.", felt("tired", 1.0)), ("[비틀] 어지러워.", None),
        ("정말 괜찮아?", None), ("됐어. 몰라.", felt("sulky", 0.9)), ("ㅋㅋㅋㅋ 진짜 웃겨", None), ("메롱~", None), ("사랑해.", felt("love", 1.0)), ("😭😭😭", None),
    ];
    let (mut joins, mut frames) = (0, 0usize);
    for (text, labels) in &firsts {
        for next in [Who::Me, Who::Other] {
            let mut first = Chat::with(&bundle, None, false).unwrap();
            first.say(Who::Me, text, Some(1.0), labels.clone()).unwrap();
            let line = first.lines()[0].clone();
            let mut at = line.start - 0.5;
            while at < line.end + 3.0 {
                let plans = first.plans(at).unwrap();
                let before = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                let mut chat = first.clone();
                chat.say(next, text, Some(at), labels.clone()).unwrap();
                let plans = chat.plans(at).unwrap();
                let after = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                for (who, (was, now)) in ["me", "other"].iter().zip(before.iter().zip(&after)) {
                    if let Some((when, what)) = first_difference(shared, was, now, 0.0, at, every, &["human"], &mut frames) {
                        panic!("{text:?} said again by {next:?}, arriving at {at:.3} (the first is said {:.3} to {:.3}), {who}: differs at {when:.3} s: {what}", line.start, line.end);
                    }
                }
                joins += 1;
                at += step;
            }
        }
    }
    println!("{joins} second messages joined at moments {step} s apart around {} first ones: {frames} frames the same before each", firsts.len());
}

#[test]
fn a_message_joined_at_any_moment_changes_nothing_before_it() {
    joined_at_every_moment(0.45, 2);
}

/// (the same at moments 0.04 s apart, every frame: with --release --ignored)
#[test]
#[ignore]
fn a_message_joined_at_every_moment_changes_no_frame_before_it() {
    joined_at_every_moment(0.04, 1);
}

/// A sample chat said as it would arrive (seeded gaps), up to its last message. -> the chat and that message's arrival.
fn arrived(bundle: &Bundle, id: &str, seed: u64) -> (Chat, f64) {
    let given = chat_of(id);
    let mut rng = PyRandom::new(seed);
    let mut chat = Chat::new(bundle);
    let mut at = 0.0;
    for line in &given.lines {
        at = arrivals(&mut rng, &chat, at);
        chat.say(who_of(line), &line.text, Some(at), labels_of(line)).unwrap();
    }
    (chat, at)
}

// ---------------------------------------------------------------- asked again later
/// The plans asked for again later, with no new message, are the plans asked for before on every frame up to the
/// later moment (the app asks again within 40 s: every 30 s while idle, and at every message); and a plan differs from
/// a later one only in its last seconds (UNSETTLED), where its eyes come to rest and the later one's go on.
#[test]
fn plans_asked_for_later_are_the_same_until_then() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let (mut frames, mut pairs, mut least) = (0usize, 0, f64::INFINITY);
    for (n, id) in ids("samples").iter().filter(|id| id.ends_with("-once")).enumerate().filter(|(n, _)| n % 4 == 0) {
        let (mut chat, last_at) = arrived(&bundle, id, 77 + n as u64);
        let end = chat.lines().last().unwrap().end;
        // asked while the last line is said, as it ends, and idle after; each again 3, 20 and 40 s later
        for now in [last_at + 0.2, end + 0.5, end + 31.0] {
            let plans = chat.plans(now).unwrap();
            let first = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
            assert!(first[0].plan.duration() + first[0].plan.origin() >= now + chat::HORIZON - 1e-9, "{id}: the plans last a horizon past now");
            for later in [3.0, 20.0, 40.0] {
                let plans = chat.plans(now + later).unwrap();
                let second = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                for (who, (a, b)) in ["me", "other"].iter().zip(first.iter().zip(&second)) {
                    // (every frame of the seconds after the first moment when the second is near, one in four else; one in
                    // seven of those before)
                    let found = first_difference(shared, a, b, 0.0, now - 2.0, 7, &["human"], &mut frames)
                        .or_else(|| first_difference(shared, a, b, now - 2.0, now + later, if later > 5.0 { 4 } else { 1 }, &["human"], &mut frames));
                    if let Some((when, what)) = found {
                        panic!("{id}, {who}: the plans of {now:.2} and of {later} s later differ at {when:.3} s: {what}");
                    }
                    // ...and beyond: where the earlier plan first differs from the later one, before its end
                    let ends = a.plan.duration() + a.plan.origin();
                    let beyond = first_difference(shared, a, b, now + later, ends - 2.0 * chat::UNSETTLED, 5, &["human"], &mut frames)
                        .or_else(|| first_difference(shared, a, b, (now + later).max(ends - 2.0 * chat::UNSETTLED), ends, 1, &["human"], &mut frames));
                    if let Some((when, _)) = beyond {
                        least = least.min(when - ends);
                        assert!(ends - when <= chat::UNSETTLED, "{id}, {who}: the plan of {now:.2} is not final {:.2} s before its end", ends - when);
                    }
                    pairs += 1;
                }
            }
        }
    }
    assert!(pairs >= 70 && least < 0.0 && least.is_finite());
    println!("{pairs} pairs of plans asked for again 3, 20 and 40 s later: the same on {frames} frames; the earlier plan differs at the earliest {:.2} s before its end (within UNSETTLED = {} s)", -least, chat::UNSETTLED);
}

// ---------------------------------------------------------------- waiting
/// After the last line the avatars are alive while they wait: over 30 s the lids blink, the eyes dart and the body
/// breathes; and the plans last a horizon past the moment they were asked for.
#[test]
fn waiting_is_alive() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let mut chat = Chat::new(&bundle);
    chat.say(Who::Other, "안녕! 오랜만이야.", Some(0.5), None).unwrap();
    chat.say(Who::Me, "응 그래. 반가워.", Some(2.0), None).unwrap();
    let end = chat.lines().last().unwrap().end;
    let now = end + 0.5;
    for plan in [chat.plans(now).unwrap().0, chat.plans(now).unwrap().1] {
        assert!(plan.origin() == 0.0 && plan.duration() >= now + chat::HORIZON, "the plan lasts to {} at the least: {}", now + chat::HORIZON, plan.duration());
        let playing = Playing::new(shared, Arc::clone(&plan));
        let (mut blinks, mut shut, mut darts, mut last_gaze) = (0, false, 0, f64::NAN);
        let (mut small, mut large) = (f32::INFINITY, f32::NEG_INFINITY);
        for f in 0..(30.0 * FPS) as usize {
            let t = end + 2.0 + f as f64 / FPS;
            let lid = plan.value("blink", "blink", t);
            if lid > 0.9 && !shut {
                blinks += 1;
            }
            shut = lid > 0.9;
            let gaze = plan.value("saccade", "gaze_x", t);
            darts += ((gaze - last_gaze).abs() > 1e-4) as usize;
            last_gaze = gaze;
            let root = playing.at(shared, t, "human").bones.get("root").copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
            (small, large) = (small.min(root[4]), large.max(root[4]));
        }
        assert!(blinks >= 4 && darts >= 60 && large - small > 0.005, "{blinks} blinks, the eyes moving on {darts} frames, the body between {small} and {large} over 30 s");
        // ...and at rest but for those: no feeling on the face, the mouth shut
        let pose = plan.pose(&shared.acting, end + 10.0);
        assert!(pose.iter().all(|(ch, v)| !(ch.starts_with("expr:") || ch.starts_with("mouth_")) || v.abs() < 1e-9), "{pose:?}");
    }
}

// ---------------------------------------------------------------- what is refused
fn plans_json(chat: &mut Chat, now: f64) -> (Value, Value) {
    let (me, other) = chat.plans(now).unwrap();
    (me.to_json(), other.to_json())
}

/// A message that is refused leaves the chat as it was: its lines and the plans asked for next are the same as before.
#[test]
fn a_refused_message_leaves_the_chat_as_it_was() {
    use avatar_engine::feeling::{BeatIn, EmotionIn, HiddenIn, ReactionIn};
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut chat = Chat::new(&bundle);
    chat.say(Who::Other, "나 오늘 시험 봤어.", Some(1.0), None).unwrap();
    chat.say(Who::Me, "어땠어? 잘 봤어?", Some(4.0), None).unwrap();
    let now = 6.0;
    let (lines, plans) = (chat.lines(), plans_json(&mut chat, now));
    let named = |emotion: &str| Some(EmotionIn::Name(emotion.into()));
    let beat = |beat: BeatIn| Some(Labels { beats: Some(vec![Some(beat)]), ..Default::default() });
    let long = "가".repeat(chat::TEXT_MAX + 1);
    let secret = "비밀번호는 1234야";
    let refused: Vec<(&str, &str, Option<f64>, Option<Labels>)> = vec![
        ("longer than a message may be", long.as_str(), Some(7.0), None),
        ("an arrival that is not a number", secret, Some(f64::NAN), None),
        ("an arrival that is not a number", secret, Some(f64::INFINITY), None),
        ("an arrival below 0", secret, Some(-1.0), None),
        ("an arrival no clock has", secret, Some(1e12), None),
        ("an arrival before the one before", secret, Some(3.9), None),
        ("a feeling the bundle does not have", secret, Some(7.0), Some(Labels { emotion: named("nothing"), ..Default::default() })),
        ("a level that is not a number", secret, Some(7.0), Some(Labels { emotion: named("joy"), intensity: Some(f64::NAN), ..Default::default() })),
        ("a face the bundle does not have", secret, Some(7.0), beat(BeatIn { emotion: named("joy"), face: Some("nothing".into()), ..Default::default() })),
        ("an act the bundle does not have", secret, Some(7.0), beat(BeatIn { emotion: named("joy"), face: Some("joy".into()), act: Some("nothing".into()), ..Default::default() })),
        ("a cue the bundle does not have", secret, Some(7.0), beat(BeatIn { emotion: named("joy"), cue: Some("nothing".into()), ..Default::default() })),
        ("a hidden feeling the bundle does not have", secret, Some(7.0), Some(Labels { hidden: Some(HiddenIn { emotion: "nothing".into(), n: 0 }), ..Default::default() })),
        ("a reaction the bundle does not have", secret, Some(7.0), Some(Labels { reaction: Some(ReactionIn { emotion: EmotionIn::Name("nothing".into()), intensity: None }), ..Default::default() })),
        ("a tag without a name", "[ ] 비밀번호는 1234야", Some(7.0), None),
        ("a tag whose level is no number", "[기쁨:abc]비밀번호는 1234야", Some(7.0), None),
    ];
    for (what, text, at, labels) in refused {
        let error = chat.say(Who::Me, text, at, labels).expect_err(what);
        assert!(matches!(error, EngineError::Input(_) | EngineError::UnknownFeeling(_)), "{what}: {error}");
        // (an error says what is wrong, never what was written)
        assert!(!error.to_string().contains("1234") && !error.to_string().contains("비밀") && !error.to_string().contains("가가"), "{what}: {error}");
        assert_eq!(chat.lines(), lines, "{what}: the lines");
        assert_eq!(plans_json(&mut chat, now), plans, "{what}: the plans");
    }
    // a message without labels, a sentence without a judgement (None, not an empty one), the longest message: taken
    chat.say(Who::Other, &"가".repeat(chat::TEXT_MAX), Some(7.0), None).unwrap();
    chat.say(Who::Me, "응. 그랬구나.", Some(8.0), Some(Labels { beats: Some(vec![None, Some(BeatIn { emotion: named("calm"), ..Default::default() })]), ..Default::default() })).unwrap();
    assert_eq!(chat.lines().len(), 4);

    // messages faster than they are acted: one that would wait longer than BACKLOG is refused, and the chat goes on
    // once the clock has caught up
    let mut chat = Chat::with(&bundle, None, false).unwrap();
    let story = "그래서 말이야 어제는 정말 긴 하루였어 ".repeat(12);
    let mut taken = 0;
    let waiting = loop {
        match chat.say(Who::Other, &story, Some(1.0), None) {
            Ok(()) => taken += 1,
            Err(error) => break error,
        }
        assert!(taken < 100, "the backlog is not bounded");
    };
    assert!(matches!(&waiting, EngineError::Input(m) if m.contains("still being acted")), "{waiting}");
    let end = chat.lines().last().unwrap().end;
    assert!(taken >= 3 && end > 1.0 + chat::BACKLOG && end < 1.0 + chat::BACKLOG + 200.0, "{taken} long messages, to {end} s");
    assert_eq!(chat.lines().len(), taken);
    let (lines, plans) = (chat.lines(), plans_json(&mut chat, 2.0));
    assert!(chat.say(Who::Me, "응.", None, None).is_err(), "a message with no time of its own waits as long");
    assert_eq!((chat.lines(), plans_json(&mut chat, 2.0)), (lines, plans));
    chat.say(Who::Me, "응.", Some(end - chat::BACKLOG + 1.0), None).unwrap();

    // a chat's own settings
    assert!(Chat::with(&bundle, Some(0.5), true).is_err() && Chat::with(&bundle, Some(f64::NAN), true).is_err());
    assert!(Chat::with(&bundle, Some(7.0), false).is_ok() && Chat::with(&bundle, None, true).is_ok());
}

/// Times a clock does not have, asked with: an error (never a panic), or the plans; the chat stays as it was.
#[test]
fn odd_times() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut chat = Chat::new(&bundle);
    // (no message yet: two avatars at rest, alive)
    let (me, other) = chat.plans(0.0).unwrap();
    assert!(me.lines().is_empty() && me.duration() >= chat::HORIZON && me.to_json()["layers"]["blink"]["keys"]["blink"].as_array().unwrap().len() > 30 && other.origin() == 0.0);
    // (...each with its own rhythm: the two do not blink and look about as one)
    for layer in ["blink", "saccade"] {
        assert_ne!(me.to_json()["layers"][layer], other.to_json()["layers"][layer], "{layer}");
    }
    assert_ne!(me.to_json()["alive"], other.to_json()["alive"]);
    assert_eq!(chat.said(0.0), None);
    for now in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY, -0.5, 1e12, chat::CLOCK_MAX * 1.01] {
        assert!(matches!(chat.plans(now), Err(EngineError::Input(_))), "now {now}");
        assert_eq!(chat.said(now), None);
    }
    assert!(chat.say(Who::Me, "안녕!", Some(1e12), None).is_err() && chat.lines().is_empty());
    chat.say(Who::Me, "안녕!", Some(3.0), None).unwrap();
    chat.say(Who::Other, "", Some(3.5), None).unwrap();
    chat.say(Who::Other, "응, 안녕!", Some(3.5), None).unwrap();
    // asked for an earlier moment than before: the plans (the chat is not changed by asking)
    let later = plans_json(&mut chat, 30.0);
    let earlier = plans_json(&mut chat, 4.0);
    assert!(earlier.0["duration"].as_f64().unwrap() < later.0["duration"].as_f64().unwrap());
    assert_eq!(plans_json(&mut chat, 30.0), later);
    // the lines are told with their times: said a margin after they arrived at the earliest, one after another
    let lines = chat.lines();
    let margin = chat::start_margin(&bundle.shared.rules);
    assert_eq!(lines.iter().map(|line| (line.who, line.text.as_str())).collect::<Vec<_>>(), [(Who::Me, "안녕!"), (Who::Other, ""), (Who::Other, "응, 안녕!")]);
    assert!((lines[0].start - (3.0 + margin)).abs() < 1e-9 && lines[0].end > lines[0].start && lines[2].start >= lines[0].end - 1e-9 && lines[2].start >= 3.5 + margin - 1e-9);
    assert!(lines[1].chars.is_empty() && lines[1].start == lines[1].end, "a message that says nothing: {:?}", lines[1]);
    assert_eq!(chat.said(lines[0].start - 0.01), None);
    assert_eq!(chat.said(lines[0].start + 0.01), Some((0, 1)));
    assert_eq!(chat.said(lines[2].end - 0.01).map(|(line, _)| line), Some(2));
    assert_eq!(chat.said(lines[2].end + 5.0), None);
    // a time of arrival may be left out after ones given: the message follows the one before
    chat.say(Who::Me, "그래.", None, None).unwrap();
    assert!((chat.lines()[3].start - chat.lines()[2].end).abs() < 1e-9);
    // a clock far along (a chat opened long after the app's clock began)
    let mut late = Chat::new(&bundle);
    late.say(Who::Me, "안녕!", Some(5e8), None).unwrap();
    let (me, _) = late.plans(5e8).unwrap();
    assert!(me.origin() > 4.9e8 && (late.lines()[0].start - (5e8 + margin)).abs() < 1e-6 && me.duration() < 200.0);
    assert!(matches!(late.plans(100.0), Err(EngineError::Input(_))), "a moment before the origin");
}

// ---------------------------------------------------------------- a long chat
/// How far two frames' controls are apart in the face and the body: (px a bone is moved, degrees turned, share of its
/// size, a shape's weight).
fn apart(a: &Controls, b: &Controls) -> (f32, f32, f32, f32) {
    let rest = [0.0, 0.0, 0.0, 1.0, 1.0];
    let (mut moved, mut turned, mut sized, mut shaped) = (0.0f32, 0.0f32, 0.0f32, 0.0f32);
    for bone in a.bones.keys().chain(b.bones.keys()) {
        let (x, y) = (a.bones.get(bone).unwrap_or(&rest), b.bones.get(bone).unwrap_or(&rest));
        moved = moved.max((x[0] - y[0]).abs()).max((x[1] - y[1]).abs());
        turned = turned.max((x[2] - y[2]).abs());
        sized = sized.max((x[3] - y[3]).abs()).max((x[4] - y[4]).abs());
    }
    for (part, targets) in a.morphs.iter().chain(b.morphs.iter()) {
        for target in targets.keys() {
            let weight = |c: &Controls| c.morphs.get(part).and_then(|ts| ts.get(target)).copied().unwrap_or(0.0);
            shaped = shaped.max((weight(a) - weight(b)).abs());
        }
    }
    (moved, turned, sized, shaped)
}

/// A chat of 15 minutes, a message every 30 s: it is folded on the way (the plans' origin moves on, the app's clock
/// goes on), and at the moment of a fold the avatars of the plan before and of the plan after are nearly the same
/// (the breath and the drifts begin anew: no more).
#[test]
fn a_long_chat_folds() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let texts = ["와 진짜 오랜만이야! 잘 지냈어?", "응 잘 지냈지. 너는?", "나 오늘 너무 슬펐어.", "괜찮아? 무슨 일이야.", "ㅋㅋㅋ 아니야 농담이야", "뭐야 놀랐잖아!", "미안 미안.", "고마워!"];
    let mut chat = Chat::new(&bundle);
    let mut before = chat.plans(0.0).unwrap();
    let (mut folds, mut longest, mut worst) = (Vec::new(), 0.0f64, (0.0f32, 0.0f32, 0.0f32, 0.0f32));
    for k in 0..31usize {
        let at = 30.0 * k as f64 + 1.0;
        let who = if k % 2 == 0 { Who::Other } else { Who::Me };
        chat.say(who, texts[k % texts.len()], Some(at), None).unwrap();
        let after = chat.plans(at).unwrap();
        longest = longest.max(after.0.duration());
        assert_eq!(after.0.origin(), after.1.origin());
        if after.0.origin() != before.0.origin() {
            folds.push((k, at, after.0.origin()));
            // the moment of the fold: the plan before and the plan after, in both avatars, for the frames around it
            for (was, now) in [(&before.0, &after.0), (&before.1, &after.1)] {
                let (was, now) = (Playing::new(shared, Arc::clone(was)), Playing::new(shared, Arc::clone(now)));
                for f in 0..3 {
                    let moment = at + f as f64 / FPS;
                    let d = apart(&was.at(shared, moment, "human"), &now.at(shared, moment, "human"));
                    worst = (worst.0.max(d.0), worst.1.max(d.1), worst.2.max(d.2), worst.3.max(d.3));
                    assert!(d.0 <= 3.0 && d.1 <= 1.0 && d.2 <= 0.02 && d.3 <= 0.15, "the fold at {at} s (frame {f}): moved {} px, turned {}, sized {}, shaped {}", d.0, d.1, d.2, d.3);
                }
            }
            // the plans after begin with the message that arrived: its number goes on, it starts its margin after
            let line = after.0.lines().first().expect("the message is in the plans after the fold");
            assert_eq!(line.line as usize, k, "the lines are numbered on");
            assert!((line.t0 + after.0.origin() - (at + chat::start_margin(&shared.rules))).abs() < 1e-9, "it starts {} s after it arrived", line.t0 + after.0.origin() - at);
            assert!(matches!(chat.plans(at - 5.0), Err(EngineError::Input(_))), "a moment before the origin");
        }
        // the app's clock goes on: every message is told with its times, the newest a margin after it arrived
        let lines = chat.lines();
        assert_eq!(lines.len(), k + 1);
        assert!((lines[k].start - (at + chat::start_margin(&shared.rules))).abs() < 1e-9 && lines.windows(2).all(|w| w[0].end <= w[1].start + 1e-9));
        assert_eq!(chat.said(lines[k].start + 0.05).map(|(line, _)| line), Some(k));
        before = after;
    }
    assert!(folds.len() == 1 && folds[0].2 > chat::FOLD_AFTER && chat.origin() == folds[0].2, "folded at {folds:?}");
    assert!(longest < chat::FOLD_AFTER + 30.0 + chat::HORIZON + 30.0, "the longest plan: {longest} s");
    println!("a chat of 15 minutes: folded at {:?} (message, its arrival, the new origin); the longest plan {longest:.0} s; at the fold the avatars are apart by {:.3} px, {:.3} degrees, {:.4} of a size, {:.4} of a shape",
             folds, worst.0, worst.1, worst.2, worst.3);

    // a chat left alone, asked again every 30 s for two hours: it is folded as it waits, its plans stay short
    let mut chat = Chat::new(&bundle);
    chat.say(Who::Me, "안녕!", Some(2.0), None).unwrap();
    let (mut origins, mut longest) = (std::collections::BTreeSet::new(), 0.0f64);
    for k in 0..240 {
        let now = 30.0 * k as f64 + 3.0;
        let (me, other) = chat.plans(now).unwrap();
        origins.insert(me.origin().to_bits());
        longest = longest.max(me.duration());
        assert!(me.origin() <= now && me.duration() == other.duration() && me.duration() + me.origin() >= now + chat::HORIZON);
    }
    assert!(origins.len() >= 10 && longest < chat::FOLD_AFTER + 2.0 * chat::HORIZON + 60.0, "{} origins, the longest plan {longest} s", origins.len());
    assert_eq!(chat.lines().len(), 1);
    // ...and a message long after is taken, and said its margin after it arrived
    chat.say(Who::Other, "오랜만이야!", Some(9_000.0), None).unwrap();
    assert!((chat.lines()[1].start - (9_000.0 + chat::start_margin(&shared.rules))).abs() < 1e-9);
    // a chat nobody asked about for hours: the next message folds it
    let mut chat = Chat::new(&bundle);
    chat.say(Who::Me, "안녕!", Some(2.0), None).unwrap();
    chat.say(Who::Other, "응, 안녕!", Some(20_000.0), None).unwrap();
    let (me, _) = chat.plans(20_000.5).unwrap();
    assert!(me.origin() > 19_990.0 && me.duration() < 200.0 && me.lines().len() == 1 && me.lines()[0].line == 1);
}

/// What a plan lays from a moment of the app's clock on, but for the eyes' own rhythm (which a fold begins anew): the
/// keys and gestures of the feelings, the accents, the gaze, the mouth, the head and the body, with their times from
/// that moment; the clips; the lines.
fn laid_from(plan: &Performance, from: f64) -> Vec<(String, Vec<(f64, f64)>)> {
    let json = plan.to_json();
    let since = |t: f64| t + plan.origin() - from;
    let mut out = Vec::new();
    for layer in ["emotion", "accent", "gaze", "look", "mouth", "head", "body"] {
        for (channel, keys) in json["layers"][layer]["keys"].as_object().unwrap() {
            let keys: Vec<(f64, f64)> = keys.as_array().unwrap().iter().map(|k| (since(k[0].as_f64().unwrap()), k[1].as_f64().unwrap())).filter(|(t, _)| *t >= 0.0).collect();
            if !keys.is_empty() {
                out.push((format!("{layer} {channel}"), keys));
            }
        }
        for (channel, pulses) in json["layers"][layer]["pulses"].as_object().unwrap() {
            for pulse in pulses.as_array().unwrap() {
                let keys: Vec<(f64, f64)> = pulse.as_array().unwrap().iter().map(|k| (since(k[0].as_f64().unwrap()), k[1].as_f64().unwrap())).collect();
                if keys[0].0 >= 0.0 {
                    out.push((format!("{layer} {channel} (a gesture)"), keys));
                }
            }
        }
    }
    for (kind, clips) in [("gesture", plan.gestures()), ("mark", plan.marks())] {
        out.extend(clips.iter().filter(|c| since(c.start) >= 0.0).map(|c| (format!("{kind} {}", c.name), vec![(since(c.start), c.size)])));
    }
    out.extend(plan.effects().iter().filter(|e| since(e.start) >= 0.0).map(|e| (format!("effect {}", e.name), vec![(since(e.start), since(e.end))])));
    out.extend(plan.lines().iter().filter(|l| since(l.t0) >= 0.0).map(|l| (format!("line {} {} {}", l.line, l.speaker, l.text), vec![(since(l.t0), since(l.t1))])));
    out
}

/// A fold is not seen in the acting: a message that arrives after it is acted as it would be had the chat not been
/// folded: the moods, each one's last feeling, what was heard, the gestures' and marks' rests and the lines' numbers
/// are carried over. (The same chat ten minutes earlier on the clock is not folded: its plans are the measure.)
#[test]
fn a_fold_is_not_seen_in_the_acting() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let said = |early: f64, last: &str, rested: f64| {
        let mut chat = Chat::new(&bundle);
        // a greeting waved, sad news told and heard, a mark popped: then, after a rest, the message
        chat.say(Who::Me, "안녕! 오랜만이야.", Some(597.5 - early), None).unwrap();
        chat.say(Who::Other, "진짜 화나! 나 오늘 너무 슬퍼.", Some(598.5 - early), None).unwrap();
        let rested = rested - early;
        chat.say(Who::Me, last, Some(rested), None).unwrap();
        let plans = chat.plans(rested).unwrap();
        (chat, rested, plans)
    };
    let mut compared = 0;
    for last in ["괜찮아.", "안녕! 진짜 화나! 나도 너무 슬퍼.", "안녕! 반가워."] {
        // (a chat is folded at rest, and not in the moment of a blink: the first moment after the rest that it is)
        let rested = (0..20).map(|k| 607.5 + 0.25 * k as f64).find(|rested| said(0.0, last, *rested).0.origin() > 0.0).expect("the chat is folded within 5 s of its rest");
        let (folded, at, plans) = said(0.0, last, rested);
        let (whole, early_at, early_plans) = said(300.0, last, rested);
        assert!(folded.origin() > chat::FOLD_AFTER && whole.origin() == 0.0 && (at - early_at - 300.0).abs() < 1e-9, "{last}: folded at {} / {}", folded.origin(), whole.origin());
        assert_eq!((plans.0.lines().len(), early_plans.0.lines().len()), (1, 3));
        for (who, (a, b)) in [("me", (&plans.0, &early_plans.0)), ("other", (&plans.1, &early_plans.1))] {
            let (a, b) = (laid_from(a, at + 0.02), laid_from(b, early_at + 0.02));
            assert_eq!(a.iter().map(|(what, _)| what).collect::<Vec<_>>(), b.iter().map(|(what, _)| what).collect::<Vec<_>>(), "{last} ({who}): what is laid");
            for ((what, x), (_, y)) in a.iter().zip(&b) {
                assert!(x.len() == y.len() && x.iter().zip(y).all(|(p, q)| (p.0 - q.0).abs() < 1e-6 && (p.1 - q.1).abs() < 1e-6), "{last} ({who}), {what}: {x:?} / {y:?}");
                compared += x.len();
            }
            assert!(a.len() > 5, "{last} ({who}): {} things laid", a.len());
            if who == "me" {
                // what hangs on the lines folded away: no second wave so soon after the first (the gestures' rest),
                // and under a calm "괜찮아" the sadness that was heard
                let laid = |what: &str| a.iter().any(|(name, _)| name == what);
                assert!(early_plans.0.gestures().first().is_some_and(|g| g.name == "wave" && early_at - g.start < 13.0), "the greeting was waved a while before");
                assert!(!laid("gesture wave"), "{last}: waved again");
                assert_eq!(laid("accent expr:sad (a gesture)"), last.starts_with("괜찮아"), "{last}: the feeling heard before the fold");
            }
        }
        // (the message's lines tell the same of both)
        let (a, b) = (folded.lines(), whole.lines());
        assert!(a.len() == 3 && a.iter().zip(&b).all(|(x, y)| x.text == y.text && (x.start - y.start - 300.0).abs() < 1e-6 && (x.end - y.end - 300.0).abs() < 1e-6));
    }
    println!("a message after a fold is acted as without the fold: {compared} keys and clips of both avatars the same");

    // a chat that never rests is folded all the same once it has gone on FOLD_FORCED_AFTER s (what is being said is
    // cut off: a plan cannot go on for ever)
    let mut chat = Chat::with(&bundle, Some(1.0), false).unwrap();
    chat.say(Who::Me, &"가나다라마바사 ".repeat(200), Some(1.0), None).unwrap();
    let line = chat.lines()[0].clone();
    assert!(line.end > chat::FOLD_FORCED_AFTER + 100.0, "a line said until {}", line.end);
    assert_eq!(chat.plans(chat::FOLD_FORCED_AFTER - 10.0).unwrap().0.origin(), 0.0);
    let now = chat::FOLD_FORCED_AFTER + 50.0;
    let (me, other) = chat.plans(now).unwrap();
    assert!(me.origin() == now && other.origin() == now && me.lines().is_empty() && me.duration() < 2.0 * chat::HORIZON);
    assert_eq!(chat.lines(), vec![line], "the message is still told, with the times it had");
    chat.say(Who::Other, "응.", Some(now + 1.0), None).unwrap();
    assert!((chat.lines()[1].start - (now + 1.0 + chat::start_margin(&bundle.shared.rules))).abs() < 1e-9);
}

/// How long a message takes: said and the plans made (run with `cargo test --release -p avatar-engine --test chat --
/// --ignored how_long --nocapture`).
#[test]
#[ignore]
fn how_long_a_message_takes() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let texts: Vec<LineIn> = chat_of("sample-greeting-once").lines.into_iter().chain(chat_of("sample-heaven-once").lines).collect();
    for count in [5usize, 20, 60] {
        let runs = 20;
        let (mut said, mut planned, mut idle) = (0.0, 0.0, 0.0);
        let mut length = 0.0;
        for _ in 0..runs {
            let mut chat = Chat::new(&bundle);
            let mut at = 0.0;
            for k in 0..count - 1 {
                let line = &texts[k % texts.len()];
                chat.say(who_of(line), &line.text, Some(at), labels_of(line)).unwrap();
                at = chat.lines().last().unwrap().end + 0.5;
            }
            let line = &texts[(count - 1) % texts.len()];
            let start = std::time::Instant::now();
            chat.say(who_of(line), &line.text, Some(at), labels_of(line)).unwrap();
            said += start.elapsed().as_secs_f64();
            let start = std::time::Instant::now();
            let plans = std::hint::black_box(chat.plans(at).unwrap());
            planned += start.elapsed().as_secs_f64();
            length = plans.0.duration();
            let start = std::time::Instant::now();
            std::hint::black_box(chat.plans(at + 30.0).unwrap());
            idle += start.elapsed().as_secs_f64();
        }
        let ms = |total: f64| total * 1000.0 / runs as f64;
        println!("a chat of {count} lines (plans of {length:.0} s): say {:.2} ms, plans {:.2} ms (a message: {:.2} ms); asked again while idle {:.2} ms", ms(said), ms(planned), ms(said + planned), ms(idle));
    }
}
