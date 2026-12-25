import os
import subprocess
import sys
from pathlib import Path

SOFTWARE_DIR = Path(__file__).resolve().parents[1]


def test_simulate_cli_runs_with_fake_audio_and_no_key():
    env = os.environ.copy()
    for key in (
        "OPENAI_API_KEY",
        "HACKCLUB_API_KEY",
        "OPENROUTER_API_KEY",
        "GOOGLE_API_KEY",
    ):
        env[key] = ""
    env["LLM_PROVIDER"] = "openrouter"
    env["AUDIO_PROVIDER"] = "free"
    env["STT_PROVIDER"] = "free"
    env["TTS_PROVIDER"] = "free"
    env["DEBUG_LOG_TRANSCRIPTS"] = "0"
    env["PYTHONUNBUFFERED"] = "1"

    result = subprocess.run(
        [sys.executable, "-m", "yamper", "--simulate", "--fake-audio"],
        cwd=SOFTWARE_DIR,
        input="\n",
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "simulate ready." in output
    assert "button pressed, listening..." in output
    assert "done, back to idle" in output
    assert "bye!" in output
    assert "Hello Yamper" not in output
    assert "Simulated reply" not in output


def test_tools_scripts_and_readme_exist():
    tools = SOFTWARE_DIR / "tools"
    readme = (tools / "README.md").read_text()
    for name in (
        "test_eyes.py",
        "test_button.py",
        "test_speaker.py",
        "test_mic.py",
        "test_openai.py",
        "test_hardware.py",
        "self_test.py",
    ):
        assert (tools / name).is_file()
        assert f"`{name}`" in readme
    for old in (
        "test_eyes.py",
        "test_button.py",
        "test_mic.py",
        "test_speaker.py",
        "test_openai.py",
        "test_hardware.py",
    ):
        assert not (SOFTWARE_DIR / "yamper" / old).exists()


def test_simulate_cli_debug_flag_logs_transcripts():
    env = os.environ.copy()
    for key in (
        "OPENAI_API_KEY",
        "HACKCLUB_API_KEY",
        "OPENROUTER_API_KEY",
        "GOOGLE_API_KEY",
    ):
        env[key] = ""
    env["LLM_PROVIDER"] = "openrouter"
    env["AUDIO_PROVIDER"] = "free"
    env["STT_PROVIDER"] = "free"
    env["TTS_PROVIDER"] = "free"
    env["DEBUG_LOG_TRANSCRIPTS"] = "1"
    env["PYTHONUNBUFFERED"] = "1"

    result = subprocess.run(
        [sys.executable, "-m", "yamper", "--simulate", "--fake-audio"],
        cwd=SOFTWARE_DIR,
        input="\n",
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    assert "user said: Hello Yamper" in output
    assert "yamper says: Simulated reply to: Hello Yamper" in output
