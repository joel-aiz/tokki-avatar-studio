mod common;

use avatar_engine::pyrandom::sha1;
use std::path::PathBuf;

/// The references the engine is compared with (engine/fixtures/out) are Python's answers at the time they were
/// written. A rule of the actor changed since then would go unseen: every other test would pass against the old
/// answers. The exporter notes what the references were made from (sources.json: every module it imported, every
/// file of the checkout it read, the pictures' renderer) with each file's hash; here the same files are hashed again.
#[test]
fn the_references_are_not_older_than_their_sources() {
    let command = "engine/scripts/fixtures.sh";
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    let path = common::out_dir().join("sources.json");
    let noted = std::fs::read(&path).unwrap_or_else(|_| panic!("the references do not say what they were made from (no {}): run {command}", path.display()));
    let noted: serde_json::Value = serde_json::from_slice(&noted).expect("sources.json is JSON");
    let files = noted["files"].as_object().expect("sources.json has files");
    // (the actor, the classifier, the face, the motions, the exporter itself, the recipes, the sample chats)
    for must in ["pipeline/acting.py", "pipeline/chat_classify.py", "pipeline/face_channels.py", "pipeline/expressions.py", "pipeline/motions.py",
                 "pipeline/engine_bundle.py", "catalog/recipes.json", "catalog/chat_samples.json", "engine/fixtures/render_reference.js"] {
        assert!(files.contains_key(must), "sources.json does not name {must}: run {command}");
    }
    let hex = |digest: [u8; 20]| digest.iter().map(|byte| format!("{byte:02x}")).collect::<String>();
    let mut changed = Vec::new();
    for (file, hash) in files {
        match std::fs::read(root.join(file)) {
            Ok(bytes) if Some(hex(sha1(&bytes)).as_str()) == hash.as_str() => {}
            Ok(_) => changed.push(format!("{file} (changed)")),
            Err(_) => changed.push(format!("{file} (gone)")),
        }
    }
    assert!(changed.is_empty(), "the references in engine/fixtures/out are older than what they are made from: {}. Run {command} and the tests again", changed.join(", "));
}
