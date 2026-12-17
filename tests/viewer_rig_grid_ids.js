// The 모아보기 (?view=grid) draws every outfit in every pose in one page: each drawing's clips, masks and filters are
// named its own (rigSvg → ownIds), or Chrome takes the first of a name and cuts every cell's torso by the first cell's
// hem (동작04's shirt short, 동작05's gone). Says the ids pointed to (url(#…), href="#…") that are named more than once
// in the page, and how far a few cells as shown differ from their own markup drawn alone (pixels).
// usage: node tests/viewer_rig_grid_ids.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const CELLS = [['top/top001', '동작04'], ['top/top001', '동작05'], ['top/top003', '동작05'], ['bottom/bottom001', '동작05']];
(async () => {
  const b = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const p = await b.newPage(); const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  await p.setViewport({ width: 1400, height: 900 });
  await p.goto(process.argv[2] + '?view=grid');
  await p.evaluate(() => localStorage.removeItem('pose-rig-lab.grid'));
  await p.reload();
  await p.waitForFunction(() => document.getElementById('gridRows').dataset.done === '1', { timeout: 120000 });
  const out = { errors };
  out.shared = await p.evaluate(() => {
    // (read off the elements: the cells' markup as one string is tens of MB)
    const rows = document.getElementById('gridRows'), n = {}, pointed = new Set();
    for (const e of rows.querySelectorAll('[id]')) n[e.id] = (n[e.id] || 0) + 1;
    for (const e of rows.querySelectorAll('[clip-path],[mask],[filter],use')) for (const a of ['clip-path', 'mask', 'filter', 'href']) {
      const m = (e.getAttribute(a) || '').match(/^url\(#(.+)\)$|^#(.+)$/); if (m) pointed.add(m[1] || m[2]); }
    return Object.entries(n).filter(([id, k]) => k > 1 && pointed.has(id)).map(([id, k]) => `${id} ×${k}`).slice(0, 10);
  });
  const solo = await b.newPage();
  out.cells = {};
  for (const [id, pose] of CELLS) {
    await p.bringToFront();  // (a tab behind the other draws no frames: requestAnimationFrame waits for ever)
    const fig = await p.$(`.row[data-row="${id}"] figure[data-pose="${pose}"] svg`);
    // (shot from the window, the cell scrolled into it: an element's shot lays out the whole long page and stalls)
    const { w, svg, r } = await fig.evaluate((e) => { e.scrollIntoView({ block: 'center' }); const q = e.getBoundingClientRect();
      return { w: q.width, svg: e.innerHTML, r: { x: q.x, y: q.y, width: q.width, height: q.height } }; });
    await p.evaluate(() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok))));
    const shown = { png: await p.screenshot({ encoding: 'base64' }), r };  // (the window shot, cut to the cell below)
    await solo.setViewport({ width: Math.ceil(w) + 2, height: Math.ceil(w * 1.4) + 2 });
    await solo.bringToFront();
    await solo.setContent(`<body style="margin:0"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 280" style="width:${w}px;height:auto;aspect-ratio:200/280;display:block;background:#fafaf8;border-radius:6px">${svg}</svg></body>`);
    const sr = await solo.$eval('svg', (e) => { const q = e.getBoundingClientRect(); return { x: q.x, y: q.y, width: q.width, height: q.height }; });
    const alone = { png: await solo.screenshot({ encoding: 'base64' }), r: sr };
    out.cells[`${id} ${pose}`] = await solo.evaluate(async (a, c) => {
      const load = (s) => new Promise((r) => { const im = new Image(); im.onload = () => r(im); im.src = 'data:image/png;base64,' + s; });
      const [A, C] = [await load(a.png), await load(c.png)], w = Math.floor(Math.min(a.r.width, c.r.width)), h = Math.floor(Math.min(a.r.height, c.r.height));
      const cv = document.createElement('canvas'); cv.width = w; cv.height = h; const g = cv.getContext('2d');
      const cut = (im, r) => { g.clearRect(0, 0, w, h); g.drawImage(im, Math.round(r.x), Math.round(r.y), w, h, 0, 0, w, h); return g.getImageData(0, 0, w, h).data; };
      const da = cut(A, a.r); cut(C, c.r);
      const dc = g.getImageData(0, 0, w, h).data; let n = 0;
      for (let k = 0; k < da.length; k += 4) if (Math.abs(da[k] - dc[k]) + Math.abs(da[k + 1] - dc[k + 1]) + Math.abs(da[k + 2] - dc[k + 2]) > 60) n++;
      return n;
    }, shown, alone);
  }
  console.log(JSON.stringify(out));
  await b.close();
})();
