//! The fixed motions' picked frames (motions/picks.json, pipeline/engine_bundle.motion_picks), drawn by the engine
//! playing the motion and by the prototype from the pipeline's frame values (refs/motion__*.png): the same picture.
mod common;

use avatar_engine::{AvatarEngine, Bundle};
use common::{background, off, selection};

const MAX_OFF: f64 = 0.003;

#[test]
fn the_motion_picks_are_drawn_as_the_prototype_draws_them() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let picks: serde_json::Value = serde_json::from_slice(&std::fs::read(common::out_dir().join("motions/picks.json")).unwrap()).unwrap();
    let (mut worst, mut worst_at, mut n) = (0.0f64, String::new(), 0usize);
    let mut motions = std::collections::BTreeSet::new();
    for pick in picks.as_array().unwrap() {
        let (motion, combo_id, frame) = (pick["motion"].as_str().unwrap(), pick["combo"].as_str().unwrap(), pick["frame"].as_u64().unwrap());
        let combo = common::combo(combo_id);
        let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
        engine.play_motion(motion, 0.0, 0.0).unwrap();
        engine.seek(frame as f64 / 30.0);
        let rgba = engine.render(545, 763).to_vec();
        let name = format!("motion__{motion}__{combo_id}__{frame}");
        let reference = tiny_skia::Pixmap::load_png(common::out_dir().join(format!("refs/{name}.png"))).unwrap();
        let o = off(&rgba, &reference, background(&combo));
        n += 1;
        motions.insert(motion.to_string());
        if o > worst {
            worst = o;
            worst_at = name;
        }
    }
    println!("{n} pictures: worst {worst:.5} at {worst_at}");
    let manifest: serde_json::Value = serde_json::from_slice(&common::bundle_files()["manifest.json"]).unwrap();
    assert_eq!(motions.into_iter().collect::<Vec<_>>(), manifest["motions"].as_object().unwrap().keys().cloned().collect::<std::collections::BTreeSet<_>>().into_iter().collect::<Vec<_>>());
    assert!(n >= 12, "only {n} pictures");
    assert!(worst < MAX_OFF, "worst {worst:.5} at {worst_at}");
}
