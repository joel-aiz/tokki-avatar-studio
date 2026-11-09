mod common;

use avatar_engine::performance::{clamp_time, Performance};
use avatar_engine::{Bundle, EngineError};
use std::collections::BTreeMap;

const SAMPLES: [&str; 8] = ["greeting", "celebrate", "worry", "tease", "short", "effects", "boundary", "bitter"];

fn plan(sample: &str, who: &str) -> Performance {
    let path = common::out_dir().join(format!("performances/{sample}__{who}.json"));
    Performance::from_json(&std::fs::read(path).unwrap()).unwrap()
}

fn acting() -> avatar_engine::ActingData {
    Bundle::from_files(&common::bundle_files()).unwrap().shared.acting.clone()
}

#[test]
fn every_frames_pose_is_the_actors() {
    let acting = acting();
    let (mut frames, mut values, mut worst, mut at) = (0, 0, 0.0f64, String::new());
    for sample in SAMPLES {
        for who in ["me", "other"] {
            let perf = plan(sample, who);
            let path = common::out_dir().join(format!("acting/{sample}__{who}.poses.json"));
            let want: serde_json::Value = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
            let fps = want["fps"].as_f64().unwrap();
            for (k, pose) in want["poses"].as_array().unwrap().iter().enumerate() {
                let want: BTreeMap<String, f64> = pose.as_object().unwrap().iter().map(|(c, v)| (c.clone(), v.as_f64().unwrap())).collect();
                let got = perf.pose(&acting, k as f64 / fps);
                for ch in want.keys().chain(got.keys()) {
                    let (g, w) = (got.get(ch).copied().unwrap_or(0.0), want.get(ch).copied().unwrap_or(0.0));
                    let d = (g - w).abs();
                    assert!(d < 1e-4, "{sample}/{who} frame {k} {ch}: {g} want {w}");
                    if d > worst {
                        worst = d;
                        at = format!("{sample}/{who} frame {k} {ch}");
                    }
                    values += 1;
                }
                frames += 1;
            }
        }
    }
    assert!(frames > 500 && values > 1000);
    println!("frames {frames}, channel values {values}, largest difference {worst:e} ({at})");
}

#[test]
fn the_line_being_said_is_told() {
    let perf = plan("greeting", "me");
    let lines = perf.lines();
    assert!(lines.len() >= 2);
    for (i, l) in lines.iter().enumerate() {
        let before = perf.said(l.t0 - 1e-6);
        match i.checked_sub(1) {
            Some(p) if lines[p].t1 > l.t0 - 1e-6 => assert_eq!(before.map(|b| b.0), Some(p)),
            _ => assert!(before.map_or(true, |b| b.0 < i)),
        }
        let at = perf.said(l.t0).unwrap();
        assert_eq!(at.0, i);
        let mut last = 0;
        let mut t = l.t0;
        while t < l.t1 {
            let (n, c) = perf.said(t).unwrap();
            assert_eq!(n, i);
            assert!(c >= last, "characters said shrank at {t}");
            last = c;
            t += 0.01;
        }
        assert!(last > 0);
    }
    let last = lines.last().unwrap();
    assert!(perf.said(last.t1 + 0.001).is_none());
    assert!(perf.said(-1.0).is_none());
}

#[test]
fn a_plan_of_nothing_rests() {
    let perf = Performance::from_json(br#"{"formatVersion": 1, "duration": 0, "layers": {}}"#).unwrap();
    let acting = acting();
    assert!(perf.pose(&acting, 0.0).values().all(|v| *v == 0.0));
    assert!(perf.said(0.0).is_none());
    assert_eq!(perf.duration(), 0.0);
}

#[test]
fn a_broken_plan_is_refused() {
    assert!(matches!(Performance::from_json(b"{not json"), Err(EngineError::Performance(_))));
    assert!(matches!(Performance::from_json(b""), Err(EngineError::Performance(_))));
    assert!(matches!(
        Performance::from_json(br#"{"formatVersion": 2, "duration": 1, "layers": {}}"#),
        Err(EngineError::UnsupportedPerformance(2))
    ));
    assert!(matches!(
        Performance::from_json(br#"{"formatVersion": 1, "duration": "long", "layers": {}}"#),
        Err(EngineError::Performance(_))
    ));
    assert!(matches!(
        Performance::from_json(br#"{"formatVersion": 1, "duration": -1, "layers": {}}"#),
        Err(EngineError::Performance(_))
    ));
    assert!(matches!(
        Performance::from_json(br#"{"formatVersion": 1, "duration": 1, "layers": {"gaze": {"keys": {"gaze_x": [[0, "a"]]}}}}"#),
        Err(EngineError::Performance(_))
    ));
}

#[test]
fn any_bytes_are_read_or_refused_without_a_panic() {
    for bytes in [&b"null"[..], b"[]", b"{}", b"\xff\xfe", br#"{"formatVersion":1,"duration":1e999,"layers":{}}"#,
                  br#"{"formatVersion":1,"duration":1,"layers":{"a":{"keys":{"x":[[0]]}}}}"#,
                  br#"{"formatVersion":1,"duration":1,"layers":{},"alive":[{"channel":"a","amplitude":1,"periods":[],"phases":[],"lifted":false}]}"#] {
        let r = Performance::from_json(bytes);
        if let Ok(p) = r {
            let _ = p.pose(&acting(), 0.5);
        }
    }
}

#[test]
fn the_time_is_kept_inside_the_plan() {
    assert_eq!(clamp_time(f64::NAN, 3.0), 0.0);
    assert_eq!(clamp_time(-1.0, 3.0), 0.0);
    assert_eq!(clamp_time(5.0, 3.0), 3.0);
    assert_eq!(clamp_time(1.5, 3.0), 1.5);
}

fn shared_with(edit: impl Fn(&mut serde_json::Value)) -> Result<Bundle, EngineError> {
    let mut files = common::bundle_files();
    let mut shared: serde_json::Value = serde_json::from_slice(&files["shared.json"]).unwrap();
    edit(&mut shared);
    files.insert("shared.json".into(), serde_json::to_vec(&shared).unwrap());
    Bundle::from_files(&files)
}

#[test]
fn acting_data_a_bundle_lacks_or_breaks_is_a_format_error() {
    assert!(matches!(shared_with(|s| { s.as_object_mut().unwrap().remove("acting"); }), Err(EngineError::Format(_))));
    let short = |s: &mut serde_json::Value| {
        let a = &mut s["acting"]["gestures"];
        let g = a.as_object_mut().unwrap().values_mut().next().unwrap();
        let bones = g["clips"][0]["bones"].as_object_mut().unwrap();
        bones.values_mut().next().unwrap().as_array_mut().unwrap().pop();
    };
    assert!(matches!(shared_with(short), Err(EngineError::Format(_))));
    let index = |s: &mut serde_json::Value| {
        let g = s["acting"]["gestures"].as_object_mut().unwrap().values_mut().next().unwrap();
        g["types"].as_object_mut().unwrap().insert("human".into(), 99.into());
    };
    assert!(matches!(shared_with(index), Err(EngineError::Format(_))));
    let five = |s: &mut serde_json::Value| {
        let g = s["acting"]["gestures"].as_object_mut().unwrap().values_mut().next().unwrap();
        g["clips"][0]["bones"].as_object_mut().unwrap().values_mut().next().unwrap()[0].as_array_mut().unwrap().pop();
    };
    assert!(matches!(shared_with(five), Err(EngineError::Format(_))));
    assert!(shared_with(|_| {}).is_ok());
}

// ---------------------------------------------------------------- the performance played (body.rs, engine.rs)
use avatar_engine::body::{controls_at, Breath};
use avatar_engine::AvatarEngine;
use std::sync::Arc;

fn breath(perf: &Performance, fps: f64) -> Breath {
    Breath::new(perf.body(), perf.duration(), fps)
}

#[test]
fn every_frame_is_the_baked_motions() {
    let shared = Bundle::from_files(&common::bundle_files()).unwrap().shared;
    let fps = shared.acting.fps;
    let started = std::time::Instant::now();
    let mut per_type: BTreeMap<String, usize> = BTreeMap::new();
    let mut files = 0;
    let mut expected: Vec<(&str, &str, &str)> = Vec::new();
    for sample in SAMPLES {
        let types: &[&str] = match sample {
            "greeting" | "celebrate" => &["human", "tub", "suit", "legfix", "cat", "animal"],
            "effects" => &["human", "tub", "suit"],
            _ => &["human"],
        };
        for who in ["me", "other"] {
            for t in types {
                expected.push((sample, who, t));
            }
        }
    }
    assert_eq!(expected.len(), 40);
    for (sample, who, motion_type) in expected {
        let path = common::out_dir().join(format!("acting/{sample}__{who}__{motion_type}.frames.json"));
        assert!(path.exists(), "missing reference {}", path.display());
        let perf = plan(sample, who);
        let want: serde_json::Value = serde_json::from_slice(&std::fs::read(&path).unwrap()).unwrap();
        let b = breath(&perf, fps);
        let n = (perf.duration() * fps).round_ties_even() as usize + 1;
        assert_eq!(want["frames"].as_array().unwrap().len(), n, "{sample}/{who}/{motion_type} frame count");
        // parts an effect shapes: their shapes are compared only while the reference shows them
        let morphed: Vec<&String> = perf.effects().iter().flat_map(|e| shared.acting.effects[&e.name].morphs.keys()).collect();
        for (k, frame) in want["frames"].as_array().unwrap().iter().enumerate() {
            let got = controls_at(&shared, &perf, &b, k as f64 / fps, motion_type, &BTreeMap::new())
                .unwrap_or_else(|e| panic!("{sample}/{who}/{motion_type} frame {k}: {e}"));
            let mut want = frame.clone();
            if let Some(morphs) = want.get_mut("morphs").and_then(|m| m.as_object_mut()) {
                for part in &morphed {
                    let shown = frame["opacity"].get(part.as_str()).and_then(|o| o.as_f64()).unwrap_or(0.0);
                    if shown == 0.0 {
                        morphs.remove(part.as_str());
                    }
                }
            }
            let mut got = got;
            for part in &morphed {
                if frame["opacity"].get(part.as_str()).and_then(|o| o.as_f64()).unwrap_or(0.0) == 0.0 {
                    got.morphs.remove(part.as_str());
                }
            }
            common::assert_controls(&got, &want, &shared.face.visible_at_rest, &format!("{sample}/{who}/{motion_type} frame {k}"));
            *per_type.entry(motion_type.to_string()).or_default() += 1;
        }
        files += 1;
    }
    assert!(files == 40 && per_type.len() == 6, "{files} files, types {:?}", per_type.keys());
    println!("frames compared {}: {per_type:?} in {} files, {:.1} s", per_type.values().sum::<usize>(), files, started.elapsed().as_secs_f64());
}

fn bones_of(c: &avatar_engine::Controls) -> BTreeMap<String, [f32; 5]> {
    c.bones.iter().map(|(k, v)| (k.clone(), *v)).collect()
}

#[test]
fn between_frames_nothing_jumps() {
    let shared = Bundle::from_files(&common::bundle_files()).unwrap().shared;
    let fps = shared.acting.fps;
    let perf = plan("greeting", "me");
    let b = breath(&perf, fps);
    let frames = (perf.duration() * fps).round() as usize + 1;
    // the body's own part at t: the plan's bones less (turns, moves) or over (sizes) the face's at that time, which flows
    // through its own keys (a blink between two frames is the face's, not a jump of the body)
    let body_at = |t: f64| -> BTreeMap<String, [f32; 5]> {
        let got = controls_at(&shared, &perf, &b, t, "human", &BTreeMap::new()).unwrap();
        let face = avatar_engine::face::controls(&shared.face, &perf.pose(&shared.acting, t)).unwrap();
        let mut out = BTreeMap::new();
        for (bone, g) in &got.bones {
            let f = face.bones.get(bone).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
            let ratio = |g: f32, f: f32| if f.abs() > 0.2 { g / f } else { 1.0 };
            out.insert(bone.clone(), [g[0] - f[0], g[1] - f[1], g[2] - f[2], ratio(g[3], f[3]), ratio(g[4], f[4])]);
        }
        out
    };
    let samples: Vec<BTreeMap<String, [f32; 5]>> = (0..frames).map(|k| body_at(k as f64 / fps)).collect();
    let rest = [0.0, 0.0, 0.0, 1.0, 1.0];
    let mut checked = 0;
    for k in 0..frames - 1 {
        let mid = body_at((k as f64 + 0.5) / fps);
        for (bone, m) in &mid {
            let value = |f: usize, j: usize| samples[f].get(bone).unwrap_or(&rest)[j];
            for j in 0..5 {
                let (x, y) = (value(k, j), value(k + 1, j));
                let (lo, hi) = (x.min(y), x.max(y));
                let slack = (y - x).abs() * 0.5 + 1e-3;
                assert!(m[j] >= lo - slack && m[j] <= hi + slack, "frame {k} bone {bone}[{j}]: {} outside {lo}..{hi}", m[j]);
                checked += 1;
            }
        }
    }
    println!("between-frame values checked {checked}");
    assert!(checked > 1000);
}

fn engine_for(id: &str) -> AvatarEngine {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    AvatarEngine::new(&bundle, &common::selection(&common::combo(id))).unwrap()
}

fn all_finite(c: &avatar_engine::Controls) -> bool {
    c.bones.values().all(|b| b.iter().all(|v| v.is_finite()))
        && c.morphs.values().all(|m| m.values().all(|v| v.is_finite()))
        && c.opacity.values().all(|v| v.is_finite())
        && c.tints.values().all(|(_, v)| v.is_finite())
}

#[test]
fn any_time_is_drawn() {
    let mut engine = engine_for("basic");
    engine.play(Arc::new(plan("effects", "me"))).unwrap();
    for t in [-5.0, 1e9, f64::NAN, f64::INFINITY, f64::NEG_INFINITY, 0.0, 1.234, 7.5, 13.5, 14.2, 15.0] {
        engine.seek(t);
        assert!(all_finite(&engine.controls()), "controls at {t}");
        assert_eq!(engine.render(545, 763).len(), 545 * 763 * 4, "render at {t}");
    }
}

#[test]
fn a_plan_naming_what_the_bundle_lacks_is_refused() {
    let mut engine = engine_for("basic");
    let good = Arc::new(plan("greeting", "me"));
    engine.play(good.clone()).unwrap();
    engine.seek(1.0);
    let before = bones_of(&engine.controls());
    let mut json: serde_json::Value =
        serde_json::from_slice(&std::fs::read(common::out_dir().join("performances/greeting__me.json")).unwrap()).unwrap();
    json["gestures"] = serde_json::json!([{"start": 0.5, "name": "nope", "size": 1.0}]);
    let bad = Performance::from_json(&serde_json::to_vec(&json).unwrap()).unwrap();
    assert!(matches!(engine.play(Arc::new(bad)), Err(EngineError::UnknownClip(n)) if n == "nope"));
    assert!(engine.playing());
    assert_eq!(bones_of(&engine.controls()), before, "the plan that was playing is kept, at its time");
    for (key, value, want) in [("marks", serde_json::json!([{"start": 0.5, "name": "nope"}]), "mark"),
                               ("effects", serde_json::json!([{"start": 0.5, "end": 1.5, "name": "nope"}]), "effect")] {
        let mut json = json.clone();
        json["gestures"] = serde_json::json!([]);
        json[key] = value;
        let bad = Performance::from_json(&serde_json::to_vec(&json).unwrap()).unwrap();
        assert!(matches!(engine.play(Arc::new(bad)), Err(EngineError::UnknownClip(_))), "{want}");
    }
    let mut json2 = json.clone();
    json2["gestures"] = serde_json::json!([]);
    json2["layers"]["gaze"]["keys"]["no_such_channel"] = serde_json::json!([[0.0, 1.0]]);
    let bad = Performance::from_json(&serde_json::to_vec(&json2).unwrap()).unwrap();
    assert!(matches!(engine.play(Arc::new(bad)), Err(EngineError::UnknownChannel(_))));
    assert!(engine.playing());
}

#[test]
fn stopping_rests_and_the_dials_work_again() {
    let mut engine = engine_for("basic");
    let fresh = engine_for("basic");
    engine.play(Arc::new(plan("greeting", "me"))).unwrap();
    assert!(engine.playing());
    engine.seek(1.5);
    assert_ne!(bones_of(&engine.controls()), bones_of(&fresh.controls()));
    engine.stop();
    assert!(!engine.playing());
    assert_eq!(bones_of(&engine.controls()), bones_of(&fresh.controls()));
    assert_eq!(sorted(&engine.controls().opacity), sorted(&fresh.controls().opacity));
    assert_eq!(format!("{:?}", engine.controls().tints.iter().collect::<BTreeMap<_, _>>()),
               format!("{:?}", fresh.controls().tints.iter().collect::<BTreeMap<_, _>>()));
    let mut other = engine_for("basic");
    for e in [&mut engine, &mut other] {
        e.set_channel("smile", 1.0).unwrap();
        e.snap();
    }
    let (a, b) = (engine.controls(), other.controls());
    assert_eq!(bones_of(&a), bones_of(&b));
    assert_eq!(sorted(&a.opacity), sorted(&b.opacity));
    assert_eq!(format!("{:?}", a.tints.iter().collect::<BTreeMap<_, _>>()), format!("{:?}", b.tints.iter().collect::<BTreeMap<_, _>>()));
    assert_eq!(format!("{:?}", a.morphs.iter().collect::<BTreeMap<_, _>>()), format!("{:?}", b.morphs.iter().collect::<BTreeMap<_, _>>()));
}

#[test]
fn a_dial_turned_while_playing_adds_to_the_plan() {
    let mut engine = engine_for("basic");
    engine.play(Arc::new(plan("greeting", "me"))).unwrap();
    engine.seek(0.0);
    let rest = engine.controls().bones.get("pupils").copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
    engine.set_look(0.5, 0.0, 0.0);
    engine.snap();
    let moved = engine.controls().bones.get("pupils").copied().unwrap();
    let gaze = Bundle::from_files(&common::bundle_files()).unwrap().shared.face.gaze[0] as f32;
    assert!(gaze.abs() > 0.0);
    assert!((moved[0] - rest[0] - gaze * 0.5).abs() < 1e-3, "pupils x {} -> {} (gaze {gaze})", rest[0], moved[0]);
}

#[test]
fn a_time_outside_the_plan_gives_the_nearest_moment_and_finite_values() {
    let acting = acting();
    let perf = plan("greeting", "me");
    let d = perf.duration();
    // (the pose may be asked up to one frame past the end: the actor's last frame can lie there)
    let end = d + 1.0 / acting.fps;
    for (t, same) in [(f64::NAN, 0.0), (-1.0, 0.0), (1e9, end), (f64::INFINITY, end), (f64::NEG_INFINITY, 0.0)] {
        let got = perf.pose(&acting, t);
        assert!(got.values().all(|v| v.is_finite()), "t {t}");
        assert_eq!(got, perf.pose(&acting, same), "t {t}");
        let _ = perf.said(t);
    }
    assert_eq!(perf.said(f64::NAN), perf.said(0.0));
    assert_eq!(perf.said(1e9), perf.said(d));
}

#[test]
fn an_ease_or_a_limit_that_cannot_be_divided_by_or_ordered_is_a_format_error() {
    for key in ["aliveEase", "effectEase", "fps"] {
        let r = shared_with(|s| s["acting"][key] = 0.into());
        assert!(matches!(r, Err(EngineError::Format(_))), "{key}");
    }
    assert!(matches!(shared_with(|s| s["acting"]["body"]["breathEase"] = 0.into()), Err(EngineError::Format(_))));
    let flipped = |s: &mut serde_json::Value| {
        let l = s["acting"]["limits"].as_object_mut().unwrap().values_mut().next().unwrap();
        *l = serde_json::json!([5.0, -5.0]);
    };
    assert!(matches!(shared_with(flipped), Err(EngineError::Format(_))));
}

fn sorted(m: &std::collections::HashMap<String, f32>) -> BTreeMap<String, f32> {
    m.iter().map(|(k, v)| (k.clone(), *v)).collect()
}

/// The bones of the body alone at t (the controls less the face rules at t; sizes as ratios): the face flows through
/// its own keys, so what it does between two frames (a blink) is not the body's jump.
fn body_part(shared: &avatar_engine::Shared, perf: &Performance, b: &Breath, t: f64) -> BTreeMap<String, [f32; 5]> {
    let got = controls_at(shared, perf, b, t, "human", &BTreeMap::new()).unwrap();
    let face = avatar_engine::face::controls(&shared.face, &perf.pose(&shared.acting, t)).unwrap();
    let mut out = BTreeMap::new();
    for (bone, g) in &got.bones {
        let f = face.bones.get(bone).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
        let ratio = |g: f32, f: f32| if f.abs() > 0.2 { g / f } else { 1.0 };
        out.insert(bone.clone(), [g[0] - f[0], g[1] - f[1], g[2] - f[2], ratio(g[3], f[3]), ratio(g[4], f[4])]);
    }
    out
}

/// The opacities the body gives at t: the controls' ones the face rules do not set at t0, t1 or t (the face's own go
/// their own way); a part not there is at the rest it is drawn at (what the hands hold 100, a part shown at rest 100).
fn body_opacity(shared: &avatar_engine::Shared, perf: &Performance, b: &Breath, t: f64, parts: &[String]) -> BTreeMap<String, f32> {
    let got = controls_at(shared, perf, b, t, "human", &BTreeMap::new()).unwrap();
    let held = [&shared.held.r, &shared.held.lr];
    let rest = |p: &String| {
        if held.contains(&p) || shared.held.l.as_ref() == Some(p) || shared.held.all.as_ref() == Some(p) || shared.face.visible_at_rest.contains(p) { 100.0 } else { 0.0 }
    };
    parts.iter().map(|p| (p.clone(), got.opacity.get(p).copied().unwrap_or_else(|| rest(p)))).collect()
}

fn opacity_parts(shared: &avatar_engine::Shared, perf: &Performance, b: &Breath, ts: &[f64]) -> Vec<String> {
    let mut parts: std::collections::BTreeSet<String> = Default::default();
    let mut face_set: std::collections::BTreeSet<String> = Default::default();
    for &t in ts {
        parts.extend(controls_at(shared, perf, b, t, "human", &BTreeMap::new()).unwrap().opacity.into_keys());
        face_set.extend(avatar_engine::face::controls(&shared.face, &perf.pose(&shared.acting, t)).unwrap().opacity.into_keys());
    }
    parts.difference(&face_set).cloned().collect()
}

/// Every body bone and opacity at the middle of two frames lies within what the two frames have (+ half their
/// difference, 1e-3). Returns the number of values checked.
fn assert_between(shared: &avatar_engine::Shared, perf: &Performance) -> usize {
    let fps = shared.acting.fps;
    let b = breath(perf, fps);
    let frames = (perf.duration() * fps).round() as usize + 1;
    let samples: Vec<_> = (0..frames).map(|k| body_part(shared, perf, &b, k as f64 / fps)).collect();
    let rest = [0.0, 0.0, 0.0, 1.0, 1.0];
    let mut checked = 0;
    for k in 0..frames - 1 {
        let (t0, tm, t1) = (k as f64 / fps, (k as f64 + 0.5) / fps, (k + 1) as f64 / fps);
        for (bone, m) in &body_part(shared, perf, &b, tm) {
            let value = |f: usize, j: usize| samples[f].get(bone).unwrap_or(&rest)[j];
            for j in 0..5 {
                let (x, y) = (value(k, j), value(k + 1, j));
                let slack = (y - x).abs() * 0.5 + 1e-3;
                assert!(m[j] >= x.min(y) - slack && m[j] <= x.max(y) + slack, "frame {k} bone {bone}[{j}]: {}", m[j]);
                checked += 1;
            }
        }
        let parts = opacity_parts(shared, perf, &b, &[t0, tm, t1]);
        let (a, m, z) = (body_opacity(shared, perf, &b, t0, &parts), body_opacity(shared, perf, &b, tm, &parts), body_opacity(shared, perf, &b, t1, &parts));
        for p in &parts {
            let (x, y) = (a[p], z[p]);
            assert!(m[p] >= x.min(y) - 1e-3 && m[p] <= x.max(y) + 1e-3, "frame {k} opacity {p}: {} outside {x}..{y}", m[p]);
            checked += 1;
        }
    }
    checked
}

#[test]
fn between_frames_opacities_stay_between_the_frames_and_nothing_held_flickers() {
    let shared = Bundle::from_files(&common::bundle_files()).unwrap().shared;
    let perf = plan("greeting", "me");
    let n = assert_between(&shared, &perf);
    println!("greeting opacity/bone values checked {n}");
    // the held items the wave takes away dip with it, not under it, at its first and last frame
    let b = breath(&perf, 30.0);
    let start = (perf.gestures()[0].start * 30.0).round_ties_even();
    let at = |k: f64| controls_at(&shared, &perf, &b, k / 30.0, "human", &BTreeMap::new()).unwrap().opacity.get("held_R").copied().unwrap_or(100.0);
    assert!(at(start - 1.0) > 99.0);
    let mid = at(start - 0.5);
    assert!(mid >= at(start).min(at(start - 1.0)) - 1e-3, "held_R {mid} between the frames");
}

#[test]
fn effects_between_frames_stay_between_the_frames_and_loops_do_not_blend_across_their_wrap() {
    let shared = Bundle::from_files(&common::bundle_files()).unwrap().shared;
    let perf = plan("effects", "me");
    let n = assert_between(&shared, &perf);
    println!("effects values checked {n}");
    let fps = shared.acting.fps;
    let b = breath(&perf, fps);
    let ease = shared.acting.effect_ease;
    let mut wraps = 0;
    for e in perf.effects() {
        let clip = &shared.acting.effects[&e.name];
        let k0 = (e.start * fps).round_ties_even() as i64;
        let len = clip.frames as i64;
        for k in k0.max(0)..(e.end * fps).round_ties_even() as i64 {
            let (t0, t1) = (k as f64 / fps, (k + 1) as f64 / fps);
            if (k - k0).rem_euclid(len) != len - 1 || t0 - e.start < ease || e.end - t1 < ease {
                continue; // (not at a wrap, or w not full there)
            }
            let tm = (k as f64 + 0.5) / fps;
            let parts: Vec<String> = clip.opacity.keys().cloned().collect();
            let parts = opacity_parts(&shared, &perf, &b, &[t0, tm, t1]).into_iter().filter(|p| parts.contains(p)).collect::<Vec<_>>();
            let (a, m) = (body_opacity(&shared, &perf, &b, t0, &parts), body_opacity(&shared, &perf, &b, tm, &parts));
            for p in &parts {
                assert!((a[p] - m[p]).abs() < 1e-3, "{} at the wrap, frame {k} {p}: {} is not the earlier frame's {}", e.name, m[p], a[p]);
                wraps += 1;
            }
        }
    }
    assert!(wraps > 0, "no loop wraps were met");
}

fn json_of(sample: &str, who: &str) -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(common::out_dir().join(format!("performances/{sample}__{who}.json"))).unwrap()).unwrap()
}

fn performance_of(json: &serde_json::Value) -> Result<Performance, EngineError> {
    Performance::from_json(&serde_json::to_vec(json).unwrap())
}

#[test]
fn a_feeling_dial_adds_to_the_plans_feeling_in_every_region() {
    let shared = Bundle::from_files(&common::bundle_files()).unwrap().shared;
    let perf = plan("greeting", "me");
    let t = (0..120).map(|i| i as f64 * 0.1).find(|t| perf.pose(&shared.acting, *t).contains_key("expr:joy@eyes")).expect("a moment with joy");
    let mut engine = engine_for("basic");
    engine.play(Arc::new(perf.clone())).unwrap();
    engine.seek(t);
    let plain = engine.controls();
    engine.set_feeling("joy", 1.0).unwrap();
    engine.snap();
    let got = engine.controls();
    assert_ne!(format!("{:?}", bones_of(&got)), format!("{:?}", bones_of(&plain)), "the dial changed nothing");
    let mut pose = perf.pose(&shared.acting, t);
    for key in pose.keys().filter(|k| k.starts_with("expr:joy")).cloned().collect::<Vec<_>>() {
        *pose.get_mut(&key).unwrap() += 1.0;
    }
    let b = breath(&perf, 30.0);
    let want_face = avatar_engine::face::controls(&shared.face, &pose).unwrap();
    // the face rules alone on the raised pose, against the engine's controls less the body (the same moment, no dial)
    let face_only = avatar_engine::face::controls(&shared.face, &perf.pose(&shared.acting, t)).unwrap();
    let body = body_part(&shared, &perf, &b, t);
    for (bone, w) in &want_face.bones {
        let g = got.bones.get(bone).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
        let moved = body.get(bone).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
        for j in 0..3 {
            assert!((g[j] - (w[j] + moved[j])).abs() < 2e-3, "bone {bone}[{j}]: {} want {}", g[j], w[j] + moved[j]);
        }
    }
    let _ = face_only;
    // a channel dial adds too
    let mut engine = engine_for("basic");
    engine.play(Arc::new(perf.clone())).unwrap();
    engine.seek(t);
    let before = engine.controls();
    engine.set_channel("smile", 0.5).unwrap();
    engine.snap();
    let after = engine.controls();
    assert_ne!(format!("{:?}", before.morphs.iter().collect::<BTreeMap<_, _>>()), format!("{:?}", after.morphs.iter().collect::<BTreeMap<_, _>>()));
}

#[test]
fn the_arms_and_legs_of_the_dials_are_ignored_while_playing() {
    let mut engine = engine_for("basic");
    engine.play(Arc::new(plan("greeting", "me"))).unwrap();
    engine.seek(2.0);
    let before = engine.controls();
    engine.set_arm(avatar_engine::Side::Right, 60.0);
    engine.set_arm(avatar_engine::Side::Left, -60.0);
    engine.set_leg(avatar_engine::Side::Left, 10.0, 20.0);
    engine.set_leg(avatar_engine::Side::Right, -10.0, 20.0);
    engine.snap();
    let after = engine.controls();
    assert_eq!(bones_of(&before), bones_of(&after));
    assert_eq!(sorted(&before.opacity), sorted(&after.opacity));
}

#[test]
fn a_plan_that_would_fail_when_drawn_is_refused_and_the_playing_one_kept() {
    let mut engine = engine_for("basic");
    engine.play(Arc::new(plan("greeting", "me"))).unwrap();
    engine.seek(1.0);
    let before = bones_of(&engine.controls());
    let mut region = json_of("greeting", "me");
    region["layers"]["gaze"]["keys"]["expr:joy@nose"] = serde_json::json!([[0.0, 1.0]]);
    assert!(engine.play(Arc::new(performance_of(&region).unwrap())).is_err(), "an unknown region");
    assert!(engine.playing());
    assert_eq!(bones_of(&engine.controls()), before);
    // a gesture this avatar's motion type has no clip of (the bundle without that type in the gesture)
    let mut files = common::bundle_files();
    let mut shared: serde_json::Value = serde_json::from_slice(&files["shared.json"]).unwrap();
    let gestures = shared["acting"]["gestures"].as_object_mut().unwrap();
    let wave = gestures.get_mut("wave").unwrap();
    wave["types"].as_object_mut().unwrap().remove("human");
    files.insert("shared.json".into(), serde_json::to_vec(&shared).unwrap());
    let bundle = Bundle::from_files(&files).unwrap();
    let mut other = AvatarEngine::new(&bundle, &common::selection(&common::combo("basic"))).unwrap();
    assert!(matches!(other.play(Arc::new(plan("greeting", "me"))), Err(EngineError::UnknownClip(_))));
    assert!(!other.playing());
}

#[test]
fn a_plan_of_unreasonable_numbers_is_refused() {
    let mut j = json_of("greeting", "me");
    j["duration"] = serde_json::json!(1e12);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    let mut j = json_of("greeting", "me");
    j["gestures"][0]["start"] = serde_json::json!(1e300);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    let mut j = json_of("effects", "me");
    j["effects"][0]["end"] = serde_json::json!(-1e9);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    let mut j = json_of("greeting", "me");
    j["layers"]["gaze"]["keys"]["gaze_x"] = serde_json::json!([[1e15, 1.0]]);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    assert!(performance_of(&json_of("effects", "me")).is_ok());
}

/// As many keys as a plan may hold, at a time no plan has: refused by the check of the times, before a track is made of
/// them (made first, each key's time was rounded through hundreds of decimal digits: seconds for one bad plan).
#[test]
fn a_plan_of_times_out_of_range_is_refused_before_any_track_is_made() {
    use avatar_engine::curves::Curves;
    let mut j = json_of("greeting", "me");
    for t in [1e300, 1e100, -1e300] {
        let keys: Vec<[f64; 2]> = (0..avatar_engine::performance::MAX_KEYS / 2).map(|i| [t, i as f64 * 1e-6]).collect();
        j["layers"] = serde_json::json!({"gaze": {"keys": {"gaze_x": keys.clone()}, "pulses": {"gaze_y": [keys]}}});
        let bytes = serde_json::to_vec(&j).unwrap();
        // (the time reading the text alone takes is the measure: a debug build and a slow machine read slowly too)
        let start = std::time::Instant::now();
        let read: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
        let reading = start.elapsed();
        drop(read);
        let start = std::time::Instant::now();
        let refused = Performance::from_json(&bytes);
        let refusing = start.elapsed();
        assert!(matches!(&refused, Err(EngineError::Performance(m)) if m.contains("a time is outside")), "times of {t:e}");
        assert!(refusing < reading * 6 + std::time::Duration::from_millis(100), "times of {t:e}: refused in {refusing:?}, the text alone read in {reading:?}");
    }
    // the keys of a layer are laid without a track made of them; its values are the same once they are
    let keys: std::collections::BTreeMap<String, Vec<(f64, f64)>> = [("a".to_string(), vec![(0.0, 0.0), (1.0, 1.0), (2.0, 0.5)])].into();
    let pulses: std::collections::BTreeMap<String, Vec<Vec<(f64, f64)>>> = [("a".to_string(), vec![vec![(0.5, 0.0), (1.5, 0.25)]])].into();
    let mut laid = Curves::laid(keys.clone(), pulses.clone());
    assert!(!laid.is_prepared() && Curves::new(&keys, &pulses).is_prepared() && !Curves::default().is_prepared());
    let before: Vec<f64> = [0.25, 1.0, 1.25, 3.0].iter().map(|t| laid.value("a", *t)).collect();
    laid.prepare();
    assert!(laid.is_prepared() && before == [0.25, 1.0, 1.25, 3.0].iter().map(|t| laid.value("a", *t)).collect::<Vec<f64>>());
    laid.add("a", 3.0, 0.0);
    assert!(!laid.is_prepared());
}

#[test]
fn a_plan_with_huge_values_or_too_many_keys_is_refused() {
    let mut j = json_of("greeting", "me");
    j["layers"]["gaze"]["keys"]["gaze_x"] = serde_json::json!([[0.0, 1e308]]);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    let mut j = json_of("greeting", "me");
    j["layers"]["gaze"]["pulses"]["gaze_x"] = serde_json::json!([[[0.0, 0.0], [0.5, -2e6]]]);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    let mut j = json_of("greeting", "me");
    j["alive"][0]["amplitude"] = serde_json::json!(1e308);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    for size in [5.0, -1.0] {
        let mut j = json_of("greeting", "me");
        j["gestures"][0]["size"] = serde_json::json!(size);
        assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))), "size {size}");
    }
    let mut j = json_of("greeting", "me");
    let keys: Vec<[f64; 2]> = (0..200_001).map(|i| [i as f64 * 0.001, 0.0]).collect();
    j["layers"]["gaze"]["keys"]["gaze_x"] = serde_json::json!(keys);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    let mut j = json_of("effects", "me");
    let clips: Vec<serde_json::Value> = (0..10_001).map(|_| serde_json::json!({"start": 0.5, "name": "wave"})).collect();
    j["gestures"] = serde_json::json!(clips);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    let mut j = json_of("greeting", "me");
    j["lines"] = serde_json::json!(vec![j["lines"][0].clone(); 10_001]);
    assert!(matches!(performance_of(&j), Err(EngineError::Performance(_))));
    for sample in ["greeting", "celebrate", "worry", "tease", "short", "effects", "boundary", "bitter"] {
        for who in ["me", "other"] {
            assert!(performance_of(&json_of(sample, who)).is_ok(), "{sample}/{who}");
        }
    }
}

#[test]
fn a_bad_region_lag_or_breath_reference_is_a_format_error() {
    let r = shared_with(|s| { s["acting"]["regionLag"]["nose"] = 0.1.into(); });
    assert!(matches!(r, Err(EngineError::Format(_))));
    let r = shared_with(|s| s["acting"]["body"]["breathRef"] = 0.into());
    assert!(matches!(r, Err(EngineError::Format(_))));
}
