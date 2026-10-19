//! The actor's text rules, each against Python's own answers (engine/fixtures/out/planner): the regexes written as
//! functions, the characters as Python classes them, Python's round, sum and float.
mod common;

use avatar_engine::feeling::{behavior, blend, classify, emoji_feeling, interjection_feeling, interjection_keys, ladder, matched, parse_line, plain, point_of, recipe, rule_gestures, Mix};
use avatar_engine::pynum::{py_fixed, py_float, py_round, py_sum};
use avatar_engine::rules::RecipeParts;
use avatar_engine::text;
use serde_json::Value;

fn chars(v: &Value) -> Vec<char> {
    v.as_str().unwrap().chars().collect()
}

fn pairs(v: &Value) -> Vec<(usize, usize)> {
    v.as_array().unwrap().iter().map(|p| (p[0].as_u64().unwrap() as usize, p[1].as_u64().unwrap() as usize)).collect()
}

fn mix(v: &Value) -> Mix {
    Mix(v.as_array().unwrap().iter().map(|p| (p[0].as_str().unwrap().to_string(), p[1].as_f64().unwrap())).collect())
}

/// A mix against Python's [[name, weight]]: the names in order, the weights to the bit.
fn same_mix(got: &[(String, f64)], want: &Value, label: &str) {
    let want = mix(want).0;
    assert_eq!(got.iter().map(|(n, _)| n).collect::<Vec<_>>(), want.iter().map(|(n, _)| n).collect::<Vec<_>>(), "{label}");
    for ((name, g), (_, w)) in got.iter().zip(&want) {
        assert_eq!(g.to_bits(), w.to_bits(), "{label} {name}: {g} want {w}");
    }
}

// ---------------------------------------------------------------- the regexes
/// When this fails a regex of pipeline/acting.py was edited (or one was added): write the function beside the
/// constant again from the new text, then the constant.
#[test]
fn each_regex_is_written_from_the_text_the_actor_has() {
    let shared: Value = serde_json::from_slice(&common::bundle_files()["shared.json"]).unwrap();
    let patterns = shared["rules"]["_patterns"].as_object().expect("shared.json has no rules._patterns: run engine/scripts/fixtures.sh");
    for (name, ours) in [("TAG", text::TAG), ("LAUGH_RUN", text::LAUGH_RUN), ("LINK", text::LINK), ("NOT_AN_END", text::NOT_AN_END), ("LOVE_END", text::LOVE_END)] {
        assert_eq!(patterns[name].as_str(), Some(ours), "{name} is no longer the regex text.rs was written from");
    }
    let guards: Vec<(&str, &str)> = patterns["KEYWORD_GUARDS"].as_object().unwrap().iter().map(|(word, p)| (word.as_str(), p.as_str().unwrap())).collect();
    assert_eq!(guards, text::KEYWORD_GUARDS, "KEYWORD_GUARDS are no longer the regexes text::says was written from");
    // (the gestures' two are written by the task that ports the bodies: until then they are only named here)
    let mut names: Vec<&str> = patterns.keys().map(String::as_str).collect();
    names.sort_unstable();
    assert_eq!(names, ["GESTURE_BONE", "GESTURE_EFFECT", "KEYWORD_GUARDS", "LAUGH_RUN", "LINK", "LOVE_END", "NOT_AN_END", "TAG"], "a regex was added to acting.py or taken out");
}

// ---------------------------------------------------------------- the characters
fn every_char() -> impl Iterator<Item = char> {
    (0..=0x10FFFFu32).filter_map(char::from_u32)
}

/// Python's class of every code point, from its [[first, last], ...].
fn class(runs: &Value) -> Vec<bool> {
    let mut out = vec![false; 0x110000];
    for (a, b) in pairs(runs) {
        out[a..=b].iter_mut().for_each(|m| *m = true);
    }
    out
}

/// The table to paste into text.rs when a class no longer agrees: the runs of the code points std takes and
/// Python does not, joined over the code points std refuses anyway.
fn table(name: &str, std_takes: impl Fn(char) -> bool, python: &[bool]) -> String {
    let mut runs: Vec<(u32, u32)> = Vec::new();
    let mut joined = false;
    for c in every_char().filter(|c| std_takes(*c)) {
        if python[c as usize] {
            joined = false;
        } else {
            match runs.last_mut().filter(|_| joined) {
                Some(run) => run.1 = c as u32,
                None => runs.push((c as u32, c as u32)),
            }
            joined = true;
        }
    }
    let rows: Vec<String> = runs.chunks(7).map(|row| format!("    {}", row.iter().map(|(a, b)| format!("(0x{a:04X}, 0x{b:04X}),")).collect::<Vec<_>>().join(" "))).collect();
    format!("const {name}: [(u32, u32); {}] = [\n{}\n];", runs.len(), rows.join("\n"))
}

fn sweep(name: &str, ours: impl Fn(char) -> bool, python: &[bool], fix: &str) {
    let wrong: Vec<char> = every_char().filter(|c| ours(*c) != python[*c as usize]).collect();
    assert!(wrong.is_empty(), "{name}: {} code points are not classed as Python classes them, the first U+{:04X}. In engine/core/src/text.rs:\n{fix}", wrong.len(), wrong[0] as u32);
}

/// When this fails, Python's Unicode (a new Python made the fixtures) or std's (a new toolchain) has changed: the
/// message holds the tables to paste into text.rs.
#[test]
fn every_code_point_is_classed_as_python_classes_it() {
    let classes = common::planner("charclasses.json");
    let python = |name: &str| class(&classes[name]);
    let (space, alpha, word, digit) = (python("isspace"), python("isalpha"), python("re_word"), python("re_digit"));
    assert_eq!(space, python("re_space"), "a regex's \\s is no longer str.isspace()");
    let direct = |name: &str, python: &[bool]| table(name, |_| true, &python.iter().map(|m| !m).collect::<Vec<_>>());
    sweep("isspace", text::py_isspace, &space, &direct("SPACES", &space));
    sweep("\\d", text::re_digit, &digit, &direct("DIGITS", &digit));
    let mut letters_and_digits = word.clone();
    letters_and_digits['_' as usize] = false;
    sweep("\\w", text::re_word, &word, &table("NOT_WORD", char::is_alphanumeric, &letters_and_digits));
    sweep("isalpha", text::py_isalpha, &alpha, &table("LETTER_NUMBERS", |c| c.is_alphabetic() && word[c as usize], &alpha));
    // str.isdigit(): the decimal digits and the digits written otherwise (OTHER_DIGITS holds the latter)
    let isdigit = python("isdigit");
    let others: Vec<bool> = isdigit.iter().zip(&digit).map(|(d, n)| *d && !n).collect();
    sweep("isdigit", text::py_isdigit, &isdigit, &direct("OTHER_DIGITS", &others.iter().map(|m| !m).collect::<Vec<_>>()));
    println!("charclasses.json: {} code points, 5 classes each (Python's Unicode {})", every_char().count(), classes["unicode"].as_str().unwrap());
}

/// `int(ch)` of every character Python reads: the decimal digits of all scripts, each its value.
#[test]
fn a_decimal_digit_is_read_as_python_reads_it() {
    let classes = common::planner("charclasses.json");
    let decimal = classes["decimal"].as_array().unwrap();
    let mut python = vec![None; 0x110000];
    for entry in decimal {
        python[entry[0].as_u64().unwrap() as usize] = Some(entry[1].as_u64().unwrap() as u32);
    }
    for c in every_char() {
        assert_eq!(text::py_decimal(c), python[c as usize], "int(U+{:04X})", c as u32);
        // (what int() reads, isdigit() takes, and not the other way round)
        assert!(text::py_decimal(c).is_none() || text::py_isdigit(c));
    }
    assert!(decimal.len() > 600 && text::py_decimal('٣') == Some(3) && text::py_decimal('２') == Some(2) && text::py_decimal('²').is_none());
    println!("charclasses.json: int() of {} characters", decimal.len());
}

#[test]
fn a_character_is_lowered_as_python_lowers_it() {
    let classes = common::planner("charclasses.json");
    let mut python: std::collections::HashMap<char, Vec<char>> = std::collections::HashMap::new();
    for entry in classes["lower"].as_array().unwrap() {
        python.insert(char::from_u32(entry[0].as_u64().unwrap() as u32).unwrap(), chars(&entry[1]));
    }
    let mut later: Vec<char> = Vec::new(); // (what std lowers and Python does not yet: text.rs LOWER_LATER)
    for c in every_char() {
        let want = python.get(&c).cloned().unwrap_or_else(|| vec![c]);
        if c.to_lowercase().collect::<Vec<_>>() != want {
            later.push(c);
        }
        assert_eq!(text::py_lower(c).as_slice(), want, "U+{:04X} is not lowered as Python lowers it; text.rs LOWER_LATER should hold what std lowers and Python does not: {later:04X?}...", c as u32);
    }
    assert_eq!(text::py_lower('İ').as_slice(), ['i', '\u{307}']);
    assert_eq!((text::py_lower('A').one(), text::py_lower('가').one(), text::py_lower('İ').one()), (Some('a'), Some('가'), None));
    println!("charclasses.json: {} characters lowered, {} of them not themselves", every_char().count(), python.len());
}

// ---------------------------------------------------------------- the numbers
#[test]
fn round_sum_and_float_are_pythons() {
    let numbers = common::planner("numbers.json");
    let rounds = numbers["round"].as_array().unwrap();
    for case in rounds {
        let (x, n, want) = (case[0].as_f64().unwrap(), case[1].as_u64().unwrap() as u32, case[2].as_f64().unwrap());
        assert_eq!(py_round(x, n).to_bits(), want.to_bits(), "round({x}, {n}): {} want {want}", py_round(x, n));
    }
    let sums = numbers["sum"].as_array().unwrap();
    for case in sums {
        let xs: Vec<f64> = case[0].as_array().unwrap().iter().map(|x| x.as_f64().unwrap()).collect();
        let want = case[1].as_f64().unwrap();
        assert_eq!(py_sum(xs.iter().copied()).to_bits(), want.to_bits(), "sum({xs:?}): {} want {want}", py_sum(xs.iter().copied()));
    }
    let floats = numbers["float"].as_array().unwrap();
    for case in floats {
        let text = case[0].as_str().unwrap();
        match (py_float(text), case[1].as_f64()) {
            (Ok(got), Some(want)) => assert_eq!(got.to_bits(), want.to_bits(), "float({text:?}): {got} want {want}"),
            (Err(_), None) => {}
            (got, want) => panic!("float({text:?}): {got:?}, Python: {want:?}"),
        }
    }
    // Python reads these (as an infinity, a NaN, or from digits of another script): the engine refuses them on purpose
    let refused = numbers["floatRefused"].as_array().unwrap();
    for text in refused {
        assert!(py_float(text.as_str().unwrap()).is_err(), "float({text}) should be refused");
    }
    assert!(py_round(f64::NAN, 4).is_nan() && py_round(f64::INFINITY, 4) == f64::INFINITY);
    // f"{x:.2f}": the text a sentence end's blink is seeded by
    let fixed = numbers["fixed"].as_array().unwrap();
    for case in fixed {
        let (x, n, want) = (case[0].as_f64().unwrap(), case[1].as_u64().unwrap() as usize, case[2].as_str().unwrap());
        assert_eq!(py_fixed(x, n), want, "f\"{{{x}:.{n}f}}\"");
    }
    assert!(fixed.len() > 300 && fixed.iter().any(|c| c[0].as_f64() == Some(0.125) && c[2] == "0.12"));
    assert_eq!((py_fixed(f64::NAN, 2), py_fixed(f64::INFINITY, 2), py_fixed(f64::NEG_INFINITY, 2)), ("nan".into(), "inf".into(), "-inf".into()));
    println!("numbers.json: {} rounds, {} sums, {} texts read and {} refused, {} written with fixed digits", rounds.len(), sums.len(), floats.len(), refused.len(), fixed.len());
}

// ---------------------------------------------------------------- the text rules, one by one
#[test]
fn each_text_rule_answers_as_the_actors() {
    let shared = common::shared();
    let rules = &shared.rules;
    let cases = common::planner("texts.json");
    let cases = cases.as_array().unwrap();
    let (mut links, mut laughs, mut raising) = (0, 0, 0);
    for case in cases {
        let line = case["text"].as_str().unwrap();
        let t = chars(&case["text"]);
        let tag = format!("{line:?}");
        let want_split: Vec<Vec<char>> = case["split"].as_array().unwrap().iter().map(chars).collect();
        assert_eq!(text::tag_split(&t), want_split, "{tag} TAG.split");
        let shielded = text::shield(rules, &t);
        assert_eq!(shielded, chars(&case["shield"]), "{tag} shield");
        assert_eq!(text::unshield(rules, &shielded), chars(&case["unshield"]), "{tag} unshield");
        assert_eq!(text::links(&t), pairs(&case["links"]), "{tag} LINK");
        assert_eq!(text::laugh_runs(&t), pairs(&case["laughs"]), "{tag} LAUGH_RUN");
        assert_eq!(text::love_end(&t), case["love"].as_bool().unwrap(), "{tag} LOVE_END");
        let says: Vec<&str> = text::KEYWORD_GUARDS.iter().map(|(word, _)| *word).filter(|word| text::says(word, &t)).collect();
        assert_eq!(says, case["says"].as_array().unwrap().iter().map(|w| w.as_str().unwrap()).collect::<Vec<_>>(), "{tag} says");
        assert_eq!(text::first_word(&t), case["first"].as_str().unwrap(), "{tag} first_word");
        let syllables: Vec<u64> = text::syllable_chars(rules, &t).iter().map(|i| *i as u64).collect();
        assert_eq!(syllables, case["syllables"].as_array().unwrap().iter().map(|i| i.as_u64().unwrap()).collect::<Vec<_>>(), "{tag} syllable_chars");
        assert_eq!(plain(rules, &t), case["plain"].as_bool().unwrap(), "{tag} plain");
        let (felt, level) = classify(rules, &t);
        same_mix(&felt.0, &case["classify"][0], &format!("{tag} classify"));
        assert_eq!(level.to_bits(), case["classify"][1].as_f64().unwrap().to_bits(), "{tag} classify: {level}");
        let points: Vec<(String, usize)> = rules.keywords.iter().filter_map(|(feel, _)| Some((feel.clone(), point_of(rules, &t, feel)?))).collect();
        let want_points: Vec<(String, usize)> = case["points"].as_array().unwrap().iter().map(|p| (p[0].as_str().unwrap().to_string(), p[1].as_u64().unwrap() as usize)).collect();
        assert_eq!(points, want_points, "{tag} point_of");
        let emoji = emoji_feeling(rules, &t).unwrap();
        match (&emoji, case["emoji"].as_array()) {
            (Some((face, act, level)), Some(want)) => {
                assert_eq!((face.as_str(), act.as_str(), level.to_bits()), (want[0].as_str().unwrap(), want[1].as_str().unwrap(), want[2].as_f64().unwrap().to_bits()), "{tag} emoji_feeling")
            }
            (None, None) => {}
            _ => panic!("{tag} emoji_feeling: {emoji:?} want {}", case["emoji"]),
        }
        let keys: Vec<String> = interjection_keys(rules, &t).iter().map(|k| k.iter().collect()).collect();
        assert_eq!(keys, case["interjectionKeys"].as_array().unwrap().iter().map(|k| k.as_str().unwrap().to_string()).collect::<Vec<_>>(), "{tag} interjection_keys");
        let said = interjection_feeling(rules, &t).unwrap();
        match (&said, case["interjection"].as_array()) {
            (Some((face, act, level)), Some(want)) => {
                assert_eq!((face.as_str(), act.as_str(), level.to_bits()), (want[0].as_str().unwrap(), want[1].as_str().unwrap(), want[2].as_f64().unwrap().to_bits()), "{tag} interjection_feeling")
            }
            (None, None) => {}
            _ => panic!("{tag} interjection_feeling: {said:?} want {}", case["interjection"]),
        }
        // where Python raises (a tag without a name, a level that is no number), an error; else the rules' gestures
        match case["raises"].as_str() {
            Some(error) => {
                assert!(parse_line(rules, line, None, None, None, None).is_err(), "{tag}: Python raises {error}");
                assert!(rule_gestures(rules, line).is_err(), "{tag}: Python raises {error}");
                raising += 1;
            }
            None => {
                let want: Vec<Option<String>> = case["gestures"].as_array().unwrap().iter().map(|g| g.as_str().map(String::from)).collect();
                assert_eq!(rule_gestures(rules, line).unwrap(), want, "{tag} rule_gestures");
            }
        }
        links += !case["links"].as_array().unwrap().is_empty() as usize;
        laughs += !case["laughs"].as_array().unwrap().is_empty() as usize;
    }
    assert!(cases.len() > 2000 && links > 20 && laughs > 100 && raising >= 3);
    println!("texts.json: {} texts, {links} with links, {laughs} with laughs, {raising} that Python raises on", cases.len());
}

// ---------------------------------------------------------------- the recipes, the ladder and the behaviors
/// One long word (a message of "ㅋ" two thousand times over) is read in a time that grows with its length, not with
/// its square: an address was looked for from each of its characters to its end.
#[test]
fn a_long_word_is_read_in_a_time_that_grows_with_its_length() {
    let shared = common::shared();
    let rules = &shared.rules;
    let read = |unit: &str, n: usize| {
        let t: Vec<char> = unit.repeat(n).chars().collect();
        let start = std::time::Instant::now();
        assert!(text::links(&t).is_empty() && text::shield(rules, &t).len() == t.len());
        let said = text::syllable_chars(rules, &t).len() + text::laugh_runs(&t).len();
        (start.elapsed(), said)
    };
    for unit in ["맘", "a", "ㅋ", "하", "1", "가나다라마바사", "x+y-z"] {
        let (short, _) = read(unit, 5_000);
        let (long, said) = read(unit, 40_000);
        // (eight times the length: by the square it would take 64 times as long)
        assert!(long < short * 24 + std::time::Duration::from_millis(60), "{unit:?} x 40,000: {long:?}, x 5,000: {short:?}");
        assert!(said > 0 || unit == "1");
    }
    // ...and an address is still found from where its name starts, once a name
    let t: Vec<char> = format!("{}@example.com 그리고 a@b.c", "kim".repeat(2_000)).chars().collect();
    assert_eq!(text::links(&t), vec![(0, 6_012), (6_017, 6_022)]);
}

#[test]
fn a_face_with_an_act_does_what_the_recipes_say() {
    let shared = common::shared();
    let rules = &shared.rules;
    let cases = common::planner("recipes.json");
    let cases = cases.as_array().unwrap();
    // (RecipeParts has no ==: two are the same when they print the same)
    let parts = |v: &Value| format!("{:?}", serde_json::from_value::<RecipeParts>(v.clone()).unwrap());
    for case in cases {
        let (face, act) = (case["face"].as_str().unwrap(), case["act"].as_str().unwrap());
        assert_eq!(format!("{:?}", recipe(rules, face, act).unwrap()), parts(&case["recipe"]), "recipe({face}, {act})");
        let m = matched(rules, face, act).unwrap();
        assert_eq!((m.face.as_str(), m.act.as_str(), m.pair), (face, act, case["matched"]["pair"].as_bool().unwrap()), "matched({face}, {act})");
        assert_eq!(format!("{:?}", m.recipe), parts(&case["matched"]["recipe"]), "matched({face}, {act}) recipe");
    }
    assert!(recipe(rules, "no_such_face", "none").is_err() && matched(rules, "no_such_face", "none").is_err());
    println!("recipes.json: {} faces with acts", cases.len());
}

#[test]
fn a_feeling_wears_and_moves_as_the_actors() {
    let shared = common::shared();
    let rules = &shared.rules;
    let cases = common::planner("feelings.json");
    let cases = cases.as_array().unwrap();
    for (k, case) in cases.iter().enumerate() {
        let (felt, level) = (mix(&case["mix"]), case["intensity"].as_f64().unwrap());
        let under = case["under"].as_array().map(|u| (mix(&u[0]), u[1].as_f64().unwrap()));
        let tag = format!("feeling {k} ({felt:?} at {level}, under {under:?})");
        same_mix(&ladder(rules, &felt, level).0, &case["ladder"], &format!("{tag} ladder"));
        same_mix(&blend(rules, &felt, level), &case["blend"], &format!("{tag} blend"));
        let b = behavior(rules, &felt, level, under.as_ref().map(|(m, l)| (m, *l))).unwrap();
        let want = case["behavior"].as_object().unwrap();
        let got: [(&str, Vec<f64>); 14] = [
            ("blink_every", b.blink_every.to_vec()), ("blink_len", vec![b.blink_len]), ("dart_every", b.dart_every.to_vec()),
            ("dart_size", vec![b.dart_size]), ("look_away", vec![b.look_away]), ("speed", vec![b.speed]), ("mouth", vec![b.mouth]),
            ("pause", vec![b.pause]), ("head", vec![b.head]), ("tremble", vec![b.tremble]), ("bob", vec![b.bob]),
            ("breath", vec![b.breath]), ("breath_depth", vec![b.breath_depth]), ("lean", vec![b.lean]),
        ];
        assert_eq!(want.len(), got.len() + 1, "{tag}: the Behavior's fields");
        for (name, values) in got {
            let wanted: Vec<f64> = match &want[name] {
                Value::Array(pair) => pair.iter().map(|v| v.as_f64().unwrap()).collect(),
                one => vec![one.as_f64().unwrap()],
            };
            assert_eq!(values.iter().map(|v| v.to_bits()).collect::<Vec<_>>(), wanted.iter().map(|v| v.to_bits()).collect::<Vec<_>>(), "{tag} {name}: {values:?} want {wanted:?}");
        }
        let look: Option<Vec<f64>> = want["look_to"].as_array().map(|to| to.iter().map(|v| v.as_f64().unwrap()).collect());
        assert_eq!(b.look_to.map(|to| to.to_vec()), look, "{tag} look_to");
    }
    assert!(cases.len() >= 500);
    println!("feelings.json: {} feelings (ladder, blend, behavior)", cases.len());
}
