// engine/web/main.js: two avatars act a sample chat. The clock is the page's (performance.now() deltas).
import init, { BundleBuilder, AvatarEngine, Performance as Plan } from './pkg/avatar_web.js';

const $ = (id) => document.getElementById(id);
const showError = (e) => {
  const box = $('error');
  box.hidden = false;
  box.textContent = String(e && e.stack ? e.stack : e);
  console.error(e);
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

// state
let wasm, index, engines, plans, lines, duration = 0, t = 0, playing = false, lastNow = 0, dirty = true;
const recent = [];
const views = [
  { key: 'other', canvas: $('other') },
  { key: 'me', canvas: $('me') },
];
for (const v of views) v.ctx = v.canvas.getContext('2d');

const fmt = (s) => s.toFixed(1);
const setPlaying = (on) => { playing = on; $('toggle').textContent = on ? '멈춤' : '재생'; lastNow = performance.now(); };

let loadId = 0;
let shownId = null;
const loadSample = async (id) => {
  const mine = ++loadId;
  setPlaying(false);
  const next = [];
  try {
    const bytes = await Promise.all(views.map((v) => getBytes(`performances/${id}__${v.key}.json`)));
    if (mine !== loadId) return; // a later choice took over
    for (const b of bytes) next.push(new Plan(b));
    const old = plans;
    const played = [];
    try {
      views.forEach((v, i) => { engines[v.key].play(next[i]); played.push(v); });
    } catch (e) {
      // the engines stay on the same sample: the ones already moved go back to their old plans
      if (old) for (const v of played) engines[v.key].play(old[v.key]);
      throw e;
    }
    plans = Object.fromEntries(views.map((v, i) => [v.key, next[i]]));
    if (old) for (const v of views) old[v.key].free();
    next.length = 0;
    lines = JSON.parse(plans.me.linesJson());
    duration = plans.me.duration;
    $('time').max = String(duration);
    t = 0;
    dirty = true;
    recent.length = 0;
    shownId = id;
    $('error').hidden = true;
    $('error').textContent = '';
    setPlaying(true);
  } catch (e) {
    if (mine === loadId) {
      if (shownId !== null) $('sample').value = shownId;
      showError(e);
    }
  } finally {
    for (const p of next) p.free();
  }
};

const frame = () => {
  if (!plans) return; // nothing loaded (the first load failed): the real error stays on the screen
  let ms = 0;
  for (const v of views) {
    const t0 = performance.now();
    const e = engines[v.key];
    e.seek(t);
    e.render(v.canvas.width, v.canvas.height);
    // the wasm memory can grow during render: the view is made after it, never kept
    const pixels = new Uint8ClampedArray(wasm.memory.buffer, e.framePtr(), e.frameLen());
    v.ctx.putImageData(new ImageData(pixels, v.canvas.width, v.canvas.height), 0, 0);
    ms += performance.now() - t0;
  }
  recent.push(ms);
  if (recent.length > 30) recent.shift();
  $('ms').textContent = `계산·그리기 ${(recent.reduce((a, b) => a + b, 0) / recent.length).toFixed(1)} ms (두 명)`;

  const i = plans.me.saidLine(t);
  const b = $('bubble');
  if (i >= 0 && lines[i]) {
    // in the me plan the avatar itself is "bot" and the partner "user" (the other plan has them the other way round)
    b.firstChild.textContent = lines[i].speaker === 'bot' ? '나' : '상대';
    b.lastChild.textContent = [...lines[i].text].slice(0, plans.me.saidChars(t)).join('');
  } else {
    b.firstChild.textContent = '';
    b.lastChild.textContent = '';
  }
  $('time').value = String(t);
  $('clock').textContent = `${fmt(t)} / ${fmt(duration)}초`;
};

const loop = (now) => {
  try {
    if (playing) {
      t += Math.min(Math.max((now - lastNow) / 1000, 0), 0.1);
      lastNow = now;
      if (t >= duration) { t = duration; setPlaying(false); }
      dirty = true;
    }
    if (dirty) { dirty = false; frame(); }
  } catch (e) {
    setPlaying(false);
    showError(e);
  }
  requestAnimationFrame(loop);
};

try {
  wasm = await init();
  index = await getJson('performances/index.json');
  const manifest = await getJson('bundle/manifest.json');
  const files = ['manifest.json', 'catalog.json', 'shared.json', ...Object.values(manifest.items).map((i) => i.file)];
  const builder = new BundleBuilder();
  const blobs = await Promise.all(files.map((f) => getBytes('bundle/' + f)));
  files.forEach((f, i) => builder.addFile(f, blobs[i]));
  const bundle = builder.build();
  engines = {};
  for (const v of views) engines[v.key] = new AvatarEngine(bundle, JSON.stringify(index.combos[v.key]));

  for (const s of index.samples) {
    const o = document.createElement('option');
    o.value = s.id;
    o.textContent = s.title;
    $('sample').appendChild(o);
  }
  $('sample').addEventListener('change', () => loadSample($('sample').value));
  $('toggle').addEventListener('click', () => {
    if (!plans) return;
    if (!playing && t >= duration) t = 0;
    setPlaying(!playing);
  });
  $('again').addEventListener('click', () => { if (!plans) return; t = 0; dirty = true; setPlaying(true); });
  $('time').addEventListener('input', () => {
    if (!plans) return;
    setPlaying(false);
    t = +$('time').value;
    dirty = true;
  });
  await loadSample(index.samples[0].id);
  requestAnimationFrame(loop);
} catch (e) {
  showError(e);
}
