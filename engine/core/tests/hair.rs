//! The hair's ends bent by the engine (hair.rs) as the studio bends them (pipeline/hair_motion.py): the references are
//! the tracks with_hair adds (engine/fixtures/out/hair/, pipeline/engine_bundle.hair_fixtures).
mod common;

use avatar_engine::{assemble, hair, AvatarEngine, Bundle};
use common::selection;

/// How far a hair bone's move (px) may be from the pipeline's.
const HAIR_TOL: f64 = 1e-4;

fn read(path: &str) -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(common::out_dir().join(path)).unwrap_or_else(|_| panic!("no {path}: run engine/scripts/fixtures.sh"))).unwrap()
}

fn pair(v: &serde_json::Value) -> [f64; 2] { [v[0].as_f64().unwrap(), v[1].as_f64().unwrap()] }

/// The hair cases of the fixed motions: (motion, combination) of every out/hair/motion__<m>__<c>.json.
fn motion_cases() -> Vec<(String, String)> {
    let mut out: Vec<(String, String)> = std::fs::read_dir(common::out_dir().join("hair")).unwrap()
        .filter_map(|e| {
            let name = e.unwrap().file_name().to_string_lossy().to_string();
            let stem = name.strip_prefix("motion__")?.strip_suffix(".json")?.to_string();
            let (m, c) = stem.rsplit_once("__")?;
            Some((m.to_string(), c.to_string()))
        })
        .collect();
    out.sort();
    out
}

/// The worst difference of the engine's values from a reference file's, and how many were compared: the layers of
/// `shown` (the reference has every layer of the hair, the scene bends those it shows: a hat's front hair, core_hair,
/// is hidden without one).
fn compare(want: &serde_json::Value, shown: &[String], got: &dyn Fn(&str, usize) -> ([f64; 2], [f64; 2]), what: &str) -> (f64, usize) {
    let (mut worst, mut n) = (0.0f64, 0usize);
    let frames = want["frames"].as_u64().unwrap() as usize;
    let layers = want["layers"].as_object().unwrap();
    assert!(!shown.is_empty() && shown.iter().all(|l| layers.contains_key(l)), "{what}: {shown:?} of {:?}", layers.keys());
    for (layer, v) in layers.iter().filter(|(l, _)| shown.contains(l)) {
        for f in 0..=frames {
            let (mid, tip) = got(layer, f);
            for (w, g) in [(pair(&v["mid"][f]), mid), (pair(&v["tip"][f]), tip)] {
                for k in 0..2 {
                    let d = (w[k] - g[k]).abs();
                    assert!(d < HAIR_TOL, "{what} {layer} frame {f}: {g:?}, the pipeline's {w:?}");
                    worst = worst.max(d);
                    n += 1;
                }
            }
        }
    }
    (worst, n)
}

/// The spring alone (hair::lag) on the head's motion of the clip (its head chain) and the combination's hair: the
/// pipeline's values.
#[test]
fn the_spring_is_the_pipelines() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let rules = bundle.manifest.hair_rules.clone().unwrap();
    let (mut worst, mut n, mut files) = (0.0f64, 0usize, 0usize);
    for (m, c) in motion_cases() {
        let scene = assemble(&bundle, &selection(&common::combo(&c)));
        let clips = &bundle.motions[&m];
        let clip = &clips.clips[clips.types[&scene.motion_type]];
        let frames = clips.frames - 1;
        let h = &scene.hair[0];
        let bones = &scene.items[h.item_index].bones;
        let mut values = std::collections::HashMap::new();
        for chain in &h.chains {
            let worlds: Vec<hair::Mat3> = (0..hair::grid_len(frames, &rules)).map(|g| {
                hair::world_of(bones, &chain.base, &|b: &str| clip.head_chain.get(b).map_or([0.0, 0.0, 0.0, 1.0, 1.0], |v| v[g]))
            }).collect();
            let s = h.settings.part(&chain.part);
            let (mid, _) = hair::lag(&worlds, frames, &chain.span, &chain.part, 0.5, s, &rules, true, None);
            let (tip, _) = hair::lag(&worlds, frames, &chain.span, &chain.part, 1.0, s, &rules, true, None);
            values.insert(chain.layer.clone(), (mid, tip));
        }
        let got = |layer: &str, f: usize| {
            let (mid, tip) = &values[layer];
            (mid[f], [tip[f][0] - mid[f][0], tip[f][1] - mid[f][1]])
        };
        let shown: Vec<String> = h.chains.iter().map(|c| c.layer.clone()).collect();
        let (w, k) = compare(&read(&format!("hair/motion__{m}__{c}.json")), &shown, &got, &format!("{m} on {c}"));
        worst = worst.max(w);
        n += k;
        files += 1;
    }
    println!("{files} motions x combinations, {n} values: worst {worst:.2e} px");
    assert!(files >= 6, "only {files} cases");
}

/// A fixed motion played by the engine (play_motion, then seek a frame at a time): its hair bones are the pipeline's.
#[test]
fn a_played_motion_bends_the_hair_as_the_pipeline() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let (mut worst, mut n) = (0.0f64, 0usize);
    for (m, c) in motion_cases() {
        let scene = assemble(&bundle, &selection(&common::combo(&c)));
        let shown: Vec<String> = scene.hair.iter().flat_map(|h| h.chains.iter().map(|c| c.layer.clone())).collect();
        let got = |layer: &str, f: usize| {
            let mut e = AvatarEngine::new(&bundle, &selection(&common::combo(&c))).unwrap();
            e.play_motion(&m, 0.0, 0.0).unwrap();
            e.seek(f as f64 / 30.0);
            let bones = e.controls().bones;
            let v = |b: String| bones.get(&b).map_or([0.0, 0.0], |v| [v[0] as f64, v[1] as f64]);
            (v(format!("{layer}_mid")), v(format!("{layer}_tip")))
        };
        let (w, k) = compare(&read(&format!("hair/motion__{m}__{c}.json")), &shown, &got, &format!("{m} on {c}"));
        worst = worst.max(w);
        n += k;
    }
    println!("{n} values: worst {worst:.2e} px");
}

/// The spring worked out a frame at a time, as an app seeks, is the same as worked out at once to the end.
#[test]
fn the_spring_worked_out_in_pieces_is_the_same() {
    let bundle = Bundle::from_files(&common::bundle_files_with_hair()).unwrap();
    let sel = selection(&common::combo("basic"));
    let frames = bundle.motions["smile"].frames - 1;
    let mut step = AvatarEngine::new(&bundle, &sel).unwrap();
    step.play_motion("smile", 0.0, 0.0).unwrap();
    let mut once = AvatarEngine::new(&bundle, &sel).unwrap();
    once.play_motion("smile", 0.0, 0.0).unwrap();
    once.seek(frames as f64 / 30.0);
    for f in 0..=frames {
        step.seek(f as f64 / 30.0);
        once.seek(f as f64 / 30.0);
        let (a, b) = (step.controls().bones, once.controls().bones);
        for name in ["front_hair_mid", "front_hair_tip", "back_hair_mid", "back_hair_tip"] {
            assert!(a.contains_key(name), "{name} frame {f}: no hair bone");
            assert_eq!(a.get(name), b.get(name), "{name} frame {f}");
        }
    }
}

#[test]
fn no_hair_bones_without_a_bending_hair() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    engine.play_motion("smile", 0.0, 0.0).unwrap();
    engine.seek(1.0);
    assert!(!engine.controls().bones.keys().any(|b| b.ends_with("_mid") || b.ends_with("_tip")));
}
