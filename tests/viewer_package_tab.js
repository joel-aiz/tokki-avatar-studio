// The studio's 패키지 tab: a package made beforehand listed, a build started and followed to its end, one that fails.
// The build itself is the test's: the job the page starts and asks after is answered here, nothing is compiled.
// usage: node tests/viewer_package_tab.js <viewer url>
const puppeteer = require('../tools/node_modules/puppeteer-core');
const openTab = require('./open_tab');

(async () => {
  const [url] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  const errors = [];
  try {
    const page = await browser.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    const asks = [];  // what the page asked to build, each time
    let answer = null;  // what the job says now
    const job = (more) => ({ id: 'job1', label: '엔진 패키지: iOS', action: 'package', created: 0, done: 0, total: 4, log: [], ...more });
    await page.setRequestInterception(true);
    page.on('request', (req) => {
      const path = new URL(req.url()).pathname;
      const json = (body, status = 200) => req.respond({ status, contentType: 'application/json', body: JSON.stringify(body) });
      if (path.endsWith('/api/engine-package') && req.method() === 'POST') { asks.push(JSON.parse(req.postData())); return json(job({ state: 'queued', message: '대기 중' }), 202); }
      if (path.endsWith('/api/jobs/job1')) return json(answer);
      return req.continue();
    });
    await page.goto(url, { waitUntil: 'networkidle0' });
    await openTab(page, 'package');
    await page.waitForFunction(() => document.querySelectorAll('#package-result .package-platform').length === 2, { timeout: 30000 });
    const listed = await page.$$eval('#package-result .package-platform h3', (e) => e.map((h) => h.textContent));
    const path = await page.$eval('#package-path', (e) => e.textContent);
    const files = await page.$eval('#package-result', (e) => e.textContent);
    const userMotions = await page.$eval('#package-user-motions', (e) => e.textContent);

    // the acting model is iOS's, and its file goes with the model: a box is off (and unticked) without the one over it
    const off = (id) => page.$eval(id, (e) => e.disabled && !e.checked);
    const fileOffWithoutModel = await off('#package-model-file');
    await page.click('#package-model');
    await page.click('#package-ios');
    const modelOffWithoutIos = await off('#package-model') && await off('#package-model-file');
    await page.click('#package-ios');
    await page.click('#package-android');
    await page.click('#package-model');  // (its file's box is ticked with it)

    const state = () => page.evaluate(() => ({
      disabled: document.querySelector('#btn-package').disabled, bar: document.querySelector('#package-bar').style.width,
      message: document.querySelector('#package-msg').textContent, log: document.querySelector('#package-log').textContent,
      note: document.querySelector('#package-fail').hidden ? '' : document.querySelector('#package-fail').textContent }));
    answer = job({ state: 'running', done: 1, fraction: 0.375, step: 'iOS 엔진 빌드', message: 'Compiling tiny-skia',
                   log: ['Compiling tiny-skia'] });
    await page.click('#btn-package');
    await page.waitForFunction(() => document.querySelector('#package-bar').style.width === '38%', { timeout: 30000 });
    const going = await state();
    answer = job({ state: 'done', done: 4, fraction: 1, step: '모으기', message: '패키지 완료', result: { platforms: {} } });
    await page.waitForFunction(() => !document.querySelector('#btn-package').disabled, { timeout: 30000 });
    const done = await state();

    // again without the model's file (an app that brings its own), and this build fails
    await page.click('#package-model-file');
    answer = job({ state: 'failed', done: 1, message: '실패: Android 엔진 빌드: error: could not compile' });
    await page.click('#btn-package');
    await page.waitForFunction(() => !document.querySelector('#package-fail').hidden, { timeout: 30000 });
    const failed = await state();
    process.stdout.write(JSON.stringify({ listed, path, files, userMotions, asked: asks[0], askedWithoutFile: asks[1], modelOffWithoutIos,
                                          fileOffWithoutModel, going, done, failed, errors }));
  } finally {
    await browser.close();
  }
})();
