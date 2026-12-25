import socket
import threading

import pytest
from yamper import battery, config, main
from yamper.hardware import FakeSpeaker

from tests.fakes import RecordingEyes


class FakeBattery:
    def __init__(self, values):
        self.values = list(values)
        self.calls = 0

    def read(self):
        self.calls += 1
        value = self.values.pop(0)
        return None if value is None else battery.BatteryReading(percent=value)


def test_battery_parser_uses_documented_response():
    assert battery.BATTERY_COMMAND == "get battery"
    assert battery.parse_battery_level("battery: 87.5") == 87.5
    assert battery.parse_battery_level("battery: 100") == 100.0
    assert battery.parse_battery_level("battery: 0") == 0.0
    assert battery.parse_battery_level("model: PiSugar 3") is None
    assert battery.parse_battery_level("battery: 101") is None
    assert battery.parse_battery_level("") is None


@pytest.mark.parametrize(
    ("plugged_reply", "plugged"),
    [
        (b"battery_power_plugged: true\n", True),
        (b"battery_power_plugged: false\n", False),
        (b"Invalid request.\n", False),
    ],
)
def test_pisugar_tcp_protocol_uses_documented_commands(plugged_reply, plugged):
    server = socket.create_server(("127.0.0.1", 0))
    received = []

    def serve():
        for reply in (b"battery: 42.5\n", plugged_reply):
            connection, _ = server.accept()
            with connection:
                data = b""
                while not data.endswith(b"\n"):
                    chunk = connection.recv(1024)
                    if not chunk:
                        break
                    data += chunk
                received.append(data.decode("utf-8"))
                connection.sendall(reply)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        reading = battery.PiSugarBattery(
            host="127.0.0.1",
            port=server.getsockname()[1],
            socket_path="/nonexistent-pisugar.sock",
            timeout=2.0,
        ).read()
    finally:
        thread.join(timeout=2)
        server.close()

    assert reading == battery.BatteryReading(percent=42.5, plugged=plugged)
    assert received == ["get battery\n", "get battery_power_plugged\n"]


def test_pisugar_absent_is_silent(monkeypatch, capsys):
    def refuse(*args, **kwargs):
        raise ConnectionRefusedError("no pisugar-server")

    monkeypatch.setattr("yamper.battery.socket.create_connection", refuse)
    monkeypatch.setattr("yamper.battery.os.path.exists", lambda _path: False)
    assert battery.PiSugarBattery(timeout=0.05).read() is None
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_battery_watcher_throttles_polling():
    fake = FakeBattery([85, 15])
    watcher = battery.BatteryWatcher(
        battery=fake, low_percent=20, critical_percent=5, poll_seconds=60
    )
    assert watcher.check(0) == "ok"
    assert watcher.check(1) is None  # throttled, battery not polled
    assert fake.calls == 1
    assert watcher.check(60) == "low"
    assert fake.calls == 2


def test_battery_watcher_exact_sequence():
    fake = FakeBattery([85, 15, 15, 15, 80, 15, 3, 3])
    watcher = battery.BatteryWatcher(
        battery=fake, low_percent=20, critical_percent=5, poll_seconds=10
    )
    results = [watcher.check(t) for t in (0, 1, 10, 20, 30, 40, 50, 60, 70)]
    assert results == ["ok", None, "low", None, None, "ok", "low", "critical", None]
    assert fake.calls == 8  # t=1 throttled


def test_battery_watcher_silent_when_absent():
    watcher = battery.BatteryWatcher(battery=FakeBattery([None, None]), poll_seconds=0)
    assert watcher.check(0) is None
    assert watcher.check(1) is None


def test_handle_battery_status_low_then_critical():
    eyes = RecordingEyes()
    spoken = []
    shutdowns = []

    battery.handle_battery_status(
        "low", eyes, speak_fn=spoken.append, shutdown_fn=lambda: shutdowns.append(1)
    )
    assert eyes.states == ["low_battery", "idle"]
    assert spoken == [battery.LOW_BATTERY_MESSAGE]
    assert shutdowns == []

    battery.handle_battery_status(
        "critical", eyes, speak_fn=spoken.append, shutdown_fn=lambda: shutdowns.append(1)
    )
    assert eyes.states[-2:] == ["low_battery", "sleep"]
    assert spoken[-1] == battery.CRITICAL_BATTERY_MESSAGE
    assert shutdowns == [1]


def test_main_battery_check_speaks_low_once_and_shuts_down_critical(monkeypatch):
    eyes = RecordingEyes()
    speaker = FakeSpeaker()
    spoken = []
    shutdowns = []

    def fake_tts(text):
        spoken.append(text)
        return b"RIFF-audio"

    monkeypatch.setattr(main.audio, "text_to_speech", fake_tts)
    watcher = battery.BatteryWatcher(
        battery=FakeBattery([15, 15, 3, 3]),
        low_percent=20,
        critical_percent=5,
        poll_seconds=0,
    )

    assert (
        main.handle_battery_check(
            watcher, eyes, 1.0, speaker=speaker, shutdown_fn=lambda: shutdowns.append(1)
        )
        == "low"
    )
    assert eyes.states == ["low_battery", "idle"]
    assert spoken == [battery.LOW_BATTERY_MESSAGE]
    assert len(speaker.audio_calls) == 1

    # Still low: no second spoken warning.
    assert (
        main.handle_battery_check(
            watcher, eyes, 2.0, speaker=speaker, shutdown_fn=lambda: shutdowns.append(1)
        )
        is None
    )
    assert spoken == [battery.LOW_BATTERY_MESSAGE]

    assert (
        main.handle_battery_check(
            watcher, eyes, 3.0, speaker=speaker, shutdown_fn=lambda: shutdowns.append(1)
        )
        == "critical"
    )
    assert spoken[-1] == battery.CRITICAL_BATTERY_MESSAGE
    assert shutdowns == [1]
    assert eyes.states[-2:] == ["low_battery", "sleep"]

    assert (
        main.handle_battery_check(
            watcher, eyes, 4.0, speaker=speaker, shutdown_fn=lambda: shutdowns.append(1)
        )
        is None
    )
    assert shutdowns == [1]


def test_low_battery_eyes_state_exists_and_is_distinct():
    from yamper import eyes

    assert "low_battery" in eyes.frames_map
    assert eyes.frame_low_battery(0).tobytes() != eyes.frame_error(0).tobytes()
    assert eyes.frame_low_battery(0).tobytes() != eyes.frame_idle(0).tobytes()


def test_config_battery_thresholds_parse_and_validate():
    cfg = config.load_config(
        {
            "PISUGAR_HOST": "127.0.0.1",
            "PISUGAR_PORT": "9999",
            "BATTERY_LOW_PERCENT": "25",
            "BATTERY_CRITICAL_PERCENT": "10",
            "BATTERY_POLL_SECONDS": "30",
        }
    )
    assert cfg.pisugar_port == 9999
    assert cfg.battery_low_percent == 25.0
    assert cfg.battery_critical_percent == 10.0
    assert cfg.battery_poll_seconds == 30.0
    with pytest.raises(config.ConfigError, match="BATTERY_CRITICAL_PERCENT"):
        config.load_config({"BATTERY_LOW_PERCENT": "10", "BATTERY_CRITICAL_PERCENT": "20"})
    with pytest.raises(config.ConfigError, match="BATTERY_LOW_PERCENT"):
        config.load_config({"BATTERY_LOW_PERCENT": "101"})


class PluggableBattery:
    def __init__(self, readings):
        self.readings = [battery.BatteryReading(*reading) for reading in readings]

    def read(self):
        return self.readings.pop(0)


def test_charging_suppresses_warnings_and_shutdown_until_unplugged():
    watcher = battery.BatteryWatcher(
        battery=PluggableBattery([(3, True), (15, True), (15, False), (15, True), (3, False)]),
        low_percent=20,
        critical_percent=5,
        poll_seconds=0,
    )
    assert [watcher.check(t) for t in range(5)] == ["ok", "ok", "low", "ok", "critical"]


def test_failed_critical_shutdown_is_retried_but_announced_once(monkeypatch):
    spoken = []
    monkeypatch.setattr(main.audio, "text_to_speech", lambda text: spoken.append(text))
    watcher = battery.BatteryWatcher(
        battery=FakeBattery([3, 3]), low_percent=20, critical_percent=5, poll_seconds=0
    )
    outcomes = [False, True]
    results = [
        main.handle_battery_check(
            watcher, RecordingEyes(), now, shutdown_fn=lambda: outcomes.pop(0)
        )
        for now in (1.0, 2.0)
    ]
    # Only "critical" ends the main loop, so the robot stays up after a failure.
    assert results == ["shutdown_failed", "critical"]
    assert spoken == [battery.CRITICAL_BATTERY_MESSAGE]
