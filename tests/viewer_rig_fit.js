// The 리깅 테스트's 의상 맞춤 (once 입은 옷): the outfit pickers at the top (상의 · 하의), what is worn said, and the
// top fitted to the bottom: 밑단 폭 (the hem's sides as wide as the bottom where they meet) and 넣어 입기 (the top below
// the armpit shortened to the waist), each top's own (top009 and top015 saved 보통 상의 길이): over the sample's trousers too, on their
// waist. Each combination's torso box and the note under the options.
// usage: node tests/viewer_rig_fit.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const b = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const p = await b.newPage(); const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  await p.goto(process.argv[2]);
  await p.evaluate(() => localStorage.removeItem('pose-rig-lab.topFit'));
  await p.reload();
  await p.$eval('#labNav button[data-pane="outfit"]', (b) => b.click());  // (hidden in 리깅: an outfit's own page has it)
  const out = { errors };
  // the dropdowns' chevron: the one graphic (catalog/studio/icons/dropdown.svg), 8 × 5, loaded
  out.chevron = await p.evaluate(async () => {
    const cs = getComputedStyle(document.getElementById('hipMode')), url = cs.backgroundImage.match(/url\("?([^")]+)"?\)/)?.[1];
    const img = new Image(); img.src = url || ''; await img.decode().catch(() => {});
    return { url: url && url.split('/').slice(-3).join('/'), size: cs.backgroundSize, at: cs.backgroundPosition, pad: cs.paddingRight, w: img.naturalWidth, h: img.naturalHeight };
  });
  out.pickers = await p.evaluate(() => ['outfitV2', 'outfitV2Bottom'].map((id) => { const e = document.getElementById(id);
    return e.getBoundingClientRect().width > 0 && !!e.closest('.rig-target') && e.options.length > 20; }));
  out.combos = await p.evaluate(() => {
    const set = (id, v) => { const e = document.getElementById(id); e.value = v; e.dispatchEvent(new Event('input')); };
    const val = (id) => document.getElementById(id).value;
    set('outfitV2', 'top/top005'); set('outfitV2Bottom', 'bottom/bottom002');
    const r = { worn: document.getElementById('wornNow').textContent };
    for (const [w, t] of [[false, false], [true, false], [false, true], [true, true]]) {
      set('topHemWidth', w ? 'bottom' : 'drawn'); set('topLength', t ? 'tuck' : '');
      const bb = document.querySelector('#rig [data-v2="torso"]').getBBox();
      r[(w ? 'W' : '-') + (t ? 'T' : '-')] = { note: document.getElementById('fitNote').textContent, w: +bb.width.toFixed(1), h: +bb.height.toFixed(1),
        bottom: +(bb.y + bb.height).toFixed(1) };
    }
    r.kept = JSON.stringify(topFits['top/top005']);
    r.waist = PARTS_V2.find((it) => it.id === 'bottom/bottom002').pelvisRows[0][0];
    // another top: its own fit (none), and top005's again when it is picked back
    set('outfitV2', 'top/top001');
    r.other = { w: val('topHemWidth'), t: val('topLength'), note: document.getElementById('fitNote').textContent };
    set('outfitV2', 'top/top005');
    r.back = { w: val('topHemWidth'), t: val('topLength') };
    // over the sample's trousers (모아보기's tops): tucked into their waist
    set('topHemWidth', '');
    set('outfitV2Bottom', '');
    const sb = document.querySelector('#rig [data-v2="torso"]').getBBox();
    r.sample = { note: document.getElementById('fitNote').textContent, bottom: +(sb.y + sb.height).toFixed(1), waist: samplePelvis().rows[0][0] };
    // top009, top015: saved shortened to most tops' length (tools/pose_rig_lab/top_fits.json), top009 from under its V;
    // worn with no input event, as the studio's 편집 does; under a skirt (no waist) as well
    r.saved = {};
    for (const id of ['top/top009', 'top/top015']) for (const b of ['', 'bottom/bottom014']) {
      document.getElementById('outfitV2').value = id; document.getElementById('outfitV2Bottom').value = b; wornText(); draw();
      const bb = document.querySelector('#rig [data-v2="torso"]').getBBox(), w = topWarp();
      r.saved[id + '|' + b] = { t: val('topLength'), w: val('topHemWidth'), bottom: +(bb.y + bb.height).toFixed(1), v: w.at([100, 165])[1], hip: document.getElementById('hipMode').disabled };
    }
    // 밑단 폭 자동: fitted to v2 trousers as posed (hemFit): [out left, right, up left, right, the whole hem up], and how much wider at rest
    { r.auto = {};
      const fitAt = (t, b, pose, moving) => { set('outfitV2', 'top/' + t); set('outfitV2Bottom', b && 'bottom/' + b);
        const st = ruled(clone(POSES[pose])); if (moving) st.moving = true; v2Torso(st, worlds(st, true), outfitV2().torso);
        const f = v2Torso.bend && v2Torso.bend.fit; return f && [...f.pull, ...f.rise, f.lift].map((v) => +v.toFixed(2)); };
      r.auto.sit = fitAt('top026', 'bottom002', '양반다리'); r.auto.moving = fitAt('top026', 'bottom002', '양반다리', true);
      r.auto.open = fitAt('top013', 'bottom002', '양반다리'); r.auto.openRoom = v2Torso.bend.hem - r.waist - 1; r.auto.raised = fitAt('top026', 'bottom002', '동작02');
      r.auto.lean = fitAt('top026', 'bottom002', '동작06'); r.auto.none = [fitAt('top026', 'bottom005', '동작02'), fitAt('top026', '', '동작02')];
      set('outfitV2Bottom', 'bottom/bottom002'); r.auto.wider = [topWarp().side.L, topWarp().side.R].map((v) => +v.toFixed(3)); }
    // 치마와 입을 때: tucked in, the body goes with the pelvis from the skirt's waist down and the skirt lies over it in every
    // pose, a tie ends over the waist; 밖으로, the body is drawn after the skirt (베이직 too) and its hem fitted to it
    { r.skirt = {};
      const wear = (t, out) => { set('outfitV2', 'top/' + t); set('topSkirt', out); set('outfitV2Bottom', 'bottom/bottom017'); };
      const pose = (n) => ruled(clone(POSES[n])), tieLow = () => Math.max(...cutRings(outfitV2().torso, 1e9).filter((p) => p.attrs.includes('#62D4FE')).flatMap((p) => p.rings.flat().map((q) => q[1])));
      const drawn = (n) => { const m = rigSvg(pose(n)); return [m.includes('v2-tuck-'), m.lastIndexOf('data-v2="torso"') > m.lastIndexOf('data-v2="pelvis"')]; };
      wear('top012', '');
      r.skirt.tucked = ['대기', '동작05'].map(drawn);
      const st = pose('동작05'), W = worlds(st, true), y = skirtRows(tuckedInto()).sides.L[0][0]; v2Torso(st, W, outfitV2().torso);
      r.skirt.off = Math.max(...[90, 110].flatMap((x) => { const a = v2Torso.move([x, y + 1]), b = apply(W.pelvis, [x, y + 1]); return [Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])]; }));
      r.skirt.tie = [tieLow(), y];
      wear('top012', 'out');
      r.skirt.out = ['베이직', '대기'].map(drawn); r.skirt.tieOut = tieLow(); r.skirt.side = topWarp().side.L;
      set('topSkirt', ''); }
    // 신발: every one drawn on both feet; a boot over a bare leg, under long trousers cut at their hem; none: the sample's
    { const kept = val('outfitV2Bottom'), own = () => document.getElementById('rig').innerHTML; state = clone(POSES['대기']); r.shoes = { n: Object.keys(SHOES_V2).filter((id) => !isSetup(id)).length };
      set('outfitV2Bottom', 'bottom/bottom017'); const sample = own();
      set('outfitShoes', 'shoes/shoes003'); const bare = own(), red = '#D60000';
      r.shoes.over = !bare.includes('v2-boot') && bare.lastIndexOf(red) > bare.lastIndexOf('v2-hem-');  // (after the skin legs)
      r.shoes.gone = !bare.includes('#4D2206');
      set('outfitV2Bottom', 'bottom/bottom002'); r.shoes.under = (own().match(/clipPath id="v2-boot/g) || []).length;
      // (in every pose over the bare ankle below cropped trousers)
      set('outfitV2Bottom', 'bottom/bottom019'); r.shoes.ankle = Object.keys(POSES).filter((q) => { state = clone(POSES[q]); draw(); const m = own();
        return ['L', 'R'].some((s) => !(m.indexOf('id="v2-boot-' + s) > Math.max(m.lastIndexOf('id="v2-hem-thigh' + s), m.lastIndexOf('id="v2-hem-calf' + s)))); });
      state = clone(POSES['대기']);
      set('outfitV2Bottom', 'bottom/bottom017'); set('outfitShoes', ''); r.shoes.back = own() === sample; set('outfitV2Bottom', kept); }
    // 양말: alone in the shoes' place, under a shoe on the calf before it, a sandal's bare toes in its colour, cut at a long
    // hem; what 편집 has on
    { const kept = val('outfitV2Bottom'), was = [sampleOn, editAvatar], own = () => document.getElementById('rig').innerHTML, pink = '#FF6FD7';
      set('outfitV2Bottom', 'bottom/bottom001'); set('outfitShoes', ''); const sample = own();
      set('outfitShoes', 'none'); r.socks = { n: Object.keys(SOCKS_V2).filter((id) => !isSetup(id)).length, none: own() === sample };
      set('outfitSocks', 'socks/socks005'); const alone = own();
      r.socks.alone = [alone.includes('#4D2206'), alone.includes(pink), alone.includes('v2-sock-'), alone.includes('v2-boot-')];
      set('outfitShoes', 'shoes/shoes001'); const under = own(); r.socks.under = under.includes(pink) && under.lastIndexOf(pink) < under.lastIndexOf('data-shoe');
      const toes = () => (own().match(/data-shoe="L"[^>]*>\s*<path[^>]*fill="([^"]+)"/) || [])[1];
      set('outfitShoes', 'shoes/shoes006'); r.socks.toes = [toes()]; set('outfitSocks', ''); r.socks.toes.push(toes());
      set('outfitSocks', 'socks/socks005'); set('outfitShoes', 'none'); set('outfitV2Bottom', 'bottom/bottom002'); r.socks.long = (own().match(/clipPath id="v2-boot/g) || []).length;
      set('outfitSocks', 'socks/socks015'); r.socks.uneven = ['bottom/bottom001', 'bottom/bottom008', 'bottom/bottom019'].map((b) => { set('outfitV2Bottom', b); return (own().match(/clipPath id="v2-boot-[LR]/g) || []).map((m) => m.slice(-1)).join(''); });
      // one over the knee: no bare leg left under it; its stripes on a bent and on a lifted knee
      { const grey = '#D9D9D9', kept = state; set('outfitV2Bottom', 'bottom/bottom001'); const plain = (set('outfitSocks', ''), own());
        r.socks.knee = ['대기', '동작04', '동작01'].map((q) => { state = clone(POSES[q]); set('outfitSocks', 'socks/socks004'); return own().split(grey).length > 6; });
        // a short one on a leg bent deep goes in with the leg's side: its rightmost point further in than straight on the shin
        { const it = SOCKS_V2['socks/socks010'], bend = it.bend; state = clone(POSES['동작02']); set('outfitSocks', 'socks/socks010');
          const right = () => document.querySelector('#rig [data-sock="R"]').getBoundingClientRect().right, bent = right(); it.bend = null; draw(); r.socks.short = right() > bent; it.bend = bend; }
        state = kept; set('outfitSocks', ''); r.socks.back = own() === plain; set('outfitSocks', 'socks/socks015'); }
      sampleOn = false; r.socks.worn = [{ socks: 'socks003' }, { socks: 'socks003', shoes: 'shoes001' }, { socks: 'socks099' }].map((a) => { editAvatar = a; wearAvatar(); return [val('outfitShoes'), val('outfitSocks')]; });
      [sampleOn, editAvatar] = was; set('outfitShoes', ''); set('outfitSocks', ''); set('outfitV2Bottom', kept); }
    // 일체형: its own top, bottom, shoes and socks on, the four pickers' lists without them; one of the four changed alone:
    // none; what 편집 has on, one without v2 said
    { const was = [sampleOn, editAvatar], four = () => ['outfitV2', 'outfitV2Bottom', 'outfitShoes', 'outfitSocks'].map(val);
      const shown = (id) => [...document.getElementById(id).options].filter((o) => !o.hidden && o.value.includes('/setup')).length;
      set('outfitSetup', 'setup045'); r.setup = { on: four(), listed: ['outfitV2', 'outfitV2Bottom', 'outfitShoes', 'outfitSocks'].map(shown), grid: gridOutfits.filter((o) => o.id === 'setup/setup045').map((o) => { const was = four(); gridCell(o, '베이직'); return [o.name, Object.values(o.worn), four().join() === was.join()]; }) };
      set('outfitShoes', 'shoes/shoes001'); r.setup.alone = val('outfitSetup');
      set('outfitSetup', 'setup024'); set('outfitSetup', ''); r.setup.off = four();
      sampleOn = false; r.setup.worn = [{ setup: 'setup028' }, { setup: 'setup099' }].map((a) => { editAvatar = a; wearAvatar(); return [val('outfitSetup'), ...four(), wornNotes.length]; });
      [sampleOn, editAvatar] = was;
      // an animal suit's round belly: with the body, not with a sleeve; its line on over the forearm hanging by it, none over one folded in front
      set('outfitSetup', 'setup040'); r.setup.belly = ['대기', '동작04'].map((q) => { const d = new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg">${rigSvg(clone(POSES[q]))}</svg>`, 'image/svg+xml'), n = BELLIES_V2['top/setup040'].match(/ d="([^"]+)"/)[1];
        return [[...d.querySelectorAll('path')].filter((x) => x.getAttribute('d') === n).map((x) => x.closest('[data-v2]').getAttribute('data-v2')).join(), d.querySelectorAll('[data-v2^="fore"] use').length]; });
      // 특수 의상: drawn whole over the body, no arm or leg of its own beside it
      set('outfitSetup', 'spitem001'); const m = rigSvg(clone(POSES['동작01'])); r.setup.special = [!!special(), /data-(sock|shoe)=/.test(m), four().join('')]; set('outfitSetup', ''); r.setup.special.push(!!special()); }
    // 엉덩이 폭 none picked: 2 절반, the top's 밑단 폭 read from it too; replaced pieces leave the width as it is
    { const id = 'bottom/bottom001', kept = hipModes, over = partOverrides; hipModes = {};
      const legs = () => LEGS_PLACED[id + hipSfx(id)] === bottomV2().bottom;
      set('outfitV2', 'top/top005'); set('topLength', ''); set('topHemWidth', 'bottom'); set('outfitV2Bottom', id);
      r.hips = { none: [val('hipMode'), hipSfx(id), legs()], half: topWarp().side.L };
      hipModes = { [id]: 'now' }; v2Cache = null; r.hips.now = [hipSfx(id), legs()]; r.hips.wide = topWarp().side.L;
      hipModes = {}; partOverrides = { [id]: { 0: { from: '', paths: [] } } }; replacePieces(id); partOverrides = over;  // (as parts_edit.js shows an edit not saved yet)
      r.hips.replaced = hipOf(id); replacePieces(id); r.hips.back = hipOf(id);
      hipModes = kept; set('topHemWidth', ''); }
    // a knee lifted (동작01) under a skirt: its leg and shoe before the skirt, lifted by the skirt's length; trousers as posed
    { r.lift = {};
      for (const id of ['bottom/bottom014', 'bottom/bottom005', 'bottom/bottom002']) {
        set('outfitV2Bottom', id);
        const st = ruled(clone(POSES['동작01'])), at = (e) => st.order.indexOf(e);
        r.lift[id.slice(-3)] = [+-(st.offsets.thighR[1] + st.offsets.calfR[1]).toFixed(1), at('Union_6') < at('Intersect_4'), at('Intersect_4') < at('Union_4')];
      } }
    // a leg turned out past a skirt's side (bottom005 동작03): that side goes out over it to the hem; at rest as drawn
    { set('outfitV2Bottom', 'bottom/bottom005');
      const over = (pose) => { const L = bottomV2(), W = worlds(ruled(clone(POSES[pose])), true), m = skirtOver(W, L.bottom, L.skin);
        const xs = cutRings(m, -1e9, 1e9).flatMap((p) => p.rings.flat()).map((q) => q[0]);
        return [m === L.bottom.pelvis, Math.max(...cutRings(L.bottom.skirtRaw, -1e9, 1e9).flatMap((p) => p.rings.flat()).map((q) => q[0])), Math.max(...xs)]; };
      const [same, drawn, wide] = over('동작03'); r.cover = { rest: over('베이직')[0], same, more: +(wide - drawn).toFixed(1) }; }
    // a top no longer than that is left as drawn
    { const worn = val('outfitV2Bottom');  // (over the sample's trousers: a skirt's waist narrows a tucked top)
      set('outfitV2Bottom', ''); set('outfitV2', 'top/top001'); set('topLength', 'normal'); r.short = topWarp(); set('topLength', '');
      set('outfitV2Bottom', worn); }
    // a one-piece's skirt as wide as drawn; a long one's legs and body held near the rest, its arms hanging in by the body, a raised one as posed
    // (no leg lifted under a long one in any motion, nor does the body jump as it sways instead)
    { const each = (f) => Object.values(MOTIONS).flatMap((m) => { let was = null; return Array.from({ length: motionEnd(m) + 1 }, (_, i) => { const st = ruled(sizedState(motionAt(m, i))), v = f(st, was); was = st; return v; }); });
      const lifts = (id) => { set('outfitSetup', id); return +Math.max(...each((st) => Math.max(...['calfL', 'calfR'].map((b) => -((st.offsets[b] || [0, 0])[1]))))).toFixed(1); };
      const jump = (id) => { set('outfitSetup', id); return +Math.max(...each((st, was) => was ? Math.abs((st.angles.torso || 0) - (was.angles.torso || 0)) : 0)).toFixed(1); };
      const at = (id, pose) => { set('outfitSetup', id); const a = ruled(clone(POSES[pose])).angles; return ['torso', 'thighL', 'upperL'].map((b) => +fromRest(b, a[b]).toFixed(1)); };
      r.dress = { long: at('setup016', '대기'), posed: at('setup016', '동작02'), hips: ['bottom/setup016', 'bottom/setup010', 'bottom/setup002', 'bottom/bottom005'].map(hipOf), short: at('setup010', '대기'), lifts: ['setup016', 'setup010'].map(lifts), jump: jump('setup016'),
        floor: ['squat', 'lunge', 'jump_squat'].map((m) => { set('outfitSetup', 'setup016'); return Math.max(...Array.from({ length: motionEnd(MOTIONS[m]) + 1 }, (_, i) => { const st = motionAt(MOTIONS[m], i); return lowSole(ruled(st)) - Math.max(lowSole(st), lowSole(down)); })) < 0.5; }) }; set('outfitSetup', ''); }
    // tucked in, the skirt's waist is as wide as the top at every height of the belt: where the top's side is (the clip's,
    // its edge less) the skirt is drawn, in every pose
    { const kept = val('outfitV2Bottom'), bad = [], bare = []; let n = 0;
      for (const skirt of PARTS_V2.map((q) => q.id).filter((q) => isSkirt(q) && !q.includes('#'))) for (const { id } of PARTS_V2.filter((q) => q.id.startsWith('top/'))) {
        if ((isSetup(skirt) || isSetup(id)) && skirt.split('/')[1] !== id.split('/')[1]) continue;  // (a one-piece's half is worn with its other only)
        set('outfitV2Bottom', skirt); set('outfitV2', id);
        if (!tuckedInto()) continue;
        for (const pose of ['대기', '동작01', '동작02', '동작03', '동작06']) {
          state = clone(POSES[pose]); draw();
          const clip = document.querySelector('#rig clipPath[id^="v2-tuck"] path');
          if (!clip) { bare.push(`${skirt.slice(-3)} ${id.slice(-3)}`); break; }  // (a top that ends over the skirt's waist)
          const g = clip.closest('defs').nextElementSibling, svg = clip.ownerSVGElement;
          const p = clip.getAttribute('d').match(/-?[\d.]+/g).map(Number), pts = p.filter((_, i) => i % 2 === 0).map((x, i) => [x, p[2 * i + 1]]), half = pts.length / 2;
          const has = ([x, y]) => [...g.querySelectorAll('path')].some((q) => { const m = q.getCTM().inverse().multiply(svg.getCTM()), o = new DOMPoint(x, y).matrixTransform(m); return q.isPointInFill(o); });
          for (let i = 4; i <= Math.min(8, half - 4); i++) for (const [q, to] of [[pts[i], 1], [pts[pts.length - 1 - i], -1]]) { n++; if (!has([q[0] + to * (TUCK_EDGE + 0.05), q[1]])) bad.push([skirt.slice(-3), id.slice(-3), pose, i, to].join(' ')); }
        }
      }
      r.belt = { n, bad: bad.length, first: bad.slice(0, 12), bare }; set('outfitV2Bottom', kept); set('outfitV2', 'top/top001'); }
    // tucked into a skirt narrower than it, the body comes in to its waist; and a knee lifted high takes its shorts' leg in behind the calf
    { const kept = val('outfitV2Bottom'); set('outfitV2', 'top/top029'); set('outfitV2Bottom', 'bottom/bottom017');
      const rows = skirtRows(tuckedInto()).rows, w = rows.find((q) => q[0] >= rows[0][0] + 1), top = PARTS_V2.find((q) => q.id === 'top/top029'), y0 = Math.max(top.joints.L.shoulder[1], top.joints.R.shoulder[1]);
      r.tuckedIn = [w[1], w[2], ...[-1, 1].map((s) => topWarp().at([RIG.pivots.torso[0] + s * sideReach(top, y0, s)(w[0]), w[0]])[0])];
      set('outfitV2Bottom', 'bottom/bottom001'); state = clone(POSES['동작01']); draw();
      const box = (q) => { const b = document.querySelector(q).getBoundingClientRect(); return [b.left, b.right]; };
      // (against the calf's own knee, on the screen)
      const skin = bottomV2().skin, M = mul(worlds(ruled(clone(state)), true).calfR, skin['rest:calfR']), [k0, k1, ky] = skin.kneeSpanR, scr = document.getElementById('rig').getScreenCTM();
      r.behind = [box('#rig [data-v2="thighR"]'), [k0, k1].map((x) => { const [a, b] = apply(M, [x, ky]); return scr.a * a + scr.c * b + scr.e; })];
      set('outfitV2Bottom', kept); set('outfitV2', 'top/top001'); }
    // a drawn side line (top016's) over an arm hanging down only: the shapes its clip is made of, the arms out and down
    set('outfitV2', 'top/top016');
    const clip = (pose) => { const d = new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg">' + rigSvg(clone(POSES[pose])) + '</svg>', 'text/html');
      return d.querySelector('clipPath[id*="v2-outline-"]').children.length; };
    r.side = { out: clip('동작01'), down: clip('뒷짐') };
    // the elbow's cut painted under both halves, the arm straight too (top034's hairline)
    set('outfitV2', 'top/top034'); { const W = worlds(clone(POSES['베이직']), true); r.seam = ['L', 'R'].map((sd) => elbowFillet(W, outfitV2()['elbow' + sd]).fill.length); }
    // folded past a right angle, a half's corner past the other's outer edge cut off (and none on sleeves of one width)
    r.teeth = Object.fromEntries(['top013', 'top034', 'top001'].map((n) => { set('outfitV2', 'top/' + n);
      const W = worlds(clone(POSES['동작04']), true); return [n, ['L', 'R'].map((sd) => elbowFillet(W, outfitV2()['elbow' + sd]).trim.length)]; }));
    // a raglan's seam (top013): its slant from upright on the screen, in the poses with the arms down, level and raised
    set('outfitV2', 'top/top013'); r.raglan = {};
    for (const pose of ['뒷짐', '동작01', '베이직', '동작03']) {
      const st = clone(POSES[pose]), W = worlds(st, true);
      const d = new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg">' + rigSvg(st) + '</svg>', 'text/html');
      r.raglan[pose] = ['L', 'R'].map((sd) => {
        const v = d.querySelector(`clipPath[id^="v2-seam-upper${sd}"] path`).getAttribute('d').match(/-?[\d.]+/g).map(Number);
        const m = mul(inv(W.torso), W['upper' + sd]), a = apply(m, [v[0], v[1]]), b = apply(m, [v[2], v[3]]);
        return Math.round(Math.atan2((a[0] - b[0]) * (sd === 'L' ? 1 : -1), a[1] - b[1]) * 180 / Math.PI);
      });
    }
    // a body outlined over its sleeves (top018): the slant's line on each arm, no line of the page's own beside the drawn one
    r.outlined = ['top/top018', 'top/top001'].map((id) => { set('outfitV2', id);
      const s = rigSvg(clone(POSES['뒷짐'])); return [(s.match(/<g clip-path="url\(#v2-seam-upper/g) || []).length, s.includes('v2-behind-')]; });
    // its side's line ends where the slant meets it, both sides, the legs together and apart: kept down from there, not up
    r.met = ['베이직', '동작02'].flatMap((pose) => { set('outfitV2', 'top/top018');
      const st = clone(POSES[pose]), W = worlds(st, true), s = rigSvg(st), d = new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg">' + s + '</svg>', 'text/html');
      return ['L', 'R'].map((sd) => { const { low, out } = outfitV2()['seam:' + sd], [a, b, c] = d.querySelector(`clipPath[id^="v2-edge-${sd}"] path`).getAttribute('d').match(/-?[\d.]+/g).map(Number).reduce((l, v, i) => (i % 2 ? l[l.length - 1].push(v) : l.push([v]), l), []);
        const at = (q) => (b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0]), kept = (q) => at(apply(W.torso, q)) * at(c) > 0;
        return [kept(low), kept([low[0], out[1] - 1]), s.includes(`<g clip-path="url(#v2-edge-${sd}`)]; }); });
    // no line of the page's own beside sleeves in another colour than the body's side (top011's shirt inside is another, its sleeves not)
    r.apart = ['top/top013', 'top/top014', 'top/top015', 'top/top011'].map((id) => { set('outfitV2', id); return rigSvg(clone(POSES['뒷짐'])).includes('v2-behind-'); });
    // a striped sleeve's halves met in one line at a bent elbow (top005, top020), a paint along the arm left as it was
    // (top032's check); a bare arm's shoulder skin no wider than the arm (top019); the skin forearm in from the sleeve (top013)
    const ids = (top, pose, start) => { set('outfitV2', top);
      return (rigSvg(clone(POSES[pose])).match(new RegExp(`<clipPath id="${start}`, 'g')) || []).length; };
    r.stripes = ['top/top005', 'top/top020', 'top/top032'].map((id) => ids(id, '동작01', 'v2-cut-'));
    r.folds = ['top/top020', 'top/top032'].map((id) => ids(id, '동작06', 'v2-fold-upper'));  // (the upper arm over: cut in the fold)
    r.bare = ids('top/top019', '동작01', 'v2-skin-upper'); r.cuffs = ['top/top013', 'top/top019'].map((id) => ids(id, '베이직', 'v2-arm-fore'));
    r.groups = [...document.querySelectorAll('section[data-pane="outfit"] .fit-of, section[data-pane="outfit"] label.fit')].map((e) => e.firstChild.textContent.trim());
    set('outfitV2', ''); r.noTop = { note: document.getElementById('fitNote').textContent, off: document.getElementById('topLength').disabled };
    return r;
  });
  // 보기 옵션: the three checkboxes in a list opened by the button beside 크게 보기 (none left in 뼈대)
  out.view = { closed: await p.$eval('#viewOpts', (e) => e.hidden) };
  await p.click('#btnViewOpts');
  out.view.open = await p.evaluate(() => {
    const box = document.getElementById('viewOpts'), frame = document.querySelector('.lab-frame').getBoundingClientRect();
    const r = box.getBoundingClientRect(), v = document.getElementById('btnViewOpts').getBoundingClientRect(), z = document.getElementById('btnZoom').getBoundingClientRect();
    return { shown: !box.hidden, inFrame: r.left >= frame.left && r.right <= frame.right + 1 && r.bottom <= frame.bottom,
             beside: Math.abs(v.top - z.top) < 1 && v.right < z.left, labels: [...box.querySelectorAll('label')].map((l) => l.textContent.trim()),
             inRigPane: document.querySelectorAll('section[data-pane="rig"] input[type=checkbox]').length };
  });
  const before = await p.$eval('#rig', (e) => e.innerHTML.length);
  await p.click('#showBones');
  out.view.bones = { drawn: (await p.$eval('#rig', (e) => e.innerHTML.length)) > before, on: await p.$eval('#btnViewOpts', (b) => b.classList.contains('on')),
                     stillOpen: await p.$eval('#viewOpts', (e) => !e.hidden) };
  await p.keyboard.press('Escape');
  out.view.escClosed = await p.$eval('#viewOpts', (e) => e.hidden);
  await p.click('#showBones').catch(() => {});  // (hidden: not clickable; turned off through the list again below)
  await p.click('#btnViewOpts'); await p.click('#showBones'); await p.mouse.click(5, 5);
  out.view.outsideClosed = await p.$eval('#viewOpts', (e) => e.hidden);
  out.view.offAgain = await p.$eval('#btnViewOpts', (b) => !b.classList.contains('on'));
  // 포즈 with 관절 각도 under it: no 관절 각도 menu; a pose picked sets the sliders to its angles
  await p.click('#labNav button[data-pane="pose"]');
  out.pose = await p.evaluate(() => {
    const pane = document.querySelector('section[data-pane="pose"]');
    const b = [...document.querySelectorAll('#poseBtns button')].find((x) => x.dataset.p === '동작03'); b.click();
    const want = POSES['동작03'].angles.upperR, s = document.getElementById('s_upperR');
    return { menu: [...document.querySelectorAll('#labNav button')].filter((x) => x.checkVisibility()).map((x) => x.textContent),
             groups: [...document.querySelectorAll('#labNav .group')].filter((x) => x.checkVisibility()).map((x) => x.textContent), inPose: pane.contains(document.getElementById('sliders')),
             shown: !pane.hidden && document.getElementById('sliders').getBoundingClientRect().height > 0,
             set: Math.abs(+s.value - Math.max(+s.min, Math.min(+s.max, want))) < 0.6 };
  });
  // 관절 어긋남: the red numbers (past 2 px) said under the table
  await p.click('#labNav button[data-pane="gaps"]');
  out.gaps = await p.evaluate(() => ({ red: document.querySelectorAll('#gaps td.warn').length,
    note: document.querySelector('#gaps .gaps-note')?.textContent || '' }));
  process.stdout.write(JSON.stringify(out));
  await b.close();
})().catch((e) => { process.stderr.write(String(e.stack || e)); process.exit(1); });
