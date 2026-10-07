//! An acting layer's curves (pipeline/acting.py `Curves`): per channel a base track laid out in order plus any
//! number of gesture tracks, which add up. Keys join with a monotone cubic (Fritsch-Carlson): the value flows
//! through a key at the speed of the moves around it and never overshoots it.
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

impl Track {
    /// Keys sorted by time; keys at one time (rounded to 1e-6) leave the last one. Keys with a non-finite
    /// time or value are dropped.
    pub fn new(keys: &[(f64, f64)]) -> Track {
        let mut kept: Vec<(f64, f64)> = keys.iter().copied().filter(|(t, v)| t.is_finite() && v.is_finite()).collect();
        let first = kept.iter().copied().reduce(|a, b| if b.0 < a.0 { b } else { a });
        kept.sort_by(|a, b| a.0.total_cmp(&b.0)); // stable: of equal times the later listed stays later
        let mut by_t: Vec<(i64, f64)> = Vec::new();
        for (t, v) in kept {
            let k = (t * 1e6).round() as i64;
            match by_t.last_mut() {
                Some(last) if last.0 == k => last.1 = v,
                _ => by_t.push((k, v)),
            }
        }
        let times: Vec<f64> = by_t.iter().map(|&(k, _)| k as f64 / 1e6).collect();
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

/// A layer's curves: channel -> base track, channel -> gesture tracks.
#[derive(Debug, Clone, Default)]
pub struct Curves {
    base: BTreeMap<String, Track>,
    pulses: BTreeMap<String, Vec<Track>>,
    channels: Vec<String>,
}

impl Curves {
    pub fn new(keys: &BTreeMap<String, Vec<(f64, f64)>>, pulses: &BTreeMap<String, Vec<Vec<(f64, f64)>>>) -> Curves {
        let base: BTreeMap<String, Track> = keys.iter().map(|(c, k)| (c.clone(), Track::new(k))).collect();
        let pulses: BTreeMap<String, Vec<Track>> =
            pulses.iter().map(|(c, ts)| (c.clone(), ts.iter().map(|k| Track::new(k)).collect())).collect();
        let mut channels: Vec<String> = base.keys().chain(pulses.keys()).cloned().collect();
        channels.sort();
        channels.dedup();
        Curves { base, pulses, channels }
    }

    pub fn channels(&self) -> impl Iterator<Item = &String> {
        self.channels.iter()
    }

    /// The base track (if it has keys) plus every gesture of the channel. Before the base's first key the
    /// layer rests (0), the base easing in over the last 0.1 s.
    pub fn value(&self, channel: &str, t: f64) -> f64 {
        let mut out = 0.0;
        if let Some(track) = self.base.get(channel) {
            if let Some((first_t, first_v)) = track.first() {
                if t <= first_t {
                    let u = (1.0 - (first_t - t) / 0.1).max(0.0);
                    out += first_v * u * u * (3.0 - 2.0 * u);
                } else {
                    out += track.at(t);
                }
            }
        }
        for track in self.pulses.get(channel).into_iter().flatten() {
            out += track.at(t);
        }
        out
    }
}
