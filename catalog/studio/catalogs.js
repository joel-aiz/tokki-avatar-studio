// Avatar Studio: the catalogs (tools/studio_server.py's /api/catalogs*: a master catalog loaded, the versions loaded
// switched to and deleted). Put in by boot.js before the studio's scripts and leaning on none of them (its own fetch,
// its own names, all catalog...): with no catalog it is the page's only script.
//   showNoCatalog      the whole page becomes 「카탈로그 없음」: what to do and 카탈로그 불러오기 (opened without the studio
//                      server, file://: how to open it with one)
//   loadCatalogFile    a master catalog json picked: its size and its JSON checked here, its version, slots and items
//                      asked about (confirm), POST api/catalogs/load; a master loaded already offers to switch to its
//                      version; a load is a job (api/jobs/<id>) followed here; when it is done (the assets downloaded)
//                      what changed since the version in use is said and the switch asked (catalogLoadedText: the
//                      counts of the job's diff); declined, the version stays loaded for 카탈로그 ▾ to switch to. On
//                      the 「카탈로그 없음」 screen (nothing to compare with, no 카탈로그 ▾ to switch from later) it is
//                      switched to at once, without asking
//   switchCatalog      POST api/catalogs/switch: the server runs itself again on that version; api/catalogs asked every
//                      0.5 s (60 s at most) till it is back with it, then the page reads itself anew
//   renderCatalogMenu  the header's 카탈로그 ▾ (#catalog-menu): the versions with the day each was loaded (the one in use
//                      marked; another, pressed, switched to after a confirm), 지우기 for one not in use, 다른 카탈로그
//                      불러오기 (the file box)
//   renderCatalogProblems  before it, ⚠ 빠진 아이템 N개 when the load of the version in use took items out (an asset
//                      not downloaded or not readable): pressed, the items with each asset's reason and address
// What came from the designer's file (the version names) only ever goes in by textContent.
"use strict";

  const CATALOG_MAX_BYTES = 10_000_000;  // catalog_store.MAX_MASTER_BYTES
  const CATALOG_POLL_MS = 500, CATALOG_BACK_MS = 60_000;  // the server asked every 0.5 s till it is back, 60 s at most
  // the old server answers for 0.3 s after the switch (RESTART_DELAY) with the version it runs on (catalog_store.pin):
  // another than the one asked, except for a switch to that very version (a master loaded again: 「그 버전으로
  // 바꿀까요?」). Its answer is taken only once a request has failed (it went) or after this long
  const CATALOG_OLD_SERVER_MS = 2000;
  const CATALOG_SERVER = location.protocol === "http:" || location.protocol === "https:";
  let catalogBusy = false;  // a load or a switch going: the other buttons wait
  let catalogNone = false;  // the page is the 「카탈로그 없음」 screen (showNoCatalog ran): no version in use

  // an element with its class, its text (textContent: never markup) and its attributes
  function catalogEl(tag, cls, text, attrs) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
    return el;
  }
  // GET (no body) or POST JSON -> the answer's JSON; an Error with the server's words and the status otherwise
  async function catalogApi(path, body) {
    const res = await fetch(path, body === undefined ? { cache: "no-store" }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.error || `${res.status} ${res.statusText}`), { status: res.status });
    return data;
  }
  const catalogSleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  // what a load or a switch is doing (beside the menu's button, or under 카탈로그 불러오기); bad: in red
  function catalogSay(text, bad = false) {
    const el = document.getElementById("catalog-status");
    if (!el) return;
    el.textContent = text || "";
    el.classList.toggle("bad", bad);
  }
  function catalogDate(seconds) {
    const d = new Date(seconds * 1000);
    if (typeof seconds !== "number" || !Number.isFinite(d.getTime())) return "날짜 모름";
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }
  // the hidden file box both screens open (#catalog-file): a file picked is loaded
  function catalogFileBox() {
    const input = catalogEl("input", "", null, { type: "file", id: "catalog-file", accept: "application/json,.json", hidden: "" });
    input.onchange = () => {
      const file = input.files[0];
      input.value = "";  // (the same file can be picked again)
      if (file) loadCatalogFile(file);
    };
    return input;
  }

  function showNoCatalog() {
    catalogNone = true;
    const screen = catalogEl("main", "no-catalog");
    screen.append(catalogEl("h1", "", "카탈로그 없음"));
    if (!CATALOG_SERVER) {
      screen.append(catalogEl("p", "", "스튜디오 서버로 열어야 합니다(./studio.sh --open)"));
    } else {
      const button = catalogEl("button", "primary", "카탈로그 불러오기", { type: "button", id: "btn-catalog-load" });
      const input = catalogFileBox();
      button.onclick = () => { if (!catalogBusy) input.click(); };
      screen.append(catalogEl("p", "", "맥에 있는 마스터 카탈로그 json을 불러오세요. 에셋을 내려받아 이 맥에만 둡니다"),
                    button, input, catalogEl("p", "catalog-status", "", { id: "catalog-status", role: "status" }));
    }
    document.body.replaceChildren(screen);
  }

  async function loadCatalogFile(file) {
    if (catalogBusy) return;
    if (file.size > CATALOG_MAX_BYTES) {
      return catalogSay(`파일이 너무 큽니다: ${(file.size / 1e6).toFixed(1)} MB (최대 10 MB)`, true);
    }
    let master;
    try { master = JSON.parse(await file.text()); }
    catch { return catalogSay("JSON으로 읽지 못했습니다. 마스터 카탈로그 json 파일인지 확인해 주세요", true); }
    const isObject = (v) => !!v && typeof v === "object" && !Array.isArray(v);
    if (!isObject(master) || typeof master.version !== "string" || !isObject(master.slots) || !Array.isArray(master.tabs)) {
      return catalogSay("마스터 카탈로그가 아닙니다: version(글) · slots(객체) · tabs(배열)가 있어야 합니다", true);
    }
    const slots = Object.values(master.slots);
    const items = slots.reduce((n, s) => n + (isObject(s) && Array.isArray(s.items) ? s.items.length : 0), 0);
    if (!confirm(`${master.version}을 불러옵니다 · 슬롯 ${slots.length}개 · 아이템 ${items}개\n` +
                 "에셋을 내려받고, 지금 버전의 아이템 모션 설정을 복사해 시작합니다")) return;
    catalogBusy = true;
    let name = null;
    try {
      catalogSay("카탈로그를 보내는 중…");
      const answer = await catalogApi("api/catalogs/load", { master });
      if (answer.same) {
        if (confirm(`${answer.same}은 이미 불러온 버전입니다. 그 버전으로 바꿀까요?`)) name = answer.same;
        else catalogSay("");
      } else {
        const job = await catalogFollow(answer.job);
        if (job.state === "done") {
          // (the 「카탈로그 없음」 screen has no 카탈로그 ▾ to switch from later and nothing to compare with: switched at once)
          if (catalogNone || confirm(catalogLoadedText(job.result.name, job.result.diff))) name = job.result.name;
          else catalogSay("불러왔습니다. 「카탈로그 ▾」에서 바꿀 수 있습니다");
        } else catalogSay(job.message || "카탈로그를 불러오지 못했습니다", true);  // ("실패: " and the reason)
      }
    } catch (e) {
      catalogSay(`카탈로그를 불러오지 못했습니다: ${e.message}`, true);
    } finally {
      catalogBusy = false;
    }
    if (name) await switchCatalog(name);
  }

  // what a load that is done asks before the switch: what changed since the version in use (`diff`: the counts of the
  // job's result, tools/studio_server.py's loaded_diff; null with no version in use to compare with). A scene that
  // changed (sameBase false) carried no fragment: all are made again. The scene is more than the base body and face
  // (catalog_art's context: the layer rules and tables, the reference avatar's items, the other slots' default items)
  function catalogLoadedText(name, diff) {
    if (!diff) return `「${name}」을 불러왔습니다. 이 버전으로 바꿀까요?`;
    return [`「${name}」을 불러왔습니다.`,
            `${diff.from}과 비교: 아이템 추가 ${diff.added}개 · 삭제 ${diff.removed}개 · 그림 바뀜 ${diff.changed}개`,
            diff.sameBase ? `모션 조각을 그대로 가져온 아이템 ${diff.carried}개, 나머지는 스튜디오에서 다시 생성합니다.`
              : "기본 몸·얼굴, 기준 아바타의 아이템이나 레이어 규칙이 바뀌어 모션 조각을 모두 다시 생성해야 합니다.",
            "이 버전으로 바꿀까요?"].join("\n");
  }

  // a load job followed till it is done or failed (its progress said) -> the job
  async function catalogFollow(id) {
    let missed = 0;
    for (;;) {
      await catalogSleep(CATALOG_POLL_MS);
      let job;
      try { job = await catalogApi(`api/jobs/${encodeURIComponent(id)}`); missed = 0; }
      catch (e) {
        if (++missed * CATALOG_POLL_MS > CATALOG_BACK_MS) throw new Error("서버가 답하지 않습니다");
        continue;
      }
      if (job.state === "done" || job.state === "failed") return job;
      catalogSay(job.state === "queued" ? "다른 작업이 끝나기를 기다립니다…"
        : `불러오는 중: ${job.total ? `에셋 ${job.done}/${job.total}` : job.message || ""}`);
    }
  }

  async function switchCatalog(name) {
    catalogBusy = true;
    catalogSay("카탈로그를 바꾸는 중입니다. 서버가 다시 켜집니다…");
    try { await catalogApi("api/catalogs/switch", { name }); }
    catch (e) {  // (409: a job going; 400: a name not loaded)
      catalogBusy = false;
      return catalogSay(`카탈로그를 바꾸지 못했습니다: ${e.message}`, true);
    }
    const asked = Date.now();
    let gone = false;
    while (Date.now() - asked < CATALOG_BACK_MS) {
      await catalogSleep(CATALOG_POLL_MS);
      try {
        const info = await catalogApi("api/catalogs");
        if (info.current === name && (gone || Date.now() - asked > CATALOG_OLD_SERVER_MS)) {
          location.reload();
          return;
        }
      } catch { gone = true; }
    }
    catalogBusy = false;
    catalogSay("서버가 돌아오지 않습니다", true);
  }

  function renderCatalogMenu() {
    const menu = document.getElementById("catalog-menu");
    if (!menu || !CATALOG_SERVER) return;  // (a page opened from file://: no server to ask)
    const button = catalogEl("button", "", "카탈로그 ▾", { type: "button", id: "btn-catalog-menu", "aria-expanded": "false",
      "aria-controls": "catalog-list", title: "불러온 카탈로그 버전: 바꾸기, 지우기, 다른 카탈로그 불러오기" });
    const list = catalogEl("div", "catalog-list", null, { id: "catalog-list", hidden: "" });
    const input = catalogFileBox();
    menu.replaceChildren(button, catalogEl("span", "catalog-status", "", { id: "catalog-status", role: "status" }), list, input);
    const shut = () => { list.hidden = true; button.setAttribute("aria-expanded", "false"); };
    button.onclick = async () => {
      if (!list.hidden) return shut();
      list.hidden = false;
      button.setAttribute("aria-expanded", "true");
      list.replaceChildren(catalogEl("p", "catalog-empty", "목록을 읽는 중…"));
      try { catalogFillList(list, await catalogApi("api/catalogs"), input, shut); }
      catch (e) { list.replaceChildren(catalogEl("p", "catalog-empty", `목록을 읽지 못했습니다: ${e.message}`)); }
    };
    document.addEventListener("click", (e) => { if (!menu.contains(e.target)) shut(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") shut(); });
    renderCatalogProblems(menu, shut);
  }

  // the warning before 카탈로그 ▾ (⚠ 빠진 아이템 N개): the items the load took out of the version in use (its meta.json's
  // problems, catalog_store.asset_problems: an asset not downloaded, or a file its place cannot take), listed by item
  // when pressed. Nothing when there are none, or the list cannot be read.
  async function renderCatalogProblems(menu, shutList) {
    let info;
    try { info = await catalogApi("api/catalogs"); } catch { return; }
    const version = info.versions.find((v) => v.name === info.current);
    const problems = Array.isArray(version?.problems) ? version.problems : [];
    if (!problems.length) return;
    const byItem = new Map();
    for (const p of problems) byItem.set(p.item, [...(byItem.get(p.item) || []), p]);
    const button = catalogEl("button", "catalog-warn", `⚠ 빠진 아이템 ${byItem.size}개`, { type: "button",
      id: "btn-catalog-problems", "aria-expanded": "false", "aria-controls": "catalog-problems",
      title: "불러올 때 파일에 문제가 있어 뺀 아이템: 눌러서 봅니다" });
    const panel = catalogEl("div", "catalog-list catalog-problems", null, { id: "catalog-problems", hidden: "" });
    panel.append(catalogEl("p", "catalog-problems-note",
      `${version.name}을 불러올 때 아래 아이템은 파일에 문제가 있어 뺐습니다. 스튜디오에 나오지 않습니다`));
    for (const [item, list] of byItem) {
      const box = catalogEl("div", "catalog-problem");
      box.append(catalogEl("b", "", item));
      for (const p of list) {
        box.append(catalogEl("div", "", `${p.layer} · ${p.asset}: ${p.reason}`),
                   catalogEl("div", "catalog-problem-url", p.url));
      }
      panel.append(box);
    }
    const reasons = problems.map((p) => String(p.reason));
    if (reasons.some((r) => r.startsWith("받지 못함"))) {
      panel.append(catalogEl("p", "catalog-problems-note", "받지 못한 파일은 네트워크 문제일 수 있습니다. 다시 받으려면 " +
        "다른 버전으로 바꾼 뒤 이 버전을 지우고 같은 json을 다시 불러오세요"));
    }
    if (reasons.some((r) => !r.startsWith("받지 못함"))) {
      panel.append(catalogEl("p", "catalog-problems-note", "파일 내용이 잘못된 것은 카탈로그 담당자에게 고쳐 달라고 " +
        "요청하세요. 고친 json을 불러오면 새 버전으로 들어옵니다"));
    }
    const shut = () => { panel.hidden = true; button.setAttribute("aria-expanded", "false"); };
    button.onclick = () => {
      if (!panel.hidden) return shut();
      shutList();
      panel.hidden = false;
      button.setAttribute("aria-expanded", "true");
    };
    document.addEventListener("click", (e) => { if (!button.contains(e.target) && !panel.contains(e.target)) shut(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") shut(); });
    menu.prepend(button);
    menu.append(panel);
  }

  // the menu's list: a row a version ({current, versions} of api/catalogs), then 다른 카탈로그 불러오기
  function catalogFillList(list, info, input, shut) {
    const rows = info.versions.map((v) => {
      const inUse = v.name === info.current;
      const row = catalogEl("div", "catalog-version", null, inUse ? { "aria-current": "true" } : {});
      const pick = catalogEl("button", "catalog-pick", null, { type: "button" });
      pick.append(catalogEl("span", "catalog-name", v.name), " · ", catalogEl("span", "catalog-when", catalogDate(v.loadedAt)));
      row.append(pick);
      if (inUse) {
        pick.append(" ", catalogEl("span", "catalog-in-use", "사용 중"));
        pick.title = "지금 쓰는 버전입니다";
        return row;
      }
      pick.title = "이 버전으로 바꿉니다";
      pick.onclick = () => {
        if (catalogBusy || !confirm(`카탈로그를 ${v.name} 버전으로 바꿉니다. 서버가 다시 켜지고 페이지를 새로 읽습니다`)) return;
        shut();
        switchCatalog(v.name);
      };
      const drop = catalogEl("button", "danger catalog-delete", "지우기", { type: "button", title: "이 버전과 그 작업을 지웁니다" });
      drop.onclick = async () => {
        if (catalogBusy || !confirm(`${v.name}과 그 버전에서 한 모션 작업이 지워집니다. 지울까요?`)) return;
        try {
          const out = await catalogApi("api/catalogs/delete", { name: v.name });
          catalogFillList(list, { current: info.current, versions: out.versions }, input, shut);
          catalogSay("");
        } catch (e) { catalogSay(`지우지 못했습니다: ${e.message}`, true); }
      };
      row.append(drop);
      return row;
    });
    const other = catalogEl("button", "", "다른 카탈로그 불러오기", { type: "button", id: "btn-catalog-other" });
    other.onclick = () => { if (catalogBusy) return; shut(); input.click(); };
    list.replaceChildren(...(rows.length ? rows : [catalogEl("p", "catalog-empty", "불러온 버전이 없습니다")]),
                         catalogEl("hr"), other);
  }
