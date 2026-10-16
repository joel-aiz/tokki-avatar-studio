//! What the head and the face do on a tag, a question, a "메롱" (pipeline/acting.py: wink, raspberry, direct, bow_head,
//! shake_head, question_kind, ask, micro): each lays its gestures on the stage's layers.
use super::{input, rules_error, Stage, EXPR};
use crate::feeling::Sentence;
use crate::pynum::{py_max, py_min};
use crate::rules::Rules;
use crate::text;
use crate::EngineError;

/// A curve of the rules ([[s, value], ...]) as a gesture's keys.
pub(super) fn curve(keys: &[[f64; 2]]) -> Vec<(f64, f64)> {
    keys.iter().map(|&[t, v]| (t, v)).collect()
}

/// acting.py: grown. A small move of the head's keys HEAD_GAIN as far, HEAD_MAX at most.
pub(super) fn grown(rules: &Rules, keys: &[(f64, f64)]) -> Vec<(f64, f64)> {
    let peak = keys.iter().fold(0.0, |most: f64, &(_, v)| py_max(most, v.abs()));
    let k = if peak != 0.0 { py_min(rules.head_gain, rules.head_max / peak) } else { rules.head_gain };
    keys.iter().map(|&(t, v)| (t, v * k)).collect()
}

/// acting.py: bowing. Is a move of the head laid already bowing it (head_pitch) between a and b s?
pub(super) fn bowing(stage: &Stage, a: f64, b: f64) -> bool {
    stage.head.pulses().get("head_pitch").is_some_and(|tracks| {
        tracks.iter().any(|on| on.first().is_some_and(|first| first.0 < b) && on.last().is_some_and(|last| a < last.0))
    })
}

/// acting.py: nod_head. A nod at `at` (keys: (s, how far), below 0 the chin up): the head bows in its outline
/// (head_pitch), NOD_GAIN as far as the keys say; `small`: one of the actor's own small moves (grown), made only while
/// no other bows the head.
pub(super) fn nod_head(stage: &mut Stage, at: f64, keys: &[(f64, f64)], small: bool) {
    let gain = stage.rules.nod_gain;
    let mut keys: Vec<(f64, f64)> = keys.iter().map(|&(t, v)| (t, v * gain)).collect();
    if small {
        let (a, b) = (at + keys.first().map_or(0.0, |k| k.0), at + keys.last().map_or(0.0, |k| k.0));
        if bowing(stage, a, b) {
            return;
        }
        keys = grown(stage.rules, &keys);
    }
    stage.head.pulse("head_pitch", at, &keys);
}

/// The body bobbing twice (the laugh's bounce, smaller: JOY_BOB), as a feeling that bobs comes on.
pub(super) fn bob(rules: &Rules) -> [(f64, f64); 5] {
    [(0.0, 0.0), (0.18, rules.joy_bob), (0.4, 0.0), (0.6, 0.7 * rules.joy_bob), (0.85, 0.0)]
}

/// `tag.replace(":", " ").split()`: a tag's name and what is written after it.
fn tag_words(tag: &str) -> Vec<String> {
    let spaced: Vec<char> = tag.chars().map(|c| if c == ':' { ' ' } else { c }).collect();
    text::split(&spaced).into_iter().map(|word| word.iter().collect()).collect()
}

/// acting.py: wink (987). The "^" wink from `at` for `hold` s, with a grin and the head toward the winking eye.
pub(super) fn wink(stage: &mut Stage, at: f64, hold: f64, grin: bool) {
    let (shut, open) = (stage.rules.wink_shut, stage.rules.wink_open);
    stage.accent.pulse("wink", at, &[(0.0, 0.0), (shut, 1.0), (shut + hold, 1.0), (shut + hold + open, 0.0)]);
    if grin {
        stage.accent.pulse("smile", at, &[(-0.1, 0.0), (0.15, 0.5), (hold, 0.5), (hold + 0.35, 0.0)]);
    }
    stage.head.pulse("head_tilt", at, &[(-0.15, 0.0), (0.2, 0.5), (hold, 0.5), (hold + 0.45, 0.0)]);
}

/// acting.py: raspberry (1001). Play "메롱" from the sentence's start; returns when the tongue is back in.
pub(super) fn raspberry(stage: &mut Stage, s: &mut Sentence) -> f64 {
    let rules = stage.rules;
    let r = &rules.raspberry_times;
    let held = py_max(r.hold, s.stop - s.start + 0.4); // the tongue out from r.out to held
    stage.accent.pulse("tongue_out", s.start, &[(-0.02, 0.0), (r.out, 1.0), (held, 1.0), (held + r.in_, 0.0)]);
    let wink_hold = held - r.open_before_in - r.wink - rules.wink_shut - rules.wink_open;
    wink(stage, s.start + r.wink, wink_hold, false); // the mouth is busy with the tongue
    s.tags.retain(|tag| tag != "윙크"); // it winks already
    s.start + held + r.in_
}

/// acting.py: bow_head (1070). A bow from `at` (BOW): the head bows and comes up; the actor blinks as it goes down
/// (a gaze shift's blink: no second blink of its own on top).
pub(super) fn bow_head(stage: &mut Stage, at: f64) {
    stage.head.pulse("head_pitch", at, &curve(&stage.rules.bow));
    stage.gaze_shifts.push(at + 0.1);
}

/// acting.py: bowed_until. When the head's own nod or bow at a sentence's start is over (direct: the first word of an
/// answer, a 끄덕 or 꾸벅 tag), or None: the sentence's close does not nod over it (both bow the head, head_pitch).
pub(super) fn bowed_until(rules: &Rules, s: &Sentence, answer: bool) -> Option<f64> {
    let nod = rules.nod.last().map_or(0.0, |key| key[0]);
    let bow = rules.bow.last().map_or(0.0, |key| key[0]);
    let mut ends = Vec::new();
    if answer {
        let word = text::first_word(&s.text);
        if rules.yes_words.contains(&word) {
            ends.push(nod);
        } else if rules.bow_words.iter().any(|w| word.starts_with(w.as_str())) {
            ends.push(bow);
        }
    }
    for tag in &s.tags {
        match tag_words(tag).first().map(String::as_str) {
            Some("끄덕") => ends.push(nod),
            Some("꾸벅") => ends.push(bow),
            _ => {}
        }
    }
    ends.into_iter().reduce(py_max).map(|end| s.start + end)
}

/// acting.py: shake_head (1077). A head shake from `at` (SHAKE): the head turns from side to side, tipping a little
/// with each swing.
pub(super) fn shake_head(stage: &mut Stage, at: f64) {
    let rules = stage.rules;
    stage.head.pulse("head_turn", at, &curve(&rules.shake));
    let tips: Vec<(f64, f64)> = rules.shake.iter().map(|&[t, v]| (t, rules.shake_tip * v)).collect();
    stage.head.pulse("head_tilt", at, &tips);
}

/// acting.py: direct (1035). The direction tags of a sentence (not emotions): [윙크] [끄덕] [도리도리] [꾸벅] [갸웃]
/// [시선:아래|위|옆|왼쪽|오른쪽] [속마음:...]. `answer`: the first sentence of a line with no nod or shake tag, which nods
/// or shakes its head by its first word (YES_WORDS, NO_WORDS) or bows on thanks and sorry (BOW_WORDS).
pub(super) fn direct(stage: &mut Stage, s: &Sentence, answer: bool) -> Result<(), EngineError> {
    let rules = stage.rules;
    if answer {
        let word = text::first_word(&s.text);
        if rules.yes_words.contains(&word) {
            nod_head(stage, s.start, &curve(&rules.nod), false);
        } else if rules.no_words.contains(&word) {
            shake_head(stage, s.start);
        } else if rules.bow_words.iter().any(|w| word.starts_with(w.as_str())) {
            bow_head(stage, s.start);
        }
    }
    for tag in &s.tags {
        let words = tag_words(tag);
        let name = words.first().ok_or_else(|| input("a tag has no name"))?;
        let arg = words.get(1);
        match name.as_str() {
            "윙크" => wink(stage, s.stop, 0.55, true), // at the end of the sentence
            "끄덕" => nod_head(stage, s.start, &curve(&rules.nod), false),
            "도리도리" => shake_head(stage, s.start),
            "꾸벅" => bow_head(stage, s.start),
            "갸웃" => {
                let side = stage.rng.choice(&[-1.0, 1.0]);
                let hold = py_max(0.6, s.stop - s.start);
                stage.head.pulse("head_tilt", s.start, &[(0.0, 0.0), (0.35, 0.8 * side), (hold, 0.8 * side), (hold + 0.45, 0.0)]);
            }
            "시선" => {
                // held over the sentence, back to the listener after
                if let Some(&[x, y]) = arg.and_then(|arg| rules.looks.get(arg)) {
                    for (ch, v) in [("gaze_x", x), ("gaze_y", y)] {
                        stage.look.pulse(ch, s.start, &[(-0.2, 0.0), (0.0, v), (s.stop - s.start, v), (s.stop - s.start + 0.25, 0.0)]);
                    }
                    stage.gaze_shifts.extend([s.start - 0.1, s.stop + 0.1]);
                }
            }
            "속마음" => {
                // [속마음:슬픔]: what the face hides shows
                if let Some(feeling) = arg.and_then(|arg| rules.tag_emotions.get(arg)) {
                    micro(stage, s, feeling)?;
                }
            }
            _ => {}
        }
    }
    Ok(())
}

/// acting.py: question_kind (1105). How a question is asked: "curious", "plead", "challenge" or "surprise"
/// (QUESTION_WORDS, QUESTION_FEELS).
pub(super) fn question_kind<'a>(rules: &'a Rules, s: &Sentence) -> Result<&'a str, EngineError> {
    if s.end.contains(&'!') {
        return Ok("surprise");
    }
    let said: Vec<char> = s.text.iter().chain(&s.end).copied().collect();
    for (kind, words) in rules.question_words.iter() {
        if words.iter().any(|w| text::contains(&said, w)) {
            return Ok(kind);
        }
    }
    Ok(rules.question_feels.get(s.emotion.top()?).map_or("curious", String::as_str))
}

/// acting.py: ask (1116). Act a question from its last words to `until` (then let go): the face, the head, the eyes
/// and the body. `h`: how much this feeling moves the head.
pub(super) fn ask(stage: &mut Stage, s: &Sentence, kind: &str, until: f64, h: f64) -> Result<(), EngineError> {
    let rules = stage.rules;
    let q = rules.question_faces.get(kind).ok_or_else(|| rules_error(format!("shared.json: rules.QUESTION_FACES has no {kind}")))?;
    let t0 = s.stop - rules.question_rise; // (from before a short question's words: risen over its few frames, it jumped)
    let held = [(0.0, 0.0), (s.stop - t0 + 0.05, 1.0), (until - t0, 1.0), (until - t0 + rules.question_fall, 0.0)];
    let scaled = |v: f64| held.map(|(dt, k)| (dt, v * k));
    for (ch, v) in q.face.iter() {
        stage.accent.pulse(ch, t0, &scaled(*v));
    }
    if kind == "plead" {
        // the words said, the lips press (not while saying them)
        stage.accent.pulse("press_lips", s.stop, &[(0.0, 0.0), (0.2, 0.2), (until - s.stop, 0.2), (until - s.stop + rules.question_fall, 0.0)]);
    }
    let side = stage.rng.choice(&[-1.0, 1.0]);
    for (ch, v) in [("head_tilt", q.tilt * side * h), ("head_pitch", q.pitch * h), ("head_nod", q.nod * h)] {
        if v != 0.0 {
            stage.head.pulse(ch, t0, &scaled(v));
        }
    }
    if q.eyes_y != 0.0 {
        stage.look.pulse("gaze_y", t0, &scaled(q.eyes_y));
    }
    if q.lean != 0.0 {
        stage.body.pulse("lean", t0, &scaled(q.lean));
    }
    Ok(())
}

/// acting.py: micro (1208). Flash `feeling` for a moment MICRO_AT through the sentence: the shown feeling dips, the
/// eyes drop.
pub(super) fn micro(stage: &mut Stage, s: &Sentence, feeling: &str) -> Result<(), EngineError> {
    let rules = stage.rules;
    let at = if s.syllables.is_empty() {
        s.start + 0.3
    } else {
        // `int(len(s.syllables) * MICRO_AT)`
        let n = (s.syllables.len() as f64 * rules.micro_at) as usize;
        s.syllables.get(n).ok_or_else(|| rules_error("shared.json: rules.MICRO_AT is past a sentence's end"))?.t0
    };
    let shown = s.emotion.top()?;
    stage.accent.pulse(&format!("{EXPR}{feeling}"), at, &curve(&rules.micro));
    if shown != feeling && shown != "neutral" {
        // the cover slips
        let dip: Vec<(f64, f64)> = rules.micro.iter().map(|&[t, v]| (t, -0.6 * v)).collect();
        stage.accent.pulse(&format!("{EXPR}{shown}"), at, &dip);
    }
    // (a small look: GAZE_GAIN)
    let down = 0.3 * stage.rules.gaze_gain;
    stage.look.pulse("gaze_y", at, &[(0.0, 0.0), (0.1, down), (0.3, down), (0.45, 0.0)]);
    Ok(())
}
