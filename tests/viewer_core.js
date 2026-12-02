// The studio's selection / rules / palette calculations (catalog/studio/avatar-core.js) as the page has them: prints,
// as JSON, resolveAvatar · effectiveSelection · disableState of every given selection, defaultSelection(), and
// applySelection of the default with one item swapped in (the first 3 items of every asset and palette slot).
// usage: node tests/viewer_core.js <viewer url> <selections json: {name: selection}>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selections] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.waitForFunction(() => typeof window.studioCompose === 'function');
    const out = await page.evaluate((given) => {
      // (the page's own globals: the studio's scripts are classic scripts sharing one scope)
      const resolved = (sel) => {
        const r = resolveAvatar(sel);
        return {
          parts: r.parts.map((p) => ({ layerKey: p.layerKey, slotKey: p.slotKey, itemId: p.itemId, z: p.z,
                                       svg: p.svg ?? null, lottie: p.lottie ?? null })),
          colorMap: r.colorMap, background: r.background ?? null, emoji: r.emoji ?? null,
        };
      };
      const disabled = (sel) => {
        const st = disableState(sel), items = {};
        for (const [slot, ids] of st.lockedItems) items[slot] = [...ids].sort();
        return { slots: [...st.lockedSlots].sort(), items };
      };
      const about = (sel) => ({ resolved: resolved(sel), effective: effectiveSelection(sel), disabled: disabled(sel) });
      const out = { defaultSelection: defaultSelection(), selections: {}, swaps: {}, swatches: {} };
      for (const name of Object.keys(given).sort()) out.selections[name] = about(given[name]);
      for (const key of Object.keys(slots).sort()) {
        const slot = slots[key];
        if (slot.kind !== 'asset' && slot.kind !== 'palette') continue;
        for (const item of slot.items.slice(0, 3)) {
          const sel = applySelection(defaultSelection(), key, item.id);
          out.swaps[`${key}/${item.id}`] = { applied: sel, ...about(sel),
                                            disabledHere: isDisabled(disableState(sel), key, item.id) };
          if (slot.kind === 'palette') out.swatches[`${key}/${item.id}`] = swatchHex(item, key) ?? null;
        }
        const none = applySelection(defaultSelection(), key, null);
        out.swaps[`${key}/null`] = { applied: none, ...about(none) };
      }
      return JSON.stringify(out);
    }, JSON.parse(selections));
    process.stdout.write(out);
  } finally {
    await browser.close();
  }
})();
