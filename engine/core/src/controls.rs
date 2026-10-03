use crate::bundle::{Answer, Shared, Tables};
use crate::pose::Pose;
use std::collections::{HashMap, HashSet};

#[derive(Debug, Clone, Default)]
pub struct Controls {
    pub bones: HashMap<String, [f32; 5]>,
    pub morphs: HashMap<String, HashMap<String, f32>>,
    pub opacity: HashMap<String, f32>,
    pub tints: HashMap<String, (String, f32)>,
}

const NO_MOVE: [f32; 5] = [0.0, 0.0, 0.0, 1.0, 1.0];
fn lerp(a: f32, b: f32, t: f32) -> f32 { a + (b - a) * t }

/// A channel's (or a feeling's, "expr:<name>") answer at a value: its sampled answers interpolated, the value
/// taken within the samples' range. None for a key the tables lack, or at 0.
pub fn answer(tables: &Tables, key: &str, v: f32) -> Option<Answer> {
    let tab = tables.keys.get(key)?;
    if v == 0.0 || !v.is_finite() || tab.values.len() < 2 {
        return None;
    }
    let vs = &tab.values;
    let mut i = 0;
    while i < vs.len() - 2 && vs[i + 1] < v {
        i += 1;
    }
    let span = vs[i + 1] - vs[i];
    let t = ((v - vs[i]) / if span != 0.0 { span } else { 1.0 }).clamp(0.0, 1.0);
    let (a, b) = (&tab.at[i], &tab.at[i + 1]);
    let rest: HashSet<&str> = tables.visible_at_rest.iter().map(String::as_str).collect();
    let mut out = Answer::default();
    for bone in a.bones.keys().chain(b.bones.keys()) {
        let x = a.bones.get(bone).copied().unwrap_or(NO_MOVE);
        let y = b.bones.get(bone).copied().unwrap_or(NO_MOVE);
        out.bones.insert(bone.clone(), std::array::from_fn(|j| lerp(x[j], y[j], t)));
    }
    for part in a.morphs.keys().chain(b.morphs.keys()) {
        let (x, y) = (a.morphs.get(part), b.morphs.get(part));
        let targets: HashSet<&String> = x.into_iter().flat_map(|m| m.keys()).chain(y.into_iter().flat_map(|m| m.keys())).collect();
        let m = out.morphs.entry(part.clone()).or_default();
        for tg in targets {
            let xv = x.and_then(|m| m.get(tg)).copied().unwrap_or(0.0);
            let yv = y.and_then(|m| m.get(tg)).copied().unwrap_or(0.0);
            m.insert(tg.clone(), lerp(xv, yv, t));
        }
    }
    for part in a.opacity.keys().chain(b.opacity.keys()) {
        let r = if rest.contains(part.as_str()) { 100.0 } else { 0.0 };
        out.opacity.insert(part.clone(), lerp(a.opacity.get(part).copied().unwrap_or(r), b.opacity.get(part).copied().unwrap_or(r), t));
    }
    for role in a.tints.keys().chain(b.tints.keys()) {
        let (x, y) = (a.tints.get(role), b.tints.get(role));
        let hex = x.or(y).map(|v| v.0.clone()).unwrap_or_default();
        out.tints.insert(role.clone(), (hex, lerp(x.map_or(0.0, |v| v.1), y.map_or(0.0, |v| v.1), t)));
    }
    Some(out)
}

/// The rig controls of a pose: every channel's and feeling's answer added up (moves add, scales multiply, a
/// part's opacity the one furthest from its rest), then the limbs and the rules around them.
pub fn controls(shared: &Shared, pose: &Pose) -> Controls {
    let tables = &shared.tables;
    let mut c = Controls::default();
    let mut face = pose.face.clone();
    let [lx, ly, lh] = pose.look;
    let head = tables.look.head;
    *face.entry("gaze_x".into()).or_insert(0.0) += lx;
    *face.entry("gaze_y".into()).or_insert(0.0) += ly;
    *face.entry("head_turn".into()).or_insert(0.0) += head[0] * lx * lh;
    *face.entry("head_pitch".into()).or_insert(0.0) += head[1] * ly * lh;
    let keys = face.iter().map(|(k, v)| (k.clone(), *v)).chain(pose.feel.iter().map(|(k, v)| (format!("expr:{k}"), *v)));
    let mut opacity: HashMap<String, Vec<f32>> = HashMap::new();
    for (k, v) in keys {
        let Some(a) = answer(tables, &k, v) else { continue };
        for (b, m) in a.bones {
            let g = c.bones.entry(b).or_insert(NO_MOVE);
            *g = [g[0] + m[0], g[1] + m[1], g[2] + m[2], g[3] * m[3], g[4] * m[4]];
        }
        for (part, ts) in a.morphs {
            let g = c.morphs.entry(part).or_default();
            for (t, w) in ts {
                *g.entry(t).or_insert(0.0) += w;
            }
        }
        for (part, o) in a.opacity {
            opacity.entry(part).or_default().push(o);
        }
        for (role, (hex, amt)) in a.tints {
            c.tints.entry(role).or_insert((hex, 0.0)).1 += amt;
        }
    }
    let rest: HashSet<&str> = tables.visible_at_rest.iter().map(String::as_str).collect();
    for (part, os) in opacity {
        let v = if rest.contains(part.as_str()) { os.iter().cloned().fold(f32::INFINITY, f32::min) }
                else { os.iter().cloned().fold(f32::NEG_INFINITY, f32::max) };
        c.opacity.insert(part, v);
    }
    // the arms (upper arm L turns clockwise to go out, R the other way) and the legs
    let mut add_rot = |b: &str, deg: f32| {
        if deg != 0.0 {
            c.bones.entry(b.into()).or_insert(NO_MOVE)[2] += deg;
        }
    };
    let ([up_l, fore_l], [up_r, fore_r]) = (pose.arms[0], pose.arms[1]);
    add_rot("upperarm_L", up_l);
    add_rot("upperarm_R", -up_r);
    add_rot("forearm_L", fore_l);
    add_rot("forearm_R", fore_r);
    for (s, name) in ["L", "R"].iter().enumerate() {
        add_rot(&format!("thigh_{name}"), pose.legs[s][0]);
        add_rot(&format!("shin_{name}"), pose.legs[s][1]);
    }
    // an arm folded in front of the body: its copies (forearm_R + folds in, forearm_L -)
    let j = &shared.joints;
    for (af, fold) in [(&shared.arm_front.l, -fore_l), (&shared.arm_front.r, fore_r)] {
        let Some(af) = af else { continue };
        if fold <= j.fold_from {
            continue;
        }
        c.opacity.insert(af.copies.clone(), 100.0);
        c.opacity.insert(if fold > j.front_line_from { af.line.clone() } else { af.edge.clone() }, 100.0);
    }
    // what the hands hold goes while they move (an arm turned past 10 degrees)
    let gone = |sides: &[usize]| sides.iter().map(|&s| pose.arms[s][0].abs().max(pose.arms[s][1].abs())).fold(0.0, f32::max);
    let fade = |g: f32| 100.0 * (1.0 - g / 10.0).clamp(0.0, 1.0);
    c.opacity.insert(shared.held.r.clone(), fade(gone(&[1])));
    c.opacity.insert(shared.held.lr.clone(), fade(gone(&[0, 1])));
    if let Some(l) = &shared.held.l {
        c.opacity.insert(l.clone(), fade(gone(&[0])));
    }
    if let Some(all) = &shared.held.all {
        let legs = (0..2).map(|s| pose.legs[s][0].abs().max(pose.legs[s][1].abs())).fold(0.0, f32::max);
        c.opacity.insert(all.clone(), fade(gone(&[0, 1]).max(legs)));
    }
    c
}
