// The maker's 「사용자 설정」 in a real page: turn it on, drag on the preview over the avatar drawn at rest (its item
// layers carry z-indexes in the hundreds), and print what the pointer met and the box kept. With `mark` after the url,
// a mark is picked under the base first: what the overlay drew of it and whether it took the pointer, then the box
// drawn starting on it, and where the mark is drawn in the box. With `scope`, 고칠 범위's list is used first: the parts'
// boxes over the preview, the list ticked and cleared, 박스 표시 off and on.
// usage: node tests/viewer_area.js <viewer url> [mark|scope]
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, how] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1400, height: 1000 });
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    await page.evaluate(() => setMode('create'));
    await page.waitForSelector('#create-scope [data-area]');
    const out = { errors };
    // the mark drawn: its group's box on the screen, its shapes, and what the pointer meets over it
    const markSeen = () => page.evaluate(() => {
      const g = document.querySelector('#brief-overlay .mark-pick');
      if (!g) return null;
      const b = g.getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2;
      return { box: [b.left, b.top, b.width, b.height], shapes: g.querySelectorAll('path, circle, ellipse').length,
               over: !!document.elementFromPoint(x, y)?.closest('#brief-overlay') };
    });
    if (how === 'mark') {
      await page.waitForFunction(() => document.querySelectorAll('#create-mark option').length > 1, { timeout: 60000 });
      out.options = await page.$$eval('#create-mark option', (os) => os.map((o) => o.value));
      await page.select('#create-mark', 'anger');
      await page.waitForFunction(() => !!document.querySelector('#brief-overlay .mark-pick'), { timeout: 60000 });
      out.mark = await markSeen();
      out.chip = await page.$eval('#create-scope', (el) => !!el.querySelector('[data-part^="graphic:"]'));
    }
    if (how === 'scope') {
      // 고칠 범위's list: the parts' boxes over the preview (all ticked), the list opened by its button, 전체 선택 clearing
      // them all (the makes stopped), one part ticked, a press outside closing it, 박스 표시 hiding the boxes
      const seen = () => page.evaluate(() => ({
        rects: document.querySelectorAll('#brief-overlay .scope-rect').length,
        names: [...document.querySelectorAll('#brief-overlay .scope-name')].map((t) => t.textContent),
        hidden: document.getElementById('brief-overlay').hidden,
        open: !document.getElementById('create-scope-menu').hidden,
        summary: document.querySelector('.create-scope-summary').textContent,
        // (stopped for want of a scope: said under the list; the buttons may be off for the connection too, in a test)
        stopped: [createScopeEmpty(), !!document.querySelector('#create-scope .create-scope-none')],
        focus: document.activeElement?.dataset?.part || document.activeElement?.dataset?.scope || '',
      }));
      await page.waitForFunction(() => document.querySelectorAll('#brief-overlay .scope-rect').length > 0, { timeout: 60000 });
      out.all = await seen();
      await page.click('.create-scope-toggle');
      out.opened = await seen();
      await page.click('#create-scope input[data-scope="all"]');
      out.none = await seen();
      await page.click('#create-scope input[data-part="mouth"]');
      out.mouth = await seen();
      await page.mouse.click(5, 990);
      out.closed = await seen();
      await page.click('#btn-create-boxes');
      out.boxesOff = await seen();
      await page.click('#btn-create-boxes');
      out.boxesOn = await seen();
      await page.click('.create-scope-toggle');
      await page.click('#create-scope input[data-scope="all"]');
      out.allAgain = await seen();
      await page.keyboard.press('Escape');
      out.escaped = await seen();
    }
    await page.click('#create-scope [data-area]');
    await page.waitForFunction(() => !document.getElementById('brief-overlay').hidden && !!createAreaFace, { timeout: 60000 });
    const r = await page.$eval('#brief-overlay', (el) => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; });
    // (with a mark, the drag starts on it: it must not keep the box from being drawn)
    const at = out.mark ? [out.mark.box[0] + out.mark.box[2] / 2, out.mark.box[1] + out.mark.box[3] / 2]
      : [r[0] + r[2] * 0.3, r[1] + r[3] * 0.2];
    out.met = await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.closest('#brief-overlay'), at);
    const to = [Math.min(at[0] + r[2] * 0.25, r[0] + r[2] - 2), Math.min(at[1] + r[3] * 0.15, r[1] + r[3] - 2)];
    await page.mouse.move(at[0], at[1]);
    await page.mouse.down();
    await page.mouse.move((at[0] + to[0]) / 2, (at[1] + to[1]) / 2, { steps: 5 });
    await page.mouse.move(to[0], to[1], { steps: 5 });
    await page.mouse.up();
    out.box = await page.evaluate(() => createAreaBox);
    out.drawn = [at[0], at[1], to[0], to[1]];
    if (out.mark) out.inBox = await markSeen();
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
