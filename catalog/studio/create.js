// Avatar Studio (모션 만들기: the '+' card's maker, and the studio's own motions kept as files).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- the maker (mode "create", the 모션 tab's)
  // On the left a base (or none: from scratch), the request and up to 3 reference images (picked or dropped on the
  // column); 만들기 asks the AI for the motion
  // (POST api/motion-create, a job of its own on the server: the other tabs go on meanwhile; one at a time, 409
  // while one is going). In the middle the draft played on the avatar of 편집 (POST api/motion-create/preview), with
  // the player of the 모션 tab moved in. On the right the drafts made here, v1, v2…: what the studio fixed, what it
  // warns of, what the AI used and said; the one shown is saved as a motion of this studio (POST api/user-motions).
  // The drafts are this page's: a reload starts again (the server keeps the 50 newest drafts' files).
  // A make takes a way (방식: reuse the marks that are, or new graphics in their style) and may go on from a draft
  // (이어서 고치기: the server gives the AI that draft's edit layer and graphics); the graphics of the draft shown are
  // in 「새 그림」, each drawn large from the svg the studio rewrote (never from the AI's words).
  const createDrafts = [];  // {v, draftId, request, base, style, from (a draftId), images (how many), edit, fixes, warnings, usage,
                            //  note, mode, graphics: [{name, anchor, svg}], savedAs}
  let createShown = 0;      // the draft in the preview (its v), 0: none
  let createContinuing = null;  // the draft the next make goes on from: {v, draftId, base, prevBase (the base box before)}
  let createGoneBase = null;    // the option that shows the base of that draft when it is no longer in the list
  let createJob = null;     // the make job going, as api/jobs/<id> gives it
  let createJobStart = 0;
  let createFailure = null; // {message, usage} of the last make that failed
  let createImages = [];    // the reference images attached (IMAGES_MAX): {mediaType, data (base64), name, url}
  let createPreviewToken = 0;
  const createPreviews = new Map();  // draftId + the avatar -> the preview's answer
  const USER_NAME = /^u_[a-z0-9_]{1,40}$/;  // (user_motions.is_user_name)
  const isUserMotion = (name) => name.startsWith("u_");
  const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"], IMAGE_MAX = 5 * 1024 * 1024;  // (motion_ai)
  const IMAGES_MAX = 3;  // (motion_ai.IMAGES_MAX)
  // (Maps: a name the server sent is looked up, never read as a property)
  const CREATE_STYLES = new Map([  // (motion_ai.STYLES) -> the menu's words, and the short one on a draft's row
    ["reuse", { label: "기존 스타일 활용 우선", tag: "활용 우선" }],
    ["new", { label: "스타일을 따른 채 새로 추가", tag: "새로 추가" }]]);
  const ANCHOR_NAMES = new Map([  // (motion_graphics: where a graphic hangs on the face)
    ["spot", "기호 자리"], ["forehead", "이마"], ["top", "머리 위"], ["cheek_L", "왼쪽 볼"], ["cheek_R", "오른쪽 볼"]]);

  // the body of POST api/motion-create. Going on from a draft sends it as fromDraft with that draft's own base (the
  // server reads the base from the draft all the same, so the box cannot say another); the reference images go along
  function createBody({ request, style, base, images, continuing }) {
    const body = { request, style: style || "reuse", base: (continuing ? continuing.base : base) || null };
    if (continuing) body.fromDraft = continuing.draftId;
    if (images?.length) body.images = images.map((im) => ({ mediaType: im.mediaType, data: im.data }));
    return body;
  }
  // the chip above the request: "v3을 이어서 고치는 중" (을 or 를 by how the number is read: 일·삼·육·칠·팔·영 end in a consonant)
  const continueText = (v) => `v${v}${"013678".includes(String(v).slice(-1)) ? "을" : "를"} 이어서 고치는 중`;
  // one card of 「새 그림」. The svg is only ever the src of an <img> (a data URL, so it draws and runs nothing); the
  // name and the anchor are words the AI chose, escaped
  function graphicHtml(g) {
    const src = typeof g.svg === "string" ? "data:image/svg+xml;charset=utf-8," + encodeURIComponent(g.svg) : "";
    return `<figure class="create-graphic">${src ? `<img src="${src}" alt="${esc(g.name)}">` : ""}` +
      `<figcaption><b>${esc(g.name)}</b><span>${esc(ANCHOR_NAMES.get(g.anchor) || g.anchor)}</span></figcaption></figure>`;
  }
  // the way and the draft gone on from, as the small tags on a draft's row ("활용 우선", "v1에서")
  function draftTags(d) {
    const tags = [], way = CREATE_STYLES.get(d.style);
    if (way) tags.push([way.tag, `방식: ${way.label}`]);
    const from = d.from && createDrafts.find((x) => x.draftId === d.from);
    if (from) tags.push([`v${from.v}에서`, `v${from.v}에서 이어서 고친 시안`]);
    return tags.map(([text, title]) => `<span class="create-tag" title="${esc(title)}">${esc(text)}</span>`).join("");
  }

  function openCreate() { setMode("create"); }
  $("btn-create-back").onclick = () => setMode("motion");
  $("btn-create-settings").onclick = () => openSettings();

  // the avatar's preview (#frame) and the player under it move into the maker's middle column while it is open
  function createPlaceStage(inCreate) {
    const holder = $("frame").parentElement, player = $("player");
    if (inCreate) { if (holder.parentElement !== $("create-stage")) $("create-stage").prepend(holder, player); }
    else if (holder.parentElement === $("create-stage")) $("current").after(holder, player);
  }

  async function renderCreate() {
    $("create-offline").hidden = SERVER;
    $("create-main").hidden = !SERVER;
    if (!SERVER) return;
    if (!manifest) {
      try { await refreshManifest(); }
      catch (e) { createStatus("서버에서 모션 목록을 받지 못했습니다: " + e.message); return; }
    }
    $("create-avatar").textContent = `미리보기: ${avatarLabel()} (편집 탭의 아바타)`;
    renderCreateBase();
    renderCreateContinuing();
    renderCreateImage();
    renderCreateForm();
    renderCreateHistory();
    showCreateDraft();
    if (!aiSettings) loadAiSettings().then(renderCreateSend).catch(() => renderCreateSend());
    else renderCreateSend();
  }

  // 베이스: none (from scratch), or a motion of the list, by kind
  function renderCreateBase() {
    const sel = $("create-base"), was = sel.value;
    const names = Object.keys(manifest?.motions || {});
    const group = (kind) => {
      const g = document.createElement("optgroup");
      g.label = kind || "기타";
      g.append(...names.filter((n) => motionKind(n) === kind).map((n) => new Option(`${motionLabel(n)} (${n})`, n)));
      return g;
    };
    const kinds = [...new Set(names.map(motionKind))];
    sel.replaceChildren(new Option("선택 안 함 (처음부터)", ""), ...kinds.map(group));
    sel.value = names.includes(was) ? was : "";
  }

  // 이어서 고치기: the chip above the request, and the base box fixed to the draft's base (shown, not to be changed)
  function renderCreateContinuing() {
    const c = createContinuing, sel = $("create-base");
    $("create-continue").hidden = !c;
    $("create-continue-text").textContent = c ? continueText(c.v) : "";
    createGoneBase?.remove();
    createGoneBase = null;
    sel.disabled = !!c;
    if (c) setCreateBase(c.base);
  }
  // the base box set to a draft's base. One that is no motion of the list now shows its name (a temporary option, gone at
  // the next renderCreateContinuing), not a blank box; the make says it is gone
  function setCreateBase(base) {
    const sel = $("create-base");
    sel.value = base || "";
    if (base && sel.value !== base) {
      createGoneBase = new Option(`${base} (모션 목록에 없음)`, base);
      sel.append(createGoneBase);
      sel.value = base;
    }
  }
  function continueDraft(v) {
    const d = createDrafts.find((x) => x.v === v);
    if (!d) return;
    // (from one draft to another: the box goes back to what the designer chose, not to a draft's base)
    createContinuing = { v: d.v, draftId: d.draftId, base: d.base || null,
                         prevBase: createContinuing ? createContinuing.prevBase : $("create-base").value };
    renderCreateContinuing();
    $("create-request").focus();
  }
  // ✕, or the make taken by the server: the base box is the designer's again, with what they had chosen (restore: false when
  // the caller sets the boxes itself)
  function clearContinuing(restore = true) {
    const c = createContinuing, sel = $("create-base");
    createContinuing = null;
    renderCreateContinuing();
    if (c && restore) {
      sel.value = c.prevBase;
      if (sel.value !== c.prevBase) sel.value = "";  // (a motion that is gone since: none)
    }
  }
  $("btn-create-continue-cancel").onclick = () => clearContinuing();

  // where the request goes, by the connection set in 설정; and why 만들기 cannot go, if it cannot
  function renderCreateSend() {
    const s = aiSettings;
    $("create-send-text").textContent = !s ? "AI 연결 설정을 읽지 못했습니다."
      : s.mode === "api" ? "요청 글과 이미지는 Anthropic으로 보내집니다."
      : s.mode === "claude-code" ? "요청 글과 이미지는 이 맥의 Claude Code로 보내집니다(내 구독으로 돕니다)."
      : "시험용 가짜 연결입니다. 요청 글과 이미지는 밖으로 보내지지 않습니다.";
    renderCreateForm();
  }
  function createBlocked() {
    const s = aiSettings;
    if (!s) return "";  // (not known: the server says why, if it cannot)
    if (s.mode === "api" && !s.keySet) return "API 키가 없습니다. 「연결 설정」에서 넣어 주세요";
    if (s.mode === "claude-code" && !s.claudeFound) return "이 맥에서 claude(Claude Code)를 찾지 못했습니다. 「연결 설정」에서 API 키로 바꿔 주세요";
    return "";
  }
  // (a reference image goes to the AI in both connections: Claude Code takes it as a stream-json message,
  // motion_ai._ask_claude_code; so ＋ 이미지 is never turned off by the connection)
  function renderCreateForm() {
    const busy = !!createJob, blocked = createBlocked();
    const make = $("btn-create-make");
    make.disabled = busy || !!blocked;
    make.textContent = busy ? "만드는 중…" : "만들기";
    make.title = blocked || (busy ? "만드는 중입니다. 끝나면 다시 만들 수 있습니다" : "Claude에게 이 요청으로 모션을 만들어 달라고 합니다");
    renderCreateProgress();
  }

  function renderCreateImage() {
    const chip = $("create-image-chip"), full = createImages.length >= IMAGES_MAX;
    $("btn-create-image").disabled = full;
    $("btn-create-image").textContent = `＋ 이미지 (${createImages.length}/${IMAGES_MAX})`;
    $("create-drop").classList.toggle("full", full);
    $("create-drop-text").textContent = full ? `${IMAGES_MAX}장을 모두 붙였습니다` : "여기에 이미지를 끌어다 놓기";
    chip.innerHTML = createImages.map((im, i) =>
      `<span class="create-image-item" title="${esc(im.name)}"><img src="${esc(im.url)}" alt="">` +
      `<span>${esc(im.name)}</span><button type="button" data-i="${i}" aria-label="이미지 빼기" title="빼기">×</button></span>`).join("");
    chip.querySelectorAll("button[data-i]").forEach((b) => {
      b.onclick = () => { createImages.splice(Number(b.dataset.i), 1); renderCreateImage(); };
    });
  }
  // files picked or dropped: the images among them are attached in order up to IMAGES_MAX; what is left out says why
  async function addCreateImages(files) {
    const said = new Set();
    for (const file of files) {
      if (createImages.length >= IMAGES_MAX) { said.add(`이미지는 ${IMAGES_MAX}장까지 붙일 수 있습니다`); break; }
      if (!IMAGE_TYPES.includes(file.type)) { said.add("PNG·JPEG·WebP·GIF 이미지만 붙일 수 있습니다"); continue; }
      if (file.size > IMAGE_MAX) { said.add("이미지는 한 장에 5MB까지 붙일 수 있습니다"); continue; }
      try {
        const url = await new Promise((resolve, reject) => {
          const r = new FileReader();
          r.onload = () => resolve(String(r.result));
          r.onerror = () => reject(r.error);
          r.readAsDataURL(file);
        });
        if (createImages.length >= IMAGES_MAX) { said.add(`이미지는 ${IMAGES_MAX}장까지 붙일 수 있습니다`); break; }
        createImages.push({ mediaType: file.type, data: url.slice(url.indexOf(",") + 1), name: file.name, url });
      } catch { said.add("이미지를 읽지 못했습니다"); }
    }
    renderCreateImage();
    if (said.size) toast([...said].join(" · "));
  }
  $("btn-create-image").onclick = () => $("create-image-file").click();
  // the drop area beside the button picks files too (click, Enter or Space), till 3 are attached
  const pickFromDrop = () => { if (createImages.length < IMAGES_MAX) $("create-image-file").click(); };
  $("create-drop").onclick = pickFromDrop;
  $("create-drop").onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pickFromDrop(); } };
  $("create-image-file").onchange = (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    addCreateImages(files);
  };
  // drag and drop: files dropped on the request column are attached; anywhere else in the maker a dropped file is
  // only kept from opening in the tab (which would leave the page and its drafts)
  (() => {
    const zone = $("create-main").querySelector(".create-col"), panel = $("panel-create");
    const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
    let depth = 0;
    const lit = (on) => zone.classList.toggle("dropping", on);
    zone.addEventListener("dragenter", (e) => { if (hasFiles(e)) { depth++; lit(true); } });
    zone.addEventListener("dragleave", (e) => { if (hasFiles(e) && --depth <= 0) { depth = 0; lit(false); } });
    panel.addEventListener("dragover", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = zone.contains(e.target) ? "copy" : "none";
    });
    panel.addEventListener("drop", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0; lit(false);
      if (zone.contains(e.target) && !$("create-main").hidden) addCreateImages([...e.dataTransfer.files]);
    });
  })();

  // ---- 만들기: a job; its progress as the job bars show it (jobLine), the seconds it has taken after it
  function renderCreateProgress() {
    const box = $("create-progress"), job = createJob;
    box.classList.toggle("busy", !!job);
    if (job) {
      box.hidden = false;
      box.style.setProperty("--pct", (job.total ? Math.round((job.done / job.total) * 100) : 0) + "%");
      const secs = Math.round((performance.now() - createJobStart) / 1000);
      $("create-progress-text").textContent = `${jobLine(job)} · ${secs}초`;
      return;
    }
    box.hidden = !createFailure;
    $("create-progress-text").textContent = createFailure
      ? createFailure.message + (createFailure.usage ? ` · 쓴 양: ${usageText(createFailure.usage)}` : "") : "";
  }
  async function makeMotion() {
    if (createJob) return;
    const request = $("create-request").value.trim();
    if (!request) { toast("요청을 적어 주세요"); $("create-request").focus(); return; }
    const body = createBody({ request, style: $("create-style").value, base: $("create-base").value, images: createImages,
                              continuing: createContinuing });
    const asked = { request, base: body.base, style: body.style, from: body.fromDraft || null, images: createImages.length };
    $("btn-create-make").disabled = true;  // (till the server answers)
    const sent = createContinuing;  // (another 이어서 고치기 pressed while the POST is in flight is not this make's)
    let job, refused = null;
    try {
      job = await fetchJson("api/motion-create", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    } catch (e) { refused = e; }
    if (refused) {  // (nothing was made: the chip and the fixed base stay, 만들기 again goes on from the same draft)
      toast(refused.status === 409 ? refused.message : "만들기를 시작하지 못했습니다: " + refused.message);
      renderCreateForm();
      return;
    }
    if (createContinuing === sent) clearContinuing();  // (taken: the next make starts anew, from the draft chosen again)
    createJob = job;
    createJobStart = performance.now();
    createFailure = null;
    renderCreateForm();
    pollCreate(job.id, asked);
  }
  $("btn-create-make").onclick = makeMotion;

  // a poll that fails is asked again (the server goes on making, and has paid for, the motion): the make fails only
  // after CREATE_POLL_RETRIES more in a row
  const CREATE_POLL_RETRIES = 3;
  async function pollCreate(id, asked) {
    let job, failed = 0;
    for (;;) {
      try { job = await fetchJson(`api/jobs/${id}`); failed = 0; }
      catch (e) {
        if (++failed > CREATE_POLL_RETRIES) {
          job = { state: "failed", message: "진행 상태를 받지 못했습니다: " + e.message };
          break;
        }
        await new Promise((r) => setTimeout(r, 1000));
        continue;
      }
      createJob = job;
      if (mode === "create") renderCreateProgress();
      if (job.state === "done" || job.state === "failed") break;
      await new Promise((r) => setTimeout(r, 1000));
    }
    createJob = null;
    reportTiming("job create", performance.now() - createJobStart, { state: job.state });
    if (job.state === "done") {
      const d = { v: createDrafts.length + 1, ...asked, ...job.result, savedAs: null };
      createDrafts.push(d);
      createShown = d.v;
      if (mode !== "create") toast(`모션 만들기: 시안 v${d.v}가 나왔습니다`);
    } else {
      createFailure = { message: job.message || "실패", usage: job.usage || null };
      if (mode !== "create") toast(`모션 만들기 ${job.message || "실패"}`);
    }
    loadAiSettings().catch(() => {}).finally(() => { if (mode === "create") renderCreateSend(); });  // (today's spending)
    if (mode === "create") {
      renderCreateForm();
      renderCreateHistory();
      if (job.state === "done") showCreateDraft();
    }
  }

  // ---- 이력: the drafts made here, the newest first
  function usageText(u, how) {
    if (!u) return "";
    const n = (v) => Number(v || 0).toLocaleString();
    return `입력 ${n(u.inputTokens)} · 출력 ${n(u.outputTokens)} 토큰` +
      (u.costUsd != null ? ` · 약 $${Number(u.costUsd).toFixed(3)}` : "") +
      (how === "claude-code" ? " (Claude Code: 구독 사용량이라 금액은 참고용)" : "");
  }
  function renderCreateHistory() {
    const list = $("create-history");
    if (!createDrafts.length) {
      list.innerHTML = `<li class="empty">아직 만든 시안이 없습니다. 요청을 쓰고 「만들기」를 누르면 v1, v2…로 쌓입니다.</li>`;
    } else {
      list.innerHTML = [...createDrafts].reverse().map((d) => {
        const lines = (title, items, cls = "") => (items || []).length
          ? `<div class="create-sub ${cls}"><b>${title} ${items.length}</b><ul>${items.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>` : "";
        return `<li data-v="${d.v}" class="${d.v === createShown ? "selected" : ""}" tabindex="0">
          <div class="create-head"><b>v${d.v}</b><span>${d.base ? `베이스 ${esc(motionLabel(d.base))}` : "처음부터"}` +
          `${d.images ? ` · 이미지 ${d.images}장` : ""}</span>${draftTags(d)}${d.savedAs ? `<span class="saved">저장됨 ${esc(d.savedAs)}</span>` : ""}</div>
          <div class="create-req">${esc(d.request)}</div>
          ${d.note ? `<div class="create-note">${esc(d.note)}</div>` : ""}
          ${lines("고친 곳", d.fixes)}${lines("경고", d.warnings, "warns")}
          <div class="create-usage">${esc(usageText(d.usage, d.mode))}</div>
          <button type="button" class="create-go-on" data-continue="${d.v}" title="이 시안의 움직임과 새 그림을 AI에게 넘겨, 요청한 점만 고친 새 시안을 만듭니다">이어서 고치기</button></li>`;
      }).join("");
      list.querySelectorAll("li[data-v]").forEach((li) => {
        const pick = () => { createShown = Number(li.dataset.v); renderCreateHistory(); showCreateDraft(); };
        li.onclick = pick;
        // (the button inside is the one its own key presses are for)
        li.onkeydown = (e) => { if (e.target === li && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); pick(); } };
      });
      list.querySelectorAll("button[data-continue]").forEach((btn) => {
        btn.onclick = (e) => { e.stopPropagation(); continueDraft(Number(btn.dataset.continue)); };
      });
    }
    const shown = createDrafts.find((d) => d.v === createShown);
    $("btn-create-save").disabled = !shown;
    $("btn-create-save").textContent = shown ? `이 모션으로 저장 (v${shown.v})` : "이 모션으로 저장";
    $("btn-create-v1").disabled = createDrafts.length < 2 || createShown === 1;
  }
  // v1 again: shown, and its base, way and request back in the boxes (the later drafts stay in the list)
  $("btn-create-v1").onclick = () => {
    const d = createDrafts[0];
    if (!d) return;
    createShown = 1;
    clearContinuing(false);  // (the boxes are v1's now, not a draft's to go on from)
    $("create-request").value = d.request;
    setCreateBase(d.base);
    $("create-style").value = CREATE_STYLES.has(d.style) ? d.style : "reuse";
    renderCreateHistory();
    showCreateDraft();
  };

  // ---- the preview: the draft on the avatar of 편집, played by the 모션 tab's player
  function createStatus(text) { $("create-status").textContent = text || ""; }
  // 새 그림: the graphics of the draft shown, a card each; no card, no panel
  function renderCreateGraphics() {
    const d = createDrafts.find((x) => x.v === createShown);
    const graphics = Array.isArray(d?.graphics) ? d.graphics : [];  // (a draft kept before graphics has none)
    $("create-graphics").hidden = !graphics.length;
    $("create-graphic-list").innerHTML = graphics.map((g) => graphicHtml(g)).join("");
  }
  async function showCreateDraft() {
    const token = ++createPreviewToken, frame = $("frame");
    const d = createDrafts.find((x) => x.v === createShown);
    renderCreateGraphics();  // (the panel needs no preview: it shows even when the preview cannot be made)
    const still = () => {
      drawAvatar(frame, selection, { animate: false, emoji: false });
      $("scrub").max = "0"; playerLength(0); $("btn-play").textContent = "▶";
    };
    if (!d) { still(); createStatus("요청을 쓰고 「만들기」를 누르면 여기에서 재생됩니다."); return; }
    const face = selectedItemId("faceexpression", selection) || "";
    if (!FACE_PREFIXES.some((p) => face.startsWith(p))) {
      still();
      createStatus("이 아바타의 얼굴은 아직 모션을 지원하지 않습니다. 편집 탭에서 인상 1~4 얼굴로 바꿔 주세요.");
      return;
    }
    const sel = effectiveSelection(selection), key = `${d.draftId} ${JSON.stringify(sel)}`;
    let res = createPreviews.get(key);
    if (!res) {
      createStatus(`v${d.v} 미리보기를 만드는 중… (처음 쓰는 아이템은 준비하느라 더 걸립니다)`);
      try {
        res = await fetchJson("api/motion-create/preview", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ draftId: d.draftId, selection: sel }) });
      } catch (e) {
        // (the draft before is stopped: the history and the save button point at this one now)
        if (token === createPreviewToken && mode === "create") {
          still();
          createStatus(`v${d.v} 미리보기를 만들지 못했습니다: ` + e.message);
        }
        return;
      }
      createPreviews.set(key, res);
    }
    if (token !== createPreviewToken || mode !== "create") return;
    if (!res.lottie) { still(); createStatus("조각이 없는 아이템이 있어 재생하지 못했습니다."); return; }
    playCreateLottie(res.lottie);
    createStatus(`v${d.v} · ${(res.frames / res.lottie.fr).toFixed(1)}초` +
      (res.missing?.length ? ` · 빠진 아이템 ${res.missing.length}개` : "") +
      (res.made?.length ? ` · 아이템 ${res.made.length}개를 준비함` : ""));
  }
  function playCreateLottie(data) {  // as playRig: the player's play, bar, speed and loop work on frame._anims
    const frame = $("frame");
    destroyAvatar(frame);
    frame._active = 0; frame._sequence = false;
    frame.style.background = resolveAvatar(selection).background || "#fff";
    const holder = document.createElement("div");
    holder.className = "layer";
    frame.appendChild(holder);
    rigPaused = false;
    const anim = lottie.loadAnimation({ container: holder, renderer: "svg", loop: $("loop").checked, autoplay: true,
                                        animationData: data });
    anim.setSpeed(Number($("speed").value));
    frame._anims = [anim];
    $("scrub").max = String(data.op - 1);
    const show = () => { $("scrub").value = String(Math.floor(anim.currentFrame)); playerLength(data.op, data.fr); };
    anim.addEventListener("enterFrame", show);
    anim.addEventListener("complete", () => { rigPaused = true; $("btn-play").textContent = "▶"; });
    show();
    $("btn-play").textContent = "❚❚";
  }

  // ---- 이 모션으로 저장: a name (u_...), a label and a kind asked in the page
  function suggestName(d) {
    const words = (d.request.toLowerCase().match(/[a-z0-9]+/g) || []).slice(0, 3);
    const stem = words.length ? words.join("_") : `${(d.base || "new").replace(/^u_/, "")}_v${d.v}`;
    return ("u_" + stem.replace(/[^a-z0-9_]/g, "")).slice(0, 42);
  }
  async function askName(value) {
    for (;;) {
      const got = await askText("모션 이름 (u_로 시작, 영문 소문자·숫자·밑줄)", value);
      if (got === null) return null;
      value = got.trim();
      if (USER_NAME.test(value)) return value;
      toast("이름은 u_ 뒤에 영문 소문자·숫자·밑줄 1~40자로 적어 주세요");
    }
  }
  async function saveDraft() {
    const d = createDrafts.find((x) => x.v === createShown);
    if (!d) return;
    let name = await askName(d.savedAs || suggestName(d));
    if (name === null) return;
    const label = await askText("모션 목록에 보일 이름", d.label || d.request.replace(/\s+/g, " ").slice(0, 16));
    if (label === null) return;
    let kind = d.kind || (d.base && motionKind(d.base)) || "동작";
    for (;;) {
      const got = await askText("종류 (동작 또는 감정)", kind);
      if (got === null) return;
      kind = got.trim();
      if (kind === "동작" || kind === "감정") break;
      toast("종류는 「동작」이나 「감정」으로 적어 주세요");
    }
    let replace = false, saved;
    for (;;) {
      try {
        saved = await fetchJson("api/user-motions", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "save", draftId: d.draftId, name, label: label.trim() || name, kind,
                                 ...(replace ? { replace: true } : {}) }) });
        break;
      } catch (e) {
        if (e.status === 400 && /이미 있는 이름/.test(e.message) && !replace) {  // taken: over it, or another name
          if (confirm(`${name}: 이미 있는 이름입니다. 덮어쓸까요?\n취소하면 다른 이름을 적습니다.`)) { replace = true; continue; }
          name = await askName(name);
          if (name === null) return;
          continue;
        }
        toast("저장하지 못했습니다: " + e.message);
        return;
      }
    }
    Object.assign(d, { savedAs: saved.name, label: saved.label, kind: saved.kind });
    try { await refreshManifest(); } catch { /* the list shows it next time */ }
    if (mode === "create") { renderCreateBase(); renderCreateHistory(); }
    toast(`'${saved.label}'(${saved.name})을 저장했습니다. 모션 목록에서 생성하면 재생됩니다`);
  }
  $("btn-create-save").onclick = saveDraft;

  // ---------------------------------------------------------------- the studio's own motions (u_...) as files
  // 관리's 내보내기 on a card: the motion's file downloaded as <name>.json (the server's answer has no file name)
  async function exportUserMotion(name) {
    try {
      const data = await fetchJson(`api/user-motions/${encodeURIComponent(name)}/export`);
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url; a.download = `${name}.json`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(`${name}.json 을 내려받았습니다`);
    } catch (e) { toast("내보내지 못했습니다: " + e.message); }
  }
  // 관리's 삭제 on a card: the file and its rigged fragments (a delete job, shown as the jobs are when none is going)
  async function deleteUserMotion(name) {
    if (!confirm(`'${motionLabel(name)}'(${name}) 모션을 지울까요?\n모션 파일과 아이템마다 만든 조각이 함께 지워지고 되돌릴 수 없습니다. ` +
                 "남겨 두려면 먼저 「내보내기」를 하세요.")) return;
    let got;
    try {
      got = await fetchJson("api/user-motions", { method: "POST", headers: { "Content-Type": "application/json" },
                                                  body: JSON.stringify({ action: "delete", name }) });
    } catch (e) { toast("지우지 못했습니다: " + e.message); return; }
    rigChecked.delete(name);
    rigSequence = rigSequence.filter((n) => n !== name);
    if (rigMotion === name) rigMotion = "idle";
    try { await refreshManifest(); } catch { /* keep the old one */ }
    toast(`${name}을 지웠습니다` + (got.job ? " · 아이템 조각을 지우는 중" : ""));
    if (got.job && !jobBusy()) { rigJob = got.job; pollJob(got.job.id); }
    if (mode === "motion") renderMotion();
  }
  // 가져오기 (the filter row): a motion file exported from a studio, kept under its name (name_2… when taken)
  $("btn-import-motion").onclick = () => $("import-motion-file").click();
  $("import-motion-file").onchange = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    let data;
    try { data = JSON.parse(await file.text()); } catch { toast("모션 파일(JSON)을 읽지 못했습니다"); return; }
    try {
      const got = await fetchJson("api/user-motions", { method: "POST", headers: { "Content-Type": "application/json" },
                                                        body: JSON.stringify({ action: "import", data }) });
      try { await refreshManifest(); } catch { /* the list shows it next time */ }
      toast(`가져왔습니다: ${motionLabel(got.name)} (${got.name}). 생성하면 재생됩니다`);
      if (mode === "motion") renderMotion();
    } catch (err) { toast("가져오지 못했습니다: " + err.message); }
  };
