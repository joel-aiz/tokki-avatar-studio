// Open the studio's editor on a combination and wait until its preview plays the motion of the
// items that move on their own (rigged first if the store does not have them yet).
// usage: node tests/viewer_part_motion.js <viewer url with #s=...> <slot/item> ...
// prints {"moving": ["slot/item/layerKey", ...]}
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, ...want] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.waitForFunction(
      (keys) => keys.every((k) => (window.studioMovingParts || []).some((p) => p.startsWith(k + '/'))),
      { timeout: 150000, polling: 250 }, want);
    const moving = await page.evaluate(() => window.studioMovingParts);
    process.stdout.write(JSON.stringify({ moving }));
  } finally {
    await browser.close();
  }
})();
