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

/// The pipeline's frames of a motion for a motion type (motions/<name>__<type>.frames.json: a bone at rest, a shape
/// at 0 and a tint at 0 left out; every opacity written), made from the motion's tracks, not from the clip.
fn reference(name: &str, motion_type: &str) -> Vec<serde_json::Value> {
    let path = common::out_dir().join(format!("motions/{name}__{motion_type}.frames.json"));
    let v: serde_json::Value = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
    assert_eq!(v["fps"], 30);
    v["frames"].as_array().unwrap().clone()
}

#[test]
fn every_frame_of_the_motions_is_the_pipelines() {
    let b = bundle();
    let (mut values, mut worst, mut at) = (0usize, 0.0f64, String::new());
    for (extra, motion_type) in [(vec![], "human"), (vec![("spitem", "spitem003")], "cat")] {
        let mut e = engine(&b, &extra);
        for name in b.motion_names() {
            let name = name.as_str();
            e.play_motion(name, 0.0, 0.0).unwrap();
            for (k, want) in reference(name, motion_type).iter().enumerate() {
                e.seek(k as f64 / 30.0);
                let c = e.controls();
                let label = format!("{name}/{motion_type} frame {k}");
                let mut check = |what: String, got: f64, want: f64| {
                    let d = (got - want).abs();
                    assert!(d < 1e-4, "{label} {what}: {got} want {want}");
                    values += 1;
                    if d > worst {
                        worst = d;
                        at = format!("{label} {what}");
                    }
                };
                let want_bones = want["bones"].as_object().unwrap();
                for (bone, v) in c.bones.iter().filter(|(n, _)| !n.starts_with("acc_")) {
                    let w = want_bones.get(bone).map_or([0.0, 0.0, 0.0, 1.0, 1.0], |w| std::array::from_fn(|n| w[n].as_f64().unwrap()));
                    for n in 0..5 {
                        check(format!("bone {bone}[{n}]"), f64::from(v[n]), w[n]);
                    }
                }
                for bone in want_bones.keys() {
                    assert!(c.bones.contains_key(bone), "{label}: bone {bone} not moved");
                }
                for (part, w) in want["opacity"].as_object().unwrap() {
                    check(format!("opacity {part}"), f64::from(c.opacity.get(part).copied().unwrap_or(f32::NAN)), w.as_f64().unwrap());
                }
                for (part, targets) in want["morphs"].as_object().unwrap() {
                    for (t, w) in targets.as_object().unwrap() {
                        let got = c.morphs.get(part).and_then(|m| m.get(t)).copied().unwrap_or(0.0);
                        check(format!("morph {part}.{t}"), f64::from(got), w.as_f64().unwrap());
                    }
                }
                for (role, w) in want["tints"].as_object().unwrap() {
                    let got = c.tints.get(role).map_or(0.0, |(_, a)| *a);
                    check(format!("tint {role}"), f64::from(got), w[1].as_f64().unwrap());
                }
            }
        }
    }
    println!("{values} values: worst {worst:.6} at {at}");
    assert!(values > 1000, "only {values} values compared");
}

/// Every motion type's clip in the bundle (the engine plays the one of the avatar's type) against the pipeline's
/// frames of that type: the types no test avatar has (tub, animal, suit, legfix) are checked here.
#[test]
fn every_clip_of_every_motion_type_is_the_pipelines() {
    let b = bundle();
    let mut values = 0usize;
    for name in b.motion_names() {
        let m = b.motion(&name).unwrap();
        for (motion_type, &i) in &m.types {
            let clip = &m.clips[i];
            for (k, want) in reference(&name, motion_type).iter().enumerate() {
                let label = format!("{name}/{motion_type} frame {k}");
                let want_bones = want["bones"].as_object().unwrap();
                for (bone, v) in &clip.bones {
                    let w = want_bones.get(bone).map_or([0.0, 0.0, 0.0, 1.0, 1.0], |w| std::array::from_fn(|n| w[n].as_f64().unwrap()));
                    for n in 0..5 {
                        assert!((v[k][n] - w[n]).abs() < 1e-4, "{label} bone {bone}[{n}]: {} want {}", v[k][n], w[n]);
                        values += 1;
                    }
                }
                for bone in want_bones.keys() {
                    assert!(clip.bones.contains_key(bone), "{label}: bone {bone} not in the clip");
                }
                for (part, w) in want["opacity"].as_object().unwrap() {
                    let got = clip.opacity.get(part).map_or(f64::NAN, |v| v[k]);
                    assert!((got - w.as_f64().unwrap()).abs() < 1e-4, "{label} opacity {part}: {got} want {w}");
                    values += 1;
                }
                for (part, targets) in want["morphs"].as_object().unwrap() {
                    for (t, w) in targets.as_object().unwrap() {
                        let got = clip.morphs.get(part).and_then(|m| m.get(t)).map_or(0.0, |v| v[k]);
                        assert!((got - w.as_f64().unwrap()).abs() < 1e-4, "{label} morph {part}.{t}: {got} want {w}");
                        values += 1;
                    }
                }
                for (role, w) in want["tints"].as_object().unwrap() {
                    let got = clip.tints.get(role).map_or(0.0, |(_, v)| v[k]);
                    assert!((got - w[1].as_f64().unwrap()).abs() < 1e-4, "{label} tint {role}: {got} want {w}");
                    values += 1;
                }
            }
        }
    }
    println!("{values} values of every motion type");
    assert!(values > 100_000, "only {values} values compared");
}

#[test]
fn the_engine_lists_the_bundles_motions() {
    let b = bundle();
    let e = engine(&b, &[]);
    let manifest: serde_json::Value = serde_json::from_slice(&common::bundle_files()["manifest.json"]).unwrap();
    let mut listed: Vec<String> = manifest["motions"].as_object().unwrap().keys().cloned().collect();
    listed.sort();
    assert_eq!(e.motion_names(), listed);
    assert_eq!(listed.len(), 37);
    assert_eq!(e.motion_duration("nope"), None);
}

/// The face items' index in a test combination (the pipeline's assembly: the engine's is the same, acting_render) and
/// whether it covers the eyes (the bundle's manifest).
fn face_items(combo_id: &str) -> Vec<(usize, bool)> {
    let combo = common::combo(combo_id);
    let manifest: serde_json::Value = serde_json::from_slice(&common::bundle_files()["manifest.json"]).unwrap();
    combo["package"]["items"].as_array().unwrap().iter().enumerate()
        .filter(|(_, it)| it["slot"] == "faceitem")
        .map(|(i, it)| (i, manifest["items"][format!("faceitem/{}", it["item"].as_str().unwrap())]["coversEyes"].as_bool().unwrap()))
        .collect()
}

fn combo_engine(b: &Bundle, combo_id: &str) -> AvatarEngine {
    AvatarEngine::new(b, &common::selection(&common::combo(combo_id))).unwrap()
}

fn fade_of(name: &str) -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(common::out_dir().join(format!("motions/{name}.fade.json"))).unwrap()).unwrap()
}

#[test]
fn the_face_items_fade_as_the_pipeline_says() {
    let b = bundle();
    let mut values = 0usize;
    for combo_id in ["mask", "gloves"] {
        let faces = face_items(combo_id);
        assert_eq!(faces.len(), 1, "{combo_id}");
        let (index, covers) = faces[0];
        assert_eq!(covers, combo_id == "mask");
        let mut e = combo_engine(&b, combo_id);
        for name in b.motion_names() {
            let fade = fade_of(&name);
            let want = &fade[if covers { "eyeCover" } else { "faceItem" }];
            e.play_motion(&name, 0.0, 0.0).unwrap();
            for k in 0..b.motion(&name).unwrap().frames {
                e.seek(k as f64 / 30.0);
                let c = e.controls();
                match want.as_array() {
                    None => assert!(c.item_opacity.is_empty(), "{combo_id} {name} frame {k}: {:?}", c.item_opacity),
                    Some(v) => {
                        assert_eq!(c.item_opacity.keys().copied().collect::<Vec<_>>(), [index], "{combo_id} {name} frame {k}");
                        let (got, w) = (f64::from(c.item_opacity[&index]), v[k].as_f64().unwrap());
                        assert!((got - w).abs() < 1e-4, "{combo_id} {name} frame {k}: {got} want {w}");
                        values += 1;
                    }
                }
            }
        }
    }
    assert!(values > 2000, "only {values} values");
}

#[test]
fn the_face_items_do_not_fade_while_acting() {
    let b = bundle();
    let mut e = combo_engine(&b, "mask");
    let p = plan("greeting");
    e.play(p.clone()).unwrap();
    for k in 0..(p.duration() * 30.0) as usize {
        e.seek(p.origin() + k as f64 / 30.0);
        assert!(e.controls().item_opacity.is_empty(), "frame {k}");
    }
}

#[test]
fn the_fade_blends_back_into_acting() {
    let b = bundle();
    let mut e = combo_engine(&b, "mask");
    let index = face_items("mask")[0].0;
    let smile = b.motion("smile").unwrap();
    let [on, off] = smile.face_span.unwrap();
    let middle = ((on + off) / 2.0).floor() / 30.0;
    e.play_motion("smile", 0.0, 0.0).unwrap();
    e.seek(middle);
    let low = e.controls().item_opacity[&index];
    assert!(low < 50.0, "{low}");
    e.play_blended(plan("greeting"), 0.5).unwrap();
    let mut last = low;
    for k in 1..=15 {
        e.seek(middle + k as f64 / 30.0);
        let v = e.controls().item_opacity.get(&index).copied().unwrap_or(100.0);
        assert!(v >= last - 1e-4 && v - last <= 90.0 / 15.0 + 1e-3, "blend frame {k}: {last} -> {v}");
        last = v;
    }
    assert!((last - 100.0).abs() < 1e-3, "{last}");
}
