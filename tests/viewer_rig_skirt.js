// The 리깅 테스트's skirts: a skirt worn (all on the pelvis), its legs within the skirts' default 다리 허용 범위; 의상 조정's
// sliders preview the skirt's own, 저장 writes them (item_rules.json) and a reload draws within them; a skirt not saved
// keeps the default, trousers none.
// usage: node tests/viewer_rig_skirt.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const errors = [];
  try {
    const page = await browser.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    const open = async (id) => {
      await page.goto(url, { waitUntil: 'networkidle0' });
      await page.evaluate((id) => { const b = $("outfitV2Bottom"); b.value = id; b.dispatchEvent(new Event('input')); }, id);
      await page.$eval('#labNav button[data-pane="outfit"]', (b) => b.click());  // (hidden in 리깅: an outfit's own page has it)
    };
    // the widest a thigh turns from rest over every pose, as drawn, and what the pane says
    const look = () => page.evaluate(() => ({
      shown: !$("skirtRules").hidden, rows: $("skirtRules").querySelectorAll('tr').length,
      thighL: [...$("skirtRules").querySelectorAll('tr:first-child input[type=number]')].map((i) => i.value).join(' ~ '),
      save: !!$("skirtSave") && !$("skirtSave").disabled,
      widest: Math.max(...POSE_NAMES.map((n) => Math.abs(fromRest("thighL", ruled(POSES[n]).angles.thighL)))),
      skirtPelvis: !!document.querySelector('#rig [data-v2="pelvis"]') }));
    await open('bottom/bottom014');
    const out = { first: await look() };
    await page.$eval('input[data-skirt="thighL"][data-end="1"]', (i) => { i.value = "2"; i.dispatchEvent(new Event('input')); });
    await new Promise((r) => setTimeout(r, 300));
    await page.focus('input[type=number][data-skirt="thighL"][data-end="0"]'); await page.evaluate(() => document.activeElement.select()); await page.keyboard.type('-2'); await page.keyboard.press('Tab');  // (the other end typed)
    await new Promise((r) => setTimeout(r, 300));
    out.narrowed = await look();
    await page.click('#skirtSave');
    await page.waitForFunction(() => /저장됨|저장 못 함/.test($("skirtSaved").textContent));
    out.saving = await page.$eval('#skirtSaved', (e) => e.textContent);
    await open('bottom/bottom014'); out.reloaded = await look();
    await open('bottom/bottom017'); out.other = await look();
    await open('bottom/bottom024'); out.trousers = await look();
    console.log(JSON.stringify({ errors, out }));
  } finally { await browser.close(); }
})();
