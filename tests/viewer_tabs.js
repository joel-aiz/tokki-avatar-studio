// Open the studio and each of its tabs in turn; prints, per tab, the panel shown, and the script errors met on the way
// (the page's scripts, catalog/studio/*.js, share one scope: a name one leaves out shows here).
// usage: node tests/viewer_tabs.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    const modes = await page.$$eval('#modes button', (bs) => bs.map((b) => b.dataset.mode));
    const tabs = {}, notes = {};
    for (const m of modes) {
      await openTab(page, m);
      await new Promise((r) => setTimeout(r, 400));
      tabs[m] = await page.evaluate(() => [...document.querySelectorAll('.panel')].filter((p) => !p.hidden).map((p) => p.id));
      notes[m] = await page.$eval('#tab-note', (e) => e.textContent);
    }
    // the menus: each opens its first tab; back in one, the tab used last there
    const menus = [];
    await page.reload({ waitUntil: 'networkidle0' });
    const pressedTab = () => page.$eval('#modes button[aria-pressed="true"]', (b) => b.dataset.mode);
    for (const b of await page.$$('#menus button')) { await b.click(); menus.push([await b.evaluate((e) => e.textContent), await pressedTab()]); }
    await openTab(page, 'saved');
    await openTab(page, 'rig');
    await page.click('#menus button[data-menu="items"]');
    const again = await pressedTab();
    // the 연기 tab: 대화 picked on top, the tab still pressed; another tab and back: 대화 again
    const shown = () => page.evaluate(() => ({
      panels: [...document.querySelectorAll('.panel')].filter((p) => !p.hidden).map((p) => p.id),
      tab: document.querySelector('#modes button[aria-pressed="true"]').dataset.mode,
      view: [...document.querySelectorAll('.panel:not([hidden]) .tab-view button[aria-pressed="true"]')].map((b) => b.dataset.view) }));
    await openTab(page, 'acting');
    const script = await shown();
    await page.click('#panel-acting .tab-view button[data-view="chat"]');
    await new Promise((r) => setTimeout(r, 400));
    const talk = await shown();
    await openTab(page, 'motion');
    await openTab(page, 'acting');
    await new Promise((r) => setTimeout(r, 400));
    const back = await shown();
    // 파츠 시스템 (the header): v1 at first; v2 shows the 리깅 tab's 리깅 테스트, says the motion tabs show v1 alone and
    // shuts their makes; kept over a reload; v1 again opens them
    const parts = () => page.evaluate(() => ({
      pressed: [...document.querySelectorAll('#parts-list .parts-option[aria-checked="true"]')].map((b) => b.dataset.parts),
      button: document.querySelector('#btn-parts-menu').textContent,
      open: !document.querySelector('#parts-list').hidden,
      plus: document.querySelector('#motion-cards .card.new-motion')?.classList.contains('blocked') ?? null }));
    await openTab(page, 'rig');
    await new Promise((r) => setTimeout(r, 400));
    const v1 = { ...(await shown()), ...(await parts()) };
    // the preview: 파츠 v1's column and the 리깅 테스트's the same size; 크게 보기 (its bottom right) 480px in both, kept
    const box = (el) => { const r = el.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.width)]; };
    const sizes = { v1: await page.$eval('#frame', box) };
    await page.click('#btn-rig-zoom');
    sizes.v1Zoom = await page.$eval('#frame', box);
    await page.click('#btn-rig-zoom');
    await page.click('#btn-parts-menu');
    await page.click('#parts-list .parts-option[data-parts="v2"]');
    await new Promise((r) => setTimeout(r, 400));
    const v2 = { ...(await shown()), ...(await parts()) };
    const frame = await page.$eval('#rigtest-frame', (f) => f.getAttribute('src'));
    await page.waitForFunction(() => document.querySelector('#rigtest-frame').contentDocument?.querySelector('#btnZoom'), { timeout: 30000 });
    const inFrame = (sel) => page.evaluate((sel) => {
      const f = document.querySelector('#rigtest-frame'), o = f.getBoundingClientRect();
      const r = f.contentDocument.querySelector(sel).getBoundingClientRect();
      return [Math.round(o.left + r.left), Math.round(r.width)];
    }, sel);
    sizes.v2 = await inFrame('.lab-frame');
    // the rounding: the box's, clipping what is in it, as 파츠 v1's .frame
    const round = (el) => { const c = getComputedStyle(el); return [c.borderTopLeftRadius, c.overflow, c.borderTopWidth]; };
    sizes.round = { v1: await page.$eval('#frame', round),
                    v2: await page.evaluate((f) => { const c = getComputedStyle(document.querySelector('#rigtest-frame').contentDocument.querySelector('.lab-frame'));
                                                     return [c.borderTopLeftRadius, c.overflow, c.borderTopWidth]; }) };
    await page.evaluate(() => document.querySelector('#rigtest-frame').contentDocument.querySelector('#btnZoom').click());
    sizes.v2Zoom = await inFrame('.lab-frame');
    await page.evaluate(() => document.querySelector('#rigtest-frame').contentDocument.querySelector('#btnZoom').click());
    // the studio told the page the outfit 편집 has on (rig-test:ready → rig-test:avatar)
    await page.waitForFunction(() => document.querySelector('#rigtest-frame').contentWindow.eval('editAvatar') !== null, { timeout: 30000 });
    sizes.told = await page.evaluate(() => Object.keys(document.querySelector('#rigtest-frame').contentWindow.eval('editAvatar')).sort());
    sizes.player = await page.evaluate(() => {
      const d = document.querySelector('#rigtest-frame').contentDocument;
      return { play: !!d.querySelector('#btnPlay'), scrub: !!d.querySelector('#scrub'), bar: !!d.querySelector('#btnRigPlay') };
    });
    await openTab(page, 'motion');
    // 모션 with v2: the v2 motions' cards, the rest motion playing on 편집's avatar, another picked, its export at hand
    const mf = await (await page.$('#motionv2-frame')).contentFrame();
    await mf.waitForFunction(() => document.querySelector('#motionBtns img')?.src && eval('editSelection') && eval('avatarAsk').get('idle')?.got, { timeout: 30000 });
    const first = await mf.evaluate(() => eval('playing'));
    await mf.$eval('#motionBtns button[data-m="st_wave"]', (b) => b.click());
    await new Promise((r) => setTimeout(r, 400));
    const motionV2 = { ...(await shown()), note: await page.$eval('#tab-note', (e) => e.textContent), first, ...(await mf.evaluate(() => ({
      cards: document.querySelectorAll('#motionBtns button').length, motions: Object.keys(eval('MOTIONS')).length,
      playing: eval('playing'), frame: eval('frame'), pressed: [...document.querySelectorAll('#motionBtns button[aria-pressed="true"]')].map((b) => b.dataset.m),
      sample: eval('sampleOn'), canExport: !document.querySelector('#btnExport').disabled,
      hidden: ['.rig-target', '.lab-nav'].every((s) => getComputedStyle(document.querySelector(s)).display === 'none') }))) };
    // 헤어 · 악세사리 · 바디템 with v2: made and changed as with v1, nothing said of v1
    const itemsV2 = {};
    await openTab(page, 'edit');
    for (const [slot, item, tab] of [['헤어', 'hair017', '헤어'], ['헤드웨어', 'headwear029', '악세사리'], ['백아이템', 'backitem004', '바디템']]) {
      for (const [nav, text] of [['tabs', tab], ['subtabs', slot]]) {
        await page.evaluate((nav, text) => [...document.querySelectorAll(`#${nav} button`)].find((b) => b.textContent === text)?.click(), nav, text);
      }
      await page.evaluate((item) => [...document.querySelectorAll('#grid .cell')].find((c) => c.querySelector('.name').textContent === item).click(), item);
      await page.click('#grid .cell.selected .cell-open');
      await page.waitForFunction(() => document.querySelector('#btn-itemedit-delete').checkVisibility(), { timeout: 15000 });
      itemsV2[slot] = await page.$eval('#btn-itemedit-delete', (b) => b.disabled);
      await page.click('#itemedit-back');
    }
    // 모아보기 with v2: the 리깅 테스트's grid, the v2 outfits in its poses
    await openTab(page, 'lab');
    await page.waitForFunction(() => document.querySelector('#lab-frame').contentDocument?.querySelectorAll('#gridRows .row').length > 0,
                               { timeout: 30000 });
    const labV2 = await page.evaluate(() => {
      const d = document.querySelector('#lab-frame').contentDocument;
      return { src: document.querySelector('#lab-frame').getAttribute('src'),
               rows: [...d.querySelectorAll('#gridRows .row')].map((r) => [r.dataset.row, r.querySelectorAll('figure svg').length]),
               poses: [...d.querySelectorAll('#gridPicks button[data-pose]')].map((b) => b.dataset.pose) };
    });
    // 크게 보기 → 세트에 추가: the avatar 편집 has on with top011 put on, kept under the name asked
    const lab = await (await page.$('#lab-frame')).contentFrame();
    await lab.click('#gridRows .row[data-row="top/top011"] figure');
    // (opened in the middle of what the studio's window shows of the frame, not by the cell: no scrolling to it)
    const zoomOnScreen = await page.evaluate(() => {
      const f = document.querySelector('#lab-frame'), card = f.contentDocument.querySelector('#gridZoom .zoom-card');
      const top = f.getBoundingClientRect().top + card.getBoundingClientRect().top, h = card.offsetHeight;
      return { top: Math.round(top), bottom: Math.round(top + h), height: innerHeight };
    });
    await lab.$eval('#gridZoomAdd', (b) => b.click());  // (puppeteer finds no point to click in the frame as tall as its rows)
    await page.waitForSelector('#ask:not([hidden])');
    await page.$eval('#ask-input', (i) => { i.value = '시험 조합'; });
    await page.click('#ask-ok');
    await lab.waitForFunction(() => /세트에 추가했습니다|저장 못 함/.test(document.getElementById('gridZoomSetNote').textContent), { timeout: 15000 });
    const addSet = { zoomOnScreen, note: await lab.$eval('#gridZoomSetNote', (e) => e.textContent),
                     set: await page.evaluate(() => { const s = sets.find((x) => x.name === '시험 조합');
                       return s && { top: s.selection.top, setup: s.selection.setup ?? null }; }) };
    await page.reload({ waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    await openTab(page, 'rig');
    await new Promise((r) => setTimeout(r, 400));
    const reloaded = { ...(await shown()), ...(await parts()) };
    await page.click('#btn-parts-menu');
    await page.click('#parts-list .parts-option[data-parts="v1"]');
    await new Promise((r) => setTimeout(r, 400));
    const backV1 = { ...(await shown()), ...(await parts()) };
    process.stdout.write(JSON.stringify({ modes, tabs, notes, menus, again, acting: { script, talk, back },
                                          rig: { v1, v2, frame, sizes, motionV2, itemsV2, labV2, addSet, reloaded, backV1 }, errors }));
  } finally {
    await browser.close();
  }
})();
