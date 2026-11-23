// A studio with no catalog (catalog/studio/boot.js, catalogs.js): the page is the 「카탈로그 없음」 screen; a master
// catalog json put in its file box is loaded (the confirms accepted), the server runs again on it and the page reads
// itself anew; then the header's catalog menu lists the versions. A second master (another version) put in the menu's
// file box (다른 카탈로그 불러오기) is loaded and switched to the same way (an item of it not downloaded: the header's
// 「⚠ 빠진 아이템」 pressed shows it), and the first one deleted from the menu. The words of the switch confirm for
// each shape of a load's diff (same scene, scene changed, no version to compare with) are read from the page.
// Prints what it saw, the dialogs' words and the script errors met on the way.
// usage: node tests/viewer_catalogs.js <viewer url> <master.json> <another master.json>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, masterPath, otherPath] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    const errors = [], dialogs = [];
    page.on('pageerror', (e) => errors.push(String(e.message || e)));
    page.on('dialog', (d) => { dialogs.push(d.message()); d.accept(); });
    await page.goto(url, { waitUntil: 'networkidle0' });
    const noCatalog = await page.$eval('.no-catalog h1', (e) => e.textContent);
    const button = await page.$eval('#btn-catalog-load', (e) => e.textContent);
    // (the scripts fetched: the screen takes the body's script tags away with the rest)
    const scripts = await page.evaluate(() => performance.getEntriesByType('resource')
      .map((r) => new URL(r.name).pathname.slice(1)).filter((p) => p.endsWith('.js')));
    // a master put in the file box: loaded, switched to, the page read anew -> what the header and its menu show
    const loadFrom = async (file) => {
      const reloaded = page.waitForNavigation({ waitUntil: 'networkidle0', timeout: 120000 });
      await (await page.$('#catalog-file')).uploadFile(file);
      await reloaded;
      await page.waitForFunction(() => !!window.studioSetsReady, { timeout: 30000 });
      await page.evaluate(() => window.studioSetsReady);
      await page.waitForNetworkIdle({ idleTime: 300, timeout: 10000 });  // (the warning asks api/catalogs on its own)
      const warn = await page.$eval('#catalog-menu', (m) => m.querySelector('#btn-catalog-problems')?.textContent ?? null);
      return { meta: await page.$eval('#meta', (e) => e.textContent), warn, ...await menu() };
    };
    // the warning pressed (the version list open): the list shuts, the panel shows the items and their reasons
    const problems = async () => {
      await page.click('#btn-catalog-problems');
      return page.evaluate(() => ({
        listHidden: document.getElementById('catalog-list').hidden,
        panelHidden: document.getElementById('catalog-problems').hidden,
        items: [...document.querySelectorAll('#catalog-problems .catalog-problem b')].map((e) => e.textContent),
        text: document.getElementById('catalog-problems').textContent,
      }));
    };
    const menu = async () => {
      if (await page.$eval('#catalog-list', (e) => e.hidden)) await page.click('#btn-catalog-menu');
      await page.waitForSelector('#catalog-menu .catalog-version', { timeout: 10000 });
      return page.evaluate(() => ({
        versions: [...document.querySelectorAll('#catalog-menu .catalog-version .catalog-name')].map((e) => e.textContent),
        current: [...document.querySelectorAll('#catalog-menu .catalog-version[aria-current="true"] .catalog-name')]
          .map((e) => e.textContent),
        deletes: document.querySelectorAll('#catalog-menu .catalog-delete').length,
        other: document.getElementById('btn-catalog-other').textContent,
      }));
    };
    const first = await loadFrom(masterPath);
    const second = await loadFrom(otherPath);
    second.problems = await problems();
    await menu();  // (the warning shut the list: open again, which shuts the panel)
    second.panelAfter = await page.$eval('#catalog-problems', (e) => e.hidden);
    await page.click('#catalog-menu .catalog-delete');
    await page.waitForFunction(() => document.querySelectorAll('#catalog-menu .catalog-version').length === 1,
      { timeout: 10000 });
    const deleted = await menu();
    // what a finished load asks before the switch (catalogs.js's catalogLoadedText), for each shape of the job's diff
    const counts = { from: '0.52.5', added: 1, removed: 2, changed: 3, carried: 4, sameBase: true };
    const texts = await page.evaluate((counts) => ({
      same: catalogLoadedText('0.53.0', counts),
      scene: catalogLoadedText('0.53.0', { ...counts, carried: 0, sameBase: false }),
      none: catalogLoadedText('0.53.0', null),
    }), counts);
    process.stdout.write(JSON.stringify({ noCatalog, button, scripts, first, second, deleted, dialogs, texts, errors }));
  } finally {
    await browser.close();
  }
})();
