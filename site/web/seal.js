// Opens what Yamper sealed for this browser: memories, spoken words and names of timers.
// The other side is software/yamper/sealed.py. The server only passes the sealed text on.
const text = new TextEncoder(), FROM = text.encode('yamper'), TO = text.encode('browser'), WRAP = text.encode('yamper key');
const bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0)), pack = b => btoa(String.fromCharCode(...new Uint8Array(b)));
const aes = (nonce, purpose) => ({ name: 'AES-GCM', iv: nonce, additionalData: purpose });
const open = async (key, sealed, purpose) => { const d = bytes(sealed); return crypto.subtle.decrypt(aes(d.slice(0, 12), purpose), key, d.slice(12)); };

const number = v => typeof v === 'number' && Number.isFinite(v), rows = good => v => Array.isArray(v) ? v.filter(r => Array.isArray(r) && good(r)) : undefined;
const NUMBERS = {
  battery: v => v === null || number(v) ? v : undefined, battery_mv: v => number(v) ? v : undefined,
  together: v => Array.isArray(v) && v.length === 2 && v.every(number) ? v : undefined,
  reports: rows(([id, , at]) => number(id) && number(at)), timers: rows(([id, , due]) => number(id) && number(due)),
};
/** The server cannot look inside, so nobody checked this yet. The page writes these numbers into its HTML as they are; anything else goes. */
function checked(fields) { for (const k in NUMBERS) if (Object.hasOwn(fields, k)) { fields[k] = NUMBERS[k](fields[k]); if (fields[k] === undefined) delete fields[k]; } return fields; }

export const possible = !!globalThis.crypto?.subtle;
export class Seal {
  #own = possible && crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, false, ['deriveBits']);
  #keys = new Map();
  async invitation() { return pack(await crypto.subtle.exportKey('raw', (await this.#own).publicKey)); }
  async accept(id, { k, w }) {
    const peer = await crypto.subtle.importKey('raw', bytes(k), { name: 'ECDH', namedCurve: 'P-256' }, false, []);
    const secret = await crypto.subtle.deriveBits({ name: 'ECDH', public: peer }, (await this.#own).privateKey, 256);
    const base = await crypto.subtle.importKey('raw', secret, 'HKDF', false, ['deriveKey']);
    const lock = await crypto.subtle.deriveKey({ name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array(), info: WRAP }, base, { name: 'AES-GCM', length: 256 }, false, ['decrypt']);
    this.#keys.set(id, await crypto.subtle.importKey('raw', await open(lock, w, WRAP), 'AES-GCM', false, ['encrypt', 'decrypt']));
  }
  has(id) { return this.#keys.has(id); }
  async open(id, sealed) { return checked(JSON.parse(new TextDecoder().decode(await open(this.#keys.get(id), sealed, FROM)), (k, v) => k === '__proto__' ? undefined : v)); }
  async close(id, value) {
    const nonce = crypto.getRandomValues(new Uint8Array(12)), data = await crypto.subtle.encrypt(aes(nonce, TO), this.#keys.get(id), text.encode(JSON.stringify(value)));
    const all = new Uint8Array(12 + data.byteLength); all.set(nonce); all.set(new Uint8Array(data), 12); return pack(all);
  }
}
