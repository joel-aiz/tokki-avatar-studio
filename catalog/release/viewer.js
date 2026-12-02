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
// drawn, bottom to top (data-part: its key), and says it has drawn with data-ready="1".
"use strict";

(() => {
  const $ = (id) => document.getElementById(id);
  const FACE = "faceexpression";  // the slot whose item's effects (the tears, the marks, the shade) are parts of their own
  const THUMBS = window.AVATAR_THUMBS || {};
  const items = RELEASE.items;  // the list's items, in its order
  const recordOf = new Map(items.map((r) => [`${r.slot}/${r.item}`, r]));
  const motionNames = RELEASE.motions.map((m) => m.name);
  const STATUS_TEXT = { unsupported: "미지원", failed: "생성 못 함", stale: "조각이 없거나 낡음" };

  // a motion's parts file: data/parts-<motion>.js, the name written as lottie_release writes a folder's (a character a file name could mind: "_")
  const partsFile = (name) => `data/parts-${name.replace(/[^A-Za-z0-9_.-]/g, "_")}.js`;
  const stemOf = (file) => file.slice(file.lastIndexOf("/") + 1).replace(/\.lottie$/, "");
  const keyOf = (record, part) => `${record.slot}/${record.item}/${stemOf(part.file)}`;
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
  // The parts the selection shows in the motion, bottom to top: the list's parts of the (slot, item, layerKey) that resolveAvatar
  // says are visible, and the effects of the face expression worn; by band, the ones of a band in the list's order.
  function visibleParts(name, resolved) {
    const wanted = new Set(resolved.parts.map((p) => `${p.slotKey}/${p.itemId}/${p.layerKey}`));
    const face = selectedItemId(FACE, selection);
    const out = [];
    for (const record of items) {
      if (record.status !== "ok") continue;
      for (const part of record.parts[name] || []) {
        const shown = part.kind === "effect" ? !!face && record.slot === FACE && record.item === face
          : wanted.has(`${record.slot}/${record.item}/${part.layerKey}`);
        if (shown) out.push({ key: keyOf(record, part), band: part.band });
      }
    }
    return out.sort((a, b) => a.band - b.band);  // (a stable sort)
  }
  // the items worn that the stage cannot draw: not in the list, or not "ok" there
  function undrawable(resolved) {
    const out = [];
    for (const key of new Set(resolved.parts.map((p) => `${p.slotKey}/${p.itemId}`))) {
      const why = whyNot(recordOf.get(key));
      if (why) out.push(`${key} (${why})`);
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
    const resolved = resolveAvatar(selection);
    const parts = visibleParts(name, resolved);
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
    const left = undrawable(resolved);
    if (left.length) notes.push(`그리지 않은 아이템: ${left.join(", ")}`);
    $("note").textContent = notes.join("\n");
    stage.style.background = resolved.background || "#ffffff";
    stage.dataset.ready = "1";
  }

  // ---------------------------------------------------------------- the picker: tabs, and the items of every slot (built once)
  const listed = (slotKey) => slots[slotKey].items.filter((i) => recordOf.has(`${slotKey}/${i.id}`));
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
    const record = recordOf.get(`${slotKey}/${item.id}`);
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
    name.textContent = item.id;
    b.appendChild(name);
    const badges = [...(record.status === "ok" ? [] : [[STATUS_TEXT[record.status] || record.status, "off"]]),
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
    if (groups.length === 1 && groups[0].label === "기타") {  // (a slot with no groups: one grid)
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

  // the state of every button: the item worn, the rule that locks it (disableState: the studio's), the list's word on it
  function refreshItems() {
    const locks = disableState(selection);
    for (const b of document.querySelectorAll("#slots button.item")) {
      const { slot, item } = b.dataset, why = whyNot(recordOf.get(`${slot}/${item}`)), locked = isDisabled(locks, slot, item);
      b.disabled = !!why || locked;
      b.title = why || (locked ? "규칙으로 잠겼습니다: 지금 입은 아이템과 함께 쓸 수 없습니다" : item);
      b.classList.toggle("selected", selectedItemId(slot, selection) === item);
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
