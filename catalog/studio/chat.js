// Avatar Studio (채팅: two avatars talking).
// One of the studio's scripts (catalog/viewer.html loads them in order): they share one scope, so what one
// declares at its top level the others use.
"use strict";

  // ---------------------------------------------------------------- 채팅: two avatars, one saying a message while
  // the other listens (POST api/chat: each message classified, both acted on one timeline: acting.chat_motions)
  let chatMessages = [], chatLines = [], chatRes = null, chatPlay = null, chatToken = 0, chatOther = null, chatMe = "";
  // 「중단」: chatRes is then the moments around the cut (chatRes.interrupted: {at, blend, from}: its animations begin
  // at `from` on the chat's clock) and chatWhole the chat as it was acted whole, which 재생 plays again
  let chatWhole = null;
  const CHAT_CUT_REST = 0.6;  // s the moments around a cut rest on their last frame before they are shown again
  function wholeChat() {  // back from the moments around a cut to the chat acted whole
    if (!chatWhole) return;
    chatRes = chatWhole; chatWhole = null;
    chatStatus(`${chatRes.duration.toFixed(1)}초`);
  }
  // 나: the editor's avatar ("") or a saved set; 상대: the same as 나 ("") or a saved set (the first by default)
  function chatMeSelection() {
    const set = sets.find((s) => s.id === chatMe);
    return set ? set.selection : selection;
  }
  function chatOtherSelection() {
    const set = sets.find((s) => s.id === chatOther);
    return set ? set.selection : chatMeSelection();
  }
  function renderChatOthers() {
    const named = sets.map((s) => [s.id, s.name || s.id]);
    const options = (choices, picked) => choices.map(([id, name]) =>
      `<option value="${esc(id)}"${id === picked ? " selected" : ""}>${esc(name)}</option>`).join("");
    const others = [["", "나와 같은 아바타"], ...named], mes = [["", "나와 같은 아바타"], ...named];
    if (chatOther === null || !others.some(([id]) => id === chatOther)) chatOther = sets[0]?.id || "";
    if (!mes.some(([id]) => id === chatMe)) chatMe = "";
    $("chat-other").innerHTML = options(others, chatOther);
    $("chat-me").innerHTML = options(mes, chatMe);
  }
  for (const who of ["other", "me"]) {
    $(`chat-${who}`).onchange = () => {  // an avatar changed: the chat acted again with it
      if (who === "other") chatOther = $("chat-other").value; else chatMe = $("chat-me").value;
      stopChat();
      renderChat();
      if (chatMessages.length) actChat(0);
    };
  }
  $("chat-rate").onchange = () => { if (chatMessages.length) actChat(0); };
  $("chat-at-once").onchange = () => { if (chatMessages.length) actChat(0); };
  function stopChat() {
    if (chatPlay) chatPlay.stop();
    chatPlay = null; chatRes = null; chatWhole = null; $("chat-now").hidden = true;
    $("btn-chat-interrupt").disabled = true;
  }
  // 샘플 대화 (catalog/chat_samples.json): picking one fills the chat, 재생 acts it and plays it from the start; each
  // sample one thing to look at (its note)
  let chatSamples = [];
  async function loadChatSamples() {
    if (chatSamples.length) return;
    try { chatSamples = (await fetchJson("chat_samples.json", { cache: "no-store" })).samples || []; } catch { return; }
    $("chat-sample").innerHTML = `<option value="">샘플 대화…</option>` + sampleOptions(chatSamples);
  }
  $("chat-sample").onchange = () => {
    const s = chatSamples.find((x) => x.id === $("chat-sample").value);
    $("chat-sample-note").textContent = s ? s.note : "";
    if (!s || !SERVER) return;
    chatMessages = s.messages.map((m) => ({ who: m.who, text: m.text }));
    setChatWho(chatMessages.at(-1)?.who === "other" ? "me" : "other");  // the turn after the sample's last message
    chatLines = [];
    chatToken++;
    stopChat();
    chatStatus("");
    chatNeed("");
    $("btn-chat-play").disabled = false;  // (an acting under way was for the chat before)
    renderChat();
  };
  $("btn-chat-play").onclick = () => {  // the chat played from the start, acted first when it is not yet
    if (!SERVER) return;
    if (!chatMessages.length) { chatNeed("재생할 대화가 없습니다: 샘플 대화를 고르거나 메시지를 보내세요"); return; }
    wholeChat();  // (after 중단: the whole chat again)
    if (chatRes) playChat(0); else actChat(0);
  };
  function renderChat() {
    $("chat-offline").hidden = SERVER;
    loadChatOptions();
    renderModels();
    $("current").innerHTML = `채팅 · <b>${esc(avatarLabel())}</b>`;
    renderChatOthers();
    loadChatSamples();
    renderChatNeed();
    prepareChat();
    if (chatRes) return;  // (the frames hold the players)
    drawAvatar($("chat-frame-me"), chatMeSelection(), { animate: false, emoji: false });
    drawAvatar($("chat-frame-other"), chatOtherSelection(), { animate: false, emoji: false });
    renderChatLog();
  }
  // under a bubble: what the model said, the recipe it was matched to, what was acted of it (after the budget), what
  // the word rules would have done
  let chatWords = { emotions: {}, cues: {}, gestures: {} };  // (api/chat: the actor's names in Korean)
  const circled = (n) => "①②③④⑤⑥⑦⑧"[n - 1] || `${n}.`;
  const feelName = (e) => chatWords.emotions[e] || e;
  // how a line is acted, sentence by sentence (after the budget; words: {emotions, gestures}, the actor's names in Korean):
  // the 채팅's label
  function actedRow(l, words) {
    if (!l.acted || !l.acted.length) return "";
    const feel = (e) => words.emotions[e] || e;
    return "연기 · " + l.acted.map((a, i) => `${circled(i + 1)}${feel(a.emotion)} ${Math.round(a.intensity * 100)}%` +
      (a.glance ? `(${feel(a.glance)} 스침)` : "") +
      (a.gesture ? ` +${words.gestures[a.gesture] || a.gesture}` : "") +
      [a.mark, ...(a.effects || [])].filter(Boolean).map((m) => ` +${(words.marks || {})[m] || m}`).join("") +
      varyText(a.vary)).join(" · ");
  }
  // what a sentence's variation drew (acting VARY_*): how the head closed it, the word it beat on, where the eyes went
  const VARY_ENDS = { nod: "끄덕", tilt: "기울이며 끄덕", double: "두 번 끄덕", up: "고개 듦", up_tilt: "들며 기울임" };
  const VARY_LOOKS = { aside: "옆", up: "옆 위", down: "옆 아래" };
  const VARY_MOVES = { big_nod: "크게 끄덕", tilt_hold: "갸웃 머물기", chin_up: "고개 젖히기", look_aside: "멀리 보고 돌아옴",
                       look_up: "위를 보며 생각", look_down: "아래 봤다 올리기" };
  function varyText(v) {
    if (!v) return "";
    const parts = [v.move && `큰 동작 ${VARY_MOVES[v.move] || v.move}`, v.end && `끝 ${VARY_ENDS[v.end] || v.end}`,
                   v.beat && `짚음 「${v.beat}」`,
                   v.looks?.length && `시선 ${v.looks.map((l) => VARY_LOOKS[l] || l).join("→")}`].filter(Boolean);
    return parts.length ? ` [${parts.join(" · ")}]` : "";
  }
  // a face with what its words do ("기쁨+감사"; words.acts: the acts' names)
  const pairName = (face, act, words) => (words.emotions[face] || face) +
    (act && act !== "none" ? `+${(words.acts || {})[act] || act}` : "");
  // the recipe a sentence was matched to (acting.matched: all the recipe has, done or not; a level: done from it)
  function recipeText(a, words) {
    const r = a.recipe || {}, name = (m) => (words.marks || {})[m] || m, from = (lv) => ` ${Math.round(lv * 100)}%↑`;
    const parts = [
      r.mark && `기호 ${name(r.mark)}`,
      r.gesture && `${words.gestures[r.gesture[0]] || r.gesture[0]}${from(r.gesture[1])}`,
      ...(r.effects || []).map(([e, lv]) => `${name(e)}${from(lv)}`),
      r.held && `유지 ${r.held.map((h) => h[1]).join("·")}`,
      r.head === "bow" && "꾸벅", r.glance && "힐끗", r.bob && "들썩임", r.wink && "윙크", r.quiet && "조용한 정점",
      r.motion && `짧으면 ${words.gestures[r.motion] || r.motion}`, a.pair && "조합"].filter(Boolean);
    return pairName(a.face, a.act, words) + (parts.length ? `: ${parts.join(", ")}` : ": 표정만");
  }
  function recipeRow(l, words) {
    const acted = (l.acted || []).filter((a) => a.face);
    return acted.length ? "레시피 · " + l.acted.map((a, i) => a.face ? `${circled(i + 1)}${recipeText(a, words)}` : "")
      .filter(Boolean).join(" · ") : "";
  }
  // a sentence as the model said it: the feeling and the level, its cue (v2, v3) or its face and act with how sure
  // (v4), and the model's own gesture with how sure and whether the actor takes it (v6: cue_kept)
  function modelBeat(b, words) {
    // (the sureness each is acted as said from: chat_classify.FACE_MIN_P, FACE_MIN_P_FOR, CUE_MIN_P)
    const minP = words.minP || {}, faceFrom = (minP.faces || {})[b.face] ?? minP.face ?? 0.6, cueFrom = minP.cue ?? 0.5;
    const named = (c) => words.cues[c] || c;
    const cue = b.cue === "none" || !b.cue ? "" : b.cue_kept !== undefined
      ? (b.cue_kept === b.cue ? ` ${named(b.cue)}${b.cue_p !== undefined ? ` (${b.cue_p.toFixed(2)})` : ""}`
        : ` (${named(b.cue)}: 안 씀)`)
      : b.p !== undefined && b.p < cueFrom ? ` (${named(b.cue)}? ${b.p.toFixed(2)}: 안 함)` : ` ${named(b.cue)}`;
    const sure = b.fp === undefined ? "" : b.fp < faceFrom ? ` (${b.fp.toFixed(2)}: 약하게)` : ` (${b.fp.toFixed(2)})`;
    return `${b.face ? pairName(b.face, b.act, words) : words.emotions[b.feel] || b.feel} ${b.lv}` +
      `${b.hold ? " 누름" : ""}${sure}${cue}`;
  }
  function chatLabel(l) {
    const x = l.label;
    if (!x) return [];
    const rows = [];
    if (x.source !== "model") rows.push("단어 규칙");
    else if (["v2", "v3", "v4", "v6"].includes(x.format)) {
      rows.push("모델 · " + x.beats.map((b) => `${circled(b.n)}${modelBeat(b, chatWords)}`).join(" · ") +
        (x.hidden && x.hidden.feel !== "none" ? ` · 속마음 ${circled(x.hidden.n)}${feelName(x.hidden.feel)}` : "") +
        (x.reaction !== "none" ? ` · 리액션 ${x.reaction} ${x.rlv}` : "") +
        (x.category !== "none" ? ` · 필터 ${x.category} ${x.severity}` : ""));
    } else {
      const parts = [x.motion !== "none" && `모션 ${x.motion}`, x.emotion !== "none" && `리액션 ${x.emotion} ${x.intensity}`,
                     x.category !== "none" && `필터 ${x.category} ${x.severity}`].filter(Boolean);
      rows.push("모델 · " + (parts.join(" · ") || "none"));
    }
    const recipe = recipeRow(l, chatWords), acted = actedRow(l, chatWords);
    if (recipe) rows.push(recipe);
    if (acted) rows.push(acted);
    const ruled = (l.ruled || []).map((g, i) => g && `${circled(i + 1)}${chatWords.gestures[g] || g}`).filter(Boolean);
    if (ruled.length && x.source === "model") rows.push("단어 규칙이었다면 · " + ruled.join(" · "));
    return rows;
  }
  function renderChatLog() {
    const lines = chatMessages.map((m, i) => chatLines[i] || m);
    const presetLabel = (id) => ((chatOptions && chatOptions.presets || []).find((p) => p.id === id) || {}).label || id;
    $("chat-log").innerHTML = lines.map((l, i) => {
      if (l.wait !== undefined && !l.direct) {  // a wait: no message for a while, each avatar doing what it picks itself
        const did = Object.entries(l.idle || {}).map(([who, picks]) => `<span class="label">${who === "me" ? "나" : "상대"} · ` +
          `${esc(picks.map(([at, id]) => `${(at - l.t0).toFixed(1)}초 ${presetLabel(id)}`).join(" · ") || "한 것 없음")}</span>`).join("");
        return `<li class="wait direct" data-i="${i}"${l.t0 !== undefined ? ` data-t="${l.t0}" title="이 대기부터 재생"` : ""}>` +
          `<div class="bubble">대기 ${l.wait}초 · 두 아바타가 각자 대기 동작을 고릅니다</div>${did}</li>`;
      }
      if (l.direct) {  // a direction: a row, not a bubble of words
        return `<li class="${l.who} direct" data-i="${i}"${l.t0 !== undefined ? ` data-t="${l.t0}" title="이 지시부터 재생"` : ""}>` +
          `<div class="bubble">${esc(chatDirectLabel(l.direct))}</div></li>`;
      }
      return `<li class="${l.who}${l.blocked ? " blocked" : ""}${l.chars ? "" : " done"}" data-i="${i}"` +
        `${l.t0 !== undefined && !l.blocked ? ` data-t="${l.t0}" title="이 대사부터 재생"` : ""}>` +
        `<div class="bubble">${l.blocked ? "가려진 메시지" : `<span class="said"></span><span class="rest">${esc(l.text)}</span>`}</div>` +
        chatLabel(l).map((row) => `<span class="label">${esc(row)}</span>`).join("") + `</li>`;
    }).join("");
    $("chat-log").scrollTop = $("chat-log").scrollHeight;
  }
  function showChatNow(l, n) {  // who says it and what of it is said (how it is acted: under its bubble)
    const box = $("chat-now"), av = $(`chat-av-${l.who}`);
    if (box.parentElement !== av) av.appendChild(box);  // under the speaker's feet
    box.hidden = false;
    box.querySelector(".said").textContent = l.text.slice(0, n);
    box.querySelector(".come").textContent = l.text.slice(n);
  }
  // the bubbles at t: each line's characters said by then in full color (line.chars: [[n, s]])
  function showChatAt(t) {
    const said = [];
    // (an interrupted chat: from the cut on nothing is acted, and every message is shown whole)
    const over = !!(chatRes && chatRes.interrupted) && t >= chatRes.interrupted.at;
    // the message being acted (the last to start by t): under the avatars, and marked in the log
    const now = over ? -1 : chatLines.reduce((k, l, i) => (!l.blocked && l.t0 !== undefined && l.t0 <= t ? i : k), -1);
    $("chat-log").querySelectorAll("li").forEach((li) => {
      const i = Number(li.dataset.i), l = chatLines[i];
      li.classList.toggle("now", i === now);
      if (l && (l.direct || l.wait !== undefined)) { said.push(0); return; }  // (a direction, a wait: no words to color)
      if (!l || l.blocked || !l.chars) return;
      let n = 0;
      for (const [k, at] of l.chars) { if (at <= t) n = k; else break; }
      if ($("chat-at-once").checked && l.t0 <= t) n = l.text.length;  // (the whole message at once, as it starts)
      if (over) n = l.text.length;
      n = Math.min(n, l.text.length);
      li.querySelector(".said").textContent = l.text.slice(0, n);
      li.querySelector(".rest").textContent = l.text.slice(n);
      said.push(n);
      if (i === now) showChatNow(l, n);
    });
    const silent = (l) => !!l && (!!l.direct || l.wait !== undefined);
    if (now < 0 || silent(chatLines[now])) $("chat-now").hidden = true;  // (nothing is being said)
    window.studioChat = { t, said, lengths: chatLines.map((l) => (silent(l) ? 0 : l.text.length)) };  // tests/viewer_chat.js
    window.studioChatCut = !!(chatRes && chatRes.interrupted);  // tests/viewer_chat_interrupt.js
  }
  function playChat(from) {  // both avatars on one clock, from `from` s
    if (chatPlay) chatPlay.stop();
    const anims = [];
    for (const [who, sel] of [["me", chatMeSelection()], ["other", chatOtherSelection()]]) {
      const frame = $(`chat-frame-${who}`);
      destroyAvatar(frame);
      frame.style.background = resolveAvatar(sel).background || "#fff";
      const holder = document.createElement("div");
      holder.className = "layer";
      frame.appendChild(holder);
      const a = lottie.loadAnimation({ container: holder, renderer: "svg", loop: false, autoplay: false,
                                       animationData: chatRes[who].lottie });
      frame._anims = [a];
      anims.push(a);
    }
    // (after 중단 the animations are the moments around the cut alone, from `first` on the chat's clock: shown again
    // and again, to look at the going over as often as it takes, with what is on now said under the avatars)
    const cut = chatRes.interrupted || null, first = cut ? cut.from : 0;
    const fps = chatRes.me.lottie.fr, end = chatRes.duration;
    let start = performance.now() - Math.max(first, from) * 1000, raf = 0, phase = "";
    const now = () => {
      let t = (performance.now() - start) / 1000;
      if (cut && t >= end + CHAT_CUT_REST) { start = performance.now() - first * 1000; t = first; }
      return Math.min(end, t);
    };
    const tick = () => {
      const t = now();
      anims.forEach((a) => a.goToAndStop(Math.min(a.totalFrames - 1, Math.max(0, (t - first) * fps)), true));
      showChatAt(t);
      $("btn-chat-interrupt").disabled = !!cut || t >= end;  // (while a whole chat plays)
      if (cut) {
        const was = phase;
        phase = t < cut.at ? "연기 중" : t < cut.at + cut.blend ? "넘어가는 중" : "대기";
        if (phase !== was) chatStatus(`${cut.at.toFixed(1)}초에서 중단 · 섞는 시간 ${cut.blend}초 · 지금: ${phase}`);
      }
      if (cut || t < end) raf = requestAnimationFrame(tick);
      else waitAfterChat();  // (played through: the avatars wait, they do not stop on the last frame)
    };
    window.studioChatIdle = null;  // tests/viewer_chat_idle.js
    chatPlay = { now, stop: () => cancelAnimationFrame(raf) };
    tick();
  }
  // Once a chat has played through, both avatars wait: an animation of them waiting (a chat of a wait alone: each does
  // idle presets by itself, breathes and blinks), played again and again till something else is played. The chat's
  // last frame, the waiting's first and its last are all the rest pose: nothing is seen where they join. (Stopped
  // on the last frame an avatar seemed to breathe once and freeze; an app's engine plans on while it waits.)
  const CHAT_IDLE = 30;  // s of waiting made
  let chatIdle = null;   // {key, res}: the waiting of these two avatars, kept
  async function waitAfterChat() {
    const play = chatPlay, body = chatBody();
    const key = JSON.stringify([body.me, body.other, body.gains || null]);
    try {
      if (!chatIdle || chatIdle.key !== key) {
        const res = await fetchJson("api/chat", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...body, messages: [{ wait: CHAT_IDLE }] }) });
        if (!res.me || !res.me.lottie || !res.other.lottie) return;
        chatIdle = { key, res };
      }
    } catch { return; }  // (the chat stays on its last frame)
    if (chatPlay !== play || mode !== "chat") return;  // (something else was played meanwhile)
    const res = chatIdle.res, anims = [];
    for (const who of ["me", "other"]) {
      const frame = $(`chat-frame-${who}`);
      const bg = frame.style.background;
      destroyAvatar(frame);
      frame.style.background = bg;
      const holder = document.createElement("div");
      holder.className = "layer";
      frame.appendChild(holder);
      const a = lottie.loadAnimation({ container: holder, renderer: "svg", loop: false, autoplay: false,
                                       animationData: res[who].lottie });
      frame._anims = [a];
      anims.push(a);
    }
    const fps = res.me.lottie.fr, length = res.duration, chatEnd = chatRes ? chatRes.duration : 0;
    let start = performance.now(), raf = 0;
    const tick = () => {
      let t = (performance.now() - start) / 1000;
      if (t >= length) { start = performance.now(); t = 0; }  // again
      anims.forEach((a) => a.goToAndStop(Math.min(a.totalFrames - 1, t * fps), true));
      window.studioChatIdle = { t, duration: length };
      raf = requestAnimationFrame(tick);
    };
    window.studioChatIdleSeek = (t) => { start = performance.now() - t * 1000; };  // tests/viewer_chat_idle.js
    // (the chat's clock stays at its end: a message sent now is played from itself)
    chatPlay = { now: () => chatEnd, stop: () => { cancelAnimationFrame(raf); window.studioChatIdle = null; } };
    chatStatus(`${chatEnd.toFixed(1)}초 · 끝까지 재생함 · 지금: 대기 (두 아바타가 기다리는 ${CHAT_IDLE}초를 되풀이해 보여 줍니다)`);
    $("chat-now").hidden = true;  // (nothing is being said)
    $("chat-log").querySelectorAll("li.now").forEach((li) => li.classList.remove("now"));
    tick();
  }
  function chatStatus(text) { $("chat-progress").hidden = !text; $("chat-msg").textContent = text || ""; }
  // the box over the tab: items left out or the acting not made, with 모두 생성 (the two avatars' looks and talk)
  // and 초기화 (every motion of their items)
  // under it, both avatars' items as the 모션 tab shows them
  let chatNeedMsg = "";
  function chatNeed(text) { chatNeedMsg = text || ""; renderChatNeed(); }
  let chatWorkMsg = "";  // what is being made now (the avatars prepared, the chat acted): said in the bar, no buttons
  function chatWorking(text) { chatWorkMsg = text || ""; renderChatNeed(); }
  function renderChatNeed() {
    const busy = jobBusy();
    $("chat-need").hidden = !chatNeedMsg && !chatWorkMsg;
    $("chat-need-text").textContent = chatWorkMsg || chatNeedMsg;
    needBusy("chat-need", "끝나면 다시 준비합니다.");
    $("btn-chat-gen").hidden = $("btn-chat-reset").hidden = busy || !!chatWorkMsg;
    $("chat-items").hidden = !SERVER;
    $("chat-items").innerHTML = SERVER ? statusChips(chatItems()) : "";
    if (SERVER && !manifest) refreshManifest().then(renderChatNeed, () => {});  // the dots once the store is known
  }
  function chatItems() {  // both avatars' items, each once
    const out = new Map();
    for (const sel of [chatMeSelection(), chatOtherSelection()]) for (const [s, i] of selectedItems(sel)) out.set(`${s}/${i}`, [s, i]);
    return [...out.values()];
  }
  $("btn-chat-gen").onclick = () => startJob({ motions: ["talk"], items: chatItems() });
  $("btn-chat-reset").onclick = async () => {
    if (!manifest) { try { await refreshManifest(); } catch (e) { chatNeed("생성 상태를 받지 못했습니다: " + e.message); return; } }
    deleteMotions(Object.keys(manifest.motions || {}), { items: chatItems(), who: "두 아바타" });
  };
  // on entering the tab (and when either avatar changes): the server makes what the two avatars need for the
  // live acting (every item's look, the face's talk) and rigs them, so the first message plays at once
  let chatPrepared = "";
  async function prepareChat() {
    const body = { me: effectiveSelection(chatMeSelection()), other: effectiveSelection(chatOtherSelection()) };
    const key = JSON.stringify(body);
    if (!SERVER || key === chatPrepared) return;
    chatPrepared = key;
    const faces = [chatMeSelection(), chatOtherSelection()].map((s) => selectedItemId("faceexpression", s) || "");
    if (!faces.every((f) => FACE_PREFIXES.some((p) => f.startsWith(p)))) return;  // (said when a message is sent)
    const started = performance.now();
    chatStatus("");
    chatWorking("두 아바타를 준비하는 중입니다. 처음 쓰는 아이템은 모습과 말하기 모션을 생성하느라 오래 걸립니다.");
    try {
      const res = await fetchJson("api/chat/prepare", { method: "POST", headers: { "Content-Type": "application/json" },
                                                        body: JSON.stringify(body) });
      if (key !== chatPrepared) return;
      try { await refreshManifest(); } catch { /* keep the old one: only the item dots are late */ }
      const made = res.made.length ? `아이템 ${res.made.length}개 생성 · ` : "";
      chatWorkMsg = "";
      chatNeed(res.missing.length ? `생성이 필요한 아이템이 ${res.missing.length}개 있어 아바타에서 빠져 보입니다. 생성하면 모두 나옵니다.` : "");
      chatStatus(res.missing.length || !res.made.length ? ""
        : `준비 완료 · ${made}${((performance.now() - started) / 1000).toFixed(1)}초`);
      window.studioChatPrepared = res;  // tests/viewer_chat.js
    } catch (e) {
      if (key === chatPrepared) { chatPrepared = ""; chatWorkMsg = ""; chatStatus(""); chatNeed("아바타를 준비하지 못했습니다: " + e.message); }
    }
  }
  // the whole chat acted again (the same acting up to the new message: acting is seeded by the words); played on
  // from where it is, or from the new message's start
  // what POST api/chat is asked with for the chat as it stands
  function chatBody() {
    // (to compare how far the eyes and the head go: none by default, the acting as it is)
    const gains = {}, follow = $("chat-gain-follow").value;
    if ($("chat-gain-gaze").value !== "1") gains.gaze = Number($("chat-gain-gaze").value);
    if ($("chat-gain-head").value !== "1") gains.head = Number($("chat-gain-head").value);
    if (follow) gains.follow = follow.split(",").map(Number);
    return { me: effectiveSelection(chatMeSelection()), other: effectiveSelection(chatOtherSelection()),
             messages: chatMessages, rate: Number($("chat-rate").value), atOnce: $("chat-at-once").checked,
             ...(Object.keys(gains).length ? { gains } : {}) };
  }
  for (const id of ["chat-gain-gaze", "chat-gain-head", "chat-gain-follow"]) {
    $(id).onchange = () => { if (chatMessages.length) actChat(0); };  // (the same chat made again, to compare)
  }
  // 개발 folded: its summary says when a value differs from the actor's own (the chat is not the app's then)
  $("chat-dev").addEventListener("change", () => {
    const changed = [...$("chat-dev").querySelectorAll("select")].some((s) => s.selectedIndex !== 0);
    $("chat-dev").querySelector("summary").textContent = "개발: 비교용 설정" + (changed ? " (바꿈)" : "");
  });
  async function actChat(fromLine) {
    const me = chatMeSelection(), other = chatOtherSelection();
    for (const [who, sel] of [["나", me], ["상대", other]]) {
      const face = selectedItemId("faceexpression", sel) || "";
      if (!FACE_PREFIXES.some((p) => face.startsWith(p))) {
        chatNeed(`인상 1~4 얼굴만 연기할 수 있습니다: ${who}의 얼굴을 바꾸거나 다른 세트를 고르세요`);
        return;
      }
    }
    const token = ++chatToken;
    chatNeedMsg = ""; chatStatus("");
    chatWorking("연기를 만드는 중입니다. 처음 쓰는 아이템은 모습과 말하기 모션을 만드느라 오래 걸립니다.");
    $("btn-chat-play").disabled = true;
    const started = performance.now();
    try {
      const res = await fetchJson("api/chat", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(chatBody()) });
      if (token !== chatToken) return;
      chatLines = res.lines;
      chatWords = { emotions: res.emotions || {}, cues: res.cues || {}, gestures: res.gestures || {}, marks: res.marks || {},
                    acts: res.acts || {}, minP: res.minP || {} };
      renderChatLog();
      if (!res.me) { chatWorking(""); chatStatus("가려진 메시지만 있어 연기하지 않았습니다"); return; }
      const missing = [...new Set([...res.me.missing, ...res.other.missing])];
      if (!res.me.lottie || !res.other.lottie) throw new Error(`생성된 조각이 없는 아이템이 ${missing.length}개 있습니다`);
      // (where the chat stood, to go on from there; not after 중단: that clip's clock is in the middle of a line of
      // the chat acted whole again)
      const was = chatPlay && !(chatRes && chatRes.interrupted) ? chatPlay.now() : null;
      chatRes = res; chatWhole = null;
      const line = res.lines[fromLine];
      const at = line && line.t0 !== undefined ? Math.max(0, line.t0 - 0.2) : 0;
      playChat(was !== null && was < at ? was : at);
      const model = res.lines.find((l) => l.label && l.label.source === "model");
      const source = !model ? "분류: 단어 규칙 (ACTING_URL 없음)" : `분류: 연기 모델 · ${model.label.format} 형식`;
      $("chat-source").textContent = source;
      chatWorkMsg = "";
      chatNeed(missing.length ? `생성이 필요한 아이템이 ${missing.length}개 있어 연기에서 빠졌습니다. 생성하면 모두 나옵니다.` : "");
      chatStatus(`${res.duration.toFixed(1)}초 · ${((performance.now() - started) / 1000).toFixed(1)}초 만에 만듦`);
      window.studioChatGains = res.gains || null;  // tests/viewer_chat_direct.js
      window.studioChatReady = (window.studioChatReady || 0) + 1;  // tests/viewer_chat.js
    } catch (e) {
      if (token === chatToken) { chatWorkMsg = ""; chatStatus(""); chatNeed("연기를 만들지 못했습니다: " + e.message); }
    } finally {
      if (token === chatToken) $("btn-chat-play").disabled = false;  // (a newer chat enables it when it is done)
    }
  }
  // 중단: the acting stops where it is (the frame is held while the server makes the moments around the cut: about a
  // second, whatever the chat's length; an app's engine does not wait, it blends from the frame it is on). Then those
  // moments are shown again and again: a second of the acting, both avatars going over to waiting
  // (pipeline/chat_interrupt.py, as the engine's Chat::interrupt and playBlended do), the waiting. From before the cut:
  // the going over alone, after a held frame, says little of how it joins the acting
  async function interruptChat(at) {  // at: s on the chat's clock
    const whole = chatWhole || chatRes, token = ++chatToken;
    if (chatPlay) chatPlay.stop();
    $("btn-chat-interrupt").disabled = $("btn-chat-play").disabled = true;
    chatWorking("중단하는 장면을 만드는 중입니다(화면은 그동안 멈춰 있습니다).");
    const blend = $("chat-interrupt-blend").value;
    try {
      const res = await fetchJson("api/chat", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...chatBody(), interruptAt: at, ...(blend ? { interruptBlend: Number(blend) } : {}) }) });
      if (token !== chatToken) return;
      if (!res.me || !res.me.lottie || !res.other.lottie || !res.interrupted) throw new Error("중단한 연기를 받지 못했습니다");
      chatRes = res; chatWhole = whole;
      chatWorkMsg = ""; chatNeed("");
      playChat(res.interrupted.from);
      window.studioChatInterrupted = { ...res.interrupted, duration: res.duration };  // tests/viewer_chat_interrupt.js
    } catch (e) {
      if (token !== chatToken) return;
      chatRes = whole; chatWhole = null;  // (재생 plays the chat as it was)
      chatWorkMsg = ""; chatStatus(""); chatNeed("중단하는 장면을 만들지 못했습니다: " + e.message);
    } finally {
      if (token === chatToken) $("btn-chat-play").disabled = false;
    }
  }
  $("btn-chat-interrupt").onclick = () => {
    if (chatPlay && chatRes && !chatRes.interrupted) interruptChat(Math.round(chatPlay.now() * 100) / 100);
  };
  // another length of the blend while a cut is shown: the same moment made again, to compare
  $("chat-interrupt-blend").onchange = () => { if (chatRes && chatRes.interrupted) interruptChat(chatRes.interrupted.at); };
  // one input: 상대 / 나 says who sends it, and the turn passes to the other side once it is sent
  let chatWho = "other";
  function setChatWho(who) {
    chatWho = who;
    // (the same side in 연기 지시: a direction goes to it too)
    document.querySelectorAll("#chat-who button, #chat-direct-who button").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.who === who)));
    $("chat-input").placeholder = who === "me" ? "내 메시지" : "상대(사람 또는 봇)의 메시지";
  }
  $("chat-who").querySelectorAll("button").forEach((b) => b.onclick = () => { setChatWho(b.dataset.who); $("chat-input").focus(); });
  $("chat-direct-who").querySelectorAll("button").forEach((b) => b.onclick = () => setChatWho(b.dataset.who));
  $("chat-form").onsubmit = (e) => {
    e.preventDefault();
    const input = $("chat-input"), text = input.value.trim();
    if (!text || !SERVER) return;
    if (chatMessages.length >= 40) { toast("메시지는 40개까지입니다: 비우기로 새로 시작하세요"); return; }
    input.value = "";
    chatMessages = [...chatMessages, { who: chatWho, text }];
    setChatWho(chatWho === "me" ? "other" : "me");
    renderChatLog();
    actChat(chatMessages.length - 1);
  };
  // 연기 지시: a direction goes in as a row of the chat, acted without words (pipeline/acting.py: clean_direction says
  // what it may be; the server refuses what is not one). A preset goes in as its chip is pressed; 직접 만들기 puts one
  // together: the places to look pressed on the pad, the head's moves pressed in order, each a chip to take out again.
  let chatOptions = null;  // api/chat/options: {feelings, looks, heads, gestures, marks}, each {name: Korean}; places, presets
  let directGroup = "idle", directTo = [], directHead = [];  // the presets shown; what 직접 만들기 has so far
  const DIRECT_MAX_PLACES = 12, DIRECT_MAX_HEADS = 6;  // (acting.DIRECT_PLACES, DIRECT_HEAD_MOVES)
  const DIRECT_DEFAULT = 0.2;  // a slider at its left end: none given (the actor's own)
  async function loadChatOptions() {
    if (chatOptions || !SERVER) return;
    let got;
    try { got = await fetchJson("api/chat/options"); } catch { return; }
    if (chatOptions) return;  // (asked twice while the first was under way)
    chatOptions = got;
    const fill = (id, names) => Object.entries(names).forEach(([name, label]) => {
      const o = document.createElement("option");
      o.value = name; o.textContent = label;
      $(id).appendChild(o);
    });
    fill("chat-direct-feel", chatOptions.feelings);
    fill("chat-direct-gesture", chatOptions.gestures);
    fill("chat-direct-mark", chatOptions.marks);
    for (const [group, label] of Object.entries(chatOptions.groups || {})) {  // the presets, by their groups
      const g = document.createElement("optgroup");
      g.label = label;
      for (const p of (chatOptions.presets || []).filter((x) => x.group === group)) {
        const o = document.createElement("option");
        o.value = p.id; o.textContent = p.label;
        g.appendChild(o);
      }
      $("chat-direct-preset").appendChild(g);
    }
    renderDirectPresets();
    renderDirectPad();
    $("chat-direct-heads").replaceChildren(...Object.entries(chatOptions.heads).map(([name, label]) => {
      const b = button(label, null, () => {
        if (directHead.length >= DIRECT_MAX_HEADS) { toast(`머리 동작은 ${DIRECT_MAX_HEADS}개까지입니다`); return; }
        directHead = [...directHead, name];
        renderDirectDraft();
      });
      b.dataset.head = name;
      return b;
    }));
    renderDirectDraft();
  }
  // the groups (대기, 이벤트, 모션) as tabs, the group's presets as chips: pressed, it goes in to the side picked
  function renderDirectPresets() {
    $("chat-direct-groups").replaceChildren(...Object.entries(chatOptions.groups || {}).map(([group, label]) =>
      button(label, group === directGroup, () => { directGroup = group; renderDirectPresets(); })));
    $("chat-direct-presets").replaceChildren(...(chatOptions.presets || []).filter((p) => p.group === directGroup).map((p) => {
      const b = button(p.label, null, () => putDirection(structuredClone(p.direct)));
      b.dataset.preset = p.id;
      b.title = chatDirectLabel(p.direct).replace(/^연기 지시 · /, "");  // what it does
      return b;
    }));
  }
  // the pad: x, y of -1 to 1 (up is -y, as the actor's gaze) over the pad, a little in from its edges
  const padPercent = (v) => `${50 + v * 42}%`;
  const LOOK_ARROWS = { front: "●", up: "↑", down: "↓", left: "←", right: "→", up_left: "↖", up_right: "↗", down_left: "↙",
                        down_right: "↘" };
  function addPlace(place) {
    if (directTo.length >= DIRECT_MAX_PLACES) { toast(`시선은 ${DIRECT_MAX_PLACES}곳까지입니다`); return; }
    directTo = [...directTo, place];
    renderDirectDraft();
  }
  function renderDirectPad() {
    const pad = $("chat-direct-pad");
    pad.replaceChildren(...Object.entries(chatOptions.places).map(([name, [x, y]]) => {
      const b = button(LOOK_ARROWS[name] || "•", null, (e) => { e.stopPropagation(); addPlace(name); });
      b.dataset.look = name;
      b.title = b.ariaLabel = chatOptions.looks[name] || name;
      b.style.left = padPercent(x); b.style.top = padPercent(y);
      return b;
    }));
  }
  // between the named places: that spot itself, to a tenth
  $("chat-direct-pad").onclick = (e) => {
    if (!chatOptions) return;
    const r = e.currentTarget.getBoundingClientRect();
    const at = (v, len) => Math.max(-1, Math.min(1, Math.round(((v / len) * 100 - 50) / 42 * 10) / 10));
    addPlace([at(e.clientX - r.left, r.width), at(e.clientY - r.top, r.height)]);
  };
  $("chat-direct-other").onclick = () => addPlace("other");
  const placeName = (p) => (Array.isArray(p) ? `(${p[0]}, ${p[1]})` : chatOptions.looks[p] || p);
  // what 직접 만들기 has: the places in order (on the pad too, numbered), the head's moves, the sliders' values, and the
  // direction as the chat's row will read
  function renderDirectDraft() {
    if (!chatOptions) return;
    const seq = (id, list, name, drop) => $(id).replaceChildren(...list.map((v, i) =>
      button(`${i + 1} ${name(v)}`, null, () => { drop(i); renderDirectDraft(); }, "")));
    seq("chat-direct-gaze-seq", directTo, placeName, (i) => { directTo = directTo.filter((_, k) => k !== i); });
    seq("chat-direct-head-seq", directHead, (h) => chatOptions.heads[h] || h,
        (i) => { directHead = directHead.filter((_, k) => k !== i); });
    document.querySelectorAll(".direct-seq button").forEach((b) => { b.title = "빼기"; b.insertAdjacentHTML("beforeend", "<i>×</i>"); });
    $("chat-direct-gaze-seq").dataset.empty = "판이나 「상대 보기」를 누르면 차례로 여기에 더해집니다";
    $("chat-direct-head-seq").dataset.empty = "누르면 차례로 더해집니다";
    // the places on the pad: a number each (two at one place: both numbers)
    const pad = $("chat-direct-pad");
    pad.querySelectorAll(".spot").forEach((s) => s.remove());
    const spots = new Map();
    directTo.forEach((p, i) => {
      const xy = Array.isArray(p) ? p : chatOptions.places[p];
      if (!xy) return;  // (상대: in the list only)
      const key = xy.join(",");
      spots.set(key, [...(spots.get(key) || []), i + 1]);
    });
    for (const [key, numbers] of spots) {
      const [x, y] = key.split(",").map(Number), s = document.createElement("span");
      s.className = "spot"; s.textContent = numbers.join(","); s.style.left = padPercent(x); s.style.top = padPercent(y);
      s.style.minWidth = `${Math.max(18, 10 + numbers.join(",").length * 6)}px`;
      pad.appendChild(s);
    }
    const each = Number($("chat-direct-each").value), hold = Number($("chat-direct-hold").value);
    $("chat-direct-each-out").textContent = each > DIRECT_DEFAULT ? `${each.toFixed(1)}초씩` : "기본(1초씩)";
    $("chat-direct-hold-out").textContent = hold > DIRECT_DEFAULT ? `${hold.toFixed(1)}초` : "기본(동작이 끝나면)";
    const direct = directDraft();
    $("chat-direct-preview").textContent = direct.feel || direct.gaze || direct.head
      ? "넣을 것: " + chatDirectLabel(direct).replace(/^연기 지시 · /, "") : "시선이나 머리 동작을 골라 주세요";
  }
  $("chat-direct-form").addEventListener("input", renderDirectDraft);
  // the direction 직접 만들기 has (none of the actor's own filled in: a slider at its left end gives none)
  function directDraft() {
    const direct = {}, feel = $("chat-direct-feel").value;
    if (feel) {
      direct.feel = { name: feel, level: Number($("chat-direct-level").value) };
      const parts = {};
      if ($("chat-direct-gesture").value) parts.gesture = $("chat-direct-gesture").value;
      if ($("chat-direct-mark").value) parts.mark = $("chat-direct-mark").value;
      if (Object.keys(parts).length) direct.parts = parts;
    }
    if (directTo.length) {
      direct.gaze = { to: directTo.map((p) => (Array.isArray(p) ? [...p] : p)),
                      order: $("chat-direct-random").checked ? "random" : "listed",
                      natural: $("chat-direct-natural").checked, repeat: $("chat-direct-repeat").checked };
      const each = Number($("chat-direct-each").value);
      if (each > DIRECT_DEFAULT) direct.gaze.each = each;
    }
    if (directHead.length) direct.head = [...directHead];
    const hold = Number($("chat-direct-hold").value);
    if (hold > DIRECT_DEFAULT && (direct.feel || direct.gaze || direct.head)) direct.hold = hold;
    return direct;
  }
  // a direction into the chat, to the side picked; false if it did not go in
  function putDirection(direct) {
    if (!SERVER) return false;
    if (chatMessages.length >= 40) { toast("메시지는 40개까지입니다: 비우기로 새로 시작하세요"); return false; }
    const message = { who: chatWho, direct };
    window.studioChatSent = message;  // tests/viewer_chat_direct.js
    chatMessages = [...chatMessages, message];
    renderChatLog();
    actChat(chatMessages.length - 1);
    return true;
  }
  // a direction (a preset's, or none: all back as they start) into 직접 만들기, to put in changed
  function chatDirectFill(d = {}) {
    const gaze = d.gaze || {}, feel = d.feel || {}, parts = d.parts || {};
    directTo = (gaze.to || []).map((p) => (Array.isArray(p) ? [...p] : p));
    directHead = [...(d.head || [])];
    $("chat-direct-random").checked = gaze.order === "random";
    $("chat-direct-natural").checked = gaze.natural !== false;
    $("chat-direct-repeat").checked = gaze.repeat === true;
    $("chat-direct-each").value = gaze.each ?? DIRECT_DEFAULT;
    $("chat-direct-hold").value = typeof d.hold === "number" ? d.hold : DIRECT_DEFAULT;  // (held till released: an engine's; here as none given)
    $("chat-direct-feel").value = feel.name || "";
    $("chat-direct-level").value = String(feel.level ?? 0.6);
    $("chat-direct-gesture").value = parts.gesture || "";
    $("chat-direct-mark").value = parts.mark || "";
    $("chat-direct-more").open = !!feel.name;
    renderDirectDraft();
  }
  $("chat-direct-reset").onclick = () => chatDirectFill();
  // 대기 넣기: no message for a while; each avatar does idle presets by itself (pipeline/acting.py: idle_picks)
  $("btn-chat-wait").onclick = () => {
    if (!SERVER) return;
    const seconds = Number($("chat-wait-len").value);
    if (!(seconds >= 0.5 && seconds <= 120)) { toast("대기는 0.5초에서 120초까지입니다"); return; }
    if (chatMessages.length >= 40) { toast("메시지는 40개까지입니다: 비우기로 새로 시작하세요"); return; }
    chatMessages = [...chatMessages, { wait: seconds }];
    renderChatLog();
    actChat(chatMessages.length - 1);
  };
  $("chat-direct-preset").onchange = () => {
    const preset = chatOptions && (chatOptions.presets || []).find((p) => p.id === $("chat-direct-preset").value);
    if (preset) chatDirectFill(preset.direct);
    $("chat-direct-preset").value = "";  // (what is in 직접 만들기 is what goes in)
  };
  function chatDirectLabel(d) {  // a direction in a row of the log
    const o = chatOptions || { feelings: {}, looks: {}, heads: {}, gestures: {}, marks: {} }, rows = [];
    if (d.head) rows.push(`머리 ${d.head.map((h) => o.heads[h] || h).join(" → ")}`);
    if (d.feel) {
      rows.push(`${o.feelings[d.feel.name] || d.feel.name} ${d.feel.level}`);
      const p = d.parts || {};
      if (p.gesture) rows.push(p.gesture === "none" ? "몸짓 없음" : `몸짓 ${o.gestures[p.gesture] || p.gesture}`);
      if (p.mark) rows.push(p.mark === "none" ? "기호 없음" : `기호 ${o.marks[p.mark] || p.mark}`);
    }
    if (d.gaze) {
      const places = d.gaze.to.map((p) => (Array.isArray(p) ? `(${p[0]}, ${p[1]})` : o.looks[p] || p));
      rows.push(`시선 ${places.join(" → ")}` + (d.gaze.order === "random" ? " · 무작위" : "") +
                (d.gaze.natural === false ? " · 그대로" : " · 자연스럽게")  /* (true when not given) */ + (d.gaze.repeat ? " · 되풀이" : "") +
                (d.gaze.each ? ` · 한 곳 ${d.gaze.each}초` : ""));
    }
    if (typeof d.hold === "number") rows.push(`유지 ${d.hold}초`);
    else if (d.hold) rows.push("앱이 끝낼 때까지 유지");  // (acting.DIRECT_OPEN: here as none given)
    return "연기 지시 · " + rows.join(" · ");
  }
  $("chat-direct-form").onsubmit = (e) => {
    e.preventDefault();
    if (!SERVER) return;
    if (!chatOptions) { toast("연기 지시의 선택지를 받지 못했습니다: 스튜디오를 다시 실행해 보세요"); return; }
    const direct = directDraft();
    if (!direct.feel && !direct.gaze && !direct.head) { toast("시선이나 머리 동작을 골라 주세요"); return; }
    if (!putDirection(direct)) return;
    directTo = []; directHead = [];  // (the options stay, for the next one)
    renderDirectDraft();
  };
  $("chat-log").onclick = (e) => {  // a said line's bubble: the chat played from a moment before it
    const li = e.target.closest(".bubble") && e.target.closest("li[data-t]");
    if (!li || !chatRes) return;
    wholeChat();  // (after 중단: a line of the whole chat)
    playChat(Math.max(0, Number(li.dataset.t) - 0.2));
  };
  $("btn-chat-clear").onclick = () => {
    chatMessages = []; chatLines = []; chatToken++; stopChat(); chatStatus(""); chatWorkMsg = ""; chatNeed(""); setChatWho("other");
    $("btn-chat-play").disabled = false;
    renderChat();
  };
