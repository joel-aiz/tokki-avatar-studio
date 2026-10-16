//! The actor (pipeline/acting.py `perform`): a script's lines made one avatar's acting plan: the face, the eyes, the
//! head, the mouth and the body over time, for the lines the avatar says and the ones it hears; and a chat made both
//! avatars' plans (`perform_chat`: acting.chat_motions). Each function names the Python one it is a port of, statement
//! by statement, in Python's order of arithmetic and of random draws: the plans are Python's key for key
//! (tests/planner_plans.rs).
//!
//! - this file: the script, the chat, the stage (perform's own variables and inner functions: emotion_to, mood_from,
//!   gesture, onset, mark, glance), the loop over the lines, a line of emoji alone
//! - speaking.rs: a line the avatar says, sentence by sentence
//! - listening.rs: a line it hears, over the times its speaker says it (speak_span)
//! - moves.rs: what the head and the face do on a tag, a question, a "메롱" (wink, raspberry, direct, ask, micro...)
//! - finishing.rs: once the lines are laid: back to rest, the length, the feelings' curves, the blinks, the eyes' darts
//!
//! Not ported, and an error when asked for: a voice (647-752 and its branches), a streamed answer ("stream": cps), a
//! script without "me".
mod directing;
pub(crate) mod finishing;
mod listening;
mod live;
mod moves;
mod speaking;

pub use finishing::BLINK;
pub use live::{Lead, Live, BLINK_APART, COVER_AHEAD, COVER_OFF, COVER_ON, COVER_PAD, MOOD_EASE, REST_AFTER, SWAP_BLINK, WINK_AHEAD};
pub(crate) use live::{opening_time, Group, Opening};
pub(crate) use directing::{close_trailing, Trailing};

use crate::curves::Curves;
use crate::feeling::{behavior, blend, close, emoji_feeling, join, parse_line, recipe, LineIn, Mix};
use crate::mood::{with_moods, Moods};
use crate::performance::{Clip, Effect, Line, Performance, EXPR, MAX_DURATION, MAX_KEYS};
use crate::pynum::{py_max, py_round};
use crate::pyrandom::{seed_of, PyRandom};
use crate::rules::{Behavior, Rules};
use crate::text;
use crate::{EngineError, Shared};
use serde::Deserialize;

/// The paces a script may be said at (syllables a second): the studio's own are 5 to 20, and a reference chat is
/// said at 3. Outside these a plan is refused: far slower it could not end within a plan's length, far faster its
/// keys pile up on one moment.
pub const RATES: [f64; 2] = [1.0, 40.0];

fn input(message: impl Into<String>) -> EngineError {
    EngineError::Input(message.into())
}

/// A time lines are laid from or to must be one a plan can have (0 to performance::MAX_DURATION s): `what` it is the
/// time of is said in the error.
fn check_time(what: &str, t: f64) -> Result<(), EngineError> {
    if t.is_finite() && (0.0..=MAX_DURATION).contains(&t) {
        return Ok(());
    }
    Err(input(format!("{what} at a time no plan has (0 to {MAX_DURATION} s)")))
}

/// The bundle's rules lack something the actor reads (Python: a KeyError).
fn rules_error(message: impl Into<String>) -> EngineError {
    EngineError::Format(message.into())
}

/// A chat as one avatar acts it (acting.chat_script): the lines in order, whose avatar this is (it says the lines of
/// that name and hears the others), and how.
#[derive(Debug, Clone, Default, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Script {
    #[serde(default)]
    pub lines: Vec<LineIn>,
    /// whose avatar acts: the `who` of the lines it says
    pub me: String,
    /// syllables a second the avatars speak at (within RATES); None (or 0): the rules' pace
    #[serde(default)]
    pub rate: Option<f64>,
    /// the side the other avatar is on (gaze x): where the eyes go while it speaks
    #[serde(default)]
    pub toward: Option<f64>,
    /// the messages are shown whole: a long one is acted in short
    #[serde(default)]
    pub at_once: bool,
    /// s the plan lasts at least (as long as the other avatar's)
    #[serde(default)]
    pub until: Option<f64>,
}

/// A chat of two avatars, "me" and "other" (the rules' CHAT_SIDES), each saying its own lines and hearing the other's
/// on one timeline: what acting.chat_script makes each one's script of.
#[derive(Debug, Clone, Default, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChatIn {
    #[serde(default)]
    pub lines: Vec<LineIn>,
    /// syllables a second the avatars speak at (within RATES); None (or 0): the rules' pace
    #[serde(default)]
    pub rate: Option<f64>,
    /// the messages are shown whole: a long one is acted in short
    #[serde(default)]
    pub at_once: bool,
}

/// A line as it was said (an entry of acting.Performance.lines): its text and times, and when each sentence ends.
#[derive(Debug, Clone)]
pub struct Said {
    pub line: Line,
    /// s each sentence is said by
    pub ends: Vec<f64>,
}

/// A pose of the feelings' layer: {channel: value} in the order the channels were put in.
pub(crate) type Pose = Vec<(String, f64)>;

/// perform's own variables while the lines are laid: the layers, and what is laid out once every time is known.
pub(crate) struct Stage<'a> {
    pub rules: &'a Rules,
    pub emo: Curves,
    pub accent: Curves,
    pub gaze: Curves,
    pub look: Curves,
    pub blinks: Curves,
    pub mouth: Curves,
    pub head: Curves,
    pub sacc: Curves,
    /// the breath, the lean and the bounce (bones, not face channels)
    pub body: Curves,
    /// (start s, motion name, how far it moves)
    pub gestures: Vec<Clip>,
    pub lines: Vec<Said>,
    /// (start s, mark name)
    pub marks: Vec<(f64, String)>,
    /// s: where the next line starts
    pub t: f64,
    /// the emotion poses and their times: laid out as curves once all times are known
    pub targets: Vec<Target>,
    /// how the eyes and the head move from each time on
    pub moods: Vec<MoodFrom>,
    /// times the gaze moves a lot (a blink goes with them)
    pub gaze_shifts: Vec<f64>,
    /// times a new feeling comes on (a blink goes with them first of all)
    pub onsets: Vec<f64>,
    pub sentence_ends: Vec<f64>,
    /// the strongest emotion of the last sentence and its level: a change of it is an onset
    pub feeling: (Option<String>, f64),
    /// the line a comic mark popped on (one a line at most)
    pub marked: Option<u32>,
    /// the line a gesture played on (one a line at most)
    pub gestured: Option<u32>,
    /// (from, to) s: a gesture's effects in place of face parts (GESTURE_HIDES)
    pub covered: Vec<(f64, f64)>,
    pub effects: Vec<Effect>,
    /// (from, to) s: the avatar waits (a line {"wait"}): it blinks more often then
    pub waits: Vec<(f64, f64)>,
    /// the feeling of the last line heard (MASKED)
    pub heard: Option<String>,
    pub line_no: u32,
    /// the line's own random numbers
    pub rng: PyRandom,
    /// ...and its variation's (VARY_*: how a sentence closes, the word it beats on, where a look aside goes), on a
    /// stream of their own
    pub vary: PyRandom,
    /// s the avatar's last words so far end at (the greatest end of acting.py's `beats` of the speaker "bot")
    pub said_until: Option<f64>,
    /// s a syllable
    pub syllable: f64,
    /// whose avatar acts: it says the lines of this `who` and hears the others
    pub me: &'a str,
    /// the side the other avatar is on (gaze x): where the eyes go while it speaks
    pub toward: Option<f64>,
    /// the messages are shown whole: a long one is acted in short
    pub at_once: bool,
    /// the seed of the first line's text: the eyes' rhythm over the whole plan is drawn from it (+1, +2, +3)
    pub seed: u64,
    /// the live rules, for a script whose lines come with the times they arrived at (live.rs); None: Python's flow
    pub live: Option<Live>,
    /// the time the line being laid arrived at, if it came with one (and the script is live)
    pub arrived: Option<f64>,
    /// the time the latest line with an arrival time arrived at (none yet: before all time)
    pub known: f64,
    /// what was laid by the lines of each arrival, by where their part of the lists begins (the first: before any)
    pub groups: Vec<Group>,
    /// the rest time the plan had before a line was joined to it without that rest: the next face laid takes it
    pub rest_before: Option<f64>,
    /// a line that arrived at a time is being laid and has worn no face yet: the next face laid is its first
    pub entering: bool,
    /// the rests such plans would have ended on, each known until the line that took its place arrived
    pub rests_unlaid: Vec<MoodFrom>,
    /// gestures and marks (start s, name) from before this plan's 0 (a chat folded): they rest as the plan's own do
    pub past_gestures: Vec<(f64, String)>,
    pub past_marks: Vec<(f64, String)>,
    /// for each line laid: where it starts and the earliest time anything of it is laid at
    pub leads: Vec<Lead>,
    /// live: what the avatar goes on doing after its last line, till the next arrives or the plan ends
    pub trailing: Option<directing::Trailing>,
    /// live: the line being laid is a direction (it starts Live::direct_margin after it arrived)
    pub directing: bool,
    /// live: what the idle picks are drawn from, with the line after which the avatar waits (Opening::idle_seed)
    pub idle_seed: u64,
}

/// An emotion pose the face goes to by `at`.
#[derive(Debug, Clone)]
pub(crate) struct Target {
    pub at: f64,
    pub pose: Pose,
    /// live: the plan before this target's line arrived had its rest at this time (the line was joined without it):
    /// the face before decides its settling as that plan did
    pub rest_before: Option<f64>,
    /// live: the first face of a line that arrived at a time. It takes its whole ease-in: if the face before
    /// leaves it less room, it is there later
    pub enters: bool,
}

/// How the eyes and the head move from a time on, and since when (and until when) a plan knows it: the arrival of
/// the line that laid it (before all time for a line without one).
#[derive(Debug, Clone)]
pub(crate) struct MoodFrom {
    pub from: f64,
    pub mood: Behavior,
    pub known: f64,
    /// (a rest that a later line took the place of: known until that line arrived; else for ever)
    pub until: f64,
}

/// acting.py: perform (1590-1591). s a syllable at a script's rate: syllables a second (a chat's pace); none given, or
/// 0 as Python takes it: SYLLABLE's. A rate that is not a number or outside RATES is an error.
pub(crate) fn syllable_of(rules: &Rules, rate: Option<f64>) -> Result<f64, EngineError> {
    match rate {
        None => Ok(rules.syllable),
        Some(rate) if rate == 0.0 => Ok(rules.syllable),
        Some(rate) if rate.is_finite() && (RATES[0]..=RATES[1]).contains(&rate) => Ok(1.0 / rate),
        Some(_) => Err(input(format!("the rate is not {} to {} syllables a second", RATES[0], RATES[1]))),
    }
}

impl<'a> Stage<'a> {
    /// acting.py: perform (1575-1615): the layers at rest and nothing laid yet. `from`: (the time the first line
    /// starts at, its number), the script's "_from".
    fn new(rules: &'a Rules, script: &'a Script, opening: Opening) -> Result<Stage<'a>, EngineError> {
        for (what, value) in [("toward", script.toward), ("until", script.until)] {
            if value.is_some_and(|v| !v.is_finite()) {
                return Err(input(format!("the script's {what} is not a finite number")));
            }
        }
        let syllable = syllable_of(rules, script.rate)?;
        // (a chat opens by speaking: room for the face to come in from rest, and for the take too)
        let (t, first_no) = opening.from.unwrap_or((opening_time(rules), 0));
        let first_text = script.lines.first().map_or("", |line| line.text.as_str());
        let mut stage = Stage::bare(rules, &script.me, syllable, script.at_once, t, first_no, opening.seed.unwrap_or_else(|| seed_of(first_text)))?;
        stage.toward = script.toward;
        stage.live = opening.live;
        stage.heard = opening.heard;
        stage.past_gestures = opening.past_gestures;
        stage.past_marks = opening.past_marks;
        stage.idle_seed = opening.idle_seed.unwrap_or(stage.seed);
        if stage.live.is_some() {
            // a live chat's avatars wait from the plan's first moment, till the first line arrives; after a fold they
            // go on with what they were doing then
            match opening.trailing {
                Some(trailing) => stage.trailing = Some(trailing),
                None => {
                    let after = first_no.checked_sub(1).map_or("start".to_string(), |n| n.to_string());
                    directing::wait_after(&mut stage, 0.0, &after);
                }
            }
        }
        Ok(stage)
    }

    /// A stage with nothing laid: for a script (`new`), and for one line timed alone as its speaker says it
    /// (listening::speak_span), whose pace is the script's, already read.
    fn bare(rules: &'a Rules, me: &'a str, syllable: f64, at_once: bool, t: f64, first_no: u32, seed: u64) -> Result<Stage<'a>, EngineError> {
        check_time("the first line starts", t)?;
        let rest = rules.behaviors.get("neutral").ok_or_else(|| rules_error("shared.json: rules.BEHAVIORS has no neutral"))?;
        let mut body = Curves::default();
        for (ch, v) in [("breath", rest.breath), ("breath_depth", rest.breath_depth), ("lean", 0.0)] {
            body.add(ch, 0.0, v);
        }
        Ok(Stage {
            rules,
            emo: Curves::default(),
            accent: Curves::default(),
            gaze: Curves::default(),
            look: Curves::default(),
            blinks: Curves::default(),
            mouth: Curves::default(),
            head: Curves::default(),
            sacc: Curves::default(),
            body,
            gestures: Vec::new(),
            lines: Vec::new(),
            marks: Vec::new(),
            t,
            targets: Vec::new(),
            moods: vec![MoodFrom { from: 0.0, mood: rest.clone(), known: f64::NEG_INFINITY, until: f64::INFINITY }],
            gaze_shifts: Vec::new(),
            onsets: Vec::new(),
            sentence_ends: Vec::new(),
            feeling: (None, 0.0),
            marked: None,
            gestured: None,
            covered: Vec::new(),
            effects: Vec::new(),
            waits: Vec::new(),
            heard: None,
            line_no: first_no,
            rng: PyRandom::new(seed),
            vary: PyRandom::new(seed),
            said_until: None,
            syllable,
            me,
            toward: None,
            at_once,
            seed,
            live: None,
            arrived: None,
            known: f64::NEG_INFINITY,
            groups: vec![Group { known: f64::NEG_INFINITY, onsets: 0, shifts: 0, ends: 0, effects: 0, covers: 0 }],
            rest_before: None,
            entering: false,
            rests_unlaid: Vec::new(),
            past_gestures: Vec::new(),
            past_marks: Vec::new(),
            leads: Vec::new(),
            trailing: None,
            directing: false,
            idle_seed: seed,
        })
    }

    /// The keys laid so far are no more than a plan may hold (performance::MAX_KEYS): asked as the lines are laid, so
    /// a script too long for a plan is refused before its keys are all made.
    pub fn check_keys(&self) -> Result<(), EngineError> {
        let layers = [&self.emo, &self.accent, &self.gaze, &self.look, &self.blinks, &self.mouth, &self.head, &self.sacc, &self.body];
        if layers.iter().map(|layer| layer.key_count()).sum::<usize>() > MAX_KEYS {
            return Err(input(format!("the lines make a plan of more keys than a plan holds ({MAX_KEYS})")));
        }
        Ok(())
    }

    /// acting.py: perform (1680-1683, 1737-1741), one line laid from where the one before ended: said if it is the
    /// avatar's own, else heard. `before`: what came before it (mood::with_moods).
    fn lay(&mut self, line_no: u32, line: &LineIn, before: &Moods) -> Result<(), EngineError> {
        if line.joined {
            // (acted as a part of the line before it: Chat joins messages that waited their turn)
            return Ok(());
        }
        let rules = self.rules;
        // (a time or a count no plan can have: refused before more is laid from it)
        check_time("a line starts", self.t)?;
        self.check_keys()?;
        self.line_no = line_no;
        // (the time a line arrived at is a live script's: any other follows the line before, as in Python)
        self.arrived = self.live.and(line.at);
        if self.arrived.is_none() {
            // (Python's flow: no waiting of its own between the lines)
            self.trailing = None;
        }
        let speaker = if line.who == self.me { "bot" } else { "user" };
        self.rng = PyRandom::new(seed_of(&format!("{line_no}:{speaker}:{}", line.text)));
        self.vary = PyRandom::new(seed_of(&format!("{line_no}:vary:{speaker}:{}", line.text)));
        if let Some(seconds) = line.wait {
            return directing::wait(self, seconds);
        }
        if line.release {
            return directing::release(self, speaker == "bot");
        }
        if let Some(written) = &line.direct {
            return directing::direct(self, written, speaker == "bot");
        }
        if speaker != "bot" {
            return listening::listen(self, line, before);
        }
        let sentences = parse_line(rules, &line.text, line.emotion.as_ref(), line.intensity, line.beats.as_deref(), line.hidden.as_ref())?;
        if sentences.is_empty() {
            let text = text::chars(&line.text);
            if let Some(felt) = emoji_feeling(rules, &text)? {
                let mark = self.begin_line()?;
                self.emoji_line(&text, felt)?;
                self.laid(mark);
            }
            return Ok(());
        }
        let mark = self.begin_line()?;
        speaking::speak(self, line, before, sentences)?;
        self.laid(mark);
        Ok(())
    }

    /// acting.py: emotion_to (1617). A motion played whole gives its face up as this one comes on.
    pub fn emotion_to(&mut self, pose: Pose, at: f64) {
        self.face_to(pose, at, false);
    }

    /// acting.py: emotion_to(..., last=True): the rest at a plan's end, which a motion played whole plays out over.
    pub fn rest_to(&mut self, at: f64) {
        self.face_to(Vec::new(), at, true);
    }

    fn face_to(&mut self, pose: Pose, at: f64, last: bool) {
        let (rest_before, enters) = (self.rest_before.take(), std::mem::take(&mut self.entering));
        self.targets.push(Target { at: py_max(at, 0.0), pose, rest_before, enters });
        if !last {
            for g in self.gestures.iter_mut().filter(|g| g.whole && g.until.is_none() && g.start < at) {
                g.until = Some(py_max(at, 0.0) - self.rules.ease_in);
            }
        }
    }

    /// acting.py: mood_from (1620). How the eyes and the head move from `at` on; the body eases into the feeling as
    /// the face does.
    pub fn mood_from(&mut self, mix: &Mix, intensity: f64, at: f64, under: Option<(&Mix, f64)>) -> Result<Behavior, EngineError> {
        let was = self.moods.last().map(|from| from.mood.clone()).ok_or_else(|| input("no mood to come from"))?;
        let now = behavior(self.rules, mix, intensity, under)?;
        self.moods.push(MoodFrom { from: py_max(at, 0.0), mood: now.clone(), known: self.known, until: f64::INFINITY });
        for (ch, before, after) in [("breath", was.breath, now.breath), ("breath_depth", was.breath_depth, now.breath_depth), ("lean", was.lean, now.lean)] {
            self.body.add(ch, py_max(at, 0.0), before);
            self.body.add(ch, py_max(at, 0.0) + self.rules.ease_in + MOOD_EASE, after);
        }
        Ok(now)
    }

    /// A gesture's length in frames and the frames its motion's face is on (acting.gesture_motion(name).frames,
    /// .face_span: the bundle's rules.gestureInfo).
    fn gesture_info(&self, name: &str) -> Result<&'a crate::rules::GestureInfo, EngineError> {
        self.rules.gesture_info.get(name).ok_or_else(|| rules_error(format!("shared.json: rules.gestureInfo has no {name}")))
    }

    /// s a gesture's motion lasts: `gesture_motion(name).frames / FPS`.
    pub fn gesture_length(&self, name: &str) -> Result<f64, EngineError> {
        Ok(self.gesture_info(name)?.frames as f64 / self.rules.fps as f64)
    }

    /// acting.py: gesture (1629). The body gesture of a motion from `at`, once a line and never over another (they
    /// start and end at rest, so one after another join up); size < 1: a small one (GESTURE_SMALL).
    pub fn gesture(&mut self, name: &str, at: f64, size: f64) -> Result<(), EngineError> {
        let rules = self.rules;
        if self.gestured == Some(self.line_no) {
            return Ok(());
        }
        if let Some(last) = self.gestures.last() {
            if at < last.start + self.gesture_length(&last.name)? + 0.2 {
                return Ok(());
            }
        }
        self.gestured = Some(self.line_no);
        self.gestures.push(Clip { start: py_max(at, 0.0), name: name.to_string(), size, whole: false, until: None });
        let fps = rules.fps as f64;
        // (on, off) s of the motion's face
        let face_span = |info: &crate::rules::GestureInfo| {
            info.face_span.map(|[on, off]| (on / fps, off / fps)).ok_or_else(|| rules_error(format!("shared.json: rules.gestureInfo.{name} has no faceSpan")))
        };
        if let Some(face) = rules.gesture_faces.get(name) {
            // the face stays with the body while it celebrates, whatever the next line says
            let (on, off) = face_span(self.gesture_info(name)?)?;
            let w = face.value;
            self.accent.pulse(&format!("{EXPR}{}", face.name), py_max(at, 0.0), &[(0.0, 0.0), (on, w), (off, w), (off + 0.4, 0.0)]);
        }
        if rules.gesture_hides.get(name).is_some() {
            // its effects in place of face parts (dizzy spirals): no blink over them, held till they are gone
            let (on, off) = face_span(self.gesture_info(name)?)?;
            self.covered.push((py_max(at, 0.0) + on - COVER_PAD, py_max(at, 0.0) + off + COVER_PAD));
        }
        Ok(())
    }

    /// acting.py: onset (1647). A new feeling comes on with the eyes and the head together: a blink as the face
    /// changes and the head settling into it. -> did it come on?
    pub fn onset(&mut self, mix: &Mix, intensity: f64, at: f64) -> Result<bool, EngineError> {
        let rules = self.rules;
        let top = mix.top()?;
        let was = self.feeling.0.as_deref();
        // (to a near face, a calm smile into joy: the face only eases over, no blink and nod: CLOSE)
        let mut new = Some(top) != was && top != "neutral" && intensity >= 0.4 && !was.is_some_and(|was| close(rules, top, was));
        // ...and the same feeling rising from mild to strong: it comes on again, with its mark and what it does
        // besides the face
        new = new || (Some(top) == was && top != "neutral" && self.feeling.1 < rules.accent_from && rules.accent_from <= intensity);
        self.feeling.1 = intensity;
        if new {
            self.onsets.push(at - rules.ease_in * 0.5);
            moves::nod_head(self, at - rules.ease_in, &[(0.0, 0.0), (rules.ease_in * 0.6, 0.12), (rules.ease_in + 0.3, 0.0)], true);
        }
        self.feeling.0 = Some(top.to_string());
        Ok(new)
    }

    /// acting.py: mark (1663). A recipe's comic mark shows as the feeling comes on strongly (`need`: MARK_FROM, or
    /// on the word that says it: MARK_POINT_FROM), once a line, as its motion shows it (a sigh once the words are
    /// said: `after`).
    pub fn mark(&mut self, name: Option<&str>, intensity: f64, at: f64, after: f64, need: f64) {
        let Some(name) = name.filter(|name| !name.is_empty()) else { return };
        if intensity < need || self.marked == Some(self.line_no) || self.marks.iter().chain(&self.past_marks).any(|(was, n)| n == name && at - was < self.rules.mark_rest) {
            return;
        }
        self.marked = Some(self.line_no);
        let start = if self.rules.mark_after.iter().any(|m| m == name) { after } else { at };
        self.marks.push((start, name.to_string()));
    }

    /// acting.py: glance (1672). A look away and back: toward where the feeling looks (down when sad, up when
    /// thinking), else aside.
    pub fn glance(&mut self, at: f64, hold: f64, mood: &Behavior, size: f64) {
        let side = self.rng.choice(&[-1.0, 1.0]);
        let [x, y] = match mood.look_to {
            Some(to) => to,
            None => {
                // (aside, aside and up, aside and down: VARY_LOOKS, on the line's own stream)
                let y = 0.1 * self.rng.choice(&[-1.0, 1.0]);
                let looks = &self.rules.vary_looks;
                let at: Vec<usize> = (0..looks.len()).collect();
                [size, looks[self.vary.choice(&at)].1.unwrap_or(y)]
            }
        };
        // (a small look: GAZE_GAIN)
        let gain = self.rules.gaze_gain;
        for (ch, v) in [("gaze_x", x * side * gain), ("gaze_y", y * gain)] {
            self.gaze.pulse(ch, at, &[(0.0, 0.0), (0.15, v), (hold, v), (hold + 0.2, 0.0)]);
        }
        self.gaze_shifts.extend([at + 0.1, at + hold + 0.15]);
    }

    /// The avatar's words end at `end` (acting.py: `beats.append(Beat("bot", ...))`, of which only the last end is read).
    pub fn said(&mut self, end: f64) {
        self.said_until = Some(self.said_until.map_or(end, |until| py_max(until, end)));
    }

    /// acting.py: perform (1738-1775). A message of emoji alone: its face worn a moment, the mouth still (EMOJI_*); a
    /// laugh bounces, a thumb nods.
    fn emoji_line(&mut self, text: &[char], felt: (String, String, f64)) -> Result<(), EngineError> {
        let rules = self.rules;
        let (face, act, level) = felt;
        let nod = act == "nod";
        let act = if nod { "none" } else { act.as_str() };
        let top = join(rules, &face, act)
            .or_else(|| join(rules, &face, "none"))
            .ok_or_else(|| rules_error(format!("shared.json: rules.JOIN has no emotion for the face {face}")))?;
        let top = Mix::one(top);
        let parts = recipe(rules, &face, act)?;
        let shown: Vec<char> = text::strip(&text::without_tags(text)).to_vec();
        let t = self.t;
        let at = t + rules.ease_in;
        let stop = at + rules.emoji_hold;
        self.emotion_to(blend(rules, &top, level), at);
        let came_on = self.onset(&top, level, at)?;
        self.mood_from(&top, level, t, None)?;
        if came_on || level >= rules.accent_from {
            self.mark(parts.mark.as_deref(), level, at + 0.05, stop, rules.mark_from);
        }
        if act == "laugh" {
            for n in 0..3 {
                self.body.pulse("bounce", at + 0.35 * n as f64, &[(0.0, 0.0), (0.15, 1.0), (0.32, 0.0)]);
            }
            self.accent.pulse("eye_smile", at, &[(-0.1, 0.0), (0.15, 0.75), (1.0, 0.75), (1.3, 0.0)]);
        } else if parts.bob == Some(true) {
            self.body.pulse("bounce", at, &moves::bob(rules));
        }
        if nod {
            moves::nod_head(self, at, &moves::curve(&rules.nod), false);
        }
        if parts.head.as_deref() == Some("bow") {
            moves::bow_head(self, at);
        }
        for (name, need) in parts.effects.iter().flatten() {
            if level >= *need {
                self.effects.push(Effect { start: py_max(0.3, at - rules.lead), end: stop + rules.effect_after, name: name.clone() });
            }
        }
        let said = u32::try_from(shown.len()).map_err(|_| input("a line too long to act"))?;
        self.lines.push(Said {
            line: Line { speaker: "bot".into(), text: shown.iter().collect(), line: self.line_no, t0: t, t1: stop, chars: vec![(said, py_round(at, 3))] },
            ends: vec![stop],
        });
        self.said(stop);
        self.sentence_ends.push(stop);
        self.t = stop + 0.4;
        Ok(())
    }
}

/// acting.py: perform (1680-2102), the loop over the lines: each laid on the stage from where the one before ended.
/// `before`: what came before each line (mood::with_moods). `from`: the script's "_from".
pub(crate) fn act<'a>(rules: &'a Rules, script: &'a Script, before: &[Moods], opening: Opening) -> Result<Stage<'a>, EngineError> {
    if before.len() != script.lines.len() {
        return Err(input(format!("{} lines with what came before {} of them", script.lines.len(), before.len())));
    }
    let mut stage = Stage::new(rules, script, opening)?;
    let first_no = stage.line_no;
    for (k, (line, before)) in script.lines.iter().zip(before).enumerate() {
        line.check(rules)?;
        let line_no = u32::try_from(k).ok().and_then(|k| first_no.checked_add(k)).ok_or_else(|| input("too many lines to number"))?;
        stage.lay(line_no, line, before)?;
    }
    stage.check_keys()?;
    Ok(stage)
}

/// acting.py: perform (1570). The acting plan of one avatar of a chat: the lines of `script.me` said, the others
/// heard over the times their speaker says them.
/// Errors: a line the actor cannot read (LineIn::check, parse_line), a rate outside RATES, a side or a length that is
/// not a finite number, a plan longer or of more keys than a plan may be (performance::MAX_DURATION, MAX_KEYS).
pub fn perform(shared: &Shared, script: &Script) -> Result<Performance, EngineError> {
    let rules = &shared.rules;
    let before = with_moods(rules, &script.lines, None)?;
    let mut stage = act(rules, script, &before, Opening::default())?;
    // (a chat: as long as the other avatar's)
    let duration = py_max(finishing::rest(&mut stage)?, script.until.unwrap_or(0.0));
    finishing::finish(stage, duration, 0.0)
}

/// For each line of a script that says something: where it starts and the earliest time anything of it is laid at (a
/// key of any layer, a blink, a clip, the body's breath). A live chat's line starts that long after it arrived at the
/// least (chat::start_margin), so that nothing is laid before a line is there.
pub fn leads(shared: &Shared, script: &Script) -> Result<Vec<Lead>, EngineError> {
    let rules = &shared.rules;
    let before = with_moods(rules, &script.lines, None)?;
    Ok(act(rules, script, &before, Opening::default())?.leads)
}

/// acting.py: chat_script (2232). The script of one avatar of a chat: its own lines said, the other's heard, its eyes
/// toward the other's side while it speaks (CHAT_SIDES, CHAT_LOOK).
pub fn chat_script(shared: &Shared, chat: &ChatIn, me: &str) -> Result<Script, EngineError> {
    let rules = &shared.rules;
    let side = rules.chat_sides.get(me).ok_or_else(|| input("a chat's avatar is \"me\" or \"other\""))?;
    Ok(Script { lines: chat.lines.clone(), me: me.to_string(), rate: chat.rate, toward: Some(side * rules.chat_look), at_once: chat.at_once, until: None })
}

/// acting.py: chat_motions (2241-2244), without the motions. Both avatars' plans of a chat (me, other), as long as
/// each other.
///
/// Python plans each, then plans the shorter one again with the longer's length as its "until". A plan's length is the
/// greatest of its own ends and "until", and nothing before the passes over the whole length reads it, so here each
/// avatar's lines are laid once and both are finished at the greater of the two lengths: the same plans.
pub fn perform_chat(shared: &Shared, chat: &ChatIn) -> Result<(Performance, Performance), EngineError> {
    let rules = &shared.rules;
    let before = with_moods(rules, &chat.lines, None)?;
    let (mine, others) = (chat_script(shared, chat, "me")?, chat_script(shared, chat, "other")?);
    let (mut me, mut other) = (act(rules, &mine, &before, Opening::default())?, act(rules, &others, &before, Opening::default())?);
    let until = py_max(finishing::rest(&mut me)?, finishing::rest(&mut other)?);
    Ok((finishing::finish(me, until, 0.0)?, finishing::finish(other, until, 0.0)?))
}

/// acting.py: perform with "_from" and "_timing" (what speak_span asks it for): the script's lines as they are said
/// from `from` = (the time the first one starts at, its number), without the passes after the lines. `before`: what
/// came before each line (mood::with_moods of the chat the lines are of: a line timed alone carries its own).
pub fn timing(shared: &Shared, script: &Script, before: &[Moods], from: (f64, u32)) -> Result<Vec<Said>, EngineError> {
    Ok(act(&shared.rules, script, before, Opening { from: Some(from), ..Opening::default() })?.lines)
}
