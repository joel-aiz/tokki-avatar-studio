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
      prepend() {}, after() {}, appendChild() {}, focus() {}, click() {}, parentElement: null,
      addEventListener() {}, contains: () => false,
    });
  }
  return els.get(id);
};
// a <select> that holds only the values it has an option for, as a real one does (a value it has none for reads ""),
// with the options appended and removed like a page's (a plain property would keep any value and hide a blank box)
const selectLike = (el, values) => {
  const options = new Map(values.map((v) => [v, v]));
  let current = "";
  Object.defineProperty(el, "value", { get: () => current, set: (v) => { current = options.has(v) ? v : ""; }, configurable: true });
  el.append = (o) => {
    options.set(o.value, o.text);
    o.remove = () => { options.delete(o.value); if (current === o.value) current = ""; };
  };
  el.options = () => [...options];
  return el;
};
let release;  // (lets the POST of a make go, in the race scenario)
const gate = new Promise((r) => { release = r; });
const seen = { toasts: [], polls: 0, stills: 0, played: 0, posts: [] };
const sandbox = {
  console, Promise, Map, Set, JSON, Number, String, Math, Object, Array, Error, RegExp,
  performance: { now: () => Date.now() },
  setTimeout: (fn) => setImmediate(fn),  // (the poll's waits, at once)
  $: element,
  toast: (t) => seen.toasts.push(t),
  reportTiming() {},
  loadAiSettings: () => Promise.resolve(null),
  Option: function (text, value) { this.text = text; this.value = value; },
  // (a copy of avatar.js's esc, not the page's own: the studio's scripts are not loaded here)
  esc: (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])),
  jobLine: (job) => job.message || "",
  motionLabel: (n) => n, motionKind: () => "동작",
  selectedItemId: () => "faceexpression001-01",
  FACE_PREFIXES: ["faceexpression001-"],
  effectiveSelection: (s) => s,
  drawAvatar: () => { seen.stills += 1; },
  playerLength() {},
  destroyAvatar() {}, resolveAvatar: () => ({}),
  lottie: { loadAnimation: () => { seen.played += 1; return { setSpeed() {}, addEventListener() {}, currentFrame: 0 }; } },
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
  if (url.startsWith("api/jobs/")) {
    seen.polls += 1;
    if (scenario === "poll-give-up" || (scenario === "poll-retry" && seen.polls <= 2)) throw new Error("network down");
    const result = { draftId: "d3", fixes: [], warnings: [] };
    if (scenario === "continue") Object.assign(result, { base: "angry", style: "new", from: "d1", graphics: [] });
    return { id: "j1", state: "done", message: "시안 완료", result };
  }
  if (url === "api/motion-create/preview") throw Object.assign(new Error("조각을 만들지 못했습니다"), { status: 500 });
  throw new Error("unexpected " + url);
};
vm.createContext(sandbox);
// (the studio's own top level: what create.js reads of the other scripts)
vm.runInContext('var mode = "motion", selection = {}, SERVER = true, manifest = {motions: {}}, rigPaused = false, aiSettings = null;', sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "catalog", "studio", "create.js"), "utf8"), sandbox,
                { filename: "create.js" });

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
  }
  Object.assign(out, { polls: seen.polls, stills: seen.stills, played: seen.played, toasts: seen.toasts, posts: seen.posts });
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e.stack || String(e)); process.exit(1); });
