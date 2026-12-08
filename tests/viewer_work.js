// The header's 작업 ▾ (catalog/studio/work.js): the menu opens with 작업 내보내기, 작업 가져오기 and the newest exports;
// 작업 내보내기 writes a zip that the list then shows; a work zip picked opens 작업 가져오기 with what it would bring in
// (a group a box, the counts, a difference to tick, the catalog's warning), and 가져오기 takes the new pieces, the copies
// and the difference ticked, then the sets are read again.
// usage: node tests/viewer_work.js <viewer url> <a work zip to pick>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, zip] = process.argv.slice(2);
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
    const list = () => page.evaluate(() => ({
      open: !document.getElementById('work-list').hidden,
      items: [...document.querySelectorAll('#work-list > button')].map((b) => b.textContent),
      recent: [...document.querySelectorAll('#work-recent > *')].map((e) => e.textContent) }));
    await page.click('#btn-work-menu');
    await page.waitForFunction(() => !document.querySelector('#work-recent').textContent.includes('읽는 중'));
    const first = await list();
    await page.click('#btn-export-work');
    await page.waitForFunction(() => document.getElementById('toast').textContent.startsWith('작업을 내보냈습니다'));
    const afterExport = await list();  // (shut by the export)
    await page.click('#btn-work-menu');
    await page.waitForFunction(() => document.querySelector('#work-recent .work-recent-item'));
    const second = await list();
    await page.mouse.click(5, 300);  // (a click elsewhere shuts it)
    const shut = await list();

    const input = await page.$('#work-import-file');
    await input.uploadFile(zip);
    await page.waitForFunction(() => !document.getElementById('work-import').hidden, { timeout: 20000 });
    const dialog = await page.evaluate(() => ({
      meta: document.getElementById('work-import-meta').textContent,
      warn: document.querySelector('#work-import-body .work-import-warn')?.textContent || '',
      groups: [...document.querySelectorAll('#work-import-body fieldset')].map((f) => ({
        group: f.dataset.group, title: f.querySelector('legend').textContent, counts: f.querySelector('.note').textContent,
        takes: [...f.querySelectorAll('input[data-key]')].map((t) => t.dataset.key) })),
      ok: [document.getElementById('work-import-ok').textContent, document.getElementById('work-import-ok').disabled] }));
    await page.click('#work-import-body input[data-key="type/spitem001"]');
    await page.click('#work-import-ok');
    await page.waitForFunction(() => document.getElementById('work-import').hidden, { timeout: 20000 });
    await page.waitForFunction(() => document.getElementById('toast').textContent.startsWith('가져왔습니다'));
    const sets = await page.evaluate(async () => (await (await fetch('api/sets')).json()).sets.map((s) => [s.id, s.name]));
    const types = await page.evaluate(async () => (await (await fetch('api/motion-types')).json()).assigned);
    process.stdout.write(JSON.stringify({ first, afterExport, second, shut, dialog, toasts, sets, types, errors }));
  } finally {
    await browser.close();
  }
})();
