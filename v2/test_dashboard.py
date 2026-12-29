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
from .companion import Companion
from .dashboard import Dashboard, Site
from .test_bridge import AUTH, TOKEN
from .test_companion import PANEL, provider
from .test_conversation import receive, record


@asynccontextmanager
async def lab(directory, reply=bridge.echo, reads=(), share_memory=False):
    connections: asyncio.Queue[ServerConnection] = asyncio.Queue()

    async def household(socket):
        await connections.put(socket)
        await socket.wait_closed()

    async with asyncio.timeout(10), serve(household, "127.0.0.1", 0) as website:
        port = website.sockets[0].getsockname()[1]
        site = Site(f"http://127.0.0.1:{port}", directory, reads, share_memory)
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
                packet = json.loads(await home.recv())
                sealed = packet.pop("p")
                assert not re.search("Ada|rain|snow|concise|owner_name|wishes|facts", str(packet))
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
                    message = await home.recv()
                    assert "Unpublished" not in message and TOKEN not in message
                    update = json.loads(message)
                    if update["l"]["light"]:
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


def test_origin_and_tool_boundaries(tmp_path):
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
        raw = sent.pop()
        assert "Private" not in raw and "rain" not in raw
        assert json.loads(raw)["a"][0]["r"]["x"]

    asyncio.run(run())
