// The 리깅 테스트's 각도 룰 (② 공통 규칙): the rules start where nothing drawn is cut; a joint narrowed names what it cuts
// and ends 관절 각도's slider there; 저장된 값으로 takes the preview back; saved, a reload draws within them.
// usage: node tests/viewer_rig_rules.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const errors = [];
  try {
    const page = await browser.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    const open = async () => {
      await page.goto(url, { waitUntil: 'networkidle0' });
      await page.click('#labNav button[data-pane="rules"]');
    };
    const pane = () => page.evaluate(() => ({
      rows: document.querySelectorAll('#rulesPane tr').length,
      upperR: [...document.querySelectorAll('#rulesPane tr:nth-child(5) input[type=number]')].map((i) => i.value).join(' ~ '),
      saved: document.querySelector('#rulesPane tr:nth-child(5) .saved').textContent,
      cut: [...document.querySelectorAll('#rulesPane .rules-over li')].length,
      inside: document.querySelector('#rulesPane').textContent.includes('모두 범위 안'),
      sliderMax: document.querySelector('#s_upperR').max,
      back: !document.querySelector('#rulesBack').disabled, save: !document.querySelector('#rulesSave').disabled }));
    const narrow = (v) => page.$eval('input[data-rule="upperR"][data-end="1"]', (i, v) => { i.value = String(v); i.dispatchEvent(new Event('input')); }, v);
    await open();
    const out = { first: await pane() };
    // the pose 대기 against the motion 기본 대기's first frame: the most any joint, the root or an offset is off
    out.idle = await page.evaluate(() => {
      const a = POSES['대기'], b = trackState(MOTIONS.st_idle, 0), off = (x, y) => Math.abs((x || 0) - (y || 0));
      return { names: POSE_NAMES, order: a.order.join() === b.order.join(), off: Math.max(off(a.root.angle, b.root.angle),
        ...[0, 1].map((i) => off(a.root.move[i], b.root.move[i])), ...BONES.map((n) => off(a.angles[n], b.angles[n])),
        ...[...new Set([...Object.keys(a.offsets), ...Object.keys(b.offsets)])].flatMap((n) => [0, 1].map((i) => off((a.offsets[n] || [])[i], (b.offsets[n] || [])[i])))) };
    });
    await narrow(0); await new Promise((r) => setTimeout(r, 300));
    out.narrowed = await pane();
    await page.click('#rulesBack'); out.back = await pane();
    // typed: taken on Enter, to half a degree within the ends, the place kept; blank changes nothing
    const type = async (sel, text) => {
      await page.focus(sel); await page.$eval(sel, (i) => i.select());
      if (text) await page.keyboard.type(text); else await page.keyboard.press('Backspace');
      await page.keyboard.press('Enter'); await new Promise((r) => setTimeout(r, 300));
    };
    const max = 'input[type=number][data-rule="upperR"][data-end="1"]', upperMax = async () => (await pane()).upperR.split(' ~ ')[1];
    await type(max, '12.3'); out.typed = [await upperMax(), await page.evaluate((s) => document.activeElement === document.querySelector(s), max)];
    await type(max, '999'); out.typed.push(await upperMax());
    await type(max, ''); out.typed.push(await upperMax());
    await page.click('#rulesBack');
    // a joint's angle the same, while a motion plays
    await page.click('#labNav button[data-pane="motion"]'); await page.click('#motionBtns button[data-m="st_idle"]');
    await page.click('#labNav button[data-pane="pose"]');
    await type('#o_foreL', '33.3'); out.joint = await page.evaluate(() => [playing, state.angles.foreL, $('o_foreL').value]);
    await type('#o_foreL', '-500'); await type('#o_foreL', ''); out.joint.push(await page.evaluate(() => state.angles.foreL));
    await page.click('#labNav button[data-pane="rules"]');
    await narrow(0); await new Promise((r) => setTimeout(r, 300));
    await page.click('#rulesSave');
    await page.waitForFunction(() => /저장됨|저장 못 함/.test(document.querySelector('#rulesSaved').textContent));
    out.saving = await page.$eval('#rulesSaved', (e) => e.textContent);
    await open();
    out.reloaded = await pane();
    // every drawing within them: a pose that raises the right upper arm comes to 0°
    out.drawn = await page.evaluate(() => Math.max(...POSE_NAMES.map((n) => ruled(POSES[n]).angles.upperR)));
    // 반영: the rules saved are not in the page yet (made again from there); v2's motions read none of it yet
    await page.click('#labNav button[data-pane="reflect"]');
    await page.waitForFunction(() => document.querySelectorAll('#reflectPane .reflect-row').length === 2, { timeout: 30000 });
    out.reflect = await page.evaluate(() => ({ text: document.querySelector('#reflectPane').textContent, build: !!document.querySelector('#reflectBuild') }));
    process.stdout.write(JSON.stringify({ out, errors }));
  } finally {
    await browser.close();
  }
})();
