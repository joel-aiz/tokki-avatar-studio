// The studio's 점검 of a tab's own: a script in the 액팅 tab, and the issues listed. (The 모션 tab's 점검 went: the
// motions are checked in the 점검 tab.)
// usage: node tests/viewer_checks.js <viewer url> <selection json> <script text>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url, selection, text] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await openTab(page, 'acting');
    await page.$eval('#acting-script', (e, t) => { e.value = t; }, text);
    await page.click('#btn-acting-check');
    await page.waitForFunction(() => window.studioActingCheck, { timeout: 600000 });
    const actingResult = await page.evaluate(() => ({
      duration: window.studioActingCheck.duration, issues: window.studioActingCheck.issues.length,
      head: document.querySelector('#acting-check .head').textContent,
    }));
    process.stdout.write(JSON.stringify({ acting: actingResult }));
  } finally {
    await browser.close();
  }
})();
