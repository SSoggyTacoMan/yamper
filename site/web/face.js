// Yamper's face, ported from software/yamper/face.py so the page shows what the real eyes do.
// Yamper only reports a word such as "listening"; the movement is made here. A test compares
// the names of the states and feelings in both files.
const W = 128, H = 64, CX = 64, CY = 32, TAU = Math.PI * 2;
const BASE = { width: 27, height: 27, pupil: 13, x: 0, y: 0, top: 0, tilt: 0, bottom: 0 };
const look = (pose = {}, o = {}) => ({ pose: { ...BASE, ...pose }, right: {}, speed: 12, blink: true, glance: 0, shape: 'round', bounce: 0, over: '', ...o });
export const MOODS = {
  neutral: look({}, { glance: .5 }),
  happy: look({ bottom: .3, y: -.35, height: 26 }, { glance: .3 }),
  excited: look({ bottom: .25, pupil: 15 }, { glance: .6, shape: 'star', bounce: 2 }),
  love: look({ bottom: .12, pupil: 16 }, { glance: .1, shape: 'heart', bounce: 1 }),
  curious: look({ y: -.25 }, { right: { height: 31, width: 29, pupil: 15 }, glance: .6 }),
  confused: look({ top: .35, tilt: .15 }, { right: { top: 0, height: 29 }, glance: .8 }),
  surprised: look({ width: 30, height: 31, pupil: 8 }, { speed: 25, blink: false }),
  sad: look({ top: .3, tilt: -.4, y: .45, pupil: 14 }, { speed: 6, glance: .1 }),
  sleepy: look({ top: .55, y: .35, height: 24 }, { speed: 4, glance: .1 }),
  proud: look({ top: .15, bottom: .22, y: -.1 }, { glance: .1 }),
  grumpy: look({ top: .32, tilt: .45, pupil: 11 }, { glance: .2 }),
  angry: look({ top: .4, tilt: .7, pupil: 10 }, { speed: 16, glance: .1 }),
  silly: look({ bottom: .2, x: .6, y: .3 }, { right: { x: -.6, height: 22 }, bounce: 1 }),
  laughing: look({}, { blink: false, bounce: 4, over: 'joy' }),
  wink: look({ bottom: .2 }, { right: { top: 1 }, blink: false }),
  cool: look({}, { blink: false, over: 'shades' }),
  shy: look({ top: .1, x: .5, y: .6, pupil: 15 }, { glance: .1, over: 'blush' }),
  determined: look({ top: .22, tilt: .3, bottom: .12, pupil: 12 }, { glance: .1 }),
  bored: look({ top: .5, x: .7, y: -.1, height: 25 }, { speed: 5, glance: .2 }),
  dizzy: look({}, { blink: false, shape: 'spiral', bounce: 1 }),
};
export const STATES = {
  idle: look({}, { glance: 1 }), speaking: look({}, { glance: .35 }),
  listening: look({ width: 29, height: 29, pupil: 16, y: -.1 }, { speed: 20, glance: .05 }),
  thinking: look({ top: .15, x: .45, y: -.45, pupil: 11 }, { right: { top: .25 }, glance: .15 }),
  searching: look({ pupil: 11 }, { right: { width: 30, height: 30, pupil: 17 }, over: 'glass' }),
  reading: look({ top: .28, y: .1, pupil: 11 }),
  writing: look({ top: .35, y: .6, pupil: 12 }, { speed: 16 }),
  grooving: look({ bottom: .25, pupil: 14 }, { bounce: 5, shape: 'note' }),
  asleep: look({ top: 1, height: 20 }, { speed: 3, blink: false }),
  waking: look({ height: 30, pupil: 12 }, { speed: 7 }),
  boot: look({}, { speed: 5, blink: false }),
  goodbye: look({ top: 1, height: 3, width: 30 }, { speed: 6, blink: false }),
};
const between = (a, b) => a + Math.random() * (b - a), clamp = (v, a, b) => Math.min(Math.max(v, a), b);

export class Face {
  constructor() {
    this.state = 'idle'; this.mood = 'neutral'; this.data = {}; this.light = 1; this.follow = { x: 0, y: 0 };
    this.since = 0; this.last = 0; this.poses = [{ ...BASE, top: 1, height: 2 }, { ...BASE, top: 1, height: 2 }];
    this.gaze = [0, 0]; this.aim = [0, 0]; this.nextGlance = 0; this.nextBlink = 1.5; this.blinkAt = -10;
    this.canvases = [0, 1].map(() => Object.assign(document.createElement('canvas'), { width: W, height: H }));
    this.pens = this.canvases.map(c => c.getContext('2d', { willReadFrequently: true }));
  }
  set(state, mood = 'neutral', data = {}) {
    if (state !== this.state || state === 'timer' && data.seconds !== this.data.seconds) this.since = this.last;
    if (state === 'offline') state = 'off';
    if (!STATES[state] && !SCREENS[state]) state = 'idle'; if (!MOODS[mood]) mood = 'neutral';
    Object.assign(this, { state, mood, data });
  }
  look() {
    if (this.state === 'speaking') return MOODS[this.mood];
    if (this.state === 'idle') return { ...MOODS[this.mood], glance: Math.max(MOODS[this.mood].glance, .6) };
    return STATES[this.state] || MOODS.neutral;
  }
  frame(now) {
    const dt = clamp(now - this.last, 0, .25), age = now - this.since, l = this.look(), step = 1 - Math.exp(-l.speed * dt);
    this.last = now;
    this.poses.forEach((p, i) => { const t = i ? { ...l.pose, ...l.right } : l.pose; for (const k in BASE) p[k] += (t[k] - p[k]) * step; });
    if (l.glance && now >= this.nextGlance) { const r = l.glance * [0, .3, .7][Math.random() * 3 | 0]; this.aim = [between(-r, r), between(-r, r) * .6]; this.nextGlance = now + between(.8, 3.5); }
    if (!l.glance) this.aim = [0, 0];
    const jump = 1 - Math.exp(-30 * dt), busy = this.follow.x || this.follow.y;
    this.gaze = this.gaze.map((g, i) => g + ((busy && l.glance > .2 ? [this.follow.x, this.follow.y][i] : this.aim[i]) - g) * jump);
    if (l.blink && now >= this.nextBlink) { this.blinkAt = now; this.nextBlink = now + (Math.random() < .15 ? .3 : between(2, 6)); }
    const b = now - this.blinkAt, closed = b < 0 || b >= .2 ? 0 : b < .07 ? b / .07 : 1 - (b - .07) / .13;
    this.pens.forEach(g => { g.fillStyle = '#000'; g.fillRect(0, 0, W, H); g.fillStyle = g.strokeStyle = '#fff'; g.lineCap = 'butt'; });
    if (SCREENS[this.state]) SCREENS[this.state](this.pens[0], this.pens[1], this.data, age);
    else this.pens.forEach((g, i) => {
      const p = this.poses[i], breath = Math.sin(now * TAU / 4.5);
      let shift = breath * .7, h = p.height + breath * .8;
      if (this.state === 'speaking') h += (.5 + .5 * Math.sin(now * 13) * Math.sin(now * 5.3)) * 3.5;
      if (l.bounce) shift -= Math.abs(Math.sin(now * 7)) * l.bounce;
      if (l.over === 'joy') return joy(g, i, age, shift); if (l.over === 'shades') return shades(g, i, age);
      let x = p.x + this.gaze[0], y = p.y + this.gaze[1];
      if (this.state === 'searching') { x = Math.sin(age * 2.1) * .9; y = Math.sin(age * 1.3) * .35; }
      if (this.state === 'reading') { x = age * 1.1 % 2 - 1; y = .1 + (age * .55 | 0) % 3 * .3; }
      if (this.state === 'writing') { x = age * .8 % 1.6 - .8 + Math.sin(age * 23) * .12; y = .6; }
      if (l.shape === 'spiral') { x = Math.cos(age * 5) * .3; y = Math.sin(age * 5) * .3; }
      eye(g, { ...p, height: h, x, y, top: Math.max(p.top, closed) }, i, l.shape, shift, age);
      if (l.over === 'glass' && i) { arc(g, CX, CY, 32, 0, 360, 3); line(g, CX + 23, CY + 22, CX + 44, 62, 7); }
      if (l.over === 'blush') for (let n = 0; n < 3; n++) line(g, CX - 15 + n * 12, 63, CX - 9 + n * 12, 57, 2);
    });
    if (this.state === 'asleep') for (let n = 0; n < (age * .8 | 0) % 4; n++) text(this.pens[1], 'z', 20 - n * 7, 10 + n * 3, CX + 22 + n * 10);
    if (this.state === 'thinking') for (let n = 0; n < 3; n++) dot(this.pens[1], CX + n * 9 + 35, 58 - 4 * Math.max(Math.sin(age * 5 - n * .8), 0), 2);
    // Real pixels are only on or off.
    let changed = false;
    this.pens.forEach((g, i) => {
      const d = g.getImageData(0, 0, W, H), v = 255 * this.light; let sum = v | 0;
      for (let k = 0; k < d.data.length; k += 4) { const on = d.data[k] > 127; if (on) sum = (sum * 31 + k) | 0; d.data[k] = on ? v * .96 : 2; d.data[k + 1] = on ? v : 3; d.data[k + 2] = on ? v : 4; }
      g.putImageData(d, 0, 0); if (sum !== g.sum) { g.sum = sum; changed = true; }
    });
    return changed;
  }
}
const dot = (g, x, y, r) => { g.beginPath(); g.arc(x, y, r, 0, TAU); g.fill(); };
const poly = (g, p, stroke) => { g.beginPath(); p.forEach(([x, y]) => g.lineTo(x, y)); g.closePath(); stroke ? g.stroke() : g.fill(); };
const line = (g, x1, y1, x2, y2, w) => { g.lineWidth = w; g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); };
const arc = (g, x, y, r, a, b, w) => { g.lineWidth = w; g.beginPath(); g.arc(x, y, r - w / 2, a * TAU / 360, b * TAU / 360); g.stroke(); };
// No text is smaller than 2.5 mm on the real eyes, and never more than two short lines.
const SMALL = 21, WIDEST = W - 2, font = (g, size) => g.font = `600 ${size}px -apple-system, "Segoe UI", system-ui, sans-serif`;
const wide = (g, t, size = SMALL) => { font(g, size); return g.measureText(t).width; };
function shorten(g, t) { if (wide(g, t) <= WIDEST) return t; while (t && wide(g, t + '…') > WIDEST) t = t.slice(0, -1); return t.trimEnd() + '…'; }
function text(g, t, y, size, x = CX) {
  if (size > SMALL) { t = shorten(g, String(t)); while (size > SMALL && wide(g, t, size) > WIDEST) size--; } font(g, size);
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(t, x, y + size * .05);
}
export function lines(g, t, size = 34) {
  const out = ['']; for (const w of String(t).split(/\s+/).filter(Boolean)) { const longer = `${out.at(-1)} ${w}`.trim(); if (!out.at(-1) || out.length === 2 || wide(g, longer) <= WIDEST) out[out.length - 1] = longer; else out.push(w); }
  if (out.length === 1) return text(g, out[0], 32, size); size = Math.min(size, 26); while (size > SMALL && Math.max(...out.map(l => wide(g, l, size))) > WIDEST) size--; out.forEach((l, i) => text(g, l, i ? 46 : 18, size));
}
function joy(g, side, age, shift) {
  const y = CY + 10 + shift; g.lineWidth = 7; g.lineJoin = 'round'; g.beginPath(); g.moveTo(CX - 25, y); g.lineTo(CX, y - 24); g.lineTo(CX + 25, y); g.stroke();
  if (side && age % 1.4 < .9) { const x = CX + 36, t = 26 + age % 1.4 * 26; dot(g, x, t + 4, 4); poly(g, [[x - 3, t + 3], [x + 3, t + 3], [x, t - 5]]); }
}
function shades(g, side, age) {
  const d = Math.max(0, 1 - age * 2.2) * -44, shine = 34 + Math.max(age % 4 - .6, 0) * 90; g.fillRect(side ? 0 : 102, 16 + d, 26, 7);
  g.beginPath(); g.roundRect(20, 12 + d, 88, 40, 14); g.fill(); g.fillRect(20, 12 + d, 88, 10); g.fillStyle = '#000'; g.beginPath(); g.roundRect(25, 17 + d, 78, 30, 11); g.fill(); g.fillStyle = '#fff';
  for (const o of [0, 12]) if (shine + o < 92) line(g, shine + o, 42 + d, shine + o + 12, 22 + d, 4);
}
function eye(g, p, side, shape, shift, age = 0) {
  const cy = CY + shift, w = p.width, h = Math.max(p.height, 1), lid = clamp(p.top, 0, 1);
  if (lid > .93 || h < 3) { g.lineWidth = 3; g.beginPath(); g.ellipse(CX, cy - 1, w * .8, 6, 0, 20 * TAU / 360, 160 * TAU / 360); g.stroke(); return; }
  g.beginPath(); g.roundRect(CX - w, cy - h, w * 2, h * 2, Math.min(w, h) * .85); g.fill();
  const x = CX + clamp(p.x, -1, 1) * Math.max(w - p.pupil - 3, 0), y = cy + clamp(p.y, -1, 1) * Math.max(h - p.pupil - 3, 0), r = p.pupil;
  g.fillStyle = '#000';
  if (shape === 'heart') { const q = r * .55; dot(g, x - .95 * q, y - .5 * q, 1.03 * q); dot(g, x + .95 * q, y - .5 * q, 1.03 * q); poly(g, [[x - 1.9 * q, y], [x + 1.9 * q, y], [x, y + 2 * q]]); }
  else if (shape === 'star') poly(g, [...Array(10)].map((_, i) => { const n = r * (i % 2 ? .5 : 1.1), a = Math.PI * i / 5 - Math.PI / 2; return [x + n * Math.cos(a), y + n * Math.sin(a)]; }));
  else if (shape === 'spiral') { g.strokeStyle = '#000'; g.lineWidth = 4; g.beginPath(); for (let n = 0; n < 34; n++) { const a = n * .45 - age * 6, q = n / 33 * r * 1.5; g.lineTo(x + Math.cos(a) * q, y + Math.sin(a) * q); } g.stroke(); g.strokeStyle = '#fff'; }
  else if (shape === 'note') { const q = r * .42, u = y - r * .8; g.strokeStyle = '#000'; for (const s of [-1, 1]) { const a = x + s * r * .55, b = y + r * .6; g.beginPath(); g.ellipse(a, b, q * 1.2, q, 0, 0, TAU); g.fill(); line(g, a + q, b, a + q, u, 3); } line(g, x - r * .55 + q - 1, u, x + r * .55 + q + 1, u, 5); g.strokeStyle = '#fff'; }
  else { dot(g, x, y, r); g.fillStyle = '#fff'; dot(g, x - r * .35, y - r * .4, r * .33); g.fillStyle = '#000'; }
  if (lid > .01 || Math.abs(p.tilt) > .02) { const e = cy - h + lid * 2 * h, s = p.tilt * h * .8 * (side ? -1 : 1); poly(g, [[CX - w - 2, -H], [CX + w + 2, -H], [CX + w + 2, e + s], [CX - w - 2, e - s]]); }
  if (p.bottom > .02) { const up = p.bottom * 2 * h, b = cy + h; g.beginPath(); g.ellipse(CX, b + up * .3, w * 1.35, up * 1.3, 0, 0, TAU); g.fill(); }
  g.fillStyle = '#fff';
}
function battery(g, percent, bolt) {
  g.lineWidth = 3; g.beginPath(); g.roundRect(21.5, 15.5, 77, 33, 6); g.stroke(); g.fillRect(101, 25, 6, 14); g.fillRect(26, 20, 68 * clamp(percent, 0, 100) / 100, 24);
  if (bolt) { const p = [[66, 16], [50, 35], [60, 35], [54, 49], [72, 28], [61, 28]]; poly(g, p); g.strokeStyle = '#000'; g.lineWidth = 2; poly(g, p, 1); g.strokeStyle = '#fff'; }
}
function wifi(g, arcs = 3, crossed = true) {
  for (const r of [12, 22, 32].slice(0, arcs)) arc(g, CX, 46, r, 225, 315, 4); dot(g, CX, 46, 3); if (!crossed) return; g.strokeStyle = '#000'; line(g, CX - 26, 54, CX + 26, 8, 9); g.strokeStyle = '#fff'; line(g, CX - 26, 54, CX + 26, 8, 4);
}
function hourglass(g, age) {
  line(g, 44, 6, 84, 6, 4); line(g, 44, 56, 84, 56, 4); g.lineWidth = 1; poly(g, [[48, 9], [80, 9], [64, 32]], 1); poly(g, [[48, 54], [80, 54], [64, 32]], 1);
  const done = age * .25 % 1, a = 13 * (1 - done), b = 14 * done; poly(g, [[64 - a, 12 + 16 * done], [64 + a, 12 + 16 * done], [64, 31]]); poly(g, [[64 - b, 53], [64 + b, 53], [64, 53 - 16 * done]]); line(g, 64, 32, 64, 53, 1);
}
const two = n => String(n).padStart(2, '0');
export const SCREENS = {
  off() {},
  error(l, r) { for (const g of [l, r]) { line(g, 47, 15, 81, 49, 5); line(g, 47, 49, 81, 15, 5); } },
  wifi_error(l, r, d) { wifi(l); lines(r, d.text || 'no internet'); },
  wifi_try(l, r, d, age) { wifi(l, (age * 2.5 | 0) % 4, false); lines(r, 'trying…'); },
  press_dial(l, r, d, age) {
    const down = Math.max(Math.sin(age * 5), 0) * 5; l.lineWidth = 4; l.beginPath(); l.roundRect(40, 40 + down, 48, 20 - down, 4); l.stroke(); line(l, 28, 61, 100, 61, 4);
    line(l, CX, 3 + down, CX, 20 + down, 6); poly(l, [[52, 18 + down], [76, 18 + down], [64, 32 + down]]); lines(r, 'Press my dial');
  },
  wifi_setup(l, r) { lines(l, 'Join WiFi'); lines(r, 'Yamper Setup'); },
  setup_needed(l, r) { l.lineWidth = 5; l.beginPath(); l.arc(36, 32, 11.5, 0, TAU); l.stroke(); line(l, 50, 32, 100, 32, 5); for (const x of [82, 96]) line(l, x, 32, x, 45, 5); lines(r, 'No AI yet'); },
  words(l, r, d) { text(l, d.left ?? '', 32, 46); text(r, d.right ?? '', 32, 46); },
  menu(l, r, d) {
    lines(l, d.left ?? '');
    if (d.right) {
      lines(r, d.right);
      // V2 boards show the item list and its value at once: dots under the name, a bar under an edited value.
      if (d.count) for (let n = 0; n < d.count; n++) dot(l, CX + (n - (d.count - 1) / 2) * 17, 52, n === d.at ? 6 : 2);
      if (d.edit) { r.fillRect(34, 54, 60, 4); }
      return;
    }
    for (let n = 0; n < d.count; n++) dot(r, CX + (n - (d.count - 1) / 2) * 17, 32, n === d.at ? 6 : 2);
  },
  level(l, r, d) { for (let n = 0; n < 8; n++) { const h = 6 + n * 6; l.lineWidth = 1; l[d.percent > n * 12.5 ? 'fillRect' : 'strokeRect'](12.5 + n * 13, 58.5 - h, 9, h); } text(r, `${d.percent}%`, 32, 40); },
  muted(l, r) { for (const g of [l, r]) { poly(g, [[36, 24], [50, 24], [68, 10], [68, 54], [50, 40], [36, 40]]); line(g, 78, 22, 96, 42, 4); line(g, 78, 42, 96, 22, 4); } },
  battery(l, r, d, age) { battery(l, d.percent * Math.min(age / .6, 1), d.charging); text(r, `${Math.round(d.percent)}%`, 32, 40); },
  charging(l, r, d, age) { battery(l, d.percent + (100 - d.percent) * (age * .6 % 1), true); text(r, `${Math.round(d.percent)}%`, 32, 40); },
  low_battery(l, r, d, age) { battery(l, age % 1.2 < .8 ? Math.max(d.percent, 8) : 0); text(r, `${Math.round(d.percent)}%`, 32, 34); },
  clock(l, r, d) { const [h, m] = String(d.text ?? '').split(':'), y = 27 + (+m || 0) * 5 % 11; text(l, h, y, 54); text(r, m ?? '', y, 54); },
  timer(l, r, d, age) { const s = Math.max(0, Math.ceil(d.seconds - age)); hourglass(l, age); s >= 3600 ? text(r, `${s / 3600 | 0}h${two(s % 3600 / 60 | 0)}`, 32, 40) : text(r, `${s / 60 | 0}:${two(s % 60)}`, 32, 44); },
  alarm(l, r, d, age) {
    const s = Math.sin(age * 18) * 6, x = CX + s; l.beginPath(); l.arc(x, 30, 21, Math.PI, 0); l.fill(); l.fillRect(x - 21, 29, 42, 15); l.fillRect(x - 26, 44, 52, 5); dot(l, x - s, 55, 5);
    if (age % .8 < .55) lines(r, d.label || 'Time’s up!');
  },
  power_off(l, r, d) { arc(l, CX, 34, 24, -50, 230, 5); line(l, CX, 5, CX, 30, 5); d.seconds == null ? (arc(r, CX, 34, 24, -50, 230, 5), line(r, CX, 5, CX, 30, 5)) : text(r, String(Math.max(0, Math.ceil(d.seconds))), 32, 54); },
  updating(l, r, d, age) { const a = age * 200; for (const g of [l, r]) arc(g, CX, CY, 24, a, a + 270, 6); },
};
