// Avatar Studio: 헤어 · 악세사리 · 바디템 (an item's own secondary motion, apart from any avatar; a hair's bending).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use (it is loaded after plan.js: planChoice, planSame, planClone; itemedit.js,
// after it, is the item editor's screen: its tab, its preview's switch, leaving it).
// Two tabs of the 움직임 group, after 아바타, as 편집 groups the items: 악세사리 (헤드웨어 · 헤드템 · 페이스템) and 바디템
// (아이템 · 백아이템), one panel (#panel-items) with the slots of the tab open (ITEM_TABS). The list: the items of those
// slots, those with a motion badged (모션), those the catalog version in use added badged 신규 (and filtered by 신규, shown
// when something is new) and those to realign badged 다시 맞춰야 함 (manifest.catalog, api/manifest: its settings may not fit
// the new drawing: the reason in the badge's title and leading its bar's state), all shown; the preview column shows the item picked moving as it is saved (as the
// editor opens it: an accessory alone, a hair on 편집's avatar); an item picked opens a bar at the bottom whose 생성 / 수정 opens the item
// editor (mode "itemedit", #panel-itemedit) on it: its saved settings as a plan (연출안, POST api/item-motion/item:
// pipeline/item_plan.py's plan_of_rules), shown as a card like 모션 만들기's: a moving part an item, in sentences, with
// what it keeps or borrows, where it moves (picked on the preview's boxes: no element names shown), its choices (one
// on), a comment, ✕. The designer writes a request and 연출안 받기 asks the AI once (POST api/item-motion/plan, a job)
// for the plan; 「다시 다듬기」 sends the card with its comments (the server keeps what has no comment). Choices change
// the preview at once with no AI: the server turns the plan into settings (item_plan.brief_of_plan ->
// item_brief.rules_of) and plays the item on the face, skin and hair of 편집's avatar (POST api/item-motion/preview).
// 저장 writes the settings (POST api/item-motion/save: the version folder's accessory_parts.json, catalogs/<version>/;
// git's catalog/accessory_parts.json is the tests' and the engine fixtures' and a first load's seed) and the server rigs the item again
// (a generate job). The AI's and the designer's words only ever go through esc.
// 헤어 (pipeline/hair_motion.py, hair_plan.py): every hair bends by default (its ends follow the head); its card's parts
// are its front and back hair whole (no boxes to pick), each moving by 따라 출렁 and 바람 살랑 at a strength; the bar says
// what it does once the server told it (asked once a hair); the editor shows it on the avatar by default, in a motion
// picked in a box (#itemedit-motion); the settings go to the version folder's hair_motion.json.
"use strict";
  // why a make or a change is shut by the header's 파츠 v2 (avatar.js partsBlocked; not loaded in the node tests)
  const itemsPartsBlocked = () => (typeof partsBlocked === "function" ? partsBlocked() : "");

  // the tabs (their modes) and the slots each shows, in 편집's order
  const ITEM_TABS = { hairitems: ["hair"], accitems: ["headwear", "headitem", "faceitem"], bodyitems: ["bddeco", "bditem"] };
  const itemsMode = (m = mode) => Object.hasOwn(ITEM_TABS, m);
  const ITEM_AVATAR_KEYS = ["faceexpression", "faceexpression_palette", "hair", "hair_palette"];
  // what stops a save (item_plan.plan_block's, after an item with no place to move)
  const ITEM_NO_PLACE = "움직일 곳을 프리뷰에서 하나 이상 골라 주세요";
  const ITEM_PICK_WAY = "그대로 만들 수 없는 요청의 만들 방법을 골라 주세요";
  const ITEM_REFINE = "새 부분이 더해지는 방법을 골랐습니다. 「다시 다듬기」를 눌러 주세요";
  const ITEM_MAX_COMMENT = 300;  // (item_plan.MAX_COMMENT)
  const ITEM_BY_COMMENTS = "코멘트대로 고쳐 주세요";  // (the request of a refine of the saved settings' card, by its comments)
  // 「자동 추천」's request (an accessory with no motion): put in the request box, so the designer sees what was asked and
  // can change it; the rules are docs/accessory-motion-guide.md's (slow and calm, move then rest, a slight turn, a rigid
  // thing never bends)
  const ITEM_RECOMMEND = "이 아이템의 그림을 보고 어울리는 보조 모션을 하나 추천해 주세요. 실제로 움직일 만한 부분(날개, 귀, 리본, " +
    "매달린 장식, 손에 든 것 등) 1~2곳만 고르고, 느리고 잔잔하게 움직였다가 쉬게 합니다. 회전은 아주 살짝만 하고, 단단한 물건은 " +
    "까딱이거나 둥실 뜨게 하며, 양쪽이 짝인 부분은 서로 거울처럼 움직이게 합니다.";
  // 「다시 연출안 생성하기」: 연출안 받기 with the AI's card open throws it away; asked first, every time
  const ITEM_ANEW = "다시 연출안 생성하기";
  const ITEM_ANEW_TEXT = "지금 연출안이 초기화됩니다. 연출안에서 고른 선택지, 뺀 부분, 움직이는 곳, 코멘트가 모두 사라지고, " +
    "위의 요청 글로 연출안을 새로 받습니다. 저장된 움직임은 그대로 남습니다.\n\n" +
    "지금 연출안을 고쳐서 쓰려면 「취소」를 누르고 연출안 아래의 「다시 다듬기」를 누르세요.";
  const itemsSlotOf = { hairitems: "hair", accitems: "headwear", bodyitems: "bddeco" };  // (the slot each tab shows: kept as it was left)
  // the item picked in a list as the server told it (api/item-motion/item: its saved settings as a plan, a hair's
  // places): the list's preview and a hair's bar (asked once an item, again after a save); the motion the editor
  // previews a hair in (#itemedit-motion; the server's pick first)
  const itemsListInfo = {};
  const itemsListFailed = {};  // (an item the server did not tell: why, said; asked again when picked again)
  const itemsListAsking = {};  // (an item being asked: its request, which the editor opened meanwhile waits for)
  let itemsListToken = 0, itemsListShown = null;  // (the list's preview asked last; the item it plays)
  let itemsHairMotion = null;
  const HAIR_PARTS = { front: "앞머리", back: "뒷머리" };
  const HAIR_STRENGTHS = { weak: "약하게", normal: "보통", strong: "세게" };
  const isHair = (slot) => slot === "hair";
  // 「뒷머리 따라 출렁 세게, 바람 약하게」: a part of a hair as its settings move it
  function hairPartText(part, s) {
    const bits = [];
    if (s.follow !== "off") bits.push(`따라 출렁 ${HAIR_STRENGTHS[s.follow]}`);
    if (s.wind) bits.push(`바람 ${HAIR_STRENGTHS[s.wind]}`);
    return `${HAIR_PARTS[part]} ${bits.length ? bits.join(", ") : "움직이지 않음"}`;
  }
  // 「앞머리 따라 출렁 보통 · 뒷머리 따라 출렁 세게, 바람 약하게」 (「고침 · 」 first when a designer changed it), or why it
  // does not move
  function hairMotionText(info) {
    const parts = Object.keys(info?.places || {});
    if (!parts.length) return "짧아서 움직이지 않음";
    return (info.saved ? "고침 · " : "") + parts.map((p) => hairPartText(p, info.settings[p])).join(" · ");
  }
  // what moves of an item on its own, in words ("" for none): a hair's parts that bend and move (manifest "hairMotion",
  // catalog_rig.store_info: none for a hair too short to bend or turned off), an accessory's kinds (accessoryMotionText).
  // The lists' 「모션」 badge (헤어 · 악세사리 · 바디템, 편집)
  function itemMotionText(slot, item) {
    if (!isHair(slot)) return accessoryMotionText(item);
    return Object.entries(manifest?.hairMotion?.[item] || {}).map(([p, s]) => hairPartText(p, s)).join(" · ");
  }
  let itemsFilter = "all";
  // what the catalog version in use says by "slot/id" (manifest.catalog: items it added, items whose settings may not fit
  // their new drawing and why); read with care: an older server, or a version with no previous one, says nothing
  const catalogAdded = () => new Set(manifest?.catalog?.added || []);
  const catalogRealign = () => manifest?.catalog?.realign || {};
  let itemsInfo = null;   // the item as the server told it (api/item-motion/item): its elements, its saved plan
  // the card, or null (no item): {plan (as the designer leaves it), ai (as the AI or the save gave it: what changes are
  // marked against), saved (the plan as last saved from this card: the saved settings' card as opened, the card as
  // saved; null for one not saved), request (what it was asked with; "" the saved settings'), fromAi, fixes, usage,
  // mode, open (the items whose comment box is open), folded (the items shown folded)}
  let itemsCard = null;
  let itemsPicked = null;  // the item picked in the list (its bar at the bottom: 생성 or 수정), or null
  let itemsActionsClosed = false;  // (its bar closed by ✕: open again when an item is picked)
  let itemsFocus = null;  // the item whose elements the preview's boxes pick (its id), or null
  let itemsToken = 0, itemsTimer = 0, itemsFixes = [], itemsSaving = false, itemsJob = null;
  // the editor's preview: the item alone (the server cuts it to its area) or on 편집's avatar; the area its Lottie
  // shows ([x0, y0, x1, y1], canvas px: the boxes' viewBox), the Lottie and its player (「모션 재생」, the exports)
  let itemsAlone = true, itemsBox = [0, 0, 545, 763], itemsLottie = null, itemsAnim = null;
  const itemsBoxOf = {};  // item -> the area its last preview alone had (its still alone is cut to it: drawItemStill)

  // whether the card would save what is saved: its plan with no comment (a comment goes to 다시 다듬기, never into the
  // settings) as last saved from it; and whether the designer changed anything since it came (comments too: what
  // leaving the editor or opening another version would throw away)
  const noComments = (plan) => ({ ...plan, items: plan.items.map((i) => ({ ...i, comment: "" })) });
  const itemsSaved = () => !!itemsCard?.saved && planSame(noComments(itemsCard.plan), noComments(itemsCard.saved));
  const itemsChangedSince = () => !!itemsCard && !planSame(itemsCard.plan, itemsCard.ai);
  function newCard(plan, { fromAi = false, request = "", fixes = [], usage = null, mode: how = null, saved = false } = {}) {
    return { plan: planClone(plan), ai: planClone(plan), saved: saved ? planClone(plan) : null, request, fromAi, fixes, usage,
             mode: how, open: new Set(plan.items.filter((i) => i.comment).map((i) => i.id)), folded: new Set() };
  }

  function openItems() {
    $("items-offline").hidden = SERVER;
    $("items-main").hidden = !SERVER;
    if (!SERVER) return;
    // (the item open is of the other tab's slots: the card goes, the tab's list comes; the pick too)
    if (itemsInfo && !ITEM_TABS[mode].includes(itemsInfo.slot)) dropItem();
    if (itemsPicked && !ITEM_TABS[mode].some((k) => slots[k]?.items.some((i) => i.id === itemsPicked))) itemsPicked = null;
    renderItemsList();
    renderItemsActions();
    renderItemsEditor();
    if (!aiSettings) loadAiSettings().then(renderItemsAi).catch(renderItemsAi);
    renderItemsAsk();
  }
  // what the AI connection shuts (createBlocked), drawn again once it is known or changed (settings.js's save): the
  // editor's 연출안 받기 and the bar's 자동 추천
  function renderItemsAi() {
    if (itemsMode()) renderItemsActions();
    renderItemsAsk();
  }
  function leaveItems() {
    $("item-overlay").hidden = true;
    $("items-list-hint").hidden = true;
    itemsToken++;
    itemsListToken++;
    itemsListShown = null;  // (another tab draws the frame: the list plays its item anew when it is back)
    clearTimeout(itemsTimer);
  }
  function dropItem() {
    itemsInfo = null; itemsCard = null; itemsFocus = null; itemsFixes = [];
    $("items-request").value = "";
  }

  // ---- the list
  function renderItemsList() {
    const tab = itemsMode() ? mode : "accitems";
    const slotsHere = ITEM_TABS[tab].filter((k) => slots[k]?.items.length);
    if (!slotsHere.includes(itemsSlotOf[tab])) itemsSlotOf[tab] = slotsHere[0];
    const slot = itemsSlotOf[tab];
    $("items-slots").replaceChildren(...slotsHere.map((k) => button(slotLabel(k), k === slot, () => {
      itemsSlotOf[tab] = k; renderItemsList();
    })));
    $("items-slots").hidden = slotsHere.length < 2;  // (헤어: one slot, nothing to pick)
    const added = catalogAdded(), realign = catalogRealign();
    if (itemsFilter === "new" && !added.size) itemsFilter = "all";  // (nothing new left to filter by)
    const filters = [["all", "전체"], ["moving", "모션 있음"], ["still", "모션 없음"], ...(added.size ? [["new", "신규"]] : [])];
    $("items-filter").replaceChildren(...filters.map(([f, text]) =>
      button(text, f === itemsFilter, () => { itemsFilter = f; renderItemsList(); })));
    if (!slot) { $("items-grid").innerHTML = `<div class="note">이 묶음에 보일 아이템이 없습니다.</div>`; return; }
    // (a hair: one that bends and is not turned off, 「고침 · 」 in its title when a designer changed it)
    const moving = (id) => (isHair(slot) ? !!manifest?.hairMotion?.[id] : !!manifest?.accessories?.[id]?.length);
    const items = slots[slot].items.filter((i) => itemsFilter === "all" ||
      (itemsFilter === "new" ? added.has(`${slot}/${i.id}`) : (itemsFilter === "moving") === moving(i.id)));
    $("items-grid").replaceChildren(...items.map((item) => {
      const key = `${slot}/${item.id}`;
      const c = document.createElement("div");
      c.className = "cell" + (itemsPicked === item.id ? " selected" : "");
      const thumb = THUMBS[`${slot}/${item.id}`];
      c.innerHTML = (thumb ? `<img class="thumb" loading="lazy" src="${esc(thumb)}" alt="">` : `<div class="none">미리보기 없음</div>`) +
        `<div class="name">${esc(item.id)}</div>` + (moving(item.id) ? `<span class="badge motion">모션</span>` : "") +
        (added.has(key) ? `<span class="badge new">신규</span>` : "") +
        (realign[key] ? `<span class="badge realign" title="${esc(realign[key])}">다시 맞춰야 함</span>` : "");
      c.title = (isHair(slot) && manifest?.hairSettings?.[item.id] ? "고침 · " : "") + (itemMotionText(slot, item.id) || "모션 없음");
      c.onclick = () => pickListItem(item.id);
      return c;
    }));
    if (!items.length) $("items-grid").innerHTML = `<div class="note">이 묶음에 보일 아이템이 없습니다.</div>`;
  }
  // an item picked in the list: its bar at the bottom (nothing asked of the server till 생성 or 수정)
  function pickListItem(id) {
    const ask = SERVER && !itemsListInfo[id];  // (not told yet, or not told last time: asked)
    if (ask) delete itemsListFailed[id];
    itemsPicked = id;
    itemsActionsClosed = false;
    renderItemsList();
    renderItemsActions();
    renderListPreview();
    if (ask) askListInfo(id);
  }
  // the item picked asked of the server once (its preview a still with the ring, a hair's bar 「불러오는 중…」 meanwhile)
  async function askListInfo(id) {
    const asked = fetchJson("api/item-motion/item", { method: "POST", headers: { "Content-Type": "application/json" },
                                                      body: JSON.stringify({ item: id }) });
    itemsListAsking[id] = asked.catch(() => null);
    try {
      itemsListInfo[id] = await asked;
    } catch (e) {
      itemsListFailed[id] = e.message;  // (not kept as its answer: picked again, it is asked again)
    } finally {
      delete itemsListAsking[id];
    }
    if (itemsPicked !== id || !itemsMode()) return;
    renderItemsActions();
    renderListPreview();
  }
  // the list's preview column: the item picked moving as it is saved, as the editor opens it (an accessory alone, cut
  // to its area; a hair on 편집's avatar in the motion the server picks), its player under it, a line under it when it
  // does not move (no motion, a hair too short to bend); while it is asked and made, its still picture with the ring
  // over it (drawItemStill); or a line alone when there is none to show (nothing picked, failed). With nothing picked
  // (ghost), the place is not left white: 편집's avatar as a flat grey silhouette (.frame.ghost) where the item will go, the
  // same in every tab (헤어 too, with 편집's hair). The one playing is not asked again
  function sayListPreview(text, ghost = false) {
    frameBusy(false);
    destroyAvatar($("frame"));
    if (ghost) {
      drawAvatar($("frame"), itemsAvatar(), { emoji: false });
      $("frame").classList.add("ghost");
    }
    $("frame").style.background = "#fff";
    $("player").hidden = true;
    itemsListShown = null;
    $("items-list-hint").textContent = text;
    $("items-list-hint").hidden = !text;
  }
  async function renderListPreview() {
    if (!itemsMode()) return;
    const token = ++itemsListToken, id = itemsPicked;
    const slot = id && (ITEM_TABS[mode] || []).find((k) => slots[k]?.items.some((i) => i.id === id));
    const info = slot && itemsListInfo[id];
    if (!SERVER) return sayListPreview("");
    if (!slot) return sayListPreview("아이템을 고르면 그 아이템의 모션을 여기서 보여 줍니다", true);
    if (!info && itemsListFailed[id] !== undefined) return sayListPreview(`불러오지 못했습니다: ${itemsListFailed[id]}`);
    const alone = !isHair(slot) || !itemsFaceMoves();
    if (info && itemsListShown === id) return;
    // (while it is asked and its preview made: its still picture with the ring; alone, cut to its area once that is told)
    $("items-list-hint").hidden = true;
    $("player").hidden = true;
    itemsListShown = null;
    drawItemStill(slot, id, alone, info && (itemsBoxOf[id] || info.box));
    if (!info) return;
    // (one that does not move is drawn all the same, a line under it saying why. Whether it moves is its saved
    // settings': an effect alone, bubbles or a tail's sway, is no part on its card but moves)
    const note = isHair(slot) ? (Object.keys(info.places || {}).length ? "" : "이 헤어는 짧아서 휘지 않습니다(고개와 함께만 움직입니다)")
      : Object.keys(info.rules || {}).length ? "" : "이 아이템은 모션이 없습니다. 「생성」으로 만듭니다";
    try {
      const got = await fetchJson("api/item-motion/preview", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item: id, plan: info.plan, selection: itemsAvatar(), alone,
                               ...(isHair(slot) ? { motion: info.motion } : {}) }) });
      if (token !== itemsListToken || !itemsMode() || itemsPicked !== id) return;
      if (!got.lottie) return sayListPreview("조각이 없는 아이템이 있어 재생하지 못했습니다");
      frameBusy(false);
      if (alone && Array.isArray(got.box) && got.box.length === 4) itemsBoxOf[id] = got.box;
      $("items-list-hint").textContent = note;
      $("items-list-hint").hidden = !note;
      playItemsLottie(got.lottie, alone);
      itemsListShown = id;
      $("player").hidden = false;
    } catch (e) {
      if (token === itemsListToken) sayListPreview(`프리뷰를 만들지 못했습니다: ${e.message}`);
    }
  }
  // the bar of the item picked, as the 아바타 tab's (#motion-actions): 「백아이템 · backitem004」, whether it moves, and
  // 생성 (no motion yet) or 수정 and the red 「삭제」 (deleteItemMotion); none when nothing is picked or it was closed
  function renderItemsActions() {
    const bar = $("items-actions");
    const slot = itemsPicked && (ITEM_TABS[mode] || []).find((k) => slots[k]?.items.some((i) => i.id === itemsPicked));
    bar.hidden = !slot || itemsActionsClosed;
    if (bar.hidden) return;
    const moves = !!manifest?.accessories?.[itemsPicked]?.length;
    $("items-actions-name").textContent = `${slotLabel(slot)} · ${itemsPicked}`;
    // (an item to realign says so first, with why: a hair's state and an accessory's alike)
    const reason = catalogRealign()[`${slot}/${itemsPicked}`], lead = reason ? `다시 맞춰야 함 · ${reason} · ` : "";
    const edit = $("btn-items-edit"), del = $("btn-items-delete"), rec = $("btn-items-recommend");
    del.disabled = itemsDeleting;
    rec.hidden = isHair(slot) || moves;  // (a hair bends by default: nothing to recommend)
    const blocked = itemsPartsBlocked() || (typeof createBlocked === "function" ? createBlocked() : "");
    rec.disabled = !!blocked || !!itemsJob || !!createJob;
    rec.title = blocked || (rec.disabled ? "다른 연출안이나 모션을 만드는 중입니다. 끝나면 다시 할 수 있습니다"
      : "Claude가 아이템 그림을 보고 어울리는 움직임을 연출안으로 하나 만듭니다. 편집 화면에서 보고 고른 뒤 저장합니다");
    if (isHair(slot)) {  // (a hair bends by default: 수정, once the server told what it does; 생성 for one with both parts
      // off, its motion deleted; shut for one too short to bend)
      const info = itemsListInfo[itemsPicked], failed = itemsListFailed[itemsPicked];
      const places = Object.keys(info?.places || {});
      const bends = places.some((p) => info.settings[p].follow !== "off" || !!info.settings[p].wind);
      $("items-actions-state").textContent = lead + (info ? hairMotionText(info)
        : failed !== undefined ? `불러오지 못했습니다: ${failed}` : "불러오는 중…");
      edit.textContent = info && places.length && !bends ? "생성" : "수정";
      // (shut while it is asked and for a hair too short to bend; open when it was not told: the editor asks again)
      edit.disabled = (info ? !places.length : failed === undefined) || !!itemsPartsBlocked();
      edit.title = itemsPartsBlocked() || (info && edit.disabled ? "이 헤어는 짧아서 휘는 곳이 없습니다"
        : info && !bends ? "이 헤어의 움직임을 편집 화면에서 다시 만듭니다" : "이 헤어의 움직임을 편집 화면에서 고칩니다");
      del.hidden = !bends;
      del.disabled = itemsDeleting || !!itemsPartsBlocked();
      return;
    }
    edit.disabled = !!itemsPartsBlocked();
    del.disabled = itemsDeleting || !!itemsPartsBlocked();
    $("items-actions-state").textContent = lead + (moves ? `모션 있음 · ${accessoryMotionText(itemsPicked)}` : "모션 없음");
    edit.textContent = moves ? "수정" : "생성";
    edit.title = itemsPartsBlocked() || (moves ? "이 아이템의 모션을 편집 화면에서 고칩니다" : "이 아이템에 모션을 편집 화면에서 만듭니다");
    del.hidden = !moves;
  }
  $("btn-items-actions-close").onclick = () => { itemsActionsClosed = true; renderItemsActions(); };
  // 「삭제」: the item picked keeps no motion, once agreed to: no settings saved for it (api/item-motion/save: an
  // accessory's rules {}, out of accessory_parts.json; a hair's parts both off), its pieces made again (the save's
  // generate job), the item asked anew. 생성 makes it again
  const HAIR_OFF = { front: { follow: "off", wind: null }, back: { follow: "off", wind: null } };
  let itemsDeleting = false;
  async function deleteItemMotion() {
    const id = itemsPicked, slot = id && (ITEM_TABS[mode] || []).find((k) => slots[k]?.items.some((i) => i.id === id));
    if (!slot || itemsDeleting) return;
    const after = isHair(slot) ? "모든 모션에서 머리끝이 휘지 않고 고개와 함께만 움직입니다" : "모든 모션에서 이 아이템이 스스로 움직이지 않습니다";
    if (!confirm(`${slotLabel(slot)} · ${id}의 모션을 삭제할까요?\n${after}. 목록의 「생성」으로 다시 만들 수 있습니다.`)) return;
    itemsDeleting = true;
    renderItemsActions();
    try {
      const got = await fetchJson("api/item-motion/save", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(isHair(slot) ? { item: id, settings: HAIR_OFF } : { item: id, rules: {} }) });
      delete itemsListInfo[id];  // (its bar and preview: asked anew)
      itemsListShown = null;
      toast(`${id}의 모션을 삭제했습니다 · 아이템 조각을 다시 만드는 중`);
      try { await refreshManifest(); } catch { /* keep the old one */ }
      if (itemsMode() && itemsPicked === id) pickListItem(id);
      else if (itemsMode()) renderItemsList();
      pollJob(got.job.id).then(() => { if (itemsMode()) renderItemsList(); });
    } catch (e) {
      toast(`삭제하지 못했습니다: ${e.message}`);
    } finally {
      itemsDeleting = false;
      if (itemsMode()) renderItemsActions();
    }
  }
  $("btn-items-delete").onclick = deleteItemMotion;
  $("btn-items-edit").onclick = () => { if (itemsPicked && typeof openItemEditor === "function") openItemEditor(itemsPicked); };
  // 「자동 추천」: the editor opened on the item picked (as 생성), the request box given ITEM_RECOMMEND and 연출안 받기
  // pressed for it: the card and the preview come as for any request; nothing is saved till the designer saves
  $("btn-items-recommend").onclick = async () => {
    const id = itemsPicked;
    if (!id || typeof openItemEditor !== "function" || !(await openItemEditor(id))) return;
    if (itemsInfo?.item !== id) return;  // (it could not be read: the editor says why)
    $("items-request").value = ITEM_RECOMMEND;
    askItemPlan();
  };

  // the item asked of the server (api/item-motion/item: its elements, its saved settings as a plan), its card that plan
  // (the editor's: openItemEditor), unless `keepCard` (after a save: the card stays, only what is saved is read again)
  async function pickItem(id, { keepCard = false } = {}) {
    const token = ++itemsToken;
    itemsStatus("불러오는 중…");
    try {
      // (opened from the list: what the list was told of it or is being told, not asked again; after a save: anew)
      if (!keepCard && !itemsListInfo[id] && itemsListAsking[id]) await itemsListAsking[id];
      const info = (!keepCard && itemsListInfo[id]) ||
        await fetchJson("api/item-motion/item", { method: "POST", headers: { "Content-Type": "application/json" },
                                                  body: JSON.stringify({ item: id }) });
      if (token !== itemsToken) return;
      itemsInfo = info;
      itemsListInfo[id] = info;  // (the list's: what it is told is this)
      if (!keepCard || !itemsCard) {
        itemsCard = newCard(info.plan, { saved: true });
        itemsFocus = null;
        itemsFixes = [];
      }
      renderItemsList();
      renderItemsEditor();
      if (!keepCard) renderItemsPreview();
    } catch (e) {
      if (token === itemsToken) itemsStatus(`불러오지 못했습니다: ${e.message}`);
    }
  }

  // ---- the request: the AI asked once for the plan (to refine, the card with its comments goes with it)
  const itemsAnew = () => !!itemsCard?.fromAi;
  function renderItemsAsk() {
    const blocked = typeof createBlocked === "function" ? createBlocked() : "";
    const busy = !!itemsJob || !!createJob, ask = $("btn-items-plan");
    ask.disabled = !itemsInfo || busy || !!blocked;
    ask.textContent = itemsJob ? "연출안을 받는 중…" : itemsAnew() ? ITEM_ANEW : "연출안 받기";
    ask.title = blocked || (busy ? "다른 연출안이나 모션을 만드는 중입니다. 끝나면 다시 할 수 있습니다" : itemsAnew()
      ? "지금 연출안을 초기화하고 위의 요청 글로 연출안을 새로 받습니다. 지금 연출안을 고치려면 「다시 다듬기」를 누릅니다"
      : "Claude가 요청을 읽어 움직이는 부분마다 무엇이 언제 어떻게 움직이는지 문장으로 쓰고 고를 안을 냅니다. 고르고 코멘트를 단 뒤 저장합니다");
    $("items-connection").textContent = blocked ||
      ({ api: "요청은 API 키로 Anthropic에 갑니다", "claude-code": "요청은 이 맥의 Claude Code로 갑니다",
         fake: "시험용 가짜 연결: 지금 설정을 연출안으로 옮깁니다" }[aiSettings?.mode] || "");
    const card = $("items-card");
    card.querySelectorAll?.("button[data-act='refine']").forEach((b) => { b.disabled = busy || !!blocked; });
  }
  $("items-settings").onclick = (e) => { e.preventDefault(); openSettings(); };
  // 다시 다듬기 asks first only when it would lose something: the request changed (the plan comes anew whole) with the
  // card changed, or an item with a comment the designer changed (the AI rewrites it)
  function itemRefineOk(c, request) {
    const changed = (i) => !planSame(i, { ...c.ai.items.find((x) => x.id === i.id), comment: i.comment });
    // (the saved settings' card has no request of its own: the server takes it as the same one, as here)
    const lost = request.trim() !== (c.request || request).trim() ? !planSame(c.plan, c.ai)
      : c.plan.items.some((i) => i.comment.trim() && c.ai.items.some((x) => x.id === i.id) && changed(i));
    return !lost || confirm("연출안에서 바꾼 내용이 사라집니다. 다시 다듬을까요?");
  }
  // 연출안 받기 (refine: 「다시 다듬기」, the card's own request when the box is empty): whether the server took it
  async function askItemPlan({ refine = false } = {}) {
    if (!itemsInfo || itemsJob || createJob) return false;
    const c = itemsCard;
    // (다시 다듬기 with the box empty: the card's own request, or for the saved settings' card its comments alone)
    const request = $("items-request").value.trim() ||
      (refine ? c.request || (itemComments(c.plan) ? ITEM_BY_COMMENTS : "") : "");
    if (!request) { toast(refine ? "요청을 쓰거나 코멘트를 달아 주세요" : "요청을 써 주세요"); return false; }
    if (refine ? !itemRefineOk(c, request)
      : (itemsAnew() || itemsChangedSince()) && !(await askYes(itemsAnew() ? "연출안을 다시 생성할까요?" : "연출안을 받을까요?",
                                                          ITEM_ANEW_TEXT, { ok: "다시 하기", cancel: "취소" }))) return false;
    if (itemsJob || createJob) return false;  // (begun while it was asked)
    const item = itemsInfo.item, started = performance.now();
    const from = itemVersionId();  // (the version the card came from: the new one goes on from it)
    const body = { item, request, ...(refine ? { plan: planClone(c.plan), ...(c.request ? { planRequest: c.request } : {}) } : {}),
                   ...(from ? { from } : {}) };
    try {
      itemsJob = await fetchJson("api/item-motion/plan", { method: "POST", headers: { "Content-Type": "application/json" },
                                                           body: JSON.stringify(body) });
    } catch (e) {
      itemsJob = null;
      toast(e.status === 409 ? e.message : `연출안을 묻지 못했습니다: ${e.message}`);
      renderItemsAsk();
      return false;
    }
    renderItemsAsk();
    pollItemPlan(item, started);
    return true;
  }
  async function pollItemPlan(item, started) {
    try {
      let job;
      for (;;) {
        job = await fetchJson(`api/jobs/${itemsJob.id}`);
        if (job.state === "done" || job.state === "failed") break;
        itemsStatus(`연출안을 받는 중… ${((performance.now() - started) / 1000).toFixed(0)}초`);
        await new Promise((r) => setTimeout(r, 700));
      }
      itemsJob = null;
      if (job.state === "failed") throw new Error(job.message);
      if (itemsInfo?.item !== item) return;  // (another item picked meanwhile)
      const r = job.result;
      itemsCard = newCard(r.plan, { fromAi: true, request: r.request || "", fixes: r.fixes || [], usage: r.usage, mode: r.mode });
      itemsFocus = null;
      addItemVersion("plan", r.draftId, r.request || "", r.plan);
      const cost = r.usage?.costUsd;
      toast(`연출안을 받았습니다 (${((performance.now() - started) / 1000).toFixed(0)}초${cost ? `, 약 $${cost.toFixed(3)}` : ""})`);
      itemsEdited();
    } catch (e) {
      itemsJob = null;
      itemsStatus(`연출안을 받지 못했습니다: ${e.message}`);
    } finally {
      renderItemsAsk();
    }
  }
  $("btn-items-plan").onclick = () => askItemPlan();

  // ---- the card
  function itemsStatus(text) { $("items-status").textContent = text; }
  function sayItemsState() {
    const parts = [];
    if (itemsCard && !itemsSaved()) parts.push("저장하지 않은 변경이 있습니다");
    if (itemsFixes.length) parts.push("고친 곳: " + itemsFixes.join(" · "));
    itemsStatus(parts.join(" · ") || "저장된 설정 그대로입니다");
  }
  const elementOf = (n) => itemsInfo.elements.find((e) => e.n === n);
  // why the card cannot be saved ("" it can): an item kept with no place to move, then item_plan.plan_block's
  function itemPlanBlock(plan) {
    const empty = plan.items.find((i) => !i.removed && !i.elements.length);
    if (empty) return `${empty.title}: ${ITEM_NO_PLACE}`;
    const picked = plan.asks.map((a) => a.ways.find((w) => w.id === a.picked) || null);
    if (picked.some((w) => !w)) return ITEM_PICK_WAY;
    if (picked.some((w) => w.adds)) return ITEM_REFINE;
    return "";
  }
  const itemComments = (plan) => plan.items.filter((i) => i.comment.trim()).length;
  const itemRefineText = (plan) => `다시 다듬기${itemComments(plan) ? ` (코멘트 ${itemComments(plan)})` : ""}`;
  // whether an item differs from the AI's (or the save's): removed, its choice, where it moves
  function itemChanged(c, item) {
    const was = c.ai.items.find((x) => x.id === item.id);
    if (!was) return false;
    const on = (i) => i.options.find((o) => o.on)?.id;
    return item.removed !== was.removed || on(item) !== on(was) || item.side !== was.side || !planSame(item.elements, was.elements);
  }
  // the editor's title, its item column (the item, what it does now) and its card
  function renderItemsEditor() {
    if (!itemsInfo) return;
    const name = `${slotLabel(itemsInfo.slot)} · ${itemsInfo.item}`, thumb = THUMBS[`${itemsInfo.slot}/${itemsInfo.item}`];
    $("itemedit-title").textContent = name;
    const now = isHair(itemsInfo.slot) ? hairMotionText(itemsInfo) : accessoryMotionText(itemsInfo.item) || "없음";
    $("itemedit-item").innerHTML = (thumb ? `<img class="thumb" src="${esc(thumb)}" alt="">` : "") +
      `<div><b>${esc(name)}</b><div class="note">저장된 움직임: ${esc(now)}</div></div>`;
    renderHairMotions();
    renderItemsCard();
  }
  // a hair's motion box: the studio's motions (their labels as text), the one it is previewed in picked; hidden for any
  // other item
  function renderHairMotions() {
    const box = $("itemedit-motion"), hair = isHair(itemsInfo?.slot);
    box.hidden = !hair;
    if (!hair) return;
    if (!itemsHairMotion || !itemsInfo.motions.some((m) => m.name === itemsHairMotion)) itemsHairMotion = itemsInfo.motion;
    box.replaceChildren(...itemsInfo.motions.map((m) => new Option(m.label, m.name)));
    box.value = itemsHairMotion;
  }
  $("itemedit-motion").onchange = () => {
    if (!$("itemedit-motion").value) return;
    itemsHairMotion = $("itemedit-motion").value;
    renderItemsPreview();
  };
  function renderItemsCard() {
    const card = $("items-card");
    card.innerHTML = itemsCard ? itemPlanHtml(itemsCard) : "";
    // (저장 and 되돌리기 are the editor's right column's, the reason 저장 cannot go over them)
    const stop = itemsCard ? itemPlanBlock(itemsCard.plan) : "";
    $("itemedit-block").textContent = stop;
    $("itemedit-block").hidden = !stop;
    $("btn-itemedit-save").disabled = !itemsCard || itemsSaving || !!stop || itemsSaved();
    $("btn-itemedit-revert").disabled = !itemsCard || (!!itemsCard.saved && planSame(itemsCard.plan, itemsInfo?.plan));
    renderItemsAsk();
    sayItemsState();
  }
  // the card's HTML (c: itemsCard). The AI's words (the reading, titles, sentences, sources, choices, asks, ways, fixes)
  // and the designer's comments only ever go through esc
  function itemPlanHtml(c) {
    const plan = c.plan, out = [];
    out.push(`<div class="plan-head"><b>연출안</b><span class="plan-hint">${c.fromAi ? "Claude가 쓴 안입니다" :
      "저장된 움직임입니다. 요청을 쓰고 「연출안 받기」를 누르면 Claude가 새 안을 씁니다"}</span></div>`);
    if (plan.read) out.push(`<div class="plan-read">${esc(plan.read)}</div>`);
    plan.items.forEach((item) => out.push(itemPartHtml(c, item)));
    if (!plan.items.length) out.push(`<p class="plan-hint">움직이는 부분이 없습니다. 요청을 쓰고 「연출안 받기」를 누릅니다.</p>`);
    plan.asks.forEach((a, i) => out.push(itemAskHtml(c, a, i)));
    if (c.fixes.length) {
      out.push(`<div class="create-sub"><b>고친 곳 ${c.fixes.length}</b><ul>${c.fixes.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>`);
    }
    if (c.usage) out.push(`<div class="create-usage">연출안: ${esc(usageText(c.usage, c.mode))}</div>`);
    out.push(`<p class="plan-hint">고르거나 빼면 프리뷰가 바로 바뀝니다(Claude를 부르지 않습니다). 코멘트를 단 뒤 「다시 다듬기」를 누르면 ` +
      `코멘트 단 부분만 고쳐 씁니다. 코멘트 없는 부분은 고른 그대로 남습니다</p>`);
    out.push(`<div class="plan-buttons"><button type="button" data-act="refine" title="요청 글과 모든 코멘트를 보내 연출안을 다시 받습니다. ` +
      `코멘트 없는 부분은 고른 그대로 둡니다">${esc(itemRefineText(plan))}</button></div>`);
    return out.join("");
  }
  function itemPartHtml(c, item) {
    const id = esc(item.id), data = `data-item="${id}"`;
    const folded = c.folded.has(item.id), open = !folded && c.open.has(item.id), said = item.comment.trim();
    const head = `<div class="plan-item-head" data-fold="${id}"><button type="button" class="link plan-fold" data-act="fold" ${data} ` +
      `aria-expanded="${!folded}" aria-label="${folded ? "부분 펼치기" : "부분 접기"}" title="${folded ? "펼칩니다" : "접습니다"}">` +
      `${folded ? "▸" : "▾"}</button><b>${esc(item.title)}</b>` +
      (item.key ? `<span class="plan-badge plan-key" title="AI가 이 요청의 핵심으로 고른 부분입니다. 먼저 확인해 보세요">핵심</span>` : "") +
      (item.revised ? `<span class="plan-badge" title="다시 다듬으며 코멘트대로 고쳐 쓴 부분입니다">코멘트 반영</span>` : "") +
      (item.base ? `<span class="plan-tag" title="이 아이템이 지금 하는 움직임입니다">지금 있는 움직임</span>` : "") +
      `<span class="plan-item-acts"><button type="button" class="link plan-cm-link${said ? " on" : ""}" data-act="comment-open" ${data} ` +
      `aria-expanded="${open}" title="이 부분에만 적용할 코멘트를 적습니다">💬 코멘트${said ? " 1" : ""}</button>` +
      (item.removed ? `<button type="button" class="link plan-x" data-act="restore" ${data}>되돌리기</button>`
        : `<button type="button" class="link plan-x" data-act="remove" ${data} title="${item.base ? "이 움직임을 빼고 가만히 둡니다" :
          "이 부분을 빼고 저장합니다"}">✕ 빼기</button>`) + `</span></div>`;
    const body = [];
    if (item.summary) body.push(`<div class="plan-sum">${esc(item.summary)}</div>`);
    if (folded) {
      // (folded: the title row and the summary only)
    } else if (item.removed) {
      body.push(`<div class="plan-hint">${item.base ? "뺀 부분입니다. 저장하면 이 움직임이 없어지고 가만히 있습니다" :
        "뺀 부분입니다. 저장에 쓰이지 않습니다"}</div>`);
    } else {
      if (item.details.length) body.push(`<ul class="plan-desc">${item.details.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>`);
      if (item.source.text) body.push(`<span class="plan-src">참고: ${esc(item.source.text)}</span>`);
      const n = item.elements.length, on = itemsFocus === item.id;
      if (isHair(itemsInfo.slot)) {  // (a hair's part is its layer whole: nothing to pick)
        body.push(`<div class="item-where"><b>움직이는 곳</b>: ${esc(HAIR_PARTS[item.part] || "")} 전체</div>`);
      } else body.push(`<div class="item-where"><b>움직이는 곳</b>: ${n ? `프리뷰 박스 ${n}개${item.side ? ` · ${item.side === "L" ? "화면 왼쪽" :
        "화면 오른쪽"}만` : ""}` : "아직 고르지 않았습니다"} <button type="button" class="link" data-act="pick" ${data} aria-pressed="${on}" ` +
        `title="프리뷰의 박스를 눌러 움직일 곳을 더하거나 뺍니다">${on ? "프리뷰에서 고르는 중" : "프리뷰에서 고르기"}</button></div>`);
      if (!isHair(itemsInfo.slot) && (item.side || item.elements.some((e) => elementOf(e)?.across))) {
        body.push(`<div class="plan-hint">가운데에 걸친 그림은 한쪽만 움직일 수 있습니다. 하나만 고릅니다</div>` +
          [["", "전체"], ["L", "화면 왼쪽"], ["R", "화면 오른쪽"]].map(([s, label]) => planChoice({
            act: "side", data: `${data} data-side="${s}"`, on: item.side === s, label, name: `item-side-${item.id}` })).join(""));
      }
      if (item.options.length > 1) body.push(`<div class="plan-hint">하나만 고릅니다. 고르면 프리뷰가 바로 바뀝니다</div>`);
      body.push(item.options.map((o) => planChoice({
        act: "option", data: `${data} data-option="${esc(o.id)}"`, on: o.on, label: o.label, about: o.about,
        name: `item-option-${item.id}`,
        extra: o.said && o.said !== item.summary ? `<br><span class="item-said">→ ${esc(o.said)}</span>` : "" })).join(""));
    }
    if (open) {
      body.push(`<div class="plan-cm"><label class="plan-cm-label" for="item-cm-${id}">코멘트 (이 부분에만 적용)</label>` +
        `<textarea id="item-cm-${id}" data-act="comment" ${data} maxlength="${ITEM_MAX_COMMENT}" rows="2" ` +
        `placeholder="이 부분을 어떻게 바꾸면 좋을지 적습니다">${esc(item.comment)}</textarea>` +
        `<div class="plan-cm-acts"><span class="plan-hint">「다시 다듬기」를 누르면 이 부분에 반영됩니다</span>` +
        `<button type="button" class="link" data-act="comment-clear" ${data}>지우기</button></div></div>`);
    }
    const cls = `plan-item${item.key ? " key" : ""}${itemChanged(c, item) ? " changed" : ""}${item.removed ? " removed" : ""}` +
      `${folded ? " folded" : ""}${itemsFocus === item.id ? " picked" : ""}`;
    return `<div class="${cls}" ${data}>${head}${body.join("")}</div>`;
  }
  function itemAskHtml(c, a, i) {
    const was = c.ai.asks[i];
    const ways = a.ways.map((w) => planChoice({ act: "way", data: `data-ask="${i}" data-way="${esc(w.id)}"`, on: a.picked === w.id,
      label: w.label, about: w.about, name: `item-ask-${i}`,
      extra: a.picked === w.id && w.adds ? `<span class="plan-need">다시 다듬기 필요</span>` : "" }));
    return `<div class="plan-ask${was && was.picked !== a.picked ? " changed" : ""}" data-ask="${i}">` +
      `<b>그대로는 만들 수 없는 요청: 「${esc(a.asked)}」</b><span>${esc(a.why)}</span>` +
      `<div class="plan-hint">아래 방법 중 하나만 고릅니다</div>${ways.join("")}</div>`;
  }

  // ---- what the card's buttons and choices do (d: the element's dataset; el: the element, for an input's value)
  function itemsAct(d, el = null) {
    const c = itemsCard;
    if (!c) return false;
    const item = d.item !== undefined ? c.plan.items.find((i) => i.id === d.item) : null;
    switch (d.act) {
      case "fold":
        if (!item) return false;
        if (c.folded.has(item.id)) c.folded.delete(item.id); else c.folded.add(item.id);
        renderItemsCard();
        return true;
      case "comment-open":
        if (!item) return false;
        c.folded.delete(item.id);
        if (c.open.has(item.id)) c.open.delete(item.id); else c.open.add(item.id);
        renderItemsCard();
        return true;
      case "comment":  // (typed: kept without drawing the card again, the count and the 💬 brought up to date)
        if (!item) return false;
        item.comment = String(el?.value ?? "").slice(0, ITEM_MAX_COMMENT);
        $("items-card").querySelectorAll?.(".plan-cm-link").forEach((b) => {
          const it = c.plan.items.find((i) => i.id === b.dataset.item);
          if (it) { b.textContent = it.comment.trim() ? "💬 코멘트 1" : "💬 코멘트"; b.classList.toggle("on", !!it.comment.trim()); }
        });
        $("items-card").querySelectorAll?.("button[data-act='refine']").forEach((b) => { b.textContent = itemRefineText(c.plan); });
        sayItemsState();
        return true;
      case "comment-clear":
        if (!item) return false;
        item.comment = "";
        renderItemsCard();
        return true;
      case "remove": case "restore":
        if (!item) return false;
        item.removed = d.act === "remove";
        if (item.removed && itemsFocus === item.id) itemsFocus = null;
        break;
      case "option": {
        const o = item?.options.find((x) => x.id === d.option);
        if (!o) return false;
        item.options.forEach((x) => { x.on = x === o; });
        break;
      }
      case "side":
        if (!item || !["", "L", "R"].includes(d.side)) return false;
        item.side = d.side;
        break;
      case "way": {
        const a = c.plan.asks[Number(d.ask)];
        if (!a || !a.ways.some((w) => w.id === d.way)) return false;
        a.picked = d.way;
        renderItemsCard();
        return true;
      }
      case "pick":
        if (!item) return false;
        itemsFocus = itemsFocus === item.id ? null : item.id;
        renderItemsCard();
        renderItemsOverlay();
        return true;
      case "refine": return askItemPlan({ refine: true });
      case "revert":
        itemsCard = newCard(itemsInfo.plan, { saved: true });
        itemsFocus = null;
        itemVersionShown = 0;  // (the card is 「저장된 움직임」 now: 이력 says so, and a version pressed opens again)
        renderItemVersions();
        break;
      case "save": return saveItemPlan();
      default: return false;
    }
    itemsEdited();
    return true;
  }
  function itemsRefocus(d) {
    const keys = ["act", "item", "option", "side", "ask", "way"].filter((k) => d[k] !== undefined);
    const sel = keys.map((k) => `[data-${k}="${String(d[k]).replace(/["\\]/g, "\\$&")}"]`).join("");
    $("items-card").querySelector?.(sel)?.focus?.();
  }
  (() => {
    const card = $("items-card");
    card.onclick = (e) => {
      const t = e.target.closest?.("button[data-act]");
      if (!t) {  // (a press on a part's title row, not on one of its buttons: the part folded or opened)
        const row = e.target.closest?.(".plan-item-head[data-fold]");
        if (row && itemsAct({ act: "fold", item: row.dataset.fold }) === true) itemsRefocus({ act: "fold", item: row.dataset.fold });
        return;
      }
      if (t.disabled) return;
      const d = { ...t.dataset };
      const done = itemsAct(d, t) === true;
      if (done && d.act === "comment-open" && itemsCard?.open.has(d.item)) {
        $("items-card").querySelector?.(`textarea[data-item="${d.item}"]`)?.focus?.();
      } else if (done && ["fold", "pick"].includes(d.act)) itemsRefocus(d);
    };
    card.onchange = (e) => {
      const t = e.target;
      if (!t.matches?.("input[data-act]")) return;
      const d = { ...t.dataset };
      if (itemsAct(d, t) === true) itemsRefocus(d);
    };
    card.oninput = (e) => { if (e.target.matches?.("textarea[data-act='comment']")) itemsAct(e.target.dataset, e.target); };
  })();
  function itemsEdited(preview = true) {
    renderItemsCard();
    renderItemsOverlay();
    if (!preview) return;
    clearTimeout(itemsTimer);
    itemsTimer = setTimeout(renderItemsPreview, 350);  // (a few changes in a row: one preview)
  }
  $("btn-itemedit-save").onclick = () => saveItemPlan();
  $("btn-itemedit-revert").onclick = () => itemsAct({ act: "revert" });
  async function saveItemPlan() {
    if (!itemsInfo || itemsSaving || !itemsCard) return false;
    const why = itemPlanBlock(itemsCard.plan);
    if (why) { toast(why); return false; }
    if (!itemsCard.plan.items.some((i) => !i.removed) && !confirm(`${itemsInfo.item}의 움직이는 부분을 모두 뺄까요?`)) return false;
    itemsSaving = true;
    renderItemsCard();
    const item = itemsInfo.item;
    try {
      const c = itemsCard, from = itemVersionId();
      const got = await fetchJson("api/item-motion/save", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item, plan: planClone(c.plan), request: c.request, ...(from ? { from } : {}) }) });
      // (the Mac app, AVATAR_APP, has no 패키지 tab: there the work goes to the developers in a 작업 내보내기 zip)
      const next = globalThis.AVATAR_APP ? "개발자에게 넘기려면 상단 「작업 ▾」의 「작업 내보내기」를 누르세요" : "앱에 넣으려면 릴리즈 탭에서 엔진을 다시 빌드합니다";
      toast(`${item} 저장함 · 아이템을 다시 생성합니다. ${next}` +
            (got.fixes?.length ? ` · 고친 곳: ${got.fixes.join(" · ")}` : ""));
      rigJob = got.job;
      renderProgress(got.job);
      itemsSaving = false;
      // the card stays as it was saved: what was taken out is gone, the rest is the item's now (the server's card as
      // saved: each part the kind it was written as, so a second save keeps what it hangs on); what changes are marked
      // against and what is saved are it. What is saved (the item column, 되돌리기) is read again
      if (itemsCard === c) {
        if (got.plan && Array.isArray(got.plan.items)) c.plan = planClone(got.plan);
        else c.plan.items = c.plan.items.filter((i) => !i.removed).map((i) => ({ ...i, base: true }));
        c.ai = planClone(c.plan);
        c.saved = planClone(c.plan);
        if (itemsFocus && !c.plan.items.some((i) => i.id === itemsFocus)) itemsFocus = null;
        addItemVersion("save", got.draftId, c.request, c.plan);
      }
      delete itemsListInfo[item];  // (the list's preview and a hair's bar: asked again)
      await pickItem(item, { keepCard: true });
      pollJob(got.job.id).then(() => { if (itemsMode()) renderItemsList(); });
      return true;
    } catch (e) {
      toast(`저장하지 못했습니다: ${e.message}`);
      return false;
    } finally {
      itemsSaving = false;
      if (itemsInfo) renderItemsCard();
    }
  }

  // ---- the editor's preview: the item alone (cut to its area), or on 편집's face, skin and hair; moving by the card
  function itemsAvatar() {
    const sel = effectiveSelection(selection), out = {};
    for (const k of ITEM_AVATAR_KEYS) if (sel[k] != null) out[k] = sel[k];
    return effectiveSelection(out);
  }
  // whether 편집's face moves (人상 1~4): 「아바타에 입혀 보기」 needs it; the item alone does not
  const itemsFaceMoves = () => FACE_PREFIXES.some((p) => (selectedItemId("faceexpression", selection) || "").startsWith(p));
  function renderItemsViews() {
    const faceOk = itemsFaceMoves(), alone = itemsAlone || !faceOk;
    $("btn-itemedit-alone").setAttribute?.("aria-pressed", String(alone));
    $("btn-itemedit-avatar").setAttribute?.("aria-pressed", String(!alone));
    $("btn-itemedit-avatar").disabled = !faceOk;
    $("btn-itemedit-avatar").title = faceOk ? "편집 탭 아바타의 얼굴·스킨 컬러·헤어에 입혀 봅니다"
      : "이 아바타의 얼굴은 아직 모션을 지원하지 않아 입혀 볼 수 없습니다. 편집 탭에서 인상 1~4 얼굴로 바꿔 주세요";
    $("btn-itemedit-play").disabled = !itemsAnim;
    renderItemExports();
  }
  async function renderItemsPreview() {
    if (itemsMode()) return renderListPreview();
    if (mode !== "itemedit") return;
    $("items-list-hint").hidden = true;
    const token = ++itemsToken;
    renderItemsViews();
    renderItemsOverlay();
    if (!itemsInfo || !itemsCard) return;
    const alone = itemsAlone || !itemsFaceMoves();
    // (a part with no place picked yet moves nothing: left out, not said)
    const plan = { ...itemsCard.plan, items: itemsCard.plan.items.filter((i) => i.elements.length) };
    // (while it is made: the still picture with the ring, the one played before no longer the card's; the boxes over it
    // as it is cut)
    itemsAnim = null;
    const [w, h] = manifest?.canvas || [545, 763];
    itemsBox = alone ? itemsBoxOf[itemsInfo.item] || itemsInfo.box || [0, 0, w, h] : [0, 0, w, h];
    drawItemStill(itemsInfo.slot, itemsInfo.item, alone, alone ? itemsBox : null);
    renderItemsViews();
    renderItemsOverlay();
    try {
      const hairMotion = isHair(itemsInfo.slot) ? { motion: itemsHairMotion || itemsInfo.motion } : {};
      const got = await fetchJson("api/item-motion/preview", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item: itemsInfo.item, plan, selection: itemsAvatar(), alone, ...hairMotion }) });
      if (token !== itemsToken || mode !== "itemedit") return;
      itemsFixes = got.fixes || [];
      if (!got.lottie) { itemsPreviewLost("조각이 없는 아이템이 있어 재생하지 못했습니다"); return; }
      frameBusy(false);
      itemsBox = Array.isArray(got.box) && got.box.length === 4 ? got.box : [0, 0, 545, 763];
      if (alone) itemsBoxOf[itemsInfo.item] = itemsBox;
      itemsLottie = got.lottie;
      playItemsLottie(got.lottie, alone);
      renderItemsViews();
      renderItemsOverlay();
      sayItemsState();
    } catch (e) {
      if (token === itemsToken) itemsPreviewLost(`프리뷰를 만들지 못했습니다: ${e.message}`);
    }
  }
  // a preview the card asked for that did not come: said, and the one shown before is no longer the card's (not exported,
  // not replayed)
  function itemsPreviewLost(text) {
    frameBusy(false);
    itemsLottie = null;
    itemsAnim = null;
    renderItemsViews();
    itemsStatus(text);
  }
  // the still picture under the ring while an item's preview is made, as the preview will show it: the item alone cut to
  // `box` (white till its area is told), or on 편집's face, skin and hair (a hair in place of 편집's) on 편집's background
  function drawItemStill(slot, id, alone, box) {
    const frame = $("frame"), sel = { ...itemsAvatar(), [slot]: id };
    if (!alone) drawAvatar(frame, sel, { emoji: false });
    else if (box) drawAvatar(frame, sel, { emoji: false, only: (p) => p.slotKey === slot && p.itemId === id, box });
    else destroyAvatar(frame);
    frame.style.background = alone ? "#fff" : resolveAvatar(selection).background || "#fff";
    frameBusy(true);
  }
  function playItemsLottie(data, alone = false) {
    const frame = $("frame");
    destroyAvatar(frame);
    frame._active = 0;
    frame.style.background = alone ? "#fff" : resolveAvatar(selection).background || "#fff";
    const holder = document.createElement("div");
    holder.className = "layer";
    frame.appendChild(holder);
    rigPaused = false;
    const anim = lottie.loadAnimation({ container: holder, renderer: "svg", loop: $("loop").checked, autoplay: true,
                                        animationData: data });
    anim.setSpeed(Number($("speed").value));
    frame._anims = [anim];
    itemsAnim = anim;
    $("scrub").max = String(data.op - 1);
    playerLength(data.op, data.fr);
    anim.addEventListener("enterFrame", () => { $("scrub").value = String(Math.floor(anim.currentFrame)); });
    anim.addEventListener("complete", () => { rigPaused = true; $("btn-play").textContent = "▶"; });
    $("btn-play").textContent = "❚❚";
  }
  // the elements' boxes over the preview (canvas px, the preview's area as the viewBox: the item alone is cut to it),
  // while a part's 「프리뷰에서 고르기」 is on: its picked ones solid (one side of an element across the middle, when the part
  // moves that side); a click picks or drops the smallest box under it
  const itemFocused = () => itemsCard?.plan.items.find((i) => i.id === itemsFocus && !i.removed) || null;
  function renderItemsOverlay() {
    const box = $("item-overlay"), part = itemFocused();
    box.hidden = mode !== "itemedit" || !part;
    if (box.hidden) return;
    const picked = new Set(part.elements);
    const shown = (e) => (picked.has(e.n) && e.across && part.side ?
      (part.side === "L" ? [e.box[0], e.box[1], itemsInfo.mid, e.box[3]] : [itemsInfo.mid, e.box[1], e.box[2], e.box[3]]) : e.box);
    const [x0, y0, x1, y1] = itemsBox;
    box.innerHTML = `<svg viewBox="${x0} ${y0} ${x1 - x0} ${y1 - y0}" preserveAspectRatio="xMidYMid meet">` +
      itemsInfo.elements.map((e) => {
        const b = shown(e);
        return `<rect class="el${picked.has(e.n) ? " on" : ""}" x="${b[0]}" y="${b[1]}" width="${b[2] - b[0]}" height="${b[3] - b[1]}"></rect>`;
      }).join("") + "</svg>";
  }
  // a box pressed at canvas point p: the smallest element under it picked or dropped for the part being picked for
  function itemsPickAt(p) {
    const part = itemFocused();
    if (!part) return false;
    const area = (b) => (b[2] - b[0]) * (b[3] - b[1]);
    const under = itemsInfo.elements.filter((e) => p.x >= e.box[0] && p.x <= e.box[2] && p.y >= e.box[1] && p.y <= e.box[3])
      .sort((a, b) => area(a.box) - area(b.box));
    if (!under.length) return false;
    const n = under[0].n, at = part.elements.indexOf(n);
    if (at >= 0) part.elements.splice(at, 1); else part.elements = [...part.elements, n].sort((a, b) => a - b);
    itemsEdited();
    return true;
  }
  $("item-overlay").onclick = (ev) => {
    const svg = $("item-overlay").querySelector("svg");
    if (!svg) return;
    const pt = svg.createSVGPoint();
    pt.x = ev.clientX; pt.y = ev.clientY;
    itemsPickAt(pt.matrixTransform(svg.getScreenCTM().inverse()));
  };
