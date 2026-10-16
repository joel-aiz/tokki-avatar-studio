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
    let (mut chats, mut both, mut lone, mut lone_differs, mut lone_whole) = (0, 0, 0, 0, 0);
    for set in ["samples", "rules", "edges", "corpus", "v4"] {
        for (k, id) in ids(set).iter().enumerate() {
            // (every chat of the small sets, a third of the large ones)
            if matches!(set, "corpus" | "v4") && k % 3 != 0 {
                continue;
            }
            let given = chat_of(id);
            // (a wait is a script's: a live chat waits between its messages by itself)
            if given.lines.iter().any(|line| line.wait.is_some()) {
                continue;
            }
            let mut chat = Chat::with(&bundle, given.rate, given.at_once, 0).unwrap();
            for line in &given.lines {
                match &line.direct {
                    Some(direct) => chat.direct(who_of(line), &direct.to_string(), None),
                    None => chat.say(who_of(line), &line.text, None, labels_of(line)),
                }
                .unwrap_or_else(|e| panic!("{id}: {e}"));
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
                let (mine, want) = if *speaker == "me" { (&me, &want_me) } else { (&other, &want_other) };
                let (hears, want_heard) = if *speaker == "me" { (&other, &want_other) } else { (&me, &want_me) };
                lone += 1;
                lone_differs += (hears.to_json() != want_heard.to_json()) as usize;
                if mine.duration() == want.duration() {
                    // (the plans are as long as the actor's: the speaker's is the same whole)
                    assert_eq!(mine.to_json(), want.to_json(), "{id}: the speaker");
                    lone_whole += 1;
                } else {
                    // (the listener's own length differs, and with it the plans': the speaker's is compared without
                    // its length and the passes over it)
                    let (mine, want) = (mine.to_json(), want.to_json());
                    for layer in ["emotion", "accent", "gaze", "look", "mouth", "head", "body"] {
                        assert_eq!(mine["layers"][layer], want["layers"][layer], "{id}: the speaker's {layer}");
                    }
                    assert_eq!((&mine["gestures"], &mine["marks"], &mine["effects"], &mine["lines"]), (&want["gestures"], &want["marks"], &want["effects"], &want["lines"]), "{id}");
                }
            } else if !given.lines.is_empty() {
                assert_eq!((me.to_json(), other.to_json()), (want_me.to_json(), want_other.to_json()), "{id}: nobody speaks");
            } else {
                // (no message at all: a chat that waits. Its eyes' rhythm is the chat's own, each avatar's another,
                // where a script's two have the one of its first text)
                assert!(me.duration() == want_me.duration() && other.duration() == want_other.duration() && me.to_json() != other.to_json(), "{id}: no lines");
            }
        }
    }
    assert!(chats > 300 && both > 250 && lone >= 2);
    println!("{chats} chats said without arrival times: {both} with both sides speaking have the actor's plans; of {lone} with one side speaking the speaker's plan is the actor's whole in {lone_whole}, the listener's differs in {lone_differs}");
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

/// The live rules keep "what a plan laid before a line arrived stays" only while the rules' times stand to each other
/// as they do today. Each relation the property leans on, from the bundle's rules and the chat's own values: a rule
/// changed so that one of them fails is found here, with what it would break.
#[test]
fn the_live_rules_lean_on_these() {
    use avatar_engine::actor::{BLINK_APART, COVER_AHEAD, COVER_ON, COVER_PAD, MOOD_EASE, REST_AFTER, SWAP_BLINK, WINK_AHEAD};
    let shared = common::shared();
    let rules = &shared.rules;
    let live = chat::live(rules);
    let (margin, gap, ease, lead) = (live.margin, live.gap, rules.ease_in, rules.lead);
    let take = rules.take.last().unwrap()[0];
    let behaviors: Vec<_> = rules.behaviors.iter().map(|(_, b)| b).collect();
    let most = |of: &dyn Fn(&avatar_engine::rules::Behavior) -> f64| behaviors.iter().map(|b| of(b)).fold(f64::NEG_INFINITY, f64::max);
    assert!(behaviors.len() > 10);

    // nothing of a line is laid before it arrived: the face leads the words and eases in, a take comes before that
    // (`a_line_lays_nothing_earlier_than_the_margin_before_its_start` measures what lines lay), a gesture starts
    // GESTURE_LEAD before its sentence
    assert!(chat::MARGIN_SLACK >= 0.0 && margin >= lead + ease + take && margin >= rules.gesture_lead, "the margin {margin}");
    // a line is joined (no rest in between) when it starts within `gap` of the end of the line before, so it arrived
    // `margin - gap` before that end or earlier. The plan it arrived into had its rest REST_AFTER after the end and
    // began to ease the face to it EASE_IN before: the line arrived before that began (today: margin >= 2 EASE_IN),
    // and before the rest's mood began to move the eyes and the body
    assert!(chat::GAP_REST >= 0.0 && margin >= gap + ease - REST_AFTER, "a joined line would arrive after the face began to go to rest");
    // a line's first mood begins LEAD before its start: by then the body has eased (EASE_IN + MOOD_EASE) into any mood
    // it wore when the line arrived. A mood's keys laid into the ease of one before it would reshape that ease
    assert!(margin - lead >= ease + MOOD_EASE, "a line's mood would begin while the body eases into one from before it arrived");
    // the blink that hides an arriving line's eye swap begins after the line arrived by more than two blinks are
    // apart: no blink that had begun is within its reach, and it is clear of a blink's whole length
    let swap = margin - lead + rules.effect_ease / 2.0 - SWAP_BLINK;
    let blink = avatar_engine::actor::BLINK.last().unwrap().0 * most(&|b| b.blink_len);
    assert!(swap >= BLINK_APART && blink < BLINK_APART, "an eye swap's blink {swap} s after its line arrived; a blink lasts {blink} s");
    // a wink of an arriving line begins at its start or later; a blink looks WINK_AHEAD ahead for one, and stands
    // BLINK_APART from other blinks: so a wink changes no blink from before the line arrived
    assert!(margin >= BLINK_APART + WINK_AHEAD && rules.raspberry_times.wink >= 0.0 && rules.wink_shut >= 0.0);
    // what an arriving line puts in place of the eyes (a gesture's parts, an effect's) begins to keep blinks off after
    // the line arrived: no blink that had begun falls under it
    for (name, _) in rules.gesture_hides.iter() {
        let on = rules.gesture_info.get(name).unwrap().face_span.unwrap()[0] / rules.fps as f64;
        assert!(margin - rules.gesture_lead + on - COVER_PAD - COVER_AHEAD > 0.0, "{name}");
    }
    assert!(margin - lead + rules.effect_ease / 2.0 + COVER_ON - COVER_AHEAD > 0.0 && rules.effect_ease > 0.0);
    // the plans: asked again within ASK_WITHIN they are played only where they are final. A plan's end reaches back
    // to its last dart of the eyes (the eyes come to rest from it) and to the last half second of blinks
    let dart = most(&|b| b.dart_every[1]) + 0.03;
    assert!(chat::HORIZON - chat::UNSETTLED >= chat::ASK_WITHIN && chat::UNSETTLED >= dart && chat::UNSETTLED >= 0.5, "the eyes dart every {dart} s at the most");
    // a fold at rest: the body has eased back to rest by the plans' own end and FOLD_IDLE more
    assert!(rules.end_rest + chat::FOLD_IDLE >= ease + MOOD_EASE && chat::FOLD_IDLE > 0.0);
    // a chat is folded before a plan to its horizon would be too long, and a fold comes before the forced one
    assert!(chat::FOLD_AFTER < chat::FOLD_FORCED_AFTER && chat::FOLD_FORCED_AFTER + chat::HORIZON + chat::UNSETTLED < avatar_engine::performance::MAX_DURATION);
    assert!(chat::LINES_MAX <= avatar_engine::performance::MAX_LINES);
    // the app's clock keeps a time far finer than the plans' microsecond
    assert!(chat::CLOCK_MAX * f64::EPSILON < 1e-6);
}

// ---------------------------------------------------------------- a message joined
/// The messages of a chat arriving one by one as in a real chat: some while the line before is still said, some as
/// its face goes back to rest, some long after, some at the very moment of the one before or right behind it (a
/// burst: they wait their turn). -> the next arrival.
fn arrivals(rng: &mut PyRandom, chat: &Chat, last_at: f64) -> f64 {
    let lines = chat.lines();
    let Some(last) = lines.iter().rev().find(|line| !line.chars.is_empty()) else { return last_at + rng.uniform(0.0, 3.0) };
    let at = match rng.below(7) {
        0 => rng.uniform(last.start, last.end),          // while it is said
        1 => last.end + rng.uniform(-0.6, 1.2),          // as its face goes back to rest
        2 => last.end + rng.uniform(1.2, 4.0),           // a little after
        3 | 4 => last.end + rng.uniform(4.0, 9.0),       // long after
        5 => last_at,                                    // with the one before
        _ => last_at + rng.uniform(0.0, 0.4),            // right behind it
    };
    at.max(last_at)
}

/// The feelings' layer of a plan as it was laid: per channel the keys in time order (s on the app's clock, value).
fn face_keys(plan: &Performance) -> BTreeMap<String, Vec<(f64, f64)>> {
    plan.layer("emotion").unwrap().keys().iter().map(|(ch, keys)| {
        let mut keys: Vec<(f64, f64)> = keys.iter().map(|(t, v)| (t + plan.origin(), *v)).collect();
        keys.sort_by(|a, b| a.0.total_cmp(&b.0));
        (ch.clone(), keys)
    }).collect()
}

/// When each blink of a plan begins (the app's clock): a blink is six keys, laid one blink after another.
fn blinks_of(plan: &Performance) -> Vec<f64> {
    plan.layer("blink").and_then(|blinks| blinks.keys().get("blink")).map_or(Vec::new(), |keys| keys.iter().step_by(6).map(|(t, _)| t + plan.origin()).collect())
}

/// A face that a joined message lays comes in over the whole ease-in after anything the plan before had laid (a face,
/// a settling, the rest): never over the few frames left. Within the message its own faces follow each other as in
/// a script (one 0.01 s after the one before it was there). -> the first face that comes in faster, if any.
fn crowded_face(ease_in: f64, was: &BTreeMap<String, Vec<(f64, f64)>>, now: &BTreeMap<String, Vec<(f64, f64)>>, eases: &mut usize) -> Option<String> {
    let same = |a: &(f64, f64), b: &(f64, f64)| (a.0 - b.0).abs() < 1e-6 && (a.1 - b.1).abs() < 1e-9;
    let laid_before = |ch: &str, key: &(f64, f64)| was.get(ch).is_some_and(|keys| keys.iter().any(|k| same(k, key)));
    let new_times: Vec<f64> = now.iter().flat_map(|(ch, keys)| keys.iter().filter(|key| !laid_before(ch, key)).map(|key| key.0).collect::<Vec<_>>()).collect();
    for (ch, keys) in now {
        for pair in keys.windows(2) {
            let (a, b) = (pair[0], pair[1]);
            if (a.1 - b.1).abs() < 1e-9 || (laid_before(ch, &a) && laid_before(ch, &b)) {
                continue;
            }
            *eases += 1;
            let after_its_own = new_times.iter().any(|t| (a.0 - 0.01 - t).abs() < 1e-6);
            if b.0 - a.0 < ease_in - 1e-6 && !after_its_own {
                return Some(format!("{ch} goes from {} to {} over {:.3} s (from {:.3})", a.1, b.1, b.0 - a.0, a.0));
            }
        }
    }
    None
}

/// Two blinks of a plan are BLINK_APART s apart at the least, unless both hide an eye swap (the pupils and an
/// effect that takes their place: each swap needs its blink, in a script too). -> the first pair that is nearer.
fn crowded_blinks(shared: &Shared, plan: &Performance) -> Option<String> {
    let rules = &shared.rules;
    let mut blinks = blinks_of(plan);
    blinks.sort_by(f64::total_cmp);
    let swaps: Vec<f64> = plan.effects().iter().filter(|e| rules.effect_hides.contains(&e.name))
        .flat_map(|e| [e.start + rules.effect_ease / 2.0 - avatar_engine::actor::SWAP_BLINK, e.end - rules.effect_ease / 2.0 - avatar_engine::actor::SWAP_BLINK])
        .map(|at| at + plan.origin()).collect();
    let swap = |at: f64| swaps.iter().any(|s| (s - at).abs() < 1e-6);
    blinks.windows(2).find(|pair| pair[1] - pair[0] < avatar_engine::actor::BLINK_APART - 1e-9 && !(swap(pair[0]) && swap(pair[1])))
        .map(|pair| format!("blinks at {:.3} and {:.3} s", pair[0], pair[1]))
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

/// Which chats are joined message by message and which of their frames are drawn.
#[derive(Clone, Copy, PartialEq)]
enum Joined {
    /// the 16 sample chats: every frame before each arrival, the human type
    Samples,
    /// the other chats: every frame of the last 3 s before each arrival and one in ten of the earlier ones for the
    /// human type, the last 1.5 s for two more types
    Others,
    /// every chat, every frame, three motion types
    Every,
}

/// After every message the plans are made again; each new plan is the plan before it on the frames before the
/// message arrived: every control of both avatars, on every frame, in the 16 sample chats. And what the message lays
/// is laid well: its faces come in whole, no two blinks crowd each other.
#[test]
fn a_message_joined_changes_nothing_before_it() {
    joined(1, Joined::Samples);
}

/// (the same in the chats judged by a model's labels, the rule chats and the chats made for the live rules; of their
/// frames the last seconds before each arrival and one in ten of the earlier ones, for three motion types)
#[test]
fn a_message_joined_changes_nothing_before_it_in_other_chats() {
    joined(1, Joined::Others);
}

/// (every frame of every chat for three motion types, four rounds of arrival times: about four minutes. Run with
/// `cargo test --release -p avatar-engine --test chat -- --ignored`)
#[test]
#[ignore]
fn a_message_joined_changes_no_frame_before_it() {
    joined(4, Joined::Every);
}

fn joined(rounds: u64, which: Joined) {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let chats: Vec<(usize, (String, ChatIn))> = joined_chats().into_iter().enumerate()
        .filter(|(_, (id, _))| which == Joined::Every || id.starts_with("sample-") == (which == Joined::Samples)).collect();
    let (mut joins, mut frames, mut during, mut resting, mut bursts, mut eases) = (0, 0usize, 0, 0, 0, 0usize);
    for (n, (id, given)) in &chats {
        for round in 0..rounds {
            let mut rng = PyRandom::new(2026 + 7 * *n as u64 + round);
            // (a chat's messages are shown whole; the made chats say theirs through)
            let mut chat = Chat::with(&bundle, None, !id.starts_with("made-"), 2026 + round).unwrap();
            let mut at = 0.0;
            let plans = chat.plans(at).unwrap();
            let mut before = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
            let mut faces = [face_keys(&before[0].plan), face_keys(&before[1].plan)];
            for (k, line) in given.lines.iter().enumerate() {
                let last_at = at;
                at = arrivals(&mut rng, &chat, at);
                let ended = chat.lines().iter().rev().find(|line| !line.chars.is_empty()).map_or(0.0, |line| line.end);
                let number = chat.say(who_of(line), &line.text, Some(at), labels_of(line)).unwrap_or_else(|e| panic!("{id} line {k}: {e}"));
                assert_eq!(number, k as u64);
                let plans = chat.plans(at).unwrap_or_else(|e| panic!("{id} line {k}: {e}"));
                let after = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                let told = format!("{id} (round {round}): the plan with line {k} (arrived at {at:.3}, the line before ended at {ended:.3})");
                for (a, (who, (was, now))) in ["me", "other"].iter().zip(before.iter().zip(&after)).enumerate() {
                    let found = match which {
                        Joined::Every => first_difference(shared, was, now, 0.0, at, 1, &["human", "tub", "suit"], &mut frames),
                        Joined::Samples => first_difference(shared, was, now, 0.0, at, 1, &["human"], &mut frames),
                        Joined::Others => first_difference(shared, was, now, at - 3.0, at, 1, &["human"], &mut frames)
                            .or_else(|| first_difference(shared, was, now, 0.0, at - 3.0, 10, &["human"], &mut frames))
                            .or_else(|| first_difference(shared, was, now, at - 1.5, at, 1, &["tub", "suit"], &mut frames)),
                    };
                    if let Some((when, what)) = found {
                        panic!("{told}, {who}, differs at {when:.3} s: {what}");
                    }
                    // what the message lays: its faces come in whole, and no blink crowds another
                    let keys = face_keys(&now.plan);
                    if let Some(what) = crowded_face(shared.rules.ease_in, &faces[a], &keys, &mut eases) {
                        panic!("{told}, {who}: a face comes in too fast: {what}");
                    }
                    faces[a] = keys;
                    if let Some(what) = crowded_blinks(shared, &now.plan) {
                        panic!("{told}, {who}: {what}");
                    }
                }
                joins += 1;
                during += (at < ended) as usize;
                resting += (at > ended + 1.2) as usize;
                bursts += (k > 0 && at - last_at < 0.4) as usize;
                before = after;
            }
        }
    }
    let most = if which == Joined::Every { 2 * rounds } else { 1 };
    assert!(joins as u64 > 80 * most && during as u64 > 25 * most && resting as u64 > 30 * most && bursts as u64 > 15 * most && frames as u64 > 40_000 * most,
            "{joins} joins, {during} while a line is said, {resting} at rest, {bursts} in a burst, {frames} frames");
    assert!(which != Joined::Samples || chats.len() == 16);
    println!("{joins} messages joined in {} chats ({during} while the line before was said, {resting} after it had come to rest, {bursts} within 0.4 s of the one before): \
              {frames} frames of both avatars the same before each; {eases} eases of the faces they laid, none crowded",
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
    let (mut joins, mut frames, mut settled, mut eases, mut late) = (0, 0usize, 0, 0usize, 0.0f64);
    for n in 28..=36 {
        let long = format!("{}.", "나".repeat(n));
        for next in [Who::Me, Who::Other] {
            for step in 0..7 {
                let mut chat = Chat::with(&bundle, None, false, 0).unwrap();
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
                    // ...and the new face takes its whole ease-in after the settling, there a little late if it must
                    // be (not squeezed into the frames that are left)
                    if let Some(what) = crowded_face(shared.rules.ease_in, &face_keys(&was.plan), &face_keys(&now.plan), &mut eases) {
                        panic!("a line of {n} syllables, the next by {next:?} arriving at {at:.2} ({who}): {what}");
                    }
                    // (the one who says it: its face is due LEAD before its first word)
                    if (*who == "me") == (next == Who::Me) {
                        let surprised = face_keys(&now.plan)["expr:surprise"].clone();
                        let came = surprised.windows(2).find(|pair| pair[0].1 == 0.0 && pair[1].1 > 0.0).expect("the new face comes in");
                        assert!((came[1].0 - came[0].0 - shared.rules.ease_in).abs() < 1e-6, "the new face comes in over {} s", came[1].0 - came[0].0);
                        late = late.max(came[1].0 - (chat.lines()[1].chars[0].1 - shared.rules.lead));
                    }
                }
                joins += 1;
            }
        }
    }
    assert!(joins > 80 && settled > 20 && settled < joins, "{joins} joins, {settled} after a face that settles");
    assert!(late > 0.05 && late < shared.rules.ease_in + 0.02, "the latest face: {late} s");
    println!("{joins} lines joined after a line of about 5 s ({settled} of them after a face that had settled): {frames} frames the same before each; {eases} eases, each whole, the latest face {late:.3} s after its time");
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
    let (mut joins, mut frames, mut eases) = (0, 0usize, 0usize);
    for (text, labels) in &firsts {
        for next in [Who::Me, Who::Other] {
            let mut first = Chat::with(&bundle, None, false, 0).unwrap();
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
                    let told = format!("{text:?} said again by {next:?}, arriving at {at:.3} (the first is said {:.3} to {:.3}), {who}", line.start, line.end);
                    if let Some((when, what)) = first_difference(shared, was, now, 0.0, at, every, &["human"], &mut frames) {
                        panic!("{told}: differs at {when:.3} s: {what}");
                    }
                    if let Some(what) = crowded_face(shared.rules.ease_in, &face_keys(&was.plan), &face_keys(&now.plan), &mut eases).or_else(|| crowded_blinks(shared, &now.plan)) {
                        panic!("{told}: {what}");
                    }
                }
                joins += 1;
                at += step;
            }
        }
    }
    println!("{joins} second messages joined at moments {step} s apart around {} first ones: {frames} frames the same before each; {eases} eases of the faces they laid whole, no blinks crowded", firsts.len());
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
        assert!(matches!(error, EngineError::Input(_)), "{what}: {error}");
        // (an error says what is wrong, never what was written: not the text, not a name a model gave)
        let told = error.to_string();
        assert!(!told.contains("1234") && !told.contains("비밀") && !told.contains("가가") && !told.contains("nothing"), "{what}: {error}");
        assert_eq!(chat.lines(), lines, "{what}: the lines");
        assert_eq!(plans_json(&mut chat, now), plans, "{what}: the plans");
    }
    // a message without labels, a sentence without a judgement (None, not an empty one), the longest message: taken
    assert_eq!(chat.say(Who::Other, &"가".repeat(chat::TEXT_MAX), Some(7.0), None).unwrap(), 2, "a refused message takes no number");
    chat.say(Who::Me, "응. 그랬구나.", Some(8.0), Some(Labels { beats: Some(vec![None, Some(BeatIn { emotion: named("calm"), ..Default::default() })]), ..Default::default() })).unwrap();
    assert_eq!(chat.lines().iter().map(|line| line.number).collect::<Vec<_>>(), [0, 1, 2, 3]);

    // messages faster than they are acted: one that would wait longer than BACKLOG is refused, and the chat goes on
    // once the clock has caught up
    let mut chat = Chat::with(&bundle, None, false, 0).unwrap();
    let story = "그래서 말이야 어제는 정말 긴 하루였어 ".repeat(12);
    let mut taken = 0;
    let waiting = loop {
        match chat.say(Who::Other, &story, Some(1.0), None) {
            Ok(_) => taken += 1,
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
    assert!(Chat::with(&bundle, Some(0.5), true, 0).is_err() && Chat::with(&bundle, Some(f64::NAN), true, 0).is_err());
    assert!(Chat::with(&bundle, Some(7.0), false, 0).is_ok() && Chat::with(&bundle, None, true, u64::MAX).is_ok());
}

/// A message shown all at once is acted in short: a sentence of it gets its share of the time. One with nothing to
/// say in it (a row of ㅠ, an account number, a language the mouth rules have no syllables for) takes that share
/// in silence, and the message is taken. (Python raises on these texts: acting.py 1862, `s.stop = sylls[-1][1]`,
/// IndexError; so there is no reference plan, and the engine goes its own way here.)
#[test]
fn a_sentence_acted_in_short_with_nothing_to_say_is_taken() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let texts = [
        format!("오늘 진짜 너무 힘들었어 하루 종일 일만 하고 밥도 못 먹었어 정말이야. {}", "ㅠ".repeat(30)),
        "오늘은 내가 너무 늦게 보내서 정말 미안해. 110-123-456789 01234567890123456789 0123456789".to_string(),
        "今日は朝から晩までずっと仕事ばかりしていて、ご飯も食べられなかったし、本当に疲れてしまったので、もう早く家に帰ってゆっくり休みたいと思っているところです".to_string(),
    ];
    for text in &texts {
        assert!(text.chars().count() >= 60);
        let mut chat = Chat::new(&bundle); // (messages shown all at once)
        chat.say(Who::Other, "오늘 어땠어?", Some(1.0), None).unwrap();
        let number = chat.say(Who::Me, text, Some(2.0), None).unwrap_or_else(|e| panic!("{text}: {e}"));
        chat.say(Who::Other, "그랬구나.", Some(3.0), None).unwrap();
        let lines = chat.lines();
        let line = &lines[number as usize];
        // (said in short: far less than a syllable's time for each character)
        assert!(line.end > line.start + 0.5 && line.end - line.start < 12.0 && lines[2].start >= line.end - 1e-9, "{text}: said {:.2} to {:.2}", line.start, line.end);
        assert!(!line.chars.is_empty() && line.chars.last().unwrap().0 as usize == text.chars().count(), "{text}: {:?}", line.chars);
        assert_eq!(chat.said(line.end - 0.01).map(|(number, _)| number), Some(1));
        // the plans are made and play through the line: every frame has its controls, in both avatars
        let (me, other) = chat.plans(3.0).unwrap();
        for plan in [me, other] {
            assert!(plan.lines().iter().any(|said| said.line == 1 && said.t1 > said.t0));
            let playing = Playing::new(shared, plan);
            let mut f = (line.start * FPS) as usize;
            while (f as f64) / FPS < line.end + 1.0 {
                let c = playing.at(shared, f as f64 / FPS, "human");
                assert!(c.bones.values().all(|b| b.iter().all(|v| v.is_finite())) && c.opacity.values().all(|v| v.is_finite()));
                f += 1;
            }
        }
    }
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
    assert_eq!(lines.iter().map(|line| line.number).collect::<Vec<_>>(), [0, 1, 2]);
    assert_eq!(chat.said(lines[0].start - 0.01), None);
    assert_eq!(chat.said(lines[0].start + 0.01), Some((0, 1)));
    assert_eq!(chat.said(lines[2].end - 0.01).map(|(number, _)| number), Some(2));
    assert_eq!(chat.said(lines[2].end + 5.0), None);
    // a time of arrival may be left out after ones given: the message follows the one before
    assert_eq!(chat.say(Who::Me, "그래.", None, None).unwrap(), 3);
    assert!((chat.lines()[3].start - chat.lines()[2].end).abs() < 1e-9);
    // a clock far along (a chat opened long after the app's clock began)
    let mut late = Chat::new(&bundle);
    late.say(Who::Me, "안녕!", Some(5e8), None).unwrap();
    let (me, _) = late.plans(5e8).unwrap();
    assert!(me.origin() > 4.9e8 && (late.lines()[0].start - (5e8 + margin)).abs() < 1e-6 && me.duration() < 200.0);
    // a moment before the origin (a clock that lags behind a message's time): the plans as at the origin
    let (lagging, _) = late.plans(100.0).unwrap();
    assert_eq!(lagging.to_json(), late.plans(me.origin()).unwrap().0.to_json());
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
            // (the lines before the fold are put away: the chat holds its window)
            assert_eq!(chat.lines().len(), 1);
        }
        // the app's clock goes on: the messages of the window are told with their times, the newest a margin after
        // it arrived, under the number it has in the whole chat
        let lines = chat.lines();
        let newest = lines.last().unwrap();
        assert!(newest.number == k as u64 && lines.len() <= 20 && lines.iter().zip(&lines[1..]).all(|(a, b)| a.number + 1 == b.number && a.end <= b.start + 1e-9));
        assert!((newest.start - (at + chat::start_margin(&shared.rules))).abs() < 1e-9);
        assert_eq!(chat.said(newest.start + 0.05).map(|(number, _)| number), Some(k as u64));
        before = after;
    }
    assert!(folds.len() == 1 && folds[0].2 > chat::FOLD_AFTER && chat.origin() == folds[0].2, "folded at {folds:?}");
    assert!(longest < chat::FOLD_AFTER + 30.0 + chat::HORIZON + 30.0, "the longest plan: {longest} s");
    println!("a chat of 15 minutes: folded at {:?} (message, its arrival, the new origin); the longest plan {longest:.0} s; at the fold the avatars are apart by {:.3} px, {:.3} degrees, {:.4} of a size, {:.4} of a shape",
             folds, worst.0, worst.1, worst.2, worst.3);

    // a chat left alone, asked again every 30 s for two hours: it is folded as it waits (by `plans`, no message
    // there), its plans stay short, and at each fold the avatars of the plan before and of the plan after are as near
    let mut chat = Chat::new(&bundle);
    chat.say(Who::Me, "안녕!", Some(2.0), None).unwrap();
    let (mut origins, mut longest, mut worst) = (std::collections::BTreeSet::new(), 0.0f64, (0.0f32, 0.0f32, 0.0f32, 0.0f32));
    let mut before = chat.plans(3.0).unwrap();
    // (a fold waits for the eyes open: asked while one is shut, it is asked again 30 s later. How many times in a row
    // it waited so tells how much longer than its due a plan may grow; where the avatars blink hangs on what they do)
    let (mut waited, mut most_waited) = (0, 0);
    for k in 0..240 {
        let now = 30.0 * k as f64 + 3.0;
        let due = now - chat.origin() > chat::FOLD_AFTER;
        let probe = chat.plans_to(Some(now + chat::UNSETTLED)).unwrap();
        let shut = [&probe.0, &probe.1].iter().any(|p| (0..=4).any(|k| p.value("blink", "blink", now - chat.origin() + chat::FOLD_CLEAR * f64::from(k) / 4.0) >= chat::FOLD_EYES));
        let after = chat.plans(now).unwrap();
        let (me, other) = (&after.0, &after.1);
        if due && !shut {
            assert_eq!(me.origin(), now, "due and the eyes open: folded at {now} s");
        }
        waited = if due && shut { waited + 1 } else { 0 };
        most_waited = most_waited.max(waited);
        origins.insert(me.origin().to_bits());
        longest = longest.max(me.duration());
        assert!(me.origin() <= now && me.duration() == other.duration() && me.duration() + me.origin() >= now + chat::HORIZON);
        if me.origin() != before.0.origin() {
            assert_eq!(me.origin(), now, "folded where it was asked");
            for (was, new) in [(&before.0, &after.0), (&before.1, &after.1)] {
                let (was, new) = (Playing::new(shared, Arc::clone(was)), Playing::new(shared, Arc::clone(new)));
                for f in 0..3 {
                    let moment = now + f as f64 / FPS;
                    let d = apart(&was.at(shared, moment, "human"), &new.at(shared, moment, "human"));
                    worst = (worst.0.max(d.0), worst.1.max(d.1), worst.2.max(d.2), worst.3.max(d.3));
                    assert!(d.0 <= 3.0 && d.1 <= 1.0 && d.2 <= 0.02 && d.3 <= 0.15, "the fold at {now} s (frame {f}): moved {} px, turned {}, sized {}, shaped {}", d.0, d.1, d.2, d.3);
                }
            }
        }
        before = after;
    }
    assert!(origins.len() >= 10 && longest < chat::FOLD_AFTER + 2.0 * chat::HORIZON + 30.0 + 30.0 * f64::from(most_waited),
            "{} origins, the longest plan {longest} s (a fold waited for the eyes open {most_waited} times in a row)", origins.len());
    println!("a chat left alone for two hours: folded {} times as it was asked for its plans; at those folds the avatars are apart by {:.3} px, {:.3} degrees, {:.4} of a size, {:.4} of a shape",
             origins.len() - 1, worst.0, worst.1, worst.2, worst.3);
    assert!(chat.lines().is_empty(), "its one message is put away");
    // ...and a message long after is taken, under the next number, and said its margin after it arrived
    assert_eq!(chat.say(Who::Other, "오랜만이야!", Some(9_000.0), None).unwrap(), 1);
    assert!((chat.lines()[0].start - (9_000.0 + chat::start_margin(&shared.rules))).abs() < 1e-9 && chat.lines()[0].number == 1);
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
        // (the message is told the same by both: its number in the whole chat, its times; the folded chat holds it alone)
        let (a, b) = (folded.lines(), whole.lines());
        assert!(a.len() == 1 && b.len() == 3 && a[0].number == 2 && b[2].number == 2 && a[0].text == b[2].text);
        assert!((a[0].start - b[2].start - 300.0).abs() < 1e-6 && (a[0].end - b[2].end - 300.0).abs() < 1e-6);
    }
    println!("a message after a fold is acted as without the fold: {compared} keys and clips of both avatars the same");
}

/// A chat that never rests is folded all the same once it has gone on FOLD_FORCED_AFTER s (a plan cannot go on for
/// ever). Only the line being said is cut off: the messages that were waiting their turn are said in the new window,
/// in their order, under their numbers, and `lines()` and `said()` tell them as they are now planned. The avatars
/// jump at such a fold (a line stops in the middle): how far is printed (the engine's blend takes it up).
#[test]
fn a_chat_that_never_rests_is_folded_with_what_waits() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let margin = chat::start_margin(&shared.rules);
    // messages of about a minute each (a syllable a second), each coming while those before it wait their turn (never
    // more than BACKLOG s of them)
    let story = "가나다라마바사 ".repeat(8);
    let mut chat = Chat::with(&bundle, Some(1.0), false, 0).unwrap();
    let (mut at, mut k) = (1.0, 0usize);
    while chat.lines().last().is_none_or(|last| last.end < chat::FOLD_FORCED_AFTER + 200.0) {
        chat.say(if k % 3 == 0 { Who::Other } else { Who::Me }, &story, Some(at), None).unwrap();
        at = (at + 5.0).max(chat.lines().last().unwrap().end - 280.0);
        k += 1;
        assert!(k < 60);
    }
    let before = chat.lines();
    let now = chat::FOLD_FORCED_AFTER + 10.0;
    let cut = before.iter().rposition(|line| line.start <= now).unwrap();
    let waiting = &before[cut + 1..];
    assert!(before[cut].end > now + 1.0 && waiting.len() >= 2 && before.last().unwrap().end - now < chat::BACKLOG, "{} lines, {} waiting at {now}", before.len(), waiting.len());
    assert_eq!(chat.plans(chat::FOLD_FORCED_AFTER - 10.0).unwrap().0.origin(), 0.0);

    // folded as its plans are asked for
    let mut asked = chat.clone();
    let old = asked.plans(chat::FOLD_FORCED_AFTER - 10.0).unwrap();
    let new = asked.plans(now).unwrap();
    assert!(new.0.origin() == now && new.1.origin() == now && asked.origin() == now);
    let told = asked.lines();
    assert_eq!(told.iter().map(|line| (line.number, line.who, line.text.as_str())).collect::<Vec<_>>(),
               waiting.iter().map(|line| (line.number, line.who, line.text.as_str())).collect::<Vec<_>>(), "the messages that waited, in their order");
    assert!((told[0].start - (now + margin)).abs() < 1e-9 && told.iter().zip(&told[1..]).all(|(a, b)| a.end <= b.start + 1e-9), "said from the fold on, one after another");
    assert!(told[0].start < waiting[0].start, "sooner than they would have been (the line before them was cut off)");
    // ...and the plans act them: each said by its avatar's plan at the times told
    for line in &told {
        let plan = if line.who == Who::Me { &new.0 } else { &new.1 };
        let said = plan.lines().iter().find(|said| u64::from(said.line) == line.number).expect("the plan says the line");
        assert!(said.speaker == "bot" && (said.t0 + now - line.start).abs() < 1e-9 && (said.t1 + now - line.end).abs() < 1e-9);
    }
    assert_eq!(asked.said(now + 0.5), None, "the line cut off is over");
    assert_eq!(asked.said(told[0].start + 3.0).map(|(number, _)| number), Some(told[0].number));
    assert_eq!(asked.said(told[1].start + 3.0).map(|(number, _)| number), Some(told[1].number));
    // the jump at the fold
    let mut worst = (0.0f32, 0.0f32, 0.0f32, 0.0f32);
    for (was, new) in [(&old.0, &new.0), (&old.1, &new.1)] {
        let (was, new) = (Playing::new(shared, Arc::clone(was)), Playing::new(shared, Arc::clone(new)));
        let d = apart(&was.at(shared, now, "human"), &new.at(shared, now, "human"));
        worst = (worst.0.max(d.0), worst.1.max(d.1), worst.2.max(d.2), worst.3.max(d.3));
    }
    assert!(worst.0.is_finite() && worst.1.is_finite() && worst.2.is_finite() && worst.3.is_finite());
    println!("a chat of {} lines folded at {now} s while one was said and {} waited: the avatars jump by {:.3} px, {:.3} degrees, {:.4} of a size, {:.4} of a shape",
             before.len(), waiting.len(), worst.0, worst.1, worst.2, worst.3);

    // folded as a message comes: the same, and the message is said after those that waited
    let mut joined = chat.clone();
    let number = joined.say(Who::Other, "응.", Some(now), None).unwrap();
    let told = joined.lines();
    assert!(joined.origin() == now && number == before.last().unwrap().number + 1 && told.len() == waiting.len() + 1 && told.last().unwrap().number == number);
    assert!(told[0].number == waiting[0].number && (told[0].start - (now + margin)).abs() < 1e-9 && told.last().unwrap().start >= told[told.len() - 2].end - 1e-9);
    // (and a message without a time of its own follows them)
    assert_eq!(joined.say(Who::Me, "그래.", None, None).unwrap(), number + 1);
}

/// A chat that never rests, said a syllable a second by `Me`, gladly, up to `until` s of the app's clock: lines of
/// about a minute, then short ones, each coming while those before it wait their turn. -> the chat.
fn never_resting(bundle: &Bundle, until: f64) -> Chat {
    let glad = || Some(Labels { emotion: Some(avatar_engine::feeling::EmotionIn::Name("joy".into())), intensity: Some(0.9), ..Default::default() });
    let mut chat = Chat::with(bundle, Some(1.0), false, 0).unwrap();
    let (mut at, mut end) = (1.0, 0.0);
    while end < until {
        let text = if end < until - 70.0 { "가나다라마바사 ".repeat(8) } else { "가나다라마 바사".to_string() };
        chat.say(Who::Me, &text, Some(at), glad()).unwrap();
        end = chat.lines().last().unwrap().end;
        at = (at + 1.0).max(end - 280.0);
    }
    assert_eq!(chat.origin(), 0.0);
    chat
}

/// A message that comes as a chat is folded while it acts is measured against what is left after the fold: the line
/// being said is cut off there, so the messages that wait are fewer seconds than before, and the message is taken
/// where the unfolded chat's backlog would have refused it.
#[test]
fn a_message_at_a_forced_fold_waits_for_what_the_fold_leaves() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut chat = never_resting(&bundle, chat::FOLD_FORCED_AFTER - 4.0);
    let starts = chat.lines().last().unwrap().end;
    assert!(starts < chat::FOLD_FORCED_AFTER + 10.0);
    // a line of four minutes and one of a minute behind it, both come before the fold's time
    chat.say(Who::Me, &"가나다라마바사 ".repeat(34), Some(starts - 200.0), None).unwrap();
    let long = chat.lines().last().unwrap().clone();
    let behind = chat.say(Who::Other, &"가나다라마바사 ".repeat(8), Some(long.end - 295.0), None).unwrap();
    let ends = chat.lines().last().unwrap().end;
    let at = (starts + 5.0).max(chat::FOLD_FORCED_AFTER + 1.0);
    assert!((long.start - starts).abs() < 1e-9 && long.end > at + 200.0 && long.end - 295.0 <= chat::FOLD_FORCED_AFTER && chat.origin() == 0.0);
    assert!(ends - at > chat::BACKLOG, "before the fold {} s of lines wait: more than a message may", ends - at);
    // the message that comes then: the long line is cut off, what waits is the one line behind it
    let number = chat.say(Who::Me, "그래서 말이야.", Some(at), None).unwrap();
    assert_eq!((chat.origin(), number), (at, behind + 1));
    let lines = chat.lines();
    assert_eq!(lines.iter().map(|line| line.number).collect::<Vec<_>>(), [behind, number]);
    assert!(lines[0].start < at + 2.0 && lines[1].start >= lines[0].end - 1e-9 && lines[1].start - at < chat::BACKLOG);
    // ...and one that would still wait too long after the fold is refused as before, the chat left as it was
    // (a short line is being said at the fold; behind it wait one of four minutes and one of a minute and a half)
    let mut chat = never_resting(&bundle, chat::FOLD_FORCED_AFTER + 6.0);
    chat.say(Who::Me, &"가나다라마바사 ".repeat(34), Some(chat::FOLD_FORCED_AFTER - 50.0), None).unwrap();
    chat.say(Who::Other, &"가나다라마바사 ".repeat(13), Some(chat::FOLD_FORCED_AFTER - 1.0), None).unwrap();
    let (lines, at) = (chat.lines(), chat::FOLD_FORCED_AFTER + 1.0);
    assert!(lines.iter().any(|line| line.start <= at && at < line.end && line.end - at < 20.0), "a short line is being said at the fold");
    let waiting: f64 = lines.iter().filter(|line| line.start > at).map(|line| line.end - line.start).sum();
    assert!(waiting > chat::BACKLOG + 5.0, "{waiting} s of lines have not begun at the fold");
    let error = chat.say(Who::Me, "그래서 말이야.", Some(at), None).unwrap_err();
    assert!(matches!(&error, EngineError::Input(m) if m.contains("still being acted")), "{error}");
    assert!(chat.origin() == 0.0 && chat.lines() == lines);
}

/// A fold opens the new window on the rest face, whether the chat was at rest or cut off in the middle of a line:
/// the next face enters from rest. A line of the feeling that was worn when the chat was folded comes on anew, with
/// its nod (and its blink), where a line joined to an unfolded chat would only go on.
#[test]
fn after_a_forced_fold_a_feeling_comes_on_anew() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let glad = || Some(Labels { emotion: Some(avatar_engine::feeling::EmotionIn::Name("joy".into())), intensity: Some(0.9), ..Default::default() });
    let mut chat = never_resting(&bundle, chat::FOLD_FORCED_AFTER + 20.0);
    let at = chat::FOLD_FORCED_AFTER + 5.0;
    let said = chat.lines().iter().find(|line| line.start <= at && at < line.end).expect("a line is being said").number;
    // (without a fold the line goes on in the same feeling: no nod of a feeling coming on after the first)
    let (unfolded, _) = chat.plans_to(None).unwrap();
    assert!(onset_nods(&unfolded, &bundle).iter().all(|nod| *nod < 60.0), "{:?}", onset_nods(&unfolded, &bundle));
    let number = chat.say(Who::Me, "정말 기뻐.", Some(at), glad()).unwrap();
    assert!(chat.origin() == at && number > said);
    let (me, _) = chat.plans(at).unwrap();
    let first = chat.lines().first().unwrap().clone();
    let nods = onset_nods(&me, &bundle);
    assert!(nods.first().is_some_and(|nod| *nod > at && *nod < first.start), "the first line after the fold ({:.2}) comes on with a nod: {nods:?}", first.start);
}

// ---------------------------------------------------------------- what a joined line keeps and what it brings
/// A listener takes a line as it ends (a reaction): its body begins to ease into that mood at the last word. After a
/// line that ends on a comma, said fast, the plan's rest comes before that ease is done, and the rest's first key
/// shaped it. A message that arrives in that moment and is joined keeps the shape (the avatar's breath does not jump
/// back): every frame before each arrival, at arrivals a hundredth of a second apart around the line's end.
#[test]
fn a_body_easing_into_a_reaction_keeps_its_way_when_a_line_is_joined() {
    use avatar_engine::feeling::{EmotionIn, ReactionIn};
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let named = |emotion: &str| Some(EmotionIn::Name(emotion.into()));
    let (mut joins, mut frames, mut soon) = (0, 0usize, 0);
    for (text, emotion) in [("정말 화가 나~", "angry"), ("화나~", "angry"), ("그래서 화가 났어. 정말이야~", "angry"), ("화나,", "angry"), ("화나;", "angry")] {
        let heard = Labels { emotion: named(emotion), intensity: Some(1.0), reaction: Some(ReactionIn { emotion: EmotionIn::Name("sad".into()), intensity: Some(0.9) }), ..Default::default() };
        for next in [Who::Me, Who::Other] {
            let mut first = Chat::with(&bundle, None, false, 0).unwrap();
            first.say(Who::Other, text, Some(1.0), Some(heard.clone())).unwrap();
            let line = first.lines()[0].clone();
            let last_word = line.chars.last().unwrap().1;
            // (the rest comes sooner after the reaction than the body eases into a mood: what this is about)
            soon += (line.end + avatar_engine::actor::REST_AFTER - last_word < shared.rules.ease_in + avatar_engine::actor::MOOD_EASE - 0.002) as usize;
            for step in 0..40 {
                let at = last_word - 0.15 + 0.01 * step as f64;
                let plans = first.plans(at).unwrap();
                let before = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                let mut chat = first.clone();
                chat.say(next, "응 그래.", Some(at), None).unwrap();
                let plans = chat.plans(at).unwrap();
                let after = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                for (who, (was, now)) in ["me", "other"].iter().zip(before.iter().zip(&after)) {
                    if let Some((when, what)) = first_difference(shared, was, now, 0.0, at, 1, &["human"], &mut frames) {
                        panic!("{text:?} heard, the next by {next:?} arriving at {at:.3} ({:.3} s after its last word), {who}: differs at {when:.3} s: {what}", at - last_word);
                    }
                }
                joins += 1;
            }
        }
    }
    assert!(soon >= 6, "{soon} lines whose rest comes before the body has eased");
    println!("{joins} lines joined around the end of a line taken with a reaction: {frames} frames the same before each");
}

/// A line whose feeling puts hearts in place of the pupils swaps them under a blink of its own. Where the plan
/// before had a blink laid for later within reach of it (the look back to the speaker as a line heard ends), the
/// swap's blink takes its place: no two blinks crowd each other, and nothing before the line arrived is changed.
#[test]
fn an_eye_swap_takes_the_place_of_a_blink_laid_for_later() {
    use avatar_engine::actor::{BLINK_APART, SWAP_BLINK};
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let shared = &bundle.shared;
    let rules = &shared.rules;
    // (strong enough for the hearts, not so strong that it is said after a pause: the swap comes as the line begins)
    let loving = || Some(Labels { emotion: Some(avatar_engine::feeling::EmotionIn::Name("love".into())), intensity: Some(0.9), ..Default::default() });
    let (mut joins, mut took, mut frames) = (0, 0, 0usize);
    for heard in ["오늘은 뭐 하고 지냈어.", "나 오늘 시험 봤는데 잘 본 것 같아. 정말이야."] {
        for first in [Who::Other, Who::Me] {
            let mut said = Chat::with(&bundle, None, false, 3).unwrap();
            said.say(first, heard, Some(1.0), None).unwrap();
            let line = said.lines()[0].clone();
            for step in 0..60 {
                let at = line.start - 0.5 + 0.05 * step as f64;
                let plans = said.plans(at).unwrap();
                let before = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                let mut chat = said.clone();
                chat.say(Who::Me, "사랑해.", Some(at), loving()).unwrap();
                let plans = chat.plans(at).unwrap();
                let after = [Playing::new(shared, plans.0), Playing::new(shared, plans.1)];
                let told = format!("{heard:?} said by {first:?}, the next arriving at {at:.2}");
                for (who, (was, now)) in ["me", "other"].iter().zip(before.iter().zip(&after)) {
                    if let Some((when, what)) = first_difference(shared, was, now, 0.0, at, 1, &["human"], &mut frames) {
                        panic!("{told}, {who}: differs at {when:.3} s: {what}");
                    }
                    if let Some(what) = crowded_blinks(shared, &now.plan) {
                        panic!("{told}, {who}: {what}");
                    }
                }
                // the one who says it: hearts for eyes, each swap under its blink; and a blink the plan before had
                // within reach of one is gone
                let me = &after[0].plan;
                let swaps: Vec<f64> = me.effects().iter().filter(|e| rules.effect_hides.contains(&e.name))
                    .flat_map(|e| [e.start + rules.effect_ease / 2.0 - SWAP_BLINK, e.end - rules.effect_ease / 2.0 - SWAP_BLINK]).collect();
                let blinks = blinks_of(me);
                assert!(swaps.len() == 2 && swaps.iter().all(|swap| blinks.iter().any(|blink| (blink - swap).abs() < 1e-6)), "{told}: the swaps at {swaps:?}, the blinks at {blinks:?}");
                // (a blink of the line before, not one of the idle eyes: those are laid arrival by arrival anyway)
                took += blinks_of(&before[0].plan).iter().any(|was| *was > at && *was < line.end && swaps.iter().any(|swap| (was - swap).abs() < BLINK_APART)) as usize;
                joins += 1;
            }
        }
    }
    assert!(took >= 10, "{took} of {joins} joins had a blink laid within reach of the swap");
    println!("{joins} lines with hearts for eyes joined: in {took} the swap's blink took the place of one laid for later; {frames} frames the same before each");
}

/// The nods a plan's faces come on with (the small nod of a feeling's onset: 0.12 at its peak, × NOD_GAIN on
/// head_pitch, grown as the actor's own small moves are: HEAD_GAIN, HEAD_MAX at most), by when they begin.
fn onset_nods(plan: &Performance, bundle: &Bundle) -> Vec<f64> {
    let json = plan.to_json();
    let rules = &bundle.shared.rules;
    let base = 0.12 * rules.nod_gain;
    let peak = base * rules.head_gain.min(rules.head_max / base);
    let Some(nods) = json["layers"]["head"]["pulses"]["head_pitch"].as_array() else { return Vec::new() };
    nods.iter().filter(|nod| nod.as_array().is_some_and(|keys| keys.len() == 3 && keys[1][1].as_f64().is_some_and(|v| (v - peak).abs() < 1e-12)))
        .map(|nod| nod[0][0].as_f64().unwrap() + plan.origin()).collect()
}

/// Once the face has come to rest between two lines, the next one's face enters from rest: the same feeling as
/// before the rest comes on anew, with its nod and its blink. Joined without a rest it only goes on.
#[test]
fn after_a_rest_a_feeling_comes_on_anew() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let glad = || Some(Labels { emotion: Some(avatar_engine::feeling::EmotionIn::Name("joy".into())), intensity: Some(0.9), ..Default::default() });
    let said = |after: f64| {
        let mut chat = Chat::with(&bundle, None, false, 0).unwrap();
        chat.say(Who::Me, "정말 기뻐.", Some(1.0), glad()).unwrap();
        let end = chat.lines()[0].end;
        chat.say(Who::Me, "정말 기뻐.", Some(end + after), glad()).unwrap();
        let second = chat.lines()[1].start;
        let (me, _) = chat.plans(end + after).unwrap();
        (onset_nods(&me, &bundle), end, second)
    };
    // (it arrived while the first was said: joined)
    let (nods, end, second) = said(-1.5);
    assert!((second - end).abs() < 1e-9 && nods.len() == 1 && nods[0] < end, "joined: {nods:?}");
    // (it arrived 3 s after the first: the face had come to rest)
    let (nods, end, second) = said(3.0);
    assert!(second > end + 3.0 && nods.len() == 2 && nods[1] > end + 3.0 && nods[1] < second, "after a rest: {nods:?} (the second line starts at {second})");
}

/// The rest face has nothing to settle: a line joined some five seconds after the face came to rest (an emoji was
/// heard in between, which the listener wears no face for) has its face there on time, LEAD before its first word.
#[test]
fn a_face_joined_long_after_the_rest_is_on_time() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let rules = &bundle.shared.rules;
    let mut tried = 0;
    for step in 0..24 {
        let mut chat = Chat::with(&bundle, None, false, 0).unwrap();
        chat.say(Who::Me, "안녕.", Some(1.0), None).unwrap();
        let end = chat.lines()[0].end;
        // (an emoji heard from about 3 s after the rest; then, while it is shown, the answer: joined as it ends)
        chat.say(Who::Other, "😭😭😭", Some(end + 1.6 + 0.05 * step as f64), None).unwrap();
        let emoji = chat.lines()[1].clone();
        assert!(emoji.end > emoji.start + 2.0, "the emoji is shown: {emoji:?}");
        let at = emoji.start + 0.5;
        let before = face_keys(&chat.plans(at).unwrap().0);
        chat.say(Who::Me, "응 그래.", Some(at), None).unwrap();
        let line = chat.lines()[2].clone();
        assert!((line.start - emoji.end).abs() < 1e-9, "joined as the emoji ends");
        let due = line.chars[0].1 - rules.lead;
        let keys = face_keys(&chat.plans(at).unwrap().0);
        let mut eases = 0;
        assert_eq!(crowded_face(rules.ease_in, &before, &keys, &mut eases), None);
        // (its face: the first that changes after the emoji)
        let came = keys.values().flat_map(|keys| keys.windows(2)).filter(|pair| pair[1].1 != pair[0].1 && pair[1].0 > emoji.end - 1.0).map(|pair| (pair[0].0, pair[1].0))
            .min_by(|a, b| a.1.total_cmp(&b.1)).expect("the answer has a face");
        assert!((came.1 - due).abs() < 2e-3 && (came.1 - came.0 - rules.ease_in).abs() < 1e-6, "step {step}: the face is there at {:.3}, due at {due:.3} (it comes in over {:.3} s)", came.1, came.1 - came.0);
        tried += 1;
    }
    assert_eq!(tried, 24);
}

// ---------------------------------------------------------------- the eyes' rhythm
fn eyes(plan: &Performance) -> (Value, Value, Value) {
    let json = plan.to_json();
    (json["layers"]["blink"].clone(), json["layers"]["saccade"].clone(), json["alive"].clone())
}

/// A live chat's eyes (when its avatars blink and look about while they wait) are drawn from the chat's seed: the
/// same seed gives the same plans, another seed other eyes; each avatar has its own; and after a fold the next
/// window's eyes are not the last one's again. A chat that begins as a script does keeps Python's seed (its first
/// text's, for both avatars).
#[test]
fn the_eyes_rhythm_is_the_chats_own() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let waiting = |seed: u64| {
        let mut chat = Chat::with(&bundle, None, true, seed).unwrap();
        chat.say(Who::Me, "안녕!", Some(1.0), None).unwrap();
        chat
    };
    let (a, b, c) = (waiting(7).plans(5.0).unwrap(), waiting(7).plans(5.0).unwrap(), waiting(8).plans(5.0).unwrap());
    assert_eq!((a.0.to_json(), a.1.to_json()), (b.0.to_json(), b.1.to_json()), "the same seed, the same plans");
    for (one, other, what) in [(&a.0, &c.0, "another seed (me)"), (&a.1, &c.1, "another seed (other)"), (&a.0, &a.1, "the two avatars")] {
        let (x, y) = (eyes(one), eyes(other));
        assert!(x.0 != y.0 && x.1 != y.1 && x.2 != y.2, "{what}: the blinks, the darts and the drifts differ");
    }
    // (any number is a seed: the three streams' seeds wrap around)
    waiting(u64::MAX).plans(5.0).unwrap();
    // after a fold: the window's eyes, from its origin on, are not the first window's
    let mut chat = waiting(7);
    let first = chat.plans(0.0).unwrap();
    let folded = (0..40).map(|k| chat.plans(700.0 + 0.5 * k as f64).unwrap()).find(|plans| plans.0.origin() > 0.0).expect("the chat is folded while it waits");
    for (was, now) in [(&first.0, &folded.0), (&first.1, &folded.1)] {
        let (x, y) = (eyes(was), eyes(now));
        assert!(x.2 != y.2 && x.1.to_string()[..200] != y.1.to_string()[..200], "the next window's eyes are its own");
    }
    // a chat that begins as a script does: Python's seed, whatever the chat's
    let scripted = |seed: u64| {
        let mut chat = Chat::with(&bundle, None, true, seed).unwrap();
        chat.say(Who::Me, "안녕!", None, None).unwrap();
        chat.say(Who::Other, "응, 안녕!", None, None).unwrap();
        chat.plans_to(None).unwrap()
    };
    let (x, y) = (scripted(7), scripted(8));
    assert_eq!((x.0.to_json(), x.1.to_json()), (y.0.to_json(), y.1.to_json()));
    assert_eq!(eyes(&x.0).2, eyes(&x.1).2, "a script's two avatars have one seed");
}

// ---------------------------------------------------------------- around a fold
/// A chat with one message, folded as it waits (asked for its plans from 700 s on, until no eye is shut). -> the chat.
fn folded_while_waiting(bundle: &Bundle) -> Chat {
    let mut chat = Chat::new(bundle);
    chat.say(Who::Me, "안녕!", Some(2.0), None).unwrap();
    (0..40).find(|k| chat.plans(700.0 + 0.5 * *k as f64).unwrap().0.origin() > 0.0).expect("the chat is folded while it waits");
    chat
}

/// After a fold, messages and clocks that lag are taken: a message with no time of its own follows from the fold; a
/// message that came late, with a time before the fold, is said as arriving at it; plans asked for a moment before
/// the origin (a message's time ahead of the clock) are the plans at the origin.
#[test]
fn after_a_fold_what_lags_is_taken() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let margin = chat::start_margin(&bundle.shared.rules);
    // a message with no time of its own
    let mut chat = folded_while_waiting(&bundle);
    let origin = chat.origin();
    assert_eq!(chat.say(Who::Other, "응, 안녕!", None, None).unwrap(), 1);
    let line = chat.lines()[0].clone();
    assert!(line.start >= origin && line.start < origin + 2.0 && line.end > line.start, "said from the fold on: {line:?}");
    // a message that came late: as arriving at the origin; and the order of arrivals is kept from there
    let mut chat = folded_while_waiting(&bundle);
    let origin = chat.origin();
    chat.say(Who::Other, "늦었네.", Some(5.0), None).unwrap();
    assert!((chat.lines()[0].start - (origin + margin)).abs() < 1e-9, "{:?}", chat.lines()[0]);
    chat.say(Who::Me, "괜찮아.", Some(6.0), None).unwrap();
    chat.say(Who::Other, "그래.", Some(origin + 5.0), None).unwrap();
    assert!(matches!(chat.say(Who::Me, "응.", Some(origin + 3.0), None), Err(EngineError::Input(_))), "before the one before it");
    assert_eq!(chat.lines().len(), 3);
    // a message whose time is ahead of the clock, folding the chat: the plans asked for with the clock are those at
    // the origin (played before their 0: the avatars at rest)
    // (from 800 s on, at the first moment no eye is shut: a fold waits for the eyes open, and where the waiting
    // avatars blink hangs on what they do meanwhile)
    let greeted = || {
        let mut chat = Chat::new(&bundle);
        chat.say(Who::Me, "안녕!", Some(2.0), None).unwrap();
        chat
    };
    let shut = |at: f64| {
        let chat = greeted();
        let (me, other) = chat.plans_to(Some(at + chat::UNSETTLED)).unwrap();
        [me, other].iter().any(|plan| (0..=4).any(|k| plan.value("blink", "blink", at - chat.origin() + chat::FOLD_CLEAR * f64::from(k) / 4.0) >= chat::FOLD_EYES))
    };
    let at = (0..40).map(|k| 800.0 + 0.5 * f64::from(k)).find(|&at| !shut(at)).expect("the eyes open a moment from 800 s");
    let mut chat = greeted();
    chat.say(Who::Other, "오랜만이야!", Some(at), None).unwrap();
    assert_eq!(chat.origin(), at);
    let lagging = chat.plans(at - 0.8).unwrap();
    let at_origin = chat.plans(at).unwrap();
    assert!(lagging.0.origin() == at && lagging.0.to_json() == at_origin.0.to_json() && lagging.1.to_json() == at_origin.1.to_json());
}

/// A fold waits for its time and for its rest: exactly FOLD_AFTER s from the origin a chat is not folded, a moment
/// later it is; exactly FOLD_IDLE s after both plans' own ends it is, a moment before not. (And never while an eye is
/// shut: over a dozen seeds some fold at that very moment and some a little later.)
#[test]
fn a_fold_waits_for_its_time_and_its_rest() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let open = |chat: &Chat, at: f64| {
        let (me, other) = chat.plans_to(Some(at + chat::UNSETTLED)).unwrap();
        [me, other].iter().all(|plan| (0..=4).all(|k| plan.value("blink", "blink", at + chat::FOLD_CLEAR * f64::from(k) / 4.0) < chat::FOLD_EYES))
    };
    let (mut folded, mut waited) = (0, 0);
    for seed in 0..12 {
        // long at rest: the time decides
        let mut chat = Chat::with(&bundle, None, true, seed).unwrap();
        chat.say(Who::Me, "안녕!", Some(2.0), None).unwrap();
        assert_eq!(chat.plans(chat::FOLD_AFTER).unwrap().0.origin(), 0.0, "exactly FOLD_AFTER: not yet");
        let later = chat::FOLD_AFTER + 1e-3;
        let eyes_open = open(&chat, later);
        assert_eq!(chat.plans(later).unwrap().0.origin(), if eyes_open { later } else { 0.0 });
        // long since the origin: the rest decides
        let mut chat = Chat::with(&bundle, None, true, seed).unwrap();
        chat.say(Who::Me, "안녕!", Some(chat::FOLD_AFTER - 1.0), None).unwrap();
        let quiet = chat.plans_to(None).unwrap().0.duration();
        assert!(quiet > chat::FOLD_AFTER);
        assert_eq!(chat.plans(quiet + chat::FOLD_IDLE - 1e-6).unwrap().0.origin(), 0.0, "a moment before FOLD_IDLE: not yet");
        let at = quiet + chat::FOLD_IDLE;
        let eyes_open = open(&chat, at);
        assert_eq!(chat.plans(at).unwrap().0.origin(), if eyes_open { at } else { 0.0 }, "exactly FOLD_IDLE after the plans' own end");
        folded += eyes_open as usize;
        waited += !eyes_open as usize;
    }
    assert!(folded >= 6, "{folded} folded at the very moment, {waited} waited for an eye to open");
}

/// A window holds LINES_MAX lines: one more is refused and the chat is as it was (only a flood of messages that say
/// nothing gets there: lines that say something take their time, and the chat is folded on the way). (Two thousand
/// messages, each planned with all before it: half a minute in a release build. Run with
/// `cargo test --release -p avatar-engine --test chat -- --ignored`)
#[test]
#[ignore]
fn a_flood_of_messages_is_refused() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut chat = Chat::new(&bundle);
    for k in 0..chat::LINES_MAX {
        assert_eq!(chat.say(if k % 2 == 0 { Who::Me } else { Who::Other }, "", Some(1.0), None).unwrap(), k as u64);
    }
    let lines = chat.lines();
    let error = chat.say(Who::Me, "안녕!", Some(1.0), None).unwrap_err();
    assert!(matches!(&error, EngineError::Input(m) if m.contains("at most")), "{error}");
    assert!(chat.lines() == lines && lines.len() == chat::LINES_MAX);
    // (once the chat is folded there is room again)
    let folded = (0..40).find_map(|k| { let now = 700.0 + 0.5 * k as f64; (chat.plans(now).unwrap().0.origin() > 0.0).then_some(now) }).expect("folded while it waits");
    assert_eq!(chat.say(Who::Me, "안녕!", Some(folded + 1.0), None).unwrap(), chat::LINES_MAX as u64);
    assert_eq!(chat.lines().len(), 1);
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
    // a chat that goes on for an hour: what a message costs is its window's, not the chat's
    let mut chat = Chat::new(&bundle);
    let (mut at, mut worst, mut window) = (0.0, 0.0f64, 0);
    for k in 0..600 {
        let line = &texts[k % texts.len()];
        let start = std::time::Instant::now();
        assert_eq!(chat.say(who_of(line), &line.text, Some(at), labels_of(line)).unwrap(), k as u64);
        std::hint::black_box(chat.plans(at).unwrap());
        worst = worst.max(start.elapsed().as_secs_f64());
        window = window.max(chat.lines().len());
        at = chat.lines().last().unwrap().end + 3.0;
    }
    println!("a chat of 600 lines over {:.0} minutes: its window holds {window} lines at the most, a message takes {:.2} ms at the most", at / 60.0, worst * 1000.0);
    assert!(window < 200 && chat.origin() > 0.0);
    // the longest message said through (not shown at once): how long it is said for, and for how long after it came
    // the messages behind it are refused (chat::TEXT_MAX's comment has these figures)
    for text in ["가.".repeat(1000), "메롱. ".repeat(500)] {
        assert_eq!(text.chars().count(), chat::TEXT_MAX);
        let mut chat = Chat::with(&bundle, None, false, 0).unwrap();
        chat.say(Who::Me, &text, Some(1.0), None).unwrap();
        let line = chat.lines()[0].clone();
        let refused = (0..2000).map(|k| 1.0 + k as f64).find(|at| chat.clone().say(Who::Other, "응.", Some(*at), None).is_ok()).unwrap() - 1.0;
        println!("{:?}... ({} characters) is said for {:.0} s; a message behind it is refused for {refused:.0} s", text.chars().take(8).collect::<String>(), chat::TEXT_MAX, line.end - line.start);
    }
}

// ---------------------------------------------------------------- interrupting
/// A chat of two messages said one after the other, the second long: -> (the chat, a moment the second is being said).
fn being_said(bundle: &Bundle) -> (Chat, f64) {
    let mut chat = Chat::with(bundle, None, false, 3).unwrap();
    chat.say(Who::Other, "나 오늘 시험 봤어.", Some(1.0), None).unwrap();
    chat.say(Who::Me, "정말? 어땠어? 잘 봤어? 나는 네가 잘 볼 줄 알았어. 축하해!", Some(2.0), None).unwrap();
    let second = chat.lines()[1].clone();
    assert!(second.end - second.start > 3.0, "the second message is said for {:.1} s", second.end - second.start);
    (chat, second.start + 1.5)
}

/// An interrupt cuts the line being said off: the window is empty, nothing is said, and the plans from then on open at
/// `now` on the rest face with no words.
#[test]
fn an_interrupt_cuts_the_line_off_and_the_plans_wait() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    assert_eq!(chat.said(now).map(|(number, _)| number), Some(1));
    assert!(chat.interrupt(now).unwrap());
    assert!(chat.lines().is_empty() && chat.said(now).is_none() && chat.said(now + 1.0).is_none());
    assert_eq!(chat.origin(), now);
    let (me, other) = chat.plans(now).unwrap();
    for plan in [&me, &other] {
        assert_eq!(plan.origin(), now);
        assert!(plan.lines().is_empty(), "a plan after the interrupt says a line");
        assert!(plan.duration() >= chat::HORIZON - 1e-9);
        // (the mouth is shut and no feeling is worn, from the first moment to the last)
        let json = plan.to_json();
        for layer in ["mouth", "emotion", "accent"] {
            for (channel, keys) in json["layers"][layer]["keys"].as_object().into_iter().flatten() {
                let most = keys.as_array().unwrap().iter().map(|k| k[1].as_f64().unwrap().abs()).fold(0.0, f64::max);
                assert!(most < 1e-9, "{layer}.{channel} reaches {most} after the interrupt");
            }
            let pulses = json["layers"][layer]["pulses"].as_object().map_or(0, |p| p.values().map(|tracks| tracks.as_array().map_or(0, Vec::len)).sum());
            assert_eq!(pulses, 0, "{layer} has pulses after the interrupt");
        }
    }
    assert!((chat.interrupt_blend() - bundle.shared.rules.interrupt_blend).abs() < 1e-12 && chat.interrupt_blend() > 0.0);
}

/// The messages still waiting their turn are not acted, and their numbers are not used again.
#[test]
fn the_messages_that_waited_are_not_acted() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    assert_eq!(chat.say(Who::Other, "고마워!", Some(now), None).unwrap(), 2);
    assert_eq!(chat.say(Who::Me, "오늘 뭐 할 거야?", Some(now), None).unwrap(), 3);
    assert!(chat.lines().iter().filter(|line| line.start > now).count() == 2);
    assert!(chat.interrupt(now).unwrap());
    assert!(chat.lines().is_empty());
    let (me, other) = chat.plans(now).unwrap();
    assert!(me.lines().is_empty() && other.lines().is_empty());
    assert_eq!(chat.say(Who::Other, "응.", Some(now + 5.0), None).unwrap(), 4, "the next number after those put away");
}

/// With both avatars waiting and nothing in the queue an interrupt changes nothing.
#[test]
fn an_interrupt_while_waiting_changes_nothing() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut fresh = Chat::new(&bundle);
    assert!(!fresh.interrupt(0.5).unwrap(), "a chat with no message was interrupted");
    let (mut chat, _) = being_said(&bundle);
    let late = chat.lines().last().unwrap().end + 30.0;
    let (lines, origin, plans) = (chat.lines(), chat.origin(), plans_json(&mut chat, late));
    assert!(!chat.interrupt(late).unwrap());
    assert!(chat.lines() == lines && chat.origin() == origin && plans_json(&mut chat, late) == plans);
}

/// The button pressed twice: the second interrupt finds nothing to cut and leaves the chat (its origin, its eyes'
/// seed: the plans) as the first left it.
#[test]
fn interrupting_twice_changes_nothing_the_second_time() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    assert!(chat.interrupt(now).unwrap());
    let plans = plans_json(&mut chat, now);
    assert!(!chat.interrupt(now).unwrap() && !chat.interrupt(now + 0.1).unwrap());
    assert!(chat.origin() == now && plans_json(&mut chat, now) == plans);
}

/// A message that comes right after an interrupt (the blend not over) is said as any other, its margin after it came,
/// and its feeling comes on from the rest face.
#[test]
fn a_message_right_after_an_interrupt_is_said_as_any_other() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    assert!(chat.interrupt(now).unwrap());
    let at = now + 0.1;
    assert_eq!(chat.say(Who::Me, "정말 기뻐!", Some(at), None).unwrap(), 2);
    let line = chat.lines()[0].clone();
    assert!(line.number == 2 && (line.start - (at + chat.start_margin())).abs() < 1e-9, "said from {:.3}, it came at {at:.3}", line.start);
    let (me, _) = chat.plans(at).unwrap();
    assert_eq!(me.origin(), now);
    // (the face before the line is the rest face: nothing of the line cut off is left on it)
    let json = me.to_json();
    for (channel, keys) in json["layers"]["emotion"]["keys"].as_object().into_iter().flatten() {
        for key in keys.as_array().unwrap() {
            let (t, v) = (key[0].as_f64().unwrap() + now, key[1].as_f64().unwrap());
            assert!(t >= at - 1e-9 || v.abs() < 1e-9, "emotion.{channel} is {v} at {t:.3}, before the message came");
        }
    }
}

/// Messages that say nothing (a tag alone) wait in the window too, and are put away.
#[test]
fn lines_that_say_nothing_are_put_away_too() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut chat = Chat::new(&bundle);
    chat.say(Who::Other, "안녕.", Some(1.0), None).unwrap();
    let late = chat.lines()[0].end + 30.0;
    chat.say(Who::Me, "[웃음]", Some(late + 10.0), None).unwrap();
    assert!(chat.interrupt(late).unwrap(), "a message that waited was left in the window");
    assert!(chat.lines().is_empty());
    assert_eq!(chat.say(Who::Other, "응.", Some(late + 20.0), None).unwrap(), 2);
    // (and one that waits behind a line being said: its time is that line's end)
    let (mut chat, now) = being_said(&bundle);
    assert_eq!(chat.say(Who::Other, "[웃음]", Some(now), None).unwrap(), 2);
    let silent = chat.lines()[2].clone();
    assert!(silent.chars.is_empty() && silent.start > now, "{silent:?}");
    assert!(chat.interrupt(now).unwrap());
    assert!(chat.lines().is_empty());
    assert_eq!(chat.say(Who::Me, "응.", Some(now + 5.0), None).unwrap(), 3);
}

/// A time that is no time of the app's clock is refused, and the chat is as it was.
#[test]
fn an_interrupt_at_no_time_is_refused() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let (mut chat, now) = being_said(&bundle);
    let (lines, plans) = (chat.lines(), plans_json(&mut chat, now));
    for bad in [f64::NAN, f64::INFINITY, -1.0, 1e12] {
        assert!(matches!(chat.interrupt(bad), Err(EngineError::Input(_))), "an interrupt at {bad} was taken");
    }
    assert!(chat.lines() == lines && plans_json(&mut chat, now) == plans);
}

/// An engine that takes the plans of an interrupted chat blended shows, at the moment of the swap, what it showed, and
/// after the blend the waiting plan as it is.
#[test]
fn an_interrupted_chat_is_blended_from_what_was_on_screen() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let selection = common::selection(&common::combo("basic"));
    let (mut chat, now) = being_said(&bundle);
    let (acting, _) = chat.plans(now).unwrap();
    let mut engine = avatar_engine::AvatarEngine::new(&bundle, &selection).unwrap();
    engine.play(acting).unwrap();
    engine.seek(now);
    let before = engine.controls();
    assert!(chat.interrupt(now).unwrap());
    let (waiting, _) = chat.plans(now).unwrap();
    let blend = chat.interrupt_blend();
    engine.play_blended(Arc::clone(&waiting), blend).unwrap();
    engine.seek(now);
    assert_eq!(frame_differs(&before, &engine.controls()), None, "the swap frame is what was on screen");
    engine.seek(now + blend + 0.5);
    let mut alone = avatar_engine::AvatarEngine::new(&bundle, &selection).unwrap();
    alone.play(waiting).unwrap();
    alone.seek(now + blend + 0.5);
    assert_eq!(frame_differs(&alone.controls(), &engine.controls()), None, "after the blend the waiting plan is shown as it is");
}
