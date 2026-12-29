# V2 fit print: T8-S3 drawer

This is a **mechanical prototype**, not a validated battery enclosure. The
94 x 90 x 53 mm case, 40 mm eye spacing, button, knob, front clamps and dock
are unchanged. Only the rear drawer changes. The CAD checks use rectangular
clearance envelopes, not measured replicas of the purchased parts. Start with
an unpowered board and a dummy cell.

## Print order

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

## Before buying the internal cable or cell

All dimensions are in mm. X increases to the right when looking at the eyes;
Y runs from the face to the rear, Z from the feet to the top. Inspect the
[assembly model](../cad/step/yamper_v2_fit.step) and compare with calipers.

| Feature | Model assumption | What to check |
| --- | --- | --- |
| T8-S3 V1.2 | 62 x 26 x 1.6 PCB, X -34 to 28, Y 21 to 47; underside Z 10.5 | 2 mm insulated spacers above shelf, solder joints, TF slot, reset/boot access and board retention |
| Right-angle USB plug | Extends at most 12 beyond the right end, 12 wide and 6 high, Z 10.6 to 16.6 | Only 0.4 nominal vertical margin above the corner post. Do not force an oversized hood. |
| Rear socket | Centre X -20.5, Z 20.06, 13.2 x 7.6 window, 20 hole pitch, 2.8 clearance and 5.4 countersinks | Low-profile data-capable panel extension, socket body up to 14 x 8 x 16 deep, flange 26 x 8 x 2; verify thread, screw length and pocket depth. |
| Board components under socket | Top Z 15.5, socket bottom Z 16.06 | Only 0.56 nominal gap. Measure the actual tallest component and any cable or solder insulation. |
| Optional dummy | 46 x 28 x 9, X -16 to 30, Y 19 to 47, Z 33 to 42 | A clearance test only. The 104550 cell in the buying shortlist does **not** fit this envelope. Do not compress or bend a cell to fit. |
| Dial | V1 recessed 15 mm shaft and 5 mm thread | Check the actual EC11 shaft flat, press travel, tab depth and nut access before committing to the body. |

The extension, spacers and straps are additional parts not priced in the
[initial basket](../../docs/V2_PLAN.md). A direct rear-facing board would
need more depth than this shell provides. For bench work, omit the back
and use a direct USB cable instead.

## Trial assembly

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
- Check the antenna clearance from the port flange, battery and cables.
  Compare RSSI open and closed. The CAD test **does not** predict RF, heat,
  deformation or electrical clearance. Use the upper shelf slots only with
  a dummy until cell retention, expansion clearance and thermal protection
  have been reviewed for a specific cell.
- Slide the drawer in without resistance. Verify the four corner screws,
  charging plug alignment in the dock and easy removal. Check USB data as
  well as power. Test the recording light, speakers, quiet speech, button
  interruption and one offline alarm on USB power.

Before battery testing confirm plug polarity, protection, charge current,
cutoff, peak speaker load and charging temperatures. Never infer charging
state from the [voltage reading](../../v2/README.md#battery-and-wake-checks).

## Rebuild

From the repository root:

```sh
uv run --no-project --python 3.12 --with-requirements hardware/cad/source/requirements.txt \
  hardware/cad/source/v2.py --check
```

The check compares the moving parts and amplifier fastener against the
fixed assembly in 3 mm steps through 36 mm of travel, checks internal overlaps,
the existing plug and dock, and tests both STL meshes for printability. Omit
`--check` to regenerate just the V2 STL and STEP files. The V1 build remains
separate.
