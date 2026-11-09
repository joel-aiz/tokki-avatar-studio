// The maker's page logic (catalog/studio/create.js) run in node with the rest of the studio stood in for: no
// browser, no server. `node tests/viewer_create_logic.js <scenario>` prints what the scenario saw as JSON.
//   poll-retry    a job poll fails twice, then the make is done: the draft comes in (a poll that fails once does
//                 not lose a make the server goes on with)
//   poll-give-up  every poll fails: the make fails after the retries, and says so
//   preview-fail  the draft's preview cannot be made: the one playing before is stopped (still) and the failure said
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
    });
  }
  return els.get(id);
};
const seen = { toasts: [], polls: 0, stills: 0, played: 0 };
const sandbox = {
  console, Promise, Map, Set, JSON, Number, String, Math, Object, Array, Error, RegExp,
  performance: { now: () => Date.now() },
  setTimeout: (fn) => setImmediate(fn),  // (the poll's waits, at once)
  $: element,
  toast: (t) => seen.toasts.push(t),
  reportTiming() {},
  loadAiSettings: () => Promise.resolve(null),
  esc: (s) => String(s),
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
};
sandbox.fetchJson = async (url) => {
  if (url.startsWith("api/jobs/")) {
    seen.polls += 1;
    if (scenario === "poll-give-up" || (scenario === "poll-retry" && seen.polls <= 2)) throw new Error("network down");
    return { id: "j1", state: "done", message: "시안 완료", result: { draftId: "d2", fixes: [], warnings: [] } };
  }
  if (url === "api/motion-create/preview") throw Object.assign(new Error("조각을 만들지 못했습니다"), { status: 500 });
  throw new Error("unexpected " + url);
};
vm.createContext(sandbox);
// (the studio's own top level: what create.js reads of the other scripts)
vm.runInContext('var mode = "motion", selection = {}, SERVER = true, manifest = {motions: {}}, rigPaused = false;', sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "catalog", "studio", "create.js"), "utf8"), sandbox,
                { filename: "create.js" });

(async () => {
  const out = {};
  if (scenario === "poll-retry" || scenario === "poll-give-up") {
    await vm.runInContext('pollCreate("j1", {request: "배고파", base: null, imageName: null})', sandbox);
    Object.assign(out, vm.runInContext("({drafts: createDrafts.length, failure: createFailure, job: createJob})", sandbox));
  } else if (scenario === "preview-fail") {
    vm.runInContext('mode = "create"; createDrafts.push({v: 1, draftId: "d1", request: "x"}, {v: 2, draftId: "d2", ' +
                    'request: "y"}); createShown = 2;', sandbox);
    await vm.runInContext("showCreateDraft()", sandbox);
    out.status = element("create-status").textContent;
  }
  Object.assign(out, { polls: seen.polls, stills: seen.stills, played: seen.played, toasts: seen.toasts });
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e.stack || String(e)); process.exit(1); });
