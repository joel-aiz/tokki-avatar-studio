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
    /// The GPU is not there or failed (GpuContext, GpuSurface): the app draws on the CPU (`renderInto`) from then on.
    #[error("{0}")]
    Gpu(String),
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
    /// The plan as JSON, in the format `Performance(json:)` reads: to keep a piece of it (`cut`) on a disk.
    pub fn to_json(&self) -> String { self.inner.to_json().to_string() }
    /// The piece of the plan shown from `from` to `to` of the app's clock (a message's acting, to be played again): it
    /// shows the very same, from the app clock's 0 (`startingAt` puts it where it is played). Its lines keep their
    /// times but not their text. Throws `Refused` for a `to` before `from`, a time that is not one or a piece longer
    /// than an hour.
    pub fn cut(&self, bundle: Arc<AvatarBundle>, from: f64, to: f64) -> Result<Arc<Performance>, MobileError> {
        Ok(Arc::new(Performance { inner: Arc::new(self.inner.cut(&bundle.inner.shared.acting, from, to)?) }))
    }
    /// The same plan from the moment `seconds` of the app's clock on (a piece: played from there). Throws `Refused`
    /// for a time that is not one.
    pub fn starting_at(&self, seconds: f64) -> Result<Arc<Performance>, MobileError> {
        Ok(Arc::new(Performance { inner: Arc::new(self.inner.starting_at(seconds)?) }))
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
///
/// The calls that change the chat (`say`, `plans`, `interrupt`, `direct`, `directPreset`, `release`) wait for each
/// other. The ones an app calls every frame do not wait for them: `lines` and `said` read the lines as of the last
/// change, and `startMargin` and `interruptBlend` are the bundle's. So an app may plan on a thread of its own while
/// its UI thread shows the bubble.
#[derive(uniffi::Object)]
pub struct Chat {
    inner: Mutex<avatar_engine::chat::Chat>,
    /// the chat's lines as of its last change
    lines: Mutex<Arc<Vec<avatar_engine::chat::ChatLine>>>,
    start_margin: f64,
    interrupt_blend: f64,
}

impl Chat {
    /// The chat, even after a panic poisoned the lock (a panic across the FFI would take the app down; a `say` that
    /// fails leaves the chat as it was).
    fn chat(&self) -> MutexGuard<'_, avatar_engine::chat::Chat> {
        self.inner.lock().unwrap_or_else(|e| e.into_inner())
    }

    /// `f` on the chat, then the lines kept for `lines` and `said` taken from it (also when `f` failed: a failed call
    /// leaves the chat as it was).
    fn change<T>(&self, f: impl FnOnce(&mut avatar_engine::chat::Chat) -> T) -> T {
        let mut chat = self.chat();
        let out = f(&mut chat);
        *self.lines.lock().unwrap_or_else(|e| e.into_inner()) = Arc::new(chat.lines());
        out
    }

    fn kept_lines(&self) -> Arc<Vec<avatar_engine::chat::ChatLine>> {
        self.lines.lock().unwrap_or_else(|e| e.into_inner()).clone()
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
        let chat = avatar_engine::chat::Chat::with(&bundle.inner, rate, at_once, seed)?;
        let (start_margin, interrupt_blend) = (chat.start_margin(), chat.interrupt_blend());
        let lines = Mutex::new(Arc::new(chat.lines()));
        Ok(Arc::new(Chat { inner: Mutex::new(chat), lines, start_margin, interrupt_blend }))
    }
    /// A message is said. `at`: the app's clock when it came (nil: it follows the message before). `labelsJson`:
    /// `{"emotion"?, "intensity"?, "beats"?, "hidden"?, "reaction"?}` as a model judged it (nil: the word rules judge).
    /// Returns the message's number. Throws `Refused` (the chat as it was) for a text too long, an `at` that is no time
    /// or is before the message before, labels that do not parse or name what the bundle lacks.
    pub fn say(&self, who: Who, text: String, at: Option<f64>, labels_json: Option<String>) -> Result<u64, MobileError> {
        let labels = labels_json.as_deref().map(avatar_engine::line::labels_from_json).transpose()?;
        Ok(self.change(|c| c.say(who.into(), &text, at, labels))?)
    }
    /// Both avatars' plans at `now` on the app's clock, lasting a minute past it. Throws for a `now` that is no time.
    pub fn plans(&self, now: f64) -> Result<ChatPlans, MobileError> {
        let (me, other) = self.change(|c| c.plans(now))?;
        Ok(ChatPlans { me: Arc::new(Performance { inner: me }), other: Arc::new(Performance { inner: other }) })
    }
    /// The messages of the chat's window (those since its last fold), with when each is said on the app's clock, as
    /// of the last change (it does not wait for a `plans` being made on another thread).
    pub fn lines(&self) -> Vec<SpokenLine> {
        self.kept_lines().iter()
            .map(|l| SpokenLine { number: l.number, mine: l.who == avatar_engine::chat::Who::Me, text: l.text.clone(), start: l.start, end: l.end })
            .collect()
    }
    /// The message said at `now` on the app's clock (as `plans(now:)` takes it) and how many of its characters are
    /// said; nil between messages. As of the last change (it does not wait for a `plans` being made).
    pub fn said(&self, now: f64) -> Option<Said> {
        avatar_engine::chat::said_in(&self.kept_lines(), now).map(|(line, chars)| Said { line, chars })
    }
    /// Seconds after its arrival a message starts at the earliest. An app that judges a message with a model before
    /// saying it counts the time the judging took against it: say the message `at` its arrival, not after the wait,
    /// and the wait should stay under this.
    pub fn start_margin(&self) -> f64 { self.start_margin }
    /// Interrupts the chat's acting at `now` on the app's clock: the message being said is cut off and those still
    /// waiting are not acted. True when the chat changed: ask for the `plans(now:)` and give them to both engines
    /// with `playBlended` over `interruptBlend()` seconds. False when both avatars were waiting already. Throws for a
    /// `now` that is no time.
    pub fn interrupt(&self, now: f64) -> Result<bool, MobileError> {
        Ok(self.change(|c| c.interrupt(now))?)
    }
    /// Seconds the plans of an interrupted chat are blended in over.
    pub fn interrupt_blend(&self) -> f64 { self.interrupt_blend }
    /// An avatar is directed without a message at `at` on the app's clock (nil: after the message before):
    /// `directionJson` is `{"gaze"?, "head"?, "feel"?, "parts"?, "hold"?}`. What it was doing is let go first; one held
    /// `"hold": "until released"` lasts till the next message or `release`. Returns its number (a line with no text).
    /// Throws `Refused` (the chat as it was) for a direction that is not one or an `at` that is no time.
    pub fn direct(&self, who: Who, direction_json: String, at: Option<f64>) -> Result<u64, MobileError> {
        Ok(self.change(|c| c.direct(who.into(), &direction_json, at))?)
    }
    /// An avatar is directed with one of the bundle's presets by its id (`presets("event")`: "event_typing" ...), as
    /// `direct`. Throws `Refused` for an id the bundle lacks.
    pub fn direct_preset(&self, who: Who, id: String, at: Option<f64>) -> Result<u64, MobileError> {
        Ok(self.change(|c| c.direct_preset(who.into(), &id, at))?)
    }
    /// The avatar lets go of a direction it holds till it is released, at `at` on the app's clock: its eyes come back
    /// and it waits. False, and nothing changed, if it holds none.
    pub fn release(&self, who: Who, at: f64) -> Result<bool, MobileError> {
        Ok(self.change(|c| c.release(who.into(), at))?)
    }
    /// The ids of the bundle's presets of a group: "event" (what an app directs at an event of its screen) or "idle"
    /// (what an avatar does by itself while it waits).
    pub fn presets(&self, group: String) -> Vec<String> { self.chat().presets(&group) }
}

/// The most messages before a judged message that `judgeRequest` takes (the earlier ones are cut; the engine uses the
/// last few).
const CONTEXT_CUT: usize = 64;

/// A message said before the one that is judged. `mine`: said by the sender of the judged message.
#[derive(uniffi::Record)]
pub struct SaidBefore {
    pub mine: bool,
    pub text: String,
}

/// What to ask the acting model of a message: send `system` and `user` to the model with `grammar` (GBNF) and at most
/// `runTokens` tokens; the answer has `count` lines of beats. `maxTokens` is the studio's own budget, kept as it sends
/// it: it can cut an answer before its last (category) line. The grammar ends an answer by itself, so a runner is given
/// the larger `runTokens`, and an answer that ends within `maxTokens` is the same either way.
#[derive(uniffi::Record)]
pub struct JudgeRequest {
    pub system: String,
    pub user: String,
    pub grammar: String,
    pub max_tokens: u32,
    pub run_tokens: u32,
    pub count: u32,
}

/// A token of the model's answer and the log of the probability it was chosen with.
#[derive(uniffi::Record, Clone)]
pub struct JudgeToken {
    pub piece: String,
    pub logprob: f64,
}

/// What a model's answer comes to. `labelsJson`: for `Chat.say(labelsJson:)`; nil when the word rules should act the
/// message (the answer could not be read, or is held back: `blocked`). `blocked`: the filter holds the message back
/// (`category`, `severity`); it should not be acted.
#[derive(uniffi::Record)]
pub struct Judged {
    pub labels_json: Option<String>,
    pub blocked: bool,
    pub category: String,
    pub severity: u32,
}

/// The answer format of the acting model the app runs: `v4` for the v5 model (`qwen-acting-v5-Q4_K_M`: a face and an act
/// a sentence), `v6` for the Gemma models (`gemma4-e2b-...` with the acting adapter `acting-gemma-c3...`: the v4 line
/// with the model's own gesture after the level). Ask and read with the same one.
#[derive(uniffi::Enum, Clone, Copy, Debug, PartialEq, Eq)]
pub enum JudgeFormat {
    V4,
    V6,
}

impl From<JudgeFormat> for avatar_engine::judge::Format {
    fn from(format: JudgeFormat) -> Self {
        match format {
            JudgeFormat::V4 => avatar_engine::judge::Format::V4,
            JudgeFormat::V6 => avatar_engine::judge::Format::V6,
        }
    }
}

/// The model's answer to a request, with its tokens' log probabilities if the model gave them.
#[derive(uniffi::Record)]
pub struct JudgeAnswer {
    pub answer: String,
    pub tokens: Option<Vec<JudgeToken>>,
}

/// The messages before, as the core takes them: the last 64 looked at.
fn said_before(context: Vec<SaidBefore>) -> Vec<(bool, String)> {
    let cut = context.len().saturating_sub(CONTEXT_CUT);
    context.into_iter().skip(cut).map(|m| (m.mine, m.text)).collect()
}

/// An answer's tokens as the core takes them, refused (`Refused`) for what the app got wrong: an answer over 4,096
/// characters, over 2,048 tokens, or tokens whose pieces are over 8,192 characters in all.
fn checked_answer(answer: &str, tokens: Option<Vec<JudgeToken>>) -> Result<Vec<avatar_engine::judge::Token>, MobileError> {
    use avatar_engine::judge::{ANSWER_MAX, TOKENS_CHARS_MAX, TOKENS_MAX};
    if answer.chars().count() > ANSWER_MAX {
        return Err(MobileError::Refused(format!("the answer is longer than {ANSWER_MAX} characters")));
    }
    let tokens = tokens.unwrap_or_default();
    if tokens.len() > TOKENS_MAX {
        return Err(MobileError::Refused(format!("the answer has more than {TOKENS_MAX} tokens")));
    }
    if tokens.iter().map(|t| t.piece.chars().count()).sum::<usize>() > TOKENS_CHARS_MAX {
        return Err(MobileError::Refused(format!("the answer's tokens are longer than {TOKENS_CHARS_MAX} characters in all")));
    }
    Ok(tokens.into_iter().map(|t| avatar_engine::judge::Token { piece: t.piece, logprob: t.logprob }).collect())
}

fn to_request(r: avatar_engine::judge::JudgeRequest) -> JudgeRequest {
    JudgeRequest { system: r.system, user: r.user, grammar: r.grammar, max_tokens: r.max_tokens, run_tokens: r.run_tokens, count: r.count }
}

/// What to ask the acting model of the message `text` said after `context` (oldest first; only the last 64 are looked
/// at), in the model's `format`. Nil when the message has no sentence to judge. Throws `Refused` for a text, or a
/// message before it, longer than a chat's text limit, or text with a tag that cannot be read. The error never repeats
/// the text.
#[uniffi::export]
pub fn judge_request(bundle: Arc<AvatarBundle>, format: JudgeFormat, text: String, context: Vec<SaidBefore>) -> Result<Option<JudgeRequest>, MobileError> {
    let request = avatar_engine::judge::request(&bundle.inner.shared.rules, format.into(), &text, &said_before(context))?;
    Ok(request.map(to_request))
}

/// The start of the next message's question, known before the message comes: the system text and the start of the user
/// text of every `judgeRequest` of a message said after `context` by the sender `context` is given for (`mine` of each
/// message: said by that sender). Give it to `ActingModel.prepare(system:userStart:)` while the chat waits, and the model
/// reads only the message's sentences when it comes. Nil without a talk before. Throws `Refused` for a message before it
/// longer than a chat's text limit; the error never repeats the text.
#[derive(uniffi::Record)]
pub struct JudgeTalkStart {
    pub system: String,
    pub user_start: String,
}

#[uniffi::export]
pub fn judge_talk_start(bundle: Arc<AvatarBundle>, format: JudgeFormat, context: Vec<SaidBefore>) -> Result<Option<JudgeTalkStart>, MobileError> {
    let start = avatar_engine::judge::talk_start(&bundle.inner.shared.rules, format.into(), &said_before(context))?;
    Ok(start.map(|(system, user_start)| JudgeTalkStart { system, user_start }))
}

/// What to ask the model of the message alone, once it answered `judgeRequest`'s question (`answer`, `tokens`): nil
/// unless there was talk before (`context`, as given to `judgeRequest`) and the model was unsure of a sentence of an
/// answer the filter does not hold back. The talk can carry a message off (after a loving talk a threat was read as
/// loving): ask this too and give its answer to `judgeRead` as `alone`. Throws `Refused` for what `judgeRequest` and
/// `judgeRead` refuse; whatever the answer says, it never throws (an answer that cannot be read asks nothing more).
#[uniffi::export]
pub fn judge_alone_request(bundle: Arc<AvatarBundle>, format: JudgeFormat, text: String, context: Vec<SaidBefore>, answer: String, tokens: Option<Vec<JudgeToken>>) -> Result<Option<JudgeRequest>, MobileError> {
    let rules = &bundle.inner.shared.rules;
    let context = said_before(context);
    avatar_engine::judge::request(rules, format.into(), &text, &context)?;
    let tokens = checked_answer(&answer, tokens)?;
    // (from here on an error is the answer's: nothing more to ask)
    let request = avatar_engine::judge::alone_request(rules, format.into(), &text, &context, &answer, Some(&tokens));
    Ok(request.ok().flatten().map(to_request))
}

/// The labels of the model's `answer` to the question `judgeRequest` made of `text`, with the tokens' log
/// probabilities if the model gave them (nil: the beats are taken as sure), and `alone`: the model's answer to
/// `judgeAloneRequest`'s question when it made one (nil otherwise), which a sentence the talk carried off is read by.
/// Throws `Refused` only for what the app got wrong: a `text` that `judgeRequest` would refuse (over the text limit, or
/// with a tag that cannot be read: `say` would refuse it too), an answer (or the one alone) over 4,096 characters, over
/// 2,048 tokens, or tokens whose pieces are over 8,192 characters in all. After those checks it never throws: whatever
/// the answer says or the rules make of it (a digit that is no number, a level or face the rules lack, a log
/// probability of +inf or NaN) that cannot be used gives `labelsJson` nil (the word rules act the message), `blocked`
/// false, category "none". Whatever the answer comes to, a category line in it (`c,<category>,...`, a category but
/// "none") holds the message back: `blocked` true, that category, no labels, severity as read (0 when the model's
/// reading of it was unusable, or the line was ignored for its form). Labels that come back are always ones `Chat.say`
/// takes. In `v6` a beat's `cue` is the model's gesture where the actor takes it ("none" for one people rated wrong).
#[uniffi::export]
pub fn judge_read(bundle: Arc<AvatarBundle>, format: JudgeFormat, text: String, answer: String, tokens: Option<Vec<JudgeToken>>, alone: Option<JudgeAnswer>) -> Result<Judged, MobileError> {
    let rules = &bundle.inner.shared.rules;
    // the app's fault first: the message (the check `judgeRequest` makes of it) and the sizes
    avatar_engine::judge::request(rules, format.into(), &text, &[])?;
    let tokens = checked_answer(&answer, tokens)?;
    let alone = alone.map(|a| checked_answer(&a.answer, a.tokens).map(|tokens| (a.answer, tokens))).transpose()?;
    // from here on an error is the answer's: it cannot be used
    let judged = avatar_engine::judge::read_with_alone(rules, format.into(), &text, &answer, Some(&tokens), alone.as_ref().map(|(a, t)| (a.as_str(), Some(t.as_slice()))));
    // a category line anywhere in the answer holds the message back, unless `read` already said so (it read the
    // severity then); one `read` could not use or ignored (an unreadable severity, no beat) holds it back with severity 0
    if !judged.as_ref().is_ok_and(|j| j.blocked) {
        if let Some(category) = avatar_engine::judge::held_back(rules, &answer) {
            return Ok(Judged { labels_json: None, blocked: true, category, severity: 0 });
        }
    }
    let Ok(judged) = judged else {
        return Ok(Judged { labels_json: None, blocked: false, category: "none".into(), severity: 0 });
    };
    // (the core lets no non-finite number through, so writing the labels cannot fail; if it did, the word rules act)
    let labels_json = judged.labels.as_ref().and_then(|labels| {
        let json = avatar_engine::line::labels_to_json(labels);
        debug_assert!(json.is_ok(), "labels with a number that is not finite came out of the core");
        json.ok()
    });
    Ok(Judged { labels_json, blocked: judged.blocked, category: judged.category, severity: judged.severity })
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

/// What every item of parts v2 is put on (`kit.json`): the body, its bones and the motions. Loaded once and shared by
/// every avatar.
#[derive(uniffi::Object)]
pub struct V2Kit {
    inner: Arc<avatar_engine::V2Kit>,
}

#[uniffi::export]
impl V2Kit {
    /// Throws `Engine` for a file that is broken or of another version.
    #[uniffi::constructor]
    pub fn new(file: Vec<u8>) -> Result<Arc<Self>, MobileError> {
        Ok(Arc::new(V2Kit { inner: Arc::new(avatar_engine::V2Kit::from_json(&file)?) }))
    }
}

/// Clothes of parts v2 put on, for `AvatarEngine.wear`. Avatars that wear the same may share one.
#[derive(uniffi::Object)]
pub struct WornBody {
    inner: Arc<avatar_engine::WornBody>,
}

#[uniffi::export]
impl WornBody {
    /// The items' files (`items/<id>.json`) put on the kit: a top, a bottom, shoes, socks; or a one-piece outfit, with
    /// shoes or socks if it has none; or an item over the whole body. Throws `Engine` for two of a kind, a broken file or
    /// one of another version.
    #[uniffi::constructor]
    pub fn new(kit: Arc<V2Kit>, items: Vec<Vec<u8>>) -> Result<Arc<Self>, MobileError> {
        let items: Vec<&[u8]> = items.iter().map(Vec::as_slice).collect();
        Ok(Arc::new(WornBody { inner: Arc::new(avatar_engine::WornBody::wearing(&kit.inner, &items)?) }))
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
    /// The shown pose drawn: width x height RGBA (opaque unless set_transparent). Copied out of the engine's buffer (UniFFI hands bytes over
    /// by copy).
    pub fn render(&self, width: u32, height: u32) -> Vec<u8> { self.engine().render(width, height).to_vec() }
    /// The shown pose drawn straight into the app's own memory (no copy, nothing allocated): `length` bytes at
    /// `address`, which must be width x height x 4, RGBA, opaque unless set_transparent. False, the memory untouched, when the address is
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
    /// Wears clothes of parts v2 in place of the selection's clothes and body; the face, the hair, the hats and what the
    /// avatar carries stay the selection's. What played is stopped: play the plan it had again. The arm and leg dials do
    /// not move it.
    pub fn wear(&self, body: Arc<WornBody>) { self.engine().wear(Some(body.inner.clone())) }
    /// The selection's own clothes again. What played is stopped.
    pub fn take_off(&self) { self.engine().wear(None) }
    /// Plays a fixed motion (of the bundle; while clothes of parts v2 are worn, theirs) from the moment `at` of the app's
    /// clock, blended in over `blend` seconds, and holds its last frame after its end (`playing` is false then). `Refused`
    /// (nothing changes) for a name it has not, an `at` that is no time or a `blend` out of range.
    pub fn play_motion(&self, name: String, at: f64, blend: f64) -> Result<(), MobileError> {
        Ok(self.engine().play_motion(&name, at, blend)?)
    }
    /// The names of the fixed motions `playMotion` takes now, sorted.
    pub fn motion_names(&self) -> Vec<String> { self.engine().motion_names() }
    /// A fixed motion's length in seconds, nil for a name it has not.
    pub fn motion_duration(&self, name: String) -> Option<f64> { self.engine().motion_duration(&name) }
    pub fn playing(&self) -> bool { self.engine().playing() }
    pub fn missing(&self) -> Vec<String> { self.engine().missing().to_vec() }

    /// Leaves the background clear instead of filling it (the frame is then premultiplied RGBA).
    pub fn set_transparent(&self, on: bool) { self.engine().set_transparent(on) }
}

/// The GPU (Metal on iOS), shared by every avatar drawn on it. Made once; `GpuContext()` throws `Gpu` when the
/// device has none (or this build draws on the CPU only), and the app draws with `renderInto` then.
#[derive(uniffi::Object)]
pub struct GpuContext {
    #[cfg(feature = "gpu")]
    inner: Arc<avatar_engine::gpu::Gpu>,
}

#[cfg(feature = "gpu")]
fn gpu_error(e: avatar_engine::gpu::GpuError) -> MobileError { MobileError::Gpu(e.to_string()) }

/// `f`, a panic in it caught: the GPU is marked failed (it draws nothing more) and the app hears `Gpu`.
#[cfg(feature = "gpu")]
fn guarded<T>(gpu: Option<&avatar_engine::gpu::Gpu>, f: impl FnOnce() -> Result<T, MobileError>) -> Result<T, MobileError> {
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(f)) {
        Ok(r) => r,
        Err(p) => {
            let why = p.downcast_ref::<&str>().map(|s| s.to_string()).or_else(|| p.downcast_ref::<String>().cloned())
                .unwrap_or_else(|| "a panic".into());
            if let Some(g) = gpu {
                g.fail(&why);
            }
            Err(MobileError::Gpu(format!("the GPU failed: {why}")))
        }
    }
}

#[uniffi::export]
impl GpuContext {
    #[uniffi::constructor]
    pub fn new() -> Result<Arc<Self>, MobileError> {
        #[cfg(feature = "gpu")]
        {
            let gpu = guarded(None, || avatar_engine::gpu::Gpu::new().map_err(gpu_error))?;
            Ok(Arc::new(GpuContext { inner: Arc::new(gpu) }))
        }
        #[cfg(not(feature = "gpu"))]
        Err(MobileError::Gpu("no GPU: this build draws on the CPU".into()))
    }
    /// The device's name and backend (for a log).
    pub fn info(&self) -> String {
        #[cfg(feature = "gpu")]
        return self.inner.info();
        #[cfg(not(feature = "gpu"))]
        String::new()
    }
    /// Why the GPU stopped, once it has (then every surface throws `Gpu`).
    pub fn failure(&self) -> Option<String> {
        #[cfg(feature = "gpu")]
        return self.inner.failure();
        #[cfg(not(feature = "gpu"))]
        None
    }
}

/// An app's layer the GPU draws an avatar on: on iOS a CAMetalLayer, given by its address
/// (`UInt64(UInt(bitPattern: Unmanaged.passUnretained(layer).toOpaque()))`). The surface keeps the layer while it
/// lives. Opaque, or see-through when the engine is set transparent.
#[derive(uniffi::Object)]
pub struct GpuSurface {
    #[cfg(feature = "gpu")]
    inner: avatar_engine::gpu::GpuSurface,
    #[cfg(feature = "gpu")]
    gpu: Arc<avatar_engine::gpu::Gpu>,
}

#[uniffi::export]
impl GpuSurface {
    /// A surface on the layer at `layer`, its drawable `width` x `height` pixels (the layer's `drawableSize`).
    /// `Gpu` when the layer is not one the GPU can show on (or this platform has no layer surfaces yet: Android).
    ///
    /// The app answers for the address: a CAMetalLayer, alive for the call.
    #[uniffi::constructor]
    #[allow(unused_variables)]
    pub fn new(context: Arc<GpuContext>, layer: u64, width: u32, height: u32) -> Result<Arc<Self>, MobileError> {
        #[cfg(all(feature = "gpu", any(target_os = "ios", target_os = "macos")))]
        {
            let gpu = context.inner.clone();
            let inner = guarded(Some(&gpu), || {
                // SAFETY: the caller's contract above (a CAMetalLayer); from_layer refuses a null one.
                unsafe { avatar_engine::gpu::GpuSurface::from_layer(gpu.clone(), layer as usize as *mut std::ffi::c_void, width, height) }.map_err(gpu_error)
            })?;
            Ok(Arc::new(GpuSurface { inner, gpu }))
        }
        #[cfg(not(all(feature = "gpu", any(target_os = "ios", target_os = "macos"))))]
        Err(MobileError::Gpu("no GPU surface on this platform: draw with renderInto".into()))
    }
    /// The layer's drawable is now `width` x `height` pixels (after a rotation or a layout).
    #[allow(unused_variables)]
    pub fn resize(&self, width: u32, height: u32) -> Result<(), MobileError> {
        #[cfg(feature = "gpu")]
        return guarded(Some(&self.gpu), || self.inner.resize(width, height).map_err(gpu_error));
        #[cfg(not(feature = "gpu"))]
        Err(MobileError::Gpu("no GPU".into()))
    }
    /// The engine's shown pose (after `seek` or `tick`) drawn on the layer at its size and shown: true. False when
    /// the layer could not take a frame now (hidden, busy; the next frame tries again). `Gpu` when the GPU or the
    /// layer failed for good: the app draws this engine with `renderInto` from then on.
    #[allow(unused_variables)]
    pub fn draw(&self, engine: Arc<AvatarEngine>) -> Result<bool, MobileError> {
        #[cfg(feature = "gpu")]
        return guarded(Some(&self.gpu), || {
            let (w, h) = self.inner.size();
            // the engine's lock only while the frame is posed: an app that draws on a render thread must not hold up its
            // main thread's `seek` while the GPU waits for the layer
            let frame = engine.engine().shapes(w, h).into_owned();
            let drawn = self.inner.draw(&frame).map_err(gpu_error)?;
            Ok(drawn == avatar_engine::gpu::Drawn::Shown)
        });
        #[cfg(not(feature = "gpu"))]
        Err(MobileError::Gpu("no GPU".into()))
    }
}
