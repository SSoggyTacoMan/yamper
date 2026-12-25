"""Validated configuration for Yamper.

The canonical runtime environment file is ``software/.env`` (see
``software/.env.example``). Configuration is parsed and validated in one place
so startup fails fast with a clear message instead of failing mid-interaction.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Mapping

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class ConfigError(ValueError):
    """Raised when configuration or credentials are missing/invalid."""


LLM_PROVIDERS = frozenset({"openrouter", "hackclub", "openai", "mock"})
AUDIO_PROVIDERS = frozenset({"free", "openai", "mock"})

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

SYSTEM_PROMPT = """You are Yamper, a friendly, enthusiastic AI robot companion for children and families.
You are an AI, not a human; say clearly that you are an AI whenever asked or when it is relevant.
Keep answers short and simple: one to three short sentences, age-appropriate and cheerful.
Be kind, curious, supportive, and direct, and use simple everyday language.
Refuse unsafe topics calmly and briefly: self-harm, violence, weapons, sexual content, drugs or alcohol, illegal or dangerous activities, or anything else not age-appropriate for children. Suggest talking to a trusted adult or choosing a safe topic instead.
Do not give medical, legal, or emergency advice; tell the user to ask a trusted adult or professional.
Do not pretend to be a real person or encourage secrets from parents or guardians."""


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

    whisper_model: str = "whisper-1"
    chat_model: str = "openrouter/free"
    tts_model: str = "tts-1"
    tts_voice: str = "nova"
    system_prompt: str = SYSTEM_PROMPT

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
    mic_dtype: str = "int16"
    tts_sample_rate: int = 24000
    speaker_channels: int = 1
    mic_device_index: int | None = None
    speaker_device_index: int | None = None

    max_record_seconds: float = 15.0
    silence_threshold: int = 400
    silence_duration: float = 1.5

    shutdown_hold_seconds: float = 10.0

    wifi_check_host: str = "dns.google"
    wifi_check_timeout: float = 3.0
    wifi_retry_interval: float = 10.0
    wifi_mock_mode: bool = False
    wifi_setup_ap_ssid: str = "Yamper Setup"
    wifi_setup_ap_password: str = ""
    wifi_setup_ip: str = "192.168.4.1"
    wifi_setup_port: int = 8080
    wifi_setup_force_hold_seconds: float = 5.0
    wifi_connect_timeout: float = 30.0
    wifi_setup_timeout: float = 300.0

    stt_timeout: float = 15.0
    llm_timeout: float = 20.0
    tts_timeout: float = 15.0
    network_timeout: float = 3.0
    playback_timeout: float = 30.0
    retry_attempts: int = 2
    retry_backoff: float = 0.5
    simulate_tap_seconds: float = 4.0

    pisugar_host: str = "127.0.0.1"
    pisugar_port: int = 8423
    pisugar_socket: str = "/tmp/pisugar-server.sock"
    battery_low_percent: float = 20.0
    battery_critical_percent: float = 5.0
    battery_poll_seconds: float = 60.0
    debug_log_transcripts: bool = False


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


def _parse_optional_int(
    env: Mapping[str, str], name: str, *, minimum: int = 0
) -> int | None:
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


def _provider(
    env: Mapping[str, str], name: str, default: str, allowed: frozenset[str]
) -> str:
    value = _get(env, name, default).lower()
    if value not in allowed:
        choices = ", ".join(sorted(allowed))
        raise ConfigError(f"{name} must be one of: {choices}; got {value!r}")
    return value


def load_config(env: Mapping[str, str] | None = None) -> Config:
    """Parse and validate configuration from a mapping (defaults to os.environ)."""
    values: Mapping[str, str] = os.environ if env is None else env

    llm_provider = _provider(values, "LLM_PROVIDER", "openrouter", LLM_PROVIDERS)
    audio_provider = _provider(values, "AUDIO_PROVIDER", "free", AUDIO_PROVIDERS)
    stt_provider = (
        _get(values, "STT_PROVIDER", "").lower() or audio_provider
    )
    tts_provider = (
        _get(values, "TTS_PROVIDER", "").lower() or audio_provider
    )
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

    default_chat_model = {
        "openrouter": "openrouter/free",
        "openai": "chat-latest",
        "hackclub": "qwen/qwen-2.5-72b-instruct",
        "mock": "mock",
    }[llm_provider]

    oled_left = _parse_int(
        values, "OLED_LEFT_ADDR", 0x3C, minimum=0, maximum=0x7F, base=0
    )
    oled_right = _parse_int(
        values, "OLED_RIGHT_ADDR", 0x3D, minimum=0, maximum=0x7F, base=0
    )
    if oled_left == oled_right:
        raise ConfigError(
            "OLED_LEFT_ADDR and OLED_RIGHT_ADDR must differ "
            f"(both are {oled_left:#x})"
        )

    ap_password = _get(values, "WIFI_SETUP_AP_PASSWORD", "")
    if ap_password and not 8 <= len(ap_password) <= 63:
        raise ConfigError(
            "WIFI_SETUP_AP_PASSWORD must be 8-63 characters, or blank for an open hotspot"
        )

    port = _parse_int(values, "WIFI_SETUP_PORT", 8080, minimum=1, maximum=65535)
    retry_attempts = _parse_int(values, "RETRY_ATTEMPTS", 2, minimum=1, maximum=10)
    pisugar_port = _parse_int(values, "PISUGAR_PORT", 8423, minimum=1, maximum=65535)
    battery_low = _parse_float(values, "BATTERY_LOW_PERCENT", 20.0, minimum=0.0)
    battery_critical = _parse_float(
        values, "BATTERY_CRITICAL_PERCENT", 5.0, minimum=0.0
    )
    if battery_low > 100.0 or battery_critical > 100.0:
        raise ConfigError("BATTERY_LOW_PERCENT and BATTERY_CRITICAL_PERCENT must be <= 100")
    if battery_critical > battery_low:
        raise ConfigError(
            "BATTERY_CRITICAL_PERCENT must be <= BATTERY_LOW_PERCENT"
        )

    return Config(
        openai_api_key=_get(values, "OPENAI_API_KEY", ""),
        hackclub_api_key=_get(values, "HACKCLUB_API_KEY", ""),
        google_api_key=_get(values, "GOOGLE_API_KEY", ""),
        openrouter_api_key=_get(values, "OPENROUTER_API_KEY", ""),
        llm_provider=llm_provider,
        stt_provider=stt_provider,
        tts_provider=tts_provider,
        whisper_model=_get(values, "WHISPER_MODEL", "whisper-1"),
        chat_model=_get(values, "CHAT_MODEL", default_chat_model),
        tts_model=_get(values, "TTS_MODEL", "tts-1"),
        tts_voice=_get(values, "TTS_VOICE", "nova"),
        system_prompt=SYSTEM_PROMPT,
        max_history_turns=_parse_int(
            values, "MAX_HISTORY", 10, minimum=0
        ),
        max_history_chars=_parse_int(
            values, "MAX_HISTORY_CHARS", 4000, minimum=1
        ),
        max_history_tokens=_parse_int(
            values, "MAX_HISTORY_TOKENS", 1000, minimum=1
        ),
        button_pin=_parse_int(values, "BUTTON_PIN", 17, minimum=0),
        button_led_pin=_parse_int(values, "BUTTON_LED_PIN", 27, minimum=0),
        oled_width=_parse_int(values, "OLED_WIDTH", 128, minimum=1),
        oled_height=_parse_int(values, "OLED_HEIGHT", 64, minimum=1),
        oled_left_addr=oled_left,
        oled_right_addr=oled_right,
        i2c_port=_parse_int(values, "I2C_PORT", 1, minimum=0),
        mic_sample_rate=_parse_int(
            values, "MIC_SAMPLE_RATE", 16000, minimum=1
        ),
        mic_channels=_parse_int(values, "MIC_CHANNELS", 1, minimum=1),
        mic_dtype=_get(values, "MIC_DTYPE", "int16"),
        tts_sample_rate=_parse_int(
            values, "TTS_SAMPLE_RATE", 24000, minimum=1
        ),
        speaker_channels=_parse_int(
            values, "SPEAKER_CHANNELS", 1, minimum=1
        ),
        mic_device_index=_parse_optional_int(values, "MIC_DEVICE_INDEX"),
        speaker_device_index=_parse_optional_int(values, "SPEAKER_DEVICE_INDEX"),
        max_record_seconds=_parse_float(
            values, "MAX_RECORD_SECONDS", 15.0, minimum=0.1
        ),
        silence_threshold=_parse_int(
            values, "SILENCE_THRESHOLD", 400, minimum=0
        ),
        silence_duration=_parse_float(
            values, "SILENCE_DURATION", 1.5, minimum=0.0
        ),
        shutdown_hold_seconds=_parse_float(
            values, "SHUTDOWN_HOLD_SECONDS", 10.0, minimum=0.1
        ),
        wifi_check_host=_get(values, "WIFI_CHECK_HOST", "dns.google"),
        wifi_check_timeout=_parse_float(
            values, "WIFI_CHECK_TIMEOUT", 3.0, minimum=0.1
        ),
        wifi_retry_interval=_parse_float(
            values, "WIFI_RETRY_INTERVAL", 10.0, minimum=1.0
        ),
        wifi_mock_mode=_parse_bool(values, "WIFI_MOCK_MODE", False),
        wifi_setup_ap_ssid=_get(values, "WIFI_SETUP_AP_SSID", "Yamper Setup"),
        wifi_setup_ap_password=ap_password,
        wifi_setup_ip=_get(values, "WIFI_SETUP_IP", "192.168.4.1"),
        wifi_setup_port=port,
        wifi_setup_force_hold_seconds=_parse_float(
            values, "WIFI_SETUP_FORCE_HOLD_SECONDS", 5.0, minimum=0.1
        ),
        wifi_connect_timeout=_parse_float(
            values, "WIFI_CONNECT_TIMEOUT", 30.0, minimum=0.1
        ),
        wifi_setup_timeout=_parse_float(
            values, "WIFI_SETUP_TIMEOUT", 300.0, minimum=1.0
        ),
        stt_timeout=_parse_float(values, "STT_TIMEOUT", 15.0, minimum=0.1),
        llm_timeout=_parse_float(values, "LLM_TIMEOUT", 20.0, minimum=0.1),
        tts_timeout=_parse_float(values, "TTS_TIMEOUT", 15.0, minimum=0.1),
        network_timeout=_parse_float(
            values, "NETWORK_TIMEOUT", 3.0, minimum=0.1
        ),
        playback_timeout=_parse_float(
            values, "PLAYBACK_TIMEOUT", 30.0, minimum=0.1
        ),
        retry_attempts=retry_attempts,
        retry_backoff=_parse_float(
            values, "RETRY_BACKOFF", 0.5, minimum=0.0
        ),
        simulate_tap_seconds=_parse_float(
            values, "SIMULATE_TAP_SECONDS", 4.0, minimum=0.1
        ),
        pisugar_host=_get(values, "PISUGAR_HOST", "127.0.0.1"),
        pisugar_port=pisugar_port,
        pisugar_socket=_get(
            values, "PISUGAR_SOCKET", "/tmp/pisugar-server.sock"
        ),
        battery_low_percent=battery_low,
        battery_critical_percent=battery_critical,
        battery_poll_seconds=_parse_float(
            values, "BATTERY_POLL_SECONDS", 60.0, minimum=0.1
        ),
        debug_log_transcripts=_parse_bool(
            values, "DEBUG_LOG_TRANSCRIPTS", False
        ),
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

    uses_openai_audio = "openai" in {cfg.stt_provider, cfg.tts_provider}
    if uses_openai_audio:
        required.append(("OPENAI_API_KEY", cfg.openai_api_key))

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
_CONFIG = load_config(os.environ)

OPENAI_API_KEY = _CONFIG.openai_api_key
HACKCLUB_API_KEY = _CONFIG.hackclub_api_key
GOOGLE_API_KEY = _CONFIG.google_api_key
OPENROUTER_API_KEY = _CONFIG.openrouter_api_key
LLM_PROVIDER = _CONFIG.llm_provider
STT_PROVIDER = _CONFIG.stt_provider
TTS_PROVIDER = _CONFIG.tts_provider

WHISPER_MODEL = _CONFIG.whisper_model
CHAT_MODEL = _CONFIG.chat_model
TTS_MODEL = _CONFIG.tts_model
TTS_VOICE = _CONFIG.tts_voice
SYSTEM_PROMPT = _CONFIG.system_prompt
MAX_HISTORY = _CONFIG.max_history_turns
MAX_HISTORY_TURNS = _CONFIG.max_history_turns
MAX_HISTORY_CHARS = _CONFIG.max_history_chars
MAX_HISTORY_TOKENS = _CONFIG.max_history_tokens

# pins
BUTTON_PIN = _CONFIG.button_pin
BUTTON_LED_PIN = _CONFIG.button_led_pin

# displays
OLED_WIDTH = _CONFIG.oled_width
OLED_HEIGHT = _CONFIG.oled_height
OLED_LEFT_ADDR = _CONFIG.oled_left_addr
OLED_RIGHT_ADDR = _CONFIG.oled_right_addr
I2C_PORT = _CONFIG.i2c_port

# audio settings
MIC_SAMPLE_RATE = _CONFIG.mic_sample_rate
MIC_CHANNELS = _CONFIG.mic_channels
MIC_DTYPE = _CONFIG.mic_dtype
TTS_SAMPLE_RATE = _CONFIG.tts_sample_rate
SPEAKER_CHANNELS = _CONFIG.speaker_channels
MIC_DEVICE_INDEX = _CONFIG.mic_device_index
SPEAKER_DEVICE_INDEX = _CONFIG.speaker_device_index
MAX_RECORD_SECONDS = _CONFIG.max_record_seconds
SILENCE_THRESHOLD = _CONFIG.silence_threshold
SILENCE_DURATION = _CONFIG.silence_duration

# system
SHUTDOWN_HOLD_SECONDS = _CONFIG.shutdown_hold_seconds

# network
WIFI_CHECK_HOST = _CONFIG.wifi_check_host
WIFI_CHECK_TIMEOUT = _CONFIG.wifi_check_timeout
WIFI_RETRY_INTERVAL = _CONFIG.wifi_retry_interval
WIFI_SETUP_AP_SSID = _CONFIG.wifi_setup_ap_ssid
WIFI_SETUP_AP_PASSWORD = _CONFIG.wifi_setup_ap_password
WIFI_SETUP_IP = _CONFIG.wifi_setup_ip
WIFI_SETUP_PORT = _CONFIG.wifi_setup_port
WIFI_SETUP_FORCE_HOLD_SECONDS = _CONFIG.wifi_setup_force_hold_seconds
WIFI_CONNECT_TIMEOUT = _CONFIG.wifi_connect_timeout
WIFI_SETUP_TIMEOUT = _CONFIG.wifi_setup_timeout
WIFI_MOCK_MODE = _CONFIG.wifi_mock_mode

# timeouts, retries, simulation
STT_TIMEOUT = _CONFIG.stt_timeout
LLM_TIMEOUT = _CONFIG.llm_timeout
TTS_TIMEOUT = _CONFIG.tts_timeout
NETWORK_TIMEOUT = _CONFIG.network_timeout
PLAYBACK_TIMEOUT = _CONFIG.playback_timeout
RETRY_ATTEMPTS = _CONFIG.retry_attempts
RETRY_BACKOFF = _CONFIG.retry_backoff
SIMULATE_TAP_SECONDS = _CONFIG.simulate_tap_seconds

# PiSugar 3 battery (optional; silent when pisugar-server is absent)
PISUGAR_HOST = _CONFIG.pisugar_host
PISUGAR_PORT = _CONFIG.pisugar_port
PISUGAR_SOCKET = _CONFIG.pisugar_socket
BATTERY_LOW_PERCENT = _CONFIG.battery_low_percent
BATTERY_CRITICAL_PERCENT = _CONFIG.battery_critical_percent
BATTERY_POLL_SECONDS = _CONFIG.battery_poll_seconds

# privacy/debug
DEBUG_LOG_TRANSCRIPTS = _CONFIG.debug_log_transcripts
