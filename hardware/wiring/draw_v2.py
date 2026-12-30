"""Build V2's standalone wire tracer and vector sheets. Add --print for PNG and PDF."""

import argparse
import json
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
# H669 v1.2 schematic, component side up, antenna at the top.
PY = (1, 2, 3, 5, 6, 7, 8, 9, 14, 15, 16, 17, 18, 32, "GND")
PX = ("GND", "3V3", 21, 42, 41, 40, 39, 38, 37, 36, 35, "GND", 34, 33, "+5V")
INK, MUTED, PAPER, WHITE = "#182834", "#475e69", "#f9f8f1", "#ffffff"
PCB, METAL, GOLD = "#19212c", "#b1c1c9", "#fac36b"
ORANGE, RED, PINK = "#e65d21", "#bd2d35", "#ae2061"
BLUE, CYAN, GREEN, PURPLE, AMBER = "#1556be", "#007a94", "#007458", "#7241b1", "#b65109"
RAILS = {
    "GND": (
        INK,
        (
            "Right GND",
            "Left GND",
            "Mic GND",
            "Mic L/R",
            "Amp GND",
            "Talk COM",
            "Dial C",
            "Dial E",
            "Q1 emitter",
        ),
    ),
    "3V3": (RED, ("Right VCC", "Left VCC", "Mic VDD")),
    "+5V": (PINK, ("Amp VIN", "R1 to LED+")),
}
# GPIO: colour, harness, one or two (module, terminal, drawing Y) destinations,
# and horizontal position of the bend. A branch is one net, never two GPIOs.
SIGNALS = {
    1: (BLUE, "Eyes", (("Right OLED", "SDA", 201),), 588),
    2: (CYAN, "Eyes", (("Right OLED", "SCL", 252),), 550),
    5: (AMBER, "Controls", (("Talk", "NO", 342),), 568),
    6: (PURPLE, "Controls", (("LED driver", "R2", 393),), 561),
    8: (BLUE, "Eyes", (("Left OLED", "SDA", 484),), 552),
    9: (CYAN, "Eyes", (("Left OLED", "SCL", 535),), 588),
    14: (GREEN, "Audio", (("Mic", "SCK", 628), ("Amp", "BCLK", 825)), 526),
    15: (PURPLE, "Audio", (("Mic", "WS", 677), ("Amp", "LRC", 874)), 564),
    16: (BLUE, "Audio", (("Mic", "SD", 726),), 602),
    17: (AMBER, "Audio", (("Amp", "DIN", 923),), 640),
    41: (PURPLE, "Controls", (("EC11", "D", 403),), 1088),
    40: (CYAN, "Controls", (("EC11", "B", 455),), 1080),
    39: (BLUE, "Controls", (("EC11", "A", 507),), 1060),
}
NOTES = {
    "Eyes": "Face Yamper to identify left and right. Both eyes use 0x3C on separate buses.",
    "Controls": "Switch inputs have internal pull-ups. Check the contacts with USB unplugged.",
    "Audio": "The mic sends data on SD. The amplifier receives data on DIN. Never join these.",
    5: "Use normally open (NO) and common (COM). Leave NC open. The light is separate.",
    6: "Control only. Connect to R2, never directly to the ring. See the driver on sheet 2.",
    14: "Make one insulated Y joint for the bit clock. Do not join it to GPIO15.",
    15: "Make a second Y joint for word select. LRC and LRCLK are names for the same pin.",
    41: "D and E are the two push contacts. Connect the other contact E to ground.",
    "GND": "Ground mic L/R to select the left channel. Neither speaker wire goes here.",
    "3V3": "Power both OLEDs and the mic. Check the actual labels: OLED VCC and GND can swap.",
    "+5V": "USB-fed output only. Check current capacity. Do not connect an external supply.",
    "speaker": "One 4 ohm speaker only. OUT+ and OUT- are both driven. Never ground either one.",
    "driver": "Verify the B, C and E leads. GPIO6 drives the base via R2, not the ring.",
}
svg = []


def text(x, y, value, size=21, color=INK, bold=False, anchor="start", mono=False):
    font = ' font-family="Menlo, monospace"' if mono else ""
    svg.append(
        f'<text x="{x}" y="{y}" font-size="{size}" {font} text-anchor="{anchor}" '
        f'font-weight="{700 if bold else 400}" fill="{color}">{escape(str(value))}</text>'
    )


def center(x, y, value, size=21, color=INK, bold=True, mono=False):
    text(x, y, value, size, color, bold, "middle", mono)


def box(x, y, w, h, fill, r=4, stroke="none"):
    svg.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
    )


def dot(x, y, r, color):
    svg.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')


def line(path, color, width=4):
    svg.append(
        f'<path d="{path}" stroke="{color}" stroke-width="{width}" '
        'stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    )


@contextmanager
def net(key, *, reference=False):
    attr = "pin" if reference else "net"
    svg.append(f'<g data-{attr}="{key}">')
    yield
    svg.append("</g>")


def pad(x, y, color, r=10):
    dot(x, y, r + 2, WHITE)
    dot(x, y, r, color)
    dot(x, y, r * 0.42, WHITE)


def tag(x, y, label, color, width=70):
    box(x, y - 15, width, 30, color, 6)
    center(x + width / 2, y + 6, label, 18, WHITE, mono=True)


def panel(x, y, w, h):
    box(x, y + 3, w, h, "#e1e4df", 14)
    box(x, y, w, h, WHITE, 14, "#cbd5d5")


def title(number, label, sub):
    svg.clear()
    svg.append(
        '<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" '
        'viewBox="0 0 1680 1188" font-family="Avenir Next, Helvetica, sans-serif">'
    )
    svg.append(f"<title>Yamper V2: {escape(label)}</title><desc>{escape(sub)}</desc>")
    svg.append(f"""<defs>
        <pattern id="dots{number}" width="18" height="18" patternUnits="userSpaceOnUse">
          <circle cx="9" cy="9" r="1.1" fill="#d8ddd8"/>
        </pattern>
        <linearGradient id="metal{number}">
          <stop stop-color="#84949d"/><stop offset=".22" stop-color="#e0e8ec"/>
          <stop offset=".65" stop-color="#adbfc8"/><stop offset="1" stop-color="#657881"/>
        </linearGradient></defs>""")
    box(0, 0, 1680, 1188, PAPER, 0)
    box(0, 132, 1680, 887, f"url(#dots{number})", 0)
    box(46, 30, 80, 80, "#f37a39", 19)
    for x in (65, 95):
        box(x, 51, 21, 18, PCB, 5)
        dot(x + 10, 60, 5, WHITE)
    for i in range(5):
        box(68 + i * 8, 80, 4, 16 - abs(i - 2) * 3, PCB, 2)
    text(151, 67, "Yamper V2", 42, INK, True)
    text(406, 67, "/", 40, ORANGE, True)
    text(446, 67, label, 42, INK, True)
    text(153, 103, sub, 22, MUTED)
    text(1498, 55, "LILYGO   T8-S3   V1.2", 21, INK, True, "end", True)
    text(1498, 94, "USB ONLY   /   NO BATTERY", 20, RED, True, "end", True)
    box(1530, 28, 104, 82, INK, 10)
    center(1582, 66, f"0{number}", 32, WHITE, mono=True)
    center(1582, 92, "OF 02", 17, GOLD, mono=True)
    for y in (131, 1020):
        line(f"M46 {y} H1634", INK, 2)


def finish(columns):
    for i, (head, *lines) in enumerate(columns):
        x = 46 + i * 535
        box(x, 1045, 7, 25, ORANGE, 2)
        text(x + 18, 1066, head, 23, INK, True)
        for j, caption in enumerate(lines):
            text(x, 1100 + j * 28, caption, 20, MUTED)
    svg.append("</svg>")
    return "\n".join(svg) + "\n"


def header(pin):
    if pin in PY and pin != "GND":
        return 692, 250 + 38 * PY.index(pin)
    return 988, 250 + 38 * PX.index(pin)


def chip(x, y, w, h, n):
    for i in range(n):
        box(x - 7, y + 4 + i * (h - 10) / (n - 1), w + 14, 4, METAL, 1)
    box(x, y, w, h, "#080f19", 4, "#506175")
    dot(x + 7, y + 7, 2.5, METAL)


def board():
    box(670, 162, 340, 816, "#60727c", 20)
    box(670, 155, 340, 818, PCB, 20)
    for x, y in ((698, 185), (982, 185), (982, 944)):
        dot(x, y, 16, GOLD)
        dot(x, y, 12, PAPER)
    for offset in range(7):
        x = 733 + offset * 30
        line(f"M{x} 207 v-26 h14 v26 h16", "#9d7a4d", 3)
    line("M674 221 H1006", "#4d606d", 2)
    center(840, 256, "LILYGO", 24, WHITE)
    center(840, 281, "T8-S3  V1.2", 17, GOLD, mono=True)
    for i in range(5):
        line(f"M{782 + i * 7} 339 v-30 h{38 + i * 5} l14 -14", "#3b4e5d", 2)
        line(f"M{800 + i * 6} 426 v18 l-21 21 v14", "#3b4e5d", 2)
    chip(788, 330, 104, 99, 14)
    center(840, 377, "ESP32", 20, METAL)
    center(840, 402, "S3", 20, METAL)
    for x, caption in ((780, "FLASH"), (852, "PSRAM")):
        chip(x, 484, 48, 58, 4)
        center(x + 24, 569, caption, 14, METAL, mono=True)
    for x in (782, 810, 872):
        for j in range(3):
            box(x, 599 + j * 21, 23, 12, METAL, 2)
            box(x + 4, 599 + j * 21, 15, 12, "#ae916b", 1)
    chip(815, 677, 50, 44, 4)
    center(797, 772, "PY", 17, GOLD, mono=True)
    center(878, 772, "PX", 17, GOLD, mono=True)
    box(935, 806, 76, 121, "url(#metal1)", 5)
    for i in range(4):
        box(946 + i * 14, 817, 6, 17, INK, 1)
    center(973, 874, "SD", 19)
    box(666, 816, 40, 79, METAL, 4)
    box(662, 845, 19, 27, "#0a1018", 2)
    box(677, 916, 40, 47, METAL, 4)
    dot(697, 939, 14, INK)
    box(724, 913, 70, 60, "#e6dcbc", 4)
    box(816, 892, 104, 98, "url(#metal1)", 8, "#8596a0")
    box(824, 972, 88, 11, PCB, 5)
    center(868, 946, "USB-C", 21)
    for x, pins, side in ((692, PY, 1), (988, PX, -1)):
        for i, pin in enumerate(pins):
            y = 250 + 38 * i
            active = pin in (*SIGNALS, *RAILS) and header(pin) == (x, y)
            with net(pin if active else "unused"):
                if active:
                    dot(x, y, 14, GOLD)
                    dot(x, y, 9, PCB)
                    dot(x, y, 5, WHITE)
                else:
                    dot(x, y, 9, "#516170")
                    dot(x, y, 5, PCB)
                text(
                    x + side * 23,
                    y + 7,
                    pin,
                    22 if active else 18,
                    WHITE if active else "#93a4af",
                    active,
                    "start" if side == 1 else "end",
                    True,
                )


def oled(y, name):
    panel(44, y, 430, 135)
    box(61, y + 15, 107, 105, "#203f87", 8)
    for dx in (71, 158):
        for dy in (25, 110):
            dot(dx, y + dy, 6, GOLD)
            dot(dx, y + dy, 4, WHITE)
    for i in range(4):
        dot(92 + i * 15, y + 26, 5, GOLD)
        dot(92 + i * 15, y + 26, 3, INK)
    box(65, y + 38, 99, 59, "#07111f", 4)
    dot(115, y + 67, 23, WHITE)
    dot(117, y + 66, 13, PCB)
    dot(111, y + 59, 5, WHITE)
    for i in range(11):
        box(92 + i * 4, y + 99, 3, 15, "#e8974c", 0)
    text(184, y + 35, name + " eye", 25, INK, True)
    text(184, y + 62, "SH1106", 19, MUTED)
    text(184, y + 88, "0x3C", 19, INK, True, mono=True)
    text(184, y + 116, "VCC: 3V3", 18, RED, True)


def talk():
    panel(44, 309, 430, 119)
    for r, c in ((44, "url(#metal1)"), (36, PCB), (31, "#ffc05e"), (25, "url(#metal1)")):
        dot(115, 368, r, c)
    text(184, 345, "Talk", 26, INK, True)
    text(184, 372, "COM to GND", 18, MUTED)
    text(184, 403, "NC open", 18, MUTED)


def encoder():
    panel(1206, 317, 430, 241)
    text(1227, 354, "EC11", 26, INK, True)
    text(1320, 354, "Volume + mute", 21, MUTED)
    for i in range(3):
        box(1478, 410 + i * 32, 24, 10, GOLD, 2)
    for i in range(2):
        box(1598, 426 + i * 32, 20, 10, GOLD, 2)
    box(1498, 395, 102, 104, "url(#metal1)", 9)
    for r, c in ((45, INK), (37, "url(#metal1)"), (26, "#748894")):
        dot(1549, 447, r, c)
    box(1532, 420, 34, 10, METAL, 1)
    text(1228, 544, "C + E to GND", 19, INK, True)
    text(1470, 544, "D / E = press", 18, MUTED)


def sound():
    panel(44, 586, 430, 177)
    for r, c in ((54, PCB), (50, GOLD), (45, PCB), (9, GOLD), (5, INK)):
        dot(117, 675, r, c)
    for dx in (-20, 0, 20):
        for dy in (-29, 29):
            dot(117 + dx, 675 + dy, 7, GOLD)
            dot(117 + dx, 675 + dy, 4, INK)
    text(183, 638, "INMP441", 24, INK, True)
    text(183, 665, "Microphone", 19, MUTED)
    text(183, 702, "VDD: 3V3", 18, RED, True)
    text(183, 729, "L/R to GND", 18, INK, True)
    panel(44, 781, 430, 212)
    box(63, 820, 107, 122, "#69328d", 7)
    for x in (76, 157):
        dot(x, 834, 8, METAL)
        dot(x, 834, 5, WHITE)
    box(91, 812, 51, 37, "#178357", 3)
    for x in (104, 129):
        dot(x, 831, 9, METAL)
        line(f"M{x - 3} 837 l6 -12", INK, 2)
    chip(102, 871, 29, 31, 4)
    for i in range(7):
        dot(74 + i * 14, 929, 5, GOLD)
    text(182, 857, "MAX98357A", 21, INK, True)
    text(182, 888, "Amplifier", 20, MUTED)
    text(182, 921, "VIN: +5V", 18, PINK, True)
    text(66, 974, "SD / GAIN: see sheet 2", 18, MUTED)


def speaker():
    panel(1206, 578, 430, 150)
    text(1226, 613, "Speaker", 24, INK, True)
    text(1355, 613, "4 ohm  /  3 W", 19, MUTED)
    box(1509, 600, 107, 87, PCB, 14)
    for r, c in ((37, "#627384"), (33, "#0e1823"), (26, "#384857"), (13, PCB)):
        dot(1562, 644, r, c)
    with net("speaker"):
        for y, sign, color in ((645, "+", RED), (677, "-", BLUE)):
            text(1228, y + 6, "Amp OUT" + sign, 19, color, True)
            line(f"M1355 {y} H1509", color, 5)
            pad(1355, y, color, 7)
            pad(1509, y, color, 7)
            box(1423, y - 13, 25, 25, WHITE)
            center(1436, y + 6, sign, 20, color)
    text(1227, 713, "Neither lead goes to ground.", 20, RED, True)


def trace(path, color):
    line(path, PAPER, 14)
    line(path, color, 6)


def signal_wires():
    for pin, (color, _, ends, bend) in SIGNALS.items():
        x, y = header(pin)
        left = x < 840
        end = 474 if left else 1206
        with net(pin):
            last = ends[-1][2]
            if len(ends) == 1:
                trace(f"M{x} {y} C{bend} {y} {bend} {last} {end} {last}", color)
            else:
                trace(
                    f"M{x} {y} H{bend + 16} q-16 0 -16 16 V{last - 16} q0 16 -16 16 H{end}", color
                )
                branch = ends[0][2]
                trace(f"M{end} {branch} H{bend}", color)
                dot(bend, branch, 10, color)
            for _, terminal, ty in ends:
                pad(end, ty, color)
                if left:
                    label = "To R2" if pin == 6 else terminal
                    text(387, ty + 7, label, 21, color, True, "end", True)
                    tag(397, ty, str(pin), color, 55)
                else:
                    tag(1228, ty, str(pin), color, 55)
                    text(1301, ty + 7, terminal, 22, color, True, mono=True)
                    text(1343, ty + 7, "Push" if pin == 41 else "Turn", 20, MUTED)


def signal_sheet():
    title(
        1, "Signal map", "Component side up. USB-C down. Numbers are GPIOs, not header positions."
    )
    oled(155, "Right")
    talk()
    oled(444, "Left")
    sound()
    encoder()
    speaker()
    panel(1206, 155, 430, 146)
    text(1227, 192, "Shared supplies", 25, INK, True)
    text(1227, 220, "All branches on sheet 2", 19, MUTED)
    panel(1206, 747, 430, 122)
    panel(1206, 888, 430, 105)
    text(1228, 928, "GPIO6 is a control signal.", 23, INK, True)
    text(1228, 963, "Use R2 on sheet 2, not the LED leads.", 19, MUTED)
    for pin, caption in (
        ("GND", "Common return"),
        ("3V3", "Both eyes + mic"),
        ("+5V", "Amp VIN + LED driver"),
    ):
        x, y = header(pin)
        color = RAILS[pin][0]
        with net(pin):
            trace(f"M{x} {y} H1206", color)
            pad(1206, y, color)
            tag(1228, y, pin, color)
            text(1316, y + 7, caption, 20, INK, True)
    text(1228, 825, "USB-fed output only.", 20, PINK, True)
    text(1228, 851, "Never apply 5 V to GPIO.", 19, MUTED)
    signal_wires()
    board()
    return finish(
        [
            (
                "Face the eyes",
                "Left and right are as you look at Yamper.",
                "Both displays use 0x3C on separate buses.",
                "Match pin names, not connector positions.",
            ),
            (
                "Split only at solid dots",
                "14 feeds SCK and BCLK. 15 feeds WS and LRC.",
                "A gap means no connection. Mic SD goes to",
                "GPIO16 only. Amp DIN goes to GPIO17 only.",
            ),
            (
                "Before applying power",
                "Wire the rails on sheet 2. Unplug USB before",
                "changing any wire, even with the switch off.",
                "Prototype wiring. Not tested on hardware.",
            ),
        ]
    )


def rail(pin, x, y, width):
    color, loads = RAILS[pin]
    panel(x, y, width, 145)
    with net(pin):
        tag(x + 21, y + 25, pin, color, 82)
        text(
            x + 123,
            y + 32,
            {"GND": "Common return", "3V3": "Logic supply", "+5V": "USB output only"}[pin],
            22,
            color,
            True,
        )
        xs = [x + 223 + i * (width - 314) / (len(loads) - 1) for i in range(len(loads))]
        line(f"M{x + 30} {y + 67} H{xs[-1]}", color, 6)
        pad(x + 30, y + 67, color)
        text(x + 22, y + 114, "T8-S3", 20, INK, True)
        for dx, label in zip(xs, loads, strict=True):
            line(f"M{dx} {y + 67} v28", color, 5)
            dot(dx, y + 67, 8, color)
            pad(dx, y + 95, color, 7)
            center(dx, y + 127, label, 19, INK)


def resistor(x, y, value):
    box(x - 49, y - 17, 98, 34, WHITE, 4, INK)
    center(x, y + 6, value, 18, INK, mono=True)


def driver():
    panel(867, 488, 769, 505)
    text(893, 531, "Recording light", 29, INK, True)
    text(1609, 529, "OPTIONAL   /   3-6 V RING", 17, AMBER, True, "end", True)
    text(893, 569, "The button switch works without this circuit. The light does not.", 20, MUTED)
    with net("driver"):
        tag(895, 644, "+5V", PINK, 102)
        line("M997 644 H1045 M1143 644 H1253 M1418 644 H1547 V719 H1491", PINK, 5)
        center(1094, 612, "R1", 19, PINK, mono=True)
        resistor(1094, 644, "330 \u03a9")
        box(1253, 620, 165, 48, "#ffedc1", 8, "#da9826")
        center(1335, 651, "+   LED   -", 22, INK, mono=True)
        tag(895, 719, "GPIO 6", PURPLE, 102)
        line("M997 719 H1045 M1143 719 H1330", PURPLE, 5)
        center(1094, 694, "R2", 19, PURPLE, mono=True)
        resistor(1094, 719, "2.2 k\u03a9")
        line("M1213 719 V810 H1143 M1045 810 H945 V876 H1554", INK, 5)
        dot(1213, 719, 9, PURPLE)
        center(1094, 778, "R3", 19, INK, mono=True)
        resistor(1094, 810, "100 k\u03a9")
        box(1330, 691, 161, 146, PCB, 10)
        center(1350, 727, "B", 22, GOLD, mono=True)
        center(1471, 727, "C", 22, GOLD, mono=True)
        center(1410, 753, "Q1", 21, WHITE, mono=True)
        center(1410, 784, "2N3904", 22, WHITE, mono=True)
        center(1410, 826, "E", 22, GOLD, mono=True)
        line("M1410 837 V876", INK, 5)
        dot(1410, 876, 9, INK)
        tag(1510, 876, "GND", INK, 92)
    text(895, 928, "B = base    /    C = collector    /    E = emitter", 22, INK, True)
    text(895, 965, "Check the actual lead order and LED current before connecting.", 20, MUTED)


def connector_maps():
    panel(44, 488, 798, 505)
    text(70, 531, "Read the silkscreen", 29, INK, True)
    text(70, 569, "Match these views before flipping a board to attach the plugs.", 20, MUTED)
    # Bits & Parts p1924326 and p1924314, viewed from the labelled faces.
    wiring = {
        (part, label): pin for pin, (_, _, ends, _) in SIGNALS.items() for part, label, _ in ends
    }
    for r, c in ((130, PCB), (124, GOLD), (118, PCB), (13, GOLD), (7, "#07090b")):
        dot(217, 748, r, c)
    for dy, labels in ((-74, ("GND", "VDD", "SD")), (74, ("L/R", "WS", "SCK"))):
        for i, label in enumerate(labels):
            x = 155 + 62 * i
            pin = wiring.get(("Mic", label), "3V3" if label == "VDD" else "GND")
            with net(pin, reference=True):
                dot(x, 748 + dy, 12, GOLD)
                dot(x, 748 + dy, 7, PCB)
                center(x, 755 + dy * 0.59, label, 18, WHITE, mono=True)
                center(x, 754 + dy * 0.32, pin, 16, GOLD, mono=True)
    for y in (618, 878):
        dot(217, y, 11, WHITE)
    center(217, 917, "INMP441", 23)
    center(217, 949, "Sound hole facing you", 19, MUTED, False)
    box(401, 619, 410, 253, "#5d3183", 15)
    for x in (435, 777):
        dot(x, 653, 19, METAL)
        dot(x, 653, 14, WHITE)
    box(536, 608, 140, 72, "#158467", 6)
    for x, sign in ((570, "-"), (642, "+")):
        dot(x, 644, 24, "url(#metal2)")
        line(f"M{x - 6} 658 l12 -28", INK, 5)
        center(x, 705, sign, 27, WHITE, mono=True)
    chip(582, 708, 48, 44, 5)
    for x in (474, 502, 690, 718):
        for y in (705, 732):
            box(x, y, 19, 13, METAL, 2)
            box(x + 4, y, 11, 13, GOLD, 1)
    for i, pin in enumerate(("LRC", "BCLK", "DIN", "GAIN", "SD", "GND", "VIN")):
        to = wiring.get(("Amp", pin), {"VIN": "+5V", "GND": "GND"}.get(pin, "-"))
        x = 435 + 57 * i
        with net(to if to != "-" else "unused", reference=True):
            center(x, 789, pin, 18, WHITE, mono=True)
            dot(x, 818, 12, GOLD)
            dot(x, 818, 7, PCB)
            center(x, 858, to, 18, GOLD, mono=True)
    center(606, 917, "MAX98357A", 23)
    center(606, 949, "Screw side up. Pins are on the reverse.", 19, MUTED, False)
    center(439, 979, "Gold labels = destination. Dashes = check defaults below.", 17, MUTED, False)


def power_sheet():
    title(
        2,
        "Power & pinouts",
        "Each line is a separate rail. Make insulated branches. Never join the rails.",
    )
    rail("GND", 44, 156, 1592)
    rail("3V3", 44, 322, 798)
    rail("+5V", 867, 322, 769)
    connector_maps()
    driver()
    return finish(
        [
            (
                "Mic and OLEDs",
                "Ground L/R for the left channel. Mic SD is",
                "data, not shutdown. Check OLED VCC and GND",
                "against the label on each display.",
            ),
            (
                "Amp defaults",
                "Leave SD and GAIN open only on a breakout",
                "with enable pull-up and the desired default",
                "gain. Check VIN under load. Start quiet.",
            ),
            (
                "Power off to rewire",
                "Check all three rails for shorts. USB can",
                "feed +5V even with the switch off. Never",
                "connect a second supply to this header.",
            ),
        ]
    )


def tracer(signals, power):
    items = []
    for pin, (color, group, ends, _) in SIGNALS.items():
        label = " + ".join(f"{part} {terminal}" for part, terminal, _ in ends)
        x, _ = header(pin)
        zone = "dial" if x > 840 else "audio" if group == "Audio" else "face"
        items.append(
            [str(pin), group, f"GPIO {pin}", label, NOTES.get(pin, NOTES[group]), color, zone]
        )
    for pin, (color, loads) in RAILS.items():
        zone = "rails" if pin == "GND" else pin
        items.append([pin, "Power", pin, ", ".join(loads), NOTES[pin], color, zone])
    items += [
        ["speaker", "Audio", "OUT +/-", "Speaker +/-", NOTES["speaker"], RED, "speaker"],
        ["driver", "Power", "Q1", "Recording light", NOTES["driver"], PURPLE, "driver"],
    ]
    template = (HERE / "tracer.html.in").read_text(encoding="utf-8")
    return (
        template.replace("<!--signals-->", signals)
        .replace("<!--power-->", power)
        .replace("/*nets*/", json.dumps(items))
    )


def export_print():
    inkscape = shutil.which("inkscape") or "/Applications/Inkscape.app/Contents/MacOS/inkscape"
    with tempfile.TemporaryDirectory() as tmp:
        pdfs = []
        for stem in ("v2", "v2-power"):
            src = HERE / f"{stem}.svg"
            pdf = Path(tmp) / f"{stem}.pdf"
            subprocess.run(
                [
                    inkscape,
                    src,
                    "--export-width=3360",
                    f"--export-filename={src.with_suffix('.png')}",
                ],
                check=True,
            )
            subprocess.run([inkscape, src, f"--export-filename={pdf}"], check=True)
            pdfs.append(pdf)
        subprocess.run(["pdfunite", *pdfs, HERE / "v2.pdf"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print", action="store_true")
    options = parser.parse_args()
    signals, power = signal_sheet(), power_sheet()
    for name, body in (
        ("v2.svg", signals),
        ("v2-power.svg", power),
        ("v2.html", tracer(signals, power)),
    ):
        (HERE / name).write_text(body, encoding="utf-8")
    if options.print:
        export_print()
