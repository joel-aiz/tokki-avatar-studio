// Open the studio's 채팅 tab, send a message from each side and read what plays.
// usage: node tests/viewer_chat.js <viewer url> <selection json> [screenshot path]
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url, selection, shot] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1200, height: 1000 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await openTab(page, 'acting');  // (the 연기 tab, then its 대화)
    await page.click('#panel-acting .tab-view button[data-view="chat"]');
    await page.waitForFunction(() => window.studioChatPrepared, { timeout: 300000 });  // made and rigged on entering
    const send = async (who, text, n) => {
      await page.click(`#chat-who button[data-who="${who}"]`);  // one input: 상대 / 나 picks who sends it
      await page.type('#chat-input', text);
      await page.click('#chat-form button[type="submit"]');
      // a failure shows in the box over the tab (#chat-need)
      await page.waitForFunction((k) => (window.studioChatReady || 0) >= k || /못했/.test(document.getElementById('chat-need-text').textContent),
                                 { timeout: 300000 }, n);
    };
    await send('other', '안녕! 오늘 뭐 했어?', 1);
    await send('me', '시험 끝났어 ㅋㅋ. 생일이라 너무 신나!', 2);
    const msg = await page.evaluate(() => document.getElementById('chat-msg').textContent
      || document.getElementById('chat-need-text').textContent);
    const early = await page.evaluate(() => window.studioChat || null);
    await new Promise((r) => setTimeout(r, 1500));
    const later = await page.evaluate(() => window.studioChat || null);
    const bubbles = await page.$$eval('#chat-log li', (lis) => lis.map((li) => [li.className, li.querySelector('.bubble').textContent,
      [...li.querySelectorAll('.label')].map((x) => x.textContent)]));
    const players = await page.$$eval('.chat-stage .frame', (fs) => fs.map((f) => f.querySelectorAll('svg').length));
    if (shot) await page.screenshot({ path: shot });
    process.stdout.write(JSON.stringify({ msg, early, later, bubbles, players }));
  } finally {
    await browser.close();
  }
})();
