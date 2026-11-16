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
//                 with the brief and the make; 전체 선택 ticks or clears them all; none ticked stops the makes
//   scope-boxes   the boxes of the parts in the scope over the preview, and 박스 표시 hiding them (and 사용자 설정's)
//   brief-card    the brief card (catalog/studio/brief.js): what the designer changed marked, the AI's words escaped
//   brief-make    지시서 만들기 -> the card -> a size changed, a graphic added (and its kind switched), a step's edge moved ->
//                 이대로 만들기: the brief sent as the designer left it
//   brief-sections  the card shows only the sections its brief has (the rows, the steps, the asks it cannot make); what
//                 stops 이대로 만들기 (nothing to make, a graphic shown in no step, the asks not left out); a step's edge
//                 moved by a key, a step split and merged; the make with the asks left out
//   outside       a draft's 범위 밖 변경, a 되돌리기 each: the revert's POST and the new draft in the history
//   area          an area drawn on the preview kept from the nearest anchor in r, and back; the preview's boxes and
//                 circles drawn, dragged and pulled (only the graphics new in the brief)
//   continue-brief  「이어서 고치기」 then 지시서 만들기: the brief asked with the draft, the card opened
//   area-parts    the parts a box covers (half of one of a part's pieces or more), in the order of motion_parts.FIXED;
//                 with a JSON {parts, boxes} after the name, the parts each of those boxes covers on those pieces
//   area-nobox    「사용자 설정」 on with no box: nothing added to the scope, a box asked for; the brief's 이대로 만들기 sends
//                 the area as it is now
//   area-scope    「사용자 설정」: the avatar's parts asked, a box drawn on the preview marks the parts it covers, the make
//                 and the brief send them with the area in r; the card's boxes over it and back; another avatar asks
//                 again; off, no area
//   mark          the 기호 box under the base: its options asked with the avatar's face; a mark picked shows on the
//                 preview at its anchor (in a 「사용자 설정」 box, fitted in its middle), 고칠 범위's list not changed (its
//                 graphic in a scope sent), `mark` in the bodies; 선택 안 함 takes it all away
//   mark-card     a brief with the mark brought in: its 「원래 크기」 chip, its shapes drawn at its place and its circle
//                 as big as it is drawn
//   import-base   a Lottie taken in as the base: its option under 「가져옴」, picked, kept when the list is made anew, the
//                 base of the make; one the studio already has is only picked; the file box and the button
//   import-reference  a Lottie with no motion of the studio's: its scenes attached as reference images up to the places
//                 left, and why none or fewer were
//   import-errors  a file over 24 MB, one that is no JSON and one the server refuses are said and send nothing
//   drop-json     files dropped on the request column: the first .json to the import, the others as images
//   export-draft  the draft shown exported as a Lottie (its preview, kept as the server sent it), the button shut while
//                 it goes and with no draft, and a failure said
//   save-new-name  a taken name is asked again with another, never over it (no replace, no confirm)
//   edit-motion   editMotion(name): the maker open on that base, no mark, nothing going on from, the request box empty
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
      // (what a page hangs on it is kept, to be called: the drop on the request column)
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
const seen = { toasts: [], polls: 0, stills: 0, played: 0, posts: [], reverts: [], briefs: [], faces: [],
               imports: [], exports: [], saves: [], previews: 0, confirms: 0, clicks: [], focused: [], frames: [], asks: [] };
let importAnswer = null;  // (what api/motion-create/import answers, per scenario)
let exportGate = null;    // (holds the export's POST, in the export-draft scenario)
let exportFails = false;
let jobFails = false;  // (a make's job polled: failed)
const answers = [];  // (what askText answers, in turn; null when none is left: cancelled)
// a brief as the server's job gives it: a mark and an effect on a face of r 30, both new in the brief
const FACE = { canvas: [545, 763], r: 30, sizes: { half: 1.75, mark: 3.5, double: 7, head: 13 },
               anchors: { spot: [350, 190], forehead: [240, 215], top: [230, 110], cheek_L: [200, 310], cheek_R: [290, 310] } };
// (cleaned as the server cleans it: the mouth's row with a chip, two steps, the graphics shown from their first cell to
// their last)
const BRIEF = () => ({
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
// the rows and their chips as api/motion-create/face gives them (motion_brief.page_choices; a few chips of each row)
const CHOICES = {
  rows: [["head", "고개", [["nod", "끄덕", []], ["g_nod", "몸짓 끄덕", ["몸"]]]],
         ["body", "몸", [["g_hop", "깡충", ["고개", "왼팔", "오른팔"]]]],
         ["arm_L", "왼팔", [["raise", "바깥으로 들기", []]]], ["arm_R", "오른팔", [["raise", "바깥으로 들기", []]]],
         ["eyes", "눈", [["wide", "크게 뜸", []], ["smile", "웃는 눈", []]]], ["brows", "눈썹", [["raise", "올림", []]]],
         ["mouth", "입", [["smile", "웃음", []], ["open", "크게 벌림", []]]], ["cheeks", "볼", [["blush", "홍조", []]]],
         ["accents", "곁들임", [["sweat", "관자놀이 땀", []]]]]
    .map(([id, label, choices]) => ({ id, label, choices: choices.map(([c, l, also]) => ({ id: c, label: l, also })) })),
  feelings: [{ id: "joy", label: "기쁨" }, { id: "angry", label: "화남" }] };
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
    shapes: mark === "anger" ? ANGER : [{ type: "circle", cx: 0, cy: 0, r: 0.5, fill: "#FFC928", opacity: 1 }] }]));
const sandbox = {
  console, Promise, Map, Set, JSON, Number, String, Math, Object, Array, Error, RegExp,
  performance: { now: () => Date.now() },
  setTimeout: (fn) => setImmediate(fn),  // (the poll's waits, at once)
  $: element,
  toast: (t) => seen.toasts.push(t),
  askText: (title, value, opts) => { seen.asks.push({ title, value, opts: opts ?? null }); return Promise.resolve(answers.length ? answers.shift() : null); },
  reportTiming() {},
  loadAiSettings: () => Promise.resolve(null),
  Option: function (text, value) { this.text = text; this.value = value; },
  // (a copy of avatar.js's esc, not the page's own: the studio's scripts are not loaded here)
  esc: (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
  jobLine: (job) => job.message || "",
  refreshManifest: () => Promise.resolve(),
  confirm: () => { seen.confirms += 1; return true; },  // (nothing in the maker asks for a yes: counted)
  motionLabel: (n) => n, motionKind: () => "동작",
  selectedItemId: () => "faceexpression001-01",
  FACE_PREFIXES: ["faceexpression001-"],
  effectiveSelection: (s) => s,
  drawAvatar: () => { seen.stills += 1; },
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
  if (url === "api/motion-create") {
    seen.posts.push(JSON.parse(opts.body));
    if (scenario === "continue-race") await gate;
    if (scenario === "continue-fail") throw Object.assign(new Error("다른 만들기가 돌고 있습니다"), { status: 409 });
    return { id: "j9", state: "queued" };
  }
  if (url === "api/motion-brief") {
    seen.posts.push(JSON.parse(opts.body));
    seen.briefs.push(JSON.parse(opts.body));
    return { id: "jb", state: "queued" };
  }
  if (url === "api/jobs/jb") {
    return { id: "jb", state: "done", message: "지시서 완료",
             result: { brief: BRIEF(), fixes: [], usage: { inputTokens: 1, outputTokens: 1 }, mode: "fake", face: FACE,
                       fresh: ["note", "flame"] } };
  }
  if (url === "api/motion-create/face") {
    const sel = JSON.parse(opts.body).selection;
    seen.faces.push(sel);
    if (sel.faceexpression === "faceexpression003-01") throw Object.assign(new Error("얼굴을 읽지 못했습니다"), { status: 400 });
    if (sel.faceexpression === "faceexpression002-01" && scenario === "area-scope") await faceGate;  // (being asked)
    return { face: FACE, parts: sel.faceexpression === "faceexpression002-01" ? PARTS2 : PARTS, choices: CHOICES,
             ...(scenario.startsWith("mark") || ["edit-motion", "open-new"].includes(scenario) ? { marks: MARKS } : {}) };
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
  if (url === "api/motion-create/preview" && (scenario.startsWith("area-") || ["mark", "edit-motion", "open-new"].includes(scenario))) {
    seen.previews = [...(seen.previews || []), JSON.parse(opts.body)];
    return { lottie: { op: 30, fr: 30 }, frames: 30, missing: [], made: [] };
  }
  if (url === "api/motion-create/preview") throw Object.assign(new Error("조각을 만들지 못했습니다"), { status: 500 });
  throw new Error("unexpected " + url);
};
vm.createContext(sandbox);
// (the studio's own top level: what create.js reads of the other scripts)
vm.runInContext('var mode = "motion", selection = {}, SERVER = true, manifest = {motions: {}}, rigPaused = false, aiSettings = null;', sandbox);
for (const name of ["create.js", "brief.js"]) {  // (in the page's order: brief.js uses what create.js declares)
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
const makeButtons = () => [element("btn-create-brief").disabled, element("btn-create-make").disabled];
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
    out.briefBody = vm.runInContext('briefBody({request: "x", style: "reuse", base: "angry", scope: createScope()})', sandbox);
    out.makeBody = vm.runInContext('createBody({request: "x", style: "reuse", base: "angry", scope: createScope()})', sandbox);
    // 전체 선택: every part ticked (the whole motion, no scope sent); again: none, and no make can start
    vm.runInContext('scopeAct({scope: "all"})', sandbox);
    out.allBody = vm.runInContext('createBody({request: "x", style: "reuse", base: "angry", scope: createScope()})', sandbox);
    out.allHtml = html();
    vm.runInContext('scopeAct({scope: "all"})', sandbox);
    out.empty = { scope: scope(), empty: vm.runInContext("createScopeEmpty()", sandbox), html: html(), buttons: makeButtons() };
    element("create-request").value = "x";
    out.emptyMade = [await vm.runInContext("makeMotion()", sandbox), await vm.runInContext("askBrief()", sandbox)];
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
  } else if (scenario === "brief-card") {
    sandbox.FACE = FACE; sandbox.AI = BRIEF();
    vm.runInContext("var mine = JSON.parse(JSON.stringify(AI)); mine.graphics[0].size = 'head';", sandbox);
    out.html = vm.runInContext("briefCardHtml(mine, FACE, AI)", sandbox);
    out.same = vm.runInContext("briefCardHtml(AI, FACE, AI)", sandbox);
    out.based = vm.runInContext("briefCardHtml(AI, FACE, AI, {base: 'angry'})", sandbox);
    out.drafted = vm.runInContext("briefCardHtml(AI, FACE, AI, {continuing: true})", sandbox);
    vm.runInContext(`var evil = JSON.parse(JSON.stringify(AI)); evil.note = '<img src=x onerror=2>';
      evil.graphics[0].name = '"><img src=x onerror=1>'; evil.graphics[1].what = '<img src=x onerror=3>';`, sandbox);
    out.evil = vm.runInContext("briefCardHtml(evil, FACE, evil)", sandbox);
  } else if (scenario === "brief-make") {
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    selectLike(element("create-base"), ["", "angry"]).value = "angry";
    element("create-request").value = "화난 입에 음표";
    await vm.runInContext("askBrief()", sandbox);
    await idle();
    out.cardShown = element("create-brief").hidden === false;
    vm.runInContext('briefAct({act: "size", g: "0", size: "head"})', sandbox);
    answers.push("Bad Name", "note", "spark", "반짝");  // (a name the server refuses, one taken, then a good one)
    await vm.runInContext('briefAct({act: "add"})', sandbox);
    out.badName = seen.toasts.filter((t) => t.includes("이름")).length === 2;
    vm.runInContext('briefAct({act: "kind", g: "2", kind: "effect"})', sandbox);
    out.asEffect = vm.runInContext("(({anchor, at, box, size}) => ({anchor, at, box, size}))(createBrief.brief.graphics[2])", sandbox);
    vm.runInContext('briefAct({act: "kind", g: "2", kind: "mark"})', sandbox);
    vm.runInContext('briefKey({act: "step-edge", step: "1"}, "ArrowRight")', sandbox);
    // a draft gone on from after the brief came (one with no brief: the chip only): not this make's, so it stays
    vm.runInContext('createDrafts.push({v: 1, draftId: "d1", request: "a", base: "angry", graphics: []}); continueDraft(1)', sandbox);
    await vm.runInContext('briefAct({act: "make"})', sandbox);
    out.chipKept = element("create-continue").hidden === false;
    out.cardAfter = element("create-brief").hidden === true;
    await idle();
  } else if (scenario === "brief-sections") {
    selectLike(element("create-base"), ["", "angry"]);
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);  // (the maker opened: the avatar's face asked, the chips with it)
    await settle();
    out.choices = vm.runInContext("createChoices ? createChoices.rows.map((r) => r.id) : null", sandbox);
    sandbox.FACE = FACE;
    // the card opened on the brief (`edit` changes it first), as a job's result opens it: the whole motion asked
    const open = (edit = "") => vm.runInContext(`(() => { var b = (${BRIEF.toString()})(); ${edit}
      openBrief({brief: b, fixes: [], usage: null, mode: "fake", face: FACE, fresh: b.graphics.map((g) => g.name)},
                {request: "불꽃", base: "", style: "reuse", continuing: null, mark: "", scope: {mode: "all", parts: []}}); })()`,
      sandbox);
    const act = (d, el = null) => vm.runInContext("briefAct", sandbox)(d, el);
    const block = () => vm.runInContext("briefBlock(createBrief)", sandbox);
    const steps = () => vm.runInContext("createBrief.brief.steps.map((s) => ({name: s.name, from: s.from, to: s.to, does: s.does}))", sandbox);
    // (a) the brief as it is; (b) one of the graphics only (no row; asked with only some parts: no 「+ 부위」)
    open();
    out.card = element("create-brief").innerHTML;
    vm.runInContext(`var g = (${BRIEF.toString()})(); g.rows = {}; g.steps[0].does = {};`, sandbox);
    out.graphicsOnly = vm.runInContext("briefCardHtml(g, FACE, g, {whole: false, fresh: ['note', 'flame']})", sandbox);
    // (c) an ask it cannot make, its words HTML: the box not ticked stops the make, ticked lets it go
    open('b.impossible = [{asked: "<img src=x onerror=1>", why: "다리는 움직일 수 없음"}];');
    out.impossible = { html: element("create-brief").innerHTML, block: block() };
    act({ act: "impossible-ok" }, { checked: true });
    out.impossible.ticked = block();
    // (g) the make sent with the asks left out
    element("create-request").value = "불꽃이 솟고 다리를 굽혀 뛴다";
    await act({ act: "make" });
    await idle();
    out.sent = seen.posts[seen.posts.length - 1];
    // (d) a graphic's cells all emptied: shown in no step; then every chip off and every graphic out: nothing to make
    open();
    act({ act: "step-does", step: "1", target: "graphic:flame" }, { value: "" });
    vm.runInContext("renderBrief()", sandbox);  // (typed, the card is not drawn again: as it is the next time)
    out.unseen = { block: block(), card: element("create-brief").innerHTML,
                   flame: vm.runInContext("[createBrief.brief.graphics[1].from, createBrief.brief.graphics[1].to]", sandbox) };
    act({ act: "chip", row: "mouth", choice: "smile" });
    act({ act: "remove", g: "1" });
    act({ act: "remove", g: "0" });
    out.nothing = block();
    // nothing to make with asks it cannot make: no box to tick, the reason in its place
    open('b.impossible = [{asked: "다리를 굽혀 뛰기", why: "다리는 움직일 수 없음"}]; b.rows = {mouth: []}; b.graphics = []; ' +
         'b.steps.forEach((s) => { s.does = {}; });');
    out.nothingCard = { html: element("create-brief").innerHTML, block: block() };
    // a middle cell emptied: still shown there (filled 「보임」, as the server does)
    open('b.steps.splice(1, 0, {name: "중간", from: 20, to: 40, ease: "smooth", does: {"graphic:note": "보임"}}); ' +
         'b.steps[2].from = 40; b.steps[0].does["graphic:note"] = "깜빡";');
    act({ act: "step-does", step: "1", target: "graphic:note" }, { value: "" });
    out.gap = vm.runInContext("[createBrief.brief.steps[1].does['graphic:note'], createBrief.brief.graphics[0].from, createBrief.brief.graphics[0].to]", sandbox);
    // (e) the first edge a frame later by its key
    open();
    vm.runInContext('briefKey({act: "step-edge", step: "1"}, "ArrowRight")', sandbox);
    out.moved = { steps: steps(), flame: vm.runInContext("[createBrief.brief.graphics[1].from, createBrief.brief.graphics[1].to]", sandbox) };
    // (f) the second step split in two, then the third merged into the one before
    act({ act: "step-split", step: "1" });
    out.split = steps();
    act({ act: "step-merge", step: "2" });
    out.merged = steps();
    // with as many steps as there may be, none is split (said)
    open('b.steps = Array.from({length: 8}, (_, i) => ({name: "s" + i, from: i * 7, to: i === 7 ? 60 : i * 7 + 7, ' +
         'ease: "smooth", does: {}})); b.steps[7].does = {"graphic:flame": "솟음", "graphic:note": "보임", mouth: "웃음"};');
    act({ act: "step-split", step: "7" });
    out.most = { steps: steps().length, said: seen.toasts[seen.toasts.length - 1] };
    // the rows: one added (the whole motion asked), one taken away with its cells
    act({ act: "row-add", row: "eyes" });
    out.added = vm.runInContext("Object.keys(createBrief.brief.rows)", sandbox);
    act({ act: "row-remove", row: "mouth" });
    out.removed = { rows: vm.runInContext("Object.keys(createBrief.brief.rows)", sandbox),
                    cells: steps().some((s) => "mouth" in s.does) };
    // the mouth's chip turned off: 표정 바탕 goes from the card, the make sends neither the feeling nor the mouth's cells;
    // the card keeps both, so the chip turned on again finds them
    open('b.feeling = "joy";');
    const card = () => element("create-brief").innerHTML;
    act({ act: "chip", row: "mouth", choice: "smile" });
    out.idle = { feeling: card().includes("표정 바탕"), kept: vm.runInContext("[createBrief.brief.feeling, createBrief.brief.steps[0].does.mouth]", sandbox),
                 line: card().includes('data-target="mouth"'), said: card().includes("칩이 없어 바꾸지 않는 줄: 입") };
    act({ act: "chip", row: "mouth", choice: "smile" });
    out.idle.again = { feeling: card().includes("표정 바탕"), cell: /data-target="mouth"[^>]*value="웃음 들어옴"/.test(card()) };
    act({ act: "chip", row: "mouth", choice: "smile" });
    vm.runInContext("createJob = null", sandbox);  // (the make before: done with)
    const posts = seen.posts.length;
    await act({ act: "make" });
    await idle();
    const sent = seen.posts.slice(posts).find((p) => p.brief)?.brief ?? null;
    out.idle.sent = sent && { feeling: sent.feeling, rows: sent.rows, does: sent.steps.map((s) => s.does) };
    // (an AI brief with a face row with no chip: no 표정 바탕 on the card either)
    open('b.rows = {mouth: []}; b.feeling = "joy";');
    out.idle.noChip = card().includes("표정 바탕");
    // 닫기: asks before the card's changes go, not when nothing was changed
    const asks = () => seen.confirms;
    open();
    let was = asks();
    act({ act: "close" });
    out.close = { plain: asks() - was, plainClosed: element("create-brief").hidden };
    open();
    act({ act: "chip", row: "mouth", choice: "smile" });
    was = asks();
    act({ act: "close" });
    out.close.edited = asks() - was;
    out.close.editedClosed = element("create-brief").hidden;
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
    // the job's brief, with a graphic the base had (not new: not on the preview)
    vm.runInContext(`mode = "create"; var b = (${BRIEF.toString()})();
      b.graphics.splice(1, 0, {name: "old", what: "있던 것", kind: "mark", anchor: "top", at: [0, 0], box: [0, 0, 0, 0],
                               size: "mark", move: "stay", count: 1, from: 0, to: 60});
      openBrief({brief: b, fixes: [], usage: null, mode: "fake", face: FACE, fresh: ["note", "flame"]},
                {request: "x", base: "angry", style: "reuse", continuing: null});`, sandbox);
    const items = () => vm.runInContext("overlayItems(createBrief.brief, createBrief.face, createBrief.fresh)", sandbox);
    out.shown = items().map((it) => it.name);
    out.markR = items().find((it) => it.name === "note").radius;
    const pointer = (what, p, hit) => vm.runInContext("briefPointer", sandbox)(what, p, hit);
    // the effect picked on the card, a new box drawn from an empty place
    vm.runInContext('briefAct({act: "pick", g: "2"})', sandbox);
    pointer("down", [330, 150], null); pointer("move", [360, 200], null); pointer("move", [390, 230], null); pointer("up", [390, 230], null);
    out.redrawn = vm.runInContext("(({anchor, box}) => ({anchor, box}))(createBrief.brief.graphics[2])", sandbox);
    // the mark dragged from its place
    pointer("down", [350, 190], { act: "move", g: "0" }); pointer("move", [365, 205], { act: "move", g: "0" }); pointer("up", [365, 205], null);
    out.moved = vm.runInContext("(({anchor, at}) => ({anchor, at}))(createBrief.brief.graphics[0])", sandbox);
    // the box's corner pulled
    pointer("down", [390, 230], { act: "corner", g: "2", corner: "se" }); pointer("move", [420, 260], null); pointer("up", [420, 260], null);
    out.pulled = vm.runInContext("createBrief.brief.graphics[2].box", sandbox);
  } else if (scenario === "continue-own") {
    const base = selectLike(element("create-base"), ["", "angry"]);
    vm.runInContext(`mode = "create"; selection = {faceexpression: "faceexpression001-01"};
      createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse", mode: "fake", graphics: [],
                         brief: (${BRIEF.toString()})()}); renderCreateScope();`, sandbox);
    out.scope = [partChips()];
    // ✕: the card of the draft's own brief goes with the chip; the chips follow the base box put back
    vm.runInContext("continueDraft(1)", sandbox);
    out.scope.push(partChips());
    vm.runInContext("clearContinuing()", sandbox);
    out.cancelled = { card: element("create-brief").hidden, scope: partChips(), base: base.value };
    // again: a field changed, 이대로 만들기 with the request box empty
    vm.runInContext("continueDraft(1)", sandbox);
    out.card = element("create-brief").hidden === false;
    out.html = element("create-brief").innerHTML;
    out.status = element("create-status").textContent;
    out.overlay = element("brief-overlay").hidden;
    vm.runInContext('briefAct({act: "size", g: "0", size: "head"})', sandbox);
    out.marked = element("create-brief").innerHTML.split('class="changed').length - 1;
    element("create-request").value = "";
    await vm.runInContext('briefAct({act: "make"})', sandbox);
    await idle();
    out.asked = seen.briefs.length;  // (no AI asked for the brief)
    out.make = seen.posts[seen.posts.length - 1];
    out.after = { card: element("create-brief").hidden, chip: element("create-continue").hidden, scope: partChips() };
    // 다시 해석 asks the AI with the draft
    vm.runInContext("continueDraft(1)", sandbox);
    await vm.runInContext('briefAct({act: "reask"})', sandbox);
    await idle();
    out.reask = seen.briefs[seen.briefs.length - 1];
    out.reasked = vm.runInContext("({own: createBrief.own, face: !!createBrief.face})", sandbox);
    out.faces = vm.runInContext(`[briefFace({canvas: [545, 763], r: 30, anchors: {}}),
      briefFace({canvas: [545, 763], r: 30, anchors: {nose: [1, 2]}}), !!briefFace({canvas: [545, 763], r: 30, anchors: {top: [1, 2]}})]`, sandbox);
  } else if (scenario === "continue-other") {
    // v1's own card open, then 이어서 고치기 on v2 (no brief): the card was v1's, so it closes
    selectLike(element("create-base"), ["", "angry"]);
    vm.runInContext(`mode = "create"; selection = {faceexpression: "faceexpression001-01"};
      createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse", mode: "fake", graphics: [],
                         brief: (${BRIEF.toString()})()},
                        {v: 2, draftId: "d2", request: "더", base: "angry", style: "reuse", mode: "fake", graphics: []});`,
                      sandbox);
    vm.runInContext("continueDraft(1)", sandbox);
    out.own = element("create-brief").hidden === false;
    vm.runInContext("continueDraft(2)", sandbox);
    out.afterOwn = { card: element("create-brief").hidden, chip: element("create-continue-text").textContent };
    // a card the AI filled going on from v1, then 이어서 고치기 on v2: closes too
    element("create-request").value = "불꽃을 더 크게";
    vm.runInContext("continueDraft(1)", sandbox);
    vm.runInContext("closeBrief()", sandbox);
    await vm.runInContext("askBrief()", sandbox);
    await idle();
    out.asked = element("create-brief").hidden === false;
    vm.runInContext("continueDraft(2)", sandbox);
    out.afterAsked = element("create-brief").hidden;
  } else if (scenario === "continue-brief") {
    selectLike(element("create-base"), ["", "angry"]);
    vm.runInContext(`mode = "create"; createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "angry", style: "reuse",
      graphics: [], brief: (${BRIEF.toString()})()});`, sandbox);
    vm.runInContext("continueDraft(1)", sandbox);
    element("create-request").value = "불꽃을 더 크게";
    await vm.runInContext("askBrief()", sandbox);
    await idle();
    out.card = element("create-brief").innerHTML;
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
    // a box drawn, the brief asked with it: 이대로 만들기 sends the area as it is now (on: the box; off: none)
    const pointer = (what, p, hit) => vm.runInContext("areaPointer", sandbox)(what, p, hit);
    pointer("down", [300, 170], null); pointer("move", [360, 230], null); pointer("up", [360, 230], null);
    out.drawn = vm.runInContext("createScope()", sandbox);
    out.area = vm.runInContext("createArea()", sandbox);
    for (const off of [false, true]) {
      await vm.runInContext("askBrief()", sandbox);
      await idle();
      if (off) vm.runInContext('scopeAct({area: "1"})', sandbox);
      await vm.runInContext('briefAct({act: "make"})', sandbox);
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
    // the brief asked with it; the card's boxes over the preview while it is open, the area's again once it closes
    await vm.runInContext("askBrief()", sandbox);
    await idle();
    out.briefBody = seen.briefs[0];
    out.card = overlay();
    vm.runInContext("closeBrief()", sandbox);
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
    // 지시서 만들기 and its 이대로 만들기 (the mark it was asked with); the card's preview at rest
    await vm.runInContext("askBrief()", sandbox);
    await idle();
    out.briefBody = seen.briefs[seen.briefs.length - 1];
    await vm.runInContext('briefAct({act: "make"})', sandbox);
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
    await vm.runInContext("askBrief()", sandbox);
    await idle();
    out.brief = seen.briefs[seen.briefs.length - 1];
    vm.runInContext("closeBrief(); clearContinuing()", sandbox);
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
    // a brief with 빠직 brought in at its own size, 1 r right of the spot, and the AI's note
    sandbox.FACE = FACE;
    vm.runInContext(`var b = (${BRIEF.toString()})();
      b.graphics.push({name: "anger", what: "빠직", kind: "mark", anchor: "spot", at: [1, 0.3], box: [0, 0, 0, 0],
                       size: "own", move: "stay", count: 1, from: 0, to: 60});
      openBrief({brief: b, fixes: [], usage: null, mode: "fake", face: FACE, fresh: ["note", "flame", "anger"]},
                {request: "x", base: "angry", style: "reuse", continuing: null, mark: "anger"});`, sandbox);
    out.card = element("create-brief").innerHTML;
    out.overlay = element("brief-overlay").innerHTML;
    out.items = vm.runInContext("overlayItems(createBrief.brief, createBrief.face, createBrief.fresh, briefOwnSizes(createBrief))", sandbox);
    out.extent = vm.runInContext("markExtent", sandbox)(ANGER);
    // the size made 「기호만큼」: drawn at that size; 「원래 크기」 again
    vm.runInContext('briefAct({act: "size", g: "2", size: "mark"})', sandbox);
    out.marked = element("brief-overlay").innerHTML;
    vm.runInContext('briefAct({act: "size", g: "2", size: "head"})', sandbox);
    out.head = element("brief-overlay").innerHTML;
    vm.runInContext('briefAct({act: "size", g: "2", size: "own"})', sandbox);
    out.ownAgain = vm.runInContext("createBrief.brief.graphics[2].size", sandbox);
    out.other = vm.runInContext("briefCardHtml(createBrief.brief, FACE, createBrief.ai, {fresh: createBrief.fresh})", sandbox);
    // asked with 「사용자 설정」's box: 빠직 an effect whose box is the area (6 r square around the spot)
    vm.runInContext(`var b = (${BRIEF.toString()})();
      b.graphics.push({name: "anger", what: "빠직", kind: "effect", anchor: "spot", at: [0, 0], box: [-3, -3, 3, 3],
                       size: "mark", move: "stay", count: 1, from: 0, to: 60});
      openBrief({brief: b, fixes: [], usage: null, mode: "fake", face: FACE, fresh: ["note", "flame", "anger"]},
                {request: "x", base: "angry", style: "reuse", continuing: null, mark: "anger"});`, sandbox);
    out.boxCard = element("create-brief").innerHTML;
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
    out.noDraft = button();
    await vm.runInContext("exportDraft()", sandbox);
    out.noDraftPosts = seen.exports.length;
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "x", base: null}); createShown = 1; renderCreateHistory()`, sandbox);
    out.withDraft = button();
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
    out.done = { button: button(), toast: last(), post: seen.exports[0], previews: seen.previews };
    // the cache is not there (another avatar): the preview is asked for, then exported
    vm.runInContext("createPreviews.clear()", sandbox);
    await vm.runInContext("exportDraft()", sandbox);
    out.askedAgain = { previews: seen.previews, posts: seen.exports.length };
    exportFails = true;
    await vm.runInContext("exportDraft()", sandbox);
    out.failed = { toast: last(), button: button() };
    // a face that has no motions cannot be exported (the preview is not made for it either)
    sandbox.selectedItemId = () => "faceexpression009-01";
    const posts = seen.exports.length;
    await vm.runInContext("exportDraft()", sandbox);
    out.noFace = { toast: last(), posts: seen.exports.length - posts };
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
                           chip: element("create-continue").hidden, card: element("create-brief").hidden,
                           brief: vm.runInContext("createBrief === null", sandbox), parts: vm.runInContext("createScope()", sandbox).parts,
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
                                       brief: (${BRIEF.toString()})()}); continueDraft(1)`, sandbox);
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
    sandbox.setMode = (m) => { vm.runInContext(`mode = ${JSON.stringify(m)}`, sandbox); };
    const base = selectLike(element("create-base"), ["", "sad", "angry"]);
    const marks = selectLike(element("create-mark"), [], { replaced: true });
    vm.runInContext('mode = "create"; selection = {faceexpression: "faceexpression001-01"}', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    await settle();
    vm.runInContext(`createDrafts.push({v: 1, draftId: "d1", request: "불꽃", base: "sad", style: "reuse", mode: "fake", graphics: [],
                                       mark: "anger", brief: (${BRIEF.toString()})()})`, sandbox);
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
      card: vm.runInContext("createBrief === null", sandbox), drafts: vm.runInContext("createDrafts.length", sandbox),
      playing: vm.runInContext("createPlaying", sandbox) });
    out.before = state();
    vm.runInContext('mode = "motion"; openCreate()', sandbox);
    await settle();
    out.after = state();
  }
  Object.assign(out, { polls: seen.polls, stills: seen.stills, played: seen.played, toasts: seen.toasts, posts: seen.posts });
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e.stack || String(e)); process.exit(1); });
