// Open the studio's 모션 tab, pick motions under 선택 and export them (Lottie 내보내기); prints the bar as it was, the notice that
// says where they went (and what pressing it asked of the server), and what the page composes for each motion (to
// compare with the files the server wrote).
// EXPORT_KIND=gif presses GIF로 내보내기 instead (the default is lottie); the bar is then also read while the first GIF request
// is held (`during`: what the buttons say while a GIF is being made); EXPORT_FAIL=<motion>,<motion> answers those motions' GIF
// requests with a 400 (EXPORT_FAIL_ERROR: the server's words, by default those for a Lottie that cannot be a GIF); `gifRequests`
// are the motions a GIF was asked for. `toast` is the toast's text once the export is over.
// usage: [EXPORT_KIND=gif] node tests/viewer_export.js <viewer url> <selection json> <motion> <motion> ...
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url, selection, ...motions] = process.argv.slice(2);
  const kind = process.env.EXPORT_KIND === 'gif' ? 'gif' : 'lottie';
  const failing = (process.env.EXPORT_FAIL || '').split(',').filter(Boolean);
  // (what the server says: by default what it says of a motion over 300 frames, a refusal of that motion's own Lottie)
  const failError = process.env.EXPORT_FAIL_ERROR || 'lottie: GIF는 1~300프레임까지 만들 수 있습니다 (이 모션은 301프레임)';
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await openTab(page, 'motion');
    await page.waitForSelector('#motion-cards .card[data-motion]:not(.pending)', { timeout: 60000 });
    const bar = () => page.evaluate(() => ({
      open: !document.querySelector('#motion-edit-bar').hidden,
      gen: !document.querySelector('#btn-gen-picked').hidden,
      export: !document.querySelector('#btn-export-picked').hidden,
      text: document.querySelector('#btn-export-picked').textContent,
      disabled: document.querySelector('#btn-export-picked').disabled,
      gif: { text: document.querySelector('#btn-export-picked-gif').textContent,
             disabled: document.querySelector('#btn-export-picked-gif').disabled },
      label: document.querySelector('#btn-pick-motions').textContent,
    }));
    await page.click('#btn-pick-motions');
    const opened = await bar();
    for (const m of motions) await page.click(`#motion-cards .card[data-motion="${m}"]`);
    const picked = await bar();
    let during = null;
    const gifRequests = [];  // (the motions a GIF was asked for, in order)
    if (kind === 'gif') {  // (the first GIF request is held for the bar to be read, then let go)
      await page.setRequestInterception(true);
      page.on('request', async (req) => {
        const asked = req.url().endsWith('/api/motion-create/export-gif') ? JSON.parse(req.postData()).motion : null;
        if (asked !== null) gifRequests.push(asked);
        if (asked !== null && during === null) during = await bar();
        if (asked !== null && failing.includes(asked)) {  // (the server refusing this motion's GIF)
          await req.respond({ status: 400, contentType: 'application/json', body: JSON.stringify({ error: failError }) });
          return;
        }
        await req.continue();
      });
    }
    await page.click(kind === 'gif' ? '#btn-export-picked-gif' : '#btn-export-picked');
    await page.waitForFunction(() => rigExporting === false, { timeout: 60000 });  // (set at the click, before anything is awaited)
    const bars = () => page.$$eval('#notes .note-bar', (els) => els.length);
    const note = (await bars()) ? { text: await page.$eval('#notes .note-bar', (e) => e.textContent), bars: await bars() } : null;
    const toast = await page.$eval('#toast', (e) => e.textContent);
    // the notice pressed: the server asked to show the folder in the Finder, the bar gone
    let revealed = null;
    if (note) {
      const [answer] = await Promise.all([page.waitForResponse((r) => r.url().endsWith('/api/export/reveal')),
                                          page.click('#notes .note-bar .note-open')]);
      revealed = { status: answer.status(), bars: await bars() };
    }
    const composed = await page.evaluate(async (sel, names) => {
      const out = {};
      for (const n of names) out[n] = (await window.studioCompose(JSON.parse(sel), n)).data;
      return out;
    }, selection, motions);
    await page.click('#btn-pick-motions');
    const closed = await bar();
    process.stdout.write(JSON.stringify({ opened, picked, during, gifRequests, note, toast, revealed, composed, closed }));
  } finally {
    await browser.close();
  }
})();
