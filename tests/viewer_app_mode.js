// The studio page in the Mac app (the server run with AVATAR_APP=1, which says so in /app-mode.js): the tabs, the group
// titles and the 점검 button of the left-out features are not drawn, a tab sent to one lands on 편집, no request of
// the page is answered 404, and the tabs that stay open without a script error.
// usage: node tests/viewer_app_mode.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    const errors = [], notFound = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    // (an API, the 모아보기 page or a 점검 picture asked of the server and answered 404: favicon.ico and the like are not that)
    page.on('response', (r) => {
      const path = new URL(r.url()).pathname;
      if (r.status() === 404 && /^\/(api|lab|check-runs)\//.test(path)) notFound.push(`${r.request().method()} ${path}`);
    });
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    const app = await page.evaluate(() => window.AVATAR_APP);
    const modes = await page.$$eval('#modes button[data-mode]', (bs) => bs.map((b) => b.dataset.mode));
    const groups = await page.$$eval('#modes .mode-group-label', (ls) => ls.map((l) => l.textContent));
    const tabs = {};
    for (const m of modes) {
      await page.click(`#modes button[data-mode="${m}"]`);
      await new Promise((r) => setTimeout(r, 400));
      tabs[m] = await page.evaluate(() => [...document.querySelectorAll('.panel')].filter((p) => !p.hidden).map((p) => p.id));
    }
    // a tab sent to a left-out mode goes to 편집, its panel shown and its button pressed
    const sent = await page.evaluate(() => {
      const out = {};
      for (const m of ['acting', 'chat', 'check', 'package', 'lab']) {
        setMode(m);
        out[m] = [mode, [...document.querySelectorAll('.panel')].filter((p) => !p.hidden).map((p) => p.id),
                  [...document.querySelectorAll('#modes button[aria-pressed="true"]')].map((b) => b.dataset.mode)];
      }
      return out;
    });
    // the 아바타 tab: no 점검 button, and a check shown (as the tests' hook does) draws no badge on the cards
    await page.click('#modes button[data-mode="motion"]');
    await page.waitForFunction(() => document.querySelectorAll('#motion-cards .card').length > 1, { timeout: 60000 });
    const motion = await page.evaluate(() => {
      const names = [...document.querySelectorAll('#motion-cards .card[data-motion]')].map((c) => c.dataset.motion);
      if (window.studioShowMotionCheck) window.studioShowMotionCheck({ checked: names, issues: [] });
      const button = document.getElementById('btn-check-motions');
      return { cards: names.length, button: button ? [button.hidden, button.offsetParent !== null] : null,
               badges: document.querySelectorAll('#motion-cards .card .check').length,
               filterRow: [...document.querySelectorAll('.filter-row button')].map((b) => b.id).filter(Boolean) };
    });
    const lab = await page.evaluate(() => document.getElementById('lab-frame').getAttribute('src'));
    process.stdout.write(JSON.stringify({ app, modes, groups, tabs, sent, motion, lab, notFound, errors }));
  } finally {
    await browser.close();
  }
})();
