"""Yamper's settings page: a small mobile-friendly portal on the robot itself.

The page is protected by a PIN shown on Yamper's eyes. It shows status, joins a WiFi
network, takes API keys, changes every setting, tests the parts, shows and clears
memory, updates, and exports a redacted support bundle. API keys and WiFi passwords
are never sent back to the browser.

The files are in ``web/``. They build the page with DOM calls only and the server sends
a strict Content-Security-Policy, so a network with a clever name cannot run a script.
"""

from __future__ import annotations

import hmac
import http.cookies
import http.server
import json
import secrets
import socket
import threading
import time
import urllib.parse
from concurrent.futures import TimeoutError as BusyError
from pathlib import Path
from typing import Any

from . import __version__, config, diagnostics, resources, wake
from .errors import ServiceError, classify
from .network import SETUP, CredentialError
from .settings import SettingError
from .update import UpdateManager

WEB = Path(__file__).with_name("web")
MAX_BODY = 32 * 1024
MAX_WRONG_PINS = 5
LOCK_SECONDS = 60.0
JSON = "application/json; charset=utf-8"
HTML = "text/html; charset=utf-8"
STATIC = {"/app.css": "text/css; charset=utf-8", "/app.js": "text/javascript; charset=utf-8"}
SECURITY = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"  # noqa: E501
PROVIDER_LABELS = {
    "openrouter": "OpenRouter",
    "hackclub": "Hack Club AI (free for teens)",
    "openai": "OpenAI",
    "free": "Google (free, no key)",
}


def _login_page(error: str = "") -> bytes:
    return (WEB / "login.html").read_text("utf-8").replace("__ERROR__", error).encode("utf-8")


class PortalServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32  # a browser opens several connections at once


class Portal:
    def __init__(
        self,
        robot: Any,
        net: Any,
        *,
        host: str = "0.0.0.0",
        port: int | None = None,
        updater: UpdateManager | None = None,
        pin: str | None = None,
        public_host: str | None = None,
        action_timeout: float = 20.0,
        captive: bool = False,
    ):
        self.robot = robot
        self.net = net
        self.host = host
        self.port = config.PORTAL_PORT if port is None else port
        self.updater = updater or UpdateManager()
        self.pin = pin or f"{secrets.randbelow(900000) + 100000}"
        self.public_host = public_host
        self.action_timeout = action_timeout
        self._token = secrets.token_urlsafe(24)
        self._captive = captive
        self._door: http.server.ThreadingHTTPServer | None = None
        self._wrong_pins = 0
        self._locked_until = 0.0
        self._server: PortalServer | None = None
        self._thread: threading.Thread | None = None
        self._commit = ""
        try:
            self._commit = diagnostics.git_commit()
        except Exception:
            pass

    # --- Server ---

    def start(self) -> None:
        if self._server is not None:
            return
        server = PortalServer((self.host, self.port), _Handler)
        server.portal = self  # type: ignore[attr-defined]
        self._server = server
        self.port = server.server_address[1]
        self._thread = threading.Thread(target=server.serve_forever, name="portal", daemon=True)
        self._thread.start()
        print(f"portal listening on {self.address()}")
        if self._captive:
            self._open_door()

    def _open_door(self) -> None:
        """Listen on port 80 as well, only to send visitors to the page itself.

        Phones ask port 80 whether a network needs a login page, and people type an
        address without a port. The page works without this when port 80 is not allowed.
        """
        try:
            self._door = PortalServer((self.host, 80), _Doorman)
        except OSError as exc:
            print(f"port 80 is not available ({exc.strerror}), use the full address")
            return
        self._door.portal = self  # type: ignore[attr-defined]
        threading.Thread(target=self._door.serve_forever, name="door", daemon=True).start()

    def stop(self) -> None:
        door, self._door = self._door, None
        if door is not None:
            door.shutdown()
            door.server_close()
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def address(self) -> str:
        return f"http://{self._public_host()}:{self.port}"

    def _public_host(self) -> str:
        if self.public_host:
            return self.public_host
        net_state = getattr(self.net, "state", "")
        if net_state == SETUP:
            return config.WIFI_SETUP_IP
        if self.host not in ("", "0.0.0.0", "::"):
            return self.host
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(0.2)
                sock.connect(("192.0.2.1", 80))
                address = sock.getsockname()[0]
                if address and not address.startswith("127."):
                    return address
        except OSError:
            pass
        return "yamper.local"

    # --- Helpers for handlers ---

    def _authorized(self, token: str | None) -> bool:
        return token is not None and hmac.compare_digest(token.encode(), self._token.encode())

    def check_pin(self, pin: str) -> str:
        """Return an empty string when the PIN is right, or what to tell the visitor."""
        now = time.monotonic()
        if now < self._locked_until:
            return "Too many wrong codes. Wait a minute and try again."
        if hmac.compare_digest(pin.encode(), self.pin.encode()):
            self._wrong_pins = 0
            return ""
        self._wrong_pins += 1
        if self._wrong_pins >= MAX_WRONG_PINS:
            self._wrong_pins = 0
            self._locked_until = now + LOCK_SECONDS
        return "That code is not right. Look at Yamper's eyes."

    def _note_visitor(self) -> None:
        if self.net is not None and hasattr(self.net, "note_visitor"):
            try:
                self.net.note_visitor()
            except Exception:
                pass

    def _status(self) -> dict[str, Any]:
        robot = self.robot
        net = self.net
        reading = None
        try:
            reading = robot.battery()
        except Exception:
            pass
        stats: dict[str, Any] = {}
        try:
            stats = robot.stats.summary()
        except Exception:
            pass
        timers: list[dict[str, Any]] = []
        try:
            timers = [
                {
                    "id": timer.id,
                    "kind": timer.kind,
                    "label": timer.label,
                    "remaining": round(robot.timers.remaining(timer)),
                }
                for timer in robot.timers.pending
            ]
        except Exception:
            pass
        snapshot: dict[str, Any] = {}
        try:
            snapshot = resources.snapshot()
        except Exception:
            pass
        return {
            "version": __version__,
            "commit": self._commit,
            "robot_name": robot.settings.robot_name,
            "owner_name": robot.settings.owner_name,
            "uptime_seconds": round(getattr(robot.stats, "uptime", 0.0)),
            "online": bool(robot.online()),
            "wifi_state": getattr(net, "state", ""),
            "wifi_name": robot.wifi_name(),
            "battery": (
                {"percent": round(reading[0]), "charging": bool(reading[1])}
                if reading is not None
                else None
            ),
            "mood": robot.mood.label,
            "asleep": bool(getattr(robot, "asleep", False)),
            "memory_facts": len(robot.memory.facts),
            "timers": timers,
            "conversations": stats.get("totals", {}).get("conversations", 0),
            "last_error": stats.get("last_error"),
            "resources": snapshot,
            "battery_per_hour": stats.get("battery_per_hour"),
            "battery_history": stats.get("battery", []),
            "hotspot_open": not config.WIFI_SETUP_AP_PASSWORD,
            "needs_key": not self._keys_ready(),
            "wake_word": self._wake_word(),
        }

    def _wake_word(self) -> str:
        """What to tell the owner about the wake word; empty when it is off."""
        phrase, ears = self.robot.settings.wake_word, self.robot.ears
        if phrase == wake.OFF:
            return ""
        if ears.listening:
            return "Listening"
        return ears.problem or "Waits for the charger"

    @staticmethod
    def _keys_ready() -> bool:
        try:
            config.validate_api_keys(config.load_config())
            return True
        except config.ConfigError:
            return False

    def _services(self) -> dict[str, Any]:
        """Which AI services are chosen. Says whether a key is there, never what it is."""
        cfg = config.load_config()
        names = [name for name in config.SERVICE_NAMES if name.endswith("_API_KEY")]
        return {
            "LLM_PROVIDER": cfg.llm_provider,
            "STT_PROVIDER": cfg.stt_provider,
            "TTS_PROVIDER": cfg.tts_provider,
            "CHAT_MODEL": cfg.chat_model,
            "llm_choices": ["hackclub", "openrouter", "openai"],
            "audio_choices": ["free", "openrouter", "openai"],
            "labels": PROVIDER_LABELS,
            "keys": {
                name: not config.is_placeholder_secret(getattr(cfg, name.lower())) for name in names
            },
            "ready": self._keys_ready(),
        }

    def _test_ai(self) -> dict[str, Any]:
        """One tiny question to the language model, outside the main loop."""
        question = [{"role": "user", "content": "Say hello in three words."}]
        started = time.monotonic()
        try:
            answer = "".join(self.robot.ai.stream(question)).strip()
        except Exception as exc:
            error: ServiceError = classify(exc, "llm")
            return {"ok": False, "message": error.spoken, "kind": error.kind}
        seconds = time.monotonic() - started
        return {"ok": bool(answer), "message": f"It answered in {seconds:.1f} seconds."}

    def _definitions(self) -> dict[str, dict[str, Any]]:
        result = {}
        for name, item in self.robot.settings.definitions.items():
            result[name] = {
                "name": item.name,
                "label": item.label,
                "kind": item.kind.__name__,
                "group": item.group,
                "minimum": item.minimum,
                "maximum": item.maximum,
                "choices": list(item.choices) if item.choices else None,
                "help": item.help,
            }
        return result

    def _wifi(self) -> dict[str, Any]:
        net = self.net
        points = getattr(net, "networks", []) if net is not None else []
        return {
            "state": getattr(net, "state", ""),
            "online": bool(getattr(net, "online", False)),
            "name": getattr(net, "name", None),
            "problem": getattr(net, "problem", ""),
            "networks": [
                {"name": p.name, "signal": p.signal, "secured": p.secured} for p in points
            ],
            "setup_ap": config.WIFI_SETUP_AP_SSID,
            "hotspot_password": bool(config.WIFI_SETUP_AP_PASSWORD),
        }

    def _call_robot(self, func: Any, timeout: float | None = None) -> Any:
        return self.robot.submit(func).result(timeout=timeout or self.action_timeout)


class _Doorman(http.server.BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        self.send_response(302)
        self.send_header("Location", self.server.portal.address() + "/")  # type: ignore[attr-defined]
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    do_HEAD = do_GET


class _Handler(http.server.BaseHTTPRequestHandler):
    timeout = 10
    server: PortalServer

    def log_message(self, format: str, *args: Any) -> None:
        return  # never log request URLs or form data

    @property
    def portal(self) -> Portal:
        return self.server.portal  # type: ignore[attr-defined]

    # --- Responses ---

    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str,
        headers: list[tuple[str, str]] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", SECURITY)
        for name, value in headers or []:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data: Any, headers: list[tuple[str, str]] | None = None) -> None:
        self._send(status, json.dumps(data).encode("utf-8"), JSON, headers)

    def _redirect(self, location: str, headers: list[tuple[str, str]] | None = None) -> None:
        self._send(
            303, b"", "text/plain; charset=utf-8", [("Location", location), *(headers or [])]
        )

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _cookie_token(self) -> str | None:
        raw = self.headers.get("Cookie", "")
        if not raw:
            return None
        jar = http.cookies.SimpleCookie()
        try:
            jar.load(raw)
        except http.cookies.CookieError:
            return None
        morsel = jar.get("yamper_session")
        return morsel.value if morsel else None

    def _authed(self) -> bool:
        if self.portal._authorized(self._cookie_token()):
            self.portal._note_visitor()
            return True
        return False

    def _body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            raise ValueError("Invalid request size.") from None
        if length < 0 or length > MAX_BODY:
            raise ValueError("Request too large.")
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        kind = self.headers.get("Content-Type", "")
        if "application/x-www-form-urlencoded" in kind:
            fields = urllib.parse.parse_qs(raw.decode("utf-8", errors="replace"))
            return {key: values[-1] for key, values in fields.items()}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ValueError("Invalid JSON.") from None
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object.")
        return data

    # --- GET ---

    def do_GET(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        portal = self.portal
        if path == "/healthz":
            self._send(200, b"ok", "text/plain; charset=utf-8")
            return
        if path == "/favicon.ico":
            self._send(204, b"", "text/plain")
            return
        if path in STATIC:
            self._send(200, (WEB / path[1:]).read_bytes(), STATIC[path])
            return
        if path in ("/", "/login"):
            page = (WEB / "index.html").read_bytes() if self._authed() else _login_page()
            self._send(200, page, HTML)
            return
        if not path.startswith("/api/"):
            self._redirect("/")  # also answers the captive portal checks of phones
            return
        if not self._authed():
            self._error(401, "Please log in first.")
            return
        try:
            if path == "/api/status":
                self._json(200, portal._status())
            elif path == "/api/settings":
                self._json(
                    200,
                    {
                        "settings": self.portal.robot.settings.as_dict(),
                        "definitions": portal._definitions(),
                    },
                )
            elif path == "/api/eyes.png":
                self._send(200, portal.robot.eyes.snapshot(), "image/png")
            elif path == "/api/services":
                self._json(200, portal._services())
            elif path == "/api/wifi":
                self._json(200, portal._wifi())
            elif path == "/api/memory/export":
                self._download("yamper-memory.json", portal.robot.memory.export())
            elif path == "/api/memory":
                memory = portal.robot.memory
                self._json(
                    200,
                    {
                        "facts": memory.facts,
                        "interactions": memory.interactions,
                        "first_met": memory.export().get("first_met", 0),
                    },
                )
            elif path == "/api/update":
                self._json(200, portal.updater.summary())
            elif path == "/api/diagnostics":
                report = diagnostics.run_checks(
                    net=self.portal.net, hardware=False, include_network=False
                )
                self._json(200, report)
            elif path == "/api/diagnostics/bundle":
                bundle = diagnostics.collect_bundle(
                    device=portal.robot, net=portal.net, hardware=False, include_network=False
                )
                self._download("yamper-support.json", bundle)
            else:
                self._error(404, "Not found.")
        except Exception as exc:
            print(f"portal GET error: {type(exc).__name__}")
            self._error(500, "Something went wrong.")

    def _download(self, name: str, data: Any) -> None:
        body = json.dumps(data, indent=1, ensure_ascii=False).encode("utf-8")
        self._send(200, body, JSON, [("Content-Disposition", f'attachment; filename="{name}"')])

    # --- POST ---

    def do_POST(self) -> None:
        path = urllib.parse.urlsplit(self.path).path
        portal = self.portal
        try:
            body = self._body()
        except ValueError as exc:
            self._error(400, str(exc))
            return
        if path == "/login":
            problem = portal.check_pin(str(body.get("pin", "")).strip())
            form = "application/x-www-form-urlencoded" in self.headers.get("Content-Type", "")
            cookie = f"yamper_session={portal._token}; HttpOnly; SameSite=Strict; Path=/"
            if problem and form:
                self._send(401, _login_page(problem), HTML)
            elif problem:
                self._error(401, problem)
            elif form:
                self._redirect("/", [("Set-Cookie", cookie)])
            else:
                self._json(200, {"ok": True}, [("Set-Cookie", cookie)])
            return
        if path == "/logout":
            self._redirect("/", [("Set-Cookie", "yamper_session=; Path=/; Max-Age=0")])
            return
        if not path.startswith("/api/"):
            self._error(404, "Not found.")
            return
        if not self._authed():
            self._error(401, "Please log in first.")
            return
        try:
            self._post_api(path, body)
        except (CredentialError, SettingError, config.ConfigError) as exc:
            self._error(400, str(exc))
        except BusyError:
            self._error(503, "Yamper is busy talking. Try again in a moment.")
        except Exception as exc:
            print(f"portal POST error: {type(exc).__name__}")
            self._error(500, "Something went wrong.")

    def _post_api(self, path: str, body: dict[str, Any]) -> None:
        portal = self.portal
        robot = portal.robot
        if path == "/api/settings":
            changes = body.get("changes", body)
            if not isinstance(changes, dict):
                self._error(400, "Expected a settings object.")
                return
            changed = robot.settings.update(changes)
            self._json(200, {"ok": True, "changed": changed, "settings": robot.settings.as_dict()})
        elif path == "/api/services":
            changes = {
                str(name): str(value)
                for name, value in body.items()
                # An empty key field means "keep the key", so it is not sent as a change.
                if value or not str(name).endswith("_API_KEY")
            }
            config.save_services(changes)
            robot.submit(robot.restart)
            self._json(200, {"ok": True, "message": "Saved. Yamper restarts, give it a minute."})
        elif path == "/api/memory/remember":
            text = str(body.get("text", "")).strip()
            if not text:
                self._error(400, "Type something to remember.")
                return
            added = robot.memory.remember(text)
            self._json(200, {"ok": True, "added": added, "facts": robot.memory.facts})
        elif path == "/api/timers/cancel":
            identifier = body.get("id")
            found = isinstance(identifier, int) and robot.timers.cancel_id(identifier)
            self._json(200, {"ok": bool(found)})
        elif path == "/api/diagnostics/clear":
            robot.stats.clear_errors()
            self._json(200, {"ok": True, "message": "Cleared."})
        elif path == "/api/memory/forget":
            scope = body.get("scope", "all")
            removed = 0
            if scope == "all":
                portal._call_robot(robot.forget_everything)
            elif scope == "last":
                removed = 1 if robot.memory.forget_last() is not None else 0
            elif scope == "exact":
                removed = int(robot.memory.forget_exactly(str(body.get("text", ""))))
            elif scope == "fact":
                text = str(body.get("text", "")).strip()
                removed = len(robot.memory.forget_matching(text)) if text else 0
            else:
                self._error(400, "Unknown scope.")
                return
            self._json(200, {"ok": True, "removed": removed, "facts": robot.memory.facts})
        elif path == "/api/wifi/connect":
            if portal.net is None:
                self._error(503, "Networking is not available.")
                return
            portal.net.connect(str(body.get("ssid", "")), str(body.get("password", "")))
            self._json(200, {"ok": True, "message": "Connecting... Yamper will leave the hotspot."})
        elif path == "/api/wifi/scan":
            if portal.net is not None and hasattr(portal.net, "request_scan"):
                portal.net.request_scan()
            self._json(200, {"ok": True, "message": "Scanning for networks..."})
        elif path == "/api/wifi/setup":
            if portal.net is None:
                self._error(503, "Networking is not available.")
                return
            portal.net.open_setup()
            self._json(200, {"ok": True, "message": "Opening the setup hotspot..."})
        elif path == "/api/test":
            what = body.get("what")
            self._test(what, body)
        elif path == "/api/factory-reset":
            if body.get("confirm") != "RESET":
                self._error(400, 'Type "RESET" to confirm.')
                return
            portal._call_robot(robot.factory_reset)
            robot.submit(robot.restart)
            self._json(200, {"ok": True, "message": "Reset done. Yamper is restarting."})
        elif path == "/api/update/check":
            self._json(200, portal.updater.check())
        elif path == "/api/update/install":
            if body.get("confirm") != "UPDATE":
                self._error(400, 'Type "UPDATE" to confirm.')
                return
            if portal.updater.updating:
                self._error(409, "An update is already running.")
                return
            portal.updater.install_and_restart(lambda: robot.submit(robot.restart))
            self._json(
                200,
                {"ok": True, "message": "Updating in the background. Yamper restarts when done."},
            )
        else:
            self._error(404, "Not found.")

    def _test(self, what: Any, body: dict[str, Any]) -> None:
        portal = self.portal
        robot = portal.robot
        if what == "eyes":
            portal._call_robot(robot.test_eyes)
            self._json(200, {"ok": True, "message": "Eyes tested."})
        elif what == "speaker":
            ok = portal._call_robot(robot.test_speaker)
            self._json(200, {"ok": bool(ok), "message": "Speaker played a test sound."})
        elif what == "voice":
            text = str(body.get("text", "")).strip()[:200] or "Hello, I am Yamper!"
            ok = portal._call_robot(lambda: robot.say(text))
            self._json(200, {"ok": bool(ok), "message": "Spoke the test sentence."})
        elif what == "ai":
            self._json(200, portal._test_ai())
        elif what == "button":
            ok = portal._call_robot(robot.test_button, timeout=15.0)
            self._json(
                200,
                {
                    "ok": bool(ok),
                    "message": "Button press seen." if ok else "No button press in 10 seconds.",
                },
            )
        else:
            self._error(400, "Unknown test.")
