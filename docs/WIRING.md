# Wiring plan

These GPIO numbers match the defaults in `software/yamper/config.py` and `hardware/wiring-diagram-yamper.drawio.png`. The diagram does not show the button LED.

## OLED eyes

Both OLED displays use I2C.

| OLED pin | Raspberry Pi pin |
|---|---|
| VCC | 3.3V |
| GND | GND |
| SCL | GPIO 3 / SCL |
| SDA | GPIO 2 / SDA |

Important: many cheap OLEDs use the same I2C address. Yamper needs `0x3C` (left) and `0x3D` (right), so move the address resistor on the back of the right screen.

## INMP441 microphone

| INMP441 pin | Raspberry Pi pin |
|---|---|
| VDD | 3.3V |
| GND | GND |
| SCK | GPIO 18 / pin 12 (I2S BCLK) |
| WS | GPIO 19 / pin 35 (I2S LRCLK) |
| SD | GPIO 20 / pin 38 (I2S data input) |
| L/R | GND |

## MAX98357A amplifier

| MAX98357A pin | Raspberry Pi pin |
|---|---|
| VIN / VCC | 5V or 3.3V, depending on module |
| GND | GND |
| BCLK | GPIO 18 / pin 12 (I2S BCLK) |
| LRC | GPIO 19 / pin 35 (I2S LRCLK) |
| DIN | GPIO 21 / pin 40 (I2S data output) |
| SD | leave unconnected |
| Speaker + / - | speaker red / black |

## Button

The button has 2 parts:

1. the switch contacts
2. the LED ring

| Button part | Raspberry Pi pin |
|---|---|
| Switch leg 1 | GPIO 17 / pin 11 |
| Switch leg 2 | GND / pin 9 |
| LED + | GPIO 27 / pin 13 |
| LED - | GND |

The code enables the internal pull-up on GPIO 17, so the switch needs no resistor.

The LED ring depends on the exact voltage version. If it is the 3 to 6 V version with a built-in resistor, GPIO 27 can drive it. A GPIO pin can supply about 16 mA at most, so use a transistor if the ring needs more. If it is the 12 to 24 V version, do not connect it directly.

## First power-on safety

Before plugging everything in:

- check 5V and 3.3V lines
- check GND is common
- do not short speaker wires
- do not power the LED ring if you are unsure about its voltage
