# Yamper

**ESP32-S3 prototype:** [V2 parts and soldering checks](docs/V2_BOM.md) · [Build Yamper V2](hardware/docs/V2_BUILD.md) · [Printable bench guide](hardware/docs/V2_BUILD.pdf) · [Try the bridge](v2/README.md) · [Validation plan](docs/V2_PLAN.md). The Pi-based instructions below describe V1.

A personal assistant in a small robot that you build yourself. Take it along in your bag, or put it in its dock and just talk to it. It has two expressive OLED eyes, one talk button, a small dial, and a battery that you charge with USB-C.

![Yamper](hardware/images/front.jpg)

> **Status:** the case, the software and the website are finished on the computer. Nothing has been printed or run on a real Pi yet, and the website is online at [yamper.ssoggy.com](https://yamper.ssoggy.com) with Turnstile and Resend login codes (receiving a live login code and connecting an app there are not tested yet). What still has to be checked is in [docs/OWNER_TASKS.md](docs/OWNER_TASKS.md).

## What it does

- **Talk.** Hold the button and speak, or tap it once and just speak. After an answer it listens for 8 more seconds, so you can go on without the button. Press while it talks to interrupt it.
- **Finds things out.** It searches the web when it needs to, and when you say "research" it digs into a subject, tells you the result, and puts the whole report with its sources on the website.
- **Knows your things**, if you connect them: Google Calendar, Todoist, Gmail, Notion, Slack, Google Drive, GitHub, Linear and Spotify. It can read, add an event or a to-do, and control the music. It can never send, change or delete.
- **Shows what it does with its eyes.** A magnifying glass while it searches, sunglasses when you take it along, tears of laughter, a fly that it follows, and dizzy when you spin the dial.
- **Is at home in two places.** In its dock it shows the time and stays awake during the day. On the go it saves its battery and can use the hotspot of your phone.
- **Has a character.** Moods that change with the time, the battery and attention. It learns your name and remembers what you tell it, until you say "forget everything".
- **Works without AI too.** Time, date, timers, alarms, reminders, volume, battery, jokes, dice and "what can you do" are answered on the robot itself.
- **Can listen for "Hey Yamper"**, if you turn that on, and only while it is charging. Then you need no button. It is off by default.
- **Has a dial.** Turn it for the volume, press it to mute, and hold it for a short menu that Yamper reads out loud.
- **Has a dashboard** on the web, in the colour of your own Yamper. Chat with it, set timers, read its research, see what it knows, tell it in your own words how to be, and change everything else.
- **Keeps private things private.** The light in the button is on while it records. Sound is never stored, conversations are never in the logs, and the website cannot read what Yamper knows.

You need one AI service. If you have ChatGPT Plus or Pro, Yamper can use that. Or log in to OpenRouter on the website, and set how much it may cost in a month. A key for [Hack Club AI](https://ai.hackclub.com/dashboard), free for teenagers, or OpenAI works too. What you say goes to that service, and with the standard settings to Google to turn speech into text and back.

## Try it without any hardware

```bash
cd software
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m yamper --simulate
```

Type a sentence, or `:help`. To try the website with a simulated Yamper, see [docs/WEBSITE.md](docs/WEBSITE.md). On a Mac, double-click `Yamper.command` for one that looks, listens and talks for real.

## Build one

1. Get the parts: [docs/BOM.md](docs/BOM.md)
2. Print the fit face and eye clamp: [hardware/docs/PRINTING.md](hardware/docs/PRINTING.md)
3. Prepare the memory card: [docs/SOFTWARE_SETUP.md](docs/SOFTWARE_SETUP.md)
4. Connect everything on the table: [docs/WIRING.md](docs/WIRING.md)
5. [Check both eye borders](hardware/docs/PRINTING.md#1-print-the-fit-test-first), then print the full case.
6. Build it in: [hardware/docs/ASSEMBLY.md](hardware/docs/ASSEMBLY.md)

You can use [yamper.ssoggy.com](https://yamper.ssoggy.com), or self-host the website on your own Cloudflare account with Resend (or Cloudflare Email Sending) and Turnstile: see [docs/WEBSITE.md](docs/WEBSITE.md#putting-it-online).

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
