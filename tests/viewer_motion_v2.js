// 말로 모션 만들기 on the v2 motions' page: made, changed, kept over a reload, saved; and the channels as the page's tracks.
// usage: node tests/viewer_motion_v2.js <url of rig_test/index.html?view=motions>
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage(), errors = [], out = { errors };
    page.on('pageerror', (e) => errors.push(e.message));
    const said = (re) => page.waitForFunction((s) => new RegExp(s).test(document.getElementById('makeState').textContent), { timeout: 30000 }, re);
    await page.goto(process.argv[2]);
    await page.evaluate(() => { $('makeRequest').value = '손 흔들어 줘'; $('btnMake').click(); });
    await said('시안을 재생');
    await page.evaluate(() => { $('makeState').textContent = ''; $('makeRequest').value = '덜'; $('btnMakeAgain').click(); });
    await said('시안을 재생');
    out.draft = await page.evaluate(() => ({ playing, group: !!document.querySelector('[data-m="draft"]'), face: MOTIONS.draft.studioFace,
      kept: !!localStorage.getItem(DRAFT_KEY), again: Math.max(...made.motion.tracks.elbowR.map((k) => k[1])) === 100 }));
    await page.reload();
    await said('저장하지 않은');
    out.reloaded = await page.evaluate(() => ({ about: $('madeAbout').textContent, playing }));
    await page.evaluate(() => { $('madeName').value = '<b>인사</b>'; $('btnMadeSave').click(); });
    await said('저장했습니다');
    out.saved = await page.evaluate(() => { const b = document.querySelector('#motionBtns button[data-m]');
      return { first: b.querySelector('b').textContent, bold: b.querySelectorAll('b b').length, group: document.querySelector('.motion-group').textContent,
               playing, kept: !!localStorage.getItem(DRAFT_KEY) }; });
    // 운동·춤 wearing a studio face: as long as the motion, at rest at both ends, the face's own motion still listed
    // the most an elbow turns in a frame, a motion each; and how far a swaying figure's feet tilt and leave the floor
    out.elbows = await page.evaluate(() => Object.entries(MOTIONS).filter(([, m]) => m.tracks && m.group !== 'made').map(([k, m]) => [k, Math.max(...Array.from({ length: m.frames }, (_, f) => {
      const [a, b] = [f, f + 1].map((i) => trackState(m, i).angles); return Math.max(...['foreL', 'foreR'].map((e) => Math.abs(b[e] - a[e]))); }))]).filter(([, v]) => v > 50));
    out.sways = await page.evaluate(() => { const W0 = worlds(down); return ['sway'].map((k) => { const m = MOTIONS[k]; let tilt = 0, off = 0;
      for (let f = 0; f <= m.frames; f++) { const st = trackState(m, f), W = worlds(st, true); for (const sd of ['L', 'R']) {
        tilt = Math.max(tilt, Math.abs(st.root.angle + st.angles['thigh' + sd] + st.angles['calf' + sd]));
        off = Math.max(off, Math.abs(apply(W['calf' + sd], apply(inv(W0['calf' + sd]), [RIG.pivots['calf' + sd][0], FLOOR_Y]))[1] - FLOOR_Y)); } } return tilt < 3.1 && off < 1.5; }); });
    out.worn = await page.evaluate(() => Object.keys(POSE_MOTIONS).map((k) => { const face = POSE_FACES[k], m = MOTIONS[k], n = motionEnd(m);
      return [k, m.studioFace === face, !!document.querySelector(`[data-m="auto_${face}"], [data-m="st_${face}"]`), Math.round(motionAt(m, 0).studio.t * 30),
              Math.round(motionAt(m, n).studio.t * 30) === STUDIO_FACE.motions[face].frames]; }));
    // a hop: the feet off the floor by it alone, on it with the knees bent; the first frame the rest pose
    Object.assign(out, await page.evaluate(() => {
      const up = (v) => [[0, 0], [10, v], [20, v], [40, 0]];
      const m = madeMotion({ label: '', frames: 40, face: '', over: 'L', tracks: { hop: up(12), legL: up(20), kneeL: up(20), legR: up(20), kneeR: up(20), elbowL: up(-120) } });
      const W0 = worlds(down), low = (f) => { const W = worlds(motionState(m, f), true);
        return Math.round(Math.max(...['calfL', 'calfR'].map((b) => apply(W[b], apply(inv(W0[b]), [RIG.pivots[b][0], FLOOR_Y]))[1]))); };
      const plain = (s) => s.replace(/(id="|url\(#|href="#)[^")]*/g, '$1');
      const long = madeMotion({ label: '', frames: 120, face: 'smile', over: '', tracks: { head: [[0, 0], [60, 4], [120, 0]] } });
      return { face: [60, 120].map((f) => Math.round(motionState(long, f).studio.t * 30)), feet: [low(15), low(40)], rest: plain(rigSvg(motionState(m, 0))) === plain(rigSvg({ ...clone(down), moving: true })) };
    }));
    await page.reload();
    await page.waitForFunction(() => document.querySelector('[data-m^="m2_"]'), { timeout: 30000 });
    out.after = await page.evaluate(() => document.querySelectorAll('[data-m^="m2_"]').length);
    // a kept one changed and saved over, put in the trash and back; a built-in one has neither button
    const cards = () => document.querySelectorAll('[data-m^="m2_"]').length;
    await page.evaluate(`window.cards = ${cards}`);
    out.code = await page.evaluate(() => { play('st_wave'); return [$('btnMadeEdit').hidden, $('btnMadeTrash').hidden]; });
    out.edit = await page.evaluate(() => { document.querySelector('[data-m^="m2_"]').click(); $('btnMadeEdit').click();
      return { title: $('makeTitle').textContent, save: $('btnMadeSave').textContent, name: $('madeName').value }; });
    await page.evaluate(() => { $('makeRequest').value = '덜'; $('btnMakeAgain').click(); });
    await said('시안을 재생');
    await page.evaluate(() => { $('makeState').textContent = ''; $('btnMadeSave').click(); });
    await said('저장했습니다');
    await page.waitForFunction(() => $('btnTrash').textContent === '휴지통 1');
    out.over = await page.evaluate(() => ({ cards: cards(), trash: $('btnTrash').textContent, less: Math.max(...Object.values(kept2)[0].tracks.elbowR.map((k) => k[1])) === 100 }));
    await page.evaluate(() => $('btnMadeTrash').click());
    await said('옮겼습니다');
    out.binned = await page.evaluate(() => ({ cards: cards(), trash: $('btnTrash').textContent, playing }));
    await page.evaluate(() => { $('btnTrash').click(); document.querySelector('#trashList [data-do="restore"]').click(); });
    await said('복구했습니다');
    out.back = await page.evaluate(() => ({ cards: cards(), trash: $('btnTrash').textContent }));
    console.log(JSON.stringify(out));
  } finally { await browser.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
