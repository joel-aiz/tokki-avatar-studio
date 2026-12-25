// engine/web/main.js: two avatars act a chat. A typed message is planned in the browser (wasm) and acted by both; a sample
// starts a new chat with its lines. The chat's clock is the page's (frame steps, clamped); the logic is in session.js.
import init, { BundleBuilder, AvatarEngine, Chat, V2Kit, WornBody } from './pkg/avatar_web.js';
import { ChatSession, Autodemo, COMBOS, inputOutcome } from './session.js';

const $ = (id) => document.getElementById(id);
const log = (line) => console.log('[avatar] ' + line);
const showError = (e) => {
  const box = $('error');
  box.hidden = false;
  box.textContent = String(e && e.stack ? e.stack : e);
  console.error(e);
};
// an error of the input: the engine's own message, never the typed text again
const showMessage = (e) => {
  const box = $('error');
  box.hidden = false;
  box.textContent = String(e && e.message ? e.message : e);
  console.warn('[avatar] ' + box.textContent);
};
const clearError = () => {
  $('error').hidden = true;
  $('error').textContent = '';
};
window.addEventListener('error', (ev) => showError(ev.error || ev.message));
window.addEventListener('unhandledrejection', (ev) => showError(ev.reason));

const getJson = async (url) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status} ${r.statusText}`);
  return r.json();
};
const getBytes = async (url) => {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status} ${r.statusText}`);
  return new Uint8Array(await r.arrayBuffer());
};

const views = [
  { key: 'other', canvas: $('other') },
  { key: 'me', canvas: $('me') },
];
for (const v of views) v.ctx = v.canvas.getContext('2d');

let wasm, session, demo = null, samples = [];

// one frame of both avatars at the chat's clock; returns the ms it took
const drawFrame = () => {
  const t0 = performance.now();
  for (const v of views) {
    const e = session.engines[v.key];
    e.seek(session.now);
    e.render(v.canvas.width, v.canvas.height);
    // the wasm memory can grow during render: the view is made after it, never kept
    const pixels = new Uint8ClampedArray(wasm.memory.buffer, e.framePtr(), e.frameLen());
    v.ctx.putImageData(new ImageData(pixels, v.canvas.width, v.canvas.height), 0, 0);
  }
  return performance.now() - t0;
};

let shownKey = null;
const showMessages = () => {
  const recent = session.recent();
  const key = `${session.chatCount}:${recent.length}:${recent.length ? recent[recent.length - 1].number : ''}`;
  if (key === shownKey) return;
  shownKey = key;
  const list = $('recent');
  list.replaceChildren(...recent.map((m) => {
    const li = document.createElement('li');
    const who = document.createElement('b');
    who.textContent = m.mine ? '나' : '상대';
    li.append(who, document.createTextNode(m.text)); // text nodes: what was typed is never read as markup
    return li;
  }));
};

const showFrame = (ms, dt) => {
  session.frameDone(ms, dt);
  const b = $('bubble');
  const said = session.bubble();
  b.firstChild.textContent = said ? (said.mine ? '나' : '상대') : '';
  b.lastChild.textContent = said ? said.text : '';
  showMessages();
  $('ms').textContent = session.status();
};

let lastNow = null;
let loopError = null;
const loop = (now) => {
  try {
    const dt = lastNow === null ? 0 : (now - lastNow) / 1000;
    lastNow = now;
    session.advance(dt);
    if (demo) demo.tick();
    showFrame(drawFrame(), dt);
    loopError = null;
  } catch (e) {
    // the page goes on with the frames it can draw; the same error is shown once, not on every frame
    const text = String(e && e.message ? e.message : e);
    if (text !== loopError) { loopError = text; showError(e); }
  }
  requestAnimationFrame(loop);
};

const send = (mine) => {
  try {
    if (session.say(mine, $('text').value) === null) return; // empty text: nothing happens
    $('text').value = '';
    clearError();
    // the session logged the plan line of this message (with the number the chat gave it)
  } catch (e) {
    const outcome = inputOutcome(e);
    if (!outcome.keepText) $('text').value = ''; // the chat took the message: sending it again would double it
    showMessage(outcome.text);
  }
};

// starts a new chat; when that fails the open chat goes on and the controls show it again
const startChat = (start, sample) => {
  try {
    start();
    shownSample = sample;
    clearError();
    return true;
  } catch (e) {
    if (e.stood) shownSample = sample; // the new chat is open although its first plans failed
    showMessage(inputOutcome(e).text);
    return false;
  } finally {
    $('sample').value = shownSample;
    $('atOnce').checked = session.atOnce;
    $('again').disabled = shownSample === ''; // nothing to play again when no sample is chosen
  }
};
const openSample = (v) => startChat(() => { if (v === '') session.newChat(); else session.playSample(samples[+v]); }, v);
let shownSample = ''; // the sample of the open chat ('' none)

try {
  wasm = await init();
  samples = await getJson('chat_samples.json');
  const manifest = await getJson('bundle/manifest.json');
  const files = ['manifest.json', 'catalog.json', 'shared.json', ...Object.values(manifest.items).map((i) => i.file), ...Object.values(manifest.motions ?? {}).map((m) => m.file)];
  const builder = new BundleBuilder();
  const blobs = await Promise.all(files.map((f) => getBytes('bundle/' + f)));
  files.forEach((f, i) => builder.addFile(f, blobs[i]));
  const bundle = builder.build();
  const engines = {};
  for (const v of views) engines[v.key] = new AvatarEngine(bundle, JSON.stringify(COMBOS[v.key]));
  session = new ChatSession({ makeChat: (atOnce, seed) => Chat.with(bundle, undefined, atOnce, seed), engines, log, onError: showMessage });

  samples.forEach((s, i) => {
    const o = document.createElement('option');
    o.value = String(i);
    o.textContent = s.title;
    $('sample').appendChild(o);
  });
  $('sample').addEventListener('change', () => openSample($('sample').value));
  $('again').addEventListener('click', () => openSample(shownSample)); // the chosen sample again, as a new chat
  $('atOnce').addEventListener('change', () => {
    startChat(() => session.newChat($('atOnce').checked), '');
  });
  $('sendOther').addEventListener('click', () => send(false));
  $('sendMe').addEventListener('click', () => send(true));
  $('interrupt').addEventListener('click', () => {
    try {
      session.interrupt(); // (false: the avatars were waiting already)
      clearError();
    } catch (e) {
      showMessage(inputOutcome(e).text);
    }
  });

  session.newChat(true); // an empty chat: the avatars breathe, blink and look about while they wait
  // 「지시」: a button for each of the bundle's event presets, for the avatar chosen; 「풀기」 lets go of one held
  const direct = (id) => {
    try {
      session.direct($('directWho').value === 'me', id); // (a release when nothing is held: false, nothing done)
      clearError();
    } catch (e) {
      showMessage(inputOutcome(e).text);
    }
  };
  for (const id of session.presets()) {
    const b = document.createElement('button');
    b.textContent = id.replace(/^event_/, '');
    b.addEventListener('click', () => direct(id));
    $('directRow').insertBefore(b, $('release'));
  }
  $('release').addEventListener('click', () => direct(null));
  // 「모션」: one of the motion tab's expressions, acted alone by the avatar chosen
  for (const id of session.presets('motion')) {
    const o = document.createElement('option');
    o.value = id;
    o.textContent = id.replace(/^motion_/, '');
    $('motion').appendChild(o);
  }
  $('playMotion').addEventListener('click', () => direct($('motion').value));
  // 「모션 그대로」: a fixed motion of the bundle played as it is by the avatar chosen, then back to waiting
  const listFixed = () => $('fixedMotion').replaceChildren(...session.fixedMotions($('directWho').value === 'me').map((name) => new Option(name, name)));
  listFixed();
  $('directWho').addEventListener('change', listFixed);
  // 「v2 옷」: an outfit of parts v2 for the avatar chosen: one of outfits/ (engine/fixtures/worn_reference.py), or a file the
  // studio's 「데이터 내보내기」 wrote (its one motion; the chat's other gestures leave the body at rest)
  const wear = async (made) => {
    try {
      const mine = $('directWho').value === 'me';
      const body = made ? await made() : null;
      session.wear(mine, body);
      if (body) body.free(); // (the engine keeps its own)
      listFixed();
      clearError();
    } catch (e) {
      showMessage(e);
    }
  };
  const outfits = await getJson('outfits/index.json').catch(() => []); // (none made: the files still open)
  for (const o of outfits) $('outfit').appendChild(new Option(o.label, o.file));
  $('wear').addEventListener('click', () => { const file = $('outfit').value; return wear(file && (async () => new WornBody(await getBytes('outfits/' + file)))); });
  $('outfitFile').addEventListener('change', () => { const [file] = $('outfitFile').files; if (file) wear(async () => new WornBody(new Uint8Array(await file.arrayBuffer()))); });
  // 「v2 아이템」: the items of v2/ (tools/pose_rig_lab/v2_kit.js) put on the kit, bent by the engine
  const items = await getJson('v2/index.json').catch(() => []); // (none made: nothing to choose)
  const kinds = { v2top: ['상의', 'top/'], v2bottom: ['하의', 'bottom/'], v2shoes: ['신발', 'shoes/'], v2socks: ['양말', 'socks/'], v2whole: ['한 벌', ''] };
  for (const [id, [label, kind]] of Object.entries(kinds)) {
    const of = items.filter((i) => (kind ? i.startsWith(kind) : !i.includes('/')));
    $(id).replaceChildren(new Option(label, ''), ...of.map((i) => new Option(i.split('/').pop(), i)));
    $(id).disabled = false;
  }
  let kit = null; // (once for both avatars)
  $('wearV2').addEventListener('click', () => {
    const whole = $('v2whole').value, picked = [...(whole ? [whole] : [$('v2top').value, $('v2bottom').value]), $('v2shoes').value, $('v2socks').value].filter(Boolean);
    return wear(async () => {
      kit ??= new V2Kit(await getBytes('v2/kit.json'));
      const texts = await Promise.all(picked.map(async (i) => new TextDecoder().decode(await getBytes(`v2/items/${i}.json`))));
      return WornBody.wearing(kit, texts);
    });
  });
  $('playFixed').addEventListener('click', () => {
    try {
      session.playFixed($('directWho').value === 'me', $('fixedMotion').value);
      clearError();
    } catch (e) {
      showMessage(inputOutcome(e).text);
    }
  });
  if (new URLSearchParams(location.search).get('autodemo') === '1') demo = new Autodemo(session, samples[0].lines, log);
  for (const id of ['text', 'sendOther', 'sendMe', 'interrupt', 'sample', 'atOnce', 'directWho', 'release', 'motion', 'playMotion', 'fixedMotion', 'playFixed', 'outfit', 'wear', 'outfitFile', 'wearV2']) $(id).disabled = false; // 「다시」 stays off until a sample is chosen
  log('ready');
  requestAnimationFrame(loop);
} catch (e) {
  showError(e);
}
