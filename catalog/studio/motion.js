// Avatar Studio (모션: the rigged store, composing a motion, the player, the editor's moving items).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 모션: the rigged store (tools/studio_server.py)
  // catalog/rigged holds per motion the bone tracks (_tracks/<motion>.json, pivot-free), per item
  // a static fragment and, per motion, only the layers that motion changes (pipeline/catalog_rig.py).
  // composeMotion mirrors fragments.compose_layers + catalog_rig.compose.
  const FACE_PREFIXES = ["faceexpression001-", "faceexpression002-", "faceexpression003-", "faceexpression004-"];  // faces the rig's effects are fitted to (인상 1-4)
  const STATUS_TEXT = { ok: "생성됨", partial: "일부 모션만", missing: "없음", error: "오류" };
  let manifest = null, rigMotion = "idle", rigFilter = "all", rigEditing = false, rigPickFor = "manage";
  let rigJob = null, rigToken = 0, rigPaused = false;
  let rigSeqMode = false, rigSequence = [];  // 이어 보기: motions picked in order, played one after another
  const jsonCache = new Map();

  // How long things take, told to the server (POST api/timing -> build/studio_timing.jsonl, next to the server's own
  // times: tools/timing_report.py): each API request till its answer is read, a motion stacked from its fragments,
  // an animation put up (lottie), a job from its start to the manifest read again.
  function reportTiming(what, ms, info = {}) {
    if (!SERVER) return;
    fetch("api/timing", { method: "POST", headers: { "Content-Type": "application/json" },
                          body: JSON.stringify({ what, ms: Math.round(ms), ...info }) })
      .then((res) => res.text()).catch(() => {});  // (its answer read: a request left open keeps the page loading)
  }
  async function fetchJson(url, opts) {
    const started = performance.now();
    const res = await fetch(url, opts);
    const answered = performance.now();
    const data = await res.json().catch(() => ({}));
    if (!url.startsWith("api/jobs/"))  // (a job's progress, asked over and over)
      reportTiming(`fetch ${url}`, performance.now() - started, { wait: Math.round(answered - started),
                                                                  read: Math.round(performance.now() - answered) });
    if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), { status: res.status });
    return data;
  }
  if (window.lottie) {
    const load = lottie.loadAnimation.bind(lottie);
    lottie.loadAnimation = (opts) => {
      const started = performance.now(), anim = load(opts), data = opts.animationData;
      anim.addEventListener("DOMLoaded", () => reportTiming("lottie", performance.now() - started,
        { layers: data?.layers?.length || 0, frames: data ? data.op - data.ip : 0, tab: mode }));
      return anim;
    };
  }
  {
    const compose = composeMotion;
    composeMotion = async (sel, name) => {
      const started = performance.now();
      try { return await compose(sel, name); } finally { reportTiming(`compose ${name}`, performance.now() - started); }
    };
  }
  async function refreshManifest() {
    manifest = await fetchJson("api/manifest");
    jsonCache.clear();
  }
  function selectedItems(sel) {  // catalog_model.Catalog.selected_items
    const out = [["base", "-"]];
    for (const [key, slot] of Object.entries(slots)) {
      if (slot.kind !== "asset" || key === "emoji") continue;
      const id = selectedItemId(key, sel);
      if (id && findItem(key, id)) out.push([key, id]);
    }
    return out;
  }
  // accessories with a secondary motion (manifest "accessories": item -> kinds, from the studio server)
  const ACCESSORY_KINDS = { flap: "날개 파닥임", ear: "귀 까딱임", spin: "회전", flash: "번쩍임", flicker: "일렁임", swing: "흔들기", sparkle: "반짝이",
                           whirl: "돌리기", tap: "탁탁 치기", ripple: "물결",
                           bubble: "비눗방울", slash: "휘두르기", glint: "반사광",
                           power: "전투력 숫자", twinkle: "반짝임", rain: "빗줄기", drip: "빗방울",
                           sway: "살랑", float: "둥실", jelly: "말랑", wiggle: "까딱", fan: "부채 살랑", buzz: "윙윙", steam: "김",
                           tailsway: "꼬리 살랑", pulse: "파동", shake: "위아래 흔들기", billow: "펄럭임",
                           slosh: "출렁임", flame: "불꽃 분사", antenna: "안테나 조정", signal_L: "전파 수신",
                           signal_R: "전파 수신", screen: "화면 롤링 띠", sniff: "킁킁" };
  function accessoryMotionText(item) {
    const kinds = manifest?.accessories?.[item];
    if (!kinds?.length) return "";
    // (an item's own kind, made in the 악세사리 · 바디템 tabs: u_<item>_<n>)
    return [...new Set(kinds.map((k) => (/^u_[A-Za-z]+\d+_\d+$/.test(k) ? "직접 만든 움직임" :
                                         ACCESSORY_KINDS[k.replace(/_(L|R|\d+)$/, "")] || k)))].join(", ");
  }
  // the store key of an item: a face's colorings share one rig (manifest "sharedRigs", catalog_rig.shared_rigs)
  const rigKey = (slot, item) => manifest?.sharedRigs?.[`${slot}/${item}`] || `${slot}/${item}`;
  const itemReady = (slot, item) => new Set(manifest?.items?.[rigKey(slot, item)]?.ready || []);  // up-to-date motions
  function itemStatus(slot, item) {
    const e = manifest?.items?.[rigKey(slot, item)];
    if (!e) return "missing";
    if (e.error) return "error";
    const now = manifest.motionsNow || Object.keys(manifest.motions || {});
    const have = itemReady(slot, item);
    if (!now.some((m) => have.has(m))) return "missing";
    if (!now.every((m) => have.has(m))) return "partial";
    return "ok";
  }
  const itemName = (slot, item) => (slot === "base" ? "기본 몸·얼굴" : `${slotLabel(slot)} · ${item}`);
  function statusChip(slot, item) {  // an item as the 모션 tab shows it: a capsule, its dot the item's state
    const st = manifest ? itemStatus(slot, item) : "missing";
    return `<span class="st-${st}" title="${esc(STATUS_TEXT[st])}">${esc(itemName(slot, item))}</span>`;
  }
  // a tab's items under its box, as the 모션 tab shows them
  const statusChips = (items) => items.map(([s, i]) => statusChip(s, i)).join("");
  function loadJson(path, stamp) {  // a store file; stamp: when it was made (so a remade file is fetched again)
    const key = `${path}?t=${encodeURIComponent(stamp || "")}`;
    if (!jsonCache.has(key)) {
      jsonCache.set(key, fetch(`rigged/${key}`).then((r) => (r.ok ? r.json() : null)).catch(() => null));
    }
    return jsonCache.get(key);
  }
  function recolorGroups(items, colorMap) {  // groups tagged "#c:<id>" by the pipeline
    for (const it of items || []) {
      if (it.ty !== "gr") continue;
      const id = (it.nm || "").split("#c:")[1];
      const hex = id && colorMap[id];
      if (hex) {
        const rgb = hexRgba(hex).slice(0, 3);
        for (const f of it.it) {
          if (f.ty !== "fl") continue;
          if (!f.c.a) f.c.k = [...rgb, 1];
          else {  // a tint: shift every key by the same difference
            const base = f.c.k[0].s.slice(0, 3);
            f.c.k.forEach((kf) => { kf.s = kf.s.slice(0, 3).map((v, i) => Math.min(1, Math.max(0, v + rgb[i] - base[i]))).concat(1); });
          }
        }
      }
      recolorGroups(it.it, colorMap);
    }
  }
  function eyeCoverOpacity(span, frames, fade) {  // fragments.eye_cover_opacity
    if (!span) return null;
    const [on, off] = span, low = fade.opacity, n = fade.frames;
    if (on <= 0 && off >= frames) return { a: 0, k: low };
    const keys = [];
    for (const [t, v] of [[0, 100], [Math.max(0, on - n), 100], [on, low], [off, low],
                          [Math.min(frames, off + n), 100], [frames, 100]]) {
      if (keys.length && keys[keys.length - 1][0] === t) keys[keys.length - 1] = [t, v];
      else keys.push([t, v]);
    }
    return { a: 1, k: keys.map(([t, v], i) => (i < keys.length - 1
      ? { t, s: [v], o: { x: [0], y: [0] }, i: { x: [1], y: [1] } } : { t, s: [v] })) };
  }
  function withPivot(prop, px, py) {
    if (!prop.a) return { a: 0, k: [px + prop.k[0], py + prop.k[1], 0] };
    return { a: 1, k: prop.k.map((kf) => ({ ...kf, s: [px + kf.s[0], py + kf.s[1], 0] })) };
  }
  function boneLayer(name, def, ind, parentInd, tracks) {  // fragments.bone_layer
    const [px, py] = def.pivot, t = tracks.bones[name];
    const layer = { ddd: 0, ind, ty: 3, nm: `bone:${name}`, sr: 1,
      ks: { o: { a: 0, k: 100 }, r: t ? t.r : { a: 0, k: 0 }, p: t ? withPivot(t.t, px, py) : { a: 0, k: [px, py, 0] },
            a: { a: 0, k: [px, py, 0] }, s: t ? t.s : { a: 0, k: [100, 100, 100] } },
      ao: 0, ip: 0, op: tracks.op, st: 0, bm: 0 };
    if (parentInd != null) layer.parent = parentInd;
    return layer;
  }
  // motion types (pipeline/motion_types.py): a special item moves by its type's version of the
  // motions, which differs from a person's only in bone tracks (_tracks/<motion>@<type>.json)
  const DEDICATED_VERSIONS = new Set(["wave", "surprised", "scared", "angry", "hop", "celebrate"]);
  function motionTypeOf(sel) {  // motion_types.type_of_selection: {type, item, assigned}
    const item = selectedItemId("spitem", sel);
    const mt = manifest?.motionTypes || {};
    if (!item || !findItem("spitem", item)) {  // an animal suit worn as the outfit ("suit": its arms stay put)
      const suit = selectedItemId("setup", sel);
      if (suit && (mt.suits || []).includes(suit)) return { type: "suit", item: suit, assigned: true };
      // an outfit drawn with too many points to move with the legs ("legfix": the legs stay still)
      const heavy = (mt.legFixed || []).map((k) => k.split("/")).find(([s, i]) => selectedItemId(s, sel) === i);
      return heavy ? { type: "legfix", item: heavy[1], assigned: true } : { type: "human", item: null, assigned: false };
    }
    const t = mt.assigned?.[item];
    return t && t !== "human" && mt.types?.[t] ? { type: t, item, assigned: true }
      : { type: mt.default || "tub", item, assigned: false };
  }
  async function composeMotion(sel, motionName) {
    const r = resolveAvatar(sel);
    const visible = new Map();  // "slot/item" -> visible layerKeys
    for (const p of r.parts) {
      const k = `${p.slotKey}/${p.itemId}`;
      if (!visible.has(k)) visible.set(k, new Set());
      visible.get(k).add(p.layerKey);
    }
    const items = selectedItems(sel);
    const info = manifest?.motions?.[motionName];
    const mtype = motionTypeOf(sel).type;
    const trackFile = mtype === "human" ? `_tracks/${motionName}` : `_tracks/${motionName}@${mtype}`;
    const stamp = mtype === "human" ? info?.motionHash : info?.variants?.[mtype];
    let tracks = info ? await loadJson(`${trackFile}.json`, stamp) : null;
    if (!tracks) return { data: null, missing: [trackFile], background: r.background };
    // accessories' secondary motions (_tracks/_accessory.json): for acc_* bones the motion does not move
    const acc = manifest.accessoryHash ? await loadJson("_tracks/_accessory.json", manifest.accessoryHash) : null;
    if (acc) {
      const boneOpacity = Object.fromEntries(Object.entries(acc.boneOpacity || {}).filter(([b]) => !(b in tracks.bones)));
      tracks = { ...tracks, bones: { ...acc.bones, ...tracks.bones }, boneOpacity };
    }
    const loaded = await Promise.all(items.map(async ([slot, item]) => {
      const key = rigKey(slot, item), e = manifest.items?.[key];
      if (!e || !(e.ready || []).includes(motionName)) return null;
      const done = e.motions[motionName];
      // the item's own version for the motion type, when the store has one (the body under an animal suit, its arms
      // still: catalog_rig.type_fragment)
      const typed = done.types && mtype in done.types;
      const own = typed ? done.types[mtype] : done.own, file = typed ? `${motionName}@${mtype}` : motionName;
      const [st, mo] = await Promise.all([
        loadJson(`${key}/static.json`, e.static),
        own ? loadJson(`${key}/${file}.json`, done.at) : null]);
      return st && (!own || mo) ? { st, mo, coversEyes: !!e.coversEyes } : null;
    }));
    const face = selectedItemId("faceexpression", sel);
    // while the face says something the face items give way: one over the eyes nearly gone, the others dimmed
    const fade = eyeCoverOpacity(info.faceSpan, tracks.op, manifest.eyeCoverFade || { opacity: 10, frames: 6 });
    const itemFade = eyeCoverOpacity(info.faceSpan, tracks.op, manifest.faceItemFade || { opacity: 30, frames: 6 });
    let nextInd = 1;
    const parts = [], bones = [], missing = [];
    items.forEach(([slot, item], n) => {
      const it = loaded[n];
      if (!it) { missing.push(`${slot}/${item}`); return; }
      const shown = visible.get(`${slot}/${item}`) || new Set();
      const effects = slot !== "faceexpression" || item === face;
      const out = itemLayers([it.st, it.mo], tracks, r.colorMap, nextInd,
                             (m) => (m.layerKey === "effect" ? effects : shown.has(m.layerKey)));  // visibleWhen / rules
      nextInd = out.next;
      bones.push(...out.bones);
      for (const p of out.parts) {
        if (fade && it.coversEyes) p.layer.ks.o = structuredClone(fade);
        else if (itemFade && slot === "faceitem") p.layer.ks.o = structuredClone(itemFade);
        parts.push({ band: p.band, order: parts.length, layer: p.layer });
      }
    });
    return { data: lottieOf(parts, bones, tracks, motionName), missing, background: r.background };
  }
  // one item's bone layers and part layers from its fragments (fragments.compose_layers): the
  // layers keep(meta) takes, in drawing order, numbered from ind
  function itemLayers(frags, tracks, colorMap, ind, keep) {
    const layers = new Map(), meta = new Map(), defs = {};
    for (const frag of frags) {
      if (!frag) continue;
      Object.assign(defs, frag.bones);
      frag.meta.layers.forEach((m) => meta.set(m.nm, m));
      frag.layers.forEach((l) => layers.set(l.nm, l));
    }
    const boneInd = {};
    for (const name of Object.keys(defs)) boneInd[name] = ind++;
    const bones = Object.entries(defs).map(([name, def]) =>
      boneLayer(name, def, boneInd[name], def.parent ? boneInd[def.parent] : null, tracks));
    const parts = [];
    for (const nm of [...layers.keys()].sort((a, b) => meta.get(a).order - meta.get(b).order)) {
      const m = meta.get(nm);
      if (!keep(m)) continue;
      const layer = structuredClone(layers.get(nm));
      layer.ind = ind++;
      layer.parent = boneInd[layer.parentBone];
      if (tracks.boneOpacity?.[layer.parentBone]) layer.ks.o = structuredClone(tracks.boneOpacity[layer.parentBone]);
      delete layer.parentBone;
      layer.ip = 0;
      layer.op = tracks.op;
      recolorGroups(layer.shapes, colorMap);
      parts.push({ band: m.band, layer });
    }
    return { bones, parts, next: ind };
  }
  function lottieOf(parts, bones, tracks, name) {
    parts.sort((a, b) => b.band - a.band || a.order - b.order);  // Lottie: first layer on top
    const [w, h] = manifest.canvas || [545, 763];
    return parts.length ? { v: "5.7.0", fr: tracks.fr, ip: 0, op: tracks.op, w, h, ddd: 0, nm: name,
                            assets: [], layers: [...parts.map((p) => p.layer), ...bones] } : null;
  }
  // ---------------------------------------------------------------- the editor's moving items
  // An item that moves on its own (the 모션 badge) plays in the editor's preview: its rigged layers
  // in place of its drawings, the body at rest and only its own parts moving (the accessory tracks;
  // a tail that sways: its idle fragment, where the sway is baked). Not rigged yet: the server rigs it.
  const PREVIEW_MOTION = "idle";
  const partRigged = new Set();  // "slot/item" the preview asked the server to rig (once each)
  let partToken = 0;
  window.studioMovingParts = [];  // "slot/item/layerKey" playing (tests/viewer_part_motion.js)
  // the item's layers of one layerKey as a Lottie; undefined: not rigged for it yet
  async function partLottie(slot, item, layerKey, colorMap) {
    const key = rigKey(slot, item), e = manifest.items?.[key];
    if (!e || !(e.ready || []).includes(PREVIEW_MOTION) || !manifest.accessoryHash) return undefined;
    const done = e.motions[PREVIEW_MOTION];
    const baked = (manifest.accessories?.[item] || []).includes("tailsway") && done.own;
    const [acc, st, mo] = await Promise.all([
      loadJson("_tracks/_accessory.json", manifest.accessoryHash),
      loadJson(`${key}/static.json`, e.static),
      baked ? loadJson(`${key}/${PREVIEW_MOTION}.json`, done.at) : null]);
    if (!acc || !st || (baked && !mo)) return undefined;
    const tracks = { fr: acc.fr, op: manifest.motions?.[PREVIEW_MOTION]?.frames || acc.op,
                     bones: acc.bones, boneOpacity: acc.boneOpacity || {} };
    const { bones, parts } = itemLayers([st, mo], tracks, colorMap, 1, (m) => m.layerKey === layerKey);
    parts.forEach((p, i) => { p.order = i; });
    return lottieOf(parts, bones, tracks, `${item}:${layerKey}`);
  }
  // after drawAvatar: the moving items' layers (frame.children follow r.parts) become players
  async function showPartMotions(r) {
    const token = ++partToken;
    window.studioMovingParts = [];
    if (!SERVER || !manifest) return;
    const frame = $("frame"), moving = [], need = new Set();
    for (const [i, p] of r.parts.entries()) {
      if (!(manifest.accessories?.[p.itemId] || []).length) continue;
      const data = await partLottie(p.slotKey, p.itemId, p.layerKey, r.colorMap);
      if (token !== partToken) return;  // the preview was drawn again meanwhile
      if (data === undefined) { need.add(`${p.slotKey}/${p.itemId}`); continue; }
      if (!data) continue;
      const div = frame.children[i];
      frame._anims = frame._anims.filter((a) => (a.wrapper === div ? (a.destroy(), false) : true));
      div.replaceChildren();
      const a = lottie.loadAnimation({ container: div, renderer: "svg", loop: true, autoplay: motion, animationData: data });
      if (!motion) a.goToAndStop(0, true);
      frame._anims.push(a);
      moving.push(`${p.slotKey}/${p.itemId}/${p.layerKey}`);
    }
    window.studioMovingParts = moving;
    rigForPreview([...need].filter((k) => !partRigged.has(k)));
  }
  async function rigForPreview(keys) {
    if (!keys.length) return;
    keys.forEach((k) => partRigged.add(k));  // asked once: a failed item stays still, not asked again
    toast("움직이는 아이템을 준비하고 있습니다…");
    try {
      const job = await fetchJson("api/jobs", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ items: keys.map((k) => k.split("/")), motions: [PREVIEW_MOTION], label: "편집 미리보기" }),
      });
      let state = job.state;
      while (state !== "done" && state !== "failed") {
        await new Promise((res) => setTimeout(res, 700));
        state = (await fetchJson(`api/jobs/${job.id}`)).state;
      }
      await refreshManifest();
      noteBox("edit-fail", "");
    } catch (e) { noteBox("edit-fail", "미리보기 모션을 준비하지 못했습니다: " + e.message); return; }
    if (mode !== "motion") renderPreview();
  }

  window.studioCompose = async (sel, name) => {  // tests/viewer_compose.js (the 모션 tab may not have loaded yet)
    if (!manifest) await refreshManifest();
    return composeMotion(sel, name);
  };

  // the avatar the motions are for: the combination on the left (the editor's)
  const avatarLabel = () => { const set = sets.find((x) => x.id === loadedSetId); return set ? set.name : "현재 아바타"; };
  const motionLabel = (name) => (manifest?.motions?.[name]?.label || [])[1] || name;
  const motionKind = (name) => (manifest?.motions?.[name]?.label || [])[0] || "";

  // the special item's motion type: buttons in the filter row, only while one is worn
  function renderMotionType(sel) {
    const { type, item, assigned } = motionTypeOf(sel);
    const nav = $("motion-type");
    nav.hidden = !item;
    if (!item) return nav.replaceChildren();
    const types = manifest.motionTypes?.types || {};
    const label = document.createElement("span");
    label.className = "label";
    label.textContent = "모션 타입";
    if (type === "suit") {  // an outfit's own type (catalog/fixes.json armsFixed): shown, not picked here
      nav.title = `${item} · 팔이 몸판에 붙어 그려진 동물 옷이라 팔은 움직이지 않고, 팔 동작은 몸으로 대신합니다`;
      const chip = button(types[type] || type, true, () => {});
      chip.dataset.type = type; chip.disabled = true;
      return nav.replaceChildren(label, chip);
    }
    if (type === "legfix") {  // found by the item's points (regions.HEAVY_POINTS): shown, not picked here
      nav.title = `${item} · 꼭짓점이 너무 많은 옷이라 다리는 움직이지 않습니다(모션 용량이 수십 배로 커집니다)`;
      const chip = button(types[type] || type, true, () => {});
      chip.dataset.type = type; chip.disabled = true;
      return nav.replaceChildren(label, chip);
    }
    nav.title = `${item}` + (assigned ? "" : ` · 미지정: ${types[type] || type}(으)로 동작`) +
      " · 몸이 다른 스페셜 아이템은 이 타입의 모션으로 움직입니다";
    nav.replaceChildren(label, ...Object.entries(types).filter(([t]) => !["human", "suit", "legfix"].includes(t)).map(([t, text]) => {
      const b = button(text, t === type, () => pickMotionType(item, t));
      b.dataset.type = t;
      return b;
    }));
  }
  async function pickMotionType(item, t) {
    try {
      await fetchJson(`api/motion-types/${encodeURIComponent(item)}`, {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ type: t }) });
      await refreshManifest();
      window.studioMotionTypeSaved = (window.studioMotionTypeSaved || 0) + 1;  // tests/viewer_motion_type.js
      toast(`${item}의 모션 타입을 저장했습니다`);
    } catch (err) { toast("모션 타입을 저장하지 못했습니다: " + err.message); }
    renderMotion();
  }
  async function renderMotion() {
    $("motion-offline").hidden = SERVER;
    $("motion-main").hidden = !SERVER;
    const frame = $("frame");
    if (!SERVER) { drawAvatar(frame, selection, { animate: motion, emoji: showEmoji }); return; }
    if (!manifest) {
      try { await refreshManifest(); }
      catch (e) { $("motion-summary").hidden = false; $("motion-summary").textContent = "서버에서 생성 상태를 받지 못했습니다: " + e.message; return; }
    }
    $("current").innerHTML = `모션 · <b>${esc(avatarLabel())}</b>`;
    if (!manifest.motions?.[rigMotion]) rigMotion = "idle";  // (the picked motion is gone, deleted elsewhere)
    if (!trashAsked) { trashAsked = true; refreshTrash(); }
    const sel = selection;
    const face = selectedItemId("faceexpression", sel) || "";
    const faceOk = FACE_PREFIXES.some((p) => face.startsWith(p));
    $("motion-warn").hidden = faceOk;
    $("motion-warn").innerHTML = faceOk ? "" :
      `이 아바타의 얼굴(<code>${esc(face || "없음")}</code>)은 아직 모션을 지원하지 않습니다. 지금은 인상 1~4(<code>faceexpression001-*</code>~<code>faceexpression004-*</code>) 얼굴만 됩니다. <b>편집</b> 탭에서 얼굴을 바꿔 주세요.`;
    renderMotionType(sel);
    const items = selectedItems(sel).map(([s, i]) => ({ slot: s, item: i, status: itemStatus(s, i) }));
    const count = (st) => items.filter((x) => x.status === st).length;
    // the items not made (none, some motions only, failed) as chips; nothing when all are made (a line of all ok said
    // nothing). How many is #motion-need's
    const unmade = items.filter((x) => x.status !== "ok");
    $("motion-items").innerHTML = unmade.map((x) => statusChip(x.slot, x.item)).join("");
    $("motion-items").hidden = !unmade.length;
    // a motion plays when every item of the set has its fragment
    const ready = (name) => faceOk && items.every((x) => {
      return itemReady(x.slot, x.item).has(name);
    });
    const busy = rigJob && (rigJob.state === "queued" || rigJob.state === "running");
    $("motion-summary").hidden = true;  // (only for a manifest the server could not give)
    rigCtx = { sel, items, faceOk, busy, ready };
    updatePickButtons();
    const notReady = Object.keys(manifest.motions || {}).filter((n) => !ready(n)).length;
    const todo = items.filter((x) => x.status !== "ok").length;
    // the box says what is missing and why; the count line under it only when there is no box
    $("motion-need").hidden = !faceOk || !notReady;
    const errors = count("error") ? ` (오류 ${count("error")}개 포함)` : "";
    $("motion-need-text").textContent = manifest.previousFormat
        ? `저장소 형식이 바뀌어 아이템 ${todo}개를 다시 생성해야 합니다${errors}. 그 전에는 모션 ${notReady}개를 재생할 수 없습니다.`
        : `생성이 필요한 아이템이 ${todo}개${errors} 있어 모션 ${notReady}개를 재생할 수 없습니다. 생성하면 모두 재생됩니다.`;
    needBusy("motion-need", "끝나면 모션이 나타납니다.");  // a job going: its progress there (shown for it, if it was not)
    $("btn-gen-inline").hidden = !!busy;
    $("btn-reset-inline").hidden = !!busy;
    $("btn-reset-inline").disabled = items.every((x) => x.status === "missing");  // nothing made yet
    renderMotionFilter();
    updateSequence();
    renderMotionActions();
    await renderMotionCards(sel, ready);
    await playRig(sel, ready(rigMotion));
  }

  function renderMotionFilter() {
    const kinds = [["all", "전체"], ["동작", "동작"], ["감정", "감정"]];
    $("motion-filter").replaceChildren(...kinds.map(([k, text]) => button(text, rigFilter === k, () => {
      rigFilter = k; renderMotion();
    })));
  }

  async function renderMotionCards(sel, ready) {
    const token = ++rigToken;
    const cards = $("motion-cards");
    cards.classList.toggle("editing", rigEditing);
    cards.querySelectorAll(".frame").forEach(destroyAvatar);
    const names = Object.keys(manifest.motions || {}).filter((n) => rigFilter === "all" || motionKind(n) === rigFilter);
    const built = names.map((name) => {
      const info = manifest.motions[name];
      const card = document.createElement("div");
      const playable = ready(name);
      card.className = "card" + (isPicked(name) ? " selected" : "") + (playable ? "" : " pending");
      card.dataset.motion = name;
      const wrap = document.createElement("div");
      wrap.className = "thumbwrap";
      const frame = document.createElement("div");
      frame.className = "frame mini";
      wrap.appendChild(frame);
      if (!playable) wrap.insertAdjacentHTML("beforeend", `<span class="need">생성 필요</span>`);
      const pick = document.createElement("label");
      pick.className = "pick";
      pick.title = "선택";
      pick.innerHTML = `<input type="checkbox" aria-label="${esc(motionLabel(name))} 선택"${rigChecked.has(name) ? " checked" : ""}>`;
      pick.onclick = (e) => e.stopPropagation();
      pick.querySelector("input").onchange = (e) => {
        e.target.checked ? rigChecked.add(name) : rigChecked.delete(name);
        card.classList.toggle("checked", e.target.checked);
        updatePickButtons();
      };
      wrap.appendChild(pick);
      if (rigChecked.has(name)) card.classList.add("checked");
      card.appendChild(wrap);
      markSequence(card);
      const mt = motionTypeOf(sel).type;
      // (legfix: only the motions that turn a leg differ from the person's)
      const differs = mt === "legfix" ? info.variants?.[mt] !== info.motionHash : DEDICATED_VERSIONS.has(name);
      const version = mt !== "human" && differs
        ? ` · ${esc(manifest.motionTypes?.types?.[mt] || mt)} 버전` : "";
      card.insertAdjacentHTML("beforeend", `<div class="name">${esc(motionLabel(name))}</div>` +
        `<div class="dur">${esc(name)} · ${(info.frames / info.fps).toFixed(1)}초${version}</div>`);
      card.onclick = () => {
        if (rigEditing) { const input = pick.querySelector("input"); input.checked = !input.checked; input.onchange({ target: input }); return; }
        if (rigSeqMode) {  // add in order, or take it out again (only a motion that plays)
          if (!playable) return;
          const at = rigSequence.indexOf(name);
          at < 0 ? rigSequence.push(name) : rigSequence.splice(at, 1);
          updateSequence();
          playRig(sel, true);
          return;
        }
        if (isPicked(name)) { rigActionsClosed = true; renderMotionActions(); markPicked(); return; }  // (picked again: let go, the preview as it is)
        rigMotion = name; rigActionsClosed = false;  // (a card picked brings the bar back after its ✕)
        renderMotion();  // (one not generated yet too: the bar under the cards makes it, the preview rests)
      };
      if (!playable) card.title = "생성하면 재생할 수 있습니다";
      return { name, card, frame, playable };
    });
    // the '+' card, first whatever the filter: the maker of a new motion (create.js)
    const add = document.createElement("div");
    add.className = "card new-motion";
    add.title = "말로 부탁해 새 모션을 만듭니다";
    add.innerHTML = `<div class="thumbwrap"><div class="plus" aria-hidden="true">+</div></div>` +
      `<div class="name">새 모션 만들기</div><div class="dur">말로 부탁해 만듭니다</div>`;
    add.onclick = openCreate;
    cards.replaceChildren(add, ...built.map((b) => b.card));
    markChecks();
    for (const b of built.filter((x) => !x.playable)) drawAvatar(b.frame, sel, { emoji: false });  // the still combination
    for (const b of built.filter((x) => x.playable)) {  // one after another: fetch + compose + a still (or playing) thumbnail
      const { data, background } = await composeMotion(sel, b.name);
      if (token !== rigToken) return;
      b.frame.style.background = background || "#fff";
      if (!data) continue;
      const holder = document.createElement("div");
      holder.className = "layer";
      b.frame.appendChild(holder);
      const anim = lottie.loadAnimation({ container: holder, renderer: "svg", loop: true, autoplay: false, animationData: data });
      anim.goToAndStop(Math.floor(data.op / 2), true);  // a still thumbnail
      b.frame._anims = [anim];
    }
  }

  function markSequence(card) {
    const at = rigSeqMode ? rigSequence.indexOf(card.dataset.motion) : -1;
    card.classList.toggle("in-seq", at >= 0);
    card.querySelector(".seq-no")?.remove();
    if (at >= 0) card.querySelector(".thumbwrap").insertAdjacentHTML("beforeend", `<span class="seq-no">${at + 1}</span>`);
  }
  function updateSequence() {
    $("btn-sequence").setAttribute("aria-pressed", String(rigSeqMode));
    $("sequence-bar").hidden = !rigSeqMode;
    $("sequence-text").textContent = rigSequence.length
      ? `${rigSequence.map(motionLabel).join(" → ")} (${rigSequence.length}개)`
      : "카드를 누른 순서대로 이어서 재생합니다. 다시 누르면 빠집니다.";
    $("btn-sequence-clear").disabled = !rigSequence.length;
    $("motion-cards").classList.toggle("sequencing", rigSeqMode);
    $("motion-cards").querySelectorAll(".card").forEach(markSequence);
    markPicked();
  }
  // the picked card's mark goes with its bar: no mark while the bar is closed (✕, the card picked again, the '+' card)
  const isPicked = (name) => !rigSeqMode && !rigActionsClosed && name === rigMotion;
  function markPicked() {
    $("motion-cards").querySelectorAll(".card").forEach((card) => card.classList.toggle("selected", isPicked(card.dataset.motion)));
  }
  $("btn-sequence").onclick = () => {
    rigSeqMode = !rigSeqMode;
    if (!rigSeqMode) rigSequence = [];
    updateSequence();
    renderMotionActions();
    playRig(rigCtx.sel, rigCtx.ready?.(rigMotion));
  };
  $("btn-sequence-clear").onclick = () => { rigSequence = []; updateSequence(); playRig(rigCtx.sel, rigCtx.ready?.(rigMotion)); };

  // the picked motions one after another in the preview: each is its own player, shown in turn (a
  // motion starts and ends on the rest pose, so they join up); 반복 loops the whole sequence
  async function playSequence(sel, names, token) {
    const frame = $("frame");
    const composed = [];
    for (const name of names) {
      const { data, missing, background } = await composeMotion(sel, name);
      if (token !== playerToken) return;
      if (data) composed.push({ name, data, missing, background });
    }
    destroyAvatar(frame);
    if (!composed.length) { frame.innerHTML = `<p class="empty" style="padding:16px">생성된 모션이 없습니다</p>`; return; }
    frame.style.background = composed[0].background || "#fff";
    const missing = Math.max(...composed.map((c) => c.missing.length));
    if (missing) toast(`조각이 없는 아이템 ${missing}개는 빠졌습니다`);
    const speed = Number($("speed").value);
    const anims = composed.map((c) => {
      const holder = document.createElement("div");
      holder.className = "layer";
      holder.style.visibility = "hidden";
      frame.appendChild(holder);
      const anim = lottie.loadAnimation({ container: holder, renderer: "svg", loop: false, autoplay: false,
                                          animationData: c.data });
      anim.setSpeed(speed);
      anim._holder = holder;
      return anim;
    });
    frame._anims = anims;
    frame._sequence = true;
    const show = () => {
      const i = frame._active, a = anims[i], f = Math.floor(a.currentFrame);
      $("scrub").value = String(f);
      playerLength(composed[i].data.op, composed[i].data.fr);
    };
    const activate = (i, play) => {
      anims.forEach((a, k) => { a._holder.style.visibility = k === i ? "visible" : "hidden"; if (k !== i) a.goToAndStop(0, true); });
      frame._active = i;
      frame._done = false;
      $("scrub").max = String(composed[i].data.op - 1);
      play ? anims[i].goToAndPlay(0, true) : anims[i].goToAndStop(0, true);
      show();
      (window.studioSequencePlayed = window.studioSequencePlayed || []).push(composed[i].name);  // tests/viewer_sequence.js
    };
    frame._restart = () => activate(0, true);
    anims.forEach((a, i) => {
      a.addEventListener("enterFrame", () => { if (frame._active === i) show(); });
      a.addEventListener("complete", () => {
        if (frame._active !== i) return;
        if (i + 1 < anims.length) activate(i + 1, true);
        else if ($("loop").checked) activate(0, true);
        else { frame._done = true; rigPaused = true; $("btn-play").textContent = "▶"; }
      });
    });
    activate(0, !rigPaused);
    $("btn-play").textContent = rigPaused ? "▶" : "❚❚";
  }

  let playerToken = 0;
  // what the motion costs a player (a phone): the Lottie's layers, its size, its frames, the points drawn and the paths
  // whose shape is keyed. A dot turns orange, then red, past PERF_LIMITS (to tune: the middle motion is 0.2 MB, 33
  // layers; a knit skirt of 15,000 points flaring with the legs was 18 MB)
  const PERF_LIMITS = { bytes: [1e6, 3e6], layers: [80, 150], points: [3000, 10000], keys: [1500, 5000] };
  function motionPerf(data) {
    let points = 0, moving = 0, keys = 0;
    const walk = (o) => {
      if (Array.isArray(o)) return o.forEach(walk);
      if (!o || typeof o !== "object") return;
      if (o.ty === "sh" && o.ks) {
        if (o.ks.a === 1) { moving++; keys += o.ks.k.length; points += o.ks.k[0]?.s?.[0]?.v?.length || 0; }
        else points += o.ks.k?.v?.length || 0;
      }
      Object.values(o).forEach(walk);
    };
    walk(data.layers);
    return { bytes: new Blob([JSON.stringify(data)]).size, layers: data.layers.length,
             bones: data.layers.filter((l) => l.ty === 3).length, frames: data.op, fps: data.fr, points, moving, keys };
  }
  function renderMotionPerf(data) {
    if (!data) return $("motion-perf").replaceChildren();
    const p = motionPerf(data), level = (k) => (p[k] >= PERF_LIMITS[k][1] ? "st-error" : p[k] >= PERF_LIMITS[k][0] ? "st-partial" : "st-ok");
    const size = p.bytes >= 1e6 ? `${(p.bytes / 1e6).toFixed(1)}MB` : `${Math.round(p.bytes / 1e3)}KB`;
    const mt = motionTypeOf(rigCtx.sel || selection).type;
    const chips = [
      [level("bytes"), `용량 ${size}`, "합쳐진 Lottie JSON의 크기(압축 전)"],
      [level("layers"), `레이어 ${p.layers}`, `그림 ${p.layers - p.bones}개 + 뼈 ${p.bones}개`],
      ["st-ok", `프레임 ${p.frames} · ${(p.frames / p.fps).toFixed(1)}초`, `${p.fps}fps`],
      [level("points"), `꼭짓점 ${p.points.toLocaleString()}`, "매 프레임 그리는 패스의 꼭짓점 수"],
      [level("keys"), `움직이는 패스 ${p.moving} · 키 ${p.keys.toLocaleString()}`, "모양이 프레임마다 바뀌는 패스와 그 키프레임 수(용량의 대부분)"],
      ...(mt !== "human" ? [["st-missing", manifest.motionTypes?.types?.[mt] || mt, "이 조합의 모션 타입"]] : [])];
    $("motion-perf").innerHTML = chips.map(([cls, text, title]) => `<span class="${cls}" title="${esc(title)}">${esc(text)}</span>`).join("");
  }
  // whether the job going makes the picked motion of the set: a generate job (not a 초기화) of that motion (or of all)
  // over an item of the set that does not have it yet (a job that names no items: taken to)
  function rigMaking() {
    if (!jobBusy() || rigJob.action !== "generate" || !rigCtx.faceOk) return false;
    if (rigJob.motions && !rigJob.motions.includes(rigMotion)) return false;
    const keys = new Set((rigJob.items || []).map(([s, i]) => rigKey(s, i)));
    return !keys.size || rigCtx.items.some((x) => !itemReady(x.slot, x.item).has(rigMotion) && keys.has(rigKey(x.slot, x.item)));
  }
  async function playRig(sel, playable) {
    renderMotionPerf(null);
    frameBusy(false);
    const token = ++playerToken;
    const frame = $("frame");
    frame._active = 0;
    frame._sequence = false;
    const sequence = rigSeqMode ? rigSequence.filter((n) => rigCtx.ready?.(n)) : [];
    if (sequence.length) return playSequence(sel, sequence, token);
    if (!playable) {  // not generated yet: the still combination, the ring over it while a job makes it (pollJob draws
      drawAvatar(frame, sel, { animate: false, emoji: false });  // the tab again when it is done: then it plays)
      frameBusy(rigMaking());
      $("scrub").max = 0; playerLength(0);
      return;
    }
    const { data, missing, background } = await composeMotion(sel, rigMotion);
    if (token !== playerToken) return;
    destroyAvatar(frame);
    frame.style.background = background || "#fff";
    if (!data) { frame.innerHTML = `<p class="empty" style="padding:16px">생성된 모션이 없습니다</p>`; return; }
    if (missing.length) toast(`조각이 없는 아이템 ${missing.length}개는 빠졌습니다`);
    renderMotionPerf(data);
    const holder = document.createElement("div");
    holder.className = "layer";
    frame.appendChild(holder);
    const anim = lottie.loadAnimation({ container: holder, renderer: "svg", loop: $("loop").checked,
                                        autoplay: !rigPaused, animationData: data });
    anim.setSpeed(Number($("speed").value));
    if (rigPaused) anim.goToAndStop(0, true);
    frame._anims = [anim];
    $("scrub").max = String(data.op - 1);
    const show = () => {
      const f = Math.floor(anim.currentFrame);
      $("scrub").value = String(f);
      playerLength(data.op, data.fr);
    };
    anim.addEventListener("enterFrame", show);
    anim.addEventListener("complete", () => { rigPaused = true; $("btn-play").textContent = "▶"; });
    show();
    $("btn-play").textContent = rigPaused ? "▶" : "❚❚";
  }
  const currentPlayer = () => ($("frame")._anims || [])[$("frame")._active || 0];
  $("btn-play").onclick = () => {
    const a = currentPlayer();
    if (!a) return;
    rigPaused = !rigPaused;
    if (!rigPaused && $("frame")._sequence && $("frame")._done) {  // played through: from the first again
      $("frame")._restart();
      $("btn-play").textContent = "❚❚";
      return;
    }
    if (rigPaused) a.pause();
    else { if (a.currentFrame >= a.totalFrames - 1) a.goToAndPlay(0, true); else a.play(); }
    $("btn-play").textContent = rigPaused ? "▶" : "❚❚";
    if (mode === "acting" && rigPaused && actingRunning) { actingStop(); renderActingNeed(); }  // paused here: 중지 too
  };
  $("scrub").oninput = () => {
    const a = currentPlayer();
    if (!a) return;
    rigPaused = true; a.goToAndStop(Number($("scrub").value), true);
    $("btn-play").textContent = "▶";
  };
  // the player's end: how long the whole play is (where in it, the bar shows)
  function playerLength(op, fr) { $("frame-label").textContent = `${fr ? (op / fr).toFixed(1) : "0.0"}초`; }
  $("speed").onchange = () => {
    ($("frame")._anims || []).forEach((a) => a.setSpeed(Number($("speed").value)));
    $("speed-options").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.speed === $("speed").value)));
  };
  // the gear opens the settings under the player (the speed, the loop), and closes them again
  $("btn-player-more").onclick = (e) => {
    const open = $("player-more").hidden;
    $("player-more").hidden = !open;
    e.currentTarget.setAttribute("aria-expanded", String(open));
  };
  $("speed-options").querySelectorAll("button").forEach((b) => b.onclick = () => {
    $("speed").value = b.dataset.speed;
    $("speed").onchange();
  });
  $("loop").onchange = () => { const a = currentPlayer(); if (a && !$("frame")._sequence) a.loop = $("loop").checked; };
  // 관리 (생성·삭제) and 내보내기 pick motions with the same checkboxes, each with its own buttons in the bar
  function setPicking(kind) {  // "manage", "export" or null (closed)
    rigEditing = !!kind;
    if (kind) rigPickFor = kind;
    for (const [id, k, text] of [["btn-edit-motions", "manage", "관리"], ["btn-export-motions", "export", "Lottie 내보내기"]]) {
      $(id).textContent = kind === k ? "닫기" : text;
      $(id).setAttribute("aria-pressed", String(kind === k));
    }
    $("btn-gen-picked").hidden = $("btn-del-picked").hidden = kind !== "manage";
    $("btn-export-picked").hidden = kind !== "export";
    $("motion-edit-bar").hidden = !rigEditing;
    $("motion-cards").classList.toggle("editing", rigEditing);
    renderMotionActions();  // (the bar gives way while motions are picked)
    if (!rigEditing) {  // leaving edit mode clears the picks
      rigChecked.clear();
      $("motion-cards").querySelectorAll(".card").forEach((c) => {
        c.classList.remove("checked");
        const input = c.querySelector(".pick input");
        if (input) input.checked = false;
      });
    }
    updatePickButtons();
  }
  $("btn-edit-motions").onclick = () => setPicking(rigEditing && rigPickFor === "manage" ? null : "manage");
  $("btn-export-motions").onclick = () => setPicking(rigEditing && rigPickFor === "export" ? null : "export");

  // ---------------------------------------------------------------- the picked motion's bar, and the 휴지통
  // The bar under the cards (편집 / 삭제 / 생성 of the picked motion, any card, also one not generated yet). Hidden while
  // 관리, Lottie 내보내기 or 이어 보기 pick motions (the cards mean something else then), or for a name the manifest lacks.
  // Its ✕ closes it till a card is picked again
  let rigActionsClosed = false;
  function renderMotionActions() {
    const bar = $("motion-actions"), name = rigMotion;
    bar.hidden = !manifest?.motions?.[name] || rigEditing || rigSeqMode || rigActionsClosed;
    if (bar.hidden) return;
    const made = !!rigCtx.ready?.(name), mine = isUserMotion(name);
    $("motion-actions-name").textContent = `${motionLabel(name)} (${name})`;
    const trash = $("btn-motion-trash");
    trash.disabled = !mine;  // (the motions of the code are not deleted)
    trash.title = mine ? "휴지통으로 옮깁니다. 휴지통에서 복구할 수 있습니다" : "기본 모션은 지울 수 없습니다";
    const gen = $("btn-motion-gen");
    gen.textContent = made ? "다시 생성" : "생성";
    gen.disabled = !rigCtx.faceOk || !!rigCtx.busy;
    gen.title = !rigCtx.faceOk ? "이 아바타의 얼굴은 아직 모션을 지원하지 않습니다. 편집 탭에서 인상 1~4 얼굴로 바꿔 주세요"
      : rigCtx.busy ? "다른 작업이 끝난 뒤에 할 수 있습니다"
      : made ? "이 모션의 조각을 아이템마다 다시 만들어 덮어씁니다" : "이 모션의 조각을 아이템마다 만듭니다. 만들면 재생됩니다";
  }
  $("btn-motion-actions-close").onclick = () => { rigActionsClosed = true; renderMotionActions(); markPicked(); };
  // the '+' card (create.js openCreate) lets the pick go: the picked motion idle again (as when the tab opens), its bar closed
  function releaseMotionPick() { rigMotion = "idle"; rigActionsClosed = true; }
  $("btn-motion-edit").onclick = () => editMotion(rigMotion);
  $("btn-motion-gen").onclick = () => startJob({ motions: [rigMotion], force: true });
  $("btn-motion-trash").onclick = () => trashMotion(rigMotion);

  const userMotionsPost = (body) => fetchJson("api/user-motions", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  // 삭제: a designer motion's file to the trash and its rigged fragments removed (a delete job, followed as the jobs are when
  // none is going). The motion leaves the picks: the picked one goes back to idle, the 이어 보기 list and the checks lose it.
  async function trashMotion(name) {
    if (!isUserMotion(name)) return;
    const what = `'${motionLabel(name)}'(${name})`;
    if (!confirm(`${what}\n휴지통으로 옮깁니다. 휴지통에서 복구할 수 있고, 아이템마다 만든 조각은 지워집니다`)) return;
    let got;
    try { got = await userMotionsPost({ action: "delete", name }); }
    catch (e) { toast("지우지 못했습니다: " + e.message); return; }
    rigChecked.delete(name);
    rigSequence = rigSequence.filter((n) => n !== name);
    if (rigMotion === name) rigMotion = "idle";
    try { await refreshManifest(); } catch { /* keep the old one */ }
    toast(`${what}을 휴지통으로 옮겼습니다` + (got.job ? " · 아이템 조각을 지우는 중" : ""));
    if (got.job && !jobBusy()) { rigJob = got.job; pollJob(got.job.id); }
    refreshTrash();
    if (mode === "motion") renderMotion();
  }

  // 휴지통 (n) on the filter row: the count (asked of the server when the tab first draws and after each change), and the
  // list of the deleted designer motions under the row. The server's words go in as text only.
  // trashError: why the last ask failed ("" when it did not). The count stays as it was; the open panel says it could not read
  // the trash (not that it is empty: it may not be) in place of the list, which may be out of date.
  let trashItems = [], trashAsked = false, trashError = "";
  const trashOpen = () => $("btn-trash").getAttribute("aria-pressed") === "true";
  async function refreshTrash() {
    try { trashItems = (await userMotionsPost({ action: "trashed" })).items || []; trashError = ""; }
    catch (e) { trashError = String(e.message || e) || "알 수 없는 오류"; }
    $("btn-trash").textContent = `휴지통 (${trashItems.length})`;
    renderTrash();
  }
  function localStamp(iso) {  // "YYYY-MM-DD HH:MM" in the local time of an ISO time ("" when it is none)
    const d = new Date(iso), p = (n) => String(n).padStart(2, "0");
    return isNaN(d) ? "" : `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }
  function renderTrash() {
    const box = $("motion-trash");
    box.hidden = !trashOpen();
    if (box.hidden) return;
    const text = (tag, cls, value) => Object.assign(document.createElement(tag), { className: cls, textContent: value });
    const head = text("div", "head", "");
    head.append(text("b", "", "휴지통"),
                text("span", "note", "지운 디자이너 모션입니다. 복구하면 모션 목록에 다시 들어오고, 생성하면 재생됩니다"),
                text("span", "spacer", ""),
                button("닫기", null, () => { $("btn-trash").setAttribute("aria-pressed", "false"); renderTrash(); }));
    box.replaceChildren(head);
    box.classList.toggle("bad", !!trashError);
    if (trashError) { box.append(text("p", "empty", `휴지통을 읽지 못했습니다: ${trashError}`)); return; }
    if (!trashItems.length) { box.append(text("p", "empty", "휴지통이 비어 있습니다")); return; }
    const list = document.createElement("ul");
    for (const it of trashItems) {
      const li = document.createElement("li"), what = text("span", "what", "");
      what.append(text("span", "", String(it.label)),
                  text("span", "where", `${it.name} · 지운 때 ${localStamp(it.trashed)}`));
      const restore = button("복구", null, () => restoreMotion(it, li));
      const purge = button("영구 삭제", null, () => purgeMotion(it, li));
      purge.classList.add("danger");
      li.append(what, restore, purge);
      list.append(li);
    }
    box.append(list);
  }
  $("btn-trash").onclick = () => {
    $("btn-trash").setAttribute("aria-pressed", String(!trashOpen()));
    renderTrash();
    if (trashOpen()) refreshTrash();  // (the list as the folder has it now)
  };
  const lockRow = (li) => li.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  async function restoreMotion(it, li) {
    lockRow(li);
    try {
      const got = await userMotionsPost({ action: "restore", id: it.id });
      try { await refreshManifest(); } catch { /* the list shows it next time */ }
      toast(`복구했습니다: ${motionLabel(got.name)} (${got.name}). 생성하면 재생됩니다`);
    } catch (e) { toast("복구하지 못했습니다: " + e.message); }
    await refreshTrash();
    if (mode === "motion") renderMotion();
  }
  async function purgeMotion(it, li) {
    if (!confirm(`'${it.label}'(${it.name})을 영구 삭제할까요? 되돌릴 수 없습니다.`)) return;
    lockRow(li);
    try {
      await userMotionsPost({ action: "purge", id: it.id });
      toast(`'${it.label}'(${it.name})을 영구 삭제했습니다`);
    } catch (e) { toast("영구 삭제하지 못했습니다: " + e.message); }
    await refreshTrash();
  }
