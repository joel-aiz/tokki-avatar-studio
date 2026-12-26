// Avatar Studio (시안: a designer's top or bottom uploaded as SVG, looked at in every pose before the admin has it).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 시안 (아이템's 상의 · 하의, and mode "draft")
  // 「+ SVG 올리기」 and the drafts come first in the 상의 · 하의 lists (avatar.js renderGrid). One pressed opens here: the
  // 리깅 테스트 page with it in (GET rig_test/index.html?draft=), its poses or its motions. The server makes it parts v2
  // and checks it as a job (pipeline/outfit_drafts.py); its state is asked every DRAFT_POLL ms meanwhile. Names and the
  // server's words are escaped. Not in the app: the check needs Node and Chrome
  const DRAFTS_ON = SERVER && !window.AVATAR_APP;
  const DRAFT_POLL = 2000;
  const DRAFT_SLOTS = { top: "상의", bottom: "하의" };
  let drafts = [];
  let draftOpen = null;       // the draft shown: {key, v, view: "poses" | "moves", shown: what the frame was loaded for}
  let draftUpload = null;     // what the file picked is for: {slot} (a new draft) or {key} (its next version)
  let draftToken = 0;

  function readDrafts(leaf) {
    if (!DRAFTS_ON) return;
    fetch("api/outfit-drafts").then((r) => (r.ok ? r.json() : drafts)).then((got) => {
      if (JSON.stringify(got) === JSON.stringify(drafts)) return;
      drafts = got; if (mode === "edit") renderGrid(leaf);
    }).catch(() => {});
  }
  function draftCells(slot) {
    if (!DRAFTS_ON || !DRAFT_SLOTS[slot]) return [];
    const cell = (cls, inner, title, onclick) => {
      const c = document.createElement("button");
      c.type = "button"; c.className = `cell ${cls}`; c.innerHTML = inner; c.title = title; c.onclick = onclick;
      return c;
    };
    return [cell("upload", `<div class="none">+</div><div class="name">SVG 올리기</div>`,
                 `「기본 대기」 자세로 그린 ${DRAFT_SLOTS[slot]} SVG(200 × 280)를 올리면 모든 포즈에서 보여 줍니다`, () => pickDraft({ slot })),
      ...drafts.filter((d) => d.slot === slot).map((d) => {
        const state = { making: "점검 중", failed: "실패", stopped: "점검 전" }[d.state];
        // (the drawing cut to where a top or a bottom is, as the catalog's thumbnails are)
        const near = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${slot === "top" ? "52 122 96 96" : "58 166 84 84"}">${d.svg.replace(/^[^]*?(?=<svg)/, "")}</svg>`;
        return cell("", `<img class="thumb" src="data:image/svg+xml;charset=utf-8,${encodeURIComponent(near)}" alt=""><div class="name">${esc(d.name)}</div>` +
          `<span class="badge draft">시안</span>` + (state ? `<span class="badge draft">${state}</span>` : d.count ? `<span class="badge look">볼 곳 ${d.count}</span>` : "") +
          (d.memos ? `<span class="badge draft">메모 ${d.memos}</span>` : ""),
          `${d.name} v${d.v}`, () => openDraft(d.key));
      })];
  }

  // a file picked, then sent: a new draft is named first (its file's name to start with)
  function pickDraft(what) { draftUpload = what; $("draft-file").value = ""; $("draft-file").click(); }
  $("draft-file").onchange = async () => {
    const file = $("draft-file").files[0], what = draftUpload;
    if (!file || !what) return;
    try {
      const svg = await file.text();
      if (what.slot) {
        const name = await askText(`${DRAFT_SLOTS[what.slot]} 시안의 이름`, file.name.replace(/\.svg$/i, "").normalize("NFC"), { maxLength: 40 });
        if (name === null) return;
        what.name = name;
      }
      const job = await fetchJson("api/outfit-drafts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...what, svg }) });
      openDraft(job.key, job.v);
    } catch (e) { toast(`올리지 못했습니다: ${e.message}`); }
  };

  function openDraft(key, v = null) {
    draftOpen = { key, v, view: draftOpen?.view || "poses", shown: "" };
    setMode("draft");
    $("draft-title").textContent = ""; $("draft-about").textContent = "불러오는 중…";
    $("draft-frame").hidden = true; $("draft-state").hidden = true;
    showDraft();
  }
  async function showDraft() {
    const token = ++draftToken, open = draftOpen;
    let d;
    try { d = await fetchJson(`api/outfit-drafts/${open.key}${open.v ? `?v=${open.v}` : ""}`); }
    catch (e) { if (token === draftToken) $("draft-about").textContent = `불러오지 못했습니다: ${e.message}`; return; }
    if (token !== draftToken || mode !== "draft") return;
    open.v = d.v;
    $("draft-title").textContent = d.name;
    open.fixed = d.fixed;
    $("draft-about").textContent = `${DRAFT_SLOTS[d.slot]} 시안 · v${d.v} · ${d.created}${d.fixed ? ` · 고친 조각 ${d.fixed}개` : ""}`;
    $("btn-draft-memos").hidden = !d.memos;
    $("btn-draft-memos").textContent = `메모 ${d.memos}개 내보내기`;
    $("btn-draft-memos").href = `api/outfit-drafts/memos?key=${open.key}`;
    $("btn-draft-trash").disabled = d.state === "making";
    const says = { making: d.converted ? "모든 포즈에서 이상한 곳을 찾는 중입니다. 1분쯤 걸립니다." : "움직이는 조각으로 바꾸는 중입니다.",
                   failed: d.error, stopped: "점검이 중간에 멈췄습니다." }[d.state];
    $("draft-state").hidden = !says;
    $("draft-state").querySelector(".need-text").textContent = says || "";
    $("btn-draft-again").hidden = d.state === "making";
    $("draft-view").replaceChildren(...[["poses", "포즈별 보기"], ["moves", "움직여 보기 · 고치기"]].map(([k, text]) =>
      button(text, k === open.view, () => { open.view = k; open.fix = null; showDraft(); })));
    $("draft-versions").hidden = d.versions.length < 2;
    $("draft-versions").replaceChildren(...d.versions.map((v) => button(`v${v}`, v === d.v, () => { open.v = v; showDraft(); })));
    // (the frame anew when what it shows changed: another version or view, its pieces made, its check done)
    const frame = $("draft-frame"), shown = d.converted && d.state !== "failed" ? [d.v, open.view, open.view === "poses" ? d.state : JSON.stringify(open.fix || "")].join() : "";
    frame.hidden = !shown;
    if (shown && shown !== open.shown) {
      frame.classList.toggle("rigtest-frame", open.view === "moves");
      frame.style.height = "";
      frame.src = `rig_test/index.html?draft=${open.key}&v=${d.v}${open.view === "poses" ? "&view=draft" : open.fix ? `&fix=${encodeURIComponent(JSON.stringify(open.fix))}` : ""}&at=${Date.now()}`;
    }
    open.shown = shown;
    if (d.state === "making") setTimeout(() => { if (token === draftToken && mode === "draft") showDraft(); }, DRAFT_POLL);
  }
  window.addEventListener("message", (e) => {
    if (e.origin !== location.origin || e.source !== $("draft-frame").contentWindow || !draftOpen) return;
    if (e.data?.type === "draft:fix") { Object.assign(draftOpen, { view: "moves", fix: e.data.fix }); showDraft(); }
    else if (e.data?.type === "joint-lab:height" && e.data.height > 0 && draftOpen.view === "poses") $("draft-frame").style.height = `${Math.ceil(e.data.height)}px`;
    else if (e.data?.type === "draft:noted" && mode === "draft") showDraft();
  });
  $("btn-draft-back").onclick = () => setMode("edit");
  $("btn-draft-upload").onclick = async () => {
    if (draftOpen.fixed && !(await askYes("SVG를 다시 올릴까요?", `v${draftOpen.v}에서 고친 조각 ${draftOpen.fixed}개는 새 버전으로 옮겨지지 않습니다.\nv${draftOpen.v}은(는) 그대로 남습니다.`, { ok: "SVG 고르기" }))) return;
    pickDraft({ key: draftOpen.key });
  };
  $("btn-draft-again").onclick = async () => {
    try {
      await fetchJson("api/outfit-drafts/again", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: draftOpen.key, v: draftOpen.v }) });
      showDraft();
    } catch (e) { toast(`다시 점검하지 못했습니다: ${e.message}`); }
  };
  $("btn-draft-trash").onclick = async () => {
    if (!(await askYes("이 시안을 지울까요?", "모든 버전이 목록에서 사라집니다. 파일은 outfit_drafts/.trash 폴더에 남습니다.", { ok: "지우기" }))) return;
    try {
      drafts = await fetchJson("api/outfit-drafts/trash", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: draftOpen.key }) });
      setMode("edit");
    } catch (e) { toast(`지우지 못했습니다: ${e.message}`); }
  };
