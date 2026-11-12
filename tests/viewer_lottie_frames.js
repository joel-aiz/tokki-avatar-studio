// The maker's lottieFrames in a real page: a tiny Lottie built here (a red rectangle crossing 30 frames, a triangle
// beside it) drawn at three fractions of its length, and what came out printed: how many scenes, their media types,
// whether each is base64 with ink in it, whether they differ, the size of a big Lottie's scene, whether the Lottie
// handed in was left as it was, and whether the hidden box the drawing used is gone. Also that the maker's player
// does not change the Lottie it plays (lottie-web completes the data it is given in place, and the draft's preview is
// kept to be exported).
// A Lottie from outside is drawn without its expressions and outside files: one built here carries an expression
// (`x`, which this lottie-web build evaluates with eval) that sets window.__ran, an image asset and a font that name
// a URL on another origin (a small server of the test's own), and an embedded image. The page must not run the
// expression nor ask the other origin for anything, the embedded image stays, and the studio's own kind of Lottie
// is left unchanged by the copy. As a control the same Lottie given to lottie-web as it is does run the expression and
// does ask (so that the test would see it).
// usage: node tests/viewer_lottie_frames.js <viewer url>
const http = require('http');
const puppeteer = require('../tools/node_modules/puppeteer-core');

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

(async () => {
  const [url] = process.argv.slice(2);
  // the other origin: every request it gets is counted
  const hits = [];
  const other = http.createServer((req, res) => {
    hits.push(req.url);
    res.setHeader('Access-Control-Allow-Origin', '*');
    res.statusCode = 404;
    res.end();
  });
  await new Promise((resolve) => other.listen(0, '127.0.0.1', resolve));
  const outside = `http://127.0.0.1:${other.address().port}`;
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1400, height: 1000 });
    const errors = [];
    const asked = [];  // (what the page asked the other origin for)
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    page.on('request', (r) => { if (r.url().startsWith(outside)) asked.push(r.url()); });
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.evaluate(() => window.studioSetsReady);
    const out = await page.evaluate(async () => {
      const tiny = (w, h) => ({ v: '5.7.0', fr: 30, ip: 0, op: 30, w, h, nm: 'tiny', ddd: 0, assets: [], layers: [{
        ddd: 0, ind: 1, ty: 4, nm: 'box', sr: 1,
        ks: { o: { a: 0, k: 100 }, r: { a: 0, k: 0 }, a: { a: 0, k: [0, 0, 0] }, s: { a: 0, k: [100, 100, 100] },
              p: { a: 1, k: [{ t: 0, s: [w * 0.1, h / 2, 0], i: { x: [1], y: [1] }, o: { x: [0], y: [0] } }, { t: 30, s: [w * 0.9, h / 2, 0] }] } },
        ao: 0, ip: 0, op: 30, st: 0, bm: 0,
        shapes: [{ ty: 'rc', d: 1, s: { a: 0, k: [w * 0.2, h * 0.4] }, p: { a: 0, k: [0, 0] }, r: { a: 0, k: 0 } },
                 { ty: 'sh', ks: { a: 0, k: { i: [[0, 0], [0, 0], [0, 0]], o: [[1, 1], [2, 2], [3, 3]],
                                              v: [[0, 0], [w * 0.1, 0], [w * 0.1, h * 0.1]], c: true } } },
                 { ty: 'fl', c: { a: 0, k: [0.9, 0.1, 0.1, 1] }, o: { a: 0, k: 100 } }] }] });
      // the scene as an image again: its size and how many of its pixels are not white
      const look = (g) => new Promise((resolve) => {
        const im = new Image();
        im.onload = () => {
          const c = document.createElement('canvas');
          c.width = im.naturalWidth; c.height = im.naturalHeight;
          const x = c.getContext('2d');
          x.drawImage(im, 0, 0);
          const d = x.getImageData(0, 0, c.width, c.height).data;
          let ink = 0;
          for (let i = 0; i < d.length; i += 4) if (d[i + 3] && (d[i] < 250 || d[i + 1] < 250 || d[i + 2] < 250)) ink++;
          resolve({ size: [c.width, c.height], ink: ink > 0 });
        };
        im.onerror = () => resolve(null);
        im.src = g.url;
      });
      const res = {};
      const data = tiny(200, 100), kept = JSON.stringify(data);
      const got = await lottieFrames(data, [0.25, 0.5, 0.75], 'tiny.json');
      res.count = got.length;
      res.mediaTypes = got.map((g) => g.mediaType);
      res.base64 = got.map((g) => /^[A-Za-z0-9+/]+=*$/.test(g.data) && g.data.length > 100);
      res.urls = got.map((g) => g.url === 'data:image/png;base64,' + g.data);
      res.names = got.map((g) => g.name);
      res.differ = new Set(got.map((g) => g.data)).size;
      res.looks = await Promise.all(got.map(look));
      res.kept = JSON.stringify(data) === kept;  // (lottie-web completed a copy)
      // a big Lottie: the longer side 1024 at most, the shape kept
      const big = await lottieFrames(tiny(2048, 1024), [0.5]);
      res.big = (await Promise.all(big.map(look))).map((l) => l && l.size);
      // nothing to draw: no scenes, no error
      res.empty = [(await lottieFrames({}, [0.5])).length, (await lottieFrames(tiny(200, 100), [])).length];
      res.left = document.querySelectorAll('body > div[style*="-99999px"]').length;  // (the hidden box is removed)
      // the maker's player plays a copy: the data of the preview kept in the cache stays what the server sent
      const played = tiny(200, 100), before = JSON.stringify(played);
      playCreateLottie(played);
      res.playKept = JSON.stringify(played) === before;
      // the copy lottie-web is given leaves a Lottie of the studio's kind as it is (bezier handles are `x` too, but numbers)
      res.cleanSame = JSON.stringify(lottieForScenes(data)) === kept;
      try {
        const { data: real } = await composeMotion(effectiveSelection(selection), 'idle');
        res.real = real ? JSON.stringify(lottieForScenes(real)) === JSON.stringify(real) : null;
      } catch (e) { res.real = 'error: ' + e.message; }
      return res;
    });
    // a Lottie from outside: an expression that sets window.__ran, an image and a font that name another origin, an
    // embedded image
    await page.evaluate(() => {
      const layer = (ind, extra) => ({ ddd: 0, ind, nm: 'l' + ind, sr: 1, ao: 0, ip: 0, op: 30, st: 0, bm: 0,
        ks: { o: { a: 0, k: 100 }, r: { a: 0, k: 0 }, p: { a: 0, k: [0, 0, 0] }, a: { a: 0, k: [0, 0, 0] }, s: { a: 0, k: [100, 100, 100] } },
        ...extra });
      // (withFont: a Lottie that names a font file is not drawn till lottie-web has waited for the file, some seconds when it
      // never comes, so the control that wants a frame at once leaves it out)
      window.__evil = (outside, withFont = true) => {
        const box = layer(1, { ty: 4, shapes: [{ ty: 'rc', d: 1, s: { a: 0, k: [40, 40] }, p: { a: 0, k: [50, 50] }, r: { a: 0, k: 0 } },
                                              { ty: 'fl', c: { a: 0, k: [0.2, 0.4, 0.9, 1] }, o: { a: 0, k: 100 } }] });
        // (an expression; lottie-web evaluates it where `window` is null, so it reaches the page through globalThis)
        box.ks.o = { a: 0, k: 100, ix: 11, x: 'globalThis.__ran = 1; $bm_rt = 100;' };
        return { v: '5.7.0', fr: 30, ip: 0, op: 30, w: 100, h: 100, nm: 'evil', ddd: 0,
          assets: [{ id: 'img_0', w: 10, h: 10, u: outside + '/img/', p: 'px.png', e: 0 },
                   { id: 'img_1', w: 10, h: 10, u: '', p: outside + '/abs.png', e: 0 },
                   { id: 'img_2', w: 1, h: 1, u: '', e: 1,
                     p: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==' }],
          ...(withFont ? { fonts: { list: [{ fName: 'Evil-Regular', fFamily: 'Evil', fStyle: 'Regular', fOrigin: 'p', fPath: outside + '/evil.woff', ascent: 75 }] } } : {}),
          // (lottie-web prepares the last layer first, and a frame that fails on an image stops there: the shape goes last)
          layers: [layer(2, { ty: 2, refId: 'img_0' }), layer(3, { ty: 2, refId: 'img_1' }), layer(4, { ty: 2, refId: 'img_2' }), box] };
      };
    });
    const sleepUntil = async (done, ms) => { for (let waited = 0; waited < ms && !done(); waited += 100) await sleep(100); };
    out.evil = await page.evaluate(async (outside) => {
      delete window.__ran;
      const evil = window.__evil(outside), kept = JSON.stringify(evil);
      const clean = lottieForScenes(evil), text = JSON.stringify(clean);
      const got = await lottieFrames(evil, [0.5], 'evil.json');
      return { scenes: got.length, kept: JSON.stringify(evil) === kept,
               expression: text.includes('__ran') || text.includes('"x":"'), outsideUrl: text.includes(outside),
               emptied: clean.assets.slice(0, 2).map((a) => a.p.startsWith('data:image/') && a.e === 1 && a.u === undefined),
               embedded: clean.assets[2].p === evil.assets[2].p && clean.assets[2].e === 1,
               font: [clean.fonts.list[0].fPath ?? null, clean.fonts.list[0].fOrigin] };
    }, outside);
    await sleep(1000);  // (a request would be on its way by now)
    out.evil.ran = await page.evaluate(() => typeof window.__ran);
    out.evil.asked = asked.length;
    out.evil.hits = hits.length;
    // the control: the same Lottie as it is, given to lottie-web, runs the expression and asks the other origin
    out.control = await page.evaluate((outside) => {
      const box = document.createElement('div');
      document.body.appendChild(box);
      const anim = lottie.loadAnimation({ container: box, renderer: 'svg', loop: false, autoplay: false, animationData: window.__evil(outside, false) });
      anim.goToAndStop(5, true);
      const ran = typeof window.__ran;
      anim.destroy();
      box.remove();
      return { ran };
    }, outside);
    await sleepUntil(() => asked.length > 0 && hits.length > 0, 4000);
    out.control.asked = asked.length;
    out.control.hits = hits.length;
    out.errors = errors;
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
    other.close();
  }
})();
