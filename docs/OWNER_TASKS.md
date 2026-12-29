# Owner tasks (human, on real hardware)

> **Run with (T3 Code / Devin):** folder `/Users/maaren/yamper` · model
> `claude-opus-5-6-medium` · Thinking **high** (max for CAD/architecture) · Session Mode
> Code · `/goal` **yes**. Prompt: `~/GOAL_PROMPTS.md` #13 — full product pass: 3D
> model/parts/CAD, BOM/wiring/assembly and matching firmware/software, not only Python.
> Read `docs/ROADMAP.md` §7 first. Read-only subagents ok; one writer.

Only you can do these: they need the printer, the real parts, your accounts or your keys. Nothing below has been done yet. Go from top to bottom; each part finds problems that are harder to fix later.

## 1. Before you order or print

- [ ] Compare the parts you have with the last column of [BOM.md](BOM.md). Measure the OLED board (up to 37 x 34 mm, 2.6 to 3.2 mm thick with 34.5 x 23 mm glass) and the speaker (35 x 25 x 6.2 to 6.5 mm).
- [ ] Check that the ring of the button is for 3 to 6 V.
- [ ] If Yamper has ever run with your `SENTRY_DSN` before 25 December: look in that Sentry project for old conversations or WiFi passwords, and delete them.
- [ ] Order the dial: Bourns **PEC11L-4115F-S0020**, exactly that number.
- [x] Push the commits. The Pi downloads from GitHub.
- [x] Put the website online (including `0002_everyone.sql`, Resend login codes from `login@yamper.ssoggy.com`, and Turnstile; see [WEBSITE.md](WEBSITE.md#putting-it-online)).
- [ ] Test a real login on `yamper.ssoggy.com` (check that the code from `login@yamper.ssoggy.com` lands in your inbox, not spam) and confirm open and click tracking are disabled in Resend.

## 2. Fit test

- [ ] Print `yamper_v1_fit_test_face.stl` and `yamper_v1_eye_clamp.stl`. Check the fit and record the results in [PRINTING.md](../hardware/docs/PRINTING.md). Write down every size that is off.
- [ ] Print the knob and push it on the shaft of the dial. It must hold, and come off by hand. Too tight or too loose: change the `0.05` in `knob()` in `case.py`.

## 3. On the table

- [ ] Solder the five wires of the dial, at most 3 seconds for each pin.
- [ ] Give the right eye address `0x3D`, solder the microphone pins on the chip side, and make the five split wires ([WIRING.md](WIRING.md)).
- [ ] Run [SOFTWARE_SETUP.md](SOFTWARE_SETUP.md) from start to finish on a new memory card. Write down where you got stuck.
- [ ] With both displays wired, follow the [alignment test](../hardware/docs/PRINTING.md#1-print-the-fit-test-first). Confirm all four edges are visible on both eyes.
- [ ] Print plates 1 and 2. The dock on plate 3 can wait until the charging cable fits.
- [ ] Check without any electronics that the back slides in and closes, all 14 screws bite, no screw shows on the outside, and the power button on the back moves.
- [ ] Confirm that `i2cdetect -y 1` shows both OLED addresses `0x3c` and `0x3d` (and `57` and `68` for the PiSugar).
- [ ] Run `arecord -l` and `aplay -l`; confirm that both list `sndrpigooglevoi` and record the output. Leave `MIC_DEVICE_INDEX` / `SPEAKER_DEVICE_INDEX` unset.
- [ ] Run `python3 tools/self_test.py` and `python3 tools/test_hardware.py` on the Pi; verify eyes, button and light, dial, microphone, speaker, and an answer from the AI.
- [ ] Turn the dial to the right: the volume goes up, one step for every click, and no click is missed. Press it: mute. Hold it: the menu, and Yamper says every choice. Do that again with the router off.
- [ ] Look at the eyes from the front: left and right are not swapped and not upside down.

## 4. Build it in

- [ ] Follow [ASSEMBLY.md](../hardware/docs/ASSEMBLY.md). Take photos and put them in a new folder `photos` inside `hardware`.
- [ ] The dial turns and clicks without touching the case, and its nut is tight.
- [ ] The drawer slides in without force, and no wire is squeezed.
- [ ] A USB-C cable clicks in completely, and the charge lights are visible.
- [ ] Yamper slides into the dock, charging starts, and it comes out without lifting the dock.
- [ ] The power button on the back clicks, and turns Yamper on (press briefly, then hold).
- [ ] The microphone hears you from 2 metres, and the speaker is loud enough. Tune `ttable.0.0` and `SILENCE_THRESHOLD` if needed.
- [ ] After 15 minutes of talking while charging, `python3 -m yamper --doctor` shows less than 70 °C and the case is not soft or hot anywhere.

## 5. Use it

- [ ] Have ten conversations: hold, tap, follow up without the button, and interrupt it while it talks and while it thinks.
- [ ] The button light is steady while it records and never at another moment, also with the wake word on. No audio files are left in `/dev/shm` or `/tmp`, and the words you said are absent from `journalctl -u yamper` unless `DEBUG_LOG_TRANSCRIPTS=1`.
- [ ] Yamper does not answer to its own voice during a follow-up, also at full volume.
- [ ] Turn on the wake word (**Settings** on the website) and plug in the charger. Choose "hey yamper", say it 20 times from 2 metres, and count how often it reacts. Let someone else try too. Leave it on for an evening with the TV and count false alarms. `top` shows how much of the processor it takes; above 50 % of one core, try "hey jarvis" instead, and `--doctor` shows the temperature. Unplug the charger: the blinking stops.
- [ ] Do the whole setup on the website with a new Yamper, on your phone. It must find Yamper by itself, ask for a press on the dial, and show the same face as its eyes. Write down where you hesitated.
- [ ] Open the website on your phone and your Mac, and try every page. Turn the real dial and look at both.
- [ ] Log in to OpenRouter from the website and have a conversation. Look at [openrouter.ai/activity](https://openrouter.ai/activity) whether the amount fits.
- [ ] Connect your ChatGPT plan on your phone. After you allow it, the browser must keep the address of the page that does not open, so that you can copy it. Then have a conversation, ask about today's news, and look at [chatgpt.com/settings/usage](https://chatgpt.com/settings/usage). Compare how fast it answers with the other brains.
- [ ] Try **Connect, Thinking** on Automatic: ask something easy, then something hard, such as planning a trip with several conditions. The easy one must be as quick as with Always quick. When it thinks too long too often, tell me which questions.
- [ ] Ask something about today's news, and then "research" something. Check the answer and its sources, and what it cost.
- [ ] Take it outside on the hotspot of your phone (**Settings, WiFi**), and have a conversation there.
- [ ] Connect Google Calendar and Todoist, ask what is on today, and add something. Then ask it to delete that: it must say that it can't.
- [ ] Read the text on the eyes from two metres: the code, the menu and a timer with a name.
- [ ] Let it sleep (5 minutes) and wake it with a tap. Set a timer first, and check that it rings while asleep.
- [ ] Hold the button for 10 seconds; the Pi turns off cleanly, and the lights of the PiSugar go out a little later.
- [ ] Hold the power button on the back while it runs; the eyes say goodbye before the power goes. If not, `echo "get soft_poweroff" | nc -q 1 127.0.0.1 8423` must say `true`.
- [ ] Turn the router off while Yamper runs and verify the `wifi_error` eyes, then turn it on and verify that they recover. Start the Pi with the router off, join `Yamper Setup` with an iPhone and with an Android phone: the page must open by itself. Try a wrong password first: the eyes must say "Wrong password", not only that it failed, and the page must come back with your network still chosen.
- [ ] Verify the low-battery eyes and one spoken warning, and turning off at a critical level, with the safe commands at the end of [SOFTWARE_SETUP.md](SOFTWARE_SETUP.md).
- [ ] Confirm that the service runs as `pi`, is `inactive` with a reason in the journal when `software/.env` is missing, comes back 10 seconds after `sudo systemctl kill -s SIGKILL yamper`, and comes back after `sudo systemctl kill -s SIGSTOP yamper` (watchdog, about a minute).
- [ ] Leave it charging for a night after you pushed something. In the morning the website shows the new version.
- [ ] Give it away on the website: it forgets everything, opens `Yamper Setup`, and can be paired again.

## 6. Measure

- [ ] Collect the `YAMPER_TIMING` and `YAMPER_BOOT` lines on the Pi and fill in [PERFORMANCE.md](PERFORMANCE.md).
- [ ] Measure on a laptop with `python -m yamper --simulate --real-ai` and a real API key, and fill in the last column.
- [ ] Measure how long one battery lasts.

## Decisions for you

- [ ] Delete `hardware/cad/archive/v11` (185 MB) once Yamper V1 has been printed and fits. *You already said yes; it only waits for the print.*
- [ ] Password on the setup hotspot (`WIFI_SETUP_AP_PASSWORD`), or keep it open? Default: open, with a warning.
- [ ] Turn off by itself after some time (`IDLE_SHUTDOWN_MINUTES`)? Default: off.
