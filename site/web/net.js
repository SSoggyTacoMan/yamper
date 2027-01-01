// The connection with the household, and everything this page knows about its Yampers.
import { possible, Seal } from './seal.js';
export class Problem extends Error {}

export async function ask(path, data) {
  let answer; try { answer = await fetch('/api/' + path, data && { method: 'POST', body: JSON.stringify(data) }); } catch { throw new Problem('No connection. Try again in a moment.'); }
  const result = await answer.json().catch(() => ({})); if (answer.ok) return result;
  throw Object.assign(new Problem(result.error || 'That did not work. Try again.'), { status: answer.status });
}

const HIDDEN = 30e3, SLIDER = 200, ANSWER = 20e3, SIGN = 20e3, DEAD = 8e3;
export class Home {
  yampers = new Map(); apps = []; offered = []; ready = false; connected = false;
  #seal; #socket; #tries = 0; #refs = new Map(); #ref = 0; #slow = new Map(); #timer; #pulse; #heard = false; #stopped = false;
  /** `changed(kind, id)` is called after every change. */
  constructor(changed) {
    this.changed = changed; this.open();
    // A page that nobody sees costs Yamper nothing.
    document.addEventListener('visibilitychange', () => { clearTimeout(this.#timer); if (document.hidden) this.#timer = setTimeout(() => this.#socket?.close(), HIDDEN); else if (!this.#socket) this.open(); });
    addEventListener('online', () => { if (!this.#socket) this.open(); });
  }
  stop() { this.#stopped = true; clearTimeout(this.#timer); clearTimeout(this.#pulse); this.#socket?.close(); }
  // A connection can be gone without anyone telling this page, for example on another WiFi. So it
  // asks for a sign of life now and then, and any message is one. The platform answers without
  // waking the server, which sees in the same way that this page is still there.
  #alive(s) {
    if (this.#socket !== s) return;
    this.#pulse = setTimeout(() => { if (s.readyState !== 1) return; this.#heard = false; s.send('p'); this.#pulse = setTimeout(() => { if (this.#heard) return this.#alive(s); this.#lost(s); s.close(); }, DEAD); }, SIGN);
  }
  open() {
    clearTimeout(this.#timer); if (this.#stopped) return;
    const s = this.#socket = new WebSocket(location.origin.replace('http', 'ws') + '/api/live'); this.#seal = new Seal();
    s.onopen = () => this.#alive(s); s.onmessage = e => { this.#heard = true; if (e.data === 'o') return; let m; try { m = JSON.parse(e.data); } catch { this.#lost(s); return s.close(); } /* damaged on its way: start again with everything */ this.#hear(m); }; s.onclose = ({ code }) => this.#lost(s, code);
  }
  #lost(s, code) {
    if (this.#socket !== s) return; clearTimeout(this.#pulse); this.#socket = null; this.connected = false; for (const r of this.#refs.values()) r.no('No connection. Try again in a moment.'); this.#refs.clear();
    for (const y of this.yampers.values()) if (y.s.version === 'esp32-v2') y.secret = {};
    if (this.#stopped) return; if (code === 4003) return location.reload(); this.changed('connection'); if (document.hidden) return;
    this.#timer = setTimeout(async () => { try { await ask('me'); } catch (e) { if (e.status === 401) return location.reload(); } this.open(); }, Math.min(1000 * 2 ** this.#tries++, 30e3) * (.5 + Math.random() / 2));
  }
  #send(message) { if (this.#socket?.readyState !== 1) return false; this.#socket.send(JSON.stringify(message)); return true; }
  async #invite(id) { if (possible) this.#send({ t: 'key', id, k: await this.#seal.invitation() }); }
  #hear(m) {
    if (m.t === 'all') {
      const old = this.yampers; this.yampers = new Map(m.yampers.map(y => [y.id, { ...y, live: {}, secret: old.get(y.id)?.secret || {}, aloud: old.get(y.id)?.aloud }])); this.apps = m.apps; this.offered = m.offered;
      this.ready = this.connected = true; this.#tries = 0; for (const y of m.yampers) if (y.online) this.#invite(y.id); return this.changed('all');
    }
    if (m.t === 'apps') { this.apps = m.on; return this.changed('apps'); }
    if (m.t === 'done') { const r = this.#refs.get(m.ref); this.#refs.delete(m.ref); return m.no ? r?.no(m.no) : r?.yes(m.r || {}); }
    if (m.t === 'new') { if (!this.yampers.has(m.id)) this.yampers.set(m.id, { id: m.id, s: {}, w: {}, online: false, seen: Date.now(), live: {}, secret: {} }); return this.changed('new', m.id); }
    if (m.t === 'left') { this.yampers.delete(m.id); return this.changed('left', m.id); }
    const y = this.yampers.get(m.id); if (!y) return;
    if (m.t === 'key') { const seal = this.#seal; y.opening = (y.opening || Promise.resolve()).then(() => seal.accept(y.id, m)).catch(() => { }); return; }
    if (m.t !== 'y') return;
    if (m.s) Object.assign(y.s, m.s); if (m.w) y.w = m.w; if (m.l) Object.assign(y.live, m.l); if (m.leaving) y.leaving = true;
    if ('online' in m) { y.online = m.online; y.live = {}; if (m.online) this.#invite(y.id); else { y.seen = m.seen; y.secret = { ...y.secret, say: '', ring: '' }; } }
    if (y.s.version === 'esp32-v2' && ('online' in m || y.leaving)) y.secret = {};
    if (m.p) this.#open(y, m.p); this.changed(m.no ? 'refused' : 'online' in m ? 'online' : 'now', y.id, m);
  }
  // One after the other, so the key is there first and an older sentence never overtakes a newer one.
  #open(y, sealed) {
    const seal = this.#seal, target = y.secret;
    y.opening = (y.opening || Promise.resolve()).then(async () => {
      if (!seal.has(y.id)) return;
      const fields = await seal.open(y.id, sealed);
      if (seal !== this.#seal || target !== y.secret || y.leaving) return;
      // V2 sends complete snapshots. Never merge a previous visit's memories into one.
      if (y.s.version === 'esp32-v2') for (const k of Object.keys(target)) delete target[k];
      Object.assign(target, fields);
      this.changed('now', y.id, {});
    }).catch(() => { });
  }

  /** Ask for another value. It counts when Yamper confirms it. */
  set(id, values) { for (const k in values) { const slow = `${id}\0${k}`; clearTimeout(this.#slow.get(slow)?.timer); this.#slow.delete(slow); } return this.#send({ t: 'set', id, s: values }); }
  /** The same for something that moves: at most five times a second, and always the last value. */
  slide(id, key, value) {
    const slow = `${id}\0${key}`, s = this.#slow.get(slow); if (s) { s.value = value; return; }
    this.#send({ t: 'set', id, s: { [key]: value } }); const mine = { value }; this.#slow.set(slow, mine);
    mine.timer = setTimeout(() => { this.#slow.delete(slow); if (mine.value !== value) this.slide(id, key, mine.value); }, SLIDER);
  }
  /** Ask Yamper to do something. Resolves when Yamper says that it did. */
  act(id, name, data = {}) {
    return new Promise((yes, no) => {
      const ref = ++this.#ref, end = text => { clearTimeout(timer); no(new Problem(text)); }, timer = setTimeout(() => { this.#refs.delete(ref); end('Yamper did not answer. Try again.'); }, name === 'look' ? 60e3 : ANSWER);
      this.#refs.set(ref, { yes: r => { clearTimeout(timer); yes(r); }, no: end }); if (!this.#send({ t: 'do', id, do: name, ref, ...data })) { this.#refs.delete(ref); end('No connection. Try again in a moment.'); }
    });
  }
  sealed(id) { return this.#seal.has(id); }
  unseal(id, sealed) { return this.#seal.open(id, sealed); }
  async secretly(id, name, value) { if (!this.#seal.has(id)) throw new Problem(possible ? 'Still connecting. Try again in a moment.' : 'This only works on a secure page.'); return this.act(id, name, { x: await this.#seal.close(id, value) }); }
}
