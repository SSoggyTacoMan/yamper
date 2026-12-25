import configparser
from pathlib import Path
import subprocess

import pytest

from yamper import config, main, power, preflight

SOFTWARE_DIR = Path(__file__).resolve().parents[1]


def test_shutdown_command_is_exact_and_has_no_wildcard():
    command = power.shutdown_command()
    assert command == ["sudo", "-n", "/usr/sbin/shutdown", "-h", "now"]
    assert "*" not in " ".join(command)
    assert "shutdown" in command[2]


def test_shutdown_now_runs_exact_command_and_handles_failure(capsys):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0)

    assert power.shutdown_now(runner=fake_run) is True
    assert calls[0][0] == ["sudo", "-n", "/usr/sbin/shutdown", "-h", "now"]
    assert calls[0][1]["check"] is True
    assert calls[0][1]["timeout"] == 10

    def failing_run(args, **kwargs):
        raise subprocess.CalledProcessError(1, args)

    assert power.shutdown_now(runner=failing_run) is False
    assert "shutdown failed" in capsys.readouterr().out


def test_shutdown_permission_self_test_does_not_power_off():
    calls = []

    def ok_run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    assert power.shutdown_permission_ok(runner=ok_run) is True
    assert calls[0][0] == ["sudo", "-n", "-l", "/usr/sbin/shutdown", "-h", "now"]
    assert "shutdown_now" not in str(calls[0][0])

    def denied_run(args, **kwargs):
        return subprocess.CompletedProcess(args, 1)

    assert power.shutdown_permission_ok(runner=denied_run) is False
    def raise_error(*args, **kwargs):
        raise OSError("no sudo")

    assert power.shutdown_permission_ok(runner=raise_error) is False


def test_sudoers_file_is_exact_and_no_wildcard():
    path = SOFTWARE_DIR / "systemd" / "yamper-shutdown.sudoers"
    lines = [
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert lines == ["pi ALL=(root) NOPASSWD: /usr/sbin/shutdown -h now"]
    assert "*" not in "\n".join(lines)
    assert "NOPASSWD: ALL" not in "\n".join(lines)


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


def test_preflight_exits_78_on_placeholder_or_invalid_config(tmp_path, capsys):
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_PROVIDER=openai\nOPENAI_API_KEY=sk-your-key-here\n")
    real_load = config.load_config
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(
            config,
            "load_config",
            lambda: real_load(
                {
                    "LLM_PROVIDER": "openai",
                    "AUDIO_PROVIDER": "free",
                    "OPENAI_API_KEY": "sk-your-key-here",
                }
            ),
        )
        assert preflight.main(env_file=env_file) == 78
        err = capsys.readouterr().err
        assert "OPENAI_API_KEY" in err
        assert "placeholder" in err

        def broken_load():
            raise config.ConfigError("LLM_PROVIDER must be one of: openai")

        monkeypatch.setattr(config, "load_config", broken_load)
        assert preflight.main(env_file=env_file) == 78
        assert "invalid configuration" in capsys.readouterr().err
    finally:
        monkeypatch.undo()
