from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from restart import find_pid_on_port, port_for, wait_for_http  # noqa: E402


def ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def powershell(command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        text=True,
        errors="replace",
    )


def redirect_command(python: str, argument: str, log: Path, error: Path) -> str:
    """Build the cmd.exe /c command that routes a child's output to log files.

    Kept pure so a unit test can assert the PowerShell quoting and redirection
    without launching Task Scheduler.
    """
    return (
        f'/c ""{python}" {argument} >> "{log}" 2>> "{error}""'
    )


def scheduled_task_command(
    task: str, wrapped: str, workdir: Path
) -> str:
    return "\n".join(
        [
            "$ErrorActionPreference = 'Stop'",
            f"$action = New-ScheduledTaskAction -Execute 'cmd.exe' "
            f"-Argument {ps_quote(wrapped)} -WorkingDirectory {ps_quote(str(workdir))}",
            "$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1)",
            f"Register-ScheduledTask -TaskName {ps_quote(task)} -Action $action "
            "-Trigger $trigger -Force | Out-Null",
            f"Start-ScheduledTask -TaskName {ps_quote(task)}",
        ]
    )


def main() -> None:
    if os.name != "nt":
        raise SystemExit("start_persistent.py supports Windows only")

    parser = argparse.ArgumentParser(
        description="Start dsserver via Task Scheduler so it survives the caller's process tree."
    )
    parser.add_argument("--env", choices=["prod", "test"], default="test")
    parser.add_argument("--config", default="config.toml")
    args = parser.parse_args()

    port = port_for(args.env, args.config)
    existing = find_pid_on_port(port)
    if existing is not None:
        raise SystemExit(f"port {port} is already in use by pid {existing}")

    task = f"DSServerPersistent-{args.env}-{uuid.uuid4().hex[:8]}"
    config_arg = f'"{args.config}"' if " " in args.config else args.config
    argument = f"-m dsserver serve --config {config_arg} --env {args.env}"
    label = Path(args.config).stem.replace("config", "dsserver")
    log_path = ROOT / f"{label}-{args.env}.log"
    error_path = ROOT / f"{label}-{args.env}.err.log"
    # Task Scheduler has no console: route stdout/stderr to the same files
    # restart.py uses, so the console diagnostics stay inspectable.
    wrapped = redirect_command(sys.executable, argument, log_path, error_path)
    command = scheduled_task_command(task, wrapped, ROOT)

    result = powershell(command)
    if result.returncode != 0:
        raise SystemExit(
            "failed to register/start scheduled task: "
            + (result.stderr.strip() or result.stdout.strip() or "unknown error")
        )

    try:
        if not wait_for_http(port, timeout=15):
            raise SystemExit(f"not ready after 15s: http://127.0.0.1:{port}/")
        pid = None
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            pid = find_pid_on_port(port)
            if pid is not None:
                break
            time.sleep(0.2)
        if pid is None:
            raise SystemExit(f"ready but could not find listening pid on {port}")
        print(f"started dsserver ({args.env}) on port {port}, pid {pid}")
        print(f"ready: http://127.0.0.1:{port}/")
    finally:
        cleanup = powershell(
            "$ErrorActionPreference = 'Stop'; "
            f"Unregister-ScheduledTask -TaskName {ps_quote(task)} -Confirm:$false"
        )
        if cleanup.returncode != 0:
            print(
                "warning: could not remove scheduled task "
                + task
                + ": "
                + (cleanup.stderr.strip() or "unknown error"),
                file=sys.stderr,
            )
        else:
            print(f"cleaned up scheduled task {task}")


if __name__ == "__main__":
    main()
