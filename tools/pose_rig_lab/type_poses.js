// For the type check (type_check.py): the lab page in Chrome, each item worn in each pose, painted by what it is, not by
// its colors: a top red, a bottom blue, shoes, socks and the head yellow, skin and the rest black.
//
// usage: node type_poses.js <page .html> <out folder> <{"<slot>/<item>": its original's .svg}, JSON> <poses, JSON>
//   -> <out>/<slot>~<item>.png: the original (its alpha, white), then the poses, beside each other, SCALE px a unit; none for an item not
//   in parts v2, its name printed
const puppeteer = require('puppeteer-core'), fs = require('fs');
const SCALE = 5, VIEW = [20, 100, 160, 180];

async function main() {
  const [page, out, items, poses] = process.argv.slice(2), left = Object.entries(JSON.parse(items));
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true });
  try {
    await Promise.all([1, 2, 3, 4].map(async () => {
      const p = await browser.newPage(); let next;
      await p.goto('file://' + page);
      while ((next = left.pop())) {
        const [id, svg] = next;
        const png = await p.evaluate(async (id, original, poses, SCALE, VIEW) => {
          const set = (k, v) => { const s = $(k); if (![...s.options].some((o) => o.value === v)) throw new Error('no such item: ' + v); s.value = v; s.dispatchEvent(new Event('input')); };
          const [slot, item] = id.split('/'), feet = slot === 'shoes' || slot === 'socks';
          if (![...$(slot === 'setup' ? 'outfitSetup' : slot === 'top' ? 'outfitV2' : slot === 'bottom' ? 'outfitV2Bottom' : slot === 'shoes' ? 'outfitShoes' : 'outfitSocks').options].some((o) => o.value === (slot === 'setup' ? item : id))) return null;
          sampleOn = true; set('outfitSetup', slot === 'setup' ? item : '');
          if (slot !== 'setup') {  // (shorts over shoes and socks: long trousers hide them; socks without shoes)
            set('outfitV2', slot === 'top' ? id : ''); set('outfitV2Bottom', slot === 'bottom' ? id : feet ? 'bottom/bottom007' : '');
            set('outfitShoes', slot === 'shoes' ? id : slot === 'socks' ? 'none' : ''); set('outfitSocks', slot === 'socks' ? id : '');
          }
          const c = document.createElement('canvas'), w = VIEW[2] * SCALE; c.width = w * (poses.length + 1); c.height = VIEW[3] * SCALE;
          const ctx = c.getContext('2d'); ctx.fillRect(0, 0, c.width, c.height);
          const lay = async (markup, k) => { const img = new Image(); img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(markup); await img.decode(); ctx.drawImage(img, w * k, 0); };
          const root = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
          root.setAttribute('viewBox', VIEW.join(' ')); root.setAttribute('width', w); root.setAttribute('height', c.height);
          const as = new DOMParser().parseFromString(original, 'image/svg+xml').documentElement;
          root.append(...as.childNodes);
          ctx.clearRect(0, 0, w, c.height); await lay(new XMLSerializer().serializeToString(root), 0);  // (what it covers, white: its colors may be black)
          ctx.save(); ctx.beginPath(); ctx.rect(0, 0, w, c.height); ctx.clip(); ctx.globalCompositeOperation = 'source-in'; ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, w, c.height);
          ctx.globalCompositeOperation = 'destination-over'; ctx.fillStyle = '#000000'; ctx.fillRect(0, 0, w, c.height); ctx.restore();
          for (const [k, pose] of poses.entries()) {
            root.innerHTML = rigSvg(clone(POSES[pose]));
            for (const el of root.querySelectorAll('path,circle,ellipse,rect,polygon,line,polyline')) {
              if (el.closest('clipPath,mask,defs')) continue;
              let clear = /^M0 20C/.test(el.getAttribute('d') || '');  // (the backdrop; a see-through line or shade)
              for (let g = el; g && g !== root && !clear; g = g.parentElement) clear = ['opacity', 'fill-opacity', 'stroke-opacity'].some((a) => +(g.getAttribute(a) ?? 1) < 0.5);
              const v2 = el.closest('[data-v2]')?.dataset.v2, own = v2 ? (/^(torso|upper|fore)/.test(v2) ? '#ff0000' : '#0000ff') : el.closest('#v2-body') ? '#ff0000' : '#ffff00';
              for (const a of ['fill', 'stroke']) {
                const had = el.getAttribute(a);
                if (had && had !== 'none') el.setAttribute(a, clear ? 'none' : had === SKIN || had === '#F39F8D' ? '#000000' : own);
              }
            }
            for (const g of root.querySelectorAll('[filter]')) g.removeAttribute('filter');
            await lay(new XMLSerializer().serializeToString(root), k + 1);
          }
          return c.toDataURL('image/png').split(',')[1];
        }, id, fs.readFileSync(svg, 'utf8'), JSON.parse(poses), SCALE, VIEW);
        if (png) fs.writeFileSync(`${out}/${id.replace('/', '~')}.png`, Buffer.from(png, 'base64')); else console.log(`v2 없음  ${id}`);
      }
    }));
  } finally {
    await browser.close();
  }
}
main().catch((e) => { console.error(e); process.exit(1); });
