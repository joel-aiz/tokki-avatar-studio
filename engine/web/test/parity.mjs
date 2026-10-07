// The web build draws what the Mac's build draws: each test pose against engine/fixtures/out/native (written by
// the core's render test). usage: node engine/web/test/parity.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, '../../fixtures/out');
const wasm = await import(path.join(here, '../pkg-node/avatar_web.js'));
const { BundleBuilder, AvatarEngine, Performance } = wasm.default ?? wasm;

const builder = new BundleBuilder();
const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)]);
for (const f of walk(path.join(out, 'bundle'))) builder.addFile(path.relative(path.join(out, 'bundle'), f).split(path.sep).join('/'), fs.readFileSync(f));
const bundle = builder.build();
const poses = JSON.parse(fs.readFileSync(path.join(out, 'poses.json'), 'utf8'));
let worst = 0;
let checked = 0;
if (Object.keys(poses).length === 0) { console.error('poses.json has no poses'); process.exit(1); }
for (const id of ['basic', 'coat']) {
  const combo = JSON.parse(fs.readFileSync(path.join(out, 'combos', `${id}.json`), 'utf8'));
  for (const [name, pose] of Object.entries(poses)) {
    const engine = new AvatarEngine(bundle, JSON.stringify(combo.selection));
    for (const [k, v] of Object.entries(pose.face || {})) engine.setChannel(k, v);
    for (const [k, v] of Object.entries(pose.feel || {})) engine.setFeeling(k, v);
    if (pose.look) engine.setLook(pose.look.x || 0, pose.look.y || 0, pose.look.head || 0);
    for (const [s, a] of Object.entries(pose.arms || {})) engine.setArm(s === 'L', a[1]);
    for (const [s, l] of Object.entries(pose.legs || {})) engine.setLeg(s === 'L', l[0], l[1]);
    engine.snap();
    engine.render(545, 763);
    const got = engine.frameCopy();
    const want = fs.readFileSync(path.join(out, 'native', `${id}__${name}.rgba`));
    if (got.length !== want.length) { console.error(`${id}__${name}: the web frame is ${got.length} bytes, the Mac's is ${want.length}`); process.exit(1); }
    let differ = 0;
    for (let k = 0; k < want.length; k += 4) {
      const d = Math.max(Math.abs(got[k] - want[k]), Math.abs(got[k + 1] - want[k + 1]), Math.abs(got[k + 2] - want[k + 2]));
      if (d > 2) differ++;
    }
    worst = Math.max(worst, differ / (want.length / 4));
    checked++;
  }
}

// a broken plan throws; a good one tells its lines
let threw = false;
try { new Performance(new TextEncoder().encode('{ broken')); } catch { threw = true; }
if (!threw) { console.error('a broken plan did not throw'); process.exit(1); }
const first = new Performance(fs.readFileSync(path.join(out, 'performances', 'greeting__me.json')));
const firstLines = JSON.parse(first.linesJson());
if (!(first.duration > 1) || firstLines.length === 0 || first.saidLine(firstLines[0].start) !== 0 || first.saidLine(-5) !== -1) {
  console.error('the plan does not tell its lines'); process.exit(1);
}
// acting: the picked frames of the performances, seeked and drawn, against the Mac's
const index = JSON.parse(fs.readFileSync(path.join(out, 'performances', 'index.json'), 'utf8'));
const picks = JSON.parse(fs.readFileSync(path.join(out, 'acting', 'picks.json'), 'utf8'));
if (picks.length === 0) { console.error('picks.json has no picks'); process.exit(1); }
let actingChecked = 0;
for (const pick of picks) {
  const name = `acting__${pick.sample}__${pick.who}__${pick.frame}`;
  const selection = JSON.parse(fs.readFileSync(path.join(out, 'combos', `${pick.combo}.json`), 'utf8')).selection;
  if (JSON.stringify(selection) !== JSON.stringify(index.combos[pick.who])) console.warn(`${name}: the pick's combo ${pick.combo} differs from index.combos.${pick.who}`);
  const engine = new AvatarEngine(bundle, JSON.stringify(selection));
  engine.play(new Performance(fs.readFileSync(path.join(out, 'performances', `${pick.sample}__${pick.who}.json`))));
  engine.seek(pick.frame / 30);
  engine.render(545, 763);
  const got = engine.frameCopy();
  const want = fs.readFileSync(path.join(out, 'native', `${name}.rgba`));
  if (got.length !== want.length) { console.error(`${name}: the web frame is ${got.length} bytes, the Mac's is ${want.length}`); process.exit(1); }
  let differ = 0;
  for (let k = 0; k < want.length; k += 4) {
    const d = Math.max(Math.abs(got[k] - want[k]), Math.abs(got[k + 1] - want[k + 1]), Math.abs(got[k + 2] - want[k + 2]));
    if (d > 2) differ++;
  }
  worst = Math.max(worst, differ / (want.length / 4));
  actingChecked++;
}
console.log('worst', worst, 'poses checked', checked, 'acting checked', actingChecked);
if (!Number.isFinite(worst) || worst > 0.0005) { console.error('the web build draws otherwise'); process.exit(1); }
