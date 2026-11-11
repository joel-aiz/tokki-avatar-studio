// The maker's 「사용자 설정」 in a real page: turn it on, drag on the preview over the avatar drawn at rest (its item
// layers carry z-indexes in the hundreds), and print what the pointer met and the box kept.
// usage: node tests/viewer_area.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url] = process.argv.slice(2);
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
    await page.click('#create-scope [data-area]');
    await page.waitForFunction(() => !document.getElementById('brief-overlay').hidden, { timeout: 60000 });
    const r = await page.$eval('#brief-overlay', (el) => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; });
    const at = [r[0] + r[2] * 0.3, r[1] + r[3] * 0.2];
    const met = await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.closest('#brief-overlay'), at);
    await page.mouse.move(at[0], at[1]);
    await page.mouse.down();
    await page.mouse.move(r[0] + r[2] * 0.5, r[1] + r[3] * 0.3, { steps: 5 });
    await page.mouse.move(r[0] + r[2] * 0.7, r[1] + r[3] * 0.4, { steps: 5 });
    await page.mouse.up();
    const box = await page.evaluate(() => createAreaBox);
    process.stdout.write(JSON.stringify({ met, box, errors }));
  } finally {
    await browser.close();
  }
})();
