//! A line that says nothing (pipeline/acting.py: perform, the branches of a line {"wait"} and {"direct"}, and
//! look_and_move): a wait, in which every avatar does an idle preset now and then, and a direction, which its avatar
//! acts (a feeling worn a while, where to look, the head's moves) while the other waits.
use super::moves::{bow_head, curve, nod_head, shake_head};
use super::{rules_error, Said, Stage};
use crate::direction::{clean_wait, direction_gesture, direction_span, idle_picks, span_held, Direction, IdleDraw, Span};
use crate::feeling::{blend, recipe, Mix};
use crate::performance::{Effect, Line};
use crate::pynum::py_max;
use crate::rules::Rules;
use crate::EngineError;

/// s after its start the face of a direction's gesture is off, when the gesture's effects take the place of face
/// parts (GESTURE_HIDES: the dizzy spirals): direction_span holds the face till then.
pub(crate) fn hides_until(rules: &Rules, direct: &Direction) -> Result<Option<f64>, EngineError> {
    let Some((name, _)) = direction_gesture(rules, direct)? else { return Ok(None) };
    if rules.gesture_hides.get(&name).is_none() {
        return Ok(None);
    }
    let info = rules.gesture_info.get(&name).ok_or_else(|| rules_error(format!("shared.json: rules.gestureInfo has no {name}")))?;
    let [_, off] = info.face_span.ok_or_else(|| rules_error(format!("shared.json: rules.gestureInfo.{name} has no faceSpan")))?;
    Ok(Some(off / rules.fps as f64))
}

/// acting.py: look_and_move (1680). A direction's head and eyes from `start`: the actor's own nod, shake and bow or a
/// tilt held; the eyes from place to place, never in a frame (DIRECT_SHIFT), then ahead again.
pub(super) fn look_and_move(stage: &mut Stage, given: &Direction, span: &Span, start: f64) {
    look_and_move_until(stage, given, span, start, None);
}

/// s the eyes stay where they were cut off before they go back ahead: the cut's plateau, so the move before it keeps
/// its shape (the curves' slope at a key hangs on the keys beside it).
const CUT_STAY: f64 = 0.02;

/// The keys of a pulse of places stayed on (look_and_move's: each move ends on a stay, and the slope at every key is
/// 0) cut off at `at`: the same up to `at`, then back to 0 over `shift`. Cut while the eyes stay on a place, they go
/// back from `at`; cut while they move to one, they get there first. Cut while they are going back ahead already,
/// nothing changes.
fn cut_keys(keys: &[(f64, f64)], at: f64, shift: f64) -> Vec<(f64, f64)> {
    let Some(j) = keys.iter().rposition(|(t, _)| *t <= at) else {
        // (before it began: nothing of it)
        return Vec::new();
    };
    if j + 1 >= keys.len() - 1 {
        return keys.to_vec();
    }
    let (t0, v0) = keys[j];
    let (t1, v1) = keys[j + 1];
    let (from, v, upto) = if v0 == v1 { (at.max(t0), v0, j) } else { (t1, v1, j + 1) };
    let mut out = keys[..=upto].to_vec();
    if v != 0.0 {
        out.extend([(from, v), (from + CUT_STAY, v), (from + CUT_STAY + shift, 0.0)]);
    }
    out
}

/// look_and_move cut off at `cut` (a live chat: a line arrived while it was being done): its head's moves begun by
/// then are made whole, its eyes go back ahead from where they are (cut_keys), and what it laid before then is as it
/// was.
pub(super) fn look_and_move_until(stage: &mut Stage, given: &Direction, span: &Span, start: f64, cut: Option<f64>) {
    let rules = stage.rules;
    let begun = |at: f64| cut.is_none_or(|cut| at < cut);
    for m in span.head.iter().filter(|m| begun(m.at)) {
        match m.kind.as_str() {
            "nod" => nod_head(stage, m.at, &curve(&rules.nod), false),
            "shake" => shake_head(stage, m.at),
            "bow" => bow_head(stage, m.at),
            _ => {
                let tilt = rules.direct_tilt * m.side;
                let length = rules.direct_head_lengths.get("tilt").copied().unwrap_or(0.0);
                stage.head.pulse("head_tilt", m.at, &[(0.0, 0.0), (0.35, tilt), (0.35 + rules.direct_tilt_hold, tilt), (length, 0.0)]);
            }
        }
    }
    let Some(last) = span.stops.last().map(|stop| stop.leave) else { return };
    for (i, ch) in ["gaze_x", "gaze_y"].into_iter().enumerate() {
        let mut keys = vec![(start, 0.0)];
        for stay in &span.stops {
            let v = if i == 0 { stay.x } else { stay.y };
            keys.extend([(stay.arrive, v), (stay.leave, v)]);
        }
        keys.push((last + rules.direct_shift, 0.0));
        let keys = match cut {
            Some(cut) => cut_keys(&keys, cut, rules.direct_shift),
            None => keys,
        };
        if !keys.is_empty() {
            stage.look.pulse(ch, 0.0, &keys);
        }
    }
    if given.gaze.as_ref().is_some_and(|gaze| gaze.natural) {
        // a blink goes with a far move, the last one back ahead too
        let mut path = vec![(0.0, 0.0, start)];
        path.extend(span.stops.iter().map(|stop| (stop.x, stop.y, stop.leave)));
        path.push((0.0, 0.0, 0.0));
        for pair in path.windows(2) {
            let (a, b) = (pair[0], pair[1]);
            // (cut off: the blinks of the moves made by then)
            if (b.0 - a.0).hypot(b.1 - a.1) >= rules.direct_blink_from && begun(a.2 + 0.1) {
                stage.gaze_shifts.push(a.2 + 0.1);
            }
        }
    }
}

/// What a live stage goes on doing after its last line, till the next line arrives or the plan ends: waiting, with
/// its idle presets now and then, or a direction held till it is released.
#[derive(Debug, Clone)]
pub(crate) enum Trailing {
    /// waiting since `from` (s), its idle picks drawn from `draw` on
    Wait { from: f64, draw: IdleDraw },
    /// a direction of its own held from `start` till it is released (eyes and head only)
    Open { direct: Direction, start: f64, label: String },
}

impl Trailing {
    /// The same, its times `by` s later (a chat folded: the plans' 0 moved).
    pub fn shifted(&self, by: f64) -> Trailing {
        match self {
            Trailing::Wait { from, draw } => Trailing::Wait { from: from + by, draw: draw.shifted(by) },
            Trailing::Open { direct, start, label } => Trailing::Open { direct: direct.clone(), start: start + by, label: label.clone() },
        }
    }

    /// The same as it stands at `t` (s): a wait's picks over by then are passed (a fold there carries the rest, so
    /// the plans after it need not draw them again). None for a wait whose next pick is more than `within` s before
    /// `t` (a chat nobody asked about for hours): it is not drawn all the way, the avatar waits anew from the fold.
    pub fn settled(&self, rules: &Rules, t: f64, toward: Option<f64>, within: f64) -> Result<Option<Trailing>, EngineError> {
        Ok(match self {
            Trailing::Wait { draw, .. } if t - draw.next_at() > within => None,
            Trailing::Wait { from, draw } => Some(Trailing::Wait { from: *from, draw: draw.at(rules, t, toward, &|d| hides_until(rules, d))? }),
            open => Some(open.clone()),
        })
    }

    /// s it began (the waiting, the direction).
    pub fn since(&self) -> f64 {
        match self {
            Trailing::Wait { from, .. } => *from,
            Trailing::Open { start, .. } => *start,
        }
    }

    /// Is it a direction held till it is released?
    pub fn holds(&self) -> bool {
        matches!(self, Trailing::Open { .. })
    }
}

/// What the stage went on doing after its last line is laid up to `until` (s): to the plan's end (`cut` false: an
/// idle pick is taken if it is over IDLE_END s before then, as in a script's wait), or to the moment a line arrived
/// (`cut` true: a pick begun by then is cut off there, a direction held is let go there). Nothing it lays before
/// `until` hangs on which: a plan made again with a line arrived at `until` is the plan before it up to then.
pub(crate) fn close_trailing(stage: &mut Stage, until: f64, cut: bool) -> Result<(), EngineError> {
    let rules = stage.rules;
    let toward = stage.toward;
    match stage.trailing.take() {
        None => {}
        Some(Trailing::Wait { from, draw }) => {
            let picks = draw.picks(rules, toward, &|d| hides_until(rules, d),
                                   &mut |start, span| if cut { start < until } else { span.end <= until - rules.idle_end })?;
            // (a wait carried over a fold began before the plan's 0: what was over by then is not laid again)
            for pick in picks.iter().filter(|pick| pick.span.end > 0.0) {
                let cut_at = (cut && pick.span.end > until).then_some(until);
                look_and_move_until(stage, &pick.direct, &pick.span, pick.start, cut_at);
            }
            if until > from {
                stage.waits.push((from, until));
            }
        }
        Some(Trailing::Open { direct, start, label }) => {
            // (held past the cut: up to it the eyes are where any longer hold has them)
            let held_to = if cut { until + rules.direct_hold_range[1] } else { until };
            let span = span_held(rules, &direct, start, &label, toward, None, Some(held_to.max(start)));
            look_and_move_until(stage, &direct, &span, start, cut.then_some(until));
        }
    }
    Ok(())
}

/// A live stage's line has arrived at `at` and is about to be laid (live.rs: begin_line): what it went on doing
/// since its last line is cut off there.
pub(super) fn arrive(stage: &mut Stage, at: f64) -> Result<(), EngineError> {
    close_trailing(stage, at, true)
}

/// After a live line is laid: the avatar waits from `from` (s) on.
pub(super) fn wait_from(stage: &mut Stage, from: f64) {
    let after = stage.line_no.to_string();
    wait_after(stage, from, &after);
}

/// The avatar waits from `from` (s) on, after the line `after` (its number, or "start"): its picks its own (the chat's
/// idle seed, that line, which avatar), so a fold or a plan made again does not change them.
pub(super) fn wait_after(stage: &mut Stage, from: f64, after: &str) {
    let (who, seed) = (stage.me, stage.idle_seed);
    let draw = IdleDraw::new(stage.rules, &format!("{seed}:{after}:wait:{who}"), &format!("{seed}.{after}.{who}"), from);
    stage.trailing = Some(Trailing::Wait { from, draw });
}

/// The avatar is told to let go of a direction it holds (`own`: its own), as a line arriving at `at` would.
pub(super) fn release(stage: &mut Stage, own: bool) -> Result<(), EngineError> {
    let Some(at) = stage.arrived else { return Ok(()) };
    if !own || !matches!(stage.trailing, Some(Trailing::Open { .. })) {
        return Ok(());
    }
    close_trailing(stage, at, true)?;
    wait_from(stage, at + stage.rules.direct_shift + CUT_STAY);
    Ok(())
}

/// acting.py: perform (1992-2006). No message for a while (`seconds`): every avatar waits, at rest, and does by itself
/// now and then one of the idle presets (idle_picks: its own, so two avatars are not seen to move as one); it blinks
/// more often meanwhile (finishing). The line after starts when the waiting is over.
pub(super) fn wait(stage: &mut Stage, seconds: f64) -> Result<(), EngineError> {
    let rules = stage.rules;
    let t = stage.t;
    let until = t + clean_wait(rules, seconds)?;
    stage.emotion_to(Vec::new(), t + rules.ease_in);
    stage.feeling = (None, 0.0);
    let (who, line_no, toward) = (stage.me, stage.line_no, stage.toward);
    let picks = idle_picks(rules, &format!("{line_no}:wait:{who}"), &format!("{line_no}.{who}"), t, toward, &|d| hides_until(rules, d),
                           &mut |_, span| span.end <= until - rules.idle_end)?;
    for pick in &picks {
        look_and_move(stage, &pick.direct, &pick.span, pick.start);
    }
    stage.waits.push((t, until));
    stage.lines.push(Said { line: Line { speaker: "bot".into(), text: String::new(), line: line_no, t0: t, t1: until, chars: Vec::new() }, ends: Vec::new() });
    stage.t = until;
    Ok(())
}

/// acting.py: perform (2007-2042). A direction: no words. Its avatar (`own`) wears the feeling a while, with what the
/// feeling does besides its face (or the parts named instead), and looks where it is told; the other waits. The times
/// are direction_span's, so both avatars of a chat go on from the same moment.
pub(super) fn direct(stage: &mut Stage, written: &serde_json::Value, own: bool) -> Result<(), EngineError> {
    let rules = stage.rules;
    let given = Direction::clean(rules, written)?;
    let line_no = stage.line_no;
    // live: a direction that arrived at a time starts a little after it (Live::direct_margin), what its avatar was
    // doing cut off there; one held till it is released (eyes and head alone) lasts till the next line arrives
    let live = stage.arrived.is_some();
    let open = live && given.open && given.feel.is_none();
    let mark = if live && own {
        stage.directing = true;
        let mark = stage.begin_line();
        stage.directing = false;
        Some(mark?)
    } else {
        if live {
            // (the other's: its times as its avatar has them; this one goes on waiting)
            stage.directing = true;
            stage.t = stage.start_of();
            stage.directing = false;
        }
        None
    };
    let t = stage.t;
    let span = direction_span(rules, &given, t, &line_no.to_string(), stage.toward, hides_until(rules, &given)?);
    if open {
        if own {
            // (from the rest face, as a look alone)
            stage.emotion_to(Vec::new(), t + rules.ease_in);
            stage.feeling = (None, 0.0);
        }
        let speaker = if own { "bot" } else { "user" };
        stage.lines.push(Said { line: Line { speaker: speaker.into(), text: String::new(), line: line_no, t0: t, t1: t, chars: Vec::new() }, ends: Vec::new() });
        if let Some(mark) = mark {
            stage.laid(mark);
            stage.trailing = Some(Trailing::Open { direct: given, start: t, label: line_no.to_string() });
        }
        return Ok(());
    }
    if own {
        if let Some((top, level)) = &given.feel {
            let level = *level;
            let split = rules.split.get(top).ok_or_else(|| rules_error(format!("shared.json: rules.SPLIT has no {top}")))?;
            let parts = recipe(rules, &split.face, &split.act)?;
            let over = &given.parts;
            let (at, stop) = (span.on.unwrap_or(t), span.stop);
            let mix = Mix::one(top);
            stage.emotion_to(blend(rules, &mix, level), at);
            stage.onset(&mix, level, at)?;
            // (one named is shown whatever the level)
            let name = over.mark.clone().or(parts.mark.clone());
            if let Some(name) = name.filter(|name| name != "none") {
                stage.mark(Some(&name), level, at + 0.05, stop, if over.mark.is_some() { 0.0 } else { rules.mark_from });
            }
            // (its own gesture: not the same again for a while, as a sentence's; one named: as asked)
            if let Some((gesture, size)) = direction_gesture(rules, &given)? {
                let made = stage.gestures.iter().map(|g| (g.start, g.name.as_str())).chain(stage.past_gestures.iter().map(|(at, name)| (*at, name.as_str())));
                let rested = !made.into_iter().any(|(was, name)| name == gesture && at - was < rules.gesture_rest);
                if over.gesture.is_some() || rested {
                    stage.gesture(&gesture, at - rules.gesture_lead, size)?;
                }
            }
            let shown: Vec<String> = match &over.effects {
                Some(effects) => effects.clone(),
                None => parts.effects.iter().flatten().filter(|(_, need)| level >= *need).map(|(name, _)| name.clone()).collect(),
            };
            for name in shown {
                stage.effects.push(Effect { start: py_max(0.3, at - rules.lead), end: stop + rules.effect_after, name });
            }
            // ...and back to the rest face: what comes next comes on anew
            stage.emotion_to(Vec::new(), span.end);
            stage.feeling = (None, 0.0);
            stage.said(stop);
        } else {
            // a look alone: from the rest face, the face of the line before going as the eyes go
            stage.emotion_to(Vec::new(), t + rules.ease_in);
            stage.feeling = (None, 0.0);
        }
        look_and_move(stage, &given, &span, t);
    }
    let speaker = if own { "bot" } else { "user" };
    stage.lines.push(Said { line: Line { speaker: speaker.into(), text: String::new(), line: line_no, t0: t, t1: span.end, chars: Vec::new() }, ends: Vec::new() });
    // (after the rest it went back to: a face laid sooner lay before that rest and was wiped)
    stage.t = span.next;
    if let Some(mark) = mark {
        stage.laid(mark);
        wait_from(stage, span.end);
    }
    Ok(())
}
