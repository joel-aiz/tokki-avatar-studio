// Open the studio's 모션 tab, turn on 이어 보기, pick motions in order and read what the preview plays.
// usage: node tests/viewer_sequence.js <viewer url> <selection json> <motion> <motion> ...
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
    // 2x from the settings under the player (its gear opens them, and closes them again)
    await page.click('#btn-player-more');
    await page.click('#speed-options [data-speed="2"]');
    const speed = await page.$eval('#speed', (e) => e.value);
    await page.click('#btn-player-more');
    const settingsClosed = await page.$eval('#player-more', (e) => e.hidden);
    await page.click('#btn-sequence');
    for (const m of motions) await page.click(`#motion-cards .card[data-motion="${m}"]`);
    // each pick restarts the preview: wait for the whole sequence and back to its first (반복 is on)
    await page.waitForFunction((want) => (window.studioSequencePlayed || []).join(',').endsWith(want),
                               { timeout: 60000 }, [...motions, motions[0]].join(','));
    const played = await page.evaluate(() => window.studioSequencePlayed);
    const badges = await page.$$eval('#motion-cards .card', (cards) => cards
      .filter((c) => c.querySelector('.seq-no')).map((c) => [c.dataset.motion, c.querySelector('.seq-no').textContent]));
    const text = await page.$eval('#sequence-text', (e) => e.textContent);
    process.stdout.write(JSON.stringify({ played, badges, text, speed, settingsClosed }));
  } finally {
    await browser.close();
  }
})();
