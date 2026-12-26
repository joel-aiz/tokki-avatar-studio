// Open the studio's 액팅 tab, load a sample script, act it and read what plays.
// usage: node tests/viewer_acting.js <viewer url> <selection json> <sample id> [screenshot path] [stream|write]
//        [face prefix]   (write: 새 대사, new lines written by the on-device model, then acted)
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url, selection, sample, shot, stream, face] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1200, height: 900 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await openTab(page, 'acting');
    await page.waitForSelector(`#acting-sample option[value="${sample}"]`, { timeout: 10000 });
    await page.waitForFunction(() => /대본을 고르/.test(document.getElementById('acting-need-text').textContent), { timeout: 30000 });
    const unpicked = await page.evaluate(() => ({ picked: document.getElementById('acting-sample').value,
      gen: document.getElementById('btn-acting-gen').disabled, start: document.getElementById('btn-acting-play').disabled }));
    await page.select('#acting-sample', sample);  // picking it loads it
    const loaded = await page.$eval('#acting-script', (e) => e.value);
    if (stream === 'stream') {  // the answers stream in slowly: the caption shows them arriving
      await page.click('#acting-stream');
      await page.select('#acting-cps', '6');
    }
    if (face) await page.click(`#acting-faces button[data-face="${face}"]`);  // 인상 1-4 in place of the avatar's face
    // the box's 모두 생성 makes what is missing and the acting (새 대사 does it once the lines are written); 시작 is off
    // till then
    const box = () => page.evaluate(() => ({ text: document.getElementById('acting-need-text').textContent,
      start: document.getElementById('btn-acting-play').disabled,
      gen: !document.getElementById('btn-acting-gen').hidden && !document.getElementById('btn-acting-gen').disabled }));
    await page.waitForFunction(() => { const g = document.getElementById('btn-acting-gen'); return !g.hidden && !g.disabled; },
                               { timeout: 30000 });
    const need = await box();
    const made = /생성이 필요한 아이템/.test(need.text);  // items made first (a job), then the acting
    // the lines picked, in the list at once (no script box), nothing at their end till 모두 생성
    const pending = await page.evaluate(() => ({ box: !document.getElementById('acting-script').offsetParent,
      lines: [...document.querySelectorAll('#acting-beats li')].map((li) => [li.querySelector('.text').textContent,
                                                                           li.querySelector('.emo').textContent]) }));
    await page.click(stream === 'write' ? '#btn-acting-write' : '#btn-acting-gen');
    const generating = stream === 'write' ? null  // 모두 생성 pressed: 생성 중 on every line
      : await page.$$eval('#acting-beats li .emo', (es) => es.map((e) => e.textContent));
    // a failure shows in the box over the tab (#acting-need), with its 모두 생성 / 초기화
    await page.waitForFunction(() => (window.studioActingReady || 0) > 0 || /못했/.test(document.getElementById('acting-need-text').textContent),
                               { timeout: 300000 });
    const acted = await page.evaluate(() => (window.studioActingReady || 0) > 0);
    const msg = await page.$eval(acted ? '#acting-msg' : '#acting-need-text', (e) => e.textContent);
    // made: the 생성 중 turns into how each line is acted, line by line
    if (acted) await page.waitForFunction(() => !document.querySelector('#acting-beats li.pending'), { timeout: 10000 });
    const beats = await page.$$eval('#acting-beats li', (lis) => lis.map((li) => [li.className.replace(' now', ''),
      li.querySelector('.text').textContent, li.querySelector('.emo').textContent]));
    const ready = await box();  // made: stopped at its start, 시작 on
    // 시작: the lines in turn, the button red 중지 meanwhile
    if (acted) await page.click('#btn-acting-play');
    const running = await page.$eval('#btn-acting-play', (b) => ({ text: b.textContent, stop: b.classList.contains('stop') }));
    await new Promise((r) => setTimeout(r, 2500));  // a few seconds into the performance
    const now = await page.$$eval('#acting-beats li.now', (lis) => lis.length);
    const label = await page.$eval('#frame-label', (e) => e.textContent);
    const caption = await page.evaluate(() => window.studioCaption || null);
    // the line being acted, under the character's feet in the preview (and no caption above the list any more)
    const nowBox = await page.evaluate(() => {
      const box = document.getElementById('acting-now');
      return { hidden: box.hidden, inPreview: !!box.closest('.frame-holder')?.querySelector('#frame'),
               said: box.querySelector('.said').textContent, come: box.querySelector('.come').textContent,
               acted: !!box.querySelector('.acted'), text: box.textContent, oldCaption: !!document.getElementById('acting-caption'),
               listFirst: document.getElementById('acting-beats').previousElementSibling?.id || '' };
    });
    const actedFace = await page.evaluate(() => window.studioActingFace || null);
    const current = await page.$eval('#current', (e) => e.textContent);
    const script = await page.$eval('#acting-script', (e) => e.value);
    if (shot) await page.screenshot({ path: shot });
    if (acted) await page.click('#btn-acting-play');  // 중지: stopped, 시작 again
    const stopped = await page.$eval('#btn-acting-play', (b) => ({ text: b.textContent, stop: b.classList.contains('stop') }));
    process.stdout.write(JSON.stringify({ acted, pending, generating, msg, beats, now, label, loaded, caption, nowBox, actedFace, current, script, made,
                                          need, ready, running, stopped, unpicked }));
  } finally {
    await browser.close();
  }
})();
