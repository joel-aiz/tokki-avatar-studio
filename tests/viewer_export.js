// Open the studio's 모션 tab, pick motions under 내보내기 and export them; prints the bar as it was and what the
// page composes for each motion (to compare with the files the server wrote).
// usage: node tests/viewer_export.js <viewer url> <selection json> <motion> <motion> ...
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection, ...motions] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="motion"]');
    await page.waitForSelector('#motion-cards .card[data-motion]:not(.pending)', { timeout: 60000 });
    const bar = () => page.evaluate(() => ({
      open: !document.querySelector('#motion-edit-bar').hidden,
      gen: !document.querySelector('#btn-gen-picked').hidden,
      export: !document.querySelector('#btn-export-picked').hidden,
      text: document.querySelector('#btn-export-picked').textContent,
      disabled: document.querySelector('#btn-export-picked').disabled,
      label: document.querySelector('#btn-export-motions').textContent,
    }));
    await page.click('#btn-export-motions');
    const opened = await bar();
    for (const m of motions) await page.click(`#motion-cards .card[data-motion="${m}"]`);
    const picked = await bar();
    await page.click('#btn-export-picked');
    await page.waitForFunction(() => document.querySelector('#toast').textContent.includes('저장했습니다'),
                               { timeout: 60000 });
    const toast = await page.$eval('#toast', (e) => e.textContent);
    const composed = await page.evaluate(async (sel, names) => {
      const out = {};
      for (const n of names) out[n] = (await window.studioCompose(JSON.parse(sel), n)).data;
      return out;
    }, selection, motions);
    await page.click('#btn-export-motions');
    const closed = await bar();
    process.stdout.write(JSON.stringify({ opened, picked, toast, composed, closed }));
  } finally {
    await browser.close();
  }
})();
