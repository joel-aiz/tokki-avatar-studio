//! The engine for Swift and Kotlin (UniFFI): the core's API behind objects the apps hold.
use std::collections::{BTreeMap, HashMap};
use std::sync::{Arc, Mutex, MutexGuard};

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

/// A line of a performance: who says it, what, and from when to when (seconds).
#[derive(uniffi::Record)]
pub struct SpokenLine {
    pub speaker: String,
    pub text: String,
    pub start: f64,
    pub end: f64,
}

/// What is being said at a moment: the index into `lines()` and how many characters of it are said.
#[derive(uniffi::Record)]
pub struct Said {
    pub line: u32,
    pub chars: u32,
}

/// A performance plan, loaded once and playable by several engines.
#[derive(uniffi::Object)]
pub struct Performance {
    inner: Arc<avatar_engine::performance::Performance>,
}

#[uniffi::export]
impl Performance {
    #[uniffi::constructor]
    pub fn new(json: Vec<u8>) -> Result<Arc<Self>, MobileError> {
        Ok(Arc::new(Performance { inner: Arc::new(avatar_engine::performance::Performance::from_json(&json)?) }))
    }
    pub fn duration(&self) -> f64 { self.inner.duration() }
    pub fn lines(&self) -> Vec<SpokenLine> {
        self.inner.lines().iter()
            .map(|l| SpokenLine { speaker: l.speaker.clone(), text: l.text.clone(), start: l.t0, end: l.t1 })
            .collect()
    }
    pub fn said(&self, seconds: f64) -> Option<Said> {
        self.inner.said(seconds).map(|(line, chars)| Said { line: line as u32, chars })
    }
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

impl AvatarEngine {
    /// The engine, even after a panic poisoned the lock (a panic across the FFI would take the app down).
    fn engine(&self) -> MutexGuard<'_, avatar_engine::AvatarEngine> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner())
    }
}

#[uniffi::export]
impl AvatarEngine {
    #[uniffi::constructor]
    pub fn new(bundle: Arc<AvatarBundle>, selection: HashMap<String, String>) -> Result<Arc<Self>, MobileError> {
        let selection: BTreeMap<String, String> = selection.into_iter().collect();
        Ok(Arc::new(AvatarEngine { inner: Mutex::new(avatar_engine::AvatarEngine::new(&bundle.inner, &selection)?) }))
    }
    pub fn set_channel(&self, name: String, value: f32) -> Result<(), MobileError> {
        Ok(self.engine().set_channel(&name, value)?)
    }
    pub fn set_feeling(&self, name: String, value: f32) -> Result<(), MobileError> {
        Ok(self.engine().set_feeling(&name, value)?)
    }
    pub fn set_look(&self, x: f32, y: f32, head: f32) { self.engine().set_look(x, y, head) }
    pub fn set_arm(&self, side: Side, fore: f32) { self.engine().set_arm(side.into(), fore) }
    pub fn set_leg(&self, side: Side, thigh: f32, shin: f32) { self.engine().set_leg(side.into(), thigh, shin) }
    pub fn snap(&self) { self.engine().snap() }
    pub fn tick(&self, dt: f32) { self.engine().tick(dt) }
    /// The shown pose drawn: width x height RGBA (opaque). Copied out of the engine's buffer (UniFFI hands bytes over
    /// by copy).
    pub fn render(&self, width: u32, height: u32) -> Vec<u8> { self.engine().render(width, height).to_vec() }
    /// The shown pose drawn straight into the app's own memory (no copy, nothing allocated): `length` bytes at
    /// `address`, which must be width x height x 4, RGBA, opaque. False, the memory untouched, when the address is
    /// null, the length does not fit the size, or the size is 0 or over the limit.
    ///
    /// The app answers for the memory: `length` writable bytes at `address`, alive and used by nothing else until
    /// this returns. The engine cannot check that; a wrong address corrupts the app's memory.
    pub fn render_into(&self, address: u64, length: u64, width: u32, height: u32) -> bool {
        let Ok(length) = usize::try_from(length) else { return false };
        if address == 0 || (width as u64) * (height as u64) * 4 != length as u64 {
            return false;
        }
        // SAFETY: the caller's contract above; the length was checked against the size just now.
        let buf = unsafe { std::slice::from_raw_parts_mut(address as usize as *mut u8, length) };
        self.engine().render_into(buf, width, height)
    }
    /// Plays a performance from its start; an error (nothing changes) when the avatar lacks something it names.
    pub fn play(&self, performance: Arc<Performance>) -> Result<(), MobileError> {
        Ok(self.engine().play(performance.inner.clone())?)
    }
    /// Shows the moment `seconds` of the playing performance (kept inside it; nothing when none plays).
    pub fn seek(&self, seconds: f64) { self.engine().seek(seconds) }
    pub fn stop(&self) { self.engine().stop() }
    pub fn playing(&self) -> bool { self.engine().playing() }
    pub fn missing(&self) -> Vec<String> { self.engine().missing().to_vec() }
}
