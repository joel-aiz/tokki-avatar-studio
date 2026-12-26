// For the combination check (combo_check.py): the lab page in Chrome, one top or pair of shoes worn with each bottom in
// each pose, drawn as a map of what shows where: each shape painted in its garment's one colour (PAINT), no soft edges.
//
// usage: node combo_poses.js <page .html> <top/top001 | shoes/shoes001 | ""> <bottoms, JSON> <poses, JSON> <px per unit> <from: the lab's y it is drawn from> <known: a file, JSON> [drawn]
//   -> a line per picture: {bottom, pose, key: a hash of what is drawn, png (base64), W: the bones' matrices}, without the
//   png for a key in `known` or drawn before; bottom "" and shoes "" are the sample's
//   (drawn: {bottom, pose, drawn: the figure's own markup} instead)
const puppeteer = require('puppeteer-core');
const PAINT = { back: '#000000', torso: '#ff0000', arm: '#ffff00', bottom: '#0000ff', skin: '#00ff00', shoe: '#ff00ff', head: '#00ffff', leg: '#ffffff' };

async function main() {
  const [file, item, bottoms, poses, k, from, known, drawn] = process.argv.slice(2);
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true });
  try {
    const page = await browser.newPage();
    page.on('pageerror', (e) => { throw e; });
    await page.goto('file://' + file);
    await page.evaluate((item, PAINT, k, from, known, drawn) => {
      const set = (id, v) => { const s = document.getElementById(id); if (![...s.options].some((o) => o.value === v)) throw new Error('no such outfit: ' + v);
        s.value = v; s.dispatchEvent(new Event('input')); };
      if (item.startsWith('setup/')) set('outfitSetup', item.slice(6));  // (a one-piece outfit: its shoes and socks on too)
      else if (item.startsWith('socks/')) { set('outfitShoes', 'none'); set('outfitSocks', item); }  // (alone: they are the feet)
      else set(item.startsWith('shoes/') ? 'outfitShoes' : 'outfitV2', item === 'shoes/' ? '' : item);
      const kinds = JSON.stringify([SHOE_SIDE, SAMPLE_PANTS, SAMPLE_SHIRT, BONE_OF]), canvas = document.createElement('canvas');
      canvas.width = 200 * k; canvas.height = (280 - from) * k;
      const ctx = canvas.getContext('2d', { willReadFrequently: true }), had = new Set(known);
      const kind = (el) => {
        if (/^upper/.test(el.dataset.skin || '')) return 'arm';
        const v2 = el.closest('[data-v2]')?.dataset.v2;
        if (v2) return v2 === 'torso' ? 'torso' : /^(upper|fore)/.test(v2) ? 'arm' : 'bottom';
        if (el.closest('[clip-path*="v2-tuck-"]')) return 'bottom';  // (a skirt again over a top tucked into it)
        if (el.closest(item.startsWith('socks/') ? '[data-sock]' : '[data-shoe]')) return 'shoe';
        const id = el.closest('[id]:not(svg)')?.id.replace(/-[a-z0-9]{7}$/, '') || '';
        if (SHOE_SIDE[id]) return 'shoe';
        if (SAMPLE_PANTS.includes(id)) return 'bottom';
        if (SAMPLE_SHIRT.includes(id)) return BONE_OF[id] === 'torso' ? 'torso' : 'arm';
        return BONE_OF[id] === 'head' ? 'head' : /^(upper|fore)/.test(BONE_OF[id] || '') || el.closest('[clip-path*="-arm-"],[clip-path*="skin-upper"]') ? 'arm' : /^(thigh|calf)/.test(BONE_OF[id] || '') || (el.closest('[clip-path*="v2-hem-"]') && !el.closest('[data-v2]')) ? 'leg' : 'skin';
      };
      window.shot = async (pose) => {
        const [label, f] = pose.split('@');  // (춤 이어 추기@27: a motion's frame)
        state = clone(f === undefined ? POSES[pose] : motionAt(Object.values(MOTIONS).find((m) => m.label === label), +f));
        const markup = rigSvg(state);
        if (drawn) return { pose, drawn: markup };
        // (known by what is drawn, before anything is: the clips' names, counted over the page's life, by their order here)
        const names = new Map(), same = markup.replace(/v2-past-\d+/g, (m) => names.get(m) || names.set(m, `v2-past-${names.size}`).get(m)).replace(/-d[a-z0-9]+(?=["')])/g, '');
        const key = [...new Uint8Array(await crypto.subtle.digest('SHA-1', new TextEncoder().encode(kinds + same)))].map((b) => b.toString(16).padStart(2, '0')).join('');
        const W = worlds(ruled(clone(state)), document.getElementById('useOffsets').checked);
        if (had.has(key)) return { pose, key, W };
        had.add(key);
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('viewBox', `0 ${from} 200 ${280 - from}`); svg.setAttribute('width', canvas.width); svg.setAttribute('height', canvas.height);
        svg.innerHTML = markup;
        for (const el of [...svg.querySelectorAll('path,circle,ellipse,rect,polygon,line,polyline')]) {
          if (el.closest('clipPath,mask,defs')) continue;
          // (see-through paint, a line, the backdrop: nothing a garment ends at)
          let clear = el.getAttribute('fill') === 'none' || /^M0 20C/.test(el.getAttribute('d') || '');
          for (let g = el; g && g !== svg && !clear; g = g.parentElement) clear = +(g.getAttribute('opacity') ?? 1) < 0.5 || +(g.getAttribute('fill-opacity') ?? 1) < 0.5;
          if (clear) { el.setAttribute('fill', 'none'); el.setAttribute('stroke', 'none'); continue; }
          el.setAttribute('fill', PAINT[kind(el)]); el.setAttribute('stroke', 'none'); el.setAttribute('shape-rendering', 'crispEdges'); el.removeAttribute('style');
        }
        for (const g of svg.querySelectorAll('[filter*="v2-edge-"]')) g.removeAttribute('filter');
        const img = new Image();
        img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(svg));
        await img.decode();
        ctx.fillStyle = PAINT.back; ctx.fillRect(0, 0, canvas.width, canvas.height); ctx.drawImage(img, 0, 0);
        return { pose, key, png: canvas.toDataURL('image/png').split(',')[1], W };
      };
      window.wearBottom = (id) => set('outfitV2Bottom', id);
    }, item, PAINT, +k, +from, drawn ? [] : JSON.parse(require('fs').readFileSync(known, 'utf8')), !!drawn);
    for (const bottom of JSON.parse(bottoms)) {
      await page.evaluate((id) => window.wearBottom(id), bottom);
      for (const pose of JSON.parse(poses)) process.stdout.write(JSON.stringify({ bottom, ...(await page.evaluate((q) => window.shot(q), pose)) }) + '\n');
    }
  } finally {
    await browser.close();
  }
}
main().catch((e) => { console.error(e); process.exit(1); });
