//! The clothes of parts v2 bent by the engine itself, as those of v1 are: the kit (the skeleton, its motions, the body's own
//! skin: one file for all) and an item's drawing (a file each), as tools/pose_rig_lab/v2_kit.js writes them. The page
//! (tools/pose_rig_lab/page.html) is what this must draw alike: docs/parts-v2.md 「엔진이 직접 그리기」.
mod bend;
mod draw;
mod flat;
mod item;
mod rig;
mod svg;

use crate::EngineError;
use item::*;
use rig::*;
use serde::Deserialize;
use std::collections::HashMap;
use std::sync::Arc;
use svg::*;

/// The version of the kit and the items this engine reads.
pub const V2_FORMAT: u32 = 1;
/// A dress whose hem is this low is a long one: its legs barely move.
const DRESS_LONG: f64 = 210.0;

#[derive(Deserialize)]
struct KitFile { format: String, version: u32, fps: f64, #[serde(default, rename = "gripLeft")] grip_left: Vec<String>, #[serde(flatten)] rig: RigFile, body: TopJson, legs: HashMap<String, LegsJson> }
#[derive(Deserialize)]
struct ItemFile { format: String, version: u32, id: String, parts: Parts }
#[derive(Deserialize, Default)]
struct Parts { top: Option<TopJson>, bottom: Option<BottomJson>, shoes: Option<ShoeJson>, socks: Option<ShoeJson>, special: Option<SpecialJson> }
#[derive(Deserialize)]
struct BottomJson { #[serde(flatten)] legs: LegsJson, /** which of the kit's bare legs are under it */ #[serde(default)] skin: String }
#[derive(Deserialize)]
struct ShoeJson {
    #[serde(rename = "L")] l: String, #[serde(rename = "R")] r: String, boot: Option<f64>, #[serde(rename = "bootR")] boot_r: Option<f64>, #[serde(default)] over: bool, fill: Option<String>,
    up: Option<Vec<(f64, String)>>, bend: Option<HashMap<String, String>>,
}
#[derive(Deserialize)]
struct SpecialJson { feet: String, tail: String, body: String, foot: f64, #[serde(default)] over: bool, pivot: Option<P> }

/// What every outfit of parts v2 is put on.
pub struct Kit { rig: Rig, arms: [Arm; 2], joints: [Joints; 2], skin: Placed, legs: HashMap<String, LegsJson>, sample_calf: [Markup; 2], sample_span: [P; 2], pub(crate) fps: f64, /** what both hands hold that is open where the left one is */ pub(crate) grip_left: Vec<String> }

struct Legs { bottom: Leg, skin: Leg }
#[derive(Clone)]
struct Shoe { sides: [Nodes; 2], /** without what is the foot's own skin */ bare: [Nodes; 2], span: [P; 2], boot: Option<f64>, boot_r: Option<f64>, over: bool, fill: Option<Arc<str>>, up: Option<Vec<(f64, Arc<str>)>>, bend: Option<[Arc<Markup>; 2]> }
struct Special { feet: Nodes, tail: Nodes, body: Nodes, foot: f64, over: bool, pivot: P }
/// The clothes put on.
struct Outfit { top: Option<Top>, legs: Option<Legs>, shoe: Option<Shoe>, shoe_is_sock: bool, socks: Option<Shoe>, special: Option<Special>, hold: Hold, hem_rest: bend::Rest }
impl Outfit { fn sock(&self) -> Option<&Shoe> { self.socks.as_ref().filter(|_| !self.shoe_is_sock) } }

fn angle(a: P, b: P) -> f64 { (b[1] - a[1]).atan2(b[0] - a[0]).to_degrees() }
/// A file as it is told, none of its numbers past what a drawing has (a broken one would ask for endless points).
fn told<T: serde::de::DeserializeOwned>(bytes: &[u8]) -> Result<T, EngineError> {
    fn sane(v: &serde_json::Value) -> bool {
        match v {
            serde_json::Value::Number(n) => n.as_f64().is_some_and(|n| n.abs() < 1e6),
            serde_json::Value::Array(a) => a.iter().all(sane),
            serde_json::Value::Object(o) => o.values().all(sane),
            _ => true,
        }
    }
    let v: serde_json::Value = serde_json::from_slice(bytes).map_err(|e| bad(&e.to_string()))?;
    if !sane(&v) { return Err(bad("a number out of range")) }
    serde_json::from_value(v).map_err(|e| bad(&e.to_string()))
}
fn bad(why: &str) -> EngineError { EngineError::Format(format!("parts v2: {why}")) }
fn checked(format: &str, is: &str, version: u32) -> Result<(), EngineError> {
    if format != is { return Err(bad(&format!("not an {is}"))) }
    if version != V2_FORMAT { return Err(bad(&format!("version {version} (this engine reads {V2_FORMAT})"))) }
    Ok(())
}

/// A drawing across, its curves' own reach and not their handles'.
fn across(nodes: &[Node]) -> P {
    let mut out = [f64::INFINITY, f64::NEG_INFINITY];
    all_paths(nodes, &ID, &mut |p, m| {
        let mut a = 0.0;
        let mut see = |x: f64| out = [out[0].min(x), out[1].max(x)];
        for s in p.d.iter().map(|s| s.map(&mut |q| ap(m, q))) {
            // (where its slope is none: its handles as a square's roots)
            let (b, c, d) = match s { Seg::M(q) | Seg::L(q) => { a = q[0]; see(a); continue } Seg::Z => continue, Seg::Q(q, r) => (a + (q[0] - a) * 2.0 / 3.0, r[0] + (q[0] - r[0]) * 2.0 / 3.0, r[0]), Seg::C(q, r, t) => (q[0], r[0], t[0]) };
            let (k2, k1, k0) = (d - 3.0 * c + 3.0 * b - a, 2.0 * (c - 2.0 * b + a), b - a);
            let root = (k1 * k1 - 4.0 * k2 * k0).max(0.0).sqrt();
            for t in if k2.abs() < 1e-9 { [-k0 / k1, 1.0] } else { [(-k1 + root) / (2.0 * k2), (-k1 - root) / (2.0 * k2)] } {
                if t > 0.0 && t < 1.0 { let u = 1.0 - t; see(u * u * u * a + 3.0 * u * u * t * b + 3.0 * u * t * t * c + t * t * t * d) }
            }
            see(d);
            a = d;
        }
    });
    out
}

impl Shoe {
    fn of(j: &ShoeJson) -> Result<Shoe, String> {
        let sides = [nodes_or_none(&j.l)?, nodes_or_none(&j.r)?];
        let bend = match &j.bend {
            None => None,
            Some(b) => { let of = |s: &str| -> Result<Arc<Markup>, String> {
                let mut paths = vec![];
                all_paths(&nodes_or_none(b.get(s).ok_or("a sock's bend")?)?, &ID, &mut |p, m| paths.push(Path { m: *m, ..p.clone() }));
                Ok(Arc::new(Markup::of(paths)))
            }; Some([of("L")?, of("R")?]) }
        };
        let span = [across(&sides[0]), across(&sides[1])];
        if span.iter().flatten().any(|v| !v.is_finite()) || j.up.as_ref().is_some_and(Vec::is_empty) { return Err("a shoe".into()) }
        Ok(Shoe { bare: [0, 1].map(|s| each_path(&sides[s], &mut |p| if p.paint.skin() { vec![] } else { vec![Node::Path(p.clone())] })), span, sides, boot: j.boot.filter(|b| *b != 0.0), boot_r: j.boot_r, over: j.over,
                  fill: j.fill.as_deref().map(Arc::from), up: j.up.as_ref().map(|u| u.iter().map(|(y, c)| (*y, Arc::from(&**c))).collect()), bend })
    }
    /// a shoe over a sock: the foot's skin in its colour
    fn over_sock(mut self, sock: &Shoe) -> Shoe {
        if let Some(c) = &sock.fill { self.sides = self.sides.map(|n| each_path(&n, &mut |p| vec![Node::Path(if p.paint.skin() { Path { paint: Paint { fill: Some(c.clone()), ..p.paint.clone() }, ..p.clone() } } else { p.clone() })])) }
        self
    }
}

impl Kit {
    pub fn from_json(bytes: &[u8]) -> Result<Kit, EngineError> {
        let f: KitFile = told(bytes)?;
        checked(&f.format, "avatar-v2-kit", f.version)?;
        if !(f.fps.is_finite() && f.fps > 0.0) || !f.legs.contains_key("") { return Err(bad("the kit's fps or legs")) }
        let rig = Rig::of(f.rig).map_err(|e| bad(&e))?;
        let make = || -> Result<_, String> { let arms = [Arm::of(&rig, 0)?, Arm::of(&rig, 1)?]; let skin = body_skin(&rig, &arms, &f.body)?; Ok((arms, skin)) };
        let (arms, skin) = make().map_err(|e| bad(&e))?;
        let calf = |s: usize| { let mut paths = vec![]; all_paths(&rig.elements[rig.sample_calf[s]].nodes, &ID, &mut |p, m| paths.push(Path { m: *m, ..p.clone() })); Markup::of(paths) };
        let span = |s: usize| rig.sample_shoe[s].iter().map(|i| across(&rig.elements[*i].nodes)).fold([f64::INFINITY, f64::NEG_INFINITY], |a, b| [a[0].min(b[0]), a[1].max(b[1])]);
        let [Some(l), Some(r)] = f.body.joints.both() else { return Err(bad("the body's joints")) };
        Ok(Kit { arms, joints: [l, r], skin, legs: f.legs, sample_calf: [calf(0), calf(1)], sample_span: [span(0), span(1)], rig, fps: f.fps, grip_left: f.grip_left })
    }
    /// heldPlace: from the studio's drawing of what a hand holds to the forearm's space
    fn held(&self, s: usize) -> M {
        let (r, j) = (self.rig.rest_w[fore(s)], &self.joints[s]);
        let (h, c) = (ap(&r, self.arms[s].hand), ap(&r, self.rig.pivots[fore(s)]));
        mul(&inv(&r), &mul(&tr(h[0], h[1]), &mul(&rot_at(angle(c, h) - angle(j.elbow, j.hand), [0.0; 2]), &tr(-j.hand[0], -j.hand[1]))))
    }
    /// bothPlace: what both hold goes with the middle of the hands and leans as the line between them does (`left`: with the left hand)
    fn held_by_both(&self, w: &[M; 11], left: bool) -> M {
        let hands = |w: &[M; 11]| [0, 1].map(|s| ap(&w[fore(s)], self.arms[s].hand));
        let (now, rest) = (hands(w), hands(&self.rig.rest_w));
        let k = if left { 0.0 } else { 0.5 };
        let (to, from) = (mix(now[0], now[1], k), mix(self.joints[0].hand, self.joints[1].hand, k));
        mul(&tr(to[0], to[1]), &mul(&rot_at(angle(now[0], now[1]) - angle(rest[0], rest[1]), [0.0; 2]), &tr(-from[0], -from[1])))
    }
    pub(crate) fn motions(&self) -> impl Iterator<Item = (&String, usize, &Option<(String, f64)>)> { self.rig.motions.iter().map(|(n, m)| (n, m.frames, &m.face)) }
    pub(crate) fn xform(&self) -> M { self.rig.xform }
}

/// A frame of the clothes worn: what lies under the engine's back hair, under the rest it draws, and over them; and
/// where the head, what turns with the face and what goes with the chest are put.
/// (`at`, then the torso, each hand, both and both with the left's grip: what is carried there), and how much of what the left hand, the right and both hold shows.
pub(crate) struct Frame { pub(crate) runs: [Vec<flat::Leaf>; 3], pub(crate) at: [M; 8], pub(crate) held: [f64; 3] }
pub(crate) use flat::{subs, Leaf};

/// An avatar's items of parts v2, put on.
pub(crate) struct Wearing { pub(crate) kit: Arc<Kit>, outfit: Outfit }

impl Wearing {
    pub(crate) fn of(kit: &Arc<Kit>, items: &[&[u8]]) -> Result<Wearing, EngineError> {
        let mut worn = Parts::default();
        for bytes in items {
            let f: ItemFile = told(bytes)?;
            checked(&f.format, "avatar-v2-item", f.version)?;
            fn wear<T>(on: &mut Option<T>, new: Option<T>, id: &str) -> Result<(), EngineError> {
                if new.is_some() { if on.is_some() { return Err(bad(&format!("{id}: worn over another of its kind"))) } *on = new }
                Ok(())
            }
            wear(&mut worn.top, f.parts.top, &f.id)?;
            wear(&mut worn.bottom, f.parts.bottom, &f.id)?;
            wear(&mut worn.shoes, f.parts.shoes, &f.id)?;
            wear(&mut worn.socks, f.parts.socks, &f.id)?;
            wear(&mut worn.special, f.parts.special, &f.id)?;
        }
        if worn.special.is_some() && (worn.top.is_some() || worn.bottom.is_some() || worn.shoes.is_some() || worn.socks.is_some()) { return Err(bad("an item over the whole body goes with no other")) }
        Ok(Wearing { outfit: Outfit::of(kit, &worn).map_err(|e| bad(&e))?, kit: kit.clone() })
    }

    /// A motion at a frame (at rest: a name the kit has not).
    fn drawn(&self, motion: &str, frame: f64) -> (draw::Drawn, [M; 8]) {
        let st = self.kit.rig.motions.get(motion).map_or_else(|| self.kit.rig.rest.clone(), |m| self.kit.rig.state(m, frame));
        let (d, w) = draw::draw(&self.kit, &self.outfit, &st);
        let ([a, b, c], x) = (self.kit.rig.places(&st, &w), self.kit.rig.xform);
        let hand = |s: usize| mul(&w[fore(s)], &mul(&self.kit.held(s), &x));
        (d, [a, b, c, mul(&w[TORSO], &x), hand(0), hand(1), mul(&self.kit.held_by_both(&w, false), &x), mul(&self.kit.held_by_both(&w, true), &x)])
    }
    pub(crate) fn frame(&self, motion: &str, frame: f64) -> Frame {
        let (d, at) = self.drawn(motion, frame);
        let mut f = flat::Flat::new(&d.names);
        Frame { runs: [0, 1, 2].map(|i| f.shapes(&d.runs[i])), at, held: self.kit.rig.motions.get(motion).map_or([1.0; 3], |m| m.held(frame)) }
    }
}

impl Outfit {
    fn of(kit: &Kit, p: &Parts) -> Result<Outfit, String> {
        let (rig, cx) = (&kit.rig, kit.rig.cx());
        let mut legs = match &p.bottom {
            None => None,
            Some(b) => {
                let mut bottom = Leg::of(rig, &b.legs)?;
                let mut skin = Leg::of(rig, kit.legs.get(&b.skin).or_else(|| kit.legs.get("")).ok_or("the kit's legs")?)?;
                if !bottom.pelvis_raw.is_empty() {
                    let raw = |l: &Leg| [7, 8, 9, 10].map(|b| if l.raw_base[b].is_empty() { l.raw[b].paths.clone() } else { l.raw_base[b].paths.clone() }).concat();
                    let (own, bare) = (Markup::of(raw(&bottom)), Markup::of(raw(&skin)));
                    let hips = if bottom.pelvis_base.is_empty() { &bottom.pelvis_raw } else { &bottom.pelvis_base };
                    let sides = SideRows { out: side_rows(cx, [hips, &own], false), inn: side_rows(cx, [&own], true), skin: side_rows(cx, [&bare], false), knee: skin.knee_y.map(|y| y.unwrap_or(f64::NAN)) };
                    if sides.out.iter().any(Vec::is_empty) || sides.knee.iter().any(|k| k.is_nan()) { return Err("a bottom's sides".into()) }
                    (bottom.sides, skin.sides, skin.bare) = (Some(sides.clone()), Some(sides), true);
                }
                Some(Legs { bottom, skin })
            }
        };
        let special = match &p.special { None => None, Some(s) => Some(Special { feet: nodes_or_none(&s.feet)?, tail: nodes_or_none(&s.tail)?, body: nodes_or_none(&s.body)?, foot: s.foot, over: s.over, pivot: s.pivot.unwrap_or_default() }) };
        let skirt = legs.as_ref().map(|l| &l.bottom).filter(|l| l.skirt);
        let hold = Hold { skirt: skirt.is_some(), long: skirt.is_some_and(|l| l.dress && l.skirt_hem >= DRESS_LONG), special: special.is_some(), rules: legs.as_ref().and_then(|l| l.bottom.rules.clone()), skirt_low: skirt.map_or(0.0, |l| l.skirt_hem) };
        let top = match &p.top { None => None, Some(t) => Some(put_on(rig, &kit.arms, t, legs.as_mut().map(|l| &mut l.bottom))?) };
        let socks = match &p.socks { None => None, Some(s) => Some(Shoe::of(s)?) };
        let own = match &p.shoes { None => None, Some(s) => Some(Shoe::of(s)?) };
        let shoe_is_sock = own.is_none();
        let shoe = match (own, &socks) { (Some(o), Some(s)) => Some(o.over_sock(s)), (Some(o), None) => Some(o), (None, s) => s.clone() };
        Ok(Outfit { top, legs, shoe, shoe_is_sock, socks, special, hold, hem_rest: Default::default() })
    }
}

#[cfg(test)]
mod test {
    use super::*;
    use std::io::BufRead;

    #[derive(Deserialize)]
    struct Page { items: Vec<String>, motion: String, frame: f64, svg: String, at: [M; 3] }

    /// AVATAR_V2_PAGES: other frames of the page than engine/fixtures/worn_reference.js's, one a line, against AVATAR_V2_KIT (what v2_kit.js wrote)
    #[test]
    fn the_engine_draws_what_the_page_draws() {
        let made = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../fixtures/out/worn");
        let told = |k: &str, or: &str| std::env::var(k).map_or_else(|_| made.join(or), Into::into);
        let dir = told("AVATAR_V2_KIT", "v2");
        let kit = Arc::new(Kit::from_json(&std::fs::read(dir.join("kit.json")).expect("no fixtures: run engine/scripts/fixtures.sh")).unwrap());
        let pages = std::fs::File::open(told("AVATAR_V2_PAGES", "pages.jsonl")).unwrap();
        let lines = std::sync::Mutex::new(std::io::BufReader::new(pages).lines());
        let found = std::sync::Mutex::new((0, std::collections::BTreeMap::<String, (usize, String)>::new(), 0f64));
        std::thread::scope(|s| for _ in 0..8 { s.spawn(|| compare(&kit, &dir, &lines, &found)); });
        let (n, bad, worst) = found.into_inner().unwrap();
        println!("{n} frames, {} outfits off, worst of the rest {worst:.3}", bad.len());
        for (id, (k, e)) in &bad { println!("OFF {id} x{k} {e}") }
        assert!(bad.is_empty() && n > 0);
    }

    type Found = std::sync::Mutex<(usize, std::collections::BTreeMap<String, (usize, String)>, f64)>;
    fn compare(kit: &Arc<Kit>, dir: &std::path::Path, lines: &std::sync::Mutex<std::io::Lines<std::io::BufReader<std::fs::File>>>, found: &Found) {
        let mut worn: (Vec<String>, Option<Wearing>) = (vec![], None);
        let mut worst = 0f64;
        loop {
            let Some(line) = lines.lock().unwrap().next() else { break };
            let p: Page = serde_json::from_str(&line.unwrap()).unwrap();
            if worn.0 != p.items {
                let files: Vec<_> = p.items.iter().map(|id| std::fs::read(dir.join("items").join(format!("{id}.json"))).unwrap()).collect();
                worn = (p.items.clone(), Some(Wearing::of(kit, &files.iter().map(|f| &f[..]).collect::<Vec<_>>()).unwrap_or_else(|e| panic!("{:?}: {e}", p.items))));
            }
            let (d, at) = worn.1.as_ref().unwrap().drawn(&p.motion, p.frame);
            let page = read(&p.svg).unwrap_or_else(|| panic!("the page's {} {}", p.motion, &p.svg[..p.svg.len().min(200)]));
            let none = HashMap::new();
            let mut theirs = flat::Flat::new(&none).leaves(&page);
            theirs.retain(|l| &*l.fill != "#616161"); // (the page's backdrop)
            let live = |l: &flat::Leaf| l.what().is_some_and(|w| w.starts_with("live:"));
            let theirs: Vec<Vec<_>> = theirs.split(live).map(|r| r.to_vec()).collect();
            let mut f = flat::Flat::new(&d.names);
            let mut ours = |i: usize| { let mut l = f.leaves(&d.runs[i]); l.retain(|l| l.item().is_none()); l };
            let mut off: Option<String> = at.iter().flatten().zip(p.at.iter().flatten()).any(|(a, b)| (a - b).abs() > 1e-3).then(|| format!("places {at:?} {:?}", p.at));
            if theirs.len() != 3 { off = Some(format!("{} runs", theirs.len())) } else {
                for i in 0..3 { match flat::test::apart_by(&ours(i), &theirs[i]) { Ok(w) => worst = worst.max(w), Err(e) => { off.get_or_insert(format!("run {i} {e}")); } } }
            }
            let mut to = found.lock().unwrap();
            to.0 += 1;
            to.2 = to.2.max(worst);
            if let Some(e) = off { to.1.entry(p.items.join(",")).or_insert((0, format!("{} {}: {e}", p.motion, p.frame))).0 += 1 }
        }
    }

    #[test]
    fn what_is_open_at_the_left_hand_stays_in_it() {
        let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../fixtures/out/worn/v2");
        let kit = Kit::from_json(&std::fs::read(dir.join("kit.json")).expect("no fixtures: run engine/scripts/fixtures.sh")).unwrap();
        assert!(!kit.grip_left.is_empty());
        for (_, m) in &kit.rig.motions {
            let w = kit.rig.worlds(&kit.rig.state(m, 20.0));
            let (at, hand) = (ap(&kit.held_by_both(&w, true), kit.joints[0].hand), ap(&w[fore(0)], kit.arms[0].hand));
            assert!((at[0] - hand[0]).hypot(at[1] - hand[1]) < 1e-9);
        }
    }

    /// The places of a JSON value, as the keys and numbers that lead to each.
    fn spots(v: &serde_json::Value, at: &mut Vec<String>, out: &mut Vec<String>) {
        let mut into = |k: String, v: &serde_json::Value| { at.push(k); out.push(format!("/{}", at.join("/"))); spots(v, at, out); at.pop(); };
        match v {
            serde_json::Value::Object(o) => o.iter().for_each(|(k, v)| into(k.replace('~', "~0").replace('/', "~1"), v)),
            serde_json::Value::Array(a) => a.iter().enumerate().for_each(|(k, v)| into(k.to_string(), v)),
            _ => {}
        }
    }

    /// A file an app was sent broken is refused, or drawn somehow: it never takes the app down.
    #[test]
    fn a_broken_item_never_panics() {
        let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../fixtures/out/worn/v2");
        let kit = Arc::new(Kit::from_json(&std::fs::read(dir.join("kit.json")).expect("no fixtures: run engine/scripts/fixtures.sh")).unwrap());
        let rounds: usize = std::env::var("AVATAR_V2_BROKEN").map_or(12, |n| n.parse().unwrap());
        let mut seed = 0x9e37_79b9_7f4a_7c15_u64;
        let mut pick = |n: usize| { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; (seed % n as u64) as usize };
        let (mut taken, mut refused, mut down) = (0, 0, std::collections::BTreeSet::new());
        std::panic::set_hook(Box::new(|i| if std::env::var("AVATAR_V2_BROKEN").is_ok() { eprintln!("{}", i.location().unwrap()) }));
        for id in ["top/top001", "top/top018", "top/top034", "bottom/bottom001", "bottom/bottom003", "shoes/shoes001", "socks/socks001", "setup017", "setup036", "setup033", "setup045", "spitem001", "spitem003"] {
            let file = std::fs::read(dir.join(format!("items/{id}.json"))).unwrap();
            let whole: serde_json::Value = serde_json::from_slice(&file).unwrap();
            let mut at = vec![];
            spots(&whole, &mut vec![], &mut at);
            at.retain(|a| a.starts_with("/parts/"));
            for _ in 0..rounds {
                let mut v = whole.clone();
                let spot = &at[pick(at.len())];
                let how = pick(7);
                let x = v.pointer_mut(spot).unwrap();
                *x = match (how, &*x) {
                    (0, _) => serde_json::Value::Null,
                    (1, serde_json::Value::Array(_)) => serde_json::json!([]),
                    (1, serde_json::Value::Object(_)) => serde_json::json!({}),
                    (2, serde_json::Value::Array(a)) => a[..a.len() / 2].to_vec().into(),
                    (3, serde_json::Value::String(t)) => t.chars().take(t.chars().count() / 2).collect::<String>().into(),
                    (4, serde_json::Value::String(t)) => t.replace(' ', " 0 ").into(),
                    (5, serde_json::Value::Number(_)) => serde_json::json!(-1e300),
                    (6, serde_json::Value::Number(_)) => serde_json::json!(9e5),
                    _ => serde_json::json!(0),
                };
                let (bytes, motions) = (v.to_string(), ["squat", "auto_think", "lunge"]);
                let went = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                    let w = Wearing::of(&kit, &[bytes.as_bytes()]).ok()?;
                    for m in motions { w.frame(m, 17.0); }
                    Some(())
                }));
                match went { Ok(Some(())) => taken += 1, Ok(None) => refused += 1, Err(_) => { down.insert(format!("{id} {spot} {how}")); } }
            }
        }
        let _ = std::panic::take_hook();
        println!("{taken} drawn, {refused} refused, {} down", down.len());
        assert!(down.is_empty() && taken > 0 && refused > 0, "{down:#?}");
    }
}
