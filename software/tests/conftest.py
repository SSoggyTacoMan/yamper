"""Keep tests isolated from any local software/.env secrets and providers."""

import os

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
