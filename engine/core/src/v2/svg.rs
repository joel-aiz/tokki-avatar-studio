//! The drawing the bent body is made as: the page's SVG as a tree (groups with clips and masks, painted paths), and the
//! reader of the items' own markup.
use std::collections::HashMap;
use std::sync::Arc;

pub type P = [f64; 2];
/// [a, b, c, d, e, f]: x' = a x + c y + e, y' = b x + d y + f.
pub type M = [f64; 6];
pub const ID: M = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0];

pub fn mul(m: &M, n: &M) -> M {
    [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
     m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]]
}
pub fn inv(m: &M) -> M {
    let det = m[0] * m[3] - m[1] * m[2];
    let (a, b, c, d) = (m[3] / det, -m[1] / det, -m[2] / det, m[0] / det);
    [a, b, c, d, -(a * m[4] + c * m[5]), -(b * m[4] + d * m[5])]
}
pub fn tr(x: f64, y: f64) -> M { [1.0, 0.0, 0.0, 1.0, x, y] }
pub fn rot_at(deg: f64, p: P) -> M {
    let (s, c) = deg.to_radians().sin_cos();
    mul(&tr(p[0], p[1]), &mul(&[c, s, -s, c, 0.0, 0.0], &tr(-p[0], -p[1])))
}
pub fn ap(m: &M, p: P) -> P { [m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5]] }
pub fn mix(a: P, b: P, t: f64) -> P { [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t] }
pub fn hyp(a: P, b: P) -> f64 { (b[0] - a[0]).hypot(b[1] - a[1]) }
/// 0..1 eased at both ends
pub fn ease(v: f64) -> f64 { let c = v.clamp(0.0, 1.0); c * c * (3.0 - 2.0 * c) }

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Seg { M(P), L(P), Q(P, P), C(P, P, P), Z }
impl Seg {
    pub fn map(&self, f: &mut impl FnMut(P) -> P) -> Seg {
        match *self { Seg::M(a) => Seg::M(f(a)), Seg::L(a) => Seg::L(f(a)), Seg::Q(a, b) => Seg::Q(f(a), f(b)), Seg::C(a, b, c) => Seg::C(f(a), f(b), f(c)), Seg::Z => Seg::Z }
    }
}
pub type D = Arc<Vec<Seg>>;

pub fn poly(points: &[P]) -> D {
    let mut out: Vec<Seg> = points.iter().map(|p| Seg::L(*p)).collect();
    if let Some(first) = points.first() { out[0] = Seg::M(*first) }
    out.push(Seg::Z);
    Arc::new(out)
}
/// Every point written in a path, handles too (what the page reads with a regular expression).
pub fn points(d: &[Seg]) -> Vec<P> {
    let mut out = Vec::new();
    for s in d { s.map(&mut |p| { out.push(p); p }); }
    out
}
/// The points of each subpath.
pub fn rings(d: &[Seg]) -> Vec<Vec<P>> {
    let mut out: Vec<Vec<P>> = Vec::new();
    for s in d {
        if matches!(s, Seg::M(_)) { out.push(Vec::new()) }
        if let Some(r) = out.last_mut() { s.map(&mut |p| { r.push(p); p }); }
    }
    out
}
/// [x0, y0, x1, y1]
pub fn bounds(p: impl IntoIterator<Item = P>) -> [f64; 4] {
    p.into_iter().fold([f64::INFINITY, f64::INFINITY, f64::NEG_INFINITY, f64::NEG_INFINITY],
                       |b, p| [b[0].min(p[0]), b[1].min(p[1]), b[2].max(p[0]), b[3].max(p[1])])
}

/// An SVG arc as curves.
pub fn arc(from: P, rx: f64, ry: f64, turn: f64, large: bool, sweep: bool, to: P, out: &mut Vec<Seg>) {
    let (mut rx, mut ry) = (rx.abs(), ry.abs());
    if rx < 1e-9 || ry < 1e-9 || hyp(from, to) < 1e-12 { return out.push(Seg::L(to)) }
    let (s, c) = turn.to_radians().sin_cos();
    let (dx, dy) = ((from[0] - to[0]) / 2.0, (from[1] - to[1]) / 2.0);
    let (x, y) = (c * dx + s * dy, -s * dx + c * dy);
    let over = (x / rx).powi(2) + (y / ry).powi(2);
    if over > 1.0 { rx *= over.sqrt(); ry *= over.sqrt() }
    let left = ((rx * ry).powi(2) - (rx * y).powi(2) - (ry * x).powi(2)).max(0.0) / ((rx * y).powi(2) + (ry * x).powi(2));
    let k = if large == sweep { -left.sqrt() } else { left.sqrt() };
    let (cx, cy) = (k * rx * y / ry, -k * ry * x / rx);
    let mid = [c * cx - s * cy + (from[0] + to[0]) / 2.0, s * cx + c * cy + (from[1] + to[1]) / 2.0];
    let a0 = ((y - cy) / ry).atan2((x - cx) / rx);
    let mut da = ((-y - cy) / ry).atan2((-x - cx) / rx) - a0;
    if sweep && da < 0.0 { da += std::f64::consts::TAU } else if !sweep && da > 0.0 { da -= std::f64::consts::TAU }
    let n = (da.abs() / std::f64::consts::FRAC_PI_2 * 2.0 - 1e-9).ceil().max(1.0);
    let (step, h) = (da / n, 4.0 / 3.0 * (da / n / 4.0).tan());
    let at = |u: f64, v: f64| [mid[0] + c * rx * u - s * ry * v, mid[1] + s * rx * u + c * ry * v];
    for i in 0..n as usize {
        let ((s0, c0), (s1, c1)) = ((a0 + step * i as f64).sin_cos(), (a0 + step * (i + 1) as f64).sin_cos());
        let end = if i + 1 == n as usize { to } else { at(c1, s1) };
        out.push(Seg::C(at(c0 - h * s0, s0 + h * c0), at(c1 + h * s1, s1 - h * c1), end));
    }
}

fn numbers(s: &str) -> Option<Vec<f64>> {
    let (b, mut out, mut i) = (s.as_bytes(), Vec::new(), 0);
    while i < b.len() {
        if matches!(b[i], b' ' | b',' | b'\n' | b'\t' | b'\r') { i += 1; continue }
        let from = i;
        if matches!(b[i], b'-' | b'+') { i += 1 }
        let mut dot = false;
        while i < b.len() && (b[i].is_ascii_digit() || (b[i] == b'.' && !dot)) { dot |= b[i] == b'.'; i += 1 }
        if i < b.len() && b[i] == b'e' {
            i += 1;
            if i < b.len() && matches!(b[i], b'-' | b'+') { i += 1 }
            while i < b.len() && b[i].is_ascii_digit() { i += 1 }
        }
        out.push(s.get(from..i)?.parse().ok().filter(|v: &f64| v.is_finite() && v.abs() < 1e6)?);
    }
    Some(out)
}

/// A path's data, absolute.
pub fn path(d: &str) -> Option<Vec<Seg>> {
    let (mut out, mut cur, mut start, mut back) = (Vec::new(), [0.0, 0.0], [0.0, 0.0], None);
    let mut at = 0;
    let is = |c: u8| b"MLHVCSQTAZmlhvcsqtaz".contains(&c);
    let b = d.as_bytes();
    while at < b.len() {
        if b[at].is_ascii_whitespace() { at += 1; continue }
        if !is(b[at]) { return None }
        let (cmd, from) = (b[at], at + 1);
        at = from;
        while at < b.len() && !is(b[at]) { at += 1 }
        let (up, rel) = (cmd.to_ascii_uppercase(), cmd.is_ascii_lowercase());
        if up == b'Z' { out.push(Seg::Z); cur = start; back = None; continue }
        let v = numbers(d.get(from..at)?)?;
        let size = match up { b'M' | b'L' | b'T' => 2, b'H' | b'V' => 1, b'C' => 6, b'A' => 7, _ => 4 };
        if v.is_empty() || v.len() % size != 0 { return None }
        for (i, n) in v.chunks(size).enumerate() {
            let o = if rel { cur } else { [0.0, 0.0] };
            let p = |k: usize| [n[k] + o[0], n[k + 1] + o[1]];
            let mut handle = None;
            match up {
                b'M' if i == 0 => { cur = p(0); start = cur; out.push(Seg::M(cur)) }
                b'M' | b'L' => { cur = p(0); out.push(Seg::L(cur)) }
                b'H' => { cur = [n[0] + o[0], cur[1]]; out.push(Seg::L(cur)) }
                b'V' => { cur = [cur[0], n[0] + o[1]]; out.push(Seg::L(cur)) }
                b'C' => { out.push(Seg::C(p(0), p(2), p(4))); handle = Some(p(2)); cur = p(4) }
                b'S' => {
                    let h = back.map_or(cur, |h: P| [2.0 * cur[0] - h[0], 2.0 * cur[1] - h[1]]);
                    out.push(Seg::C(h, p(0), p(2))); handle = Some(p(0)); cur = p(2)
                }
                b'Q' => { out.push(Seg::Q(p(0), p(2))); cur = p(2) }
                b'A' => { let to = p(5); arc(cur, n[0], n[1], n[2], n[3] != 0.0, n[4] != 0.0, to, &mut out); cur = to }
                _ => return None, // (T: no item writes one)
            }
            back = handle;
        }
    }
    matches!(out.first(), Some(Seg::M(_)) | None).then_some(out)
}

pub const SKIN: &str = "#F39F8D";

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Paint {
    pub fill: Option<Arc<str>>,
    pub fill_opacity: Option<f64>,
    pub opacity: Option<f64>,
    pub stroke: Option<Arc<str>>,
    pub stroke_opacity: Option<f64>,
    pub width: Option<f64>,
    pub round: bool,
    pub evenodd: bool,
}
impl Paint {
    pub fn fill(c: &str) -> Paint { Paint { fill: Some(c.into()), ..Paint::default() } }
    pub fn clear(&self) -> bool { [self.fill_opacity, self.opacity].iter().flatten().any(|v| *v < 1.0) }
    pub fn skin(&self) -> bool { self.fill.as_deref() == Some(SKIN) }
}
/// What a piece is, for the parts of the drawing that look for it (the page's data- attributes).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash)]
pub struct Tag { pub seam: bool, pub band: bool, pub outline: bool, pub edge: Option<usize>, pub side: Option<usize> }

#[derive(Clone, Debug)]
pub struct Path { pub d: D, pub m: M, pub paint: Paint, pub tag: Tag }
impl Path {
    pub fn new(d: D, paint: Paint) -> Path { Path { d, m: ID, paint, tag: Tag::default() } }
    /// drawn in another space (`m` before its own place)
    pub fn put(&self, m: &M) -> Path { Path { m: mul(m, &self.m), ..self.clone() } }
}

/// A clip: its shapes, united (in the space of what it cuts), and cut by another.
#[derive(Clone, Debug, Default)]
pub struct Clip { pub shapes: Vec<(D, M, bool)>, pub and: Option<Arc<Clip>> }
impl Clip {
    pub fn of(d: D) -> Arc<Clip> { Arc::new(Clip { shapes: vec![(d, ID, false)], and: None }) }
    /// all but the rings (each in the same even-odd path, as the page's)
    pub fn without(rings: &[Vec<P>]) -> Arc<Clip> {
        let mut d = path("M-1000 -1000H2000V2000H-1000Z").unwrap_or_default();
        for r in rings { d.extend(poly(r).iter()) }
        Arc::new(Clip { shapes: vec![(Arc::new(d), ID, true)], and: None })
    }
}
/// A clip worked out later in the frame than what it cuts is made: by the arm's half, its band, its side's edge.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Name { Cap(usize), Band(usize), Edge(usize) }
#[derive(Clone, Debug)]
pub enum ClipRef { Here(Arc<Clip>), Named(Name) }

#[derive(Clone, Debug)]
pub enum Mask {
    /// clear to whole from the first point to the second, within the outline
    Fade(P, P, D),
    /// what the nodes leave white
    Drawn(Vec<Node>),
}

#[derive(Clone, Debug)]
pub struct Group {
    pub m: M,
    pub clip: Option<ClipRef>,
    pub mask: Option<Arc<Mask>>,
    pub opacity: f64,
    /// what it is (data-v2): neighbours of one paint in one are drawn as one shape
    pub what: Option<Arc<str>>,
    pub fill: Option<Arc<str>>,
    /// grown (or, below 0, thinned) by each of these in turn: only in a mask
    pub grow: Vec<f64>,
    /// the halves' paints turned from the other half of the arm (capsTurned)
    pub turned: bool,
    pub kids: Vec<Node>,
}
impl Default for Group {
    fn default() -> Group { Group { m: ID, clip: None, mask: None, opacity: 1.0, what: None, fill: None, grow: vec![], turned: false, kids: vec![] } }
}

#[derive(Clone, Debug)]
pub enum Node {
    Path(Path),
    Group(Box<Group>),
    /// a line `width` wide round the outside of what is drawn by `of`, black of this opacity
    Ring { of: Arc<Vec<Node>>, width: f64, alpha: f64 },
}
pub type Nodes = Vec<Node>;

pub fn group(g: Group) -> Node { Node::Group(Box::new(g)) }
pub fn at(m: &M, kids: Nodes) -> Node { group(Group { m: *m, kids, ..Group::default() }) }
pub fn clipped(clip: Arc<Clip>, kids: Nodes) -> Node { group(Group { clip: Some(ClipRef::Here(clip)), kids, ..Group::default() }) }
pub fn named(name: Name, kids: Nodes) -> Node { group(Group { clip: Some(ClipRef::Named(name)), kids, ..Group::default() }) }

/// The paths as a clip's shapes, each put by `m` first (a group in a clip is not drawn: SVG).
pub fn shapes<'a>(nodes: &'a [Node], m: &'a M) -> impl Iterator<Item = (D, M, bool)> + 'a {
    nodes.iter().filter_map(move |n| match n { Node::Path(p) => Some((p.d.clone(), mul(m, &p.m), false)), _ => None })
}
/// Each path changed (or taken out), however deep.
pub fn each_path(nodes: &[Node], f: &mut dyn FnMut(&Path) -> Nodes) -> Nodes {
    nodes.iter().flat_map(|n| match n {
        Node::Path(p) => f(p),
        Node::Group(g) => vec![group(Group { kids: each_path(&g.kids, f), ..(**g).clone() })],
        other => vec![other.clone()],
    }).collect()
}
/// Every path, with the place of its groups.
pub fn all_paths(nodes: &[Node], m: &M, f: &mut dyn FnMut(&Path, &M)) {
    for n in nodes {
        match n { Node::Path(p) => f(p, &mul(m, &p.m)), Node::Group(g) => all_paths(&g.kids, &mul(m, &g.m), f), Node::Ring { .. } => {} }
    }
}

// ---------------------------------------------------------------- reading markup
struct El<'a> { tag: &'a str, at: HashMap<&'a str, &'a str>, kids: Vec<El<'a>> }

fn elements(s: &str) -> Option<Vec<El<'_>>> {
    let mut open: Vec<El> = vec![El { tag: "", at: HashMap::new(), kids: vec![] }];
    let mut rest = s;
    while let Some(i) = rest.find('<') {
        rest = &rest[i + 1..];
        if let Some(r) = rest.strip_prefix('/') {
            let done = open.pop()?;
            let end = r.find('>')?;
            if r[..end].trim() != done.tag { return None }
            open.last_mut()?.kids.push(done);
            rest = &r[end + 1..];
            continue;
        }
        let end = rest.find(|c: char| c.is_whitespace() || c == '>' || c == '/')?;
        let mut el = El { tag: &rest[..end], at: HashMap::new(), kids: vec![] };
        if el.tag.is_empty() || el.tag.starts_with(['!', '?']) { return None }
        rest = &rest[end..];
        loop {
            rest = rest.trim_start();
            if let Some(r) = rest.strip_prefix("/>") { rest = r; open.last_mut()?.kids.push(el); break }
            if let Some(r) = rest.strip_prefix('>') { rest = r; open.push(el); if open.len() > 64 { return None } break }
            let eq = rest.find('=')?;
            let name = rest[..eq].trim();
            rest = rest[eq + 1..].strip_prefix('"')?;
            let to = rest.find('"')?;
            el.at.insert(name, &rest[..to]);
            rest = &rest[to + 1..];
        }
    }
    (open.len() == 1).then(|| open.remove(0).kids)
}

fn transform(s: Option<&&str>) -> Option<M> {
    let (mut m, mut rest) = (ID, match s { Some(s) => s.trim(), None => return Some(ID) });
    while !rest.is_empty() {
        let (a, b) = (rest.find('(')?, rest.find(')')?);
        let v = numbers(rest.get(a + 1..b)?)?;
        let n = match (rest[..a].trim(), v.len()) {
            ("matrix", 6) => [v[0], v[1], v[2], v[3], v[4], v[5]],
            ("translate", 1) => tr(v[0], 0.0),
            ("translate", 2) => tr(v[0], v[1]),
            ("scale", 1) => [v[0], 0.0, 0.0, v[0], 0.0, 0.0],
            ("scale", 2) => [v[0], 0.0, 0.0, v[1], 0.0, 0.0],
            ("rotate", 1) => rot_at(v[0], [0.0, 0.0]),
            ("rotate", 3) => rot_at(v[0], [v[1], v[2]]),
            _ => return None,
        };
        m = mul(&m, &n);
        rest = rest[b + 1..].trim_start_matches([' ', ',']);
    }
    Some(m)
}

fn outline(e: &El) -> Option<Vec<Seg>> {
    let n = |k: &str| e.at.get(k).map_or(Some(0.0), |v| v.parse::<f64>().ok().filter(|v| v.is_finite() && v.abs() < 1e6));
    match e.tag {
        "path" => path(e.at.get("d")?),
        "rect" => {
            let (x, y, w, h) = (n("x")?, n("y")?, n("width")?, n("height")?);
            let (rx, ry) = (n("rx")?, n("ry")?);
            let (rx, ry) = ((if rx != 0.0 { rx } else { ry }).min(w / 2.0), (if ry != 0.0 { ry } else { rx }).min(h / 2.0));
            let mut o = vec![Seg::M([x + rx, y])];
            for (line, corner) in [([x + w - rx, y], [x + w, y + ry]), ([x + w, y + h - ry], [x + w - rx, y + h]), ([x + rx, y + h], [x, y + h - ry]), ([x, y + ry], [x + rx, y])] {
                o.push(Seg::L(line));
                if rx > 0.0 { arc(line, rx, ry, 0.0, false, true, corner, &mut o) }
            }
            o.push(Seg::Z);
            Some(o)
        }
        "circle" | "ellipse" => {
            let (cx, cy) = (n("cx")?, n("cy")?);
            let (rx, ry) = if e.tag == "circle" { (n("r")?, n("r")?) } else { (n("rx")?, n("ry")?) };
            Some(ellipse(cx, cy, rx, ry))
        }
        _ => None,
    }
}
pub fn ellipse(cx: f64, cy: f64, rx: f64, ry: f64) -> Vec<Seg> {
    let mut o = vec![Seg::M([cx - rx, cy])];
    arc([cx - rx, cy], rx, ry, 0.0, false, true, [cx + rx, cy], &mut o);
    arc([cx + rx, cy], rx, ry, 0.0, false, true, [cx - rx, cy], &mut o);
    o.push(Seg::Z);
    o
}

struct Reader<'a, 'b> { ids: HashMap<&'a str, &'b El<'a>> }
impl<'a, 'b> Reader<'a, 'b> {
    fn index(&mut self, els: &'b [El<'a>]) {
        for e in els {
            if let Some(id) = e.at.get("id") { self.ids.entry(id).or_insert(e); }
            self.index(&e.kids);
        }
    }
    fn found(&self, v: &str) -> Option<&'b El<'a>> {
        self.ids.get(v.trim_start_matches("url(").trim_end_matches(')').trim_start_matches('#')).copied()
    }
    fn clip(&self, v: Option<&&str>, deep: usize) -> Option<Option<Arc<Clip>>> {
        let Some(v) = v else { return Some(None) };
        let e = self.found(v).filter(|_| deep < 8)?;
        let shapes = e.kids.iter().filter(|c| c.tag != "g")
            .map(|c| Some((Arc::new(outline(c)?), transform(c.at.get("transform"))?, c.at.get("clip-rule") == Some(&"evenodd")))).collect::<Option<_>>()?;
        Some(Some(Arc::new(Clip { shapes, and: self.clip(e.at.get("clip-path"), deep + 1)? })))
    }
    fn mask(&self, v: Option<&&str>, deep: usize) -> Option<Option<Arc<Mask>>> {
        let Some(v) = v else { return Some(None) };
        let e = self.found(v).filter(|_| deep < 8)?;
        if let [only] = &e.kids[..] {
            if let Some(g) = only.at.get("fill").filter(|f| f.starts_with("url")) {
                let g = self.found(g)?;
                let n = |k: &str| g.at.get(k)?.parse::<f64>().ok();
                return Some(Some(Arc::new(Mask::Fade([n("x1")?, n("y1")?], [n("x2")?, n("y2")?], Arc::new(outline(only)?)))));
            }
        }
        Some(Some(Arc::new(Mask::Drawn(self.nodes(&e.kids, deep + 1)?))))
    }
    fn nodes(&self, els: &[El<'a>], deep: usize) -> Option<Nodes> {
        let mut out = Vec::new();
        for e in els {
            let (get, num) = (|k: &str| e.at.get(k).map(|v| Arc::<str>::from(*v)), |k: &str| match e.at.get(k) { Some(v) => v.parse::<f64>().ok().map(Some), None => Some(None) });
            let (clip, mask, m) = (self.clip(e.at.get("clip-path"), deep)?.map(ClipRef::Here), self.mask(e.at.get("mask"), deep)?, transform(e.at.get("transform"))?);
            match e.tag {
                "defs" | "clipPath" | "mask" | "filter" | "linearGradient" => {}
                "g" => {
                    let grow = match e.at.get("filter") {
                        None => vec![],
                        Some(f) => self.found(f)?.kids.iter().map(|x| {
                            let r = x.at.get("radius")?.parse::<f64>().ok()?;
                            (x.tag == "feMorphology").then_some(if x.at.get("operator") == Some(&"dilate") { r } else { -r })
                        }).collect::<Option<_>>()?,
                    };
                    out.push(group(Group { m, clip, mask, opacity: num("opacity")?.unwrap_or(1.0), what: get("data-v2"), fill: get("fill"), grow, turned: false, kids: self.nodes(&e.kids, deep)? }));
                }
                "use" => {
                    let (f, of) = (self.found(e.at.get("filter")?)?, self.found(e.at.get("href")?)?);
                    let flood = f.kids.iter().find(|x| x.tag == "feFlood")?;
                    out.push(Node::Ring { of: Arc::new(self.nodes(std::slice::from_ref(of), deep + 1)?), width: f.kids.first()?.at.get("radius")?.parse().ok()?, alpha: flood.at.get("flood-opacity")?.parse().ok()? });
                }
                _ => {
                    let side = |k: &str| match e.at.get(k) { Some(&"L") => Some(0), Some(&"R") => Some(1), _ => None };
                    let paint = Paint { fill: get("fill"), fill_opacity: num("fill-opacity")?, opacity: num("opacity")?, stroke: get("stroke"), stroke_opacity: num("stroke-opacity")?,
                                        width: num("stroke-width")?, round: e.at.get("stroke-linecap") == Some(&"round"), evenodd: e.at.get("fill-rule") == Some(&"evenodd") };
                    let tag = Tag { seam: e.at.contains_key("data-seam"), band: e.at.contains_key("data-band"), outline: e.at.contains_key("data-outline"), edge: side("data-edge"), side: side("data-side") };
                    let what = get("data-v2");
                    let own = Path { d: Arc::new(outline(e)?), m, paint, tag };
                    // (a clip is in the space its path's own place makes)
                    out.push(if clip.is_some() || mask.is_some() || what.is_some() {
                        group(Group { clip, mask, what, m, kids: vec![Node::Path(Path { m: ID, ..own })], ..Group::default() })
                    } else { Node::Path(own) });
                }
            }
        }
        Some(out)
    }
}

/// Markup as the page writes it (g, path, rect, circle, ellipse; its clips, masks and the outline filter), or None.
pub fn read(markup: &str) -> Option<Nodes> {
    let els = elements(markup)?;
    let mut r = Reader { ids: HashMap::new() };
    r.index(&els);
    r.nodes(&els, 0)
}
