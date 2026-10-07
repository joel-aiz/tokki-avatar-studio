//! An acting plan (performance_json of pipeline/engine_bundle.py) read, and the face channels it gives at any moment:
//! acting.Performance.pose.
use crate::curves::Curves;
use crate::{ActingData, EngineError};
use serde::Deserialize;
use std::collections::BTreeMap;

pub const PERFORMANCE_FORMAT: u32 = 1;

/// The longest plan (s); a time of a plan lies in -MAX_DURATION..2 x MAX_DURATION.
pub const MAX_DURATION: f64 = 3600.0;

const EXPR: &str = "expr:";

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

#[derive(Debug, Clone, Deserialize)]
struct Alive {
    channel: String,
    amplitude: f64,
    periods: Vec<f64>,
    phases: Vec<f64>,
    lifted: bool,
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
}

#[derive(Debug, Clone)]
pub struct Performance {
    duration: f64,
    layers: BTreeMap<String, Curves>,
    alive: Vec<Alive>,
    gestures: Vec<Clip>,
    marks: Vec<Clip>,
    effects: Vec<Effect>,
    lines: Vec<Line>,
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

fn finite_pairs<'a>(pairs: impl Iterator<Item = &'a (f64, f64)>) -> bool {
    pairs.into_iter().all(|(t, v)| t.is_finite() && v.is_finite() && v.abs() <= MAX_VALUE)
}

impl Performance {
    pub fn from_json(bytes: &[u8]) -> Result<Performance, EngineError> {
        let value: serde_json::Value = serde_json::from_slice(bytes).map_err(|e| bad(e.to_string()))?;
        let version = value.get("formatVersion").and_then(|v| v.as_u64()).ok_or_else(|| bad("no formatVersion"))?;
        if version != PERFORMANCE_FORMAT as u64 {
            return Err(EngineError::UnsupportedPerformance(version.min(u32::MAX as u64) as u32));
        }
        let plan: PlanJson = serde_json::from_value(value).map_err(|e| bad(e.to_string()))?;
        if !plan.duration.is_finite() || plan.duration < 0.0 {
            return Err(bad("duration must be a number of seconds, 0 or more"));
        }
        if plan.duration > MAX_DURATION {
            return Err(bad(format!("duration is above {MAX_DURATION} s")));
        }
        let key_count: usize = plan.layers.values().map(|l| l.keys.values().map(Vec::len).sum::<usize>()
            + l.pulses.values().flatten().map(Vec::len).sum::<usize>()).sum();
        if key_count > MAX_KEYS {
            return Err(bad(format!("a plan holds at most {MAX_KEYS} keys, this one {key_count}")));
        }
        let clips = plan.gestures.len() + plan.marks.len() + plan.effects.len();
        if clips > MAX_CLIPS || plan.lines.len() > MAX_LINES {
            return Err(bad(format!("a plan holds at most {MAX_CLIPS} clips and {MAX_LINES} lines, this one {clips} and {}", plan.lines.len())));
        }
        let in_range = |t: f64| (-MAX_DURATION..=2.0 * MAX_DURATION).contains(&t);
        let times_in_range = plan.layers.values().all(|l| l.keys.values().flatten().chain(l.pulses.values().flatten().flatten()).all(|(t, _)| in_range(*t)))
            && plan.gestures.iter().all(|g| in_range(g.start))
            && plan.marks.iter().all(|m| in_range(m.start))
            && plan.effects.iter().all(|e| in_range(e.start) && in_range(e.end))
            && plan.lines.iter().all(|l| in_range(l.t0) && in_range(l.t1) && l.chars.iter().all(|(_, s)| in_range(*s)));
        if !times_in_range {
            return Err(bad(format!("a time is outside {} to {} s", -MAX_DURATION, 2.0 * MAX_DURATION)));
        }
        for (name, layer) in &plan.layers {
            let keys = layer.keys.values().flatten();
            let pulses = layer.pulses.values().flatten().flatten();
            if !finite_pairs(keys.chain(pulses)) {
                return Err(bad(format!("layer {name} holds a number that is not finite or above {MAX_VALUE}")));
            }
        }
        for a in &plan.alive {
            let ok = a.amplitude.is_finite() && a.amplitude.abs() <= MAX_VALUE && !a.periods.is_empty() && a.periods.len() == a.phases.len()
                && a.periods.iter().all(|p| p.is_finite() && *p > 0.0) && a.phases.iter().all(|f| f.is_finite());
            if !ok {
                return Err(bad(format!("alive {} needs as many phases as periods (above 0)", a.channel)));
            }
        }
        let times_ok = plan.gestures.iter().all(|g| g.start.is_finite() && (0.0..=MAX_SIZE).contains(&g.size))
            && plan.marks.iter().all(|m| m.start.is_finite())
            && plan.effects.iter().all(|e| e.start.is_finite() && e.end.is_finite())
            && plan.lines.iter().all(|l| l.t0.is_finite() && l.t1.is_finite() && l.chars.iter().all(|(_, s)| s.is_finite()));
        if !times_ok {
            return Err(bad(format!("a time is not finite or a gesture's size is not in 0 to {MAX_SIZE}")));
        }
        let layers = plan.layers.iter().map(|(n, l)| (n.clone(), Curves::new(&l.keys, &l.pulses))).collect();
        let marks = plan.marks.into_iter().map(|m| Clip { start: m.start, name: m.name, size: 1.0 }).collect();
        Ok(Performance {
            duration: plan.duration,
            layers,
            alive: plan.alive,
            gestures: plan.gestures,
            marks,
            effects: plan.effects,
            lines: plan.lines,
        })
    }

    pub fn duration(&self) -> f64 {
        self.duration
    }

    /// The body layer's curves (the breath, lean and bounce), if the plan has one.
    pub fn body(&self) -> Option<&Curves> {
        self.layers.get("body")
    }

    /// Every face channel the plan sets, with the ones the pose derives (the head and lids following the gaze):
    /// names, as "expr:<name>[@region]" for a feeling.
    pub fn channel_names(&self) -> std::collections::BTreeSet<String> {
        let mut names: std::collections::BTreeSet<String> = self.layers.iter()
            .filter(|(n, _)| n.as_str() != "body").flat_map(|(_, c)| c.channels().cloned()).collect();
        names.extend(self.alive.iter().map(|a| a.channel.clone()));
        names.extend(["head_turn", "head_nod", "lid_heavy", "eyes_wide"].map(String::from));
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
        let follow = |ch: &str| ["gaze", "look", "saccade"].iter().map(|n| self.layer_value(n, ch, back)).sum::<f64>();
        let (gx, gy) = (follow("gaze_x"), follow("gaze_y"));
        for (ch, v) in [
            ("head_turn", acting.head_follow[0] * gx),
            ("head_nod", acting.head_follow[1] * gy),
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
