#![allow(dead_code)]
use std::collections::HashMap;
use std::path::PathBuf;

pub fn out_dir() -> PathBuf {
    let dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../fixtures/out");
    assert!(dir.join("bundle/manifest.json").exists(), "no fixtures: run engine/scripts/fixtures.sh");
    dir
}

/// Every file of the bundle, by its path in the bundle ("manifest.json", "items/top/top003.json", ...).
pub fn bundle_files() -> HashMap<String, Vec<u8>> {
    files_of(out_dir().join("bundle"))
}

/// Every file under a bundle's folder, by its path in the bundle.
pub fn files_of(root: PathBuf) -> HashMap<String, Vec<u8>> {
    let mut files = HashMap::new();
    let mut stack = vec![root.clone()];
    while let Some(dir) = stack.pop() {
        for entry in std::fs::read_dir(dir).unwrap() {
            let path = entry.unwrap().path();
            if path.is_dir() {
                stack.push(path);
            } else {
                let name = path.strip_prefix(&root).unwrap().to_string_lossy().replace('\\', "/");
                files.insert(name, std::fs::read(&path).unwrap());
            }
        }
    }
    files
}

pub fn combo(id: &str) -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(out_dir().join(format!("combos/{id}.json"))).unwrap()).unwrap()
}

/// A reference file of the planner (engine/fixtures/out/planner/<name>): Python's answers.
pub fn planner(name: &str) -> serde_json::Value {
    let path = out_dir().join("planner").join(name);
    serde_json::from_slice(&std::fs::read(&path).unwrap_or_else(|_| panic!("no planner/{name}: run engine/scripts/fixtures.sh"))).unwrap()
}

/// The data every avatar shares, of the fixture bundle (its rules are the planner's).
pub fn shared() -> std::sync::Arc<avatar_engine::Shared> {
    avatar_engine::Bundle::from_files(&bundle_files()).unwrap().shared
}

pub fn poses() -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(out_dir().join("poses.json")).unwrap()).unwrap()
}

pub fn selection(combo: &serde_json::Value) -> std::collections::BTreeMap<String, String> {
    combo["selection"].as_object().unwrap().iter().map(|(k, v)| (k.clone(), v.as_str().unwrap().to_string())).collect()
}

use avatar_engine::{AvatarEngine, Side};

/// A reference pose (engine/fixtures/out/poses.json) set on the engine and snapped to.
pub fn apply_pose(engine: &mut AvatarEngine, pose: &serde_json::Value) {
    for (k, v) in pose.get("face").and_then(|f| f.as_object()).into_iter().flatten() {
        engine.set_channel(k, v.as_f64().unwrap() as f32).unwrap();
    }
    for (k, v) in pose.get("feel").and_then(|f| f.as_object()).into_iter().flatten() {
        engine.set_feeling(k, v.as_f64().unwrap() as f32).unwrap();
    }
    if let Some(l) = pose.get("look") {
        let g = |k: &str| l.get(k).and_then(|v| v.as_f64()).unwrap_or(0.0) as f32;
        engine.set_look(g("x"), g("y"), g("head"));
    }
    for (side, key) in [(Side::Left, "L"), (Side::Right, "R")] {
        if let Some(a) = pose.get("arms").and_then(|a| a.get(key)) {
            engine.set_arm(side, a[1].as_f64().unwrap() as f32);
        }
        if let Some(l) = pose.get("legs").and_then(|a| a.get(key)) {
            engine.set_leg(side, l[0].as_f64().unwrap() as f32, l[1].as_f64().unwrap() as f32);
        }
    }
    engine.snap();
}

use avatar_engine::Controls;

/// `got` against a reference's controls (bones, morphs, opacity, tints as the pipeline writes them), both ways:
/// a key only one side has is compared with its rest value (a bone not moved, a morph at 0, a tint at 0, an
/// opacity of 100 for a part in `visible_at_rest`, else 0). Bones, morphs and tints within 1e-3, opacity within 0.05.
pub fn assert_controls(got: &Controls, want: &serde_json::Value, visible_at_rest: &[String], label: &str) {
    let num = |v: &serde_json::Value| v.as_f64().unwrap() as f32;
    let rest_opacity = |part: &str| if visible_at_rest.iter().any(|p| p == part) { 100.0 } else { 0.0 };
    let no_move = [0.0, 0.0, 0.0, 1.0, 1.0];
    let empty = serde_json::Map::new();
    let obj = |k: &str| want.get(k).and_then(|v| v.as_object()).unwrap_or(&empty);
    for (bone, w) in obj("bones") {
        let g = got.bones.get(bone).copied().unwrap_or(no_move);
        for j in 0..5 {
            assert!((g[j] - num(&w[j])).abs() < 1e-3, "{label} bone {bone}: {g:?} want {w}");
        }
    }
    for (bone, g) in &got.bones {
        if !obj("bones").contains_key(bone) {
            assert!((0..5).all(|j| (g[j] - no_move[j]).abs() < 1e-3), "{label} extra bone {bone}: {g:?}");
        }
    }
    for (part, ts) in obj("morphs") {
        for (t, w) in ts.as_object().unwrap() {
            let g = got.morphs.get(part).and_then(|m| m.get(t)).copied().unwrap_or(0.0);
            assert!((g - num(w)).abs() < 1e-3, "{label} morph {part}.{t}: {g} want {w}");
        }
    }
    for (part, ts) in &got.morphs {
        for (t, g) in ts {
            if obj("morphs").get(part).and_then(|m| m.get(t)).is_none() {
                assert!(g.abs() < 1e-3, "{label} extra morph {part}.{t}: {g}");
            }
        }
    }
    for (part, w) in obj("opacity") {
        let g = got.opacity.get(part).copied().unwrap_or_else(|| rest_opacity(part));
        assert!((g - num(w)).abs() < 0.05, "{label} opacity {part}: {g} want {w}");
    }
    for (part, g) in &got.opacity {
        if !obj("opacity").contains_key(part) {
            assert!((g - rest_opacity(part)).abs() < 0.05, "{label} extra opacity {part}: {g}");
        }
    }
    for (role, w) in obj("tints") {
        let (hex, amt) = got.tints.get(role).map(|(h, a)| (h.as_str(), *a)).unwrap_or(("", 0.0));
        if !hex.is_empty() {
            assert_eq!(hex, w[0].as_str().unwrap(), "{label} tint {role}");
        }
        assert!((amt - num(&w[1])).abs() < 1e-3, "{label} tint {role} amount: {amt} want {}", w[1]);
    }
    for (role, (_, amt)) in &got.tints {
        if !obj("tints").contains_key(role) {
            assert!(amt.abs() < 1e-3, "{label} extra tint {role}: {amt}");
        }
    }
}

/// Share of pixels differing by more than 40 in a channel, the reference composited onto the engine's background.
pub fn off(engine_rgba: &[u8], reference: &tiny_skia::Pixmap, bg: [u8; 3]) -> f64 {
    let mut differ = 0usize;
    for (k, px) in reference.pixels().iter().enumerate() {
        let c = px.demultiply();
        let a = c.alpha() as f32 / 255.0;
        let r = [c.red(), c.green(), c.blue()];
        let mut worst = 0i32;
        for j in 0..3 {
            let want = (r[j] as f32 * a + bg[j] as f32 * (1.0 - a)).round() as i32;
            worst = worst.max((want - engine_rgba[k * 4 + j] as i32).abs());
        }
        differ += (worst > 40) as usize;
    }
    differ as f64 / reference.pixels().len() as f64
}

pub fn background(combo: &serde_json::Value) -> [u8; 3] {
    combo["background"].as_array().map(|c| std::array::from_fn(|j| (c[j].as_f64().unwrap() * 255.0).round() as u8)).unwrap_or([255, 255, 255])
}
