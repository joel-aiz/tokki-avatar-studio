// Open the studio and each of its tabs in turn; prints, per tab, the panel shown, and the script errors met on the way
// (the page's scripts, catalog/studio/*.js, share one scope: a name one leaves out shows here).
// usage: node tests/viewer_tabs.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    const modes = await page.$$eval('#modes button', (bs) => bs.map((b) => b.dataset.mode));
    const tabs = {};
    for (const m of modes) {
      await page.click(`#modes button[data-mode="${m}"]`);
      await new Promise((r) => setTimeout(r, 400));
      tabs[m] = await page.evaluate(() => [...document.querySelectorAll('.panel')].filter((p) => !p.hidden).map((p) => p.id));
    }
    process.stdout.write(JSON.stringify({ modes, tabs, errors }));
  } finally {
    await browser.close();
  }
})();
