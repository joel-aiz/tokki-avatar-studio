//! An outfit's pieces laid on the skeleton as they are worn: v2Placed, legPlaced and the fit of a top and a bottom
//! (topWarp, hipFit, tiesUp) in tools/pose_rig_lab/page.html. Done once, when the outfit is put on.
use super::rig::*;
use super::svg::*;
use serde::Deserialize;
use std::collections::HashMap;
use std::sync::{Arc, Mutex, OnceLock};

pub type Sides<T> = [Option<T>; 2];
#[derive(Deserialize, Clone)]
#[serde(bound(deserialize = "T: Deserialize<'de>"))]
pub(super) struct LR<T> { #[serde(rename = "L", default = "Option::default")] l: Option<T>, #[serde(rename = "R", default = "Option::default")] r: Option<T> }
impl<T> Default for LR<T> { fn default() -> Self { LR { l: None, r: None } } }
impl<T: Clone> LR<T> { pub fn both(&self) -> Sides<T> { [self.l.clone(), self.r.clone()] } }

#[derive(Deserialize, Clone, Default)]
pub(super) struct PaintJson { fill: Option<String>, #[serde(rename = "fill-opacity")] fill_opacity: Option<String>, opacity: Option<String> }
impl PaintJson {
    fn paint(&self) -> Result<Paint, String> {
        let n = |v: &Option<String>| match v { Some(s) => s.parse::<f64>().ok().filter(|v| (0.0..=1.0).contains(v)).map(Some).ok_or("an opacity".to_string()), None => Ok(None) };
        Ok(Paint { fill: self.fill.as_deref().map(Arc::from), fill_opacity: n(&self.fill_opacity)?, opacity: n(&self.opacity)?, ..Paint::default() })
    }
}
#[derive(Deserialize)]
pub(super) struct PieceJson {
    bone: String, d: String, #[serde(flatten)] paint: PaintJson,
    #[serde(default)] base: bool, part: Option<String>, #[serde(default, rename = "frontLine")] front_line: bool, #[serde(default, rename = "capPast")] cap_past: bool,
    #[serde(default)] seam: bool, #[serde(default)] outline: bool, #[serde(default)] band: bool, edge: Option<String>, side: Option<String>, #[serde(default)] near: bool,
}
#[derive(Clone)]
pub struct Piece { bone: usize, d: D, paint: Paint, tag: Tag, base: bool, shoulder: bool, front_line: bool, cap_past: bool, near: bool }
fn side_named(s: &Option<String>) -> Option<usize> { match s.as_deref() { Some("L") => Some(0), Some("R") => Some(1), _ => None } }
fn pieces(p: &[PieceJson]) -> Result<Vec<Piece>, String> {
    p.iter().map(|p| Ok(Piece {
        bone: BONES.iter().position(|b| *b == p.bone).ok_or("a piece's bone")?, d: shared(&p.d)?, paint: p.paint.paint()?,
        tag: Tag { seam: p.seam, band: p.band, outline: p.outline, edge: side_named(&p.edge), side: side_named(&p.side) },
        base: p.base, shoulder: p.part.as_deref() == Some("shoulder"), front_line: p.front_line, cap_past: p.cap_past, near: p.near,
    })).collect()
}

#[derive(Deserialize, Clone)]
pub struct Joints { pub shoulder: P, pub elbow: P, pub hand: P }
#[derive(Deserialize, Clone)]
struct Sleeve { middle: P, half: f64, #[serde(rename = "foreDir")] fore_dir: Option<f64>, narrowest: Option<f64>, #[serde(rename = "edgeLo")] lo: Option<[P; 3]>, #[serde(rename = "edgeHi")] hi: Option<[P; 3]>, paint: Option<PaintJson> }
#[derive(Deserialize, Clone)]
struct SeamLine { half: f64, #[serde(flatten)] paint: PaintJson }
#[derive(Deserialize, Clone)]
struct SeamJson { pit: P, out: P, low: Option<P>, line: Option<SeamLine> }
#[derive(Deserialize, Clone)]
struct Flare { corner: P, below: P, paint: PaintJson }
#[derive(Deserialize, Clone)]
struct SleeveHem { out: P, #[serde(rename = "in")] inn: P, paint: PaintJson }
#[derive(Deserialize, Default, Clone)]
pub(super) struct Fit { #[serde(default)] length: String, #[serde(default)] width: String, #[serde(default)] skirt: String }
#[derive(Deserialize)]
pub(super) struct TopJson {
    #[serde(rename = "hemSide")] hem_side: Option<P3>, #[serde(default, rename = "outlineStrips")] strips: Vec<String>, pub joints: LR<Joints>, #[serde(default)] sleeves: LR<Sleeve>,
    pieces: Vec<PieceJson>, #[serde(default)] creases: LR<[P; 2]>, #[serde(default)] seams: LR<SeamJson>, #[serde(default)] flare: LR<Flare>, #[serde(default, rename = "sleeveHem")] sleeve_hem: LR<SleeveHem>,
    #[serde(default)] fit: Fit, neck: Option<(String, String)>, belly: Option<String>,
}
type P3 = [f64; 3];
#[derive(Deserialize, Clone)]
struct Knee { lines: Vec<Line>, half: f64, paint: PaintJson }
#[derive(Deserialize)]
pub(super) struct LegsJson {
    #[serde(default)] hem: LR<f64>, crotch: Option<f64>, #[serde(default, rename = "pelvisRows")] rows: Vec<P3>, #[serde(default)] brief: Vec<P>, #[serde(default)] knees: LR<Knee>,
    pieces: Vec<PieceJson>, #[serde(rename = "stripeRows")] stripe_rows: Option<LR<Vec<(f64, Option<f64>, f64)>>>, #[serde(default)] skirt: bool, #[serde(default, rename = "noSkin")] no_skin: bool,
    /// the hips' width as chosen for it (hip_widths.json) and its legs' own range (item_rules.json)
    #[serde(default, rename = "hipMode")] hip_mode: String, #[serde(default)] rules: Option<HashMap<String, [f64; 2]>>, #[serde(default)] dress: bool,
}

#[derive(Deserialize, Clone, Copy)]
pub struct Line { pub u0: P, pub u1: P, pub f0: P, pub f1: P }
/// Where two halves of a limb meet: their edges, each in its own bone's space.
#[derive(Clone)]
pub struct Elbow { pub up: usize, pub down: usize, pub skin: f64, pub lines: Vec<Line>, pub knee: bool }

// ---------------------------------------------------------------- outlines cut fine
#[derive(Clone, Debug)]
pub struct Curve { pub at: usize, pub n: usize, pub ctrl: Vec<P>, pub p1: P, pub kept: bool }
#[derive(Clone, Debug, Default)]
pub struct Ring { pub pts: Vec<P>, pub curves: Vec<Curve> }
#[derive(Clone, Debug)]
pub struct Cut { pub paint: Paint, pub tag: Tag, pub rings: Vec<Ring> }

/// cutRingsNow: a path as rings of points, cut every `step` where it reaches below `top` (a curve above it in 8, or with
/// `curves` as fine).
pub fn cut_path(p: &Path, top: f64, step: f64, curves: bool) -> Cut {
    let mut rings: Vec<Ring> = Vec::new();
    let (mut at, mut start) = ([0.0; 2], [0.0; 2]);
    let count = |len: f64, low: f64, curve: bool| if low > top - 1.0 || (curve && curves) { (len / step).ceil().max(1.0) as usize } else if curve { 8 } else { 1 };
    for s in p.d.iter() {
        let s = s.map(&mut |q| ap(&p.m, q));
        let p0 = at;
        if let Seg::M(q) = s { rings.push(Ring { pts: vec![q], curves: vec![] }); (at, start) = (q, q); continue }
        let Some(ring) = rings.last_mut() else { continue };
        let mut line = |to: P, last: bool| {
            let n = count(hyp(p0, to), p0[1].max(to[1]), false);
            ring.pts.extend((1..=n - usize::from(!last)).map(|k| mix(p0, to, k as f64 / n as f64)));
        };
        match s {
            Seg::L(q) => { line(q, true); at = q }
            Seg::Z => { line(start, false); at = start }
            Seg::Q(c, p1) => {
                let k0 = ring.pts.len();
                let n = count(hyp(p0, c) + hyp(c, p1), p0[1].max(c[1]).max(p1[1]), true);
                ring.pts.extend((1..=n).map(|k| { let t = k as f64 / n as f64; std::array::from_fn(|k| (1.0 - t).powi(2) * p0[k] + 2.0 * (1.0 - t) * t * c[k] + t * t * p1[k]) }));
                ring.curves.push(Curve { at: k0, n, ctrl: vec![c], p1, kept: true });
                at = p1;
            }
            Seg::C(c1, c2, p1) => {
                let k0 = ring.pts.len();
                let n = count(hyp(p0, c1) + hyp(c1, c2) + hyp(c2, p1), p0[1].max(c1[1]).max(c2[1]).max(p1[1]), true);
                ring.pts.extend((1..=n).map(|k| { let t = k as f64 / n as f64; let u = 1.0 - t;
                    std::array::from_fn(|k| u.powi(3) * p0[k] + 3.0 * u * u * t * c1[k] + 3.0 * u * t * t * c2[k] + t.powi(3) * p1[k]) }));
                ring.curves.push(Curve { at: k0, n, ctrl: vec![c1, c2], p1, kept: true });
                at = p1;
            }
            Seg::M(_) => {}
        }
    }
    Cut { paint: p.paint.clone(), tag: p.tag, rings }
}

type Key = (u64, u64, bool);
/// An outfit's own paths, their fine cuts kept.
#[derive(Default)]
pub struct Markup { pub paths: Vec<Path>, cuts: Mutex<HashMap<Key, Arc<Vec<Cut>>>> }
impl Markup {
    pub fn of(paths: Vec<Path>) -> Markup { Markup { paths, cuts: Mutex::default() } }
    pub fn is_empty(&self) -> bool { self.paths.is_empty() }
    pub fn nodes(&self) -> Nodes { self.paths.iter().cloned().map(Node::Path).collect() }
    pub fn cut(&self, top: f64, step: f64, curves: bool) -> Arc<Vec<Cut>> {
        let key = (top.to_bits(), step.to_bits(), curves);
        let mut cuts = self.cuts.lock().unwrap_or_else(|e| e.into_inner());
        Arc::clone(cuts.entry(key).or_insert_with(|| Arc::new(self.paths.iter().map(|p| cut_path(p, top, step, curves)).collect())))
    }
    pub fn clear(&self) -> bool { self.paths.iter().any(|p| p.paint.clear()) }
}

pub const FINE: f64 = 0.1; // PELVIS_STEP
pub const ALL: f64 = -1e9;
pub type Rows = Vec<(i64, f64)>;

/// sideRows: how far from the middle the outline is on each side at each whole height.
pub fn side_rows<'a>(cx: f64, raws: impl IntoIterator<Item = &'a Markup>, inner: bool) -> [Rows; 2] {
    let mut out: [std::collections::BTreeMap<i64, f64>; 2] = Default::default();
    for m in raws {
        for [x, y] in m.cut(ALL, FINE, false).iter().flat_map(|c| &c.rings).flat_map(|r| &r.pts) {
            let (row, a) = (out[usize::from(*x >= cx)].entry((y + 0.5).floor() as i64), (x - cx).abs());
            row.and_modify(|v| *v = if inner { v.min(a) } else { v.max(a) }).or_insert(a);
        }
    }
    out.map(|m| m.into_iter().collect())
}
pub fn lowest(p: &[Seg]) -> f64 { points(p).iter().map(|q| q[1]).fold(f64::NEG_INFINITY, f64::max) }

fn round3(v: f64) -> f64 { (v * 1000.0).round() / 1000.0 }
fn warped(d: &D, f: &dyn Fn(P) -> P) -> D { Arc::new(d.iter().map(|s| s.map(&mut |p| f(p).map(round3))).collect()) }

// ---------------------------------------------------------------- the arms' skin
const SLEEVE_OVER: f64 = 0.3;
/// An arm's skin: the elbow, its axis, half its width, how far up the shoulder is, the hand's middle.
#[derive(Clone, Copy)]
pub struct Arm { pub elbow: P, pub d: P, pub half: f64, pub shoulder: f64, pub hand: P }
impl Arm {
    pub fn of(rig: &Rig, side: usize) -> Result<Arm, String> {
        let toward = [rig.pivots[fore(side)][0] - rig.pivots[upper(side)][0], 0.0];
        let Some(Node::Path(p)) = rig.elements[rig.skin_fore[side]].nodes.first() else { return Err("the kit's arm".into()) };
        let (mut segs, mut cur, mut start) = (Vec::new(), [0.0; 2], [0.0; 2]);
        for s in p.d.iter() {
            let (to, line) = match *s { Seg::M(q) => { cur = q; start = q; continue } Seg::L(q) => (q, true), Seg::Q(_, q) | Seg::C(_, _, q) => (q, false), Seg::Z => (start, true) };
            segs.push((cur, to, line));
            cur = to;
        }
        let mut lines: Vec<(P, P)> = segs.iter().filter(|s| s.2).map(|s| (s.0, s.1)).collect();
        lines.sort_by(|p, q| hyp(q.0, q.1).total_cmp(&hyp(p.0, p.1)));
        if lines.len() < 2 { return Err("the kit's arm".into()) }
        let unit = |(a, b): (P, P)| { let l = hyp(a, b); let u = [(b[0] - a[0]) / l, (b[1] - a[1]) / l]; if u[0] * toward[0] + u[1] * toward[1] < 0.0 { [-u[0], -u[1]] } else { u } };
        let (u0, u1) = (unit(lines[0]), unit(lines[1]));
        let dl = (u0[0] + u1[0]).hypot(u0[1] + u1[1]);
        let d = [(u0[0] + u1[0]) / dl, (u0[1] + u1[1]) / dl];
        let (across, along) = (|q: P| -q[0] * d[1] + q[1] * d[0], |q: P| q[0] * d[0] + q[1] * d[1]);
        let half = (across(lines[0].0) - across(lines[1].0)).abs() / 2.0;
        let mid = (across(lines[0].0) + across(lines[1].0)) / 2.0;
        let tip = segs.iter().map(|s| along(s.1)).fold(f64::NEG_INFINITY, f64::max);
        let end = segs.iter().filter(|s| along(s.1) > tip - 2.0 * half).map(|s| across(s.1)).fold((f64::MAX, f64::MIN), |(a, b), v| (a.min(v), b.max(v)));
        let t = tip - half.max((end.1 - end.0) / 2.0);
        let hand = [d[0] * t - d[1] * mid, d[1] * t + d[0] * mid];
        let (p, j) = (rig.pivots[fore(side)], rig.pivots[upper(side)]);
        let t = (p[0] - hand[0]) * d[0] + (p[1] - hand[1]) * d[1];
        let elbow = [hand[0] + d[0] * t, hand[1] + d[1] * t];
        Ok(Arm { elbow, d, half, shoulder: (elbow[0] - j[0]) * d[0] + (elbow[1] - j[1]) * d[1], hand })
    }
    /// armBand: the arm's band in its bone's space, `half` wide each way, from..to along it from the elbow.
    pub fn band(&self, half: f64, from: f64, to: f64) -> Vec<Seg> {
        let n = [-self.d[1] * half, self.d[0] * half];
        let q = |t: f64, s: f64| [self.elbow[0] + self.d[0] * t + n[0] * s, self.elbow[1] + self.d[1] * t + n[1] * s];
        poly(&[q(from, -1.0), q(to, -1.0), q(to, 1.0), q(from, 1.0)]).to_vec()
    }
}

// ---------------------------------------------------------------- a top on the arms and the body
const SKIN_BARE: f64 = 0.05;
const SKIN_CUFF: f64 = 4.0;
const SKIN_UNDER: f64 = 1.0;
const SLEEVE_OFF_ARM: f64 = 2.0;
const FLARE_UP: f64 = 8.0;
const FLARE_IN: f64 = 4.6;
const ALONG_ARM: f64 = 2.4;
const PAINT_OVER: f64 = 0.03;
const TORSO_HALF: f64 = 10.0;
const FIT_RIGID: f64 = 2.0;

pub struct Seam { pub pit: P, pub out: P, pub low: Option<P>, pub line: Option<(f64, Paint)> }

/// v2Placed's: each bone's drawing in its own space, and what the drawing of a frame reads of it.
#[derive(Default)]
pub struct Placed {
    pub bone: [Nodes; 11],
    pub base: [Nodes; 11],
    pub anchor: [Nodes; 11],
    pub line: [Nodes; 11],
    /// a paint runs along the arm: its halves are not met in one line at the elbow
    pub whole: [bool; 2],
    pub paint: [Paint; 2],
    pub elbow: Sides<Elbow>,
    pub seam: Sides<Seam>,
    pub sleeve_hem: Sides<([P; 2], Paint)>,
    pub flare: Sides<Path>,
    pub apart: bool,
    pub behind: f64,
    pub crease: Sides<[P; 2]>,
    /// an off-shoulder band's (the drawing -> the arm's bone)
    pub band: Sides<M>,
    pub strips: Option<(D, M)>,
    pub skin_from: Sides<f64>,
    pub skin_to: Sides<f64>,
}

fn dir(a: P, b: P) -> f64 { (b[1] - a[1]).atan2(b[0] - a[0]).to_degrees() }
fn wide(d: &[Seg]) -> f64 { let b = bounds(points(d)); b[2] - b[0] }
fn area(d: &[Seg]) -> f64 {
    rings(d).iter().map(|r| (0..r.len()).map(|i| { let (a, b) = (r[i], r[(i + 1) % r.len()]); a[0] * b[1] - b[0] * a[1] }).sum::<f64>() / 2.0).sum::<f64>().abs()
}

fn placed(rig: &Rig, arms: &[Arm; 2], item: &TopJson, pieces: &[Piece], warp: Option<&Warp>) -> Result<Placed, String> {
    let w = &rig.rest_w;
    let mut out = Placed::default();
    let mut place = [ID; 11];
    let mut cap = [ID; 11];
    let mut anchor: Sides<M> = [None; 2];
    let (joints, sleeves, back) = (item.joints.both(), item.sleeves.both(), inv(&w[TORSO]));
    let lin = |m: &M, a: P| [m[0] * a[0] + m[2] * a[1], m[1] * a[0] + m[3] * a[1]];
    for s in 0..2 {
        let j = joints[s].as_ref().ok_or("a top's joints")?;
        let (elbow, arm, sl) = (ap(&w[fore(s)], rig.pivots[fore(s)]), arms[s], sleeves[s].as_ref());
        let (middle, half) = sl.map_or((j.elbow, arm.half), |l| (l.middle, l.half));
        let across = ((arm.half + SLEEVE_OVER) / sl.and_then(|l| l.narrowest).filter(|n| *n != 0.0).unwrap_or(half)).max(1.0);
        let turn = |from: f64, to: f64, long: f64| mul(&tr(elbow[0], elbow[1]), &mul(&rot_at(to, [0.0; 2]), &mul(&[long, 0.0, 0.0, across, 0.0, 0.0], &mul(&rot_at(-from, [0.0; 2]), &tr(-middle[0], -middle[1])))));
        let long = hyp(rig.pivots[fore(s)], arm.hand) / hyp(j.elbow, j.hand);
        let own = sl.and_then(|l| l.fore_dir);
        let (up, down) = (dir([0.0; 2], lin(&w[upper(s)], arm.d)), dir([0.0; 2], lin(&w[fore(s)], arm.d)));
        let (from_up, from_down) = (own.unwrap_or(dir(j.shoulder, j.elbow)), own.unwrap_or(dir(j.elbow, j.hand)));
        place[upper(s)] = turn(from_up, up, 1.0);
        place[fore(s)] = turn(from_down, down, long);
        cap[upper(s)] = turn(from_up, up, long);
        cap[fore(s)] = turn(from_down, down, 1.0);
        let joint = dir(j.shoulder, j.elbow);
        if own.is_some_and(|o| (o - joint).abs() > SLEEVE_OFF_ARM) { anchor[s] = Some(turn(joint, up, 1.0)) }
        if let Some(l) = sl {
            if let Some(p) = &l.paint { out.whole[s] = true; out.paint[s] = Paint { fill: p.fill.as_deref().map(Arc::from), ..Paint::default() } }
            if let (Some(lo), Some(hi)) = (l.lo, l.hi) {
                let (mu, mf) = (mul(&inv(&w[upper(s)]), &place[upper(s)]), mul(&inv(&w[fore(s)]), &place[fore(s)]));
                out.elbow[s] = Some(Elbow { up: upper(s), down: fore(s), skin: arm.half, knee: false, lines: [lo, hi].iter().map(|e| Line { u0: ap(&mu, e[0]), u1: ap(&mu, e[1]), f0: ap(&mf, e[0]), f1: ap(&mf, e[2]) }).collect() });
            }
        }
    }
    let painted = |s: usize| sleeves[s].as_ref().is_some_and(|l| l.paint.is_some());
    for (s, j) in item.seams.both().into_iter().enumerate() {
        if let Some(j) = j { out.seam[s] = Some(Seam { pit: j.pit, out: j.out, low: j.low, line: match j.line { Some(l) => Some((l.half, l.paint.paint()?)), None => None } }) }
    }
    for (s, h) in item.sleeve_hem.both().into_iter().enumerate() {
        if let Some(h) = h { let m = mul(&inv(&w[upper(s)]), &place[upper(s)]); out.sleeve_hem[s] = Some(([ap(&m, h.out), ap(&m, h.inn)], Paint { fill: h.paint.paint()?.fill, ..Paint::default() })) }
    }
    for (s, f) in item.flare.both().into_iter().enumerate() {
        let Some(Flare { corner: c, below: b, paint }) = f else { continue };
        let k = FLARE_UP / (b[1] - c[1]);
        let (up, x) = ([c[0] + (c[0] - b[0]) * k, c[1] - FLARE_UP], c[0] - way(s) * FLARE_IN);
        out.flare[s] = Some(Path::new(poly(&[b, c, up, [x, up[1]], [x, b[1]]]), Paint { fill: paint.paint()?.fill, ..Paint::default() }));
    }
    let mut base_fill: [Option<Arc<str>>; 11] = Default::default();
    for p in pieces { if p.base { base_fill[p.bone] = p.paint.fill.clone() } }
    let sleeve = |b: usize| is_upper(b) || is_fore(b);
    let solid = |p: &Piece| p.paint.fill_opacity.is_none() && p.paint.opacity.is_none();
    for p in pieces {
        if !sleeve(p.bone) || p.base || p.shoulder || p.cap_past || !solid(p) { continue }
        let (k, m) = (&arms[side_of(p.bone)], mul(&inv(&w[p.bone]), &place[p.bone]));
        for r in rings(&p.d) {
            let t = r.iter().map(|q| { let q = ap(&m, *q); q[0] * k.d[0] + q[1] * k.d[1] }).fold((f64::MAX, f64::MIN), |(a, b), v| (a.min(v), b.max(v)));
            if t.1 - t.0 > ALONG_ARM * k.half { out.whole[side_of(p.bone)] = true }
        }
    }
    let plain: Vec<&Piece> = pieces.iter().filter(|p| p.bone == TORSO && solid(p) && !p.tag.outline).collect();
    let left = |p: &Piece| bounds(points(&p.d))[0];
    let side = plain.iter().copied().reduce(|a, b| if left(b) < left(a) { b } else { a });
    let over = plain.iter().skip(1).rfind(|p| area(&p.d) > 0.7 * area(&plain[0].d) && wide(&p.d) > 0.98 * wide(&plain[0].d)).copied().or(side);
    out.apart = pieces.iter().any(|p| p.base && over.is_none_or(|o| p.paint.fill != o.paint.fill));
    let forearm: Vec<&Piece> = pieces.iter().filter(|p| p.bone == fore(0) && solid(p) && !p.cap_past).collect();
    let cloth = forearm.iter().find(|p| p.base).map(|b| forearm.iter().rfind(|p| !p.base && area(&p.d) > 0.6 * area(&b.d)).unwrap_or(b));
    let light = cloth.and_then(|c| c.paint.fill.as_deref()).filter(|f| f.len() == 7 && f.is_ascii())
        .and_then(|f| [1, 3, 5].iter().map(|i| u8::from_str_radix(&f[*i..i + 2], 16).ok()).collect::<Option<Vec<_>>>()).and_then(|v| v.into_iter().max()).unwrap_or(255);
    out.behind = if light < 100 { 0.3 } else { 0.15 };
    out.crease = item.creases.both().map(|c| c.map(|c| c.map(|q| ap(&back, q))));
    let across: Vec<&Piece> = plain.iter().skip(1).filter(|p| wide(&p.d) > 0.8 * wide(&plain[0].d)).copied().collect();
    let striped = |p: &Piece| across.iter().any(|q| std::ptr::eq(*q, p)) && across.iter().filter(|q| q.paint.fill == p.paint.fill).count() > 1;
    let sleeves_paint: [bool; 2] = [painted(0), painted(1)];
    let mut has_paint = sleeves_paint;
    for p in pieces {
        let b = p.bone;
        let s = side_of(b);
        let d = match warp { Some(f) if b == TORSO => f.piece(&p.d), _ => p.d.clone() };
        let mut m = mul(&inv(&w[b]), if p.cap_past { &cap[b] } else { &place[b] });
        if sleeve(b) && !p.base && !p.tag.seam && !p.front_line && solid(p) && !out.whole[s] {
            let (k, a) = (&arms[s], arms[s].d[1].atan2(arms[s].d[0]).to_degrees());
            m = mul(&tr(k.elbow[0], k.elbow[1]), &mul(&rot_at(a, [0.0; 2]), &mul(&[1.0, 0.0, 0.0, 1.0 + PAINT_OVER / k.half, 0.0, 0.0], &mul(&rot_at(-a, [0.0; 2]), &mul(&tr(-k.elbow[0], -k.elbow[1]), &m)))));
        }
        if striped(p) { let k = 1.0 + PAINT_OVER / TORSO_HALF; m = mul(&[k, 0.0, 0.0, 1.0, rig.cx() * (1.0 - k), 0.0], &m) }
        let path = Path { d, m, paint: p.paint.clone(), tag: Tag { side: None, ..p.tag } };
        if p.tag.band { out.band[s] = Some(m) }
        let to = if p.front_line { &mut out.line[b] } else { &mut out.bone[b] };
        to.push(if p.cap_past { named(Name::Cap(b), vec![Node::Path(path.clone())]) } else { Node::Path(path.clone()) });
        if let Some(a) = anchor[s].filter(|_| is_upper(b)) {
            if (p.base || (p.shoulder && p.paint.fill == base_fill[b])) && !p.cap_past && solid(p) {
                out.anchor[b].push(Node::Path(Path { m: mul(&inv(&w[b]), &a), ..path.clone() }));
            }
        }
        if p.base {
            out.base[b].push(Node::Path(path));
            if !has_paint[s] { has_paint[s] = true; out.paint[s] = p.paint.clone() }
        }
    }
    if !item.strips.is_empty() {
        let mut all = Vec::new();
        for d in &item.strips { let d = shared(d)?; all.extend(match warp { Some(f) => f.piece(&d), None => d }.iter()) }
        out.strips = Some((Arc::new(all), back));
    }
    for s in 0..2 {
        let k = &arms[s];
        let along = |b: usize, d: &D| { let m = mul(&inv(&w[b]), &place[b]); points(d).into_iter().map(|q| { let q = ap(&m, q); (q[0] - k.elbow[0]) * k.d[0] + (q[1] - k.elbow[1]) * k.d[1] }).collect::<Vec<_>>() };
        let hem = pieces.iter().filter(|p| p.bone == upper(s)).flat_map(|p| along(upper(s), &p.d)).map(|v| -v).reduce(f64::min);
        out.skin_from[s] = match hem { None => Some(k.shoulder), Some(h) if h <= SKIN_BARE * k.shoulder => None, Some(h) => Some(k.shoulder.min(h + SKIN_UNDER)) };
        if out.skin_from[s].is_none() {
            if let Some(base) = pieces.iter().find(|p| p.base && p.bone == fore(s)) {
                let to = along(fore(s), &base.d).into_iter().fold(f64::MIN, f64::max) - SKIN_CUFF;
                out.skin_to[s] = (to > 4.0).then_some(to);
            }
        }
    }
    Ok(out)
}

// ---------------------------------------------------------------- the torso's hem band (v2HemPieces)
pub const HEM_BAND: f64 = 10.0;
const HEM_STEP: f64 = 0.5;
const HEM_EXT: f64 = 3.0;
const SEAM_EXT: f64 = 4.0;
const SEAM_RAMP: f64 = 3.0;
const SEAM_TOL: f64 = 0.3;
const PROFILE_STEP: f64 = 0.01;
const PROFILE_TOL: f64 = 0.005;
pub struct HemPieces { pub pieces: Vec<Cut>, pub hem: f64, pub ends: [P; 2], pub seams: [[P; 2]; 2], pub profiles: [Vec<P>; 2] }

pub fn simplify(pts: &[P], tol: f64) -> Vec<P> {
    if pts.len() < 3 { return pts.to_vec() }
    let (mut keep, mut todo) = (vec![false; pts.len()], vec![(0, pts.len() - 1)]);
    (keep[0], keep[pts.len() - 1]) = (true, true);
    while let Some((i, j)) = todo.pop() {
        if j - i < 2 { continue }
        let (a, b) = (pts[i], pts[j]);
        let d = [b[0] - a[0], b[1] - a[1]];
        let n = match d[0].hypot(d[1]) { 0.0 => 1.0, n => n };
        let (mut far, mut k) = (0.0, 0);
        for (q, p) in pts.iter().enumerate().take(j + 1).skip(i) { let off = ((p[0] - a[0]) * d[1] - (p[1] - a[1]) * d[0]).abs() / n; if off > far { (far, k) = (off, q) } }
        if far > tol { keep[k] = true; todo.extend([(i, k), (k, j)]) }
    }
    pts.iter().zip(keep).filter(|(_, k)| *k).map(|(p, _)| *p).collect()
}

impl HemPieces {
    fn of(cx: f64, top: f64, markup: &Markup) -> HemPieces {
        let mut pieces: Vec<Cut> = markup.cut(top, HEM_STEP, true).as_ref().clone();
        let below: Vec<P> = pieces.iter().flat_map(|c| &c.rings).flat_map(|r| &r.pts).copied().filter(|p| p[1] > top).collect();
        let hem = below.iter().map(|p| p[1]).fold(top + 1.0, f64::max);
        let line: Vec<P> = below.iter().copied().filter(|p| p[1] >= hem - 1.0).collect();
        let side = |s: f64| line.iter().copied().reduce(|p, q| if (q[0] - p[0]) * s > 0.0 { q } else { p });
        let ends = [side(-1.0).unwrap_or([cx - 1.0, hem]), side(1.0).unwrap_or([cx + 1.0, hem])];
        // (the outline's segments by the whole heights they cross: a side is read some 5,000 times)
        let edges = |pieces: &[Cut]| {
            let mut rows: HashMap<i64, Vec<(P, P)>> = HashMap::new();
            for c in pieces.iter().filter(|c| c.tag.edge.is_none()) { for r in &c.rings { for k in 0..r.pts.len() {
                let (a, b) = (r.pts[k], r.pts[(k + 1) % r.pts.len()]);
                if a[1] != b[1] { for y in a[1].min(b[1]).floor() as i64..=a[1].max(b[1]).floor() as i64 { rows.entry(y).or_default().push((a, b)) } }
            } } }
            rows
        };
        let edge_in = |rows: &HashMap<i64, Vec<(P, P)>>, y: f64, s: f64| {
            let near = [y.floor() as i64, y.ceil() as i64 - 1];
            let mut x: Option<f64> = None;
            for (i, row) in near.iter().enumerate() {
                if i == 1 && near[0] == near[1] { break }
                for (a, b) in rows.get(row).into_iter().flatten() {
                    if (a[1] - y) * (b[1] - y) > 0.0 { continue }
                    let xi = a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]);
                    if x.is_none_or(|x| (xi - x) * s > 0.0) { x = Some(xi) }
                }
            }
            x
        };
        let rows = edges(&pieces);
        let edge = |y: f64, s: f64| edge_in(&rows, y, s);
        let straight_up = |s: f64, c: P| {
            let mut up: Vec<P> = Vec::new();
            let mut y = c[1] - HEM_STEP;
            while y > c[1] - 200.0 { match edge(y, s) { Some(x) => up.push([x, y]), None => break } y -= HEM_STEP }
            let mut top = c;
            for (k, b) in up.iter().enumerate() {
                if k > 0 && top != up[k - 1] { continue }
                let at = |y: f64| c[0] + (b[0] - c[0]) * (y - c[1]) / (b[1] - c[1]);
                if up[..k].iter().all(|p| (p[0] - at(p[1])).abs() <= SEAM_TOL) { top = *b }
            }
            top
        };
        let seam_from = |s: f64, c: P, b: Option<P>| -> [P; 2] {
            let Some(b) = b.or_else(|| edge(top, s).map(|x| [x, top])) else { return [c, c] };
            let at = |y: f64| c[0] + (b[0] - c[0]) * (y - c[1]) / (b[1] - c[1]);
            let (mut up, mut y) = (top, top - HEM_STEP);
            while y > top - 200.0 { if edge(y, s).is_none_or(|x| (x - at(y)).abs() > SEAM_TOL) { break } up = y; y -= HEM_STEP }
            for r in pieces.iter().flat_map(|c| &c.rings) {
                for (k, p) in r.pts.iter().enumerate() {
                    if !(p[1] < top && s * (p[0] - at(p[1])) > SEAM_TOL) { continue }
                    let n = r.pts.len();
                    for q in [r.pts[(k + n - 1) % n], *p, r.pts[(k + 1) % n]] { if q[1] < top { up = up.max(q[1]) } }
                }
            }
            let x = edge(up, s).filter(|x| (x - at(up)).abs() <= SEAM_TOL).unwrap_or(at(up));
            [[x, up], c]
        };
        let profile_of = |[u, c]: [P; 2], s: f64| {
            let mut pts = vec![u];
            let mut y = u[1] + PROFILE_STEP;
            while y < c[1] { if let Some(x) = edge(y, s) { pts.push([x, y]) } y += PROFILE_STEP }
            pts.push(c);
            let coarse = simplify(&pts, SEAM_TOL);
            if coarse.len() == 2 { return coarse }
            let from = pts.iter().position(|p| *p == coarse[1]).unwrap_or(0);
            [vec![pts[0]], simplify(&pts[from..], PROFILE_TOL)].concat()
        };
        let (mut seams, mut profiles) = ([[[0.0; 2]; 2]; 2], [vec![], vec![]]);
        for i in 0..2 {
            let s = way(i);
            let mut seam = seam_from(s, ends[i], None);
            let mut profile = profile_of(seam, s);
            let turn = profile[1];
            if profile.len() > 2 && turn[1] > top + 1.0 {
                let up = seam_from(s, turn, Some(straight_up(s, turn)))[0];
                if up[1] < seam[0][1] { seam = [up, ends[i]]; profile = profile_of(seam, s) }
            }
            (seams[i], profiles[i]) = (seam, profile);
        }
        for r in pieces.iter_mut().flat_map(|c| &mut c.rings) {
            for k in (0..r.pts.len()).rev() {
                let (p, n) = (r.pts[k], r.pts[(k + 1) % r.pts.len()]);
                let y = seams[usize::from(p[0] >= cx)][0][1];
                if (p[1] - y) * (n[1] - y) >= 0.0 || (n[1] - p[1]).abs() < 1.0 || r.curves.iter().any(|c| k + 1 >= c.at && k + 1 < c.at + c.n) { continue }
                r.pts.insert(k + 1, [p[0] + (n[0] - p[0]) * (y - p[1]) / (n[1] - p[1]), y]);
                for c in &mut r.curves { if c.at > k { c.at += 1 } }
            }
        }
        let rows = edges(&pieces);
        for r in pieces.iter_mut().flat_map(|c| &mut c.rings) {
            let pushed: Vec<P> = r.pts.iter().map(|&[x, y]| {
                let i = usize::from(x >= cx);
                let (s, seam) = (way(i), seams[i]);
                let mut x1 = x;
                if y > seam[0][1] && edge_in(&rows, y, s).is_some_and(|e| (x - e).abs() < 0.3) { x1 += s * SEAM_EXT * ((y - seam[0][1]) / SEAM_RAMP).min(1.0) }
                [x1, if y >= hem - 1.0 { y + HEM_EXT } else { y }]
            }).collect();
            for c in &mut r.curves { c.kept = (c.at..c.at + c.n).all(|k| pushed.get(k) == r.pts.get(k)) }
            r.pts = pushed;
        }
        HemPieces { pieces, hem, ends, seams, profiles }
    }
}

/// a side's x at a height, off its profile
pub fn side_at(p: &[P], y: f64) -> f64 {
    let k = p.iter().position(|q| q[1] >= y).unwrap_or(p.len() - 1);
    let (a, b) = (p[k.saturating_sub(1)], p[k]);
    if b[1] > a[1] { a[0] + (b[0] - a[0]) * ((y - a[1]) / (b[1] - a[1])).clamp(0.0, 1.0) } else { b[0] }
}

const SMALL: f64 = 18.0;
fn small_drawings(markup: &Markup, low: f64) -> Vec<Option<P>> {
    let small = |b: &[f64; 4]| b[2] - b[0] <= SMALL && b[3] - b[1] <= SMALL && b[3] < low;
    let mut own: Vec<Option<[f64; 4]>> = markup.cut(1e9, HEM_STEP, false).iter().map(|c| Some(bounds(c.rings.iter().flat_map(|r| r.pts.iter().copied()))).filter(small)).collect();
    loop {
        let mut on = false;
        for i in 0..own.len() { for j in i + 1..own.len() {
            let (Some(a), Some(b)) = (own[i], own[j]) else { continue };
            if a[0] > b[2] || b[0] > a[2] || a[1] > b[3] || b[1] > a[3] { continue }
            let u = [a[0].min(b[0]), a[1].min(b[1]), a[2].max(b[2]), a[3].max(b[3])];
            if u != a || u != b { (own[i], own[j]) = (Some(u), Some(u)); on = true }
        } }
        if !on { break }
    }
    own.into_iter().map(|b| b.map(|b| [(b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0])).collect()
}

/// A top as worn.
pub struct Top {
    pub placed: Placed,
    /// the torso's drawing alone (its cuts kept)
    pub torso: Markup,
    pub hem: Option<HemPieces>,
    pub smalls: Vec<Option<P>>,
    pub neck: Option<(D, Option<D>)>,
    pub belly: Option<Nodes>,
    pub shoulder: [P; 2],
    pub reach: [Reach; 2],
    pub fitted: bool,
    pub skirt_out: bool,
    /// as high as the sides' hem may go: its middle still over the waist (hemFit)
    pub low: f64,
}

/// sideReach: how far a top's side is from the middle at a height below the armpit
pub struct Reach(Vec<P>);
impl Reach {
    fn of(cx: f64, pieces: &[Piece], y0: f64, sign: f64) -> Reach {
        let far = |p: &[P]| p.iter().map(|q| q[0]).fold(f64::MIN, f64::max);
        let body = pieces.iter().filter(|p| p.bone == TORSO).map(|p| points(&p.d).into_iter().map(|q| [(q[0] - cx) * sign, q[1]]).collect::<Vec<P>>())
            .filter(|p| p.iter().any(|q| q[1] > y0)).reduce(|a, b| if far(&b) > far(&a) { b } else { a }).unwrap_or_default();
        let most = far(&body);
        let mut side: Vec<P> = body.into_iter().filter(|q| q[0] > most * 0.6 && q[1] > y0 - 3.0).collect();
        side.sort_by(|a, b| a[1].total_cmp(&b[1]));
        Reach(side)
    }
    pub fn at(&self, y: f64) -> f64 {
        let s = &self.0;
        match s.iter().position(|q| q[1] >= y) {
            Some(i) if i > 0 => { let (a, b) = (s[i - 1], s[i]); if b[1] > a[1] { a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) } else { b[0] } }
            Some(_) => s[0][0],
            None => s.last().map_or(0.0, |q| q[0]),
        }
    }
}

// ---------------------------------------------------------------- the top fitted to the bottom (topWarp)
const TUCK_OVER: f64 = 1.0;
pub const WAIST_IN: f64 = 1.0;
const TOP_LENGTH: f64 = 183.43;
pub const HEM_FROM: f64 = 143.0;
struct Warp { cx: f64, y0: f64, from: f64, k: f64, even: f64, reach: Option<[Reach; 2]>, side: Option<(P, f64)>, auto: bool, hem: Option<P3> }
impl Warp {
    fn y(&self, y: f64) -> f64 { if y <= self.from { y } else { self.from + (y - self.from) * self.k } }
    fn at(&self, [x0, y]: P) -> P {
        let y2 = self.y(y);
        let x = match &self.reach {
            Some(r) if y > self.y0 => { let w = &r[usize::from(x0 >= self.cx)]; self.cx + (x0 - self.cx) * w.at(self.y0 + (y2 - self.y0) / self.even) / w.at(y) }
            _ => x0,
        };
        let Some((side, low)) = self.side.filter(|s| s.1 > self.y0) else { return [x, y2] };
        let flare = if self.auto { HEM_FROM } else { self.y0 };
        let u = ((y2 - flare) / (low - flare)).clamp(0.0, 1.0);
        let e = if self.auto { u } else { u * u * (3.0 - 2.0 * u) };
        [self.cx + (x - self.cx) * (1.0 + (side[usize::from(x >= self.cx)] - 1.0) * e), y2]
    }
    /// torsoD: a piece warped, a small one only moved
    fn piece(&self, d: &D) -> D {
        let b = bounds(points(d));
        if !b[0].is_finite() || b[2] - b[0] > FIT_RIGID || b[3] - b[1] > FIT_RIGID { return warped(d, &|p| self.at(p)) }
        let c = [(b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0];
        let m = self.at(c);
        warped(d, &|p| [p[0] + m[0] - c[0], p[1] + m[1] - c[1]])
    }
    fn of(rig: &Rig, top: &TopJson, pieces: &[Piece], legs: Option<&Leg>) -> Result<Option<Warp>, String> {
        let (fit, cx) = (&top.fit, rig.cx());
        let auto = fit.width.is_empty() && legs.is_some();
        if fit.width.is_empty() && fit.length.is_empty() && !auto { return Ok(None) }
        let skirt = legs.filter(|l| l.skirt).map(|l| l.skirt_rows());
        let rows: Vec<P3> = match (&skirt, legs) { (Some(r), _) => if fit.skirt == "out" { r.1.clone() } else { vec![] }, (None, Some(l)) => l.rows.clone(), _ => vec![] };
        let crotch = legs.map_or(f64::INFINITY, |l| l.crotch);
        let waist = rows.first().map(|r| r[0]);
        let j = top.joints.both();
        let y0 = j.iter().flatten().map(|j| j.shoulder[1]).fold(f64::MIN, f64::max);
        let low = pieces.iter().filter(|p| p.bone == TORSO).map(|p| lowest(&p.d)).fold(f64::MIN, f64::max);
        let tuck = waist.filter(|_| fit.length == "tuck");
        let mut w = Warp { cx, y0, from: y0, k: 1.0, even: 0.0, reach: None, side: None, auto, hem: None };
        if let Some(waist) = tuck { if low > y0 + 1.0 && waist + TUCK_OVER > y0 + 1.0 { w.k = (waist + TUCK_OVER - y0) / (low - y0) } }
        if fit.length == "normal" && low > TOP_LENGTH + 0.5 {
            let all: Vec<[f64; 4]> = pieces.iter().filter(|p| p.bone == TORSO).map(|p| bounds(points(&p.d))).collect();
            let (wide, high) = (all.iter().map(|b| b[2] - b[0]).fold(f64::MIN, f64::max), all.iter().map(|b| b[1]).fold(f64::MAX, f64::min));
            w.from = all.iter().filter(|b| b[0] < cx && b[2] > cx && b[2] - b[0] < wide * 0.6 && b[1] < high + 3.0 && b[3] < TOP_LENGTH - 10.0).map(|b| b[3]).fold(y0, f64::max);
            w.k = (TOP_LENGTH - w.from) / (low - w.from);
        }
        if w.from > y0 { w.even = (TOP_LENGTH - y0) / (low - y0); w.reach = Some([Reach::of(cx, pieces, y0, -1.0), Reach::of(cx, pieces, y0, 1.0)]) }
        let hem = top.hem_side.map(|h| [w.y(h[0]), h[1], h[2]]);
        if let (true, Some(h), Some(waist)) = (fit.width == "bottom" || auto, hem, waist) {
            let y = if tuck.is_some() { h[0].max(waist) } else { h[0] };
            if y >= waist && y < crotch {
                // (past the last row: as the page's index of none)
                let i = rows.iter().position(|r| r[0] >= y).unwrap_or(0).max(1);
                let a = rows[(i - 1).min(rows.len() - 1)];
                let b = rows.get(i).copied().unwrap_or(a);
                let t = if b[0] > a[0] { ((y - a[0]) / (b[0] - a[0])).clamp(0.0, 1.0) } else { 0.0 };
                let (x0, x1) = (a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t);
                if cx - h[1] > 1e-6 && h[2] - cx > 1e-6 {
                    let s = [(cx - x0) / (cx - h[1]), (x1 - cx) / (h[2] - cx)];
                    w.side = Some((if auto { s.map(|v| ((1.0 + v) / 2.0).max(1.0)) } else { s }, h[0]));
                }
            }
        }
        if let (Some(r), true, Some(h)) = (&skirt, rows.is_empty(), hem) {
            if let Some(at) = r.1.iter().find(|q| q[0] >= r.1[0][0] + WAIST_IN).filter(|at| h[0] > at[0]) {
                let s = [((cx - at[1]) / Reach::of(cx, pieces, y0, -1.0).at(at[0])).min(1.0), ((at[2] - cx) / Reach::of(cx, pieces, y0, 1.0).at(at[0])).min(1.0)];
                w.side = (s != [1.0, 1.0]).then_some((s, at[0]));
            }
        }
        if w.k == 1.0 && w.side.is_none() { return Ok(None) }
        w.hem = hem;
        if w.side.is_some() { w.hem = hem.zip(top.hem_side).map(|(h, h0)| [h[0], w.at([h[1], h0[0]])[0], w.at([h[2], h0[0]])[0]]) }
        Ok(Some(w))
    }
}

/// tiesUp: a tie over a skirt's waist drawn shorter
fn ties_up(cx: f64, pieces: &mut [Piece], skirt: &Leg) {
    let hem = pieces.iter().filter(|p| p.bone == TORSO).map(|p| lowest(&p.d)).fold(f64::MIN, f64::max);
    let mut top = f64::INFINITY;
    for r in skirt.skirt_raw.cut(ALL, FINE, false).iter().flat_map(|c| &c.rings) { for (i, a) in r.pts.iter().enumerate() {
        let b = r.pts[(i + 1) % r.pts.len()];
        for x in [cx - 2.0, cx, cx + 2.0] { if (a[0] - x) * (b[0] - x) <= 0.0 && a[0] != b[0] { top = top.min(a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])) } }
    } }
    let end = top - 2.0;
    for p in pieces.iter_mut().filter(|p| p.bone == TORSO) {
        let [x0, y0, x1, y1] = bounds(points(&p.d));
        let (a, b, less) = (y0 + 5.0, y1 - 4.0, y1 - end);
        if x0 > cx || x1 < cx || x1 - x0 > 8.0 || y1 - y0 < 20.0 || y1 > hem - 1.0 || less <= 0.0 || b - less <= a { continue }
        p.d = warped(&p.d, &|[x, y]| [x, if y <= a { y } else if y >= b { y - less } else { a + (y - a) * (b - less - a) / (b - a) }]);
    }
}

// ---------------------------------------------------------------- a bottom, or the skin legs (legPlaced)
const WAIST_LOW: f64 = 178.4;
const WAIST_EASE: f64 = 8.0;
pub const SKIRT_FIT: f64 = 200.0;

pub struct LegFit { pub y: f64, pub k: P }
#[derive(Default)]
pub struct Leg {
    pub bone: [Markup; 11],
    pub near: [Markup; 11],
    pub seam: [Markup; 11],
    pub raw: [Markup; 11],
    pub raw_seam: [Markup; 11],
    pub raw_base: [Markup; 11],
    pub pat: [Markup; 11],
    pub rest: [M; 11],
    pub skirt: bool,
    pub no_skin: bool,
    pub dress: bool,
    pub rows: Vec<P3>,
    pub pelvis_raw: Markup,
    pub pelvis_base: Markup,
    pub pelvis_pat: Markup,
    pub crotch: f64,
    pub brief: Vec<P>,
    /// down each leg every half px: a height, the leg's inside there (none above the crotch), its outside
    pub stripes: Option<[Vec<(f64, Option<f64>, f64)>; 2]>,
    pub skirt_raw: Markup,
    pub skirt_hem: f64,
    pub skirt_top: f64,
    pub hem: Sides<f64>,
    pub knee_y: Sides<f64>,
    pub knee_span: Sides<P3>,
    pub knee: Sides<(Elbow, Paint)>,
    pub fit: Option<LegFit>,
    pub hip_mode: String,
    pub rules: Option<HashMap<String, [f64; 2]>>,
    /// with a bottom that is no skirt: its outside and inside, the skin's outside, the knees
    pub sides: Option<SideRows>,
    /// the skin under it
    pub bare: bool,
    rows_of_skirt: OnceLock<([Rows; 2], Vec<P3>)>,
    of_leg: [OnceLock<[Rows; 2]>; 2],
    cx: f64,
    bands: OnceLock<Vec<[f64; 4]>>,
    down: OnceLock<usize>,
}
#[derive(Clone)]
pub struct SideRows { pub out: [Rows; 2], pub inn: [Rows; 2], pub skin: [Rows; 2], pub knee: P }

impl Leg {
    pub(super) fn of(rig: &Rig, item: &LegsJson) -> Result<Leg, String> {
        let mut ps = pieces(&item.pieces)?;
        let crotch = item.crotch;
        let top = ps.iter().filter(|p| p.bone == PELVIS).map(|p| bounds(points(&p.d))[1]).fold(f64::INFINITY, f64::min);
        let up = top - WAIST_LOW;
        if !item.skirt && crotch.is_some() && top.is_finite() && up >= 0.5 {
            for p in &mut ps { p.d = warped(&p.d, &|[x, y]| [x, y - up * (1.0 - (y - top) / WAIST_EASE).max(0.0)]) }
        }
        let rest: [M; 11] = std::array::from_fn(|b| inv(&rig.rest_w[b]));
        let mut l = Leg { rest, skirt: item.skirt, no_skin: item.no_skin, dress: item.dress, rows: item.rows.clone(), crotch: crotch.unwrap_or(0.0), brief: item.brief.clone(), hem: item.hem.both(),
                          hip_mode: item.hip_mode.clone(), rules: item.rules.clone(), cx: rig.cx(), ..Leg::default() };
        for p in &ps {
            let b = p.bone;
            let raw = Path { tag: Tag { side: p.tag.side, ..Tag::default() }, ..Path::new(p.d.clone(), p.paint.clone()) };
            let on = Path { m: rest[b], ..raw.clone() };
            (if p.near { &mut l.near } else if p.tag.seam { &mut l.seam } else { &mut l.bone })[b].paths.push(on);
            if crotch.is_some() && (is_thigh(b) || is_calf(b)) && !p.near {
                if p.tag.seam { l.raw_seam[b].paths.push(raw.clone()) } else {
                    l.raw[b].paths.push(raw.clone());
                    if item.stripe_rows.is_some() { (if p.base { &mut l.raw_base } else { &mut l.pat })[b].paths.push(raw.clone()) }
                }
            }
            if b == PELVIS && crotch.is_some() && !item.skirt {
                l.pelvis_raw.paths.push(raw.clone());
                if item.stripe_rows.is_some() { (if p.base { &mut l.pelvis_base } else { &mut l.pelvis_pat }).paths.push(raw.clone()) }
            }
            if item.skirt { l.skirt_raw.paths.push(raw) }
        }
        if !item.skirt { l.stripes = item.stripe_rows.as_ref().map(|r| r.both().map(Option::unwrap_or_default)) }
        if item.skirt { l.skirt_hem = ps.iter().map(|p| lowest(&p.d)).fold(f64::MIN, f64::max); l.skirt_top = l.crotch - 4.0 }
        for (s, k) in item.knees.both().into_iter().enumerate() {
            let Some(k) = k else { continue };
            if k.lines.len() != 2 { return Err("a leg's knee".into()) }
            l.knee_y[s] = Some(k.lines[0].u0[1]);
            l.knee_span[s] = Some([k.lines[0].u0[0], k.lines[1].u0[0], k.lines[0].u0[1]]);
            let (t, c) = (rest[thigh(s)], rest[calf(s)]);
            let lines = k.lines.iter().map(|e| Line { u0: ap(&t, e.u0), u1: ap(&t, e.u1), f0: ap(&c, e.f0), f1: ap(&c, e.f1) }).collect();
            l.knee[s] = Some((Elbow { up: thigh(s), down: calf(s), skin: k.half, lines, knee: true }, k.paint.paint()?));
        }
        Ok(l)
    }
    pub fn skirt_rows(&self) -> &([Rows; 2], Vec<P3>) {
        self.rows_of_skirt.get_or_init(|| {
            let sides = side_rows(self.cx, [&self.skirt_raw], false);
            let right: HashMap<i64, f64> = sides[1].iter().copied().collect();
            let rows = sides[0].iter().filter(|(y, _)| *y as f64 <= SKIRT_FIT).filter_map(|(y, x)| Some([*y as f64, self.cx - x, self.cx + right.get(y)?])).collect();
            (sides, rows)
        })
    }
    pub fn cx(&self) -> f64 { self.cx }
    /// a leg's outside and inside, thigh and calf together (sockRing)
    pub fn leg_rows(&self, s: usize) -> &[Rows; 2] {
        self.of_leg[s].get_or_init(|| {
            let of = |inner| std::mem::take(&mut side_rows(self.cx, [&self.raw[thigh(s)], &self.raw[calf(s)]], inner)[s]);
            [of(false), of(true)]
        })
    }
    fn spans(&self) -> Vec<[f64; 4]> { self.pelvis_pat.cut(ALL, 1.0, false).iter().flat_map(|c| &c.rings).map(|r| bounds(r.pts.iter().copied())).collect() }
    /// a ring of the pattern in one of the bands across both sides of the hips
    pub fn across_band(&self, b: &[f64; 4]) -> bool {
        let cx = self.cx;
        let bands = self.bands.get_or_init(|| self.spans().into_iter().filter(|b| b[0] < cx - 8.0 && b[2] > cx + 8.0 && b[2] - b[0] > 3.0 * (b[3] - b[1]) && b[3] < self.crotch).collect());
        b[2] - b[0] > 1.5 * (b[3] - b[1]) && bands.iter().any(|k| b[1] > k[1] - 0.5 && b[3] < k[3] + 0.5)
    }
    /// how many stripes run down each side of the hips (the fewer of the two)
    pub fn stripes_down(&self) -> usize {
        *self.down.get_or_init(|| {
            let all: Vec<[f64; 4]> = self.spans().into_iter().filter(|b| b[3] - b[1] > 9.0 && b[3] - b[1] > 1.5 * (b[2] - b[0]) && b[1] < self.crotch - 11.5).collect();
            let left = all.iter().filter(|b| b[0] + b[2] < 2.0 * self.cx).count();
            left.min(all.len() - left)
        })
    }
    pub fn pat_clear(&self) -> bool { self.pat[thigh(0)].clear() || self.pat[thigh(1)].clear() }
}

fn hip_fit(cx: f64, hem: Option<P3>, rows: &[P3], crotch: f64) -> Option<LegFit> {
    let hem = hem?;
    if rows.is_empty() || hem[0] <= rows[0][0] || hem[0] >= crotch { return None }
    let i = rows.iter().position(|r| r[0] >= hem[0])?;
    let (a, b) = (rows[i.saturating_sub(1)], rows[i]);
    let t = if b[0] > a[0] { (hem[0] - a[0]) / (b[0] - a[0]) } else { 0.0 };
    let (x0, x1) = (a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t);
    let k = [((cx - hem[1]) / (cx - x0)).min(1.0), ((hem[2] - cx) / (x1 - cx)).min(1.0)];
    (k[0] < 1.0 || k[1] < 1.0).then_some(LegFit { y: hem[0], k })
}

/// The body's own skin torso and shoulders.
pub(super) fn body_skin(rig: &Rig, arms: &[Arm; 2], item: &TopJson) -> Result<Placed, String> { placed(rig, arms, item, &pieces(&item.pieces)?, None) }

/// A top put on over a bottom (which is fitted to it in turn).
pub(super) fn put_on(rig: &Rig, arms: &[Arm; 2], top: &TopJson, legs: Option<&mut Leg>) -> Result<Top, String> {
    let cx = rig.cx();
    let own = pieces(&top.pieces)?;
    let out = top.fit.skirt == "out";
    let bottom = legs.as_deref();
    let warp = Warp::of(rig, top, &own, bottom)?;
    let mut worn = own.clone();
    if let Some(b) = bottom.filter(|b| b.skirt && !out) { ties_up(cx, &mut worn, b) }
    let placed = placed(rig, arms, top, &worn, warp.as_ref())?;
    if let Some(b) = legs {
        if b.hip_mode == "match" || top.fit.width.is_empty() {
            let hem = warp.as_ref().and_then(|w| w.hem).or(top.hem_side);
            b.fit = if !b.skirt { hip_fit(cx, hem, &b.rows, b.crotch) } else if out { hip_fit(cx, hem, &b.skirt_rows().1, SKIRT_FIT) } else { None };
        }
    }
    let paths: Vec<Path> = placed.bone[TORSO].iter().filter_map(|n| match n { Node::Path(p) => Some(p.clone()), _ => None }).collect();
    let torso = Markup::of(paths);
    let hem = (!torso.is_empty()).then(|| HemPieces::of(cx, rig.pivots[TORSO][1] - HEM_BAND, &torso));
    let mut low = f64::MIN;
    for r in torso.cut(1e9, HEM_STEP, false).iter().flat_map(|c| &c.rings) { for (i, a) in r.pts.iter().enumerate() {
        let b = r.pts[(i + 1) % r.pts.len()];
        if (a[0] - cx) * (b[0] - cx) <= 0.0 && a[0] != b[0] { low = low.max(a[1] + (b[1] - a[1]) * (cx - a[0]) / (b[0] - a[0])) }
    } }
    let shoulder = top.joints.both().map(|j| j.map_or([0.0; 2], |j| j.shoulder));
    let neck = match &top.neck { Some((hole, skin)) => Some((shared(hole)?, if skin.is_empty() { None } else { Some(shared(skin)?) })), None => None };
    Ok(Top {
        smalls: hem.as_ref().map_or(vec![], |h| small_drawings(&torso, h.hem - super::bend::SIT_KEEP)),
        reach: std::array::from_fn(|s| Reach::of(cx, &own, shoulder[s][1], way(s))),
        belly: match &top.belly { Some(b) => Some(nodes_or_none(b)?), None => None },
        placed, torso, hem, neck, shoulder, fitted: top.fit.width.is_empty(), skirt_out: out, low,
    })
}
