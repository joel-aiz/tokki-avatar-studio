mod common;

use avatar_engine::pyrandom::{seed_of, PyRandom};

fn cases() -> Vec<serde_json::Value> {
    let path = common::out_dir().join("planner/random.json");
    serde_json::from_slice(&std::fs::read(path).expect("no planner/random.json: run engine/scripts/fixtures.sh")).unwrap()
}

fn f(v: &serde_json::Value) -> f64 {
    v.as_f64().unwrap()
}

#[test]
fn every_sequence_is_pythons_to_the_bit() {
    let cases = cases();
    assert_eq!(cases.len(), 40);
    let (mut draws, mut wide) = (0, 0);
    for case in &cases {
        let seed = case["seed"].as_u64().unwrap();
        wide += (seed > u32::MAX as u64) as usize;
        let tag = format!("seed {seed}");

        let mut r = PyRandom::new(seed);
        for (i, want) in case["random"].as_array().unwrap().iter().enumerate() {
            assert_eq!(r.random().to_bits(), f(want).to_bits(), "{tag} random #{i}");
            draws += 1;
        }
        let mut r = PyRandom::new(seed);
        for (i, want) in case["choice"].as_array().unwrap().iter().enumerate() {
            assert_eq!(r.choice(&[-1i64, 1]), want.as_i64().unwrap(), "{tag} choice #{i}");
            draws += 1;
        }
        let mut r = PyRandom::new(seed);
        for (i, t) in case["uniform"].as_array().unwrap().iter().enumerate() {
            assert_eq!(r.uniform(f(&t[0]), f(&t[1])).to_bits(), f(&t[2]).to_bits(), "{tag} uniform #{i}");
            draws += 1;
        }
        let mut r = PyRandom::new(seed);
        for (i, d) in case["mixed"].as_array().unwrap().iter().enumerate() {
            match d[0].as_str().unwrap() {
                "random" => assert_eq!(r.random().to_bits(), f(&d[1]).to_bits(), "{tag} mixed #{i}"),
                "choice" => assert_eq!(r.choice(&[-1i64, 1]), d[1].as_i64().unwrap(), "{tag} mixed #{i}"),
                "uniform" => assert_eq!(r.uniform(f(&d[1]), f(&d[2])).to_bits(), f(&d[3]).to_bits(), "{tag} mixed #{i}"),
                other => panic!("unknown draw {other}"),
            }
            draws += 1;
        }
    }
    assert!(wide > 0, "the fixture has seeds above 2^32");
    println!("random.json: {} cases, {draws} draws, {wide} seeds above 2^32", cases.len());
}

#[test]
fn a_text_seeds_like_the_actor_does() {
    let mut texts = 0;
    for case in cases() {
        if let Some(text) = case.get("text") {
            assert_eq!(seed_of(text.as_str().unwrap()), case["seed"].as_u64().unwrap(), "{text}");
            texts += 1;
        }
    }
    assert_eq!(texts, 20);
}

#[test]
fn below_of_zero_is_zero_like_python_and_one_is_zero() {
    let mut r = PyRandom::new(1);
    assert_eq!(r.below(0), 0);
    assert_eq!(r.below(1), 0);
    for n in [2u32, 3, 7, 1 << 31, u32::MAX] {
        assert!(r.below(n) < n);
    }
}
