//! The face rules: a pose of face channels {channel: value, "expr:<name>": weight, "expr:<name>@<region>": weight}
//! turned into rig controls. A port of pipeline/face_channels.py (`controls`, `limit_lids`) and
//! motions.ears_pitch, step by step; the Python is the reference (tests/face.rs compares both on ~400 poses).
//! Scales are factors here (Python: %), computed in f64 and put into `Controls` as f32.
use crate::bundle::FaceData;
use crate::pynum::py_max;
use crate::{Controls, EngineError};
use std::collections::{BTreeMap, BTreeSet};

const EXPR: &str = "expr:";
const REGIONS: [&str; 5] = ["eyes", "brows", "mouth", "cheeks", "head"];
/// "expr:<name>@lips" (face_channels.LIPS): its weight on the mouth, as "@mouth", but the drawn teeth stay as the
/// other faces have them (a feeling passing over the face); its index among the regional weights.
const LIPS: usize = REGIONS.len();
/// The index of the teeth's weight in a face's weights: the mouth's without the lips'.
const TEETH: usize = REGIONS.len();
/// "expr:<name>@skin" (face_channels.SKIN): its weight on the skin's color and the parts laid over it that fade with a
/// weight only (the data's `skin_colors`, `skin_channels`, `skin_parts`), the held face's in the acting; its index among
/// the regional weights and in a face's weights.
const SKIN: usize = REGIONS.len() + 1;
const BLINK: [&str; 3] = ["blink", "blink_L", "blink_R"];
const SQUINT_HEAVY: f64 = 0.6; // face_channels.py:248, a squinted eye's heavy lid
const WINK_SHUT: f64 = 0.9; // :280, the wink's "^" shows from here
const WINK_LIFT: f64 = 0.5; // :281, drawn lids lift on the open eye
const ARCS_MIN: f64 = 30.0; // :272, the "^ ^" arcs' height at the start (%) ...
const ARCS_GROW: f64 = 140.0; // ... growing by this per unit of the smile past half
const MARK_MIN: f64 = 0.02; // :333, a comic mark smaller than this stays hidden
const FLUSH_SKIN: f64 = 0.35; // :343
const FLUSH_SHADE: f64 = 0.3; // :344
const LIDDED_ON: f64 = 0.01; // :363
const SWAPPED_ON: f64 = 0.5; // :365
const BLINK_HALF: f64 = 0.5; // :241, a blink is half-way (rest -> half) up to here, then half -> closed
const EYE_SMILE_HALF: f64 = 0.5; // :263, the eye smile is crescents below this, "^ ^" arcs from here
const ASYM_CAP: f64 = 0.5; // :377, the share a side version takes at most (2k <= 1)
const BROW_SHOW_MIN: f64 = 0.01; // :392 and :406, the brows show from this share of their pull
const EYES_ARCS_FLAT: f64 = 0.1; // :268, the eyes' height factor under the arcs (Python 10 %)
const HELD_LIDS_MAX: f64 = 1.0; // :423 and :438, the lids' weights add up to this at most

/// Python's rest_opacity.
pub(crate) fn rest_opacity(face: &FaceData, part: &str) -> f64 {
    if face.visible_at_rest.iter().any(|p| p == part) { 100.0 } else { 0.0 }
}

/// A channel's, part's, bone's or color role's region (face_channels.region_of), as an index into REGIONS.
fn region_index(face: &FaceData, name: &str) -> usize {
    let r = face.regions.get(name).map(String::as_str).unwrap_or("eyes");
    REGIONS.iter().position(|x| *x == r).unwrap_or(0)
}

/// face_channels.Controls, in f64 and with scales as factors.
#[derive(Default)]
struct Work {
    morphs: BTreeMap<String, BTreeMap<String, f64>>,
    bones: BTreeMap<String, ([f64; 2], f64, [f64; 2])>,
    opacity: BTreeMap<String, f64>,
    tints: BTreeMap<String, (String, f64)>,
}

impl Work {
    fn morph(&mut self, part: &str, target: &str, w: f64) {
        if w != 0.0 {
            *self.morphs.entry(part.into()).or_default().entry(target.into()).or_insert(0.0) += w;
        }
    }

    fn bone(&mut self, name: &str, translate: [f64; 2], rotate: f64, scale: [f64; 2]) {
        let b = self.bones.entry(name.into()).or_insert(([0.0, 0.0], 0.0, [1.0, 1.0]));
        b.0 = [b.0[0] + translate[0], b.0[1] + translate[1]];
        b.1 += rotate;
        b.2 = [b.2[0] * scale[0], b.2[1] * scale[1]];
    }
}

fn smoothstep(u: f64) -> f64 { u * u * (3.0 - 2.0 * u) }

/// (translate y, scale y factor) of the ears at a bow of `v` (motions.ears_pitch): the bottom up `rise` px at a full
/// bow, the top kept.
fn ears_pitch(face: &FaceData, v: f64) -> (f64, f64) {
    let rise = face.ears.rise * v.min(face.ears.pitch_max);
    (-rise / 2.0, 1.0 - rise / face.ears.height)
}

/// The rig controls of a pose {channel: value, "expr:<name>": weight, "expr:<name>@<region>": weight}.
/// Channels the data lacks and expressions it lacks are errors (UnknownChannel / UnknownFeeling).
/// An expression's weight on a region: its own there, else its plain one.
fn region_weight(regional: &BTreeMap<(&str, usize), f64>, base: &BTreeMap<&str, f64>, name: &str, region: usize) -> f64 {
    regional.get(&(name, region)).or_else(|| base.get(name)).copied().unwrap_or(0.0)
}

pub fn controls(face: &FaceData, pose: &BTreeMap<String, f64>) -> Result<Controls, EngineError> {
    // "expr:<name>": an expression's weight; "@<region>": its weight on one region only
    let mut base: BTreeMap<&str, f64> = BTreeMap::new();
    let mut regional: BTreeMap<(&str, usize), f64> = BTreeMap::new();
    let mut pose_ch: BTreeMap<&str, f64> = BTreeMap::new();
    // "<mouth channel>@lips" (face_channels.LIPS): drawn as that channel, the teeth as the face has them
    let mut lips: BTreeMap<&str, f64> = BTreeMap::new();
    for (k, w) in pose {
        match k.strip_prefix(EXPR) {
            Some(rest) => {
                let (name, region) = rest.split_once('@').unwrap_or((rest, ""));
                if region.is_empty() {
                    base.insert(name, *w);
                } else {
                    let named = match region { "lips" => Some(LIPS), "skin" => Some(SKIN), _ => None };
                    let Some(r) = REGIONS.iter().position(|x| *x == region).or(named) else {
                        return Err(EngineError::UnknownChannel(k.clone()));
                    };
                    regional.insert((name, r), *w);
                }
            }
            None => match k.strip_suffix("@lips") {
                Some(ch) => {
                    if !face.mouth_targets.iter().any(|(m, _)| m == ch) {
                        return Err(EngineError::UnknownChannel(k.clone()));
                    }
                    lips.insert(ch, *w);
                }
                None => {
                    pose_ch.insert(k, *w);
                }
            },
        }
    }
    let mut names: BTreeSet<&str> = base.keys().copied().collect();
    names.extend(regional.keys().map(|(n, _)| *n));
    if let Some(k) = pose_ch.keys().find(|k| !face.channels.iter().any(|c| c.name == **k)) {
        return Err(EngineError::UnknownChannel((*k).into()));
    }
    // "neutral" is an expression with nothing in it (the data leaves it out)
    names.retain(|n| *n != "neutral");
    if let Some(n) = names.iter().find(|n| !face.expressions.contains_key(**n)) {
        return Err(EngineError::UnknownFeeling((*n).into()));
    }
    // (the mouth's with its lips; the teeth's: the mouth's without them)
    let teeth = |name: &str| region_weight(&regional, &base, name, 2);
    let skin = |name: &str| region_weight(&regional, &base, name, SKIN); // (the skin's color: SKIN)
    let weight = |name: &str, region: usize| {
        region_weight(&regional, &base, name, region) + if region == 2 { regional.get(&(name, LIPS)).copied().unwrap_or(0.0) } else { 0.0 }
    };
    let mut chans: BTreeMap<String, f64> = pose_ch.iter().map(|(k, w)| ((*k).into(), *w)).collect();
    for name in &names {
        for (ch, x) in face.expressions[*name].extra.iter() {
            let w = if face.skin_channels.contains(ch) { skin(name) } else { weight(name, region_index(face, ch)) };
            *chans.entry(ch.clone()).or_insert(0.0) += x * w;
        }
    }
    // [(its motion face, a weight per region, the teeth's and the skin color's)], the ones that show at all
    let faces: Vec<(&crate::bundle::ExprFace, [f64; 7])> = names.iter()
        .map(|name| {
            let e = &face.expressions[*name];
            (&e.face, std::array::from_fn(|r| match r {
                TEETH => teeth(name) * e.weight,
                SKIN => skin(name) * e.weight,
                _ => weight(name, r) * e.weight,
            }))
        })
        .filter(|(_, ws)| ws.iter().any(|w| *w != 0.0))
        .collect();
    let mut extra_unknown = chans.keys().filter(|k| !face.channels.iter().any(|c| &c.name == *k));
    if let Some(k) = extra_unknown.next() {
        return Err(EngineError::UnknownChannel(k.clone())); // an expression's extra the data lacks
    }
    // (the teeth's mouth: the channels without their lips')
    let clamped = |name: &str, x: f64| face.channels.iter().find(|c| c.name == name).map_or(x, |c| x.min(c.hi).max(c.lo));
    let kept: BTreeMap<&str, f64> = lips.keys().map(|ch| (*ch, clamped(ch, chans.get(*ch).copied().unwrap_or(0.0)))).collect();
    for (ch, w) in &lips {
        *chans.entry((*ch).into()).or_insert(0.0) += w;
    }
    let v: BTreeMap<&str, f64> = face.channels.iter()
        .map(|c| (c.name.as_str(), chans.get(&c.name).copied().unwrap_or(0.0).min(c.hi).max(c.lo)))
        .collect();
    let g = |name: &str| v.get(name).copied().unwrap_or(0.0);
    let mut c = Work::default();

    // gaze and head
    c.bone("pupils", [face.gaze[0] * g("gaze_x"), face.gaze[1] * g("gaze_y")], 0.0, [1.0, 1.0]);
    c.bone("head", [0.0, face.head_nod * g("head_nod")], face.head_tilt * g("head_tilt"), [1.0, 1.0]);
    let turn = g("head_turn");
    if turn != 0.0 {
        for (bone, px) in face.head_turn.iter() {
            c.bone(bone, [px * turn, 0.0], 0.0, [1.0, 1.0]);
        }
    }
    let bow = g("head_pitch");
    if bow != 0.0 {
        for (bone, px) in face.head_pitch.iter() {
            c.bone(bone, [0.0, px * bow], 0.0, [1.0, 1.0]);
        }
        let (rise, tall) = ears_pitch(face, bow);
        c.bone("ears", [0.0, rise], 0.0, [1.0, tall]);
    }

    // eyes: a blink goes rest -> half -> closed on the drawn lids and on the dots
    for (ch, suffix) in [("blink", ""), ("blink_L", "_L"), ("blink_R", "_R")] {
        let b = g(ch);
        let (half, closed) = if b <= BLINK_HALF { (2.0 * b, 0.0) } else { (2.0 - 2.0 * b, 2.0 * b - 1.0) };
        for part in ["lids", "eye_pupil"] {
            c.morph(part, &format!("half{suffix}"), half);
            c.morph(part, &format!("closed{suffix}"), closed);
        }
    }
    for (ch, target) in face.lid_targets.iter() {
        c.morph("lids", target, g(ch));
    }
    for side in ["L", "R"] {
        c.morph("lids", &format!("heavy_{side}"), SQUINT_HEAVY * g(&format!("squint_{side}")));
    }
    let wide = g("eyes_wide");
    c.morph("lids", "open", wide);
    c.bone("eyes", [0.0, 0.0], 0.0, [1.0 + face.eyes_wide[0] * wide / 100.0, 1.0 + face.eyes_wide[1] * wide / 100.0]);
    let size = g("pupil_size");
    c.morph("eye_pupil", if size > 0.0 { "big" } else { "small" }, size.abs());
    c.morph("eye_pupil", "teary", g("teary"));
    for part in ["eye_shine", "pupil_shine"] {
        c.opacity.insert(part.into(), 100.0 * g("teary"));
    }
    if BLINK.iter().chain(["squint_L", "squint_R"].iter()).any(|ch| g(ch) != 0.0)
        || face.lid_targets.iter().any(|(ch, _)| g(ch) != 0.0)
    {
        c.opacity.insert("lids".into(), 100.0);
    }
    // eye smile: up to half the lower lids push up; past half "^ ^" arcs grow in
    let s = g("eye_smile");
    if s != 0.0 {
        if s < EYE_SMILE_HALF {
            c.opacity.insert("lower_lids".into(), 100.0);
            c.morph("lower_lids", "smile", 2.0 * s);
        } else {
            c.morph("lids", "open", 1.0);
            c.bone("eyes", [0.0, 0.0], 0.0, [1.0, EYES_ARCS_FLAT]);
            for part in ["eye", "eye_pupil"] {
                c.opacity.insert(part.into(), 0.0);
            }
            c.opacity.insert("eye_arcs".into(), 100.0);
            c.bone("eye_arcs", [0.0, 0.0], 0.0, [1.0, (ARCS_MIN + ARCS_GROW * (s - EYE_SMILE_HALF)) / 100.0]);
        }
    }

    // a wink: the screen-right eye shuts under a skin-colored lid, leaving a "^"
    let w = g("wink");
    if w != 0.0 {
        c.opacity.insert("wink_lid".into(), 100.0);
        c.morph("wink_lid", "wink", w);
        c.opacity.insert("wink_arc".into(), if w >= WINK_SHUT { 100.0 } else { 0.0 });
        c.morph("lids", "open", WINK_LIFT * w);
        c.morph("brows", "wink", w);
    }

    // eyebrows (drawn on 인상 2 only)
    for (ch, target) in face.brow_targets.iter() {
        c.morph("brows", target, g(ch));
    }

    // mouth: the spoken shapes first, then the face's, their weights adding up to mouthMax at most
    let mut spoken: Vec<(String, f64)> = Vec::new(); // target -> weight, in the order they came
    let mut mouth: Vec<(String, f64)> = Vec::new();
    fn add(into: &mut Vec<(String, f64)>, target: &str, w: f64) {
        match into.iter_mut().find(|(t, _)| t == target) {
            Some(e) => e.1 += w,
            None => into.push((target.into(), w)),
        }
    }
    let mut held: Vec<(String, f64)> = Vec::new(); // ...and the mouth whether the teeth hide is read from (the lips' left out)
    for (ch, target) in face.mouth_targets.iter() {
        let said = face.spoken.contains(ch);
        add(if said { &mut spoken } else { &mut mouth }, target, g(ch));
        if !said {
            add(&mut held, target, kept.get(ch.as_str()).copied().unwrap_or_else(|| g(ch)));
        }
    }
    for (f, ws) in &faces {
        if let Some(m) = f.morphs.get("mouth") {
            for (target, x) in m.iter() {
                add(&mut mouth, target, x * ws[2]);
                add(&mut held, target, x * ws[TEETH]);
            }
        }
    }
    let mut said: f64 = spoken.iter().map(|(_, w)| w).sum();
    if said > face.mouth_max {
        for (_, w) in spoken.iter_mut() {
            *w = *w * face.mouth_max / said;
        }
        said = face.mouth_max;
    }
    let rest: f64 = mouth.iter().map(|(_, w)| w).sum();
    // whether the mouth is shut (the drawn teeth hide) is the face's, not the words'
    let held_rest: f64 = held.iter().map(|(_, w)| w).sum();
    let held_shut = if held_rest != 0.0 {
        held.iter().filter(|(t, _)| face.shut_shapes.contains(t)).map(|(_, w)| w).sum::<f64>() * (face.mouth_max / held_rest).min(1.0)
    } else { 0.0 };
    if rest > face.mouth_max - said {
        for (_, w) in mouth.iter_mut() {
            *w = *w * (face.mouth_max - said) / rest;
        }
    }
    for (target, w) in &spoken {
        add(&mut mouth, target, *w);
    }
    let out = g("tongue_out");
    for (target, w) in &mouth {
        c.morph("mouth", target, *w);
        // the tongue follows the mouth's shapes, and keeps its own shape stuck out
        c.morph("tongue", target, w * (1.0 - out));
    }
    c.morph("tongue", "out", out);
    let opening = mouth.iter().filter(|(t, _)| face.open_shapes.contains(t)).map(|(_, w)| w).sum::<f64>().min(1.0);
    if opening != 0.0 {
        c.tints.insert("mouth".into(), (face.mouth_inner.clone(), face.mouth_opening * opening));
    }
    // the drawn upper teeth hide on a shut mouth, all at once
    let mut shut = held_shut + out;
    shut += faces.iter().map(|(f, ws)| f.teeth_hidden * ws[TEETH]).sum::<f64>();
    let u = ((shut - face.teeth_hide[0]) / (face.teeth_hide[1] - face.teeth_hide[0])).clamp(0.0, 1.0);
    c.opacity.insert("drawn_teeth".into(), 100.0 * (1.0 - smoothstep(u)));

    // comic marks: the value is the mark's size, 0 hidden
    for ch in face.channels.iter().filter(|ch| ch.name.starts_with("mark_")) {
        let size = g(&ch.name);
        if size > MARK_MIN {
            let part = &ch.name["mark_".len()..];
            c.opacity.insert(part.into(), 100.0);
            c.bone(part, [0.0, 0.0], 0.0, [size, size]);
        }
    }

    // cheeks
    let r = g("cheek_raise");
    let grow = 1.0 + face.cheek_raise[1] * r / 100.0;
    c.bone("cheeks", [0.0, -face.cheek_raise[0] * r], 0.0, [grow, grow]);
    c.opacity.insert("flush".into(), 100.0 * g("blush"));
    if g("flush_red") != 0.0 {
        c.tints.insert("skin".into(), (face.anger_red.clone(), FLUSH_SKIN * g("flush_red")));
        c.tints.insert("skin_shade".into(), (face.anger_red.clone(), FLUSH_SHADE * g("flush_red")));
    }

    // the expressions' motion faces, weighted (the mouth is in above)
    let mut shown: BTreeMap<&str, f64> = BTreeMap::new();
    for (f, ws) in &faces {
        for (part, targets) in f.morphs.iter() {
            if part != "mouth" {
                for (target, x) in targets.iter() {
                    c.morph(part, target, x * ws[region_index(face, part)]);
                }
            }
        }
        for (bone, [tx, ty, rot, sx, sy]) in f.bones.iter() {
            let w = ws[region_index(face, bone)];
            c.bone(bone, [tx * w, ty * w], rot * w, [1.0 + (sx - 100.0) * w / 100.0, 1.0 + (sy - 100.0) * w / 100.0]);
        }
        for (role, (color, amount)) in f.tints.iter() {
            let had = c.tints.get(role).map(|t| (t.0.clone(), t.1)).unwrap_or((color.clone(), 0.0));
            let w = ws[if face.skin_colors.contains(role) { SKIN } else { region_index(face, role) }];
            c.tints.insert(role.clone(), (had.0, had.1 + amount * w));
        }
        for (part, o) in f.opacity.iter() {
            let w = ws[if face.skin_parts.contains(part) { SKIN } else { region_index(face, part) }];
            let k = if face.lidded.contains(part) {
                if w > LIDDED_ON { 1.0 } else { 0.0 }
            } else if face.swapped.contains(part) {
                if w >= SWAPPED_ON { 1.0 } else { 0.0 }
            } else {
                w
            };
            *shown.entry(part).or_insert(0.0) += (o - rest_opacity(face, part)) * k;
        }
    }
    for (part, d) in shown {
        let now = c.opacity.get(part).copied().unwrap_or_else(|| rest_opacity(face, part));
        c.opacity.insert(part.into(), (now + d).clamp(0.0, 100.0));
    }

    // asymmetry: the shapes with a side version give up 2|a| of their weight to it
    let a = g("asym");
    if a != 0.0 {
        let side = if a > 0.0 { "L" } else { "R" };
        let k = a.abs().min(ASYM_CAP);
        for (part, targets) in face.asym.iter() {
            let Some(m) = c.morphs.get_mut(part) else { continue };
            for t in targets {
                let w = m.get(t).copied().unwrap_or(0.0);
                if w != 0.0 {
                    m.insert(t.clone(), w * (1.0 - 2.0 * k));
                    *m.entry(format!("{t}_{side}")).or_insert(0.0) += 2.0 * k * w;
                }
            }
        }
    }

    // a face drawn without brows has cartoon brows that take the drawn brows' looks, shown only while a feeling moves them
    if let Some(brows) = c.morphs.get("brows").cloned() {
        let [show0, show1] = face.expr_brow_show;
        let pull: f64 = brows.values().map(|w| w.abs()).sum();
        let s = ((pull - show0) / (show1 - show0)).clamp(0.0, 1.0);
        if s > BROW_SHOW_MIN {
            c.morphs.insert(face.expr_brows.clone(), brows.clone());
            c.opacity.insert(face.expr_brows.clone(), 100.0);
            c.bone(&face.expr_brows, [0.0, 0.0], 0.0, [1.0, smoothstep(s)]);
        }
        // a face that shows the brows' looks on its lids has lid shapes under the brows' names
        for (t, k) in face.brow_on_lids.iter() {
            if let Some(w) = brows.get(t).filter(|w| **w != 0.0) {
                let lids = c.morphs.entry("lids".into()).or_default();
                *lids.entry(format!("brow_{t}")).or_insert(0.0) += k * w;
                c.opacity.insert("lids".into(), 100.0);
            }
        }
        c.morphs.entry("lids".into()).or_default();
        let rise: BTreeMap<String, f64> = brows.iter().filter(|(t, _)| t.starts_with("raise")).map(|(t, w)| (t.clone(), *w)).collect();
        let s = ((rise.values().sum::<f64>() - show0) / (show1 - show0)).clamp(0.0, 1.0);
        if s > BROW_SHOW_MIN {
            c.morphs.insert(face.expr_ridge.clone(), rise);
            c.opacity.insert(face.expr_ridge.clone(), 100.0);
            c.bone(&face.expr_ridge, [0.0, 0.0], 0.0, [1.0, smoothstep(s)]);
        }
    }
    if let Some(lids) = c.morphs.get_mut("lids") {
        limit_lids(face, lids);
    }
    Ok(into_controls(c))
}

/// The lids never come down past the eye: their shapes' weights add up to 1 (shut) at most (face_channels.limit_lids).
fn limit_lids(face: &FaceData, lids: &mut BTreeMap<String, f64>) {
    if lids.is_empty() {
        return;
    }
    let blink = |t: &str| face.blink_shapes.iter().any(|b| b == t);
    let sided = |t: &str| t.ends_with("_L") || t.ends_with("_R");
    let shut = (lids.get("closed").copied().unwrap_or(0.0) + 0.5 * lids.get("half").copied().unwrap_or(0.0)).min(1.0);
    let held: Vec<String> = lids.keys().filter(|t| *t != "open" && !blink(t) && !sided(t)).cloned().collect();
    if shut != 0.0 && held.iter().any(|t| lids[t] != 0.0) {
        for t in &held {
            *lids.get_mut(t).unwrap() *= 1.0 - shut;
        }
        lids.remove("half");
        lids.insert("closed".into(), shut);
    }
    // the brows' looks (brow_*) take only the room the other shapes leave
    let look_keys: Vec<String> = lids.keys().filter(|t| t.starts_with("brow_")).cloned().collect();
    let looks: Vec<(String, f64)> = look_keys.into_iter().map(|t| { let w = lids.remove(&t).unwrap(); (t, w) }).collect();
    let side_sum = |s: &str| lids.iter().filter(|(t, _)| t.ends_with(s)).map(|(_, w)| w).sum::<f64>();
    let sides = side_sum("_L").max(side_sum("_R"));
    let mut total = lids.iter().filter(|(t, _)| *t != "open" && !sided(t)).map(|(_, w)| w).sum::<f64>() + sides;
    if total > HELD_LIDS_MAX {
        for (t, w) in lids.iter_mut() {
            if t != "open" {
                *w /= total;
            }
        }
        total = HELD_LIDS_MAX;
    }
    let room = (1.0 - total).max(0.0);
    let extra: f64 = looks.iter().map(|(_, w)| w).sum();
    for (t, w) in looks {
        lids.insert(t, if extra != 0.0 { w * (room / extra).min(1.0) } else { 0.0 });
    }
    // held lids come down no further than lidFloor: the black of the eye still shows
    let edge = |t: &str| -> Option<[f64; 2]> {
        let key: Option<&str> = if let Some(look) = t.strip_prefix("brow_") {
            face.brow_lids.get(look).map(String::as_str)
        } else if sided(t) {
            Some(t.rsplit_once('_').unwrap().0)
        } else {
            Some(t)
        };
        key.and_then(|k| face.lid_shapes.get(k)).copied()
    };
    let depth: Vec<(String, f64)> = lids.iter()
        .filter(|(t, _)| *t != "open" && !blink(t))
        .filter_map(|(t, w)| edge(t).map(|e| (t.clone(), w * ((e[0] + e[1]) / 2.0 - face.lid_rest))))
        .collect();
    let down: f64 = depth.iter().map(|(_, d)| d).sum();
    if face.lid_rest + down > face.lid_floor {
        let k = (face.lid_floor - face.lid_rest) / down;
        for (t, _) in depth {
            *lids.get_mut(&t).unwrap() *= k;
        }
    }
    // a held lid that comes only a hair over the eye comes a little further (lidThin): how far the lids come over the
    // eye at the deeper corner, of either eye (one narrowed: its own lid), a blink under way with them, the held
    // shapes all brought down by one share, never past what the shapes add up to (1)
    let shaped: Vec<(String, [f64; 2])> = lids.keys().filter(|t| *t != "open").filter_map(|t| edge(t).map(|e| (t.clone(), e))).collect();
    let corner = |side: &str| {
        let (mut outer, mut inner) = (face.lid_rest, face.lid_rest);
        for (t, e) in &shaped {
            if sided(t) && !t.ends_with(side) {
                continue;
            }
            outer += lids[t] * (e[0] - face.lid_rest);
            inner += lids[t] * (e[1] - face.lid_rest);
        }
        py_max(outer, inner)
    };
    let cover = py_max(corner("_L"), corner("_R")) - face.eye_top;
    let held: Vec<&String> = shaped.iter().map(|(t, _)| t).filter(|t| !blink(t)).collect();
    if 0.0 < cover && cover < face.lid_thin && !held.is_empty() {
        let mut k = (face.eye_top - face.lid_rest + face.lid_thin * (cover / face.lid_thin).sqrt()) / (face.eye_top - face.lid_rest + cover);
        let some: f64 = held.iter().map(|t| lids[*t]).sum();
        let rest = lids.iter().filter(|(t, _)| *t != "open").map(|(_, w)| w).sum::<f64>() - some;
        if some > 0.0 && rest + k * some > 1.0 {
            k = py_max(1.0, (1.0 - rest) / some);
        }
        let held: Vec<String> = held.into_iter().cloned().collect();
        for t in held {
            *lids.get_mut(&t).unwrap() *= k;
        }
    }
}

fn into_controls(c: Work) -> Controls {
    Controls {
        bones: c.bones.into_iter()
            .map(|(b, (t, r, s))| (b, [t[0] as f32, t[1] as f32, r as f32, s[0] as f32, s[1] as f32]))
            .collect(),
        morphs: c.morphs.into_iter().map(|(p, ts)| (p, ts.into_iter().map(|(t, w)| (t, w as f32)).collect())).collect(),
        opacity: c.opacity.into_iter().map(|(p, o)| (p, o as f32)).collect(),
        tints: c.tints.into_iter().map(|(r, (h, a))| (r, (h, a as f32))).collect(),
        ..Controls::default()
    }
}
