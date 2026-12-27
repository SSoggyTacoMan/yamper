# Design of the case

![Yamper](../images/front.jpg)

Version 12. The whole case is one Python program, [`hardware/cad/source`](../cad/source):

| File | What is in it |
|---|---|
| [`parts.py`](../cad/source/parts.py) | Sizes and places of the bought parts, with where each size comes from |
| [`case.py`](../cad/source/case.py) | The eight printed parts |
| [`check.py`](../cad/source/check.py) | Does it fit, does the drawer slide, can it be printed |
| [`build.py`](../cad/source/build.py) | Writes STL, STEP and the print plates |
| [`render.py`](../cad/source/render.py) | The pictures, made with Blender |

After a change, make everything again:

```bash
uv run --no-project --python 3.12 --with-requirements hardware/cad/source/requirements.txt hardware/cad/source/build.py
```

It says `0 problems`, or what is in the way of what. `step/yamper_v12_assembly.step` opens in Fusion, FreeCAD or Onshape and has all parts in their place.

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
| Window for the eyes | 23.2 x 12.4 mm for a picture of 21.7 x 10.9 mm |

## What the computer checked, and what it cannot know

Checked with `build.py`, on every change in CI:

- No printed part is in the same place as a bought part, a plug, a screw head or another printed part.
- The drawer slides out 36 mm without touching anything.
- A USB-C plug of the largest allowed size goes in completely.
- No screw comes near the outside.
- The knob is not too big, can be pressed 0.5 mm, and its nut has enough thread.
- Yamper stands in the dock and slides out without touching it, the plug lines up with the port, and the power button stays free.
- Every part is one closed shape, fits on the printer and has almost nothing hanging in the air.

Also checked once, on 26 December 2026: PiSugar's own 3D models of the PiSugar 3 and the Pi Zero do not touch the back or the keeper, and Bambu Studio slices all files without warnings.

**Not known until it is printed:** how tight the real parts are, whether the power button clicks nicely, how loud the speaker is behind its slots, how warm it gets inside, and whether the wires fold away well. Those checks are in [OWNER_TASKS.md](../../docs/OWNER_TASKS.md).

## Why version 11 was replaced

Its files are in [`archive/v11`](../cad/archive/v11). Measured in those files:

| Problem in version 11 | Now |
|---|---|
| There was no hole for the charging cable anywhere, so Yamper had to be opened to charge it | Port in the back |
| The slot for the PiSugar power button was in the back cover, but behind it was the battery. The button is on the side edge of the board, so the plunger could never reach it | Springy button in the panel, right on the switch |
| The posts for the Pi were 5.8 mm high, with a battery of 10 mm underneath | A tray around the battery |
| The eye windows were in the middle of the OLED board. The picture is 2.1 mm higher, so its top 1 mm was hidden | Window follows the picture |
| The clamps for the eyes, speaker, microphone and amplifier had no screws or clips; they needed glue | Every clamp has screws |
| The rim for the screws stuck out 8 mm over nothing, while the guide said to print without supports | Posts from the bottom up |
| The source was a list of 200,000 triangles, so nothing could be changed | A program with named sizes |
| STEP file of 68 MB made of triangles | 0.9 MB with real surfaces |
