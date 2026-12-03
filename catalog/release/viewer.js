// Avatar Studio: the page of a Lottie release folder (index.html beside release.json). Pick the items of a combination and a
// released motion and play it the way the service puts it together: one lottie-web player for every part, stacked by the
// part's band. View only, with the default palette's colors (they are baked into the parts).
//
// The selection, the rules and what is visible are the studio's own: avatar-core.js, the same file the studio loads, a classic
// script whose globals this one reads (slots, catalog, selectedItemId, resolveAvatar, applySelection, sanitizeSelection,
// defaultSelection, disableState, isDisabled, effectiveSelection). Nothing of them is written again here. The page's data are
// scripts, as a page opened from a folder cannot fetch files: data/catalog.js (the catalog with the studio's corrections:
// window.AVATAR_CATALOG, AVATAR_THUMBS), data/release.js (release.json: window.RELEASE) and data/parts-<motion>.js
// (window.PARTS[motion]: the Lottie of every part, by "<slot>/<item>/<the part's file name without .lottie>"), a motion's
// loaded as it is picked.
//
// The start state is the page address: #s=<base64url JSON of the selection>&m=<motion>. #stage holds a .part for every part
// drawn, bottom to top (data-part: its key), and says it has drawn with data-ready="1". Under the preview the layers of the
// combination are listed, the top one first, with the size of each part's .lottie file ("bytes" in the list) and the total
// (renderLayers); an item's button shows the size of its parts in the motion.
//
// An item of a motion type other than the person's (a special item, an animal suit, an outfit of too many points) moves the whole
// combination its way: the list says the type of each item ("motionType") and in what order they win ("typePriority": the first
// any worn item has, "human" when none). An item has the parts of the type's version of the motion beside its own ("variants":
// {motion: {type: [parts]}}, only where they differ from "parts"; null: the list could not make them): the page draws those.
"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const FACE = "faceexpression";  // the slot whose item's effects (the tears, the marks, the shade) are parts of their own
  const THUMBS = window.AVATAR_THUMBS || {};
  const items = RELEASE.items;  // the list's items, in its order
  const recordOf = new Map(items.map((r) => [`${r.slot}/${r.item}`, r]));
  // A face of an impression is listed once, as its group ("group", made of its "source" item, named "ids"[motion] = <group>-<motion>):
  // every face of the group finds that record, and the picker shows the group's source alone.
  const faceGroup = new Map((slots[FACE] ? slots[FACE].items : []).map((i) => [i.id, i.group]));
  const recordFor = (slot, itemId) => (slot === FACE && recordOf.get(`${FACE}/${faceGroup.get(itemId)}`)) || recordOf.get(`${slot}/${itemId}`);
  const listedItem = (slot, itemId) => { const r = itemId === undefined ? null : recordFor(slot, itemId); return r ? r.item : itemId; };
  const nameIn = (record, name) => (record.ids && record.ids[name]) || record.item;  // (an item's name in the motion's files)
  const motionNames = RELEASE.motions.map((m) => m.name);
  const STATUS_TEXT = { unsupported: "미지원", failed: "생성 못 함", stale: "조각이 없거나 낡음" };
  const TYPE_PRIORITY = RELEASE.typePriority || [];
  const TYPE_LABELS = RELEASE.typeLabels || {};
  const typeOf = (record) => record.motionType || "human";  // (a list made before the types were written: all are the person's)
  const typeLabel = (type) => TYPE_LABELS[type] || type;

  // A part's size is the .lottie file's bytes the list holds ("bytes"; null in a list made before it was written). Shown as
  // Finder counts: decimal units (1 KB = 1000 bytes), one decimal for KB, two for MB.
  const NO_SIZE = "—";
  const bytesOf = (part) => (Number.isInteger(part.bytes) && part.bytes >= 0 ? part.bytes : null);
  const sizeText = (n) => (n < 1000 ? `${n} B` : n < 999950 ? `${(n / 1000).toFixed(1)} KB` : `${(n / 1e6).toFixed(2)} MB`);
  const sum = (numbers) => numbers.reduce((a, b) => a + b, 0);

  // a motion's parts file: data/parts-<motion>.js, the name written as lottie_release writes a folder's (a character a file name could mind: "_")
  const partsFile = (name) => `data/parts-${name.replace(/[^A-Za-z0-9_.-]/g, "_")}.js`;
  const stemOf = (file) => file.slice(file.lastIndexOf("/") + 1).replace(/\.lottie$/, "");
  const keyOf = (record, part, name) => `${record.slot}/${nameIn(record, name)}/${stemOf(part.file)}`;
  // why an item cannot be drawn (null: it can): the list's status of it. A part of an item that is not "ok" is not drawn
  const whyNot = (record) => (!record ? "이 릴리즈에 없는 아이템입니다"
    : record.status === "ok" ? null : `${STATUS_TEXT[record.status] || record.status}${record.reason ? `: ${record.reason}` : ""}`);

  // ---------------------------------------------------------------- the address
  const base64url = (text) => btoa(unescape(encodeURIComponent(text))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  function selectionFromAddress(text) {  // (null: it is no selection: the page's default; the rest is the core's sanitizeSelection, as the studio's)
    try {
      return sanitizeSelection(JSON.parse(decodeURIComponent(escape(atob(text.replace(/-/g, "+").replace(/_/g, "/")))))).sel;
    } catch { return null; }
  }
  const start = new URLSearchParams(location.hash.replace(/^#/, ""));
  let selection = (start.get("s") && selectionFromAddress(start.get("s"))) || defaultSelection();
  let motion = motionNames.includes(start.get("m")) ? start.get("m") : motionNames[0];
  let playing = true;

  // ---------------------------------------------------------------- what is drawn
  // The motion type the selection moves by: of the items worn that bring one, the first of the list's typePriority ("human": none).
  function combinationType(sel) {
    const worn = new Set(items.filter((r) => typeOf(r) !== "human" && selectedItemId(r.slot, sel) === r.item).map(typeOf));
    return TYPE_PRIORITY.find((t) => worn.has(t)) || "human";
  }
  // The parts of an item in the motion for a combination type: the list's variants of that type when the item has some, else its own
  // parts (its version for the type is the same). null: the list says the type's parts could not be made.
  function partsOf(record, name, type) {
    const versions = (record.variants || {})[name] || {};
    return type !== "human" && Object.hasOwn(versions, type) ? versions[type] : (record.parts[name] || []);
  }
  // The parts the selection shows in the motion, bottom to top: the list's parts of the (slot, item, layerKey) that resolveAvatar
  // says are visible, and the effects of the face expression worn; by band, the ones of a band in the list's order.
  function visibleParts(name, resolved, type) {
    const wanted = new Set(resolved.parts.map((p) => `${p.slotKey}/${listedItem(p.slotKey, p.itemId)}/${p.layerKey}`));
    const face = listedItem(FACE, selectedItemId(FACE, selection));
    const out = [];
    for (const record of items) {
      if (record.status !== "ok") continue;
      for (const part of partsOf(record, name, type) || []) {
        const shown = part.kind === "effect" ? !!face && record.slot === FACE && record.item === face
          : wanted.has(`${record.slot}/${record.item}/${part.layerKey}`);
        if (shown) {
          out.push({ key: keyOf(record, part, name), band: part.band, z: part.z, slot: record.slot, item: nameIn(record, name),
                     layerKey: part.layerKey, bytes: bytesOf(part) });
        }
      }
    }
    return out.sort((a, b) => a.band - b.band);  // (a stable sort)
  }
  // the items worn that the stage cannot draw: not in the list, or not "ok" there, or with no parts of the combination's type
  function undrawable(resolved, name, type) {
    const out = [];
    for (const [key, record] of new Map(resolved.parts.map((p) => [`${p.slotKey}/${p.itemId}`, recordFor(p.slotKey, p.itemId)]))) {
      const why = whyNot(record);
      if (why) out.push(`${key} (${why})`);
      else if (partsOf(record, name, type) === null) out.push(`${key} (${typeLabel(type)} 조합의 파츠를 만들지 못했습니다)`);
    }
    return out;
  }

  const loading = new Map();
  function loadMotion(name) {  // the Promise of window.PARTS[name]: its script put in the page, once
    window.PARTS = window.PARTS || {};
    if (window.PARTS[name]) return Promise.resolve(window.PARTS[name]);
    if (!loading.has(name)) {
      loading.set(name, new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = partsFile(name);
        script.onload = () => (window.PARTS[name] ? resolve(window.PARTS[name]) : reject(new Error(`${partsFile(name)}에 ${name} 파츠가 없습니다`)));
        script.onerror = () => reject(new Error(`${partsFile(name)}를 읽을 수 없습니다`));
        document.head.appendChild(script);
      }).catch((err) => { loading.delete(name); throw err; }));
    }
    return loading.get(name);
  }

  const stage = $("stage");
  let anims = [];
  const clearStage = () => {
    anims.forEach((a) => a.destroy());
    anims = [];
    stage.replaceChildren();
  };
  // draws the parts (data: {key: Lottie}) from the frame on; the keys of the ones with no Lottie
  function drawStage(parts, data, frame) {
    clearStage();
    const missing = [];
    for (const part of parts) {
      if (!data[part.key]) { missing.push(part.key); continue; }
      const box = document.createElement("div");
      box.className = "part";
      box.dataset.part = part.key;
      stage.appendChild(box);  // (the DOM order is the stack's: bottom to top)
      // (a copy: lottie-web completes the data it is given)
      anims.push(lottie.loadAnimation({ container: box, renderer: "svg", loop: true, autoplay: false, animationData: structuredClone(data[part.key]) }));
    }
    for (const a of anims) (playing ? a.goToAndPlay(frame, true) : a.goToAndStop(frame, true));
    return missing;
  }

  // the layers of the combination under the preview, the top one first: layer, item, band and the size of each part, and the
  // number of layers and the total above. A list that has no sizes (made before they were written) shows "—" and no total.
  // The test's marks: #layers-summary[data-count][data-total][data-motion-type], #layers tbody tr[data-part][data-bytes].
  function renderLayers(parts, type) {
    const known = parts.every((p) => p.bytes !== null);
    const total = known ? sum(parts.map((p) => p.bytes)) : null;
    const summary = $("layers-summary");
    summary.dataset.count = String(parts.length);
    summary.dataset.motionType = type;
    if (total === null) delete summary.dataset.total; else summary.dataset.total = String(total);
    summary.textContent = !parts.length ? "레이어 없음"
      : `레이어 ${parts.length}개 · ${total === null ? "용량 정보 없음" : `전체 용량 ${sizeText(total)}`}`
        + (type === "human" ? "" : ` · 모션 타입 ${typeLabel(type)}`);
    $("layers-scroll").hidden = $("layers-note").hidden = !parts.length;
    document.querySelector("#layers tbody").replaceChildren(...[...parts].reverse().map((p) => {
      const tr = document.createElement("tr");
      tr.dataset.part = p.key;
      if (p.bytes !== null) tr.dataset.bytes = String(p.bytes);
      tr.title = `${p.key} · z ${p.z}`;
      const cells = [[p.layerKey, ""], [p.slot === "base" ? "기본 몸" : `${p.slot}/${p.item}`, "item"], [String(p.band), "num"],
                     [p.bytes === null ? NO_SIZE : sizeText(p.bytes), "num"]];
      for (const [text, className] of cells) {
        const td = document.createElement("td");
        if (className) td.className = className;
        td.textContent = text;
        tr.appendChild(td);
      }
      return tr;
    }));
  }

  let drawing = 0;  // (the draw asked for last wins: a motion's parts may arrive after another pick)
  async function render(keepFrame) {
    const mine = ++drawing, name = motion;
    stage.dataset.ready = "0";
    refreshItems();
    try { window.history.replaceState(null, "", `#s=${base64url(JSON.stringify(effectiveSelection(selection)))}&m=${encodeURIComponent(name)}`); } catch { /* file:// may refuse */ }
    const frame = keepFrame && anims[0] ? anims[0].currentFrame : 0;
    const notes = [];
    let data = null;
    try { data = await loadMotion(name); } catch (err) { notes.push(err.message); }
    if (mine !== drawing) return;
    const resolved = resolveAvatar(selection), type = combinationType(selection);
    const parts = visibleParts(name, resolved, type);
    renderLayers(parts, type);  // (the list's own parts: it shows what the combination is made of whether or not the data came)
    if (data) {
      const missing = drawStage(parts, data, frame);
      if (missing.length) {
        notes.push(`파츠 데이터가 없어 그리지 못했습니다: ${missing.join(", ")}`);
        console.error(`parts without data in ${partsFile(name)}: ${missing.join(", ")}`);
      }
      for (const other of Object.keys(window.PARTS)) if (other !== name) { delete window.PARTS[other]; loading.delete(other); }  // (one motion's parts at a time: they are big)
    } else {
      clearStage();
    }
    const left = undrawable(resolved, name, type);
    if (left.length) notes.push(`그리지 않은 아이템: ${left.join(", ")}`);
    $("note").textContent = notes.join("\n");
    stage.style.background = resolved.background || "#ffffff";
    stage.dataset.ready = "1";
  }

  // ---------------------------------------------------------------- the picker: tabs, and the items of every slot (built once)
  const listed = (slotKey) => slots[slotKey].items.filter((i) => { const r = recordFor(slotKey, i.id); return r && (!r.source || r.source === i.id); });
  const isLeaf = (t) => t.slotKey && slots[t.slotKey] && slots[t.slotKey].kind === "asset" && t.slotKey !== "emoji" && listed(t.slotKey).length > 0;
  const leavesOf = (tab) => (tab.children.length ? tab.children : [tab]).filter(isLeaf);
  const tabs = catalog.tabs.filter((t) => leavesOf(t).length);
  const reached = new Set(tabs.flatMap((t) => leavesOf(t).map((l) => l.slotKey)));
  for (const key of Object.keys(slots)) {  // (a slot the tabs do not reach, with items in the list: a tab of its own)
    if (slots[key].kind === "asset" && key !== "emoji" && !reached.has(key) && listed(key).length) {
      tabs.push({ key, label: key, slotKey: key, children: [] });
    }
  }
  let tabKey = tabs.length ? tabs[0].key : null, leafKey = null;

  const button = (text, pressed, onclick) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = text;
    b.setAttribute("aria-pressed", String(pressed));
    b.onclick = onclick;
    return b;
  };
  const cell = (slotKey, item) => {
    const record = recordFor(slotKey, item.id);
    const b = document.createElement("button");
    b.type = "button";
    b.className = "item";
    b.dataset.slot = slotKey;
    b.dataset.item = item.id;
    const thumb = THUMBS[`${slotKey}/${item.id}`];
    if (thumb) {
      const img = document.createElement("img");
      img.className = "thumb";
      img.loading = "lazy";
      img.alt = "";
      img.src = thumb;
      b.appendChild(img);
    } else {
      b.insertAdjacentHTML("beforeend", '<div class="none-thumb">미리보기 없음</div>');
    }
    const name = document.createElement("div");
    name.className = "name";
    const group = record.group && (slots[slotKey].itemGroups || []).find((g) => g.id === record.group);
    name.textContent = group ? group.label : item.id;  // (a face group: 인상 N; its id in the motion is the button's title)
    b.appendChild(name);
    const size = document.createElement("div");  // (the size of the item's parts in the motion: refreshItems writes it)
    size.className = "size";
    b.appendChild(size);
    const badges = [...(record.status === "ok" ? [] : [[STATUS_TEXT[record.status] || record.status, "off"]]),
                    ...(typeOf(record) === "human" ? [] : [[typeLabel(typeOf(record)), "type"]]),
                    ...(record.marks || []).map((m) => [m, "mark"])];
    for (const [text, kind] of badges) {
      const badge = document.createElement("span");
      badge.className = `badge ${kind}`;
      badge.textContent = text;
      b.appendChild(badge);
    }
    b.onclick = () => { selection = applySelection(selection, slotKey, item.id); render(true); };
    return b;
  };
  const noneCell = (slotKey) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "none";
    b.dataset.slot = slotKey;
    b.textContent = "없음";
    b.onclick = () => { selection = applySelection(selection, slotKey, null); render(true); };
    return b;
  };
  function slotSection(slotKey) {
    const slot = slots[slotKey], section = document.createElement("section");
    section.className = "slot";
    section.dataset.slot = slotKey;
    const grid = (nodes) => {
      const g = document.createElement("div");
      g.className = "grid";
      g.replaceChildren(...nodes);
      return g;
    };
    const members = listed(slotKey);
    const groupIds = new Set(slot.itemGroups.map((g) => g.id));
    const groups = [...slot.itemGroups.map((g) => ({ label: g.label, items: members.filter((i) => i.group === g.id) })),
                    { label: "기타", items: members.filter((i) => !groupIds.has(i.group)) }].filter((g) => g.items.length);
    if (!slot.required) section.appendChild(grid([noneCell(slotKey)]));
    if (members.every((i) => recordFor(slotKey, i.id).group)) {  // (the faces: one button an impression, in a row)
      section.appendChild(grid(members.map((i) => cell(slotKey, i))));
    } else if (groups.length === 1 && groups[0].label === "기타") {  // (a slot with no groups: one grid)
      section.appendChild(grid(groups[0].items.map((i) => cell(slotKey, i))));
    } else {
      for (const g of groups) {
        const head = document.createElement("h3");
        head.textContent = `${g.label} · ${g.items.length}개`;
        section.append(head, grid(g.items.map((i) => cell(slotKey, i))));
      }
    }
    return section;
  }
  const sections = new Map(tabs.flatMap((t) => leavesOf(t).map((l) => [l.slotKey, slotSection(l.slotKey)])));
  $("slots").replaceChildren(...sections.values());

  function renderTabs() {
    const tab = tabs.find((t) => t.key === tabKey) || tabs[0];
    if (!tab) return;
    tabKey = tab.key;
    const leaves = leavesOf(tab);
    if (!leaves.some((l) => l.key === leafKey)) leafKey = leaves[0].key;
    $("tabs").replaceChildren(...tabs.map((t) => button(t.label, t.key === tabKey, () => { tabKey = t.key; leafKey = null; renderTabs(); })));
    $("subtabs").replaceChildren(...(tab.children.length ? leaves.map((l) => button(l.label, l.key === leafKey, () => { leafKey = l.key; renderTabs(); })) : []));
    const leaf = leaves.find((l) => l.key === leafKey);
    for (const [key, section] of sections) section.hidden = key !== leaf.slotKey;
  }

  // the state of every button: the item worn, the rule that locks it (disableState: the studio's), the list's word on it, and the
  // size of its parts in the motion (the total on the button; the title has a line for each part. None for an item the page does
  // not draw, or when the list has no sizes)
  function refreshItems() {
    const locks = disableState(selection);
    for (const b of document.querySelectorAll("#slots button.item")) {
      const { slot, item } = b.dataset, record = recordFor(slot, item), why = whyNot(record), locked = isDisabled(locks, slot, item);
      const parts = record && record.status === "ok" ? record.parts[motion] || [] : [];
      const sizes = parts.map(bytesOf);
      b.querySelector(".size").textContent = parts.length && sizes.every((s) => s !== null) ? sizeText(sum(sizes)) : "";
      b.disabled = !!why || locked;
      b.title = why || (locked ? "규칙으로 잠겼습니다: 지금 입은 아이템과 함께 쓸 수 없습니다"
        : [record ? nameIn(record, motion) : item, ...parts.map((p, i) => `${p.layerKey} ${sizes[i] === null ? NO_SIZE : sizeText(sizes[i])}`)].join("\n"));
      b.classList.toggle("selected", listedItem(slot, selectedItemId(slot, selection)) === listedItem(slot, item));
      b.classList.toggle("locked", locked && !why);
      b.classList.toggle("off", !!why);
    }
    for (const b of document.querySelectorAll("#slots button.none")) {
      b.classList.toggle("selected", selectedItemId(b.dataset.slot, selection) === undefined);
    }
  }

  // ---------------------------------------------------------------- the header and the motion
  function renderInfo() {
    const m = RELEASE.motions.find((x) => x.name === motion);
    $("info").textContent = `카탈로그 ${RELEASE.catalogVersion} · 만든 때 ${RELEASE.builtAt} · 모션 ${m.name} (${m.frames}프레임, ${m.fps}fps) · 해시 ${m.hash}`;
  }
  const picker = $("motion");
  picker.replaceChildren(...motionNames.map((name) => {
    const option = document.createElement("option");
    option.value = option.textContent = name;
    return option;
  }));
  picker.value = motion;
  picker.onchange = () => { motion = picker.value; renderInfo(); render(false); };
  $("play").onclick = () => {
    playing = !playing;
    $("play").textContent = playing ? "정지" : "재생";
    for (const a of anims) (playing ? a.play() : a.pause());
  };

  renderInfo();
  renderTabs();
  render(false);
})();
