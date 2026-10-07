mod common;

use avatar_engine::curves::{Curves, Track};
use std::collections::BTreeMap;

fn pairs(v: &serde_json::Value) -> Vec<(f64, f64)> {
    v.as_array().unwrap().iter().map(|p| (p[0].as_f64().unwrap(), p[1].as_f64().unwrap())).collect()
}

#[test]
fn a_track_flows_through_its_keys_as_the_python_curves_do() {
    let path = common::out_dir().join("curve_cases.json");
    let cases: serde_json::Value = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
    let (mut n_cases, mut n_points, mut worst) = (0, 0, 0.0f64);
    for case in cases.as_array().unwrap() {
        let keys = pairs(&case["keys"]);
        let track = Track::new(&keys);
        for (t, want) in pairs(&case["at"]) {
            let d = (track.at(t) - want).abs();
            assert!(d < 1e-4, "keys {keys:?} at {t}: {} want {want}", track.at(t));
            worst = worst.max(d);
            n_points += 1;
        }
        n_cases += 1;
    }
    assert!(n_cases > 0 && n_points > 0);
    println!("curve cases {n_cases}, points {n_points}, largest difference {worst:e}");
}

fn curves(base: &[(f64, f64)], pulses: &[&[(f64, f64)]]) -> Curves {
    let mut k = BTreeMap::new();
    k.insert("a".to_string(), base.to_vec());
    let mut p = BTreeMap::new();
    p.insert("a".to_string(), pulses.iter().map(|x| x.to_vec()).collect());
    Curves::new(&k, &p)
}

#[test]
fn the_base_eases_in_over_the_last_tenth_second_before_its_first_key() {
    let c = curves(&[(1.0, 0.8), (2.0, 0.2)], &[]);
    assert!(c.value("a", 0.5).abs() < 1e-12);
    assert!(c.value("a", 0.9).abs() < 1e-9);
    assert!((c.value("a", 0.95) - 0.4).abs() < 1e-9);
    assert!((c.value("a", 1.0) - 0.8).abs() < 1e-9);
    assert!((c.value("a", 3.0) - 0.2).abs() < 1e-9);
}

#[test]
fn gestures_add_up_and_unknown_channels_are_zero() {
    let c = curves(&[(0.0, 1.0)], &[&[(0.0, 0.0), (1.0, 0.5), (2.0, 0.0)], &[(0.0, 0.25)]]);
    assert!((c.value("a", 1.0) - 1.75).abs() < 1e-9);
    assert_eq!(c.value("nope", 1.0), 0.0);
    assert_eq!(c.channels().collect::<Vec<_>>(), vec!["a"]);
}

#[test]
fn equal_times_the_last_wins_and_bad_keys_are_dropped() {
    let t = Track::new(&[(1.0, 1.0), (1.0000001, 3.0), (f64::NAN, 9.0), (2.0, f64::INFINITY)]);
    assert_eq!(t.at(5.0), 3.0);
    assert_eq!(t.at(0.0), 3.0);
    assert_eq!(Track::new(&[]).at(1.0), 0.0);
    assert_eq!(Track::new(&[]).first(), None);
}
