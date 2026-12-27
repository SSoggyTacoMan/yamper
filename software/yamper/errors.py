"""One vocabulary for everything that can go wrong with an online service.

Each kind has its own spoken line and eyes, and decides whether a retry can help.
The spoken lines are fixed sentences, so they can be cached and work offline.
"""

from __future__ import annotations

OFFLINE = "offline"
NO_KEY = "no_key"
AUTH = "auth"
RATE_LIMIT = "rate_limit"
TIMEOUT = "timeout"
UNAVAILABLE = "unavailable"
BAD_REQUEST = "bad_request"
NO_SPEECH = "no_speech"
EMPTY = "empty"
LIMIT = "limit"
PLAN = "plan"  # ChatGPT says that the plan, or its part for Yamper, is used up
NOT_ALLOWED = "not_allowed"

SPOKEN = {
    OFFLINE: "I can't reach the internet right now.",
    NO_KEY: "I need a brain before I can chat. You can connect one on my website.",
    AUTH: "I can't log in to my brain any more. Please connect it again on my website.",
    RATE_LIMIT: "I've been talking too much. Let's try again in a minute.",
    TIMEOUT: "That took too long. Please try again.",
    UNAVAILABLE: "My brain is taking a break. Please try again soon.",
    BAD_REQUEST: "Something in my settings is wrong. Please choose another brain on my website.",
    NO_SPEECH: "I didn't hear anything.",
    EMPTY: "I lost my words. Please ask me again.",
    LIMIT: "I used up my chatting money for this month. Timers and alarms still work.",
    PLAN: "I reached the limit of your ChatGPT plan. My website shows where to look.",
    NOT_ALLOWED: "ChatGPT won't let me use this plan. Please choose another brain on my website.",
}

EYES = {
    OFFLINE: "wifi_error",
    NO_KEY: "setup_needed",
    AUTH: "setup_needed",
    NOT_ALLOWED: "setup_needed",
}

# A second try only helps when the cause is likely gone a moment later. Repeating a
# timeout doubles a wait that was already too long, and repeating the rest cannot work.
RETRYABLE = frozenset({OFFLINE, UNAVAILABLE, EMPTY})

# How long to leave a provider alone after it failed in this way, in seconds.
COOLDOWN = {
    **{AUTH: 600.0, BAD_REQUEST: 600.0, NOT_ALLOWED: 600.0},
    **{PLAN: 60.0, RATE_LIMIT: 60.0, UNAVAILABLE: 20.0, TIMEOUT: 20.0},
}


class ServiceError(Exception):
    """A provider failed. ``kind`` is one of the constants in this module."""

    def __init__(self, kind: str, service: str, detail: str = "", retry_after: float = 0.0):
        super().__init__(service, kind, detail)
        self.detail = detail
        self.kind = kind
        self.service = service
        self.retry_after = retry_after

    def __str__(self) -> str:
        return f"{self.service}: {self.kind}" + (f" ({self.detail})" if self.detail else "")

    @property
    def spoken(self) -> str:
        return SPOKEN[self.kind]

    @property
    def eyes(self) -> str:
        return EYES.get(self.kind, "error")

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE


def _status(exc: BaseException) -> int | None:
    for source in (exc, getattr(exc, "response", None), getattr(exc, "rsp", None)):
        for name in ("status_code", "code", "status"):
            value = getattr(source, name, None)
            if isinstance(value, int) and 100 <= value <= 599:
                return value
    return None


def _retry_after(exc: BaseException) -> float:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    try:
        return min(max(float(headers["retry-after"]), 0.0), 3600.0)  # type: ignore[index]
    except (KeyError, TypeError, ValueError):
        return 0.0


def _kind(exc: BaseException) -> str:
    status = _status(exc)
    if status in (401, 403):
        return AUTH
    if status in (402, 429):
        return RATE_LIMIT
    if status == 408 or status == 504:
        return TIMEOUT
    if status is not None and status >= 500:
        return UNAVAILABLE
    if status is not None and status >= 400:
        return BAD_REQUEST

    names = " ".join(cls.__name__ for cls in type(exc).__mro__).lower()
    text = str(exc).lower()
    if "timeout" in names or "timed out" in text:
        return TIMEOUT
    if "forbidden" in text or "unauthorized" in text:
        return AUTH
    if "too many requests" in text:
        return RATE_LIMIT
    if isinstance(exc, OSError) or "connection" in names or "connection" in text:
        return OFFLINE
    return UNAVAILABLE


def classify(exc: BaseException, service: str) -> ServiceError:
    """Translate any provider exception. The detail never contains the message,
    because provider messages can repeat the prompt or part of a key."""
    if isinstance(exc, ServiceError):
        return exc
    status = _status(exc)
    detail = type(exc).__name__ + (f" {status}" if status else "")
    return ServiceError(_kind(exc), service, detail, _retry_after(exc))
