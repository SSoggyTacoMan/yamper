"""Keep tests isolated from any local software/.env secrets and providers."""

import os
import tempfile

import pytest

# Must run before yamper.config is imported: load_dotenv(override=False) keeps
# existing process environment values, so placeholders/empty keys win.
for _key in (
    "OPENAI_API_KEY",
    "HACKCLUB_API_KEY",
    "GOOGLE_API_KEY",
    "OPENROUTER_API_KEY",
):
    os.environ[_key] = ""
os.environ["LLM_PROVIDER"] = "openrouter"
os.environ["AUDIO_PROVIDER"] = "free"
os.environ["STT_PROVIDER"] = "free"
os.environ["TTS_PROVIDER"] = "free"
os.environ["DEBUG_LOG_TRANSCRIPTS"] = "0"
os.environ["SENTRY_DSN"] = ""
os.environ["YAMPER_SITE"] = "http://127.0.0.1:1"
os.environ["YAMPER_STATE_DIR"] = tempfile.mkdtemp(prefix="yamper-test-")


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    """Every test gets its own state directory, so files never leak between tests."""
    monkeypatch.setenv("YAMPER_STATE_DIR", str(tmp_path / "state"))
    return tmp_path
