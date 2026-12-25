// Parts v2 as the engine bends them itself (engine/core/src/v2, docs/parts-v2.md 「엔진이 직접 그리기」): <out>/kit.json (the
// skeleton, its motions, the body's own skin) and <out>/items/<id>.json, an item each: a top, a bottom, shoes, socks, a
// one-piece outfit (all of its own) or an item over the whole body. Read off the built page (catalog/rig_test/index.html).
// usage: node tools/pose_rig_lab/v2_kit.js <out folder>
const puppeteer = require('../node_modules/puppeteer-core'), fs = require('fs'), path = require('path');

// (in the page)
function told() {
  const some = (o, keys) => Object.fromEntries(keys.filter((k) => o[k] !== undefined && o[k] !== null && o[k] !== false && o[k] !== '').map((k) => [k, o[k]]));
  const flags = ['base', 'frontLine', 'capPast', 'seam', 'outline', 'band', 'near'];
  const piece = (p) => ({ ...some(p, ['bone', 'd', 'fill', 'fill-opacity', 'opacity', 'part', 'edge', 'side']), ...Object.fromEntries(flags.filter((k) => p[k]).map((k) => [k, true])) });
  const found = (id) => PARTS_V2.find((it) => it.id === id);
  const top = (id) => { const it = found(id);
    return { ...some(it, ['hemSide', 'outlineStrips', 'joints', 'sleeves', 'creases', 'seams', 'flare', 'sleeveHem']), pieces: it.pieces.map(piece),
      ...some({ fit: topFits[id], neck: (NECKS_V2 || {})[id], belly: (BELLIES_V2 || {})[id] }, ['fit', 'neck', 'belly']) }; };
  const legs = (id) => { const it = found(id);
    return { ...some(it, ['hem', 'crotch', 'pelvisRows', 'knees', 'brief', 'stripeRows', 'skirt', 'noSkin']), pieces: it.pieces.map(piece) }; };
  const bottom = (id) => { const own = found(id + hipSfx(id)) ? id + hipSfx(id) : id;
    return { ...legs(own), ...some({ hipMode: hipModes[id], rules: itemRules[id], dress: isDress(id), skin: LEGS_PLACED['base/legs' + hipSfx(id)] && hipSfx(id) }, ['hipMode', 'rules', 'dress', 'skin']) }; };
  const items = {}, setup = (id) => id.split('/')[1].startsWith('setup');
  const put = (id, parts) => { items[id] = { format: 'avatar-v2-item', version: 1, id, parts }; };
  for (const { id } of PARTS_V2) {
    if (id.includes('#') || id.startsWith('base/') || setup(id)) continue;
    put(id, id.startsWith('top/') ? { top: top(id) } : { bottom: bottom(id) });
  }
  for (const [id, it] of Object.entries(SHOES_V2)) if (!setup(id)) put(id, { shoes: it });
  for (const [id, it] of Object.entries(SOCKS_V2)) if (!setup(id)) put(id, { socks: it });
  for (const id of PARTS_V2.map((it) => it.id).filter((id) => id.startsWith('top/setup')).map((id) => id.slice(4))) {
    const w = setupWorn(id);
    put(id, { top: top(w.top), ...(found(w.bottom) && { bottom: bottom(w.bottom) }), ...(SHOES_V2[w.shoes] && { shoes: SHOES_V2[w.shoes] }), ...(w.socks && { socks: SOCKS_V2[w.socks] }) });
  }
  for (const [id, it] of Object.entries(SPITEMS_V2)) put(id, { special: it });

  const motions = {};
  for (const [name, m] of Object.entries(MOTIONS)) {
    if (!m.tracks || m.group === 'made') continue;
    const sf = m.studioFace && STUDIO_FACE.motions[m.studioFace];
    motions[name] = { frames: m.frames, face: sf ? [m.studioFace, m.group === 'studio' ? 1 : sf.frames / m.frames] : null, tracks: m.tracks, ...some(m, ['orders', 'front']) };
  }
  const live = (e) => BONE_OF[e.id] === 'head' || e.id === '-';  // (the head is the engine's, the backdrop nobody's)
  const kit = { format: 'avatar-v2-kit', version: 1, fps: 30,
    rig: { bones: Object.fromEntries(BONES.map((b) => [b, { parent: RIG.bones[b].parent }])), boneOf: BONE_OF, pivots: RIG.pivots, root_pivot: RIG.root_pivot,
      elements: RIG.elements.map((e) => ({ id: e.id, markup: live(e) ? '' : e.markup })) },
    rest: { angles: down.angles, offsets: down.offsets, root: down.root, order: down.order }, rules: rulesSaved, gripLeft: GRIP_LEFT,
    xform: STUDIO_FACE.xform, eyes: [(EYES[0].c[0] + EYES[1].c[0]) / 2, EYES[0].c[1]], motions,
    body: top('base/body'), legs: Object.fromEntries(PARTS_V2.filter((it) => it.id.split('#')[0] === 'base/legs').map((it) => [it.id.slice(9), legs(it.id)])) };
  return { kit, items };
}

module.exports = { told };
if (require.main === module) (async () => {
  const out = process.argv[2];
  if (!out) throw new Error('usage: node tools/pose_rig_lab/v2_kit.js <out folder>');
  const b = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const p = await b.newPage();
    await p.goto('file://' + path.resolve(__dirname, '../../catalog/rig_test/index.html'));
    const { kit, items } = await p.evaluate(told);
    const write = (file, v) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, JSON.stringify(v)); };
    write(path.join(out, 'kit.json'), kit);
    for (const [id, it] of Object.entries(items)) write(path.join(out, 'items', `${id}.json`), it);
    write(path.join(out, 'index.json'), Object.keys(items));
    console.log(`kit.json, ${Object.keys(items).length} items, ${Object.keys(kit.motions).length} motions`);
  } finally { await b.close(); }
})().catch((e) => { console.error(e); process.exit(1); });
