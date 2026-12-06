"""Start dsserver with no console window at all.

Task Scheduler used to run ``cmd.exe /c ""python" -m dsserver ... >> log"``. The
redirection needs a shell, and a shell is a console program, so every start left
a black ``cmd.exe`` window on the desktop for as long as the server lived — two
of them, one per bridge, indistinguishable from the agent's own console windows.

This launcher replaces the shell. Task Scheduler runs it through ``pythonw.exe``
(GUI subsystem: no console), it opens the log files itself and passes them to
the server as inherited handles, and the server is created with
``CREATE_NO_WINDOW``. The whole chain therefore allocates no console, so no
window is ever drawn. Output still lands in the same two files the other scripts
and ``log-view.ps1`` read.

``CREATE_NO_WINDOW`` and *not* ``DETACHED_PROCESS``: the venv's ``python.exe`` is
a trampoline that starts the real interpreter as its own child, and a detached
parent has no console for that child to inherit — Windows then gives it a fresh
one, and a fresh console on a logged-on desktop is a visible window. A hidden
console inherited by every descendant is what actually keeps the screen quiet.
The launcher waits for the child so the task tree stays anchored the way the old
``cmd.exe`` wrapper did.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from restart import lifecycle  # noqa: E402

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200


def console_python() -> Path:
    """The console build, not pythonw: uvicorn wants real stdout/stderr even
    though CREATE_NO_WINDOW keeps the console invisible."""
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe":
        candidate = executable.with_name("python.exe")
        if candidate.exists():
            return candidate
    return executable


def main() -> None:
    if os.name != "nt":
        raise SystemExit("serve_detached.py supports Windows only")

    parser = argparse.ArgumentParser(description="Launch dsserver without a console window.")
    parser.add_argument("--env", choices=["prod", "test"], default="prod")
    parser.add_argument("--config", default="config.toml")
    args = parser.parse_args()

    label = Path(args.config).stem.replace("config", "dsserver")
    log_path = ROOT / f"{label}-{args.env}.log"
    error_path = ROOT / f"{label}-{args.env}.err.log"
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")

    with log_path.open("ab") as output, error_path.open("ab") as error:
        for handle in (output, error):
            handle.write(f"\n--- launched {stamp} ({args.env}) ---\n".encode())
            handle.flush()
        process = subprocess.Popen(
            [
                str(console_python()),
                "-m",
                "dsserver",
                "serve",
                "--config",
                args.config,
                "--env",
                args.env,
            ],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=error,
            close_fds=True,
            creationflags=CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
        )

    lifecycle(
        f"launched pid={process.pid} config={args.config} env={args.env}"
        " by=serve_detached.py"
    )
    # Stay resident as the parent, exactly like the cmd.exe wrapper did, so the
    # server is never reaped together with the task that started it.
    process.wait()


if __name__ == "__main__":
    main()
