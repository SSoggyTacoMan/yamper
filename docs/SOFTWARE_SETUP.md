# Set up the Pi

From an empty memory card to a talking robot. You need a computer with a card reader, your WiFi password, and ChatGPT Plus or Pro or an account at [OpenRouter](https://openrouter.ai).

## 1. Write the memory card

1. Open [Raspberry Pi Imager](https://www.raspberrypi.com/software/).
2. Choose **Raspberry Pi Zero 2 W** and **Raspberry Pi OS Lite (64-bit)**.
3. In the settings, fill in:
   - hostname `yamper`
   - username `pi` and a good password. It must be `pi`, because the service uses that name
   - your WiFi name and password, to install it. The Pi only knows 2.4 GHz WiFi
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

`install.sh` does everything else and takes about 15 minutes. It turns on the screens, sound and dial, installs the programs, sets up the battery service, and lets Yamper start by itself. You can run it again at any time. Without a PiSugar, use `install.sh --no-pisugar`.

## 3. Give it a home

Open `yamper.ssoggy.com` on your phone and log in with the code from your mail. Only people that the admin let in get one. The page takes you through the rest, one question at a time:

1. **WiFi.** Without a WiFi that it knows, Yamper makes its own network, **Yamper Setup**. Pick that in the WiFi list of your phone, choose your WiFi on the page that opens, and type the password. When something is wrong, the eyes and the page say what.
2. **Press the dial.** The website finds a Yamper that is on the same internet connection by itself. Press the dial, and tap the picture that its eyes show then. That proves that this Yamper is yours, and that the page found the real one.
3. **Or type the code.** With a different connection, or with more than one new Yamper, you type the four characters from its eyes. They work once, for ten minutes. New ones: hold the dial, and choose **Pairing code**.
4. Give it a name, choose the colours that you printed, and connect a brain: your ChatGPT Plus or Pro, or OpenRouter. Yamper logs in itself; the website never sees the key.

Without the website you can type a key into `software/.env` on the Pi, also one of [Hack Club](https://ai.hackclub.com/dashboard) or [OpenAI](https://platform.openai.com/api-keys). That file lists every setting. What you choose on the website wins over the file.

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
| Change the volume | Turn the dial. Press it to mute |
| Open the menu | Hold the dial. Turn to choose, press to pick, hold to leave. Yamper says every choice |
| Change WiFi | Hold the dial and choose **WiFi setup**, or just take it to another place: without its WiFi it opens the network **Yamper Setup** by itself. Join that with your phone, and the page opens |
| Update | It does that at night, while it charges |
| Give it away | On the website, **Settings, Give it away**. That wipes it. Until then nobody else can claim it |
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
| "Wrong password" on the eyes | Join **Yamper Setup** again. The page still has your network and what you typed |
| The website does not find it | Turn off mobile data or a VPN on your phone, so that both use the same WiFi. Or type the code from its eyes |
| Eyes with a crossed-out WiFi sign | No internet. After five minutes without WiFi it opens the setup hotspot |
| No setup hotspot | `journalctl -u yamper` with "Not authorized" means that the permission is missing: run `install.sh` again |
| The dial does nothing | `python3 -m yamper --doctor --hardware` must say `dial: OK`. Run `install.sh` again and restart |
| The volume goes the wrong way | Swap the wires A and B of the dial |
| The page does not open by itself in "Yamper Setup" | Open `http://192.168.4.1` in the browser. `install.sh` must have put `yamper-setup.conf` in `/etc/NetworkManager/dnsmasq-shared.d` |
| The website says that it is offline, but it works | `journalctl -u yamper | grep website`. It tries again by itself, at most five minutes apart |
| It does not turn off | Run `install.sh` again. The self-test says whether it has permission |
| The service does not start | `systemctl status yamper`. After three crashes in two minutes it stays off: `sudo systemctl reset-failed yamper && sudo systemctl start yamper`. `skipped` means that `software/.env` is missing or has a mistake |
| The power button on the back does nothing | Press briefly first, then hold. That is the protection against pressing it by accident |
| The Pi restarts while it talks | The battery is empty or the USB-C charger is too weak |

For help, send the output of `python3 -m yamper --doctor --hardware`. It has no keys, names or conversations in it.

## Good to know

- **OpenAI speech stops on 6 January 2027.** Use `free` or `openrouter` for speech; OpenAI can stay for thinking.
- **The battery service was open to your network.** Out of the box, anyone on your WiFi may tell it to run commands as administrator. `install.sh` closes that. Its own page is then only reachable through `ssh -L 8421:127.0.0.1:8421 pi@yamper.local` and `http://localhost:8421`.
- **Test the low battery safely.** Unplug USB-C, stop the service, and run this. The first line warns once, the second one turns the Pi off. Do not put these values in `software/.env`, or it turns off at every start.

  ```bash
  BATTERY_LOW_PERCENT=100 BATTERY_CRITICAL_PERCENT=0 python3 -m yamper
  BATTERY_LOW_PERCENT=100 BATTERY_CRITICAL_PERCENT=100 python3 -m yamper
  ```
