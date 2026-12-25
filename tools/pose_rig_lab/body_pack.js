// The 리깅 테스트 page's motionData of an outfit over several motions, to a file (body_pack.py makes the engine's of it).
// usage: node tools/pose_rig_lab/body_pack.js <out.json> <setupNNN | {"top","bottom","shoes","socks"}> <motion,motion,...>
const puppeteer = require('../node_modules/puppeteer-core'), fs = require('fs'), path = require('path');
(async () => {
  const [out, outfit, names] = process.argv.slice(2);
  const b = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const p = await b.newPage();
    await p.goto('file://' + path.resolve(__dirname, '../../catalog/rig_test/index.html'));
    const put = await p.evaluate((outfit) => {
      const worn = outfit.startsWith('{') ? JSON.parse(outfit) : setupWorn(outfit); sampleOn = true; wear(worn);
      // (a picker takes no name it has not: the sample was worn in its place)
      const is = { top: $('outfitV2'), bottom: $('outfitV2Bottom'), shoes: $('outfitShoes'), socks: $('outfitSocks') };
      const off = Object.keys(is).filter((k) => is[k].value !== (worn[k] || ''));
      return off.length || !(worn.top || worn.bottom) ? { off } : Object.keys(MOTIONS);
    }, outfit);
    if (!Array.isArray(put)) throw new Error(`no such outfit: ${outfit} ${put.off}`);
    const told = { motions: {} };
    for (const name of names.split(',')) {  // (one at a time: together they are more than a call can carry)
      if (!put.includes(name)) throw new Error('no motion ' + name);
      const got = await p.evaluate((n) => motionData(n), name);
      told.xform = got.xform; Object.assign(told.motions, got.motions);
    }
    fs.writeFileSync(out, JSON.stringify(told));
  } finally { await b.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
