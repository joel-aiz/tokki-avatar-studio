use crate::EngineError;
use crate::rules::Rules;
use serde::Deserialize;
use std::collections::{BTreeMap, HashMap};
use std::sync::Arc;

/// The bundle format this engine writes against. 4 adds the fixed motions (manifest "motions", motions/<name>.json) to
/// 3; the engine reads every format from OLDEST_FORMAT on (a format only adds fields: a field taken out or changed in
/// meaning is a new format).
pub const FORMAT_VERSION: u32 = 4;
pub const OLDEST_FORMAT: u32 = 3;

fn one() -> f32 { 1.0 }
fn butt() -> String { "butt".into() }
fn miter() -> String { "miter".into() }

#[derive(Debug, Clone, Deserialize)]
pub struct Manifest {
    #[serde(rename = "formatVersion")]
    pub format_version: u32,
    pub items: BTreeMap<String, ManifestItem>,
    #[serde(default)]
    pub aliases: BTreeMap<String, String>,
    /// the fixed motions (format 4; none in a format 3 bundle)
    #[serde(default)]
    pub motions: BTreeMap<String, ManifestMotion>,
    /// how the face items fade while a fixed motion's face is on (none: they do not)
    #[serde(rename = "faceFade", default)]
    pub face_fade: Option<FaceFade>,
    /// the hairs that bend (hair/<item>.json), by item (none: no hair bends)
    #[serde(default)]
    pub hair: BTreeMap<String, ManifestHair>,
    /// each bending hair's settings (hair_motion.settings_for)
    #[serde(rename = "hairSettings", default)]
    pub hair_settings: BTreeMap<String, HairSettings>,
    /// the constants of the hair's spring and gust (hair_motion; none when no hair bends)
    #[serde(rename = "hairRules", default)]
    pub hair_rules: Option<HairRules>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ManifestHair {
    pub file: String,
}

/// How one part (front or back) of a hair moves: its follow ("weak", "normal", "strong", "off") and its wind (none
/// or a strength).
#[derive(Debug, Clone, Deserialize, PartialEq)]
pub struct PartSettings {
    pub follow: String,
    #[serde(default)]
    pub wind: Option<String>,
}

#[derive(Debug, Clone, Deserialize, PartialEq)]
pub struct HairSettings {
    pub front: PartSettings,
    pub back: PartSettings,
}

impl HairSettings {
    pub fn part(&self, part: &str) -> &PartSettings { if part == "back" { &self.back } else { &self.front } }
}

/// hair_motion's constants, by their Python names.
#[derive(Debug, Clone, Deserialize)]
#[allow(non_snake_case)]
pub struct HairRules {
    pub REACH: BTreeMap<String, f64>,
    pub LIFT: [f64; 2],
    pub SWING: BTreeMap<String, f64>,
    pub TIP_SLOWER: f64,
    pub DAMPING: f64,
    pub SETTLE: f64,
    pub STEP: f64,
    pub PROBE: f64,
    pub WIND_SPAN: [f64; 4],
    pub WIND_MOST: f64,
    pub FLUTTER: [f64; 2],
    pub WIND_LIFT: f64,
    pub WIND_LAG: f64,
    pub FOLLOW_TIMES: BTreeMap<String, f64>,
    pub WIND_TIMES: BTreeMap<String, f64>,
}

impl HairRules {
    /// The spring's steps a frame (1 / STEP) and the probe's (PROBE / STEP): whole numbers, as check() requires.
    pub fn per(&self) -> usize { (1.0 / self.STEP).round() as usize }
    pub fn half(&self) -> usize { (self.PROBE / self.STEP).round() as usize }

    /// How many head values a motion of `frames` whole frames (0..frames) gives the spring: every step from -PROBE
    /// to the end + PROBE.
    pub fn grid_len(&self, frames: usize) -> usize { frames * self.per() + 2 * self.half() + 1 }

    /// What the spring cannot run on: a step or probe that is no whole part of a frame (the grid is counted in
    /// them), what divides being 0 or no number, a gust whose times do not go forward, a part without its numbers.
    fn check(&self) -> Result<(), String> {
        let whole = |v: f64| v.is_finite() && v >= 1.0 && (v - v.round()).abs() < 1e-9;
        if !(self.STEP > 0.0 && whole(1.0 / self.STEP)) {
            return Err(format!("hairRules: STEP {} is no whole part of a frame", self.STEP));
        }
        if !(self.PROBE > 0.0 && whole(self.PROBE / self.STEP)) {
            return Err(format!("hairRules: PROBE {} is no whole number of steps", self.PROBE));
        }
        let positive = [("TIP_SLOWER", self.TIP_SLOWER), ("SETTLE", self.SETTLE), ("WIND_MOST", self.WIND_MOST), ("FLUTTER", self.FLUTTER[0])];
        if let Some((name, v)) = positive.iter().find(|(_, v)| !(v.is_finite() && *v > 0.0)) {
            return Err(format!("hairRules: {name} {v} is not above 0"));
        }
        let numbers = [self.DAMPING, self.LIFT[0], self.LIFT[1], self.FLUTTER[1], self.WIND_LIFT, self.WIND_LAG];
        if !numbers.iter().chain(&self.WIND_SPAN).chain(self.FOLLOW_TIMES.values()).chain(self.WIND_TIMES.values()).all(|v| v.is_finite()) {
            return Err("hairRules: a number that is none".into());
        }
        if !self.WIND_SPAN.windows(2).all(|w| w[0] < w[1]) {
            return Err(format!("hairRules: the gust's times {:?} do not go forward", self.WIND_SPAN));
        }
        for part in ["front", "back"] {
            let swing = self.SWING.get(part).copied().unwrap_or(f64::NAN);
            let reach = self.REACH.get(part).copied().unwrap_or(f64::NAN);
            if !(swing.is_finite() && swing > 0.0 && reach.is_finite()) {
                return Err(format!("hairRules: the {part} hair's SWING or REACH is missing or not above 0"));
            }
        }
        Ok(())
    }
}

/// Where a hair layer bends (hair_motion.span): its root line's y, its lowest y, its middle's x and what hangs.
#[derive(Debug, Clone, Copy, Deserialize, PartialEq)]
pub struct Span {
    pub root: f64,
    pub bottom: f64,
    pub x: f64,
    pub hang: f64,
}

/// A bending layer of a hair: its name, its part ("front" / "back"), the bone it hangs on and where it bends.
#[derive(Debug, Clone, Deserialize)]
pub struct HairChain {
    pub layer: String,
    pub part: String,
    pub base: String,
    pub span: Span,
}

/// A bending hair (engine_bundle.hair_pack): its bending layers skinned, the two bones each adds (`<layer>_mid` on
/// the base, `<layer>_tip` on the mid) and where each bends.
#[derive(Debug, Clone, Deserialize)]
pub struct HairPack {
    pub item: String,
    pub layers: Vec<LayerSpec>,
    pub bones: HashMap<String, Bone>,
    pub chains: Vec<HairChain>,
}

/// A face item's fade (fragments.EYE_COVER_FADE, FACE_ITEM_FADE): down to `opacity` over `frames` frames before the
/// face span, back over as many after it.
#[derive(Debug, Clone, Deserialize)]
pub struct Fade {
    pub opacity: f64,
    pub frames: f64,
}

/// The face items of `slot` fade by `eye_cover` when their item covers the eyes (ManifestItem::covers_eyes), by
/// `face_item` when not.
#[derive(Debug, Clone, Deserialize)]
pub struct FaceFade {
    pub slot: String,
    #[serde(rename = "eyeCover")]
    pub eye_cover: Fade,
    #[serde(rename = "faceItem")]
    pub face_item: Fade,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ManifestItem {
    pub file: String,
    #[serde(rename = "motionType", default)]
    pub motion_type: Option<String>,
    /// a face item that hides the eyes (it fades nearly away while a fixed motion's face is on)
    #[serde(rename = "coversEyes", default)]
    pub covers_eyes: bool,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ManifestMotion {
    pub file: String,
    pub frames: usize,
    /// "code" (motions.ALL) or "user" (a designer's)
    #[serde(default)]
    pub source: String,
}

/// A fixed motion's tracks for one motion type, a value a frame (engine_bundle.motion_clips): bones [tx, ty, rotate,
/// sx, sy], shapes, opacities (0..100) and tints (color, amounts).
#[derive(Debug, Clone, Deserialize, Default)]
pub struct MotionClip {
    #[serde(default)]
    pub bones: BTreeMap<String, Vec<[f64; 5]>>,
    #[serde(default)]
    pub morphs: BTreeMap<String, BTreeMap<String, Vec<f64>>>,
    #[serde(default)]
    pub opacity: BTreeMap<String, Vec<f64>>,
    #[serde(default)]
    pub tints: BTreeMap<String, (String, Vec<f64>)>,
    /// the bones from the root to the hair's (engine_bundle.HAIR_CHAIN) the clip moves, [tx, ty, rotate, sx, sy] at
    /// every STEP of a frame from -PROBE to the end + PROBE (hair_motion._grid): the head's motion the hair's spring
    /// reads (none: a bundle made before the hair bent)
    #[serde(rename = "headChain", default)]
    pub head_chain: BTreeMap<String, Vec<[f64; 5]>>,
}

/// A fixed motion played whole (AvatarEngine::play_motion): its clips and, for every motion type, which one it plays.
#[derive(Debug, Clone, Deserialize)]
pub struct MotionClips {
    pub name: String,
    pub fps: f64,
    /// frames 0..frames-1 (a motion of N frames has N + 1 values)
    pub frames: usize,
    #[serde(rename = "faceSpan", default)]
    pub face_span: Option<[f64; 2]>,
    pub types: BTreeMap<String, usize>,
    pub clips: Vec<MotionClip>,
}

impl MotionClips {
    /// What the engine needs of it: a frame or more, a positive fps, a human clip (what a type the motion has not
    /// plays), every type's clip there, every track `frames` long.
    pub fn check(&self) -> Result<(), String> {
        if self.frames == 0 || !(self.fps.is_finite() && self.fps > 0.0) {
            return Err(format!("{}: {} frames at {} fps", self.name, self.frames, self.fps));
        }
        if !self.types.contains_key("human") {
            return Err(format!("{}: no human clip", self.name));
        }
        if let Some((t, i)) = self.types.iter().find(|(_, &i)| i >= self.clips.len()) {
            return Err(format!("{}: type {t} plays clip {i} of {}", self.name, self.clips.len()));
        }
        let n = self.frames;
        for c in &self.clips {
            let long = c.bones.values().all(|v| v.len() == n) && c.opacity.values().all(|v| v.len() == n)
                && c.morphs.values().all(|ts| ts.values().all(|v| v.len() == n))
                && c.tints.values().all(|(_, v)| v.len() == n);
            if !long {
                return Err(format!("{}: a track is not {n} frames long", self.name));
            }
        }
        Ok(())
    }

    /// The head's motion the hair reads: as many values as the rules' grid over the motion (every STEP of a frame
    /// from -PROBE to the end + PROBE).
    fn check_head_chain(&self, rules: &HairRules) -> Result<(), String> {
        let want = rules.grid_len(self.frames - 1);
        for c in &self.clips {
            if let Some((b, v)) = c.head_chain.iter().find(|(_, v)| v.len() != want) {
                return Err(format!("{}: the head chain's {b} has {} values, not {want}", self.name, v.len()));
            }
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct Joints {
    pub elbow: HashMap<String, [f32; 2]>,
    pub hip: HashMap<String, [f32; 2]>,
    pub knee: HashMap<String, [f32; 2]>,
    #[serde(rename = "foldFrom")]
    pub fold_from: f32,
    #[serde(rename = "frontLineFrom")]
    pub front_line_from: f32,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Held {
    #[serde(rename = "R")]
    pub r: String,
    #[serde(rename = "LR")]
    pub lr: String,
    #[serde(rename = "L", default)]
    pub l: Option<String>,
    #[serde(default)]
    pub all: Option<String>,
}

impl Held {
    /// Is this the layer of something the hands hold?
    pub fn holds(&self, part: &str) -> bool {
        part == self.r || part == self.lr || self.l.as_deref() == Some(part) || self.all.as_deref() == Some(part)
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct ArmFront {
    pub copies: String,
    pub line: String,
    pub edge: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ArmFronts {
    #[serde(rename = "L", default)]
    pub l: Option<ArmFront>,
    #[serde(rename = "R", default)]
    pub r: Option<ArmFront>,
}

/// A JSON object read as its pairs in file order (the Python dict's order, which its sums follow).
#[derive(Debug, Clone, Default)]
pub struct Ordered<T>(pub Vec<(String, T)>);

impl<T> Ordered<T> {
    pub fn iter(&self) -> impl Iterator<Item = (&String, &T)> { self.0.iter().map(|(k, v)| (k, v)) }
    pub fn get(&self, key: &str) -> Option<&T> { self.0.iter().find(|(k, _)| k == key).map(|(_, v)| v) }
    pub fn is_empty(&self) -> bool { self.0.is_empty() }
}

impl<'de, T: Deserialize<'de>> Deserialize<'de> for Ordered<T> {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        struct V<T>(std::marker::PhantomData<T>);
        impl<'de, T: Deserialize<'de>> serde::de::Visitor<'de> for V<T> {
            type Value = Ordered<T>;
            fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result { f.write_str("an object") }
            fn visit_map<A: serde::de::MapAccess<'de>>(self, mut m: A) -> Result<Ordered<T>, A::Error> {
                let mut out = Vec::new();
                while let Some(kv) = m.next_entry::<String, T>()? {
                    out.push(kv);
                }
                Ok(Ordered(out))
            }
        }
        d.deserialize_map(V(std::marker::PhantomData))
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct ChannelSpec {
    pub name: String,
    pub lo: f64,
    pub hi: f64,
}

#[derive(Debug, Clone, Deserialize)]
pub struct EarsData {
    pub rise: f64,
    pub height: f64,
    #[serde(rename = "pitchMax")]
    pub pitch_max: f64,
}

/// An expression's face (expressions.face at full weight).
#[derive(Debug, Clone, Deserialize)]
pub struct ExprFace {
    pub morphs: Ordered<Ordered<f64>>,
    pub opacity: Ordered<f64>,
    pub bones: Ordered<[f64; 5]>, // translate x, y, rotate, scale x %, y %
    pub tints: Ordered<(String, f64)>,
    #[serde(rename = "teethHidden")]
    pub teeth_hidden: f64,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ExprData {
    pub weight: f64,
    pub extra: Ordered<f64>,
    pub face: ExprFace,
}

/// What the face rules (face_channels.controls / limit_lids) read: the channels, the rules' constants and
/// the expressions' faces (engine_bundle.face_data).
#[derive(Debug, Clone, Deserialize)]
pub struct FaceData {
    pub channels: Vec<ChannelSpec>,
    /// a part, bone, color role or channel -> its region; absent: "eyes"
    pub regions: HashMap<String, String>,
    #[serde(rename = "visibleAtRest")]
    pub visible_at_rest: Vec<String>,
    pub gaze: [f64; 2],
    #[serde(rename = "headTilt")]
    pub head_tilt: f64,
    #[serde(rename = "headNod")]
    pub head_nod: f64,
    #[serde(rename = "headTurn")]
    pub head_turn: Ordered<f64>,
    #[serde(rename = "headPitch")]
    pub head_pitch: Ordered<f64>,
    pub ears: EarsData,
    /// the share of the look's x and y the head follows
    #[serde(rename = "lookHead")]
    pub look_head: [f64; 2],
    #[serde(rename = "eyesWide")]
    pub eyes_wide: [f64; 2],
    #[serde(rename = "cheekRaise")]
    pub cheek_raise: [f64; 2],
    #[serde(rename = "mouthMax")]
    pub mouth_max: f64,
    #[serde(rename = "teethHide")]
    pub teeth_hide: [f64; 2],
    #[serde(rename = "mouthOpening")]
    pub mouth_opening: f64,
    #[serde(rename = "mouthInner")]
    pub mouth_inner: String,
    #[serde(rename = "angerRed")]
    pub anger_red: String,
    /// the color roles and channels of the skin's color: the held face's only (face_channels.SKIN_COLORS, SKIN_CHANNELS)
    #[serde(rename = "skinColors")]
    pub skin_colors: Vec<String>,
    #[serde(rename = "skinChannels")]
    pub skin_channels: Vec<String>,
    /// the parts laid over the skin that fade with a weight: the held face's too (face_channels.SKIN_PARTS)
    #[serde(rename = "skinParts")]
    pub skin_parts: Vec<String>,
    #[serde(rename = "mouthTargets")]
    pub mouth_targets: Ordered<String>,
    pub spoken: Vec<String>,
    #[serde(rename = "shutShapes")]
    pub shut_shapes: Vec<String>,
    #[serde(rename = "openShapes")]
    pub open_shapes: Vec<String>,
    #[serde(rename = "lidTargets")]
    pub lid_targets: Ordered<String>,
    #[serde(rename = "browTargets")]
    pub brow_targets: Ordered<String>,
    #[serde(rename = "browOnLids")]
    pub brow_on_lids: Ordered<f64>,
    #[serde(rename = "browLids")]
    pub brow_lids: HashMap<String, String>,
    #[serde(rename = "lidShapes")]
    pub lid_shapes: HashMap<String, [f64; 2]>,
    #[serde(rename = "lidRest")]
    pub lid_rest: f64,
    #[serde(rename = "lidFloor")]
    pub lid_floor: f64,
    /// the eye's top (eye radii), and how far over it a held lid comes at the least once it comes over it at all
    /// (face_channels.EYE_TOP, LID_THIN)
    #[serde(rename = "eyeTop")]
    pub eye_top: f64,
    #[serde(rename = "lidThin")]
    pub lid_thin: f64,
    #[serde(rename = "blinkShapes")]
    pub blink_shapes: Vec<String>,
    #[serde(rename = "exprBrowShow")]
    pub expr_brow_show: [f64; 2],
    #[serde(rename = "exprBrows")]
    pub expr_brows: String,
    #[serde(rename = "exprRidge")]
    pub expr_ridge: String,
    pub asym: Ordered<Vec<String>>,
    pub lidded: Vec<String>,
    pub swapped: Vec<String>,
    pub expressions: HashMap<String, ExprData>,
}

const EXPR_PREFIX: &str = "expr:";

/// The channels the face rules read by name (face::controls).
pub const RULE_CHANNELS: [&str; 24] = [
    "gaze_x", "gaze_y", "head_tilt", "head_nod", "head_turn", "head_pitch", "blink", "blink_L", "blink_R", "wink",
    "squint_L", "squint_R", "eyes_wide", "pupil_size", "teary", "eye_smile", "cheek_raise", "blush", "flush_red",
    "tongue_out", "asym", "mouth_open", "smile", "frown",
];

impl FaceData {
    /// The data must hold what the rules read, so that no pose can make them fail.
    pub fn check(&self) -> Result<(), String> {
        let has = |n: &str| self.channels.iter().any(|c| c.name == n);
        for c in &self.channels {
            if !(c.lo.is_finite() && c.hi.is_finite() && c.lo <= c.hi) {
                return Err(format!("face channel {} needs finite lo <= hi", c.name));
            }
        }
        let named = RULE_CHANNELS.iter().copied()
            .chain(self.mouth_targets.iter().map(|(k, _)| k.as_str()))
            .chain(self.lid_targets.iter().map(|(k, _)| k.as_str()))
            .chain(self.brow_targets.iter().map(|(k, _)| k.as_str()))
            .chain(self.spoken.iter().map(String::as_str))
            .chain(self.expressions.values().flat_map(|e| e.extra.iter().map(|(k, _)| k.as_str())));
        for n in named {
            if !has(n) {
                return Err(format!("face channel {n} is missing"));
            }
        }
        if let Some((k, r)) = self.regions.iter().find(|(_, r)| !["eyes", "brows", "mouth", "cheeks", "head"].contains(&r.as_str())) {
            return Err(format!("face region of {k} is {r}"));
        }
        let finite = |vs: &[f64]| vs.iter().all(|v| v.is_finite());
        let consts = [&self.gaze[..], &self.eyes_wide, &self.cheek_raise, &self.teeth_hide, &self.expr_brow_show,
            &[self.head_tilt, self.head_nod, self.ears.rise, self.ears.height, self.ears.pitch_max, self.mouth_max,
              self.mouth_opening, self.lid_rest, self.lid_floor, self.eye_top, self.lid_thin]];
        if consts.iter().any(|c| !finite(c)) || self.teeth_hide[0] == self.teeth_hide[1] || self.lid_thin <= 0.0
            || self.eye_top <= self.lid_rest
            || self.expr_brow_show[0] == self.expr_brow_show[1] || self.ears.height == 0.0 {
            return Err("face constants must be finite (and their ranges not empty)".into());
        }
        if self.head_turn.iter().chain(self.head_pitch.iter()).chain(self.brow_on_lids.iter()).any(|(_, v)| !v.is_finite())
            || self.lid_shapes.values().any(|e| !finite(e)) {
            return Err("face tables must hold finite numbers".into());
        }
        if !self.look_head.iter().all(|v| v.is_finite()) {
            return Err("face lookHead must be finite".into());
        }
        for (name, e) in &self.expressions {
            if name.contains('@') || name.starts_with(EXPR_PREFIX) {
                return Err(format!("face expression {name} has a name the rules cannot read"));
            }
            let f = &e.face;
            if !e.weight.is_finite() || !finite(&[f.teeth_hidden])
                || f.bones.iter().any(|(_, b)| !finite(b))
                || f.opacity.iter().any(|(_, o)| !o.is_finite())
                || f.tints.iter().any(|(_, t)| !t.1.is_finite())
                || f.morphs.iter().any(|(_, ts)| ts.iter().any(|(_, w)| !w.is_finite()))
                || e.extra.iter().any(|(_, x)| !x.is_finite()) {
                return Err(format!("face expression {name} must hold finite numbers"));
            }
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct Shared {
    pub face: FaceData,
    pub canvas: [f32; 2],
    pub joints: Joints,
    pub held: Held,
    #[serde(rename = "armFront")]
    pub arm_front: ArmFronts,
    #[serde(rename = "faceSlot")]
    pub face_slot: String,
    #[serde(rename = "spitemSlot")]
    pub spitem_slot: String,
    #[serde(rename = "suitSlot")]
    pub suit_slot: String,
    #[serde(rename = "heavySlots")]
    pub heavy_slots: Vec<String>,
    pub acting: ActingData,
    /// the items' secondary motions (none in a bundle made before them: the items then stand still)
    #[serde(default)]
    pub accessories: Accessories,
    /// the acting rules' data the planner runs on
    pub rules: Rules,
}

/// The items' secondary motions (engine_bundle.accessory_data, accessories.py), played by accessory.rs: what repeats
/// every `period` frames sampled over one period (frames 0..=period), what is done once a line (`once`), and the tail
/// sway of the items that sway their tails.
#[derive(Debug, Clone, Deserialize, Default)]
pub struct Accessories {
    pub period: usize,
    #[serde(rename = "loop")]
    pub repeat: AccessoryClip,
    pub once: AccessoryClip,
    #[serde(rename = "tailSway")]
    pub tail_sway: TailSway,
}

/// Bones of the accessories' kinds (acc_<kind>) sampled a frame: [tx, ty, rotate, sx, sy], and the opacity (0..100)
/// of the parts on a bone.
#[derive(Debug, Clone, Deserialize, Default)]
pub struct AccessoryClip {
    pub frames: usize,
    #[serde(default)]
    pub bones: BTreeMap<String, Vec<[f64; 5]>>,
    #[serde(default)]
    pub opacity: BTreeMap<String, Vec<f64>>,
}

/// A tail's sway (degrees a frame over a period, by tail bone) and the items whose own tail bones sway.
#[derive(Debug, Clone, Deserialize, Default)]
pub struct TailSway {
    pub items: Vec<String>,
    pub turns: BTreeMap<String, Vec<f64>>,
}

impl Accessories {
    fn check(&self) -> Result<(), String> {
        let any = !self.repeat.bones.is_empty() || !self.repeat.opacity.is_empty() || !self.tail_sway.turns.is_empty();
        if any && (self.period == 0 || self.repeat.frames != self.period + 1) {
            return Err("accessories.loop must be a period of frames, both ends in".into());
        }
        check_clip("accessories.loop", self.repeat.frames, &self.repeat.bones, &[&self.repeat.opacity], None)?;
        if (!self.once.bones.is_empty() || !self.once.opacity.is_empty()) && self.once.frames < 2 {
            return Err("accessories.once must be two frames or more".into());
        }
        check_clip("accessories.once", self.once.frames, &self.once.bones, &[&self.once.opacity], None)?;
        if self.tail_sway.turns.values().any(|t| t.len() != self.period + 1 || t.iter().any(|v| !v.is_finite())) {
            return Err("accessories.tailSway: a turn is not a period of finite frames".into());
        }
        Ok(())
    }
}

impl Shared {
    /// The opacity a part is drawn at when no control says otherwise: what the hands hold and the parts of the face
    /// shown at rest whole (100), every other part hidden (0). What a frame that does not speak of a part stands for
    /// when it is mixed with one that does.
    pub fn rest_opacity(&self, part: &str) -> f32 {
        if self.held.holds(part) { 100.0 } else { crate::face::rest_opacity(&self.face, part) as f32 }
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct Bone {
    pub pivot: [f32; 2],
    pub parent: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Sub {
    pub closed: bool,
    pub pts: Vec<[f32; 6]>, // vertex x, y, in-handle x, y, out-handle x, y (absolute)
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PathSpec {
    pub fill: Option<[f32; 3]>,
    #[serde(default = "one")]
    pub fill_opacity: f32,
    pub stroke: Option<[f32; 3]>,
    #[serde(default = "one")]
    pub stroke_opacity: f32,
    #[serde(default = "one")]
    pub stroke_width: f32,
    #[serde(default = "butt")]
    pub line_cap: String,
    #[serde(default = "miter")]
    pub line_join: String,
    #[serde(default = "one")]
    pub opacity: f32,
    #[serde(default)]
    pub evenodd: bool,
    #[serde(default)]
    pub color_id: Option<String>,
    pub subs: Vec<Sub>,
    /// a skinned path's weights, per sub: bone -> a weight per flat point (3 a control point: vertex, in, out)
    #[serde(default)]
    /// (by the bone's name, in the names' order: a point's sum over its bones is then the same every time)
    pub weights: Option<Vec<BTreeMap<String, Vec<f32>>>>,
    /// the skin's color role (set at assembly)
    #[serde(skip)]
    pub role: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct LayerSpec {
    pub name: String,
    pub bone: String,
    pub x: f32,
    pub y: f32,
    /// a layer in front of the arms' copies may get a band computed as a float: catalog_rig.arm_front_band
    pub band: f64,
    pub order: f64,
    pub layer_key: String,
    pub opacity: f32,
    #[serde(default)]
    pub fixed: bool,
    #[serde(default)]
    pub alias: Option<String>,
    /// target -> per path -> per sub -> points
    #[serde(default)]
    pub morph: Option<HashMap<String, Vec<Vec<Vec<[f32; 6]>>>>>,
    #[serde(default)]
    pub follow: Option<String>,
    #[serde(default)]
    pub skinned: bool,
    #[serde(default)]
    pub skin_bones: Vec<String>,
    pub paths: Vec<PathSpec>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Arms {
    pub shoulder: [f32; 2],
    pub elbow: [f32; 2],
    pub hand: [f32; 2],
    pub heart_reach: f32,
    pub heart_held: [f32; 2],
    pub heart_raised: f32,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ItemPack {
    pub slot: String,
    pub item: String,
    pub bones: HashMap<String, Bone>,
    pub layers: Vec<LayerSpec>,
    #[serde(default)]
    pub leg_limits: Option<HashMap<String, f32>>,
    #[serde(default)]
    pub roles: Option<serde_json::Map<String, serde_json::Value>>, // file order kept (the first match wins)
    #[serde(default)]
    pub arms: Option<Arms>,
}

/// What the acting player shares between avatars (engine_bundle.acting_data): the lags, the body's constants and the
/// clips the performance plays.
#[derive(Debug, Clone, Deserialize)]
pub struct ActingData {
    pub fps: f64,
    #[serde(rename = "regionLag")]
    pub region_lag: BTreeMap<String, f64>,
    #[serde(rename = "gazeFollowLag")]
    pub gaze_follow_lag: f64,
    #[serde(rename = "headFollow")]
    pub head_follow: [f64; 2],
    #[serde(rename = "lidFollow")]
    pub lid_follow: [f64; 2],
    /// the head follows the eyes' looks over this many moments this far apart (acting.FOLLOW_SAMPLES, FOLLOW_STEP)
    #[serde(rename = "followSamples")]
    pub follow_samples: u32,
    #[serde(rename = "followStep")]
    pub follow_step: f64,
    #[serde(rename = "aliveEase")]
    pub alive_ease: f64,
    pub body: ActingBody,
    #[serde(rename = "effectEase")]
    pub effect_ease: f64,
    pub gestures: BTreeMap<String, GestureClips>,
    pub marks: BTreeMap<String, ClipData>,
    pub effects: BTreeMap<String, EffectClipData>,
    /// the faces of the emotion motions played whole (acting.whole_face), by motion type
    #[serde(rename = "wholeFaces", default)]
    pub whole_faces: BTreeMap<String, WholeFaceClips>,
    pub strip: BTreeMap<String, Strip>,
    pub limits: BTreeMap<String, [f64; 2]>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ActingBody {
    #[serde(rename = "breathEase")]
    pub breath_ease: f64,
    pub lean: f64,
    #[serde(rename = "laughBounce")]
    pub laugh_bounce: [f64; 2],
    #[serde(rename = "headBreath")]
    pub head_breath: f64,
    #[serde(rename = "bodyToHead")]
    pub body_to_head: f64,
    #[serde(rename = "breathArms")]
    pub breath_arms: [f64; 2],
    #[serde(rename = "breathRef")]
    pub breath_ref: f64,
}

/// A gesture: its clips and, for every motion type, which clip it plays.
#[derive(Debug, Clone, Deserialize)]
pub struct GestureClips {
    pub types: BTreeMap<String, usize>,
    pub clips: Vec<ClipData>,
}

/// An emotion motion's face played whole: its clips and, for every motion type, which clip it plays.
#[derive(Debug, Clone, Deserialize)]
pub struct WholeFaceClips {
    pub types: BTreeMap<String, usize>,
    pub clips: Vec<WholeFaceClip>,
}

/// The face of a motion sampled a frame (engine_bundle._whole_face_clip): its face span (frames on, off), bones
/// [tx, ty, rotate, sx, sy], shapes and the parts it shows.
#[derive(Debug, Clone, Deserialize)]
pub struct WholeFaceClip {
    pub frames: usize,
    pub span: [f64; 2],
    pub bones: BTreeMap<String, Vec<[f64; 5]>>,
    #[serde(default)]
    pub morphs: BTreeMap<String, BTreeMap<String, Vec<f64>>>,
    #[serde(default)]
    pub opacity: BTreeMap<String, Vec<f64>>,
}

/// A clip sampled a frame: bone values [tx, ty, rotate, sx, sy], opacities, hidden parts.
#[derive(Debug, Clone, Deserialize)]
pub struct ClipData {
    pub frames: usize,
    pub bones: BTreeMap<String, Vec<[f64; 5]>>,
    #[serde(default)]
    pub opacity: BTreeMap<String, Vec<f64>>,
    #[serde(default)]
    pub hidden: BTreeMap<String, Vec<f64>>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct EffectClipData {
    pub frames: usize,
    #[serde(default)]
    pub swap: bool,
    pub bones: BTreeMap<String, Vec<[f64; 5]>>,
    #[serde(default)]
    pub opacity: BTreeMap<String, Vec<f64>>,
    #[serde(default)]
    pub hidden: BTreeMap<String, Vec<f64>>,
    #[serde(default)]
    pub morphs: BTreeMap<String, BTreeMap<String, Vec<f64>>>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Strip {
    pub bones: Vec<String>,
    pub opacity: Vec<String>,
}

fn check_clip(
    what: &str,
    frames: usize,
    bones: &BTreeMap<String, Vec<[f64; 5]>>,
    tracks: &[&BTreeMap<String, Vec<f64>>],
    morphs: Option<&BTreeMap<String, BTreeMap<String, Vec<f64>>>>,
) -> Result<(), String> {
    for (bone, rows) in bones {
        if rows.len() != frames {
            return Err(format!("{what}: bone {bone} has {} frames, not {frames}", rows.len()));
        }
        if rows.iter().any(|r| r.iter().any(|v| !v.is_finite())) {
            return Err(format!("{what}: bone {bone} holds a number that is not finite"));
        }
    }
    let morph_tracks = morphs.into_iter().flat_map(|m| m.values()).flat_map(|m| m.values());
    let plain = tracks.iter().flat_map(|m| m.values());
    for track in plain.chain(morph_tracks) {
        if track.len() != frames || track.iter().any(|v| !v.is_finite()) {
            return Err(format!("{what}: a track is not {frames} finite frames long"));
        }
    }
    Ok(())
}

impl ActingData {
    fn check(&self) -> Result<(), String> {
        let scalars = [self.fps, self.gaze_follow_lag, self.alive_ease, self.effect_ease, self.body.breath_ease, self.body.lean,
                       self.body.head_breath, self.body.body_to_head, self.body.breath_ref, self.follow_step];
        // (the head's follow: a moment at least, a few dozen at most, each read a frame)
        if !(1..=64).contains(&self.follow_samples) {
            return Err("acting.followSamples must be 1 to 64".into());
        }
        let arrays = [&self.head_follow[..], &self.lid_follow[..], &self.body.laugh_bounce[..], &self.body.breath_arms[..]];
        if scalars.iter().chain(arrays.iter().flat_map(|a| a.iter())).chain(self.region_lag.values()).any(|v| !v.is_finite()) {
            return Err("acting holds a constant that is not finite".into());
        }
        for (name, v) in [("fps", self.fps), ("aliveEase", self.alive_ease), ("effectEase", self.effect_ease),
                          ("body.breathEase", self.body.breath_ease), ("body.breathRef", self.body.breath_ref)] {
            if v <= 0.0 {
                return Err(format!("acting.{name} must be above 0"));
            }
        }
        if let Some(r) = self.region_lag.keys().find(|r| !["eyes", "brows", "mouth", "cheeks", "head"].contains(&r.as_str())) {
            return Err(format!("acting.regionLag names {r}, which is not a face region"));
        }
        if let Some((bone, _)) = self.limits.iter().find(|(_, l)| l[0] > l[1]) {
            return Err(format!("acting.limits.{bone} has its low above its high"));
        }
        if self.limits.values().any(|l| !l[0].is_finite() || !l[1].is_finite()) {
            return Err("acting.limits hold a number that is not finite".into());
        }
        for (name, g) in &self.gestures {
            for (motion_type, &i) in &g.types {
                if i >= g.clips.len() {
                    return Err(format!("acting gesture {name}: type {motion_type} names clip {i} of {}", g.clips.len()));
                }
            }
            for (i, c) in g.clips.iter().enumerate() {
                check_clip(&format!("acting gesture {name} clip {i}"), c.frames, &c.bones, &[&c.opacity, &c.hidden], None)?;
            }
        }
        for (name, c) in &self.marks {
            check_clip(&format!("acting mark {name}"), c.frames, &c.bones, &[&c.opacity, &c.hidden], None)?;
        }
        for (name, c) in &self.effects {
            check_clip(&format!("acting effect {name}"), c.frames, &c.bones, &[&c.opacity, &c.hidden], Some(&c.morphs))?;
        }
        Ok(())
    }
}

pub struct Bundle {
    pub manifest: Manifest,
    pub catalog: serde_json::Value,
    /// shared by the engines drawn from the bundle (they clone the Arc, not the data)
    pub shared: Arc<Shared>,
    pub packs: HashMap<String, ItemPack>,
    /// the fixed motions (format 4: motions/<name>.json), by name
    pub motions: HashMap<String, Arc<MotionClips>>,
    /// the bending hairs whose file the bundle has (hair/<item>.json), by item
    pub hairs: HashMap<String, Arc<HairPack>>,
}

fn parse<T: serde::de::DeserializeOwned>(files: &HashMap<String, Vec<u8>>, name: &str) -> Result<T, EngineError> {
    let bytes = files.get(name).ok_or_else(|| EngineError::MissingFile(name.into()))?;
    serde_json::from_slice(bytes).map_err(|e| EngineError::Format(format!("{name}: {e}")))
}

fn format(msg: String) -> EngineError { EngineError::Format(msg) }

/// A bone's parents must lead to a root, not round in a circle.
fn check_bones(file: &str, bones: &HashMap<String, Bone>) -> Result<(), EngineError> {
    for start in bones.keys() {
        let mut at = start;
        for _ in 0..=bones.len() {
            match bones.get(at).and_then(|b| b.parent.as_ref()) {
                Some(p) if bones.contains_key(p) => at = p,
                _ => break,
            }
            if at == start {
                return Err(format(format!("{file}: bone {start} is its own ancestor")));
            }
        }
    }
    Ok(())
}

fn check_shared(shared: &Shared) -> Result<(), EngineError> {
    shared.face.check().map_err(|m| format(format!("shared.json: {m}")))?;
    shared.acting.check().map_err(|m| format(format!("shared.json: {m}")))?;
    shared.accessories.check().map_err(|m| format(format!("shared.json: {m}")))?;
    shared.rules.check(&shared.face, &shared.acting).map_err(|m| format(format!("shared.json: {m}")))?;
    let j = &shared.joints;
    for (joint, map) in [("elbow", &j.elbow), ("hip", &j.hip), ("knee", &j.knee)] {
        for side in ["L", "R"] {
            if !map.contains_key(side) {
                return Err(format(format!("shared.json: joints.{joint} lacks {side}")));
            }
        }
    }
    Ok(())
}

impl Bundle {
    /// The bundle of its files (path in the bundle -> bytes). The manifest's version first: another is refused.
    pub fn from_files(files: &HashMap<String, Vec<u8>>) -> Result<Bundle, EngineError> {
        let head: serde_json::Value = parse(files, "manifest.json")?;
        let version = head.get("formatVersion").and_then(|v| v.as_u64()).unwrap_or(0) as u32;
        if !(OLDEST_FORMAT..=FORMAT_VERSION).contains(&version) {
            return Err(EngineError::UnsupportedVersion(version));
        }
        let manifest: Manifest = parse(files, "manifest.json")?;
        let mut packs = HashMap::new();
        for (key, entry) in &manifest.items {
            // An item whose file the bundle lacks is not loaded (apps download items one by one): the engine
            // draws the rest and lists it in missing(). A file that is there but unreadable is an error.
            if !files.contains_key(&entry.file) {
                continue;
            }
            let pack = parse::<ItemPack>(files, &entry.file)?;
            check_bones(&entry.file, &pack.bones)?;
            packs.insert(key.clone(), pack);
        }
        let catalog: serde_json::Value = parse(files, "catalog.json")?;
        if !catalog.get("slots").map_or(false, serde_json::Value::is_object) {
            return Err(EngineError::Format("catalog.json: no slots object".into()));
        }
        let shared: Shared = parse(files, "shared.json")?;
        check_shared(&shared)?;
        if let Some(rules) = &manifest.hair_rules {
            rules.check().map_err(format)?;
        }
        let mut motions = HashMap::new();
        for (name, entry) in &manifest.motions {
            // (as an item: a motion whose file the bundle lacks is not loaded, one that is there must be read)
            if !files.contains_key(&entry.file) {
                continue;
            }
            let clips = parse::<MotionClips>(files, &entry.file)?;
            clips.check().map_err(|m| format(format!("{}: {m}", entry.file)))?;
            if let Some(rules) = &manifest.hair_rules {
                clips.check_head_chain(rules).map_err(|m| format(format!("{}: {m}", entry.file)))?;
            }
            motions.insert(name.clone(), Arc::new(clips));
        }
        let mut hairs = HashMap::new();
        for (item, entry) in &manifest.hair {
            // (as an item: a hair whose file the bundle lacks stands as drawn; one that is there must be read, and
            // it bends only with its settings and the spring's constants)
            if !files.contains_key(&entry.file) || manifest.hair_rules.is_none() || !manifest.hair_settings.contains_key(item) {
                continue;
            }
            let pack = parse::<HairPack>(files, &entry.file)?;
            let mut bones: HashMap<String, Bone> = pack.bones.clone();
            for c in &pack.chains {
                bones.entry(c.base.clone()).or_insert(Bone { pivot: [0.0, 0.0], parent: None });
            }
            check_bones(&entry.file, &bones)?;
            hairs.insert(item.clone(), Arc::new(pack));
        }
        Ok(Bundle { catalog, shared: Arc::new(shared), manifest, packs, motions, hairs })
    }

    /// A fixed motion of the bundle, by its name (None: not in it, or its file was not given).
    pub fn motion(&self, name: &str) -> Option<&Arc<MotionClips>> { self.motions.get(name) }

    /// The names of the fixed motions the bundle has, sorted.
    pub fn motion_names(&self) -> Vec<String> {
        let mut names: Vec<String> = self.motions.keys().cloned().collect();
        names.sort();
        names
    }

    /// The pack of an item ("slot/item"), through the aliases (a face coloring drawn as its source).
    pub fn pack(&self, key: &str) -> Option<&ItemPack> {
        self.packs.get(self.manifest.aliases.get(key).map(String::as_str).unwrap_or(key))
    }

    /// The motion type an item gives a combination (engine_bundle.item_motion_type), through the aliases.
    pub fn item_motion_type(&self, key: &str) -> Option<&str> {
        let source = self.manifest.aliases.get(key).map(String::as_str).unwrap_or(key);
        self.manifest.items.get(source).and_then(|e| e.motion_type.as_deref())
    }
}
