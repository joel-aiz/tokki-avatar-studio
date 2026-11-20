// Avatar Studio (the jobs every tab starts: items made, deleted, motions exported).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // A job's progress, in the bar over the tab that is open (each tab's own: 모션, 액팅, 리깅, 채팅): what it is doing
  // and how far, the bar filling as it goes; the bar's buttons are away till it is done.
  const jobBusy = () => !!rigJob && (rigJob.state === "queued" || rigJob.state === "running");
  // The server's job of action "delete" is two things: a 초기화 (deleteMotions: the motions stay in the list, their pieces
  // go) and the pieces removed after a designer motion went to the trash (trashMotion). Its record tells them apart by
  // nothing, so the page tags the record of a 초기화 it keeps with `reset: true` (jobOf, on every poll too) and says 초기화
  // for it, 삭제 for the other.
  const jobOf = (job, reset) => (reset ? { ...job, reset: true } : job);
  const deleteWord = (job) => (job.reset ? "초기화" : "삭제");
  function jobLine(job = rigJob) {
    if (!job) return "";
    const head = { queued: "대기 중", running: job.action === "delete" ? `${deleteWord(job)} 중` : "생성 중", done: "완료",
                   failed: "실패" }[job.state] || job.state;
    return `${head} · ${job.done}/${job.total || "?"} · ${job.message}` +
      ((job.failures || []).length ? ` · 실패: ${job.failures.map((f) => f.item).join(", ")}` : "");
  }
  // the bar `id` as a job's (its text the job's line and what comes after it), or its own again
  function needBusy(id, after) {
    const box = $(id), busy = jobBusy();
    box.classList.toggle("busy", busy);
    if (!busy) return false;
    const job = rigJob;
    box.style.setProperty("--pct", (job.total ? Math.round((job.done / job.total) * 100) : 0) + "%");
    box.hidden = false;
    $(`${id}-text`).textContent = `${jobLine(job)}. ${after}`;
    return true;
  }
  function renderProgress(job) {
    if (job.state !== "queued" && job.state !== "running") return;  // (done: the tab is drawn again by pollJob)
    if (mode === "motion") needBusy("motion-need", "끝나면 모션이 나타납니다.");
    else if (mode === "acting") renderActingNeed();
    else if (mode === "rig") renderRigNeed();
    else if (mode === "chat") renderChatNeed();
  }
  let rigCtx = { sel: {}, items: [], faceOk: false, busy: false };
  const rigChecked = new Set();  // motions picked with the card checkboxes
  let rigExporting = false;  // 내보내기 going (exportMotions)
  const visibleMotionNames = () => Object.keys(manifest?.motions || {})
    .filter((n) => rigFilter === "all" || motionKind(n) === rigFilter);
  // how many of the set's items have the motion's fragment
  const motionHave = (name) => rigCtx.items.filter((x) => itemReady(x.slot, x.item).has(name)).length;
  function updatePickButtons() {
    const picked = [...rigChecked];
    const names = visibleMotionNames();
    const all = $("pick-all");
    all.disabled = !names.length;
    all.checked = names.length > 0 && names.every((n) => rigChecked.has(n));
    all.indeterminate = !all.checked && names.some((n) => rigChecked.has(n));
    $("pick-count").textContent = picked.length ? `${picked.length}개 선택` : "카드를 눌러 고릅니다";
    $("btn-gen-picked").textContent = picked.length ? `생성 (${picked.length})` : "생성";
    $("btn-del-picked").textContent = picked.length ? `초기화 (${picked.length})` : "초기화";
    $("btn-gen-picked").disabled = !picked.length || !rigCtx.faceOk || rigCtx.busy;
    $("btn-del-picked").disabled = !picked.length || rigCtx.busy || !picked.some((n) => motionHave(n));
    const exportable = picked.filter((n) => rigCtx.ready?.(n)).length;
    if (!rigExporting) $("btn-export-picked").textContent = exportable ? `Lottie 내보내기 (${exportable})` : "Lottie 내보내기";
    $("btn-export-picked").disabled = !exportable || rigExporting;
  }
  $("pick-all").onchange = (e) => {
    visibleMotionNames().forEach((n) => (e.target.checked ? rigChecked.add(n) : rigChecked.delete(n)));
    $("motion-cards").querySelectorAll(".card").forEach((card) => {
      const input = card.querySelector(".pick input");
      if (input) { input.checked = e.target.checked; card.classList.toggle("checked", e.target.checked); }
    });
    updatePickButtons();
  };
  // the motions reset (their fragments deleted, the motions stay in the list) from a selection's items, or from a list of
  // items (the 채팅: both avatars'), once confirmed
  function deleteMotions(names, { sel = selection, items = null, who = "이 아바타" } = {}) {
    if (!names.length) return;
    const what = names.length === 1 ? `'${motionLabel(names[0])}' 모션을` : `모션 ${names.length}개를`;
    if (!confirm(`${who}의 아이템 ${(items || selectedItems(sel)).length}개에서 ${what} 초기화할까요?\n` +
                 "생성 결과는 아이템 단위로 공유되므로, 같은 아이템(기본 몸·얼굴 포함)을 쓰는 다른 아바타에서도 사라집니다.")) return;
    startJob({ motions: names, action: "delete", sel, items });
  }
  $("btn-gen-picked").onclick = () => startJob({ motions: [...rigChecked], force: true });  // overwrite
  $("btn-del-picked").onclick = () => deleteMotions([...rigChecked]);

  // 내보내기: the picked motions composed as the preview plays them, each saved by the server as a Lottie JSON in
  // output/<YYYY-MM-DD_NN>/<motion>.json, one new folder per 내보내기 (POST api/export/lottie); the ones not generated
  // for this avatar are left out
  async function exportMotions(names) {
    const sel = rigCtx.sel, todo = names.filter((n) => rigCtx.ready?.(n));
    if (!todo.length) return;
    rigExporting = true;
    updatePickButtons();
    const saved = [];
    try {
      for (const name of todo) {
        $("btn-export-picked").textContent = `내보내는 중 ${saved.length + 1}/${todo.length}`;
        const { data } = await composeMotion(sel, name);
        if (!data) continue;
        saved.push(await fetchJson("api/export/lottie", {
          method: "POST", headers: { "Content-Type": "application/json" },
          // (the first motion makes the folder, the rest go into it)
          body: JSON.stringify({ motion: name, lottie: data, ...(saved.length ? { folder: saved[0].folderName } : {}) }),
        }));
      }
      const left = names.length - saved.length;
      // (where they went in a notice: pressed, the folder in the Finder)
      if (saved.length) noteSaved(`Lottie ${saved.length}개를 저장했습니다${left ? ` (생성되지 않은 ${left}개는 뺐습니다)` : ""}`,
                                  saved[0].folder);
      else toast("내보낼 수 있는 모션이 없습니다");
    } catch (e) {
      toast("내보내지 못했습니다: " + e.message + (saved.length ? ` (${saved.length}개는 저장됨)` : ""));
    } finally {
      rigExporting = false;
      updatePickButtons();
    }
  }
  $("btn-export-picked").onclick = () => exportMotions([...rigChecked]);

  async function startJob({ motions = null, force = false, action = "generate", sel = selection, items = null } = {}) {
    try {
      const body = { action, force, label: avatarLabel(),
                     ...(items ? { items } : { selection: effectiveSelection(sel) }) };
      if (motions) body.motions = motions;
      const reset = action === "delete";  // (the only delete job this starts is a 초기화)
      const job = jobOf(await fetchJson("api/jobs", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      }), reset);
      rigJob = job;
      renderProgress(job);
      if (mode === "acting") renderActingNeed(); else if (mode === "chat") renderChatNeed();
      else if (mode === "rig") renderRigNeed(); else renderMotion();
      pollJob(job.id, reset);
    } catch (e) { toast((action === "delete" ? "초기화를" : "생성을") + " 시작하지 못했습니다: " + e.message); }
  }
  async function pollJob(id, reset = false) {  // reset: the job is a 초기화 (jobOf)
    const started = performance.now();
    for (;;) {
      let job;
      try { job = await fetchJson(`api/jobs/${id}`); }
      catch (e) { toast("진행 상태를 받지 못했습니다: " + e.message); return; }
      rigJob = jobOf(job, reset);
      renderProgress(job);
      if (job.state === "done" || job.state === "failed") break;
      await new Promise((r) => setTimeout(r, 700));
    }
    try { await refreshManifest(); } catch { /* keep the old one */ }
    reportTiming(`job ${rigJob.action}`, performance.now() - started, { label: rigJob.label, state: rigJob.state });
    const verb = rigJob.action === "delete" ? deleteWord(rigJob) : "생성";
    // (the server says "삭제 완료 (파일 N개)" of both deletes: a 초기화 reads 초기화 완료 …)
    const said = rigJob.action === "delete" ? (rigJob.reset ? rigJob.message.replace(/^삭제/, "초기화") : rigJob.message)
                                            : `생성 ${rigJob.message}`;
    toast(rigJob.state === "done" ? `'${rigJob.label}' ${said}` : `${verb} 실패: ${rigJob.message}`);
    if (mode === "motion") renderMotion();
    if (mode === "acting") {
      actingStatus(""); actingNeed = "";
      const then = actingAfterJob && rigJob.action !== "delete" && rigJob.state === "done";
      if (actingAfterJob && !then) actingFailedKey = actingKeyNow();  // the items could not be made
      actingAfterJob = false;
      if (then) makeActing(); else renderActingNeed();  // the box's 모두 생성: the items made, now the acting
    }
    if (mode === "chat") { chatStatus(""); chatNeedMsg = ""; renderChatNeed(); chatPrepared = ""; prepareChat(); }
    if (mode === "rig") { rigEngineSel = ""; renderRig(); }  // the rig made again of what the job made
  }
  $("btn-gen-inline").onclick = () => startJob();
  $("btn-reset-inline").onclick = () => deleteMotions(Object.keys(manifest.motions || {}));  // every motion of the set
