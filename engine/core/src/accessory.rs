//! The items' secondary motions (pipeline/accessories.py): wings flapping, a candle flickering, a hat's ears twitching,
//! a tail swaying. The studio plays them over every motion (catalog_rig.live_accessory_tracks); the engine on the app's
//! clock, as long as it draws:
//! - what repeats goes round every period, whatever plan plays (a plan taken over does not set it back);
//! - what is done once a motion (accessories.ONCE_KINDS: an animal hood's ears, a ramen's steam, a scouter's count)
//!   is done each time the avatar starts to say a line, not again while it is still going, and at rest between;
//! - a tail sways on the bones of its own item alone (a box and the cat have tail bones too);
//! - a bone a clip of the plan moves (an emotion motion's ears played whole) is the clip's, as the studio lets a
//!   motion's own track win over the secondary motion.
use crate::assemble::Scene;
use crate::bundle::{Accessories, AccessoryClip};
use crate::controls::Controls;
use crate::performance::Performance;

/// The speaker of a plan's own lines (the avatar the plan is of): acting.py's "bot".
const OWN: &str = "bot";

/// What of the bundle's secondary motions a scene has: the bones of its items that move, and its items whose tails
/// sway (by their index in the scene).
#[derive(Debug, Clone, Default)]
pub struct SceneAccessories {
    bones: Vec<String>,
    tails: Vec<usize>,
}

impl SceneAccessories {
    pub fn new(acc: &Accessories, scene: &Scene) -> SceneAccessories {
        let has = |bone: &str| scene.items.iter().any(|it| it.bones.contains_key(bone));
        let mut bones: Vec<String> = [&acc.repeat, &acc.once].iter()
            .flat_map(|c| c.bones.keys().chain(c.opacity.keys()))
            .filter(|b| has(b)).cloned().collect();
        bones.sort();
        bones.dedup();
        let tails = scene.items.iter().enumerate()
            .filter(|(_, it)| acc.tail_sway.items.contains(&it.item)).map(|(i, _)| i).collect();
        SceneAccessories { bones, tails }
    }

    pub fn is_empty(&self) -> bool {
        self.bones.is_empty() && self.tails.is_empty()
    }
}

/// A row of a clip at its frame `x` (a number inside it: the frames joined in a straight line).
fn row(values: &[[f64; 5]], x: f64) -> [f64; 5] {
    let i = (x.floor().max(0.0) as usize).min(values.len().saturating_sub(1));
    match (values.get(i), values.get(i + 1)) {
        (Some(a), Some(b)) if x > i as f64 => std::array::from_fn(|j| a[j] + (b[j] - a[j]) * (x - i as f64)),
        (Some(a), _) => *a,
        _ => [0.0, 0.0, 0.0, 1.0, 1.0],
    }
}

fn value(values: &[f64], x: f64) -> f64 {
    let i = (x.floor().max(0.0) as usize).min(values.len().saturating_sub(1));
    match (values.get(i), values.get(i + 1)) {
        (Some(a), Some(b)) if x > i as f64 => a + (b - a) * (x - i as f64),
        (Some(a), _) => *a,
        _ => 100.0,
    }
}

/// The moment (the plan's own time) the avatar last started what is done once, at `t`: its own line that starts the
/// latest by then, of those starting once the one before is over (`len` s); None before its first line.
pub fn once_start(plan: &Performance, t: f64, len: f64) -> Option<f64> {
    let mut starts: Vec<f64> = plan.lines().iter().filter(|l| l.speaker == OWN && l.t0 <= t).map(|l| l.t0).collect();
    starts.sort_by(f64::total_cmp);
    let mut at: Option<f64> = None;
    for s in starts {
        if at.is_none_or(|a| s - a >= len) {
            at = Some(s);
        }
    }
    at
}

/// The length (s) of what is done once.
pub fn once_length(acc: &Accessories, fps: f64) -> f64 {
    acc.once.frames.saturating_sub(1) as f64 / fps
}

/// The secondary motions at `clock` (s of the app's clock) laid on the controls: `once_from` is the moment (same clock)
/// the avatar last started a line, if it has (what is done once is at rest otherwise).
pub fn apply(acc: &Accessories, mine: &SceneAccessories, c: &mut Controls, clock: f64, fps: f64, once_from: Option<f64>) {
    if mine.is_empty() || acc.period == 0 || !clock.is_finite() {
        return;
    }
    let looped = (clock * fps).rem_euclid(acc.period as f64);
    let once = once_from.map(|s| (clock - s) * fps).filter(|x| *x >= 0.0 && *x <= acc.once.frames as f64 - 1.0).unwrap_or(0.0);
    let at = |clip: &AccessoryClip| if std::ptr::eq(clip, &acc.once) { once } else { looped };
    for bone in &mine.bones {
        if c.bones.contains_key(bone) {
            continue; // (a clip of the plan moves it)
        }
        for clip in [&acc.repeat, &acc.once] {
            if let Some(values) = clip.bones.get(bone) {
                let v = row(values, at(clip));
                c.bones.insert(bone.clone(), v.map(|x| x as f32));
            }
            if let Some(values) = clip.opacity.get(bone) {
                c.bone_opacity.insert(bone.clone(), value(values, at(clip)) as f32);
            }
        }
    }
    for &item in &mine.tails {
        let own = c.item_bones.entry(item).or_default();
        for (bone, turns) in &acc.tail_sway.turns {
            own.insert(bone.clone(), [0.0, 0.0, value(turns, looped) as f32, 1.0, 1.0]);
        }
    }
}
