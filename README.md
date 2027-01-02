# Yamper

Yamper is a small 3D-printed robot you talk to. It has two OLED screens for eyes, a talk button, a volume dial and a battery that charges over USB-C. You build it yourself, and it works in its dock or in your bag.

![Yamper](hardware/images/front.jpg)

**Nobody has built one yet.** The case, the software and the website are finished and tested on a computer, but nothing has been printed or run on a real Pi. The website is online at [yamper.ssoggy.com](https://yamper.ssoggy.com). What still needs checking on real hardware is in [docs/OWNER_TASKS.md](docs/OWNER_TASKS.md).

There are two versions. This page describes V1, which runs on a Raspberry Pi Zero 2 W. V2 is a cheaper prototype on an ESP32-S3: see the [build guide](hardware/docs/V2_BUILD.md) ([PDF](hardware/docs/V2_BUILD.pdf)), the [parts](docs/V2_BOM.md), the [bridge](v2/README.md) and the [plan](docs/V2_PLAN.md).

## What it does

Hold the button and talk, or tap it once and talk. After an answer it keeps listening for 8 seconds, so you can go on without the button. Press the button while it talks to interrupt it.

It can search the web. If you say "research" and a subject, it reads for longer, tells you the result, and puts the report with its sources on the website.

You can connect Google Calendar, Todoist, Gmail, Notion, Slack, Google Drive, GitHub, Linear and Spotify. It can read them, add an event or a to-do, and control the music. It can't send, change or delete anything.

Time, timers, alarms, reminders, volume and battery are handled on the robot itself, without AI. The dial sets the volume, mutes when you press it, and opens a spoken menu when you hold it. The wake word "Hey Yamper" is off by default and only works while it charges.

The eyes show what it is doing: a magnifying glass while it searches, the time while it charges, sunglasses when you unplug it. Spin the dial too fast and it gets dizzy.

On the website you can chat with it, set timers, read its research, see and delete what it remembers about you, and change its settings.

## Privacy and cost

The light in the button is on while it records. Sound is never stored, conversations are not logged, and the website's server can't read what Yamper knows about you.

What you say does go to an AI service that you choose: your own ChatGPT Plus or Pro plan, OpenRouter with a monthly limit that you set, OpenAI, or [Hack Club AI](https://ai.hackclub.com/dashboard), which is free for teenagers. With the standard settings, Google turns speech into text and back.

## Try it without hardware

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
