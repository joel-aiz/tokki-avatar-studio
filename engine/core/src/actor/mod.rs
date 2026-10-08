//! The actor (pipeline/acting.py `perform`): a script's lines made one avatar's acting plan: the face, the eyes, the
//! head, the mouth and the body over time, for the lines the avatar says. Each function names the Python one it is a
//! port of, statement by statement, in Python's order of arithmetic and of random draws: the plan is Python's key for
//! key (tests/planner_plans.rs).
//!
//! - this file: the script, the stage (perform's own variables and inner functions: emotion_to, mood_from, gesture,
//!   onset, mark, glance), the loop over the lines, a line of emoji alone
//! - speaking.rs: a line the avatar says, sentence by sentence
//! - moves.rs: what the head and the face do on a tag, a question, a "메롱" (wink, raspberry, direct, ask, micro...)
//! - finishing.rs: once the lines are laid: back to rest, the length, the feelings' curves, the blinks, the eyes' darts
//!
//! Not ported, and an error when asked for: a line the avatar hears (the listening branch, acting.py 1684-1735: the
//! next step; `listening` below is its place), a voice (647-752 and its branches), a streamed answer ("stream": cps),
//! a script without "me".
mod finishing;
mod moves;
mod speaking;

use crate::curves::Curves;
use crate::feeling::{behavior, blend, close, emoji_feeling, join, parse_line, recipe, LineIn, Mix};
use crate::mood::{with_moods, Moods};
use crate::performance::{check_duration, Clip, Effect, Line, Performance};
use crate::pynum::{py_max, py_round};
use crate::pyrandom::{seed_of, PyRandom};
use crate::rules::{Behavior, Rules};
use crate::text;
use crate::{EngineError, Shared};
use serde::Deserialize;

/// The start of a face channel that is a feeling's expression (face_channels.EXPR).
pub(crate) const EXPR: &str = "expr:";

fn input(message: impl Into<String>) -> EngineError {
    EngineError::Input(message.into())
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
    /// syllables a second the avatars speak at; None (or 0): the rules' pace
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
    /// (time, emotion pose): laid out as curves once all times are known
    pub targets: Vec<(f64, Pose)>,
    /// (from time, Behavior): how the eyes and the head move then
    pub moods: Vec<(f64, Behavior)>,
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
    /// the feeling of the last line heard (MASKED)
    pub heard: Option<String>,
    pub line_no: u32,
    /// the line's own random numbers
    pub rng: PyRandom,
    /// s the avatar's last words so far end at (the greatest end of acting.py's `beats` of the speaker "bot")
    pub said_until: Option<f64>,
    /// s a syllable
    pub syllable: f64,
}

impl<'a> Stage<'a> {
    /// acting.py: perform (1575-1615): the layers at rest and nothing laid yet. `from`: (the time the first line
    /// starts at, its number), the script's "_from".
    fn new(rules: &'a Rules, script: &Script, from: Option<(f64, u32)>) -> Result<Stage<'a>, EngineError> {
        for (what, value) in [("rate", script.rate), ("toward", script.toward), ("until", script.until), ("start", from.map(|(t, _)| t))] {
            if value.is_some_and(|v| !v.is_finite()) {
                return Err(input(format!("the script's {what} is not a finite number")));
            }
        }
        if script.rate.is_some_and(|rate| rate < 0.0) {
            return Err(input("the script's rate is below 0"));
        }
        let rest = rules.behaviors.get("neutral").ok_or_else(|| rules_error("shared.json: rules.BEHAVIORS has no neutral"))?;
        let mut body = Curves::default();
        for (ch, v) in [("breath", rest.breath), ("breath_depth", rest.breath_depth), ("lean", 0.0)] {
            body.add(ch, 0.0, v);
        }
        // syllables a second the character speaks at (a chat's pace); else SYLLABLE's
        let syllable = match script.rate {
            Some(rate) if rate != 0.0 => 1.0 / rate,
            _ => rules.syllable,
        };
        // (a chat opens by speaking: room for the face to come in from rest, and for the take too)
        let (t, first_no) = from.unwrap_or((rules.start_rest + (rules.lead + rules.ease_in + 0.1), 0));
        let first_text = script.lines.first().map_or("", |line| line.text.as_str());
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
            moods: vec![(0.0, rest.clone())],
            gaze_shifts: Vec::new(),
            onsets: Vec::new(),
            sentence_ends: Vec::new(),
            feeling: (None, 0.0),
            marked: None,
            gestured: None,
            covered: Vec::new(),
            effects: Vec::new(),
            heard: None,
            line_no: first_no,
            rng: PyRandom::new(seed_of(first_text)),
            said_until: None,
            syllable,
        })
    }

    /// acting.py: emotion_to (1617).
    pub fn emotion_to(&mut self, pose: Pose, at: f64) {
        self.targets.push((py_max(at, 0.0), pose));
    }

    /// acting.py: mood_from (1620). How the eyes and the head move from `at` on; the body eases into the feeling as
    /// the face does.
    pub fn mood_from(&mut self, mix: &Mix, intensity: f64, at: f64, under: Option<(&Mix, f64)>) -> Result<Behavior, EngineError> {
        let was = self.moods.last().map(|(_, mood)| mood.clone()).ok_or_else(|| input("no mood to come from"))?;
        let now = behavior(self.rules, mix, intensity, under)?;
        self.moods.push((py_max(at, 0.0), now.clone()));
        for (ch, before, after) in [("breath", was.breath, now.breath), ("breath_depth", was.breath_depth, now.breath_depth), ("lean", was.lean, now.lean)] {
            self.body.add(ch, py_max(at, 0.0), before);
            self.body.add(ch, py_max(at, 0.0) + self.rules.ease_in + 0.3, after);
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
        self.gestures.push(Clip { start: py_max(at, 0.0), name: name.to_string(), size });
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
            self.covered.push((py_max(at, 0.0) + on - 0.1, py_max(at, 0.0) + off + 0.1));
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
            self.head.pulse("head_nod", at - rules.ease_in, &[(0.0, 0.0), (rules.ease_in * 0.6, 0.12), (rules.ease_in + 0.3, 0.0)]);
        }
        self.feeling.0 = Some(top.to_string());
        Ok(new)
    }

    /// acting.py: mark (1663). A recipe's comic mark shows as the feeling comes on strongly (`need`: MARK_FROM, or
    /// on the word that says it: MARK_POINT_FROM), once a line, as its motion shows it (a sigh once the words are
    /// said: `after`).
    pub fn mark(&mut self, name: Option<&str>, intensity: f64, at: f64, after: f64, need: f64) {
        let Some(name) = name.filter(|name| !name.is_empty()) else { return };
        if intensity < need || self.marked == Some(self.line_no) || self.marks.iter().any(|(was, n)| n == name && at - was < self.rules.mark_rest) {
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
            None => [size, 0.1 * self.rng.choice(&[-1.0, 1.0])],
        };
        for (ch, v) in [("gaze_x", x * side), ("gaze_y", y)] {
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
            self.head.pulse("head_nod", at, &moves::curve(&rules.nod));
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
fn act<'a>(rules: &'a Rules, script: &Script, before: &[Moods], from: Option<(f64, u32)>) -> Result<Stage<'a>, EngineError> {
    if before.len() != script.lines.len() {
        return Err(input(format!("{} lines with what came before {} of them", script.lines.len(), before.len())));
    }
    let mut stage = Stage::new(rules, script, from)?;
    let first_no = stage.line_no;
    for (k, (line, before)) in script.lines.iter().zip(before).enumerate() {
        // (a time no plan can have: refused before more is laid from it)
        check_duration(stage.t)?;
        line.check(rules)?;
        let line_no = u32::try_from(k).ok().and_then(|k| first_no.checked_add(k)).ok_or_else(|| input("too many lines to number"))?;
        stage.line_no = line_no;
        let speaker = if line.who == script.me { "bot" } else { "user" };
        stage.rng = PyRandom::new(seed_of(&format!("{line_no}:{speaker}:{}", line.text)));
        if speaker != "bot" {
            listening(&mut stage, line, before)?;
            continue;
        }
        let sentences = parse_line(rules, &line.text, line.emotion.as_ref(), line.intensity, line.beats.as_deref(), line.hidden.as_ref())?;
        if sentences.is_empty() {
            let text = text::chars(&line.text);
            if let Some(felt) = emoji_feeling(rules, &text)? {
                stage.emoji_line(&text, felt)?;
            }
            continue;
        }
        speaking::speak(&mut stage, line, before, sentences, script.at_once)?;
    }
    Ok(stage)
}

/// The place of acting.py: perform (1684-1735), a line the avatar hears: eyes on the speaker, a soft attentive look,
/// nods at the phrase ends, over the times the other avatar says the line. Not ported yet: such a line is an error.
fn listening(_stage: &mut Stage, _line: &LineIn, _before: &Moods) -> Result<(), EngineError> {
    Err(input("a line the avatar does not say: listening is not planned yet"))
}

/// acting.py: perform (1570). The acting plan of one avatar of a chat: every line of the script is one it says.
/// Errors: a line it does not say (not ported yet), a line the actor cannot read (LineIn::check, parse_line), a rate,
/// a side or a length that is not a finite number, a plan longer than a plan may be (performance::MAX_DURATION).
pub fn perform(shared: &Shared, script: &Script) -> Result<Performance, EngineError> {
    let rules = &shared.rules;
    let before = with_moods(rules, &script.lines, None)?;
    let stage = act(rules, script, &before, None)?;
    finishing::finish(stage, script)
}

/// acting.py: perform with "_from" and "_timing" (what speak_span asks it for): the script's lines as they are said
/// from `from` = (the time the first one starts at, its number), without the passes after the lines. `before`: what
/// came before each line (mood::with_moods of the chat the lines are of: a line timed alone carries its own).
pub fn timing(shared: &Shared, script: &Script, before: &[Moods], from: (f64, u32)) -> Result<Vec<Said>, EngineError> {
    Ok(act(&shared.rules, script, before, Some(from))?.lines)
}
