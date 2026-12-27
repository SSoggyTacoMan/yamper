# Setup flow: plan

**Spec:** `docs/superpowers/specs/2026-12-27-setup-flow-design.md`

**Constraints:** no eye frames or audio over the network; passwords never in logs; only the admin invites; the approved look stays; nothing goes live or is pushed without a new yes; never claim that the real Pi works.

Every task: failing test, code, `pytest` / `npm run check`, commit.

- [x] **1. Why joining failed.** `wifi.connect(name, password) -> str`: `""`, `"password"`, `"missing"` or `"failed"`. `Network.failed: str` with the same words, and `problem` with a sentence for each. Cleared by `connect()` and when online.
- [x] **2. Eyes and voice.** Screens `wifi_try` and `press_dial` in `face.py` and `face.js`; `wifi_error` takes `text`. `Robot` shows them, and says one line when the hotspot opens within two minutes of starting, and one when joining from the hotspot worked or failed. A router that fails at night stays silent.
- [x] **3. WiFi page.** Moving eyes, show-password button, 5 GHz tip. While trying it keeps asking `/wifi`; a problem brings the list back with the same network chosen.
- [x] **4. Dial pairing.** Header `X-Yamper-Dial: 1`; `POST /api/pair/near` gives `{found: "none" | "ask" | "pick" | "many"}`; the lobby sends `{t:"ask", k, seconds}`; Yamper answers `{t:"press", k}`; the lobby sends `{t:"show", k, face, seconds}`, and `POST /api/pair/face` with the right face pairs. `{t:"hide"}` ends the question. The face was added during the work: without it, a program on the same network could pretend to be a Yamper.
- [x] **5. Site.** Steps `awake`, `wifi`, `code`, `colours`, `name`, `brain`, `apps`, `party`. Finding Yamper jumps from the first two to the third. Request `cheer` makes it react.
- [x] **6. Checks and docs.** Browser check with a Yamper without WiFi, from the hotspot to the party.

## Review focus

- Wrong password twice: the second message replaces the first.
- Dial pressed just after the time is over: nothing is paired, and no mute by surprise.
- Two Yampers on one address: the code, for both.
- The page is open while the phone is on "Yamper Setup": it has no internet, and must go on by itself afterwards.
- Someone presses "Type the code instead": the eyes go back to the code.
