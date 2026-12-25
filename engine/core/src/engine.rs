use crate::accessory::{self, SceneAccessories};
use crate::assemble::{assemble, Scene};
use crate::bundle::{Bundle, FaceFade, HairRules, MotionClips, Shared};
use crate::hair::HairRun;
use crate::body::{self, Breath};
use crate::controls::{arcs_differ, blink_hold, channels_of, controls, cover, eyes_differ, mix, shut_of, Controls};
use crate::motion;
use crate::performance::Performance;
use crate::pose::{clean_fore, clean_leg, ease, Pose};
use crate::worn::{Live, Span, Worn, WornBody};
use crate::EngineError;
use std::collections::{BTreeMap, HashMap};
use std::sync::Arc;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side { Left, Right }

pub struct AvatarEngine {
    pub(crate) shared: Arc<Shared>,
    pub(crate) scene: Scene,
    target: Pose,
    pub(crate) pose: Pose,
    /// seconds the shown pose takes to catch up with the target (the prototype's follow)
    pub follow: f32,
    pub(crate) pixmap: Option<tiny_skia::Pixmap>,
    /// the background is left clear (an app draws the avatar over its own screen)
    transparent: bool,
    playing: Option<Playing>,
    /// the bundle's fixed motions (shared with it: the Arcs are cloned, not the clips)
    motions: HashMap<String, Arc<MotionClips>>,
    /// the items' secondary motions this avatar has (accessory.rs)
    accessories: SceneAccessories,
    /// s the dials have been followed for (`tick`): the secondary motions' clock while no plan plays
    clock: f64,
    /// the face items of this avatar and how they fade while a fixed motion's face is on (none: the bundle has no fade)
    faces: Option<Faces>,
    /// the constants of the hair's spring when this avatar has a bending hair (hair.rs; none: its hair stands as drawn)
    hair_rules: Option<Arc<HairRules>>,
    /// the outfit of parts v2 worn in place of the scene's body, and what of the scene is drawn with it (worn.rs)
    worn: Option<(Arc<WornBody>, Live)>,
    /// the bundle's shared data: `shared` is it, or while a body is worn a copy whose gestures leave the body alone
    bundled: Arc<Shared>,
}

/// The scene's face items (index, covers the eyes) and the bundle's fade.
struct Faces {
    items: Vec<(usize, bool)>,
    fade: FaceFade,
}

impl Faces {
    fn of(bundle: &Bundle, scene: &Scene) -> Option<Faces> {
        let fade = bundle.manifest.face_fade.clone()?;
        let items: Vec<(usize, bool)> = scene.items.iter().enumerate().filter(|(_, it)| it.slot == fade.slot).map(|(i, it)| {
            let key = format!("{}/{}", it.slot, it.item);
            let key = bundle.manifest.aliases.get(&key).cloned().unwrap_or(key);
            (i, bundle.manifest.items.get(&key).is_some_and(|m| m.covers_eyes))
        }).collect();
        if items.is_empty() { None } else { Some(Faces { items, fade }) }
    }

    /// The face items' opacity at a frame of a motion (motion::fade_at), into the controls.
    fn apply(&self, clips: &MotionClips, frame: f64, c: &mut Controls) {
        let last = clips.frames.saturating_sub(1) as f64;
        for &(i, covers) in &self.items {
            let fade = if covers { &self.fade.eye_cover } else { &self.fade.face_item };
            if let Some(v) = motion::fade_at(clips.face_span, last, fade, frame) {
                c.item_opacity.insert(i, v);
            }
        }
    }
}

/// What is being played and the moment shown (on the app's clock): a performance (its own time is that minus its
/// origin) or a fixed motion (its frame is that minus its start, times its fps). One or the other: the engine never
/// plays both at once.
struct Playing {
    what: Source,
    now: f64,
    /// what this took over from (a plan or a motion), still shown in part while the blend lasts
    swap: Option<Swap>,
    /// the bending hair over this plan or motion, worked out as far as the moment sought (none: no hair bends)
    hair: Option<HairRun>,
    /// what the worn body does over it (none: no body is worn)
    body: Vec<Span>,
}

impl Source {
    /// The frame of this plan or motion at a moment of the app's clock (not held), and its last frame.
    fn frame_at(&self, fps: f64, now: f64) -> (f64, usize) {
        match self {
            Source::Plan { plan, .. } => ((now - plan.origin()) * fps, (plan.duration() * fps).round_ties_even().max(0.0) as usize), // (as Python rounds)
            Source::Motion { clips, at, .. } => ((now - at) * clips.fps, clips.frames.saturating_sub(1)),
        }
    }
}

/// A frame (not held, maybe no number) as the whole frame it is in, within 0..=last.
fn whole(frame: f64, last: usize) -> usize { if frame.is_finite() { (frame.floor().max(0.0) as usize).min(last) } else { 0 } }

enum Source {
    /// a performance and its prepared breath
    Plan { plan: Arc<Performance>, breath: Breath },
    /// a fixed motion (motion.rs) started at `at` of the app's clock, over at `end`
    Motion { clips: Arc<MotionClips>, at: f64, end: f64 },
}

/// A plan or motion taken over from `old` at the moment `at` of the app's clock, blended in over `len` seconds. `old`
/// may be blending itself (a second swap while the first one runs): what is on the screen goes on from where it is.
struct Swap {
    old: Box<Playing>,
    at: f64,
    len: f64,
    /// the eyes shown at `at` and those after the blend are of another shape: a blink covers the change (controls::cover)
    cover: bool,
    /// the moment (s from `at`) the eyes after blink by themselves just after the cover blink (controls::blink_hold)
    hold: Option<f64>,
    /// ^ ^ arcs on one side: they go over to the open eyes with no lids coming down (controls::cover)
    arcs: bool,
}

impl Playing {
    /// The controls of this plan or motion, and of those it is blending from, at a moment of the app's clock. The
    /// dials (`added`) add to a plan's channels; a motion is played as it is.
    fn controls_at(&self, shared: &Shared, motion_type: &str, added: &BTreeMap<String, f64>, faces: Option<&Faces>, now: f64) -> Controls {
        let own = self.own_at(shared, motion_type, added, faces, now);
        let Some(swap) = &self.swap else { return own };
        let k = (now - swap.at) / swap.len;
        if k >= 1.0 {
            return own;
        }
        let k = if k > 0.0 { k } else { 0.0 }; // (a moment before the swap shows the old plan; NaN too)
        let rest = |part: &str| shared.rest_opacity(part);
        let old = swap.old.controls_at(shared, motion_type, added, faces, now);
        let mut c = mix(&old, &own, k, &rest);
        if swap.cover {
            cover(&mut c, &old, &own, k, swap.len, swap.hold, swap.arcs, &shared.rules.eye_cover(), &rest);
        }
        c
    }

    /// The controls of this plan or motion alone (not what it blends from) at a moment of the app's clock.
    fn own_at(&self, shared: &Shared, motion_type: &str, added: &BTreeMap<String, f64>, faces: Option<&Faces>, now: f64) -> Controls {
        match &self.what {
            Source::Plan { plan, breath } => {
                let mut c = body::controls_at(shared, plan, breath, now - plan.origin(), motion_type, added)
                    .unwrap_or_else(|_| controls(shared, &Pose::default())); // (play refused a plan whose names fail: the rules fail only on names, which do not change with the time)
                if let Some(h) = &self.hair {
                    h.bones_at((now - plan.origin()) * shared.acting.fps, &mut c.bones);
                }
                c
            }
            Source::Motion { clips, at, .. } => {
                // (the face items fade in a motion only, not in acting; a blend mixes the fade with the plan's 100)
                let frame = (now - at) * clips.fps;
                let mut c = motion::controls_at(clips, motion_type, frame);
                if let Some(f) = faces {
                    f.apply(clips, frame, &mut c);
                }
                if let Some(h) = &self.hair {
                    h.bones_at(frame, &mut c.bones);
                }
                c
            }
        }
    }

    /// Whether the blend this plays from covers the eyes with a blink: the eyes on the screen at its start (what it
    /// takes over from) and this one's at its end are of another shape (the dials left out: they do not change the eyes'
    /// shape).
    /// And if so, when the cover blink waits for a blink of this one's own (controls::blink_hold).
    fn covers(&self, shared: &Shared, motion_type: &str, faces: Option<&Faces>) -> (bool, Option<f64>, bool) {
        let Some(swap) = &self.swap else { return (false, None, false) };
        let none = BTreeMap::new();
        let rest = |part: &str| shared.rest_opacity(part);
        let eyes = shared.rules.eye_cover();
        let own = |t: f64| self.own_at(shared, motion_type, &none, faces, swap.at + t);
        let (before, after) = (swap.old.controls_at(shared, motion_type, &none, faces, swap.at), own(swap.len));
        if !eyes_differ(&before, &after, &eyes, &rest) {
            return (false, None, false);
        }
        if arcs_differ(&before, &after, &rest) {
            return (true, None, true);
        }
        (true, blink_hold(&|t| shut_of(&own(t)), swap.len, eyes.blink, shared.acting.fps), false)
    }

    /// Drops the oldest plans blended from beyond `left` swaps deep (an app swapping again and again without a `seek`
    /// must not build a chain of any length: it is shown, dropped and freed by recursion).
    fn cap(&mut self, left: usize) {
        if let Some(swap) = &mut self.swap {
            if left == 0 { self.swap = None } else { swap.old.cap(left - 1) }
        }
    }

    /// Lets go of the plans whose blend is over at `now` (nothing of them is kept).
    fn settle(&mut self, now: f64) {
        match &mut self.swap {
            Some(swap) if now - swap.at >= swap.len => self.swap = None,
            Some(swap) => swap.old.settle(now),
            None => {}
        }
    }
}

/// The hair of a plan or motion (and of those it blends from, first) worked out to the frame after the moment it
/// shows (`now`). The head's motion it reads: a motion's head chain (Python's eased keys, a quarter frame apart) mixed,
/// while a blend lasts, with what it blends from; a plan's shown controls a whole frame at a time (the blend in them),
/// read in a straight line between frames (Python's acting has a key a frame, linear).
fn advance_hair(p: &mut Playing, shared: &Shared, scene: &Scene, rules: Option<&HairRules>) {
    let now = p.now;
    if let Some(swap) = &mut p.swap {
        swap.old.now = now;
        advance_hair(&mut swap.old, shared, scene, rules);
    }
    let (Some(rules), Some(mut run)) = (rules, p.hair.take()) else { return };
    let fps = shared.acting.fps;
    let mt = scene.motion_type.as_str();
    let (frame, last) = p.what.frame_at(fps, now);
    let upto = whole(frame, last) + 1;
    let none = BTreeMap::new();
    let rest = [0.0, 0.0, 0.0, 1.0, 1.0];
    let bones_of = |c: Controls| -> HashMap<String, [f64; 5]> {
        c.bones.into_iter().map(|(b, v)| (b, v.map(f64::from))).collect()
    };
    // the controls at a moment (by a key of that moment), kept for the steps that read it again: the last two (the
    // steps go forward, reading a frame and the next), so that a long jump holds no more than a frame does
    let cache: std::cell::RefCell<Vec<(i64, HashMap<String, [f64; 5]>)>> = Default::default();
    let kept = |key: i64, make: &dyn Fn() -> Controls, b: &str| -> [f64; 5] {
        let mut cache = cache.borrow_mut();
        let i = match cache.iter().position(|(k, _)| *k == key) {
            Some(i) => i,
            None => {
                if cache.len() == 2 {
                    cache.remove(0);
                }
                cache.push((key, bones_of(make())));
                cache.len() - 1
            }
        };
        cache[i].1.get(b).copied().unwrap_or(rest)
    };
    let shown = |key: i64, t: f64, b: &str| -> [f64; 5] { kept(key, &|| p.controls_at(shared, mt, &none, None, t), b) };
    let frames = run.frames();
    match &p.what {
        Source::Plan { plan, .. } => {
            let origin = plan.origin();
            run.advance(upto, scene, &|g, b| {
                let t = crate::hair::grid_time(g, frames, rules);
                let (i, u) = (t.floor(), t - t.floor());
                let a = shown(i as i64, origin + i / fps, b);
                if u == 0.0 {
                    return Some(a);
                }
                let z = shown(i as i64 + 1, origin + (i + 1.0) / fps, b);
                Some(std::array::from_fn(|k| a[k] + (z[k] - a[k]) * u))
            });
        }
        Source::Motion { clips, at, .. } => {
            let clip = motion::clip(clips, mt);
            let (start, cfps) = (*at, clips.fps);
            let swap = p.swap.as_ref().map(|s| (s.at, s.len, &s.old));
            run.advance(upto, scene, &|g, b| {
                let own = clip.head_chain.get(b).and_then(|v| v.get(g).copied()).unwrap_or(rest);
                let Some((sat, len, old)) = swap else { return Some(own) };
                let t = start + crate::hair::grid_time(g, frames, rules) / cfps;
                let k = (t - sat) / len;
                if k >= 1.0 {
                    return Some(own);
                }
                let k = if k > 0.0 { k } else { 0.0 };
                let o = kept(g as i64, &|| old.controls_at(shared, mt, &none, None, t), b);
                Some(std::array::from_fn(|j| o[j] + (own[j] - o[j]) * k))
            });
        }
    }
    p.hair = Some(run);
}

/// How many plans before the one playing are kept while swaps follow one another inside a blend.
const MAX_DEPTH: usize = 4;

/// The longest blend from one plan to the next (s): a plan is taken up within moments, and a blend without end would
/// keep every plan before it alive.
pub const MAX_BLEND: f64 = 10.0;

const MAX_PIXELS: u64 = 4096 * 4096;

impl AvatarEngine {
    pub fn new(bundle: &Bundle, selection: &BTreeMap<String, String>) -> Result<AvatarEngine, EngineError> {
        let scene = assemble(bundle, selection);
        let accessories = SceneAccessories::new(&bundle.shared.accessories, &scene);
        let faces = Faces::of(bundle, &scene);
        let hair_rules = if scene.hair.is_empty() { None } else { bundle.manifest.hair_rules.clone().map(Arc::new) };
        Ok(AvatarEngine { shared: Arc::clone(&bundle.shared), scene, target: Pose::default(), pose: Pose::default(),
                          follow: 0.06, pixmap: None, transparent: false, playing: None,
                          motions: bundle.motions.clone(), accessories, clock: 0.0, faces, hair_rules,
                          worn: None, bundled: Arc::clone(&bundle.shared) })
    }

    /// Wears an outfit of parts v2 (`WornBody`) in place of the selection's own clothes and body, or takes it off (None).
    /// The face, the hair, the hats and the glasses stay the selection's and act as before; a plan's gestures move the
    /// body by the outfit's motions, and the fixed motions (`play_motion`, `motion_names`) are the outfit's. What played
    /// is stopped. The arm and leg dials do not move a worn body.
    pub fn wear(&mut self, body: Option<Arc<WornBody>>) {
        self.stop();
        self.shared = body.as_ref().map_or_else(|| Arc::clone(&self.bundled), |b| Arc::new(b.shared(&self.bundled)));
        self.worn = body.map(|b| { let live = Live::of(&self.scene, &self.bundled.held, &b); (b, live) });
    }

    /// What the worn body shows at a moment (None: at rest, or none is worn).
    fn body_at(&self, now: f64) -> Option<(&str, f64)> {
        let (body, _) = self.worn.as_ref()?;
        body.at(&self.playing.as_ref()?.body, now)
    }

    /// The worn body at the moment shown, for the drawing.
    fn worn_now(&self) -> Option<Worn<'_>> {
        let (body, live) = self.worn.as_ref()?;
        Some(Worn { body, live, shown: self.playing.as_ref().and_then(|p| body.at(&p.body, p.now)) })
    }

    /// The bundle's shared data this engine reads (the Arc of the bundle it was made from; a copy while a body is worn).
    pub fn shared(&self) -> &Arc<Shared> { &self.shared }

    /// The items of the selection the bundle lacks (drawn without them).
    pub fn missing(&self) -> &[String] { &self.scene.missing }

    /// Leaves the background clear (alpha 0) instead of filling it with the background color: for an app that draws
    /// the avatar over its own screen. The frame is then premultiplied RGBA (a half-covered pixel holds its color
    /// times its alpha).
    pub fn set_transparent(&mut self, on: bool) { self.transparent = on }

    pub fn set_channel(&mut self, name: &str, value: f32) -> Result<(), EngineError> {
        if name.starts_with("expr:") || !self.shared.face.channels.iter().any(|c| c.name == name) {
            return Err(EngineError::UnknownChannel(name.into()));
        }
        self.target.face.insert(name.into(), if value.is_finite() { value } else { 0.0 });
        Ok(())
    }

    pub fn set_feeling(&mut self, name: &str, value: f32) -> Result<(), EngineError> {
        if !self.shared.face.expressions.contains_key(name) {
            return Err(EngineError::UnknownFeeling(name.into()));
        }
        self.target.feel.insert(name.into(), if value.is_finite() { value } else { 0.0 });
        Ok(())
    }

    pub fn set_look(&mut self, x: f32, y: f32, head: f32) {
        let f = |v: f32| if v.is_finite() { v } else { 0.0 };
        self.target.look = [f(x), f(y), f(head)];
    }

    /// The elbow (degrees); the shoulders stay put (joint_rules).
    pub fn set_arm(&mut self, side: Side, fore: f32) {
        let s = side as usize;
        self.target.arms[s] = [0.0, clean_fore(&self.shared, &self.scene, s, fore)];
    }

    pub fn set_leg(&mut self, side: Side, thigh: f32, shin: f32) {
        let s = side as usize;
        self.target.legs[s] = clean_leg(&self.shared, &self.scene, s, [thigh, shin]);
    }

    /// The shown pose at the target at once.
    pub fn snap(&mut self) { self.pose = self.target.clone(); }

    pub fn tick(&mut self, dt: f32) {
        ease(&mut self.pose, &self.target, dt, self.follow);
        if dt.is_finite() {
            self.clock += f64::from(dt.clamp(0.0, 0.1)); // (as the dials take it)
        }
    }

    /// Plays a performance from its start. Every clip, feeling and channel it names must be in the bundle; if one is
    /// not, the error is given and what was playing (or not) stays as it was.
    pub fn play(&mut self, performance: Arc<Performance>) -> Result<(), EngineError> {
        let breath = self.prepared(&performance)?;
        let now = performance.origin();
        let what = Source::Plan { plan: performance, breath };
        let hair = self.hair_run(&what, now, None);
        self.playing = None; // (nothing of what played goes on into this one)
        let body = self.body_over(&what, now);
        self.playing = Some(Playing { what, now, swap: None, hair, body });
        self.advance_hair();
        Ok(())
    }

    /// Plays a fixed motion of the bundle whole, from the moment `at` of the app's clock (as a plan's origin): the
    /// clip of this avatar's motion type, frame by frame, at rest on its last frame after its end. It stops a plan or
    /// motion playing; with a `blend` above 0 the avatar goes from what was shown at `at` to the motion over that many
    /// seconds, as `play_blended` mixes. A name the bundle has not, a moment that is no time, or a blend `play_blended`
    /// refuses is an error, and what was playing (or not) stays as it was. On a worn body it is one of the outfit's
    /// motions with its face; a gesture the body is in the middle of is let go of first (up to 20 frames, no `blend`: at
    /// once), and the motion begins after that.
    pub fn play_motion(&mut self, name: &str, at: f64, blend: f64) -> Result<(), EngineError> {
        if !(0.0..=MAX_BLEND).contains(&blend) {
            return Err(EngineError::Input(format!("a blend is 0 to {MAX_BLEND} seconds")));
        }
        if !at.is_finite() {
            return Err(EngineError::Input("a motion starts at a moment of the clock".into()));
        }
        let none = || EngineError::Input(format!("no motion {name:?} in the bundle"));
        let (what, body) = match &self.worn {
            None => {
                let clips = self.motions.get(name).cloned().ok_or_else(none)?;
                let end = at + motion::duration(&clips);
                (Source::Motion { clips, at, end }, Vec::new())
            }
            Some((worn, _)) => {
                let clips = Arc::new(worn.face_of(name, &self.motions).ok_or_else(none)?);
                let (spans, start) = worn.one(name, at, self.body_at(at).filter(|_| blend > 0.0));
                (Source::Motion { clips, at: start, end: start + worn.duration(name).unwrap_or(0.0) }, spans)
            }
        };
        let hair = self.hair_run(&what, at, self.playing.as_ref().filter(|_| blend > 0.0));
        let swap = match self.playing.take() {
            Some(mut old) if blend > 0.0 => {
                old.now = at;
                old.settle(at);
                Some(Swap { old: Box::new(old), at, len: blend, cover: false, hold: None, arcs: false })
            }
            _ => None,
        };
        let mut new = Playing { what, now: at, swap, hair, body };
        new.cap(MAX_DEPTH);
        self.cover_eyes(&mut new);
        self.playing = Some(new);
        self.advance_hair();
        Ok(())
    }

    /// The names of the fixed motions this engine can play (its bundle's, or the worn body's), sorted.
    pub fn motion_names(&self) -> Vec<String> {
        if let Some((worn, _)) = &self.worn {
            return worn.motion_names();
        }
        let mut names: Vec<String> = self.motions.keys().cloned().collect();
        names.sort();
        names
    }

    /// A fixed motion's length in seconds (its last frame's moment), or None for a name the bundle has not.
    pub fn motion_duration(&self, name: &str) -> Option<f64> {
        match &self.worn { Some((worn, _)) => worn.duration(name), None => self.motions.get(name).map(|m| motion::duration(m)) }
    }

    /// Takes up a new plan at the moment being played (the plan's own time at that moment of the app's clock, through
    /// its origin), and shows the avatar going from the old plan's controls to the new one's over `blend` seconds of the
    /// app's clock, mixed in a straight line (an old plan is read through its own origin). The new plan is checked as
    /// `play` checks it; if it is refused the engine goes on with what it played. A `blend` of 0, or nothing playing, is
    /// `play`. A swap while a blend runs goes on from what is shown at that moment. A `blend` that is negative, longer
    /// than MAX_BLEND or not a number is an error.
    pub fn play_blended(&mut self, performance: Arc<Performance>, blend: f64) -> Result<(), EngineError> {
        if !(0.0..=MAX_BLEND).contains(&blend) {
            return Err(EngineError::Input(format!("a blend is 0 to {MAX_BLEND} seconds")));
        }
        if blend == 0.0 || self.playing.is_none() {
            return self.play(performance);
        }
        let breath = self.prepared(&performance)?;
        let what = Source::Plan { plan: performance, breath };
        let body = self.body_over(&what, self.playing.as_ref().map_or(0.0, |p| p.now));
        if let Some(mut old) = self.playing.take() {
            let now = old.now;
            old.settle(now); // (blends over by the last moment sought are let go of first)
            let hair = self.hair_run(&what, now, Some(&old));
            let mut new = Playing { what, now, swap: Some(Swap { old: Box::new(old), at: now, len: blend, cover: false, hold: None, arcs: false }), hair, body };
            new.cap(MAX_DEPTH);
            self.cover_eyes(&mut new);
            self.playing = Some(new);
        }
        self.advance_hair();
        Ok(())
    }

    /// What the worn body does over a plan taken up at the moment `now` (nothing: no body is worn).
    fn body_over(&self, what: &Source, now: f64) -> Vec<Span> {
        match (&self.worn, what) {
            (Some((worn, _)), Source::Plan { plan, .. }) => worn.spans(plan, self.body_at(now).map(|(m, f)| (now, m, f))),
            _ => Vec::new(),
        }
    }

    /// Marks the blend a plan or motion just taken up plays from as covered by a blink when the eyes change shape.
    fn cover_eyes(&self, new: &mut Playing) {
        let (covers, hold, arcs) = new.covers(&self.shared, &self.scene.motion_type, self.faces.as_ref());
        if let Some(swap) = &mut new.swap {
            (swap.cover, swap.hold, swap.arcs) = (covers, hold, arcs);
        }
    }

    /// The breath of a plan the motion type of this avatar can play (else why not).
    fn prepared(&self, performance: &Performance) -> Result<Breath, EngineError> {
        let motion_type = &self.scene.motion_type;
        body::check(&self.shared, performance, motion_type)?;
        let breath = Breath::new(performance.body(), performance.duration(), self.shared.acting.fps);
        // the names of a plan do not depend on the time: what fails at any moment fails at the start
        body::controls_at(&self.shared, performance, &breath, 0.0, motion_type, &BTreeMap::new())?;
        Ok(breath)
    }

    /// The moment of the app's clock shown: the performance is read at that minus its origin (kept inside it; nothing
    /// happens when none plays). A moment that is no time (not a number, or without end) is the plan's start: a swap
    /// made there still has a moment to blend from. A plan blended from is let go of once the blend is over.
    pub fn seek(&mut self, seconds: f64) {
        if let Some(p) = &mut self.playing {
            let start = match &p.what { Source::Plan { plan, .. } => plan.origin(), Source::Motion { at, .. } => *at };
            p.now = if seconds.is_finite() { seconds } else { start };
            p.settle(p.now);
        }
        self.advance_hair();
    }

    /// The bending hair over a plan or motion that starts playing at the moment `now` (None: no hair bends): from
    /// rest, as Python, or, taking over from `old` (a blend), from its springs at that moment, worked out from the frame
    /// it is taken up at. Acting has no wind (the studio's acting tab has none either).
    fn hair_run(&self, what: &Source, now: f64, old: Option<&Playing>) -> Option<HairRun> {
        let rules = self.hair_rules.as_ref()?;
        let fps = self.shared.acting.fps;
        let (frame, last) = what.frame_at(fps, now);
        let wind = matches!(what, Source::Motion { .. });
        let start = old.and_then(|o| {
            let (f, l) = o.what.frame_at(fps, now);
            o.hair.as_ref().map(|h| h.springs_at(whole(f, l)))
        });
        let first = if old.is_some() { whole(frame, last) } else { 0 };
        Some(match start {
            Some(springs) => HairRun::new(&self.scene.hair, rules, wind, last, first, &|layer| springs.get(layer).copied()),
            None => HairRun::new(&self.scene.hair, rules, wind, last, first, &|_| None),
        })
    }

    /// Works the bending hair of what plays (and of what it blends from) out as far as the moment sought.
    fn advance_hair(&mut self) {
        if let Some(p) = &mut self.playing {
            advance_hair(p, &self.shared, &self.scene, self.hair_rules.as_deref());
        }
    }

    /// Stops the performance or motion: the avatar is drawn from the dials again.
    pub fn stop(&mut self) { self.playing = None; }

    /// A plan is playing until stopped; a motion until the moment sought is past its end (it is then held at rest).
    pub fn playing(&self) -> bool {
        match &self.playing {
            None => false,
            Some(Playing { what: Source::Plan { .. }, .. }) => true,
            Some(Playing { what: Source::Motion { end, .. }, now, .. }) => now < end,
        }
    }

    /// The rig controls of the shown pose, or of the performance's moment when one plays (the face, feeling and look
    /// dials add to the plan's; the arms and legs of the dials are not added), the items' secondary motions on them:
    /// on the app's clock while a plan plays, what is done once from the avatar's last line; on the dials' own time
    /// (`tick`) when none plays, what is done once at rest.
    pub fn controls(&self) -> Controls {
        let fps = self.shared.acting.fps;
        let acc = &self.shared.accessories;
        let Some(p) = &self.playing else {
            let mut c = controls(&self.shared, &self.pose);
            accessory::apply(acc, &self.accessories, &mut c, self.clock, fps, None);
            return c;
        };
        let added = channels_of(&self.shared, &self.pose);
        let mut c = p.controls_at(&self.shared, &self.scene.motion_type, &added, self.faces.as_ref(), p.now);
        if !self.accessories.is_empty() {
            // (what is done once: from the avatar's last line in a plan, from its start in a motion, as the studio does)
            let once = match &p.what {
                Source::Plan { plan, .. } => {
                    let origin = plan.origin();
                    accessory::once_start(plan, p.now - origin, accessory::once_length(acc, fps)).map(|s| s + origin)
                }
                Source::Motion { at, .. } => Some(*at),
            };
            accessory::apply(acc, &self.accessories, &mut c, p.now, fps, once);
        }
        c
    }

    /// The last frame drawn (empty before any, and after a render that drew nothing).
    pub fn frame(&self) -> &[u8] { self.pixmap.as_ref().map_or(&[], |p| p.data()) }

    /// The shown pose drawn into a width x height RGBA buffer (kept and reused; opaque unless `set_transparent`, so
    /// premultiplied or not is the same when opaque). Empty for a size of 0.
    pub fn render(&mut self, width: u32, height: u32) -> &[u8] {
        // Over MAX_PIXELS (64 MB of RGBA; the mobile copies multiply it) nothing is drawn: an oversized canvas must not exhaust memory.
        if width == 0 || height == 0 || (width as u64) * (height as u64) > MAX_PIXELS {
            self.pixmap = None;
            return &[];
        }
        if self.pixmap.as_ref().map_or(true, |p| p.width() != width || p.height() != height) {
            self.pixmap = tiny_skia::Pixmap::new(width, height);
        }
        let c = self.controls();
        // None only for a size tiny-skia refuses (an allocation failure aborts, which MAX_PIXELS keeps far away).
        let Some(mut pixmap) = self.pixmap.take() else { return &[] };
        crate::draw::render(&self.scene, &c, &mut pixmap.as_mut(), self.transparent, self.worn_now().as_ref());
        self.pixmap.insert(pixmap).data()
    }

    /// The shown pose as shapes for a width x height canvas, back to front, for a rasteriser of the app's (the GPU's):
    /// what `render` and `render_into` draw on the CPU.
    pub fn shapes(&self, width: u32, height: u32) -> crate::Frame<'_> {
        crate::draw::frame(&self.scene, &self.controls(), width as f32, height as f32, self.transparent, self.worn_now().as_ref())
    }

    /// The shown pose drawn straight into the caller's buffer: width x height RGBA, opaque unless `set_transparent`, as `render` gives. No copy,
    /// and the engine keeps no frame of its own. False, the buffer untouched, when its length is not width x height
    /// x 4 or the size is 0 or over the limit.
    pub fn render_into(&self, buf: &mut [u8], width: u32, height: u32) -> bool {
        let pixels = (width as u64) * (height as u64);
        if pixels == 0 || pixels > MAX_PIXELS || buf.len() as u64 != pixels * 4 {
            return false;
        }
        let Some(mut pixmap) = tiny_skia::PixmapMut::from_bytes(buf, width, height) else { return false };
        crate::draw::render(&self.scene, &self.controls(), &mut pixmap, self.transparent, self.worn_now().as_ref());
        true
    }
}
