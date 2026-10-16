// Open the studio's 채팅 tab, put a direction in (a feeling and where to look), then a message, and read what plays.
// usage: node tests/viewer_chat_direct.js <viewer url> <selection json>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e)));
    await page.setViewport({ width: 1200, height: 1000 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="chat"]');
    await page.waitForFunction(() => window.studioChatPrepared, { timeout: 300000 });
    await page.waitForFunction(() => document.querySelectorAll('#chat-direct-feel option').length > 5, { timeout: 20000 });
    const ready = (n) => page.waitForFunction((k) => (window.studioChatReady || 0) >= k || /못했/.test(document.getElementById('chat-need-text').textContent),
                                              { timeout: 300000 }, n);
    // nothing to act: refused on the page, nothing sent
    await page.click('#chat-direct-form button[type="submit"]');
    const empty = await page.$$eval('#chat-log li', (lis) => lis.length);
    // a direction alone: a feeling, where to look
    await page.click('#chat-who button[data-who="me"]');
    await page.select('#chat-direct-feel', 'curious');
    await page.select('#chat-direct-level', '0.8');
    await page.type('#chat-direct-gaze', '위, 0.4 -0.2, 상대');
    await page.click('#chat-direct-form button[type="submit"]');
    await ready(1);
    const alone = await page.evaluate(() => ({
      rows: [...document.querySelectorAll('#chat-log li')].map((li) => [li.className, li.textContent.trim(), li.dataset.t !== undefined]),
      chat: window.studioChat, sent: window.studioChatSent, gaze: document.getElementById('chat-direct-gaze').value,
      need: document.getElementById('chat-need-text').textContent }));
    // a place the page does not know: told, nothing sent
    await page.type('#chat-direct-gaze', '뒤');
    await page.click('#chat-direct-form button[type="submit"]');
    const unknown = await page.evaluate(() => ({ rows: document.querySelectorAll('#chat-log li').length,
                                                 toast: document.getElementById('toast').textContent }));
    await page.$eval('#chat-direct-gaze', (x) => { x.value = ''; });
    // a preset: its direction fills the fields, to put in as it is or changed first
    await page.select('#chat-direct-feel', '');
    const groups = await page.$$eval('#chat-direct-preset optgroup', (gs) => gs.map((g) => [g.label, g.children.length]));
    await page.select('#chat-direct-preset', 'idle_tilt_at_other');
    const value = (id) => page.$eval('#' + id, (x) => (x.type === 'checkbox' ? x.checked : x.value));
    const filled = { gaze: await value('chat-direct-gaze'), head: await value('chat-direct-head'), each: await value('chat-direct-each'),
                     order: await value('chat-direct-order'), natural: await value('chat-direct-natural'),
                     repeat: await value('chat-direct-repeat'), hold: await value('chat-direct-hold'),
                     feel: await value('chat-direct-feel'), picked: await value('chat-direct-preset') };
    await page.$eval('#chat-direct-head', (x) => { x.value = '갸웃, 끄덕임'; });  // (changed first)
    await page.click('#chat-direct-form button[type="submit"]');
    await ready(2);
    const preset = await page.evaluate(() => ({ sent: window.studioChatSent,
      row: document.querySelector('#chat-log li:last-child').textContent.trim(),
      need: document.getElementById('chat-need-text').textContent }));
    // then a message: said after the directions
    await page.click('#chat-who button[data-who="other"]');
    await page.type('#chat-input', '뭘 그렇게 봐?');
    await page.click('#chat-form button[type="submit"]');
    await ready(3);
    await page.click('#chat-log li.direct .bubble');  // the direction's row: played from it
    await new Promise((r) => setTimeout(r, 400));
    const played = await page.evaluate(() => ({
      t: window.studioChat.t, now: [...document.querySelectorAll('#chat-log li.now')].map((li) => li.className),
      nowHidden: document.getElementById('chat-now').hidden,
      starts: [...document.querySelectorAll('#chat-log li')].map((li) => Number(li.dataset.t)),
      players: [...document.querySelectorAll('.chat-stage .frame')].map((f) => f.querySelectorAll('svg').length) }));
    // 고개 움직임 1.5배: the same chat made again with the head's moves larger, to compare
    const before = await page.evaluate(() => window.studioChatGains);
    await page.select('#chat-gain-head', '1.5');
    await ready(4);
    await page.select('#chat-gain-follow', '0.35,0.25');
    await ready(5);
    const gains = await page.evaluate(() => ({ now: window.studioChatGains, rows: document.querySelectorAll('#chat-log li').length }));
    // 대기 넣기: both avatars wait, each doing what it picks itself
    await page.$eval('#chat-wait-len', (x) => { x.value = '12'; });
    await page.click('#btn-chat-wait');
    await ready(6);
    await page.click('#chat-log li.wait .bubble');  // played from the wait
    await new Promise((r) => setTimeout(r, 500));
    const waited = await page.evaluate(() => {
      const li = document.querySelector('#chat-log li.wait');
      return { cls: li.className, text: li.querySelector('.bubble').textContent, did: [...li.querySelectorAll('.label')].map((x) => x.textContent),
               t: window.studioChat.t, t0: Number(li.dataset.t), nowHidden: document.getElementById('chat-now').hidden,
               said: window.studioChat.said.length, lengths: window.studioChat.lengths.length,
               need: document.getElementById('chat-need-text').textContent };
    });
    process.stdout.write(JSON.stringify({ empty, alone, unknown, groups, filled, preset, played, before, gains, waited, errors }));
  } finally {
    await browser.close();
  }
})();
