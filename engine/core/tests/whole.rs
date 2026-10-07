//! The whole catalog's bundle (`.venv/bin/python pipeline/engine_bundle.py --all` -> build/engine_bundle, about a
//! minute and a half): every item is read, worn and drawn. Not run by default (the bundle is not there until made):
//! `cargo test -p avatar-engine --release --test whole -- --ignored --nocapture`.
mod common;
use avatar_engine::{AvatarEngine, Bundle};
use std::collections::BTreeMap;
use std::path::PathBuf;
use std::time::Instant;

fn root() -> PathBuf { PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..") }

fn whole_bundle() -> Bundle {
    let dir = root().join("build/engine_bundle");
    assert!(dir.join("manifest.json").exists(), "no bundle: run .venv/bin/python pipeline/engine_bundle.py --all");
    let read = Instant::now();
    let files = common::files_of(dir);
    let bytes: usize = files.values().map(Vec::len).sum();
    let read = read.elapsed();
    let parse = Instant::now();
    let bundle = Bundle::from_files(&files).unwrap();
    println!("whole bundle: {} files, {:.1} MB, read {:.0} ms, parsed {:.0} ms",
             files.len(), bytes as f64 / 1e6, read.as_secs_f64() * 1e3, parse.elapsed().as_secs_f64() * 1e3);
    bundle
}

/// Something of the avatar is drawn: a pixel that is not the corner's (the background's).
fn drawn(frame: &[u8]) -> bool { frame.chunks(4).any(|px| px[..3] != frame[..3]) }

#[test]
#[ignore = "needs the whole catalog's bundle (pipeline/engine_bundle.py --all)"]
fn every_item_of_the_catalog_is_read_worn_and_drawn() {
    let bundle = whole_bundle();
    assert_eq!(bundle.packs.len(), bundle.manifest.items.len()); // (no item's file left out)
    let basic: BTreeMap<String, String> = common::selection(&common::combo("basic"));
    let keys: Vec<&String> = bundle.manifest.items.keys().chain(bundle.manifest.aliases.keys()).collect();
    let (mut assemble, mut render) = (0.0, 0.0);
    for key in &keys {
        let (slot, item) = key.split_once('/').unwrap();
        let mut selection = basic.clone();
        if slot != "base" {
            selection.insert(slot.into(), item.into());
        }
        let t = Instant::now();
        let mut engine = AvatarEngine::new(&bundle, &selection).unwrap();
        assemble += t.elapsed().as_secs_f64();
        assert!(engine.missing().is_empty(), "{key}: {:?}", engine.missing());
        // the arms and the legs moved as far as the engine lets them: the skinned parts of every outfit
        engine.set_arm(avatar_engine::Side::Left, -140.0);
        engine.set_arm(avatar_engine::Side::Right, 150.0);
        engine.set_leg(avatar_engine::Side::Left, 15.0, -20.0);
        engine.set_feeling("joy", 1.0).unwrap();
        engine.snap();
        let t = Instant::now();
        let frame = engine.render(545, 763);
        render += t.elapsed().as_secs_f64();
        assert_eq!(frame.len(), 545 * 763 * 4, "{key}");
        assert!(drawn(frame), "{key}: nothing drawn");
    }
    let n = keys.len() as f64;
    println!("{} items worn on the basic avatar: assembled {:.2} ms each, drawn {:.2} ms each",
             keys.len(), assemble / n * 1e3, render / n * 1e3);
}

#[test]
#[ignore = "needs the whole catalog's bundle (pipeline/engine_bundle.py --all)"]
fn every_check_combination_is_assembled_whole() {
    let bundle = whole_bundle();
    let combos: serde_json::Value =
        serde_json::from_slice(&std::fs::read(root().join("catalog/check_combos.json")).unwrap()).unwrap();
    for combo in combos["combos"].as_array().unwrap() {
        let id = combo["id"].as_str().unwrap();
        let mut engine = AvatarEngine::new(&bundle, &common::selection(combo)).unwrap();
        assert!(engine.missing().is_empty(), "{id}: {:?}", engine.missing());
        assert!(drawn(engine.render(545, 763)), "{id}: nothing drawn");
    }
}
