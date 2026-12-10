// Avatar Studio (모션 만들기: the '+' card's maker, and the studio's own motions kept as files).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- the maker (mode "create", the 모션 tab's)
  // On the left the draft played on the avatar of 편집 (POST api/motion-create/preview), with the player of the 모션 tab
  // moved in, and the new graphics of the draft shown under it. In the middle the request and up to 3 reference images
  // (picked or dropped on the middle or the right column); 연출안 받기 asks the AI for a plan first (POST api/motion-plan,
  // the card under the request: plan.js; the preview's areas: brief.js), 바로 만들기 asks the AI for the motion (POST
  // api/motion-create, a job of its own on the server: the other tabs go on meanwhile; one at a time, 409 while one is
  // going). On the right a base (or none: from scratch), a mark to bring in as a new graphic (기호, or none), 고칠 범위
  // (the parts; 「사용자 설정」 draws a box on the preview, with or without a base: the parts it covers, and where the
  // new graphics go) and the way, then the drafts made here, v1, v2…: what the studio fixed, what it warns of, what the
  // AI used and said; the one shown is saved as a motion of this studio (POST api/user-motions).
  // The drafts are this page's: a reload starts again (the server keeps the 50 newest drafts' files).
  // 「Lottie 가져오기」 under the base takes a Lottie in (a .json picked or dropped on the column; POST api/motion-create/import):
  // one the studio exported carries its motion and becomes a base (import:<id>, listed under 「가져옴」), any other is drawn
  // as 3 scenes and attached as reference images. 「Lottie 내보내기」 beside the save writes the draft shown as a Lottie
  // (POST api/export/lottie). A draft is saved under a new name always.
  // A make takes a way (방식: reuse the marks that are, or new graphics in their style) and may go on from a draft
  // (이어서 고치기: the server gives the AI that draft's edit layer and graphics); the graphics of the draft shown are
  // in 「새 그림」, each drawn large from the svg the studio rewrote (never from the AI's words).
  const createDrafts = [];  // {v, draftId, request, base, style, from (a draftId), images (how many), edit, fixes, warnings, usage,
                            //  note, mode, graphics: [{name, anchor, svg}], savedAs}
  let createShown = 0;      // the draft in the preview (its v), 0: none
  let createContinuing = null;  // the draft the next make goes on from: {v, draftId, base, prevBase (the base box before)}
  let createGoneBase = null;    // the option that shows the base of that draft when it is no longer in the list
  let createJob = null;     // the make (or plan) job going, as api/jobs/<id> gives it
  let createJobKind = "";   // what it is: "create" (a make) or "plan" (연출안 받기: the card opens when it is done)
  let createJobStart = 0;
  let createFailure = null; // {message, usage} of the last make that failed
  let createImages = [];    // the reference images attached (IMAGES_MAX): {mediaType, data (base64), name, url}
  let createSentImages = [];  // those the make going was sent with (the same objects): taken off when its draft comes
  let createPreviewToken = 0;
  const createPreviews = new Map();  // draftId + the avatar -> the preview's answer
  const createImports = new Map();   // the Lottie taken in as a base: "import:<id>" -> its name (kept for the page's life)
  let createImporting = false;       // a Lottie is being taken in
  let createExporting = false;       // the draft shown is being exported: false, or the file it is made into ("lottie" | "gif")
  const USER_NAME = /^u_[a-z0-9_]{1,40}$/;  // (user_motions.is_user_name)
  const USER_LABEL_MAX = 40;  // (user_motions.LABEL_MAX: what a Lottie exported carries as the motion's label, the import takes)
  const isUserMotion = (name) => name.startsWith("u_");
  const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"], IMAGE_MAX = 5 * 1024 * 1024;  // (motion_ai)
  const IMAGES_MAX = 3;  // (motion_ai.IMAGES_MAX)
  // (Maps: a name the server sent is looked up, never read as a property)
  const CREATE_STYLES = new Map([  // (motion_ai.STYLES) -> the menu's words, and the short one on a draft's row
    ["reuse", { label: "기존 스타일 활용 우선", tag: "활용 우선" }],
    ["new", { label: "스타일을 따른 채 새로 추가", tag: "새로 추가" }]]);
  const ANCHOR_NAMES = new Map([  // (motion_graphics: where a graphic hangs on the face)
    ["spot", "기호 자리"], ["forehead", "이마"], ["top", "머리 위"], ["cheek_L", "왼쪽 볼"], ["cheek_R", "오른쪽 볼"]]);
  // the parts a make may be kept to (motion_parts.FIXED and its labels; the groups "mark" and "graphic", which
  // motion_parts.label has no word for, are 기호 and 새 그림 here)
  const PART_NAMES = new Map([["eyes", "눈"], ["brows", "눈썹"], ["mouth", "입"], ["cheeks", "볼"], ["head", "고개"],
    ["arm_L", "팔 왼쪽"], ["arm_R", "팔 오른쪽"], ["body", "몸"], ["mark", "기호"], ["graphic", "새 그림"]]);
  const PART_IDS = [...PART_NAMES.keys()];
  const partLabel = (p) => PART_NAMES.get(p) ||
    (p.startsWith("mark:") ? `기호 ${p.slice(5)}` : p.startsWith("graphic:") ? `새 그림 ${p.slice(8)}` : p);
  // 고칠 범위 (under the base and 기호, which do not change it): a drop-down list of the parts and 기호 (SCOPE_PARTS) to
  // tick, all ticked at first (all ticked: the whole motion), 「전체 선택」 ticking or clearing them all at once; beside
  // it 「사용자 설정」 (the area: a box drawn on the preview). Nothing ticked and no box drawn: no make can start
  const SCOPE_PARTS = PART_IDS.filter((p) => p !== "graphic");
  const createScopeParts = new Set(SCOPE_PARTS);  // the parts ticked (never "graphic": 「사용자 설정」 puts it in)
  let createScopeOpen = false;  // the list is open
  let createBoxesShown = true;  // the boxes over the preview shown (the parts in the scope, 「사용자 설정」's): 박스 표시
  const FIXED_PARTS = SCOPE_PARTS.filter((p) => p !== "mark");  // (motion_parts.FIXED)
  const COVER_PART = 0.5;  // (motion_brief.COVER_PART: an area covers a part over this share of one of its pieces, or more)
  // 「사용자 설정」: while it is on one box is over the preview (drawn, dragged, pulled: brief.js's areaPointer; over the
  // avatar at rest with no draft, over the draft played with one; not while 박스 표시 is off). The box covers parts (in
  // the list marked 「박스」, and in the scope when only some are ticked) and seats the new graphics; kept as the plan keeps an effect's area (the nearest anchor,
  // r from it), so it stays on another avatar
  let createAreaOn = false;
  let createAreaBox = null;    // {anchor, box: [x0, y0, x1, y1] in r} or null (none drawn yet)
  let createAreaFace = null;   // {key (the selection's JSON), face (as a plan's), parts: {part: [[x0, y0, x1, y1] px, ...]}}
  let createAreaAsking = "";   // the key of the avatar whose parts are being asked
  let createAreaHeld = null;   // the parts the box covered on the avatar before, kept in the scope while those are asked
  let createAreaFailed = null; // {key, message}: why that avatar's could not be had (asked again when turned on anew)
  let areaDrag = null;        // a drag of the box on the preview: {how: "move"|"corner"|"draw", corner, from, start, px}
  let createDraftLine = "";    // what the preview says of the draft shown (the area's line follows it: areaSay)
  // 기호 (under the base): an existing mark brought in as a new graphic to change in the motion (motion_brief.IMPORTABLE).
  // The list comes with the avatar's face (api/motion-create/face's marks: the same for every avatar, the shapes in r
  // from the mark's anchor). Picked, it is drawn over the preview (brief.js's markSvg: at its anchor, or fitted in
  // 「사용자 설정」's box), its graphic is in a scope sent (고칠 범위's list is not changed by it) and `mark` goes with the
  // plan and the make (the plan card's 「기호 칸에서 고르기」 picks one here too)
  // Map mark -> {label, name (the new graphic's), anchor, shapes, part (its part, `mark:<clip>`, or null)} (cleanMarks),
  // null till had
  let createMarks = null;
  let createMark = "";     // the mark picked, "" none
  let createPlaying = false;  // a draft plays in the preview (it plays the mark brought in: the still one is not drawn over it)
  // 「모션 재생」 pressed: the draft shown plays even while a card with new graphics to place is open (its boxes not drawn
  // over it), till the card needs them again (「프리뷰에서 고르기」) or another card opens (planHoldsPreview)
  let createReplay = false;
  const MARK_KEY = /^[a-z][a-z_]{0,23}$/;  // (the reference record's mark names: anger, sorry_drop, star_a…)

  // the body of POST api/motion-create. Going on from a draft sends it as fromDraft with that draft's own base (the
  // server reads the base from the draft all the same, so the box cannot say another); the reference images go along.
  // A plan settled on the card goes as the designer left it (its picks, removals and comments), with the scope it was
  // asked with; without one, the parts ticked go as the scope (all ticked: no scope, the whole motion). The area of
  // 「사용자 설정」 goes when one is drawn, the mark brought in when one is picked
  function createBody({ request, style, base, images, continuing, plan, scope, area, mark }) {
    const body = { request, style: style || "reuse", base: (continuing ? continuing.base : base) || null };
    if (continuing) body.fromDraft = continuing.draftId;
    if (images?.length) body.images = images.map((im) => ({ mediaType: im.mediaType, data: im.data }));
    if (plan) body.plan = plan;
    if (scope?.mode === "parts" && scope.parts.length) body.scope = { mode: "parts", parts: [...scope.parts] };
    if (area) body.area = { anchor: area.anchor, box: [...area.box] };
    if (mark) body.mark = mark;
    return body;
  }
  // the body of POST api/motion-plan: a make's, with the avatar shown (the server sends its anchors and r back); to
  // refine, the card's plan and the request it was asked with (planRequest: the server keeps what has no comment when
  // the request is the same)
  function planBody({ request, style, base, images, scope, continuing, area, mark, plan = null, planRequest = null }) {
    const body = { ...createBody({ request, style, base, images, scope, continuing, area, mark }), selection: effectiveSelection(selection) };
    if (plan) Object.assign(body, { plan, planRequest });
    return body;
  }
  // the scope the list says, with or without a base: {mode: "all", parts: []} with every part ticked (the whole motion);
  // else the parts ticked, the parts 「사용자 설정」's box covers and, with one drawn, the new graphics, then the graphic of
  // the mark picked (graphic:<name>). Nothing ticked and no box drawn: {mode: "parts", parts: []}, which no make goes with
  // (createScopeEmpty; the mark picked alone is no scope: 기호 does not change it). 「사용자 설정」 on with no box drawn adds
  // nothing
  function createScope() {
    if (SCOPE_PARTS.every((p) => createScopeParts.has(p))) return { mode: "all", parts: [] };
    const drawn = createAreaOn && !!createAreaBox, lit = areaLit(), picked = pickedMark();
    const parts = PART_IDS.filter((p) => createScopeParts.has(p) || lit.has(p) || (p === "graphic" && drawn));
    return { mode: "parts", parts: parts.length ? [...parts, ...(picked ? [`graphic:${picked.name}`] : [])] : [] };
  }
  // nothing to change chosen: the makes cannot start (renderCreateForm)
  const createScopeEmpty = () => { const s = createScope(); return s.mode === "parts" && !s.parts.length; };
  // the parts the boxes over the preview are drawn for (in SCOPE_PARTS' order): every one with all ticked, else those
  // ticked and those 「사용자 설정」's box covers. 기호 is boxed at the marks' place (the marks are not drawn at rest)
  function scopeBoxParts() {
    if (SCOPE_PARTS.every((p) => createScopeParts.has(p))) return SCOPE_PARTS;
    const lit = areaLit();
    return SCOPE_PARTS.filter((p) => createScopeParts.has(p) || lit.has(p));
  }
  // the mark picked ({label, name, anchor, shapes}), null with none
  const pickedMark = () => (createMark && createMarks?.get(createMark)) || null;
  const markLabel = (m) => createMarks?.get(m)?.label || m;
  // the marks of api/motion-create/face as the page keeps them (a Map, in the server's order): an entry that is not a
  // label, a graphic's name, an anchor and shapes is left out; its part kept when it is one (`mark:<clip>`), else null
  // (the plan card then cannot tell a base's item of it: planItemMarks)
  function cleanMarks(raw) {
    const out = new Map();
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return out;
    for (const [m, x] of Object.entries(raw)) {
      if (MARK_KEY.test(m) && x && typeof x.label === "string" && x.label && typeof x.name === "string" &&
          /^[a-z][a-z0-9]{0,15}$/.test(x.name) && ANCHOR_NAMES.has(x.anchor) && Array.isArray(x.shapes) && x.shapes.length) {
        const part = typeof x.part === "string" && /^mark:[a-z][a-z0-9_]{0,23}$/.test(x.part) ? x.part : null;
        out.set(m, { label: x.label, name: x.name, anchor: x.anchor, shapes: x.shapes, part });
      }
    }
    return out;
  }
  // 기호: 「선택 안 함」 and the marks (none till the face has come), the one picked shown. When the face of the avatar shown
  // could not be had (no marks to list, or the one picked cannot be drawn on it) the box says why
  const MARK_TITLE = "기존 기호 하나를 새 그림으로 가져와 이번 모션에서 고칩니다(색·모양·움직임·나오는 때). 원래 기호는 바뀌지 않습니다";
  function renderCreateMark() {
    const sel = $("create-mark");
    const failed = createAreaFailed?.key === JSON.stringify(effectiveSelection(selection)) ? createAreaFailed.message : "";
    const why = failed && (!createMarks || createMark) ? `이 아바타의 기준점을 받지 못해 기호를 보일 수 없습니다: ${failed}` : "";
    sel.replaceChildren(new Option(why && !createMarks ? "선택 안 함 · 기호를 보일 수 없습니다" : "선택 안 함", ""),
                        ...[...(createMarks || [])].map(([m, x]) => new Option(x.label, m)));
    sel.value = createMark;
    sel.title = why || MARK_TITLE;
  }
  // a mark picked (or "": none): its graphic in the scope sent when only some parts are ticked (the list itself is not
  // changed), its drawing over the preview (the avatar's face asked for it when it is not had); the plan card drawn
  // again (the base's items of the 기호 칸's marks are in or out as it says, one of the mark picked brought back:
  // planMarkPicked)
  function setCreateMark(m) {
    const was = createMark;
    createMark = createMarks?.has(m) ? m : "";
    createMarkWanted = "";  // (a mark set by hand, or 편집's own: no mark waits for the list any more)
    $("create-mark").value = createMark;
    if (createPlan && createMark !== was) {
      planMarkPicked(createMark);
      renderPlan();
    }
    renderCreateScope();
    if (mode !== "create") return;
    ensureAreaFace();
    renderBriefOverlay();
    // (the base shown while no draft is: it keeps only the mark in the box, so it is asked again)
    if (createMark !== was && !createDrafts.some((x) => x.v === createShown) && $("create-base").value) showCreateDraft();
  }
  $("create-mark").onchange = () => setCreateMark($("create-mark").value);
  // the area of 「사용자 설정」 as it goes in a body ({anchor, box} in r), null when it is off or none is drawn
  const createArea = () => (createAreaOn && createAreaBox ? { anchor: createAreaBox.anchor, box: [...createAreaBox.box] } : null);
  // the parts (motion_parts.FIXED, in its order) a box ([x0, y0, x1, y1] px) covers: COVER_PART or more of any one of a
  // part's pieces (one eye, one cheek is enough). partBoxes: {part: [[x0, y0, x1, y1] px, ...]}, the pieces of each part
  // (studio_server.part_boxes; a piece that is not four numbers with an area is none)
  function areaParts(px, partBoxes) {
    const covers = (b) => {
      if (!Array.isArray(b) || b.length !== 4 || !b.every(Number.isFinite)) return false;
      const whole = (b[2] - b[0]) * (b[3] - b[1]);
      if (!(whole > 0)) return false;
      const w = Math.min(px[2], b[2]) - Math.max(px[0], b[0]), h = Math.min(px[3], b[3]) - Math.max(px[1], b[1]);
      return w > 0 && h > 0 && (w * h) / whole >= COVER_PART;
    };
    return FIXED_PARTS.filter((p) => {
      const pieces = partBoxes && Object.hasOwn(partBoxes, p) ? partBoxes[p] : null;
      return Array.isArray(pieces) && pieces.some(covers);
    });
  }
  // the area's box in canvas px on the avatar shown (as it is dragged, else as kept), null with none or no face
  function areaPx() {
    const f = createAreaOn ? createAreaFace?.face : null;
    if (!f) return null;
    if (areaDrag?.px) return areaDrag.px;
    return createAreaBox ? fromBrief({ kind: "effect", ...createAreaBox }, f) : null;
  }
  // the parts the area covers now (a Set; empty when off or none drawn; while another avatar's parts are asked, those it
  // covered on the one before, so a make meanwhile keeps them)
  function areaLit() {
    const px = areaPx();
    if (px) return new Set(areaParts(px, createAreaFace.parts));
    return new Set(createAreaOn && createAreaAsking && createAreaHeld ? createAreaHeld : []);
  }
  // the boxes of the parts are to be drawn over the preview (the maker open, 박스 표시 on, no card: the card's boxes take it)
  const partBoxesWanted = () => mode === "create" && createBoxesShown && !createPlan;
  // the avatar's parts and face asked (api/motion-create/face) when 「사용자 설정」 is on, a mark is picked or the parts'
  // boxes are shown and the avatar shown is not the one they are of, and once for the marks there are to pick (the
  // first time the maker shows); the 기호 box filled with those, and the list and the preview drawn again when they
  // come (asked for the marks alone, the preview is left as it is)
  async function ensureAreaFace() {
    if (!createAreaOn && !createMark && !partBoxesWanted() && createMarks) return;
    const sel = effectiveSelection(selection), key = JSON.stringify(sel);
    if (createAreaFace?.key === key || createAreaAsking === key || createAreaFailed?.key === key) return;
    if (createAreaFace) {  // (another avatar's: what its box covered stays in the scope till these come)
      createAreaHeld = areaLit();
      createAreaFace = null;
      areaDrag = null;
    }
    createAreaFailed = null;  // (said of another avatar)
    createAreaAsking = key;
    renderCreateScope();
    let res = null, failed = "";
    try {
      res = await fetchJson("api/motion-create/face", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ selection: sel }) });
    } catch (e) { failed = e.message; }
    if (createAreaAsking !== key) return;  // (turned off, or another avatar asked since)
    createAreaAsking = "";
    createAreaHeld = null;
    const face = res ? briefFace(res.face) : null;
    if (face) createAreaFace = { key, face, parts: res.parts && typeof res.parts === "object" ? res.parts : {} };
    else createAreaFailed = { key, message: failed || "기준점을 받지 못했습니다" };
    const marks = cleanMarks(res?.marks);
    if (marks.size && !createMarks) {
      createMarks = marks;
      if (createContinuing?.mark && createMarks.has(createContinuing.mark)) createMark = createContinuing.mark;  // (fixed to it)
      // (편집's mark, asked before the marks were had)
      else if (createMarkWanted && !createMark && createMarks.has(createMarkWanted)) createMark = createMarkWanted;
      createMarkWanted = "";
      if (createPlan) renderPlan();  // (a card opened before they came: its 「기호 칸에서 고르기」 can go now)
    }
    renderCreateMark();  // (the marks, or why there are none to show)
    if (createAreaOn || createMark || partBoxesWanted()) areaRedraw();
  }
  // 「사용자 설정」 on (the box picks parts when only some are ticked, and seats the new graphics) or off (the box and its
  // marks gone)
  function setCreateArea(on) {
    createAreaOn = on;
    areaDrag = null;
    createAreaFailed = null;
    if (!on) {
      createAreaBox = null;
      createAreaAsking = "";
      createAreaHeld = null;
    }
    areaRedraw();
    if (mode !== "create") ensureAreaFace();
  }
  // the chips, the overlay and the preview's line after the area changed. With a draft shown it goes on playing (the
  // box over it); with none (or a card open) the preview is drawn again
  function areaRedraw() {
    renderCreateScope();
    if (mode !== "create") return;
    if (createPlan || !createDrafts.some((x) => x.v === createShown)) { showCreateDraft(); return; }
    ensureAreaFace();
    renderBriefOverlay();
    areaSay();
  }
  // the preview's line: the area's alone with no draft shown, after the draft's with one (none while a card is open)
  function areaSay() {
    if (mode !== "create" || createPlan) return;
    // (no draft and no base: the area's line alone; a base played keeps its line before it)
    if (!createDrafts.some((x) => x.v === createShown) && !$("create-base").value) { if (createAreaOn) createStatus(areaStatus()); return; }
    createStatus(createDraftLine + (createAreaOn ? ` · ${areaStatus()}` : ""));
  }
  // what the preview says while 「사용자 설정」 is on
  function areaStatus() {
    if (createAreaFailed) return `사용자 설정 · 이 아바타의 부위 자리를 받지 못했습니다: ${createAreaFailed.message}`;
    if (!createAreaFace) return "사용자 설정 · 이 아바타의 부위 자리를 받는 중…";
    if (!createBoxesShown) {
      return `사용자 설정 · 박스 표시가 꺼져 있어 박스를 보거나 그릴 수 없습니다.${createAreaBox ? " 그린 박스는 그대로 만들기에 쓰입니다." : ""}`;
    }
    const parts = SCOPE_PARTS.every((p) => createScopeParts.has(p)) ? "모든 부위를 고치므로 박스는 새 그림의 자리만 정합니다."
      : "박스가 한 조각이라도 절반 이상 덮는 부위가 고칠 범위에 더해지고, 새 그림은 박스 안에 들어갑니다.";
    return (createAreaBox ? "사용자 설정 · 박스를 끌어 옮기고 모서리로 크기를 바꿉니다. 빈 곳을 끌면 새로 그립니다. "
      : "사용자 설정 · 프리뷰에 박스를 그려 주세요. 프리뷰를 끌어 그립니다. 박스가 없으면 만들기에 쓰이지 않습니다. ") + parts;
  }
  // the chip above the request: "v3을 이어서 고치는 중" (을 or 를 by how the number is read: 일·삼·육·칠·팔·영 end in a consonant)
  const continueText = (v) => `v${v}${"013678".includes(String(v).slice(-1)) ? "을" : "를"} 이어서 고치는 중`;
  // one card of 「새 그림」. The svg is only ever the src of an <img> (a data URL, so it draws and runs nothing); the
  // name and the anchor are words the AI chose, escaped
  function graphicHtml(g) {
    const src = typeof g.svg === "string" ? "data:image/svg+xml;charset=utf-8," + encodeURIComponent(g.svg) : "";
    return `<figure class="create-graphic">${src ? `<img src="${src}" alt="${esc(g.name)}">` : ""}` +
      `<figcaption><b>${esc(g.name)}</b><span>${esc(ANCHOR_NAMES.get(g.anchor) || g.anchor)}</span></figcaption></figure>`;
  }
  // the way, the draft gone on from, the part put back and the plan (or the brief of a draft kept before plans), as the
  // small tags on a draft's row ("활용 우선", "v1에서", "눈 되돌림", "연출안")
  function draftTags(d) {
    const tags = [], way = CREATE_STYLES.get(d.style);
    if (way) tags.push([way.tag, `방식: ${way.label}`]);
    const from = d.from && createDrafts.find((x) => x.draftId === d.from);
    if (from) tags.push([`v${from.v}에서`, `v${from.v}에서 이어서 고친 시안`]);
    if (typeof d.revertOf === "string") tags.push([`${partLabel(d.revertOf)} 되돌림`, "AI 없이 이 부위만 이전 것으로 되돌린 시안"]);
    if (d.plan) tags.push(["연출안", "연출안을 골라서 만든 시안"]);
    else if (d.brief) tags.push(["지시서", "연출안 전의 지시서로 만든 시안"]);
    if (d.area) tags.push(["사용자 설정", "프리뷰에 그린 박스로 고칠 부위와 새 그림의 자리를 정한 시안"]);
    if (typeof d.mark === "string" && d.mark) tags.push([`기호: ${markLabel(d.mark)}`, "기존 기호를 새 그림으로 가져와 고친 시안"]);
    return tags.map(([text, title]) => `<span class="create-tag" title="${esc(title)}">${esc(text)}</span>`).join("");
  }
  // 범위 밖 변경: the parts a draft changed outside its scope, the AI's reason, and a 되돌리기 each ("" when none)
  function outsideHtml(d) {
    const items = Array.isArray(d?.outside) ? d.outside : [];
    if (!items.length) return "";
    return `<div class="create-sub outside"><b>범위 밖 변경 ${items.length}</b>${items.map((o) =>
      `<div class="create-outside-item"><span class="create-outside-part">${esc(o.label || partLabel(String(o.part)))}</span>` +
      (o.why ? `<span class="create-outside-why">${esc(o.why)}</span>` : "") +
      `<button type="button" class="create-revert" data-revert="${esc(o.part)}" title="이 부위만 이전 것으로 돌린 새 시안을 ` +
      `AI 없이 만듭니다(돈 들지 않음)">되돌리기</button></div>`).join("")}</div>`;
  }

  // the '+' card (새 모션 만들기): a new motion from nothing. The motion tab's pick is let go (its bar closed, the picked
  // motion idle again, as when the tab opens) and the maker starts anew: no base, no mark, nothing going on from, no card,
  // an empty request, no reference images, every part in 고칠 범위, 사용자 설정 off, no draft shown (the drafts made stay
  // in the history)
  function openCreate() {
    if (typeof releaseMotionPick === "function") releaseMotionPick();  // (motion.js; not loaded in the maker's node tests)
    closePlan();
    clearContinuing(false);
    setCreateBase("");
    setCreateMark("");
    $("create-request").value = "";
    createImages = [];
    renderCreateImage();
    SCOPE_PARTS.forEach((p) => createScopeParts.add(p));
    createScopeOpen = false;
    if (createAreaOn) setCreateArea(false);
    createShown = 0;
    setMode("create");
    $("create-request").focus();
  }
  // what the motion tab's 편집 bar calls: the maker opened on that motion as the base. Nothing to go on from (the card and the
  // chip end without the boxes going back), no mark, an empty request box with the focus; 고칠 범위 stays the designer's. A make
  // going does not keep it from opening (the buttons show it)
  // The mark a motion plays is picked in the 기호 box (its first in motion_brief.IMPORTABLE's order, from
  // api/motion-create/base-marks), so it shows on the preview and is brought in to change; none for a motion without one.
  // Asked after the box is set: picked only while the base box still holds that motion and the mark box is untouched
  // (the marks not had yet: picked when they come, ensureAreaFace)
  let createMarkWanted = "";
  function editMotion(name) {
    setMode("create");
    closePlan();
    clearContinuing(false);
    setCreateBase(name);
    setCreateMark("");
    createMarkWanted = "";
    $("create-request").value = "";
    $("create-request").focus();
    // (the preview plays that motion: no draft shown, the base played as it is)
    createShown = 0;
    renderCreateHistory();
    showCreateDraft();
    fetchJson("api/motion-create/base-marks", { method: "POST", headers: { "Content-Type": "application/json" },
                                                body: JSON.stringify({ base: name }) })
      .then((got) => {
        const mark = Array.isArray(got?.marks) && typeof got.marks[0] === "string" ? got.marks[0] : "";
        if (!mark || $("create-base").value !== name || createContinuing || createMark) return;
        if (createMarks) setCreateMark(mark);
        else createMarkWanted = mark;
      })
      .catch(() => { /* (no mark picked: the box stays 「선택 안 함」) */ });
  }
  $("btn-create-back").onclick = () => setMode("motion");
  $("btn-create-settings").onclick = () => openSettings();

  // the avatar's preview (#frame) and the player under it move into the maker's left column while it is open
  function createPlaceStage(inCreate) {
    const holder = $("frame").parentElement, player = $("player");
    if (inCreate) { if (holder.parentElement !== $("create-stage")) $("create-stage").prepend(holder, player); }
    else if (holder.parentElement === $("create-stage")) $("current").after(holder, player);
    if (!inCreate) $("brief-overlay").hidden = true;  // (the overlay's boxes are the maker's: shown again on coming back)
    $("btn-create-boxes").hidden = !inCreate;
  }
  // 박스 표시 (on the preview's corner): the boxes over the preview, the parts' and 「사용자 설정」's, shown or hidden. The
  // box drawn stays in the make while hidden; it cannot be drawn or dragged then
  function renderCreateBoxes() {
    const b = $("btn-create-boxes");
    b.setAttribute?.("aria-pressed", String(createBoxesShown));
    b.textContent = createBoxesShown ? "박스 표시 켬" : "박스 표시 끔";
  }
  $("btn-create-boxes").onclick = () => {
    createBoxesShown = !createBoxesShown;
    areaDrag = null;
    renderCreateBoxes();
    scopeBoxesRedraw();
  };

  async function renderCreate() {
    $("create-offline").hidden = SERVER;
    $("create-main").hidden = !SERVER;
    if (!SERVER) return;
    if (!manifest) {
      try { await refreshManifest(); }
      catch (e) { createStatus("서버에서 모션 목록을 받지 못했습니다: " + e.message); return; }
    }
    $("create-avatar").textContent = `미리보기: ${avatarLabel()} (편집 탭의 아바타)`;
    renderCreateBase();
    renderCreateMark();
    renderCreateBoxes();
    renderCreateContinuing();
    renderCreateImage();
    renderCreateForm();
    renderPlan();
    renderCreateHistory();
    showCreateDraft();
    if (!aiSettings) loadAiSettings().then(renderCreateSend).catch(() => renderCreateSend());
    else renderCreateSend();
  }

  // 베이스: none (from scratch), or a motion of the list, by kind, then the Lottie taken in under 「가져옴」 (one picked stays
  // picked when the list is made anew)
  function renderCreateBase() {
    const sel = $("create-base"), was = sel.value;
    const names = Object.keys(manifest?.motions || {});
    const group = (kind) => {
      const g = document.createElement("optgroup");
      g.label = kind || "기타";
      g.append(...names.filter((n) => motionKind(n) === kind).map((n) => new Option(`${motionLabel(n)} (${n})`, n)));
      return g;
    };
    const kinds = [...new Set(names.map(motionKind))];
    const imported = () => {
      const g = document.createElement("optgroup");
      g.label = "가져옴";
      g.append(...[...createImports].map(([id, label]) => new Option(`가져옴: ${label}`, id)));
      return g;
    };
    sel.replaceChildren(new Option("선택 안 함 (처음부터)", ""), ...kinds.map(group), ...(createImports.size ? [imported()] : []));
    sel.value = names.includes(was) || createImports.has(was) ? was : "";
  }
  // a base's name for a row: a Lottie taken in by the name it came with, a motion by its label
  const baseLabel = (base) => (createImports.has(base) ? `가져옴: ${createImports.get(base)}` : motionLabel(base));

  // 이어서 고치기: the chip above the request, and the base and mark boxes fixed to the draft's (shown, not to be changed)
  function renderCreateContinuing() {
    const c = createContinuing, sel = $("create-base");
    $("create-continue").hidden = !c;
    $("create-continue-text").textContent = c ? continueText(c.v) : "";
    createGoneBase?.remove();
    createGoneBase = null;
    sel.disabled = $("create-mark").disabled = !!c;
    if (c) setCreateBase(c.base);
    if (c && createMark !== c.mark) setCreateMark(c.mark);  // (none yet when the marks are not had: set when they come)
    renderCreateScope();
  }
  // 고칠 범위: the list's button (what is ticked, in short), the list when open (「전체 선택」, then a box to tick per part;
  // a part 「사용자 설정」's box covers, not ticked, marked 「박스」: it is in the scope by the box), and 「사용자 설정」 beside
  // it. Under them, why no make can start when nothing is chosen. The makes' buttons follow (renderCreateForm)
  function renderCreateScope() {
    const box = $("create-scope"), all = SCOPE_PARTS.every((p) => createScopeParts.has(p));
    const none = !SCOPE_PARTS.some((p) => createScopeParts.has(p)), lit = all ? new Set() : areaLit();
    box.hidden = false;
    const ticked = SCOPE_PARTS.filter((p) => createScopeParts.has(p)).map((p) => PART_NAMES.get(p));
    const boxed = FIXED_PARTS.filter((p) => !createScopeParts.has(p) && lit.has(p)).map((p) => `${PART_NAMES.get(p)}(박스)`);
    const names = [...ticked, ...boxed], drawn = createAreaOn && !!createAreaBox;
    const summary = all ? "전체" : names.length ? (names.length > 3 ? `${names.slice(0, 3).join("·")} 외 ${names.length - 3}` : names.join("·"))
      : drawn ? "새 그림 자리만" : "선택 안 함";
    const item = (p) => {
      const on = createScopeParts.has(p), byBox = !on && !all && lit.has(p);
      return `<label class="create-scope-item${byBox ? " boxed" : ""}"${byBox ? ` title="사용자 설정의 박스가 덮는 부위입니다(박스를 옮기면 따라 바뀝니다)"` : ""}>` +
        `<input type="checkbox" data-part="${p}"${on ? " checked" : ""}> ${esc(PART_NAMES.get(p))}` +
        `${byBox ? `<span class="create-chip-box">박스</span>` : ""}</label>`;
    };
    const empty = createScopeEmpty();
    box.innerHTML = `<span class="create-label" id="create-scope-label">고칠 범위</span><div class="create-scope-row">` +
      `<div class="create-scope-drop"><button type="button" class="create-scope-toggle" data-open="1" aria-haspopup="true" ` +
      `aria-expanded="${createScopeOpen}" aria-controls="create-scope-menu" aria-describedby="create-scope-label" ` +
      `title="고칠 부위를 고릅니다. 모두 고르면 모션 전체를 다시 만들고, 일부만 고르면 그 부위만 고치고 나머지는 이어지는 데 꼭 필요한 만큼만 바뀝니다">` +
      `<span class="create-scope-summary">${esc(summary)}</span> ▾</button>` +
      `<div class="create-scope-menu" id="create-scope-menu" role="group" aria-label="고칠 범위"${createScopeOpen ? "" : " hidden"}>` +
      `<label class="create-scope-item all"><input type="checkbox" data-scope="all"${all ? " checked" : ""}> 전체 선택</label>` +
      `${SCOPE_PARTS.map(item).join("")}</div></div>` +
      `<button type="button" class="create-chip area" data-area="1" aria-pressed="${createAreaOn}" ` +
      `title="프리뷰에 박스를 그립니다. 일부 부위만 골랐으면 박스가 한 조각이라도 절반 이상 덮는 부위도 고치고, 새 그림은 박스 안에 들어갑니다">사용자 설정</button></div>` +
      (empty ? `<span class="create-scope-none">고칠 범위를 하나 이상 골라 주세요${createAreaOn ? "(또는 사용자 설정 박스를 그려 주세요)" : ""}</span>` : "");
    const whole = box.querySelector?.("input[data-scope='all']");
    if (whole) whole.indeterminate = !all && !none;  // (some ticked: neither all nor none)
    renderCreateForm();
  }
  // a press in 고칠 범위: d.area 「사용자 설정」 on or off, d.open the list opened or closed, d.scope "all" every part ticked
  // (all ticked already: none), d.part that part ticked or not
  function scopeAct(d) {
    if (d.area !== undefined) { setCreateArea(!createAreaOn); return; }
    if (d.open !== undefined) createScopeOpen = !createScopeOpen;
    else if (d.scope === "all") {
      const all = SCOPE_PARTS.every((p) => createScopeParts.has(p));
      SCOPE_PARTS.forEach((p) => (all ? createScopeParts.delete(p) : createScopeParts.add(p)));
    } else if (SCOPE_PARTS.includes(d.part)) {
      if (createScopeParts.has(d.part)) createScopeParts.delete(d.part);
      else createScopeParts.add(d.part);
    } else return;
    renderCreateScope();
    if (d.open === undefined) scopeBoxesRedraw();
  }
  // the parts' boxes over the preview after the scope changed (the avatar's parts asked when they are not had)
  function scopeBoxesRedraw() {
    if (mode !== "create") return;
    ensureAreaFace();
    renderBriefOverlay();
    areaSay();
  }
  // (a box ticked keeps the focus through the list drawn again, so the keys go on from it)
  const scopeFocus = (sel) => $("create-scope").querySelector?.(sel)?.focus?.();
  $("create-scope").onclick = (e) => {
    const b = e.target.closest?.("button");
    if (b) { scopeAct(b.dataset); if (b.dataset.open !== undefined) scopeFocus(".create-scope-toggle"); }
  };
  $("create-scope").onchange = (e) => {
    const t = e.target;
    if (t?.type !== "checkbox") return;
    const d = { ...t.dataset };
    scopeAct(d);
    scopeFocus(d.scope ? "input[data-scope='all']" : `input[data-part='${d.part}']`);
  };
  // the list closes on Escape (the focus back on its button) and on a press anywhere out of 고칠 범위
  $("create-scope").onkeydown = (e) => {
    if (e.key !== "Escape" || !createScopeOpen || e.isComposing) return;
    e.preventDefault();
    createScopeOpen = false;
    renderCreateScope();
    scopeFocus(".create-scope-toggle");
  };
  document.addEventListener?.("pointerdown", (e) => {
    if (createScopeOpen && !$("create-scope").contains(e.target)) { createScopeOpen = false; renderCreateScope(); }
  });
  // the base box set to a draft's base. One that is no motion of the list now shows its name (a temporary option, gone at
  // the next renderCreateContinuing), not a blank box; the make says it is gone
  function setCreateBase(base) {
    const sel = $("create-base");
    sel.value = base || "";
    if (base && sel.value !== base) {
      createGoneBase = new Option(`${base} (모션 목록에 없음)`, base);
      sel.append(createGoneBase);
      sel.value = base;
    }
  }
  function continueDraft(v) {
    const d = createDrafts.find((x) => x.v === v);
    if (!d) return;
    // (from one draft to another: the box goes back to what the designer chose, not to a draft's base)
    // (the mark box as the base box: the draft's mark, fixed while going on from it; what the designer had put back by ✕.
    // A make going on from it without the mark would have the base's own copy of that mark back)
    createContinuing = { v: d.v, draftId: d.draftId, base: d.base || null, mark: typeof d.mark === "string" ? d.mark : "",
                         prevBase: createContinuing ? createContinuing.prevBase : $("create-base").value,
                         prevMark: createContinuing ? createContinuing.prevMark : createMark };
    // (a card bound to another draft, its own plan or one asked going on from it, is not this draft's: 이대로 만들기
    // would make from that draft while the chip says this one)
    const bound = createPlan ? createPlan.own ?? createPlan.asked.continuing?.v ?? null : null;
    if (bound !== null && bound !== d.v) closePlan();
    // (the draft gone on from is the one shown and played, as when it is picked in 이력)
    createShown = d.v;
    renderCreateHistory();
    renderCreateContinuing();
    // a draft made from a plan: the card opens with that plan as the designer left it (picks, removals, shapes,
    // comments), every item folded, no AI asked (이대로 만들기 goes on from the draft; 다시 다듬기 asks the AI with it), its
    // shapes drawn and what was said of them as the server gave them with the draft. Its graphics are the draft's own:
    // not edited on the preview, which plays the draft. A draft kept before plans (a brief of any form) opens no card:
    // its request is put back to ask a plan anew
    if (d.plan) {
      openPlan({ plan: d.plan, fixes: [], usage: null, mode: d.mode, face: null, fresh: [], checks: d.checks || {},
                 candidates: d.candidates || {}, own: d.v },
               { request: d.request, base: d.base || null, style: d.style, continuing: createContinuing,
                 mark: createContinuing.mark });
    } else {
      if (d.brief && typeof d.request === "string") $("create-request").value = d.request;
      if (mode === "create") showCreateDraft();
    }
    $("create-request").focus();
  }
  // ✕, or the make taken by the server: the base box is the designer's again, with what they had chosen (restore: false when
  // the caller sets the boxes itself)
  function clearContinuing(restore = true) {
    const c = createContinuing, sel = $("create-base");
    createContinuing = null;
    renderCreateContinuing();
    if (c && restore) {
      sel.value = c.prevBase;
      if (sel.value !== c.prevBase) sel.value = "";  // (a motion that is gone since: none)
      setCreateMark(c.prevMark);
    }
    // (a card opened from that draft's own plan goes with it: nothing left to go on from)
    if (c && createPlan?.own && createPlan.asked.continuing === c) closePlan();
    renderCreateScope();  // (the base box set here: the chips by it)
  }
  $("btn-create-continue-cancel").onclick = () => clearContinuing();

  // where the request goes, by the connection set in 설정; and why 만들기 cannot go, if it cannot
  function renderCreateSend() {
    const s = aiSettings;
    $("create-send-text").textContent = !s ? "AI 연결 설정을 읽지 못했습니다."
      : s.mode === "api" ? "요청 글과 이미지는 Anthropic으로 보내집니다."
      : s.mode === "claude-code" ? "요청 글과 이미지는 이 맥의 Claude Code로 보내집니다(내 구독으로 돕니다)."
      : "시험용 가짜 연결입니다. 요청 글과 이미지는 밖으로 보내지지 않습니다.";
    renderCreateForm();
  }
  function createBlocked() {
    const s = aiSettings;
    if (!s) return "";  // (not known: the server says why, if it cannot)
    if (s.mode === "api" && !s.keySet) return "API 키가 없습니다. 「연결 설정」에서 넣어 주세요";
    if (s.mode === "claude-code" && !s.claudeFound) return "이 맥에서 claude(Claude Code)를 찾지 못했습니다. 「연결 설정」에서 API 키로 바꿔 주세요";
    return "";
  }
  // (a reference image goes to the AI in both connections: Claude Code takes it as a stream-json message,
  // motion_ai._ask_claude_code; so ＋ 이미지 is never turned off by the connection)
  // (nothing chosen in 고칠 범위 stops 연출안 받기 and 바로 만들기, the card's 연출안 없이 바로 만들기 too: they go with that
  // scope; the card's 다시 다듬기 and 이대로 만들기 go with the scope the plan was asked with, 이대로 만들기 stopped by what
  // planBlock says, written over it)
  const SCOPE_NONE = "고칠 범위를 하나 이상 골라 주세요";
  function renderCreateForm() {
    const busy = !!createJob, blocked = createBlocked(), empty = createScopeEmpty() ? SCOPE_NONE : "";
    const doing = createJobKind === "plan" ? "연출안을 받는 중입니다" : "만드는 중입니다";
    const ask = $("btn-create-plan"), make = $("btn-create-make");
    ask.disabled = make.disabled = busy || !!blocked || !!empty;
    // (with a card open that it would throw away: 「다시 연출안 생성하기」, planAnew)
    const anew = planAnew();
    ask.textContent = busy && createJobKind === "plan" ? "연출안을 받는 중…" : anew ? PLAN_ANEW : "연출안 받기";
    make.textContent = busy && createJobKind !== "plan" ? "만드는 중…" : "바로 만들기";
    ask.title = blocked || (busy ? `${doing}. 끝나면 다시 할 수 있습니다` : empty || (anew ? PLAN_ANEW_TIP :
      "Claude가 먼저 요청을 읽어 연출안(항목마다 무엇이 언제 어떻게 움직이는지, 빌려 온 기존 모션, 새 그림의 모양 후보, 그대로 만들 수 없는 요청)을 씁니다. 고르고 코멘트를 단 뒤 만듭니다"));
    make.title = blocked || (busy ? `${doing}. 끝나면 다시 할 수 있습니다` : empty || "연출안 없이 이 요청으로 바로 모션을 만들어 달라고 합니다");
    const card = $("create-plan"), stop = createPlan ? planBlock(createPlan) : "";
    const line = card.querySelector(".plan-block");
    if (line) { line.textContent = stop; line.hidden = !stop; }
    card.querySelectorAll("button[data-act='make']").forEach((b) => { b.disabled = busy || !!blocked || !!stop; });
    card.querySelectorAll("button[data-act='direct']").forEach((b) => { b.disabled = busy || !!blocked || !!empty; });
    card.querySelectorAll("button[data-act='refine']").forEach((b) => { b.disabled = busy || !!blocked; });
    renderCreateProgress();
  }

  function renderCreateImage() {
    const chip = $("create-image-chip"), full = createImages.length >= IMAGES_MAX;
    $("btn-create-image").disabled = full;
    $("btn-create-image").textContent = `＋ 이미지 (${createImages.length}/${IMAGES_MAX})`;
    $("create-drop").classList.toggle("full", full);
    $("create-drop-text").textContent = full ? `${IMAGES_MAX}장을 모두 붙였습니다` : "여기에 이미지를 끌어다 놓기";
    chip.innerHTML = createImages.map((im, i) =>
      `<span class="create-image-item" title="${esc(im.name)}"><img src="${esc(im.url)}" alt="">` +
      `<span>${esc(im.name)}</span><button type="button" data-i="${i}" aria-label="이미지 빼기" title="빼기">×</button></span>`).join("");
    chip.querySelectorAll("button[data-i]").forEach((b) => {
      b.onclick = () => { createImages.splice(Number(b.dataset.i), 1); renderCreateImage(); };
    });
  }
  // files picked or dropped: the images among them are attached in order up to IMAGES_MAX; what is left out says why
  async function addCreateImages(files) {
    const said = new Set();
    for (const file of files) {
      if (createImages.length >= IMAGES_MAX) { said.add(`이미지는 ${IMAGES_MAX}장까지 붙일 수 있습니다`); break; }
      if (!IMAGE_TYPES.includes(file.type)) { said.add("PNG·JPEG·WebP·GIF 이미지만 붙일 수 있습니다"); continue; }
      if (file.size > IMAGE_MAX) { said.add("이미지는 한 장에 5MB까지 붙일 수 있습니다"); continue; }
      try {
        const url = await new Promise((resolve, reject) => {
          const r = new FileReader();
          r.onload = () => resolve(String(r.result));
          r.onerror = () => reject(r.error);
          r.readAsDataURL(file);
        });
        if (createImages.length >= IMAGES_MAX) { said.add(`이미지는 ${IMAGES_MAX}장까지 붙일 수 있습니다`); break; }
        createImages.push({ mediaType: file.type, data: url.slice(url.indexOf(",") + 1), name: file.name, url });
      } catch { said.add("이미지를 읽지 못했습니다"); }
    }
    renderCreateImage();
    if (said.size) toast([...said].join(" · "));
  }
  $("btn-create-image").onclick = () => $("create-image-file").click();
  // the drop area beside the button picks files too (click, Enter or Space), till 3 are attached
  const pickFromDrop = () => { if (createImages.length < IMAGES_MAX) $("create-image-file").click(); };
  $("create-drop").onclick = pickFromDrop;
  $("create-drop").onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pickFromDrop(); } };
  $("create-image-file").onchange = (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    addCreateImages(files);
  };
  // drag and drop: files dropped on the request column or the base column are attached (a .json is a Lottie to take in:
  // the first one); the two columns are one zone (lit together, one enter/leave count, so going from one into the other
  // keeps the light on); anywhere else in the maker a dropped file is only kept from opening in the tab (which would
  // leave the page and its drafts)
  (() => {
    const zones = [$("create-request-col"), $("create-side-col")], panel = $("panel-create");
    const inZone = (target) => zones.some((z) => z.contains(target));
    const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
    let depth = 0;
    const lit = (on) => zones.forEach((z) => z.classList.toggle("dropping", on));
    for (const z of zones) {
      z.addEventListener("dragenter", (e) => { if (hasFiles(e)) { depth++; lit(true); } });
      z.addEventListener("dragleave", (e) => { if (hasFiles(e) && --depth <= 0) { depth = 0; lit(false); } });
    }
    panel.addEventListener("dragover", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = inZone(e.target) ? "copy" : "none";
    });
    panel.addEventListener("drop", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0; lit(false);
      if (inZone(e.target) && !$("create-main").hidden) dropFiles([...e.dataTransfer.files]);
    });
  })();
  const isLottieFile = (f) => /\.json$/i.test(f.name) || f.type === "application/json";
  // the Lottie among the files dropped (the first; one at a time) is taken in, the rest are attached as images
  function dropFiles(files) {
    const lottieFile = files.find(isLottieFile);
    if (lottieFile) importLottie(lottieFile);
    const rest = files.filter((f) => !isLottieFile(f));
    if (rest.length) addCreateImages(rest);
  }

  // ---- 가져오기: a Lottie (.json) under the base. The server reads the studio's marker in it (POST api/motion-create/import):
  // with a motion in it that is the base (import:<id>, or the studio's own motion when it has the same one), without one
  // the Lottie is drawn as scenes and attached as reference images
  const LOTTIE_MAX = 24 * 1024 * 1024;  // (the server's limit for the body)
  const SCENES = [0.25, 0.5, 0.75], SCENE_MARKS = new Map([[0.25, "¼"], [0.5, "½"], [0.75, "¾"]]);
  const SCENE_PX = 1024;  // the longer side of a scene at most
  // the particle after a name: 을 after a final consonant, 를 after a vowel (a name ending in a letter or digit gets both)
  const eulReul = (w) => {
    const c = w.charCodeAt(w.length - 1);
    return c >= 0xAC00 && c <= 0xD7A3 ? ((c - 0xAC00) % 28 ? "을" : "를") : "을(를)";
  };
  function renderCreateImport() {
    const b = $("btn-create-import");
    b.disabled = createImporting;
    b.textContent = createImporting ? "가져오는 중…" : "Lottie 가져오기";
  }
  $("btn-create-import").onclick = () => $("create-import-file").click();
  $("create-import-file").onchange = (e) => {
    const file = e.target.files[0];
    e.target.value = "";  // (so the same file can be picked again)
    if (file) importLottie(file);
  };
  async function importLottie(file) {
    if (createImporting) return;
    if (file.size > LOTTIE_MAX) { toast(`Lottie는 ${LOTTIE_MAX / (1024 * 1024)}MB까지 가져올 수 있습니다`); return; }
    createImporting = true;
    renderCreateImport();
    try {
      let data;
      try { data = JSON.parse(await file.text()); } catch { toast("Lottie(JSON)를 읽지 못했습니다"); return; }
      let got;
      try {
        got = await fetchJson("api/motion-create/import", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lottie: data }) });
      } catch (e) { toast("가져오지 못했습니다: " + e.message); return; }
      if (got?.reference) await attachScenes(data, file.name);
      else takeBase(got);
    } finally {
      createImporting = false;
      renderCreateImport();
    }
  }
  // the Lottie whose motion the server kept (or that the studio has as a motion of its own) is the base now. Going on from a
  // draft ends: its base box is fixed to the draft's, and a base chosen means a new start
  function takeBase(got) {
    if (typeof got?.base !== "string" || !got.base) { toast("가져오지 못했습니다: 서버의 답을 읽을 수 없습니다"); return; }
    const label = typeof got.label === "string" && got.label ? got.label : "Lottie";
    if (!got.known) { createImports.set(got.base, label); renderCreateBase(); }
    if (createContinuing) clearContinuing(false);
    setCreateBase(got.base);
    toast(got.known ? `이미 스튜디오에 있는 모션이라 ${label}${eulReul(label)} 베이스로 골랐습니다`
                    : `${label}${eulReul(label)} 베이스로 가져왔습니다`);
  }
  // a Lottie that cannot be a base: its scenes at ¼ ½ ¾ attached as reference images, as many as the places left (the reason said)
  async function attachScenes(data, name) {
    if (createImages.length >= IMAGES_MAX) { toast(`이미지는 ${IMAGES_MAX}장까지 붙일 수 있어 Lottie의 장면을 붙이지 못했습니다`); return; }
    let scenes = [];
    try { scenes = await lottieFrames(data, SCENES, name); } catch { /* none drawn */ }
    if (!scenes.length) { toast("장면을 그리지 못했습니다"); return; }
    const taken = scenes.slice(0, Math.max(0, IMAGES_MAX - createImages.length));  // (read anew: images may have come meanwhile)
    createImages.push(...taken);
    renderCreateImage();
    if (!taken.length) { toast(`이미지는 ${IMAGES_MAX}장까지 붙일 수 있어 Lottie의 장면을 붙이지 못했습니다`); return; }
    const said = [`베이스로 쓸 수 없는 Lottie라 장면 ${taken.length}장을 참고 이미지로 붙였습니다`];
    if (taken.length < scenes.length) said.push(`이미지는 ${IMAGES_MAX}장까지 붙일 수 있습니다`);
    if (scenes.length < SCENES.length) said.push(`그리지 못한 장면 ${SCENES.length - scenes.length}장은 뺐습니다`);
    toast(said.join(" · "));
  }
  // A Lottie from outside (made elsewhere) is drawn with the vendored lottie-web, which is the full build: it evaluates a
  // property's expression (whatever is under `x`: a string, or a list it makes a string of) with eval, asks for an asset's file
  // and a font's by the URL the Lottie names, and merges `slots` over the assets and properties as it draws. Closing those
  // routes one by one does not end, so the scenes are drawn in a frame of their own with no way out (drawScenesInFrame), and
  // this copy, which the frame is given, is the second layer: `x` stays only as a number or a list of numbers (bezier handles are
  // `x` too); `assets` is a list whose assets each hold an embedded image or an empty one (`e: 1`, no `u`, no `t`; a precomp's too:
  // an image layer can name it); `fonts` is a list of fonts that name no file; there are no `slots`. A key the Lottie has not is
  // not added, so a Lottie of the studio's own is the same. The caller's Lottie is not changed
  const EMPTY_IMAGE = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1' height='1'/%3E";
  const isNumber = (n) => typeof n === "number";
  function lottieForScenes(data) {
    const copy = JSON.parse(JSON.stringify(data), (k, v) => (k === "x" && !(isNumber(v) || (Array.isArray(v) && v.every(isNumber))) ? undefined : v));
    if (!copy || typeof copy !== "object") return copy;
    if ("assets" in copy && !Array.isArray(copy.assets)) copy.assets = [];  // (lottie-web reads one that has a length and indexes)
    for (const a of Array.isArray(copy.assets) ? copy.assets : []) {
      if (!a || typeof a !== "object") continue;
      if (!(typeof a.p === "string" && /^data:image\//i.test(a.p))) a.p = EMPTY_IMAGE;
      a.e = 1;
      delete a.u;
      delete a.t;  // (a footage or a sequence is fetched by its path)
    }
    if ("fonts" in copy && !(copy.fonts && typeof copy.fonts === "object" && Array.isArray(copy.fonts.list))) copy.fonts = { list: [] };
    for (const f of copy.fonts?.list || []) {
      if (f && typeof f === "object") { f.fOrigin = "n"; f.origin = 0; delete f.fPath; }
    }
    delete copy.slots;  // (merged over an asset or a property after the cleaning above)
    return copy;
  }

  // The frame the scenes are drawn in. It is <iframe sandbox="allow-scripts"> with no allow-same-origin, so its origin is opaque:
  // it cannot read the studio's storage or page, and a request it sent to the studio would carry `Origin: null`, which the
  // maker's endpoints refuse. Its CSP lets it run its own inline script and draw, load nothing but data: and blob: (the Lottie's
  // images are embedded), connect nowhere, open no frames or forms. `unsafe-eval` is left out: lottie-web's one eval is the
  // expressions', which are off (and drawing needs none)
  const SCENE_CSP = "default-src 'none'; script-src 'unsafe-inline'; img-src data: blob:; font-src data:; style-src 'unsafe-inline'; " +
    "connect-src 'none'; base-uri 'none'; form-action 'none'";
  const SCENE_TIMEOUT_MS = 15000;  // a frame that has not said it is done by then is given up on, with the scenes it sent
  const PNG_URL = /^data:image\/png;base64,[A-Za-z0-9+/]+=*$/;
  // The frame's script (it runs there: the function is sent as text, so it uses nothing of this page). It tells the page it is
  // ready, takes the message {lottie, at, size, total}, draws each scene with lottie-web (svg, expressions off) -> an <img> ->
  // a white canvas -> PNG, and posts each back as {scene, data}, then {done: true}
  function sceneFrameScript() {
    "use strict";
    const send = (message) => parent.postMessage(message, "*");
    window.addEventListener("message", async (e) => {
      if (e.source !== parent || !e.data || !Array.isArray(e.data.at)) return;
      const { lottie: data, at, size: [pw, ph], total } = e.data;
      try {
        const box = document.createElement("div");
        box.style.cssText = `position:fixed;left:-99999px;top:0;width:${data.w}px;height:${data.h}px;overflow:hidden`;
        document.body.appendChild(box);
        const anim = window.lottie.loadAnimation({ container: box, renderer: "svg", loop: false, autoplay: false,
                                                   rendererSettings: { runExpressions: false }, animationData: data });
        if (!anim.isLoaded) await new Promise((resolve) => { anim.addEventListener("DOMLoaded", resolve); setTimeout(resolve, 3000); });
        for (let i = 0; i < at.length; i += 1) {
          try {
            anim.goToAndStop(Math.min(total - 1, Math.round(at[i] * total)), true);
            const svg = box.querySelector("svg").cloneNode(true);
            svg.removeAttribute("style");  // (100% of the box: the image has its own size)
            svg.setAttribute("width", String(pw));
            svg.setAttribute("height", String(ph));
            const src = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)], { type: "image/svg+xml;charset=utf-8" }));
            try {
              const img = new Image();
              await new Promise((resolve, reject) => { img.onload = resolve; img.onerror = () => reject(new Error("scene")); img.src = src; });
              const canvas = document.createElement("canvas");
              canvas.width = pw;
              canvas.height = ph;
              const ctx = canvas.getContext("2d");
              ctx.fillStyle = "#fff";  // (a transparent scene would be read on black)
              ctx.fillRect(0, 0, pw, ph);
              ctx.drawImage(img, 0, 0, pw, ph);
              send({ scene: i, data: canvas.toDataURL("image/png") });
            } finally { URL.revokeObjectURL(src); }
          } catch { /* this scene cannot be drawn: left out */ }
        }
      } catch { /* none can */ }
      send({ done: true });
    });
    send({ ready: typeof window.lottie === "object" });
  }
  // the text of the vendored lottie-web, asked of the studio once (the frame holds it inline: it may load nothing)
  let lottieSource = null;
  function lottieSourceText() {
    if (!lottieSource) {
      lottieSource = fetch("vendor/lottie.min.js").then((res) => {
        if (!res.ok) throw new Error(res.statusText);
        return res.text();
      });
      lottieSource.catch(() => { lottieSource = null; });  // (asked again next time)
    }
    return lottieSource;
  }
  // The scenes of an already cleaned Lottie drawn in such a frame: [{index (in `at`), url (a PNG data URL)}] of those that came
  // before the frame said it was done or SCENE_TIMEOUT_MS passed. The page takes from the frame's window nothing but strings
  // that are PNG data URLs; the frame is removed in every case (`timeoutMs` is SCENE_TIMEOUT_MS; a test gives a short one)
  async function drawScenesInFrame(lottieData, at, pw, ph, total, timeoutMs = SCENE_TIMEOUT_MS) {
    const source = await lottieSourceText();
    if (source.includes("</script")) throw new Error("lottie-web holds a script end");
    const frame = document.createElement("iframe");
    frame.setAttribute("sandbox", "allow-scripts");
    frame.setAttribute("aria-hidden", "true");
    frame.style.cssText = "position:fixed;left:-99999px;top:0;width:1px;height:1px;border:0";
    frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${SCENE_CSP}">` +
      `</head><body><script>${source}</script><script>(${sceneFrameScript})()</script></body></html>`;
    const scenes = [];
    let finish;
    const finished = new Promise((resolve) => { finish = resolve; });
    const onMessage = (e) => {
      if (e.source !== frame.contentWindow || !e.data || typeof e.data !== "object") return;
      const m = e.data;
      if (m.ready === true) frame.contentWindow.postMessage({ lottie: lottieData, at, size: [pw, ph], total }, "*");
      else if (m.ready === false || m.done === true) finish();
      else if (Number.isInteger(m.scene) && m.scene >= 0 && m.scene < at.length && !scenes.some((s) => s.index === m.scene) &&
               typeof m.data === "string" && m.data.length <= IMAGE_MAX * 2 && PNG_URL.test(m.data)) {
        scenes.push({ index: m.scene, url: m.data });
      }
    };
    window.addEventListener("message", onMessage);
    const timer = setTimeout(finish, timeoutMs);
    document.body.appendChild(frame);
    try { await finished; } finally {
      clearTimeout(timer);
      window.removeEventListener("message", onMessage);
      frame.remove();
    }
    return scenes;
  }
  // A Lottie's scenes as PNGs for the AI to look at: each fraction of its length (`at`) drawn by lottie-web in the frame above,
  // the longer side SCENE_PX at most. Entries are as createImages holds them ({mediaType, data (base64), name, url}); a scene that
  // cannot be drawn (or is over IMAGE_MAX) is left out. The frame is given lottieForScenes, a copy (the caller's Lottie stays as it
  // was). Frames count from the Lottie's own first frame, as goToAndStop does
  async function lottieFrames(data, at, label = "Lottie") {
    const w = Number(data?.w), h = Number(data?.h), ip = Number(data?.ip) || 0, op = Number(data?.op);
    if (!(w > 0 && h > 0 && op > ip) || !at?.length) return [];
    const scale = Math.min(1, SCENE_PX / Math.max(w, h)), pw = Math.max(1, Math.round(w * scale)), ph = Math.max(1, Math.round(h * scale));
    const total = Math.max(1, Math.floor(op - ip));
    let drawn = [];
    try { drawn = await drawScenesInFrame(lottieForScenes(data), [...at], pw, ph, total); } catch { /* none can */ }
    return drawn.sort((a, b) => a.index - b.index).flatMap(({ index, url }) => {
      const data64 = url.slice(url.indexOf(",") + 1), f = at[index];
      return data64.length * 0.75 > IMAGE_MAX ? []
        : [{ mediaType: "image/png", data: data64, name: `${label} ${SCENE_MARKS.get(f) || Math.round(f * 100) + "%"}`, url }];
    });
  }

  // ---- 만들기: a job; its progress as the job bars show it (jobLine), the seconds it has taken after it
  function renderCreateProgress() {
    const box = $("create-progress"), job = createJob;
    box.classList.toggle("busy", !!job);
    if (job) {
      box.hidden = false;
      box.style.setProperty("--pct", (job.total ? Math.round((job.done / job.total) * 100) : 0) + "%");
      const secs = Math.round((performance.now() - createJobStart) / 1000);
      $("create-progress-text").textContent = `${jobLine(job)} · ${secs}초`;
      return;
    }
    box.hidden = !createFailure;
    $("create-progress-text").textContent = createFailure
      ? createFailure.message + (createFailure.usage ? ` · 쓴 양: ${usageText(createFailure.usage)}` : "") : "";
  }
  // the request box's text (`fallback` when it is empty: a plan's own request), or "" said
  const requestText = (fallback = "") => {
    const request = $("create-request").value.trim() || fallback;
    if (!request) { toast("요청을 적어 주세요"); $("create-request").focus(); }
    return request;
  };
  // 바로 만들기 (the boxes as they are, the parts ticked as the scope; none chosen: not sent), and 이대로 만들기 (a plan settled
  // on the card, as the designer left it: made with what the plan was asked with, its base, its scope and the draft it
  // goes on from, and the request and images as they are now; the request the plan was asked with when the box is
  // empty). Taken, the card is done. Whether the server took it. The area of 「사용자 설정」 goes along as it is now (none
  // when it is off or no box is drawn), with a plan too (kept on the draft); the mark brought in is the one in the 기호
  // 칸 now (with a plan going on from a draft, that draft's: planMakeMark)
  async function makeMotion({ plan = null } = {}) {
    if (createJob) return false;
    if (!plan && createScopeEmpty()) { toast(SCOPE_NONE); return false; }
    const card = plan ? createPlan : null;
    const request = requestText(card ? card.asked.request : "");
    if (!request) return false;
    const from = card ? { ...card.asked, mark: planMakeMark(card) }
      : { base: $("create-base").value, style: $("create-style").value, continuing: createContinuing,
          mark: createContinuing ? createContinuing.mark : createMark, scope: createScope() };
    const body = createBody({ request, style: from.style, base: from.base, images: createImages, continuing: from.continuing,
                              plan, scope: from.scope, area: createArea(), mark: from.mark });
    const asked = { request, base: body.base, style: body.style, from: body.fromDraft || null, images: createImages.length };
    // (the draft this make goes on from: another 이어서 고치기 pressed since, while the plan was out or the POST in
    // flight, is not this make's and stays)
    const sent = from.continuing;
    // (refused, nothing was made: the chip and the fixed base stay, 만들기 again goes on from the same draft)
    const job = await sendCreateJob("api/motion-create", body, "create");
    if (!job) return false;
    createSentImages = [...createImages];  // (taken off once the draft comes: pollCreate)
    if (createContinuing === sent) clearContinuing();  // (taken: the next make starts anew, from the draft chosen again)
    closePlan();
    pollCreate(job.id, asked, "create");
    return true;
  }
  $("btn-create-make").onclick = () => makeMotion();
  // 연출안 받기 (and the card's 다시 다듬기, `refine`): the AI asked for the plan of the request, with the scope, the mark
  // and the draft gone on from; the card opens when it comes. A refine goes with the base, the way, the scope and the
  // draft the card was asked with, and sends the card's plan as the designer left it (its picks, removals, shapes and
  // comments) and the request it was asked with (the server keeps what has no comment when the request is the same,
  // and gives a plan anew when it changed). Going on from a draft made from a plan, 연출안 받기 sends that plan the same
  // way, with the draft's request. `fallback`: the request when the box is empty (다시 다듬기: the card's own). Whether
  // the server took it
  async function askPlan(fallback = "", { refine = false } = {}) {
    if (createJob) return false;
    if (!refine && createScopeEmpty()) { toast(SCOPE_NONE); return false; }
    const request = requestText(fallback);
    if (!request) return false;
    const card = refine ? createPlan : null;
    // going on from a draft made from a plan (연출안 받기): that plan goes as the plan the new request changes, with the
    // draft's request (the server tells the AI to keep what the request does not touch): the draft's own card as the
    // designer left it when it is open (its comments go with it), else the plan kept on the draft
    const own = !card && createContinuing && createPlan?.own === createContinuing.v ? createPlan : null;
    const from = !card && !own && createContinuing ? createDrafts.find((x) => x.v === createContinuing.v) : null;
    const kept = from?.plan && typeof from.request === "string" ? from.plan : null;
    const prev = card ? card.plan : own ? own.plan : kept;
    const prevRequest = card ? card.asked.request : own ? own.asked.request : kept ? from.request : null;
    // (a refine asks only when it would lose some of the card's changes, and so does the draft's own card sent with the
    // same request; with another request its changes go with it. Any other card open is thrown away: 「다시 연출안
    // 생성하기」 says so first, every time, and the card goes once the server has taken the ask)
    const anew = !card && !own && planAnew();
    const ok = card ? planRefineOk(card, request)
      : own ? request.trim() !== prevRequest.trim() || planRefineOk(own, request) : !anew || await planAnewOk();
    if (!ok || createJob) return false;  // (a job begun while it was asked: none goes)
    // (a refine goes with what the card was asked with, as its make does: a scope narrowed since never drops its items)
    const asked = card ? { ...card.asked, request, mark: planMakeMark(card) }
      : { request, base: $("create-base").value, style: $("create-style").value, continuing: createContinuing,
          mark: createContinuing ? createContinuing.mark : createMark, scope: createScope() };
    // (going on from a draft with a plan sent: the card that comes marks its items against that plan, planDiffOf)
    asked.previous = asked.continuing && prev ? planClone(prev) : null;
    const body = planBody({ request, style: asked.style, base: asked.base, images: createImages, scope: asked.scope,
                            continuing: asked.continuing, area: createArea(), mark: asked.mark,
                            plan: prev ? planClone(prev) : null, planRequest: prev ? prevRequest : null });
    asked.base = body.base;  // (a draft's own base)
    asked.style = body.style;
    const job = await sendCreateJob("api/motion-plan", body, "plan");
    if (!job) return false;
    if (anew) closePlan();  // (초기화, as 「다시 연출안 생성하기」 said: the plan asked anew opens when it comes)
    pollCreate(job.id, asked, "plan");
    return true;
  }
  $("btn-create-plan").onclick = () => askPlan();
  // the POST of a make or a plan: the job, or null when the server would not take it (said)
  async function sendCreateJob(url, body, kind) {
    $("btn-create-make").disabled = $("btn-create-plan").disabled = true;  // (till the server answers)
    let job;
    try {
      job = await fetchJson(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    } catch (e) {
      toast(e.status === 409 ? e.message : (kind === "plan" ? "연출안을 묻지 못했습니다: " : "만들기를 시작하지 못했습니다: ") + e.message);
      renderCreateForm();
      return null;
    }
    createJob = job;
    createJobKind = kind;
    createJobStart = performance.now();
    createFailure = null;
    renderCreateForm();
    return job;
  }

  // a poll that fails is asked again (the server goes on making, and has paid for, the motion): the make fails only
  // after CREATE_POLL_RETRIES more in a row. A plan's job (kind "plan") opens the card when it is done
  const CREATE_POLL_RETRIES = 3;
  async function pollCreate(id, asked, kind = "create") {
    let job, failed = 0;
    for (;;) {
      try { job = await fetchJson(`api/jobs/${id}`); failed = 0; }
      catch (e) {
        if (++failed > CREATE_POLL_RETRIES) {
          job = { state: "failed", message: "진행 상태를 받지 못했습니다: " + e.message };
          break;
        }
        await new Promise((r) => setTimeout(r, 1000));
        continue;
      }
      createJob = job;
      if (mode === "create") renderCreateProgress();
      if (job.state === "done" || job.state === "failed") break;
      await new Promise((r) => setTimeout(r, 1000));
    }
    createJob = null;
    reportTiming(`job ${kind}`, performance.now() - createJobStart, { state: job.state });
    if (job.state === "done" && kind === "plan") {
      openPlan(job.result, asked);
      if (mode !== "create") toast("모션 만들기: 연출안이 나왔습니다");
    } else if (job.state === "done") {
      const d = { v: createDrafts.length + 1, ...asked, ...job.result, savedAs: null };
      createDrafts.push(d);
      createShown = d.v;
      // the images the make was sent with are taken off (one attached while it was made stays for the next); kept when
      // the make failed, to try again with them
      createImages = createImages.filter((im) => !createSentImages.includes(im));
      renderCreateImage();
      if (mode !== "create") toast(`모션 만들기: 시안 v${d.v}가 나왔습니다`);
    } else {
      createFailure = { message: job.message || "실패", usage: job.usage || null };
      if (mode !== "create") toast(`모션 만들기 ${job.message || "실패"}`);
    }
    loadAiSettings().catch(() => {}).finally(() => { if (mode === "create") renderCreateSend(); });  // (today's spending)
    if (mode === "create") {
      renderCreateForm();
      renderCreateHistory();
      if (job.state === "done" && kind !== "plan") showCreateDraft();
    }
  }

  // 되돌리기 on a 범위 밖 변경: a new draft with that part as the draft compared with had it (no AI, nothing paid)
  let createReverting = false;
  async function revertPart(v, part) {
    const d = createDrafts.find((x) => x.v === v);
    if (!d || createReverting) return;
    createReverting = true;
    let res;
    try {
      res = await fetchJson("api/motion-create/revert", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ draftId: d.draftId, part }) });
    } catch (e) {
      toast("되돌리지 못했습니다: " + e.message);
      return;
    } finally { createReverting = false; }
    const made = { v: createDrafts.length + 1, request: d.request, base: d.base ?? null, style: d.style, from: d.draftId,
                   images: 0, ...res, savedAs: null };
    createDrafts.push(made);
    createShown = made.v;
    if (mode === "create") { renderCreateHistory(); showCreateDraft(); }
  }

  // ---- 이력: the drafts made here, the newest first
  function usageText(u, how) {
    if (!u) return "";
    const n = (v) => Number(v || 0).toLocaleString();
    return `입력 ${n(u.inputTokens)} · 출력 ${n(u.outputTokens)} 토큰` +
      (u.costUsd != null ? ` · 약 $${Number(u.costUsd).toFixed(3)}` : "") +
      (how === "claude-code" ? " (Claude Code: 구독 사용량이라 금액은 참고용)" : "");
  }
  function renderCreateHistory() {
    const list = $("create-history");
    if (!createDrafts.length) {
      list.innerHTML = `<li class="empty">아직 만든 시안이 없습니다. 요청을 쓰고 「연출안 받기」나 「바로 만들기」로 만들면 v1, v2…로 쌓입니다.</li>`;
    } else {
      list.innerHTML = [...createDrafts].reverse().map((d) => {
        const lines = (title, items, cls = "") => (items || []).length
          ? `<div class="create-sub ${cls}"><b>${title} ${items.length}</b><ul>${items.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>` : "";
        return `<li data-v="${d.v}" class="${d.v === createShown ? "selected" : ""}" tabindex="0">
          <div class="create-head"><b>v${d.v}</b><span>${d.base ? `베이스 ${esc(baseLabel(d.base))}` : "처음부터"}` +
          `${d.images ? ` · 이미지 ${d.images}장` : ""}` +
          `${Array.isArray(d.scope) && d.scope.length ? ` · 범위 ${esc(d.scope.map((p) => partLabel(String(p))).join("·"))}` : ""}` +
          `</span>${draftTags(d)}${d.savedAs ? `<span class="saved">저장됨 ${esc(d.savedAs)}</span>` : ""}</div>
          <div class="create-req">${esc(d.request)}</div>
          ${d.note ? `<div class="create-note">${esc(d.note)}</div>` : ""}
          ${lines("고친 곳", d.fixes)}${lines("경고", d.warnings, "warns")}${outsideHtml(d)}
          <div class="create-usage">${esc(usageText(d.usage, d.mode))}</div>
          <button type="button" class="create-go-on" data-continue="${d.v}" title="이 시안의 움직임과 새 그림을 AI에게 넘겨, 요청한 점만 고친 새 시안을 만듭니다">이어서 고치기</button></li>`;
      }).join("");
      list.querySelectorAll("li[data-v]").forEach((li) => {
        const pick = () => { createShown = Number(li.dataset.v); renderCreateHistory(); showCreateDraft(); };
        li.onclick = pick;
        // (the button inside is the one its own key presses are for)
        li.onkeydown = (e) => { if (e.target === li && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); pick(); } };
      });
      list.querySelectorAll("button[data-continue]").forEach((btn) => {
        btn.onclick = (e) => { e.stopPropagation(); continueDraft(Number(btn.dataset.continue)); };
      });
      list.querySelectorAll("button[data-revert]").forEach((btn) => {
        btn.onclick = (e) => {
          e.stopPropagation();
          revertPart(Number(btn.closest("li[data-v]").dataset.v), btn.dataset.revert);
        };
      });
    }
    const shown = createDrafts.find((d) => d.v === createShown);
    $("btn-create-play").disabled = !shown;
    $("btn-create-save").disabled = !shown;
    $("btn-create-save").textContent = shown ? `이 모션으로 저장 (v${shown.v})` : "이 모션으로 저장";
    $("btn-create-v1").disabled = createDrafts.length < 2 || createShown === 1;
    renderCreateExport();
  }
  // 「Lottie 내보내기」 and 「GIF로 내보내기」: both shut with no draft shown and while either export goes (the one going says so)
  function renderCreateExport() {
    const shut = !createDrafts.some((d) => d.v === createShown) || !!createExporting;
    $("btn-create-export").disabled = $("btn-create-gif").disabled = shut;
    $("btn-create-export").textContent = createExporting === "lottie" ? "내보내는 중…" : "Lottie 내보내기";
    $("btn-create-gif").textContent = createExporting === "gif" ? "GIF 만드는 중…" : "GIF로 내보내기";
  }
  // v1 again: shown, and its base, way and request back in the boxes (the later drafts stay in the list)
  $("btn-create-v1").onclick = () => {
    const d = createDrafts[0];
    if (!d) return;
    createShown = 1;
    clearContinuing(false);  // (the boxes are v1's now, not a draft's to go on from)
    $("create-request").value = d.request;
    setCreateBase(d.base);
    setCreateMark(typeof d.mark === "string" ? d.mark : "");  // (the chips drawn by it too)
    renderCreateScope();
    $("create-style").value = CREATE_STYLES.has(d.style) ? d.style : "reuse";
    renderCreateHistory();
    showCreateDraft();
  };

  // ---- the preview: the draft on the avatar of 편집, played by the 모션 tab's player
  function createStatus(text) { $("create-status").textContent = text || ""; }
  // 「모션 재생」: the draft shown in 이력 played from the start, a card open or not (over a card with new graphics to
  // place, its boxes are not drawn while it plays: planHoldsPreview)
  $("btn-create-play").onclick = () => {
    if (!createDrafts.some((x) => x.v === createShown)) return;
    createReplay = true;
    showCreateDraft();
  };
  // 새 그림: the graphics of the draft shown, a card each; no card, no panel
  function renderCreateGraphics() {
    const d = createDrafts.find((x) => x.v === createShown);
    const graphics = Array.isArray(d?.graphics) ? d.graphics : [];  // (a draft kept before graphics has none)
    $("create-graphics").hidden = !graphics.length;
    $("create-graphic-list").innerHTML = graphics.map((g) => graphicHtml(g)).join("");
  }
  const previewKey = (d, sel) => `${d.draftId} ${JSON.stringify(sel)}`;
  // the preview of a draft on an avatar, asked of the server and kept: the draft is played and exported from the same answer
  async function askPreview(d, sel) {
    const res = await fetchJson("api/motion-create/preview", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ draftId: d.draftId, selection: sel }) });
    createPreviews.set(previewKey(d, sel), res);
    return res;
  }
  async function showCreateDraft() {
    const token = ++createPreviewToken, frame = $("frame");
    const d = createDrafts.find((x) => x.v === createShown);
    renderCreateGraphics();  // (the panel needs no preview: it shows even when the preview cannot be made)
    const still = () => {
      drawAvatar(frame, selection, { animate: false, emoji: false });
      $("scrub").max = "0"; playerLength(0); $("btn-play").textContent = "▶";
      createPlaying = false;
      renderBriefOverlay();  // (the mark picked over the avatar at rest again)
    };
    ensureAreaFace();  // (「사용자 설정」 on: the parts of the avatar shown, asked again when it is another)
    renderBriefOverlay();
    // (a plan card with new graphics to place: the avatar at rest, those drawn over it to edit; a card without them, or
    // 「모션 재생」 pressed, plays the draft shown, the draft gone on from after 이어서 고치기)
    if (planHoldsPreview()) {
      still();
      createStatus(planStatus());
      return;
    }
    const base = $("create-base").value;
    if (!d && base) { showCreateBase(base, token, still); return; }
    if (!d) {  // (no draft and no base: the avatar at rest; 「사용자 설정」's box drawn over it)
      still();
      createStatus(createAreaOn ? areaStatus() : "요청을 쓰고 「연출안 받기」나 「바로 만들기」를 누르면 여기에서 재생됩니다.");
      return;
    }
    // the draft's line (kept for the area's to follow: areaSay), with the card's after it while one is open, else
    // 「사용자 설정」's while it is on (its box stays over the draft played, to drag)
    const say = (text) => {
      createDraftLine = text;
      createStatus(text + (createPlan ? ` · ${planStatus()}` : createAreaOn ? ` · ${areaStatus()}` : ""));
    };
    const face = selectedItemId("faceexpression", selection) || "";
    if (!FACE_PREFIXES.some((p) => face.startsWith(p))) {
      still();
      say("이 아바타의 얼굴은 아직 모션을 지원하지 않습니다. 편집 탭에서 인상 1~4 얼굴로 바꿔 주세요.");
      return;
    }
    const sel = effectiveSelection(selection);
    let res = createPreviews.get(previewKey(d, sel));
    if (!res) {
      say(`v${d.v} 미리보기를 만드는 중… (처음 쓰는 아이템은 준비하느라 더 걸립니다)`);
      try {
        res = await askPreview(d, sel);
      } catch (e) {
        // (the draft before is stopped: the history and the save button point at this one now)
        if (token === createPreviewToken && mode === "create") {
          still();
          say(`v${d.v} 미리보기를 만들지 못했습니다: ` + e.message);
        }
        return;
      }
    }
    if (token !== createPreviewToken || mode !== "create") return;
    if (!res.lottie) { still(); say("조각이 없는 아이템이 있어 재생하지 못했습니다."); return; }
    playCreateLottie(res.lottie);
    renderBriefOverlay();  // (the mark picked not drawn over the draft played: it plays its own)
    say(`v${d.v} · ${(res.frames / res.lottie.fr).toFixed(1)}초` +
      (res.missing?.length ? ` · 빠진 아이템 ${res.missing.length}개` : "") +
      (res.made?.length ? ` · 아이템 ${res.made.length}개를 준비함` : ""));
  }
  // no draft shown and a base chosen (편집 of a motion, or one picked in the box): the base played as it is on the avatar
  // (api/motion-create/preview with "base", kept by the base and the avatar), the request's line after its own; the
  // avatar at rest when it cannot be (a face not supported, the server refusing)
  async function showCreateBase(base, token, still) {
    const say = (text) => {
      createDraftLine = text;
      createStatus(`${text} · 요청을 쓰고 「연출안 받기」나 「바로 만들기」를 누르면 시안이 여기에서 재생됩니다` +
                   (createAreaOn ? ` · ${areaStatus()}` : ""));
    };
    const name = baseLabel(base);
    const face = selectedItemId("faceexpression", selection) || "";
    if (!FACE_PREFIXES.some((p) => face.startsWith(p))) {
      still();
      say(`베이스 ${name} · 이 아바타의 얼굴은 아직 모션을 지원하지 않습니다`);
      return;
    }
    // (as a make keeps it: its marks other than the one in the 기호 box left out, studio_server.clean_preview)
    const mark = createMark, sel = effectiveSelection(selection), key = `base:${base} ${mark} ${JSON.stringify(sel)}`;
    let res = createPreviews.get(key);
    if (!res) {
      still();
      say(`베이스 ${name} 준비 중… (처음 쓰는 아이템은 준비하느라 더 걸립니다)`);
      try {
        res = await fetchJson("api/motion-create/preview", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ base, mark, selection: sel }) });
        createPreviews.set(key, res);
      } catch (e) {
        if (token === createPreviewToken && mode === "create") { still(); say(`베이스 ${name} · 재생하지 못했습니다: ${e.message}`); }
        return;
      }
    }
    if (token !== createPreviewToken || mode !== "create") return;
    if (!res.lottie) { still(); say(`베이스 ${name} · 조각이 없는 아이템이 있어 재생하지 못했습니다`); return; }
    playCreateLottie(res.lottie, { autoplay: false });  // (not played by itself: ▶ plays it)
    renderBriefOverlay();  // (the mark picked drawn over it till it plays: then it plays its own)
    say(`베이스 ${name} · ${(res.frames / res.lottie.fr).toFixed(1)}초 · ▶로 재생합니다`);
  }
  // the base box changed by hand: the preview plays it while no draft is shown
  $("create-base").onchange = () => { if (mode === "create" && !createDrafts.some((x) => x.v === createShown)) showCreateDraft(); };
  // as playRig: the player's play, bar, speed and loop work on frame._anims. autoplay false (the base of 편집): loaded on
  // its first frame, paused, till ▶ is pressed; the mark picked stays drawn over it till then (createPlaying: once it plays)
  function playCreateLottie(data, { autoplay = true } = {}) {
    const frame = $("frame");
    destroyAvatar(frame);
    frame._active = 0;
    frame.style.background = resolveAvatar(selection).background || "#fff";
    const holder = document.createElement("div");
    holder.className = "layer";
    frame.appendChild(holder);
    rigPaused = !autoplay;
    // (a copy: lottie-web completes what it plays in place, and the preview kept in createPreviews is what 내보내기 sends)
    const anim = lottie.loadAnimation({ container: holder, renderer: "svg", loop: $("loop").checked, autoplay,
                                        animationData: JSON.parse(JSON.stringify(data)) });
    anim.setSpeed(Number($("speed").value));
    frame._anims = [anim];
    createPlaying = autoplay;
    $("scrub").max = String(data.op - 1);
    const show = () => {
      $("scrub").value = String(Math.floor(anim.currentFrame)); playerLength(data.op, data.fr);
      if (!createPlaying && !anim.isPaused) { createPlaying = true; renderBriefOverlay(); }  // (▶ pressed: it plays its own mark)
    };
    anim.addEventListener("enterFrame", show);
    anim.addEventListener("complete", () => { rigPaused = true; $("btn-play").textContent = "▶"; });
    show();
    $("btn-play").textContent = autoplay ? "❚❚" : "▶";
  }

  // ---- 이 모션으로 저장: a name (u_...), a label and a kind asked in the page
  function suggestName(d) {
    const words = (d.request.toLowerCase().match(/[a-z0-9]+/g) || []).slice(0, 3);
    const stem = words.length ? words.join("_") : `${(d.base || "new").replace(/^u_/, "")}_v${d.v}`;
    return ("u_" + stem.replace(/[^a-z0-9_]/g, "")).slice(0, 42);
  }
  async function askName(value) {
    for (;;) {
      const got = await askText("모션 이름 (u_로 시작, 영문 소문자·숫자·밑줄)", value);
      if (got === null) return null;
      value = got.trim();
      if (USER_NAME.test(value)) return value;
      toast("이름은 u_ 뒤에 영문 소문자·숫자·밑줄 1~40자로 적어 주세요");
    }
  }
  async function saveDraft() {
    const d = createDrafts.find((x) => x.v === createShown);
    if (!d) return;
    // (the name of an earlier save of this draft is taken: a motion kept is never written over, so a new one is suggested)
    let name = await askName(suggestName(d));
    if (name === null) return;
    const label = await askText(`모션 목록에 보일 이름 (${USER_LABEL_MAX}자까지)`,
                                d.label || d.request.replace(/\s+/g, " ").slice(0, 16), { maxLength: USER_LABEL_MAX });
    if (label === null) return;
    let kind = d.kind || (d.base && motionKind(d.base)) || "동작";
    for (;;) {
      const got = await askText("종류 (동작 또는 감정)", kind);
      if (got === null) return;
      kind = got.trim();
      if (kind === "동작" || kind === "감정") break;
      toast("종류는 「동작」이나 「감정」으로 적어 주세요");
    }
    let saved;
    for (;;) {
      try {
        saved = await fetchJson("api/user-motions", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "save", draftId: d.draftId, name, label: label.trim() || name.slice(0, USER_LABEL_MAX), kind }) });
        break;
      } catch (e) {
        if (e.status === 400 && /이미 있는 이름/.test(e.message)) {  // taken: another name (a motion of the list is never written over)
          toast(`${name}: 이미 있는 이름입니다. 다른 이름을 적어 주세요`);
          name = await askName(name);
          if (name === null) return;
          continue;
        }
        toast("저장하지 못했습니다: " + e.message);
        return;
      }
    }
    Object.assign(d, { savedAs: saved.name, label: saved.label, kind: saved.kind });
    try { await refreshManifest(); } catch { /* the list shows it next time */ }
    if (mode === "create") { renderCreateBase(); renderCreateHistory(); }
    // (a save over a motion put into the release: the server says whether it stays in the app engine's package)
    const release = saved.release ? " · 릴리즈에 들어 있는 모션이라 앱 엔진 패키지에 이 내용이 들어갑니다"
      : saved.releaseDropped ? " · 새 그림이 있어 릴리즈에서 빠졌습니다" : "";
    toast(`'${saved.label}'(${saved.name})을 저장했습니다. 모션 목록에서 생성하면 재생됩니다${release}`);
  }
  $("btn-create-save").onclick = saveDraft;
  // 「Lottie 내보내기」 and 「GIF로 내보내기」: the draft shown, on the avatar of 편집, written to output/<date>/draft_v<v>.<json|gif>.
  // Both send the same Lottie: the preview the draft played from (asked when the cache has none). `send(d, lottie)` posts it
  // and says where it was saved in a notice (noteSaved: pressed, the Finder); one export at a time (createExporting says which)
  async function exportShown(kind, send) {
    const d = createDrafts.find((x) => x.v === createShown);
    if (!d || createExporting) return;
    const face = selectedItemId("faceexpression", selection) || "";
    if (!FACE_PREFIXES.some((p) => face.startsWith(p))) {
      toast("이 아바타의 얼굴은 아직 모션을 지원하지 않아 내보낼 수 없습니다. 편집 탭에서 인상 1~4 얼굴로 바꿔 주세요");
      return;
    }
    createExporting = kind;
    renderCreateExport();
    try {
      const sel = effectiveSelection(selection);
      const res = createPreviews.get(previewKey(d, sel)) || await askPreview(d, sel);
      if (!res.lottie) { toast("조각이 없는 아이템이 있어 내보낼 수 없습니다"); return; }
      await send(d, res.lottie);
    } catch (e) {
      toast("내보내지 못했습니다: " + e.message);
    } finally {
      createExporting = false;
      renderCreateExport();
    }
  }
  const postExport = (url, body) => fetchJson(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  // The server puts the draft's own motion in the Lottie file (draftId), so the studio can take it in again as a base: no
  // motion data goes from here
  async function exportDraft() {
    await exportShown("lottie", async (d, lottie) => {
      const saved = await postExport("api/export/lottie", { motion: `draft_v${d.v}`, lottie, draftId: d.draftId });
      noteSaved("Lottie를 저장했습니다", saved.path);
    });
  }
  // The GIF is drawn by the server frame by frame (a few seconds for a long motion) and carries no motion: nothing to take in again
  async function exportGif() {
    await exportShown("gif", async (d, lottie) => {
      const saved = await postExport("api/motion-create/export-gif", { motion: `draft_v${d.v}`, lottie });
      noteSaved("GIF를 저장했습니다", saved.path);
    });
  }
  $("btn-create-export").onclick = exportDraft;
  $("btn-create-gif").onclick = exportGif;
