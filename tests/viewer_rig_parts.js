// The 리깅 테스트's 조각 card (tools/pose_rig_lab/parts_edit.js): top001's pieces apart by bone, a piece picked, a point
// dragged (the pose on the left drawn anew), an SVG put in its place, saved; then a reload shows the saved piece.
// usage: node tests/viewer_rig_parts.js <url of rig_test/index.html> <an svg file to put in>
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const [url, svgFile] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const errors = [];
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1500, height: 1400 });
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.$eval('#labNav button[data-pane="parts"]', (b) => b.click());  // (hidden in 리깅: an outfit's own page has it)  // the 조각 card: 의상별 조정's 조각
    await page.waitForFunction(() => !/저장|보기만/.test(document.querySelector('#peSaved').textContent) || true);
    const rig = () => page.$eval('#rig', (s) => s.innerHTML);
    await page.evaluate(() => window.partsEdit.setItem('top/top001'));
    const before = await rig();
    const listed = await page.$$eval('#peList button', (bs) => bs.map((b) => b.dataset.i));
    const apart = await page.$$eval('#peAll g[data-i]', (gs) => gs.map((g) => g.getAttribute('transform')));
    // the pieces fill the view (their own box, not the 200 × 280 drawing), each named by what it is under its bone
    const shown = await page.evaluate(() => {
      const svg = document.getElementById('peAll'), r = svg.getBoundingClientRect(), vb = svg.viewBox.baseVal;
      return { view: [vb.width, vb.height], width: Math.round(r.width), names: [...document.querySelectorAll('#peList button')].map((b) => b.textContent.trim()),
               bones: [...document.querySelectorAll('#peList .pe-bone > b')].map((b) => b.textContent) };
    });
    await page.click('#peList button[data-i="0"]');
    shown.groups = await page.$$eval('#peTools .pe-group > span:first-child', (s) => s.map((x) => x.textContent));
    shown.title = await page.$eval('#peTitle', (e) => e.textContent);
    shown.about = await page.$eval('#peAbout', (e) => (e.hidden ? '' : e.textContent));
    const pts = await page.$$('#peEdit rect[data-pt]');
    const box = await pts[Math.floor(pts.length / 2)].boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + 40, box.y + 30, { steps: 5 });
    await page.mouse.up();
    const dragged = await rig();
    const marked = await page.$eval('#peList button[data-i="0"]', (b) => b.textContent);
    const saveOn = await page.$eval('#peSave', (b) => !b.disabled);
    // undo: the pose as before
    await page.click('#peEdit'); await page.keyboard.down('Meta'); await page.keyboard.press('z'); await page.keyboard.up('Meta');
    const undone = await rig();
    // an SVG in its place
    const input = await page.$('#peImport');
    await input.uploadFile(svgFile);
    await page.waitForFunction(() => document.querySelector('#peWarn').textContent.length > 0);
    const warn = await page.$eval('#peWarn', (w) => w.textContent);
    const replaced = await page.evaluate(() => window.partsEdit.edits()['top/top001'][0].paths);
    // Claude 검사 (the fake connection) runs at once after an SVG is put in: a report card with a fix to apply
    await page.waitForFunction(() => { const r = window.partsEdit.report(); return r && !r.waiting; }, { timeout: 30000 });
    const report = await page.evaluate(() => window.partsEdit.report());
    const card = await page.$eval('#peReport', (b) => b.textContent);
    const fixAt = report.issues ? report.issues.findIndex((i) => i.fix && i.fix.op === 'revert') : -1;
    let reverted = null;
    if (fixAt >= 0) {
      await page.click(`#peReport button[data-fix="${fixAt}"]`);
      reverted = await page.evaluate(() => window.partsEdit.edits()['top/top001'][0]);
      await page.keyboard.down('Meta'); await page.keyboard.press('z'); await page.keyboard.up('Meta');  // (back to the SVG)
    }
    const back = await page.evaluate(() => window.partsEdit.edits()['top/top001'][0].paths);
    await page.click('#peSave');
    await page.waitForFunction(() => /저장됨|저장 못 함/.test(document.querySelector('#peSaved').textContent));
    const saved = await page.$eval('#peSaved', (s) => s.textContent);
    await page.reload({ waitUntil: 'networkidle0' });
    await page.$eval('#labNav button[data-pane="parts"]', (b) => b.click());  // (hidden in 리깅: an outfit's own page has it)  // the 조각 card: 의상별 조정's 조각
    await page.evaluate(() => window.partsEdit.setItem('top/top001'));
    await new Promise((r) => setTimeout(r, 300));
    const after = await page.evaluate(() => ({ mark: document.querySelector('#peList button[data-i="0"]').textContent,
      overrides: window.partsEdit.overrides() }));
    // 상의 and 하의 have a list each: picking in one, or its button, says which is edited; the other keeps its own
    const slots = await page.evaluate(() => {
      const $ = (id) => document.getElementById(id), out = [];
      const now = () => out.push([window.partsEdit.item().split('#')[0], document.querySelector('#partsCard [data-slot][aria-pressed="true"]').textContent, $('peTop').value, $('peBottom').value, $('outfitV2').value, $('outfitV2Bottom').value]);
      const put = (id, v) => { $(id).value = v; $(id).dispatchEvent(new Event('input')); now(); };
      put('peBottom', 'bottom/bottom001');
      document.querySelector('[data-slot="peTop"]').click(); now();
      put('outfitV2Bottom', 'bottom/bottom002');
      put('outfitV2', 'top/top005');
      put('peBottom', 'base/legs');
      put('outfitV2Bottom', 'bottom/bottom001');
      return { out, mixed: [[...$('peTop').options].filter((o) => /^bottom|legs/.test(o.value)).length, [...$('peBottom').options].filter((o) => /^top|body/.test(o.value)).length],
               all: $('peTop').options.length + $('peBottom').options.length === PARTS_V2.filter((p) => !p.id.includes('#')).length };
    });
    process.stdout.write(JSON.stringify({ listed, shown, apart: apart.length, changedByDrag: dragged !== before, marked, saveOn,
      undone: undone === before, warn, replaced, report, card, reverted, back, saved, after, slots, replacedShown: (await rig()) !== before, errors }));
  } finally {
    await browser.close();
  }
})();
