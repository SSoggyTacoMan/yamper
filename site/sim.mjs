// npm run sim: a Yamper on this computer that looks, listens and talks like the real one.
// It uses your own microphone, speaker, account and AI. SITE=... connects it to another website.
import { spawn } from 'node:child_process';
import { cp, mkdir } from 'node:fs/promises';
import { build } from 'esbuild';

const here = new URL('.', import.meta.url).pathname, pages = `${here}.wrangler/sim-pages`, state = `${here}.wrangler/live-sim`;
await mkdir(pages, { recursive: true }); await mkdir(state, { recursive: true, mode: 0o700 });
for (const file of ['index.html', 'sim.css']) await cp(`${here}sim/${file}`, `${pages}/${file}`);
await build({ entryPoints: [`${here}sim/sim.js`], outdir: pages, bundle: true, minify: true, format: 'esm', target: 'safari17', legalComments: 'none' });
// Empty keys win from software/.env: this Yamper uses only what you connected on the website.
const none = Object.fromEntries(['OPENROUTER_API_KEY', 'HACKCLUB_API_KEY', 'OPENAI_API_KEY', 'GOOGLE_API_KEY', 'SENTRY_DSN'].map(name => [name, '']));
const yamper = spawn('.venv/bin/python', ['-m', 'yamper', '--simulate', '--site', process.env.SITE || 'https://yamper.ssoggy.com', '--window', pages], {
  cwd: `${here}../software`, stdio: 'inherit', env: { ...process.env, ...none, LLM_PROVIDER: 'openrouter', AUDIO_PROVIDER: 'free', YAMPER_STATE_DIR: state, PYTHONUNBUFFERED: '1' },
});
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => yamper.kill('SIGTERM'));
yamper.on('error', () => { console.error('Set up software first: see docs/SOFTWARE.md'); process.exit(1); });
yamper.on('exit', code => process.exit(code ?? 1));
