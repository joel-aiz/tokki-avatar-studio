// The studio's 점검 tab on a run made beforehand: its issues listed, one dismissed and shown again, one opened.
// usage: node tests/viewer_check_tab.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const errors = [];
  try {
    const page = await browser.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('dialog', (d) => d.accept('테스트용'));  // 숨기기 asks why
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="check"]');
    await page.waitForFunction(() => document.querySelectorAll('.check-issue').length > 0, { timeout: 30000 });
    const count = () => page.$$eval('.check-issue', (e) => e.length);
    const filter = (text) => page.evaluate((t) => [...document.querySelectorAll('#check-filter button')]
      .find((b) => b.textContent === t).click(), text);
    const listed = await count();
    const summary = await page.$eval('#check-sum', (e) => e.textContent);
    const fresh = await page.$$eval('.check-issue .new', (e) => e.length);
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
    await page.click('.check-issue .open');
    await page.waitForFunction(() => document.querySelector('#modes button[aria-pressed="true"]').dataset.mode === 'motion',
                               { timeout: 30000 });
    await new Promise((r) => setTimeout(r, 3000));
    const frame = await page.$eval('#scrub', (e) => e.value);  // where the bar stopped
    process.stdout.write(JSON.stringify({ listed, summary, fresh, afterDismiss, hidden, back, frame, errors }));
  } finally {
    await browser.close();
  }
})();
