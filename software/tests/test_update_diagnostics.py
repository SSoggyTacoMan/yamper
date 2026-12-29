import json
import os
import subprocess
import threading
from types import SimpleNamespace

import pytest
from yamper import __version__, config, diagnostics, update
from yamper.battery import BatteryReading
from yamper.clock import VirtualClock
from yamper.main import main
from yamper.memory import Memory
from yamper.mood import Mood
from yamper.settings import Settings
from yamper.state import JsonFile
from yamper.stats import Stats
from yamper.timers import Timers
from yamper.update import UpdateManager


def git(cwd, *args):
    env = dict(os.environ)
    env.update(
        {
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_GLOBAL": os.devnull,  # no commit signing from the developer's setup
        }
    )
    result = subprocess.run(
        ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True, timeout=20
    )
    return result.stdout.strip()


@pytest.fixture
def repos(tmp_path):
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    robot = tmp_path / "robot"
    git(tmp_path, "init", "--bare", "--initial-branch=main", str(origin))
    git(tmp_path, "clone", str(origin), str(seed))
    git(seed, "config", "user.name", "Test")
    git(seed, "config", "user.email", "test@example.com")
    (seed / "README.md").write_text("hello\n")
    git(seed, "add", "README.md")
    git(seed, "commit", "-m", "first commit")
    git(seed, "push", "-u", "origin", "main")
    git(tmp_path, "clone", str(origin), str(robot))
    return SimpleNamespace(origin=origin, seed=seed, robot=robot)


FIRMWARE_FILE = "software/yamper/feature.py"


def advance(repos, message="Add a feature", *, path=FIRMWARE_FILE):
    file = repos.seed / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f"# {message}\n")
    git(repos.seed, "add", path)
    git(repos.seed, "commit", "-m", message)
    git(repos.seed, "push", "origin", "main")


def manager(repos, verifier=None):
    return UpdateManager(repo=repos.robot, remote="origin", verifier=verifier or (lambda: True))


def test_update_check_and_fast_forward_install(repos):
    updater = manager(repos)
    summary = updater.summary()
    assert summary["version"] == __version__
    assert summary["branch"] == "main" and summary["commit"]
    result = updater.check()
    assert result["checked"] and not result["available"] and result["error"] == ""
    assert result["behind"] == 0
    advance(repos, "Add a feature")
    result = updater.check()
    assert result["available"] is True and result["behind"] == 1
    assert "Add a feature" in result["changes"][0]
    ok, message = updater.install()
    assert ok and "Updated to" in message
    assert (repos.robot / FIRMWARE_FILE).read_text() == "# Add a feature\n"
    assert git(repos.robot, "rev-parse", "HEAD") == git(repos.seed, "rev-parse", "HEAD")
    ok, message = updater.install()
    assert ok and "up to date" in message
    assert updater.updating is False


def test_update_looks_for_news_without_installing(repos):
    updater = manager(repos)
    assert updater.look() == "" and updater.state == "ok"
    advance(repos, "Only the website changed", path="site/web/page.js")
    assert updater.look() == "" and updater.state == "ok" and updater.news == []
    advance(repos, "Learn to whistle")
    advance(repos, "x" * 200)
    advance(repos, "Update the buying guide", path="docs/BOM.md")
    before = git(repos.robot, "rev-parse", "HEAD")
    result = updater.check()
    assert result["behind"] == 2 and result["available"]
    assert updater.look() == "" and updater.state == "ready"
    assert updater.news == ["x" * 100, "Learn to whistle"]
    assert git(repos.robot, "rev-parse", "HEAD") == before
    assert updater.install()[0] and updater.news == [] and updater.state == "ok"
    assert git(repos.robot, "rev-parse", "HEAD") == git(repos.seed, "rev-parse", "HEAD")


def test_update_does_not_offer_a_version_that_was_undone(repos):
    advance(repos, "A mistake")
    short = git(repos.seed, "rev-parse", "--short", "HEAD")
    update._pending_file().save({"undone": short})
    updater = manager(repos)
    assert updater.look() == "" and updater.news == []
    advance(repos, "Only the website changed", path="site/web/page.js")
    assert updater.look() == "" and updater.news == []
    before = git(repos.robot, "rev-parse", "HEAD")
    ok, message = updater.install()
    assert ok and "did not work" in message
    assert git(repos.robot, "rev-parse", "HEAD") == before
    advance(repos, "The repair")
    assert updater.look() == "" and updater.news == ["The repair", "A mistake"]


def test_update_look_says_when_it_cannot(repos):
    updater = manager(repos)
    advance(repos, "Something")
    updater.look()
    git(repos.robot, "remote", "set-url", "origin", str(repos.origin) + "-gone")
    assert "Could not reach" in updater.look()
    assert updater.news == ["Something"]  # what it knew is still true


def test_update_rolls_back_when_new_code_does_not_verify(repos):
    advance(repos, "Broken change")
    old = git(repos.robot, "rev-parse", "HEAD")
    updater = manager(repos, verifier=lambda: False)
    ok, message = updater.install()
    assert not ok and "undone" in message
    assert git(repos.robot, "rev-parse", "HEAD") == old
    assert not (repos.robot / FIRMWARE_FILE).exists()
    # A working verifier can then install it.
    updater._verifier = lambda: True
    assert updater.install()[0] is True
    assert (repos.robot / FIRMWARE_FILE).exists()


def test_update_refuses_dirty_checkout(repos):
    advance(repos, "Change")
    (repos.robot / "README.md").write_text("local edit\n")
    updater = manager(repos)
    ok, message = updater.install()
    assert not ok and "local changes" in message
    assert not (repos.robot / FIRMWARE_FILE).exists()


def test_update_non_git_directory(tmp_path):
    updater = UpdateManager(repo=tmp_path, remote="origin")
    summary = updater.summary()
    assert summary["commit"] == ""
    result = updater.check()
    assert not result["checked"] and "git history" in result["error"]
    result = updater.check()
    assert not result["checked"] and result["error"]
    ok, message = updater.install()
    assert not ok and "git history" in message


def test_update_unreachable_remote_and_fetch_failure(repos, tmp_path):
    updater = UpdateManager(repo=repos.robot, remote="missing")
    result = updater.check()
    assert not result["checked"] and "update server" in result["error"]
    ok, message = updater.install()
    assert not ok and "update server" in message


def test_update_detached_head_and_install_and_restart(repos):
    git(repos.robot, "checkout", "--detach", "HEAD")
    updater = manager(repos)
    assert updater.summary()["branch"] == ""
    ok, message = updater.install()
    assert not ok and "not on a branch" in message

    git(repos.robot, "checkout", "main")
    advance(repos, "Fresh change")
    called = threading.Event()
    updater = manager(repos)
    updater.install_and_restart(called.set)
    assert called.wait(60.0)  # several git steps, which a busy computer does slowly
    assert git(repos.robot, "rev-parse", "HEAD") == git(repos.seed, "rev-parse", "HEAD")


@pytest.mark.parametrize("path", ["docs/V2_PLAN.md", "software/README.md", "site/web/page.js"])
def test_update_ignores_non_firmware_changes_after_a_real_update(repos, path):
    restarts = []
    updater = manager(repos)
    advance(repos)
    assert updater.install(restart=lambda: restarts.append(True))[0]
    before = git(repos.robot, "rev-parse", "HEAD")
    pending = update._pending_file().load()
    for next_commit in (False, True):
        if next_commit:
            advance(repos, "No firmware change", path=path)
        result = updater.check()
        assert result["checked"] and not result["available"]
        assert result["changes"] == [] and result["behind"] == 0
        assert updater.install(restart=lambda: restarts.append(True))[0]
        assert restarts == [True]
        assert git(repos.robot, "rev-parse", "HEAD") == before
        assert update._pending_file().load() == pending


def test_update_ignores_firmware_changes_reverted_before_install(repos):
    advance(repos)
    git(repos.seed, "revert", "--no-edit", "HEAD")
    git(repos.seed, "push", "origin", "main")
    before = git(repos.robot, "rev-parse", "HEAD")
    updater = manager(repos)
    assert not updater.check()["available"]
    assert updater.install()[0]
    assert git(repos.robot, "rev-parse", "HEAD") == before


def test_update_that_keeps_crashing_is_undone(repos, capsys):
    old = git(repos.robot, "rev-parse", "HEAD")
    advance(repos, "Broken release")
    updater = manager(repos)
    assert updater.install()[0] is True
    assert git(repos.robot, "rev-parse", "HEAD") != old
    assert [update.guard_start(updater) for _ in range(3)] == [False, False, True]
    assert git(repos.robot, "rev-parse", "HEAD") == old
    assert updater.summary()["undone"]
    assert update.guard_start(updater) is False  # only once
    assert updater.state == "ok" and updater.install()[0] is True
    assert git(repos.robot, "rev-parse", "HEAD") == old  # not the same mistake every night
    advance(repos, "Repaired release")
    assert updater.install()[0] is True
    assert git(repos.robot, "rev-parse", "HEAD") != old


def test_update_that_stays_up_is_kept(repos):
    advance(repos)
    updater = manager(repos)
    updater.install()
    new = git(repos.robot, "rev-parse", "HEAD")
    update.guard_start(updater)
    update.confirm_start()
    assert [update.guard_start(updater) for _ in range(5)] == [False] * 5
    assert git(repos.robot, "rev-parse", "HEAD") == new


def test_update_installs_new_packages_or_goes_back(repos):
    old = git(repos.robot, "rev-parse", "HEAD")
    (repos.seed / "software").mkdir()
    (repos.seed / "software" / "requirements.txt").write_text("something-new\n")
    git(repos.seed, "add", ".")
    advance(repos, "Needs a package")
    pip = []

    def runner(command, **kwargs):
        if "pip" in command:
            pip.append(command)
            return SimpleNamespace(returncode=len(pip) - 2, stdout="", stderr="")
        return update._default_runner(command, **kwargs)

    updater = UpdateManager(
        repo=repos.robot, remote="origin", runner=runner, verifier=lambda: True, python="python3"
    )
    ok, message = updater.install()
    assert not ok and "package" in message
    assert git(repos.robot, "rev-parse", "HEAD") == old
    assert updater.install()[0] is True
    assert pip[1] == "python3 -m pip install --quiet -r software/requirements.txt".split()


def test_update_verifier_uses_runner(repos):
    calls = []
    real_manager = UpdateManager(repo=repos.robot, remote="origin")

    def fake_runner(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    updater = UpdateManager(repo=repos.robot, remote="origin", runner=fake_runner)
    assert updater._verifier() is True
    assert calls and calls[0][0][1] == "-c"
    assert calls[0][1]["cwd"] == repos.robot / "software"
    assert real_manager._commit("HEAD")


def test_update_lock_prevents_parallel_install(repos):
    updater = manager(repos)
    updater._lock.acquire()
    try:
        ok, message = updater.install()
        assert not ok and "already running" in message
    finally:
        updater._lock.release()


class FakeNet:
    state = "online"
    online = True


def _device(tmp_path):
    clock = VirtualClock()
    cfg = config.load_config({"LLM_PROVIDER": "mock", "AUDIO_PROVIDER": "free"})
    settings = Settings(JsonFile(tmp_path / "settings.json"), cfg)
    memory = Memory(JsonFile(tmp_path / "memory.json"), clock)
    memory.remember("secret fact")
    timers = Timers(JsonFile(tmp_path / "timers.json"), clock)
    timers.add_countdown(60)
    mood = Mood(JsonFile(tmp_path / "mood.json"), clock)
    stats = Stats(JsonFile(tmp_path / "stats.json"), clock)
    stats.note_conversation()

    class Device:
        def __init__(self):
            self.settings = settings
            self.memory = memory
            self.timers = timers
            self.mood = mood
            self.stats = stats
            self.asleep = False

        def battery(self):
            return (55.0, True)

    return Device()


def test_diagnostics_run_checks_on_laptop(tmp_path, monkeypatch):
    monkeypatch.setattr(diagnostics.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(
        diagnostics,
        "check_wifi_permission",
        lambda **_: diagnostics._check("wifi setup permission", "ok", ""),
    )
    cfg = config.load_config({"LLM_PROVIDER": "mock", "AUDIO_PROVIDER": "free"})
    report = diagnostics.run_checks(cfg=cfg, net=FakeNet(), hardware=False)
    assert report["version"] == __version__
    names = {check["name"]: check for check in report["checks"]}
    assert names["python"]["status"] == "ok"
    assert names["dependencies"]["status"] == "ok"
    assert names["configuration"]["status"] == "ok"
    assert names["api keys"]["status"] == "ok"
    assert names["network"]["status"] == "ok"
    assert names["state directory"]["status"] == "ok"
    assert report["ok"] is True
    text = diagnostics.format_report(report)
    assert "OK  ] python" in text and "Result: all good" in text
    offline = diagnostics.run_checks(cfg=cfg, net=SimpleNamespace(online=False, state="offline"))
    assert not offline["ok"]
    assert "problems found" in diagnostics.format_report(offline)


def test_diagnostics_config_errors_and_missing_keys():
    cfg, checks = diagnostics.check_config({})
    assert cfg is not None
    by_name = {check.name: check for check in checks}
    assert by_name["configuration"].status == "ok"
    assert by_name["api keys"].status == "fail"
    assert "OPENROUTER_API_KEY" in by_name["api keys"].detail
    cfg, checks = diagnostics.check_config({"LLM_PROVIDER": "bogus"})
    assert cfg is None
    assert checks[0].status == "fail" and "LLM_PROVIDER" in checks[0].detail


def test_diagnostics_hardware_checks_with_fakes(monkeypatch):
    from yamper import battery as battery_module
    from yamper import hardware, power

    class FakeDisplay:
        def __init__(self, address):
            self.address = address
            self.connected = address == 0x3C

    monkeypatch.setattr(hardware, "OledDisplay", FakeDisplay)
    check = diagnostics.check_oled()
    assert check.status == "fail" and "0x3d" in check.detail

    class GoodDisplay:
        def __init__(self, address):
            self.connected = True

    monkeypatch.setattr(hardware, "OledDisplay", GoodDisplay)
    assert diagnostics.check_oled().status == "ok"

    class FakeButton:
        pressed = False

        def is_pressed(self):
            return self.pressed

        def cleanup(self):
            pass

    monkeypatch.setattr(hardware, "GpioButton", FakeButton)
    assert diagnostics.check_button().status == "ok"
    FakeButton.pressed = True
    assert diagnostics.check_button().status == "fail"

    monkeypatch.setattr(power, "permission_ok", lambda: True)
    assert diagnostics.check_shutdown_permission().status == "ok"
    monkeypatch.setattr(power, "permission_ok", lambda: False)
    assert diagnostics.check_shutdown_permission().status == "fail"

    class Battery:
        def __init__(self, *args, **kwargs):
            pass

        def read(self):
            return BatteryReading(percent=42, plugged=True)

    monkeypatch.setattr(battery_module, "PiSugarBattery", Battery)
    assert diagnostics.check_battery().detail == "42% (charging)"
    Battery.read = lambda self: None
    assert diagnostics.check_battery().status == "warn"


def test_redaction_hides_secrets_recursively():
    secrets = ["sk-super-secret", "hunter2pass"]
    data = {
        "api_key": "visible?",
        "wifi_password": "hunter2pass",
        "nested": {"text": "key is sk-super-secret here", "list": ["ok", "hunter2pass"]},
        "secret_token": "abc",
        "safe": "hello",
        "count": 3,
    }
    cleaned = diagnostics.redact(data, secrets)
    assert cleaned["api_key"] == "***"
    assert cleaned["wifi_password"] == "***"
    assert cleaned["secret_token"] == "***"
    assert cleaned["nested"]["text"] == "key is *** here"
    assert cleaned["nested"]["list"] == ["ok", "***"]
    assert cleaned["safe"] == "hello"
    assert cleaned["count"] == 3


def test_known_secrets_and_support_bundle_are_privacy_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-bundle-secret")
    monkeypatch.setenv("WIFI_SETUP_AP_PASSWORD", "hotspot-pass")
    cfg = config.load_config()
    secrets = diagnostics.known_secrets(cfg)
    assert "sk-bundle-secret" in secrets
    assert "hotspot-pass" in secrets
    device = _device(tmp_path)
    net = SimpleNamespace(state="online", online=True, name="PrivateWifi")
    bundle = diagnostics.collect_bundle(
        device=device, net=net, hardware=False, include_network=False
    )
    text = json.dumps(bundle)
    assert "sk-bundle-secret" not in text
    assert "hotspot-pass" not in text
    assert "secret fact" not in text
    assert "PrivateWifi" not in text
    assert bundle["providers"]["keys_present"]["openrouter"] is True
    assert bundle["providers"]["wifi_setup_password_set"] is True
    assert bundle["device"]["memory"]["facts_count"] == 1
    assert bundle["device"]["battery"] == {"percent": 55, "charging": True}
    assert bundle["device"]["timers"] == 1
    assert bundle["network"] == {"state": "online", "online": True}


def test_doctor_cli_formats_output(monkeypatch, capsys):
    report = {"ok": True, "version": "x", "checks": [{"name": "a", "status": "ok", "detail": "b"}]}
    seen = {}

    def fake_checks(**kwargs):
        seen.update(kwargs)
        return report

    monkeypatch.setattr(diagnostics, "run_checks", fake_checks)
    assert main(["--doctor", "--hardware"]) == 0
    assert seen["hardware"] is True
    assert "[OK  ] a: b" in capsys.readouterr().out
    assert main(["--doctor", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    monkeypatch.setattr(
        diagnostics,
        "run_checks",
        lambda **kwargs: {"ok": False, "version": "x", "checks": []},
    )
    assert main(["--doctor"]) == 1


def test_render_face_cli_writes_png(tmp_path, capsys):
    target = tmp_path / "eyes"
    assert main(["--render-face", str(target)]) == 0
    files = list(target.glob("*.png"))
    assert len(files) > 10
    assert (target / "eyes.png").is_file()
    assert "wrote" in capsys.readouterr().out


def test_simulate_script_and_fixed_time_cli(tmp_path, capsys):
    script = tmp_path / "script.json"
    script.write_text(
        json.dumps(
            [
                {"user": "what time is it", "transcript": "what time is it"},
                {"user": "hello there", "reply": "[happy] Hello! Nice to see you."},
                {"user": "tell me something", "error": "timeout"},
            ]
        )
    )
    code = main(
        [
            "--simulate",
            "--fake-audio",
            "--fixed-time",
            "2026-01-01T09:30:00",
            "--script",
            str(script),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "yamper: It's 9:30 AM." in out
    assert "yamper: Hello! Nice to see you." in out
    assert "That took too long" in out


def test_simulate_audio_fixture_script(tmp_path, capsys):
    script = tmp_path / "audio.json"
    script.write_text(
        json.dumps(
            [
                {
                    "audio": True,
                    "transcript": "what day is it",
                    "reply": "unused",
                }
            ]
        )
    )
    code = main(
        [
            "--simulate",
            "--fake-audio",
            "--fixed-time",
            "2026-01-01T09:30:00",
            "--script",
            str(script),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "Thursday, January 1" in out


def test_simulate_bad_script_and_interactive_commands(tmp_path, capsys, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_text("[]")
    assert main(["--simulate", "--fake-audio", "--script", str(bad)]) == 0
    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert main(["--simulate", "--fake-audio", "--script", str(broken)]) == 1
    lines = iter(["what time is it", ":help", ":state", ":sleep", ":wake", ":quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(lines))
    assert main(["--simulate", "--fake-audio", "--fixed-time", "2026-01-01T09:30:00"]) == 0
    out = capsys.readouterr().out
    assert "It's 9:30 AM." in out
    assert "Commands:" in out
    assert "asleep" in out


def test_main_rejects_mismatched_flags():
    with pytest.raises(SystemExit):
        main(["--fake-audio"])
    with pytest.raises(SystemExit):
        main(["--json"])
    with pytest.raises(SystemExit):
        main(["--fixed-time", "now"])


def test_sound_card_and_installed_files_are_checked(tmp_path):
    cards = tmp_path / "cards"
    assert diagnostics.check_sound_card(cards).status == "fail"
    cards.write_text(" 0 [sndrpigooglevoi]: RPi-simple - snd_rpi_googlevoicehat_soundcar\n")
    assert diagnostics.check_sound_card(cards).status == "ok"

    installed = tmp_path / "asound.conf"
    files = {"alsa/asound.conf": installed}
    installed.write_text("old")
    check = diagnostics.check_system_files(files)
    assert check.status == "warn" and "install.sh" in check.detail
    source = diagnostics.Path(diagnostics.__file__).parents[1] / "alsa/asound.conf"
    installed.write_bytes(source.read_bytes())
    assert diagnostics.check_system_files(files).status == "ok"
    # The name in the check is the name in the file that is installed.
    assert diagnostics.SOUND_CARD.encode() in source.read_bytes()


def test_a_hot_pi_is_reported(monkeypatch):
    snapshot = {"disk_free_mb": 9000, "memory_free_mb": 200, "load": 0.1, "temperature": 78.0}
    monkeypatch.setattr(diagnostics.resources, "snapshot", lambda: snapshot)
    check = diagnostics.check_resources()
    assert check.status == "warn" and "hot" in check.detail


def test_simulator_can_change_the_world(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("WAKE_WORD", "hey jarvis")
    lines = iter(
        [
            ":fail timeout",
            "tell me about whales",
            ":fail nonsense",
            ":battery 12",
            ":battery 30 plug",
            ":call what time is it",
            "set a timer for 9 minutes",
            ":battery x",
            ":wifi off",
            ":wifi on",
            ":audio what day is it",
            "set a timer for 2 minutes",
            ":wait 30",
            ":wait x",
            ":nonsense",
            ":quit",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda prompt="": next(lines))
    assert main(["--simulate", "--fake-audio", "--fixed-time", "2026-01-01T09:30:00"]) == 0
    out = capsys.readouterr().out
    assert "That took too long" in out
    assert "choose one of" in out
    assert "It's 9:30 AM." in out  # after the wake word, without the button
    assert "eyes: low_battery" in out and "eyes: charging" in out
    assert "network: online -> offline" in out and "network: offline -> online" in out
    assert "Thursday, January 1" in out
    assert "unknown command" in out


@pytest.mark.parametrize("words", ["turn off", "reboot"])
def test_simulator_never_touches_the_computer_it_runs_on(words, capsys, monkeypatch):
    def forbidden(*command, **_options):
        raise AssertionError(f"the simulator ran {command}")

    monkeypatch.setattr("yamper.power.subprocess.run", forbidden)
    monkeypatch.setattr("yamper.wifi.subprocess.run", forbidden)
    monkeypatch.setattr("yamper.update.subprocess.run", forbidden)
    lines = iter([words, "yes", ":quit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(lines))
    assert main(["--simulate", "--fake-audio"]) == 0
    assert "(simulated: the Pi" in capsys.readouterr().out
