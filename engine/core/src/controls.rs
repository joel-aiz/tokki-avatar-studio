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

/// What a blend between eyes of another shape covers with a blink (the rules' SWAP_*: acting.py).
pub struct EyeCover<'a> {
    /// s the blink lasts, at the middle of the blend (no longer than the blend)
    pub blink: f64,
    /// the parts that make the eyes' shape: shown at least half more in one frame than in the other, the eyes differ
    pub shapes: &'a [String],
    /// the parts whose opacity and shapes, and the bones whose moves, the blink takes out of the mix
    pub parts: &'a [String],
    pub bones: &'a [String],
}

impl crate::rules::Rules {
    pub fn eye_cover(&self) -> EyeCover<'_> {
        EyeCover { blink: self.swap_blink, shapes: &self.swap_eye_shapes, parts: &self.swap_eye_parts,
                   bones: &self.swap_eye_bones }
    }
}

/// Whether two frames show the eyes in another shape: a part of `eyes.shapes` shown at least half more in one than in
/// the other (a part a frame says nothing of at its rest) (chat_interrupt.eyes_differ).
pub fn eyes_differ(a: &Controls, b: &Controls, eyes: &EyeCover, rest_opacity: &dyn Fn(&str) -> f32) -> bool {
    let get = |c: &Controls, p: &str| c.opacity.get(p).copied().unwrap_or_else(|| rest_opacity(p));
    eyes.shapes.iter().any(|p| (get(a, p) - get(b, p)).abs() >= 50.0)
}

/// Whether one of two frames shows the ^ ^ arcs and the other not (at least half apart): such eyes change in one frame,
/// not under a blink (cover; chat_interrupt.arcs_differ).
pub fn arcs_differ(a: &Controls, b: &Controls, rest_opacity: &dyn Fn(&str) -> f32) -> bool {
    let get = |c: &Controls| c.opacity.get("eye_arcs").copied().unwrap_or_else(|| rest_opacity("eye_arcs"));
    (get(a) - get(b)).abs() >= 50.0
}

/// A blink's beats (motions.blink: 4 frames down, 1 shut, 4 up) as shares of it.
const BLINK_DOWN: f64 = 4.0 / 9.0;
const BLINK_SHUT: f64 = 1.0 / 9.0;

/// (shut, w) at k (0..=1) of a blend `len` s long: how far the lids are shut by the blink at its middle, and how far
/// the eyes are the second frame's (0 before the lids are shut, 1 after) (chat_interrupt.swap_blink).
fn swap_blink(k: f64, len: f64, blink: f64) -> (f64, f64) {
    let span = blink.min(len);
    let u = (k * len - (len - span) / 2.0) / span;
    let clamp = |x: f64| x.clamp(0.0, 1.0);
    let shut = if u < BLINK_DOWN { clamp(u / BLINK_DOWN) } else if u < BLINK_DOWN + BLINK_SHUT { 1.0 } else { clamp((1.0 - u) / BLINK_DOWN) };
    (shut, clamp((u - BLINK_DOWN) / BLINK_SHUT))
}

/// When the eyes after a cover blink blink by themselves soon after it has shut them (a feeling changing), the moment
/// (s from the blend's start) that blink is deepest: the cover blink keeps the lids shut until then and that blink opens
/// them (two blinks in a row read as one too many). None: no such blink. `shut_at(t)`: how far the lids of the eyes
/// after, alone, are shut t s after the blend's start. Looked for a frame (1/fps s) at a time from where the cover blink
/// would open the lids to a blink after it ends: the first frame at least half shut and not less shut than the next
/// (chat_interrupt.blink_hold).
pub fn blink_hold(shut_at: &dyn Fn(f64) -> f64, len: f64, blink: f64, fps: f64) -> Option<f64> {
    let span = blink.min(len);
    let start = (len - span) / 2.0;
    let (mut t, end) = (start + span * (BLINK_DOWN + BLINK_SHUT), start + span + blink);
    while t <= end + 1e-9 {
        let here = shut_at(t);
        if here >= 0.5 && here >= shut_at(t + 1.0 / fps) {
            return Some(t);
        }
        t += 1.0 / fps;
    }
    None
}

/// How far the lids of controls are shut (0..1: a blink's half counts half, as face_channels.limit_lids).
pub fn shut_of(c: &Controls) -> f64 {
    let lids = c.morphs.get("lids");
    let get = |t: &str| f64::from(lids.and_then(|m| m.get(t)).copied().unwrap_or(0.0));
    (get("closed") + 0.5 * get("half")).min(1.0)
}

/// A mix (`out`, of `a` and `b` at k over a blend `len` s long) with eyes of another shape covered by a blink: the
/// eyes' parts and bones are a's until the lids are shut, change while they stay shut and are b's after; the lids come
/// down over them as a blink does (the face rules: rest -> half -> closed; the lids the feeling holds going up as they
/// shut), the ^ ^ arcs flattening under them (chat_interrupt.covered: one rule, the engine's and the studio's). `hold`
/// (blink_hold): the lids stay shut from where they would open until then, and are b's own after it.
///
/// `arcs` (arcs_differ): the eyes are a's up to the middle of the blend and b's from it, changed in one frame, with no
/// blink (the lids stayed down too long; flattening the arcs and narrowing the eyes on the way still read as a blink).
#[allow(clippy::too_many_arguments)]
pub fn cover(out: &mut Controls, a: &Controls, b: &Controls, k: f64, len: f64, hold: Option<f64>, arcs: bool, eyes: &EyeCover,
             rest_opacity: &dyn Fn(&str) -> f32) {
    let (mut shut, w) = if arcs { (0.0, if k >= 0.5 { 1.0 } else { 0.0 }) } else { swap_blink(k, len, eyes.blink) };
    if let (Some(h), true, false) = (hold, w >= 1.0, arcs) {
        shut = if k * len < h { 1.0 } else { 0.0 };
    }
    let (shut, w) = (shut as f32, w as f32);
    let lerp = |x: f32, y: f32| x + (y - x) * w;
    for part in eyes.parts {
        if a.opacity.contains_key(part) || b.opacity.contains_key(part) {
            let get = |c: &Controls| c.opacity.get(part).copied().unwrap_or_else(|| rest_opacity(part));
            out.opacity.insert(part.clone(), lerp(get(a), get(b)));
        }
        let (xs, ys) = (a.morphs.get(part), b.morphs.get(part));
        if xs.is_some() || ys.is_some() {
            let get = |m: Option<&HashMap<String, f32>>, t: &str| m.and_then(|m| m.get(t)).copied().unwrap_or(0.0);
            let shapes = xs.into_iter().chain(ys).flat_map(|m| m.keys()).map(|t| (t.clone(), lerp(get(xs, t), get(ys, t)))).collect();
            out.morphs.insert(part.clone(), shapes);
        }
    }
    for bone in eyes.bones {
        if a.bones.contains_key(bone) || b.bones.contains_key(bone) {
            let (x, y) = (a.bones.get(bone).unwrap_or(&NO_MOVE), b.bones.get(bone).unwrap_or(&NO_MOVE));
            out.bones.insert(bone.clone(), std::array::from_fn(|j| lerp(x[j], y[j])));
        }
    }
    if shut > 0.0 {
        let (half, closed) = if shut <= 0.5 { (2.0 * shut, 0.0) } else { (2.0 - 2.0 * shut, 2.0 * shut - 1.0) };
        for (t, v) in out.morphs.entry("lids".into()).or_default().iter_mut() {
            if !matches!(t.as_str(), "open" | "half" | "closed") {
                *v *= 1.0 - shut;
            }
        }
        for part in ["lids", "eye_pupil"] {
            let shapes = out.morphs.entry(part.into()).or_default();
            for (t, v) in [("half", half), ("closed", closed)] {
                let was = shapes.get(t).copied().unwrap_or(0.0);
                shapes.insert(t.into(), was.max(v));
            }
        }
        out.opacity.insert("lids".into(), 100.0);
    }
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

#[cfg(test)]
mod tests {
    use super::*;

    fn names(v: &[&str]) -> Vec<String> { v.iter().map(|s| s.to_string()).collect() }

    fn all_eyes() -> (Vec<String>, Vec<String>, Vec<String>) {
        (names(&["eye", "eye_arcs", "heart_eyes", "spiral_eyes", "wink_lid"]),
         names(&["eye", "eye_arcs", "heart_eyes", "spiral_eyes", "wink_lid", "eye_pupil", "lids", "lower_lids", "eye_shine", "pupil_shine", "wink_arc"]),
         names(&["eyes", "eye_arcs"]))
    }

    fn rest(p: &str) -> f32 { if p == "eye" || p == "eye_pupil" { 100.0 } else { 0.0 } }

    fn near(x: f32, y: f32) -> bool { (x - y).abs() < 1e-4 }

    fn shape(c: &Controls, part: &str, t: &str) -> Option<f32> { c.morphs.get(part).and_then(|m| m.get(t)).copied() }

    /// Hearts going to pupils over a 0.4 s blend, at moments of it: the same numbers as the studio's
    /// (tests/test_chat_interrupt.py: test_the_cover_blink_is_the_engines).
    #[test]
    fn the_cover_blink_is_the_studios() {
        let (shapes, parts, bones) = all_eyes();
        let eyes = EyeCover { blink: 0.3, shapes: &shapes, parts: &parts, bones: &bones };
        let mut hearts = Controls::default();
        hearts.morphs.insert("lids".into(), HashMap::from([("heavy".to_string(), 0.4)]));
        hearts.opacity.extend([("eye_pupil".to_string(), 0.0), ("heart_eyes".to_string(), 100.0)]);
        let open = Controls::default();
        assert!(eyes_differ(&hearts, &open, &eyes, &rest) && eyes_differ(&open, &hearts, &eyes, &rest));
        assert!(!eyes_differ(&open, &open, &eyes, &rest) && !arcs_differ(&hearts, &open, &rest));
        let at = |k: f64| { let mut c = mix(&hearts, &open, k, &rest); cover(&mut c, &hearts, &open, k, 0.4, None, false, &eyes, &rest); c };
        // a quarter in: the blink has begun (3/8 shut), the eyes are still the hearts, the held lids going up
        let q = at(0.25);
        assert!(near(shape(&q, "lids", "half").unwrap(), 0.75) && near(shape(&q, "lids", "closed").unwrap(), 0.0));
        assert!(near(shape(&q, "lids", "heavy").unwrap(), 0.4 * 0.625) && near(q.opacity["lids"], 100.0));
        assert!(near(q.opacity["heart_eyes"], 100.0) && near(q.opacity["eye_pupil"], 0.0));
        // the middle: shut, half way from the hearts to the pupils
        let h = at(0.5);
        assert!(near(shape(&h, "lids", "closed").unwrap(), 1.0) && near(shape(&h, "lids", "half").unwrap(), 0.0));
        assert!(near(h.opacity["heart_eyes"], 50.0) && near(h.opacity["eye_pupil"], 50.0));
        // three quarters: the pupils, the lids opening (3/8 shut)
        let t = at(0.75);
        assert!(near(shape(&t, "lids", "half").unwrap(), 0.75) && near(t.opacity["eye_pupil"], 100.0) && near(t.opacity["heart_eyes"], 0.0));
        // before and after the blink (it is 0.3 s of the 0.4): the hearts, then the pupils, as they are
        assert!(near(at(0.1).opacity["heart_eyes"], 100.0) && shape(&at(0.1), "lids", "half").is_none());
        assert!(near(at(0.9).opacity["eye_pupil"], 100.0) && shape(&at(0.9), "lids", "half").is_none());
    }

    /// ^ ^ arcs going to open eyes over a 0.4 s blend: the arcs as they are up to the middle, the open eyes from it,
    /// changed in one frame, no lid coming down: the same numbers as the studio's (tests/test_chat_interrupt.py:
    /// test_arcs_turn_into_open_eyes_at_once_in_the_middle).
    #[test]
    fn arcs_turn_into_open_eyes_as_the_studios() {
        let (shapes, parts, bones) = all_eyes();
        let eyes = EyeCover { blink: 0.3, shapes: &shapes, parts: &parts, bones: &bones };
        let mut arcs = Controls::default();
        arcs.bones.insert("eyes".into(), [0.0, 0.0, 0.0, 1.0, 0.1]);
        arcs.bones.insert("eye_arcs".into(), [0.0, 0.0, 0.0, 1.0, 1.0]);
        arcs.morphs.insert("lids".into(), HashMap::from([("open".to_string(), 1.0)]));
        arcs.opacity.extend([("eye".to_string(), 0.0), ("eye_pupil".to_string(), 0.0), ("eye_arcs".to_string(), 100.0)]);
        let open = Controls::default();
        assert!(arcs_differ(&arcs, &open, &rest) && !arcs_differ(&open, &open, &rest));
        let at = |k: f64| { let mut c = mix(&arcs, &open, k, &rest); cover(&mut c, &arcs, &open, k, 0.4, None, true, &eyes, &rest); c };
        for k in [0.1, 0.25, 0.49] {
            let c = at(k);
            assert!(c.opacity["eye_arcs"] == 100.0 && c.opacity["eye"] == 0.0 && c.opacity["eye_pupil"] == 0.0, "{k}");
            assert!(c.bones["eye_arcs"][4] == 1.0 && c.bones["eyes"][4] == 0.1 && shape(&c, "lids", "open") == Some(1.0), "{k}");
            assert!(shape(&c, "lids", "half").is_none() && shape(&c, "lids", "closed").is_none(), "{k}");
        }
        for k in [0.5, 0.75, 0.9] {
            let c = at(k);
            assert!(c.opacity["eye_arcs"] == 0.0 && c.opacity["eye"] == 100.0 && c.opacity["eye_pupil"] == 100.0, "{k}");
            assert!(c.bones["eyes"][4] == 1.0 && shape(&c, "lids", "open") == Some(0.0) && !c.morphs.contains_key("lower_lids"), "{k}");
            assert!(shape(&c, "lids", "half").is_none() && shape(&c, "lids", "closed").is_none(), "{k}");
        }
    }

    /// The eyes after blinking by themselves soon after the cover blink has shut them: the lids stay shut until that
    /// blink is deepest and open with it. The same numbers as the studio's (tests/test_chat_interrupt.py:
    /// test_a_blink_of_the_eyes_after_joins_the_cover_blink).
    #[test]
    fn the_cover_blink_waits_for_the_next_blink() {
        let peak = |t: f64| (1.0 - (t - 0.32).abs() / 0.1).max(0.0);
        let hold = blink_hold(&peak, 0.4, 0.3, 30.0).unwrap();
        assert!((hold - (0.05 + 0.3 * 5.0 / 9.0 + 3.0 / 30.0)).abs() < 1e-9, "{hold}");
        assert!(blink_hold(&|_| 0.0, 0.4, 0.3, 30.0).is_none());
        assert!(blink_hold(&|t| 0.4 * peak(t), 0.4, 0.3, 30.0).is_none());
        let (shapes, parts, bones) = (names(&["eye", "eye_arcs"]), names(&["eye", "eye_arcs", "eye_pupil", "lids"]), names(&["eyes", "eye_arcs"]));
        let eyes = EyeCover { blink: 0.3, shapes: &shapes, parts: &parts, bones: &bones };
        let rest = |p: &str| if p == "eye" || p == "eye_pupil" { 100.0 } else { 0.0 };
        let mut arcs = Controls::default();
        arcs.opacity.extend([("eye".to_string(), 0.0), ("eye_pupil".to_string(), 0.0), ("eye_arcs".to_string(), 100.0)]);
        let open = Controls::default();
        let at = |k: f64| { let mut c = mix(&arcs, &open, k, &rest); cover(&mut c, &arcs, &open, k, 0.4, Some(hold), false, &eyes, &rest); c };
        let lid = |c: &Controls, t: &str| c.morphs.get("lids").and_then(|m| m.get(t)).copied();
        let w = at(0.75);
        assert!((lid(&w, "closed").unwrap() - 1.0).abs() < 1e-6 && (w.opacity["eye"] - 100.0).abs() < 1e-4);
        assert!(lid(&at(0.8), "half").is_none() && lid(&at(0.8), "closed").is_none());
    }
}
