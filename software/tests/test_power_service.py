import configparser
import socket
import subprocess
import tempfile
from pathlib import Path

import pytest
from yamper import config, power, preflight
from yamper.service import RESTART_EXIT_CODE, Watchdog

SOFTWARE_DIR = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("function", "flag"), [(power.shutdown_now, "-h"), (power.reboot_now, "-r")]
)
def test_power_commands_are_exact_and_survive_failure(function, flag, capsys):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0)

    assert function(runner=fake_run) is True
    assert calls[0][0] == ["sudo", "-n", "/usr/sbin/shutdown", flag, "now"]
    assert calls[0][1]["check"] is True and calls[0][1]["timeout"] == 10

    def failing_run(args, **kwargs):
        raise subprocess.CalledProcessError(1, args)

    assert function(runner=failing_run) is False
    assert "failed" in capsys.readouterr().out


def test_permission_check_does_not_power_off():
    calls = []

    def ok_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    assert power.permission_ok(runner=ok_run) is True
    assert calls == [["sudo", "-n", "-l", "/usr/sbin/shutdown", "-h", "now"]]
    denied = lambda args, **kwargs: subprocess.CompletedProcess(args, 1)  # noqa: E731
    assert power.permission_ok(runner=denied) is False

    def no_sudo(*args, **kwargs):
        raise OSError("no sudo")

    assert power.permission_ok(runner=no_sudo) is False


def test_sudoers_file_allows_exactly_the_commands_yamper_uses():
    path = SOFTWARE_DIR / "systemd" / "yamper-shutdown.sudoers"
    lines = [line for line in path.read_text().splitlines() if line and line[0] != "#"]
    commands = ", ".join(" ".join(command) for command in (power.SHUTDOWN, power.REBOOT))
    assert lines == [f"pi ALL=(root) NOPASSWD: {commands}"]
    assert "*" not in lines[0]


def test_systemd_unit_service_hardening_and_preflight():
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(SOFTWARE_DIR / "systemd" / "yamper.service")
    unit = parser["Unit"]
    service = parser["Service"]

    assert service["User"] == "pi"
    assert service["Group"] == "pi"
    assert service["Restart"] == "on-failure"
    assert service["RestartSec"] == "10"
    assert service["RestartSteps"] == "5"
    assert service["RestartMaxDelaySec"] == "120"
    assert service["RestartPreventExitStatus"] == "78"
    assert service["RestartForceExitStatus"] == str(RESTART_EXIT_CODE)
    assert int(service["WatchdogSec"]) >= 5 * Watchdog.INTERVAL
    assert service["StateDirectory"] == "yamper"
    assert service["EnvironmentFile"].startswith("-")
    assert service["EnvironmentFile"].endswith("/home/pi/yamper/software/.env")
    assert "ExecStartPre" not in service
    assert service["ExecCondition"].endswith("-m yamper.preflight")
    assert service["ExecStart"].endswith("-m yamper.main")
    assert service["StandardOutput"] == "journal"
    assert service["StandardError"] == "journal"
    assert unit["StartLimitIntervalSec"] == "120"
    assert unit["StartLimitBurst"] == "3"


def test_preflight_exits_78_when_env_missing(tmp_path, capsys):
    assert preflight.main(env_file=tmp_path / ".env") == power.EXIT_CONFIG == 78
    err = capsys.readouterr().err
    assert "is missing" in err
    assert "software/.env.example" in err


def test_preflight_passes_with_valid_configuration(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_PROVIDER=mock\n")
    real_load = config.load_config
    monkeypatch.setattr(
        config, "load_config", lambda: real_load({"LLM_PROVIDER": "mock", "AUDIO_PROVIDER": "free"})
    )
    assert preflight.main(env_file=env_file) == 0


def test_preflight_starts_without_a_key_but_not_with_broken_settings(tmp_path, monkeypatch, capsys):
    env_file = tmp_path / ".env"
    env_file.write_text("")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-your-key-here")
    assert preflight.main(env_file=env_file) == 0  # the settings page can take a key
    assert "placeholder" in capsys.readouterr().err

    monkeypatch.setenv("LLM_PROVIDER", "nonsense")
    assert preflight.main(env_file=env_file) == power.EXIT_CONFIG
    assert "invalid configuration" in capsys.readouterr().err


def test_watchdog_speaks_the_systemd_protocol(monkeypatch):
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:  # socket paths must be short
        address = f"{folder}/notify"
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
            receiver.bind(address)
            receiver.settimeout(2)
            monkeypatch.setenv("NOTIFY_SOCKET", address)
            watchdog = Watchdog()
            watchdog.ready()
            watchdog.alive()
            watchdog.alive()  # too soon, so nothing is sent
            watchdog.stopping()
            assert [receiver.recv(64) for _ in range(3)] == [
                b"READY=1",
                b"WATCHDOG=1",
                b"STOPPING=1",
            ]
    monkeypatch.delenv("NOTIFY_SOCKET")
    Watchdog().alive()  # outside systemd this does nothing
