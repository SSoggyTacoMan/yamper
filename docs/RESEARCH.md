# Yamper product research (2026-12-25)

Research notes from a quick Firecrawl/web pass over AI companion robots, open-source voice
robots and voice-interface design guides. Use this for direction, not for copying another
product's art, code, copy or sounds. Yamper's hardware ceiling is a Raspberry Pi Zero 2 W
(4× Cortex-A53, 512 MB RAM, two 128×64 SSD1306 OLEDs, INMP441 mic, MAX98357A speaker,
PiSugar 3 battery): anything heavy must stay cloud/relay-side or be skipped.

## Sources / references

- LOOI robot — phone-based desktop companion: personality memory, expressive eye
  animations, reacts to company, "becomes more uniquely yours" over time.
  https://looirobot.com/
- EMO (LivingAI) — expressive desktop pet robot with emotions, animations, sounds,
  idle behaviours and little interactions. https://living.ai/emo/
- XiaoZhi AI / xiaozhi-esp32 — popular open-source AI voice-robot firmware: wake word,
  streaming ASR → LLM → TTS, MCP/tool calls, OTA/config portal, eyes/emotion display.
  https://github.com/78/xiaozhi-esp32 · https://xiaozhi.me/
- Open-source desk companions (Orbit, kiwi and similar): 30+ eye emotions, mood physics,
  memory/recognition, idle fidgeting, compact vector faces, offline wake word.
  https://github.com/dinosaurmike/Orbit · https://github.com/krishh-9085/kiwi
- Google conversation design / VUI guides: give the assistant a clear personality,
  keep turns short enough for one breath, support repair ("say that again", "stop"),
  make state visible, confirm important actions, never trap the user in a loop.
  https://design.google/library/speaking-the-same-language-vui
  https://fuselabcreative.com/voice-user-interface-design-guide-2026/
- Picovoice on-device voice agents guide: latency is dominated by network round-trips and
  full-response TTS; stream STT/TTS, use local VAD/wake word and barge-in where possible.
  https://picovoice.ai/guide/voice-agents/on-device-voice-agents/

## What the good ones have that Yamper lacks

1. **A soul/personality, not just an LLM proxy.** A named character with a consistent
   voice, moods, short spoken replies, reactions, greetings, sleep/wake states and small
   surprises. Memory of the owner (name, likes, recurring topics) that persists across
   reboots and is editable/forgettable.
2. **A real conversation loop.** Multi-turn follow-up without pressing the button again
   for every sentence, barge-in/stop by pressing the button, short-term context with a token
   cap, clear "thinking/listening/speaking/error" feedback.
3. **Alive eyes and sound.** Blinking, breathing, gaze saccades, happy/sad/angry/sleepy/
   thinking/listening/speaking/charging/low-battery/error faces with smooth transitions;
   idle animations that do not burn the OLEDs; boot/shutdown animations; earcons/chimes
   for listen/thinking/done/error/timer and button LED patterns.
4. **Local skills that work instantly/manually.** Time, date, battery, volume, brightness,
   sleep, mute, WiFi status, timer/reminder/alarm, "what can you do", stop/cancel, repeat.
   These should not need an LLM round-trip (or only as fallback).
5. **Streaming voice pipeline.** FFmpeg/audio pipeline should not wait for the whole clip
   and the whole answer: sentence-level TTS, playback while generating, cached greetings
   and common lines, prompt/TTS preconnect, strict timeouts and clear failure speech.
6. **A proper setup/control surface.** Mobile-friendly setup portal, WiFi scan, status
   dashboard, settings (voice, volume, brightness, personality, memory, idle sleep, time
   zone), logs/health, factory reset, OTA update with rollback, captive portal polish.
7. **Power/device behaviour.** Battery percentage eyes, charging animation, idle sleep
   (OLED off + wake on button), safe shutdown animation, low-power mode, boot-time
   measurement, watchdog/auto-recovery, OTA-safe systemd.
8. **Offline/degraded modes.** No WiFi, API down, mic broken, no API key: eye states,
   spoken messages, cached responses and local commands still work.
9. **Engineering quality.** Simulation mode for all of this, deterministic tests, ruff/
   typing, CI on Python 3.11 and 3.13, privacy-preserving logs/Sentry, screenshots/captures
   and a clear roadmap the owner can review.

## Constraints to keep

- Pi Zero 2 W: no local multi-GB LLM, no on-device Whisper large models, careful with
  wake-word engines (benchmark CPU/RAM first; keep push-to-talk as the always-works path).
- Privacy: no transcripts/WiFi passwords in logs/Sentry by default; explicit opt-in for
  transcript debugging; "forget me" must actually clear local memory and caches.
- Accessibility/safety: recording LED clear, long-press shutdown stays, button works
  without GPIO edge detection, audio lives on the PiSugar/battery rules already fixed.
- Hardware itself still needs the owner's Pi for real verification; do not mark those done.
