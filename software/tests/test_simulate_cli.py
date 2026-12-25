import os
import subprocess
import sys
from pathlib import Path

SOFTWARE_DIR = Path(__file__).resolve().parents[1]


def _simulate(tmp_path, typed, **env):
    return subprocess.run(
        [sys.executable, "-m", "yamper", "--simulate", "--fake-audio"],
        cwd=SOFTWARE_DIR,
        input=typed,
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "YAMPER_STATE_DIR": str(tmp_path / "sim"), **env},
    )


def test_simulator_talks_without_keys_or_hardware(tmp_path):
    result = _simulate(tmp_path, "my name is Sam\nwhat's my name\n:audio\n:quit\n")
    assert result.returncode == 0, result.stderr
    assert "yamper: You are Sam!" in result.stdout
    assert "outcome=ok" in result.stdout  # the scripted audio went through the whole pipeline
    assert "user said" not in result.stdout


def test_every_tool_is_described():
    readme = (SOFTWARE_DIR / "tools" / "README.md").read_text()
    for tool in (SOFTWARE_DIR / "tools").glob("*.py"):
        assert f"`{tool.name}`" in readme
