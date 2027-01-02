"""Focused deterministic tests for edge branches not covered by the main suite."""

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from yamper import (
    boot,
    diagnostics,
    dsp,
    errors,
    observability,
    resources,
    responses,
    sealed,
    service,
    state,
    stats,
)
from yamper.clock import VirtualClock
from yamper.state import JsonFile


class ClosingStream(list):
    def __init__(self, events):
        super().__init__(events)
        self.closed = False

    def close(self):
        self.closed = True


def test_resource_readers_handle_proc_files_and_failures(tmp_path, monkeypatch):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal: 4096 kB\nMemAvailable: 2048 kB\nignored\n")
    assert resources._meminfo(meminfo) == {"MemTotal": 4, "MemAvailable": 2}
    assert resources._meminfo(tmp_path / "missing") == {}

    real_read_text = Path.read_text

    def fake_read_text(path, *args, **kwargs):
        if str(path) == "/proc/self/status":
            return "VmRSS: 4096 kB\n"
        if str(path) == "/sys/class/thermal/thermal_zone0/temp":
            return "82000\n"
        return real_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fake_read_text)
    assert resources._own_memory_mb() == 4
    assert resources._temperature() == 82.0
    assert resources.is_hot()

    def fail_read_text(*args, **kwargs):
        raise OSError("not available")

    monkeypatch.setattr(Path, "read_text", fail_read_text)
    assert resources._own_memory_mb() is None
    assert resources._temperature() is None
    assert not resources.is_hot()


def test_resource_snapshot_and_disk_threshold(tmp_path, monkeypatch):
    monkeypatch.setattr(resources, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(resources, "_meminfo", lambda: {"MemAvailable": 128, "MemTotal": 512})
    monkeypatch.setattr(resources, "_own_memory_mb", lambda: 64)
    monkeypatch.setattr(resources, "_temperature", lambda: 42.5)
    monkeypatch.setattr(resources.os, "getloadavg", lambda: (1.234, 0.0, 0.0))
    monkeypatch.setattr(
        resources.shutil,
        "disk_usage",
        lambda path: SimpleNamespace(free=300 * 1024**2),
    )
    assert resources.snapshot() == {
        "memory_free_mb": 128,
        "memory_total_mb": 512,
        "own_memory_mb": 64,
        "disk_free_mb": 300,
        "load": 1.23,
        "temperature": 42.5,
    }
    assert not resources.low_disk()
    monkeypatch.setattr(
        resources.shutil,
        "disk_usage",
        lambda path: SimpleNamespace(free=resources.LOW_DISK_MB * 1024**2 - 1),
    )
    assert resources.low_disk()


@pytest.mark.parametrize(
    ("available", "needed"),
    [(None, False), (resources.LOW_MEMORY_MB, False), (resources.LOW_MEMORY_MB - 1, True)],
)
def test_relieve_only_drops_caches_when_memory_is_low(available, needed, monkeypatch, capsys):
    monkeypatch.setattr(
        resources,
        "_meminfo",
        lambda: {} if available is None else {"MemAvailable": available},
    )
    dropped = []
    collected = []
    monkeypatch.setattr(resources.gc, "collect", lambda: collected.append(True))
    assert resources.relieve(lambda: dropped.append(True)) is needed
    assert bool(dropped) is needed
    assert bool(collected) is needed
    assert ("low memory" in capsys.readouterr().out) is needed


def test_stats_battery_rate_save_clear_and_reset(tmp_path):
    clock = VirtualClock(start=1000.0)
    store = JsonFile(tmp_path / "stats.json")
    metrics = stats.Stats(store=store, clock=clock)
    metrics.note_error("llm", errors.TIMEOUT)
    metrics.note_battery(80, False)
    clock.advance(1800)
    metrics.note_battery(70, False)
    assert metrics.battery_per_hour() == -20.0
    clock.advance(100)
    metrics.note_battery(65, False)  # too soon after the previous sample
    assert len(metrics.summary()["battery"]) == 2
    metrics.tick()
    assert store.load()["totals"]["errors"] == 1
    clock.advance(900)
    metrics.note_battery(65, True)
    assert metrics.battery_per_hour() is None  # a new charging run has no rate yet
    metrics.clear_errors()
    assert metrics.summary()["last_error"] is None
    assert metrics.total("errors") == 0
    assert store.load()["totals"]["errors"] == 0
    metrics.reset()
    assert not store.path.exists()


def test_responses_request_preserves_later_system_and_tool_messages():
    messages = [
        {"role": "system", "content": "first"},
        {"role": "user", "content": "question"},
        {"role": "system", "content": "later"},
        {
            "role": "assistant",
            "tool_calls": [{"id": "call", "function": {"name": "lookup", "arguments": "{}"}}],
        },
        {"role": "tool", "tool_call_id": "call", "content": "answer"},
    ]
    tools = [{"function": {"name": "lookup", "description": "Look", "parameters": {}}}]
    body = responses.request(messages, tools)
    assert body["instructions"] == "first"
    assert body["input"] == [
        {"role": "user", "content": "question"},
        {"role": "developer", "content": "later"},
        {
            "type": "function_call",
            "call_id": "call",
            "namespace": "yamper",
            "name": "lookup",
            "arguments": "{}",
        },
        {"type": "function_call_output", "call_id": "call", "output": "answer"},
    ]
    assert body["tools"][0]["tools"][0]["strict"] is False


def test_responses_error_event_is_classified_and_stream_is_closed():
    stream = ClosingStream([SimpleNamespace(type="error", code="rate_limit_exceeded")])
    with pytest.raises(errors.ServiceError) as caught:
        list(responses.read(stream))
    assert caught.value.kind == errors.RATE_LIMIT
    assert stream.closed


@pytest.mark.parametrize("raw", ["not json", "[]", "null"])
def test_responses_rejects_malformed_tool_arguments(raw):
    assert responses._arguments(raw) == {}


def test_responses_translation_uses_provider_code_without_leaking_message():
    problem = Exception("private prompt")
    problem.code = "subscription_sharing_user_not_eligible"
    translated = responses.translate(problem)
    assert translated.kind == errors.NOT_ALLOWED
    assert translated.detail == problem.code
    assert "private prompt" not in str(translated)
    existing = errors.ServiceError(errors.AUTH, "chatgpt")
    assert responses.translate(existing) is existing
    assert responses._failed("future_error").kind == errors.UNAVAILABLE


def test_decode_tempo_uses_ffmpeg_and_rejects_empty_decoded_audio(monkeypatch):
    samples = np.array([1, -1], dtype="<i2")
    wav = dsp.encode_wav(samples, 8000)
    expected = dsp.Clip(np.array([2], dtype=np.int16), 24000)
    seen = {}

    def fake_ffmpeg(audio, input_format, tempo, timeout):
        seen.update(audio=audio, input_format=input_format, tempo=tempo, timeout=timeout)
        return expected

    monkeypatch.setattr(dsp, "_run_ffmpeg", fake_ffmpeg)
    assert dsp.decode(wav, tempo=1.25, timeout=4) is expected
    assert seen == {
        "audio": samples.tobytes(),
        "input_format": ["-f", "s16le", "-ar", "8000", "-ac", "1"],
        "tempo": 1.25,
        "timeout": 4,
    }
    monkeypatch.setattr(
        dsp, "_decode_wav", lambda audio: dsp.Clip(np.array([], dtype=np.int16), 8000)
    )
    with pytest.raises(ValueError, match="empty audio"):
        dsp.decode(b"RIFF")


def test_ffmpeg_errors_are_reported_as_value_errors(monkeypatch):
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "ffmpeg")

    monkeypatch.setattr(dsp.subprocess, "run", fail)
    with pytest.raises(ValueError, match="could not read"):
        dsp._run_ffmpeg(b"audio", [], 1.0, 1.0)
    monkeypatch.setattr(dsp.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=b""))
    with pytest.raises(ValueError, match="empty audio"):
        dsp._run_ffmpeg(b"audio", [], 1.0, 1.0)


def test_ffmpeg_success_decodes_mono_samples_and_clamps_tempo(monkeypatch):
    seen = {}

    def run(command, **kwargs):
        seen["command"] = command
        return SimpleNamespace(stdout=np.array([100, -100], dtype="<i2").tobytes())

    monkeypatch.setattr(dsp.subprocess, "run", run)
    clip = dsp._run_ffmpeg(b"audio", ["-f", "s16le"], 3.0, 2.0)
    assert clip.rate == 24000
    assert clip.samples.tolist() == [100, -100]
    assert "atempo=2.00" in seen["command"]


def test_voice_detector_loud_chunk_resets_silence_timer():
    detector = dsp.VoiceDetector(
        threshold=400, silence_seconds=0.3, wait_seconds=1.0, chunk_seconds=0.1
    )
    loud = np.array([3000, -3000], dtype=np.int16)
    quiet = np.zeros(2, dtype=np.int16)
    assert detector.feed(loud) == dsp.WAITING
    assert detector.feed(loud) == dsp.SPEECH
    assert detector.feed(quiet) == dsp.SPEECH
    assert detector.feed(loud) == dsp.SPEECH
    assert detector.feed(quiet) == dsp.SPEECH
    assert detector.feed(quiet) == dsp.SPEECH
    assert detector.feed(quiet) == dsp.DONE


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        ("Forbidden: private", errors.AUTH),
        ("Too many requests", errors.RATE_LIMIT),
        ("timed out", errors.TIMEOUT),
        ("connection lost", errors.OFFLINE),
    ],
)
def test_error_classification_covers_provider_wording(message, kind):
    classified = errors.classify(Exception(message), "llm")
    assert classified.kind == kind
    assert "private" not in str(classified)


def test_process_age_reads_start_time_from_proc(monkeypatch):
    class ProcFile:
        def __init__(self, path):
            self.path = str(path)

        def read_text(self):
            if self.path == "/proc/self/stat":
                fields = ["S"] + ["0"] * 18 + ["250"]
                return "123 (yamper) " + " ".join(fields)
            return "1000.0 0.0\n"

    monkeypatch.setattr(boot, "Path", ProcFile)
    monkeypatch.setattr(os, "sysconf", lambda name: 100)
    assert boot._process_age() == 997.5


def test_boot_timer_keeps_first_mark_and_reports_only_once(monkeypatch, capsys):
    now = [100.0]
    monkeypatch.setattr(boot.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(boot, "_process_age", lambda: 10.0)

    class UptimeFile:
        def read_text(self):
            return "500.0 0.0\n"

    monkeypatch.setattr(boot, "Path", lambda path: UptimeFile())
    timer = boot.BootTimer()
    now[0] = 102.0
    timer.mark("imports")
    now[0] = 103.0
    timer.mark("imports")
    timer.mark("ready")
    line = timer.report()
    assert line == "YAMPER_BOOT imports_s=12.0 ready_s=13.0 uptime_s=500.0"
    assert capsys.readouterr().out == line + "\n"
    assert timer.report() == line
    assert capsys.readouterr().out == ""


def test_watchdog_supports_abstract_sockets_and_ignores_failures(monkeypatch):
    created = []

    class FakeSocket:
        def __init__(self, *args):
            self.sent = []
            self.address = None
            created.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def connect(self, address):
            self.address = address

        def sendall(self, data):
            self.sent.append(data)

    monkeypatch.setenv("NOTIFY_SOCKET", "@yamper-test")
    monkeypatch.setattr(service.socket, "socket", FakeSocket)
    monkeypatch.setattr(service.time, "monotonic", lambda: 100.0)
    watchdog = service.Watchdog()
    watchdog.ready()
    watchdog.alive()
    watchdog.alive()
    watchdog.stopping()
    assert [connection.address for connection in created] == ["\0yamper-test"] * 3
    assert [data for connection in created for data in connection.sent] == [
        b"READY=1",
        b"WATCHDOG=1",
        b"STOPPING=1",
    ]

    class BrokenSocket(FakeSocket):
        def connect(self, address):
            raise OSError("notify socket is gone")

    monkeypatch.setattr(service.socket, "socket", BrokenSocket)
    service.Watchdog().ready()


def test_restart_self_uses_systemd_or_the_original_environment(monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "test-invocation")
    assert service.restart_self() == service.RESTART_EXIT_CODE
    monkeypatch.delenv("INVOCATION_ID")
    calls = []
    monkeypatch.setattr(service.os, "execve", lambda *args: calls.append(args))
    monkeypatch.setattr(service, "_ORIGINAL_ENVIRONMENT", {"ORIGINAL": "yes"})
    monkeypatch.setattr(service.sys, "argv", ["yamper", "--simulate"])
    service.restart_self()
    assert calls == [
        (
            service.sys.executable,
            [service.sys.executable, "-m", "yamper", "--simulate"],
            {"ORIGINAL": "yes"},
        )
    ]


def test_seal_rejects_malformed_invites_and_non_object_messages():
    seal = sealed.Seal()
    with pytest.raises(sealed.SealError):
        seal.invite("not base64!")
    encoded = sealed._encrypt(seal._key, b"[]", sealed.FROM_BROWSER)
    with pytest.raises(sealed.SealError, match="not an object"):
        seal.open(encoded)


def test_state_numbers_and_atomic_write_cleanup(tmp_path, monkeypatch):
    assert state.as_list("not a list") == []
    assert state.as_number(True, 7) == 7
    assert state.as_number(float("nan"), 7) == 7
    assert state.as_number(10**400, 7) == 7
    path = tmp_path / "atomic" / "data.json"

    def fail_replace(*args):
        raise OSError("rename failed")

    monkeypatch.setattr(state.os, "replace", fail_replace)
    with pytest.raises(OSError, match="rename failed"):
        state.write_atomic(path, b"data")
    assert list(path.parent.iterdir()) == []


def test_atomic_write_preserves_the_original_error_if_cleanup_fails(tmp_path, monkeypatch):
    path = tmp_path / "data.json"

    def fail_replace(*args):
        raise OSError("rename failed")

    def fail_unlink(*args):
        raise OSError("cleanup failed")

    monkeypatch.setattr(state.os, "replace", fail_replace)
    monkeypatch.setattr(state.os, "unlink", fail_unlink)
    with pytest.raises(OSError, match="rename failed"):
        state.write_atomic(path, b"data")


def test_state_dir_falls_back_to_the_users_home(tmp_path, monkeypatch):
    monkeypatch.setenv("YAMPER_STATE_DIR", " ")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(state, "SERVICE_STATE_DIR", tmp_path / "not-installed")
    assert state.state_dir() == tmp_path / ".local" / "state" / "yamper"
    service_dir = tmp_path / "service"
    service_dir.mkdir()
    monkeypatch.setattr(state, "SERVICE_STATE_DIR", service_dir)
    assert state.state_dir() == service_dir


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("", 0.2), ("nope", 0.2), ("-0.1", 0.2), ("1.1", 0.2), ("0.25", 0.25)],
)
def test_observability_sample_rate_is_bounded(raw, expected, monkeypatch):
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", raw)
    assert observability._env_float("SENTRY_TRACES_SAMPLE_RATE", 0.2) == expected


def test_dependency_check_distinguishes_required_and_optional_packages(monkeypatch):
    def importer(missing):
        def load(name):
            if name in missing:
                raise ImportError(name)
            return object()

        return load

    monkeypatch.setattr(diagnostics.importlib, "import_module", importer({"numpy"}))
    required = diagnostics.check_dependencies()
    assert required.status == "fail" and "numpy" in required.detail
    monkeypatch.setattr(diagnostics.importlib, "import_module", importer({"sounddevice"}))
    optional = diagnostics.check_dependencies()
    assert optional.status == "ok"
    assert "optional missing: sounddevice" in optional.detail


def test_audio_tool_check_covers_missing_and_installed_programs(monkeypatch):
    cfg = SimpleNamespace(tts_provider="free")
    monkeypatch.setattr(diagnostics.shutil, "which", lambda name: None)
    missing = diagnostics.check_audio_tools(cfg)
    assert missing.status == "fail" and "ffmpeg" in missing.detail
    monkeypatch.setattr(
        diagnostics.shutil,
        "which",
        lambda name: f"/usr/bin/{name}" if name == "ffmpeg" else None,
    )
    warning = diagnostics.check_audio_tools(cfg)
    assert warning.status == "warn" and "espeak-ng" in warning.detail
    monkeypatch.setattr(diagnostics.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert diagnostics.check_audio_tools(cfg).status == "ok"


def test_resource_check_covers_disk_memory_and_healthy_thresholds(monkeypatch):
    snapshot = {
        "disk_free_mb": resources.LOW_DISK_MB - 1,
        "memory_free_mb": 200,
        "load": 0.1,
        "temperature": None,
    }
    monkeypatch.setattr(diagnostics.resources, "snapshot", lambda: snapshot)
    assert diagnostics.check_resources().status == "fail"
    snapshot["disk_free_mb"] = 1000
    snapshot["memory_free_mb"] = resources.LOW_MEMORY_MB - 1
    low_memory = diagnostics.check_resources()
    assert low_memory.status == "warn" and "low memory" in low_memory.detail
    snapshot["memory_free_mb"] = 200
    assert diagnostics.check_resources().status == "ok"


def test_diagnostics_redaction_and_support_helpers_handle_edges(monkeypatch):
    cleaned = diagnostics.redact(("token", {"apiKey": "visible", "safe": "token"}), ["token"])
    assert cleaned == ["***", {"apiKey": "***", "safe": "***"}]
    device = SimpleNamespace(
        settings=SimpleNamespace(
            as_dict=lambda: {"owner_name": "Alice", "robot_name": "Buddy", "volume": 4}
        )
    )
    assert diagnostics._settings(device) == {"volume": 4}
    assert diagnostics._battery(SimpleNamespace(battery=lambda: None)) is None

    def fail_git(*args, **kwargs):
        raise OSError("git unavailable")

    monkeypatch.setattr(diagnostics.subprocess, "run", fail_git)
    assert diagnostics.git_commit() == ""
