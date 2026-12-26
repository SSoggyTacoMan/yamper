"""Runs install.sh with a pretend root folder and pretend system programs."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SOFTWARE = Path(__file__).resolve().parents[1]

STUBS = {
    "id": 'echo "${FAKE_USER:-pi}"',
    "sudo": 'exec "$@"',
    # BSD install has no -D, and only root may change the owner.
    "install": """
while getopts "Do:g:m:" flag; do case $flag in m) mode=$OPTARG;; esac; done
shift $((OPTIND - 1)); mkdir -p "$(dirname "$2")"; cp "$1" "$2"; chmod "$mode" "$2" """,
    "nc": 'read -r line; echo "$line" >> "$LOG.pisugar"; [ -z "${NO_BATTERY:-}" ]',
    "wget": 'touch "$2"',
    "sleep": "true",
    "pisugar-server": "true",
    "python3": 'mkdir -p "$3/bin"; printf "#!/bin/sh\\nexit 0\\n" > "$3/bin/python3"; '
    'chmod +x "$3/bin/python3"',
}
SILENT = ("apt-get", "raspi-config", "usermod", "visudo", "systemctl")


@pytest.fixture
def pi(tmp_path):
    """A copy of the software and an empty Raspberry Pi."""
    software = tmp_path / "software"
    software.mkdir()
    for name in ("install.sh", ".env.example", "requirements.txt", "requirements-hw.txt"):
        shutil.copy2(SOFTWARE / name, software / name)
    for name in ("systemd", "alsa", "polkit", "dnsmasq"):
        shutil.copytree(SOFTWARE / name, software / name)
    root = tmp_path / "root"
    (root / "boot/firmware").mkdir(parents=True)
    (root / "boot/firmware/config.txt").write_text("[cm5]\ndtoverlay=dwc2\n")
    (root / "etc/default").mkdir(parents=True)
    (root / "etc/default/pisugar-server").write_text(
        "OPTS=\"--model 'PiSugar 3' --tcp 0.0.0.0:8423 --ws 0.0.0.0:8422 --http 0.0.0.0:8421\""
    )
    programs = tmp_path / "bin"
    programs.mkdir()
    for name in SILENT:
        STUBS.setdefault(name, "true")
    for name, code in STUBS.items():
        file = programs / name
        file.write_text(f'#!/bin/bash\necho "{name} $*" >> "$LOG"\n{code}\n')
        file.chmod(0o755)

    def run(*options, **env):
        log = tmp_path / "log"
        log.unlink(missing_ok=True)
        result = subprocess.run(
            ["bash", str(software / "install.sh"), *options],
            env={
                "PATH": f"{programs}:{os.environ['PATH']}",
                "LOG": str(log),
                "YAMPER_INSTALL_ROOT": str(root),
                **env,
            },
            capture_output=True,
            text=True,
            timeout=60,
        )
        return result, log.read_text() if log.exists() else ""

    run.root, run.software, run.log = root, software, tmp_path / "log"
    return run


def test_install_sets_up_everything_and_can_run_again(pi):
    result, log = pi()
    assert result.returncode == 0, result.stderr
    config = (pi.root / "boot/firmware/config.txt").read_text()
    assert "\n[all]\n# Yamper: INMP441 microphone and MAX98357A amplifier\n" in config
    assert config.count("dtoverlay=") == 4  # one was there already, for another model
    assert "\ndtoverlay=rotary-encoder,pin_a=5,pin_b=6,relative_axis=1\n" in config
    shared = pi.root / "etc/NetworkManager/dnsmasq-shared.d/yamper-setup.conf"
    assert "address=/#/192.168.4.1" in shared.read_text()
    assert (pi.root / "etc/asound.conf").read_text() == (SOFTWARE / "alsa/asound.conf").read_text()
    assert (pi.root / "etc/systemd/system/yamper.service").is_file()
    assert (pi.root / "etc/systemd/journald.conf.d/yamper.conf").is_file()
    assert (pi.root / "etc/sudoers.d/yamper-shutdown").stat().st_mode & 0o777 == 0o440
    assert "systemctl enable yamper" in log and "raspi-config nonint do_i2c 0" in log
    assert (pi.software / ".env").stat().st_mode & 0o777 == 0o600

    (pi.software / ".env").write_text("MINE=1\n")
    again, log = pi()
    assert again.returncode == 0, again.stderr
    assert "installed /etc" not in again.stdout  # nothing changed, so nothing is written
    assert (pi.root / "boot/firmware/config.txt").read_text() == config
    assert (pi.software / ".env").read_text() == "MINE=1\n"


def test_battery_service_is_private_and_powers_off_softly(pi):
    assert pi()[0].returncode == 0
    options = (pi.root / "etc/default/pisugar-server").read_text()
    assert "0.0.0.0" not in options and options.count("127.0.0.1:") == 3
    asked = Path(f"{pi.log}.pisugar").read_text().splitlines()
    assert "set_soft_poweroff true" in asked
    assert "set_soft_poweroff_shell shutdown -h now" in asked
    assert "set_safe_shutdown_level 3" in asked


def test_install_can_skip_the_battery_and_reports_a_silent_one(pi):
    result, log = pi("--no-pisugar")
    assert result.returncode == 0 and "\nnc " not in log
    result, _ = pi(NO_BATTERY="1")
    assert result.returncode == 1 and "battery service does not answer" in result.stderr


def test_install_refuses_the_wrong_user_and_unknown_options(pi):
    result, log = pi(FAKE_USER="root")
    assert result.returncode == 1 and "as the user pi" in result.stderr
    assert "apt-get" not in log
    result, _ = pi("--help")
    assert result.returncode == 2 and "--no-pisugar" in result.stdout
