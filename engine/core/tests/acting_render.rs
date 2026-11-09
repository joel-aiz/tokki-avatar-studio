mod common;

use avatar_engine::actor::{perform_chat, ChatIn};
use avatar_engine::feeling::LineIn;
use avatar_engine::performance::Performance;
use avatar_engine::{AvatarEngine, Bundle};
use common::{background, off, selection};
use std::collections::BTreeMap;
use std::sync::Arc;

/// The sample chats' picked moments (acting/picks.json, pipeline/engine_bundle.acting_picks), drawn by the engine
/// playing the plan and by the prototype from the pipeline's frame values (refs/acting__*.png): the same picture.
const MAX_OFF: f64 = 0.003;

/// Every pick drawn from the plan `plan_of(sample, who)` gives and compared with its reference picture.
/// `keep`: the engine's pictures are written to out/native (the web build is compared with them).
fn draw_the_picks(bundle: &Bundle, plan_of: &mut dyn FnMut(&str, &str) -> Arc<Performance>, keep: bool) {
    let picks: serde_json::Value = serde_json::from_slice(&std::fs::read(common::out_dir().join("acting/picks.json")).unwrap()).unwrap();
    let native = common::out_dir().join("native");
    std::fs::create_dir_all(&native).unwrap();
    let (mut worst, mut worst_at, mut sum, mut n) = (0.0f64, String::new(), 0.0f64, 0usize);
    let mut seen: std::collections::BTreeSet<(String, String)> = std::collections::BTreeSet::new();
    for pick in picks.as_array().unwrap() {
        seen.insert((pick["sample"].as_str().unwrap().to_string(), pick["who"].as_str().unwrap().to_string()));
        let (sample, who, combo_id, frame) = (pick["sample"].as_str().unwrap(), pick["who"].as_str().unwrap(), pick["combo"].as_str().unwrap(), pick["frame"].as_u64().unwrap());
        let combo = common::combo(combo_id);
        let mut engine = AvatarEngine::new(bundle, &selection(&combo)).unwrap();
        engine.play(plan_of(sample, who)).unwrap();
        engine.seek(frame as f64 / 30.0);
        let rgba = engine.render(545, 763).to_vec();
        let name = format!("acting__{sample}__{who}__{frame}");
        if keep {
            std::fs::write(native.join(format!("{name}.rgba")), &rgba).unwrap();
        }
        let reference = tiny_skia::Pixmap::load_png(common::out_dir().join(format!("refs/{name}.png"))).unwrap();
        let o = off(&rgba, &reference, background(&combo));
        if keep {
            println!("{name}: {o:.5}");
        }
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
    for sample in ["greeting", "celebrate", "worry", "tease", "short", "effects", "boundary", "bitter"] {
        for who in ["me", "other"] {
            assert!(seen.contains(&(sample.to_string(), who.to_string())), "no picture of {sample}/{who}");
        }
    }
    assert!(worst < MAX_OFF, "worst {worst:.5} at {worst_at}");
}

/// A frame is the same bytes whatever was done in the process before it: a bundle loaded again and an engine made
/// again draw a sample's picked moments exactly as the first did. (Sums that went over a hash map in its own order,
/// the weights of a point's bones and of a layer's shapes, gave another last bit with every map made: now and then a
/// pixel at an edge came out a few levels off.)
#[test]
fn a_frame_does_not_depend_on_what_was_done_before() {
    let files = common::bundle_files();
    let picks: serde_json::Value = serde_json::from_slice(&std::fs::read(common::out_dir().join("acting/picks.json")).unwrap()).unwrap();
    let picks: Vec<&serde_json::Value> = picks.as_array().unwrap().iter().step_by(3).take(24).collect();
    let draw = || {
        let bundle = Bundle::from_files(&files).unwrap();
        picks.iter().map(|pick| {
            let (sample, who, combo, frame) = (pick["sample"].as_str().unwrap(), pick["who"].as_str().unwrap(), pick["combo"].as_str().unwrap(), pick["frame"].as_u64().unwrap());
            let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo(combo))).unwrap();
            engine.play(Arc::new(Performance::from_json(&std::fs::read(common::out_dir().join(format!("performances/{sample}__{who}.json"))).unwrap()).unwrap())).unwrap();
            engine.seek(frame as f64 / 30.0);
            engine.render(545, 763).to_vec()
        }).collect::<Vec<_>>()
    };
    let first = draw();
    for round in 0..3 {
        // (other maps made in between, as an app that has played something else has)
        let _others: Vec<std::collections::HashMap<u32, u32>> = (0..17 * (round + 1)).map(|k| std::iter::once((k, k)).collect()).collect();
        for (k, (a, b)) in first.iter().zip(draw()).enumerate() {
            let differing = a.iter().zip(&b).filter(|(x, y)| x != y).count();
            assert!(differing == 0, "{}: {differing} bytes differ from the first drawing (round {round})", picks[k]);
        }
    }
}

#[test]
fn every_picked_frame_draws_the_reference() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut read = |sample: &str, who: &str| {
        Arc::new(Performance::from_json(&std::fs::read(common::out_dir().join(format!("performances/{sample}__{who}.json"))).unwrap()).unwrap())
    };
    draw_the_picks(&bundle, &mut read, true);
}

/// The same moments from plans the engine makes itself of the samples' chats (acting/chats.json: the lines the
/// pipeline's plans were made of, said as they come at the actor's own pace): the same pictures, by the same measure.
#[test]
fn every_picked_frame_of_a_plan_made_here_draws_the_reference() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let chats: serde_json::Value = serde_json::from_slice(&std::fs::read(common::out_dir().join("acting/chats.json")).unwrap()).unwrap();
    let mut made: BTreeMap<String, (Arc<Performance>, Arc<Performance>)> = BTreeMap::new();
    let mut plan = |sample: &str, who: &str| {
        let (me, other) = made.entry(sample.to_string()).or_insert_with(|| {
            let chat = &chats[sample];
            assert!(chat.get("rate").is_none() && chat.get("at_once").is_none(), "{sample}: said as it comes, at the actor's pace");
            let lines: Vec<LineIn> = serde_json::from_value(chat["lines"].clone()).unwrap();
            let (me, other) = perform_chat(&bundle.shared, &ChatIn { lines, rate: None, at_once: false }).unwrap();
            // (the plans are the pipeline's own to the key: the files the first test plays)
            for (who, plan) in [("me", &me), ("other", &other)] {
                let file: serde_json::Value = serde_json::from_slice(&std::fs::read(common::out_dir().join(format!("performances/{sample}__{who}.json"))).unwrap()).unwrap();
                common::assert_plan(&plan.to_json(), &file, &format!("{sample} ({who})"));
            }
            (Arc::new(me), Arc::new(other))
        });
        Arc::clone(if who == "me" { me } else { other })
    };
    draw_the_picks(&bundle, &mut plan, false);
}
