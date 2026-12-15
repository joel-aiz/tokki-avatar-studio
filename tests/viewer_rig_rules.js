// The 리깅 테스트's 각도 룰 (② 공통 규칙): the rules start where nothing drawn is cut; a joint narrowed names what it cuts
// and ends 관절 각도's slider there; 저장된 값으로 takes the preview back; saved, a reload draws within them.
// usage: node tests/viewer_rig_rules.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const errors = [];
  try {
    const page = await browser.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    const open = async () => {
      await page.goto(url, { waitUntil: 'networkidle0' });
      await page.click('#labNav button[data-pane="rules"]');
    };
    const pane = () => page.evaluate(() => ({
      rows: document.querySelectorAll('#rulesPane tr').length,
      upperR: document.querySelector('#rulesPane tr:nth-child(5) output').textContent,
      saved: document.querySelector('#rulesPane tr:nth-child(5) .saved').textContent,
      cut: [...document.querySelectorAll('#rulesPane .rules-over li')].length,
      inside: document.querySelector('#rulesPane').textContent.includes('모두 범위 안'),
      sliderMax: document.querySelector('#s_upperR').max,
      back: !document.querySelector('#rulesBack').disabled, save: !document.querySelector('#rulesSave').disabled }));
    const narrow = (v) => page.$eval('input[data-rule="upperR"][data-end="1"]', (i, v) => { i.value = String(v); i.dispatchEvent(new Event('input')); }, v);
    await open();
    const out = { first: await pane() };
    await narrow(0); await new Promise((r) => setTimeout(r, 300));
    out.narrowed = await pane();
    await page.click('#rulesBack'); out.back = await pane();
    await narrow(0); await new Promise((r) => setTimeout(r, 300));
    await page.click('#rulesSave');
    await page.waitForFunction(() => /저장됨|저장 못 함/.test(document.querySelector('#rulesSaved').textContent));
    out.saving = await page.$eval('#rulesSaved', (e) => e.textContent);
    await open();
    out.reloaded = await pane();
    // every drawing within them: a pose that raises the right upper arm comes to 0°
    out.drawn = await page.evaluate(() => Math.max(...POSE_NAMES.map((n) => ruled(POSES[n]).angles.upperR)));
    // 반영: the rules saved are not in the page yet (made again from there); v2's motions read none of it yet
    await page.click('#labNav button[data-pane="reflect"]');
    await page.waitForFunction(() => document.querySelectorAll('#reflectPane .reflect-row').length === 2, { timeout: 30000 });
    out.reflect = await page.evaluate(() => ({ text: document.querySelector('#reflectPane').textContent, build: !!document.querySelector('#reflectBuild') }));
    process.stdout.write(JSON.stringify({ out, errors }));
  } finally {
    await browser.close();
  }
})();
