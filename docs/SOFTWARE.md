# How the software works

Python 3.11 or newer. One process, one main loop.

## Modules in `software/yamper`

| Module | Job |
|---|---|
| `robot` | The main loop: button, dial, battery, timers, sleep, eyes at rest. Everything else hangs under it |
| `conversation` | One conversation: listen, think, speak, listen again |
| `skills` | Sentences that the robot answers itself |
| `voice`, `sounds`, `dsp` | Speaking, sound effects, and working with samples |
| `providers`, `errors` | The AI services, what can go wrong, and what Yamper says then |
| `persona`, `memory`, `mood`, `history`, `reply_text` | Who it is and what it knows |
| `timers`, `stats`, `settings`, `state` | Things that survive a power cut, stored in `/var/lib/yamper` |
| `face`, `eyes`, `light` | What the eyes and the button light show |
| `wake` | Listening for the wake word |
| `dial`, `menu` | What someone does with the dial, and the menu behind a long press |
| `link`, `sealed` | The one connection with the website, and what the server must not read |
| `openrouter`, `apps` | The login and the monthly limit, and looking in the apps of the household |
| `toolbox` | What the model may let Yamper do itself: search, research, timers, alarms and remembering |
| `network`, `wifi` | When to open the hotspot, and the commands for it |
| `portal`, `web/` | The WiFi page that phones open by themselves |
| `update` | Updates that undo themselves |
| `battery`, `power`, `service`, `resources`, `boot` | PiSugar, turning off, systemd, memory and temperature |
| `hardware` | The real parts and the fake ones for tests |
| `simulate`, `simulate_site`, `simulate_window`, `diagnostics`, `preflight` | Trying it on a laptop, checking a robot, and checking the settings before a start |

## Rules in the code

- **The main loop never waits long.** Slow things run in another thread while the loop watches the button. systemd restarts Yamper when the loop is silent for a minute.
- **A steady button light means recording**, and nothing else. All other signals are short blinks. Whenever the microphone is open for the wake word, the light blinks every two seconds, also when light effects are off.
- **The button always wins.** A press stops thinking, speaking and alarms. Holding it for 10 seconds always turns Yamper off, also when the microphone or the internet is broken.
- **A recording without speech is thrown away** on the robot. Nothing is sent.
- **No conversation in logs, crash reports or statistics.** Only `DEBUG_LOG_TRANSCRIPTS=1` changes that.
- **Text on the eyes is at least 2.5 mm high**, on at most two short lines. A test measures every screen.
- **The website is a guest.** Yamper opens the connection, and nothing waits for it. See [WEBSITE.md](WEBSITE.md).
- **Files are written completely or not at all**, because the power can go at any moment.
- **Every failure has its own sentence.** They are spoken once and stored as sound, so they also work offline.

## Updates

Open Settings → Updates and choose **Look now**. Yamper checks its configured Git remote and branch (normally GitHub, `SSoggyTacoMan/yamper` on `main`). It offers an update when the branch tip changes files under `software/` other than Markdown. It shows up to five relevant commits. Documentation-only and website-only pushes leave the robot on its current checkout. The website has its own [deployment process](WEBSITE.md#putting-it-online).

Between 3 and 5 at night, while charging and idle for half an hour, Yamper checks for a firmware update. **Update now** runs the same check immediately. When firmware changes, Yamper fast-forwards to the fetched tip, installs any updated dependencies, verifies that the code loads, and restarts. If the new software keeps crashing on startup, Yamper returns to the previous version and waits until the firmware changes again. Yamper also checks GitHub every six hours for the dashboard. Keep the checkout clean and use a trusted remote. The self-test says when `install.sh` needs to run again.

## Try things on a laptop

```bash
cd software
python -m yamper --simulate                    # type to it; :help shows all commands
python -m yamper --simulate --site URL         # connected to the website, see docs/WEBSITE.md
cd ../site && npm run sim                      # looks, listens and talks for real, see docs/WEBSITE.md
python -m yamper --simulate --real-ai          # with your real key, microphone and speaker
python -m yamper --simulate --script day.json  # play a list of turns
python -m yamper --render-face faces/          # every face as a PNG
python -m yamper --doctor                      # check this computer
```

A script is a list of turns. `--fixed-time` makes the clock start at a moment of your choice, and then the result is always the same:

```json
[
  {"user": "what time is it"},
  {"user": "why is the sky blue", "reply": "[curious] Because blue light bounces around."},
  {"user": "tell me more", "error": "timeout"},
  {"audio": true, "transcript": "what day is it"}
]
```

## Before you commit

```bash
pip install -r software/requirements.txt -r software/requirements-dev.txt
ruff check software hardware && ruff format --check software hardware
mypy
pytest --cov=yamper
```

For the website, in `site`: `npm run check` and `npm run check:browser`.

CI does the same on Python 3.11, 3.12 and 3.13, and checks the case and the server of the website. The browser check needs a graphics card, so run that one yourself.

## Decisions

| Question | Decision | Why |
|---|---|---|
| Wake word, so that you need no button? | A setting, off by default, and only while charging | See below |
| Turn off by itself when nobody uses it? | It can, but it is off. `IDLE_SHUTDOWN_MINUTES` in `software/.env` | You have to walk to the robot to turn it on again. Until then it sleeps after 5 minutes with its eyes off |
| Password on the setup hotspot? | Optional | The eyes show it. Without one, someone nearby could read the WiFi password that you type in |

## Wake word

Choose it on the website under **Settings**, or in the menu of the dial. Say it, wait for the sound, and then talk.

- **Only while charging.** On battery it would cost hours, and an open microphone should be something you chose. It also closes without internet, when the Pi is hotter than 75 °C, and while Yamper talks. Without a PiSugar, Yamper does not know that it is charging, so it never listens.
- **Nothing leaves the robot** before the wake word. Sound goes through the model in pieces of a tenth of a second and is gone.
- **"Hey Yamper"** is spotted by [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), with a model of 6 MB that is part of Yamper. The model does not know the word, so `software/yamper/models/hey_yamper/keywords.txt` lists the ways in which it writes the name.
- **"Hey Jarvis", "Okay Nabu", "Hey Mycroft" and "Alexa"** come from [microWakeWord](https://github.com/OHF-Voice/micro-wake-word), which Home Assistant uses too. They need much less of the processor. Choose one of these when "Hey Yamper" makes the Pi too hot or too slow.
- **Your own phrase** can be trained with the microWakeWord project. Put its `.json` and `.tflite` file in `/var/lib/yamper/wake` and put `WAKE_WORD=custom` in `software/.env`.

Measured on a laptop with computer voices, not with people and not on a Pi:

| | "Hey Yamper" | "Hey Jarvis" |
|---|---|---|
| Heard, 60 voices that were not used to choose the spellings | 97 of 120 | 96 of 120 |
| Heard, 28 voices that were used for that, some very robotic | 44 of 56 | 35 of 56 |
| False alarms in sentences made to sound alike, such as "Hey Jasper" | 4 of 223 | not measured |
| False alarms while people read aloud | 1 in 2.0 hours | 0 in half an hour |
| Processor, per second of sound | 0.02 to 0.04 s | 0.004 s |
| Extra memory | about 60 MB | about 10 MB |

The model of "Hey Jarvis" was trained with the same kind of voices as in the first row, so there it may look better than it is. The Pi is many times slower than this laptop. How much it really takes, and how well it hears your family, is in [OWNER_TASKS.md](OWNER_TASKS.md).
