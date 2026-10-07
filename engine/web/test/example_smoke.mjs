// The call sequence of engine/web/main.js, run under Node: two engines, every sample's two plans, play, then seek/render/said*.
// usage: node engine/web/test/example_smoke.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, '../../fixtures/out');
const wasm = await import(path.join(here, '../pkg-node/avatar_web.js'));
const { BundleBuilder, AvatarEngine, Performance } = wasm.default ?? wasm;
const fail = (m) => { console.error('FAIL: ' + m); process.exit(1); };

const builder = new BundleBuilder();
const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)]);
for (const f of walk(path.join(out, 'bundle'))) builder.addFile(path.relative(path.join(out, 'bundle'), f).split(path.sep).join('/'), fs.readFileSync(f));
const bundle = builder.build();
const index = JSON.parse(fs.readFileSync(path.join(out, 'performances/index.json'), 'utf8'));
const keys = ['other', 'me'];
const engines = Object.fromEntries(keys.map((k) => [k, new AvatarEngine(bundle, JSON.stringify(index.combos[k]))]));
const W = 545, H = 763;
let totalMs = 0, frames = 0;
for (const s of index.samples) {
  const plans = Object.fromEntries(keys.map((k) => [k, new Performance(fs.readFileSync(path.join(out, 'performances', `${s.id}__${k}.json`)))]));
  for (const k of keys) engines[k].play(plans[k]);
  const lines = JSON.parse(plans.me.linesJson());
  const other = JSON.parse(plans.other.linesJson());
  if (lines.length !== other.length || lines.some((l, i) => l.text !== other[i].text || l.start !== other[i].start || l.end !== other[i].end)) fail(`${s.id}: the two plans carry different lines`);
  const dur = plans.me.duration;
  let said = 0, longest = 0;
  for (let t = 0; t <= dur + 1e-9; t += 1 / 30) {
    const t0 = performance.now();
    for (const k of keys) {
      engines[k].seek(t);
      engines[k].render(W, H);
      if (engines[k].frameLen() !== W * H * 4) fail(`${s.id} ${k} t=${t}: frame length ${engines[k].frameLen()}`);
    }
    totalMs += performance.now() - t0;
    frames++;
    const i = plans.me.saidLine(t);
    if (i >= 0) { said++; longest = Math.max(longest, plans.me.saidChars(t)); if (!lines[i]) fail(`${s.id}: saidLine ${i} has no line`);
      const n = plans.me.saidChars(t), whole = [...lines[i].text];
      const shown = whole.slice(0, n).join('');
      if ([...shown].length !== Math.min(n, whole.length)) fail(`${s.id} t=${t}: shown text has ${[...shown].length} code points, saidChars ${n}`);
    }
  }
  if (said === 0) fail(`${s.id}: no line is said at any moment`);
  console.log(`${s.id}: ${dur.toFixed(1)} s, ${lines.length} lines, said at ${said} frames, most chars ${longest}`);
}
console.log(`ok: ${frames} frames, ${(totalMs / frames).toFixed(1)} ms per frame for two avatars (seek + render)`);
