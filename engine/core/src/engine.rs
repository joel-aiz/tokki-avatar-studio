use crate::assemble::{assemble, Scene};
use crate::bundle::{Bundle, Shared};
use crate::controls::{controls, Controls};
use crate::pose::{clean_fore, clean_leg, ease, Pose};
use crate::EngineError;
use std::collections::BTreeMap;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side { Left, Right }

pub struct AvatarEngine {
    pub(crate) shared: Shared,
    pub(crate) scene: Scene,
    target: Pose,
    pub(crate) pose: Pose,
    /// seconds the shown pose takes to catch up with the target (the prototype's follow)
    pub follow: f32,
    pub(crate) pixmap: Option<tiny_skia::Pixmap>,
}

const MAX_PIXELS: u64 = 4096 * 4096;

impl AvatarEngine {
    pub fn new(bundle: &Bundle, selection: &BTreeMap<String, String>) -> Result<AvatarEngine, EngineError> {
        Ok(AvatarEngine { shared: bundle.shared.clone(), scene: assemble(bundle, selection), target: Pose::default(),
                          pose: Pose::default(), follow: 0.06, pixmap: None })
    }

    /// The items of the selection the bundle lacks (drawn without them).
    pub fn missing(&self) -> &[String] { &self.scene.missing }

    pub fn set_channel(&mut self, name: &str, value: f32) -> Result<(), EngineError> {
        if name.starts_with("expr:") || !self.shared.tables.keys.contains_key(name) {
            return Err(EngineError::UnknownChannel(name.into()));
        }
        self.target.face.insert(name.into(), if value.is_finite() { value } else { 0.0 });
        Ok(())
    }

    pub fn set_feeling(&mut self, name: &str, value: f32) -> Result<(), EngineError> {
        if !self.shared.tables.keys.contains_key(&format!("expr:{name}")) {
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

    /// The rig controls of the shown pose.
    pub fn controls(&self) -> Controls { controls(&self.shared, &self.pose) }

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
