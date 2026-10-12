use crate::assemble::Scene;
use crate::bundle::Shared;
use std::collections::BTreeMap;

#[derive(Debug, Clone, Default)]
pub struct Pose {
    pub face: BTreeMap<String, f32>,
    pub feel: BTreeMap<String, f32>,
    pub look: [f32; 3],         // x, y, head
    pub arms: [[f32; 2]; 2],    // [L, R], each [upper, fore] (the upper arm stays put: 0)
    pub legs: [[f32; 2]; 2],    // [L, R], each [thigh, shin]
}

pub const SIDES: [&str; 2] = ["L", "R"];

/// A forearm's angle within the elbow's range; 0 for a combination whose arms stay put (a special item, a suit).
pub fn clean_fore(shared: &Shared, scene: &Scene, side: usize, fore: f32) -> f32 {
    if !matches!(scene.motion_type.as_str(), "human" | "legfix") || !fore.is_finite() {
        return 0.0;
    }
    match shared.joints.elbow.get(SIDES[side]) {
        Some(r) => fore.clamp(r[0], r[1]),
        None => fore,
    }
}

/// A leg's (thigh, shin) within the rules and the avatar's own limits under a skirt (joint_rules.clean_leg).
pub fn clean_leg(shared: &Shared, scene: &Scene, side: usize, leg: [f32; 2]) -> [f32; 2] {
    if scene.motion_type == "legfix" {
        return [0.0, 0.0];
    }
    let j = &shared.joints;
    let lim = |k: &str| scene.leg_limits.get(k).copied().unwrap_or(f32::INFINITY);
    let [mut lo, mut hi] = j.hip.get(SIDES[side]).copied().unwrap_or([0.0, 0.0]);
    let (out, inn) = (lim("hipOut"), lim("hipIn"));
    let knee = j.knee.get(SIDES[side]).map_or(0.0, |k| k[1]).min(lim("knee"));
    if side == 0 {
        lo = lo.max(-inn);
        hi = hi.min(out);
    } else {
        lo = lo.max(-out);
        hi = hi.min(inn);
    }
    let f = |v: f32| if v.is_finite() { v } else { 0.0 };
    [f(leg[0]).clamp(lo, hi), f(leg[1]).clamp(-knee, knee)]
}

fn step(from: &mut BTreeMap<String, f32>, to: &BTreeMap<String, f32>, k: f32) {
    let keys: Vec<String> = from.keys().chain(to.keys()).cloned().collect();
    let mut out = BTreeMap::new();
    for key in keys {
        let a = from.get(&key).copied().unwrap_or(0.0);
        let b = to.get(&key).copied().unwrap_or(0.0);
        let v = a + (b - a) * k;
        if v.abs() > 1e-4 || to.contains_key(&key) {
            out.insert(key, v);
        }
    }
    *from = out;
}

/// The shown pose a step closer to the target (dt in seconds, taken as 0..0.1 as the prototype's loop does).
pub fn ease(pose: &mut Pose, target: &Pose, dt: f32, follow: f32) {
    let dt = if dt.is_finite() { dt.clamp(0.0, 0.1) } else { 0.0 };
    let k = if follow > 0.0 { 1.0 - (-dt / follow).exp() } else { 1.0 };
    step(&mut pose.face, &target.face, k);
    step(&mut pose.feel, &target.feel, k);
    for i in 0..3 {
        pose.look[i] += (target.look[i] - pose.look[i]) * k;
    }
    for s in 0..2 {
        for i in 0..2 {
            pose.arms[s][i] += (target.arms[s][i] - pose.arms[s][i]) * k;
            pose.legs[s][i] += (target.legs[s][i] - pose.legs[s][i]) * k;
        }
    }
}
