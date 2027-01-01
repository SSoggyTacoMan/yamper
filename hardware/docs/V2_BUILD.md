# Build Yamper V2

**Direct USB-C edition** · LilyGO T8-S3 H669 V1.2 · 94 × 90 × 53 mm

**Legacy hardware guide, not the requested no-solder build.** The [replacement BOM](../../docs/V2_BOM.md#no-solder-replacement-route--checked-30-december-2026) recommends a factory-headered board, a 3.3 V-verified dial and a factory-headered OLED fallback. This guide's wiring, USB opening and mounts do not fit those parts.

[Parts and connector checks](../../docs/V2_BOM.md) · [Print with wiring sheets](V2_BUILD.pdf) · [Offline tracer](../wiring/v2.html) · [Breakout fit](V2_FIT.md#breakout-parts)

![Exploded view: front shell, controls, face modules, clamps, amplifier, board and drawer](../images/v2-exploded.png)

### Start with the face, not the case

Get both eyes moving on the table. After the dial passes its voltage check, use a ten-second timer to test the speaker without Wi-Fi. The orange case views are CAD renders of the older dial and mic mount; use the **product photos** in stages 03 and 08 for the selected parts.

| Stage | What to prove before moving on |
|---|---|
| 02–03 · Parts and fit | The cable seats, the dial returns and nothing presses on the glass. |
| 04–05 · First boot | The eyes read **Timer** on the left and **Set** on the right. |
| 06–07 · Audio | The speaker beeps offline. A private echo test checks the mic separately. |
| 08–09 · Assembly | The drawer closes by hand and the side plug clears the wall. |
| 10 · Final checks | The same tests still pass with the back fitted. |

> **USB only. Leave the battery disconnected.** Leave the dial unplugged until its 3.3 V compatibility is verified.

## 02 / Lay out the parts

![Real parts, not to scale: T8-S3 with two loose header strips, EC11 with the supplied black and blue knob, round INMP441 and purple MAX98357A with a green terminal](../images/v2-photo-parts.jpg)

| Qty | Part | Check before buying |
|---|---|---|
| 1 | LilyGO T8-S3 H669 | V1.2. Plan for a shop to solder both 15-pin rows: 30 joints. |
| 2 | SH1106 OLED · 001709 | Confirm four pins fitted behind each 1.3 inch eye. Both at `0x3C`. |
| 1 | Talk button · 007850 | 16 mm momentary, white 3–6 V ring. Verify terminals; do not assume a cable. |
| 1 | EC11 · p1911998 | Breakout with pins and knob. Check nut and washer. Listed for 5 V. |
| 1 | INMP441 · p1933434 | Pre-soldered pins on the sound-hole face. |
| 1 | MAX98357A · p1924314 | Pre-soldered header opposite the screw terminal. |
| 1 | Enclosed 2535 / 3525 | 35 × 25 × 6.5 mm, 4 Ω, 3 W. Keep the second speaker as a spare. |

### Fasteners and supplies

- **12 M3 × 8 self-tappers for plastic:** 4 eyes, 2 speaker, 1 mic, 1 amp, 4 back. Hand-tighten.
- **Board:** 3 M1.6 × 10 machine screws, 3 nuts and 3 [insulating spacers](V2_FIT.md#shared-dimensions-and-legacy-parts), 3 mm high.
- **Wiring:** 40 × 20 cm female-to-female jumpers, matching button loom, insulated splitters and labels. For [bench splits](../../docs/V2_BOM.md#before-paying), add male-to-female leads and a breadboard.
- **Optional light:** 2N3904 NPN, 330 Ω, 2.2 kΩ and 100 kΩ resistors, insulated support.
- **Finishing:** thin foam for the eyes, mic seal and speaker, cable tie and optional feet.

### Tools

PETG printer, calipers, multimeter with continuity mode, small drivers, nut tools, cutters, strippers, eye protection, soft mat, USB-C **data** cable and computer. Work on a dry, nonconductive surface.

> **Sort the screws now.** The small machine screws go through the board into nuts. The larger screws bite into printed plastic only. Never enlarge the board holes.

## 03 / Print the fit gauges

Print at **100% scale** in the supplied orientations. Let the parts cool. Keep USB unplugged.

![Bits and Parts EC11 breakout without its knob and a close-up of the five positions marked GND, S1, S2, Key and 5V. Fit the supplied cap last.](../images/v2-photo-dial.jpg)

![Flat controls gauge and screw stack through board, spacer, shelf and nut](../images/v2-fit-map.svg)

1. **[Controls gauge](../cad/stl/yamper_v2_breakout_controls.stl) · 3 g / 8 min.** Check threads, washer, nuts, button plug and dial with jumpers. Try the supplied cap. It must turn, press and spring back freely.
2. **[Board and USB gauge](../cad/stl/yamper_v2_direct_board_gauge.stl) · 6 g / 25 min.** Support the edges so the nuts hang free. Fit all three spacers as shown. Adjust the slots and test your actual cable both ways. The plug must seat fully without lifting the PCB. The [smaller coupon](../cad/stl/yamper_v2_direct_coupon.stl) tests the hood only.
3. **[Face gauge](../cad/stl/yamper_v2_direct_face_gauge.stl) · 27 g / 65 min.** Test both displays and speaker with [eye](../cad/stl/yamper_v1_eye_clamp.stl) and [speaker](../cad/stl/yamper_v1_speaker_clamp.stl) clamps. Ignore the old mic seat.
4. **[Mic gauge](../cad/stl/yamper_v2_breakout_mic.stl) · 3 g / 26 min.** Try the [mic clamp](../cad/stl/yamper_v1_mic_clamp.stl) with plugs fitted. Check the port and socket clearance as in stage 08.

### Queue the full case only after the bench checks

- **[Breakout body](../cad/stl/yamper_v2_breakout_body.stl)** face down, [drawer](../cad/stl/yamper_v2_direct_back.stl) and [amp clamp](../cad/stl/yamper_v1_amp_clamp.stl). Reuse the three face clamps. No printed knob.
- A1 mini: 0.4 mm nozzle, 0.20 mm Standard, generic PETG, textured PEI, three walls, 15% infill, no supports or brim. Shell alone: about **70 g / 2 h 41 min**.

> **Stop if anything binds.** Check print scale, the real part and the [fit allowances](V2_FIT.md#direct-usb). Do not force the plug, bend a PCB or scale the whole shell to fix one hole.

## 04 / Make the harness

Use the [signal map](../wiring/v2.svg), [power sheet](../wiring/v2-power.svg) or [offline tracer](../wiring/v2.html). Match **pin names**, not jumper colours.

T8-S3 component side up, USB-C toward you, microSD on the right (photo in stage 05). Left row: GPIO1 to GND. Right: GND to +5V. If different, stop and check the revision.

1. **Check fitted headers.** Long pins up on the T8-S3, away from the glass on both eyes, toward the sound hole on the mic. Label eyes L/R as seen from the front.
2. **Button.** Use a matching loom. COM to NO must close only on press. Insulate NC and each lamp wire. Never push female plugs into lever clamps.
3. **Dial marked 5V.** With the ESP disconnected, have a helper verify 3.3 V operation. S1, S2 and KEY must stay within 0–3.3 V through turns and presses. Otherwise leave the dial disconnected and skip dial tests.

### Make three separate distribution points

| Board rail | Connect these branches when their stage calls for them |
|---|---|
| GND | Both eyes, talk COM, verified dial GND, mic GND and L/R, amp GND, driver emitter and pull-down return |
| 3V3 | Both eyes, mic VDD and only a verified 3.3 V dial supply |
| +5V | USB output for amp VIN and ring resistor only. Check current first. |

![Real 20 cm Dupont leads and a socket close-up. Each female end mates with one male header pin. A single lead cannot split a signal.](../images/v2-photo-leads.jpg)

![Two separate Y cables: GPIO14 to SCK and BCLK, GPIO15 to WS and LRC](../images/v2-clock-splits.svg)

Use one Y loom or breadboard row per clock. Check continuity within each trio, **never between them**. Insulate loose ends. Leave amp, mic and light off for first boot.

> **Unplug USB before rewiring, even with the switch off.** Check unpowered rails for shorts and stray strands. Never put 5 V on a GPIO or feed another supply into +5V.

## 05 / Flash and test the eyes

![LilyGO T8-S3 front and back. Wire from the component side with antenna up, USB-C down, IO1 at upper left and microSD at right. Read V1.2 on the back, then flip back before wiring.](../images/v2-photo-board.jpg)

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). Run from the repository root (`yamper/`), not `yamper/v2/`. For offline boot use a fresh board without `firmware/include/local.h`. Reflashing may retain saved Wi-Fi settings.

1. Close serial monitors. Connect **only the T8-S3** by USB. Identify the new port.

```sh
uvx --from platformio pio device list
uvx --from platformio pio run -d firmware -e t8-s3
```

2. Replace the sample port. This overwrites the board firmware. Wait for success.

```sh
uvx --from platformio pio run -d firmware -e t8-s3 -t upload \
  --upload-port /dev/cu.usbmodem101
```

### Connect just the eyes and controls

Unplug USB. Each OLED gets **3V3 and GND**. Both use `0x3C`, each on its own bus. Connect the switch returns from stage 04. GPIO numbers below are not header positions.

| Part | Signal pins | Check |
|---|---|---|
| Left OLED | SDA → 8, SCL → 9 | `Wire` |
| Right OLED | SDA → 1, SCL → 2 | `Wire1` |
| Talk switch | NO → 5, COM → GND | LED leads still isolated |
| Verified EC11 only | S1 → 39, S2 → 40, KEY → 41 | 3V3 and GND |

Reconnect USB without holding either control. Expect two half-closed offline eyes. Turn the dial for a volume bar. Tap to mute, then tap again to unmute. Set a low, nonzero volume and wait two seconds for it to save.

> **Prove left and right:** hold the dial for 0.7 seconds, then release. With no timer running, the left eye should say **Timer** and the right **Set**. Press talk to leave the menu. This checks the switch without recording. If reversed, unplug and swap the two eye signal pairs, not the power pins.

## 06 / Hear the first beep

![MAX98357A screw side and pin side. In the screw-side photo the left screw is OUT minus and the right is OUT plus. The seven signal and power pins project from the other side.](../images/v2-photo-amp.jpg)

**Unplug USB before each addition.** Match the screw-side photo to sheet 2 before turning the amp over to plug in the leads. Keep the speaker away from your ears.

| T8-S3 | INMP441 mic | MAX98357A amp |
|---|---|---|
| 14 · bit clock | SCK | BCLK |
| 15 · word select | WS | LRC or LRCLK |
| 16 · input | SD | No connection to 16 |
| 17 · output | No connection to 17 | DIN |

1. Use the two short, separate clock splits from stage 04. Do not split the data lines.
2. Mic VDD to 3V3, GND and L/R to ground for left audio. **Mic SD is data. Amp SD is shutdown.** Leave amp SD and GAIN open only with a verified enable pull-up and suitable default gain.
3. Connect **one** speaker across OUT+ and OUT−, never ground. Check for stray strands. Verify USB supply, cable and board current limits before connecting amp GND and VIN.

### Run the timer test

At low volume, hold the verified dial for **Timer / Set**. Release, tap, turn to **00:10** and tap. Expect **LEFT / 00:10**, then **TIME / UP!** and beeps. Talk dismisses; turning snoozes.

### Add the recording light with USB removed

Check transistor leg order in its datasheet. [Sheet 2](../wiring/v2-power.svg) shows connections, not leg order.

- GPIO6 → 2.2 kΩ → base. Connect 100 kΩ from base to emitter. Emitter → GND.
- +5V → 330 Ω → LED+. LED− → collector. Verify the ring rating and current. Secure and insulate the circuit so it cannot touch the board or short against the button.

> **Stop for heat, resets or falling supply voltage.** Disconnect USB and isolate the last addition. A beep proves speaker output, not microphone capture. Without a verified driver, leave GPIO6 and the lamp disconnected; there will be no recording light.

## 07 / Check the mic by echo

**Optional for an offline build.** Do this before closure if you have a bridge host ready. Echo sends your recording over the network to your own computer and plays it back. It does not require a dashboard, AI keys or `--live`.

### Prepare a private bench host

Use Python 3.11+, a trusted computer and 2.4 GHz Wi-Fi. The board must be able to resolve the bridge hostname, reach the host on TCP 8765 and sync time. You need a matching TLS certificate chain, its private key on the host only, and the public root CA. If those are missing, stop at the offline test; do not disable TLS verification.

From the repo root, create the environment if needed. Replace the example LAN IP, hostname, serial port and certificate paths. Use the same shell for provisioning and the bridge so they share the token. Generate a new token only for a new setup; retain it privately for restarts.

```sh
python3 -m venv software/.venv
PY=software/.venv/bin/python
"$PY" -m pip install -r software/requirements.txt pyserial
export YAMPER_DEVICE_TOKEN="$(openssl rand -hex 32)"
```

### Provision first, then start echo

1. Close the serial monitor. Hold the dial during reset until **USB / WAIT**, then release. You have two minutes. Run the command and enter the Wi-Fi details at the prompts. Use a single public PEM root, at most 3,072 bytes.

```sh
"$PY" -m v2.provision /dev/cu.usbmodem101 \
  --host bridge.example.org --ca "$HOME/yamper/root.pem"
```

2. At **SAVE?**, tap the dial within 30 seconds. Talk cancels. **DONE** means the board stored the settings, not that it connected. The board stores these credentials unencrypted.

```sh
PYTHONPATH=software "$PY" -m v2.bridge --host 192.168.1.20 \
  --cert "$HOME/yamper/fullchain.pem" --key "$HOME/yamper/key.pem"
```

3. Wait for the eyes to open. Hold talk, say “test one two” and release. Check for speech dots, the ring during capture if fitted, and your voice coming back. Tap talk during playback to cancel. Speaker mute does **not** disable the mic.

> **No echo?** First check whether the eyes opened. If not, check network, DNS, time, certificate name, root and token. If the timer beeps but speech dots never appear, check the mic wiring and sound hole. See [USB setup](../../v2/README.md#usb-network-setup) before changing credentials.

## 08 / Assemble the face

Unplug USB. Lay the stage 03 shell **face down** on a soft mat. Top holes away from you, USB opening on **your left**. The eye labels refer to the front view.

![Inside the shell: the right OLED is on your left, speaker below and mic to your right](../images/v2-face-map.svg)

![Both sides of the pre-soldered INMP441. Long pins and the small centre port face the grille. The silver chip faces you and fits under the clamp relief.](../images/v2-photo-mic.jpg)

1. **Speaker · 2 screws.** Opening toward the mouth, leads through the upper gap or side notch. Keep them out of the clamp. A 6.5 mm speaker leaves 0.3 mm for padding.
2. **Mic · 1 screw.** Plug in both rows first. Point the pins **toward the grille**, one row each side of the tube. Route wires sideways. Seal the rim with thin foam, leaving the hole clear. Seat the disc in the lower guide, clamp relief over the silver chip.
3. **Eyes · 4 screws.** Seat clean glass between the rails, headers up, ribbons in the bottom gaps. Pad only bare PCB edges. Fit the clamp with the close screw pair up. Tighten evenly. Stop if glass or boards flex.
4. **Button.** Fit from outside with the seal under the bezel. Hand-tighten the nut before attaching the matching loom. Check lead clearance.
5. **Dial.** Bring the uncapped module through the back, pins down on the USB side. Lift the shaft through the flat roof. Fit washer and nut. Support the body and fit the supplied knob. Check full return.

> **Check:** eye leads bend down, ribbons are free and the speaker wires reach the amp. Never use screws to flatten a bowed board.

## 09 / Fit the drawer and close the shell

![Drawer CAD viewed from inside: amplifier at upper left, antenna left and USB-C right](../images/v2-drawer.png)
![Product photos rotated to match the drawer: the amp header sits at the top, pins facing the eyes; the T8-S3 lies component side up with USB-C pointing right](../images/v2-photo-drawer.jpg)

### Board first, amplifier second

1. **Board · 3 machine screws.** Set the detached drawer on the bench as shown, looking toward its inside wall. Antenna left, USB-C right. Lower the board onto the three 3 mm insulating spacers. Screws go down through PCB, spacers and shelf; nuts go underneath. Align with the slots before tightening. Keep solder tails, switches and the unused battery socket clear.
2. **Amplifier · 1 M3 × 8 screw.** Secure the speaker wires while you can reach the screws. The green terminal goes at the bottom, facing the rear wall, wires down. The seven pins sit at the top, pointing toward the eyes. Bring the board straight into the raised rails and fit the short bridge clamp.
3. **Dress the wires.** Reconnect by label. Lace slack through the two slots on the left tab. Leave a gentle loop for opening. Keep wires away from the antenna, dial, vents, screw posts and USB port. Check that nothing rests on exposed contacts.

### One last open test

With both halves supported and clear of metal, check the rails again. Power up and repeat the menu and ten-second timer checks. If available, repeat echo. **Unplug the side cable completely before moving the drawer.**

4. Slide the drawer straight in by hand. If it springs back, withdraw it and move the bundle. Never pull the halves together with screws. When flush, fit the **4 back screws** evenly. Add feet if desired.

> **Check the port before powering up.** With the far end disconnected, the cable should seat both ways without moving the board or levering on the housing. Remove it before sliding the drawer, every time.

## 10 / Check the finished build

![Assembled direct-USB Yamper with cable entry on the viewer's right](../images/v2-front.png)

### Sign off at the bench

- [ ] The plug seats easily. No rattles, lifted rear corners or pinched insulation.
- [ ] Both eyes animate. Holding the dial shows **Timer** on the left and **Set** on the right with no active timer. Talk exits the menu.
- [ ] Clockwise raises volume; mute and unmute work. The knob always springs back.
- [ ] A ten-second timer counts down, beeps at low volume and stops on a press.
- [ ] If connected, echo is intelligible. The fitted ring lights during capture and goes dark afterward. Mark untested features as pending.

### Find the first failed check

| Symptom | Check next, with USB removed before rewiring |
|---|---|
| No upload port | Try a known data cable directly on the computer. Compare the port list with and without the board. Close other serial tools. |
| Blank or swapped eye | Wake with a button. Check VCC/GND order, `0x3C` on both, then the 8/9 and 1/2 pairs. Test one module at a time. |
| Dial backwards or USB WAIT at boot | Swap S1/S2 for reversed travel. For unexpected setup, check a stuck knob or short between GPIO41 and ground. |
| Timer visible but silent | Unmute, raise slightly, then check VIN, DIN 17, both clocks, amp enable and the two speaker terminals. |
| Echo muffled or absent | Check gasket alignment, L/R to GND, SD 16 and the two clock joints. Offline talk alone cannot test the mic. |
| Plug rubs or back will not sit flat | Remove USB, reopen, check spacer height and route slack to the side. Do not mix old and new drawer parts. |

**To reopen:** unplug USB, remove four rear screws and draw the tray out only as far as the wires allow. Support both halves before unplugging connectors by their housings. For voice and optional services, continue with the [V2 bridge guide](../../v2/README.md#connect-a-board).

Build date: \_\_\_\_\_\_\_\_\_\_   Board revision: \_\_\_\_\_\_\_\_\_\_   Checks still open: \_\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_

**Photo credits:** [LilyGO T8-S3](https://wiki.lilygo.cc/products/t8-series/t8-s3/) and Bits & Parts [dial](https://www.bitsandparts.nl/rotary-encoder-pulsgever-ec11-op-breakout-met-knop-20mm-p1911998), [mic](https://www.bitsandparts.nl/inmp441-mems-i2s-microfoon-module-voorgesoldeerde-pins-p1933434), [amp](https://www.bitsandparts.nl/Audioversterker-3W-Class-D-I2S-Breakout-MAX98357A-p1924314) and [jumpers](https://www.bitsandparts.nl/en/breadboard-jumper-cables-dupont-20cm-female-female-40pcs-p121050). Product photos are cropped, rotated or annotated for identification, not to scale. Rights remain with the respective owners.
