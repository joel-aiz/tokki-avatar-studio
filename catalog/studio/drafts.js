// Avatar Studio (시안: a designer's top or bottom uploaded as SVG, looked at in every pose before the admin has it).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 시안 (아이템's 상의 · 하의, and mode "draft")
  // 「+ SVG 올리기」 and the drafts come first in the 상의 · 하의 lists (avatar.js renderGrid). One pressed opens here: the
  // 리깅 테스트 page with it in (GET rig_test/index.html?draft=), its poses or its motions. The server makes it parts v2
  // and checks it as a job (pipeline/outfit_drafts.py); its state is asked every DRAFT_POLL ms meanwhile. Names and the
  // server's words are escaped. The app has the catalog's outfits here (their poses, memos,
  // 의상 조정 and 조각 수정) but no upload: the check needs Node and Chrome
  const UPLOADS_ON = SERVER && !window.AVATAR_APP;
  const DRAFT_POLL = 2000;
  const DRAFT_SLOTS = { top: "상의", bottom: "하의", shoes: "신발", socks: "양말" };
  const DRAFT_FEET = ["shoes", "socks"];  // drawn from the front: taken as they are, no pieces to mend
  const DRAFT_NEAR = { top: "52 122 96 96", bottom: "58 166 84 84", shoes: "72 194 56 56", socks: "72 194 56 56" };  // where each is on the canvas
  const POSE_SLOTS = { ...DRAFT_SLOTS, setup: "셋업", spitem: "스페셜" };  // the catalog's outfits looked at in every pose as a 시안 is
  let drafts = [];
  let itemMemos = {};         // {"top/top001": how many memos}, the catalog's outfits
  let draftOpen = null;       // the draft shown: {key, v, view: "poses" | "moves", shown: what the frame was loaded for}
  let draftUpload = null;     // what the file picked is for: {slot} (a new draft) or {key} (its next version)
  let draftToken = 0;

  function readDrafts() {
    if (!SERVER) return;
    const get = (path, was) => fetch(path).then((r) => (r.ok ? r.json() : was));
    Promise.all([UPLOADS_ON ? get("api/outfit-drafts", drafts) : drafts, get("api/outfit-drafts/items", itemMemos)]).then((got) => {
      if (JSON.stringify(got) === JSON.stringify([drafts, itemMemos])) return;
      [drafts, itemMemos] = got; if (mode === "edit") renderEdit();  // (the tab open by now)
    }).catch(() => {});
  }
  function draftCells(slot) {
    if (!UPLOADS_ON || !DRAFT_SLOTS[slot]) return [];
    const cell = (cls, inner, title, onclick) => {
      const c = document.createElement("button");
      c.type = "button"; c.className = `cell ${cls}`; c.innerHTML = inner; c.title = title; c.onclick = onclick;
      return c;
    };
    return [cell("upload", `<div class="none">+</div><div class="name">SVG 올리기</div>`,
                 `${DRAFT_FEET.includes(slot) ? "정면으로, 두 발을 떨어뜨려" : "「기본 대기」 자세로"} 그린 ${DRAFT_SLOTS[slot]} SVG(200 × 280)를 올리면 모든 포즈에서 보여 줍니다`, () => pickDraft({ slot })),
      ...drafts.filter((d) => d.slot === slot).map((d) => {
        const done = d.adopted ? "반영함" : d.match.length ? "반영할 수 있음" : d.confirmed ? "반영 대기" : "";
        const state = done || { making: "점검 중", failed: "실패", stopped: "점검 전" }[d.state];
        // (the drawing cut to where a top or a bottom is, as the catalog's thumbnails are)
        const near = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${DRAFT_NEAR[slot]}">${d.svg.replace(/^[^]*?(?=<svg)/, "")}</svg>`;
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

  function openDraft(key, v = null, view = draftOpen?.view || "poses") {
    draftOpen = { key, v, view, shown: "" };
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
    $("draft-about").textContent = d.catalog ? `카탈로그의 ${POSE_SLOTS[d.slot]}` : `${DRAFT_SLOTS[d.slot]} 시안 · v${d.v} · ${d.created}${d.fixed ? ` · 고친 조각 ${d.fixed}개` : ""}`;
    $("btn-draft-memos").hidden = !d.memos;
    $("btn-draft-memos").textContent = `메모 ${d.memos}개 내보내기`;
    $("btn-draft-memos").href = `api/outfit-drafts/memos?key=${open.key}`;
    // 확정: nothing left to look at. Then only its SVG to take, and 반영 once the catalog has the same drawing
    const locked = !!d.confirmed;
    ["btn-draft-upload", "btn-draft-confirm"].forEach((id) => { $(id).hidden = locked || d.catalog; });
    $("btn-draft-trash").hidden = d.catalog || (locked && !d.adopted);
    $("btn-draft-trash").disabled = d.state === "making";
    $("btn-draft-confirm").disabled = d.state !== "ready" || d.count > 0;
    $("btn-draft-confirm").title = d.state !== "ready" ? "점검이 끝난 뒤에 확정할 수 있습니다" : d.count ? `볼 곳 ${d.count}개를 고치거나 괜찮다고 표시하면 확정할 수 있습니다` : "이 버전을 최종으로 정합니다";
    $("draft-done").hidden = !locked;
    if (locked) {
      const item = d.match[0];
      $("draft-done").querySelector(".need-text").textContent = d.adopted ? `v${d.confirmed}을(를) 카탈로그의 ${d.adopted.split("/")[1]}에 반영했습니다. 개발자가 점검하고 엔진 데이터로 내보내면 끝납니다.`
        : item ? `v${d.confirmed}을(를) 확정했습니다. 지금 카탈로그의 ${item}이(가) 이 시안과 같은 그림입니다.`
        : `v${d.confirmed}을(를) 확정했습니다. SVG를 내려받아 어드민에 올리고, 그 카탈로그를 불러오면 여기서 반영할 수 있습니다.`;
      $("btn-draft-svg").hidden = d.v !== d.confirmed;
      $("btn-draft-svg").href = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(d.svg)}`;
      $("btn-draft-svg").download = `${d.name}.svg`;
      $("btn-draft-adopt").hidden = !item; $("btn-draft-adopt").textContent = `${item}에 반영`;
      $("btn-draft-unlock").hidden = !!d.adopted;
    }
    const says = { making: d.converted ? "모든 포즈에서 이상한 곳을 찾는 중입니다. 1분쯤 걸립니다." : "움직이는 조각으로 바꾸는 중입니다.",
                   failed: d.error, stopped: "점검이 중간에 멈췄습니다." }[d.state];
    $("draft-state").hidden = !says;
    $("draft-state").querySelector(".need-text").textContent = says || "";
    $("btn-draft-again").hidden = d.state === "making";
    $("draft-view").replaceChildren(...[["poses", "포즈별 보기"], ["moves", [...DRAFT_FEET, "spitem"].includes(d.slot) ? "움직여 보기" : "움직여 보기 · 고치기"]].map(([k, text]) =>
      button(text, k === open.view, () => { open.view = k; open.fix = null; showDraft(); })));
    $("draft-versions").hidden = d.versions.length < 2;
    $("draft-versions").replaceChildren(...d.versions.map((v) => button(`v${v}`, v === d.v, () => { open.v = v; showDraft(); })));
    // (the frame anew when what it shows changed: another version or view, its pieces made, its check done)
    const frame = $("draft-frame"), shown = d.converted && d.state !== "failed" ? [d.v, d.confirmed, open.view, open.view === "poses" ? d.state : JSON.stringify(open.fix || "")].join() : "";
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
  // (what: a POST of the draft's; the page shown anew after it)
  const draftPost = async (path, body, failed) => {
    try {
      const got = await fetchJson(`api/outfit-drafts/${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: draftOpen.key, ...body }) });
      showDraft();
      return got;
    } catch (e) { toast(`${failed}: ${e.message}`); return null; }
  };
  $("btn-draft-confirm").onclick = async () => {
    if (await askYes("이 버전을 확정할까요?", `v${draftOpen.v}을(를) 최종으로 정합니다. 확정하면 고칠 수 없고, 「확정 풀기」를 누르면 다시 고칠 수 있습니다.`, { ok: "확정" }))
      draftPost("confirm", { v: draftOpen.v, on: true }, "확정하지 못했습니다");
  };
  $("btn-draft-unlock").onclick = () => draftPost("confirm", { v: draftOpen.v, on: false }, "확정을 풀지 못했습니다");
  $("btn-draft-adopt").onclick = async () => {
    if (!(await askYes(`${$("btn-draft-adopt").textContent}할까요?`, "시안의 조각과 고친 내용을 카탈로그 옷의 v2 조각으로 옮깁니다. 저장소의 파일이 바뀌고, 반영한 뒤에는 확정을 풀 수 없습니다.", { ok: "반영" }))) return;
    $("btn-draft-adopt").disabled = true;
    const got = await draftPost("adopt", {}, "반영하지 못했습니다");
    $("btn-draft-adopt").disabled = false;
    if (got) toast(`${got.item.split("/")[1]}에 반영했습니다`);
  };
  $("btn-draft-trash").onclick = async () => {
    if (!(await askYes("이 시안을 지울까요?", "모든 버전이 목록에서 사라집니다. 파일은 outfit_drafts/.trash 폴더에 남습니다.", { ok: "지우기" }))) return;
    try {
      drafts = await fetchJson("api/outfit-drafts/trash", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: draftOpen.key }) });
      setMode("edit");
    } catch (e) { toast(`지우지 못했습니다: ${e.message}`); }
  };
