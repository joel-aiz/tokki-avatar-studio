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
}

const NO_MOVE: [f32; 5] = [0.0, 0.0, 0.0, 1.0, 1.0];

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
