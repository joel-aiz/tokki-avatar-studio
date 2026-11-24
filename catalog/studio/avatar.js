// Avatar Studio (the catalog, drawing an avatar, the saved sets, the editor (편집) and 세트).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  const RAW = window.AVATAR_CATALOG, FILES = window.AVATAR_FILES || {}, THUMBS = window.AVATAR_THUMBS || {};
  const $ = (id) => document.getElementById(id);
  if (!RAW) {  // (not met through boot.js: with no catalog it loads catalogs.js alone, whose 「카탈로그 없음」 says what to do)
    document.body.innerHTML = "<p style='padding:20px'>viewer-data.js 가 없습니다. <code>python3 tools/build_catalog_viewer.py</code> 를 먼저 실행하세요.</p>";
    throw new Error("viewer-data.js is missing");  // (the scripts after this one fail too: the page says why)
  }
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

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
  // a stored combination back into a selection: unknown slots / items are dropped
  function sanitizeSelection(raw) {
    const sel = {}, dropped = [];
    for (const [key, id] of Object.entries(raw || {})) {
      if (!slots[key]) { dropped.push(key); continue; }
      if (id === null || findItem(key, id)) sel[key] = id;
      else dropped.push(`${key}/${id}`);
    }
    for (const [key, slot] of Object.entries(slots)) {
      if (slot.required && slot.defaultItemId && sel[key] == null) sel[key] = slot.defaultItemId;
    }
    return { sel, dropped };
  }

  // ---------------------------------------------------------------- random combinations
  const RARE_SLOTS = new Set(["setup", "spitem", "bditem", "bddeco", "beard"]);  // usually left empty
  const tabSlotOrder = (() => {  // slots in editor tab order
    const out = [];
    const walk = (tabs) => tabs.forEach((t) => { if (t.slotKey) out.push(t.slotKey); walk(t.children); });
    walk(catalog.tabs);
    return out;
  })();
  const orderIndex = (key) => (tabSlotOrder.includes(key) ? tabSlotOrder.indexOf(key) : tabSlotOrder.length);
  const randomSlots = () => Object.keys(slots).filter((key) => key !== "emoji" && slots[key].items.length &&
    (slots[key].kind === "asset" || reachablePalettes.has(key))).sort((a, b) => orderIndex(a) - orderIndex(b));
  function randomSelection(keepFrom = null, keep = new Set()) {
    let sel = defaultSelection();
    const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];
    for (const key of randomSlots()) {  // kept slots first, so the rules see them
      if (keep.has(key) && keepFrom) sel = applySelection(sel, key, selectedItemId(key, keepFrom) ?? null);
    }
    for (const key of randomSlots()) {
      if (keep.has(key)) continue;
      const slot = slots[key];
      if (!slot.required && Math.random() < (RARE_SLOTS.has(key) ? 0.75 : 0.4)) {
        sel = applySelection(sel, key, null);
        continue;
      }
      const locks = disableState(sel);
      const choices = slot.items.filter((i) => !isDisabled(locks, key, i.id));
      if (choices.length) sel = applySelection(sel, key, pick(choices).id);
    }
    return sel;
  }

  // ---------------------------------------------------------------- drawing
  function recolorSvg(xml, colorMap) {  // recolor-svg.ts
    const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    let out = xml;
    for (const [id, color] of Object.entries(colorMap)) {
      out = out.replace(new RegExp(`<[^>]*\\bid="${escapeRe(id)}"[^>]*>`, "g"), (tag) =>
        /\bfill="[^"]*"/.test(tag) ? tag.replace(/\bfill="[^"]*"/, `fill="${color}"`)
                                   : tag.replace(/\s*\/?>$/, (end) => ` fill="${color}"${end}`));
    }
    return out;
  }
  const svgUri = (xml) => "data:image/svg+xml;charset=utf-8," + encodeURIComponent(xml);
  const hexRgba = (hex) => [0, 2, 4].map((i) => parseInt(hex.replace("#", "").slice(i, i + 2), 16) / 255).concat(1);
  function paintShapes(shapes, rgba) {  // lottie-react-native colorFilters: fills/strokes under a named layer
    for (const s of shapes || []) {
      if ((s.ty === "fl" || s.ty === "st") && s.c) {
        if (!s.c.a) s.c.k = rgba;
        else (s.c.k || []).forEach((kf) => { if (kf.s) kf.s = rgba; if (kf.e) kf.e = rgba; });
      }
      if (s.it) paintShapes(s.it, rgba);
    }
  }
  function recolorLottie(anim, colorMap) {
    const data = structuredClone(anim);
    const assets = new Map((data.assets || []).map((a) => [a.id, a]));
    const paintLayer = (layer, rgba, depth = 0) => {
      paintShapes(layer.shapes, rgba);
      const comp = layer.refId && assets.get(layer.refId);
      if (comp && comp.layers && depth < 8) comp.layers.forEach((l) => paintLayer(l, rgba, depth + 1));
    };
    const visit = (layers) => (layers || []).forEach((l) => { if (colorMap[l.nm]) paintLayer(l, hexRgba(colorMap[l.nm])); });
    visit(data.layers);
    (data.assets || []).forEach((a) => visit(a.layers));
    return data;
  }
  function destroyAvatar(frame) {
    (frame._anims || []).forEach((a) => a.destroy());
    frame._anims = [];
    frame.innerHTML = "";
    frame.classList.remove("ghost");  // (an item tab's nothing-picked place: items.js sayListPreview)
    if (frame.id === "frame") $("acting-now").hidden = true;  // (the acting shows it again as it plays)
  }
  // the ring turning over the preview (#frame-busy, in .frame-holder) while what it is to play is being made: a generate
  // job (the 아바타 tab), an item's preview asked of the server (헤어 · 악세사리 · 바디템). Off when a tab is opened
  const frameBusy = (on) => { $("frame-busy").hidden = !on; };
  // draws a combination into a .frame; still = first frame only (thumbnails). `only`: the parts drawn (p => bool, all
  // by default); `box`: the area [x0, y0, x1, y1] (canvas px) the frame shows, fitted as a Lottie of that area is (an
  // item alone, as the item previews cut it)
  function drawAvatar(frame, sel, { animate = false, emoji = true, only = null, box = null } = {}) {
    destroyAvatar(frame);
    const r = resolveAvatar(sel);
    frame.style.background = r.background || "#ffffff";
    let into = frame;
    if (box) {  // (the whole canvas scaled and moved so the box fills the frame as xMidYMid meet: the frame is the canvas' shape)
      const [w, h] = manifest?.canvas || [545, 763], [x0, y0, x1, y1] = box;
      const k = Math.min(w / (x1 - x0), h / (y1 - y0));
      into = document.createElement("div");
      into.className = "still-crop";
      Object.assign(into.style, { width: `${k * 100}%`, height: `${k * 100}%`,
                                  left: `${(((w - (x1 - x0) * k) / 2 - x0 * k) / w) * 100}%`,
                                  top: `${(((h - (y1 - y0) * k) / 2 - y0 * k) / h) * 100}%` });
      frame.appendChild(into);
    }
    const play = (container, anim, colorMap) => {
      const a = lottie.loadAnimation({ container, renderer: "svg", loop: true, autoplay: animate,
                                       animationData: recolorLottie(anim, colorMap) });
      if (!animate) a.goToAndStop(0, true);
      frame._anims.push(a);
    };
    for (const p of r.parts) {
      if (only && !only(p)) continue;
      const div = document.createElement("div");
      div.className = "layer";
      div.style.zIndex = p.z;
      const anim = p.lottie && FILES[p.lottie], file = p.svg && FILES[p.svg];
      if (anim && typeof anim === "object") play(div, anim, r.colorMap);
      else {
        const img = new Image();
        img.alt = "";
        img.src = typeof file === "string" ? svgUri(recolorSvg(file, r.colorMap)) : p.svg;
        div.appendChild(img);
      }
      into.appendChild(div);
    }
    const emojiAnim = emoji && !only && r.emoji && FILES[r.emoji];
    if (emojiAnim && typeof emojiAnim === "object") {
      const div = document.createElement("div");
      div.className = "emoji";
      frame.appendChild(div);
      play(div, emojiAnim, {});
    }
    return r;
  }
  function miniFrame(sel) {
    const frame = document.createElement("div");
    frame.className = "frame mini";
    drawAvatar(frame, sel);
    return frame;
  }

  // ---------------------------------------------------------------- saved sets
  // With the studio server: one file per set in sets/ (tools/studio_server.py, api/sets); sets
  // an older page left in this browser move there once (the old list stays under a backup key).
  // Opened from file://: in this browser (localStorage).
  const SERVER = location.protocol === "http:" || location.protocol === "https:";
  const STORE_KEY = "avatar-studio:sets", MOVED_KEY = "avatar-studio:sets:moved";
  function loadLocalSets() {
    try {
      const v = JSON.parse(localStorage.getItem(STORE_KEY) || "[]");
      return Array.isArray(v) ? v.filter((s) => s && s.id && s.selection) : [];
    } catch { return []; }
  }
  function storeLocalSets(list) {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(list)); noteBox("saved-fail", ""); return true; }
    catch { noteBox("saved-fail", "이 브라우저에서는 저장할 수 없습니다. JSON으로 내보내 주세요."); return false; }
  }
  let sets = SERVER ? [] : loadLocalSets();
  const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  // keep one added or changed set (sets already holds it); false if it could not be kept
  async function keepSet(set) {
    if (!SERVER) return storeLocalSets(sets);
    try {
      await fetchJson(`api/sets/${encodeURIComponent(set.id)}`, {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(set) });
      noteBox("saved-fail", "");
      return true;
    } catch (e) { noteBox("saved-fail", "세트를 저장하지 못했습니다: " + e.message); return false; }
  }
  async function forgetSet(id) {  // sets no longer holds it
    if (!SERVER) return storeLocalSets(sets);
    try { await fetchJson(`api/sets/${encodeURIComponent(id)}`, { method: "DELETE" }); noteBox("saved-fail", ""); return true; }
    catch (e) { noteBox("saved-fail", "세트를 지우지 못했습니다: " + e.message); return false; }
  }
  async function loadServerSets() {
    let stored;
    try { stored = (await fetchJson("api/sets")).sets; }
    catch (e) { noteBox("saved-fail", "세트를 불러오지 못했습니다: " + e.message); return; }
    const known = new Set(stored.map((s) => s.id));
    const local = loadLocalSets(), moved = local.filter((s) => !known.has(s.id));
    const kept = [];
    for (const s of moved) {
      try {
        kept.push(await fetchJson(`api/sets/${encodeURIComponent(s.id)}`, {
          method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(s) }));
      } catch { /* stays in the browser: moved on the next load */ }
    }
    if (local.length && kept.length === moved.length) {  // all moved: the browser list is done with
      try { localStorage.setItem(MOVED_KEY, localStorage.getItem(STORE_KEY)); localStorage.removeItem(STORE_KEY); }
      catch { /* nothing to clean up */ }
    }
    sets = [...stored, ...kept].sort((a, b) => a.createdAt - b.createdAt);
    if (kept.length) toast(`브라우저에 있던 세트 ${kept.length}개를 sets/ 폴더로 옮겼습니다`);
  }

  // ---------------------------------------------------------------- state
  let selection = defaultSelection(), history = [], motion = true, showEmoji = true;
  let mode = "edit", tabKey = catalog.tabs[0]?.key, leafKey = null, groupFilter = null;
  let loadedSetId = null;  // the saved set the editor started from (cleared on any change)
  let keepSlots = new Set(["faceexpression_palette"]), randomBatch = [];
  const itemCount = Object.values(slots).reduce((n, s) => n + s.items.length, 0);
  $("meta").textContent = `카탈로그 ${catalog.version} · 슬롯 ${Object.keys(slots).length}개 · 아이템 ${itemCount}개`;

  // the box over a tab for what went wrong there (text only: the tab's own buttons do it again); "" hides it
  function noteBox(id, text) {
    $(id).hidden = !text;
    $(id).querySelector(".need-text").textContent = text || "";
  }
  let toastTimer;
  function toast(text) {
    const t = $("toast");
    t.textContent = text; t.classList.add("show");
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 1800);
  }

  // 내보내기's notice: a bar at the bottom right saying what was saved and where (`path`: an export's path or folder, as
  // the server answered it), stacked upward (the newest on top), NOTES_MAX at most (the oldest goes). Pressed, the
  // server shows it in the Finder (POST api/export/reveal: a file selected, a folder opened) and the bar goes; when the
  // Finder cannot be opened (a computer that is no Mac, the file gone) it goes all the same and the reason is toasted.
  // ✕ closes it. A bar stays till then
  const NOTES_MAX = 5;
  function noteSaved(text, path) {
    const list = $("notes"), bar = document.createElement("div");
    bar.className = "note-bar";
    bar.innerHTML = `<button type="button" class="note-open" title="Finder에서 엽니다"><b>${esc(text)}</b>` +
      `<span class="note-path">${esc(path)}</span><span class="note-hint">클릭하면 Finder에서 엽니다</span></button>` +
      `<button type="button" class="note-x" aria-label="알림 닫기" title="닫기">✕</button>`;
    bar.querySelector(".note-x").onclick = () => bar.remove();
    bar.querySelector(".note-open").onclick = async () => {
      bar.remove();
      try {
        await fetchJson("api/export/reveal", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
      } catch (e) {
        toast(`Finder를 열지 못했습니다: ${e.message}`);
      }
    };
    list.append(bar);
    while (list.children.length > NOTES_MAX) list.firstElementChild.remove();
  }

  // A line of text asked for in the page: the text, or null when cancelled (Esc, 취소, a click outside), as
  // prompt() answers. prompt() itself is not there in the standalone app's window. Answered by the form's own
  // submit, not a key handler: an Enter that only ends a Korean syllable being composed does not answer.
  // maxLength (characters, 0 for no limit) is the input's own: the text cannot be typed longer, and a default is cut to it.
  function askText(title, value = "", { maxLength = 0 } = {}) {
    const box = $("ask"), input = $("ask-input");
    return new Promise((resolve) => {
      const done = (answer) => {
        box.hidden = true;
        input.removeAttribute("maxlength");  // (the next question has its own limit, or none)
        $("ask-form").onsubmit = $("ask-cancel").onclick = box.onmousedown = box.onkeydown = null;
        resolve(answer);
      };
      $("ask-title").textContent = title;
      if (maxLength > 0) input.setAttribute("maxlength", String(maxLength)); else input.removeAttribute("maxlength");
      input.value = maxLength > 0 ? value.slice(0, maxLength) : value;
      $("ask-form").onsubmit = (e) => { e.preventDefault(); done(input.value); };
      $("ask-cancel").onclick = () => done(null);
      box.onmousedown = (e) => { if (e.target === box) done(null); };
      box.onkeydown = (e) => { if (e.key === "Escape" && !e.isComposing) { e.preventDefault(); done(null); } };
      box.hidden = false;
      input.focus(); input.select();
    });
  }

  // A yes or no asked in the page, with the buttons' own words (confirm() has only 확인 and 취소): true for `ok`, false
  // when cancelled (Esc, `cancel`, a click outside). `text` is shown as written, its line breaks kept. The focus starts on
  // `cancel`, so an Enter pressed by habit keeps what there is
  function askYes(title, text, { ok = "확인", cancel = "취소" } = {}) {
    const box = $("ask-yes");
    return new Promise((resolve) => {
      const done = (answer) => {
        box.hidden = true;
        $("ask-yes-form").onsubmit = $("ask-yes-cancel").onclick = box.onmousedown = box.onkeydown = null;
        resolve(answer);
      };
      $("ask-yes-title").textContent = title;
      $("ask-yes-text").textContent = text;
      $("ask-yes-ok").textContent = ok;
      $("ask-yes-cancel").textContent = cancel;
      $("ask-yes-form").onsubmit = (e) => { e.preventDefault(); done(true); };
      $("ask-yes-cancel").onclick = () => done(false);
      box.onmousedown = (e) => { if (e.target === box) done(false); };
      box.onkeydown = (e) => { if (e.key === "Escape" && !e.isComposing) { e.preventDefault(); done(false); } };
      box.hidden = false;
      $("ask-yes-cancel").focus();
    });
  }

  // the combination in the page address: #s=<base64url JSON of the effective selection>
  const encodeHash = (sel) => "#s=" + btoa(unescape(encodeURIComponent(JSON.stringify(effectiveSelection(sel)))))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  function selectionFromHash() {
    const m = location.hash.match(/^#s=([\w-]+)$/);
    if (!m) return null;
    try {
      const b64 = m[1].replace(/-/g, "+").replace(/_/g, "/");
      return sanitizeSelection(JSON.parse(decodeURIComponent(escape(atob(b64))))).sel;
    } catch { return null; }
  }

  // ---------------------------------------------------------------- editor side
  function setSelection(next, { remember = true, fromSet = null } = {}) {
    if (remember) history = [...history, selection].slice(-20);
    selection = next;
    loadedSetId = fromSet;
    try { window.history.replaceState(null, "", encodeHash(selection)); } catch { /* file:// may refuse */ }
    renderPreview();
    if (mode === "edit") renderEdit();
    if (mode === "saved") renderSaved();
  }

  function renderPreview() {
    if (mode === "motion") { renderMotion(); return; }
    if (mode === "acting") { renderActing(); return; }
    if (mode === "rig") { renderRig(); return; }
    if (mode === "chat") { renderChat(); return; }
    if (mode === "create") { renderCreate(); return; }
    if (itemsMode() || mode === "itemedit") { renderItemsPreview(); return; }  // (the list draws none: items.js)
    const r = drawAvatar($("frame"), selection, { animate: motion, emoji: showEmoji });
    showPartMotions(r);  // the items that move on their own play (async, once their fragments load)
    $("layers").innerHTML = r.parts.map((p) =>
      `<tr><td>${p.z}</td><td><code>${esc(p.layerKey)}</code><br><span style="color:var(--muted)">${esc(p.slotKey)}/${esc(p.itemId)} · ${p.lottie && FILES[p.lottie] ? "lottie" : "svg"}</span></td></tr>`).join("");
    $("selection").textContent = JSON.stringify({ catalogVersion: catalog.version, selection: effectiveSelection(selection) }, null, 1);
    $("btn-undo").disabled = history.length === 0;
    const set = sets.find((s) => s.id === loadedSetId);
    $("current").innerHTML = set ? `세트 <b>${esc(set.name)}</b>` : "";
  }

  const leafTabs = (tab) => (tab.children.length ? tab.children : [tab]).filter((l) => l.slotKey && slots[l.slotKey]?.items.length);
  const visibleTabs = () => catalog.tabs.filter((t) => leafTabs(t).length);

  function button(text, pressed, onclick, extra = "") {
    const b = document.createElement("button");
    b.type = "button";
    b.innerHTML = extra + esc(text);
    if (pressed !== null) b.setAttribute("aria-pressed", String(pressed));
    b.onclick = onclick;
    return b;
  }

  function renderEdit() {
    const tabs = visibleTabs();
    const tab = tabs.find((t) => t.key === tabKey) || tabs[0];
    tabKey = tab.key;
    $("tabs").replaceChildren(...tabs.map((t) =>
      button(t.label, t.key === tabKey, () => { tabKey = t.key; leafKey = null; groupFilter = null; renderEdit(); })));
    const leaves = leafTabs(tab);
    if (!leaves.some((l) => l.key === leafKey)) leafKey = leaves[0].key;
    $("subtabs").replaceChildren(...(tab.children.length ? leaves.map((l) =>
      button(l.label, l.key === leafKey, () => { leafKey = l.key; groupFilter = null; renderEdit(); })) : []));
    renderGrid(leaves.find((l) => l.key === leafKey));
  }

  function renderGrid(leaf) {
    const slot = slots[leaf.slotKey];
    $("groups").replaceChildren(...(slot.itemGroups.length ? [
      button("전체", groupFilter === null, () => { groupFilter = null; renderGrid(leaf); }),
      ...slot.itemGroups.map((g) => button(g.label, groupFilter === g.id, () => { groupFilter = g.id; renderGrid(leaf); },
                                           g.thumb ? `<img src="${esc(g.thumb)}" alt="">` : "")),
    ] : []));
    const kindText = slot.kind === "palette" ? `팔레트 · ${esc(slot.paletteSchema || "single")}`
      : `에셋 · layerKeys ${slot.layerKeys.map((k) => `<code>${esc(k)}</code>`).join(" ")}`;
    $("slotinfo").innerHTML = `<code>${esc(slot.key)}</code> · ${kindText} · 아이템 ${slot.items.length}개` +
      (slot.required ? ` · 필수(기본 <code>${esc(slot.defaultItemId)}</code>)` : "");

    const current = selectedItemId(slot.key, selection) ?? null;
    const locks = disableState(selection);
    const cell = (id, inner, locked) => {
      const c = document.createElement("div");
      c.className = "cell" + (current === id ? " selected" : "") + (locked ? " locked" : "");
      c.innerHTML = inner;
      c.title = id ?? "없음";
      if (!locked) c.onclick = () => setSelection(applySelection(selection, slot.key, id));
      return c;
    };
    const itemCell = (item) => {
      const acq = item.monetization?.acquisition || "FREE";
      const price = item.monetization?.prices?.[0];
      const badge = acq === "PURCHASE" && price ? `${price.amount.toLocaleString()}P` : ({ FREE: "무료", EVENT: "이벤트" }[acq] || acq);
      let visual;
      if (slot.kind === "palette") {
        const tones = Object.values(item.palette);
        visual = `<div class="swatch">${(tones.length > 1 ? tones : [swatchHex(item, slot.key)]).map((h) => `<i style="background:${esc(h)}"></i>`).join("")}</div>`;
      } else {
        const thumb = THUMBS[`${slot.key}/${item.id}`];
        visual = thumb ? `<img class="thumb" loading="lazy" src="${esc(thumb)}" alt="">` : `<div class="none">미리보기 없음</div>`;
      }
      const moves = itemMotionText(slot.key, item.id);  // parts that move on their own (accessories.py, hair_motion.py)
      const motionBadge = moves ? `<span class="badge motion" title="${esc(moves)}">모션</span>` : "";
      return cell(item.id, `${visual}<div class="name">${esc(item.id)}</div><span class="badge ${esc(acq)}">${esc(badge)}</span>${motionBadge}`,
                  isDisabled(locks, slot.key, item.id));
    };
    const gridOf = (cells) => {
      const g = document.createElement("div");
      g.className = "grid";
      g.replaceChildren(...cells);
      return g;
    };
    const noneCell = slot.required ? [] : [cell(null, `<div class="none">없음</div><div class="name">없음</div>`, false)];

    // "전체" of a slot with item groups (e.g. the faces: 인상 1/2/3): one row per group
    if (slot.itemGroups.length && groupFilter === null) {
      const sections = [];
      if (noneCell.length) sections.push(gridOf(noneCell));
      const groupIds = new Set(slot.itemGroups.map((g) => g.id));
      const others = slot.items.filter((i) => !groupIds.has(i.group));
      for (const g of [...slot.itemGroups, ...(others.length ? [{ id: null, label: "기타" }] : [])]) {
        const members = g.id === null ? others : slot.items.filter((i) => i.group === g.id);
        if (!members.length) continue;
        const section = document.createElement("section");
        section.className = "group-section";
        section.innerHTML = `<h3>${g.thumb ? `<img src="${esc(g.thumb)}" alt="">` : ""}${esc(g.label)}` +
          `<span>${members.length}개</span></h3>`;
        section.appendChild(gridOf(members.map(itemCell)));
        sections.push(section);
      }
      $("grid").replaceChildren(...sections);
      return;
    }

    const items = slot.items.filter((i) => !groupFilter || i.group === groupFilter);
    $("grid").replaceChildren(gridOf([...noneCell, ...items.map(itemCell)]));
    if (!items.length) $("grid").innerHTML = `<p class="empty">아이템이 없습니다.</p>`;
  }

  // ---------------------------------------------------------------- 세트: the sets saved, or random ones to pick from
  let setsView = "saved";
  function renderSets() {
    document.querySelectorAll("#sets-view button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === setsView)));
    $("sets-saved").hidden = setsView !== "saved";
    $("sets-random").hidden = setsView !== "random";
    // thumbnails hold lottie players: free the hidden view's
    if (setsView !== "random") $("random-cards").querySelectorAll(".frame").forEach(destroyAvatar);
    if (setsView !== "saved") $("saved-cards").querySelectorAll(".frame").forEach(destroyAvatar);
    if (setsView === "random") { renderKeepChips(); randomBatch.length ? renderRandom() : reroll(); }
    renderSaved();
  }
  document.querySelectorAll("#sets-view button").forEach((b) => { b.onclick = () => { setsView = b.dataset.view; renderSets(); }; });

  // ---------------------------------------------------------------- random combinations
  const RANDOM_COUNT = 12;
  const slotLabel = (() => {
    const out = {};
    const walk = (tabs) => tabs.forEach((t) => { if (t.slotKey) out[t.slotKey] = t.label; walk(t.children); });
    walk(catalog.tabs);
    return (key) => out[key] || key;
  })();
  function renderKeepChips() {
    $("keep-chips").replaceChildren(...randomSlots().map((key) => button(slotLabel(key), keepSlots.has(key), () => {
      keepSlots.has(key) ? keepSlots.delete(key) : keepSlots.add(key);
      renderKeepChips();
    })));
  }
  function reroll() {
    randomBatch = Array.from({ length: RANDOM_COUNT }, () => randomSelection(selection, keepSlots));
    renderRandom();
  }
  function renderRandom() {
    const cards = $("random-cards");
    cards.querySelectorAll(".frame").forEach(destroyAvatar);
    cards.replaceChildren(...randomBatch.map((sel, i) => {
      const card = document.createElement("div");
      card.className = "card";
      card.title = "왼쪽 아바타로 가져오기";
      card.appendChild(miniFrame(sel));
      const name = document.createElement("div");
      name.className = "name"; name.textContent = `조합 ${i + 1}`;
      card.appendChild(name);
      const actions = document.createElement("div");
      actions.className = "actions";
      actions.append(
        button("저장", null, (e) => { e.stopPropagation(); setSelection(sel); openSaveForm(); }),
        button("편집", null, (e) => { e.stopPropagation(); setSelection(sel); setMode("edit"); }));
      card.appendChild(actions);
      card.onclick = () => { setSelection(sel); toast(`조합 ${i + 1}을 가져왔습니다`); };
      return card;
    }));
  }

  // ---------------------------------------------------------------- saved panel
  const fmtDate = (ms) => new Date(ms).toLocaleString("ko-KR", { dateStyle: "short", timeStyle: "short" });
  function renderSaved() {
    $("saved-count").textContent = sets.length ? `(${sets.length})` : "";
    $("saved-note").textContent = SERVER ? "세트는 저장소의 sets/ 폴더에 세트마다 파일로 저장됩니다."
      : "세트는 이 브라우저에 저장됩니다. 옮기거나 보관할 때는 세트 파일로 내보내세요.";
    if (mode !== "saved" || setsView !== "saved") return;
    const cards = $("saved-cards");
    cards.querySelectorAll(".frame").forEach(destroyAvatar);
    if (!sets.length) {
      cards.innerHTML = `<p class="empty">저장한 세트가 없습니다. <b>저장하기</b>로 왼쪽의 지금 아바타를 저장하세요.</p>`;
      return;
    }
    cards.replaceChildren(...[...sets].reverse().map((set) => {
      const { sel, dropped } = sanitizeSelection(set.selection);
      const card = document.createElement("div");
      card.className = "card" + (set.id === loadedSetId ? " selected" : "");
      card.title = "이 조합 불러오기";
      card.appendChild(miniFrame(sel));
      card.insertAdjacentHTML("beforeend",
        `<div class="name">${esc(set.name)}</div><div class="sub">${esc(fmtDate(set.createdAt))}</div>` +
        (dropped.length ? `<div class="sub missing" title="${esc(dropped.join(", "))}">없는 아이템 ${dropped.length}개</div>` : ""));
      const actions = document.createElement("div");
      actions.className = "actions";
      actions.append(
        button("모션", null, (e) => {
          e.stopPropagation();
          setSelection(sanitizeSelection(set.selection).sel, { fromSet: set.id });
          setMode("motion");
        }),
        button("이름 변경", null, async (e) => {
          e.stopPropagation();
          const name = ((await askText("세트 이름", set.name, { maxLength: 40 })) || "").trim().slice(0, 40);
          if (!name) return;
          set.name = name;
          keepSet(set);
          renderSaved(); renderPreview();
        }),
        button("삭제", null, (e) => {
          e.stopPropagation();
          if (!confirm(`'${set.name}' 세트를 삭제할까요?`)) return;
          sets = sets.filter((s) => s.id !== set.id);
          forgetSet(set.id);
          if (loadedSetId === set.id) loadedSetId = null;
          renderSaved(); renderPreview();
        }));
      actions.lastChild.classList.add("danger");
      card.appendChild(actions);
      card.onclick = () => {
        const { sel: loaded, dropped } = sanitizeSelection(set.selection);
        setSelection(loaded, { fromSet: set.id });
        toast(dropped.length ? `'${set.name}' 불러옴 · 카탈로그에 없는 항목 ${dropped.length}개 제외` : `'${set.name}' 불러옴`);
      };
      return card;
    }));
  }

  function openSaveForm() {
    $("save-form").classList.add("open");
    const input = $("save-name");
    input.value = `세트 ${sets.length + 1}`;
    input.focus(); input.select();
  }
  $("save-form").onsubmit = async (e) => {
    e.preventDefault();
    const name = $("save-name").value.trim().slice(0, 40) || `세트 ${sets.length + 1}`;
    const set = { id: newId(), name, createdAt: Date.now(), catalogVersion: catalog.version,
                  selection: effectiveSelection(selection) };
    sets = [...sets, set];
    if (!(await keepSet(set))) { sets = sets.filter((s) => s !== set); return; }
    loadedSetId = set.id;
    $("save-form").classList.remove("open");
    renderSaved(); renderPreview();
    toast(`'${name}' 저장됨`);
  };
  $("save-cancel").onclick = () => $("save-form").classList.remove("open");

  $("btn-export").onclick = () => {
    if (!sets.length) { toast("내보낼 세트가 없습니다"); return; }
    const blob = new Blob([JSON.stringify({ format: "avatar-studio-sets", version: 1, catalogVersion: catalog.version, sets }, null, 1)],
                          { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `avatar-sets-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  $("btn-import").onclick = () => $("import-file").click();
  $("import-file").onchange = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      const list = Array.isArray(data) ? data : data.sets;
      if (!Array.isArray(list)) throw new Error("sets 목록이 없습니다");
      const known = new Set(sets.map((s) => s.id));
      const added = list
        .filter((s) => s && typeof s === "object" && s.selection && typeof s.selection === "object")
        .map((s) => ({ id: typeof s.id === "string" && /^[\w-]{1,64}$/.test(s.id) && !known.has(s.id) ? s.id : newId(),
                       name: String(s.name || "가져온 세트").slice(0, 40),
                       createdAt: Number(s.createdAt) || Date.now(),
                       catalogVersion: String(s.catalogVersion || ""),
                       selection: s.selection }));
      sets = [...sets, ...added];
      if (SERVER) { for (const s of added) await keepSet(s); } else storeLocalSets(sets);
      renderSaved();
      toast(`세트 ${added.length}개를 가져왔습니다`);
    } catch (err) {
      noteBox("saved-fail", "가져오지 못했습니다: " + err.message);
    }
  };
