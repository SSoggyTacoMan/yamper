# Yamper V1 case design

![Yamper](../images/front.jpg)

The whole case is one Python program, [`hardware/cad/source`](../cad/source):

| File | What is in it |
|---|---|
| [`parts.py`](../cad/source/parts.py) | Sizes and places of the bought parts, with where each size comes from |
| [`case.py`](../cad/source/case.py) | The eight printed parts |
| [`check.py`](../cad/source/check.py) | Does it fit, does the drawer slide, can it be printed |
| [`build.py`](../cad/source/build.py) | Writes STL, STEP, print plates and the shared site model |
| [`web.py`](../cad/source/web.py) | Packs the visible meshes and screen positions for the website and simulator |
| [`render.py`](../cad/source/render.py) | The pictures, made with Blender |

After a change, make everything again:

```bash
uv run --no-project --python 3.12 --with-requirements hardware/cad/source/requirements.txt hardware/cad/source/build.py
```

A successful build also updates [`site/web/parts.json`](../../site/web/parts.json). Both the website and simulator use this file. Keep it with the CAD changes. Run `npm run check` in `site/` to test the packed model.

`step/yamper_v1_assembly.step` opens in Fusion, FreeCAD or Onshape and has all parts in their place.

## Eye alignment

Yamper V1 keeps the drawer, dock, dial and 3525 speaker from the [earlier 0.96″ design](../cad/archive/v12). The two window centres are 40 mm apart, 62 mm above the base. Both panels face forward, pins up. The top of the lit area sits 2 mm below the top of the glass, which puts its centre 9.35 mm down. Centring the window on the PCB would hide pixels.

[TinyTronics 001709](https://www.tinytronics.nl/en/displays/oled/1.3-inch-oled-display-128%2A64-pixels-white-i2c) lists a 37 × 34 mm board. The [ZJY130I0400WG01 drawing, pages 5–6](https://catalog.tinytronics.nl/product_files/001709_Data_Sheet_of_1.3_inch_OLED_Display.pdf#page=6) shows 35.4 × 33.5 mm. The shallow rails locate the **34.5 × 23 mm glass** with 0.3 mm clearance per side. The PCB sits above them. Both board envelopes assume the glass starts 5.25 mm from the header edge and is horizontally centred. Verify that placement on the fit print.

Four screws above and below the boards hold one open clamp. The upper pair sit near the centre so the clamp and screwdriver clear the dial well. Its cutouts clear the plugs, rear electronics and folded ribbons. The microphone sits lower to clear the left screw and high enough for its plugs to pass over the Pi header.

## Ideas behind it

- **A face first.** Two eye sockets and a smile. The microphone is three small dots, and everything else is on the back.
- **One drawer.** Pi, battery and amplifier are on the back panel. Four screws and it slides out, with the wires still connected.
- **Heavy at the bottom.** The battery lies flat on the floor, so pressing the button on top does not tip Yamper over.
- **Charging without opening.** The USB-C port, the power button and the charge lights of the PiSugar are all on one edge of its board. That edge is against the back panel.
- **A small dial in a well.** The nut and the lower half of the knob are inside the case, so only 3.5 mm of a 10 mm knob stands on top. A rim just under the surface hides the nut. The dial is turned so that its pins point sideways, away from the plugs of the eyes.
- **A dock that is only a place to stand.** Yamper slides backwards onto a normal USB-C plug, so there is nothing to solder and it also charges without the dock.
- **One kind of screw**, no glue, no inserts, no supports.
- **Clamps with foam** instead of tight pockets, because cheap modules differ by a few tenths of a millimetre.

## Rules

| What | Size |
|---|---|
| Outside | 94 x 90 x 53 mm |
| Front wall, other walls, back panel | 3.0, 2.6, 3.0 mm |
| Space around a part that slides in | 0.3 mm on each side |
| Hole that a screw bites into, falls through | 2.5 mm, 3.4 mm |
| Plastic between the tip of a screw and the outside | at least 1.4 mm |
| Steepest overhang | 45°, except short bridges |
| Knob | 10 mm wide, 3.5 mm above the case |
| Free space in front of the dial, up to the plugs of the eyes | 3.5 mm, and 6.9 mm from its contacts |
| Window for the eyes | 31.6 x 16.8 mm for a picture of 29.42 x 14.7 mm |

## What the computer checked, and what it cannot know

Checked with `build.py`, on every change in CI:

- No printed part is in the same place as a bought part, a plug, a screw head or another printed part.
- Both board sizes clear the body and clamp at 2.6 and 3.2 mm thickness. The full pixel rectangle clears each rounded opening with 0.3 mm of movement plus 0.3 mm of alignment tolerance.
- The eye clamp slides in from the back and a 6.4 mm screwdriver shaft can reach each screw before the controls go in.
- The drawer slides out 36 mm without touching anything.
- A USB-C plug of the largest allowed size goes in completely.
- No screw comes near the outside.
- The knob is not too big, can be pressed 0.5 mm, and its nut has enough thread.
- Yamper stands in the dock and slides out without touching it, the plug lines up with the port, and the power button stays free.
- Every part is one closed shape, fits on the printer and has almost nothing hanging in the air.

For the unchanged drawer, checked on 26 December 2026: PiSugar's own 3D models of the PiSugar 3 and the Pi Zero do not touch the back or the keeper.

**Not known until it is printed:** how tight the real parts are, whether the power button clicks nicely, how loud the speaker is behind its slots, how warm it gets inside, and whether the wires fold away well. Those checks are in [OWNER_TASKS.md](../../docs/OWNER_TASKS.md).

## Why the original case was replaced

Its files are in [`archive/v11`](../cad/archive/v11). Measured in those files:

| Problem in the original case | Now |
|---|---|
| There was no hole for the charging cable anywhere, so Yamper had to be opened to charge it | Port in the back |
| The slot for the PiSugar power button was in the back cover, but behind it was the battery. The button is on the side edge of the board, so the plunger could never reach it | Springy button in the panel, right on the switch |
| The posts for the Pi were 5.8 mm high, with a battery of 10 mm underneath | A tray around the battery |
| The eye windows were in the middle of the OLED board. The picture is 2.1 mm higher, so its top 1 mm was hidden | Window follows the picture |
| The clamps for the eyes, speaker, microphone and amplifier had no screws or clips; they needed glue | Every clamp has screws |
| The rim for the screws stuck out 8 mm over nothing, while the guide said to print without supports | Posts from the bottom up |
| The source was a list of 200,000 triangles, so nothing could be changed | A program with named sizes |
| STEP file of 68 MB made of triangles | 0.9 MB with real surfaces |
