// npm run try: the website on this computer with one simulated Yamper, nothing real connected.
// It starts with the setup, like the first time. "npm run try -- --keep" goes on where you were.
// Type what happens around the Yamper, for example ":dial 3". ":help" shows everything.
import { createInterface } from 'node:readline';
import { execFileSync } from 'node:child_process';
import { rmSync } from 'node:fs';
import { standIns } from './checks/stand-ins.mjs';
import { freePort, SITE, website, Yamper } from './checks/world.mjs';

const folder = `${SITE}.wrangler/try`, port = await freePort(Number(process.env.PORT || 8787)), admin = process.env.ADMIN_EMAIL || 'me@example.com';
const keep = process.argv.includes('--keep'); if (!keep) rmSync(folder, { recursive: true, force: true });
execFileSync('node', ['build.mjs'], { cwd: SITE });
const outside = await standIns(), site = await website({ port, folder: `${folder}/site`, admin, apps: outside.url });
const yamper = new Yamper({ site: site.url, folder: `${folder}/yamper`, openrouter: outside.url, clean: false });
const { code, paired } = await yamper.until(s => s.code || s.paired && s.connected, 'the simulated Yamper', 60e3);
console.log(`\nOpen ${site.url}\nLog in as ${admin}. The code is on the page itself, because there is no mail here.\n${paired ? 'The simulated Yamper is still in your household.' : 'Then the page sets up the simulated Yamper with you.'}\nWhat you can type here:
  :dial 3             turn the dial (or :dial -3)
  :tap  :hold         press the dial, or hold it for the menu
  :hear how are you   talk to it
  :timer 20 Pasta     set a timer
  :battery 60 plug    dock it, and :battery 60 to take it along again
  :wifi off           and :wifi on
  :setup              as if it is new here; :state shows the address of its WiFi page
  :state              what it looks like from the inside
  Ctrl+C              stop\n`);
let shown = yamper.log.length; setInterval(() => { const text = yamper.log.slice(shown); shown = yamper.log.length; for (const line of text.split('\n')) if (/^(STATE|that did not|website:)/.test(line)) console.log(line); }, 200);
const input = createInterface({ input: process.stdin }); input.on('line', line => { if (line.trim()) yamper.do(line.trim()); });
let stopping = false;
const stop = async () => { if (stopping) return; stopping = true; console.log('\nStopping…'); await Promise.all([yamper.stop(), site.close()]); outside.close(); process.exit(0); };
process.on('SIGINT', stop); process.on('SIGTERM', stop);
