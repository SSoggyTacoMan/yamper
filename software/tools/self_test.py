"""Checks config, API key presence, audio devices, internet, eyes, button, speaker, and mic."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

print("=== Yamper Self Test ===")

# 1. Config Test
try:
    from yamper import config
    print("[OK] Config loaded")
except Exception as e:
    print(f"[FAIL] Config load failed: {e}")
    sys.exit(1)

# 2. API Key Test
if config.LLM_PROVIDER == "openrouter":
    if not config.is_placeholder_secret(config.OPENROUTER_API_KEY):
        print("[OK] OPENROUTER_API_KEY present")
    else:
        print("[FAIL] OPENROUTER_API_KEY missing")
elif config.LLM_PROVIDER == "hackclub":
    if not config.is_placeholder_secret(config.HACKCLUB_API_KEY):
        print("[OK] HACKCLUB_API_KEY present")
    else:
        print("[FAIL] HACKCLUB_API_KEY missing")
elif config.LLM_PROVIDER == "openai":
    if not config.is_placeholder_secret(config.OPENAI_API_KEY):
        print("[OK] OPENAI_API_KEY present")
    else:
        print("[FAIL] OPENAI_API_KEY missing")

# 3. Audio Devices List
try:
    import sounddevice as sd
    print("\n--- Audio Devices ---")
    print(sd.query_devices())
    print("---------------------\n")
    print("[OK] Audio devices listed")
except Exception as e:
    print(f"[FAIL] Could not list audio devices: {e}")

# 4. Internet Check
try:
    from yamper import wifi
    if wifi.internet_ok():
        print("[OK] Internet connection works")
    else:
        print("[FAIL] No internet connection")
except Exception as e:
    print(f"[FAIL] Internet check failed: {e}")

# 5. I2C / OLED
try:
    from yamper import eyes
    e = eyes.Eyes()
    e.start()
    e.set_state("thinking")
    print("[OK] OLED eyes initialized")
    time.sleep(1)
    e.stop()
except Exception as ex:
    print(f"[FAIL] OLED eyes failed: {ex}")

# 6. Button
try:
    from yamper.button import Button
    b = Button()
    b.set_led(True)
    print("[OK] Button initialized")
    b.cleanup()
except Exception as ex:
    print(f"[FAIL] Button failed: {ex}")

# 7. Speaker beep
try:
    from yamper import audio
    import numpy as np
    import sounddevice as sd
    print("Playing beep...")
    if sys.platform != "darwin" and not audio.has_sd:
        print("[SKIP] sounddevice not available, skipping beep")
    else:
        t = np.linspace(0, 1.0, int(config.TTS_SAMPLE_RATE * 1.0), False)
        tone = np.sin(440 * t * 2 * np.pi)
        tone_int16 = (tone * 32767).astype(np.int16)
        sd.play(tone_int16, samplerate=config.TTS_SAMPLE_RATE, blocking=True, device=config.SPEAKER_DEVICE_INDEX)
        print("[OK] Speaker beep played")
except Exception as ex:
    print(f"[FAIL] Speaker beep failed: {ex}")

# 8. Mic record
try:
    from yamper import audio
    import sounddevice as sd
    print("Recording for 2 seconds...")
    if sys.platform != "darwin" and not audio.has_sd:
        print("[SKIP] sounddevice not available, skipping record")
    else:
        rec = sd.rec(int(2.0 * config.MIC_SAMPLE_RATE), samplerate=config.MIC_SAMPLE_RATE, channels=config.MIC_CHANNELS, dtype=config.MIC_DTYPE, device=config.MIC_DEVICE_INDEX)
        sd.wait()
        print(f"[OK] Recorded {len(rec)} frames")
except Exception as ex:
    print(f"[FAIL] Mic record failed: {ex}")

# 9. PiSugar battery (optional; silent if pisugar-server is absent)
try:
    from yamper.battery import PiSugarBattery
    reading = PiSugarBattery().read()
    if reading is not None:
        print(f"\n[OK] PiSugar battery: {reading.percent:.1f}%")
    else:
        print("\n[SKIP] PiSugar server not detected (optional)")
except Exception as ex:
    print(f"\n[SKIP] PiSugar battery check skipped: {ex}")

# 10. Shutdown permission (sudoers rule, exact command, no wildcard)
try:
    from yamper.power import shutdown_permission_ok
    print("\n[Shutdown] Checking sudoers permission for exact shutdown command...")
    if shutdown_permission_ok():
        print("[OK] Shutdown permission present")
    else:
        print(
            "[FAIL] Shutdown permission missing; install "
            "software/systemd/yamper-shutdown.sudoers (see docs/SOFTWARE_SETUP.md)"
        )
except Exception as ex:
    print(f"[FAIL] Shutdown permission check failed: {ex}")

print("\n=== Test Complete ===")
