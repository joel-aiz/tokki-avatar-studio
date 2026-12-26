// Avatar Studio (히스토리: the drafts 모션 만들기 made, gathered by work, opened in the maker).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 히스토리 (mode "history", the 움직임 group's)
  // The drafts the server keeps (GET api/motion-drafts: the newest DRAFTS_KEPT), a row a work: a first draft and every
  // draft gone on from it (이어서 고치기, 되돌리기), the newest work first. A row says when its newest draft was made, the
  // base (or 처음부터), the first request, v1~vN, 「연출안」 when a draft of it was made from a plan and the name it was
  // saved as when one was; ▸ unfolds its versions (vK · HH:MM · request). A row (its newest version) or a version opens
  // the work in the maker: each draft asked again (GET api/motion-drafts/<id>: the result a make gave it), put in 이력
  // as v1…vN in place of what was there, the one picked shown and played, and the base, way and mark boxes set to it
  // (as 이력 and 이어서 고치기 read them; 이어서 고치기 itself is the designer's to press). Read anew each time the tab
  // opens. The drafts' words (requests, names) are the designer's and the AI's: escaped
  // the works as the server listed them, the makers' and the items' together, newest first:
  // [{kind: "motion" | "item", drafts: [{id, created, request, ...}]}] (an item's: api/item-drafts, item_editor's versions)
  let historyWorks = [];
  let historyKept = 0, historyItemKept = 0;  // how many drafts and item versions the server keeps
  const historyUnfolded = new Set();  // the works unfolded, by their first draft's id
  let historyToken = 0;           // the list asked last (an answer to an older ask is dropped)
  let historyOpening = false;     // a work is being opened

  const historyPad = (n) => String(n).padStart(2, "0");
  // a draft's time (seconds) in this Mac's time: {date: "YYYY-MM-DD", time: "HH:MM"}, "" each when it is none
  function historyWhen(seconds) {
    const d = new Date(Number(seconds) * 1000);
    if (!Number.isFinite(d.getTime())) return { date: "", time: "" };
    return { date: `${d.getFullYear()}-${historyPad(d.getMonth() + 1)}-${historyPad(d.getDate())}`,
             time: `${historyPad(d.getHours())}:${historyPad(d.getMinutes())}` };
  }
  // a draft left out of a work opened, as the toast says it: 「HH:MM 시안(요청 앞부분)」
  const HISTORY_MISSED_CHARS = 12;
  function historyMissed(d) {
    const request = typeof d.request === "string" ? d.request : "";
    const start = request.length > HISTORY_MISSED_CHARS ? request.slice(0, HISTORY_MISSED_CHARS) + "…" : request;
    return `${historyWhen(d.created).time} 시안${start ? `(${start})` : ""}`;
  }
  const HISTORY_EMPTY = "작업 기록이 없습니다. 모션 탭의 '+'에서 모션을 만들면 여기에 모입니다";
  const HISTORY_LOADING = "작업 기록을 읽는 중…";
  const HISTORY_FAILED = "작업 기록을 불러오지 못했습니다";
  // (a server started before the history tab has no list: 404. It is started again to have one)
  const HISTORY_RESTART = "스튜디오 서버가 이 기능보다 먼저 켜졌습니다. 스튜디오를 다시 켜 주세요(./studio.sh --open)";
  // one of the two lists that could not be read while the other is shown: said on the status line
  const HISTORY_MOTIONS_FAILED = "모션 작업 기록을 불러오지 못했습니다", HISTORY_ITEMS_FAILED = "아이템 작업 기록을 불러오지 못했습니다";
  const historyWhy = (what, e) => (e.status === 404 ? `${what}. ${HISTORY_RESTART}` : `${what}: ${e.message}`);
  // the list area always says something: reading, nothing there, or why it could not be read
  const historySay = (text) => { $("history-list").innerHTML = `<li class="history-work empty">${esc(text)}</li>`; };

  async function renderHistoryTab() {
    $("history-offline").hidden = SERVER;
    $("history-main").hidden = !SERVER;
    if (!SERVER) return;
    const token = ++historyToken;
    $("history-status").textContent = "";
    $("history-kept").textContent = "";
    historySay(HISTORY_LOADING);
    // the makers' drafts and the items' versions asked together: one that cannot be read leaves the other shown
    const [motions, items] = await Promise.allSettled([fetchJson("api/motion-drafts"), fetchJson("api/item-drafts")]);
    if (token !== historyToken) return;
    const worksOf = (got, kind) => (Array.isArray(got?.works) ? got.works : [])
      .filter((w) => Array.isArray(w?.drafts) && w.drafts.length && w.drafts.every((d) => typeof d?.id === "string"))
      .map((w) => ({ kind, drafts: w.drafts }));
    const mine = motions.status === "fulfilled" ? worksOf(motions.value, "motion") : [];
    const theirs = items.status === "fulfilled" ? worksOf(items.value, "item") : [];
    // (the motions' list failing with nothing else to show says why in the list, as it always did)
    if (motions.status === "rejected" && !theirs.length) {
      historySay(historyWhy(HISTORY_FAILED, motions.reason));
      return;
    }
    const newest = (w) => w.drafts[w.drafts.length - 1];
    historyWorks = [...mine, ...theirs].sort((a, b) => (Number(newest(b).created) || 0) - (Number(newest(a).created) || 0) ||
                                                       String(newest(b).id).localeCompare(String(newest(a).id)));
    historyKept = motions.status === "fulfilled" ? Number(motions.value?.kept) || 0 : 0;
    historyItemKept = items.status === "fulfilled" && theirs.length ? Number(items.value?.kept) || 0 : 0;
    $("history-status").textContent = motions.status === "rejected" ? historyWhy(HISTORY_MOTIONS_FAILED, motions.reason)
      : items.status === "rejected" ? historyWhy(HISTORY_ITEMS_FAILED, items.reason) : "";
    renderHistoryList();
  }

  function renderHistoryList() {
    const list = $("history-list");
    $("history-kept").textContent = [historyKept ? `최근 시안 ${historyKept}개까지 남습니다` : "",
                                     historyItemKept ? `아이템 버전 ${historyItemKept}개까지` : ""].filter(Boolean).join(" · ");
    if (!historyWorks.length) {
      historySay(HISTORY_EMPTY);
      return;
    }
    list.innerHTML = historyWorks.map((w, i) => {
      if (w.kind === "item") return historyItemRow(w, i);
      const drafts = w.drafts, first = drafts[0], last = drafts[drafts.length - 1];
      const when = historyWhen(last.created), open = historyUnfolded.has(first.id);
      const saved = [...drafts].reverse().find((d) => typeof d.savedAs === "string" && d.savedAs)?.savedAs;
      const base = first.base ? (typeof first.baseLabel === "string" && first.baseLabel ? first.baseLabel : first.base) : "처음부터";
      const versions = drafts.map((d, k) => `<li class="history-version" data-open="${i}" data-v="${k + 1}" tabindex="0" title="v${k + 1}을 만들기 화면에서 엽니다">` +
        `v${k + 1} · ${historyWhen(d.created).time} · ${esc(d.request || "")}</li>`).join("");
      return `<li class="history-work" data-work="${i}">
        <div class="history-row" data-open="${i}" tabindex="0" title="이 작업을 만들기 화면에서 엽니다(가장 최근 버전)">` +
        `<button type="button" class="history-fold" data-fold="${i}" aria-expanded="${open}" title="버전 ${open ? "접기" : "펼치기"}">${open ? "▾" : "▸"}</button>` +
        `<span class="history-when">${when.date} ${when.time}</span><span class="history-base">${esc(base)}</span>` +
        `<span class="history-req">${esc(first.request || "")}</span>` +
        `<span class="history-vs">${drafts.length > 1 ? `v1~v${drafts.length}` : "v1"}</span>` +
        `${drafts.some((d) => d.plan === true) ? `<span class="create-tag" title="연출안을 골라서 만든 시안이 있습니다">연출안</span>` : ""}` +
        `${saved ? `<span class="history-saved">저장됨 ${esc(saved)}</span>` : ""}</div>
        <ol class="history-versions"${open ? "" : " hidden"}>${versions}</ol></li>`;
    }).join("");
  }
  // an item's work (its versions: item_editor's 이력): its slot and item where a draft's base is, its first request, v1~vN,
  // 「아이템」, 「저장됨」 when one of them was a save; ▸ unfolds its versions (vK · HH:MM · request). Words escaped
  function historyItemRow(w, i) {
    const drafts = w.drafts, first = drafts[0], last = drafts[drafts.length - 1];
    const when = historyWhen(last.created), open = historyUnfolded.has(first.id);
    const where = `${typeof first.slotLabel === "string" ? first.slotLabel : ""} · ${typeof first.item === "string" ? first.item : ""}`;
    const versions = drafts.map((d, k) => `<li class="history-version" data-open="${i}" data-v="${k + 1}" tabindex="0" ` +
      `title="v${k + 1}을 아이템 편집 화면에서 엽니다">v${k + 1} · ${historyWhen(d.created).time} · ${esc(d.request || "")}</li>`).join("");
    return `<li class="history-work" data-work="${i}">
        <div class="history-row" data-open="${i}" tabindex="0" title="이 작업을 아이템 편집 화면에서 엽니다(가장 최근 버전)">` +
      `<button type="button" class="history-fold" data-fold="${i}" aria-expanded="${open}" title="버전 ${open ? "접기" : "펼치기"}">${open ? "▾" : "▸"}</button>` +
      `<span class="history-when">${when.date} ${when.time}</span><span class="history-base">${esc(where)}</span>` +
      `<span class="history-req">${esc(first.request || "")}</span>` +
      `<span class="history-vs">${drafts.length > 1 ? `v1~v${drafts.length}` : "v1"}</span>` +
      `<span class="create-tag" title="아이템 모션 작업입니다">아이템</span>` +
      `${drafts.some((d) => d.kind === "save") ? `<span class="history-saved">저장됨</span>` : ""}</div>
        <ol class="history-versions"${open ? "" : " hidden"}>${versions}</ol></li>`;
  }
  // what a press in the list does, by the data of the element pressed: {fold: i} unfolds or folds that work, {open: i,
  // v?} opens it (its version v, else its newest)
  function historyAct(data) {
    if (data.fold !== undefined) {
      const work = historyWorks[Number(data.fold)];
      if (!work) return;
      const id = work.drafts[0].id;
      if (historyUnfolded.has(id)) historyUnfolded.delete(id); else historyUnfolded.add(id);
      renderHistoryList();
      $("history-list").querySelector(`[data-fold="${Number(data.fold)}"]`)?.focus();  // (the list drawn anew: the focus kept on ▸)
      return;
    }
    if (data.open !== undefined) return openHistoryWork(Number(data.open), data.v !== undefined ? Number(data.v) : null);
  }
  $("history-list").onclick = (e) => {
    const el = e.target?.closest?.("[data-fold], [data-open]");
    if (!el) return;
    e.stopPropagation?.();
    historyAct({ ...el.dataset });
  };
  // a row or a version focused (each is in the tab order): Enter or the space opens it, as a press does (the ▸ button's
  // own keys are a button's)
  $("history-list").onkeydown = (e) => {
    const el = e.target;
    const row = el?.classList?.contains("history-row"), version = el?.classList?.contains("history-version");
    if (!(row || version) || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    historyAct(version ? { open: el.dataset.open, v: el.dataset.v } : { open: el.dataset.open });
  };

  // a work opened in the maker: its drafts asked again (all at once), those read put in 이력 as v1…vN in make order
  // (a draft that can no longer be read left out, and said), its `from` kept as the draft's id (the row's 「vK에서」 finds
  // it by that); the version picked (its place among those read) shown and played. Asked first only when 이력 holds a
  // draft of another work (they are in this list, to open again). A make going on meanwhile lands after them
  async function openHistoryWork(i, v = null) {
    const work = historyWorks[i];
    if (!work || historyOpening) return;
    if (work.kind === "item") return openItemWork(work, v);  // (itemedit.js: the item editor with its versions)
    const ids = work.drafts.map((d) => d.id);
    if (createDrafts.some((d) => !ids.includes(d.draftId)) &&
        !confirm("지금 이력의 시안은 목록에서 다시 열 수 있습니다. 이 작업을 열까요?")) return;
    historyOpening = true;
    $("history-status").textContent = "작업을 여는 중…";
    let got;
    try {
      got = await Promise.allSettled(ids.map((id) => fetchJson(`api/motion-drafts/${encodeURIComponent(id)}`)));
    } finally {
      historyOpening = false;
      $("history-status").textContent = "";
    }
    if (mode !== "history") return;  // (another tab opened meanwhile: the designer is not taken away from it)
    const read = [], missed = [];
    got.forEach((r, k) => {
      if (r.status === "fulfilled" && r.value && r.value.draftId === ids[k]) read.push({ listed: k + 1, result: r.value });
      else missed.push(work.drafts[k]);
    });
    if (!read.length) {
      toast(`이 작업의 시안을 읽지 못했습니다${got[0]?.reason?.message ? `: ${got[0].reason.message}` : ""}`);
      return;
    }
    // (said by its time and the start of its request: its number in the list is not the one it would have had in 이력)
    if (missed.length) toast(`${missed.map(historyMissed).join(", ")}은 더 읽을 수 없어 뺐습니다`);
    const entries = read.map(({ result }, k) => ({
      ...result, v: k + 1, request: typeof result.request === "string" ? result.request : "", images: 0,
      savedAs: typeof result.savedAs === "string" ? result.savedAs : null }));
    const picked = v === null ? null : read.findIndex((r) => r.listed === v);
    const shown = picked === null || picked < 0 ? entries[entries.length - 1] : entries[picked];
    // the maker as a draft picked in 이력: no card, nothing going on from, the boxes the draft's
    closePlan();
    clearContinuing(false);
    createDrafts.splice(0, createDrafts.length, ...entries);
    createShown = shown.v;
    setMode("create");  // (as the '+' card: the maker drawn, the draft shown played)
    setCreateBase(shown.base);
    const mark = typeof shown.mark === "string" ? shown.mark : "";
    setCreateMark(mark);
    if (mark && !createMarks) createMarkWanted = mark;  // (the marks not had yet: picked when they come)
    $("create-style").value = CREATE_STYLES.has(shown.style) ? shown.style : "reuse";
    renderCreateScope();
    renderCreateHistory();
  }
