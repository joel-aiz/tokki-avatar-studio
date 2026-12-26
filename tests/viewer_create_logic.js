// The maker's page logic (catalog/studio/create.js) run in node with the rest of the studio stood in for: no
// browser, no server. `node tests/viewer_create_logic.js <scenario>` prints what the scenario saw as JSON.
//   poll-retry    a job poll fails twice, then the make is done: the draft comes in (a poll that fails once does
//                 not lose a make the server goes on with)
//   poll-give-up  every poll fails: the make fails after the retries, and says so
//   preview-fail  the draft's preview cannot be made: the one playing before is stopped (still) and the failure said
//   body          the body of a make: the way (style), the images, and the draft it goes on from with that draft's base
//   images        files picked or dropped: the images among them attached up to 3, the rest said why; the button counts
//   graphic       one card of 「새 그림」: the svg only as an <img> data URL, the names escaped and in Korean
//   history       the drafts' rows: the way, the draft gone on from (v1에서) and the 「이어서 고치기」 button
//   continue      「이어서 고치기」: the chip, the base fixed to the draft's, the make that sends fromDraft, ✕
//   continue-fail  the make's POST is refused: the chip and the fixed base stay (✕ clears them)
//   continue-switch  from one draft to another with no ✕ between: the base box goes back to what the designer chose; a
//                 draft whose base is no longer in the list shows its name in the box (a temporary option)
//   continue-race  another 「이어서 고치기」 pressed while the POST is in flight: the accepted make does not wipe it
//   graphics-panel  the 「새 그림」 panel of the draft shown: a card each, hidden when there are none
//   v1-gone       「v1로 되돌리기」 when v1's base is no longer in the list: its name in the box (a temporary option), gone
//                 once another draft is gone on from
//   scope         고칠 범위's list: all ticked at first (the whole motion), with or without a base; the parts ticked go
//                 with the plan and the make; 전체 선택 ticks or clears them all; none ticked stops the makes
//   scope-boxes   the boxes of the parts in the scope over the preview, and 박스 표시 hiding them (and 사용자 설정's)
//   plan-card     the plan card (catalog/studio/plan.js): each item in sentences with its source, the flow's stages
//                 numbered with their times, the choices as boxes or dots, the candidates as the server's pictures, what
//                 the designer changed marked, the AI's words escaped
//   plan-make     연출안 받기 -> the card -> a choice, a way, a shape and a comment -> 이대로 만들기: the plan sent as the
//                 designer left it
//   plan-anew     연출안 받기 with a card open reads 「다시 연출안 생성하기」 and asks first, every time (취소 / 다시 하기):
//                 취소 sends nothing, 다시 하기 closes the card once the server took the ask (a refused one keeps it);
//                 닫기 gives 연출안 받기 back
//   hair-list     헤어's list: one slot, a hair picked asks what it does once and its bar says it; one too short to bend
//                 shuts 수정
//   list-preview  the list's left column: a hint till an item is picked, then the item moving as it is saved (an
//                 accessory alone, a hair on the avatar in the server's motion), not asked again for the one shown
//   list-still    the list's preview while it is made: the still picture (an accessory alone cut to its area, a hair on
//                 the avatar) with the ring over it, gone when it plays or fails
//   editor-still  the editor's preview while it is made: the still with the ring each time it is asked
//   item-delete   the bar's 「삭제」 for an item that moves: asked first, then no settings saved for it (an accessory's
//                 rules {}, a hair's parts all off); none for one that does not move (생성)
//   hair-retry    a hair's bar when the server did not answer: said, 수정 open, asked again on the next pick
//   hair-editor   the editor on a hair: the avatar by default, a motion box to preview it in, the whole part as where it
//                 moves, a strength picked saved; an accessory after it: alone, no motion box
//   item-list     악세사리 · 바디템's list: no preview (wide, no player), an item picked opens the bar at the bottom with
//                 생성 (no motion) or 수정 (a motion), ✕ closes it, another tab lets the pick go
//   item-card     악세사리 · 바디템 (items.js): each tab its own slots; an item's saved motion as a plan card (its parts in
//                 sentences, 「지금 있는 움직임」, the one choice 「지금 그대로」), the AI's words escaped, 핵심 marked
//   itemedit-open  생성 / 수정 opens the item editor: its tab kept pressed, the item's card, the item alone on the preview
//                 (its area as the overlay's viewBox), 「아바타에 입혀 보기」 (shut for a face of no motion), 「모션 재생」
//   itemedit-leave  leaving the editor with the card changed asks first (취소 stays), unchanged it does not; ← 목록
//   itemedit-save  저장 sends the plan with the request it was asked with; the card stays, what was taken out gone, the rest
//                 the item's now, nothing to save any more
//   itemedit-versions  이력: each plan asked or refined and each save a version (v1, v2…, newest first under 「저장된
//                 움직임」), going on from the one shown (from); a version pressed opens its plan (asked first when the card
//                 was changed); the request's words escaped
//   itemedit-export  the preview's Lottie exported as a Lottie and a GIF (the notice), both shut with no preview and while
//                 one goes; a failure said
//   history-items  the history tab with the items' works beside the motions' (newest first): an item's row, a list that
//                 cannot be read said on the status line while the other is shown, an item's work opened in the item editor
//                 with its versions in 이력 (one no longer kept left out and said)
//   item-acts     the item card's choices with no AI: a choice, ✕, the side, where it moves picked on the preview's boxes,
//                 what stops 저장, 저장 and 되돌리기; each change previewed with the card's plan
//   item-ask      연출안 받기 (the request), 「다시 연출안 생성하기」 asking first, 다시 다듬기 with the card and its request
//   plan-acts     what the card's choices do with no AI asked (another flow, the length, a base item taken out and back,
//                 a mark offered into the 기호 칸), what stops 이대로 만들기 (motion_plan.plan_block's), the comments
//                 counted and sent with 다시 다듬기, 닫기 asking first
//   outside       a draft's 범위 밖 변경, a 되돌리기 each: the revert's POST and the new draft in the history
//   area          an area drawn on the preview kept from the nearest anchor in r, and back; the preview's boxes and
//                 circles drawn, dragged and pulled (only the graphics new in the plan)
//   continue-plan  「이어서 고치기」 then 연출안 받기: the plan asked with the draft (and its plan), the card opened
//   continue-own  「이어서 고치기」 of a draft made from a plan: its own card, every item folded, the draft played
//   continue-play  「모션 재생」: the draft shown played from the start, a card open or not; 이어서 고치기 plays the draft
//                 gone on from; a card with new graphics holds the preview at rest till 「모션 재생」, and takes it back
//   continue-diff  연출안 받기 going on from a draft made from a plan: that plan sent with the draft's request, the card
//                 that comes folding the items as they were, 「바뀜」 on the changed, 「새 항목」 on the new
//   area-parts    the parts a box covers (half of one of a part's pieces or more), in the order of motion_parts.FIXED;
//                 with a JSON {parts, boxes} after the name, the parts each of those boxes covers on those pieces
//   area-nobox    「사용자 설정」 on with no box: nothing added to the scope, a box asked for; the plan's 이대로 만들기 sends
//                 the area as it is now
//   area-scope    「사용자 설정」: the avatar's parts asked, a box drawn on the preview marks the parts it covers, the make
//                 and the plan send them with the area in r; the card's boxes over it and back; another avatar asks
//                 again; off, no area
//   mark          the 기호 box under the base: its options asked with the avatar's face; a mark picked shows on the
//                 preview at its anchor (in a 「사용자 설정」 box, fitted in its middle), 고칠 범위's list not changed (its
//                 graphic in a scope sent), `mark` in the bodies; 선택 안 함 takes it all away
//   mark-card     a plan with the mark brought in: its shapes drawn at its place and its circle as big as it is drawn
//   import-base   a Lottie taken in as the base: its option under 「가져옴」, picked, kept when the list is made anew, the
//                 base of the make; one the studio already has is only picked; the file box and the button
//   import-reference  a Lottie with no motion of the studio's: its scenes attached as reference images up to the places
//                 left, and why none or fewer were
//   import-errors  a file over 24 MB, one that is no JSON and one the server refuses are said and send nothing
//   drop-json     files dropped on the drop zone (the middle column, the request's, and the right one, the base's): the
//                 first .json to the import, the others as images
//   export-draft  the draft shown exported as a Lottie (its preview, kept as the server sent it), the button shut while
//                 it goes and with no draft, and a failure said
//   save-new-name  a taken name is asked again with another, never over it (no replace, no confirm)
//   edit-motion   editMotion(name): the maker open on that base, no mark, nothing going on from, the request box empty
//   history-list  히스토리 (catalog/studio/history.js): a row a work (when, the base, the first request, v1~vN, 연출안, the
//                 name saved as), ▸ unfolding its versions, the list empty, without the server
//   history-open  a version or a row opened: the work's drafts asked, in 이력 as v1…vN (asked first only when 이력 holds
//                 another work's), the one picked shown and played, the boxes its own; a draft gone left out and said
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const scenario = process.argv[2];
const els = new Map();
const element = (id) => {
  if (!els.has(id)) {
    els.set(id, {
      id, textContent: "", hidden: false, disabled: false, value: "", innerHTML: "", title: "", max: "",
      style: { setProperty() {} }, classList: { toggle() {}, add() {}, remove() {} }, dataset: {},
      replaceChildren() {}, querySelector: () => element(id + ":q"), querySelectorAll: () => [],
      prepend() {}, after() {}, appendChild() {}, focus() { seen.focused.push(id); }, click() { seen.clicks.push(id); },
      parentElement: null,
      // (what a page hangs on it is kept, to be called: the drop on the middle and the right columns)
      addEventListener(type, fn) { (this.handlers || (this.handlers = {}))[type] = fn; }, contains: () => false,
    });
  }
  return els.get(id);
};
// a <select> that holds only the values it has an option for, as a real one does (a value it has none for reads ""),
// with the options appended and removed like a page's (a plain property would keep any value and hide a blank box)
const selectLike = (el, values, { replaced = false } = {}) => {
  const options = new Map(values.map((v) => [v, v]));
  let current = "";
  Object.defineProperty(el, "value", { get: () => current, set: (v) => { current = options.has(v) ? v : ""; }, configurable: true });
  el.append = (o) => {
    options.set(o.value, o.text);
    o.remove = () => { options.delete(o.value); if (current === o.value) current = ""; };
  };
  el.options = () => [...options];
  if (replaced) {  // (its options put anew by replaceChildren, as a page's are)
    el.replaceChildren = (...os) => {
      options.clear();
      os.forEach((o) => el.append(o));
      if (!options.has(current)) current = "";
    };
  }
  return el;
};
// the base box with its groups: the options flat as selectLike keeps them, and `groups()` the <optgroup>s as [label,
// [option texts]]. The page makes a group with document.createElement("optgroup"), so that is stood in for in a
// scenario that builds the list (`groupMaker`)
const groupedSelect = (el, values) => {
  selectLike(el, values, { replaced: true });
  const groups = [], flat = el.replaceChildren;
  el.replaceChildren = (...os) => {
    groups.length = 0;
    flat(...os.flatMap((o) => {
      if (!o.children) return [o];
      groups.push([o.label, o.children.map((c) => c.text)]);
      return o.children;
    }));
  };
  el.groups = () => groups.map(([label, texts]) => [label, [...texts]]);
  return el;
};
const groupMaker = () => ({ label: "", children: [], append(...os) { this.children.push(...os); } });
// a file as the page's pickers give it
const fileOf = (name, text, { type = "application/json", size = text.length } = {}) => ({ name, type, size, text: async () => text });
let release;  // (lets the POST of a make go, in the race scenario)
const gate = new Promise((r) => { release = r; });
let releaseFace;  // (lets another avatar's parts come, in the area scenario)
const faceGate = new Promise((r) => { releaseFace = r; });
const seen = { toasts: [], polls: 0, stills: 0, played: 0, posts: [], reverts: [], plans: [], faces: [],
               imports: [], exports: [], gifs: [], saves: [], previews: 0, confirms: 0, clicks: [], focused: [], frames: [], asks: [],
               yeses: [], notes: [] };
let importAnswer = null;  // (what api/motion-create/import answers, per scenario)
let exportGate = null;    // (holds the export's POST, in the export-draft scenario)
let exportFails = false;
let jobFails = false;  // (a make's job polled: failed)
let planAnswer = null;  // (what a plan job's result is, per scenario: PLAN_RESULT() when none)
const answers = [];  // (what askText answers, in turn; null when none is left: cancelled)
let confirmAnswer = true;  // (what confirm answers)
let yesAnswer = true;  // (what askYes answers: 다시 하기 true, 취소 false)
let planRefused = false;  // (api/motion-plan refuses the ask, as when another job is going: 409)
// 히스토리: the list api/motion-drafts gives (two works: three drafts gone on one from another, and one from scratch),
// a time of their own (seconds), and a draft's result as api/motion-drafts/<id> gives it; the drafts no longer kept
const HISTORY_T = 1763350200;
let historyAnswer = null;
// the items' versions (api/item-drafts): none, unless a scenario gives some (an Error is thrown, as a refusal)
let itemHistoryAnswer = { works: [], kept: 50 };
const ITEM_VERSION = (id, created, request, kind = "plan", more = {}) => ({ id, created, request, item: "backitem004", slot: "bditem",
  slotLabel: "백아이템", from: null, kind, ...more });
const historyGone = new Set();
const HISTORY_DRAFT = (id, created, request, more = {}) => ({ id, created, request, base: "angry", baseLabel: "화남", plan: false,
  savedAs: null, graphics: [], from: null, ...more });
const HISTORY = () => ({ kept: 50, works: [
  { drafts: [HISTORY_DRAFT("h1", HISTORY_T, "불꽃 <b>크게</b>"),
             HISTORY_DRAFT("h2", HISTORY_T + 60, "더 천천히", { plan: true, savedAs: "u_<fire>", graphics: ["flame"], from: "h1" }),
             HISTORY_DRAFT("h3", HISTORY_T + 125, "조금 작게", { from: "h2" })] },
  { drafts: [HISTORY_DRAFT("h4", HISTORY_T - 3600, "처음부터 만든 것", { base: null, baseLabel: null })] }] });
const HISTORY_RESULT = (id) => ({ draftId: id, edit: {}, fixes: [], warnings: [], usage: { inputTokens: 0, outputTokens: 0 },
  note: "", mode: "fake", base: id === "h4" ? null : "angry", style: id === "h2" ? "new" : "reuse",
  from: { h2: "h1", h3: "h2" }[id] || null, graphics: [], plan: null, scope: [], outside: [], compare: null, area: null,
  mark: id === "h2" ? "anger" : null, candidates: {}, checks: {}, request: `요청 ${id}`, savedAs: id === "h2" ? "u_fire" : null,
  created: HISTORY_T });
// the avatar's face as the server's jobs give it: r 30
const FACE = { canvas: [545, 763], r: 30, sizes: { half: 1.75, mark: 3.5, double: 7, head: 13 },
               anchors: { spot: [350, 190], forehead: [240, 215], top: [230, 110], cheek_L: [200, 310], cheek_R: [290, 310] } };
// a plan as the server's job gives it (motion_plan.clean_plan's form; the fire example of tests/test_motion_plan.py):
// the flow (two other flows: one of four stages, one of two), 화남's face (the base's), the body with three choices of
// which many may be on, the head with two of which one, the new fire with three shape candidates, 화남's 빠직 (the
// base's), a mark offered into the 기호 칸, and an ask that cannot be made as asked with its ways (the first adds a
// graphic, the last leaves it out)
const STAGE = (name, about, from, to, ease = "smooth") => ({ name, about, from, to, ease });
const ITEM = (id, kind, title, more = {}) => ({
  id, kind, title, summary: `${title}이(가) 움직입니다.`, details: [`${title}의 움직임을 풀어 쓴 문장입니다.`],
  source: { motion: null, text: "「놀람」 모션처럼 빠르게 바뀝니다." }, base: false, parts: [], options: null, graphic: null,
  offer_mark: null, key: false, removed: false, comment: "", revised: false, ...more });
const FLAME = (x, fill = "#F2463A") => ({ pivot: [x, 0], shapes: [{ type: "path", d: `M${x - 1} 0L${x} -4L${x + 1} 0Z`, fill, opacity: 1 }] });
const PLAN = () => ({
  read: "화가 꾹 참아지다가 한순간 머리 위로 불꽃이 터져 나오고, 잠시 활활 타다가 가라앉는 모션으로 읽었습니다.",
  frames: 60,
  stages: [STAGE("참음", "화난 얼굴로 몸이 살짝 움츠러들며 힘이 들어갑니다.", 0, 12), STAGE("폭발", "머리 위로 불꽃이 한순간에 솟구칩니다.", 12, 18, "snap"),
           STAGE("활활", "불꽃이 크게 일렁이며 탑니다.", 18, 48), STAGE("가라앉음", "불꽃이 잦아들고 쉬는 얼굴로 돌아옵니다.", 48, 60)],
  flows: [{ id: "slow", label: "천천히 끓어오름", about: "참는 구간을 길게 두고 천천히 터집니다.",
            stages: [STAGE("참음", "오래 참습니다.", 0, 24), STAGE("폭발", "터집니다.", 24, 30, "snap"), STAGE("활활", "탑니다.", 30, 50),
                     STAGE("가라앉음", "돌아옵니다.", 50, 60)] },
          { id: "burst", label: "처음부터 활활", about: "폭발 없이 시작부터 불꽃이 타오릅니다.",
            stages: [STAGE("활활", "처음부터 탑니다.", 0, 45), STAGE("꺼짐", "꺼집니다.", 45, 60)] }],
  items: [
    ITEM("flow", "flow", "흐름", { summary: "네 구간으로 나눕니다. 폭발은 아주 짧게, 활활 타는 구간을 가장 길게 둡니다.", details: [] }),
    ITEM("face", "face", "얼굴", { base: true, parts: ["eyes", "brows", "mouth", "cheeks"],
                                   source: { motion: null, text: "베이스(화남) 그대로입니다." } }),
    ITEM("body", "body", "몸 · 팔", { parts: ["body"], source: { motion: "surprised", text: "「놀람」 모션처럼 빠르게 바뀝니다." },
      options: { multi: true, list: [{ id: "shrink", label: "움츠림", about: "참는 동안 움츠립니다.", on: true },
                                     { id: "jump", label: "들썩임", about: "폭발 때 한 번 튑니다.", on: true },
                                     { id: "shake", label: "부르르 떨림", about: "타는 동안 떱니다.", on: false }] } }),
    ITEM("head", "head", "고개 · 시선", { parts: ["head"],
      options: { multi: false, list: [{ id: "up", label: "위를 봄", about: "불꽃을 올려다봅니다.", on: true },
                                      { id: "front", label: "앞을 봄", about: "정면을 노려봅니다.", on: false }] } }),
    ITEM("fire", "graphic", "로켓 불꽃", { parts: ["graphic:rocketfire"], graphic: "rocketfire",
                                         source: { motion: null, text: "기존 모션에 없는 그림이라 새로 그립니다" } }),
    ITEM("anger_mark", "mark", "빠직 기호", { base: true, parts: ["mark:anger"], source: { motion: null, text: "베이스(화남) 그대로입니다." } }),
    ITEM("offer", "mark", "느낌표", { offer_mark: "exclaim", summary: "폭발 순간 느낌표를 더하면 놀라는 느낌이 납니다." }),
  ],
  graphics: [{ name: "rocketfire", what: "머리 위로 솟구치는 불꽃", kind: "effect", anchor: "top", at: [0, 0], box: [-3, -9, 3, 0.5],
               size: "mark", move: "rise", count: 3, stages: [1, 3], picked: 0,
               candidates: [{ label: "세 갈래", about: "가운데가 높은 세 갈래 불꽃", pieces: [FLAME(-2), FLAME(0), FLAME(2)] },
                            { label: "한 줄기", about: "곧게 뻗는 한 줄기", pieces: [FLAME(0)] },
                            { label: "두 갈래", about: "양쪽으로 갈라지는 불꽃", pieces: [FLAME(-1.5), FLAME(1.5, "#FFC928")] }] }],
  asks: [{ asked: "몸 주변에 큰 불꽃이 일렁임", why: "그림 하나가 몸 전체를 감쌀 만큼 크게 그려지지 않습니다.",
           ways: [{ id: "two_sides", label: "몸 양옆에 불꽃 두 개", about: "왼쪽·오른쪽에 불꽃을 하나씩 그립니다.", adds: true },
                  { id: "head_ring", label: "머리 둘레의 불꽃", about: "머리 둘레로 줄여 일렁이게 합니다.", adds: false },
                  { id: "skip", label: "빼고 만들기", about: "이 요청은 빼고 나머지를 만듭니다", adds: false }],
           picked: null }] });
// the plan job's result: the plan, what the server said of the fire before the make, and its candidates' pictures (the
// second not a picture of the server's: never shown)
const PLAN_RESULT = () => ({ plan: PLAN(), fixes: ["항목 <b>몸</b>: 고칠 범위에 없는 부위를 뺌"], usage: { inputTokens: 1, outputTokens: 1 },
  mode: "fake", face: FACE, fresh: ["rocketfire"],
  checks: { rocketfire: ["「머리 위로 솟구치는 불꽃」의 영역이 화면 밖으로 넘칩니다"] },
  candidates: { rocketfire: ["data:image/svg+xml;base64,PHN2Zy8+", "javascript:alert(1)", "data:image/svg+xml;base64,PHN2ZyAvPg=="] } });
// a draft kept before plans: its brief (the rows and steps form), read no more
const OLD_BRIEF = () => ({
  parts: ["mouth", "graphic:note", "graphic:flame"], frames: 60, action: "화난 입으로 웃고 불꽃이 솟는다", feeling: null,
  rows: { mouth: ["smile"] },
  graphics: [
    { name: "note", what: "음표", kind: "mark", anchor: "spot", at: [0, 0], box: [0, 0, 0, 0], size: "mark", move: "rise",
      count: 1, from: 20, to: 60 },
    { name: "flame", what: "솟는 불꽃", kind: "effect", anchor: "top", at: [0, 0], box: [-1, -3, 1, 0], size: "mark",
      move: "rise", count: 2, from: 20, to: 60 }],
  steps: [{ name: "준비", from: 0, to: 20, ease: "smooth", does: { mouth: "웃음 들어옴" } },
          { name: "불꽃", from: 20, to: 60, ease: "snap", does: { "graphic:flame": "솟음", "graphic:note": "보임" } }],
  repeat: null, extra: "", impossible: [], note: "화난 입에 음표와 불꽃" });
// the parts of that face at rest, each its pieces (api/motion-create/face; the mouth first, not in FIXED's order: two
// eyes, two cheeks with a piece of no area and one not four numbers among them), and of another avatar
const PARTS = { mouth: [[320, 240, 380, 270]], eyes: [[300, 180, 345, 220], [355, 180, 400, 220]],
                head: [[200, 100, 500, 400]], brows: "x",
                cheeks: [[1, 1, 1, 1], "y", [180, 290, 230, 335], [260, 290, 310, 335]] };
const PARTS2 = { eyes: [[10, 10, 50, 30]], brows: [[310, 175, 350, 195]], head: [[200, 100, 500, 400]] };
// the marks that can be brought in (api/motion-create/face's marks, in motion_brief.IMPORTABLE's order): 빠직 as the
// reference record has it (a stroke of 0.3 r around [-1.1, -0.8]-[1.1, 1.4]), the others a dot each
const ANGER = [{ type: "path", d: "M-0.24 -0.80C-0.33 -0.03 -0.33 -0.03 -1.10 0.06M0.24 -0.80C0.33 -0.03 0.33 -0.03 1.10 0.06" +
                 "M-0.24 1.40C-0.33 0.63 -0.33 0.63 -1.10 0.54M0.24 1.40C0.33 0.63 0.33 0.63 1.10 0.54", stroke: "#F2463A", width: 0.3 }];
const MARKS = Object.fromEntries([["anger", "빠직", "anger"], ["exclaim", "!", "exclaim"], ["question", "?", "question"],
  ["sorry_drop", "큰 땀방울", "sorrydrop"], ["thought", "말풍선 …", "thought"], ["bulb", "전구", "bulb"],
  ["twinkle_a", "반짝반짝", "twinkle"], ["swirl", "소용돌이", "swirl"], ["zzz", "zZ", "zzz"], ["star_a", "도는 별", "star"]]
  .map(([mark, label, name]) => [mark, { label, name, anchor: mark === "star_a" ? "top" : "spot",
    shapes: mark === "anger" ? ANGER : [{ type: "circle", cx: 0, cy: 0, r: 0.5, fill: "#FFC928", opacity: 1 }],
    // (its part: the clip that plays it, motion_plan.MARK_PARTS)
    part: `mark:${{ twinkle_a: "twinkle", star_a: "stars" }[mark] || mark}` }]));
// 악세사리 · 바디템: an item's plan as the server gives it (item_plan.clean_plan's form): its saved motion (two wings of
// one element, the code's flap each), and the AI's (the left wing given a choice of its own strong tilt, picked; an ask)
const ITEM_MOVE = (move, more = {}) => ({ move, strength: "normal", repeat: "loop", from: 0, to: 20, count: 1, pivot: "bottom",
                                          reverse: false, ...more });
const ITEM_NOW = (said) => ({ id: "now", label: "지금 그대로", about: "저장된 움직임을 그대로 둡니다", on: true, move: ITEM_MOVE("keep"), said });
const ITEM_PART = (id, title, more = {}) => ({ id, title, summary: `지금의 「날개 파닥임」 움직임 그대로입니다`, details: [],
  source: { kind: "", text: "새 움직임입니다" }, elements: [1], side: "", base: false, key: false,
  options: [ITEM_NOW("지금의 「날개 파닥임」 움직임 그대로입니다")], removed: false, comment: "", revised: false, ...more });
const ITEM_SAVED = () => ({ read: "", asks: [], items: [
  ITEM_PART("p1", "왼쪽 날개", { side: "L", base: true, source: { kind: "flap_L", text: "지금 이 아이템이 쓰는 「날개 파닥임」 움직임입니다" } }),
  ITEM_PART("p2", "오른쪽 날개", { side: "R", base: true, source: { kind: "flap_R", text: "지금 이 아이템이 쓰는 「날개 파닥임」 움직임입니다" } })] });
const ITEM_AI = () => {
  const plan = ITEM_SAVED();
  plan.read = "왼쪽 날개만 크게 움직이는 모션으로 읽었습니다";
  Object.assign(plan.items[0], { key: true, summary: "1초마다 왼쪽 날개가 크게 들렸다 내려옵니다 (0~1초)",
    options: [{ ...ITEM_NOW("지금의 「날개 파닥임」 움직임 그대로입니다"), on: false },
              { id: "big", label: "크게 까딱", about: "날개 끝이 크게 들립니다", on: true,
                move: ITEM_MOVE("tilt", { strength: "strong", to: 30, pivot: "right" }),
                said: "1초마다 오른쪽 끝을 기준으로 크게 까딱입니다 (0~1초)" }] });
  plan.asks = [{ asked: "꼬리 살랑", why: "그림에 꼬리가 없습니다", picked: null,
                 ways: [{ id: "body", label: "몸통 흔들기", about: "날개 전체를 살짝 흔듭니다", adds: false },
                        { id: "skip", label: "빼고 만들기", about: "이 요청은 빼고 나머지를 만듭니다", adds: false }] }];
  return plan;
};
const ITEM_INFO = () => ({ item: "backitem004", slot: "bditem", rules: { flap_L: { ids: ["Union"], side: "L" },
  flap_R: { ids: ["Union"], side: "R" } }, layers: [], mid: 272.5, plan: ITEM_SAVED(),
  elements: [{ n: 1, id: "Union", layer: "back_bditem", box: [100, 100, 440, 300], across: true },
             { n: 2, id: "Star", layer: "back_bditem", box: [200, 150, 250, 200], across: false }], box: [30, 30, 510, 370] });
let itemPlanAnswer = null;  // (what an item plan job's result plan is: ITEM_AI() when none)
let itemPreviewFails = false;  // (api/item-motion/preview refuses: a clash, 400)
let itemPreviewGate = null;  // (a promise api/item-motion/preview's answer waits for: the preview being made)
let hairInfoFails = 0;  // (api/item-motion/item fails this many times more for a hair: the server not answering)
const itemInfoOverride = {};  // (api/item-motion/item's answer for these items in place of ITEM_INFO's)
const ITEM_SLOT_ITEMS = { headwear: ["headwear029"], headitem: ["headitem001"], faceitem: ["faceitem001"], bddeco: ["item023"],
                          bditem: ["backitem004"], hair: ["hair017", "hair005"] };
// a hair as api/item-motion/item tells it (hair_motion, hair_plan): hair017 bends in front and behind, hair005 is too short
const HAIR_PART = (part, n) => ({ id: `${part}_follow`, title: `${part === "front" ? "앞머리" : "뒷머리"} · 따라 출렁`,
  summary: "고개와 몸을 따라 끝이 출렁입니다", details: [], source: { kind: `${part}_follow`, text: "모든 헤어가 기본으로 하는 움직임입니다" },
  part, kind: "follow", elements: [n], side: "", base: true, key: false,
  options: [{ id: "now", label: "지금 그대로", about: "저장된 움직임을 그대로 둡니다", on: true, move: { strength: "normal" },
              said: "고개와 몸을 따라 끝이 출렁입니다" }], removed: false, comment: "", revised: false });
const HAIR_DEFAULT = { front: { follow: "normal", wind: null }, back: { follow: "normal", wind: null } };
const HAIR_INFO = (id) => ({ item: id, slot: "hair", settings: HAIR_DEFAULT, saved: false, mid: 272.5, layers: [],
  box: [80, 60, 470, 560],
  motions: [{ name: "tease", label: "놀리기" }, { name: "hop", label: "폴짝" }], motion: "tease",
  ...(id === "hair005" ? { places: {}, elements: [], plan: { read: "", items: [], asks: [] } } : {
    places: { front: [1], back: [2] },
    elements: [{ n: 1, id: "Vector", layer: "front_hair", box: [140, 120, 400, 310], across: true },
               { n: 2, id: "Vector_2", layer: "back_hair", box: [120, 250, 420, 506], across: true }],
    plan: { read: "", items: [HAIR_PART("front", 1), HAIR_PART("back", 2)], asks: [] } }) });
const sandbox = {
  console, Promise, Map, Set, JSON, Number, String, Math, Object, Array, Error, RegExp,
  performance: { now: () => Date.now() },
  setTimeout: (fn) => setImmediate(fn),  // (the poll's waits, at once)
  clearTimeout: () => {},  // (a wait put off: each one runs, as setTimeout's do here)
  $: element,
  toast: (t) => seen.toasts.push(t),
  askText: (title, value, opts) => { seen.asks.push({ title, value, opts: opts ?? null }); return Promise.resolve(answers.length ? answers.shift() : null); },
  noteSaved: (text, path) => seen.notes.push({ text, path }),  // (내보내기's notice: avatar.js's, seen in Chrome)
  // (what items.js uses of the other scripts: the slots' items, the list's buttons, the save's generate job)
  slots: Object.fromEntries(Object.entries(ITEM_SLOT_ITEMS).map(([k, ids]) => [k, { items: ids.map((id) => ({ id })) }])),
  THUMBS: {}, accessoryMotionText: () => "",
  button: (text, pressed, onclick) => ({ text, pressed, onclick }),
  slotLabel: (k) => ({ headwear: "헤드웨어", headitem: "헤드템", faceitem: "페이스템", bddeco: "아이템", bditem: "백아이템", hair: "헤어" }[k] || k),
  renderProgress() {}, pollJob: () => Promise.resolve(), openSettings() {},
  askYes: (title, text, opts) => { seen.yeses.push({ title, text, opts: opts ?? null }); return Promise.resolve(yesAnswer); },
  reportTiming() {},
  loadAiSettings: () => Promise.resolve(null),
  Option: function (text, value) { this.text = text; this.value = value; },
  // (a copy of avatar.js's esc, not the page's own: the studio's scripts are not loaded here)
  esc: (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
  jobLine: (job) => job.message || "",
  refreshManifest: () => Promise.resolve(),
  confirm: () => { seen.confirms += 1; return confirmAnswer; },  // (nothing in the maker asks for a yes: counted)
  motionLabel: (n) => n, motionKind: () => "동작",
  selectedItemId: () => "faceexpression001-01",
  FACE_PREFIXES: ["faceexpression001-"],
  effectiveSelection: (s) => s,
  // (a still drawn: what of, the parts it keeps and the area it is cut to)
  drawAvatar: (frame, sel, opts = {}) => {
    seen.stills += 1;
    seen.stillDraws = [...(seen.stillDraws || []), { sel, box: opts.box || null, only: opts.only || null }];
  },
  frameBusy: (on) => { element("frame-busy").hidden = !on; },  // (avatar.js's: the ring over the preview)
  playerLength() {},
  destroyAvatar() {}, resolveAvatar: () => ({}),
  // (paused when it is not to play by itself, as lottie-web's own is)
  lottie: { loadAnimation: (o) => { seen.played += 1; seen.autoplay = [...(seen.autoplay || []), o.autoplay];
                                    return { setSpeed() {}, addEventListener() {}, currentFrame: 0, isPaused: !o.autoplay }; } },
  document: { createElement: () => element("new"), body: element("body"), querySelectorAll: () => [] },
  // (reads a file as a data URL of three bytes, at once)
  FileReader: function () {
    this.readAsDataURL = (file) => { this.result = `data:${file.type};base64,QUJD`; setImmediate(() => this.onload()); };
  },
};
sandbox.fetchJson = async (url, opts) => {
  if (url === "api/motion-drafts") {  // (an Error put in historyAnswer is thrown, as fetchJson throws a refusal)
    seen.lists = (seen.lists || 0) + 1;
    if (historyAnswer instanceof Error) throw historyAnswer;
    return historyAnswer;
  }
  if (url === "api/item-drafts") {
    seen.itemLists = (seen.itemLists || 0) + 1;
    if (itemHistoryAnswer instanceof Error) throw itemHistoryAnswer;
    return itemHistoryAnswer;
  }
  if (url.startsWith("api/item-drafts/")) {
    const id = url.slice("api/item-drafts/".length);
    seen.itemOpened = [...(seen.itemOpened || []), id];
    if (historyGone.has(id)) throw Object.assign(new Error("버전을 찾지 못했습니다 (최근 50개만 남습니다)"), { status: 404 });
    const plan = ITEM_AI();
    plan.read = `버전 ${id}의 연출안`;
    return { id, item: "backitem004", slot: "bditem", created: HISTORY_T, request: `요청 ${id}`, plan, from: null,
             kind: id === "k3" ? "save" : "plan" };
  }
  if (url.startsWith("api/motion-drafts/")) {
    const id = url.slice("api/motion-drafts/".length);
    seen.opened = [...(seen.opened || []), id];
    if (historyGone.has(id)) throw Object.assign(new Error("시안을 찾지 못했습니다 (최근 50개만 남습니다)"), { status: 404 });
    return HISTORY_RESULT(id);
  }
  if (url === "api/item-motion/item") {
    const asked = JSON.parse(opts.body);
    seen.itemInfos = [...(seen.itemInfos || []), asked];
    if (itemInfoOverride[asked.item]) return itemInfoOverride[asked.item];
    if (asked.item.startsWith("hair") && hairInfoFails > 0) {
      hairInfoFails--;
      throw Object.assign(new Error("서버가 응답하지 않습니다"), { status: 500 });
    }
    return asked.item.startsWith("hair") ? HAIR_INFO(asked.item) : ITEM_INFO();
  }
  if (url === "api/item-motion/plan") {
    seen.itemPlans = [...(seen.itemPlans || []), JSON.parse(opts.body)];
    return { id: "jip", state: "queued", action: "itemplan" };
  }
  if (url === "api/jobs/jip") {
    const asked = seen.itemPlans[seen.itemPlans.length - 1];
    return { id: "jip", state: "done", message: "연출안 완료", result: { item: asked.item, plan: itemPlanAnswer ? itemPlanAnswer() : ITEM_AI(),
      fixes: ["항목 <b>꼬리</b>: 뺌"], usage: { inputTokens: 1, outputTokens: 1, costUsd: 0.012 }, mode: "fake", request: asked.request,
      draftId: `i${seen.itemPlans.length}` } };
  }
  if (url === "api/item-motion/preview") {
    const body = JSON.parse(opts.body);
    seen.itemPreviews = [...(seen.itemPreviews || []), body];
    if (itemPreviewGate) await itemPreviewGate;
    if (itemPreviewFails) throw Object.assign(new Error("두 부분이 같은 곳을 움직입니다"), { status: 400 });
    return { lottie: { op: 60, fr: 30, w: body.alone ? 533 : 545, h: body.alone ? 260 : 763 }, frames: 60, missing: [], made: [],
             fixes: [], box: body.alone ? [7, 281, 540, 541] : [0, 0, 545, 763] };
  }
  if (url === "api/item-motion/save") {
    seen.itemSaves = [...(seen.itemSaves || []), JSON.parse(opts.body)];
    return { item: "backitem004", rules: {}, fixes: [], job: { id: "jg", state: "queued" }, draftId: `s${seen.itemSaves.length}` };
  }
  if (url === "api/motion-create") {
    seen.posts.push(JSON.parse(opts.body));
    if (scenario === "continue-race") await gate;
    if (scenario === "continue-fail") throw Object.assign(new Error("다른 만들기가 돌고 있습니다"), { status: 409 });
    return { id: "j9", state: "queued" };
  }
  if (url === "api/motion-plan") {
    if (planRefused) throw Object.assign(new Error("다른 만들기가 돌고 있습니다"), { status: 409 });
    seen.posts.push(JSON.parse(opts.body));
    seen.plans.push(JSON.parse(opts.body));
    return { id: "jp", state: "queued" };
  }
  if (url === "api/jobs/jp") return { id: "jp", state: "done", message: "연출안 완료", result: planAnswer ? planAnswer() : PLAN_RESULT() };
  if (url === "api/motion-create/face") {
    const sel = JSON.parse(opts.body).selection;
    seen.faces.push(sel);
    if (sel.faceexpression === "faceexpression003-01") throw Object.assign(new Error("얼굴을 읽지 못했습니다"), { status: 400 });
    if (sel.faceexpression === "faceexpression002-01" && scenario === "area-scope") await faceGate;  // (being asked)
    return { face: FACE, parts: sel.faceexpression === "faceexpression002-01" ? PARTS2 : PARTS,
             ...(scenario.startsWith("mark") || ["edit-motion", "open-new", "plan-acts", "history-open"].includes(scenario) ? { marks: MARKS } : {}) };
  }
  if (url === "api/motion-create/base-marks") {  // (angry plays 빠직; the others none)
    seen.baseMarks = [...(seen.baseMarks || []), JSON.parse(opts.body)];
    return { marks: JSON.parse(opts.body).base === "angry" ? ["anger"] : [] };
  }
  if (url === "api/motion-create/import") {
    seen.imports.push(JSON.parse(opts.body));
    if (importAnswer instanceof Error) throw importAnswer;
    return importAnswer;
  }
  if (url === "api/export/lottie") {
    seen.exports.push(JSON.parse(opts.body));
    if (exportGate) await exportGate;
    if (exportFails) throw Object.assign(new Error("디스크가 가득 찼습니다"), { status: 500 });
    return { path: "output/2026-11-12_01/draft_v1.json", folder: "output/2026-11-12_01", folderName: "2026-11-12_01", bytes: 1234 };
  }
  if (url === "api/motion-create/export-gif") {
    seen.gifs.push(JSON.parse(opts.body));
    if (exportGate) await exportGate;
    if (exportFails) throw Object.assign(new Error("Lottie를 그리지 못했습니다"), { status: 400 });
    return { path: "output/2026-11-12_02/draft_v1.gif", folder: "output/2026-11-12_02", folderName: "2026-11-12_02", bytes: 5678, frames: 30 };
  }
  if (url === "api/user-motions") {
    const body = JSON.parse(opts.body);
    seen.saves.push(body);
    if (body.name === "u_fire") throw Object.assign(new Error("u_fire: 이미 있는 이름입니다"), { status: 400 });
    return { name: body.name, label: body.label, kind: body.kind };
  }
  if (url === "api/motion-create/revert") {
    seen.reverts.push(JSON.parse(opts.body));
    return { draftId: "d2", edit: {}, fixes: [], warnings: [], usage: { inputTokens: 0, outputTokens: 0 }, note: "",
             mode: "fake", base: "angry", from: "d1", graphics: [], brief: null, scope: ["mouth"], outside: [],
             compare: { draft: "d1" }, revertOf: "eyes" };
  }
  if (url.startsWith("api/jobs/")) {
    seen.polls += 1;
    if (scenario === "poll-give-up" || (scenario === "poll-retry" && seen.polls <= 2)) throw new Error("network down");
    if (jobFails) return { id: "j1", state: "failed", message: "AI가 답하지 못했습니다" };
    const result = { draftId: "d3", fixes: [], warnings: [] };
    if (scenario === "continue") Object.assign(result, { base: "angry", style: "new", from: "d1", graphics: [] });
    return { id: "j1", state: "done", message: "시안 완료", result };
  }
  if (url === "api/motion-create/preview" && scenario === "export-draft") {
    seen.previews += 1;
    return { lottie: { op: 30, fr: 30, layers: [{ nm: "face" }] }, frames: 30, missing: [], made: [] };
  }
  if (url === "api/motion-create/preview" &&
      (scenario.startsWith("area-") || ["mark", "edit-motion", "open-new", "continue-play", "history-open"].includes(scenario))) {
    seen.previews = [...(seen.previews || []), JSON.parse(opts.body)];
    return { lottie: { op: 30, fr: 30 }, frames: 30, missing: [], made: [] };
  }
  if (url === "api/motion-create/preview") throw Object.assign(new Error("조각을 만들지 못했습니다"), { status: 500 });
  throw new Error("unexpected " + url);
};
Object.assign(sandbox, { FACE, PLAN, PLAN_RESULT, OLD_BRIEF, FLAME, ITEM_AI, ITEM_SAVED });  // (the fixtures, for the scenarios' code run in it)
vm.createContext(sandbox);
// (the studio's own top level: what create.js reads of the other scripts)
vm.runInContext('var mode = "motion", selection = {}, SERVER = true, manifest = {motions: {}}, rigPaused = false, aiSettings = null, rigJob = null;', sandbox);
for (const name of ["create.js", "plan.js", "brief.js", "history.js", "items.js", "itemedit.js"]) {  // (in the page's order: each uses what those before declare)
  vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "catalog", "studio", name), "utf8"), sandbox, { filename: name });
}
const settle = async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r)); };
const partChips = () => element("create-scope").innerHTML.includes("data-part=");
// 고칠 범위 with only these parts ticked, as the designer gets there: 전체 선택 to clear them all (pressed twice when some
// were not ticked: all, then none), then each part ticked
const only = (...parts) => vm.runInContext(`(() => {
  if (!SCOPE_PARTS.every((p) => createScopeParts.has(p))) scopeAct({scope: "all"});
  scopeAct({scope: "all"});
  ${parts.map((p) => `scopeAct({part: "${p}"});`).join(" ")}
})()`, sandbox);
const makeButtons = () => [element("btn-create-plan").disabled, element("btn-create-make").disabled];
// the card opened on a plan job's result (`edit` changes the result first: `r`), as a poll opens it
const openCard = (edit = "", asked = '{request: "불꽃", base: "angry", style: "reuse", continuing: null, mark: "", scope: {mode: "all", parts: []}}') =>
  vm.runInContext(`(() => { var r = PLAN_RESULT(); ${edit} openPlan(r, ${asked}); })()`, sandbox);
const act = (d, el = null) => vm.runInContext("planAct", sandbox)(d, el);
const card = () => element("create-plan").innerHTML;
// whether an item of the card is shown open (not folded)
const plan_item_open = (id) => !vm.runInContext(`createPlan.folded.has(${JSON.stringify(id)})`, sandbox) &&
  new RegExp(`<div class="plan-item(?![^"]*folded)[^"]*" data-item="${id}"`).test(card());
// the item editor opened as the designer does (the slot, the item picked in the list, 생성 / 수정): setMode stood in for
const openEditor = async (slot = "bddeco", item = "backitem004") => {
  sandbox.setMode = (m) => vm.runInContext(`mode = ${JSON.stringify(m)}`, sandbox);
  vm.runInContext(`mode = "itemmoves"; itemsSlot = "${slot}"; openItems(); pickListItem("${item}")`, sandbox);
  element("btn-items-edit").onclick();
  await settle();
};
const idle = async () => { while (vm.runInContext("createJob", sandbox)) await new Promise((r) => setImmediate(r)); };

(async () => {
  const out = {};
  if (scenario === "poll-retry" || scenario === "poll-give-up") {
    await vm.runInContext('pollCreate("j1", {request: "배고파", base: null, images: 0})', sandbox);
    Object.assign(out, vm.runInContext("({drafts: createDrafts.length, failure: createFailure, job: createJob})", sandbox));
  } else if (scenario === "preview-fail") {
    vm.runInContext('mode = "create"; createDrafts.push({v: 1, draftId: "d1", request: "x"}, {v: 2, draftId: "d2", ' +
                    'request: "y"}); createShown = 2;', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    out.status = element("create-status").textContent;
  } else if (scenario === "body") {
    out.bodies = vm.runInContext(`[
      createBody({request: "더 천천히", style: "new", continuing: {draftId: "abc", base: "angry"}}),
      createBody({request: "불꽃", style: "new", base: "sad", continuing: null}),
      createBody({request: "불꽃", style: "reuse", base: "", images: [{mediaType: "image/png", data: "AAA", name: "a.png", url: "data:x"},
                                                                     {mediaType: "image/jpeg", data: "BBB", name: "b.jpg", url: "data:y"}]}),
      createBody({request: "불꽃", base: null}),
      createBody({request: "처음부터", style: "reuse", continuing: {draftId: "abc", base: null}}),
    ]`, sandbox);
  } else if (scenario === "images") {
    const file = (name, type, size = 10) => ({ name, type, size });
    await vm.runInContext("addCreateImages", sandbox)([
      file("a.png", "image/png"), file("b.bmp", "image/bmp"), file("c.png", "image/png", 5 * 1024 * 1024 + 1),
      file("d.webp", "image/webp"), file("e.gif", "image/gif"), file("f.jpg", "image/jpeg")]);
    out.names = vm.runInContext("createImages.map((im) => im.name)", sandbox);
    out.first = vm.runInContext("({mediaType: createImages[0].mediaType, data: createImages[0].data})", sandbox);
    out.toasts = seen.toasts;
    const shown = () => ({ text: element("btn-create-image").textContent, disabled: element("btn-create-image").disabled,
                           drop: element("create-drop-text").textContent });
    out.button = shown();
    vm.runInContext("createImages.splice(1, 1); renderCreateImage()", sandbox);
    out.after = shown();
  } else if (scenario === "images-after-make") {
    const img = (name) => ({ mediaType: "image/png", data: "AAA", name, url: "data:x" });
    const names = () => vm.runInContext("createImages.map((im) => im.name)", sandbox);
    vm.runInContext('mode = "create"', sandbox);
    element("create-request").value = "불꽃";
    // a make that fails: its images stay, to try again
    vm.runInContext("createImages", sandbox).push(img("a.png"), img("b.png"));
    jobFails = true;
    await vm.runInContext("makeMotion()", sandbox);
    await idle();
    out.failed = names();
    // a make that gives its draft: the images it was sent with are taken off; one attached while it was made stays
    jobFails = false;
    await vm.runInContext("makeMotion()", sandbox);
    vm.runInContext("createImages", sandbox).push(img("c.png"));
    await idle();
    out.sent = seen.posts.at(-1).images.length;
    out.done = { names: names(), button: element("btn-create-image").textContent, drafts: vm.runInContext("createDrafts.length", sandbox) };
  } else if (scenario === "graphic") {
    out.html = vm.runInContext('graphicHtml({name: "flame", anchor: "top", svg: "<svg/>"})', sandbox);
    out.evil = vm.runInContext(`graphicHtml({name: '"><img src=x onerror=1>', anchor: '"><b>', svg: '<svg onload="x"/>'})`, sandbox);
    out.anchors = vm.runInContext('["spot", "forehead", "top", "cheek_L", "cheek_R"].map((a) => graphicHtml({name: "n", anchor: a, svg: "<svg/>"}))', sandbox);
  } else if (scenario === "history") {
    vm.runInContext(`createDrafts.push(
      {v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse", from: null, graphics: []},
      {v: 2, draftId: "d2", request: "더 천천히", base: "angry", style: "new", from: "d1", graphics: []},
      {v: 3, draftId: "d3", request: "옛 시안", base: null}); createShown = 2;`, sandbox);
    vm.runInContext("renderCreateHistory()", sandbox);
    out.html = element("create-history").innerHTML;
  } else if (scenario === "continue" || scenario === "continue-fail") {
    const state = () => ({ chip: { hidden: element("create-continue").hidden, text: element("create-continue-text").textContent },
                           base: { value: element("create-base").value, disabled: element("create-base").disabled } });
    vm.runInContext(`createDrafts.push(
      {v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse", from: null, graphics: []},
      {v: 2, draftId: "d2", request: "처음부터 만든 것", base: null, style: "reuse", from: null, graphics: []}); createShown = 2;`, sandbox);
    selectLike(element("create-base"), ["", "sad", "angry"]).value = "sad";
    vm.runInContext("renderCreateContinuing()", sandbox);
    out.start = state();
    vm.runInContext("continueDraft(1)", sandbox);
    out.continuing = state();
    element("create-request").value = "더 천천히";
    element("create-style").value = "new";
    await vm.runInContext("makeMotion()", sandbox);
    out.afterSend = state();
    while (vm.runInContext("createJob", sandbox)) await new Promise((r) => setImmediate(r));
    out.afterJob = state();
    out.drafts = vm.runInContext("createDrafts.map((d) => ({v: d.v, style: d.style, from: d.from, base: d.base}))", sandbox);
    // ✕, and a draft made from nothing (its base is none)
    vm.runInContext("continueDraft(2)", sandbox);
    out.scratch = state();
    vm.runInContext("clearContinuing()", sandbox);
    out.cancelled = state();
    // v1로 되돌리기 puts the boxes back, so it ends a continuing too
    vm.runInContext("continueDraft(1)", sandbox);
    element("btn-create-v1").onclick();
    out.backToV1 = state();
  } else if (scenario === "continue-switch") {
    const base = selectLike(element("create-base"), ["", "sad", "angry"]);
    const state = () => ({ chip: element("create-continue-text").textContent, hidden: element("create-continue").hidden,
                           base: base.value, disabled: base.disabled, options: base.options() });
    vm.runInContext(`createDrafts.push(
      {v: 1, draftId: "d1", request: "a", base: "angry", graphics: []}, {v: 2, draftId: "d2", request: "b", base: null, graphics: []},
      {v: 3, draftId: "d3", request: "c", base: "vanished", graphics: []});`, sandbox);
    base.value = "sad";
    out.steps = [];
    for (const v of [1, 2, 3, 1]) { vm.runInContext(`continueDraft(${v})`, sandbox); out.steps.push(state()); }
    vm.runInContext("clearContinuing()", sandbox);
    out.cleared = state();
    vm.runInContext("continueDraft(3)", sandbox);  // (the gone base's draft, then v1 again from the page's own 되돌리기)
    element("btn-create-v1").onclick();
    out.backToV1 = state();
  } else if (scenario === "continue-race") {
    const base = selectLike(element("create-base"), ["", "sad", "angry"]);
    const state = () => ({ chip: element("create-continue-text").textContent, hidden: element("create-continue").hidden,
                           base: base.value, disabled: base.disabled });
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "a", base: "angry", graphics: []},
                                       {v: 2, draftId: "d2", request: "b", base: null, graphics: []});`, sandbox);
    base.value = "sad";
    vm.runInContext("continueDraft(1)", sandbox);
    element("create-request").value = "더 천천히";
    const made = vm.runInContext("makeMotion()", sandbox);  // (the POST is held at the gate: in flight)
    vm.runInContext("continueDraft(2)", sandbox);
    out.inFlight = state();
    release();
    await made;
    out.afterSend = state();
    while (vm.runInContext("createJob", sandbox)) await new Promise((r) => setImmediate(r));
    out.afterJob = state();
    vm.runInContext("clearContinuing()", sandbox);
    out.cleared = state();
  } else if (scenario === "graphics-panel") {
    vm.runInContext(`mode = "create"; createDrafts.push(
      {v: 1, draftId: "d1", request: "x", graphics: [{name: "flame", anchor: "top", svg: "<svg/>"}, {name: "<b>tear</b>", anchor: "cheek_L", svg: "<svg/>"}]},
      {v: 2, draftId: "d2", request: "y", graphics: []},
      {v: 3, draftId: "d3", request: "z"});`, sandbox);
    const panel = () => ({ hidden: element("create-graphics").hidden, html: element("create-graphic-list").innerHTML });
    const show = async (v) => { vm.runInContext(`createShown = ${v}`, sandbox); await vm.runInContext("showCreateDraft()", sandbox); return panel(); };
    out.two = await show(1);
    out.none = await show(2);
    out.old = await show(3);  // (a draft kept before graphics: no key)
    await show(1);
    out.empty = await show(0);
  } else if (scenario === "v1-gone") {
    const base = selectLike(element("create-base"), ["", "sad", "angry"]);
    const state = () => ({ base: base.value, disabled: base.disabled, options: base.options(),
                           request: element("create-request").value });
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "a", base: "vanished", graphics: []},
                                       {v: 2, draftId: "d2", request: "b", base: "angry", graphics: []}); createShown = 2;`, sandbox);
    base.value = "sad";
    element("btn-create-v1").onclick();
    out.backToV1 = state();
    vm.runInContext("continueDraft(2)", sandbox);
    out.continuing = state();
    element("btn-create-v1").onclick();  // (again, the option made anew, not twice)
    out.again = state();
  } else if (scenario === "scope") {
    const base = selectLike(element("create-base"), ["", "angry"]);
    const html = () => element("create-scope").innerHTML, scope = () => vm.runInContext("createScope()", sandbox);
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    vm.runInContext("renderCreateScope()", sandbox);
    out.start = { scope: scope(), html: html(), buttons: makeButtons() };  // (all ticked at first: the whole motion)
    only("mouth");
    out.none = scope();  // (no base: the parts ticked all the same)
    out.hidden = [element("create-scope").hidden];
    out.noBase = html();
    base.value = "angry";
    vm.runInContext('scopeAct({part: "graphic"}); scopeAct({part: "eyes"}); scopeAct({part: "eyes"})', sandbox);
    out.hidden.push(element("create-scope").hidden);
    out.chips = html();
    out.parts = scope();
    out.planBody = vm.runInContext('planBody({request: "x", style: "reuse", base: "angry", scope: createScope()})', sandbox);
    out.makeBody = vm.runInContext('createBody({request: "x", style: "reuse", base: "angry", scope: createScope()})', sandbox);
    // 전체 선택: every part ticked (the whole motion, no scope sent); again: none, and no make can start
    vm.runInContext('scopeAct({scope: "all"})', sandbox);
    out.allBody = vm.runInContext('createBody({request: "x", style: "reuse", base: "angry", scope: createScope()})', sandbox);
    out.allHtml = html();
    vm.runInContext('scopeAct({scope: "all"})', sandbox);
    out.empty = { scope: scope(), empty: vm.runInContext("createScopeEmpty()", sandbox), html: html(), buttons: makeButtons() };
    element("create-request").value = "x";
    out.emptyMade = [await vm.runInContext("makeMotion()", sandbox), await vm.runInContext("askPlan()", sandbox)];
    out.emptyPosts = seen.posts.length;
    out.toasts = seen.toasts.slice();
    vm.runInContext('scopeAct({part: "head"})', sandbox);
    out.one = { scope: scope(), buttons: makeButtons(), html: html() };
    // the list opened and closed by its button
    vm.runInContext('scopeAct({open: "1"})', sandbox);
    out.open = html();
    vm.runInContext('scopeAct({open: "1"})', sandbox);
    out.closed = html();
  } else if (scenario === "scope-boxes") {
    // the boxes of the parts in the scope over the preview (no card, no draft): all of them with all ticked, those ticked
    // (and those 「사용자 설정」's box covers) else; 박스 표시 off hides them and 「사용자 설정」's box, which cannot be drawn then
    const overlay = () => ({ hidden: element("brief-overlay").hidden, html: element("brief-overlay").innerHTML });
    const names = () => [...element("brief-overlay").innerHTML.matchAll(/<text class="scope-name"[^>]*>([^<]+)</g)].map((m) => m[1]);
    const rects = () => (element("brief-overlay").innerHTML.match(/class="scope-rect"/g) || []).length;
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    const rect = () => /<rect class="scope-rect" x="([-\d.]+)" y="([-\d.]+)" width="([-\d.]+)" height="([-\d.]+)"/
      .exec(element("brief-overlay").innerHTML)?.slice(1).map(Number) ?? null;
    out.all = { names: names(), rects: rects(), view: overlay().hidden, rect: rect() };
    only("mouth", "cheeks");
    out.some = { names: names(), rects: rects() };
    only("head", "eyes");
    out.big = [...element("brief-overlay").innerHTML.matchAll(/<rect class="scope-(rect|tag)"[^>]*?(data-big="1")?\/>/g)]
      .map((m) => `${m[1]}${m[2] ? ":big" : ""}`);
    only("mark");
    out.mark = { names: names(), rect: rect(),
                 tag: /<rect class="scope-tag" x="([-\d.]+)" y="([-\d.]+)" width="([-\d.]+)" height="([-\d.]+)"/
      .exec(element("brief-overlay").innerHTML)?.slice(1).map(Number) ?? null };
    only();
    out.none = overlay();
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    await settle();
    const pointer = (what, p, hit) => vm.runInContext("areaPointer", sandbox)(what, p, hit);
    pointer("down", [300, 170], null); pointer("move", [360, 230], null); pointer("up", [360, 230], null);
    out.boxed = { names: names(), area: vm.runInContext("createArea()", sandbox), buttons: makeButtons(),
                  scope: vm.runInContext("createScope()", sandbox), html: overlay().html };
    element("btn-create-boxes").onclick();
    out.hiddenBoxes = { overlay: overlay(), pressed: element("btn-create-boxes").textContent,
                        status: element("create-status").textContent, area: vm.runInContext("createArea()", sandbox) };
    pointer("down", [100, 100], null); pointer("move", [200, 200], null); pointer("up", [200, 200], null);
    out.notDrawn = vm.runInContext("createArea()", sandbox);  // (hidden: the box as it was)
    element("btn-create-boxes").onclick();
    out.shownAgain = { names: names(), brief: overlay().html.includes("brief-box"), pressed: element("btn-create-boxes").textContent };
  } else if (scenario === "plan-card") {
    vm.runInContext('mode = "create"', sandbox);
    openCard();
    out.html = card();
    out.block = vm.runInContext("planBlock(createPlan)", sandbox);
    // the AI's words as HTML (the reading, a title, a choice, a stage's name, a source, an ask, a shape's name, a fix, a
    // line said before the make) and a picture that is no SVG data URL of the server's, or one that would close the src
    openCard(`r.plan.read = "<img src=x onerror=1>"; r.plan.items[2].title = '"><img src=x onerror=2>';
      r.plan.items[2].options.list[0].label = "<b>움츠림</b>"; r.plan.stages[0].name = "<i>참음</i>";
      r.plan.items[4].source.text = "<script>x</script>"; r.plan.asks[0].asked = "<img src=x onerror=3>";
      r.plan.graphics[0].candidates[0].label = "<u>세</u>"; r.fixes = ["<img src=x onerror=4>"];
      r.checks.rocketfire = ["<b>넘침</b>"]; r.candidates.rocketfire[2] = 'data:image/svg+xml,"><script>y</script>';`);
    out.evil = card();
    // from scratch: the four lengths to pick (a base keeps its own)
    openCard("", '{request: "불꽃", base: "", style: "reuse", continuing: null, mark: "", scope: {mode: "all", parts: []}}');
    out.free = card();
    // as the designer changed it: a choice of the body, the face taken out, another shape of the fire
    openCard();
    act({ act: "option", item: "body", option: "shake" }, { checked: true });
    act({ act: "remove", item: "face" });
    act({ act: "shape", g: "0", k: "1" });
    out.changed = card();
    // an item the AI rewrote from a comment (다시 다듬기)
    openCard("r.plan.items[2].revised = true;");
    out.revised = card();
    // the fire marked by the AI as the request's core (핵심)
    openCard("r.plan.items[4].key = true;");
    out.key = card();
  } else if (scenario === "plan-make") {
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    selectLike(element("create-base"), ["", "angry"]).value = "angry";
    element("create-request").value = "크게 화나서 머리 위가 폭발";
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    out.cardShown = element("create-plan").hidden === false;
    // a box of the body off, the head's other dot, a way, another shape, a comment on the fire
    act({ act: "option", item: "body", option: "jump" }, { checked: false });
    act({ act: "option", item: "head", option: "front" });
    act({ act: "way", ask: "0", way: "head_ring" });
    act({ act: "shape", g: "0", k: "2" });
    act({ act: "comment-open", item: "fire" });
    act({ act: "comment", item: "fire" }, { value: "불꽃 끝이 더 뾰족하게" });
    out.refine = vm.runInContext("planRefineText(createPlan)", sandbox);
    // a draft gone on from after the plan came (one with no plan: the chip only): not this make's, so it stays
    vm.runInContext('createDrafts.push({v: 1, draftId: "d1", request: "a", base: "angry", graphics: []}); continueDraft(1)', sandbox);
    await act({ act: "make" });
    out.chipKept = element("create-continue").hidden === false;
    out.cardAfter = element("create-plan").hidden === true;
    await idle();
  } else if (scenario === "plan-anew") {
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    selectLike(element("create-base"), ["", "angry"]).value = "angry";
    element("create-request").value = "크게 화나서 머리 위가 폭발";
    const button = () => ({ text: element("btn-create-plan").textContent, title: element("btn-create-plan").title });
    const shown = () => element("create-plan").hidden === false;
    await vm.runInContext("askPlan()", sandbox);  // (no card yet: nothing asked first)
    await idle();
    out.first = { button: button(), yeses: seen.yeses.length, plans: seen.plans.length, shown: shown() };
    // 취소: nothing sent, the card as the designer left it (the head's other dot)
    act({ act: "option", item: "head", option: "front" });
    yesAnswer = false;
    let confirms = seen.confirms;
    const took = await vm.runInContext("askPlan()", sandbox);
    out.cancelled = { took, yeses: seen.yeses.map((y) => ({ ...y })), plans: seen.plans.length, shown: shown(), button: button(),
                      confirms: seen.confirms - confirms,
                      kept: vm.runInContext('createPlan.plan.items.find((i) => i.id === "head").options.list[1].on', sandbox) };
    // 다시 하기 on a card as the AI gave it (asked all the same): the ask sent anew, the card gone once the server took it
    openCard();
    yesAnswer = true;
    confirms = seen.confirms;
    const again = await vm.runInContext("askPlan()", sandbox);
    out.again = { took: again, yeses: seen.yeses.length, plans: seen.plans.length, shown: shown(), button: button(),
                  confirms: seen.confirms - confirms, body: seen.plans[seen.plans.length - 1] };
    await idle();
    out.came = { shown: shown(), button: button() };
    // a refused ask: the card kept (asked first, then the server would not take it)
    planRefused = true;
    out.refused = { took: await vm.runInContext("askPlan()", sandbox), shown: shown(), yeses: seen.yeses.length, button: button(),
                    toast: seen.toasts[seen.toasts.length - 1] };
    planRefused = false;
    // 닫기: 연출안 받기 again, and it asks nothing first
    act({ act: "close" });
    out.closed = { shown: shown(), button: button() };
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    out.closed.yeses = seen.yeses.length;
  } else if (scenario === "item-list") {
    // (the tab's own: its layout and player are main.js's setMode, run in Chrome)
    vm.runInContext('accessoryMotionText = (id) => (manifest.accessories?.[id]?.length ? "날개 파닥임" : "")', sandbox);
    const bar = () => ({ hidden: element("items-actions").hidden, name: element("items-actions-name").textContent,
                         state: element("items-actions-state").textContent, button: element("btn-items-edit").textContent });
    vm.runInContext('mode = "itemmoves"; itemsSlot = "bddeco"; openItems()', sandbox);
    out.first = bar();
    out.previewed = vm.runInContext("typeof renderItemsPreview", sandbox) === "function" &&
      (vm.runInContext("renderItemsPreview()", sandbox), seen.stills);
    const ghost = (seen.stillDraws || []).at(-1);  // (nothing picked: 편집's avatar whole, no item, as the grey silhouette)
    out.ghost = ghost ? { item: Object.hasOwn(ghost.sel, "bddeco") || Object.hasOwn(ghost.sel, "bditem"),
                          box: ghost.box, only: ghost.only } : null;
    vm.runInContext('pickListItem("backitem004")', sandbox);
    out.still = { ...bar(), picked: vm.runInContext("itemsPicked", sandbox), infos: (seen.itemInfos || []).length };
    vm.runInContext('manifest.accessories = {backitem004: ["flap_L"]}; renderItemsActions()', sandbox);
    out.moving = bar();
    element("btn-items-actions-close").onclick();
    out.closed = bar().hidden;
    vm.runInContext('pickListItem("backitem004"); mode = "itemmoves"; itemsSlot = "headwear"; openItems()', sandbox);
    out.otherTab = { picked: vm.runInContext("itemsPicked", sandbox), hidden: bar().hidden };
  } else if (scenario === "item-recommend") {
    // 「자동 추천」: on the bar of an accessory with no motion only; pressed, the editor opens on it and a plan is asked
    // with the recommend request put in the request box
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    sandbox.setMode = (m) => vm.runInContext(`mode = ${JSON.stringify(m)}`, sandbox);
    const rec = () => ({ hidden: element("btn-items-recommend").hidden, disabled: element("btn-items-recommend").disabled });
    // (the connection shut: 자동 추천 shut, saying why; set again in 연결 설정: drawn again, open)
    vm.runInContext('aiSettings = {mode: "api", keySet: false}; mode = "itemmoves"; itemsSlot = "bddeco"; openItems(); pickListItem("backitem004")', sandbox);
    out.shut = { ...rec(), title: element("btn-items-recommend").title };
    vm.runInContext('aiSettings = {mode: "claude-code", claudeFound: true}; renderItemsAi()', sandbox);
    out.still = rec();
    vm.runInContext('manifest.accessories = {backitem004: ["flap_L"]}; renderItemsActions()', sandbox);
    out.moving = rec();
    vm.runInContext('manifest.accessories = {}; renderItemsActions()', sandbox);
    await element("btn-items-recommend").onclick();
    out.mode = vm.runInContext("mode", sandbox);
    out.request = element("items-request").value;
    out.body = (seen.itemPlans || [])[0];
    out.recommend = vm.runInContext("ITEM_RECOMMEND", sandbox);
    while (vm.runInContext("itemsJob", sandbox)) await new Promise((r) => setImmediate(r));
    await settle();
    out.came = { fromAi: vm.runInContext("itemsCard.fromAi", sandbox), request: vm.runInContext("itemsCard.request", sandbox),
                 saves: (seen.itemSaves || []).length };
    vm.runInContext('mode = "itemmoves"; itemsSlot = "hair"; openItems(); pickListItem("hair017")', sandbox);
    await settle();
    out.hair = rec().hidden;
  } else if (scenario === "hair-list") {
    // 헤어: its slot among the chips; a hair picked asks what it does once, then the bar says it; one too short to bend shuts 수정
    const bar = () => ({ hidden: element("items-actions").hidden, name: element("items-actions-name").textContent,
                         state: element("items-actions-state").textContent, button: element("btn-items-edit").textContent,
                         disabled: element("btn-items-edit").disabled });
    vm.runInContext('mode = "itemmoves"; itemsSlot = "hair"; openItems()', sandbox);
    out.chips = element("items-slots").hidden;
    vm.runInContext('pickListItem("hair017")', sandbox);
    out.loading = bar();
    await settle();
    out.long = { ...bar(), asked: (seen.itemInfos || []).length };
    vm.runInContext('pickListItem("hair017")', sandbox);
    await settle();
    out.again = (seen.itemInfos || []).length;
    vm.runInContext('pickListItem("hair005")', sandbox);
    await settle();
    out.short = bar();
    const changed = { ...HAIR_INFO("hair017"), saved: true, settings: { front: { follow: "off", wind: null },
                                                                       back: { follow: "strong", wind: "weak" } } };
    vm.runInContext(`itemsListInfo.hair017 = ${JSON.stringify(changed)}; pickListItem("hair017")`, sandbox);
    out.saved = bar().state;
  } else if (scenario === "list-preview") {
    // the list's left column: a hint till an item is picked, then the item picked moving as it is saved (an accessory
    // alone, a hair on the avatar in the motion the server picks), its player shown; one with nothing to move: said
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    const left = () => ({ hint: element("items-list-hint").hidden ? "" : element("items-list-hint").textContent,
                          player: !element("player").hidden, previews: (seen.itemPreviews || []).length });
    vm.runInContext('mode = "itemmoves"; itemsSlot = "bddeco"; leaveItems(); openItems(); renderItemsPreview()', sandbox);
    out.before = left();
    vm.runInContext('pickListItem("backitem004")', sandbox);
    await settle();
    const body = seen.itemPreviews[seen.itemPreviews.length - 1];
    out.picked = { ...left(), item: body.item, alone: body.alone, motion: "motion" in body, parts: body.plan.items.length };
    vm.runInContext('pickListItem("backitem004")', sandbox);
    await settle();
    out.again = left().previews;  // (the one shown: not asked again)
    // an item whose motion is an effect alone (bubbles: no part on its card) moves: no line; one with none is drawn
    // still, said
    const none = { read: "", items: [], asks: [] };
    itemInfoOverride.item023 = { ...ITEM_INFO(), item: "item023", slot: "bddeco", rules: { bubble: { layer: "bddeco" } }, plan: none };
    itemInfoOverride.headwear029 = { ...ITEM_INFO(), item: "headwear029", slot: "headwear", rules: {}, plan: none };
    vm.runInContext('pickListItem("item023")', sandbox);
    await settle();
    out.effect = left();
    vm.runInContext('mode = "itemmoves"; itemsSlot = "headwear"; leaveItems(); openItems(); pickListItem("headwear029")', sandbox);
    await settle();
    out.none = left();
    vm.runInContext('mode = "itemmoves"; itemsSlot = "hair"; leaveItems(); openItems(); renderItemsPreview()', sandbox);
    out.otherTab = left();
    vm.runInContext('pickListItem("hair017")', sandbox);
    await settle();
    const hair = seen.itemPreviews[seen.itemPreviews.length - 1];
    out.hair = { ...left(), item: hair.item, alone: hair.alone, motion: hair.motion };
    vm.runInContext('pickListItem("hair005")', sandbox);
    await settle();
    out.short = left();
  } else if (scenario === "list-still") {
    // while the item picked is asked and its preview made: its still picture with the ring over it (an accessory
    // alone cut to its area, white till the area is told; a hair on 편집's avatar), the ring gone when it plays or fails
    vm.runInContext('selection = {faceexpression: "faceexpression001-01", hair: "hair001", top: "top002"}', sandbox);
    const busy = () => !element("frame-busy").hidden;
    const still = () => { const d = (seen.stillDraws || []).at(-1); return d ? { sel: d.sel, box: d.box, only: !!d.only } : null; };
    const gate = () => { let open; itemPreviewGate = new Promise((r) => { open = r; }); return () => { itemPreviewGate = null; open(); }; };
    let open = gate();
    vm.runInContext('mode = "itemmoves"; itemsSlot = "bddeco"; leaveItems(); openItems(); pickListItem("backitem004")', sandbox);
    out.asking = { busy: busy(), stills: seen.stills, hint: element("items-list-hint").hidden };
    await settle();
    out.making = { busy: busy(), still: still(), player: !element("player").hidden };
    const keeps = (seen.stillDraws || []).at(-1)?.only;
    out.keeps = keeps ? [keeps({ slotKey: "bditem", itemId: "backitem004" }), keeps({ slotKey: "hair", itemId: "hair001" })] : null;
    const played = seen.played;
    open();
    await settle();
    out.shown = { busy: busy(), played: seen.played - played, player: !element("player").hidden };
    open = gate();
    vm.runInContext('mode = "itemmoves"; itemsSlot = "hair"; leaveItems(); openItems(); pickListItem("hair017")', sandbox);
    out.hairAsking = { busy: busy(), still: still() };
    await settle();
    out.hairMaking = { busy: busy(), still: still() };
    open();
    await settle();
    out.hairPlayed = busy();
    itemPreviewFails = true;
    vm.runInContext('pickListItem("hair005")', sandbox);
    await settle();
    out.failed = { busy: busy(), hint: element("items-list-hint").textContent };
    itemPreviewFails = false;
  } else if (scenario === "editor-still") {
    // the editor's preview while it is made: the still picture with the ring over it each time it is asked (opened, the
    // card changed, the view switched), the item alone cut to the area its last preview had; the ring gone when it plays
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    const busy = () => !element("frame-busy").hidden;
    const still = () => { const d = (seen.stillDraws || []).at(-1); return d ? { box: d.box, only: !!d.only } : null; };
    let open;
    itemPreviewGate = new Promise((r) => { open = r; });
    vm.runInContext('mode = "itemmoves"; itemsSlot = "bddeco"; openItems(); pickListItem("backitem004")', sandbox);
    await settle();
    itemPreviewGate = null; open();
    await settle();
    sandbox.setMode = (m) => vm.runInContext(`mode = ${JSON.stringify(m)}`, sandbox);
    itemPreviewGate = new Promise((r) => { open = r; });
    element("btn-items-edit").onclick();
    await settle();
    out.opening = { busy: busy(), still: still(), mode: vm.runInContext("mode", sandbox), play: element("btn-itemedit-play").disabled };
    itemPreviewGate = null; open();
    await settle();
    out.opened = { busy: busy(), play: element("btn-itemedit-play").disabled };
    itemPreviewGate = new Promise((r) => { open = r; });
    vm.runInContext("renderItemsPreview()", sandbox);
    out.again = { busy: busy(), still: still() };  // (the area its last preview had)
    itemPreviewGate = null; open();
    await settle();
    itemPreviewGate = new Promise((r) => { open = r; });
    element("btn-itemedit-avatar").onclick();
    out.avatar = { busy: busy(), still: still() };
    itemPreviewGate = null; open();
    await settle();
    out.avatarPlayed = busy();
  } else if (scenario === "item-delete") {
    // the bar's 「삭제」 (red, by 수정) for an item that moves: asked first (no: nothing sent), yes: no settings saved for
    // it (an accessory: rules {}; a hair: every part off) and the item asked anew; none for one that does not move
    const bar = () => ({ del: !element("btn-items-delete").hidden, button: element("btn-items-edit").textContent });
    vm.runInContext('manifest.accessories = {backitem004: ["flap_L"]}; mode = "itemmoves"; itemsSlot = "bddeco"; openItems(); pickListItem("backitem004")', sandbox);
    await settle();
    out.moving = bar();
    confirmAnswer = false;
    let confirms = seen.confirms;
    await element("btn-items-delete").onclick();
    out.cancelled = { asked: seen.confirms - confirms, saves: (seen.itemSaves || []).length };
    confirmAnswer = true;
    const infos = (seen.itemInfos || []).length;
    await element("btn-items-delete").onclick();
    await settle();
    out.deleted = { save: seen.itemSaves.at(-1), askedAgain: seen.itemInfos.length - infos, toast: seen.toasts.at(-1) };
    vm.runInContext("manifest.accessories = {}; renderItemsActions()", sandbox);
    out.none = bar();
    vm.runInContext('mode = "itemmoves"; itemsSlot = "hair"; openItems(); pickListItem("hair017")', sandbox);
    await settle();
    out.hair = bar();
    confirms = seen.confirms;
    await element("btn-items-delete").onclick();
    await settle();
    out.hairDeleted = { asked: seen.confirms - confirms, save: seen.itemSaves.at(-1) };
    const off = { ...HAIR_INFO("hair017"), saved: true,
                  settings: { front: { follow: "off", wind: null }, back: { follow: "off", wind: null } } };
    vm.runInContext(`itemsListInfo.hair017 = ${JSON.stringify(off)}; renderItemsActions()`, sandbox);
    out.hairOff = bar();
    vm.runInContext('pickListItem("hair005")', sandbox);
    await settle();
    out.short = bar();
  } else if (scenario === "hair-retry") {
    // the server did not answer once: said on the bar, 수정 left open, and the hair asked again when picked again
    const bar = () => ({ state: element("items-actions-state").textContent, disabled: element("btn-items-edit").disabled });
    vm.runInContext('mode = "itemmoves"; itemsSlot = "hair"; openItems()', sandbox);
    hairInfoFails = 1;
    vm.runInContext('pickListItem("hair017")', sandbox);
    await settle();
    out.failed = { ...bar(), asked: (seen.itemInfos || []).length };
    vm.runInContext('pickListItem("hair017")', sandbox);
    out.retrying = bar().state;
    await settle();
    out.again = { ...bar(), asked: (seen.itemInfos || []).length };
  } else if (scenario === "hair-editor") {
    // the editor on a hair: the avatar by default, a motion to preview it in, the whole part (no boxes to pick), the
    // strength picked sent; then an accessory: the item alone, no motion box
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    selectLike(element("itemedit-motion"), [], { replaced: true });
    await openEditor("hair", "hair017");
    const preview = () => seen.itemPreviews[seen.itemPreviews.length - 1];
    const pick = element("itemedit-motion");
    out.opened = { tab: "itemmoves", hidden: pick.hidden, value: pick.value,
                   options: pick.options().map(([v, text]) => [v, text]), alone: preview().alone, motion: preview().motion,
                   item: element("itemedit-item").innerHTML };
    const card = element("items-card").innerHTML;
    out.card = { whole: card.includes("앞머리 전체") && card.includes("뒷머리 전체"), pick: card.includes('data-act="pick"'),
                 side: card.includes('data-act="side"') };
    pick.value = "hop";
    pick.onchange();
    await settle();
    out.hop = preview().motion;
    vm.runInContext(`itemsCard.plan.items[1].options = [{id: "strong", label: "세게", about: "", on: true, move: {strength: "strong"},
      said: ""}]; itemsEdited()`, sandbox);
    await settle();
    await vm.runInContext("saveItemPlan()", sandbox);
    await settle();
    const saved = seen.itemSaves[seen.itemSaves.length - 1];
    out.saved = { item: saved.item, strength: saved.plan.items[1].options[0].move.strength };
    await vm.runInContext('openItemEditor("backitem004")', sandbox);
    await settle();
    out.accessory = { hidden: pick.hidden, alone: preview().alone, motion: "motion" in preview(), tab: "itemmoves" };
  } else if (scenario === "item-card") {
    let shown = [];  // (the slot buttons the list was drawn with last)
    element("items-slots").replaceChildren = (...xs) => { shown = xs.map((x) => [x.text, x.pressed]); };
    vm.runInContext('mode = "itemmoves"; itemsSlot = "headwear"; openItems()', sandbox);
    out.acc = shown;
    vm.runInContext('mode = "itemmoves"; itemsSlot = "bddeco"; openItems()', sandbox);
    out.body = shown;
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext('pickItem("backitem004")', sandbox);
    await settle();
    out.title = element("itemedit-title").textContent;
    out.saved = element("items-card").innerHTML;
    out.button = element("btn-items-plan").textContent;
    // the AI's card: 핵심, its choices with the server's sentence, an ask; its words escaped
    vm.runInContext(`(() => { const p = ITEM_AI(); p.read = "<img src=x onerror=1>"; p.items[0].title = "<b>왼쪽</b>";
      p.items[0].options[1].about = "<i>크게</i>"; p.items[0].options[1].said = "<u>말</u>"; p.asks[0].asked = "<script>x</script>";
      itemsCard = newCard(p, {fromAi: true, request: "날개", fixes: ["<s>고침</s>"]}); renderItemsCard(); })()`, sandbox);
    out.ai = element("items-card").innerHTML;
    out.aiButton = element("btn-items-plan").textContent;
    // another tab: the item of the other slots goes
    vm.runInContext('mode = "itemmoves"; itemsSlot = "headwear"; openItems()', sandbox);
    out.otherTab = { info: vm.runInContext("itemsInfo", sandbox), card: vm.runInContext("itemsCard", sandbox) };
  } else if (scenario === "itemedit-open") {
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await openEditor();
    const preview = () => seen.itemPreviews[seen.itemPreviews.length - 1];
    out.opened = { mode: vm.runInContext("mode", sandbox), tab: "itemmoves", infos: seen.itemInfos,
                   title: element("itemedit-title").textContent, item: element("itemedit-item").innerHTML,
                   card: element("items-card").innerHTML, alone: preview().alone };
    vm.runInContext("itemsAct", sandbox)({ act: "pick", item: "p1" });
    out.overlayAlone = element("item-overlay").innerHTML.match(/viewBox="([^"]*)"/)?.[1];
    element("btn-itemedit-avatar").onclick();
    await settle();
    out.avatar = { alone: preview().alone, overlay: element("item-overlay").innerHTML.match(/viewBox="([^"]*)"/)?.[1] };
    const plays = seen.played;
    element("btn-itemedit-play").onclick();
    out.replayed = seen.played - plays;  // (not "played": seen's own count is printed under that name)
    // a face that does not move: 「아바타에 입혀 보기」 shut, the item drawn alone
    sandbox.selectedItemId = () => "faceexpression003-01";  // (편집's face: one with no motion)
    vm.runInContext("renderItemsPreview()", sandbox);
    await settle();
    out.faceless = { disabled: element("btn-itemedit-avatar").disabled, alone: preview().alone };
  } else if (scenario === "itemedit-leave") {
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await openEditor();
    const leaveOk = () => vm.runInContext("itemEditLeaveOk()", sandbox);
    let confirms = seen.confirms;
    out.untouched = { ok: leaveOk(), asked: seen.confirms - confirms };
    vm.runInContext("itemsAct", sandbox)({ act: "remove", item: "p1" });
    confirmAnswer = false;
    confirms = seen.confirms;
    out.cancelled = { ok: leaveOk(), asked: seen.confirms - confirms };
    element("itemedit-back").onclick();
    out.stayed = vm.runInContext("mode", sandbox);
    confirmAnswer = true;
    out.agreed = leaveOk();
    element("itemedit-back").onclick();
    out.back = { mode: vm.runInContext("mode", sandbox), picked: vm.runInContext("itemsPicked", sandbox) };
  } else if (scenario === "itemedit-save") {
    if (process.argv[3] === "app") sandbox.AVATAR_APP = { version: "20261124-abc1234" };  // (as app-mode.js sets it in the app)
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await openEditor();
    element("items-request").value = "날개를 크게";
    await vm.runInContext("askItemPlan()", sandbox);
    while (vm.runInContext("itemsJob", sandbox)) await new Promise((r) => setImmediate(r));
    await settle();
    vm.runInContext("itemsAct", sandbox)({ act: "remove", item: "p2" });
    vm.runInContext("itemsAct", sandbox)({ act: "way", ask: "0", way: "body" });
    out.before = { saved: vm.runInContext("itemsSaved()", sandbox), save: element("btn-itemedit-save").disabled };
    await element("btn-itemedit-save").onclick();
    await settle();
    out.after = { body: seen.itemSaves[seen.itemSaves.length - 1], ids: vm.runInContext("itemsCard.plan.items.map((i) => i.id)", sandbox),
                  base: vm.runInContext("itemsCard.plan.items.every((i) => i.base)", sandbox),
                  changed: vm.runInContext("itemsChangedSince()", sandbox), saved: vm.runInContext("itemsSaved()", sandbox),
                  fromAi: vm.runInContext("itemsCard.fromAi", sandbox), infos: seen.itemInfos.length,
                  save: element("btn-itemedit-save").disabled, toast: seen.toasts.at(-1) };
  } else if (scenario === "itemedit-versions") {
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await openEditor();
    const history = () => element("itemedit-history").innerHTML;
    const shown = () => vm.runInContext("itemVersionShown", sandbox);
    const itemIdle = async () => { while (vm.runInContext("itemsJob", sandbox)) await new Promise((r) => setImmediate(r)); await settle(); };
    out.start = history();
    element("items-request").value = "날개를 <b>크게</b>";
    await vm.runInContext("askItemPlan()", sandbox);
    await itemIdle();
    out.first = { body: seen.itemPlans[0], shown: shown(), history: history() };
    vm.runInContext("itemsAct", sandbox)({ act: "comment", item: "p2" }, { value: "더 천천히" });
    await vm.runInContext("askItemPlan({refine: true})", sandbox);
    await itemIdle();
    out.second = { from: seen.itemPlans[1].from, shown: shown(), count: vm.runInContext("itemVersions.length", sandbox) };
    // v1 pressed, the card not changed since v2 came: nothing asked
    let confirms = seen.confirms;
    vm.runInContext("showItemVersion(1)", sandbox);
    await settle();
    out.v1 = { shown: shown(), asked: seen.confirms - confirms, request: vm.runInContext("itemsCard.request", sandbox),
               fromAi: vm.runInContext("itemsCard.fromAi", sandbox), comment: vm.runInContext('itemsCard.plan.items[1].comment', sandbox) };
    // changed, then v2 pressed and 취소: v1 stays; 「저장된 움직임」 agreed
    vm.runInContext("itemsAct", sandbox)({ act: "remove", item: "p1" });
    confirmAnswer = false;
    confirms = seen.confirms;
    vm.runInContext("showItemVersion(2)", sandbox);
    out.kept = { shown: shown(), asked: seen.confirms - confirms };
    confirmAnswer = true;
    vm.runInContext("showItemVersion(0)", sandbox);
    out.saved = { shown: shown(), fromAi: vm.runInContext("itemsCard.fromAi", sandbox), savedCard: vm.runInContext("itemsSaved()", sandbox) };
    // a save from v2: from v2, a version of its own
    vm.runInContext("showItemVersion(2)", sandbox);
    vm.runInContext("itemsAct", sandbox)({ act: "way", ask: "0", way: "skip" });
    await element("btn-itemedit-save").onclick();
    await settle();
    out.save = { from: seen.itemSaves[0].from, shown: shown(), history: history() };
    element("itemedit-history").onclick({ target: { closest: () => ({ dataset: { v: "1" } }) } });
    out.pressed = shown();
    // 되돌리기: the saved settings' card, 이력 back on 「저장된 움직임」, and v1 opens again when pressed
    vm.runInContext("itemsAct", sandbox)({ act: "revert" });
    out.reverted = { shown: shown(), selected: /<li class="selected" data-v="0"/.test(history()) };
    vm.runInContext("showItemVersion(1)", sandbox);
    out.reopened = shown();
  } else if (scenario === "itemedit-export") {
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    const buttons = () => ({ lottie: element("btn-itemedit-export").disabled, gif: element("btn-itemedit-gif").disabled });
    sandbox.setMode = (m) => vm.runInContext(`mode = ${JSON.stringify(m)}`, sandbox);
    vm.runInContext('mode = "itemmoves"; itemsSlot = "bddeco"; openItems(); pickListItem("backitem004")', sandbox);
    const opening = vm.runInContext('openItemEditor("backitem004")', sandbox);
    out.before = buttons();
    await opening;
    await settle();
    out.ready = buttons();
    let go;
    exportGate = new Promise((r) => { go = r; });
    const going = vm.runInContext('exportItem("lottie")', sandbox);
    await settle();
    out.going = buttons();
    go();
    await going;
    exportGate = null;
    out.lottie = { post: seen.exports[0], note: seen.notes[seen.notes.length - 1] };
    await vm.runInContext('exportItem("gif")', sandbox);
    out.gif = { post: seen.gifs[0], note: seen.notes[seen.notes.length - 1], buttons: buttons() };
    exportFails = true;
    await vm.runInContext('exportItem("gif")', sandbox);
    out.failed = { toast: seen.toasts[seen.toasts.length - 1], notes: seen.notes.length };
    exportFails = false;
    // a preview that fails: what was shown before is not exported as if it were the card's
    itemPreviewFails = true;
    await vm.runInContext("renderItemsPreview()", sandbox);
    await settle();
    out.previewFailed = { buttons: buttons(), status: element("items-status").textContent,
                          posts: seen.exports.length + seen.gifs.length };
    await vm.runInContext('exportItem("lottie")', sandbox);
    out.previewFailed.after = seen.exports.length + seen.gifs.length;
  } else if (scenario === "history-items") {
    vm.runInContext('mode = "history"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    sandbox.setMode = (m) => vm.runInContext(`mode = ${JSON.stringify(m)}`, sandbox);
    historyAnswer = { kept: 50, works: [{ drafts: [HISTORY_DRAFT("h1", HISTORY_T, "불꽃")] }] };
    itemHistoryAnswer = { kept: 50, works: [{ drafts: [ITEM_VERSION("k1", HISTORY_T + 60, "날개를 <b>크게</b>"),
                                                       ITEM_VERSION("k2", HISTORY_T + 120, "더 천천히", "plan", { from: "k1" }),
                                                       ITEM_VERSION("k3", HISTORY_T + 180, "더 천천히", "save", { from: "k2" })] }] };
    await vm.runInContext("renderHistoryTab()", sandbox);
    out.both = { html: element("history-list").innerHTML, status: element("history-status").textContent,
                 kept: element("history-kept").textContent };
    // the items' list cannot be read: the motions' shown, said on the status line; an old server (404) asked to restart
    itemHistoryAnswer = Object.assign(new Error("<b>디스크</b> 오류"), { status: 500 });
    await vm.runInContext("renderHistoryTab()", sandbox);
    out.itemsFailed = { html: element("history-list").innerHTML, status: element("history-status").textContent };
    itemHistoryAnswer = Object.assign(new Error("unknown endpoint"), { status: 404 });
    await vm.runInContext("renderHistoryTab()", sandbox);
    out.itemsOld = element("history-status").textContent;
    // the motions' cannot be read: the items' shown
    historyAnswer = Object.assign(new Error("연결이 끊겼습니다"), { status: 500 });
    itemHistoryAnswer = { kept: 50, works: [{ drafts: [ITEM_VERSION("k1", HISTORY_T + 60, "날개"), ITEM_VERSION("k2", HISTORY_T + 120, "더"),
                                                       ITEM_VERSION("k3", HISTORY_T + 180, "저장", "save")] }] };
    await vm.runInContext("renderHistoryTab()", sandbox);
    out.motionsFailed = { html: element("history-list").innerHTML, status: element("history-status").textContent };
    // the item's work opened (its second version pressed), k1 no longer kept
    historyGone.add("k1");
    await vm.runInContext('historyAct({open: "0", v: "2"})', sandbox);
    await settle();
    out.opened = { mode: vm.runInContext("mode", sandbox), tab: "itemmoves", asked: seen.itemOpened,
                   versions: vm.runInContext("itemVersions.map((x) => [x.v, x.id, x.kind, x.request])", sandbox),
                   shown: vm.runInContext("itemVersionShown", sandbox), read: vm.runInContext("itemsCard.plan.read", sandbox),
                   toast: seen.toasts[seen.toasts.length - 1] };
  } else if (scenario === "item-acts") {
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await openEditor();
    const act = (d) => vm.runInContext("itemsAct", sandbox)(d, null);
    const lastPreview = () => seen.itemPreviews[seen.itemPreviews.length - 1];
    vm.runInContext('itemsCard = newCard(ITEM_AI(), {fromAi: true, request: "날개를 크게"}); renderItemsCard()', sandbox);
    const previews = seen.itemPreviews.length;
    act({ act: "option", item: "p1", option: "now" });
    await settle();
    out.option = { previews: seen.itemPreviews.length - previews, body: lastPreview(), card: element("items-card").innerHTML };
    act({ act: "remove", item: "p2" });
    await settle();
    out.removed = { removed: lastPreview().plan.items[1].removed, card: element("items-card").innerHTML };
    act({ act: "restore", item: "p2" });
    act({ act: "side", item: "p1", side: "" });
    await settle();
    out.side = lastPreview().plan.items[0].side;
    // where it moves: the preview's boxes for the part picked; a press adds the box under it (the smallest), again drops it
    act({ act: "pick", item: "p1" });
    out.pick = { focus: vm.runInContext("itemsFocus", sandbox), overlay: element("item-overlay").hidden, boxes: element("item-overlay").innerHTML };
    vm.runInContext("itemsPickAt({x: 220, y: 170})", sandbox);
    await settle();
    out.picked = lastPreview().plan.items[0].elements;
    vm.runInContext("itemsPickAt({x: 120, y: 120}); itemsPickAt({x: 220, y: 170})", sandbox);
    await settle();
    // (no box left: the part moves nothing, left out of the preview; 저장 stopped)
    out.empty = { previewed: lastPreview().plan.items.map((i) => i.id), block: vm.runInContext("itemPlanBlock(itemsCard.plan)", sandbox) };
    const saves = (seen.itemSaves || []).length;
    await act({ act: "save" });
    out.emptySave = { posts: (seen.itemSaves || []).length - saves, toast: seen.toasts[seen.toasts.length - 1] };
    vm.runInContext("itemsPickAt({x: 120, y: 120})", sandbox);
    out.askBlock = vm.runInContext("itemPlanBlock(itemsCard.plan)", sandbox);
    act({ act: "way", ask: "0", way: "body" });
    out.wayBlock = vm.runInContext("itemPlanBlock(itemsCard.plan)", sandbox);
    // a comment: counted on 다시 다듬기, no card drawn again
    act({ act: "comment-open", item: "p2" });
    vm.runInContext("itemsAct", sandbox)({ act: "comment", item: "p2" }, { value: "더 천천히" });
    out.comment = vm.runInContext("itemRefineText(itemsCard.plan)", sandbox);
    await act({ act: "save" });
    out.save = (seen.itemSaves || []).slice(-1)[0];
    out.afterSave = { infos: seen.itemInfos.length, fromAi: vm.runInContext("itemsCard.fromAi", sandbox), saved: vm.runInContext("itemsSaved()", sandbox) };
    act({ act: "remove", item: "p1" });
    out.edited = vm.runInContext("itemsSaved()", sandbox);
    act({ act: "revert" });
    out.reverted = vm.runInContext("itemsSaved()", sandbox);
  } else if (scenario === "item-ask") {
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await openEditor();
    const itemIdle = async () => { while (vm.runInContext("itemsJob", sandbox)) await new Promise((r) => setImmediate(r)); await settle(); };
    element("items-request").value = "날개를 크게";
    out.first = { took: await vm.runInContext("askItemPlan()", sandbox), yeses: seen.yeses.length };
    out.body = seen.itemPlans[0];
    await itemIdle();
    out.came = { fromAi: vm.runInContext("itemsCard.fromAi", sandbox), request: vm.runInContext("itemsCard.request", sandbox),
                 button: element("btn-items-plan").textContent, toast: seen.toasts[seen.toasts.length - 1], card: element("items-card").innerHTML };
    // 다시 연출안 생성하기: asked first; 취소 sends nothing
    yesAnswer = false;
    out.anew = { took: await vm.runInContext("askItemPlan()", sandbox), yes: seen.yeses[seen.yeses.length - 1], plans: seen.itemPlans.length };
    yesAnswer = true;
    // 다시 다듬기: the card as left with its comment, and the request it was asked with
    vm.runInContext("itemsAct", sandbox)({ act: "comment", item: "p2" }, { value: "더 천천히" });
    element("items-request").value = "";
    await vm.runInContext("itemsAct", sandbox)({ act: "refine" });
    out.refine = seen.itemPlans[seen.itemPlans.length - 1];
    await itemIdle();
    // the saved card changed, then 연출안 받기: asked first (its changes go); the saved card refined by its comments alone
    await vm.runInContext('pickItem("backitem004", {again: true})', sandbox);
    vm.runInContext("itemsAct", sandbox)({ act: "remove", item: "p1" });
    element("items-request").value = "날개";
    yesAnswer = false;
    await vm.runInContext("askItemPlan()", sandbox);
    out.savedEdited = { yes: seen.yeses[seen.yeses.length - 1].title, plans: seen.itemPlans.length };
    yesAnswer = true;
    await vm.runInContext('pickItem("backitem004", {again: true})', sandbox);
    element("items-request").value = "";
    vm.runInContext("itemsAct", sandbox)({ act: "comment", item: "p1" }, { value: "더 크게" });
    const confirmsBefore = seen.confirms;
    await vm.runInContext("itemsAct", sandbox)({ act: "refine" });
    out.byComments = seen.itemPlans[seen.itemPlans.length - 1];
    out.byCommentsAsked = seen.confirms - confirmsBefore;  // (nothing is lost: the server keeps what has no comment)
    await itemIdle();
  } else if (scenario === "plan-acts") {
    selectLike(element("create-base"), ["", "angry"]);
    const marks = selectLike(element("create-mark"), [], { replaced: true });
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);  // (the maker opened: the avatar's face asked, the marks with it)
    await settle();
    const block = () => vm.runInContext("planBlock(createPlan)", sandbox);
    const plan = () => JSON.parse(vm.runInContext("JSON.stringify(createPlan.plan)", sandbox));
    const refineText = () => vm.runInContext("planRefineText(createPlan)", sandbox);
    const noBase = '{request: "불꽃", base: "", style: "reuse", continuing: null, mark: "", scope: {mode: "all", parts: []}}';
    openCard();
    out.start = { block: block(), refine: refineText() };
    // a way that adds a graphic: 다시 다듬기 first; another way: none
    act({ act: "way", ask: "0", way: "two_sides" });
    out.adds = { block: block(), html: card() };
    act({ act: "way", ask: "0", way: "head_ring" });
    out.picked = { block: block(), html: card() };
    // another flow: at once, no AI asked; the fire within the two stages it has; the first one back again
    const posts = seen.posts.length;
    act({ act: "flow", flow: "burst" });
    const stages = (p) => p.stages.map((s) => [s.name, s.from, s.to]);
    const told = () => ({ summary: plan().items[0].summary, details: plan().items[0].details });
    out.burst = { stages: stages(plan()), fire: plan().graphics[0].stages, flows: plan().flows.map((f) => [f.id, f.label]),
                  html: card(), posts: seen.posts.length - posts, ...told() };
    act({ act: "flow", flow: "first" });
    out.back = { stages: stages(plan()), fire: plan().graphics[0].stages, flows: plan().flows.map((f) => f.id), ...told() };
    // the length, from scratch: the stages and the other flows in the same proportion; with a base it is the base's
    openCard("", noBase);
    act({ act: "frames", frames: "120" });
    out.length = { frames: plan().frames, stages: plan().stages.map((s) => [s.from, s.to]),
                   ends: plan().flows.map((f) => f.stages[f.stages.length - 1].to), html: card() };
    openCard();
    out.baseLength = { took: act({ act: "frames", frames: "120" }), frames: plan().frames };
    // a base's item taken out and back
    act({ act: "remove", item: "face" });
    out.removed = { removed: plan().items[1].removed, html: card() };
    act({ act: "restore", item: "face" });
    out.restored = { removed: plan().items[1].removed, html: card() };
    // the base's 빠직 (a mark of the 기호 칸): out while the 기호 칸 has not got it, 되돌리기 picks it there, ✕ empties
    // it, and picking it there by hand is 되돌리기 too
    const anger = () => ({ removed: plan().items.find((i) => i.id === "anger_mark").removed,
                           mark: vm.runInContext("createMark", sandbox), box: marks.value, html: card() });
    out.angerOut = anger();
    act({ act: "restore", item: "anger_mark" });
    out.angerBack = anger();
    act({ act: "remove", item: "anger_mark" });
    out.angerRemoved = anger();
    vm.runInContext('setCreateMark("anger")', sandbox);
    out.angerPicked = anger();
    vm.runInContext('setCreateMark("")', sandbox);
    // going on from a draft: the 기호 칸 is the draft's, fixed; no ✕ or 되돌리기 on the 빠직
    openCard("", '{request: "불꽃", base: "angry", style: "reuse", continuing: {draftId: "d1", base: "angry", mark: ""}, mark: "", scope: {mode: "all", parts: []}}');
    out.angerFixed = { html: card(), took: act({ act: "restore", item: "anger_mark" }), mark: vm.runInContext("createMark", sandbox) };
    // nothing of its own kept: nothing to make; the mark offered is something only once it is put in the 기호 칸
    openCard("r.plan.asks = [];");
    for (const id of ["body", "head", "fire", "offer"]) act({ act: "remove", item: id });
    out.nothing = block();
    act({ act: "restore", item: "offer" });
    out.offerCard = card();
    out.offerNotPicked = block();
    act({ act: "offer", item: "offer" });
    act({ act: "remove", item: "offer" });
    out.offered = { mark: vm.runInContext("createMark", sandbox), box: marks.value, block: block(), card: card() };
    vm.runInContext('setCreateMark("")', sandbox);
    // a base's layer taken out is something to make (the base without it)
    openCard("r.plan.asks = [];");
    for (const id of ["body", "head", "fire", "offer", "face"]) act({ act: "remove", item: id });
    out.baseRemoved = block();
    // comments: a box opened on the fire and the body, typed in; kept when the card is drawn again; counted by 다시 다듬기
    openCard();
    act({ act: "comment-open", item: "fire" });
    act({ act: "comment", item: "fire" }, { value: "<b>뾰족하게</b>" });
    act({ act: "comment-open", item: "body" });
    act({ act: "comment", item: "body" }, { value: "덜 튀게" });
    act({ act: "option", item: "head", option: "front" });  // (the card drawn again)
    out.comments = { refine: refineText(), html: card() };
    // 다시 다듬기 with the same request (the box empty: the card's own): the plan as left and the request it was asked
    // with, nothing asked first
    act({ act: "way", ask: "0", way: "skip" });
    element("create-request").value = "";
    // (고칠 범위 narrowed and nothing in it, and another base in the box, since the card was asked: the refine goes with
    // the card's own)
    only();
    element("create-base").value = "";
    out.emptyScope = vm.runInContext("createScopeEmpty()", sandbox);
    let was = seen.confirms;
    await act({ act: "refine" });
    await idle();
    out.refined = { body: seen.plans[seen.plans.length - 1], confirms: seen.confirms - was };
    // with another request and the card changed: asked first (the plan comes anew whole)
    act({ act: "way", ask: "0", way: "skip" });
    element("create-request").value = "불꽃을 더 크게";
    was = seen.confirms;
    await act({ act: "refine" });
    await idle();
    out.refinedAnew = { body: seen.plans[seen.plans.length - 1], confirms: seen.confirms - was };
    vm.runInContext('scopeAct({scope: "all"})', sandbox);
    // 닫기: asks before the card's changes go, not when nothing was changed
    openCard();
    was = seen.confirms;
    act({ act: "close" });
    out.close = { plain: seen.confirms - was, plainClosed: element("create-plan").hidden };
    openCard();
    act({ act: "option", item: "body", option: "shake" }, { checked: true });
    was = seen.confirms;
    act({ act: "close" });
    out.close.edited = seen.confirms - was;
    out.close.editedClosed = element("create-plan").hidden;
  } else if (scenario === "outside") {
    vm.runInContext(`mode = "create"; createDrafts.push({v: 1, draftId: "d1", request: "입만", base: "angry", graphics: [],
      brief: {parts: ["mouth"], frames: 60, graphics: [], timeline: [], note: ""}, scope: ["mouth"],
      outside: [{part: "eyes", label: "눈", why: "<b>이어지게</b> 눈을 조금 감음"}]}); createShown = 1;`, sandbox);
    out.html = vm.runInContext("outsideHtml(createDrafts[0])", sandbox);
    out.none = vm.runInContext('outsideHtml({v: 3, outside: []}) + outsideHtml({v: 4})', sandbox);
    await vm.runInContext('revertPart(1, "eyes")', sandbox);
    out.reverted = seen.reverts[0];
    out.drafts = vm.runInContext("createDrafts.map((d) => ({v: d.v, from: d.from ?? null, revertOf: d.revertOf ?? null}))", sandbox);
    out.shown = vm.runInContext("createShown", sandbox);
    out.history = element("create-history").innerHTML;
  } else if (scenario === "area") {
    sandbox.FACE = FACE;
    out.drawn = [200, 20, 260, 110];
    out.graphic = vm.runInContext("toBrief([200, 20, 260, 110], FACE, 'effect')", sandbox);
    sandbox.drawnBrief = out.graphic;
    out.back = vm.runInContext("fromBrief({kind: 'effect', ...drawnBrief}, FACE)", sandbox);
    out.mark = vm.runInContext("toBrief([345, 185], FACE, 'mark')", sandbox);
    // the job's plan with three graphics: a mark at the spot and an effect over the head, both new, and one the base had
    // (not new: not on the preview)
    vm.runInContext('mode = "create"', sandbox);
    openCard(`const g = (name, kind, anchor, box) => ({name, what: name, kind, anchor, at: [0, 0], box, size: "mark", move: "stay",
                count: 1, stages: [0, 3], picked: 0, candidates: [{label: "하나", about: "", pieces: [FLAME(0)]}]});
      r.plan.graphics = [g("note", "mark", "spot", [0, 0, 0, 0]), g("old", "mark", "top", [0, 0, 0, 0]),
                         g("flame", "effect", "top", [-1, -3, 1, 0])];
      r.plan.items[4].graphic = "flame"; r.fresh = ["note", "flame"];`);
    const items = () => vm.runInContext("overlayItems(createPlan.plan, createPlan.face, createPlan.fresh)", sandbox);
    out.shown = items().map((it) => it.name);
    out.markR = items().find((it) => it.name === "note").radius;
    const pointer = (what, p, hit) => vm.runInContext("briefPointer", sandbox)(what, p, hit);
    // the effect picked on the card, a new box drawn from an empty place
    act({ act: "pick", g: "2" });
    out.pickedCard = card();
    pointer("down", [330, 150], null); pointer("move", [360, 200], null); pointer("move", [390, 230], null); pointer("up", [390, 230], null);
    out.redrawn = vm.runInContext("(({anchor, box}) => ({anchor, box}))(createPlan.plan.graphics[2])", sandbox);
    // the mark dragged from its place
    pointer("down", [350, 190], { act: "move", g: "0" }); pointer("move", [365, 205], { act: "move", g: "0" }); pointer("up", [365, 205], null);
    out.moved = vm.runInContext("(({anchor, at}) => ({anchor, at}))(createPlan.plan.graphics[0])", sandbox);
    // the box's corner pulled
    pointer("down", [390, 230], { act: "corner", g: "2", corner: "se" }); pointer("move", [420, 260], null); pointer("up", [420, 260], null);
    out.pulled = vm.runInContext("createPlan.plan.graphics[2].box", sandbox);
    out.changedCard = card();  // (the fire's item marked: its place is not the AI's)
  } else if (scenario === "continue-own") {
    const base = selectLike(element("create-base"), ["", "angry"]);
    // (a draft made from a plan: as the designer left it, the face taken out, a comment on the fire, a way picked)
    vm.runInContext(`mode = "create"; selection = {faceexpression: "faceexpression001-01"};
      var left = PLAN(); left.items[1].removed = true; left.items[4].comment = "불꽃 끝이 더 뾰족하게"; left.asks[0].picked = "head_ring";
      var given = PLAN_RESULT();
      createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse", mode: "fake", graphics: [],
                         plan: left, candidates: given.candidates, checks: given.checks}); renderCreateScope();`, sandbox);
    out.scope = [partChips()];
    // ✕: the card of the draft's own plan goes with the chip; the chips follow the base box put back
    vm.runInContext("continueDraft(1)", sandbox);
    out.scope.push(partChips());
    vm.runInContext("clearContinuing()", sandbox);
    out.cancelled = { card: element("create-plan").hidden, scope: partChips(), base: base.value };
    // again: a choice changed, 이대로 만들기 with the request box empty
    vm.runInContext("continueDraft(1)", sandbox);
    await settle();
    out.card = element("create-plan").hidden === false;
    out.askLabel = element("btn-create-plan").textContent;  // (the draft's own card goes with the ask: no 「다시 연출안 생성하기」)
    out.folded = card();
    out.status = element("create-status").textContent;
    out.overlay = element("brief-overlay").hidden;
    out.shown = { shown: vm.runInContext("createShown", sandbox), holds: vm.runInContext("planHoldsPreview()", sandbox),
                  play: element("btn-create-play").disabled };
    // a press on a title row (not on its buttons) opens its item; the fold kept when the card is drawn again
    const rowClick = (item) => element("create-plan").onclick({ target: {
      closest: (sel) => (sel.startsWith("button") ? null : sel.startsWith(".plan-item-head") ? { dataset: { fold: item } } : null) } });
    rowClick("head");
    vm.runInContext("renderPlan()", sandbox);  // (the card drawn again)
    out.headOpen = { head: plan_item_open("head"), body: plan_item_open("body") };
    rowClick("head");
    out.headFolded = plan_item_open("head");
    // 💬 on a folded item opens it with its comment box
    act({ act: "comment-open", item: "face" });
    out.commentOpens = { open: plan_item_open("face"), box: card().includes('<textarea id="plan-cm-face"') };
    vm.runInContext("createPlan.plan.items.forEach((i) => createPlan.folded.delete(i.id)); renderPlan()", sandbox);
    out.html = card();
    act({ act: "option", item: "body", option: "shake" }, { checked: true });
    out.marked = card().split('class="plan-item changed').length - 1;
    element("create-request").value = "";
    await act({ act: "make" });
    await idle();
    out.asked = seen.plans.length;  // (no AI asked for the plan)
    out.make = seen.posts[seen.posts.length - 1];
    out.after = { card: element("create-plan").hidden, chip: element("create-continue").hidden, scope: partChips() };
    // 다시 다듬기 asks the AI with the draft and its plan
    vm.runInContext("continueDraft(1)", sandbox);
    await act({ act: "refine" });
    await idle();
    out.refine = seen.plans[seen.plans.length - 1];
    out.refined = vm.runInContext("({own: createPlan.own, face: !!createPlan.face})", sandbox);
    out.faces = vm.runInContext(`[briefFace({canvas: [545, 763], r: 30, anchors: {}}),
      briefFace({canvas: [545, 763], r: 30, anchors: {nose: [1, 2]}}), !!briefFace({canvas: [545, 763], r: 30, anchors: {top: [1, 2]}})]`, sandbox);
    // a draft kept before plans (a brief): no card; its request put back in the box, to ask a plan anew
    vm.runInContext(`closePlan(); createDrafts.push({v: 9, draftId: "d9", request: "옛 지시서의 요청", base: "angry", style: "reuse",
      mode: "fake", graphics: [], brief: OLD_BRIEF()}); continueDraft(9);`, sandbox);
    out.old = { card: element("create-plan").hidden, plan: vm.runInContext("createPlan", sandbox),
                request: element("create-request").value, chip: element("create-continue-text").textContent };
  } else if (scenario === "continue-other") {
    // v1's own card open, then 이어서 고치기 on v2 (no plan): the card was v1's, so it closes
    selectLike(element("create-base"), ["", "angry"]);
    vm.runInContext(`mode = "create"; selection = {faceexpression: "faceexpression001-01"};
      createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse", mode: "fake", graphics: [],
                         plan: PLAN()},
                        {v: 2, draftId: "d2", request: "더", base: "angry", style: "reuse", mode: "fake", graphics: []});`,
                      sandbox);
    vm.runInContext("continueDraft(1)", sandbox);
    out.own = element("create-plan").hidden === false;
    vm.runInContext("continueDraft(2)", sandbox);
    out.afterOwn = { card: element("create-plan").hidden, chip: element("create-continue-text").textContent };
    // a card the AI filled going on from v1, then 이어서 고치기 on v2: closes too
    element("create-request").value = "불꽃을 더 크게";
    vm.runInContext("continueDraft(1)", sandbox);
    vm.runInContext("closePlan()", sandbox);
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    out.asked = element("create-plan").hidden === false;
    vm.runInContext("continueDraft(2)", sandbox);
    out.afterAsked = element("create-plan").hidden;
  } else if (scenario === "continue-plan") {
    selectLike(element("create-base"), ["", "angry"]);
    vm.runInContext(`mode = "create"; createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse",
      graphics: [], plan: PLAN()});`, sandbox);
    vm.runInContext("continueDraft(1)", sandbox);
    element("create-request").value = "불꽃을 더 크게";
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    out.card = card();
    out.chip = element("create-continue").hidden;
    out.partChips = partChips();
  } else if (scenario === "area-parts") {
    sandbox.P = PARTS;
    out.parts = vm.runInContext(`[areaParts([300, 180, 360, 220], P), areaParts([200, 100, 320, 250], P),
      areaParts([0, 0, 10, 10], P), areaParts([290, 170, 410, 280], P), areaParts([350, 175, 405, 225], P),
      areaParts([175, 285, 235, 340], P)]`, sandbox);
    // (a face's own pieces and boxes given as JSON: {parts, boxes})
    if (process.argv[3]) {
      sandbox.GIVEN = JSON.parse(process.argv[3]);
      out.given = vm.runInContext("GIVEN.boxes.map((b) => areaParts(b, GIVEN.parts))", sandbox);
    }
  } else if (scenario === "area-nobox") {
    const base = selectLike(element("create-base"), ["", "angry"]);
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}; renderCreateScope()', sandbox);
    base.value = "angry";
    // on with no box drawn: nothing added to the scope, the preview asks for a box, the make as with it off
    vm.runInContext('renderCreateScope(); scopeAct({area: "1"})', sandbox);
    await settle();
    out.status = element("create-status").textContent;
    out.scope = vm.runInContext("createScope()", sandbox);
    element("create-request").value = "눈에 반짝";
    await vm.runInContext("makeMotion()", sandbox);
    await idle();
    out.make = seen.posts[seen.posts.length - 1];
    only("mouth");
    out.picked = vm.runInContext("createScope()", sandbox);
    // a box drawn, the plan asked with it: 이대로 만들기 sends the area as it is now (on: the box; off: none)
    const pointer = (what, p, hit) => vm.runInContext("areaPointer", sandbox)(what, p, hit);
    pointer("down", [300, 170], null); pointer("move", [360, 230], null); pointer("up", [360, 230], null);
    out.drawn = vm.runInContext("createScope()", sandbox);
    out.area = vm.runInContext("createArea()", sandbox);
    for (const off of [false, true]) {
      await vm.runInContext("askPlan()", sandbox);
      await idle();
      if (off) vm.runInContext('scopeAct({area: "1"})', sandbox);
      act({ act: "way", ask: "0", way: "skip" });
      await act({ act: "make" });
      await idle();
      out[off ? "cardOff" : "cardOn"] = seen.posts[seen.posts.length - 1];
    }
  } else if (scenario === "area-scope") {
    const base = selectLike(element("create-base"), ["", "angry"]);
    const overlay = () => ({ hidden: element("brief-overlay").hidden, html: element("brief-overlay").innerHTML });
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}; renderCreateScope()', sandbox);
    out.noBase = { hidden: element("create-scope").hidden, html: element("create-scope").innerHTML };
    base.value = "angry";
    only("mouth");
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    await settle();
    out.faces = seen.faces.slice();
    out.on = { overlay: overlay(), status: element("create-status").textContent, scope: vm.runInContext("createScope()", sandbox),
               area: vm.runInContext("createArea()", sandbox) };
    // a box drawn over the eyes (60% of their box): the eyes' chip lit by it while it is dragged, and after
    const pointer = (what, p, hit) => vm.runInContext("areaPointer", sandbox)(what, p, hit);
    pointer("down", [300, 170], null); pointer("move", [360, 230], null);
    out.dragging = element("create-scope").innerHTML;
    pointer("up", [360, 230], null);
    out.chips = element("create-scope").innerHTML;
    out.drawn = overlay();
    out.scope = vm.runInContext("createScope()", sandbox);
    out.area = vm.runInContext("createArea()", sandbox);
    element("create-request").value = "눈에 반짝";
    await vm.runInContext("makeMotion()", sandbox);
    await idle();
    out.make = seen.posts[seen.posts.length - 1];
    await settle();
    // the draft made is played, the box kept over it (still to drag, still going with the next make)
    out.afterMake = { played: seen.played, overlay: overlay(), area: vm.runInContext("createArea()", sandbox),
                      status: element("create-status").textContent };
    // the plan asked with it; the card's boxes over the preview while it is open, the area's again once it closes
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    out.planBody = seen.plans[0];
    out.card = overlay();
    vm.runInContext("closePlan()", sandbox);
    out.afterCard = overlay();
    // the box's corner pulled: the area follows
    pointer("down", [360, 230], { act: "corner", corner: "se" }); pointer("move", [420, 290], null); pointer("up", [420, 290], null);
    out.pulled = vm.runInContext("createArea()", sandbox);
    pointer("down", [420, 290], { act: "corner", corner: "se" }); pointer("move", [360, 230], null); pointer("up", [360, 230], null);
    // another avatar: its parts asked, the chips the box covers on it
    vm.runInContext('selection = {faceexpression: "faceexpression002-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    out.asking = vm.runInContext("createScope()", sandbox);  // (its parts not come yet: the last ones kept)
    releaseFace();
    await settle();
    out.faces2 = seen.faces.slice();
    out.chips2 = element("create-scope").innerHTML;
    out.scope2 = vm.runInContext("createScope()", sandbox);
    // off: no box, no area, the chips as picked
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    out.off = { overlay: overlay(), area: vm.runInContext("createArea()", sandbox), scope: vm.runInContext("createScope()", sandbox),
                chips: element("create-scope").innerHTML };
    await vm.runInContext("makeMotion()", sandbox);
    await idle();
    out.offMake = seen.posts[seen.posts.length - 1];
    // no base: the parts ticked and the box's all the same, the new graphics' place
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    await settle();
    pointer("down", [300, 170], null); pointer("move", [360, 230], null); pointer("up", [360, 230], null);
    base.value = "";
    vm.runInContext("renderCreateScope()", sandbox);
    out.scratchChips = element("create-scope").innerHTML;
    await vm.runInContext("makeMotion()", sandbox);
    await idle();
    out.scratchMake = seen.posts[seen.posts.length - 1];
    vm.runInContext(`createDrafts.push({v: 9, draftId: "d9", request: "x", base: "angry", area: {anchor: "spot", box: [-1, -1, 1, 1]}});
      renderCreateHistory()`, sandbox);
    out.history = element("create-history").innerHTML;
  } else if (scenario === "area-more") {
    const base = selectLike(element("create-base"), ["", "angry"]);
    const scope = () => vm.runInContext("createScope()", sandbox);
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}; renderCreateScope()', sandbox);
    // on with every part ticked (no base, then a base): the whole motion all the same; a box drawn only seats the new
    // graphics; off, the same
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    await settle();
    base.value = "angry";
    vm.runInContext("renderCreateScope()", sandbox);
    out.baseLater = scope();
    const pointer = (what, p, hit) => vm.runInContext("areaPointer", sandbox)(what, p, hit);
    pointer("down", [300, 170], null); pointer("move", [360, 230], null); pointer("up", [360, 230], null);
    out.allDrawn = { scope: scope(), area: vm.runInContext("createArea()", sandbox), status: element("create-status").textContent,
                     html: element("create-scope").innerHTML };
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    out.offBack = scope();
    // a box dragged past the canvas: cut to it; one left with no width is not kept
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    await settle();
    pointer("down", [500, 700], null); pointer("move", [900, 1000], null); pointer("up", [900, 1000], null);
    out.cut = vm.runInContext("createArea()", sandbox);
    pointer("down", [600, 800], null); pointer("move", [700, 900], null); pointer("up", [700, 900], null);
    out.outside = vm.runInContext("createArea()", sandbox);
    // an avatar whose parts cannot be had, then another: the failure is not said of it
    vm.runInContext('selection = {faceexpression: "faceexpression003-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    out.failed = element("create-status").textContent;
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    out.other = element("create-status").textContent;
  } else if (scenario === "mark") {
    const base = selectLike(element("create-base"), ["", "angry"]);
    const marks = selectLike(element("create-mark"), [], { replaced: true });
    const overlay = () => ({ hidden: element("brief-overlay").hidden, html: element("brief-overlay").innerHTML });
    // the px box the mark is drawn in on the overlay (its group's translate and scale over its shapes' extent), null
    // when it is not drawn
    const drawn = () => {
      const m = /<g class="mark-pick"[^>]*transform="translate\(([-\d.]+) ([-\d.]+)\) scale\(([-\d.]+)\)"/.exec(element("brief-overlay").innerHTML);
      if (!m) return null;
      const [x, y, k] = m.slice(1).map(Number), e = vm.runInContext("markExtent", sandbox)(ANGER);
      return [x + e[0] * k, y + e[1] * k, x + e[2] * k, y + e[3] * k];
    };
    const pick = (m) => { marks.value = m; element("create-mark").onchange(); };
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}; renderCreateMark()', sandbox);
    out.before = marks.options();
    await vm.runInContext("showCreateDraft()", sandbox);  // (the maker opened: the avatar's face asked, its marks)
    await settle();
    out.options = marks.options();
    out.idle = overlay();
    only("mouth");  // (no base yet: the preview at rest, the mark drawn over it; a base chosen would play)
    out.listBefore = element("create-scope").innerHTML;
    pick("anger");
    await settle();
    out.chips = element("create-scope").innerHTML;
    out.scope = vm.runInContext("createScope()", sandbox);
    out.shown = overlay();
    out.drawn = drawn();
    // in 「사용자 설정」's box: fitted to it, in its middle
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    await settle();
    const pointer = (what, p, hit) => vm.runInContext("areaPointer", sandbox)(what, p, hit);
    pointer("down", [300, 170], null); pointer("move", [360, 230], null); pointer("up", [360, 230], null);
    out.boxed = { drawn: drawn(), html: overlay().html, scope: vm.runInContext("createScope()", sandbox) };
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    await settle();
    base.value = "angry";
    element("create-request").value = "빠직을 더 크게";
    await vm.runInContext("makeMotion()", sandbox);
    await idle();
    out.make = seen.posts[seen.posts.length - 1];
    // a draft played: the still mark not over it (the draft plays its own)
    await settle();
    out.overDraft = { played: seen.played, overlay: overlay() };
    // 연출안 받기 and its 이대로 만들기 (the mark of the 기호 칸); the card's preview at rest
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    out.planBody = seen.plans[seen.plans.length - 1];
    act({ act: "way", ask: "0", way: "skip" });
    await act({ act: "make" });
    await idle();
    out.cardMake = seen.posts[seen.posts.length - 1];
    // no draft shown with the base chosen: the base plays (it plays its own mark: the still one not drawn over it)
    vm.runInContext("createShown = 0", sandbox);
    const playedBefore = seen.played;
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    out.basePlays = { played: seen.played - playedBefore, overlay: overlay(), status: element("create-status").textContent };
    // no draft and no base: at rest, the mark drawn again
    base.value = "";
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    out.atRest = overlay();
    base.value = "angry";
    // no base: the chip beside 「사용자 설정」, the make with the mark and no scope
    base.value = "";
    vm.runInContext("renderCreateScope()", sandbox);
    out.noBase = element("create-scope").innerHTML;
    await vm.runInContext("makeMotion()", sandbox);
    await idle();
    out.scratchMake = seen.posts[seen.posts.length - 1];
    // 선택 안 함: the chip, the scope's graphic, the drawing and the body's mark gone
    base.value = "angry";
    pick("");
    await settle();
    out.off = { chips: element("create-scope").innerHTML, scope: vm.runInContext("createScope()", sandbox), overlay: overlay(),
                body: vm.runInContext('createBody({request: "x", style: "reuse", base: "angry", scope: createScope(), mark: createMark})', sandbox) };
    vm.runInContext(`createDrafts.push({v: 9, draftId: "d9", request: "x", base: "angry", mark: "anger"}); renderCreateHistory()`, sandbox);
    out.history = element("create-history").innerHTML;
  } else if (scenario === "mark-continue") {
    const base = selectLike(element("create-base"), ["", "sad", "angry"]);
    const marks = selectLike(element("create-mark"), [], { replaced: true });
    // (chip: the graphic of the mark in the scope sent, with only the mouth ticked)
    const state = () => ({ mark: marks.value, disabled: marks.disabled,
                           chip: vm.runInContext("createScope()", sandbox).parts.find((p) => p.startsWith("graphic:"))?.slice(8) ?? null });
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    only("mouth");
    base.value = "sad";
    marks.value = "exclaim";
    element("create-mark").onchange();
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "a", base: "angry", mark: "anger", graphics: []},
                                       {v: 2, draftId: "d2", request: "b", base: "angry", mark: null, graphics: []});`, sandbox);
    out.start = state();
    vm.runInContext("continueDraft(1)", sandbox);
    out.continuing = state();
    element("create-request").value = "더 천천히";
    await vm.runInContext("makeMotion()", sandbox);
    out.make = seen.posts[seen.posts.length - 1];
    await idle();
    out.afterMake = { ...state(), base: base.value };  // (taken: what the designer had, back)
    // from one draft to another, then ✕: what the designer had before the first
    vm.runInContext("continueDraft(1)", sandbox);
    vm.runInContext("continueDraft(2)", sandbox);
    out.second = state();
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    out.plan = seen.plans[seen.plans.length - 1];
    vm.runInContext("closePlan(); clearContinuing()", sandbox);
    out.cleared = state();
  } else if (scenario === "mark-fail") {
    const marks = selectLike(element("create-mark"), [], { replaced: true });
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression003-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    out.failed = { options: marks.options(), title: element("create-mark").title };
    vm.runInContext('selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    out.had = { options: marks.options().length, title: element("create-mark").title };
  } else if (scenario === "mark-card") {
    selectLike(element("create-base"), ["", "angry"]);
    selectLike(element("create-mark"), [], { replaced: true });
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    // 빠직 in the 기호 칸, and a plan with its graphic at its own size, 1 r right of the spot (with the fire and a note)
    vm.runInContext('setCreateMark("anger")', sandbox);
    const withAnger = (g) => `const g = (name, kind, anchor, at, box, size) => ({name, what: name, kind, anchor, at, box, size,
        move: "stay", count: 1, stages: [0, 3], picked: 0, candidates: [{label: "하나", about: "", pieces: [FLAME(0)]}]});
      r.plan.graphics = [g("note", "mark", "spot", [0, 0], [0, 0, 0, 0], "mark"), r.plan.graphics[0], ${g}];
      r.plan.items.push({...r.plan.items[4], id: "anger_g", title: "빠직", graphic: "anger"},
                        {...r.plan.items[4], id: "note_g", title: "음표", graphic: "note"});
      r.fresh = ["note", "rocketfire", "anger"];`;
    openCard(withAnger('g("anger", "mark", "spot", [1, 0.3], [0, 0, 0, 0], "own")'));
    out.card = card();
    out.overlay = element("brief-overlay").innerHTML;
    out.items = vm.runInContext("overlayItems(createPlan.plan, createPlan.face, createPlan.fresh, briefOwnSizes(createPlan))", sandbox);
    out.extent = vm.runInContext("markExtent", sandbox)(ANGER);
    // its size 「기호만큼」, then 「머리만큼」 (a plan's size is the AI's: set here as a refine would bring it)
    const size = (s) => { vm.runInContext(`createPlan.plan.graphics[2].size = "${s}"; renderBriefOverlay()`, sandbox); return element("brief-overlay").innerHTML; };
    out.marked = size("mark");
    out.head = size("head");
    // asked with 「사용자 설정」's box: 빠직 an effect whose box is the area (6 r square around the spot)
    openCard(withAnger('g("anger", "effect", "spot", [0, 0], [-3, -3, 3, 3], "mark")'));
    out.boxCard = card();
    out.boxOverlay = element("brief-overlay").innerHTML;
  } else if (scenario === "import-base") {
    sandbox.document.createElement = groupMaker;
    const base = groupedSelect(element("create-base"), [""]);
    const state = () => ({ value: base.value, disabled: base.disabled, options: base.options(), groups: base.groups() });
    const last = () => seen.toasts[seen.toasts.length - 1];
    const imported = async () => { await settle(); while (vm.runInContext("createImporting", sandbox)) await settle(); };
    vm.runInContext('manifest = {motions: {wave: {}}}', sandbox);
    vm.runInContext("renderCreateBase()", sandbox);
    out.start = state();
    // the button opens the file box; the file picked is taken in (the box emptied so the same file can be picked again)
    element("btn-create-import").onclick();
    out.clicks = seen.clicks.filter((id) => id === "create-import-file");
    importAnswer = { base: "import:abc", label: "불꽃", known: false, frames: 60 };
    const input = { files: [fileOf("fire.json", '{"v":"5.7.0","nm":"fire","w":10,"h":10}')], value: "C:/fire.json" };
    element("create-import-file").onchange({ target: input });
    await imported();
    out.input = input.value;
    out.sent = seen.imports.slice();
    out.imported = { ...state(), toast: last(), imports: vm.runInContext("[...createImports]", sandbox) };
    // the make goes with it, and the draft's row names it
    element("create-request").value = "더 세게";
    await vm.runInContext("makeMotion()", sandbox);
    await idle();
    out.make = seen.posts[seen.posts.length - 1];
    vm.runInContext("renderCreateHistory()", sandbox);
    out.history = /베이스 가져옴: 불꽃/.test(element("create-history").innerHTML);
    // the list made anew (a motion saved, the manifest read again) keeps it picked
    vm.runInContext("renderCreateBase()", sandbox);
    out.kept = state();
    // the same motion already in the studio: only picked, nothing added
    importAnswer = { base: "wave", label: "손 흔들기", known: true };
    await vm.runInContext("importLottie", sandbox)(fileOf("wave.json", '{"v":"5.7.0"}'));
    out.known = { ...state(), toast: last(), imports: vm.runInContext("[...createImports]", sandbox) };
    // going on from a draft: a base taken in ends it (the box would be fixed to the draft's)
    vm.runInContext("continueDraft(1)", sandbox);
    out.chipBefore = element("create-continue").hidden;
    importAnswer = { base: "import:def", label: "물방울", known: false, frames: 30 };
    await vm.runInContext("importLottie", sandbox)(fileOf("drop.json", '{"v":"5.7.0"}'));
    out.afterChip = { chip: element("create-continue").hidden, value: base.value, disabled: base.disabled };
    // the same file taken in once more is the same option, not a second one
    await vm.runInContext("importLottie", sandbox)(fileOf("drop.json", '{"v":"5.7.0"}'));
    out.twice = state().options.filter(([v]) => v === "import:def").length;
  } else if (scenario === "import-reference") {
    const frame = (n) => ({ mediaType: "image/png", data: `RAMA${n}`, name: `fire.json ${["¼", "½", "¾"][n]}`, url: `data:image/png;base64,RAMA${n}` });
    let drawn = [], broken = false;
    sandbox.lottieFrames = async (data, at, label) => {
      seen.frames.push({ at, label, nm: data.nm });
      if (broken) throw new Error("no lottie");
      return drawn;
    };
    const take = () => vm.runInContext("importLottie", sandbox)(fileOf("fire.json", '{"nm":"fire","w":10,"h":10,"ip":0,"op":30}'));
    const names = () => vm.runInContext("createImages.map((im) => im.name)", sandbox);
    const last = () => seen.toasts[seen.toasts.length - 1];
    const attach = (n) => vm.runInContext(`createImages.splice(0); for (let i = 0; i < ${n}; i++)
      createImages.push({mediaType: "image/png", data: "QUJD", name: "mine" + i + ".png", url: "data:image/png;base64,QUJD"});
      renderCreateImage()`, sandbox);
    importAnswer = { reference: true, label: "fire" };
    drawn = [frame(0), frame(1), frame(2)];
    await take();  // (room for all three)
    out.all = { names: names(), toast: last(), calls: seen.frames.slice(), base: element("create-base").value };
    attach(1);
    await take();  // (one place taken: two of the three scenes, and why)
    out.two = { names: names(), toast: last(), button: element("btn-create-image").textContent };
    attach(3);
    const calls = seen.frames.length;
    await take();  // (no place left: nothing drawn)
    out.full = { names: names(), toast: last(), drawn: seen.frames.length - calls };
    attach(0);
    drawn = [];
    await take();  // (no scene could be drawn)
    out.none = { names: names(), toast: last() };
    broken = true;
    await take();  // (the drawing failed as a whole)
    out.broken = { names: names(), toast: last() };
    out.sent = seen.imports.length;
  } else if (scenario === "import-errors") {
    sandbox.document.createElement = groupMaker;
    const base = groupedSelect(element("create-base"), [""]);
    const last = () => seen.toasts[seen.toasts.length - 1];
    const take = (file) => vm.runInContext("importLottie", sandbox)(file);
    await take(fileOf("big.json", "{}", { size: 24 * 1024 * 1024 + 1 }));
    out.big = { toast: last(), sent: seen.imports.length };
    await take(fileOf("x.json", "not json {"));
    out.notJson = { toast: last(), sent: seen.imports.length };
    importAnswer = Object.assign(new Error("Lottie의 모션 표식을 읽을 수 없습니다"), { status: 400 });
    await take(fileOf("bad.json", '{"v":"5.7.0"}'));
    out.refused = { toast: last(), sent: seen.imports.length, imports: vm.runInContext("createImports.size", sandbox), base: base.value };
    importAnswer = { base: "import:abc", label: "불꽃", known: false, frames: 60 };
    await take(fileOf("ok.json", '{"v":"5.7.0"}'));  // (after a failure the next one goes: nothing is left busy)
    out.after = { base: base.value, button: { disabled: element("btn-create-import").disabled, text: element("btn-create-import").textContent } };
  } else if (scenario === "drop-json") {
    sandbox.document.createElement = groupMaker;
    const base = groupedSelect(element("create-base"), [""]);
    sandbox.lottieFrames = async () => [];
    importAnswer = { base: "import:abc", label: "불꽃", known: false, frames: 60 };
    // (the maker's drop zone is two columns: the request one in the middle, the base one on the right)
    const inRequest = {}, inSide = {}, elsewhere = {};
    element("create-request-col").contains = (t) => t === inRequest;
    element("create-side-col").contains = (t) => t === inSide;
    const drop = (files, target = inRequest) => element("panel-create").handlers.drop({ dataTransfer: { types: ["Files"], files }, target, preventDefault() {} });
    const imported = async () => { await settle(); while (vm.runInContext("createImporting", sandbox)) await settle(); };
    drop([fileOf("a.png", "", { type: "image/png", size: 10 }), fileOf("fire.json", '{"nm":"fire"}'),
          fileOf("other.json", '{"nm":"other"}'), fileOf("note.txt", "x", { type: "text/plain" })]);
    await imported();
    out.mixed = { names: vm.runInContext("createImages.map((im) => im.name)", sandbox), sent: seen.imports.map((b) => b.lottie.nm),
                  base: base.value, toasts: seen.toasts.slice() };
    // a file with no .json in its name but the type of one is a Lottie too (dropped on the base column this time);
    // a drop with images only imports nothing
    drop([fileOf("lottie-export", '{"nm":"typed"}', { type: "application/json" })], inSide);
    await imported();
    drop([fileOf("b.png", "", { type: "image/png", size: 10 })]);
    await imported();
    out.more = { sent: seen.imports.map((b) => b.lottie.nm), images: vm.runInContext("createImages.length", sandbox) };
    // a drop outside both columns takes nothing in (it is only kept from opening in the tab)
    let prevented = 0;
    element("panel-create").handlers.drop({ dataTransfer: { types: ["Files"], files: [fileOf("c.png", "", { type: "image/png", size: 10 }),
      fileOf("late.json", '{"nm":"late"}')] }, target: elsewhere, preventDefault() { prevented++; } });
    await imported();
    out.elsewhere = { sent: seen.imports.map((b) => b.lottie.nm), images: vm.runInContext("createImages.length", sandbox), prevented };
    // both columns light while a file is dragged over them; one count for the two, so going from one into the other
    // keeps the light on, and a drag that holds no file lights nothing
    const lit = { "create-request-col": false, "create-side-col": false };
    for (const id of ["create-request-col", "create-side-col"]) element(id).classList.toggle = (cls, on) => { lit[id] = cls === "dropping" && on; };
    const drag = (id, type, types = ["Files"]) => element(id).handlers[type]({ dataTransfer: { types } });
    const state = () => [lit["create-request-col"], lit["create-side-col"]];
    drag("create-request-col", "dragenter", ["text/plain"]);
    out.lit = { text: state() };
    drag("create-request-col", "dragenter");
    out.lit.entered = state();
    drag("create-side-col", "dragenter");
    drag("create-request-col", "dragleave");
    out.lit.intoOther = state();
    drag("create-side-col", "dragleave");
    out.lit.left = state();
    drag("create-side-col", "dragenter");
    element("panel-create").handlers.drop({ dataTransfer: { types: ["Files"], files: [] }, target: elsewhere, preventDefault() {} });
    out.lit.dropped = state();
  } else if (scenario === "export-draft") {
    const button = () => ({ disabled: element("btn-create-export").disabled, text: element("btn-create-export").textContent });
    const last = () => seen.toasts[seen.toasts.length - 1];
    const animated = [];
    sandbox.lottie.loadAnimation = (opts) => {
      animated.push(opts.animationData);
      seen.played += 1;
      return { setSpeed() {}, addEventListener() {}, currentFrame: 0 };
    };
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    vm.runInContext("renderCreateHistory()", sandbox);
    const gifButton = () => ({ disabled: element("btn-create-gif").disabled, text: element("btn-create-gif").textContent });
    out.noDraft = button();
    out.gifNoDraft = gifButton();
    await vm.runInContext("exportDraft()", sandbox);
    await vm.runInContext("exportGif()", sandbox);
    out.noDraftPosts = seen.exports.length + seen.gifs.length;
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "x", base: null}); createShown = 1; renderCreateHistory()`, sandbox);
    out.withDraft = button();
    out.gifWithDraft = gifButton();
    // the draft played first: its preview is in the cache, and the export takes that one (no second ask)
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    out.asked = seen.previews;
    const cached = vm.runInContext("[...createPreviews.values()][0].lottie", sandbox);
    out.playedACopy = animated.length === 1 && animated[0] !== cached && JSON.stringify(animated[0]) === JSON.stringify(cached);
    let go;
    exportGate = new Promise((r) => { go = r; });
    const going = vm.runInContext("exportDraft()", sandbox);
    await settle();
    out.whileGoing = button();
    await vm.runInContext("exportDraft()", sandbox);  // (pressed again meanwhile: nothing more is sent)
    out.postsWhileGoing = seen.exports.length;
    go();
    await going;
    exportGate = null;
    out.done = { button: button(), toast: last(), note: seen.notes[seen.notes.length - 1] ?? null, post: seen.exports[0],
                 previews: seen.previews };
    // the cache is not there (another avatar): the preview is asked for, then exported
    vm.runInContext("createPreviews.clear()", sandbox);
    await vm.runInContext("exportDraft()", sandbox);
    out.askedAgain = { previews: seen.previews, posts: seen.exports.length };
    exportFails = true;
    await vm.runInContext("exportDraft()", sandbox);
    out.failed = { toast: last(), button: button(), notes: seen.notes.length };
    exportFails = false;
    // 「GIF로 내보내기」: the same preview, sent to its own endpoint (no draft id: the GIF carries no motion), both buttons shut while it goes
    const luckyPosts = seen.exports.length, luckyPreviews = seen.previews;
    exportGate = new Promise((r) => { go = r; });
    const goingGif = vm.runInContext("exportGif()", sandbox);
    await settle();
    out.gifWhileGoing = { gif: gifButton(), lottie: button() };
    await vm.runInContext("exportDraft()", sandbox);  // (pressed meanwhile: nothing is sent)
    await vm.runInContext("exportGif()", sandbox);
    out.gifPostsWhileGoing = { gifs: seen.gifs.length, lottie: seen.exports.length - luckyPosts };
    go();
    await goingGif;
    exportGate = null;
    out.gifDone = { post: seen.gifs[0], toast: last(), note: seen.notes[seen.notes.length - 1] ?? null, gif: gifButton(),
                    lottie: button(), previews: seen.previews - luckyPreviews };
    exportFails = true;
    await vm.runInContext("exportGif()", sandbox);
    out.gifFailed = { toast: last(), gif: gifButton(), lottie: button(), gifs: seen.gifs.length };
    exportFails = false;
    // a face that has no motions cannot be exported (the preview is not made for it either)
    sandbox.selectedItemId = () => "faceexpression009-01";
    const posts = seen.exports.length + seen.gifs.length;
    await vm.runInContext("exportDraft()", sandbox);
    await vm.runInContext("exportGif()", sandbox);
    out.noFace = { toast: last(), posts: seen.exports.length + seen.gifs.length - posts };
  } else if (scenario === "save-new-name") {
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "fire", base: null}); createShown = 1`, sandbox);
    answers.push("u_fire", "불꽃", "동작", "u_fire2");  // (the name, the label, the kind; then another name once it is refused)
    await vm.runInContext("saveDraft()", sandbox);
    out.saves = seen.saves.slice();
    out.confirms = seen.confirms;
    out.left = answers.length;
    out.draft = vm.runInContext("({savedAs: createDrafts[0].savedAs, label: createDrafts[0].label})", sandbox);
    // cancelled at the second question: no more POSTs, nothing saved
    vm.runInContext(`createDrafts.push({v: 2, draftId: "d2", request: "fire two", base: null}); createShown = 2`, sandbox);
    answers.push("u_fire", "불꽃", "동작", null);
    const before = seen.saves.length;
    await vm.runInContext("saveDraft()", sandbox);
    out.cancelled = { posts: seen.saves.length - before, savedAs: vm.runInContext("createDrafts[1].savedAs ?? null", sandbox), confirms: seen.confirms };
    // saved again: the name asked first is the one suggested for the draft (the name of the save before is taken, as a motion
    // kept is never written over), the label asked with the length a Lottie's marker may carry, a long name cut to it when
    // the label is left blank
    out.firstAsks = seen.asks.slice(0, 3);
    vm.runInContext("createShown = 1", sandbox);
    answers.push("u_fire_b", "   ", "동작");
    const asked = seen.asks.length, posted = seen.saves.length;
    await vm.runInContext("saveDraft()", sandbox);
    out.resave = { asks: seen.asks.slice(asked), saved: seen.saves.slice(posted), savedAs: vm.runInContext("createDrafts[0].savedAs", sandbox) };
    vm.runInContext(`createDrafts.push({v: 4, draftId: "d4", request: "x", base: null}); createShown = 4`, sandbox);
    answers.push("u_" + "a".repeat(40), "", "동작");
    await vm.runInContext("saveDraft()", sandbox);
    out.longName = seen.saves[seen.saves.length - 1];
  } else if (scenario === "edit-motion") {
    sandbox.setMode = (m) => { vm.runInContext(`mode = ${JSON.stringify(m)}`, sandbox); };
    const base = selectLike(element("create-base"), ["", "sad", "wave", "angry"]);
    const marks = selectLike(element("create-mark"), [], { replaced: true });
    const state = () => ({ mode: vm.runInContext("mode", sandbox), base: base.value, baseDisabled: base.disabled, mark: marks.value,
                           createMark: vm.runInContext("createMark", sandbox), request: element("create-request").value,
                           chip: element("create-continue").hidden, card: element("create-plan").hidden,
                           plan: vm.runInContext("createPlan === null", sandbox), parts: vm.runInContext("createScope()", sandbox).parts,
                           focus: seen.focused.filter((id) => id === "create-request").length });
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);  // (the maker's marks come with the avatar's face)
    await settle();
    // the maker as it was left: a base, a mark, one part, a request; the designer is in the 모션 tab
    base.value = "sad";
    marks.value = "anger";
    element("create-mark").onchange();
    only("mouth");
    element("create-request").value = "빠직을 더 크게";
    vm.runInContext('mode = "motion"', sandbox);
    out.before = state();
    vm.runInContext('editMotion("wave")', sandbox);
    out.after = state();
    // going on from a draft with its card open: both end, the base box is free
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "sad", style: "reuse", mode: "fake", graphics: [],
                                       plan: PLAN()}); continueDraft(1)`, sandbox);
    out.continuing = state();
    vm.runInContext('mode = "motion"; editMotion("wave")', sandbox);
    out.fromDraft = state();
    // a make going: the maker opens all the same (its buttons show the make going)
    vm.runInContext('mode = "motion"; createJob = {id: "j", state: "running", total: 1, done: 0, message: ""}; createJobKind = "create"', sandbox);
    vm.runInContext('editMotion("sad")', sandbox);
    out.busy = { ...state(), buttons: makeButtons() };
    vm.runInContext("createJob = null", sandbox);
    await settle();
    // a motion that plays a mark: its mark picked in the 기호 box (asked of the server), drawn on the preview
    vm.runInContext('mode = "motion"; editMotion("angry")', sandbox);
    await settle();
    out.withMark = { ...state(), asked: seen.baseMarks.at(-1), overlay: element("brief-overlay").innerHTML.includes("mark-pick"),
                     preview: seen.previews.at(-1), previews: seen.previews.slice(-2), playing: vm.runInContext("createPlaying", sandbox),
                     autoplay: seen.autoplay.at(-1), button: element("btn-play").textContent,
                     status: element("create-status").textContent, shown: vm.runInContext("createShown", sandbox) };
    // the mark box changed by hand before the answer comes: left as the designer set it
    vm.runInContext('mode = "motion"; editMotion("angry"); setCreateMark("exclaim")', sandbox);
    await settle();
    out.byHand = state();
  } else if (scenario === "open-new") {
    // the '+' card after 편집 left the maker on a base: everything starts anew
    // (main.js's setMode draws the maker anew when it opens: its preview shown as it says, renderCreate)
    sandbox.setMode = (m) => { vm.runInContext(`mode = ${JSON.stringify(m)}; if (mode === "create") showCreateDraft();`, sandbox); };
    const base = selectLike(element("create-base"), ["", "sad", "angry"]);
    const marks = selectLike(element("create-mark"), [], { replaced: true });
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "sad", style: "reuse", mode: "fake", graphics: [],
                                       mark: "anger", plan: PLAN()})`, sandbox);
    vm.runInContext('mode = "motion"; editMotion("angry")', sandbox);
    await settle();
    marks.value = "anger"; element("create-mark").onchange();
    only("mouth");
    vm.runInContext('scopeAct({area: "1"})', sandbox);
    await settle();
    element("create-request").value = "빠직을 더 크게";
    vm.runInContext('createImages.push({mediaType: "image/png", data: "QUJD", name: "a.png", url: "data:x"}); createShown = 1', sandbox);
    vm.runInContext("continueDraft(1)", sandbox);
    const state = () => ({ mode: vm.runInContext("mode", sandbox), base: base.value, mark: vm.runInContext("createMark", sandbox),
      request: element("create-request").value, images: vm.runInContext("createImages.length", sandbox),
      scope: vm.runInContext("createScope()", sandbox), area: vm.runInContext("createAreaOn", sandbox),
      shown: vm.runInContext("createShown", sandbox), chip: element("create-continue").hidden,
      card: vm.runInContext("createPlan === null", sandbox), drafts: vm.runInContext("createDrafts.length", sandbox),
      playing: vm.runInContext("createPlaying", sandbox) });
    out.before = state();
    vm.runInContext('mode = "motion"; openCreate()', sandbox);
    await settle();
    out.after = state();
  } else if (scenario === "continue-play") {
    selectLike(element("create-base"), ["", "angry"]);
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    vm.runInContext("renderCreateHistory()", sandbox);
    const playBtn = element("btn-create-play");
    out.none = { disabled: playBtn.disabled };
    playBtn.onclick();  // (no draft shown: nothing)
    await settle();
    out.none.previews = (seen.previews || []).length;
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse", mode: "fake",
                                        graphics: [], plan: PLAN()},
                                       {v: 2, draftId: "d2", request: "더", base: "angry", style: "reuse", mode: "fake", graphics: []});`,
                    sandbox);
    const state = () => ({ shown: vm.runInContext("createShown", sandbox), playing: vm.runInContext("createPlaying", sandbox),
      holds: vm.runInContext("planHoldsPreview()", sandbox), overlay: element("brief-overlay").hidden,
      card: vm.runInContext("createPlan !== null", sandbox), play: playBtn.disabled, last: (seen.previews || []).at(-1)?.draftId ?? null,
      status: element("create-status").textContent, lit: vm.runInContext("createPlan?.picked ?? null", sandbox) });
    // 이어서 고치기 of a draft with no plan: no card, that draft shown and played
    vm.runInContext("continueDraft(2)", sandbox);
    await settle();
    out.noPlan = state();
    // of a draft with a plan: its own card (no new graphics to place), the draft played under it, no boxes over it
    vm.runInContext("continueDraft(1)", sandbox);
    await settle();
    out.own = state();
    // a card with new graphics to place: the avatar at rest, its boxes drawn
    const stills = seen.stills;
    openCard();
    await settle();
    out.fresh = { ...state(), stilled: seen.stills > stills };
    // 「모션 재생」: the draft shown played from the start under the card, its boxes not drawn
    let played = seen.played;
    playBtn.onclick();
    await settle();
    out.replay = { ...state(), started: seen.played - played, autoplay: seen.autoplay.at(-1) };
    // another version picked in 이력 and played
    vm.runInContext("createShown = 2; renderCreateHistory()", sandbox);
    playBtn.onclick();
    await settle();
    out.other = state();
    // 「프리뷰에서 고르기」 needs the boxes: the card's view again
    act({ act: "pick", g: "0" });
    await settle();
    out.picked = state();
    // pressed again and a new card opened: the card's view again too
    playBtn.onclick();
    await settle();
    openCard();
    await settle();
    out.reopened = state();
    // pressed with no card: the draft shown played again from the start
    vm.runInContext("closePlan()", sandbox);
    await settle();
    played = seen.played;
    playBtn.onclick();
    await settle();
    out.noCard = { ...state(), started: seen.played - played };
  } else if (scenario === "continue-diff") {
    selectLike(element("create-base"), ["", "angry"]);
    // v1 made from a plan: the face taken out, the head's other dot, a comment on the fire
    vm.runInContext(`mode = "create"; selection = {faceexpression: "faceexpression001-01"};
      var left = PLAN(); left.items[1].removed = true; left.items[3].options.list.forEach((o) => { o.on = o.id === "front"; });
      left.graphics[0].picked = 2;
      createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse", mode: "fake", graphics: [],
                         plan: left});`, sandbox);
    // the AI's answer: the head kept as it was, the body's shake on, the fire drawn 2 at a time, a new sparkle, the
    // face as it was (its removal is the designer's: not in the answer, carried over), the stages as they were
    planAnswer = () => {
      const r = PLAN_RESULT();
      r.fresh = [];
      r.plan.items[3].options.list.forEach((o) => { o.on = o.id === "front"; });
      r.plan.items[2].options.list[2].on = true;
      r.plan.graphics[0].count = 2;
      r.plan.items.push(ITEM("sparkle", "eyes", "<b>반짝</b> 눈", { parts: ["eyes"] }));
      return r;
    };
    vm.runInContext("continueDraft(1)", sandbox);
    // the own card as the designer leaves it: a comment on the fire
    act({ act: "comment", item: "fire" }, { value: "불꽃을 더 크게" });
    element("create-request").value = "불꽃을 더 크게, 몸은 부르르";
    const was = seen.confirms;
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    await settle();
    out.confirms = seen.confirms - was;
    const sent = seen.plans.at(-1);
    out.sent = { fromDraft: sent.fromDraft, planRequest: sent.planRequest, request: sent.request,
                 fire: sent.plan.items.find((i) => i.id === "fire").comment, face: sent.plan.items[1].removed };
    out.card = card();
    const kept = () => vm.runInContext(`({own: createPlan.own, folded: [...createPlan.folded], diff: [...createPlan.diff],
      face: createPlan.plan.items.find((i) => i.id === "face").removed, firePicked: createPlan.plan.graphics[0].picked,
      edited: planEdited(createPlan)})`, sandbox);
    out.state = kept();
    out.yellow = card().split('class="plan-item changed').length - 1;
    out.playing = { holds: vm.runInContext("planHoldsPreview()", sandbox), shown: vm.runInContext("createShown", sandbox) };
    // asked again from that card (its own plan sent now: the draft's card is closed), the stages changed this time
    planAnswer = () => { const r = PLAN_RESULT(); r.fresh = []; r.plan.stages[0].to = 10; r.plan.stages[1].from = 10; return r; };
    element("create-request").value = "더 빨리 터지게";
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    out.second = { sent: seen.plans.at(-1).planRequest, plan: !!seen.plans.at(-1).plan, ...kept(),
                   yellow: card().split('class="plan-item changed').length - 1 };
    // not going on from a draft: no plan sent, nothing marked or folded
    vm.runInContext("clearContinuing(); closePlan()", sandbox);
    planAnswer = null;
    element("create-request").value = "불꽃";
    await vm.runInContext("askPlan()", sandbox);
    await idle();
    out.fresh = { plan: "plan" in seen.plans.at(-1), folded: vm.runInContext("createPlan.folded.size", sandbox),
                  diff: vm.runInContext("createPlan.diff.size", sandbox) };
  } else if (scenario === "history-list") {
    vm.runInContext('mode = "history"', sandbox);
    historyAnswer = HISTORY();
    await vm.runInContext("renderHistoryTab()", sandbox);
    out.html = element("history-list").innerHTML;
    out.kept = element("history-kept").textContent;
    out.status = element("history-status").textContent;
    vm.runInContext('historyAct({fold: "0"})', sandbox);
    out.unfolded = element("history-list").innerHTML;
    out.focused = [...seen.focused];  // (the ▸ found again in the list drawn anew: history-list:q here)
    vm.runInContext('historyAct({fold: "0"})', sandbox);
    out.folded = element("history-list").innerHTML;
    historyAnswer = { works: [], kept: 50 };
    await vm.runInContext("renderHistoryTab()", sandbox);
    out.empty = element("history-list").innerHTML;
    // the list could not be read: said in the list, a server without the list (404) asked to be started again
    historyAnswer = Object.assign(new Error("unknown endpoint"), { status: 404 });
    await vm.runInContext("renderHistoryTab()", sandbox);
    out.old = element("history-list").innerHTML;
    historyAnswer = Object.assign(new Error("<b>디스크</b> 오류"), { status: 500 });
    await vm.runInContext("renderHistoryTab()", sandbox);
    out.failed = element("history-list").innerHTML;
    seen.lists -= 2;  // (the two failed reads are not the tab's openings counted below)
    out.lists = seen.lists;
    vm.runInContext("SERVER = false", sandbox);
    await vm.runInContext("renderHistoryTab()", sandbox);
    out.offline = { warn: element("history-offline").hidden, main: element("history-main").hidden, lists: seen.lists };
    out.opened = seen.opened || [];
  } else if (scenario === "history-open") {
    // (main.js's setMode draws the maker anew when it opens: its draft shown, as renderCreate does)
    sandbox.setMode = (m) => { vm.runInContext(`mode = ${JSON.stringify(m)}; if (mode === "create") showCreateDraft();`, sandbox); };
    const base = selectLike(element("create-base"), ["", "sad", "angry"]);
    selectLike(element("create-style"), ["reuse", "new"]).value = "reuse";
    vm.runInContext(`mode = "history"; selection = {faceexpression: "faceexpression001-01"};
      createDrafts.push({v: 1, draftId: "other", request: "다른 작업", base: "sad", style: "reuse", from: null, graphics: []});
      createShown = 1;`, sandbox);
    base.value = "sad";
    historyAnswer = HISTORY();
    await vm.runInContext("renderHistoryTab()", sandbox);
    const state = () => ({ ...vm.runInContext(`({mode, shown: createShown, continuing: createContinuing, card: createPlan,
      mark: createMark || createMarkWanted,
      drafts: createDrafts.map((d) => ({v: d.v, draftId: d.draftId, from: d.from, request: d.request, savedAs: d.savedAs,
                                        images: d.images, style: d.style}))})`, sandbox),
      base: base.value, style: element("create-style").value, confirms: seen.confirms, opened: [...(seen.opened || [])],
      last: (seen.previews || []).at(-1)?.draftId ?? null, history: element("create-history").innerHTML });
    // v2 of the first work, 이력 holding a draft of another work: asked first
    await vm.runInContext('historyAct({open: "0", v: "2"})', sandbox);
    await settle();
    out.version = state();
    // the row again (its newest), 이력 holding that work only: nothing asked
    seen.opened = [];
    vm.runInContext('mode = "history"', sandbox);
    await vm.runInContext('historyAct({open: "0"})', sandbox);
    await settle();
    out.row = state();
    // a version focused and Enter pressed: that version opened; a key other than Enter or the space: nothing
    const key = (cls, data, k) => element("history-list").onkeydown({
      key: k, preventDefault() {}, target: { classList: { contains: (c) => c === cls }, dataset: data } });
    seen.opened = [];
    vm.runInContext('mode = "history"', sandbox);
    key("history-version", { open: "0", v: "1" }, "a");
    await settle();
    out.otherKey = vm.runInContext("mode", sandbox);
    await key("history-version", { open: "0", v: "1" }, "Enter");
    await settle();
    out.enter = state();
    // a draft no longer kept: left out and said, the others v1, v2 (v3 of the list picked: v2 now)
    historyGone.add("h2");
    seen.opened = [];
    vm.runInContext('mode = "history"', sandbox);
    await vm.runInContext('historyAct({open: "0", v: "3"})', sandbox);
    await settle();
    out.gone = state();
    // another work, the designer saying no: nothing changes
    confirmAnswer = false;
    seen.opened = [];
    vm.runInContext('mode = "history"', sandbox);
    await vm.runInContext('historyAct({open: "1"})', sandbox);
    await settle();
    out.declined = state();
    // none of the work can be read: said, nothing changes
    confirmAnswer = true;
    historyGone.add("h4");
    await vm.runInContext('historyAct({open: "1"})', sandbox);
    await settle();
    out.unread = state();
  }
  Object.assign(out, { polls: seen.polls, stills: seen.stills, played: seen.played, toasts: seen.toasts, posts: seen.posts });
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e.stack || String(e)); process.exit(1); });
