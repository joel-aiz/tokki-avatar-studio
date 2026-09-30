// Draw poses with the rig engine prototype (catalog/rig_engine.js) in a browser, at the canvas' own size, and save
// each as a PNG, to compare with the pipeline's picture of the same pose (tests/test_rig_engine.py).
// usage: node tests/engine_render.js <studio url> <selection json> <poses json: {name: pose}> <out dir>
const fs = require('fs');
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection, poses, dir] = process.argv.slice(2);
  const base = url.replace(/\/[^/]*$/, '/');
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(base + 'rig_engine.js');  // the studio's origin, for its API
    const out = await page.evaluate(async (base, selection, poses) => {
      eval(await (await fetch(base + 'rig_engine.js')).text());
      const post = (u, b) => fetch(base + u, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) }).then((r) => r.json());
      const t0 = performance.now();
      const [pkg, tables] = await Promise.all([post('api/rig/package', { selection }), fetch(base + 'api/rig/channels').then((r) => r.json())]);
      const loaded = performance.now() - t0;
      const engine = new RigEngine(pkg, tables);
      const canvas = document.createElement('canvas');
      canvas.width = pkg.canvas[0] * 2; canvas.height = pkg.canvas[1] * 2;
      const ctx = canvas.getContext('2d');
      const shots = {}, ms = {};
      for (const [name, pose] of Object.entries(poses)) {
        engine.setTarget(pose); engine.snap();
        const t = performance.now();
        engine.draw(ctx, canvas.width, canvas.height);
        ms[name] = performance.now() - t;
        shots[name] = canvas.toDataURL('image/png');
      }
      return { shots, ms, loaded, layers: pkg.layers.length, missing: pkg.missing };
    }, base, JSON.parse(selection), JSON.parse(poses));
    for (const [name, data] of Object.entries(out.shots)) fs.writeFileSync(`${dir}/engine_${name}.png`, Buffer.from(data.split(',')[1], 'base64'));
    delete out.shots;
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
