// Avatar Studio (리깅: a pose put together by hand).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 리깅: a pose put together by hand
  // (POST api/rig: pipeline/rig_pose.py makes it one motion, the server stacks it on the avatar like the acting). Every
  // change shows the pose held still at once (a held pose takes a few ms once rigged); ▶ 재생 plays rest → pose →
  // rest; turning on a mark or an effect plays it; 모션 plays one of the avatar's motions whole
  const RIG_TABS = [["look", "시선·머리"], ["eyes", "눈"], ["brows", "눈썹"], ["mouth", "입"], ["fx", "기호·효과"],
                    ["arms", "팔·손"], ["legs", "다리"], ["body", "모션"], ["rules", "관절 허용 범위"], ["outfit", "입은 옷"], ["reflect", "업데이트 필요"]];
  // the menu in the order of the work, the same groups as the 리깅 테스트's (파츠 v2): ① move the avatar, ② the rules every
  // outfit takes, ③ the outfit's own; the face's tabs folded under 얼굴 in ①
  // a special item's motion type, as pipeline/motion_types.py TYPES names it (입은 옷)
  const RIG_TYPE_NAMES = { tub: "통형", animal: "동물형", cat: "고양이" };
  const RIG_FACE_TABS = ["look", "eyes", "brows", "mouth", "fx"];
  const RIG_NAV = [["움직임", ["arms", "legs", "body"], RIG_FACE_TABS], ["공통 규칙", ["rules"]], ["세부 조정", ["outfit"]],
                   ["점검·적용", ["reflect"]]];
  // shape tiles: [label, glyph, channels]; a tile sets its group's channels (the others of the group back to 0)
  const RIG_GROUPS = {
    eyes: { keys: ["eyes_wide", "eye_smile", "lid_heavy", "lid_flat", "lid_angry", "lid_sad", "lid_sulky", "wink", "blink",
                   "blink_L", "blink_R", "squint_L", "squint_R"],
            tiles: [["기본", "● ●", {}], ["크게", "◉ ◉", { eyes_wide: 1 }], ["눈웃음", "◡ ◡", { eye_smile: 0.4 }],
                    ["웃는 눈", "^ ^", { eye_smile: 1 }], ["가늘게", "◒ ◒", { lid_heavy: 0.5 }], ["일자", "— —", { lid_flat: 1 }],
                    ["화난 눈", "◣ ◢", { lid_angry: 1 }], ["슬픈 눈", "◢ ◣", { lid_sad: 1 }], ["시무룩", "◓ ◓", { lid_sulky: 1 }],
                    ["윙크", "● ^", { wink: 1 }], ["감은 눈", "– –", { blink: 1 }]] },
    brows: { keys: ["brow_raise", "brow_low", "brow_angry", "brow_sad", "brow_quirk", "brow_raise_L", "brow_raise_R"],
             tiles: [["기본", "⁻ ⁻", {}], ["올림", "⌒ ⌒", { brow_raise: 1 }], ["내림", "_ _", { brow_low: 1 }],
                     ["화남", "╲ ╱", { brow_angry: 1 }], ["걱정", "╱ ╲", { brow_sad: 1 }], ["한쪽", "_ ⌒", { brow_quirk: 1 }]] },
    mouth: { keys: ["mouth_open", "mouth_oh", "mouth_e", "mouth_o", "mouth_i", "mouth_u", "press_lips", "mouth_flat", "smile",
                    "smile_L", "smile_R", "frown", "mouth_sad", "smirk", "grimace", "pout", "tongue_out"],
             tiles: [["기본", "‿", {}], ["미소", "◡", { smile: 0.5 }], ["활짝", "D", { smile: 1 }], ["아", "○", { mouth_open: 0.8 }],
                     ["작은 o", "o", { mouth_o: 1 }], ["일자", "—", { mouth_flat: 1 }], ["꾹", "‒", { press_lips: 1 }],
                     ["∩", "∩", { frown: 1 }], ["삐죽", "ε", { pout: 1 }], ["한쪽 입꼬리", "‿ˊ", { smirk: 1 }],
                     ["이 드러냄", "▭", { grimace: 1 }], ["메롱", "ᵔpᵔ", { tongue_out: 1 }]] },
  };
  // the postures of the 모아보기 tab's page (tools/joint_split/page.html keeps these two lists word for word,
  // tests/test_lab.py); the 리깅 tab no longer offers them (its arms and legs are set by their angles)
  // [label, glyph, arms {side: [0, forearm]}, heart, gesture]: the shoulders stay put (joint_rules), the elbows fold
  const RIG_ARMS = [["내림", "🙂", { L: [0, 0], R: [0, 0] }, false, null], ["손 흔들기", "👋", { L: [0, 0], R: [0, 0] }, false, "wave"],
                    ["턱 괴기", "🤔", { L: [0, 0], R: [0, 160] }, false, null], ["가슴에 손", "🫶", { L: [0, 0], R: [0, 140] }, true, null],
                    ["한 손 들기", "🙋", { L: [0, 0], R: [0, -110] }, false, null], ["만세", "🙌", { L: [0, 120], R: [0, -120] }, false, null],
                    ["왼손 턱 괴기", "🤔", { L: [0, -160], R: [0, 0] }, false, null], ["두 손 모으기", "🙏", { L: [0, -115], R: [0, 115] }, false, null]];
  // [label, glyph, legs {side: [thigh, shin]}]: thigh_L turns + to open outward, thigh_R - (joint_rules.hip)
  const RIG_LEGS = [["서기", "🧍", { L: [0, 0], R: [0, 0] }], ["벌리기", "🧎", { L: [15, 0], R: [-15, 0] }],
                    ["모으기", "🦵", { L: [-8, 0], R: [8, 0] }], ["무릎 굽히기", "⤵", { L: [10, -20], R: [-10, 20] }],
                    ["한 발 내밀기", "👟", { L: [0, 0], R: [-15, 10] }]];
  const RIG_GLYPH = { exclaim: "!", question: "?", anger: "✳", zzz: "zZ", swirl: "◎", thought: "☁", bulb: "💡",
                      sorry_drop: "💧", sweat: "💦", sigh: "〰", heartbeat: "💗", stars: "✦", wink_star: "★", twinkle: "✧",
                      heart_eyes: "♥ ♥", spiral_eyes: "@ @", welling: "≋", tears: "💧", dark_circles: "◡◡", fear_shade: "▓", fear_lines: "|||",
                      drool: "∫", hop: "⤒", celebrate: "🎉", nod: "↕", shake: "↔", look_around: "👀", wave: "👋", sway: "〜" };
  const RIG_EYE_EFFECTS = ["heart_eyes", "spiral_eyes", "welling", "tears"];
  const RIG_FACE_EFFECTS = ["fear_shade", "fear_lines", "dark_circles", "drool"];
  const rigEmpty = () => ({ face: {}, feel: {}, look: { x: 0, y: 0, head: 0.4 }, marks: [], effects: [],
                            arms: { L: [0, 0], R: [0, 0] }, legs: { L: [0, 0], R: [0, 0] }, heart: false,
                            motion: null, motionSize: 1 });
  let rigOpts = null, rigState = rigEmpty(), rigTab = "arms", rigShown = null, rigBusy = false, rigQueued = null, rigTimer = 0;
  let rigPlayId = 0;  // 중지 moves it on: a play made before it is not shown
  function rigPlaying(on) {
    const btn = $("btn-rig-play");
    btn.textContent = on ? "중지" : "재생"; btn.classList.toggle("stop", on);
  }
  let rigFace = { brows: true, cheeks: true };  // what the avatar's face has (the server says): brows drawn, a 볼 꾸미기
  const rigChannel = (n) => rigOpts?.channels.find((c) => c.name === n);
  const round2 = (v) => Math.round(v * 100) / 100;

  function rigBody(mode) {
    const face = Object.fromEntries(Object.entries(rigState.face).filter(([, v]) => Math.abs(v) > 0.001));
    const feel = Object.fromEntries(Object.entries(rigState.feel).filter(([, v]) => v > 0.001));
    return { selection: effectiveSelection(rigSelection()), face, feel, look: rigState.look, marks: rigState.marks,
             effects: rigState.effects, arms: rigState.arms, legs: rigState.legs, leg_limits: rigEngine?.pkg.legLimits || null,
             heart: rigState.heart, mode,
             ...(rigState.motion && mode === "play" ? { motion: rigState.motion, motion_size: rigState.motionSize } : {}) };
  }
  // (kept for the tests and the engine's own checks, not shown: a failure is a notice)
  function rigStatus(text) {
    $("rig-status").textContent = text || "";
    if (/못했습니다/.test(text || "") && typeof toast === "function") toast(text);
  }
  // 아바타 기본 의상: the avatar of 편집 with its clothes taken off (each a slot's default: the inner top and bottom, the
  // rest none), so a rig is tried on the bare body; off, the avatar as 편집 has it. Kept in this browser.
  const RIG_BARE_SLOTS = ["setup", "top", "bottom", "shoes", "socks", "spitem"];
  const RIG_BARE_KEY = "studio.rig.bare";
  let rigBare = (() => { try { return localStorage.getItem(RIG_BARE_KEY) === "1"; } catch { return false; } })();
  function rigSelection() {
    if (!rigBare) return selection;
    const bare = { ...selection };
    for (const k of RIG_BARE_SLOTS) if (slots[k]) bare[k] = slots[k].required ? slots[k].defaultItemId ?? null : null;
    return bare;
  }
  // one request at a time; while one is out the latest wish waits (a play wins over a held pose)
  function rigSend(mode) {
    if (!SERVER) return;
    if (rigBusy) { rigQueued = rigQueued === "play" ? "play" : mode; return; }
    rigBusy = true;
    const started = performance.now(), playId = rigPlayId;
    if (mode === "play") { rigStatus("재생을 만드는 중…"); rigPlaying(true); }
    fetchJson("api/rig", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(rigBody(mode)) })
      .then((res) => {
        if (!res.lottie) throw new Error("조각이 없는 아이템이 있습니다");
        if (mode === "hold" && rigQueued === "play") return;  // a play is on its way: it draws
        if (mode === "hold" && rigEngine) return;  // the engine draws held poses
        if (mode === "play" && playId !== rigPlayId) return;  // 중지 while it was made
        rigShow(res, mode);
        rigSetFace(res.face || { brows: true });
        const ms = Math.round(performance.now() - started);
        rigStatus(mode === "play" ? `${(res.frames / res.lottie.fr).toFixed(1)}초 재생 · ${ms}ms 만에 만듦`
                                  : `멈춘 포즈 · ${ms}ms` + (res.missing.length ? ` · 빠진 아이템 ${res.missing.length}개` : ""));
        window.studioRigReady = (window.studioRigReady || 0) + 1;  // tests/viewer_rig.js
      })
      .catch((e) => { rigStatus("만들지 못했습니다: " + e.message); if (mode === "play") rigPlaying(false); })
      .finally(() => {
        rigBusy = false;
        const next = rigQueued; rigQueued = null;
        if (next) rigSend(next);
      });
  }
  // the engine prototype (rig_engine.js): the avatar's rig package drawn in the browser, every frame, easing toward
  // what the controls say: no server call while they move. The server makes the plays (▶ 재생, a motion)
  let rigEngine = null, rigEngineSel = "", rigTables = null, rigCanvas = null, rigEngineLoading = null;
  const rigTarget = () => ({ face: rigState.face, feel: rigState.feel, look: rigState.look, arms: rigState.arms,
                             legs: rigState.legs, heart: rigState.heart, marks: rigState.marks, effects: rigState.effects });
  // a leg's (thigh, shin) ranges on this avatar: the rules' (joint_rules, in the options), within its own limits under
  // a skirt (the package's legLimits)
  function rigLegRange(s) {
    const o = rigOpts.legs, lim = rigEngine?.pkg.legLimits || {};
    if (rigLegsFixed()) return { thigh: [0, 0], shin: [0, 0], limited: null };
    let [lo, hi] = o.hip[s];
    const out = lim.hipOut ?? Infinity, inn = lim.hipIn ?? Infinity, knee = Math.min(o.knee[s][1], lim.knee ?? Infinity);
    if (s === "L") { lo = Math.max(lo, -inn); hi = Math.min(hi, out); } else { lo = Math.max(lo, -out); hi = Math.min(hi, inn); }
    return { thigh: [lo, hi], shin: [-knee, knee], limited: Object.keys(lim).length ? lim : null };
  }
  // an avatar whose arms no motion turns (a special item, an animal suit: the package's motionType)
  const rigArmsFixed = () => !!rigEngine && !["human", "legfix"].includes(rigEngine.pkg.motionType || "human");
  // one whose legs no motion turns (an outfit of too many points: "legfix")
  const rigLegsFixed = () => !!rigEngine && rigEngine.pkg.motionType === "legfix";
  function rigClampLegs() {
    if (!rigOpts) return;
    if (rigArmsFixed()) rigState.arms = { L: [0, 0], R: [0, 0] };
    if (rigLegsFixed()) rigState.legs = { L: [0, 0], R: [0, 0] };
    for (const s of ["L", "R"]) {
      const r = rigLegRange(s);
      rigState.legs[s] = [Math.max(r.thigh[0], Math.min(r.thigh[1], rigState.legs[s][0])),
                          Math.max(r.shin[0], Math.min(r.shin[1], rigState.legs[s][1]))];
    }
  }
  // 관절 허용 범위, a preview only (never saved): joint_rules' ranges as the tab shows them (degrees each way), changed here for
  // the tab's sliders and the engine drawing the held pose; ▶ 재생 and every motion made keep the server's
  let rigRules = null, rigRulesBase = null;
  function rigRulesOf(j) {
    return { foldL: -j.elbow.L[0], raiseL: j.elbow.L[1], raiseR: -j.elbow.R[0], foldR: j.elbow.R[1],
             hipOut: j.hip.L[1], hipIn: -j.hip.L[0], knee: j.knee.L[1] };
  }
  function rigApplyRules() {
    if (!rigOpts || !rigRules) return;
    const r = rigRules;
    const elbow = { L: [-r.foldL, r.raiseL], R: [-r.raiseR, r.foldR] };
    const hip = { L: [-r.hipIn, r.hipOut], R: [-r.hipOut, r.hipIn] }, knee = { L: [-r.knee, r.knee], R: [-r.knee, r.knee] };
    rigOpts.arms.fore = elbow;
    rigOpts.legs.hip = hip;
    rigOpts.legs.knee = knee;
    if (rigEngine?.pkg.joints) Object.assign(rigEngine.pkg.joints, { elbow, hip, knee });
    for (const s of ["L", "R"]) rigState.arms[s] = [0, Math.max(elbow[s][0], Math.min(elbow[s][1], rigState.arms[s][1]))];
    rigClampLegs();
    renderRigSummary();
    rigHold();
  }
  // 저장 (POST api/joint-rules): catalog/joint_rules.json written and the server run again to read it; the page reloaded
  // once the server answers with the rules saved (the old one answers a moment longer with the old)
  async function saveRigRules() {
    const r = rigRules, b = rigRulesBase;
    const names = { foldL: "왼팔 접기", raiseL: "왼팔 들기", raiseR: "오른팔 들기", foldR: "오른팔 접기", hipOut: "엉덩이 벌리기",
                    hipIn: "엉덩이 모으기", knee: "무릎" };
    const changes = Object.keys(r).filter((k) => r[k] !== b[k]).map((k) => `${names[k]} ${b[k]}° → ${r[k]}°`);
    if (!confirm(`관절 허용 범위를 저장합니다.\n\n${changes.join("\n")}\n\n` +
      "· 범위에 걸리는 모션은 조각이 낡은 것이 되어 모션 탭에서 다시 생성해야 합니다.\n" +
      "· 다리 범위를 넓히면 치마·코트 밖으로 다리가 나오는지 tools/outfit_check.py로 확인합니다.\n" +
      "· 엔진 기준 파일을 다시 만들어야 합니다(engine/scripts/fixtures.sh → cargo test).\n" +
      "· catalog/joint_rules.json(git 파일)이 바뀝니다. 서버가 다시 켜집니다.")) return;
    $("btn-rig-rules-save").disabled = true;
    try {
      await fetchJson("api/joint-rules", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(r) });
    } catch (e) { toast("관절 허용 범위를 저장하지 못했습니다: " + e.message); $("btn-rig-rules-save").disabled = false; return; }
    rigStatus("관절 허용 범위를 저장했습니다. 서버가 다시 켜집니다…");
    const asked = Date.now();
    while (Date.now() - asked < 60000) {
      await new Promise((res) => setTimeout(res, 500));
      try {
        const now = rigRulesOf((await fetchJson("api/rig/options")).joints);
        if (Object.keys(r).every((k) => now[k] === r[k])) { location.reload(); return; }
      } catch { /* (down while it starts again) */ }
    }
    toast("서버가 돌아오지 않습니다");
  }
  async function rigEnsureEngine() {
    const key = JSON.stringify(effectiveSelection(rigSelection()));
    if (rigEngine && rigEngineSel === key) return rigEngine;
    if (rigEngineLoading?.key === key) return rigEngineLoading.promise;
    const promise = (async () => {
      const started = performance.now();
      rigStatus("");
      rigNeed = { kind: "preparing", msg: "" }; renderRigNeed();  // the bar over the tab says so till it is ready
      let pkg;
      try {
        rigTables = rigTables || await fetchJson("api/rig/channels");
        pkg = await fetchJson("api/rig/package", { method: "POST", headers: { "Content-Type": "application/json" },
                                                   body: JSON.stringify({ selection: effectiveSelection(rigSelection()) }) });
      } catch (e) {
        if (rigEngineLoading?.key === key) { rigNeed = { kind: "failed", msg: e.message }; renderRigNeed(); }
        throw e;
      }
      if (rigEngine) rigEngine.stop();
      rigEngine = new RigEngine(pkg, rigTables);
      rigEngineSel = key;
      if (rigRules && pkg.joints) {  // (the 관절 허용 범위 previewed: this avatar's engine takes them too)
        const r = rigRules;
        Object.assign(pkg.joints, { elbow: { L: [-r.foldL, r.raiseL], R: [-r.raiseR, r.foldR] },
                                    hip: { L: [-r.hipIn, r.hipOut], R: [-r.hipOut, r.hipIn] }, knee: { L: [-r.knee, r.knee], R: [-r.knee, r.knee] } });
      }
      rigSetFace(pkg.face || { brows: true });
      rigClampLegs();  // (another avatar's skirt: the legs within its limits)
      if (["legs", "arms", "outfit"].includes(rigTab)) renderRigPane();
      renderRigLimits(); renderRigSummary();
      rigEngine.setTarget(rigTarget()); rigEngine.snap();
      rigStatus(`엔진 준비됨 · ${Math.round(performance.now() - started)}ms`);
      rigNeed = { kind: "", msg: "" }; renderRigNeed();  // (the items left out, if any, are said there)
      return rigEngine;
    })();
    rigEngineLoading = { key, promise };
    try { return await promise; } finally { if (rigEngineLoading?.key === key) rigEngineLoading = null; }
  }
  // the engine's canvas in the preview, over nothing (a play's Lottie taken away)
  function rigShowEngine() {
    const frame = $("frame");
    if (!rigEngine || mode !== "rig") return;
    (frame._anims || []).forEach((a) => a.destroy()); frame._anims = [];
    frame.querySelectorAll(".layer").forEach((el) => el.remove());
    if (!rigCanvas) { rigCanvas = document.createElement("canvas"); rigCanvas.className = "rig-canvas"; }
    if (rigCanvas.parentNode !== frame) frame.appendChild(rigCanvas);
    rigCanvas.hidden = false;
    const bg = rigEngine.pkg.background;
    frame.style.background = bg ? `rgb(${bg.map((v) => Math.round(v * 255)).join(",")})` : "#fff";
    if (!rigEngine._raf) rigEngine.start(rigCanvas);
    $("scrub").max = "0"; playerLength(0); $("btn-play").textContent = "▶";
    rigShown = null; rigPlaying(false);
  }
  function rigStopEngine() { if (rigEngine) rigEngine.stop(); }
  const rigHold = () => {
    if (!rigEngine) { rigEnsureEngine().then(rigHold).catch(() => {}); return; }  // (a failure is said in the bar)
    rigEngine.setTarget(rigTarget());
    const was = !!rigEngine._raf;
    rigShowEngine();
    if (!was || !/실시간/.test($("rig-status").textContent)) rigStatus("실시간 (엔진)");
    window.studioRigEngine = rigEngine;  // tests/viewer_rig.js
    window.studioRigReady = (window.studioRigReady || 0) + 1;
  };
  // the new pose drawn over the old one, the old taken away once the new is up (no blank frame between)
  function rigShow(res, mode) {
    rigShown = { res, mode, selection: JSON.stringify(effectiveSelection(rigSelection())) };
    const frame = $("frame");
    rigStopEngine();
    if (rigCanvas) rigCanvas.hidden = true;
    frame._active = 0;
    frame.style.background = resolveAvatar(rigSelection()).background || "#fff";
    const old = [...frame.querySelectorAll(".layer")], oldAnims = frame._anims || [];
    const holder = document.createElement("div");
    holder.className = "layer";
    frame.appendChild(holder);
    const play = mode === "play";
    const anim = lottie.loadAnimation({ container: holder, renderer: "svg", loop: play && $("loop").checked, autoplay: false,
                                        animationData: res.lottie });
    anim.addEventListener("DOMLoaded", () => {
      oldAnims.forEach((a) => a.destroy()); old.forEach((el) => el.remove());
      rigPlaying(play);
      if (play) { rigPaused = false; anim.goToAndPlay(0, true); } else { rigPaused = true; anim.goToAndStop(res.lottie.op > 1 ? 1 : 0, true); }
      $("btn-play").textContent = rigPaused ? "▶" : "❚❚";
    });
    anim.setSpeed(Number($("speed").value));
    frame._anims = [anim];
    $("scrub").max = String(res.lottie.op - 1);
    const show = () => {
      $("scrub").value = String(Math.floor(anim.currentFrame));
      playerLength(res.lottie.op, res.lottie.fr);
    };
    anim.addEventListener("enterFrame", show);
    anim.addEventListener("complete", () => { rigPaused = true; $("btn-play").textContent = "▶"; rigPlaying(false); });
    show();
  }

  // ---- controls
  function rigSlider(name, label, { lo, hi, step = 0.01, value, onInput, fmt, deg, blocked } = {}) {  // deg: an angle, typed too; blocked: why it does nothing here
    const ch = rigChannel(name);
    lo = lo ?? ch?.lo ?? 0; hi = hi ?? ch?.hi ?? 1;
    const v = value ?? rigState.face[name] ?? 0;
    const text = fmt ? fmt(v) : round2(v);
    return `<div class="rig-slider${Math.abs(v) > 0.001 ? " on" : ""}${blocked ? " blocked" : ""}" data-slider="${esc(name)}" title="${esc(blocked || "두 번 누르면 0으로")}">
      <label><b>${esc(label ?? ch?.label ?? name)}</b>${deg ? `<span><input type="number" min="${lo}" max="${hi}" step="${step}" value="${v}"${blocked ? " disabled" : ""}>°</span>` : `<output>${text}</output>`}</label>
      <input type="range" min="${lo}" max="${hi}" step="${step}" value="${v}"${blocked ? " disabled" : ""}></div>`;
  }
  function rigTiles(items, pressed, blocked = () => "") {  // items: [key, glyph, label]; blocked: why it cannot be turned on
    return `<div class="rig-tiles">${items.map(([k, g, label]) => {
      const why = pressed(k) ? "" : blocked(k);
      return `<button type="button" data-tile="${esc(k)}" aria-pressed="${pressed(k)}"${why ? ` disabled title="${esc(why)}"` : ""}><b>${esc(g)}</b>${esc(label)}</button>`;
    }).join("")}</div>`;
  }
  // an effect standing where one that is on stands (하트 눈 · 나선 눈, both in the pupils' place: rig_pose.EFFECT_EXCLUSIVE)
  const rigEffectBlocked = (k) => {
    const other = (rigOpts.exclusive?.effects || []).filter((g) => g.includes(k))
      .flatMap((g) => g.filter((x) => x !== k && rigState.effects.includes(x)))[0];
    return other ? `${rigOpts.effects[other]}와 같은 자리라 함께 켤 수 없어요` : "";
  };
  // a joystick in a card: its name over it, a chevron at each end (hints: what up, down, left, right do), a slider under it
  const JOY_CHEVRON = `<svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M3 7.5 6 4.5 9 7.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  function rigJoy(id, label, x, y, hints, under = "") {
    const ends = ["up", "down", "left", "right"].map((d, i) => `<i class="joy-end ${d}" title="${esc(hints[i])}">${JOY_CHEVRON}</i>`).join("");
    return `<div class="joy"><b>${esc(label)}</b><div class="joy-pad" id="${id}" title="끌어서 움직이고(방향키로도), 두 번 누르면 가운데로"
      aria-label="${esc(label)}: ${esc(hints.join("·"))}">${ends}
      <div class="joy-knob" style="left:${50 + 40 * x}%;top:${50 + 40 * y}%"></div></div>${under}</div>`;
  }
  // a joystick: the knob follows the pointer inside the circle (x, y in -1..1); onMove at every move
  function wireJoy(pad, onMove) {
    const knob = pad.querySelector(".joy-knob");
    const put = (x, y) => { knob.style.left = `${50 + 40 * x}%`; knob.style.top = `${50 + 40 * y}%`; onMove(round2(x), round2(y)); };
    const at = (e) => {
      const r = pad.getBoundingClientRect();
      let x = (e.clientX - r.left - r.width / 2) / (r.width * 0.4), y = (e.clientY - r.top - r.height / 2) / (r.height * 0.4);
      const d = Math.hypot(x, y);
      if (d > 1) { x /= d; y /= d; }
      put(x, y);
    };
    pad.onpointerdown = (e) => { pad.setPointerCapture(e.pointerId); pad.classList.add("drag"); at(e); };
    pad.onpointermove = (e) => { if (pad.hasPointerCapture(e.pointerId)) at(e); };
    pad.onpointerup = (e) => { pad.releasePointerCapture(e.pointerId); pad.classList.remove("drag"); };
    pad.ondblclick = () => put(0, 0);
    // the arrow keys nudge it (focus it first: a click, or Tab)
    pad.tabIndex = 0;
    pad.onkeydown = (e) => {
      const step = { ArrowLeft: [-0.1, 0], ArrowRight: [0.1, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] }[e.key];
      if (!step) return;
      e.preventDefault();
      const cur = [(parseFloat(knob.style.left) - 50) / 40, (parseFloat(knob.style.top) - 50) / 40];
      let [x, y] = [cur[0] + step[0], cur[1] + step[1]];
      const d = Math.hypot(x, y);
      if (d > 1) { x /= d; y /= d; }
      put(x, y);
    };
  }
  const tileOn = (group, face) => Object.entries(face).every(([k, v]) => Math.abs((rigState.face[k] || 0) - v) < 0.001) &&
    RIG_GROUPS[group].keys.every((k) => k in face || !rigState.face[k]);
  const rigFolded = new Set();  // the 세부 조정 folded by hand: open till then, kept folded through the pane's redraws
  // why a slider does nothing with the shape or the effect that is on (face_channels.controls): "" when it moves
  const RIG_EYES_SHUT = ["pupil_size", "teary", "eyes_wide", "lid_heavy", "lid_flat", "lid_angry", "lid_sad", "lid_sulky",
                         "wink", "blink_L", "blink_R", "squint_L", "squint_R"];
  const RIG_GATES = ["eye_smile", "blink", "smile", "mouth_sad", "brow_raise", "brow_sad"];  // a slider that changes what the others can do
  function rigSliderBlocked(k) {
    const f = rigState.face, swap = rigState.effects.find((e) => e === "heart_eyes" || e === "spiral_eyes");
    if ((f.eye_smile || 0) >= 0.5 && k !== "eye_smile" && (RIG_EYES_SHUT.includes(k) || k === "blink"))
      return "웃는 눈(^ ^)은 눈이 선으로 바뀌어 움직이지 않아요";
    if ((f.blink || 0) >= 0.999 && RIG_EYES_SHUT.includes(k)) return "감은 눈에서는 보이지 않아요";
    if (swap && (k === "pupil_size" || k === "teary")) return `${rigOpts.effects[swap]}이 눈동자 자리를 대신해 움직이지 않아요`;
    if (k === "asym" && !["smile", "mouth_sad", "brow_raise", "brow_sad"].some((c) => f[c]) && !Object.keys(rigState.feel).length)
      return "미소·슬픈 입(또는 눈썹 올림·걱정)이 있을 때만 한쪽으로 기울어요";
    return "";
  }
  function rigGroupPane(group, title, extra = "", more = []) {  // more: sliders in 세부 조정 that the tiles leave alone
    const g = RIG_GROUPS[group], keys = [...g.keys, ...more];
    return `<h3>${title}</h3>${rigTiles(g.tiles.map(([label, glyph], i) => [`${group}:${i}`, glyph, label]),
                                        (k) => tileOn(group, g.tiles[Number(k.split(":")[1])][2]))}
      ${extra}
      <details data-group="${group}"${rigFolded.has(group) ? "" : " open"}><summary>세부 조정</summary>
        <div class="rig-sliders">${keys.map((k) => rigSlider(k, null, { blocked: rigSliderBlocked(k) })).join("")}</div></details>`;
  }
  const toggles = (keys, list, labels, blocked) => rigTiles(keys.map((k) => [k, RIG_GLYPH[k] || "•", labels[k]]), (k) => list.includes(k), blocked);

  function rigPaneHtml() {
    const o = rigOpts, f = rigState.face;
    switch (rigTab) {
      case "look": return `<h3 class="rig-head">방향<button type="button" id="btn-rig-front">정면으로</button></h3>
        <div class="joys">
          ${rigJoy("joy-look", "시선", rigState.look.x, rigState.look.y, ["위", "아래", "왼쪽", "오른쪽"],
                   rigSlider("look_head", "시선 따라 머리도", { lo: 0, hi: 1, value: rigState.look.head }))}
          ${rigJoy("joy-head", "고개", f.head_turn || 0, f.head_pitch || 0, ["턱 듦", "숙임", "왼쪽", "오른쪽"],
                   rigSlider("head_tilt", "고개 기울임"))}
        </div>
        <div class="note">끄덕임·도리도리·두리번거리기 같은 머리 동작은 모션 탭에 있어요.</div>`;
      case "eyes": return rigGroupPane("eyes", "눈 모양", "", ["pupil_size", "teary"]) + `<h3>눈 효과</h3>${toggles(RIG_EYE_EFFECTS, rigState.effects, o.effects, rigEffectBlocked)}`;
      case "brows": return rigGroupPane("brows", "눈썹") + `<div class="note">눈썹이 그려진 얼굴(인상 2)은 그 눈썹이, 나머지 얼굴은 필요할 때 생기는 눈썹이 움직입니다.</div>`;
      case "mouth": return rigGroupPane("mouth", "입 모양", `<div class="rig-sliders" style="margin-top:12px">${rigSlider("asym", "좌우 비대칭", { blocked: rigSliderBlocked("asym") })}</div>`);
      case "fx": return `<h3>머리 위 기호 (여러 개 켤 수 있음)</h3>${toggles(Object.keys(o.marks), rigState.marks, o.marks)}
        <h3>얼굴 효과</h3>${toggles(RIG_FACE_EFFECTS, rigState.effects, o.effects)}
        <h3>얼굴 색</h3><div class="rig-sliders">${["flush_red", "blush"].map((k) => rigSlider(k)).join("")}
          ${rigSlider("cheek_raise", null, { blocked: rigFace.cheeks ? "" : "볼 꾸미기 아이템이 있을 때만 움직여요" })}</div>`;
      case "arms": {
        const side = (s, name) => {
          const [lo, hi] = rigArmsFixed() ? [0, 0] : o.arms.fore[s];
          const foreLabel = s === "R" ? "팔꿈치 (− 들기 · + 몸 앞으로 접기)" : "팔꿈치 (− 몸 앞으로 접기 · + 들기)";
          return `<div><h4>${name}</h4>
            ${rigSlider(`arm_${s}_fore`, foreLabel, { lo, hi, step: 1, value: rigState.arms[s][1], deg: true,
                        blocked: rigArmsFixed() ? "이 옷은 팔이 몸판에 붙어 그려져 팔을 움직이지 않아요" : "" })}</div>`;
        };
        return `<h3>팔 각도</h3><div class="rig-side">${side("L", "왼팔 (화면 왼쪽)")}${side("R", "오른팔 (화면 오른쪽)")}</div>
          <h3>손 위</h3>${rigTiles([["heart", "💗", "하트 표시"]], () => rigState.heart)}
          <div class="note">어깨는 고정이고 팔꿈치만 굽힙니다(어깨를 돌리면 옷의 겨드랑이가 벌어져요). 몸 앞으로 접은 팔은 몸 위에 그려지고, 두 팔이 겹치면 오른팔이 위입니다. 손에 든 아이템은 팔이 움직이는 동안 사라집니다.</div>`;
      }
      case "legs": {
        const side = (s, name) => {
          const r = rigLegRange(s);
          const hipLabel = s === "L" ? "엉덩이 (− 모으기 · + 벌리기)" : "엉덩이 (− 벌리기 · + 모으기)";
          const none = (range) => (range[0] !== 0 || range[1] !== 0 ? "" : rigLegsFixed()
            ? "꼭짓점이 너무 많은 옷이라 다리를 움직이지 않아요" : "이 옷에서는 다리가 옷 밖으로 나와 막혀 있어요");
          return `<div><h4>${name}</h4>
            ${rigSlider(`leg_${s}_thigh`, hipLabel, { lo: r.thigh[0], hi: r.thigh[1], step: 1, value: rigState.legs[s][0], deg: true, blocked: none(r.thigh) })}
            ${rigSlider(`leg_${s}_shin`, "무릎", { lo: r.shin[0], hi: r.shin[1], step: 1, value: rigState.legs[s][1], deg: true, blocked: none(r.shin) })}</div>`;
        };
        const lim = rigLegRange("L").limited;
        return `<h3>다리 각도</h3><div class="rig-side">${side("L", "왼다리 (화면 왼쪽)")}${side("R", "오른다리 (화면 오른쪽)")}</div>
          <div class="note">정면을 보는 캐릭터라 다리는 옆으로 벌리기·모으기와 무릎 굽히기만 됩니다. 두 다리가 겹치면 오른다리가 위입니다.${
            lim ? ` 이 아바타는 치마·코트 밖으로 다리가 나오지 않게 벌리기 ${lim.hipOut}°, 모으기 ${lim.hipIn}°, 무릎 ${lim.knee}°까지만 됩니다.` : ""}</div>`;
      }
      // 모션: every motion of the avatar (the motion tab's: the code's and the designer's), one at a time, played whole
      case "body": {
        const names = rigMotionNames();
        const group = (title, list) => (list.length ? `<h4 class="rig-motion-group">${esc(title)}</h4>` +
          rigTiles(list.map((n) => [`motion:${n}`, "", motionLabel(n)]), (k) => rigState.motion === k.slice(7)).replace('class="rig-tiles"', 'class="rig-tiles text"') : "");
        const of = (kind) => names.filter((n) => motionKind(n) === kind);
        return `<h3>모션 (하나씩, 누르면 재생)</h3>${names.length
            ? group("동작", of("동작")) + group("감정", of("감정")) + group("기타", names.filter((n) => !["동작", "감정"].includes(motionKind(n))))
            : `<p class="note">모션 목록을 읽는 중입니다…</p>`}
          <details data-group="body"${rigFolded.has("body") ? "" : " open"}><summary>세부 조정</summary><div class="rig-sliders">
            ${rigSlider("motion_size", "모션 크기", { lo: 0.5, hi: 1.5, value: rigState.motionSize, fmt: (v) => `${round2(v)}배`,
                        blocked: rigState.motion ? "" : "모션을 고르면 조절할 수 있어요" })}</div></details>
          <div class="note">모션 탭과 같은 모션을 얼굴·기호까지 그대로 재생합니다. 모션 크기는 몸·머리·팔·다리가 움직이는 양이고, 관절 범위(관절 허용 범위) 안에서 잘립니다. 다른 탭에서 정한 얼굴·자세는 모션을 재생하는 동안 쓰지 않아요.</div>`;
      }
      // ③ 입은 옷: the clothes the preview shows (편집's, or the inner wear with 기본 의상), a row each with what is its
      // own: the legs' reach under it (a skirt, a coat), the motion type it sets (arms or legs kept still)
      case "outfit": {
        if (!rigEngine) return `<p class="note">옷을 읽는 중입니다…</p>`;
        const worn = rigEngine.pkg.worn || [];
        const inner = (w) => w.item === slots[w.slot]?.defaultItemId;
        const own = (w) => {
          if (w.missing) return "생성 전이라 아바타에서 빠져 보입니다";
          if (w.motionType === "legfix") return "다리 고정(꼭짓점이 너무 많은 옷)";
          if (w.motionType === "suit") return "팔 고정(동물 옷·기모노)";
          if (w.motionType) return `팔 고정(모션 타입 ${esc(RIG_TYPE_NAMES[w.motionType] || w.motionType)})`;
          const l = w.legLimits;
          return l ? `다리 벌리기 ${l.hipOut}° · 모으기 ${l.hipIn}° · 무릎 ${l.knee}°까지(옷 밖으로 나오지 않게)` : "—";
        };
        const rows = worn.filter((w) => !inner(w));
        return `<h3>입은 옷</h3>${rows.length
          ? `<table class="rig-worn">${rows.map((w) => `<tr data-worn="${esc(w.slot)}/${esc(w.item)}"><th>${esc(slotLabel(w.slot) || w.slot)}</th>
              <td><code>${esc(w.item)}</code></td><td>${own(w)}</td></tr>`).join("")}</table>`
          : `<p class="note">${rigBare ? "기본 의상(속옷)이라" : "입은 옷이 속옷뿐이라"} 옷마다 정한 값이 없습니다.</p>`}
          <p class="note">프리뷰에 보이는 옷만 나옵니다. 옷마다 값을 바꾸고 저장하는 것은 다음에 더합니다.</p>`;
      }
      // ④ 반영: what a save leaves to be made again (filled by renderRigReflect: the server's check and the manifest)
      case "reflect": return `<h3>업데이트 필요</h3><div id="rig-reflect"><p class="note">확인하는 중…</p></div>`;
      case "rules": {
        const r = rigRules, b = rigRulesBase;
        const rule = (k, label, hi) => rigSlider(`rule:${k}`, `${label} (저장된 값 ${b[k]}°)`, { lo: 0, hi, step: 1, value: r[k], deg: true });
        const changed = Object.keys(r).some((k) => r[k] !== b[k]);
        const app = !!window.AVATAR_APP;
        return `<div class="warn" style="margin:0 0 10px">저장하기 전에는 미리보기입니다. 모션 생성·▶ 재생·엔진·다른 탭은 저장된 값(<code>catalog/joint_rules.json</code>)을 씁니다.${
            app ? " 앱에서는 저장할 수 없습니다(스튜디오 개발 환경에서 저장합니다)." : ""}</div>
          <h3>팔꿈치</h3><div class="rig-side"><div><h4>왼팔 (화면 왼쪽)</h4>${rule("foldL", "몸 앞으로 접기", 180)}${rule("raiseL", "바깥으로 들기", 180)}</div>
            <div><h4>오른팔 (화면 오른쪽)</h4>${rule("foldR", "몸 앞으로 접기", 180)}${rule("raiseR", "바깥으로 들기", 180)}</div></div>
          <h3>다리</h3><div class="rig-sliders">${rule("hipOut", "엉덩이 벌리기", 60)}${rule("hipIn", "엉덩이 모으기", 45)}${rule("knee", "무릎 굽히기", 90)}</div>
          <div class="row" style="margin-top:10px"><button type="button" id="btn-rig-rules-reset"${changed ? "" : " disabled"}>저장된 값으로</button>
            ${app ? "" : `<button type="button" class="primary" id="btn-rig-rules-save"${changed ? "" : " disabled"}
              title="모든 모션과 엔진이 쓰는 관절 허용 범위를 바꿉니다. 서버가 다시 켜집니다">저장</button>`}</div>
          <div class="note">바꾼 범위는 팔·손, 다리 탭의 슬라이더 끝과 이 프리뷰에 바로 적용됩니다. 치마·코트 아래 다리는 그 옷의 한계(<code>leg_limits</code>)가 더 좁으면 그 한계까지만 움직입니다. 어깨는 고정입니다.</div>`;
      }
    }
    return "";
  }
  // a face without drawn brows (인상 1·3·4): no 눈썹 tab, and no brow values left set out of sight. An avatar without
  // a 볼 꾸미기 (facedeco, the only part on the cheeks bone): 볼 올림 held at 0, its slider off
  function rigSetFace(face) {
    face = { brows: true, cheeks: true, ...face };
    if (face.brows === rigFace.brows && face.cheeks === rigFace.cheeks) return;
    rigFace = face;
    let had = false;
    if (!face.brows) {
      had = RIG_GROUPS.brows.keys.some((k) => rigState.face[k]);
      RIG_GROUPS.brows.keys.forEach((k) => delete rigState.face[k]);
      if (rigTab === "brows") rigTab = "look";
    }
    if (!face.cheeks && rigState.face.cheek_raise) { had = true; delete rigState.face.cheek_raise; }
    renderRigPane();
    if (had) rigHold();
    renderRigNav();
    renderRigSummary();
  }
  // what this avatar cannot do in the tab, and why (the rules the controls keep: rigSetFace, rig_pose.EFFECT_EXCLUSIVE)
  function renderRigLimits() {
    const limits = [];
    if (!rigFace.brows) limits.push("눈썹이 그려지지 않은 얼굴이라 <b>눈썹</b> 탭이 없어요(눈썹은 인상 2에만 있음).");
    if (!rigFace.cheeks) limits.push("볼 꾸미기 아이템이 없어 <b>볼 올림</b>이 막혀 있어요(볼 올림은 그 아이템만 움직임).");
    for (const g of rigOpts?.exclusive?.effects || [])
      limits.push(`<b>${g.map((k) => esc(rigOpts.effects[k])).join("·")}</b>은 같은 자리에 그려져 하나만 켤 수 있어요.`);
    limits.push("<b>어깨</b>는 고정이에요(팔꿈치·엉덩이·무릎만 굽힘).");
    if (rigLegsFixed()) limits.push("꼭짓점이 너무 많은 옷이라 <b>다리</b>는 움직이지 않아요.");
    if (rigArmsFixed()) limits.push("팔을 움직이면 어긋나는 옷(동물 옷·기모노·스페셜 아이템)이라 <b>팔</b>은 움직이지 않아요.");
    const leg = rigEngine?.pkg.legLimits;
    if (leg) limits.push(`치마·코트 밖으로 다리가 나오지 않게 <b>다리</b>는 벌리기 ${leg.hipOut}°, 모으기 ${leg.hipIn}°, 무릎 ${leg.knee}°까지만 돼요.`);
    $("rig-limits").innerHTML = `<ul style="margin:0;padding-left:18px">${limits.map((l) => `<li>${l}</li>`).join("")}</ul>`;
  }
  let rigFaceOpen = RIG_FACE_TABS.includes(rigTab);
  function renderRigNav() {
    renderRigLimits();
    const shown = (t) => (t !== "brows" || rigFace.brows) && (t !== "reflect" || !window.AVATAR_APP);  // (반영: not the app's)
    const tab = (t, cls) => `<button type="button" data-tab="${t}"${cls ? ` class="${cls}"` : ""}${cls && !rigFaceOpen ? " hidden" : ""} aria-pressed="${t === rigTab}">${
      esc(RIG_TABS.find(([k]) => k === t)[1])}</button>`;
    $("rig-nav").innerHTML = RIG_NAV.filter(([, tabs, face]) => face || tabs.some(shown)).map(([label, tabs, face]) => `<div class="rig-nav-group">${esc(label)}</div>` +
      tabs.filter(shown).map((t) => tab(t)).join("") +
      (face ? `<button type="button" class="rig-nav-fold" aria-expanded="${rigFaceOpen}">얼굴 ${rigFaceOpen ? "▾" : "▸"}</button>` +
              face.filter(shown).map((t) => tab(t, "rig-nav-sub")).join("") : "")).join("");
    $("rig-nav").querySelector(".rig-nav-fold").onclick = () => { rigFaceOpen = !rigFaceOpen; renderRigNav(); renderRigSummary(); };
    $("rig-nav").querySelectorAll("button[data-tab]").forEach((b) => b.onclick = () => {
      rigTab = b.dataset.tab;
      $("rig-nav").querySelectorAll("button[data-tab]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      renderRigPane();
    });
  }
  function rigSetGroup(group, face) {
    for (const k of RIG_GROUPS[group].keys) delete rigState.face[k];
    Object.assign(rigState.face, face);
  }
  const toggleIn = (list, k) => (list.includes(k) ? list.filter((x) => x !== k) : [...list, k]);
  // 반영: after a save (관절 허용 범위, a motion, the 리깅 테스트's files), what is to be made again: the items whose motions'
  // pieces no longer match (the manifest: made with older motions or rules; 다시 생성), the engine's references (their
  // sources changed: a developer runs engine/scripts/fixtures.sh and cargo test), the 리깅 테스트's page (its saved files
  // not in it: 다시 만들기)
  // 다시 생성 goes on by itself: a job a group, the next once the one before is done (renderRig draws this again then),
  // each group once (one that failed stays listed, not tried again and again); null when not going
  let rigReflectRun = null;
  async function renderRigReflect() {
    const box = $("rig-reflect");
    if (!box) return;
    let info;
    try { info = await fetchJson("api/rig/reflect"); }
    catch (e) { box.innerHTML = `<p class="note">확인하지 못했습니다: ${esc(e.message)}</p>`; return; }
    if (!$("rig-reflect")) return;  // (another tab picked meanwhile)
    // the pieces made once and out of date now (made with older motions, rules or settings: catalog_rig.is_current), each
    // item with its motions; a motion an item never had is the motion tab's to make, not a save's
    const now = manifest ? manifest.motionsNow || Object.keys(manifest.motions || {}) : [];
    const stale = Object.entries(manifest?.items || {}).filter(([k, e]) => !k.startsWith("base/") && !e.error)
      .map(([k, e]) => [k, now.filter((n) => e.motions?.[n] && !(e.ready || []).includes(n))]).filter(([, ms]) => ms.length);
    // a job makes its motions for each of its items: the items whose list is alike go together, one group a job
    const groups = new Map();
    for (const [k, ms] of stale) { const key = ms.join(","); groups.set(key, [...(groups.get(key) || []), k]); }
    const first = [...groups.entries()].sort((x, y) => y[1].length - x[1].length)
      .find(([key]) => !rigReflectRun?.done.has(key));
    if (rigReflectRun && !jobBusy()) {
      if (first) { rigReflectRun.done.add(first[0]); rigReflectRun.step++; startJob({ items: first[1].map((k) => k.split("/")), motions: first[0].split(",") }); }
      else rigReflectRun = null;
    }
    const busy = jobBusy();
    const row = (title, ok, body) => `<div class="rig-reflect-row ${ok ? "ok" : "todo"}"><b>${ok ? "✓" : "●"} ${title}</b>${body}</div>`;
    const names = (list) => list.slice(0, 8).map(esc).join(", ") + (list.length > 8 ? ` 외 ${list.length - 8}개` : "");
    box.innerHTML =
      row("모션 조각", !stale.length, stale.length
        ? `<p class="note">만든 뒤 모션·관절 허용 범위·설정이 바뀌어 낡은 조각이 있는 아이템 ${stale.length}개:
             ${names(stale.map(([k, ms]) => `${k} (${ms.length === now.length ? "모든 모션" : ms.map(motionLabel).join(", ")})`))}</p>
           <button type="button" class="primary" id="btn-reflect-gen" ${jobBusy() || !first ? "disabled" : ""}>${rigReflectRun
             ? `생성 중… (${rigReflectRun.step}/${rigReflectRun.total})` : jobBusy() ? "생성 중…" : `다시 생성 (아이템 ${stale.length}개)`}</button>
           ${!first && !rigReflectRun ? `<p class="note">다시 생성했지만 낡은 조각이 남았습니다. 모션 탭의 작업 기록에서 오류를 봅니다.</p>`
             : groups.size > 1 ? `<p class="note">낡은 모션이 서로 다른 아이템이 있어 ${groups.size}번에 나눠 차례로 만듭니다(한 번 누르면 끝까지).</p>` : ""}`
        : `<p class="note">만든 모션 조각이 모두 지금 모션·관절 허용 범위·설정과 맞습니다. 만든 적 없는 모션은 모션 탭에서 만듭니다.</p>`) +
      row("엔진 기준 파일", info.engine.checked && !info.engine.changed.length, !info.engine.checked
        ? `<p class="note">기준 파일(<code>engine/fixtures/out/sources.json</code>)이 없어 확인하지 않았습니다.</p>`
        : info.engine.changed.length
          ? `<p class="note">기준 파일을 만든 뒤 바뀐 원본 ${info.engine.changed.length}개: ${names(info.engine.changed)}.
             이 맥에서 <code>engine/scripts/fixtures.sh</code> → <code>cd engine &amp;&amp; cargo test</code>로 다시 만들어 엔진과 어긋나지 않았는지 봅니다(기준 파일은 git에서 빠져 있어 맥마다 만듭니다).</p>`
          : `<p class="note">기준 파일이 지금 원본과 같습니다.</p>`) +
      row("리깅 테스트 페이지", !info.rigTest.stale.length, info.rigTest.stale.length
        ? `<p class="note">저장했지만 페이지에 아직 들어가지 않은 파일: ${names(info.rigTest.stale)}. 스튜디오에서는 바로 보이고, 파일로 연 페이지와 앱에 보이려면 다시 만듭니다.</p>
           <button type="button" id="btn-reflect-page">페이지 다시 만들기</button>`
        : `<p class="note">저장한 조각·엉덩이 폭·관절 허용 범위가 모두 페이지에 들어 있습니다.</p>`);
    const gen = $("btn-reflect-gen");
    if (gen) gen.onclick = () => { rigReflectRun = { done: new Set(), step: 0, total: groups.size }; renderRigReflect(); };
    const page = $("btn-reflect-page");
    if (page) page.onclick = async () => {
      page.disabled = true; page.textContent = "만드는 중…";
      try { await fetchJson("api/rig-test/build", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); }
      catch (e) { toast("페이지를 다시 만들지 못했습니다: " + e.message); }
      renderRigReflect();
    };
  }
  // the motions 모션 lists: the motion tab's (manifest: the code's and the designer's), as they are now
  const rigMotionNames = () => (manifest ? manifest.motionsNow || Object.keys(manifest.motions || {}) : []);
  function renderRigPane() {
    const pane = $("rig-pane");
    pane.innerHTML = rigPaneHtml();
    if (rigTab === "reflect") renderRigReflect();
    pane.querySelectorAll("details[data-group]").forEach((d) => d.ontoggle = () => {
      if (d.open) rigFolded.delete(d.dataset.group); else rigFolded.add(d.dataset.group);
    });
    pane.querySelectorAll("[data-slider]").forEach((el) => {
      const input = el.querySelector("input[type=range]"), typed = el.querySelector("input[type=number]"), out = el.querySelector("output"), name = el.dataset.slider;
      input.oninput = () => {
        const v = Number(input.value);
        if (name === "look_head") rigState.look.head = v;
        else if (name === "motion_size") rigState.motionSize = v;
        else if (name.startsWith("rule:")) { rigRules[name.slice(5)] = v; rigApplyRules(); }
        else if (name.startsWith("arm_")) { const [, s] = name.split("_"); rigState.arms[s] = [0, v]; }
        else if (name.startsWith("leg_")) { const [, s, part] = name.split("_"); rigState.legs[s][part === "thigh" ? 0 : 1] = v; }
        else rigState.face[name] = v;
        if (typed) typed.value = v; else out.textContent = name === "motion_size" ? `${round2(v)}배` : round2(v);
        el.classList.toggle("on", Math.abs(v) > 0.001);
        renderRigSummary();
        rigHold();
      };
      // the posture tiles as they are now; the sliders a shape lets move (rigSliderBlocked)
      input.onchange = () => {
        if (/^(arm|leg)_|^rule:/.test(name) || RIG_GATES.includes(name)) renderRigPane();
        if (name === "motion_size" && rigState.motion) rigSend("play");  // a motion is a play: again at its new size
      };
      // typed: through the slider, which keeps it within its ends; the pane is drawn again after a Tab has moved on, its
      // place kept
      if (typed) typed.onchange = () => {
        if (typed.value !== "") { input.value = typed.value; input.oninput(); }
        setTimeout(() => {
          const at = document.activeElement, next = pane.contains(at) && at.closest("[data-slider]")?.dataset.slider;
          renderRigPane();
          const again = next && pane.querySelector(`[data-slider="${next}"] input[type=${at.type}]`);
          if (again) { again.focus(); if (at.type === "number") again.select(); }
        });
      };
      // back to rest (a rule: to its value now)
      input.ondblclick = () => { input.value = name === "motion_size" ? "1" : name.startsWith("rule:") ? rigRulesBase[name.slice(5)] : "0"; input.oninput(); input.onchange(); };
    });
    pane.querySelectorAll("[data-tile]").forEach((b) => b.onclick = () => {
      const k = b.dataset.tile;
      let play = false;
      if (k.includes(":") && RIG_GROUPS[k.split(":")[0]]) { const [g, i] = k.split(":"); rigSetGroup(g, RIG_GROUPS[g].tiles[Number(i)][2]); }
      else if (k === "heart") rigState.heart = !rigState.heart;
      else if (k in rigOpts.marks) rigState.marks = toggleIn(rigState.marks, k);
      else if (k in rigOpts.effects) rigState.effects = toggleIn(rigState.effects, k);
      else if (k.startsWith("motion:")) { const n = k.slice(7); rigState.motion = rigState.motion === n ? null : n; play = !!rigState.motion; }
      renderRigPane(); renderRigSummary();
      if (play) rigSend("play"); else rigHold();
    });
    const look = $("joy-look"), head = $("joy-head");
    if (look) wireJoy(look, (x, y) => { rigState.look.x = x; rigState.look.y = y; renderRigSummary(); rigHold(); });
    if (head) wireJoy(head, (x, y) => { rigState.face.head_turn = x; rigState.face.head_pitch = y; renderRigSummary(); rigHold(); });
    if ($("btn-rig-rules-reset")) $("btn-rig-rules-reset").onclick = () => { rigRules = { ...rigRulesBase }; rigApplyRules(); renderRigPane(); };
    if ($("btn-rig-rules-save")) $("btn-rig-rules-save").onclick = saveRigRules;
    if ($("btn-rig-front")) $("btn-rig-front").onclick = () => {
      rigState.look = { ...rigState.look, x: 0, y: 0 }; delete rigState.face.head_turn; delete rigState.face.head_pitch;
      renderRigPane(); renderRigSummary(); rigHold();
    };
  }
  // what is set, as chips: × takes it away
  function renderRigSummary() {
    const o = rigOpts, chips = [];
    const add = (label, clear) => chips.push([label, clear]);
    if (rigState.look.x || rigState.look.y) add(`시선 ${rigState.look.x}, ${rigState.look.y}`, () => { rigState.look.x = rigState.look.y = 0; });
    for (const [k, v] of Object.entries(rigState.face)) if (Math.abs(v) > 0.001) add(`${rigChannel(k)?.label || k} ${round2(v)}`, () => { delete rigState.face[k]; });
    for (const [k, v] of Object.entries(rigState.feel)) add(`${o.feelings[k]} ${round2(v)}`, () => { delete rigState.feel[k]; });
    for (const k of rigState.marks) add(o.marks[k], () => { rigState.marks = rigState.marks.filter((x) => x !== k); });
    for (const k of rigState.effects) add(o.effects[k], () => { rigState.effects = rigState.effects.filter((x) => x !== k); });
    for (const s of ["L", "R"]) if (rigState.arms[s].some((v) => v)) add(`${s === "L" ? "왼팔" : "오른팔"} 팔꿈치 ${rigState.arms[s][1]}°`, () => { rigState.arms[s] = [0, 0]; });
    for (const s of ["L", "R"]) if (rigState.legs[s].some((v) => v)) add(`${s === "L" ? "왼다리" : "오른다리"} ${rigState.legs[s].join("° / ")}°`, () => { rigState.legs[s] = [0, 0]; });
    if (rigState.heart) add("손 위 하트", () => { rigState.heart = false; });
    if (rigState.motion) add(`모션 ${motionLabel(rigState.motion)}` + (rigState.motionSize !== 1 ? ` ${round2(rigState.motionSize)}배` : ""),
      () => { rigState.motion = null; });
    $("rig-summary").innerHTML = chips.length ? chips.map(([label], i) =>
      `<span>${esc(label)}<button type="button" data-chip="${i}" aria-label="빼기">×</button></span>`).join("")
      : `<span class="empty">쉬는 얼굴 (아무것도 켜지 않음)</span>`;
    $("rig-summary").querySelectorAll("[data-chip]").forEach((b) => b.onclick = () => {
      chips[Number(b.dataset.chip)][1](); renderRigPane(); renderRigSummary(); rigHold();
    });
    const busyOf = (tab) => {
      return { look: rigState.look.x || rigState.look.y || ["head_turn", "head_pitch", "head_tilt"].some((k) => rigState.face[k]),
                     eyes: [...RIG_GROUPS.eyes.keys, "pupil_size", "teary"].some((k) => rigState.face[k]) || RIG_EYE_EFFECTS.some((k) => rigState.effects.includes(k)),
                     brows: RIG_GROUPS.brows.keys.some((k) => rigState.face[k]), mouth: RIG_GROUPS.mouth.keys.some((k) => rigState.face[k]),
                     fx: ["flush_red", "blush", "cheek_raise"].some((k) => rigState.face[k]) || RIG_FACE_EFFECTS.some((k) => rigState.effects.includes(k)) ||
                         rigState.marks.length, arms: rigState.arms.L.some((v) => v) || rigState.arms.R.some((v) => v) || rigState.heart,
                     legs: rigState.legs.L.some((v) => v) || rigState.legs.R.some((v) => v),
                     body: !!rigState.motion,
                     rules: rigRules && Object.keys(rigRules).some((k) => rigRules[k] !== rigRulesBase[k]) }[tab];
    };
    $("rig-nav").querySelectorAll("button[data-tab]").forEach((b) => {
      b.innerHTML = esc(RIG_TABS.find(([t]) => t === b.dataset.tab)[1]) + (busyOf(b.dataset.tab) ? "<i>●</i>" : "");
    });
    // 얼굴 folded: its dot says a face tab has something on
    const fold = $("rig-nav").querySelector(".rig-nav-fold");
    if (fold) fold.innerHTML = `얼굴 ${rigFaceOpen ? "▾" : "▸"}` + (!rigFaceOpen && RIG_FACE_TABS.some(busyOf) ? "<i>●</i>" : "");
  }
  async function renderRig() {
    $("rig-offline").hidden = SERVER;
    $("current").innerHTML = `리깅 · <b>${esc(avatarLabel())}</b>`;
    if (!SERVER) return;
    if (!rigOpts) {
      try { rigOpts = await fetchJson("api/rig/options"); } catch (e) { rigStatus("리깅 옵션을 읽지 못했습니다: " + e.message); return; }
      rigRulesBase = rigRulesOf(rigOpts.joints);
      rigRules = { ...rigRulesBase };
    }
    renderRigNav();
    renderRigPane(); renderRigSummary();
    if (!manifest) {  // (모션 lists the motion tab's motions)
      try { await refreshManifest(); } catch { /* (모션 says it is reading) */ }
      if (mode === "rig" && rigTab === "body") renderRigPane();
    }
    try { await rigEnsureEngine(); } catch { return; }  // (said in the bar, with 다시 시도)
    if (mode !== "rig") return;
    rigHold();
  }
  // The bar over the tab: the rig being prepared (the server makes what the avatar needs: every item's look, the
  // talk, the arm pieces), a job's progress, a failure (다시 시도), or the items left out of the avatar (모두 생성: a
  // store of an older format reads as empty, an item may have failed).
  let rigNeed = { kind: "", msg: "" };  // "preparing" | "failed" | ""
  function renderRigNeed() {
    const missing = (rigNeed.kind ? [] : rigEngine?.pkg.missing) || [], busy = jobBusy();
    const text = rigNeed.kind === "preparing"
      ? "리깅 데이터를 준비하는 중입니다. 처음 쓰는 아이템은 모습과 팔 조각을 생성하느라 오래 걸립니다."
      : rigNeed.kind === "failed" ? `리깅 데이터를 준비하지 못했습니다: ${rigNeed.msg}`
      : !missing.length ? ""
      : manifest?.previousFormat
        ? `저장소 형식이 바뀌어 아이템 ${missing.length}개를 다시 생성해야 합니다. 그 전에는 아바타에서 빠져 보입니다.`
        : `생성이 필요한 아이템이 ${missing.length}개 있어 아바타에서 빠져 보입니다. 생성하면 모두 나옵니다.`;
    $("rig-need").hidden = !text;
    $("rig-need-text").textContent = text;
    needBusy("rig-need", "끝나면 리깅 데이터를 다시 준비합니다.");
    $("btn-rig-gen").hidden = busy || !missing.length;
    $("btn-rig-retry").hidden = busy || rigNeed.kind !== "failed";
  }
  $("btn-rig-gen").onclick = () => startJob({ motions: ["talk", "think"] });  // what the rig needs (the server's own list)
  $("btn-rig-retry").onclick = () => renderRig();
  const showRigTarget = () => $("rig-target").querySelectorAll("button").forEach((b) =>
    b.setAttribute("aria-pressed", String((b.dataset.target === "bare") === rigBare)));
  showRigTarget();
  $("rig-target").querySelectorAll("button").forEach((b) => b.onclick = () => {
    if ((b.dataset.target === "bare") === rigBare) return;
    rigBare = b.dataset.target === "bare";
    try { localStorage.setItem(RIG_BARE_KEY, rigBare ? "1" : "0"); } catch { /* (a private window: this page only) */ }
    showRigTarget();
    renderRig();
  });
  // 재생 ↔ 중지: 중지 drops the play (made or on its way) and goes back to the held pose
  $("btn-rig-play").onclick = () => {
    if (!$("btn-rig-play").classList.contains("stop")) { rigSend("play"); return; }
    rigPlayId++;
    if (rigQueued === "play") rigQueued = null;
    rigHold();
  };
  $("btn-rig-reset").onclick = () => { rigState = rigEmpty(); renderRigPane(); renderRigSummary(); rigHold(); };
