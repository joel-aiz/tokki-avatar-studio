// The web build draws what the Mac's build draws: each test pose against engine/fixtures/out/native (written by
// the core's render test). usage: node engine/web/test/parity.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, '../../fixtures/out');
const wasm = await import(path.join(here, '../pkg-node/avatar_web.js'));
const { BundleBuilder, AvatarEngine } = wasm.default ?? wasm;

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
console.log('worst', worst, 'poses checked', checked);
if (!Number.isFinite(worst) || worst > 0.0005) { console.error('the web build draws otherwise'); process.exit(1); }
