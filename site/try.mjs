// npm run try: the website on this computer with one simulated Yamper, nothing real connected.
// Type what happens around the Yamper, for example ":dial 3". ":help" shows everything.
import { createInterface } from 'node:readline';
import { execFileSync } from 'node:child_process';
import { standIns } from './checks/stand-ins.mjs';
import { freePort, SITE, website, Yamper } from './checks/world.mjs';

const folder = `${SITE}.wrangler/try`, port = await freePort(Number(process.env.PORT || 8787)), admin = process.env.ADMIN_EMAIL || 'me@example.com';
execFileSync('node', ['build.mjs'], { cwd: SITE });
const outside = await standIns(), site = await website({ port, folder: `${folder}/site`, admin, apps: outside.url });
const yamper = new Yamper({ site: site.url, folder: `${folder}/yamper`, openrouter: outside.url, clean: false });
const { code, paired } = await yamper.until(s => s.code || s.paired && s.connected, 'the simulated Yamper', 60e3);
console.log(`\nOpen ${site.url}\nLog in as ${admin}. The code is on the page itself, because there is no mail here.\n${paired ? 'The simulated Yamper is already in your household.' : `The eyes of the simulated Yamper say: ${code.slice(0, 2)} ${code.slice(2)}`}\n
What you can type here:
  :dial 3             turn the dial (or :dial -3)
  :tap  :hold         press the dial, or hold it for the menu
  :hear how are you   talk to it
  :timer 20 Pasta     set a timer
  :battery 12         (or :battery 60 plug)
  :wifi off           and :wifi on
  :state              what it looks like from the inside
  Ctrl+C              stop\n`);
let shown = yamper.log.length; setInterval(() => { const text = yamper.log.slice(shown); shown = yamper.log.length; for (const line of text.split('\n')) if (/^(STATE|that did not|website:)/.test(line)) console.log(line); }, 200);
const input = createInterface({ input: process.stdin }); input.on('line', line => { if (line.trim()) yamper.do(line.trim()); });
let stopping = false;
const stop = async () => { if (stopping) return; stopping = true; console.log('\nStopping…'); await Promise.all([yamper.stop(), site.close()]); outside.close(); process.exit(0); };
process.on('SIGINT', stop); process.on('SIGTERM', stop);
