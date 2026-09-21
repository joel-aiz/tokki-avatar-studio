// Compose a motion in the studio viewer (catalog/viewer.html) and print the Lottie JSON.
// usage: node tests/viewer_compose.js <viewer url> <selection json> <motion>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection, motion] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.waitForFunction(() => typeof window.studioCompose === 'function');
    const out = await page.evaluate(async (sel, name) => {
      const r = await window.studioCompose(JSON.parse(sel), name);
      return JSON.stringify({ data: r.data, missing: r.missing });
    }, selection, motion);
    process.stdout.write(out);
  } finally {
    await browser.close();
  }
})();
