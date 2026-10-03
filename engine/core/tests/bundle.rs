mod common;
use avatar_engine::{Bundle, EngineError, FORMAT_VERSION};

#[test]
fn a_bundle_reads_its_items_and_follows_aliases() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    assert_eq!(bundle.manifest.format_version, FORMAT_VERSION);
    let top = bundle.pack("top/top003").expect("top003");
    assert!(!top.layers.is_empty() && !top.bones.is_empty());
    let coloring = common::combo("coloring");
    let face = coloring["selection"]["faceexpression"].as_str().unwrap();
    assert!(bundle.pack(&format!("faceexpression/{face}")).is_some()); // (an alias of the basic face)
    assert!(bundle.shared.tables.keys.contains_key("expr:joy"));
}

#[test]
fn another_format_version_is_refused() {
    let mut files = common::bundle_files();
    let mut manifest: serde_json::Value = serde_json::from_slice(&files["manifest.json"]).unwrap();
    manifest["formatVersion"] = 2.into();
    files.insert("manifest.json".into(), serde_json::to_vec(&manifest).unwrap());
    assert!(matches!(Bundle::from_files(&files), Err(EngineError::UnsupportedVersion(2))));
}

#[test]
fn a_file_the_manifest_names_must_be_there() {
    let mut files = common::bundle_files();
    files.remove("items/top/top003.json");
    assert!(matches!(Bundle::from_files(&files), Err(EngineError::MissingFile(f)) if f == "items/top/top003.json"));
}
