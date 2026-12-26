// Open the studio's 아이템 tab: the filter and the badges of the grid's hairs, accessories and body items, 「움직임」 on the item
// picked (and on one locked), then the item
// editor and use its plan card in Chrome: the slots, the saved motion's parts, a title row folding its part, a comment typed and kept past Tab, a side picked with the focus kept, 「프리뷰에서 고르기」
// and a box pressed on the preview, what stops 저장, 연출안 받기 (the server's fake connection) and 「다시 연출안
// 생성하기」 asking first, then leaving the editor with the card changed: 「← 목록」 dismissed stays, a tab button agreed
// to goes back to the grid. The preview's POST is stood in for in the page (recorded, a Lottie of no layer back, the
// item's area for the item alone): the item is not rigged here. The page's manifest.catalog is set (an item new in this
// catalog version, one to realign) to see the grid's 신규 badge and filter, and its 다시 맞춰야 함 badge.
// usage: node tests/viewer_items.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1400, height: 1000 });
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    await page.evaluate(() => {
      const real = fetchJson;
      window.__previews = [];
      fetchJson = async (u, opts) => {
        if (u !== 'api/item-motion/preview') return real(u, opts);
        window.__previews.push(JSON.parse(opts.body));
        if (window.__gate) await window.__gate;  // (the preview being made, till the test lets it come)
        const alone = JSON.parse(opts.body).alone === true;
        return { lottie: { v: '5.7.0', fr: 30, ip: 0, op: 60, w: alone ? 533 : 545, h: alone ? 260 : 763, layers: [] },
                 frames: 60, missing: [], made: [], fixes: [], box: alone ? [7, 281, 540, 541] : [0, 0, 545, 763] };
      };
    });
    const out = { errors };
    // whether the list's filter (전체 / 모션 있음 / 모션 없음) ends at its row's right end, its last button there
    const filterAtRight = () => page.evaluate(() => {
      const f = document.getElementById('items-filter'), row = f.parentElement.getBoundingClientRect();
      const last = f.lastElementChild.getBoundingClientRect();
      return Math.abs(row.right - last.right) <= 2 && last.left > row.left + row.width / 2;
    });
    // the 「모션」 badge of a cell in a grid, by the item's name (null: none)
    const badges = (grid, ids) => page.evaluate((grid, ids) => Object.fromEntries(ids.map((id) => [id,
      [...document.querySelectorAll(`${grid} .cell`)].find((c) => c.querySelector('.name')?.textContent === id)
        ?.querySelector('.badge.motion')?.textContent ?? null])), grid, ids);
    // 편집's 헤어: a hair that bends has the badge as a moving accessory has, one too short to bend none
    await page.evaluate(() => [...document.querySelectorAll('#tabs button')].find((b) => b.textContent === '헤어').click());
    await page.waitForFunction(() => [...document.querySelectorAll('#grid .cell .name')].some((n) => n.textContent === 'hair017'));
    out.editBadges = await badges('#grid', ['hair017', 'hair005']);
    // 편집's 상의 · 하의: v1 / v2 in the price's place (rig_test/v2_items.json), the other tabs' prices as they were
    const priceOrV = (ids) => page.evaluate((ids) => Object.fromEntries(ids.map((id) => [id,
      [...document.querySelectorAll('#grid .cell')].find((c) => c.querySelector('.name')?.textContent === id)
        ?.querySelector('.badge:not(.motion)')?.textContent ?? null])), ids);
    out.hairPrice = await priceOrV(['hair017']);
    for (const [tab, ids] of [['상의', ['top001', 'top002']], ['하의', ['bottom002', 'bottom012']]]) {
      await page.evaluate(() => [...document.querySelectorAll('#tabs button')].find((x) => x.textContent === '의상')?.click());
      const btn = await page.evaluate((tab) => { const b = [...document.querySelectorAll('#subtabs button')].find((x) => x.textContent === tab);
        if (b) b.click(); return !!b; }, tab);
      if (!btn) { out.versions = { missing: tab }; break; }
      await page.waitForFunction((id) => [...document.querySelectorAll('#grid .cell .name')].some((n) => n.textContent === id), {}, ids[0]);
      out.versions = { ...(out.versions || {}), ...(await priceOrV(ids)) };
    }
    await page.evaluate(() => [...document.querySelectorAll('#tabs button')].find((b) => b.textContent === '헤어').click());
    await page.waitForFunction(() => [...document.querySelectorAll('#grid .cell .name')].some((n) => n.textContent === 'hair017'));
    // (편집's avatar wears hair017: the silhouettes below have a hair to show or leave out)
    await page.evaluate(() => [...document.querySelectorAll('#grid .cell')]
      .find((c) => c.querySelector('.name')?.textContent === 'hair017').click());
    out.hairWorn = await page.evaluate(() => selectedItemId('hair', selection));
    const press = (nav, text) => page.evaluate((nav, text) => [...document.querySelectorAll(`#${nav} button`)].find((b) => b.textContent === text).click(), nav, text);
    const cellOf = (id) => page.evaluateHandle((id) => [...document.querySelectorAll('#grid .cell')].find((c) => c.querySelector('.name')?.textContent === id), id);
    const opens = () => page.evaluate(() => [...document.querySelectorAll('#grid .cell')].filter((c) => c.querySelector('.cell-open'))
      .map((c) => `${c.querySelector('.name').textContent}:${c.querySelector('.cell-open').textContent}`));
    const filterState = () => page.evaluate(() => [...document.querySelectorAll('#items-filter button')].map((b) =>
      b.textContent + (b.getAttribute('aria-pressed') === 'true' ? '*' : '')));
    // the hair worn has 「움직임」, no other; the filter at the row's right end; an outfit's grid has neither
    out.hairList = { badges: await badges('#grid', ['hair017', 'hair005']), filter: await filterState(), opens: await opens(), right: await filterAtRight() };
    await press('items-filter', '모션 없음');
    out.hairStill = await page.evaluate(() => [...document.querySelectorAll('#grid .name')].map((n) => n.textContent)
      .filter((n) => ['hair017', 'hair005', '없음'].includes(n)));
    await press('items-filter', '전체');
    await press('tabs', '의상');
    out.outfit = { filter: await filterState(), row: await page.evaluate(() => document.querySelector('.slot-items .filter-row').checkVisibility()) };
    await press('tabs', '바디템');
    await press('subtabs', '백아이템');
    await (await cellOf('backitem004')).click();
    out.bodyOpens = await opens();
    // one locked (a hat with a tag that shuts it): its 「움직임」 at hand all the same, seen as it is pointed at
    out.locked = await page.evaluate(() => {
      const real = disableState;
      disableState = () => ({ lockedSlots: new Set(['bditem']), lockedItems: new Map() });
      renderEdit();
      const cells = [...document.querySelectorAll('#grid .cell.locked')], b = cells[1].querySelector('.cell-open');
      const got = { all: cells.every((c) => c.querySelector('.cell-open') || c.querySelector('.name').textContent === '없음'),
                    unseen: getComputedStyle(b).opacity === '0', over: (b.scrollIntoView({ block: 'center' }), (() => {
                      const r = b.getBoundingClientRect(); return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === b; })()) };
      disableState = real; renderEdit();
      return got;
    });
    await page.evaluate(() => { window.__gate = new Promise((r) => { window.__open = r; }); });
    await (await (await cellOf('backitem004')).$('.cell-open')).click();
    // while its preview is made: the item's still alone, cut to its area, the ring over it
    await page.waitForFunction(() => window.__previews.length > 0);
    out.making = await page.evaluate(() => {
      const crop = document.querySelector('#frame > .still-crop'), frame = document.getElementById('frame').getBoundingClientRect();
      return { ring: getComputedStyle(document.getElementById('frame-busy')).display !== 'none',
               layers: crop ? crop.querySelectorAll('.layer').length : 0,
               bigger: crop ? crop.getBoundingClientRect().width > frame.width : false };
    });
    await page.evaluate(() => { window.__gate = null; window.__open(); });
    await page.waitForSelector('#items-card .plan-item');
    out.editor = await page.evaluate(() => ({
      panel: !document.getElementById('panel-itemedit').hidden, list: !document.getElementById('panel-edit').hidden,
      pressed: document.querySelector('#modes button[aria-pressed="true"]').dataset.mode,
      stage: document.getElementById('frame').closest('#itemedit-stage') !== null, player: !document.getElementById('player').hidden,
      title: document.getElementById('itemedit-title').textContent,
      recommend: !document.getElementById('btn-items-recommend').hidden,
      del: (() => { const d = document.getElementById('btn-itemedit-delete'); return [d.checkVisibility(), d.textContent, d.classList.contains('danger')]; })() }));
    await page.waitForFunction(() => window.__previews.length > 0);
    out.alone = await page.evaluate(() => window.__previews.at(-1).alone);
    const card = () => page.evaluate(() => ({
      titles: [...document.querySelectorAll('#items-card .plan-item-head > b')].map((b) => b.textContent),
      folded: [...document.querySelectorAll('#items-card .plan-item')].map((i) => i.classList.contains('folded')),
      refine: document.querySelector('#items-card button[data-act="refine"]').textContent,
      block: document.getElementById('itemedit-block').hidden ? '' : document.getElementById('itemedit-block').textContent,
      save: document.getElementById('btn-itemedit-save').disabled,
      where: [...document.querySelectorAll('#items-card .item-where')].map((w) => w.textContent),
      ask: document.getElementById('btn-items-plan').textContent,
      focus: document.activeElement && { act: document.activeElement.dataset.act, side: document.activeElement.dataset.side,
                                         item: document.activeElement.dataset.item, tag: document.activeElement.tagName },
    }));
    out.opened = await card();
    // a title row pressed (not on its buttons): its part folds, and again opens
    await page.click('#items-card .plan-item[data-item="p1"] .plan-item-head > b');
    out.folded = (await card()).folded;
    await page.click('#items-card .plan-item[data-item="p1"] .plan-item-head > b');
    // a comment typed, then Tab: kept, counted, the card not drawn over the typing
    await page.click('#items-card button[data-act="comment-open"][data-item="p1"]');
    await page.keyboard.type('더 천천히');
    await page.keyboard.press('Tab');
    out.comment = { value: await page.$eval('#items-card textarea[data-item="p1"]', (t) => t.value), ...(await card()) };
    // the side: 화면 오른쪽 picked, the focus on it after the card is drawn again; the preview asked with it
    const previews = await page.evaluate(() => window.__previews.length);
    await page.click('#items-card input[data-act="side"][data-item="p1"][data-side="R"]');
    await page.waitForFunction((n) => window.__previews.length > n, {}, previews);
    out.side = { ...(await card()), sent: await page.evaluate(() => window.__previews.at(-1).plan.items[0].side) };
    // 「프리뷰에서 고르기」: the boxes over the preview; the box pressed drops the only element: 저장 stopped
    await page.click('#items-card button[data-act="pick"][data-item="p1"]');
    out.overlay = await page.evaluate(() => ({ shown: !document.getElementById('item-overlay').hidden,
                                               on: document.querySelectorAll('#item-overlay rect.on').length }));
    const box = await page.$eval('#item-overlay rect.on', (r) => { const b = r.getBoundingClientRect(); return { x: b.x + b.width / 2, y: b.y + 8 }; });
    await page.mouse.click(box.x, box.y);
    out.dropped = await card();
    await page.mouse.click(box.x, box.y);  // (and back)
    // 연출안 받기 over the saved card changed: asked first (its changes go), 다시 하기; the fake connection answers the
    // saved settings as a plan; then 「다시 연출안 생성하기」 asks first, 취소
    await page.type('#items-request', '날개를 크게');
    await page.click('#btn-items-plan');
    await page.waitForFunction(() => !document.getElementById('ask-yes').hidden);
    out.askedSaved = await page.$eval('#ask-yes-title', (t) => t.textContent);
    await page.click('#ask-yes-ok');
    await page.waitForFunction(() => document.getElementById('btn-items-plan').textContent === '다시 연출안 생성하기', { timeout: 60000 });
    out.came = await card();
    await page.click('#btn-items-plan');
    out.asked = await page.evaluate(() => ({ shown: !document.getElementById('ask-yes').hidden,
                                             title: document.getElementById('ask-yes-title').textContent }));
    await page.click('#ask-yes-cancel');
    out.cancelled = await page.evaluate(() => document.getElementById('ask-yes').hidden);
    // leaving with the card changed (a part taken out): 「← 목록」 asks, dismissed stays; the tab button asks, agreed goes
    await page.click('#items-card button[data-act="remove"][data-item="p1"]');
    const dialogs = [];
    page.once('dialog', (d) => { dialogs.push(d.message()); d.dismiss(); });
    await page.click('#itemedit-back');
    await new Promise((r) => setTimeout(r, 300));
    out.stayed = await page.evaluate(() => !document.getElementById('panel-itemedit').hidden);
    page.once('dialog', (d) => { dialogs.push(d.message()); d.accept(); });
    await openTab(page, 'edit');
    await page.waitForFunction(() => !document.getElementById('panel-edit').hidden);
    out.left = await page.evaluate(() => ({ list: !document.getElementById('panel-edit').hidden,
      stage: document.getElementById('frame').closest('#itemedit-stage') !== null, slot: document.querySelector('#subtabs [aria-pressed="true"]').textContent }));
    out.dialogs = dialogs;
    // the catalog version: what it added is badged 신규 and filtered by 신규, an item to realign (its settings may not fit its
    // new drawing) badged 다시 맞춰야 함 with the reason, said in its editor too. The version had no previous one
    // (manifest.catalog empty): none of it shows. Put back as it was after each
    const REASON = '그림이 바뀌었습니다. 움직임을 확인해 주세요';
    const catalogCells = () => page.evaluate(() => [...document.querySelectorAll('#grid .cell')].filter((c) => c.querySelector('.name').textContent !== '없음').map((c) => ({
      name: c.querySelector('.name').textContent,
      isNew: c.querySelector('.badge.new')?.textContent ?? null,
      realign: c.querySelector('.badge.realign')?.textContent ?? null,
      reason: c.querySelector('.badge.realign')?.title ?? null })));
    out.catalogNone = { cells: (await catalogCells()).filter((c) => c.isNew || c.realign).length,
                        filter: await filterState() };
    const firstNew = await page.evaluate((reason) => {
      window.__catalog = manifest.catalog;
      const id = slots.bditem.items[0].id;
      manifest.catalog = { name: '0.53.0', from: '0.52.5', added: [`bditem/${id}`], changed: ['bditem/backitem004'],
                           realign: { 'bditem/backitem004': reason } };
      renderEdit();
      return id;
    }, REASON);
    const cells = await catalogCells();
    out.catalogList = {
      first: firstNew, news: cells.filter((c) => c.isNew).map((c) => `${c.name}:${c.isNew}`),
      realigns: cells.filter((c) => c.realign).map((c) => `${c.name}:${c.realign}:${c.reason}`),
      filter: await filterState(), all: cells.length };
    // 신규 pressed: its item alone; 신규 pressed with nothing new left (the filter is 전체 then)
    await page.evaluate(() => [...document.querySelectorAll('#items-filter button')].find((b) => b.textContent === '신규').click());
    out.catalogFilter = { cells: (await catalogCells()).map((c) => c.name), filter: await filterState() };
    await page.evaluate(() => { manifest.catalog = { ...manifest.catalog, added: [] }; renderEdit(); });
    out.catalogGone = { cells: (await catalogCells()).length, filter: await filterState() };
    await page.evaluate(() => { manifest.catalog = window.__catalog; renderEdit(); });
    out.catalogBack = { cells: (await catalogCells()).filter((c) => c.isNew || c.realign).length, filter: await filterState() };
    // 헤어: 「움직임」 on hair017 (to realign, said in the editor's item column): on the avatar, a motion box to preview it in
    await press('tabs', '헤어');
    await page.evaluate((reason) => { manifest.catalog = { name: '0.53.0', from: '0.52.5', added: [], changed: ['hair/hair017'],
      realign: { 'hair/hair017': reason } }; renderEdit(); }, REASON);
    const seenPreviews = await page.evaluate(() => window.__previews.length);
    await (await (await cellOf('hair017')).$('.cell-open')).click();
    await page.waitForFunction(() => [...document.querySelectorAll('#items-card .plan-item-head > b')].some((b) => b.textContent.startsWith('앞머리')));
    await page.waitForFunction((n) => window.__previews.length > n, {}, seenPreviews);
    out.hair = await page.evaluate(() => ({
      item: document.getElementById('itemedit-item').textContent, del: document.getElementById('btn-itemedit-delete').checkVisibility(),
      pressed: document.querySelector('#modes button[aria-pressed="true"]').dataset.mode,
      motionBox: !document.getElementById('itemedit-motion').hidden, motion: window.__previews.at(-1).motion,
      alone: window.__previews.at(-1).alone,
      titles: [...document.querySelectorAll('#items-card .plan-item-head > b')].map((b) => b.textContent) }));
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
