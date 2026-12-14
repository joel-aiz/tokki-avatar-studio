// engine/core/src/assemble.rs
//! A selection assembled from the bundle (engine_bundle.assemble): its items' bones, the layers it shows front to
//! back, the palette painted, the skin's roles found, the limits and the motion type of the whole.
use crate::bundle::{Arms, Bone, Bundle, HairChain, HairSettings, LayerSpec};
use crate::catalog::{hex_rgb, Catalog};
use std::collections::{BTreeMap, HashMap, HashSet};

pub struct SceneItem {
    pub slot: String,
    pub item: String,
    pub bones: HashMap<String, Bone>,
    pub order: Vec<String>, // parents first
}

pub struct SceneLayer {
    pub item_index: usize,
    pub spec: LayerSpec,
    /// a morph's targets as offsets from the rest shape: target -> path -> sub -> points (None: no rest sub)
    pub morph_delta: Option<HashMap<String, Vec<Vec<Option<Vec<[f32; 6]>>>>>>,
}

/// The catalog's slot of the hairs (hair_motion.HAIR_SLOT).
pub const HAIR_SLOT: &str = "hair";

/// A hair of the scene that bends (hair.rs): its item, where each of its shown layers bends, and how it moves.
pub struct SceneHair {
    pub item_index: usize,
    pub chains: Vec<HairChain>,
    pub settings: HairSettings,
}

pub struct Scene {
    /// the bending hairs (none: the bundle has no hair/ file of the selection's hair, or it does not bend)
    pub hair: Vec<SceneHair>,
    pub canvas: [f32; 2],
    pub items: Vec<SceneItem>,
    pub layers: Vec<SceneLayer>, // front to back
    pub roles: HashMap<String, [f32; 3]>,
    pub arms: Option<Arms>,
    pub leg_limits: HashMap<String, f32>,
    pub motion_type: String,
    pub background: Option<[f32; 3]>,
    pub missing: Vec<String>,
}

impl Scene {
    pub fn order_names(&self) -> Vec<String> {
        self.layers.iter().map(|l| format!("{}:{}", l.item_index, l.spec.name)).collect()
    }
}

fn bone_order(bones: &HashMap<String, Bone>) -> Vec<String> {
    let mut names: Vec<&String> = bones.keys().collect();
    names.sort();
    let mut order = Vec::new();
    let mut seen = HashSet::new();
    fn visit(n: &str, bones: &HashMap<String, Bone>, seen: &mut HashSet<String>, order: &mut Vec<String>) {
        if seen.contains(n) || !bones.contains_key(n) {
            return;
        }
        seen.insert(n.to_string()); // (before the parent, so a cycle ends)
        if let Some(p) = &bones[n].parent {
            visit(p, bones, seen, order);
        }
        order.push(n.to_string());
    }
    for n in names {
        visit(n, bones, &mut seen, &mut order);
    }
    order
}

fn morph_delta(spec: &LayerSpec) -> Option<HashMap<String, Vec<Vec<Option<Vec<[f32; 6]>>>>>> {
    let morph = spec.morph.as_ref()?;
    let mut out = HashMap::new();
    for (target, shape) in morph {
        let paths = shape.iter().enumerate().map(|(pi, subs)| {
            subs.iter().enumerate().map(|(si, pts)| {
                let rest = spec.paths.get(pi)?.subs.get(si)?;
                Some(pts.iter().enumerate().map(|(k, p)| {
                    let r = rest.pts.get(k).copied().unwrap_or(*p);
                    let mut d = [0.0; 6];
                    for j in 0..6 {
                        d[j] = p[j] - r[j];
                    }
                    d
                }).collect())
            }).collect()
        }).collect();
        out.insert(target.clone(), paths);
    }
    Some(out)
}

fn motion_type(bundle: &Bundle, cat: &Catalog, selection: &BTreeMap<String, String>) -> String {
    let s = &bundle.shared;
    let own = |slot: &str| cat.selected(slot, selection).and_then(|id| bundle.item_motion_type(&format!("{slot}/{id}")).map(String::from));
    if let Some(id) = cat.selected(&s.spitem_slot, selection) {
        if cat.item(&s.spitem_slot, &id).is_some() {
            return own(&s.spitem_slot).unwrap_or_else(|| "tub".into());
        }
    }
    if own(&s.suit_slot).as_deref() == Some("suit") {
        return "suit".into();
    }
    if s.heavy_slots.iter().any(|slot| own(slot).as_deref() == Some("legfix")) {
        return "legfix".into();
    }
    "human".into()
}

pub fn assemble(bundle: &Bundle, selection: &BTreeMap<String, String>) -> Scene {
    let cat = Catalog::new(&bundle.catalog);
    let face_slot = bundle.shared.face_slot.as_str();
    let mut visible: HashMap<(String, String), HashSet<String>> = HashMap::new();
    for l in cat.layers(selection) {
        visible.entry((l.slot, l.item)).or_default().insert(l.layer_key);
    }
    let face = cat.selected(face_slot, selection);
    let (mut items, mut missing, mut stack, mut hair) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    let (mut roles, mut role_order, mut arms, mut leg_limits) = (HashMap::new(), Vec::<String>::new(), None, HashMap::new());
    for (slot, item) in cat.selected_items(selection) {
        let key = format!("{slot}/{item}");
        let Some(pack) = bundle.pack(&key) else {
            missing.push(key);
            continue;
        };
        for (k, v) in pack.leg_limits.iter().flatten() {
            let got = leg_limits.entry(k.clone()).or_insert(*v);
            *got = got.min(*v);
        }
        if slot == face_slot {
            roles.clear();
            role_order.clear();
            for (name, v) in pack.roles.iter().flatten() {
                let c: Vec<f32> = v.as_array().map(|a| a.iter().map(|x| x.as_f64().unwrap_or(0.0) as f32).collect()).unwrap_or_default();
                if c.len() == 3 {
                    roles.insert(name.clone(), [c[0], c[1], c[2]]);
                    role_order.push(name.clone());
                }
            }
            arms = pack.arms.clone();
        }
        let effects = slot != face_slot || face.as_deref() == Some(item.as_str());
        let shown = visible.get(&(slot.clone(), item.clone())).cloned().unwrap_or_default();
        // a bending hair: its skinned layers in place of the pack's of the same names, its bones added
        let source = bundle.manifest.aliases.get(&key).cloned().unwrap_or(key);
        let bent = if slot == HAIR_SLOT { source.split_once('/').and_then(|(_, id)| bundle.hairs.get(id)) } else { None };
        let mut kept: Vec<&LayerSpec> = pack.layers.iter()
            .filter(|l| (l.layer_key == "effect" && effects) || shown.contains(&l.layer_key))
            .map(|l| bent.and_then(|h| h.layers.iter().find(|s| s.name == l.name)).unwrap_or(l)).collect();
        kept.sort_by(|a, b| a.order.partial_cmp(&b.order).unwrap_or(std::cmp::Ordering::Equal)); // (stable)
        let index = items.len();
        let mut bones = pack.bones.clone();
        if let Some(h) = bent {
            bones.extend(h.bones.iter().map(|(k, v)| (k.clone(), v.clone())));
            let shown_names: HashSet<&str> = kept.iter().map(|l| l.name.as_str()).collect();
            let chains: Vec<HairChain> = h.chains.iter().filter(|c| shown_names.contains(c.layer.as_str())).cloned().collect();
            if let (false, Some(settings)) = (chains.is_empty(), source.split_once('/').and_then(|(_, id)| bundle.manifest.hair_settings.get(id))) {
                hair.push(SceneHair { item_index: index, chains, settings: settings.clone() });
            }
        }
        let order = bone_order(&bones);
        items.push(SceneItem { slot, item, bones, order });
        for l in kept {
            let n = stack.len();
            stack.push((l.band, n, index, l.clone()));
        }
    }
    // what the selection names and the catalog does not know (a newer catalog on the app's side): the app is told
    missing.extend(cat.unknown(selection));
    stack.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal).then(a.1.cmp(&b.1)));
    let colors = cat.colors(selection);
    let layers = stack.into_iter().map(|(_, _, item_index, mut spec)| {
        for p in &mut spec.paths {
            if let Some(fill) = p.fill {
                p.role = role_order.iter()
                    .find(|r| roles[*r].iter().zip(fill.iter()).all(|(a, b)| (a - b).abs() < 2e-3))
                    .cloned(); // (the first in the face pack's file order, as Python)
            }
            if let Some(hex) = p.color_id.as_ref().and_then(|id| colors.get(id)) {
                let rgb = hex_rgb(hex);
                if p.fill.is_some() {
                    p.fill = Some(rgb);
                } else if p.stroke.is_some() {
                    p.stroke = Some(rgb);
                }
            }
        }
        let morph_delta = morph_delta(&spec);
        SceneLayer { item_index, spec, morph_delta }
    }).collect();
    Scene { hair, canvas: bundle.shared.canvas, items, layers, roles, arms, leg_limits,
            motion_type: motion_type(bundle, &cat, selection), background: cat.background(selection).map(|h| hex_rgb(&h)), missing }
}
