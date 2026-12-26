// The studio's 점검 tab on a run made beforehand: its issues listed, one dismissed and shown again, one opened.
// usage: node tests/viewer_check_tab.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const errors = [];
  try {
    const page = await browser.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    const offered = [];  // what each box offers (보관: a name with the run's date and time)
    page.on('dialog', (d) => { offered.push(d.defaultValue()); d.accept('테스트용'); });  // 숨기기 asks why
    await page.goto(url, { waitUntil: 'networkidle0' });
    await openTab(page, 'check');
    await page.waitForFunction(() => document.querySelectorAll('.check-issue').length > 0, { timeout: 30000 });
    const count = () => page.$$eval('.check-issue', (e) => e.length);
    const filter = (text) => page.evaluate((t) => [...document.querySelectorAll('#check-filter button')]
      .find((b) => b.textContent === t).click(), text);
    const listed = await count();
    const summary = await page.$eval('#check-sum', (e) => e.textContent);
    const fresh = await page.$$eval('.check-issue .new', (e) => e.length);
    // 기록: the older run picked (its one issue), kept under a name, then the latest again
    const runs = await page.$$eval('#check-run option', (e) => e.length);
    const latest = await page.$eval('#check-run', (e) => e.value);
    await page.select('#check-run', '20260101-000000');
    await page.waitForFunction(() => document.querySelectorAll('.check-issue').length === 1, { timeout: 30000 });
    const older = await count();
    await page.click('#btn-check-keep');
    await page.waitForFunction(() => document.querySelector('#btn-check-keep').textContent === '보관 해제', { timeout: 30000 });
    const keptButton = await page.$eval('#btn-check-keep', (e) => e.textContent);
    const keptOption = await page.$eval('#check-run', (e) => e.selectedOptions[0].textContent);
    await page.click('#btn-check-unkeep-all');  // 전체삭제: every kept one removed, the run itself still listed
    await page.waitForFunction(() => document.querySelector('#btn-check-keep').textContent === '보관', { timeout: 30000 });
    const cleared = await page.$eval('#check-run', (e) => e.selectedOptions[0].textContent);
    const clearOff = await page.$eval('#btn-check-unkeep-all', (e) => e.disabled);
    await page.select('#check-run', latest);
    await page.waitForFunction(() => document.querySelectorAll('.check-issue').length === 2, { timeout: 30000 });
    await page.click('.check-issue .dismiss');
    await new Promise((r) => setTimeout(r, 500));
    const afterDismiss = await count();
    await filter('숨긴 것');
    await new Promise((r) => setTimeout(r, 300));
    const hidden = await count();
    await page.click('.check-issue .dismiss');
    await new Promise((r) => setTimeout(r, 500));
    await filter('열린 문제');
    await new Promise((r) => setTimeout(r, 300));
    const back = await count();
    // 부위 · 의상: chips counted, several picked at once
    const chipTexts = (id) => page.$$eval(`#${id} button`, (bs) => bs.map((b) => b.textContent.trim()));
    const pick = (id, text) => page.evaluate((id, t) => [...document.querySelectorAll(`#${id} button`)]
      .find((b) => b.textContent.trim().startsWith(t)).click(), id, text);
    const picks = { parts: await chipTexts('check-parts') };
    await pick('check-parts', '상의'); picks.top = await count();
    picks.outfits = await chipTexts('check-outfits');
    await pick('check-outfits', 'top003'); picks.one = await count();
    await pick('check-outfits', 'top004'); picks.two = await count();
    await pick('check-outfits', '전체'); await pick('check-parts', '전체'); picks.all = await count();
    await page.click('.check-issue .open');
    await page.waitForFunction(() => document.querySelector('#modes button[aria-pressed="true"]').dataset.mode === 'motion',
                               { timeout: 30000 });
    await new Promise((r) => setTimeout(r, 3000));
    const frame = await page.$eval('#scrub', (e) => e.value);  // where the bar stopped
    process.stdout.write(JSON.stringify({ listed, summary, fresh, afterDismiss, hidden, back, frame, picks, runs, older, keptButton, keptOption,
                                          cleared, clearOff, offered, errors }));
  } finally {
    await browser.close();
  }
})();
