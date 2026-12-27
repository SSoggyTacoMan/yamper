"""The page that opens by itself when a phone joins "Yamper Setup".

It does one thing: give Yamper a WiFi network. Everything else is on the website. The page
only exists while the hotspot is open, so on a normal network Yamper has no open door.

A phone that joins a network asks a web address whether there is internet. The hotspot
answers every name with Yamper's own address (``dnsmasq/yamper-setup.conf``), and this server
answers every question with "look here". That makes the phone open the page.

The files are in ``web/``. They build the page with DOM calls only and the server sends a
strict Content-Security-Policy, so a network with a clever name cannot run a script.
"""

from __future__ import annotations

import http.server
import json
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from . import config
from .network import SETUP, CredentialError

WEB = Path(__file__).with_name("web")
MAX_BODY = 4096
JSON = "application/json; charset=utf-8"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
SECURITY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)


class SetupServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32  # a browser opens several connections at once
    portal: Portal


class Portal:
    def __init__(self, net: Any, *, host: str = "", ports: tuple[int, ...] = ()):
        self.net = net
        self.host = host or config.WIFI_SETUP_IP
        # Phones ask port 80. The other one is for when that is not allowed.
        self._ports = ports or (80, config.PORTAL_PORT)
        self._server: SetupServer | None = None
        self.port = 0

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self) -> None:
        if self._server is not None:
            return
        for port in self._ports:
            try:
                server = SetupServer((self.host, port), _Handler)
            except OSError as exc:
                print(f"WiFi page cannot use port {port} ({exc.strerror})")
                continue
            server.portal = self
            self._server, self.port = server, server.server_address[1]
            threading.Thread(target=server.serve_forever, name="wifi page", daemon=True).start()
            print(f"WiFi page: {self.address()}")
            return

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.server_close()

    def address(self) -> str:
        return f"http://{self.host}" + ("" if self.port == 80 else f":{self.port}") + "/"

    def wifi(self) -> dict[str, Any]:
        return {
            "problem": self.net.problem,
            "networks": [
                {"name": point.name, "signal": point.signal, "secured": point.secured}
                for point in self.net.networks
            ],
            "site": config.SITE_URL.split("://", 1)[-1],
        }


class _Handler(http.server.BaseHTTPRequestHandler):
    timeout = 60  # a slow phone opens a connection long before it asks something
    server: SetupServer

    def log_message(self, format: str, *args: Any) -> None:
        return  # never log requests: they have the WiFi password in them

    def _send(self, status: int, body: bytes, kind: str, location: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", SECURITY)
        if location:
            self.send_header("Location", location)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data: Any) -> None:
        self._send(status, json.dumps(data).encode("utf-8"), JSON)

    def do_GET(self) -> None:
        portal = self.server.portal
        path = urllib.parse.urlsplit(self.path).path
        host = self.headers.get("Host", "").partition(":")[0]
        portal.net.note_visitor()
        if host == portal.host and path in STATIC:
            name, kind = STATIC[path]
            self._send(200, (WEB / name).read_bytes(), kind)
        elif host == portal.host and path == "/wifi":
            self._json(200, portal.wifi())
        else:
            self._send(302, b"", "text/plain", portal.address())

    do_HEAD = do_GET

    def do_POST(self) -> None:
        portal = self.server.portal
        kind = self.headers.get("Content-Type", "")
        length = self.headers.get("Content-Length", "")
        # Only this page sends JSON; another website cannot do that without asking first.
        if self.path != "/wifi" or not kind.startswith("application/json"):
            self._json(404, {"error": "Not found."})
            return
        if not length.isdigit() or int(length) > MAX_BODY:
            self._json(400, {"error": "That is too much."})
            return
        try:
            body = json.loads(self.rfile.read(int(length)))
            name, password = body["name"], body.get("password", "")
        except (ValueError, TypeError, KeyError, AttributeError):
            self._json(400, {"error": "Choose a network."})
            return
        if portal.net.state != SETUP:
            self._json(409, {"error": "Yamper is already trying."})
            return
        try:
            portal.net.connect(name, password)
        except CredentialError as exc:
            self._json(400, {"error": str(exc)})
            return
        self._json(200, {"ok": True})
