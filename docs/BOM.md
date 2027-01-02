# Parts

**Building the ESP32-S3 version?** Use the [V2 parts list and connector checks](V2_BOM.md). The list below is for V1 only.

Everything that goes into one Yamper. The case is made for exactly these sizes, so check the last column before you order.

See the [V1 Netherlands buying guide](V1_BUYING_GUIDE.md) for retailer links, archived 0.96″ display options and shipping notes.

## Electronics

| Count | Part | Check before buying |
|---|---|---|
| 1 | Raspberry Pi Zero 2 **WH** | WH: the pins are already on it |
| 1 | PiSugar 3, 1200 mAh | Not the Plus or Air. Its 4 small screws are in the box |
| 1 | microSD card, 32 GB | A known brand; this is what usually breaks first |
| 2 | [1.3 inch white SH1106 OLED](https://www.tinytronics.nl/en/displays/oled/1.3-inch-oled-display-128%2A64-pixels-white-i2c), 128 × 64, I2C, 4 pins | TinyTronics 001709, ZJY130I0400WG01. Adjustable to `0x3D`. Check [glass and board dimensions](../hardware/docs/DESIGN.md#eye-alignment) before substituting |
| 1 | INMP441 microphone, round, 14 mm | With **loose pins**, because they have to be soldered on the other side than usual |
| 1 | MAX98357A amplifier | About 18 x 19 mm, with a screw block for the speaker |
| 1 | Speaker 3525, 4 ohm, 3 W | A closed box of 35 x 25 mm, 6.2 to 6.5 mm thick |
| 1 | Metal push button, 16 mm, momentary, with light ring | Ring for **3 to 6 V**. Not a latching one |
| 1 | Bourns **PEC11L-4115F-S0020**, the dial | Exactly this number: 15 mm shaft with a flat side, push switch, 20 clicks. Nut and washer are in the bag. About $2.50 at Mouser, DigiKey, Farnell or Newark. [Datasheet](https://www.bourns.com/docs/product-datasheets/pec11l.pdf) |
| 1 | USB-C charger and cable | 5 V, 2 A or more. For the dock: a straight plug of at most 12.3 x 6.5 mm |

## Small things

| Count | Part | For |
|---|---|---|
| 14 | M3 x 8 self-tapping screw for plastic | The whole case: 4 back, 4 eye clamp, 2 speaker clamp, 2 keeper, 1 mic clamp, 1 amp clamp |
| 27 | Jumper wire, female to female, 20 cm | See [WIRING.md](WIRING.md); buy a pack of 40 |
| 1 roll | Double-sided or soft foam tape, 1 mm thick | Eyes, microphone and speaker. Add 0.5 mm soft foam for thin OLED boards if needed |
| 1 strip | Soft foam, 2 to 3 mm | Under the battery |
| 4 | Rubber feet, 8 mm wide, about 2 mm thick | Bottom |
| 1 | Small cable tie, up to 2.5 mm wide | Wires on the drawer |
| 1 | M3 x 8 screw, the same kind | Holds the USB-C plug in the dock |
| some | Heat-shrink tube and solder | 5 split wires, the button, the dial and the microphone pins |

Never use a screw longer than 8 mm: the next size comes out of the face.

## Printed parts

About 150 g of PETG in total, 35 g of that for the dock. Which file is which: [PRINTING.md](../hardware/docs/PRINTING.md).

| Part | Holds |
|---|---|
| Body | Eyes, mouth, microphone, button, dial |
| Back | Pi, PiSugar and amplifier; charging port and power button |
| Eye clamp | Both OLEDs |
| Speaker clamp | Speaker |
| Mic clamp | Microphone |
| Amp clamp | Amplifier |
| Keeper | Closes the tray with the Pi |
| Knob | Goes on the dial. Print it in another colour if you like |
| Dock | Stands on your desk with the USB-C cable in it. You can leave it out |
