// Avatar Studio (the tabs, the toolbar, 모아보기, and the page put up).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- modes + toolbar
  // The Mac app (window.AVATAR_APP, from app-mode.js: the server's AVATAR_APP=1) leaves out the 연기 group (액팅, 채팅), the
  // 출시 group (점검, 패키지) and 모아보기: their buttons and a group left with none are not drawn, and setMode sends
  // a left-out mode to 편집 (the server answers their requests 404: tools/studio_server.py's app_blocked). The 점검 button of
  // the 아바타 tab and the badges of its cards are left out in checks.js.
  const APP_LEFT_OUT_MODES = ["acting", "chat", "check", "package", "lab"];
  if (window.AVATAR_APP) {
    APP_LEFT_OUT_MODES.forEach((m) => document.querySelector(`#modes button[data-mode="${m}"]`)?.remove());
    document.querySelectorAll("#modes .mode-group").forEach((g) => { if (!g.querySelector("button")) g.remove(); });
  }
  function setMode(next) {
    if (window.AVATAR_APP && APP_LEFT_OUT_MODES.includes(next)) next = "edit";
    const was = mode;
    mode = next;
    // 모션 만들기 ("create", the '+' card's) is the 아바타 tab's, the item editor ("itemedit") its list's: their buttons stay
    // pressed. Leaving the item editor drops its state (itemedit.js asked first: the tab buttons below)
    if (mode !== "itemedit" && was === "itemedit") dropItem();
    const tab = mode === "create" ? "motion" : mode === "itemedit" ? itemEditTab : mode;
    document.querySelectorAll("#modes button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === tab)));
    $("panel-edit").hidden = mode !== "edit";
    $("panel-saved").hidden = mode !== "saved";
    $("panel-motion").hidden = mode !== "motion";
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
    // (헤어 · 악세사리 · 바디템's list: shown by items.js once the item picked plays)
    $("player").hidden = !["motion", "acting", "rig", "create", "itemedit"].includes(mode);
    $("motion-perf").hidden = mode !== "motion";
    $("toolbar").hidden = ["motion", "acting", "rig", "chat", "create", "itemedit", "rigtest"].includes(mode) || itemsMode();  // these tabs play the avatar, not the editor
    $("frame").hidden = mode === "chat";  // (the chat's two avatars are on its panel)
    $("layers-box").hidden = $("selection-box").hidden = mode !== "edit";  // what the avatar is made of: for editing it
    // no preview column where the avatar is not what the tab is about (the chat has its own two; 세트 saves the one shown;
    // the maker and the item editor have the preview in their left column; the items' lists show the item picked)
    document.querySelector("main.layout").classList.toggle("wide", ["chat", "check", "lab", "package", "create", "history",
                                                                     "itemedit", "rigtest"].includes(mode));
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
    if (mode === "history") renderHistoryTab();  // (read anew each time: the maker keeps drafts meanwhile)
    if (itemsMode()) openItems();
    renderPreview();
  }
  // (out of the item editor only with its card's changes given up: itemedit.js's itemEditLeaveOk)
  document.querySelectorAll("#modes button").forEach((b) => { b.onclick = () => {
    if (mode === "itemedit" && !itemEditLeaveOk()) return;
    setMode(b.dataset.mode);
  }; });

  // ---------------------------------------------------------------- 모아보기
  // The avatar set in 편집 in the representative outfits, in the poses picked (tools/joint_split/page.html, in a
  // frame; its poses are this page's RIG_ARMS and RIG_LEGS): the frame says it is ready, then it is sent the
  // selection, and again each time the tab is opened. An outfit that cannot be rigged says so in its own row.
  let labReady = false;
  const labSend = () => {
    const frame = $("lab-frame");
    if (!labReady || !frame.contentWindow) return;
    frame.contentWindow.postMessage({ type: "joint-lab:avatar", selection: effectiveSelection(selection) }, location.origin);
  };
  function openLab() {
    $("lab-offline").hidden = SERVER;
    const frame = $("lab-frame");
    frame.hidden = !SERVER;
    if (!SERVER) return;
    if (!frame.getAttribute("src")) { labReady = false; frame.src = "lab/joints/?embed"; }  // made the first time only
    else labSend();
  }
  window.addEventListener("message", (e) => {
    if (e.origin !== location.origin || e.source !== $("lab-frame").contentWindow) return;
    const type = e.data?.type;
    if (type === "joint-lab:ready") { labReady = true; if (mode === "lab") labSend(); }
    else if (type === "joint-lab:height" && e.data.height > 0) $("lab-frame").style.height = `${Math.ceil(e.data.height)}px`;
  });

  $("btn-settings").hidden = !SERVER;  // (the AI connection is the server's)
  $("btn-settings").onclick = openSettings;
  // 작업 내보내기: the settings, motions and sets the designer made in one zip (POST api/export/work: output/work-<날짜_NN>.zip),
  // shown in the Finder (POST api/export/reveal). No question asked; what went wrong is the server's own words, toasted
  $("btn-export-work").hidden = !SERVER;  // (the server writes the zip)
  $("btn-export-work").onclick = async () => {
    const button = $("btn-export-work"), post = (body) => ({
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (button.disabled) return;
    button.disabled = true;
    try {
      const { path } = await fetchJson("api/export/work", post({}));
      try {
        await fetchJson("api/export/reveal", post({ path }));
        toast(`작업을 내보냈습니다: ${path}`);
      } catch (e) {
        toast(`작업을 ${path}에 내보냈지만 Finder를 열지 못했습니다: ${e.message}`);
      }
    } catch (e) {
      toast(`작업을 내보내지 못했습니다: ${e.message}`);
    } finally {
      button.disabled = false;
    }
  };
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
