// Render frames of an animated SVG (SMIL) or a Lottie JSON (lottie-web) with the
// locally installed Chrome, to transparent PNGs.
//
// usage: node render_frames.js <svg|lottie> <input> <outdir> <frames,comma,separated> <fps>
const fs = require('fs');
const path = require('path');
const puppeteer = require('puppeteer-core');

const CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const LOTTIE_JS = require.resolve('lottie-web/build/player/lottie.min.js');

async function main() {
  const [mode, input, outdir, framesArg, fpsArg] = process.argv.slice(2);
  if (!['svg', 'lottie'].includes(mode) || !input || !outdir || !framesArg || !fpsArg) {
    console.error('usage: node render_frames.js <svg|lottie> <input> <outdir> <frames> <fps>');
    process.exit(2);
  }
  const frames = framesArg.split(',').map(Number);
  const fps = Number(fpsArg);
  fs.mkdirSync(outdir, { recursive: true });

  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
  try {
    const page = await browser.newPage();
    let width, height;
    if (mode === 'svg') {
      const svg = fs.readFileSync(input, 'utf8');
      await page.setContent(`<html><body style="margin:0;background:transparent">${svg}</body></html>`);
      ({ width, height } = await page.evaluate(() => {
        const s = document.querySelector('svg');
        s.pauseAnimations();
        return { width: s.width.baseVal.value, height: s.height.baseVal.value };
      }));
    } else {
      const data = JSON.parse(fs.readFileSync(input, 'utf8'));
      width = data.w; height = data.h;
      await page.setContent(`<html><body style="margin:0;background:transparent">
        <div id="c" style="width:${width}px;height:${height}px"></div></body></html>`);
      await page.addScriptTag({ path: LOTTIE_JS });
      await page.evaluate((d) => {
        window.anim = lottie.loadAnimation({ container: document.getElementById('c'), renderer: 'svg',
                                             loop: false, autoplay: false, animationData: d });
      }, data);
    }
    // RENDER_SCALE: pixels per canvas px (a closer look at thin lines)
    const scale = Number(process.env.RENDER_SCALE || 1);
    await page.setViewport({ width: Math.ceil(width), height: Math.ceil(height), deviceScaleFactor: scale });

    for (const f of frames) {
      if (mode === 'svg') {
        await page.evaluate((t) => document.querySelector('svg').setCurrentTime(t), f / fps);
      } else {
        await page.evaluate((fr) => window.anim.goToAndStop(fr, true), f);
      }
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
      await page.screenshot({ path: path.join(outdir, `${mode}_${String(f).padStart(3, '0')}.png`),
                              omitBackground: true, clip: { x: 0, y: 0, width, height } });
    }
  } finally {
    await browser.close();
  }
}

main().catch((e) => { console.error(e); process.exit(1); });
