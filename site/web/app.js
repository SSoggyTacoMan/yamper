import { contrast, icon, isColour, stage as background, theme, THEMED } from './colour.js';
import { Face } from './face.js';
import ICON from './icon.svg';
import { GO, I, X } from './icons.js';
import { ask, Home, Problem } from './net.js';

const APPS = {
  googlecalendar: ['Google Calendar', '“What’s on today?”', 'See your calendar and add events'], todoist: ['Todoist', '“Put milk on my list”', 'See your lists and add to-dos'], gmail: ['Gmail', '“Any important mail?”', 'Read your mail'], notion: ['Notion', '“Find my packing list”', 'Search and read your pages'], slack: ['Slack', '“Did anyone need me?”', 'Read your messages'],
  googledrive: ['Google Drive', '“What does the contract say?”', 'Find and read your documents'], github: ['GitHub', '“What waits for my review?”', 'Read issues and pull requests'], linear: ['Linear', '“What’s on my plate?”', 'Read your issues'], spotify: ['Spotify', '“Play something calm”', 'See and control your music'],
};
// V2 app access is read-only; the bridge decides which apps are allowed.
const READS = { googlecalendar: 'See your calendar', todoist: 'See your lists', gmail: 'Read your mail', notion: 'Search and read your pages', slack: 'Read your messages', googledrive: 'Find and read your documents', github: 'Read issues and pull requests', linear: 'Read your issues', spotify: 'See what’s playing' };
// The same names, in the same order, as BRAINS in software/yamper/config.py.
const BRAINS = { everyday: ['Everyday', 'Quick, and good at nearly everything', 'about $1 a month', 'Claude Haiku 5.5'], smart: ['Extra smart', 'Better at hard questions, a little slower', 'about $10 a month', 'Claude Sonnet 5.6'], free: ['Free', 'Costs nothing, but has a daily limit', '$0', 'a free model'] };
const PLAN = ['ChatGPT', 'The plan you already have', 'nothing extra', 'Plus or Pro'], USAGE = 'https://chatgpt.com/settings/usage';
const VOICES = { jessica: 'Jessica', laura: 'Laura', charlie: 'Charlie', george: 'George', af_heart: 'Heart (cheaper)' }, WAKES = { 'hey yamper': 'Hey Yamper', 'hey jarvis': 'Hey Jarvis', off: 'Off' }, NAPS = { 60: '1 minute', 300: '5 minutes', 1800: '30 minutes', 0: 'Never' }, LIMITS = [2, 5, 10, 20, 50];
const COLOURS = { '#ec5a22': 'Orange', '#d5281e': 'Red', '#f5c518': 'Yellow', '#2f9e44': 'Green', '#1f6fd1': 'Blue', '#7a4cc2': 'Purple', '#f08bb0': 'Pink', '#f6ead2': 'Cream', '#ffffff': 'White', '#8d9499': 'Grey', '#1d1f21': 'Black' };
const TABS = [['home', 'Home', 'home'], ['chat', 'Chat', 'chat'], ['connect', 'Connect', 'plug'], ['character', 'Character', 'smile'], ['settings', 'Settings', 'gear']];
const DEFAULTS = { robot_name: 'Yamper', volume: 50, muted: false, brightness: 80, tts_voice: '', playful: true, moods: true, learn_from_chat: true, wake_word: 'off', idle_sleep_seconds: 300, brain: 'free', gpt_model: '', thinking: 'auto', gpt: false, models: [], plan_full: false, monthly_limit: 5, case_color: '#ec5a22', dial_color: '#f6ead2', timers: [], used: 0, used_today: 0, update_news: [], plan_used: null, bars: 0, wifi: '', version: '', speech_rate: 1, sounds: true, talk_mode: 'auto', talk_length: 'normal', follow_up_seconds: 8, led_effects: true, idle_dim_seconds: 60, idle_shutdown_minutes: 0, web: true, when_docked: 'clock', timezone: '' };
const VIEWS = { home: { yaw: -.16, pitch: .17, zoom: 1, lift: 0 }, chat: { yaw: .14, pitch: .06, zoom: .94, lift: 1 }, connect: { yaw: -.42, pitch: .12, zoom: 1.02, lift: 0 }, character: { yaw: .1, pitch: .05, zoom: .9, lift: 3 }, settings: { yaw: .5, pitch: .3, zoom: 1.02, lift: 2 }, first: { yaw: 0, pitch: .06, zoom: .86, lift: 4 }, colours: { yaw: -.32, pitch: .3, zoom: .94, lift: 5 }, awake: { yaw: Math.PI - .38, pitch: .16, zoom: .9, lift: 2 } }, DIALVIEW = { yaw: -.3, pitch: .42, zoom: .92, lift: 14 }, TURN = Math.PI * 2;

const $ = (s, r = document) => r.querySelector(s), main = $('#main'), dlg = $('#dlg');
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const calmly = () => matchMedia('(prefers-reduced-motion:reduce)').matches;
const face = new Face(); let model, home, me, houses, family, blocked = [];
// Only what belongs to this screen. Everything about Yamper is in `home`.
// One setting, one dialog: title, explanation and choices.
const CHOICES = {
  thinking: ['How long may it think?', 'A hard question takes a little longer, and uses more of your plan or monthly limit.', [['auto', 'Automatic', 'Quick, and longer when a question is hard'], ['quick', 'Always quick', 'The fastest answers'], ['deep', 'Always thorough', 'Slower, and better at hard things']]],
  talk_length: ['How long are the answers?', '', [['short', 'Short', 'One or two sentences'], ['normal', 'Normal', 'What fits the question'], ['long', 'Long', 'When there is something to explain']]],
  speech_rate: ['How fast does it talk?', '', [[.85, 'Calm'], [1, 'Normal'], [1.15, 'Quick'], [1.3, 'Fast']]],
  talk_mode: ['The talk button', '', [['auto', 'Hold or tap', 'Hold it while you talk, or tap once and just talk'], ['hold', 'Only while you hold it'], ['toggle', 'Only tapping', 'Tap, talk, and it hears when you’re done']]],
  follow_up_seconds: ['Keep listening after an answer?', 'So you can go on without the button. The light on top is on while it listens.', [[0, 'No'], [5, '5 seconds'], [8, '8 seconds'], [15, '15 seconds']]],
  when_docked: ['While it’s charging', 'At night it sleeps, whatever you pick.', [['clock', 'Show the time', 'And look around now and then'], ['eyes', 'Stay awake', 'With its eyes open'], ['sleep', 'Sleep as usual']]],
  idle_dim_seconds: ['Dim the eyes after', '', [[30, '30 seconds'], [60, '1 minute'], [300, '5 minutes'], [0, 'Never']]],
  idle_shutdown_minutes: ['Turn off by itself after', 'Only on its battery, and it warns first. You need its power button to turn it on again.', [[60, '1 hour'], [180, '3 hours'], [720, '12 hours'], [0, 'Never']]],
};
const FACES = { love: 'Hearts', excited: 'Stars', dizzy: 'Swirls', cool: 'Sunglasses' }; // the same as in src/lobby.ts
const MORE = ['people', 'household']; // pages behind Settings, which ask the server first
const ORDER = ['awake', 'wifi', 'code', 'colours', 'name', 'brain', 'apps'], ALONE = ['email', 'mail', 'invited', 'hello', 'awake', 'wifi', 'code'];
const S = { page: 'home', step: '', email: '', local: '', eyes: '', aloud: true, asked: '', question: 0, id: null, first: false, found: 'none', typing: false, held: {}, react: null, seen: {} };
try { S.id = localStorage.getItem('yamper'); } catch { /* a private window */ }

// What Yamper says about itself, and what is still waiting for it
const Y = () => home?.yampers.get(S.id), away = () => !Y()?.online;
const v2 = () => Y()?.s.version === 'esp32-v2', boardControls = () => Y()?.s.idle_dim_seconds != null, charge = () => v2() ? Y()?.secret.battery : real('battery');
const memoryAvailable = () => !away() && (!v2() || Y().secret.share_memory === true);
const chatAvailable = () => !v2() || Array.isArray(Y().secret.lines);
const alerts = () => v2() ? Y().secret.timers : real('timers');
const real = k => Y()?.s[k] ?? DEFAULTS[k], waits = k => !!Y()?.w && k in Y().w, V = k => k in S.held ? S.held[k] : waits(k) ? Y().w[k][1] : real(k);
const name = () => esc(V('robot_name')), voice = () => V('tts_voice') in VOICES ? V('tts_voice') : 'jessica';
const W = k => waits(k) ? `<i class="wait ${away() ? 'later' : ''}" role="img" aria-label="${away() ? 'Waits until Yamper is back' : 'Waiting for Yamper'}"></i>` : '';
const save = (k, v) => { delete S.held[k]; if (!home.set(S.id, { [k]: v })) return toast('No connection. Try again in a moment.'); if (away()) toast(`${name()} gets this when it’s back`); };
// An older Yamper does not say which brains it has; then the only one was OpenRouter.
const router = () => Y()?.s.router ?? real('ai'), brains = () => [...(real('gpt') ? [['chatgpt', PLAN]] : []), ...(router() ? Object.entries(BRAINS) : [])], thinks = () => V('brain') === 'chatgpt';
const oops = e => toast(esc(e instanceof Problem ? e.message : 'That did not work. Try again.'));

function ago(t) {
  const m = Math.round((Date.now() - t) / 60e3), h = Math.round(m / 60), d = Math.round(h / 24), n = (v, w) => `${v} ${w}${v === 1 ? '' : 's'} ago`;
  return m < 1 ? 'just now' : m < 60 ? n(m, 'minute') : h < 24 ? n(h, 'hour') : n(d, 'day');
}
/** What Yamper is doing decides its eyes, its light, the colour around it and the words below it. */
function now() {
  if (S.first) return { eyes: { email: ['speaking', 'happy'], mail: ['speaking', 'curious'], invited: ['speaking', 'excited'], hello: ['speaking', 'excited'], awake: ['waking'], wifi: ['wifi_setup'], code: S.found === 'ask' ? ['press_dial'] : S.found === 'pick' ? ['speaking', 'curious'] : ['words', '', { left: S.eyes.slice(0, 2) || '??', right: S.eyes.slice(2) || '??' }] }[S.step] || eyes(), tone: '', title: '' };
  const y = Y(); if (!y) return { eyes: ['off'], tone: '', title: '' };
  const n = name(), e = eyes(), said = y.secret.say, low = !real('plugged') && charge() != null && charge() <= 20;
  if (!home.connected) return { eyes: ['off'], tone: 'off', title: 'Connecting again', text: 'Is your own internet working?' };
  if (y.leaving && v2()) return { eyes: e, tone: 'off', title: 'Waiting for confirmation', text: 'On the board, choose Wipe in the dial menu and hold the dial for 2.5 seconds.' };
  if (y.leaving) return { eyes: e, tone: 'off', title: 'Saying goodbye', text: y.online ? 'It’s wiping itself now' : `It wipes itself as soon as it’s back. Last seen ${ago(y.seen)}.` };
  if (!y.online) return { eyes: ['off'], tone: 'off', title: `Can’t reach ${n}`, text: `Last seen ${ago(y.seen)}`, act: ['help', 'Help me fix it'] };
  if (real('update') === 'installing') return { eyes: e, tone: '', title: 'Learning new tricks', text: 'Keep it plugged in. It restarts by itself.' };
  if (y.live.doing === 'find') return { eyes: e, tone: 'talk', title: 'Over here!', text: 'It’s making noise until you press its button', act: ['hush', 'Stop'], sway: 22 };
  if (e[0] === 'alarm') return { eyes: e, tone: 'alarm', title: y.secret.ring ? `${esc(y.secret.ring)}!` : 'Time’s up!', text: 'The timer went off just now', act: ['hush', 'Stop the alarm'], sway: 30 };
  if (e[0] === 'listening') return { eyes: e, tone: 'listen', title: 'Listening', text: 'The light on top is on while the microphone is open', act: v2() && boardControls() ? ['hush', 'Stop recording'] : undefined };
  if (v2() && e[0] === 'speaking') return { eyes: e, tone: 'talk', title: 'Talking', text: said ? `“${esc(said)}”` : 'Audio stays off the dashboard.', act: boardControls() ? ['hush', 'Stop'] : undefined };
  const busy = { searching: 'On the hunt', reading: 'Reading', writing: 'Writing it down', grooving: 'Good choice' }[e[0]];
  if (busy || e[0] === 'thinking') return { eyes: e, tone: 'think', title: busy || 'Hmm, let me think', text: esc(y.live.doing || 'One moment'), act: ['hush', 'Stop'] };
  if (said) return { eyes: e, tone: 'talk', title: 'Talking', text: `“${esc(said)}”`, act: ['hush', 'Stop'] };
  if (real('asleep')) return { eyes: e, tone: 'night', title: 'Fast asleep', text: 'Alarms still go off', act: ['wake', 'Wake up'] };
  if (low) return { eyes: e, tone: 'low', title: 'Getting hungry', text: `${charge()}% left. Plug it in soon.` };
  const love = e[0] === 'speaking' && e[1] === 'love' ? 'love' : '';
  if (y.s.ai === false) return { eyes: e, tone: love, title: `${n} needs a brain`, text: v2() ? 'It echoes for now. Start the bridge with --live to give it one.' : 'Connect ChatGPT or OpenRouter, and you can chat', act: v2() ? ['brain', 'How?'] : ['brain', 'Connect'] };
  if (real('plan_full') && thinks()) return { eyes: e, tone: love, title: 'That was a lot of talking', text: 'You reached a limit of your ChatGPT plan', act: ['usage', 'Manage usage'] };
  if (e[1] === 'cool' && e[0] === 'speaking') return { eyes: e, tone: '', title: 'Out and about', text: 'It runs on its battery now' };
  if (e[1] === 'dizzy' && e[0] === 'speaking') return { eyes: e, tone: 'think', title: 'Whoa, whoa', text: 'Everything is spinning' };
  return { eyes: e, tone: love, title: 'Ready when you are', text: real('plugged') ? 'Docked, and all ears' : 'Hold the button on top and talk' };
}
/** The state of the eyes, with the words that only this browser can read. */
function eyes() {
  const y = Y(); if (!y?.online) return ['off']; const [state = 'idle', mood = 'neutral', data = {}] = y.live.eyes || [real('asleep') ? 'asleep' : 'idle'];
  return [state, mood, state === 'alarm' ? { ...data, label: y.secret.ring } : data];
}
const dark = matchMedia('(prefers-color-scheme:dark)'); let shade = '';
/** The colours of this Yamper. Before there is one, those of the picture on the login page. */
const colour = k => !(S.first && ALONE.includes(S.step)) && isColour(V(k)) ? V(k) : DEFAULTS[k];
function paint(tone) {
  const root = document.documentElement, body = colour('case_color'), dial = colour('dial_color'), key = [tone, body, dial, dark.matches].join();
  if (key === shade) return; shade = key; const css = getComputedStyle(root), read = () => Object.fromEntries(THEMED.map(v => [v, css.getPropertyValue(v).trim().replace(/^#(.)(.)(.)$/, '#$1$1$2$2$3$3')]));
  root.dataset.tone = ''; for (const v of THEMED) root.style.removeProperty(v); const look = theme(body, read(), dark.matches, DEFAULTS.case_color);
  // What Yamper does has a background of its own; only the quiet one follows the case.
  root.dataset.tone = tone; const at = tone ? read() : look, found = background(at['--stage'], at['--stage-ink'], tone === 'off' ? '#98999b' : body, dial);
  for (const v of THEMED) root.style.setProperty(v, look[v]); root.style.setProperty('--stage', found.colour); root.style.setProperty('--stage-ink', found.ink);
  const tab = $('link[rel=icon]'), drawn = 'data:image/svg+xml,' + encodeURIComponent(icon(ICON, body)); if (tab.href !== drawn) tab.href = drawn;
  document.querySelectorAll('meta[name=theme-color]').forEach(m => { m.content = found.colour; }); model?.paint({ body, dial });
}
function pose(n) {
  face.set(n.eyes[0], n.eyes[1] || 'neutral', n.eyes[2] || {}); face.light = .45 + real('brightness') / 182; if (!model) return;
  const turning = ['level', 'muted'].includes(n.eyes[0]) && 'volume' in (Y()?.s || {}) && !S.dimming, v = (turning && DIALVIEW) || S.react?.view || VIEWS[S.first ? ['colours', 'awake'].includes(S.step) ? S.step : 'first' : S.page] || VIEWS.home, dial = S.first && S.step === 'code' && S.found === 'ask';
  Object.assign(model.want, dial ? { ...DIALVIEW, zoom: 1.06, lift: 6 } : v, { mark: S.first && S.step === 'awake' ? 1 : 0, knob: (real('volume') - 50) / 100 * TURN, press: n.eyes[0] === 'muted' ? .5 : 0, push: dial ? 1 : 0, glow: Y()?.live.light && Y()?.online ? 1 : 0, tint: n.tone === 'off' ? .96 : 0, roll: n.eyes[0] === 'asleep' ? .025 : 0 }); model.sway = n.sway || 0; model.pad(); model.dirty = 9;
}
let said = '', about = '', called = '';
function stage() {
  const n = now(), html = n.title ? `<h1>${n.title}</h1><p>${n.text}</p>${n.act ? `<button class="btn" data-now="${n.act[0]}">${n.act[1]}</button>` : ''}` : '';
  if (html !== said) $('#say').innerHTML = said = html; paint(n.tone); document.body.classList.toggle('first', S.first);
  const who = $('#who'); who.hidden = S.first || !Y();
  // Only when it is really different: Safari loses a click when the button changes under the finger.
  if (name() !== called) who.innerHTML = (called = name()) + I('down'); const b = charge();
  const volts = v2() && Y().secret.battery_mv ? ` · ${(Y().secret.battery_mv / 1000).toFixed(2)} V` : '';
  const battery = b == null && !volts ? '' : `<span aria-label="Battery${b != null ? ` ${b}%` : ''}${volts ? `${b != null ? ', ' : ' '}${volts.slice(3)}` : ''}${real('plugged') ? ', charging' : ''}">${I('bat')}${b != null ? `${b}%` : ''}${volts}</span>`;
  const facts = away() || S.first ? '' : `${battery}${real('wifi') ? `<span role="img" aria-label="Connected to ${esc(real('wifi'))}">${I('wifi')}</span>` : ''}`;
  if (facts !== about) $('#facts').innerHTML = about = facts; $('#stage').classList.toggle('short', !S.first && S.page !== 'home' && !n.act); pose(n);
}
/** Look at something for a moment. The eyes are not in here: those are Yamper's own. */
let reactEnd; function feel(r, ms = 1500) { S.react = r; if (r.jump) model?.jump(); clearTimeout(reactEnd); reactEnd = setTimeout(() => { S.react = null; stage(); }, ms); stage(); }

// Pages
const sw = (k, t, s, ic = '') => `<div class="row">${ic && X(ic)}<div>${t}${s ? `<p>${s}</p>` : ''}</div>${W(k)}<button class="sw" role="switch" aria-checked="${V(k)}" aria-label="${t}" data-sw="${k}"></button></div>`;
const nav = (ic, t, v, d, s, k) => `<button class="row" data-dlg="${d}">${X(ic)}<div>${t}${s ? `<p>${s}</p>` : ''}</div>${k ? W(k) : ''}<span class="val">${v}</span>${GO}</button>`;
const sec = (t, b, f) => `<section>${t ? `<h2>${t}</h2>` : ''}<div class="card">${b}</div>${f ? `<p class="foot">${f}</p>` : ''}</section>`;
const fat = (k, l, min = 0) => { const v = Math.max(V(k), min), mute = k === 'volume' && V('muted'); return `<label class="fat ${v > 80 ? 'hi' : ''} ${mute ? 'none' : ''}" style="--v:${(v - min) / (100 - min) * 100}"><input type="range" min="${min}" max="100" value="${v}" data-r="${k}" aria-label="${l}"><output>${W(k)}${mute ? 'Muted' : v + '%'}</output></label>`; };
const KINDS = { timer: 'Timer', alarm: 'Alarm', reminder: 'Reminder' }, clock = new Intl.DateTimeFormat('en-GB', { hour: 'numeric', minute: '2-digit' });
const left = t => { const s = Math.max(0, Math.ceil(t - Date.now() / 1000)), two = n => String(n).padStart(2, '0'); return s >= 3600 ? `${s / 3600 | 0}:${two(s % 3600 / 60 | 0)}:${two(s % 60)}` : `${s / 60 | 0}:${two(s % 60)}`; };
function when(t) { const d = new Date(t * 1000), day = x => new Date(x).setHours(0, 0, 0, 0), n = Math.round((day(d) - day(Date.now())) / 864e5); return `${n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : d.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })} at ${clock.format(d)}`; }
const timer = ([id, kind, due, down]) => `<div class="row" data-k="t${id}"><div>${esc(Y().secret.labels?.[id] || KINDS[kind] || 'Timer')}<p>${down ? `<span data-end="${due}">${left(due)}</span> left` : when(due)}</p></div><button class="btn q s" data-timer="${id}" ${away() ? 'disabled' : ''}>${down ? 'Stop' : 'Remove'}</button></div>`;
const LOGO = id => `<span class="tile logo"><img src="/apps/${id}.svg" alt="" width="22" height="22"></span>`;
const appRow = id => { const a = APPS[id], c = home.apps.includes(id); return `<div class="row" data-k="${id}">${LOGO(id)}<div>${a[0]}<p>${a[1]}</p></div>${S.first && c ? I('yes') : `<button class="btn s ${c ? 'q' : 'go'}" data-dlg="app:${id}">${c ? 'Manage' : 'Connect'}</button>`}</div>`; };
const say = () => Object.entries(Y().secret).filter(([k]) => /^c\d+$/.test(k) && (Y().secret.lines || []).includes(+k.slice(1))).map(([k, v]) => [+k.slice(1), ...v]).sort((a, b) => a[0] - b[0]);
const choose1 = (ic, k, t, s) => nav(ic, t, CHOICES[k][2].find(c => c[0] === V(k))?.[1] || esc(V(k)), k, s, k);
const savedAloud = () => { try { return localStorage.getItem(`aloud:${S.id}`) === '1'; } catch { return false; } };
const aloud = () => v2() ? (Y().aloud ?? savedAloud()) : S.aloud;
const askbar = () => `<form class="askbar" id="ask"><button type="button" class="mute" data-do="aloud" aria-pressed="${!aloud()}" aria-label="${aloud() ? 'It answers out loud' : 'It answers in silence'}" ${away() ? 'disabled' : ''}>${I(aloud() ? 'snd' : 'mute')}</button><input class="field" placeholder="Ask ${name()} anything" aria-label="Your question" maxlength="600" enterkeyhint="send" autocomplete="off" ${away() ? 'disabled' : ''}><button class="btn send" aria-label="Send" ${away() ? 'disabled' : ''}>${I('send')}</button></form>`;
const IDEAS = () => [home.apps.includes('googlecalendar') ? 'What’s on today?' : 'What can you do for me?', V('web') ? 'What’s in the news?' : 'Tell me something I don’t know', 'Research the best way to learn a language', 'Set a timer for ten minutes'];
const WAYS = () => nav('smile', 'Use your ChatGPT plan', '', 'gpt', 'If you have Plus or Pro. Nothing extra to pay.') + nav('card', 'Connect OpenRouter', '', 'login', 'Pay for what you use, about $1 a month') + nav('spark', 'Start for free', '', 'gratis', 'Slower, and with a daily limit');
const reportRow = ([id, title, at]) => `<button class="row" data-k="r${id}" data-report="${id}">${X('find')}<div class="long">${esc(title)}<p>${ago(at * 1000)}</p></div>${GO}</button>`;
const PAGES = {
  home: () => [away() ? `<p class="soft wide">You can still change things. ${name()} picks them up when it’s back.</p>` : chatAvailable() ? `<section class="wide">${askbar()}</section>` : '',
    `<section><h2>Volume</h2><div class="volume">${fat('volume', 'Volume')}<button class="mute" data-do="mute" aria-pressed="${V('muted')}" aria-label="Mute">${I(V('muted') ? 'mute' : 'snd')}</button></div></section>`,
    `<section><h2>Eye brightness</h2>${fat('brightness', 'Eye brightness', 5)}</section>`,
    !alerts() ? sec('Timers and alarms', '<p class="empty">Ask by voice or hold the dial to set a timer. Alerts stay on the board, even offline.</p>') :
      `<section><div class="top"><h2>Timers and alarms</h2>${away() || (v2() && alerts().length >= 8) ? '' : `<button class="btn s go" data-dlg="timer">Add</button>`}</div><div class="card">${alerts().map(timer).join('') || '<p class="empty">Nothing set. Try “wake me at seven”.</p>'}</div></section>`,
    `<section><h2>Research</h2><div class="card">${away() ? '<p class="empty">It keeps its research itself. You see it when it’s back.</p>' : (Y().secret.reports || []).slice(0, 4).map(reportRow).join('') || '<p class="empty">Say “research” and a subject. The report comes here.</p>'}</div></section>`,
    away() || (v2() && !boardControls()) ? '' : `<div class="bigs wide">${chatAvailable() ? `<button class="big" data-dlg="say">${I('chat')}Say something</button>` : ''}<button class="big" data-do="find">${I('bell')}Where are you?</button><button class="big" data-do="nap">${I(real('asleep') ? 'sun' : 'moon')}${real('asleep') ? 'Wake up' : 'Go to sleep'}</button></div>`,
    Y().secret.together && !away() ? `<p class="foot wide">${since()}</p>` : ''],
  chat() {
    if (!chatAvailable()) return [sec('Voice conversation', `<p class="empty">Talk to ${name()} using the button on the board. Household chat is not connected. Starting over clears the current conversation, not saved memories.</p>${away() ? '' : '<button class="row" data-do="fresh"><div>Start over</div></button>'}`)];
    if (away()) return [`<p class="empty">${name()} is offline. What you talked about is only on Yamper itself.</p>`]; const all = say(), busy = ['thinking', 'searching', 'reading', 'writing', 'grooving'].includes(eyes()[0]), last = all.at(-1);
    return [all.length || S.asked ? `<div class="talk" aria-live="polite">${all.map(([n, who, t]) => `<p data-k="c${n}" class="${who === 'you' ? 'me' : 'it'}">${esc(t)}</p>`).join('')}${S.asked ? `<p data-k="new" class="me wait1">${esc(S.asked)}</p>` : ''}${busy && last?.[1] !== 'yamper' ? `<p data-k="busy" class="it dots" aria-label="Thinking"><i></i><i></i><i></i>${esc(Y().live.doing || '')}</p>` : ''}</div>` : `<div class="hi"><h1>What’s up?</h1><p class="soft">Type here, or talk to it. It’s one conversation.</p><div class="ideas">${IDEAS().map(t => `<button class="btn q" data-idea="${esc(t)}">${esc(t)}</button>`).join('')}</div></div>`,
      `<div class="bottom">${askbar()}<p class="foot">${all.length || v2() ? '<button class="link" data-do="fresh">Start over</button> ' : ''}${v2() ? 'Household members can read recent voice and typed messages. The bridge keeps this chat in memory.' : 'Only the people in your home can read this, and it’s never stored.'}</p></div>`];
  },
  connect() {
    const can = Object.keys(APPS).filter(a => home.offered.includes(a) || home.apps.includes(a)), on = can.filter(a => home.apps.includes(a)), rest = can.filter(a => !on.includes(a)), used = real('used'), most = V('monthly_limit');
    if (v2()) return [sec('Voice bridge', '<p class="empty">Choose the AI provider and research tools on the bridge. App access is read-only and requires permission on the bridge as well as a household connection.</p>'),
      on.length ? sec('Household connections', on.map(appRow).join('')) : '', rest.length ? sec('Connect an app', rest.map(appRow).join('')) : ''];
    return [on.length ? sec('Connected', on.map(appRow).join('')) : '', rest.length ? sec(on.length ? 'Add more' : 'Connect your apps, then just ask', rest.map(appRow).join(''), `Anyone in the room can ask ${name()} about these. It can’t send or delete anything.`) : '',
      sec('AI', real('ai') ? nav('spark', 'Brain', (thinks() ? PLAN : BRAINS[V('brain')])?.[0] || '', 'brain', '', 'brain') + (real('thinking') && V('brain') !== 'free' ? choose1('clock', 'thinking', 'Thinking') : '') + (real('gpt') ? nav('smile', thinks() ? 'Using ChatGPT plan' : 'ChatGPT plan', '', 'plan', real('plan_full') ? 'You reached a limit' : real('plan_used') ? `Used ${often(real('plan_used')[0])} in 24 hours` : '') : nav('smile', 'Use your ChatGPT plan', '', 'gpt', 'If you have Plus or Pro')) + (router() ? `<button class="row" data-dlg="account">${X('card')}<div><div class="month"><span>This month</span><span class="val">${W('monthly_limit')}${money(used)} of ${usd(most)}</span></div><div class="bar"><i style="width:${Math.min(used / most * 100, 100)}%"></i></div></div>${GO}</button>` : nav('card', 'Connect OpenRouter', '', 'login', 'For a nicer voice, and other brains')) : WAYS()),
      real('ai') ? sec('', sw('web', 'Look things up on the web', V('brain') === 'free' ? 'Needs another brain than Free' : thinks() ? 'News, weather, facts and research. Part of your ChatGPT plan.' : 'News, weather, facts and research. About a cent each time.', 'find')) : ''];
  },
  character: () => [sec('Voice', `<div class="row head"><div>${v2() ? 'Voice for the next reply' : 'Tap a voice to hear it'}</div>${W('tts_voice')}</div><div class="chips" role="radiogroup" aria-label="Voice">${Object.entries(VOICES).map(([k, v]) => `<button role="radio" aria-checked="${voice() === k}" data-voice="${k}">${v}</button>`).join('')}</div>` + choose1('ear', 'speech_rate', 'Speed')),
    sec('Personality', nav('smile', 'Name', name(), 'name', '', 'robot_name') + choose1('text', 'talk_length', 'Length of answers') + sw('playful', 'Playful', 'Dry jokes, and the odd little bark', 'spark') + sw('moods', 'Moods', 'Sleepy at night, happy to see you', 'sun')),
    ...(v2() && !memoryAvailable()
      ? [sec('Memory', `<p class="empty">${Y().secret.share_memory === false ? 'Memory sharing is off on this bridge. You can still ask Yamper to remember or forget something by voice.' : 'Memories are available only through a secure connection to the bridge.'}</p>`)]
      : [`<form id="wishes"><h2>In your own words</h2>${away() ? `<p class="empty card">You see this again when ${name()} is back.</p>` : `<textarea class="field area" maxlength="600" rows="4" aria-label="How should ${name()} be?" placeholder="Be direct with me. Remind me to drink water. I work in the mornings and I’m vegetarian.">${esc(Y().secret.wishes || '')}</textarea><button class="btn s">Save</button>`}</form>`,
    sec(`What ${name()} knows about you`, facts() + (away() ? '' : `<form class="row" id="learn"><input class="field" required maxlength="160" placeholder="My sister is called Noor" aria-label="Something to remember" autocomplete="off"><button class="btn s">Add</button></form>`), v2() ? 'Your household can read, edit and download these memories. Downloads are not encrypted.' : `Only you and the people in your home can read this. It’s kept on ${name()} itself.`),
    ...(!away() && Y().secret.memory ? [`<button class="btn q s" data-do="exportMemory">Download memories as JSON</button>`] : []),
    sec('', sw('learn_from_chat', 'Pick things up while chatting', 'When off, it only remembers what you ask it to'))])],
  settings: () => [sec('Looks', nav('brush', 'Colours', `<i class="dot" style="--c:${esc(V('case_color'))}"></i><i class="dot" style="--c:${esc(V('dial_color'))}"></i>`, 'colours', '', waits('dial_color') ? 'dial_color' : 'case_color') + (v2() ? '' : choose1('dock', 'when_docked', 'While charging') + sw('led_effects', 'Light effects', 'In the button on top', 'sun'))),
    v2() ? sec('Talking', `<p class="empty">Talk button: ${esc(real('talk_mode'))}. ${boardControls() ? `Follow-ups: ${real('follow_up_seconds') ? 'on' : 'off'}. ` : ''}Hold the dial on the board to change these settings.</p>`) :
    sec('Talking', choose1('mic', 'talk_mode', 'Talk button') + choose1('clock', 'follow_up_seconds', 'Keeps listening') + nav('ear', 'Wake word', WAKES[V('wake_word')] || esc(V('wake_word')), 'wake', '', 'wake_word') + sw('sounds', 'Little sounds', 'When it listens, thinks and wakes up', 'snd')),
    v2() && !boardControls() ? '' : sec('Rest', nav('moon', 'Falls asleep after', nap(V('idle_sleep_seconds')), 'sleep', '', 'idle_sleep_seconds') + choose1('sun', 'idle_dim_seconds', 'Dims its eyes after') + (v2() ? '' : choose1('power', 'idle_shutdown_minutes', 'Turns off after'))),
    sec('Connection', (v2() ? '<p class="empty">Change WiFi over USB with the bridge setup tool.</p>' : nav('wifi', 'WiFi', esc(real('wifi')) || 'Offline', 'wifi')) + nav('house', 'Time zone', esc(V('timezone').split('/').pop().replaceAll('_', ' ')) || 'Not set', 'zone', '', 'timezone')),
    v2() ? sec('Care', nav('again', 'Restart', '', 'restart') + nav('tool', 'Something not working?', '', 'fix') + nav('gift', 'Give it away', '', 'give')) :
    sec('Care', nav('up', 'Updates', UPDATES[real('update')]?.[0] || 'Up to date', 'update') + nav('again', 'Restart', '', 'restart') + nav('tool', 'Something not working?', '', 'fix') + nav('gift', 'Give it away', '', 'give')),
    sec('You', (memoryAvailable() ? nav('heart', 'Your name', esc(Y().secret.owner_name || ''), 'owner') : '') + `<button class="row" data-tab="household">${X('house')}<div>Household</div><span class="val">${me.invitations.length ? 'An invitation' : ''}</span>${GO}</button>` + (me.admin ? `<button class="row" data-tab="people">${X('ppl')}<div>People</div>${GO}</button>` : '') + `<button class="row" data-do="logout">${X('out')}<div>Log out<p>${esc(me.email)}</p></div></button>`)],
  people: () => [`<div class="row back"><button class="btn q s" data-tab="settings">Back</button><h1>People</h1></div>`,
    `<p class="soft">Only you see this page. Anyone can make an account and gets a household of their own. You can’t see what a Yamper of someone else knows or says.</p>`,
    ...(houses || []).map(h => sec(`${esc(h.name)}, ${h.yampers === 1 ? '1 Yamper' : `${h.yampers} Yampers`}`, h.people.map(p => `<div class="row" data-k="${esc(p)}"><div class="long">${esc(p)}</div>${p === me.email ? '<span class="val">You</span>' : `<button class="btn q s" data-dlg="person:${esc(p)}">Change</button>`}</div>`).join('') + `<form class="row" data-let="${h.id}"><input class="field" type="email" required placeholder="Email address" aria-label="Email address for ${esc(h.name)}" autocomplete="off"><button class="btn s">Add</button></form>` + (h.people.length || h.yampers ? '' : `<button class="row" data-drop="${h.id}"><div class="bad">Remove this household</div></button>`))),
    `<form class="sayit" id="house"><input class="field" required maxlength="40" placeholder="New household" aria-label="Name of the new household" autocomplete="off"><button class="btn q">Add</button></form>`,
    blocked.length ? sec('Kept out', blocked.map(p => `<div class="row" data-k="${esc(p)}"><div class="long">${esc(p)}</div><button class="btn q s" data-unblock="${esc(p)}">Let back in</button></div>`).join('')) : ''],
  household: () => { const f = family, me1 = f.people.length === 1; return [`<div class="row back"><button class="btn q s" data-tab="settings">Back</button><h1>Household</h1></div>`,
    f.invitations.length ? sec('Invitations', f.invitations.map(i => `<div class="row" data-k="${i.id}"><div class="long">${esc(i.name)}<p>From ${esc(i.from)}</p></div><button class="btn q s" data-decline="${i.id}">No</button><button class="btn s" data-join="${i.id}">Join</button></div>`).join('')) : '',
    sec('', f.owner ? nav('pen', 'Name', esc(f.name), 'house') : `<div class="row">${X('house')}<div>Name</div><span class="val">${esc(f.name)}</span></div>`),
    sec('People', f.people.map(p => `<div class="row" data-k="${esc(p.email)}"><div class="long">${esc(p.email)}${p.owner && !me1 ? '<p>Owner</p>' : ''}</div>${p.email === me.email ? '<span class="val">You</span>' : f.owner ? `<button class="btn q s" data-dlg="member:${esc(p.email)}">Remove</button>` : ''}</div>`).join('') + f.invited.map(p => `<div class="row" data-k="${esc(p)}"><div class="long">${esc(p)}<p>Invited</p></div>${f.owner ? `<button class="btn q s" data-uninvite="${esc(p)}">Cancel</button>` : ''}</div>`).join('') + (f.owner ? '<form class="row" id="invite"><input class="field" type="email" required placeholder="Email address" aria-label="Email address of someone you live with" autocomplete="off"><button class="btn s">Invite</button></form>' : ''), f.owner ? 'They see your invitation when they log in here. There is no mail, so tell them yourself.' : ''),
    home.yampers.size ? sec('Yampers', [...home.yampers.values()].map(y => `<div class="row" data-k="${esc(y.id)}"><div class="long">${esc(y.s.robot_name || 'Yamper')}<p>${y.online ? 'Online' : `Offline, last seen ${ago(y.seen)}`}</p></div><span class="val">${y.s.router ?? y.s.ai ? `${money(y.s.used || 0)} this month` : y.s.gpt ? 'ChatGPT plan' : ''}</span></div>`).join(''), 'Everyone here can use and change them. Each one thinks with the account that was connected to it.') : '',
    me1 ? '' : sec('', `<button class="row" data-dlg="leave"><div class="bad">Leave this household</div></button>`)]; },
};
const since = () => { const [met, chats] = Y().secret.together, d = Math.max(Math.round((Date.now() / 1000 - met) / 86400), 0); return `Together for ${d < 1 ? 'one day' : `${d + 1} days`}${chats ? `, and ${chats} ${chats === 1 ? 'talk' : 'talks'}` : ''}.`; };
const money = v => `$${v.toFixed(2)}`, usd = v => v % 1 ? money(v) : `$${v}`, often = n => n === 1 ? 'once' : `${n} times`, nap = s => NAPS[s] || `${Math.round(s / 60)} minutes`;
const UPDATES = { ok: ['Up to date'], ready: ['New version'], installing: ['Installing'], failed: ['Tries again', 'The last update didn’t work, so nothing was changed. It tries again tonight.'], undone: ['Went back', 'The newest version didn’t start, so it went back to the one before by itself. It waits for the next one.'] };
function facts() {
  const known = Y().secret.facts; if (away()) return `<p class="empty">You see this again when ${name()} is back.</p>`; if (!known) return globalThis.isSecureContext ? bones(2) : '<p class="empty">You can only see this on a secure page.</p>';
  return known.map(([id, t]) => `<div class="row" data-k="${esc(id)}"><div>${esc(t)}</div><button class="btn q s" data-forget="${esc(id)}">Forget</button></div>`).join('') || '<p class="empty">Nothing yet. Tell it something about you.</p>';
}
const bone = (w, h = 14) => `<i style="width:${w};height:${h}px"></i>`, bones = n => Array(n).fill(`<div class="row sk">${bone('32px', 32)}<div>${bone('42%')}<div style="height:7px"></div>${bone('64%', 11)}</div></div>`).join(''), ghost = n => `<div class="card">${bones(n)}</div>`;
const SKELETON = { home: () => `${bone('100%', 60)}${bone('100%', 48)}${ghost(2)}`, chat: () => bone('60%', 48) + bone('80%', 90) + bone('100%', 52), connect: () => ghost(1) + ghost(4), character: () => `${bone('100%', 118)}${ghost(3)}`, settings: () => bone('100%', 60) + ghost(4), household: () => ghost(1) + ghost(2) + ghost(1), people: () => ghost(3) + ghost(2) };

/** Change what is there into what must be there, and leave the rest alone: focus, typed text, moving sliders. */
function morph(old, next) {
  if (old.nodeType !== next.nodeType || old.nodeName !== next.nodeName || old.dataset?.k !== next.dataset?.k) return old.replaceWith(next);
  if (old.nodeType === 3) { if (old.data !== next.data) old.data = next.data; return; }
  for (const { name: a } of [...old.attributes]) if (!next.hasAttribute(a) && !(a === 'style' && old.parentNode?.classList.contains('page'))) old.removeAttribute(a);
  for (const { name: a, value } of [...next.attributes]) if (old.getAttribute(a) !== value) old.setAttribute(a, value);
  if (old.nodeName === 'TEXTAREA') {
    if (v2() && old !== document.activeElement && (old.value === old.defaultValue || old.value === next.value)) {
      old.value = old.defaultValue = next.value;
    }
    return;
  }
  if (old.nodeName === 'INPUT') { if (old.type === 'range' && old !== S.sliding) old.value = next.getAttribute('value'); return; }
  const wanted = [...next.childNodes], byKey = new Map([...old.children].filter(e => e.dataset.k).map(e => [e.dataset.k, e]));
  wanted.forEach((n, i) => { const k = n.dataset?.k, same = k && byKey.get(k); if (same && old.childNodes[i] !== same) old.insertBefore(same, old.childNodes[i] || null); const at = old.childNodes[i]; if (!at || k && at.dataset?.k !== k) old.insertBefore(n, at || null); else morph(at, n); });
  while (old.childNodes.length > wanted.length) old.lastChild.remove();
}
const draw = calm => `<div class="page p-${S.page}">${PAGES[S.page]().filter(Boolean).map((h, i) => calm ? h : h.replace(/^<(\w+)/, `<$1 style="--d:${i}"`)).join('')}</div>`;
/** Show the newest state, and let every row glide to its new place. */
function refresh() {
  stage(); if (dlg.open && dlg.dataset.live) { const t = document.createElement('div'); t.innerHTML = dialog(dlg.dataset.live); morph(dlg.firstElementChild, t.firstElementChild); }
  if (S.first) return ORDER.indexOf(S.step) > ORDER.indexOf('code') && S.step !== 'name' && setup(1); if (!Y() || main.classList.contains('sk')) return; const page = $('.page', main); if (!page) return go(S.page);
  const end = S.page === 'chat' && main.scrollHeight - main.scrollTop - main.clientHeight < 90, at = {}; main.querySelectorAll('[data-k]').forEach(e => at[e.dataset.k] = e.getBoundingClientRect().top); const t = document.createElement('div'); t.innerHTML = draw(1); morph(page, t.firstElementChild); if (end) main.scrollTop = 1e6; if (calmly()) return;
  main.querySelectorAll('[data-k]').forEach(e => { const o = at[e.dataset.k], d = o - e.getBoundingClientRect().top; if (o === undefined) e.animate([{ opacity: 0, transform: 'scale(.96)' }, {}], { duration: 320, easing: 'cubic-bezier(.22,.9,.3,1)' }); else if (Math.abs(d) > 1) e.animate([{ transform: `translateY(${d}px)` }, {}], { duration: 420, easing: 'cubic-bezier(.22,.9,.3,1)' }); });
}
async function go(p) {
  if (p === 'people' && !me?.admin) p = 'settings'; S.page = p; const i = Math.max(TABS.findIndex(t => t[0] === p), 0), tab = MORE.includes(p) ? 4 : i; $('#tabs').style.setProperty('--n', tab); document.querySelectorAll('#tabs button').forEach((b, k) => k === tab ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current')); stage(); main.scrollTop = 0;
  const wait = !Y() || MORE.includes(p); if (wait) { main.classList.add('sk'); main.setAttribute('aria-busy', 'true'); main.innerHTML = `<div class="page">${SKELETON[p]()}</div>`; }
  try { if (p === 'people') ({ households: houses, blocked } = await ask('admin')); if (p === 'household') family = await ask('household'); } catch (e) { return oops(e); } if (!Y() || S.page !== p) return;
  main.classList.remove('sk'); main.removeAttribute('aria-busy'); main.innerHTML = draw(); if (p === 'chat') main.scrollTop = 1e6;
}

// Coming in, and the first time with a new Yamper
const NEXT = (t = 'Continue', off) => `<button class="btn" data-do="next" ${off ? 'disabled' : ''}>${t}</button>`, busy = (b, t) => { b.disabled = true; b.innerHTML = `<span class="spin"></span>${t}`; };
const B = (t, p) => `<div class="bubble"><h1>${t}</h1>${p ? `<p>${p}</p>` : ''}</div>`;
/** Every step is something that Yamper asks. */
const STEPS = {
  email: () => [B('Hi! I’m Yamper.<br>And you are?', 'Type your email and I’ll send you a code. No passwords here.'), `<form id="email" class="stack"><input class="field" type="email" required placeholder="you@example.com" aria-label="Email address" autocomplete="email" value="${esc(S.email)}"><button class="btn">Send me a code</button><div id="robot"></div></form>`, '<p class="hint" role="status"></p>'],
  mail: () => [B('You’ve got mail', `Six numbers, on their way to ${esc(S.email)}.`), `<form id="code" class="stack"><input class="field six" required inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="123456" aria-label="Code of six numbers"><button class="btn">Let me in</button></form>`, `<p class="hint" role="status">${S.local ? `You’re trying this on your own computer, so there is no mail. Your code is <b>${S.local}</b>.` : 'Nothing there? Look in your spam.'}</p>`, '<button class="btn q" data-do="again">Use another address</button>'],
  invited: () => { const [i] = me.invitations; return [B(`Come live with me in “${esc(i.name)}”?`, `${esc(i.from)} invited you. You both see and change the Yampers there.`), `<button class="btn" data-join="${i.id}">Yes, join</button>`, `<button class="btn q" data-decline="${i.id}">No, thanks</button>`]; },
  hello: () => [B(home.yampers.size ? 'Another one? Lovely.' : 'Shall we set me up?', 'It takes about three minutes. Put me next to you, and have your WiFi password ready.'), NEXT('Let’s go'), '<button class="btn q" data-do="pairBoard">V2: enter a pairing code</button>', home.yampers.size ? '<button class="btn q" data-do="stay">Not now</button>' : '<button class="btn q" data-dlg="none">I don’t have one yet</button>'],
  awake: () => [B('Are my eyes open?', 'Press the small button on my back, then hold it until they open. I’ll say hi. That can take half a minute.'), NEXT('Yes, hi there!'), '<button class="btn q" data-dlg="asleep">Still asleep</button>'],
  wifi: () => [B('Now I need your WiFi', 'I made a little network of my own, just for this.'), `<ol class="card todo"><li>Open the <b>WiFi list</b> of your phone.</li><li>Pick <b>Yamper Setup</b>. A page opens by itself.</li><li>Choose your WiFi there, and type its password.</li><li>Come back here.</li></ol>`, '<p class="hint" role="status"><i class="spin"></i>I’ll go on as soon as I’m online</p>', NEXT('My eyes show a code'), '<button class="btn q" data-dlg="nowifi">It doesn’t work</button>'],
  code: () => S.found === 'ask' ? [B('Found me! Press my dial.', 'It’s the small one on top, next to the big button. Then I know it’s really you.'), '<p class="hint" role="status"><i class="spin"></i>Waiting for your press</p>', '<button class="btn q" data-do="type">Type the code instead</button>'] : S.found === 'pick' ? [B('Got it! What do my eyes show?', 'Tap the same ones here. Then we both know it’s us.'), `<div class="faces">${Object.entries(FACES).map(([k, n]) => `<button data-face="${k}"><img src="${pictureOf(k)}" alt=""><span>${n}</span></button>`).join('')}</div>`, '<button class="btn q" data-face="none">None of these</button>'] : [S.found === 'many' && !S.typing ? B('Which one is me?', 'There’s more than one Yamper here. Type the four characters from my eyes.') : B('What do my eyes say?', 'Two characters on the left, two on the right.'), `<div class="code">${[0, 1, 2, 3].map(i => `<input data-code="${i}" maxlength="4" autocomplete="off" autocapitalize="characters" spellcheck="false" aria-label="Character ${i + 1} of 4">`).join('')}</div>`, `<p class="hint" role="status">${me?.local ? 'This is a simulated Yamper, so its eyes are the ones you see here.' : 'No code? Hold my dial and choose “Pair” or “Pairing code”.'}</p>`, '<button class="btn q" data-do="back">I’m not on the WiFi yet</button>', home.yampers.size ? '<button class="btn q" data-do="stay">Not now</button>' : ''],
  colours: () => [B('Found you! What colour am I?', 'Pick what you printed. This whole place dresses up to match.'), paints('case_color', 'Case'), paints('dial_color', 'Dial'), NEXT('That’s me')],
  name: () => [B('And what’s my name?', 'You can always change your mind.'), `<input class="field" id="nm" value="${name()}" maxlength="20" aria-label="Name">`, v2() && !memoryAvailable() ? '' : `<input class="field" id="me" value="${esc(Y()?.secret.owner_name || '')}" maxlength="40" placeholder="And yours? (you can skip this)" aria-label="Your name" autocomplete="given-name">`, NEXT()],
  brain: () => [B(real('ai') ? 'Oh, I can think!' : 'Now I need a brain', real('ai') ? 'Which one do you want me to use? You can switch at any time.' : 'Pick an account of your own, so you only ever pay for yourself. You can change it later.'), real('ai') ? pick('brain', brains().map(([k, b]) => [k, b[0], `${b[1]}, ${b[2]}`])) : `<div class="card">${WAYS()}</div>`, real('ai') ? NEXT() : '<button class="btn q" data-do="next">Later</button>'],
  apps: () => { const can = home.offered; return [B('What do you use?', 'Then I can look things up for you. I can read and add, never send or delete.'), can.length ? `<div class="card">${Object.keys(APPS).filter(a => can.includes(a)).map(appRow).join('')}</div>` : '', NEXT(home.apps.length || !can.length ? 'Continue' : 'Maybe later')]; },
  party: () => [B('That’s it. Hi, I’m yours!', 'Hold the button on top and talk to me. Try “What can you do?”'), NEXT('Let’s go'), `<div class="confetti" aria-hidden="true">${Object.keys(COLOURS).concat(Object.keys(COLOURS), Object.keys(COLOURS), Object.keys(COLOURS)).map((c, i) => `<i style="--c:${c};--x:${(i * 37 + 11) % 100};--t:${(i * 53) % 90};--r:${(i * 71) % 360}deg"></i>`).join('')}</div>`],
};
let peek;
/** While trying the site on this computer: what are the eyes of the simulated Yamper saying? */
async function look() {
  clearTimeout(peek); if (!me?.local || !S.first || S.step !== 'code') return;
  try { const c = (await ask('eyes')).codes.at(-1) || ''; if (c !== S.eyes) { S.eyes = c; stage(); } } catch { /* the next look may work */ } peek = setTimeout(look, 1500);
}
const SEEKING = ['awake', 'wifi', 'code'], typed = () => [...main.querySelectorAll('[data-code]')].some(i => i.value);
let search;
/** Is Yamper on this internet connection? Then it asks for a press on its dial. While the phone is on "Yamper Setup" nothing answers, and that is fine. */
async function seek() {
  clearTimeout(search); const wanted = () => S.first && SEEKING.includes(S.step) && !S.typing; if (!wanted()) return;
  if (!document.hidden) try {
    const { found } = await ask('pair/near', {}); if (!wanted()) return;
    if (found !== S.found && !typed()) { S.found = found; if (found !== 'none' && S.step !== 'code') { S.step = 'code'; setup(); } else if (S.step === 'code') setup(); }
  } catch { /* the next look may work */ }
  clearTimeout(search); search = setTimeout(seek, S.found === 'ask' ? 1500 : 3000);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) seek(); });
/** What the eyes look like with a feeling, to compare with the real ones. */
const pictures = {}, pictureOf = mood => pictures[mood] ||= (() => {
  const f = new Face(), c = Object.assign(document.createElement('canvas'), { width: 264, height: 64 }), g = c.getContext('2d'); f.nextBlink = 1e9; f.set('speaking', mood); for (let t = .1; t < 1.6; t += .1) f.frame(t);
  f.canvases.forEach((e, i) => g.drawImage(e, i * 136, 0)); return c.toDataURL();
})();
async function picked(face) {
  main.querySelectorAll('[data-face]').forEach(b => { b.disabled = true; }); clearTimeout(search);
  try { return joined((await ask('pair/face', { face })).id); } catch (e) { DO.type(); hint(e.message, 1); }
}
function joined(id) { choose(id); S.eyes = ''; S.found = 'none'; S.step = 'colours'; feel({ jump: 1 }); setup(); }
const cheer = () => { if (!away()) home.act(S.id, 'cheer').catch(() => { /* an older Yamper cannot */ }); };
function setup(calm) {
  S.first = true; stage(); main.classList.remove('sk'); main.removeAttribute('aria-busy'); main.classList.toggle('calm', !!calm); const at = ORDER.indexOf(S.step), parts = STEPS[S.step]();
  const html = `<div class="ask s-${S.step}">${at < 0 ? '' : `<div class="steps" role="img" aria-label="Step ${at + 1} of ${ORDER.length}">${ORDER.map((_, i) => `<i class="${i <= at ? 'on' : ''} ${i === at ? 'at' : ''}"></i>`).join('')}</div>`}${parts.filter(Boolean).map((h, i) => h.replace(/^<(\w+)/, `<$1 style="--d:${i + 1}"`)).join('')}</div>`, page = $('.ask', main);
  if (calm && page) { const t = document.createElement('div'); t.innerHTML = html; morph(page, t.firstElementChild); } else main.innerHTML = html;
  if (S.step === 'email') guard(); if (!calm) { main.scrollTop = 0; look(); seek(); } if (!calm && innerWidth > 820) $('.ask input:not([type=color])')?.focus({ preventScroll: true });
}
/** On the real site: is this a person? Turnstile finds out, and most people see nothing of it. */
let robotKey, proof = '', broken = false, turnstile, widget;
async function guard() {
  proof = ''; broken = false;
  try {
    robotKey ??= (await ask('door')).check; if (!robotKey) return;
    await (turnstile ||= new Promise((yes, no) => document.head.append(Object.assign(document.createElement('script'), { src: 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit', onload: yes, onerror: no }))));
    const box = $('#robot'); if (!box) return; box.replaceChildren(document.createElement('div'));
    widget = globalThis.turnstile.render(box.firstChild, { sitekey: robotKey, appearance: 'interaction-only', callback: t => { proof = t; }, 'expired-callback': () => { proof = ''; }, 'error-callback': () => { broken = true; return true; } });
  } catch { broken = true; turnstile = null; }
}
async function proven() { for (let i = 0; robotKey !== '' && !proof && !broken && i < 600; i++) await new Promise(r => setTimeout(r, 100)); if (widget) globalThis.turnstile.remove(widget); widget = null; return proof; /* it works once */ }
/** Nothing here yet: someone may be waiting for you, and otherwise there is a Yamper to set up. */
const begin = () => { S.step = me.invitations.length ? 'invited' : 'hello'; setup(); };
const hint = (t, bad, at = document) => { const h = $('.hint', at); if (h) { h.textContent = t; h.className = bad ? 'hint err' : 'hint'; } };
function finish() { S.first = false; S.step = ''; main.classList.remove('calm'); history.replaceState(null, '', '/#home'); go('home'); }
async function pair() {
  const f = [...main.querySelectorAll('[data-code]')], code = f.map(i => i.value).join(''); if (code.length < 4) return; f.forEach(i => { i.disabled = true; }); hint('Looking for it…');
  try { const { id } = await ask('pair', { code }); return joined(id); } catch (e) { hint(e.message, 1); }
  $('.code').classList.add('no'); setTimeout(() => { $('.code')?.classList.remove('no'); f.forEach(i => { i.disabled = false; i.value = ''; }); f[0].focus(); }, 450);
}
function choose(id) { S.id = id; S.asked = ''; S.held = {}; try { localStorage.setItem('yamper', id); } catch { /* a private window */ } shade = ''; }
/** Yamper makes the secret for the login; this page only sends the person there and back. */
async function login(free) {
  try {
    await soon(() => !away()); const { url } = await home.act(S.id, 'login', { back: `${location.origin}/back/ai` }), to = new URL(url);
    if (to.origin !== 'https://openrouter.ai' && !(me.local && to.hostname === 'localhost')) throw new Problem('That did not work. Try again.');
    remember({ id: S.id, first: S.first, free }); location.href = to.href;
  } catch (e) { if (dlg.open) dlg.close(); oops(e); if (S.first) setup(1); }
}
const remember = v => { try { sessionStorage.setItem('back', JSON.stringify(v)); } catch { /* the page starts at home then */ } };
/** Back from OpenRouter or from an app. */
async function cameBack(path, q) {
  let from = {}; try { from = JSON.parse(sessionStorage.getItem('back')) || {}; sessionStorage.removeItem('back'); } catch { /* nothing was kept */ }
  history.replaceState(null, '', '/#connect'); S.page = 'connect'; if (home.yampers.has(from.id)) choose(from.id); if (from.first) { S.step = path === '/back/ai' ? 'brain' : 'apps'; setup(1); } else go('connect');
  try {
    if (path === '/back/ai') {
      if (!q.get('code')) throw new Problem('OpenRouter was not connected.'); toast('Connecting OpenRouter…', null, 20e3); await soon(() => Y()?.online);
      await home.act(S.id, 'key', { code: q.get('code'), state: q.get('state') || '' }); if (from.free) save('brain', 'free'); feel({ jump: 1 }); if (S.first) cheer(); toast('OpenRouter connected');
    } else {
      const app = q.get('app'), { on } = await ask('apps/check', {}), n = APPS[app]?.[0]; if (!on.includes(app)) throw new Problem(n ? `${n} was not connected.` : 'That app was not connected.');
      home.apps = on; feel({ jump: 1 }); if (S.first) cheer(); toast(`${n} connected. Go on, ask something!`);
    }
  } catch (e) { oops(e); }
  S.first ? setup(1) : refresh();
}
const soon = (test, ms = 15e3) => new Promise((yes, no) => { const end = Date.now() + ms, look = () => test() ? yes() : Date.now() > end ? no(new Problem(`${V('robot_name')} is offline. Try again when it’s back.`)) : setTimeout(look, 100); look(); });

// Dialogs
const D = (t, p, b = '', a = '<button class="btn" data-do="close">Done</button>') => `<div class="dlg"><div><h1>${t}</h1>${p ? `<p class="soft">${p}</p>` : ''}</div>${b}<div class="acts">${a}</div></div>`, Q = t => `<button class="btn q" data-do="close">${t}</button>`;
const pick = (k, l) => `<div class="card" role="radiogroup">${l.map(([v, n, ...s]) => `<button class="row" role="radio" aria-checked="${V(k) === v}" data-set="${k}" data-v="${esc(v)}"><div>${n}${s.map(x => `<p>${x}</p>`).join('')}</div>${V(k) === v ? W(k) : ''}${I('yes', 'tick')}</button>`).join('')}</div>`;
const steps = l => `<ul class="can">${l.map(([ic, t]) => `<li>${X(ic)}<span>${t}</span></li>`).join('')}</ul>`;
const paints = (k, t) => { const v = V(k), own = !(v in COLOURS); return `<section><h2>${t}${W(k)}</h2><div class="paints" role="radiogroup" aria-label="${t}">${Object.entries(COLOURS).map(([c, n]) => `<button role="radio" aria-checked="${v === c}" aria-label="${n}" title="${n}" style="--c:${c}" class="${contrast(c, '#ffffff') < 1.6 ? 'pale' : ''}" data-set="${k}" data-v="${c}"></button>`).join('')}<label class="own" title="Another colour" ${own ? `data-on style="--c:${esc(v)}"` : ''}>${I('plus')}<input type="color" value="${esc(v)}" data-paint="${k}" aria-label="Another colour for the ${t.toLowerCase()}"></label></div></section>`; };
const L = {
  which: () => D('Your Yampers', '', `<div class="card" role="radiogroup">${[...home.yampers.values()].map(y => `<button class="row" role="radio" aria-checked="${y.id === S.id}" data-yamper="${esc(y.id)}"><div>${esc(y.s.robot_name || 'Yamper')}<p>${y.leaving ? 'Saying goodbye' : y.online ? 'Online' : `Offline, last seen ${ago(y.seen)}`}</p></div>${I('yes', 'tick')}</button>`).join('')}</div>`, `<button class="btn q" data-do="add">Add another</button><button class="btn" data-do="close">Done</button>`),
  brain: () => v2() ? D('Its brain lives on the bridge', 'The AI provider and model are chosen where the bridge runs, not here.', '', Q('Close')) : real('ai') || brains().length ? D('Choose a brain', 'You can switch whenever you like.', pick('brain', brains().map(([k, b]) => [k, b[0], b[1], `${b[3]}, ${b[2]}`]))) : D(`${name()} needs a brain`, 'You can change it later, or connect both.', `<div class="card">${WAYS()}</div>`, Q('Not now')),
  gpt: () => D('Use your ChatGPT plan', `${name()} then thinks with your ChatGPT Plus or Pro. The login stays on ${name()}, not on this website.`, `<ol class="card todo"><li><a class="btn dark" id="gpturl" target="_blank" rel="noopener noreferrer" aria-disabled="true">Continue with ChatGPT</a></li><li>Allow it there. Then your browser says it <b>can’t open a page</b>. That’s how it should be.</li><li>Copy the <b>address</b> of that page, and paste it here.</li></ol><form id="gptback" class="stack"><input class="field" placeholder="http://127.0.0.1:1455/…" aria-label="The address you copied" autocomplete="off" autocapitalize="off" spellcheck="false" inputmode="url"><p class="hint" role="status"></p><button class="btn">Connect</button></form>`, Q('Not now')),
  plan: () => D(thinks() ? 'You’re using your ChatGPT plan' : 'Your ChatGPT plan', `Questions to ${name()} count for the limits of your plan. How much is left, only ChatGPT can show.`, `<div class="card">${real('plan_used') ? `<div class="row">${X(real('plan_full') ? 'clock' : 'check')}<div>${real('plan_full') ? 'You reached a limit' : 'No limit reached'}<p>${name()} used it ${often(real('plan_used')[0])} in 24 hours, and ${often(real('plan_used')[1])} in 7 days</p></div></div>` : ''}${nav('spark', 'Model', esc(modelName()), 'model', '', 'gpt_model')}<a class="row" href="${USAGE}" target="_blank" rel="noopener noreferrer">${X('card')}<div>Manage usage</div>${GO}</a></div>`, `<button class="btn bad" data-do="gptout" ${away() ? 'disabled' : ''}>Disconnect</button><button class="btn" data-do="close">Got it</button>`),
  model: () => D('Which ChatGPT?', 'Automatic is fast for quick questions, and takes the best one for hard ones.', pick('gpt_model', [['', 'Automatic', 'Fast, or the best when needed'], ...real('models').map(([k, n]) => [esc(k), esc(n)])])),
  login: () => D('Connect OpenRouter', 'Log in to OpenRouter once. Normal use costs about $1 a month, and you set the limit. The key goes straight to Yamper, not to this website.', '', Q('Not now') + `<button class="btn" data-do="login" ${away() ? 'disabled' : ''}>Connect</button>`),
  gratis: () => D('Start for free', 'Log in to OpenRouter with a free account. The free models are slower, have a daily limit and can’t search the web. You can pick a better one whenever you like.', '', Q('Not now') + `<button class="btn" data-do="login" data-free ${away() ? 'disabled' : ''}>Connect</button>`),
  none: () => D('No Yamper yet?', 'I’m a real little robot, so you need one to use this place. Everything to build me is open source: the drawings, the parts and the software.', '', '<button class="btn q" data-do="logout">Log out</button><button class="btn" data-do="build">See how</button>'),
  house: () => D('Name of your household', '', `<form id="housename" class="stack"><input class="field" required maxlength="40" value="${esc(family.name)}" aria-label="Name of your household" autocomplete="off"><button class="btn">Save</button></form>`, Q('Cancel')),
  leave: () => D('Leave this household?', 'You get an empty one of your own. The Yampers and the apps stay here.', '', Q('Stay') + '<button class="btn bad" data-do="leave">Leave</button>'),
  account: () => D(`${money(real('used'))} of ${usd(V('monthly_limit'))} used`, `${money(Math.max(V('monthly_limit') - real('used'), 0))} left this month, and ${money(real('used_today'))} used today. You pay OpenRouter for what you use. At ${usd(V('monthly_limit'))}, chatting stops until next month. Timers and alarms keep working.`, '', '<button class="btn q" data-dlg="limit">Change limit</button><button class="btn" data-do="close">Done</button>'),
  limit: () => D('Stop at how much?', 'For one month. OpenRouter can be a few cents behind.', pick('monthly_limit', [...new Set([...LIMITS, V('monthly_limit')])].sort((a, b) => a - b).map(v => [v, `${usd(v)} a month`])) + `<div class="card">${nav('pen', 'Another amount', '', 'amount')}</div>`),
  amount: () => D('Which amount?', 'In dollars, for one month.', `<form id="amount" class="stack"><input class="field" inputmode="decimal" autocomplete="off" aria-label="Dollars a month" placeholder="7.50" value="${V('monthly_limit')}"><p class="hint" role="status"></p><button class="btn">Save</button></form>`, Q('Cancel')),
  name: () => D('What’s its name?', '', `<input class="field" id="nm" value="${name()}" maxlength="20" aria-label="Name">`, Q('Cancel') + '<button class="btn" data-do="rename">Save</button>'),
  colours: () => D('Colours', 'Pick what you printed. This whole place changes with it, for everyone at home.', paints('case_color', 'Case') + paints('dial_color', 'Dial')),
  wake: () => D('Wake word', 'Call it from across the room. This only works while it’s charging, and the microphone is then always on.', pick('wake_word', [['hey yamper', 'Hey Yamper'], ['hey jarvis', 'Hey Jarvis'], ['off', 'Off', 'Only the button starts a chat']])),
  sleep: () => D('Falls asleep after', v2() ? 'Closes its eyes. WiFi and alerts stay on.' : 'Its eyes turn off to save the battery.', pick('idle_sleep_seconds', [[60, NAPS[60]], [300, NAPS[300]], [1800, NAPS[1800]], [0, NAPS[0]]])),
  wifi: () => D('WiFi', away() ? 'It’s offline right now.' : `On ${esc(real('wifi'))}. The signal is ${['weak', 'weak', 'good', 'strong'][real('bars')]}.`, away() ? '' : `<div class="card">${(Y().secret.wifis || []).map(w => `<div class="row" data-k="w${esc(w)}"><div class="long">${esc(w)}</div>${w === real('wifi') ? '<span class="val">In use</span>' : `<button class="btn q s" data-unwifi="${esc(w)}">Forget</button>`}</div>`).join('')}</div><form id="wifi" class="stack"><h2>Taking it along? Add the hotspot of your phone</h2><input class="field" required maxlength="32" placeholder="Name of the network" aria-label="Name of the network" autocomplete="off" autocapitalize="off" spellcheck="false"><input class="field" type="password" maxlength="63" placeholder="Password" aria-label="Password" autocomplete="off"><button class="btn q">Add network</button></form>`),
  zone: () => D('Where are you?', 'For the time, alarms and your calendar.', `<select class="field" id="zone" aria-label="Time zone">${[...new Set([V('timezone') || 'UTC', Intl.DateTimeFormat().resolvedOptions().timeZone, ...Intl.supportedValuesOf('timeZone')])].map(z => `<option value="${esc(z)}" ${z === V('timezone') ? 'selected' : ''}>${esc(z.replaceAll('_', ' '))}</option>`).join('')}</select>`, Q('Cancel') + '<button class="btn" data-do="zone">Save</button>'),
  timer: () => D('Remind you of what?', v2() ? 'Up to 24 hours ahead. Use plain English characters for the label.' : '', `<form id="timer" class="stack"><input class="field" name="label" maxlength="${v2() ? 30 : 60}" placeholder="Pasta, call mum, or nothing" aria-label="What is it for" autocomplete="off"><div class="chips quick">${[5, 10, 20, 60].map(m => `<button type="button" data-min="${m}">${m === 60 ? '1 hour' : `${m} min`}</button>`).join('')}</div><h2>Or at a moment</h2><div class="pair"><input class="field" type="datetime-local" name="at" aria-label="Date and time" min="${local(Date.now())}" ${v2() ? `max="${local(Date.now() + 864e5)}"` : ''} value="${local(Date.now() + 36e5)}"><button class="btn">Set</button></div></form>`, Q('Cancel')),
  say: () => D('Say something out loud', 'For whoever is near it.', `<form id="sayit" class="pair"><input class="field" required placeholder="Dinner’s ready!" aria-label="Something to say" maxlength="120" enterkeyhint="send" autocomplete="off"><button class="btn">Say it</button></form>`, Q('Close')),
  owner: () => D('What’s your name?', 'It uses it now and then.', `<input class="field" id="own" value="${esc(Y().secret.owner_name || '')}" maxlength="40" aria-label="Your name" autocomplete="given-name">`, Q('Cancel') + '<button class="btn" data-do="owner">Save</button>'),
  restart: () => D('Restart?', 'It’s back in about a minute. It forgets nothing.', '', Q('Cancel') + `<button class="btn" data-do="restart" ${away() ? 'disabled' : ''}>Restart</button>`),
  update: () => { const u = UPDATES[real('update')] || UPDATES.ok, news = real('update') === 'installing' ? [] : real('update_news'); return D(u[0], `${u[1] ? `${u[1]} ` : ''}New versions install at night while it charges. If one fails, it goes back to the old one by itself.${real('version') ? ` This is version ${esc(real('version'))}.` : ''}`, news.length ? `<div class="card">${news.map(t => `<div class="row"><div class="long">${esc(t)}</div></div>`).join('')}</div>` : '', (news.length || (Y()?.s.update_news == null && real('update') !== 'installing')) ? Q('Later') + `<button class="btn" data-do="update" ${away() ? 'disabled' : ''}>Update now</button>` : `<button class="btn q" data-do="look" ${away() || real('update') === 'installing' ? 'disabled' : ''}>Look now</button><button class="btn" data-do="close">Done</button>`); },
  give: () => D(`Give ${name()} away?`, v2() ? 'Confirm on the dial to erase network settings, alerts, preferences and bridge memories. Provider accounts stay connected on the server. Rotate the bridge token before handing it over.' : `This wipes what it knows about you, your apps, your AI and your WiFi. You can’t undo it.${away() ? ` ${name()} is offline, so it happens as soon as it’s back.` : ''}`, '', `<button class="btn bad" data-do="wipe">Wipe it</button><button class="btn" data-do="close">Keep it</button>`),
  fix: () => D('What’s wrong?', '', `<div class="card">${[['deaf', 'It doesn’t hear me'], ['quiet', 'I can’t hear it'], ['strange', 'It says something strange'], ['else', 'Something else']].map(([k, t]) => `<button class="row" data-dlg="${k}"><div>${t}</div>${GO}</button>`).join('')}</div>`, Q('Close')),
  deaf: () => D('It doesn’t hear me', '', steps([['ear', 'Hold the button on top while you talk. The light in it must be on.'], ['snd', 'Talk to its face, from less than two metres.'], ['tool', 'Look at the three small dots on its face. They must be open.'], ...(V('wake_word') === 'off' ? [] : [['bat', `“${WAKES[V('wake_word')] || esc(V('wake_word'))}” only works while it’s charging.`]])])),
  quiet: () => V('muted') ? D('It’s muted', 'Press the dial on top, or do it here.', '', Q('Close') + '<button class="btn" data-do="louder">Turn the sound on</button>') : V('volume') < 30 ? D('It’s very quiet', `The volume is ${V('volume')}%. Turn the dial on top to the right, or do it here.`, '', Q('Close') + '<button class="btn" data-do="louder">Make it louder</button>') : D('I can’t hear it', '', steps([['snd', 'Let it say something. Do its eyes move?'], ['wifi', 'Its eyes move, but you hear nothing? Then a wire of the speaker can be loose.']]), Q('Close') + `<button class="btn" data-do="hello" ${away() ? 'disabled' : ''}>Say something</button>`),
  strange: () => D('It says something strange', '', steps([['spark', 'It’s an AI, so it can be wrong. Check things that matter.'], ['smile', 'Does it know something wrong about you? Let it forget that, under Character.'], ['card', 'A smarter brain makes fewer mistakes. You find it under Connect.']])),
  else: () => D('Something else', '', steps([['up', v2() ? 'Restart it from Settings → Care → Restart.' : 'Turn it off and on: hold the button on top for ten seconds, and then use the power button on its back.'], ['up', 'Then wait a minute. It starts by itself.'], ['tool', real('version') ? `Still wrong? Tell the person who built it. This is version ${esc(real('version'))}.` : 'Still wrong? Tell the person who built it.']])),
  asleep: () => D('Rise and shine', '', steps([['power', 'Press the button on my back briefly, let go, and then hold it.'], ['card', 'Still dark? Charge me for ten minutes with a USB-C cable.'], ['clock', 'After that, give me half a minute to wake up.']])),
  nowifi: () => D('Let’s get online', '', steps([['wifi', '“Yamper Setup” is not in the list? Wait a minute, or hold my dial and choose “WiFi setup”.'], ['page', 'No page opened? Stay on “Yamper Setup” and go to 192.168.4.1 in your browser.'], ['find', 'I only know 2.4 GHz WiFi, not 5 GHz. Most routers have both.'], ['again', 'Wrong password? Pick “Yamper Setup” again, and try once more.']])),
  help: () => D('Let’s find it', '', steps([['up', 'Is it on? Press its power button briefly, then hold it.'], ['card', 'Still dark? Charge it for ten minutes.'], ['wifi', v2() ? 'New WiFi? Plug it into a computer with USB-C and run the setup tool.' : 'New WiFi? Pick “Yamper Setup” in your phone’s WiFi list.']])),
};
const modelName = () => real('models').find(m => m[0] === V('gpt_model'))?.[1] || 'Automatic';
const appDlg = id => { const a = APPS[id], c = home.apps.includes(id);
  if (v2()) return D(LOGO(id) + a[0], 'Access is granted on the bridge and stays read-only.', `<ul class="can"><li>${I('yes')}<span>${READS[id]}</span></li><li>${I('no')}<span>Never send, change or delete anything</span></li><li>${I('ppl')}<span>Answers anyone in the room</span></li></ul>`, Q('Close'));
  return D(LOGO(id) + a[0], `Then you can ask ${a[1]}`, `<ul class="can"><li>${I('yes')}<span>${a[2]}</span></li><li>${I('no')}<span>Never send, change or delete anything</span></li><li>${I('ppl')}<span>Answers anyone in the room</span></li></ul>`, c ? `<button class="btn bad" data-link="${id}">Disconnect</button><button class="btn" data-do="close">Keep</button>` : Q('Not now') + `<button class="btn" data-link="${id}">Connect</button>`); };
const personDlg = p => { const at = houses.find(h => h.people.includes(p)); return D(esc(p), 'Which household is this person in?', `<div class="card" role="radiogroup">${houses.map(h => `<button class="row" role="radio" aria-checked="${h === at}" data-move="${h.id}" data-who="${esc(p)}"><div>${esc(h.name)}</div>${I('yes', 'tick')}</button>`).join('')}</div>`, `<button class="btn bad" data-remove="${esc(p)}">Remove</button><button class="btn" data-do="close">Done</button>`); };
const memberDlg = p => D('Remove them?', `${esc(p)} can’t see or change your Yampers any more. They keep their account.`, '', Q('Keep') + `<button class="btn bad" data-member="${esc(p)}">Remove</button>`);
const local = t => new Date(t - new Date(t).getTimezoneOffset() * 6e4).toISOString().slice(0, 16);
const dialog = k => k in CHOICES ? D(CHOICES[k][0], CHOICES[k][1], pick(k, CHOICES[k][2])) : k.startsWith('app:') ? appDlg(k.slice(4)) : k.startsWith('person:') ? personDlg(k.slice(7)) : k.startsWith('member:') ? memberDlg(k.slice(7)) : L[k]();
// A name that someone is typing must not change under their hands, so that dialog stays as it is.
const show = k => { dlg.innerHTML = dialog(k); dlg.dataset.live = ['name', 'owner', 'zone', 'timer', 'say', 'gpt', 'amount', 'house'].includes(k) ? '' : k; if (!dlg.open) dlg.showModal(); if (k === 'gpt') gptStart(); };
const OPENAI = u => u.origin === 'https://auth.openai.com' || me.local && u.hostname === 'localhost';
/** Yamper makes the login. Its address must be there before the click, or the browser blocks the new page. */
async function gptStart() {
  try { await soon(() => !away()); const { url } = await home.act(S.id, 'gpt'), to = new URL(url), a = $('#gpturl'); if (!OPENAI(to)) throw new Problem('That did not work. Try again.'); if (a) { a.href = to.href; a.removeAttribute('aria-disabled'); } } catch (e) { if ($('#gpturl')) hint(e instanceof Problem ? e.message : 'That did not work. Try again.', 1, dlg); }
}
/** The address of the page that could not open. It goes sealed to Yamper; our server cannot read it. */
async function gptBack(form, text) {
  const q = new URLSearchParams(text.slice(text.indexOf('?') + 1)), say = t => hint(t, 1, dlg), b = $('button', form); if (b.disabled) return;
  if (q.get('error')) return say('You did not allow it. Press the black button to try again.'); if (!text.includes('?') || !q.get('code') || !q.get('state')) return say('That is another address. It starts with http://127.0.0.1:1455/ and is quite long.');
  busy(b, 'Connecting'); hint('', 0, dlg);
  try { await home.secretly(S.id, 'gptkey', { code: q.get('code'), state: q.get('state'), client: q.get('client_id') || '' }); feel({ jump: 1 }); if (S.first) cheer(); await soon(() => real('gpt') && thinks(), 5e3).catch(() => { }); show('plan'); refresh(); }
  catch (e) { b.disabled = false; b.textContent = 'Connect'; $('input', form).value = ''; say(e instanceof Problem ? e.message : 'That did not work. Try again.'); if (dlg.open) gptStart(); }
}
let toastEnd, undo; function toast(t, u, ms) { undo = u; const e = $('#toast'); e.innerHTML = `<span>${t}</span>${u ? '<button data-do="undo">Undo</button>' : ''}`; e.classList.add('on'); clearTimeout(toastEnd); toastEnd = setTimeout(hush, ms || (u ? 5000 : 2600)); }

const act = (n, data) => home.act(S.id, n, data).catch(oops), hush = () => {
  const e = $('#toast'); clearTimeout(toastEnd); e.classList.remove('on');
  toastEnd = setTimeout(() => { e.replaceChildren(); undo = undefined; }, 400);
};
const undone = () => home.act(S.id, 'undo').catch(oops);
const DO = {
  pairBoard() { S.step = 'code'; DO.type(); },
  exportMemory() {
    const data = Y()?.secret.memory;
    if (!data || !memoryAvailable()) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url; a.download = 'yamper-memories.json'; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  close: () => dlg.close(), undo() { hush(); undo?.(); },
  leave: b => moves(b, { do: 'leave' }), build() { dlg.close(); open('https://github.com/SSoggyTacoMan/yamper#readme', '_blank', 'noopener'); },
  add() { dlg.close(); S.step = 'hello'; setup(); }, type() { S.typing = true; S.found = 'none'; setup(); }, back() { S.step = 'wifi'; S.typing = false; S.found = 'none'; setup(); }, stay() { finish(); }, again() { S.step = 'email'; setup(); },
  aloud() { const next = !aloud(); if (v2()) { Y().aloud = next; try { localStorage.setItem(`aloud:${S.id}`, next ? '1' : '0'); } catch { /* a private window */ } } else S.aloud = next; refresh(); toast(aloud() ? 'It answers out loud' : 'It answers in silence'); },
  fresh() { const id = S.id, request = S.question; return home.act(id, 'fresh').then(() => { if (S.id === id && S.question === request) { S.asked = ''; refresh(); } toast('Conversation cleared'); }).catch(oops); },
  zone() { const v = $('#zone').value; dlg.close(); save('timezone', v); refresh(); }, owner() { const v = $('#own').value.trim(); dlg.close(); home.secretly(S.id, 'personal', { owner_name: v }).catch(oops); }, restart() { dlg.close(); act('restart').then(() => toast('See you in a minute')); }, update() { dlg.close(); act('update'); }, async look(b) { busy(b, 'Looking'); try { if (!(await home.act(S.id, 'look')).new) toast('This is the newest version'); } catch (e) { oops(e); } if (dlg.open && dlg.dataset.live === 'update') show('update'); }, login(b) { busy(b, 'Opening OpenRouter'); login('free' in b.dataset); },
  mute() { save('muted', !V('muted')); feel({ view: DIALVIEW }, 1400); }, louder() { dlg.close(); home.set(S.id, { muted: false, volume: Math.max(V('volume'), 60) }); },
  nap: () => act(real('asleep') ? 'wake' : 'sleep'), find: () => act('find'), hello() { dlg.close(); act('hello'); },
  rename() { const v = $('#nm', dlg).value.trim(); dlg.close(); if (v) save('robot_name', v); },
  wipe() { dlg.close(); act('wipe'); },
  async gptout() { dlg.close(); try { const { sure } = await home.act(S.id, 'gptout'); toast(sure ? 'ChatGPT disconnected' : 'Disconnected here. Also remove Yamper in the settings of ChatGPT.', null, sure ? 0 : 8e3); } catch (e) { oops(e); } },
  async logout() { await ask('logout', {}).catch(() => { }); location.href = '/'; },
  next() {
    if (S.step === 'name') { const v = $('#nm').value.trim(), own = $('#me')?.value.trim(); if (v && v !== V('robot_name')) home.set(S.id, { robot_name: v }); if (own) soon(() => home.sealed(S.id), 12e3).then(() => home.secretly(S.id, 'personal', { owner_name: own })).catch(() => { }); feel({ jump: 1 }); }
    if (S.step === 'name' && v2()) { S.step = 'party'; return setup(); }
    if (S.step === 'colours' && !real('timezone')) home.set(S.id, { timezone: Intl.DateTimeFormat().resolvedOptions().timeZone });
    if (S.step === 'party') return finish(); if (S.step === 'hello') { S.typing = false; S.found = 'none'; }
    if (S.step === 'colours' || S.step === 'name') cheer(); if (S.step === 'apps') { soon(() => !away(), 8e3).then(() => act('hello'), () => { }); feel({ jump: 1 }); }
    S.step = { hello: ORDER[0], apps: 'party' }[S.step] || ORDER[ORDER.indexOf(S.step) + 1]; setup();
  },
};
const NOW = { help: () => show('help'), brain: () => show('brain'), usage: () => open(USAGE, '_blank', 'noopener'), hush: () => act('hush'), wake: () => act('wake') };
/** Change something in your own household, and show what it became. */
async function ours(data, text) { try { await ask('household', data); family = await ask('household'); me.invitations = family.invitations; if (text) toast(text); } catch (e) { oops(e); } if (dlg.open) dlg.close(); if (S.step === 'invited') begin(); else refresh(); }
/** Another household has other Yampers, so everything starts again. */
async function moves(b, data) { b.disabled = true; try { await ask('household', data); location.reload(); } catch (e) { b.disabled = false; if (dlg.open) dlg.close(); oops(e); } }
async function admin(data, text) { try { ({ households: houses, blocked } = await ask('admin', data)); if (text) toast(text); } catch (e) { oops(e); } if (dlg.open) dlg.close(); refresh(); }

document.addEventListener('click', async e => {
  if (e.target === dlg) return dlg.close(); const b = e.target.closest('button'); if (!b) return; const d = b.dataset;
  if (d.tab) { if (location.hash.slice(1) !== d.tab) location.hash = d.tab; else main.scrollTo({ top: 0, behavior: calmly() ? 'auto' : 'smooth' }); return; }
  if (d.face) return picked(d.face); if (d.now) return NOW[d.now](); if (d.dlg) return show(d.dlg); if (d.do) return DO[d.do](b);
  if (d.sw) { save(d.sw, !V(d.sw)); if (d.sw !== 'learn_from_chat' && V(d.sw) && !away()) feel({ jump: 1 }); return refresh(); }
  if (d.voice) { if (away() || v2()) return save('tts_voice', d.voice); b.parentNode.querySelectorAll('button').forEach(x => x.setAttribute('aria-checked', x === b)); return act('voice', { v: d.voice }); }
  if (d.set) { const v = typeof DEFAULTS[d.set] === 'number' ? +d.v : d.v; if (v !== V(d.set)) save(d.set, v); if (S.first && d.set === 'case_color') feel({ jump: 1 }); return refresh(); }
  if (d.yamper) { choose(d.yamper); dlg.close(); return go(S.page); }
  if (d.forget) { b.disabled = true; try { await home.secretly(S.id, 'forget', { id: d.forget }); toast('Forgotten', undone); } catch (x) { b.disabled = false; oops(x); } return; }
  if (d.idea) return question(d.idea); if (d.report) return report(+d.report); if (d.min) { const l = $('#timer [name=label]').value; dlg.close(); return home.secretly(S.id, 'timer', { seconds: d.min * 60, label: l }).catch(oops); }
  if (d.unwifi) { b.disabled = true; return home.secretly(S.id, 'unwifi', { name: d.unwifi }).catch(oops); } if (d.unreport) { dlg.close(); return act('unreport', { report: +d.unreport }); }
  if (d.timer) { const down = alerts()?.find(t => t[0] == d.timer)?.[3]; b.disabled = true; try { await home.act(S.id, 'untimer', { timer: +d.timer }); toast(down ? 'Timer stopped' : 'Alarm removed', v2() ? null : undone); } catch (x) { b.disabled = false; oops(x); } return; }
  if (d.drop) return admin({ do: 'drop', household: d.drop }, 'Removed'); if (d.move) return admin({ do: 'let_in', email: d.who, household: d.move }, 'Moved'); if (d.remove) return admin({ do: 'remove', email: d.remove }, 'Removed, and kept out'); if (d.unblock) return admin({ do: 'unblock', email: d.unblock }, 'They can log in again');
  if (d.join) return moves(b, { do: 'join', household: d.join }); if (d.decline) return ours({ do: 'decline', household: d.decline }); if (d.member) return ours({ do: 'remove', email: d.member }, 'Removed'); if (d.uninvite) return ours({ do: 'uninvite', email: d.uninvite });
  if (d.link) {
    const id = d.link, n = APPS[id][0]; if (home.apps.includes(id)) { busy(b, 'Disconnecting'); try { await ask('apps/disconnect', { app: id }); toast(`${n} disconnected`); } catch (x) { oops(x); } return dlg.close(); }
    busy(b, 'Connecting'); try { const { url } = await ask('apps/connect', { app: id }), to = new URL(url); if (to.protocol !== 'https:' && !me.local) throw new Problem('That did not work. Try again.'); remember({ id: S.id, first: S.first }); location.href = to.href; } catch (x) { dlg.close(); oops(x); }
  }
});
document.addEventListener('input', e => {
  const i = e.target, d = i.dataset;
  if (d.r) {
    const v = S.held[d.r] = +i.value; S.sliding = i; S.dimming = d.r === 'brightness'; i.parentNode.style.setProperty('--v', (v - i.min) / (100 - i.min) * 100); i.parentNode.classList.toggle('hi', v > 80); i.parentNode.classList.remove('none'); i.nextElementSibling.textContent = v + '%';
    if (d.r === 'volume' && V('muted')) save('muted', false); home.slide(S.id, d.r, v); feel({ view: d.r === 'volume' ? DIALVIEW : { ...VIEWS.character, yaw: 0 } }, 1300);
  }
  if (d.paint) home.slide(S.id, d.paint, i.value);
  if (i.form?.id === 'gptback' && /[?&]state=/.test(i.value) && /[?&](code|error)=/.test(i.value) && (e.inputType !== 'insertText' || e.data?.length > 1)) gptBack(i.form, i.value.trim());
  if (d.code) { const f = [...main.querySelectorAll('[data-code]')], v = i.value.replace(/[^a-z0-9]/gi, '').toUpperCase(); let at = +d.code; i.value = ''; [...v].forEach(c => { if (f[at]) f[at++].value = c; }); if (v) f[Math.min(at, 3)].focus(); pair(); }
});
document.addEventListener('change', e => { const { r, paint: p } = e.target.dataset; if (r) { S.sliding = null; setTimeout(() => { S.dimming = false; }, 1500); save(r, +e.target.value); refresh(); } if (p) { save(p, e.target.value); refresh(); } });
document.addEventListener('keydown', e => { const c = e.target.dataset?.code; if (e.key === 'Backspace' && c > 0 && !e.target.value) { const p = $(`[data-code="${c - 1}"]`); p.value = ''; p.focus(); e.preventDefault(); } if (e.key === 'Enter' && e.target.id === 'nm') (dlg.open ? DO.rename : DO.next)(); if (e.key === 'Enter' && e.target.id === 'me') DO.next(); if (e.key === 'Enter' && e.target.id === 'own') DO.owner(); if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.target.closest?.('#wishes')) { e.preventDefault(); e.target.form.requestSubmit(); } });
document.addEventListener('submit', async e => {
  e.preventDefault(); const f = e.target, i = $('input,textarea', f), v = i.value.trim(), b = $('button:not([type=button])', f);
  if (f.id === 'wishes') { i.blur(); try { await home.secretly(S.id, 'personal', { wishes: v }); toast(v ? 'Got it. It keeps that in mind.' : 'Cleared'); } catch (x) { oops(x); } return; }
  if (f.id === 'timer') { const at = Date.parse(f.at.value) / 1000; dlg.close(); return home.secretly(S.id, 'timer', { at, label: v }).catch(oops); }
  if (f.id === 'amount') { const n = Math.round(parseFloat(v.replace(/[$\s]/g, '').replace(',', '.')) * 100) / 100; if (!/^\$?\s*\d+([.,]\d+)?$/.test(v) || n < .5 || n > 1000) return hint('Type an amount from $0.50 to $1000.', 1, dlg); save('monthly_limit', n); show('account'); return refresh(); }
  if (!v) return i.focus(); if (f.id === 'gptback') return gptBack(f, v); if (f.id === 'ask') { i.value = ''; return question(v); }
  if (f.id === 'learn') { i.value = ''; return home.secretly(S.id, 'learn', { text: v }).catch(x => { i.value = v; oops(x); }); }
  if (f.id === 'wifi') { const w = $('[type=password]', f); try { await home.secretly(S.id, 'wifi', { name: v, password: w.value }); i.value = w.value = ''; toast('Added. It joins when that network is near.'); } catch (x) { oops(x); } return; }
  if (f.id === 'email') { busy(b, 'Sending'); S.email = v; try { S.local = (await ask('login', { email: v, proof: await proven() })).code || ''; S.step = 'mail'; setup(); } catch (x) { setup(1); hint(x.message, 1); } return; }
  if (f.id === 'code') { busy(b, 'One moment'); try { await ask('login/check', { email: S.email, code: v }); await start(); } catch (x) { setup(1); hint(x.message, 1); } return; }
  if (f.id === 'invite') { i.value = ''; return ours({ do: 'invite', email: v }, 'Invited. Tell them to log in here.'); } if (f.id === 'housename') return ours({ do: 'rename', name: v });
  if (f.id === 'house') { i.value = ''; return admin({ do: 'house', name: v }, 'Household added'); } if (f.dataset.let) { i.value = ''; return admin({ do: 'let_in', email: v, household: f.dataset.let }, 'Added'); }
  dlg.close(); home.secretly(S.id, 'say', { text: v }).catch(oops);
});
/** Ask something from the page. The answer comes in the conversation, and out loud if you like. */
async function question(text) {
  const id = S.id, request = ++S.question, token = `${Date.now()}:${request}`, heard = aloud(), seen = Math.max(0, ...say().map(e => e[0]));
  S.asked = text; if (S.page !== 'chat') location.hash = 'chat'; else refresh(); main.scrollTop = 1e6;
  try { await home.secretly(id, 'ask', { text, aloud: heard, token }); } catch (x) {
    if (S.id === id && S.question === request && S.asked === text) { S.asked = ''; refresh(); oops(x); }
    return;
  }
  // Match this request's token, never an older identical line or a reset line ID.
  const end = Date.now() + 8e3;
  (function waiting() {
    if (S.id !== id || S.question !== request || S.asked !== text) return;
    // V2 echoes the request token; a board that does not still counts once a
    // line newer than anything seen at ask time carries the same words.
    const echoed = say().some(([k, who, t, echo]) => who === 'you' && t === text && (echo === token || typeof echo !== 'string' && k > seen));
    if (Date.now() > end || echoed) { S.asked = ''; return refresh(); }
    setTimeout(waiting, 300);
  })();
}
// Only headings, lists and bold. Everything else in a report is text.
const rich = t => esc(t).split(/\n{2,}|\n(?=#|[-*] |\d+\. )/).map(p => p.trim()).filter(Boolean).map(p => { const h = /^#+ (.*)/.exec(p), l = /^(?:[-*]|\d+\.) (.*)/s.exec(p), b = (h || l)?.[1] || p, x = b.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1'); return h ? `<h3>${x}</h3>` : l ? `<p class="li">${x}</p>` : `<p>${x}</p>`; }).join('');
async function report(id) {
  try {
    const { x } = await home.act(S.id, 'report', { report: id }), r = await home.unseal(S.id, x), links = r.sources.filter(([, u]) => /^https:\/\//.test(u));
    dlg.dataset.live = ''; dlg.innerHTML = D(esc(r.title), ago(r.at * 1000), `<div class="report">${rich(r.text)}${links.length ? `<h3>Sources</h3>${links.map(([t, u]) => `<p class="li"><a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t)}</a></p>`).join('')}` : ''}</div>`, `<button class="btn q" data-unreport="${id}">Remove</button><button class="btn" data-do="close">Done</button>`); if (!dlg.open) dlg.showModal(); $('[data-do=close]', dlg).focus({ preventScroll: true }); dlg.scrollTop = 0;
  } catch (e) { oops(e); }
}
let rest; document.addEventListener('pointermove', e => { if (e.pointerType === 'touch') return; const r = $('#view').getBoundingClientRect(), x = (e.clientX - r.x - r.width / 2) / innerWidth, y = (e.clientY - r.y - r.height * .4) / innerHeight, c = v => Math.max(-1, Math.min(1, v)); face.follow = { x: c(x * 2.4), y: c(y * 2) }; if (model) { model.tilt = { x: c(x * 1.6), y: c(y * 1.6) }; model.dirty = Math.max(model.dirty, 2); } clearTimeout(rest); rest = setTimeout(() => face.follow = { x: 0, y: 0 }, 2500); });
setInterval(() => document.querySelectorAll('[data-end]').forEach(e => { e.textContent = left(+e.dataset.end); }), 1000); setInterval(() => { if (home && away()) stage(); }, 30e3);
addEventListener('hashchange', () => { const h = location.hash.slice(1); if (PAGES[h] && !S.first) go(h); }); dark.addEventListener('change', () => { shade = ''; stage(); });

function changed(kind, id, news) {
  if (kind === 'refused') toast(esc(news.no)); if (kind === 'left' && id === S.id) { S.id = null; toast('It’s wiped, and ready for someone else'); if (dlg.open) dlg.close(); }
  // Just logged in: the setup or the dashboard, without a flash of the other one in between.
  if (S.step === 'mail' && home.ready) { if (!home.yampers.size) return begin(); if (!Y()) choose(home.yampers.keys().next().value); return finish(); }
  if (!Y() && !(S.first && ALONE.includes(S.step))) { const next = home.yampers.keys().next().value; if (next) { choose(next); if (!S.first) return go(S.page); } else if (home.ready) return begin(); }
  if (S.first && ALONE.includes(S.step)) return stage(); if (Y() && !S.first && main.classList.contains('sk') && !MORE.includes(S.page)) return go(S.page); refresh();
}
/** After logging in, or when someone was still logged in. */
async function start() {
  try { me = await ask('me'); } catch (e) { if (e.status === 401) { S.step = 'email'; return setup(); } hint(e.message, 1); return setTimeout(start, 5000); }
  const { pathname, searchParams, hash } = new URL(location.href), page = hash.slice(1); const entering = S.step === 'mail'; S.page = PAGES[page] ? page : 'home'; if (!entering) { S.first = false; S.step = ''; }
  if (!pathname.startsWith('/back/')) { if (pathname !== '/') history.replaceState(null, '', '/' + hash); if (!entering) go(S.page); } home?.stop(); home = new Home(changed);
  if (pathname.startsWith('/back/')) { history.replaceState(null, '', '/#connect'); await soon(() => home.ready).catch(() => { }); cameBack(pathname, searchParams); }
  if (globalThis.yamper) globalThis.yamper.home = home;
}
$('#tabs').insertAdjacentHTML('beforeend', TABS.map(t => `<button data-tab="${t[0]}">${I(t[2])}${t[1]}</button>`).join('')); globalThis.yamper = { S, face, home, model }; start();
/** Drawing the model without a graphics card would block this page for many seconds. */
function graphics() {
  const gl = document.createElement('canvas').getContext('webgl2', { failIfMajorPerformanceCaveat: true }), info = gl?.getExtension('WEBGL_debug_renderer_info'), by = gl && String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
  gl?.getExtension('WEBGL_lose_context')?.loseContext(); if (!gl || /swiftshader|llvmpipe|softpipe|basic render|software/i.test(by)) throw new Error('no graphics card');
}
Promise.resolve().then(graphics).then(() => import('./model.js')).then(({ Model }) => {
  model = new Model($('#view'), face, { body: real('case_color'), dial: real('dial_color') }); globalThis.yamper.model = model; shade = '';
  let last = 0; model.onpoke = () => { if (!home || away() || S.first || Date.now() - last < 2500) return; last = Date.now(); model.jump(); act('pet').catch(() => { /* the board can refuse while a menu is open */ }); };
}).catch(() => { const v = $('#view'); v.replaceChildren(...face.canvases); v.classList.add('flat'); const t0 = performance.now(); setInterval(() => face.frame((performance.now() - t0) / 1000), 50); }).finally(() => { $('#boot').classList.add('gone'); stage(); });
