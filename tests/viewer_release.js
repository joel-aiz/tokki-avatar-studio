// Open the studio's 릴리즈 tab, take every motion out of the pick (they come picked), pick the motions given and press 「릴리즈」
// (Lottie, or the format RELEASE_FORMAT says); prints the bar before and after the press, the note
// that says why a release did not start, what the page asked of the server, the notice that says where the release went and
// the toast of a release that did not go. A confirmation the page asks (confirm()) is accepted, unless RELEASE_CONFIRM=cancel.
//   listed       the motions the tab's cards are of, in order (the ones tagged 릴리즈); pickedAtFirst: those that came picked
//   bar          the ids of the buttons shown in the release bar, in order
//   opened       the bar {release: {text, disabled, title}, count, all: {checked, indeterminate}} once nothing is picked;
//                picked: once the motions are picked
//   unpicked     what pressing 「Lottie 릴리즈」 with nothing picked did: {requests: how many api/lottie-release* requests, note: hidden}
//   trail        what the release button said while it went: [{text, disabled}] each time it changed, from the press on
//   after        the release button's {text, disabled, title} when the press was over; afterBar: the bar then
//   note         #release-note once the (last) press was over: {hidden, text}
//   requests     the api/lottie-release* requests it made, in order: {method, path, body}
//   confirms     the texts the page asked to be confirmed
//   notice       the notices (noteSaved bars) at the bottom right: [{text, path}]
//   toast        the toast's text; toastOn: whether it was still showing (not yet faded, 1.8 s) when the press was over;
//                polls: how many times a job's progress was asked for
//   consoleErrors  what the page wrote with console.error
//   revealed     {status, bars}: the notice pressed, the server asked to show the folder in the Finder (null: no notice)
// RELEASE_FAKE_POLLS=<n>   answers the first n progress requests with a made-up running job ("생성 3/10", then "조립 2/10",
//                          then "조립 3/10"...: done/total start again in each part) and, while the first is held, presses the
//                          button once more (`extraPress`: what that made it ask of the server); the later ones are the server's
// RELEASE_FAIL=<status>    answers the POST that makes the job with that status and RELEASE_FAIL_ERROR as its error
// RELEASE_FAKE_FAILED=<json list>   no job is made on the server: the job is made up, done at its first progress request, with
//                          that list as its release's `failed` (what an item that could not be made looks like) and a folder that is not
//                          there (the notice is not pressed: `revealed` is null)
// RELEASE_CHECK_FAIL=<status|abort>   answers the check (POST api/lottie-release/check) with that status and RELEASE_FAIL_ERROR as its
//                          error, or with no answer at all (abort: a network error)
// RELEASE_POLL_FAIL=<status>   the job is made up (as with RELEASE_FAKE_FAILED) and its progress request answered with that status
//                          and RELEASE_FAIL_ERROR as its error: the job may still run on the server, the page cannot tell
// RELEASE_FORMAT=data      the 데이터 chip pressed before the motions are picked (the release asks POST api/export/data)
// RELEASE_BREAK=render|manifest   after a release is saved the page's renderReleaseCards / refreshManifest fails (both are async, as
//                          they are in the page); needs RELEASE_FAKE_FAILED=[] for a release that is made up, saved at its first
//                          progress request
// RELEASE_LATER=<ms>       after the press is read, waits that long and reads the toast and the note again (`later`: {toastOn, note})
// RELEASE_UNPICK=<motion>,<motion>   after the first press is read (`afterFirst`: {note, requests}), those motions are taken out of
//                          the pick and the button is pressed again (the note is read again at the end: it goes at a press)
// RELEASE_CLOSE=1          the note's ✕ is pressed after it is read (`noteClosed`: {hidden})
// usage: node tests/viewer_release.js <viewer url> <selection json> <motion> <motion> ...
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

(async () => {
  const [url, selection, ...motions] = process.argv.slice(2);
  const cancel = process.env.RELEASE_CONFIRM === 'cancel';
  let fakeLeft = Number(process.env.RELEASE_FAKE_POLLS || 0);
  const failStatus = Number(process.env.RELEASE_FAIL || 0);
  const failError = process.env.RELEASE_FAIL_ERROR || '이미 Lottie 릴리즈를 만들고 있습니다. 끝난 뒤에 다시 해 주세요.';
  const fakeFailed = process.env.RELEASE_FAKE_FAILED ? JSON.parse(process.env.RELEASE_FAKE_FAILED) : null;
  const checkFail = process.env.RELEASE_CHECK_FAIL || '';
  const pollFail = Number(process.env.RELEASE_POLL_FAIL || 0);
  const later = Number(process.env.RELEASE_LATER || 0);
  const breakIt = process.env.RELEASE_BREAK || '';
  const unpick = (process.env.RELEASE_UNPICK || '').split(',').filter(Boolean);
  const fakeSaid = ['생성 3/10', '조립 2/10', '조립 3/10'];
  const format = process.env.RELEASE_FORMAT || 'lottie';
  const startPath = format === 'data' ? '/api/export/data' : '/api/lottie-release';
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    const requests = [], confirms = [], consoleErrors = [];
    page.on('console', (msg) => { if (msg.type() === 'error') consoleErrors.push(msg.text()); });
    let polls = 0, fakeServed = 0, extraPress = null;
    page.on('dialog', async (dialog) => {
      confirms.push(dialog.message());
      if (cancel) await dialog.dismiss(); else await dialog.accept();
    });
    const buttons = () => page.evaluate(() => {
      // (null for a button the page has not got: the test says what is missing, not this script)
      const of = (id) => { const b = document.querySelector('#' + id); return b && { text: b.textContent, disabled: b.disabled, title: b.title }; };
      const all = document.querySelector('#release-all');
      return { release: of('btn-release-picked'), count: document.querySelector('#release-count')?.textContent ?? null,
               all: all && { checked: all.checked, indeterminate: all.indeterminate },
               format: [...document.querySelectorAll('#release-format button')].map((b) => ({
                 format: b.dataset.format, pressed: b.getAttribute('aria-pressed') })) };
    });
    const asked = () => requests.length;
    // (then every request must be answered or let go)
    const intercepting = fakeLeft > 0 || failStatus > 0 || fakeFailed !== null || checkFail !== '' || pollFail > 0;
    if (intercepting) await page.setRequestInterception(true);
    page.on('request', async (req) => {
      const path = new URL(req.url()).pathname, post = req.postData();
      if (path.startsWith('/api/lottie-release') || path === '/api/export/data') requests.push({ method: req.method(), path, body: post ? JSON.parse(post) : null });
      const poll = path.startsWith('/api/jobs/') && req.method() === 'GET';
      if (poll) polls += 1;
      if (!intercepting) return;  // (nothing is interrupted: the request goes as it is)
      if (checkFail && path === '/api/lottie-release/check') {
        if (checkFail === 'abort') await req.abort('connectionfailed');
        else await req.respond({ status: Number(checkFail), contentType: 'application/json', body: JSON.stringify({ error: failError }) });
      } else if (failStatus && path === startPath) {
        await req.respond({ status: failStatus, contentType: 'application/json', body: JSON.stringify({ error: failError }) });
      } else if ((fakeFailed || pollFail) && path === startPath) {
        await req.respond({ status: 202, contentType: 'application/json', body: JSON.stringify({
          id: 'fake', action: 'release', state: 'queued', done: 0, total: 0, message: '대기 중' }) });
      } else if (pollFail && poll) {
        await req.respond({ status: pollFail, contentType: 'application/json', body: JSON.stringify({ error: failError }) });
      } else if (fakeFailed && poll) {
        const folder = 'output/2020-01-01_01';
        await req.respond({ status: 200, contentType: 'application/json', body: JSON.stringify({
          id: 'fake', action: 'release', state: 'done', done: 1, total: 1, message: '완료 (생성 못 한 아이템)', failures: [],
          result: format === 'data'
            ? { path: `${folder}/data`, folder, folderName: '2020-01-01_01', leftOut: fakeFailed, notRigged: [] }
            : { path: `${folder}/lottie-release`, folder, folderName: '2020-01-01_01',
                summary: { motions, items: 2, parts: 0, bytes: 0, unsupported: [], failed: fakeFailed } } }) });
      } else if (poll && fakeLeft > 0) {
        fakeLeft -= 1;
        const message = fakeSaid[Math.min(fakeServed, fakeSaid.length - 1)];
        if (fakeServed === 0) {  // (the first answer is held while the button is pressed once more: the page must not go twice)
          const before = asked();
          await page.evaluate(() => { document.querySelector('#btn-release-picked').onclick(); });
          await sleep(400);
          extraPress = { requests: asked() - before };
        }
        fakeServed += 1;
        const [done, total] = message.split(' ')[1].split('/').map(Number);
        await req.respond({ status: 200, contentType: 'application/json',
                            body: JSON.stringify({ id: path.split('/').pop(), action: 'release', state: 'running', done, total,
                                                   message, failures: [] }) });
      } else {
        await req.continue();
      }
    });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await openTab(page, 'package');
    await page.waitForSelector('#release-cards .card[data-motion]', { timeout: 60000 });
    const listed = await page.$$eval('#release-cards .card', (els) => els.map((e) => e.dataset.motion));
    const pickedAtFirst = await page.$$eval('#release-cards .card.checked', (els) => els.map((e) => e.dataset.motion));
    if (format !== 'lottie') await page.click(`#release-format button[data-format="${format}"]`);
    // every motion taken out of the pick (they come picked: 전체 선택 is ticked, pressed it unticks them all)
    if (await page.$eval('#release-all', (e) => e.checked)) await page.click('#release-all');
    const bar = await page.$$eval('#release-bar button', (els) => els.filter((e) => !e.hidden).map((e) => e.id || e.dataset.format));
    const opened = await buttons();
    // pressed with nothing picked (the button is shut: nothing goes)
    const has = (selector) => page.$(selector).then(Boolean);
    if (await has('#btn-release-picked')) await page.click('#btn-release-picked');
    const unpicked = { requests: asked(), note: await page.evaluate(() => {
      const e = document.querySelector('#release-note');
      return e && { hidden: e.hidden };
    }) };
    for (const m of motions) await page.click(`#release-cards .card[data-motion="${m}"]`);
    const picked = await buttons();
    // what the release button says from the press on (each change of its text or of its being shut)
    await page.evaluate(() => {
      const button = document.querySelector('#btn-release-picked');
      window.__trail = [];
      if (button) new MutationObserver(() => {
        const now = { text: button.textContent, disabled: button.disabled }, last = window.__trail[window.__trail.length - 1];
        if (!last || last.text !== now.text || last.disabled !== now.disabled) window.__trail.push(now);
      }).observe(button, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ['disabled'] });
    });
    // (a page that fails after a release was saved: what is drawn again or read again once the job is done)
    if (breakIt === 'render') await page.evaluate(() => { window.renderReleaseCards = async () => { throw new Error('render broke'); }; });
    if (breakIt === 'manifest') await page.evaluate(() => { window.refreshManifest = async () => { throw new Error('manifest broke'); }; });
    const press = async () => {
      if (!(await has('#btn-release-picked'))) return;
      await page.click('#btn-release-picked');
      await page.waitForFunction(() => releasing === false, { timeout: 120000 });  // (set at the click, before anything is awaited)
    };
    const noteNow = () => page.evaluate(() => {
      const e = document.querySelector('#release-note');
      return e && { hidden: e.hidden, text: e.querySelector('.need-text').textContent };
    });
    await press();
    let afterFirst = null, noteClosed = null;
    if (unpick.length) {
      afterFirst = { note: await noteNow(), requests: asked() };
      for (const m of unpick) await page.click(`#release-cards .card[data-motion="${m}"]`);
      await press();
    }
    const note = await noteNow();
    const toastOn = await page.$eval('#toast', (e) => e.classList.contains('show'));
    let afterLater = null;
    if (later) {  // (the toast is gone in 1.8 s: what is still there then is what stays)
      await sleep(later);
      afterLater = { toastOn: await page.$eval('#toast', (e) => e.classList.contains('show')), note: await noteNow() };
    }
    if (process.env.RELEASE_CLOSE === '1' && await has('#btn-release-note-close')) {
      await page.click('#btn-release-note-close');
      noteClosed = await page.$eval('#release-note', (e) => ({ hidden: e.hidden }));
    }
    const trail = await page.evaluate(() => window.__trail);
    const afterBar = await buttons(), after = afterBar.release;
    const notice = await page.$$eval('#notes .note-bar', (els) => els.map((e) => ({
      text: e.querySelector('.note-open b').textContent, path: e.querySelector('.note-path').textContent })));
    const toast = await page.$eval('#toast', (e) => e.textContent);
    let revealed = null;
    if (notice.length && !fakeFailed) {  // (the notice pressed: the server asked to show the folder in the Finder, the bar gone)
      const [answer] = await Promise.all([page.waitForResponse((r) => r.url().endsWith('/api/export/reveal')),
                                          page.click('#notes .note-bar .note-open')]);
      revealed = { status: answer.status(), bars: await page.$$eval('#notes .note-bar', (els) => els.length) };
    }
    process.stdout.write(JSON.stringify({ listed, pickedAtFirst, bar, opened, picked, unpicked, trail, after, afterBar, note, afterFirst, noteClosed,
                                          requests, confirms, notice, toast, toastOn, later: afterLater, polls, extraPress, revealed,
                                          consoleErrors }));
  } finally {
    await browser.close();
  }
})();
