# Yamper performance and latency

## Timing log line

Every interaction emits **one** journald-friendly line from `main.process_audio_interaction`:

```text
YAMPER_TIMING outcome=ok record_ms=... stt_ms=... llm_ms=... tts_ms=... decode_ms=... play_ms=... total_ms=... segments=...
```

- `record_ms`: time inside `record_while_pressed` (includes how long the button is held).
- `stt_ms`: time inside speech-to-text.
- `llm_ms`: wall time consuming the streaming LLM reply.
- `tts_ms`: summed time spent inside TTS calls (sentence segments run concurrently with playback).
- `decode_ms`: summed time decoding audio to PCM (WAV direct decode; MP3 fallback decode).
- `play_ms`: summed time playing PCM to the speaker.
- `total_ms`: wall time for the whole interaction.
- `segments`: number of sentence TTS segments.

Collect real lines on the Pi with:

```bash
journalctl -u yamper -o cat | grep YAMPER_TIMING | tail -20
```

Collect real lines on a laptop (real keys in `software/.env`, uses API quota):

```bash
cd software && python -m yamper --simulate --real-ai 2>&1 | tee /tmp/yamper-laptop.log
grep YAMPER_TIMING /tmp/yamper-laptop.log
```

## Measurements

**No real latency numbers have been measured in this session.** No API key was provided for simulate-mode measurement, and Pi hardware was not available. Per the project rule, no numbers are guessed here. The timing instrumentation itself is covered by mocked pytest checks (which verify the line format and stage accounting, not real device performance).

| Stage | What is timed | Laptop simulate with real API key | Pi Zero 2 W (real hardware) |
|---|---|---|---|
| record | microphone capture while button held | Not measured (no API key given) | Untested — owner task |
| STT | speech recognition provider call | Not measured (no API key given) | Untested — owner task |
| LLM | streaming chat reply wall time | Not measured (no API key given) | Untested — owner task |
| TTS | summed sentence TTS calls | Not measured (no API key given) | Untested — owner task |
| decode | WAV direct PCM / MP3 fallback decode | Not measured (no API key given) | Untested — owner task |
| play | PCM playback to speaker | Not measured (no API key given) | Untested — owner task |

Owner task recorded in [`docs/OWNER_TASKS.md`](OWNER_TASKS.md): measure Pi latency and laptop simulate latency with a real key, then fill this table with real `YAMPER_TIMING` values.

## Pipeline changes (before → after)

1. **OpenAI TTS format:** before, OpenAI TTS returned MP3 and playback decoded it with pydub/ffmpeg/afplay (slow on a Zero 2 W). After, `_text_to_speech_openai` requests `response_format="wav"` and the WAV path decodes PCM directly with `wave`/`numpy`, skipping pydub/ffmpeg. The gTTS fallback is kept and still returns MP3 (decoded through the MP3 fallback path).
2. **Streaming reply + first-sentence TTS:** before, the full LLM reply was generated, then one TTS call ran. After, `audio.stream_chat` yields text deltas, `SentenceSplitter` emits completed sentences, and the first sentence starts TTS while the LLM is still streaming.
3. **Play as audio arrives:** before, the whole reply was synthesized before playback started. After, a TTS worker feeds an audio queue and a playback worker plays each decoded segment while the next sentence is being synthesized.
4. **Thinking eyes animation:** `Eyes` already renders on its own background thread; the streaming pipeline does not block it, so the thinking animation continues during STT/LLM/TTS/playback. Covered by a threaded test.
