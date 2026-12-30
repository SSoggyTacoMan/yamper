# Wiring

**Building the ESP32-S3 version?** Use the [V2 wiring sheet](../hardware/wiring/v2.pdf) and [USB bench guide](../v2/README.md#usb-bench-wiring). The diagram below is for the Raspberry Pi version only.

![Wiring diagram](../hardware/wiring/diagram.svg)

The diagram, this page and the software use the same list: [`wires.py`](../hardware/wiring/wires.py). A test fails when they differ.

**Work with the power off**: unplug USB-C and hold the PiSugar power button until its lights go out.

## Split wires

The header has too few pins for every part, so the wires on pins 1, 3, 5, 12 and 35 go to two parts. Make five Y-shaped wires: cut two jumper wires in half, solder one end to the two others, and cover the joint with heat-shrink tube.

## Wires

### Left eye

| Pin on the OLED | Pi pin | Name |
|---|---|---|
| VCC | 1 | 3.3 V |
| GND | 6 | GND |
| SCL | 5 | GPIO 3 |
| SDA | 3 | GPIO 2 |

### Right eye

| Pin on the OLED | Pi pin | Name |
|---|---|---|
| VCC | 1 | 3.3 V |
| GND | 14 | GND |
| SCL | 5 | GPIO 3 |
| SDA | 3 | GPIO 2 |

Left and right are what you see when you look Yamper in the eyes.

- `0x3C` is the left eye. OLEDs come with this address.
- `0x3D` is the right eye. Move the small address resistor on the back of this one before you build it in. Mark it with a pen.

Some OLEDs have GND and VCC the other way around. Follow the text on the board, not the position.

### Microphone

| Pin on the INMP441 | Pi pin | Name |
|---|---|---|
| VDD | 17 | 3.3 V |
| GND | 25 | GND |
| SCK | 12 | GPIO 18, I2S clock |
| WS | 35 | GPIO 19, I2S left/right |
| SD | 38 | GPIO 20, I2S in |

Join L/R to GND on the board itself with a drop of solder wire. Yamper listens to the left channel; without this the microphone is silent.

### Amplifier

| Pin on the MAX98357A | Pi pin | Name |
|---|---|---|
| VIN | 2 | 5 V |
| GND | 39 | GND |
| BCLK | 12 | GPIO 18, I2S clock |
| LRC | 35 | GPIO 19, I2S left/right |
| DIN | 40 | GPIO 21, I2S out |

Leave SD and GAIN unconnected. Cut the plug off the speaker wire, strip 5 mm, and put red in `+` and black in `-`. Never connect a speaker wire to GND.

### Button

| Contact on the button | Pi pin | Name |
|---|---|---|
| C | 9 | GND |
| NO | 11 | GPIO 17 |
| LED + | 13 | GPIO 27 |
| LED - | 20 | GND |

NC stays empty. C and NO may be swapped. The Pi has its own pull-up resistor for the button.

A GPIO pin can give about 16 mA. A 3 to 6 V ring has a resistor inside and takes less at 3.3 V; measure it when you are not sure. Never connect a 12 or 24 V ring.

### Dial

| Pin on the PEC11L | Pi pin | Name |
|---|---|---|
| A | 29 | GPIO 5 |
| B | 31 | GPIO 6 |
| C | 34 | GND |
| 1 | 33 | GPIO 13 |
| 2 | 30 | GND |

A, C and B are the row of three pins, with C in the middle. 1 and 2 are the two pins on the other side, and may be swapped. The Pi has its own pull-up resistors, so nothing else is needed. If the volume goes down when you turn to the right, swap A and B.

## Power

USB-C charges the PiSugar, and the PiSugar powers the Pi through the spring pins underneath. The Pi's own USB ports are closed off on purpose: use one supply only.

## Before the first power-on

1. Check with a multimeter that 5 V (pin 2), 3.3 V (pin 1) and GND (pin 6) are not connected to each other.
2. Check that the only wire on pin 2 goes to the amplifier. 5 V on another part breaks it, and maybe the Pi.
3. Lay everything on the table, connect it, and run `python3 tools/self_test.py` before you build it in.
