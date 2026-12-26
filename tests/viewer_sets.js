// Open the studio with some sets left in the browser (localStorage) and print the sets it shows.
// usage: node tests/viewer_sets.js <viewer url> <sets in localStorage, json>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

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
    await openTab(page, 'saved');
    const out = await page.evaluate(() => ({
      count: document.getElementById('saved-count').textContent,
      names: [...document.querySelectorAll('#saved-cards .card .name')].map((e) => e.textContent),
      cards: [...document.querySelectorAll('#saved-cards .card')].map((c) => ({  // 없는 아이템 on each card, if any
        name: c.querySelector('.name').textContent,
        missing: c.querySelector('.missing') ? c.querySelector('.missing').textContent : null,
        missingTitle: c.querySelector('.missing') ? c.querySelector('.missing').title : null })),
      note: document.getElementById('saved-note').textContent,
      local: localStorage.getItem('avatar-studio:sets'),
      backup: localStorage.getItem('avatar-studio:sets:moved'),
      tabs: [...document.querySelectorAll('#modes button')].map((b) => b.dataset.mode) }));
    // 랜덤으로 만들기: random avatars in the same tab; 저장 on one saves it as a set
    await page.click('#sets-view button[data-view="random"]');
    out.random = await page.evaluate(() => ({
      cards: document.querySelectorAll('#random-cards .card').length,
      savedShown: !document.getElementById('sets-saved').hidden,
      keep: document.querySelectorAll('#keep-chips button').length }));
    await page.click('#random-cards .card .actions button');
    await page.$eval('#save-name', (e) => { e.value = '랜덤 세트'; });
    await page.click('#save-form button[type="submit"]');
    await page.waitForFunction(() => document.getElementById('saved-count').textContent === '(3)', { timeout: 10000 });
    await page.click('#sets-view button[data-view="saved"]');
    out.after = await page.evaluate(() => ({
      names: [...document.querySelectorAll('#saved-cards .card .name')].map((e) => e.textContent),
      randomFrames: [...document.querySelectorAll('#random-cards .frame')].filter((f) => f.childElementCount).length }));
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
