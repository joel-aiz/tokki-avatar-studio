// Avatar Studio: the catalog as the studio reads it and the selection · rules · palette calculations on it (no
// page, no DOM): the studio loads it before avatar.js (boot.js STUDIO_SCRIPTS), and the release viewer page loads
// the same file. A classic script: what it declares at its top level the scripts after it use. It takes the catalog
// (window.AVATAR_CATALOG) as given: boot.js loads the studio's scripts only when there is one.
"use strict";

  const RAW = window.AVATAR_CATALOG, FILES = window.AVATAR_FILES || {}, THUMBS = window.AVATAR_THUMBS || {};

  // ---------------------------------------------------------------- catalog (catalog.ts parseCatalog)
  const LOCALE = "ko";
  const label = (v) => typeof v === "string" ? v : (v && typeof v === "object" ? (v[LOCALE] ?? v.ko ?? "-") : "-");
  const parseTabs = (list) => (list || []).map((t) => ({
    key: t.key, type: t.type || "", label: label(t.label), order: t.order || 0, slotKey: t.slot,
    children: parseTabs(t.children),
  })).sort((a, b) => a.order - b.order);
  const slots = {};
  for (const [key, s] of Object.entries(RAW.slots || {})) {
    slots[key] = {
      key, kind: String(s.kind || "").toLowerCase(), required: !!s.required, defaultItemId: s.defaultItemId,
      layerKeys: s.layerKeys || [], paletteSchema: s.paletteSchema,
      items: (s.items || []).map((it) => ({ ...it, tags: it.tags || [], layers: it.layers || [], palette: it.palette || {} })),
      itemGroups: Object.entries(s.itemGroups || {}).map(([id, g]) => ({
        id, label: label(g.label), order: g.order || 0, thumb: g.thumbnailUrl,
      })).sort((a, b) => a.order - b.order),
    };
  }
  const rules = (RAW.rules || []).map((r) => {
    const disable = (r.then && r.then.disable) || [];
    return {
      id: r.id, type: r.type || "", enabled: r.enabled !== false, priority: r.priority || 0,
      triggerTags: (r.when && r.when.anySelectedHasTag) || [],
      unsetSlots: ((r.then && r.then.unset) || []).map((u) => u.slot).filter(Boolean),
      disableSlots: disable.filter((d) => d.slot && !(d.items && d.items.length)).map((d) => d.slot),
      disableItems: disable.filter((d) => d.slot && d.items && d.items.length),
      scopeSlot: r.then && r.then.scope,
    };
  });
  const catalog = {
    version: RAW.version || "", tabs: parseTabs(RAW.tabs), slots, rules,
    base: (RAW.base && RAW.base.layers) || [], layerBands: RAW.layerBands || {},
    colorBindings: RAW.colorBindings || {}, layerVisibilityDefaults: RAW.layerVisibilityDefaults || {},
  };
  const findItem = (slotKey, id) => (slots[slotKey] ? slots[slotKey].items.find((i) => i.id === id) : undefined);

  // ---------------------------------------------------------------- visibility.ts
  const selectedItemId = (slotKey, sel) =>
    Object.prototype.hasOwnProperty.call(sel, slotKey) ? (sel[slotKey] ?? undefined) : slots[slotKey]?.defaultItemId;
  function activeTagSet(sel) {
    const tags = new Set();
    for (const key of Object.keys(slots)) {
      const item = findItem(key, selectedItemId(key, sel));
      if (item) item.tags.forEach((t) => tags.add(t));
    }
    return tags;
  }
  const intersects = (tags, active) => tags.some((t) => active.has(t));
  function isVisible(vw, active) {
    if (!vw) return true;
    if (vw.anySelectedHasTag && !intersects(vw.anySelectedHasTag, active)) return false;
    if (vw.noneSelectedHasTag && intersects(vw.noneSelectedHasTag, active)) return false;
    return true;
  }
  const isLayerVisible = (layerKey, declared, active) =>
    isVisible(declared ?? catalog.layerVisibilityDefaults[layerKey], active);

  // ---------------------------------------------------------------- rules.ts
  function hiddenSlotsByRules(sel, active) {
    const hidden = new Set();
    for (const rule of rules) {
      if (!rule.enabled || rule.type !== "MUTEX_TAG" || !intersects(rule.triggerTags, active)) continue;
      for (const key of rule.unsetSlots) {
        if (slots[key] && selectedItemId(key, sel) === slots[key].defaultItemId) hidden.add(key);
      }
    }
    return hidden;
  }

  // ---------------------------------------------------------------- palette.ts
  const reachablePalettes = (() => {
    const out = new Set();
    const walk = (tabs) => tabs.forEach((t) => {
      if (t.slotKey && slots[t.slotKey]?.kind === "palette") out.add(t.slotKey);
      walk(t.children);
    });
    walk(catalog.tabs);
    return out;
  })();
  function paletteValue(slotKey, tone, sel) {
    const slot = slots[slotKey];
    if (!slot || slot.kind !== "palette") return undefined;
    return findItem(slotKey, selectedItemId(slotKey, sel))?.palette[tone];
  }
  function paletteResolved(sel) {
    const out = {};
    for (const [partId, binding] of Object.entries(catalog.colorBindings)) {
      const dot = binding.indexOf(".");
      if (dot < 0) continue;
      const slotKey = binding.slice(0, dot);
      if (!reachablePalettes.has(slotKey)) continue;
      const hex = paletteValue(slotKey, binding.slice(dot + 1), sel);
      if (hex !== undefined) out[partId] = hex;
    }
    return out;
  }
  function swatchHex(item, paletteSlotKey) {  // catalog.ts representativeSwatchHex
    const prefix = paletteSlotKey + ".";
    const bound = Object.values(catalog.colorBindings).filter((b) => b.startsWith(prefix)).sort();
    for (const b of bound) { const hex = item.palette[b.slice(prefix.length)]; if (hex) return hex; }
    return item.palette.color ?? Object.values(item.palette)[0];
  }

  // ---------------------------------------------------------------- resolve.ts
  function resolveAvatar(sel) {
    const active = activeTagSet(sel), hidden = hiddenSlotsByRules(sel, active), colorMap = paletteResolved(sel);
    const parts = [];
    const push = (layer, slotKey, itemId) => {
      if (!isLayerVisible(layer.layerKey, layer.visibleWhen, active)) return;
      const a = layer.assets || {};
      parts.push({ layerKey: layer.layerKey, slotKey, itemId, svg: a.svg ?? a.png, lottie: a.lottie,
                   z: catalog.layerBands[layer.layerKey] ?? 0 });
    };
    catalog.base.forEach((l) => push(l, "base", "-"));
    for (const [key, slot] of Object.entries(slots)) {
      if (slot.kind !== "asset" || key === "emoji" || hidden.has(key)) continue;
      const item = findItem(key, selectedItemId(key, sel));
      if (item) item.layers.forEach((l) => push(l, key, item.id));
    }
    parts.sort((a, b) => a.z - b.z);
    const emojiItem = findItem("emoji", selectedItemId("emoji", sel));
    const emojiLayer = emojiItem?.layers.find((l) => l.assets && l.assets.lottie);
    return { parts, colorMap, background: paletteValue("background_palette", "color", sel),
             emoji: emojiLayer ? emojiLayer.assets.lottie : undefined };
  }

  // ---------------------------------------------------------------- editor.ts
  function applySelection(sel, slotKey, itemId) {
    let next = { ...sel, [slotKey]: itemId };
    if (itemId != null) {
      const tags = new Set(findItem(slotKey, itemId)?.tags || []);
      const firing = rules.filter((r) => r.enabled && r.type === "MUTEX_TAG" && r.triggerTags.some((t) => tags.has(t)))
        .sort((a, b) => b.priority - a.priority);
      for (const rule of firing) for (const key of rule.unsetSlots) next[key] = null;
    }
    for (const [key, slot] of Object.entries(slots)) {
      if (slot.required && slot.defaultItemId && next[key] == null) next[key] = slot.defaultItemId;
    }
    return next;
  }
  function disableState(sel) {
    const active = activeTagSet(sel), lockedSlots = new Set(), lockedItems = new Map();
    const lock = (slot, ids) => { const s = lockedItems.get(slot) || new Set(); ids.forEach((i) => s.add(i)); lockedItems.set(slot, s); };
    for (const rule of rules) {
      if (!rule.enabled) continue;
      if (rule.type === "MUTEX_TAG") {
        if (!intersects(rule.triggerTags, active)) continue;
        rule.disableSlots.forEach((s) => lockedSlots.add(s));
        rule.disableItems.forEach((t) => lock(t.slot, t.items));
      } else if (rule.type === "MUTEX_GROUP") {
        const scope = rule.scopeSlot, slot = scope && slots[scope];
        if (!slot || !rule.triggerTags.length) continue;
        const pickedId = selectedItemId(scope, sel), picked = findItem(scope, pickedId);
        if (!picked || !rule.triggerTags.some((t) => picked.tags.includes(t))) continue;
        lock(scope, slot.items.filter((i) => i.id !== pickedId && rule.triggerTags.some((t) => i.tags.includes(t))).map((i) => i.id));
      }
    }
    return { lockedSlots, lockedItems };
  }
  const isDisabled = (st, slotKey, id) => st.lockedSlots.has(slotKey) || !!st.lockedItems.get(slotKey)?.has(id);
  function defaultSelection() {
    const sel = {};
    for (const [key, slot] of Object.entries(slots)) if (slot.defaultItemId) sel[key] = slot.defaultItemId;
    return sel;
  }
  // every slot's effective item (null = none): the saved / shared form of a combination
  function effectiveSelection(sel) {
    const out = {};
    for (const key of Object.keys(slots)) out[key] = selectedItemId(key, sel) ?? null;
    return out;
  }
  // a stored combination (a set, the page address) back into a selection: unknown slots / items are dropped, a required slot is
  // never empty. -> {sel, dropped: ["slot", "slot/item"]}. `slots` is a plain object: a key is a slot only when it is one of its
  // own ("constructor", "__proto__", "toString" are none), so what a stored combination names cannot reach what every object has
  function sanitizeSelection(raw) {
    const sel = {}, dropped = [];
    for (const [key, id] of Object.entries(raw || {})) {
      if (!Object.hasOwn(slots, key)) { dropped.push(key); continue; }
      if (id === null || findItem(key, id)) sel[key] = id;
      else dropped.push(`${key}/${id}`);
    }
    for (const [key, slot] of Object.entries(slots)) {
      if (slot.required && slot.defaultItemId && sel[key] == null) sel[key] = slot.defaultItemId;
    }
    return { sel, dropped };
  }
