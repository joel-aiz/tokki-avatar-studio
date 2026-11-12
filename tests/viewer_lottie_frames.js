// The maker's lottieFrames in a real page: a tiny Lottie built here (a red rectangle crossing 30 frames, a triangle
// beside it) drawn at three fractions of its length, and what came out printed: how many scenes, their media types,
// whether each is base64 with ink in it, whether they differ, the size of a big Lottie's scene, whether the Lottie
// handed in was left as it was, and whether the hidden box the drawing used is gone. Also that the maker's player
// does not change the Lottie it plays (lottie-web completes the data it is given in place, and the draft's preview is
// kept to be exported).
// usage: node tests/viewer_lottie_frames.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1400, height: 1000 });
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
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
      return res;
    });
    out.errors = errors;
    process.stdout.write(JSON.stringify(out));
  } finally {
    await browser.close();
  }
})();
