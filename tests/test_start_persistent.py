from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from start_persistent import launcher_argument, scheduled_task_command  # type: ignore[import-not-found]  # noqa: E402


def test_launcher_argument_quotes_paths_and_forwards_config():
    argument = launcher_argument(
        "config-gemini.toml",
        "prod",
        Path("C:\\repo\\scripts\\serve_detached.py"),
    )

    assert argument.startswith('"C:\\repo\\scripts\\serve_detached.py"')
    assert "--config config-gemini.toml" in argument
    assert argument.endswith("--env prod")


def test_launcher_argument_quotes_a_config_with_spaces():
    argument = launcher_argument("my config.toml", "test", Path("C:\\repo\\serve_detached.py"))

    assert '--config "my config.toml"' in argument


def test_scheduled_task_runs_pythonw_not_a_console_shell():
    # The regression this guards: cmd.exe as the task action left a black window
    # on the desktop for the whole life of the server.
    command = scheduled_task_command(
        "DSServerPersistent-prod-abc123",
        Path("C:\\repo\\.venv\\Scripts\\pythonw.exe"),
        '"C:\\repo\\scripts\\serve_detached.py" --config config-gemini.toml --env prod',
        Path("C:\\repo"),
    )

    assert "-Execute 'C:\\repo\\.venv\\Scripts\\pythonw.exe'" in command
    assert "cmd.exe" not in command
    assert "-WorkingDirectory 'C:\\repo'" in command
    assert "Register-ScheduledTask -TaskName 'DSServerPersistent-prod-abc123'" in command
    assert "Start-ScheduledTask -TaskName 'DSServerPersistent-prod-abc123'" in command
