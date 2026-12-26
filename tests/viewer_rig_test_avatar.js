// The 리깅 테스트 wearing 편집's avatar: what is behind the body is drawn over the backdrop, a barbell goes while the arms
// move, what has no v2 is said. usage: node tests/viewer_rig_test_avatar.js <page url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
(async () => {
  const b = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const p = await b.newPage(); const errors = [];
    p.on('pageerror', (e) => errors.push(e.message));
    await p.goto(process.argv[2]);
    const out = await p.evaluate(async () => {
      sampleOn = false;
      window.postMessage({ type: 'rig-test:avatar', top: null, bottom: null, shoes: null, setup: null,
        selection: { hair: 'hair001', bditem: 'backitem003', bddeco: 'item013', socks: 'socks099' } }, '*');
      await new Promise((r) => setTimeout(r, 100));
      await Promise.all(['idle', 'wave'].map(askAvatar));
      const worn = (f) => {
        const d = new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg">${rigSvg(motionAt(MOTIONS.st_wave, f))}</svg>`, 'image/svg+xml');
        const all = [...d.querySelectorAll('*')], back = all.findIndex((e) => (e.getAttribute('d') || '').startsWith('M0 20C'));
        return all.map((e, i) => [e.dataset?.worn, i > back]).filter(([w]) => w);
      };
      // (a checked skirt, a striped pair of trousers: 1.2 MB and 0.75 MB a frame played at 9 to 20 frames a second)
      sampleOn = true;
      const size = ['bottom/bottom011', 'bottom/bottom024'].map((id) => {
        $('outfitV2Bottom').value = id; $('hipMode').value = hipOf(id); v2Cache = null;
        return rigSvg(motionAt(MOTIONS.lunge, 30)).length;
      });
      sampleOn = false;
      // (an item's own moves saved in the studio: the same avatar told again with one more save is asked again)
      const tell = async (moves) => { const was = avatarAsk; window.postMessage({ type: 'rig-test:avatar', selection: editSelection, moves }, '*');
        await new Promise((r) => setTimeout(r, 100)); return avatarAsk !== was; };
      const again = [await tell(0), await tell(1), await tell(1)];
      await askAvatar('idle'); await askAvatar('wave');
      return { size, again, frames: [0, 30, 60].map(worn), note: avatarNote.textContent || document.getElementById('avatarNote').textContent };
    });
    process.stdout.write(JSON.stringify({ out, errors }));
  } finally { await b.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
