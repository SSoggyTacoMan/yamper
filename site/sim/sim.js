// The window of a simulated Yamper on this computer (software/yamper/simulate_window.py).
// The screens show the pixels of the firmware itself, not the drawing that the website makes.
import * as T from 'three';
import { Model } from '../web/model.js';
const $ = s => document.querySelector(s), W = 128, H = 64, key = new URLSearchParams(location.search).get('key') || '';
let now = { eyes: ['', ''], bright: 80, light: false }, fresh = false, model, ended = false, knob = 0;
const canvases = [0, 1].map(() => Object.assign(document.createElement('canvas'), { width: W, height: H }));
function paint() {
  now.eyes.forEach((bits, i) => {
    const g = canvases[i].getContext('2d'), d = g.createImageData(W, H), raw = atob(bits), v = 110 + now.bright * 1.45;
    for (let n = 0; n < W * H; n++) { const on = raw.charCodeAt(n >> 3) >> 7 - (n & 7) & 1; d.data.set(on ? [v * .96, v, v, 255] : [2, 3, 4, 255], n * 4); }
    g.putImageData(d, 0, 0);
  });
}
const face = { canvases, frame() { if (!fresh) return false; fresh = false; paint(); return true; } };
let queue = Promise.resolve();
const send = (what, clicks) => queue = queue.then(() => fetch('/do', { method: 'POST', headers: { 'X-Key': key }, body: JSON.stringify({ do: what, clicks }) })).catch(() => {});

// Press and let go always come in pairs, whatever the mouse, the keys or the window do.
const held = new Set();
function hold(what, on) {
  if (on === held.has(what)) return; on ? held.add(what) : held.delete(what);
  if (what === 'talk') { send(on ? 'press' : 'release'); $('#talk').classList.toggle('on', on); if (model) { model.parts.button.position.z = on ? -1.2 : 0; model.dirty = 9; } }
  else { send(on ? 'push' : 'let-go'); $('#push').classList.toggle('on', on); if (model) model.want.press = on ? 1.2 : 0; }
}
const letGo = () => { hold('talk', false); hold('push', false); };
function turn(clicks) { send('turn', clicks); knob += clicks * Math.PI / 10; if (model) model.want.knob = knob; }
addEventListener('blur', letGo); addEventListener('pointerup', letGo); addEventListener('pointercancel', letGo);
$('#talk').onpointerdown = () => hold('talk', true); $('#push').onpointerdown = () => hold('push', true);
for (const b of document.querySelectorAll('[data-turn]')) b.onclick = () => turn(+b.dataset.turn);
const KEYS = { Space: 'talk', Enter: 'push' };
addEventListener('keydown', e => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (KEYS[e.code]) { e.preventDefault(); if (!e.repeat) hold(KEYS[e.code], true); }
  else if (e.code === 'ArrowLeft' || e.code === 'ArrowRight') { e.preventDefault(); turn(e.code === 'ArrowLeft' ? -1 : 1); }
}, true);
addEventListener('keyup', e => { if (KEYS[e.code]) { e.preventDefault(); hold(KEYS[e.code], false); } }, true);
let rolled = 0;
addEventListener('wheel', e => { e.preventDefault(); rolled += e.deltaY || e.deltaX; const n = Math.trunc(rolled / 40); if (n) { rolled -= n * 40; turn(n); } }, { passive: false });
// The button and the dial on Yamper itself work too. Anywhere else, dragging turns Yamper around.
const ray = new T.Raycaster();
$('#view').addEventListener('pointerdown', e => {
  if (!model) return; const r = $('#view').getBoundingClientRect();
  ray.setFromCamera(new T.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), model.cam);
  const hit = ray.intersectObjects(Object.values(model.parts))[0]?.object, what = hit === model.parts.button ? 'talk' : hit === model.parts.knob ? 'push' : '';
  if (what) { e.stopPropagation(); hold(what, true); }
}, true);

const live = new EventSource(`/live?key=${encodeURIComponent(key)}`);
live.onmessage = e => {
  const was = now; now = JSON.parse(e.data); fresh = true;
  if (was.body !== now.body || was.dial !== now.dial) {
    document.documentElement.style.setProperty('--body', now.body);
    if (model) model.paint({ body: now.body, dial: now.dial });
    else { model = new Model($('#view'), face, { body: now.body, dial: now.dial }); model.want.pitch = .4; model.want.zoom = .78; globalThis.sim = { model, canvases }; }
  }
  model.want.glow = model.now.glow = now.light ? 1 : 0; if (was.light !== now.light) model.dirty = 9;
  $('#note').textContent = now.blocked ? 'I hear only silence. Allow the microphone: System Settings, Privacy & Security, Microphone. Then start me again.' : '';
};
live.addEventListener('end', () => { ended = true; live.close(); $('#note').textContent = 'Yamper has stopped. You can close this page.'; });
live.onerror = () => { if (!ended) { letGo(); $('#note').textContent = 'Yamper has stopped. You can close this page.'; } };
