"""Watchdog: restart the Gemini bridge when its port stops listening.

Runs from Task Scheduler through ``pythonw.exe`` so it never flashes a console
window every interval. That means two constraints the other scripts do not
have:

* there is no stdout/stderr, so progress goes to ``dsserver-watchdog.log``;
* every child must be created with ``CREATE_NO_WINDOW`` or it pops a window.

The restart path deliberately goes through ``start_persistent.py`` rather than
``restart.py``: a process detached from an agent tool call is reaped when the
tool exits, while a Task Scheduler-launched one is not.
"""

from __future__ import annotations

import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
LAUNCHER = ROOT / "scripts" / "start_persistent.py"
# Same file restart.py and start_persistent.py append to: one place that answers
# "what happened to this server and when".
LOG = ROOT / "dsserver-lifecycle.log"

PORT = 8788
CONFIG = "config-gemini.toml"
ENV = "prod"

CREATE_NO_WINDOW = 0x08000000


def note(message: str) -> None:
    """Append one timestamped line. This file is the only record of a silent
    restart, so a quiet watchdog is a useless watchdog."""
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(f"[{stamp}] {message}\n")


def alive() -> bool:
    """A 200 from ``/`` is the only readiness signal; the log file lags."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=5) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError):
        return False


def main() -> None:
    if alive():
        return
    note(f"{PORT} is down; restarting via start_persistent.py (by=watchdog)")
    try:
        result = subprocess.run(
            [str(PYTHON), str(LAUNCHER), "--config", CONFIG, "--env", ENV],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            errors="replace",
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except OSError as error:
        note(f"launcher could not run: {error}")
        return
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "no output").strip()
        note(f"launcher failed (exit {result.returncode}): {detail[:400]}")
        return
    summary = " ".join(result.stdout.split())[:200]
    note(f"restarted: {summary}")
    note(f"alive after restart: {alive()}")


if __name__ == "__main__":
    main()
