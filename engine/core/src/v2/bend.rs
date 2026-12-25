//! How a point of the clothes goes as the skeleton is posed: pelvisMove, hipFill, stripeMove, v2Torso, hemFit, skirtShape
//! and sockRing in tools/pose_rig_lab/page.html, by the same names and numbers (their reasons are written there).
use super::item::*;
use super::rig::*;
use super::svg::*;
use std::collections::HashMap;

const BRIEF_MID: f64 = 6.0;
const BRIEF_BAND: f64 = 10.0;
const KNEE_BOTH: P = [25.0, 45.0];
const KNEE_FOLD: P = [100.0, 130.0];
const KNEE_SLANT: f64 = 0.0135;
const SKIN_SLANT: f64 = 0.0167;
const KNEE_SOFT: f64 = 0.75;
const KNEE_TURN: f64 = 20.0;
const KNEE_NEAR: f64 = 1.0;
const FOLD_IN: f64 = 6.0;
const FOLD_HEM: f64 = 5.0;
pub const PELVIS_BAND: f64 = 16.0;
const THIGH_BAND: f64 = 12.0;
const PELVIS_MID: f64 = 10.0;
const KNEE_BAND: f64 = 14.0;
const LIFT_TURN: f64 = 0.2;
const KNEE_HIGH: f64 = 12.0;
pub const THIGH_IN: P = [12.0, 18.0];
const SHORTS_KEEP: f64 = 0.35;
const SHORTS_HALF: f64 = 9.0;
const HIP_TURN: P = [15.0, 45.0];
const SIDE_TURN: P = [3.0, 12.0];
const SIDE_ROUND: usize = 9;
const INNER_ROUND: usize = 12;
const SIDE_STEP: f64 = 0.45;
const HEM_OFF: f64 = 0.4;
const HIP_SMOOTH: usize = 5;

pub fn hip_turn(w: &Worlds, s: usize) -> f64 {
    let m = mul(&inv(&w[PELVIS]), &w[thigh(s)]);
    m[1].abs() / m[0].hypot(m[1])
}
/// how far a knee is lifted over the thigh's end
pub fn lift_of(rig: &Rig, w: &Worlds, l: &Leg, s: usize) -> f64 {
    let (c, t) = (calf(s), thigh(s));
    let now = ap(&inv(&mul(&w[t], &l.rest[t])), ap(&w[c], rig.pivots[c]));
    let lift = ap(&inv(&l.rest[c]), rig.pivots[c])[1] - now[1];
    let low = l.sides.as_ref().is_some_and(|r| r.out[s].last().is_some_and(|q| q.0 as f64 > r.knee[s])) && lift < KNEE_HIGH;
    if low || hip_turn(w, s) >= LIFT_TURN { lift.min(KNEE_LIFT) } else { lift }
}
pub fn thigh_in(rig: &Rig, w: &Worlds, skin: &Leg, s: usize) -> f64 {
    let lift = lift_of(rig, w, skin, s);
    let long = || skin.sides.as_ref().is_some_and(|r| r.out[s].last().is_some_and(|q| q.0 as f64 > r.knee[s]));
    let t = if lift <= THIGH_IN[0] { 0.0 } else if long() { 1.0 } else { ((lift - THIGH_IN[0]) / (THIGH_IN[1] - THIGH_IN[0])).min(1.0) };
    1.0 - 0.8 * t * t * (3.0 - 2.0 * t)
}

/// What a point of a bottom is drawn by: (where it was, its side, on the calf, in a band across the hips) -> where it is.
pub trait Go { fn go(&self, q: P, side: Option<usize>, calf: Option<bool>) -> P; }

struct Bent { k: P, turn: f64, slide: P }
struct Hip { d: f64, y0: f64, n: usize, x: Vec<f64>, inward: Vec<f64>, go: Vec<P>, inn: Vec<f64>, go_in: Vec<P> }
pub struct PelvisMove<'a> {
    l: &'a Leg, cx: f64, p: M, t: [M; 2], c: [M; 2], knee: Sides<f64>, bent: Sides<Bent>, pub corner: P, pub folded: P, pressed: bool, clear: bool,
    hips: Sides<Hip>,
    /// every point of it moves, not only by the crotch
    pub all: bool,
}

struct Cross { w: f64, k: f64, q: f64, p: f64 }

impl<'a> PelvisMove<'a> {
    pub fn of(rig: &Rig, w: &Worlds, l: &'a Leg, pressed: bool) -> PelvisMove<'a> {
        let a = |b: usize| mul(&w[b], &l.rest[b]);
        let (p, t, c) = (a(PELVIS), [a(thigh(0)), a(thigh(1))], [a(calf(0)), a(calf(1))]);
        let (mut knee, mut bent) = ([None; 2], [None, None]);
        for s in 0..2 {
            knee[s] = l.knee_y[s].or(l.sides.as_ref().map(|r| r.knee[s]));
            if knee[s].is_none() || lift_of(rig, w, l, s) > KNEE_LIFT { continue }
            let (k, r) = (ap(&inv(&l.rest[calf(s)]), rig.pivots[calf(s)]), mul(&inv(&t[s]), &c[s]));
            let to = ap(&r, k);
            bent[s] = Some(Bent { k, turn: r[1].atan2(r[0]), slide: [to[0] - k[0], to[1] - k[1]] });
        }
        let out = |s: usize| { let m = mul(&inv(&p), &t[s]); -way(s) * m[1].atan2(m[0]).to_degrees() };
        let bend = |s: usize| bent[s].as_ref().map_or(0.0, |b: &Bent| b.turn.abs().to_degrees());
        let both = ease((out(0).min(out(1)).min(bend(0)).min(bend(1)) - KNEE_BOTH[0]) / (KNEE_BOTH[1] - KNEE_BOTH[0]));
        let folded = [0, 1].map(|s| ease((bend(s) - KNEE_FOLD[0]) / (KNEE_FOLD[1] - KNEE_FOLD[0])));
        let corner = folded.map(|f: f64| (both * KNEE_SOFT).max(f));
        let turn = [0, 1].map(|s| if lift_of(rig, w, l, s) > KNEE_LIFT { 0.0 } else { out(s) });
        let mut m = PelvisMove { l, cx: rig.cx(), p, t, c, knee, bent, corner, folded, pressed, clear: l.pat_clear(), hips: [None, None], all: false };
        if l.sides.is_some() {
            m.hips = [m.hip(0, turn[0]), m.hip(1, turn[1])];
            m.all = m.hips.iter().any(Option::is_some);
        }
        m
    }

    fn brief(&self, x: f64) -> f64 {
        let b = &self.l.brief;
        if x <= b[0][0] { return b[0][1] }
        b.windows(2).find(|w| x <= w[1][0]).map_or(b[b.len() - 1][1], |w| w[0][1] + (w[1][1] - w[0][1]) * (x - w[0][0]) / if w[1][0] == w[0][0] { 1.0 } else { w[1][0] - w[0][0] })
    }
    fn narrow(&self, q: P) -> P {
        let Some(fit) = self.l.fit.as_ref().filter(|_| q[1] < self.l.crotch) else { return q };
        let k = fit.k[usize::from(q[0] >= self.cx)];
        if k >= 1.0 { return q }
        let g = if q[1] <= fit.y { k } else { 1.0 + (k - 1.0) * (1.0 - ease((q[1] - fit.y) / (self.l.crotch - fit.y))) };
        [self.cx + (q[0] - self.cx) * g, q[1]]
    }

    fn turned(&self, j: &Bent, u: f64, v: f64, d: f64, cut: f64, deep: f64) -> P {
        let (th, h, inside, w) = (j.turn, KNEE_BAND / 2.0, u * j.turn < 0.0, u.abs());
        let s = if inside { -deep.min(w * (th.abs().min(3.0) / 2.0).tan()) } else { 0.0 };
        let at = |a: f64, x: f64, y: f64| [j.k[0] + x * a.cos() - y * a.sin(), j.k[1] + x * a.sin() + y * a.cos()];
        let t = ease((v + d) / (2.0 * d));
        let go = |p: P| [p[0] + j.slide[0] * t, p[1] + j.slide[1] * t];
        if !inside && v.abs() < h { return go(at(th * (v + h) / (2.0 * h), u, 0.0)) }
        if !inside { return go(if v < 0.0 { at(0.0, u, -d + (v + d) / (d - h) * d) } else { at(th, u, d - (d - v) / (d - h) * d) }) }
        let (a, b, n) = (at(0.0, u, s), at(th, u, -s), (v - cut).max(-KNEE_NEAR).min(KNEE_NEAR));
        let m = (n / KNEE_NEAR + 1.0) / 2.0;
        let c = [a[0] + (b[0] - a[0]) * m - n * (th / 2.0).sin(), a[1] + (b[1] - a[1]) * m + n * (th / 2.0).cos()];
        let o = if v < cut { -1.0 } else { 1.0 };
        let f = ((v - cut).abs() - KNEE_NEAR) / (d - o * cut - KNEE_NEAR);
        if f <= 0.0 { return go(c) }
        go(mix(c, at(if o < 0.0 { 0.0 } else { th }, u, o * d), f))
    }
    fn cross(&self, j: &Bent, u: f64, v: f64) -> Cross {
        let slant = if self.l.bare { SKIN_SLANT } else { KNEE_SLANT };
        let (n, c) = j.turn.abs().min(3.0).sin_cos();
        let w = u.abs() / (1.0 - slant * v);
        let k = slant * w;
        let q = w * (1.0 - c + k * n) / (n * (1.0 + k * k));
        Cross { w, k, q, p: n * w - q * (k * n + c) }
    }
    fn over(&self, j: &Bent, u: f64, v: f64, calf: bool, cut: f64) -> P {
        let h = KNEE_BAND / 2.0;
        let a = if u * j.turn > 0.0 && v > -h { j.turn * (v / h + 1.0).min(1.0) } else { 0.0 };
        if !calf && a != 0.0 { return [j.k[0] + u * a.cos() + j.slide[0], j.k[1] + u * a.sin() + j.slide[1]] }
        if !calf { return [j.k[0] + u, j.k[1] + v] }
        let at = if self.l.stripes.is_some() && u * j.turn < 0.0 { self.cross(j, u, v - cut) } else { Cross { w: 0.0, k: 0.0, q: -1e9, p: 0.0 } };
        let y = v.max(at.q + if self.clear { 0.0 } else { 0.15 });
        let x = if y > v { sign(u) * (at.w - at.k * y) } else { u };
        let (n, c) = j.turn.sin_cos();
        [j.k[0] + x * c - y * n + j.slide[0], j.k[1] + x * n + y * c + j.slide[1]]
    }
    fn met(&self, j: &Bent, u: f64, v: f64, calf: bool, d: f64, cut: f64) -> Option<P> {
        let (o, Cross { w, k, q, p }) = (sign(u), self.cross(j, u, v));
        let most = d.max(p + 1.0).max(q + 1.0);
        if v.abs() >= most { return None }
        let t = ease((v + most) / (2.0 * most));
        let go = |x: f64, y: f64| [j.k[0] + x + j.slide[0] * t, j.k[1] + y + j.slide[1] * t];
        if !calf { let y = p - v * (most - cut - p) / most; return Some(go(o * (w + k * y), -y)) }
        let y = q + v.max(0.0) * (most + cut - q) / most;
        let (x, (n, c)) = (o * (w - k * y), j.turn.sin_cos());
        Some(go(x * c - y * n, x * n + y * c))
    }

    fn leg(&self, s: usize, q: P, calf: Option<bool>) -> P {
        let (k, a) = (self.corner[s], self.arc(s, q, calf));
        let Some(j) = self.bent[s].as_ref().filter(|_| k != 0.0) else { return a };
        let hem = self.l.sides.as_ref().and_then(|r| r.out[s].last()).map_or(99.0, |r| r.0 as f64 - j.k[1]);
        let d = if hem < 0.0 { KNEE_BAND } else if hem > KNEE_BAND / 2.0 + 3.0 { KNEE_TURN.min(KNEE_BAND.max(hem - 5.0)) } else { KNEE_TURN };
        let (u, v, own) = (q[0] - j.k[0], q[1] - j.k[1], self.l.knee_y[s]);
        let cut = own.map_or(0.0, |y| y - j.k[1]);
        let inside = u * j.turn < 0.0;
        let lines = inside && if hem < 0.0 { self.l.bare } else { hem >= FOLD_HEM && self.pressed };
        let f2 = if lines { self.folded[s] } else if self.pressed || hem < FOLD_HEM { 0.0 } else { self.folded[s] * if inside { 1.0 } else { 1.0 - ease(u.abs() / FOLD_IN) } };
        let on = calf.unwrap_or(v > cut);
        let deep = if f2 == 0.0 { None } else if lines { self.met(j, u, v - cut, on, d, cut) } else { Some(self.over(j, u, v, on, cut)) };
        let b2 = deep.map_or(a, |p| ap(&self.t[s], p));
        let folded = |p: P| if f2 != 0.0 { mix(p, b2, f2) } else { p };
        if v.abs() >= d { return folded(a) }
        let at = |x: f64| self.turned(j, x, v, d, cut, if hem < 0.0 { KNEE_BAND } else { KNEE_TURN });
        let to = if own.is_none() || (!self.l.bare && hem < KNEE_BAND) { mix(at(-SHORTS_HALF), at(SHORTS_HALF), (u / SHORTS_HALF + 1.0) / 2.0) } else { at(u) };
        folded(mix(a, ap(&self.t[s], to), k))
    }
    fn arc(&self, s: usize, q: P, calf: Option<bool>) -> P {
        let calf = calf == Some(true);
        let Some(k) = self.knee[s] else { return ap(if calf { &self.c[s] } else { &self.t[s] }, q) };
        let Some(j) = &self.bent[s] else { return if calf { ap(&self.c[s], [q[0], q[1].max(k)]) } else { ap(&self.t[s], [q[0], q[1].min(k)]) } };
        let (d, y0) = (KNEE_BAND, j.k[1] - KNEE_BAND);
        if q[1] <= y0 { return ap(&self.t[s], q) }
        if q[1] >= j.k[1] + d { return ap(&self.c[s], q) }
        let (th, u, t) = (j.turn, q[0] - j.k[0], (q[1] - y0) / (2.0 * d));
        if th.abs() < 1e-4 { return ap(&self.t[s], [q[0] + j.slide[0] * ease(t), q[1] + j.slide[1] * ease(t)]) }
        let r = d / (th / 2.0).tan();
        let arc = |u: f64, t: f64| { let ((n, c), e) = ((th * t).sin_cos(), ease(t)); [j.k[0] + r * (c - 1.0) + u * c + j.slide[0] * e, y0 + r * n + u * n + j.slide[1] * e] };
        if self.l.knee_y[s].is_some() { return ap(&self.t[s], arc(u, t)) }
        let [a, b] = [-SHORTS_HALF, SHORTS_HALF].map(|v| arc(v, (t * (1.0 - SHORTS_KEEP * v / r)).min(1.0)));
        ap(&self.t[s], mix(a, b, (u / SHORTS_HALF + 1.0) / 2.0))
    }

    fn plain(&self, q0: P, side: Option<usize>, calf: Option<bool>) -> P {
        let (q, cx, yc) = (self.narrow(q0), self.cx, self.l.crotch);
        let [x, y] = q;
        let s = side.unwrap_or(usize::from(x >= cx));
        let (top, bot, mut w) = (yc - PELVIS_BAND, yc + THIGH_BAND, 1.0);
        if y < bot {
            let (h, band) = (ease((x - cx).abs() / PELVIS_MID), ease((y - top) / (bot - top)));
            let wp = band * (h + (1.0 - h) * ease((y - yc) / THIGH_BAND));
            w = if side.is_some() { band * h + (1.0 - h) } else { wp };
            if side.is_some() && !self.l.brief.is_empty() { w = wp + (w - wp) * (1.0 - ease((x - cx).abs() / BRIEF_MID) * (1.0 - ease((y - self.brief(x)) / BRIEF_BAND))) }
        }
        mix(ap(&self.p, q), self.leg(s, q, calf), w)
    }

    /// hipFill: a side of the hips turned out, smoothed
    fn hip(&self, s: usize, turn: f64) -> Option<Hip> {
        let (l, cx, d, rows) = (self.l, self.cx, way(s), self.l.sides.as_ref()?);
        let by = |r: P| ease((turn - r[0]) / (r[1] - r[0]));
        let (k, any) = (by(HIP_TURN), by(SIDE_TURN));
        let (out, skin_rows) = (&rows.out[s], &rows.skin[s]);
        if any == 0.0 || out.is_empty() || skin_rows.is_empty() { return None }
        let (y0, hem, knee) = (out[0].0, out[out.len() - 1].0, (rows.knee[s] + 0.5).floor() as i64);
        let (band, smooth_by) = (KNEE_BAND as i64, HIP_SMOOTH as i64);
        let end = knee + 2 * band;
        let n = usize::try_from(end + 2 * smooth_by + 2 - y0).ok().filter(|n| *n > 2)?;
        let ys: Vec<i64> = (0..n as i64).map(|i| y0 + i).collect();
        // (each height's own, or the last over it)
        let filled = |rows: &Rows, first: f64| {
            let m: HashMap<i64, f64> = rows.iter().copied().collect();
            let mut last = first;
            ys.iter().map(|y| { if let Some(v) = m.get(y) { last = *v } last }).collect::<Vec<f64>>()
        };
        let even = |v: &[f64]| -> Vec<f64> { (0..v.len() as i64).map(|i| (-smooth_by..=smooth_by).map(|j| v[(i + j).clamp(0, v.len() as i64 - 1) as usize]).sum::<f64>() / (2 * HIP_SMOOTH + 1) as f64).collect() };
        let skin_x = filled(skin_rows, skin_rows[0].1);
        let bare_x: Vec<f64> = ys.iter().zip(&skin_x).map(|(y, x)| if *y < skin_rows[0].0 { 0.0 } else { *x }).collect();
        let cloth = filled(out, out[0].1);
        let cloth_x: Vec<f64> = ys.iter().enumerate().map(|(i, y)| if *y > hem { skin_x[i] } else { cloth[i].max(bare_x[i]) }).collect();
        let mut most: f64 = 0.0;
        let inward = even(&ys.iter().enumerate().map(|(i, y)| if hem < knee { most = most.max((cloth_x[i] - skin_x[i] - HEM_OFF) * ease((*y as f64 - l.crotch + PELVIS_BAND) / PELVIS_BAND)); k * most } else { 0.0 }).collect::<Vec<_>>());
        let foot = hem.max(skin_rows[skin_rows.len() - 1].0);
        let one = if hem < knee { k } else { 0.0 };
        let (nh, nf, hk) = ((hem - y0) as usize, (end.min(foot) - y0).max(0) as usize, (knee - y0).max(0) as usize);
        let get = |v: &[f64], i: usize| v[i.min(v.len() - 1)];
        let step: Vec<f64> = (0..nh.min(n - 1)).map(|i| cloth_x[i + 1] - cloth_x[i]).collect();
        let usual = { let mut s = step.clone(); s.sort_by(f64::total_cmp); s.get(s.len() >> 1).copied().unwrap_or(0.0) };
        let mut x = cloth_x[0];
        let mut side = vec![x];
        for (i, v) in step.iter().enumerate() { x += if i as i64 > nh as i64 - 3 || (v - usual).abs() > SIDE_STEP { usual } else { *v }; side.push(x) }
        for (i, v) in side.iter_mut().enumerate() { *v -= inward[i] }
        let kept: Vec<f64> = ys.iter().map(|y| 1.0 - self.corner[s] * ease((*y as f64 - knee as f64 + KNEE_BAND + 6.0) / KNEE_BAND)).collect();
        let bare_e = even(&skin_x);
        let go_at = |x: f64, y: i64| self.plain([cx + d * x, y as f64], Some(s), Some(y > knee));
        let c: Vec<P> = ys.iter().enumerate().map(|(i, y)| go_at(if i <= nh { get(&side, i).max(bare_x[i]) } else { bare_e[i] }, *y)).collect();
        let dd: Vec<P> = side.iter().enumerate().map(|(i, x)| go_at(*x, ys[i])).collect();
        let smooth = |c: &[P], last: usize| -> Vec<P> {
            let (mut hull, mut full): (Vec<usize>, Vec<P>) = (Vec::new(), c.to_vec());
            for (i, q) in c.iter().enumerate().take(last + 1) {
                while hull.len() > 1 {
                    let (a, b) = (c[hull[hull.len() - 2]], c[hull[hull.len() - 1]]);
                    if ((b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0])) * d > 0.0 { break }
                    hull.pop();
                }
                hull.push(i);
            }
            for h in hull.windows(2) {
                let (a, b) = (c[h[0]], c[h[1]]);
                let n = [b[0] - a[0], b[1] - a[1]];
                let l = match n[0] * n[0] + n[1] * n[1] { 0.0 => 1.0, l => l };
                for i in h[0] + 1..h[1] { let t = ((c[i][0] - a[0]) * n[0] + (c[i][1] - a[1]) * n[1]) / l; full[i] = [a[0] + n[0] * t, a[1] + n[1] * t] }
            }
            round(&full, SIDE_ROUND).iter().enumerate().map(|(i, r)| std::array::from_fn(|n| full[i][n] + (r[n] - full[i][n]) * kept[i] - c[i][n])).collect()
        };
        let own = smooth(&dd, nh.min(hk));
        let on = if one != 0.0 { smooth(&c[..=nf.min(n - 1)], nf.min(hk)) } else { vec![] };
        let mut go: Vec<P> = ys.iter().enumerate().map(|(i, y)| {
            let w = if l.bare && i < on.len() { if i > nh { 1.0 } else { ease((i as f64 - nh as f64 + 8.0) / 6.0) } } else { 0.0 };
            let b = if w != 0.0 { go_at(bare_e[i], *y) } else { c[i] };
            std::array::from_fn(|k| own.get(i).map_or(0.0, |o| o[k]) * any * (1.0 - one) + (on.get(i).map_or(0.0, |o| o[k]) + (c[i][k] - b[k]) * w) * one)
        }).collect();
        if !l.bare && one != 0.0 { for i in nh + 1..n { go[i] = go[nh] } }
        let inside: HashMap<i64, f64> = rows.inn[s].iter().copied().collect();
        let i0 = (l.crotch.ceil() as i64 - y0).max(0) as usize;
        let mut inn: Vec<Option<f64>> = ys.iter().map(|y| inside.get(y).copied()).collect();
        for i in i0 + 9..=nh.min(n - 1) { if let (Some(v), Some(p)) = (inn[i], inn[i - 1]) { if (v - p).abs() > SIDE_STEP { inn[i] = Some(p) } } }
        for i in (0..n - 1).rev() { inn[i] = inn[i].or(inn[i + 1]) }
        for i in 1..n { inn[i] = inn[i].or(inn[i - 1]) }
        let inn: Vec<f64> = inn.into_iter().map(|v| v.unwrap_or(0.0)).collect();
        let ii: Vec<P> = (i0..(nh + 1).min(n)).map(|i| self.plain([cx + d * inn[i], ys[i] as f64], Some(s), Some(ys[i] > knee))).collect();
        let mut go_in = vec![[0.0; 2]; n];
        if !ii.is_empty() {
            for (i, r) in round(&ii, INNER_ROUND).iter().enumerate() { go_in[i0 + i] = std::array::from_fn(|n| (r[n] - ii[i][n]) * any * kept[i0 + i]) }
            let (from, last) = (((knee as f64 - KNEE_TURN).ceil() as i64 - y0 - i0 as i64).max(0) as usize, ii.len() - 1);
            if !l.bare && self.folded[s] != 0.0 && hem >= knee && (hem as f64) < knee as f64 + FOLD_HEM {
                for i in from..last {
                    let t = (i - from) as f64 / (last - from) as f64;
                    let was = go_in[i0 + i];
                    go_in[i0 + i] = std::array::from_fn(|n| was[n] + (ii[from][n] + (ii[last][n] - ii[from][n]) * t - ii[i][n]) * self.folded[s]);
                }
            }
        }
        Some(Hip { d, y0: y0 as f64, n, x: if l.bare { skin_x } else { cloth_x }, inward: if l.bare { vec![0.0; n] } else { inward }, go, inn, go_in })
    }
}

fn sign(v: f64) -> f64 { if v > 0.0 { 1.0 } else if v < 0.0 { -1.0 } else { 0.0 } }
fn round(p: &[P], r: usize) -> Vec<P> {
    let (mut out, n, r) = (p.to_vec(), p.len() as i64 - 1, r as i64);
    for _ in 0..2 {
        let v = out;
        let at = |i: i64, c: usize| if i < 0 { 2.0 * v[0][c] - v[n.min(-i) as usize][c] } else if i > n { 2.0 * v[n as usize][c] - v[(2 * n - i).max(0) as usize][c] } else { v[i as usize][c] };
        out = (0..=n).map(|i| std::array::from_fn(|c| (-r..=r).map(|j| at(i + j, c)).sum::<f64>() / (2 * r + 1) as f64)).collect();
    }
    out
}

impl Go for PelvisMove<'_> {
    fn go(&self, q: P, side: Option<usize>, calf: Option<bool>) -> P {
        let Some(g) = &self.hips[side.unwrap_or(usize::from(q[0] >= self.cx))] else { return self.plain(q, side, calf) };
        let f = q[1] - g.y0;
        if f <= 0.0 || f >= g.n as f64 - 1.0 { return self.plain(q, side, calf) }
        let i = f.floor() as usize;
        let t = f - i as f64;
        let at = |v: &[f64]| v[i] + (v[i + 1] - v[i]) * t;
        let gx = at(&g.x);
        let u = (g.d * (q[0] - self.cx) / gx).max(0.0).min(1.2).powi(2);
        let p = self.plain([q[0] - g.d * at(&g.inward) * u, q[1]], side, calf);
        let ii = at(&g.inn);
        let w = if side.is_some() { (1.0 - (g.d * (q[0] - self.cx) - ii) / if gx == ii { 1.0 } else { gx - ii }).clamp(0.0, 1.0).powi(2) } else { 0.0 };
        let (a, b) = (mix(g.go[i], g.go[i + 1], t), mix(g.go_in[i], g.go_in[i + 1], t));
        [p[0] + a[0] * u + b[0] * w, p[1] + a[1] * u + b[1] * w]
    }
}

// ---------------------------------------------------------------- a pattern across the leg
const STRIPE_IN: f64 = 8.0;
const STRIPE_IN_DOWN: f64 = 12.0;
struct Row { y: f64, rin: f64, rout: f64, inn: P, out: P, mid: P }
pub struct StripeMove { cx: f64, sides: [Vec<Row>; 2] }
impl StripeMove {
    pub fn of(cx: f64, l: &Leg, pressed: &PelvisMove) -> Option<StripeMove> {
        let rows = l.stripes.as_ref()?;
        let over = if l.stripes_down() > 1 { STRIPE_IN_DOWN } else { STRIPE_IN };
        let sides = [0, 1].map(|s| {
            let first = rows[s].iter().find_map(|r| r.1).unwrap_or(cx);
            rows[s].iter().map(|&(y, xin, xout)| {
                let calf = Some(l.knee_y[s].is_some_and(|k| y > k));
                let (t, xi) = (ease((y - (l.crotch - over)) / over), xin.unwrap_or(first));
                let (a, b) = (pressed.go([cx, y], None, None), pressed.go([xi, y], Some(s), calf));
                Row { y, rin: cx + (xi - cx) * t, rout: xout, inn: mix(a, b, t), out: pressed.go([xout, y], Some(s), calf), mid: a }
            }).collect::<Vec<_>>()
        });
        sides.iter().all(|s| s.len() > 1).then_some(StripeMove { cx, sides })
    }
    /// `band`: a ring of one across both sides of the hips
    pub fn lay(&self, q: P, side: Option<usize>, band: bool) -> P {
        let rows = &self.sides[side.unwrap_or(usize::from(q[0] >= self.cx))];
        if band {
            let across = |i: usize| -> P {
                let row = |s: usize| &self.sides[s][i.min(self.sides[s].len() - 1)];
                let (l, r, e) = (row(0), row(1), row(usize::from(q[0] >= self.cx)));
                let u = (q[0] - self.cx) / (e.rout - self.cx).abs();
                std::array::from_fn(|k| { let m = (r.out[k] - l.out[k]) / 2.0; e.mid[k] + m * u + (e.out[k] - e.mid[k] - m * sign(u)) * u * u })
            };
            let f = ((q[1] - rows[0].y) / (rows[1].y - rows[0].y)).max(0.0);
            let i = f.floor();
            let p = mix(across(i as usize), across(i as usize + 1), f - i);
            return [p[0], p[1] + (q[1] - rows[0].y).min(0.0)];
        }
        let last = rows.len() - 1;
        let f = ((q[1] - rows[0].y) / (rows[1].y - rows[0].y)).max(0.0).min(last as f64);
        let i = (f.floor() as usize).min(last - 1);
        let at = |r: &Row| mix(r.inn, r.out, (q[0] - r.rin) / if r.rout == r.rin { 1e-6 } else { r.rout - r.rin });
        let p = mix(at(&rows[i]), at(&rows[i + 1]), (f - i as f64).clamp(0.0, 1.0));
        [p[0], p[1] + if q[1] < rows[0].y { q[1] - rows[0].y } else { (q[1] - rows[last].y).max(0.0) }]
    }
}

// ---------------------------------------------------------------- the shirt between the torso and the hips
const HEM_PULL: f64 = 1.5;
const HEM_RISE: f64 = 5.0;
const HEM_SOFT: f64 = 5.0;
const SIT: P = [10.0, 60.0];
pub const SIT_KEEP: f64 = 9.0;
const SIT_OVER: f64 = 1.0;
const SIT_MOVING: f64 = 3.0;

/// how far the figure sits, both thighs out: 0-1
pub fn sat_of(w: &Worlds) -> f64 {
    let turn = |b: usize| norm_ang((w[b][1].atan2(w[b][0]) - w[PELVIS][1].atan2(w[PELVIS][0])).to_degrees());
    ease((turn(thigh(0)).min(-turn(thigh(1))) - SIT[0]) / (SIT[1] - SIT[0]))
}

struct HemFit { e: P, pull: P, rise: P, lift: f64, from: f64 }
pub struct TorsoMove { cx: f64, torso: M, pelvis: M, pub y0: f64, pub held: f64, bends: bool, curved: bool, hem: f64, ends: [P; 2], fit: Option<HemFit> }
/// what a side of the hem is fitted to: the bottom's outside from the waist down, and how it is moved
pub struct Fitted<'a> { pub waist: f64, pub crotch: f64, pub sides: &'a [Rows; 2], pub go: &'a dyn Fn(P, usize) -> P }

impl TorsoMove {
    pub fn plain(&self, q: P) -> P {
        let [x, y] = q;
        if y <= self.y0 || !self.bends { return ap(&self.torso, q) }
        if y >= self.held { return ap(&self.pelvis, q) }
        let (u, n) = ((y - self.y0) / (self.held - self.y0), self.held - self.y0);
        if self.curved {
            let (p0, p1, uu, u3) = (ap(&self.torso, [x, self.y0]), ap(&self.pelvis, [x, self.held]), u * u, u * u * u);
            return std::array::from_fn(|k| (2.0 * u3 - 3.0 * uu + 1.0) * p0[k] + (u3 - 2.0 * uu + u) * n * self.torso[2 + k] + (3.0 * uu - 2.0 * u3) * p1[k] + (u3 - uu) * n * self.pelvis[2 + k]);
        }
        let (a, h0, h1) = (ap(&self.torso, q), ap(&self.torso, [x, self.held]), ap(&self.pelvis, [x, self.held]));
        [a[0] + u * (h1[0] - h0[0]), a[1] + u * (h1[1] - h0[1])]
    }
    pub fn go(&self, q: P) -> P {
        let (p, [x, y]) = (self.plain(q), q);
        let Some(f) = self.fit.as_ref().filter(|f| y > f.from) else { return p };
        let (u, s) = (((y - f.from) / (self.hem - f.from)).min(1.0), usize::from(x >= self.cx));
        let v = ((x - self.ends[0][0]) / (self.ends[1][0] - self.ends[0][0])).clamp(0.0, 1.0);
        let lift = f.lift * ((y - f.from) / (self.hem - SIT_KEEP - f.from)).min(1.0) + u * (f.rise[0] * (1.0 - v) + f.rise[1] * v);
        let out = f.pull[s] * u * (x - self.cx) / (self.ends[s][0] - self.cx);
        [p[0] + f.e[0] * out + f.e[1] * lift, p[1] + f.e[1] * out - f.e[0] * lift]
    }
    pub fn fitted(&self) -> bool { self.fit.is_some() }
}

fn hem_reach(cx: f64, fit: &Fitted, room: f64, [a, b]: [P; 2]) -> (P, P, P) {
    let n = hyp(a, b);
    let e = [(b[0] - a[0]) / n, (b[1] - a[1]) / n];
    let (mut pull, mut rise) = ([0.0; 2], [0.0; 2]);
    for (s, c) in [a, b].into_iter().enumerate() {
        let d = way(s);
        let line: Vec<P> = fit.sides[s].iter().filter(|r| r.0 as f64 <= fit.crotch + 12.0).map(|(y, x)| {
            let p = (fit.go)([cx + d * x, *y as f64], s);
            let v = [p[0] - c[0], p[1] - c[1]];
            [v[0] * e[1] - v[1] * e[0], (v[0] * e[0] + v[1] * e[1]) * d]
        }).collect();
        let Some(first) = line.first() else { continue };
        let t = match line.iter().position(|h| h[0] <= 0.0) { Some(i) if i > 0 => { let (p, q) = (line[i - 1], line[i]); p[1] + (q[1] - p[1]) * p[0] / (p[0] - q[0]) } _ => if first[0] > 0.0 { HEM_PULL } else { 0.0 } };
        let t = t.min(HEM_PULL).max(-HEM_PULL);
        pull[s] = t * d;
        rise[s] = line.iter().map(|h| h[0].min((h[1] - t) * HEM_SOFT)).fold(f64::MIN, f64::max).min(HEM_RISE.min(room)).max(0.0);
    }
    (e, pull, rise)
}

/// how the torso's drawing goes in a pose, or none when it moves with the pelvis and the thighs as one. `into`: tucked into
/// a skirt (its waist's height, a long one's); `rest`: the same at rest (what the hem's fit is reckoned from).
#[allow(clippy::too_many_arguments)]
pub fn torso_move(rig: &Rig, w: &Worlds, h: &HemPieces, low: f64, into: Option<(f64, bool)>, fit: Option<Fitted>, rest: &Fitted0, moving: bool) -> Option<TorsoMove> {
    let as_one = [PELVIS, thigh(0), thigh(1)].iter().all(|b| (0..6).all(|k| (w[*b][k] - w[TORSO][k]).abs() < 1e-6));
    if as_one { return None }
    let top = rig.pivots[TORSO][1] - HEM_BAND;
    let y0 = h.seams[0][0][1].max(h.seams[1][0][1]).min(if into.is_some() { HEM_FROM } else { f64::INFINITY });
    let held = into.map_or(h.hem, |(waist, _)| h.hem.min(waist).max(y0 + 1.0));
    let mut m = TorsoMove { cx: rig.cx(), torso: w[TORSO], pelvis: w[PELVIS], y0, held, bends: h.hem > top + 1.0, curved: into.is_some_and(|i| i.1), hem: h.hem, ends: h.ends, fit: None };
    if let Some(f) = fit.filter(|_| m.bends) {
        let room = (h.hem.min(low) - f.waist - SIT_OVER).max(0.0);
        let was = rest.get(rig, h, f.waist, f.crotch, f.sides, room);
        let (e, pull, rise) = hem_reach(rig.cx(), &f, room, h.ends.map(|q| m.plain(q)));
        let sat = sat_of(w);
        let less = |now: P, was: P| [(now[0] - was[0]) * (1.0 - sat), (now[1] - was[1]) * (1.0 - sat)];
        m.fit = Some(HemFit { e, pull: less(pull, was.0), rise: less(rise, was.1), lift: sat * if moving { room.min(SIT_MOVING) } else { room }, from: y0.min(HEM_FROM) });
    }
    Some(m)
}
type RestGo<'a> = Box<dyn Fn(P, usize) -> P + 'a>;
/// the hem's fit at rest, worked out once
#[derive(Default)]
pub struct Rest(std::sync::OnceLock<(P, P)>);
pub struct Fitted0<'a> { pub kept: &'a Rest, pub go: &'a dyn Fn() -> RestGo<'a> }
impl Fitted0<'_> {
    fn get(&self, rig: &Rig, h: &HemPieces, waist: f64, crotch: f64, sides: &[Rows; 2], room: f64) -> (P, P) {
        *self.kept.0.get_or_init(|| {
            let go = (self.go)();
            let (_, pull, rise) = hem_reach(rig.cx(), &Fitted { waist, crotch, sides, go: &*go }, room, h.ends.map(|q| ap(&rig.rest_w[TORSO], q)));
            (pull, rise)
        })
    }
}

// ---------------------------------------------------------------- a skirt
const SKIRT_OVER: f64 = 0.4;
const SKIRT_EASE: f64 = 1.5;
const SKIRT_SMOOTH: i64 = 4;
const SKIRT_EASED: f64 = 16.0;
const TUCK_EASE: f64 = 6.0;
const WAIST_OUT: f64 = 0.15;
const DRESS_CURVE: f64 = 1.3;
struct Grow { own: Vec<f64>, even: Vec<f64> }
pub struct SkirtShape<'a> { l: &'a Leg, cx: f64, over: Option<([Vec<P>; 2], [Vec<P>; 2])>, grow: Sides<Grow>, n: usize }
impl<'a> SkirtShape<'a> {
    /// `over`: the top's two sides it reaches over at the waist (in the world)
    pub fn of(rig: &Rig, w: &Worlds, l: &'a Leg, skin: Option<&Leg>, over: Option<&[Vec<P>; 2]>) -> SkirtShape<'a> {
        let (cx, into) = (rig.cx(), inv(&mul(&w[PELVIS], &l.rest[PELVIS])));
        let over = over.map(|o| {
            let o = [0, 1].map(|s| o[s].iter().map(|q| { let p = ap(&into, *q); [(p[0] - cx).abs(), p[1]] }).collect());
            (o, [0, 1].map(|s| l.skirt_rows().0[s].iter().map(|(y, x)| [*x, *y as f64]).collect()))
        });
        let n = ((l.skirt_hem - 2.0 - l.skirt_top).floor() + 1.0).max(0.0) as usize;
        let mut out = SkirtShape { l, cx, over, grow: [None, None], n };
        let Some(skin) = skin.filter(|s| !s.raw[thigh(0)].is_empty() && n > 2) else { return out };
        let y0 = l.skirt_top;
        let reach = |pts: &mut dyn Iterator<Item = P>, s: f64| {
            let mut out = vec![0.0f64; n];
            for q in pts { let i = (q[1] - y0 + 0.5).floor(); if i >= 0.0 && (i as usize) < n { let i = i as usize; out[i] = out[i].max(s * (q[0] - cx)) } }
            out
        };
        let cut = l.skirt_raw.cut(ALL, FINE, false);
        let mut move_ = None;
        for s in 0..2 {
            if lift_of(rig, w, skin, s) > KNEE_LIFT { continue }
            let m = move_.get_or_insert_with(|| PelvisMove::of(rig, w, skin, false));
            let leg = bare_leg(m, skin, s);
            let own = reach(&mut cut.iter().flat_map(|c| &c.rings).flat_map(|r| &r.pts).copied(), way(s));
            let far: Vec<f64> = reach(&mut leg.iter().flat_map(|c| &c.1).flatten().map(|q| ap(&into, *q)), way(s)).iter().zip(&own).map(|(v, own)| {
                let d = v + SKIRT_OVER - own;
                if d <= -SKIRT_EASE { 0.0 } else if d >= SKIRT_EASE { d } else { (d + SKIRT_EASE).powi(2) / (4.0 * SKIRT_EASE) }
            }).collect();
            if !far.iter().any(|v| *v > 0.0) { continue }
            let slope = far[n - 1] - far[n - 2];
            let row = |i: i64| if i < 0 { 0.0 } else if (i as usize) < n { far[i as usize] } else { (far[n - 1] + slope * (i - n as i64 + 1) as f64).max(0.0) };
            let mut even: Vec<f64> = (0..n as i64 + 3).map(|i| (-SKIRT_SMOOTH..=SKIRT_SMOOTH).map(|k| row(i + k)).sum::<f64>() / (2 * SKIRT_SMOOTH + 1) as f64).collect();
            if l.dress {
                let f = |i: usize| (i as f64).powf(DRESS_CURVE);
                let k = even.iter().enumerate().map(|(i, v)| if i < 8 { 0.0 } else { v / f(i) }).fold(f64::MIN, f64::max);
                for (i, v) in even.iter_mut().enumerate() { *v = v.max(k * f(i)) }
            }
            out.grow[s] = Some(Grow { own, even });
        }
        out
    }
    fn widen(&self, q: P) -> P {
        let Some((over, rows)) = &self.over else { return q };
        let s = usize::from(q[0] >= self.cx);
        let (rows, o) = (&rows[s], &over[s]);
        let y = q[1].min(o[o.len() - 1][1]);
        let k = 1.0 - (q[1] - y) / TUCK_EASE;
        if k <= 0.0 { return q }
        let at = |v: f64| side_at(rows, (v - 0.5).max(rows[0][1] + WAIST_IN));
        let more = (side_at(o, y) + WAIST_OUT - at(y)) * k * k * (3.0 - 2.0 * k);
        if more > 0.0 { [q[0] + way(s) * more * ((q[0] - self.cx) / at(q[1])).min(1.0).powi(2), q[1]] } else { q }
    }
    fn narrow(&self, q: P) -> P {
        let q = self.widen(q);
        let Some(fit) = &self.l.fit else { return q };
        let yc = self.l.crotch.max(fit.y + SKIRT_EASED);
        let k = if q[1] < yc { fit.k[usize::from(q[0] >= self.cx)] } else { 1.0 };
        if k >= 1.0 { return q }
        let t = ((q[1] - fit.y) / (yc - fit.y)).max(0.0);
        [self.cx + (q[0] - self.cx) * (1.0 + (k - 1.0) * (1.0 - t * t * (3.0 - 2.0 * t))), q[1]]
    }
    pub fn at(&self, q: P) -> P {
        let q = self.narrow(q);
        let i = usize::from(q[0] >= self.cx);
        let (s, y) = (way(i), q[1] - self.l.skirt_top);
        let Some(g) = self.grow[i].as_ref().filter(|_| y > 0.0) else { return q };
        let k = (y.floor() as usize).min(self.n + 1);
        let v = g.even[k] + (g.even[k + 1] - g.even[k]) * (y - k as f64).min(1.0);
        let own = match g.own[k.min(self.n - 1)] { 0.0 => 1e9, o => o };
        [q[0] + s * v * (s * (q[0] - self.cx) / own).min(1.0), q[1]]
    }
    /// its drawing, in the pelvis's space
    pub fn drawn(&self) -> Nodes {
        if self.l.fit.is_none() && self.over.is_none() && self.grow.iter().all(Option::is_none) { return self.l.bone[PELVIS].nodes() }
        let kids = self.l.skirt_raw.cut(ALL, FINE, false).iter().map(|c| moved(c, &|q| self.at(q))).collect();
        vec![super::svg::at(&self.l.rest[PELVIS], kids)]
    }
}

// ---------------------------------------------------------------- outlines moved
const THIN: f64 = 0.01;
/// ringD: a ring's moved points without those within THIN of the line they lie on
pub fn thinned(points: impl IntoIterator<Item = P>, out: &mut Vec<Seg>) {
    use std::f64::consts::{PI, TAU};
    let mut it = points.into_iter();
    let Some(mut a) = it.next() else { return };
    out.push(Seg::M(a));
    let (mut prev, mut base, mut lo, mut hi, mut far): (Option<P>, f64, f64, f64, f64) = (None, 0.0, 0.0, 0.0, 0.0);
    for q in it {
        loop {
            let (x, y) = (q[0] - a[0], q[1] - a[1]);
            let len = x.hypot(y);
            if len <= THIN && prev.is_none() { break }
            let open = if len > THIN { (THIN / len).asin() } else { PI };
            if let Some(p) = prev {
                let mut turn = y.atan2(x) - base;
                if turn > PI { turn -= TAU } else if turn < -PI { turn += TAU }
                if turn >= lo && turn <= hi && len >= far - THIN {
                    (lo, hi, far, prev) = (lo.max(turn - open), hi.min(turn + open), far.max(len), Some(q));
                    break;
                }
                out.push(Seg::L(p));
                (a, prev) = (p, None);
                continue;
            }
            (base, lo, hi, far, prev) = (y.atan2(x), -open, open, len, Some(q));
            break;
        }
    }
    if let Some(p) = prev { out.push(Seg::L(p)) }
    out.push(Seg::Z);
}
pub fn moved_d(c: &Cut, f: &dyn Fn(P) -> P) -> D {
    let mut d = Vec::new();
    for r in &c.rings { thinned(r.pts.iter().map(|q| f(*q)), &mut d) }
    D::new(d)
}
pub fn moved(c: &Cut, f: &dyn Fn(P) -> P) -> Node { Node::Path(Path { tag: c.tag, ..Path::new(moved_d(c, f), c.paint.clone()) }) }

/// v2BareLeg: a leg, thigh and calf as one, a paint at a time
pub fn bare_leg(m: &PelvisMove, l: &Leg, s: usize) -> Vec<(Paint, Vec<Vec<P>>)> {
    let mut out: Vec<(Paint, Vec<Vec<P>>)> = Vec::new();
    for (b, calf) in [(thigh(s), false), (calf(s), true)] {
        for c in l.raw[b].cut(ALL, FINE, false).iter() {
            let i = out.iter().position(|o| o.0 == c.paint).unwrap_or_else(|| { out.push((c.paint.clone(), vec![])); out.len() - 1 });
            out[i].1.extend(c.rings.iter().map(|r| r.pts.iter().map(|q| m.go(*q, Some(s), Some(calf))).collect::<Vec<P>>()));
        }
    }
    out
}
pub fn rings_d(rings: &[Vec<P>]) -> D { D::new(rings.iter().flat_map(|r| poly(r).to_vec()).collect()) }

// ---------------------------------------------------------------- a long sock on the leg
const SOCK_SHIN: P = [5.0, 17.0];
const SOCK_EASE: f64 = 4.0;
const SOCK_SIDE: P = [6.0, 0.6];
fn row_at(rows: &Rows, y: f64) -> f64 {
    let i = rows.iter().position(|r| r.0 as f64 >= y).unwrap_or(1).max(1).min(rows.len() - 1);
    let (a, b) = (rows[i.saturating_sub(1)], rows[i]);
    a.1 + (b.1 - a.1) * (y - a.0 as f64) / (b.0 - a.0) as f64
}
pub struct SockRing<'a> { m: &'a PelvisMove<'a>, rows: &'a [Rows; 2], s: usize, cx: f64, knee: f64, shin: M, posed: [Vec<P>; 2] }
impl<'a> SockRing<'a> {
    pub fn of(rig: &Rig, w: &Worlds, l: &'a Leg, m: &'a PelvisMove<'a>, s: usize) -> Option<SockRing<'a>> {
        let (rows, knee) = (l.leg_rows(s), l.knee_y[s]?);
        if rows.iter().any(|r| r.len() < 2) { return None }
        let (cx, d, shin) = (rig.cx(), way(s), mul(&w[calf(s)], &l.rest[calf(s)]));
        let back = inv(&shin);
        let posed = [0, 1].map(|k| {
            let (mut out, mut y) = (Vec::new(), knee + SOCK_SHIN[1]);
            while y >= knee - SOCK_SHIN[1] { out.push(ap(&back, m.go([cx + d * row_at(&rows[k], y), y], Some(s), Some(y > knee)))); y -= 0.5 }
            out
        });
        Some(SockRing { m, rows, s, cx, knee, shin, posed })
    }
    fn side(&self, k: usize, y: f64) -> P {
        let (v, d) = (&self.posed[k], way(self.s));
        let rest = self.cx + d * row_at(&self.rows[k], y);
        let x = match v.iter().position(|q| q[1] <= y) {
            None => v[v.len() - 1][0],
            Some(0) => v[0][0],
            Some(i) => { let h = v[i - 1][1] - v[i][1]; v[i][0] + (v[i - 1][0] - v[i][0]) * (y - v[i][1]) / if h == 0.0 { 1.0 } else { h } }
        };
        let s = if k == 1 { -d } else { d };
        let (out, w) = ((s * (x - rest)).min(SOCK_SIDE[1]).max(-SOCK_SIDE[0]), ((self.knee + SOCK_SHIN[1] - y) / SOCK_EASE).min(1.0));
        [rest, rest + s * out * w]
    }
    /// a shorter sock's point: straight on the shin, only as wide each side as the leg is there
    pub fn lay(&self, q: P) -> P {
        if q[1] >= self.knee + SOCK_SHIN[1] { return ap(&self.shin, q) }
        let ([a, a1], [b, b1]) = (self.side(0, q[1]), self.side(1, q[1]));
        ap(&self.shin, [a1 + (b1 - a1) * (q[0] - a) / (b - a), q[1]])
    }
    /// the leg between two heights, `pad` wider each side
    pub fn ring(&self, from: f64, to: f64, pad: f64) -> D {
        let mut ys = vec![from.max(self.rows[0][0].0 as f64)];
        let mut y = ys[0].floor() + 1.0;
        while y < to { ys.push(y); y += 1.0 }
        ys.push(to);
        let go = |q: P| {
            let (m, r) = (self.m.go(q, Some(self.s), Some(q[1] > self.knee)), ap(&self.shin, q));
            mix(m, r, ease((q[1] - self.knee - SOCK_SHIN[0]) / (SOCK_SHIN[1] - SOCK_SHIN[0])))
        };
        let side = |k: usize, out: f64| ys.iter().map(|y| go([self.cx + way(self.s) * (row_at(&self.rows[k], *y) + out), *y])).collect::<Vec<P>>();
        let mut all = side(0, pad);
        all.extend(side(1, -pad).into_iter().rev());
        poly(&all)
    }
}
