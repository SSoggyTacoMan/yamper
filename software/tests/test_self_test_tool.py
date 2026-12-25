import importlib.util
from pathlib import Path

import pytest

from yamper import audio
from yamper.hardware import FakeMicrophone, FakeSpeaker

TOOL = Path(__file__).resolve().parents[1] / "tools" / "self_test.py"


@pytest.fixture
def tool(monkeypatch):
    spec = importlib.util.spec_from_file_location("yamper_self_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", lambda _s: None)
    return module


def test_missing_hardware_fails_instead_of_passing_on_fakes(tool, monkeypatch, capsys):
    monkeypatch.setattr(audio, "_speaker", FakeSpeaker(fail=True))
    monkeypatch.setattr(audio, "_microphone", FakeMicrophone())  # digital silence
    checks = (tool.check_eyes, tool.check_button, tool.check_speaker, tool.check_microphone)
    assert tool.main(checks) == 1
    out = capsys.readouterr().out
    assert "[OK]" not in out
    assert "no OLED at 0x3c, 0x3d" in out
    assert "GPIO is not available" in out
    assert "recording is silent" in out


def test_skipped_optional_checks_do_not_fail(tool):
    def optional():
        raise tool.Skip("not installed")

    assert tool.main((optional, lambda: "fine")) == 0
