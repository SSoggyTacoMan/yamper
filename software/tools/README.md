# Manual tools

Manual hardware/API scripts (real hardware, not run by pytest or CI). Run from `software/` with the project venv active.

- `test_eyes.py` — Cycles every eye state on both OLED displays for 3 seconds each.
- `test_button.py` — Prints button press/release events and toggles the button LED.
- `test_speaker.py` — Plays a 2-second 440 Hz tone on the speaker.
- `test_mic.py` — Records 3 seconds from the microphone, saves `test_recording.wav`, and plays it back.
- `test_openai.py` — Sends a short chat prompt and plays the TTS reply using the configured provider (not only OpenAI).
- `test_hardware.py` — Runs the full guided hardware test: eyes, button, speaker, mic, and API. Exits 1 if anything had a problem.
- `self_test.py` — Checks config, API key presence, audio devices and programs, internet, WiFi setup permission, eyes, button, speaker, mic level, PiSugar battery if present, and shutdown permission. Exits 1 if anything failed.
