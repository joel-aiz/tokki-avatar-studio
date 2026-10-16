//! A line the avatar hears (pipeline/acting.py: perform, 1684-1735): eyes on the speaker, a soft attentive look that
//! mirrors a little of what is said, a nod as each sentence ends, over the times the other avatar says the line. Those
//! times are the speaker's own: the line is laid alone, as its speaker lays it, from the listener's time (speak_span).
use super::{input, moves, Said, Stage};
use crate::feeling::{blend, parse_line, EmotionIn, LineIn, Mix};
use crate::mood::{heard_as, mood_worn, Moods};
use crate::performance::Line;
use crate::pyrandom::seed_of;
use crate::rules::Rules;
use crate::text;
use crate::EngineError;

/// acting.py: speak_span (2224). The times of a chat line as its speaker says it from t (a Performance.lines entry: t0,
/// t1, ends, chars), or None if it says nothing. They hang only on where it starts, its number and the line itself
/// (with what came before it: `before`), so the listening avatar times it as the speaking one does.
/// `syllable`: s a syllable at the chat's rate; `at_once`: the chat's messages are shown whole.
pub(super) fn speak_span(rules: &Rules, line: &LineIn, before: &Moods, t: f64, line_no: u32, syllable: f64, at_once: bool) -> Result<Option<Said>, EngineError> {
    // (Python: perform of the one line, its speaker the script's "me", from (t, line_no), the lines alone returned)
    if text::strip(&text::chars(&line.text)).is_empty() {
        // (no text: nothing is said, as that perform finds; found here without setting its stage)
        return Ok(None);
    }
    let mut alone = Stage::bare(rules, &line.who, syllable, at_once, t, line_no, seed_of(&line.text))?;
    alone.lay(line_no, line, before)?;
    Ok(alone.lines.into_iter().next())
}

/// acting.py: perform (1684-1735). A line heard, from the stage's time on (a line that arrived at a time: from where it
/// starts, live.rs). A line that says nothing is not heard: nothing is laid and the time stays.
pub(super) fn listen(stage: &mut Stage, line: &LineIn, before: &Moods) -> Result<(), EngineError> {
    let rules = stage.rules;
    // in a chat, over the times the other avatar says the line (its own acting times them the same)
    let Some(span) = speak_span(rules, line, before, stage.start_of(), stage.line_no, stage.syllable, stage.at_once)? else { return Ok(()) };
    let mark = stage.begin_line()?;
    let mut t = stage.t;
    let sentences = parse_line(rules, &line.text, line.emotion.as_ref(), line.intensity, line.beats.as_deref(), None)?;
    let start = span.line.t0;
    let mut listen = Mix::one("calm");
    if let Some(last) = sentences.last() {
        let (mix, level) = (&last.emotion, last.intensity);
        // what the character heard: a glad "괜찮아" may not hide it
        stage.heard = Some(mix.top()?.to_string());
        // the listener mirrors the speaker a little (sad news -> a worried face; LISTEN_AS)
        listen = heard_as(rules, mix);
        stage.emotion_to(blend(rules, &listen, 0.45 * level + 0.1), t + 0.3);
        stage.onset(&listen, 0.45 * level + 0.1, t + 0.3)?;
    }
    // (the mood the listener was in before the line, under how it listens)
    let own = before.moods.iter().find(|(who, _)| who == stage.me).map(|(_, mood)| mood.clone()).unwrap_or_default();
    let under = mood_worn(rules, &own)?;
    let mood = stage.mood_from(&listen, 0.3, t, under.as_ref().map(|(mix, level)| (mix, *level)))?;
    // a nod as each sentence is said
    for end in &span.ends {
        moves::nod_head(stage, end + 0.25, &[(-0.4, 0.0), (-0.15, 0.35 * mood.head), (0.2, 0.0)], true);
    }
    t = span.line.t1;
    let heard_until = *span.ends.last().ok_or_else(|| input("a line said with no sentence's end"))?;
    // (the head's own small move: grown)
    stage.head.pulse("head_tilt", start, &moves::grown(rules, &[(0.0, 0.0), (0.6, 0.25), (t - start, 0.25), (t - start + 0.6, 0.0)]));
    // a chat: the eyes on the other avatar while it speaks (its side, gaze x; a small look: GAZE_GAIN)
    if let Some(toward) = stage.toward.filter(|toward| *toward != 0.0) {
        let toward = toward * rules.gaze_gain;
        stage.look.pulse("gaze_x", start, &[(0.0, 0.0), (0.3, toward), (heard_until - start, toward), (heard_until - start + 0.3, 0.0)]);
        stage.gaze_shifts.extend([start + 0.1, heard_until + 0.15]);
    }
    if sentences.last().is_some_and(|last| last.end.contains(&'?')) {
        // asked: the brows go up as the question ends, a blink with it
        stage.accent.pulse("brow_raise", heard_until, &[(-0.3, 0.0), (0.1, 0.3), (0.5, 0.3), (0.9, 0.0)]);
        stage.gaze_shifts.push(heard_until + 0.05);
    }
    // a chat: how the listener takes what it heard, as it ends
    if let Some(reaction) = line.reaction.as_ref().filter(|_| !sentences.is_empty()) {
        // (the weights as they are given: Python does not make them add up to 1 here)
        let felt = match &reaction.emotion {
            EmotionIn::Name(name) => Mix::one(name),
            EmotionIn::Mix(mix) => mix.clone(),
        };
        let level = reaction.intensity.unwrap_or(0.7);
        stage.emotion_to(blend(rules, &felt, level), heard_until);
        stage.onset(&felt, level, heard_until)?;
        stage.mood_from(&felt, level, heard_until, None)?;
    }
    let shown: String = text::strip(&text::without_tags(&text::chars(&line.text))).iter().collect();
    stage.lines.push(Said {
        line: Line { speaker: "user".into(), text: shown, line: stage.line_no, t0: start, t1: span.line.t1, chars: span.line.chars },
        ends: span.ends,
    });
    stage.t = t;
    stage.laid(mark);
    Ok(())
}
