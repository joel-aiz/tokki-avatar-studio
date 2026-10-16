//! What a live chat's avatars do without a message (chat.rs, actor/directing.rs): their idle presets while they wait,
//! cut off when a line arrives; a direction an app gives, and one held till it is released; the waiting carried over
//! a fold.
mod common;

use avatar_engine::chat::{self, Chat, Who};
use avatar_engine::performance::Performance;
use avatar_engine::{Bundle, EngineError};
use std::sync::Arc;

fn bundle() -> Bundle {
    Bundle::from_files(&common::bundle_files()).unwrap()
}

/// Where the eyes are sent at a moment of the app's clock, past their own darts: the look layer (gaze x, y).
fn look(plan: &Performance, at: f64) -> (f64, f64) {
    let t = at - plan.origin();
    (plan.value("look", "gaze_x", t), plan.value("look", "gaze_y", t))
}

fn away(plan: &Performance, at: f64) -> f64 {
    let (x, y) = look(plan, at);
    x.hypot(y)
}

/// The channels a wait or a direction moves, and the blink, at a moment of the app's clock.
fn moves(plan: &Performance, at: f64) -> Vec<f64> {
    let t = at - plan.origin();
    [("look", "gaze_x"), ("look", "gaze_y"), ("head", "head_nod"), ("head", "head_tilt"), ("head", "head_turn"), ("head", "head_pitch"), ("blink", "blink")]
        .iter().map(|(layer, channel)| plan.value(layer, channel, t)).collect()
}

/// Two plans move the same up to `until` on the app's clock (sampled every 0.01 s from `from`).
fn same_until(a: &Performance, b: &Performance, from: f64, until: f64) -> Result<(), String> {
    let mut at = from;
    while at < until - 1e-9 {
        let (x, y) = (moves(a, at), moves(b, at));
        if x.iter().zip(&y).any(|(p, q)| (p - q).abs() > 1e-6) {
            return Err(format!("at {at:.2}: {x:?} / {y:?}"));
        }
        at += 0.01;
    }
    Ok(())
}

/// The share of the moments from `from` to `to` (every 0.1 s) at which the eyes are sent away by more than 0.05.
fn share_away(plan: &Performance, from: f64, to: f64) -> f64 {
    let n = ((to - from) / 0.1) as usize;
    (0..n).filter(|k| away(plan, from + 0.1 * *k as f64) > 0.05).count() as f64 / n as f64
}

/// Waiting avatars look about now and then, each its own way: before the first message too.
#[test]
fn waiting_avatars_do_their_idle_presets() {
    let bundle = bundle();
    let mut chat = Chat::with(&bundle, None, true, 7).unwrap();
    let (me, other) = chat.plans(0.0).unwrap();
    assert!(share_away(&me, 0.0, 55.0) > 0.1 && share_away(&other, 0.0, 55.0) > 0.1, "before any message: {} / {}", share_away(&me, 0.0, 55.0), share_away(&other, 0.0, 55.0));
    chat.say(Who::Me, "안녕! 오늘 뭐 해?", Some(1.0), None).unwrap();
    let (me, other) = chat.plans(1.0).unwrap();
    let end = chat.lines()[0].end;
    let (mine, others) = (share_away(&me, end + 1.0, end + 55.0), share_away(&other, end + 1.0, end + 55.0));
    assert!(mine > 0.1 && others > 0.1, "after the message: {mine} / {others}");
    // (not as one: the two look about at moments of their own)
    let together = (0..540).filter(|k| { let at = end + 1.0 + 0.1 * *k as f64; (away(&me, at) > 0.05) == (away(&other, at) > 0.05) }).count();
    assert!(together < 500, "they look about as one ({together} of 540 moments alike)");
    // ...and while a line is said, nothing of it: the eyes are the line's (the look layer is the listener's gaze)
    let line = &chat.lines()[0];
    assert!(share_away(&me, line.start, line.end) < 1e-9, "the speaker looks about while it speaks");
}

/// A message that arrives while an avatar looks about cuts it off: the plans before the arrival are as they were,
/// and the eyes are back ahead a moment later, before the listener's eyes go to the speaker.
#[test]
fn a_message_cuts_the_idle_preset_off() {
    let bundle = bundle();
    let mut cut = 0;
    for seed in 0..8 {
        let mut chat = Chat::with(&bundle, None, true, seed).unwrap();
        chat.say(Who::Me, "안녕!", Some(1.0), None).unwrap();
        let (me, _) = chat.plans(1.0).unwrap();
        let end = chat.lines()[0].end;
        // a moment the avatar "me" looks away by 0.3 or more
        let Some(at) = (0..400).map(|k| end + 1.0 + 0.1 * k as f64).find(|at| away(&me, *at) >= 0.3) else { continue };
        chat.say(Who::Other, "있잖아, 할 말 있어.", Some(at), None).unwrap();
        let (after, _) = chat.plans(at).unwrap();
        same_until(&me, &after, 0.0, at).unwrap_or_else(|e| panic!("seed {seed}, the message at {at:.2}: {e}"));
        // back ahead within the cut's stay and a shift (and a move under way to its place first)
        let rules = &bundle.shared.rules;
        let back = at + 2.0 * rules.direct_shift + 0.02 + 0.01;
        let start = chat.lines()[1].start;
        assert!(back < start, "the line starts too soon to see it");
        for k in 0..5 {
            let t = back + (start - back) * k as f64 / 5.0;
            assert!(away(&after, t) < 1e-6, "seed {seed}: the eyes away by {} at {t:.2} (cut at {at:.2})", away(&after, t));
        }
        cut += 1;
    }
    assert!(cut >= 6, "{cut} of 8 chats had a moment to cut");
}

/// An app directs an avatar: a direction is acted a moment after it arrives; one held "until released" (the event
/// of the other typing) keeps the eyes on the other avatar till `release`, and the plans before each are unchanged.
#[test]
fn a_direction_is_acted_and_one_held_is_released() {
    let bundle = bundle();
    let rules = &bundle.shared.rules;
    let mut chat = Chat::with(&bundle, None, true, 3).unwrap();
    chat.say(Who::Me, "안녕!", Some(1.0), None).unwrap();
    let (_, before) = chat.plans(20.0).unwrap();
    let number = chat.direct_preset(Who::Other, "event_typing", Some(20.0)).unwrap();
    assert_eq!(number, 1);
    let (_, typing) = chat.plans(20.0).unwrap();
    same_until(&before, &typing, 0.0, 20.0).unwrap();
    // (the other avatar is on the left: it looks right, toward "me")
    let toward = rules.chat_sides.get("other").unwrap() * rules.chat_look;
    for t in [21.5, 25.0, 40.0, 70.0] {
        let (x, y) = look(&typing, t);
        assert!((x - toward).abs() < 1e-6 && y.abs() < 1e-6, "at {t}: looks at {x}, {y}");
    }
    assert!(!chat.release(Who::Me, 44.0).unwrap(), "\"me\" holds nothing");
    assert!(chat.release(Who::Other, 45.0).unwrap());
    let (_, released) = chat.plans(45.0).unwrap();
    same_until(&typing, &released, 0.0, 45.0).unwrap();
    assert!(away(&released, 45.0 + rules.direct_shift + 0.03) < 1e-6, "the eyes come back once released");
    assert!(!chat.release(Who::Other, 46.0).unwrap(), "released already");
    // a direction of a nod: done a moment after it arrives
    chat.direct(Who::Me, r#"{"head": ["nod"]}"#, Some(60.0)).unwrap();
    let (me, _) = chat.plans(60.0).unwrap();
    let nod = (0..20).map(|k| me.value("head", "head_pitch", 60.0 + 0.05 * k as f64 - me.origin())).fold(0.0f64, f64::max);
    assert!(nod > 0.05, "no nod ({nod})");
    // a message after a held direction lets it go too
    chat.direct_preset(Who::Me, "event_typing", Some(70.0)).unwrap();
    chat.say(Who::Other, "왔어!", Some(75.0), None).unwrap();
    let (me, _) = chat.plans(75.0).unwrap();
    assert!(away(&me, 75.0 + 2.0 * rules.direct_shift + 0.03) < 1e-6);
    assert!(!chat.release(Who::Me, 76.0).unwrap(), "the message let it go");
}

/// The presets an app may direct by, and directions that are not ones: refused, the chat as it was.
#[test]
fn the_presets_and_what_is_refused() {
    let bundle = bundle();
    let mut chat = Chat::new(&bundle);
    let events = chat.presets("event");
    assert!(events.len() == 9 && events.contains(&"event_typing".to_string()) && chat.presets("idle").len() == 16, "{events:?}");
    // (an event made clear by a motion: a message that could not be sent, an answer waited for)
    for id in ["event_send_failed", "event_waiting_reply"] {
        let mut chat = Chat::new(&bundle);
        chat.say(Who::Me, "안녕!", Some(1.0), None).unwrap();
        chat.direct_preset(Who::Me, id, Some(10.0)).unwrap();
        let (me, _) = chat.plans(10.0).unwrap();
        let motion = if id == "event_send_failed" { "awkward" } else { "curious" };
        assert!(me.gestures().iter().any(|g| g.name == motion && g.start + me.origin() >= 10.0), "{id}: {:?}", me.gestures());
    }
    chat.say(Who::Me, "안녕!", Some(1.0), None).unwrap();
    let lines = chat.lines();
    for bad in ["", "[]", "{}", r#"{"gaze": {"to": []}}"#, r#"{"head": ["dance"]}"#, r#"{"feel": {"name": "neutral"}}"#, r#"{"gaze": {"to": ["up"]}, "hold": 0}"#,
                r#"{"parts": {"mark": "zzz"}}"#, r#"{"gaze": {"to": [[2, 0]]}}"#, r#"{"gaze": {"to": ["up"], "order": null}}"#] {
        let error = chat.direct(Who::Me, bad, Some(2.0)).unwrap_err();
        assert!(matches!(error, EngineError::Input(_)), "{bad}: {error}");
        assert_eq!(chat.lines(), lines, "{bad}");
    }
    assert!(matches!(chat.direct_preset(Who::Me, "no_such", Some(2.0)), Err(EngineError::Input(_))));
}

/// Messages of one side that come while the one before them waits its turn are acted with it as one, in short: each
/// told with the times of the whole and its own text, the plans before each arrival unchanged. One that comes after
/// the one before has begun, or in a chat said through, waits its turn as before.
#[test]
fn messages_that_wait_their_turn_are_acted_as_one() {
    let bundle = bundle();
    let long = "오늘 진짜 긴 하루였어. 아침부터 일이 많았고 점심도 못 먹었어. 그래도 저녁엔 친구를 만나서 기분이 좀 나아졌어.";
    let mut chat = Chat::new(&bundle);
    chat.say(Who::Me, long, Some(1.0), None).unwrap();
    let mut before = chat.plans(1.0).unwrap();
    for (k, (text, at)) in [("헐 진짜?", 2.0), ("괜찮아?", 2.5), ("나도 오늘 힘들었어 ㅠㅠ", 3.0)].into_iter().enumerate() {
        chat.say(Who::Other, text, Some(at), None).unwrap();
        let after = chat.plans(at).unwrap();
        same_until(&before.0, &after.0, 0.0, at).unwrap_or_else(|e| panic!("message {k}: {e}"));
        same_until(&before.1, &after.1, 0.0, at).unwrap_or_else(|e| panic!("message {k}: {e}"));
        before = after;
    }
    let lines = chat.lines();
    assert_eq!(lines.iter().map(|l| l.number).collect::<Vec<_>>(), [0, 1, 2, 3]);
    let (group, first) = (&lines[1..], &lines[1]);
    assert!(group.iter().all(|l| l.start == first.start && l.end == first.end), "{lines:?}");
    assert!(first.start >= lines[0].end - 1e-9 && first.end - first.start < 6.0, "acted in short: {first:?}");
    assert_eq!(group.iter().map(|l| l.text.as_str()).collect::<Vec<_>>(), ["헐 진짜?", "괜찮아?", "나도 오늘 힘들었어 ㅠㅠ"]);
    // (being said: the last of them, all of its text shown)
    assert_eq!(chat.said(first.start + 0.5), Some((3, "나도 오늘 힘들었어 ㅠㅠ".chars().count() as u32)));
    // one of the other side's after them, and one of theirs after it has begun: each waits its turn
    chat.say(Who::Me, "응 괜찮아.", Some(3.5), None).unwrap();
    let begun = chat.lines()[4].start + 0.1;
    chat.say(Who::Me, "고마워.", Some(begun), None).unwrap();
    let lines = chat.lines();
    assert!(lines[4].start >= lines[3].end - 1e-9 && lines[5].start >= lines[4].end - 1e-9, "{lines:?}");
    // a chat said through: each said as it is
    let mut through = Chat::with(&bundle, None, false, 0).unwrap();
    through.say(Who::Me, long, Some(1.0), None).unwrap();
    through.say(Who::Other, "헐 진짜?", Some(2.0), None).unwrap();
    through.say(Who::Other, "괜찮아?", Some(2.5), None).unwrap();
    let lines = through.lines();
    assert!(lines[2].start >= lines[1].end - 1e-9, "{lines:?}");
}

/// What a model judged of messages acted as one goes with them sentence by sentence; when only some were judged, the
/// word rules judge the whole. (Seen in the plans: judged the same as the word rules would, the plans are the same.)
#[test]
fn messages_acted_as_one_keep_their_judgements() {
    let bundle = bundle();
    let judged = |emotion: &str| avatar_engine::line::labels_from_json(&format!(r#"{{"beats": [{{"emotion": "{emotion}", "intensity": 1.0}}]}}"#)).unwrap();
    let plans = |labels: [Option<avatar_engine::chat::Labels>; 2]| {
        let mut chat = Chat::new(&bundle);
        chat.say(Who::Me, "오늘 진짜 긴 하루였어. 아침부터 일이 많았고 점심도 못 먹었어.", Some(1.0), None).unwrap();
        let [a, b] = labels;
        chat.say(Who::Other, "그랬구나.", Some(2.0), a).unwrap();
        chat.say(Who::Other, "힘내.", Some(2.5), b).unwrap();
        assert_eq!(chat.lines()[1].start, chat.lines()[2].start, "acted as one");
        chat.plans(2.5).unwrap().1.to_json()
    };
    let both = plans([Some(judged("sad")), Some(judged("love"))]);
    let neither = plans([None, None]);
    let one = plans([Some(judged("sad")), None]);
    assert_ne!(both, neither, "the judgements are acted");
    assert_eq!(one, neither, "one judged and one not: the word rules judge the whole");
}

/// A chat left alone is folded at rest while its avatars look about: what they do goes on over the fold as it was.
#[test]
fn a_fold_carries_the_waiting_on() {
    let bundle = bundle();
    let mut chat = Chat::with(&bundle, None, true, 5).unwrap();
    chat.say(Who::Me, "안녕!", Some(2.0), None).unwrap();
    let mut before: (Arc<Performance>, Arc<Performance>) = chat.plans(3.0).unwrap();
    let mut folds = 0;
    for k in 1..80 {
        let now = 3.0 + 30.0 * k as f64;
        let after = chat.plans(now).unwrap();
        if after.0.origin() != before.0.origin() {
            folds += 1;
            // (the eyes' own rhythm, the blinks and darts, begins anew; the idle presets go on)
            for (was, new) in [(&before.0, &after.0), (&before.1, &after.1)] {
                for j in 0..100 {
                    let at = now + 0.05 * j as f64;
                    assert!((away(was, at) - away(new, at)).abs() < 1e-6, "fold at {now}: at {at:.2} the eyes {} / {}", away(was, at), away(new, at));
                }
            }
        }
        before = after;
    }
    assert!(folds >= 2, "{folds} folds");
}

/// The motion tab's expressions, each acted alone by its preset: its emotion motion played a moment after it is asked.
#[test]
fn the_motion_presets_play_the_motion_tabs_expressions() {
    let bundle = bundle();
    let motions = Chat::new(&bundle).presets("motion");
    assert_eq!(motions.len(), 30, "{motions:?}");
    for id in &motions {
        let mut chat = Chat::new(&bundle);
        chat.direct_preset(Who::Me, id, Some(5.0)).unwrap();
        let (me, _) = chat.plans(5.0).unwrap();
        match id.strip_prefix("motion_") {
            Some("nod") | Some("shake") => assert!(me.gestures().is_empty(), "{id}"),
            Some(motion) => assert!(me.gestures().iter().any(|g| g.name == motion && g.start + me.origin() >= 5.0), "{id}: {:?}", me.gestures()),
            None => panic!("{id}"),
        }
    }
}
