# Set up the Pi

From an empty memory card to a talking robot. You need a computer with a card reader, your WiFi password, and an API key for one AI service ([Hack Club](https://ai.hackclub.com/dashboard), [OpenRouter](https://openrouter.ai/keys) or [OpenAI](https://platform.openai.com/api-keys)).

## 1. Write the memory card

1. Open [Raspberry Pi Imager](https://www.raspberrypi.com/software/).
2. Choose **Raspberry Pi Zero 2 W** and **Raspberry Pi OS Lite (64-bit)**.
3. In the settings, fill in:
   - hostname `yamper`
   - username `pi` and a good password. It must be `pi`, because the service uses that name
   - your WiFi name and password. The Pi only knows 2.4 GHz WiFi
   - your timezone
   - SSH on
4. Write the card and put it in the Pi.

## 2. Install

Turn the Pi on and wait two minutes. Then on your computer:

```bash
ssh pi@yamper.local
```

On the Pi:

```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/SSoggyTacoMan/yamper.git ~/yamper
~/yamper/software/install.sh
sudo reboot
```

`install.sh` does everything else and takes about 15 minutes. It turns on the screens and sound, installs the programs, sets up the battery service, and lets Yamper start by itself. You can run it again at any time. Without a PiSugar, use `install.sh --no-pisugar`.

## 3. Add your key

Yamper starts without a key and tells you that it needs one.

1. Look at the eyes: they show an address and a code of six digits. If they don't, hold the button and say "open settings", or read them on the Pi with `journalctl -u yamper | grep "settings page"`.
2. Open the address on your phone, on the same WiFi.
3. Go to **AI**, choose your service, paste the key, and save.

You can also type it into `software/.env` on the Pi. That file lists every setting. What you choose on the settings page wins over the file.

## 4. Check the parts

Stop the service first, because it uses the same parts:

```bash
sudo systemctl stop yamper
cd ~/yamper/software && source .venv/bin/activate
python3 tools/self_test.py
```

Every line should say `OK`. `WARN` still works but could be better, and `FAIL` says what to do.

Then look and listen for yourself:

```bash
python3 tools/test_hardware.py    # eyes, button, speaker, microphone and AI, one by one
sudo systemctl start yamper
```

Single parts: see [software/tools/README.md](../software/tools/README.md).

## Every day

| You want to | Do this |
|---|---|
| Turn it on | On the back: press the power button briefly, then hold it until the four lights have come on |
| Turn it off | Hold the top button for 10 seconds; the eyes count down. Or say "turn off" |
| Wake it up | Tap the top button |
| Change WiFi | Say "open settings", or hold the top button while it starts. Without its WiFi it opens the hotspot **Yamper Setup** by itself |
| Update | Settings page, **Care** |
| Charge | USB-C on the back. It keeps working |

The setup hotspot has no password, so someone nearby could read the WiFi password that you type in. To protect it, put `WIFI_SETUP_AP_PASSWORD=` with 8 to 63 characters in `software/.env`.

## When something is wrong

Start with these two:

```bash
journalctl -u yamper -n 50
cd ~/yamper/software && .venv/bin/python3 -m yamper --doctor --hardware
```

| What you see | Try this |
|---|---|
| One eye or both stay black | `i2cdetect -y 1` must show `3c` and `3d`. Only `3c`: the second eye has the same address, see [WIRING.md](WIRING.md). `57` and `68` belong to the PiSugar |
| "No sound card" | `aplay -l` must show `sndrpigooglevoi`. Run `install.sh` again and restart. Leave GPIO 16 empty, the driver uses it |
| "I can't hear you" or it never understands you | Is L/R joined to GND on the microphone? Is the small hole free? Change the gain, `ttable.0.0`, in `/etc/asound.conf`: higher when it is too quiet, lower when it cracks |
| It stops listening too early, or never stops | Change `SILENCE_THRESHOLD` in `software/.env`: higher in a noisy room, lower for a quiet voice |
| No sound, or it cracks | Is VIN of the amplifier on 5 V? Are both speaker wires tight? Turn the volume down |
| Eyes with a crossed-out WiFi sign | No internet. After five minutes without WiFi it opens the setup hotspot |
| No setup hotspot | `journalctl -u yamper` with "Not authorized" means that the permission is missing: run `install.sh` again |
| It does not turn off | Run `install.sh` again. The self-test says whether it has permission |
| The service does not start | `systemctl status yamper`. After three crashes in two minutes it stays off: `sudo systemctl reset-failed yamper && sudo systemctl start yamper`. `skipped` means that `software/.env` is missing or has a mistake |
| The power button on the back does nothing | Press briefly first, then hold. That is the protection against pressing it by accident |
| The Pi restarts while it talks | The battery is empty or the USB-C charger is too weak |

For help, download the support file on the settings page under **Care**. It has no keys, names or conversations in it.

## Good to know

- **OpenAI speech stops on 6 January 2027.** Use `free` or `openrouter` for speech; OpenAI can stay for thinking.
- **The battery service was open to your network.** Out of the box, anyone on your WiFi may tell it to run commands as administrator. `install.sh` closes that. Its own page is then only reachable through `ssh -L 8421:127.0.0.1:8421 pi@yamper.local` and `http://localhost:8421`.
- **Test the low battery safely.** Unplug USB-C, stop the service, and run this. The first line warns once, the second one turns the Pi off. Do not put these values in `software/.env`, or it turns off at every start.

  ```bash
  BATTERY_LOW_PERCENT=100 BATTERY_CRITICAL_PERCENT=0 python3 -m yamper
  BATTERY_LOW_PERCENT=100 BATTERY_CRITICAL_PERCENT=100 python3 -m yamper
  ```
