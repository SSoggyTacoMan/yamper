# Yamper roadmap: make it a real companion, not a demo

Owner direction 2026-12-25: Yamper is nowhere near done. There is a lot left to build
software-side; do not stop at "software work without a Pi is finished". Use
`docs/RESEARCH.md` (Firecrawl research notes) and check boxes as things land. Hardware
verification stays in `docs/OWNER_TASKS.md`.

Legend: `[ ]` open, `[~]` partly done, `[x]` done on software/simulation (not Pi-verified).

## 0. Cleanups and guardrails

- [ ] Keep the existing uncommitted session work intact; review/fix it and keep tests green
  on Python 3.11 + 3.13.
- [ ] Delete/retire the outdated `systemd/yamper.service` once the owner confirms; leave
  the `software/systemd/yamper.service` as the only installable unit.
- [ ] Decide safe defaults for the owner's open questions (open hotspot warning, idle
  shutdown, root service) without silently deleting hardware files; document them.
- [ ] Ensure every new feature has: config in `config.py` / `.env.example`, simulation
  support, tests, and docs.

## 1. Personality, memory and conversation

- [ ] **Yamper persona**: one clear character (cheerful little robot pup, warm/curious,
  short spoken replies, playful but not cringe). Central system prompt + tone rules;
  configurable name/owner name; never speak essays for voice responses.
- [ ] **Persistent local memory** (SQLite or JSON in the state dir): owner name, likes,
  important facts, last topics, interaction count/first-meet date; dedupe/limits; "remember
  that …", "what do you remember?", "forget that", "forget everything". Atomic writes,
  backward compatible, privacy-safe, exported/deleted from setup portal.
- [ ] **Multi-turn follow-up**: after a reply keep the mic open for a configurable window
  (e.g. 10 s) or double-press to follow up without re-pressing; button press during
  speaking/thinking interrupts/barges in; "stop", "say that again", "never mind".
- [ ] **Conversation context**: rolling short-term messages/summary with token cap and
  timeout; reset on long idle; keep system prompt/persona bounded on Pi memory.
- [ ] **Mood/relationship state**: simple persisted mood/energy (happy, sleepy, excited,
  grumpy) affected by charging, time of day, battery, interactions; used in greetings,
  eyes and prompt hints. Keep it light and testable.
- [ ] **Local skills / commands (no LLM round-trip when possible)**: time/date, battery
  percent, charging, WiFi status, volume up/down/mute, brightness, sleep, shutdown,
  reboot, "what can you do", timer/reminder/alarm, repeat, stop, joke/story, coin flip,
  dice. Each has instant speech/eyes and falls back to LLM for everything else.
- [ ] **Timers/reminders**: voice-set timer ("set a timer for 5 minutes"), persistent
  countdown, visible eyes state, alarm sound + spoken ring, cancel; survives screen sleep;
  show remaining time on request. Alarms/reminders can persist across reboot.
- [ ] **Offline/degraded replies**: no WiFi, provider down, no API key, rate limit,
  timeout — distinct eye states, spoken one-liners, no retry storms; cached greeting and
  common local replies still work.

## 2. Voice pipeline quality

- [ ] **Streaming TTS**: start playing the first sentence while later sentences generate;
  cancel playback immediately on interrupt; cache repeated phrases/greetings to disk or
  memory; prewarm connections.
- [ ] **Faster capture**: auto-stop on silence (VAD) + hard max-duration; press-to-toggle
  option vs hold-to-talk; clear listen-start/stop earcons; never record longer than needed.
- [ ] **Provider robustness**: per-service provider selection clarified; validate/trim keys
  and model names; failover order; timeouts; better error taxonomy; test with fakes for
  every failure.
- [ ] **Voice options**: configurable TTS voice/rate/volume where provider supports it;
  volume normalization; avoid clipping on MAX98357A; speaker test from setup portal.
- [ ] **Wake word evaluation (optional, evidence first)**: benchmark lightweight wake-word
  options (OpenWakeWord / Porcupine / DaVoice etc.) CPU/RAM/false-positive rate on
  Pi Zero 2 W notes or a local benchmark; build only if it fits; keep push-to-talk default.
- [ ] **Latency budget**: instrument STT/LLM/TTS/playback timings in logs (privacy safe),
  add `docs/PERFORMANCE.md` targets, demo timing in simulate mode; report Pi numbers only
  when actually measured.
- [ ] **Echo/feedback**: avoid Yamper transcribing its own speaker while following up;
  simple playback-aware mute/debounce for follow-up capture.

## 3. Eyes, display and sound identity

- [ ] **Eye animation engine**: blink schedule, breathing, gaze saccades, squint, look
  left/right/up/down, happy/star, sad, angry, sleepy, thinking, listening, speaking,
  charging, low-battery, wifi-error, error, sleep, boot. Smooth transitions with a shared
  motion model; frame-rate budget; fall back to static safely.
- [ ] **Idle life**: random idle glances/blinks/ear twitch; look alive at rest; dim/turn
  OLEDs off after idle sleep; wake on button/charging change; burn-in friendly.
- [ ] **Boot/shutdown/sleep/wake animations** and charging animation (e.g. rising battery
  eyes), battery percentage display on request, low-battery pulse.
- [ ] **Sound vocabulary (synthesized or tiny bundled WAVs)**: boot chime, listen start/
  stop, thinking tick, success, error, low battery, timer ring, sleep, wake, volume
  feedback. Respect mute/volume; no external assets required.
- [ ] **Button LED patterns** (on only while recording; slow pulse for thinking/charging,
  etc.) with existing safety rule that LED is unmistakable while recording.
- [ ] **Two eyes sync**: keep both SSD1306 displays synchronized (same frame, mirrored or
  expressive pairs), handle one missing display gracefully.

## 4. Setup portal and control surface

- [ ] **Mobile-first setup portal redesign**: clear status (WiFi, API keys, battery,
  version, uptime, memory/CPU), WiFi scan/connect, API key test, TTS/volume/voice test,
  eye test, button test, timezone/clock, owner name, personality toggles, memory viewer/
  clear, idle sleep settings, factory reset.
- [ ] **Hotspot security**: `WIFI_SETUP_AP_PASSWORD` support surfaced in docs/portal;
  warning when open; optional captive portal improvements; recovery when router returns.
- [ ] **OTA updates / versioning**: show version in portal and boot log; update check;
  safe pull/update + restart with rollback; changelog; offline safe; never break current
  `systemd` preflight.
- [ ] **Diagnostics**: `--doctor` / self-test that checks Python deps, audio devices, I2C
  OLEDs, battery, network, API key without needing full run; export redacted support bundle
  from portal; clear health/diagnostics.
- [ ] **Stats**: uptime, conversation count, last error, battery trend; privacy-safe.

## 5. Power and device reliability

- [ ] **Idle sleep**: OLED dim/off + eyes paused after configurable idle; any button press
  wakes with cute animation; optional idle shutdown (owner setting, default off) with
  warning/countdown and cancel by button.
- [ ] **Power polish**: charging/low/critical visuals and speech; retry failed critical
  shutdown as already fixed; graceful SIGTERM shutdown animation; `systemd` watchdog/
  restart hardening; tmpfs cleanup; log rotation.
- [ ] **Boot-time measurement** tool + record real Pi numbers later; boot chime/animation
  budget; no network-blocking before eyes appear.
- [ ] **Resource safety**: memory/CPU guardrails on Pi Zero 2 W (cap context size, audio
  buffers, caches; clean temp files; detect low disk).

## 6. Engineering and simulation

- [ ] **Rich simulate mode**: terminal chat (`--simulate` can type prompts), scripted audio
  fixtures, fake hardware, fake providers for latency/errors/battery/wifi; render eye frames
  to PNG for review; deterministic time.
- [ ] **Tests**: every new module/edge state; state-machine tests for follow-up, timers,
  sleep, memory, OTA, portal routes; privacy/log-redaction tests extend to new fields.
- [ ] **Quality gates**: ruff/format/type checks, CI Python 3.11 + 3.13, coverage for new
  code, docs updated (`README`, `SOFTWARE_SETUP`, `OWNER_TASKS`, `ROADMAP`).
- [ ] **Review + commit policy**: commit locally per coherent chunk (no push unless asked),
  keep history clean and report changed files/tests; never claim Pi/hardware verified.
