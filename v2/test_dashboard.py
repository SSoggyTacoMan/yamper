"""An isolated board, bridge and household. No public site or app credentials."""

import asyncio
import json
import re
from contextlib import asynccontextmanager
from functools import partial
from unittest.mock import Mock

import pytest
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
async def lab(directory, reply=bridge.echo, reads=()):
    connections: asyncio.Queue[ServerConnection] = asyncio.Queue()

    async def household(socket):
        await connections.put(socket)
        await socket.wait_closed()

    async with asyncio.timeout(10), serve(household, "127.0.0.1", 0) as website:
        port = website.sockets[0].getsockname()[1]
        site = Site(f"http://127.0.0.1:{port}", directory, reads)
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
