from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from restart import NO_WINDOW, find_pid_on_port, port_for  # noqa: E402

INSTANCES = (
    ("DeepSeek", "config.toml"),
    ("Gemini", "config-gemini.toml"),
)


def process_started(pid: int) -> str | None:
    """Return the process creation time, or None if it cannot be read."""
    if sys.platform == "win32":
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CreationDate"
                ".ToString('yyyy-MM-ddTHH:mm:ss')",
            ],
            capture_output=True,
            text=True,
            errors="replace",
            creationflags=NO_WINDOW,
        )
        if result.returncode != 0:
            return None
        return result.stdout.strip() or None
    try:
        stamp = (Path("/proc") / str(pid) / "stat").stat().st_ctime
    except OSError:
        return None
    return dt.datetime.fromtimestamp(stamp).isoformat(timespec="seconds")


def last_commit_time() -> str | None:
    result = subprocess.run(
        ["git", "log", "-1", "--format=%cI"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        errors="replace",
        creationflags=NO_WINDOW,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def log_tail(path: Path, lines: int = 3) -> list[str]:
    if not path.exists():
        return []
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line for line in content.splitlines() if line.strip()][-lines:]


def report_instance(name: str, config_name: str, commit: str | None) -> None:
    for env in ("prod", "test"):
        port = port_for(env, config_name)
        pid = find_pid_on_port(port)
        label = f"{name} {env} (:{port})"
        if pid is None:
            print(f"{label}: not listening")
            continue
        started = process_started(pid)
        print(f"{label}: pid {pid}, started {started or 'unknown'}")
        if started and commit and "T" in commit:
            try:
                started_dt = dt.datetime.fromisoformat(started.replace("Z", "+00:00"))
                commit_dt = dt.datetime.fromisoformat(commit)
                if started_dt.tzinfo is None:
                    started_dt = started_dt.astimezone()
                if commit_dt.tzinfo is None:
                    commit_dt = commit_dt.astimezone()
                if started_dt < commit_dt:
                    print("  WARNING: process predates the last commit; it may be running old code")
            except ValueError:
                pass
        stem = Path(config_name).stem.replace("config", "dsserver")
        log_path = ROOT / f"{stem}-{env}.log"
        tail = log_tail(log_path)
        if log_path.exists():
            mtime = dt.datetime.fromtimestamp(log_path.stat().st_mtime).astimezone()
            print(f"  log: {log_path.name} (last written {mtime.isoformat(timespec='seconds')})")
        else:
            print(f"  log: {log_path.name} (missing)")
        for line in tail:
            print(f"    {line[:160]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Report dsserver ports, process ages, and logs.")
    parser.add_argument(
        "--config",
        action="append",
        dest="configs",
        help="config file to inspect (repeatable); defaults to both instances",
    )
    args = parser.parse_args()

    commit = last_commit_time()
    print(f"last commit: {commit or 'unknown'}")
    for name, config_name in INSTANCES:
        if args.configs and config_name not in args.configs:
            continue
        report_instance(name, config_name, commit)


if __name__ == "__main__":
    main()
