"""Logging in to OpenRouter without anyone else seeing the key, and the monthly limit.

Yamper makes a secret and shows the website only its fingerprint. OpenRouter gives the
website a code that is worthless without the secret, and Yamper trades both for the key. So
the key goes from OpenRouter to Yamper and never passes through the website.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from . import config

LOGIN_SECONDS = 900.0
REFRESH_SECONDS = 60.0


class LoginError(RuntimeError):
    """The login did not work; the message is safe to show."""


def _request(path: str, body: dict[str, Any] | None = None, key: str = "") -> dict[str, Any]:
    headers = {"Content-Type": "application/json", "User-Agent": "yamper"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(config.OPENROUTER_URL + path, data, headers)
    with urllib.request.urlopen(request, timeout=config.LLM_TIMEOUT) as answer:
        result = json.load(answer)
    return result if isinstance(result, dict) else {}


class Account:
    def __init__(
        self,
        request: Callable[..., dict[str, Any]] = _request,
        monotonic: Callable[[], float] = time.monotonic,
        today: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._request = request
        self._monotonic = monotonic
        self._today = today
        self._login: tuple[str, str, float] | None = None
        self._checked_at: float | None = None
        self._lock = threading.Lock()
        self._month = ""
        self._used = 0.0
        self._day = ""
        self._used_today = 0.0

    @property
    def connected(self) -> bool:
        return not config.is_placeholder_secret(config.OPENROUTER_API_KEY)

    # --- Logging in ---

    def start_login(self, back_to: str) -> str:
        """The address where the owner logs in. ``back_to`` is a page of the website."""
        verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(16)
        self._login = (state, verifier, self._monotonic() + LOGIN_SECONDS)
        digest = hashlib.sha256(verifier.encode()).digest()
        query = {
            "callback_url": back_to,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
            "key_label": "Yamper",
            "state": state,
        }
        return f"{config.OPENROUTER_URL}/auth?{urllib.parse.urlencode(query)}"

    def finish_login(self, code: str, state: str) -> None:
        login, self._login = self._login, None  # one attempt for every login
        if login is None or self._monotonic() > login[2]:
            raise LoginError("That took too long. Try again.")
        if not secrets.compare_digest(login[0].encode(), state.encode()):
            raise LoginError("That login was not started here. Try again.")
        try:
            answer = self._request(
                "/api/v1/auth/keys",
                {"code": code, "code_verifier": login[1], "code_challenge_method": "S256"},
            )
        except (OSError, ValueError) as exc:
            print(f"OpenRouter login failed: {type(exc).__name__}")
            raise LoginError("OpenRouter did not accept the login. Try again.") from None
        key = answer.get("key")
        if not isinstance(key, str) or not key:
            raise LoginError("OpenRouter did not give a key. Try again.")
        config.save_services(
            {
                "OPENROUTER_API_KEY": key,
                "LLM_PROVIDER": "openrouter",
                "TTS_PROVIDER": "openrouter",
                "CHAT_MODEL": "",
            }
        )
        self._checked_at = None

    def forget(self) -> None:
        config.reset_services()
        self._login, self._checked_at, self._used, self._used_today = None, None, 0.0, 0.0
        self._month = self._day = ""

    # --- Spending ---

    def used(self) -> float:
        """Dollars this month, as far as is known. A new month starts at zero."""
        return self._used if self._month == f"{self._today():%Y-%m}" else 0.0

    def today(self) -> float:
        """Dollars today. OpenRouter starts a new day at midnight UTC."""
        return self._used_today if self._day == f"{self._today():%Y-%m-%d}" else 0.0

    @property
    def known(self) -> bool:
        """Did OpenRouter ever say what was used?"""
        return bool(self._month)

    def over(self, limit: float) -> bool:
        return self.used() >= limit

    def refresh(self) -> None:
        """Ask how much was used. A failure keeps the last known amount."""
        if not self.connected or not self._lock.acquire(blocking=False):
            return
        try:
            now = self._monotonic()
            if self._checked_at is not None and now - self._checked_at < REFRESH_SECONDS:
                return
            self._checked_at = now
            data = self._request("/api/v1/key", key=config.OPENROUTER_API_KEY).get("data") or {}
            self._used = max(float(data.get("usage_monthly") or 0), 0.0)
            self._used_today = max(float(data.get("usage_daily") or 0), 0.0)
            self._month, self._day = f"{self._today():%Y-%m}", f"{self._today():%Y-%m-%d}"
        except (OSError, ValueError, TypeError) as exc:
            print(f"could not read the OpenRouter usage: {type(exc).__name__}")
        finally:
            self._lock.release()
