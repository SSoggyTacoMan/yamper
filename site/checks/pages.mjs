// Checks that need no browser: the colours on every background, and the eyes of page and robot.
import { readFileSync as read } from 'node:fs';
import { DoubleSide, Mesh, MeshBasicMaterial, Raycaster, Vector3 } from 'three';
import { partGeometry, screenMesh } from '../web/model.js';
import { contrast, distance, icon, stage, theme, THEMED } from '../web/colour.js';
import { Seal } from '../web/seal.js';
import { REPO, SITE } from './world.mjs';

let bad = 0; const ok = (what, good, more = '') => { if (!good) bad++; console.log(good ? 'ok  ' : 'FAIL', what, more); };
const css = read(`${SITE}web/style.css`, 'utf8'), app = read(`${SITE}web/app.js`, 'utf8'), face = read(`${SITE}web/face.js`, 'utf8'), python = read(`${REPO}software/yamper/face.py`, 'utf8'), config = read(`${REPO}software/yamper/config.py`, 'utf8');
// Trace the actual site meshes from the front. Each screen must be visible through
// the case, just in front of its own glass, including at the four corner pixels.
const shell = new Mesh(partGeometry('body'), new MeshBasicMaterial({ side: DoubleSide }));
for (const [i, side] of ['left', 'right'].entries()) {
  const screen = screenMesh(i), glass = new Mesh(partGeometry('OLED_' + side));
  screen.updateMatrixWorld();
  const { width, height } = screen.geometry.parameters;
  ok(`V1 ${side} screen dimensions and centre`, width === 29.42 && height === 14.7 && screen.position.x === (i ? 20 : -20) && screen.position.z === 62);
  for (const x of [-63.5, 63.5]) for (const z of [-31.5, 31.5]) {
    const origin = new Vector3(screen.position.x + width * x / 128, -1, screen.position.z + height * z / 64);
    const ray = new Raycaster(origin, new Vector3(0, 1, 0));
    const [pixel, panel] = ray.intersectObjects([shell, screen, glass]);
    ok(`V1 ${side} corner ${x},${z} clears the shell`, pixel?.object === screen && panel?.object === glass && panel.distance - pixel.distance < .1);
  }
}

const tones = [...css.matchAll(/(?:\[data-tone=(\w+)\]|:root)\{[^}]*?--stage:(#\w+);--stage-ink:(#\w+)/g)].map(m => [m[1] || 'normal', m[2], m[3]]);
ok('all backgrounds are found, light and dark', tones.length === 18, tones.length);

// Every colour that can be picked, and a grid of everything in between.
const steps = ['00', '40', '80', 'c0', 'ff'], grid = steps.flatMap(r => steps.flatMap(g => steps.map(b => `#${r}${g}${b}`))), named = [...app.match(/const COLOURS = \{(.*?)\};/)[1].matchAll(/#\w{6}/g)].map(m => m[0]);
let near = [], unread = [], dialNear = 0, count = 0;
for (const [tone, wanted, ink] of tones) for (const body of tone === 'off' ? ['#98999b'] : [...named, ...grid]) for (const dial of named) {
  const { colour, ink: text } = stage(wanted, ink, body, dial); count++; if (distance(colour, body) < .15) near.push([tone, body, colour]); if (contrast(colour, text) < 4.5) unread.push([tone, body, colour, text]); if (distance(colour, dial) < .05) dialNear++;
}
ok(`the case is visible on every background (${count} combinations)`, !near.length, near.slice(0, 3).join(' | ')); ok('the words are readable on every background', !unread.length, unread.slice(0, 3).join(' | ')); ok('the dial is visible too', dialNear < count / 100, `${dialNear} close`);
ok('the approved colours do not move', tones.every(([, wanted, ink]) => { const s = stage(wanted, ink, '#ec5a22', '#f6ead2'); return s.colour === wanted && s.ink === ink; }));

// The icon in the tab.
const svg = read(`${SITE}web/icon.svg`, 'utf8'), lines = body => icon(svg, body).match(/stroke="(#\w{6})"/)[1];
ok('the icon follows the case, and orange keeps the approved one', icon(svg, '#ec5a22') === svg && [...named, ...grid].every(c => icon(svg, c).includes(`fill="${c}"`)));
const lost = [...named, ...grid].filter(c => distance(lines(c), c) < .15); ok('its mouth is visible on every case', !lost.length, lost.slice(0, 3).join(' '));

// The theme of the whole site, for every case, in light and dark.
const [lightCss, darkCss] = [...css.matchAll(/:root\{([^}]*--accent:[^}]*)\}/g)].map(m => Object.fromEntries([...m[1].matchAll(/(--[\w-]+):(#\w+)/g)].map(x => [x[1], x[2].length === 4 ? '#' + [...x[2].slice(1)].map(c => c + c).join('') : x[2].slice(0, 7)]))), faint = []; let themes = 0;
for (const [mode, base, isDark] of [['light', lightCss, false], ['dark', { ...lightCss, ...darkCss }, true]]) {
  ok(`${mode}: orange keeps the approved look`, THEMED.every(v => theme('#ec5a22', base, isDark)[v] === base[v]));
  for (const body of [...named, ...grid].filter(c => c !== '#ec5a22')) {
    const t = theme(body, base, isDark), need = (what, a, b, least) => { if (!(a && b && contrast(a, b) >= least)) faint.push([mode, body, what, a, b]); }; themes++;
    for (const on of ['--bg', '--card', '--raise']) { need(`text on ${on}`, base['--ink'], t[on], 7); need(`quiet text on ${on}`, base['--soft'], t[on], 4.5); }
    need('text on a button', t['--on'], t['--accent'], 4.5); need('button on the page', t['--accent'], t['--bg'], 3); need('coloured text', t['--accent-text'], t['--card'], 4.5);
    const s = stage(t['--stage'], t['--stage-ink'], body, '#f6ead2'); need('words by the picture', s.ink, s.colour, 4.5); if (distance(s.colour, body) < .15) faint.push([mode, body, 'the case disappears', s.colour]);
  }
}
ok(`the whole site is readable in the colour of every case (${themes} themes)`, !faint.length, `${faint.length}: ${faint.slice(0, 5).join(' | ')}`);

const keys = (text, name) => { const from = text.indexOf(name), open = text.indexOf('{', from); let depth = 0, end = open; do { depth += { '{': 1, '}': -1 }[text[end]] || 0; end++; } while (depth); return text.slice(open + 1, end - 1); };
const names = (text, name) => [...keys(text, name).matchAll(/^ {2}(?:(\w+)[:(])|, (\w+): look\(/gm)].map(m => m[1] || m[2]).sort().join(), py = name => [...keys(python, name).matchAll(/^ {4}"(\w+)":/gm)].map(m => m[1]).sort().join();
ok('the page knows every feeling of the robot', names(face, 'const MOODS =') === py('EMOTIONS:'), names(face, 'const MOODS ='));
ok('the page knows every state of the eyes', names(face, 'const STATES =') === py('STATES:'), py('STATES:'));
const screens = python.match(/SCREENS = frozenset\(\s+"""([^"]+)"""/)[1].split(/\s+/).filter(Boolean).concat('off').sort().join(); ok('the page knows every screen', names(face, 'const SCREENS =') === screens, screens);
const brains = [...keys(config, 'BRAINS =').matchAll(/"(\w+)": "([^"]+)"/g)], shown = keys(app, 'const BRAINS ='); ok('the brains have the same names', brains.every(([, k, model]) => shown.includes(`${k}: [`) && (k === 'free' || shown.toLowerCase().includes(model.split('/')[1].replaceAll('-', ' ')))), brains.map(b => b[2]).join());
const server = read(`${SITE}src/apps.ts`, 'utf8'), tools = t => [...new Set([...t.matchAll(/^ {2,4}"?(\w+_(?:read|add|find))"?: /gm)].map(m => m[1]))].sort().join(); ok('robot and server have the same tools', tools(server) === tools(read(`${REPO}software/yamper/apps.py`, 'utf8')), tools(server));
const logos = [...keys(app, 'const APPS =').matchAll(/(\w+): \['/g)].map(m => m[1]), bare = logos.filter(id => { try { return /<script|<foreignObject|\son\w+=|href=["'](?!#)/i.test(read(`${SITE}web/apps/${id}.svg`, 'utf8')); } catch { return true; } });
ok('every app has its own logo, in a safe file', logos.length === 9 && !bare.length, `${logos.length}: ${bare.join()}`);
const kinds = t => [...t.matchAll(/(\w+)/g)].map(m => m[1]).join(), faces = kinds([...app.match(/const FACES = \{(.*?)\};/)[1].matchAll(/(\w+):/g)].map(m => m[1]).join()); ok('page and server know the same faces', faces === kinds(read(`${SITE}src/lobby.ts`, 'utf8').match(/FACES = \[(.*?)\]/)[1]) && faces.split(',').every(f => names(face, 'const MOODS =').split(',').includes(f)), faces);
const link = read(`${REPO}software/yamper/link.py`, 'utf8'), shared = [...link.match(/SHARED = \(([\s\S]*?)\n\)/)[1].matchAll(/"(\w+)"/g)].map(m => m[1]).sort().join(), settings = [...keys(read(`${SITE}src/protocol.ts`, 'utf8'), 'SETTINGS: Record<string, Check> =').matchAll(/^ {2}(\w+):/gm)].map(m => m[1]).sort().join(); ok('robot and server share the same settings', shared === settings, shared);
ok('nothing pretends: no preview, no fake people or timers', !/Preview|K7M4|Bliksem|sam@example|Maaren/i.test(app + read(`${SITE}web/index.html`, 'utf8')));

// What a robot seals, the server cannot check. A robot that someone took over must not write HTML into the page.
const b64 = b => Buffer.from(b).toString('base64'), utf = s => new TextEncoder().encode(s), lock = async (key, purpose, data) => { const iv = crypto.getRandomValues(new Uint8Array(12)); return b64(Buffer.concat([iv, Buffer.from(await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: utf(purpose) }, key, data))])); };
const seal = new Seal(), curve = { name: 'ECDH', namedCurve: 'P-256' }, robot = await crypto.subtle.generateKey(curve, true, ['deriveBits']), raw = crypto.getRandomValues(new Uint8Array(32));
const shareKey = await crypto.subtle.deriveBits({ name: 'ECDH', public: await crypto.subtle.importKey('raw', Buffer.from(await seal.invitation(), 'base64'), curve, false, []) }, robot.privateKey, 256);
const wrap = await crypto.subtle.deriveKey({ name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array(), info: utf('yamper key') }, await crypto.subtle.importKey('raw', shareKey, 'HKDF', false, ['deriveKey']), { name: 'AES-GCM', length: 256 }, false, ['encrypt']);
await seal.accept('y', { k: b64(await crypto.subtle.exportKey('raw', robot.publicKey)), w: await lock(wrap, 'yamper key', raw) });
const key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt']), sent = async v => JSON.stringify(await seal.open('y', await lock(key, 'yamper', utf(JSON.stringify(v)))));
const real = { battery: 82, battery_mv: 3860, together: [1767000000, 0], reports: [[3, 'E-bikes', 1767000000]], timers: [[1, 'timer', 1767000000.5, true]], say: '<b>', lines: [1], c1: ['you', 'Hi', 1] }, X = '"><a href=//x>';
ok('the page takes everything a real robot seals', await sent(real) === JSON.stringify(real) && await sent({ battery: null }) === '{"battery":null}', await sent(real));
const evil = [{ battery: X }, { battery: [X] }, { battery_mv: X }, { together: [1, X] }, { together: [X, 1] }, { together: X }, { reports: X }, { timers: { 0: X } }], left = []; for (const e of evil) if (await sent(e) !== '{}') left.push(JSON.stringify(e));
ok('and no HTML where a number belongs', !left.length && await sent({ reports: [[X, 'a', 1], [1, 'a', X], [2, 'a', 1]], timers: [[X, 'timer', 1, 1], [1, 'timer', X, 1], null] }) === '{"reports":[[2,"a",1]],"timers":[]}', left.join());
const around = Object.assign({}, await seal.open('y', await lock(key, 'yamper', utf(`{"__proto__":{"reports":[[${JSON.stringify(X)},"a",1]],"battery":${JSON.stringify(X)}},"say":"hi"}`))));
ok('also not as a prototype, which the page would read as if it were its own', around.say === 'hi' && around.reports === undefined && around.battery === undefined, JSON.stringify(around.reports));
process.exit(bad ? 1 : 0);
