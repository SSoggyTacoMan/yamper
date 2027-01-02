// Render every face state to a contact sheet for visual review.
// Run `python3 -m http.server 8899` from the site/ directory first,
// then `CHROMIUM=<path> node checks/faces.mjs`.
import assert from 'node:assert/strict';
import { chromium } from 'playwright';
const screens = [
  ['idle', 'neutral', {}], ['idle', 'love', {}], ['idle', 'excited', {}], ['idle', 'sleepy', {}],
  ['listening', 'neutral', {}], ['thinking', 'neutral', {}], ['speaking', 'happy', {}], ['speaking', 'silly', {}],
  ['asleep', 'neutral', {}], ['offline', 'neutral', {}], ['error', 'neutral', {}], ['searching', 'neutral', {}],
  ['reading', 'neutral', {}], ['writing', 'neutral', {}], ['alarm', 'neutral', { label: 'Drink water' }], ['alarm', 'neutral', {}],
  ['menu', 'neutral', { left: 'Eyes', right: '80%', at: 3, count: 7 }],
  ['menu', 'neutral', { left: 'Eyes', right: '90%', edit: true }],
  ['menu', 'neutral', { left: 'SET', right: '05:00' }],
  ['menu', 'neutral', { left: 'STOP?', right: '03:45' }],
  ['timer', 'neutral', { seconds: 305 }], ['timer', 'neutral', { seconds: 3720 }],
  ['level', 'neutral', { percent: 80 }], ['muted', 'neutral', {}],
  ['battery', 'neutral', { percent: 75 }], ['charging', 'neutral', { percent: 40 }], ['low_battery', 'neutral', { percent: 12 }],
  ['press_dial', 'neutral', {}], ['wifi_setup', 'neutral', {}], ['setup_needed', 'neutral', {}],
];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM });
const page = await browser.newPage({ viewport: { width: 1400, height: 700 } });
await page.goto('http://127.0.0.1:8899/checks/blank.html');
await page.evaluate(async list => {
  const { Face } = await import('/web/face.js');
  const grid = document.getElementById('grid');
  for (const [state, mood, data] of list) {
    const cell = document.createElement('div');
    const label = document.createElement('div');
    label.textContent = `${state} ${mood} ${data.left || ''} ${data.right || data.label || data.percent || data.seconds || ''}`;
    label.style.cssText = 'font:10px monospace;color:#aaa';
    const face = new Face();
    face.set(state, mood, data);
    for (let t = 0; t < 1.4; t += 0.05) face.frame(t);
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;gap:2px';
    for (const c of face.canvases) { c.style.width = '128px'; row.append(c); }
    cell.append(label, row);
    grid.append(cell);
  }
}, screens);
assert(await page.evaluate(() => {
  const grid = document.getElementById('grid'), box = grid.getBoundingClientRect();
  return box.left >= 0 && box.right <= innerWidth && box.left + grid.scrollWidth <= innerWidth;
}), 'contact sheet fits the viewport');
await page.locator('#grid').screenshot({ path: '.wrangler/faces.png' });
await browser.close();
console.log('faces.png written');
