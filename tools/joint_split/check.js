// The joint split checks in a headless Chrome (check.py runs it): each case of cases.json on its avatar and pose,
// through the page's JC measures. With --selftest, each case's "old" (what an earlier version did) is put back first:
// the check must fail then, or it would not have caught the problem.
//
//   node check.js <page url> <input.json: {"cases": [...], "selections": {combo: selection}}> [--selftest]
// prints one JSON line per case: {"id", "values": [{"layer", "value"}], "worst", "ok", "error"?}
const puppeteer = require('puppeteer-core');

const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

(async () => {
  const [url, input, flag] = process.argv.slice(2);
  const { cases, selections } = JSON.parse(require('fs').readFileSync(input, 'utf8'));
  const selftest = flag === '--selftest';
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(url + '?check');
    await page.waitForFunction(() => window.JC, { timeout: 30000 });
    for (const c of cases) {
      if (selftest && !c.old) continue;
      try {
        const values = await page.evaluate(async (c, selection, selftest) => {
          JC.reset();
          await JC.load(c.combo, selection);
          JC.set(c.set);
          if (selftest) JC.set(c.old);
          // poses: a bend shows its fault on one side only (the outside), so both ways are measured
          const poses = c.poses || [c.pose], out = [];
          for (const [i, pose] of poses.entries()) {
            const args = { rootCover: [c.limb, pose], staticJunk: [c.limb, pose], startGap: [c.limb, pose], skirtSpread: [pose], stayArea: [c.limb, pose], midShape: [c.limb, pose], bendOut: [c.limb, pose], apartTip: [c.limb], underPeek: [c.limb, pose], torsoStill: [pose], rest: [],
                           order: [pose], ui: [], cutEdge: [c.limb], tangentPast: [c.limb], bareBeside: [c.limb], shoulderStill: [c.limb, pose], handWhole: [c.limb], lowerNotch: [c.limb] }[c.check];
            for (const g of await JC[c.check](...args))
              out.push({ layer: poses.length > 1 ? `${g.layer} @${JSON.stringify(pose)}` : g.layer,
                         value: c.metric ? g[c.metric] : g.value, detail: g.detail });
          }
          return out;
        }, c, selections[c.combo], selftest);
        const nums = values.map((v) => v.value);
        const worst = !nums.length ? null : 'min' in c.pass ? Math.min(...nums) : Math.max(...nums);
        const ok = worst !== null && ('min' in c.pass ? worst >= c.pass.min : worst <= c.pass.max);
        console.log(JSON.stringify({ id: c.id, values, worst, ok }));
      } catch (e) {
        console.log(JSON.stringify({ id: c.id, values: [], worst: null, ok: false, error: String(e.message || e) }));
      }
    }
  } finally {
    await browser.close();
  }
})();
