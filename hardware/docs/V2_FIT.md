# V2 fit print: choose one drawer

**Start with direct USB** for the T8-S3, 20 mm EC11 and jumper-wire build.
The cable plugs straight into the board from the right as you look at the
eyes. No battery, panel socket, internal extension or dock needed.
The [dock variant](#rear-usb-for-the-v1-dock) uses a different body and back.
Both keep the 94 x 90 x 53 mm shell, 40 mm eye spacing and the same front clamps.

![Direct USB rear panel with sunrise vents and side cable opening](../images/v2-back.jpg)

These are **fit prototypes**. The STEP assemblies contain clearance volumes,
not measured replicas. Check the [V1 fit face](../cad/stl/yamper_v1_fit_test_face.stl)
with both displays, mic, speaker and clamps before committing to either shell.
Use the [V2 wiring](../../v2/README.md#usb-bench-wiring), with the two displays
on separate buses at **0x3C**. Do not follow the Pi pinout.

## Direct USB

1. Print the [side plug gauge](../cad/stl/yamper_v2_direct_coupon.stl). Its
   4.2 mm thickness includes the recess to the socket face. The **plastic
   hood**, not just the metal tip, needs to pass all the way through. Check
   both orientations with an unpowered board. Check the [20 mm knob](../cad/stl/yamper_v2_ec11_knob.stl)
   separately if the encoder is uncertain.
2. Print the [body](../cad/stl/yamper_v2_direct_body.stl) **face down**, then
   [the back, four clamps and knob together](../cad/print-plates/yamper_v2_direct_back_and_clamps.stl).
   If reusing clamps, print the [back alone](../cad/stl/yamper_v2_direct_back.stl).
   Don't rotate the parts or rescale the plate. The angled rear edge of the
   side opening avoids a long unsupported bridge.
3. Compare against the [direct USB STEP assembly](../cad/step/yamper_v2_direct_fit.step).
   X increases to your right looking at the eyes, Y towards the back, Z up.
   All dimensions below are in mm.

| Check | Direct USB model |
| --- | --- |
| T8-S3 H669 V1.2 | 62 x 26 PCB, X -21 to 41, Y 19 to 45, underside Z 15.5. Measure the actual board; [TinyTronics](https://www.tinytronics.nl/en/development-boards/microcontroller-boards/with-wi-fi/lilygo-t8-s3-esp32-s3-16mb-flash-8mb-psram) quotes 62 mm; [LilyGO](https://wiki.lilygo.cc/products/t8-series/t8-s3/) says approximately 63 mm. Don't force a longer board between the fences. |
| USB-C | Socket face X 42.8, centre Y 34.5 and Z 18.6. Offsets estimated from the board photos, not a tolerance drawing. A rounded 14 x 8 hood has 1 mm nominal clearance to the wall opening. |
| 20 mm EC11 with push | Measure from the mounting surface to the tip, including a 7 mm threaded section. Assumes a 6 mm D-shaft, 4.5 across the flat, flat length 7, body up to 13 x 13 x 7. Knob stands 8.5 above the case. Check nut, press and return. Use the [short knob](../cad/stl/yamper_v1_knob.stl) for the original 15 mm shaft instead. |
| Face and controls | Check the 16 mm wired momentary button, wire bend and nut. Check speaker depth with foam: the pocket has 6.8 to the clamp, leaving 0.3 for compressed foam on a 6.5 mm speaker. |

![Bare T8-S3 header illustration and direct drawer](../images/v2-drawer.jpg)

**Assembly.** The picture simplifies the electronics and shows bare headers.
The STEP model reserves both full rows of female plugs plus 4 mm for the first
wire bend. The harness, adhesive and bands are not included in the print.

- Fit the face as in the [body sequence](ASSEMBLY.md#body). Trim or insulate
  solder tails so they clear the tray. Check the cutouts under the board's
  battery connector and reset switch.
- Thread two narrow insulating bands through the paired 3.8 x 1.7 slots.
  Place two nonconductive supports (3.6 x 20, **3 mm installed height**) on
  bare areas under the board at X -18.4 and 24.9. Orient USB right, antenna
  left. Keep the bands off switches, chips, pins and the antenna trace; adjust
  the attachment if your board differs. Make sure plugging in cannot move it.
- Lace slack from the 20 cm jumpers through the two slots on the left tab.
  Leave a service loop, not a coil on the antenna. Verify the case closes
  freely and the wires clear the dial, mic, screw columns and ventilation.
  Check data as well as power. **Unplug before sliding the drawer out.**

Bambu Studio 02.09.02.65 estimated **71 g / 2 h 42 min** for the body and
**33 g / 1 h 48 min** for the combined plate. A1 mini, 0.4 nozzle, textured
PEI, Generic PETG, 0.20 Standard, three walls, 15% infill, no brim or supports.
These are slicer estimates, not physical prints. The gauges are extra.

## Rear USB for the V1 dock

Use this version only with the short internal extension. The side USB build
has no rear socket and must not be pushed onto a dock plug.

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
plug clearance, the dock, knob fit, the seven individual prints and plate size.
For collisions only, it adds 0.5 mm around and below the dummy and 2 mm
above it. That is a geometry check, not an allowance certified for swelling. Omit
`--check` to regenerate the V2 STL, STEP and plate files. The V1 build remains
separate. To refresh the pictures, add `--render-to /tmp/yamper-direct` to
the check and run `blender --background --python hardware/cad/source/render.py -- /tmp/yamper-direct hardware/images v2-back v2-drawer`.
