// The 리깅 테스트's 얼굴: the face lab's 방향 card (tools/face_turn_lab) as it is. The gaze's stick moves the pupils and pulls
// the head by 시선 따라 머리도, the head's stick turns the face, 고개 기울임 turns the head bone, 재생 plays and 정면으로 ends it;
// a pose keeps the face, 초기화 clears it. usage: node tests/viewer_rig_face.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const b = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const p = await b.newPage(); await p.setViewport({ width: 1280, height: 900 }); const errors = []; p.on('pageerror', (e) => errors.push(e.message));
  await p.goto(process.argv[2]);
  const r = {};
  const drag = async (sel, fx, fy) => { const bb = await (await p.$(sel)).boundingBox();
    await p.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2); await p.mouse.down();
    await p.mouse.move(bb.x + bb.width * fx, bb.y + bb.height * fy, { steps: 4 }); await p.mouse.up(); };
  await p.click('#labNav button[data-pane="look"]');
  // the mouth and the hair go with the head as the eyes do (a second warpD, the outfit fit's, once took the face's place
  // and read no H or V: the mouth's centre was NaN and the mouth stayed put)
  r.parts = await p.evaluate(() => {
    const at = (fc) => { const m = faceMarkup(fc); return Object.fromEntries(["eye", "nose", "mouth", "teeth", "front_hair"].map((k) => [k, m[k]])); };
    const rest = at({}), turned = at({ turn: -0.55, pitch: 0.55 });
    return { mouthC: MOUTH_C.every(Number.isFinite), noNaN: !Object.values(turned).some((v) => v.includes("NaN")),
      moved: Object.keys(rest).filter((k) => rest[k] !== turned[k]) };
  });
  r.card = await p.evaluate(() => ({
    title: document.querySelector('.face-card h3').textContent.replace(/\s+/g, ' ').trim(),
    joys: [...document.querySelectorAll('.face-card .joy > b')].map((x) => x.textContent),
    ends: [...document.querySelectorAll('.face-card .joy-end')].map((x) => x.textContent),
    sliders: [...document.querySelectorAll('.face-card label.s')].map((x) => x.textContent.trim()),
    knob: getComputedStyle(document.querySelector('.face-card .joy-knob')).backgroundColor }));
  const rig = () => p.$eval('#rig', (e) => e.innerHTML), base = await rig();
  await drag('#joy-look', 0.85, 0.5);
  r.follow = await p.evaluate(() => ({ gx: state.face.gx, turn: state.face.turn }));
  await drag('#joy-head', 0.5, 0.85);
  r.head = await p.evaluate(() => ({ pitch: state.face.pitch, turn: state.face.turn }));
  await p.$eval('#face_tilt', (i) => { i.value = 1; i.dispatchEvent(new Event('input')); });
  r.tilt = await p.evaluate(() => state.angles.head);
  r.changed = (await rig()) !== base;
  await p.click('#btnFacePlay'); await new Promise((ok) => setTimeout(ok, 600));
  r.play = await p.evaluate(() => ({ on: !!facePlaying, gx: state.face.gx }));
  await p.click('#btnFaceFront');
  r.front = await p.evaluate(() => ({ on: !!facePlaying, gx: state.face.gx, turn: state.face.turn, head: state.angles.head }));
  await drag('#joy-look', 0.85, 0.5);
  await p.click('#labNav button[data-pane="pose"]'); await p.click('#poseBtns button[data-p="동작03"]');
  r.keptOnPose = await p.evaluate(() => !!state.face && state.face.gx > 0.5);
  r.poseFaceSliders = await p.evaluate(() => document.querySelectorAll('#sliders [id^="s_face"]').length);
  await p.click('#btnRigReset'); r.resetFace = await p.evaluate(() => state.face || null);
  process.stdout.write(JSON.stringify({ errors, r })); await b.close();
})();
