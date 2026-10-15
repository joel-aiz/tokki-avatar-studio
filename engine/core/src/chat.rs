//! A live chat: messages come one by one, each at a time of the app's clock, and after each both avatars' acting
//! plans are made again from the messages of the chat's window. The lines are acted as the actor acts a chat
//! (actor::perform_chat, which is pipeline/acting.py's chat_motions); what Python does not have is here and in
//! actor/live.rs:
//!
//! - a message that arrives at a time starts a margin after it at the earliest, and the plan made with it is the
//!   plan made before it up to the moment it arrived (the avatar playing goes on in the new plan from where it is)
//! - a plan lasts to a horizon past `now`: the avatars breathe, blink and look about while they wait
//! - a chat that has gone on long is folded when it is at rest: the lines so far are put away and the plans start
//!   again from that moment (`Performance::origin`), with the moods and the line numbers carried on. The chat holds
//!   the lines since its last fold (its window) and no others: what a message costs does not grow with the chat
//! - the two who take part are "me" and "other" from the first line (Python counts only those who speak), and in a
//!   chat whose messages come with times each has a rhythm of the eyes of its own, from the chat's seed
//!
//! A message without an arrival time follows the one before as in Python: a chat of such messages, both sides
//! speaking, has the plans of actor::perform_chat to the last key (`plans_to(None)`).
//!
//! How an app uses it: `say` each message as it comes (with the app's clock then), ask for `plans(now)` after each
//! and, while nothing comes, again within ASK_WITHIN s; play each plan at `now - plan.origin()`.
use crate::actor::{self, finishing, ChatIn, Live, Opening, Script, Stage, Trailing};
use crate::feeling::{BeatIn, EmotionIn, HiddenIn, LineIn, ReactionIn};
use crate::text;
use crate::mood::{with_moods_after, Mooded};
use crate::performance::Performance;
use crate::pynum::py_max;
use crate::pyrandom::seed_of;
use crate::rules::Rules;
use crate::{Bundle, EngineError, Shared};
use std::sync::Arc;

// ---------------------------------------------------------------- the live rules' own values (the rest are the actor's)
/// The longest message, in characters (code points); a longer one is refused. Shown all at once a message is acted
/// in short whatever its length. Said through (`at_once` false) one of this length holds the chat for minutes:
/// measured, "가." a thousand times is said for 597 s and "메롱. " five hundred times for 1,076 s, and the messages
/// that come behind it, from either side, are refused (BACKLOG) for about 5 and 13 minutes. Nothing skips a line.
pub const TEXT_MAX: usize = 2_000;
/// s added to the earliest thing a line lays before its start (the face's lead and ease, the take before a strong
/// feeling) to make the start margin: a line starts this long after its arrival + that. More: a slower answer;
/// less than 0: something of the line would be laid before it arrived.
pub const MARGIN_SLACK: f64 = 0.05;
/// s beyond the face's ease-in that the next line must start after the last one's end for the face to come to rest
/// in between. Less: the face dips to rest and back between lines that follow closely; more: it holds the last
/// feeling through short silences.
pub const GAP_REST: f64 = 0.3;
/// s a plan lasts past `now`. Longer: more of the idle eyes is made each time; shorter: the app must ask more often.
pub const HORIZON: f64 = 60.0;
/// The last seconds of a plan are not final: its end is where the eyes' drift and darts come to rest, and a plan made
/// later goes on there instead. Up to this long before its end a plan is what any later plan is (no new message).
pub const UNSETTLED: f64 = 5.0;
/// s within which an app asks for the plans again while no message comes (it asks at every message): a plan is
/// played only where it is final. Longer than HORIZON - UNSETTLED: the end of a plan would be seen.
pub const ASK_WITHIN: f64 = 40.0;
/// s since its origin after which a chat is folded at its next rest. Shorter: plans stay small (they are made whole
/// at every message); each fold starts the breath and the eyes' rhythm anew.
pub const FOLD_AFTER: f64 = 600.0;
/// s the chat must have been at rest (both plans past their own ends) before it is folded.
pub const FOLD_IDLE: f64 = 2.0;
/// How far shut an eye may be at the moment of a fold at rest and for FOLD_CLEAR s after it (the plans after the
/// fold open on the rest face, and do not blink where the plans before would have: a chat is not folded in a blink
/// or on the frames before one).
pub const FOLD_EYES: f64 = 0.01;
pub const FOLD_CLEAR: f64 = 0.1;
/// s a fold carries a wait over (what the avatars do while they wait goes on as it was): from the wait's next idle
/// pick to the fold. A chat that waited longer than any plan lasts (nobody asked for its plans) waits anew from the
/// fold: its picks are not drawn all the way.
pub const CARRY_WITHIN: f64 = FOLD_FORCED_AFTER + HORIZON;
/// s since its origin after which a chat is folded even while it is acting (the line being said is cut off, the
/// lines after it go on in the new window): a chat that never rests would outgrow what a plan holds. Lines said
/// through lay about 100 keys a second: 1,200 s of them stay under performance::MAX_KEYS (and far under
/// MAX_DURATION).
pub const FOLD_FORCED_AFTER: f64 = 1_200.0;
/// s the lines already planned may end after a new message's arrival: messages are acted one after another, and one
/// that would wait longer than this is refused.
pub const BACKLOG: f64 = 300.0;
/// The most lines a window holds (the lines since the last fold). Lines that say something take about a second
/// each at the least, so a window of them is fewer: only a flood of messages that say nothing gets here, and each
/// message is planned with the whole window.
pub const LINES_MAX: usize = 2_000;
/// The latest time of the app's clock (s): up to here a time keeps a tenth of a microsecond, the plans' times are
/// compared to a microsecond.
pub const CLOCK_MAX: f64 = 1e9;
/// How far the other avatar's seed of the eyes' rhythm is from this one's in a live chat (an avatar's three streams,
/// the blinks, the darts and the drifts, are its seed + 1, 2, 3), and how far a fold moves both on: the next window
/// does not replay the last one's eyes.
pub const OTHER_SEED: u64 = 4;
pub const FOLD_SEED: u64 = 8;

/// s after its arrival a line starts at the earliest: as long as the earliest thing a line lays before its own start
/// (the face leads the words by LEAD and eases in over EASE_IN, a strong feeling's take comes before that), and a
/// little (MARGIN_SLACK). `actor::leads` measures what lines really lay.
pub fn start_margin(rules: &Rules) -> f64 {
    rules.lead + rules.ease_in + rules.take.last().map_or(0.0, |key| key[0]) + MARGIN_SLACK
}

/// `Chat::said` on a copy of the chat's lines (`Chat::lines`): an app that plans on another thread reads what is said
/// from the lines of the last change, without waiting for the plan being made.
pub fn said_in(lines: &[ChatLine], now: f64) -> Option<(u64, u32)> {
    let line = lines.iter().rfind(|line| !line.chars.is_empty() && line.start <= now && now < line.end)?;
    let n = line.chars.iter().filter(|(_, s)| *s <= now).map(|(n, _)| *n).max().unwrap_or(0);
    Some((line.number, n))
}

/// The live rules' times, from the actor's own.
pub fn live(rules: &Rules) -> Live {
    Live { margin: start_margin(rules), gap: rules.ease_in + GAP_REST, direct_margin: rules.direct_shift + MARGIN_SLACK }
}

fn input(message: impl Into<String>) -> EngineError {
    EngineError::Input(message.into())
}

/// Messages of one side that waited their turn, acted as one line: their texts one after another (a line break
/// between: each ends a sentence), from the first's arrival. What a model judged goes with them sentence by sentence
/// when every one of them was judged so; when some were and some were not, the word rules judge the whole (a judgement
/// of one cannot stand in for another's). The listener takes it as the last one asks (its reaction).
fn joined_line(rules: &Rules, members: &[&LineIn]) -> LineIn {
    let first = members[0];
    let text = members.iter().map(|line| line.text.as_str()).collect::<Vec<_>>().join("\n");
    let reaction = members.iter().rev().find_map(|line| line.reaction.clone());
    let mut line = LineIn { who: first.who.clone(), text, at: first.at, reaction, ..LineIn::default() };
    let whole = |l: &LineIn| l.emotion.is_some() || l.intensity.is_some();
    if members.iter().all(|l| l.beats.is_some() && !whole(l)) {
        let (mut beats, mut before) = (Vec::new(), 0i64);
        for member in members {
            let Ok(sentences) = crate::feeling::parse_line(rules, &member.text, None, None, None, None) else { return line };
            let n = sentences.len();
            let own = member.beats.clone().unwrap_or_default();
            beats.extend((0..n).map(|k| own.get(k).cloned().flatten()));
            if let Some(hidden) = &member.hidden {
                line.hidden = Some(HiddenIn { emotion: hidden.emotion.clone(), n: hidden.n + before });
            }
            before += n as i64;
        }
        line.beats = Some(beats);
    }
    line
}
/// Who says a line: this app's user or the other one.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Who {
    Me,
    Other,
}

impl Who {
    /// The name the actor's rules know the side by (CHAT_SIDES).
    pub fn name(self) -> &'static str {
        match self {
            Who::Me => "me",
            Who::Other => "other",
        }
    }
}

/// What a message is judged by (a model's answer; without it the word rules judge): the fields of a line.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Labels {
    pub emotion: Option<EmotionIn>,
    pub intensity: Option<f64>,
    /// sentence by sentence; None for a sentence: it keeps the judgement before it
    pub beats: Option<Vec<Option<BeatIn>>>,
    pub hidden: Option<HiddenIn>,
    pub reaction: Option<ReactionIn>,
}

/// A message of the chat and when it is said, on the app's clock, in its speaker's plan (the mouth that moves).
#[derive(Debug, Clone, PartialEq)]
pub struct ChatLine {
    /// the message's number: 0 for the chat's first, one more for each after it, never used again (`say` gives it)
    pub number: u64,
    pub who: Who,
    /// the text as shown (tags out)
    pub text: String,
    /// s it starts being said, and s the next may start. A message that says nothing (no words, no emoji the rules
    /// know): both are the time it came to.
    pub start: f64,
    pub end: f64,
    /// (n, s): from s the first n characters are said (empty for a message that says nothing)
    pub chars: Vec<(u32, f64)>,
}

/// What one avatar carries over a fold (not the feeling it last wore: the window after a fold opens on the rest face):
/// what it last heard (a calm "괜찮아" after sad news), and the gestures and marks of the last while (they rest).
#[derive(Debug, Clone, Default)]
struct Side {
    heard: Option<String>,
    /// (start s on the app's clock, name)
    gestures: Vec<(f64, String)>,
    marks: Vec<(f64, String)>,
    /// what it was doing at the fold, its times on the app's clock: waiting since then (its idle presets go on as
    /// they were), a direction held
    trailing: Option<Trailing>,
}

/// A chat as it stands: its settings, the lines of its window (those since its last fold), and what was carried over
/// that fold. Nothing in it grows with the lines folded away.
#[derive(Debug, Clone)]
pub struct Chat {
    shared: Arc<Shared>,
    rate: Option<f64>,
    at_once: bool,
    /// the time on the app's clock the plans' 0 is at
    origin: f64,
    /// the window's lines, each with the time it arrived at (the app's clock) if it came with one
    lines: Vec<LineIn>,
    /// the number of the first of `lines`: how many lines were folded away
    first: u64,
    /// the moods (and who asked last) as they stood at the fold
    mooded: Mooded,
    sides: [Side; 2],
    /// the seed of this window's eyes in a live chat: "me" has it, "other" OTHER_SEED more
    seed: u64,
    /// the seed the chat was made with: what the avatars do while they wait is drawn from it and the line they wait
    /// after (a fold leaves it as it is)
    idle_seed: u64,
    /// the seed of a chat that began as a script does (its first message without a time): the first text's, for both
    /// avatars, as in Python
    scripted: Option<u64>,
    /// the window's lines with their times
    said: Vec<ChatLine>,
    /// the latest arrival time given (not before the origin)
    last_at: Option<f64>,
    /// the app's clock where the lines planned so far end, and from when both avatars are at rest again
    ended: f64,
    quiet: f64,
    /// which avatar (me, other) holds a direction till it is released
    holding: [bool; 2],
    /// for each of the window's lines: it is acted as a part of the one before (a message that waited its turn behind
    /// one of its side that had not begun)
    joined: Vec<bool>,
}

/// Both avatars' stages of some lines, and where the moods stand after them.
struct Laid<'a> {
    me: Stage<'a>,
    other: Stage<'a>,
    mooded: Mooded,
}

impl Chat {
    /// A chat of the bundle's rules whose messages are shown whole (a long one is acted in short), said at the
    /// actor's own pace, its eyes' rhythm from the seed 0.
    pub fn new(bundle: &Bundle) -> Chat {
        Chat::of(Arc::clone(&bundle.shared), None, true, 0)
    }

    /// A chat said at `rate` syllables a second (None: the actor's pace; within actor::RATES), its messages shown
    /// whole (`at_once`) or as they are said. `seed`: what the eyes' rhythm of a live chat is drawn from (when the
    /// avatars blink and look about while they wait): the same seed gives the same plans, so an app gives each chat
    /// its own (a hash of the chat's id); any number will do.
    pub fn with(bundle: &Bundle, rate: Option<f64>, at_once: bool, seed: u64) -> Result<Chat, EngineError> {
        actor::syllable_of(&bundle.shared.rules, rate)?;
        Ok(Chat::of(Arc::clone(&bundle.shared), rate, at_once, seed))
    }

    fn of(shared: Arc<Shared>, rate: Option<f64>, at_once: bool, seed: u64) -> Chat {
        let quiet = Chat::quiet_of(&shared.rules, 0.0);
        Chat {
            shared, rate, at_once, origin: 0.0, lines: Vec::new(), first: 0, mooded: Mooded::default(), sides: [Side::default(), Side::default()],
            seed, idle_seed: seed, scripted: None, said: Vec::new(), last_at: None, ended: 0.0, quiet, holding: [false; 2], joined: Vec::new(),
        }
    }

    /// The app's clock at which the plans of a window with no lines are at their own end (actor::finishing::rest).
    fn quiet_of(rules: &Rules, origin: f64) -> f64 {
        origin + actor::opening_time(rules) + rules.end_rest + actor::REST_AFTER
    }

    /// s after its arrival a message starts at the earliest (`chat::start_margin` of this chat's rules): an app that
    /// judges a message with a model before saying it counts the wait against it.
    pub fn start_margin(&self) -> f64 {
        start_margin(&self.shared.rules)
    }

    /// The time on the app's clock the plans' 0 is at: 0 until a long chat is folded.
    pub fn origin(&self) -> f64 {
        self.origin
    }

    /// The script of one side over `lines` (their arrival times made the plan's: from the origin; a line that
    /// arrived before the origin, carried over a fold, as arriving at it).
    fn script(&self, who: Who, lines: &[LineIn]) -> Result<Script, EngineError> {
        let lines = lines.iter().map(|line| LineIn { at: line.at.map(|at| py_max(at - self.origin, 0.0)), ..line.clone() }).collect();
        actor::chat_script(&self.shared, &ChatIn { lines, rate: self.rate, at_once: self.at_once }, who.name())
    }

    /// How a side's stage opens: after the lines folded away, with what was carried over them.
    fn opening(&self, who: Who) -> Result<Opening, EngineError> {
        let rules = &self.shared.rules;
        let side = &self.sides[who as usize];
        let past = |clips: &[(f64, String)]| clips.iter().map(|(at, name)| (at - self.origin, name.clone())).collect();
        // (a live chat's avatars each have a rhythm of their own: with one seed, as a script's two, they would blink
        // and look about as one while they wait)
        let own = self.seed.wrapping_add(if who == Who::Other { OTHER_SEED } else { 0 });
        let first = u32::try_from(self.first).map_err(|_| input("too many lines to number"))?;
        Ok(Opening {
            from: Some((actor::opening_time(rules), first)),
            seed: Some(self.scripted.unwrap_or(own)),
            idle_seed: Some(self.idle_seed),
            trailing: side.trailing.as_ref().map(|trailing| trailing.shifted(-self.origin)),
            live: Some(live(rules)),
            heard: side.heard.clone(),
            past_gestures: past(&side.gestures),
            past_marks: past(&side.marks),
        })
    }

    /// The lines as they are acted: a message joined to the ones before it (`joined`) is a part of the first of them,
    /// and stands in its own place as a line that lays nothing. `lines` are the first of the window's.
    fn acted(&self, lines: &[LineIn]) -> Vec<LineIn> {
        let rules = &self.shared.rules;
        let mut out: Vec<LineIn> = lines.to_vec();
        let mut k = 0;
        while k < lines.len() {
            let end = (k + 1..lines.len()).find(|&j| !self.joined.get(j).copied().unwrap_or(false)).unwrap_or(lines.len());
            if end > k + 1 {
                let members: Vec<&LineIn> = lines[k..end].iter().collect();
                out[k] = joined_line(rules, &members);
                for j in k + 1..end {
                    out[j] = LineIn { who: lines[j].who.clone(), joined: true, ..LineIn::default() };
                }
            }
            k = end;
        }
        out
    }

    /// Both sides' lines laid (no rest after them yet), given to `then`.
    fn laid<R>(&self, lines: &[LineIn], then: impl FnOnce(Laid) -> Result<R, EngineError>) -> Result<R, EngineError> {
        let rules = &self.shared.rules;
        let lines = &self.acted(lines);
        let both = [Who::Me.name().to_string(), Who::Other.name().to_string()];
        let (before, mooded) = with_moods_after(rules, lines, Some(&both), &self.mooded)?;
        let (mine, others) = (self.script(Who::Me, lines)?, self.script(Who::Other, lines)?);
        let me = actor::act(rules, &mine, &before, self.opening(Who::Me)?)?;
        let other = actor::act(rules, &others, &before, self.opening(Who::Other)?)?;
        then(Laid { me, other, mooded })
    }

    /// Both avatars' plans (me, other) of the chat as it stands, lasting to `end` on the app's clock at the least
    /// (None: their own length, as actor::perform_chat's). The chat is not changed.
    pub fn plans_to(&self, end: Option<f64>) -> Result<(Arc<Performance>, Arc<Performance>), EngineError> {
        if end.is_some_and(|end| !end.is_finite()) {
            return Err(input("the time the plans last to is not a number"));
        }
        self.laid(&self.lines, |mut laid| {
            let own = py_max(finishing::rest(&mut laid.me)?, finishing::rest(&mut laid.other)?);
            let duration = end.map_or(own, |end| py_max(own, end - self.origin));
            // (what each goes on doing after its last line: waiting, a direction held)
            actor::close_trailing(&mut laid.me, duration, false)?;
            actor::close_trailing(&mut laid.other, duration, false)?;
            Ok((Arc::new(finishing::finish(laid.me, duration, self.origin)?), Arc::new(finishing::finish(laid.other, duration, self.origin)?)))
        })
    }

    /// Both avatars' plans (me, other) at `now` on the app's clock, lasting HORIZON s past it. A plan's times are from
    /// its origin (`Performance::origin`): the moment `now` is its `now - origin`. Asked again later with no new
    /// message, the plans are the same up to that later moment, if it is no more than HORIZON - UNSETTLED s on.
    ///
    /// The chat is not changed, but for this: a chat more than FOLD_AFTER s past its origin that is at rest at `now`
    /// (both avatars past their plans' own ends by FOLD_IDLE s, and no eye shut) is folded there: its lines are put
    /// away and the origin moves to `now`. One more than FOLD_FORCED_AFTER s past its origin is folded whatever it
    /// does (the line being said is cut off; the lines after it are said in the new window).
    ///
    /// A `now` before the origin (a clock behind a message's time, or behind a fold) is taken as the origin.
    /// Errors: `now` not a number, below 0 or above CLOCK_MAX.
    pub fn plans(&mut self, now: f64) -> Result<(Arc<Performance>, Arc<Performance>), EngineError> {
        self.check_clock("now", now)?;
        let now = py_max(now, self.origin);
        if self.folds_at(now)? {
            let mut folded = self.clone();
            folded.fold(now)?;
            let plans = folded.plans_to(Some(now + HORIZON))?;
            *self = folded;
            return Ok(plans);
        }
        self.plans_to(Some(now + HORIZON))
    }

    fn check_clock(&self, what: &str, t: f64) -> Result<(), EngineError> {
        if t.is_finite() && (0.0..=CLOCK_MAX).contains(&t) {
            return Ok(());
        }
        Err(input(format!("{what} is not a time of the app's clock (0 to {CLOCK_MAX:e} s)")))
    }

    /// Is the chat to be folded at `at` (the app's clock)? Long enough since its origin and at rest there, or so
    /// long that it is folded whatever it does.
    fn folds_at(&self, at: f64) -> Result<bool, EngineError> {
        if at - self.origin > FOLD_FORCED_AFTER {
            return Ok(true);
        }
        if !(at - self.origin > FOLD_AFTER && at >= self.quiet + FOLD_IDLE) {
            return Ok(false);
        }
        // (not while an eye is shut or about to: the plans after the fold open on the rest face. What the avatars do
        // while they wait goes on over the fold: `fold` carries it)
        let (me, other) = self.plans_to(Some(at + UNSETTLED))?;
        let open = |plan: &Arc<Performance>| (0..=4).all(|k| plan.value("blink", "blink", at - self.origin + FOLD_CLEAR * f64::from(k) / 4.0) < FOLD_EYES);
        Ok(open(&me) && open(&other))
    }

    /// The origin moves to `origin` (the app's clock) and the lines that have begun by then are put away, one that
    /// is being said among them (it is cut off there); those still to come are the new window's first. What the
    /// rules look back at is carried over: the moods, what each side last heard, recent gestures and marks; not the
    /// feeling last worn (the window opens on the rest face).
    fn fold(&mut self, origin: f64) -> Result<(), EngineError> {
        let rules = &self.shared.rules;
        let keep = rules.gesture_rest.max(rules.mark_rest);
        let was = self.origin;
        let begun = self.said.iter().rposition(|line| line.start <= origin).map_or(0, |last| last + 1);
        // (no feeling is carried: the new window opens on the rest face, so the face that comes next enters from rest,
        // as after a rest laid between two lines (live.rs); also when a line was cut off in the middle)
        let (mooded, sides) = self.laid(self.lines.get(..begun).unwrap_or(&self.lines), |laid| {
            let side = |stage: &Stage, old: &Side| {
                let recent = |clips: Vec<(f64, String)>| clips.into_iter().filter(|(at, _)| *at <= origin && origin - at <= keep).collect::<Vec<_>>();
                let gestures = old.gestures.iter().cloned().chain(stage.gestures.iter().map(|g| (g.start + was, g.name.clone()))).collect();
                let marks = old.marks.iter().cloned().chain(stage.marks.iter().map(|(at, name)| (at + was, name.clone()))).collect();
                // (what it was doing by then goes on; what it would do after a line cut off here does not)
                let trailing = match stage.trailing.as_ref().filter(|trailing| trailing.since() + was <= origin) {
                    Some(trailing) => trailing.settled(rules, origin - was, stage.toward, CARRY_WITHIN)?.map(|trailing| trailing.shifted(was)),
                    None => None,
                };
                Ok::<Side, EngineError>(Side { heard: stage.heard.clone(), gestures: recent(gestures), marks: recent(marks), trailing })
            };
            Ok((laid.mooded, [side(&laid.me, &self.sides[0])?, side(&laid.other, &self.sides[1])?]))
        })?;
        let first = u64::try_from(begun).ok().and_then(|n| self.first.checked_add(n)).ok_or_else(|| input("too many lines to number"))?;
        self.lines.drain(..begun.min(self.lines.len()));
        self.joined.drain(..begun.min(self.joined.len()));
        // (messages acted as one begin together: none is left joined to one put away)
        if let Some(first) = self.joined.first_mut() {
            *first = false;
        }
        self.first = first;
        self.mooded = mooded;
        self.sides = sides;
        self.origin = origin;
        self.seed = self.seed.wrapping_add(FOLD_SEED);
        self.scripted = self.scripted.map(|seed| seed.wrapping_add(FOLD_SEED));
        // (a message without a time of its own follows from here)
        self.last_at = self.last_at.map(|at| py_max(at, origin));
        self.time()
    }

    /// The chat's acting is interrupted at `now` (the app's clock): the line being said is cut off there and the
    /// messages still waiting their turn are not acted. -> true if the chat changed: both avatars' plans asked for
    /// next (`plans(now)`) open at `now` on the rest face and wait, and an app shows the avatars going over to them
    /// with `play_blended` over `interrupt_blend` s. False, and nothing changed, when both avatars were waiting
    /// already and no message was in the queue.
    ///
    /// As at a fold, what the rules look back at is carried over (the moods, what each side last heard, recent
    /// gestures and marks: the line cut off counts as said) and the feeling last worn is not; the messages put away
    /// keep their numbers (the next message's number follows them), and all of them are shown as said.
    ///
    /// A `now` before the origin is taken as the origin. Errors: `now` not a number, below 0 or above CLOCK_MAX; the
    /// chat is then as it was.
    pub fn interrupt(&mut self, now: f64) -> Result<bool, EngineError> {
        self.check_clock("now", now)?;
        let now = py_max(now, self.origin);
        let waiting = self.said.iter().any(|line| line.start > now);
        if self.lines.is_empty() || (now >= self.quiet && !waiting) {
            return Ok(false);
        }
        let mut cut = self.clone();
        cut.fold(now)?;
        // (the fold kept the messages still to come as the new window's first: they are put away too)
        let first = u64::try_from(cut.lines.len()).ok().and_then(|n| cut.first.checked_add(n)).ok_or_else(|| input("too many lines to number"))?;
        cut.lines.clear();
        cut.joined.clear();
        cut.first = first;
        cut.time()?;
        *self = cut;
        Ok(true)
    }

    /// s an app blends the plans of an interrupted chat in over (the rules' INTERRUPT_BLEND; the studio shows the
    /// same).
    pub fn interrupt_blend(&self) -> f64 {
        self.shared.rules.interrupt_blend
    }

    /// A message is said: `who` says `text`, which came to the app at `at` on its clock (None: it follows the message
    /// before as in a script, with no time of its own), judged by `labels` if a model judged it (else by the word
    /// rules). -> the message's number (`ChatLine::number`). On an error the chat is as it was.
    ///
    /// `at` is when the message came (about the `now` the plans are asked for next), not when it was written: the
    /// message is said from a margin after it. One earlier than the chat's origin (a message that came late, after
    /// a fold) is taken as arriving at the origin.
    ///
    /// Errors: a text longer than TEXT_MAX characters; `at` not a number, below 0, above CLOCK_MAX or earlier than
    /// the arrival before it; labels naming a feeling, a face, an act or a cue the bundle does not have; a text the
    /// actor cannot read (a tag without a name, a level that is no number); the lines already planned ending more
    /// than BACKLOG s after `at`; more than LINES_MAX lines in the window, or lines the plans cannot hold (too long,
    /// too many keys).
    pub fn say(&mut self, who: Who, text: &str, at: Option<f64>, labels: Option<Labels>) -> Result<u64, EngineError> {
        if text.chars().count() > TEXT_MAX {
            return Err(input(format!("a message is longer than {TEXT_MAX} characters")));
        }
        if let Some(at) = at {
            self.check_clock("a message's arrival", at)?;
        }
        let at = at.map(|at| py_max(at, self.origin));
        let labels = labels.unwrap_or_default();
        let line = LineIn {
            who: who.name().to_string(), text: text.to_string(), emotion: labels.emotion, intensity: labels.intensity, beats: labels.beats,
            hidden: labels.hidden, reaction: labels.reaction, at, ..LineIn::default()
        };
        self.add(line, at)
    }

    /// `who`'s avatar is directed (acting.clean_direction: `{"gaze"?, "head"?, "feel"?, "parts"?, "hold"?}` as JSON)
    /// at `at` on the app's clock: it does it, without words, from a little after `at` (what it was doing is let go
    /// first), and the next message is acted once it is over. A direction held "until released" (eyes and head alone)
    /// lasts till the next message or direction of either side arrives, or till `release`. -> its number (a line of
    /// the chat that says nothing: `lines()` has it with no text). Errors: as `say`'s, and a direction that is not one
    /// (the message names the member).
    pub fn direct(&mut self, who: Who, direction: &str, at: Option<f64>) -> Result<u64, EngineError> {
        if direction.len() > crate::line::LABELS_JSON_MAX {
            return Err(input(format!("a direction is longer than {} bytes", crate::line::LABELS_JSON_MAX)));
        }
        let written: serde_json::Value = serde_json::from_str(direction).map_err(|e| input(format!("the direction is not JSON (line {}, column {})", e.line(), e.column())))?;
        self.direct_value(who, written, at)
    }

    /// `who`'s avatar is directed with one of the rules' presets (catalog/direction_presets.json, by its id: an
    /// event's, "event_typing", or an idle one), as `direct`. Errors: an id the rules do not have; as `direct`'s.
    pub fn direct_preset(&mut self, who: Who, id: &str, at: Option<f64>) -> Result<u64, EngineError> {
        let preset = self.shared.rules.direct_presets.iter().find(|p| p.id == id).ok_or_else(|| input("the rules have no such preset"))?;
        let written = preset.direct.clone();
        self.direct_value(who, written, at)
    }

    /// The ids of the rules' presets of a group ("event": what an app directs at an event of its screen; "idle": what
    /// an avatar does by itself while it waits), in the file's order.
    pub fn presets(&self, group: &str) -> Vec<String> {
        self.shared.rules.direct_presets.iter().filter(|p| p.group == group).map(|p| p.id.clone()).collect()
    }

    fn direct_value(&mut self, who: Who, written: serde_json::Value, at: Option<f64>) -> Result<u64, EngineError> {
        if let Some(at) = at {
            self.check_clock("a direction's arrival", at)?;
        }
        let at = at.map(|at| py_max(at, self.origin));
        let line = LineIn { who: who.name().to_string(), direct: Some(written), at, ..LineIn::default() };
        self.add(line, at)
    }

    /// `who`'s avatar lets go, at `at` on the app's clock, of the direction it holds "until released": its eyes go
    /// back ahead and it waits. -> false, and nothing changed, if it holds none (it is not the last thing it was told,
    /// or a line has come since). Errors: `at` not a time of the app's clock or before the arrival before it.
    pub fn release(&mut self, who: Who, at: f64) -> Result<bool, EngineError> {
        self.check_clock("a release", at)?;
        let at = py_max(at, self.origin);
        if !self.holding[who as usize] {
            return Ok(false);
        }
        let line = LineIn { who: who.name().to_string(), release: true, at: Some(at), ..LineIn::default() };
        self.add(line, Some(at))?;
        Ok(true)
    }

    /// A line (a message, a direction, a release) is added to the chat, arriving at `at`. -> its number.
    fn add(&mut self, line: LineIn, at: Option<f64>) -> Result<u64, EngineError> {
        if at.zip(self.last_at).is_some_and(|(at, last)| at < last) {
            return Err(input("a message arrived before the one before it"));
        }
        line.check(&self.shared.rules)?;
        // (a copy of the window: bounded by LINES_MAX and the fold, whatever the chat's whole length)
        let mut next = self.clone();
        // a long chat at rest when the message arrives is folded there: the message is the first of the plans after
        if let Some(at) = at {
            if next.folds_at(at)? {
                // (the plans open as a script does, START_REST and the face's lead before the first words: the origin
                // is set so that this message starts its margin after it arrived, as any other)
                let rules = &self.shared.rules;
                next.fold(at - (actor::opening_time(rules) - start_margin(rules)).max(0.0))?;
            }
        }
        // messages are acted one after another: one that would wait too long is refused (measured after the fold, if
        // the chat is folded here: a line cut off there is not waited for)
        if at.or(next.last_at).is_some_and(|then| next.ended - then > BACKLOG) {
            return Err(input(format!("the messages before this one are still being acted {BACKLOG} s after it arrived")));
        }
        if next.lines.len() >= LINES_MAX {
            return Err(input(format!("a chat holds at most {LINES_MAX} lines between two folds")));
        }
        if next.first == 0 && next.lines.is_empty() && at.is_none() {
            // the eyes' rhythm: seeded by the first text as in Python, when the chat begins as a script does (its first
            // message without a time). One that begins with a message arriving at a time has the chat's own (`opening`)
            next.scripted = Some(seed_of(&line.text));
        }
        let number = u64::try_from(next.lines.len()).ok().and_then(|n| next.first.checked_add(n)).ok_or_else(|| input("too many lines to number"))?;
        let joined = next.joins(&line, at);
        next.joined.push(joined);
        next.lines.push(line);
        next.last_at = at.or(next.last_at);
        next.time()?;
        *self = next;
        Ok(number)
    }

    /// Is a message arriving at `at` acted as a part of the one before it? In a chat whose messages are shown whole,
    /// when the one before is of the same side, says something, and has not begun at `at` (nothing of it is laid by
    /// then: its start is more than its lead away): it waited its turn, and the two are acted as one, in short, the
    /// feelings' budget over both. Messages that came while one was acted no longer each wait for the one before.
    fn joins(&self, line: &LineIn, at: Option<f64>) -> bool {
        let rules = &self.shared.rules;
        let (Some(at), Some(last), Some(told)) = (at, self.lines.last(), self.said.last()) else { return false };
        let message = |l: &LineIn| l.direct.is_none() && l.wait.is_none() && !l.release;
        let says = !text::strip(&text::without_tags(&text::chars(&line.text))).is_empty();
        self.at_once && says && message(line) && message(last) && last.who == line.who && last.at.is_some() && !told.chars.is_empty()
            && told.start - start_margin(rules) + MARGIN_SLACK > at
    }

    /// The window's lines are laid to learn their times: when each is said (its speaker's plan), where they end and
    /// when both avatars are at rest again. An error if they cannot be planned.
    fn time(&mut self) -> Result<(), EngineError> {
        let (origin, first) = (self.origin, self.first);
        let (said, ended, quiet, holding) = self.laid(&self.lines, |mut laid| {
            let ended = if self.lines.is_empty() { 0.0 } else { py_max(laid.me.t, laid.other.t) };
            let mut said = Vec::with_capacity(self.lines.len());
            let mut then = origin;
            // (a stage's lines are in the order of their numbers: each is found going on from the one before)
            let (mut mine, mut others) = (laid.me.lines.iter().peekable(), laid.other.lines.iter().peekable());
            for (k, line) in self.lines.iter().enumerate() {
                let who = if line.who == Who::Me.name() { Who::Me } else { Who::Other };
                let number = first + k as u64;
                let spoken = if who == Who::Me { &mut mine } else { &mut others };
                while spoken.next_if(|said| u64::from(said.line.line) < number).is_some() {}
                said.push(match spoken.next_if(|said| u64::from(said.line.line) == number) {
                    Some(spoken) => {
                        then = spoken.line.t1 + origin;
                        ChatLine { number, who, text: spoken.line.text.clone(), start: spoken.line.t0 + origin, end: then,
                                   chars: spoken.line.chars.iter().map(|(n, s)| (*n, s + origin)).collect() }
                    }
                    // (it says nothing: at the time it came to)
                    None => {
                        then = py_max(then, line.at.unwrap_or(then));
                        ChatLine { number, who, text: crate::text::strip(&crate::text::without_tags(&crate::text::chars(&line.text))).iter().collect(), start: then, end: then, chars: Vec::new() }
                    }
                });
            }
            // (which avatar holds a direction till it is released, as it stands after the lines)
            let holding = [&laid.me, &laid.other].map(|stage| stage.trailing.as_ref().is_some_and(Trailing::holds));
            // (the plans are made to their ends here too: lines the plans cannot hold are refused when they are said)
            let own = py_max(finishing::rest(&mut laid.me)?, finishing::rest(&mut laid.other)?);
            actor::close_trailing(&mut laid.me, own, false)?;
            actor::close_trailing(&mut laid.other, own, false)?;
            finishing::finish(laid.me, own, origin)?;
            finishing::finish(laid.other, own, origin)?;
            Ok((said, ended + origin, own + origin, holding))
        })?;
        self.said = said;
        // (messages acted as one: each is told with the times of the whole, its own text all shown as it begins)
        let mut k = 0;
        while k < self.said.len() {
            let end = (k + 1..self.said.len()).find(|&j| !self.joined.get(j).copied().unwrap_or(false)).unwrap_or(self.said.len());
            if end > k + 1 {
                let (start, stop, says) = (self.said[k].start, self.said[k].end, !self.said[k].chars.is_empty());
                for (told, line) in self.said[k..end].iter_mut().zip(&self.lines[k..end]) {
                    told.text = text::strip(&text::without_tags(&text::chars(&line.text))).iter().collect();
                    told.start = start;
                    told.end = stop;
                    let n = u32::try_from(told.text.chars().count()).unwrap_or(u32::MAX);
                    told.chars = if says { vec![(n, start)] } else { Vec::new() };
                }
            }
            k = end;
        }
        self.ended = ended;
        self.quiet = quiet;
        self.holding = holding;
        Ok(())
    }

    /// The messages of the chat's window (those since its last fold: an app keeps its own history) in order, with
    /// when each is said on the app's clock. The times of messages still waiting their turn are as now planned: a
    /// fold while they wait brings them forward.
    pub fn lines(&self) -> Vec<ChatLine> {
        self.said.clone()
    }

    /// The message being said at `now` (the app's clock) and how many of its characters are said: (its number, the
    /// characters), or None between messages. Every message before it has been said whole (one cut off by a fold
    /// too: its text is all there).
    pub fn said(&self, now: f64) -> Option<(u64, u32)> {
        said_in(&self.said, now)
    }
}
