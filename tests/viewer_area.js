// The maker's 「사용자 설정」 in a real page: turn it on, drag on the preview over the avatar drawn at rest (its item
// layers carry z-indexes in the hundreds), and print what the pointer met and the box kept. With `mark` after the url,
// a mark is picked under the base first: what the overlay drew of it and whether it took the pointer, then the box
// drawn starting on it, and where the mark is drawn in the box. With `scope`, 고칠 범위's list is used first: the parts'
// boxes over the preview, the list ticked and cleared, 박스 표시 off and on.
// With `plan`, a 연출안 card is opened on a plan (no AI asked) and used as a designer would: a comment typed and Tab (the
// focus goes on, the card is not drawn again, 「다시 다듬기」 counts it), a shape candidate picked (its picture the
// page's data URL, drawn; the focus kept on it; the comment box still open after the card is drawn again), a way that
// adds a graphic picked (why 이대로 만들기 cannot go, over it) and another, another flow, and the card fitting its column;
// an item's title row pressed folds and opens it, and 「모션 재생」 stands right above 「이 모션으로 저장」 as wide as it.
// usage: node tests/viewer_area.js <viewer url> [mark|scope|plan]
const puppeteer = require('../tools/node_modules/puppeteer-core');

// the card of the plan scenario (out: what it saw)
async function planCard(page, out) {
  await page.waitForFunction(() => !!createAreaFace, { timeout: 60000 });
  await page.evaluate(() => {
    const svg = (fill) => "data:image/svg+xml;base64," + btoa(`<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40">` +
      `<path d="M10 40L20 0L30 40Z" fill="${fill}"/></svg>`);
    const stage = (name, about, from, to) => ({ name, about, from, to, ease: "smooth" });
    const item = (id, kind, title, more = {}) => ({ id, kind, title, summary: `${title}이(가) 움직입니다. 아주 긴 문장으로 칸의 폭을 ` +
      `넘겨 보아도 칸 안에서 줄을 바꿔 보여야 합니다.`, details: [`${title}의 움직임을 풀어 쓴 문장입니다.`],
      source: { motion: null, text: "「놀람」 모션처럼 한순간에 바뀌는 빠른 전환을 씁니다" }, base: false, parts: [], options: null,
      graphic: null, offer_mark: null, removed: false, comment: "", revised: false, ...more });
    const piece = (x) => ({ pivot: [x, 0], shapes: [{ type: "path", d: `M${x - 1} 0L${x} -4L${x + 1} 0Z`, fill: "#F2463A", opacity: 1 }] });
    const plan = { read: "화가 꾹 참아지다가 머리 위로 불꽃이 터지는 모션으로 읽었습니다.", frames: 60,
      stages: [stage("참음", "힘이 들어갑니다.", 0, 12), stage("폭발", "터집니다.", 12, 18), stage("활활", "탑니다.", 18, 48),
               stage("가라앉음", "돌아옵니다.", 48, 60)],
      flows: [{ id: "burst", label: "처음부터 활활", about: "폭발 없이 시작부터 탑니다.",
                stages: [stage("활활", "처음부터 탑니다.", 0, 45), stage("꺼짐", "꺼집니다.", 45, 60)] }],
      items: [item("flow", "flow", "흐름", { details: [] }),
              item("body", "body", "몸 · 팔", { parts: ["body"], options: { multi: true, list: [
                { id: "jump", label: "폭발 때 들썩", about: "폭발 순간 몸이 한 번 위로 튀었다 내려옵니다. 「놀람」의 점프보다 작게.", on: true },
                { id: "shake", label: "계속 떨림", about: "활활 타는 동안 몸이 잘게 떱니다.", on: false }] } }),
              item("fire", "graphic", "로켓 불꽃", { parts: ["graphic:rocketfire"], graphic: "rocketfire" })],
      graphics: [{ name: "rocketfire", what: "머리 위로 솟구치는 불꽃", kind: "effect", anchor: "top", at: [0, 0], box: [-3, -9, 3, 0.5],
                   size: "mark", move: "rise", count: 3, stages: [1, 3], picked: 0,
                   candidates: [{ label: "세 갈래", about: "가운데가 높은 세 갈래 불꽃", pieces: [piece(-2), piece(0), piece(2)] },
                                { label: "한 줄기", about: "곧게 뻗는 한 줄기", pieces: [piece(0)] },
                                { label: "두 갈래", about: "양쪽으로 갈라지는 불꽃", pieces: [piece(-1.5), piece(1.5)] }] }],
      asks: [{ asked: "몸 주변에 큰 불꽃이 일렁임", why: "그림 하나가 몸 전체를 감쌀 만큼 크게 그려지지 않습니다.",
               ways: [{ id: "two_sides", label: "몸 양옆에 불꽃 두 개", about: "왼쪽·오른쪽에 불꽃을 하나씩 그립니다.", adds: true },
                      { id: "skip", label: "빼고 만들기", about: "이 요청은 빼고 나머지를 만듭니다", adds: false }], picked: null }] };
    openPlan({ plan, fixes: [], usage: null, mode: "fake", face: createAreaFace?.face ?? null, fresh: ["rocketfire"],
               checks: { rocketfire: ["「머리 위로 솟구치는 불꽃」의 영역이 화면 밖으로 넘칩니다"] },
               candidates: { rocketfire: [svg("#F2463A"), svg("#FFC928"), svg("#4F8BF5")] } },
             { request: "불꽃", base: "", style: "reuse", continuing: null, mark: "", scope: { mode: "all", parts: [] } });
  });
  const seen = () => page.evaluate(() => {
    const card = document.getElementById('create-plan'), line = card.querySelector('.plan-block');
    const make = card.querySelector('button[data-act="make"]'), el = document.activeElement;
    return { block: line.hidden ? "" : line.textContent, makeOff: make.disabled, connection: createBlocked(),
             focus: el?.dataset?.act ? `${el.dataset.act}${el.dataset.item ? ":" + el.dataset.item : ""}` : '',
             refine: card.querySelector('button[data-act="refine"]').textContent,
             open: !!card.querySelector('textarea[data-item="fire"]') };
  });
  out.start = await seen();
  // the fire's 💬 opened (the box takes the focus), a comment typed, then Tab: kept, counted, the focus on the box's 지우기
  await page.click('#create-plan button[data-act="comment-open"][data-item="fire"]');
  await page.keyboard.type('불꽃 끝이 더 뾰족하게');
  await page.keyboard.press('Tab');
  out.typed = { ...(await seen()), comment: await page.evaluate(() => createPlan.plan.items[2].comment),
                link: await page.$eval('#create-plan button[data-act="comment-open"][data-item="fire"]', (b) => b.textContent) };
  // the second shape picked: kept, its box lit, the focus kept on it through the card drawn again, the comment box open
  await page.click('#create-plan input[data-act="shape"][data-k="1"]');
  out.shape = { ...(await seen()), picked: await page.evaluate(() => createPlan.plan.graphics[0].picked),
                on: await page.$$eval('#create-plan .plan-shape', (ls) => ls.map((l) => l.classList.contains('on'))),
                comment: await page.$eval('#create-plan textarea[data-item="fire"]', (t) => t.value),
                pictures: await page.$$eval('#create-plan .plan-shape img', (is) => is.map((i) => i.complete && i.naturalWidth > 0)) };
  // a way that adds a graphic: 이대로 만들기 stopped, said over it; the other way: it can go
  await page.click('#create-plan input[data-act="way"][data-way="two_sides"]');
  out.adds = { ...(await seen()), need: await page.$$eval('#create-plan .plan-need', (ns) => ns.length) };
  await page.click('#create-plan input[data-act="way"][data-way="skip"]');
  out.skip = await seen();
  // another flow: the stages at once
  await page.click('#create-plan input[data-act="flow"][data-flow="burst"]');
  out.flow = await page.evaluate(() => createPlan.plan.stages.map((s) => s.name));
  // the card fits its column: nothing in it past its right edge, nothing scrolled sideways
  out.fits = await page.evaluate(() => {
    const card = document.getElementById('create-plan'), right = card.getBoundingClientRect().right;
    const inside = [...card.querySelectorAll('.plan-item, .plan-item-head, .plan-ck, .plan-rd, .plan-shapes, .plan-shape, ' +
      '.plan-src, .plan-ask, .plan-cm, .plan-cm textarea, .plan-buttons, .plan-warn')]
      .every((el) => el.getBoundingClientRect().right <= right + 1);
    return { inside, width: Math.round(card.getBoundingClientRect().width), scroll: card.scrollWidth <= card.clientWidth + 1 };
  });
  // the body's title pressed (on its words, not a button): folded to its row and summary; pressed again: open
  const body = () => page.evaluate(() => {
    const el = document.querySelector('#create-plan .plan-item[data-item="body"]');
    return { folded: el.classList.contains('folded'), choices: el.querySelectorAll('.plan-ck').length,
             sum: !!el.querySelector('.plan-sum') };
  });
  await page.click('#create-plan .plan-item[data-item="body"] .plan-item-head b');
  out.fold = { folded: await body() };
  await page.click('#create-plan .plan-item[data-item="body"] .plan-item-head b');
  out.fold.open = await body();
  // 「모션 재생」 right above 「이 모션으로 저장」, as wide as it and 「Lottie 내보내기」
  out.play = await page.evaluate(() => {
    const box = (id) => document.getElementById(id).getBoundingClientRect();
    const [play, save, exp] = [box('btn-create-play'), box('btn-create-save'), box('btn-create-export')];
    return { text: document.getElementById('btn-create-play').textContent, disabled: document.getElementById('btn-create-play').disabled,
             primary: document.getElementById('btn-create-play').classList.contains('primary'),
             above: play.bottom <= save.top && save.top - play.bottom < 16, left: Math.abs(play.left - save.left) < 1,
             widths: [Math.round(play.width), Math.round(save.width), Math.round(exp.width)] };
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
    if (how === 'plan') {
      await planCard(page, out);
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
