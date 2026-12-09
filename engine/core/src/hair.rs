//! The hair's ends bent as the head moves (pipeline/hair_motion.py, moved here): each bending layer's middle and end
//! lag behind where the head takes them (a damped spring driven by their acceleration, in the head's frame, cut softly
//! to its reach, eased to rest over the last frames), and a gust may blow them once (in a fixed motion only: acting
//! has no wind). Frame 0 and the last frame are the rest, as in Python; a run taken over from another (a swap) starts
//! from that one's spring instead and keeps no rest at its first frame (the engine's own rule: engine/README.md).
//!
//! The spring is worked out from the front, as far as the frame shown needs (`HairRun::advance`): a step reads only
//! what came before, so worked out in pieces it is the same as at once.
use crate::assemble::{Scene, SceneHair};
use crate::bundle::{Bone, HairRules, PartSettings, Span};
use std::collections::HashMap;
use std::sync::Arc;

pub type Mat3 = [[f64; 3]; 3];

const IDENTITY: Mat3 = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]];

/// A point's spring as it stands before a step: its lag behind the head's place (px, in the head's frame) and its
/// speed.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct Spring {
    pub lag: [f64; 2],
    pub vel: [f64; 2],
}

fn per(rules: &HairRules) -> usize { rules.per() }
fn half(rules: &HairRules) -> usize { rules.half() }

/// The number of times the spring reads the head at over a motion of `frames` (hair_motion._grid): every STEP from
/// -PROBE to frames + PROBE.
pub fn grid_len(frames: usize, rules: &HairRules) -> usize { frames * per(rules) + 2 * half(rules) + 1 }

/// The frame (held within 0..frames) of the grid's g-th time.
pub fn grid_time(g: usize, frames: usize, rules: &HairRules) -> f64 {
    (g as f64 * rules.STEP - half(rules) as f64 * rules.STEP).clamp(0.0, frames as f64)
}

fn mul(a: &Mat3, b: &Mat3) -> Mat3 {
    let mut m = [[0.0; 3]; 3];
    for i in 0..3 {
        for j in 0..3 {
            m[i][j] = a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j];
        }
    }
    m
}

/// A bone's world matrix (hair_motion._world at one time): its chain from the root, each bone moved by `value`
/// ([tx, ty, rotate degrees, sx, sy]) about its pivot.
pub fn world_of(bones: &HashMap<String, Bone>, bone: &str, value: &dyn Fn(&str) -> [f64; 5]) -> Mat3 {
    let mut chain = Vec::new();
    let mut at = Some(bone.to_string());
    while let Some(name) = at {
        let Some(b) = bones.get(&name) else { break };
        if chain.len() > bones.len() {
            break; // (a cycle: the bundle refuses one, this only stops)
        }
        at = b.parent.clone();
        chain.push((name, b));
    }
    let mut m = IDENTITY;
    for (name, b) in chain.iter().rev() {
        let [dx, dy, r, sx, sy] = value(name);
        let (px, py) = (b.pivot[0] as f64, b.pivot[1] as f64);
        let r = r.to_radians();
        let (c, s) = (r.cos(), r.sin());
        let (l00, l01, l10, l11) = (c * sx, -s * sy, s * sx, c * sy);
        let local = [[l00, l01, px + dx - (l00 * px + l01 * py)], [l10, l11, py + dy - (l10 * px + l11 * py)], [0.0, 0.0, 1.0]];
        m = mul(&m, &local);
    }
    m
}

fn smooth(x: f64) -> f64 {
    let x = x.clamp(0.0, 1.0);
    x * x * (3.0 - 2.0 * x)
}

fn soft(v: f64, limit: f64) -> f64 { if limit > 0.0 { limit * (v / limit).tanh() } else { 0.0 * v } }

/// One point (the middle at 0.5 or the end at 1.0 of what hangs) of one bending layer, worked out from the front.
pub struct Point {
    span: Span,
    part: String,
    at: f64,
    /// FOLLOW_TIMES of its follow (None: off) and WIND_TIMES of its wind (None: none or no wind here)
    follow: Option<f64>,
    wind: Option<f64>,
    w: f64,
    frames: usize,
    /// the first frame worked out (0, or the frame a swap took over at) and whether it is held at rest
    first: usize,
    rest_first: bool,
    spring: Spring,
    /// the spring before the step of each frame from `first`
    raw: Vec<Spring>,
    /// the next step (on the grid of steps: n is the moment n * STEP)
    n: usize,
}

impl Point {
    /// `start`: the spring of the run taken over from (None: from rest, as Python).
    #[allow(clippy::too_many_arguments)]
    pub fn new(span: &Span, part: &str, at: f64, settings: &PartSettings, rules: &HairRules, wind: bool, frames: usize,
               first: usize, start: Option<Spring>) -> Point {
        let swing = rules.SWING.get(part).copied().unwrap_or(1.0) * if at > 0.75 { rules.TIP_SLOWER } else { 1.0 };
        let follow = if settings.follow == "off" { None } else { rules.FOLLOW_TIMES.get(&settings.follow).copied() };
        let wind = if wind { settings.wind.as_ref().and_then(|s| rules.WIND_TIMES.get(s).copied()) } else { None };
        let first = first.min(frames);
        Point { span: *span, part: part.to_string(), at, follow, wind, w: 2.0 * std::f64::consts::PI / swing, frames, first,
                rest_first: start.is_none() && first == 0, spring: start.unwrap_or_default(), raw: Vec::new(), n: first * per(rules) }
    }

    /// The last frame worked out (None: none yet).
    pub fn known(&self) -> Option<usize> { if self.raw.is_empty() { None } else { Some(self.first + self.raw.len() - 1) } }

    /// The spring before the step of a frame (held within the frames worked out).
    pub fn spring_at(&self, frame: usize) -> Spring {
        let i = frame.saturating_sub(self.first).min(self.raw.len().saturating_sub(1));
        self.raw.get(i).copied().unwrap_or(self.spring)
    }

    /// Works the spring out up to `frame` (held within the motion), the head's matrices at the grid's times given by
    /// `worlds` (index: the grid's), which must reach `frame * per + 2 * half - 1`.
    pub fn advance(&mut self, frame: usize, worlds: &dyn Fn(usize) -> Mat3, rules: &HairRules) {
        let (per, half) = (per(rules), half(rules));
        let frame = frame.min(self.frames);
        let rest = [self.span.x, self.span.root + self.at * self.span.hang];
        let target = |m: &Mat3| [m[0][0] * rest[0] + m[0][1] * rest[1] + m[0][2], m[1][0] * rest[0] + m[1][1] * rest[1] + m[1][2]];
        let probe2 = rules.PROBE * rules.PROBE;
        let (w, d) = (self.w, rules.DAMPING);
        loop {
            let n = self.n;
            // (the spring before a frame's step, once: as Python records it, then steps)
            if n % per == 0 && n / per - self.first == self.raw.len() {
                self.raw.push(self.spring);
            }
            if self.known().is_some_and(|k| k >= frame) {
                break;
            }
            let (a, b, c) = (target(&worlds(n)), target(&worlds(n + half)), target(&worlds(n + 2 * half)));
            let accel = [(c[0] - 2.0 * b[0] + a[0]) / probe2, (c[1] - 2.0 * b[1] + a[1]) / probe2];
            let m = worlds(n + half);
            let det = m[0][0] * m[1][1] - m[0][1] * m[1][0];
            let local = [(m[1][1] * accel[0] - m[0][1] * accel[1]) / det, (m[0][0] * accel[1] - m[1][0] * accel[0]) / det];
            let s = &mut self.spring;
            for k in 0..2 {
                s.vel[k] += (-local[k] - w * w * s.lag[k] - 2.0 * d * w * s.vel[k]) * rules.STEP;
                s.lag[k] += s.vel[k] * rules.STEP;
            }
            self.n += 1;
        }
    }

    /// The point's move at a frame (hair_motion._lag): the follow cut to its reach and eased to rest at the end, and
    /// the gust; the rest at the last frame (and at the first, from rest). A frame before `first` is `first`'s.
    pub fn value(&self, frame: usize, rules: &HairRules) -> [f64; 2] {
        let f = frame.max(self.first).min(self.frames);
        if f == self.frames || (f == 0 && self.rest_first) {
            return [0.0, 0.0];
        }
        let (hang, at) = (self.span.hang, self.at);
        let mut out = [0.0, 0.0];
        if let Some(k) = self.follow {
            let lag = self.spring_at(f).lag;
            let reach = rules.REACH.get(&self.part).copied().unwrap_or(0.0) * hang * at * k;
            let (up, down) = (rules.LIFT[0] * hang * at * k, rules.LIFT[1] * hang * at * k);
            let x = soft(lag[0] * k, reach);
            let y = if lag[1] < 0.0 { -soft(-lag[1] * k, up) } else { soft(lag[1] * k, down) };
            let settle = smooth((self.frames as f64 - f as f64) / rules.SETTLE);
            out = [x * settle, y * settle];
        }
        if let Some(k) = self.wind {
            let most = (self.frames as f64).min(rules.WIND_MOST);
            let [a, b, c, d] = rules.WIND_SPAN.map(|s| s * most);
            let ff = f as f64 - if at > 0.75 { rules.WIND_LAG } else { 0.0 };
            let env = smooth((ff - a) / (b - a)) * smooth((d - ff) / (d - c));
            let reach = rules.REACH.get(&self.part).copied().unwrap_or(0.0) * hang * at * k;
            let [period, share] = rules.FLUTTER;
            out[0] += reach * env * (1.0 - share + share * (2.0 * std::f64::consts::PI * (ff - a) / period).sin());
            out[1] += -rules.WIND_LIFT * reach * env;
        }
        out
    }
}

/// hair_motion._lag of one point over a whole motion at once: (its move every frame 0..frames, its spring before
/// each frame's step). `worlds`: the head's matrices at every time of the grid (grid_len). `wind`: false in acting.
#[allow(clippy::too_many_arguments)]
pub fn lag(worlds: &[Mat3], frames: usize, span: &Span, part: &str, at: f64, settings: &PartSettings, rules: &HairRules,
           wind: bool, start: Option<Spring>) -> (Vec<[f64; 2]>, Vec<Spring>) {
    let mut p = Point::new(span, part, at, settings, rules, wind, frames, 0, start);
    p.advance(frames, &|g| worlds[g], rules);
    ((0..=frames).map(|f| p.value(f, rules)).collect(), (0..=frames).map(|f| p.spring_at(f)).collect())
}

/// One bending layer's two points.
struct Layer {
    name: String,
    base: String,
    item: usize,
    mid: Point,
    tip: Point,
}

/// The head's matrices at the grid's times `start..start + mats.len()`: those the points on a base bone still read
/// (from the earliest point's step to the probe ahead of the latest), let go of behind them.
#[derive(Default)]
struct Window {
    start: usize,
    mats: std::collections::VecDeque<Mat3>,
}

/// The hair of a scene bent over one plan or motion: every bending layer's points, worked out from the front as far
/// as asked, and the head's matrices they read (by base bone, at the grid's times).
pub struct HairRun {
    layers: Vec<Layer>,
    frames: usize,
    worlds: HashMap<(usize, String), Window>,
    rules: Arc<HairRules>,
}

impl HairRun {
    /// The scene's bending hairs over `frames` frames from `first` (0, or the frame a swap took over at), each point
    /// from the spring `start` gives it (by layer: (mid, tip); None: from rest).
    pub fn new(hairs: &[SceneHair], rules: &Arc<HairRules>, wind: bool, frames: usize, first: usize,
               start: &dyn Fn(&str) -> Option<(Spring, Spring)>) -> HairRun {
        let mut layers = Vec::new();
        for h in hairs {
            for c in &h.chains {
                let s = h.settings.part(&c.part);
                let from = start(&c.layer);
                layers.push(Layer {
                    name: c.layer.clone(), base: c.base.clone(), item: h.item_index,
                    mid: Point::new(&c.span, &c.part, 0.5, s, rules, wind, frames, first, from.map(|f| f.0)),
                    tip: Point::new(&c.span, &c.part, 1.0, s, rules, wind, frames, first, from.map(|f| f.1)),
                });
            }
        }
        HairRun { layers, frames, worlds: HashMap::new(), rules: Arc::clone(rules) }
    }

    pub fn frames(&self) -> usize { self.frames }

    /// How many of the head's matrices the run holds (what it still reads: its memory, which a long plan must not grow).
    pub fn held(&self) -> usize { self.worlds.values().map(|w| w.mats.len()).sum() }

    /// Works every point out up to `frame`, the head's chain values at the grid's g-th time given by `head` (bone ->
    /// [tx, ty, rotate, sx, sy], rest for a bone it does not give).
    pub fn advance(&mut self, frame: usize, scene: &Scene, head: &dyn Fn(usize, &str) -> Option<[f64; 5]>) {
        let frame = frame.min(self.frames);
        let rules = &*self.rules;
        let (per, half) = (per(rules), half(rules));
        let need = (frame * per + 2 * half).min(grid_len(self.frames, rules) - 1);
        for l in &self.layers {
            self.worlds.entry((l.item, l.base.clone())).or_insert_with(|| Window { start: l.mid.n.min(l.tip.n), ..Window::default() });
        }
        // (a time at a time for every base bone together: the head at a time is asked once, not once a bone)
        let mut g = self.worlds.values().map(|w| w.start + w.mats.len()).min().unwrap_or(0);
        while g <= need {
            for ((item, base), window) in &mut self.worlds {
                if window.start + window.mats.len() == g {
                    window.mats.push_back(world_of(&scene.items[*item].bones, base, &|b: &str| head(g, b).unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0])));
                }
            }
            g += 1;
        }
        for l in &mut self.layers {
            let w = &self.worlds[&(l.item, l.base.clone())];
            l.mid.advance(frame, &|g| w.mats[g - w.start], rules);
            l.tip.advance(frame, &|g| w.mats[g - w.start], rules);
        }
        // (a point reads the grid from its own step on: what lies behind every point on a base bone is let go of)
        for (key, window) in &mut self.worlds {
            let behind = self.layers.iter().filter(|l| (l.item, &l.base) == (key.0, &key.1)).map(|l| l.mid.n.min(l.tip.n)).min();
            if let Some(n) = behind {
                while window.start < n && !window.mats.is_empty() {
                    window.mats.pop_front();
                    window.start += 1;
                }
            }
        }
    }

    /// The hair's bones at a frame of the plan or motion (between frames: a straight line), into `bones`:
    /// `<layer>_mid` moved by the middle's move, `<layer>_tip` by the end's from the middle.
    pub fn bones_at(&self, frame: f64, bones: &mut HashMap<String, [f32; 5]>) {
        let rules = &*self.rules;
        let f = if frame.is_finite() { frame.clamp(0.0, self.frames as f64) } else { 0.0 };
        let (i, u) = (f.floor() as usize, f - f.floor());
        let j = (i + 1).min(self.frames);
        for l in &self.layers {
            let at = |p: &Point| {
                let (a, b) = (p.value(i, rules), p.value(j, rules));
                [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u]
            };
            let (mid, tip) = (at(&l.mid), at(&l.tip));
            bones.insert(format!("{}_mid", l.name), [mid[0] as f32, mid[1] as f32, 0.0, 1.0, 1.0]);
            bones.insert(format!("{}_tip", l.name), [(tip[0] - mid[0]) as f32, (tip[1] - mid[1]) as f32, 0.0, 1.0, 1.0]);
        }
    }

    /// Each layer's springs (mid, tip) before the step of a frame: what a run taking over at that frame starts from.
    pub fn springs_at(&self, frame: usize) -> HashMap<String, (Spring, Spring)> {
        self.layers.iter().map(|l| (l.name.clone(), (l.mid.spring_at(frame), l.tip.spring_at(frame)))).collect()
    }
}
