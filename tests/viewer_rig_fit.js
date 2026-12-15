// The 리깅 테스트's 의상 맞춤 (once 입은 옷): no outfit pickers (the studio's 편집 picks, 샘플 의상 at the top), what is worn said, and the
// top fitted to the bottom: 밑단 폭 (the hem's sides as wide as the bottom where they meet) and 넣어 입기 (the top below
// the armpit shortened to the waist). Each combination's torso box and the note under the options.
// usage: node tests/viewer_rig_fit.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const b = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const p = await b.newPage(); const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  await p.goto(process.argv[2]);
  await p.evaluate(() => localStorage.removeItem('pose-rig-lab.topFit'));
  await p.reload();
  await p.click('#labNav button[data-pane="outfit"]');
  const out = { errors };
  // the dropdowns' chevron: the one graphic (catalog/studio/icons/dropdown.svg), 8 × 5, loaded
  out.chevron = await p.evaluate(async () => {
    const cs = getComputedStyle(document.getElementById('hipMode')), url = cs.backgroundImage.match(/url\("?([^")]+)"?\)/)?.[1];
    const img = new Image(); img.src = url || ''; await img.decode().catch(() => {});
    return { url: url && url.split('/').slice(-3).join('/'), size: cs.backgroundSize, at: cs.backgroundPosition, pad: cs.paddingRight, w: img.naturalWidth, h: img.naturalHeight };
  });
  out.pickers = await p.evaluate(() => ['outfitV2', 'outfitV2Bottom'].map((id) => document.getElementById(id).getBoundingClientRect().width));
  out.combos = await p.evaluate(() => {
    const set = (id, v) => { const e = document.getElementById(id); e.value = v; e.dispatchEvent(new Event('input')); };
    const tick = (id, on) => { const e = document.getElementById(id); e.checked = on; e.dispatchEvent(new Event('input')); };
    set('outfitV2', 'top/top005'); set('outfitV2Bottom', 'bottom/bottom002');
    const r = { worn: document.getElementById('wornNow').textContent };
    for (const [w, t] of [[false, false], [true, false], [false, true], [true, true]]) {
      tick('fitHemWidth', w); tick('fitTuck', t);
      const bb = document.querySelector('#rig [data-v2="torso"]').getBBox();
      r[(w ? 'W' : '-') + (t ? 'T' : '-')] = { note: document.getElementById('fitNote').textContent, w: +bb.width.toFixed(1), h: +bb.height.toFixed(1),
        bottom: +(bb.y + bb.height).toFixed(1) };
    }
    r.kept = localStorage.getItem('pose-rig-lab.topFit');
    set('outfitV2Bottom', '');  // (the sample's trousers: nothing to fit to)
    r.none = document.getElementById('fitNote').textContent;
    r.waist = PARTS_V2.find((it) => it.id === 'bottom/bottom002').pelvisRows[0][0];
    return r;
  });
  process.stdout.write(JSON.stringify(out));
  await b.close();
})().catch((e) => { process.stderr.write(String(e.stack || e)); process.exit(1); });
