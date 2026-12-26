# Yamper

A small talking robot pup you build yourself. It has two round OLED eyes, a mouth, one button, and a battery that you charge with USB-C.

![Yamper](hardware/images/front.jpg)

> **Status:** the case and the software are finished on the computer, and nothing has been printed or run on a real Pi yet. What still has to be checked is in [docs/OWNER_TASKS.md](docs/OWNER_TASKS.md).

## What it does

- **Talk.** Hold the button and speak, or tap it once and just speak. After an answer it listens for 8 more seconds, so you can go on without the button. Press while it talks to interrupt it.
- **Has a character.** Moods that change with the time, the battery and attention. It learns your name and remembers what you tell it, until you say "forget everything".
- **Works without AI too.** Time, date, timers, alarms, reminders, volume, battery, jokes, dice and "what can you do" are answered on the robot itself.
- **Can listen for "Hey Yamper"**, if you turn that on, and only while it is charging. Then you need no button. It is off by default.
- **Has a settings page** for your phone: WiFi, API keys, voice, memory, updates and health. Say "open settings".
- **Keeps private things private.** The light in the button is on while it records. Sound is never stored, and conversations are never in the logs.

You need an API key for one AI service. [Hack Club AI](https://ai.hackclub.com/dashboard) is free for teenagers; OpenRouter and OpenAI work too. What you say goes to that service, and with the standard settings to Google to turn speech into text and back.

## Try it without any hardware

```bash
cd software
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m yamper --simulate --portal
```

Type a sentence, or `:help`. The settings page is on the address it prints.

## Build one

1. Get the parts: [docs/BOM.md](docs/BOM.md)
2. Print the fit test, then the case: [hardware/docs/PRINTING.md](hardware/docs/PRINTING.md)
3. Prepare the memory card: [docs/SOFTWARE_SETUP.md](docs/SOFTWARE_SETUP.md)
4. Connect everything on the table: [docs/WIRING.md](docs/WIRING.md)
5. Build it in: [hardware/docs/ASSEMBLY.md](hardware/docs/ASSEMBLY.md)

## What is where

| Folder | What |
|---|---|
| `software/yamper` | The program |
| `software/tools` | Tests for the real parts |
| `software/tests` | Tests that need no hardware |
| `software/install.sh` | Sets up a Pi |
| `hardware/cad` | Files to print, STEP files, and the program that makes them |
| `hardware/wiring` | The list of wires and the diagram |
| `docs` | Guides |

How the case was designed is in [hardware/docs/DESIGN.md](hardware/docs/DESIGN.md), and how the software fits together in [docs/SOFTWARE.md](docs/SOFTWARE.md).
