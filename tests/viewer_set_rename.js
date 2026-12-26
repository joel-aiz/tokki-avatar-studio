// The 세트 tab's 이름 변경 asked in the page (askText), as the app's window has no prompt(): a cancel and a blank answer
// keep the name, an answer is trimmed and saved. Prints what was asked and the names after each answer.
// usage: node tests/viewer_set_rename.js <viewer url> <the set's name>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url, name] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    // (Electron's window has no prompt(): here it fails as there)
    await page.evaluateOnNewDocument(() => { window.prompt = () => { throw new Error('prompt() is not supported'); }; });
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.waitForFunction(() => !!window.studioSetsReady, { timeout: 30000 });
    await page.evaluate(() => window.studioSetsReady);
    await openTab(page, 'saved');
    const names = () => page.$$eval('#saved-cards .card .name', (es) => es.map((e) => e.textContent));
    const rename = async (of) => {
      await page.evaluate((n) => {
        const card = [...document.querySelectorAll('#saved-cards .card')].find((c) => c.querySelector('.name').textContent === n);
        [...card.querySelectorAll('.actions button')].find((b) => b.textContent === '이름 변경').click();
      }, of);
      await page.waitForFunction(() => !document.getElementById('ask').hidden, { timeout: 5000 });
    };
    const out = {};
    await rename(name);
    out.asked = await page.evaluate(() => ({ title: document.getElementById('ask-title').textContent,
      value: document.getElementById('ask-input').value, maxLength: document.getElementById('ask-input').maxLength }));
    await page.click('#ask-cancel');
    out.cancelled = await names();
    await rename(name);
    await page.$eval('#ask-input', (e) => { e.value = '   '; });
    await page.click('#ask-ok');
    out.blank = await names();
    await rename(name);
    await page.$eval('#ask-input', (e) => { e.value = '  새 이름  '; });
    await page.click('#ask-ok');
    await page.waitForFunction(() => [...document.querySelectorAll('#saved-cards .card .name')]
      .some((e) => e.textContent === '새 이름'), { timeout: 5000 });
    await page.waitForNetworkIdle({ idleTime: 300, timeout: 10000 });  // (the PUT that keeps it)
    out.renamed = await names();
    out.hidden = await page.$eval('#ask', (e) => e.hidden);
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
