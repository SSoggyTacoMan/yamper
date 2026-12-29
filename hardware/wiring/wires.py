"""Every wire in Yamper, once. The diagram is drawn from this list.

    python3 hardware/wiring/wires.py

software/tests/test_product.py compares the list with docs/WIRING.md, with the pins in
software/yamper/config.py and with the space for plugs in the 3D model.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

# (part, pin on the part, pin of the Pi header)
WIRES = (
    ("Left eye", "VCC", 1),
    ("Left eye", "GND", 6),
    ("Left eye", "SCL", 5),
    ("Left eye", "SDA", 3),
    ("Right eye", "VCC", 1),
    ("Right eye", "GND", 14),
    ("Right eye", "SCL", 5),
    ("Right eye", "SDA", 3),
    ("Button", "C", 9),
    ("Button", "NO", 11),
    ("Button", "LED +", 13),
    ("Button", "LED -", 20),
    ("Dial", "A", 29),
    ("Dial", "B", 31),
    ("Dial", "C", 34),
    ("Dial", "1", 33),
    ("Dial", "2", 30),
    ("Microphone", "VDD", 17),
    ("Microphone", "GND", 25),
    ("Microphone", "SCK", 12),
    ("Microphone", "WS", 35),
    ("Microphone", "SD", 38),
    ("Amplifier", "VIN", 2),
    ("Amplifier", "GND", 39),
    ("Amplifier", "BCLK", 12),
    ("Amplifier", "LRC", 35),
    ("Amplifier", "DIN", 40),
)

HEADER = {
    1: "3.3 V", 2: "5 V", 3: "GPIO 2 (SDA)", 4: "5 V", 5: "GPIO 3 (SCL)", 6: "GND",
    7: "GPIO 4", 8: "GPIO 14", 9: "GND", 10: "GPIO 15", 11: "GPIO 17", 12: "GPIO 18 (BCLK)",
    13: "GPIO 27", 14: "GND", 15: "GPIO 22", 16: "GPIO 23", 17: "3.3 V", 18: "GPIO 24",
    19: "GPIO 10", 20: "GND", 21: "GPIO 9", 22: "GPIO 25", 23: "GPIO 11", 24: "GPIO 8",
    25: "GND", 26: "GPIO 7", 27: "GPIO 0", 28: "GPIO 1", 29: "GPIO 5", 30: "GND",
    31: "GPIO 6", 32: "GPIO 12", 33: "GPIO 13", 34: "GND", 35: "GPIO 19 (LRCLK)", 36: "GPIO 16",
    37: "GPIO 26", 38: "GPIO 20 (mic in)", 39: "GND", 40: "GPIO 21 (sound out)",
}  # fmt: skip

SPLIT = sorted({pin for *_, pin in WIRES if sum(pin == p for *_, p in WIRES) > 1})

KINDS = {"3.3 V": "#c2410c", "5 V": "#b91c1c", "GND": "#1f2937"}
COLORS = {"Left eye": "#1d6fb8", "Right eye": "#1d6fb8", "Button": "#a16207", "Dial": "#7e22ce"}


def color(part: str, pin: int) -> str:
    return KINDS.get(HEADER[pin], COLORS.get(part, "#15803d"))


def diagram() -> str:
    """The header as it looks from above, with every wire going to its part."""
    row, top = 30, 96
    odd_x, even_x = 560, 640
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 800" '
        'font-family="system-ui, sans-serif" font-size="15">',
        '<rect width="1200" height="800" fill="#fff"/>',
        '<text x="600" y="36" text-anchor="middle" font-size="24" font-weight="700">'
        "Yamper wiring</text>",
        '<text x="600" y="62" text-anchor="middle" fill="#4b5563">'
        "Pi header seen from above, SD card at the top. A ring means: this wire splits in two."
        "</text>",
        f'<rect x="520" y="{top - 20}" width="160" height="{20 * row + 10}" rx="10" fill="#14532d"/>',
    ]

    def at(pin: int) -> tuple[int, int]:
        return (odd_x if pin % 2 else even_x), top + (pin - 1) // 2 * row

    used = {pin for *_, pin in WIRES}
    for pin in HEADER:
        x, y = at(pin)
        fill = "#fde68a" if pin in used else "#4b7a5c"
        out.append(f'<circle cx="{x}" cy="{y}" r="11" fill="{fill}"/>')
        if pin in SPLIT:
            out.append(
                f'<circle cx="{x}" cy="{y}" r="14" fill="none" stroke="#fff" stroke-width="2.5"/>'
            )
        ink = "#111" if pin in used else "#cfe3d6"
        out.append(
            f'<text x="{x}" y="{y + 4}" text-anchor="middle" font-size="11" fill="{ink}">{pin}</text>'
        )

    boxes = {
        "Left eye": (40, 84, "1.3 inch SH1106, address 0x3C"),
        "Right eye": (40, 250, "1.3 inch SH1106, address 0x3D"),
        "Button": (40, 416, "16 mm, ring for 3 to 6 V"),
        "Microphone": (940, 150, "INMP441. Join L/R to GND on the board"),
        "Amplifier": (940, 372, "MAX98357A. Speaker on the screws"),
        "Dial": (940, 594, "Bourns PEC11L. A, C and B are on one side"),
    }
    lanes = {"left": 0, "right": 0}
    for part, (x, y, note) in boxes.items():
        wires = [(name, pin) for owner, name, pin in WIRES if owner == part]
        left = x < 500
        height = 34 + 24 * len(wires)
        out.append(
            f'<rect x="{x}" y="{y}" width="220" height="{height}" rx="10" fill="#f8f5ee" '
            'stroke="#9ca3af"/>'
        )
        out.append(f'<text x="{x + 12}" y="{y + 22}" font-weight="700">{part}</text>')
        out.append(
            f'<text x="{x}" y="{y + height + 16}" font-size="12" fill="#4b5563">{escape(note)}</text>'
        )
        for index, (name, pin) in enumerate(wires):
            wire_y = y + 44 + 24 * index
            px, py = at(pin)
            edge = x + 220 if left else x
            tint = color(part, pin)
            text_x, anchor = (edge - 12, "end") if left else (edge + 12, "start")
            out.append(
                f'<text x="{text_x}" y="{wire_y + 5}" text-anchor="{anchor}">{escape(name)}'
                f'<tspan fill="#6b7280" font-size="12"> · pin {pin}</tspan></text>'
            )
            side = "left" if left else "right"
            lane = (edge + 24 + lanes[side] * 15) if left else (edge - 24 - lanes[side] * 18)
            lanes[side] += 1
            # A pin in the far row is reached between two rows of the header.
            far = left != bool(pin % 2)
            path = f"M{edge} {wire_y} H{lane} "
            path += (
                f"V{py - row // 2} H{px} V{py - 11}"
                if far
                else f"V{py} H{px + (-11 if left else 11)}"
            )
            out.append(
                f'<path d="{path}" fill="none" stroke="#fff" stroke-width="5"/>'
                f'<path d="{path}" fill="none" stroke="{tint}" stroke-width="2.5"/>'
            )
    out.append(
        '<g transform="translate(40 640)"><text font-weight="700">Colours</text>'
        + "".join(
            f'<rect x="{110 * (i % 3)}" y="{14 + 28 * (i // 3)}" width="14" height="14" fill="{tint}"/>'
            f'<text x="{110 * (i % 3) + 20}" y="{26 + 28 * (i // 3)}">{label}</text>'
            for i, (label, tint) in enumerate(
                (("3.3 V", "#c2410c"), ("5 V", "#b91c1c"), ("GND", "#1f2937"),
                 ("eyes", "#1d6fb8"), ("sound", "#15803d"), ("button", "#a16207"),
                 ("dial", "#7e22ce"))
            )
        )
        + "</g></svg>"
    )  # fmt: skip
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    target = Path(__file__).with_name("diagram.svg")
    target.write_text(diagram())
    print(f"wrote {target.name}: {len(WIRES)} wires, pins {SPLIT} split in two")
