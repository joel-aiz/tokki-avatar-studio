//! The engine for the web (wasm-bindgen). The frame stays in the wasm memory: framePtr/frameLen view it without a copy.
use std::collections::{BTreeMap, HashMap};
use std::sync::Arc;
use wasm_bindgen::prelude::*;

#[wasm_bindgen]
extern "C" {
    /// JS's own Error, made here so that it can be given a name (a wasm-bindgen JsError carries a message only).
    #[wasm_bindgen(js_name = Error)]
    type Thrown;
    #[wasm_bindgen(constructor, js_class = "Error")]
    fn new(message: &str) -> Thrown;
    #[wasm_bindgen(method, setter, js_class = "Error")]
    fn set_name(this: &Thrown, name: &str);
}

/// What a call throws is an Error whose `name` is one of two, with the engine's message (which never repeats a user's
/// words). "Refused": what the page gave was not taken (a message too long, a time that is no time, labels that do not
/// parse or name what the bundle lacks, a blend out of range) and nothing changed: it may show the message and go on.
/// "EngineError": everything else (a bundle or a plan that is broken or of another version, a name the avatar lacks).
const REFUSED: &str = "Refused";
const ENGINE: &str = "EngineError";

fn thrown(name: &str, message: &str) -> JsValue {
    let error = Thrown::new(message);
    error.set_name(name);
    error.into()
}

fn err(e: avatar_engine::EngineError) -> JsValue {
    thrown(if matches!(e, avatar_engine::EngineError::Input(_)) { REFUSED } else { ENGINE }, &e.to_string())
}

#[wasm_bindgen]
pub struct BundleBuilder { files: HashMap<String, Vec<u8>> }

#[wasm_bindgen]
pub struct Bundle { inner: avatar_engine::Bundle }

#[wasm_bindgen]
impl BundleBuilder {
    #[wasm_bindgen(constructor)]
    pub fn new() -> BundleBuilder { BundleBuilder { files: HashMap::new() } }
    #[wasm_bindgen(js_name = addFile)]
    pub fn add_file(&mut self, name: String, bytes: Vec<u8>) { self.files.insert(name, bytes); }
    pub fn build(&self) -> Result<Bundle, JsValue> {
        Ok(Bundle { inner: avatar_engine::Bundle::from_files(&self.files).map_err(err)? })
    }
}

/// A performance plan, loaded once and playable by several engines.
#[wasm_bindgen]
pub struct Performance { inner: Arc<avatar_engine::performance::Performance> }

#[wasm_bindgen]
impl Performance {
    /// Throws when the plan is broken.
    #[wasm_bindgen(constructor)]
    pub fn new(bytes: &[u8]) -> Result<Performance, JsValue> {
        Ok(Performance { inner: Arc::new(avatar_engine::performance::Performance::from_json(bytes).map_err(err)?) })
    }
    #[wasm_bindgen(getter)]
    pub fn duration(&self) -> f64 { self.inner.duration() }
    /// The lines as JSON: [{number, mine, text, start, end}]. `number` is the line's index in the plan, `mine` is "said
    /// by the avatar the plan belongs to".
    #[wasm_bindgen(js_name = linesJson)]
    pub fn lines_json(&self) -> String {
        let lines: Vec<serde_json::Value> = self.inner.lines().iter().enumerate()
            .map(|(k, l)| serde_json::json!({"number": k, "mine": l.speaker == "bot", "text": l.text, "start": l.t0, "end": l.t1}))
            .collect();
        serde_json::Value::Array(lines).to_string()
    }
    /// The plan as JSON, in the format `new Performance` reads (the parity test compares it with the Mac's).
    #[wasm_bindgen(js_name = toJson)]
    pub fn to_json(&self) -> String { self.inner.to_json().to_string() }
    /// The index of the line said at the moment (into linesJson), -1 when none.
    #[wasm_bindgen(js_name = saidLine)]
    pub fn said_line(&self, seconds: f64) -> i32 { self.inner.said(seconds).map_or(-1, |(i, _)| i as i32) }
    /// How many characters of that line are said (0 when none).
    #[wasm_bindgen(js_name = saidChars)]
    pub fn said_chars(&self, seconds: f64) -> u32 { self.inner.said(seconds).map_or(0, |(_, n)| n) }
    /// The piece of the plan shown from `from` to `to` of the app's clock (a message's acting, to be played again): it
    /// shows the very same, from the app clock's 0 (`startingAt` puts it where it is played). Its lines keep their
    /// times but not their text. Throws `Refused` for a `to` before `from`, a time that is not one or a piece longer
    /// than an hour.
    pub fn cut(&self, bundle: &Bundle, from: f64, to: f64) -> Result<Performance, JsValue> {
        Ok(Performance { inner: Arc::new(self.inner.cut(&bundle.inner.shared.acting, from, to).map_err(err)?) })
    }
    /// The same plan from the moment `seconds` of the app's clock on (a piece: played from there).
    #[wasm_bindgen(js_name = startingAt)]
    pub fn starting_at(&self, seconds: f64) -> Result<Performance, JsValue> {
        Ok(Performance { inner: Arc::new(self.inner.starting_at(seconds).map_err(err)?) })
    }
}

/// An outfit of parts v2 (the studio's 리깅 테스트, 「데이터 내보내기」), loaded once and worn by several engines.
#[wasm_bindgen]
pub struct WornBody { inner: Arc<avatar_engine::WornBody> }

#[wasm_bindgen]
impl WornBody {
    /// Throws when the file is broken or of another version.
    #[wasm_bindgen(constructor)]
    pub fn new(bytes: &[u8]) -> Result<WornBody, JsValue> {
        Ok(WornBody { inner: Arc::new(avatar_engine::WornBody::from_json(bytes).map_err(err)?) })
    }
    /// Items of parts v2 (the texts of their files) put on the kit, bent by the engine as they move: a top, a bottom,
    /// shoes, socks; or a one-piece outfit, or an item over the whole body. Throws for two of a kind or a broken file.
    pub fn wearing(kit: &V2Kit, items: Vec<String>) -> Result<WornBody, JsValue> {
        let items: Vec<&[u8]> = items.iter().map(|i| i.as_bytes()).collect();
        Ok(WornBody { inner: Arc::new(avatar_engine::WornBody::wearing(&kit.inner, &items).map_err(err)?) })
    }
}

/// What every item of parts v2 is put on (tools/pose_rig_lab/v2_kit.js, kit.json): the body, its bones, the motions.
/// Loaded once for every avatar.
#[wasm_bindgen]
pub struct V2Kit { inner: Arc<avatar_engine::V2Kit> }

#[wasm_bindgen]
impl V2Kit {
    #[wasm_bindgen(constructor)]
    pub fn new(bytes: &[u8]) -> Result<V2Kit, JsValue> {
        Ok(V2Kit { inner: Arc::new(avatar_engine::V2Kit::from_json(bytes).map_err(err)?) })
    }
}

/// Both avatars' plans of a chat at a moment: take each once.
#[wasm_bindgen]
pub struct ChatPlans { me: Option<Performance>, other: Option<Performance> }

#[wasm_bindgen]
impl ChatPlans {
    /// My plan (once: a second call throws).
    #[wasm_bindgen(js_name = takeMe)]
    pub fn take_me(&mut self) -> Result<Performance, JsValue> { self.me.take().ok_or_else(|| thrown(ENGINE, "my plan was taken")) }
    /// The other avatar's plan (once: a second call throws).
    #[wasm_bindgen(js_name = takeOther)]
    pub fn take_other(&mut self) -> Result<Performance, JsValue> { self.other.take().ok_or_else(|| thrown(ENGINE, "the other plan was taken")) }
}

/// A live chat: messages come one by one (`say`), and after each both avatars' acting plans are made again (`plans`).
/// Play a plan at `now - plan origin` on the app's clock (the engine does: `seek(now)`), and swap to a new plan with
/// `playBlended`.
#[wasm_bindgen]
pub struct Chat { inner: avatar_engine::chat::Chat }

/// A seed given as a JS number: a whole number from 0 to 2^53.
fn seed_of(seed: f64) -> Result<u64, JsValue> {
    if seed.is_finite() && seed.fract() == 0.0 && (0.0..=9_007_199_254_740_992.0).contains(&seed) { Ok(seed as u64) } else { Err(thrown(REFUSED, "the seed is not a whole number from 0 to 2^53")) }
}

#[wasm_bindgen]
impl Chat {
    /// A chat of the bundle's rules: messages shown whole, said at the actor's pace, seed 0.
    #[wasm_bindgen(constructor)]
    pub fn new(bundle: &Bundle) -> Chat { Chat { inner: avatar_engine::chat::Chat::new(&bundle.inner) } }
    /// A chat said at `rate` syllables a second (undefined: the actor's pace; 0 throws), its messages shown whole
    /// (`atOnce`) or as they are said, its eyes' rhythm drawn from `seed` (give each chat its own).
    #[wasm_bindgen(js_name = with)]
    pub fn with_settings(bundle: &Bundle, rate: Option<f64>, at_once: bool, seed: f64) -> Result<Chat, JsValue> {
        if rate == Some(0.0) {
            return Err(thrown(REFUSED, "a rate of 0 is no rate: leave it out for the actor's pace"));
        }
        Ok(Chat { inner: avatar_engine::chat::Chat::with(&bundle.inner, rate, at_once, seed_of(seed)?).map_err(err)? })
    }
    /// A message is said. `at`: the app's clock when it came (undefined: it follows the message before). `labelsJson`:
    /// `{"emotion"?, "intensity"?, "beats"?, "hidden"?, "reaction"?}` as a model judged it (undefined: the word rules
    /// judge). Returns the message's number. Throws an Error named "Refused" (the chat as it was) for a text too long,
    /// an `at` that is no time or is before the message before, labels that do not parse or name what the bundle lacks.
    pub fn say(&mut self, mine: bool, text: &str, at: Option<f64>, labels_json: Option<String>) -> Result<f64, JsValue> {
        let labels = labels_json.as_deref().map(avatar_engine::line::labels_from_json).transpose().map_err(err)?;
        let who = if mine { avatar_engine::chat::Who::Me } else { avatar_engine::chat::Who::Other };
        self.inner.say(who, text, at, labels).map(|number| number as f64).map_err(err)
    }
    /// Both avatars' plans at `now` on the app's clock, lasting a minute past it.
    pub fn plans(&mut self, now: f64) -> Result<ChatPlans, JsValue> {
        let (me, other) = self.inner.plans(now).map_err(err)?;
        Ok(ChatPlans { me: Some(Performance { inner: me }), other: Some(Performance { inner: other }) })
    }
    /// The messages of the chat's window as JSON: [{number, mine, text, start, end}] (`mine`: said by me; times on the
    /// app's clock).
    #[wasm_bindgen(js_name = linesJson)]
    pub fn lines_json(&self) -> String {
        let lines: Vec<serde_json::Value> = self.inner.lines().iter()
            .map(|l| serde_json::json!({"number": l.number, "mine": l.who == avatar_engine::chat::Who::Me, "text": l.text, "start": l.start, "end": l.end}))
            .collect();
        serde_json::Value::Array(lines).to_string()
    }
    /// The number of the message said at `now` (the app's clock), -1 between messages.
    #[wasm_bindgen(js_name = saidLine)]
    pub fn said_line(&self, now: f64) -> f64 { self.inner.said(now).map_or(-1.0, |(number, _)| number as f64) }
    /// How many characters of that message are said (0 when none).
    #[wasm_bindgen(js_name = saidChars)]
    pub fn said_chars(&self, now: f64) -> u32 { self.inner.said(now).map_or(0, |(_, n)| n) }
    /// Interrupts the chat's acting at `now` (the app's clock): the message being said is cut off and those still
    /// waiting are not acted. True when the chat changed: take the `plans(now)` and give them to both engines with
    /// `playBlended` over `interruptBlend()` seconds. False when both avatars were waiting already.
    pub fn interrupt(&mut self, now: f64) -> Result<bool, JsValue> {
        self.inner.interrupt(now).map_err(err)
    }
    /// Seconds the plans of an interrupted chat are blended in over.
    #[wasm_bindgen(js_name = interruptBlend)]
    pub fn interrupt_blend(&self) -> f64 { self.inner.interrupt_blend() }
    /// An avatar is directed without a message (`mine`: mine) at `at` on the app's clock: `directionJson` is
    /// `{"gaze"?, "head"?, "feel"?, "parts"?, "hold"?}`; one held `"hold": "until released"` lasts till the next message
    /// or `release`. Returns its number. Throws an Error named "Refused" (the chat as it was) for one that is not one.
    pub fn direct(&mut self, mine: bool, direction_json: &str, at: Option<f64>) -> Result<f64, JsValue> {
        let who = if mine { avatar_engine::chat::Who::Me } else { avatar_engine::chat::Who::Other };
        self.inner.direct(who, direction_json, at).map(|number| number as f64).map_err(err)
    }
    /// An avatar is directed with one of the bundle's presets by its id ("event_typing" ...), as `direct`.
    #[wasm_bindgen(js_name = directPreset)]
    pub fn direct_preset(&mut self, mine: bool, id: &str, at: Option<f64>) -> Result<f64, JsValue> {
        let who = if mine { avatar_engine::chat::Who::Me } else { avatar_engine::chat::Who::Other };
        self.inner.direct_preset(who, id, at).map(|number| number as f64).map_err(err)
    }
    /// The avatar lets go of a direction it holds till it is released; false if it holds none.
    pub fn release(&mut self, mine: bool, at: f64) -> Result<bool, JsValue> {
        let who = if mine { avatar_engine::chat::Who::Me } else { avatar_engine::chat::Who::Other };
        self.inner.release(who, at).map_err(err)
    }
    /// The ids of the bundle's presets of a group ("event" or "idle") as JSON: ["event_typing", ...].
    #[wasm_bindgen(js_name = presetsJson)]
    pub fn presets_json(&self, group: &str) -> String {
        serde_json::Value::from(self.inner.presets(group)).to_string()
    }
}

#[wasm_bindgen]
pub struct AvatarEngine { inner: avatar_engine::AvatarEngine }

fn side(left: bool) -> avatar_engine::Side { if left { avatar_engine::Side::Left } else { avatar_engine::Side::Right } }

#[wasm_bindgen]
impl AvatarEngine {
    #[wasm_bindgen(constructor)]
    pub fn new(bundle: &Bundle, selection_json: &str) -> Result<AvatarEngine, JsValue> {
        let selection: BTreeMap<String, String> = serde_json::from_str(selection_json).map_err(|e| thrown(ENGINE, &format!("the selection is not JSON of slot: item ({e})")))?;
        Ok(AvatarEngine { inner: avatar_engine::AvatarEngine::new(&bundle.inner, &selection).map_err(err)? })
    }
    #[wasm_bindgen(js_name = setChannel)]
    pub fn set_channel(&mut self, name: &str, value: f32) -> Result<(), JsValue> { self.inner.set_channel(name, value).map_err(err) }
    #[wasm_bindgen(js_name = setFeeling)]
    pub fn set_feeling(&mut self, name: &str, value: f32) -> Result<(), JsValue> { self.inner.set_feeling(name, value).map_err(err) }
    #[wasm_bindgen(js_name = setLook)]
    pub fn set_look(&mut self, x: f32, y: f32, head: f32) { self.inner.set_look(x, y, head) }
    #[wasm_bindgen(js_name = setArm)]
    pub fn set_arm(&mut self, left: bool, fore: f32) { self.inner.set_arm(side(left), fore) }
    #[wasm_bindgen(js_name = setLeg)]
    pub fn set_leg(&mut self, left: bool, thigh: f32, shin: f32) { self.inner.set_leg(side(left), thigh, shin) }
    /// Wears an outfit of parts v2 in place of the selection's clothes and body. What played is stopped (the page plays the
    /// plan it had again), and the fixed motions are the outfit's till `takeOff`.
    pub fn wear(&mut self, body: &WornBody) { self.inner.wear(Some(Arc::clone(&body.inner))) }
    #[wasm_bindgen(js_name = takeOff)]
    pub fn take_off(&mut self) { self.inner.wear(None) }
    /// Plays a performance from its start; throws (nothing changes) when the avatar lacks something it names.
    pub fn play(&mut self, performance: &Performance) -> Result<(), JsValue> {
        self.inner.play(performance.inner.clone()).map_err(err)
    }
    /// Takes up a new plan at the moment last shown (`seek`), blended in from what is on screen over `blend` seconds.
    /// Throws "Refused" (nothing changes) for a `blend` that is no number, below 0 or above 10 s, and "EngineError"
    /// (nothing changes) when the avatar lacks something the plan names; a `blend` of 0 or nothing playing: as `play`.
    #[wasm_bindgen(js_name = playBlended)]
    pub fn play_blended(&mut self, performance: &Performance, blend: f64) -> Result<(), JsValue> {
        self.inner.play_blended(performance.inner.clone(), blend).map_err(err)
    }
    /// Plays a fixed motion of the bundle as it is (the studio's motion tab), from `at` of the app's clock, blended in
    /// from what is on screen over `blend` seconds; it is held on its last frame after its end (`playing` is then
    /// false; the dials stay off until the page calls `playBlended`, `play` or `stop`, which it must then do). Throws
    /// "Refused" (nothing changes) for a name the bundle has not, an `at` that is no time or a `blend` out of range.
    #[wasm_bindgen(js_name = playMotion)]
    pub fn play_motion(&mut self, name: &str, at: f64, blend: f64) -> Result<(), JsValue> {
        self.inner.play_motion(name, at, blend).map_err(err)
    }
    /// The names of the bundle's fixed motions as JSON, sorted: ["angry", "cry", ...].
    #[wasm_bindgen(js_name = motionNamesJson)]
    pub fn motion_names_json(&self) -> String { serde_json::Value::from(self.inner.motion_names()).to_string() }
    /// A fixed motion's length in seconds, -1 for a name the bundle has not.
    #[wasm_bindgen(js_name = motionDuration)]
    pub fn motion_duration(&self, name: &str) -> f64 { self.inner.motion_duration(name).unwrap_or(-1.0) }
    /// Shows the moment `seconds` of the app's clock (the plan is read at `seconds` minus its origin).
    pub fn seek(&mut self, seconds: f64) { self.inner.seek(seconds) }
    pub fn stop(&mut self) { self.inner.stop() }
    pub fn playing(&self) -> bool { self.inner.playing() }
    pub fn snap(&mut self) { self.inner.snap() }
    pub fn tick(&mut self, dt: f32) { self.inner.tick(dt) }
    /// Draws the frame; an empty one (size 0 or too large) leaves frameLen 0.
    pub fn render(&mut self, width: u32, height: u32) { self.inner.render(width, height); }
    /// Where the last frame is in the wasm memory. JS must re-read framePtr, frameLen and memory.buffer after every
    /// render, never caching a view: memory growth detaches views, and a size change moves the frame.
    #[wasm_bindgen(js_name = framePtr)]
    pub fn frame_ptr(&self) -> usize { self.inner.frame().as_ptr() as usize }
    /// Byte length of the last frame (0 when nothing was drawn); read it again after every render, as framePtr.
    #[wasm_bindgen(js_name = frameLen)]
    pub fn frame_len(&self) -> usize { self.inner.frame().len() }
    #[wasm_bindgen(js_name = frameCopy)]
    pub fn frame_copy(&self) -> Vec<u8> { self.inner.frame().to_vec() }
    pub fn missing(&self) -> Vec<String> { self.inner.missing().to_vec() }
}
