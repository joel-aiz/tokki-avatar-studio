// The 리깅 테스트 (파츠 v2) as 파츠 v1's 리깅 tab: the player under the preview (play / pause, the frame bar, the time),
// a motion played, paused and scrubbed; 재생 over the menu plays the pose in and out; 초기화 the rest pose, nothing to play.
// usage: node tests/viewer_rig_test_player.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const b = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const p = await b.newPage(); const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  await p.goto(process.argv[2]);
  const st = () => p.evaluate(() => ({ btn: btnPlay.textContent, dis: scrub.disabled, max: scrub.max, v: scrub.value, t: frameLabel.textContent }));
  const top = await p.evaluate(() => ({ labels: [...document.querySelectorAll('.rig-target .rig-target-label')].map((l) => l.textContent),
    heights: ['#avatarTarget', '#btnRigPlay', '#btnRigReset'].map((s) => Math.round(document.querySelector(s).getBoundingClientRect().height)) }));
  const out = { top, start: await st(), back: await p.$eval('.lab-frame', (f) => getComputedStyle(f).backgroundColor) };
  await p.click('#labNav button[data-pane="motion"]');
  // 모션 as 파츠 v1's: a tile each in groups, 모션 크기 under 세부 조정 (off till a motion is picked)
  const size = () => p.evaluate(() => ({ off: document.getElementById('motionSize').disabled, out: document.getElementById('motionSizeOut').textContent,
    picked: [...document.querySelectorAll('#motionBtns button[aria-pressed="true"]')].map((b) => b.dataset.m) }));
  out.motions = await p.evaluate(() => ({ groups: [...document.querySelectorAll('#motionBtns .motion-group')].map((g) => g.textContent),
    tiles: document.querySelectorAll('#motionBtns button').length, all: Object.keys(MOTIONS).length }));
  out.sizeBefore = await size();
  await p.click('#motionBtns button');
  await new Promise((r) => setTimeout(r, 500)); out.playing = await st();
  await p.click('#btnPlay'); out.paused = await st();
  // sized while paused: the frame drawn again with the joints turned twice as far... within 1.5
  out.sized = await p.evaluate(() => {
    const before = JSON.stringify(state.angles), el = document.getElementById('motionSize');
    el.value = '1.5'; el.dispatchEvent(new Event('input'));
    const changed = JSON.stringify(state.angles) !== before;
    el.dispatchEvent(new Event('dblclick'));
    return { changed, back: document.getElementById('motionSizeOut').textContent };
  });
  out.sizeOn = await size();
  await p.$eval('#scrub', (i) => { i.value = '10'; i.dispatchEvent(new Event('input')); }); out.scrub = await st();
  await p.click('#labNav button[data-pane="pose"]'); await p.click('#poseBtns button:nth-child(3)'); out.pose = await st();
  await p.click('#btnRigPlay'); await new Promise((r) => setTimeout(r, 300)); out.rigPlay = await st();
  await p.click('#btnRigReset'); out.reset = await st();
  // ▶ with nothing to play: the pose in and out, as 재생
  await p.click('#btnPlay'); await new Promise((r) => setTimeout(r, 300)); out.previewPlay = await st();
  await p.click('#btnRigReset');
  // 아바타 [지금 아바타 | 샘플 의상]: 지금 아바타, the outfit the studio sends (here posted as the studio would) in its v2 conversion where
  // there is one (top001), the sample's where not (said); on, the samples, 상의 · 하의 picked over them too
  const wear = () => p.evaluate(() => { const el = (id) => document.getElementById(id);
    return { top: el('outfitV2').value, bottom: el('outfitV2Bottom').value, shut: el('outfitV2').disabled,
             note: el('avatarNote').hidden ? '' : el('avatarNote').textContent, on: el('avatarTarget').querySelector('[data-target="sample"]').getAttribute('aria-pressed') === 'true' }; });
  out.wear = { alone: await wear() };
  await p.evaluate(() => window.postMessage({ type: 'rig-test:avatar', top: 'top001', bottom: 'bottom999', setup: null }, '*'));
  await new Promise((r) => setTimeout(r, 200));
  out.wear.edit = await wear();
  await p.click('#avatarTarget [data-target="sample"]'); out.wear.sample = await wear();
  await p.select('#outfitV2', 'top/top005'); out.wear.over = await wear();
  await p.click('#avatarTarget [data-target="sample"]'); out.wear.sampleBack = await wear();
  await p.click('#avatarTarget [data-target="edit"]'); out.wear.back = await wear();
  await p.select('#outfitV2', 'top/top005'); out.wear.picked = await wear();
  await p.evaluate(() => window.postMessage({ type: 'rig-test:avatar', top: 'top001', bottom: 'bottom999', setup: null }, '*'));
  await new Promise((r) => setTimeout(r, 200)); out.wear.again = await wear();
  await p.click('#avatarTarget [data-target="edit"]'); out.wear.undone = await wear();
  process.stdout.write(JSON.stringify({ out, errors })); await b.close();
})();
