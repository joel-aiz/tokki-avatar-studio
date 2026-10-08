//! The mouth, syllable by syllable and beat by beat, against Python's own answers (engine/fixtures/out/planner/mouths.json).
mod common;

use avatar_engine::mouth::{intonation, mouth_beats, opening, syllable_mouths, MouthBeat, Syllable};
use avatar_engine::text::chars;
use serde_json::Value;

const TOLERANCE: f64 = 1e-12;

fn near(got: f64, want: &Value, label: &str) {
    let want = want.as_f64().unwrap();
    assert!((got - want).abs() <= TOLERANCE, "{label}: {got} want {want}");
}

fn same_pose(got: &[(String, f64)], want: &Value, label: &str) {
    let want = want.as_array().unwrap();
    assert_eq!(got.iter().map(|(c, _)| c.as_str()).collect::<Vec<_>>(), want.iter().map(|p| p[0].as_str().unwrap()).collect::<Vec<_>>(), "{label}: channels");
    for ((channel, g), w) in got.iter().zip(want) {
        near(*g, &w[1], &format!("{label} {channel}"));
    }
}

fn same_syllable(got: &Syllable, want: &Value, label: &str) {
    near(got.t0, &want[0], &format!("{label} start"));
    near(got.t1, &want[1], &format!("{label} end"));
    same_pose(&got.pose, &want[2], label);
    assert_eq!((got.shut_start, got.shut_end), (want[3].as_bool().unwrap(), want[4].as_bool().unwrap()), "{label}: lips");
}

fn same_beat(got: &MouthBeat, want: &Value, label: &str) {
    near(got.a, &want[0], &format!("{label} start"));
    near(got.b, &want[1], &format!("{label} end"));
    near(got.peak, &want[2], &format!("{label} peak"));
    same_pose(&got.pose, &want[3], label);
    assert_eq!((got.shut_start, got.shut_end), (want[4].as_bool().unwrap(), want[5].as_bool().unwrap()), "{label}: lips");
}

#[test]
fn the_mouth_of_every_syllable_and_beat_is_pythons() {
    let shared = common::shared();
    let rules = &shared.rules;
    let cases = common::planner("mouths.json");
    let (mut n_syllables, mut n_beats, mut n_laughs) = (0, 0, 0);
    for (c, case) in cases.as_array().unwrap().iter().enumerate() {
        let text = chars(case["text"].as_str().unwrap());
        let (t0, rate) = (case["t0"].as_f64().unwrap(), case["rate"].as_f64().unwrap());
        let (sylls, stop) = syllable_mouths(rules, &text, t0, rate).unwrap();
        let label = format!("case {c} {:?} at {t0} rate {rate}", case["text"]);
        let want = case["syllables"].as_array().unwrap();
        assert_eq!(sylls.len(), want.len(), "{label}: number of syllables");
        for (k, (got, w)) in sylls.iter().zip(want).enumerate() {
            same_syllable(got, w, &format!("{label} syllable {k}"));
        }
        near(stop, &case["stop"], &format!("{label} stop"));
        let beats = mouth_beats(rules, &sylls);
        let want = case["beats"].as_array().unwrap();
        assert_eq!(beats.len(), want.len(), "{label}: number of beats");
        for (k, (got, w)) in beats.iter().zip(want).enumerate() {
            same_beat(got, w, &format!("{label} beat {k}"));
        }
        n_syllables += sylls.len();
        n_beats += beats.len();
        n_laughs += sylls.iter().filter(|s| s.pose.iter().any(|(c, _)| *c == rules.laugh)).count();
    }
    println!("mouths.json: {} cases, {n_syllables} syllables ({n_laughs} laughed), {n_beats} beats", cases.as_array().unwrap().len());
}

#[test]
fn a_sentence_has_a_syllable_for_each_character_said() {
    let shared = common::shared();
    let rules = &shared.rules;
    for case in common::planner("mouths.json").as_array().unwrap() {
        let text = chars(case["text"].as_str().unwrap());
        let (sylls, _) = syllable_mouths(rules, &text, case["t0"].as_f64().unwrap(), case["rate"].as_f64().unwrap()).unwrap();
        assert_eq!(sylls.len(), avatar_engine::text::syllable_chars(rules, &text).len(), "{:?}", case["text"]);
    }
}

#[test]
fn the_opening_and_the_intonation_follow_the_rules() {
    let shared = common::shared();
    let rules = &shared.rules;
    let pose = |items: &[(&str, f64)]| items.iter().map(|(c, v)| (c.to_string(), *v)).collect::<Vec<_>>();
    // the laugh's mark is not an opening
    assert_eq!(opening(rules, &pose(&[("mouth_open", 0.45), (rules.laugh.as_str(), 1.0)])), 0.45);
    assert_eq!(opening(rules, &pose(&[("mouth_open", 0.1), ("mouth_oh", 0.2)])), 0.1 + 0.2);
    assert_eq!(opening(rules, &[]), 0.0);
    let [first, last] = rules.intonation;
    let end = chars("");
    // k = n / max(1, count - 1); the first beat opens widest and the last trails off
    assert_eq!(intonation(rules, 0, 4, &end), first);
    assert_eq!(intonation(rules, 3, 4, &end), first + (last - first) * (3.0 / 3.0));
    assert_eq!(intonation(rules, 1, 4, &end), first + (last - first) * (1.0 / 3.0));
    // one beat alone: k = 0 / 1
    assert_eq!(intonation(rules, 0, 1, &end), first);
    // an exclamation's last beat opens wide, a question's stays up
    assert_eq!(intonation(rules, 3, 4, &chars("!")), first);
    assert!(intonation(rules, 3, 4, &chars("?")) >= 1.0);
    assert_eq!(intonation(rules, 2, 4, &chars("!")), first + (last - first) * (2.0 / 3.0));
    // no beat at all: nothing to divide by
    assert!(intonation(rules, 0, 0, &end).is_finite());
}

#[test]
fn odd_texts_and_rates_end_in_a_mouth_or_an_error_and_never_a_panic() {
    let shared = common::shared();
    let rules = &shared.rules;
    let long: String = "안녕하세요 hello 하하, ㅋㅋ naver.com ".repeat(100).chars().take(2000).collect();
    assert_eq!(long.chars().count(), 2000);
    for text in ["", "...", "?!", "😀😀", ",,,", "a", "ㅏ", "가", "ㅋ", "😀", " ", &long] {
        let text = chars(text);
        let (sylls, stop) = syllable_mouths(rules, &text, 0.0, rules.syllable).unwrap();
        assert!(stop.is_finite() && stop >= 0.0);
        assert_eq!(sylls.len(), avatar_engine::text::syllable_chars(rules, &text).len());
        let beats = mouth_beats(rules, &sylls);
        assert!(beats.len() <= sylls.len());
        assert_eq!(beats.is_empty(), sylls.is_empty());
        for beat in &beats {
            assert!(beat.a <= beat.peak && beat.peak <= beat.b, "{beat:?}");
        }
    }
    // text with no syllables: the end is where the pauses and the spaces leave it
    let (sylls, stop) = syllable_mouths(rules, &chars(",."), 1.0, 0.2).unwrap();
    assert!(sylls.is_empty());
    assert_eq!(stop, 1.0 + rules.pause.get(',').unwrap());
    // a rate that is not a positive finite number is an error
    for rate in [0.0, -0.1, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        assert!(syllable_mouths(rules, &chars("안녕"), 0.0, rate).is_err(), "rate {rate}");
        assert!(syllable_mouths(rules, &[], 0.0, rate).is_err(), "rate {rate} of no text");
    }
    // a start that is not a number is an error too
    assert!(syllable_mouths(rules, &chars("안녕"), f64::NAN, 0.1).is_err());
    assert!(syllable_mouths(rules, &chars("안녕"), f64::INFINITY, 0.1).is_err());
}
