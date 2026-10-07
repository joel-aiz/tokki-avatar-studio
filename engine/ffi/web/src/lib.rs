//! The engine for the web (wasm-bindgen). The frame stays in the wasm memory: framePtr/frameLen view it without a copy.
use std::collections::{BTreeMap, HashMap};
use std::sync::Arc;
use wasm_bindgen::prelude::*;

fn err(e: impl std::fmt::Display) -> JsError { JsError::new(&e.to_string()) }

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
    pub fn build(&self) -> Result<Bundle, JsError> {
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
    pub fn new(bytes: &[u8]) -> Result<Performance, JsError> {
        Ok(Performance { inner: Arc::new(avatar_engine::performance::Performance::from_json(bytes).map_err(err)?) })
    }
    #[wasm_bindgen(getter)]
    pub fn duration(&self) -> f64 { self.inner.duration() }
    /// The lines as JSON: [{speaker, text, start, end}].
    #[wasm_bindgen(js_name = linesJson)]
    pub fn lines_json(&self) -> String {
        let lines: Vec<serde_json::Value> = self.inner.lines().iter()
            .map(|l| serde_json::json!({"speaker": l.speaker, "text": l.text, "start": l.t0, "end": l.t1}))
            .collect();
        serde_json::Value::Array(lines).to_string()
    }
    /// The index of the line said at the moment (into linesJson), -1 when none.
    #[wasm_bindgen(js_name = saidLine)]
    pub fn said_line(&self, seconds: f64) -> i32 { self.inner.said(seconds).map_or(-1, |(i, _)| i as i32) }
    /// How many characters of that line are said (0 when none).
    #[wasm_bindgen(js_name = saidChars)]
    pub fn said_chars(&self, seconds: f64) -> u32 { self.inner.said(seconds).map_or(0, |(_, n)| n) }
}

#[wasm_bindgen]
pub struct AvatarEngine { inner: avatar_engine::AvatarEngine }

fn side(left: bool) -> avatar_engine::Side { if left { avatar_engine::Side::Left } else { avatar_engine::Side::Right } }

#[wasm_bindgen]
impl AvatarEngine {
    #[wasm_bindgen(constructor)]
    pub fn new(bundle: &Bundle, selection_json: &str) -> Result<AvatarEngine, JsError> {
        let selection: BTreeMap<String, String> = serde_json::from_str(selection_json).map_err(err)?;
        Ok(AvatarEngine { inner: avatar_engine::AvatarEngine::new(&bundle.inner, &selection).map_err(err)? })
    }
    #[wasm_bindgen(js_name = setChannel)]
    pub fn set_channel(&mut self, name: &str, value: f32) -> Result<(), JsError> { self.inner.set_channel(name, value).map_err(err) }
    #[wasm_bindgen(js_name = setFeeling)]
    pub fn set_feeling(&mut self, name: &str, value: f32) -> Result<(), JsError> { self.inner.set_feeling(name, value).map_err(err) }
    #[wasm_bindgen(js_name = setLook)]
    pub fn set_look(&mut self, x: f32, y: f32, head: f32) { self.inner.set_look(x, y, head) }
    #[wasm_bindgen(js_name = setArm)]
    pub fn set_arm(&mut self, left: bool, fore: f32) { self.inner.set_arm(side(left), fore) }
    #[wasm_bindgen(js_name = setLeg)]
    pub fn set_leg(&mut self, left: bool, thigh: f32, shin: f32) { self.inner.set_leg(side(left), thigh, shin) }
    /// Plays a performance from its start; throws (nothing changes) when the avatar lacks something it names.
    pub fn play(&mut self, performance: &Performance) -> Result<(), JsError> {
        self.inner.play(performance.inner.clone()).map_err(err)
    }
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
