"""Loopback-only board fixture for site/checks/v2.mjs. No microphone or live AI."""

import asyncio
import secrets
import sys
from functools import partial
from pathlib import Path
from unittest.mock import Mock

from websockets.asyncio.client import connect

from . import bridge
from .dashboard import Site


async def run(site: Site) -> None:
    token = secrets.token_urlsafe(32)
    reply = partial(bridge.voice_reply, Mock())
    async with bridge.server("127.0.0.1", 0, token, reply, site=site) as server:
        port = server.sockets[0].getsockname()[1]
        headers = {"Authorization": f"Bearer {token}"}
        async with connect(f"ws://127.0.0.1:{port}/v2", additional_headers=headers) as board:
            assert await board.recv() == "ready 1"
            assert await board.recv() == "dashboard"
            await board.send("panel 55 0 70 0 0 1 0 0 60 300 v2")
            await board.send("agenda 0 0 -")
            await board.send("battery 3860")
            await board.send("pair")
            turn = 0
            volume, muted = 55, 0
            async for line in board:
                assert isinstance(line, str), "A silent turn must not produce audio"
                if line.startswith("link ") and line != "link HOME":
                    print(line[5:], flush=True)
                elif line.startswith("agenda "):
                    _, number, revision, slot = line.split()
                    if revision == "0" and slot.startswith("t300:"):
                        agenda = f"agenda 1 300 {slot}"
                    elif revision == "1" and slot == "-0":
                        agenda = "agenda 2 0 -"
                    else:
                        raise AssertionError("Unexpected schedule request")
                    await board.send(f"applied {number}")
                    await board.send(agenda)
                elif line.startswith("prompt "):
                    turn += 1
                    await board.send(f"typed {turn} {line.split()[1]} 0 55 0 70 -")
                elif line.startswith("adjust "):
                    number, field, value = line.split()[1:4]
                    await board.send(f"applied {number}")
                    if field == "brightness":
                        # An owner adjusting the dial in the open menu reports
                        # the view; the next adjust below closes it again.
                        await board.send("menu 3 1 Eyes 40%")
                    elif field in ("volume", "muted"):
                        await board.send("menu")
                        if field == "volume":
                            volume = int(value)
                        else:
                            muted = int(value)
                        await board.send(f"panel {volume} {muted} 70 0 0 1 0 0 60 300 v2")
                    elif field == "find":
                        await board.send(f"panel {volume} {muted} 70 0 0 6 0 0 60 300 v2")
                        await board.send("ring OVER HERE!")
                    elif field == "cheer":
                        await board.send(f"panel {volume} {muted} 70 0 0 1 2 0 60 300 v2")
                    elif field == "pet":
                        await board.send(f"panel {volume} {muted} 70 0 0 1 3 0 60 300 v2")
                        await board.send("battery 3390")
                    elif field == "hush":
                        await board.send(f"panel {volume} {muted} 70 0 0 1 0 0 60 300 v2")
                elif line.startswith("error "):
                    raise AssertionError("Failed local question")


if __name__ == "__main__":
    origin, folder = sys.argv[1:]
    if not origin.startswith(("http://127.0.0.1:", "http://[::1]:")):
        raise ValueError("Expected a local test site.")
    asyncio.run(
        run(Site(origin, Path(folder), share_memory=True, household_chat=True, share_timers=True))
    )
