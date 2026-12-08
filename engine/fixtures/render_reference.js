// The engine's reference pictures: each test combination (engine_bundle.write_fixtures) in each pose, drawn by the
// rig engine prototype (catalog/rig_engine.js, itself checked against the pipeline: tests/test_viewer.py), at the
// canvas' own size, and the rig controls of each pose; then the picked moments of the sample chats' acting
// (acting/picks.json): the pipeline's frame controls (acting/<sample>__<who>__human.frames.json) drawn as they are, the
// engine's controls replaced by them (the frame files leave a bone at rest, a morph at 0 and a tint at 0 out: draw reads
// a missing bone as no move, a missing morph as none and a missing tint as none; opacity is always written); and the
// picked frames of the fixed motions (motions/picks.json) from motions/<motion>__<the combination's type>.frames.json.
// usage: node engine/fixtures/render_reference.js engine/fixtures/out
const fs = require('fs');
const path = require('path');
const puppeteer = require('../../tools/node_modules/puppeteer-core');

(async () => {
  const out = process.argv[2];
  const engineSrc = fs.readFileSync(path.join(__dirname, '../../catalog/rig_engine.js'), 'utf8');
  const tables = JSON.parse(fs.readFileSync(path.join(out, 'tables.json'), 'utf8'));
  const poses = JSON.parse(fs.readFileSync(path.join(out, 'poses.json'), 'utf8'));
  const picks = JSON.parse(fs.readFileSync(path.join(out, 'acting/picks.json'), 'utf8'));
  const motionPicks = JSON.parse(fs.readFileSync(path.join(out, 'motions/picks.json'), 'utf8'));
  const framesOf = {};
  const frameAt = (sample, who, frame) => {
    const key = `${sample}__${who}`;
    framesOf[key] = framesOf[key] || JSON.parse(fs.readFileSync(path.join(out, `acting/${key}__human.frames.json`), 'utf8')).frames;
    return framesOf[key][frame];
  };
  const motionFrameAt = (motion, type, frame) => {
    const key = `motion:${motion}__${type}`;
    framesOf[key] = framesOf[key] || JSON.parse(fs.readFileSync(path.join(out, `motions/${motion}__${type}.frames.json`), 'utf8')).frames;
    return framesOf[key][frame];
  };
  fs.mkdirSync(path.join(out, 'refs'), { recursive: true });
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.evaluate(engineSrc);
    for (const file of fs.readdirSync(path.join(out, 'combos'))) {
      const combo = file.replace(/\.json$/, '');
      const { package: pkg, motionType } = JSON.parse(fs.readFileSync(path.join(out, 'combos', file), 'utf8'));
      const mine = picks.filter((p) => p.combo === combo)
        .map((p) => ({ name: `acting__${p.sample}__${p.who}__${p.frame}`, controls: frameAt(p.sample, p.who, p.frame) }))
        .concat(motionPicks.filter((p) => p.combo === combo)
          .map((p) => ({ name: `motion__${p.motion}__${combo}__${p.frame}`, controls: motionFrameAt(p.motion, motionType, p.frame), itemOpacity: p.itemOpacity })));
      const shots = await page.evaluate((pkg, tables, poses, mine) => {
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
        for (const p of mine) {
          const given = { bones: p.controls.bones || {}, morphs: p.controls.morphs || {}, opacity: p.controls.opacity || {}, tints: p.controls.tints || {} };
          if (p.itemOpacity) given.itemOpacity = p.itemOpacity; // (the face items' fade of a fade pick)
          engine.controls = () => given;
          engine.draw(ctx, canvas.width, canvas.height);
          res[p.name] = { png: canvas.toDataURL('image/png'), controls: given };
        }
        return res;
      }, pkg, tables, poses, mine);
      for (const [name, s] of Object.entries(shots)) {
        const file = /^(acting|motion)__/.test(name) ? name : `${combo}__${name}`;  // (a picked frame's name says whose it is)
        fs.writeFileSync(path.join(out, 'refs', `${file}.png`), Buffer.from(s.png.split(',')[1], 'base64'));
        fs.writeFileSync(path.join(out, 'refs', `${file}.controls.json`), JSON.stringify(s.controls));
      }
    }
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
