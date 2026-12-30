# Yamper V2 plan

**Direction as of 29 December 2026** — Prototype an ESP32-S3 Yamper that runs its existing Python application on `a1`. The goal is a cheaper desk companion that opens its eyes quickly and feels responsive at the button, dial and speaker. The Pi Zero 2 WH remains the V1 build and the baseline for testing. V2 starts from the V1 face with 1.3″ displays.

[V1 BOM](BOM.md) · [V1 Netherlands buying links](V1_BUYING_GUIDE.md) · [Product research](RESEARCH.md)

**Bench prototype** — [Try V2 without hardware](../v2/README.md#try-it-without-hardware). Current firmware supports tap, hold, toggle, interruption, optional follow-ups, a dial menu, 19 speaking expressions, animated idle and activity states, and [USB provisioning](../v2/README.md#usb-network-setup). It owns up to eight [timers, alarms and reminders](../v2/README.md#offline-controls) and restores saved alerts after clock sync. The bridge adds [V1 skills, conversation, explicit memory, optional research and deeper reasoning](../v2/README.md#conversation-and-privacy). An optional [household link](../v2/README.md#household-dashboard) supports dial pairing, status sync, saved preferences, confirmed board controls, idle dimming and sleep, encrypted reports, [opt-in memory editing and export](../v2/README.md#private-memory), selected read-only app tools and a physically confirmed wipe. Simulated turns, flash snapshot logic and firmware builds are testable today. Hardware behavior and live provider performance remain unverified.

### Next parity checks

- **At the desk** — Measure mic gain and gate thresholds against quiet speech, long vowels, TV noise and speaker echo. Check the recording ring, short tap cancellation, missed alerts, both displays and the USB setup prompts on the actual board. Compare bridge timing counters with audible first words.
- **Private dashboard and apps** — Repeat the loopback tests on an actual board and the intended site. Verify account isolation, revocation, forgetting, memory export, encrypted report access, connected app permissions, settings and live eye sync. Cut power or Wi-Fi on each side of the dial hold, bridge cleanup and receipt; verify the board retries a saved confirmation without accepting another turn and reboots unconfigured. Check [opt-in typed chat and scheduling](../v2/README.md#household-chat-and-scheduling) with multiple browsers, stale edits and interruptions.
- **Device resilience** — Test loss of Wi-Fi, NTP, power and provider access. Exercise [signed USB update and rollback](../v2/README.md#signed-usb-updates) on a spare board. Compare [wake candidates and battery voltage](../v2/README.md#battery-and-wake-checks) on the actual hardware. Verify flash confidentiality, thermal behavior and enclosure fit before release.

## The experience to preserve

| Interaction | V2 plan |
|---|---|
| Power on, eyes and charging | Draw the boot face before Wi-Fi connects. Handle idle blinks, sleep, errors and charging locally. Carry over Yamper’s expressions and sync important states with the dashboard. |
| Push-to-talk | React immediately, show the recording LED while audio is captured, and stream mic audio during the turn. Keep tap, hold, follow-up and button interruption. Stop local playback immediately on interruption and cancel the matching turn on `a1`. |
| Voice replies | Keep the current voice/persona where practical. Play the first available audio chunk while the rest generates. Measure end of speech to first audible **word**, with the same provider and prompts as V1. |
| Dial and sound | Turn for immediate local volume, press for mute, and preserve the hold menu and feedback. Keep the 3525 speaker for early speech and chime tests. |
| Timers and offline use | When `a1` is unreachable, keep eyes, controls and earcons alive and indicate that voice replies are unavailable. Mirror active timers onto the device so one already set can ring offline. Decide how much of the timer/menu, alarm, setup and cached speech should also work offline. Test reconnect, cancellation and reboot behavior. |
| Personality and apps | Reuse Python skills, conversation and mood state, memory, providers, research, app integrations, account pairing and dashboard sync. Walk through each feature on real hardware before claiming parity. |
| Wake word | Start with push-to-talk. Compare on-device microWakeWord presets with a trained **“Hey Yamper”** model. Measure detection, false activations, memory and always-listening current. V1’s sherpa-onnx implementation stays the reference for the phrase. Keep wake-word audio local until activation. |

V2 trades some independence for smaller electronics and a shorter startup. Its core voice features require a connection to `a1` and whichever external providers are selected. Compare idle, listening and speaking battery life separately. Deep-sleep figures say little about an awake robot with lit eyes or active wake-word detection.

## Where the work runs

- **ESP32-S3** handles the two OLEDs, local face states, button/LED, dial, I²S mic and amp, playback buffer, Wi-Fi setup, reconnection, power and local timer fallback. Benchmark compact expression/state messages with local animation. Keep full 1 KiB monochrome frames per eye available for prototyping or special screens if needed.
- **`a1`** runs the Python app and a device bridge. Start at the `Display`, `ButtonInput`, `DialInput`, `Led`, `Microphone` and `Speaker` seams. The Pi implementations use local devices and the mic API returns a recording, so streaming transcription, remote power/network handling and connection lifecycle need explicit work. Keep the simulator and V1 path as test baselines. [Hardware interfaces](../software/yamper/hardware.py)
- **Dashboard** keeps its existing Cloudflare role. Audio goes from the device to `a1`, and from there to the selected speech providers as applicable. Move private app and memory state from the Pi to owner-controlled storage on `a1`; carry over per-device access, memory export/forget and pairing/reset behavior. Preserve the dashboard’s existing access limits and verify them end to end. [Website data flow](WEBSITE.md)
- **Bridge** starts with a versioned WebSocket prototype using binary audio plus state and control messages. Define ownership of volume, eye state and timers, bounded queues, reconnect resync, a turn ID for cancellation and timeouts for stale input. Compare raw PCM with compressed audio only after measuring latency, bandwidth and ESP load. Try LAN, normal home Wi-Fi and a phone hotspot.
- **Transport and hosting** need TLS certificate verification, individual revocable device credentials, and limits on sessions, recording duration and buffered data. Compare direct WSS behind an existing reverse proxy with an owner-controlled tunnel. Confirm LAN/remote onboarding and recovery. Keep provider and app secrets on `a1`, and keep audio, transcripts and credentials out of default logs and crash reports. Document what providers receive and when.

The earlier read-only `a1` snapshot showed ARM64, 2 CPU cores, 11 GiB RAM with 5.5 GiB available, about 12 GB free on `/`, and load around 0.33. That supports trying a small bridge with remote AI providers. Recheck headroom and measure load under real turns, especially before considering local speech models. Bound caches and logs. A future deploy, restart or other downtime-affecting step on `a1` or the live Yamper site follows the owner’s Better Stack maintenance procedure, including opening the matching report before pausing alerts and closing the window only after verification.

## Prototype parts

Prices are parts-only estimates from the 29 December sourcing pass. Refresh stock, exact variant and Netherlands checkout before ordering.

| Qty | Candidate | Price and fit |
|---:|---|---|
| 1 | LilyGO T8-S3 H669 V1.2, 16 MB flash, 8 MB PSRAM | €12. USB-C, LiPo charging and enough pins to prototype the full front panel. Board is about 62 × 26 mm. [TinyTronics](https://www.tinytronics.nl/en/development-boards/microcontroller-boards/with-wi-fi/lilygo-t8-s3-esp32-s3-16mb-flash-8mb-psram) · [Pinout and schematic](https://wiki.lilygo.cc/products/t8-series/t8-s3/) |
| 2 | White 1.3″ SH1106, 128 × 64, four-pin I²C | €14 total for TinyTronics 001709. Prototype one 3.3 V I²C bus per eye so both can use `0x3C`. A single bus with one display changed to `0x3D` is also an option. [TinyTronics](https://www.tinytronics.nl/en/displays/oled/1.3-inch-oled-display-128%2A64-pixels-white-i2c) |
| 1 each | Round INMP441 with loose pins and MAX98357A breakout | €6.85 and €5.95. Check module orientation, I²S pin budget and speaker terminal clearance. [Mic](https://www.bitsandparts.nl/INMP441-MEMS-I2S-Microfoon-module-p1924326) · [Amp](https://www.bitsandparts.nl/Audioversterker-3W-Class-D-I2S-Breakout-MAX98357A-p1924314) |
| 1 | Enclosed 3525 speaker, 4 Ω, 3 W, 35 × 25 × 6.2–6.5 mm | About €2 historically. Verify selected thickness, impedance and shipping. [AliExpress listing](https://nl.aliexpress.com/item/1005007640238935.html) |
| 1 each | 16 mm momentary button with 3–6 V LED and EC11 push encoder | €3 and €0.75. Keep the V1 button look. Measure the EC11 shaft, thread, body and contacts for the V2 knob and mount. [Button](https://www.tinytronics.nl/en/switches/manual-switches/push-buttons-and-switches/metal-push-button-16mm-reset-with-3-6v-white-led) · [EC11](https://www.tinytronics.nl/nl/schakelaars/manuele-schakelaars/rotary-encoders/rotary-encoder-ec11-20mm) |
| 1 pack | 20 cm jumper wires | €1.85. Use solder, heat shrink, screws, foam, feet and PETG as needed from the V1 supplies. [Bits & Parts](https://www.bitsandparts.nl/en/breadboard-jumper-cables-dupont-20cm-female-female-40pcs-p121050) |
| 1 optional | Protected single-cell 3.7 V 1,200 mAh LiPo | About €8 including Dutch VAT. Prototype on USB-C first. This pack’s JST-PH 2.0 mm plug needs an adapter for the LilyGO’s 1.25 mm connector. Verify pin polarity, charger current, discharge limits, cutoff and clearances before wiring. Check audio peaks on battery. A regulated 5 V amp rail may be worthwhile if battery volume is too low. [Kiwi](https://www.kiwi-electronics.com/nl/elektronica-componenten-onderdelen-113/stroom-spanning-302/lithium-polymer-li-po-accu-3-7v-1200mah-1045) · [Amp specs](https://www.analog.com/en/products/MAX98357A.html) |

Budget about **€46** for the USB-powered parts above, or **€54** with the candidate cell, before delivery, USB-C charger/cable, adapter, power circuitry and print materials. Reprice the V1 and V2 baskets together. Earlier €85–€95 savings estimates compared the compute/power parts against unusually expensive Pi, PiSugar and microSD listings. Delivered savings depend on restocks, battery hardware and what is already owned.

Other boards to research include the €10 [Waveshare ESP32-S3 Pico](https://www.tinytronics.nl/en/development-boards/microcontroller-boards/with-wi-fi/waveshare-esp32-s3-pico-development-board) with 2 MB PSRAM and the compact [XIAO ESP32-S3 Sense](https://www.tinytronics.nl/nl/development-boards/microcontroller-boards/met-wi-fi/seeed-studio-xiao-esp32-s3-sense) with 8 MB PSRAM and fewer exposed pins. Compare complete power and audio costs, stock, usable GPIO and wake-word headroom.

## Appearance and CAD

Start with the [direct USB shell and drawer](../hardware/docs/V2_FIT.md#direct-usb) for the 20 mm D-shaft EC11, upright jumper sockets and a cable directly into the board. No battery or extension is needed. The [rear dock version](../hardware/docs/V2_FIT.md#rear-usb-for-the-v1-dock) instead reuses the V1 body and dock, with a short internal USB-C extension and low-profile wiring. Only this variant has the upper shelf for the [65 x 35.5 x 5.2 mm LP503562 dummy](../hardware/cad/stl/yamper_v2_lp503562_dummy.stl). Stay on USB until physical fit and [charger limits](../hardware/docs/V2_FIT.md#battery-limits-not-approval) are verified.

- Use V1’s 94 × 90 × 53 mm exterior as the starting point. Keep the orange shell, mouth slots, microphone dots and top controls recognizable. The 1.3″ face render accompanies that version of the CAD. [Original 0.96″ render](https://github.com/SSoggyTacoMan/yamper/blob/3e0846f839c1899ccbecde896a1504ed247478d0/hardware/images/front.jpg) · [Render for this checkout](../hardware/images/front.jpg)
- Keep the eye centers 40 mm apart if the fit print clears. The visible area changes from 21.74 × 10.86 mm to 29.42 × 14.70 mm per eye, about 35% wider and taller and 83% more area. The gap between lit areas goes from about 18 mm to 11 mm. Check the panel glass, active area, ribbon, mounts and all visible pixel edges against delivered samples. [V1 alignment and tolerances](../hardware/docs/DESIGN.md)
- Model the exact ESP board, electronics tray, optional battery retention, power control, rear USB-C connector and cable strain relief. Check antenna clearance from battery, speaker and metal controls. Test dial reach and nut access, screw margins, drawer removal, charge while in use, and dock plug alignment. Keep the existing external dimensions if those checks pass. Print a fit face and rear connector coupon before printing the whole shell.
- Start with the small sealed speaker. Test mouth grille buzz, speech clarity at the desk and at 2 m, loudness on USB and battery, and the original mic’s ability to hear follow-ups without picking up Yamper’s reply. Try a thin perimeter foam gasket if there’s vibration. If the result falls short, prototype a removable baffle and rear chamber around a deeper driver before changing the outside case. Candidate speakers and tradeoffs are in the [buying guide](V1_BUYING_GUIDE.md#speaker-and-eye-research).

## Build and evaluation sequence

1. **Bench prototype.** Confirm the exact board revision and pin map. Flash a local face, both eyes, button/LED, dial, mic and speaker. Validate playback, recording, controls, persistence and reconnect behavior with test audio and offline fixtures.
2. **End-to-end voice.** Connect a simulated device and then the ESP to a local Python bridge. Measure push-to-talk, streaming and cancellation. Compare V1 and V2 with the same short and long prompts, providers, recordings, and network conditions. Test cold and warm starts and a slow or interrupted link. Reuse the timing fields where possible. [Performance baseline](PERFORMANCE.md)
3. **`a1` pilot.** Run one paired device. Confirm account/app flows, reconnection, private-state handling, bounded resource use and recovery when the backend, Wi-Fi or provider drops. Unplug the network with a timer running and verify it rings once. Test dashboard sync and safe device firmware updates with a recovery path.
4. **Fit and power.** Fit-print the eyes and rear plate, run charge and battery tests, measure standby/listening/speaking draw and heat, and check speech and controls at the desk and 2 m. Regenerate matching CAD, STL/STEP, wiring and assembly docs after measuring real parts.
5. **Choose the release scope.** Compare delivered BOM cost, boot-to-eyes, button and dial feedback, median and slow-turn first-word latency, battery runtime, wake-word reliability and which offline features matter. The current V1 goals are under 3 s to first word, under 40 s to eyes and over 5 h awake on a charge. Measure those on both builds and see how close V2 gets to the proposed 1 s eye boot.

## Open research

| Question | Evidence to collect |
|---|---|
| Cheapest delivered basket | Search Netherlands/EUR for board, exact OLED, 3525, mountable dial and protected cell. Fetch exact item variants. Record VAT, standard price, coupon terms, shipping thresholds, stock, lead time and delivered price by seller. Check local shops and combined Choice baskets. Keep live price checks dated. |
| Board and power | Compare pinout, PSRAM, USB position, connector pitch and polarity, charge/load sharing, low-battery reporting, standby draw and peak audio current. Decide when a power switch, fuel gauge or boost rail is needed. |
| Audio and wake word | Benchmark raw PCM versus compression, local or server VAD, echo/follow-up, and local microWakeWord. Evaluate the 3525 with real speech before ordering another driver. Record false trips in a quiet room and with TV audio. |
| UX and hosting | Compare WSS routes and setup flows, measure `a1` latency and load across home Wi-Fi and hotspot, and prototype how to tell the user why voice is unavailable. Decide how offline voice shortcuts, timers and alarms should recover after reboot. |
| Envelope and parts variants | Record actual PCB and glass drawings, cable exit direction, dial shaft and connector sizes. Print and photograph fit samples. Keep alternate panels and speakers open if they demonstrably improve readability, sound or availability. |

Use [Firecrawl Alexandria retail sources](https://alexandria.firecrawl.dev/categories/retail) for a future AliExpress NL/EUR search and item-detail pass. Use Firecrawl scrape or supplier pages for local retailers and manufacturer drawings. Preserve product and variant IDs, source URLs and the observation date. Verify the shortlist in cart before treating shipping or a conditional price as final. For firmware research start with [ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/), [microWakeWord](https://github.com/OHF-Voice/micro-wake-word) and [XiaoZhi ESP32](https://github.com/78/xiaozhi-esp32).

### Research log template

| Date | Question or part | Source, exact variant and conditions | Observed result | Decision or next check |
|---|---|---|---|---|
| YYYY-MM-DD | | | | |
