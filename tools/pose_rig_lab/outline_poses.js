// For the outline check (outline_check.py): open the lab page in Chrome, wear a parts v2 outfit, and for each pose
// keep the drawn figure four ways: as drawn, as a mask of where the outfit shows (white; all else black on top of
// it, the head and hands hiding it), as a mask of the outfit alone (nothing hiding it), and the outfit alone with each
// bone's pieces in their own grey (BONE_GREY: where two bones' edges meet); each arm's middle line (armLines); and the
// outfit's torso pieces alone in their own paint, with the torso's matrix and its hem's bend (안쪽 꺾임). And the
// outfit alone in its paint at rest (restOwn, 무늬 빠짐).
//
// usage: node outline_poses.js <lab page .html> <outfit id, e.g. top/top001>  > poses.json
const puppeteer = require('puppeteer-core');

const CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const SHAPES = 'path,circle,ellipse,rect,polygon,polyline,line,use,text,image';
// (a bottom's bones take the same greys: one outfit is checked at a time, the other the sample's)
const BONE_GREY = { torso: 50, upperL: 90, upperR: 130, foreL: 170, foreR: 210,
  pelvis: 50, thighL: 90, thighR: 130, calfL: 170, calfR: 210 };

async function main() {
  const [file, outfit] = process.argv.slice(2);
  if (!file || !outfit) {
    console.error('usage: node outline_poses.js <lab page .html> <outfit id>');
    process.exit(2);
  }
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto('file://' + file);
    const out = await page.evaluate(async (outfit, SHAPES, BONE_GREY) => {
      const setup = outfit.startsWith('setup/');  // (a one-piece outfit: its top, bottom, shoes and socks all on)
      const sel = document.getElementById(setup ? 'outfitSetup' : outfit.startsWith('bottom/') ? 'outfitV2Bottom' : 'outfitV2');
      const value = setup ? outfit.slice(6) : outfit;
      if (![...sel.options].some((o) => o.value === value)) throw new Error('no such outfit: ' + outfit);
      sel.value = value;
      sel.dispatchEvent(new Event('input'));
      const rig = document.getElementById('rig');
      const NS = 'http://www.w3.org/2000/svg';
      // a copy of the figure with each shape painted white (the outfit's) or black (anything else; `hide`: left out)
      const mask = (hide, bones) => {
        const svg = document.createElementNS(NS, 'svg');
        svg.innerHTML = rig.innerHTML;
        svg.style.position = 'absolute';
        svg.style.visibility = 'hidden';
        document.body.appendChild(svg);
        for (const el of svg.querySelectorAll(SHAPES)) {
          if (el.closest('clipPath,mask,defs')) continue;
          const cs = getComputedStyle(el);
          const group = el.closest('[data-v2]');
          const ours = !!group;
          const g = bones && ours ? BONE_GREY[group.dataset.v2] || 255 : 255;
          const grey = `rgb(${g},${g},${g})`;
          const paint = (v) => (v === 'none' ? 'none' : ours ? grey : hide ? 'none' : '#000');
          el.setAttribute('fill', paint(cs.fill));
          el.setAttribute('stroke', ours ? 'none' : paint(cs.stroke));
          for (const a of ['opacity', 'fill-opacity', 'stroke-opacity']) el.setAttribute(a, '1');
          el.removeAttribute('style');
        }
        for (const g of svg.querySelectorAll('g')) g.setAttribute('opacity', '1');
        const s = svg.innerHTML;
        svg.remove();
        return s;
      };
      // a copy of the figure with only a bone's pieces of the outfit, in their own paint (안쪽 꺾임: its lines inside)
      // (bone null: all of the outfit's pieces, in their paint: 무늬 빠짐 reads them against the asset)
      const colors = (bone) => {
        const svg = document.createElementNS(NS, 'svg');
        svg.innerHTML = rig.innerHTML;
        for (const el of svg.querySelectorAll(SHAPES)) {
          if (el.closest('clipPath,mask,defs')) continue;
          const group = el.closest('[data-v2]');
          // (an outline drawn only where it lies over other clothes, by design: not the piece's own line)
          if (group && bone === null) continue;  // (all of it as the page draws it, its outlines over the arms too)
          if (group && group.dataset.v2 === bone && el.getAttribute('data-outline') !== '1') continue;
          el.setAttribute('fill', 'none');
          el.setAttribute('stroke', 'none');
          el.removeAttribute('style');
        }
        return svg.innerHTML;
      };
      const res = {};
      for (const b of [...document.querySelectorAll('#poseBtns button')]) {
        b.click();
        await new Promise((r) => setTimeout(r, 50));
        const name = b.dataset.p;
        res[name] = { drawn: rig.innerHTML, visible: mask(false), alone: mask(true), bones: mask(true, true),
          arms: typeof armLines === 'function' ? armLines(state) : null,  // (a page from before armLines: none)
          torso: colors('torso'), torsoM: worlds(ruled(clone(state)), document.getElementById('useOffsets').checked).torso,
          bend: typeof v2Torso === 'function' ? v2Torso.bend || null : null };  // (a page from before: none)
      }
      // and the outfit alone in its paint as it stands at rest, the arms down as its asset is drawn (기본 대기, the
      // idle's first frame: 무늬 빠짐 reads it against the asset; not a pose to check)
      stopMotion();
      state = clone(down);
      draw();
      return { res, restOwn: colors(null) };
    }, outfit, SHAPES, BONE_GREY);
    process.stdout.write(JSON.stringify({ errors, poses: out.res, restOwn: out.restOwn }));
  } finally {
    await browser.close();
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
