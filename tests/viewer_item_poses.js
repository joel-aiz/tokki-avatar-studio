// node viewer_item_poses.js <server> [<a folder for pictures>]: a catalog's outfit in every pose, its memos (catalog/studio/drafts.js), for test_outfit_drafts.py.
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const [server, shots] = process.argv.slice(2);
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true });
  try {
    const page = await browser.newPage(), errors = [], out = { errors };
    await page.setViewport({ width: 1400, height: 1000 });
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(server, { waitUntil: 'networkidle2' });
    const shot = (name) => shots && page.screenshot({ path: `${shots}/${name}.png` });
    const tab = (row, text) => page.evaluate((row, text) => [...document.querySelectorAll(`#${row} button`)].find((b) => b.textContent === text).click(), row, text);
    const cell = (id, act) => page.evaluate((id, act) => {
      const c = [...document.querySelectorAll('#grid .cell')].find((x) => x.querySelector('.name')?.textContent === id);
      if (act === 'pick') c.click(); else if (act === 'open') c.querySelector('.cell-open').click();
      return act ? null : { opens: !!c.querySelector('.cell-open'), memo: [...c.querySelectorAll('.badge')].map((b) => b.textContent).find((t) => t.startsWith('메모')) ?? null };
    }, id, act);
    const posesOf = async () => {
      const f = await (await page.$('#draft-frame')).contentFrame();
      await f.waitForFunction(() => document.querySelectorAll('#draftView figure').length === 11, { timeout: 30000 });
      return f;
    };
    // 의상 조정: shown for a top, a bottom and a one-piece outfit, its own part alone; the outfit looked at cannot be taken off
    const own = (frame) => frame.evaluate(() => { const nav = document.querySelector('#labNav [data-pane="outfit"]'), was = document.querySelector('#labNav [aria-pressed="true"]');
      nav.click(); const of = [...document.querySelectorAll('#labPane [data-of]')].filter((e) => e.checkVisibility()).map((e) => e.dataset.of), shown = nav.checkVisibility(); was.click();
      return { shown, of, fixed: ['outfitSetup', 'outfitV2', 'outfitV2Bottom', 'outfitShoes', 'outfitSocks'].filter((i) => document.getElementById(i).disabled) }; });
    // as it opens, before any tab is pressed: its own menu's tabs alone, and what the tab is for
    out.opened = await page.evaluate(() => ({ tabs: [...document.querySelectorAll('#modes button')].filter((b) => b.checkVisibility()).map((b) => b.dataset.mode),
      menu: document.querySelector('#menus [aria-current="true"]')?.dataset.menu, note: !!document.getElementById('tab-note').textContent }));
    await tab('tabs', '의상');
    // the kinds down the side, those under the one open right after it; the items start by the top of the page
    out.kinds = await page.evaluate(() => { const at = document.getElementById('grid').getBoundingClientRect(), side = document.getElementById('tabs').getBoundingClientRect();
      return { after: document.getElementById('subtabs').previousElementSibling.textContent, under: [...document.querySelectorAll('#subtabs button')].map((b) => b.textContent),
        count: +document.querySelector('#subtabs [aria-pressed="true"]').dataset.count > 30, beside: side.right <= at.left && at.top < 130,
        across: getComputedStyle(document.querySelector('#grid .grid')).gridTemplateColumns.split(' ').length }; });
    // a tab left before its answers come: the next one's list stays
    out.quick = await page.evaluate(async () => {
      const press = (row, t) => [...document.querySelectorAll(`#${row} button`)].find((b) => b.textContent === t).click();
      adjusted = { stale: { fit: [], pieces: 0 } }; itemMemos = { stale: 1 };  // (so that the answers draw the list again)
      press('subtabs', '하의'); press('subtabs', '신발');
      await new Promise((ok) => setTimeout(ok, 1500));
      return [...document.querySelectorAll('#grid .cell .name')].some((n) => n.textContent === 'shoes001');
    });
    for (const [name, id] of [['상의', 'top001'], ['신발', 'shoes001'], ['양말', 'socks001'], ['셋업', 'setup011'], ['스페셜', 'spitem001']]) {
      await tab(/셋업|스페셜/.test(name) ? 'tabs' : 'subtabs', name);
      await page.waitForFunction((id) => [...document.querySelectorAll('#grid .cell .name')].some((n) => n.textContent === id), {}, id);
      const got = out[id] = { before: await cell(id), upload: !!(await page.$('#grid .cell.upload')) };
      await cell(id, 'pick');
      await page.waitForFunction(() => document.querySelector('#grid .cell.selected .cell-open'));
      await shot(`${id}-list`);
      await cell(id, 'open');
      let frame = await posesOf();
      got.head = await frame.evaluate(() => ({ heads: [...document.querySelectorAll('#draftView h3')].map((h) => h.textContent), picker: document.getElementById('draftWith').checkVisibility(),
        drawn: [...document.querySelectorAll('#draftView figure svg')].filter((s) => s.querySelector('[data-v2],[data-shoe],[data-sock]') || (special() && s.innerHTML.includes(special().body.match(/ d="([^"]{20,60})/)[1]))).length }));
      got.bar = await page.evaluate(() => ({ title: document.getElementById('draft-title').textContent, about: document.getElementById('draft-about').textContent,
        shown: ['btn-draft-trash', 'btn-draft-confirm', 'btn-draft-upload', 'draft-state', 'draft-done', 'draft-versions'].filter((i) => !document.getElementById(i).hidden) }));
      await frame.click('[data-cell="1"]');
      got.large = await frame.evaluate(() => ['draftOk', 'draftFix', 'draftAi'].map((id) => document.getElementById(id).hidden));
      await frame.type('#draftMemo', '소매를 <b>봐 주세요');
      await frame.click('#draftMemoSave');
      await page.waitForFunction(() => !document.getElementById('btn-draft-memos').hidden);
      await shot(`${id}-large`);
      if (/^(shoes|socks|spitem)/.test(id)) {  // (drawn whole: worn in the moves, no pieces to mend)
        await page.evaluate(() => document.querySelectorAll('#draft-view button')[1].click());
        await page.waitForFunction(() => { try { return document.querySelector('#draft-frame').contentWindow.eval('document.body.classList.contains("draft-whole")'); } catch { return false; } }, { timeout: 30000 });
        frame = await (await page.$('#draft-frame')).contentFrame();
        got.fix = await frame.evaluate(() => ({ shoes: document.getElementById('outfitShoes').value, socks: document.getElementById('outfitSocks').value, whole: document.getElementById('outfitSetup').value,
          pieces: document.querySelector('#labNav [data-pane="parts"]').checkVisibility() }));
      } else {
      // 여기서 고치기: worn whole in the piece editor, which saves as the catalog's outfits' do
      await frame.click('#draftFix');
      await page.waitForFunction(() => { try { return document.querySelector('#draft-frame').contentWindow.eval('!!window.partsEdit && document.body.classList.contains("draft-moves")'); } catch { return false; } }, { timeout: 30000 });
      frame = await (await page.$('#draft-frame')).contentFrame();
      await frame.waitForFunction(() => !document.getElementById('peSaved').textContent.includes('보기만') && document.querySelector('#labNav button[data-pane="parts"]').getAttribute('aria-pressed') !== 'false');
      got.fix = await frame.evaluate(() => ({ item: window.partsEdit.item(), top: document.getElementById('outfitV2').value, shoes: document.getElementById('outfitShoes').value }));
      }
      got.own = await own(frame);
      await shot(`${id}-fix`);
      await page.click('#btn-draft-back');
      await page.waitForFunction((id) => [...document.querySelectorAll('#grid .cell')].find((c) => c.querySelector('.name')?.textContent === id)?.textContent.includes('메모 1'), {}, id);
      got.after = await cell(id);
    }
    // saved there, drawn so in 포즈별 보기 (the page itself was built before). The save is answered here: the server's writes the repository's file
    let fits = null;
    await page.setRequestInterception(true);
    page.on('request', (r) => {
      if (!r.url().endsWith('/api/rig-test/top-fits')) return r.continue();
      if (r.method() === 'PUT') { const { item, fit } = JSON.parse(r.postData()); fits = { [item]: fit }; }
      r.respond({ contentType: 'application/json', body: JSON.stringify({ saved: fits || {}, canSave: true }) });
    });
    await tab('tabs', '의상'); await tab('subtabs', '상의');
    await cell('top009', 'pick'); await page.waitForFunction(() => document.querySelector('#grid .cell.selected .cell-open')); await cell('top009', 'open');
    const first = () => document.querySelector('#draftView figure svg').innerHTML;
    let f = await posesOf(); await new Promise((ok) => setTimeout(ok, 800)); const before = await f.evaluate(first);
    const view = (i) => page.evaluate((i) => document.querySelectorAll('#draft-view button')[i].click(), i);
    await view(1);
    await page.waitForFunction(() => { try { return document.querySelector('#draft-frame').contentWindow.eval('document.body.classList.contains("draft-moves")'); } catch { return false; } }, { timeout: 30000 });
    f = await (await page.$('#draft-frame')).contentFrame();
    await f.click('#labNav [data-pane="outfit"]');
    await f.waitForFunction(() => !document.getElementById('fitSaved').textContent.includes('보기만'));
    await f.select('#topLength', 'tuck');
    await f.waitForFunction(() => document.getElementById('fitSaved').textContent === '이 상의에 저장됨');
    await view(0); f = await posesOf(); await new Promise((ok) => setTimeout(ok, 800));
    out.fitted = (await f.evaluate(first)) !== before;
    console.log(JSON.stringify(out));
  } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
