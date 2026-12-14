// Avatar Studio (액팅: a script acted on the spot).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 액팅: a script acted on the spot
  // (POST api/acting: pipeline/acting.py makes the performance, the server stacks it like a motion)
  let actingSamples = [], acting = null, actingToken = 0;
  function scriptOf(text) {  // one line a line, all the character's (a talk between two is the 채팅 tab's)
    return { lines: text.split("\n").filter((l) => l.trim()).map((l) => ({ speaker: "bot", text: l })) };
  }
  // a sample list's options, each group under its heading: the ungrouped (short chats) first, then 드라마·연극 대본…
  const UNGROUPED_SAMPLES = "감정별 대화";
  function sampleOptions(samples) {
    const option = (s) => `<option value="${esc(s.id)}">${esc(s.title)}</option>`;
    const groupOf = (s) => s.group || UNGROUPED_SAMPLES;
    const groups = [...new Set(samples.map(groupOf))];
    return groups.map((g) =>
      `<optgroup label="${esc(g)}">${samples.filter((s) => groupOf(s) === g).map(option).join("")}</optgroup>`).join("");
  }
  const textOf = (script) => script.lines.map((l) => l.text).join("\n");
  async function loadActingSamples() {  // fresh each time the tab opens: samples are added as the acting grows
    let got;
    try { got = (await fetchJson("acting_samples.json", { cache: "no-store" })).samples || []; } catch { return; }
    const picked = $("acting-sample").value;
    actingSamples = got;
    $("acting-sample").innerHTML = `<option value="">대본을 고르세요</option>` + sampleOptions(actingSamples);
    $("acting-sample").value = actingSamples.some((s) => s.id === picked) ? picked : "";
    renderActingNeed();  // (생성 is off with no sample picked)
  }
  $("acting-sample").onchange = () => {  // picking a sample loads it at once
    const s = actingSamples.find((x) => x.id === $("acting-sample").value);
    if (s) $("acting-script").value = textOf(s);
    renderActingNeed();
  };
  // the face to act with: "" the avatar's own, or a face (인상 1-4) in place of it, in the same coloring
  let actingFace = "";
  function actingSelection() {
    if (!actingFace) return selection;
    const own = selectedItemId("faceexpression", selection) || "";
    const coloring = (own.match(/-(\d+)$/) || [])[1] || "01";
    const id = findItem("faceexpression", actingFace + coloring) ? actingFace + coloring : actingFace + "01";
    return { ...selection, faceexpression: id };
  }
  function renderActingFaces() {
    const choices = [["", "지금 아바타"], ...FACE_PREFIXES.map((p, i) => [p, `인상 ${i + 1}`])];
    $("acting-faces").innerHTML = choices.map(([p, label]) =>
      `<button type="button" data-face="${esc(p)}" aria-pressed="${p === actingFace}">${esc(label)}</button>`).join("");
    $("acting-faces").querySelectorAll("button").forEach((b) => b.onclick = () => {
      if (b.dataset.face === actingFace) return;
      actingFace = b.dataset.face;
      actingStop();
      acting = null;  // the new face's acting: made with the box's 생성
      actingNeed = "";  // it was about the other face
      $("acting-beats").innerHTML = ""; $("acting-now").hidden = true; actingStatus("");
      renderActing();
    });
  }
  // the models that act the 액팅 and 채팅 tabs (GET /api/models): which file reads the lines' feelings, in what format,
  // where it is; the writer of 새 대사 in the 액팅 tab. Asked each time a tab opens (a model may come up or go down)
  const MODEL_WHERE = { repo: "저장소", build: "build 폴더(저장소 밖)", outside: "저장소 밖" };
  // [the line shown: the role, the file's name, the format; the rest for the hover: its path and where that is, its
  // size, when it was made, the server's address]
  function modelLine(role, m, without) {
    if (!m || m.state === "none") return [`${role}: 없음 — ${without}`, ""];
    const at = m.url.replace(/^https?:\/\//, "");
    if (m.state === "down") return [`${role}: 응답 없음 — ${without}`, `주소 ${at}`];
    const line = [`${role}: ${m.name || "이름을 알 수 없는 모델"}`, m.format ? `${m.format} 형식` : ""].filter(Boolean).join(" · ");
    const more = [m.path && `경로 ${m.path}`, MODEL_WHERE[m.where] && `위치 ${MODEL_WHERE[m.where]}`,
                  m.size && `크기 ${(m.size / 1e9).toFixed(1)}GB`, m.modified && `만든 때 ${m.modified}`, `주소 ${at}`];
    return [line, more.filter(Boolean).join("\n")];
  }
  async function renderModels() {
    if (!SERVER) return;
    let models;
    try { models = await fetchJson("api/models"); } catch { return; }
    const acting = modelLine("연기 분류", models.acting, "단어 규칙으로 연기(아래 「엔진 불러오기」)");
    const writer = modelLine("대사 작성", models.writer, "새 대사 불가(./studio.sh --writer)");
    const show = (id, rows) => {
      $(id).textContent = rows.map((r) => r[0]).join("  |  ");  // (one line: the rest on the hover)
      $(id).title = rows.map((r) => [r[0], r[1]].filter(Boolean).join("\n")).join("\n\n");
    };
    show("acting-model", [acting, writer]);
    show("chat-model", [acting]);
    window.studioModels = models;  // tests/viewer_acting.js
    renderEngineLoad(models);
  }
  // 엔진 불러오기 (POST api/models/acting, tools/model_loader.py): with no acting model, a file to load on a llama-server
  // the studio starts (a path, or one of the files found in tokki-models and build/models); one loaded here may be
  // replaced. A model the studio was started with (./studio.sh --model) is only shown. Loading: asked again until done.
  let engineFormOpen = false, enginePoll = null, engineWas = null;
  function renderEngineLoad(models) {
    const load = models.load || { state: "idle", found: [] }, acting = models.acting || {};
    const on = acting.state === "on";
    if (engineWas === "loading" && load.state !== "loading") toast(on && load.state === "idle" ? "엔진을 불러왔습니다" : "엔진을 불러오지 못했습니다");
    engineWas = load.state;
    const base = (p) => (p || "").split("/").pop();
    for (const id of ["acting-engine", "chat-engine"]) {
      const box = $(id);
      const bits = [];
      if (load.state === "loading") {
        bits.push(`<span class="engine-state">엔진을 불러오는 중… ${esc(base(load.model))}${load.adapter ? ` + ${esc(base(load.adapter))}` : ""}</span>`);
      } else {
        if (load.state === "failed") bits.push(`<span class="engine-state failed">불러오지 못했습니다: ${esc(load.message || "")}</span>`);
        else if (!on) bits.push(`<span class="engine-state">연기 엔진이 없습니다</span>`);
        if (!on || load.owned) {
          bits.push(`<button type="button" class="engine-open" aria-expanded="${engineFormOpen}">${on ? "다른 엔진 불러오기" : "엔진 불러오기"}</button>`);
        }
        if (engineFormOpen && (!on || load.owned)) bits.push(engineForm(id, load));
      }
      box.innerHTML = bits.join("");
      box.hidden = !bits.length;
      box.querySelector(".engine-open")?.addEventListener("click", () => { engineFormOpen = !engineFormOpen; renderEngineLoad(models); });
      const form = box.querySelector("form");
      if (form) {
        form.querySelector(".engine-cancel").onclick = () => { engineFormOpen = false; renderEngineLoad(models); };
        form.onsubmit = (e) => { e.preventDefault(); loadEngine(form); };
      }
    }
    clearTimeout(enginePoll);
    if (load.state === "loading") enginePoll = setTimeout(renderModels, 1500);
  }
  function engineForm(id, load) {
    const files = load.found || [];
    const options = (adapter) => files.filter((f) => f.adapter === adapter)
      .map((f) => `<option value="${esc(f.path)}">${esc(f.name)} · ${(f.size / 1e9).toFixed(1)}GB</option>`).join("");
    const last = load.state === "failed" ? load : {};
    return `<form autocomplete="off">` +
      `<input type="text" name="model" list="${id}-models" placeholder="모델 파일(.gguf) 경로 또는 이름" value="${esc(last.model || "")}" aria-label="모델 파일" required>` +
      `<datalist id="${id}-models">${options(false)}</datalist>` +
      `<input type="text" name="adapter" list="${id}-adapters" placeholder="어댑터(.gguf, 없으면 비움)" value="${esc(last.adapter || "")}" aria-label="어댑터 파일">` +
      `<datalist id="${id}-adapters">${options(true)}</datalist>` +
      `<button type="submit" class="primary"${load.server ? "" : " disabled"}>불러오기</button><button type="button" class="engine-cancel">취소</button>` +
      `<span class="note" style="margin:0">${load.server ? "tokki-models와 build/models에서 찾은 파일을 고르거나 경로를 적습니다. 스튜디오를 끄면 엔진도 꺼집니다"
        : "llama-server가 없습니다. .env.local의 LLAMA_SERVER나 MODEL_PATH를 정합니다"}</span></form>`;
  }
  async function loadEngine(form) {
    const model = form.elements.model.value.trim(), adapter = form.elements.adapter.value.trim();
    try {
      await fetchJson("api/models/acting", { method: "POST", headers: { "Content-Type": "application/json" },
                                             body: JSON.stringify({ model, adapter }) });
      engineFormOpen = false;
    } catch (e) { toast("엔진을 불러오지 못했습니다: " + e.message); return; }
    renderModels();
  }
  function renderActing() {
    $("acting-offline").hidden = SERVER;
    renderModels();
    actingStop();  // (back on the tab: stopped, 시작 plays it)
    $("btn-acting-play").disabled = true;  // until the acting is made (renderActingNeed)
    const face = actingFace ? ` · 인상 ${FACE_PREFIXES.indexOf(actingFace) + 1} 얼굴` : "";
    $("current").innerHTML = `액팅 · <b>${esc(avatarLabel())}</b>${esc(face)}`;
    renderActingFaces();
    renderActingNeed();
    loadActingSamples();
    if (acting) playActing(); else drawAvatar($("frame"), actingSelection(), { animate: false, emoji: false });
  }
  // what the acting needs made: every item's static fragment and the face rigged to talk (studio_server.unmade_items),
  // then the acting itself (POST api/acting) of the script picked. The box's 모두 생성 makes both (the talk first, as a
  // job, then the acting); off while no sample is picked. 시작 plays the acting made, its lines in turn, and turns
  // into 중지 (red) till it ends; a line clicked plays that line alone
  let actingNeed = "";  // the last acting's trouble (items left out, or no acting at all)
  let actingBusy = false;  // an acting being made
  let actingWriting = false;  // 새 대사: the lines being written by the model
  let actingAfterJob = false;  // the acting to make once the job making the items is done
  let actingKey = "";  // what the acting made was made of (the avatar, the script, the streaming)
  let actingFailedKey = "";  // what the last 모두 생성 that failed was for (its lines say 생성 실패 while it stays so)
  let actingRunning = false;  // 시작 playing the lines in turn
  let actingSolo = null;  // the frame a line clicked alone stops at
  const actingKeyNow = () => JSON.stringify([effectiveSelection(actingSelection()), $("acting-script").value,
                                             $("acting-stream").checked && $("acting-cps").value]);
  const actingFresh = () => !!acting && actingKey === actingKeyNow();
  const LIVE_REFERENCE = ["talk", "smile", "angry", "cry", "shy", "surprised", "tease", "wave", "think", "hop", "scared", "celebrate"];
  function actingUnmade(sel) {
    return selectedItems(sel).filter(([s, i]) => {
      const e = manifest?.items?.[rigKey(s, i)];
      if (!e || e.error || !e.static) return true;
      return s === "faceexpression" && !LIVE_REFERENCE.some((m) => e.motions?.[m]?.own);
    });
  }
  const actingFaceOk = (sel) => FACE_PREFIXES.some((p) => (selectedItemId("faceexpression", sel) || "").startsWith(p));
  async function renderActingNeed() {
    const box = $("acting-need"), play = $("btn-acting-play");
    play.disabled = true;
    if (!SERVER) { box.hidden = $("acting-items").hidden = true; return; }
    if (!manifest) { try { await refreshManifest(); } catch { box.hidden = $("acting-items").hidden = true; return; } }
    const sel = actingSelection(), items = selectedItems(sel);
    $("acting-items").hidden = false;
    $("acting-items").innerHTML = statusChips(items);
    const unmade = actingUnmade(sel), faceOk = actingFaceOk(sel), fresh = actingFresh();
    const picked = !!$("acting-sample").value;
    const errors = unmade.filter(([s, i]) => manifest.items?.[rigKey(s, i)]?.error).length;
    const busy = rigJob && (rigJob.state === "queued" || rigJob.state === "running");
    box.hidden = faceOk && !unmade.length && fresh && !busy && !actingBusy && !actingNeed && !actingWriting;
    $("acting-need-text").textContent = actingWriting ? "온디바이스 모델이 대사를 쓰는 중입니다. 끝나면 연기까지 만듭니다."
      : actingBusy ? "연기를 만드는 중입니다. 끝나면 시작할 수 있습니다."
      : !faceOk ? "이 얼굴은 연기할 수 없습니다. 위의 얼굴에서 인상 1~4를 골라 보세요."
      : !picked ? "대본을 고르면 생성할 수 있습니다."
      : unmade.length ? (manifest.previousFormat
        ? `저장소 형식이 바뀌어 아이템 ${unmade.length}개를 다시 생성해야 연기를 시작할 수 있습니다.`
        : `생성이 필요한 아이템이 ${unmade.length}개${errors ? ` (오류 ${errors}개 포함)` : ""} 있어 연기를 시작할 수 없습니다. 생성하면 연기까지 만들어 시작할 수 있습니다.`)
      : !fresh ? (acting ? "대본이나 얼굴이 바뀌었습니다. 연기를 다시 생성하면 시작할 수 있습니다."
                         : "연기를 생성하면 시작할 수 있습니다.")
      : actingNeed;
    needBusy("acting-need", actingAfterJob ? "끝나면 연기까지 만듭니다." : "끝나면 다시 생성할 수 있습니다.");
    $("btn-acting-gen").hidden = !!busy || actingBusy || actingWriting || !faceOk || (!unmade.length && fresh);
    $("btn-acting-gen").disabled = !picked;
    $("btn-acting-reset").hidden = !!busy || actingBusy || actingWriting || !faceOk;
    $("btn-acting-reset").disabled = items.every(([s, i]) => !manifest.items?.[rigKey(s, i)]);  // nothing made yet
    play.disabled = !actingRunning && (!fresh || !!busy || actingBusy);
    if (!fresh) renderPendingLines(actingBusy || (busy && actingAfterJob) ? "생성 중"  // the lines picked, and where
      : actingFailedKey === actingKeyNow() ? "생성 실패" : "");                         // their acting is
  }
  $("btn-acting-gen").onclick = () => {
    const sel = actingSelection();
    if (!$("acting-sample").value || !actingFaceOk(sel)) return;
    actingFailedKey = "";
    if (actingUnmade(sel).length) {  // the items first (a job), then the acting (pollJob)
      actingAfterJob = true;
      renderPendingLines("생성 중");
      startJob({ motions: ["talk"], sel });
    } else makeActing();
  };
  $("btn-acting-reset").onclick = () => deleteMotions(Object.keys(manifest.motions || {}), { sel: actingSelection() });
  function actingStatus(text) { $("acting-progress").hidden = !text; $("acting-msg").textContent = text || ""; }
  // 시작 <-> 중지: the lines in turn from the first, or stopped
  function actingStop() {
    actingRunning = false; actingSolo = null;
    const btn = $("btn-acting-play");
    btn.textContent = "시작"; btn.classList.remove("stop");
    if (mode === "acting") { const a = currentPlayer(); if (a && acting) { a.pause(); rigPaused = true; $("btn-play").textContent = "▶"; } }
  }
  $("btn-acting-play").onclick = () => {
    if (actingRunning) { actingStop(); renderActingNeed(); return; }
    const a = currentPlayer();
    if (!actingFresh() || !a) return;
    actingRunning = true; actingSolo = null;
    $("btn-acting-play").textContent = "중지"; $("btn-acting-play").classList.add("stop");
    a.loop = $("loop").checked;
    a.goToAndPlay(0, true);
    rigPaused = false; $("btn-play").textContent = "❚❚";
  };
  // the acting of the script picked, made (the items are made already): shown stopped at its start, for 시작
  async function makeActing() {
    const script = scriptOf($("acting-script").value);
    if (!script.lines.length) { toast("대사를 입력하세요"); return; }
    const sel = actingSelection();
    const face = selectedItemId("faceexpression", sel) || "";
    if (!actingFaceOk(sel)) { toast("인상 1~4 얼굴만 연기할 수 있습니다: 위의 얼굴에서 골라 보세요"); return; }
    if (actingUnmade(sel).length) { renderActingNeed(); return; }  // the box: what to make first
    const token = ++actingToken, key = actingKeyNow();
    actingStop();
    actingBusy = true;
    renderActingNeed();
    try {  // (the box says it is being made, the lines 생성 중)
      actingStatus("");
      const res = await fetchJson("api/acting", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ selection: effectiveSelection(sel), script,
          ...($("acting-stream").checked ? { stream: { cps: Number($("acting-cps").value) } } : {}) }) });
      if (token !== actingToken) return;
      if (!res.lottie) throw new Error(`생성된 조각이 없는 아이템이 ${res.missing.length}개 있습니다`);
      acting = { ...res, background: resolveAvatar(sel).background };
      actingKey = key;
      actingNeed = res.missing.length ? `조각이 없는 아이템 ${res.missing.length}개는 연기에서 빠졌습니다` : "";
      rigPaused = true;  // 시작 plays it
      if (res.model) actingStatus("연기 분류 모델의 판정으로 연기했습니다");  // (the word rules: no note, as before)
      renderBeats(true);
      playActing();
      window.studioActingFace = face;  // tests/viewer_acting.js
      window.studioActingReady = (window.studioActingReady || 0) + 1;
    } catch (e) {
      actingStatus("");
      actingNeed = "연기를 만들지 못했습니다: " + e.message;
      actingFailedKey = key;
    } finally {
      actingBusy = false;
      if (token === actingToken) {  // the box (and 시작) as the store is now
        try { await refreshManifest(); } catch { /* keep the old one */ }
      }
      renderActingNeed();
    }
  }
  // the acting made goes stale as the script, the sample or the streaming changes: the box says to make it again
  $("acting-script").addEventListener("input", () => renderActingNeed());
  $("acting-stream").addEventListener("change", () => renderActingNeed());
  $("acting-cps").addEventListener("change", () => renderActingNeed());
  // 새 대사: the on-device model writes a new dialogue on the picked sample's theme (POST api/acting/write), the
  // classifier's labels as tags in it; it goes in the script and its acting is made (시작 plays it)
  $("btn-acting-write").onclick = async () => {
    const sample = $("acting-sample").value;
    if (!sample || !SERVER) return;
    $("btn-acting-write").disabled = true;
    actingWriting = true; actingNeed = "";
    renderActingNeed();  // (the bar says the lines are being written)
    try {
      const res = await fetchJson("api/acting/write", { method: "POST", headers: { "Content-Type": "application/json" },
                                                        body: JSON.stringify({ sample }) });
      $("acting-script").value = textOf(res);
      window.studioActingWritten = res;  // tests/viewer_acting.js
      toast(res.tagged ? "새 대사를 썼습니다 (감정 태그: 분류 모델)" : "새 대사를 썼습니다 (분류 모델이 없어 태그 없이: 단어로 연기)");
      actingWriting = false;
      $("btn-acting-gen").onclick();  // its acting made (the items first, if any), for 시작
    } catch (e) {
      actingNeed = "대사를 쓰지 못했습니다: " + e.message;
      toast(actingNeed);  // (the bar may have more to say first: what to make)
    } finally {
      actingWriting = false;
      $("btn-acting-write").disabled = false;
      renderActingNeed();
    }
  };
  // the script's lines before its acting is made: its sentences as the actor splits them (acting.parse_line: tags out,
  // at . ? ! … ~), with nothing at their end till 모두 생성 is pressed, then 생성 중, or 생성 실패 if it failed
  const actingSentences = (text) => text.split("\n").flatMap((l) =>
    (l.replace(/\[[^\]]*\]/g, "").match(/[^.?!…~\n]+[.?!…~\n]*|[.?!…~\n]+/g) || []).map((s) => s.trim())
      .filter((s) => /[^.?!…~\s]/.test(s)));
  function renderPendingLines(state) {
    const list = $("acting-beats");
    list.dataset.kind = "pending";
    list.innerHTML = actingSentences($("acting-script").value).map((s) =>
      `<li class="bot${state ? " pending" : ""}${state === "생성 실패" ? " failed" : ""}"><span class="who">캐릭터</span>` +
      `<span class="text">${esc(s)}</span><span class="emo">${state}</span><span class="at"></span></li>`).join("");
  }
  // the acting's lines, each with how it is acted and when; reveal: the 생성 중 turning into that line by line
  function renderBeats(reveal = false) {
    setTimeout(markBeatChecks);  // (after the list below is drawn)
    const fps = acting.lottie.fr;
    const emo = (b) => `${acting.emotions[b.emotion] || b.emotion} ${Math.round(b.intensity * 100)}%`;
    // under it, what the model said of the sentence and the recipe it was matched to (a line's "acted", its "label")
    const words = actingWords(), detail = new Map();
    (acting.lines || []).forEach((line, n, lines) => {
      const next = lines[n + 1], acted = line.acted || [];
      const own = acting.beats.filter((b) => b.start >= line.t0 - 1e-6 && (!next || b.start < next.t0));
      if (own.length !== acted.length) return;  // (a line acted in short: its sentences are not the list's)
      own.forEach((b, k) => {
        const said = line.label?.beats?.find((x) => x.n === k + 1);
        detail.set(b, [said && `모델 · ${modelBeat(said, words)}`, acted[k].face && `레시피 · ${recipeText(acted[k], words)}`,
                       actedRow({ acted: [acted[k]] }, words).replace("①", "")].filter(Boolean).join(" → "));
      });
    });
    $("acting-beats").dataset.kind = "beats";
    $("acting-beats").innerHTML = acting.beats.map((b, i) =>
      `<li class="${b.speaker}${reveal ? " pending" : ""}" data-i="${i}"><span class="who">캐릭터</span>` +
      `<span class="text">${esc(b.text)}</span>` +
      `<span class="emo">${reveal ? "생성 중" : esc(emo(b))}</span>` +
      `<span class="at">${reveal ? "" : `${b.start.toFixed(1)}s`}</span>` +
      `<span class="detail">${reveal ? "" : esc(detail.get(b) || "")}</span></li>`).join("");
    if (reveal) $("acting-beats").querySelectorAll("li").forEach((li, i) => setTimeout(() => {
      const b = acting.beats[i];
      if (!b || !li.isConnected) return;
      li.classList.remove("pending");
      li.querySelector(".emo").textContent = emo(b);
      li.querySelector(".at").textContent = `${b.start.toFixed(1)}s`;
      li.querySelector(".detail").textContent = detail.get(b) || "";
    }, 90 * (i + 1)));
    $("acting-beats").querySelectorAll("li").forEach((li) => {
      li.onclick = () => {
        const a = currentPlayer();
        if (!a) return;
        const b = acting.beats[Number(li.dataset.i)];  // that line alone: from its start, stopped at its end
        actingStop();
        actingSolo = Math.ceil((b.end + 0.3) * fps);
        a.goToAndPlay(Math.floor(b.start * fps), true);
        rigPaused = false; $("btn-play").textContent = "❚❚";
      };
    });
  }
  // the line being said at t, in the box under the character's feet: what has come in (a streamed answer arrives a
  // few characters at a time) and, in bold, what has been said of it. One sentence at a time, the list's one being
  // acted (the line's beat last begun by t): a line of several sentences ran on in the box, and how it is acted is
  // the list's to say, not the box's
  const actingWords = () => ({ emotions: acting.emotions || {}, gestures: acting.gestures || {}, marks: acting.marks || {},
                               acts: acting.acts || {}, cues: {}, minP: acting.minP || {} });
  function showCaption(t) {
    const lines = acting.lines || [];
    const box = $("acting-now");
    const line = [...lines].reverse().find((l) => l.t0 <= t);
    box.hidden = !line;
    if (!line) return;
    const next = lines[lines.indexOf(line) + 1];
    const arrived = line.cps ? Math.min(line.text.length, Math.floor((t - line.t0) * line.cps)) : line.text.length;
    let said = 0, from = 0, to = line.text.length;  // (the sentence shown: line.text[from:to])
    const own = acting.beats.filter((b) => b.start >= line.t0 - 1e-6 && (!next || b.start < next.t0));
    let at = 0;
    for (const [k, b] of own.entries()) {
      const i = line.text.indexOf(b.text, at);
      if (i < 0 || (t < b.start && k > 0)) break;
      [from, to] = [i, i + b.text.length];
      if (t < b.start) { said = i; break; }  // (before the first is said: it is the one to come)
      const share = Math.min(1, (t - b.start) / Math.max(0.01, b.end - b.start));
      said = i + Math.round(b.text.length * share);
      at = to;
    }
    said = Math.max(from, Math.min(said, arrived));
    box.querySelector(".said").textContent = line.text.slice(from, said).trimStart();
    box.querySelector(".come").textContent = line.text.slice(said, Math.max(said, Math.min(arrived, to)));
    window.studioCaption = { t, said: Math.min(said, arrived), arrived, length: line.text.length };  // tests/viewer_acting.js
  }

  function playActing() {
    const frame = $("frame");
    destroyAvatar(frame);
    frame._active = 0;
    frame.style.background = acting.background || "#fff";
    const holder = document.createElement("div");
    holder.className = "layer";
    frame.appendChild(holder);
    const anim = lottie.loadAnimation({ container: holder, renderer: "svg", loop: $("loop").checked,
                                        autoplay: !rigPaused, animationData: acting.lottie });
    anim.setSpeed(Number($("speed").value));
    frame._anims = [anim];
    const op = acting.lottie.op, fps = acting.lottie.fr;
    $("scrub").max = String(op - 1);
    const items = [...$("acting-beats").querySelectorAll("li")];
    const show = () => {
      const f = Math.floor(anim.currentFrame), t = f / fps;
      $("scrub").value = String(f);
      playerLength(op, fps);
      items.forEach((li, i) => { const b = acting.beats[i]; li.classList.toggle("now", t >= b.start && t < b.end + 0.3); });
      showCaption(t);
      if (actingSolo !== null && f >= actingSolo) {  // a line clicked alone: done
        actingSolo = null; anim.pause(); rigPaused = true; $("btn-play").textContent = "▶";
      }
    };
    anim.addEventListener("enterFrame", show);
    anim.addEventListener("complete", () => {
      rigPaused = true; $("btn-play").textContent = "▶";
      if (actingRunning) { actingStop(); renderActingNeed(); }  // the lines played through: 시작 again
    });
    show();
    $("btn-play").textContent = rigPaused ? "▶" : "❚❚";
  }
