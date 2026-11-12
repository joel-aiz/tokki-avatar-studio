// The 모션 tab's bar under the cards (편집 / 삭제 / 생성 of the picked motion) and its 휴지통, in a real page: a card
// not generated yet is picked too (the preview its still avatar), the default motion cannot be deleted, 편집 opens the maker on
// that motion, a designer motion goes to the trash and comes back (or is purged), the bar hides while 관리 / 이어 보기 are on.
// usage: node tests/viewer_motion_actions.js <viewer url> <selection json> <designer motion (u_...)>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection, mine] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1400, height: 1000 });
    const errors = [], dialogs = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    page.on('dialog', (d) => { dialogs.push(d.message()); d.accept(); });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    await page.click('#modes button[data-mode="motion"]');
    await page.waitForSelector('#motion-cards .card[data-motion]:not(.pending)', { timeout: 60000 });
    const card = (name) => `#motion-cards .card[data-motion="${name}"]`;
    const out = { errors, dialogs };
    // (the bar as the page shows it: visible by its computed style, not only by the attribute)
    const bar = () => page.evaluate(() => {
      const el = document.getElementById('motion-actions'), style = getComputedStyle(el);
      const b = (id) => { const x = document.getElementById(id); return { text: x.textContent, disabled: x.disabled, title: x.title }; };
      return { shown: style.display !== 'none', hidden: el.hidden, position: style.position, bottom: style.bottom, zIndex: style.zIndex,
               name: document.getElementById('motion-actions-name').textContent, edit: b('btn-motion-edit'),
               trash: b('btn-motion-trash'), gen: b('btn-motion-gen'), rigMotion,
               selected: [...document.querySelectorAll('#motion-cards .card.selected')].map((c) => c.dataset.motion) };
    });
    const trash = () => page.evaluate(() => {
      const box = document.getElementById('motion-trash');
      return { open: !box.hidden && getComputedStyle(box).display !== 'none', pressed: document.getElementById('btn-trash').getAttribute('aria-pressed'),
               button: document.getElementById('btn-trash').textContent,
               rows: [...box.querySelectorAll('li')].map((li) => ({ text: li.textContent,
                 buttons: [...li.querySelectorAll('button')].map((b) => b.textContent) })),
               empty: box.textContent.includes('휴지통이 비어 있습니다') };
    });
    const toastText = () => page.$eval('#toast', (e) => e.textContent);

    // the top row: no 가져오기 of a motion file, no 내보내기 / 삭제 on the cards; the pick bar's button is 초기화
    out.gone = await page.evaluate(() => ({ importButton: !!document.getElementById('btn-import-motion'),
      importFile: !!document.getElementById('import-motion-file'), userActs: document.querySelectorAll('.user-acts').length }));
    out.trashButtonFirst = await page.$eval('#btn-trash', (e) => e.textContent);
    out.noneYet = await bar();  // nothing picked by hand: idle is the picked motion, the bar shows it

    // a card not generated yet: picked, the bar shows it with 생성, the preview the still avatar
    await page.click(card(mine));
    await page.waitForFunction((m) => rigMotion === m && document.querySelector(`#motion-cards .card.selected[data-motion="${m}"]`)
      && document.getElementById('frame').querySelector('svg') && document.getElementById('frame-label').textContent === '0.0초',
      { timeout: 60000 }, mine);
    out.pending = await bar();
    out.pendingCardClass = await page.$eval(card(mine), (c) => c.className);
    out.pendingFrame = await page.evaluate(() => ({ empty: !!document.querySelector('#frame .empty'),
      svg: document.querySelectorAll('#frame svg').length, label: document.getElementById('frame-label').textContent }));

    // 편집 of the not generated one: the maker, the base that motion
    await page.click('#btn-motion-edit');
    out.editMine = await page.evaluate(() => ({ mode, base: document.getElementById('create-base').value,
      panel: !document.getElementById('panel-create').hidden }));
    await page.click('#btn-create-back');
    await page.waitForSelector(card(mine));

    // a generated card: 다시 생성; the default motion cannot be deleted
    await page.click(card('idle'));
    await page.waitForFunction(() => rigMotion === 'idle' && document.getElementById('frame-label').textContent !== '0.0초',
      { timeout: 60000 });
    out.idle = await bar();
    await page.click('#btn-motion-edit');
    out.editIdle = await page.evaluate(() => ({ mode, base: document.getElementById('create-base').value }));
    await page.click('#btn-create-back');
    await page.waitForSelector(card(mine));

    // 관리 and 이어 보기 hide the bar (and give it back); 관리's delete button is 초기화
    await page.click('#btn-edit-motions');
    out.manage = { bar: await bar(), del: await page.$eval('#btn-del-picked', (e) => ({ text: e.textContent, title: e.title })),
                   hiddenButtons: await page.evaluate(() => document.getElementById('btn-del-picked').hidden) };
    await page.click(card('idle'));  // (a pick, not a choice)
    out.manage.picked = await page.$eval('#btn-del-picked', (e) => e.textContent);
    await page.click('#btn-edit-motions');
    out.manageClosed = (await bar()).shown;
    await page.click('#btn-export-motions');
    out.exporting = (await bar()).shown;
    await page.click('#btn-export-motions');
    await page.click('#btn-sequence');
    out.sequence = (await bar()).shown;
    await page.click(card(mine));  // (not generated: not added to the sequence, not picked)
    out.sequencePending = await page.evaluate(() => ({ rigMotion, sequence: rigSequence.length }));
    await page.click('#btn-sequence');
    out.sequenceClosed = (await bar()).shown;

    // delete the designer motion that is the picked one (and in the sequence list and the checks): to the trash
    await page.click(card(mine));
    await page.waitForFunction((m) => rigMotion === m && document.getElementById('frame-label').textContent === '0.0초',
      { timeout: 60000 }, mine);
    await page.evaluate((m) => { rigSequence = [m, 'idle']; rigChecked.add(m); }, mine);
    await page.click('#btn-motion-trash');
    await page.waitForFunction((m) => !document.querySelector(`#motion-cards .card[data-motion="${m}"]`) && rigMotion === 'idle',
      { timeout: 60000 }, mine);
    await page.waitForFunction(() => document.getElementById('btn-trash').textContent === '휴지통 (1)', { timeout: 20000 });
    out.deleted = { state: await page.evaluate((m) => ({ rigMotion, sequence: rigSequence, checked: rigChecked.has(m) }), mine),
                    bar: await bar(), toast: await toastText(), trash: await trash() };
    await page.click('#btn-trash');
    out.trashOpen = await trash();
    out.trashStamp = await page.$eval('#motion-trash li', (li) => /\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(li.textContent));
    out.trashNames = await page.$eval('#motion-trash li', (li) => li.textContent);

    // 복구: the card is back, the count 0, and what it says
    // (found and pressed in one turn of the page: the list is drawn again when the server's list arrives, which would leave a
    // handle found before it detached)
    const press = (text) => page.evaluate((t) => [...document.querySelectorAll('#motion-trash li button')]
      .find((b) => b.textContent === t).click(), text);
    await press('복구');
    await page.waitForFunction((m) => !!document.querySelector(`#motion-cards .card[data-motion="${m}"]`)
      && document.getElementById('btn-trash').textContent === '휴지통 (0)', { timeout: 60000 }, mine);
    out.restored = { toast: await toastText(), trash: await trash() };

    // 영구 삭제: to the trash again, then for good (the confirm taken)
    await page.click(card(mine));
    await page.waitForFunction((m) => rigMotion === m, { timeout: 60000 }, mine);
    await page.click('#btn-motion-trash');
    await page.waitForFunction(() => document.getElementById('btn-trash').textContent === '휴지통 (1)', { timeout: 60000 });
    await page.waitForSelector('#motion-trash li button');
    await press('영구 삭제');
    await page.waitForFunction(() => document.getElementById('btn-trash').textContent === '휴지통 (0)', { timeout: 60000 });
    out.purged = { trash: await trash(), toast: await toastText(),
                   card: await page.evaluate((m) => !!document.querySelector(`#motion-cards .card[data-motion="${m}"]`), mine) };
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
