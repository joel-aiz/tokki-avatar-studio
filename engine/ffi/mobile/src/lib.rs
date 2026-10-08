//! The engine for Swift and Kotlin (UniFFI): the core's API behind objects the apps hold.
use std::collections::{BTreeMap, HashMap};
use std::sync::{Arc, Mutex, MutexGuard};

uniffi::setup_scaffolding!();

/// What a call throws: one of two kinds, each with the engine's message (which never repeats a user's words).
#[derive(Debug, thiserror::Error, uniffi::Error)]
#[uniffi(flat_error)]
pub enum MobileError {
    /// What the app gave was not taken (a message too long, a time that is no time, labels that do not parse or name
    /// what the bundle lacks, a blend out of range) and nothing changed: the app may show the message and go on.
    #[error("{0}")]
    Refused(String),
    /// Everything else: a bundle or a plan that is broken or of another version, a name the avatar lacks.
    #[error("{0}")]
    Engine(String),
}

impl From<avatar_engine::EngineError> for MobileError {
    fn from(e: avatar_engine::EngineError) -> Self {
        match e {
            avatar_engine::EngineError::Input(_) => MobileError::Refused(e.to_string()),
            _ => MobileError::Engine(e.to_string()),
        }
    }
}

#[derive(uniffi::Enum, Clone, Copy)]
pub enum Side { Left, Right }

impl From<Side> for avatar_engine::Side {
    fn from(s: Side) -> Self { match s { Side::Left => avatar_engine::Side::Left, Side::Right => avatar_engine::Side::Right } }
}

/// Who says a message of a chat.
#[derive(uniffi::Enum, Clone, Copy)]
pub enum Who { Me, Other }

impl From<Who> for avatar_engine::chat::Who {
    fn from(w: Who) -> Self { match w { Who::Me => avatar_engine::chat::Who::Me, Who::Other => avatar_engine::chat::Who::Other } }
}

/// A line of a performance or of a chat: its number, whether it is said by "me", what, and from when to when
/// (seconds). Of a `Performance`: `number` is the line's index in the plan and `mine` is "said by the avatar the plan
/// belongs to". Of a `Chat`: the message's number (it runs on for the chat's whole life) and "said by me", on the app's
/// clock.
#[derive(uniffi::Record)]
pub struct SpokenLine {
    pub number: u64,
    pub mine: bool,
    pub text: String,
    pub start: f64,
    pub end: f64,
}

/// What is being said at a moment: the line's number (see `SpokenLine`) and how many characters of it are said.
#[derive(uniffi::Record)]
pub struct Said {
    pub line: u64,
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
        self.inner.lines().iter().enumerate()
            .map(|(k, l)| SpokenLine { number: k as u64, mine: l.speaker == "bot", text: l.text.clone(), start: l.t0, end: l.t1 })
            .collect()
    }
    pub fn said(&self, seconds: f64) -> Option<Said> {
        self.inner.said(seconds).map(|(line, chars)| Said { line: line as u64, chars })
    }
}

/// Both avatars' plans of a chat at a moment.
#[derive(uniffi::Record)]
pub struct ChatPlans {
    pub me: Arc<Performance>,
    pub other: Arc<Performance>,
}

/// A live chat: messages come one by one (`say`), and after each both avatars' acting plans are made again (`plans`).
/// Play a plan at `now - plan origin` on the app's clock (the engine does: `seek(now)`), and swap to a new plan with
/// `playBlended(performance:blend:)`.
#[derive(uniffi::Object)]
pub struct Chat {
    inner: Mutex<avatar_engine::chat::Chat>,
}

impl Chat {
    /// The chat, even after a panic poisoned the lock (a panic across the FFI would take the app down; a `say` that
    /// fails leaves the chat as it was).
    fn chat(&self) -> MutexGuard<'_, avatar_engine::chat::Chat> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner())
    }
}

#[uniffi::export]
impl Chat {
    /// A chat of the bundle's rules. `rate`: syllables a second (nil: the actor's pace; 0 is refused); `atOnce`: a
    /// message is shown whole (else as it is said); `seed`: what the eyes' rhythm is drawn from (give each chat its own).
    #[uniffi::constructor(default(rate = None, at_once = true, seed = 0))]
    pub fn new(bundle: Arc<AvatarBundle>, rate: Option<f64>, at_once: bool, seed: u64) -> Result<Arc<Self>, MobileError> {
        if rate == Some(0.0) {
            return Err(MobileError::Refused("a rate of 0 is no rate: leave it out for the actor's pace".into()));
        }
        Ok(Arc::new(Chat { inner: Mutex::new(avatar_engine::chat::Chat::with(&bundle.inner, rate, at_once, seed)?) }))
    }
    /// A message is said. `at`: the app's clock when it came (nil: it follows the message before). `labelsJson`:
    /// `{"emotion"?, "intensity"?, "beats"?, "hidden"?, "reaction"?}` as a model judged it (nil: the word rules judge).
    /// Returns the message's number. Throws `Refused` (the chat as it was) for a text too long, an `at` that is no time
    /// or is before the message before, labels that do not parse or name what the bundle lacks.
    pub fn say(&self, who: Who, text: String, at: Option<f64>, labels_json: Option<String>) -> Result<u64, MobileError> {
        let labels = labels_json.as_deref().map(avatar_engine::line::labels_from_json).transpose()?;
        Ok(self.chat().say(who.into(), &text, at, labels)?)
    }
    /// Both avatars' plans at `now` on the app's clock, lasting a minute past it. Throws for a `now` that is no time.
    pub fn plans(&self, now: f64) -> Result<ChatPlans, MobileError> {
        let (me, other) = self.chat().plans(now)?;
        Ok(ChatPlans { me: Arc::new(Performance { inner: me }), other: Arc::new(Performance { inner: other }) })
    }
    /// The messages of the chat's window (those since its last fold), with when each is said on the app's clock.
    pub fn lines(&self) -> Vec<SpokenLine> {
        self.chat().lines().into_iter()
            .map(|l| SpokenLine { number: l.number, mine: l.who == avatar_engine::chat::Who::Me, text: l.text, start: l.start, end: l.end })
            .collect()
    }
    /// The message said at `now` on the app's clock (as `plans(now:)` takes it) and how many of its characters are
    /// said; nil between messages.
    pub fn said(&self, now: f64) -> Option<Said> {
        self.chat().said(now).map(|(line, chars)| Said { line, chars })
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
    /// Takes up a new plan at the moment last shown (`seek`), blended in from what is on screen over `blend` seconds.
    /// `Refused` (nothing changes) for a `blend` that is no number, below 0 or above 10 s; `Engine` (nothing changes)
    /// when the avatar lacks something the plan names. A `blend` of 0 or nothing playing: as `play`.
    pub fn play_blended(&self, performance: Arc<Performance>, blend: f64) -> Result<(), MobileError> {
        Ok(self.engine().play_blended(performance.inner.clone(), blend)?)
    }
    /// Shows the moment `seconds` (the app's clock; the plan is read at `seconds` minus its origin) of the playing performance (kept inside it; nothing when none plays).
    pub fn seek(&self, seconds: f64) { self.engine().seek(seconds) }
    pub fn stop(&self) { self.engine().stop() }
    pub fn playing(&self) -> bool { self.engine().playing() }
    pub fn missing(&self) -> Vec<String> { self.engine().missing().to_vec() }
}
