// The website and simulated Yampers on this computer, for the checks and for trying it.
import { execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { connect } from 'node:net';
import { cpus, loadavg } from 'node:os';
import { setTimeout as wait } from 'node:timers/promises';
import { LOGINS } from './stand-ins.mjs';

export const SITE = new URL('..', import.meta.url).pathname, REPO = new URL('../..', import.meta.url).pathname;
export const PYTHON = [`${REPO}software/.venv/bin/python`, 'python3'].find(p => p === 'python3' || existsSync(p));
const wrangler = `${SITE}node_modules/.bin/wrangler`;
/** On a computer that is busy with other things everything takes longer, and that is not a mistake. */
export const patience = ms => ms * Math.min(Math.max(loadavg()[0] / cpus().length, 1), 8);
export async function until(test, what, ms = 60e3) { for (const end = Date.now() + patience(ms); Date.now() < end; await wait(50)) { const found = await test(); if (found) return found; } throw new Error(`waited too long for ${what}`); }

/** Is something on this port already, on either kind of localhost? */
const taken = port => Promise.all(['127.0.0.1', '::1'].map(host => new Promise(done => { const s = connect({ port, host }); s.once('connect', () => { s.destroy(); done(true); }); s.once('error', () => done(false)); }))).then(all => all.includes(true));
export async function freePort(port) { while (await taken(port)) port += 1; return port; }

/** Ask a program to stop, and insist after a few seconds. Ctrl+C may have ended it already. */
async function end(program, signal) {
  if (program.exitCode != null || program.signalCode) return;
  const gone = new Promise(done => program.once('exit', () => done(true))); program.kill(signal);
  if (!await Promise.race([gone, wait(6000)])) program.kill('SIGKILL');
}

export async function website({ port, folder, admin, apps, show = false }) {
  const settings = { LOCAL: 'yes', ADMIN_EMAIL: admin, COMPOSIO_API_KEY: 'stand-in', TURNSTILE_SECRET: 'stand-in', COMPOSIO_URL: apps, COMPOSIO_AUTH: LOGINS };
  if (await taken(port)) throw new Error(`Another program already uses port ${port}.`);
  mkdirSync(folder, { recursive: true }); const file = `${folder}/settings.env`; writeFileSync(file, Object.entries(settings).map(([k, v]) => `${k}='${v}'\n`).join(''));
  execFileSync(wrangler, ['d1', 'migrations', 'apply', 'yamper', '--local', '--persist-to', folder], { cwd: SITE, env: { ...process.env, CI: '1' }, stdio: 'pipe' });
  const server = spawn(wrangler, ['dev', '--ip', 'localhost', '--port', String(port), '--persist-to', folder, '--env-file', file, '--infer-origin-from-routes=false', '--show-interactive-dev-session=false'], { cwd: SITE, stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, WRANGLER_SEND_METRICS: 'false' } });
  let log = ''; for (const out of [server.stdout, server.stderr]) out.on('data', d => { log += d; if (show) process.stdout.write(d); });
  const url = `http://localhost:${port}`; await until(() => fetch(url).then(r => r.ok, () => server.exitCode != null && Promise.reject(new Error(log))), 'the website', 60e3);
  return { url, log: () => log, close: () => end(server, 'SIGINT') };
}

/** A simulated Yamper, started again after a restart as systemd does. */
export class Yamper {
  log = ''; states = []; starts = 0;
  constructor({ site, folder, openrouter, software = `${REPO}software`, updates = false, clean = true }) {
    if (clean) rmSync(folder, { recursive: true, force: true }); mkdirSync(folder, { recursive: true });
    this.options = { cwd: software, env: { PATH: process.env.PATH, HOME: folder, YAMPER_STATE_DIR: folder, OPENROUTER_URL: openrouter, CHATGPT_LOGIN_URL: openrouter, CHATGPT_URL: `${openrouter}/v1`, PYTHONUNBUFFERED: '1', INVOCATION_ID: 'checks', LLM_PROVIDER: 'openrouter', AUDIO_PROVIDER: 'free', OPENROUTER_API_KEY: '', HACKCLUB_API_KEY: '', OPENAI_API_KEY: '', SENTRY_DSN: '', TIMEZONE: '', BATTERY_POLL_SECONDS: '1', ...(updates ? { YAMPER_SIM_UPDATES: '1' } : {}) } };
    this.site = site; this.updates = updates; this.start();
  }
  start() {
    if (this.updates) execFileSync(PYTHON, ['-m', 'yamper.preflight'], { ...this.options, stdio: 'pipe' }); this.starts += 1;
    this.process = spawn(PYTHON, ['-m', 'yamper', '--simulate', '--site', this.site], { ...this.options, stdio: ['pipe', 'pipe', 'pipe'] });
    this.process.stdin.on('error', () => { }); // it stopped while something was typed
    let rest = '';
    this.process.stdout.on('data', d => { this.log += d; const lines = (rest + d).split('\n'); rest = lines.pop(); for (const line of lines) if (line.startsWith('STATE ')) this.states.push(JSON.parse(line.slice(6))); });
    this.process.stderr.on('data', d => { this.log += d; });
    this.process.on('exit', code => { if (!this.stopping && code !== 0 && this.starts < 9) setTimeout(() => this.start(), 300); });
  }
  do(...lines) { for (const line of lines) if (this.process.stdin.writable) this.process.stdin.write(line + '\n'); }
  /** A question that arrives just when it restarts is lost, so ask again after a while. */
  async state() { const n = this.states.length; let asked = 0; return until(() => { if (Date.now() - asked > 3000) { asked = Date.now(); this.do(':state'); } return this.states[n]; }, 'the state of a Yamper'); }
  until(test, what, ms) { return until(async () => { const s = await this.state().catch(() => null); return s && test(s) && s; }, what, ms); }
  async stop() { this.stopping = true; await end(this.process, 'SIGTERM'); }
}
