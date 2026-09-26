// Open the studio's 액팅 tab, load a sample script, act it and read what plays.
// usage: node tests/viewer_acting.js <viewer url> <selection json> <sample id> [screenshot path]
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection, sample, shot, stream] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new',
    args: ['--autoplay-policy=no-user-gesture-required'] });  // the voice speaks
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1200, height: 900 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="acting"]');
    await page.waitForSelector(`#acting-sample option[value="${sample}"]`, { timeout: 10000 });
    await page.select('#acting-sample', sample);  // picking it loads it
    const loaded = await page.$eval('#acting-script', (e) => e.value);
    if (stream === 'stream') {  // the answers stream in slowly: the caption shows them arriving
      await page.click('#acting-stream');
      await page.select('#acting-cps', '6');
    }
    if (stream === 'voice') await page.click('#acting-voice');  // timed by the browser's voice
    await page.click('#btn-acting-play');
    await page.waitForFunction(() => (window.studioActingReady || 0) > 0 || /못했/.test(document.getElementById('acting-msg').textContent),
                               { timeout: 300000 });
    const msg = await page.$eval('#acting-msg', (e) => e.textContent);
    const beats = await page.$$eval('#acting-beats li', (lis) => lis.map((li) => [li.className.replace(' now', ''),
      li.querySelector('.text').textContent, li.querySelector('.emo').textContent]));
    await new Promise((r) => setTimeout(r, 2500));  // a few seconds into the performance
    const now = await page.$$eval('#acting-beats li.now', (lis) => lis.length);
    const label = await page.$eval('#frame-label', (e) => e.textContent);
    const caption = await page.evaluate(() => window.studioCaption || null);
    const voiced = await page.evaluate(() => (window.studioVoiceMissing ? null : window.studioActingVoiced));
    if (shot) await page.screenshot({ path: shot });
    process.stdout.write(JSON.stringify({ msg, beats, now, label, loaded, caption, voiced }));
  } finally {
    await browser.close();
  }
})();
