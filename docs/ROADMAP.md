# Yamper roadmap: make it a real companion, not a demo

Owner direction 2026-12-25: Yamper is nowhere near done. There is a lot left to build
software-side; do not stop at "software work without a Pi is finished". Use
`docs/RESEARCH.md` (Firecrawl research notes) and check boxes as things land. Hardware
verification stays in `docs/OWNER_TASKS.md`.

See the [V2 plan](V2_PLAN.md) for the ESP32-S3 and `a1` prototype, and the [V1 buying guide](V1_BUYING_GUIDE.md) for the Netherlands parts list.

**Status 26 December 2026:** everything that can be done on a computer is done. What is left needs the
printer, the real parts, an API key or a decision: `docs/OWNER_TASKS.md`.

Legend: `[ ]` open, `[~]` partly done, `[x]` done on software/simulation (not Pi-verified).

## 0. Cleanups and guardrails

- [x] Keep the existing uncommitted session work intact; review/fix it and keep tests green
  on Python 3.11 + 3.13.
- [x] Delete/retire the outdated `systemd/yamper.service` once the owner confirms; leave
  the `software/systemd/yamper.service` as the only installable unit.
  *Deleted on 26 December 2026, with the owner's yes.*
- [x] Decide safe defaults for the owner's open questions (open hotspot warning, idle
  shutdown, root service) without silently deleting hardware files; document them.
  *See "Decisions" in `docs/SOFTWARE.md`.*
- [x] Ensure every new feature has: config in `config.py` / `.env.example`, simulation
  support, tests, and docs.

## 1. Personality, memory and conversation

- [x] **Yamper persona**: one clear character (cheerful little robot pup, warm/curious,
  short spoken replies, playful but not cringe). Central system prompt + tone rules;
  configurable name/owner name; never speak essays for voice responses.
- [x] **Persistent local memory** (SQLite or JSON in the state dir): owner name, likes,
  important facts, last topics, interaction count/first-meet date; dedupe/limits; "remember
  that …", "what do you remember?", "forget that", "forget everything". Atomic writes,
  backward compatible, privacy-safe, exported/deleted from setup portal.
- [x] **Multi-turn follow-up**: after a reply keep the mic open for a configurable window
  (e.g. 10 s) or double-press to follow up without re-pressing; button press during
  speaking/thinking interrupts/barges in; "stop", "say that again", "never mind".
- [x] **Conversation context**: rolling short-term messages/summary with token cap and
  timeout; reset on long idle; keep system prompt/persona bounded on Pi memory.
  *A rolling window with limits; old turns are dropped, not summarised.*
- [x] **Mood/relationship state**: simple persisted mood/energy (happy, sleepy, excited,
  grumpy) affected by charging, time of day, battery, interactions; used in greetings,
  eyes and prompt hints. Keep it light and testable.
- [x] **Local skills / commands (no LLM round-trip when possible)**: time/date, battery
  percent, charging, WiFi status, volume up/down/mute, brightness, sleep, shutdown,
  reboot, "what can you do", timer/reminder/alarm, repeat, stop, joke/story, coin flip,
  dice. Each has instant speech/eyes and falls back to LLM for everything else.
- [x] **Timers/reminders**: voice-set timer ("set a timer for 5 minutes"), persistent
  countdown, visible eyes state, alarm sound + spoken ring, cancel; survives screen sleep;
  show remaining time on request. Alarms/reminders can persist across reboot.
- [x] **Offline/degraded replies**: no WiFi, provider down, no API key, rate limit,
  timeout — distinct eye states, spoken one-liners, no retry storms; cached greeting and
  common local replies still work.

## 2. Voice pipeline quality

- [x] **Streaming TTS**: start playing the first sentence while later sentences generate;
  cancel playback immediately on interrupt; cache repeated phrases/greetings to disk or
  memory; prewarm connections.
- [x] **Faster capture**: auto-stop on silence (VAD) + hard max-duration; press-to-toggle
  option vs hold-to-talk; clear listen-start/stop earcons; never record longer than needed.
- [x] **Provider robustness**: per-service provider selection clarified; validate/trim keys
  and model names; failover order; timeouts; better error taxonomy; test with fakes for
  every failure.
- [x] **Voice options**: configurable TTS voice/rate/volume where provider supports it;
  volume normalization; avoid clipping on MAX98357A; speaker test from setup portal.
- [x] **Wake word evaluation (optional, evidence first)**: benchmark lightweight wake-word
  options (OpenWakeWord / Porcupine / DaVoice etc.) CPU/RAM/false-positive rate on
  Pi Zero 2 W notes or a local benchmark; build only if it fits; keep push-to-talk default.
  *Built as a setting, off by default and only while charging. Tried on a laptop, not on a Pi; see `docs/SOFTWARE.md`.*
- [~] **Latency budget**: instrument STT/LLM/TTS/playback timings in logs (privacy safe),
  add `docs/PERFORMANCE.md` targets, demo timing in simulate mode; report Pi numbers only
  when actually measured.
  *Timing and goals are in; the numbers need a Pi and a key.*
- [x] **Echo/feedback**: avoid Yamper transcribing its own speaker while following up;
  simple playback-aware mute/debounce for follow-up capture.
  *Real echo with this speaker and case still has to be heard.*

## 3. Eyes, display and sound identity

- [x] **Eye animation engine**: blink schedule, breathing, gaze saccades, squint, look
  left/right/up/down, happy/star, sad, angry, sleepy, thinking, listening, speaking,
  charging, low-battery, wifi-error, error, sleep, boot. Smooth transitions with a shared
  motion model; frame-rate budget; fall back to static safely.
- [x] **Idle life**: random idle glances/blinks/ear twitch; look alive at rest; dim/turn
  OLEDs off after idle sleep; wake on button/charging change; burn-in friendly.
- [x] **Boot/shutdown/sleep/wake animations** and charging animation (e.g. rising battery
  eyes), battery percentage display on request, low-battery pulse.
- [x] **Sound vocabulary (synthesized or tiny bundled WAVs)**: boot chime, listen start/
  stop, thinking tick, success, error, low battery, timer ring, sleep, wake, volume
  feedback. Respect mute/volume; no external assets required.
- [x] **Button LED patterns** (on only while recording; slow pulse for thinking/charging,
  etc.) with existing safety rule that LED is unmistakable while recording.
- [x] **Two eyes sync**: keep both SH1106 displays synchronized (same frame, mirrored or
  expressive pairs), handle one missing display gracefully.

## 4. Setup portal and control surface

- [x] **Mobile-first setup portal redesign**: clear status (WiFi, API keys, battery,
  version, uptime, memory/CPU), WiFi scan/connect, API key test, TTS/volume/voice test,
  eye test, button test, timezone/clock, owner name, personality toggles, memory viewer/
  clear, idle sleep settings, factory reset.
- [x] **Hotspot security**: `WIFI_SETUP_AP_PASSWORD` support surfaced in docs/portal;
  warning when open; optional captive portal improvements; recovery when router returns.
- [x] **OTA updates / versioning**: show version in portal and boot log; update check;
  safe pull/update + restart with rollback; changelog; offline safe; never break current
  `systemd` preflight.
  *Also undoes an update that keeps crashing.*
- [x] **Diagnostics**: `--doctor` / self-test that checks Python deps, audio devices, I2C
  OLEDs, battery, network, API key without needing full run; export redacted support bundle
  from portal; clear health/diagnostics.
- [x] **Stats**: uptime, conversation count, last error, battery trend; privacy-safe.

## 5. Power and device reliability

- [x] **Idle sleep**: OLED dim/off + eyes paused after configurable idle; any button press
  wakes with cute animation; optional idle shutdown (owner setting, default off) with
  warning/countdown and cancel by button.
- [x] **Power polish**: charging/low/critical visuals and speech; retry failed critical
  shutdown as already fixed; graceful SIGTERM shutdown animation; `systemd` watchdog/
  restart hardening; tmpfs cleanup; log rotation.
  *`install.sh` also makes the PiSugar power button turn off cleanly.*
- [~] **Boot-time measurement** tool + record real Pi numbers later; boot chime/animation
  budget; no network-blocking before eyes appear.
  *`YAMPER_BOOT` line is in; the numbers need a Pi.*
- [x] **Resource safety**: memory/CPU guardrails on Pi Zero 2 W (cap context size, audio
  buffers, caches; clean temp files; detect low disk).

## 6. Engineering and simulation

- [x] **Rich simulate mode**: terminal chat (`--simulate` can type prompts), scripted audio
  fixtures, fake hardware, fake providers for latency/errors/battery/wifi; render eye frames
  to PNG for review; deterministic time.
- [x] **Tests**: every new module/edge state; state-machine tests for follow-up, timers,
  sleep, memory, OTA, portal routes; privacy/log-redaction tests extend to new fields.
- [x] **Quality gates**: ruff/format/type checks, CI Python 3.11 + 3.13, coverage for new
  code, docs updated (`README`, `SOFTWARE_SETUP`, `OWNER_TASKS`, `ROADMAP`).
- [x] **Review + commit policy**: commit locally per coherent chunk (no push unless asked),
  keep history clean and report changed files/tests; never claim Pi/hardware verified.


### Robustness pass (27 December 2026)

Mistakes found by looking behind the boxes above. Each has a test in
`software/tests/test_robustness.py`. Checked on a computer only, not on a Pi.

- [x] **Memory**: learns only what someone says about themselves ("my sister thinks I like
  trains" is not that), a changed opinion replaces the old one, and facts are said back in
  correct English. A button press can no longer cancel "forget everything" after a yes.
- [x] **Voice**: the `<think>` text of some free models is not read aloud, an answer without
  words is explained instead of silent, and an answer that reuses the words of the question is
  not taken for an echo.
- [x] **Timers**: they ring when sound effects are off, and an alarm for the morning after the
  clocks change is on time when no timezone is set.
- [x] **Reliability**: damaged state files and a loose OLED wire during a reconnect do not stop
  Yamper or its eyes, reading the battery does not hold up the main loop, and lines copied from
  `.env.example` work.

## 7. Hardware, CAD, parts and product coherence (owner 2026-12-26)

Owner: Yamper is currently half-baked and pieced together — it was mostly about the 3D
model/parts + actually good firmware that matches. Make the physical product and software
one coherent thing. Real printing/Pi verification stays on Maaren's hardware tasks.

- [x] **Full CAD audit vs real parts**: read `hardware/cad` (scad/step/stl/print-plates),
  `hardware/docs/*`, `docs/BOM.md`, `docs/WIRING.md`, `README.md` known-fits list. Check
  front shell, both OLEDs, speaker thickness, MAX98357A board size, INMP441, 16 mm button
  rear depth, PiSugar 3 button location, PCB/mounting posts, screw bosses, cable routing,
  tolerances/clearances, wall thickness, print orientation/supports and assembly order.
  *Findings: `hardware/docs/DESIGN.md`. The original prototype could not be charged or turned on without opening it.*
- [x] **Make CAD/BOM/wiring/assembly docs match each other**: every printed part maps to a
  BOM row and assembly step; no ghost parts, no outdated dimensions; document dimensions
  and design rules; regenerate/verify STL/STEP from the source SCAD (OpenSCAD headless
  render/export if available) and check for manifold/printability issues offline.
  *`software/tests/test_product.py` fails when they differ.*
- [x] **Design a proper coherent enclosure/product**, not just patched geometry: clean
  industrial design language (chamfers, seams, OLED bezel, speaker/mic grille/porting,
  button feel, PiSugar access/charging port, serviceability, screws, cable strain relief,
  stand/weight/stability); keep it printable on an FDM printer and avoid supports where
  possible.
  *Yamper V1, checked by computer only. The fit test print is next.*
- [x] **Firmware/software ↔ hardware coherence**: pin map, ALSA/I2S, OLED addresses,
  LED/button wiring, PiSugar thresholds/commands, audio levels, power path and docs all
  agree; self-test/hardware probes reflect the physical build; setup docs reflect the real
  enclosure/assembly.
- [~] **Product polish + photos/diagrams**: update assembly/printing/BOM/wiring docs and
  diagrams; provide print plates and a clear first-print-fit procedure; list exactly what
  Maaren must print/measure on the real Pi. Do not mark hardware tasks done without real
  testing.
  *Pictures are renders; photos need a printed one.*


## 8. Website, dial and one coherent whole (26 December 2026)

- [x] **A real website** instead of the design with pretend data: everything on it is what a
  Yamper reports, a change waits until Yamper confirms it. *Online since 27 December 2026; `docs/WEBSITE.md`.*
- [x] **Households and pairing**: login by mail, everyone manages their own household, a code that works
  once, and a Yamper that must be given away before someone else can have it.
- [x] **A small dial** with a spoken menu that needs no internet, in the case, wiring and guides.
- [x] **WiFi setup without a sticker or QR code**, and text on the eyes of at least 2.5 mm.
- [x] **OpenRouter login and a monthly limit**, and apps that can only read or add.
- [~] **Tried with real accounts and on a real Pi.** *Only with stand-ins and simulated Yampers.*


## 9. A personal assistant to take along or to dock (27 December 2026)

- [x] **A character for the model** that talks like a sharp, warm friend, with your own
  instructions on top.
- [x] **Web search and research reports**, within the monthly limit.
- [x] **Your own ChatGPT Plus or Pro as the brain**, next to OpenRouter. *Only tried with a
  stand-in, not with a real account.*
- [x] **Thinking longer when it helps**: a hard question goes to a smarter model, or gets more
  thinking. *Only tried with a stand-in; whether the model hands over the right questions, and
  how long that takes, needs real conversations.*
- [x] **More personal tools**: Google Drive, GitHub, Linear and Spotify next to the first five.
  Still nothing that can send, change or delete.
- [x] **More faces** for what you do and what the AI does.
- [x] **A dock**, and different behaviour in the dock and on the go.
- [x] **An easier setup**: one question at a time from the first power-on, eyes and a voice that say
  what happens to the WiFi, and pairing with a press on the dial. *Simulated only.*
- [x] **A dashboard**: chat, timers, research and every setting, and a setup in which Yamper asks.
- [~] **Tried with real accounts and on a real Pi.** *Only with stand-ins and simulated Yampers.*
