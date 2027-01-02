"""Cross-turn behaviour using the V1 skills, prompts and eye renderer."""

import asyncio
import json
from functools import partial
from unittest.mock import Mock

import numpy as np
import pytest
from websockets.asyncio.client import connect
from yamper import config, persona
from yamper.clock import VirtualClock

from . import bridge, eyes
from .companion import Command, Companion, Levels
from .test_bridge import AUTH, bench

PANEL = Levels(50, False, 80)


def provider(*heard):
    ai = Mock()
    ai.transcribe.side_effect = heard
    ai.speak.return_value = bridge.dsp.Clip(np.ones(160, dtype=np.int16), 16000)
    return ai


def test_device_changes_and_conversation_across_one_connection():
    ai = provider(
        "volume up",
        "mute",
        "unmute",
        "dim your eyes",
        "my name is Ada",
        "What is Mars?",
        "How big is it?",
        "repeat",
        "go to sleep",
    )
    ai.stream.side_effect = [iter(["[curious] A planet."]), iter(["Smaller than Earth."])]

    async def run():
        async with (
            bench(partial(bridge.voice_reply, ai)) as url,
            connect(url, additional_headers=AUTH) as client,
        ):
            assert await client.recv() == "ready 1"

            async def turn(number, levels="50 0 80"):
                await client.send(f"start {number}")
                await client.send(bridge.HEADER.pack(number) + bytes(8))
                await client.send(f"stop {number} 0 {levels}")
                assert await client.recv() == f"thinking {number}"
                commands = []
                while (message := await client.recv()) != f"idle {number}":
                    if isinstance(message, str):
                        assert not message.startswith("error")
                        commands.append(message)
                    else:
                        assert message.startswith(bridge.HEADER.pack(number))
                return commands

            assert await turn(1) == ["sound 1 65 0", "face 1 1", "speaking 1"]
            assert await turn(2, "65 0 80") == ["sound 2 65 1"]
            assert (await turn(3, "0 1 80"))[0] == "sound 3 40 0"
            assert (await turn(4, "80 0 90"))[0] == "light 4 65"
            assert (await turn(5))[0] == "face 5 3"
            assert (await turn(6))[0] == "face 6 4"
            await turn(7)
            await turn(8)
            assert ai.speak.call_args.args[0] == "Smaller than Earth."
            assert (await turn(9))[-1] == "sleep 9"

    asyncio.run(run())
    assert ai.stream.call_count == 2
    messages = ai.stream.call_args.args[0]
    assert "Ada" in messages[0]["content"]
    assert messages[1:] == [
        {"role": "user", "content": "What is Mars?"},
        {"role": "assistant", "content": "A planet."},
        {"role": "user", "content": "How big is it?"},
    ]


def test_only_explicit_memory_persists_and_forgetting_clears_context(tmp_path):
    pup = Companion(tmp_path)
    pup.local("My name is Alex", 0, PANEL)
    pup.local("Remember that my dog is called Pip", 0, PANEL)
    assert pup.local("I like surfing", 0, PANEL) == (None, None)
    pup.finish("I like surfing", "Sounds fun.", chat=True)
    file = tmp_path / "v2-profile.json"
    assert json.loads(file.read_text()) == {"name": "Alex", "facts": ["my dog is called Pip"]}
    assert file.stat().st_mode & 0o077 == 0
    restored = Companion(tmp_path)
    assert not restored.history
    assert "Pip" in restored.messages("Hi")[0]["content"]
    answer, _ = restored.local("What's my name?", 0, PANEL)
    assert answer and "Alex" in answer.speech
    restored.local("Forget everything", 0, PANEL)
    restored.local("No", 0, PANEL)
    assert file.exists()
    restored.finish("What about Pip?", "A dog.", chat=True)
    restored.local("Forget everything", 0, PANEL)
    restored.local("Yes", 0, PANEL)
    assert not file.exists()
    assert not restored.history and not restored.last_reply
    assert "Pip" not in restored.messages("Hello")[0]["content"]
    assert not Companion(tmp_path).settings.owner_name


def test_interrupted_or_muted_confirmation_does_not_arm_deletion():
    for muted in (False, True):
        pup = Companion()
        pup.local("Remember that I like snow", 0, PANEL)
        ai = provider("forget everything")
        turn = bridge.Turn(0, pup, Levels(50, muted, 80))
        stream = bridge.voice_reply(ai, bytes(8), turn)
        assert isinstance(next(stream), Command)
        if not muted:
            turn.cancelled.set()
        list(stream)
        # Neither a muted nor a cancelled turn may deliver and arm the question.
        assert turn.delivered is None
        pup.local("yes", 0, PANEL)
        assert pup.memory.facts == ["I like snow"]


def test_forgotten_fact_is_not_spoken_or_repeated(tmp_path):
    pup = Companion(tmp_path)
    pup.local("Remember that I love snow", 0, PANEL)
    pup.finish("What is snow?", "Snow is ice.", chat=True)
    ai = provider("Forget the last thing", "Repeat")
    for _ in range(2):
        list(bridge.voice_reply(ai, bytes(8), bridge.Turn(0, pup, PANEL)))
        assert "snow" not in ai.speak.call_args.args[0].lower()
    assert not pup.history
    assert not Companion(tmp_path).memory.facts


@pytest.mark.parametrize(
    "phrase",
    ["Please forget the last thing", "forget\tthe last thing", "Hey, forget the last thing"],
)
def test_every_forget_wording_is_excluded_from_shared_chat(phrase):
    pup = Companion()
    pup.local("Remember that my dog is called Pip", 0, PANEL)
    pup.finish("What is Pip?", "A dog.", chat=True)
    ai = provider(phrase)
    turn = bridge.Turn(0, pup, PANEL, revision=pup.chat_revision)
    list(bridge.voice_reply(ai, bytes(8), turn))
    assert turn.heard == ""
    assert not pup.history
    assert "pip" not in ai.speak.call_args.args[0].lower()


def test_history_limits_expiry_and_isolation(monkeypatch):
    monkeypatch.setattr(config, "MAX_HISTORY", 1)
    monkeypatch.setattr(config, "CONVERSATION_TIMEOUT", 60)
    clock = VirtualClock()
    pup = Companion(clock=clock)
    pup.local("My name is Sam", 0, PANEL)
    pup.finish("old", "first", chat=True)
    pup.finish("new", "second", chat=True)
    assert len(pup.history) == 2 and pup.history[0]["content"] == "new"
    assert not Companion().settings.owner_name
    clock.advance(61)
    pup.local("What should I cook?", 0, PANEL)
    assert not pup.history and not pup.last_reply
    assert pup.settings.owner_name == "Sam"


def test_abandoned_reply_does_not_pollute_chat():
    pup = Companion()
    ai = provider("Tell me about Mars")
    ai.stream.return_value = iter(["[excited] Hello there. Next sentence."])
    turn = bridge.Turn(0, pup, PANEL)
    stream = bridge.voice_reply(ai, bytes(8), turn)
    assert next(stream) == Command("face", "2")
    assert isinstance(next(stream), bytes)
    turn.cancelled.set()
    assert list(stream) == []
    assert not pup.history and not pup.last_reply
    assert ai.speak.call_count == 1


@pytest.mark.parametrize(
    "phrase",
    [
        "What time is it?",
        "What's the date?",
        "Tell me a joke",
        "Flip a coin",
        "Roll two dice",
        "Who are you?",
        "How are you?",
        "What can you do?",
        "Restart",
        "Set an alarm for noon",
        "Open your settings",
        "Check my battery",
    ],
)
def test_local_skill_or_explicit_limitation(phrase):
    reply, change = Companion().local(phrase, 0, PANEL)
    assert reply and reply.speech and not reply.action and not change


def test_legacy_client_cannot_claim_to_change_settings():
    reply, command = Companion().local("Volume up", None, None)
    assert reply and "doesn't support" in reply.speech and not command


def test_firmware_face_layout():
    frames = eyes.ASSET.read_bytes()
    assert len(persona.EMOTIONS) == 19
    start = len(persona.EMOTIONS) * 4096
    size = eyes.STATE_FRAMES * 2048
    assert len(frames) == start + len(eyes.STATES) * size
    for pos in range(start, len(frames), size):
        assert len({frames[i : i + 2048] for i in range(pos, pos + size, 2048)}) > 1
    # Some Pillow releases differ on antialiased edges. Compare lit pixels.
    generated = eyes.render()
    for pos in range(0, len(frames), 1024):
        saved = int.from_bytes(frames[pos : pos + 1024], "big")
        expected = int.from_bytes(generated[pos : pos + 1024], "big")
        assert saved and (saved ^ expected).bit_count() < 100
