# Yamper V2 bench prototype

The [V2 plan](../docs/V2_PLAN.md) splits Yamper between an ESP32-S3 and a Python bridge. The board owns the face, controls, recording indicator, timer and audio levels. The bridge handles one device and reuses V1’s speech providers, skills, conversation history limits, memory and mood logic.

## Try it without hardware

From the repository root, use Python 3.11+ with [the existing dependencies](../software/requirements.txt). For a fresh environment run `python3 -m venv software/.venv` and `software/.venv/bin/python -m pip install -r software/requirements.txt`.

For an interactive session with no microphone, API calls or saved profile, run

```sh
PYTHONPATH=software software/.venv/bin/python -m v2.demo --text
```

Try “My name is Alex”, “Remember that my dog is called Pip”, “What do you remember about me?”, “Tell me a joke”, “Repeat”, “Volume up” and “Forget everything”. Press Enter on a blank line to exit. This mode prints device commands and simulates timer queries. It has no audible alarm.

For transport tests, omit `--text`. The demo starts a temporary loopback bridge, streams 3,200 synthetic samples and checks the echo byte for byte. It reports time from stop to the first audio frame. Measure the first audible word separately on hardware.

- Add `--mic` to record four seconds from the default laptop microphone and play it back locally. Use headphones or start with low volume.
- Add `--mic --live` for one spoken question with V1’s configured transcription, chat and speech providers. This sends audio and text to those providers and can incur costs. The laptop voice demo ends after one turn.
- Run `software/.venv/bin/python -m pytest -q v2` with the [dev dependencies](../software/requirements-dev.txt) for network, cancellation, input validation and mock provider tests.

## Conversation and privacy

On a connected board running against `--live`, hold talk for each turn. Ask a question, then press again to ask a follow-up. The bridge keeps recent completed chat exchanges in RAM, with V1’s history limits and idle timeout (five minutes by default). A new connection starts fresh. Time and date use the configured `TIMEZONE` or the bridge host’s local timezone.

After transcription, the bridge handles names, explicit facts, repeat, time, date, coin flips, dice, jokes, mood, timers and device controls without asking the chat model. Speech synthesis can still send responses to a provider. Chat requests include the recent conversation, name and remembered facts. The bridge does not automatically learn facts from ordinary chat.

Names and facts last for the connection by default. To retain them across reconnects, add `--memory-dir "$HOME/.local/state/yamper-v2"` to the live bridge command. The directory holds one private, unencrypted `v2-profile.json` containing the name and explicit facts. Anyone who can authenticate to this bridge can recall or change that profile. Keep it separate from other devices. Audio and conversation history stay out of the profile.

Say “Forget my name”, “Forget the last thing”, or “Forget everything”. For the last option, listen to the confirmation question and press talk again to answer within 30 seconds. Confirmation clears the V2 profile, mood and chat context. Provider-side records are outside this command’s scope.

## USB bench wiring

Proposed GPIOs for [LilyGO T8-S3 V1.2](https://wiki.lilygo.cc/products/t8-series/t8-s3/). Verify the board revision and module labels before wiring. Start with USB power and a common ground. Keep GPIO signals at 3.3 V. Leave the battery disconnected during bring-up.

| Part | GPIO | Connection |
|---|---|---|
| Left SH1106 | 8, 9 | SDA, SCL at 3.3 V, address 0x3C |
| Right SH1106 | 1, 2 | SDA, SCL at 3.3 V, address 0x3C on the second bus |
| Talk button | 5 | Normally open switch to ground |
| Recording ring | 6 | Active-high control for a separate transistor driver with suitable LED current limiting |
| EC11 | 39, 40, 41 | A, B and press, common and switch return to ground |
| INMP441 and MAX98357A | 14, 15 | Shared BCLK and WS/LRCLK |
| INMP441 | 16 | SD output, L/R tied low for left channel, 3.3 V supply |
| MAX98357A | 17 | DIN, rated supply with enough current, speaker across the two amplifier outputs |

The firmware uses a generic ESP32-S3 PlatformIO target with 16 MB flash, external QSPI PSRAM and USB CDC settings. Build from the repository root with `uvx --from platformio pio run -d firmware`. Blank settings boot into the offline face.

## Offline controls

- Turn the dial for volume in 5% steps. Tap to mute or unmute the speaker. Volume, mute and eye brightness save to flash after 1.5 seconds of inactivity outside recording and playback. Mute silences the timer too. Push-to-talk still works with a connected bridge.
- Hold the dial for 0.7 seconds while idle. At **SET**, turn to choose a duration and tap to start. Steps are five seconds below a minute, one minute up to an hour, then five minutes up to 24 hours.
- The left eye shows **LEFT** and the right eye counts down. A short line at the lower left indicates offline mode. To cancel, hold the dial and tap at **STOP?**. Press talk to back out of either menu without recording, or wait ten seconds.
- At **TIME UP!**, playback or recording stops. The board beeps once a second for up to 30 seconds if audible. Press either button to dismiss. The talk press that dismisses the alert never starts recording.

The board owns one countdown. It keeps time during Wi-Fi loss, reconnection and bridge restarts. A device reboot or power loss clears the countdown. For a quick bench check, set a 15-second timer, disconnect Wi-Fi, then reconnect after dismissal and check that the alert stays dismissed. Test the volume and mute settings separately across a power cycle.

With the bridge in `--live` mode, try “Set a timer for two minutes and thirty seconds”, “How much time is left?” or “Cancel my timer”. The bridge recognizes these commands after transcription and skips the chat model. It sends changes before requesting spoken confirmation. Check the display if speech fails. An active countdown must be cancelled before starting another. The one-shot laptop demo has no persistent timer.

To run the same dial and countdown logic on a laptop without hardware, use a C++11 compiler from the repository root.

```sh
c++ -std=c++11 -Ifirmware/include firmware/test/controls.cpp -o /tmp/yamper-controls
/tmp/yamper-controls
```

## Connect a board

1. Generate a random device token on the bridge host with `export YAMPER_DEVICE_TOKEN="$(openssl rand -hex 32)"`. Keep that shell open. Store the same token privately in the board settings. To revoke access, replace the server token and restart the bench bridge.
2. Copy [settings.example.h](../firmware/include/settings.example.h) to `firmware/include/local.h`. Fill in Wi-Fi, device token, DNS hostname, port and the PEM root CA for the server certificate. Use a multiline C++ raw string for the certificate. Keep the private key on the server. Keep configured firmware binaries private too.
3. Start the bridge on the laptop’s LAN address with a certificate for that hostname. Use paths outside the checkout for the certificate chain and key. For example, with `LAN_IP` set to the laptop’s address, run

   ```sh
   PYTHONPATH=software software/.venv/bin/python -m v2.bridge \
     --host "$LAN_IP" --cert "$HOME/yamper/fullchain.pem" --key "$HOME/yamper/key.pem"
   ```

4. Connect the board via USB and run `uvx --from platformio pio run -d firmware -t upload`. Allow DNS and NTP for time sync and certificate verification. The half-closed eyes open when the bridge is ready.
5. Hold talk to stream audio with the ring lit. Release to hear the echo. Recording stops at 15 seconds. Press again during playback to interrupt and start another turn. Unplug the network and confirm the ring goes dark, the eyes return to offline and the board reconnects. After echo works, the bridge accepts the same optional `--live` flag as the demo.

## Voice controls and eyes

With the live bridge, try “Turn it up”, “Set volume to 40 percent”, “Mute”, “Unmute”, “Dim your eyes” or “Brightness 75 percent”. Volume steps by voice are 15 percentage points. “Go to sleep” closes and dims the eyes. Press talk or the dial once to wake without recording. A timer alert also wakes the face. This is display sleep only. Wi-Fi and the processor remain active.

The board stores two frames per speaking expression for all 19 V1 persona emotions. The bridge selects expressions per sentence, and speech peaks switch frames locally. Idle, listening, thinking and sleeping also use the V1 renderer. For changes to the face design, regenerate [the embedded bitmaps](../firmware/eyes.bin) with `PYTHONPATH=software software/.venv/bin/python -m v2.eyes` before rebuilding. Keep the order of the emotion names stable across bridge and firmware.

## Wire format and limits

The board opens `wss://HOST:8765/v2` with an `Authorization: Bearer TOKEN` header. Plain WebSockets are allowed only on loopback. The server sends `ready 1` for protocol version 1. Each turn uses a new increasing positive 32-bit ID.

- Send `start ID`, binary frames and `stop ID REMAINING VOLUME MUTED BRIGHTNESS`. Each frame starts with the four-byte big-endian ID followed by up to 320 signed 16-bit little-endian mono samples at 16 kHz. The bridge holds up to 15 seconds of input in memory with two seconds of network allowance.
- The last three fields report volume (0–100), mute (0 or 1) and brightness (1–100). The bridge accepts older clients without these fields and sends the new commands only to clients reporting them. Commands are `sound ID VOLUME MUTED`, `light ID BRIGHTNESS`, `face ID INDEX` and `sleep ID`. A successful silent command such as mute goes straight to idle.
- `REMAINING` reports whole seconds on the board, from 0 to 86400. Between thinking and speech, the bridge may send `timer ID SECONDS` to start a countdown or zero to cancel. Only the current turn can change the timer. The bridge accepts legacy `stop ID` without timer support. Update the bridge before flashing this firmware.
- Expect `thinking ID`, `speaking ID`, binary frames in the same format, then `idle ID`. An empty recording returns to idle. A failed reply sends `error ID`. Reply timeout is 90 seconds.
- A newer start or `cancel ID` stops the previous reply. The board ignores stale playback IDs. A provider request already in flight can still finish.

## What remains

Validate both screens, button timing, dial direction, Wi-Fi recovery, mic level and speaker quality on a physical board. The current I²S clocks run continuously. Only a connected button hold sends mic samples. Check buffering and audible gaps on real Wi-Fi. Wake word, automatic follow-up listening, pairing, connected apps, web research, alarms, multiple timers, dashboard sync and firmware updates remain open. The enclosure and power system still need fit tests. There is no deployment to `a1` in this prototype.
