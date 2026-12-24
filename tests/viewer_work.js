// The header's 작업 ▾ (catalog/studio/work.js): the menu opens with 작업 내보내기, 작업 가져오기 and the newest exports;
// 작업 내보내기 asks what goes in (each motion, the groups; 모두 끄기 shuts the button) and writes a zip of what was ticked,
// that the list then shows; a work zip picked opens 작업 가져오기 with what it would bring in (a group a box, the counts, a
// difference to tick, the catalog's warning, a motion a row: a new one ticked, one of a taken name to copy, replace or
// leave), and 가져오기 (asked first when a motion replaces mine) takes the new pieces, the copies, the replacement and the
// difference ticked, then the sets are read again.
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
    await page.waitForFunction(() => !document.getElementById('work-export').hidden);
    const exportDialog = await page.evaluate(() => ({
      motions: [...document.querySelectorAll('#work-export-body input[data-motion]')].map((t) => [t.dataset.motion, t.checked,
        t.closest('label').textContent]),
      groups: [...document.querySelectorAll('#work-export-body input[data-group]')].map((t) => [t.dataset.group, t.checked,
        t.closest('label').textContent]),
      ok: document.getElementById('work-export-ok').disabled }));
    await page.click('#work-export-none');
    const exportNoneOk = await page.evaluate(() => document.getElementById('work-export-ok').disabled);
    await page.click('#work-export-body input[data-motion="u_hungry"]');
    await page.click('#work-export-ok');
    await page.waitForFunction(() => document.getElementById('toast').textContent.startsWith('작업을 내보냈습니다'));
    const exportShut = await page.evaluate(() => document.getElementById('work-export').hidden);
    const afterExport = await list();  // (shut by the export)
    await page.click('#btn-work-menu');
    await page.waitForFunction(() => document.querySelector('#work-recent .work-recent-item'));
    const second = await list();
    await page.mouse.click(5, 300);  // (a click elsewhere shuts it)
    const shut = await list();

    // (the 파츠 v2 motions' page open: what comes in shows in it with no reload)
    await page.evaluate(() => { document.getElementById('motionv2-frame').src = 'rig_test/index.html?view=motions'; });
    const v2Page = await (await page.$('#motionv2-frame')).contentFrame();
    await v2Page.waitForFunction(() => document.getElementById('btnTrash')?.textContent === '휴지통 0', { timeout: 30000 });
    const made = () => v2Page.evaluate(() => [...document.querySelectorAll('[data-m^="m2_"] b')].map((b) => b.textContent));
    const v2 = [await made()];
    const input = await page.$('#work-import-file');
    await input.uploadFile(zip);
    await page.waitForFunction(() => !document.getElementById('work-import').hidden, { timeout: 20000 });
    const dialog = await page.evaluate(() => ({
      meta: document.getElementById('work-import-meta').textContent,
      warn: document.querySelector('#work-import-body .work-import-warn')?.textContent || '',
      groups: [...document.querySelectorAll('#work-import-body fieldset')].map((f) => ({
        group: f.dataset.group, title: f.querySelector('legend').textContent, counts: f.querySelector('.note').textContent,
        takes: [...f.querySelectorAll('input[data-key]')].map((t) => t.dataset.key) })),
      motionTakes: [...document.querySelectorAll('#work-import-body input[data-motion-take]')].map((t) => [t.dataset.motionTake, t.checked]),
      motionPicks: [...document.querySelectorAll('#work-import-body select[data-motion-pick]')].map((s) => [s.dataset.motionPick,
        s.value, [...s.options].map((o) => o.value)]),
      ok: [document.getElementById('work-import-ok').textContent, document.getElementById('work-import-ok').disabled] }));
    await page.click('#work-import-body input[data-key="type/spitem001"]');
    await page.click('#work-import-body input[data-motion-take="motion/u_nod"]');
    await page.select('#work-import-body select[data-motion-pick="motion/u_hungry"]', 'replace');
    await page.click('#work-import-ok');
    await page.waitForFunction(() => !document.getElementById('ask-yes').hidden);
    const asked = await page.evaluate(() => document.getElementById('ask-yes-text').textContent);
    await page.click('#ask-yes-ok');
    await page.waitForFunction(() => document.getElementById('work-import').hidden, { timeout: 20000 });
    await page.waitForFunction(() => document.getElementById('toast').textContent.startsWith('가져왔습니다'));
    await v2Page.waitForFunction(() => document.querySelector('[data-m^="m2_"]'), { timeout: 20000 });
    v2.push(await made());
    const sets = await page.evaluate(async () => (await (await fetch('api/sets')).json()).sets.map((s) => [s.id, s.name]));
    const types = await page.evaluate(async () => (await (await fetch('api/motion-types')).json()).assigned);
    process.stdout.write(JSON.stringify({ first, exportDialog, exportNoneOk, exportShut, afterExport, second, shut, dialog,
                                          asked, toasts, v2, sets, types, errors }));
  } finally {
    await browser.close();
  }
})();
