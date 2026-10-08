//! Lines that come with the time they arrived at (a live chat: chat.rs). Python has no such thing: its script is
//! whole before it is acted. The rules here keep one property: **what a plan laid before a line arrived stays as it
//! was**, so a plan made again with the new line is the same plan up to the moment the line arrived, and the avatar
//! playing can go on in the new plan without a jump. Where Python lets a later line change what comes before it,
//! the arriving line gives way instead. A line without an arrival time follows the one before as in Python, and a
//! script with none is Python's to the last key.
//!
//! - a line starts at `max(where the one before ended, its arrival + Live::margin)`: the margin is as long as the
//!   earliest thing a line lays before its own start (`Stage::leads` measures it)
//! - if that leaves a gap long enough to come to rest (`Live::gap`), the rest a script ends on is laid in it, as
//!   the plan before the line had it; else the line is joined, and what the plan before had decided by its rest (how
//!   the last face settles, how the eyes dart toward it) is kept (`Stage::rest_before`, `Stage::rests_unlaid`)
//! - an effect that has begun to end when a line arrives is not taken up again by it (`Stage::joins`)
//! - blinks are placed arrival by arrival (finishing.rs): `Stage::groups` says which lists' parts each arrival laid
use super::{check_time, MoodFrom, Stage};
use crate::feeling::{behavior, Mix};
use crate::performance::Effect;
use crate::pynum::py_max;
use crate::rules::Rules;
use crate::EngineError;

/// The two times of the live rules (chat.rs sets them from the rules' own times).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Live {
    /// s after its arrival a line starts at the earliest: nothing of it is laid before it arrived
    pub margin: f64,
    /// s between the end of a line and the start of the next from which the face comes to rest in between
    pub gap: f64,
}

/// How a stage opens when it is not a script's first moment (Python's "_from") or goes on from a chat folded away.
#[derive(Debug, Clone, Default)]
pub(crate) struct Opening {
    /// (the time the first line starts at, its number)
    pub from: Option<(f64, u32)>,
    /// the seed of the eyes' rhythm (else: of the first line's text)
    pub seed: Option<u64>,
    pub live: Option<Live>,
    /// the last feeling worn and its level, and the feeling last heard, before the stage's first line
    pub feeling: (Option<String>, f64),
    pub heard: Option<String>,
    /// gestures and marks (start s, name) of before the stage's 0
    pub past_gestures: Vec<(f64, String)>,
    pub past_marks: Vec<(f64, String)>,
}

/// Where the part of each list laid by an arrival's lines begins (onsets, gaze shifts, sentence ends, effects).
#[derive(Debug, Clone, Copy)]
pub(crate) struct Group {
    /// the arrival time (the first group: before all time)
    pub known: f64,
    pub onsets: usize,
    pub shifts: usize,
    pub ends: usize,
    pub effects: usize,
}

/// A line laid: where it starts, and the earliest time anything of it is laid at (a key, a blink, a clip).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Lead {
    pub line: u32,
    pub start: f64,
    pub earliest: f64,
}

/// acting.py: perform (1602). s a script's first line starts at: room for the face to come in from rest.
pub(crate) fn opening_time(rules: &Rules) -> f64 {
    rules.start_rest + (rules.lead + rules.ease_in + 0.1)
}

/// Where the lists were before a line was laid (to find what the line laid).
pub(super) struct Mark {
    lines: usize,
    targets: usize,
    moods: usize,
    onsets: usize,
    shifts: usize,
    gestures: usize,
    marks: usize,
    effects: usize,
    covered: usize,
}

impl Stage<'_> {
    fn layers_mut(&mut self) -> [&mut crate::curves::Curves; 9] {
        [&mut self.emo, &mut self.accent, &mut self.gaze, &mut self.look, &mut self.blinks, &mut self.mouth, &mut self.head, &mut self.sacc, &mut self.body]
    }

    /// s the line being laid starts at: where the one before ended, or a margin after it arrived if that is later.
    pub(super) fn start_of(&self) -> f64 {
        match (self.live, self.arrived) {
            (Some(live), Some(at)) => py_max(self.t, at + live.margin),
            _ => self.t,
        }
    }

    /// acting.py: perform (2112), `rest_at`: when the face is back at rest if the script ends here: after the last
    /// line, and once a gesture's or an effect's parts are off the face.
    pub(super) fn rest_time(&self) -> f64 {
        let rules = self.rules;
        // (an effect that hides parts covers them from on + 0.5 to off - 0.3: finishing::rest lays that)
        let hidden = self.effects.iter().filter(|e| rules.effect_hides.contains(&e.name)).map(|e| e.end - rules.effect_ease / 2.0 - 0.3 + rules.ease_in);
        [self.t + 0.3].into_iter()
            .chain(self.covered.iter().map(|(_, b)| b + rules.ease_in))
            .chain(hidden)
            .chain(self.effects.iter().map(|e| e.end))
            .reduce(py_max).unwrap_or(self.t + 0.3)
    }

    /// A line is about to be laid (it says something): where it starts. A line that arrived at a time starts no
    /// earlier than its margin after; the rest the plan had before it is laid if there is room for it, else kept in
    /// mind; and what the line lays from here on is its arrival's. -> where the lists stand, for `laid`.
    pub(super) fn begin_line(&mut self) -> Result<Mark, EngineError> {
        if let (Some(live), Some(at)) = (self.live, self.arrived) {
            if at < self.known {
                return Err(EngineError::Input("a line arrived before the one before it".into()));
            }
            let start = self.start_of();
            check_time("a line starts", start)?;
            let rest_at = self.rest_time();
            if start - self.t > live.gap && rest_at < start - self.rules.lead {
                // the face comes to rest in between, as the plan before this line ended (acting.py 2113-2114)
                self.emotion_to(Vec::new(), rest_at);
                self.mood_from(&Mix::default(), 0.0, rest_at, None)?;
            } else {
                // joined: the plan before had its rest at rest_at, and decided by it what it had already laid
                self.rest_before.get_or_insert(rest_at);
                let rest = behavior(self.rules, &Mix::default(), 0.0, None)?;
                self.rests_unlaid.push(MoodFrom { from: py_max(rest_at, 0.0), mood: rest, known: self.known, until: at });
            }
            self.groups.push(Group { known: at, onsets: self.onsets.len(), shifts: self.gaze_shifts.len(), ends: self.sentence_ends.len(), effects: self.effects.len() });
            self.known = at;
            self.t = start;
        }
        self.layers_mut().into_iter().for_each(|layer| layer.mark_low());
        Ok(Mark {
            lines: self.lines.len(),
            targets: self.targets.len(),
            moods: self.moods.len(),
            onsets: self.onsets.len(),
            shifts: self.gaze_shifts.len(),
            gestures: self.gestures.len(),
            marks: self.marks.len(),
            effects: self.effects.len(),
            covered: self.covered.len(),
        })
    }

    /// The line begun at `mark` is laid: where it starts and the earliest thing it laid are noted (`leads`).
    pub(super) fn laid(&mut self, mark: Mark) {
        let Some(said) = self.lines.get(mark.lines) else { return };
        let (line, start, ease_in) = (said.line.line, said.line.t0, self.rules.ease_in);
        let lows: Vec<f64> = self.layers_mut().into_iter().map(|layer| layer.low()).collect();
        let earliest = lows.into_iter()
            .chain(self.targets.iter().skip(mark.targets).map(|target| target.at - ease_in))
            .chain(self.moods.iter().skip(mark.moods).map(|mood| mood.from))
            .chain(self.onsets.iter().skip(mark.onsets).copied())
            .chain(self.gaze_shifts.iter().skip(mark.shifts).copied())
            .chain(self.gestures.iter().skip(mark.gestures).map(|gesture| gesture.start))
            .chain(self.marks.iter().skip(mark.marks).map(|(at, _)| *at))
            .chain(self.effects.iter().skip(mark.effects).map(|effect| effect.start))
            // (no blink from 0.3 s before a gesture's parts cover the face: finishing)
            .chain(self.covered.iter().skip(mark.covered).map(|(from, _)| from - 0.3))
            .fold(f64::INFINITY, f64::min);
        self.leads.push(Lead { line, start, earliest });
    }

    /// May the line being laid take up an effect that is on (acting.py 1908: the same effect within EFFECT_JOIN)?
    /// A line that arrived when the effect had begun to end (its fading, or the blinks kept off it till then) starts
    /// a new one: the end that was laid stays.
    pub(super) fn joins(&self, effect: &Effect) -> bool {
        let rules = self.rules;
        let ending = rules.effect_ease.max(rules.effect_ease / 2.0 + 0.3);
        self.arrived.is_none_or(|at| at <= effect.end - ending)
    }
}
