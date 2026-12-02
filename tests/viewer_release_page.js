// Open the page of a Lottie release folder (<folder>/index.html, as a file: no server) on a selection and a motion and print
// what it shows, as JSON, without a picture:
//   layers            the data-part of every .part of #stage, bottom to top
//   externalRequests  how many requests the page made to a URL that is not a file:// one (none are expected: no CDN, no network)
//   disabledItems     "slot/item" of every item button (button.item) that is disabled (locked by a rule, not released, not ok)
//   disabledTitles    {"slot/item": the title (the reason) of each of those}
//   info              the text of the header (#info: the catalog version, when it was made, the motion's hash)
//   motion            the motion the picker (#motion) shows
//   noneSlots         the slots that have a 없음 button (button.none): the ones that can be emptied (not the required ones)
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
        info: document.querySelector('#info').textContent,
        motion: document.querySelector('#motion').value,
      };
    });
    process.stdout.write(JSON.stringify({ ...shown, externalRequests, errors }));
  } finally {
    await browser.close();
  }
})();
