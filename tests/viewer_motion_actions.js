// The 모션 tab's bar under the cards (편집 / 삭제 / 생성 of the picked motion) and its 휴지통, in a real page: a card
// not generated yet is picked too (the preview its still avatar), the default motion cannot be deleted, 편집 opens the maker on
// that motion, a designer motion goes to the trash and comes back (or is purged), the bar hides while 선택 is on.
// usage: node tests/viewer_motion_actions.js <viewer url> <selection json> <designer motion (u_...)>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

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
    await openTab(page, 'motion');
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
      importFile: !!document.getElementById('import-motion-file'), userActs: document.querySelectorAll('.user-acts').length,
      sequence: !!document.getElementById('btn-sequence'), manage: !!document.getElementById('btn-edit-motions'),
      export: !!document.getElementById('btn-export-motions') }));
    // the row's buttons after the filters: 내보내기, 태깅, 휴지통
    out.row = await page.$$eval('#motion-main .filter-row > button',
      (bs) => bs.filter((b) => getComputedStyle(b).display !== 'none').map((b) => b.textContent));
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
      svg: document.querySelectorAll('#frame svg').length, label: document.getElementById('frame-label').textContent,
      busy: getComputedStyle(document.getElementById('frame-busy')).display !== 'none' }));
    // a generate job going (stood in for, nothing asked of the server): the ring over the still while it makes this
    // motion (every motion, or this one), none for a job of other motions, none once it is done
    out.making = await page.evaluate(async () => {
      const ring = () => getComputedStyle(document.getElementById('frame-busy')).display !== 'none';
      const job = (fields) => ({ id: 'jg', label: '아바타', action: 'generate', state: 'running', done: 0, total: 2,
                                 message: '시작', created: 0, items: [], motions: null, ...fields });
      const seen = {};
      try {
        rigJob = job({});
        await renderMotion();
        seen.all = { ring: ring(), svg: document.querySelectorAll('#frame svg').length > 0 };
        rigJob = job({ motions: [rigMotion] });
        await renderMotion();
        seen.this = ring();
        rigJob = job({ motions: ['idle'] });
        await renderMotion();
        seen.other = ring();
        rigJob = job({ action: 'delete' });
        await renderMotion();
        seen.reset = ring();
        rigJob = job({ state: 'done' });
        await renderMotion();
        seen.done = ring();
      } finally { rigJob = null; await renderMotion(); }
      return seen;
    });
    // its look: the notice bars' blue, off the window's bottom, narrower than the cards
    out.look = await page.evaluate(() => {
      const el = document.getElementById('motion-actions'), s = getComputedStyle(el);
      const warn = getComputedStyle(document.getElementById('motion-need'));
      return { bg: s.backgroundColor, warnBg: warn.backgroundColor, border: s.borderTopColor, warnBorder: warn.borderTopColor,
               width: el.getBoundingClientRect().width, cards: document.getElementById('motion-cards').getBoundingClientRect().width,
               first: el.firstElementChild.id };
    });
    // ✕ closes it; picking a card brings it back
    await page.click('#btn-motion-actions-close');
    const closed = await bar();
    out.closed = closed.shown;
    out.closedSelected = closed.selected;
    await page.click(card(mine));
    await page.waitForFunction(() => getComputedStyle(document.getElementById('motion-actions')).display !== 'none', { timeout: 60000 });
    out.reopened = (await bar()).shown;
    // the picked card picked again: its mark and its bar go, the preview stays; picked once more, both back
    await page.click(card(mine));
    out.again = await bar();
    await page.click(card(mine));
    await page.waitForFunction(() => getComputedStyle(document.getElementById('motion-actions')).display !== 'none', { timeout: 60000 });
    out.againBack = await bar();

    // 태깅: a designer motion made is 테스트, a code motion 릴리즈; marked from the 태깅 bar (the bar under the cards gives way)
    const stage = (m) => page.$eval(`${card(m)} .stage`, (e) => e.className);
    out.stageBefore = { mine: await stage(mine), idle: await stage('idle') };
    await page.click('#btn-manage-motions');
    out.manageBar = await page.evaluate(() => ({ shown: !document.getElementById('motion-edit-bar').hidden,
      buttons: [...document.querySelectorAll('#motion-edit-bar button')].filter((b) => !b.hidden).map((b) => b.textContent),
      actions: getComputedStyle(document.getElementById('motion-actions')).display !== 'none',
      manage: document.getElementById('btn-manage-motions').textContent,
      pressed: document.getElementById('btn-manage-motions').getAttribute('aria-pressed'),
      head: [document.getElementById('motion-edit-title').textContent, document.getElementById('motion-edit-note').textContent],
      count: document.getElementById('pick-count').textContent }));
    // one box at a time: 휴지통 opened closes 태깅 (its button let go), 태깅 opened again closes 휴지통
    const boxes = () => page.evaluate(() => ({ edit: !document.getElementById('motion-edit-bar').hidden,
      trash: !document.getElementById('motion-trash').hidden,
      pressed: ['btn-pick-motions', 'btn-manage-motions', 'btn-trash'].filter((id) => document.getElementById(id).getAttribute('aria-pressed') === 'true') }));
    await page.click('#btn-trash');
    out.trashOverTag = await boxes();
    out.trashHead = await page.$eval('#motion-trash .tool-head', (e) => e.firstElementChild.textContent);
    await page.click('#btn-manage-motions');
    out.tagOverTrash = await boxes();
    await page.click(card(mine));
    await page.click('#btn-mark-release');
    await page.waitForFunction((m) => document.querySelector(`#motion-cards .card[data-motion="${m}"] .stage.release`), { timeout: 60000 }, mine);
    out.markedToast = await toastText();
    await page.click('#btn-mark-test');
    await page.waitForFunction((m) => document.querySelector(`#motion-cards .card[data-motion="${m}"] .stage.test`), { timeout: 60000 }, mine);
    await page.click('#btn-manage-motions');
    await page.waitForFunction(() => getComputedStyle(document.getElementById('motion-actions')).display !== 'none', { timeout: 60000 });
    out.stageAfter = await stage(mine);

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
    // the maker holds that motion while no draft is shown (the base as it is, on this avatar), not played by itself; ▶ plays it
    await page.waitForFunction(() => document.querySelector('#frame .layer svg') &&
      /베이스 .* · \d/.test(document.getElementById('create-status').textContent), { timeout: 120000 });
    const held = await page.evaluate(() => ({ playing: createPlaying, paused: $("frame")._anims[0].isPaused,
      button: document.getElementById('btn-play').textContent }));
    await page.click('#btn-play');
    await page.waitForFunction(() => createPlaying, { timeout: 10000 });
    out.editPlays = await page.evaluate((h) => ({ held: h, playing: createPlaying, paused: $("frame")._anims[0].isPaused,
      status: document.getElementById('create-status').textContent, layers: document.querySelectorAll('#frame .layer svg').length }), held);
    await page.click('#btn-create-back');
    await page.waitForSelector(card(mine));
    // the '+' card lets the pick go: the maker anew (no base), and back in the tab idle is picked with its bar closed
    await page.click(card(mine));
    await page.waitForFunction((m) => rigMotion === m, { timeout: 60000 }, mine);
    await page.click('#motion-cards .card.new-motion');
    out.plusMaker = await page.evaluate(() => ({ mode, base: document.getElementById('create-base').value }));
    await page.click('#btn-create-back');
    await page.waitForSelector(card(mine));
    out.plusBack = await bar();
    await page.click(card('idle'));  // (a card picked again: the bar back for what follows)
    await page.waitForFunction(() => getComputedStyle(document.getElementById('motion-actions')).display !== 'none', { timeout: 60000 });

    // 선택 hides the bar (and gives it back); its bar: the count, 생성 · Lottie 내보내기 · 초기화 together
    await page.click('#btn-pick-motions');
    out.manage = { bar: await bar(), del: await page.$eval('#btn-del-picked', (e) => ({ text: e.textContent, title: e.title })),
                   buttons: await page.evaluate(() => ['btn-gen-picked', 'btn-export-picked', 'btn-del-picked']
                     .map((id) => { const b = document.getElementById(id); return [b.textContent, b.hidden]; })),
                   label: await page.$eval('#btn-pick-motions', (e) => e.textContent), count: await page.$eval('#pick-count', (e) => e.textContent),
                   pressed: await page.$eval('#btn-pick-motions', (e) => e.getAttribute('aria-pressed')),
                   title: await page.$eval('#motion-edit-title', (e) => e.textContent) };
    await page.click(card('idle'));  // (a pick, not a choice)
    out.manage.picked = await page.evaluate(() => {
      const text = (id) => document.getElementById(id).textContent;
      return { count: text('pick-count'), gen: text('btn-gen-picked'), export: text('btn-export-picked'), del: text('btn-del-picked') };
    });
    await page.click('#btn-motion-edit-close');  // (its 닫기: as the button pressed again)
    out.manageClosed = { shown: (await bar()).shown, label: await page.$eval('#btn-pick-motions', (e) => e.textContent),
                         checked: await page.evaluate(() => rigChecked.size) };

    // delete the designer motion that is the picked one (and in the checks): to the trash
    await page.click(card(mine));
    await page.waitForFunction((m) => rigMotion === m && document.getElementById('frame-label').textContent === '0.0초',
      { timeout: 60000 }, mine);
    await page.evaluate((m) => { rigChecked.add(m); }, mine);
    await page.click('#btn-motion-trash');
    await page.waitForFunction((m) => !document.querySelector(`#motion-cards .card[data-motion="${m}"]`) && rigMotion === 'idle',
      { timeout: 60000 }, mine);
    await page.waitForFunction(() => document.getElementById('btn-trash').textContent === '휴지통 (1)', { timeout: 20000 });
    out.deleted = { state: await page.evaluate((m) => ({ rigMotion, checked: rigChecked.has(m) }), mine),
                    bar: await bar(), toast: await toastText(), trash: await trash() };
    await page.click('#btn-trash');
    out.trashOpen = await trash();
    out.trashStamp = await page.$eval('#motion-trash li', (li) => /\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(li.textContent));
    out.trashNames = await page.$eval('#motion-trash li', (li) => li.textContent);

    // the trash cannot be read (the ask fails): the count stays, the open panel says so and not that it is empty; asked again
    // when it can, the list is back
    out.trashFails = await page.evaluate(async () => {
      const real = fetchJson, box = document.getElementById('motion-trash');
      const snap = () => ({ button: document.getElementById('btn-trash').textContent, text: box.textContent,
                            rows: box.querySelectorAll('li').length, bad: box.classList.contains('bad') });
      fetchJson = async (url, opts) => {
        if (url === 'api/user-motions' && JSON.parse(opts.body).action === 'trashed') throw new Error('연결이 끊겼습니다');
        return real(url, opts);
      };
      try { await refreshTrash(); } finally { fetchJson = real; }
      const failed = snap();
      await refreshTrash();
      return { failed, again: snap() };
    });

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

    // the page's one-line question: with a limit the input holds no more than that (and a longer default is cut), the next
    // question has none again; a pasted text longer than the limit is cut by the input itself
    out.ask = await page.evaluate(async () => {
      const input = document.getElementById('ask-input'), attr = () => input.getAttribute('maxlength');
      const limited = askText('가', 'x'.repeat(60), { maxLength: 40 });
      const first = { max: attr(), length: input.value.length, shown: !document.getElementById('ask').hidden };
      document.getElementById('ask-cancel').click();
      const cancelled = await limited;
      const free = askText('나', 'y'.repeat(60));
      const second = { max: attr(), length: input.value.length };
      document.getElementById('ask-cancel').click();
      await free;
      return { first, cancelled, second, after: attr(), hidden: document.getElementById('ask').hidden };
    });

    // 내보내기's notices (noteSaved): stacked at the bottom right, the newest on top, five at most (the oldest gone), the
    // words escaped; ✕ closes one and asks nothing, a press asks the server to show it in the Finder and the bar goes, a
    // Finder that cannot be opened is said and the bar goes all the same
    out.notes = await page.evaluate(async () => {
      const real = fetchJson, asked = [];
      let fails = false;
      fetchJson = async (url, opts) => {
        if (url !== 'api/export/reveal') return real(url, opts);
        asked.push(JSON.parse(opts.body));
        if (fails) throw new Error('output/2026-11-17_09이(가) 없습니다');
        return { revealed: JSON.parse(opts.body).path };
      };
      try {
        const list = document.getElementById('notes'), paths = () => [...list.querySelectorAll('.note-path')].map((e) => e.textContent);
        for (let i = 1; i <= 6; i++) noteSaved(i === 6 ? '<b>GIF</b>를 저장했습니다' : 'Lottie를 저장했습니다', `output/2026-11-17_0${i}`);
        const style = getComputedStyle(list), bars = [...list.querySelectorAll('.note-bar')];
        const box = list.getBoundingClientRect();
        const stacked = { paths: paths(), position: style.position, direction: style.flexDirection,
                          right: Math.round(innerWidth - box.right), bottom: Math.round(innerHeight - box.bottom),
                          newestOnTop: bars[4].getBoundingClientRect().bottom <= bars[3].getBoundingClientRect().top,
                          escaped: bars[4].querySelector('b').innerHTML, hint: bars[0].querySelector('.note-hint').textContent };
        bars[0].querySelector('.note-x').click();
        const closed = { paths: paths(), asked: asked.length };
        bars[4].querySelector('.note-open').click();
        await new Promise((r) => setTimeout(r, 50));
        const opened = { paths: paths(), asked: asked.slice() };
        fails = true;
        bars[3].querySelector('.note-open').click();
        await new Promise((r) => setTimeout(r, 50));
        const failed = { paths: paths(), toast: document.getElementById('toast').textContent };
        list.replaceChildren();
        return { stacked, closed, opened, failed };
      } finally {
        fetchJson = real;
      }
    });

    // the page's yes or no (askYes): the buttons' own words, the text as written with its line breaks, the focus on the
    // cancel; the ok answers yes, the cancel, Esc and a click outside no, and the box is hidden after each
    out.askYes = await page.evaluate(async () => {
      const q = (id) => document.getElementById(id), box = q('ask-yes');
      const first = askYes('제목', '첫 줄\n둘째 줄', { ok: '다시 하기', cancel: '취소' });
      const shown = { shown: !box.hidden, title: q('ask-yes-title').textContent, text: q('ask-yes-text').textContent,
                      ok: q('ask-yes-ok').textContent, cancel: q('ask-yes-cancel').textContent,
                      focus: document.activeElement && document.activeElement.id,
                      breaks: getComputedStyle(q('ask-yes-text')).whiteSpace };
      q('ask-yes-cancel').click();
      const cancelled = await first;
      const yes = askYes('가', '나', { ok: '다시 하기', cancel: '취소' });
      q('ask-yes-ok').click();
      const said = await yes;
      const esc = askYes('가', '나');
      const plain = { ok: q('ask-yes-ok').textContent, cancel: q('ask-yes-cancel').textContent };
      box.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      const escaped = await esc;
      const outside = askYes('가', '나');
      box.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
      const clicked = await outside;
      return { ...shown, cancelled, said, plain, escaped, clicked, hidden: box.hidden };
    });

    // the words of the server's delete jobs: a 초기화 (deleteMotions) says 초기화, the pieces removed after a trash (trashMotion
    // polls the job it was given, untagged) say 삭제. The server's job and its polls are stubbed (the store is not touched).
    const deleteJob = (reset, final) => page.evaluate(async (reset, final) => {
      const real = fetchJson, realConfirm = window.confirm, texts = [];
      let polls = 0;
      const job = (fields) => ({ id: 'jx', label: '아바타', action: 'delete', state: 'running', done: 0, total: 2, message: '시작', created: 0, ...fields });
      fetchJson = async (url, opts) => {
        if (url === 'api/jobs') return job({});
        if (url === 'api/jobs/jx') {
          texts.push(document.getElementById('motion-need-text').textContent);
          polls += 1;
          return polls < 2 ? job({ done: 1, message: '아이템 1/2' }) : job({ done: 2, ...final });
        }
        return real(url, opts);
      };
      window.confirm = () => true;
      document.getElementById('toast').textContent = '';
      try {
        if (reset) deleteMotions(['idle']);
        else { rigJob = job({}); pollJob('jx'); }  // (as trashMotion hands the job the server gave)
        for (;;) {
          await new Promise((r) => setTimeout(r, 50));
          const toast = document.getElementById('toast').textContent;
          if (polls >= 2 && !jobBusy() && toast) return { texts, toast, tagged: rigJob.reset === true };
        }
      } finally { fetchJson = real; window.confirm = realConfirm; }
    }, reset, final);
    const done = { state: 'done', message: '삭제 완료 (파일 3개)' }, failed = { state: 'failed', message: '실패: 디스크 오류' };
    out.jobWords = { reset: await deleteJob(true, done), trash: await deleteJob(false, done),
                     resetFailed: await deleteJob(true, failed), trashFailed: await deleteJob(false, failed) };
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
