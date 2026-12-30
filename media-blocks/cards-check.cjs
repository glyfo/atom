// How many units sit on each other at each of the given times of a cards composition: node cards-check.cjs <puppeteer> <index.html> <times as JSON>
const [, , puppeteerPath, page, times] = process.argv;
const puppeteer = require(puppeteerPath);
(async () => {
  const browser = await puppeteer.launch({headless: true, args: ['--allow-file-access-from-files', '--enable-webgl', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader']});
  try {
    const tab = await browser.newPage();
    await tab.setViewport({width: 1080, height: 1920});
    await tab.goto('file://' + page);
    await tab.waitForFunction('window.__cardsReady === true', {timeout: 60000});
    const found = [];
    for (const time of JSON.parse(times)) found.push(await tab.evaluate(t => { window.seek(t); return window.overlaps(); }, time));
    console.log(JSON.stringify(found));
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exit(1); });
