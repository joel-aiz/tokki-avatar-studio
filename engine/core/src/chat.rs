//! A live chat: messages come one by one, each at a time of the app's clock, and after each both avatars' acting
//! plans are made again from all of them. The lines are acted as the actor acts a chat (actor::perform_chat, which is
//! pipeline/acting.py's chat_motions); what Python does not have is here and in actor/live.rs:
//!
//! - a message that arrives at a time starts a margin after it at the earliest, and the plan made with it is the
//!   plan made before it up to the moment it arrived (the avatar playing goes on in the new plan from where it is)
//! - a plan lasts to a horizon past `now`: the avatars breathe, blink and look about while they wait
//! - a chat that has gone on long is folded when it is at rest: the lines so far are put away and the plans start
//!   again from that moment (`Performance::origin`), with the moods, the line numbers and the eyes' seed carried on
//! - the two who take part are "me" and "other" from the first line (Python counts only those who speak)
//!
//! A message without an arrival time follows the one before as in Python: a chat of such messages, both sides
//! speaking, has the plans of actor::perform_chat to the last key (`plans_to(None)`).
use crate::actor::{self, finishing, Live, Opening, Script, Stage};
use crate::feeling::{BeatIn, EmotionIn, HiddenIn, LineIn, ReactionIn};
use crate::mood::{with_moods_after, Mooded};
use crate::performance::{Performance, MAX_LINES};
use crate::pynum::py_max;
use crate::pyrandom::seed_of;
use crate::rules::Rules;
use crate::{Bundle, EngineError, Shared};
use std::sync::Arc;

// ---------------------------------------------------------------- the live rules' own values (the rest are the actor's)
/// The longest message, in characters (code points). A longer one is refused: at the actor's pace 2,000 syllables
/// are said for nearly five minutes.
pub const TEXT_MAX: usize = 2_000;
/// s added to the earliest thing a line lays before its start (the face's lead and ease, the take before a strong
/// feeling) to make the start margin: a line starts this long after its arrival + that. More: a slower answer;
/// less than 0: something of the line would be laid before it arrived.
pub const MARGIN_SLACK: f64 = 0.05;
/// s beyond the face's ease-in that the next line must start after the last one's end for the face to come to rest
/// in between. Less: the face dips to rest and back between lines that follow closely; more: it holds the last
/// feeling through short silences.
pub const GAP_REST: f64 = 0.3;
/// s a plan lasts past `now`: the app has that long to ask again (it asks at every message, and while idle every
/// 30 s or so). Longer: more of the idle eyes is made each time; shorter: the app must ask more often.
pub const HORIZON: f64 = 60.0;
/// The last seconds of a plan are not final: its end is where the eyes' drift and darts come to rest, and a plan made
/// later goes on there instead. Up to this long before its end a plan is what any later plan is (no new message).
pub const UNSETTLED: f64 = 5.0;
/// s since its origin after which a chat is folded at its next rest. Shorter: plans stay small (they are made whole
/// at every message); each fold starts the eyes' rhythm anew.
pub const FOLD_AFTER: f64 = 600.0;
/// s the chat must have been at rest (both plans past their own ends) before it is folded.
pub const FOLD_IDLE: f64 = 2.0;
/// s since its origin after which a chat is folded even while it is acting (what is being said is cut off): a chat
/// that never rests would outgrow what a plan holds. Lines said through lay about 100 keys a second: 1,200 s of them
/// stay under performance::MAX_KEYS (and far under MAX_DURATION).
pub const FOLD_FORCED_AFTER: f64 = 1_200.0;
/// s the lines already planned may end after a new message's arrival: messages are acted one after another, and one
/// that would wait longer than this is refused.
pub const BACKLOG: f64 = 300.0;
/// The latest time of the app's clock (s): up to here a time keeps a tenth of a microsecond, the plans' times are
/// compared to a microsecond.
pub const CLOCK_MAX: f64 = 1e9;
/// How far the other avatar's seed of the eyes' rhythm is from this one's in a live chat (an avatar's three streams,
/// the blinks, the darts and the drifts, are its seed + 1, 2, 3).
pub const OTHER_SEED: u64 = 4;

/// s after its arrival a line starts at the earliest: as long as the earliest thing a line lays before its own start
/// (the face leads the words by LEAD and eases in over EASE_IN, a strong feeling's take comes before that), and a
/// little (MARGIN_SLACK). `actor::leads` measures what lines really lay.
pub fn start_margin(rules: &Rules) -> f64 {
    rules.lead + rules.ease_in + rules.take.last().map_or(0.0, |key| key[0]) + MARGIN_SLACK
}

/// The live rules' times, from the actor's own.
pub fn live(rules: &Rules) -> Live {
    Live { margin: start_margin(rules), gap: rules.ease_in + GAP_REST }
}

fn input(message: impl Into<String>) -> EngineError {
    EngineError::Input(message.into())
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

/// What one avatar carries over a fold: the feeling it last wore and how strongly (a feeling comes on against it),
/// what it last heard (a calm "괜찮아" after sad news), and the gestures and marks of the last while (they rest).
#[derive(Debug, Clone, Default)]
struct Side {
    feeling: (Option<String>, f64),
    heard: Option<String>,
    /// (start s on the app's clock, name)
    gestures: Vec<(f64, String)>,
    marks: Vec<(f64, String)>,
}

/// A chat as it stands: its settings, the lines since its origin, and what was carried over the last fold.
#[derive(Debug, Clone)]
pub struct Chat {
    shared: Arc<Shared>,
    rate: Option<f64>,
    at_once: bool,
    /// the time on the app's clock the plans' 0 is at
    origin: f64,
    /// the lines since the origin, each with the time it arrived at (the app's clock) if it came with one
    lines: Vec<LineIn>,
    /// how many lines were folded away: the number of the first of `lines`
    folded: u32,
    /// the moods (and who asked last) as they stood at the fold
    mooded: Mooded,
    sides: [Side; 2],
    /// the seed of the eyes' rhythm of a chat that began as a script does (its first message without a time): the
    /// first text's, for both avatars, as in Python. None: a live chat's own seeds (`opening`)
    seed: Option<u64>,
    /// every message so far with its times (the folded ones first)
    said: Vec<ChatLine>,
    /// the latest arrival time given
    last_at: Option<f64>,
    /// the app's clock where the lines planned so far end, and from when both avatars are at rest again
    ended: f64,
    quiet: f64,
}

/// Both avatars' stages of some lines, and where the moods stand after them.
struct Laid<'a> {
    me: Stage<'a>,
    other: Stage<'a>,
    mooded: Mooded,
}

impl Chat {
    /// A chat of the bundle's rules whose messages are shown whole (a long one is acted in short), said at the
    /// actor's own pace.
    pub fn new(bundle: &Bundle) -> Chat {
        Chat::of(Arc::clone(&bundle.shared), None, true)
    }

    /// A chat said at `rate` syllables a second (None: the actor's pace; within actor::RATES), its messages shown
    /// whole (`at_once`) or as they are said.
    pub fn with(bundle: &Bundle, rate: Option<f64>, at_once: bool) -> Result<Chat, EngineError> {
        if rate.is_some_and(|rate| rate != 0.0 && !(rate.is_finite() && (actor::RATES[0]..=actor::RATES[1]).contains(&rate))) {
            return Err(input(format!("a chat's rate is {} to {} syllables a second", actor::RATES[0], actor::RATES[1])));
        }
        Ok(Chat::of(Arc::clone(&bundle.shared), rate, at_once))
    }

    fn of(shared: Arc<Shared>, rate: Option<f64>, at_once: bool) -> Chat {
        let rules = &shared.rules;
        // (an empty plan's own length: actor::finishing::rest of no lines)
        let quiet = actor::opening_time(rules) + rules.end_rest + 0.3;
        Chat {
            shared, rate, at_once, origin: 0.0, lines: Vec::new(), folded: 0, mooded: Mooded::default(), sides: [Side::default(), Side::default()],
            seed: None, said: Vec::new(), last_at: None, ended: 0.0, quiet,
        }
    }

    /// The time on the app's clock the plans' 0 is at: 0 until a long chat is folded.
    pub fn origin(&self) -> f64 {
        self.origin
    }

    /// The script of one side over `lines` (their arrival times made the plan's: from the origin).
    fn script(&self, who: Who, lines: &[LineIn]) -> Result<Script, EngineError> {
        let rules = &self.shared.rules;
        let side = rules.chat_sides.get(who.name()).ok_or_else(|| EngineError::Format(format!("shared.json: rules.CHAT_SIDES has no {}", who.name())))?;
        let lines = lines.iter().map(|line| LineIn { at: line.at.map(|at| at - self.origin), ..line.clone() }).collect();
        Ok(Script { lines, me: who.name().to_string(), rate: self.rate, toward: Some(side * rules.chat_look), at_once: self.at_once, until: None })
    }

    /// How a side's stage opens: after the lines folded away, with what was carried over them.
    fn opening(&self, who: Who) -> Opening {
        let rules = &self.shared.rules;
        let side = &self.sides[who as usize];
        let past = |clips: &[(f64, String)]| clips.iter().map(|(at, name)| (at - self.origin, name.clone())).collect();
        // (a live chat's avatars each have a rhythm of their own: with one seed, as a script's, the two at rest would
        // blink and look about as one)
        let own = seed_of("") + if who == Who::Other { OTHER_SEED } else { 0 };
        Opening {
            from: Some((actor::opening_time(rules), self.folded)),
            seed: Some(self.seed.unwrap_or(own)),
            live: Some(live(rules)),
            feeling: side.feeling.clone(),
            heard: side.heard.clone(),
            past_gestures: past(&side.gestures),
            past_marks: past(&side.marks),
        }
    }

    /// Both sides' lines laid (no rest after them yet), given to `then`.
    fn laid<R>(&self, lines: &[LineIn], then: impl FnOnce(Laid) -> Result<R, EngineError>) -> Result<R, EngineError> {
        let rules = &self.shared.rules;
        let both = [Who::Me.name().to_string(), Who::Other.name().to_string()];
        let (before, mooded) = with_moods_after(rules, lines, Some(&both), &self.mooded)?;
        let (mine, others) = (self.script(Who::Me, lines)?, self.script(Who::Other, lines)?);
        let me = actor::act(rules, &mine, &before, self.opening(Who::Me))?;
        let other = actor::act(rules, &others, &before, self.opening(Who::Other))?;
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
            Ok((Arc::new(finishing::finish(laid.me, duration, self.origin)?), Arc::new(finishing::finish(laid.other, duration, self.origin)?)))
        })
    }

    /// Both avatars' plans (me, other) at `now` on the app's clock, lasting HORIZON s past it. A plan's times are from
    /// its origin (`Performance::origin`): the moment `now` is its `now - origin`.
    ///
    /// The chat is not changed, but for this: a chat more than FOLD_AFTER s past its origin that is at rest at `now`
    /// (both avatars past their plans' own ends by FOLD_IDLE s, and not in a blink) is folded there: the lines so far
    /// are put away and the origin moves to `now`.
    /// Errors: `now` not a number, below 0, above CLOCK_MAX, or before the origin (a fold has passed it).
    pub fn plans(&mut self, now: f64) -> Result<(Arc<Performance>, Arc<Performance>), EngineError> {
        self.check_clock("now", now)?;
        if now < self.origin {
            return Err(input("now is before the chat's origin: the chat was folded after it"));
        }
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
        // (not while an eye is shut: the plans after the fold open on the rest face)
        let (me, other) = self.plans_to(Some(at + UNSETTLED))?;
        Ok([me, other].iter().all(|plan| plan.value("blink", "blink", at - self.origin) < 0.01))
    }

    /// The lines so far are put away and the origin moves to `origin` (the app's clock): what the rules look back at
    /// is carried over (the moods, each side's last feeling and what it heard, recent gestures and marks).
    fn fold(&mut self, origin: f64) -> Result<(), EngineError> {
        let rules = &self.shared.rules;
        let keep = rules.gesture_rest.max(rules.mark_rest);
        let was = self.origin;
        let (mooded, sides) = self.laid(&self.lines, |laid| {
            let side = |stage: &Stage, old: &Side| {
                let recent = |clips: Vec<(f64, String)>| clips.into_iter().filter(|(at, _)| origin - at <= keep).collect::<Vec<_>>();
                let gestures = old.gestures.iter().cloned().chain(stage.gestures.iter().map(|g| (g.start + was, g.name.clone()))).collect();
                let marks = old.marks.iter().cloned().chain(stage.marks.iter().map(|(at, name)| (at + was, name.clone()))).collect();
                Side { feeling: stage.feeling.clone(), heard: stage.heard.clone(), gestures: recent(gestures), marks: recent(marks) }
            };
            Ok((laid.mooded, [side(&laid.me, &self.sides[0]), side(&laid.other, &self.sides[1])]))
        })?;
        let count = u32::try_from(self.lines.len()).ok().and_then(|n| self.folded.checked_add(n)).ok_or_else(|| input("too many lines to number"))?;
        self.mooded = mooded;
        self.sides = sides;
        self.folded = count;
        self.lines.clear();
        self.origin = origin;
        self.ended = origin;
        self.quiet = origin + actor::opening_time(rules) + rules.end_rest + 0.3;
        Ok(())
    }

    /// A message is said: `who` says `text`, which arrived at `at` on the app's clock (None: it follows the message
    /// before as in a script, with no time of its own), judged by `labels` if a model judged it (else by the word
    /// rules). On an error the chat is as it was.
    ///
    /// Errors: a text longer than TEXT_MAX characters; `at` not a number, below 0, above CLOCK_MAX or earlier than
    /// the arrival before it; labels naming a feeling, a face, an act or a cue the bundle does not have; a text the
    /// actor cannot read (a tag without a name, a level that is no number); the lines already planned ending more
    /// than BACKLOG s after `at`; more lines than a plan holds, or lines the plans cannot hold (too long, too many
    /// keys).
    pub fn say(&mut self, who: Who, text: &str, at: Option<f64>, labels: Option<Labels>) -> Result<(), EngineError> {
        if text.chars().count() > TEXT_MAX {
            return Err(input(format!("a message is longer than {TEXT_MAX} characters")));
        }
        if let Some(at) = at {
            self.check_clock("a message's arrival", at)?;
            if self.last_at.is_some_and(|last| at < last) {
                return Err(input("a message arrived before the one before it"));
            }
        }
        // (messages are acted one after another: one that would wait too long is refused)
        if at.or(self.last_at).is_some_and(|then| self.ended - then > BACKLOG) {
            return Err(input(format!("the messages before this one are still being acted {BACKLOG} s after it arrived")));
        }
        let labels = labels.unwrap_or_default();
        let line = LineIn {
            who: who.name().to_string(), text: text.to_string(), emotion: labels.emotion, intensity: labels.intensity, beats: labels.beats,
            hidden: labels.hidden, reaction: labels.reaction, at,
        };
        line.check(&self.shared.rules)?;
        let mut next = self.clone();
        // a long chat at rest when the message arrives is folded there: the message is the first of the plans after
        if let Some(at) = at {
            if at >= next.origin && next.folds_at(at)? {
                // (the plans open as a script does, START_REST and the face's lead before the first words: the origin
                // is set so that this message starts its margin after it arrived, as any other)
                let rules = &self.shared.rules;
                next.fold(at - (actor::opening_time(rules) - start_margin(rules)).max(0.0))?;
            }
        }
        if next.lines.len() >= MAX_LINES {
            return Err(input(format!("a chat holds at most {MAX_LINES} lines between two folds")));
        }
        if next.said.is_empty() && at.is_none() {
            // the eyes' rhythm: seeded by the first text as in Python, when the chat begins as a script does (its first
            // message without a time). One that begins with a message arriving at a time keeps the rhythm the plans
            // before that message had (`opening`)
            next.seed = Some(seed_of(text));
        }
        next.lines.push(line);
        next.last_at = at.or(next.last_at);
        next.time()?;
        *self = next;
        Ok(())
    }

    /// The lines since the origin are laid to learn their times: when each is said (its speaker's plan), where they
    /// end and when both avatars are at rest again. An error if they cannot be planned.
    fn time(&mut self) -> Result<(), EngineError> {
        let (origin, first) = (self.origin, self.folded);
        let (said, ended, quiet) = self.laid(&self.lines, |mut laid| {
            let ended = py_max(laid.me.t, laid.other.t);
            let mut said = Vec::with_capacity(self.lines.len());
            let mut then = origin;
            for (k, line) in self.lines.iter().enumerate() {
                let who = if line.who == Who::Me.name() { Who::Me } else { Who::Other };
                let number = first.checked_add(k as u32);
                let stage = if who == Who::Me { &laid.me } else { &laid.other };
                let spoken = stage.lines.iter().find(|said| Some(said.line.line) == number);
                said.push(match spoken {
                    Some(spoken) => {
                        then = spoken.line.t1 + origin;
                        ChatLine { who, text: spoken.line.text.clone(), start: spoken.line.t0 + origin, end: then,
                                   chars: spoken.line.chars.iter().map(|(n, s)| (*n, s + origin)).collect() }
                    }
                    // (it says nothing: at the time it came to)
                    None => {
                        then = py_max(then, line.at.unwrap_or(then));
                        ChatLine { who, text: crate::text::strip(&crate::text::without_tags(&crate::text::chars(&line.text))).iter().collect(), start: then, end: then, chars: Vec::new() }
                    }
                });
            }
            // (the plans are made to their ends here too: lines the plans cannot hold are refused when they are said)
            let own = py_max(finishing::rest(&mut laid.me)?, finishing::rest(&mut laid.other)?);
            finishing::finish(laid.me, own, origin)?;
            finishing::finish(laid.other, own, origin)?;
            Ok((said, ended + origin, own + origin))
        })?;
        // (the messages folded away keep the times they had; those since the origin are timed anew)
        self.said.truncate(self.folded as usize);
        self.said.extend(said);
        self.ended = ended;
        self.quiet = quiet;
        Ok(())
    }

    /// Every message of the chat in order, with when it is said on the app's clock.
    pub fn lines(&self) -> Vec<ChatLine> {
        self.said.clone()
    }

    /// The message being said at `now` (the app's clock) and how many of its characters are said: the last one whose
    /// time `now` is in (its number among `lines()`), or None between messages.
    pub fn said(&self, now: f64) -> Option<(usize, u32)> {
        let i = self.said.iter().rposition(|line| !line.chars.is_empty() && line.start <= now && now < line.end)?;
        let n = self.said[i].chars.iter().filter(|(_, s)| *s <= now).map(|(n, _)| *n).max().unwrap_or(0);
        Some((i, n))
    }
}
