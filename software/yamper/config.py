"""Validated configuration for Yamper.

The canonical runtime environment file is ``software/.env`` (see
``software/.env.example``). Configuration is parsed and validated in one place
so startup fails fast with a clear message instead of failing mid-interaction.
"""

from __future__ import annotations

import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from .state import JsonFile, state_dir

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class ConfigError(ValueError):
    """Raised when configuration or credentials are missing/invalid."""


LLM_PROVIDERS = frozenset({"openrouter", "hackclub", "openai", "mock"})
AUDIO_PROVIDERS = frozenset({"free", "openai", "openrouter", "mock"})
TALK_MODES = frozenset({"auto", "hold", "toggle"})
WAKE_WORDS = frozenset(
    {"off", "hey yamper", "hey jarvis", "okay nabu", "hey mycroft", "alexa", "custom"}
)

DEFAULT_CHAT_MODELS = {
    "openrouter": "openrouter/free",
    "openai": "chat-latest",
    "hackclub": "qwen/qwen-2.5-72b-instruct",
    "mock": "mock",
}
# What the owner can choose on the website. The names and prices there are the same.
BRAINS = {
    "everyday": "anthropic/claude-haiku-5.5",
    "smart": "anthropic/claude-sonnet-5.6",
    "free": "openrouter/free",
}
CHATGPT = "chatgpt"  # the other choice: the plan that the owner already has
DEFAULT_STT_MODELS = {
    "openai": "gpt-transcribe",
    "openrouter": "openai/whisper-large-v3-turbo",
}
# OpenAI shuts its speech endpoint down on 2027-01-06; see docs/SOFTWARE_SETUP.md.
DEFAULT_TTS_MODELS = {"openai": "gpt-4o-mini-tts", "openrouter": "elevenlabs/eleven-v4-turbo"}
DEFAULT_TTS_VOICES = {"openai": "nova", "openrouter": "jessica"}
LOW_COST_TTS_MODEL = "hexgrad/kokoro-82m"  # sounds flatter, for a fortieth of the price

_MODEL_NAME = re.compile(r"[\w.:~/-]+")

_PLACEHOLDER_VALUES = frozenset(
    {
        "",
        "sk-your-key-here",
        "sk-hc-your-key-here",
        "sk-or-your-key-here",
        "sk-hc-...",
        "aiza-your-key-here",
        "your-key-here",
        "placeholder",
        "changeme",
        "change-me",
        "none",
        "null",
    }
)


def is_placeholder_secret(value: str | None) -> bool:
    """Return True for empty keys and values copied from the example file."""
    normalized = (value or "").strip()
    if normalized.lower() in _PLACEHOLDER_VALUES:
        return True
    lowered = normalized.lower()
    return (
        "your-key-here" in lowered
        or lowered.endswith("...")
        or (lowered.startswith("<") and lowered.endswith(">"))
    )


@dataclass(frozen=True)
class Config:
    openai_api_key: str = ""
    hackclub_api_key: str = ""
    google_api_key: str = ""
    openrouter_api_key: str = ""

    llm_provider: str = "openrouter"
    stt_provider: str = "free"
    tts_provider: str = "free"

    stt_model: str = ""
    chat_model: str = ""  # empty: the chosen brain, or the default of the provider
    brain: str = "free"  # logging in on the website chooses "everyday"
    monthly_limit: float = 5.0
    openrouter_url: str = "https://openrouter.ai"
    chatgpt_login_url: str = "https://auth.openai.com"
    chatgpt_url: str = "https://api.openai.com/v1"
    tts_model: str = ""
    tts_voice: str = ""
    tts_pcm_rate: int = 24000

    robot_name: str = "Yamper"
    owner_name: str = ""
    timezone: str = ""
    talk_mode: str = "auto"
    tap_seconds: float = 0.35
    wake_word: str = "off"
    follow_up_seconds: float = 8.0
    max_follow_ups: int = 6
    conversation_timeout: float = 300.0
    volume: int = 70
    brightness: int = 80
    speech_rate: float = 1.0
    sounds: bool = True
    led_effects: bool = True
    learn_from_chat: bool = True

    idle_dim_seconds: float = 60.0
    idle_sleep_seconds: float = 300.0
    idle_shutdown_minutes: float = 0.0

    max_history_turns: int = 10
    max_history_chars: int = 4000
    max_history_tokens: int = 1000

    button_pin: int = 17
    button_led_pin: int = 27

    oled_width: int = 128
    oled_height: int = 64
    oled_left_addr: int = 0x3C
    oled_right_addr: int = 0x3D
    i2c_port: int = 1

    mic_sample_rate: int = 16000
    mic_channels: int = 1
    mic_device_index: int | None = None
    speaker_device_index: int | None = None

    max_record_seconds: float = 15.0
    silence_threshold: int = 400
    silence_duration: float = 1.2
    speech_wait_seconds: float = 6.0

    shutdown_hold_seconds: float = 10.0

    wifi_check_host: str = "dns.google"
    wifi_check_timeout: float = 3.0
    wifi_retry_interval: float = 10.0
    wifi_setup_ap_ssid: str = "Yamper Setup"
    wifi_setup_ap_password: str = ""
    wifi_setup_ip: str = "192.168.4.1"
    wifi_setup_force_hold_seconds: float = 5.0
    wifi_connect_timeout: float = 30.0
    wifi_setup_timeout: float = 300.0
    wifi_setup_after: float = 300.0

    portal_port: int = 8080
    site_url: str = "https://yamper.ssoggy.com"

    update_remote: str = "origin"

    stt_timeout: float = 15.0
    llm_timeout: float = 20.0
    tts_timeout: float = 15.0
    network_timeout: float = 3.0
    playback_timeout: float = 30.0
    retry_attempts: int = 2
    retry_backoff: float = 0.5

    pisugar_host: str = "127.0.0.1"
    pisugar_port: int = 8423
    pisugar_socket: str = "/tmp/pisugar-server.sock"
    battery_low_percent: float = 20.0
    battery_critical_percent: float = 5.0
    battery_poll_seconds: float = 15.0
    debug_log_transcripts: bool = False


# What the login on the website changes. Stored in the state directory, because
# the .env file belongs to the person with SSH access and is never rewritten.
SERVICE_NAMES = (
    "LLM_PROVIDER",
    "STT_PROVIDER",
    "TTS_PROVIDER",
    "CHAT_MODEL",
    "OPENROUTER_API_KEY",
    "HACKCLUB_API_KEY",
    "OPENAI_API_KEY",
    "GOOGLE_API_KEY",
)


def _services_file() -> JsonFile:
    return JsonFile(state_dir() / "services.json")


def service_choices() -> dict[str, str]:
    stored = _services_file().load()
    return {k: v for k, v in stored.items() if k in SERVICE_NAMES and isinstance(v, str) and v}


def environment() -> dict[str, str]:
    """The environment, with the login from the website on top."""
    return {**os.environ, **service_choices()}


def save_services(changes: Mapping[str, str]) -> None:
    """Store choices after checking that Yamper can still start with them.

    An empty value goes back to what ``.env`` says.
    """
    unknown = set(changes) - set(SERVICE_NAMES)
    if unknown:
        raise ConfigError(f"Unknown service setting: {', '.join(sorted(unknown))}")
    chosen = {**service_choices(), **{name: str(value).strip() for name, value in changes.items()}}
    chosen = {name: value for name, value in chosen.items() if value}
    if {"LLM_PROVIDER"} & set(changes) and "CHAT_MODEL" not in changes:
        chosen.pop("CHAT_MODEL", None)  # a model name only fits the provider it was made for
        if os.environ.get("CHAT_MODEL") and chosen.get("LLM_PROVIDER"):
            chosen["CHAT_MODEL"] = (
                BRAINS["everyday"]
                if chosen["LLM_PROVIDER"] == "openrouter"
                else DEFAULT_CHAT_MODELS.get(chosen["LLM_PROVIDER"], "")
            )
    load_config({**os.environ, **chosen})
    if not _services_file().save(dict(chosen)):
        raise ConfigError("Could not save. Is the memory card full?")
    reload()


def reset_services() -> None:
    _services_file().delete()
    reload()


def reload() -> None:
    """Use changed services at once, without a restart."""
    global _CONFIG
    _CONFIG = load_config()
    globals().update({field.name.upper(): getattr(_CONFIG, field.name) for field in fields(Config)})


def _get(env: Mapping[str, str], name: str, default: str) -> str:
    value = env.get(name)
    return default if value is None else value.strip()


def _parse_int(
    env: Mapping[str, str],
    name: str,
    default: int,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
    base: int = 10,
) -> int:
    raw = _get(env, name, "")
    if raw == "":
        return default
    try:
        value = int(raw, base)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if minimum is not None and value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{name} must be <= {maximum}, got {value}")
    return value


def _parse_optional_int(env: Mapping[str, str], name: str, *, minimum: int = 0) -> int | None:
    raw = _get(env, name, "")
    if raw == "":
        return None
    try:
        value = int(raw, 10)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer or blank, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    return value


def _parse_float(
    env: Mapping[str, str],
    name: str,
    default: float,
    *,
    minimum: float | None = None,
) -> float:
    raw = _get(env, name, "")
    if raw == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if not math.isfinite(value):
        raise ConfigError(f"{name} must be a number, got {raw!r}")
    if minimum is not None and value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    return value


def _parse_bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = _get(env, name, "").lower()
    if raw == "":
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{name} must be a boolean (true/false), got {raw!r}")


def _provider(env: Mapping[str, str], name: str, default: str, allowed: frozenset[str]) -> str:
    value = _get(env, name, default).lower()
    if value not in allowed:
        choices = ", ".join(sorted(allowed))
        raise ConfigError(f"{name} must be one of: {choices}; got {value!r}")
    return value


def _model(env: Mapping[str, str], name: str, default: str) -> str:
    value = _get(env, name, "")
    if value and not _MODEL_NAME.fullmatch(value):
        raise ConfigError(f"{name} is not a valid model name: {value!r}")
    return value or default


def _key(env: Mapping[str, str], name: str) -> str:
    """Keys are often pasted with quotes or line breaks around them."""
    return "".join(_get(env, name, "").strip("\"'").split())


def site_on_eyes(site: str = "") -> tuple[str, str]:
    """The address of the website in two parts, one for each eye."""
    name = (site or SITE_URL).split("://", 1)[-1]  # type: ignore[name-defined]  # noqa: F821
    first, dot, rest = name.partition(".")
    return first + dot, rest


def load_config(env: Mapping[str, str] | None = None) -> Config:
    """Parse and validate configuration from a mapping (defaults to os.environ)."""
    values: Mapping[str, str] = environment() if env is None else env

    llm_provider = _provider(values, "LLM_PROVIDER", "openrouter", LLM_PROVIDERS)
    audio_provider = _provider(values, "AUDIO_PROVIDER", "free", AUDIO_PROVIDERS)
    stt_provider = _get(values, "STT_PROVIDER", "").lower() or audio_provider
    tts_provider = _get(values, "TTS_PROVIDER", "").lower() or audio_provider
    if stt_provider not in AUDIO_PROVIDERS:
        raise ConfigError(
            f"STT_PROVIDER must be one of: {', '.join(sorted(AUDIO_PROVIDERS))}; "
            f"got {stt_provider!r}"
        )
    if tts_provider not in AUDIO_PROVIDERS:
        raise ConfigError(
            f"TTS_PROVIDER must be one of: {', '.join(sorted(AUDIO_PROVIDERS))}; "
            f"got {tts_provider!r}"
        )

    oled_left = _parse_int(values, "OLED_LEFT_ADDR", 0x3C, minimum=0, maximum=0x7F, base=0)
    oled_right = _parse_int(values, "OLED_RIGHT_ADDR", 0x3D, minimum=0, maximum=0x7F, base=0)
    if oled_left == oled_right:
        raise ConfigError(
            f"OLED_LEFT_ADDR and OLED_RIGHT_ADDR must differ (both are {oled_left:#x})"
        )

    ap_password = _get(values, "WIFI_SETUP_AP_PASSWORD", "")
    if ap_password and not 8 <= len(ap_password) <= 63:
        raise ConfigError(
            "WIFI_SETUP_AP_PASSWORD must be 8-63 characters, or blank for an open hotspot"
        )

    portal_port = _parse_int(
        values,
        "PORTAL_PORT",
        _parse_int(values, "WIFI_SETUP_PORT", 8080, minimum=1, maximum=65535),
        minimum=1,
        maximum=65535,
    )
    retry_attempts = _parse_int(values, "RETRY_ATTEMPTS", 2, minimum=1, maximum=10)
    pisugar_port = _parse_int(values, "PISUGAR_PORT", 8423, minimum=1, maximum=65535)
    battery_low = _parse_float(values, "BATTERY_LOW_PERCENT", 20.0, minimum=0.0)
    battery_critical = _parse_float(values, "BATTERY_CRITICAL_PERCENT", 5.0, minimum=0.0)
    if battery_low > 100.0 or battery_critical > 100.0:
        raise ConfigError("BATTERY_LOW_PERCENT and BATTERY_CRITICAL_PERCENT must be <= 100")
    if battery_critical > battery_low:
        raise ConfigError("BATTERY_CRITICAL_PERCENT must be <= BATTERY_LOW_PERCENT")

    return Config(
        openai_api_key=_key(values, "OPENAI_API_KEY"),
        hackclub_api_key=_key(values, "HACKCLUB_API_KEY"),
        google_api_key=_key(values, "GOOGLE_API_KEY"),
        openrouter_api_key=_key(values, "OPENROUTER_API_KEY"),
        llm_provider=llm_provider,
        stt_provider=stt_provider,
        tts_provider=tts_provider,
        stt_model=_model(values, "STT_MODEL", _model(values, "WHISPER_MODEL", "")),
        chat_model=_model(
            values,
            "CHAT_MODEL",
            "" if llm_provider == "openrouter" else DEFAULT_CHAT_MODELS[llm_provider],
        ),
        brain=_provider(values, "BRAIN", "free", frozenset(BRAINS)),
        monthly_limit=_parse_float(values, "MONTHLY_LIMIT", 5.0, minimum=1.0),
        openrouter_url=_get(values, "OPENROUTER_URL", "https://openrouter.ai").rstrip("/"),
        chatgpt_login_url=_get(values, "CHATGPT_LOGIN_URL", "https://auth.openai.com").rstrip("/"),
        chatgpt_url=_get(values, "CHATGPT_URL", "https://api.openai.com/v1").rstrip("/"),
        tts_model=_model(values, "TTS_MODEL", ""),
        tts_voice=_get(values, "TTS_VOICE", ""),
        tts_pcm_rate=_parse_int(values, "TTS_PCM_RATE", 24000, minimum=8000, maximum=48000),
        robot_name=_get(values, "ROBOT_NAME", "") or "Yamper",
        owner_name=_get(values, "OWNER_NAME", ""),
        timezone=_get(values, "TIMEZONE", ""),
        talk_mode=_provider(values, "TALK_MODE", "auto", TALK_MODES),
        tap_seconds=_parse_float(values, "TAP_SECONDS", 0.35, minimum=0.1),
        wake_word=_provider(values, "WAKE_WORD", "off", WAKE_WORDS),
        follow_up_seconds=_parse_float(values, "FOLLOW_UP_SECONDS", 8.0, minimum=0.0),
        max_follow_ups=_parse_int(values, "MAX_FOLLOW_UPS", 6, minimum=0),
        conversation_timeout=_parse_float(values, "CONVERSATION_TIMEOUT", 300.0, minimum=0.0),
        volume=_parse_int(values, "VOLUME", 70, minimum=0, maximum=100),
        brightness=_parse_int(values, "BRIGHTNESS", 80, minimum=1, maximum=100),
        speech_rate=_parse_float(values, "SPEECH_RATE", 1.0, minimum=0.5),
        sounds=_parse_bool(values, "SOUNDS", True),
        led_effects=_parse_bool(values, "LED_EFFECTS", True),
        learn_from_chat=_parse_bool(values, "LEARN_FROM_CHAT", True),
        idle_dim_seconds=_parse_float(values, "IDLE_DIM_SECONDS", 60.0, minimum=0.0),
        idle_sleep_seconds=_parse_float(values, "IDLE_SLEEP_SECONDS", 300.0, minimum=0.0),
        idle_shutdown_minutes=_parse_float(values, "IDLE_SHUTDOWN_MINUTES", 0.0, minimum=0.0),
        speech_wait_seconds=_parse_float(values, "SPEECH_WAIT_SECONDS", 6.0, minimum=1.0),
        wifi_setup_after=_parse_float(values, "WIFI_SETUP_AFTER", 300.0, minimum=10.0),
        portal_port=portal_port,
        site_url=_get(values, "YAMPER_SITE", "https://yamper.ssoggy.com").rstrip("/"),
        update_remote=_get(values, "UPDATE_REMOTE", "origin") or "origin",
        max_history_turns=_parse_int(values, "MAX_HISTORY", 10, minimum=0),
        max_history_chars=_parse_int(values, "MAX_HISTORY_CHARS", 4000, minimum=1),
        max_history_tokens=_parse_int(values, "MAX_HISTORY_TOKENS", 1000, minimum=1),
        button_pin=_parse_int(values, "BUTTON_PIN", 17, minimum=0),
        button_led_pin=_parse_int(values, "BUTTON_LED_PIN", 27, minimum=0),
        oled_width=_parse_int(values, "OLED_WIDTH", 128, minimum=1),
        oled_height=_parse_int(values, "OLED_HEIGHT", 64, minimum=1),
        oled_left_addr=oled_left,
        oled_right_addr=oled_right,
        i2c_port=_parse_int(values, "I2C_PORT", 1, minimum=0),
        mic_sample_rate=_parse_int(values, "MIC_SAMPLE_RATE", 16000, minimum=1),
        mic_channels=_parse_int(values, "MIC_CHANNELS", 1, minimum=1),
        mic_device_index=_parse_optional_int(values, "MIC_DEVICE_INDEX"),
        speaker_device_index=_parse_optional_int(values, "SPEAKER_DEVICE_INDEX"),
        max_record_seconds=_parse_float(values, "MAX_RECORD_SECONDS", 15.0, minimum=0.1),
        silence_threshold=_parse_int(values, "SILENCE_THRESHOLD", 400, minimum=0),
        silence_duration=_parse_float(values, "SILENCE_DURATION", 1.2, minimum=0.2),
        shutdown_hold_seconds=_parse_float(values, "SHUTDOWN_HOLD_SECONDS", 10.0, minimum=0.1),
        wifi_check_host=_get(values, "WIFI_CHECK_HOST", "dns.google"),
        wifi_check_timeout=_parse_float(values, "WIFI_CHECK_TIMEOUT", 3.0, minimum=0.1),
        wifi_retry_interval=_parse_float(values, "WIFI_RETRY_INTERVAL", 10.0, minimum=1.0),
        wifi_setup_ap_ssid=_get(values, "WIFI_SETUP_AP_SSID", "Yamper Setup"),
        wifi_setup_ap_password=ap_password,
        wifi_setup_ip=_get(values, "WIFI_SETUP_IP", "192.168.4.1"),
        wifi_setup_force_hold_seconds=_parse_float(
            values, "WIFI_SETUP_FORCE_HOLD_SECONDS", 5.0, minimum=0.1
        ),
        wifi_connect_timeout=_parse_float(values, "WIFI_CONNECT_TIMEOUT", 30.0, minimum=0.1),
        wifi_setup_timeout=_parse_float(values, "WIFI_SETUP_TIMEOUT", 300.0, minimum=1.0),
        stt_timeout=_parse_float(values, "STT_TIMEOUT", 15.0, minimum=0.1),
        llm_timeout=_parse_float(values, "LLM_TIMEOUT", 20.0, minimum=0.1),
        tts_timeout=_parse_float(values, "TTS_TIMEOUT", 15.0, minimum=0.1),
        network_timeout=_parse_float(values, "NETWORK_TIMEOUT", 3.0, minimum=0.1),
        playback_timeout=_parse_float(values, "PLAYBACK_TIMEOUT", 30.0, minimum=0.1),
        retry_attempts=retry_attempts,
        retry_backoff=_parse_float(values, "RETRY_BACKOFF", 0.5, minimum=0.0),
        pisugar_host=_get(values, "PISUGAR_HOST", "127.0.0.1"),
        pisugar_port=pisugar_port,
        pisugar_socket=_get(values, "PISUGAR_SOCKET", "/tmp/pisugar-server.sock"),
        battery_low_percent=battery_low,
        battery_critical_percent=battery_critical,
        battery_poll_seconds=_parse_float(values, "BATTERY_POLL_SECONDS", 15.0, minimum=0.1),
        debug_log_transcripts=_parse_bool(values, "DEBUG_LOG_TRANSCRIPTS", False),
    )


def validate_api_keys(cfg: Config) -> None:
    """Fail fast when the selected provider needs a missing/placeholder key."""
    required: list[tuple[str, str]] = []

    if cfg.llm_provider == "openrouter":
        required.append(("OPENROUTER_API_KEY", cfg.openrouter_api_key))
    elif cfg.llm_provider == "hackclub":
        required.append(("HACKCLUB_API_KEY", cfg.hackclub_api_key))
    elif cfg.llm_provider == "openai":
        required.append(("OPENAI_API_KEY", cfg.openai_api_key))

    audio_providers = {cfg.stt_provider, cfg.tts_provider}
    if "openai" in audio_providers:
        required.append(("OPENAI_API_KEY", cfg.openai_api_key))
    if "openrouter" in audio_providers:
        required.append(("OPENROUTER_API_KEY", cfg.openrouter_api_key))

    errors: list[str] = []
    seen: set[str] = set()
    for name, value in required:
        if name in seen:
            continue
        seen.add(name)
        if is_placeholder_secret(value):
            errors.append(
                f"{name} is missing or still set to a placeholder. "
                f"Set a real key in {ENV_FILE} (template: "
                f"{ENV_FILE.with_name('.env.example')})."
            )

    if errors:
        raise ConfigError(" ".join(errors))


# Load the canonical software/.env once at import. Missing keys are validated
# at startup by main so imports (tests, config inspection) stay side-effect free.
load_dotenv(ENV_FILE, override=False)
try:
    _CONFIG = load_config()
except ConfigError:
    # A stored choice must never keep Yamper from starting.
    _CONFIG = load_config(os.environ)

# Every field is also available as an upper-case constant, e.g. config.LLM_TIMEOUT.
globals().update({field.name.upper(): getattr(_CONFIG, field.name) for field in fields(Config)})
MAX_HISTORY = _CONFIG.max_history_turns


def __getattr__(name: str) -> Any:
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
