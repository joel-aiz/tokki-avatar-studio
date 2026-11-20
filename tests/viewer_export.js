// Open the studio's 모션 tab, pick motions under 선택 and export them (Lottie 내보내기); prints the bar as it was, the notice that
// says where they went (and what pressing it asked of the server), and what the page composes for each motion (to
// compare with the files the server wrote).
// usage: node tests/viewer_export.js <viewer url> <selection json> <motion> <motion> ...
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
    const bar = () => page.evaluate(() => ({
      open: !document.querySelector('#motion-edit-bar').hidden,
      gen: !document.querySelector('#btn-gen-picked').hidden,
      export: !document.querySelector('#btn-export-picked').hidden,
      text: document.querySelector('#btn-export-picked').textContent,
      disabled: document.querySelector('#btn-export-picked').disabled,
      label: document.querySelector('#btn-pick-motions').textContent,
    }));
    await page.click('#btn-pick-motions');
    const opened = await bar();
    for (const m of motions) await page.click(`#motion-cards .card[data-motion="${m}"]`);
    const picked = await bar();
    await page.click('#btn-export-picked');
    await page.waitForSelector('#notes .note-bar', { timeout: 60000 });
    const bars = () => page.$$eval('#notes .note-bar', (els) => els.length);
    const note = { text: await page.$eval('#notes .note-bar', (e) => e.textContent), bars: await bars() };
    // the notice pressed: the server asked to show the folder in the Finder, the bar gone
    const [answer] = await Promise.all([page.waitForResponse((r) => r.url().endsWith('/api/export/reveal')),
                                        page.click('#notes .note-bar .note-open')]);
    const revealed = { status: answer.status(), bars: await bars() };
    const composed = await page.evaluate(async (sel, names) => {
      const out = {};
      for (const n of names) out[n] = (await window.studioCompose(JSON.parse(sel), n)).data;
      return out;
    }, selection, motions);
    await page.click('#btn-pick-motions');
    const closed = await bar();
    process.stdout.write(JSON.stringify({ opened, picked, note, revealed, composed, closed }));
  } finally {
    await browser.close();
  }
})();
