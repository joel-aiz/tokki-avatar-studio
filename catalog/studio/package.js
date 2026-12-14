// Avatar Studio (패키지: the engine built for iOS and Android).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 패키지 tab
  // (tools/engine_package.py as a job, POST api/engine-package): the engine built for iOS and Android and collected
  // into one folder; the bar a step at a time (item by item within the bundle), the builds' last lines under it
  const PACKAGE_PLATFORMS = { ios: "iOS", android: "Android" };
  const megabytes = (bytes) => bytes >= 1e6 ? (bytes / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(bytes / 1e3)) + " KB";
  async function renderPackageTab() {
    $("package-offline").hidden = SERVER;
    if (!SERVER) return;
    followGoingPackage();
    let made;
    try { made = await fetchJson("api/engine-package"); } catch (e) { noteBox("package-fail", "패키지를 읽지 못했습니다: " + e.message); return; }
    $("package-path").textContent = made.path;
    // the designer motions put into the release on the 모션 tab (the bundle holds them), and the ones marked but left out
    const released = made.released || [], leftOut = made.leftOut || [];
    $("package-user-motions").textContent = (released.length
      ? `엔진에 넣을 디자이너 모션 ${released.length}개: ${released.map((m) => m.label).join(", ")}`
      : "엔진에 넣을 디자이너 모션이 없습니다. 모션 탭에서 릴리즈에 넣으세요")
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
      toast("패키지를 만들었습니다");
    } catch (e) {
      noteBox("package-fail", "패키지를 만들지 못했습니다: " + e.message);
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
    } catch (e) { noteBox("package-fail", "패키지를 시작하지 못했습니다: " + e.message); }
  };
