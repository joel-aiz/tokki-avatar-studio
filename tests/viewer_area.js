// The maker's 「사용자 설정」 in a real page: turn it on, drag on the preview over the avatar drawn at rest (its item
// layers carry z-indexes in the hundreds), and print what the pointer met and the box kept. With `mark` after the url,
// a mark is picked under the base first: what the overlay drew of it and whether it took the pointer, then the box
// drawn starting on it, and where the mark is drawn in the box. With `scope`, 고칠 범위's list is used first: the parts'
// boxes over the preview, the list ticked and cleared, 박스 표시 off and on.
// With `brief`, a 지시서 card is opened on a brief (no AI asked) and used as a designer would: its chips named as the
// server names them, a cell typed in and Tab (the focus goes on, the card is not drawn again), a graphic's cells
// emptied and filled (why 이대로 만들기 cannot go, over it), 「이 항목은 빼고 만들기」 ticked, a group folded (kept folded
// through a chip pressed), a step's edge dragged.
// usage: node tests/viewer_area.js <viewer url> [mark|scope|brief]
const puppeteer = require('../tools/node_modules/puppeteer-core');

// the card of the brief scenario (out: what it saw)
async function briefCard(page, out) {
  await page.waitForFunction(() => !!createChoices, { timeout: 60000 });
  await page.evaluate(() => {
    const brief = { parts: [], frames: 60, action: "기뻐서 깡충", feeling: null, rows: { body: ["g_hop"], mouth: ["smile"] },
      graphics: [{ name: "flame", what: "불꽃", kind: "effect", anchor: "top", at: [0, 0], box: [-1, -3, 1, 0], size: "mark",
                   move: "rise", count: 1, from: 20, to: 60 }],
      steps: [{ name: "준비", from: 0, to: 20, ease: "smooth", does: { mouth: "웃음 들어옴", body: "웅크림" } },
              { name: "뛰기", from: 20, to: 60, ease: "snap", does: { body: "깡충", "graphic:flame": "솟음" } }],
      repeat: null, extra: "", impossible: [{ asked: "다리를 굽혔다 편다", why: "다리는 움직일 수 없음" }], note: "" };
    openBrief({ brief, fixes: [], usage: null, mode: "fake", face: createAreaFace?.face ?? null, fresh: ["flame"] },
              { request: "기뻐서 깡충", base: "", style: "reuse", continuing: null, mark: "", scope: { mode: "all", parts: [] } });
  });
  const seen = () => page.evaluate(() => {
    const card = document.getElementById('create-brief'), line = card.querySelector('.brief-block');
    const make = card.querySelector('button[data-act="make"]');
    return { block: line.hidden ? "" : line.textContent, makeOff: make.disabled, connection: createBlocked(),
             focus: document.activeElement?.dataset?.target || document.activeElement?.dataset?.act || '',
             unseen: !card.querySelector('[data-unseen="flame"]').hidden,
             faceOpen: card.querySelector('details[data-group="face"]').open };
  });
  out.chips = await page.$$eval('#create-brief [data-act="chip"][data-row="mouth"]', (bs) => bs.map((b) => b.textContent));
  out.also = await page.$eval('#create-brief .brief-row[data-row="body"]', (el) => el.textContent);
  out.start = await seen();
  // a cell typed in, then Tab: kept, marked, the focus on the next cell
  await page.click('#create-brief input[data-act="step-does"][data-step="0"][data-target="mouth"]');
  await page.keyboard.press('End');
  await page.keyboard.type(' 크게');
  await page.keyboard.press('Tab');
  out.typed = { ...(await seen()), cell: await page.evaluate(() => createBrief.brief.steps[0].does.mouth),
                marked: await page.$eval('#create-brief [data-field="cell|0|mouth"]', (td) => td.classList.contains('changed')) };
  // the graphic's only cell emptied: shown in no step; filled again
  const flame = '#create-brief input[data-act="step-does"][data-step="1"][data-target="graphic:flame"]';
  await page.click(flame);
  await page.$eval(flame, (el) => el.select());
  await page.keyboard.press('Backspace');
  await page.keyboard.press('Tab');
  out.emptied = await seen();
  await page.click(flame);
  await page.keyboard.type('솟음');
  await page.keyboard.press('Tab');
  out.filled = await seen();
  // the asks left out
  await page.click('#create-brief input[data-act="impossible-ok"]');
  out.ticked = { ...(await seen()), ignore: await page.evaluate(() => createBrief.ignoreImpossible) };
  // the face's group folded; a chip of the body pressed (the card drawn again): still folded
  await page.click('#create-brief details[data-group="face"] > summary');
  await page.click('#create-brief [data-act="chip"][data-row="body"]');
  out.folded = { ...(await seen()), rows: await page.evaluate(() => createBrief.brief.rows) };
  // the edge between the two steps dragged to the right
  const edge = await page.$eval('#create-brief .brief-step-edge', (el) => {
    el.scrollIntoView({ block: "center" });
    const b = el.getBoundingClientRect(), s = el.parentElement.getBoundingClientRect();
    return [b.left + b.width / 2, b.top + b.height / 2, s.width];
  });
  await page.mouse.move(edge[0], edge[1]);
  await page.mouse.down();
  await page.mouse.move(edge[0] + edge[2] * 0.25, edge[1], { steps: 5 });
  await page.mouse.up();
  out.dragged = await page.evaluate(() => ({ steps: createBrief.brief.steps.map((s) => [s.from, s.to]),
    flame: [createBrief.brief.graphics[0].from, createBrief.brief.graphics[0].to],
    focus: document.activeElement?.classList.contains('brief-step-edge') }));
  // a step's name typed, then Tab: the strip says it (the card not drawn again)
  await page.click('#create-brief input[data-act="step-name"][data-step="0"]');
  await page.keyboard.press('End');
  await page.keyboard.type('중');
  await page.keyboard.press('Tab');
  out.named = await page.$eval('#create-brief .brief-step-seg', (el) => el.textContent);
  // the card fits its column: nothing in it scrolled sideways (the steps one under another, no wide table)
  out.fits = await page.evaluate(() => {
    const card = document.getElementById('create-brief'), right = card.getBoundingClientRect().right;
    const inside = [...card.querySelectorAll('.brief-step, .brief-step-head, .brief-cell, .brief-cell input, .brief-row')]
      .every((el) => el.getBoundingClientRect().right <= right + 1);
    return { inside, width: Math.round(card.getBoundingClientRect().width), scroll: card.scrollWidth <= card.clientWidth + 1 };
  });
}

(async () => {
  const [url, how] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1400, height: 1000 });
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    await page.evaluate(() => setMode('create'));
    await page.waitForSelector('#create-scope [data-area]');
    const out = { errors };
    // the mark drawn: its group's box on the screen, its shapes, and what the pointer meets over it
    const markSeen = () => page.evaluate(() => {
      const g = document.querySelector('#brief-overlay .mark-pick');
      if (!g) return null;
      const b = g.getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2;
      return { box: [b.left, b.top, b.width, b.height], shapes: g.querySelectorAll('path, circle, ellipse').length,
               over: !!document.elementFromPoint(x, y)?.closest('#brief-overlay') };
    });
    if (how === 'mark') {
      await page.waitForFunction(() => document.querySelectorAll('#create-mark option').length > 1, { timeout: 60000 });
      out.options = await page.$$eval('#create-mark option', (os) => os.map((o) => o.value));
      await page.select('#create-mark', 'anger');
      await page.waitForFunction(() => !!document.querySelector('#brief-overlay .mark-pick'), { timeout: 60000 });
      out.mark = await markSeen();
      out.chip = await page.$eval('#create-scope', (el) => !!el.querySelector('[data-part^="graphic:"]'));
    }
    if (how === 'scope') {
      // 고칠 범위's list: the parts' boxes over the preview (all ticked), the list opened by its button, 전체 선택 clearing
      // them all (the makes stopped), one part ticked, a press outside closing it, 박스 표시 hiding the boxes
      const seen = () => page.evaluate(() => ({
        rects: document.querySelectorAll('#brief-overlay .scope-rect').length,
        names: [...document.querySelectorAll('#brief-overlay .scope-name')].map((t) => t.textContent),
        hidden: document.getElementById('brief-overlay').hidden,
        open: !document.getElementById('create-scope-menu').hidden,
        summary: document.querySelector('.create-scope-summary').textContent,
        // (stopped for want of a scope: said under the list; the buttons may be off for the connection too, in a test)
        stopped: [createScopeEmpty(), !!document.querySelector('#create-scope .create-scope-none')],
        focus: document.activeElement?.dataset?.part || document.activeElement?.dataset?.scope || '',
      }));
      await page.waitForFunction(() => document.querySelectorAll('#brief-overlay .scope-rect').length > 0, { timeout: 60000 });
      out.all = await seen();
      await page.click('.create-scope-toggle');
      out.opened = await seen();
      await page.click('#create-scope input[data-scope="all"]');
      out.none = await seen();
      await page.click('#create-scope input[data-part="mouth"]');
      out.mouth = await seen();
      await page.mouse.click(5, 990);
      out.closed = await seen();
      await page.click('#btn-create-boxes');
      out.boxesOff = await seen();
      await page.click('#btn-create-boxes');
      out.boxesOn = await seen();
      await page.click('.create-scope-toggle');
      await page.click('#create-scope input[data-scope="all"]');
      out.allAgain = await seen();
      await page.keyboard.press('Escape');
      out.escaped = await seen();
    }
    if (how === 'brief') {
      await briefCard(page, out);
      process.stdout.write(JSON.stringify(out));
      return;
    }
    await page.click('#create-scope [data-area]');
    await page.waitForFunction(() => !document.getElementById('brief-overlay').hidden && !!createAreaFace, { timeout: 60000 });
    const r = await page.$eval('#brief-overlay', (el) => { const b = el.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; });
    // (with a mark, the drag starts on it: it must not keep the box from being drawn)
    const at = out.mark ? [out.mark.box[0] + out.mark.box[2] / 2, out.mark.box[1] + out.mark.box[3] / 2]
      : [r[0] + r[2] * 0.3, r[1] + r[3] * 0.2];
    out.met = await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.closest('#brief-overlay'), at);
    const to = [Math.min(at[0] + r[2] * 0.25, r[0] + r[2] - 2), Math.min(at[1] + r[3] * 0.15, r[1] + r[3] - 2)];
    await page.mouse.move(at[0], at[1]);
    await page.mouse.down();
    await page.mouse.move((at[0] + to[0]) / 2, (at[1] + to[1]) / 2, { steps: 5 });
    await page.mouse.move(to[0], to[1], { steps: 5 });
    await page.mouse.up();
    out.box = await page.evaluate(() => createAreaBox);
    out.drawn = [at[0], at[1], to[0], to[1]];
    if (out.mark) out.inBox = await markSeen();
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
