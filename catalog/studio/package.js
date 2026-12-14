// Avatar Studio (릴리즈: the motions tagged 릴리즈 released of every item, and the engine built for iOS and Android).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 릴리즈 tab: 모션 릴리즈
  // The motions tagged 릴리즈 on the 아바타 tab (manifest "stage"), as its cards on the avatar being edited (motion.js
  // motionCard): each picked, the ones newly tagged picked as they come; released of every face and every item as the
  // format picked says. Lottie: the parts Lottie of every item and the list the service reads them by, in a new
  // output/<YYYY-MM-DD_NN>/lottie-release (a server job, POST api/lottie-release; the server says first whether it can,
  // POST api/lottie-release/check: a motion it cannot release stops all of it, the note says which and why, and the
  // person confirms, it takes minutes). 데이터: the engine's data of every item, in a new output/<YYYY-MM-DD_NN>/data
  // (POST api/export/data {"all": true}: engine_bundle.py --all). The job is followed; its progress is the server's
  // message, so the button says the message and shows no bar. Whatever stops it is told in the note (#release-note: it
  // stays till it is closed or the next press), the toast only says to read it: a person who waited minutes for a
  // release looks at the screen long after a toast (1.8 s) is gone.
  const releaseChecked = new Set(), releaseSeen = new Set();  // picked; listed before (a motion newly tagged comes picked)
  let releasing = false, releaseFormat = "lottie", releaseToken = 0;
  const releaseNames = () => Object.keys(manifest?.motions || {}).filter((n) => manifest.motions[n].stage === "release");
  function updateReleaseButtons() {
    const names = releaseNames(), picked = names.filter((n) => releaseChecked.has(n));
    const all = $("release-all");
    all.disabled = !names.length;
    all.checked = names.length > 0 && picked.length === names.length;
    all.indeterminate = !all.checked && picked.length > 0;
    $("release-count").textContent = names.length ? `${picked.length}/${names.length}개 선택` : "";
    if (!releasing) $("btn-release-picked").textContent = picked.length ? `릴리즈 (${picked.length})` : "릴리즈";
    $("btn-release-picked").disabled = !picked.length || releasing;
    $("release-format").querySelectorAll("button").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.dataset.format === releaseFormat));
      b.disabled = releasing;
    });
  }
  async function renderReleaseCards() {
    const token = ++releaseToken, cards = $("release-cards");
    cards.querySelectorAll(".frame").forEach(destroyAvatar);
    if (!manifest) { try { await refreshManifest(); } catch { /* listed empty */ } }
    if (token !== releaseToken) return;
    const names = releaseNames();
    for (const n of names) if (!releaseSeen.has(n)) { releaseSeen.add(n); releaseChecked.add(n); }
    for (const n of [...releaseChecked]) if (!names.includes(n)) releaseChecked.delete(n);
    const sel = selection, items = selectedItems(sel);
    const face = selectedItemId("faceexpression", sel) || "";
    const faceOk = FACE_PREFIXES.some((p) => face.startsWith(p));
    const ready = (name) => faceOk && items.every(([slot, item]) => itemReady(slot, item).has(name));
    const built = names.map((name) => {
      const b = motionCard(name, { playable: ready(name), checked: releaseChecked.has(name), onCheck: (on) => {
        on ? releaseChecked.add(name) : releaseChecked.delete(name);
        updateReleaseButtons();
      } });
      b.card.onclick = () => { if (!releasing) b.toggle(); };
      return b;
    });
    cards.replaceChildren(...built.map((b) => b.card));
    updateReleaseButtons();
    await drawMotionThumbs(built, sel, () => token === releaseToken && mode === "package");
  }
  $("release-all").onchange = (e) => {
    releaseNames().forEach((n) => (e.target.checked ? releaseChecked.add(n) : releaseChecked.delete(n)));
    $("release-cards").querySelectorAll(".card").forEach((card) => {
      const input = card.querySelector(".pick input");
      if (input) { input.checked = e.target.checked; card.classList.toggle("checked", e.target.checked); }
    });
    updateReleaseButtons();
  };
  $("release-format").querySelectorAll("button").forEach((b) => b.onclick = () => {
    releaseFormat = b.dataset.format;
    noteBox("release-note", "");
    updateReleaseButtons();
  });
  async function releasePicked() {
    const listed = new Set(releaseNames()), names = [...releaseChecked].filter((n) => listed.has(n));  // (in the order picked)
    if (releasing || !names.length) return;  // (a press while it goes does nothing)
    const lottieFormat = releaseFormat === "lottie", what = lottieFormat ? "Lottie 릴리즈" : "데이터 릴리즈";
    const button = $("btn-release-picked"), started = performance.now();
    const post = (url, body) => fetchJson(url, { method: "POST", headers: { "Content-Type": "application/json" },
                                                 body: JSON.stringify(body) });
    // where it was when it stopped: "check" (nothing is started), "start" (the job asked for), "poll" (its progress asked for:
    // the job may go on without the page), then "report" (the job is over)
    let stage = "check";
    releasing = true;
    noteBox("release-note", "");
    updateReleaseButtons();
    button.textContent = `${what} 확인 중`;
    try {
      let job;
      if (lottieFormat) {
        const check = await post("api/lottie-release/check", { motions: names });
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
        job = await post("api/lottie-release", { motions: names });
      } else {
        if (!confirm(`데이터 릴리즈를 시작할까요?\n모션 ${names.length}개를 엔진이 읽는 데이터(모든 아이템)로 만듭니다. 1~2분 걸립니다.`)) return;
        stage = "start";
        job = await post("api/export/data", { all: true, motions: names });
      }
      stage = "poll";
      button.textContent = `${what} 중 · ${job.message || "대기 중"}`;
      for (;;) {  // (as pollJob: asked at once, then every 0.7 s)
        job = await fetchJson(`api/jobs/${job.id}`);
        if (job.state === "done" || job.state === "failed") break;
        button.textContent = `${what} 중 · ${job.message || "대기 중"}`;
        await new Promise((r) => setTimeout(r, 700));
      }
      stage = "report";
      reportTiming("job release", performance.now() - started, { state: job.state, format: releaseFormat });
      if (job.state === "done" && lottieFormat) {
        const { summary, folder } = job.result;
        // (an item whose pieces could not be made is listed as it is in the release's list: how many items, not how many motions)
        const left = new Set((summary.failed || []).map((f) => `${f.slot}/${f.item}`)).size;
        // (the folder, not the release inside it: what POST api/export/reveal opens)
        noteSaved(`Lottie 릴리즈 ${(summary.motions || names).length}개 모션을 저장했습니다${left ? ` (생성 못 한 아이템 ${left}개)` : ""}`, folder);
      } else if (job.state === "done") {
        const { leftOut, notRigged, folder } = job.result;
        const left = [...(leftOut.length ? [`엔진이 아직 재생하지 못하는 모션 ${leftOut.length}개는 뺐습니다: ${leftOut.map((l) => motionLabel(l.motion)).join(", ")}`] : []),
                      ...(notRigged.length ? [`만들지 못한 아이템 ${notRigged.length}개`] : [])];
        noteSaved(`데이터 릴리즈 ${names.length - leftOut.length}개 모션을 저장했습니다${left.length ? ` (${left.join(" · ")})` : ""}`, folder);
      } else {
        // (the server says 「실패: …」)
        noteBox("release-note", `${what}를 하지 못했습니다: ` + (job.message || "").replace(/^실패: /, ""));
        toast(`${what}를 하지 못했습니다. 이유는 위 안내를 보세요`);
      }
      // (a Lottie release made pieces: the cards of this avatar that waited for them play now. The release is over and
      // saved, or it failed in its own words above: a page that cannot be drawn again is no release that failed, it goes
      // to the console)
      try {
        await refreshManifest();
        if (mode === "package") renderReleaseCards().catch((e) => console.error("release: the cards were not drawn again after the release", e));  // (not waited for)
      } catch (e) { console.error("release: the pieces list was not read again after the release", e); }
    } catch (e) {
      if (stage === "poll") {  // (the job is the server's: it may still run, write the folder, and no notice comes)
        noteBox("release-note", "진행 상태를 받지 못했습니다. 릴리즈는 서버에서 계속 돌 수 있습니다. " +
                                "끝나도 저장 알림이 뜨지 않으니 잠시 뒤 출력 폴더를 확인해 주세요.");
        toast("진행 상태를 받지 못했습니다. 위 안내를 보세요");
      } else {
        // (the check failed: no job was asked for yet; any later answer of the server is a release that did not go)
        const how = stage === "check" ? "시작하지" : "하지";
        noteBox("release-note", `${what}를 ${how} 못했습니다: ${e.message}`);
        toast(`${what}를 ${how} 못했습니다. 이유는 위 안내를 보세요`);
      }
    } finally {
      releasing = false;
      updateReleaseButtons();
    }
  }
  $("btn-release-picked").onclick = releasePicked;
  $("btn-release-note-close").onclick = () => noteBox("release-note", "");

  // ---------------------------------------------------------------- 릴리즈 tab: 엔진 빌드
  // (tools/engine_package.py as a job, POST api/engine-package): the engine built for iOS and Android and collected
  // into one folder; the bar a step at a time (item by item within the bundle), the builds' last lines under it
  const PACKAGE_PLATFORMS = { ios: "iOS", android: "Android" };
  const megabytes = (bytes) => bytes >= 1e6 ? (bytes / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(bytes / 1e3)) + " KB";
  // 엔진 빌드 is shown only when the server was started for it (window.AVATAR_ENGINE_BUILD, app-mode.js: ./studio.sh
  // --engine-build or AVATAR_ENGINE_BUILD=1 in .env.local; never in the app); else the tab is the motions' release alone
  const ENGINE_BUILD = window.AVATAR_ENGINE_BUILD === true;
  async function renderPackageTab() {
    $("package-offline").hidden = SERVER;
    $("release-engine").hidden = !ENGINE_BUILD;
    if (!SERVER) return;
    renderReleaseCards().catch((e) => console.error("release: the cards were not drawn", e));
    if (!ENGINE_BUILD) return;
    followGoingPackage();
    let made;
    try { made = await fetchJson("api/engine-package"); } catch (e) { noteBox("package-fail", "패키지를 읽지 못했습니다: " + e.message); return; }
    $("package-path").textContent = made.path;
    // the designer motions tagged 릴리즈 on the 아바타 tab (the bundle holds them), and the ones tagged but left out
    const released = made.released || [], leftOut = made.leftOut || [];
    $("package-user-motions").textContent = (released.length
      ? `엔진에 넣을 디자이너 모션 ${released.length}개: ${released.map((m) => m.label).join(", ")}`
      : "엔진에 넣을 디자이너 모션이 없습니다. 움직임 > 아바타의 「태깅」에서 릴리즈로 표시하세요")
      + (leftOut.length ? ` · 빠지는 모션: ${leftOut.map((m) => `${m.label}(${m.why})`).join(", ")}` : "");
    const when = (t) => new Date(t * 1000).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
    const took = (s) => s >= 60 ? `${Math.floor(s / 60)}분 ${s % 60}초` : `${s}초`;
    $("package-result").innerHTML = Object.keys(PACKAGE_PLATFORMS).filter((p) => made.platforms[p]).map((p) => {
      const m = made.platforms[p];
      const about = [when(m.at), m.commit && `커밋 ${m.commit}`, `아이템 ${m.items}개`,
                     m.userMotions && `디자이너 모션 ${m.userMotions.length}개`, took(m.seconds),
                     m.model && (m.modelFile ? "연기 모델 사용(파일 포함)" : "연기 모델 사용(모델 파일은 앱에서 따로)")].filter(Boolean);
      return `<section class="package-platform"><h3>${PACKAGE_PLATFORMS[p]}</h3><div class="note" style="margin:0">${esc(about.join(" · "))}</div>
        <table>${m.files.map((f) => `<tr><td>${esc(p + "/" + f.path)}</td><td>${megabytes(f.bytes)}</td></tr>`).join("")}</table></section>`;
    }).join("") || `<div class="note">아직 만든 패키지가 없습니다.</div>`;
  }
  // a package job followed to its end. Started here, or found going when the tab is opened (a page opened again).
  let packageFollowing = null;
  async function followPackage(jobId) {
    if (packageFollowing === jobId) return;
    packageFollowing = jobId;
    const btn = $("btn-package"), box = $("package-progress");
    btn.disabled = true;
    box.hidden = false; box.classList.remove("failed");
    noteBox("package-fail", "");
    try {
      let logged = null;
      for (;;) {
        const now = await fetchJson(`api/jobs/${jobId}`);
        const pct = now.state === "done" ? 100 : Math.round((now.fraction ?? 0) * 100);
        $("package-bar").style.width = pct + "%";
        const step = now.state === "running" && now.step ? ` · ${Math.min(now.done + 1, now.total)}/${now.total} ${now.step}` : "";
        $("package-msg").textContent = { queued: "대기 중(다른 작업 뒤)", running: `빌드 중 ${pct}%`, done: "완료", failed: "실패" }[now.state] +
          step + (now.message !== now.step ? ` · ${now.message}` : "");
        const lines = now.log || [];
        if (lines.at(-1) !== logged) {  // the newest at the bottom, scrolled to it (the server keeps the last 200)
          logged = lines.at(-1);
          const log = $("package-log");
          log.textContent = lines.slice(-40).join("\n");
          log.scrollTop = log.scrollHeight;
        }
        if (now.state === "done") break;
        if (now.state === "failed") { box.classList.add("failed"); throw new Error(now.message); }
        await new Promise((r) => setTimeout(r, 1000));
      }
      toast("엔진을 빌드했습니다");
    } catch (e) {
      noteBox("package-fail", "엔진을 빌드하지 못했습니다: " + e.message);
    } finally {
      btn.disabled = false; packageFollowing = null;
      if (mode === "package") renderPackageTab();
    }
  }
  async function followGoingPackage() {  // a package this server is building: followed as if started here
    if (packageFollowing) return;
    let listed;
    try { listed = await fetchJson("api/jobs"); } catch { return; }
    const going = listed.find((j) => j.action === "package" && (j.state === "queued" || j.state === "running"));
    if (going) followPackage(going.id);
  }
  // the acting model is iOS's, and its file goes with the model (ticked with it: the model runs only with both; unticked
  // for an app that brings the file itself): a box is off and unticked without the one over it
  function packageModelBoxes(modelChanged) {
    const model = $("package-model"), file = $("package-model-file");
    model.disabled = !$("package-ios").checked;
    if (model.disabled) model.checked = false;
    file.disabled = !model.checked;
    if (file.disabled) file.checked = false;
    else if (modelChanged) file.checked = true;
  }
  $("package-ios").onchange = () => packageModelBoxes(false);
  $("package-model").onchange = () => packageModelBoxes(true);
  $("btn-package").onclick = async () => {
    const platforms = Object.keys(PACKAGE_PLATFORMS).filter((p) => $(`package-${p}`).checked);
    if (!platforms.length) { toast("만들 플랫폼을 고르세요"); return; }
    try {
      const job = await fetchJson("api/engine-package", { method: "POST", headers: { "Content-Type": "application/json" },
                                                         body: JSON.stringify({ platforms, model: $("package-model").checked,
                                                                                modelFile: $("package-model-file").checked }) });
      followPackage(job.id);
    } catch (e) { noteBox("package-fail", "엔진 빌드를 시작하지 못했습니다: " + e.message); }
  };
