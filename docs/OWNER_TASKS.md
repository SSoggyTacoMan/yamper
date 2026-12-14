# Owner tasks (human, on real hardware)

These are recorded, not done by the software-only agent session. Mark each off on a real Pi Zero 2 W + PiSugar 3 + OLEDs + INMP441 + MAX98357A + 3W speaker.

- [ ] Run `docs/SOFTWARE_SETUP.md` start to finish on a fresh Raspberry Pi OS Lite 64-bit image.
- [ ] Confirm `i2cdetect -y 1` shows both OLED addresses `0x3c` and `0x3d`.
- [ ] Run `arecord -l` and `aplay -l`; record the exact card/device indices and set `MIC_DEVICE_INDEX` / `SPEAKER_DEVICE_INDEX` in `software/.env` if needed.
- [ ] Run `python3 tools/self_test.py` and `python3 tools/test_hardware.py` on the Pi; verify eyes, button/LED, mic, speaker, and API reply.
- [ ] Verify long-press shutdown from the systemd service using the provided sudoers rule (`sudo -n /usr/sbin/shutdown -h now`); confirm the Pi powers off cleanly.
- [ ] Unplug WiFi / power-cycle the router and verify the `wifi_error` eyes state, captive portal (`Yamper Setup`, `http://192.168.4.1:8080`), and reconnect.
- [ ] Verify low-battery eyes state and spoken warning once, and critical auto-shutdown, with PiSugar 3 + `pisugar-server`.
- [ ] Measure latency on the Pi with a real API key: collect the `YAMPER_TIMING` journald lines, record the numbers in `docs/PERFORMANCE.md` (Pi timings are currently untested; no numbers guessed).
- [ ] Measure latency on a laptop in simulate mode with a real API key and record it separately in `docs/PERFORMANCE.md`.
- [ ] Confirm the `systemd` unit starts non-root as `pi`, uses journald (`journalctl -u yamper -f`), does not loop when `software/.env` is missing (preflight exits 78), and backs off/restarts on real failures.
- [ ] Confirm on the Pi that the button LED is on only while recording, no audio files are left in `/dev/shm` or `/tmp` after interactions, and transcripts are absent from `journalctl -u yamper` unless `DEBUG_LOG_TRANSCRIPTS=1`.
