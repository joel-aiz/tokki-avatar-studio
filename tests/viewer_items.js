// Open the studio's 바디템 tab, pick backitem004 (its bar at the bottom, no preview on the list), open it in the item
// editor (생성 / 수정) and use its plan card in Chrome: the slots, the saved motion's parts, a title row folding its part, a comment typed and kept past Tab, a side picked with the focus kept, 「프리뷰에서 고르기」
// and a box pressed on the preview, what stops 저장, 연출안 받기 (the server's fake connection) and 「다시 연출안
// 생성하기」 asking first, then leaving the editor with the card changed: 「← 목록」 dismissed stays, a tab button agreed
// to goes back to the list. The preview's POST is stood in for in the page (recorded, a Lottie of no layer back, the
// item's area for the item alone): the item is not rigged here. The page's manifest.catalog is set (an item new in this
// catalog version, one to realign) to see the list's 신규 badge and filter, its 다시 맞춰야 함 badge and the bar's prefix.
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
    await openTab(page, 'itemmoves');
    await page.waitForSelector('#items-slots button');
    await page.evaluate(() => [...document.querySelectorAll('#items-slots button')].find((b) => b.textContent === '아이템').click());
    await page.waitForSelector('#items-slots button');
    out.slots = await page.$$eval('#items-slots button', (bs) => bs.map((b) => b.textContent));
    // nothing picked yet: 편집's avatar as a grey silhouette in the preview (not a white box), the line under it
    const emptyPreview = () => page.evaluate(() => {
      const frame = document.getElementById('frame'), hint = document.getElementById('items-list-hint');
      const layer = frame.querySelector(':scope > .layer');
      return { ghost: frame.classList.contains('ghost'), layers: frame.querySelectorAll(':scope > .layer').length > 0,
               flat: layer ? getComputedStyle(layer).filter.includes('contrast(0)') : false,
               hint: hint.hidden ? null : hint.textContent };
    });
    out.empty = await emptyPreview();
    // 헤어 with nothing picked: the same silhouette (편집's avatar whole, its hair too) as 바디템's
    // (what is drawn once the silhouette settles, as the size of its markup: drawAvatar fills its layers as their parts come)
    const drawn = async () => { await new Promise((r) => setTimeout(r, 1500));
                                return page.evaluate(() => document.getElementById('frame').innerHTML.length); };
    const bodyDrawn = await drawn();
    await page.evaluate(() => [...document.querySelectorAll('#items-slots button')].find((b) => b.textContent === '헤어').click());
    await page.waitForFunction(() => document.getElementById('frame').classList.contains('ghost'));
    const hairDrawn = await drawn();
    out.emptyHair = { ...(await emptyPreview()), sameAsBody: hairDrawn === bodyDrawn && hairDrawn > 0 };
    await page.evaluate(() => [...document.querySelectorAll('#items-slots button')].find((b) => b.textContent === '아이템').click());
    await page.waitForSelector('#items-slots button');
    out.filterRight = { slots: await filterAtRight() };
    await page.evaluate(() => [...document.querySelectorAll('#items-slots button')].find((b) => b.textContent === '백아이템').click());
    await page.waitForFunction(() => [...document.querySelectorAll('#items-grid .cell .name')].some((n) => n.textContent === 'backitem004'));
    await page.evaluate(() => { window.__gate = new Promise((r) => { window.__open = r; }); });
    await page.evaluate(() => [...document.querySelectorAll('#items-grid .cell')]
      .find((c) => c.querySelector('.name')?.textContent === 'backitem004').click());
    // while its preview is made: the item's still alone, cut to its area, the ring over it
    await page.waitForFunction(() => window.__previews.length > 0);
    out.making = await page.evaluate(() => {
      const crop = document.querySelector('#frame > .still-crop'), frame = document.getElementById('frame').getBoundingClientRect();
      return { ring: getComputedStyle(document.getElementById('frame-busy')).display !== 'none',
               layers: crop ? crop.querySelectorAll('.layer').length : 0,
               bigger: crop ? crop.getBoundingClientRect().width > frame.width : false };
    });
    await page.evaluate(() => { window.__gate = null; window.__open(); });
    // the list: the preview column with the item picked playing alone, its player; the bar of the item picked; the
    // grid all shown (no height of its own to scroll in)
    await page.waitForFunction(() => !document.getElementById('items-actions').hidden);
    await page.waitForFunction(() => window.__previews.length > 0 && !document.getElementById('player').hidden);
    out.ghostAfterPick = await page.evaluate(() => document.getElementById('frame').classList.contains('ghost'));
    out.list = await page.evaluate(() => ({
      preview: getComputedStyle(document.querySelector('.preview-col')).display, player: !document.getElementById('player').hidden,
      name: document.getElementById('items-actions-name').textContent, button: document.getElementById('btn-items-edit').textContent,
      previews: window.__previews.length, alone: window.__previews.at(-1).alone,
      grid: getComputedStyle(document.getElementById('items-grid')).maxHeight,
      ring: getComputedStyle(document.getElementById('frame-busy')).display !== 'none',
      del: (() => { const d = document.getElementById('btn-items-delete'), e = document.getElementById('btn-items-edit');
        return { shown: getComputedStyle(d).display !== 'none', text: d.textContent, afterEdit: e.nextElementSibling === d,
                 red: getComputedStyle(d).color === getComputedStyle(document.documentElement).getPropertyValue('--danger').trim()
                   || d.classList.contains('danger') }; })() }));
    await page.click('#btn-items-edit');
    await page.waitForSelector('#items-card .plan-item');
    out.editor = await page.evaluate(() => ({
      panel: !document.getElementById('panel-itemedit').hidden, list: !document.getElementById('panel-items').hidden,
      pressed: document.querySelector('#modes button[aria-pressed="true"]').dataset.mode,
      stage: document.getElementById('frame').closest('#itemedit-stage') !== null, player: !document.getElementById('player').hidden,
      title: document.getElementById('itemedit-title').textContent }));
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
    await openTab(page, 'itemmoves');
    await page.waitForFunction(() => !document.getElementById('panel-items').hidden);
    out.left = await page.evaluate(() => ({ list: !document.getElementById('panel-items').hidden,
      stage: document.getElementById('frame').closest('#itemedit-stage') !== null, bar: !document.getElementById('items-actions').hidden }));
    out.dialogs = dialogs;
    // the catalog version: what it added is badged 신규 and filtered by 신규, an item to realign (its settings may not fit its
    // new drawing) badged 다시 맞춰야 함 with the reason, and its bar's state led by it. The version had no previous one
    // (manifest.catalog empty): none of it shows. Put back as it was after each
    const REASON = '그림이 바뀌었습니다. 움직임을 확인해 주세요';
    const catalogCells = () => page.evaluate(() => [...document.querySelectorAll('#items-grid .cell')].map((c) => ({
      name: c.querySelector('.name').textContent,
      isNew: c.querySelector('.badge.new')?.textContent ?? null,
      realign: c.querySelector('.badge.realign')?.textContent ?? null,
      reason: c.querySelector('.badge.realign')?.title ?? null })));
    const filterState = () => page.evaluate(() => [...document.querySelectorAll('#items-filter button')].map((b) =>
      b.textContent + (b.getAttribute('aria-pressed') === 'true' ? '*' : '')));
    out.catalogNone = { cells: (await catalogCells()).filter((c) => c.isNew || c.realign).length,
                        filter: await filterState(), state: await page.$eval('#items-actions-state', (e) => e.textContent) };
    const firstNew = await page.evaluate((reason) => {
      window.__catalog = manifest.catalog;
      const id = slots.bditem.items[0].id;
      manifest.catalog = { name: '0.53.0', from: '0.52.5', added: [`bditem/${id}`], changed: ['bditem/backitem004'],
                           realign: { 'bditem/backitem004': reason } };
      renderItemsList(); renderItemsActions();
      return id;
    }, REASON);
    const cells = await catalogCells();
    out.catalogList = {
      first: firstNew, news: cells.filter((c) => c.isNew).map((c) => `${c.name}:${c.isNew}`),
      realigns: cells.filter((c) => c.realign).map((c) => `${c.name}:${c.realign}:${c.reason}`),
      filter: await filterState(),
      state: await page.$eval('#items-actions-state', (e) => e.textContent), all: cells.length };
    // 신규 pressed: its item alone; 신규 pressed with nothing new left (the filter is 전체 then)
    await page.evaluate(() => [...document.querySelectorAll('#items-filter button')].find((b) => b.textContent === '신규').click());
    out.catalogFilter = { cells: (await catalogCells()).map((c) => c.name), filter: await filterState() };
    await page.evaluate(() => { manifest.catalog = { ...manifest.catalog, added: [] }; renderItemsList(); });
    out.catalogGone = { cells: (await catalogCells()).length, filter: await filterState() };
    await page.evaluate(() => { manifest.catalog = window.__catalog; renderItemsList(); renderItemsActions(); });
    out.catalogBack = { cells: (await catalogCells()).filter((c) => c.isNew || c.realign).length, filter: await filterState(),
                        state: await page.$eval('#items-actions-state', (e) => e.textContent) };
    // 헤어: hair017 picked (the server tells what it does), 수정: the editor on the avatar, a motion box to preview it in
    await page.evaluate(() => [...document.querySelectorAll('#items-slots button')].find((b) => b.textContent === '헤어').click());
    await page.waitForFunction(() => [...document.querySelectorAll('#items-grid .cell .name')].some((n) => n.textContent === 'hair017'));
    out.filterRight.hair = await filterAtRight();  // (the slots left, the filter right)
    out.hairList = { badges: await badges('#items-grid', ['hair017', 'hair005']),
                     filter: await page.$$eval('#items-filter button', (bs) => bs.map((b) => b.textContent)) };
    await page.evaluate(() => [...document.querySelectorAll('#items-grid .cell')]
      .find((c) => c.querySelector('.name')?.textContent === 'hair017').click());
    await page.waitForFunction(() => document.getElementById('items-actions-state').textContent !== '불러오는 중…');
    const hairBar = await page.evaluate(() => ({ state: document.getElementById('items-actions-state').textContent,
      button: document.getElementById('btn-items-edit').textContent, disabled: document.getElementById('btn-items-edit').disabled }));
    // (a hair to realign: its bar says so as an accessory's does, the badge on its cell)
    out.hairRealign = await page.evaluate((reason) => {
      window.__catalog = manifest.catalog;
      manifest.catalog = { name: '0.53.0', from: '0.52.5', added: [], changed: ['hair/hair017'], realign: { 'hair/hair017': reason } };
      renderItemsList(); renderItemsActions();
      const cell = [...document.querySelectorAll('#items-grid .cell')].find((c) => c.querySelector('.name')?.textContent === 'hair017');
      const got = { state: document.getElementById('items-actions-state').textContent,
                    badge: cell.querySelector('.badge.realign')?.textContent ?? null };
      manifest.catalog = window.__catalog;
      renderItemsList(); renderItemsActions();
      return got;
    }, REASON);
    const seenPreviews = await page.evaluate(() => window.__previews.length);
    await page.click('#btn-items-edit');
    await page.waitForFunction(() => [...document.querySelectorAll('#items-card .plan-item-head > b')].some((b) => b.textContent.startsWith('앞머리')));
    await page.waitForFunction((n) => window.__previews.length > n, {}, seenPreviews);
    out.hair = { ...hairBar, ...(await page.evaluate(() => ({
      pressed: document.querySelector('#modes button[aria-pressed="true"]').dataset.mode,
      motionBox: !document.getElementById('itemedit-motion').hidden, motion: window.__previews.at(-1).motion,
      alone: window.__previews.at(-1).alone,
      titles: [...document.querySelectorAll('#items-card .plan-item-head > b')].map((b) => b.textContent) }))) };
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
