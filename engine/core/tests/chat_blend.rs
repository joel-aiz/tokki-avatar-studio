mod common;

use avatar_engine::body::{controls_at, Breath};
use avatar_engine::chat::{Chat, Who};
use avatar_engine::performance::Performance;
use avatar_engine::{AvatarEngine, Bundle, Controls};
use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc;

const DT: f64 = 1.0 / 60.0;
const BLEND: f64 = 0.2;
/// An absolute slack on the bound of the jump test (the units of the controls are px, degrees, sizes and percents):
/// float noise on a kind of control that never moves in an ordinary chat must not fail it.
const SLACK: f32 = 1e-3;
const KINDS: [&str; 5] = ["translation", "rotation", "scale", "shape", "opacity"];
const NO_MOVE: [f32; 5] = [0.0, 0.0, 0.0, 1.0, 1.0];

fn bundle() -> Bundle {
    Bundle::from_files(&common::bundle_files()).unwrap()
}

fn new_engine(bundle: &Bundle) -> AvatarEngine {
    AvatarEngine::new(bundle, &common::selection(&common::combo("basic"))).unwrap()
}

/// The first lines of a sample chat, said as they would arrive (one every 6 s). -> the chat and its last arrival.
fn chat_of(bundle: &Bundle, id: &str, count: usize) -> (Chat, f64) {
    let file = common::planner(&format!("chats/{id}.json"));
    let mut chat = Chat::new(bundle);
    let mut at = 0.0;
    for (k, line) in file["chat"]["lines"].as_array().unwrap().iter().take(count).enumerate() {
        at = 1.0 + 6.0 * k as f64;
        let who = if line["who"].as_str() == Some("me") { Who::Me } else { Who::Other };
        chat.say(who, line["text"].as_str().unwrap(), Some(at), None).unwrap();
    }
    (chat, at)
}

/// The sample chats the tests go over (the first lines of each).
fn chats(bundle: &Bundle) -> Vec<(String, Chat, f64)> {
    let index = common::planner("chats/index.json");
    index["samples"].as_array().unwrap().iter().map(|id| id.as_str().unwrap()).filter(|id| id.ends_with("-once")).take(4)
        .map(|id| { let (chat, at) = chat_of(bundle, id, 4); (id.to_string(), chat, at) }).collect()
}

/// How far two frames' controls are apart, by kind of control (KINDS): the largest change of any control of the kind.
fn change(shared: &avatar_engine::Shared, a: &Controls, b: &Controls) -> [f32; 5] {
    let mut out = [0.0f32; 5];
    let mut up = |k: usize, d: f32| out[k] = out[k].max(d.abs());
    for bone in a.bones.keys().chain(b.bones.keys()) {
        let (x, y) = (a.bones.get(bone).unwrap_or(&NO_MOVE), b.bones.get(bone).unwrap_or(&NO_MOVE));
        up(0, x[0] - y[0]);
        up(0, x[1] - y[1]);
        up(1, x[2] - y[2]);
        up(2, x[3] - y[3]);
        up(2, x[4] - y[4]);
    }
    for part in a.morphs.keys().chain(b.morphs.keys()) {
        let get = |c: &Controls, t: &String| c.morphs.get(part).and_then(|m| m.get(t)).copied().unwrap_or(0.0);
        for target in a.morphs.get(part).into_iter().chain(b.morphs.get(part)).flat_map(|m| m.keys()) {
            up(3, get(a, target) - get(b, target));
        }
    }
    let rest = |part: &String| if shared.face.visible_at_rest.contains(part) { 100.0 } else { 0.0 };
    for part in a.opacity.keys().chain(b.opacity.keys()) {
        up(4, a.opacity.get(part).copied().unwrap_or_else(|| rest(part)) - b.opacity.get(part).copied().unwrap_or_else(|| rest(part)));
    }
    out
}

fn widest(a: [f32; 5], b: [f32; 5]) -> [f32; 5] {
    std::array::from_fn(|k| a[k].max(b[k]))
}

/// Two frames' controls are the very same numbers.
fn same(a: &Controls, b: &Controls) -> bool {
    a.bones == b.bones && a.morphs == b.morphs && a.opacity == b.opacity && a.tints == b.tints
}

/// The largest change between neighboring frames (60 a second) of a plan played from `from` to `until` of the app's clock.
fn ordinary(bundle: &Bundle, plan: &Arc<Performance>, from: f64, until: f64) -> [f32; 5] {
    let mut engine = new_engine(bundle);
    engine.play(Arc::clone(plan)).unwrap();
    let (mut worst, mut last) = ([0.0f32; 5], None);
    for f in (from / DT).ceil() as usize..(until / DT) as usize {
        engine.seek(f as f64 * DT);
        let c = engine.controls();
        if let Some(l) = &last {
            worst = widest(worst, change(&bundle.shared, l, &c));
        }
        last = Some(c);
    }
    worst
}

/// The app's clock a blink of the plan starts at, from a moment on (the lid leaves open).
fn blink_start(plan: &Performance, from: f64) -> f64 {
    let mut t = from;
    while plan.value("blink", "blink", t) > 0.01 {
        t += 1.0 / 120.0;
    }
    while plan.value("blink", "blink", t) <= 0.01 {
        t += 1.0 / 120.0;
        assert!(t < from + 30.0, "no blink in 30 s");
    }
    t
}

/// The change between the neighboring frames from the frame before a swap to 12 after it: the swap happens at `m`
/// (the engine plays `old` to there, then takes `new` up blended; `again`: a second plan taken up `again.0` seconds
/// after, with its own message). The largest change by kind of control.
fn swapped(bundle: &Bundle, old: &Arc<Performance>, new: &Arc<Performance>, m: f64, again: Option<(f64, &Arc<Performance>)>) -> [f32; 5] {
    let mut engine = new_engine(bundle);
    engine.play(Arc::clone(old)).unwrap();
    // the frames before are played as an app does, one by one
    engine.seek(m - DT);
    let mut last = engine.controls();
    let mut worst = [0.0f32; 5];
    let (start, end) = match again { Some((after, _)) => (m + after, m + after + 13.0 * DT), None => (m, m + 13.0 * DT) };
    engine.seek(m);
    engine.play_blended(Arc::clone(new), BLEND).unwrap();
    let mut f = 0;
    let (mut t, mut swapped_again) = (m, again.is_none());
    while t < end {
        t = m + f as f64 * DT;
        if !swapped_again && t >= start {
            engine.seek(t);
            last = engine.controls(); // (the second swap is from this frame on)
            engine.play_blended(Arc::clone(again.unwrap().1), BLEND).unwrap();
            swapped_again = true;
            worst = [0.0; 5];
        }
        engine.seek(t);
        let c = engine.controls();
        if t >= start - 1e-9 {
            worst = widest(worst, change(&bundle.shared, &last, &c));
        }
        last = c;
        f += 1;
    }
    worst
}

/// The moments of a chat whose last message has arrived: while the last line is said, resting after it, and 0.05 s
/// after a blink starts when the avatars are resting.
fn moments(plan: &Performance, chat: &Chat) -> Vec<(&'static str, f64)> {
    let last = chat.lines().last().unwrap().clone();
    let rest = last.end + 2.0;
    vec![("speaking", (last.start + last.end) / 2.0), ("resting", rest), ("blinking", blink_start(plan, rest + 1.0) + 0.05), ("diverging", rest + 4.0)]
}

/// The first moment (60 a second, from `from`) at which two plans' avatars are not the same, and 6 s are looked over.
fn first_difference(bundle: &Bundle, a: &Arc<Performance>, b: &Arc<Performance>, from: f64) -> f64 {
    let (mut x, mut y) = (new_engine(bundle), new_engine(bundle));
    x.play(Arc::clone(a)).unwrap();
    y.play(Arc::clone(b)).unwrap();
    let mut t = from;
    while t < from + 6.0 {
        (x.seek(t), y.seek(t));
        if !same(&x.controls(), &y.controls()) {
            return t;
        }
        t += DT;
    }
    panic!("the plans are the same from {from} s on");
}

/// A swap does not jump: at the moments of the chats (said, heard, resting, just after a blink starts) a message is
/// joined and the avatars take the new plans up blended over 0.2 s; from the swap frame through the 12 after it,
/// no control changes between two frames by more than 1.5 times what it changes between two frames of the same
/// chat played with no swap. Also a second swap while the blend runs.
#[test]
fn a_swap_does_not_jump() {
    let bundle = bundle();
    let (mut worst_ordinary, mut worst_swap, mut worst_again, mut worst_own) = ([0.0f32; 5], [0.0f32; 5], [0.0f32; 5], [0.0f32; 5]);
    let mut cases = 0;
    for (id, chat, last_at) in chats(&bundle) {
        let first = chat.clone().plans(last_at + 3.0).unwrap();
        let ms = moments(&first.0, &chat);
        // the baseline: the chat as it goes on with a message at the last moment, no swap, to where the swaps end
        let end_ms = ms.iter().map(|m| m.1).fold(0.0, f64::max);
        let mut baseline_chat = chat.clone();
        baseline_chat.say(Who::Other, "응, 그래서 어떻게 됐어?", Some(end_ms), None).unwrap();
        let base_plans = baseline_chat.plans(end_ms).unwrap();
        let base = [ordinary(&bundle, &base_plans.0, 0.0, end_ms + 3.0), ordinary(&bundle, &base_plans.1, 0.0, end_ms + 3.0)];
        for (kind, arrival) in &ms {
            for who in 0..2 {
                let mut joined = chat.clone();
                let old = joined.plans(*arrival).unwrap();
                joined.say(if who == 0 { Who::Other } else { Who::Me }, "응, 그래서 어떻게 됐어?", Some(*arrival), None).unwrap();
                let new = joined.plans(*arrival).unwrap();
                let (old, new) = if who == 0 { (old.0, new.0) } else { (old.1, new.1) };
                // (the plans are alike until the message begins to show: "diverging" swaps just before it does, with the
                // blend over the very frames where the two plans part; the others swap the moment the message arrives)
                let m = &(if *kind == "diverging" { first_difference(&bundle, &old, &new, *arrival) - 0.05 } else { *arrival });
                let bound = base[who];
                let got = swapped(&bundle, &old, &new, *m, None);
                // a second message 0.1 s later, while the blend runs
                joined.say(Who::Me, "아 진짜?", Some(*m + 0.1), None).unwrap();
                let third = joined.plans(*m + 0.1).unwrap();
                let third = if who == 0 { third.0 } else { third.1 };
                let again = swapped(&bundle, &old, &new, *m, Some((0.1, &third)));
                // (what the two plans change by themselves over the same frames: the blend adds to it a twelfth of how far
                // apart they are at each frame, which must stay small as well)
                let own = widest(ordinary(&bundle, &old, *m - 2.0 * DT, *m + 14.0 * DT), ordinary(&bundle, &new, *m - 2.0 * DT, *m + 14.0 * DT));
                for k in 0..5 {
                    worst_own = widest(worst_own, own);
                    assert!(got[k] <= 1.5 * bound[k] + SLACK, "{id} {kind} at {m:.2} s (avatar {who}): the {} changes {} between frames at the swap; {} at most with no swap", KINDS[k], got[k], bound[k]);
                    assert!(again[k] <= 1.5 * bound[k] + SLACK, "{id} {kind} at {m:.2} s (avatar {who}): the {} changes {} at a second swap; {} at most with no swap", KINDS[k], again[k], bound[k]);
                }
                worst_ordinary = widest(worst_ordinary, bound);
                worst_swap = widest(worst_swap, got);
                worst_again = widest(worst_again, again);
                cases += 1;
            }
        }
    }
    for k in 0..5 {
        println!("{}: the largest change between two frames: {:.4} with no swap, {:.4} at a swap, {:.4} at a second swap ({:.4} in the old or new plan alone over the swap's own frames)",
                 KINDS[k], worst_ordinary[k], worst_swap[k], worst_again[k], worst_own[k]);
    }
    println!("{cases} swaps");
}

/// The plans a chat gives at a moment (the avatar `who`'s), before a message and after it.
fn old_and_new(bundle: &Bundle, m: f64) -> (Arc<Performance>, Arc<Performance>) {
    let (mut chat, _) = chat_of(bundle, "assistant-001", 3);
    let old = chat.plans(m).unwrap().0;
    chat.say(Who::Other, "응, 그래서 어떻게 됐어?", Some(m), None).unwrap();
    (old, chat.plans(m).unwrap().0)
}

/// Taking up a plan that is the plan being played changes nothing, at any frame of the blend.
#[test]
fn equal_plans_blend_to_themselves() {
    let bundle = bundle();
    let (plan, _) = old_and_new(&bundle, 16.0);
    let mut plain = new_engine(&bundle);
    plain.play(Arc::clone(&plan)).unwrap();
    let mut blended = new_engine(&bundle);
    blended.play(Arc::clone(&plan)).unwrap();
    blended.seek(16.0);
    blended.play_blended(Arc::clone(&plan), BLEND).unwrap();
    for f in 0..=20 {
        let t = 16.0 + f as f64 * DT;
        plain.seek(t);
        blended.seek(t);
        assert!(same(&plain.controls(), &blended.controls()), "frame {f}");
    }
}

/// After the blend the controls are the new plan's, to the last bit; in it they are between; before it, the old plan's.
#[test]
fn blend_ends() {
    let bundle = bundle();
    let (old, new) = old_and_new(&bundle, 16.0);
    let m = first_difference(&bundle, &old, &new, 16.0) - 0.05; // (the blend is over the very frames where the plans part)
    let speaking = m;
    let alone = |plan: &Arc<Performance>| { let mut e = new_engine(&bundle); e.play(Arc::clone(plan)).unwrap(); e };
    let (mut only_old, mut only_new, mut blended) = (alone(&old), alone(&new), alone(&old));
    blended.seek(m);
    blended.play_blended(Arc::clone(&new), BLEND).unwrap();
    let mut between = 0;
    for f in 0..40 {
        let t = m + f as f64 * DT;
        (only_old.seek(t), only_new.seek(t), blended.seek(t));
        let (c, o, n) = (blended.controls(), only_old.controls(), only_new.controls());
        if t - m >= BLEND {
            assert!(same(&c, &n), "frame {f} (after the blend)");
        } else if f == 0 {
            assert!(same(&c, &o), "the swap frame is the old plan's");
        } else if !same(&c, &o) && !same(&c, &n) {
            between += 1;
        }
    }
    assert!(between >= 3, "{between} frames between the two plans");
    // an app that seeks back to before the swap sees the old plan (no panic, no extrapolation)...
    blended.seek(speaking - 1.0);
    only_old.seek(speaking - 1.0);
    assert!(same(&blended.controls(), &only_old.controls()));
    // ...and one that jumps on past the blend sees the new one
    blended.seek(m + 5.0);
    only_new.seek(m + 5.0);
    assert!(same(&blended.controls(), &only_new.controls()));
}

/// A plan with an origin is read at the app's clock minus its origin, alone and in a blend from a plan with none.
#[test]
fn a_plan_is_read_through_its_origin() {
    let bundle = bundle();
    let shared = &bundle.shared;
    let texts = ["와 진짜 오랜만이야! 잘 지냈어?", "응 잘 지냈지. 너는?", "나 오늘 너무 슬펐어.", "괜찮아? 무슨 일이야."];
    let mut chat = Chat::new(&bundle);
    let mut before = chat.plans(0.0).unwrap().0;
    let mut folded = None;
    for k in 0..31usize {
        let at = 30.0 * k as f64 + 1.0;
        chat.say(if k % 2 == 0 { Who::Other } else { Who::Me }, texts[k % texts.len()], Some(at), None).unwrap();
        let after = chat.plans(at).unwrap().0;
        if after.origin() != before.origin() {
            folded = Some((at, before, after));
            break;
        }
        before = after;
    }
    let (at, before, after) = folded.expect("a chat of 15 minutes is folded");
    assert!(after.origin() > 0.0);
    let breath = |p: &Performance| Breath::new(p.body(), p.duration(), shared.acting.fps);
    let mut engine = new_engine(&bundle);
    let (b_after, b_before) = (breath(&after), breath(&before));
    engine.play(Arc::clone(&after)).unwrap();
    let mut differs = 0;
    for f in 0..30 {
        let now = at + f as f64 * 0.1;
        engine.seek(now);
        let want = controls_at(shared, &after, &b_after, now - after.origin(), "human", &BTreeMap::new()).unwrap();
        assert!(same(&engine.controls(), &want), "{now}");
        let unshifted = controls_at(shared, &after, &b_after, now, "human", &BTreeMap::new()).unwrap();
        differs += !same(&want, &unshifted) as usize;
    }
    assert!(differs > 0, "reading the plan at the clock itself would have been the same");
    // the plan before the fold (origin 0) and the plan after it, a blend: the first frame is the old, the last the new
    let mut engine = new_engine(&bundle);
    engine.play(Arc::clone(&before)).unwrap();
    engine.seek(at);
    engine.play_blended(Arc::clone(&after), BLEND).unwrap();
    engine.seek(at);
    let want = controls_at(shared, &before, &b_before, at, "human", &BTreeMap::new()).unwrap();
    assert!(same(&engine.controls(), &want));
    engine.seek(at + BLEND + 0.5);
    let want = controls_at(shared, &after, &b_after, at + BLEND + 0.5 - after.origin(), "human", &BTreeMap::new()).unwrap();
    assert!(same(&engine.controls(), &want));
}

/// A blend that is not a number or is negative is refused and the engine goes on with what it played; 0 is `play`.
#[test]
fn bad_blends_are_refused() {
    let bundle = bundle();
    let (old, new) = old_and_new(&bundle, 16.0);
    let mut engine = new_engine(&bundle);
    engine.play(Arc::clone(&old)).unwrap();
    engine.seek(16.0);
    let before = engine.controls();
    for blend in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY, -0.1, -1e-9] {
        assert!(engine.play_blended(Arc::clone(&new), blend).is_err(), "{blend}");
        assert!(engine.playing() && same(&engine.controls(), &before), "{blend}");
    }
    // with nothing playing it is an error too, and no engine plays
    let mut idle = new_engine(&bundle);
    assert!(idle.play_blended(Arc::clone(&new), f64::NAN).is_err() && !idle.playing());
    // 0 and nothing playing: plain play (from the plan's start)
    engine.play_blended(Arc::clone(&new), 0.0).unwrap();
    let mut plain = new_engine(&bundle);
    plain.play(Arc::clone(&new)).unwrap();
    assert!(same(&engine.controls(), &plain.controls()));
    idle.play_blended(Arc::clone(&new), 0.5).unwrap();
    assert!(idle.playing() && same(&idle.controls(), &plain.controls()));
    let names: BTreeSet<_> = new.channel_names();
    assert!(!names.is_empty());
}
