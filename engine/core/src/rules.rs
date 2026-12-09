//! The acting rules' data (shared.json "rules", written by engine_bundle.rules_data from pipeline/acting.py): every
//! constant the actor's functions read, under its Python name (`#[serde(rename = "UPPER_NAME")]`) and the same name
//! lowercased as the field. A dict whose order can decide a result (the first match wins, a tie goes to the first,
//! the output is written in order) is an `Ordered`: the file's order is Python's. What is not data (the regexes
//! KEYWORD_GUARDS, LAUGH_RUN, LINK, LOVE_END, NOT_AN_END, TAG and the function GESTURE_BONE...) is under "_notData" in the
//! file and is written again in Rust by the function that uses it.
use crate::bundle::{ActingData, FaceData, Ordered};
use serde::de::Error as _;
use serde::Deserialize;
use std::collections::{BTreeMap, HashSet};

/// A JSON object whose keys are one character each (PAUSE, SHIELD, the vowels' mouths), in file order.
#[derive(Debug, Clone, Default)]
pub struct CharMap<T>(pub Vec<(char, T)>);

impl<T> CharMap<T> {
    pub fn iter(&self) -> impl Iterator<Item = (char, &T)> { self.0.iter().map(|(k, v)| (*k, v)) }
    pub fn get(&self, key: char) -> Option<&T> { self.0.iter().find(|(k, _)| *k == key).map(|(_, v)| v) }
    pub fn len(&self) -> usize { self.0.len() }
    pub fn is_empty(&self) -> bool { self.0.is_empty() }
}

impl<'de, T: Deserialize<'de>> Deserialize<'de> for CharMap<T> {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        let mut out = Vec::new();
        for (key, value) in Ordered::<T>::deserialize(d)?.0 {
            let mut chars = key.chars();
            match (chars.next(), chars.next()) {
                (Some(c), None) => out.push((c, value)),
                _ => return Err(D::Error::custom(format!("the key {key:?} is not one character"))),
            }
        }
        Ok(CharMap(out))
    }
}

/// A JSON object whose keys are whole numbers (Python's int keys, which JSON writes as text: a code point for
/// WIDE_ENDS and UNSHIELD, a level for EMOJI_LEVELS), in file order.
#[derive(Debug, Clone, Default)]
pub struct NumMap<T>(pub Vec<(u32, T)>);

impl<T> NumMap<T> {
    pub fn iter(&self) -> impl Iterator<Item = (u32, &T)> { self.0.iter().map(|(k, v)| (*k, v)) }
    pub fn get(&self, key: u32) -> Option<&T> { self.0.iter().find(|(k, _)| *k == key).map(|(_, v)| v) }
    /// The value of a character's code point.
    pub fn get_char(&self, key: char) -> Option<&T> { self.get(key as u32) }
    pub fn len(&self) -> usize { self.0.len() }
    pub fn is_empty(&self) -> bool { self.0.is_empty() }
}

impl<'de, T: Deserialize<'de>> Deserialize<'de> for NumMap<T> {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        let mut out = Vec::new();
        for (key, value) in Ordered::<T>::deserialize(d)?.0 {
            let n = key.parse::<u32>().map_err(|_| D::Error::custom(format!("the key {key:?} is not a whole number")))?;
            out.push((n, value));
        }
        Ok(NumMap(out))
    }
}

/// How a feeling moves the eyes and the head (acting.Behavior, a frozen dataclass; BEHAVIORS["neutral"] is the base).
#[derive(Debug, Clone, Deserialize)]
pub struct Behavior {
    /// s between blinks (lo, hi)
    pub blink_every: [f64; 2],
    pub blink_len: f64,
    /// s between the eyes' darts (lo, hi)
    pub dart_every: [f64; 2],
    pub dart_size: f64,
    pub look_away: f64,
    /// where the eyes keep to (x, y); None: the listener
    pub look_to: Option<[f64; 2]>,
    pub speed: f64,
    pub mouth: f64,
    pub pause: f64,
    pub head: f64,
    pub tremble: f64,
    pub bob: f64,
    pub breath: f64,
    pub breath_depth: f64,
    pub lean: f64,
}

/// ALIVE: a channel a held face drifts by.
#[derive(Debug, Clone, Deserialize)]
#[serde(from = "(String, f64, bool)")]
pub struct Alive {
    pub channel: String,
    pub amplitude: f64,
    /// the drift only goes up from rest
    pub only_up: bool,
}

impl From<(String, f64, bool)> for Alive {
    fn from((channel, amplitude, only_up): (String, f64, bool)) -> Alive { Alive { channel, amplitude, only_up } }
}

/// A (face, act) pair: SPLIT's value, an emotion as the recipe book writes it.
#[derive(Debug, Clone, PartialEq, Deserialize)]
#[serde(from = "(String, String)")]
pub struct FaceAct {
    pub face: String,
    pub act: String,
}

impl From<(String, String)> for FaceAct {
    fn from((face, act): (String, String)) -> FaceAct { FaceAct { face, act } }
}

/// JOIN: the emotion a (face, act) pair is, the other way round of SPLIT.
#[derive(Debug, Clone, Deserialize)]
#[serde(from = "((String, String), String)")]
pub struct Join {
    pub face: String,
    pub act: String,
    pub feeling: String,
}

impl From<((String, String), String)> for Join {
    fn from(((face, act), feeling): ((String, String), String)) -> Join { Join { face, act, feeling } }
}

/// EMOJI: an emoji's face, act and level (1-3).
#[derive(Debug, Clone, Deserialize)]
#[serde(from = "(String, String, u32)")]
pub struct EmojiFeeling {
    pub face: String,
    pub act: String,
    pub level: u32,
}

impl From<(String, String, u32)> for EmojiFeeling {
    fn from((face, act, level): (String, String, u32)) -> EmojiFeeling { EmojiFeeling { face, act, level } }
}

/// A feeling mapped to a name and a share: LISTEN_AS (the feeling a listener takes it as, how much), GESTURE_FEELINGS
/// (the gesture, the level it is made from), GESTURE_FACES (the feeling added to the body, how much), SETTLE_MOUTH
/// (the mouth channel, how far).
#[derive(Debug, Clone, Deserialize)]
#[serde(from = "(String, f64)")]
pub struct Named {
    pub name: String,
    pub value: f64,
}

impl From<(String, f64)> for Named {
    fn from((name, value): (String, f64)) -> Named { Named { name, value } }
}

/// MARK_CLIPS: the emotion motion a mark is cut from and the parts it shows.
#[derive(Debug, Clone, Deserialize)]
#[serde(from = "(String, Vec<String>)")]
pub struct MarkClip {
    pub motion: String,
    pub parts: Vec<String>,
}

impl From<(String, Vec<String>)> for MarkClip {
    fn from((motion, parts): (String, Vec<String>)) -> MarkClip { MarkClip { motion, parts } }
}

/// QUESTION_FACES: how a kind of question is asked.
#[derive(Debug, Clone, Deserialize)]
#[serde(from = "(Ordered<f64>, f64, f64, f64, f64, f64)")]
pub struct QuestionFace {
    /// the channels of the face and how far (in file order)
    pub face: Ordered<f64>,
    pub tilt: f64,
    pub pitch: f64,
    pub nod: f64,
    pub eyes_y: f64,
    pub lean: f64,
}

impl From<(Ordered<f64>, f64, f64, f64, f64, f64)> for QuestionFace {
    fn from((face, tilt, pitch, nod, eyes_y, lean): (Ordered<f64>, f64, f64, f64, f64, f64)) -> QuestionFace {
        QuestionFace { face, tilt, pitch, nod, eyes_y, lean }
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct RaspberryTimes {
    pub out: f64,
    pub wink: f64,
    pub hold: f64,
    pub open_before_in: f64,
    #[serde(rename = "in")]
    pub in_: f64,
}

/// What a recipe's `held` does while the sentence is said: [layer, channel, value, to a side at random].
#[derive(Debug, Clone, Deserialize)]
#[serde(from = "(String, String, f64, bool)")]
pub struct HeldPart {
    /// "head" or "accent"
    pub layer: String,
    pub channel: String,
    pub value: f64,
    /// to a side at random
    pub sided: bool,
}

impl From<(String, String, f64, bool)> for HeldPart {
    fn from((layer, channel, value, sided): (String, String, f64, bool)) -> HeldPart { HeldPart { layer, channel, value, sided } }
}

/// A recipe face's gaze: where the eyes go while it is felt (None: on the listener) and how much of the time they are
/// away (None: the behavior's own look_away).
#[derive(Debug, Clone, Deserialize)]
pub struct RecipeGaze {
    pub to: Option<[f64; 2]>,
    pub away: Option<f64>,
}

/// The parts of a recipe's face, act or pair (catalog/recipes.json). A part that is absent is None: acting.recipe lays
/// an act's present parts over the face's by key. Keys the engine does not know are an error.
#[derive(Debug, Clone, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RecipeParts {
    pub gaze: Option<RecipeGaze>,
    pub bob: Option<bool>,
    /// [[effect, the level it comes from]]
    pub effects: Option<Vec<(String, f64)>>,
    /// [gesture, the level it is made from]
    pub gesture: Option<(String, f64)>,
    pub glance: Option<f64>,
    pub held: Option<Vec<HeldPart>>,
    pub mark: Option<String>,
    pub motion: Option<String>,
    pub quiet: Option<bool>,
    pub eye_contact: Option<bool>,
    /// "bow"
    pub head: Option<String>,
    pub wink: Option<bool>,
    /// the level from which the tongue comes out and goes back in as the feeling comes on (YUCK_TONGUE)
    pub tongue: Option<f64>,
    /// the face's parts an act takes the place of (None: ACT_MUTES)
    pub mutes: Option<Vec<String>>,
    /// an act's name in Korean, for the studio
    pub label: Option<String>,
    /// false: not one the acting model says yet
    pub model: Option<bool>,
}

/// RECIPES (catalog/recipes.json): what acting.recipe reads. "split" and "emoji" of the file are SPLIT and EMOJI.
#[derive(Debug, Clone, Deserialize)]
pub struct Recipes {
    pub faces: Ordered<RecipeParts>,
    pub acts: Ordered<RecipeParts>,
    #[serde(default)]
    pub pairs: Ordered<RecipeParts>,
    pub bitter_faces: Vec<String>,
}

/// A preset of a direction (catalog/direction_presets.json): its group ("idle" or "event") and the direction as
/// written (acting.clean_direction reads it).
#[derive(Debug, Clone, Deserialize)]
pub struct Preset {
    pub id: String,
    pub group: String,
    pub label: String,
    pub direct: serde_json::Value,
}

/// A gesture's length in frames and the frames its motion's face is on (a gesture without a face has None).
#[derive(Debug, Clone, Deserialize)]
pub struct GestureInfo {
    pub frames: u32,
    #[serde(rename = "faceSpan")]
    pub face_span: Option<[f64; 2]>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct MarkInfo {
    pub frames: u32,
    pub fps: f64,
}

/// The rules the engine's planner runs on. The Python function that reads a constant is the reference for what it means.
#[derive(Debug, Clone, Deserialize)]
pub struct Rules {
    // ---- numbers
    #[serde(rename = "FPS")] pub fps: u32,
    #[serde(rename = "SYLLABLE")] pub syllable: f64,
    #[serde(rename = "READ_SYLLABLE")] pub read_syllable: f64,
    #[serde(rename = "LEAD")] pub lead: f64,
    #[serde(rename = "EASE_IN")] pub ease_in: f64,
    #[serde(rename = "START_REST")] pub start_rest: f64,
    #[serde(rename = "END_REST")] pub end_rest: f64,
    #[serde(rename = "SETTLE_AFTER")] pub settle_after: f64,
    #[serde(rename = "SETTLE_OVER")] pub settle_over: f64,
    #[serde(rename = "SETTLE_TO")] pub settle_to: f64,
    #[serde(rename = "ACCENT_FROM")] pub accent_from: f64,
    #[serde(rename = "AT_ONCE_PAUSE")] pub at_once_pause: f64,
    #[serde(rename = "AT_ONCE_SAID")] pub at_once_said: f64,
    #[serde(rename = "AT_ONCE_SPAN")] pub at_once_span: f64,
    #[serde(rename = "BITTER_BOB")] pub bitter_bob: f64,
    /// s a bitter smile to one side lasts at least from where the laugh comes
    #[serde(rename = "BITTER_HOLD")] pub bitter_hold: f64,
    /// how far a listener's eyes go to the other avatar (gaze x)
    #[serde(rename = "CHAT_LOOK")] pub chat_look: f64,
    #[serde(rename = "COARTICULATE")] pub coarticulate: f64,
    #[serde(rename = "EFFECT_AFTER")] pub effect_after: f64,
    #[serde(rename = "EFFECT_EASE")] pub effect_ease: f64,
    #[serde(rename = "EFFECT_JOIN")] pub effect_join: f64,
    #[serde(rename = "EMOJI_HOLD")] pub emoji_hold: f64,
    #[serde(rename = "GESTURE_LEAD")] pub gesture_lead: f64,
    #[serde(rename = "GESTURE_REST")] pub gesture_rest: f64,
    #[serde(rename = "GESTURE_SMALL_FROM")] pub gesture_small_from: f64,
    #[serde(rename = "GESTURE_SMALL_SIZE")] pub gesture_small_size: f64,
    #[serde(rename = "GIGGLE_OPEN")] pub giggle_open: f64,
    #[serde(rename = "HOLD_FACE")] pub hold_face: f64,
    #[serde(rename = "HOLD_MIN")] pub hold_min: f64,
    /// s both avatars take to go over to waiting when a chat's acting is interrupted (chat.rs: Chat::interrupt_blend)
    #[serde(rename = "INTERRUPT_BLEND")] pub interrupt_blend: f64,
    #[serde(rename = "JOY_BOB")] pub joy_bob: f64,
    #[serde(rename = "JOY_HOP")] pub joy_hop: f64,
    #[serde(rename = "LAUGH_ATTACK")] pub laugh_attack: f64,
    #[serde(rename = "LAUGH_BEAT")] pub laugh_beat: f64,
    #[serde(rename = "LAUGH_BOUNCE_AT")] pub laugh_bounce_at: f64,
    #[serde(rename = "LAUGH_OPEN")] pub laugh_open: f64,
    #[serde(rename = "LAUGH_TOSS")] pub laugh_toss: f64,
    #[serde(rename = "LAUGH_TOSS_AT")] pub laugh_toss_at: f64,
    #[serde(rename = "LEVEL_FULL")] pub level_full: f64,
    #[serde(rename = "LIPS_HOLD")] pub lips_hold: f64,
    #[serde(rename = "MARK_FROM")] pub mark_from: f64,
    #[serde(rename = "MARK_POINT_FROM")] pub mark_point_from: f64,
    #[serde(rename = "MARK_REST")] pub mark_rest: f64,
    #[serde(rename = "MAX_CHANGES")] pub max_changes: usize,
    #[serde(rename = "MICRO_AT")] pub micro_at: f64,
    #[serde(rename = "MOOD_HEARD")] pub mood_heard: f64,
    #[serde(rename = "MOOD_KEEP")] pub mood_keep: f64,
    #[serde(rename = "MOOD_MIN")] pub mood_min: f64,
    #[serde(rename = "MOOD_RULED")] pub mood_ruled: f64,
    #[serde(rename = "MOOD_SHARE")] pub mood_share: f64,
    #[serde(rename = "MOOD_UNDER")] pub mood_under: f64,
    #[serde(rename = "MOUTH_BEAT")] pub mouth_beat: f64,
    #[serde(rename = "MOUTH_BEAT_MAX")] pub mouth_beat_max: f64,
    #[serde(rename = "MOUTH_DIP")] pub mouth_dip: f64,
    #[serde(rename = "MOUTH_PAUSE")] pub mouth_pause: f64,
    #[serde(rename = "MOUTH_PEAK_MIN")] pub mouth_peak_min: f64,
    #[serde(rename = "MOUTH_RISE")] pub mouth_rise: f64,
    #[serde(rename = "MOUTH_SWING")] pub mouth_swing: f64,
    /// head_pitch a nod's keys are taken this many times as (moves::nod_head)
    #[serde(rename = "NOD_GAIN")] pub nod_gain: f64,
    #[serde(rename = "PLAIN_MAX")] pub plain_max: f64,
    #[serde(rename = "QUESTION_FALL")] pub question_fall: f64,
    #[serde(rename = "QUESTION_HOLD")] pub question_hold: f64,
    #[serde(rename = "QUESTION_RISE")] pub question_rise: f64,
    #[serde(rename = "QUIET_FROM")] pub quiet_from: f64,
    #[serde(rename = "QUIET_HOLD")] pub quiet_hold: f64,
    #[serde(rename = "QUIET_PAUSE")] pub quiet_pause: f64,
    #[serde(rename = "QUIET_SLOW")] pub quiet_slow: f64,
    #[serde(rename = "SHAKE_TIP")] pub shake_tip: f64,
    #[serde(rename = "SPEAK_AWAY_FROM")] pub speak_away_from: f64,
    #[serde(rename = "SPEAK_AWAY_MIN")] pub speak_away_min: f64,
    #[serde(rename = "SPEAK_AWAY_SIZE")] pub speak_away_size: f64,
    #[serde(rename = "SPEAK_BACK")] pub speak_back: f64,
    #[serde(rename = "STREAM_LATENCY")] pub stream_latency: f64,
    #[serde(rename = "STREAM_LOOK")] pub stream_look: f64,
    #[serde(rename = "TAKE_FROM")] pub take_from: f64,
    /// s the take starts before the feeling begins to come on (it fades under the change's blink)
    #[serde(rename = "TAKE_LEAD")] pub take_lead: f64,
    /// the chance a sentence with no stressed word beats on one (Stage::vary)
    #[serde(rename = "VARY_BEAT")] pub vary_beat: f64,
    #[serde(rename = "VARY_BEAT_BROW")] pub vary_beat_brow: f64,
    /// syllables a sentence has at least for a beat
    #[serde(rename = "VARY_BEAT_MIN")] pub vary_beat_min: usize,
    #[serde(rename = "VARY_BEAT_NOD")] pub vary_beat_nod: f64,
    /// head_tilt of a sentence's close leaning to a side, × the head's move
    #[serde(rename = "VARY_TILT")] pub vary_tilt: f64,
    /// the chance a sentence makes a large move (VARY_MOVES)
    #[serde(rename = "VARY_MOVE")] pub vary_move: f64,
    /// how far the eyes go in a large look aside
    #[serde(rename = "VARY_LOOK_FAR")] pub vary_look_far: f64,
    /// head_turn per gaze_x of a large look aside, besides the head following the eyes
    #[serde(rename = "VARY_LOOK_HEAD")] pub vary_look_head: f64,
    /// s the head follows the eyes after
    #[serde(rename = "GAZE_FOLLOW_LAG")] pub gaze_follow_lag: f64,
    /// × the actor's own small looks (a glance, a listener's eyes on the other, the eyes away while saying...)
    #[serde(rename = "GAZE_GAIN")] pub gaze_gain: f64,
    /// × the actor's own small moves of the head (moves::grown), HEAD_MAX at most
    #[serde(rename = "HEAD_GAIN")] pub head_gain: f64,
    #[serde(rename = "HEAD_MAX")] pub head_max: f64,
    /// s before a sentence's end its close moves the head from
    #[serde(rename = "CLOSE_FROM")] pub close_from: f64,
    #[serde(rename = "VOICED")] pub voiced: f64,
    #[serde(rename = "WHOLE_MAX")] pub whole_max: usize,
    #[serde(rename = "WHOLE_MIN_P")] pub whole_min_p: f64,
    #[serde(rename = "WHOLE_EASE")] pub whole_ease: f64,
    #[serde(rename = "WHOLE_FACE_MOTIONS")] pub whole_face_motions: Vec<String>,
    #[serde(rename = "WHOLE_FACE_BONES")] pub whole_face_bones: Vec<String>,
    #[serde(rename = "WHOLE_FACE_SKIP")] pub whole_face_skip: Vec<String>,
    /// {a big motion: how strong a sentence must be for it to be played whole}
    #[serde(rename = "WHOLE_FROM")] pub whole_from: Ordered<f64>,
    #[serde(rename = "WINK_OPEN")] pub wink_open: f64,
    #[serde(rename = "WINK_SHUT")] pub wink_shut: f64,
    #[serde(rename = "WORD_STRESS")] pub word_stress: f64,
    /// a blend between eyes of another shape blinks over the change (controls.rs: cover, eyes_differ)
    #[serde(rename = "SWAP_BLINK")] pub swap_blink: f64,
    #[serde(rename = "SWAP_EYE_SHAPES")] pub swap_eye_shapes: Vec<String>,
    #[serde(rename = "SWAP_EYE_PARTS")] pub swap_eye_parts: Vec<String>,
    #[serde(rename = "SWAP_EYE_BONES")] pub swap_eye_bones: Vec<String>,
    // ---- pairs and curves ((time, value) keys, times rising)
    #[serde(rename = "ALIVE_PERIOD")] pub alive_period: [f64; 2],
    #[serde(rename = "ASYM")] pub asym: [f64; 2],
    #[serde(rename = "HOLD_LOOK")] pub hold_look: [f64; 2],
    #[serde(rename = "INTONATION")] pub intonation: [f64; 2],
    #[serde(rename = "LADDER_SPAN")] pub ladder_span: [f64; 2],
    #[serde(rename = "MOOD_FACE")] pub mood_face: [f64; 2],
    #[serde(rename = "BOW")] pub bow: Vec<[f64; 2]>,
    #[serde(rename = "EMPHASIS_PEAK")] pub emphasis_peak: Vec<[f64; 2]>,
    #[serde(rename = "GLANCE")] pub glance: Vec<[f64; 2]>,
    #[serde(rename = "MICRO")] pub micro: Vec<[f64; 2]>,
    #[serde(rename = "NOD")] pub nod: Vec<[f64; 2]>,
    #[serde(rename = "SHAKE")] pub shake: Vec<[f64; 2]>,
    #[serde(rename = "TAKE")] pub take: Vec<[f64; 2]>,
    /// "웩": the mouth open and the tongue out and back in as a face with a recipe's "tongue" comes on, the words
    /// YUCK_HOLD s later (s from the sentence's start)
    #[serde(rename = "YUCK_MOUTH")] pub yuck_mouth: Vec<[f64; 2]>,
    #[serde(rename = "YUCK_TONGUE")] pub yuck_tongue: Vec<[f64; 2]>,
    #[serde(rename = "YUCK_HOLD")] pub yuck_hold: f64,
    /// the large moves' curves from a sentence's close (VARY_MOVES): head_pitch, head_tilt, head_pitch
    #[serde(rename = "VARY_BIG_NOD")] pub vary_big_nod: Vec<[f64; 2]>,
    #[serde(rename = "VARY_TILT_HOLD")] pub vary_tilt_hold: Vec<[f64; 2]>,
    #[serde(rename = "VARY_CHIN_UP")] pub vary_chin_up: Vec<[f64; 2]>,
    /// a large look up and aside, down and back: gaze x (to a side), y; head_tilt (to that side), head_pitch
    #[serde(rename = "VARY_LOOK_UP")] pub vary_look_up: [f64; 4],
    #[serde(rename = "VARY_LOOK_DOWN")] pub vary_look_down: [f64; 4],
    #[serde(rename = "RASPBERRY_TIMES")] pub raspberry_times: RaspberryTimes,
    /// [(how a sentence closes: "nod", "tilt", "double", its share)] (Stage::vary)
    #[serde(rename = "VARY_END")] pub vary_end: Vec<(String, f64)>,
    /// [(where a look aside goes, its gaze_y: None as ever)] (Stage::vary)
    #[serde(rename = "VARY_LOOKS")] pub vary_looks: Vec<(String, Option<f64>)>,
    /// the large moves, in the order a sentence's place allows them ("big_nod", "tilt_hold", "chin_up", "look_aside",
    /// "look_up", "look_down")
    #[serde(rename = "VARY_MOVES")] pub vary_moves: Vec<String>,
    // ---- characters and texts
    /// the 19 initials, the 21 vowels and the 28 finals (none first) of a Hangul syllable, in Unicode's order
    #[serde(rename = "CHOSEONG")] pub choseong: String,
    #[serde(rename = "VOWELS")] pub vowels: String,
    #[serde(rename = "JONGSEONG")] pub jongseong: Vec<String>,
    #[serde(rename = "KEPT_DOT")] pub kept_dot: char,
    #[serde(rename = "LAUGH")] pub laugh: String,
    #[serde(rename = "TAGS_ONLY")] pub tags_only: String,
    /// the consonants said with the lips shut
    #[serde(rename = "LIPS_SHUT")] pub lips_shut: Vec<char>,
    #[serde(rename = "PAUSE")] pub pause: CharMap<f64>,
    #[serde(rename = "SHIELD")] pub shield: CharMap<char>,
    #[serde(rename = "UNSHIELD")] pub unshield: NumMap<char>,
    #[serde(rename = "WIDE_ENDS")] pub wide_ends: NumMap<char>,
    #[serde(rename = "VOWEL_MOUTH")] pub vowel_mouth: CharMap<Ordered<f64>>,
    #[serde(rename = "LATIN_MOUTH")] pub latin_mouth: CharMap<Ordered<f64>>,
    // ---- word lists
    #[serde(rename = "ACT_MUTES")] pub act_mutes: Vec<String>,
    #[serde(rename = "BOW_WORDS")] pub bow_words: Vec<String>,
    #[serde(rename = "EMPHASIS")] pub emphasis: Vec<String>,
    #[serde(rename = "EMPHASIS_ON")] pub emphasis_on: Vec<String>,
    #[serde(rename = "GESTURE_SMALL")] pub gesture_small: Vec<String>,
    /// {a gesture: the faces no rule makes it with}, rated awkward (as chat_classify leaves out the model's)
    #[serde(rename = "GESTURE_SKIP_FACES")] pub gesture_skip_faces: Ordered<Vec<String>>,
    /// the gestures no rule makes (a tag still asks for one)
    #[serde(rename = "GESTURE_LEFT_OUT")] pub gesture_left_out: Vec<String>,
    #[serde(rename = "HEAD_TAGS")] pub head_tags: Vec<String>,
    #[serde(rename = "INTENSIFIERS")] pub intensifiers: Vec<String>,
    #[serde(rename = "LAUGHTER")] pub laughter: Vec<String>,
    #[serde(rename = "MARK_AFTER")] pub mark_after: Vec<String>,
    #[serde(rename = "MASKS")] pub masks: Vec<String>,
    #[serde(rename = "MOUTH_CHANNELS")] pub mouth_channels: Vec<String>,
    #[serde(rename = "NO_WORDS")] pub no_words: Vec<String>,
    #[serde(rename = "PLAIN_FACES")] pub plain_faces: Vec<String>,
    #[serde(rename = "RASPBERRY")] pub raspberry: Vec<String>,
    #[serde(rename = "RECIPE_SHOWN")] pub recipe_shown: Vec<String>,
    #[serde(rename = "TAKE_BEFORE")] pub take_before: Vec<String>,
    #[serde(rename = "TURN_WORDS")] pub turn_words: Vec<String>,
    #[serde(rename = "YES_WORDS")] pub yes_words: Vec<String>,
    // ---- tables (in the file's order)
    #[serde(rename = "ALIVE")] pub alive: Vec<Alive>,
    #[serde(rename = "BEHAVIORS")] pub behaviors: Ordered<Behavior>,
    /// [(smile channel, how far)]: a bitter smile's mouth
    #[serde(rename = "BITTER_SMILE")] pub bitter_smile: Vec<(String, f64)>,
    /// the pairs of feelings that are close (each pair in sorted order)
    #[serde(rename = "CLOSE")] pub close: Vec<[String; 2]>,
    /// the side each avatar of a chat looks to (gaze x: -1 or 1): "me", "other"
    #[serde(rename = "CHAT_SIDES")] pub chat_sides: Ordered<f64>,
    #[serde(rename = "CUE_TAGS")] pub cue_tags: Ordered<String>,
    #[serde(rename = "EMOJI")] pub emoji: Ordered<EmojiFeeling>,
    #[serde(rename = "EMOJI_LEVELS")] pub emoji_levels: NumMap<f64>,
    /// an interjection's face, act and level (1-3, EMOJI_LEVELS), under the spelling it is looked up by
    /// (feeling::interjection_keys)
    #[serde(rename = "INTERJECTIONS")] pub interjections: Ordered<EmojiFeeling>,
    /// the marks around an interjection, not its own
    #[serde(rename = "INTERJECTION_MARKS")] pub interjection_marks: String,
    /// a Japanese end drawn out (えーっ is えっ)
    #[serde(rename = "INTERJECTION_TAILS")] pub interjection_tails: String,
    /// {a vowel: the vowels of the ㅇ syllables after it that only draw it out}
    #[serde(rename = "INTERJECTION_DRAWN")] pub interjection_drawn: Ordered<String>,
    #[serde(rename = "GESTURE_AGREE")] pub gesture_agree: Ordered<Vec<String>>,
    #[serde(rename = "GESTURE_FACES")] pub gesture_faces: Ordered<Named>,
    #[serde(rename = "GESTURE_FEELINGS")] pub gesture_feelings: Ordered<Named>,
    #[serde(rename = "GESTURE_HIDES")] pub gesture_hides: Ordered<Vec<String>>,
    #[serde(rename = "GESTURE_TAGS")] pub gesture_tags: Ordered<String>,
    #[serde(rename = "GESTURE_WORDS")] pub gesture_words: Ordered<Vec<String>>,
    #[serde(rename = "JOIN")] pub join: Vec<Join>,
    #[serde(rename = "KEYWORDS")] pub keywords: Ordered<Vec<String>>,
    #[serde(rename = "LABELS")] pub labels: Ordered<String>,
    #[serde(rename = "LADDER")] pub ladder: Ordered<String>,
    #[serde(rename = "LISTEN_AS")] pub listen_as: Ordered<Named>,
    #[serde(rename = "LOOKS")] pub looks: Ordered<[f64; 2]>,
    #[serde(rename = "MARK_CLIPS")] pub mark_clips: Ordered<MarkClip>,
    #[serde(rename = "MASKED")] pub masked: Ordered<String>,
    #[serde(rename = "QUESTION_FACES")] pub question_faces: Ordered<QuestionFace>,
    #[serde(rename = "QUESTION_FEELS")] pub question_feels: Ordered<String>,
    #[serde(rename = "QUESTION_WORDS")] pub question_words: Ordered<Vec<String>>,
    #[serde(rename = "REGION_LAG")] pub region_lag: Ordered<f64>,
    #[serde(rename = "RECIPES")] pub recipes: Recipes,
    #[serde(rename = "SETTLE_MOUTH")] pub settle_mouth: Ordered<Named>,
    #[serde(rename = "SPLIT")] pub split: Ordered<FaceAct>,
    #[serde(rename = "TAG_EMOTIONS")] pub tag_emotions: Ordered<String>,
    // ---- the acting model (pipeline/chat_classify.py): what it is asked and how its answers are read
    #[serde(rename = "PROMPT_V4")] pub prompt_v4: String,
    /// the instructions of a v6 model (a gesture after the level)
    #[serde(rename = "PROMPT_V6")] pub prompt_v6: String,
    /// the gestures of a v6 model the actor takes (CUE_TAGS keys): the others people rated wrong (chat_classify.kept_cue)
    #[serde(rename = "CUE_ALLOW")] pub cue_allow: Vec<String>,
    /// {a gesture: the faces it is not taken with}
    #[serde(rename = "CUE_SKIP_FACES")] pub cue_skip_faces: BTreeMap<String, Vec<String>>,
    /// the faces a beat's label can name, in the grammar's order
    #[serde(rename = "FACES")] pub faces: Vec<String>,
    /// the acts, the first "none" (no act written)
    #[serde(rename = "ACTS")] pub acts: Vec<String>,
    /// the categories of a filtered message, the last "none"
    #[serde(rename = "CATEGORIES")] pub categories: Vec<String>,
    /// the word that ends a label of a feeling held in
    #[serde(rename = "HOLD")] pub hold: String,
    /// the most sentences of a message the model is asked about
    #[serde(rename = "MAX_BEATS")] pub max_beats: usize,
    /// the most messages before this one the model sees
    #[serde(rename = "CONTEXT_MAX")] pub context_max: usize,
    /// who said a message before: the one sending this one, the other
    #[serde(rename = "ME")] pub me: String,
    #[serde(rename = "OTHER")] pub other: String,
    /// the emotion an act is when no (face, act) pair of JOIN is
    #[serde(rename = "ACT_FEEL")] pub act_feel: Ordered<String>,
    /// how strong a beat the model is unsure of is worn
    #[serde(rename = "PLAIN_LEVEL")] pub plain_level: f64,
    /// how strong a level 1 to 3 of the model is
    #[serde(rename = "V2_LEVELS")] pub v2_levels: NumMap<f64>,
    /// a face the model is less sure of than this: worn mildly (or the emoji's)
    #[serde(rename = "FACE_MIN_P")] pub face_min_p: f64,
    #[serde(rename = "FACE_MIN_P_FOR")] pub face_min_p_for: BTreeMap<String, f64>,
    /// a sentence the model is less sure of than this after the talk before is asked again alone (judge::alone_request)
    #[serde(rename = "TALK_UNSURE")] pub talk_unsure: f64,
    /// ...and read as alone where the model is at least this sure of it (judge::read_with_alone)
    #[serde(rename = "ALONE_SURE")] pub alone_sure: f64,
    /// the emotions the model's hidden feeling can be
    #[serde(rename = "FEELS")] pub feels: Vec<String>,
    // ---- directions and waiting (a line {"direct"} or {"wait"}: acting.clean_direction, direction_span, idle_picks)
    /// a place to look by its name (gaze x, y)
    #[serde(rename = "DIRECT_LOOKS")] pub direct_looks: Ordered<[f64; 2]>,
    /// a place to look: the other avatar
    #[serde(rename = "DIRECT_OTHER")] pub direct_other: String,
    /// a hold with no end of its own: held till the app releases it
    #[serde(rename = "DIRECT_OPEN")] pub direct_open: String,
    #[serde(rename = "DIRECT_LEVEL")] pub direct_level: f64,
    #[serde(rename = "DIRECT_EACH")] pub direct_each: f64,
    #[serde(rename = "DIRECT_SHIFT")] pub direct_shift: f64,
    #[serde(rename = "DIRECT_VARY")] pub direct_vary: [f64; 2],
    #[serde(rename = "DIRECT_BLINK_FROM")] pub direct_blink_from: f64,
    #[serde(rename = "DIRECT_EACH_RANGE")] pub direct_each_range: [f64; 2],
    #[serde(rename = "DIRECT_HOLD_RANGE")] pub direct_hold_range: [f64; 2],
    #[serde(rename = "DIRECT_PLACES")] pub direct_places: usize,
    #[serde(rename = "DIRECT_HEADS")] pub direct_heads: Vec<String>,
    #[serde(rename = "DIRECT_TILT")] pub direct_tilt: f64,
    #[serde(rename = "DIRECT_TILT_HOLD")] pub direct_tilt_hold: f64,
    /// s each move of the head takes (nod, shake, bow, tilt)
    #[serde(rename = "DIRECT_HEAD_LENGTHS")] pub direct_head_lengths: Ordered<f64>,
    #[serde(rename = "DIRECT_HEAD_GAP")] pub direct_head_gap: f64,
    #[serde(rename = "DIRECT_HEAD_MOVES")] pub direct_head_moves: usize,
    /// what a direction may name as its gesture: a tag's, or an emotion motion played whole
    #[serde(rename = "DIRECT_GESTURES")] pub direct_gestures: Vec<String>,
    /// catalog/direction_presets.json: idle (what an avatar does while it waits) and event (what an app directs)
    #[serde(rename = "DIRECT_PRESETS")] pub direct_presets: Vec<Preset>,
    #[serde(rename = "WAIT_RANGE")] pub wait_range: [f64; 2],
    #[serde(rename = "IDLE_FIRST")] pub idle_first: [f64; 2],
    #[serde(rename = "IDLE_GAP")] pub idle_gap: [f64; 2],
    #[serde(rename = "IDLE_RECENT")] pub idle_recent: usize,
    #[serde(rename = "IDLE_END")] pub idle_end: f64,
    #[serde(rename = "IDLE_BLINK_EVERY")] pub idle_blink_every: [f64; 2],
    #[serde(rename = "IDLE_BLINK_LEN")] pub idle_blink_len: f64,
    // ---- what the exporter measured (engine_bundle.rules_data)
    #[serde(rename = "gestureInfo")] pub gesture_info: Ordered<GestureInfo>,
    #[serde(rename = "markInfo")] pub mark_info: Ordered<MarkInfo>,
    /// the effects that hide parts of the face
    #[serde(rename = "effectHides")] pub effect_hides: Vec<String>,
    /// every effect a direction may name (rig_pose.EFFECTS), and the groups of which it may name one
    #[serde(rename = "effectNames")] pub effect_names: Vec<String>,
    #[serde(rename = "effectExclusive")] pub effect_exclusive: Vec<Vec<String>>,
    /// acting.LABELS' keys: the expressions a sentence can have
    pub expressions: Vec<String>,
}

fn at_least(name: &str, v: f64, lo: f64) -> Result<(), String> {
    if v >= lo { Ok(()) } else { Err(format!("rules.{name} is {v}, below {lo}")) }
}

fn above_zero(name: &str, v: f64) -> Result<(), String> {
    if v > 0.0 { Ok(()) } else { Err(format!("rules.{name} must be above 0")) }
}

fn low_high(name: &str, r: &[f64; 2]) -> Result<(), String> {
    if r[0] <= r[1] { Ok(()) } else { Err(format!("rules.{name} has its low {} above its high {}", r[0], r[1])) }
}

fn curve(name: &str, keys: &[[f64; 2]]) -> Result<(), String> {
    if keys.is_empty() {
        return Err(format!("rules.{name} has no keys"));
    }
    // (strictly rising: the curves are interpolated by dividing by the time between two keys)
    if keys.windows(2).any(|w| w[0][0] >= w[1][0]) {
        return Err(format!("rules.{name} has its times out of order or twice the same"));
    }
    Ok(())
}

impl Rules {
    /// The data must hold what the planner reads, so that no sentence can make it fail: numbers it divides by above 0,
    /// intervals low <= high, curves in time order, and every feeling, gesture, mark, effect and channel it names
    /// in the face and acting data. The messages name the key.
    pub fn check(&self, face: &FaceData, acting: &ActingData) -> Result<(), String> {
        let feelings: HashSet<&str> = face.expressions.keys().map(String::as_str).chain(["neutral"]).collect();
        let feeling = |key: &str, name: &str| -> Result<(), String> {
            if feelings.contains(name) { Ok(()) } else { Err(format!("rules.{key} names the feeling {name}, which the face data lacks")) }
        };
        let gesture = |key: &str, name: &str| -> Result<(), String> {
            if acting.gestures.contains_key(name) { Ok(()) } else { Err(format!("rules.{key} names the gesture {name}, which the acting data lacks")) }
        };
        let mark = |key: &str, name: &str| -> Result<(), String> {
            if acting.marks.contains_key(name) { Ok(()) } else { Err(format!("rules.{key} names the mark {name}, which the acting data lacks")) }
        };
        let channel = |key: &str, name: &str| -> Result<(), String> {
            if face.channels.iter().any(|c| c.name == name) { Ok(()) } else { Err(format!("rules.{key} names the channel {name}, which the face data lacks")) }
        };

        // numbers: a time or a share is not negative, what is divided by is above 0
        above_zero("FPS", self.fps as f64)?;
        for (name, v) in [("SYLLABLE", self.syllable), ("READ_SYLLABLE", self.read_syllable), ("LEVEL_FULL", self.level_full),
                          ("EFFECT_EASE", self.effect_ease), ("INTERRUPT_BLEND", self.interrupt_blend), ("SWAP_BLINK", self.swap_blink)] {
            above_zero(name, v)?;
        }
        // (an app gives it to play_blended, which takes 0 to MAX_BLEND s)
        if self.interrupt_blend > crate::MAX_BLEND {
            return Err(format!("rules.INTERRUPT_BLEND is above the longest blend ({} s)", crate::MAX_BLEND));
        }
        for (name, v) in [("LEAD", self.lead), ("EASE_IN", self.ease_in), ("START_REST", self.start_rest), ("END_REST", self.end_rest),
            ("SETTLE_AFTER", self.settle_after), ("SETTLE_OVER", self.settle_over), ("SETTLE_TO", self.settle_to),
            ("ACCENT_FROM", self.accent_from), ("AT_ONCE_PAUSE", self.at_once_pause), ("AT_ONCE_SAID", self.at_once_said),
            ("AT_ONCE_SPAN", self.at_once_span), ("BITTER_BOB", self.bitter_bob), ("BITTER_HOLD", self.bitter_hold), ("COARTICULATE", self.coarticulate),
            ("EFFECT_AFTER", self.effect_after), ("EFFECT_JOIN", self.effect_join), ("EMOJI_HOLD", self.emoji_hold),
            ("GESTURE_LEAD", self.gesture_lead), ("GESTURE_REST", self.gesture_rest), ("GESTURE_SMALL_FROM", self.gesture_small_from),
            ("GESTURE_SMALL_SIZE", self.gesture_small_size), ("GIGGLE_OPEN", self.giggle_open), ("HOLD_FACE", self.hold_face),
            ("HOLD_MIN", self.hold_min), ("JOY_BOB", self.joy_bob), ("JOY_HOP", self.joy_hop), ("LAUGH_ATTACK", self.laugh_attack),
            ("LAUGH_BEAT", self.laugh_beat), ("LAUGH_BOUNCE_AT", self.laugh_bounce_at), ("LAUGH_OPEN", self.laugh_open),
            ("LAUGH_TOSS", self.laugh_toss), ("LAUGH_TOSS_AT", self.laugh_toss_at), ("LIPS_HOLD", self.lips_hold),
            ("MARK_FROM", self.mark_from), ("MARK_POINT_FROM", self.mark_point_from), ("MARK_REST", self.mark_rest),
            ("MICRO_AT", self.micro_at), ("MOOD_HEARD", self.mood_heard), ("MOOD_KEEP", self.mood_keep), ("MOOD_MIN", self.mood_min),
            ("MOOD_RULED", self.mood_ruled), ("MOOD_SHARE", self.mood_share), ("MOOD_UNDER", self.mood_under),
            ("MOUTH_BEAT", self.mouth_beat), ("MOUTH_BEAT_MAX", self.mouth_beat_max), ("MOUTH_DIP", self.mouth_dip),
            ("MOUTH_PAUSE", self.mouth_pause), ("MOUTH_PEAK_MIN", self.mouth_peak_min), ("MOUTH_RISE", self.mouth_rise),
            ("MOUTH_SWING", self.mouth_swing), ("NOD_GAIN", self.nod_gain), ("PLAIN_MAX", self.plain_max), ("QUESTION_FALL", self.question_fall),
            ("QUESTION_HOLD", self.question_hold), ("QUESTION_RISE", self.question_rise), ("QUIET_FROM", self.quiet_from),
            ("QUIET_HOLD", self.quiet_hold), ("QUIET_PAUSE", self.quiet_pause), ("QUIET_SLOW", self.quiet_slow),
            ("SHAKE_TIP", self.shake_tip), ("SPEAK_AWAY_FROM", self.speak_away_from), ("SPEAK_AWAY_MIN", self.speak_away_min),
            ("SPEAK_AWAY_SIZE", self.speak_away_size), ("SPEAK_BACK", self.speak_back), ("STREAM_LATENCY", self.stream_latency),
            ("STREAM_LOOK", self.stream_look), ("TAKE_FROM", self.take_from), ("TAKE_LEAD", self.take_lead), ("VARY_BEAT", self.vary_beat),
            ("VARY_BEAT_BROW", self.vary_beat_brow), ("VARY_BEAT_NOD", self.vary_beat_nod), ("VARY_TILT", self.vary_tilt),
            ("VARY_MOVE", self.vary_move), ("VARY_LOOK_FAR", self.vary_look_far), ("VARY_LOOK_HEAD", self.vary_look_head),
            ("GAZE_FOLLOW_LAG", self.gaze_follow_lag), ("GAZE_GAIN", self.gaze_gain), ("HEAD_GAIN", self.head_gain),
            ("HEAD_MAX", self.head_max), ("CLOSE_FROM", self.close_from), ("VOICED", self.voiced),
            ("WHOLE_MIN_P", self.whole_min_p), ("WHOLE_EASE", self.whole_ease), ("WINK_OPEN", self.wink_open), ("WINK_SHUT", self.wink_shut),
            ("WORD_STRESS", self.word_stress), ("RASPBERRY_TIMES.out", self.raspberry_times.out),
            ("RASPBERRY_TIMES.wink", self.raspberry_times.wink), ("RASPBERRY_TIMES.hold", self.raspberry_times.hold),
            ("RASPBERRY_TIMES.open_before_in", self.raspberry_times.open_before_in), ("RASPBERRY_TIMES.in", self.raspberry_times.in_)] {
            at_least(name, v, 0.0)?;
        }
        above_zero("ALIVE_PERIOD", self.alive_period[0])?;
        // (ladder divides by the width of the span)
        if self.ladder_span[0] >= self.ladder_span[1] {
            return Err("rules.LADDER_SPAN must have its low below its high".into());
        }
        for (name, r) in [("ALIVE_PERIOD", &self.alive_period), ("ASYM", &self.asym), ("LADDER_SPAN", &self.ladder_span),
                          ("MOOD_FACE", &self.mood_face)] {
            low_high(name, r)?;
        }
        for (name, keys) in [("BOW", &self.bow), ("EMPHASIS_PEAK", &self.emphasis_peak), ("GLANCE", &self.glance),
                             ("MICRO", &self.micro), ("NOD", &self.nod), ("SHAKE", &self.shake), ("TAKE", &self.take), ("YUCK_MOUTH", &self.yuck_mouth), ("YUCK_TONGUE", &self.yuck_tongue),
                             ("VARY_BIG_NOD", &self.vary_big_nod), ("VARY_TILT_HOLD", &self.vary_tilt_hold),
                             ("VARY_CHIN_UP", &self.vary_chin_up)] {
            curve(name, keys)?;
        }
        // (the large moves: the ones the actor makes, each once)
        let known = ["big_nod", "tilt_hold", "chin_up", "look_aside", "look_up", "look_down"];
        if self.vary_moves.len() != known.len() || known.iter().any(|m| !self.vary_moves.iter().any(|v| v == m)) {
            return Err(format!("rules.VARY_MOVES must be {known:?} in some order"));
        }
        if self.vary_look_up.iter().chain(&self.vary_look_down).any(|v| !v.is_finite()) || self.vary_look_far <= 0.0 {
            return Err("rules.VARY_LOOK_UP, VARY_LOOK_DOWN and VARY_LOOK_FAR must be numbers (VARY_LOOK_FAR above 0)".into());
        }
        // (the variation's moves: some to draw from, each a share; the looks' heights finite)
        if self.vary_end.is_empty() || self.vary_looks.is_empty() {
            return Err("rules.VARY_END and VARY_LOOKS must each have a move".into());
        }
        for (how, share) in &self.vary_end {
            if !["nod", "tilt", "double"].contains(&how.as_str()) {
                return Err(format!("rules.VARY_END has an unknown move: {how}"));
            }
            at_least("VARY_END", *share, 0.0)?;
        }
        if self.vary_looks.iter().any(|(_, y)| y.is_some_and(|y| !y.is_finite())) {
            return Err("rules.VARY_LOOKS has a height that is not a number".into());
        }

        // the behaviors: a base to blend from, and no zero to divide by
        if self.behaviors.get("neutral").is_none() {
            return Err("rules.BEHAVIORS has no neutral".into());
        }
        for (name, b) in self.behaviors.iter() {
            feeling("BEHAVIORS", name)?;
            above_zero(&format!("BEHAVIORS.{name}.blink_every"), b.blink_every[0])?;
            above_zero(&format!("BEHAVIORS.{name}.speed"), b.speed)?;
            above_zero(&format!("BEHAVIORS.{name}.breath"), b.breath)?;
            low_high(&format!("BEHAVIORS.{name}.blink_every"), &b.blink_every)?;
            low_high(&format!("BEHAVIORS.{name}.dart_every"), &b.dart_every)?;
            at_least(&format!("BEHAVIORS.{name}.dart_every"), b.dart_every[0], 0.0)?;
        }

        // the feelings, gestures, marks and effects the tables name
        if self.split.get("neutral").is_none() {
            return Err("rules.SPLIT has no neutral".into());
        }
        // (a sentence's feeling is acted by its face and act: every one a sentence can have, and the rest face)
        for name in self.expressions.iter().map(String::as_str).chain(["neutral"]) {
            if self.split.get(name).is_none() {
                return Err(format!("rules.SPLIT has no face and act for {name}"));
            }
        }
        for (name, fa) in self.split.iter() {
            feeling("SPLIT", name)?;
            if self.recipes.faces.get(&fa.face).is_none() {
                return Err(format!("rules.SPLIT gives {name} the face {}, which RECIPES lacks", fa.face));
            }
            if fa.act != "none" && self.recipes.acts.get(&fa.act).is_none() {
                return Err(format!("rules.SPLIT gives {name} the act {}, which RECIPES lacks", fa.act));
            }
        }
        for (name, e) in self.emoji.iter() {
            if self.recipes.faces.get(&e.face).is_none() {
                return Err(format!("rules.EMOJI gives {name} the face {}, which RECIPES lacks", e.face));
            }
            if !["none", "nod"].contains(&e.act.as_str()) && self.recipes.acts.get(&e.act).is_none() {
                return Err(format!("rules.EMOJI gives {name} the act {}, which RECIPES lacks", e.act));
            }
            if self.emoji_levels.get(e.level).is_none() {
                return Err(format!("rules.EMOJI gives {name} the level {}, which EMOJI_LEVELS lacks", e.level));
            }
            // (an emoji's face and act that are no emotion of their own are the face's: acting.parse_line)
            if !self.join.iter().any(|j| j.face == e.face && j.act == "none") {
                return Err(format!("rules.EMOJI gives {name} the face {}, which JOIN has no emotion for", e.face));
            }
        }
        if self.emoji_levels.get(3).is_none() {
            return Err("rules.EMOJI_LEVELS has no level 3 (an emoji written three times)".into());
        }
        for (name, e) in self.interjections.iter() {
            if self.recipes.faces.get(&e.face).is_none() {
                return Err(format!("rules.INTERJECTIONS gives {name} the face {}, which RECIPES lacks", e.face));
            }
            if e.act != "none" && self.recipes.acts.get(&e.act).is_none() {
                return Err(format!("rules.INTERJECTIONS gives {name} the act {}, which RECIPES lacks", e.act));
            }
            if self.emoji_levels.get(e.level).is_none() {
                return Err(format!("rules.INTERJECTIONS gives {name} the level {}, which EMOJI_LEVELS lacks", e.level));
            }
            if !self.join.iter().any(|j| j.face == e.face && j.act == "none") {
                return Err(format!("rules.INTERJECTIONS gives {name} the face {}, which JOIN has no emotion for", e.face));
            }
        }
        // a Hangul syllable is split by counting: 19 initials x 21 vowels x 28 finals (acting.jamo)
        for (name, n, want) in [("CHOSEONG", self.choseong.chars().count(), 19), ("VOWELS", self.vowels.chars().count(), 21),
                                ("JONGSEONG", self.jongseong.len(), 28)] {
            if n != want {
                return Err(format!("rules.{name} has {n} letters, not {want}"));
            }
        }
        for j in &self.join {
            feeling("JOIN", &j.feeling)?;
        }
        for (k, v) in self.ladder.iter() {
            feeling("LADDER", k)?;
            feeling("LADDER", v)?;
        }
        for pair in &self.close {
            pair.iter().try_for_each(|f| feeling("CLOSE", f))?;
        }
        for (k, v) in self.listen_as.iter() {
            feeling("LISTEN_AS", k)?;
            feeling("LISTEN_AS", &v.name)?;
        }
        for (k, v) in self.masked.iter() {
            feeling("MASKED", k)?;
            feeling("MASKED", v)?;
        }
        for (k, v) in self.settle_mouth.iter() {
            feeling("SETTLE_MOUTH", k)?;
            channel("SETTLE_MOUTH", &v.name)?;
        }
        for (k, _) in self.keywords.iter() {
            feeling("KEYWORDS", k)?;
        }
        for (_, v) in self.tag_emotions.iter() {
            feeling("TAG_EMOTIONS", v)?;
        }
        for name in self.take_before.iter().chain(&self.plain_faces) {
            feeling("TAKE_BEFORE/PLAIN_FACES", name)?;
        }
        for name in self.labels.iter().map(|(k, _)| k).chain(&self.expressions) {
            feeling("LABELS", name)?;
        }
        for (g, fs) in self.gesture_agree.iter() {
            gesture("GESTURE_AGREE", g)?;
            fs.iter().try_for_each(|f| feeling("GESTURE_AGREE", f))?;
        }
        for (f, g) in self.gesture_feelings.iter() {
            feeling("GESTURE_FEELINGS", f)?;
            gesture("GESTURE_FEELINGS", &g.name)?;
        }
        for (g, f) in self.gesture_faces.iter() {
            gesture("GESTURE_FACES", g)?;
            feeling("GESTURE_FACES", &f.name)?;
        }
        for (g, _) in self.gesture_hides.iter().chain(self.gesture_words.iter()) {
            gesture("GESTURE_HIDES/GESTURE_WORDS", g)?;
        }
        for (_, g) in self.gesture_tags.iter() {
            gesture("GESTURE_TAGS", g)?;
        }
        for g in &self.direct_gestures {
            gesture("DIRECT_GESTURES", g)?;
        }
        for g in &self.gesture_small {
            gesture("GESTURE_SMALL", g)?;
        }
        for (g, _) in self.gesture_skip_faces.iter() {
            gesture("GESTURE_SKIP_FACES", g)?;
        }
        for g in &self.gesture_left_out {
            gesture("GESTURE_LEFT_OUT", g)?;
        }
        for (m, clip) in self.mark_clips.iter() {
            mark("MARK_CLIPS", m)?;
            gesture("MARK_CLIPS", &clip.motion)?;
        }
        for m in &self.mark_after {
            mark("MARK_AFTER", m)?;
        }
        for e in &self.effect_hides {
            if !acting.effects.contains_key(e) {
                return Err(format!("rules.effectHides names the effect {e}, which the acting data lacks"));
            }
        }

        // the questions: the four kinds the planner returns
        for kind in ["curious", "plead", "challenge", "surprise"] {
            if self.question_faces.get(kind).is_none() {
                return Err(format!("rules.QUESTION_FACES has no {kind}"));
            }
        }
        for (kind, q) in self.question_faces.iter() {
            q.face.iter().try_for_each(|(ch, _)| channel(&format!("QUESTION_FACES.{kind}"), ch))?;
        }
        for kind in self.question_feels.iter().map(|(_, v)| v).chain(self.question_words.iter().map(|(k, _)| k)) {
            if self.question_faces.get(kind).is_none() {
                return Err(format!("rules.QUESTION_FEELS/QUESTION_WORDS names the kind {kind}, which QUESTION_FACES lacks"));
            }
        }
        for (f, _) in self.question_feels.iter() {
            feeling("QUESTION_FEELS", f)?;
        }

        // the mouth and the drifts name channels of the face
        self.mouth_channels.iter().try_for_each(|c| channel("MOUTH_CHANNELS", c))?;
        self.alive.iter().try_for_each(|a| channel("ALIVE", &a.channel))?;
        self.bitter_smile.iter().try_for_each(|(c, _)| channel("BITTER_SMILE", c))?;
        for (_, shape) in self.vowel_mouth.iter().chain(self.latin_mouth.iter()) {
            shape.iter().try_for_each(|(c, _)| channel("VOWEL_MOUTH/LATIN_MOUTH", c))?;
        }

        // the recipes
        self.recipes.bitter_faces.iter().try_for_each(|f| feeling("RECIPES.bitter_faces", f))?;
        for (name, parts) in self.recipes.faces.iter() {
            feeling("RECIPES.faces", name)?;
            self.check_parts(&format!("RECIPES.faces.{name}"), parts, acting, &gesture, &mark, &channel)?;
        }
        for (name, parts) in self.recipes.acts.iter() {
            self.check_parts(&format!("RECIPES.acts.{name}"), parts, acting, &gesture, &mark, &channel)?;
        }
        for (name, parts) in self.recipes.pairs.iter() {
            match name.split_once(',') {
                Some((f, a)) if self.recipes.faces.get(f).is_some() && self.recipes.acts.get(a).is_some() => {}
                _ => return Err(format!("rules.RECIPES.pairs key {name} is not a face and an act of the recipes")),
            }
            self.check_parts(&format!("RECIPES.pairs.{name}"), parts, acting, &gesture, &mark, &channel)?;
        }

        // what the exporter measured is what the acting data holds
        let same = |what: &str, mine: Vec<&String>, theirs: Vec<&String>| -> Result<(), String> {
            let a: HashSet<&String> = mine.into_iter().collect();
            let b: HashSet<&String> = theirs.into_iter().collect();
            if a == b { Ok(()) } else { Err(format!("rules.{what} and the acting data do not have the same names")) }
        };
        same("gestureInfo", self.gesture_info.iter().map(|(k, _)| k).collect(), acting.gestures.keys().collect())?;
        same("markInfo", self.mark_info.iter().map(|(k, _)| k).collect(), acting.marks.keys().collect())?;
        for (name, g) in self.gesture_info.iter() {
            above_zero(&format!("gestureInfo.{name}.frames"), g.frames as f64)?;
            if let Some(span) = g.face_span {
                if !(0.0 <= span[0] && span[0] <= span[1] && span[1] <= g.frames as f64) {
                    return Err(format!("rules.gestureInfo.{name}.faceSpan is not inside its {} frames", g.frames));
                }
            }
        }
        for (name, m) in self.mark_info.iter() {
            above_zero(&format!("markInfo.{name}.frames"), m.frames as f64)?;
            above_zero(&format!("markInfo.{name}.fps"), m.fps)?;
        }

        // what the actor reads while it lays a line (actor::perform): none of it may be missing when a sentence asks
        for name in self.gesture_faces.iter().map(|(name, _)| name).chain(self.gesture_hides.iter().map(|(name, _)| name)) {
            if self.gesture_info.get(name).is_none_or(|g| g.face_span.is_none()) {
                return Err(format!("rules.gestureInfo.{name} has no faceSpan (GESTURE_FACES and GESTURE_HIDES go by it)"));
            }
        }
        if self.gesture_agree.get("thanks").is_none() {
            return Err("rules.GESTURE_AGREE has no thanks (the heart sent on a confession)".into());
        }
        for region in &self.emphasis_on {
            if self.region_lag.get(region).is_none() {
                return Err(format!("rules.EMPHASIS_ON names the region {region}, which REGION_LAG lacks"));
            }
        }
        if self.micro_at >= 1.0 {
            return Err("rules.MICRO_AT must be below 1 (a share of the way through a sentence)".into());
        }
        if self.pause.get(',').is_none() {
            return Err("rules.PAUSE has no comma".into());
        }
        // a chat's two avatars (actor::perform_chat), each looking to a side
        for who in ["me", "other"] {
            if !self.chat_sides.get(who).is_some_and(|side| side.is_finite()) {
                return Err(format!("rules.CHAT_SIDES has no side for {who}"));
            }
        }
        if !self.chat_look.is_finite() {
            return Err("rules.CHAT_LOOK is not a number".into());
        }
        self.check_judge(&feeling)
    }

    /// What judge::request and judge::read lean on: the words of the model's answer are ones its grammar and its lines
    /// can carry, every face and act it can name is one the recipes have and JOIN joins, and its numbers are numbers.
    fn check_judge(&self, feeling: &dyn Fn(&str, &str) -> Result<(), String>) -> Result<(), String> {
        // (a word is written into the grammar between quotes and into a line of comma-separated parts)
        let word = |key: &str, w: &str| -> Result<(), String> {
            if !w.is_empty() && w.chars().all(|c| c.is_ascii_alphanumeric() || c == '_') {
                Ok(())
            } else {
                Err(format!("rules.{key} has a word which is not letters, digits and underscores"))
            }
        };
        if self.prompt_v4.trim().is_empty() || self.prompt_v6.trim().is_empty() {
            return Err("rules.PROMPT_V4 or rules.PROMPT_V6 is empty".into());
        }
        if self.me.trim().is_empty() || self.other.trim().is_empty() || self.me == self.other {
            return Err("rules.ME and rules.OTHER must be two different names".into());
        }
        if self.max_beats < 1 || self.context_max < 1 {
            return Err("rules.MAX_BEATS and rules.CONTEXT_MAX must be at least 1".into());
        }
        // (the grammar's levels are [1-3] and its hidden n is a single digit)
        if self.max_beats > 9 {
            return Err("rules.MAX_BEATS is above 9 (the grammar writes the hidden sentence as a digit)".into());
        }
        for (key, words) in [("FACES", &self.faces), ("ACTS", &self.acts), ("CATEGORIES", &self.categories)] {
            if words.is_empty() {
                return Err(format!("rules.{key} is empty"));
            }
            words.iter().try_for_each(|w| word(key, w))?;
            if words.iter().enumerate().any(|(k, w)| words[..k].contains(w)) {
                return Err(format!("rules.{key} names a word twice"));
            }
        }
        word("HOLD", &self.hold)?;
        if self.acts[0] != "none" || self.categories.last().map(String::as_str) != Some("none") {
            return Err("rules.ACTS must begin with none and rules.CATEGORIES end with it".into());
        }
        if self.faces.contains(&self.hold) || self.acts.contains(&self.hold) || self.categories.contains(&self.hold) || self.faces.iter().any(|f| f == "h" || f == "c") {
            return Err("rules.HOLD, h and c must be words no face, act or category is".into());
        }
        // (a v6 gesture is written into the grammar and after a beat's level; it is none of the words a line ends with)
        for (cue, _) in self.cue_tags.iter() {
            word("CUE_TAGS", cue)?;
            if *cue == self.hold || cue == "none" {
                return Err("rules.CUE_TAGS names none or the word HOLD".into());
            }
        }
        for cue in self.cue_allow.iter().chain(self.cue_skip_faces.keys()) {
            if self.cue_tags.get(cue).is_none() {
                return Err(format!("rules.CUE_ALLOW or CUE_SKIP_FACES names the gesture {cue}, which CUE_TAGS lacks"));
            }
        }
        if let Some(face) = self.cue_skip_faces.values().flatten().find(|face| !self.faces.contains(face)) {
            return Err(format!("rules.CUE_SKIP_FACES names the face {face}, which FACES lacks"));
        }
        for face in &self.faces {
            if self.recipes.faces.get(face).is_none() {
                return Err(format!("rules.FACES names the face {face}, which RECIPES lacks"));
            }
            let Some(joined) = self.join.iter().find(|j| j.face == *face && j.act == "none") else {
                return Err(format!("rules.JOIN has no emotion for the face {face}"));
            };
            feeling("FACES", &joined.feeling)?;
            if self.labels.get(&joined.feeling).is_none() {
                return Err(format!("rules.LABELS lacks the emotion of the face {face}"));
            }
        }
        for act in &self.acts[1..] {
            if self.recipes.acts.get(act).is_none() {
                return Err(format!("rules.ACTS names the act {act}, which RECIPES lacks"));
            }
        }
        for (act, feel) in self.act_feel.iter() {
            if !self.acts.contains(act) {
                return Err(format!("rules.ACT_FEEL names the act {act}, which ACTS lacks"));
            }
            feeling("ACT_FEEL", feel)?;
            if self.labels.get(feel).is_none() {
                return Err(format!("rules.LABELS lacks the emotion {feel} of an act"));
            }
        }
        for feel in &self.feels {
            feeling("FEELS", feel)?;
            if self.labels.get(feel).is_none() {
                return Err(format!("rules.LABELS lacks the emotion {feel} of FEELS"));
            }
        }
        for level in 1..=3 {
            if !self.v2_levels.get(level).is_some_and(|v| v.is_finite()) {
                return Err(format!("rules.V2_LEVELS has no level {level}"));
            }
        }
        if !self.plain_level.is_finite() || !self.face_min_p.is_finite() || !self.face_min_p_for.values().all(|p| p.is_finite()) {
            return Err("rules.PLAIN_LEVEL, rules.FACE_MIN_P and rules.FACE_MIN_P_FOR must be numbers".into());
        }
        Ok(())
    }

    fn check_parts(
        &self,
        what: &str,
        parts: &RecipeParts,
        acting: &ActingData,
        gesture: &dyn Fn(&str, &str) -> Result<(), String>,
        mark: &dyn Fn(&str, &str) -> Result<(), String>,
        channel: &dyn Fn(&str, &str) -> Result<(), String>,
    ) -> Result<(), String> {
        let key = what;
        if let Some(g) = &parts.gesture {
            gesture(&key, &g.0)?;
        }
        if let Some(m) = &parts.motion {
            gesture(&key, m)?;
        }
        if let Some(m) = &parts.mark {
            mark(&key, m)?;
        }
        for (e, _) in parts.effects.iter().flatten() {
            if !acting.effects.contains_key(e) {
                return Err(format!("rules.{key} names the effect {e}, which the acting data lacks"));
            }
        }
        for h in parts.held.iter().flatten() {
            channel(&key, &h.channel)?;
            if !["head", "accent"].contains(&h.layer.as_str()) {
                return Err(format!("rules.{key} holds the layer {}, which is not head or accent", h.layer));
            }
        }
        for m in parts.mutes.iter().flatten() {
            if !self.recipe_shown.contains(m) {
                return Err(format!("rules.{key} mutes {m}, which is not a part of a recipe"));
            }
        }
        if let Some(away) = parts.gaze.as_ref().and_then(|g| g.away) {
            at_least(&format!("{key}.gaze.away"), away, 0.0)?;
        }
        Ok(())
    }
}
