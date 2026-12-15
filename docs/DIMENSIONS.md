# Yamper Dimensions

All dimensions are approximate and in millimeters.

| Item | Approx size |
|---|---:|
| Outer case | 104 W x 82.5 H x 52 D |
| Raspberry Pi Zero 2 WH | 65 x 30 |
| PiSugar 3 board / battery stack | Pi Zero footprint, about 65 x 30 |
| OLED module | 27.8 x 27.5 |
| Speaker | 35 x 25 |
| Button hole | 16 diameter |
| PiSugar access slot | 24 x 8 |
| Case screws | M3 |
| Pi/PiSugar screws and standoffs | M2.5 |

## Coordinate System

- X: left/right width.
- Y: up/down height.
- Z: depth, with front face near Z 0.

## CAD Outputs

- Full assembly STEP: `cad/step/yamper_full_assembly_with_components.step`.
- Exploded assembly STEP: `cad/step/yamper_exploded_assembly.step`.
- Finished opaque render: `renders/yamper_finished_printed_opaque.png`.
- Assembled render: `renders/yamper_full_assembly_components_inside.png`.
- Exploded render: `renders/yamper_exploded_view.png`.

## Reference CAD Files

Source files copied into `cad/reference_parts/`:

- `Raspberry Pi Zero 2 W with 40 pin male connector v4.step`
- `Display_OLED_0.96_128x64.step`
- `alternate_oled_temu_0.96_in.stp`
- `INMP441 I2S Microphone Module v15.step`
- `MAX98357A_3W_I2S_AMP v27.step`
- `Small Square Speaker 4 ohm 3W 35x25 mm.step`
- `metal_led_16mm_push_button_reference.step`
- `pisugar_battery900_reference.SLDPRT`
