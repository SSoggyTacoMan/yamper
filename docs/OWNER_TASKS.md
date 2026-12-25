# Owner tasks (human, on real hardware)

> **Run with (T3 Code / Devin):** folder `/Users/maaren/yamper` · model
> `claude-opus-5-6-high` · Thinking High · Session Mode Code · no `/goal` needed (small
> audit). Prompt: `~/GOAL_PROMPTS.md` #13. No subagents.

These are recorded, not done by the software-only agent session. Mark each off on a real Pi Zero 2 W + PiSugar 3 + OLEDs + INMP441 + MAX98357A + 3W speaker.

- [ ] Run `docs/SOFTWARE_SETUP.md` start to finish on a fresh Raspberry Pi OS Lite 64-bit image.
- [ ] Confirm `i2cdetect -y 1` shows both OLED addresses `0x3c` and `0x3d`.
- [ ] Run `arecord -l` and `aplay -l`; confirm both list `sndrpigooglevoi` and record the output. Install `software/alsa/asound.conf` and leave `MIC_DEVICE_INDEX` / `SPEAKER_DEVICE_INDEX` unset (they are not the ALSA card numbers).
- [ ] Run `python3 tools/self_test.py` and `python3 tools/test_hardware.py` on the Pi; verify eyes, button/LED, mic, speaker, and API reply.
- [ ] Verify long-press shutdown from the systemd service using the provided sudoers rule (`sudo -n /usr/sbin/shutdown -h now`); confirm the Pi powers off cleanly.
- [ ] Turn the router off while Yamper runs and verify the `wifi_error` eyes state, then turn it on and verify the eyes recover. Power-cycle the Pi with the router off (SSH needs the router) and verify the setup page (`Yamper Setup`, `http://192.168.4.1:8080`) and reconnect.
- [ ] Verify low-battery eyes state and spoken warning once, and critical auto-shutdown, with PiSugar 3 + `pisugar-server` (safe test commands: `docs/SOFTWARE_SETUP.md` step 13).
- [ ] Measure latency on the Pi with a real API key: collect the `YAMPER_TIMING` journald lines, record the numbers in `docs/PERFORMANCE.md` (Pi timings are currently untested; no numbers guessed).
- [ ] Measure latency on a laptop with `python -m yamper --simulate --real-ai` and a real API key and record it separately in `docs/PERFORMANCE.md`.
- [ ] Confirm the `systemd` unit starts non-root as `pi`, uses journald (`journalctl -u yamper -f`), does not loop when `software/.env` is missing (preflight exits 78), and backs off/restarts on real failures.
- [ ] Confirm on the Pi that the button LED is on only while recording, no audio files are left in `/dev/shm` or `/tmp` after interactions, and transcripts are absent from `journalctl -u yamper` unless `DEBUG_LOG_TRANSCRIPTS=1`.

## Software side (agent)

Checked off-device only: pytest on macOS plus a Debian 13 arm64 container. None of this replaces the hardware checks above.

- [x] Button works without GPIO edge detection (broken on kernels 6.6+)
- [x] Audio converted to the 48 kHz stereo format of the I2S driver (`software/alsa/asound.conf`)
- [x] Setup hotspot: service permission, documented address, no random password, recovers when the router returns
- [x] WiFi loss while running shows the `wifi_error` eyes
- [x] Missing `software/.env` skips the start instead of restarting
- [x] `self_test.py` and `test_hardware.py` report missing hardware as a failure
- [x] Long-press shutdown works with a broken microphone; a refused shutdown keeps Yamper running
- [x] Sentry never receives conversations or the WiFi password
- [x] `--simulate --real-ai` for the laptop latency measurement
- [x] No low-battery warning or shutdown while charging; a failed critical shutdown is retried
- [x] No stacked retries when an AI provider is down
- [x] Default models exist: Hack Club `qwen/qwen-2.5-72b-instruct`, OpenAI `chat-latest` (looked up, not called with a real key)
- [x] README and setup notes match the repo

Owner decisions:

- [ ] Delete the outdated `systemd/yamper.service` in the repo root (now marked as outdated)
- [ ] Shut down after 10 to 15 minutes idle? It was an idea in `docs/SETUP.md` and is not implemented
- [ ] Set `WIFI_SETUP_AP_PASSWORD`, or accept an open setup hotspot
