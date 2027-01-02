# Yamper V2 bench prototype

**Building the direct USB-C version?** Start with the [illustrated build guide](../hardware/docs/V2_BUILD.md) or [print the guide and wiring sheets](../hardware/docs/V2_BUILD.pdf).

**No soldering is the goal?** The [no-solder replacement route](../docs/V2_BOM.md#no-solder-replacement-route--checked-30-december-2026) recommends a factory-headered board and a verified 3.3 V dial. Everything on this page — GPIO positions, board gauge, drawer and wiring sheets — describes the legacy T8-S3 build and has not been remapped for the replacement parts.

The [V2 plan](../docs/V2_PLAN.md) splits Yamper between an ESP32-S3 and a Python bridge. The board owns the face, controls, recording indicator, schedules and audio levels. The bridge handles one device and reuses V1’s speech providers, skills, conversation history limits, memory and mood logic.

## Try it without hardware

From the repository root, use Python 3.11+ with [the existing dependencies](../software/requirements.txt). For a fresh environment run `python3 -m venv software/.venv` and `software/.venv/bin/python -m pip install -r software/requirements.txt`.

For an interactive session with no microphone, API calls or saved profile, run

```sh
PYTHONPATH=software software/.venv/bin/python -m v2.demo --text
```

Try “My name is Alex”, “Remember that my dog is called Pip”, “What do you remember about me?”, “Tell me a joke”, “Repeat”, “Volume up” and “Forget everything”. Press Enter on a blank line to exit. This mode prints device commands and simulates the eight-slot schedule. It has no audible alarm.

For transport tests, omit `--text`. The demo starts a temporary loopback bridge, streams 3,200 synthetic samples and checks the echo byte for byte. It reports time from stop to the first audio frame. Measure the first audible word separately on hardware.

- Add `--mic` to record four seconds from the default laptop microphone and play it back locally. Use headphones or start with low volume.
- Add `--mic --live` for one spoken question with V1’s configured transcription, chat and speech providers. This sends audio and text to those providers and can incur costs. The laptop voice demo ends after one turn.
- Run `software/.venv/bin/python -m pytest -q v2` with the [dev dependencies](../software/requirements-dev.txt) for network, cancellation, input validation and mock provider tests.

For timing checks, add `--timings` to the demo or bridge. Each completed or interrupted reply prints `YAMPER_V2_TIMING` with input audio length, transcription and total synthesis time, segment count, first outbound frame and total reply time. Counters exclude words, labels and audio. First frame starts at receipt of stop on the bridge. Measure the actual first audible word separately at the speaker for [V1 comparisons](../docs/PERFORMANCE.md).

## Conversation and privacy

With the live bridge, tap talk to speak until a pause or hold it for at least 350 ms and release to send. Tap during a reply to stop it, or hold to interrupt with a new question. The ring lights during capture. A dot in each eye shows detected speech. In Auto and Toggle modes, 1.2 seconds of quiet ends speech and six seconds without speech cancels. All recordings stop by 15 seconds.

To allow hands-free replies, hold the dial, select **Follow**, turn to **On** and tap to save. This defaults off. After an eligible answer the board waits 450 ms, lights the ring and listens for up to eight seconds for speech. The board keeps a rolling 300 ms of local audio and sends samples only after two consecutive 100 ms speech windows. Noise can still trigger uploads. The bridge rejects likely playback echoes after transcription. Silence, interruption, mute, a timer, sleep, disconnection or six automatic turns end the chain. Answer confirmation questions with a manual press.

The bridge can prepare one more sentence while the previous audio plays. The bridge keeps recent completed chat exchanges in RAM, with V1’s history limits and idle timeout (five minutes by default). A new connection starts fresh. Time and date use the configured `TIMEZONE` or the bridge host’s local timezone.

After transcription, the bridge handles names, explicit facts, repeat, time, date, coin flips, dice, jokes, mood, timers and device controls without asking the chat model. Speech synthesis can still send responses to a provider. Chat requests include the recent conversation, name, remembered facts and custom instructions. Learning simple preferences from ordinary chat is off by default.

Names, facts and custom instructions last for the connection by default. To retain them across reconnects, add `--memory-dir "$HOME/.local/state/yamper-v2"` to the live bridge command. The directory holds one private, unencrypted `v2-profile.json` containing these fields. Anyone who can authenticate to this bridge can recall or change that profile. Keep it separate from other devices. Audio and conversation history stay out of the profile. Persistence and [household sharing](#private-memory) are separate choices.

Say “Forget my name”, “Forget the last thing”, or “Forget everything”. For the last option, listen to the confirmation question and press talk again to answer within 30 seconds. Confirmation clears the V2 profile, reports, mood and chat context. Device alarms and USB network settings have separate controls. Provider-side records are outside this command’s scope.

### Optional web and reasoning tools

Add `--web` to the live bridge to offer the configured V1 web search and research provider to the chat model when available. `--think` allows one escalation to a deeper reasoning model. Both are off by default and may incur extra charges. Search questions go to the search provider and results return to the chat model. A turn gets at most three tool calls in addition to the reasoning escalation. No model tools can change device settings or schedules.

Try “Research this topic”, “What sources did you use?” and “Read my last report”. The last two read up to five source titles or a short excerpt. Up to 20 results stay in RAM for the connection, including when a memory directory is configured.

## USB bench wiring

[Interactive wire tracer](../hardware/wiring/v2.html) · [Print both sheets (PDF)](../hardware/wiring/v2.pdf) · [Signals (PNG)](../hardware/wiring/v2.png) · [Power and pinouts (PNG)](../hardware/wiring/v2-power.png)

Open the HTML file locally in a browser. Select a numbered wire or a rail to isolate it. **Pinouts** shows the mic from the sound-hole side and the amplifier from the screw side. The amp header is on the reverse: follow the printed pin names when you turn it over. Checks are temporary and do not test hardware.

[![Yamper V2 signals, component side up with USB-C down](../hardware/wiring/v2.svg)](../hardware/wiring/v2.svg)

[![Yamper V2 power branches, audio pinouts and LED driver](../hardware/wiring/v2-power.svg)](../hardware/wiring/v2-power.svg)

Use the [V2 parts list](../docs/V2_BOM.md) and [breakout fit guide](../hardware/docs/V2_FIT.md#breakout-parts). The new shell accommodates the mic's front-facing headers and the dial's supplied knob. The T8-S3 drawer is unchanged. Only the [rear dock version](../hardware/docs/V2_FIT.md#rear-usb-for-the-v1-dock) needs an internal extension.

Proposed GPIOs for [LilyGO T8-S3 V1.2](https://wiki.lilygo.cc/products/t8-series/t8-s3/). Verify the board revision and module labels before wiring. Start with USB power and a common ground. Keep GPIO signals at 3.3 V. Leave the battery disconnected during bring-up.

| Part | GPIO | Connection |
|---|---|---|
| Left SH1106 | 8, 9 | SDA, SCL at 3.3 V, address 0x3C |
| Right SH1106 | 1, 2 | SDA, SCL at 3.3 V, address 0x3C on the second bus |
| Talk button | 5 | Normally open switch to ground |
| Recording ring | 6 | Active-high control for a separate transistor driver with suitable LED current limiting |
| EC11 breakout p1911998 | 39, 40, 41 | S1, S2 and KEY respectively, GND common. **Conditional on safe 3.3 V levels.** |
| INMP441 and MAX98357A | 14, 15 | Shared BCLK and WS/LRCLK |
| INMP441 | 16 | SD output, L/R tied low for left channel, 3.3 V supply |
| MAX98357A | 17 | DIN, rated supply with enough current, speaker across the two amplifier outputs |
| Optional T8-S3 V1.2 battery sense | 4 | Onboard ADC1 input only. No external wiring. |

**Read the board from the component side**, antenna up, USB-C down, microSD slot on the right. The [V1.2 schematic](https://github.com/Xinyuan-LilyGO/T8-S3/blob/main/project/T8-S3_v1.2.pdf) calls the left header PY and the right one PX. Only the T8-S3 header positions are physical. Match breakout pins by label, not order. Left and right eyes are as you face Yamper. Unlike V1, do not change either display address.

- **Power off:** Unplug USB before wiring. The board switch does not disconnect the USB-fed `+5V` header. Join matching `GND` tags to a common return and split `3V3` to both OLEDs and the mic. Check for shorts between the rails. Never feed external power into `+5V` while using USB.
- **Controls:** Use the talk switch's NO and COM contacts, not the LED leads. Leave the entire dial disconnected until the [3.3 V checks](../docs/V2_BOM.md#before-paying) pass. The breakout is marked 5V and may pull the signal pins high. Never apply 5 V to the ESP inputs. If verified safe at 3.3 V, use that supply and common ground. If clockwise lowers volume, unplug USB and swap S1 and S2. The legacy bare dial instead uses A/B/D with C and E grounded.
- **Recording ring:** GPIO6 is a control signal, **not LED power**. Sheet 2 shows an example for a 3–6 V LED ring: Q1 is a 2N3904 NPN, R2 is 2.2 kΩ from GPIO6 to base, R3 is 100 kΩ from base to emitter, emitter to ground. Wire `+5V` through R1 (330 Ω) to LED+, and LED− to collector. Verify the transistor pinout and LED rating/current first. If unsure, leave the ring and GPIO6 disconnected for bench checks; the recording light will not work.
- **Audio:** Split each clock once; `LRC`, `LRCLK` and `WS` name the same signal. Ground the mic's `L/R`. On an amp breakout with an onboard enable pull-up and default gain, leave `SD` and `GAIN` open; check your module first. Mic `SD` goes only to GPIO16. Keep the speaker between `OUT+` and `OUT−`, never ground.
- **First power:** Start with displays and controls. Unplug before adding the mic, driver or amp. The diagram proposes the USB-fed `+5V` header for the amp and ring only. Verify available current and voltage under load before increasing volume. The header is not a regulated 5 V boost output. Stop if the supply sags, parts heat up or the board resets.

The firmware uses a generic ESP32-S3 PlatformIO target with 16 MB flash, external QSPI PSRAM and USB CDC settings. Build from the repository root with `uvx --from platformio pio run -d firmware`. Blank settings boot into the offline face.

## Offline controls

- Turn the dial for volume in 5% steps. Tap to mute or unmute the speaker. Volume, mute and eye brightness save to flash after 1.5 seconds of inactivity outside recording and playback. Mute silences the timer too. Push-to-talk still works with a connected bridge.
- By default the eyes dim to at most 10% after one idle minute and close after five. Press either control to wake without recording. These are display settings, not deep sleep. Timers still ring. Change either delay or choose **Never** under **Settings > Rest** on a paired dashboard. Delays are stored on the board and work offline.
- Hold the dial for 0.7 seconds while idle. Turn to choose **Timer**, **Talk**, **Follow**, **Eyes**, **Sleep**, **Pair** or **Exit**. Tap to select, turn to edit and tap to save. Press talk to exit without recording, or wait ten seconds. Talk mode choices are Auto, Hold and Toggle. Hold sends on release. Toggle keeps listening after release and lets a second press finish early.
- Select **Timer** and turn to pick a duration. Steps are five seconds below a minute, one minute up to an hour, then five minutes up to 24 hours. Tap to start. When alerts are pending, the same menu shows **STOP?** and a tap cancels the earliest one. The dial sets one standalone timer. Voice can add more.
- The eyes show the next deadline, with a small count for multiple alerts. A short lower-left line indicates offline mode. At expiry, the board wakes, stops playback or recording and beeps once a second for up to 30 seconds if audible. The displays show the label when present. Press either button to dismiss or turn the dial to snooze five minutes. Simultaneous alerts are presented in order.

With `--live`, try “Start a five-minute timer called eggs”, “Set an alarm for seven AM”, “Remind me to drink tea in ten minutes”, “List timers”, “Cancel my next alarm” or “Cancel all timers”. These use the V1 skills after transcription and bypass chat. Commands reach the board before speech synthesis, so check the display if speech fails. Limits are eight active alerts, 24 hours ahead and 30 printable ASCII characters per label. Alarms use the bridge timezone when set. The board counts down locally thereafter.

Alerts keep running through Wi-Fi loss and bridge restarts. After clock sync the board stores deadlines and labels in unencrypted flash on schedule changes. On reboot **SYNC** means recovery is waiting for network time. A missed alert rings once if at most one hour late. Older alerts expire silently. A timer created without a synced clock is volatile until sync. Pending labels travel to the authenticated bridge on each stop, including echo mode. Use non-sensitive labels.

For a bench check, set two short alerts, drop Wi-Fi during the first and snooze it. Dismiss the second, reconnect and check that only the snoozed alert remains. Power-cycle after clock sync and verify recovery. Also test mute across a restart.

To run the same dial and countdown logic on a laptop without hardware, use a C++11 compiler from the repository root.

```sh
c++ -std=c++11 -Ifirmware/include firmware/test/controls.cpp -o /tmp/yamper-controls
/tmp/yamper-controls
```

## Connect a board

1. Generate a random device token on the bridge host with `export YAMPER_DEVICE_TOKEN="$(openssl rand -hex 32)"`. Keep that shell open. Store the same token privately in the board settings. To revoke access, replace the server token and restart the bench bridge.
2. Start with a blank build for [USB setup](#usb-network-setup). Alternatively copy [settings.example.h](../firmware/include/settings.example.h) to `firmware/include/local.h` and fill in Wi-Fi, token, hostname, port and the PEM root CA. Keep the server private key off the board and configured binaries private.
3. Start the bridge on the laptop’s LAN address with a certificate for that hostname. Use paths outside the checkout for the certificate chain and key. For example, with `LAN_IP` set to the laptop’s address, run

   ```sh
   PYTHONPATH=software software/.venv/bin/python -m v2.bridge \
     --host "$LAN_IP" --cert "$HOME/yamper/fullchain.pem" --key "$HOME/yamper/key.pem"
   ```

4. Connect the board via USB and run `uvx --from platformio pio run -d firmware -t upload`. For a blank build, complete USB setup below. Allow DNS and NTP for time sync and certificate verification. The half-closed eyes open when the bridge is ready.
5. Hold talk to stream audio with the ring lit. Release to hear the echo. Recording stops at 15 seconds. Tap during playback to cancel. Hold to interrupt with a new turn. Unplug the network and confirm the ring goes dark, the eyes return to offline and the board reconnects. After echo works, the bridge accepts the same optional `--live` flag as the demo.

### USB network setup

Use a trusted USB cable and computer. Install the optional helper with `software/.venv/bin/python -m pip install pyserial`. Close any serial monitor. In the shell with `YAMPER_DEVICE_TOKEN` set, replace the port, host and public root certificate path below.

1. Hold the dial while resetting the board. Release when the eyes show **USB WAIT**. Setup stays open for two minutes. Voice and timers are inactive during this boot step.
2. Run `software/.venv/bin/python -m v2.provision /dev/cu.usbmodem101 --host bridge.example.org --ca /path/to/root.pem`. Enter the Wi-Fi name and password at the prompts. The helper accepts a single public PEM root certificate up to 3,072 bytes.
3. At **SAVE?**, tap the dial within 30 seconds. Press talk to cancel. **DONE** confirms storage. Check the normal face for an actual bridge connection. Invalid credentials or a wrong hostname can be corrected by repeating setup.

USB settings override compiled defaults. To remove only this network profile, repeat the boot gesture and run `software/.venv/bin/python -m v2.provision /dev/cu.usbmodem101 --clear`. Confirm **WIPE?** on the dial. Compiled credentials, if present, become active again. The Wi-Fi password and bridge token are stored unencrypted on the device. Clearing a profile does not revoke a copied token. Replace the token at the bridge too if a board is lost.

## Signed USB updates

The stock build **refuses updates**. Enrol a public key in a trusted initial wired build first. Use the 16 MB T8-S3 partition layout in this repository, including its rollback-enabled bootloader. No signing keys or firmware are supplied by the dashboard. Keep the private key encrypted and outside the checkout, preferably on a separate offline signing machine. Use a dedicated P-256 key. For example, from a private directory, with fresh filenames:

```sh
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -aes-256-cbc -out yamper-sign.pem
openssl pkey -in yamper-sign.pem -pubout -out yamper-public.pem
```

From the repo root, set `PUBLIC` to the path to that **public** PEM file. Generate the ignored header before compiling. Use USB provisioning for network credentials; don't distribute builds containing Wi-Fi or bridge secrets. Give the first wired build number 1. For every subsequent release choose a strictly higher number, up to 4294967295.

```sh
software/.venv/bin/python -m v2.upgrade prepare "$PUBLIC" 2 > firmware/include/update_key.h.new &&
  mv firmware/include/update_key.h.new firmware/include/update_key.h
uvx --from platformio pio run -d firmware
```

Sign just the application image on the signing machine and transfer the resulting package to the USB host. `PRIVATE` is the path to the encrypted private key, `PORT` the trusted USB serial device. Staging uses `pyserial`. Never share the signing key or passphrase.

```sh
software/.venv/bin/python -m v2.upgrade sign "$PRIVATE" firmware/.pio/build/t8-s3/firmware.bin yamper-2.yup
software/.venv/bin/python -m v2.upgrade verify "$PUBLIC" yamper-2.yup
# Only when ready to update the board:
software/.venv/bin/python -m v2.upgrade stage "$PUBLIC" yamper-2.yup "$PORT"
```

1. Use stable USB power. Don't update with an imminent alert. Hold the dial through reset until **USB WAIT**, then release. Start staging. At **FW?** tap the dial within 30 seconds; press talk to cancel. No remote command starts an update.
2. The board checks the signature over the target, increasing build number, length and SHA-256 digest before requesting data. It writes the inactive slot in 1 KiB blocks, checks the hash and ESP image, then selects the trial slot. **STAGED** does not mean the trial passed.
3. The trial skips USB setup and delays Arduino acceptance. After eight seconds in boot it checks NVS, audio initialization and both displays. Network access is not required. A failed check requests rollback. A reset before acceptance should roll back with the matching bootloader. A hung image may need a manual reset. Keep a known-good wired image available.

This is application-level verification, not hardware secure boot, flash encryption or eFuse anti-rollback. A wired reflash can replace the trust root. Test acceptance, a failed trial and power loss on a spare board before relying on this mechanism. The initial wired installation and actual rollback have **not** been tested on hardware.

## Battery and wake checks

For a verified V1.2 board with a compatible protected cell, add `-DYAMPER_BATTERY` to the firmware build flags. The [V1.2 schematic](https://github.com/Xinyuan-LilyGO/T8-S3/blob/main/project/T8-S3_v1.2.pdf) shows equal 100 kOhm resistors to GPIO4. The board averages eight calibrated readings at idle every 30 seconds. The bridge answers “Battery status” and includes voltage in the encrypted dashboard snapshot. `battery 0` clears an implausible reading. The charger can bias an unpopulated input; leave this feature **off** for USB-only builds. Compare with a meter under load. There is no inferred charge percentage, USB status, cell protection or shutdown based on this estimate.

`PYTHONPATH=software python -m v2.wake_bench` runs the two synthetic WAV files in `software/tests/data` through the local V1 detectors with the development dependencies installed. Pass additional mono 16 kHz, 16-bit WAV paths for consented offline evaluation. No microphone, upload or bridge is involved. Each result identifies the detector, sample index, earliest detection relative to the start of the file (null for no detection), and host CPU time per second of padded audio.

In a host smoke test both detectors matched their own sample and rejected the other. The three “Hey Yamper” ONNX files total about 5.8 MiB; the “Hey Jarvis” microWakeWord preset is 52,272 bytes plus a declared 22,860-byte tensor arena, frontend and runtime. These aren't comparable accuracy measurements. The V1 ONNX model is not an ESP firmware model. Keep push-to-talk as the default until a local microWakeWord candidate, including a trained Yamper phrase, passes a real test for missed speech, false triggers per hour, current draw and memory headroom. No always-on mic is enabled.

## Household dashboard

To test without a board or account, install the Python runtime in `software/.venv` and the website dependencies in `site`. From `site`, run `npx playwright install chromium` (or point `CHROMIUM` at an existing Chrome executable), then `npm run check:v2`. This runs a local Worker, test household and simulated board. It checks pairing, voltage, timers, memory download, silent chat, the remembered spoken-replies choice, board actions, clearing and disconnect in a browser. It sends no real email and uses no AI provider.

Pairing is opt-in. The bridge speaks the [existing website protocol](../docs/WEBSITE.md) over a separate WebSocket. Use USB provisioning and a blank firmware build. Compiled network credentials would survive a reset, so that configuration cannot pair. A board without dashboard support shows **OFF** in the Pair menu.

1. Choose one private identity directory, device token and bridge process per board. Keep identity directories separate from V1 and from other households. Add the following flags to the TLS bridge command, substituting the trusted site origin.

   ```sh
   --dashboard https://your-yamper-site.example --identity-dir "$HOME/.local/state/yamper-v2/household"
   ```

2. Hold the dial, select **Pair** and tap. **WAIT** changes to a four-character code when the site responds. Sign in to the intended household and choose **V2: enter a pairing code**. Anyone who sees the code could claim the board, so keep it private. The code window lasts up to ten minutes. Press talk to leave it early.
3. **HOME** means the bridge saved the household association. Exit with talk or the dial. Reconnects reuse the private `v2-household.json` credential. Keep this unencrypted file on the bridge host. For local protocol development, HTTP is allowed only on numeric loopback addresses.

The site gets device version, robot name, timezone, talk mode, follow-up duration, audio levels, display settings and general preferences. While someone watches, the bridge also sends eye, alarm and recording-light state, and the site's eyes mirror the dial menu while it is open and the volume bar after a turn of the dial. Recordings and network credentials stay off the dashboard. Transcripts and alerts are opt-in and encrypted for household browsers. Research titles and reports use V1’s browser encryption. You can open and remove reports while connected. The encrypted snapshot also carries the ringing alert's label, an estimated battery percentage beside the raw voltage, and the pairing date with lifetime answer count, so the site can show "Together for …" and name which alert is ringing.

The board confirms volume, speaker mute, brightness, idle delays, sleep, wake, restart and stop commands. **Stop** cancels the current recording or reply, or dismisses a ringing alert. Sleep cannot silence an alert. Wake never starts recording. **Where are you?** rings a 1 kHz chime and shows **HERE! / OVER HERE!** on the eyes until a press or 30 seconds. Poking the 3D model makes the board — and the site — show love eyes for four seconds without interrupting a turn. Listening mode and automatic follow-ups stay under local control. Finishing pairing says **Hello!** through the speaker when sound is available, and finishing setup steps plays a two-tone celebration chirp with excited eyes. **Chat > Start over** stops a pending reply and clears the conversation and confirmations, not memories.

Robot name, time zone, voice, speech rate, reply length, playfulness, moods and dashboard colours persist in `v2-preferences.json` beside the household identity. Voice choices apply to the next reply, not an audio sample; support depends on the configured provider. No provider keys are set through this dashboard.

### Private memory

Memory sharing is off by default. Add `--share-memory` alongside `--live`, `--dashboard` and `--identity-dir` only if **everyone in that household** should be able to read, change and download the profile. Use a trusted dashboard. The bridge sends a complete encrypted snapshot to watching browsers, never the profile in public state.

- **Settings > Your name** and **Character** let you edit the owner's name, instructions and facts. A change also clears the current conversation so a forgotten fact isn't repeated from chat history. Undo the last dashboard deletion from the toast before it expires. The bridge discards undo after 30 seconds, another memory change, the last viewer leaving or a disconnect.
- **Download memories as JSON** saves an unencrypted file on the viewer's computer. It includes the name, facts and any instructions, not transcripts or reports. Forgetting on the bridge won't remove downloaded copies.
- **Pick things up while chatting** separately enables V1's preference matching, such as “I like snow”. The setting persists in the identity directory and is ignored without `--share-memory`. Turn it off before removing the flag if you do not want it restored when sharing resumes.

### Household chat and scheduling

- `--share-timers` lets household members see and change the board's schedule in **Home**. The bridge encrypts labels, kinds and deadlines for connected browsers. Create a countdown using a quick duration, an alarm by date and time, or a reminder by adding a label to a date and time. Dates use the browser's local timezone. The same eight-alert, 24-hour and 30-character limits apply. Remove acts immediately; there is no undo. Offline edits, stale selections, edits while the board is busy and changes during clock recovery are not queued.
- `--household-chat` requires `--live --share-memory` and includes schedule access because typed questions can recall memories and list alerts. This lets **everyone in the household** use the same skills, AI, enabled app reads and conversation as a person at the board. The last 20 completed message lines (voice and typed) are shared via encrypted snapshots. They are not written to chat logs. Start over, a memory edit or board disconnection clears them. Providers may retain requests.
- In **Chat**, typed replies default to silent. The speaker control requests speech as well and the choice is remembered per board in the browser, including across reconnects and reloads. **Say something** speaks the supplied words literally, without treating them as commands. Typed turns do not open the mic or request a follow-up. Local button presses and alerts can interrupt playback. Wake the board and exit its menu before asking. Muted speakers stay muted.

### Read-only connected apps

The bridge offers no app tools by default. With `--live` and dashboard pairing, add `--read-app calendar_read` or `--read-app todo_read` to allow a specific connected source. Repeat the flag for additional tools. See `python -m v2.bridge --help` with `PYTHONPATH=software` for the list. Both the local allowlist and current household connection must permit a lookup. Writes, sending messages and playback controls are unavailable. Anyone talking to this board could ask for information. The selected model can see returned content, and the speech provider can see the spoken response.

### Removing a paired board

**Destructive operation.** After choosing the website’s wipe action, open **Pair** on the board. The menu shows **Wipe** when a request is pending. At **WIPE? HOLD**, hold the dial continuously for 2.5 seconds to confirm. This clears the board’s saved setup, alerts and preferences, deletes the V2 memory profile and reports, and asks the household to release its identity. Press talk to leave the prompt without erasing. The website may request removal again on reconnect.

Update the bridge **before** installing the new firmware. **WIPE WAIT** means the dial hold was saved, not that the board is clean. Controls and recording stop. The board keeps its network profile until the bridge records the confirmation and clears the private files. If the connection drops or the board reboots, it retries. Restore Wi-Fi (use USB setup if necessary) and restart the bridge with the same identity and memory directories. Resolve storage errors on either end. Do not hand over a waiting board. Older firmware erases first and can still lose the confirmation if disconnected.

The bridge retries household removal independently, even after a restart. Until then it accepts only receipt recovery, not a new session. After the site releases the identity, the bridge retains only the site origin and a random receipt in place of the household credentials, so a board that missed the reply can finish. The next pairing replaces that receipt. Verify the board restarts unconfigured, check removal on the site and rotate the bridge token before transferring hardware. Provider accounts, server environment variables and provider-side history remain on their respective systems.

## Voice controls and eyes

With the live bridge, try “Turn it up”, “Set volume to 40 percent”, “Mute”, “Unmute”, “Dim your eyes” or “Brightness 75 percent”. Volume steps by voice are 15 percentage points. “Go to sleep” closes and dims the eyes. Press talk or the dial once to wake without recording. A timer alert also wakes the face. This is display sleep only. Wi-Fi and the processor remain active.

The board stores two frames per speaking expression for all 19 V1 persona emotions. The bridge selects expressions per sentence, and speech peaks switch frames locally. Idle, listening, thinking, sleep, searching, reading and writing use 40-frame loops sampled from the V1 renderer at 10 fps. For changes to the face design, regenerate [the embedded bitmaps](../firmware/eyes.bin) with `PYTHONPATH=software software/.venv/bin/python -m v2.eyes` before rebuilding. Keep the order of the emotion names stable across bridge and firmware.

## Wire format and limits

The board opens `wss://HOST:8765/v2` with an `Authorization: Bearer TOKEN` header. Plain WebSockets are allowed only on loopback. The server sends `ready 1` for protocol version 1. Each turn uses a new increasing positive 32-bit ID.

- Send `start ID`, binary frames and `stop ID REMAINING VOLUME MUTED BRIGHTNESS SCHEDULE`. Start accepts an optional `chat` or `follow` suffix for manual or automatic turns when follow-ups are enabled. Frames carry a four-byte big-endian ID and up to 320 signed 16-bit little-endian mono samples at 16 kHz. Input is bounded to 15 seconds plus two seconds of network allowance.
- Volume (0–100), mute (0 or 1) and brightness (1–100) enable `sound ID VOLUME MUTED`, `light ID BRIGHTNESS`, `work ID STATE`, `face ID INDEX` and `sleep ID`. A successful silent command such as mute goes straight to idle.
- `REMAINING` is the earliest remaining whole seconds, or 0. `SCHEDULE` is `-` for empty or a sorted list such as `t15,a60,r120:746561`. Each entry encodes kind (timer, alarm, reminder), seconds and an optional hex ASCII label. Only the current thinking turn accepts `add ID ENTRY` or `drop ID MASK`. Bit zero selects the earliest entry. Expiry cancels the turn before stale commands can apply.
- The bridge accepts older clients without a schedule, levels or timer support. Clients with only a countdown use `timer ID SECONDS`. Update the bridge before flashing this firmware.
- Expect `thinking ID`, `speaking ID`, audio and `idle ID`. Optional `follow ID` before idle invites another turn only when local controls allow it. Empty input returns to idle. A failed reply sends `error ID`. Reply timeout is 150 seconds.
- A newer start or `cancel ID` stops the previous reply. The board ignores stale playback IDs. A provider request already in flight can still finish.

The optional dashboard channel announces `dashboard` after `ready 1`. The board publishes `panel VOLUME MUTED BRIGHTNESS MODE ASLEEP STATE EMOTION FOLLOW DIM_SECONDS SLEEP_SECONDS v2` on changes. `FOLLOW` is a boolean digit. States 6 through 9 mean alarm, searching, reading and writing. The last `v2` marker declares typed-turn support. Older panels are accepted. `pair` opens the code window and `pair-close` ends it. `adjust NUMBER FIELD VALUE` expects `applied NUMBER` or `refused NUMBER`. Fields include the settings keys, `hush`, `asleep`, `find`, `pet`, `cheer` and `restart`. While an alert or find is ringing, the board also sends one `ring LABEL` report per ring; the bridge clears it when the panel leaves the alarm state. While the dial menu or a timer screen is open the board reports `menu ITEM VIEW LEFT RIGHT` as it changes — `VIEW` is 0 for the item list (position dots on the site), 1 for an edited value (a bar) and 2 for the `SET`/`STOP?` timer screens — and a bare `menu` when it closes; the site's eyes draw the same labels. On each dashboard connect the board reports `wifi SSID` so the site can name the network.

The board announces `wipe-v2` before its first panel. `wipe TICKET` only enables the local confirmation screen. The dial hold persists the 32-hex-digit ticket in NVS. A confirmed board sends only `wipe-confirm TICKET` on the dashboard channel, including after a restart. Only a matching `wipe-saved TICKET` permits the board to clear NVS and restart. This receipt confirms bridge cleanup, not proof of a physical erase. Legacy boards still use `wipe` and `wiped`.

`prompt NUMBER` requests `typed ID NUMBER REMAINING VOLUME MUTED BRIGHTNESS SCHEDULE` from the board, without mic frames. Only the matching, unexpired request can start a turn. `agenda REV REMAINING SCHEDULE` reports schedule changes without streaming every tick. Edits use `agenda NUMBER REV ENTRY` or `agenda NUMBER REV -INDEX` (zero-based). The board checks the revision and confirms or refuses before the bridge acknowledges the request. Only a new board snapshot changes the displayed list.

## What remains

Validate both screens, button timing, dial direction, USB provisioning, flash recovery, mic thresholds, Wi-Fi buffering and speaker quality on a physical board. I²S clocks run continuously. Local WebSocket fixtures exercise the household protocol. Still open are tests with the deployed site and real accounts, on-device wake detection, battery calibration and physical update/rollback trials. The enclosure and power system need fit tests. There is no deployment to `a1` in this prototype.
