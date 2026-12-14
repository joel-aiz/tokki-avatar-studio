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
  let rigReleasing = false;  // 릴리즈 going (releasePicked)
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
    // (마킹: what the two marks mean, beside the count)
    const marks = "릴리즈: 서비스(엔진 패키지)에 들어갑니다 · 테스트: 서비스에 들어가지 않습니다";
    $("pick-count").textContent = rigManaging
      ? (picked.length ? `${picked.length}개 선택 · ${marks}` : `표시를 바꿀 카드를 눌러 고른 뒤 오른쪽에서 고릅니다 · ${marks}`)
      : picked.length ? `${picked.length}개 선택` : "카드를 눌러 고릅니다";
    $("btn-gen-picked").textContent = picked.length ? `생성 (${picked.length})` : "생성";
    $("btn-del-picked").textContent = picked.length ? `초기화 (${picked.length})` : "초기화";
    $("btn-gen-picked").disabled = !picked.length || !rigCtx.faceOk || rigCtx.busy;
    $("btn-del-picked").disabled = !picked.length || rigCtx.busy || !picked.some((n) => motionHave(n));
    const exportable = picked.filter((n) => rigCtx.ready?.(n)).length;
    if (!rigExporting) $("btn-export-picked").textContent = exportable ? `Lottie 내보내기 (${exportable})` : "Lottie 내보내기";
    $("btn-export-picked").disabled = !exportable || rigExporting;
    if (!rigExporting) $("btn-export-picked-gif").textContent = exportable ? `GIF로 내보내기 (${exportable})` : "GIF로 내보내기";
    $("btn-export-picked-gif").disabled = !exportable || rigExporting;
    // (a release is of every item: it needs none of the picked motions made for this avatar, only a pick)
    if (!rigReleasing) $("btn-release-picked").textContent = picked.length ? `Lottie 릴리즈 (${picked.length})` : "Lottie 릴리즈";
    $("btn-release-picked").disabled = !picked.length || rigReleasing || rigExporting;
    // (마킹: any motion can be marked, made or not)
    $("btn-mark-test").textContent = picked.length ? `테스트 (${picked.length})` : "테스트";
    $("btn-mark-release").textContent = picked.length ? `릴리즈 (${picked.length})` : "릴리즈";
    $("btn-mark-test").disabled = $("btn-mark-release").disabled = !picked.length;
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
  // output/<YYYY-MM-DD_NN>/<motion>.json (kind "lottie", POST api/export/lottie) or as a GIF in <motion>.gif (kind "gif",
  // POST api/motion-create/export-gif: to share and look at, it cannot be taken in again), one new folder per 내보내기;
  // the ones not generated for this avatar are left out
  async function exportMotions(names, kind = "lottie") {
    const gif = kind === "gif", button = $(gif ? "btn-export-picked-gif" : "btn-export-picked");
    const sel = rigCtx.sel, todo = names.filter((n) => rigCtx.ready?.(n));
    if (!todo.length) return;
    rigExporting = true;
    updatePickButtons();
    const saved = [], skipped = [];  // (skipped: GIFs the server refused, { name, message })
    try {
      for (const name of todo) {
        button.textContent = `${gif ? "GIF 만드는 중" : "내보내는 중"} ${saved.length + 1}/${todo.length}`;
        const { data } = await composeMotion(sel, name);
        if (!data) continue;
        try {
          saved.push(await fetchJson(gif ? "api/motion-create/export-gif" : "api/export/lottie", {
            method: "POST", headers: { "Content-Type": "application/json" },
            // (the first motion saved makes the folder, the rest go into it)
            // (a Lottie carries the avatar it was composed for: Lottie 다시 가져오기 composes it again to compare)
            body: JSON.stringify({ motion: name, lottie: data, ...(gif ? {} : { selection: sel }),
                                   ...(saved.length ? { folder: saved[0].folderName } : {}) }),
          }));
        } catch (e) {
          // (the server refusing this motion's own Lottie as a GIF: a 400 saying "lottie: ..." (over 300 frames...): that
          // motion is left out and the rest go on. Any other failure stops the 내보내기, as a Lottie export's does: a 400
          // is also an export folder that cannot be written or a tool that is missing, which every motion would meet)
          if (!gif || e.status !== 400 || !e.message.startsWith("lottie:")) throw e;
          skipped.push({ name, message: e.message });
        }
      }
      const left = names.length - saved.length - skipped.length;
      // (the ones left out of a GIF 내보내기: the toast says why of the first, and is gone in 2 s; the notice below says how
      // many, and stays till it is closed. When every one was left out there is only the toast)
      if (skipped.length) toast(`GIF로 만들지 못해 건너뛴 모션 ${skipped.length}개: ${motionLabel(skipped[0].name)} — ${skipped[0].message}`);
      const leftOut = [...(left ? [`생성되지 않은 ${left}개는 뺐습니다`] : []),
                        ...(skipped.length ? [`GIF로 만들지 못한 ${skipped.length}개는 건너뛰었습니다`] : [])];
      // (where they went in a notice: pressed, the folder in the Finder)
      if (saved.length) noteSaved(`${gif ? "GIF" : "Lottie"} ${saved.length}개를 저장했습니다${leftOut.length ? ` (${leftOut.join(", ")})` : ""}`,
                                  saved[0].folder);
      else if (!skipped.length) toast("내보낼 수 있는 모션이 없습니다");
    } catch (e) {
      toast("내보내지 못했습니다: " + e.message + (saved.length ? ` (${saved.length}개는 저장됨)` : ""));
    } finally {
      rigExporting = false;
      updatePickButtons();
    }
  }
  $("btn-export-picked").onclick = () => exportMotions([...rigChecked]);
  $("btn-export-picked-gif").onclick = () => exportMotions([...rigChecked], "gif");

  // 릴리즈: the picked motions made into the parts of every item, and the list the service reads them by, in a new
  // output/<YYYY-MM-DD_NN>/lottie-release (a server job, POST api/lottie-release; it has nothing to do with the avatar being
  // edited, which 「Lottie 내보내기」 is of). The server says first whether it can (POST api/lottie-release/check): a motion
  // it cannot release stops all of it, the note says which and why, and the ones that could go do not go alone. Then the
  // person confirms (it takes minutes) and the job is followed. Its progress is the server's message (「생성 n/m」, then
  // 「조립 n/m」): done and total start again in each part, so the button says the message and shows no bar.
  // Whatever stops it is told in the note (#release-note: it stays till it is closed or the next press), the toast only
  // says to read it: a person who waited minutes for a release looks at the screen long after a toast (1.8 s) is gone.
  async function releasePicked() {
    const names = [...rigChecked];
    if (rigReleasing || !names.length) return;  // (a press while it goes does nothing)
    const button = $("btn-release-picked"), started = performance.now();
    const post = (url) => fetchJson(url, { method: "POST", headers: { "Content-Type": "application/json" },
                                           body: JSON.stringify({ motions: names }) });
    // where it was when it stopped: "check" (nothing is started), "start" (the job asked for), "poll" (its progress asked for:
    // the job may go on without the page), then "report" (the job is over)
    let stage = "check";
    rigReleasing = true;
    noteBox("release-note", "");
    updatePickButtons();
    button.textContent = "Lottie 릴리즈 확인 중";
    try {
      const check = await post("api/lottie-release/check");
      const refused = [...(check.blocked || []), ...(check.unsupported || [])];  // (blocked first)
      if (refused.length) {
        noteBox("release-note", ["Lottie 릴리즈를 시작하지 않았습니다. 아래 모션은 릴리즈할 수 없습니다.",
          ...refused.map((r) => `- ${motionLabel(r.motion)} (${r.motion}): ${r.reason}`),
          "선택에서 빼고 다시 눌러 주세요."].join("\n"));
        return;
      }
      const toGenerate = check.toGenerate ?? check.items;  // (the items whose pieces the release makes first: they are the minutes; not told: all)
      if (!confirm(`Lottie 릴리즈를 시작할까요?\n모션 ${names.length}개를 모든 아이템 ${check.items}개(이 중 생성이 필요한 아이템 ${toGenerate}개)의 파츠 Lottie로 만듭니다.` +
                   (check.unsupportedItems ? `\n릴리즈하지 않는 아이템 ${check.unsupportedItems}개는 목록에 적기만 합니다.` : "") +
                   (toGenerate ? "\n몇 분 걸립니다." : "\n생성은 필요 없고 목록과 파일만 만듭니다."))) return;
      stage = "start";
      let job = await post("api/lottie-release");
      stage = "poll";
      button.textContent = `Lottie 릴리즈 중 · ${job.message || "대기 중"}`;
      for (;;) {  // (as pollJob: asked at once, then every 0.7 s)
        job = await fetchJson(`api/jobs/${job.id}`);
        if (job.state === "done" || job.state === "failed") break;
        button.textContent = `Lottie 릴리즈 중 · ${job.message || "대기 중"}`;
        await new Promise((r) => setTimeout(r, 700));
      }
      stage = "report";
      reportTiming("job release", performance.now() - started, { state: job.state });
      if (job.state === "done") {
        const { summary, folder } = job.result;
        // (an item whose pieces could not be made is listed as it is in the release's list: how many items, not how many motions)
        const left = new Set((summary.failed || []).map((f) => `${f.slot}/${f.item}`)).size;
        // (the folder, not the release inside it: what POST api/export/reveal opens)
        noteSaved(`Lottie 릴리즈 ${(summary.motions || names).length}개 모션을 저장했습니다${left ? ` (생성 못 한 아이템 ${left}개)` : ""}`, folder);
      } else {
        // (the server says 「실패: …」)
        noteBox("release-note", "Lottie 릴리즈를 하지 못했습니다: " + (job.message || "").replace(/^실패: /, ""));
        toast("Lottie 릴리즈를 하지 못했습니다. 이유는 위 안내를 보세요");
      }
      // (the job made pieces: the cards of this avatar that waited for them play now. The release is over and saved, or
      // it failed in its own words above: a page that cannot be drawn again is no release that failed, it goes to the console)
      try {
        await refreshManifest();
        if (mode === "motion") renderMotion().catch((e) => console.error("release: the cards were not drawn again after the release", e));  // (not waited for)
      } catch (e) { console.error("release: the pieces list was not read again after the release", e); }
    } catch (e) {
      if (stage === "poll") {  // (the job is the server's: it may still run, write the folder, and no notice comes)
        noteBox("release-note", "진행 상태를 받지 못했습니다. 릴리즈는 서버에서 계속 돌 수 있습니다. " +
                                "끝나도 저장 알림이 뜨지 않으니 잠시 뒤 출력 폴더를 확인해 주세요.");
        toast("진행 상태를 받지 못했습니다. 위 안내를 보세요");
      } else {
        // (the check failed: no job was asked for yet; any later answer of the server is a release that did not go)
        const how = stage === "check" ? "시작하지" : "하지";
        noteBox("release-note", `Lottie 릴리즈를 ${how} 못했습니다: ${e.message}`);
        toast(`Lottie 릴리즈를 ${how} 못했습니다. 이유는 위 안내를 보세요`);
      }
    } finally {
      rigReleasing = false;
      updatePickButtons();
    }
  }
  $("btn-release-picked").onclick = releasePicked;
  $("btn-release-note-close").onclick = () => noteBox("release-note", "");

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
