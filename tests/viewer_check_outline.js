// The 점검 tab's groups for each parts system, and an outline problem's card (its pose, the poses with it).
// usage: node tests/viewer_check_outline.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const errors = [];
  try {
    const page = await browser.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="check"]');
    await page.waitForFunction(() => document.querySelectorAll('.check-issue').length > 0, { timeout: 30000 });
    const shown = await page.evaluate(() => {
      const rows = {};
      document.querySelectorAll('.check-parts').forEach((r) => {
        rows[r.dataset.parts] = [...r.querySelectorAll('.check-group')].map((b) => b.value);
      });
      const card = document.querySelector('.check-issue');
      const where = card.querySelectorAll('.where');
      return { rows, cards: document.querySelectorAll('.check-issue').length,
               summary: document.querySelector('#check-sum').textContent,
               tags: card.querySelector('.tags').textContent, where: where[0]?.textContent,
               also: where[1]?.textContent || '', open: !!card.querySelector('.open') };
    });
    process.stdout.write(JSON.stringify({ ...shown, errors }));
  } finally {
    await browser.close();
  }
})();
