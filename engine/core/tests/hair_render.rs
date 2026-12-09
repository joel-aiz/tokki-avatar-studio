//! The bending hair's picked frames (hair/picks.json, pipeline/engine_bundle.hair_fixtures), drawn by the engine
//! playing the motion or the acting with the bundle's hair, and by the prototype from the pipeline's frame values and
//! hair bones (refs/hair__*.png): the same picture. The engine's pictures go to out/native/hair__*.png, which
//! out/hair_sheet.html shows beside the references.
mod common;

use avatar_engine::performance::Performance;
use avatar_engine::{AvatarEngine, Bundle};
use common::{background, off, selection};
use std::sync::Arc;

const MAX_OFF: f64 = 0.003;
const SIZE: [u32; 2] = [545, 763];

pub fn plan(sample: &str, who: &str) -> Arc<Performance> {
    let bytes = std::fs::read(common::out_dir().join(format!("performances/{sample}__{who}.json"))).unwrap();
    Arc::new(Performance::from_json(&bytes).unwrap())
}

/// The engine at a pick (playing its motion or its sample's acting, at its frame) and the pick's picture name.
fn at_pick(bundle: &Bundle, pick: &serde_json::Value) -> (AvatarEngine, String, serde_json::Value) {
    let s = |k: &str| pick[k].as_str().unwrap();
    let (combo_id, frame) = (s("combo"), pick["frame"].as_u64().unwrap());
    let combo = common::combo(combo_id);
    let mut engine = AvatarEngine::new(bundle, &selection(&combo)).unwrap();
    let name = if s("kind") == "motion" {
        engine.play_motion(s("motion"), 0.0, 0.0).unwrap();
        format!("hair__motion__{}__{combo_id}__{frame}", s("motion"))
    } else {
        engine.play(plan(s("sample"), s("who"))).unwrap();
        format!("hair__acting__{}__{}__{combo_id}__{frame}", s("sample"), s("who"))
    };
    engine.seek(frame as f64 / 30.0);
    (engine, name, combo)
}

#[test]
fn every_hair_pick_draws_the_reference() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let picks: serde_json::Value = serde_json::from_slice(&std::fs::read(common::out_dir().join("hair/picks.json")).unwrap()).unwrap();
    let native = common::out_dir().join("native");
    std::fs::create_dir_all(&native).unwrap();
    let (mut worst, mut worst_at, mut sum, mut n) = (0.0f64, String::new(), 0.0f64, 0usize);
    let mut kinds = std::collections::BTreeSet::new();
    for pick in picks.as_array().unwrap() {
        let (mut engine, name, combo) = at_pick(&bundle, pick);
        kinds.insert(pick["kind"].as_str().unwrap().to_string());
        let rgba = engine.render(SIZE[0], SIZE[1]).to_vec();
        let reference = tiny_skia::Pixmap::load_png(common::out_dir().join(format!("refs/{name}.png"))).unwrap();
        let o = off(&rgba, &reference, background(&combo));
        let png = tiny_skia::Pixmap::from_vec(rgba, tiny_skia::IntSize::from_wh(SIZE[0], SIZE[1]).unwrap()).unwrap();
        png.save_png(native.join(format!("{name}.png"))).unwrap();
        sum += o;
        n += 1;
        if o > worst {
            worst = o;
            worst_at = name;
        }
    }
    println!("{n} pictures: mean {:.5}, worst {worst:.5} at {worst_at}", sum / n as f64);
    assert_eq!(n, picks.as_array().unwrap().len(), "pictures compared");
    assert_eq!(kinds.into_iter().collect::<Vec<_>>(), ["acting", "motion"], "both the motions and the acting");
    assert!(worst < MAX_OFF, "worst {worst:.5} at {worst_at}");
}

/// The share of pixels a channel of which differs by more than 40.
fn apart(a: &[u8], b: &[u8]) -> f64 {
    let differ = a.chunks(4).zip(b.chunks(4)).filter(|(p, q)| (0..4).any(|j| p[j].abs_diff(q[j]) > 40)).count();
    differ as f64 / (a.len() / 4) as f64
}

/// At rest, the hair split into its bending layers draws what the hair drawn whole draws.
#[test]
fn the_hair_layers_draw_as_drawn_at_rest() {
    let with = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let without = Bundle::from_files(&common::bundle_files()).unwrap();
    for id in ["basic", "coat", "front", "wind"] {
        let sel = selection(&common::combo(id));
        let mut bent = AvatarEngine::new(&with, &sel).unwrap();
        assert!(!avatar_engine::assemble(&with, &sel).hair.is_empty(), "{id}: no bending hair");
        let mut whole = AvatarEngine::new(&without, &sel).unwrap();
        let o = apart(&bent.render(SIZE[0], SIZE[1]).to_vec(), &whole.render(SIZE[0], SIZE[1]).to_vec());
        println!("{id}: {o:.5}");
        assert!(o < MAX_OFF, "{id}: {o:.5}");
    }
}
