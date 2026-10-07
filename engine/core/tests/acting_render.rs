mod common;

use avatar_engine::performance::Performance;
use avatar_engine::{AvatarEngine, Bundle};
use common::{background, off, selection};
use std::sync::Arc;

/// The sample chats' picked moments (acting/picks.json, pipeline/engine_bundle.acting_picks), drawn by the engine
/// playing the plan and by the prototype from the pipeline's frame values (refs/acting__*.png): the same picture.
const MAX_OFF: f64 = 0.003;

#[test]
fn every_picked_frame_draws_the_reference() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let picks: serde_json::Value = serde_json::from_slice(&std::fs::read(common::out_dir().join("acting/picks.json")).unwrap()).unwrap();
    let native = common::out_dir().join("native");
    std::fs::create_dir_all(&native).unwrap();
    let (mut worst, mut worst_at, mut sum, mut n) = (0.0f64, String::new(), 0.0f64, 0usize);
    let mut seen: std::collections::BTreeSet<(String, String)> = std::collections::BTreeSet::new();
    for pick in picks.as_array().unwrap() {
        seen.insert((pick["sample"].as_str().unwrap().to_string(), pick["who"].as_str().unwrap().to_string()));
        let (sample, who, combo_id, frame) = (pick["sample"].as_str().unwrap(), pick["who"].as_str().unwrap(), pick["combo"].as_str().unwrap(), pick["frame"].as_u64().unwrap());
        let combo = common::combo(combo_id);
        let plan = Performance::from_json(&std::fs::read(common::out_dir().join(format!("performances/{sample}__{who}.json"))).unwrap()).unwrap();
        let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
        engine.play(Arc::new(plan)).unwrap();
        engine.seek(frame as f64 / 30.0);
        let rgba = engine.render(545, 763).to_vec();
        let name = format!("acting__{sample}__{who}__{frame}");
        std::fs::write(native.join(format!("{name}.rgba")), &rgba).unwrap();
        let reference = tiny_skia::Pixmap::load_png(common::out_dir().join(format!("refs/{name}.png"))).unwrap();
        let o = off(&rgba, &reference, background(&combo));
        println!("{name}: {o:.5}");
        sum += o;
        n += 1;
        if o > worst {
            worst = o;
            worst_at = name;
        }
    }
    println!("{n} pictures: mean {:.5}, worst {worst:.5} at {worst_at}", sum / n as f64);
    // every pick was compared, there are at least 40, and each sample is there for both avatars
    assert_eq!(n, picks.as_array().unwrap().len(), "pictures compared");
    assert!(n >= 40, "only {n} pictures");
    for sample in ["greeting", "celebrate", "worry", "tease", "short", "effects", "boundary"] {
        for who in ["me", "other"] {
            assert!(seen.contains(&(sample.to_string(), who.to_string())), "no picture of {sample}/{who}");
        }
    }
    assert!(worst < MAX_OFF, "worst {worst:.5} at {worst_at}");
}
