// The 점검 tab's groups for each parts system, and an outline problem's card (its pose, the poses with it).
// usage: node tests/viewer_check_outline.js <viewer url>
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
    await page.goto(url, { waitUntil: 'networkidle0' });
    await openTab(page, 'check');
    await page.waitForFunction(() => document.querySelectorAll('.check-issue').length > 0, { timeout: 30000 });
    const shown = await page.evaluate(() => {
      const rows = {};
      document.querySelectorAll('.check-parts').forEach((r) => {
        rows[r.dataset.parts] = [...r.querySelectorAll('.check-group')].map((b) => b.value);
      });
      const card = [...document.querySelectorAll('.check-issue')].find((c) => c.dataset.id.startsWith('outline'));
      const where = card.querySelectorAll('.where');
      return { rows, cards: document.querySelectorAll('.check-issue').length,
               summary: document.querySelector('#check-sum').textContent,
               tags: card.querySelector('.tags').textContent, where: where[0]?.textContent,
               also: where[1]?.textContent || '', open: !!card.querySelector('.open') };
    });
    // 확인된 그림: its card's button keeps the picture; 모두 기준으로 저장 shows with its group picked
    const base = await page.evaluate(async () => {
      const mine = () => [...document.querySelectorAll('.check-issue')].filter((c) => c.dataset.id.startsWith('same'));
      [...document.querySelectorAll('#check-sum button')].find((b) => b.textContent.includes('확인된 그림')).click();
      const out = { dismiss: !!mine()[0].querySelector('.dismiss'), all: !document.querySelector('#btn-check-base-all').hidden };
      mine()[0].querySelector('.keep-base').click();
      for (let k = 0; k < 100 && mine().length; k++) await new Promise((r) => setTimeout(r, 100));
      return { ...out, left: mine().length };
    });
    process.stdout.write(JSON.stringify({ ...shown, base, errors }));
  } finally {
    await browser.close();
  }
})();
