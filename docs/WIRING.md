# Yamper Wiring

![Yamper wiring diagram](yamper_wiring_diagram.svg)

Use this page like a checklist. Pick one row, plug in that one wire, then mark it done. Do not guess from wire color alone; always match the component pin and the Raspberry Pi pin name.

Yamper has only one microcontroller: **Raspberry Pi Zero 2 WH**. Do not add an Arduino, ESP32, Pico, or any second controller.

The **PiSugar 3** is only a battery power board. It mounts under the Raspberry Pi and powers the Pi through the board connection. It is not wired like a sensor.

## Before You Start

- Keep the Raspberry Pi powered off while wiring.
- Use female-to-female jumper wires.
- Put all red wires on `3V3` or `5V` only.
- Put all black ground wires on `GND`.
- Wire one component at a time.
- After each component, compare your work with the diagram.

## Wiring Table

| Component | Component pin | Raspberry Pi pin | Wire color | Notes |
|---|---|---|---|---|
| OLED Left | VCC | 3V3 pin 1 | Red | Left eye power |
| OLED Left | GND | GND pin 6 | Black | Left eye ground |
| OLED Left | SDA | GPIO2 / SDA pin 3 | Blue | I2C data, shared by both OLEDs |
| OLED Left | SCL | GPIO3 / SCL pin 5 | Blue | I2C clock, shared by both OLEDs |
| OLED Right | VCC | 3V3 pin 1 | Red | Right eye power |
| OLED Right | GND | GND pin 6 | Black | Right eye ground |
| OLED Right | SDA | GPIO2 / SDA pin 3 | Blue | Same Pi pin as left OLED SDA |
| OLED Right | SCL | GPIO3 / SCL pin 5 | Blue | Same Pi pin as left OLED SCL |
| INMP441 Mic | VDD | 3V3 pin 17 | Red | Mic power |
| INMP441 Mic | GND | GND pin 20 | Black | Mic ground |
| INMP441 Mic | SCK | GPIO18 pin 12 | Green | I2S clock |
| INMP441 Mic | WS | GPIO19 pin 35 | Green | I2S left/right clock |
| INMP441 Mic | SD | GPIO20 pin 38 | Green | Mic sound data into Pi |
| INMP441 Mic | L/R | GND | Black | Tie to ground |
| MAX98357A Amp | VIN | 5V pin 2 | Red | Amp power |
| MAX98357A Amp | GND | GND pin 14 | Black | Amp ground |
| MAX98357A Amp | BCLK | GPIO18 pin 12 | Green | Same I2S clock as mic SCK |
| MAX98357A Amp | LRC | GPIO19 pin 35 | Green | Same I2S left/right clock as mic WS |
| MAX98357A Amp | DIN | GPIO21 pin 40 | Green | Sound data from Pi to amp |
| 25x35mm 4Ω 3W Speaker | Speaker + | MAX98357A speaker + | Red | Goes to amp, not Raspberry Pi |
| 25x35mm 4Ω 3W Speaker | Speaker - | MAX98357A speaker - | Black | Goes to amp, not Raspberry Pi |
| 16mm Momentary Button | Leg 1 | GND pin 9 | Black | One side of switch |
| 16mm Momentary Button | Leg 2 | GPIO17 pin 11 | Yellow | Button signal |
| PiSugar 3 | Board connector | Mounted under Raspberry Pi | Red / Black | Powers Pi through mounted board connection |

## OLED Address Note

Two SSD1306 OLED screens may need different I2C addresses. Many OLED boards use `0x3C`. If both OLEDs are `0x3C`, they both answer at the same time. Use OLED boards with different addresses, change one address if the board supports it, or add I2C address hardware.

## Button Note

Use the Raspberry Pi internal pull-up in code for the button on `GPIO17`. No external resistor is needed for the switch wiring shown here.

## Final Check Before Power

- No wire connects `5V` to `3V3`.
- No red power wire touches `GND`.
- Speaker wires go only to the MAX98357A amp.
- PiSugar 3 is mounted under the Pi, not wired to GPIO like a sensor.
- Raspberry Pi Zero 2 WH is the only controller.
