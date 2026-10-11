// engine/core/src/catalog.rs
//! The catalog's rules (pipeline/catalog_model.py): which layers a selection shows, its colors and background.
//! Read from the catalog as written (catalog.json, catalog/fixes.json applied); its order kept (preserve_order).
use serde_json::{Map, Value};
use std::collections::{BTreeMap, HashMap, HashSet};

pub struct Catalog<'a> {
    raw: &'a Value,
    reachable_palettes: HashSet<String>,
}

pub struct ShownLayer {
    pub slot: String,
    pub item: String,
    pub layer_key: String,
}

impl<'a> Catalog<'a> {
    pub fn new(raw: &'a Value) -> Self {
        let mut c = Catalog { raw, reachable_palettes: HashSet::new() };
        fn walk(c: &mut Catalog, tabs: Option<&Value>) {
            for t in tabs.and_then(Value::as_array).into_iter().flatten() {
                if let Some(slot) = t.get("slot").and_then(Value::as_str) {
                    if c.kind(slot) == "palette" {
                        c.reachable_palettes.insert(slot.to_string());
                    }
                }
                walk(c, t.get("children"));
            }
        }
        let tabs = raw.get("tabs").cloned();
        walk(&mut c, tabs.as_ref());
        c
    }

    fn slots(&self) -> &Map<String, Value> {
        static NONE: std::sync::OnceLock<Map<String, Value>> = std::sync::OnceLock::new();
        self.raw.get("slots").and_then(Value::as_object).unwrap_or_else(|| NONE.get_or_init(Map::new))
    }

    pub fn kind(&self, slot: &str) -> String {
        self.slots().get(slot).and_then(|s| s.get("kind")).and_then(Value::as_str).unwrap_or("").to_lowercase()
    }

    pub fn item(&self, slot: &str, id: &str) -> Option<&Value> {
        self.slots().get(slot)?.get("items")?.as_array()?.iter().find(|i| i.get("id").and_then(Value::as_str) == Some(id))
    }

    pub fn selected(&self, slot: &str, selection: &BTreeMap<String, String>) -> Option<String> {
        selection.get(slot).cloned().or_else(|| {
            self.slots().get(slot)?.get("defaultItemId")?.as_str().map(String::from)
        })
    }

    fn active_tags(&self, selection: &BTreeMap<String, String>) -> HashSet<String> {
        let mut tags = HashSet::new();
        for slot in self.slots().keys() {
            if let Some(id) = self.selected(slot, selection) {
                if let Some(item) = self.item(slot, &id) {
                    for t in item.get("tags").and_then(Value::as_array).into_iter().flatten() {
                        if let Some(t) = t.as_str() {
                            tags.insert(t.to_string());
                        }
                    }
                }
            }
        }
        tags
    }

    fn any_of(list: Option<&Value>, tags: &HashSet<String>) -> Option<bool> {
        let list = list?.as_array()?;
        Some(list.iter().filter_map(Value::as_str).any(|t| tags.contains(t)))
    }

    fn visible(&self, layer_key: &str, declared: Option<&Value>, tags: &HashSet<String>) -> bool {
        let vw = declared.filter(|v| !v.is_null()).or_else(|| self.raw.get("layerVisibilityDefaults")?.get(layer_key));
        let Some(vw) = vw.filter(|v| v.as_object().map_or(false, |o| !o.is_empty())) else { return true };
        if Self::any_of(vw.get("anySelectedHasTag"), tags) == Some(false) {
            return false;
        }
        if Self::any_of(vw.get("noneSelectedHasTag"), tags) == Some(true) {
            return false;
        }
        true
    }

    fn hidden_slots(&self, selection: &BTreeMap<String, String>, tags: &HashSet<String>) -> HashSet<String> {
        let mut hidden = HashSet::new();
        for rule in self.raw.get("rules").and_then(Value::as_array).into_iter().flatten() {
            if rule.get("enabled").and_then(Value::as_bool) == Some(false) || rule.get("type").and_then(Value::as_str) != Some("MUTEX_TAG") {
                continue;
            }
            if Self::any_of(rule.get("when").and_then(|w| w.get("anySelectedHasTag")), tags) != Some(true) {
                continue;
            }
            for u in rule.get("then").and_then(|t| t.get("unset")).and_then(Value::as_array).into_iter().flatten() {
                let Some(slot) = u.get("slot").and_then(Value::as_str) else { continue };
                let default = self.slots().get(slot).and_then(|s| s.get("defaultItemId")).and_then(Value::as_str);
                if self.slots().contains_key(slot) && self.selected(slot, selection).as_deref() == default {
                    hidden.insert(slot.to_string());
                }
            }
        }
        hidden
    }

    /// Recolor map: color id -> hex, from the palettes the editor exposes.
    pub fn colors(&self, selection: &BTreeMap<String, String>) -> HashMap<String, String> {
        let mut out = HashMap::new();
        for (part, binding) in self.raw.get("colorBindings").and_then(Value::as_object).into_iter().flatten() {
            let Some(binding) = binding.as_str() else { continue };
            let (slot, tone) = binding.split_once('.').unwrap_or((binding, ""));
            if !self.reachable_palettes.contains(slot) || self.kind(slot) != "palette" {
                continue;
            }
            let hex = self.selected(slot, selection).and_then(|id| self.item(slot, &id))
                .and_then(|i| i.get("palette")?.get(tone)?.as_str().map(String::from));
            if let Some(hex) = hex {
                out.insert(part.clone(), hex);
            }
        }
        out
    }

    pub fn background(&self, selection: &BTreeMap<String, String>) -> Option<String> {
        let id = self.selected("background_palette", selection)?;
        self.item("background_palette", &id)?.get("palette")?.get("color")?.as_str().map(String::from)
    }

    /// (slot, item) of every asset item a selection wears, base first (emoji excluded).
    pub fn selected_items(&self, selection: &BTreeMap<String, String>) -> Vec<(String, String)> {
        let mut out = vec![("base".to_string(), "-".to_string())];
        for slot in self.slots().keys() {
            if self.kind(slot) == "asset" && slot != "emoji" {
                if let Some(id) = self.selected(slot, selection) {
                    if self.item(slot, &id).is_some() {
                        out.push((slot.clone(), id));
                    }
                }
            }
        }
        out
    }

    /// The selected ids the catalog does not know, as "slot/id": an item it has no such id of, or a slot it does not
    /// have. An empty id is a slot left bare on purpose (no default either), not an unknown item. (The emoji slot is
    /// not the avatar's: `selected_items` leaves it out too.)
    pub fn unknown(&self, selection: &BTreeMap<String, String>) -> Vec<String> {
        selection.iter()
            .filter(|(slot, id)| !id.is_empty() && slot.as_str() != "emoji" && self.item(slot, id).is_none())
            .map(|(slot, id)| format!("{slot}/{id}"))
            .collect()
    }

    /// The layers a selection shows (visibility and the MUTEX_TAG rules; order does not matter here).
    pub fn layers(&self, selection: &BTreeMap<String, String>) -> Vec<ShownLayer> {
        let tags = self.active_tags(selection);
        let hidden = self.hidden_slots(selection, &tags);
        let mut out = Vec::new();
        let mut add = |layer: &Value, slot: &str, item: &str| {
            let key = layer.get("layerKey").and_then(Value::as_str).unwrap_or("");
            let has_svg = layer.get("assets").and_then(|a| a.get("svg")).map_or(false, |s| !s.is_null());
            if self.visible(key, layer.get("visibleWhen"), &tags) && has_svg {
                out.push(ShownLayer { slot: slot.into(), item: item.into(), layer_key: key.into() });
            }
        };
        for layer in self.raw.get("base").and_then(|b| b.get("layers")).and_then(Value::as_array).into_iter().flatten() {
            add(layer, "base", "-");
        }
        for slot in self.slots().keys() {
            if self.kind(slot) != "asset" || slot == "emoji" || hidden.contains(slot) {
                continue;
            }
            if let Some(id) = self.selected(slot, selection) {
                if let Some(item) = self.item(slot, &id) {
                    for layer in item.get("layers").and_then(Value::as_array).into_iter().flatten() {
                        add(layer, slot, &id);
                    }
                }
            }
        }
        out
    }
}

pub fn hex_rgb(hex: &str) -> [f32; 3] {
    let h = hex.trim_start_matches('#');
    let c = |i: usize| (h.get(i..i + 2).and_then(|d| u8::from_str_radix(d, 16).ok()).unwrap_or(0) as f32 / 255.0 * 10000.0).round() / 10000.0;
    [c(0), c(2), c(4)]
}
