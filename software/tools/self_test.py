"""Checks config, API keys, audio, internet, WiFi setup permission, eyes, button, battery, and shutdown.

Exits 1 if any check fails. Missing hardware is a failure, never a silent fallback.
"""

import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SILENT_PEAK = 50
NETWORK_PERMISSIONS = (
    "org.freedesktop.NetworkManager.network-control",
    "org.freedesktop.NetworkManager.settings.modify.system",
    "org.freedesktop.NetworkManager.wifi.scan",
    "org.freedesktop.NetworkManager.wifi.share.open",
    "org.freedesktop.NetworkManager.wifi.share.protected",
)


class Skip(Exception):
    pass


def check_config():
    from yamper import config

    config.validate_api_keys(config.load_config())
    return f"Config and API keys present (LLM_PROVIDER={config.LLM_PROVIDER})"


def check_audio_devices():
    import sounddevice as sd

    print("\n--- Audio devices (numbers for MIC_DEVICE_INDEX / SPEAKER_DEVICE_INDEX) ---")
    print(sd.query_devices())
    print("---")
    return "Audio devices listed"


def check_audio_tools():
    from yamper import config

    needed = ["ffmpeg"] if config.TTS_PROVIDER == "free" else []
    if config.STT_PROVIDER == "free" and sys.platform.startswith("linux"):
        needed.append("flac")
    missing = [name for name in needed if shutil.which(name) is None]
    if missing:
        raise RuntimeError(f"missing programs: sudo apt install {' '.join(missing)}")
    return "Audio programs installed"


def check_internet():
    from yamper import wifi

    if wifi.is_mock():
        raise Skip("WiFi is mocked on this computer")
    if not wifi.internet_ok():
        raise RuntimeError("no internet connection")
    return "Internet connection works"


def check_wifi_permission():
    from yamper import wifi

    if wifi.is_mock():
        raise Skip("WiFi is mocked on this computer")
    result = subprocess.run(
        ["nmcli", "-t", "-f", "PERMISSION,VALUE", "general", "permissions"],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    granted = dict(line.rsplit(":", 1) for line in result.stdout.splitlines() if ":" in line)
    denied = [name for name in NETWORK_PERMISSIONS if granted.get(name) != "yes"]
    if denied:
        raise RuntimeError(
            f"not allowed: {', '.join(denied)}; install "
            "software/polkit/50-yamper-networkmanager.rules (see docs/SOFTWARE_SETUP.md)"
        )
    return "WiFi setup permission present"


def check_eyes():
    from yamper import config
    from yamper.eyes import Eyes
    from yamper.hardware import FakeDisplay

    eyes = Eyes()
    missing = [
        f"{address:#x}"
        for address, display in (
            (config.OLED_LEFT_ADDR, eyes.left),
            (config.OLED_RIGHT_ADDR, eyes.right),
        )
        if isinstance(display, FakeDisplay)
    ]
    eyes.start()
    eyes.set_state("thinking")
    time.sleep(1)
    eyes.stop()
    if missing:
        raise RuntimeError(f"no OLED at {', '.join(missing)}")
    return "Both OLED eyes initialized"


def check_button():
    from yamper.button import Button
    from yamper.hardware import FakeButton

    button = Button()
    try:
        if isinstance(button.input, FakeButton):
            raise RuntimeError("GPIO is not available")
        button.set_led(True)
        time.sleep(1)
        if button.is_pressed():
            raise RuntimeError("button reads as pressed; release it or check the wiring")
    finally:
        button.cleanup()
    return "Button initialized (its LED was on for 1 second)"


def check_speaker():
    from yamper import audio

    print("Playing beep...")
    if not audio.play_tone(440, 1.0, 0.5):
        raise RuntimeError("beep could not be played")
    return "Beep sent to the speaker (did you hear it?)"


def check_microphone():
    import io
    import wave

    import numpy as np
    from yamper import audio

    print("Recording for 2 seconds, please speak...")
    wav_bytes = audio.record_seconds(2.0)
    if not wav_bytes:
        raise RuntimeError("recording failed")
    with wave.open(io.BytesIO(wav_bytes)) as wav:
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    peak = int(np.abs(samples.astype(np.int32)).max(initial=0))
    if peak < SILENT_PEAK:
        raise RuntimeError(f"recording is silent (peak {peak}/32767); check the mic wiring")
    return f"Microphone recorded sound (peak {peak}/32767)"


def check_battery():
    from yamper.battery import PiSugarBattery

    reading = PiSugarBattery().read()
    if reading is None:
        raise Skip("PiSugar server not detected (optional)")
    return f"PiSugar battery: {reading.percent:.1f}%"


def check_shutdown():
    from yamper.power import shutdown_permission_ok

    if not shutdown_permission_ok():
        raise RuntimeError(
            "shutdown permission missing; install "
            "software/systemd/yamper-shutdown.sudoers (see docs/SOFTWARE_SETUP.md)"
        )
    return "Shutdown permission present"


CHECKS = (
    check_config,
    check_audio_devices,
    check_audio_tools,
    check_internet,
    check_wifi_permission,
    check_eyes,
    check_button,
    check_speaker,
    check_microphone,
    check_battery,
    check_shutdown,
)


def main(checks=CHECKS):
    print("=== Yamper Self Test ===")
    failed = 0
    for check in checks:
        try:
            print(f"[OK] {check()}")
        except Skip as reason:
            print(f"[SKIP] {reason}")
        except Exception as exc:
            failed += 1
            print(f"[FAIL] {check.__name__.removeprefix('check_')}: {exc}")
    print(f"\n=== Test Complete: {failed} failed ===")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
