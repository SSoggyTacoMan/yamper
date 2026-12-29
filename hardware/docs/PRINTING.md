# Printing Yamper V1

Made for a Bambu Lab A1 mini (180 x 180 mm) or bigger. No supports. All files are already turned the right way.

## 1. Print the fit test first

| File | Time | What it tells you |
|---|---|---|
| `yamper_v1_fit_test_face.stl` | 1 h 12 min, about 27 g | It is the first 10 mm of the body, with every pocket in it |

Print the eye clamp too (18 min, about 4 g). Fit the modules with power disconnected as shown in [Assembly](ASSEMBLY.md#body). Once the Pi and displays are wired and set up, run `python3 tools/align_eyes.py` from `software/` on the Pi before starting Yamper. The [alignment test](../../software/tools/align_eyes.py) shows a one-pixel border and crosshairs for 30 seconds. Viewed from the front, L goes on the left and R on the right. Check that the borders are complete, gaps match and the horizontal lines line up before printing the full case.

| Check | Good when |
|---|---|
| OLED in its pocket | Glass drops between the rails without force. The PCB rests above them and the ribbon clears the gap |
| OLED window | With the clamp installed, light all four display edges. All corners show, both pictures sit level and no glass edge shows |
| OLED thickness, glass and board together | 2.6 to 3.2 mm |
| Speaker in its pocket | It drops in; thickness 6.2 to 6.5 mm |
| Microphone in its ring | It drops in; the sound hole is above the slot |
| M3 x 8 screw in a post | It bites, and the face stays flat |

Reuse `yamper_v1_eye_clamp.stl` for final assembly or keep the copy from plate 2 as a spare. Print `yamper_v1_knob.stl` too. Good when it goes on the shaft of the dial with a firm push and comes off again by hand.

When something does not fit, change the number at the top of [`parts.py`](../cad/source/parts.py) and make the files again; see [DESIGN.md](DESIGN.md).

## 2. Print the rest

| File | What |
|---|---|
| `yamper_v1_plate_1_body.stl` | Body, 2 h 53 min, about 72 g |
| `yamper_v1_plate_2_back_and_small_parts.stl` | Everything else, 2 h, about 41 g |
| `yamper_v1_plate_3_dock.stl` | The dock, 1 h 34 min, about 35 g. Print it last, when a USB-C cable clicks in nicely |

The same parts as separate files:

| File | Size on the printer (mm) |
|---|---|
| `yamper_v1_body.stl` | 94 x 90 x 50 |
| `yamper_v1_back.stl` | 94 x 90 x 34 |
| `yamper_v1_eye_clamp.stl` | 77 x 52.6 x 3.4 |
| `yamper_v1_speaker_clamp.stl` | 53 x 21 x 3 |
| `yamper_v1_mic_clamp.stl` | 9 x 24 x 3.6 |
| `yamper_v1_amp_clamp.stl` | 28 x 9 x 3.4 |
| `yamper_v1_keeper.stl` | 71 x 17 x 3.2 |
| `yamper_v1_knob.stl` | 13.2 x 13.2 x 10.2 |
| `yamper_v1_dock.stl` | 103 x 78 x 41 |

The times and weights come from Bambu Studio on 29 December 2026, for the A1 mini with a 0.4 mm nozzle, textured PEI plate, profiles "0.20mm Standard" and "Generic PETG", and the settings below. They are estimates, not measured prints.

## Settings

| Setting | Value |
|---|---|
| Material | PETG. Not PLA: the charging chip gets up to 80 °C and sits right under the Pi |
| Layer height | 0.20 mm |
| Walls | 3 |
| Infill | 15 %, any pattern |
| Supports | Off |
| Brim | Off for the body and back; 3 mm for the small parts if they come loose |

Other tips:

- The face is printed on the plate, so the plate gives it its texture. Use a clean one.
- A second colour for the small parts costs nothing, because nobody sees them. The knob is the exception: print it apart in the colour you want.
- Choose the same colours on the website (**Settings, Colours**), and the Yamper on your screen looks like yours.
- The slots around the power button must be open. Press it gently a few times, and cut out what sticks.
