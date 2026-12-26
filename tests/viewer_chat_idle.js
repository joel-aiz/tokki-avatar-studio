// Open the studio's 채팅 tab, send a short message, let it play through and read what the avatars do after it:
// they wait (an animation of both waiting, played again and again), till the next message.
// usage: node tests/viewer_chat_idle.js <viewer url> <selection json>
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
    const ready = (n) => page.waitForFunction((k) => (window.studioChatReady || 0) >= k || /못했/.test(document.getElementById('chat-need-text').textContent),
                                              { timeout: 300000 }, n);
    await page.type('#chat-input', '안녕!');
    await page.click('#chat-form button[type="submit"]');
    await ready(1);
    const playing = await page.evaluate(() => window.studioChatIdle || null);  // (while the message is acted: none)
    // the chat plays through; then both avatars wait
    await page.waitForFunction(() => window.studioChatIdle && window.studioChatIdle.t > 0.5, { timeout: 120000 });
    const idle = await page.evaluate(async () => {
      const seen = [], began = performance.now();
      while (performance.now() - began < 2500) {
        seen.push(window.studioChatIdle.t);
        await new Promise((r) => setTimeout(r, 100));
      }
      return { duration: window.studioChatIdle.duration, seen, msg: document.getElementById('chat-msg').textContent,
               chat: window.studioChat, interruptDisabled: document.getElementById('btn-chat-interrupt').disabled,
               players: [...document.querySelectorAll('.chat-stage .frame')].map((f) => f.querySelectorAll('svg').length),
               nowHidden: document.getElementById('chat-now').hidden };
    });
    // played again and again: put near its end, it is back at its start
    await page.evaluate(() => window.studioChatIdleSeek(window.studioChatIdle.duration - 0.3));
    await new Promise((r) => setTimeout(r, 900));
    const again = await page.evaluate(() => window.studioChatIdle.t);
    // a new message: acted from that message, the waiting over
    await page.click('#chat-who button[data-who="me"]');
    await page.type('#chat-input', '반가워.');
    await page.click('#chat-form button[type="submit"]');
    await ready(2);
    const after = await page.evaluate(() => ({ idle: window.studioChatIdle || null, t: window.studioChat.t,
      t0: Number(document.querySelector('#chat-log li:last-child').dataset.t) }));
    process.stdout.write(JSON.stringify({ playing, idle, again, after, errors }));
  } finally {
    await browser.close();
  }
})();
