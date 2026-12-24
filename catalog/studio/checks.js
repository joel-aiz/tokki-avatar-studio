// Avatar Studio (점검: the 액팅 tab's own check and the 점검 tab; the 모션 tab's is in the 점검 tab alone).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 점검: pipeline/checks.py as a job
  // (POST api/checks): every frame drawn as here, for flickers, jumps, a motion not starting / ending at rest,
  // the arm drawn in front changing the rest pose, a mouth trembling. The issues list under the buttons; one
  // picked plays its motion (or the acting) stopped at its frame.
  const CHECK_KIND = { pop: "깜빡임", jump: "급변", rest: "시작·끝 자세", arm: "몸 앞 팔", mouth: "입 떨림" };
  let actingCheck = null;  // {script, result}
  async function runCheck(body, box, status) {
    const job = await fetchJson("api/checks", { method: "POST", headers: { "Content-Type": "application/json" },
                                                body: JSON.stringify(body) });
    for (;;) {
      const now = await fetchJson(`api/jobs/${job.id}`);
      status(`점검 중 · ${now.done}/${now.total || "?"} · ${now.message}`);
      if (now.state === "done") return now.result;
      if (now.state === "failed") throw new Error(now.message);
      await new Promise((r) => setTimeout(r, 900));
    }
  }
  function showChecks(box, result, where, pick, extra = "") {
    const issues = result.issues || [];
    box.hidden = false;
    box.classList.toggle("bad", issues.length > 0);
    const head = issues.length ? `<b>문제 ${issues.length}개</b>` : `<b>문제 없음</b>`;
    box.innerHTML = `<div class="head">${head}<span class="note" style="margin:0">${esc(extra)}</span><span class="spacer"></span>` +
      `<button type="button" class="close">닫기</button></div>` +
      (issues.length ? `<ul>${issues.map((it, i) => `<li data-i="${i}">` +
        (it.image ? `<img src="${it.image}" alt="">` : "") +
        `<span class="what"><span>${esc(it.message)}</span><span class="where">${esc(CHECK_KIND[it.kind] || it.kind)} · ${esc(where(it))}</span></span></li>`).join("")}</ul>` : "");
    box.querySelector(".close").onclick = () => { box.hidden = true; };
    box.querySelectorAll("li").forEach((li) => { li.onclick = () => pick(issues[Number(li.dataset.i)]); });
  }
  async function seekMotion(name, frame) {
    rigMotion = name; rigPaused = true;
    await renderMotion();
    const a = currentPlayer();
    if (!a) return;
    a.goToAndStop(Math.min(frame, a.totalFrames - 1), true);
    $("scrub").value = String(Math.floor(a.currentFrame));
    $("btn-play").textContent = "▶";
  }
  function markBeatChecks() {
    const issues = actingCheck?.result?.issues || [];
    $("acting-beats").querySelectorAll("li").forEach((li) => {
      const b = acting?.beats?.[Number(li.dataset.i)];
      li.classList.toggle("has-issue", !!b && issues.some((it) => it.t >= b.start - 0.05 && it.t <= b.end + 0.3));
    });
  }
  $("btn-acting-check").onclick = async () => {
    const script = scriptOf($("acting-script").value);
    if (!script.lines.length) { toast("대사를 입력하세요"); return; }
    const sel = actingSelection();
    const face = selectedItemId("faceexpression", sel) || "";
    if (!FACE_PREFIXES.some((p) => face.startsWith(p))) { toast("인상 1~4 얼굴만 연기할 수 있습니다"); return; }
    const box = $("acting-check"), btn = $("btn-acting-check");
    btn.disabled = true;
    const status = (text) => { box.hidden = false; box.classList.remove("bad"); box.innerHTML = `<div class="head">${esc(text)}</div>`; };
    status("점검을 시작합니다 (연기를 만들어 모든 프레임을 그려 봅니다: 1분쯤 걸립니다)");
    try {
      const result = await runCheck({ kind: "acting", selection: effectiveSelection(sel), script,
        ...($("acting-stream").checked ? { stream: { cps: Number($("acting-cps").value) } } : {}) }, box, status);
      actingCheck = { script: $("acting-script").value, result };
      showChecks(box, result, (it) => `${it.t.toFixed(1)}초`, (it) => {
        const a = currentPlayer();
        if (!acting || !a) { toast("시작으로 먼저 재생하면 그 순간으로 갑니다"); return; }
        rigPaused = true; a.goToAndStop(Math.floor(it.t * acting.lottie.fr), true);
        $("btn-play").textContent = "▶";
      }, `${result.duration.toFixed(1)}초 연기 점검`);
      markBeatChecks();
      window.studioActingCheck = result;  // tests
    } catch (e) {
      status("점검하지 못했습니다: " + e.message);
    } finally { btn.disabled = false; }
  };

  // ---------------------------------------------------------------- 점검 tab: every check at once
  // (tools/check_all.py as a job, POST api/check-runs): parts, the arm in front, the representative combinations'
  // motions and the sample scripts (parts v1), the v2 outfits' outlines in the 리깅 테스트 poses (parts v2); each run
  // kept, its issues new or not against the last, dismissible
  const CHECK_GROUPS = { motions: "모션", acting: "액팅", parts: "의상 영역", arm: "몸 앞 팔", outline: "외곽선", combo: "조합", same: "확인된 그림" };
  const CHECK_ORDER = Object.keys(CHECK_GROUPS);  // (공통, 파츠 v1, 파츠 v2: as the rows; an older run's in this order too)
  const ALL_KINDS = { ...CHECK_KIND, parts: "의상 영역", kink: "꺾임", step: "턱", gap: "틈", speck: "조각", facet: "각진 곡선", apart: "끊김", seam: "맨살 선", inner: "안쪽 꺾임", lost: "무늬 빠짐", skin: "피부 비침", legslit: "맨다리 틈", waist_gap: "허리 틈", shoe_gap: "신발 틈", top_out: "상의 조각", bottom_out: "하의 조각", shoe_out: "신발 조각", skin_out: "살 조각", belly_out: "배 위 하의", arm_out: "팔 비침", side_step: "옆선 턱", changed: "기준과 다름", nobase: "기준 없음" };
  const ALSO_SHOWN = 12;  // (a combination's: hundreds)
  let checkRuns = [], checkRun = null, checkFilter = { group: null, show: "open", slots: new Set(), items: new Set() };
  async function renderCheckTab() {
    $("check-offline").hidden = SERVER;
    if (!SERVER) return;
    followGoingCheck();
    try { checkRuns = await fetchJson("api/check-runs"); } catch (e) { noteBox("check-fail", "점검 기록을 받지 못했습니다: " + e.message); return; }
    // the latest run (the one going, while a check runs), or the one picked in 기록
    const id = checkRun && checkRuns.some((r) => r.id === checkRun.id) ? checkRun.id : checkRuns[0]?.id;
    checkRun = id ? await fetchJson(`api/check-runs/${encodeURIComponent(id)}`) : null;
    renderCheckRuns();
    renderCheckIssues();
  }
  // 기록: every run and every kept one, newest first (a kept one by its name), and the one shown: kept or not
  function renderCheckRuns() {
    const when = (t) => new Date(t * 1000).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
    const pick = $("check-run");
    pick.replaceChildren(...checkRuns.map((r) => {
      const groups = Object.values(r.groups || {});
      const n = groups.reduce((a, g) => a + (g.issues || 0), 0), fresh = groups.reduce((a, g) => a + (g.new || 0), 0);
      const text = [r.kept ? `★ ${r.kept.name || "보관"}` : "", when(r.started), r.quick ? "빠른 점검" : "전체 점검",
        Object.keys(r.groups || {}).sort((a, b) => CHECK_ORDER.indexOf(a) - CHECK_ORDER.indexOf(b)).map((g) => CHECK_GROUPS[g]).join("·"), `문제 ${n}${fresh ? ` (새 ${fresh})` : ""}`,
        r.running ? "점검 중" : r.finished ? "" : "중단됨"].filter(Boolean).join(" · ");
      return new Option(text, r.id, false, r.id === checkRun?.id);
    }));
    pick.disabled = !checkRuns.length;
    const btn = $("btn-check-keep");
    btn.disabled = !checkRun || checkRuns.find((r) => r.id === checkRun.id)?.running;
    btn.textContent = checkRun?.kept ? "보관 해제" : "보관";
    $("btn-check-unkeep-all").disabled = !checkRuns.some((r) => r.kept);
  }
  $("btn-check-unkeep-all").onclick = async () => {
    const n = checkRuns.filter((r) => r.kept).length;
    if (!n || !confirm(`보관한 기록 ${n}개를 모두 지웁니다. 되돌릴 수 없습니다.`)) return;
    try {
      await fetchJson("api/check-kept", { method: "DELETE" });
      toast("보관한 기록을 모두 지웠습니다");
      await renderCheckTab();
    } catch (e) { toast("지우지 못했습니다: " + e.message); }
  };
  $("check-run").onchange = () => { checkRun = { id: $("check-run").value }; renderCheckTab(); };
  $("btn-check-keep").onclick = async () => {
    const run = checkRun;
    if (!run) return;
    let name = "";
    if (run.kept) {
      if (!confirm(`보관한 기록${run.kept.name ? ` 「${run.kept.name}」` : ""}을 check_kept 폴더에서 지웁니다.`)) return;
    } else {
      // offered: when the run was made, to the second, what it checked and how many problems it found
      const d = new Date(run.started * 1000), two = (n) => String(n).padStart(2, "0");
      const open = (run.issues || []).filter((i) => !i.ignored).length;
      const offered = `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}_${two(d.getHours())}-${two(d.getMinutes())}-${two(d.getSeconds())}` +
        `_${run.quick ? "빠른점검" : "전체점검"}_문제${open}`;
      name = prompt("보관할 이름", offered);
      if (name === null) return;  // (cancelled)
    }
    try {
      await fetchJson(`api/check-runs/${encodeURIComponent(run.id)}/keep`, run.kept ? { method: "DELETE" } :
        { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) });
      toast(run.kept ? "보관을 해제했습니다" : "보관했습니다");
      await renderCheckTab();
    } catch (e) { toast((run.kept ? "해제하지 못했습니다: " : "보관하지 못했습니다: ") + e.message); }
  };
  // the items an issue is about: parts, the arm and the outline check one item (the target); a motion or an acting, a
  // combination: every item it wears ([slot, item], the base body left out)
  const issueOne = (it) => ["parts", "arm", "outline", "same"].includes(it.group) && it.target.includes("/");
  const issueParts = (it) => (issueOne(it) ? [it.target.split("/")] : it.items ? it.items.map((i) => i.split("/")) : selectedItems(it.selection || {}).filter(([s]) => s !== "base"));
  // 부위 · 의상 (multi): an issue shows when one of its items is of a part picked (none picked: any) and is one of the
  // outfits picked (none picked: any). Each chip counts the issues it would show among those shown otherwise
  function partFilter(list, { slots = checkFilter.slots, items = checkFilter.items } = {}) {
    return list.filter((it) => {
      const parts = issueParts(it);
      return (!slots.size || parts.some(([s]) => slots.has(s))) && (!items.size || parts.some(([s, i]) => items.has(`${s}/${i}`)));
    });
  }
  function renderPartFilter(base) {
    const toggle = (set, k) => { if (set.has(k)) set.delete(k); else set.add(k); renderCheckIssues(); };
    const count = (list, f) => list.filter(f).length;
    const slotsSeen = new Map();
    for (const it of base) for (const [s] of issueParts(it)) slotsSeen.set(s, (slotsSeen.get(s) || 0));
    for (const s of checkFilter.slots) if (!slotsSeen.has(s)) slotsSeen.set(s, 0);
    const bySlot = partFilter(base, { slots: new Set() });  // (the outfits picked held: what each part would show)
    const slotKeys = [...slotsSeen.keys()].sort((a, b) => Object.keys(slots).indexOf(a) - Object.keys(slots).indexOf(b));
    const chip = (text, on, n, click) => { const b = button("", on, click); b.innerHTML = `${esc(text)} <span class="n">${n}</span>`; return b; };
    $("check-parts").replaceChildren(
      button("전체", !checkFilter.slots.size, () => { checkFilter.slots.clear(); renderCheckIssues(); }),
      ...slotKeys.map((s) => chip(slotLabel(s) || s, checkFilter.slots.has(s), count(bySlot, (it) => issueParts(it).some(([q]) => q === s)),
        () => toggle(checkFilter.slots, s))));
    // 의상: the items of the parts picked (all, none picked) that the issues shown name, and those picked
    const byItem = partFilter(base, { items: new Set() }), seen = new Map();
    for (const it of byItem) for (const [s, i] of issueParts(it))
      if (!checkFilter.slots.size || checkFilter.slots.has(s)) seen.set(`${s}/${i}`, (seen.get(`${s}/${i}`) || 0) + 1);
    for (const k of checkFilter.items) if (!seen.has(k)) seen.set(k, 0);
    const order = Object.keys(slots), keys = [...seen.keys()].sort((a, b) => {
      const [sa, ia] = a.split("/"), [sb, ib] = b.split("/");
      return order.indexOf(sa) - order.indexOf(sb) || ia.localeCompare(ib);
    });
    $("check-outfits").replaceChildren(
      button("전체", !checkFilter.items.size, () => { checkFilter.items.clear(); renderCheckIssues(); }),
      ...keys.map((k) => { const [s, i] = k.split("/"), b = chip(i, checkFilter.items.has(k), seen.get(k), () => toggle(checkFilter.items, k));
        b.title = itemName(s, i); return b; }));
    $("check-outfits-line").hidden = !keys.length;
  }
  function renderCheckIssues() {
    const run = checkRun;
    const shows = [["open", "열린 문제"], ["new", "새로 생긴 것"], ["ignored", "숨긴 것"]];
    $("check-filter").replaceChildren(...shows.map(([k, text]) => button(text, checkFilter.show === k, () => {
      checkFilter.show = k; renderCheckIssues();
    })));
    // 확인된 그림: every open one's pictures kept as right at once
    const toKeep = (run?.issues || []).filter((i) => i.group === "same" && !i.ignored);
    $("btn-check-base-all").hidden = !run?.finished || !toKeep.length || checkFilter.group !== "same";
    $("btn-check-base-all").onclick = async () => {
      if (confirm(`v2 옷 ${toKeep.length}벌의 지금 그림을 모두 기준으로 저장합니다. 전에 저장한 기준은 바뀝니다.`)) saveBase(run, null);
    };
    if (!run) { $("check-sum").innerHTML = ""; $("check-issues").innerHTML = ""; $("check-parts").innerHTML = ""; $("check-outfits").innerHTML = ""; return; }
    const open = run.issues.filter((i) => !i.ignored);
    $("check-sum").replaceChildren(
      button(`전체`, !checkFilter.group, () => { checkFilter.group = null; renderCheckIssues(); }),
      ...Object.entries(run.groups).sort(([a], [b]) => CHECK_ORDER.indexOf(a) - CHECK_ORDER.indexOf(b)).map(([g, info]) => {
        const n = open.filter((i) => i.group === g).length, fresh = open.filter((i) => i.group === g && i.new).length;
        const b = button("", checkFilter.group === g, () => { checkFilter.group = g; renderCheckIssues(); });
        b.classList.toggle("bad", n > 0);
        b.innerHTML = `${CHECK_GROUPS[g]} <span class="note" style="margin:0">${info.checked}개 점검</span><span class="n">${n ? `⚠ ${n}` : "✓"}</span>` +
          (fresh ? ` <span class="note" style="margin:0;color:var(--danger)">새 ${fresh}</span>` : "");
        return b;
      }),
      ...(run.failed?.length ? [Object.assign(document.createElement("span"), { className: "note",
        textContent: `실패 ${run.failed.length}개: ${run.failed.slice(0, 3).map((f) => f.target).join(", ")}${run.failed.length > 3 ? " …" : ""}` })] : []));
    // against the checklist (docs/check-checklist.md): a case once fixed back first, one hidden before last (faded)
    const rank = (i) => (i.fixedBefore ? 0 : i.hiddenBefore ? 2 : 1);
    const base = run.issues.filter((i) => (!checkFilter.group || i.group === checkFilter.group) &&
      (checkFilter.show === "ignored" ? i.ignored : !i.ignored && (checkFilter.show !== "new" || i.new)));
    renderPartFilter(base);
    const shown = partFilter(base).sort((a, b) => rank(a) - rank(b));
    const day = (t) => new Date(t * 1000).toLocaleDateString("ko-KR", { month: "numeric", day: "numeric" });
    $("check-issues").innerHTML = shown.length ? shown.map((it) => {
      const where = it.mode === "acting" ? `${it.t.toFixed(1)}초` : it.mode === "pose" ? `리깅 테스트 · ${it.pose} 포즈` : it.motion ? `${motionLabel(it.motion)}${it.frame != null ? ` · ${it.frame}프레임` : ""}` : "";
      // the part at fault: parts, the arm and the outline check one item (the target); a motion or an acting, a
      // combination: its items
      const one = issueOne(it), parts = issueParts(it);
      const thumbs = parts.map(([s, i]) => {
        const src = THUMBS[`${s}/${i}`];
        return src ? `<img src="${esc(src)}" alt="" title="${esc(itemName(s, i))}" loading="lazy">` : "";
      }).join("");
      const named = (i) => (one ? itemName(...i.target.split("/")) : i.items ? i.items.map((x) => itemName(...x.split("/"))).join(" · ") : i.target);
      const name = named(it);
      // (the outline's: one outfit at the same place in other poses)
      const alsoName = (a) => (it.mode === "pose" && !it.items ? `${a.pose} 포즈` : named(a));
      // the same problem on other targets (check_all.fold): listed under the one shown
      const also = it.also?.length ? `<div class="where">같은 문제: ${it.also.slice(0, ALSO_SHOWN).map((a) =>
        `<span title="${esc(a.message)}">${esc(alsoName(a))}</span>`).join(", ")}${it.also.length > ALSO_SHOWN ? ` 외 ${it.also.length - ALSO_SHOWN}곳` : ""}</div>` : "";
      return `<div class="check-issue${it.ignored || it.hiddenBefore ? " ignored" : ""}${one ? "" : " combo"}" data-id="${esc(it.id)}">` +
        `<div class="part">${thumbs || `<div class="none">미리보기 없음</div>`}</div>` +
        `<div class="what"><div class="tags">` +
        (it.fixedBefore ? `<span class="new" title="${esc(`${it.fixedBefore.date} 고침: ${it.fixedBefore.fix}`)}">전에 고친 문제가 다시 생김</span>` : "") +
        (it.hiddenBefore ? `<span class="was">이전에 숨김 · ${esc(day(it.hiddenBefore.at))}${it.hiddenBefore.note ? ` · ${esc(it.hiddenBefore.note)}` : ""}</span>` : "") +
        `${it.new ? `<span class="new">새로 생김</span>` : ""}<span>${esc(CHECK_GROUPS[it.group])}</span>` +
        `<span>${esc(ALL_KINDS[it.kind] || it.kind)}</span>${it.also?.length ? `<span>같은 문제 ${it.also.length + 1}곳</span>` : ""}</div>` +
        `<div><b>${esc(name)}</b></div><div>${esc(it.message)}</div><div class="where">${esc(where)}</div>${also}` +
        `<div class="acts">${it.selection ? `<button type="button" class="open">열기</button>` : ""}` +
        (it.group !== "same" ? `<button type="button" class="dismiss">${it.ignored ? "다시 보이기" : "문제 아님 (숨기기)"}</button>` :
          it.approved ? `<span class="note" style="margin:0">기준으로 저장함</span>` : run.finished ? `<button type="button" class="keep-base">기준으로 저장</button>` : "") + `</div></div>` +
        (it.image ? `<a class="shot" href="check-runs/${esc(run.id)}/${esc(it.image)}" target="_blank" title="크게 보기">` +
          `<img src="check-runs/${esc(run.id)}/${esc(it.image)}" alt="" loading="lazy"></a>` : "") + `</div>`;
    }).join("") : `<p class="note">${checkFilter.slots.size || checkFilter.items.size ? "고른 부위·의상에 문제가 없습니다" : checkFilter.show === "ignored" ? "숨긴 문제가 없습니다" : "문제가 없습니다"}</p>`;
    $("check-issues").querySelectorAll(".check-issue").forEach((card) => {
      const it = run.issues.find((i) => i.id === card.dataset.id);
      card.querySelector(".open")?.addEventListener("click", () => openIssue(it));
      card.querySelector(".keep-base")?.addEventListener("click", () => saveBase(run, it.id));
      if (card.querySelector(".dismiss")) card.querySelector(".dismiss").onclick = async () => {
        // hidden with why (optional): kept in the checklist, shown when the same case comes back
        const note = it.ignored ? "" : prompt("문제가 아닌 이유 (비워 둬도 됩니다)", it.hiddenBefore?.note || "");
        if (note === null) return;  // (cancelled)
        try {
          await fetchJson("api/check-ignores", { method: "PUT", headers: { "Content-Type": "application/json" },
                                                 body: JSON.stringify({ id: it.id, ignored: !it.ignored, note, run: run.id }) });
          it.ignored = !it.ignored;
          if (it.ignored) it.hiddenBefore = null;
          renderCheckIssues();
        } catch (e) { toast("저장하지 못했습니다: " + e.message); }
      };
    });
  }
  async function saveBase(run, id) {  // (id null: every open one)
    try {
      const { saved } = await fetchJson("api/check-base", { method: "PUT", headers: { "Content-Type": "application/json" },
                                                            body: JSON.stringify({ run: run.id, ...(id ? { id } : {}) }) });
      toast(`${saved}벌의 그림을 기준으로 저장했습니다`);
      await renderCheckTab();
    } catch (e) { toast("저장하지 못했습니다: " + e.message); }
  }
  async function openIssue(it) {  // the combination into the editor, its motion (or the script acted) stopped there
    setSelection({ ...defaultSelection(), ...it.selection });
    if (it.mode === "acting") {
      setMode("acting");
      await loadActingSamples();
      const sample = actingSamples.find((x) => x.id === it.sample);
      if (sample) { $("acting-sample").value = sample.id; $("acting-script").value = textOf(sample); }
      if (!manifest) { try { await refreshManifest(); } catch { /* the box says so */ } }
      const sel = actingSelection();
      if (!actingFaceOk(sel) || actingUnmade(sel).length) { renderActingNeed(); return; }  // the box: what to make first
      await makeActing();
      const a = currentPlayer();
      if (a && acting) { rigPaused = true; a.goToAndStop(Math.floor(it.t * acting.lottie.fr), true); $("btn-play").textContent = "▶"; }
      return;
    }
    if (partsSystem !== "v1") setParts("v1");  // (what is found here is a v1 motion's)
    setMode("motion");
    if (!it.motion) return;
    // the check made its motions in a store of its own: the studio's may not have this combination's yet. Its one
    // motion made here first (the others stay to 모두 생성), then played stopped at the frame found
    for (let k = 0; k < 100 && rigCtx.sel !== selection; k++) await new Promise((r) => setTimeout(r, 100));  // (its state)
    if (!rigCtx.ready?.(it.motion) && rigCtx.faceOk) {
      toast("문제 모션을 생성합니다…");
      await startJob({ motions: [it.motion] });
      const going = () => rigJob && (rigJob.state === "queued" || rigJob.state === "running");
      while (going()) await new Promise((r) => setTimeout(r, 500));
      for (let k = 0; k < 40 && !rigCtx.ready?.(it.motion); k++) await new Promise((r) => setTimeout(r, 250));
      if (mode !== "motion") return;  // (moved on meanwhile)
    }
    await seekMotion(it.motion, it.frame || 0);
  }
  // a check-all job followed to its end: the bar item by item (the job's "fraction"), the last lines it logged, each
  // group's issues shown as it is done. Started here, or found going when the tab is opened (a page opened again).
  let checkFollowing = null;
  async function followCheck(jobId) {
    if (checkFollowing === jobId) return;
    checkFollowing = jobId;
    const btn = $("btn-check-all"), box = $("check-progress");
    btn.disabled = true;
    box.hidden = false; box.classList.remove("failed");
    noteBox("check-fail", "");
    try {
      let shownGroups = -1, logged = null;
      for (;;) {
        const now = await fetchJson(`api/jobs/${jobId}`);
        if (now.run && now.done !== shownGroups && mode === "check") {  // a group done: its issues shown already
          shownGroups = now.done;
          checkRun = { id: now.run };
          renderCheckTab();
        }
        const share = now.fraction ?? (now.total ? now.done / now.total : 0);
        $("check-bar").style.width = (now.state === "done" ? 100 : Math.round(share * 100)) + "%";
        $("check-msg").textContent = { queued: "대기 중(다른 작업 뒤)", running: "점검 중", done: "완료", failed: "실패" }[now.state] +
          (now.state === "running" ? ` ${Math.round(share * 100)}%` : "") + ` · ${now.message}`;
        const lines = now.log || [];
        if (lines.at(-1) !== logged) {  // the newest at the bottom, scrolled to it (the server keeps the last 200)
          logged = lines.at(-1);
          const log = $("check-log");
          log.textContent = lines.slice(-40).join("\n");
          log.scrollTop = log.scrollHeight;
        }
        if (now.state === "done") { checkRun = { id: now.result.run }; break; }
        if (now.state === "failed") { box.classList.add("failed"); throw new Error(now.message); }
        await new Promise((r) => setTimeout(r, 1500));
      }
      checkFilter = { group: null, show: "open", slots: new Set(), items: new Set() };
      if (mode === "check") await renderCheckTab();
      toast("전체 점검이 끝났습니다");
      window.studioCheckAllDone = (window.studioCheckAllDone || 0) + 1;  // tests/viewer_check_all.js
    } catch (e) {
      noteBox("check-fail", "점검하지 못했습니다: " + e.message);
    } finally { btn.disabled = false; checkFollowing = null; }
  }
  async function followGoingCheck() {  // a check-all this server is running: followed as if started here
    if (checkFollowing) return;
    let listed;
    try { listed = await fetchJson("api/jobs"); } catch { return; }
    const going = listed.find((j) => j.action === "checkall" && (j.state === "queued" || j.state === "running"));
    if (going) followCheck(going.id);
  }
  $("btn-check-all").onclick = async () => {
    const groups = [...document.querySelectorAll(".check-group:checked")].map((b) => b.value);
    if (!groups.length) { toast("점검할 것을 고르세요"); return; }
    try {
      const job = await fetchJson("api/check-runs", { method: "POST", headers: { "Content-Type": "application/json" },
                                                     body: JSON.stringify({ groups, quick: $("check-quick").checked }) });
      followCheck(job.id);
    } catch (e) { noteBox("check-fail", "점검하지 못했습니다: " + e.message); }
  };
