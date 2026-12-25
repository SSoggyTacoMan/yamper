import pytest

from yamper import observability

sentry_sdk = pytest.importorskip("sentry_sdk")


def test_sentry_never_collects_conversations_or_command_arguments(monkeypatch):
    options = {}
    monkeypatch.setenv("SENTRY_DSN", "https://key@example.invalid/1")
    monkeypatch.setattr(sentry_sdk, "init", lambda **kwargs: options.update(kwargs))
    assert observability.init_sentry() is True

    collected = options["data_collection"]
    assert collected["gen_ai"] == {"inputs": False, "outputs": False}
    assert collected["stack_frame_variables"] is False
    assert collected["http_bodies"] == []
    assert observability.StdlibIntegration in options["disabled_integrations"]


def test_sentry_is_off_without_dsn(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "")
    assert observability.init_sentry() is False
