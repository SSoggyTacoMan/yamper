# Speed

**Nothing here has been measured on a real Pi yet.** The goals are goals.

## After every answer

One line in the log, without any words from the conversation:

```text
YAMPER_TIMING outcome=ok record_ms=2140 stt_ms=... llm_ms=... tts_ms=... play_ms=... first_sound_ms=... total_ms=... segments=2
```

| Field | Time |
|---|---|
| `record_ms` | You talk |
| `stt_ms` | Speech becomes text |
| `llm_ms` | The language model writes, until its last word |
| `tts_ms` | Text becomes speech, all sentences together. This overlaps with writing and speaking |
| `play_ms` | It speaks |
| `first_sound_ms` | **From when you stop talking until the first word.** This is what you feel |
| `total_ms` | Everything |
| `segments` | Sentences |

`outcome` is `ok`, `local` (answered on the robot), `nothing` (no speech), `again` (pressed again), `interrupted`, or the kind of problem.

## After every start

```text
YAMPER_BOOT eyes_s=... robot_s=... network_s=... ready_s=... uptime_s=...
```

`eyes_s` is from the start of the program until the eyes open, and `uptime_s` is from when the Pi got power. The network is never waited for.

## Goals and measurements

| What | Goal | Pi Zero 2 W | Laptop with a real key |
|---|---|---|---|
| `first_sound_ms`, answer from the model | below 3000 | not measured | not measured |
| `first_sound_ms`, answer from the robot, stored speech | below 1500 | not measured | not measured |
| `uptime_s` when the eyes open | below 40 | not measured | |
| Free memory while talking | above 100 MB | not measured | |
| Temperature after 15 minutes of talking and charging | below 70 °C | not measured | |
| Awake on one battery, talking now and then | above 5 hours | not measured | |

Collect them on the Pi:

```bash
journalctl -u yamper -o cat | grep -E "YAMPER_(TIMING|BOOT)" | tail -20
```

And on a laptop, which uses your API quota:

```bash
cd software && python -m yamper --simulate --real-ai | tee /tmp/yamper.log
```

## What goes over the internet to the website

Counted with `python tools/measure_traffic.py` in `software`: the real robot software on a clock that jumps ahead, for one whole day. The last column adds what TLS, TCP and IP need for every message, which is an estimate.

| One day | Sent by Yamper | Sent to Yamper | Messages | With TLS and TCP |
|---|---|---|---|---|
| Idle | 990 | 928 | 12 kB | 231 kB |
| In use | 1184 | 1122 | 58 kB | 321 kB |

"In use" is 40 questions, the website open three times for half an hour together, and sliders that move for half a minute. Most messages are heartbeats of one letter, every 90 seconds. Cloudflare answers those without waking the server, and does not charge for them.

This has nothing to do with the sound and text that go to the AI services when you talk. That is much more: about 30 kB for every second that you speak, and the same for the answer.

## What makes it fast

- The first sentence is spoken while the model is still writing the rest.
- Recording stops when you stop talking, and silence at both ends is cut off before sending.
- Connections are opened while you talk.
- Fixed sentences are stored as sound after the first time.
- Only the changed part of the eyes is sent to the screens. When they are slow, there are fewer pictures per second, and nothing else waits for them.
- When an AI service is down it is skipped for a while, instead of tried again every time.
