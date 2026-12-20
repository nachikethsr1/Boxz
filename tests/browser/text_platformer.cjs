// Real Chromium smoke test, optional: requires playwright-core and @sparticuz/chromium.
const {chromium} = require('playwright-core');
const chrome = require('@sparticuz/chromium').default;
const {pathToFileURL} = require('url');
const assert = require('assert');
(async () => {
  const browser = await chromium.launch({executablePath: await chrome.executablePath(), args: chrome.args, headless: true});
  const page = await browser.newPage({viewport: {width: 1000, height: 700}});
  const errors = [];
  page.on('pageerror', error => errors.push(String(error)));
  try {
    await page.goto(pathToFileURL(process.argv[2]).href);
    await page.waitForFunction(() => typeof player !== 'undefined' && player.onGround);
    let initial = await page.evaluate(() => ({x: player.x, y: player.y, ground: player.onGround}));
    assert.equal(initial.y, 312, 'player lands on ground');
    await page.keyboard.down('ArrowRight');
    await page.waitForTimeout(220);
    await page.keyboard.up('ArrowRight');
    let moved = await page.evaluate(() => player.x);
    assert(moved > initial.x, 'right arrow moves player');
    await page.keyboard.down('Space');
    await page.waitForTimeout(80);
    await page.keyboard.up('Space');
    let jump = await page.evaluate(() => player.y);
    assert(jump < initial.y, 'space jumps');
    await page.waitForFunction(() => player.onGround);
    // Deterministic collision and win assertions run inside the actual page.
    const goalTest = await page.evaluate(() => {
      player.x = goal.x; player.y = goal.y; player.vx = 0; player.vy = 0;
      update(); return won;
    });
    assert(goalTest, 'touching flag wins');
    await page.keyboard.press('r');
    assert.equal(await page.evaluate(() => won), false, 'R resets the win state');
    assert.equal(await page.evaluate(() => player.x), 50, 'R resets player');
    assert.deepEqual(errors, [], 'no browser errors');
    console.log('Chromium passed: page load, landing, keyboard movement, jump, win collision, restart');
  } finally { await browser.close(); }
})().catch(e => {console.error(e); process.exit(1);});
