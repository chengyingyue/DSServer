from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from start_persistent import redirect_command, scheduled_task_command  # type: ignore[import-not-found]  # noqa: E402


def test_redirect_command_quotes_paths_and_both_streams():
    command = redirect_command(
        "C:\\Python\\python.exe",
        "-m dsserver serve --config config-gemini.toml --env prod",
        Path("C:\\repo\\dsserver-gemini-prod.log"),
        Path("C:\\repo\\dsserver-gemini-prod.err.log"),
    )

    assert command.startswith('/c ""C:\\Python\\python.exe"')
    assert command.endswith('.err.log""')
    assert '>> "C:\\repo\\dsserver-gemini-prod.log"' in command
    assert '2>> "C:\\repo\\dsserver-gemini-prod.err.log"' in command


def test_scheduled_task_quotes_the_wrapped_command():
    wrapped = "/c \"\"python\" -m dsserver serve\""
    command = scheduled_task_command("DSServerPersistent-prod-abc123", wrapped, Path("C:\\repo"))

    assert "-Execute 'cmd.exe'" in command
    assert "-Argument '" in command
    assert "-WorkingDirectory 'C:\\repo'" in command
    assert "Register-ScheduledTask -TaskName 'DSServerPersistent-prod-abc123'" in command
    assert "Start-ScheduledTask -TaskName 'DSServerPersistent-prod-abc123'" in command
