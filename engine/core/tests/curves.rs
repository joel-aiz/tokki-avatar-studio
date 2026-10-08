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
fn a_keys_time_is_rounded_to_a_millionth_as_python_rounds_it() {
    // (t, round(t, 6) in Python: a half goes by the exact binary value, which lies under or over it)
    let cases = [(5e-7, 0.0), (1.5e-6, 2e-6), (2.5e-6, 3e-6), (0.1234565, 0.123456), (1.0000005, 1.000001), (2.0000015, 2.000002),
                 (3.4999995, 3.499999), (7.0000025, 7.000002), (12.3456785, 12.345678), (0.25, 0.25), (1.0000004, 1.0), (1.0000006, 1.000001)];
    for (t, rounded) in cases {
        // a key at t and one a millionth after the rounded time: the value turns from 1 to 2 between the two
        let track = Track::new(&[(t, 1.0), (rounded + 1e-6, 2.0)]);
        assert_eq!(track.at(rounded), 1.0, "a key at {t} is at {rounded}");
        assert!(track.at(rounded + 2e-7) > 1.0, "a key at {t} is not after {rounded}");
    }
}

#[test]
fn keys_are_added_to_a_layer_as_the_actor_lays_them() {
    let mut c = Curves::default();
    assert_eq!((c.value("a", 1.0), c.channels().count()), (0.0, 0));
    c.add("b", 1.0, 0.8);
    c.add("a", 2.0, 0.2);
    c.add("a", 1.0, 0.8);
    c.pulse("a", 10.0, &[(0.0, 0.0), (1.0, 0.5), (2.0, 0.0)]);
    c.pulse("c", 10.0, &[(-0.5, 0.25)]);
    assert_eq!(c.channels().collect::<Vec<_>>(), vec!["a", "b", "c"]);
    assert_eq!(c.keys()["a"], vec![(2.0, 0.2), (1.0, 0.8)]);
    assert_eq!((&c.pulses()["a"], &c.pulses()["c"]), (&vec![vec![(10.0, 0.0), (11.0, 0.5), (12.0, 0.0)]], &vec![vec![(9.5, 0.25)]]));
    // the values are the same before and after the tracks are prepared, and those of a layer read whole
    let at = [0.5, 0.95, 1.0, 1.5, 2.0, 10.5, 11.0, 30.0];
    let before: Vec<f64> = at.iter().map(|t| c.value("a", *t)).collect();
    assert!((before[1] - 0.4).abs() < 1e-9 && (before[6] - 0.7).abs() < 1e-9 && c.value("c", 0.0) == 0.25);
    let read = Curves::new(c.keys(), c.pulses());
    c.prepare();
    for (t, v) in at.iter().zip(&before) {
        assert_eq!((c.value("a", *t), read.value("a", *t)), (*v, *v), "at {t}");
    }
    c.add("a", 3.0, 1.0);
    assert_eq!(c.value("a", 3.0), 1.0);
}

#[test]
fn equal_times_the_last_wins_and_bad_keys_are_dropped() {
    let t = Track::new(&[(1.0, 1.0), (1.0000001, 3.0), (f64::NAN, 9.0), (2.0, f64::INFINITY)]);
    assert_eq!(t.at(5.0), 3.0);
    assert_eq!(t.at(0.0), 3.0);
    assert_eq!(Track::new(&[]).at(1.0), 0.0);
    assert_eq!(Track::new(&[]).first(), None);
}
