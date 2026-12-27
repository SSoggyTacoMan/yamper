// Keeps Yamper visible: every case colour, on every background, in light and dark.
const channel = v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
const back = v => Math.round(255 * Math.min(1, Math.max(0, v <= .0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - .055)));
const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
export const isColour = v => typeof v === 'string' && /^#[0-9a-f]{6}$/i.test(v);

/** Lightness and two colour axes, where distances are about as big as they look. */
export function lab(hex) {
  const [r, g, b] = rgb(hex).map(channel), c = Math.cbrt;
  const l = c(.41222 * r + .53633 * g + .05145 * b), m = c(.2119 * r + .6807 * g + .1074 * b), s = c(.0883 * r + .28172 * g + .62998 * b);
  return [.21045 * l + .79362 * m - .00407 * s, 1.978 * l - 2.42859 * m + .45059 * s, .0259 * l + .78277 * m - .80868 * s];
}
export function hex([L, a, b]) {
  const l = (L + .39634 * a + .2158 * b) ** 3, m = (L - .10556 * a - .06385 * b) ** 3, s = (L - .08948 * a - 1.29149 * b) ** 3;
  return '#' + [4.07674 * l - 3.30771 * m + .23097 * s, -1.26844 * l + 2.60976 * m - .34132 * s, -.0042 * l - .70342 * m + 1.70761 * s].map(v => back(v).toString(16).padStart(2, '0')).join('');
}
export const distance = (one, two) => { const a = lab(one), b = lab(two); return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]); };
const light = h => { const [r, g, b] = rgb(h).map(channel); return .2126 * r + .7152 * g + .0722 * b; };
export const contrast = (one, two) => { const [a, b] = [light(one), light(two)].sort((x, y) => y - x); return (a + .05) / (b + .05); };

export const CASE = .19, DIAL = .06, READ = 4.5;
/** The background closest to the wanted one on which the case, the dial and the words are clear. */
export function stage(wanted, ink, body, dial) {
  const [L, a, b] = lab(wanted), steps = [...Array(81)].map((_, i) => .16 + i * .01).sort((x, y) => Math.abs(x - L) - Math.abs(y - L));
  const good = (colour, far) => distance(colour, body) >= CASE && distance(colour, dial) >= far;
  const pick = [wanted, ...steps.map(l => hex([l, a, b]))], colour = pick.find(c => good(c, DIAL)) || pick.find(c => good(c, 0)) || wanted;
  return { colour, ink: [ink, '#0b1a1f', '#ffffff'].find(i => contrast(i, colour) >= READ) || (contrast('#ffffff', colour) > contrast('#000000', colour) ? '#ffffff' : '#000000') };
}

/** The icon in the tab, in the colour of the case. The lines of the mouth are a darker shade, or a lighter one on a dark case. */
export function icon(svg, body, approved = '#ec5a22') {
  if (body === approved) return svg;
  const [L, a, b] = lab(body), line = hex([L > .45 ? L * .55 : L + .25, a * .6, b * .6]);
  return svg.replace(approved, body).replace('#7a2a0d', line);
}

/** The names in style.css that follow the case. */
export const THEMED = ['--bg', '--card', '--raise', '--track', '--stage', '--stage-ink', '--accent', '--accent-text', '--on'];
const over = (top, under, part) => { const a = rgb(top), b = rgb(under); return '#' + a.map((v, i) => Math.round(v * part + b[i] * (1 - part)).toString(16).padStart(2, '0')).join(''); };
/**
 * The colours of the whole site for one case. `base` is the approved look, which belongs to the
 * orange case and does not change. Every other case keeps its lightness, so everything stays
 * as readable as it was, and gets the hue of the case.
 */
export function theme(body, base, dark, approved = '#ec5a22') {
  if (body === approved) return base;
  const [L, a, b] = lab(body), C = Math.hypot(a, b), grey = C < .03;
  const tint = (from, most) => { const c = grey ? 0 : Math.min(most, C) / C; return hex([lab(from)[0], a * c, b * c]); };
  const t = { ...base, '--card': tint(base['--card'], .013), '--track': tint(base['--track'], .035), '--stage': tint(base['--stage'], .075), '--stage-ink': tint(base['--stage-ink'], .05) };
  if (dark) Object.assign(t, { '--bg': tint(base['--bg'], .014), '--raise': tint(base['--raise'], .024) });
  // A yellow case disappears on light yellow. Then the opposite colour, as the orange one has.
  const opposite = grey ? t['--stage'] : hex([lab(base['--stage'])[0], -a * .06 / C, -b * .06 / C]);
  if (distance(t['--stage'], body) < CASE && distance(opposite, body) >= CASE) t['--stage'] = opposite;
  // Without a hue, buttons are nearly black or nearly white: in between they would look switched off.
  const from = grey ? dark ? .88 : .34 : L, steps = [...Array(86)].map((_, i) => .12 + i * .01).sort((x, y) => Math.abs(x - from) - Math.abs(y - from)), all = [...grey ? [] : [body], ...steps.map(l => hex([l, a, b]))];
  const clear = (c, least, on) => on.every(u => contrast(c, u) >= least), under = [t['--bg'], t['--card'], over(dark ? '#ffffff' : '#10252c', t['--card'], dark ? .08 : .06)];
  t['--accent'] = all.find(c => clear(c, 3, [t['--bg'], t['--card']])); t['--accent-text'] = all.find(c => clear(c, READ, under));
  t['--on'] = ['#ffffff', hex([.2, a * .2, b * .2]), '#000000'].find(c => contrast(c, t['--accent']) >= READ);
  return t;
}
