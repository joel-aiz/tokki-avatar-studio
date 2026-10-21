mod common;

use avatar_engine::chat::{Chat, Who};
use avatar_engine::performance::Performance;
use avatar_engine::{AvatarEngine, Bundle, Controls};
use std::sync::Arc;

const DT: f64 = 1.0 / 60.0;
/// s a piece starts before its line and goes on after it (the face comes in before the words and goes after them)
const LEAD: f64 = 1.0;
const TAIL: f64 = 1.5;
const NO_MOVE: [f32; 5] = [0.0, 0.0, 0.0, 1.0, 1.0];

fn bundle() -> Bundle {
    Bundle::from_files(&common::bundle_files()).unwrap()
}

fn engine(bundle: &Bundle, combo: &str) -> AvatarEngine {
    AvatarEngine::new(bundle, &common::selection(&common::combo(combo))).unwrap()
}

/// The pipeline's plans (gestures, marks, effects and motions played whole among them): (name, plan).
fn pipeline_plans() -> Vec<(String, Arc<Performance>)> {
    let dir = common::out_dir().join("performances");
    let mut names: Vec<String> = std::fs::read_dir(&dir).unwrap().map(|e| e.unwrap().file_name().into_string().unwrap())
        .filter(|n| n.ends_with(".json") && n != "index.json").collect();
    names.sort();
    names.into_iter().map(|n| {
        let plan = Performance::from_json(&std::fs::read(dir.join(&n)).unwrap()).unwrap();
        (n, Arc::new(plan))
    }).collect()
}

/// Both plans of the first lines of sample chats, said one every 6 s, planned after the last: (name, plan, chat).
fn chat_plans(bundle: &Bundle) -> Vec<(String, Arc<Performance>, Vec<(f64, f64)>)> {
    let index = common::planner("chats/index.json");
    let mut out = Vec::new();
    for id in index["samples"].as_array().unwrap().iter().map(|id| id.as_str().unwrap()).take(8) {
        let file = common::planner(&format!("chats/{id}.json"));
        let mut chat = Chat::new(bundle);
        let mut at = 0.0;
        for (k, line) in file["chat"]["lines"].as_array().unwrap().iter().take(5).enumerate() {
            at = 1.0 + 6.0 * k as f64;
            let who = if line["who"].as_str() == Some("me") { Who::Me } else { Who::Other };
            chat.say(who, line["text"].as_str().unwrap(), Some(at), None).unwrap();
        }
        let (me, other) = chat.plans(at + 1.0).unwrap();
        let spans: Vec<(f64, f64)> = chat.lines().iter().filter(|l| l.end > l.start).map(|l| (l.start, l.end)).collect();
        out.push((format!("{id} me"), me, spans.clone()));
        out.push((format!("{id} other"), other, spans));
    }
    out
}

/// The spans of a plan's lines on the app's clock (a plan from a file: its own times).
fn spans_of(plan: &Performance) -> Vec<(f64, f64)> {
    plan.lines().iter().map(|l| (l.t0 + plan.origin(), l.t1 + plan.origin())).collect()
}

/// The largest difference of any control of two frames, or None when they tint a part with another color. A control
/// one frame lacks is at rest there (a bone with no move, a shape at 0, a part at its opacity at rest, a tint of 0):
/// float noise may give a frame a shape at 1e-17, a tint at 1e-25 or the lids at 0 the other leaves out.
fn apart(shared: &avatar_engine::Shared, a: &Controls, b: &Controls) -> Option<f32> {
    let mut worst = 0.0f32;
    for bone in a.bones.keys().chain(b.bones.keys()) {
        let (x, y) = (a.bones.get(bone).unwrap_or(&NO_MOVE), b.bones.get(bone).unwrap_or(&NO_MOVE));
        worst = (0..5).fold(worst, |w, j| w.max((x[j] - y[j]).abs()));
    }
    for part in a.morphs.keys().chain(b.morphs.keys()) {
        let get = |c: &Controls, t: &String| c.morphs.get(part).and_then(|m| m.get(t)).copied().unwrap_or(0.0);
        for target in a.morphs.get(part).into_iter().chain(b.morphs.get(part)).flat_map(|m| m.keys()) {
            worst = worst.max((get(a, target) - get(b, target)).abs());
        }
    }
    let rest = |part: &String| if shared.face.visible_at_rest.contains(part) { 100.0 } else { 0.0 };
    for part in a.opacity.keys().chain(b.opacity.keys()) {
        let get = |c: &Controls| c.opacity.get(part).copied().unwrap_or_else(|| rest(part));
        worst = worst.max((get(a) - get(b)).abs());
    }
    for part in a.tints.keys().chain(b.tints.keys()) {
        let (x, y) = (a.tints.get(part), b.tints.get(part));
        if let (Some((c, _)), Some((d, _))) = (x, y) {
            if c != d {
                return None;
            }
        }
        worst = worst.max((x.map_or(0.0, |t| t.1) - y.map_or(0.0, |t| t.1)).abs());
    }
    Some(worst)
}

/// The piece of `plan` from `from` to `to`, written and read again as an app keeps it.
fn kept_piece(bundle: &Bundle, plan: &Performance, from: f64, to: f64) -> Performance {
    let piece = plan.cut(&bundle.shared.acting, from, to).unwrap();
    Performance::from_json(piece.to_json().to_string().as_bytes()).unwrap()
}

/// The largest difference between the plan shown from `from` to `to` and its piece played from `at` (None: a frame
/// with other controls), over frames 60 a second and the moments half way between.
fn replayed(bundle: &Bundle, combo: &str, plan: &Arc<Performance>, piece: &Performance, from: f64, to: f64, at: f64) -> Option<f32> {
    let (mut shown, mut again) = (engine(bundle, combo), engine(bundle, combo));
    shown.play(Arc::clone(plan)).unwrap();
    again.play(Arc::new(piece.starting_at(at).unwrap())).unwrap();
    let mut worst = 0.0f32;
    let steps = ((to - from) / DT * 2.0).ceil() as usize;
    for k in 0..=steps {
        let dt = (k as f64 * DT / 2.0).min(to - from);
        shown.seek(from + dt);
        again.seek(at + dt);
        worst = worst.max(apart(&bundle.shared, &shown.controls(), &again.controls())?);
    }
    Some(worst)
}

#[test]
fn a_piece_shows_what_its_plan_showed() {
    let bundle = bundle();
    let mut count = 0;
    for (name, plan) in pipeline_plans() {
        for (start, end) in spans_of(&plan) {
            let (from, to) = (start - LEAD, end + TAIL);
            let piece = kept_piece(&bundle, &plan, from, to);
            for combo in ["basic", "gloves"] {
                // put back where it was (the plan's 0 is the clock's), it is the very same numbers
                assert_eq!(replayed(&bundle, combo, &plan, &piece, from, to, from), Some(0.0), "{name} {start}..{end} {combo}");
                count += 1;
            }
        }
    }
    assert!(count >= 20, "{count} pieces");
}

#[test]
fn a_piece_of_a_chat_shows_what_the_chat_showed() {
    let bundle = bundle();
    let mut count = 0;
    for (name, plan, spans) in chat_plans(&bundle) {
        for (start, end) in spans {
            let (from, to) = (start - LEAD, end + TAIL);
            let piece = kept_piece(&bundle, &plan, from, to);
            let worst = replayed(&bundle, "basic", &plan, &piece, from, to, from);
            assert!(worst.is_some_and(|w| w <= 1e-4), "{name} {start}..{end}: {worst:?}");
            count += 1;
        }
    }
    assert!(count >= 40, "{count} pieces");
}

#[test]
fn a_piece_played_later_shows_the_same() {
    let bundle = bundle();
    for (name, plan, spans) in chat_plans(&bundle).into_iter().take(4) {
        let (start, end) = spans[spans.len() / 2];
        let piece = kept_piece(&bundle, &plan, start - LEAD, end + TAIL);
        // (the clock's times are far from the plan's: what moves is float noise only)
        let worst = replayed(&bundle, "basic", &plan, &piece, start - LEAD, end + TAIL, 5000.25);
        assert!(worst.is_some_and(|w| w <= 1e-3), "{name}: {worst:?}");
    }
}

#[test]
fn a_piece_holds_no_words() {
    let bundle = bundle();
    for (name, plan, spans) in chat_plans(&bundle) {
        let (start, end) = spans[0];
        let piece = plan.cut(&bundle.shared.acting, start - LEAD, end + TAIL).unwrap();
        let written = piece.to_json().to_string();
        assert!(!piece.lines().is_empty(), "{name}: the line is kept");
        for line in plan.lines().iter().filter(|l| !l.text.is_empty()) {
            assert!(!written.contains(&line.text), "{name}: a piece holds the words {:?}", line.text);
        }
        for (got, want) in piece.lines().iter().zip(plan.lines().iter().filter(|l| l.t1 >= start - LEAD - plan.origin())) {
            assert_eq!((got.t0, got.t1, &got.chars), (want.t0, want.t1, &want.chars), "{name}: the line keeps its times");
        }
    }
}

#[test]
fn a_piece_is_smaller_than_its_chat() {
    let bundle = bundle();
    let (mut whole, mut pieces, mut count) = (0usize, 0usize, 0usize);
    for (_, plan, spans) in chat_plans(&bundle) {
        let size = plan.to_json().to_string().len();
        for (start, end) in &spans {
            whole += size;
            pieces += plan.cut(&bundle.shared.acting, start - LEAD, end + TAIL).unwrap().to_json().to_string().len();
            count += 1;
        }
    }
    println!("{count} pieces: a message's plan {} bytes whole, {} bytes cut (on average)", whole / count, pieces / count);
    assert!(pieces * 2 < whole, "pieces {pieces} bytes, the plans they were cut from {whole}");
}

#[test]
fn a_piece_is_blended_into_where_the_chat_is() {
    let bundle = bundle();
    let (_, plan, spans) = chat_plans(&bundle).remove(0);
    let (start, end) = spans[1];
    let piece = kept_piece(&bundle, &plan, start - LEAD, end + TAIL);
    let now = end + 20.0;
    let (mut live, mut shown) = (engine(&bundle, "basic"), engine(&bundle, "basic"));
    live.play(Arc::clone(&plan)).unwrap();
    live.seek(now);
    live.play_blended(Arc::new(piece.starting_at(now).unwrap()), 0.2).unwrap();
    shown.play(Arc::clone(&plan)).unwrap();
    for dt in [0.25, 1.0, end + TAIL - start + LEAD - 0.1] {
        live.seek(now + dt);
        shown.seek(start - LEAD + dt);
        let worst = apart(&bundle.shared, &live.controls(), &shown.controls());
        assert!(worst.is_some_and(|w| w <= 1e-3), "{dt} s into the replay: {worst:?}");
    }
}

#[test]
fn a_piece_is_from_a_time_to_a_later_one() {
    let bundle = bundle();
    let (_, plan) = pipeline_plans().remove(0);
    let acting = &bundle.shared.acting;
    for (from, to) in [(2.0, 1.0), (f64::NAN, 1.0), (0.0, f64::INFINITY), (0.0, 3601.0)] {
        assert!(plan.cut(acting, from, to).is_err(), "{from}..{to}");
    }
    assert!(plan.cut(acting, 1.0, 1.0).is_ok());
    assert!(plan.starting_at(f64::NAN).is_err());
}
