"""Self-test and diagnostics: what works, what does not, and a redacted support bundle.

Everything here can run without starting the robot. Checks that need hardware only run
when asked, so ``--doctor`` also works on a laptop. A support bundle never contains API
keys, WiFi passwords, transcripts, memory facts or the WiFi network name.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import __version__, config, power, resources
from .state import JsonFile, state_dir

NETWORK_PERMISSIONS = (
    "org.freedesktop.NetworkManager.network-control",
    "org.freedesktop.NetworkManager.settings.modify.system",
    "org.freedesktop.NetworkManager.wifi.scan",
    "org.freedesktop.NetworkManager.wifi.share.open",
    "org.freedesktop.NetworkManager.wifi.share.protected",
)
REQUIRED_MODULES = ("dotenv", "PIL", "numpy", "openai", "websockets", "cryptography")
OPTIONAL_MODULES = ("sounddevice", "sentry_sdk", "speech_recognition", "gtts")
_SECRET_KEY = re.compile(r"(password|api_?key|token|secret|dsn)$", re.I)


@dataclass
class Check:
    name: str
    status: str  # ok, warn, fail, skip
    detail: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def _check(name: str, status: str, detail: str) -> Check:
    return Check(name, status, detail)


def check_python() -> Check:
    version = sys.version_info
    if (version.major, version.minor) >= (3, 11):
        return _check("python", "ok", platform.python_version())
    return _check("python", "fail", f"Python 3.11+ is required (found {platform.python_version()})")


def _find(name: str) -> Any:
    if importlib.util.find_spec(name) is None:
        raise ImportError(name)
    return None


def check_dependencies(load: bool = True) -> Check:
    """``load`` really imports them; on the Pi that takes many seconds and much memory."""
    look = importlib.import_module if load else _find
    missing = []
    for name in REQUIRED_MODULES:
        try:
            look(name)
        except Exception:
            missing.append(name)
    if missing:
        return _check("dependencies", "fail", f"missing: {', '.join(missing)}")
    optional_missing = []
    for name in OPTIONAL_MODULES:
        try:
            look(name)
        except Exception:
            optional_missing.append(name)
    detail = "all required packages import"
    if optional_missing:
        detail += f" (optional missing: {', '.join(optional_missing)})"
    return _check("dependencies", "ok", detail)


def check_config_env_file(cfg: config.Config | None = None) -> Check:
    if config.ENV_FILE.is_file():
        return _check("environment file", "ok", str(config.ENV_FILE))
    return _check(
        "environment file",
        "warn",
        f"{config.ENV_FILE} is missing; the service preflight will skip the start",
    )


def check_config(env: dict[str, str] | None = None) -> tuple[config.Config | None, list[Check]]:
    checks: list[Check] = []
    try:
        cfg = config.load_config(env) if env is not None else config.load_config()
    except config.ConfigError as exc:
        return None, [_check("configuration", "fail", str(exc))]
    checks.append(
        _check(
            "configuration",
            "ok",
            f"LLM={cfg.llm_provider}, STT={cfg.stt_provider}, TTS={cfg.tts_provider}",
        )
    )
    checks.append(check_config_env_file(cfg))
    try:
        config.validate_api_keys(cfg)
    except config.ConfigError as exc:
        checks.append(_check("api keys", "fail", str(exc)))
    else:
        checks.append(_check("api keys", "ok", "keys for the selected providers are present"))
    return cfg, checks


def check_audio_tools(cfg: config.Config) -> Check:
    missing = []
    if cfg.tts_provider == "free" and shutil.which("ffmpeg") is None:
        missing.append("ffmpeg")
    if (
        cfg.stt_provider == "free"
        and sys.platform.startswith("linux")
        and shutil.which("flac") is None
    ):
        missing.append("flac")
    if missing:
        hint = f"missing programs: sudo apt install {' '.join(missing)}"
        return _check("audio tools", "fail", hint)
    notes = []
    if shutil.which("espeak-ng") is None:
        notes.append("espeak-ng not installed (offline fallback voice unavailable)")
    if shutil.which("ffmpeg") is None and cfg.tts_provider != "free":
        notes.append("ffmpeg not installed")
    if notes:
        return _check("audio tools", "warn", "; ".join(notes))
    return _check("audio tools", "ok", "ffmpeg and offline tools are installed")


def check_state_dir() -> Check:
    try:
        path = state_dir()
        probe = path / ".doctor"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        return _check("state directory", "fail", f"not writable: {type(exc).__name__}")
    return _check("state directory", "ok", str(path))


def check_resources() -> Check:
    snapshot = resources.snapshot()
    parts = [f"disk free {snapshot['disk_free_mb']} MB"]
    if snapshot.get("memory_free_mb") is not None:
        parts.append(f"memory free {snapshot['memory_free_mb']} MB")
    if snapshot.get("temperature") is not None:
        parts.append(f"CPU {snapshot['temperature']:.0f} C")
    parts.append(f"load {snapshot['load']}")
    if (snapshot.get("temperature") or 0) >= resources.HOT:
        return _check("resources", "warn", "; ".join(parts) + " (hot; keep the slots free)")
    if snapshot["disk_free_mb"] < resources.LOW_DISK_MB:
        return _check("resources", "fail", "; ".join(parts) + " (disk almost full)")
    free = snapshot.get("memory_free_mb")
    if free is not None and free < resources.LOW_MEMORY_MB:
        return _check("resources", "warn", "; ".join(parts) + " (low memory)")
    return _check("resources", "ok", "; ".join(parts))


def check_network(net: Any = None) -> Check:
    if net is not None:
        if net.online:
            return _check("network", "ok", "online")
        return _check("network", "fail", f"offline (state: {net.state})")
    from . import wifi

    if wifi.internet_ok():
        return _check("network", "ok", "internet reachable")
    return _check("network", "fail", "no internet connection")


def check_wifi_permission(*, hardware: bool = False) -> Check:
    if shutil.which("nmcli") is None:
        return _check(
            "wifi setup permission",
            "fail" if hardware and sys.platform.startswith("linux") else "warn",
            "nmcli not installed",
        )
    try:
        result = subprocess.run(
            ["nmcli", "-t", "-f", "PERMISSION,VALUE", "general", "permissions"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return _check("wifi setup permission", "warn", "could not read NetworkManager permissions")
    granted = dict(line.rsplit(":", 1) for line in result.stdout.splitlines() if ":" in line)
    denied = [name for name in NETWORK_PERMISSIONS if granted.get(name) != "yes"]
    if denied:
        return _check(
            "wifi setup permission",
            "fail",
            f"not allowed: {', '.join(denied)}; install "
            "software/polkit/50-yamper-networkmanager.rules",
        )
    return _check("wifi setup permission", "ok", "NetworkManager permissions present")


def check_oled() -> Check:
    try:
        from .hardware import OledDisplay
    except Exception as exc:
        return _check("OLED eyes", "fail", type(exc).__name__)
    missing = []
    for address in (config.OLED_LEFT_ADDR, config.OLED_RIGHT_ADDR):
        try:
            display = OledDisplay(address)
        except Exception:
            display = None
        if display is None or not display.connected:
            missing.append(f"{address:#x}")
    if missing:
        return _check("OLED eyes", "fail", f"no OLED at {', '.join(missing)}")
    return _check("OLED eyes", "ok", "both OLED displays answer")


def check_button() -> Check:
    try:
        from .hardware import GpioButton
    except Exception as exc:
        return _check("button", "fail", type(exc).__name__)
    try:
        button = GpioButton()
    except Exception as exc:
        return _check("button", "fail", f"GPIO is not available ({type(exc).__name__})")
    try:
        if button.is_pressed():
            return _check("button", "fail", "button reads as pressed; release it or check wiring")
        return _check("button", "ok", "button and GPIO answered")
    finally:
        button.cleanup()


def check_dial() -> Check:
    try:
        from .hardware import KernelDial

        KernelDial().cleanup()
    except OSError as exc:
        return _check("dial", "fail", f"{exc}; run software/install.sh and restart")
    return _check("dial", "ok", "both drivers of the dial are loaded")


def check_audio_devices() -> Check:
    try:
        import sounddevice as sd

        devices = sd.query_devices()
    except Exception as exc:
        return _check("audio devices", "fail", f"sounddevice unavailable ({type(exc).__name__})")
    if not devices:
        return _check("audio devices", "fail", "no audio devices found")
    return _check("audio devices", "ok", f"{len(devices)} audio device(s) found")


SOUND_CARD = "sndrpigooglevoi"  # googlevoicehat-soundcard, the name in software/alsa/asound.conf
SYSTEM_FILES = {
    "systemd/yamper.service": Path("/etc/systemd/system/yamper.service"),
    "alsa/asound.conf": Path("/etc/asound.conf"),
    "dnsmasq/yamper-setup.conf": Path("/etc/NetworkManager/dnsmasq-shared.d/yamper-setup.conf"),
}


def check_sound_card(cards: Path = Path("/proc/asound/cards")) -> Check:
    """The microphone and amplifier have no address, so only the driver can be checked."""
    try:
        found = SOUND_CARD in cards.read_text()
    except OSError:
        found = False
    if found:
        return _check("sound card", "ok", "the I2S driver is loaded")
    return _check(
        "sound card",
        "fail",
        "dtoverlay=googlevoicehat-soundcard is not active; run software/install.sh and restart",
    )


def check_system_files(files: dict[str, Path] | None = None) -> Check:
    """An update changes the files in the repository, but not the installed copies."""
    source = Path(__file__).resolve().parents[1]
    outdated = []
    for name, target in (files or SYSTEM_FILES).items():
        try:
            same = target.read_bytes() == (source / name).read_bytes()
        except OSError:
            same = False
        if not same:
            outdated.append(target.name)
    if outdated:
        return _check(
            "system files", "warn", f"{', '.join(outdated)} not up to date; run software/install.sh"
        )
    return _check("system files", "ok", "installed and up to date")


def check_battery() -> Check:
    from .battery import PiSugarBattery

    reading = PiSugarBattery(timeout=1.0).read()
    if reading is None:
        return _check("battery", "warn", "pisugar-server is not answering; see install.sh")
    plugged = "charging" if reading.plugged else "on battery"
    return _check("battery", "ok", f"{reading.percent:.0f}% ({plugged})")


def check_shutdown_permission() -> Check:
    if power.permission_ok():
        return _check("shutdown permission", "ok", "sudoers rule is installed")
    return _check(
        "shutdown permission",
        "fail",
        "install software/systemd/yamper-shutdown.sudoers (see docs/SOFTWARE_SETUP.md)",
    )


def run_checks(
    *,
    cfg: config.Config | None = None,
    net: Any = None,
    hardware: bool = False,
    include_network: bool = True,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run every applicable check. ``hardware=False`` skips Pi-only checks.

    ``include_network=False`` also skips everything slow.
    """
    checks: list[Check] = [check_python(), check_dependencies(load=include_network)]
    if cfg is None:
        cfg, config_checks = check_config(env)
        checks.extend(config_checks)
    else:
        checks.append(
            _check(
                "configuration",
                "ok",
                f"LLM={cfg.llm_provider}, STT={cfg.stt_provider}, TTS={cfg.tts_provider}",
            )
        )
        try:
            config.validate_api_keys(cfg)
            checks.append(_check("api keys", "ok", "keys for the selected providers are present"))
        except config.ConfigError as exc:
            checks.append(_check("api keys", "fail", str(exc)))
    if cfg is not None:
        checks.append(check_audio_tools(cfg))
    checks.extend([check_state_dir(), check_resources()])
    if include_network:
        checks.append(check_network(net))
    checks.append(check_wifi_permission(hardware=hardware))
    if hardware:
        checks.extend(
            [
                check_oled(),
                check_button(),
                check_dial(),
                check_sound_card(),
                check_audio_devices(),
                check_system_files(),
                check_battery(),
                check_shutdown_permission(),
            ]
        )
    return {
        "ok": not any(check.status == "fail" for check in checks),
        "version": __version__,
        "checks": [check.as_dict() for check in checks],
    }


def format_report(report: dict[str, Any]) -> str:
    labels = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL", "skip": "SKIP"}
    lines = [f"Yamper {report.get('version', __version__)} diagnostics"]
    for check in report["checks"]:
        label = labels.get(check["status"], check["status"])
        lines.append(f"[{label}] {check['name']}: {check['detail']}")
    lines.append("Result: " + ("all good" if report["ok"] else "problems found"))
    return "\n".join(lines)


# --- Redaction and support bundle ---


def known_secrets(cfg: config.Config | None = None) -> list[str]:
    secrets: list[str] = []
    if cfg is not None:
        for name in ("openai_api_key", "hackclub_api_key", "google_api_key", "openrouter_api_key"):
            value = getattr(cfg, name)
            if value and not config.is_placeholder_secret(value):
                secrets.append(value)
        login = JsonFile(state_dir() / "chatgpt.json").load()
        secrets += [login[k] for k in ("access_token", "refresh_token") if login.get(k)]
        if cfg.wifi_setup_ap_password:
            secrets.append(cfg.wifi_setup_ap_password)
    for name, value in os.environ.items():
        if _SECRET_KEY.search(name) and value and len(value) >= 4:
            secrets.append(value.strip("\"'"))
    return sorted({secret for secret in secrets if len(secret) >= 4}, key=len, reverse=True)


def redact(value: Any, secrets: list[str] | None = None) -> Any:
    """Recursively replace secrets and hide fields with secret-like names."""
    secrets = secrets if secrets is not None else known_secrets()
    if isinstance(value, dict):
        return {
            str(key): "***" if _SECRET_KEY.search(str(key)) else redact(item, secrets)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item, secrets) for item in value]
    if isinstance(value, str):
        for secret in secrets:
            if secret and secret in value:
                value = value.replace(secret, "***")
        return value
    return value


def collect_bundle(
    *,
    device: Any = None,
    net: Any = None,
    hardware: bool = False,
    include_network: bool = True,
) -> dict[str, Any]:
    """A privacy-safe support bundle for the owner to share when something is wrong."""
    try:
        cfg = config.load_config()
    except Exception:
        cfg = None
    report = run_checks(cfg=cfg, net=net, hardware=hardware, include_network=include_network)
    bundle: dict[str, Any] = {
        "bundle_version": 1,
        "version": __version__,
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "diagnostics": report,
        "resources": _safe_snapshot(),
    }
    if cfg is not None:
        bundle["providers"] = {
            "llm": cfg.llm_provider,
            "stt": cfg.stt_provider,
            "tts": cfg.tts_provider,
            "keys_present": {
                "openai": not config.is_placeholder_secret(cfg.openai_api_key),
                "hackclub": not config.is_placeholder_secret(cfg.hackclub_api_key),
                "openrouter": not config.is_placeholder_secret(cfg.openrouter_api_key),
                "google": not config.is_placeholder_secret(cfg.google_api_key),
            },
            "wifi_setup_password_set": bool(cfg.wifi_setup_ap_password),
        }
    if net is not None:
        bundle["network"] = {"state": net.state, "online": bool(net.online)}
    if device is not None:
        bundle["device"] = _device_summary(device)
    return redact(bundle, known_secrets(cfg))


def _safe_snapshot() -> dict[str, Any]:
    try:
        return resources.snapshot()
    except Exception:
        return {}


def _device_summary(device: Any) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for key, getter in (
        ("uptime_seconds", lambda: round(device.stats.uptime)),
        ("conversations", lambda: device.stats.summary()["totals"].get("conversations", 0)),
        ("errors", lambda: device.stats.summary()["totals"].get("errors", 0)),
        ("last_error", lambda: device.stats.summary()["last_error"]),
        ("battery", lambda: _battery(device)),
        ("mood", lambda: device.mood.label),
        ("asleep", lambda: bool(device.asleep)),
        ("timers", lambda: len(device.timers.pending)),
        (
            "memory",
            lambda: {
                "facts_count": len(device.memory.facts),
                "interactions": device.memory.interactions,
                "first_met": device.memory.export()["first_met"],
            },
        ),
        ("battery_per_hour", lambda: device.stats.battery_per_hour()),
        ("settings", lambda: _settings(device)),
    ):
        try:
            summary[key] = getter()
        except Exception:
            continue
    return summary


def _settings(device: Any) -> dict[str, Any]:
    """Without the names that the owner chose."""
    values = device.settings.as_dict()
    return {k: v for k, v in values.items() if k not in ("owner_name", "robot_name")}


def _battery(device: Any) -> dict[str, Any] | None:
    reading = device.battery()
    if reading is None:
        return None
    return {"percent": round(reading[0]), "charging": bool(reading[1])}


def git_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            timeout=3,
        )
        return result.stdout.strip() if result.returncode == 0 else ""
    except Exception:
        return ""
