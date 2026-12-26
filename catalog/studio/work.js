// Avatar Studio: the header's 작업 ▾ (the designer's work going out to others and coming in from them).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use (it is loaded after items.js and itemedit.js, before main.js).
//   작업 내보내기    asks in #work-export what goes in (GET api/export/work: each motion made, a box each; the item
//                   settings, the motion types and the sets, a box a group; all ticked to start), then the zip of what
//                   was ticked (POST api/export/work: {} when all is, else {motions, groups}: output/work-<날짜_NN>.zip),
//                   shown in the Finder (POST api/export/reveal)
//   작업 가져오기…   a work zip another designer exported, picked: what is in it asked first (POST api/import/work/check:
//                   nothing written) and shown in #work-import, a group a box: how many come in new, are the same here,
//                   come in as a copy (a set whose name is taken here), cannot be taken (each with why); a motion a row:
//                   a new one ticked (untick: left out), one whose name is taken here to copy (the default), replace
//                   mine (when mine can be read: asked first, mine to the trash) or leave; an item setting both have
//                   and that differs is listed with a box to take the zip's (unticked: this studio's stays). 가져오기
//                   takes them (POST api/import/work {take, skip, replace}), then the sets, the manifest and the tab are
//                   read again and the items whose settings came in are followed as they are made again, and the
//                   replaced motions' pieces as they are deleted (pollJob)
//   Lottie 다시 가져오기…  a motion Lottie the studio exported, edited in After Effects, picked: what it gives asked
//                   first (POST api/motion-reimport/check: nothing written) and shown in #reimport: what was read (bones,
//                   face shapes, opacity, colours), what was left and why, what was fitted to the rules; then kept as a
//                   new motion or in place of one of mine (asked first, mine to the trash: POST api/motion-reimport/save)
//   최근 내보낸 것   the newest exports (GET api/export/recent: the dated folders and the work zips), pressed: shown in
//                   the Finder
// What came from the zip (names, notes) only ever goes in by textContent.
"use strict";

  const WORK_ZIP_MAX = 32 << 20;  // studio_server.WORK_IMPORT_ZIP_MAX
  const WORK_GROUP_TITLES = { accessory: "악세사리·바디템 모션 설정", hair: "헤어 모션 설정", type: "스페셜 아이템 모션 타입", outfit: "의상 조정 · 조각 수정",
                              motion: "내가 만든 모션", set: "세트" };
  const WORK_STATE_WORDS = { new: "새로 추가", same: "같아서 건너뜀", copy: "이름이 겹쳐 사본으로 추가",
                             differs: "내 것과 다름", skip: "가져올 수 없음" };
  let workImport = null;  // {zip: base64, plan} of the zip being asked about (the dialog open)
  let reimport = null;    // {lottie, check, name} of the Lottie being asked about (#reimport open)
  const REIMPORT_MAX = 32 << 20;  // studio_server.REIMPORT_BODY_MAX
  const REIMPORT_READ_WORDS = { bones: "뼈", morphs: "얼굴 모양", opacity: "불투명도", tints: "색" };
  let workBusy = false;   // an export, a check or an import going: the menu's buttons wait

  const workPost = (body) => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  function workEl(tag, cls, text, attrs) {  // (textContent only: never markup)
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
    return el;
  }

  // ---------------------------------------------------------------- the menu
  function workMenuShut() {
    $("work-list").hidden = true;
    $("btn-work-menu").setAttribute("aria-expanded", "false");
  }
  async function workMenuOpen() {
    $("work-list").hidden = false;
    $("btn-work-menu").setAttribute("aria-expanded", "true");
    const list = $("work-recent");
    list.replaceChildren(workEl("p", "catalog-empty", "목록을 읽는 중…"));
    let exports;
    try { exports = (await fetchJson("api/export/recent")).exports; }
    catch (e) { list.replaceChildren(workEl("p", "catalog-empty", `목록을 읽지 못했습니다: ${e.message}`)); return; }
    if (!exports.length) { list.replaceChildren(workEl("p", "catalog-empty", "아직 내보낸 것이 없습니다")); return; }
    list.replaceChildren(...exports.map((e) => {
      const name = e.path.split("/").pop();
      const button = workEl("button", "catalog-pick work-recent-item", null, { type: "button", title: "Finder에서 엽니다" });
      button.append(workEl("span", "", e.kind === "work" ? `작업 zip · ${name}` : `폴더 · ${name}`),
                    workEl("span", "catalog-when", catalogDate(e.at)));
      button.onclick = async () => {
        workMenuShut();
        try { await fetchJson("api/export/reveal", workPost({ path: e.path })); }
        catch (err) { toast(`Finder를 열지 못했습니다: ${err.message}`); }
      };
      return button;
    }));
  }
  $("work-menu").hidden = !SERVER;  // (the server writes and reads the zips)
  $("btn-work-menu").onclick = () => ($("work-list").hidden ? workMenuOpen() : workMenuShut());
  document.addEventListener("click", (e) => { if (!$("work-menu").contains(e.target)) workMenuShut(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") workMenuShut(); });

  // ---------------------------------------------------------------- 작업 내보내기
  $("btn-export-work").onclick = async () => {
    if (workBusy) return;
    workMenuShut();
    let list;
    try { list = await fetchJson("api/export/work"); }
    catch (e) { toast(`내보낼 것을 읽지 못했습니다: ${e.message}`); return; }
    renderWorkExport(list);
    $("work-export").hidden = false;
  };
  function workExportTick(attrs, text) {
    const label = workEl("label");
    label.append(workEl("input", "", null, { type: "checkbox", ...attrs }), workEl("span", "", text));
    label.querySelector("input").checked = true;
    return label;
  }
  function renderWorkExport(list) {
    const body = $("work-export-body");
    body.replaceChildren();
    if (list.motions.length) {
      const box = workEl("fieldset", "work-import-group");
      box.append(workEl("legend", "", "내가 만든 모션"));
      for (const m of list.motions) box.append(workExportTick({ "data-motion": m.name }, (m.name.startsWith("m2_") ? "파츠 v2 · " : "") + (m.label ? `${m.label} · ${m.name}` : m.name)));
      body.append(box);
    }
    const groups = [["catalog", "아이템 모션 설정", list.groups.catalog], ["types", "스페셜 아이템 모션 타입", list.groups.types],
                    ["outfits", "의상 조정 · 조각 수정", list.groups.outfits],
                    ["sets", `세트 ${list.groups.sets}개`, list.groups.sets > 0]];
    for (const [group, text, there] of groups) if (there) body.append(workExportTick({ "data-group": group }, text));
    if (!body.children.length) body.append(workEl("div", "note", "내보낼 작업이 없습니다."));
    workExportReady();
  }
  const workExportTicks = () => [...$("work-export-body").querySelectorAll("input[type=checkbox]")];
  function workExportReady() {
    $("work-export-ok").disabled = workBusy || !workExportTicks().some((t) => t.checked);
  }
  $("work-export-body").addEventListener("change", workExportReady);
  $("work-export-all").onclick = () => { workExportTicks().forEach((t) => { t.checked = true; }); workExportReady(); };
  $("work-export-none").onclick = () => { workExportTicks().forEach((t) => { t.checked = false; }); workExportReady(); };
  $("work-export-cancel").onclick = () => { $("work-export").hidden = true; };
  $("work-export").addEventListener("keydown", (e) => { if (e.key === "Escape") $("work-export").hidden = true; });
  $("work-export-form").onsubmit = (e) => {
    e.preventDefault();
    const ticks = workExportTicks();
    if (workBusy || !ticks.some((t) => t.checked)) return;
    const picked = (key) => ticks.filter((t) => t.checked && t.dataset[key]).map((t) => t.dataset[key]);
    const body = ticks.every((t) => t.checked) ? {} : { motions: picked("motion"), groups: picked("group") };
    $("work-export").hidden = true;
    workExport(body);
  };
  async function workExport(body) {
    workBusy = true;
    try {
      const { path } = await fetchJson("api/export/work", workPost(body));
      try {
        await fetchJson("api/export/reveal", workPost({ path }));
        toast(`작업을 내보냈습니다: ${path}`);
      } catch (e) {
        toast(`작업을 ${path}에 내보냈지만 Finder를 열지 못했습니다: ${e.message}`);
      }
    } catch (e) {
      toast(`작업을 내보내지 못했습니다: ${e.message}`);
    } finally {
      workBusy = false;
    }
  };

  // ---------------------------------------------------------------- 작업 가져오기
  $("btn-import-work").onclick = () => {
    if (workBusy) return;
    workMenuShut();
    $("work-import-file").value = "";
    $("work-import-file").click();
  };
  $("work-import-file").onchange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > WORK_ZIP_MAX) return toast(`작업 zip이 너무 큽니다 (${WORK_ZIP_MAX >> 20} MB까지)`);
    workBusy = true;
    let zip, plan;
    try {
      zip = await workBase64(file);
      plan = await fetchJson("api/import/work/check", workPost({ zip }));
    } catch (err) {
      toast(`작업을 읽지 못했습니다: ${err.message}`);
      return;
    } finally {
      workBusy = false;
    }
    workImport = { zip, plan, name: file.name };
    renderWorkImport();  // (after workBusy is down: 가져오기 is pressed only while nothing goes)
    $("work-import").hidden = false;
  };
  function workBase64(file) {  // (the file's bytes in base64, as the server takes them in JSON)
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).replace(/^data:[^,]*,/, ""));
      reader.onerror = () => reject(new Error("파일을 읽지 못했습니다"));
      reader.readAsDataURL(file);
    });
  }
  // the counts said of a group's pieces: 「새로 추가 2 · 같아서 건너뜀 1」 (none said: nothing)
  function workCounts(entries) {
    return ["new", "copy", "differs", "same", "skip"].map((s) => [s, entries.filter((e) => e.state === s).length])
      .filter(([, n]) => n).map(([s, n]) => `${WORK_STATE_WORDS[s]} ${n}`).join(" · ");
  }
  function renderWorkImport() {
    const { plan, name } = workImport;
    const made = plan.manifest.made ? plan.manifest.made.replace("T", " ").slice(0, 16) : "모름";
    $("work-import-meta").textContent = `${name} · 만든 때 ${made}` + (plan.manifest.app ? ` · ${plan.manifest.app}` : "");
    const body = $("work-import-body");
    body.replaceChildren();
    if (!plan.catalog.same && plan.entries.some((e) => e.group === "accessory" || e.group === "hair")) {
      body.append(workEl("div", "warn work-import-warn",
        `카탈로그 버전이 달라 아이템 모션 설정은 가져오지 않습니다 (zip ${plan.catalog.zip || "모름"}, 지금 ` +
        `${plan.catalog.current || "모름"}). 상단 「카탈로그 ▾」에서 zip과 같은 버전으로 바꾼 뒤 다시 가져오면 들어옵니다.`));
    }
    for (const [group, title] of Object.entries(WORK_GROUP_TITLES)) {
      const entries = plan.entries.filter((e) => e.group === group);
      if (!entries.length) continue;
      const box = workEl("fieldset", "work-import-group", null, { "data-group": group });
      box.append(workEl("legend", "", title), workEl("div", "note", workCounts(entries)));
      const differs = entries.filter((e) => e.state === "differs");
      if (differs.length) {
        box.append(workEl("div", "note", "아래는 내 것과 다릅니다. 체크한 것만 가져온 것으로 바꾸고, 나머지는 내 것을 둡니다."));
        for (const e of differs) {
          const label = workEl("label", "work-import-take");
          const tick = workEl("input", "", null, { type: "checkbox", "data-key": e.key });
          label.append(tick, workEl("span", "", `${e.name}: 가져온 것으로 바꾸기`));
          box.append(label);
        }
      }
      const copies = entries.filter((e) => e.state === "copy");
      if (group === "motion") box.append(...workMotionRows(entries));
      else if (copies.length) box.append(workEl("div", "note", `사본으로 추가: ${copies.map((e) => e.name).join(", ")}`));
      const skips = entries.filter((e) => e.state === "skip");
      if (skips.length) {
        const more = workEl("details", "work-import-skips");
        more.append(workEl("summary", "", `가져올 수 없는 것 ${skips.length}개`));
        for (const e of skips) more.append(workEl("div", "note", `${e.name}: ${e.note}`));
        box.append(more);
      }
      body.append(box);
    }
    if (plan.skipped.length) body.append(workEl("div", "note", `작업 파일이 아니어서 건너뜀: ${plan.skipped.join(", ")}`));
    if (!plan.entries.length) body.append(workEl("div", "note", "이 zip에는 가져올 작업이 없습니다."));
    workImportFail("");
    workImportReady();
  }
  // a motion a row: a new one with a box (ticked), one whose name is taken here with 사본 · 대체 (when mine can be read) ·
  // 가져오지 않음 (사본 to start)
  function workMotionRows(entries) {
    const rows = [];
    for (const e of entries.filter((x) => x.state === "new")) {
      const label = workEl("label", "work-motion-row work-import-take");
      const tick = workEl("input", "", null, { type: "checkbox", "data-motion-take": e.key });
      tick.checked = true;
      const name = workEl("span", "", `${e.name}: 새로 추가`);
      label.append(tick, name);
      rows.push(label);
    }
    for (const e of entries.filter((x) => x.state === "copy")) {
      const row = workEl("label", "work-motion-row");
      const pick = workEl("select", "", null, { "data-motion-pick": e.key });
      const choices = [["copy", "사본으로 추가"], ...(e.replaceable ? [["replace", "내 것을 대체"]] : []), ["skip", "가져오지 않음"]];
      for (const [value, text] of choices) pick.append(workEl("option", "", text, { value }));
      pick.value = "copy";
      row.append(workEl("span", "", `${e.name}: 이름이 겹침`), pick);
      rows.push(row);
    }
    return rows;
  }
  // the motions' choices: {skip: [keys], replace: [keys]}
  function workMotionChoices() {
    const body = $("work-import-body");
    const skip = [...body.querySelectorAll("input[data-motion-take]")].filter((t) => !t.checked).map((t) => t.dataset.motionTake);
    const picks = [...body.querySelectorAll("select[data-motion-pick]")];
    skip.push(...picks.filter((s) => s.value === "skip").map((s) => s.dataset.motionPick));
    return { skip, replace: picks.filter((s) => s.value === "replace").map((s) => s.dataset.motionPick) };
  }
  // 가져오기 is pressed only when something would come in: a piece new or a copy (a motion not left out), or a
  // difference ticked
  function workImportReady() {
    const ticked = [...$("work-import-body").querySelectorAll("input[data-key]")].some((t) => t.checked);
    const { skip } = workMotionChoices();
    const some = ticked || workImport.plan.entries.some((e) => (e.state === "new" || e.state === "copy") && !skip.includes(e.key));
    $("work-import-ok").disabled = !some || workBusy;
    $("work-import-ok").textContent = some ? "가져오기" : "가져올 것이 없습니다";
  }
  function workImportFail(text) {
    const box = $("work-import-fail");
    box.hidden = !text;
    box.querySelector(".need-text").textContent = text;
  }
  $("work-import-body").addEventListener("change", workImportReady);
  function workImportShut() {
    $("work-import").hidden = true;
    workImport = null;
  }
  $("work-import-cancel").onclick = () => { if (!workBusy) workImportShut(); };
  $("work-import").addEventListener("keydown", (e) => { if (e.key === "Escape" && !workBusy) workImportShut(); });
  $("work-import-form").onsubmit = async (e) => {
    e.preventDefault();
    if (workBusy || !workImport) return;
    const take = [...$("work-import-body").querySelectorAll("input[data-key]")].filter((t) => t.checked)
      .map((t) => t.dataset.key);
    const { skip, replace } = workMotionChoices();
    if (replace.length) {
      const mine = replace.map((key) => workImport.plan.entries.find((x) => x.key === key)?.mine || key.split("/")[1]);
      const text = mine.map((m) => `내 모션 '${m}'을(를) 가져온 것으로 바꿉니다.`).join("\n") +
        "\n내 것은 휴지통으로 옮겨 복구할 수 있습니다." +
        (replace.some((key) => !key.startsWith("motion/m2_")) ? " 그 모션의 아이템 조각은 지워지니 다시 생성해 주세요." : "");  // (파츠 v2's have none)
      if (!(await askYes("내 모션 대체", text, { ok: "대체", cancel: "취소" }))) return;
      if (workBusy || !workImport) return;
    }
    workBusy = true;
    $("work-import-ok").disabled = true;
    $("work-import-ok").textContent = "가져오는 중…";
    let got;
    try {
      got = await fetchJson("api/import/work", workPost({ zip: workImport.zip, take, skip, replace }));
    } catch (err) {
      workBusy = false;
      workImportFail(`가져오지 못했습니다: ${err.message}`);
      workImportReady();
      return;
    }
    workBusy = false;
    workImportShut();
    toast(workImportedText(got));
    await workAfterImport(got);
  };
  // 「가져왔습니다: 모션 2 · 세트 1 (사본 1개)」
  function workImportedText(got) {
    const words = { accessory: "악세사리·바디템 설정", hair: "헤어 설정", type: "모션 타입", outfit: "의상 조정", motion: "모션", set: "세트" };
    const said = Object.entries(got.added).filter(([, n]) => n).map(([g, n]) => `${words[g]} ${n}`);
    if (!said.length) return "가져온 것이 없습니다";
    const notes = [...(got.renamed.length ? [`사본 ${got.renamed.length}개`] : []),
                   ...(got.replaced?.length ? [`대체 ${got.replaced.length}개, 내 것은 휴지통`] : [])];
    return `가져왔습니다: ${said.join(" · ")}` + (notes.length ? ` (${notes.join(" · ")})` : "");
  }
  // what came in shown: the sets, the manifest (the motions made, the items' settings and motion types), the tab open
  async function workAfterImport(got) {
    if (got.added.set) { await loadServerSets(); renderSaved(); if (mode === "saved") renderSets(); }
    try { await refreshManifest(); } catch { /* the lists show it next time */ }
    if (mode === "motion") renderMotion();
    if (got.added.motion) $("motionv2-frame").contentWindow?.refreshMade?.();  // (the 파츠 v2 list, when it was opened)
    if (mode === "edit") renderEdit();
    if (mode === "history") renderHistoryTab();
    if (got.job) pollJob(got.job.id);  // (the items whose settings came in, made again: its progress and its end toasted)
    if (got.deleteJob) pollJob(got.deleteJob.id);  // (the pieces of the motions replaced, deleted)
  }

  // ---------------------------------------------------------------- Lottie 다시 가져오기
  $("btn-reimport").onclick = () => {
    if (workBusy) return;
    workMenuShut();
    $("reimport-file").value = "";
    $("reimport-file").click();
  };
  $("reimport-file").onchange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > REIMPORT_MAX) return toast(`Lottie가 너무 큽니다 (${REIMPORT_MAX >> 20} MB까지)`);
    workBusy = true;
    let lottie, check;
    try {
      try { lottie = JSON.parse(await file.text()); } catch { throw new Error("JSON 파일이 아닙니다"); }
      check = await fetchJson("api/motion-reimport/check", workPost({ lottie }));
    } catch (err) {
      toast(`Lottie를 읽지 못했습니다: ${err.message}`);
      return;
    } finally {
      workBusy = false;
    }
    reimport = { lottie, check, name: file.name };
    renderReimport();
    $("reimport").hidden = false;
  };
  // 「뼈 1개 · 얼굴 모양 2개」 (none read: nothing)
  function reimportReadText(read) {
    return Object.entries(REIMPORT_READ_WORDS).filter(([k]) => read[k]).map(([k, w]) => `${w} ${read[k]}개`).join(" · ");
  }
  function renderReimport() {
    const { check, name } = reimport;
    $("reimport-meta").textContent = `${name} · ${check.label} · ${check.frames}프레임`;
    const body = $("reimport-body");
    body.replaceChildren();
    const read = reimportReadText(check.read);
    body.append(workEl("div", "note reimport-read", read ? `읽은 것: ${read}` : "읽은 것이 없습니다"));
    if (!check.changed) body.append(workEl("div", "warn reimport-unchanged", "바뀐 것이 없습니다"));
    for (const [key, title] of [["skipped", "반영 안 함"], ["fixes", "고친 곳"], ["notes", "알림"]]) {
      if (!check[key].length) continue;
      const box = workEl("div", "reimport-list", null, { "data-list": key });
      box.append(workEl("b", "", title));
      const list = workEl("ul");
      for (const line of check[key]) list.append(workEl("li", "", line));
      box.append(list);
      body.append(box);
    }
    const target = $("reimport-target");
    target.replaceChildren(...check.replaceable.map((r) => workEl("option", "", `${r.label} · ${r.name}`, { value: r.name })));
    const mine = check.replaceable.some((r) => r.name === check.name);
    $("reimport-as").querySelector('option[value="replace"]').disabled = !check.replaceable.length;
    $("reimport-as").value = mine ? "replace" : "new";
    reimportFail("");
    reimportReady();
  }
  function reimportReady() {
    const replace = $("reimport-as").value === "replace";
    $("reimport-target").hidden = !replace;
    $("reimport-ok").disabled = workBusy || !reimport?.check.changed;
    $("reimport-ok").textContent = reimport?.check.changed ? (replace ? "대체" : "등록") : "바뀐 것이 없습니다";
  }
  function reimportFail(text) {
    const box = $("reimport-fail");
    box.hidden = !text;
    box.querySelector(".need-text").textContent = text;
  }
  $("reimport-as").onchange = reimportReady;
  function reimportShut() {
    $("reimport").hidden = true;
    reimport = null;
  }
  $("reimport-cancel").onclick = () => { if (!workBusy) reimportShut(); };
  $("reimport").addEventListener("keydown", (e) => { if (e.key === "Escape" && !workBusy) reimportShut(); });
  $("reimport-form").onsubmit = async (e) => {
    e.preventDefault();
    if (workBusy || !reimport || !reimport.check.changed) return;
    const how = $("reimport-as").value, target = $("reimport-target").value;
    if (how === "replace") {
      const label = reimport.check.replaceable.find((r) => r.name === target)?.label || target;
      const since = reimport.check.changedSince && target === reimport.check.name
        ? "내보낸 뒤 이 모션이 바뀌었습니다. 대체하면 그 사이의 수정이 사라집니다. " : "";
      if (!(await askYes("내 모션 대체", `${since}「${label}」을 대체합니다. 지금 모션은 휴지통으로 갑니다.`,
                         { ok: "대체", cancel: "취소" }))) return;
      if (workBusy || !reimport) return;
    }
    workBusy = true;
    $("reimport-ok").disabled = true;
    $("reimport-ok").textContent = "저장하는 중…";
    let got;
    try {
      got = await fetchJson("api/motion-reimport/save", workPost({ lottie: reimport.lottie, as: how,
                                                                    ...(how === "replace" ? { target } : {}) }));
    } catch (err) {
      workBusy = false;
      reimportFail(`저장하지 못했습니다: ${err.message}`);
      reimportReady();
      return;
    }
    workBusy = false;
    reimportShut();
    toast(`가져왔습니다: ${got.label}` + (got.trashId ? " (내 것은 휴지통)" : ""));
    try { await refreshManifest(); } catch { /* the list shows it next time */ }
    if (mode === "motion") renderMotion();
    if (got.deleteJob) pollJob(got.deleteJob.id);  // (the pieces of the motion replaced, deleted)
  };
