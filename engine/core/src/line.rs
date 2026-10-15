//! What a chat's line comes with (the inputs of pipeline/acting.py's parse_line and of a chat file's lines) and the check
//! that the actor can read them: names the rules do not know and numbers that are not finite are errors here, where
//! Python would carry on with them. The messages say what is wrong and where, never the words that were written.
use crate::feeling::Mix;
use crate::rules::Rules;
use crate::EngineError;
use serde::de::Error as _;
use serde::Deserialize;

fn input(message: String) -> EngineError {
    EngineError::Input(message)
}

/// A line's or a beat's "emotion": an emotion's name or a mix of them (acting.as_mix).
#[derive(Debug, Clone, PartialEq)]
pub enum EmotionIn {
    Name(String),
    Mix(Mix),
}

impl<'de> Deserialize<'de> for EmotionIn {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        struct V;
        impl<'de> serde::de::Visitor<'de> for V {
            type Value = EmotionIn;
            fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
                f.write_str("an emotion's name or {emotion: weight}")
            }
            fn visit_str<E: serde::de::Error>(self, name: &str) -> Result<EmotionIn, E> {
                Ok(EmotionIn::Name(name.to_string()))
            }
            fn visit_map<A: serde::de::MapAccess<'de>>(self, map: A) -> Result<EmotionIn, A::Error> {
                Mix::deserialize(serde::de::value::MapAccessDeserializer::new(map)).map(EmotionIn::Mix)
            }
        }
        d.deserialize_any(V)
    }
}

/// A number that, when the key is there, must be one: Python reads a null as given and fails on it later.
fn number<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<f64>, D::Error> {
    f64::deserialize(d).map(Some)
}

/// A classifier's judgement of one sentence (chat_classify.to_line_v2 writes them): the emotion and how strong, a
/// cue (a CUE_TAGS key or "none"), and from the acting model the face and the act (catalog/recipes.json), how sure it
/// was of them, and whether the feeling is held in.
#[derive(Debug, Clone, Default, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BeatIn {
    pub emotion: Option<EmotionIn>,
    /// (absent: 0.7)
    #[serde(default, deserialize_with = "number")]
    pub intensity: Option<f64>,
    pub cue: Option<String>,
    pub face: Option<String>,
    pub act: Option<String>,
    pub sure: Option<f64>,
    pub hold: Option<bool>,
}

/// A feeling the n-th (0-based) sentence holds back ([속마음:...]).
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HiddenIn {
    pub emotion: String,
    pub n: i64,
}

/// How the listener takes a line as it ends.
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReactionIn {
    pub emotion: EmotionIn,
    /// (absent: 0.7)
    #[serde(default, deserialize_with = "number")]
    pub intensity: Option<f64>,
}

/// A chat's line as the actor reads it: who says it, its text (tags in it), and what it is judged by. A key the
/// actor's port does not read (a voice, a speaker of a script without "me") is an error.
#[derive(Debug, Clone, Default, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LineIn {
    pub who: String,
    #[serde(default)]
    pub text: String,
    pub emotion: Option<EmotionIn>,
    pub intensity: Option<f64>,
    /// sentence by sentence; None: a sentence without a judgement keeps the one before
    #[serde(default, deserialize_with = "beats_in")]
    pub beats: Option<Vec<Option<BeatIn>>>,
    pub hidden: Option<HiddenIn>,
    #[serde(default, deserialize_with = "reaction_in")]
    pub reaction: Option<ReactionIn>,
    /// s the line arrived at, in a live chat
    pub at: Option<f64>,
    /// s of no message (acting.clean_wait): every avatar waits and does its idle presets now and then
    pub wait: Option<f64>,
    /// a direction as written (acting.clean_direction): its avatar is told what to do, without words
    pub direct: Option<serde_json::Value>,
    /// a live chat's avatar lets go of a direction it holds till it is released (Chat::release)
    #[serde(skip)]
    pub release: bool,
    /// a live chat's message acted as a part of the one before (Chat: messages that waited their turn, joined): the
    /// line stands in its place and lays nothing
    #[serde(skip)]
    pub joined: bool,
}

/// A line's reaction as it is written (for `#[serde(deserialize_with)]`): Python takes an empty one ({}) for none
/// (`if reaction`), as it takes an empty beat.
pub fn reaction_in<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<ReactionIn>, D::Error> {
    match Option::<serde_json::Map<String, serde_json::Value>>::deserialize(d)? {
        Some(reaction) if !reaction.is_empty() => ReactionIn::deserialize(serde_json::Value::Object(reaction)).map(Some).map_err(D::Error::custom),
        _ => Ok(None),
    }
}

/// A line's beats as they are written (for `#[serde(deserialize_with)]`): Python takes an empty one ({}) for none
/// (`if beats[k]`), and one with any key for a beat, even if it says nothing. So here: None is no beat, Some is one
/// that stands in the place of the beat before.
pub fn beats_in<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<Vec<Option<BeatIn>>>, D::Error> {
    let Some(items) = Option::<Vec<Option<serde_json::Map<String, serde_json::Value>>>>::deserialize(d)? else { return Ok(None) };
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        out.push(match item {
            Some(beat) if !beat.is_empty() => Some(BeatIn::deserialize(serde_json::Value::Object(beat)).map_err(D::Error::custom)?),
            _ => None,
        });
    }
    Ok(Some(out))
}

/// The most bytes of the JSON an app gives a message as its labels.
pub const LABELS_JSON_MAX: usize = 100_000;

/// The labels of a message as an app writes them: the members of a chat file's line but who, text and at.
#[derive(Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
struct LabelsJson {
    emotion: Option<EmotionIn>,
    intensity: Option<f64>,
    #[serde(default, deserialize_with = "beats_in")]
    beats: Option<Vec<Option<BeatIn>>>,
    hidden: Option<HiddenIn>,
    #[serde(default, deserialize_with = "reaction_in")]
    reaction: Option<ReactionIn>,
}

/// A message's labels from JSON: `{"emotion"?, "intensity"?, "beats"?, "hidden"?, "reaction"?}`. An error when the JSON
/// does not parse or has a member a line does not. The message says where it stopped, never what was written (it may
/// hold a user's words); names the rules do not know are found when the message is said (`LineIn::check`).
pub fn labels_from_json(json: &str) -> Result<crate::chat::Labels, EngineError> {
    if json.len() > LABELS_JSON_MAX {
        return Err(input(format!("the labels are longer than {LABELS_JSON_MAX} bytes")));
    }
    let labels: LabelsJson = serde_json::from_str(json).map_err(|e| {
        let kind = match e.classify() {
            serde_json::error::Category::Syntax | serde_json::error::Category::Eof => "is not JSON",
            serde_json::error::Category::Io => "cannot be read",
            serde_json::error::Category::Data => "is not what a line's labels are",
        };
        input(format!("the labels {kind} (line {}, column {})", e.line(), e.column()))
    })?;
    Ok(crate::chat::Labels { emotion: labels.emotion, intensity: labels.intensity, beats: labels.beats, hidden: labels.hidden, reaction: labels.reaction })
}

fn json_number(what: &str, value: f64) -> Result<serde_json::Value, EngineError> {
    serde_json::Number::from_f64(value).map(serde_json::Value::Number).ok_or_else(|| input(format!("{what} is not a finite number")))
}

fn json_emotion(what: &str, emotion: &EmotionIn) -> Result<serde_json::Value, EngineError> {
    Ok(match emotion {
        EmotionIn::Name(name) => serde_json::Value::String(name.clone()),
        EmotionIn::Mix(mix) => {
            let mut weights = serde_json::Map::new();
            for (name, weight) in &mix.0 {
                weights.insert(name.clone(), json_number(what, *weight)?);
            }
            serde_json::Value::Object(weights)
        }
    })
}

/// The inverse of `labels_from_json`: the JSON an app gives `Chat::say` that reads back as these labels (members that
/// are None are left out; a beat that holds nothing is written with a null cue, which keeps it a beat). An error when a
/// number in the labels is not finite (JSON has no such number, and `say` would refuse it).
pub fn labels_to_json(labels: &crate::chat::Labels) -> Result<String, EngineError> {
    use serde_json::{Map, Value};
    let mut out = Map::new();
    if let Some(emotion) = &labels.emotion {
        out.insert("emotion".into(), json_emotion("the line's emotion", emotion)?);
    }
    if let Some(intensity) = labels.intensity {
        out.insert("intensity".into(), json_number("the line's intensity", intensity)?);
    }
    if let Some(beats) = &labels.beats {
        let mut items = Vec::with_capacity(beats.len());
        for beat in beats {
            let Some(beat) = beat else {
                items.push(Value::Null);
                continue;
            };
            let mut item = Map::new();
            if let Some(emotion) = &beat.emotion {
                item.insert("emotion".into(), json_emotion("a beat's emotion", emotion)?);
            }
            if let Some(intensity) = beat.intensity {
                item.insert("intensity".into(), json_number("a beat's intensity", intensity)?);
            }
            if let Some(cue) = &beat.cue {
                item.insert("cue".into(), Value::String(cue.clone()));
            }
            if let Some(face) = &beat.face {
                item.insert("face".into(), Value::String(face.clone()));
            }
            if let Some(act) = &beat.act {
                item.insert("act".into(), Value::String(act.clone()));
            }
            if let Some(sure) = beat.sure {
                item.insert("sure".into(), json_number("a beat's sureness", sure)?);
            }
            if let Some(hold) = beat.hold {
                item.insert("hold".into(), Value::Bool(hold));
            }
            if item.is_empty() {
                item.insert("cue".into(), Value::Null);
            }
            items.push(Value::Object(item));
        }
        out.insert("beats".into(), Value::Array(items));
    }
    if let Some(hidden) = &labels.hidden {
        let mut item = Map::new();
        item.insert("emotion".into(), Value::String(hidden.emotion.clone()));
        item.insert("n".into(), Value::from(hidden.n));
        out.insert("hidden".into(), Value::Object(item));
    }
    if let Some(reaction) = &labels.reaction {
        let mut item = Map::new();
        item.insert("emotion".into(), json_emotion("the reaction's emotion", &reaction.emotion)?);
        if let Some(intensity) = reaction.intensity {
            item.insert("intensity".into(), json_number("the reaction's intensity", intensity)?);
        }
        out.insert("reaction".into(), Value::Object(item));
    }
    Ok(Value::Object(out).to_string())
}

/// An emotion as Python takes it: none when it is None, "" or {} (`if emotion`).
pub(crate) fn given(emotion: Option<&EmotionIn>) -> Option<&EmotionIn> {
    emotion.filter(|e| match e {
        EmotionIn::Name(name) => !name.is_empty(),
        EmotionIn::Mix(mix) => !mix.is_empty(),
    })
}

fn check_number(what: &str, value: Option<f64>) -> Result<(), EngineError> {
    match value {
        Some(v) if !v.is_finite() => Err(input(format!("{what} is not a finite number"))),
        _ => Ok(()),
    }
}

/// (the name is what a model or a file wrote: the error says whose it is, not the name)
fn check_feeling(rules: &Rules, what: &str, name: &str) -> Result<(), EngineError> {
    if rules.labels.get(name).is_some() { Ok(()) } else { Err(input(format!("{what} names an emotion which the rules do not know"))) }
}

fn check_emotion(rules: &Rules, what: &str, emotion: Option<&EmotionIn>) -> Result<(), EngineError> {
    match given(emotion) {
        None => Ok(()),
        Some(EmotionIn::Name(name)) => check_feeling(rules, what, name),
        Some(EmotionIn::Mix(mix)) => {
            for (k, (name, weight)) in mix.0.iter().enumerate() {
                check_feeling(rules, &format!("{what}'s weight {}", k + 1), name)?;
                check_number(&format!("{what}'s weight {}", k + 1), Some(*weight))?;
                if mix.0.iter().take(k).any(|(n, _)| n == name) {
                    return Err(input(format!("{what} names an emotion twice (weight {})", k + 1)));
                }
            }
            Ok(())
        }
    }
}

/// What parse_line is given must be read without a guess: emotions, faces, acts and cues the rules know, numbers
/// that are finite. (Python carries on with a name it does not know: an unknown face, cue or hidden emotion is
/// left out there, an unknown emotion fails later, where its expression is looked up.)
pub(crate) fn check_judgement(
    rules: &Rules,
    emotion: Option<&EmotionIn>,
    intensity: Option<f64>,
    beats: Option<&[Option<BeatIn>]>,
    hidden: Option<&HiddenIn>,
) -> Result<(), EngineError> {
    check_emotion(rules, "the line's emotion", emotion)?;
    check_number("the line's intensity", intensity)?;
    for (k, beat) in beats.unwrap_or(&[]).iter().enumerate() {
        let Some(beat) = beat else { continue };
        let what = format!("beat {k}");
        check_emotion(rules, &format!("{what}'s emotion"), beat.emotion.as_ref())?;
        check_number(&format!("{what}'s intensity"), beat.intensity)?;
        check_number(&format!("{what}'s sureness"), beat.sure)?;
        // (a name that is "" is none given, as an emotion's)
        fn named(name: &Option<String>) -> Option<&str> {
            name.as_deref().filter(|name| !name.is_empty())
        }
        if named(&beat.cue).is_some_and(|cue| cue != "none" && rules.cue_tags.get(cue).is_none()) {
            return Err(input(format!("{what} has a cue which the rules do not know")));
        }
        if named(&beat.face).is_some_and(|face| rules.recipes.faces.get(face).is_none()) {
            return Err(input(format!("{what} has a face which the recipes do not have")));
        }
        if named(&beat.act).is_some_and(|act| act != "none" && rules.recipes.acts.get(act).is_none()) {
            return Err(input(format!("{what} has an act which the recipes do not have")));
        }
    }
    match hidden {
        Some(hidden) => check_feeling(rules, "the hidden feeling", &hidden.emotion),
        None => Ok(()),
    }
}

impl LineIn {
    /// A line that says nothing and is no one's words (a direction, a wait): with_moods passes it by.
    pub fn silent(&self) -> bool {
        self.direct.is_some() || self.wait.is_some() || self.release || self.joined
    }

    /// The line can be acted: every name in it is one the rules know and every number is finite.
    pub fn check(&self, rules: &Rules) -> Result<(), EngineError> {
        if let Some(wait) = self.wait {
            crate::direction::clean_wait(rules, wait)?;
        } else if let Some(direct) = &self.direct {
            crate::direction::Direction::clean(rules, direct)?;
        }
        check_judgement(rules, self.emotion.as_ref(), self.intensity, self.beats.as_deref(), self.hidden.as_ref())?;
        if let Some(reaction) = &self.reaction {
            if given(Some(&reaction.emotion)).is_none() {
                return Err(input("the reaction has no emotion".into()));
            }
            check_emotion(rules, "the reaction's emotion", Some(&reaction.emotion))?;
            check_number("the reaction's intensity", reaction.intensity)?;
        }
        check_number("the line's time", self.at)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::chat::Labels;

    #[test]
    fn labels_written_as_json_read_back_the_same() {
        let labels = Labels {
            emotion: Some(EmotionIn::Mix(Mix(vec![("joy".into(), 0.5), ("calm".into(), 0.25)]))),
            intensity: Some(0.1 + 0.2),
            beats: Some(vec![
                None,
                Some(BeatIn::default()),
                Some(BeatIn { emotion: Some(EmotionIn::Name("joy".into())), intensity: Some(0.7), cue: Some("none".into()), face: Some("calm".into()),
                              act: Some("none".into()), sure: Some(0.998), hold: Some(true) }),
            ]),
            hidden: Some(HiddenIn { emotion: "calm".into(), n: 1 }),
            reaction: Some(ReactionIn { emotion: EmotionIn::Name("joy".into()), intensity: None }),
        };
        let json = labels_to_json(&labels).unwrap();
        assert_eq!(labels_from_json(&json).unwrap(), labels, "{json}");
        assert_eq!(labels_from_json(&labels_to_json(&Labels::default()).unwrap()).unwrap(), Labels::default());
    }

    #[test]
    fn labels_with_a_number_that_is_not_finite_are_not_written() {
        for bad in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            let beat = BeatIn { sure: Some(bad), ..BeatIn::default() };
            assert!(labels_to_json(&Labels { beats: Some(vec![Some(beat)]), ..Labels::default() }).is_err());
            assert!(labels_to_json(&Labels { intensity: Some(bad), ..Labels::default() }).is_err());
        }
    }
}
