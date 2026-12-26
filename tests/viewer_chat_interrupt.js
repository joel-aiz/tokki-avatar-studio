// Open the studio's 채팅 tab, send a message from each side, press 중단 while the first is acted and read what plays:
// the moments around the cut again and again, another length of the blend, the whole chat again, a new message.
// usage: node tests/viewer_chat_interrupt.js <viewer url> <selection json>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url, selection] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1200, height: 1000 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await openTab(page, 'acting');  // (the 연기 tab, then its 대화)
    await page.click('#panel-acting .tab-view button[data-view="chat"]');
    await page.waitForFunction(() => window.studioChatPrepared, { timeout: 300000 });
    const disabledBefore = await page.$eval('#btn-chat-interrupt', (b) => b.disabled);
    const send = async (who, text, n) => {
      await page.click(`#chat-who button[data-who="${who}"]`);
      await page.type('#chat-input', text);
      await page.click('#chat-form button[type="submit"]');
      await page.waitForFunction((k) => (window.studioChatReady || 0) >= k || /못했/.test(document.getElementById('chat-need-text').textContent),
                                 { timeout: 300000 }, n);
    };
    const interrupt = async () => {  // pressed while the first message is acted; -> what the page tells of the cut
      await page.waitForFunction(() => window.studioChat && window.studioChat.t > 1.8 && window.studioChat.t < 3, { timeout: 20000 });
      await page.evaluate(() => { window.studioChatInterrupted = null; });
      await page.click('#btn-chat-interrupt');
      await page.waitForFunction(() => window.studioChatInterrupted || /못했/.test(document.getElementById('chat-need-text').textContent),
                                 { timeout: 300000 });
      return page.evaluate(() => window.studioChatInterrupted || null);
    };
    await send('other', '안녕! 오늘 뭐 했어? 나는 하루 종일 시험 공부를 했어.', 1);
    await send('me', '시험 끝났어 ㅋㅋ. 생일이라 너무 신나!', 2);
    await page.click('#btn-chat-play');  // from the start
    const interrupted = await interrupt();
    const need = await page.$eval('#chat-need-text', (x) => x.textContent);
    const saidFrom = await page.$eval('#chat-log li', (li) => Number(li.dataset.t));  // s the first message is said from
    // what is shown for 7 s: the clip is 4.4 s and rests 0.6 s on its last frame, so it is seen to begin again
    const seen = await page.evaluate(async () => {
      const out = [], began = performance.now();
      while (performance.now() - began < 7000) {
        const c = window.studioChat, phase = /지금: (.+)$/.exec(document.getElementById('chat-msg').textContent);
        out.push({ t: c.t, whole: c.said.every((n, i) => n === c.lengths[i]), phase: phase ? phase[1] : null,
                   nowHidden: document.getElementById('chat-now').hidden,
                   interruptDisabled: document.getElementById('btn-chat-interrupt').disabled });
        await new Promise((r) => setTimeout(r, 40));
      }
      return out;
    });
    // another length of the blend: the same moment made again
    await page.evaluate(() => { window.studioChatInterrupted = null; });
    await page.select('#chat-interrupt-blend', '0.6');
    await page.waitForFunction(() => window.studioChatInterrupted || /못했/.test(document.getElementById('chat-need-text').textContent),
                               { timeout: 300000 });
    const longer = await page.evaluate(() => window.studioChatInterrupted || null);
    await page.click('#btn-chat-play');  // 재생: the whole chat again
    await new Promise((r) => setTimeout(r, 300));
    const whole = await page.evaluate(() => ({ t: window.studioChat.t, cut: !!window.studioChatCut,
                                               msg: document.getElementById('chat-msg').textContent }));
    // interrupted again, then a new message: the chat is acted whole again and played from the new message
    await interrupt();
    await send('other', '그래? 축하해!', 3);
    const resumed = await page.evaluate(() => ({ t: window.studioChat.t, cut: !!window.studioChatCut,
                                                 t0: Number(document.querySelector('#chat-log li:last-child').dataset.t) }));
    process.stdout.write(JSON.stringify({ disabledBefore, interrupted, need, saidFrom, seen, longer, whole, resumed }));
  } finally {
    await browser.close();
  }
})();
