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
    // the 연기 tab: 대화 picked on top, the tab still pressed; another tab and back: 대화 again
    const shown = () => page.evaluate(() => ({
      panels: [...document.querySelectorAll('.panel')].filter((p) => !p.hidden).map((p) => p.id),
      tab: document.querySelector('#modes button[aria-pressed="true"]').dataset.mode,
      view: [...document.querySelectorAll('.panel:not([hidden]) .tab-view button[aria-pressed="true"]')].map((b) => b.dataset.view) }));
    await page.click('#modes button[data-mode="acting"]');
    const script = await shown();
    await page.click('#panel-acting .tab-view button[data-view="chat"]');
    await new Promise((r) => setTimeout(r, 400));
    const talk = await shown();
    await page.click('#modes button[data-mode="motion"]');
    await page.click('#modes button[data-mode="acting"]');
    await new Promise((r) => setTimeout(r, 400));
    const back = await shown();
    // 파츠 시스템 (the header): v1 at first; v2 shows the 리깅 tab's 리깅 테스트, says the motion tabs show v1 alone and
    // shuts their makes; kept over a reload; v1 again opens them
    const parts = () => page.evaluate(() => ({
      pressed: [...document.querySelectorAll('#parts-list .parts-option[aria-checked="true"]')].map((b) => b.dataset.parts),
      button: document.querySelector('#btn-parts-menu').textContent,
      open: !document.querySelector('#parts-list').hidden,
      note: document.querySelector('#parts-note').hidden ? '' : document.querySelector('#parts-note').textContent,
      plus: document.querySelector('#motion-cards .card.new-motion')?.classList.contains('blocked') ?? null }));
    await page.click('#modes button[data-mode="rig"]');
    await new Promise((r) => setTimeout(r, 400));
    const v1 = { ...(await shown()), ...(await parts()) };
    await page.click('#btn-parts-menu');
    await page.click('#parts-list .parts-option[data-parts="v2"]');
    await new Promise((r) => setTimeout(r, 400));
    const v2 = { ...(await shown()), ...(await parts()) };
    const frame = await page.$eval('#rigtest-frame', (f) => f.getAttribute('src'));
    await page.click('#modes button[data-mode="motion"]');
    await page.waitForSelector('#motion-cards .card.new-motion', { timeout: 30000 });
    await new Promise((r) => setTimeout(r, 400));
    const motionV2 = await parts();
    // 모아보기 with v2: the 리깅 테스트's grid, the v2 outfits in its poses
    await page.click('#modes button[data-mode="lab"]');
    await page.waitForFunction(() => document.querySelector('#lab-frame').contentDocument?.querySelectorAll('#gridRows .row').length > 0,
                               { timeout: 30000 });
    const labV2 = await page.evaluate(() => {
      const d = document.querySelector('#lab-frame').contentDocument;
      return { src: document.querySelector('#lab-frame').getAttribute('src'),
               rows: [...d.querySelectorAll('#gridRows .row')].map((r) => [r.dataset.row, r.querySelectorAll('figure svg').length]),
               poses: [...d.querySelectorAll('#gridPoses button')].map((b) => b.dataset.pose) };
    });
    await page.reload({ waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    await page.click('#modes button[data-mode="rig"]');
    await new Promise((r) => setTimeout(r, 400));
    const reloaded = { ...(await shown()), ...(await parts()) };
    await page.click('#btn-parts-menu');
    await page.click('#parts-list .parts-option[data-parts="v1"]');
    await new Promise((r) => setTimeout(r, 400));
    const backV1 = { ...(await shown()), ...(await parts()) };
    process.stdout.write(JSON.stringify({ modes, tabs, acting: { script, talk, back },
                                          rig: { v1, v2, frame, motionV2, labV2, reloaded, backV1 }, errors }));
  } finally {
    await browser.close();
  }
})();
