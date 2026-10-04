// engine/web/main.js
import init, { BundleBuilder, AvatarEngine } from './pkg/avatar_web.js';

const selection = { faceexpression: 'faceexpression001-01', hair: 'hair001', top: 'top003', bottom: 'bottom001' };
const wasm = await init();
const manifest = await (await fetch('bundle/manifest.json')).json();
const files = ['manifest.json', 'catalog.json', 'shared.json', ...Object.values(manifest.items).map((i) => i.file)];
const builder = new BundleBuilder();
for (const f of files) builder.addFile(f, new Uint8Array(await (await fetch('bundle/' + f)).arrayBuffer()));
const engine = new AvatarEngine(builder.build(), JSON.stringify(selection));
const canvas = document.getElementById('view');
const ctx = canvas.getContext('2d');
const $ = (id) => document.getElementById(id);
let last = performance.now();
const loop = (now) => {
  engine.setFeeling('joy', +$('joy').value);
  engine.setLook(+$('gaze').value, 0, 1);
  engine.setArm(false, +$('arm').value);
  engine.tick((now - last) / 1000);
  last = now;
  const t = performance.now();
  engine.render(canvas.width, canvas.height);
  const pixels = new Uint8ClampedArray(wasm.memory.buffer, engine.framePtr(), engine.frameLen());
  ctx.putImageData(new ImageData(pixels, canvas.width, canvas.height), 0, 0);
  $('ms').textContent = `계산·그리기 ${(performance.now() - t).toFixed(1)} ms`;
  requestAnimationFrame(loop);
};
requestAnimationFrame(loop);
