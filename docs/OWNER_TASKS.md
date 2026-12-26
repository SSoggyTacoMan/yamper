# Owner tasks (human, on real hardware)

> **Run with (T3 Code / Devin):** folder `/Users/maaren/yamper` · model
> `claude-opus-5-6-medium` · Thinking **high** (max for CAD/architecture) · Session Mode
> Code · `/goal` **yes**. Prompt: `~/GOAL_PROMPTS.md` #13 — full product pass: 3D
> model/parts/CAD, BOM/wiring/assembly and matching firmware/software, not only Python.
> Read `docs/ROADMAP.md` §7 first. Read-only subagents ok; one writer.

Only you can do these: they need the printer, the real parts or your keys. Nothing below has been done yet. Go from top to bottom; each part finds problems that are harder to fix later.

## 1. Before you order or print

- [ ] Compare the parts you have with the last column of [BOM.md](BOM.md). Measure the OLED board (27.5 x 27.8 mm, 2.6 to 3.2 mm thick with its glass) and the speaker (35 x 25 x 6.2 to 6.5 mm).
- [ ] Check that the ring of the button is for 3 to 6 V.
- [ ] If Yamper has ever run with your `SENTRY_DSN` before 25 December: look in that Sentry project for old conversations or WiFi passwords, and delete them.
- [ ] Push the commits. The Pi downloads from GitHub.

## 2. Fit test

- [ ] Print `yamper_v12_fit_test_face.stl` and fill in the list in [PRINTING.md](../hardware/docs/PRINTING.md). Write down every size that is off.
- [ ] Print the two plates.
- [ ] Check without any electronics: the back slides in and closes, all 13 screws bite, no screw shows on the outside, and the power button on the back moves.

## 3. On the table

- [ ] Give the right eye address `0x3D`, solder the microphone pins on the chip side, and make the five split wires ([WIRING.md](WIRING.md)).
- [ ] Run [SOFTWARE_SETUP.md](SOFTWARE_SETUP.md) from start to finish on a new memory card. Write down where you got stuck.
- [ ] Confirm that `i2cdetect -y 1` shows both OLED addresses `0x3c` and `0x3d` (and `57` and `68` for the PiSugar).
- [ ] Run `arecord -l` and `aplay -l`; confirm that both list `sndrpigooglevoi` and record the output. Leave `MIC_DEVICE_INDEX` / `SPEAKER_DEVICE_INDEX` unset.
- [ ] Run `python3 tools/self_test.py` and `python3 tools/test_hardware.py` on the Pi; verify eyes, button and light, microphone, speaker, and an answer from the AI.
- [ ] Look at the eyes from the front: left and right are not swapped and not upside down.

## 4. Build it in

- [ ] Follow [ASSEMBLY.md](../hardware/docs/ASSEMBLY.md). Take photos and put them in a new folder `photos` inside `hardware`.
- [ ] The drawer slides in without force, and no wire is squeezed.
- [ ] A USB-C cable clicks in completely, and the charge lights are visible.
- [ ] The power button on the back clicks, and turns Yamper on (press briefly, then hold).
- [ ] The microphone hears you from 2 metres, and the speaker is loud enough. Tune `ttable.0.0` and `SILENCE_THRESHOLD` if needed.
- [ ] After 15 minutes of talking while charging, the settings page shows less than 70 °C and the case is not soft or hot anywhere.

## 5. Use it

- [ ] Have ten conversations: hold, tap, follow up without the button, and interrupt it while it talks and while it thinks.
- [ ] The button light is steady while it records and never at another moment, also with the wake word on. No audio files are left in `/dev/shm` or `/tmp`, and the words you said are absent from `journalctl -u yamper` unless `DEBUG_LOG_TRANSCRIPTS=1`.
- [ ] Yamper does not answer to its own voice during a follow-up, also at full volume.
- [ ] Turn on the wake word (**Settings, Conversation**) and plug in the charger. Choose "hey yamper", say it 20 times from 2 metres, and count how often it reacts. Let someone else try too. Leave it on for an evening with the TV and count false alarms. `top` shows how much of the processor it takes; above 50 % of one core, try "hey jarvis" instead, and Home on the settings page shows the temperature. Unplug the charger: the blinking stops.
- [ ] Open the settings page on your phone and try every section.
- [ ] Let it sleep (5 minutes) and wake it with a tap. Set a timer first, and check that it rings while asleep.
- [ ] Hold the button for 10 seconds; the Pi turns off cleanly, and the lights of the PiSugar go out a little later.
- [ ] Hold the power button on the back while it runs; the eyes say goodbye before the power goes. If not, `echo "get soft_poweroff" | nc -q 1 127.0.0.1 8423` must say `true`.
- [ ] Turn the router off while Yamper runs and verify the `wifi_error` eyes, then turn it on and verify that they recover. Start the Pi with the router off, join `Yamper Setup`, and connect it to a network with your phone.
- [ ] Verify the low-battery eyes and one spoken warning, and turning off at a critical level, with the safe commands at the end of [SOFTWARE_SETUP.md](SOFTWARE_SETUP.md).
- [ ] Confirm that the service runs as `pi`, is `inactive` with a reason in the journal when `software/.env` is missing, comes back 10 seconds after `sudo systemctl kill -s SIGKILL yamper`, and comes back after `sudo systemctl kill -s SIGSTOP yamper` (watchdog, about a minute).
- [ ] Install an update from the settings page.

## 6. Measure

- [ ] Collect the `YAMPER_TIMING` and `YAMPER_BOOT` lines on the Pi and fill in [PERFORMANCE.md](PERFORMANCE.md).
- [ ] Measure on a laptop with `python -m yamper --simulate --real-ai` and a real API key, and fill in the last column.
- [ ] Measure how long one battery lasts.

## Decisions for you

- [ ] Delete `hardware/cad/archive/v11` (185 MB) once version 12 has been printed and fits. *You already said yes; it only waits for the print.*
- [ ] Password on the setup hotspot (`WIFI_SETUP_AP_PASSWORD`), or keep it open? Default: open, with a warning.
- [ ] Turn off by itself after some time (**Settings, Sleep**)? Default: off.
