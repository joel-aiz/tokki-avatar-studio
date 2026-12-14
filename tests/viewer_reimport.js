// The header's 작업 ▾ → Lottie 다시 가져오기 (catalog/studio/work.js): an edited Lottie picked opens #reimport with what
// was read and what was left; 등록 keeps it as a new motion; a Lottie that changed nothing cannot be kept; one whose
// marker names a motion of mine offers to replace it, asking first (and saying when mine changed since).
// usage: node tests/viewer_reimport.js <viewer url> <edited Lottie> <unchanged Lottie> <Lottie of a motion of mine>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, edited, unchanged, ofMine] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    const errors = [], toasts = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    await page.exposeFunction('sawToast', (t) => toasts.push(t));
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    await page.evaluate(() => new MutationObserver(() => {
      const t = document.getElementById('toast').textContent;
      if (t) window.sawToast(t);
    }).observe(document.getElementById('toast'), { childList: true, characterData: true, subtree: true }));
    const dialog = () => page.evaluate(() => ({
      meta: document.getElementById('reimport-meta').textContent,
      read: document.querySelector('#reimport-body .reimport-read').textContent,
      unchanged: !!document.querySelector('#reimport-body .reimport-unchanged'),
      lists: Object.fromEntries([...document.querySelectorAll('#reimport-body .reimport-list')].map((b) =>
        [b.dataset.list, [...b.querySelectorAll('li')].map((li) => li.textContent)])),
      as: document.getElementById('reimport-as').value,
      replaceOff: document.querySelector('#reimport-as option[value="replace"]').disabled,
      targets: [...document.querySelectorAll('#reimport-target option')].map((o) => [o.value, o.textContent]),
      targetShown: !document.getElementById('reimport-target').hidden,
      ok: [document.getElementById('reimport-ok').textContent, document.getElementById('reimport-ok').disabled] }));
    const pick = async (file) => {
      await page.click('#btn-work-menu');
      const items = await page.evaluate(() => [...document.querySelectorAll('#work-list > button')].map((b) => b.textContent));
      const input = await page.$('#reimport-file');
      await input.uploadFile(file);
      await page.waitForFunction(() => !document.getElementById('reimport').hidden, { timeout: 20000 });
      return items;
    };

    const items = await pick(edited);
    const first = await dialog();
    await page.click('#reimport-ok');
    await page.waitForFunction(() => document.getElementById('reimport').hidden, { timeout: 20000 });
    await page.waitForFunction(() => document.getElementById('toast').textContent.startsWith('가져왔습니다'));

    await pick(unchanged);
    const still = await dialog();
    await page.click('#reimport-cancel');

    await pick(ofMine);
    const mine = await dialog();
    await page.click('#reimport-ok');
    await page.waitForFunction(() => !document.getElementById('ask-yes').hidden);
    const asked = await page.evaluate(() => document.getElementById('ask-yes-text').textContent);
    await page.click('#ask-yes-ok');
    await page.waitForFunction(() => document.getElementById('reimport').hidden, { timeout: 20000 });
    await page.waitForFunction(() => document.getElementById('toast').textContent.includes('휴지통'));
    process.stdout.write(JSON.stringify({ items, first, still, mine, asked, toasts, errors }));
  } finally {
    await browser.close();
  }
})();
