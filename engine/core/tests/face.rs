mod common;
use avatar_engine::{face, Bundle, EngineError};
use std::collections::BTreeMap;

fn pose_of(v: &serde_json::Value) -> BTreeMap<String, f64> {
    v.as_object().unwrap().iter().map(|(k, w)| (k.clone(), w.as_f64().unwrap())).collect()
}

#[test]
fn every_reference_pose_gives_the_face_rules_controls() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let data = bundle.shared.face.as_ref().expect("shared.json has no face data");
    let cases: Vec<serde_json::Value> =
        serde_json::from_slice(&std::fs::read(common::out_dir().join("face_cases.json")).unwrap()).unwrap();
    assert!(cases.len() > 300, "only {} cases", cases.len());
    for (i, case) in cases.iter().enumerate() {
        let pose = pose_of(&case["pose"]);
        let got = face::controls(data, &pose).unwrap_or_else(|e| panic!("case {i} {pose:?}: {e}"));
        common::assert_controls(&got, &case["controls"], &data.visible_at_rest, &format!("case {i} pose {pose:?}"));
    }
    println!("compared {} cases", cases.len());
}

#[test]
fn a_wrong_channel_feeling_or_region_is_refused() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let data = bundle.shared.face.as_ref().unwrap();
    let one = |k: &str| BTreeMap::from([(k.to_string(), 1.0)]);
    assert!(matches!(face::controls(data, &one("no_such_channel")), Err(EngineError::UnknownChannel(_))));
    assert!(matches!(face::controls(data, &one("expr:no_such_feeling")), Err(EngineError::UnknownFeeling(_))));
    assert!(matches!(face::controls(data, &one("expr:joy@elbow")), Err(EngineError::UnknownChannel(_))));
    assert!(face::controls(data, &one("expr:joy@mouth")).is_ok());
    assert!(face::controls(data, &BTreeMap::new()).is_ok());
}
