//! Once the lines are laid (pipeline/acting.py: perform, 2105-2189): the face goes back to rest, the plan gets its
//! length, the feelings' poses become curves, and the eyes get their rhythm over the whole of it: blinks, small darts,
//! and the drifts of a face held still. Their random numbers are seeded by the first line's text (+1, +2, +3), drawn
//! in time order.
//!
//! Lines that arrived at a time (live.rs) are finished so that what was laid before each arrived stays: the blinks
//! are placed arrival by arrival, a dart is sized by the mood known when the one before it was made, and a face's
//! settling is decided as the plan before the next line decided it. With no arrival times every one of these is
//! Python's own pass.
use super::live::{swap_cover, swap_times};
use super::{check_time, input, rules_error, MoodFrom, Stage, BLINK_APART, COVER_AHEAD, SWAP_BLINK, WINK_AHEAD};
use crate::curves::Curves;
use crate::feeling::Mix;
use crate::performance::{check_duration, out_of_range, times_in_range, Alive, Clip, Effect, Parts, Performance, MAX_KEYS};
use crate::pynum::{py_div, py_fixed, py_max, py_min, py_sum};
use crate::pyrandom::{seed_of, PyRandom};
use crate::rules::Behavior;
use crate::EngineError;
use std::collections::BTreeMap;

/// A blink's lid over time: (s x how slow the feeling blinks, how far shut): shut a frame or more.
pub const BLINK: [(f64, f64); 6] = [(0.0, 0.0), (0.05, 0.5), (0.08, 1.0), (0.12, 1.0), (0.16, 0.5), (0.22, 0.0)];

/// s a face that has settled is held before the first face of a line joined after it begins to come in (live): the
/// settling's curve ends flat, as the plan before the line had it. Any time above a key's grain (1e-6 s) would do.
const SETTLED_HOLD: f64 = 0.01;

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

/// `mood_at`, as a plan knows it at the time `as_of` (None: knowing every line): the Behavior from the last of the
/// moods (sorted by time) that began at or before `at`, among those the plan knew then. With no arrival times every
/// mood is known from the first, and this is Python's `moods[max(0, bisect_right(times, at) - 1)]`.
fn mood_at(moods: &[MoodFrom], at: f64, as_of: Option<f64>) -> Result<&Behavior, EngineError> {
    let known = |mood: &MoodFrom| match as_of {
        Some(then) => mood.known <= then && then < mood.until,
        None => mood.until.is_infinite(),
    };
    let last = moods.partition_point(|mood| mood.from <= at).saturating_sub(1);
    // (the first is the rest every plan opens on, known from before all time)
    moods.iter().take(last + 1).rev().find(|mood| known(mood)).or(moods.first()).map(|mood| &mood.mood).ok_or_else(|| input("no mood to act in"))
}

/// acting.py: perform (2105-2123). The lines are laid: the face goes back to rest (once a gesture's or an effect's
/// parts are off it), and the plan's own length is known: to the end of its last words, gesture, mark and effect.
/// A script's "until" (as long as the other avatar's plan) can only make it longer: `finish` is given the greater.
pub(crate) fn rest(stage: &mut Stage) -> Result<f64, EngineError> {
    let rules = stage.rules;
    let t = stage.t;
    check_time("the last line ends", t)?;
    // back to the rest face (once a gesture's effects on the face are gone: the lids came down over dizzy spirals)
    let rest_at = stage.rest_time();
    // (the pupils and what takes their place swap under a blink, hearts for eyes, and no blink falls over them
    // meanwhile: `finish` lays both, each with the arrival its effect is of)
    stage.rest_to(rest_at);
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
/// longer one) and made the plan: the feelings' curves, the blinks, the eyes' darts, the drifts. `origin`: the time
/// on the app's clock the plan's 0 is at.
pub(crate) fn finish(mut stage: Stage, duration: f64, origin: f64) -> Result<Performance, EngineError> {
    let rules = stage.rules;
    // (the passes below go over the whole length: one a plan may not have is refused before them)
    check_duration(duration)?;

    // the emotion curves: ease from one pose into the next; a pose held long settles a little
    let mut targets = std::mem::take(&mut stage.targets);
    in_time("a face is worn", targets.iter().map(|target| target.at))?;
    targets.sort_by(|a, b| by_time(&a.at, &b.at));
    let mut prev: Vec<(String, f64)> = Vec::new();
    // (where the face before is: its time, and the end of its settling if it settled)
    let mut before: Option<(f64, Option<f64>)> = None;
    // (live: the face before is there later than its time, so this one may be too)
    let mut late = false;
    let of = |pose: &[(String, f64)], ch: &str| pose.iter().find(|(c, _)| c == ch).map_or(0.0, |(_, v)| *v);
    for (i, target) in targets.iter().enumerate() {
        let pose = &target.pose;
        // (a line joined to a plan that had ended at rest: the face before settles as that plan had it, by its rest)
        let nxt = targets.get(i + 1).map_or(duration, |next| next.rest_before.unwrap_or(next.at));
        let mut start = match before {
            None => target.at - rules.ease_in,
            Some((at, _)) => py_max(target.at - rules.ease_in, at + 0.01),
        };
        let mut at = target.at;
        if let (Some((_, Some(settled))), true) = (before, target.rest_before.is_some()) {
            // (...and this face comes in after that settling, the face held a moment in between as before the rest:
            // a settling that ran straight on into the next face would have another shape. Python's own next face
            // never reaches into a settling: it settles only where there is room)
            start = py_max(start, settled + SETTLED_HOLD);
        }
        // live: the first face of a line that arrived at a time (and one joined in the place of a rest) takes its
        // whole ease-in. Where the face before leaves it less room it is there later, and so are the faces after
        // it for as long as they would crowd it. (A script's faces that follow closely ease in over what is left.)
        let crowded = std::mem::take(&mut late);
        if (target.enters || target.rest_before.is_some() || crowded) && at < start + rules.ease_in {
            at = start + rules.ease_in;
            late = true;
        }
        // (`set(pose) | set(prev)`: each channel once, in any order; a channel's keys are its own)
        let both = pose.iter().chain(prev.iter().filter(|(ch, _)| !pose.iter().any(|(c, _)| c == ch)));
        for (ch, _) in both {
            stage.emo.add(ch, start, of(&prev, ch));
            stage.emo.add(ch, at, of(pose, ch));
        }
        prev = pose.clone();
        before = Some((at, None));
        if nxt - rules.ease_in - at > rules.settle_after + rules.settle_over {
            // settling on its own clock, not the next pose's
            for (ch, v) in pose {
                stage.emo.add(ch, at + rules.settle_after, *v);
                stage.emo.add(ch, at + rules.settle_after + rules.settle_over, v * rules.settle_to);
            }
            prev = pose.iter().map(|(ch, v)| (ch.clone(), v * rules.settle_to)).collect();
            // (the rest face has nothing to settle)
            before = Some((at, (!pose.is_empty()).then_some(at + rules.settle_after + rules.settle_over)));
        }
    }

    // how the eyes and the head move over time: the moods laid, and the rests of the plans that lines were joined to
    let mut moods = std::mem::take(&mut stage.moods);
    moods.append(&mut stage.rests_unlaid);
    in_time("a feeling moves the eyes", moods.iter().map(|mood| mood.from))?;
    moods.sort_by(|a, b| by_time(&a.from, &b.from));
    // blinks: as often and as slow as the feeling blinks, and with the big gaze shifts and the sentence ends (not
    // twice in 0.8 s, not over a wink's lid)
    // (a sentence end blinks as often as the feeling blinks: half the time at the neutral's pace, never in a glare)
    let neutral = rules.behaviors.get("neutral").ok_or_else(|| rules_error("shared.json: rules.BEHAVIORS has no neutral"))?;
    let mut ends_blink = Vec::with_capacity(stage.sentence_ends.len());
    for &e in &stage.sentence_ends {
        // >1: blinks more
        let pace = py_div(py_sum(neutral.blink_every), py_sum(mood_at(&moods, e, None)?.blink_every))?;
        if pace < 0.0 {
            return Err(input("a feeling too strong to blink by"));
        }
        let end_chance = py_min(0.9, 0.5 * pace.powf(1.5));
        ends_blink.push(PyRandom::new(seed_of(&format!("end {}", py_fixed(e, 2)))).random() < end_chance);
    }
    // (a live chat's seed is any number: the three streams' seeds wrap around)
    let seed = stage.seed;
    let mut rng = PyRandom::new(seed.wrapping_add(1)); // in time order: what comes later changes nothing before it
    let waits = std::mem::take(&mut stage.waits);
    let waiting = |at: f64| waits.iter().any(|(a, b)| *a <= at && at < *b);
    let mut idle = Vec::new();
    let mut k = 1.2 + rng.random();
    while k < duration - 0.5 {
        idle.push(k);
        // (waiting: more often, it stood too still)
        let [lo, hi] = if waiting(k) { rules.idle_blink_every } else { mood_at(&moods, k, None)?.blink_every };
        let step = lo + (hi - lo) * rng.random();
        // (Python would never end on a time that does not go on: a feeling far stronger than a feeling is)
        if step.is_nan() || step <= 0.0 || idle.len() > MAX_KEYS {
            return Err(input("a feeling too strong to blink by"));
        }
        k += step;
    }
    // (the winks are read from the accents here, before the plan is checked whole: the accents' times are checked
    // first, as Performance::new checks every layer's before it makes a track of them)
    if !times_in_range(&stage.accent) {
        return Err(out_of_range());
    }
    stage.accent.prepare();
    // the blinks of the eye swaps, the onsets' blinks, then the others where there is room (BLINK_APART). Python
    // places them over the whole script at once; here arrival by arrival (one arrival, before all time, when no line
    // came with a time): what the lines of an earlier arrival placed stays, and a later one's blinks find their room
    // around it. Only what the arriving lines need of the eyes (an eye swap's blink, a cover, a wink) takes the place
    // of a blink the plan before had laid for later: never of one that had begun when the lines arrived.
    // placed: (s, it hides an eye swap); covers: (from, to) s no blink falls in, of the arrivals so far
    let mut placed: Vec<(f64, bool)> = Vec::new();
    let mut covers: Vec<(f64, f64)> = Vec::new();
    let winked = |at: f64| [0.0, 0.1, WINK_AHEAD].iter().any(|dt| stage.accent.value("wink", at + dt) > 0.01);
    let under = |covers: &[(f64, f64)], at: f64| covers.iter().any(|(a, b)| a - COVER_AHEAD < at && at < *b);
    for (g, group) in stage.groups.iter().enumerate() {
        let next = stage.groups.get(g + 1);
        let until = next.map_or(f64::INFINITY, |next| next.known);
        let part = |list: &[f64], from: usize, to: Option<usize>| list.get(from..to.unwrap_or(list.len())).unwrap_or(&[]).to_vec();
        // the pupils and what takes their place swap under a blink (hearts for eyes): the lids shut then, and no
        // blink falls over them meanwhile; nor over a gesture's parts in place of the eyes
        let hides: Vec<&Effect> = stage.effects.get(group.effects..next.map_or(stage.effects.len(), |next| next.effects)).unwrap_or(&[])
            .iter().filter(|e| rules.effect_hides.contains(&e.name)).collect();
        let swaps: Vec<f64> = hides.iter().flat_map(|e| { let (on, off) = swap_times(rules, e); [on - SWAP_BLINK, off - SWAP_BLINK] })
            .filter(|at| 0.1 < *at && *at < duration - 0.3).collect();
        let own: Vec<(f64, f64)> = stage.covered.get(group.covers..next.map_or(stage.covered.len(), |next| next.covers)).unwrap_or(&[])
            .iter().copied().chain(hides.iter().map(|e| swap_cover(rules, e))).collect();
        if g > 0 {
            placed.retain(|&(at, swap)| swap || at <= group.known || !(under(&own, at) || swaps.iter().any(|s| (at - s).abs() < BLINK_APART) || winked(at)));
        }
        covers.extend(own);
        placed.extend(swaps.into_iter().map(|at| (at, true)));
        let onsets = sorted("a feeling comes on", part(&stage.onsets, group.onsets, next.map(|next| next.onsets)))?;
        let ends = stage.sentence_ends.iter().zip(&ends_blink).enumerate()
            .filter(|(i, (_, blinks))| *i >= group.ends && next.is_none_or(|next| *i < next.ends) && **blinks).map(|(_, (e, _))| *e);
        let mut wanted = sorted("the eyes move", part(&stage.gaze_shifts, group.shifts, next.map(|next| next.shifts)).into_iter().chain(ends).collect())?;
        wanted.dedup(); // (`sorted(set(...))`)
        wanted.extend(idle.iter().copied().filter(|k| group.known <= *k && *k < until));
        for at in onsets.into_iter().chain(sorted("the eyes blink", wanted)?) {
            if placed.iter().any(|(p, _)| (at - p).abs() < BLINK_APART) || !(0.2 < at && at < duration - 0.3) {
                continue;
            }
            if winked(at) || under(&covers, at) {
                continue;
            }
            placed.push((at, false));
        }
    }
    for (at, _) in placed {
        let slow = mood_at(&moods, at, None)?.blink_len * if waiting(at) { rules.idle_blink_len } else { 1.0 };
        for (dt, v) in BLINK {
            stage.blinks.add("blink", at + dt * slow, v);
        }
    }
    // saccades: small darts of the eyes, held a while (the gaze is never quite still); frequent and wide when scared,
    // slow and small when staring or tired. (The eyes ease toward a dart from the one before it: its size is by the
    // mood as it was known when the one before was made, so a line that arrives in between leaves it as it was.)
    let mut rng = PyRandom::new(seed.wrapping_add(2));
    let mut k = 0.6;
    let mut made = f64::NEG_INFINITY;
    let mut darts = 0;
    while k < duration {
        let m = mood_at(&moods, k, Some(made))?;
        let (dx, dy) = (rng.uniform(-0.08, 0.08) * m.dart_size, rng.uniform(-0.06, 0.06) * m.dart_size);
        stage.sacc.add("gaze_x", k, dx);
        stage.sacc.add("gaze_y", k, dy);
        made = k;
        k += 0.03;
        stage.sacc.add("gaze_x", k, dx);
        stage.sacc.add("gaze_y", k, dy);
        k += rng.uniform(m.dart_every[0], m.dart_every[1]);
        darts += 1;
        if k.is_nan() || k <= made || darts > MAX_KEYS {
            return Err(input("a feeling too strong for the eyes to dart by"));
        }
    }
    for ch in ["gaze_x", "gaze_y"] {
        stage.sacc.add(ch, duration, 0.0);
    }
    // the drifts: two slow waves each, at periods of their own
    let mut rng = PyRandom::new(seed.wrapping_add(3));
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
        marks: stage.marks.into_iter().map(|(start, name)| Clip { start, name, size: 1.0, whole: false, until: None }).collect(),
        effects: stage.effects,
        lines: stage.lines.into_iter().map(|said| said.line).collect(),
        origin,
    })
}
