# Yamper

A small talking robot pup you build yourself. It has two round OLED eyes, a mouth, one button, a small dial, and a battery that you charge with USB-C.

![Yamper](hardware/images/front.jpg)

> **Status:** the case, the software and the website are finished on the computer. Nothing has been printed or run on a real Pi yet, and the website is not online. What still has to be checked is in [docs/OWNER_TASKS.md](docs/OWNER_TASKS.md).

## What it does

- **Talk.** Hold the button and speak, or tap it once and just speak. After an answer it listens for 8 more seconds, so you can go on without the button. Press while it talks to interrupt it.
- **Has a character.** Moods that change with the time, the battery and attention. It learns your name and remembers what you tell it, until you say "forget everything".
- **Works without AI too.** Time, date, timers, alarms, reminders, volume, battery, jokes, dice and "what can you do" are answered on the robot itself.
- **Can listen for "Hey Yamper"**, if you turn that on, and only while it is charging. Then you need no button. It is off by default.
- **Has a dial.** Turn it for the volume, press it to mute, and hold it for a short menu that Yamper reads out loud.
- **Has a website** that shows what your Yamper does right now: its eyes, battery, timers and what it knows about you. Change it from your phone and from your computer.
- **Looks in your calendar and to-do list**, if you connect them. It can read and add, never send or delete.
- **Keeps private things private.** The light in the button is on while it records. Sound is never stored, conversations are never in the logs, and the website cannot read what Yamper knows.

You need one AI service. The easiest is OpenRouter: log in on the website, and set how much it may cost in a month. A key for [Hack Club AI](https://ai.hackclub.com/dashboard), free for teenagers, or OpenAI works too. What you say goes to that service, and with the standard settings to Google to turn speech into text and back.

## Try it without any hardware

```bash
cd software
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m yamper --simulate
```

Type a sentence, or `:help`. To try the website with a simulated Yamper, see [docs/WEBSITE.md](docs/WEBSITE.md).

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
| `site` | The website and its server |
| `hardware/cad` | Files to print, STEP files, and the program that makes them |
| `hardware/wiring` | The list of wires and the diagram |
| `docs` | Guides |

How the case was designed is in [hardware/docs/DESIGN.md](hardware/docs/DESIGN.md), and how the software fits together in [docs/SOFTWARE.md](docs/SOFTWARE.md).
