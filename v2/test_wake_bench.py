"""Unit tests for WAV bench measurement using in-memory fixtures."""

from pathlib import Path
from unittest.mock import MagicMock, Mock

import numpy as np
import pytest

from . import wake_bench


def wav_source(rate=16000, channels=1, width=2, chunks=()):
    source = MagicMock()
    source.getframerate.return_value = rate
    source.getnchannels.return_value = channels
    source.getsampwidth.return_value = width
    source.readframes.side_effect = [*chunks, b""]
    source.__enter__.return_value = source
    return source


def install_mocks(monkeypatch, source, detector):
    loader = Mock(return_value=detector)
    opener = Mock(return_value=source)
    monkeypatch.setattr(wake_bench.wake, "load_detector", loader)
    monkeypatch.setattr(wake_bench.wave, "open", opener)
    return loader, opener


@pytest.mark.parametrize("format", [(8000, 1, 2), (16000, 2, 2), (16000, 1, 1)])
def test_measure_rejects_non_mono_16khz_16bit_wav(monkeypatch, format):
    source = wav_source(*format)
    detector = Mock()
    install_mocks(monkeypatch, source, detector)

    with pytest.raises(ValueError, match="mono 16 kHz"):
        wake_bench.measure("hey yamper", Path("unused.wav"))

    detector.heard.assert_not_called()
    source.readframes.assert_not_called()


def test_measure_rejects_a_mismatched_yamper_detector_rate(monkeypatch):
    source = wav_source()
    detector = Mock()
    loader, opener = install_mocks(monkeypatch, source, detector)
    monkeypatch.setattr(wake_bench.wake.config, "MIC_SAMPLE_RATE", 48000)

    with pytest.raises(ValueError, match="MIC_SAMPLE_RATE"):
        wake_bench.measure(wake_bench.wake.YAMPER, Path("unused.wav"))

    loader.assert_not_called()
    opener.assert_not_called()
    detector.heard.assert_not_called()


def test_measure_feeds_quiet_and_audio_chunks_without_hardware(monkeypatch):
    audio = np.arange(1600, dtype="<i2")
    source = wav_source(chunks=[audio.tobytes()])
    detector = Mock()
    detector.heard.return_value = False
    install_mocks(monkeypatch, source, detector)
    monkeypatch.setattr(wake_bench, "process_time", lambda: 0.0)

    result = wake_bench.measure("hey yamper", Path("unused.wav"))

    assert result == {"first_hit_ms": None, "cpu_ms_per_second": 0.0}
    fed = [call.args[0] for call in detector.heard.call_args_list]
    assert len(fed) == 17
    assert all(len(chunk) == 1600 for chunk in fed)
    assert np.array_equal(fed[0], np.zeros(1600, dtype=np.int16))
    assert np.array_equal(fed[8], audio)
    assert np.array_equal(fed[-1], np.zeros(1600, dtype=np.int16))
    assert sum(len(chunk) for chunk in fed) == 27200
