// 엔진 불러오기 in the 액팅 tab: with no acting model, the box offers the files found; one picked is loaded, and the
// model line then names it. usage: node tests/viewer_engine_load.js <viewer url>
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
    await openTab(page, 'acting');
    await page.waitForFunction(() => !document.querySelector('#acting-engine').hidden, { timeout: 30000 });
    const before = await page.$eval('#acting-engine', (e) => e.textContent);
    await page.click('#acting-engine .engine-open');
    const offered = await page.$$eval('#acting-engine-models option', (o) => o.map((x) => x.textContent.split(' · ')[0]));
    const adapters = await page.$$eval('#acting-engine-adapters option', (o) => o.map((x) => x.textContent.split(' · ')[0]));
    const path = await page.$eval('#acting-engine-models option', (o) => o.value);
    await page.type('#acting-engine input[name="model"]', path);
    await page.click('#acting-engine button[type="submit"]');
    await page.waitForFunction(() => document.querySelector('#acting-model').textContent.includes('base-model.gguf'),
                               { timeout: 30000 });
    const line = await page.$eval('#acting-model', (e) => e.textContent);
    const after = await page.$eval('#acting-engine', (e) => e.textContent);
    process.stdout.write(JSON.stringify({ before, offered, adapters, line, after, errors }));
  } finally {
    await browser.close();
  }
})();
