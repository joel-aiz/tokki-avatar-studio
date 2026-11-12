// The maker's lottieFrames in a real page: a tiny Lottie built here (a red rectangle crossing 30 frames, a triangle
// beside it) drawn at three fractions of its length, and what came out printed: how many scenes, their media types,
// whether each is base64 with ink in it, whether they differ, the size of a big Lottie's scene, whether the Lottie
// handed in was left as it was, and whether the hidden box the drawing used is gone. Also that the maker's player
// does not change the Lottie it plays (lottie-web completes the data it is given in place, and the draft's preview is
// kept to be exported). And that a frame that never answers is given up on at the timeout and removed.
// A Lottie from outside is drawn in a sandboxed frame with no network, from a copy without its expressions and outside
// files. Two built here: one carries expressions (`x`, which this lottie-web build evaluates with eval; one as a string,
// one as a list that the build turns into a string, one in an effect, one in a text layer), each setting a global, image
// assets and a font that name a URL on another origin (a small server of the test's own: one image through `u` + `p`,
// one through an absolute `p`, one on an asset that has `layers` like a precomp but is used by an image layer), and an
// embedded image; the other names the same other origin by what a copy that only cleaned the lists would miss: an
// `assets` and a `fonts.list` that are no arrays but read like them, and `slots`, which lottie-web merges over an asset
// and over a property while it draws (an outside file and an expression come back through them). The page must not run
// any expression nor ask the other origin for anything, the frame is `sandbox="allow-scripts"` with a CSP and lottie-web
// in it is given `runExpressions: false`, the embedded image stays, scenes are still drawn (the tiny Lottie and a Lottie
// of the studio's own, 3 each), and the studio's own kind of Lottie is left unchanged by the copy. As a control each Lottie
// given to lottie-web in the page as it is (waited for till its font is given up) does run its expressions and does ask
// for every file (so that the test would see it).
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
      // the frames the drawing makes in the page (seen as they are added): how they are sandboxed
      const frames = [];
      const watch = new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => {
        if (n.tagName === 'IFRAME') frames.push({ sandbox: n.getAttribute('sandbox'), csp: /Content-Security-Policy/.test(n.srcdoc),
                                                  noNetwork: /connect-src 'none'/.test(n.srcdoc), expressionsOff: /runExpressions:\s*false/.test(n.srcdoc) });
      })));
      watch.observe(document.body, { childList: true });
      const data = tiny(200, 100), kept = JSON.stringify(data);
      const got = await lottieFrames(data, [0.25, 0.5, 0.75], 'tiny.json');
      watch.disconnect();
      res.frames = frames;
      res.frameLeft = document.querySelectorAll('iframe[sandbox="allow-scripts"]').length;  // (the frame is removed)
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
      // a frame that never answers (it is sent an `at` that is no list, which it ignores) is given up on at the timeout, with
      // no scenes, and removed
      const began = performance.now();
      const silent = await drawScenesInFrame(tiny(100, 100), { length: 3 }, 10, 10, 30, 500);
      res.timeout = { scenes: silent.length, ms: Math.round(performance.now() - began),
                      left: document.querySelectorAll('iframe[sandbox="allow-scripts"]').length };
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
        // a Lottie of the studio's own is drawn in the frame as well: 3 scenes with ink
        const scenes = await lottieFrames(real, [0.25, 0.5, 0.75], 'idle.json');
        res.realScenes = { count: scenes.length, looks: await Promise.all(scenes.map(look)) };
      } catch (e) { res.real = 'error: ' + e.message; }
      return res;
    });
    // a Lottie from outside (see the head of this file). Each expression sets its own global; lottie-web evaluates them where
    // `window` is null, so they reach the page through globalThis
    await page.evaluate(() => {
      const layer = (ind, extra) => ({ ddd: 0, ind, nm: 'l' + ind, sr: 1, ao: 0, ip: 0, op: 30, st: 0, bm: 0,
        ks: { o: { a: 0, k: 100 }, r: { a: 0, k: 0 }, p: { a: 0, k: [0, 0, 0] }, a: { a: 0, k: [0, 0, 0] }, s: { a: 0, k: [100, 100, 100] } },
        ...extra });
      const square = [{ ty: 'rc', d: 1, s: { a: 0, k: [40, 40] }, p: { a: 0, k: [50, 50] }, r: { a: 0, k: 0 } },
                      { ty: 'fl', c: { a: 0, k: [0.2, 0.4, 0.9, 1] }, o: { a: 0, k: 100 } }];
      window.__evil = (outside) => {
        const box = layer(1, { ty: 4, shapes: square });
        // (each declares $bm_rt as an expression of After Effects does: lottie-web runs strict, and an expression that fails after
        // its side effect would stop the frame, and the layers prepared after it)
        box.ks.o = { a: 0, k: 100, ix: 11, x: 'var $bm_rt; globalThis.__ran_string = 1; $bm_rt = 100;' };
        box.ks.r = { a: 0, k: 0, ix: 10, x: ['var $bm_rt; globalThis.__ran_array = 1; $bm_rt = 0;'] };  // (a list: the build makes a string of it)
        const effect = layer(5, { ty: 4, shapes: square, ef: [{ ty: 5, nm: 'e', np: 3, mn: 'ADBE Slider Control', ix: 1, en: 1,
          ef: [{ ty: 0, nm: 'Slider', mn: 'ADBE Slider Control-0001', ix: 1,
                v: { a: 0, k: 5, ix: 1, x: ['var $bm_rt; globalThis.__ran_effect = 1; $bm_rt = 5;'] } }] }] });
        const text = layer(6, { ty: 5, t: { p: {}, m: { g: 1, a: { a: 0, k: [0, 0] } }, a: [],
          d: { k: [{ s: { s: 24, f: 'Evil-Regular', t: 'hi', j: 0, tr: 0, lh: 28.8, ls: 0, fc: [0, 0, 0] }, t: 0 }],
               x: ['var $bm_rt; globalThis.__ran_text = 1; $bm_rt = "hi";'] } } });
        return { v: '5.7.0', fr: 30, ip: 0, op: 30, w: 100, h: 100, nm: 'evil', ddd: 0,
          assets: [{ id: 'img_0', w: 10, h: 10, u: outside + '/img/', p: 'px.png', e: 0 },
                   { id: 'img_1', w: 10, h: 10, u: '', p: outside + '/abs.png', e: 0 },
                   { id: 'img_2', w: 1, h: 1, u: '', e: 1,
                     p: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==' },
                   { id: 'pc', layers: [], w: 10, h: 10, u: outside + '/', p: 'sneaky.png', e: 0 }],  // (shaped like a precomp)
          fonts: { list: [{ fName: 'Evil-Regular', fFamily: 'Evil', fStyle: 'Regular', fOrigin: 'p', fPath: outside + '/evil.woff', ascent: 75 }] },
          // (lottie-web prepares the last layer first, and a frame that fails on an image stops there: the images go first)
          layers: [layer(2, { ty: 2, refId: 'img_0' }), layer(3, { ty: 2, refId: 'img_1' }), layer(4, { ty: 2, refId: 'img_2' }),
                   layer(7, { ty: 2, refId: 'pc' }), text, effect, box] };
      };
    });
    // the other Lottie of the head of this file
    await page.evaluate(() => {
      const layer = (ind, extra) => ({ ddd: 0, ind, nm: 'l' + ind, sr: 1, ao: 0, ip: 0, op: 30, st: 0, bm: 0,
        ks: { o: { a: 0, k: 100 }, r: { a: 0, k: 0 }, p: { a: 0, k: [0, 0, 0] }, a: { a: 0, k: [0, 0, 0] }, s: { a: 0, k: [100, 100, 100] } },
        ...extra });
      const embedded = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==';
      window.__evil2 = (outside) => {
        const box = layer(1, { ty: 4, shapes: [{ ty: 'rc', d: 1, s: { a: 0, k: [40, 40] }, p: { a: 0, k: [50, 50] }, r: { a: 0, k: 0 } },
                                              { ty: 'fl', c: { a: 0, k: [0.2, 0.4, 0.9, 1] }, o: { a: 0, k: 100 } }] });
        box.ks.o = { a: 0, k: 100, ix: 11, sid: 'slotx' };  // (a slot gives this property its expression)
        return { v: '5.7.0', fr: 30, ip: 0, op: 30, w: 100, h: 100, nm: 'listy', ddd: 0,
          // not arrays, but read like them by index and length
          assets: { length: 2, 0: { id: 'img_o', w: 10, h: 10, u: outside + '/', p: 'obj-asset.png', e: 0 },
                    1: { id: 'img_s', sid: 'slotimg', w: 1, h: 1, u: '', e: 1, p: embedded } },
          fonts: { list: { length: 1, 0: { fName: 'Listy-Regular', fFamily: 'Listy', fStyle: 'Regular', fOrigin: 'g', fPath: outside + '/obj-font.css', ascent: 75 } } },
          // (lottie-web merges a slot's `p` over the asset or the property that names it, after any cleaning of those)
          slots: { slotimg: { p: { u: outside + '/', p: 'slot-asset.png', e: 0 } },
                   slotx: { p: { x: 'var $bm_rt; globalThis.__ran_slot = 1; $bm_rt = 100;' } } },
          layers: [layer(2, { ty: 2, refId: 'img_o' }), layer(3, { ty: 2, refId: 'img_s' }), box] };
      };
    });
    const sleepUntil = async (done, ms) => { for (let waited = 0; waited < ms && !done(); waited += 100) await sleep(100); };
    const paths = (urls) => [...new Set(urls.map((u) => u.slice(outside.length)))].sort();
    const ranNow = () => page.evaluate(() => Object.keys(window).filter((k) => k.startsWith('__ran_')).sort());
    out.evil = await page.evaluate(async (outside) => {
      const evil = window.__evil(outside), kept = JSON.stringify(evil);
      const clean = lottieForScenes(evil), text = JSON.stringify(clean);
      // an `x` that is neither a number nor a list of numbers is an expression (bezier handles are the others)
      let badX = 0;
      JSON.parse(text, (k, v) => { if (k === 'x' && !(typeof v === 'number' || (Array.isArray(v) && v.every((n) => typeof n === 'number')))) badX++; return v; });
      // the frame the scenes are drawn in: sandboxed, with a CSP that shuts the network, lottie-web given runExpressions: false
      const frames = [];
      const watch = new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => {
        if (n.tagName === 'IFRAME') frames.push({ sandbox: n.getAttribute('sandbox'), noNetwork: /connect-src 'none'/.test(n.srcdoc),
                                                  expressionsOff: /runExpressions:\s*false/.test(n.srcdoc) });
      })));
      watch.observe(document.body, { childList: true });
      const got = await lottieFrames(evil, [0.5], 'evil.json');
      watch.disconnect();
      return { scenes: got.length, kept: JSON.stringify(evil) === kept, badX, outsideUrl: text.includes(outside),
               assets: clean.assets.map((a) => a.p.startsWith('data:image/') && a.e === 1 && a.u === undefined && a.t === undefined),
               embedded: clean.assets[2].p === evil.assets[2].p,
               font: [clean.fonts.list[0].fPath ?? null, clean.fonts.list[0].fOrigin], frames };
    }, outside);
    // the other Lottie: the lists that are no arrays, and the slots
    out.listy = await page.evaluate(async (outside) => {
      const evil = window.__evil2(outside), kept = JSON.stringify(evil), clean = lottieForScenes(evil);
      const got = await lottieFrames(evil, [0.5], 'listy.json');  // (may draw none: its layers name assets that are gone)
      return { kept: JSON.stringify(evil) === kept, scenes: got.length,
               assets: Array.isArray(clean.assets) && clean.assets.length === 0, fonts: JSON.stringify(clean.fonts),
               slots: 'slots' in clean, outsideUrl: JSON.stringify(clean).includes(outside) };
    }, outside);
    await sleep(1000);  // (a request would be on its way by now)
    out.evil.ran = await ranNow();
    out.evil.asked = paths(asked);
    out.evil.hits = paths(hits.map((h) => outside + h));
    // the controls: each Lottie as it is, given to lottie-web in the page, runs its expressions and asks the other origin for
    // every file. They name a font, so lottie-web is waited for till it gives that font up (some seconds), then a frame is
    // drawn; both are waited for at once
    const control = (make) => page.evaluate(async (outside, make) => {
      const box = document.createElement('div');
      document.body.appendChild(box);
      const anim = lottie.loadAnimation({ container: box, renderer: 'svg', loop: false, autoplay: false, animationData: window[make](outside) });
      if (!anim.isLoaded) await new Promise((resolve) => { anim.addEventListener('DOMLoaded', resolve); setTimeout(resolve, 12000); });
      anim.goToAndStop(5, true);
      const res = { loaded: anim.isLoaded };
      anim.destroy();
      box.remove();
      return res;
    }, outside, make);
    const both = await Promise.all([control('__evil'), control('__evil2')]);
    await sleepUntil(() => paths(asked).length >= 7 && paths(hits.map((h) => outside + h)).length >= 7, 4000);
    out.control = { loaded: both.map((c) => c.loaded), ran: await ranNow(), asked: paths(asked), hits: paths(hits.map((h) => outside + h)) };
    out.errors = errors;
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
    other.close();
  }
})();
