use crate::EngineError;
use serde::Deserialize;
use std::collections::{BTreeMap, HashMap};

pub const FORMAT_VERSION: u32 = 1;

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
}

#[derive(Debug, Clone, Deserialize)]
pub struct ManifestItem {
    pub file: String,
    #[serde(rename = "motionType", default)]
    pub motion_type: Option<String>,
}

/// A channel's (or a feeling's) answer: the rig controls it changes, as change from the rest face.
#[derive(Debug, Clone, Default, Deserialize)]
pub struct Answer {
    #[serde(default)]
    pub bones: HashMap<String, [f32; 5]>, // translate x, y, rotate, scale x, y (scale as a factor)
    #[serde(default)]
    pub morphs: HashMap<String, HashMap<String, f32>>,
    #[serde(default)]
    pub opacity: HashMap<String, f32>,
    #[serde(default)]
    pub tints: HashMap<String, (String, f32)>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct KeyTable {
    pub values: Vec<f32>,
    pub at: Vec<Answer>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct LookTable {
    pub head: [f32; 2],
}

#[derive(Debug, Clone, Deserialize)]
pub struct Tables {
    pub keys: HashMap<String, KeyTable>,
    #[serde(rename = "visibleAtRest")]
    pub visible_at_rest: Vec<String>,
    pub look: LookTable,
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
              self.mouth_opening, self.lid_rest, self.lid_floor]];
        if consts.iter().any(|c| !finite(c)) || self.teeth_hide[0] == self.teeth_hide[1]
            || self.expr_brow_show[0] == self.expr_brow_show[1] || self.ears.height == 0.0 {
            return Err("face constants must be finite (and their ranges not empty)".into());
        }
        if self.head_turn.iter().chain(self.head_pitch.iter()).chain(self.brow_on_lids.iter()).any(|(_, v)| !v.is_finite())
            || self.lid_shapes.values().any(|e| !finite(e)) {
            return Err("face tables must hold finite numbers".into());
        }
        for (name, e) in &self.expressions {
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
    #[serde(default)]
    pub face: Option<FaceData>,
    pub canvas: [f32; 2],
    pub tables: Tables,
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
    pub weights: Option<Vec<HashMap<String, Vec<f32>>>>,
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

pub struct Bundle {
    pub manifest: Manifest,
    pub catalog: serde_json::Value,
    pub shared: Shared,
    pub packs: HashMap<String, ItemPack>,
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
    if let Some(f) = &shared.face {
        f.check().map_err(|m| format(format!("shared.json: {m}")))?;
    }
    for (name, t) in &shared.tables.keys {
        if t.values.len() < 2 || t.values.len() != t.at.len() || t.values.iter().any(|v| !v.is_finite()) {
            return Err(format(format!("shared.json: table {name} needs 2 or more finite values and one answer each")));
        }
    }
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
        if version != FORMAT_VERSION {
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
        Ok(Bundle { catalog, shared, manifest, packs })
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
