"""An isolated board, bridge and household. No public site or app credentials."""

import asyncio
import json
import re
from contextlib import asynccontextmanager
from functools import partial
from threading import Event
from unittest.mock import AsyncMock, Mock

import pytest
from tests.sealed_browser import Browser
from websockets.asyncio.client import connect
from websockets.asyncio.server import ServerConnection, serve
from yamper.apps import ToolCall

from . import bridge
from .companion import Command, Companion
from .dashboard import Dashboard, Prompt, Site
from .schedule import Slot
from .test_bridge import AUTH, TOKEN
from .test_companion import PANEL, provider
from .test_conversation import receive, record


@asynccontextmanager
async def lab(
    directory,
    reply=bridge.echo,
    reads=(),
    share_memory=False,
    household_chat=False,
    share_timers=False,
):
    connections: asyncio.Queue[ServerConnection] = asyncio.Queue()

    async def household(socket):
        await connections.put(socket)
        await socket.wait_closed()

    async with asyncio.timeout(20), serve(household, "127.0.0.1", 0) as website:
        port = website.sockets[0].getsockname()[1]
        site = Site(
            f"http://127.0.0.1:{port}", directory, reads, share_memory, household_chat, share_timers
        )
        async with bridge.server(
            "127.0.0.1", 0, TOKEN, reply, site=site, memory_dir=directory
        ) as server:
            url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/v2"
            yield url, connections


async def pair(device, connections):
    assert await device.recv() == "ready 1"
    assert await device.recv() == "dashboard"
    await device.send("panel 55 0 70 0 0 1 0")
    assert connections.empty()
    await device.send("pair")
    lobby = await connections.get()
    assert lobby.request.path == "/api/device"
    identity = lobby.request.headers["Authorization"]
    assert re.fullmatch(r"Yamper [0-9a-f]{24}\.[a-zA-Z0-9_-]{43}", identity)
    assert TOKEN not in identity
    await lobby.send('{"t":"code","code":"AB23","seconds":600}')
    assert await device.recv() == "link AB23"
    await lobby.send('{"t":"paired"}')
    assert await device.recv() == "link HOME"
    home = await connections.get()
    assert home.request.headers["Authorization"] == identity
    await home.send('{"t":"apps","on":["googlecalendar","gmail"]}')
    first = json.loads(await home.recv())
    assert first["s"]["volume"] == 55 and "l" not in first
    return home


async def watch(home):
    browser = Browser()
    await home.send('{"t":"watch","on":true}')
    assert "p" in json.loads(await home.recv())
    await home.send(json.dumps({"t": "key", "c": "tab", "k": browser.public()}))
    browser.accept(json.loads(await home.recv()))
    return browser


def test_optional_battery_reading_and_disconnect(tmp_path):
    ai = provider("Battery status")

    async def run():
        async with (
            lab(tmp_path, partial(bridge.voice_reply, ai)) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            browser = await watch(home)
            assert "battery_mv" not in browser.open(json.loads(await home.recv())["p"])
            await device.send("battery 3820")
            update = json.loads(await home.recv())
            assert "s" not in update
            sealed = browser.open(update["p"])
            assert sealed["battery_mv"] == 3820 and sealed["battery"] == 52
            await record(device, 1)
            await receive(device, 1)
            assert "3.82 volts" in ai.speak.call_args.args[0]
            await device.send("battery 0")
            assert "battery_mv" not in browser.open(json.loads(await home.recv())["p"])
            await device.send("battery 9999")
            await device.wait_closed()
            assert device.close_code == 1008

    asyncio.run(run())


def test_ringing_alert_label_is_private(tmp_path):
    async def run():
        async with (
            lab(tmp_path) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            browser = await watch(home)
            await device.send("wifi HomeNet-5G")
            for _ in range(4):
                if json.loads(await home.recv()).get("s", {}).get("wifi") == "HomeNet-5G":
                    break
            else:
                raise AssertionError("wifi name never reached the site")
            await device.send("ring Drink water!")
            await device.send("panel 55 0 70 0 0 6 0")
            for _ in range(4):
                packet = json.loads(await home.recv())
                sealed = packet.pop("p", None)
                assert "Drink" not in str(packet)
                if sealed is None:
                    continue
                if "ring" in browser.open(sealed):
                    break
            else:
                raise AssertionError("ring never reached the dashboard")
            assert browser.open(sealed)["ring"] == "Drink water"
            await device.send("ring OVER HERE!")
            cleared = {}
            for _ in range(4):
                packet = json.loads(await home.recv())
                if "p" in packet:
                    cleared = browser.open(packet["p"])
                if packet.get("l", {}).get("doing") == "find":
                    break
            else:
                raise AssertionError("find never surfaced on the dashboard")
            assert cleared.get("ring") == "OVER HERE"
            await device.send("panel 55 0 70 0 0 1 0")
            doing = "find"
            for _ in range(4):
                packet = json.loads(await home.recv())
                doing = packet.get("l", {}).get("doing", doing)
                if "p" in packet:
                    cleared = browser.open(packet["p"])
                if not doing and "ring" not in cleared:
                    break
            assert not doing and "ring" not in cleared

    asyncio.run(run())


def test_dial_menu_mirrors_to_the_eyes_and_restores(tmp_path):
    async def run():
        async with (
            lab(tmp_path) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await watch(home)
            await device.send("panel 55 0 70 0 0 1 0")
            for _ in range(4):
                if json.loads(await home.recv()).get("l", {}).get("eyes", [""])[0] == "idle":
                    break
            await device.send("menu 3 0 Eyes 80%")
            for _ in range(4):
                eyes = json.loads(await home.recv()).get("l", {}).get("eyes")
                if eyes and eyes[0] == "menu":
                    break
            assert eyes[2] == {"left": "Eyes", "right": "80%", "at": 3, "count": 7}
            await device.send("menu 3 1 Eyes 90%")
            for _ in range(4):
                eyes = json.loads(await home.recv()).get("l", {}).get("eyes")
                if eyes and eyes[2].get("edit"):
                    break
            assert eyes[2]["right"] == "90%" and eyes[2]["edit"]
            # The timer screens carry their own labels and no dots or edit bar.
            await device.send("menu 0 2 STOP? 03:45")
            for _ in range(4):
                eyes = json.loads(await home.recv()).get("l", {}).get("eyes")
                if eyes and eyes[2].get("left") == "STOP?":
                    break
            assert eyes[2] == {"left": "STOP?", "right": "03:45"}
            await device.send("menu")
            for _ in range(4):
                eyes = json.loads(await home.recv()).get("l", {}).get("eyes")
                if eyes and eyes[0] == "idle":
                    break
            assert eyes[0] == "idle" and eyes[2] == {}

    asyncio.run(run())


def test_dial_volume_turn_shows_the_level_briefly(tmp_path):
    async def run():
        async with (
            lab(tmp_path) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await watch(home)
            await device.send("panel 55 0 70 0 0 1 0")
            for _ in range(4):
                if json.loads(await home.recv()).get("l", {}).get("eyes", [""])[0] == "idle":
                    break
            await device.send("panel 70 0 70 0 0 1 0")
            for _ in range(4):
                eyes = json.loads(await home.recv()).get("l", {}).get("eyes")
                if eyes and eyes[0] == "level":
                    break
            assert eyes[2] == {"percent": 70}
            await device.send("panel 70 1 70 0 0 1 0")
            for _ in range(4):
                eyes = json.loads(await home.recv()).get("l", {}).get("eyes")
                if eyes and eyes[0] == "muted":
                    break
            assert eyes[2] == {"percent": 70}
            for _ in range(12):
                eyes = json.loads(await home.recv()).get("l", {}).get("eyes")
                if eyes and eyes[0] == "idle":
                    break
            else:
                raise AssertionError("the level never faded back to idle")

    asyncio.run(run())


def test_a_running_timer_counts_down_on_the_eyes(tmp_path):
    async def run():
        async with (
            lab(tmp_path, share_timers=True) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await watch(home)
            await device.send("panel 55 0 70 0 0 1 0")
            for _ in range(4):
                if json.loads(await home.recv()).get("l", {}).get("eyes", [""])[0] == "idle":
                    break
            await device.send("agenda 8 300 t300:746561")
            for _ in range(6):
                eyes = json.loads(await home.recv()).get("l", {}).get("eyes")
                if eyes and eyes[0] == "timer":
                    break
            assert 295 < eyes[2]["seconds"] <= 300
            await device.send("agenda 9 0 -")
            for _ in range(6):
                eyes = json.loads(await home.recv()).get("l", {}).get("eyes")
                if eyes and eyes[0] == "idle":
                    break
            assert eyes[0] == "idle"

    asyncio.run(run())


def test_timer_eyes_return_after_a_menu_during_a_volume_overlay(tmp_path):
    async def run():
        dashboard = Dashboard(Site("https://example.org", tmp_path), Mock(), Companion())
        now = [1000.0]
        dashboard.loop = Mock()
        dashboard.loop.time.side_effect = lambda: now[0]
        dashboard.panel("panel 55 0 70 0 0 1 0")
        dashboard.alerts = {1: (Slot("timer", 300), dashboard.pup.clock.time() + 300)}
        dashboard.timer_eyes()
        assert dashboard.live["eyes"][0] == "timer"

        dashboard.panel("panel 60 0 70 0 0 1 0")
        assert dashboard.live["eyes"][0] == "level"
        dashboard.menu((0, 0, "Timer", "Set"))
        dashboard.menu(None)
        assert dashboard.live["eyes"][0] == "idle"

        now[0] = 1002
        dashboard.timer_eyes()
        assert dashboard.level_until == 0
        assert dashboard.live["eyes"][0] == "timer"

    asyncio.run(run())


def test_activity_label_reaches_watchers_and_clears(tmp_path):
    # The worker pauses until the watcher actually saw the activity label, so a
    # slow publish tick cannot clear it before the assertion.
    seen = Event()

    def searching(recording, context):
        yield Command("work", "Searching the web")
        seen.wait(10)
        yield bytes(960)

    async def run():
        async with (
            lab(tmp_path, searching) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await watch(home)
            await record(device, 1)
            doings = []
            for _ in range(8):
                packet = json.loads(await home.recv())
                if "l" in packet:
                    doings.append(packet["l"].get("doing", ""))
                if "Searching the web" in doings:
                    break
            assert "Searching the web" in doings
            seen.set()
            while (await device.recv()) != "idle 1":
                pass
            for _ in range(8):
                packet = json.loads(await home.recv())
                if packet.get("l", {}).get("doing") == "":
                    break
            else:
                pytest.fail("the activity label did not clear")

    asyncio.run(run())


@pytest.mark.parametrize("sharing", [False, True])
def test_household_memory_round_trip_and_public_state(tmp_path, sharing):
    pup = Companion(tmp_path)
    pup.local("My name is Ada", 0, PANEL)
    pup.local("Remember that I like rain", 0, PANEL)

    async def run():
        async with (
            lab(tmp_path, share_memory=sharing) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            browser = await watch(home)

            async def private():
                while True:
                    packet = json.loads(await home.recv())
                    sealed = packet.pop("p", None)
                    assert not re.search(
                        "Ada|rain|snow|concise|owner_name|wishes|facts", str(packet)
                    )
                    if sealed is None:
                        continue
                    return browser.open(sealed)

            async def edit(action, data=None, ok=True):
                request = {"t": "do", "do": action, "n": 15}
                if data is not None:
                    request["x"] = browser.close(data)
                await home.send(json.dumps(request))
                ack = json.loads(await home.recv())["a"][0]
                assert ack["n"] == 15 and ("no" not in ack) == ok

            initial = await private()
            if not sharing:
                assert initial.pop("together")[0] > 0
                assert initial == {"share_memory": False, "reports": []}
                await edit("learn", {"text": "I like snow"}, ok=False)
                await edit("forget", {"id": "name"}, ok=False)
                await home.send('{"t":"set","s":{"learn_from_chat":[16,true]}}')
                assert json.loads(await home.recv())["a"][0]["no"]
                return
            assert initial["memory"] == {"name": "Ada", "facts": ["I like rain"]}
            await edit("personal", {"wishes": "Be concise", "volume": 55}, ok=False)
            await edit("personal", {"wishes": "Be concise"})
            assert (await private())["wishes"] == "Be concise"
            await edit("learn", {"text": "I like snow"})
            current = await private()
            assert current["facts"][1][1] == "You like snow"
            await edit("forget", {"id": current["facts"][1][0]})
            assert (await private())["memory"]["facts"] == ["I like rain"]
            await edit("undo")
            assert (await private())["memory"] == current["memory"]
            await edit("undo", ok=False)
            await edit("forget", {"id": "name"})
            assert not (await private())["owner_name"]
            await home.send('{"t":"watch","on":false}')
            await home.send('{"t":"watch","on":true}')
            assert "p" in json.loads(await home.recv())
            await edit("undo", ok=False)
            await edit("personal", {"owner_name": "Old key"}, ok=False)

    asyncio.run(run())
    restored = Companion(tmp_path)
    assert restored.settings.owner_name == ("" if sharing else "Ada")
    assert restored.settings.wishes == ("Be concise" if sharing else "")
    assert ("I like snow" in restored.memory.facts) == sharing


def test_profile_rollback_and_undo_cannot_restore_newer_voice_edits(tmp_path, monkeypatch):
    pup = Companion(tmp_path)
    pup.local("My name is Ada", 0, PANEL)
    old = pup.edit_profile("forget", {"id": "name"})
    assert old and pup.profile
    revision = pup.revision
    pup.local("My name is Bea", 0, PANEL)
    with pytest.raises(ValueError):
        pup.undo_forget(revision, old)
    monkeypatch.setattr(pup.profile, "save", lambda data: False)
    with pytest.raises(OSError):
        pup.edit_profile("personal", {"owner_name": "Cal", "wishes": "Be concise"})
    reply, _ = pup.local("Remember that I like rain", 0, PANEL)
    assert reply and "couldn't save" in reply.speech
    assert pup.profile_data() == Companion(tmp_path).profile_data() == {"name": "Bea", "facts": []}


def test_settings_reach_voice_and_prompt_and_survive_reconnect(tmp_path, monkeypatch):
    ai = provider("I like snow")
    ai.stream.return_value = iter(["Lovely."])

    async def run():
        site = Site("https://example.org", tmp_path, share_memory=True)
        dash = Dashboard(site, Mock(), Companion(tmp_path))
        monkeypatch.setattr(dash, "answer", AsyncMock(side_effect=async_answer))
        for key, value in (
            ("robot_name", "Sparky"),
            ("speech_rate", 1.3),
            ("tts_voice", "laura"),
            ("timezone", "Europe/Amsterdam"),
            ("learn_from_chat", True),
        ):
            await dash.configure(key, 1, value)
        await dash.configure("timezone", 2, "Not/AZone")
        await dash.configure("owner_name", 2, "Private")
        restored = Companion(tmp_path)
        again = Dashboard(site, Mock(), restored)
        assert again.state["timezone"] == "Europe/Amsterdam"
        assert not restored.settings.owner_name
        list(bridge.voice_reply(ai, bytes(8), bridge.Turn(0, restored, PANEL)))
        assert ai.speak.call_args.args[1:3] == ("laura", 1.3)
        assert "Sparky" in ai.stream.call_args.args[0][0]["content"]
        assert Companion(tmp_path).memory.facts == ["I like snow"]
        private = Dashboard(Site(site.origin, tmp_path), Mock(), Companion(tmp_path))
        assert not private.pup.settings.learn_from_chat
        assert "snow" not in str(private.state) + str(private.preferences.load())

    async def async_answer(number, problem=""):
        assert bool(problem) == (number == 2)

    asyncio.run(run())


def test_fresh_during_transcription_does_not_relearn_forgotten_name(tmp_path):
    started, release = Event(), Event()

    def slow(wav):
        started.set()
        assert release.wait(4)
        return "My name is Ada"

    ai = provider()
    ai.transcribe.side_effect = slow

    async def run():
        async with (
            lab(tmp_path, partial(bridge.voice_reply, ai)) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await watch(home)
            await home.recv()
            await record(device, 1)
            try:
                assert await asyncio.to_thread(started.wait, 2)
                await home.send('{"t":"do","do":"fresh","n":1}')
                async with asyncio.timeout(1):
                    assert await device.recv() == "idle 1"
                    assert json.loads(await home.recv())["a"] == [{"n": 1}]
            finally:
                release.set()

    asyncio.run(run())
    ai.speak.assert_not_called()
    assert not Companion(tmp_path).settings.owner_name


def test_together_count_survives_a_bridge_restart(tmp_path):
    site = Site("https://example.org", tmp_path, share_memory=True)
    site.store().save(
        {
            "id": "a" * 24,
            "secret": "b" * 43,
            "paired": True,
            "met": 100,
            "talks": 7,
            "origin": "https://example.org",
        }
    )

    async def check():
        pup = Companion(tmp_path)
        dashboard = Dashboard(site, Mock(), pup)
        assert pup.talks == 7 and dashboard.private()["together"] == [100, 7]

    asyncio.run(check())


def test_typed_chat_uses_shared_context_without_mic_or_follow_up(tmp_path):
    ai = provider("How big is it?")
    ai.stream.side_effect = [iter(["[happy] A planet."]), iter(["Smaller than Earth."])]

    async def run():
        async with (
            lab(
                tmp_path, partial(bridge.voice_reply, ai), share_memory=True, household_chat=True
            ) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await device.send("panel 55 0 70 0 0 1 0 1 60 300 v2")
            assert json.loads(await home.recv())["s"]["follow_up_seconds"] == 8
            browser = await watch(home)

            async def chat():
                while True:
                    frame = json.loads(await home.recv())
                    sealed = frame.pop("p", None)
                    # Only the plaintext fields are checked; the ciphertext is random
                    # base64 and can coincidentally contain these words.
                    assert not re.search("Mars|planet|Earth|big", json.dumps(frame))
                    if sealed is None:
                        continue
                    return browser.open(sealed)

            async def typed(n, text, action="ask", aloud=False):
                x = browser.close({"text": text, "aloud": aloud})
                await home.send(json.dumps({"t": "do", "do": action, "n": n, "x": x}))
                assert await device.recv() == f"prompt {n}"
                await device.send(f"typed {n} {n} 0 55 0 70 -")
                assert json.loads(await home.recv())["a"] == [{"n": n}]
                assert await device.recv() == f"thinking {n}"
                return await receive(device, n)

            assert (await chat())["lines"] == []
            assert not await typed(1, "What is Mars?")
            first = await chat()
            assert first["c1"] == ["you", "What is Mars?"]
            assert first["together"][0] > 0 and first["together"][1] == 1
            assert first["c2"] == ["yamper", "A planet."]
            ai.transcribe.assert_not_called()
            ai.speak.assert_not_called()
            await record(device, 2)
            await receive(device, 2)
            after = await chat()
            assert after["c4"][1] == "Smaller than Earth."
            assert after["together"][1] == 2
            await asyncio.sleep(0)
            assert json.loads((tmp_path / "v2-household.json").read_text())["talks"] == 2
            assert ai.stream.call_args.args[0][2]["content"] == "A planet."
            assert await typed(3, "Repeat", aloud=True) == ["face 3 1", "speaking 3"]
            assert (await chat())["c6"][1] == "Smaller than Earth."
            assert await typed(4, "Forget everything", "say") == ["speaking 4"]
            assert ai.speak.call_args.args[0] == "Forget everything"
            assert ai.transcribe.call_count == 1
            await home.send('{"t":"do","do":"fresh","n":5}')
            while True:
                frame = json.loads(await home.recv())
                if "a" in frame:
                    assert frame["a"] == [{"n": 5}]
                    break
            cleared = await chat()
            assert cleared["lines"] == [] and "c1" not in cleared
            await home.send('{"t":"do","do":"ask","n":6,"x":"bad"}')
            while True:
                frame = json.loads(await home.recv())
                if "a" in frame:
                    assert frame["a"][0]["no"]
                    break

    asyncio.run(run())


def test_chat_tokens_are_optional_metadata(tmp_path):
    async def run():
        site = Site("https://example.org", tmp_path, share_memory=True, household_chat=True)
        dashboard = Dashboard(site, Mock(), Companion())
        dashboard.interactive = True
        dashboard.line("you", "Untagged")
        dashboard.line("you", "Tagged", "request-123")
        private = dashboard.private()
        assert private["c1"] == ["you", "Untagged"]
        assert private["c2"] == ["you", "Tagged", "request-123"]

    asyncio.run(run())


def test_speech_caption_uses_the_current_sentence_and_clears(tmp_path):
    async def run():
        site = Site("https://example.org", tmp_path, share_memory=True, household_chat=True)
        pup = Companion()
        pup.last_reply = "Previous reply"
        dashboard = Dashboard(site, Mock(), pup)
        dashboard.interactive = True
        dashboard.live = {"eyes": ["speaking", "happy", {}]}
        turn = bridge.Turn(
            0,
            pup,
            PANEL,
            dashboard=dashboard,
            prompt=Prompt(1, "Current prompt", True, True),
        )
        captions = []

        class Socket:
            async def send(self, message):
                if isinstance(message, bytes):
                    captions.append((dashboard.saying, dashboard.private().get("say")))

        await bridge.play(
            Mock(send=Socket().send), 1, partial(bridge.voice_reply, provider()), bytes(8), turn
        )
        assert captions == [("Current prompt", "Current prompt")]
        assert dashboard.saying == "" and dashboard.saying_owner is None
        assert "say" not in dashboard.private()
        assert pup.last_reply == "Previous reply"

    asyncio.run(run())


def test_caption_waits_for_its_clip_not_prefetch(tmp_path):
    async def run():
        dashboard = Dashboard(Site("https://example.org", tmp_path), Mock(), Companion())
        turn = bridge.Turn(0, dashboard=dashboard)
        first, second = bytes(bridge.FRAME_BYTES * 2), bytes(bridge.FRAME_BYTES)

        def reply(audio, context):
            context.caption(first, "First")
            yield first
            context.caption(second, "Second")
            yield second

        captions = []

        class Socket:
            async def send(self, message):
                if isinstance(message, bytes):
                    captions.append(dashboard.saying)

        await bridge.play(Mock(send=Socket().send), 1, reply, b"", turn)
        assert captions == ["First", "First", "Second"]

    asyncio.run(run())


def test_cancelled_synthesis_cannot_replace_a_new_caption(tmp_path):
    async def run():
        pup = Companion()
        dashboard = Dashboard(Site("https://example.org", tmp_path), Mock(), pup)
        turn = bridge.Turn(
            0,
            pup,
            PANEL,
            dashboard=dashboard,
            prompt=Prompt(1, "Old caption", True, True),
            revision=pup.chat_revision,
        )
        ai = provider()
        clip = ai.speak.return_value
        started, release = Event(), Event()

        def slow(*args):
            started.set()
            assert release.wait(4)
            return clip

        ai.speak.side_effect = slow
        task = asyncio.create_task(
            bridge.play(Mock(send=AsyncMock()), 1, partial(bridge.voice_reply, ai), bytes(8), turn)
        )
        ready = await asyncio.to_thread(started.wait, 1)
        turn.cancelled.set()
        dashboard.saying = "New caption"
        dashboard.saying_owner = "new turn"
        release.set()
        await task
        assert ready
        assert dashboard.saying == "New caption"
        assert dashboard.saying_owner == "new turn"

    asyncio.run(run())


def test_typed_turn_cancels_the_previous_playback_and_delivery(tmp_path):
    commits = []

    def reply(audio, context):
        number = context.prompt.number
        context.answer = f"answer {number}"
        context.delivered = lambda: commits.append(number)
        yield bytes(bridge.FRAME_BYTES * (200 if number == 1 else 1))

    async def run():
        async with (
            lab(tmp_path, reply, share_memory=True, household_chat=True) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await device.send("panel 55 0 70 0 0 1 0 1 60 300 v2")
            assert json.loads(await home.recv())["s"]["follow_up_seconds"] == 8
            browser = await watch(home)

            async def ask(number):
                x = browser.close({"text": f"question {number}", "aloud": False})
                await home.send(json.dumps({"t": "do", "do": "ask", "n": number, "x": x}))
                assert await device.recv() == f"prompt {number}"
                await device.send(f"typed {number} {number} 0 55 0 70 -")
                while True:
                    frame = json.loads(await home.recv())
                    if "a" in frame:
                        assert frame["a"] == [{"n": number}]
                        break
                while (message := await device.recv()) != f"thinking {number}":
                    if number == 1:
                        raise AssertionError(f"unexpected first-turn message: {message!r}")

            await ask(1)
            assert await device.recv() == "speaking 1"
            first = await device.recv()
            assert isinstance(first, bytes) and bridge.HEADER.unpack_from(first)[0] == 1

            await ask(2)
            messages = []
            while (message := await device.recv()) != "idle 2":
                messages.append(message)
            assert "speaking 2" in messages
            assert any(
                isinstance(message, bytes) and bridge.HEADER.unpack_from(message)[0] == 2
                for message in messages
            )
            assert all(
                not isinstance(message, bytes) or bridge.HEADER.unpack_from(message)[0] == 2
                for message in messages
            )
            assert not any(
                isinstance(message, str) and message.endswith(" 1") for message in messages
            )
            await asyncio.sleep(0.05)
            assert commits == [2]

    asyncio.run(run())


def test_hello_speaks_a_greeting_and_needs_sound_and_chat(tmp_path):
    ai = provider()

    async def run():
        async with (
            lab(
                tmp_path, partial(bridge.voice_reply, ai), share_memory=True, household_chat=True
            ) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await device.send("panel 55 0 70 0 0 1 0 1 60 300 v2")
            browser = await watch(home)
            browser.open(json.loads(await home.recv())["p"])

            await home.send('{"t":"do","do":"hello","n":1}')
            assert await device.recv() == "prompt 1"
            await device.send("typed 1 1 0 55 0 70 -")
            assert json.loads(await home.recv())["a"] == [{"n": 1}]
            assert await device.recv() == "thinking 1"
            assert await receive(device, 1) == ["speaking 1"]
            assert ai.speak.call_args.args[0] == "Hello!"

            await device.send("panel 55 1 70 0 0 1 0 1 60 300 v2")
            # The panel and the request travel on different connections; wait
            # until the watcher sees the muted state before asking.
            for _ in range(4):
                if json.loads(await home.recv()).get("s", {}).get("muted"):
                    break
            await home.send('{"t":"do","do":"hello","n":2}')
            assert "speaker" in json.loads(await home.recv())["a"][0]["no"]

    asyncio.run(run())


def test_hello_is_unavailable_without_household_chat(tmp_path):
    async def run():
        async with (
            lab(tmp_path) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await device.send("panel 55 0 70 0 0 1 0 1 60 300 v2")
            await watch(home)
            await home.recv()
            await home.send('{"t":"do","do":"hello","n":1}')
            assert "unavailable" in json.loads(await home.recv())["a"][0]["no"].lower()

    asyncio.run(run())


def test_chat_needs_permission_and_a_current_board_request(tmp_path):
    with pytest.raises(ValueError, match="share-memory"):
        Site("https://example.org", tmp_path, household_chat=True)

    async def run():
        async with (
            lab(tmp_path, share_memory=True) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            browser = await watch(home)
            assert "lines" not in browser.open(json.loads(await home.recv())["p"])
            x = browser.close({"text": "Tell me a joke"})
            await home.send(json.dumps({"t": "do", "do": "ask", "n": 12, "x": x}))
            assert json.loads(await home.recv())["a"][0]["no"]
            await device.send("typed 1 12 0 55 0 70 -")
            assert await device.recv() == "idle 1"

    asyncio.run(run())


@pytest.mark.parametrize("share", [False, True])
def test_alert_snapshots_are_private_and_edits_require_current_ids(tmp_path, share):
    async def run():
        async with (
            lab(tmp_path, share_timers=share) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await device.send("agenda 8 10 t10:746561,a50")
            await device.send("panel 55 0 70 0 0 1 0 1 60 300 v2")
            state = json.loads(await home.recv())["s"]
            assert "timers" not in state and "labels" not in state
            browser = await watch(home)

            async def snapshot():
                while True:
                    packet = json.loads(await home.recv())
                    sealed = packet.pop("p", None)
                    assert not re.search("tea|746561|labels|timers", json.dumps(packet))
                    if sealed is None:
                        continue
                    return browser.open(sealed)

            async def set_timer(data):
                await home.send(
                    json.dumps(
                        {
                            "t": "do",
                            "do": "timer",
                            "n": 9,
                            "x": browser.close(data),
                        }
                    )
                )

            first = await snapshot()
            if not share:
                assert "timers" not in first
                await set_timer({"seconds": 20})
                assert json.loads(await home.recv())["a"][0]["no"]
                return
            timer, alarm = first["timers"]
            assert first["labels"] == {str(timer[0]): "tea"}
            assert timer[3] and not alarm[3] and alarm[2] - timer[2] == 40
            for invalid in (
                {"seconds": 0},
                {"seconds": 86401},
                {"seconds": True},
                {"seconds": 30, "label": "a" * 31},
                {"at": 1},
            ):
                await set_timer(invalid)
                assert json.loads(await home.recv())["a"][0]["no"]
            await set_timer({"seconds": 120, "label": "tea"})
            assert await device.recv() == "agenda 9 8 t120:746561"
            await device.send("applied 9")
            assert json.loads(await home.recv())["a"] == [{"n": 9}]
            await device.send("agenda 9 9 t9:746561,a49,t120:746561")
            second = await snapshot()

            async def remove(key):
                await home.send(json.dumps({"t": "do", "do": "untimer", "timer": key, "n": 10}))

            await remove(timer[0])
            assert json.loads(await home.recv())["a"][0]["no"]
            await remove(second["timers"][2][0])
            assert await device.recv() == "agenda 10 9 -2"
            await device.send("refused 10")
            assert json.loads(await home.recv())["a"][0]["no"]

    asyncio.run(run())


def test_extended_panel_actions_wait_for_board_and_never_publish_labels(tmp_path):
    async def run():
        async with (
            lab(tmp_path) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await watch(home)
            await home.recv()
            await device.send("panel 55 0 70 0 0 6 0 1 60 300")
            panel = json.loads(await home.recv())
            assert panel["l"]["eyes"][0] == "alarm" and panel["l"]["eyes"][2] == {}
            assert panel["s"]["follow_up_seconds"] == 8
            await home.send('{"t":"do","n":3,"do":"sleep"}')
            assert await device.recv() == "adjust 3 asleep 1"
            await device.send("refused 3")
            assert json.loads(await home.recv())["a"][0]["no"]
            await home.send('{"t":"do","n":4,"do":"hush"}')
            assert await device.recv() == "adjust 4 hush 1"
            await device.send("applied 4")
            assert json.loads(await home.recv())["a"] == [{"n": 4}]
            await home.send('{"t":"set","s":{"idle_sleep_seconds":[5,1800]}}')
            assert await device.recv() == "adjust 5 idle_sleep_seconds 1800"
            await device.send("applied 5")
            assert json.loads(await home.recv())["a"] == [{"n": 5}]
            assert json.loads(await home.recv())["s"]["idle_sleep_seconds"] == 1800
            await home.send('{"t":"do","n":6,"do":"find"}')
            assert await device.recv() == "adjust 6 find 1"
            await device.send("applied 6")
            assert json.loads(await home.recv())["a"] == [{"n": 6}]
            await home.send('{"t":"do","n":7,"do":"pet"}')
            assert await device.recv() == "adjust 7 pet 1"
            await device.send("refused 7")
            assert json.loads(await home.recv())["a"][0]["no"]
            await home.send('{"t":"do","n":9,"do":"cheer"}')
            assert await device.recv() == "adjust 9 cheer 1"
            await device.send("applied 9")
            assert json.loads(await home.recv())["a"] == [{"n": 9}]
            await home.send('{"t":"do","n":8,"do":"restart"}')
            assert await device.recv() == "adjust 8 restart 1"
            await device.send("applied 8")
            assert json.loads(await home.recv())["a"] == [{"n": 8}]

    asyncio.run(run())


def test_household_live_updates_reconnect_and_physical_wipe(tmp_path):
    async def run():
        profile = Companion(tmp_path)
        profile.local("My name is Unpublished", 0, PANEL)
        async with lab(tmp_path) as (url, connections):
            async with connect(url, additional_headers=AUTH) as device:
                home = await pair(device, connections)
                identity = home.request.headers["Authorization"]
                await home.send('{"t":"watch","on":true}')
                await device.send("panel 65 0 60 1 0 2 0")
                while True:
                    update = json.loads(await home.recv())
                    update.pop("p", None)  # Random ciphertext is not a plaintext leak check.
                    plaintext = json.dumps(update)
                    assert "Unpublished" not in plaintext and TOKEN not in plaintext
                    if update.get("l", {}).get("light"):
                        break
                assert update["s"]["talk_mode"] == "hold"
                assert update["l"]["eyes"][0] == "listening"
                await home.send('{"t":"set","s":{"volume":[5,90]}}')
                assert await device.recv() == "adjust 5 volume 90"
                await device.send("applied 5")
                assert json.loads(await home.recv())["a"] == [{"n": 5}]
                assert json.loads(await home.recv())["s"]["volume"] == 90
                await home.send('{"t":"set","s":{"follow_up_seconds":[6,20]}}')
                assert json.loads(await home.recv())["a"][0]["no"]
            await home.wait_closed()
            async with connect(url, additional_headers=AUTH) as device:
                assert await device.recv() == "ready 1"
                assert await device.recv() == "dashboard"
                await device.send("panel 45 0 80 1 0 1 0")
                home = await connections.get()
                assert home.request.headers["Authorization"] == identity
                await home.send('{"t":"apps","on":[]}')
                assert json.loads(await home.recv())["s"]["volume"] == 45
                await home.send('{"t":"do","do":"wipe","n":12}')
                assert await device.recv() == "wipe"
                assert (tmp_path / "v2-profile.json").exists()
                await device.send("wiped")
                assert json.loads(await home.recv())["a"] == [{"n": 12}]
                assert not (tmp_path / "v2-profile.json").exists()
                await home.send('{"t":"gone"}')
                assert await device.recv() == "wiped"
                assert not (tmp_path / "v2-household.json").exists()

    asyncio.run(run())


def test_wipe_retries_before_and_after_bridge_confirmation(tmp_path):
    async def run():
        Companion(tmp_path).local("My name is Unpublished", 0, PANEL)
        async with lab(tmp_path) as (url, connections):
            async with connect(url, additional_headers=AUTH) as device:
                home = await pair(device, connections)
                site = Site(f"http://127.0.0.1:{home.local_address[1]}", tmp_path)
                await device.send("wipe-v2")
                await device.send("panel 60 0 70 0 0 1 0")
                assert json.loads(await home.recv())["s"]["volume"] == 60
                await home.send('{"t":"do","do":"wipe","n":2}')
                request = await device.recv()
                assert isinstance(request, str)
                assert re.fullmatch(r"wipe [0-9a-f]{32}", request)
                ticket = request.split()[1]
                assert site.identity()["ticket"] == ticket
                # Drop the connection before the dial confirmation reaches the bridge.
            await home.wait_closed()
            assert not site.identity().get("wiped")
            assert (tmp_path / "v2-profile.json").exists()

            async with connect(url, additional_headers=AUTH) as device:
                assert await device.recv() == "ready 1"
                assert await device.recv() == "dashboard"
                await device.send("wipe-confirm " + ticket)
                assert await device.recv() == "wipe-saved " + ticket
                assert not (tmp_path / "v2-profile.json").exists()
                assert site.identity()["wiped"]

            # Simulate a lost receipt and a reboot while the website is still down.
            async with connect(url, additional_headers=AUTH) as device:
                assert await device.recv() == "ready 1"
                assert await device.recv() == "dashboard"
                await device.send("wipe-confirm " + ticket)
                assert await device.recv() == "wipe-saved " + ticket
                assert connections.empty()

            restarted = Site(site.origin, tmp_path)
            task = asyncio.create_task(restarted.finish_removals(tmp_path))
            try:
                retry = await connections.get()
                await retry.send('{"t":"do","do":"wipe","n":2}')
                assert json.loads(await retry.recv())["a"] == [{"n": 2}]
                quarantined = tmp_path / "v2-household.corrupt"
                quarantined.write_text("private")
                await retry.send('{"t":"gone"}')
                await retry.wait_closed()
                assert restarted.store().load() == {"origin": site.origin, "receipt": ticket}
                assert not quarantined.exists()
                board = Mock(send=AsyncMock())
                dashboard = Dashboard(restarted, board, Companion(tmp_path))
                await dashboard.wiped(ticket)
                board.send.assert_awaited_once_with("wipe-saved " + ticket)
                assert not restarted.identity()
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())


def test_finish_removals_logs_and_retries_configuration_errors(tmp_path, monkeypatch, capsys):
    async def run():
        site = Site("https://example.org", tmp_path)
        site.removal.set()
        identities = Mock(
            side_effect=[
                ValueError("original memory directory"),
                ValueError("original memory directory"),
                {"wiped": False},
            ]
        )
        monkeypatch.setattr(Site, "identity", identities)
        real_sleep = asyncio.sleep
        sleeps = []

        async def sleep(seconds):
            sleeps.append(seconds)
            await real_sleep(0)

        monkeypatch.setattr(asyncio, "sleep", sleep)
        task = asyncio.create_task(site.finish_removals(tmp_path))
        for _ in range(4):
            await real_sleep(0)
        assert not task.done()
        assert identities.call_count == 3
        assert sleeps == [5, 5]
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
    assert capsys.readouterr().out.count("V2 removal cleanup will retry") == 1


def test_wipe_requires_matching_ticket_and_durable_cleanup(tmp_path, monkeypatch):
    async def run():
        site = Site("https://example.org", tmp_path)
        pup = Companion(tmp_path)
        pup.local("My name is Unpublished", 0, PANEL)
        board = Mock(send=AsyncMock())
        dashboard = Dashboard(site, board, pup)
        dashboard.identity = {
            "id": "a" * 24,
            "secret": "b" * 43,
            "paired": True,
            "origin": site.origin,
        }
        dashboard.ticketed = True
        await dashboard.receive({"t": "do", "n": 3, "do": "wipe"})
        ticket = site.identity()["ticket"]
        with pytest.raises(ValueError, match="original memory directory"):
            bridge.server("127.0.0.1", 0, TOKEN, bridge.echo, site=site)
        with pytest.raises(ValueError, match="No confirmed removal"):
            site.finish_cleanup(site.identity(), tmp_path)
        board.send.reset_mock()
        for wrong in (None, ("0" if ticket[0] != "0" else "1") + ticket[1:]):
            with pytest.raises(ValueError):
                await dashboard.wiped(wrong)
        with monkeypatch.context() as patch:
            patch.setattr(dashboard.store, "save", lambda data: False)
            with pytest.raises(OSError):
                await dashboard.wiped(ticket)
        assert not site.identity().get("wiped")
        assert (tmp_path / "v2-profile.json").exists()
        monkeypatch.setattr(pup.profile, "delete", Mock(side_effect=OSError))
        with pytest.raises(OSError):
            await dashboard.wiped(ticket)
        board.send.assert_not_awaited()
        restarted = Site(site.origin, tmp_path)
        assert restarted.removal.is_set()
        with pytest.raises(ValueError, match="original memory directory"):
            restarted.finish_cleanup(restarted.identity(), tmp_path / "different")
        assert (tmp_path / "v2-profile.json").exists()
        corrupt = tmp_path / "v2-profile.corrupt"
        corrupt.write_text("private")
        restarted.finish_cleanup(restarted.identity(), tmp_path)
        assert not (tmp_path / "v2-profile.json").exists()
        assert not corrupt.exists()
        assert restarted.identity()["cleaned"] is True
        assert restarted.identity()["cleanup"] == str(tmp_path.resolve())

        board.send.reset_mock()
        retry = Dashboard(restarted, board, Companion(tmp_path))
        profile = tmp_path / "v2-profile.json"
        profile.write_text('{"name":"Replacement"}')
        await retry.wiped(ticket)
        assert profile.exists()  # A completed retry never deletes a replacement profile.
        board.send.assert_awaited_once_with("wipe-saved " + ticket)

        other = tmp_path / "different"
        other.mkdir()
        sentinel = other / "v2-profile.json"
        sentinel.write_text('{"name":"Other"}')
        retry.memory_dir = other
        with pytest.raises(ValueError, match="original memory directory"):
            await retry.wiped(ticket)
        assert sentinel.exists()

    asyncio.run(run())


def test_confirmed_wipe_recovers_without_reconnecting_the_erased_board(tmp_path):
    async def run():
        async with lab(tmp_path) as (url, connections):
            async with connect(url, additional_headers=AUTH) as device:
                home = await pair(device, connections)
                origin = f"http://127.0.0.1:{home.local_address[1]}"
                await home.send('{"t":"set","s":{"robot_name":[1,"Pup"]}}')
                assert json.loads(await home.recv())["a"] == [{"n": 1}]
                await home.recv()
                await home.send('{"t":"do","do":"wipe","n":2}')
                assert await device.recv() == "wipe"
                assert not Site(origin, tmp_path).removal.is_set()
                await device.send("wiped")
                assert json.loads(await home.recv())["a"] == [{"n": 2}]
                # Disconnect before the household acknowledges the removal.
            await home.wait_closed()
            restarted = Site(origin, tmp_path)
            assert restarted.removal.is_set()
            assert not (tmp_path / "v2-preferences.json").exists()
            task = asyncio.create_task(restarted.finish_removals())
            try:
                retry = await connections.get()
                assert (
                    retry.request.headers["Authorization"] == home.request.headers["Authorization"]
                )
                await retry.send('{"t":"apps","on":[]}')
                await retry.send('{"t":"do","do":"wipe","n":2}')
                assert json.loads(await retry.recv()) == {"t": "now", "a": [{"n": 2}]}
                await retry.send('{"t":"gone"}')
                await retry.wait_closed()
                assert not restarted.identity()
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())


def test_connected_app_only_exposes_named_read_and_checks_revocation(tmp_path):
    ai = provider("What is on my calendar?", "Do I have time today?")
    ai.stream.side_effect = [
        iter(
            [
                ToolCall("1", "calendar_add", {}),
                ToolCall(
                    "2",
                    "calendar_read",
                    {"start": "2026-12-29", "end": "2026-12-30", "unexpected": "field"},
                ),
            ]
        ),
        iter(["A lunch."]),
        iter(["No calendar connected."]),
    ]
    reply = partial(bridge.voice_reply, ai)

    async def run():
        async with (
            lab(tmp_path, reply, ("calendar_read",)) as (url, connections),
            connect(url, additional_headers=AUTH) as device,
        ):
            home = await pair(device, connections)
            await record(device, 1)
            request = json.loads(await home.recv())
            assert request["t"] == "app" and request["do"] == "calendar_read"
            assert set(request["with"]) == {"start", "end"}
            await home.send('{"t":"apps","on":[]}')
            await home.send(json.dumps({"t": "app", "n": request["n"], "r": ["Lunch"]}))
            await receive(device, 1)
            assert [t["function"]["name"] for t in ai.stream.call_args_list[0].args[1]] == [
                "calendar_read"
            ]
            assert "Lunch" in ai.stream.call_args.args[0][-1]["content"]
            await record(device, 2)
            await receive(device, 2)
            assert ai.stream.call_args.args[1] is None

    asyncio.run(run())


def test_origin_and_tool_boundaries(tmp_path, monkeypatch):
    for origin in ("http://example.org", "https://user:pass@example.org", "https://example.org/a"):
        with pytest.raises(ValueError):
            Site(origin, tmp_path)
    with pytest.raises(ValueError):
        Site("https://example.org", tmp_path, ("calendar_add",))
    site = Site("https://example.org", tmp_path)
    site.store().save({"origin": "https://other.example.org", "paired": True})

    async def run():
        with pytest.raises(ValueError, match="separate"):
            Dashboard(site, Mock(), Companion())

    asyncio.run(run())

    upper = Site("HTTPS://EXAMPLE.ORG", tmp_path / "upper")
    loopback = Site("Http://127.0.0.1:8765", tmp_path / "loopback")
    assert upper.origin == "https://example.org"
    assert loopback.origin == "http://127.0.0.1:8765"
    connector = Mock()
    monkeypatch.setattr("v2.dashboard.connect", connector)
    identity = {"id": "a" * 24, "secret": "b" * 43}
    upper.connection(identity)
    assert connector.call_args.args[0] == "wss://example.org/api/device"
    loopback.connection(identity)
    assert connector.call_args.args[0] == "ws://127.0.0.1:8765/api/device"

    legacy = Site("https://example.org", tmp_path / "legacy")
    legacy.store().save(
        {"origin": "https://EXAMPLE.ORG", "id": "a" * 24, "secret": "b" * 43, "paired": True}
    )
    assert legacy.identity()["origin"] == "https://EXAMPLE.ORG"

    async def restored():
        Dashboard(legacy, Mock(), Companion())

    asyncio.run(restored())


def test_private_reports_and_no_unrequested_erase(tmp_path):
    async def run():
        site = Site("https://example.org", tmp_path)
        pup = Companion()
        pup.reports.add("Private question", "Private report", [])
        pup.local("Remember that I like rain", 0, PANEL)
        dashboard = Dashboard(site, Mock(), pup)
        with pytest.raises(ValueError):
            await dashboard.wiped()
        assert pup.memory.facts == ["I like rain"]
        dashboard.identity["paired"] = True
        sent = []

        async def send(value):
            sent.append(value)

        dashboard.socket = Mock(send=send)
        await dashboard.receive({"t": "do", "do": "report", "report": 1, "n": 2})
        assert json.loads(sent.pop())["a"][0]["no"]
        await dashboard.receive({"t": "watch", "on": True})
        await dashboard.receive({"t": "do", "do": "report", "report": 1, "n": 3})
        packet = json.loads(sent.pop())
        encrypted = packet["a"][0]["r"].pop("x")
        assert encrypted
        plaintext = json.dumps(packet)
        assert "Private" not in plaintext and "rain" not in plaintext

    asyncio.run(run())
