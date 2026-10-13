// Open the studio's 채팅 tab, send a message from each side, press 중단 while the first is acted and read what plays.
// usage: node tests/viewer_chat_interrupt.js <viewer url> <selection json>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1200, height: 1000 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="chat"]');
    await page.waitForFunction(() => window.studioChatPrepared, { timeout: 300000 });
    const disabledBefore = await page.$eval('#btn-chat-interrupt', (b) => b.disabled);
    const send = async (who, text, n) => {
      await page.click(`#chat-who button[data-who="${who}"]`);
      await page.type('#chat-input', text);
      await page.click('#chat-form button[type="submit"]');
      await page.waitForFunction((k) => (window.studioChatReady || 0) >= k || /못했/.test(document.getElementById('chat-need-text').textContent),
                                 { timeout: 300000 }, n);
    };
    await send('other', '안녕! 오늘 뭐 했어? 나는 하루 종일 시험 공부를 했어.', 1);
    await send('me', '시험 끝났어 ㅋㅋ. 생일이라 너무 신나!', 2);
    await page.click('#btn-chat-play');  // from the start
    await page.waitForFunction(() => window.studioChat && window.studioChat.t > 1.8 && window.studioChat.t < 3, { timeout: 20000 });
    await page.click('#btn-chat-interrupt');
    await page.waitForFunction(() => window.studioChatInterrupted || /못했/.test(document.getElementById('chat-need-text').textContent),
                               { timeout: 300000 });
    const interrupted = await page.evaluate(() => window.studioChatInterrupted || null);
    const need = await page.$eval('#chat-need-text', (x) => x.textContent);
    await new Promise((r) => setTimeout(r, 2500));
    const after = await page.evaluate(() => window.studioChat || null);
    const nowHidden = await page.$eval('#chat-now', (x) => x.hidden);
    const msg = await page.$eval('#chat-msg', (x) => x.textContent);
    await page.waitForFunction((end) => window.studioChat.t >= end - 0.05, { timeout: 20000 }, interrupted ? interrupted.duration : 0);
    const disabledAtEnd = await page.$eval('#btn-chat-interrupt', (b) => b.disabled);
    await page.click('#btn-chat-play');  // 재생: the whole chat again
    await new Promise((r) => setTimeout(r, 300));
    const whole = await page.evaluate(() => ({ t: window.studioChat.t, cut: !!window.studioChatCut }));
    // interrupted again, then a new message: the chat is acted whole again and played from the new message
    await page.waitForFunction(() => window.studioChat.t > 1.8 && window.studioChat.t < 3, { timeout: 20000 });
    await page.evaluate(() => { window.studioChatInterrupted = null; });
    await page.click('#btn-chat-interrupt');
    await page.waitForFunction(() => window.studioChatInterrupted || /못했/.test(document.getElementById('chat-need-text').textContent),
                               { timeout: 300000 });
    await send('other', '그래? 축하해!', 3);
    const resumed = await page.evaluate(() => ({ t: window.studioChat.t, cut: !!window.studioChatCut,
                                                 t0: Number(document.querySelector('#chat-log li:last-child').dataset.t) }));
    process.stdout.write(JSON.stringify({ disabledBefore, interrupted, need, after, nowHidden, msg, disabledAtEnd, whole, resumed }));
  } finally {
    await browser.close();
  }
})();
