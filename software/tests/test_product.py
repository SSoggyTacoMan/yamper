"""The documents, the 3D model and the software describe one and the same robot."""

import importlib.util
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from yamper import config

REPO = Path(__file__).resolve().parents[2]


def _load(path):
    spec = importlib.util.spec_from_file_location(path.stem, REPO / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wires = _load(Path("hardware/wiring/wires.py"))
DEFAULTS = config.load_config({})


def _bcm(part, pin):
    header = next(header for owner, name, header in wires.WIRES if (owner, name) == (part, pin))
    match = re.match(r"GPIO (\d+)", wires.HEADER[header])
    return int(match.group(1)) if match else wires.HEADER[header]


def test_wires_go_to_the_pins_the_software_uses():
    assert _bcm("Button", "NO") == DEFAULTS.button_pin
    assert _bcm("Button", "LED +") == DEFAULTS.button_led_pin
    # Fixed by the Raspberry Pi: I2C bus 1 and the I2S pins of googlevoicehat-soundcard.
    assert DEFAULTS.i2c_port == 1
    for eye in ("Left eye", "Right eye"):
        assert (_bcm(eye, "SDA"), _bcm(eye, "SCL")) == (2, 3)
    assert _bcm("Microphone", "SCK") == _bcm("Amplifier", "BCLK") == 18
    assert _bcm("Microphone", "WS") == _bcm("Amplifier", "LRC") == 19
    assert (_bcm("Microphone", "SD"), _bcm("Amplifier", "DIN")) == (20, 21)


def test_dial_drivers_use_the_pins_of_the_dial():
    install = (REPO / "software/install.sh").read_text()
    turn = re.search(r"rotary-encoder,pin_a=(\d+),pin_b=(\d+)", install)
    press = re.search(r"gpio-key,gpio=(\d+)", install)
    assert [int(n) for n in turn.groups()] == [_bcm("Dial", "A"), _bcm("Dial", "B")]
    assert int(press.group(1)) == _bcm("Dial", "1")


def test_every_part_has_power_and_nothing_gets_5_volt_by_mistake():
    grounded = {part for part, _, pin in wires.WIRES if wires.HEADER[pin] == "GND"}
    assert grounded == {part for part, *_ in wires.WIRES}
    assert [part for part, _, pin in wires.WIRES if wires.HEADER[pin] == "5 V"] == ["Amplifier"]


def test_wiring_guide_lists_exactly_these_wires():
    text = (REPO / "docs/WIRING.md").read_text()
    listed, part = set(), None
    for line in text.splitlines():
        if line.startswith("### "):
            part = line[4:]
        match = re.match(r"\| ([^|]+) \| (\d+) \|", line)
        if match and part:
            listed.add((part, match.group(1).strip(), int(match.group(2))))
    assert listed == set(wires.WIRES)
    split = re.search(r"pins ([\d, and]+) go to two parts", text).group(1)
    assert [int(n) for n in re.findall(r"\d+", split)] == wires.SPLIT


def test_diagram_is_up_to_date():
    assert (REPO / "hardware/wiring/diagram.svg").read_text() == wires.diagram()


def test_v2_harness_matches_firmware():
    drawing = _load(Path("hardware/wiring/draw_v2.py"))
    cpp = (REPO / "firmware/src/main.cpp").read_text()
    pins = {
        (module, terminal): gpio
        for gpio, (_, _, ends, _) in drawing.SIGNALS.items()
        for module, terminal, _ in ends
    }
    for bus, side in (("Wire", "Left"), ("Wire1", "Right")):
        module = f"{side} OLED"
        assert f"{bus}.begin({pins[module, 'SDA']}, {pins[module, 'SCL']})" in cpp
    for name, endpoints in {
        "talkPin": [("Talk", "NO")],
        "ringPin": [("LED driver", "R2")],
        "dialA": [("EC11", "S1")],
        "dialB": [("EC11", "S2")],
        "mutePin": [("EC11", "KEY")],
        "bck_io_num": [("Mic", "SCK"), ("Amp", "BCLK")],
        "ws_io_num": [("Mic", "WS"), ("Amp", "LRC")],
        "data_in_num": [("Mic", "SD")],
        "data_out_num": [("Amp", "DIN")],
    }.items():
        gpio = int(re.search(rf"\b{name}\s*=\s*(\d+)", cpp)[1])
        assert {pins[endpoint] for endpoint in endpoints} == {gpio}


def test_v2_sheets_and_offline_tracer_are_current():
    drawing = _load(Path("hardware/wiring/draw_v2.py"))
    signals, power = drawing.signal_sheet(), drawing.power_sheet()
    for name, content in (("v2.svg", signals), ("v2-power.svg", power)):
        ET.fromstring(content)
        assert (drawing.HERE / name).read_text() == content
    assert (drawing.HERE / "v2.html").read_text() == drawing.tracer(signals, power)


def test_model_leaves_space_for_every_plug():
    source = (REPO / "hardware/cad/source/parts.py").read_text()
    pins = re.search(r"^USED_PINS = \(([\d, ]+)\)", source, re.M).group(1)
    assert [int(n) for n in pins.split(",")] == sorted({pin for *_, pin in wires.WIRES})


def test_eye_addresses_are_documented():
    text = (REPO / "docs/WIRING.md").read_text()
    assert f"0x{DEFAULTS.oled_left_addr:X}` is the left eye" in text
    assert f"0x{DEFAULTS.oled_right_addr:X}` is the right eye" in text


def test_every_printed_part_exists_and_is_documented():
    folder = REPO / "hardware/cad"
    facts = json.loads((folder / "metadata.json").read_text())
    printing = (REPO / "hardware/docs/PRINTING.md").read_text()
    assembly = (REPO / "hardware/docs/ASSEMBLY.md").read_text()
    for name, fact in facts.items():
        file = Path(fact["file"])
        assert (folder / file).is_file()
        assert (folder / "step" / file.with_suffix(".step").name).is_file()
        assert fact["closed"] is True
        assert max(fact["size_mm"]) < 180  # Bambu Lab A1 mini
        assert f"`{file.name}`" in printing
        if name != "fit_test_face":
            assert name.replace("_", " ") in assembly.lower()


@pytest.mark.parametrize(
    "document",
    [
        "README.md",
        *(str(path.relative_to(REPO)) for path in (REPO / "docs").glob("*.md")),
        *(str(path.relative_to(REPO)) for path in (REPO / "hardware/docs").glob("*.md")),
    ],
)
def test_links_and_repository_paths_in_documents_exist(document):
    path = REPO / document
    text = path.read_text()
    for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text):
        if "://" not in target:
            assert (path.parent / target).exists(), target
    if path.name in ("ROADMAP.md", "RESEARCH.md"):
        return
    for target in re.findall(r"`((?:software|hardware|docs)/[\w./-]+)`", text):
        assert (REPO / target).exists() or target == "software/.env", target


def test_settings_in_the_documents_are_real():
    names = {name.upper() for name in config.Config.__dataclass_fields__} | {"MAX_HISTORY"}
    example = (REPO / "software/.env.example").read_text()
    extra = {"AUDIO_PROVIDER", "SENTRY_DSN", "YAMPER_STATE_DIR", "YAMPER_SITE"}
    for name in re.findall(r"^#? ?([A-Z][A-Z0-9_]+)=", example, re.M):
        assert name in names | extra or name.startswith("SENTRY_"), name


def test_fit_pattern_reaches_every_edge_on_both_displays(monkeypatch):
    align = _load(Path("software/tools/align_eyes.py"))
    frames = {}

    class Screen:
        connected = True

        def __init__(self, address):
            self.address = address
            frames[address] = []

        def display(self, image):
            frames[self.address].append(image)

    monkeypatch.setattr(align, "OledDisplay", Screen)
    monkeypatch.setattr(align.time, "sleep", lambda _: None)
    assert align.main() == 0
    for address, label in ((config.OLED_LEFT_ADDR, "L"), (config.OLED_RIGHT_ADDR, "R")):
        pattern, cleared = frames[address]
        assert pattern.tobytes() == align.target(label).tobytes()
        assert pattern.size == (128, 64)
        for x in (0, 63, 127):
            assert all(pattern.getpixel((x, y)) for y in range(64))
        for y in (0, 31, 63):
            assert all(pattern.getpixel((x, y)) for x in range(128))
        assert not cleared.getbbox()
