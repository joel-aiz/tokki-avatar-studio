// The engine's reference pictures: each test combination (engine_bundle.write_fixtures) in each pose, drawn by the
// rig engine prototype (catalog/rig_engine.js, itself checked against the pipeline: tests/test_viewer.py), at the
// canvas' own size, and the rig controls of each pose.
// usage: node engine/fixtures/render_reference.js engine/fixtures/out
const fs = require('fs');
const path = require('path');
const puppeteer = require('../../tools/node_modules/puppeteer-core');

(async () => {
  const out = process.argv[2];
  const engineSrc = fs.readFileSync(path.join(__dirname, '../../catalog/rig_engine.js'), 'utf8');
  const tables = JSON.parse(fs.readFileSync(path.join(out, 'bundle/shared.json'), 'utf8')).tables;
  const poses = JSON.parse(fs.readFileSync(path.join(out, 'poses.json'), 'utf8'));
  fs.mkdirSync(path.join(out, 'refs'), { recursive: true });
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.evaluate(engineSrc);
    for (const file of fs.readdirSync(path.join(out, 'combos'))) {
      const combo = file.replace(/\.json$/, '');
      const pkg = JSON.parse(fs.readFileSync(path.join(out, 'combos', file), 'utf8')).package;
      const shots = await page.evaluate((pkg, tables, poses) => {
        const engine = new RigEngine(pkg, tables);
        const canvas = document.createElement('canvas');
        canvas.width = pkg.canvas[0]; canvas.height = pkg.canvas[1];
        const ctx = canvas.getContext('2d');
        const res = {};
        for (const [name, pose] of Object.entries(poses)) {
          engine.setTarget(pose); engine.snap();
          engine.draw(ctx, canvas.width, canvas.height);
          res[name] = { png: canvas.toDataURL('image/png'), controls: engine.controls(engine.pose) };
        }
        return res;
      }, pkg, tables, poses);
      for (const [name, s] of Object.entries(shots)) {
        fs.writeFileSync(path.join(out, 'refs', `${combo}__${name}.png`), Buffer.from(s.png.split(',')[1], 'base64'));
        fs.writeFileSync(path.join(out, 'refs', `${combo}__${name}.controls.json`), JSON.stringify(s.controls));
      }
    }
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
