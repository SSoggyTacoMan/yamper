# Tests for the real parts

Run these on the Pi, in `software/`, with the service stopped (`sudo systemctl stop yamper`) and the environment active (`source .venv/bin/activate`).

| Tool | What it does |
|---|---|
| `self_test.py` | Checks everything it can by itself, and says `OK`, `WARN` or `FAIL`. Start here |
| `test_hardware.py` | You look, press and listen: eyes, button, speaker, microphone, AI |
| `align_eyes.py` | Shows L/R, centre lines and a one-pixel border on the fit print for 30 seconds |
| `test_eyes.py` | Every face, one after the other |
| `test_dial.py` | Shows every click and press of the dial |
| `measure_traffic.py` | Counts what goes to the website in a day. Needs no Pi |
| `test_button.py` | Counts presses, and turns the light on while you hold |
| `test_speaker.py` | Plays a sound |
| `test_mic.py` | Records 3 seconds to `test_recording.wav` and plays it back. Delete the file afterwards |
| `test_openai.py` | Asks the chosen AI service to say hello. The name is old; it works for every service |
