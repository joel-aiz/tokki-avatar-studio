// Avatar Studio: the item editor (mode "itemedit", #panel-itemedit), opened from the 악세사리 · 바디템 list's bar.
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use (it is loaded after items.js: the card, the preview, pickItem).
// Three columns as 모션 만들기's: the preview (the item alone, cut to its area, or on 편집's avatar) with the player and
// 「모션 재생」; the request and the plan card; the item, 저장 · 되돌리기 and the reason 저장 cannot go, the exports (the
// preview's Lottie as a Lottie or a GIF) and 이력 (the versions the server kept of this opening: each plan asked or
// refined and each save, api/item-drafts; a version pressed opens its plan; one made in another catalog version than the
// one in use (its catalogVersion against manifest.catalog.name) says so at the end of its row and as it opens). The tab
// of the item stays pressed and takes back to the list; leaving with the card changed since it came asks first (its
// state is dropped on leaving).
"use strict";

  let itemEditTab = "accitems";  // the list the editor came from (pressed while it is open; 「← 목록」 goes back to it)
  // 이력: [{v, id (the version the server kept), kind: "plan" | "save", request, created (s), plan, catalogVersion (the
  // catalog version it was made in, or null)}] of this opening, in make order; the one the card came from (0: 「저장된
  // 움직임」, the saved settings' card)
  let itemVersions = [], itemVersionShown = 0;
  let itemsExporting = "";  // the export going ("lottie" | "gif"), "" none

  // the tab whose slots have the slot
  const itemTabOf = (slot) => Object.keys(ITEM_TABS).find((t) => ITEM_TABS[t].includes(slot)) || "accitems";
  // 생성 / 수정 (the list's bar): the editor opened on that item, its saved settings as the card, the item alone on the
  // preview. Asked first when the editor is open on another card changed since it came
  async function openItemEditor(id) {
    if (mode === "itemedit" && !itemEditLeaveOk()) return false;
    const slot = Object.values(ITEM_TABS).flat().find((k) => slots[k]?.items.some((i) => i.id === id));
    itemEditTab = itemsMode() ? mode : itemTabOf(slot);
    dropItem();
    itemsAlone = !isHair(slot);  // (a hair alone is hard to read: on the avatar by default)
    itemsHairMotion = null;
    $("itemedit-motion").hidden = true;  // (a hair's: shown once it is told)
    itemsAnim = null;
    itemsLottie = null;
    itemVersions = [];
    itemVersionShown = 0;
    setMode("itemedit");
    renderItemVersions();
    renderItemExports();
    await pickItem(id);
    return true;
  }
  // whether the editor may be left: nothing changed on the card since it came, or a yes
  function itemEditLeaveOk() {
    if (!itemsInfo || !itemsChangedSince()) return true;
    return confirm(`${itemsInfo.item}의 저장하지 않은 연출안을 버릴까요?`);
  }
  $("itemedit-back").onclick = () => { if (itemEditLeaveOk()) setMode(itemEditTab); };

  // the preview's switch: the item alone (the default) or on 편집's avatar; 「모션 재생」 plays it from the start
  $("btn-itemedit-alone").onclick = () => { itemsAlone = true; renderItemsPreview(); };
  $("btn-itemedit-avatar").onclick = () => { itemsAlone = false; renderItemsPreview(); };
  $("btn-itemedit-play").onclick = () => { if (itemsLottie) playItemsLottie(itemsLottie, itemsAlone || !itemsFaceMoves()); };

  // ---- 이력
  // the id of the version the card came from (what the next plan, refine or save goes on from), or null
  const itemVersionId = () => itemVersions.find((x) => x.v === itemVersionShown)?.id || null;
  // a version the server kept (a plan job's draftId, a save's), the one shown from now on; none when it was not kept
  function addItemVersion(kind, id, request, plan) {
    if (typeof id !== "string" || !id) return;
    const v = itemVersions.length ? itemVersions[itemVersions.length - 1].v + 1 : 1;
    itemVersions.push({ v, id, kind, request: request || "", created: Date.now() / 1000, plan: planClone(plan),
      catalogVersion: manifest?.catalog?.name ?? null });
    itemVersionShown = v;
    renderItemVersions();
  }
  // the catalog version a version was made in when that is not the one in use, else ""
  const itemOtherCatalog = (x) => x.catalogVersion && manifest?.catalog?.name && x.catalogVersion !== manifest.catalog.name
    ? x.catalogVersion : "";
  const itemHhmm = (seconds) => {
    const d = new Date(seconds * 1000);
    return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  };
  // 「저장된 움직임」 first, then the versions newest first: 「v2 · 14:05 · 연출안 · <request>」 (the request escaped)
  function renderItemVersions() {
    const row = (v, title, text) => `<li class="${v === itemVersionShown ? "selected" : ""}" data-v="${v}" tabindex="0" ` +
      `title="${title}">${text}</li>`;
    $("itemedit-history").innerHTML = [row(0, "지금 저장된 움직임을 카드로 엽니다", "<b>저장된 움직임</b>"),
      ...[...itemVersions].reverse().map((x) => row(x.v, "이 버전의 연출안을 카드로 엽니다",
        `v${x.v} · ${itemHhmm(x.created)} · ${x.kind === "save" ? "저장" : "연출안"}${x.request ? ` · ${esc(x.request)}` : ""}` +
        `${itemOtherCatalog(x) ? ` · ${esc(itemOtherCatalog(x))}에서 만든 버전` : ""}`))].join("");
  }
  // a version pressed: its plan as the card (a plan's as the AI gave it, with its request), 0 the saved settings'; asked
  // first when the card was changed since it came
  function showItemVersion(v) {
    if (!itemsInfo || v === itemVersionShown) return false;
    const x = itemVersions.find((y) => y.v === v);
    if (v !== 0 && !x) return false;
    if (itemsChangedSince() && !confirm(`${itemsInfo.item}의 저장하지 않은 연출안을 버릴까요?`)) return false;
    itemsCard = v === 0 ? newCard(itemsInfo.plan, { saved: true })
      : newCard(x.plan, { fromAi: x.kind === "plan" || !!x.request, request: x.request });
    itemVersionShown = v;
    itemsFocus = null;
    renderItemVersions();
    itemsEdited();
    if (x && itemOtherCatalog(x)) toast(`${itemOtherCatalog(x)}에서 만든 버전입니다. 지금 카탈로그의 그림과 다를 수 있습니다`);
    return true;
  }
  $("itemedit-history").onclick = (e) => {
    const li = e.target?.closest?.("[data-v]");
    if (li) showItemVersion(Number(li.dataset.v));
  };
  $("itemedit-history").onkeydown = (e) => {
    const li = e.target?.closest?.("[data-v]");
    if (!li || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    showItemVersion(Number(li.dataset.v));
  };

  // an item's work opened from the history tab: its versions asked again (all at once), those read put in 이력 as v1…vN
  // in make order (one no longer kept left out, and said as the history tab says a draft), the editor opened on the
  // item, and the version pressed (its place among those listed; else the newest) shown
  async function openItemWork(work, v = null) {
    const ids = work.drafts.map((d) => d.id);
    const got = await Promise.allSettled(ids.map((id) => fetchJson(`api/item-drafts/${encodeURIComponent(id)}`)));
    if (mode !== "history") return false;  // (another tab opened meanwhile)
    const read = [], missed = [];
    got.forEach((r, k) => {
      if (r.status === "fulfilled" && r.value?.id === ids[k] && r.value.plan) read.push({ listed: k + 1, version: r.value });
      else missed.push(work.drafts[k]);
    });
    if (!read.length) {
      toast(`이 작업의 버전을 읽지 못했습니다${got[0]?.reason?.message ? `: ${got[0].reason.message}` : ""}`);
      return false;
    }
    if (missed.length) toast(`${missed.map(historyMissed).join(", ")}은 더 읽을 수 없어 뺐습니다`);
    await openItemEditor(read[0].version.item);
    itemVersions = read.map(({ version: x }, k) => ({ v: k + 1, id: x.id, kind: x.kind === "save" ? "save" : "plan",
      request: typeof x.request === "string" ? x.request : "", created: Number(x.created) || 0, plan: x.plan,
      catalogVersion: typeof x.catalogVersion === "string" ? x.catalogVersion : null }));
    const picked = v === null ? -1 : read.findIndex((r) => r.listed === v);
    showItemVersion(picked < 0 ? itemVersions.length : picked + 1);
    return true;
  }

  // ---- the exports: the preview's Lottie as it is shown (the item alone cut to its area, or on the avatar)
  function renderItemExports() {
    const off = !itemsLottie || !!itemsExporting;
    $("btn-itemedit-export").disabled = $("btn-itemedit-gif").disabled = off;
    $("btn-itemedit-export").textContent = itemsExporting === "lottie" ? "내보내는 중…" : "Lottie 내보내기";
    $("btn-itemedit-gif").textContent = itemsExporting === "gif" ? "GIF 만드는 중…" : "GIF로 내보내기";
  }
  async function exportItem(kind) {
    if (!itemsInfo || !itemsLottie || itemsExporting) return false;
    itemsExporting = kind;
    renderItemExports();
    const body = { motion: `${itemsInfo.item}_item`, lottie: itemsLottie };
    try {
      const saved = await fetchJson(kind === "gif" ? "api/motion-create/export-gif" : "api/export/lottie", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      noteSaved(kind === "gif" ? "GIF를 저장했습니다" : "Lottie를 저장했습니다", saved.path);
      return true;
    } catch (e) {
      toast("내보내지 못했습니다: " + e.message);
      return false;
    } finally {
      itemsExporting = "";
      renderItemExports();
    }
  }
  $("btn-itemedit-export").onclick = () => exportItem("lottie");
  $("btn-itemedit-gif").onclick = () => exportItem("gif");

  // the preview and its player moved into the editor's left column, and back (as createPlaceStage does for the maker)
  function itemEditPlaceStage(inEditor) {
    const holder = $("frame").parentElement, player = $("player");
    if (!holder) return;
    if (inEditor) { if (holder.parentElement !== $("itemedit-stage")) $("itemedit-views").after(holder, player); }
    else if (holder.parentElement === $("itemedit-stage")) $("current").after(holder, player);
  }
