"""Using the owner's own ChatGPT plan as the brain.

OpenAI allows this for open-source and personal apps, as long as the app itself logs in and
asks the questions. So everything here happens on Yamper, never on the website's server:
https://developers.openai.com/siwc/token-sharing-open-source

OpenAI sends the browser back to 127.0.0.1, which is the owner's phone or computer and not
Yamper. That page does not open. The owner copies its address, and the website passes it on
sealed. Without the secret that only Yamper has, the code in that address is worthless.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable
from typing import Any

from . import config, errors
from .errors import ServiceError
from .openrouter import LOGIN_SECONDS, LoginError
from .state import JsonFile, state_dir

WEEK_HOURS = 7 * 24
FIRST_TIME = "dynamic_agent_client"  # OpenAI gives every Yamper its own number after this
BACK = "http://127.0.0.1:1455/auth/callback"
RESOURCE = "https://api.openai.com/v1"
MAY_CHAT = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {MAY_CHAT}"
EARLY = 300.0  # renew this long before the end
KEEP_ALIVE = 7 * 86400.0  # a login that nobody uses for 30 days ends
MODELS_SECONDS = 3600.0
MAX_MODELS = 12
CLOCK_ERROR = 300.0
# With these answers the login is really over. Anything else can be a bad connection.
OVER = frozenset(
    "invalid_grant invalid_refresh_token token_expired refresh_token_expired "
    "refresh_token_invalidated refresh_token_reused".split()
)
# OpenAI's names for its small models: about three times faster, and easier on the plan.
_LIGHT = re.compile(r"(^|-)(luna|mini|nano)(-|$)")
_CLIENT = re.compile(r"[\w-]{1,200}")


class RefusedError(RuntimeError):
    """OpenAI answered, but with a no. Holds only its code, never its text."""

    def __init__(self, status: int, code: str = ""):
        super().__init__(status, code)
        self.status_code = status
        self.code = code


def _request(url: str, form: dict[str, str] | None = None, token: str = "") -> dict[str, Any]:
    headers = {"Accept": "application/json", "User-Agent": "yamper"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    request = urllib.request.Request(url, data, headers)
    try:
        with urllib.request.urlopen(request, timeout=config.LLM_TIMEOUT) as answer:
            text = answer.read()
    except urllib.error.HTTPError as exc:
        with exc:
            try:
                error = json.loads(exc.read(20_000)).get("error")
            except (OSError, ValueError, AttributeError):
                error = None
        code = error.get("code") if isinstance(error, dict) else error
        raise RefusedError(exc.code, code if isinstance(code, str) else "") from None
    result = json.loads(text) if text.strip() else {}
    return result if isinstance(result, dict) else {}


def _unpack(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def read_identity(token: str, keys: list[Any], client: str, nonce: str, now: float) -> str:
    """Who logged in, after checking that OpenAI really said so. Raises ValueError."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers
    from cryptography.hazmat.primitives.hashes import SHA256

    head, body, signature = token.split(".")
    header, claims = json.loads(_unpack(head)), json.loads(_unpack(body))
    if header.get("alg") != "RS256":
        raise ValueError("another kind of signature")
    key: dict[str, str] = next(
        (k for k in keys if k.get("kid") == header.get("kid") and k.get("kty") == "RSA"), {}
    )
    if not key:
        raise ValueError("an unknown key")
    e, n = (int.from_bytes(_unpack(key[name]), "big") for name in ("e", "n"))
    try:
        RSAPublicNumbers(e, n).public_key().verify(
            _unpack(signature), f"{head}.{body}".encode(), PKCS1v15(), SHA256()
        )
    except InvalidSignature:
        raise ValueError("a wrong signature") from None
    audience = claims.get("aud")
    if claims.get("iss") != config.CHATGPT_LOGIN_URL:
        raise ValueError("another issuer")
    if client not in (audience if isinstance(audience, list) else [audience]):
        raise ValueError("meant for another app")
    if float(claims.get("exp", 0)) < now - CLOCK_ERROR:
        raise ValueError("too old")
    if not secrets.compare_digest(str(claims.get("nonce", "")).encode(), nonce.encode()):
        raise ValueError("another login")
    who = claims.get("sub")
    if not isinstance(who, str) or not who:
        raise ValueError("nobody")
    return who


def _whole(data: dict[str, Any]) -> dict[str, Any]:
    """A damaged file means logging in again, and must not stop Yamper."""
    texts = ("host", "client", "who", "access_token", "refresh_token")
    good = all(isinstance(data.get(k, ""), str) for k in texts)
    if "refresh_token" in data:
        times = all(isinstance(data.get(k), int | float) for k in ("since", "until"))
        good = good and times and all(data.get(k) for k in texts)
    return data if good else {}


class ChatGPT:
    def __init__(
        self,
        request: Callable[..., dict[str, Any]] = _request,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], float] = time.time,
        store: JsonFile | None = None,
    ):
        self._request = request
        self._monotonic = monotonic
        self._now = now
        self._store = store or JsonFile(state_dir() / "chatgpt.json")
        self._data = _whole(self._store.load())
        self._use_store = JsonFile(state_dir() / "plan.json")
        self._use = {
            hour: times
            for hour, times in self._use_store.load().items()
            if hour.isdecimal() and type(times) is int
        }
        self._login: dict[str, Any] | None = None
        self._lock = threading.RLock()  # a refresh token works once, so one renewal at a time
        self._reading = threading.Lock()  # a question at the start waits for the list
        self._models_at: float | None = None
        self.models: list[list[str]] = []

    @property
    def connected(self) -> bool:
        return bool(self._data.get("refresh_token"))

    # --- What Yamper itself used ---

    def count(self) -> None:
        """ChatGPT answered once. It does not tell an app how much of the plan is left."""
        with self._lock:
            now = int(self._now() // 3600)
            self._use = {h: n for h, n in self._use.items() if int(h) > now - WEEK_HOURS}
            self._use[str(now)] = self._use.get(str(now), 0) + 1
            self._use_store.save(dict(self._use))

    def used(self) -> list[int]:
        """How often it answered in the last 24 hours, and in the last 7 days."""
        with self._lock:
            now = int(self._now() // 3600)
            ages = [(now - int(hour), times) for hour, times in self._use.items()]
        return [sum(n for age, n in ages if 0 <= age < hours) for hours in (24, WEEK_HOURS)]

    # --- Logging in ---

    def start_login(self) -> str:
        """The address where the owner logs in.

        It stays the same while that login is open: a phone can reload the website while the
        owner is at OpenAI, and what they copy there must still fit.
        """
        with self._lock:
            if self._login and self._monotonic() < self._login["until"]:
                self._login["until"] = self._monotonic() + LOGIN_SECONDS
                return str(self._login["url"])
            if not self._data.get("host"):
                self._save({**self._data, "host": f"urn:uuid:{uuid.uuid4()}"})
            verifier, state, nonce = (secrets.token_urlsafe(n) for n in (48, 24, 24))
            client = str(self._data.get("client") or "")
            query = {
                "client_id": client or FIRST_TIME,
                "ext_agent_host_id": self._data["host"],
                "response_type": "code",
                "redirect_uri": BACK,
                "scope": SCOPES,
                "resource": RESOURCE,
                "state": state,
                "nonce": nonce,
                "code_challenge_method": "S256",
                "code_challenge": base64.urlsafe_b64encode(
                    hashlib.sha256(verifier.encode()).digest()
                )
                .rstrip(b"=")
                .decode(),
            }
            if not client:
                query["agent_name_hint"] = "Yamper"
            elif self._data.get("declined"):
                query["prompt"] = "consent"  # otherwise OpenAI does not ask it again
            url = f"{config.CHATGPT_LOGIN_URL}/api/accounts/authorize?"
            self._login = {
                "state": state,
                "verifier": verifier,
                "nonce": nonce,
                "client": client,
                "until": self._monotonic() + LOGIN_SECONDS,
                "url": url + urllib.parse.urlencode(query),
            }
            return str(self._login["url"])

    def finish_login(self, code: str, state: str, client: str = "") -> None:
        with self._lock:
            login = self._login
            if login is None or self._monotonic() > login["until"]:
                self._login = None
                raise LoginError("That took too long. Start again.")
            if not secrets.compare_digest(login["state"].encode(), state.encode()):
                raise LoginError("That address is from an earlier try. Copy the newest one.")
            self._login = None  # a code works once
            known = login["client"]
            if known and client and client != known:
                raise LoginError("That did not work. Start again.")
            client = known or client
            if not _CLIENT.fullmatch(client) or client == FIRST_TIME:
                raise LoginError("That address is not complete. Start again, and copy all of it.")
            answer, who = self._exchange(code, client, login)
            if self._data.get("who") and self._data["who"] != who:
                if self.connected:
                    raise LoginError("That is another ChatGPT account. Disconnect this one first.")
                self._save({"host": self._data["host"]})
                raise LoginError("That is another ChatGPT account than last time. Start again.")
            known_now = {"host": self._data["host"], "client": client, "who": who}
            if MAY_CHAT not in str(answer.get("scope", "")).split():
                self._save({**known_now, "declined": True})
                raise LoginError("ChatGPT may not use your plan for Yamper yet. Allow it there.")
            self._keep(answer, known_now)
            self._models_at = None

    def _exchange(
        self, code: str, client: str, login: dict[str, Any]
    ) -> tuple[dict[str, Any], str]:
        form = {
            "grant_type": "authorization_code",
            "client_id": client,
            "code": code,
            "code_verifier": login["verifier"],
            "redirect_uri": BACK,
            "resource": RESOURCE,
        }
        try:
            answer = self._request(self._address("token"), form)
            keys = self._request(f"{config.CHATGPT_LOGIN_URL}/.well-known/jwks.json").get("keys")
            identity = str(answer["id_token"])
            who = read_identity(identity, keys or [], client, login["nonce"], self._now())
            if not answer.get("access_token") or not answer.get("refresh_token"):
                raise ValueError("no tokens")
        except (OSError, RefusedError, ValueError, KeyError, TypeError, AttributeError) as exc:
            code = exc.code if isinstance(exc, RefusedError) else ""
            print(f"ChatGPT login failed: {type(exc).__name__} {code}".rstrip())
            raise LoginError("ChatGPT did not accept the login. Start again.") from None
        return answer, who

    @staticmethod
    def _address(what: str) -> str:
        return f"{config.CHATGPT_LOGIN_URL}/api/accounts/oauth/{what}"

    def _save(self, data: dict[str, Any]) -> None:
        """Also goes on when the disk is full: then the login works until the next start."""
        self._data = data
        self._store.save(data)

    def _keep(self, answer: dict[str, Any], rest: dict[str, Any]) -> None:
        now = self._now()
        self._save(
            {
                **rest,
                "access_token": str(answer["access_token"]),
                "refresh_token": str(answer["refresh_token"]),
                "since": now,
                "until": now + float(answer.get("expires_in") or 3600),
            }
        )

    # --- Staying logged in ---

    def token(self, *, fresh: bool = False) -> str:
        """The key for the next question. Asks for a new one when it is almost over."""
        with self._lock:
            if not self.connected:
                raise ServiceError(errors.AUTH, "chatgpt")
            now, since, until = self._now(), self._data["since"], self._data["until"]
            # Without a clock of its own, a Pi can think that it is long ago.
            if fresh or not since - CLOCK_ERROR <= now < until - EARLY:
                try:
                    self._renew()
                except (OSError, RefusedError, ValueError, KeyError, TypeError) as exc:
                    if isinstance(exc, RefusedError) and exc.code in OVER:
                        self._save({k: self._data[k] for k in ("host", "client", "who")})
                        raise ServiceError(errors.AUTH, "chatgpt", exc.code) from None
                    if fresh or not since <= now < until:
                        raise errors.classify(exc, "chatgpt") from None
            return str(self._data["access_token"])

    def _renew(self) -> None:
        answer = self._request(
            self._address("token"),
            {
                "grant_type": "refresh_token",
                "client_id": self._data["client"],
                "refresh_token": self._data["refresh_token"],
                "resource": RESOURCE,
            },
        )
        # OpenAI always sends a new refresh token, and the old one stops working.
        answer.setdefault("refresh_token", self._data["refresh_token"])
        self._keep(answer, {k: self._data[k] for k in ("host", "client", "who")})

    def refresh(self) -> None:
        """Keep an unused login alive, and see which models there are. Never raises."""
        if not self.connected:
            return
        with self._reading:
            at = self._monotonic()
            if self._models_at is None or at - self._models_at >= MODELS_SECONDS:
                self._models_at = at
                self._read_models()

    def _read_models(self) -> None:
        try:
            token = self.token(fresh=self._now() - self._data["since"] > KEEP_ALIVE)
            found = self._request(f"{config.CHATGPT_URL}/models", token=token).get("models")
            self.models = [
                [m["slug"][:60], str(m.get("display_name") or m["slug"])[:40]]
                for m in (found if isinstance(found, list) else [])
                if isinstance(m, dict) and m.get("visibility") == "list" and m.get("slug")
            ][:MAX_MODELS]
        except (OSError, RefusedError, ServiceError, ValueError, KeyError, TypeError) as exc:
            self._models_at = None
            print(f"could not read the ChatGPT models: {type(exc).__name__}")

    def model(self, wanted: str, *, quick: bool = False) -> str:
        """The chosen model while it still exists, or else the first one that ChatGPT lists.

        ``quick`` prefers a light one, when the owner did not choose. A hard question still
        reaches the first one, because the light one can hand it over.
        """
        if not self.models:
            self.refresh()
        if not self.connected:
            raise ServiceError(errors.AUTH, "chatgpt")
        names = [slug for slug, _ in self.models]
        if wanted in names or (wanted and not names):
            return wanted
        if not names:
            raise ServiceError(errors.UNAVAILABLE, "chatgpt", "no models")
        light = (name for name in names if _LIGHT.search(name))
        return next(light, names[0]) if quick else names[0]

    # --- Logging out ---

    def disconnect(self) -> bool:
        """Log out. Tells whether OpenAI confirmed it; here the login is gone either way."""
        with self._lock:
            data, self._login, self.models, self._models_at = self._data, None, [], None
            self._save({k: data[k] for k in ("host", "client", "who") if k in data})
        return self._revoke(data)

    def forget(self) -> None:
        """For the next owner: nothing stays, not even which account it was."""
        with self._lock:
            data, self._data, self._use = self._data, {}, {}
            self._use_store.delete()
            self._login, self.models, self._models_at = None, [], None
            self._store.delete()
        threading.Thread(target=self._revoke, args=(data,), name="logout", daemon=True).start()

    def _revoke(self, data: dict[str, Any]) -> bool:
        if not data.get("refresh_token"):
            return True
        form = {
            "token": data["refresh_token"],
            "token_type_hint": "refresh_token",
            "client_id": data["client"],
        }
        for _ in range(2):
            try:
                self._request(self._address("revoke"), form)
                return True
            except (OSError, RefusedError, ValueError) as exc:
                print(f"could not log out at ChatGPT: {type(exc).__name__}")
        return False
