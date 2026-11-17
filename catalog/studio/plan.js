// Avatar Studio (모션 만들기's plan, 연출안: the card the designer reads, picks, removes and comments on before a make).
// One of the studio's scripts, loaded after create.js and before brief.js: it uses what create.js declares (createJob,
// makeMotion, askPlan, showCreateDraft, setCreateMark, createMarks, createMark, markLabel, createContinuing, ANCHOR_NAMES,
// usageText, renderCreateForm…) and, when it runs, brief.js's preview overlay (renderBriefOverlay, briefDrag, briefFace);
// create.js calls openPlan, closePlan, renderPlan, planBlock, planStatus, planDiscardOk, planAnew, planAnewOk, planMakeMark
// and planMarkPicked, and reads PLAN_ANEW and PLAN_ANEW_TIP.
"use strict";

  // 연출안 받기 asks the AI for the plan of the request (api/motion-plan, a job on the make's queue). The card opens in
  // the middle column under the request: the length and how the AI read the request, then each item in sentences (its
  // summary, what moves and how, the code motion it borrows from, its choices: checkboxes when many may be on, radios
  // when one), a new graphic's stretch, place and shape candidates (pictures the server drew), what cannot be made as
  // asked with the ways it can (one to pick), the length. Choosing changes words and times only, at once, with no AI
  // asked; a way that adds a graphic needs 「다시 다듬기」 first. Comments are kept on their items: 「다시 다듬기」 sends
  // them all at once, 「이대로 만들기」 sends them as instructions for their items. Meanwhile, when the plan has graphics
  // new in it, the preview stands at rest and those are drawn over it to drag (brief.js); a plan without them plays the
  // draft shown (planHoldsPreview). An item's title row folds and opens it (folded: the row and its summary only).
  // The plan job's result as the card holds it, or null (no card): {plan (as the designer leaves it), ai (as the AI and
  // the server gave it: what the card marks changes against), asked ({request, base, style, continuing, mark, scope}:
  // what it was asked with), face ({canvas, r, anchors (px), sizes (r)} of the avatar shown, or null), fresh (the names
  // of the graphics new in this plan: only these are drawn on the preview), checks ({graphic: [lines]}: said before the
  // make), candidates ({graphic: [data URLs]}: the shape candidates as the server drew them), picked (the graphic lit on
  // the preview), own (the v of the draft whose own plan this is, opened by 이어서 고치기), fixes, usage, mode, open (the
  // items whose comment box is open), flow ({id, label, about} of the stages the plan has now: the flow's radio of its
  // own), flowOrder (the flows' ids in the order the radios show them), flowStages ({flow id: {graphic: [first, last]}}:
  // the graphics' shown stages last used with each flow left, given back when it is chosen again), flowTexts ({flow id:
  // {summary, details}}: the flow item's words with each flow left, given back when it is chosen again; a flow chosen
  // the first time is told by its own line), folded (the items shown folded: every one of a draft's own plan; going on
  // from a draft with its plan sent, those as they were in it), diff (Map item id -> "changed" | "new": going on from a
  // draft with its plan sent, the items not as they were in it, 「바뀜」, and those it had not, 「새 항목」)}
  let createPlan = null;

  const PLAN_FPS = 30;                       // (the motions' frame rate)
  const PLAN_LENGTHS = [30, 60, 90, 120];    // 1~4초 (motion_edit.FRAMES: 30~120 from scratch)
  const PLAN_MAX_COMMENT = 300;              // (motion_plan.MAX_COMMENT)
  const PLAN_MAX_LABEL = 30, PLAN_MAX_ABOUT = 120;  // (motion_plan.MAX_LABEL, MAX_ABOUT: a flow's)
  // what stops 이대로 만들기 (motion_plan.plan_block's, in its order)
  const PLAN_NOTHING = "만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 다듬기」를 눌러 주세요";
  const PLAN_PICK_WAY = "그대로 만들 수 없는 요청의 만들 방법을 골라 주세요";
  const PLAN_REFINE = "새 그림이 더해지는 방법을 골랐습니다. 「다시 다듬기」를 눌러 주세요";
  // under the comment box of an item whose shape or stage times are locked (a graphic's, the flow's)
  const PLAN_LOCKED = "모양과 구간 시간은 「다시 다듬기」에서만 바뀝니다";
  // a base item of a 기호 칸 mark that is not the one picked there: out of the make (motion_plan.held_to_mark)
  const PLAN_MARK_OUT = "기호 칸에서 고르지 않아 빠집니다";
  const PLAN_FIRST_FLOW = "처음 안";         // the radio of the stages the card opened with
  const PLAN_SIZE_NAMES = new Map([["half", "기호의 ½"], ["mark", "기호만큼"], ["double", "기호의 2배"], ["head", "머리만큼"],
                                   ["own", "원래 크기"]]);

  const planClone = (x) => JSON.parse(JSON.stringify(x));
  const planSame = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  // seconds as the card says them ("0.4", "2")
  const planSecs = (f) => String(Number((f / PLAN_FPS).toFixed(2)));
  const planSpan = (a, b) => `(${planSecs(a)}~${planSecs(b)}초)`;
  const planNum = (v) => String(Math.round(v * 100) / 100);
  // a list or a map of the job's result, as the card reads it (a key looked up only when the map has it)
  const planList = (v) => (Array.isArray(v) ? v : []);
  const planOwn = (map, key) => (map && typeof map === "object" && Object.hasOwn(map, key) ? map[key] : undefined);
  // the shape candidates' pictures of a graphic: a data URL the server wrote, or null (none is drawn from anything else)
  const planPicture = (p, name, k) => {
    const url = planList(planOwn(p.candidates, name))[k];
    return typeof url === "string" && url.startsWith("data:image/svg+xml") ? url : null;
  };
  // the lines said of a graphic before the make (motion_plan.plan_checks)
  const planChecks = (p, name) => planList(planOwn(p.checks, name)).filter((t) => typeof t === "string" && t);

  // the mark the make goes with (the 기호 칸 is the one that counts): the draft's the card was asked going on from, else
  // the one picked now; "" none
  const planMakeMark = (p) => (p?.asked?.continuing ? p.asked.continuing.mark || "" : createMark || "");
  // a plan's graphic of an item, and its index
  const planGraphicOf = (plan, item) => plan.graphics.findIndex((g) => g.name === item.graphic);
  // the marks of the 기호 칸 a base item is a layer of (motion_plan.item_marks: each of its parts a mark's part, as
  // api/motion-create/face gives them), in its parts' order; [] for another item, and till the marks have come
  function planItemMarks(item) {
    if (!item.base || !item.parts.length || !createMarks) return [];
    const byPart = new Map([...createMarks].filter(([, x]) => x.part).map(([m, x]) => [x.part, m]));
    return item.parts.every((part) => byPart.has(part)) ? item.parts.map((part) => byPart.get(part)) : [];
  }
  // whether the 기호 칸 leaves a base item of its marks out: none of its marks is the one the make goes with (the make
  // shows only that one: motion_plan.held_to_mark)
  const planMarkOut = (p, item) => {
    const marks = planItemMarks(item);
    return marks.length > 0 && !marks.includes(planMakeMark(p));
  };
  // the 기호 칸 fixed to the draft's mark (the card asked going on from a draft, or one gone on from now)
  const planMarkFixed = (p) => !!p.asked?.continuing || !!createContinuing;
  // the picked mark brought back into a base item of its marks that the designer had taken out (a mark picked in the
  // 기호 칸 by hand is the same as 되돌리기 on its item): called when the 기호 칸 changes
  function planMarkPicked(m) {
    if (!createPlan || !m) return;
    for (const item of createPlan.plan.items) if (planItemMarks(item).includes(m)) item.removed = false;
  }

  // whether an item is something the make makes (motion_plan._makes): a base's layer removed, or one of the plan's own
  // kept (not the flow's, nor a mark offered that the 기호 칸 has not got)
  const planMakes = (p, i) => i.kind !== "flow" &&
    (i.removed ? i.base : !i.base && !(i.kind === "mark" && i.offer_mark && i.offer_mark !== planMakeMark(p)));
  // why 이대로 만들기 cannot go ("" it can), p a card (createPlan): as motion_plan.plan_block, in its order. Nothing to
  // make (no item that makes something, no graphic kept and no mark in the 기호 칸), an ask with no way picked, a way
  // picked that adds a graphic
  function planBlock(p) {
    const plan = p.plan;
    const own = plan.items.some((i) => planMakes(p, i));
    const gone = new Set(plan.items.filter((i) => i.kind === "graphic" && i.removed).map((i) => i.graphic));
    const kept = plan.graphics.some((g) => !gone.has(g.name));
    if (!own && !kept && !planMakeMark(p)) return PLAN_NOTHING;
    const picked = plan.asks.map((a) => a.ways.find((w) => w.id === a.picked) || null);
    if (picked.some((w) => !w)) return PLAN_PICK_WAY;
    if (picked.some((w) => w.adds)) return PLAN_REFINE;
    return "";
  }
  // the comments on the card (what 「다시 다듬기」 counts)
  const planComments = (plan) => plan.items.filter((i) => i.comment.trim()).length;
  const planRefineText = (p) => {
    const n = planComments(p.plan);
    return `다시 다듬기${n ? ` (코멘트 ${n})` : ""}`;
  };
  // whether an item differs from the AI's: removed, its choices, and the flow's stages and length (the flow item) or
  // its graphic's place, shown stages and shape (a graphic's). A comment is not a change of the plan (its box shows it)
  function planItemChanged(p, item) {
    const was = p.ai.items.find((x) => x.id === item.id);
    if (!was) return false;
    if (item.removed !== was.removed || !planSame(item.options, was.options)) return true;
    if (item.kind === "flow") return !planSame(p.plan.stages, p.ai.stages);
    if (item.kind === "graphic") return planGraphicChanged(p, item.graphic);
    return false;
  }
  // whether a graphic's place, shown stages or shape picked differ from the AI's (what was said of it before the make,
  // motion_plan.plan_checks, was worked out for the AI's: no longer shown then)
  function planGraphicChanged(p, name) {
    const g = p.plan.graphics.find((x) => x.name === name), w = p.ai.graphics.find((x) => x.name === name);
    const place = (x) => x && [x.kind, x.anchor, x.at, x.box, x.size, x.stages, x.picked];
    return !planSame(place(g), place(w));
  }
  // whether the designer changed anything on the card, comments too (what 닫기 and 연출안 받기 would throw away)
  const planEdited = (p) => !planSame(p.plan, p.ai);
  // the card's changes thrown away only with a yes (what: the button's words)
  const planDiscardOk = (what) => !createPlan || !planEdited(createPlan) ||
    confirm(`연출안에서 바꾼 내용이 사라집니다. ${what}?`);
  // 연출안 받기 while a card is open reads 「다시 연출안 생성하기」: it throws the card away and asks anew, and says so
  // first, every time (planAnewOk). Not over the draft's own card opened by 이어서 고치기: that one goes with the new
  // request as the plan it changes (askPlan)
  const PLAN_ANEW = "다시 연출안 생성하기";
  const PLAN_ANEW_TIP = "지금 연출안을 초기화하고 위의 요청 글로 연출안을 새로 받습니다. 지금 연출안을 고치려면 「다시 다듬기」를 누릅니다";
  const PLAN_ANEW_TITLE = "연출안을 다시 생성할까요?";
  const PLAN_ANEW_TEXT = "지금 연출안이 초기화됩니다. 연출안에서 고른 선택지, 뺀 항목, 고른 모양, 코멘트가 모두 사라지고, " +
    "위의 요청 글로 연출안을 새로 받습니다. 요청 글과 이미지, 베이스, 이력의 시안은 그대로 남습니다.\n\n" +
    "지금 연출안을 고쳐서 쓰려면 「취소」를 누르고 연출안 아래의 「다시 다듬기」를 누르세요.";
  const planAnew = () => !!createPlan && !(createContinuing && createPlan.own === createContinuing.v);
  const planAnewOk = () => askYes(PLAN_ANEW_TITLE, PLAN_ANEW_TEXT, { ok: "다시 하기", cancel: "취소" });
  // 다시 다듬기 asks first only when it would lose something: the request changed (the plan then comes anew whole) with
  // the card changed, or an item with a comment the designer changed (the AI rewrites it). Items with no comment come
  // back as they were left (the server keeps them)
  function planRefineOk(p, request) {
    const lost = request.trim() !== p.asked.request.trim() ? planEdited(p)
      : p.plan.items.some((i) => i.comment.trim() && planItemChanged(p, i));
    return !lost || confirm("연출안에서 바꾼 내용이 사라집니다. 다시 다듬을까요?");
  }

  // whether the card holds the preview at rest (its new graphics drawn over it to drag): a card open with graphics new
  // in its plan, or with no draft shown, while 「모션 재생」 has not been pressed. Else the preview plays the draft shown
  const planHoldsPreview = () => !!createPlan &&
    !((createReplay || !createPlan.fresh.length) && createDrafts.some((x) => x.v === createShown));
  // how an item of a plan asked going on from a draft differs from that draft's plan (prev): "new" (no item of its id
  // there), "changed" (its title, summary, details, options with their `on`, source or graphic not as there; the flow
  // item by its stages), "" the same. The designer's own fields (removed, the graphic's picked) are not in the AI's
  // answer, so they are not compared: planCarry brings them over to an item the same
  const planGraphicFor = (plan, item) => plan.graphics.find((g) => item.graphic && g.name === item.graphic) ?? null;
  function planDiffOf(plan, item, prev) {
    const was = prev.items.find((x) => x.id === item.id);
    if (!was) return "new";
    if (item.kind === "flow") return planSame(plan.stages, prev.stages) ? "" : "changed";
    const graphic = (pl, i) => { const g = planGraphicFor(pl, i); if (!g) return null; const { picked, ...rest } = g; return rest; };
    const content = (pl, i) => [i.title, i.summary, i.details, i.options, i.source, graphic(pl, i)];
    return planSame(content(plan, item), content(prev, was)) ? "" : "changed";
  }
  // an item the AI left as it was in the draft's plan (planDiffOf ""): the designer's removal and the picked shape of
  // its graphic as they were there (plan changed in place). Not the flow's, nor a base item of the 기호 칸's marks (the
  // 기호 칸 decides those: planMarkOut)
  function planCarry(plan, item, prev) {
    const was = prev.items.find((x) => x.id === item.id);
    if (!was || item.kind === "flow" || (item.kind === "mark" && item.base) || planItemMarks(item).length) return;
    item.removed = !!was.removed;
    const g = planGraphicFor(plan, item), w = planGraphicFor(prev, was);
    if (g && w && Number.isInteger(w.picked) && w.picked >= 0 && w.picked < g.candidates.length) g.picked = w.picked;
  }

  // ---- the card
  function openPlan(result, asked) {
    const given = result?.plan;
    if (!given || typeof given !== "object" || !Array.isArray(given.items) || !Array.isArray(given.graphics)) {
      toast("연출안을 읽지 못했습니다. 다시 받아 주세요");
      return;
    }
    const plan = planClone(given);  // (the designer's fields carried over into it: planCarry)
    const fresh = planList(result.fresh).filter((n) => typeof n === "string");
    const flowItem = plan.items.find((i) => i.kind === "flow");
    const ids = new Set(plan.flows.map((f) => f.id));
    let first = "first";
    for (let k = 2; ids.has(first); k++) first = `first_${k}`;
    // a draft's own plan opens folded; one asked going on from a draft with its plan sent opens what changed from it
    const prev = asked?.previous && Array.isArray(asked.previous.items) && Array.isArray(asked.previous.graphics)
      ? asked.previous : null;
    const folded = new Set(), diff = new Map();
    for (const item of plan.items) {
      const how = result.own == null && prev ? planDiffOf(plan, item, prev) : "";
      if (how) diff.set(item.id, how);
      else if (result.own != null || prev) {
        folded.add(item.id);
        // (as the AI left it: removed and its shape as the designer had them, so it is not marked as changed)
        if (result.own == null) planCarry(plan, item, prev);
      }
    }
    createReplay = false;  // (a card anew: the preview as it says)
    createPlan = { plan: planClone(plan), ai: planClone(plan), asked, face: briefFace(result.face), fresh, folded, diff,
                   checks: result.checks && typeof result.checks === "object" ? result.checks : {},
                   candidates: result.candidates && typeof result.candidates === "object" ? result.candidates : {},
                   picked: plan.graphics.find((g) => fresh.includes(g.name))?.name ?? null,
                   own: result.own ?? null, fixes: planList(result.fixes), usage: result.usage || null, mode: result.mode,
                   open: new Set(plan.items.filter((i) => i.comment).map((i) => i.id)),
                   flow: { id: first, label: PLAN_FIRST_FLOW, about: (flowItem?.summary || "").slice(0, PLAN_MAX_ABOUT) },
                   flowOrder: [first, ...plan.flows.map((f) => f.id)], flowStages: {}, flowTexts: {} };
    briefDrag = null;
    renderPlan();
    if (mode === "create") showCreateDraft();
  }
  function closePlan() {
    if (!createPlan) return;
    createPlan = null;
    createReplay = false;
    briefDrag = null;
    renderPlan();
    if (mode === "create") showCreateDraft();
  }
  function renderPlan() {
    const card = $("create-plan"), p = createPlan;
    card.hidden = !p;
    card.innerHTML = p ? planHtml(p, { busy: !!createJob || !!createBlocked() }) : "";
    // (the card's buttons as they may go now, why 이대로 만들기 cannot go, and 연출안 받기's words, which follow whether a
    // card is open: renderCreateForm)
    renderCreateForm();
  }
  // a comment typed kept without drawing the card again (that would take the focus going on to the next field, or a
  // button being clicked, away): its item's 💬 and 「다시 다듬기」's count, and the buttons (renderCreateForm)
  function planSoft() {
    const p = createPlan, card = $("create-plan");
    for (const el of card.querySelectorAll(".plan-cm-link")) {
      const item = p.plan.items.find((i) => i.id === el.dataset.item);
      if (!item) continue;
      el.textContent = item.comment.trim() ? "💬 코멘트 1" : "💬 코멘트";
      el.classList.toggle("on", !!item.comment.trim());
    }
    const refine = card.querySelector("button[data-act='refine']");
    if (refine) refine.textContent = planRefineText(p);
    renderCreateForm();
    return true;
  }
  function planStatus() {
    const p = createPlan;
    if (p.own) return `v${p.own}의 연출안을 고치는 중 · 새 그림은 이 시안에 있던 것이라 프리뷰에서 고치지 않습니다(코멘트나 요청 글로 고칩니다).`;
    if (!p.face) return "연출안을 고르는 중 · 이 아바타의 기준점을 받지 못해 새 그림의 자리·영역은 프리뷰에서 고칠 수 없습니다.";
    const playing = !planHoldsPreview();
    if (!overlayItems(p.plan, p.face, p.fresh).length) {
      return playing ? "연출안을 고르는 중 · 프리뷰에서 옮길 새 그림이 없어 시안을 재생합니다." : "연출안을 고르는 중 · 프리뷰는 쉬는 자세입니다.";
    }
    if (playing) return "연출안을 고르는 중 · 시안을 재생하는 동안은 새 그림의 상자를 그리지 않습니다. 「프리뷰에서 고르기」를 누르면 다시 보입니다.";
    return "연출안을 고르는 중 · 새 그림의 점선 상자와 원을 끌어 자리·영역을 정합니다. 효과를 고른 채 빈 곳을 끌면 새로 그립니다.";
  }

  // the card's HTML (p: a card, as createPlan holds it). The AI's and the designer's words (the reading, the items'
  // titles, sentences and sources, the choices, the stages, the asks and their ways, the comments, the fixes) only ever
  // go through esc; a shape candidate is an <img> of the server's data URL only. An item other than the AI's is marked
  // "changed"; one the AI rewrote from a comment 「코멘트 반영」; one the AI marked as the request's core (`key`) 「핵심」,
  // coloured (a plan kept from before 핵심 has none)
  function planHtml(p, { busy = false } = {}) {
    const plan = p.plan, out = [];
    out.push(`<div class="plan-head"><b>연출안 (${planSecs(plan.frames)}초)</b>` +
      `<button type="button" class="link" data-act="close" title="연출안을 닫습니다(만들지 않습니다)">닫기</button></div>`);
    if (plan.read) out.push(`<div class="plan-read">${esc(plan.read)}</div>`);
    plan.items.forEach((item) => out.push(planItemHtml(p, item)));
    out.push(planLengthHtml(p));
    plan.asks.forEach((a, i) => out.push(planAskHtml(p, a, i)));
    if (p.fixes.length) {
      out.push(`<div class="create-sub"><b>고친 곳 ${p.fixes.length}</b><ul>${p.fixes.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>`);
    }
    if (p.usage) out.push(`<div class="create-usage">연출안: ${esc(usageText(p.usage, p.mode))}</div>`);
    out.push(`<p class="plan-hint">요청 글이나 코멘트를 고친 뒤 「다시 다듬기」를 누르면 연출안을 새로 받습니다. 코멘트 없는 항목은 고른 그대로 ` +
      `남고, 코멘트로 고쳐진 항목에는 「코멘트 반영」이 붙습니다</p>`);
    out.push(`<p class="plan-block" role="status" hidden></p>`);  // (why 이대로 만들기 cannot go: renderCreateForm)
    const off = busy ? " disabled" : "";
    out.push(`<div class="plan-buttons"><button type="button" data-act="refine"${off} ` +
      `title="요청 글과 모든 코멘트를 보내 연출안을 다시 받습니다. 코멘트 없는 항목은 고른 그대로 둡니다">${esc(planRefineText(p))}</button>` +
      `<button type="button" data-act="direct"${off} title="연출안을 쓰지 않고 위의 요청 글로 바로 만듭니다">연출안 없이 바로 만들기</button>` +
      `<button type="button" class="primary" data-act="make"${off} title="이 연출안(고른 것, 뺀 항목, 코멘트)과 요청 글·이미지로 모션을 만듭니다">` +
      `이대로 만들기</button></div>`);
    return out.join("");
  }
  // a choice as a box or a dot to tick (name: the radios' group, "" a checkbox), its name and line; tag: markup after
  // the name, extra: after the line (the card's own words, never the AI's)
  function planChoice({ act, data, on, label, about = "", name = "", tag = "", extra = "" }) {
    const type = name ? "radio" : "checkbox";
    return `<label class="${name ? "plan-rd" : "plan-ck"}${on ? " on" : ""}"><input type="${type}"${name ? ` name="${esc(name)}"` : ""} ` +
      `data-act="${act}" ${data}${on ? " checked" : ""}><span><b>${esc(label)}</b>${tag}` +
      `${about ? `<br>${esc(about)}` : ""}${extra}</span></label>`;
  }
  // the ✕ / 되돌리기 of an item's head: none on the flow (the timing of every other item); a base item of the 기호 칸's
  // marks is taken out and brought back through the 기호 칸 (none while it is fixed to a draft's mark)
  function planXHtml(p, item, data, out) {
    if (item.kind === "flow") return "";
    const marks = planItemMarks(item);
    if (marks.length && (planMarkFixed(p) || (out && !createMarks?.has(marks[0])))) return "";
    if (out) return `<button type="button" class="link plan-x" data-act="restore" ${data}${marks.length
      ? ` title="기호 칸에서 「${esc(markLabel(marks[0]))}」을(를) 다시 고릅니다"` : ""}>되돌리기</button>`;
    const title = marks.length ? "기호 칸을 비우고 이 기호를 뺍니다"
      : item.base ? "베이스의 이 층을 빼고 쉬는 자세로 둡니다" : "이 항목을 빼고 만듭니다";
    return `<button type="button" class="link plan-x" data-act="remove" ${data} title="${title}">✕ 빼기</button>`;
  }
  // why an item taken out is out: the designer's ✕, or the 기호 칸 that has not got its mark (that one with what the
  // designer can do of it)
  function planOutHint(p, item) {
    if (!planMarkOut(p, item)) {
      return item.base ? "뺀 항목입니다. 베이스의 이 층을 빼고 쉬는 자세로 둡니다" : "뺀 항목입니다. 만들기에 쓰이지 않습니다";
    }
    const label = esc(markLabel(planItemMarks(item)[0]));
    return `${item.removed ? "✕ 빼기로 기호 칸을 비웠습니다. " : ""}${PLAN_MARK_OUT}` +
      (planMarkFixed(p) ? ". 이어서 고치는 중에는 기호 칸이 시안의 것으로 정해져 있습니다"
        : `. 「되돌리기」를 누르면 기호 칸에서 「${label}」을(를) 고릅니다`);
  }
  function planItemHtml(p, item) {
    const plan = p.plan, id = esc(item.id), data = `data-item="${id}"`;
    const said = item.comment.trim(), folded = p.folded.has(item.id), open = !folded && p.open.has(item.id);
    const out = item.removed || planMarkOut(p, item), how = p.diff.get(item.id);
    // (the title row folds and opens the item: a press on it anywhere but its buttons, or on its ▸ / ▾)
    const head = `<div class="plan-item-head" data-fold="${id}"><button type="button" class="link plan-fold" data-act="fold" ${data} ` +
      `aria-expanded="${!folded}" aria-label="${folded ? "항목 펼치기" : "항목 접기"}" title="${folded ? "펼칩니다" : "접습니다"}">` +
      `${folded ? "▸" : "▾"}</button><b>${esc(item.title || item.id)}</b>` +
      (item.key ? `<span class="plan-badge plan-key" title="AI가 이 요청의 핵심으로 고른 항목입니다. 먼저 확인해 보세요">핵심</span>` : "") +
      (how === "new" ? `<span class="plan-badge plan-new" title="이어서 고치는 시안의 연출안에 없던 항목입니다">새 항목</span>`
        : how === "changed" ? `<span class="plan-badge plan-diff" title="이어서 고치는 시안의 연출안에서 바뀐 항목입니다">바뀜</span>` : "") +
      (item.revised ? `<span class="plan-badge" title="다시 다듬으며 코멘트대로 고쳐 쓴 항목입니다">코멘트 반영</span>` : "") +
      (item.base ? `<span class="plan-tag" title="베이스가 이미 하는 층입니다">베이스</span>` : "") +
      `<span class="plan-item-acts"><button type="button" class="link plan-cm-link${said ? " on" : ""}" data-act="comment-open" ${data} ` +
      `aria-expanded="${open}" title="이 항목에만 적용할 코멘트를 적습니다">💬 코멘트${said ? " 1" : ""}</button>` +
      planXHtml(p, item, data, out) + `</span></div>`;
    const body = [];
    if (item.summary) body.push(`<div class="plan-sum">${esc(item.summary)}</div>`);
    if (folded) {
      // (folded: the title row and the summary only)
    } else if (out) {
      body.push(`<div class="plan-hint">${planOutHint(p, item)}</div>`);
    } else {
      const gi = item.kind === "graphic" ? planGraphicOf(plan, item) : -1;
      if (item.kind === "flow") {
        body.push(`<ol class="plan-desc">${plan.stages.map((s) => `<li><b>${esc(s.name)}</b>: ${esc(s.about)} ` +
          `<span class="plan-t">${planSpan(s.from, s.to)}</span></li>`).join("")}</ol>`);
        if (item.details.length) body.push(`<ul class="plan-desc">${item.details.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`);
      } else {
        const lines = item.details.map((t) => `<li>${esc(t)}</li>`);
        if (gi >= 0) lines.push(...planGraphicLines(p, plan.graphics[gi], gi));
        if (lines.length) body.push(`<ul class="plan-desc">${lines.join("")}</ul>`);
      }
      if (item.source?.text) body.push(`<span class="plan-src">참고: ${esc(item.source.text)}</span>`);
      if (item.options) {
        const multi = item.options.multi;
        body.push(`<div class="plan-hint">${multi ? "여러 개 고를 수 있습니다. 하나도 고르지 않으면 이 항목은 움직이지 않습니다"
          : "하나만 고릅니다"}</div>`);
        body.push(item.options.list.map((o) => planChoice({ act: "option", data: `${data} data-option="${esc(o.id)}"`, on: o.on,
          label: o.label, about: o.about, name: multi ? "" : `plan-option-${item.id}` })).join(""));
      }
      if (item.kind === "flow" && plan.flows.length) body.push(planFlowsHtml(p));
      if (gi >= 0) body.push(planShapesHtml(p, plan.graphics[gi], gi));
      if (item.kind === "mark" && item.offer_mark) body.push(planOfferHtml(p, item));
    }
    if (open) {
      const locked = item.kind === "graphic" || item.kind === "flow";
      body.push(`<div class="plan-cm"><label class="plan-cm-label" for="plan-cm-${id}">코멘트 (이 항목에만 적용)</label>` +
        `<textarea id="plan-cm-${id}" data-act="comment" ${data} maxlength="${PLAN_MAX_COMMENT}" rows="2" ` +
        `placeholder="이 항목을 어떻게 바꾸면 좋을지 적습니다">${esc(item.comment)}</textarea>` +
        `<div class="plan-cm-acts"><span class="plan-hint">「다시 다듬기」를 누르면 이 항목에 반영됩니다. 「이대로 만들기」에도 함께 갑니다</span>` +
        `<button type="button" class="link" data-act="comment-clear" ${data}>지우기</button></div>` +
        (locked ? `<div class="plan-hint plan-locked">${PLAN_LOCKED}</div>` : "") + `</div>`);
    }
    const cls = `plan-item${item.key ? " key" : ""}${planItemChanged(p, item) ? " changed" : ""}${out ? " removed" : ""}` +
      `${folded ? " folded" : ""}` +
      `${item.kind === "graphic" && p.picked === item.graphic ? " picked" : ""}`;
    return `<div class="${cls}" ${data} data-kind="${esc(item.kind)}">${head}${body.join("")}</div>`;
  }
  // the other flows, one to pick: the stages the plan has now (its own radio) and each of plan.flows, in the order the
  // card opened with
  function planFlowsHtml(p) {
    const now = p.flow, flows = p.plan.flows;
    const order = [...p.flowOrder, ...flows.map((f) => f.id).filter((id) => !p.flowOrder.includes(id))];
    const radios = order.map((id) => {
      const f = id === now.id ? now : flows.find((x) => x.id === id);
      if (!f) return "";
      return planChoice({ act: "flow", data: `data-flow="${esc(f.id)}"`, on: f === now, label: f.label, about: f.about,
                          name: "plan-flow", tag: f === now ? " (지금 안)" : "" });
    });
    return `<div class="plan-hint">흐름은 하나만 고릅니다. 고르면 위의 구간이 바로 바뀝니다</div>${radios.join("")}`;
  }
  // a graphic's 언제 and 어디·크기 lines
  function planGraphicLines(p, g, gi) {
    const stages = p.plan.stages, last = stages.length - 1;
    const [a, b] = g.stages.map((k) => Math.min(Math.max(k, 0), last));
    const when = a === b ? `「${esc(stages[a].name)}」 구간에 보입니다`
      : `「${esc(stages[a].name)}」부터 「${esc(stages[b].name)}」까지 보입니다`;
    const anchor = esc(ANCHOR_NAMES.get(g.anchor) || g.anchor);
    const fresh = p.fresh.includes(g.name);
    let where;
    if (g.kind === "effect") {
      const [x0, y0, x1, y1] = g.box;
      where = `${anchor} 기준 ${planNum(x1 - x0)}×${planNum(y1 - y0)}r 영역(효과가 보이는 전체 범위)`;
    } else {
      const off = g.at[0] || g.at[1] ? `에서 (${planNum(g.at[0])}, ${planNum(g.at[1])})r` : "";
      where = `${anchor}${off} · ${esc(PLAN_SIZE_NAMES.get(g.size) || g.size)}`;
    }
    const how = !fresh ? "베이스나 이전 시안에 있던 그림이라 프리뷰에서 고치지 않습니다"
      : !p.face ? "이 아바타의 기준점을 받지 못해 프리뷰에서 고칠 수 없습니다"
      : g.kind === "effect" ? "프리뷰의 점선 상자를 끌어 바꿀 수 있습니다" : "프리뷰의 원을 끌어 옮길 수 있습니다";
    const pick = fresh && p.face ? ` <button type="button" class="link" data-act="pick" data-g="${gi}" aria-pressed="${p.picked === g.name}">` +
      `${p.picked === g.name ? "프리뷰에서 고르는 중" : "프리뷰에서 고르기"}</button>` : "";
    return [`<li><b>언제</b>: ${when} <span class="plan-t">${planSpan(stages[a].from, stages[b].to)}</span></li>`,
            `<li><b>어디·크기</b>: ${where}. ${how}${pick}</li>`];
  }
  // a graphic's shape candidates (the server's pictures, one to pick) and what is said of it before the make (only while
  // it is as the AI gave it: the server worked it out for that shape, place and stretch)
  function planShapesHtml(p, g, gi) {
    const shapes = g.candidates.map((c, k) => {
      const url = planPicture(p, g.name, k), on = g.picked === k;
      return `<label class="plan-shape${on ? " on" : ""}"><input type="radio" name="plan-shape-${esc(g.name)}" data-act="shape" ` +
        `data-g="${gi}" data-k="${k}"${on ? " checked" : ""}>${url ? `<img src="${esc(url)}" alt="">` : ""}` +
        `<small><b>${esc(c.label)}</b>${c.about ? `<br>${esc(c.about)}` : ""}</small></label>`;
    });
    return `<div class="plan-hint">모양은 하나만 고릅니다. 고른 모양 그대로 그립니다</div><div class="plan-shapes">${shapes.join("")}</div>` +
      (planGraphicChanged(p, g.name) ? "" : planChecks(p, g.name).map((t) => `<div class="plan-warn">${esc(t)}</div>`).join(""));
  }
  // a mark item's offer: 「기호 칸에서 고르기」 puts that mark in the 기호 칸 (the make shows only the mark picked there)
  function planOfferHtml(p, item) {
    const m = item.offer_mark, label = esc(markLabel(m)), on = planMakeMark(p) === m;
    const fixed = !!p.asked?.continuing || !!createContinuing;
    const why = on ? `기호 칸에 「${label}」을(를) 골랐습니다` : fixed ? "이어서 고치는 중에는 기호 칸이 시안의 것으로 정해져 있습니다"
      : `누르면 기호 칸이 「${label}」(으)로 바뀝니다. 누르지 않으면 이 기호는 나오지 않습니다`;
    return `<div class="plan-offer"><button type="button" data-act="offer" data-item="${esc(item.id)}"` +
      `${on || fixed || !createMarks?.has(m) ? " disabled" : ""}>기호 칸에서 고르기</button><span class="plan-hint">${why}</span></div>`;
  }
  // 길이: 1~4초 (and the plan's own when it is none of them), one to pick; a base keeps its own
  function planLengthHtml(p) {
    const frames = p.plan.frames, locked = !!p.asked?.base;
    const all = PLAN_LENGTHS.includes(frames) ? PLAN_LENGTHS : [...PLAN_LENGTHS, frames].sort((a, b) => a - b);
    const radios = all.map((f) => `<label class="plan-rd${f === frames ? " on" : ""}"><input type="radio" name="plan-frames" ` +
      `data-act="frames" data-frames="${f}"${f === frames ? " checked" : ""}${locked ? " disabled" : ""}>` +
      `<span><b>${planSecs(f)}초</b></span></label>`).join("");
    const hint = locked ? `베이스 길이 ${frames}프레임(${planSecs(frames)}초)으로 정해져 있습니다`
      : "하나만 고릅니다. 길이를 바꾸면 흐름의 구간이 같은 비율로 늘거나 줄어듭니다";
    return `<div class="plan-item plan-length${frames !== p.ai.frames ? " changed" : ""}"><div class="plan-item-head"><b>길이</b></div>` +
      `<div class="plan-lengths">${radios}</div><div class="plan-hint">${hint}</div></div>`;
  }
  // what cannot be made as asked: why, and the ways it can be (one to pick; one that adds a graphic needs a refine)
  function planAskHtml(p, a, i) {
    const was = p.ai.asks[i];
    const ways = a.ways.map((w) => planChoice({ act: "way", data: `data-ask="${i}" data-way="${esc(w.id)}"`, on: a.picked === w.id,
      label: w.label, about: w.about, name: `plan-ask-${i}`,
      extra: a.picked === w.id && w.adds ? `<span class="plan-need">다시 다듬기 필요</span>` : "" }));
    return `<div class="plan-ask${was && was.picked !== a.picked ? " changed" : ""}" data-ask="${i}">` +
      `<b>그대로는 만들 수 없는 요청: 「${esc(a.asked)}」</b><span>${esc(a.why)}</span>` +
      `<div class="plan-hint">아래 방법 중 하나만 고릅니다. 고른 방법이 연출안에 항목으로 더해집니다</div>${ways.join("")}</div>`;
  }

  // ---- what the card's buttons and choices do (d: the element's dataset; el: the element, for an input's value)
  // the length changed: the stages' edges (and each other flow's) in the same proportion, each a frame at least, the
  // last to the end
  function setPlanFrames(plan, frames) {
    const scale = (stages) => {
      const was = stages.length ? stages[stages.length - 1].to : frames, n = stages.length;
      let start = 0;
      stages.forEach((s, i) => {
        s.from = start;
        s.to = i === n - 1 ? frames : Math.min(Math.max(Math.round(s.to * frames / was), start + 1), frames - (n - 1 - i));
        start = s.to;
      });
    };
    scale(plan.stages);
    plan.flows.forEach((f) => scale(f.stages));
    plan.frames = frames;
  }
  // another flow chosen: its stages are the plan's, the stages it had go back among the flows in its place (to choose
  // again). The graphics' shown stages of the flow left are kept by its id (the card's own: flowStages); a flow chosen
  // before gets them back, one chosen the first time has each graphic's kept within its stages' count. The flow item
  // tells the flow chosen: its summary and details of the flow left are kept by its id (flowTexts) and given back, a
  // flow chosen the first time told by its own line (its `about`, no details: those were of another flow)
  function swapFlow(p, id) {
    const k = p.plan.flows.findIndex((f) => f.id === id);
    if (k < 0) return false;
    const f = p.plan.flows[k], was = p.flow;
    const item = p.plan.items.find((i) => i.kind === "flow");
    if (item) {
      p.flowTexts[was.id] = { summary: item.summary, details: [...item.details] };
      const back = Object.hasOwn(p.flowTexts, f.id) ? p.flowTexts[f.id] : { summary: f.about, details: [] };
      item.summary = back.summary;
      item.details = [...back.details];
    }
    p.flowStages[was.id] = Object.fromEntries(p.plan.graphics.map((g) => [g.name, [...g.stages]]));
    p.plan.flows[k] = { id: was.id, label: was.label.slice(0, PLAN_MAX_LABEL), about: was.about.slice(0, PLAN_MAX_ABOUT),
                        stages: p.plan.stages };
    p.plan.stages = planClone(f.stages);
    p.flow = { id: f.id, label: f.label, about: f.about };
    const last = p.plan.stages.length - 1, kept = Object.hasOwn(p.flowStages, f.id) ? p.flowStages[f.id] : {};
    for (const g of p.plan.graphics) {
      const back = Object.hasOwn(kept, g.name) ? kept[g.name] : g.stages;
      g.stages = back.map((s) => Math.min(Math.max(s, 0), last));
    }
    return true;
  }
  function planAct(d, el = null) {
    const p = createPlan;
    if (!p) return false;
    const plan = p.plan, item = d.item !== undefined ? plan.items.find((i) => i.id === d.item) : null;
    const g = d.g !== undefined ? plan.graphics[Number(d.g)] : null;
    switch (d.act) {
      case "fold":
        if (!item) return false;
        if (p.folded.has(item.id)) p.folded.delete(item.id); else p.folded.add(item.id);
        break;
      case "comment-open":  // (on a folded item: it opens, with its comment box)
        if (!item) return false;
        if (p.folded.has(item.id)) { p.folded.delete(item.id); p.open.add(item.id); }
        else if (p.open.has(item.id)) p.open.delete(item.id); else p.open.add(item.id);
        break;
      case "comment":  // (typed: kept without drawing the card again)
        if (!item) return false;
        item.comment = String(el?.value ?? "").slice(0, PLAN_MAX_COMMENT);
        return planSoft();
      case "comment-clear": if (!item) return false; item.comment = ""; p.open.delete(item.id); break;
      // (a base item of the 기호 칸's marks goes through the 기호 칸: ✕ empties it, 되돌리기 picks its mark again, so the
      // make never brings back a mark taken out: the 기호 칸 decides, motion_plan.held_to_mark)
      case "remove": {
        if (!item || item.kind === "flow") return false;
        const marks = planItemMarks(item);
        if (marks.length && planMarkFixed(p)) return false;
        item.removed = true;
        if (marks.includes(planMakeMark(p))) setCreateMark("");
        break;
      }
      case "restore": {
        if (!item) return false;
        const marks = planItemMarks(item);
        if (marks.length && planMarkFixed(p)) return false;
        if (planMarkOut(p, item)) {
          if (!createMarks?.has(marks[0])) return false;
          item.removed = false;
          setCreateMark(marks[0]);
        } else {
          item.removed = false;
        }
        break;
      }
      case "option": {
        const o = item?.options?.list.find((x) => x.id === d.option);
        if (!o) return false;
        if (item.options.multi) o.on = el ? !!el.checked : !o.on;
        else item.options.list.forEach((x) => { x.on = x === o; });
        break;
      }
      case "flow": if (!swapFlow(p, String(d.flow ?? ""))) return false; break;
      case "shape": {
        const k = Number(d.k);
        if (!g || !Number.isInteger(k) || k < 0 || k >= g.candidates.length) return false;
        g.picked = k;
        break;
      }
      case "frames": {
        const f = Number(d.frames);
        if (p.asked?.base || !Number.isInteger(f) || f < 1) return false;
        setPlanFrames(plan, f);
        break;
      }
      case "way": {
        const a = plan.asks[Number(d.ask)];
        if (!a || !a.ways.some((w) => w.id === d.way)) return false;
        a.picked = d.way;
        break;
      }
      case "offer": {
        const m = item?.offer_mark;
        if (!m || !createMarks?.has(m) || p.asked?.continuing || createContinuing) return false;
        setCreateMark(m);
        break;
      }
      case "pick": {  // (it needs the boxes: a draft played by 「모션 재생」 gives the preview back to the card)
        if (!g) return false;
        // (while 「모션 재생」 plays, the press only brings the boxes back, with that graphic picked)
        p.picked = createReplay ? g.name : p.picked === g.name ? null : g.name;
        if (!createReplay) break;
        createReplay = false;
        renderPlan();
        if (mode === "create") showCreateDraft();
        return true;
      }
      case "refine": return askPlan(p.asked.request, { refine: true });
      case "direct": return makeMotion();
      case "make": {  // (stopped as the line over the button says: planBlock)
        const why = planBlock(p);
        if (why) { toast(why); return false; }
        return makeMotion({ plan: planClone(plan) });
      }
      case "close": if (!planDiscardOk("닫을까요")) return false; closePlan(); return true;
      default: return false;
    }
    renderPlan();
    renderBriefOverlay();
    return true;
  }
  // the element of the card a choice was made on, found again after the card was drawn anew (the focus kept on it)
  function planRefocus(d) {
    const keys = ["act", "item", "option", "flow", "g", "k", "frames", "ask", "way"].filter((k) => d[k] !== undefined);
    const sel = keys.map((k) => `[data-${k}="${String(d[k]).replace(/["\\]/g, "\\$&")}"]`).join("");
    $("create-plan").querySelector?.(sel)?.focus?.();
  }
  (() => {
    const card = $("create-plan");
    card.onclick = (e) => {
      const t = e.target.closest?.("button[data-act]");
      if (!t) {  // (a press on an item's title row, not on one of its buttons: the item folded or opened)
        const row = e.target.closest?.(".plan-item-head[data-fold]");
        if (row && planAct({ act: "fold", item: row.dataset.fold }) === true) planRefocus({ act: "fold", item: row.dataset.fold });
        return;
      }
      if (t.disabled) return;
      const d = { ...t.dataset };
      const done = planAct(d, t) === true;
      if (done && d.act === "comment-open" && createPlan?.open.has(d.item)) {
        $("create-plan").querySelector?.(`textarea[data-item="${d.item}"]`)?.focus?.();
      } else if (done && d.act === "fold") planRefocus(d);
    };
    card.onchange = (e) => {
      const t = e.target;
      if (!t.matches?.("input[data-act]")) return;
      const d = { ...t.dataset };
      if (planAct(d, t) === true) planRefocus(d);
    };
    card.oninput = (e) => { if (e.target.matches?.("textarea[data-act='comment']")) planAct(e.target.dataset, e.target); };
  })();
