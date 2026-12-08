use crate::bundle::Shared;
use crate::face::controls as face_controls;
use crate::pose::Pose;
use std::collections::{BTreeMap, HashMap};

#[derive(Debug, Clone, Default)]
pub struct Controls {
    pub bones: HashMap<String, [f32; 5]>,
    pub morphs: HashMap<String, HashMap<String, f32>>,
    pub opacity: HashMap<String, f32>,
    pub tints: HashMap<String, (String, f32)>,
    /// the opacity of every layer on a bone, over its own (an item's secondary motion: accessory.rs)
    pub bone_opacity: HashMap<String, f32>,
    /// moves of one item's bones alone, on top of `bones` (by its index in the scene: a swaying tail's)
    pub item_bones: HashMap<usize, HashMap<String, [f32; 5]>>,
    /// the opacity of every layer of one item (by its index in the scene), in place of the layer's and its bone's: a
    /// face item fading while a fixed motion's face is on (the pipeline's fragments.compose_layers)
    pub item_opacity: HashMap<usize, f32>,
}

const NO_MOVE: [f32; 5] = [0.0, 0.0, 0.0, 1.0, 1.0];

/// Two frames mixed: `a` at 1 - k and `b` at k (k in 0..=1). A bone, shape, opacity or tint amount that only one of
/// them has is mixed with its rest value (a bone with no move, a shape at 0, an opacity as `rest_opacity` says
/// (Shared::rest_opacity: what the hands hold is drawn whole), a tint of amount 0). A tint's color name is `b`'s when it has the tint, else `a`'s. Layers switched on or off between the
/// two plans (their opacity) are faded across the blend, not switched at its first frame: a switch would pop.
pub fn mix(a: &Controls, b: &Controls, k: f64, rest_opacity: &dyn Fn(&str) -> f32) -> Controls {
    let k = k as f32;
    let lerp = |x: f32, y: f32| x + (y - x) * k;
    let mut out = Controls::default();
    for name in a.bones.keys().chain(b.bones.keys()) {
        let (x, y) = (a.bones.get(name).unwrap_or(&NO_MOVE), b.bones.get(name).unwrap_or(&NO_MOVE));
        out.bones.insert(name.clone(), std::array::from_fn(|j| lerp(x[j], y[j])));
    }
    for part in a.morphs.keys().chain(b.morphs.keys()) {
        let (xs, ys) = (a.morphs.get(part), b.morphs.get(part));
        let targets = out.morphs.entry(part.clone()).or_default();
        for target in xs.into_iter().chain(ys).flat_map(|m| m.keys()) {
            let get = |m: Option<&HashMap<String, f32>>| m.and_then(|m| m.get(target)).copied().unwrap_or(0.0);
            targets.insert(target.clone(), lerp(get(xs), get(ys)));
        }
    }
    for part in a.opacity.keys().chain(b.opacity.keys()) {
        let get = |c: &Controls| c.opacity.get(part).copied().unwrap_or_else(|| rest_opacity(part));
        out.opacity.insert(part.clone(), lerp(get(a), get(b)));
    }
    for role in a.tints.keys().chain(b.tints.keys()) {
        let (x, y) = (a.tints.get(role), b.tints.get(role));
        let name = y.or(x).map(|t| t.0.clone()).unwrap_or_default();
        out.tints.insert(role.clone(), (name, lerp(x.map_or(0.0, |t| t.1), y.map_or(0.0, |t| t.1))));
    }
    // (a bone's layers at their own opacity, 100, where one frame does not speak of it)
    for bone in a.bone_opacity.keys().chain(b.bone_opacity.keys()) {
        let get = |c: &Controls| c.bone_opacity.get(bone).copied().unwrap_or(100.0);
        out.bone_opacity.insert(bone.clone(), lerp(get(a), get(b)));
    }
    // (an item at its own opacity, 100, where one frame does not fade it)
    for item in a.item_opacity.keys().chain(b.item_opacity.keys()) {
        let get = |c: &Controls| c.item_opacity.get(item).copied().unwrap_or(100.0);
        out.item_opacity.insert(*item, lerp(get(a), get(b)));
    }
    for item in a.item_bones.keys().chain(b.item_bones.keys()) {
        let (xs, ys) = (a.item_bones.get(item), b.item_bones.get(item));
        let bones = out.item_bones.entry(*item).or_default();
        for name in xs.into_iter().chain(ys).flat_map(|m| m.keys()) {
            let get = |m: Option<&HashMap<String, [f32; 5]>>| m.and_then(|m| m.get(name)).copied().unwrap_or(NO_MOVE);
            let (x, y) = (get(xs), get(ys));
            bones.insert(name.clone(), std::array::from_fn(|j| lerp(x[j], y[j])));
        }
    }
    out
}

/// The rig controls of a pose: the face rules (face::controls) on its channels, feelings and look, then the limbs
/// and the rules around them.
pub fn controls(shared: &Shared, pose: &Pose) -> Controls {
    let face = &shared.face;
    let channels = channels_of(shared, pose);
    // (the setters take only the names the data holds and FaceData::check keeps the rules from failing on those)
    let mut c = face_controls(face, &channels).unwrap_or_default();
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

/// The face channels the dials of a pose give: its channels, its feelings as "expr:<name>" and its look (the gaze and
/// the head turning with it).
pub(crate) fn channels_of(shared: &Shared, pose: &Pose) -> BTreeMap<String, f64> {
    let face = &shared.face;
    let mut channels: BTreeMap<String, f64> = pose.face.iter().map(|(k, v)| (k.clone(), f64::from(*v))).collect();
    for (k, v) in &pose.feel {
        channels.insert(format!("expr:{k}"), f64::from(*v));
    }
    let [lx, ly, lh] = pose.look.map(f64::from);
    *channels.entry("gaze_x".into()).or_insert(0.0) += lx;
    *channels.entry("gaze_y".into()).or_insert(0.0) += ly;
    *channels.entry("head_turn".into()).or_insert(0.0) += face.look_head[0] * lx * lh;
    *channels.entry("head_pitch".into()).or_insert(0.0) += face.look_head[1] * ly * lh;
    channels
}
