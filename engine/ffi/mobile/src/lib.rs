//! The engine for Swift and Kotlin (UniFFI): the core's API behind objects the apps hold.
use std::collections::{BTreeMap, HashMap};
use std::sync::{Arc, Mutex};

uniffi::setup_scaffolding!();

#[derive(Debug, thiserror::Error, uniffi::Error)]
#[uniffi(flat_error)]
pub enum MobileError {
    #[error("{0}")]
    Engine(String),
}

impl From<avatar_engine::EngineError> for MobileError {
    fn from(e: avatar_engine::EngineError) -> Self { MobileError::Engine(e.to_string()) }
}

#[derive(uniffi::Enum, Clone, Copy)]
pub enum Side { Left, Right }

impl From<Side> for avatar_engine::Side {
    fn from(s: Side) -> Self { match s { Side::Left => avatar_engine::Side::Left, Side::Right => avatar_engine::Side::Right } }
}

#[derive(uniffi::Object)]
pub struct AvatarBundle {
    inner: avatar_engine::Bundle,
}

#[uniffi::export]
impl AvatarBundle {
    /// The bundle of its files: path in the bundle -> bytes.
    #[uniffi::constructor]
    pub fn new(files: HashMap<String, Vec<u8>>) -> Result<Arc<Self>, MobileError> {
        Ok(Arc::new(AvatarBundle { inner: avatar_engine::Bundle::from_files(&files)? }))
    }
}

#[derive(uniffi::Object)]
pub struct AvatarEngine {
    inner: Mutex<avatar_engine::AvatarEngine>,
}

#[uniffi::export]
impl AvatarEngine {
    #[uniffi::constructor]
    pub fn new(bundle: Arc<AvatarBundle>, selection: HashMap<String, String>) -> Result<Arc<Self>, MobileError> {
        let selection: BTreeMap<String, String> = selection.into_iter().collect();
        Ok(Arc::new(AvatarEngine { inner: Mutex::new(avatar_engine::AvatarEngine::new(&bundle.inner, &selection)?) }))
    }
    pub fn set_channel(&self, name: String, value: f32) -> Result<(), MobileError> {
        Ok(self.inner.lock().unwrap().set_channel(&name, value)?)
    }
    pub fn set_feeling(&self, name: String, value: f32) -> Result<(), MobileError> {
        Ok(self.inner.lock().unwrap().set_feeling(&name, value)?)
    }
    pub fn set_look(&self, x: f32, y: f32, head: f32) { self.inner.lock().unwrap().set_look(x, y, head) }
    pub fn set_arm(&self, side: Side, fore: f32) { self.inner.lock().unwrap().set_arm(side.into(), fore) }
    pub fn set_leg(&self, side: Side, thigh: f32, shin: f32) { self.inner.lock().unwrap().set_leg(side.into(), thigh, shin) }
    pub fn snap(&self) { self.inner.lock().unwrap().snap() }
    pub fn tick(&self, dt: f32) { self.inner.lock().unwrap().tick(dt) }
    /// The shown pose drawn: width x height RGBA (opaque). Copied out of the engine's buffer (UniFFI hands bytes over
    /// by copy).
    pub fn render(&self, width: u32, height: u32) -> Vec<u8> { self.inner.lock().unwrap().render(width, height).to_vec() }
    pub fn missing(&self) -> Vec<String> { self.inner.lock().unwrap().missing().to_vec() }
}
