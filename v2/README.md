# Yamper V2 bench prototype

This is the first voice loop from the [V2 plan](../docs/V2_PLAN.md). The ESP32-S3 owns the face, controls, recording indicator and speaker volume. One Python process handles a single device. Everything can run on a laptop before any work on `a1`.

## Try it without hardware

From the repository root, use Python 3.11+ with [the existing dependencies](../software/requirements.txt). For a fresh environment run `python3 -m venv software/.venv` and `software/.venv/bin/python -m pip install -r software/requirements.txt`.

```sh
PYTHONPATH=software software/.venv/bin/python -m v2.demo
```

The demo starts a temporary loopback bridge, streams 3,200 synthetic samples and checks the echo byte for byte. It reports time from stop to the first audio frame. Measure the first audible word separately on hardware.

- Add `--mic` to record four seconds from the default laptop microphone and play it back locally. Use headphones or start with low volume.
- Add `--mic --live` for one spoken question with V1’s configured transcription, chat and speech providers. This sends audio and text to those providers and can incur costs. The bridge uses Yamper’s short persona and speaks sentence by sentence. Each turn starts fresh.
- Run `software/.venv/bin/python -m pytest -q v2` with the [dev dependencies](../software/requirements-dev.txt) for network, cancellation, input validation and mock provider tests.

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

- Turn the dial for volume in 5% steps. Tap to mute or unmute the speaker. Changes save to flash after 1.5 seconds of inactivity outside recording and playback. Mute silences the timer too. Push-to-talk still works with a connected bridge.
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

## Wire format and limits

The board opens `wss://HOST:8765/v2` with an `Authorization: Bearer TOKEN` header. Plain WebSockets are allowed only on loopback. The server sends `ready 1` for protocol version 1. Each turn uses a new increasing positive 32-bit ID.

- Send `start ID`, binary frames and `stop ID REMAINING`. Each frame starts with the four-byte big-endian ID followed by up to 320 signed 16-bit little-endian mono samples at 16 kHz. The bridge holds up to 15 seconds of input in memory with two seconds of network allowance.
- `REMAINING` reports whole seconds on the board, from 0 to 86400. Between thinking and speech, the bridge may send `timer ID SECONDS` to start a countdown or zero to cancel. Only the current turn can change the timer. The bridge accepts legacy `stop ID` without timer support. Update the bridge before flashing this firmware.
- Expect `thinking ID`, `speaking ID`, binary frames in the same format, then `idle ID`. An empty recording returns to idle. A failed reply sends `error ID`. Reply timeout is 90 seconds.
- A newer start or `cancel ID` stops the previous reply. The board ignores stale playback IDs. A provider request already in flight can still finish.

## What remains

Validate both screens, button timing, dial direction, Wi-Fi recovery, mic level and speaker quality on a physical board. The current I²S clocks run continuously. Only a connected button hold sends mic samples. Check buffering and audible gaps on real Wi-Fi. Wake word, pairing, memory, other skills, multiple timers, dashboard sync and firmware updates remain open. The enclosure and power system still need fit tests. There is no deployment to `a1` in this prototype.
