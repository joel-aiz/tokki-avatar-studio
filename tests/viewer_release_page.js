// Open the page of a Lottie release folder (<folder>/index.html, as a file: no server) on a selection and a motion and print
// what it shows, as JSON, without a picture:
//   layers            the data-part of every .part of #stage, bottom to top
//   externalRequests  how many requests the page made to a URL that is not a file:// one (none are expected: no CDN, no network)
//   disabledItems     "slot/item" of every item button (button.item) that is disabled (locked by a rule, not released, not ok)
//   disabledTitles    {"slot/item": the title (the reason) of each of those}
//   info              the text of the header (#info: the catalog version, when it was made, the motion's hash)
//   motion            the motion the picker (#motion) shows
//   noneSlots         the slots that have a 없음 button (button.none): the ones that can be emptied (not the required ones)
//   layerRows         the rows of the layer table under the preview (#layers tbody tr), top layer first: {part: data-part,
//                     bytes: data-bytes or null, cells: the text of each cell: layer, item, band, size}
//   layerSummary      {text, count, total, type}: the line above the table (#layers-summary) and its data-count / data-total /
//                     data-motion-type (null: not there; the type the combination moves by: "human" or a release's type)
//   itemSizes         {"slot/item": the text of the size on each item button (button.item .size; "" when it shows none)}
//   itemTitles        {"slot/item": the title of each item button}
//   badges            {"slot/item": the text of each badge on the item's button (button.item .badge): the status, the motion type, the marks}
//   note              the text under the preview (#note: what the page could not draw, and why)
//   errors            the page's errors: an exception, a console error, a request that failed (a file that is not there)
// The page says it has drawn the selection with #stage[data-ready="1"] (it is "0" while a motion's parts are being loaded).
// The start state is the page address: #s=<base64url JSON of the selection>&m=<motion> (an empty selection: the page's default;
// a selection argument that starts with "raw:" puts what follows in the address as it is, for an address that is not one).
// A fourth argument, [["slot", "item"], ...] (item null: the slot's 없음 button), presses those buttons one after the other
// before it reads the page: what picking does (the rules, the redraw).
// usage: node tests/viewer_release_page.js <release folder> <selection json> <motion> [<clicks json>]
const path = require('path');
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [folder, selection, motion, clicks] = process.argv.slice(2);
  const hash = (selection || '').startsWith('raw:') ? selection.slice(4)
    : Buffer.from(selection || '').toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const address = `#${selection ? `s=${hash}&` : ''}m=${encodeURIComponent(motion || '')}`;
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    let externalRequests = 0;
    const errors = [];
    page.on('request', (req) => { if (!req.url().startsWith('file://')) externalRequests += 1; });
    page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`));
    page.on('console', (msg) => { if (msg.type() === 'error') errors.push(`console: ${msg.text()}`); });
    page.on('requestfailed', (req) => errors.push(`requestfailed: ${req.url()}`));
    await page.goto(`file://${path.resolve(folder)}/index.html${address}`, { waitUntil: 'load' });
    // (a page that never says it has drawn is read as it is, its errors with it: the test says what is wrong)
    await page.waitForSelector('#stage[data-ready="1"]', { timeout: 10000 }).catch((err) => errors.push(`not ready: ${err.message}`));
    for (const [slot, item] of JSON.parse(clicks || '[]')) {
      // (the button's own click(), as the item grids of the other tabs are not shown; a disabled button does nothing, as for
      // a person. The click puts data-ready at "0" before it returns: the wait is for the redraw it asks for)
      await page.$eval(item === null ? `button.none[data-slot="${slot}"]` : `button.item[data-slot="${slot}"][data-item="${item}"]`,
                       (button) => button.click());
      await page.waitForSelector('#stage[data-ready="1"]', { timeout: 30000 });
    }
    const shown = await page.evaluate(() => {
      const disabled = [...document.querySelectorAll('button.item[data-slot][data-item]')].filter((b) => b.disabled);
      const key = (b) => `${b.dataset.slot}/${b.dataset.item}`;
      return {
        layers: [...document.querySelectorAll('#stage > .part')].map((e) => e.dataset.part),
        disabledItems: disabled.map(key),
        disabledTitles: Object.fromEntries(disabled.map((b) => [key(b), b.title])),
        noneSlots: [...document.querySelectorAll('button.none[data-slot]')].map((b) => b.dataset.slot),
        layerRows: [...document.querySelectorAll('#layers tbody tr')].map((tr) => ({
          part: tr.dataset.part, bytes: tr.dataset.bytes ?? null, cells: [...tr.children].map((td) => td.textContent.trim()) })),
        layerSummary: (() => {
          const s = document.querySelector('#layers-summary');
          return { text: s.textContent.trim(), count: s.dataset.count ?? null, total: s.dataset.total ?? null,
                   type: s.dataset.motionType ?? null };
        })(),
        itemSizes: Object.fromEntries([...document.querySelectorAll('button.item[data-slot][data-item]')]
          .map((b) => [key(b), b.querySelector('.size')?.textContent ?? ''])),
        itemTitles: Object.fromEntries([...document.querySelectorAll('button.item[data-slot][data-item]')].map((b) => [key(b), b.title])),
        itemNames: Object.fromEntries([...document.querySelectorAll('button.item[data-slot][data-item]')]
          .map((b) => [key(b), b.querySelector('.name')?.textContent ?? ''])),
        selectedItems: Object.fromEntries([...document.querySelectorAll('button.item.selected[data-slot][data-item]')]
          .map((b) => [b.dataset.slot, key(b)])),
        badges: Object.fromEntries([...document.querySelectorAll('button.item[data-slot][data-item]')]
          .map((b) => [key(b), [...b.querySelectorAll('.badge')].map((x) => x.textContent)])),
        note: document.querySelector('#note').textContent,
        info: document.querySelector('#info').textContent,
        motion: document.querySelector('#motion').value,
      };
    });
    process.stdout.write(JSON.stringify({ ...shown, externalRequests, errors }));
  } finally {
    await browser.close();
  }
})();
