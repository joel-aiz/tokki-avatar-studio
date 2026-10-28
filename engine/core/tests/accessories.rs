//! The items' secondary motions (accessory.rs, pipeline/accessories.py): what repeats goes round every period on the
//! clock (the dials' own time, or the app's while a plan plays), what fades fades the layers on its bone, a tail sways
//! on its own item alone, what is done once is done as the avatar starts a line; a bundle made before them is read.
mod common;

use avatar_engine::chat::{Chat, Who};
use avatar_engine::{AvatarEngine, Bundle, EngineError};
use std::collections::BTreeMap;

fn bundle() -> Bundle {
    Bundle::from_files(&common::bundle_files()).unwrap()
}

/// The selection of the `sleeveless` combination (its hat: the octopus's, whose nose sniffs), with `extra` slots set.
fn selection(extra: &[(&str, &str)]) -> BTreeMap<String, String> {
    let combo = common::combo("sleeveless");
    let mut sel: BTreeMap<String, String> = combo["selection"].as_object().unwrap().iter()
        .filter_map(|(k, v)| v.as_str().map(|s| (k.clone(), s.to_string()))).collect();
    for (k, v) in extra {
        sel.insert(k.to_string(), v.to_string());
    }
    sel
}

/// The dials followed for `secs` (in steps of 0.05 s at most, as an app ticks).
fn advance(engine: &mut AvatarEngine, secs: f64) {
    let mut left = secs;
    while left > 1e-9 {
        let step = left.min(0.05);
        engine.tick(step as f32);
        left -= step;
    }
}

fn bone(engine: &AvatarEngine, name: &str) -> [f32; 5] {
    engine.controls().bones.get(name).copied().unwrap_or_else(|| panic!("no {name} in the controls"))
}

fn near(a: [f32; 5], b: [f32; 5], tol: f32) -> bool {
    a.iter().zip(&b).all(|(x, y)| (x - y).abs() <= tol)
}

/// The octopus's nose sniffs on the dials' clock: as the bundle samples it at a frame, again a period (1 s) on, other
/// in between.
#[test]
fn what_repeats_goes_round_every_period() {
    let b = bundle();
    let acc = &b.shared.accessories;
    let sniff = &acc.repeat.bones["acc_sniff"];
    let mut engine = AvatarEngine::new(&b, &selection(&[])).unwrap();
    let at_rest = bone(&engine, "acc_sniff");
    assert!(near(at_rest, sniff[0].map(|v| v as f32), 1e-5));
    advance(&mut engine, 0.2); // frame 6
    let then = bone(&engine, "acc_sniff");
    assert!(near(then, sniff[6].map(|v| v as f32), 1e-3), "{then:?} / {:?}", sniff[6]);
    assert!(!near(then, at_rest, 1e-3), "the nose does not move");
    advance(&mut engine, 1.0);
    assert!(near(bone(&engine, "acc_sniff"), then, 1e-3), "not again a period on");
    // a bone of an item the avatar does not wear is not set
    assert!(!engine.controls().bones.contains_key("acc_flap_L"));
}

/// A water gun's bubbles fade in and out (the opacity of the layers on their bones), and the drawing shows it.
#[test]
fn what_fades_fades_the_layers_on_its_bone() {
    let b = bundle();
    let bubble = &b.shared.accessories.repeat.opacity["acc_bubble_1"];
    let (shown, hidden) = {
        let k = |pick: fn(f64, f64) -> bool| (0..bubble.len()).fold(0, |best, k| if pick(bubble[k], bubble[best]) { k } else { best });
        (k(|a, b| a > b), k(|a, b| a < b))
    };
    assert!(bubble[shown] > 50.0 && bubble[hidden] < 1.0);
    let draw = |frame: usize| {
        let mut engine = AvatarEngine::new(&b, &selection(&[("bddeco", "item024")])).unwrap();
        advance(&mut engine, frame as f64 / 30.0);
        let o = engine.controls().bone_opacity["acc_bubble_1"];
        (o, engine.render(200, 280).to_vec())
    };
    let ((o1, a), (o2, bb)) = (draw(shown), draw(hidden));
    assert!((f64::from(o1) - bubble[shown]).abs() < 2.0 && (f64::from(o2) - bubble[hidden]).abs() < 2.0, "{o1} / {o2}");
    assert_ne!(a, bb, "the bubbles drawn alike shown and hidden");
}

/// A swaying tail sways on its own item's bones; the cat's tail (bones of the same names) does not.
#[test]
fn a_tail_sways_on_its_own_item_alone() {
    let b = bundle();
    let turns = &b.shared.accessories.tail_sway.turns;
    let mut engine = AvatarEngine::new(&b, &selection(&[("bditem", "backitem019")])).unwrap();
    advance(&mut engine, 0.25);
    let c = engine.controls();
    assert_eq!(c.item_bones.len(), 1, "one item sways");
    let own = c.item_bones.values().next().unwrap();
    let between = (turns["tail0"][7] + turns["tail0"][8]) / 2.0; // (0.25 s: frame 7.5)
    assert!((f64::from(own["tail0"][2]) - between).abs() < 1e-3, "{:?} / {between}", own["tail0"]);
    assert!(!c.bones.contains_key("tail0"), "every item's tail turned");
    let cat = AvatarEngine::new(&b, &selection(&[("spitem", "spitem003")])).unwrap();
    assert!(cat.controls().item_bones.is_empty(), "the cat's tail sways");
}

/// An animal hood's ears twitch once as the avatar starts to say a line (not while it listens or waits), and are
/// at rest again before the next.
#[test]
fn what_is_done_once_is_done_as_the_avatar_starts_a_line() {
    let b = bundle();
    let ears = &b.shared.accessories.once.bones["acc_ear_L"];
    let peak = (0..ears.len()).max_by(|&i, &j| ears[i][2].abs().total_cmp(&ears[j][2].abs())).unwrap();
    assert!(ears[peak][2].abs() > 5.0);
    let mut chat = Chat::with(&b, None, true, 7).unwrap();
    chat.say(Who::Me, "안녕! 오늘 뭐 해?", Some(1.0), None).unwrap();
    let (me, other) = chat.plans(1.0).unwrap();
    let sel = selection(&[("headwear", "headwear029")]);
    let (mut mine, mut theirs) = (AvatarEngine::new(&b, &sel).unwrap(), AvatarEngine::new(&b, &sel).unwrap());
    mine.play(me.clone()).unwrap();
    theirs.play(other.clone()).unwrap();
    let start = me.lines().iter().find(|l| l.speaker == "bot").map(|l| l.t0 + me.origin()).expect("my line");
    let ear = |engine: &mut AvatarEngine, at: f64| {
        engine.seek(at);
        bone(engine, "acc_ear_L")[2]
    };
    let rest = ears[0][2] as f32;
    assert!((ear(&mut mine, start - 0.3) - rest).abs() < 1e-4, "the ear moves before the line");
    let at_peak = ear(&mut mine, start + peak as f64 / 30.0);
    assert!((f64::from(at_peak) - ears[peak][2]).abs() < 0.05, "{at_peak} / {}", ears[peak][2]);
    assert!((ear(&mut mine, start + 2.5) - rest).abs() < 1e-4, "the ear still moves after the twitch");
    assert!((ear(&mut theirs, start + peak as f64 / 30.0) - rest).abs() < 1e-4, "the one listening twitches");
}

/// A bundle made before the secondary motions (no "accessories") is read and drawn; one whose period does not hold
/// is refused.
#[test]
fn a_bundle_without_them_is_read_and_a_broken_one_refused() {
    let mut files = common::bundle_files();
    let mut shared: serde_json::Value = serde_json::from_slice(&files["shared.json"]).unwrap();
    let saved = shared["accessories"].clone();
    shared.as_object_mut().unwrap().remove("accessories");
    files.insert("shared.json".into(), serde_json::to_vec(&shared).unwrap());
    let old = Bundle::from_files(&files).unwrap();
    let mut engine = AvatarEngine::new(&old, &selection(&[])).unwrap();
    advance(&mut engine, 0.2);
    assert!(!engine.controls().bones.contains_key("acc_sniff"));
    assert!(!engine.render(100, 140).is_empty());
    let mut broken = saved;
    broken["loop"]["frames"] = serde_json::json!(5);
    shared["accessories"] = broken;
    files.insert("shared.json".into(), serde_json::to_vec(&shared).unwrap());
    assert!(matches!(Bundle::from_files(&files), Err(EngineError::Format(m)) if m.contains("accessories")));
}
