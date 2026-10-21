//! An acting plan (performance_json of pipeline/engine_bundle.py) read or made by the planner (actor::perform), written
//! again as it is read, and the face channels it gives at any moment: acting.Performance.pose.
use crate::curves::{round6, Curves};
use crate::{ActingData, EngineError};
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::BTreeMap;

pub const PERFORMANCE_FORMAT: u32 = 1;

/// The longest plan (s); a time of a plan lies in -MAX_DURATION..2 x MAX_DURATION.
pub const MAX_DURATION: f64 = 3600.0;

/// The start of a face channel that is a feeling's expression (face_channels.EXPR): "expr:<name>[@region]".
pub(crate) const EXPR: &str = "expr:";

#[derive(Debug, Clone, Deserialize)]
pub struct Line {
    pub speaker: String,
    pub text: String,
    pub line: u32,
    pub t0: f64,
    pub t1: f64,
    /// [n, s]: from s seconds the first n characters are said.
    pub chars: Vec<(u32, f64)>,
}

/// A gesture (or mark, with size 1) played from `start`.
#[derive(Debug, Clone, Deserialize)]
pub struct Clip {
    pub start: f64,
    pub name: String,
    #[serde(default = "one")]
    pub size: f64,
    /// an emotion motion played whole (acting.Performance.wholes): its face goes over the acting's (body.rs), till
    /// `until` (s the next face comes on) if it has one
    #[serde(default)]
    pub whole: bool,
    #[serde(default)]
    pub until: Option<f64>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Effect {
    pub start: f64,
    pub end: f64,
    pub name: String,
}

fn one() -> f64 {
    1.0
}

/// A channel a held face drifts by (acting.ALIVE): slow waves of these periods (s) and phases, added up.
#[derive(Debug, Clone, Deserialize)]
pub struct Alive {
    pub channel: String,
    pub amplitude: f64,
    pub periods: Vec<f64>,
    pub phases: Vec<f64>,
    /// only up from rest
    pub lifted: bool,
}

#[derive(Debug, Clone, Deserialize, Default)]
struct LayerJson {
    #[serde(default)]
    keys: BTreeMap<String, Vec<(f64, f64)>>,
    #[serde(default)]
    pulses: BTreeMap<String, Vec<Vec<(f64, f64)>>>,
}

#[derive(Debug, Clone, Deserialize)]
struct Mark {
    start: f64,
    name: String,
}

#[derive(Debug, Clone, Deserialize)]
struct PlanJson {
    duration: f64,
    #[serde(default)]
    layers: BTreeMap<String, LayerJson>,
    #[serde(default)]
    alive: Vec<Alive>,
    #[serde(default)]
    gestures: Vec<Clip>,
    #[serde(default)]
    marks: Vec<Mark>,
    #[serde(default)]
    effects: Vec<Effect>,
    #[serde(default)]
    lines: Vec<Line>,
    #[serde(default)]
    origin: f64,
}

#[derive(Debug, Clone)]
pub struct Performance {
    /// the time on the app's clock the plan's 0 is at (a live chat's plans: Chat::plans; else 0)
    origin: f64,
    duration: f64,
    layers: BTreeMap<String, Curves>,
    alive: Vec<Alive>,
    gestures: Vec<Clip>,
    marks: Vec<Clip>,
    effects: Vec<Effect>,
    lines: Vec<Line>,
}

/// What a plan is made of, for one made in code (`Performance::new`): acting.Performance's fields.
#[derive(Debug, Clone, Default)]
pub struct Parts {
    pub duration: f64,
    /// layer name -> its curves ("body": the breath, the lean and the bounce)
    pub layers: BTreeMap<String, Curves>,
    pub alive: Vec<Alive>,
    pub gestures: Vec<Clip>,
    /// (their size is 1)
    pub marks: Vec<Clip>,
    pub effects: Vec<Effect>,
    pub lines: Vec<Line>,
    /// the time on the app's clock the plan's 0 is at (0 but for a live chat's plans)
    pub origin: f64,
}

fn bad(msg: impl Into<String>) -> EngineError {
    EngineError::Performance(msg.into())
}

/// `t` inside 0..=duration (NaN is 0).
pub fn clamp_time(t: f64, duration: f64) -> f64 {
    if t.is_nan() {
        return 0.0;
    }
    t.max(0.0).min(duration.max(0.0))
}

/// The largest value of a key, a pulse or an alive amplitude, and of a gesture's size (0..=MAX_SIZE): a value beyond
/// these would reach the drawing as a control that is not finite.
pub const MAX_VALUE: f64 = 1e6;
pub const MAX_SIZE: f64 = 4.0;
/// The most keys (with the pulses') a plan holds, and the most clips (gestures, marks and effects) and lines.
pub const MAX_KEYS: usize = 200_000;
pub const MAX_CLIPS: usize = 10_000;
pub const MAX_LINES: usize = 10_000;

/// A track's keys as Track::new lays them out: sorted by time and rounded, of keys at one time the last listed.
fn laid_out(keys: &[(f64, f64)]) -> Vec<(f64, f64)> {
    let mut kept: Vec<(f64, f64)> = keys.iter().copied().filter(|(t, v)| t.is_finite() && v.is_finite()).collect();
    kept.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut out: Vec<(f64, f64)> = Vec::new();
    for (t, v) in kept {
        let t = round6(t);
        match out.last_mut() {
            Some(last) if last.0 == t => last.1 = v,
            _ => out.push((t, v)),
        }
    }
    out
}

/// The keys of a track (as laid) that give its values from `lo` to `hi` exactly: from the key before the last one at
/// or before `lo` to the key after the first one at or after `hi`, since a key's slope reads the keys on both sides
/// of it. Keys at one time stay together and in order.
fn kept_keys(keys: &[(f64, f64)], lo: f64, hi: f64) -> Vec<(f64, f64)> {
    let laid = laid_out(keys);
    if laid.is_empty() {
        return keys.to_vec();
    }
    let first = laid.partition_point(|k| k.0 <= lo).saturating_sub(2);
    let last = (laid.partition_point(|k| k.0 < hi) + 1).min(laid.len() - 1);
    let (from, to) = (laid[first].0, laid[last].0);
    keys.iter().copied().filter(|(t, _)| (from..=to).contains(&round6(*t))).collect()
}

/// A gesture's track adds nothing from `lo` to `hi`: it is over before them and ends at 0, or starts after them at 0.
fn silent(keys: &[(f64, f64)], lo: f64, hi: f64) -> bool {
    let laid = laid_out(keys);
    match (laid.first(), laid.last()) {
        (Some(first), Some(last)) => (last.0 <= lo && last.1 == 0.0) || (first.0 >= hi && first.1 == 0.0),
        _ => true,
    }
}

fn finite_pairs<'a>(pairs: impl Iterator<Item = &'a (f64, f64)>) -> bool {
    pairs.into_iter().all(|(t, v)| t.is_finite() && v.is_finite() && v.abs() <= MAX_VALUE)
}

/// A time of a plan lies in -MAX_DURATION..=2 x MAX_DURATION (a NaN does not).
fn in_range(t: f64) -> bool {
    (-MAX_DURATION..=2.0 * MAX_DURATION).contains(&t)
}

/// Every key of a layer is at a time a plan may have: to be checked before tracks are made of the keys.
pub(crate) fn times_in_range(layer: &Curves) -> bool {
    layer.keys().values().flatten().chain(layer.pulses().values().flatten().flatten()).all(|(t, _)| in_range(*t))
}

/// The error of a time no plan may have.
pub(crate) fn out_of_range() -> EngineError {
    bad(format!("a time is outside {} to {} s", -MAX_DURATION, 2.0 * MAX_DURATION))
}

/// A plan's length: a number of seconds from 0 to MAX_DURATION.
pub(crate) fn check_duration(duration: f64) -> Result<(), EngineError> {
    if !duration.is_finite() || duration < 0.0 {
        return Err(bad("duration must be a number of seconds, 0 or more"));
    }
    if duration > MAX_DURATION {
        return Err(bad(format!("duration is above {MAX_DURATION} s")));
    }
    Ok(())
}

impl Performance {
    pub fn from_json(bytes: &[u8]) -> Result<Performance, EngineError> {
        let value: serde_json::Value = serde_json::from_slice(bytes).map_err(|e| bad(e.to_string()))?;
        let version = value.get("formatVersion").and_then(|v| v.as_u64()).ok_or_else(|| bad("no formatVersion"))?;
        if version != PERFORMANCE_FORMAT as u64 {
            return Err(EngineError::UnsupportedPerformance(version.min(u32::MAX as u64) as u32));
        }
        let plan: PlanJson = serde_json::from_value(value).map_err(|e| bad(e.to_string()))?;
        // (the keys as they are written, no track made of them: `new` makes the tracks once it has checked them)
        let layers = plan.layers.into_iter().map(|(n, l)| (n, Curves::laid(l.keys, l.pulses))).collect();
        let marks = plan.marks.into_iter().map(|m| Clip { start: m.start, name: m.name, size: 1.0, whole: false, until: None }).collect();
        Performance::new(Parts { duration: plan.duration, layers, alive: plan.alive, gestures: plan.gestures, marks, effects: plan.effects, lines: plan.lines, origin: plan.origin })
    }

    /// A plan made in code (the planner's), checked as one read from a file is: a length within MAX_DURATION, no more
    /// keys, clips and lines than a plan holds, every time and value finite and in range. The layers' tracks are made
    /// only once every check has passed (making one rounds each key's time: slow for times no plan has), so the
    /// layers are best given as laid, not prepared.
    pub fn new(parts: Parts) -> Result<Performance, EngineError> {
        let Parts { duration, mut layers, alive, gestures, mut marks, effects, lines, origin } = parts;
        marks.iter_mut().for_each(|m| m.size = 1.0);
        check_duration(duration)?;
        if !origin.is_finite() {
            return Err(bad("the plan's origin is not a time"));
        }
        let key_count: usize = layers.values().map(Curves::key_count).sum();
        if key_count > MAX_KEYS {
            return Err(bad(format!("a plan holds at most {MAX_KEYS} keys, this one {key_count}")));
        }
        let clips = gestures.len() + marks.len() + effects.len();
        if clips > MAX_CLIPS || lines.len() > MAX_LINES {
            return Err(bad(format!("a plan holds at most {MAX_CLIPS} clips and {MAX_LINES} lines, this one {clips} and {}", lines.len())));
        }
        let times_in_range = layers.values().all(times_in_range)
            && gestures.iter().all(|g| in_range(g.start) && g.until.is_none_or(in_range))
            && marks.iter().all(|m| in_range(m.start))
            && effects.iter().all(|e| in_range(e.start) && in_range(e.end))
            && lines.iter().all(|l| in_range(l.t0) && in_range(l.t1) && l.chars.iter().all(|(_, s)| in_range(*s)));
        if !times_in_range {
            return Err(out_of_range());
        }
        for (name, layer) in &layers {
            let keys = layer.keys().values().flatten();
            let pulses = layer.pulses().values().flatten().flatten();
            if !finite_pairs(keys.chain(pulses)) {
                return Err(bad(format!("layer {name} holds a number that is not finite or above {MAX_VALUE}")));
            }
        }
        for a in &alive {
            let ok = a.amplitude.is_finite() && a.amplitude.abs() <= MAX_VALUE && !a.periods.is_empty() && a.periods.len() == a.phases.len()
                && a.periods.iter().all(|p| p.is_finite() && *p > 0.0) && a.phases.iter().all(|f| f.is_finite());
            if !ok {
                return Err(bad(format!("alive {} needs as many phases as periods (above 0)", a.channel)));
            }
        }
        let times_ok = gestures.iter().all(|g| g.start.is_finite() && g.until.is_none_or(f64::is_finite) && (0.0..=MAX_SIZE).contains(&g.size))
            && marks.iter().all(|m| m.start.is_finite())
            && effects.iter().all(|e| e.start.is_finite() && e.end.is_finite())
            && lines.iter().all(|l| l.t0.is_finite() && l.t1.is_finite() && l.chars.iter().all(|(_, s)| s.is_finite()));
        if !times_ok {
            return Err(bad(format!("a time is not finite or a gesture's size is not in 0 to {MAX_SIZE}")));
        }
        layers.values_mut().for_each(Curves::prepare);
        Ok(Performance { origin, duration, layers, alive, gestures, marks, effects, lines })
    }

    /// The time on the app's clock the plan's 0 is at: a moment `now` of that clock is the plan's `now - origin`.
    /// 0 for a plan read from a file; a live chat's plans say where theirs is (Chat::plans), and it moves on when a
    /// long chat is folded.
    pub fn origin(&self) -> f64 {
        self.origin
    }

    /// A layer's value of a channel at a time of the plan (0 for a layer or a channel it has not).
    pub fn value(&self, layer: &str, channel: &str, t: f64) -> f64 {
        self.layer_value(layer, channel, t)
    }

    /// The plan as `from_json` reads it (engine_bundle.performance_json): the layers' keys and gestures as they were
    /// laid, the drifts, the gestures, marks and effects at their times, the lines.
    pub fn to_json(&self) -> Value {
        let pairs = |keys: &[(f64, f64)]| Value::Array(keys.iter().map(|(t, v)| json!([t, v])).collect());
        let layers: serde_json::Map<String, Value> = self.layers.iter().map(|(name, curves)| {
            let keys: serde_json::Map<String, Value> = curves.keys().iter().map(|(ch, keys)| (ch.clone(), pairs(keys))).collect();
            let pulses: serde_json::Map<String, Value> = curves.pulses().iter()
                .map(|(ch, tracks)| (ch.clone(), Value::Array(tracks.iter().map(|keys| pairs(keys)).collect()))).collect();
            (name.clone(), json!({"keys": keys, "pulses": pulses}))
        }).collect();
        let mut plan = json!({
            "formatVersion": PERFORMANCE_FORMAT,
            "duration": self.duration,
            "layers": layers,
            "alive": self.alive.iter().map(|a| json!({"channel": a.channel, "amplitude": a.amplitude, "periods": a.periods,
                                                      "phases": a.phases, "lifted": a.lifted})).collect::<Vec<_>>(),
            "gestures": self.gestures.iter().map(|g| {
                let mut v = json!({"start": g.start, "name": g.name, "size": g.size});
                if g.whole {
                    v["whole"] = json!(true);
                    v["until"] = json!(g.until);
                }
                v
            }).collect::<Vec<_>>(),
            "marks": self.marks.iter().map(|m| json!({"start": m.start, "name": m.name})).collect::<Vec<_>>(),
            "effects": self.effects.iter().map(|e| json!({"start": e.start, "end": e.end, "name": e.name})).collect::<Vec<_>>(),
            "lines": self.lines.iter().map(|l| json!({"speaker": l.speaker, "text": l.text, "line": l.line, "t0": l.t0, "t1": l.t1,
                                                      "chars": l.chars.iter().map(|(n, s)| json!([n, s])).collect::<Vec<_>>()})).collect::<Vec<_>>(),
        });
        // (a plan whose 0 is the clock's 0, as every plan the pipeline writes, has no "origin")
        if self.origin != 0.0 {
            plan["origin"] = json!(self.origin);
        }
        plan
    }

    /// The piece of the plan shown from `from` to `to` of the app's clock (a message's acting, to be played again):
    /// what it shows in that span is the very same, and its own 0 is at the app clock's 0 there (`starting_at` puts it
    /// where it is played). The plan's times are kept, so the breath and the drifts go on as they were; of every track
    /// only the keys the span reads are kept, the breath's from the start (its phase adds up from there), and the
    /// clips that play in it. The lines in it keep their times but not their text: a piece kept on a disk holds no
    /// words of the chat.
    pub fn cut(&self, acting: &ActingData, from: f64, to: f64) -> Result<Performance, EngineError> {
        if !(from.is_finite() && to.is_finite() && from <= to) || to - from > MAX_DURATION {
            return Err(EngineError::Input(format!("a piece is from a time to a time after it, at most {MAX_DURATION} s on")));
        }
        let (start, end) = (from - self.origin, to - self.origin);
        // the times a moment of the span reads: the regions' lags and the head following the looks back, the frames
        // the body is joined between on both sides
        let lags = acting.region_lag.values().copied().chain([acting.gaze_follow_lag,
            acting.gaze_follow_lag + f64::from(acting.follow_samples.saturating_sub(1)) * acting.follow_step]);
        let (back, ahead) = lags.fold((0.0f64, 0.0f64), |(b, a), lag| (b.max(lag), a.max(-lag)));
        let frame = 1.0 / acting.fps + 1e-3;
        let (lo, hi) = (start - back - frame, end + ahead + frame);
        let layers = self.layers.iter().map(|(name, curves)| {
            let keys = curves.keys().iter().map(|(ch, keys)| {
                let lo = if name == "body" && ch == "breath" { f64::NEG_INFINITY } else { lo };
                (ch.clone(), kept_keys(keys, lo, hi))
            }).collect();
            // (a channel whose gestures are all left out stays: a channel a plan names counts even at 0)
            let pulses = curves.pulses().iter().map(|(ch, tracks)| {
                (ch.clone(), tracks.iter().filter(|keys| !silent(keys, lo, hi)).map(|keys| kept_keys(keys, lo, hi)).collect())
            }).collect();
            (name.clone(), Curves::laid(keys, pulses))
        }).collect();
        let plays = |start: f64, frames: Option<usize>| {
            start <= hi + frame && frames.is_none_or(|n| start + n as f64 / acting.fps + frame >= lo)
        };
        let gestures = self.gestures.iter().filter(|g| {
            // (a motion played whole keeps its face on till the next face, or as long as its face lasts)
            let frames = acting.gestures.get(&g.name).and_then(|c| c.clips.iter().map(|c| c.frames).max());
            plays(g.start, frames) || (g.whole && g.start <= hi + frame && g.until.is_none_or(|u| u >= lo - frame))
        }).cloned().collect();
        let marks = self.marks.iter().filter(|m| plays(m.start, acting.marks.get(&m.name).map(|c| c.frames))).cloned().collect();
        let effects = self.effects.iter().filter(|e| e.end >= lo - frame && e.start <= hi + frame).cloned().collect();
        let lines = self.lines.iter().filter(|l| l.t1 >= start && l.t0 <= end)
            .map(|l| Line { text: String::new(), ..l.clone() }).collect();
        Performance::new(Parts { duration: self.duration, layers, alive: self.alive.clone(), gestures, marks, effects, lines,
                                 origin: self.origin - from })
    }

    /// The same plan with its 0 `seconds` later on the app's clock: a piece (`cut`) played from the moment `seconds`.
    pub fn starting_at(&self, seconds: f64) -> Result<Performance, EngineError> {
        let origin = self.origin + seconds;
        if !origin.is_finite() {
            return Err(EngineError::Input("a plan starts at a time".into()));
        }
        Ok(Performance { origin, ..self.clone() })
    }

    pub fn duration(&self) -> f64 {
        self.duration
    }

    /// The body layer's curves (the breath, lean and bounce), if the plan has one.
    pub fn body(&self) -> Option<&Curves> {
        self.layers.get("body")
    }

    /// A layer's curves by its name ("emotion", "blink", ...: the keys and gestures as they were laid), if the plan
    /// has it.
    pub fn layer(&self, name: &str) -> Option<&Curves> {
        self.layers.get(name)
    }

    /// Every face channel the plan sets, with the ones the pose derives (the head and lids following the gaze):
    /// names, as "expr:<name>[@region]" for a feeling.
    pub fn channel_names(&self) -> std::collections::BTreeSet<String> {
        let mut names: std::collections::BTreeSet<String> = self.layers.iter()
            .filter(|(n, _)| n.as_str() != "body").flat_map(|(_, c)| c.channels().cloned()).collect();
        names.extend(self.alive.iter().map(|a| a.channel.clone()));
        names.extend(["head_turn", "head_pitch", "lid_heavy", "eyes_wide"].map(String::from));
        names
    }

    pub fn lines(&self) -> &[Line] {
        &self.lines
    }

    pub fn gestures(&self) -> &[Clip] {
        &self.gestures
    }

    pub fn marks(&self) -> &[Clip] {
        &self.marks
    }

    pub fn effects(&self) -> &[Effect] {
        &self.effects
    }

    /// The line being said at t and how many of its characters are said: the last line with t0 <= t < t1.
    pub fn said(&self, t: f64) -> Option<(usize, u32)> {
        let t = clamp_time(t, self.duration);
        let i = self.lines.iter().rposition(|l| l.t0 <= t && t < l.t1)?;
        let n = self.lines[i].chars.iter().filter(|(_, s)| *s <= t).map(|(n, _)| *n).max().unwrap_or(0);
        Some((i, n))
    }

    fn layer_value(&self, layer: &str, channel: &str, t: f64) -> f64 {
        self.layers.get(layer).map_or(0.0, |c| c.value(channel, t))
    }

    /// {channel: value} at t: Performance.pose (the body layer left out).
    pub fn pose(&self, acting: &ActingData, t: f64) -> BTreeMap<String, f64> {
        // (up to one frame past the end: the actor's last frame, k / fps with k = round(duration * fps), can lie there)
        let t = clamp_time(t, self.duration + 1.0 / acting.fps);
        let mut pose: BTreeMap<String, f64> = BTreeMap::new();
        let add =|pose: &mut BTreeMap<String, f64>, key: &str, v: f64| {
            *pose.entry(key.to_string()).or_insert(0.0) += v;
        };
        for (name, curves) in &self.layers {
            if name == "body" {
                continue;
            }
            for ch in curves.channels() {
                if ch.starts_with(EXPR) && ch.contains('@') {
                    add(&mut pose, ch, curves.value(ch, t));
                    continue;
                }
                if ch.starts_with(EXPR) {
                    for (region, lag) in &acting.region_lag {
                        add(&mut pose, &format!("{ch}@{region}"), curves.value(ch, t - lag));
                    }
                    // the skin's color is the held face's, as the cheeks take it (face_channels.SKIN): what the
                    // accents pass over the face (a hidden feeling, a gesture's face) leaves it as it is
                    let lag = acting.region_lag.get("cheeks").copied().unwrap_or(0.0);
                    add(&mut pose, &format!("{ch}@skin"), if name == "emotion" { curves.value(ch, t - lag) } else { 0.0 });
                }
                add(&mut pose, ch, curves.value(ch, t));
            }
        }
        let ends = (t / acting.alive_ease).min((self.duration - t) / acting.alive_ease).min(1.0).max(0.0);
        let ends = if ends.is_nan() { 0.0 } else { ends };
        for a in &self.alive {
            let sum: f64 = a.periods.iter().zip(&a.phases).map(|(p, f)| (2.0 * std::f64::consts::PI * t / p + f).sin()).sum();
            let wave = sum / a.periods.len() as f64;
            let v = a.amplitude * ends * if a.lifted { (1.0 + wave) / 2.0 } else { wave };
            if v != 0.0 {
                add(&mut pose, &a.channel, v);
            }
        }
        let back = t - acting.gaze_follow_lag;
        let looked = |ch: &str, at: f64, layers: &[&str]| layers.iter().map(|n| self.layer_value(n, ch, at)).sum::<f64>();
        // (the lids after every move of the eyes, the small darts too)
        let gy = looked("gaze_y", back, &["gaze", "look", "saccade"]);
        // (the head over a moment, after the looks: not the small darts. acting.py FOLLOW_SAMPLES)
        let n = acting.follow_samples;
        let head = |ch: &str| (0..n).map(|j| looked(ch, back - f64::from(j) * acting.follow_step, &["gaze", "look"])).sum::<f64>() / f64::from(n);
        let (hx, hy) = (head("gaze_x"), head("gaze_y"));
        for (ch, v) in [
            ("head_turn", acting.head_follow[0] * hx),
            ("head_pitch", acting.head_follow[1] * hy),
            ("lid_heavy", acting.lid_follow[0] * gy.max(0.0)),
            ("eyes_wide", acting.lid_follow[1] * (-gy).max(0.0)),
        ] {
            if v != 0.0 {
                add(&mut pose, ch, v);
            }
        }
        pose
    }
}
