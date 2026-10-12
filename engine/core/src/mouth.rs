//! The mouth of a sentence said, as the actor makes it (pipeline/acting.py): a mouth pose for each syllable
//! (syllable_mouths), the syllables gathered into the beats of a jaw opening and coming up (mouth_beats), and how wide
//! a beat opens along its sentence (intonation). Python's order of arithmetic is kept, the values are its own.
//! A pose is a Python dict: {channel: opening} in the order the keys were put in; a laugh's burst carries the rules'
//! LAUGH mark among them, as in Python.
use crate::pynum::{py_max, py_min, py_sum};
use crate::rules::Rules;
use crate::text::{jamo, laugh_chars, link_chars, py_lower, re_word};
pub use crate::text::syllable_chars;
use crate::EngineError;

/// A mouth pose: {channel: how far} in the order the channels were put in.
pub type Pose = Vec<(String, f64)>;

/// One syllable of the text said: [t0, t1) its mouth pose, and whether the lips are shut at its start and at its end.
#[derive(Debug, Clone, PartialEq)]
pub struct Syllable {
    pub t0: f64,
    pub t1: f64,
    /// including the laugh mark (`rules.laugh`) of a laugh's burst
    pub pose: Pose,
    pub shut_start: bool,
    pub shut_end: bool,
}

/// One beat of the jaw: from a to b, opening to its widest at `peak`.
#[derive(Debug, Clone, PartialEq)]
pub struct MouthBeat {
    pub a: f64,
    pub b: f64,
    pub peak: f64,
    pub pose: Pose,
    pub shut_start: bool,
    pub shut_end: bool,
}

fn input(message: &str) -> EngineError {
    EngineError::Input(message.to_string())
}

/// `dict(MAP[key])` of a vowel's or a Latin letter's mouth, or an error where Python raises KeyError.
fn shape(map: &crate::rules::CharMap<crate::bundle::Ordered<f64>>, key: char) -> Result<Pose, EngineError> {
    map.get(key).map(|pose| pose.0.clone()).ok_or_else(|| EngineError::Format("shared.json: rules.VOWEL_MOUTH lacks a vowel".to_string()))
}

/// `final in LIPS_SHUT`: a letter (or none, "") said with the lips shut.
fn lips_shut(rules: &Rules, letter: &str) -> bool {
    let mut chars = letter.chars();
    matches!((chars.next(), chars.next()), (Some(c), None) if rules.lips_shut.contains(&c))
}

/// The LATIN_MOUTH letter a character is said as: `ch.lower() in LATIN_MOUTH`.
pub(crate) fn latin(rules: &Rules, ch: char) -> Option<char> {
    py_lower(ch).one().filter(|l| rules.latin_mouth.get(*l).is_some())
}

/// `ch.isalnum()`.
fn isalnum(ch: char) -> bool {
    ch != '_' && re_word(ch)
}

/// acting.py: syllable_mouths (524). The syllables of the text said from t0, at `rate` s each, and the end time.
/// Commas pause. A laugh's syllables (laugh_chars) are bursts of their own, LAUGH_BEAT long at least, wide open,
/// marked LAUGH in their pose; a typed ㅋ or ㅎ too (a giggle). A link is shown, not said.
/// Errors: a rate that is not a positive finite number, a start that is not finite.
pub fn syllable_mouths(rules: &Rules, text: &[char], t0: f64, rate: f64) -> Result<(Vec<Syllable>, f64), EngineError> {
    if !(rate.is_finite() && rate > 0.0) {
        return Err(input("the pace of the syllables is not a positive number"));
    }
    if !t0.is_finite() {
        return Err(input("the time a sentence is said from is not a number"));
    }
    let pause = *rules.pause.get(',').ok_or_else(|| EngineError::Format("shared.json: rules.PAUSE has no comma".to_string()))?;
    let (mut out, mut t) = (Vec::new(), t0);
    let (laughed, links) = (laugh_chars(text), link_chars(text));
    let mask = |mask: &[bool], i: usize| mask.get(i).copied().unwrap_or(false);
    for (i, &ch) in text.iter().enumerate() {
        if mask(&links, i) {
            continue;
        }
        if ch == ',' {
            t += pause;
            continue;
        }
        let j = jamo(rules, ch);
        if mask(&laughed, i) {
            let d = py_max(rate, rules.laugh_beat);
            let wide = if j.is_some() { rules.laugh_open } else { rules.giggle_open };
            let mut pose: Pose = vec![("mouth_open".to_string(), wide)];
            if let Some((_, vowel, _)) = j {
                for (channel, v) in shape(&rules.vowel_mouth, vowel)? {
                    if channel != "mouth_open" {
                        match pose.iter_mut().find(|(c, _)| *c == channel) {
                            Some(entry) => entry.1 = 0.3 * v,
                            None => pose.push((channel, 0.3 * v)),
                        }
                    }
                }
            }
            // ({"mouth_open": wide, **flavor, LAUGH: 1})
            match pose.iter_mut().find(|(c, _)| *c == rules.laugh) {
                Some(entry) => entry.1 = 1.0,
                None => pose.push((rules.laugh.clone(), 1.0)),
            }
            out.push(Syllable { t0: t, t1: t + d, pose, shut_start: false, shut_end: false });
            t += d;
        } else if let Some((initial, vowel, last)) = j {
            let pose = shape(&rules.vowel_mouth, vowel)?;
            out.push(Syllable { t0: t, t1: t + rate, pose, shut_start: rules.lips_shut.contains(&initial), shut_end: lips_shut(rules, last) });
            t += rate;
        } else if let Some(letter) = latin(rules, ch) {
            out.push(Syllable { t0: t, t1: t + rate * 0.6, pose: shape(&rules.latin_mouth, letter)?, shut_start: false, shut_end: false });
            t += rate * 0.6;
        } else if isalnum(ch) {
            t += rate * 0.4;
        } else if ch == ' ' {
            t += rate * 0.25;
        }
    }
    Ok((out, t))
}

/// acting.py: opening (599). How far the mouth is open: the sum of the pose but for the laugh's mark.
pub fn opening(rules: &Rules, pose: &[(String, f64)]) -> f64 {
    py_sum(pose.iter().filter(|(k, _)| *k != rules.laugh).map(|(_, v)| *v))
}

/// acting.py: intonation (587). How wide the n-th of a sentence's `count` beats opens: from INTONATION[0] down to
/// INTONATION[1]; the last beat of a question stays up, of an exclamation opens wide.
pub fn intonation(rules: &Rules, n: usize, count: usize, end: &[char]) -> f64 {
    let (n, count) = (n as i64, count as i64);
    let k = n as f64 / (1.max(count - 1)) as f64;
    let [first, last] = rules.intonation;
    let v = first + (last - first) * k;
    if n == count - 1 && end.contains(&'!') {
        return first;
    }
    if n == count - 1 && end.contains(&'?') {
        return py_max(v, 1.0);
    }
    v
}

/// acting.py: mouth_beats (603). The beats of the jaw of the syllables (syllable_mouths): syllables together until the
/// beat is MOUTH_BEAT long (MOUTH_BEAT_MAX at most), peaking on the widest. The lips shut (ㅁㅂㅍ) where a beat starts or
/// ends on them; one inside a beat goes by with the jaw coming up. A short last beat joins the one before. A laugh's
/// bursts are alone.
pub fn mouth_beats(rules: &Rules, sylls: &[Syllable]) -> Vec<MouthBeat> {
    let laugh = rules.laugh.as_str();
    let laughs = |pose: &Pose| pose.iter().any(|(c, _)| c == laugh);
    let widths = |pose: &Pose| opening(rules, pose);
    // acting.py: join (the beat `last` takes the syllable a..b in; the widest syllable's pose and peak stay)
    let join = |last: &MouthBeat, a: f64, b: f64, pose: &Pose, shut_end: bool| -> MouthBeat {
        let (mut peak, mut widest) = (last.peak, last.pose.clone());
        if widths(pose) > widths(&widest) {
            peak = a + (b - a) * 0.45;
            widest = pose.clone();
        }
        MouthBeat { a: last.a, b, peak, pose: widest, shut_start: last.shut_start, shut_end }
    };
    let mut out: Vec<MouthBeat> = Vec::new();
    for s in sylls {
        let (a, b) = (s.t0, s.t1);
        let joined = out.last().filter(|last| {
            a - last.b < rules.mouth_pause
                && last.b - last.a < rules.mouth_beat
                && b - last.a <= rules.mouth_beat_max
                && !(s.shut_start || last.shut_end)
                && !(laughs(&s.pose) || laughs(&last.pose))
        });
        match joined {
            Some(last) => {
                let beat = join(last, a, b, &s.pose, s.shut_end);
                let at = out.len() - 1;
                out[at] = beat;
            }
            None => out.push(MouthBeat { a, b, peak: a + (b - a) * 0.45, pose: s.pose.clone(), shut_start: s.shut_start, shut_end: s.shut_end }),
        }
    }
    if let [.., before, last] = out.as_slice() {
        if last.b - last.a < 0.6 * rules.mouth_beat
            && last.a - before.b < rules.mouth_pause
            && !(last.shut_start || before.shut_end || laughs(&last.pose) || laughs(&before.pose))
        {
            // (never over the lips shutting between them, never a laugh's burst)
            if let Some(last) = out.pop() {
                let at = out.len() - 1;
                out[at] = join(&out[at], last.a, last.b, &last.pose, last.shut_end);
            }
        }
    }
    // the jaw takes a while to open and to close: the peak MOUTH_RISE of the beat from either end at least; a laugh's
    // burst flies open
    out.into_iter()
        .map(|beat| {
            let (a, b) = (beat.a, beat.b);
            let peak = if laughs(&beat.pose) {
                a + rules.laugh_attack * (b - a)
            } else {
                py_min(py_max(beat.peak, a + rules.mouth_rise * (b - a)), b - rules.mouth_rise * (b - a))
            };
            MouthBeat { peak, ..beat }
        })
        .collect()
}

/// acting.py: char_mouth (636). (mouth pose, lips shut at its start, at its end, length share) of a spoken character,
/// or None.
pub fn char_mouth(rules: &Rules, ch: char) -> Result<Option<(Pose, bool, bool, f64)>, EngineError> {
    if let Some((initial, vowel, last)) = jamo(rules, ch) {
        return Ok(Some((shape(&rules.vowel_mouth, vowel)?, rules.lips_shut.contains(&initial), lips_shut(rules, last), 1.0)));
    }
    match latin(rules, ch) {
        Some(letter) => Ok(Some((shape(&rules.latin_mouth, letter)?, false, false, 0.6))),
        None => Ok(None),
    }
}
