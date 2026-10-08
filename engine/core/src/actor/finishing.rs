//! Once the lines are laid (pipeline/acting.py: perform, 2105-2189): the face goes back to rest, the plan gets its
//! length, the feelings' poses become curves, and the eyes get their rhythm over the whole of it: blinks, small darts,
//! and the drifts of a face held still. Their random numbers are seeded by the first line's text (+1, +2, +3), drawn
//! in time order.
use super::{check_time, input, rules_error, Stage};
use crate::curves::Curves;
use crate::feeling::Mix;
use crate::performance::{check_duration, out_of_range, times_in_range, Alive, Clip, Parts, Performance, MAX_KEYS};
use crate::pynum::{py_div, py_fixed, py_max, py_min, py_sum};
use crate::pyrandom::{seed_of, PyRandom};
use crate::rules::Behavior;
use crate::EngineError;
use std::collections::BTreeMap;

/// A blink's lid over time: (s x how slow the feeling blinks, how far shut): shut a frame or more.
const BLINK: [(f64, f64); 6] = [(0.0, 0.0), (0.05, 0.5), (0.08, 1.0), (0.12, 1.0), (0.16, 0.5), (0.22, 0.0)];

/// The order of two times, neither a NaN (`in_time` has seen to it): Python's `<`, under which -0.0 and 0.0 are one
/// time and stay in the order they came.
fn by_time(a: &f64, b: &f64) -> std::cmp::Ordering {
    a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal)
}

/// Times that are to be sorted are numbers: a NaN among them has no place in an order (and the sort may panic on one).
fn in_time(what: &str, mut times: impl Iterator<Item = f64>) -> Result<(), EngineError> {
    if times.all(f64::is_finite) {
        return Ok(());
    }
    Err(input(format!("{what} at a time that is not a number")))
}

/// Python's `sorted(times)` of floats.
fn sorted(what: &str, mut times: Vec<f64>) -> Result<Vec<f64>, EngineError> {
    in_time(what, times.iter().copied())?;
    times.sort_by(by_time);
    Ok(times)
}

/// `mood_at`: the Behavior from the last of the moods (sorted by time) that began at or before `at`.
fn mood_at(moods: &[(f64, Behavior)], at: f64) -> Result<&Behavior, EngineError> {
    let k = moods.partition_point(|(from, _)| *from <= at).saturating_sub(1); // max(0, bisect_right - 1)
    moods.get(k).map(|(_, mood)| mood).ok_or_else(|| input("no mood to act in"))
}

/// acting.py: perform (2105-2123). The lines are laid: the face goes back to rest (once a gesture's or an effect's
/// parts are off it), and the plan's own length is known: to the end of its last words, gesture, mark and effect.
/// A script's "until" (as long as the other avatar's plan) can only make it longer: `finish` is given the greater.
pub(super) fn rest(stage: &mut Stage) -> Result<f64, EngineError> {
    let rules = stage.rules;
    let t = stage.t;
    check_time("the last line ends", t)?;
    // back to the rest face (once a gesture's effects on the face are gone: the lids came down over dizzy spirals)
    // the pupils and what takes their place swap under a blink (hearts for eyes): the lids shut then
    for e in &stage.effects {
        if rules.effect_hides.contains(&e.name) {
            let (on, off) = (e.start + rules.effect_ease / 2.0, e.end - rules.effect_ease / 2.0);
            stage.swaps.extend([on - 0.1, off - 0.1]);
            stage.covered.push((on + 0.5, off - 0.3)); // and no blink over them meanwhile
        }
    }
    let rest_at = [t + 0.3].into_iter()
        .chain(stage.covered.iter().map(|(_, b)| b + rules.ease_in))
        .chain(stage.effects.iter().map(|e| e.end))
        .reduce(py_max).unwrap_or(t + 0.3);
    stage.emotion_to(Vec::new(), rest_at);
    stage.mood_from(&Mix::default(), 0.0, rest_at, None)?;
    let mut duration = py_max(t + rules.end_rest + 0.3, rest_at + rules.end_rest);
    if let Some(last) = stage.gestures.last() {
        // a gesture plays to its end, back at rest
        duration = py_max(duration, last.start + stage.gesture_length(&last.name)? + 0.3);
    }
    for (start, name) in &stage.marks {
        // and a mark to its end
        let clip = rules.mark_info.get(name).ok_or_else(|| rules_error(format!("shared.json: rules.markInfo has no {name}")))?;
        duration = py_max(duration, start + clip.frames as f64 / clip.fps + 0.2);
    }
    Ok(stage.effects.iter().map(|e| e.end + 0.3).fold(duration, py_max))
}

/// acting.py: perform (2125-2189). The stage's layers finished over `duration` s (its own length from `rest`, or a
/// longer one) and made the plan: the feelings' curves, the blinks, the eyes' darts, the drifts.
pub(super) fn finish(mut stage: Stage, duration: f64) -> Result<Performance, EngineError> {
    let rules = stage.rules;
    // (the passes below go over the whole length: one a plan may not have is refused before them)
    check_duration(duration)?;
    let swaps = std::mem::take(&mut stage.swaps);

    // the emotion curves: ease from one pose into the next; a pose held long settles a little
    let mut targets = std::mem::take(&mut stage.targets);
    in_time("a face is worn", targets.iter().map(|(at, _)| *at))?;
    targets.sort_by(|a, b| by_time(&a.0, &b.0));
    let mut prev: Vec<(String, f64)> = Vec::new();
    let of = |pose: &[(String, f64)], ch: &str| pose.iter().find(|(c, _)| c == ch).map_or(0.0, |(_, v)| *v);
    for (i, (at, pose)) in targets.iter().enumerate() {
        let nxt = targets.get(i + 1).map_or(duration, |next| next.0);
        let start = match i.checked_sub(1).and_then(|p| targets.get(p)) {
            None => at - rules.ease_in,
            Some(before) => py_max(at - rules.ease_in, before.0 + 0.01),
        };
        // (`set(pose) | set(prev)`: each channel once, in any order; a channel's keys are its own)
        let both = pose.iter().chain(prev.iter().filter(|(ch, _)| !pose.iter().any(|(c, _)| c == ch)));
        for (ch, _) in both {
            stage.emo.add(ch, start, of(&prev, ch));
            stage.emo.add(ch, *at, of(pose, ch));
        }
        prev = pose.clone();
        if nxt - rules.ease_in - at > rules.settle_after + rules.settle_over {
            // settling on its own clock, not the next pose's
            for (ch, v) in pose {
                stage.emo.add(ch, at + rules.settle_after, *v);
                stage.emo.add(ch, at + rules.settle_after + rules.settle_over, v * rules.settle_to);
            }
            prev = pose.iter().map(|(ch, v)| (ch.clone(), v * rules.settle_to)).collect();
        }
    }

    let mut moods = std::mem::take(&mut stage.moods);
    in_time("a feeling moves the eyes", moods.iter().map(|(from, _)| *from))?;
    moods.sort_by(|a, b| by_time(&a.0, &b.0));
    // blinks: as often and as slow as the feeling blinks, and with the big gaze shifts and the sentence ends (not
    // twice in 0.8 s, not over a wink's lid)
    // (a sentence end blinks as often as the feeling blinks: half the time at the neutral's pace, never in a glare)
    let neutral = rules.behaviors.get("neutral").ok_or_else(|| rules_error("shared.json: rules.BEHAVIORS has no neutral"))?;
    let mut ends_blink = Vec::new();
    for &e in &stage.sentence_ends {
        // >1: blinks more
        let pace = py_div(py_sum(neutral.blink_every), py_sum(mood_at(&moods, e)?.blink_every))?;
        if pace < 0.0 {
            return Err(input("a feeling too strong to blink by"));
        }
        let end_chance = py_min(0.9, 0.5 * pace.powf(1.5));
        if PyRandom::new(seed_of(&format!("end {}", py_fixed(e, 2)))).random() < end_chance {
            ends_blink.push(e);
        }
    }
    let mut wanted = sorted("the eyes move", stage.gaze_shifts.iter().copied().chain(ends_blink).collect())?;
    wanted.dedup(); // (`sorted(set(...))`)
    let seed = stage.seed;
    let mut rng = PyRandom::new(seed + 1); // in time order: what comes later changes nothing before it
    let mut k = 1.2 + rng.random();
    while k < duration - 0.5 {
        wanted.push(k);
        let [lo, hi] = mood_at(&moods, k)?.blink_every;
        let step = lo + (hi - lo) * rng.random();
        // (Python would never end on a time that does not go on: a feeling far stronger than a feeling is)
        if step.is_nan() || step <= 0.0 || wanted.len() > MAX_KEYS {
            return Err(input("a feeling too strong to blink by"));
        }
        k += step;
    }
    // the onsets' blinks first, then the others where there is room (0.8 s apart)
    let mut placed: Vec<f64> = swaps.into_iter().filter(|at| 0.1 < *at && *at < duration - 0.3).collect();
    // (the winks are read from the accents here, before the plan is checked whole: the accents' times are checked
    // first, as Performance::new checks every layer's before it makes a track of them)
    if !times_in_range(&stage.accent) {
        return Err(out_of_range());
    }
    stage.accent.prepare();
    for at in sorted("a feeling comes on", stage.onsets.clone())?.into_iter().chain(sorted("the eyes blink", wanted)?) {
        if placed.iter().any(|p| (at - p).abs() < 0.8) || !(0.2 < at && at < duration - 0.3) {
            continue;
        }
        if [0.0, 0.1, 0.2].iter().any(|dt| stage.accent.value("wink", at + dt) > 0.01) || stage.covered.iter().any(|(a, b)| a - 0.3 < at && at < *b) {
            continue;
        }
        placed.push(at);
    }
    for at in placed {
        let slow = mood_at(&moods, at)?.blink_len;
        for (dt, v) in BLINK {
            stage.blinks.add("blink", at + dt * slow, v);
        }
    }
    // saccades: small darts of the eyes, held a while (the gaze is never quite still); frequent and wide when scared,
    // slow and small when staring or tired
    let mut rng = PyRandom::new(seed + 2);
    let mut k = 0.6;
    let mut darts = 0;
    while k < duration {
        let m = mood_at(&moods, k)?;
        let (dx, dy) = (rng.uniform(-0.08, 0.08) * m.dart_size, rng.uniform(-0.06, 0.06) * m.dart_size);
        stage.sacc.add("gaze_x", k, dx);
        stage.sacc.add("gaze_y", k, dy);
        let from = k;
        k += 0.03;
        stage.sacc.add("gaze_x", k, dx);
        stage.sacc.add("gaze_y", k, dy);
        k += rng.uniform(m.dart_every[0], m.dart_every[1]);
        darts += 1;
        if k.is_nan() || k <= from || darts > MAX_KEYS {
            return Err(input("a feeling too strong for the eyes to dart by"));
        }
    }
    for ch in ["gaze_x", "gaze_y"] {
        stage.sacc.add(ch, duration, 0.0);
    }
    // the drifts: two slow waves each, at periods of their own
    let mut rng = PyRandom::new(seed + 3);
    let mut alive = Vec::with_capacity(rules.alive.len());
    for drift in &rules.alive {
        let periods = vec![rng.uniform(rules.alive_period[0], rules.alive_period[1]), rng.uniform(rules.alive_period[0], rules.alive_period[1])];
        let phases = vec![rng.uniform(0.0, 2.0 * std::f64::consts::PI), rng.uniform(0.0, 2.0 * std::f64::consts::PI)];
        alive.push(Alive { channel: drift.channel.clone(), amplitude: drift.amplitude, periods, phases, lifted: drift.only_up });
    }
    let layers: BTreeMap<String, Curves> = [
        ("emotion", stage.emo), ("accent", stage.accent), ("gaze", stage.gaze), ("look", stage.look), ("blink", stage.blinks),
        ("mouth", stage.mouth), ("head", stage.head), ("saccade", stage.sacc), ("body", stage.body),
    ].into_iter().map(|(name, curves)| (name.to_string(), curves)).collect();
    Performance::new(Parts {
        duration,
        layers,
        alive,
        gestures: stage.gestures,
        marks: stage.marks.into_iter().map(|(start, name)| Clip { start, name, size: 1.0 }).collect(),
        effects: stage.effects,
        lines: stage.lines.into_iter().map(|said| said.line).collect(),
    })
}
