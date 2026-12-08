//! The fixed motions played whole (AvatarEngine::play_motion): the clip of the avatar's motion type a frame at a
//! time, blended from and to a plan, at rest after its end.
mod common;

use avatar_engine::performance::Performance;
use avatar_engine::{AvatarEngine, Bundle, Controls, EngineError, MotionClip};
use std::sync::Arc;

fn bundle() -> Bundle { Bundle::from_files(&common::bundle_files()).unwrap() }

fn engine(bundle: &Bundle, extra: &[(&str, &str)]) -> AvatarEngine {
    let mut selection = common::selection(&common::combo("basic"));
    for (slot, item) in extra {
        selection.insert(slot.to_string(), item.to_string());
    }
    AvatarEngine::new(bundle, &selection).unwrap()
}

fn plan(sample: &str) -> Arc<Performance> {
    let path = common::out_dir().join(format!("performances/{sample}__me.json"));
    Arc::new(Performance::from_json(&std::fs::read(path).unwrap()).unwrap())
}

fn clip<'a>(bundle: &'a Bundle, name: &str, motion_type: &str) -> &'a MotionClip {
    let m = bundle.motion(name).unwrap();
    &m.clips[m.types[motion_type]]
}

/// The clip's bones and opacities at frame k against the controls (the items' secondary motions, acc_*, left out).
fn assert_frame(c: &Controls, clip: &MotionClip, k: f64, label: &str) {
    let at = |v: &[f64]| {
        let (i, u) = (k.floor() as usize, k - k.floor());
        let j = (i + 1).min(v.len() - 1);
        v[i] + (v[j] - v[i]) * u
    };
    for (b, v) in &clip.bones {
        let got = c.bones.get(b).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
        for n in 0..5 {
            let want = at(&v.iter().map(|x| x[n]).collect::<Vec<_>>());
            assert!((f64::from(got[n]) - want).abs() < 1e-4, "{label} frame {k} bone {b}[{n}]: {} want {want}", got[n]);
        }
    }
    for (p, v) in &clip.opacity {
        let got = f64::from(c.opacity.get(p).copied().unwrap_or(f32::NAN));
        assert!((got - at(v)).abs() < 1e-3, "{label} frame {k} opacity {p}: {got} want {}", at(v));
    }
}

/// Two controls the same, but for the items' secondary motions.
fn assert_same(a: &Controls, b: &Controls, label: &str) {
    for (name, v) in a.bones.iter().filter(|(n, _)| !n.starts_with("acc_")) {
        let w = b.bones.get(name).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
        assert!(v.iter().zip(w).all(|(x, y)| (x - y).abs() < 1e-4), "{label} bone {name}: {v:?} vs {w:?}");
    }
    for (name, v) in &a.opacity {
        let w = b.opacity.get(name).copied().unwrap_or(f32::NAN);
        assert!((v - w).abs() < 1e-3, "{label} opacity {name}: {v} vs {w}");
    }
}

#[test]
fn a_motion_plays_its_clip_frame_by_frame() {
    let b = bundle();
    assert_eq!(common::combo("basic")["motionType"], "human");
    let mut e = engine(&b, &[]);
    e.play_motion("smile", 0.0, 0.0).unwrap();
    let last = (b.motion("smile").unwrap().frames - 1) as f64;
    for k in [0.0, 10.0, last] {
        e.seek(k / 30.0);
        assert_frame(&e.controls(), clip(&b, "smile", "human"), k, "smile");
    }
}

#[test]
fn between_frames_a_motion_is_the_straight_line_between_them() {
    let b = bundle();
    let mut e = engine(&b, &[]);
    e.play_motion("smile", 0.0, 0.0).unwrap();
    e.seek(10.5 / 30.0);
    assert_frame(&e.controls(), clip(&b, "smile", "human"), 10.5, "smile");
}

#[test]
fn a_cat_suit_plays_the_cat_clip() {
    let b = bundle();
    let angry = b.motion("angry").unwrap();
    assert_ne!(angry.types["cat"], angry.types["human"]); // (else this tells nothing)
    let mut e = engine(&b, &[("spitem", "spitem003")]);
    e.play_motion("angry", 0.0, 0.0).unwrap();
    for k in [0.0, 20.0, 40.0] {
        e.seek(k / 30.0);
        assert_frame(&e.controls(), clip(&b, "angry", "cat"), k, "angry/cat");
    }
}

#[test]
fn an_unknown_motion_is_refused_and_what_played_goes_on() {
    let b = bundle();
    let mut e = engine(&b, &[]);
    let p = plan("greeting");
    let t = p.origin() + 1.0;
    e.play(p).unwrap();
    e.seek(t);
    let before = e.controls();
    assert!(matches!(e.play_motion("nope", t, 0.0), Err(EngineError::Input(_))));
    assert!(e.playing());
    assert_same(&before, &e.controls(), "after the refusal");
}

#[test]
fn a_motion_ends_at_rest_and_stops_playing() {
    let b = bundle();
    let mut e = engine(&b, &[]);
    e.play_motion("smile", 2.0, 0.0).unwrap();
    let length = e.motion_duration("smile").unwrap();
    let last = (b.motion("smile").unwrap().frames - 1) as f64;
    assert!((length - last / 30.0).abs() < 1e-9);
    e.seek(2.0 + length / 2.0);
    assert!(e.playing());
    e.seek(2.0 + length + 1.0);
    assert!(!e.playing());
    assert_frame(&e.controls(), clip(&b, "smile", "human"), last, "after the end");
    e.seek(1.0);
    assert_frame(&e.controls(), clip(&b, "smile", "human"), 0.0, "before the start");
}

#[test]
fn a_motion_taken_up_from_a_plan_blends_from_what_is_shown() {
    let b = bundle();
    let mut e = engine(&b, &[]);
    let p = plan("greeting");
    let t = p.origin() + 1.0;
    e.play(p).unwrap();
    e.seek(t);
    let before = e.controls();
    e.play_motion("cry", t, 0.5).unwrap();
    e.seek(t);
    assert_same(&before, &e.controls(), "the moment of the swap");
    e.seek(t + 0.5);
    assert_frame(&e.controls(), clip(&b, "cry", "human"), 15.0, "the blend over");
}

#[test]
fn a_plan_taken_up_from_a_motion_blends_from_the_motion() {
    let b = bundle();
    let mut e = engine(&b, &[]);
    let p = plan("greeting");
    let t = p.origin() + 0.5;
    e.play_motion("cry", p.origin(), 0.0).unwrap();
    e.seek(t);
    let before = e.controls();
    e.play_blended(Arc::clone(&p), 0.4).unwrap();
    e.seek(t);
    assert_same(&before, &e.controls(), "the moment of the swap");
    e.seek(t + 0.4);
    let mut alone = engine(&b, &[]);
    alone.play(p).unwrap();
    alone.seek(t + 0.4);
    assert_same(&alone.controls(), &e.controls(), "the blend over");
}

#[test]
fn a_blend_out_of_range_is_refused() {
    let b = bundle();
    let mut e = engine(&b, &[]);
    for blend in [-1.0, 11.0, f64::NAN] {
        assert!(matches!(e.play_motion("smile", 0.0, blend), Err(EngineError::Input(_))), "{blend}");
    }
    assert!(matches!(e.play_motion("smile", f64::NAN, 0.0), Err(EngineError::Input(_))));
    assert!(!e.playing());
}

#[test]
fn a_format_3_engine_has_no_motions() {
    let mut files = common::bundle_files();
    let mut m: serde_json::Value = serde_json::from_slice(&files["manifest.json"]).unwrap();
    m["formatVersion"] = 3.into();
    m.as_object_mut().unwrap().remove("motions");
    files.insert("manifest.json".into(), serde_json::to_vec(&m).unwrap());
    files.retain(|name, _| !name.starts_with("motions/"));
    let b = Bundle::from_files(&files).unwrap();
    let mut e = engine(&b, &[]);
    assert!(e.motion_names().is_empty());
    assert!(e.play_motion("smile", 0.0, 0.0).is_err());
}

#[test]
fn the_engine_lists_the_bundles_motions() {
    let b = bundle();
    let e = engine(&b, &[]);
    assert_eq!(e.motion_names(), ["angry", "cry", "smile"]);
    assert_eq!(e.motion_duration("nope"), None);
}
