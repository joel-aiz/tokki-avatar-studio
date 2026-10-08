use crate::assemble::{assemble, Scene};
use crate::bundle::{Bundle, Shared};
use crate::body::{self, Breath};
use crate::controls::{channels_of, controls, Controls};
use crate::performance::{clamp_time, Performance};
use crate::pose::{clean_fore, clean_leg, ease, Pose};
use crate::EngineError;
use std::collections::BTreeMap;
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
    playing: Option<Playing>,
}

/// A performance being played: the plan, its prepared breath and the time shown.
struct Playing {
    plan: Arc<Performance>,
    breath: Breath,
    t: f64,
}

const MAX_PIXELS: u64 = 4096 * 4096;

impl AvatarEngine {
    pub fn new(bundle: &Bundle, selection: &BTreeMap<String, String>) -> Result<AvatarEngine, EngineError> {
        Ok(AvatarEngine { shared: Arc::clone(&bundle.shared), scene: assemble(bundle, selection), target: Pose::default(),
                          pose: Pose::default(), follow: 0.06, pixmap: None, playing: None })
    }

    /// The bundle's shared data this engine reads (the Arc of the bundle it was made from).
    pub fn shared(&self) -> &Arc<Shared> { &self.shared }

    /// The items of the selection the bundle lacks (drawn without them).
    pub fn missing(&self) -> &[String] { &self.scene.missing }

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

    pub fn tick(&mut self, dt: f32) { ease(&mut self.pose, &self.target, dt, self.follow); }

    /// Plays a performance from its start. Every clip, feeling and channel it names must be in the bundle; if one is
    /// not, the error is given and what was playing (or not) stays as it was.
    pub fn play(&mut self, performance: Arc<Performance>) -> Result<(), EngineError> {
        let motion_type = &self.scene.motion_type;
        body::check(&self.shared, &performance, motion_type)?;
        let breath = Breath::new(performance.body(), performance.duration(), self.shared.acting.fps);
        // the names of a plan do not depend on the time: what fails at any moment fails at the start
        body::controls_at(&self.shared, &performance, &breath, 0.0, motion_type, &BTreeMap::new())?;
        self.playing = Some(Playing { plan: performance, breath, t: 0.0 });
        Ok(())
    }

    /// The moment of the performance shown (kept inside it; nothing happens when none plays).
    pub fn seek(&mut self, seconds: f64) {
        if let Some(p) = &mut self.playing {
            p.t = clamp_time(seconds, p.breath.last_time());
        }
    }

    /// Stops the performance: the avatar is drawn from the dials again.
    pub fn stop(&mut self) { self.playing = None; }

    pub fn playing(&self) -> bool { self.playing.is_some() }

    /// The rig controls of the shown pose, or of the performance's moment when one plays (the face, feeling and look
    /// dials add to the plan's; the arms and legs of the dials are not added).
    pub fn controls(&self) -> Controls {
        let Some(p) = &self.playing else { return controls(&self.shared, &self.pose) };
        let added = channels_of(&self.shared, &self.pose);
        body::controls_at(&self.shared, &p.plan, &p.breath, p.t, &self.scene.motion_type, &added)
            .unwrap_or_else(|_| controls(&self.shared, &Pose::default())) // (play refused a plan whose names fail: the rules fail only on names, which do not change with the time)
    }

    /// The last frame drawn (empty before any, and after a render that drew nothing).
    pub fn frame(&self) -> &[u8] { self.pixmap.as_ref().map_or(&[], |p| p.data()) }

    /// The shown pose drawn into a width x height RGBA buffer (kept and reused; opaque, so premultiplied or not is
    /// the same). Empty for a size of 0.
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
        let Some(pixmap) = self.pixmap.as_mut() else { return &[] };
        crate::draw::render(&self.scene, &c, &mut pixmap.as_mut());
        pixmap.data()
    }

    /// The shown pose drawn straight into the caller's buffer: width x height RGBA, opaque, as `render` gives. No copy,
    /// and the engine keeps no frame of its own. False, the buffer untouched, when its length is not width x height
    /// x 4 or the size is 0 or over the limit.
    pub fn render_into(&self, buf: &mut [u8], width: u32, height: u32) -> bool {
        let pixels = (width as u64) * (height as u64);
        if pixels == 0 || pixels > MAX_PIXELS || buf.len() as u64 != pixels * 4 {
            return false;
        }
        let Some(mut pixmap) = tiny_skia::PixmapMut::from_bytes(buf, width, height) else { return false };
        crate::draw::render(&self.scene, &self.controls(), &mut pixmap);
        true
    }
}
