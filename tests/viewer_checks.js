// The studio's 점검: check a combination's motions in the 모션 tab, then a script in the 액팅 tab, and read the
// issues listed and the badges shown.
// usage: node tests/viewer_checks.js <viewer url> <selection json> <script text>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection, text] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="motion"]');
    await page.waitForFunction(() => document.querySelectorAll('#motion-cards .card').length > 0, { timeout: 60000 });
    await page.click('#btn-check-motions');
    await page.waitForFunction(() => window.studioMotionCheck, { timeout: 600000 });
    const motions = await page.evaluate(() => ({
      result: { checked: window.studioMotionCheck.checked, issues: window.studioMotionCheck.issues.length },
      listed: document.querySelectorAll('#motion-check li').length,
      head: document.querySelector('#motion-check .head').textContent,
      badges: [...document.querySelectorAll('#motion-cards .card .check')].map((b) => [b.closest('.card').dataset.motion, b.textContent]),
    }));
    await page.click('#modes button[data-mode="acting"]');
    await page.$eval('#acting-script', (e, t) => { e.value = t; }, text);
    await page.click('#btn-acting-check');
    await page.waitForFunction(() => window.studioActingCheck, { timeout: 600000 });
    const actingResult = await page.evaluate(() => ({
      duration: window.studioActingCheck.duration, issues: window.studioActingCheck.issues.length,
      head: document.querySelector('#acting-check .head').textContent,
    }));
    process.stdout.write(JSON.stringify({ motions, acting: actingResult }));
  } finally {
    await browser.close();
  }
})();
