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
    let root = out_dir().join("bundle");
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
