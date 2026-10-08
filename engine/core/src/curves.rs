//! An acting layer's curves (pipeline/acting.py `Curves`): per channel a base track laid out in order plus any
//! number of gesture tracks, which add up. Keys join with a monotone cubic (Fritsch-Carlson): the value flows
//! through a key at the speed of the moves around it and never overshoots it.
use crate::pynum::py_round;
use std::collections::BTreeMap;

/// One track of keys, prepared once for monotone cubic Hermite interpolation.
#[derive(Debug, Clone, Default)]
pub struct Track {
    times: Vec<f64>,
    values: Vec<f64>,
    slopes: Vec<f64>,
    /// The earliest key as given (its time not rounded; of equal times the first one listed).
    first: Option<(f64, f64)>,
}

/// `round(t, 6)` of a key's time, as acting._monotone rounds it (Python's: the nearest decimal to the exact value).
/// A time times a million that is not within a millionth of a half rounds the same whichever way it is done, so
/// only the others are rounded through the decimal digits (pynum::py_round, far slower).
pub fn round6(t: f64) -> f64 {
    let p = t * 1e6;
    let off_half = (p - p.floor() - 0.5).abs();
    if p.abs() < 4e9 && off_half > 1e-6 {
        return p.round() / 1e6;
    }
    py_round(t, 6)
}

impl Track {
    /// Keys sorted by time; keys at one time (rounded to 1e-6) leave the last one. Keys with a non-finite
    /// time or value are dropped.
    pub fn new(keys: &[(f64, f64)]) -> Track {
        let mut kept: Vec<(f64, f64)> = keys.iter().copied().filter(|(t, v)| t.is_finite() && v.is_finite()).collect();
        let first = kept.iter().copied().reduce(|a, b| if b.0 < a.0 { b } else { a });
        kept.sort_by(|a, b| a.0.total_cmp(&b.0)); // stable: of equal times the later listed stays later
        let mut by_t: Vec<(f64, f64)> = Vec::new();
        for (t, v) in kept {
            let t = round6(t);
            match by_t.last_mut() {
                Some(last) if last.0 == t => last.1 = v,
                _ => by_t.push((t, v)),
            }
        }
        let times: Vec<f64> = by_t.iter().map(|&(t, _)| t).collect();
        let values: Vec<f64> = by_t.iter().map(|&(_, v)| v).collect();
        let n = times.len();
        let mut slopes = vec![0.0; n];
        if n > 1 {
            let d: Vec<f64> = (0..n - 1).map(|i| (values[i + 1] - values[i]) / (times[i + 1] - times[i])).collect();
            for i in 1..n - 1 {
                if d[i - 1] * d[i] > 0.0 {
                    let (h0, h1) = (times[i] - times[i - 1], times[i + 1] - times[i]);
                    let (w0, w1) = (2.0 * h1 + h0, h1 + 2.0 * h0);
                    slopes[i] = (w0 + w1) / (w0 / d[i - 1] + w1 / d[i]);
                }
            }
        }
        Track { times, values, slopes, first }
    }

    /// The value at `t`: held before the first key and after the last. An empty track is 0.
    pub fn at(&self, t: f64) -> f64 {
        let n = self.times.len();
        if n == 0 {
            return 0.0;
        }
        if t <= self.times[0] {
            return self.values[0];
        }
        if t >= self.times[n - 1] {
            return self.values[n - 1];
        }
        let i = self.times.partition_point(|&x| x <= t) - 1; // bisect_right - 1
        let h = self.times[i + 1] - self.times[i];
        let u = (t - self.times[i]) / h;
        (2.0 * u.powi(3) - 3.0 * u.powi(2) + 1.0) * self.values[i]
            + (u.powi(3) - 2.0 * u.powi(2) + u) * h * self.slopes[i]
            + (-2.0 * u.powi(3) + 3.0 * u.powi(2)) * self.values[i + 1]
            + (u.powi(3) - u.powi(2)) * h * self.slopes[i + 1]
    }

    /// The earliest key (time, value), or None for an empty track.
    pub fn first(&self) -> Option<(f64, f64)> {
        self.first
    }
}

/// The keys of every channel as they were laid, and the same of the gestures (each a track of its own).
pub type Keys = BTreeMap<String, Vec<(f64, f64)>>;
pub type Pulses = BTreeMap<String, Vec<Vec<(f64, f64)>>>;

/// The tracks of a layer, prepared from its keys.
#[derive(Debug, Clone, Default)]
struct Ready {
    base: BTreeMap<String, Track>,
    pulses: BTreeMap<String, Vec<Track>>,
}

/// The base track (if it has keys) plus every gesture. Before the base's first key the layer rests (0), the base
/// easing in over the last 0.1 s.
fn value_of<'a>(base: Option<&Track>, pulses: impl Iterator<Item = &'a Track>, t: f64) -> f64 {
    let mut out = 0.0;
    if let Some(track) = base {
        if let Some((first_t, first_v)) = track.first() {
            if t <= first_t {
                let u = (1.0 - (first_t - t) / 0.1).max(0.0);
                out += first_v * u * u * (3.0 - 2.0 * u);
            } else {
                out += track.at(t);
            }
        }
    }
    for track in pulses {
        out += track.at(t);
    }
    out
}

/// A layer's curves: channel -> base track, channel -> gesture tracks. The keys are kept as they were laid (a plan
/// is written from them: Performance::to_json); the tracks read by `value` are prepared from them.
#[derive(Debug, Clone)]
pub struct Curves {
    keys: Keys,
    pulses: Pulses,
    /// the channels' names in order
    channels: Vec<String>,
    /// how many keys there are, the gestures' among them
    count: usize,
    /// the earliest time of a key added since `mark_low` (none: +inf)
    low: f64,
    /// None once a key is added, until `prepare`: `value` then makes the channel's tracks at every call
    ready: Option<Ready>,
}

impl Default for Curves {
    /// A layer with no keys.
    fn default() -> Curves {
        Curves::laid(Keys::new(), Pulses::new())
    }
}

impl Curves {
    pub fn new(keys: &Keys, pulses: &Pulses) -> Curves {
        let mut curves = Curves::laid(keys.clone(), pulses.clone());
        curves.prepare();
        curves
    }

    /// A layer of these keys with no track made of them yet (`prepare` makes them): for keys that are still to be
    /// checked, since making a track rounds every key's time.
    pub fn laid(keys: Keys, pulses: Pulses) -> Curves {
        let mut channels: Vec<String> = keys.keys().chain(pulses.keys()).cloned().collect();
        channels.sort();
        channels.dedup();
        let count = keys.values().map(Vec::len).sum::<usize>() + pulses.values().flatten().map(Vec::len).sum::<usize>();
        Curves { keys, pulses, channels, count, low: f64::INFINITY, ready: None }
    }

    /// From here on the earliest time a key is added at is kept (`low`).
    pub fn mark_low(&mut self) {
        self.low = f64::INFINITY;
    }

    /// The earliest time of a key added since `mark_low` (+inf if none was).
    pub fn low(&self) -> f64 {
        self.low
    }

    /// How many keys the layer holds, its gestures' among them.
    pub fn key_count(&self) -> usize {
        self.count
    }

    /// Are the tracks made (`value` reads them), or would `value` make the channel's own at every call?
    pub fn is_prepared(&self) -> bool {
        self.ready.is_some()
    }

    /// A channel's first key or gesture: its name among the channels'.
    fn named(&mut self, channel: &str) {
        if let Err(at) = self.channels.binary_search_by(|c| c.as_str().cmp(channel)) {
            self.channels.insert(at, channel.to_string());
        }
    }

    /// acting.py: Curves.add (770). A key of the channel's base track, after the ones laid before.
    pub fn add(&mut self, channel: &str, t: f64, value: f64) {
        match self.keys.get_mut(channel) {
            Some(keys) => keys.push((t, value)),
            None => {
                self.keys.insert(channel.to_string(), vec![(t, value)]);
                self.named(channel);
            }
        }
        self.count += 1;
        self.low = self.low.min(t);
        self.ready = None;
    }

    /// acting.py: Curves.pulse (773). A gesture: keys (s from t0, value), 0 before and after unless its ends say
    /// otherwise.
    pub fn pulse(&mut self, channel: &str, t0: f64, keys: &[(f64, f64)]) {
        let track: Vec<(f64, f64)> = keys.iter().map(|&(dt, v)| (t0 + dt, v)).collect();
        self.count += track.len();
        self.low = track.iter().fold(self.low, |low, (t, _)| low.min(*t));
        match self.pulses.get_mut(channel) {
            Some(tracks) => tracks.push(track),
            None => {
                self.pulses.insert(channel.to_string(), vec![track]);
                self.named(channel);
            }
        }
        self.ready = None;
    }

    /// The tracks made of the keys, once: `value` reads them until a key is added.
    pub fn prepare(&mut self) {
        if self.ready.is_none() {
            let base = self.keys.iter().map(|(c, k)| (c.clone(), Track::new(k))).collect();
            let pulses = self.pulses.iter().map(|(c, ts)| (c.clone(), ts.iter().map(|k| Track::new(k)).collect())).collect();
            self.ready = Some(Ready { base, pulses });
        }
    }

    /// The base keys of every channel, as laid.
    pub fn keys(&self) -> &Keys {
        &self.keys
    }

    /// The gestures of every channel, as laid.
    pub fn pulses(&self) -> &Pulses {
        &self.pulses
    }

    pub fn channels(&self) -> impl Iterator<Item = &String> {
        self.channels.iter()
    }

    /// The base track (if it has keys) plus every gesture of the channel. Before the base's first key the
    /// layer rests (0), the base easing in over the last 0.1 s.
    pub fn value(&self, channel: &str, t: f64) -> f64 {
        match &self.ready {
            Some(ready) => value_of(ready.base.get(channel), ready.pulses.get(channel).into_iter().flatten(), t),
            None => {
                let base = self.keys.get(channel).map(|keys| Track::new(keys));
                let pulses: Vec<Track> = self.pulses.get(channel).into_iter().flatten().map(|keys| Track::new(keys)).collect();
                value_of(base.as_ref(), pulses.iter(), t)
            }
        }
    }
}
