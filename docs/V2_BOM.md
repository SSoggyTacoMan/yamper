# Yamper V2 parts list · direct USB-C

**Selection, not an order record.** The goal is to assemble without soldering at home. The microphone, dial and amplifier have factory pins, but the whole build is **not yet solderless**. Resolve the board headers, button harness, dial voltage and wire distribution before buying the remaining parts or printing the shell.

[Build guide](../hardware/docs/V2_BUILD.md) · [Breakout fit checks](../hardware/docs/V2_FIT.md#breakout-parts) · [Wire tracer](../hardware/wiring/v2.html) · [V1 parts instead](BOM.md)

## USB parts for one unit

Prices are indicative line totals from the sourcing pass, not live stock or delivered prices. Check the exact SKU and the connectors, not just the product name.

| Qty | Selection | Estimate | What to check |
|---:|---|---:|---|
| 1 | [LilyGO T8-S3 H669 V1.2 · 005881](https://www.tinytronics.nl/nl/development-boards/microcontroller-boards/met-wi-fi/lilygo-t8-s3-esp32-s3-16mb-flash-8mb-psram) | €12.00 | **Baseline.** Seller lists solder-through holes and two separate 15-pin strips. Arrange fitting before assembly. |
| 2 | [White 1.3 inch I²C SH1106 · 001709](https://www.tinytronics.nl/en/displays/oled/1.3-inch-oled-display-128%2A64-pixels-white-i2c) | €14.00 | Seller specifies 2.54 mm male power and IO headers, but does not explicitly guarantee installation. Confirm four pins already attached behind each display. Both stay at `0x3C`. |
| 1 | [Pre-soldered INMP441 · p1933434](https://www.bitsandparts.nl/inmp441-mems-i2s-microfoon-module-voorgesoldeerde-pins-p1933434) | €6.95 | **Selected instead of p1924326.** Long pins on the sound-hole face in the [photo](https://www.bitsandparts.nl/partpics/0001INMP441-SOLD%5E2_hi.jpg). Use the raised mic mount. |
| 1 | [EC11 breakout with knob · p1911998](https://www.bitsandparts.nl/rotary-encoder-pulsgever-ec11-op-breakout-met-knop-20mm-p1911998) | €1.75 | **Selected instead of 000469.** Includes header and black/blue knob. See the voltage check below. Skip the printed D knob. |
| 1 | [Pre-soldered MAX98357A · p1924314](https://www.bitsandparts.nl/Audioversterker-3W-Class-D-I2S-Breakout-MAX98357A-p1924314) | €5.95 | Keep. Header opposite green screw terminal. Leave both speaker outputs isolated from ground. |
| 1 | [Enclosed 2535 / 3525 speaker](https://nl.aliexpress.com/item/1005007640238935.html) | ~€2.00 | 35 × 25 × 6.5 mm, 4 Ω, 3 W. Verify lead termination and pack price. One installed; a second is a spare. |
| 1 | [Metal momentary talk button · 007850](https://www.tinytronics.nl/en/switches/manual-switches/push-buttons-and-switches/metal-push-button-16mm-reset-with-3-6v-white-led) | €3.00 | 16 mm, white 3–6 V LED. **Do not assume leads.** Exact tabs and harness fit unresolved. |
| 1 pack | [Female-to-female Dupont · p121050](https://www.bitsandparts.nl/en/breadboard-jumper-cables-dupont-20cm-female-female-40pcs-p121050) | €1.85 | Keep 40 × 20 cm. For male headers only; not a splitter, terminal block or button connector. |

**About €47.50** for the lines above with one speaker. Excludes delivery, header service, any spare, connectors, distribution, driver, fasteners, USB power/data cable and prints. This is not a complete checkout total.

## Before paying

1. **Board and eyes.** Ask the supplier or a repair shop to fit the T8-S3 strips with the long pins on the component side. That's **30 solder joints** for full rows alone, not 10–15 for the whole build. Loose OLED strips would add eight. Never rely on headers resting in holes. Ben's pre-soldered ESP32-S3 N16R8 was suggested, not selected. Its pinout, antenna, USB opening and mount would need a separate design.
2. **Encoder.** The [photo](https://www.bitsandparts.nl/partpics/0001ROTARYENCODER_EC11_20MM_BREAKOUT%5E5_hi.jpg) shows `GND / S1 / S2 / KEY / 5V`. The listing specifies 5 V, not 3.3 V compatibility. **Do not connect that supply or unverified outputs to the T8-S3.** Ask whether the module and its pull-ups operate at 3.3 V. Have a competent helper verify all three outputs stay within 0–3.3 V across rotation and press, with a common ground and the ESP disconnected. Only then use the verified 3.3 V arrangement. Otherwise leave it disconnected pending suitable level translation or a different module. Floating the supply is not a verified workaround.
3. **Talk button.** Ask for a rear photo and terminal measurements for 007850. [002907](https://www.tinytronics.nl/en/switches/manual-switches/push-buttons-and-switches/metal-push-button-16mm-reset-with-3v-white-led-lighting) is a different, cabled SKU. [007861](https://www.tinytronics.nl/en/cables-and-connectors/cables-and-adapters/others/connector-cable-for-metal-push-button-16mm-with-led) is a possible five-way harness, not a confirmed fit. Verify latch, depth with wires bent, and pinout first. A ready-made loom with matching insulated button contacts and 2.54 mm female ends for COM and NO can go directly to GND and GPIO5. Insulate NC and unused lamp leads separately.
4. **Shared wires.** For a bench test, add a solderless breadboard and **male-to-female** leads: female ends on headers, male ends in the same verified connected row for GPIO14/SCK/BCLK. Use a different isolated row for GPIO15/WS/LRC. Distribute 3V3 and GND on separate, continuity-checked strips. Use a suitably rated, separate amp supply/return path. Do not assume a breadboard fits inside. For closure, have a shop supply two insulated three-ended female Y looms and rated, insulated distribution harnesses. Verify fit with the drawer out. A lever connector takes compatible stripped conductors, **not intact Dupont sockets**. For bare tails, use correctly rated pre-crimped female-to-bare leads and a connector approved for both wire sizes.
5. **Recording indicator.** GPIO6 is control only. Have the [driver](../hardware/wiring/v2-power.svg) assembled and insulated: 2N3904 plus 330 Ω, 2.2 kΩ and 100 kΩ. Check the lamp rating, current and transistor lead order. Without it leave GPIO6 and both lamp leads isolated. There will be no recording light; keep voice tests private.

## Also needed

- USB-C data cable, adequate USB power, PETG, thin foam, mic gasket, tie and optional feet. Use the [breakout body](../hardware/cad/stl/yamper_v2_breakout_body.stl), direct rear drawer and four shared clamps. No printed knob, dock or USB extension.
- 12 M3 × 8 self-tapping screws for plastic, three M1.6 × 10 machine screws, three nuts and three 3 mm insulating spacers. Check the hardware supplied with both panel controls.
- **No battery selected or ordered on this list.** The Kiwi LP503562 was out of stock at the sourcing check. It is only an optional [dock study](../hardware/docs/V2_FIT.md#battery-limits-not-approval), not a direct USB part. Do not connect a cell.
