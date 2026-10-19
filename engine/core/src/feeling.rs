//! How a line is felt, as the actor feels it (pipeline/acting.py): a line's text is split into sentences, each with
//! its feeling: a tag's, a classifier's (beats), the word rules' (classify), an emoji's; what a face and an act do
//! besides the face (recipe); which feelings of a line get a face of their own (budget) and which sentences of a
//! long message are acted (at_once). Each function names the Python one it is a port of, statement by statement:
//! the values are Python's to the last bit (tests/planner_sentences.rs, tests/planner_text.rs). The mood of a
//! conversation (with_moods and what it is made of) is in mood.rs.
//!
//! Where Python raises on a line (a tag without a name, a level that is no number, a mix of weights adding up to
//! zero) the function returns an error. What a line is judged by is checked first (`LineIn::check`): names the rules
//! do not know and numbers that are not finite are errors here, where Python would carry on with them.
use crate::bundle::Ordered;
pub use crate::line::{beats_in, BeatIn, EmotionIn, HiddenIn, LineIn, ReactionIn};
use crate::line::{check_judgement, given};
use crate::mouth::Syllable;
use crate::pynum::{first_least, py_div, py_float, py_max, py_min, py_sorted, py_sum};
use crate::rules::{Behavior, RecipeGaze, RecipeParts, Rules};
use crate::text;
use crate::EngineError;
use serde::Deserialize;
use std::collections::BTreeMap;

fn input(message: String) -> EngineError {
    EngineError::Input(message)
}

// ---------------------------------------------------------------- a mix of emotions
/// {emotion: weight} as a Python dict keeps it: in the order the emotions were first put in.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Mix(pub Vec<(String, f64)>);

impl Mix {
    /// `{name: 1.0}`.
    pub fn one(name: &str) -> Mix {
        Mix(vec![(name.to_string(), 1.0)])
    }

    pub fn iter(&self) -> impl Iterator<Item = (&str, f64)> {
        self.0.iter().map(|(name, weight)| (name.as_str(), *weight))
    }

    pub fn get(&self, name: &str) -> Option<f64> {
        self.0.iter().find(|(n, _)| n == name).map(|(_, weight)| *weight)
    }

    /// `mix[name] = weight`: a new name goes last, one already there keeps its place.
    pub fn set(&mut self, name: &str, weight: f64) {
        match self.0.iter_mut().find(|(n, _)| n == name) {
            Some(entry) => entry.1 = weight,
            None => self.0.push((name.to_string(), weight)),
        }
    }

    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }

    pub fn len(&self) -> usize {
        self.0.len()
    }

    /// `max(mix, key=mix.get)`: the emotion with the greatest weight, of equals the first. An empty mix has none
    /// (Python raises).
    pub fn top(&self) -> Result<&str, EngineError> {
        let mut best: Option<(&str, f64)> = None;
        for (name, weight) in self.iter() {
            if best.is_none_or(|(_, most)| weight > most) {
                best = Some((name, weight));
            }
        }
        best.map(|(name, _)| name).ok_or_else(|| input("a feeling with no emotion in it".into()))
    }
}

/// A JSON object {emotion: weight}; an emotion written twice keeps its first place and its last weight, as in Python.
impl<'de> Deserialize<'de> for Mix {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        let mut mix = Mix::default();
        for (name, weight) in Ordered::<f64>::deserialize(d)?.0 {
            mix.set(&name, weight);
        }
        Ok(mix)
    }
}

// ---------------------------------------------------------------- a sentence
/// acting.py: Sentence (262). A spoken sentence of a line and how it is felt.
#[derive(Debug, Clone, PartialEq)]
pub struct Sentence {
    /// spoken text (tags removed)
    pub text: Vec<char>,
    /// the punctuation that ends it (empty at the end of a line)
    pub end: Vec<char>,
    pub emotion: Mix,
    pub intensity: f64,
    pub tags: Vec<String>,
    /// its feeling set by an emotion tag in the text (over a classifier's)
    pub tagged: bool,
    /// no feeling of its own (a mild calm, a question's curious fallback): the mood may stand in
    pub plain: bool,
    /// the acting model's face and act, when it said them: else the emotion's (SPLIT)
    pub face: Option<String>,
    pub act: Option<String>,
    /// how sure the model was of them (0..1), when it said
    pub sure: Option<f64>,
    /// the feeling is held in: worn low, nothing but the face, the eyes away
    pub hold: bool,
    /// s it is said for at most (a message shown all at once, acted in short: at_once)
    pub cap: Option<f64>,
    /// an interjection alone: its listed feeling, over a classifier's (INTERJECTIONS)
    pub interjection: bool,
    /// s
    pub start: f64,
    /// s, the last syllable's end
    pub stop: f64,
    /// the mouth of each syllable said (mouth::syllable_mouths), once the sentence is timed; none before
    pub syllables: Vec<Syllable>,
}

/// The mood under a sentence that has a feeling of its own, as mood_worn gives it: (mix, intensity), or None for a
/// sentence that wears the mood itself or has none under it.
pub type Under = Option<(Mix, f64)>;

// ---------------------------------------------------------------- the recipes
/// Python's truth of a recipe's part: there, and not false, zero or empty.
trait Truthy {
    fn truthy(&self) -> bool;
}

impl Truthy for bool {
    fn truthy(&self) -> bool { *self }
}

impl Truthy for f64 {
    fn truthy(&self) -> bool { *self != 0.0 }
}

impl Truthy for String {
    fn truthy(&self) -> bool { !self.is_empty() }
}

impl<T> Truthy for Vec<T> {
    fn truthy(&self) -> bool { !self.is_empty() }
}

impl Truthy for (String, f64) {
    fn truthy(&self) -> bool { true }
}

impl Truthy for RecipeGaze {
    fn truthy(&self) -> bool { true }
}

impl<T: Truthy> Truthy for Option<T> {
    fn truthy(&self) -> bool { self.as_ref().is_some_and(Truthy::truthy) }
}

/// A recipe's parts by their names in catalog/recipes.json (every field of RecipeParts: a new one must be named).
macro_rules! recipe_parts {
    ($($part:ident),*) => {
        /// `{**under, **over}`, but for the parts of `over` named in `skip`.
        fn lay_over(under: &mut RecipeParts, over: &RecipeParts, skip: &[&str]) {
            let RecipeParts { $($part),* } = over;
            $(if $part.is_some() && !skip.contains(&stringify!($part)) {
                under.$part = $part.clone();
            })*
        }

        /// The parts without the one of a name.
        fn mute(parts: &mut RecipeParts, name: &str) {
            $(if name == stringify!($part) {
                parts.$part = None;
            })*
        }

        /// `if parts.get(name): out[name] = parts[name]`.
        fn show(parts: &RecipeParts, name: &str, out: &mut RecipeParts) {
            $(if name == stringify!($part) && parts.$part.truthy() {
                out.$part = parts.$part.clone();
            })*
        }
    };
}
recipe_parts!(gaze, bob, effects, gesture, glance, held, mark, motion, quiet, eye_contact, head, wink, tongue, mutes, label, model);

/// acting.py: recipe (87). The parts of a face with an act laid over it (catalog/recipes.json). A face the recipes
/// do not have is an error (Python: KeyError); an act they do not have mutes the face's parts and adds none.
pub fn recipe(rules: &Rules, face: &str, act: &str) -> Result<RecipeParts, EngineError> {
    let mut parts = rules.recipes.faces.get(face).ok_or_else(|| input(format!("no recipe for the face {face}")))?.clone();
    let over = rules.recipes.acts.get(act);
    if act != "none" {
        for name in over.and_then(|o| o.mutes.as_ref()).unwrap_or(&rules.act_mutes) {
            mute(&mut parts, name);
        }
    }
    if let Some(over) = over {
        lay_over(&mut parts, over, &["mutes", "label"]);
    }
    if let Some(both) = rules.recipes.pairs.get(&format!("{face},{act}")) {
        lay_over(&mut parts, both, &[]); // (what the two together do beyond that: "pairs")
    }
    Ok(parts)
}

/// What acting.matched returns: the recipe a sentence was matched to, for an app's labels.
#[derive(Debug, Clone)]
pub struct Matched {
    pub face: String,
    pub act: String,
    /// what the recipe has of RECIPE_SHOWN (all of it, done or not)
    pub recipe: RecipeParts,
    /// the two together have a recipe of their own
    pub pair: bool,
}

/// acting.py: matched (96). The recipe of a face and an act with what it has of RECIPE_SHOWN.
pub fn matched(rules: &Rules, face: &str, act: &str) -> Result<Matched, EngineError> {
    let parts = recipe(rules, face, act)?;
    let mut shown = RecipeParts::default();
    for name in &rules.recipe_shown {
        show(&parts, name, &mut shown);
    }
    Ok(Matched { face: face.to_string(), act: act.to_string(), recipe: shown, pair: rules.recipes.pairs.get(&format!("{face},{act}")).is_some() })
}

// ---------------------------------------------------------------- the word rules
/// acting.py: point_of (331). Where a sentence says its feeling: the index of the first of the feeling's KEYWORDS
/// in it, or None.
pub fn point_of(rules: &Rules, text: &[char], feel: &str) -> Option<usize> {
    let words = rules.keywords.get(feel)?;
    words.iter().filter(|w| text::says(w, text)).filter_map(|w| text::find(text, w)).min()
}

/// The start of a sentence said thinking: `text.strip().startswith(("음", "글쎄", "어…", "어..."))`, written in both
/// classify and plain.
fn thinks(text: &[char]) -> bool {
    let text = text::strip(text);
    ["음", "글쎄", "어…", "어..."].into_iter().any(|start| text::starts_with(text, start))
}

/// acting.py: plain (337). Is a sentence without a feeling of its own by the rules (no KEYWORDS, no "?!", no thinking
/// start)? Its face is the rules' fallback (calm, curious on a question): a conversation's mood may stand in.
pub fn plain(rules: &Rules, text: &[char]) -> bool {
    !rules.keywords.iter().any(|(_, words)| words.iter().any(|w| text::says(w, text)))
        && !text::contains(text, "?!")
        && !text::contains(text, "!?")
        && !thinks(text)
}

/// acting.py: classify (344). ({emotion: weight}, intensity 0..1) of a sentence by the rules (KEYWORDS, punctuation).
pub fn classify(rules: &Rules, text: &[char]) -> (Mix, f64) {
    let mut scores = Mix::default();
    let add = |scores: &mut Mix, emotion: &str, more: f64| scores.set(emotion, scores.get(emotion).unwrap_or(0.0) + more);
    for (emotion, words) in rules.keywords.iter() {
        for w in words {
            if text::says(w, text) {
                add(&mut scores, emotion, if w.chars().count() > 2 { 1.5 } else { 1.0 });
            }
        }
    }
    let bangs = text::count(text, '!');
    if text::contains(text, "?!") || text::contains(text, "!?") {
        add(&mut scores, "surprise", 1.5);
    }
    if text::ends_with(text::rstrip(text), "?") && scores.is_empty() {
        scores.set("curious", 0.6);
    }
    if thinks(text) {
        add(&mut scores, "think", 1.2);
    }
    let mut top = py_sorted(scores.0, |a, b| -a.1 < -b.1);
    top.truncate(2);
    let Some(most) = top.first().map(|(_, score)| *score) else { return (Mix::one("calm"), 0.4) };
    let total = py_sum(top.iter().map(|(_, score)| *score));
    let mix = Mix(top.into_iter().map(|(emotion, score)| (emotion, score / total)).filter(|(_, share)| *share >= 0.3).collect());
    let stress = if rules.intensifiers.iter().any(|w| text::contains(text, w)) { 0.1 } else { 0.0 };
    (mix, py_min(1.0, 0.45 + 0.15 * most + 0.12 * bangs as f64 + stress))
}

/// acting.py: as_mix (368). {name: weight} summing to 1 of an emotion name or a mix. Weights adding up to zero are
/// an error (Python: ZeroDivisionError). The weights are floats here: Python adds whole numbers written among
/// fractions one by one, without compensation, which can move a sum of three or more by its last bit.
pub fn as_mix(emotion: &EmotionIn) -> Result<Mix, EngineError> {
    let mix = match emotion {
        EmotionIn::Name(name) => Mix::one(name),
        EmotionIn::Mix(mix) => mix.clone(),
    };
    let total = py_sum(mix.iter().map(|(_, weight)| weight));
    mix.0.into_iter().map(|(name, weight)| Ok((name, py_div(weight, total)?))).collect::<Result<_, _>>().map(Mix)
}

/// acting.py: rule_gestures (384). The gesture the word and feeling rules would give each sentence of a line
/// (GESTURE_WORDS, GESTURE_FEELINGS on the words' feeling), or None: to set beside a classifier's cues.
pub fn rule_gestures(rules: &Rules, text: &str) -> Result<Vec<Option<String>>, EngineError> {
    let mut out = Vec::new();
    for s in parse_line(rules, text, None, None, None, None)? {
        let top = s.emotion.top()?;
        let worded = rules.gesture_words.iter().find(|(_, words)| words.iter().any(|w| text::contains(&s.text, w))).map(|(gesture, _)| gesture);
        let felt = rules.gesture_feelings.get(top).filter(|g| s.intensity >= g.value).map(|g| &g.name);
        out.push(worded.or(felt).cloned());
    }
    Ok(out)
}

/// acting.py: emoji_feeling (432). (face, act, intensity) of the emoji of a text (the one written most, the first of
/// those), or None. An emoji is one character here as in Python: a key of EMOJI of more than one is never found.
pub fn emoji_feeling(rules: &Rules, text: &[char]) -> Result<Option<(String, String, f64)>, EngineError> {
    let emoji = |ch: char| rules.emoji.iter().find(|(key, _)| key.chars().eq([ch])).map(|(_, e)| e);
    let mut found: Vec<(char, usize)> = Vec::new(); // (each emoji and how often it is written, in the order they come)
    for ch in text.iter().copied().filter(|ch| emoji(*ch).is_some()) {
        match found.iter_mut().find(|(c, _)| *c == ch) {
            Some(entry) => entry.1 += 1,
            None => found.push((ch, 1)),
        }
    }
    let mut best: Option<(char, usize)> = None;
    for (ch, times) in found {
        if best.is_none_or(|(_, most)| times > most) {
            best = Some((ch, times));
        }
    }
    let Some((e, times)) = best.and_then(|(ch, times)| Some((emoji(ch)?, times))) else { return Ok(None) };
    let level = if times >= 3 { 3 } else { e.level };
    let intensity = rules.emoji_levels.get(level).ok_or_else(|| EngineError::Format(format!("shared.json: rules.EMOJI_LEVELS has no level {level}")))?;
    Ok(Some((e.face.clone(), e.act.clone(), *intensity)))
}

/// acting.py: undrawn. A word without the Hangul syllables that only draw a vowel out (INTERJECTION_DRAWN): 하아 ->
/// 하. Such a syllable is ㅇ and a vowel with no final, after an open syllable whose vowel it draws out.
pub fn undrawn(rules: &Rules, word: &[char]) -> Vec<char> {
    let mut out: Vec<char> = Vec::new();
    for &ch in word {
        let before = out.last().and_then(|c| text::jamo(rules, *c));
        if let (Some((_, vowel, last)), Some((first, drawn, end))) = (before, text::jamo(rules, ch)) {
            let draws = rules.interjection_drawn.get(&vowel.to_string()).is_some_and(|vowels| vowels.contains(drawn));
            if last.is_empty() && first == 'ㅇ' && end.is_empty() && draws {
                continue;
            }
        }
        out.push(ch);
    }
    out
}

/// `re.sub(r"(.)\1+", r"\1", word)` (`most` 1) or `re.sub(r"(.)\1{2,}", r"\1\1", word)` (`most` 2): a run of one
/// letter cut to one, or a run of three or more cut to two.
fn runs_cut(word: &[char], most: usize) -> Vec<char> {
    let mut out = Vec::new();
    let mut k = 0;
    while let Some(&c) = word.get(k) {
        let n = word.iter().skip(k).take_while(|x| **x == c).count();
        let keep = if most == 1 { 1 } else if n >= 3 { 2 } else { n };
        out.extend(std::iter::repeat_n(c, keep));
        k += n;
    }
    out
}

/// acting.py: interjection_keys. The spellings an interjection is looked up by, in turn: as written (in lower case,
/// its words one space apart, without the marks around it or a Japanese drawn-out end, a letter written three times
/// or more twice), with each letter once, and that without the syllables that draw a vowel out (undrawn). Empty ones
/// and repeats left out.
pub fn interjection_keys(rules: &Rules, text: &[char]) -> Vec<Vec<char>> {
    let lowered: Vec<char> = text.iter().flat_map(|c| text::py_lower(*c).as_slice().to_vec()).collect();
    let mut word: Vec<char> = Vec::new();
    for (k, piece) in text::split(&lowered).into_iter().enumerate() {
        if k > 0 {
            word.push(' ');
        }
        word.extend_from_slice(piece);
    }
    let marks: Vec<char> = rules.interjection_marks.chars().collect();
    let tails: Vec<char> = rules.interjection_tails.chars().collect();
    let start = word.iter().take_while(|c| marks.contains(c)).count();
    let end = word.len() - word.iter().skip(start).rev().take_while(|c| marks.contains(c)).count();
    let mut word: Vec<char> = word.get(start..end).unwrap_or(&[]).to_vec();
    while word.last().is_some_and(|c| tails.contains(c)) {
        word.pop();
    }
    let once = runs_cut(&word, 1);
    let mut keys: Vec<Vec<char>> = Vec::new();
    for key in [runs_cut(&word, 2), once.clone(), undrawn(rules, &once)] {
        if !key.is_empty() && !keys.contains(&key) {
            keys.push(key);
        }
    }
    keys
}

/// acting.py: interjection_feeling. (face, act, intensity) of a sentence that is an interjection alone
/// (INTERJECTIONS), or None.
pub fn interjection_feeling(rules: &Rules, text: &[char]) -> Result<Option<(String, String, f64)>, EngineError> {
    for key in interjection_keys(rules, text) {
        let key: String = key.iter().collect();
        if let Some(e) = rules.interjections.get(&key) {
            let intensity = rules.emoji_levels.get(e.level).ok_or_else(|| EngineError::Format(format!("shared.json: rules.EMOJI_LEVELS has no level {}", e.level)))?;
            return Ok(Some((e.face.clone(), e.act.clone(), *intensity)));
        }
    }
    Ok(None)
}

/// JOIN[face, act]: the emotion a face and an act are together.
pub(crate) fn join<'a>(rules: &'a Rules, face: &str, act: &str) -> Option<&'a str> {
    rules.join.iter().find(|j| j.face == face && j.act == act).map(|j| j.feeling.as_str()).filter(|feeling| !feeling.is_empty())
}

// ---------------------------------------------------------------- a line's sentences
/// acting.py: sentences_of (442). The spoken sentences of a line, as the actor splits them (a classifier numbers
/// them the same way).
pub fn sentences_of(rules: &Rules, text: &str) -> Result<Vec<String>, EngineError> {
    Ok(parse_line(rules, text, None, None, None, None)?.iter().map(|s| s.text.iter().chain(&s.end).collect()).collect())
}

/// A tag's name and what is written after it: `tag.replace(":", " ").split()`.
fn tag_words(tag: &[char]) -> Vec<String> {
    let spaced: Vec<char> = tag.iter().map(|c| if *c == ':' { ' ' } else { *c }).collect();
    text::split(&spaced).into_iter().map(|word| word.iter().collect()).collect()
}

/// acting.py: parse_line (447). [Sentence] of a line: split at . ? ! … ~ and line breaks; tags taken out.
/// A tag sets the emotion of its sentence and after, until the next emotion tag.
/// beats: a classifier's sentence by sentence (a sentence without one keeps the one before), under the tags written
/// in the text; hidden: a feeling the n-th (0-based) sentence holds back ([속마음:...]).
///
/// Errors where Python raises: a tag before words without a name ("[ ] 안녕": ValueError), such a tag after the last
/// words ("안녕 [ ]": IndexError), an emotion tag whose level is no number ("[기쁨:abc]좋아": ValueError). A tag after
/// which nothing is said is never read, in Python either ("[기쁨:abc]" alone is no sentence and no error). Not
/// Python's: a level that is not finite or not in ASCII digits is an error (pynum::py_float), and so is a judgement
/// naming what the rules do not know (check_judgement).
pub fn parse_line(
    rules: &Rules,
    text: &str,
    emotion: Option<&EmotionIn>,
    intensity: Option<f64>,
    beats: Option<&[Option<BeatIn>]>,
    hidden: Option<&HiddenIn>,
) -> Result<Vec<Sentence>, EngineError> {
    check_judgement(rules, emotion, intensity, beats, hidden)?;
    let line = text::chars(text);
    let mut out: Vec<Sentence> = Vec::new();
    let mut saids: Vec<Option<(String, String, f64)>> = Vec::new();
    let mut current_tags: Vec<String> = Vec::new();
    let mut forced = match given(emotion) {
        Some(emotion) => Some((as_mix(emotion)?, intensity.unwrap_or(0.7))),
        None => None,
    };
    let mut tagged = false;
    // `max(mix, key=mix.get) in PLAIN_FACES`
    let plain_face = |mix: &Mix| -> Result<bool, EngineError> {
        let top = mix.top()?;
        Ok(rules.plain_faces.iter().any(|face| face == top))
    };
    // tags first (a "." inside "[슬픔 0.5]" does not end a sentence): each piece carries the tags before it
    let mut pieces: Vec<(Vec<&[char]>, Vec<char>)> = Vec::new();
    let mut pending: Vec<&[char]> = Vec::new();
    for (k, chunk) in text::tag_split(&line).into_iter().enumerate() {
        if k % 2 == 1 {
            pending.push(chunk);
            continue;
        }
        for piece in text::pieces(&text::shield(rules, chunk)) {
            pieces.push((std::mem::take(&mut pending), text::unshield(rules, piece)));
        }
    }
    for (k, (tags, piece)) in pieces.iter().enumerate() {
        let spoken = text::strip(piece);
        for tag in tags {
            let words = tag_words(tag);
            let shown: String = tag.iter().collect();
            let name = words.first().ok_or_else(|| input(format!("a tag has no name (before piece {} of the line)", k + 1)))?;
            match rules.tag_emotions.get(name) {
                Some(feeling) => {
                    let level = match words.get(1) {
                        Some(level) => py_float(level)
                            .map_err(|_| input(format!("a tag's number cannot be read (before piece {} of the line)", k + 1)))?,
                        None => 0.75,
                    };
                    forced = Some((Mix::one(feeling), level));
                    tagged = true;
                }
                None => current_tags.push(shown),
            }
        }
        if spoken.is_empty() {
            continue;
        }
        let shielded = text::shield(rules, spoken);
        let (body, end) = text::body_and_end(&shielded);
        let body = text::unshield(rules, text::strip(body));
        let end: Vec<char> = end.iter().map(|c| rules.wide_ends.get_char(*c).copied().unwrap_or(*c)).collect();
        if !text::has_word(&body) {
            continue;
        }
        let (mut mix, mut level) = match &forced {
            Some((mix, level)) => (mix.clone(), *level),
            None => classify(rules, spoken),
        };
        let mut bland = match &forced {
            Some(_) => !tagged && level <= rules.plain_max && plain_face(&mix)?,
            None => plain(rules, spoken),
        };
        // (the rules found no feeling: its emoji's)
        let felt = if bland && forced.is_none() { emoji_feeling(rules, spoken)? } else { None };
        if let Some((face, act, intensity)) = felt.filter(|(_, act, _)| act != "nod") {
            let feeling = join(rules, &face, &act)
                .or_else(|| join(rules, &face, "none"))
                .ok_or_else(|| EngineError::Format(format!("shared.json: rules.JOIN has no emotion for the face {face}")))?;
            (mix, level, bland) = (Mix::one(feeling), intensity, false);
        }
        // (an interjection: its listed feeling, the rules')
        let said = if forced.is_none() { interjection_feeling(rules, spoken)? } else { None };
        if let Some((face, act, intensity)) = &said {
            let feeling = join(rules, face, act)
                .or_else(|| join(rules, face, "none"))
                .ok_or_else(|| EngineError::Format(format!("shared.json: rules.JOIN has no emotion for the face {face}")))?;
            (mix, level, bland) = (Mix::one(feeling), *intensity, false);
        }
        out.push(Sentence {
            text: body, end, emotion: mix, intensity: level, tags: std::mem::take(&mut current_tags), tagged, plain: bland,
            face: None, act: None, sure: None, hold: false, cap: None, interjection: false, start: 0.0, stop: 0.0, syllables: Vec::new(),
        });
        saids.push(said);
    }
    if !out.is_empty() && saids.iter().all(Option::is_some) {
        // a line of interjections alone: as listed, over a classifier, whatever was said before. With other words the
        // model reads them together ("wow. so much faith in me" is not surprised)
        for (s, (face, act, _)) in out.iter_mut().zip(saids.into_iter().flatten()) {
            (s.face, s.act, s.sure, s.interjection) = (Some(face), Some(act), Some(1.0), true);
        }
    }
    if let Some(last) = out.last_mut() {
        // tags after the last words ("비밀이야. [윙크]") go with the last sentence
        let mut after = current_tags;
        for tag in &pending {
            let shown: String = tag.iter().collect();
            let words = tag_words(tag);
            let name = words.first().ok_or_else(|| input("a tag after the last words has no name".to_string()))?;
            if rules.tag_emotions.get(name).is_none() {
                after.push(shown);
            }
        }
        last.tags.append(&mut after);
    }
    let mut beat: Option<&BeatIn> = None;
    for (k, s) in out.iter_mut().enumerate() {
        // the classifier's, sentence by sentence
        let own = beats.and_then(|beats| beats.get(k)).and_then(Option::as_ref);
        beat = own.or(beat);
        let Some(beat) = beat else { continue };
        if let Some(emotion) = given(beat.emotion.as_ref()).filter(|_| !s.tagged && !s.interjection) {
            s.emotion = as_mix(emotion)?;
            s.intensity = beat.intensity.unwrap_or(0.7);
            s.plain = plain_face(&s.emotion)? && s.intensity <= rules.plain_max;
            if let Some(face) = beat.face.as_ref().filter(|face| rules.recipes.faces.get(face).is_some()) {
                s.face = Some(face.clone());
                s.act = Some(beat.act.clone().filter(|act| !act.is_empty()).unwrap_or_else(|| "none".to_string()));
                s.sure = beat.sure;
            }
            if own.is_some_and(|own| own.hold == Some(true)) {
                // held in: the face low (HOLD_FACE), its marks and gestures left out
                s.hold = true;
                s.intensity = py_max(rules.plain_max, s.intensity * rules.hold_face);
            }
        }
        // (a cue is its sentence's own: not carried on; an interjection's feeling is the list's, the model's gesture for
        // what it read there is not taken)
        let cue = own.filter(|_| !s.interjection).and_then(|own| own.cue.as_deref()).and_then(|cue| rules.cue_tags.get(cue)).filter(|tag| !tag.is_empty());
        if let Some(cue) = cue.filter(|cue| !s.tags.contains(cue)) {
            s.tags.push(cue.clone());
        }
    }
    if let Some(hidden) = hidden {
        if let Some(label) = rules.labels.get(&hidden.emotion) {
            if let Some(s) = usize::try_from(hidden.n).ok().and_then(|n| out.get_mut(n)) {
                if !s.tags.iter().any(|tag| tag.starts_with("속마음")) {
                    s.tags.push(format!("속마음:{label}"));
                }
            }
        }
    }
    Ok(out)
}

// ---------------------------------------------------------------- the face a feeling wears, and how it moves
/// acting.py: ladder (1226). {emotion: weight} of a mix at an intensity, the milder expressions standing in at low
/// intensity.
pub fn ladder(rules: &Rules, mix: &Mix, intensity: f64) -> Mix {
    let mut out = Mix::default();
    let [lo, hi] = rules.ladder_span;
    for (emotion, w) in mix.iter() {
        if emotion == "neutral" {
            continue;
        }
        let mild = rules.ladder.get(emotion);
        let x = if mild.is_some() { py_min(1.0, py_max(0.0, (intensity - lo) / (hi - lo))) } else { 1.0 };
        let x = x * x * (3.0 - 2.0 * x);
        out.set(emotion, out.get(emotion).unwrap_or(0.0) + w * intensity * x);
        if let Some(mild) = mild.filter(|_| x < 1.0) {
            out.set(mild, out.get(mild).unwrap_or(0.0) + w * intensity * (1.0 - x));
        }
    }
    out
}

/// acting.py: close (1254). Are two feelings' faces near each other (CLOSE: the face only eases from one to the other)?
pub fn close(rules: &Rules, a: &str, b: &str) -> bool {
    a == b || rules.close.iter().any(|[p, q]| (p == a && q == b) || (p == b && q == a))
}

/// acting.py: blend (1297). The pose of a mix of emotions: each its expression's weight (face channel "expr:<name>").
pub fn blend(rules: &Rules, mix: &Mix, intensity: f64) -> Vec<(String, f64)> {
    ladder(rules, mix, intensity).0.into_iter().map(|(emotion, w)| (format!("expr:{emotion}"), w)).collect()
}

/// acting.py: behavior (1543). The Behavior of a mix of emotions at an intensity: each field moved from the neutral's
/// toward the emotions' by their weights, the milder ones standing in as for the face (ladder; look_to: the
/// strongest emotion's that has one). under: (mix, intensity) of a mood beneath (mood_worn), MOOD_UNDER of its weights.
pub fn behavior(rules: &Rules, mix: &Mix, intensity: f64, under: Option<(&Mix, f64)>) -> Result<Behavior, EngineError> {
    let base = rules.behaviors.get("neutral").ok_or_else(|| EngineError::Format("shared.json: rules.BEHAVIORS has no neutral".into()))?;
    let mut weights = Mix(ladder(rules, mix, intensity).0.into_iter().filter(|(e, _)| rules.behaviors.get(e).is_some()).collect());
    if let Some((mood, level)) = under {
        for (e, w) in ladder(rules, mood, level).iter().filter(|(e, _)| rules.behaviors.get(e).is_some()) {
            weights.set(e, weights.get(e).unwrap_or(0.0) + rules.mood_under * w);
        }
        let total = py_sum(weights.iter().map(|(_, w)| w));
        if total > 1.0 {
            weights.0.iter_mut().for_each(|(_, w)| *w /= total);
        }
    }
    let felt: Vec<(&Behavior, f64)> = weights.iter().filter_map(|(e, w)| Some((rules.behaviors.get(e)?, w))).collect();
    // b + sum(w * (emotion's - b)), field by field
    let moved = |field: &dyn Fn(&Behavior) -> f64| {
        let b = field(base);
        b + py_sum(felt.iter().map(|(of, w)| w * (field(of) - b)))
    };
    // max of (weight, look_to) pairs as Python compares tuples: the greater weight, of equals the greater look_to, of
    // those the first
    let mut look: Option<(f64, [f64; 2])> = None;
    for (w, to) in felt.iter().filter_map(|(of, w)| Some((*w, of.look_to?))) {
        let greater = match look {
            None => true,
            Some((most, at)) => if w != most { w > most } else if to[0] != at[0] { to[0] > at[0] } else { to[1] > at[1] },
        };
        if greater {
            look = Some((w, to));
        }
    }
    Ok(Behavior {
        blink_every: [moved(&|b| b.blink_every[0]), moved(&|b| b.blink_every[1])],
        blink_len: moved(&|b| b.blink_len),
        dart_every: [moved(&|b| b.dart_every[0]), moved(&|b| b.dart_every[1])],
        dart_size: moved(&|b| b.dart_size),
        look_away: moved(&|b| b.look_away),
        look_to: look.filter(|(w, _)| *w >= 0.3).map(|(_, to)| to),
        speed: moved(&|b| b.speed),
        mouth: moved(&|b| b.mouth),
        pause: moved(&|b| b.pause),
        head: moved(&|b| b.head),
        tremble: moved(&|b| b.tremble),
        bob: moved(&|b| b.bob),
        breath: moved(&|b| b.breath),
        breath_depth: moved(&|b| b.breath_depth),
        lean: moved(&|b| b.lean),
    })
}

/// `PAUSE.get(end[:1], otherwise)`: the pause of the punctuation a sentence ends with.
pub(crate) fn pause_after(rules: &Rules, end: &[char], otherwise: f64) -> f64 {
    end.first().and_then(|c| rules.pause.get(*c)).copied().unwrap_or(otherwise)
}

// ---------------------------------------------------------------- the directing budget
/// A run of sentences with one face (budget's spans).
struct Run {
    first: usize,
    last: usize,
    top: String,
    /// s it is said for
    secs: f64,
    strength: f64,
}

fn spans(rules: &Rules, sentences: &[Sentence], syllable: f64) -> Result<Vec<Run>, EngineError> {
    let mut out: Vec<Run> = Vec::new();
    for (k, s) in sentences.iter().enumerate() {
        let said = text::syllable_chars(rules, &s.text).len() as f64 * syllable;
        let secs = py_div(said, behavior(rules, &s.emotion, s.intensity, None)?.speed)? + pause_after(rules, &s.end, 0.3);
        let top = s.emotion.top()?;
        match out.last_mut().filter(|run| run.top == top) {
            Some(run) => {
                run.last = k;
                run.secs += secs;
                run.strength = py_max(run.strength, s.intensity);
            }
            None => out.push(Run { first: k, last: k, top: top.to_string(), secs, strength: s.intensity }),
        }
    }
    Ok(out)
}

/// acting.py: budget (1258). The directing budget of a line's sentences: those whose feeling is too brief (HOLD_MIN)
/// or one change too many (MAX_CHANGES) wear the face around them instead, changed in place. -> {sentence index:
/// (mix, intensity)} of the feelings they had: passing glances (GLANCE). (Python's dict is in the order the
/// sentences gave way; nothing reads that order, and here the indices are in order.)
pub fn budget(rules: &Rules, sentences: &mut [Sentence], syllable: f64) -> Result<BTreeMap<usize, (Mix, f64)>, EngineError> {
    let mut passing = BTreeMap::new();
    loop {
        let runs = spans(rules, sentences, syllable)?;
        if runs.len() < 2 {
            return Ok(passing);
        }
        // (the last: how the line ends, kept)
        let but_last = || runs.iter().take(runs.len() - 1).enumerate();
        let changes = runs.iter().zip(runs.iter().skip(1)).filter(|(a, b)| !close(rules, &a.top, &b.top)).count();
        let weakest = match first_least(but_last().filter(|(_, run)| run.secs < rules.hold_min).map(|(i, run)| (i, run.secs))) {
            Some(brief) => Some(brief),
            None if changes > rules.max_changes => first_least(but_last().map(|(i, run)| (i, run.secs * run.strength))),
            None => None,
        };
        let Some((i, run)) = weakest.and_then(|i| Some((i, runs.get(i)?))) else { return Ok(passing) };
        // the face before it (at the start: after it)
        let beside = if i > 0 { runs.get(i - 1).map(|before| before.last) } else { runs.get(i + 1).map(|after| after.first) };
        let face = beside.and_then(|k| sentences.get(k)).map(|s| (s.emotion.clone(), s.intensity));
        let (emotion, intensity) = face.ok_or_else(|| input("a run of sentences with no sentence beside it".into()))?;
        let near = close(rules, &run.top, emotion.top()?); // (a near feeling: just the face, no glance)
        for (k, s) in sentences.iter_mut().enumerate().take(run.last + 1).skip(run.first) {
            if !near {
                passing.entry(k).or_insert_with(|| (s.emotion.clone(), s.intensity));
            }
            s.emotion = emotion.clone();
            s.intensity = intensity;
        }
    }
}

// ---------------------------------------------------------------- a message shown all at once
/// acting.py: at_once (308). (sentences, unders) of a message shown all at once, in short if it would take longer
/// than AT_ONCE_SPAN: the strongest, the last, the first if it feels another way, each capped ("cap") to its share of
/// the span.
pub fn at_once(rules: &Rules, mut sentences: Vec<Sentence>, unders: Vec<Under>, syllable: f64) -> Result<(Vec<Sentence>, Vec<Under>), EngineError> {
    // how long it would take as it is said: each sentence at its feeling's pace, the pauses its feeling's
    let moods = sentences.iter().map(|s| behavior(rules, &s.emotion, s.intensity, None)).collect::<Result<Vec<_>, _>>()?;
    let mut said = Vec::with_capacity(sentences.len());
    for (s, m) in sentences.iter().zip(&moods) {
        let letters = s.text.iter().filter(|c| text::jamo(rules, **c).is_some() || text::py_isalpha(**c)).count();
        said.push(py_div(letters as f64 * syllable, m.speed)?);
    }
    let but_last = sentences.len().saturating_sub(1);
    let rest = |s: &Sentence| if s.end.is_empty() { 0.35 } else { pause_after(rules, &s.end, 0.3) };
    let rests = py_sum(sentences.iter().zip(&moods).take(but_last).map(|(s, m)| rest(s) * m.pause));
    if py_sum(said) + rests <= rules.at_once_span {
        return Ok((sentences, unders));
    }
    let tops = sentences.iter().map(|s| s.emotion.top().map(str::to_string)).collect::<Result<Vec<_>, _>>()?;
    // (one that says its feeling outright: a little stronger)
    let mut strongest: Option<(usize, (f64, f64))> = None;
    for (k, (s, top)) in sentences.iter().zip(&tops).enumerate() {
        let said_out = point_of(rules, &s.text, top).is_some() || (!s.end.contains(&'?') && text::love_end(&s.text));
        let key = (s.intensity + if said_out { rules.at_once_said } else { 0.0 }, s.sure.unwrap_or(0.0));
        // max by (strength, sureness, index): of equals the last
        if strongest.is_none_or(|(_, most)| if key.0 != most.0 { key.0 > most.0 } else { key.1 >= most.1 }) {
            strongest = Some((k, key));
        }
    }
    let (strongest, _) = strongest.ok_or_else(|| input("no sentence to act".into()))?;
    // {strongest, the last} and the first if it feels another way, in order
    let mut keep = vec![strongest, but_last];
    if tops.first() != tops.get(strongest) {
        keep.push(0);
    }
    keep.sort_unstable();
    keep.dedup();
    let cap = (rules.at_once_span - rules.at_once_pause * (keep.len() - 1) as f64) / keep.len() as f64;
    let (mut kept, mut kept_unders) = (Vec::with_capacity(keep.len()), Vec::with_capacity(keep.len()));
    for k in keep {
        let (Some(s), Some(under)) = (sentences.get_mut(k), unders.get(k)) else {
            return Err(input(format!("a line of {} sentences has {} moods under them", sentences.len(), unders.len())));
        };
        s.cap = Some(cap);
        kept.push(s.clone());
        kept_unders.push(under.clone());
    }
    Ok((kept, kept_unders))
}
