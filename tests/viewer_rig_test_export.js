// The 리깅 테스트's Lottie 내보내기, pressed: off till a motion is picked; the note says where the file is; the bones shown
// on the page (보기 옵션) are not in it. usage: node tests/viewer_rig_test_export.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const b = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const p = await b.newPage(); const errors = [];
    p.on('pageerror', (e) => errors.push(e.message));
    await p.goto(process.argv[2]);
    const st = () => p.evaluate(() => ({ off: btnExport.disabled, note: exportNote.textContent }));
    const out = { start: await st() };
    await p.evaluate(() => { showBones.checked = true; document.querySelector('#motionBtns button[data-m="st_wave"]').click(); });
    out.picked = await st();
    await p.evaluate(() => btnExport.click());
    await p.waitForFunction(() => /^(저장함|내보내지)/.test(exportNote.textContent), { timeout: 60000 });
    out.done = await st();
    await p.evaluate(() => btnExportData.click());
    await p.waitForFunction(() => /_data\.json|^내보내지/.test(exportNote.textContent), { timeout: 60000 });
    out.data = await st();
    out.bones = await p.evaluate(() => showBones.checked);
    process.stdout.write(JSON.stringify({ out, errors }));
  } finally { await b.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
