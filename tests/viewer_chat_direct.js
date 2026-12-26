// Open the studio's 채팅 tab, put a direction in under 직접 만들기 (a feeling, where to look pressed on the pad), a
// preset changed first, then a message, and read what plays; then a wait, and a preset put in as its chip is pressed.
// usage: node tests/viewer_chat_direct.js <viewer url> <selection json>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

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
    await openTab(page, 'acting');  // (the 연기 tab, then its 대화)
    await page.click('#panel-acting .tab-view button[data-view="chat"]');
    await page.waitForFunction(() => window.studioChatPrepared, { timeout: 300000 });
    await page.waitForFunction(() => document.querySelectorAll('#chat-direct-feel option').length > 5, { timeout: 20000 });
    const ready = (n) => page.waitForFunction((k) => (window.studioChatReady || 0) >= k || /못했/.test(document.getElementById('chat-need-text').textContent),
                                              { timeout: 300000 }, n);
    const chips = (id) => page.$$eval(`#${id} button`, (bs) => bs.map((b) => b.firstChild.textContent));
    // nothing to act: refused on the page, nothing sent
    await page.click('#chat-direct-make > summary');
    await page.click('#chat-direct-form button[type="submit"]');
    const empty = await page.$$eval('#chat-log li', (lis) => lis.length);
    // a direction alone: a feeling, where to look: a named place, a spot between them, the other avatar
    await page.click('#chat-direct-who button[data-who="me"]');
    await page.click('#chat-direct-more > summary');
    await page.select('#chat-direct-feel', 'curious');
    await page.select('#chat-direct-level', '0.8');
    await page.click('#chat-direct-pad button[data-look="up"]');
    const pad = await page.$eval('#chat-direct-pad', (p) => { const r = p.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; });
    await page.mouse.click(pad[0] + pad[2] * (0.5 + 0.4 * 0.42), pad[1] + pad[3] * (0.5 - 0.2 * 0.42));
    await page.click('#chat-direct-other');
    const drafted = await page.evaluate(() => ({
      seq: [...document.querySelectorAll('#chat-direct-gaze-seq button')].map((b) => b.firstChild.textContent),
      spots: [...document.querySelectorAll('#chat-direct-pad .spot')].map((s) => s.textContent),
      preview: document.getElementById('chat-direct-preview').textContent,
      chatWho: document.querySelector('#chat-who button[aria-pressed="true"]').dataset.who }));
    await page.click('#chat-direct-form button[type="submit"]');
    await ready(1);
    const alone = await page.evaluate(() => ({
      rows: [...document.querySelectorAll('#chat-log li')].map((li) => [li.className, li.textContent.trim(), li.dataset.t !== undefined]),
      chat: window.studioChat, sent: window.studioChatSent,
      gaze: document.querySelectorAll('#chat-direct-gaze-seq button').length,
      need: document.getElementById('chat-need-text').textContent }));
    // a place pressed and taken out again: its chip
    await page.click('#chat-direct-pad button[data-look="left"]');
    await page.click('#chat-direct-pad button[data-look="right"]');
    await page.click('#chat-direct-gaze-seq button');
    const removed = { seq: await chips('chat-direct-gaze-seq'), rows: await page.$$eval('#chat-log li', (lis) => lis.length) };
    await page.click('#chat-direct-reset');
    // a preset loaded into 직접 만들기, changed first; the presets' groups as tabs, each group's presets as chips
    const groups = [];
    for (let i = 1; i <= (await chips('chat-direct-groups')).length; i++) {  // (the tabs drawn again as one is pressed)
      await page.click(`#chat-direct-groups button:nth-child(${i})`);
      groups.push([await page.$eval(`#chat-direct-groups button:nth-child(${i})`, (b) => b.textContent),
                   (await chips('chat-direct-presets')).length]);
    }
    await page.select('#chat-direct-preset', 'idle_tilt_at_other');
    const value = (id) => page.$eval('#' + id, (x) => (x.type === 'checkbox' ? x.checked : x.value));
    const filled = { gaze: await chips('chat-direct-gaze-seq'), head: await chips('chat-direct-head-seq'),
                     each: await value('chat-direct-each'), random: await value('chat-direct-random'),
                     natural: await value('chat-direct-natural'), repeat: await value('chat-direct-repeat'),
                     hold: await value('chat-direct-hold'), feel: await value('chat-direct-feel'),
                     picked: await value('chat-direct-preset') };
    await page.click('#chat-direct-heads button[data-head="nod"]');  // (changed first)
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
    // a preset's chip: in at once, to the side picked
    await page.click('#chat-direct-groups button:nth-child(2)');  // 이벤트
    await page.click('#chat-direct-presets button[data-preset="event_bow"]');
    await ready(7);
    const chip = await page.evaluate(() => ({ sent: window.studioChatSent,
      row: document.querySelector('#chat-log li:last-child').textContent.trim(),
      need: document.getElementById('chat-need-text').textContent }));
    process.stdout.write(JSON.stringify({ empty, drafted, alone, removed, groups, filled, preset, played, before, gains, waited,
                                          chip, errors }));
  } finally {
    await browser.close();
  }
})();
