// The printed parts of Yamper, in millimetres, straight from the CAD files (hardware/cad/source/web.py).
import * as T from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { toCreasedNormals } from 'three/addons/utils/BufferGeometryUtils.js';
import assembly from './parts.json' with { type: 'json' };
const { parts: PARTS, screens } = assembly;
const bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0)).buffer;
export function partGeometry(name) {
  const part = PARTS[name], g = new T.BufferGeometry();
  g.setAttribute('position', new T.BufferAttribute(Float32Array.from(new Int16Array(bytes(part.v)), v => v / 200), 3));
  g.setIndex(new T.BufferAttribute(new Uint16Array(bytes(part.f)), 1));
  return g;
}
export function screenMesh(i, material) {
  const mesh = new T.Mesh(new T.PlaneGeometry(...screens.size), material);
  mesh.rotation.x = Math.PI / 2;
  mesh.position.set(...screens.centres[i]);
  return mesh;
}
const DIAL = [24, 36], BUTTON = [0, 36], TOP = 91.6, POWER = [21.95, 53.3, 20.4]; // from hardware/cad/source/case.py
const SIZE = [94, 53, 90], ROUND = 14, WALL = 2.6; // also from case.py
// The inside of a real case is dark. Light does not get lost by itself here, so this makes a wall
// darker the deeper it lies, and what faces the inside nearly black.
function shade(g, stem) {
  const p = g.attributes.position, c = new Float32Array(p.count * 3), a = new T.Vector3(), n = new T.Vector3(), out = new T.Vector3(), v = [new T.Vector3(), new T.Vector3(), new T.Vector3()];
  const deep = ({ x, y, z }, o) => {
    if (stem) { o.set(0, 0, 0); return SIZE[2] - z; } // only the top of the button sticks out
    const h = SIZE[2] / 2, qx = Math.abs(x) - SIZE[0] / 2 + ROUND, qz = Math.abs(z - h) - h + ROUND, mx = Math.max(qx, 0), mz = Math.max(qz, 0), side = ROUND - Math.hypot(mx, mz) - Math.min(Math.max(qx, qz), 0), face = Math.min(y, SIZE[1] - y);
    if (face < side) o.set(0, y < SIZE[1] / 2 ? -1 : 1, 0); else o.set(qx > qz || mx ? Math.sign(x) * (mx || 1) : 0, 0, qz >= qx || mz ? Math.sign(z - h) * (mz || 1) : 0).normalize();
    return Math.min(face, side);
  };
  for (let i = 0; i < p.count; i += 3) {
    v.forEach((q, k) => q.fromBufferAttribute(p, i + k)); n.subVectors(v[1], v[0]).cross(a.subVectors(v[2], v[0])).normalize();
    const d = v.map(q => deep(q, out)), facing = n.dot(out);
    d.forEach((at, k) => c.fill(Math.min(...d) > WALL - .2 && facing < .3 ? .03 : facing > .3 ? 1 - .95 * Math.min(Math.max(at - 4, 0) / 8, 1) : 1 - .85 * Math.min(Math.max(at - .4, 0) / (WALL - .4), 1), (i + k) * 3, (i + k) * 3 + 3));
  }
  g.setAttribute('color', new T.BufferAttribute(c, 3)); return g;
}
export class Model {
  constructor(host, face, colours) {
    this.host = host; this.face = face; this.still = matchMedia('(prefers-reduced-motion: reduce)');
    const r = this.r = new T.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' });
    r.setPixelRatio(Math.min(devicePixelRatio, 2)); r.toneMapping = T.NeutralToneMapping; r.toneMappingExposure = 1.05;
    r.shadowMap.enabled = true; r.shadowMap.type = T.VSMShadowMap; host.append(r.domElement);
    const s = this.scene = new T.Scene(), pm = new T.PMREMGenerator(r); s.environment = pm.fromScene(new RoomEnvironment(), .04).texture; s.environmentIntensity = .55;
    this.cam = new T.PerspectiveCamera(22, 1, 10, 2000);
    const sun = new T.DirectionalLight('#fff6ea', 2.3); sun.position.set(-70, 300, 120); sun.castShadow = true; sun.shadow.mapSize.set(1024, 1024); sun.shadow.radius = 14; sun.shadow.blurSamples = 20; sun.shadow.bias = -.0004; sun.shadow.normalBias = .5;
    Object.assign(sun.shadow.camera, { left: -130, right: 130, top: 130, bottom: -130, near: 50, far: 700 });
    const rim = new T.DirectionalLight('#cdeeff', 1.1); rim.position.set(160, 90, -120); s.add(sun, rim);
    const floor = new T.Mesh(new T.PlaneGeometry(900, 900), new T.ShadowMaterial({ opacity: .16 })); floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; s.add(floor);
    // A wall inside that you see exactly from its edge gets a depth so wrong that it shines through the front. The offset pushes it back.
    const M = (color, o = {}) => new T.MeshPhysicalMaterial({ color, roughness: .52, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1, ...o });
    this.plastic = M(colours.body, { clearcoat: .12, clearcoatRoughness: .5, vertexColors: true });
    const glass = M('#050507', { roughness: .16 }), dark = M('#0b0a0a', { roughness: .9 });
    const mats = { body: this.plastic, back: this.plastic, button: M('#d5d9de', { metalness: .55, roughness: .34, vertexColors: true }), knob: this.cap = M(colours.dial, { roughness: .6 }), OLED_left: glass, OLED_right: glass, speaker: dark, microphone: dark, Pi: M('#0f3d26'), PiSugar: M('#1a2026'), battery: M('#3c4146'), GPIO_wires: dark, amplifier: M('#1b2340'), encoder: M('#4a4f55', { metalness: .5 }) };
    this.bot = new T.Group(); const cad = new T.Group(); cad.rotation.x = -Math.PI / 2; cad.position.z = 25; this.bot.add(cad); s.add(this.bot); this.parts = {};
    for (const n of Object.keys(PARTS)) {
      const g = partGeometry(n);
      const m = this.parts[n] = new T.Mesh(toCreasedNormals(g, .5), mats[n]); if (mats[n] === this.plastic || n === 'button') shade(m.geometry, n === 'button');
      if (n === 'knob') { m.geometry.translate(-DIAL[0], -DIAL[1], 0); m.position.set(...DIAL, 0); } cad.add(m);
    }
    this.screens = face.canvases.map((c, i) => {
      const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.magFilter = T.NearestFilter; t.generateMipmaps = true; t.minFilter = T.LinearMipmapLinearFilter; t.anisotropy = 4;
      cad.add(screenMesh(i, new T.MeshBasicMaterial({ map: t, toneMapped: false })));
      return t;
    });
    this.glow = new T.Mesh(new T.RingGeometry(5.6, 6.7, 48), new T.MeshBasicMaterial({ color: '#7fe3ff', transparent: true, opacity: 0, toneMapped: false })); this.glow.position.set(...BUTTON, TOP); cad.add(this.glow);
    this.mark = new T.Mesh(new T.RingGeometry(7.4, 9, 48), new T.MeshBasicMaterial({ color: '#ffffff', transparent: true, opacity: 0, toneMapped: false, side: T.DoubleSide })); this.mark.rotation.x = -Math.PI / 2; this.mark.position.set(...POWER); cad.add(this.mark);
    this.now = { yaw: -.35, pitch: .12, zoom: 1.25, lift: 0, knob: 0, press: 0, push: 0, mark: 0, glow: 0, tint: 0, roll: 0, pad: 0 }; this.want = { yaw: 0, pitch: .12, zoom: 1, lift: 0, knob: 0, press: 0, push: 0, mark: 0, glow: 0, tint: 0, roll: 0, pad: 0 };
    this.drag = 0; this.tilt = { x: 0, y: 0 }; this.hop = -9; this.body = this.plastic.color.clone(); this.dial = this.cap.color.clone(); this.grey = new T.Color('#98999b');
    new ResizeObserver(() => this.size()).observe(host); this.size(); this.grab(); this.t0 = performance.now(); this.tick = this.tick.bind(this); requestAnimationFrame(this.tick);
  }
  size() { const { clientWidth: w, clientHeight: h } = this.host; if (!w || !h) return; this.r.setSize(w, h, false); this.cam.aspect = w / h; this.pad(); this.dirty = 9; this.draw(); }
  grab() {
    const e = this.r.domElement; let x = null, moved = 0;
    e.addEventListener('pointerdown', v => { x = v.clientX; moved = 0; e.setPointerCapture(v.pointerId); });
    e.addEventListener('pointermove', v => { if (x === null) return; moved += Math.abs(v.clientX - x); this.drag += (v.clientX - x) * .009; x = v.clientX; this.held = true; });
    const up = () => { if (x !== null && moved < 5) this.onpoke?.(); x = null; this.held = false; }; e.addEventListener('pointerup', up); e.addEventListener('pointercancel', up);
  }
  pad() { this.want.pad = parseFloat(getComputedStyle(this.host).getPropertyValue('--pad')) || 0; if (!this.t) this.now.pad = this.want.pad; }
  paint({ body, dial }) { this.body.set(body); this.dial.set(dial); this.dirty = 9; }
  jump() { if (!this.still.matches) this.hop = performance.now() / 1000; }
  tick(ms) {
    requestAnimationFrame(this.tick); if (document.hidden) return;
    const t = ms / 1000, dt = Math.min(t - (this.t || t), .1); this.t = t; let move = 0;
    if (!this.held) this.drag *= Math.exp(-3 * dt);
    for (const k in this.want) { const d = this.want[k] - this.now[k], s = this.still.matches ? 1 : 1 - Math.exp(-(k === 'press' ? 22 : k === 'knob' ? 16 : 5) * dt); this.now[k] += d * s; move = Math.max(move, Math.abs(d)); }
    if (t - (this.eyesAt || 0) > .045) { this.eyesAt = t; if (this.face.frame((ms - this.t0) / 1000)) { this.screens.forEach(x => x.needsUpdate = true); this.dirty = Math.max(this.dirty, 1); } }
    if (move > .0008 || this.held || Math.abs(this.drag) > .002 || t - this.hop < .7 || this.sway || !this.still.matches && this.want.push + this.want.mark) this.dirty = Math.max(this.dirty, 1);
    if (this.dirty > 0) { this.dirty--; this.draw(t); }
  }
  draw(t = 0) {
    const n = this.now, b = this.bot, calm = this.still.matches, j = t - this.hop, up = j >= 0 && j < .6 ? Math.abs(Math.sin(j / .6 * TAU2)) * 9 * (1 - j / .6) : 0;
    b.rotation.set(calm ? 0 : this.tilt.y * .05, n.yaw + this.drag + (calm ? 0 : this.tilt.x * .12), n.roll + (this.sway && !calm ? Math.sin(t * this.sway) * .018 : 0)); b.position.y = up;
    this.parts.knob.rotation.z = -n.knob; this.parts.knob.position.z = -n.press - n.push * (calm ? 0 : Math.max(Math.sin(t * 5), 0) * 2.6); const beat = calm ? 0 : Math.sin(t * 4); this.mark.material.opacity = n.mark * (.8 + .2 * beat); this.mark.scale.setScalar(1 + .1 * beat); this.glow.material.opacity = n.glow * (.75 + .25 * Math.sin(t * 5)); this.plastic.color.lerpColors(this.body, this.grey, n.tint); this.cap.color.lerpColors(this.dial, this.grey, n.tint * .6);
    const w = this.host.clientWidth, h = this.host.clientHeight, pad = n.pad, tall = Math.max(h - pad, 80), fit = Math.max(1, 1.02 / (w / tall)) * h / tall, d = 372 * n.zoom * fit; this.cam.position.set(0, 50 + n.lift + Math.sin(n.pitch) * d, Math.cos(n.pitch) * d); this.cam.lookAt(0, 47 + n.lift, 0); this.cam.setViewOffset(w, h, 0, pad / 2, w, h);
    this.r.render(this.scene, this.cam);
  }
}
const TAU2 = Math.PI * 2;
