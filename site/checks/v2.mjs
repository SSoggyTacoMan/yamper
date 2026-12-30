// A real local household, bridge and browser. Only the board and providers are simulated.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, mkdirSync } from 'node:fs';
import { chromium } from 'playwright';
import { freePort, PYTHON, REPO, SITE, until, website } from './world.mjs';

mkdirSync(`${SITE}.wrangler`, { recursive: true });
const folder = mkdtempSync(`${SITE}.wrangler/v2-`), email = 'person@example.com';
const port = await freePort(8828);
const site = await website({ port, folder, admin: email, apps: 'http://127.0.0.1:1' });
let device, browser;
try {
  const addresses = ['127.0.0.1', '[::1]'].map(host => `http://${host}:${port}`);
  const reachable = await Promise.all(addresses.map(url => fetch(url).then(r => r.ok, () => false)));
  const origin = addresses[reachable.indexOf(true)];
  assert(origin, 'Local site needs a numeric loopback address');
  device = spawn(PYTHON, ['-m', 'v2.browser_board', origin, `${folder}/device`], {
    cwd: REPO, env: { PATH: process.env.PATH, HOME: folder, PYTHONPATH: `${REPO}software` },
    stdio: ['ignore', 'pipe', 'inherit'],
  });
  let code = '';
  device.stdout.on('data', data => { code += data.toString().trim(); });
  const errors = [], frames = [];
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--disable-gpu'] });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  page.on('pageerror', e => errors.push(e));
  page.on('websocket', socket => {
    for (const event of ['framesent', 'framereceived']) socket.on(event, e => frames.push(e.payload));
  });
  await page.goto(site.url);
  await page.fill('#email input', email);
  await page.keyboard.press('Enter');
  await page.waitForSelector('#code');
  await page.fill('#code input', (await page.innerText('.hint')).match(/\d{6}/)[0]);
  await page.keyboard.press('Enter');
  await page.click('[data-do=pairBoard]');
  await until(() => code.length === 4, 'board code', 10000);
  await page.fill('[data-code="0"]', code);
  await page.waitForSelector('.s-colours');
  await page.waitForFunction(() => [...yamper.home.yampers.values()][0]?.secret.battery_mv === 3860);
  for (const step of ['colours', 'name', 'party']) await page.click(`.s-${step} [data-do=next]`);
  await page.waitForSelector('#facts :text("3.86 V")');
  await page.click('[data-dlg=timer]');
  await page.fill('#timer [name=label]', 'Clementine');
  await page.click('[data-min="5"]');
  await page.waitForSelector('text=Clementine');
  await page.click('[data-timer]');
  await page.waitForSelector('[data-timer]', { state: 'detached' });
  await page.click('#tabs [data-tab=character]');
  await page.fill('#learn input', 'I like Sapphire');
  await page.keyboard.press('Enter');
  await page.waitForSelector('[data-forget]');
  const pending = page.waitForEvent('download');
  await page.click('[data-do=exportMemory]');
  const download = await pending;
  assert.equal(download.suggestedFilename(), 'yamper-memories.json');
  let data = '';
  for await (const chunk of await download.createReadStream()) data += chunk;
  assert(JSON.parse(data).facts.includes('I like Sapphire'));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.click('#tabs [data-tab=chat]');
  assert.equal(await page.getAttribute('[data-do=aloud]', 'aria-pressed'), 'true');
  await page.click('[data-do=aloud]');
  assert.equal(await page.getAttribute('[data-do=aloud]', 'aria-pressed'), 'false');
  await page.reload();
  await page.waitForSelector('[data-do=aloud]:not([disabled])');
  assert.equal(await page.getAttribute('[data-do=aloud]', 'aria-pressed'), 'false');
  await page.click('[data-do=aloud]');
  await page.reload();
  await page.waitForSelector('[data-do=aloud]:not([disabled])');
  assert.equal(await page.getAttribute('[data-do=aloud]', 'aria-pressed'), 'true');
  await page.fill('#ask input', 'What is my name?');
  await page.keyboard.press('Enter');
  await page.locator('.talk .it').filter({ hasText: "I don't know yet" }).waitFor();
  await page.click('[data-do=fresh]');
  await page.waitForSelector('.talk .it', { state: 'detached' });
  assert(!frames.some(f => /Clementine|Sapphire|What is my name/.test(f)));
  await page.click('#tabs [data-tab=character]');
  await page.waitForSelector('[data-do=exportMemory]');
  await page.click('#tabs [data-tab=home]');
  await page.evaluate(() => yamper.home.act(yamper.S.id, 'find'));
  await page.waitForSelector('text=Over here!');
  await page.evaluate(() => yamper.home.act(yamper.S.id, 'hush'));
  await page.waitForSelector('text=Ready when you are');
  await page.evaluate(() => yamper.home.act(yamper.S.id, 'pet'));
  await page.evaluate(() => yamper.home.act(yamper.S.id, 'cheer'));
  await until(() => page.evaluate(() => yamper.home.yampers.get(yamper.S.id).live.eyes?.[1] === 'excited'), 'excited eyes', 5e3);
  await page.waitForSelector('text=Getting hungry');
  await page.evaluate(() => yamper.home.slide(yamper.S.id, 'brightness', 40));
  await until(() => page.evaluate(() => {
    const eyes = yamper.home.yampers.get(yamper.S.id).live.eyes;
    return eyes?.[0] === 'menu' && eyes?.[2]?.left === 'Eyes' && eyes?.[2]?.right === '40%' && eyes?.[2]?.edit;
  }), 'menu eyes', 5e3);
  await page.evaluate(() => yamper.home.slide(yamper.S.id, 'volume', 80));
  await until(() => page.evaluate(() => yamper.home.yampers.get(yamper.S.id).live.eyes?.[0] === 'level' && yamper.home.yampers.get(yamper.S.id).live.eyes?.[2]?.percent === 80), 'level eyes', 5e3);
  await until(() => page.evaluate(() => yamper.home.yampers.get(yamper.S.id).live.eyes?.[0] === 'idle'), 'eyes back to idle', 5e3);
  device.kill();
  await page.waitForSelector('[data-do=exportMemory]', { state: 'detached' });
  assert(!(await page.innerText('main')).includes('Sapphire'));
  assert.deepEqual(errors, []);
  console.log('V2 pairing, voltage, schedule, private export, silent chat and disconnect passed.');
} finally {
  device?.kill();
  await browser?.close();
  await site.close();
}
