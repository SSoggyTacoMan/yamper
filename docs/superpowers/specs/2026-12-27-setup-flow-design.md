# A setup that takes you by the hand

**Why.** A new Yamper never has WiFi, but the site asked for its code first. After sending the password the phone lost Yamper and got a list of chores. The eyes did not show a wrong password, nothing explained 5 GHz, and the WiFi page did not look like the site.

**What the owner approved** (27 December 2026):

1. **Wake up.** The site asks "Are my eyes open?" with a picture of the button. Yamper says hi out loud.
2. **WiFi.** The site shows how to join "Yamper Setup", and the WiFi page opens by itself. The eyes show the name, and Yamper says what to do.
3. **Password.** The WiFi page has the colours of the site and moving eyes, a big list, a button that shows the password, and a tip about 5 GHz. Yamper's eyes follow: trying, then happy or "wrong password". After a mistake the hotspot returns by itself and the page says what went wrong.
4. **Pair.** "Found me! Press my dial." Then the eyes become hearts, stars, swirls or sunglasses, and you tap the same picture on the page. No typing, when phone and Yamper share an internet connection. Otherwise the four characters, as before.
5. **Make it yours.** Colour, name, brain, apps, and a small party. Yamper reacts to each choice.

**WiFi setup** in the dial menu uses the same page when you move or travel.

**Not doing:** Bluetooth (browsers on an iPhone cannot), WiFi by sound, a sticker or QR code.

## Approaches for finding Yamper

| | Trade-off |
|---|---|
| Always type the code | Works everywhere, but is work |
| **Same internet address, then press the dial** (chosen) | Nothing to type, and still needs a hand on the real Yamper |
| Same internet address only | Easiest, but at a school someone could take the Yamper of another person |

## Rules for pairing with the dial

- Only a logged-in, invited person can look. The lobby compares the address of the browser with that of the waiting Yampers: IPv4 in full, IPv6 the first 64 bits. The address stays with the open connection and is never stored in the database or logged.
- It only asks when **exactly one** Yamper that can do this waits there. None or several: the code.
- Looking lasts 12 seconds and the page repeats it every 3. Whoever leaves the page stops asking.
- Only a press on the dial while the eyes ask for it counts, and it does not mute. The server checks the time and the question again. This protects the Yamper of somebody else.
- After the press the server picks one of four faces, and only the Yamper hears which. The person taps what the real eyes show. One try, then only the code works. This protects the person: a program on the same network could pretend to be a Yamper and press by itself, but it cannot change the eyes of the real one.
- When a second household asks for the same Yamper, the question is dropped and both use the code.
- A Yamper with older software does not say that it can do this, so it keeps using the code.

## What only the real Pi can prove

How each phone opens the WiFi page, how long joining takes, and which words NetworkManager uses for a wrong password. An unknown reason gives the general line "Check the password and try again."
