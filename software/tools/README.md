# Tests for the real parts

Run these on the Pi, in `software/`, with the service stopped (`sudo systemctl stop yamper`) and the environment active (`source .venv/bin/activate`).

| Tool | What it does |
|---|---|
| `self_test.py` | Checks everything it can by itself, and says `OK`, `WARN` or `FAIL`. Start here |
| `test_hardware.py` | You look, press and listen: eyes, button, speaker, microphone, AI |
| `test_eyes.py` | Every face, one after the other |
| `test_button.py` | Counts presses, and turns the light on while you hold |
| `test_speaker.py` | Plays a sound |
| `test_mic.py` | Records 3 seconds to `test_recording.wav` and plays it back. Delete the file afterwards |
| `test_openai.py` | Asks the chosen AI service to say hello. The name is old; it works for every service |
