// Open the studio's 모션 tab for a combination with a special item, read its motion type,
// pick another one and read it again (it is saved by the server).
// usage: node tests/viewer_motion_type.js <viewer url> <selection json> <type to pick>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection, pick] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="motion"]');
    await page.waitForFunction(() => !document.getElementById('motion-type-row').hidden, { timeout: 60000 });
    const before = await page.$eval('#motion-type', (e) => e.value);
    const note = await page.$eval('#motion-type-note', (e) => e.textContent);
    const badge = await page.evaluate(() => [...document.querySelectorAll('#motion-cards .card')]
      .some((c) => c.textContent.includes('버전')));
    await page.$eval('#motion-type', (e, v) => { e.value = v; e.dispatchEvent(new Event('change')); }, pick);
    await page.waitForFunction(() => (window.studioMotionTypeSaved || 0) > 0, { timeout: 30000 });
    const after = await page.$eval('#motion-type', (e) => e.value);
    process.stdout.write(JSON.stringify({ before, after, note, badge }));
  } finally {
    await browser.close();
  }
})();
