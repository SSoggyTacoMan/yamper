# Yamper Assembly

## Parts

- Front shell: rounded green PETG enclosure with eye windows, speaker grille, mic holes, button hole, and four M3 screw posts.
- Back cover: removable rear plate with PiSugar power access slot.
- Raspberry Pi Zero 2 WH: only controller in the robot.
- PiSugar 3: power board and battery under the Pi. It is not a second microcontroller.
- Two SSD1306 0.96 inch OLED modules: left and right eyes.
- INMP441 I2S microphone: front microphone input.
- MAX98357A I2S amplifier: speaker driver.
- 35 x 25 mm 4 ohm 3W speaker: front audio output.
- 16 mm momentary push button: top power/action button. The CAD uses the supplied 16 mm illuminated button STEP as a shape reference; final electrical part should be momentary.
- Retainers: black clips/frames holding OLEDs, speaker, mic, and amplifier.

## Fasteners

- Use four M3 screws for the case back cover.
- Use M2.5 standoffs and screws for the Raspberry Pi Zero 2 WH and PiSugar 3 stack.
- Use the button washer and nut included with the 16 mm momentary button.

## Assembly Order

1. Insert both OLED screens behind the eye windows with screens facing forward.
2. Add OLED retainers behind the screens.
3. Insert the 35 x 25 mm speaker behind the front grille.
4. Add the speaker retainer.
5. Place the INMP441 mic behind the small microphone holes with the mic port facing the holes.
6. Add the round mic retainer.
7. Clip the MAX98357A amplifier into its holder.
8. Install the 16 mm momentary button through the top hole and tighten its nut.
9. Mount the Raspberry Pi Zero 2 WH and PiSugar 3 on the back cover using M2.5 standoffs and screws.
10. Route wires from the front parts to the Raspberry Pi.
11. Check that the PiSugar access slot lines up with the PiSugar button and USB-C area.
12. Close the back cover with four M3 screws.

## Placement Notes

- Raspberry Pi center: X 0, Y -9, Z 42.
- PiSugar power board center: X 0, Y -9, Z 47.5.
- OLED centers: X -18 and X 18, Y 16, Z 8.
- Speaker center: X 0, Y -18, Z 9.5.
- INMP441 mic center: X -36, Y -5, Z 8.
- MAX98357A center: X 32, Y -12, Z 25.
- 16 mm button center: X 0, Y 36.5, Z 24.

## CAD Source Parts

- Raspberry Pi Zero 2 W with 40 pin male connector: imported from supplied STEP.
- SSD1306 0.96 inch OLED: imported from supplied STEP, used twice.
- INMP441 I2S microphone: imported from supplied STEP.
- MAX98357A I2S amplifier: imported from supplied STEP.
- 35 x 25 mm 4 ohm 3W speaker: imported from supplied STEP.
- 16 mm illuminated button: imported from supplied STEP as a shape reference.
- PiSugar battery reference: supplied as SolidWorks `SLDPRT`; CAD assembly uses a modeled PiSugar power board/battery footprint because direct SolidWorks import is not available in the local generator.
