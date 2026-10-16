//! The body of a performance: at any moment the rig controls of the plan, frame for frame what the pipeline bakes
//! (acting._motion): the face rules on the plan's pose, the breath, lean and bounce, the comic marks, effects and
//! gestures merged over them (face_channels.pose_motion, acting.Performance.bodies), the effects' shapes, what the
//! motion type has no tracks of taken out and the joints' ranges kept.
//!
//! A frame's body moves are computed whole (`Moves`), as Python builds them. Between two frames the moves of both
//! are joined linearly (a part that one frame lacks is at rest there); the face is evaluated at the exact time.
use crate::bundle::{ClipData, Shared};
use crate::controls::Controls;
use crate::curves::Curves;
use crate::performance::{clamp_time, Performance};
use crate::EngineError;
use std::collections::BTreeMap;

const REGIONS: [&str; 5] = ["eyes", "brows", "mouth", "cheeks", "head"];
const NO_MOVE: [f64; 5] = [0.0, 0.0, 0.0, 1.0, 1.0];

/// The breath's phase at every frame of a plan: it adds up frame by frame (the pace follows the feeling), so it is
/// prepared once from the body layer.
#[derive(Debug, Clone)]
pub struct Breath {
    phases: Vec<f64>,
    fps: f64,
}

impl Breath {
    pub fn new(body: Option<&Curves>, duration: f64, fps: f64) -> Breath {
        let frames = frame_count(duration, fps);
        let mut phase = 0.0;
        let phases = (0..frames)
            .map(|k| {
                let pace = body.map_or(0.0, |c| c.value("breath", k as f64 / fps)).max(0.5);
                phase += 2.0 * std::f64::consts::PI / (fps * pace);
                phase
            })
            .collect();
        Breath { phases, fps }
    }

    /// The number of frames 0..=round(duration * fps) of the plan.
    fn frames(&self) -> usize {
        self.phases.len()
    }

    /// The time of the last baked frame (the plan at rest again): the latest moment shown.
    pub fn last_time(&self) -> f64 {
        (self.phases.len() - 1) as f64 / self.fps
    }
}

/// More frames than any plan holds (a plan is refused above an hour: 3600 s at 1000 fps).
const MAX_FRAMES: f64 = 3.6e6;

/// Python's int(round(duration * fps)) + 1 (rounding half to even).
fn frame_count(duration: f64, fps: f64) -> usize {
    let n = (duration * fps).round_ties_even();
    if n.is_finite() && n >= 0.0 { n.min(MAX_FRAMES) as usize + 1 } else { 1 }
}

/// A frame's body moves: bones as [tx, ty, rotate, sx, sy] (translations and turns add up, sizes multiply), the
/// parts shown and the parts hidden (0..100).
#[derive(Debug, Clone, Default)]
struct Moves {
    bones: BTreeMap<String, [f64; 5]>,
    shown: BTreeMap<String, f64>,
    hidden: BTreeMap<String, f64>,
}

impl Moves {
    fn add(&mut self, bone: &str, v: [f64; 5]) {
        let b = self.bones.entry(bone.into()).or_insert(NO_MOVE);
        b[0] += v[0];
        b[1] += v[1];
        b[2] += v[2];
        b[3] *= v[3];
        b[4] *= v[4];
    }

    fn show(&mut self, part: &str, o: f64) {
        let s = self.shown.entry(part.into()).or_insert(0.0);
        *s = s.max(o);
    }

    fn hide(&mut self, part: &str, o: f64) {
        let h = self.hidden.entry(part.into()).or_insert(100.0);
        *h = h.min(o);
    }

    /// `self` at 1 - u and `other` at u.
    fn blend(&self, other: &Moves, u: f64, rest: &dyn Fn(&str) -> f64) -> Moves {
        let mut out = Moves::default();
        for bone in self.bones.keys().chain(other.bones.keys()) {
            let (a, b) = (self.bones.get(bone).unwrap_or(&NO_MOVE), other.bones.get(bone).unwrap_or(&NO_MOVE));
            out.bones.insert(bone.clone(), std::array::from_fn(|j| a[j] + (b[j] - a[j]) * u));
        }
        for part in self.shown.keys().chain(other.shown.keys()) {
            // (a part a frame does not show is drawn at its own opacity then: 100 for what the hands hold)
            let (a, b) = (self.shown.get(part).copied().unwrap_or_else(|| rest(part)), other.shown.get(part).copied().unwrap_or_else(|| rest(part)));
            out.shown.insert(part.clone(), a + (b - a) * u);
        }
        for part in self.hidden.keys().chain(other.hidden.keys()) {
            let (a, b) = (self.hidden.get(part).unwrap_or(&100.0), other.hidden.get(part).unwrap_or(&100.0));
            out.hidden.insert(part.clone(), a + (b - a) * u);
        }
        out
    }
}

fn round(v: f64) -> i64 {
    v.round_ties_even() as i64
}

/// A clip's frame `f` laid on `moves` (a mark's or a gesture's: `size` 1 or how far the gesture goes).
fn lay(moves: &mut Moves, clip: &ClipData, f: usize, size: f64) {
    for (bone, values) in &clip.bones {
        let v = values[f];
        moves.add(bone, [v[0] * size, v[1] * size, v[2] * size, 1.0 + (v[3] - 1.0) * size, 1.0 + (v[4] - 1.0) * size]);
    }
    for (part, values) in &clip.opacity {
        moves.show(part, values[f]);
    }
    for (part, values) in &clip.hidden {
        moves.hide(part, values[f]);
    }
}

/// The body moves of frame `k` (Performance.bodies). `after_frame`: this frame is the one after a frame it is joined
/// to; an effect looping round to its first frame here keeps its last (the loop's end is not joined to its start).
fn moves_at(shared: &Shared, perf: &Performance, breath: &Breath, k: usize, motion_type: &str, after_frame: bool)
    -> Result<Moves, EngineError> {
    let acting = &shared.acting;
    let (fps, body) = (breath.fps, &acting.body);
    let frames = breath.frames();
    let mut m = Moves::default();
    let t = k as f64 / fps;
    let value = |ch: &str, t: f64| perf.body().map_or(0.0, |c| c.value(ch, t));
    // the breath: the body grows taller about its feet, the head keeps a little of it, the arms show it
    let last_t = (frames - 1) as f64 / fps;
    let ends = (t / body.breath_ease).min((last_t - t) / body.breath_ease).min(1.0).max(0.0);
    let grow = value("breath_depth", t) * (1.0 - breath.phases[k].cos()) / 2.0 * ends;
    let lean = 100.0 + body.lean * value("lean", t);
    m.add("root", [0.0, 0.0, 0.0, lean / 100.0, (lean + grow) / 100.0]);
    let s = grow / 100.0;
    let keep = 1.0 - body.head_breath;
    m.add("head", [0.0, keep * body.body_to_head * s / (1.0 + s), 0.0, 1.0, 1.0 / (1.0 + keep * s)]);
    let [up, fore] = body.breath_arms.map(|a| a * grow / body.breath_ref);
    for (bone, r) in [("upperarm_L", up), ("upperarm_R", -up), ("forearm_L", fore), ("forearm_R", -fore)] {
        m.add(bone, [0.0, 0.0, r, 1.0, 1.0]);
    }
    let bounce = value("bounce", t); // a laugh's bursts: widened and squashed a little, each
    if bounce != 0.0 {
        m.add("root", [0.0, 0.0, 0.0, (100.0 + body.laugh_bounce[0] * bounce) / 100.0, (100.0 + body.laugh_bounce[1] * bounce) / 100.0]);
    }
    let ki = k as i64;
    for mark in perf.marks() {
        let clip = acting.marks.get(&mark.name).ok_or_else(|| EngineError::UnknownClip(mark.name.clone()))?;
        let f = ki.saturating_sub(round(mark.start * fps));
        if (0..clip.frames as i64).contains(&f) {
            lay(&mut m, clip, f as usize, 1.0);
        }
    }
    for e in perf.effects() {
        let clip = acting.effects.get(&e.name).ok_or_else(|| EngineError::UnknownClip(e.name.clone()))?;
        let k0 = round(e.start * fps);
        if !(k0.max(0)..(frames as i64).min(round(e.end * fps).saturating_add(1))).contains(&ki) {
            continue;
        }
        let w = ((t - e.start) / acting.effect_ease).min((e.end - t) / acting.effect_ease).min(1.0);
        let w = if clip.swap { if w >= 0.5 { 1.0 } else { 0.0 } } else { w.max(0.0) };
        if w == 0.0 || clip.frames == 0 {
            continue;
        }
        let n = clip.frames as i64;
        let mut f = ki.saturating_sub(k0).rem_euclid(n);
        if after_frame && f == 0 && n > 1 && ki - 1 >= k0.max(0) {
            f = n - 1;
        }
        let f = f as usize;
        for (part, values) in &clip.opacity {
            m.show(part, w * values[f]);
        }
        for (bone, values) in &clip.bones {
            m.add(bone, values[f]); // (the bones are not weighed by w, as in Python)
        }
        for (part, values) in &clip.hidden {
            m.hide(part, values[f]);
        }
    }
    for g in perf.gestures() {
        let clips = acting.gestures.get(&g.name).ok_or_else(|| EngineError::UnknownClip(g.name.clone()))?;
        let clip = clips.types.get(motion_type).and_then(|&i| clips.clips.get(i))
            .ok_or_else(|| EngineError::UnknownClip(format!("{} for {motion_type}", g.name)))?;
        let f = ki.saturating_sub(round(g.start * fps));
        if (0..clip.frames as i64).contains(&f) {
            lay(&mut m, clip, f as usize, g.size);
        }
    }
    Ok(m)
}

/// The body moves at time `t` (seconds, inside the frames): those of the frame before and the frame after, joined.
fn moves_between(shared: &Shared, perf: &Performance, breath: &Breath, t: f64, motion_type: &str) -> Result<Moves, EngineError> {
    let pos = t * breath.fps;
    let near = pos.round();
    let pos = if (pos - near).abs() < 1e-7 { near } else { pos }; // (a frame's own time is that frame)
    let k = (pos.floor().max(0.0) as usize).min(breath.frames() - 1);
    let u = pos - k as f64;
    let first = moves_at(shared, perf, breath, k, motion_type, false)?;
    if u <= 0.0 || k + 1 >= breath.frames() {
        return Ok(first);
    }
    let next = moves_at(shared, perf, breath, k + 1, motion_type, true)?;
    // (of the parts the clips show, only what the hands hold is drawn when no clip speaks of it)
    let rest = |part: &str| if shared.held.holds(part) { 100.0 } else { 0.0 };
    Ok(first.blend(&next, u, &rest))
}

/// A shape an effect gives at the clip's frame `x` (a number: the frames join, the loop's end and start do not).
fn looped(values: &[f64], x: f64) -> f64 {
    let n = values.len();
    let x = x.rem_euclid(n as f64);
    let near = x.round();
    let x = if (x - near).abs() < 1e-7 { near % n as f64 } else { x };
    let i = (x.floor() as usize).min(n - 1);
    if i + 1 >= n || x == i as f64 { values[i] } else { values[i] + (values[i + 1] - values[i]) * (x - i as f64) }
}

/// The rig controls of a performance at t for a motion type: the face rules on its pose (plus `added` channels, the
/// dials turned while it plays), then the breath, lean and bounce, the marks, effects and gestures, the type's
/// stripping and the joints' ranges.
pub fn controls_at(shared: &Shared, perf: &Performance, breath: &Breath, t: f64, motion_type: &str,
                   added: &BTreeMap<String, f64>) -> Result<Controls, EngineError> {
    let acting = &shared.acting;
    let fps = breath.fps;
    let t = clamp_time(t, breath.last_time());
    let mut channels = perf.pose(acting, t);
    for (ch, v) in added {
        *channels.entry(ch.clone()).or_insert(0.0) += v;
        // a feeling dial adds to what the plan says in every region too (the face rules take a region's own weight
        // when the plan has one)
        if ch.starts_with("expr:") && !ch.contains('@') {
            for region in REGIONS {
                if let Some(w) = channels.get_mut(&format!("{ch}@{region}")) {
                    *w += v;
                }
            }
        }
    }
    let mut c = crate::face::controls(&shared.face, &channels)?;
    let moves = moves_between(shared, perf, breath, t, motion_type)?;
    let rest_opacity = |part: &str| crate::face::rest_opacity(&shared.face, part);
    for (bone, v) in &moves.bones {
        let b = c.bones.entry(bone.clone()).or_insert([0.0, 0.0, 0.0, 1.0, 1.0]);
        let now = b.map(f64::from);
        *b = [(now[0] + v[0]) as f32, (now[1] + v[1]) as f32, (now[2] + v[2]) as f32, (now[3] * v[3]) as f32, (now[4] * v[4]) as f32];
    }
    for (part, o) in &moves.shown {
        let now = c.opacity.get(part).copied().unwrap_or(0.0);
        c.opacity.insert(part.clone(), now.max(*o as f32));
    }
    for (part, o) in &moves.hidden {
        let now = c.opacity.get(part).copied().unwrap_or(rest_opacity(part) as f32);
        c.opacity.insert(part.clone(), now.min(*o as f32));
    }
    // the effects' shapes (a heart eye beating, the water welling): while an effect is on they replace the face's
    let pos = t * fps;
    for e in perf.effects() {
        let clip = acting.effects.get(&e.name).ok_or_else(|| EngineError::UnknownClip(e.name.clone()))?;
        if !(e.start <= t && t <= e.end) {
            continue;
        }
        let x = pos - round(e.start * fps) as f64;
        for (part, targets) in &clip.morphs {
            for (target, values) in targets {
                if !values.is_empty() {
                    c.morphs.entry(part.clone()).or_default().insert(target.clone(), looped(values, x) as f32);
                }
            }
        }
    }
    if let Some(strip) = acting.strip.get(motion_type) {
        for b in &strip.bones {
            c.bones.remove(b);
        }
        for p in &strip.opacity {
            c.opacity.remove(p);
        }
    }
    for (bone, [lo, hi]) in &acting.limits {
        if let Some(b) = c.bones.get_mut(bone) {
            b[2] = f64::from(b[2]).max(*lo).min(*hi) as f32;
        }
    }
    Ok(c)
}

/// Every clip (a gesture's for this motion type too), feeling, region and channel the plan names is in the bundle (else UnknownClip / UnknownFeeling / UnknownChannel).
pub fn check(shared: &Shared, perf: &Performance, motion_type: &str) -> Result<(), EngineError> {
    let acting = &shared.acting;
    let clip = |found: bool, name: &str| if found { Ok(()) } else { Err(EngineError::UnknownClip(name.into())) };
    for g in perf.gestures() {
        let clips = acting.gestures.get(&g.name).ok_or_else(|| EngineError::UnknownClip(g.name.clone()))?;
        clip(clips.types.contains_key(motion_type), &format!("{} for {motion_type}", g.name))?;
    }
    for m in perf.marks() {
        clip(acting.marks.contains_key(&m.name), &m.name)?;
    }
    for e in perf.effects() {
        clip(acting.effects.contains_key(&e.name), &e.name)?;
    }
    for name in perf.channel_names() {
        match name.strip_prefix("expr:") {
            Some(rest) => {
                let (feeling, region) = rest.split_once('@').map_or((rest, None), |(n, r)| (n, Some(r)));
                // (the lips: a passing feeling's mouth, face_channels.LIPS)
                if region.is_some_and(|r| !REGIONS.contains(&r) && r != "lips") {
                    return Err(EngineError::UnknownChannel(name.clone()));
                }
                if feeling != "neutral" && !shared.face.expressions.contains_key(feeling) {
                    return Err(EngineError::UnknownFeeling(feeling.into()));
                }
            }
            // (a mouth channel on the lips: face_channels.LIPS)
            None => {
                let channel = name.strip_suffix("@lips").unwrap_or(&name);
                if !shared.face.channels.iter().any(|c| c.name == channel)
                    || (channel != name && !shared.face.mouth_targets.iter().any(|(m, _)| m == channel)) {
                    return Err(EngineError::UnknownChannel(name));
                }
            }
        }
    }
    Ok(())
}
