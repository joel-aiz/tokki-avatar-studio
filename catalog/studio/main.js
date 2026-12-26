// Avatar Studio (the tabs, the toolbar, 모아보기, and the page put up).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- modes + toolbar
  // The Mac app (window.AVATAR_APP, from app-mode.js: the server's AVATAR_APP=1) leaves out the 연기 group (액팅, 채팅),
  // 점검 and 모아보기 (릴리즈 stays, without its 엔진 빌드: package.js): their buttons and a group left with none are not drawn, and setMode sends
  // a left-out mode to 편집 (the server answers their requests 404: tools/studio_server.py's app_blocked). (The 아바타 tab has
  // no 점검 of its own any more; its 태깅 stays in the app.)
  const APP_LEFT_OUT_MODES = ["acting", "chat", "check", "lab"];
  if (window.AVATAR_APP) {
    APP_LEFT_OUT_MODES.forEach((m) => document.querySelector(`#modes button[data-mode="${m}"]`)?.remove());
    document.querySelectorAll("#modes .mode-group").forEach((g) => {
      if (g.querySelector("button")) return;
      document.querySelector(`#menus button[data-menu="${g.dataset.menu}"]`).remove();
      g.remove();
    });
  }
  // tabs of two views: 연기's 대본 ("acting") or 대화 ("chat") picked on top (.tab-view), the one used last opened again;
  // 리깅's 파츠 v1 ("rig") or 파츠 v2 ("rigtest"), as the header's parts system says (setParts)
  // and 모션's the same (v2: "motionv2", setMode)
  const TAB_VIEWS = { acting: ["acting", "chat"], rig: ["rig", "rigtest"], motion: ["motion", "motionv2"] };
  const tabView = { acting: "acting", rig: partsSystem === "v2" ? "rigtest" : "rig" };
  // what each tab is for, a line beside the tabs (none in the maker and the item editor: their own titles say it)
  const TAB_NOTES = {
    edit: "아이템을 골라 아바타에 입혀 봅니다. 여기서 만든 아바타를 다른 탭에서도 씁니다.",
    itemmoves: "헤어 · 악세사리 · 바디템이 스스로 움직이는 모양을 만듭니다. 파츠 v1과 v2에 함께 쓰입니다.",
    saved: "지금 아바타의 조합을 저장하고 다시 불러옵니다.",
    motion: "모션을 보고, 말로 부탁해 새로 만들고, 내보냅니다.",
    motionv2: "모션을 보고 새로 만듭니다. 파츠 v2의 모션은 v1과 따로 저장하고, 릴리즈에는 아직 들어가지 않습니다.",
    history: "전에 만든 모션과 아이템 움직임을 다시 열어 이어서 고칩니다.",
    acting: "대본이나 대화에 맞춰 아바타가 표정과 몸짓으로 연기합니다.",
    lab: "여러 옷을 고른 자세로 한 번에 봅니다.",
    check: "모든 옷과 모션에서 이상한 곳을 찾습니다.",
    package: "릴리즈로 표시한 모션을 모든 인상과 아이템으로 내보냅니다.",
    rig: "자세를 바꿔 보며 확인합니다. 관절 규칙을 바꾸면 모든 옷에 적용됩니다.",
  };
  const menuTab = {};  // menu -> its tab used last
  const tabOf = (m) => Object.keys(TAB_VIEWS).find((t) => TAB_VIEWS[t].includes(m)) || m;
  // the line of the tab open is read aloud (#tab-note) and is each tab's tooltip, a menu's with one tab; seen only when it warns
  function renderTabNote() {
    const key = TAB_NOTES[mode] ? mode : tabOf(mode), warns = tabOf(mode) === "acting" && partsSystem === "v2";
    $("tab-note").textContent = ["create", "itemedit", "draft"].includes(mode) ? "" : TAB_NOTES[key] + (warns ? " 아직 파츠 v1으로 보입니다." : "");
    $("tab-note").classList.toggle("warns", warns);
    document.querySelectorAll("#modes .mode-group").forEach((g) => {
      const tabs = [...g.querySelectorAll("button")];
      tabs.forEach((b) => { b.title = b.dataset.mode === tabOf(mode) && TAB_NOTES[mode] || TAB_NOTES[b.dataset.mode]; });
      document.querySelector(`#menus button[data-menu="${g.dataset.menu}"]`).title = tabs.length === 1 ? tabs[0].title : "";
    });
  }
  // the header's pick: kept in this browser; the 리깅 tab shows the parts' own view, the tabs that make motions open or
  // shut their makes (their bars and cards drawn again)
  // 리깅's 크게 보기: the preview 480px wide (the 리깅 테스트's size), kept in this browser and shared with the 리깅 테스트's page
  // (pose_rig_lab/page.html reads the same key, and each hears the other change it)
  const RIG_ZOOM_KEY = "studio.rig.zoom";
  const rigZoomOn = () => { try { return localStorage.getItem(RIG_ZOOM_KEY) === "1"; } catch { return false; } };
  function showRigZoom() {
    const btn = $("btn-rig-zoom"), on = rigZoomOn();
    btn.hidden = mode !== "rig";
    btn.setAttribute("aria-pressed", String(on));
    btn.title = on ? "프리뷰 원래 크기로" : "프리뷰 크게 보기";
    document.querySelector("main.layout").classList.toggle("zoom", mode === "rig" && on);
  }
  $("btn-rig-zoom").onclick = () => {
    try { localStorage.setItem(RIG_ZOOM_KEY, rigZoomOn() ? "0" : "1"); } catch { /* (a private window: not kept) */ }
    showRigZoom();
  };
  window.addEventListener("storage", (e) => { if (e.key === RIG_ZOOM_KEY) showRigZoom(); });
  function setParts(next) {
    partsSystem = next === "v2" ? "v2" : "v1";
    try { localStorage.setItem(PARTS_KEY, partsSystem); } catch { /* (a private window: for this page only) */ }
    renderPartsMenu();
    tabView.rig = partsSystem === "v2" ? "rigtest" : "rig";
    if (tabOf(mode) === "rig") setMode(tabView.rig);
    else if (tabOf(mode) === "motion") setMode("motion");
    else renderTabNote();
    if (mode === "lab") openLab();
  }
  function setMode(next) {
    if (window.AVATAR_APP && APP_LEFT_OUT_MODES.includes(next)) next = "edit";
    if (next === "motion" && partsSystem === "v2") next = "motionv2";
    const was = mode;
    mode = next;
    if (tabOf(mode) === "acting") tabView.acting = mode;
    document.querySelectorAll(".tab-view button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === mode)));
    // 모션 만들기 ("create", the '+' card's) is the 아바타 tab's, the item editor ("itemedit") its list's: their buttons stay
    // pressed. Leaving the item editor drops its state (itemedit.js asked first: the tab buttons below)
    if (mode !== "itemedit" && was === "itemedit") dropItem();
    const tab = mode === "create" ? "motion" : mode === "itemedit" ? "itemmoves" : mode === "draft" ? "edit" : tabOf(mode);
    document.querySelectorAll("#modes button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === tab)));
    const menu = document.querySelector(`#modes button[data-mode="${tab}"]`).parentElement.dataset.menu;
    menuTab[menu] = tab;
    document.querySelectorAll("#modes .mode-group").forEach((g) => { g.hidden = g.dataset.menu !== menu || g.querySelectorAll("button").length < 2; });
    document.querySelectorAll("#menus button").forEach((b) => b.setAttribute("aria-current", String(b.dataset.menu === menu)));
    $("panel-edit").hidden = mode !== "edit";
    $("panel-draft").hidden = mode !== "draft";
    $("panel-saved").hidden = mode !== "saved";
    $("panel-motion").hidden = mode !== "motion";
    $("panel-motionv2").hidden = mode !== "motionv2";
    $("panel-create").hidden = mode !== "create";
    createPlaceStage(mode === "create");  // the preview and its player in the maker's left column, or back
    $("panel-acting").hidden = mode !== "acting";
    $("panel-rig").hidden = mode !== "rig";
    $("panel-lab").hidden = mode !== "lab";
    $("panel-rigtest").hidden = mode !== "rigtest";
    $("panel-history").hidden = mode !== "history";
    $("panel-items").hidden = !itemsMode();  // (악세사리 and 바디템: one panel, each tab its own slots)
    $("panel-itemedit").hidden = mode !== "itemedit";
    itemEditPlaceStage(mode === "itemedit");  // the preview and its player in the item editor's left column, or back
    if (mode !== "itemedit") leaveItems();
    frameBusy(false);  // (the tab opened puts the ring back while it makes what it plays)
    $("panel-chat").hidden = mode !== "chat";
    $("panel-check").hidden = mode !== "check";
    $("panel-package").hidden = mode !== "package";
    renderTabNote();
    // (헤어 · 악세사리 · 바디템's list: shown by items.js once the item picked plays)
    $("player").hidden = !["motion", "acting", "rig", "create", "itemedit"].includes(mode);
    $("motion-perf").hidden = mode !== "motion";
    $("toolbar").hidden = ["motion", "motionv2", "acting", "rig", "chat", "create", "itemedit", "rigtest", "draft"].includes(mode) || itemsMode();  // these tabs play the avatar, not the editor
    $("frame").hidden = mode === "chat";  // (the chat's two avatars are on its panel)
    $("layers-box").hidden = $("selection-box").hidden = mode !== "edit";  // what the avatar is made of: for editing it
    // no preview column where the avatar is not what the tab is about (the chat has its own two; 세트 saves the one shown;
    // the maker and the item editor have the preview in their left column; the items' lists show the item picked)
    showRigZoom();
    document.querySelector("main.layout").classList.toggle("wide", ["chat", "check", "lab", "package", "create", "history",
                                                                     "itemedit", "rigtest", "motionv2", "draft"].includes(mode));
    if (mode !== "chat") { stopChat(); ["me", "other"].forEach((w) => destroyAvatar($(`chat-frame-${w}`))); }
    if (mode !== "rig") rigStopEngine();
    $("save-form").classList.remove("open");
    // thumbnails hold lottie players: free them when their panel is hidden
    if (mode !== "saved") ["saved-cards", "random-cards"].forEach((id) => $(id).querySelectorAll(".frame").forEach(destroyAvatar));
    if (mode !== "motion") { $("motion-cards").querySelectorAll(".frame").forEach(destroyAvatar); rigToken++; }
    if (mode === "edit") renderEdit();
    if (mode === "saved") renderSets();
    if (mode === "check") renderCheckTab();
    if (mode === "package") renderPackageTab();
    if (mode === "lab") openLab();
    // 리깅 테스트: the pose rig lab (tools/pose_rig_lab, built into catalog/rig_test/index.html), a page of its own beside
    // this one (also from a file: it needs no server); loaded the first time the tab is opened (5 MB)
    if (mode === "rigtest" && !$("rigtest-frame").getAttribute("src")) $("rigtest-frame").src = "rig_test/index.html";
    if (mode === "motionv2" && !$("motionv2-frame").getAttribute("src")) $("motionv2-frame").src = "rig_test/index.html?view=motions";
    if (mode === "history") renderHistoryTab();  // (read anew each time: the maker keeps drafts meanwhile)
    if (itemsMode()) openItems();
    renderPreview();
  }
  // (out of the item editor only with its card's changes given up: itemedit.js's itemEditLeaveOk)
  function openTab(tab) {
    if (mode === "itemedit" && !itemEditLeaveOk()) return;
    setMode(tabView[tab] || tab);
  }
  document.querySelectorAll("#modes button").forEach((b) => { b.onclick = () => openTab(b.dataset.mode); });
  // a menu opens the tab of it used last, its first at first
  document.querySelectorAll("#menus button").forEach((b) => { b.onclick = () =>
    openTab(menuTab[b.dataset.menu] || document.querySelector(`#modes [data-menu="${b.dataset.menu}"] button`).dataset.mode); });
  document.querySelectorAll(".tab-view button").forEach((b) => { b.onclick = () => setMode(b.dataset.view); });
  renderTabNote();  // (the studio opens on 아이템 without setMode: the menu's own markup says so)
  // 파츠 ▾: the button names the parts system in use, its list checks it; a pick shuts the list
  function renderPartsMenu() {
    $("btn-parts-menu").textContent = `파츠 ${partsSystem}`;
    document.querySelectorAll("#parts-list .parts-option").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.parts === partsSystem)));
  }
  function partsMenuShow(open) {
    $("parts-list").hidden = !open;
    $("btn-parts-menu").setAttribute("aria-expanded", String(open));
  }
  $("btn-parts-menu").onclick = () => partsMenuShow($("parts-list").hidden);
  document.querySelectorAll("#parts-list .parts-option").forEach((b) => { b.onclick = () => {
    partsMenuShow(false);
    if (b.dataset.parts !== partsSystem) setParts(b.dataset.parts);
  }; });
  document.addEventListener("click", (e) => { if (!$("parts-pick").contains(e.target)) partsMenuShow(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") partsMenuShow(false); });
  $("parts-pick").hidden = false;
  renderPartsMenu();

  // ---------------------------------------------------------------- 모아보기
  // 파츠 v1: the avatar set in 편집 in the representative outfits, in the poses picked (tools/joint_split/page.html, in a
  // frame; its poses are this page's RIG_ARMS and RIG_LEGS): the frame says it is ready, then it is sent the
  // selection, and again each time the tab is opened. An outfit that cannot be rigged says so in its own row.
  // 파츠 v2: the 리깅 테스트's page as a grid (rig_test/index.html?view=grid): the v2 outfits in its poses; it needs no
  // server and is sent nothing.
  const LAB_PAGES = { v1: "lab/joints/?embed", v2: "rig_test/index.html?view=grid" };
  let labReady = false;
  const labSend = () => {
    const frame = $("lab-frame");
    if (!labReady || !frame.contentWindow) return;
    frame.contentWindow.postMessage({ type: "joint-lab:avatar", selection: effectiveSelection(selection) }, location.origin);
  };
  function openLab() {
    const frame = $("lab-frame"), page = LAB_PAGES[partsSystem], v2 = partsSystem === "v2";
    $("lab-offline").hidden = SERVER || v2;
    frame.hidden = !SERVER && !v2;
    if (frame.hidden) return;
    if (frame.getAttribute("src") !== page) { labReady = false; frame.src = page; }  // made the first time (or parts changed)
    else if (!v2) labSend();
  }
  // the 리깅 테스트 and 모션 (파츠 v2; the one on show): told the top, bottom and set 편집 has on (a slot's default, the inner wear, as none), when it
  // says it is ready and each time the avatar changes; it puts on their v2 conversions where it has them. The whole
  // selection too: its face, hair and accessories (POST /api/rig-test/avatar)
  const V2_FRAMES = ["rigtest", "motionv2"];
  function rigTestSend() {
    const frame = $(`${mode}-frame`);
    if (!frame.contentWindow || !frame.getAttribute("src")) return;
    const sel = effectiveSelection(selection), worn = (k) => (sel[k] && sel[k] !== slots[k]?.defaultItemId ? sel[k] : null);
    frame.contentWindow.postMessage({ type: "rig-test:avatar", top: worn("top"), bottom: worn("bottom"), shoes: worn("shoes"), socks: worn("socks"), setup: worn("setup"), selection: sel, moves: itemMovesSaved }, location.origin);
  }
  window.addEventListener("message", (e) => {
    if (e.origin === location.origin && e.data?.type === "rig-test:ready" && V2_FRAMES.includes(mode) && e.source === $(`${mode}-frame`).contentWindow) rigTestSend();
  });
  window.addEventListener("message", (e) => {
    if (e.origin !== location.origin || e.source !== $("lab-frame").contentWindow) return;
    const type = e.data?.type;
    if (type === "joint-lab:ready") { labReady = true; if (mode === "lab") labSend(); }
    else if (type === "joint-lab:height" && e.data.height > 0) $("lab-frame").style.height = `${Math.ceil(e.data.height)}px`;
    else if (type === "rig-test:add-set") addSetFromLab(e.data);
  });
  // 모아보기 (파츠 v2)'s 크게 보기 → 「세트에 추가」: the avatar 편집 has on with that cell's top, bottom or one-piece outfit put on (a set worn
  // taken off first: the top or bottom shows), named as asked, kept as 세트's 저장 keeps one. The page is told how it went
  async function addSetFromLab(data) {
    const reply = (msg) => $("lab-frame").contentWindow?.postMessage({ type: "rig-test:set-added", ...msg }, location.origin);
    const slot = data?.slot, item = data?.item;
    if (!["top", "bottom", "setup"].includes(slot) || typeof item !== "string" || !findItem(slot, item)) return reply({ error: "카탈로그에 없는 옷입니다" });
    let sel = effectiveSelection(selection);
    if (slots.setup && sel.setup && sel.setup !== slots.setup.defaultItemId) sel = applySelection(sel, "setup", slots.setup.defaultItemId ?? null);
    sel = effectiveSelection(applySelection(sel, slot, item));
    const name = ((await askText("세트 이름", `${item} 조합`, { maxLength: 40 })) || "").trim().slice(0, 40);
    if (!name) return reply({ cancelled: true });
    const set = { id: newId(), name, createdAt: Date.now(), catalogVersion: catalog.version, selection: sel };
    sets = [...sets, set];
    if (!(await keepSet(set))) { sets = sets.filter((x) => x !== set); return reply({ error: "저장하지 못했습니다" }); }
    renderSaved();
    toast(`'${name}' 세트에 추가됨`);
    reply({ name });
  }

  $("btn-settings").hidden = !SERVER;  // (the AI connection is the server's)
  $("btn-settings").onclick = openSettings;
  // (작업 ▾: work.js)
  $("btn-save").onclick = openSaveForm;
  $("btn-random").onclick = () => setSelection(randomSelection());
  $("btn-reroll").onclick = reroll;
  $("btn-default").onclick = () => setSelection(defaultSelection());
  $("btn-undo").onclick = () => {
    if (!history.length) return;
    const prev = history[history.length - 1];
    history = history.slice(0, -1);
    setSelection(prev, { remember: false });
  };
  $("btn-motion").onclick = (e) => { motion = !motion; e.currentTarget.setAttribute("aria-pressed", String(motion)); renderPreview(); };
  $("btn-emoji").onclick = (e) => { showEmoji = !showEmoji; e.currentTarget.setAttribute("aria-pressed", String(showEmoji)); renderPreview(); };
  $("btn-copy").onclick = async () => {
    try { await navigator.clipboard.writeText($("selection").textContent); toast("복사했습니다"); }
    catch { toast("복사하지 못했습니다. 직접 선택해 복사하세요"); }
  };

  const fromHash = selectionFromHash();
  if (fromHash) selection = fromHash;
  renderPreview();
  renderSaved();
  renderEdit();
  // the manifest marks the items that move on their own: draw the grid again once it is here
  // (and the preview plays those items)
  if (SERVER) refreshManifest().then(() => { if (mode === "edit") renderEdit(); if (mode !== "motion") renderPreview(); })
    .catch(() => {});
  // the saved sets from sets/ (tests/viewer_sets.js waits on it)
  window.studioSetsReady = SERVER ? loadServerSets().then(() => { renderSaved(); renderPreview(); }) : Promise.resolve();
