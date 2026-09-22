// Open the studio with some sets left in the browser (localStorage) and print the sets it shows.
// usage: node tests/viewer_sets.js <viewer url> <sets in localStorage, json>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, local] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(url.replace(/viewer\.html$/, 'favicon.ico'));  // same origin, to seed its storage
    await page.evaluate((v) => localStorage.setItem('avatar-studio:sets', v), local);
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.waitForFunction(() => !!window.studioSetsReady, { timeout: 30000 });  // a promise itself would be awaited
    await page.evaluate(() => window.studioSetsReady);
    await page.click('#modes button[data-mode="saved"]');
    const out = await page.evaluate(() => ({
      count: document.getElementById('saved-count').textContent,
      names: [...document.querySelectorAll('#saved-cards .card .name')].map((e) => e.textContent),
      note: document.getElementById('saved-note').textContent,
      local: localStorage.getItem('avatar-studio:sets'),
      backup: localStorage.getItem('avatar-studio:sets:moved') }));
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
