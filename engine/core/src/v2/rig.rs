//! The skeleton of parts v2, its motions' states and how far an outfit lets its legs go: `ruled` and what it stands on in
//! tools/pose_rig_lab/page.html, by the same names.
use super::svg::*;
use serde::Deserialize;
use std::collections::{BTreeMap, HashMap};
use std::sync::Arc;

pub const PELVIS: usize = 0;
pub const TORSO: usize = 1;
pub const HEAD: usize = 2;
pub const BONES: [&str; 11] = ["pelvis", "torso", "head", "upperL", "foreL", "upperR", "foreR", "thighL", "calfL", "thighR", "calfR"];
const PARENT: [usize; 11] = [0, 0, 1, 1, 3, 1, 5, 0, 7, 0, 9];
// (a side: 0 the left, 1 the right)
pub fn upper(s: usize) -> usize { 3 + 2 * s }
pub fn fore(s: usize) -> usize { 4 + 2 * s }
pub fn thigh(s: usize) -> usize { 7 + 2 * s }
pub fn calf(s: usize) -> usize { 8 + 2 * s }
pub fn side_of(b: usize) -> usize { usize::from(matches!(b, 5 | 6 | 9 | 10)) }
pub fn is_upper(b: usize) -> bool { b == 3 || b == 5 }
pub fn is_fore(b: usize) -> bool { b == 4 || b == 6 }
pub fn is_thigh(b: usize) -> bool { b == 7 || b == 9 }
pub fn is_calf(b: usize) -> bool { b == 8 || b == 10 }
/// the sign of a side's outward
pub fn way(s: usize) -> f64 { if s == 0 { -1.0 } else { 1.0 } }
fn bone(name: &str) -> Option<usize> { BONES.iter().position(|b| *b == name) }

pub type Worlds = [M; 11];

/// The body at a moment.
#[derive(Clone, Debug)]
pub struct State {
    pub angles: [f64; 11],
    pub offsets: [Option<P>; 11],
    pub root_angle: f64,
    pub root_move: P,
    /// the sample's drawn parts (Rig::elements), back to front
    pub order: Vec<usize>,
    /// the bones drawn again on top, and how much
    pub front: Option<(Vec<usize>, f64)>,
    pub turn: f64,
    pub pitch: f64,
    /// seconds of the studio motion whose face goes with it
    pub studio: Option<f64>,
    pub moving: bool,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Role { Other, Pants, Shoe, Shirt, Hand }

pub struct Element { pub bone: Option<usize>, pub role: Role, pub nodes: Nodes }

#[derive(Deserialize)]
struct RigJson { bones: HashMap<String, BoneJson>, #[serde(rename = "boneOf")] bone_of: HashMap<String, String>, pivots: HashMap<String, P>, root_pivot: P, elements: Vec<ElementJson> }
#[derive(Deserialize)]
struct BoneJson { parent: Option<String> }
#[derive(Deserialize)]
struct ElementJson { id: String, markup: String }
#[derive(Deserialize)]
struct RootJson { angle: f64, #[serde(rename = "move")] go: P }
#[derive(Deserialize)]
struct StateJson { angles: HashMap<String, f64>, offsets: HashMap<String, P>, root: RootJson, order: Vec<String> }

type Keys = Vec<(f64, f64)>;
#[derive(Deserialize)]
struct MotionJson {
    frames: usize,
    #[serde(default)] face: Option<(String, f64)>,
    tracks: BTreeMap<String, Keys>,
    #[serde(default)] orders: Vec<(f64, Vec<String>)>,
    #[serde(default)] front: Option<Vec<String>>,
}
#[derive(Deserialize)]
pub(super) struct RigFile { rig: RigJson, rest: StateJson, #[serde(default)] rules: Option<HashMap<String, [f64; 2]>>, xform: M, eyes: P, motions: BTreeMap<String, MotionJson> }

enum Track { Rx, Ry, Ra, Turn, Pitch, Face, Front, Offset(usize, usize), Angle(usize) }
pub struct Motion { pub frames: usize, pub face: Option<(String, f64)>, tracks: Vec<(Track, Keys)>, orders: Vec<(f64, Vec<usize>)>, front: Vec<usize>, /** the frames an arm is off its hanging, first and last: left, right, either */ off: [Option<P>; 3] }
/// An arm turned past this from its hanging lets go of what it holds; frames it takes to be gone.
const ARM_OFF: f64 = 5.0;
const HELD_FADE: f64 = 4.0;
impl Motion {
    /// heldAt: how much of what the left hand, the right and both hold shows at a frame
    pub fn held(&self, f: f64) -> [f64; 3] { self.off.map(|o| o.map_or(1.0, |[a, b]| ((a - f).max(f - b) / HELD_FADE).clamp(0.0, 1.0))) }
}

pub struct Rig {
    pub pivots: [P; 11],
    root_pivot: P,
    pub elements: Vec<Element>,
    pub pelvis_part: usize,
    pub sample_calf: [usize; 2],
    pub sample_shoe: [Vec<usize>; 2],
    pub skin_fore: [usize; 2],
    pub rest: State,
    rules: Vec<(usize, [f64; 2])>,
    pub xform: M,
    eyes: P,
    pub motions: BTreeMap<String, Motion>,
    pub rest_w: Worlds,
}

pub fn norm_ang(a: f64) -> f64 { (a + 180.0).rem_euclid(360.0) - 180.0 }

fn curve(k: &Keys, f: f64) -> f64 {
    let n = k.len();
    if f <= k[0].0 { return k[0].1 }
    if f >= k[n - 1].0 { return k[n - 1].1 }
    let i = k.iter().skip(1).position(|q| q.0 >= f).unwrap_or(0);
    let slope = |j: usize| {
        if j == 0 || j >= n - 1 { return 0.0 }
        let ((fa, va), (_, vb), (fc, vc)) = (k[j - 1], k[j], k[j + 1]);
        if (vb - va) * (vc - vb) <= 0.0 { 0.0 } else { (vc - va) / (fc - fa) }
    };
    let ((f0, v0), (f1, v1)) = (k[i], k[i + 1]);
    let h = f1 - f0;
    let t = (f - f0) / h;
    let (t2, t3) = (t * t, t * t * t);
    (2.0 * t3 - 3.0 * t2 + 1.0) * v0 + (t3 - 2.0 * t2 + t) * h * slope(i) + (-2.0 * t3 + 3.0 * t2) * v1 + (t3 - t2) * h * slope(i + 1)
}

pub const KNEE_LIFT: f64 = 2.0;
const HEAD_PX: f64 = 1.5; // (FACE_K, FACE_S: how the face turns)
const FACE_TURN: [f64; 4] = [12.0, 15.0, 15.0, 12.0]; // left, right, down, up
const FACE_S: [f64; 4] = [98.4, 99.5, 45.0, 44.4];

/// How an outfit holds the body: a skirt's legs, a long one's stand.
pub struct Hold { pub skirt: bool, pub long: bool, pub special: bool, pub rules: Option<HashMap<String, [f64; 2]>>, pub skirt_low: f64 }

const SKIRT_RULES: [(usize, f64); 4] = [(7, 5.0), (8, 15.0), (9, 5.0), (10, 15.0)];
const LONG_RULES: [(usize, f64); 4] = [(7, 1.5), (8, 3.0), (9, 1.5), (10, 3.0)];
const LONG_LEAN: f64 = 4.0;
const HANG: [f64; 2] = [62.0, 44.0];
const HANG_IN: f64 = 6.0;
const LONG_DIP: f64 = 3.0;
const SOLE_Y: f64 = 235.0;
const SHOE_BELOW: f64 = 9.0;
const SKIRT_LIFT: [f64; 2] = [6.0, 23.0];
const SWAY: f64 = 3.0;
const SWAY_LEAN: f64 = 4.0;
const SWAY_LIFT: f64 = 30.0;

impl Rig {
    pub(super) fn of(f: RigFile) -> Result<Rig, String> {
        let bad = |w: &str| format!("the kit's {w}");
        for (b, name) in BONES.iter().enumerate() {
            let parent = f.rig.bones.get(*name).ok_or_else(|| bad("bones"))?.parent.as_deref();
            if parent != (b > 0).then(|| BONES[PARENT[b]]) { return Err(bad("bones")) }
        }
        let mut pivots = [f.rig.root_pivot; 11];
        for (b, p) in pivots.iter_mut().enumerate().skip(1) { *p = *f.rig.pivots.get(BONES[b]).ok_or_else(|| bad("pivots"))? }
        let ids: HashMap<&str, usize> = f.rig.elements.iter().enumerate().map(|(i, e)| (e.id.as_str(), i)).collect();
        let id = |n: &str| ids.get(n).copied().ok_or_else(|| format!("the kit has no part {n:?}"));
        let elements = f.rig.elements.iter().map(|e| {
            let role = match e.id.as_str() {
                "Union_4" | "Union_3" | "Union_5" | "Union_7" | "Union_6" => Role::Pants,
                "Intersect_5" | "Rectangle 43457_2" | "Intersect_4" | "Rectangle 43457" => Role::Shoe,
                "Union" | "Intersect" | "Union_2" | "Intersect_2" | "Intersect_3" | "Ellipse 1398" | "Subtract" => Role::Shirt,
                "body" | "body_2" => Role::Hand,
                _ => Role::Other,
            };
            let bone = match f.rig.bone_of.get(&e.id) { Some(b) => Some(bone(b).ok_or_else(|| bad("bones"))?), None => None };
            Ok(Element { bone, role, nodes: read(&e.markup).ok_or_else(|| format!("the drawing of {:?}", e.id))? })
        }).collect::<Result<Vec<_>, String>>()?;
        let order = |o: &[String]| o.iter().map(|n| id(n)).collect::<Result<Vec<_>, _>>();
        let (mut angles, mut offsets) = ([0.0; 11], [None; 11]);
        for (n, v) in &f.rest.angles { angles[bone(n).ok_or_else(|| bad("rest"))?] = *v }
        for (n, v) in &f.rest.offsets { offsets[bone(n).ok_or_else(|| bad("rest"))?] = Some(*v) }
        let rest = State { angles, offsets, root_angle: f.rest.root.angle, root_move: f.rest.root.go, order: order(&f.rest.order)?, front: None, turn: 0.0, pitch: 0.0, studio: None, moving: false };
        let mut motions = BTreeMap::new();
        for (name, m) in f.motions {
            let wrong = || format!("the motion {name:?}");
            if !(1..=300).contains(&m.frames) || m.face.as_ref().is_some_and(|(_, r)| !(r.is_finite() && *r > 0.0 && *r < 100.0)) { return Err(wrong()) }
            let mut tracks = Vec::new();
            for (ch, keys) in m.tracks {
                if keys.is_empty() || keys.windows(3).any(|w| w[2].0 <= w[0].0) || keys.iter().any(|k| !(k.0.abs() < 1e5 && k.1.abs() < 1e5)) { return Err(wrong()) }
                let track = match ch.as_str() {
                    "rx" => Track::Rx, "ry" => Track::Ry, "ra" => Track::Ra, "front" => Track::Front, "face.turn" => Track::Turn, "face.pitch" => Track::Pitch,
                    c if c.starts_with("face.") => Track::Face,
                    c => match (c.strip_suffix(".ox"), c.strip_suffix(".oy")) {
                        (Some(b), _) => Track::Offset(bone(b).ok_or_else(wrong)?, 0),
                        (_, Some(b)) => Track::Offset(bone(b).ok_or_else(wrong)?, 1),
                        _ => Track::Angle(bone(c).ok_or_else(wrong)?),
                    },
                };
                if !matches!(track, Track::Face) { tracks.push((track, keys)) }
            }
            let orders = m.orders.iter().map(|(f, o)| Ok((*f, order(o)?))).collect::<Result<_, String>>()?;
            let front = m.front.iter().flatten().map(|b| bone(b).ok_or_else(wrong)).collect::<Result<_, _>>()?;
            motions.insert(name.clone(), Motion { frames: m.frames, face: m.face, tracks, orders, front, off: [None; 3] });
        }
        if motions.is_empty() { return Err(bad("motions")) }
        let rules = f.rules.iter().flatten().map(|(b, r)| Ok((bone(b).ok_or_else(|| bad("rules"))?, *r))).collect::<Result<_, String>>()?;
        let mut rig = Rig { pivots, root_pivot: f.rig.root_pivot, elements, pelvis_part: id("Union_4")?, sample_calf: [id("Union_7")?, id("Union_6")?],
            sample_shoe: [vec![id("Intersect_5")?, id("Rectangle 43457_2")?], vec![id("Intersect_4")?, id("Rectangle 43457")?]], skin_fore: [id("body")?, id("body_2")?],
            rest, rules, xform: f.xform, eyes: f.eyes, motions, rest_w: [ID; 11] };
        rig.rest_w = rig.worlds(&rig.rest);
        let mut off = Vec::new();
        for m in rig.motions.values() {
            let turned = |f: usize, s: usize| { let st = rig.state(m, f as f64); [upper(s), fore(s)].iter().any(|b| norm_ang(st.angles[*b] - rig.rest.angles[*b]).abs() > ARM_OFF) };
            let all: Vec<[bool; 2]> = (0..=m.frames).map(|f| [turned(f, 0), turned(f, 1)]).collect();
            let span = |on: &dyn Fn(&[bool; 2]) -> bool| Some([(all.iter().position(on)? as f64).max(HELD_FADE), (all.iter().rposition(on)? as f64).min(m.frames as f64 - HELD_FADE)]);
            off.push([span(&|a| a[0]), span(&|a| a[1]), span(&|a| a[0] || a[1])]);
        }
        for (m, o) in rig.motions.values_mut().zip(off) { m.off = o }
        Ok(rig)
    }

    pub fn cx(&self) -> f64 { self.pivots[TORSO][0] }

    pub fn worlds(&self, st: &State) -> Worlds {
        let mut w = [ID; 11];
        w[PELVIS] = mul(&tr(st.root_move[0], st.root_move[1]), &rot_at(st.root_angle, self.root_pivot));
        for b in 1..11 {
            let o = st.offsets[b].unwrap_or_default();
            w[b] = mul(&w[PARENT[b]], &mul(&tr(o[0], o[1]), &rot_at(st.angles[b], self.pivots[b])));
        }
        w
    }

    /// A motion's state at a frame (trackState).
    pub fn state(&self, m: &Motion, f: f64) -> State {
        let mut s = State { moving: true, ..self.rest.clone() };
        for (t, keys) in &m.tracks {
            let v = curve(keys, f);
            match *t {
                Track::Rx => s.root_move[0] = v,
                Track::Ry => s.root_move[1] = v,
                Track::Ra => s.root_angle = v,
                Track::Turn => s.turn = v,
                Track::Pitch => s.pitch = v,
                Track::Front => s.front = Some((m.front.clone(), v.clamp(0.0, 1.0))),
                Track::Offset(b, k) => s.offsets[b].get_or_insert_default()[k] = v,
                Track::Angle(b) => s.angles[b] = v,
                Track::Face => {}
            }
        }
        for (from, o) in &m.orders { if f >= *from { s.order = o.clone() } }
        for side in 0..2 {
            if s.offsets[calf(side)].is_some_and(|o| o[1] < -2.0) {
                let of = |i: &usize| self.elements[*i].bone;
                let (mine, rest): (Vec<usize>, Vec<usize>) = s.order.iter().partition(|i| of(i) == Some(calf(side)));
                let after = rest.iter().rposition(|i| of(i) == Some(TORSO)).map_or(0, |i| i + 1);
                s.order = [&rest[..after], &mine, &rest[after..]].concat();
            }
        }
        s.studio = m.face.as_ref().map(|(_, rate)| f * rate / 30.0);
        s
    }

    /// The state an outfit lets the body take.
    pub fn ruled(&self, st: &State, hold: &Hold) -> State {
        let mut out = st.clone();
        let saved = hold.rules.as_ref().map(|r| r.iter().filter_map(|(b, v)| Some((bone(b)?, *v))).collect::<Vec<(usize, [f64; 2])>>());
        let own: Vec<(usize, [f64; 2])> = if hold.special {
            LONG_RULES.iter().map(|(b, d)| (*b, [-d, *d])).chain([(TORSO, [-LONG_LEAN, LONG_LEAN])]).collect()
        } else if hold.skirt {
            let mut r = match saved {
                Some(r) => r,
                None => if hold.long { LONG_RULES } else { SKIRT_RULES }.iter().map(|(b, d)| (*b, [-d, *d])).collect(),
            };
            if hold.long && !r.iter().any(|(b, _)| *b == TORSO) { r.push((TORSO, [-LONG_LEAN, LONG_LEAN])) }
            r
        } else { saved.unwrap_or_default() };
        for (b, [lo, hi]) in self.rules.iter().chain(&own) { out.angles[*b] = norm_ang(out.angles[*b]).min(*hi).max(*lo) }
        if own.is_empty() { return out }
        if !hold.skirt && !hold.special { return self.on_floor(out, st) }
        let long = hold.long || hold.special;
        if long {
            for s in 0..2 {
                let b = upper(s);
                let w = ((way(s) * norm_ang(out.angles[b]) - HANG[1]) / (HANG[0] - HANG[1])).clamp(0.0, 1.0);
                out.angles[b] += way(s) * HANG_IN * w * w * (3.0 - 2.0 * w);
            }
        }
        let out = if long { self.swayed(out) } else { self.under_skirt(out, hold) };
        if long && !hold.special { self.on_floor(out, st) } else { out }
    }

    fn low_sole(&self, st: &State) -> f64 {
        let w = self.worlds(st);
        [8, 10].iter().map(|b| ap(&w[*b], [self.pivots[*b][0], SOLE_Y])[1]).fold(f64::NEG_INFINITY, f64::max)
    }

    fn on_floor(&self, mut st: State, posed: &State) -> State {
        let under = self.low_sole(&st) - self.low_sole(posed).max(self.low_sole(&self.rest));
        if under > 0.0 {
            let dip = LONG_DIP * (1.0 - (-under / LONG_DIP).exp());
            for b in [8, 10] { st.offsets[b].get_or_insert_default()[1] -= dip }
            st.root_move[1] += dip - under;
        }
        st
    }

    fn swayed(&self, mut st: State) -> State {
        let mut go = 0.0;
        for s in 0..2 {
            let (Some(t), Some(c)) = (st.offsets[thigh(s)], st.offsets[calf(s)]) else { continue };
            if -c[1] <= KNEE_LIFT { continue }
            let up = -(t[1] + c[1]);
            let less = KNEE_LIFT / up;
            let w = ((up - KNEE_LIFT) / SWAY_LIFT).min(1.0);
            for b in [thigh(s), calf(s)] { st.offsets[b] = st.offsets[b].map(|o| o.map(|v| v * less)) }
            go -= way(s) * w * w * (3.0 - 2.0 * w);
        }
        if go != 0.0 {
            for s in 0..2 { st.offsets[thigh(s)].get_or_insert_default()[0] -= go * SWAY }
            st.angles[TORSO] += go * SWAY_LEAN;
            st.root_move[0] += go * SWAY;
        }
        st
    }

    fn under_skirt(&self, mut st: State, hold: &Hold) -> State {
        for s in 0..2 {
            let (Some(t), Some(c)) = (st.offsets[thigh(s)], st.offsets[calf(s)]) else { continue };
            if -c[1] <= KNEE_LIFT { continue }
            let most = (SOLE_Y - SHOE_BELOW - hold.skirt_low).min(SKIRT_LIFT[1]).max(SKIRT_LIFT[0]);
            let up = -(t[1] + c[1]);
            if up > most { for b in [thigh(s), calf(s)] { st.offsets[b] = st.offsets[b].map(|o| o.map(|v| v * most / up)) } }
            let (mut leg, mut rest): (Vec<usize>, Vec<usize>) = st.order.iter().partition(|i| self.elements[**i].bone == Some(calf(s)));
            leg.sort_by_key(|i| self.elements[*i].role != Role::Pants); // the shoe over the leg
            let i = rest.iter().position(|i| *i == self.pelvis_part).unwrap_or(rest.len().saturating_sub(1));
            rest.splice(i..i, leg);
            st.order = rest;
        }
        st
    }

    /// Where the head, what turns with the face and what goes with the chest are put (the studio's canvas -> the lab's).
    pub fn places(&self, st: &State, w: &Worlds) -> [M; 3] {
        let yaw = (st.turn * if st.turn < 0.0 { FACE_TURN[0] } else { FACE_TURN[1] }).to_radians();
        let pitch = (st.pitch * if st.pitch > 0.0 { FACE_TURN[2] } else { FACE_TURN[3] }).to_radians();
        let [cx, cy, rx, ry] = FACE_S;
        let (u, v) = (((self.eyes[0] - cx) / rx).clamp(-1.0, 1.0), ((self.eyes[1] - cy) / ry).clamp(-1.0, 1.0));
        let along = |a: f64, b: f64, by: f64, r: f64| {
            let k = (1.0 - b * b).max(0.0).sqrt();
            if k <= 1e-6 { return 0.0 }
            let s = (a / k).clamp(-1.0, 1.0);
            let t = s.asin();
            r * k * ((t + by * t.cos()).sin() - s)
        };
        let moved = [st.turn * HEAD_PX, st.pitch * HEAD_PX];
        let put = |b: usize, x: f64, y: f64| mul(&mul(&w[b], &tr(x, y)), &self.xform);
        [put(HEAD, moved[0], moved[1]), put(HEAD, along(u, v, yaw, rx) + moved[0], along(v, u, pitch, ry) + moved[1]), put(TORSO, 0.0, 0.0)]
    }
}

pub fn nodes_or_none(markup: &str) -> Result<Nodes, String> { read(markup).ok_or_else(|| "a drawing's markup".to_string()) }
pub fn shared(d: &str) -> Result<D, String> { path(d).map(Arc::new).ok_or_else(|| "a path".to_string()) }
