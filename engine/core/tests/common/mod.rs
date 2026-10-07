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
