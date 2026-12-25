"""Optional Sentry error, trace and log reporting for Yamper."""

from __future__ import annotations

import os

try:
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
    from sentry_sdk.integrations.stdlib import StdlibIntegration
except ImportError:  # optional in test/CI environments without the dependency
    sentry_sdk = None  # type: ignore[assignment]
    LoggingIntegration = None  # type: ignore[assignment,misc]
    StdlibIntegration = None  # type: ignore[assignment,misc]


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if not 0.0 <= value <= 1.0:
        return default
    return value


def init_sentry() -> bool:
    """Initialize Sentry from SENTRY_* environment variables when configured.

    Conversations and credentials must never leave the device this way: the SDK
    collects LLM prompts/replies and stack variables unless told not to, and its
    stdlib integration records subprocess arguments (nmcli gets the WiFi password).
    """
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn or sentry_sdk is None:
        return False

    environment = os.getenv("SENTRY_ENVIRONMENT", "").strip() or "production"
    local = environment.lower() in {"development", "dev", "local", "test"}
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=os.getenv("SENTRY_RELEASE", "").strip() or None,
        data_collection={
            "user_info": False,
            "gen_ai": {"inputs": False, "outputs": False},
            "http_bodies": [],
            "stack_frame_variables": False,
        },
        traces_sample_rate=_env_float("SENTRY_TRACES_SAMPLE_RATE", 1.0 if local else 0.1),
        integrations=[LoggingIntegration()],
        disabled_integrations=[StdlibIntegration],
    )
    return True
