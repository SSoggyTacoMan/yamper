# V2 fit print: choose one drawer

**These prints fit the legacy T8-S3/p1911998 build, not the [no-solder replacement route](../../docs/V2_BOM.md#no-solder-replacement-route--checked-30-december-2026).** The recommended LABL14 board, KY-040 dial, fallback OLEDs and any new button need new measurements and revised gauges before anything here is printed for them.

For the complete parts list, wiring, first boot and assembly sequence, follow the [direct USB-C build guide](V2_BUILD.md).

**Start with the [breakout shell](#breakout-parts)** for the [current V2 parts list](../../docs/V2_BOM.md).
The cable plugs straight into the board from the right as you look at the
eyes. No battery, panel socket, internal extension or dock needed.
The [dock variant](#rear-usb-for-the-v1-dock) uses a different body and back.
Both keep the 94 x 90 x 53 mm shell, 40 mm eye spacing and the same front clamps.

![Direct USB rear panel with sunrise vents and side cable opening](../images/v2-back.jpg)

These are **fit prototypes**. The STEP assemblies contain clearance volumes,
not measured replicas. Cart contents do not establish what was purchased.
Do not mix the old strap drawer with the new shell: USB moved up 3 mm.
Use the [V2 wiring sheet](../wiring/v2.pdf) and [bench checks](../../v2/README.md#usb-bench-wiring), with the two displays
on separate buses at **0x3C**. Do not follow the Pi pinout.

## Direct USB

### Breakout parts

Use this combination for the pre-soldered mic and encoder. The existing pictures show the **older** bare dial, not the supplied black/blue knob. Both direct shells use the same T8-S3 drawer. The board has not been changed to the proposed Ben board.

1. Print the [flat controls gauge](../cad/stl/yamper_v2_breakout_controls.stl) and [mic gauge](../cad/stl/yamper_v2_breakout_mic.stl) in the supplied orientations. Test the modules **with** jumper sockets. Check button depth including the actual cable, dial nut, underside components, full push and return, and pin direction. The gauge tests the two panel holes, not every wall or cable clearance.
2. For the mic, print the [mic clamp](../cad/stl/yamper_v1_mic_clamp.stl). Plug the leads in first. Look into the open back: long pins run **toward the grille**, one vertical row on each side of the narrow sound tube. Guide the leads out sideways, not across the port. Use a thin foam seal on the tube rim only, seat the disc against the lower guide and fit the clamp over the chip. Check sound with the gauge against the loose mic: a longer acoustic passage may change sensitivity.
3. Check the [board gauge](../cad/stl/yamper_v2_direct_board_gauge.stl) and use the [face gauge](../cad/stl/yamper_v2_direct_face_gauge.stl) for **eyes and speaker only**. Ignore the old mic seat there. Confirm the [electrical checks](../../docs/V2_BOM.md#before-paying) before connecting the dial.
4. After fit and bench tests, print the [breakout body](../cad/stl/yamper_v2_breakout_body.stl) face down, [direct back](../cad/stl/yamper_v2_direct_back.stl), [eye](../cad/stl/yamper_v1_eye_clamp.stl), [speaker](../cad/stl/yamper_v1_speaker_clamp.stl), mic and [amp](../cad/stl/yamper_v1_amp_clamp.stl) clamps once each. No printed knob. See the [breakout STEP assembly](../cad/step/yamper_v2_breakout_fit.step).

**Geometry assumptions, in mm**

- [p1911998 dimensioned photo](https://www.bitsandparts.nl/partpics/0001ROTARYENCODER_EC11_20MM_BREAKOUT%5E3_hi.jpg): 23 across board, 15 across cap, 33 and 42 overall spans. [Listing](https://www.bitsandparts.nl/rotary-encoder-pulsgever-ec11-op-breakout-met-knop-20mm-p1911998): 20 shaft, 13 moving, diameter 6. Its 30 × 15 × 12 including pins repeats the [bare encoder description](https://www.bitsandparts.nl/rotary-encoder-pulsgever-ec11-20mm-p1911600); do not use that as the breakout envelope. The photo shows a split shaft. The 15 cap is wider than the old 14.4 recess.
- Flat panel: dial centre X 24, Y 37.5, 7.3 bore. Assumed centred 23 disc, 1.6 PCB, 7 body, 7 thread, 2.5 nut/washer stack, cap underside 8 above the panel's inner face, 0.8 press travel. Aim the downward header toward the USB side (+X). Bring the uncapped dial through the open back, then lift the shaft through the panel. Do not use the D-shaft knob. Measure the real cap depth and any offset before tightening.
- [p1933434 header side](https://www.bitsandparts.nl/partpics/0001INMP441-SOLD%5E2_hi.jpg): assumed 14 disc, 1.6 PCB, 7.62 between rows. Face at Y 25, **20 farther back** than the loose-pin mic. The 4.6 wide tube leaves just 0.24 per side with 2.54 wide sockets. Assumes 2.5 header + 14 socket + 4 first bend. Check housing width, rear solder tails, clamp and foam. If the long pins differ from the photo, stop and recheck the mount.
- A1 mini PETG estimates with the profile below: controls 2.92 g / 8 min, mic 3.34 g / 26 min, shell 70.39 g / 2 h 41 min. Harness, speaker connector, driver and button plug volumes remain unverified.

### Legacy bare dial and loose-pin mic only

The following recessed shell and gauges are **not** for the p1911998 + p1933434 pair.

**Test the following before printing the case.** Use the final material, no
scaling and the orientations in the files. Disconnect USB and the cell.

1. [Board and port gauge](../cad/stl/yamper_v2_direct_board_gauge.stl)
   (about 6 g, 25 minutes). This is the actual slotted deck and side opening
   in one fixture. Mount the board with the hardware below. Support the edges
   so the nuts clear the table. Check that the plug seats fully in both
   orientations without bending the board or leaning on the wall. If checking
   **only** the cable hood, use the [4.2 mm reach gauge](../cad/stl/yamper_v2_direct_coupon.stl)
   instead. It cannot verify port alignment.
2. [Controls gauge](../cad/stl/yamper_v2_direct_controls.stl) (about 3 g,
   9 minutes). With the large hole on the left: 16.6 button, 7.3 encoder
   bushing, then D sockets with 0.05 / 0.15 / 0.25 radial clearance. The
   [knob](../cad/stl/yamper_v2_ec11_knob.stl) uses the middle fit. Verify the
   flat, nut, free rotation and push return. Don't force it. The panel bores
   print sideways on the actual shell, so check them there too.
3. [Face gauge](../cad/stl/yamper_v2_direct_face_gauge.stl) (about 27 g,
   65 minutes). Fit both OLEDs, mic and speaker with their clamps. Check all
   pixel corners, connector direction, the acoustic port and lead exit.
   Use the V1 [eye](../cad/stl/yamper_v1_eye_clamp.stl),
   [speaker](../cad/stl/yamper_v1_speaker_clamp.stl) and
   [mic](../cad/stl/yamper_v1_mic_clamp.stl) clamps; reuse them in the case.
4. Print the [body](../cad/stl/yamper_v2_direct_body.stl) **face down**, then
   [the back, four clamps and knob together](../cad/print-plates/yamper_v2_direct_back_and_clamps.stl).
   If reusing the face clamps, print the [back](../cad/stl/yamper_v2_direct_back.stl),
   [amp clamp](../cad/stl/yamper_v1_amp_clamp.stl) and knob separately.
   Don't rotate the parts or rescale the plate. The angled rear edge of the
   side opening avoids a long unsupported bridge.

### Shared dimensions and legacy parts

Compare against the [breakout assembly](../cad/step/yamper_v2_breakout_fit.step) or [legacy direct USB assembly](../cad/step/yamper_v2_direct_fit.step).
X increases to your right looking at the eyes, Y towards the back, Z up.
All dimensions are in mm. Listing sizes are **not manufacturing tolerances**.

| Part | Listing or selection | CAD allowances and checks on receipt |
| --- | --- | --- |
| [TinyTronics 005881, H669 V1.2](https://www.tinytronics.nl/nl/development-boards/microcontroller-boards/met-wi-fi/lilygo-t8-s3-esp32-s3-16mb-flash-8mb-psram) | 62 x 26, 2 mm holes. [LilyGO](https://wiki.lilygo.cc/products/t8-series/t8-s3/) says approximately 63 x 26 x 7 overall. | Test both lengths with USB end fixed at X 41. PCB Y 19 to 45, underside Z 18.5, assumed thickness 1.6. Measure hole centres, underside socket, switches and solder tails. |
| USB-C | Offset towards microSD in [board photos](https://github.com/Xinyuan-LilyGO/T8-S3/blob/main/image/1.jpg); no connector datum drawing confirmed. | Estimated face X 42.8, centre Y 34.5, Z 21.6. Rounded 18 x 12 opening plus slope. A 14 x 8 rounded hood has 2 mm nominal clearance, also tested at four combinations of +/-0.7 in Y and Z. |
| 2 x [001709 SH1106](https://www.tinytronics.nl/nl/displays/oled/1.3-inch-oled-display-128%2A64-pixels-wit-i2c) | 37 x 34 seller PCB vs 35.4 x 33.5 in the [linked drawing](DESIGN.md#eye-alignment). | Both outlines tested at 2.6 and 3.2 thickness. The 35.1 x 23.6 seats locate 34.5 x 23 glass, not PCB edges. Check glass offset and folded ribbon. |
| [007850 reset button](https://www.tinytronics.nl/en/switches/manual-switches/push-buttons-and-switches/metal-push-button-16mm-reset-with-3-6v-white-led) | 16 mounting diameter, 28 deep, white 3-6 V LED. | Reserve 28 **below** bezel plus 8 for leads. Assumes 18 bezel, 22 nut envelope, 2.6 wall. Check terminals and nut; a plug-on harness is not modelled. |
| Legacy [000469 EC11](https://www.tinytronics.nl/en/switches/manual-switches/rotary-encoders/rotary-encoder-ec11-20mm) | 20 mm push type. Seller links EC11-1S-D7-6.5; exact shaft drawing not verified. | Assumes 20 from mounting surface, 6.5 thread length, 6 D shaft, 4.5 across flat for at least 7 length, body up to 13 x 13 x 7. Not for a splined shaft. |
| Legacy [INMP441 p1924326](https://www.bitsandparts.nl/INMP441-MEMS-I2S-Microfoon-module-p1924326) | Round module, loose pins. | Assumes 14 diameter, 1.6 PCB and 7.62 between rows; 14.6 seat. This version requires long pins on the chip side. |
| [MAX98357A p1924314](https://www.bitsandparts.nl/Audioversterker-3W-Class-D-I2S-Breakout-MAX98357A-p1924314) | [Seller drawing](https://www.bitsandparts.nl/partpics/0001MAX98357A%5E4_hi.jpg): 17.5 across pins x 18.8. [Pre-soldered header opposite terminal](https://www.bitsandparts.nl/partpics/0001MAX98357A%5E2_hi.jpg). | 18.1 x 19.4 seat, 12 behind PCB. Assumes 1.6 board, terminal up to 8 wide x 10 high, up to 2 solder projection. Check screw access **before** seating. |
| [2535 / 3525](https://nl.aliexpress.com/item/1005007640238935.html) | 35 x 25 x 6.5 enclosed, 4 ohm, 3 W. One installed; second spare. | 35.6 x 25.6 pocket, 6.8 to clamp. Only 0.3 for compressed foam. Route leads up or through the new right-side notch. Check actual wire exit and speaker thickness. |
| [Female jumpers p121050](https://www.bitsandparts.nl/en/breadboard-jumper-cables-dupont-20cm-female-female-40pcs-p121050) | 200 long. | T8 and amp reserve 2.5 header plastic + 14 socket + 4 first bend. Measure plug length. The full wire bundle, splices and LED driver are not modelled. |
| Optional [LP503562](#battery-limits-not-approval) | 65 x 35.5 x 5.2 maximum excluding leads. | Dummy in the **dock** variant only. No cell in direct USB. The 2.0 plug does not fit the board's 1.25 connector. |

![Direct drawer with raised amplifier and three board fixings](../images/v2-drawer.png)

[Front view](../images/v2-front.png) · [Exploded view](../images/v2-exploded.png) ·
[Clearance model](../images/v2-drawer.jpg)

**Assembly.** The picture simplifies the electronics and shows bare headers.
The STEP model reserves both full rows of female plugs plus 4 mm for the first
wire bend. The harness, adhesive and bands are not included in the print.

- Fit the face as in the [V2 body sequence](V2_BUILD.md#08--assemble-the-face), using V2 wiring.
  Install the eye clamp before the button and encoder. Use insulated, correctly
  terminated control leads; female jumpers are for male headers, not switch lugs.
- **Extra mounting hardware:** three M1.6 x 10 screws, three 3 mm insulating
  spacers and three nuts. Model limits: head diameter 3.6 x 1.6 high, spacer
  and nut diameter 4.4 maximum, nut height 2 maximum. Check the kit against
  your board before buying. The 4 x 2.6 slots use estimated centres at
  (-19.4, 21.1), (-19.4, 42.9), (38.9, 42.9). Do not drill the PCB.
- With the drawer out, lower the board onto the spacers **before** the amp.
  USB right, antenna left. Fit screws down through the board and nuts beneath
  the shelf. Check solder tails, the battery socket and reset switch. Align the
  USB end with the gauge, then tighten gently. Confirm plugging in cannot move it.
- Connect the speaker to the amp while its terminals are accessible. Place
  the green terminal **toward the rear wall at the bottom**, wires exiting
  down; the seven pins at the top face the eyes. Bring the PCB straight into
  the raised rails from the front. Fit the bridge clamp with an M3 x 8 screw.
- Lace slack from the 20 cm jumpers through the two slots on the left tab.
  Leave a service loop, not a coil on the antenna. Verify the case closes
  freely and the wires clear the dial, mic, screw columns and ventilation.
  Check data as well as power. **Unplug before sliding the drawer out.**

Bambu Studio 02.09.02.65 estimated **71 g / 2 h 41 min** for the body and
**35 g / 1 h 50 min** for the combined plate. A1 mini, 0.4 nozzle, textured
PEI, Generic PETG, 0.20 Standard, three walls, 15% infill, no brim or supports.
These are slicer estimates, not physical prints. The gauges are extra.

## Rear USB for the V1 dock

Use this version only with the short internal extension. The side USB build
has no rear socket and must not be pushed onto a dock plug.
The dock version retains its original shallow amp pocket. It is **not** the
mount for the pre-soldered p1924314 or the upright jumper build above.

1. Print the [32 x 16 x 3 mm connector coupon](../cad/stl/yamper_v2_usb_coupon.stl)
   and the [V1 fit face](../cad/stl/yamper_v1_fit_test_face.stl). Check the
   display glass, mic, speaker and clamp fit as in [Printing](PRINTING.md).
   Use separate I2C buses, **both displays at 0x3C**. Do not follow the Pi wiring.
2. Check both orientations of the actual USB-C plug, including its moulding,
   against the coupon. Verify full insertion and retention. If the panel is
   too thick or the flange differs, adjust `port()` and print another coupon.
3. Print the [V2 back](../cad/stl/yamper_v2_back.stl) flat side down. Reuse
   the V1 body, eye, speaker, mic and amp clamps, knob and dock. Skip the Pi
   drawer and keeper. The V1 combined small-parts plate includes the wrong back.
4. Print the [LP503562 dummy](../cad/stl/yamper_v2_lp503562_dummy.stl) flat,
   at 100% scale. Measure it before testing. This is a rigid gauge, not a
   spacer to leave in the case or a model of the leads.

### Before buying the internal cable or cell

All dimensions are in mm. X increases to the right when looking at the eyes;
Y runs from the face to the rear, Z from the feet to the top. Inspect the
[assembly model](../cad/step/yamper_v2_fit.step) and compare with calipers.

| Feature | Model assumption | What to check |
| --- | --- | --- |
| T8-S3 V1.2 | 62 x 26 x 1.6 PCB, X -36.5 to 25.5, Y 21 to 47; underside Z 10 | 2 mm insulated spacers above shelf, solder joints, TF slot, reset/boot access and board retention |
| Right-angle USB plug | Extends at most 12 beyond the PCB end, 12 wide and 6 high, Y 30.5 to 42.5, Z 10.1 to 16.1 | 1.03 nominal shortest distance to the corner post. Do not force an oversized hood. |
| Rear socket | Centre X -20.5, Z 20.06, 13.2 x 7.6 window, 20 hole pitch, 2.8 clearance and 5.4 countersinks | Low-profile data-capable panel extension, socket body up to 14 x 8 x 16 deep, flange 26 x 8 x 2; verify thread, screw length and pocket depth. |
| Board components under socket | Top Z 15, socket bottom Z 16.06 | 1.06 nominal gap. Measure the actual tallest component and any cable or solder insulation. |
| LP503562 dummy | 65 x 35.5 x 5.2, X -25 to 40, Y 13.75 to 49.25, Z 31 to 36.2 | Only 0.75 to the rear panel and 0.95 to the speaker clamp in Y. Check the whole drawer stroke with leads, ties and a 1 mm dummy support. |
| Dial | V1 recessed 15 mm shaft and 5 mm thread | Check the actual EC11 shaft flat, press travel, tab depth and nut access before committing to the body. |

The extension, spacers and straps are additional parts not priced in the
[initial basket](../../docs/V2_PLAN.md). A direct rear-facing board would
need more depth than this shell provides. For bench work, omit the back
and use a direct USB cable instead.

### Dock trial assembly

- Fit the face components and top controls using the [body sequence](ASSEMBLY.md#body).
  Use the [V2 pin map](../../v2/README.md#usb-bench-wiring), not V1 addresses
  or power rails. Bench-test both displays before closing the case.
- Thread narrow insulating straps through the lower shelf slots. Position
  supports under bare PCB only. Keep straps off the switches and components.
  Face USB to the right. Use low-profile insulated leads instead of assuming
  upright headers fit. The model does not include solder tails or wiring.
- Retain the rear socket with its own flange hardware. Secure the slack
  extension to the two small slots in the upper shelf, not to the board port.
  Leave a bend radius and service loop. Avoid the antenna end, OLED ribbon,
  mic and screw paths. Mount the amplifier in the V1 pocket with its clamp.
- Place the dummy on a 1 mm insulating pad on the upper shelf. Thread two
  soft bands lengthwise through the 1.6 x 7 slots at opposite ends. Check
  that the dummy cannot slide forward into the speaker clamp. Mock up the
  pack's 100 +/- 5 mm leads, plug and adapter separately; they are not in
  the CAD. Do not route them through the narrow rear gap.
- Check the antenna clearance from the port flange, battery and cables.
  Compare RSSI open and closed. The CAD test **does not** predict RF, heat,
  deformation or electrical clearance. Use the upper shelf slots only with
  a dummy until cell retention, expansion clearance and thermal protection
  have been reviewed for a specific cell.
- Slide the drawer in without resistance. Verify the four corner screws,
  charging plug alignment in the dock and easy removal. Check USB data as
  well as power. Test the recording light, speakers, quiet speech, button
  interruption and one offline alarm on USB power.

## Battery limits, not approval

The [Kiwi listing](https://www.kiwi-electronics.com/nl/lithium-polymer-li-po-accu-3-7v-1200mah-1045)
is **KW-2152, PKCELL LP503562**, not 104550. The
[pack drawing and ratings](https://www.kiwi-electronics.com/image/catalog/pdf/LP503562%201200mAh%203.7V%20%28AD306055%29%2020230615%5B48%5D.pdf)
(pages 3 and 9) specify maximum dimensions, a reverse PHR-2P lead, 4.2 V
charge cutoff, 600 mA maximum constant charge, 0 to 45 C while charging
and 1,200 mA maximum continuous discharge. Check the actual variant and
polarity with a meter, including the adapter. Never force, bend or clamp a pouch.

The [T8-S3 V1.2 schematic](https://github.com/Xinyuan-LilyGO/T8-S3/blob/main/project/T8-S3_v1.2.pdf)
shows U6 TP4065 with R13 = 2 kOhm on PROG. The
[charger datasheet](https://toppwr.com/uploadfile/file/20240913/66e3a4b4b4e17.pdf)
gives a nominal 1050 / 2000 = 0.525 A. This is **not** a guaranteed upper
bound: the published 425 to 575 mA range is for 2.1 kOhm, not 2 kOhm.
Stay on USB until the actual board's current and voltage limits, termination,
protection, peak speaker load and enclosure temperatures are verified. Never
infer charging state from the [voltage reading](../../v2/README.md#battery-and-wake-checks).

## Rebuild

From the repository root:

```sh
uv run --no-project --python 3.12 --with-requirements hardware/cad/source/requirements.txt \
  hardware/cad/source/v2.py --check
```

The check compares both drawers and the amplifier fastener against the
fixed parts in 2 mm steps through 42 mm of travel. It checks internal overlaps,
plug clearance, the dock, knob fit, the thirteen individual prints and plate size.
For direct USB it checks the face, driver access to the eye screws, both
PCB lengths, and the board and amplifier insertion paths in 1 mm steps.
For collisions only, it adds 0.5 mm around and below the dummy and 2 mm
above it. That is a geometry check, not an allowance certified for swelling. Omit
`--check` to regenerate the V2 STL, STEP and plate files. Use `--direct-only`
to export the side-USB variants or `--breakout-only` for just the three new
prints and assembly. Both options still check all variants. The V1 build remains
separate. To refresh the pictures, add `--render-to /tmp/yamper-direct` to
the check and run `blender --background --python hardware/cad/source/render.py -- /tmp/yamper-direct hardware/images v2-back v2-drawer`.
