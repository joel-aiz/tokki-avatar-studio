//! The tree (svg.rs) as flat painted shapes, back to front: clips cut, masks and the outline round the body worked out, as
//! pipeline/parts_v2_lottie.py (Frame, apart, merged) does for the baked files.
use super::svg::*;
use std::borrow::Cow;
use std::f64::consts::FRAC_PI_2;
use i_overlay::core::fill_rule::FillRule;
use i_overlay::core::overlay_rule::OverlayRule;
use i_overlay::float::single::SingleFloatOverlay;
use i_overlay::mesh::float::stroke::offset::StrokeOffset;
use i_overlay::mesh::float::style::{LineCap, LineJoin, StrokeStyle};
use std::collections::HashMap;
use std::sync::Arc;

/// how far a curve cut into lines may be off (1 is 2.7 px of the studio's canvas)
const FINE: f64 = 0.004;
/// an outline of less than this is left out: what a clip along a shape's own edge leaves
const SLIVER: f64 = 1e-4;
const FADE_BANDS: usize = 5;
/// the longest corner of a line along an edge, in its half widths
const MITER: f64 = 4.0;
const OVER: f64 = 1e-3;

/// Outlines that turn one way, their holes the other: filled by the nonzero rule.
pub type Area = Vec<Vec<P>>;

/// Without the outlines a broken file sent far off or nowhere: the library panics on them.
const FAR: f64 = 1e7;
fn near(r: &[P]) -> bool { r.iter().flatten().all(|v| v.abs() < FAR) }
fn sane(a: &Area) -> Cow<'_, Area> { if a.iter().all(|r| near(r)) { Cow::Borrowed(a) } else { Cow::Owned(a.iter().filter(|r| near(r)).cloned().collect()) } }

fn put(a: &Area, b: &Area, rule: OverlayRule) -> Area { sane(a).overlay(&*sane(b), rule, FillRule::NonZero).into_iter().flatten().collect() }
fn size(a: &Area) -> f64 { a.iter().map(|r| (0..r.len()).map(|i| { let (p, q) = (r[i], r[(i + 1) % r.len()]); p[0] * q[1] - p[1] * q[0] }).sum::<f64>() / 2.0).sum::<f64>().abs() }
fn tidy(a: &Area, evenodd: bool) -> Area { sane(a).overlay(&Area::new(), OverlayRule::Subject, if evenodd { FillRule::EvenOdd } else { FillRule::NonZero }).into_iter().flatten().collect() }
fn both(a: &Area, b: &Area) -> Area {
    if a.is_empty() || b.is_empty() { return vec![] }
    let (p, q) = (bounds(a.iter().flatten().copied()), bounds(b.iter().flatten().copied()));
    if p[0] > q[2] || q[0] > p[2] || p[1] > q[3] || q[1] > p[3] { return vec![] }
    put(a, b, OverlayRule::Intersect)
}
fn less(a: &Area, b: &Area) -> Area { if a.is_empty() || b.is_empty() { a.clone() } else { put(a, b, OverlayRule::Difference) } }
/// Wider by so much, or thinner: a line along its edge, corners mitred, added or taken off. The line is made here, a band a
/// smooth run of sides and a wedge a corner: the library's own leaves hairs beside short sides, which come out wide in the next.
fn grow(a: &Area, by: f64) -> Area {
    let r = by.abs();
    let (mut kept, mut edge) = (Area::new(), Area::new());
    for ring in a {
        let mut pts: Vec<P> = Vec::new();
        for p in ring { if pts.last().is_none_or(|q| hyp(*p, *q) > 1e-4) { pts.push(*p) } }
        while pts.len() > 1 && hyp(pts[0], pts[pts.len() - 1]) <= 1e-4 { pts.pop(); }
        let n = pts.len();
        if n < 3 { continue }
        let side: Vec<P> = (0..n).map(|i| { let (p, q) = (pts[i], pts[(i + 1) % n]); let k = r / hyp(p, q); [(p[1] - q[1]) * k, (q[0] - p[0]) * k] }).collect();
        // (a little past its ends, over the next: pieces only touching leave a hair between them where another crosses)
        let past = |p: P, u: P, k: f64| [p[0] + u[1] * k * OVER / r, p[1] - u[0] * k * OVER / r];
        let corner = |i: usize| { let (u, v) = (side[i], side[(i + n - 1) % n]); (u, v, (v[0] * u[0] + v[1] * u[1]) / (r * r)) };
        // (a bend so slight that neither side of the line folds over itself there: its boxes are one band)
        let slight = |i: usize| {
            let (p, (_, _, along)) = (pts[i], corner(i));
            along > 0.9 && r * ((1.0 - along).max(0.0) / (1.0 + along)).sqrt() < 0.5 * hyp(p, pts[(i + 1) % n]).min(hyp(p, pts[(i + n - 1) % n]))
        };
        let first = (0..n).find(|i| !slight(*i)).unwrap_or(0);
        let (mut one, mut two, mut turned): (Vec<P>, Vec<P>, f64) = (vec![], vec![], 0.0);
        for i in (0..n).map(|k| (k + first) % n) {
            let (p, q, (u, v, along)) = (pts[i], pts[(i + 1) % n], corner(i));
            let turn = v[0] * u[1] - v[1] * u[0];
            let bend = turn.atan2(along * r * r);
            if !one.is_empty() && slight(i) && (turned + bend).abs() < FRAC_PI_2 {
                let w = [(u[0] + v[0]) / (1.0 + along), (u[1] + v[1]) / (1.0 + along)];
                one.push([p[0] - w[0], p[1] - w[1]]);
                two.push([p[0] + w[0], p[1] + w[1]]);
                turned += bend;
            } else {
                // (the corner at p, on the side it turns from)
                let s = if turn > 0.0 { -1.0 } else { 1.0 };
                let to = |w: P, k: f64| [p[0] + s * w[0] * k, p[1] + s * w[1] * k];
                let mut wedge = vec![p, to(v, 1.0)];
                if 2.0 / (1.0 + along).max(1e-9) <= MITER * MITER { wedge.push(to([u[0] + v[0], u[1] + v[1]], 1.0 / (1.0 + along))) }
                wedge.push(to(u, 1.0));
                if s > 0.0 { wedge.reverse() }
                edge.push(wedge);
                let a = past(p, u, -1.0);
                (one, two, turned) = (vec![[a[0] - u[0], a[1] - u[1]]], vec![[a[0] + u[0], a[1] + u[1]]], 0.0);
            }
            let next = (i + 1) % n;
            let ends = next == first || !slight(next) || { let (u, v, along) = corner(next); (turned + (v[0] * u[1] - v[1] * u[0]).atan2(along * r * r)).abs() >= FRAC_PI_2 };
            if ends {
                let z = past(q, u, 1.0);
                one.push([z[0] - u[0], z[1] - u[1]]);
                two.push([z[0] + u[0], z[1] + u[1]]);
                two.reverse();
                one.append(&mut two);
                edge.push(std::mem::take(&mut one));
            }
        }
        kept.push(pts);
    }
    if by > 0.0 { put(&kept, &edge, OverlayRule::Union) } else { less(&kept, &edge) }
}

/// A path's subpaths as points, and whether each is closed.
fn lines(d: &[Seg], m: &M) -> Vec<(Vec<P>, bool)> {
    let mut out: Vec<(Vec<P>, bool)> = Vec::new();
    let steps = |far: f64, k: f64| (k * far / FINE).sqrt().ceil().clamp(1.0, 64.0) as usize;
    for s in d {
        let s = s.map(&mut |p| ap(m, p));
        if let Seg::M(p) = s { out.push((vec![p], false)); continue }
        let Some((r, closed)) = out.last_mut() else { continue };
        let a = r[r.len() - 1];
        match s {
            Seg::L(p) => r.push(p),
            Seg::Q(b, c) => { let n = steps((a[0] - 2.0 * b[0] + c[0]).hypot(a[1] - 2.0 * b[1] + c[1]), 0.25);
                r.extend((1..=n).map(|i| { let t = i as f64 / n as f64; mix(mix(a, b, t), mix(b, c, t), t) })) }
            Seg::C(b, c, e) => {
                let far = (a[0] - 2.0 * b[0] + c[0]).hypot(a[1] - 2.0 * b[1] + c[1]).max((b[0] - 2.0 * c[0] + e[0]).hypot(b[1] - 2.0 * c[1] + e[1]));
                let n = steps(far, 0.75);
                r.extend((1..=n).map(|i| { let t = i as f64 / n as f64; let q = mix(b, c, t); mix(mix(mix(a, b, t), q, t), mix(q, mix(c, e, t), t), t) }))
            }
            Seg::Z => *closed = true,
            Seg::M(_) => {}
        }
    }
    out
}
fn area(d: &[Seg], m: &M, evenodd: bool) -> Area { tidy(&lines(d, m).into_iter().map(|l| l.0).filter(|r| r.len() > 2).collect(), evenodd) }
fn stroked(d: &[Seg], m: &M, width: f64) -> Area {
    let style = || StrokeStyle::new(width).line_join(LineJoin::Round(0.2)).start_cap(LineCap::Round(0.2)).end_cap(LineCap::Round(0.2));
    let all: Area = lines(d, m).into_iter().filter(|(r, _)| near(r)).flat_map(|(r, closed)| r.stroke(style(), closed).into_iter().flatten()).collect();
    tidy(&all, false)
}

#[derive(Clone)]
pub enum Outline { Drawn(Arc<Vec<Seg>>, M, bool), Flat(Area) }
#[derive(Clone)]
pub struct Leaf { pub shape: Outline, pub fill: Arc<str>, pub alpha: f64, pub line: Option<f64>, what: Option<Arc<str>> }
/// The name of a mark: where something carried is drawn (draw.rs `item`).
pub const ITEM: &str = "item:";
impl Leaf {
    /// a mark's place and whether it is over that bone's parts
    pub fn item(&self) -> Option<(usize, bool)> { self.what.as_deref()?.strip_prefix(ITEM)?.parse::<usize>().ok().map(|n| (n / 2, n % 2 == 1)) }
    /// its colour (None: the body's own skin)
    pub fn rgb(&self) -> Option<[f32; 3]> {
        if self.fill.eq_ignore_ascii_case(SKIN) { return None }
        let h: Vec<u32> = match &*self.fill { "white" => vec![15; 3], "black" => vec![0; 3], f => f.trim_start_matches('#').chars().filter_map(|c| c.to_digit(16)).collect() };
        Some(match h[..] { [r, g, b] => [r * 17, g * 17, b * 17], [a, b, c, d, e, f] => [a * 16 + b, c * 16 + d, e * 16 + f], _ => [0; 3] }.map(|v| v as f32 / 255.0))
    }
    pub fn evenodd(&self) -> bool { matches!(self.shape, Outline::Drawn(_, _, true)) }
    #[cfg(test)]
    pub fn what(&self) -> Option<&str> { self.what.as_deref() }
    fn area(&self) -> Area {
        match (&self.shape, self.line) { (Outline::Flat(a), _) => a.clone(), (Outline::Drawn(d, m, _), Some(w)) => stroked(d, m, w), (Outline::Drawn(d, m, e), None) => area(d, m, *e) }
    }
}

#[derive(Clone, Default)]
struct State { fill: Option<Arc<str>>, clips: Vec<Arc<Area>>, fade: Option<(P, P)>, what: Option<Arc<str>> }

type Key = (usize, [u64; 6]);
pub struct Flat<'a> { names: &'a HashMap<Name, Arc<Clip>>, clips: HashMap<Key, Arc<Area>>, rings: HashMap<(usize, u64), Arc<Area>>, held: Vec<Arc<Clip>> }

impl<'a> Flat<'a> {
    pub fn new(names: &'a HashMap<Name, Arc<Clip>>) -> Flat<'a> { Flat { names, clips: HashMap::new(), rings: HashMap::new(), held: vec![] } }

    /// The nodes' shapes, neighbours of one paint and piece as one.
    pub fn shapes(&mut self, nodes: &[Node]) -> Vec<Leaf> {
        let mut out = Vec::new();
        self.walk(nodes, &ID, &State::default(), &mut out);
        merged(out)
    }
    /// The same, each apart from the next (what a test compares).
    #[cfg(test)]
    pub fn leaves(&mut self, nodes: &[Node]) -> Vec<Leaf> { let mut out = Vec::new(); self.walk(nodes, &ID, &State::default(), &mut out); out }

    fn clip(&mut self, c: &Arc<Clip>, m: &M) -> Arc<Area> {
        let key = (Arc::as_ptr(c) as usize, m.map(f64::to_bits));
        if let Some(a) = self.clips.get(&key) { return a.clone() }
        let mut all: Area = Vec::new();
        for (d, own, evenodd) in &c.shapes { all.extend(area(d, &mul(m, own), *evenodd)) }
        if c.shapes.len() > 1 { all = tidy(&all, false) }
        if let Some(and) = &c.and { all = both(&all, &self.clip(and, m)) }
        let a = Arc::new(all);
        self.held.push(c.clone()); // (its address stays its own)
        self.clips.insert(key, a.clone());
        a
    }
    fn clip_ref(&mut self, c: &ClipRef, m: &M) -> Option<Arc<Area>> {
        let c = match c { ClipRef::Here(c) => c.clone(), ClipRef::Named(n) => self.names.get(n)?.clone() };
        Some(self.clip(&c, m))
    }

    /// What a mask leaves white, its nodes painted over one another.
    fn painted(&mut self, nodes: &[Node], m: &M, fill: &Arc<str>, clips: &[Arc<Area>], mut region: Area) -> Area {
        // (a run of one colour at once: order matters only between white and black)
        let (mut run, mut white): (Area, bool) = (vec![], true);
        let close = |region: Area, run: &mut Area, white: bool| { let r = std::mem::take(run); if r.is_empty() { region } else if white { put(&region, &r, OverlayRule::Union) } else { less(&region, &r) } };
        for n in nodes {
            match n {
                Node::Path(p) => {
                    let f = p.paint.fill.as_ref().unwrap_or(fill);
                    let mut a = area(&p.d, &mul(m, &p.m), p.paint.evenodd);
                    for c in clips { a = both(&a, c) }
                    let w = !matches!(&**f, "#000" | "black" | "#000000");
                    if w != white { region = close(region, &mut run, white); white = w }
                    run.extend(a);
                }
                Node::Group(g) => {
                    region = close(region, &mut run, white);
                    let (mm, f) = (mul(m, &g.m), g.fill.as_ref().unwrap_or(fill).clone());
                    let mut cl = clips.to_vec();
                    if let Some(c) = &g.clip { cl.extend(self.clip_ref(c, &mm)) }
                    region = if g.grow.is_empty() { self.painted(&g.kids, &mm, &f, &cl, region) } else {
                        let mut got = self.painted(&g.kids, &mm, &f, &cl, vec![]);
                        for by in &g.grow { got = grow(&got, *by) }
                        put(&region, &got, OverlayRule::Union)
                    };
                }
                Node::Ring { .. } => {}
            }
        }
        close(region, &mut run, white)
    }

    fn walk(&mut self, nodes: &[Node], m: &M, state: &State, out: &mut Vec<Leaf>) {
        for n in nodes {
            let opacity = match n { Node::Path(p) => p.paint.opacity.unwrap_or(1.0), Node::Group(g) => g.opacity, Node::Ring { .. } => 1.0 };
            if opacity <= 0.002 { continue }
            if opacity < 1.0 {
                let mut whole = Vec::new();
                self.draw(n, m, state, &mut whole);
                if whole.len() > 1 { whole = apart(whole) }
                out.extend(whole.into_iter().map(|l| Leaf { alpha: l.alpha * opacity, ..l }));
            } else { self.draw(n, m, state, out) }
        }
    }

    fn draw(&mut self, n: &Node, m: &M, state: &State, out: &mut Vec<Leaf>) {
        match n {
            Node::Group(g) => {
                let (mm, mut s) = (mul(m, &g.m), state.clone());
                if g.fill.is_some() { s.fill = g.fill.clone() }
                if s.what.is_none() { s.what = g.what.clone() }
                if let Some(c) = &g.clip { s.clips.extend(self.clip_ref(c, &mm)) }
                match g.mask.as_deref() {
                    Some(Mask::Fade(a, b, d)) => { s.fade = Some((ap(&mm, *a), ap(&mm, *b))); s.clips.push(Arc::new(area(d, &mm, false))) }
                    Some(Mask::Drawn(nodes)) => { let a = self.painted(nodes, &mm, &"black".into(), &[], vec![]); s.clips.push(Arc::new(a)) }
                    None => {}
                }
                self.walk(&g.kids, &mm, &s, out);
            }
            Node::Ring { of, width, alpha } => {
                let key = (Arc::as_ptr(of) as usize, width.to_bits());
                let ring = match self.rings.get(&key) { Some(r) => r.clone(), None => {
                    let mut leaves = Vec::new();
                    self.walk(of, m, &State::default(), &mut leaves);
                    let body = tidy(&leaves.iter().flat_map(Leaf::area).collect(), false);
                    let r = Arc::new(less(&grow(&body, *width), &body));
                    self.rings.insert(key, r.clone());
                    r
                } };
                self.leaf(Leaf { shape: Outline::Flat(ring.to_vec()), fill: "#000".into(), alpha: *alpha, line: None, what: None }, state, out);
            }
            Node::Path(p) => {
                let (mm, paint) = (mul(m, &p.m), &p.paint);
                let shape = |evenodd| Outline::Drawn(p.d.clone(), mm, evenodd);
                let fill = paint.fill.clone().or(state.fill.clone()).unwrap_or_else(|| "black".into());
                if &*fill != "none" { self.leaf(Leaf { shape: shape(paint.evenodd), fill, alpha: paint.fill_opacity.unwrap_or(1.0), line: None, what: None }, state, out) }
                if let Some(c) = paint.stroke.as_ref().filter(|c| &***c != "none") {
                    let width = paint.width.unwrap_or(1.0) * (mm[0] * mm[3] - mm[1] * mm[2]).abs().sqrt();
                    let shape = if state.clips.is_empty() { shape(false) } else { Outline::Flat(stroked(&p.d, &mm, width)) };
                    let line = state.clips.is_empty().then_some(width);
                    self.leaf(Leaf { shape, fill: c.clone(), alpha: paint.stroke_opacity.unwrap_or(1.0), line, what: None }, state, out);
                }
            }
        }
    }

    fn leaf(&mut self, mut leaf: Leaf, s: &State, out: &mut Vec<Leaf>) {
        leaf.what = s.what.clone();
        if !s.clips.is_empty() || s.fade.is_some() {
            let mut a = leaf.area();
            let whole = size(&a);
            for c in &s.clips {
                let cut = both(&a, c);
                // (a clip that takes nothing leaves the shape as it is drawn)
                if (size(&cut) - size(&a)).abs() > (1e-4 * whole).max(2e-3) { leaf.shape = Outline::Flat(cut.clone()); a = cut }
            }
            if let Some((p, q)) = s.fade {
                let (along, n) = ([q[0] - p[0], q[1] - p[1]], hyp(p, q).max(1e-6));
                let (far, side) = (1000.0 / n, [-along[1] * 1000.0 / n, along[0] * 1000.0 / n]);
                for i in 0..FADE_BANDS {
                    let at = |t: f64, s: f64| [p[0] + along[0] * t + side[0] * s, p[1] + along[1] * t + side[1] * s];
                    let (u, v) = (i as f64 / FADE_BANDS as f64, if i + 1 < FADE_BANDS { (i + 1) as f64 / FADE_BANDS as f64 } else { far });
                    let band = tidy(&vec![vec![at(u, -1.0), at(u, 1.0), at(v, 1.0), at(v, -1.0)]], false);
                    out.push(Leaf { shape: Outline::Flat(both(&a, &band)), alpha: leaf.alpha * (i as f64 + 0.5) / FADE_BANDS as f64, ..leaf.clone() });
                }
                return;
            }
        }
        out.push(leaf);
    }
}

/// apart: a group's shapes with nothing of one under another, so its opacity can be given to each.
fn apart(leaves: Vec<Leaf>) -> Vec<Leaf> {
    let (mut out, mut cover): (Vec<Leaf>, Area) = (vec![], vec![]);
    for leaf in leaves.into_iter().rev() {
        let whole = leaf.area();
        let seen = less(&whole, &cover);
        let hidden = size(&whole) - size(&seen) > 2e-3;
        if leaf.alpha >= 0.999 { cover = if cover.is_empty() { whole } else { put(&cover, &whole, OverlayRule::Union) } }
        out.push(if hidden { Leaf { shape: Outline::Flat(seen), line: None, ..leaf } } else { leaf });
    }
    out.reverse();
    out
}

fn merged(leaves: Vec<Leaf>) -> Vec<Leaf> {
    let mut out: Vec<Leaf> = Vec::new();
    let mut run: Vec<Leaf> = Vec::new();
    let close = |run: &mut Vec<Leaf>, out: &mut Vec<Leaf>| {
        if run.len() < 2 { out.append(run); return }
        let shape = Outline::Flat(tidy(&run.iter().flat_map(Leaf::area).collect(), false));
        out.extend(run.drain(..).next().map(|l| Leaf { shape, ..l }));
    };
    for leaf in leaves {
        if matches!(&leaf.shape, Outline::Flat(a) if a.is_empty()) { continue }
        let on = run.last().is_some_and(|l| leaf.what.is_some() && l.what == leaf.what && l.fill == leaf.fill && l.line.is_none() && leaf.line.is_none() && l.alpha.min(leaf.alpha) >= 0.999);
        if !on { close(&mut run, &mut out) }
        run.push(leaf);
    }
    close(&mut run, &mut out);
    out
}

/// A shape's outlines as the engine draws them: each point with its two handles, and whether it is closed.
pub fn subs(shape: &Outline) -> Vec<(Vec<[f32; 6]>, bool)> {
    let corner = |p: P| [p[0] as f32, p[1] as f32, p[0] as f32, p[1] as f32, p[0] as f32, p[1] as f32];
    match shape {
        Outline::Flat(a) => a.iter().filter(|r| r.len() > 2 && size(&vec![r.to_vec()]) > SLIVER).map(|r| (r.iter().map(|p| corner(*p)).collect(), true)).collect(),
        Outline::Drawn(d, m, _) => {
            let mut out: Vec<(Vec<[f32; 6]>, bool)> = Vec::new();
            let mut at = [0.0; 2];
            for s in d.iter() {
                let s = s.map(&mut |p| ap(m, p));
                let curve = |r: &mut Vec<[f32; 6]>, a: P, b: P, c: P| { if let Some(l) = r.last_mut() { (l[4], l[5]) = (a[0] as f32, a[1] as f32) } let mut p = corner(c); (p[2], p[3]) = (b[0] as f32, b[1] as f32); r.push(p) };
                if let Seg::M(p) = s { out.push((vec![corner(p)], false)); at = p; continue }
                let Some((r, closed)) = out.last_mut() else { continue };
                match s {
                    Seg::L(p) => { r.push(corner(p)); at = p }
                    Seg::Q(b, c) => { let (a, b2) = (mix(at, b, 2.0 / 3.0), mix(c, b, 2.0 / 3.0)); curve(r, a, b2, c); at = c }
                    Seg::C(a, b, c) => { curve(r, a, b, c); at = c }
                    Seg::Z => {
                        *closed = true;
                        let (a, z) = (r[0], r[r.len() - 1]);
                        if r.len() > 1 && (a[0] - z[0]).hypot(a[1] - z[1]) < 1e-4 { (r[0][2], r[0][3]) = (z[2], z[3]); r.pop(); }
                    }
                    Seg::M(_) => {}
                }
            }
            out.retain(|r| r.0.len() > 1);
            out
        }
    }
}

#[cfg(test)]
pub(super) mod test {
    use super::*;
    /// How far two frames' leaves are apart: what differs, or the widest strip between two outlines. A crumb (of less than
    /// a pixel of the studio's canvas) one of them has alone is passed over.
    pub fn apart_by(ours: &[Leaf], page: &[Leaf]) -> Result<f64, String> {
        const CRUMB: f64 = 0.15;
        let seen = |l: &&Leaf| l.alpha > 2e-3 && (l.line.is_some() || size(&l.area()) > 5e-3);
        let (ours, page): (Vec<_>, Vec<_>) = (ours.iter().filter(seen).collect(), page.iter().filter(seen).collect());
        let told = |l: Option<&&Leaf>| l.map_or("nothing".into(), |l| { let b = bounds(l.area().into_iter().flatten()); format!("{:?} {} {:.2} {:?} [{:.2} {:.2} {:.2} {:.2}]", l.what, l.fill, l.alpha, l.line, b[0], b[1], b[2], b[3]) });
        let round = |r: &Vec<P>| (0..r.len()).map(|k| hyp(r[k], r[(k + 1) % r.len()])).sum::<f64>();
        let (mut worst, mut i, mut j): (f64, usize, usize) = (0.0, 0, 0);
        while i < ours.len() || j < page.len() {
            let (a, b) = (ours.get(i), page.get(j));
            let area = |l: Option<&&Leaf>| l.map_or(vec![], |l| l.area());
            let (p, q) = (area(a), area(b));
            let off = p.overlay(&q, OverlayRule::Xor, FillRule::NonZero);
            let thick = off.iter().map(|s| 2.0 * size(s) / s.iter().map(round).sum::<f64>().max(1e-9)).fold(0.0, f64::max);
            let off = size(&off.into_iter().flatten().collect());
            let alike = a.zip(b).is_some_and(|(a, b)| a.fill.eq_ignore_ascii_case(&b.fill) && a.what == b.what && (a.alpha - b.alpha).abs() < 2e-3 && a.line.is_some() == b.line.is_some());
            if alike && (off < 0.5 || thick < 0.08) { worst = worst.max(thick.min(off)); i += 1; j += 1; continue }
            let crumb = |l: Option<&&Leaf>, a: &Area| l.is_some_and(|l| l.line.is_none() && size(a) < CRUMB);
            if crumb(a, &p) { i += 1; continue }
            if crumb(b, &q) { j += 1; continue }
            return Err(format!("shape {i}: {} | page: {} (off {off:.3}, {thick:.3} thick)", told(a), told(b)));
        }
        Ok(worst)
    }

    #[test]
    fn a_shape_grows_and_thins_by_as_much() {
        // (both ways round, with points on one another; a hole grows the other way)
        for ring in [vec![[0.0, 0.0], [10.0, 0.0], [10.0, 1e-6], [10.0, 10.0], [0.0, 10.0]], vec![[0.0, 10.0], [10.0, 10.0], [10.0, 0.0], [5.0, 0.0], [0.0, 0.0]]] {
            let a = vec![ring];
            assert!((size(&grow(&a, 1.0)) - 144.0).abs() < 1e-3, "{}", size(&grow(&a, 1.0)));
            assert!((size(&grow(&a, -1.0)) - 64.0).abs() < 1e-3);
            assert!((size(&grow(&less(&a, &vec![vec![[4.0, 4.0], [6.0, 4.0], [6.0, 6.0], [4.0, 6.0]]]), -1.0)) - 48.0).abs() < 1e-3);
            assert!(grow(&a, -5.1).is_empty());
        }
    }
}
