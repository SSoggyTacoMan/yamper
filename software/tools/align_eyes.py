"""Show the outermost pixels and centre lines on both SH1106s during the fit test."""

import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from yamper import config
from yamper.hardware import OledDisplay


def target(label: str) -> Image.Image:
    image = Image.new("1", (128, 64))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 127, 63), outline=1)
    draw.line((0, 31, 127, 31), fill=1)
    draw.line((63, 0, 63, 63), fill=1)
    draw.text((8, 6), label, fill=1)
    return image


def main() -> int:
    left = OledDisplay(config.OLED_LEFT_ADDR)
    right = OledDisplay(config.OLED_RIGHT_ADDR)
    try:
        for display, label in ((left, "L"), (right, "R")):
            display.display(target(label))
            if not display.connected:
                print(f"Check the {label} display at {display.address:#x}.")
                return 1
        print("Check both borders and the level of the horizontal lines. Clearing in 30 seconds.")
        time.sleep(30)
    finally:
        for display in (left, right):
            display.display(Image.new("1", (128, 64)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
