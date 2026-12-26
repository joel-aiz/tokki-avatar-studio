// Open the studio's 모션 tab for a combination with a special item, read its motion type,
// pick another one and read it again (it is saved by the server).
// usage: node tests/viewer_motion_type.js <viewer url> <selection json> <type to pick>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url, selection, pick] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await openTab(page, 'motion');
    await page.waitForFunction(() => !document.getElementById('motion-type').hidden, { timeout: 60000 });
    const pressed = () => page.$eval('#motion-type button[aria-pressed="true"]', (e) => e.dataset.type);
    const before = await pressed();
    const note = await page.$eval('#motion-type', (e) => e.title);
    const badge = await page.evaluate(() => [...document.querySelectorAll('#motion-cards .card')]
      .some((c) => c.textContent.includes('버전')));
    await page.click(`#motion-type button[data-type="${pick}"]`);
    await page.waitForFunction(() => (window.studioMotionTypeSaved || 0) > 0, { timeout: 30000 });
    const after = await pressed();
    process.stdout.write(JSON.stringify({ before, after, note, badge }));
  } finally {
    await browser.close();
  }
})();
