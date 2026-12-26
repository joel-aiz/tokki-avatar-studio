// Open the studio's 모션 tab for a combination, pick a motion and read what is under the player: the motion type's
// chip and the chips saying what the motion costs a player (its size, layers, frames, points, keyed paths).
// usage: node tests/viewer_motion_perf.js <viewer url> <selection json> <motion> [screenshot.png]
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url, selection, motion, shot] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1280, height: 900 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await openTab(page, 'motion');
    await page.waitForSelector(`#motion-cards .card[data-motion="${motion}"]:not(.pending)`, { timeout: 60000 });
    await page.click(`#motion-cards .card[data-motion="${motion}"]`);
    await page.waitForFunction(() => document.querySelectorAll('#motion-perf span').length > 0, { timeout: 30000 });
    const chips = await page.$$eval('#motion-perf span', (els) => els.map((e) => ({ text: e.textContent, level: e.className })));
    const type = await page.$eval('#motion-type', (e) => (e.hidden ? null : e.querySelector('button')?.dataset.type));
    if (shot) await page.screenshot({ path: shot });
    process.stdout.write(JSON.stringify({ chips, type }));
  } finally {
    await browser.close();
  }
})();
