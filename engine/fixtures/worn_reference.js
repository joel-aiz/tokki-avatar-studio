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
    // pages.jsonl: every item, among others, in a motion or two: {items, motion, frame, svg, at}
    const count = await page.evaluate(() => {
      sampleOn = true; editSelection = null; bodyOnly = true;
      const of = (o, k) => o.filter((id) => id.startsWith(k) && !id.includes('#')), ids = PARTS_V2.map((it) => it.id);
      const T = of(ids, 'top/top'), B = of(ids, 'bottom/bottom'), S = of(Object.keys(SHOES_V2), 'shoes/shoes'), K = of(Object.keys(SOCKS_V2), 'socks/socks');
      const n = Math.max(T.length, B.length, S.length, K.length);
      const list = [...of(ids, 'top/setup').map((id) => [[id.slice(4)], setupWorn(id.slice(4))]), ...Object.keys(SPITEMS_V2).map((id) => [[id], id]),
        ...Array.from({ length: 2 * n }, (_, i) => {  // (once with shoes, once with socks, now and then with both)
          const w = { top: T[i % T.length], bottom: B[(i * 3 + 1) % B.length], shoes: i < n || i % 3 === 0 ? S[i % S.length] : 'none', socks: i >= n ? K[i % K.length] : '' };
          return [Object.values(w).filter((v) => v && v !== 'none'), w]; })];
      const names = Object.keys(MOTIONS).filter((k) => MOTIONS[k].tracks && MOTIONS[k].group !== 'made'), put = (...ms) => ms.reduce(mul), X = STUDIO_FACE.xform;
      window.pages = list.flatMap(([items, w], i) => [0, 1].map((k) => () => {
        if (typeof w === 'string') { wear({ top: '', bottom: '', shoes: '', socks: '' }); $('outfitSetup').value = w; } else { $('outfitSetup').value = ''; wear(w); }
        const motion = names[(i * 2 + k) % names.length], m = MOTIONS[motion], frame = Math.round(motionEnd(m) * (0.15 + 0.7 * ((i * 7 + k * 3) % 11) / 11));
        const st = motionAt(m, frame), W = worlds(ruled(st), true), fc = st.face;
        return { items, motion, frame, svg: rigSvg(st), at: [put(W.head, tr((fc?.turn || 0) * FACE_K.headPx, (fc?.pitch || 0) * FACE_K.headPx), X), put(W.head, studioTurn(fc), X), put(W.torso, X)] };
      }));
      return pages.length;
    });
    const out = fs.openSync(path.join(folder, 'pages.jsonl'), 'w');
    for (let i = 0; i < count; i += 20) fs.writeSync(out, await page.evaluate((i) => pages.slice(i, i + 20).map((p) => JSON.stringify(p()) + '\n').join(''), i));
    fs.closeSync(out);
  } finally { await browser.close(); server.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
