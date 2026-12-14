//! A fixed motion played whole (pipeline/engine_bundle.motion_clips): the values of its clip for the avatar's motion
//! type at a moment, as the studio plays the motion (a frame a value, a straight line between frames).
use crate::bundle::{Fade, MotionClip, MotionClips};
use crate::controls::Controls;

/// The clip a motion type plays ("human"'s for a type the motion does not list).
pub fn clip<'a>(clips: &'a MotionClips, motion_type: &str) -> &'a MotionClip {
    let i = clips.types.get(motion_type).or_else(|| clips.types.get("human")).copied().unwrap_or(0);
    &clips.clips[i]
}

/// The controls at a frame of the motion (any real number: held within its first and last frame; not a number: the
/// first). Only the names the clip has a track of: the rest is drawn at rest.
pub fn controls_at(clips: &MotionClips, motion_type: &str, frame: f64) -> Controls {
    let c = clip(clips, motion_type);
    let last = clips.frames.saturating_sub(1);
    let f = if frame.is_finite() { frame.clamp(0.0, last as f64) } else { 0.0 };
    let i = (f.floor() as usize).min(last);
    let j = (i + 1).min(last);
    let u = f - i as f64;
    let at = |v: &[f64]| (v[i] + (v[j] - v[i]) * u) as f32;
    let mut out = Controls::default();
    for (b, v) in &c.bones {
        let (a, z) = (v[i], v[j]);
        let mut k = [0.0f32; 5];
        for n in 0..5 {
            k[n] = (a[n] + (z[n] - a[n]) * u) as f32;
        }
        out.bones.insert(b.clone(), k);
    }
    for (p, targets) in &c.morphs {
        out.morphs.insert(p.clone(), targets.iter().map(|(t, v)| (t.clone(), at(v))).collect());
    }
    for (p, v) in &c.opacity {
        out.opacity.insert(p.clone(), at(v));
    }
    for (role, (color, v)) in &c.tints {
        out.tints.insert(role.clone(), (color.clone(), at(v)));
    }
    out
}

/// A motion's length in seconds: its last frame's moment.
/// A face item's opacity at a frame of a motion whose face is on over `face_span` and whose last frame is `last`
/// (fragments.eye_cover_opacity read in straight lines between its keys; a frame held within 0..last); None when the
/// motion has no face span.
pub fn fade_at(face_span: Option<[f64; 2]>, last: f64, fade: &Fade, frame: f64) -> Option<f32> {
    let [on, off] = face_span?;
    let (low, n) = (fade.opacity, fade.frames);
    if on <= 0.0 && off >= last {
        return Some(low as f32);
    }
    let mut keys: Vec<(f64, f64)> = Vec::new();
    for (t, v) in [(0.0, 100.0), ((on - n).max(0.0), 100.0), (on, low), (off, low), ((off + n).min(last), 100.0), (last, 100.0)] {
        match keys.last_mut() {
            Some(k) if k.0 == t => *k = (t, v), // (a later key at the same frame wins)
            _ => keys.push((t, v)),
        }
    }
    let f = if frame.is_finite() { frame.clamp(0.0, last) } else { 0.0 };
    if f <= keys[0].0 {
        return Some(keys[0].1 as f32);
    }
    for w in keys.windows(2) {
        let ((t0, v0), (t1, v1)) = (w[0], w[1]);
        if t0 <= f && f <= t1 {
            return Some((if t1 > t0 { v0 + (v1 - v0) * (f - t0) / (t1 - t0) } else { v1 }) as f32);
        }
    }
    Some(keys[keys.len() - 1].1 as f32)
}

pub fn duration(clips: &MotionClips) -> f64 { clips.frames.saturating_sub(1) as f64 / clips.fps }
