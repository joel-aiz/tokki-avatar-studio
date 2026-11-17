// Avatar Studio: 아이템 (an item's own secondary motion, apart from any avatar).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
// The list: the items of the accessory slots (ITEM_SLOT_KEYS), those with a motion badged. An item picked: its saved
// settings as a brief (POST api/item-motion/item: pipeline/item_brief.py's brief_of_rules), shown as a card like the
// 모션 만들기's: a part a block, its move, strength, repeat, count, direction, pivot and frames as chips. The designer
// writes a request and 지시서 만들기 asks the AI once (POST api/item-motion/brief, a job) for the brief; the chips are
// then changed by hand, and the preview follows them with no AI: the server turns the brief into settings
// (item_brief.rules_of) and plays the item on the face, skin and hair of 편집's avatar (POST api/item-motion/preview).
// A part's elements are picked on the preview's boxes (no element names shown). 저장 writes the settings (POST
// api/item-motion/save: catalog/accessory_parts.json) and the server rigs the item again (a generate job).
"use strict";

  const ITEM_SLOT_KEYS = ["bditem", "bddeco", "headwear", "headitem", "faceitem"];
  const ITEM_AVATAR_KEYS = ["faceexpression", "faceexpression_palette", "hair", "hair_palette"];
  const ITEM_PIVOTS = { center: "가운데", bottom: "아래", top: "위", left: "왼쪽 끝", right: "오른쪽 끝",
                        bottom_left: "왼쪽 아래", bottom_right: "오른쪽 아래", parent: "붙은 곳(손)" };
  const ITEM_REVERSE = { swing: "반대쪽 먼저", tilt: "반대쪽으로", float: "아래로", bounce: "아래로", breathe: "작아지게" };
  let itemsSlot = "bditem", itemsFilter = "all";
  let itemsInfo = null;       // the item as the server told it (api/item-motion/item): its elements, its saved brief
  let itemsBrief = null;      // the brief on the card
  let itemsFrom = null;       // the brief the card started from (saved, or the AI's): a field changed from it is marked
  let itemsFocus = -1;        // the part whose elements the preview's boxes pick
  let itemsToken = 0, itemsTimer = 0, itemsFixes = [], itemsSaving = false, itemsJob = null;
  let itemsAskFixes = [];     // what the server fitted in the AI's brief (shown till the card is changed or reloaded)

  const copyOf = (x) => JSON.parse(JSON.stringify(x));
  const itemsChanged = () => !!itemsInfo && JSON.stringify(itemsBrief) !== JSON.stringify(itemsInfo.brief);

  function openItems() {
    $("items-offline").hidden = SERVER;
    $("items-main").hidden = !SERVER;
    if (!SERVER) return;
    renderItemsList();
    if (!aiSettings) loadAiSettings().then(renderItemsAsk).catch(() => renderItemsAsk());
    renderItemsAsk();
  }
  function leaveItems() {
    $("item-overlay").hidden = true;
    itemsToken++;
    clearTimeout(itemsTimer);
  }

  // ---- the list
  function renderItemsList() {
    const slotsHere = ITEM_SLOT_KEYS.filter((k) => slots[k]?.items.length);
    if (!slotsHere.includes(itemsSlot)) itemsSlot = slotsHere[0];
    $("items-slots").replaceChildren(...slotsHere.map((k) => button(slotLabel(k), k === itemsSlot, () => {
      itemsSlot = k; renderItemsList();
    })));
    $("items-filter").replaceChildren(...[["all", "전체"], ["moving", "모션 있음"], ["still", "모션 없음"]].map(([f, text]) =>
      button(text, f === itemsFilter, () => { itemsFilter = f; renderItemsList(); })));
    const moving = (id) => !!manifest?.accessories?.[id]?.length;
    const items = slots[itemsSlot].items.filter((i) => itemsFilter === "all" || (itemsFilter === "moving") === moving(i.id));
    $("items-grid").replaceChildren(...items.map((item) => {
      const c = document.createElement("div");
      c.className = "cell" + (itemsInfo?.item === item.id ? " selected" : "");
      const thumb = THUMBS[`${itemsSlot}/${item.id}`];
      c.innerHTML = (thumb ? `<img class="thumb" loading="lazy" src="${esc(thumb)}" alt="">` : `<div class="none">미리보기 없음</div>`) +
        `<div class="name">${esc(item.id)}</div>` + (moving(item.id) ? `<span class="badge motion">모션</span>` : "");
      c.title = accessoryMotionText(item.id) || "모션 없음";
      c.onclick = () => pickItem(item.id);
      return c;
    }));
    if (!items.length) $("items-grid").innerHTML = `<div class="note">이 묶음에 보일 아이템이 없습니다.</div>`;
  }
  async function pickItem(id, { again = false } = {}) {
    if (itemsInfo?.item === id && !again) return;
    if (!again && itemsChanged() && !confirm(`${itemsInfo.item}의 저장하지 않은 변경을 버릴까요?`)) return;
    const token = ++itemsToken;
    itemsStatus("불러오는 중…");
    try {
      const info = await fetchJson("api/item-motion/item", { method: "POST", headers: { "Content-Type": "application/json" },
                                                             body: JSON.stringify({ item: id }) });
      if (token !== itemsToken) return;
      itemsInfo = info;
      itemsBrief = copyOf(info.brief);
      itemsFrom = copyOf(info.brief);
      itemsFocus = itemsBrief.parts.length ? 0 : -1;
      itemsFixes = []; itemsAskFixes = [];
      if (!again) $("items-request").value = "";
      renderItemsList();
      renderItemsEditor();
      renderItemsPreview();
    } catch (e) {
      if (token === itemsToken) itemsStatus(`불러오지 못했습니다: ${e.message}`);
    }
  }

  // ---- the request: the AI asked once for the brief (the card open goes with it, to be changed)
  function renderItemsAsk() {
    const blocked = typeof createBlocked === "function" ? createBlocked() : "";
    const busy = !!itemsJob || !!createJob;
    $("btn-items-brief").disabled = !itemsInfo || busy || !!blocked;
    $("btn-items-brief").title = blocked || (busy ? "다른 지시서나 모션을 만드는 중입니다" : "");
    $("items-connection").textContent = blocked ||
      ({ api: "요청은 API 키로 Anthropic에 갑니다", "claude-code": "요청은 이 맥의 Claude Code로 갑니다",
         fake: "시험용 가짜 연결: 지금 설정을 지시서로 옮깁니다" }[aiSettings?.mode] || "");
  }
  $("items-settings").onclick = (e) => { e.preventDefault(); openSettings(); };
  $("btn-items-brief").onclick = async () => {
    const request = $("items-request").value.trim();
    if (!itemsInfo) return;
    if (!request) { toast("요청을 써 주세요"); return; }
    const item = itemsInfo.item, started = performance.now();
    try {
      itemsJob = await fetchJson("api/item-motion/brief", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item, request, brief: itemsBrief }) });
      renderItemsAsk();
      let job;
      for (;;) {
        job = await fetchJson(`api/jobs/${itemsJob.id}`);
        if (job.state === "done" || job.state === "failed") break;
        itemsStatus(`지시서를 받는 중… ${((performance.now() - started) / 1000).toFixed(0)}초`);
        await new Promise((r) => setTimeout(r, 700));
      }
      itemsJob = null;
      renderItemsAsk();
      if (job.state === "failed") throw new Error(job.message);
      if (itemsInfo?.item !== item) return;  // (another item picked meanwhile)
      itemsBrief = copyOf(job.result.brief);
      itemsFrom = copyOf(job.result.brief);
      itemsFocus = itemsBrief.parts.length ? 0 : -1;
      const cost = job.result.usage?.costUsd;
      toast(`지시서를 받았습니다 (${((performance.now() - started) / 1000).toFixed(0)}초${cost ? `, 약 $${cost.toFixed(3)}` : ""})`);
      itemsAskFixes = job.result.fixes || [];
      itemsEdited();
    } catch (e) {
      itemsJob = null;
      renderItemsAsk();
      itemsStatus(`지시서를 받지 못했습니다: ${e.message}`);
    }
  };

  // ---- the card
  function itemsStatus(text) { $("items-status").textContent = text; }
  function sayItemsState() {
    const parts = [];
    if (itemsChanged()) parts.push("저장하지 않은 변경이 있습니다");
    const fixes = [...itemsAskFixes, ...itemsFixes];
    if (fixes.length) parts.push("고친 곳: " + fixes.join(" · "));
    itemsStatus(parts.join(" · ") || "저장된 설정 그대로입니다");
  }
  const elementOf = (n) => itemsInfo.elements.find((e) => e.n === n);
  const keepName = (kind) => ACCESSORY_KINDS[kind.replace(/_(L|R|\d+)$/, "")] || kind;
  function renderItemsEditor() {
    $("items-editor").hidden = !itemsInfo;
    if (!itemsInfo) return;
    $("items-title").textContent = `${slotLabel(itemsInfo.slot)} · ${itemsInfo.item}`;
    $("btn-items-save").disabled = itemsSaving || !itemsChanged();
    $("btn-items-revert").disabled = !itemsChanged();
    renderItemsAsk();
    const head = document.createElement("div");
    head.className = "brief-head";
    head.innerHTML = `<b>지시서</b><span class="brief-hint">칩을 바꾸면 프리뷰가 바로 바뀝니다. 부분을 누르면 프리뷰의 박스로 움직일 곳을 고릅니다.</span>`;
    const blocks = [head];
    if (itemsBrief.note) {
      const note = document.createElement("div");
      note.className = "brief-note";
      note.textContent = itemsBrief.note;
      blocks.push(note);
    }
    itemsBrief.parts.forEach((part, i) => blocks.push(partBlock(part, i)));
    if (!itemsBrief.parts.length) {
      const none = document.createElement("div");
      none.className = "brief-hint";
      none.textContent = "움직이는 부분이 없습니다. 요청을 쓰고 「지시서 만들기」를 누르거나 「+ 부분 추가」로 직접 넣습니다.";
      blocks.push(none);
    }
    const acts = document.createElement("div");
    acts.className = "brief-acts";
    const add = document.createElement("button");
    add.type = "button"; add.textContent = "+ 부분 추가";
    add.onclick = () => {
      itemsBrief.parts.push({ name: `부분 ${itemsBrief.parts.length + 1}`, elements: [], side: "", move: "tilt", keep: "",
                              strength: "normal", repeat: "loop", from: 0, to: 20, count: 1, pivot: "bottom", reverse: false });
      itemsFocus = itemsBrief.parts.length - 1;
      itemsEdited();
      toast("프리뷰의 박스를 눌러 움직일 곳을 고릅니다");
    };
    acts.append(add);
    blocks.push(acts);
    if (itemsBrief.impossible?.length) {
      const no = document.createElement("div");
      no.className = "brief-graphic";
      no.innerHTML = `<b>만들 수 없는 항목</b>` + itemsBrief.impossible.map((x) =>
        `<div class="brief-row"><span>${esc(x.asked)}</span><span class="brief-what">${esc(x.why)}</span></div>`).join("");
      blocks.push(no);
    }
    $("items-card").replaceChildren(...blocks);
    sayItemsState();
  }
  // a row of chips: [value, label]; the one picked pressed; marked when it is not what the card started with
  function chipRow(label, options, value, was, onpick) {
    const r = document.createElement("div");
    r.className = "brief-row" + (was !== undefined && value !== was ? " changed" : "");
    const k = document.createElement("span");
    k.className = "brief-key";
    k.textContent = label;
    const chips = document.createElement("span");
    chips.className = "brief-chips";
    for (const [v, text] of options) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "brief-chip"; b.textContent = text;
      b.setAttribute("aria-pressed", String(v === value));
      b.onclick = (e) => { e.stopPropagation(); onpick(v); };
      chips.append(b);
    }
    r.append(k, chips);
    return r;
  }
  function partBlock(part, i) {
    const was = itemsFrom?.parts?.[i] || {};
    const box = document.createElement("div");
    box.className = "brief-graphic item-part" + (i === itemsFocus ? " picked" : "");
    box.onclick = () => { if (itemsFocus !== i) { itemsFocus = i; renderItemsEditor(); renderItemsOverlay(); } };
    const top = document.createElement("div");
    top.className = "brief-row";
    const name = document.createElement("input");
    name.className = "brief-gname"; name.value = part.name; name.maxLength = 20;
    name.onchange = () => { part.name = name.value.trim() || part.name; itemsEdited(false); };
    name.onclick = (e) => e.stopPropagation();
    const where = document.createElement("span");
    where.className = "brief-what";
    where.textContent = part.elements.length ? `프리뷰 박스 ${part.elements.length}개` +
      (part.side ? ` · ${part.side === "L" ? "화면 왼쪽" : "화면 오른쪽"}만` : "") : "움직일 곳을 프리뷰에서 고르세요";
    const del = document.createElement("button");
    del.type = "button"; del.className = "danger"; del.textContent = "빼기";
    del.onclick = (e) => {
      e.stopPropagation();
      itemsBrief.parts.splice(i, 1);
      itemsFrom?.parts?.splice(i, 1);
      itemsFocus = Math.min(itemsFocus, itemsBrief.parts.length - 1);
      itemsEdited();
    };
    top.append(name, where, del);
    box.append(top);
    const set = (key, clear) => (v) => { part[key] = v; if (clear) delete part.amount; itemsEdited(); };
    if (part.elements.some((n) => elementOf(n)?.across) || part.side) {
      box.append(chipRow("쪽", [["", "전체"], ["L", "화면 왼쪽"], ["R", "화면 오른쪽"]], part.side, was.side, set("side")));
    }
    const moves = Object.entries(itemsInfo.moves).map(([k, m]) => [k, m.label]);
    const keepable = part.keep && !/^u_/.test(part.keep);  // (a kind of the code's: kept as it moves every item of it)
    box.append(chipRow("움직임", [...(keepable ? [["keep", `지금 그대로 (${keepName(part.keep)})`]] : []), ...moves],
                       part.move, was.move, (v) => {
      if (v !== "keep" && part.move !== v) { part.pivot = itemsInfo.moves[v].pivot; delete part.amount; }
      part.move = v;
      itemsEdited();
    }));
    if (part.move === "keep") return box;
    // (a saved move's exact amount shows no strength chip pressed till one is pressed)
    box.append(chipRow("세기", Object.entries(itemsInfo.strengths).map(([k, s]) => [k, s.label]),
                       part.amount != null ? "" : part.strength, was.amount != null ? "" : was.strength, set("strength", true)));
    box.append(chipRow("반복", [["loop", "1초마다"], ["once", "한 번"]], part.repeat, was.repeat, (v) => {
      part.repeat = v;
      const end = v === "once" ? itemsInfo.once : itemsInfo.period;
      if (part.to > end) part.to = end;
      itemsEdited();
    }));
    box.append(chipRow("횟수", [[1, "1번"], [2, "2번"], [3, "3번"]], part.count, was.count, set("count")));
    if (ITEM_REVERSE[part.move]) {
      box.append(chipRow("방향", [[false, "기본"], [true, ITEM_REVERSE[part.move]]], part.reverse, was.reverse, set("reverse")));
    }
    box.append(chipRow("기준점", itemsInfo.pivots.map((p) => [p, ITEM_PIVOTS[p] || p]), part.pivot, was.pivot, set("pivot")));
    // the frames it moves over, the rest still
    const end = part.repeat === "once" ? itemsInfo.once : itemsInfo.period;
    const span = document.createElement("div");
    span.className = "brief-row" + (was.from !== undefined && (part.from !== was.from || part.to !== was.to) ? " changed" : "");
    const key = document.createElement("span");
    key.className = "brief-key"; key.textContent = "구간";
    const num = (v, onv) => {
      const n = document.createElement("input");
      Object.assign(n, { type: "number", min: 0, max: end, step: 1, value: v });
      n.onclick = (e) => e.stopPropagation();
      n.onchange = () => { const x = Math.round(Number(n.value)); if (Number.isFinite(x)) onv(x); };
      return n;
    };
    const hint = document.createElement("span");
    hint.className = "brief-hint";
    hint.textContent = `${end}프레임 중 움직이는 프레임 (나머지는 쉼, 한 번에 ${itemsInfo.moves[part.move].span}프레임 이상)`;
    span.append(key, num(part.from, set("from")), document.createTextNode("~"), num(part.to, set("to")), hint);
    box.append(span);
    return box;
  }
  function itemsEdited(preview = true) {
    renderItemsEditor();
    renderItemsOverlay();
    if (!preview) return;
    clearTimeout(itemsTimer);
    itemsTimer = setTimeout(renderItemsPreview, 350);  // (a few changes in a row: one preview)
  }
  $("btn-items-revert").onclick = () => {
    if (!itemsInfo) return;
    itemsBrief = copyOf(itemsInfo.brief);
    itemsFrom = copyOf(itemsInfo.brief);
    itemsFocus = itemsBrief.parts.length ? 0 : -1;
    itemsFixes = []; itemsAskFixes = [];
    itemsEdited();
  };
  $("btn-items-save").onclick = async () => {
    if (!itemsInfo || itemsSaving) return;
    const empty = itemsBrief.parts.find((p) => !p.elements.length);
    if (empty) { toast(`${empty.name}: 움직일 곳을 프리뷰에서 하나 이상 골라 주세요`); return; }
    if (!itemsBrief.parts.length && !confirm(`${itemsInfo.item}의 움직이는 부분을 모두 뺄까요?`)) return;
    itemsSaving = true;
    renderItemsEditor();
    const item = itemsInfo.item;
    try {
      const got = await fetchJson("api/item-motion/save", { method: "POST", headers: { "Content-Type": "application/json" },
                                                            body: JSON.stringify({ item, brief: itemsBrief }) });
      toast(`${item} 저장함 · 아이템을 다시 생성합니다. 앱에 넣으려면 패키지 탭에서 다시 만듭니다` +
            (got.fixes?.length ? ` · 고친 곳: ${got.fixes.join(" · ")}` : ""));
      rigJob = got.job;
      renderProgress(got.job);
      itemsSaving = false;
      await pickItem(item, { again: true });   // (the card from the settings as saved)
      pollJob(got.job.id).then(() => { if (mode === "items") renderItemsList(); });
    } catch (e) {
      toast(`저장하지 못했습니다: ${e.message}`);
    } finally {
      itemsSaving = false;
      renderItemsEditor();
    }
  };

  // ---- the preview: 편집's face, skin and hair with the item alone, moving by the card as it is
  function itemsAvatar() {
    const sel = effectiveSelection(selection), out = {};
    for (const k of ITEM_AVATAR_KEYS) if (sel[k] != null) out[k] = sel[k];
    return effectiveSelection(out);
  }
  async function renderItemsPreview() {
    if (mode !== "items") return;
    const frame = $("frame"), token = ++itemsToken;
    renderItemsOverlay();
    if (!itemsInfo) {
      drawAvatar(frame, itemsAvatar(), { animate: false, emoji: false });
      $("scrub").max = "0"; playerLength(0);
      itemsStatus("");
      return;
    }
    const face = selectedItemId("faceexpression", selection) || "";
    if (!FACE_PREFIXES.some((p) => face.startsWith(p))) {
      drawAvatar(frame, itemsAvatar(), { animate: false, emoji: false });
      itemsStatus("이 아바타의 얼굴은 아직 모션을 지원하지 않습니다. 편집 탭에서 인상 1~4 얼굴로 바꿔 주세요.");
      return;
    }
    const brief = { ...itemsBrief, parts: itemsBrief.parts.filter((p) => p.elements.length) };
    try {
      const got = await fetchJson("api/item-motion/preview", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item: itemsInfo.item, brief, selection: itemsAvatar() }) });
      if (token !== itemsToken || mode !== "items") return;
      itemsFixes = got.fixes || [];
      if (!got.lottie) { itemsStatus("조각이 없는 아이템이 있어 재생하지 못했습니다"); return; }
      playItemsLottie(got.lottie);
      sayItemsState();
    } catch (e) {
      if (token === itemsToken) itemsStatus(`프리뷰를 만들지 못했습니다: ${e.message}`);
    }
  }
  function playItemsLottie(data) {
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
    playerLength(data.op, data.fr);
    anim.addEventListener("enterFrame", () => { $("scrub").value = String(Math.floor(anim.currentFrame)); });
    anim.addEventListener("complete", () => { rigPaused = true; $("btn-play").textContent = "▶"; });
    $("btn-play").textContent = "❚❚";
  }
  // the elements' boxes over the preview (canvas px): the focused part's picked ones solid (one side of an element
  // across the middle, when the part moves that side); a click picks or drops the smallest box under it
  const CANVAS_W = 545, CANVAS_H = 763;
  function renderItemsOverlay() {
    const box = $("item-overlay");
    const part = itemsBrief?.parts?.[itemsFocus];
    box.hidden = mode !== "items" || !part;
    if (box.hidden) return;
    const picked = new Set(part.elements);
    const shown = (e) => (picked.has(e.n) && e.across && part.side ?
      (part.side === "L" ? [e.box[0], e.box[1], itemsInfo.mid, e.box[3]] : [itemsInfo.mid, e.box[1], e.box[2], e.box[3]]) : e.box);
    box.innerHTML = `<svg viewBox="0 0 ${CANVAS_W} ${CANVAS_H}" preserveAspectRatio="xMidYMid meet">` +
      itemsInfo.elements.map((e) => {
        const b = shown(e);
        return `<rect class="el${picked.has(e.n) ? " on" : ""}" x="${b[0]}" y="${b[1]}" width="${b[2] - b[0]}" height="${b[3] - b[1]}"></rect>`;
      }).join("") + "</svg>";
  }
  $("item-overlay").onclick = (ev) => {
    const svg = $("item-overlay").querySelector("svg"), part = itemsBrief?.parts?.[itemsFocus];
    if (!svg || !part) return;
    const pt = svg.createSVGPoint();
    pt.x = ev.clientX; pt.y = ev.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM().inverse());
    const area = (b) => (b[2] - b[0]) * (b[3] - b[1]);
    const under = itemsInfo.elements.filter((e) => p.x >= e.box[0] && p.x <= e.box[2] && p.y >= e.box[1] && p.y <= e.box[3])
      .sort((a, b) => area(a.box) - area(b.box));
    if (!under.length) return;
    const n = under[0].n, at = part.elements.indexOf(n);
    if (at >= 0) part.elements.splice(at, 1); else part.elements = [...part.elements, n].sort((a, b) => a - b);
    itemsEdited();
  };
