// Open the studio's 채팅 tab, pick a sample conversation and read what plays.
// usage: node tests/viewer_chat_sample.js <viewer url> <selection json> <sample id> [screenshot path]
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url, selection, sample, shot] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1200, height: 1200 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await openTab(page, 'acting');  // (the 연기 tab, then its 대화)
    await page.click('#panel-acting .tab-view button[data-view="chat"]');
    await page.waitForSelector(`#chat-sample option[value="${sample}"]`, { timeout: 10000 });
    await page.select('#chat-sample', sample);  // picking it fills the chat,
    await page.click('#btn-chat-play');  // 재생 acts it and plays it
    await page.waitForFunction(() => (window.studioChatReady || 0) > 0 || /못했/.test(document.getElementById('chat-need-text').textContent),
                               { timeout: 300000 });
    await new Promise((r) => setTimeout(r, 1500));
    const shown = await page.evaluate(() => ({
      note: document.getElementById('chat-sample-note').textContent,
      msg: document.getElementById('chat-msg').textContent || document.getElementById('chat-need-text').textContent,
      bubbles: [...document.querySelectorAll('#chat-log li')].map((li) => [li.className.split(' ')[0],
        li.querySelector('.bubble').textContent, [...li.querySelectorAll('.label')].map((x) => x.textContent)]),
      chat: window.studioChat || null,
      now: document.getElementById('chat-now').hidden ? null : document.getElementById('chat-now').textContent,
      nowIn: document.getElementById('chat-now').parentElement.id,  // the speaker's preview: under its feet
      marked: [...document.querySelectorAll('#chat-log li.now')].map((li) => li.dataset.i),
    }));
    if (shot) await page.screenshot({ path: shot });
    process.stdout.write(JSON.stringify(shown));
  } finally {
    await browser.close();
  }
})();
