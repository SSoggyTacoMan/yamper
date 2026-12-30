# Assembly

**This page is for the Raspberry Pi version.** For the ESP32-S3, use the [V2 direct USB-C build guide](V2_BUILD.md). Its display addresses, amplifier orientation and fasteners differ.

![All parts](../images/exploded.jpg)

You need: a small cross-head screwdriver, scissors, a soldering iron, and the parts from [BOM.md](../../docs/BOM.md). All 14 case screws are the same. Turn them until they stop, then no further; they bite into plastic.

## Before you build

- [ ] The [fit test](PRINTING.md) is good.
- [ ] The right eye has address `0x3D`.
- [ ] The microphone pins are soldered on the side with the **silver chip**. The side with the text and the small hole stays flat, because it goes against the face.
- [ ] The amplifier pins and screw block are on the same side as its chip.
- [ ] Five wires are soldered to the dial. Be quick: at most 3 seconds for each pin, at 350 °C. Its maker warns that longer heat damages it. Heat-shrink tube over every pin.
- [ ] The split wires are made ([WIRING.md](../../docs/WIRING.md)).
- [ ] Everything worked on the table: `python3 tools/self_test.py` has no `FAIL`.
- [ ] The memory card is in the Pi. You need to open Yamper to reach it later.

## Body

![Inside of the body](../images/inside.jpg)

Lay the body on its face, on something soft.

1. **Speaker.** Put it in the middle pocket, open side to the mouth, wire up through the gap. Stick two strips of foam tape on its back. Fasten the speaker clamp with 2 screws.
2. **Microphone.** Punch a 5 mm hole in a piece of foam tape of 6 x 8 mm and stick it on the small raised slot. Put the microphone on it, text side down, with a row of pins left and right. Fasten the mic clamp with 1 screw; it runs between the two rows of pins.
3. **Eyes.** Fit the displays and clamp before installing the top controls.
   - Clean the glass. Place each panel glass down between the shallow rails, pins at the top and ribbon in the lower gap. The right eye (`0x3D`) goes on your **left** when viewed from the open back.
   - Put small soft foam pads on the bare side edges of each PCB, clear of components. The space for squeezed foam is 3.6 mm minus the board and glass thickness. Start with 1 mm foam, or 1.5 mm on a 2.6 mm module.
   - Lower the eye clamp straight in with the open slots over the headers. The two closely spaced screw holes go at the top. Tighten all four screws evenly. Stop if either board bows.
   - Connect both sets of eye wires now, following the pin labels. Bend the wires down away from the dial well.
4. **Button.** Solder four wires to C, NO, LED + and LED -. Push the button in from the top, with its rubber ring on the outside. Slide the nut over the wires and tighten it by hand.
5. **Dial.** Hold it inside the body under the deep hole, with its pins pointing left and right, and its shaft up through the hole. Put on the washer and the nut, and tighten the nut gently with a 10 mm socket: the floor is plastic. Push the **knob** on the shaft, flat side on flat side. It must turn, click when you press it, and come back up.
6. **Feet.** Stick the four rubber feet in the round dents in the bottom.

## Drawer

![The drawer](../images/drawer.jpg)

1. **Amplifier.** Put the board in its frame, pins up and screw block down. Fasten the amp clamp with 1 screw.
2. **Pi and PiSugar.** Fasten them together with the 4 small screws from the PiSugar box, spring pins under the header. The battery sticks to the bottom with its magnet.
3. Put a strip of 2 to 3 mm foam in the tray. The battery must rest on it softly. **Never press, bend or pierce the battery.**
4. Slide the Pi into the tray from the front until the USB-C port fills its opening. The edge of the PiSugar board runs under the two side lips.
5. Fasten the keeper with 2 screws.
6. **Press the power button on the back.** You should feel a click. The lights next to it should come on.

## Join them

1. Put the drawer behind the body. Screw the speaker wire into the amplifier: red in `+`, black in `-`. Then connect all other wires.
2. Check every wire once more against the table in [WIRING.md](../../docs/WIRING.md).
3. Put the cable tie through the two slots in the side of the tray, around the wires.
4. Turn Yamper on before you close it. Both eyes must open.
5. Slide the drawer in slowly. Nothing should push back. If it does, a wire is between the button and the Pi: pull the drawer out and fold the wires to the sides.
6. Fasten the back with 4 screws.

## Dock

![Yamper in its dock](../images/docked.jpg)

1. Put the USB-C plug in the pocket from the back, wide side flat. Leave about 7 mm sticking out at the front.
2. Slide Yamper in backwards. Push the plug forward until it clicks in completely.
3. Drive one M3 x 8 screw into the hole on top of the block, only until the plug no longer moves.
4. Take Yamper out and put it back a few times. It must click in without lifting the dock. Rubber feet under the dock help.

## Opening it again

Hold the power button until the lights go out, unplug USB-C, take out the 4 screws in the back, and pull the drawer out about 10 cm. The wires are long enough to leave them connected.
