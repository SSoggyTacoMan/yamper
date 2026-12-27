"""A window on this computer for a simulated Yamper that really looks, listens and talks.

It shows the pixels that the firmware draws for its two screens, and passes on the button and
the dial. The page and the pictures stay on this computer. Because the button opens the
microphone, only the page with the key from this start may use it, not any other website.
"""

from __future__ import annotations

import base64
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .hardware import SoundDeviceMicrophone
from .robot import Robot

FPS = 30
BEAT_SECONDS = 2.0  # how soon a closed page is noticed
GONE_SECONDS = 10.0  # a page that reloads is back sooner
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css"}
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class CheckedMicrophone(SoundDeviceMicrophone):
    """Notices when the computer gives silence because the microphone is not allowed."""

    blocked = False

    def listen(self, keep_going: Any) -> None:
        heard = [0, 0]  # chunks, and chunks with any sound at all

        def look(chunk: Any | None) -> bool:
            if chunk is not None:
                heard[0] += 1
                heard[1] += bool(chunk.any())
            return keep_going(chunk)

        try:
            super().listen(look)
        finally:
            if heard[0] > 3:
                self.blocked = not heard[1]


class Window:
    def __init__(self, robot: Robot, pages: Path, microphone: CheckedMicrophone | None = None):
        self.robot = robot
        self.pages = pages
        self.microphone = microphone
        self.key = secrets.token_urlsafe(24)
        self._viewers = 0
        self._lock = threading.Lock()
        self._leaving: threading.Timer | None = None
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._server.daemon_threads = True
        self.host = f"127.0.0.1:{self._server.server_address[1]}"
        self.address = f"http://{self.host}/?key={self.key}"

    def start(self) -> None:
        threading.Thread(target=self._server.serve_forever, name="window", daemon=True).start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def picture(self) -> dict[str, Any]:
        """Everything that can be seen on the outside of Yamper."""
        robot: Any = self.robot
        eyes = [
            base64.b64encode(display.last_image.convert("1").tobytes()).decode()
            if display.powered and display.last_image is not None
            else ""
            for display in (robot.eyes.left, robot.eyes.right)
        ]
        return {
            "eyes": eyes,
            "bright": robot.eyes.left.brightness,
            "light": robot.light._led.on,
            "body": robot.settings.case_color,
            "dial": robot.settings.dial_color,
            "blocked": bool(self.microphone and self.microphone.blocked),
        }

    def do(self, what: str, clicks: int = 0) -> None:
        button: Any = self.robot.button
        dial: Any = self.robot.dial._source
        if what == "turn":
            dial.turn(max(-20, min(20, clicks)))
        elif what in ("press", "release"):
            getattr(button, what)()
        elif what in ("push", "let-go"):
            dial.press() if what == "push" else dial.release()
        else:
            raise ValueError(what)

    def _came(self) -> None:
        with self._lock:
            self._viewers += 1
            if self._leaving:
                self._leaving.cancel()
                self._leaving = None

    def _went(self) -> None:
        """Nobody holds the button of a page that is gone, and without a page Yamper stops."""
        with self._lock:
            self._viewers -= 1
            if self._viewers:
                return
            self.do("release")
            self.do("let-go")
            self._leaving = threading.Timer(GONE_SECONDS, self.robot.stop)
            self._leaving.daemon = True
            self._leaving.start()

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        window = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args: Any) -> None:
                return

            def _allowed(self, key: str) -> bool:
                right = secrets.compare_digest(key.encode(), window.key.encode())
                if right and self.headers.get("Host") == window.host:
                    return True
                self._answer(403)
                return False

            def _answer(self, status: int, body: bytes = b"", kind: str = "text/plain") -> None:
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Security-Policy", POLICY)
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                url = urlsplit(self.path)
                key = parse_qs(url.query).get("key", [""])[0]
                if url.path in ("/", "/live"):
                    if self._allowed(key):
                        self._live() if url.path == "/live" else self._file("index.html")
                else:
                    self._file(url.path[1:])

            def _file(self, name: str) -> None:
                path = window.pages / name
                kind = TYPES.get(path.suffix)
                if "/" in name or not kind or not path.is_file():
                    return self._answer(404)
                self._answer(200, path.read_bytes(), kind)

            def _live(self) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                window._came()
                shown, sent_at = "", 0.0
                try:
                    while window.robot.running:
                        now, picture = time.monotonic(), json.dumps(window.picture())
                        if picture != shown or now - sent_at > BEAT_SECONDS:
                            self.wfile.write(f"data: {picture}\n\n".encode())
                            shown, sent_at = picture, now
                        time.sleep(1 / FPS)
                    self.wfile.write(b"event: end\ndata: \n\n")
                except OSError:
                    pass  # the page was closed
                finally:
                    window._went()

            def do_POST(self) -> None:
                if not self._allowed(self.headers.get("X-Key", "")):
                    return
                try:
                    size = min(int(self.headers.get("Content-Length", 0)), 200)
                    wish = json.loads(self.rfile.read(size))
                    window.do(str(wish["do"]), int(wish.get("clicks", 0)))
                except (ValueError, KeyError, TypeError, AttributeError):
                    return self._answer(400)
                self._answer(204)

        return Handler
