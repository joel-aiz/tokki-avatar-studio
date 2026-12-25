// The page's part of worn_reference.py: told.json's cases worn on the 리깅 테스트 page, each motion's body (motionData) and
// the picked frames of the whole avatar, on the studio's canvas. usage: node engine/fixtures/worn_reference.js <folder>
const fs = require('fs'), http = require('http'), path = require('path');
const puppeteer = require('../../tools/node_modules/puppeteer-core');
(async () => {
  const folder = process.argv[2], told = JSON.parse(fs.readFileSync(path.join(folder, 'told.json'), 'utf8'));
  const html = fs.readFileSync(path.join(__dirname, '../../catalog/rig_test/index.html'));
  // (a page opened as a file draws no avatar of 편집's)
  const server = http.createServer((q, r) => { if (q.url === '/') r.setHeader('Content-Type', 'text/html; charset=utf-8').end(html); else r.writeHead(404).end('{}'); });
  await new Promise((done) => server.listen(0, '127.0.0.1', done));
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 545, height: 763 });
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    for (const [name, c] of Object.entries(told)) {
      const made = await page.evaluate((c) => {
        wear(typeof c.outfit === 'string' ? setupWorn(c.outfit) : c.outfit);
        sampleOn = false; editSelection = c.selection;
        avatarAsk = new Map(Object.entries(c.avatars).map(([m, got]) => [m, Object.assign(Promise.resolve(), { got })]));
        const body = { motions: {} }, shots = {}, back = inv(STUDIO_FACE.xform).join(' ');
        for (const m of c.motions) {
          const d = motionData(m); body.xform = d.xform; Object.assign(body.motions, d.motions);
          motionFrames(MOTIONS[m]).forEach((s, f) => { if (c.frames.includes(f)) shots[`${m}__${f}`] = `<svg xmlns="http://www.w3.org/2000/svg" width="545" height="763"><g transform="matrix(${back})">${s.replace(MARKUP['-'], '')}</g></svg>`; });
        }
        return { body, shots };
      }, c);
      fs.writeFileSync(path.join(folder, `${name}.told.json`), JSON.stringify(made.body));
      const one = await browser.newPage();
      await one.setViewport({ width: 545, height: 763 });
      for (const [shot, svg] of Object.entries(made.shots)) {
        await one.setContent(`<body style="margin:0;background:transparent">${svg}`);
        await one.screenshot({ path: path.join(folder, `${name}__${shot}.png`), omitBackground: true });
      }
      await one.close();
    }
  } finally { await browser.close(); server.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
