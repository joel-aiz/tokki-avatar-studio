// node viewer_drafts.js <server> <an SVG refused>: 시안 (catalog/studio/drafts.js), for test_outfit_drafts.py.
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const [server, bad] = process.argv.slice(2);
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true });
  try {
    const page = await browser.newPage(), errors = [], out = { errors };
    await page.setViewport({ width: 1400, height: 1000 });
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(server, { waitUntil: 'networkidle2' });
    for (const [row, text] of [['tabs', '의상'], ['subtabs', '상의']])
      await page.evaluate((row, text) => [...document.querySelectorAll(`#${row} button`)].find((b) => b.textContent === text).click(), row, text);
    await page.waitForFunction(() => document.querySelectorAll('#grid button.cell').length === 2);
    out.cells = await page.$$eval('#grid button.cell', (cs) => cs.map((c) => [c.textContent]));
    await page.evaluate(() => document.querySelectorAll('#grid button.cell')[1].click());
    let frame = await (await page.$('#draft-frame')).contentFrame();
    await frame.waitForFunction(() => document.querySelectorAll('#draftView figure').length === 11, { timeout: 30000 });
    Object.assign(out, await page.evaluate(() => ({ title: document.getElementById('draft-title').textContent,
      tab: document.querySelector('#modes button[aria-pressed="true"]').dataset.mode, versions: document.getElementById('draft-versions').hidden })));
    Object.assign(out, await frame.evaluate(() => ({ heads: [...document.querySelectorAll('#draftView h3')].map((h) => h.textContent),
      circles: document.querySelectorAll('#draftView circle[stroke="#ff00c8"]').length, look: document.querySelector('figure.look').textContent,
      drawn: [...document.querySelectorAll('#draftView figure svg')].filter((s) => s.querySelector('[data-v2]')).length })));
    await frame.click('[data-cell="0"]');
    const large = await frame.evaluate(() => ({ open: !document.getElementById('gridZoom').hidden, name: document.getElementById('gridZoomName').textContent }));
    await frame.click('#gridZoomNext');
    large.next = await frame.$eval('#gridZoomName', (e) => e.textContent);
    await page.keyboard.press('Escape');
    large.closed = await frame.$eval('#gridZoom', (e) => e.hidden);
    out.large = large;
    // a memo written (its arrows move the caret, not the picture), left by ›, read again; then the place said fine
    await frame.click('[data-cell="0"]');
    await frame.type('#draftMemo', '<i>허리</i>가 벌어져요');
    await page.keyboard.press('ArrowLeft');
    const memo = { arrow: await frame.$eval('#gridZoomName', (e) => e.textContent) };
    await frame.click('#gridZoomNext');
    await page.waitForFunction(() => !document.getElementById('btn-draft-memos').hidden);
    memo.caption = await frame.$eval('figure.look .memo', (e) => e.textContent.includes('<i>허리</i>'));
    memo.link = await page.$eval('#btn-draft-memos', (a) => a.textContent);
    memo.zip = await page.$eval('#btn-draft-memos', (a) => fetch(a.href).then((r) => r.text()).then((t) => t.slice(0, 2)));
    await frame.click('#gridZoomPrev');
    memo.kept = await frame.$eval('#draftMemo', (e) => e.value);
    out.memo = memo;
    await frame.click('#draftAi');
    await page.waitForFunction(() => document.querySelector('#draft-frame').contentWindow.partsEdit?.report()?.issues, { timeout: 40000 });
    const moves = await (await page.$('#draft-frame')).contentFrame();
    await moves.click('#peReport button[data-fix="0"]');
    out.mended = await moves.evaluate(async () => { const e = window.partsEdit;
      return { pane: !document.getElementById('paneParts').hidden, pose: document.querySelector('#poseBtns [aria-pressed="true"]')?.dataset.p,
        bottom: document.getElementById('outfitV2Bottom').value, bone: e.facts().bone,
        slots: [...document.querySelectorAll('#partsCard .pe-slot')].filter((s) => s.offsetParent).length,
        fix: e.report().issues[0].fix.op, edited: Object.keys(e.edits()), fixed: (await (await fetch('/api/outfit-drafts/top901')).json()).fixed }; });
    await moves.evaluate(() => document.getElementById('peDiscard').click());
    await page.evaluate(() => document.querySelectorAll('#draft-view button')[0].click());
    await page.waitForFunction(() => { const f = document.querySelector('#draft-frame'); return f.src.includes('view=draft') && f.contentDocument?.querySelectorAll('#draftView figure').length === 11; }, { timeout: 30000 });
    frame = await (await page.$('#draft-frame')).contentFrame();
    await frame.click('[data-cell="0"]');
    await frame.click('#draftOk');
    await frame.waitForFunction(() => document.getElementById('gridZoom').hidden);
    out.fine = await frame.evaluate(() => ({ heads: [...document.querySelectorAll('#draftView h3')].map((h) => h.textContent),
      circles: document.querySelectorAll('#draftView circle[stroke="#ff00c8"]').length, cell: !!document.querySelector('#draftView .fine') }));
    await page.evaluate(() => document.querySelectorAll('#draft-view button')[1].click());
    await page.waitForFunction(() => { const f = document.querySelector('#draft-frame'); return !f.src.includes('view=draft') && f.contentDocument?.body?.classList.contains('draft-moves'); }, { timeout: 30000 });
    out.moves = await (await (await page.$('#draft-frame')).contentFrame()).evaluate(() => ({ worn: document.getElementById('outfitV2').value, name: document.getElementById('outfitV2').selectedOptions[0].textContent,
      playing: document.querySelector('#motionBtns button[aria-pressed="true"]')?.dataset.m, rules: document.querySelector('#labNav [data-pane="rules"]').offsetParent !== null }));
    const [chooser] = await Promise.all([page.waitForFileChooser(), page.click('#btn-draft-upload')]);
    await chooser.accept([bad]);
    await page.waitForFunction(() => document.querySelector('.toast').textContent.includes('올리지 못했습니다'));
    out.refused = await page.$eval('.toast', (e) => e.textContent);
    out.kept = await page.evaluate(() => fetch('api/outfit-drafts').then((r) => r.json()).then((d) => d[0].versions.length));
    process.stdout.write(JSON.stringify(out));
  } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
