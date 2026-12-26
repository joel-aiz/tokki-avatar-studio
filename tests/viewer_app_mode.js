// The studio page in the Mac app (the server run with AVATAR_APP=1, which says so in /app-mode.js): the tabs, the group
// titles and the 점검 button of the left-out features are not drawn, a tab sent to one lands on 편집, no request of
// the page is answered 404, and the tabs that stay open without a script error.
// usage: node tests/viewer_app_mode.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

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
    const groups = await page.$$eval('#menus button', (ls) => ls.map((l) => l.textContent));
    const tabs = {};
    for (const m of modes) {
      await openTab(page, m);
      await new Promise((r) => setTimeout(r, 400));
      tabs[m] = await page.evaluate(() => [...document.querySelectorAll('.panel')].filter((p) => !p.hidden).map((p) => p.id));
    }
    // a tab sent to a left-out mode goes to 편집, its panel shown and its button pressed
    const sent = await page.evaluate(() => {
      const out = {};
      for (const m of ['acting', 'chat', 'check', 'lab']) {
        setMode(m);
        out[m] = [mode, [...document.querySelectorAll('.panel')].filter((p) => !p.hidden).map((p) => p.id),
                  [...document.querySelectorAll('#modes button[aria-pressed="true"]')].map((b) => b.dataset.mode)];
      }
      return out;
    });
    // the 아바타 tab: no 점검 button, and a check shown (as the tests' hook does) draws no badge on the cards
    await openTab(page, 'motion');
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
    // an outfit of the catalog in every pose with its memos, its 의상 조정 and 조각 수정 to look at; no upload
    await openTab(page, 'edit');
    await page.evaluate(() => [...document.querySelectorAll('#tabs button')].find((b) => b.textContent === '의상').click());
    const top = () => [...document.querySelectorAll('#grid .cell')].find((c) => c.querySelector('.name')?.textContent === 'top001');
    await page.waitForFunction(`(${top})()`);
    await page.evaluate(`(${top})().click()`);
    await page.waitForFunction(`(${top})().querySelector('.cell-open')`);
    const poses = { upload: !!(await page.$('#grid .cell.upload')) };
    await page.evaluate(`(${top})().querySelector('.cell-open').click()`);
    const inFrame = async (ready) => {
      await page.waitForFunction((ready) => { try { return document.querySelector('#draft-frame').contentWindow.eval(ready); } catch { return false; } }, { timeout: 30000 }, ready);
      return (await page.$('#draft-frame')).contentFrame();
    };
    let frame = await inFrame("document.querySelectorAll('#draftView figure').length === 11");
    await frame.click('[data-cell="0"]');
    await frame.type('#draftMemo', '앱에서 쓴 메모');
    await frame.click('#draftMemoSave');
    await page.waitForFunction(() => !document.getElementById('btn-draft-memos').hidden);
    poses.memos = await page.$eval('#btn-draft-memos', (b) => b.textContent);
    await page.evaluate(() => document.querySelectorAll('#draft-view button')[1].click());
    frame = await inFrame(`document.body.classList.contains('draft-moves') && !!document.querySelector('#peList button')`);
    poses.own = await frame.$$eval('#labNav button.own', (bs) => bs.map((b) => b.checkVisibility()));
    // 의상 조정 and 조각 수정 saved: in the app's data folder
    await frame.waitForFunction(() => document.querySelector('#pePast'));  // (the saved ones read: it can save)
    await frame.evaluate(() => { const s = document.getElementById('topLength'); s.value = 'tuck'; s.dispatchEvent(new Event('input')); });
    await frame.waitForFunction(() => document.getElementById('fitSaved').textContent === '이 상의에 저장됨');
    await frame.evaluate(() => { document.querySelector('#peList button').click(); const c = document.getElementById('peFill'); c.value = '#123456'; c.dispatchEvent(new Event('input')); c.dispatchEvent(new Event('change')); });
    await frame.evaluate(() => document.getElementById('peSave').click());
    await frame.waitForFunction(() => document.getElementById('peFlow').textContent);
    poses.flow = await frame.$eval('#peFlow', (b) => b.textContent);
    poses.saved = await frame.evaluate(() => ['fitSaved', 'peSaved'].map((i) => document.getElementById(i).textContent));
    process.stdout.write(JSON.stringify({ poses, app, modes, groups, tabs, sent, motion, lab, notFound, errors }));
  } finally {
    await browser.close();
  }
})();
