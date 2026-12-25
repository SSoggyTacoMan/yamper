# Yamper Software Setup Guide

Complete step-by-step instructions for setting up Yamper on a fresh Raspberry Pi Zero 2 WH.

No desktop environment, no HDMI, no keyboard required after initial setup.

---

## 1. Flash the SD card

1. Download and install **Raspberry Pi Imager** on your computer.
2. Insert your microSD card (32 GB or larger).
3. Open Raspberry Pi Imager and choose:
   - **Device:** Raspberry Pi Zero 2 W
   - **OS:** Raspberry Pi OS Lite (64-bit)
   - **Storage:** your SD card
4. Click the **gear icon** (⚙️) or "Edit Settings" before writing:
   - ✅ Set hostname: `yamper`
   - ✅ Enable SSH → Use password authentication
   - ✅ Set username: `pi` and a password you'll remember
   - ✅ Configure wireless LAN → enter your WiFi name and password
   - ✅ Set locale and timezone
5. Click **Write** and wait for it to finish.

## 2. First boot

1. Insert the SD card into the Pi and power it on.
2. Wait about 60–90 seconds for the first boot.
3. From your computer, connect via SSH:

```bash
ssh pi@yamper.local
```

> If `yamper.local` doesn't work, find the Pi's IP address in your router's admin page and use `ssh pi@<IP>`.

4. Update the system:

```bash
sudo apt update && sudo apt upgrade -y
```

## 3. Enable I2C (for the OLED eyes)

```bash
sudo raspi-config
```

Navigate to: **Interface Options → I2C → Enable → Finish**

Verify I2C is working:

```bash
sudo apt install -y i2c-tools
i2cdetect -y 1
```

You should see both `3c` and `3d` in the grid. These are your OLED displays. A PiSugar 3 adds its own addresses (`57` and `68`).

> **Important (OLED Address Conflict):** Yamper uses two OLED screens on the same I2C bus. To prevent conflicts, they MUST have different addresses (`0x3C` and `0x3D`). Most screens default to `0x3C`. You will likely need to move the resistor on the back of one screen from `0x78` to `0x7A` (which maps to `0x3D`).

## 4. Enable I2S audio (for mic and speaker)

Edit the boot configuration:

```bash
sudo nano /boot/firmware/config.txt
```

> **Note:** On older Raspberry Pi OS versions, the file might be at `/boot/config.txt` instead.

Add these lines at the bottom:

```ini
# I2S audio for INMP441 mic and MAX98357A amp
dtoverlay=googlevoicehat-soundcard
```

> This overlay also takes GPIO 16, so leave that pin unconnected. Do not switch to `hifiberry-dac`: it is playback only, so the microphone would not work.

Save and reboot:

```bash
sudo reboot
```

After reboot, SSH in again and check:

```bash
arecord -l
aplay -l
```

Both lists should contain the card `sndrpigooglevoi`. HDMI may be listed as well. Step 6 makes the voiceHAT card the default device.

> **Leave `MIC_DEVICE_INDEX` and `SPEAKER_DEVICE_INDEX` unset.** The voiceHAT driver only accepts 48 kHz stereo, and only the default device from step 6 converts Yamper's audio to that. The numbers are also **not** the card numbers from `arecord -l` / `aplay -l`. If you really need them, use the ones from `python3 -c "import sounddevice as sd; print(sd.query_devices())"` inside the venv.

## 5. Install system dependencies

```bash
sudo apt install -y \
  python3-pip \
  python3-venv \
  python3-dev \
  libopenblas-dev \
  libasound2-dev \
  portaudio19-dev \
  ffmpeg \
  flac \
  dnsmasq-base \
  git
```

`flac` is needed by the free speech recognition (it has no bundled encoder for the Pi), and `dnsmasq-base` gives phones an address on the setup hotspot.

## 6. Clone the project

```bash
cd ~
git clone https://github.com/SSoggyTacoMan/yamper.git
cd yamper/software
```

> Replace `SSoggyTacoMan` with your actual GitHub username if you forked the repository.

Make the I2S card the default audio device, then test it. Speak during the recording:

```bash
sudo cp ~/yamper/software/alsa/asound.conf /etc/asound.conf
arecord -f S16_LE -r 16000 -c 1 -d 3 /tmp/mic.wav && aplay /tmp/mic.wav; rm -f /tmp/mic.wav
```

## 7. Create a Python virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

From now on, always activate the venv before running Yamper commands:

```bash
source ~/yamper/software/.venv/bin/activate
```

## 8. Install Python packages

```bash
pip install -r requirements.txt -r requirements-hw.txt
```

`requirements.txt` contains the runtime dependencies (OpenAI client, Pillow, sounddevice, numpy, python-dotenv, pydub, SpeechRecognition, gTTS). `requirements-hw.txt` adds the Pi-only packages (`luma.oled`, `RPi.GPIO`, `smbus2`). On a laptop/simulation machine, install only `requirements.txt` (and `requirements-dev.txt` for pytest/ruff).

> **Note:** On the Pi Zero 2 W this may take 5–10 minutes. Be patient.

## 9. Set up your environment file

The one canonical runtime environment file is `software/.env` (ignored by git). Copy the template `software/.env.example` to it and fill in the keys for the providers you use:

```bash
cp .env.example .env
nano .env
```

`config.py` loads `software/.env` automatically. Replace the placeholder keys (for example `sk-your-key-here`) with real values. The app fails fast at startup with a clear message if the key required by the selected provider is missing or still a placeholder. Save and exit (`Ctrl+X`, then `Y`, then `Enter`).

> Get OpenAI keys at https://platform.openai.com/api-keys, OpenRouter keys at https://openrouter.ai/keys, and the free Hack Club proxy key at https://ai.hackclub.com/dashboard.

## 10. Test the hardware

Run each test one at a time to verify your wiring. If the service from step 12 is already running, stop it first (`sudo systemctl stop yamper`), because it uses the same button, screens, and audio.

### Test the OLED eyes

```bash
python3 tools/test_eyes.py
```

You should see different eye animations cycle on the OLED screens.

### Test the button

```bash
python3 tools/test_button.py
```

Press the button — you should see messages in the terminal. The LED should light up while the button is held. Press `Ctrl+C` to stop.

### Test the microphone

```bash
python3 tools/test_mic.py
```

Speak during the 3-second recording. It will play back what it heard.

### Test the speaker

```bash
python3 tools/test_speaker.py
```

You should hear a 440 Hz beep tone.

### Test the AI provider

```bash
python3 tools/test_openai.py
```

This uses the `LLM_PROVIDER` and `AUDIO_PROVIDER` from `software/.env`. You should hear the robot say a greeting.

### Run the combined self-test

```bash
python3 tools/self_test.py
```

This checks config, provider key presence, audio devices and programs, internet, WiFi setup permission, both OLEDs, button, speaker, microphone level, PiSugar battery (if present), and the shutdown permission. Any `[FAIL]` makes it exit with code 1. The WiFi and shutdown permissions are installed in step 12, so those two can fail until then.

## 11. Run Yamper manually

Once all tests pass:

```bash
python3 -m yamper.main
```

### Laptop simulation (no Pi, no mic wiring, no API key)

On a laptop with only the runtime requirements installed (`pip install -r requirements.txt`, no hardware packages):

```bash
cd ~/yamper/software
python -m yamper --simulate
```

In simulate mode:

- the button is a keyboard key (Space/Enter; hold it for a simulated long press, `q` or `Ctrl+C` quits),
- audio uses the laptop microphone and speakers through `sounddevice`,
- eyes render in the terminal,
- STT/LLM/TTS are mocked (no API key or network required).

If the laptop has no usable audio device, add `--fake-audio` to use fake microphone/speaker implementations instead.

To measure latency with the real providers, add `--real-ai`. This needs real keys in `software/.env` and uses your API quota:

```bash
python -m yamper --simulate --real-ai 2>&1 | tee /tmp/yamper-laptop.log
grep YAMPER_TIMING /tmp/yamper-laptop.log
```

### Run tests and lint (no hardware, no secrets)

```bash
pip install -r requirements.txt -r requirements-dev.txt
cd ~/yamper
ruff check software
pytest --cov=yamper --cov-report=term-missing
```

CI runs the same `ruff check software` and `pytest` on Python 3.11, 3.12 and 3.13 with hardware and network mocked and no secrets.

If Yamper cannot connect to the internet, its eyes will show a WiFi setup screen and it will create a hotspot named **Yamper Setup**. Connect to this network on your phone or computer and open `http://192.168.4.1:8080` in your browser to enter your home WiFi credentials. The page does not open by itself, and your phone may warn that the network has no internet.

> **Security:** by default the hotspot is open, so the WiFi password you enter can be read by anyone in radio range. Set `WIFI_SETUP_AP_PASSWORD` (8-63 characters) in `software/.env` to encrypt it.

The hotspot closes every `WIFI_SETUP_TIMEOUT` seconds (default 300) to retry saved networks, so Yamper recovers by itself after a power cut. If the internet drops while Yamper is already running, it shows the WiFi error eyes until the connection returns. It does not open the hotspot then; restart Yamper to get it.

Once connected to the internet, press the button, speak, and Yamper will respond!

Press `Ctrl+C` to stop.

## 12. Enable autostart on boot

The service runs as the non-root user `pi` (not root). Make sure `pi` can use the audio, GPIO, and I2C devices:

```bash
sudo usermod -aG audio,gpio,i2c pi
groups pi
```

Log out and back in (or reboot) after changing groups.

Copy the systemd service file, the exact-command shutdown sudoers rule, and the NetworkManager permission (without it, a service may not start the setup hotspot or join a network):

```bash
sudo cp ~/yamper/software/systemd/yamper.service /etc/systemd/system/yamper.service
sudo install -o root -g root -m 0440 \
  ~/yamper/software/systemd/yamper-shutdown.sudoers \
  /etc/sudoers.d/yamper-shutdown
sudo visudo -cf /etc/sudoers.d/yamper-shutdown
sudo install -o root -g root -m 0644 \
  ~/yamper/software/polkit/50-yamper-networkmanager.rules \
  /etc/polkit-1/rules.d/50-yamper-networkmanager.rules
sudo systemctl daemon-reload
sudo systemctl enable yamper
sudo systemctl start yamper
```

The sudoers rule allows exactly one command with no wildcard:

```text
pi ALL=(root) NOPASSWD: /usr/sbin/shutdown -h now
```

Yamper calls `sudo -n /usr/sbin/shutdown -h now` on a long button press. Test the permission safely without powering off (the probe uses `sudo -n -l`):

```bash
~/yamper/software/.venv/bin/python3 ~/yamper/software/tools/self_test.py
```

Look for `[OK] Shutdown permission present` and `[OK] WiFi setup permission present` in the output.

The unit:

- runs as `User=pi` / `Group=pi` (non-root),
- has an `ExecCondition` preflight (`python3 -m yamper.preflight`) that checks `software/.env` and provider keys, exiting `78` on missing/invalid config,
- uses `Restart=on-failure` with `RestartSec=10` and exponential backoff steps (`RestartSteps=5`, `RestartMaxDelaySec=120`; older systemd falls back to fixed 10s), bounded by `StartLimitBurst=3` in 120s: after 3 quick crashes it stays `failed` until `sudo systemctl reset-failed yamper && sudo systemctl start yamper`,
- never loops on a missing `.env`: `EnvironmentFile=-.../.env` is optional and a failed preflight skips the start. The service is then `inactive (dead)`, not `failed`, and the reason is in the journal. `RestartPreventExitStatus=78` does the same if the app itself finds invalid keys,
- logs to journald (`StandardOutput=journal`, `StandardError=journal`, `SyslogIdentifier=yamper`).

Check that it is running:

```bash
sudo systemctl status yamper
```

View live logs:

```bash
journalctl -u yamper -f
```

View only timing lines:

```bash
journalctl -u yamper -o cat | grep YAMPER_TIMING | tail -20
```

Now Yamper will start automatically every time the Pi boots.

### To stop or restart:

```bash
sudo systemctl stop yamper
sudo systemctl restart yamper
```

### To disable autostart:

```bash
sudo systemctl disable yamper
```

## 13. Optional: PiSugar 3 battery monitoring

Yamper can optionally read the PiSugar 3 battery level from `pisugar-server` and warn/shut down at configurable thresholds. If `pisugar-server` is not installed or not running, Yamper stays silent and all other features work unchanged.

Install PiSugar Power Manager using the official instructions (quoted from https://github.com/PiSugar/pisugar-power-manager-rs#install):

```bash
wget -O pisugar-power-manager.sh https://cdn.pisugar.com/release/pisugar-power-manager.sh
sudo bash pisugar-power-manager.sh --non-interactive --model 'PiSugar 3'
```

Make sure I2C is enabled (step 3); the PiSugar documentation lists I2C as a prerequisite.

The official PiSugar Power Manager API documentation (https://github.com/PiSugar/pisugar-power-manager-rs#unix-domain-socket-websocket--tcp-api) lists these ports and commands:

```text
Default ports:
    uds     /tmp/pisugar-server.sock
    tcp     0.0.0.0:8423
    ws      0.0.0.0:8422    # standalone websocket api
    http    0.0.0.0:8421    # web UI and websocket (/ws)

| get battery | battery level % | battery: [number] |
| get battery_power_plugged | charging usb plugged (new model only) | battery_power_plugged: [true|false] |

echo "get battery" | nc -q 0 127.0.0.1 8423
```

Yamper uses exactly the documented `get battery` and `get battery_power_plugged` commands over TCP `127.0.0.1:8423` (with the documented Unix socket `/tmp/pisugar-server.sock` as a fallback) and parses `battery: [number]` and `battery_power_plugged: [true|false]`. Verify it on the Pi:

```bash
echo "get battery" | nc -q 0 127.0.0.1 8423
# expected shape: battery: 87.5
echo "get battery_power_plugged" | nc -q 0 127.0.0.1 8423
# expected shape: battery_power_plugged: true
```

Battery behavior:

- polls every `BATTERY_POLL_SECONDS` (default 60),
- at or below `BATTERY_LOW_PERCENT` (default 20): shows the distinct `low_battery` eyes state and speaks "My battery is low. Please charge me." once per crossing,
- at or below `BATTERY_CRITICAL_PERCENT` (default 5): shows `low_battery`, speaks "Battery critical. Shutting down now." once, and runs the exact sudoers-approved shutdown command (`sudo -n /usr/sbin/shutdown -h now`); make sure the rule from step 12 is installed. If the shutdown fails, Yamper keeps running and tries again at the next poll,
- while the charger is plugged in: no warnings and no shutdown, at any battery level,
- recovers and resets the warnings if the battery goes back above the low threshold,
- is completely silent when `pisugar-server` is absent.

To test the warnings without draining the battery, **unplug the charger** and run Yamper by hand with raised thresholds. Do **not** put a high critical value in `software/.env`: the service would shut the Pi down at every boot on battery power.

```bash
sudo systemctl stop yamper
cd ~/yamper/software && source .venv/bin/activate
BATTERY_LOW_PERCENT=100 BATTERY_CRITICAL_PERCENT=0 python3 -m yamper.main    # low warning, once
BATTERY_LOW_PERCENT=100 BATTERY_CRITICAL_PERCENT=100 python3 -m yamper.main  # powers off the Pi
```

Optional overrides in `software/.env`:

```text
PISUGAR_HOST=127.0.0.1
PISUGAR_PORT=8423
PISUGAR_SOCKET=/tmp/pisugar-server.sock
BATTERY_LOW_PERCENT=20
BATTERY_CRITICAL_PERCENT=5
BATTERY_POLL_SECONDS=60
```

`python3 tools/self_test.py` checks `get battery` and prints `[OK] PiSugar battery: ...%`, or `[SKIP] PiSugar server not detected (optional)`.

## 14. Safety and privacy

Defaults protect recordings and conversations:

- **Recording indicator:** the button LED lights up only while Yamper is listening/recording (`listening` eyes state). It turns off for thinking, speaking, errors, and idle. The 0.15 s startup settle time happens with the LED on and the microphone guard checks the button is still held before opening the audio stream.
- **Never record unless the button is held:** `process_audio_interaction` checks the button before listening, and both real and fake microphone adapters check `is_pressed_func()` before opening a stream / reading audio and discard audio if the button was released. If the button is not held, no recording starts.
- **No audio on disk by default:** recordings and TTS stay in memory. Temporary files only exist for MP3 fallback decoding (`ffmpeg`) or the macOS `afplay` fallback; they are created in `/dev/shm` (tmpfs) on Linux when available and removed in `finally` via `TemporaryDirectory`. The pipeline never calls `save_wav`; only the manual `tools/test_mic.py` writes `test_recording.wav` when you run it yourself.
- **History cap:** conversation history is trimmed by whole turns and by character/token budgets using `MAX_HISTORY` (default 10 turns), `MAX_HISTORY_CHARS` (default 4000), and `MAX_HISTORY_TOKENS` (default 1000 estimated tokens).
- **No transcript logging by default:** `user said:` and `yamper says:` lines are suppressed unless `DEBUG_LOG_TRANSCRIPTS=1` is set in `software/.env`. The `YAMPER_TIMING` line contains only stage durations, outcome, and segment count — no transcript text. Leave debug logging off for normal use; if you enable it temporarily, remove it afterwards.
- **Sentry (optional):** when `SENTRY_DSN` is set, only errors, traces and logs are sent. Prompts, replies, HTTP bodies, stack variables and subprocess arguments (which include the WiFi password) are never collected.
- **Prompt behavior:** the system prompt tells Yamper it is an AI (not a human), asks for short age-appropriate answers (one to three sentences), refuses unsafe topics (self-harm, violence, weapons, sexual content, drugs/alcohol, illegal/dangerous activities), redirects to a trusted adult or safe topic, and avoids medical/legal/emergency advice.

To enable temporary transcript logging for debugging:

```bash
# in software/.env
DEBUG_LOG_TRANSCRIPTS=1
```

Then revert to `0` (or remove the line) when finished; `journalctl -u yamper` retains logs according to your journald configuration.

---

## Troubleshooting

### "No OLED found"

- Run `i2cdetect -y 1` and check that `3c` or `3d` appears.
- Verify SDA → GPIO 2, SCL → GPIO 3.
- Check VCC is connected to 3.3V.

### "No sound device" or "recording failed"

- Check `arecord -l` and `aplay -l`.
- Make sure the I2S overlay is in `/boot/firmware/config.txt`.
- Reboot after changing config.txt.
- Check that `/etc/asound.conf` is installed (step 6) and that `MIC_DEVICE_INDEX` / `SPEAKER_DEVICE_INDEX` are not set. "Invalid sample rate" means the default device is being bypassed.
- Wiring: BCLK → GPIO 18, LRCLK/WS → GPIO 19, microphone SD → GPIO 20, amplifier DIN → GPIO 21.

### "OPENAI_API_KEY not set" or service did not start

- Make sure `software/.env` exists and has a valid key.
- The key must start with `sk-`.
- The service preflight exits with code `78` and logs a clear message if `software/.env` is missing or contains a placeholder key; systemd then skips the start instead of restarting in a loop.
- Run the preflight manually to see the exact message:

```bash
cd ~/yamper/software
.venv/bin/python3 -m yamper.preflight
echo "exit=$?"
```

### Long press does not shut down

- Check the sudoers rule is installed and valid:

```bash
sudo visudo -cf /etc/sudoers.d/yamper-shutdown
python3 ~/yamper/software/tools/self_test.py
```

- The allowed command is exactly `sudo -n /usr/sbin/shutdown -h now`; do not add extra arguments or wildcards.

### "WiFi error eyes" (no-wifi symbol on screen)

- Check WiFi: `ping 8.8.8.8`
- Reconnect: `sudo raspi-config` → System Options → Wireless LAN.
- If the hotspot does not appear, look for `start_hotspot failed` in `journalctl -u yamper`. "Not authorized" means the NetworkManager permission from step 12 is missing.

### Button not working

- Check wiring: one switch leg to GPIO 17, other to GND.
- The code uses an internal pull-up resistor, so no external resistor is needed.
- The LED ring is driven by GPIO 27 (see `docs/WIRING.md`).

### MP3 playback fails

- Make sure `ffmpeg` is installed: `sudo apt install ffmpeg`
- OpenAI TTS now requests WAV (`response_format="wav"`) and decodes PCM directly without pydub/ffmpeg. The gTTS fallback still returns MP3, which uses `pydub` + `ffmpeg` (or the macOS `afplay` fallback) to decode.

### No transcripts in logs

- This is the default privacy behavior. `user said:` / `yamper says:` lines only appear when `DEBUG_LOG_TRANSCRIPTS=1` is set in `software/.env`. The `YAMPER_TIMING` line never contains transcript text.

### Audio too quiet or too loud

- The I2S microphone and amplifier have no volume controls, so `alsamixer` cannot change them.
- Microphone: change the gain (`ttable.0.0`) in `/etc/asound.conf`.
- Speaker: change the MAX98357A `GAIN` pin wiring.

---

## File layout

```
yamper/
├── docs/
│   ├── SOFTWARE_SETUP.md       # this file
│   ├── PERFORMANCE.md          # timing line, latency table (Pi numbers pending)
│   └── OWNER_TASKS.md          # real-hardware checks for the owner
├── software/
│   ├── .env                    # your keys (not in git, canonical location)
│   ├── .env.example            # canonical template, copy to software/.env
│   ├── requirements.txt        # runtime dependencies
│   ├── requirements-hw.txt     # Pi-only hardware dependencies
│   ├── requirements-dev.txt    # pytest + ruff
│   ├── systemd/
│   │   ├── yamper.service      # autostart service (non-root, journald, preflight)
│   │   └── yamper-shutdown.sudoers # exact-command shutdown permission
│   ├── alsa/asound.conf        # default audio device for the I2S card
│   ├── polkit/                 # NetworkManager permission for the service user
│   ├── tests/                  # pytest suite (hardware/network mocked)
│   ├── tools/                  # manual hardware/API scripts (see tools/README.md)
│   │   ├── test_eyes.py        # test: OLED displays
│   │   ├── test_button.py      # test: push button
│   │   ├── test_mic.py         # test: microphone
│   │   ├── test_speaker.py     # test: speaker
│   │   ├── test_openai.py      # test: configured AI provider
│   │   ├── test_hardware.py    # guided full hardware test
│   │   └── self_test.py        # self test
│   └── yamper/
│       ├── __init__.py
│       ├── __main__.py         # python -m yamper --simulate
│       ├── config.py           # validated settings and pin numbers
│       ├── main.py             # main app loop + _fail error path
│       ├── hardware.py         # display/button/LED/mic/speaker interfaces
│       ├── simulate.py         # mock AI for simulation
│       ├── eyes.py             # OLED eye animations
│       ├── button.py           # button facade over hardware interfaces
│       ├── audio.py            # mic/speaker wrappers + STT/LLM/TTS
│       ├── resilience.py       # retry with backoff helper
│       ├── power.py            # exact sudo shutdown command + self-test
│       ├── preflight.py        # ExecCondition config check (exit 78)
│       ├── battery.py          # optional PiSugar 3 battery watcher
│       ├── wifi.py             # network/hotspot helpers
│       ├── wifi_portal.py      # captive portal + validation
│       └── wifi_setup.py       # setup mode flow
└── hardware/
    └── ...                     # 3D print files
```
