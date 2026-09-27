// render_frames.js kept open: one Chrome for many renders (pipeline/checks.py draws hundreds of motions and
// performances; starting Chrome for each, and a screenshot a frame, took longer than drawing them).
// Reads one JSON request a line on stdin: {"input": lottie json path, "outdir", "frames": [..], "scale"?}
// lays the frames out GRID at a time (a player each, side by side), one screenshot a grid:
// <outdir>/grid_<k>.png, then answers one line on stdout: {"ok": true, "grid": GRID, "cols", "w", "h"}
// (frame i is in grid i // GRID, cell i % GRID, at column cell % cols) or {"error": "..."}.
const fs = require('fs');
const path = require('path');
const readline = require('readline');
const puppeteer = require('puppeteer-core');

const CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const LOTTIE_JS = require.resolve('lottie-web/build/player/lottie.min.js');
const GRID = 12, COLS = 4;

(async () => {
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage();
  await page.setContent('<html><body style="margin:0;background:transparent"><div id="g"></div></body></html>');
  await page.addScriptTag({ path: LOTTIE_JS });
  const lines = readline.createInterface({ input: process.stdin });
  for await (const line of lines) {
    if (!line.trim()) continue;
    try {
      const req = JSON.parse(line);
      const text = fs.readFileSync(req.input, 'utf8');
      const data = JSON.parse(text);
      const w = Math.ceil(data.w), h = Math.ceil(data.h);
      const rows = Math.ceil(GRID / COLS);
      await page.setViewport({ width: w * COLS, height: h * rows, deviceScaleFactor: req.scale || 1 });
      fs.mkdirSync(req.outdir, { recursive: true });
      for (let k = 0; k * GRID < req.frames.length; k++) {
        const chunk = req.frames.slice(k * GRID, (k + 1) * GRID);
        await page.evaluate((json, frames, w, h, cols) => {
          (window.anims || []).forEach((a) => a.destroy());
          const g = document.getElementById('g');
          g.innerHTML = '';
          g.style.cssText = `display:grid;grid-template-columns:repeat(${cols},${w}px);grid-auto-rows:${h}px`;
          window.anims = frames.map((f) => {
            const c = document.createElement('div');
            c.style.cssText = `width:${w}px;height:${h}px;overflow:hidden`;
            g.appendChild(c);
            const a = lottie.loadAnimation({ container: c, renderer: 'svg', loop: false, autoplay: false,
                                             animationData: JSON.parse(json) });
            a.goToAndStop(f, true);
            return a;
          });
        }, text, chunk, w, h, COLS);
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
        await page.screenshot({ path: path.join(req.outdir, `grid_${k}.png`), omitBackground: true, optimizeForSpeed: true,
                                clip: { x: 0, y: 0, width: w * COLS, height: h * Math.ceil(chunk.length / COLS) } });
      }
      process.stdout.write(JSON.stringify({ ok: true, grid: GRID, cols: COLS, w, h }) + '\n');
    } catch (e) {
      process.stdout.write(JSON.stringify({ error: String(e && e.message || e) }) + '\n');
    }
  }
  await browser.close();
})();
