// The printed parts of Yamper, in millimetres, straight from the CAD files (hardware/cad/source/web.py).
import * as T from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { toCreasedNormals } from 'three/addons/utils/BufferGeometryUtils.js';
import PARTS from './parts.json';
const bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0)).buffer;
const DIAL = [24, 36], BUTTON = [0, 36], TOP = 91.6, POWER = [21.95, 53.3, 20.4]; // from hardware/cad/source/case.py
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
    const M = (color, o = {}) => new T.MeshPhysicalMaterial({ color, roughness: .52, ...o });
    this.plastic = M(colours.body, { clearcoat: .12, clearcoatRoughness: .5 });
    const glass = M('#050507', { roughness: .16 }), dark = M('#0b0a0a', { roughness: .9 });
    const mats = { body: this.plastic, back: this.plastic, button: M('#d5d9de', { metalness: .55, roughness: .34 }), knob: this.cap = M(colours.dial, { roughness: .6 }), OLED_left: glass, OLED_right: glass, speaker: dark, microphone: dark };
    this.bot = new T.Group(); const cad = new T.Group(); cad.rotation.x = -Math.PI / 2; cad.position.z = 25; this.bot.add(cad); s.add(this.bot); this.parts = {};
    for (const [n, p] of Object.entries(PARTS)) {
      const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(Float32Array.from(new Int16Array(bytes(p.v)), v => v / 200), 3)); g.setIndex(new T.BufferAttribute(new Uint16Array(bytes(p.f)), 1));
      const m = this.parts[n] = new T.Mesh(toCreasedNormals(g, .5), mats[n]); m.castShadow = m.receiveShadow = n !== 'OLED_left' && n !== 'OLED_right';
      if (n === 'knob') { m.geometry.translate(-DIAL[0], -DIAL[1], 0); m.position.set(...DIAL, 0); } cad.add(m);
    }
    this.screens = face.canvases.map((c, i) => {
      const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.magFilter = T.NearestFilter; t.generateMipmaps = true; t.minFilter = T.LinearMipmapLinearFilter; t.anisotropy = 4;
      const m = new T.Mesh(new T.PlaneGeometry(21.74, 10.86), new T.MeshBasicMaterial({ map: t, toneMapped: false })); m.rotation.x = Math.PI / 2; m.position.set(i ? 20 : -20, 2.9, 62); cad.add(m); return t;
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
