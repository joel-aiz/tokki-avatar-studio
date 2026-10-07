mod common;
use avatar_engine::{AvatarEngine, Bundle};
use common::{apply_pose, selection};

#[test]
fn every_pose_gives_the_prototypes_controls() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let poses = common::poses();
    for id in ["basic", "coat"] {
        let combo = common::combo(id);
        for (name, pose) in poses.as_object().unwrap() {
            let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
            apply_pose(&mut engine, pose);
            let got = engine.controls();
            let want: serde_json::Value = serde_json::from_slice(&std::fs::read(
                common::out_dir().join(format!("refs/{id}__{name}.controls.json"))).unwrap()).unwrap();
            common::assert_controls(&got, &want, &bundle.shared.tables.visible_at_rest, &format!("{id} {name}"));
        }
    }
}

#[test]
fn a_value_past_the_table_takes_its_end_and_a_wrong_name_is_refused() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    engine.set_channel("smile", 1.0).unwrap();
    engine.snap();
    let at_one = engine.controls();
    engine.set_channel("smile", 2.0).unwrap();
    engine.snap();
    let past = engine.controls();
    assert_eq!(format!("{:?}", sorted(&at_one.morphs)), format!("{:?}", sorted(&past.morphs)));
    assert!(engine.set_channel("no_such_channel", 1.0).is_err());
    assert!(engine.set_feeling("no_such_feeling", 1.0).is_err());
}

#[test]
fn a_tick_of_any_length_never_gives_nan() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    engine.set_feeling("joy", 0.8).unwrap();
    for dt in [0.0, -1.0, 1e9, f32::NAN] {
        engine.tick(dt);
        let c = engine.controls();
        assert!(c.bones.values().all(|b| b.iter().all(|v| v.is_finite())), "dt {dt}");
    }
}

fn sorted(m: &std::collections::HashMap<String, std::collections::HashMap<String, f32>>) -> Vec<(String, Vec<(String, String)>)> {
    let mut v: Vec<_> = m.iter().map(|(k, ts)| {
        let mut t: Vec<_> = ts.iter().map(|(a, b)| (a.clone(), format!("{b:.4}"))).collect();
        t.sort();
        (k.clone(), t)
    }).collect();
    v.sort();
    v
}
