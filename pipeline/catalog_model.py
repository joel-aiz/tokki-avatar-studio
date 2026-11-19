"""Avatar master catalog: which layers a selection shows, in which order.

Python twin of catalog/studio/avatar.js (and of tokki-reactive
src/features/user/domain/avatar resolve / visibility / rules / palette):
a selection (slot -> item id, None = explicitly none) resolves to the base
layers plus every layer of the selected asset items, filtered by visibleWhen
and the MUTEX_TAG rules, sorted by layerBands (larger = in front).
"""
import json
from dataclasses import dataclass
from pathlib import Path

import catalog_store

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "catalog"  # what git keeps beside the catalog: its corrections (fixes.json) and the studio's settings
FIXES = CONFIG_DIR / "fixes.json"


def apply_fixes(raw, fixes_path=FIXES):
    """Local corrections of catalog data errors (catalog/fixes.json), in place.
    Returns the fixes that applied; a fix whose item or layer is gone is skipped."""
    if not Path(fixes_path).exists():
        return []
    applied = []
    for fix in json.loads(Path(fixes_path).read_text()).get("fixes", []):
        items = raw.get("slots", {}).get(fix["slot"], {}).get("items", [])
        item = next((i for i in items if i.get("id") == fix["item"]), None)
        layers = (item or {}).get("layers", [])
        if 0 <= fix["layer"] < len(layers):
            layers[fix["layer"]].update(fix["set"])
            applied.append(fix)
    return applied


@dataclass
class Layer:
    layer_key: str
    slot: str       # "base" for the base body / face
    item: str       # "-" for base layers
    svg: Path       # absolute path of the layer's SVG
    lottie: Path | None
    band: int       # layerBands: larger = in front


class Catalog:
    def __init__(self, path=None):
        path = catalog_store.catalog_json() if path is None else path  # (the version in use; none: NoCatalog)
        self.dir = Path(path).parent
        self.raw = json.loads(Path(path).read_text())
        self.fixes = apply_fixes(self.raw)
        self.version = self.raw.get("version", "")
        self.slots = self.raw.get("slots", {})
        self.bands = self.raw.get("layerBands", {})
        self.bindings = self.raw.get("colorBindings", {})
        self.visibility_defaults = self.raw.get("layerVisibilityDefaults", {})
        self.rules = [r for r in self.raw.get("rules", []) if r.get("enabled", True)]
        self.reachable_palettes = set()

        def walk(tabs):
            for t in tabs or []:
                slot = self.slots.get(t.get("slot") or "")
                if slot and str(slot.get("kind", "")).lower() == "palette":
                    self.reachable_palettes.add(t["slot"])
                walk(t.get("children"))
        walk(self.raw.get("tabs"))

    def kind(self, slot):
        return str(self.slots.get(slot, {}).get("kind", "")).lower()

    def item(self, slot, item_id):
        return next((i for i in self.slots.get(slot, {}).get("items", []) if i.get("id") == item_id), None)

    def selected(self, slot, selection):
        if slot in selection:
            return selection[slot]
        return self.slots.get(slot, {}).get("defaultItemId")

    def active_tags(self, selection):
        tags = set()
        for slot in self.slots:
            item = self.item(slot, self.selected(slot, selection))
            if item:
                tags.update(item.get("tags") or [])
        return tags

    def visible(self, layer_key, declared, tags):
        vw = declared or self.visibility_defaults.get(layer_key)
        if not vw:
            return True
        if vw.get("anySelectedHasTag") and not tags & set(vw["anySelectedHasTag"]):
            return False
        if vw.get("noneSelectedHasTag") and tags & set(vw["noneSelectedHasTag"]):
            return False
        return True

    def hidden_slots(self, selection, tags):
        hidden = set()
        for rule in self.rules:
            if rule.get("type") != "MUTEX_TAG":
                continue
            if not tags & set((rule.get("when") or {}).get("anySelectedHasTag") or []):
                continue
            for u in (rule.get("then") or {}).get("unset") or []:
                slot = u.get("slot")
                if slot in self.slots and self.selected(slot, selection) == self.slots[slot].get("defaultItemId"):
                    hidden.add(slot)
        return hidden

    def colors(self, selection):
        """Recolor map: SVG element id -> hex, from the palettes the editor exposes."""
        out = {}
        for part_id, binding in self.bindings.items():
            slot, _, tone = binding.partition(".")
            if slot not in self.reachable_palettes or self.kind(slot) != "palette":
                continue
            item = self.item(slot, self.selected(slot, selection))
            hex_ = (item or {}).get("palette", {}).get(tone)
            if hex_:
                out[part_id] = hex_
        return out

    def background(self, selection):
        item = self.item("background_palette", self.selected("background_palette", selection))
        return (item or {}).get("palette", {}).get("color")

    def item_layers(self, slot, item_id):
        """Every layer of one item (slot "base": the base body and face), visibility not applied."""
        specs = (self.raw.get("base") or {}).get("layers", []) if slot == "base" \
            else (self.item(slot, item_id) or {}).get("layers", [])
        out = []
        for layer in specs:
            assets = layer.get("assets") or {}
            if assets.get("svg"):
                out.append(Layer(layer["layerKey"], slot, item_id, self.dir / assets["svg"],
                                 self.dir / assets["lottie"] if assets.get("lottie") else None,
                                 self.bands.get(layer["layerKey"], 0)))
        return out

    def selected_items(self, selection):
        """(slot, item) of every asset item a selection wears, base first (emoji excluded)."""
        out = [("base", "-")]
        for slot in self.slots:
            if self.kind(slot) == "asset" and slot != "emoji":
                item_id = self.selected(slot, selection)
                if item_id and self.item(slot, item_id):
                    out.append((slot, item_id))
        return out

    def layers(self, selection):
        """Visible layers of a selection, back to front."""
        tags = self.active_tags(selection)
        hidden = self.hidden_slots(selection, tags)
        out = []

        def add(layer, slot, item_id):
            if not self.visible(layer["layerKey"], layer.get("visibleWhen"), tags):
                return
            assets = layer.get("assets") or {}
            if not assets.get("svg"):
                return
            out.append(Layer(layer["layerKey"], slot, item_id, self.dir / assets["svg"],
                             self.dir / assets["lottie"] if assets.get("lottie") else None,
                             self.bands.get(layer["layerKey"], 0)))

        for layer in (self.raw.get("base") or {}).get("layers", []):
            add(layer, "base", "-")
        for slot, spec in self.slots.items():
            if self.kind(slot) != "asset" or slot == "emoji" or slot in hidden:
                continue
            item = self.item(slot, self.selected(slot, selection))
            for layer in (item or {}).get("layers", []):
                add(layer, slot, item["id"])
        return sorted(out, key=lambda l: l.band)  # stable: same band keeps catalog order
