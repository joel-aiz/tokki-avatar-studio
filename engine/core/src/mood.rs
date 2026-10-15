//! The mood of a conversation, as the actor keeps it (pipeline/acting.py): what each one has felt lately, lingering
//! from sentence to sentence (MOOD_KEEP), worn by a sentence with no feeling of its own instead of a calm face, and
//! under every feeling in the rhythm of the eyes, the head and the breath. What one hears counts too, as a listener
//! takes it (LISTEN_AS). Ports of the Python functions named, statement by statement (tests/planner_sentences.rs).
use crate::feeling::{as_mix, classify, parse_line, plain, EmotionIn, LineIn, Mix, Sentence};
use crate::pynum::py_sorted;
use crate::pynum::{py_div, py_max, py_min, py_round, py_sum};
use crate::rules::Rules;
use crate::EngineError;

/// acting.py: mood_step (1415). The mood after a sentence felt (`felt`: its mix and intensity, x k; None: a plain
/// one, the mood only fading).
pub fn mood_step(rules: &Rules, mood: &Mix, felt: Option<(&Mix, f64)>, k: f64) -> Mix {
    let mut out = Mix(mood.iter().map(|(e, v)| (e.to_string(), v * rules.mood_keep)).filter(|(_, v)| *v >= 0.02).collect());
    if let Some((mix, intensity)) = felt {
        for (e, w) in mix.iter().filter(|(e, _)| !matches!(*e, "calm" | "neutral")) {
            out.set(e, py_round(py_max(out.get(e).unwrap_or(0.0), rules.mood_share * k * w * intensity), 4));
        }
    }
    out
}

/// acting.py: mood_worn (1424). (mix, intensity) of a mood as a plain sentence wears it (its two strongest
/// feelings), or None if too faint.
pub fn mood_worn(rules: &Rules, mood: &Mix) -> Result<Option<(Mix, f64)>, EngineError> {
    if py_sum(mood.iter().map(|(_, v)| v)) < rules.mood_min {
        return Ok(None);
    }
    // sorted by (-level, name)
    let mut top = py_sorted(mood.0.clone(), |a, b| if -a.1 != -b.1 { -a.1 < -b.1 } else { a.0 < b.0 });
    top.truncate(2);
    let total = py_sum(top.iter().map(|(_, v)| *v));
    let mut shares = Mix::default();
    for (e, v) in top {
        let share = py_div(v, total)?;
        if share >= 0.3 {
            shares.0.push((e, share));
        }
    }
    let [low, high] = rules.mood_face;
    Ok(Some((as_mix(&EmotionIn::Mix(shares))?, py_min(high, py_max(low, total)))))
}

/// acting.py: heard_as (1434). {feeling: weight} a listener takes a mix as (LISTEN_AS).
pub fn heard_as(rules: &Rules, mix: &Mix) -> Mix {
    let mut out = Mix::default();
    for (e, w) in mix.iter() {
        let (taken, k) = rules.listen_as.get(e).map_or((e, 1.0), |listen| (listen.name.as_str(), listen.value));
        out.set(taken, out.get(taken).unwrap_or(0.0) + w * k);
    }
    out
}

/// A sentence as it is written: `s.text + s.end`.
fn said(s: &Sentence) -> Vec<char> {
    s.text.iter().chain(&s.end).copied().collect()
}

/// acting.py: felt_step (1447). The mood after a sentence said: its feeling; a plain one's words by the rules, a
/// little (MOOD_RULED).
pub fn felt_step(rules: &Rules, mood: &Mix, s: &Sentence) -> Mix {
    if !s.plain {
        return mood_step(rules, mood, Some((&s.emotion, s.intensity)), 1.0);
    }
    let said = said(s);
    if plain(rules, &said) {
        return mood_step(rules, mood, None, 1.0);
    }
    let (mix, level) = classify(rules, &said);
    mood_step(rules, mood, Some((&mix, level)), rules.mood_ruled)
}

/// acting.py: heard_of (1455). (mix, intensity) a listener takes from a line: its last feeling (by the rules, a
/// little: MOOD_RULED), or None.
pub fn heard_of(rules: &Rules, sentences: &[Sentence]) -> Option<(Mix, f64)> {
    if let Some(s) = sentences.iter().rev().find(|s| !s.plain) {
        return Some((heard_as(rules, &s.emotion), s.intensity));
    }
    let said = sentences.iter().rev().map(said).find(|said| !plain(rules, said))?;
    let (mix, level) = classify(rules, &said);
    Some((heard_as(rules, &mix), level * rules.mood_ruled))
}

/// What came before a line (acting.with_moods adds them to the line): its speaker's mood before it, everyone's, and
/// whether the line before, another's, ended on a question (this one answers it).
#[derive(Debug, Clone, PartialEq)]
pub struct Moods {
    pub mood: Mix,
    /// {who: mood before the line}, in the order each first had one
    pub moods: Vec<(String, Mix)>,
    pub asked: bool,
}

/// acting.py: with_moods (1468). For each line, what came before it, so a line acted on its own acts as in the whole.
/// everyone: who takes part; None is Python's rule, whoever says a line (in the order they first speak). A chat with
/// its two sides fixed names them, and one who never speaks still hears.
///
/// Python goes over the others as a set (`everyone - {who}`), in no fixed order. That order changes no value: each
/// one's mood is stepped from its own alone. It only decides the order `moods` first gets its names when three or
/// more take part (with two, the speaker and then the other, as here).
pub fn with_moods(rules: &Rules, lines: &[LineIn], everyone: Option<&[String]>) -> Result<Vec<Moods>, EngineError> {
    Ok(with_moods_after(rules, lines, everyone, &Mooded::default())?.0)
}

/// Where with_moods stands after some lines: everyone's mood, and who asked if the last line ended on a question. A
/// chat that goes on from there (lines folded away) starts from it.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Mooded {
    /// {who: mood}, in the order each first had one
    pub moods: Vec<(String, Mix)>,
    pub asked_by: Option<String>,
}

/// with_moods going on from `start` (what earlier lines left): for each line what came before it, and where it stands
/// after the last.
pub fn with_moods_after(rules: &Rules, lines: &[LineIn], everyone: Option<&[String]>, start: &Mooded) -> Result<(Vec<Moods>, Mooded), EngineError> {
    let mut moods: Vec<(String, Mix)> = start.moods.clone();
    let mut out = Vec::with_capacity(lines.len());
    let mut asked_by: Option<&str> = start.asked_by.as_deref();
    let mut everyone_once: Vec<&str> = Vec::new();
    let named = everyone.map(|names| names.iter().map(String::as_str).collect::<Vec<_>>());
    // (who says a line: one that is only directed says nothing, and is not counted: how it listened would change)
    for who in named.unwrap_or_else(|| lines.iter().filter(|line| !line.silent()).map(|line| line.who.as_str()).collect()) {
        if !everyone_once.contains(&who) {
            everyone_once.push(who);
        }
    }
    let mood_of = |moods: &[(String, Mix)], who: &str| moods.iter().find(|(w, _)| w == who).map(|(_, m)| m.clone()).unwrap_or_default();
    let set = |moods: &mut Vec<(String, Mix)>, who: &str, mood: Mix| match moods.iter_mut().find(|(w, _)| w == who) {
        Some(entry) => entry.1 = mood,
        None => moods.push((who.to_string(), mood)),
    };
    for line in lines {
        let who = line.who.as_str();
        if line.silent() {
            // a direction, a wait: nothing is said, the moods and who asked stay as they are
            out.push(Moods { mood: mood_of(&moods, who), moods: moods.clone(), asked: false });
            continue;
        }
        out.push(Moods { mood: mood_of(&moods, who), moods: moods.clone(), asked: asked_by.is_some_and(|asker| asker != who) });
        let sentences = parse_line(rules, &line.text, line.emotion.as_ref(), line.intensity, line.beats.as_deref(), None)?;
        asked_by = sentences.last().filter(|s| s.end.contains(&'?')).map(|_| who);
        let mut own = mood_of(&moods, who);
        for s in &sentences {
            own = felt_step(rules, &own, s);
        }
        set(&mut moods, who, own);
        let heard = heard_of(rules, &sentences);
        for other in everyone_once.iter().filter(|other| **other != who) {
            let before = mood_of(&moods, other);
            let after = match &heard {
                Some((mix, level)) => mood_step(rules, &before, Some((mix, *level)), rules.mood_heard),
                None => mood_step(rules, &before, None, 1.0),
            };
            set(&mut moods, other, after);
        }
    }
    let asked_by = asked_by.map(str::to_string);
    Ok((out, Mooded { moods, asked_by }))
}
